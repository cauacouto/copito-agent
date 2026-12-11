"""Mede a busca com as perguntas de avaliacao/perguntas.json.

Para cada pergunta com resposta, os "fatos" sao grupos de trechos que precisam
aparecer juntos (basta uma alternativa de cada grupo). O script responde:
  1. Na base inteira, a resposta esta INTEIRA em um chunk, QUEBRADA entre dois
     chunks vizinhos, ou AUSENTE/espalhada?
  2. Para cada modo de busca, algum dos k chunks recuperados tem a resposta inteira?
  3. Com filtro de metadados: "+codigo" tira fase e selecao da pergunta por regras;
     "+esperado" usa o filtro_esperado anotado na pergunta (o teto: um filtro perfeito).
Uso: python src/avaliar_busca.py [--colecao wiki_c1200_o200] [-k 4] [--reranker modelo]
"""
import argparse
import time
import json
import re
import unicodedata

from collections import Counter

from comum import RAIZ, COLECAO_PADRAO
from metadados import comparar_filtro, filtro_da_pergunta
from recuperar import Recuperador

PASTA_AVALIACAO = RAIZ / "avaliacao"
# (modo, filtrar_ano, filtro de metadados, reranker)
CONFIGURACOES = [("vetorial", False, None, False), ("bm25", False, None, False), ("hibrida", False, None, False),
                 ("vetorial", True, None, False), ("bm25", True, None, False), ("hibrida", True, None, False),
                 ("hibrida", True, "codigo", False), ("hibrida", True, "esperado", False)]
COM_RERANKER = [("hibrida", True, None, True), ("hibrida", True, "codigo", True)]


def normalizar(texto):
    """Minusculas, sem acentos, e placares "7–1" ou "7-1" viram "7 x 1"."""
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"(\d)\s*[–—-]\s*(\d)", r"\1 x \2", texto)
    return re.sub(r"\s+", " ", texto)


def contem(texto, fatos):
    return all(any(normalizar(alt) in texto for alt in grupo) for grupo in fatos)


def situacao_na_base(textos, vizinhos, fatos):
    if any(contem(t, fatos) for t in textos):
        return "inteira"
    if any(contem(textos[a] + " " + textos[b], fatos) for a, b in vizinhos):
        return "quebrada"
    return "ausente"


def filtro_para(pergunta, filtro):
    """Argumentos de Recuperador.buscar para a configuracao: sem filtro, pelo codigo ou o esperado.
    Num esperado com duas selecoes ("Italia x Alemanha"), filtra pela primeira."""
    if filtro == "codigo":
        return filtro_da_pergunta(pergunta["pergunta"])
    if filtro == "esperado":
        esperado = dict(pergunta.get("filtro_esperado") or {})
        if isinstance(esperado.get("selecao"), list):
            esperado["selecao"] = esperado["selecao"][0]
        return esperado
    return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--colecao", default=COLECAO_PADRAO)
    parser.add_argument("-k", type=int, default=4)
    parser.add_argument("--reranker", help="modelo CrossEncoder do Hugging Face")
    args = parser.parse_args()

    perguntas = [p for p in json.loads((PASTA_AVALIACAO / "perguntas.json").read_text(encoding="utf-8"))
                 if p["fatos"] and p.get("origem") not in ("calculo", "varios_passos")]  # nao vem de um trecho so
    recuperador = Recuperador.criar(args.colecao, modelo_reranker=args.reranker, k=args.k)
    reranker, recuperador.reranker = recuperador.reranker, None
    configuracoes = CONFIGURACOES + (COM_RERANKER if reranker else [])

    docs = sorted(recuperador.documentos, key=lambda d: int(d.id))
    textos = [normalizar(d.page_content) for d in docs]
    vizinhos = [(i, i + 1) for i in range(len(docs) - 1) if docs[i].metadata["tipo"] == "artigo"
                and (docs[i].metadata["fonte"], docs[i].metadata["secao"])
                == (docs[i + 1].metadata["fonte"], docs[i + 1].metadata["secao"])]
    na_base = {p["id"]: situacao_na_base(textos, vizinhos, p["fatos"]) for p in perguntas}

    nomes = [f"{modo}{'+ano' if ano else ''}{f'+{filtro}' if filtro else ''}{'+rerank' if rerank else ''}"
             for modo, ano, filtro, rerank in configuracoes]
    largura = max(13, *map(len, nomes))
    acertos, posicoes, tempos, plano_b = {}, {}, {}, {}
    for (modo, ano, filtro, rerank), nome in zip(configuracoes, nomes):
        recuperador.modo, recuperador.filtrar_ano = modo, ano
        recuperador.reranker = reranker if rerank else None
        acertos[nome], posicoes[nome], plano_b[nome] = {}, [], 0
        inicio = time.time()
        for p in perguntas:
            documentos, usado = recuperador.buscar(p["pergunta"], **filtro_para(p, filtro))
            plano_b[nome] += usado["descartado"]
            achados = [normalizar(d.page_content) for d in documentos]
            certos = [i for i, t in enumerate(achados, 1) if contem(t, p["fatos"])]
            acertos[nome][p["id"]] = bool(certos)
            if certos:
                posicoes[nome].append(certos[0])
        tempos[nome] = (time.time() - inicio) / len(perguntas)

    print(f"colecao {args.colecao}, k={args.k}  (x = resposta inteira entre os {args.k} primeiros)\n")
    print(f"{'id':>3} {'na base':8} " + " ".join(f"{n:>{largura}}" for n in nomes))
    for p in perguntas:
        marcas = " ".join(f"{'x' if acertos[n][p['id']] else '.':>{largura}}" for n in nomes)
        print(f"{p['id']:>3} {na_base[p['id']]:8} {marcas}")
    totais = {n: sum(acertos[n].values()) for n in nomes}
    linha = lambda rotulo, valores: print(f"{rotulo:12} " + " ".join(f"{v:>{largura}}" for v in valores))  # noqa: E731
    linha("total", [f"{t}/{len(perguntas)}" for t in totais.values()])
    linha("%", [f"{100 * t // len(perguntas)}%" for t in totais.values()])
    # So o lote com filtro esperado (as perguntas feitas para a busca confundir fase ou selecao).
    lote = [p for p in perguntas if "filtro_esperado" in p]
    if lote:
        linha("lote filtro", [f"{sum(acertos[n][p['id']] for p in lote)}/{len(lote)}" for n in nomes])
    # Posicao media do primeiro trecho certo (1 = sempre no topo) e tempo de busca por pergunta.
    linha("posicao", [f"{sum(p) / max(len(p), 1):.2f}" for p in posicoes.values()])
    linha("s/pergunta", [f"{t:.2f}" for t in tempos.values()])
    linha("plano B", list(plano_b.values()))
    if lote:  # o filtro pelo codigo acerta o filtro esperado?
        comparacao = Counter(comparar_filtro(p["filtro_esperado"], filtro_da_pergunta(p["pergunta"])) for p in lote)
        print(f"\nfiltro pelo codigo x filtro esperado ({len(lote)} perguntas): {dict(comparacao)}")

    sufixo = f"_rerank-{args.reranker.split('/')[-1]}" if args.reranker else ""
    saida = PASTA_AVALIACAO / "resultados" / f"{args.colecao}_k{args.k}{sufixo}.json"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(json.dumps({"colecao": args.colecao, "k": args.k, "perguntas": len(perguntas),
                                 "na_base": na_base, "totais": totais, "acertos": acertos,
                                 "posicao_media": {n: sum(p) / max(len(p), 1) for n, p in posicoes.items()},
                                 "plano_b": plano_b},
                                ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
