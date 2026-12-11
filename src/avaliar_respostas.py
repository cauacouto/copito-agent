"""Roda o agente nas perguntas de avaliacao e confere as respostas.

Conferencia automatica (rigida; "conferir" pede leitura humana):
  com resposta: "certa" se a resposta contem os fatos; "recusou" se disse que nao encontrou.
  sem resposta: "recusou (ok)" se disse que nao encontrou; senao "inventou".
Uso: python src/avaliar_respostas.py [--ids 1 2 3] [--modelo arquivo.gguf] [--pensar] [--colecao wiki_c1200_o200] [--reranker modelo] [-k 4] [--v2 | --agente]
"""
import argparse
import json
import re
import time

from collections import Counter

from agente import Agente
from metadados import comparar_filtro
from modo_agente import AgenteFerramentas
from comum import COLECAO_PADRAO
from recuperar import Recuperador
from avaliar_busca import PASTA_AVALIACAO, contem, normalizar
from servidor_llm import MODELO, PROVEDORES, conectar_llm


def classificar(pergunta, resposta):
    texto = normalizar(resposta)
    recusou = "nao encontrei" in texto
    if pergunta["fatos"]:
        if contem(texto, pergunta["fatos"]):
            return "certa"
        return "recusou" if recusou else "conferir"
    return "recusou (ok)" if recusou else "inventou"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", type=int, nargs="*")
    parser.add_argument("--salvar", help="sufixo do arquivo de resultado: grava mesmo com --ids")
    parser.add_argument("--perguntas", default="perguntas.json",
                        help="arquivo em avaliacao/ (ex.: atalhos.json: atalhos do site e perguntas fora do tema)")
    parser.add_argument("--provedor", choices=["local", *PROVEDORES], default="local",
                        help="local (llama-server) ou uma API; a chave fica no .env")
    parser.add_argument("--modelo", help=f"local: arquivo .gguf em modelos/ (padrao {MODELO.name}); API: nome do modelo")
    parser.add_argument("--pensar", action="store_true", help="liga o modo de pensamento do modelo")
    parser.add_argument("--colecao", default=COLECAO_PADRAO)
    parser.add_argument("--reranker", help="modelo CrossEncoder do Hugging Face")
    parser.add_argument("--v2", action="store_true", help="liga o roteador de calculos")
    parser.add_argument("--agente", action="store_true", help="modo agente: o modelo encadeia ferramentas")
    parser.add_argument("--sem-filtros", action="store_true",
                        help="modo agente sem fase/selecao em buscar (para medir o self-query)")
    parser.add_argument("--vagas", type=int, default=1, help="vagas do llama-server (2 nao ganhou tempo)")
    parser.add_argument("-k", type=int, default=4, help="quantos trechos vao para o modelo")
    args = parser.parse_args()
    if args.provedor == "local":
        rotulo = (MODELO.parent / (args.modelo or MODELO.name)).stem
    else:
        rotulo = f"{args.provedor}_{(args.modelo or PROVEDORES[args.provedor][2]).split('/')[-1]}"
    nome = ("pensando" if args.pensar else "direto") + f"_{args.colecao}_k{args.k}"
    if args.reranker:
        nome += f"_rerank-{args.reranker.split('/')[-1]}"
    if args.v2:
        nome += "_v2"
    if args.agente:
        nome += "_agente"
    if args.agente and args.sem_filtros:
        nome += "_semfiltros"
    print(f"modelo: {rotulo}, estilo: {nome}", flush=True)

    perguntas = json.loads((PASTA_AVALIACAO / args.perguntas).read_text(encoding="utf-8"))
    if args.perguntas != "perguntas.json":
        nome += "_" + args.perguntas.removesuffix(".json")
    if args.ids:
        perguntas = [p for p in perguntas if p["id"] in args.ids]
    resultados = []
    with conectar_llm(args.provedor, args.modelo, pensar=args.pensar, vagas=args.vagas) as conexao:
        recuperador = Recuperador.criar(args.colecao, modelo_reranker=args.reranker, k=args.k)
        if args.agente:
            agente = AgenteFerramentas(conexao, recuperador=recuperador, filtros=not args.sem_filtros)
        else:
            agente = Agente(conexao, recuperador=recuperador, pensar=args.pensar, v2=args.v2)
        interrompida = None
        for p in perguntas:
            inicio = time.time()
            try:
                r = agente.responder(p["pergunta"])
            except Exception as erro:  # ex.: 429 por limite diario da API; guarda o que ja foi feito
                # sem o ID da organizacao que o Groq poe na mensagem: o arquivo vai para o Git
                texto_erro = re.sub(r"org_[A-Za-z0-9]+", "org_…", str(erro))[:200]
                interrompida = f"parou na pergunta {p['id']}: {type(erro).__name__}: {texto_erro}"
                print(f"\n{interrompida}", flush=True)
                break
            segundos = round(time.time() - inicio)
            situacao = classificar(p, r["resposta"])
            # Filtro da primeira busca (o que o modelo escolheu), comparado ao anotado na pergunta.
            filtro_usado = next((passo.get("filtro", {}) for passo in r["rota"].get("passos", [])
                                 if passo.get("ferramenta") == "buscar"), None)
            extras = {"filtro_usado": filtro_usado or {}}
            if p.get("filtro_esperado"):  # sem nenhum buscar (ex.: respondeu com final_de), nao ha filtro a julgar
                extras["filtro"] = "sem_busca" if filtro_usado is None else comparar_filtro(p["filtro_esperado"], filtro_usado)
            resultados.append({**extras, "id": p["id"], "pergunta": p["pergunta"], "esperada": p["resposta_esperada"],
                               "resposta": r["resposta"], "rota": r["rota"], "verificacao": r["verificacao"],
                               "situacao": situacao, "segundos": segundos,
                               "citados": r["citados"],
                               "trechos": [f"{d.metadata['fonte']} > {d.metadata['secao']}" for d in r["trechos"]]})
            print(f"\n[{p['id']}] {situacao.upper()} ({segundos} s) {p['pergunta']}\n"
                  f"  esperada: {p['resposta_esperada']}\n  resposta: {r['resposta']}", flush=True)
            if args.agente:
                for passo in r["rota"]["passos"]:
                    print(f"  passo: {passo}", flush=True)
            if r["verificacao"]:
                print(f"  verificacao de numeros: {r['verificacao']}", flush=True)

    contagem = {}
    for r in resultados:
        contagem[r["situacao"]] = contagem.get(r["situacao"], 0) + 1
    media = sum(r["segundos"] for r in resultados) // max(len(resultados), 1)
    print(f"\nresumo: {contagem}; tempo medio {media} s por pergunta")
    filtros = Counter(r["filtro"] for r in resultados if "filtro" in r)
    if filtros:
        print(f"filtro do modelo x filtro esperado: {dict(filtros)}", flush=True)
    if args.salvar:
        nome += f"_{args.salvar}"
    if not args.ids or interrompida or args.salvar:
        # Rodada interrompida vai para outro arquivo: nao sobrescreve o resultado completo anterior.
        sufixo = "_parcial" if interrompida else ""
        saida = PASTA_AVALIACAO / "resultados" / f"respostas_{rotulo}_{nome}{sufixo}.json"
        saida.write_text(json.dumps({"modelo": rotulo, "estilo": nome, "resumo": contagem, "tempo_medio_s": media,
                                     **({"interrompida": interrompida} if interrompida else {}),
                                     "respostas": resultados}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"salvo em {saida.name}")


if __name__ == "__main__":
    main()
