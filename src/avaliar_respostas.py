"""Roda o agente nas perguntas de avaliacao e confere as respostas.

Conferencia automatica (rigida; "conferir" pede leitura humana):
  com resposta: "certa" se a resposta contem os fatos; "recusou" se disse que nao encontrou.
  sem resposta: "recusou (ok)" se disse que nao encontrou; senao "inventou".
Uso: python src/avaliar_respostas.py [--ids 1 2 3] [--modelo arquivo.gguf] [--pensar] [--colecao wiki_c1200_o200] [--reranker modelo] [-k 4] [--v2 | --agente]
"""
import argparse
import json
import time

from agente import Agente
from modo_agente import AgenteFerramentas
from comum import COLECAO_PADRAO
from recuperar import Recuperador
from avaliar_busca import PASTA_AVALIACAO, contem, normalizar
from servidor_llm import MODELO, servidor_llm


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
    parser.add_argument("--modelo", default=MODELO.name, help="arquivo .gguf dentro de modelos/")
    parser.add_argument("--pensar", action="store_true", help="liga o modo de pensamento do modelo")
    parser.add_argument("--colecao", default=COLECAO_PADRAO)
    parser.add_argument("--reranker", help="modelo CrossEncoder do Hugging Face")
    parser.add_argument("--v2", action="store_true", help="liga o roteador de calculos")
    parser.add_argument("--agente", action="store_true", help="modo agente: o modelo encadeia ferramentas")
    parser.add_argument("--vagas", type=int, default=1, help="vagas do llama-server (2 nao ganhou tempo)")
    parser.add_argument("-k", type=int, default=4, help="quantos trechos vao para o modelo")
    args = parser.parse_args()
    modelo = MODELO.parent / args.modelo
    nome = ("pensando" if args.pensar else "direto") + f"_{args.colecao}_k{args.k}"
    if args.reranker:
        nome += f"_rerank-{args.reranker.split('/')[-1]}"
    if args.v2:
        nome += "_v2"
    if args.agente:
        nome += "_agente"
    print(f"modelo: {modelo.name}, estilo: {nome}", flush=True)

    perguntas = json.loads((PASTA_AVALIACAO / "perguntas.json").read_text(encoding="utf-8"))
    if args.ids:
        perguntas = [p for p in perguntas if p["id"] in args.ids]
    resultados = []
    with servidor_llm(modelo, pensar=args.pensar, vagas=args.vagas) as url:
        recuperador = Recuperador.criar(args.colecao, modelo_reranker=args.reranker, k=args.k)
        if args.agente:
            agente = AgenteFerramentas(url, recuperador=recuperador)
        else:
            agente = Agente(url, recuperador=recuperador, pensar=args.pensar, v2=args.v2)
        for p in perguntas:
            inicio = time.time()
            r = agente.responder(p["pergunta"])
            segundos = round(time.time() - inicio)
            situacao = classificar(p, r["resposta"])
            resultados.append({"id": p["id"], "pergunta": p["pergunta"], "esperada": p["resposta_esperada"],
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
    if not args.ids:
        saida = PASTA_AVALIACAO / "resultados" / f"respostas_{modelo.stem}_{nome}.json"
        saida.write_text(json.dumps({"modelo": modelo.name, "estilo": nome, "resumo": contagem, "tempo_medio_s": media, "respostas": resultados},
                                    ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
