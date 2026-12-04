"""Mede a busca com as perguntas de avaliacao/perguntas.json.

Para cada pergunta com resposta, os "fatos" sao grupos de trechos que precisam
aparecer juntos (basta uma alternativa de cada grupo). O script responde:
  1. Na base inteira, a resposta esta INTEIRA em um chunk, QUEBRADA entre dois
     chunks vizinhos, ou AUSENTE/espalhada?
  2. Para cada modo de busca, algum dos k chunks recuperados tem a resposta inteira?
Uso: python src/avaliar_busca.py [--colecao wiki_c800_o150] [-k 4]
"""
import argparse
import json
import re
import unicodedata

from comum import RAIZ, nome_colecao
from recuperar import Recuperador

PASTA_AVALIACAO = RAIZ / "avaliacao"
CONFIGURACOES = [("vetorial", False), ("bm25", False), ("hibrida", False),
                 ("vetorial", True), ("bm25", True), ("hibrida", True)]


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--colecao", default=nome_colecao(800, 150))
    parser.add_argument("-k", type=int, default=4)
    args = parser.parse_args()

    perguntas = [p for p in json.loads((PASTA_AVALIACAO / "perguntas.json").read_text(encoding="utf-8"))
                 if p["fatos"]]
    recuperador = Recuperador.criar(args.colecao, k=args.k)

    docs = sorted(recuperador.documentos, key=lambda d: int(d.id))
    textos = [normalizar(d.page_content) for d in docs]
    vizinhos = [(i, i + 1) for i in range(len(docs) - 1) if docs[i].metadata["tipo"] == "artigo"
                and (docs[i].metadata["fonte"], docs[i].metadata["secao"])
                == (docs[i + 1].metadata["fonte"], docs[i + 1].metadata["secao"])]
    na_base = {p["id"]: situacao_na_base(textos, vizinhos, p["fatos"]) for p in perguntas}

    nomes = [f"{m}{'+ano' if f else ''}" for m, f in CONFIGURACOES]
    acertos = {}
    for (modo, filtrar), nome in zip(CONFIGURACOES, nomes):
        recuperador.modo, recuperador.filtrar_ano = modo, filtrar
        acertos[nome] = {}
        for p in perguntas:
            achados = [normalizar(d.page_content) for d in recuperador.invoke(p["pergunta"])]
            acertos[nome][p["id"]] = any(contem(t, p["fatos"]) for t in achados)

    print(f"colecao {args.colecao}, k={args.k}  (x = resposta inteira entre os {args.k} primeiros)\n")
    print(f"{'id':>3} {'na base':8} " + " ".join(f"{n:>13}" for n in nomes))
    for p in perguntas:
        marcas = " ".join(f"{'x' if acertos[n][p['id']] else '.':>13}" for n in nomes)
        print(f"{p['id']:>3} {na_base[p['id']]:8} {marcas}")
    totais = {n: sum(acertos[n].values()) for n in nomes}
    print(f"{'total':12} " + " ".join(f"{f'{t}/{len(perguntas)}':>13}" for t in totais.values()))
    print(f"{'%':12} " + " ".join(f"{f'{100 * t // len(perguntas)}%':>13}" for t in totais.values()))

    saida = PASTA_AVALIACAO / "resultados" / f"{args.colecao}_k{args.k}.json"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(json.dumps({"colecao": args.colecao, "k": args.k, "perguntas": len(perguntas),
                                 "na_base": na_base, "totais": totais, "acertos": acertos},
                                ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
