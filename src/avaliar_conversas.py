"""Avalia perguntas de continuacao: conversas em que a 2a pergunta so faz sentido com a 1a
("Quem foi a campea de 2014?" -> "E quantos titulos ela tem?").

Cada turno vai com o historico dos anteriores, como o site manda (POST /api/perguntar). A
conferencia e a mesma de avaliar_respostas.py ("certa" se a resposta tem os fatos).
Uso: python src/avaliar_conversas.py [--provedor groq] [--modelo NOME]
"""
import argparse
import json
import time

from avaliar_busca import PASTA_AVALIACAO
from avaliar_respostas import classificar
from comum import COLECAO_PADRAO
from modo_agente import AgenteFerramentas
from recuperar import Recuperador
from servidor_llm import MODELO, PROVEDORES, conectar_llm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--provedor", choices=["local", *PROVEDORES], default="local")
    parser.add_argument("--modelo", help="local: arquivo .gguf; API: nome do modelo")
    args = parser.parse_args()
    rotulo = (MODELO.parent / (args.modelo or MODELO.name)).stem if args.provedor == "local" else \
        f"{args.provedor}_{(args.modelo or PROVEDORES[args.provedor][2]).split('/')[-1]}"
    conversas = json.loads((PASTA_AVALIACAO / "conversas.json").read_text(encoding="utf-8"))
    resultados, contagem = [], {}
    with conectar_llm(args.provedor, args.modelo) as conexao:
        agente = AgenteFerramentas(conexao, recuperador=Recuperador.criar(COLECAO_PADRAO))
        for conversa in conversas:
            historico = []
            print(f"\n=== {conversa['id']}", flush=True)
            for n, turno in enumerate(conversa["turnos"], 1):
                inicio = time.time()
                r = agente.responder(turno["pergunta"], historico)
                situacao = classificar(turno, r["resposta"])
                chave = "1a pergunta" if n == 1 else "continuacao"
                contagem.setdefault(chave, {}).setdefault(situacao, 0)
                contagem[chave][situacao] += 1
                print(f"[{n}] {situacao.upper()} ({time.time() - inicio:.0f} s) {turno['pergunta']}\n"
                      f"  esperada: {turno['resposta_esperada']}\n  resposta: {r['resposta']}", flush=True)
                for passo in r["rota"]["passos"]:
                    print(f"  passo: {passo}", flush=True)
                resultados.append({"conversa": conversa["id"], "turno": n, "pergunta": turno["pergunta"],
                                   "esperada": turno["resposta_esperada"], "resposta": r["resposta"],
                                   "situacao": situacao, "passos": r["rota"]["passos"]})
                historico.append({"pergunta": turno["pergunta"], "resposta": r["resposta"]})
    print(f"\nresumo: {contagem}")
    saida = PASTA_AVALIACAO / "resultados" / f"conversas_{rotulo}.json"
    saida.write_text(json.dumps({"modelo": rotulo, "resumo": contagem, "respostas": resultados},
                                ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
