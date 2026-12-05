"""Mede so o roteador da v2: tipo e funcao escolhidos, e o tempo de cada chamada.

Esperado: tipo "calculo" nas perguntas de origem "calculo" (com a funcao em
"funcao_esperada") e "texto" nas demais.
  --sem-cache  forca o llama.cpp a reler o prompt a cada chamada (o que acontece
               no agente com 1 vaga, porque a resposta apaga o cache do roteador)
  --sem-filtro manda todas as perguntas ao modelo, sem o filtro previo
Uso: python src/avaliar_roteador.py [--sem-cache] [--sem-filtro]
"""
import argparse
import json
import statistics
import time

from langchain_openai import ChatOpenAI

from avaliar_busca import PASTA_AVALIACAO
from roteador import criar_roteador, executar, parece_texto
from servidor_llm import servidor_llm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sem-cache", action="store_true")
    parser.add_argument("--sem-filtro", action="store_true")
    args = parser.parse_args()

    # Perguntas de varios passos nao tem uma rota unica: ficam para o modo agente.
    perguntas = [p for p in json.loads((PASTA_AVALIACAO / "perguntas.json").read_text(encoding="utf-8"))
                 if p.get("origem") != "varios_passos"]
    tempos, erros_tipo, erros_funcao, filtradas = [], [], [], 0
    with servidor_llm() as url:
        llm = ChatOpenAI(base_url=url, api_key="local", model="local", temperature=0, max_tokens=120,
                         timeout=900, extra_body={"cache_prompt": not args.sem_cache})
        roteador = criar_roteador(llm)
        for p in perguntas:
            esperado = "calculo" if p.get("origem") == "calculo" else "texto"
            if not args.sem_filtro and parece_texto(p["pergunta"]):
                filtradas += 1
                tipo, funcao, segundos = "texto", None, 0.0
            else:
                inicio = time.time()
                escolha = roteador.invoke({"pergunta": p["pergunta"]}).escolha
                segundos = time.time() - inicio
                tempos.append(segundos)
                tipo, (funcao, _) = escolha.tipo, executar(escolha)
            if tipo != esperado:
                erros_tipo.append(p["id"])
            elif esperado == "calculo" and funcao not in p["funcao_esperada"]:
                erros_funcao.append((p["id"], funcao))
            print(f"[{p['id']}] {segundos:5.1f} s  {tipo:8} {funcao or '':24} {p['pergunta'][:70]}", flush=True)

    print(f"\ntipo errado: {erros_tipo}; funcao errada: {erros_funcao}")
    print(f"filtro previo pulou {filtradas} de {len(perguntas)} perguntas")
    print(f"chamadas ao modelo: {len(tempos)}, mediana {statistics.median(tempos):.1f} s, "
          f"media por pergunta (contando as puladas) {sum(tempos) / len(perguntas):.1f} s")


if __name__ == "__main__":
    main()
