"""Mede a busca com as perguntas de avaliacao/perguntas.json.

Para cada pergunta com resposta, os "fatos" sao grupos de trechos que precisam
aparecer juntos (basta uma alternativa de cada grupo). O script responde:
  1. Na base inteira, a resposta esta INTEIRA em um chunk, QUEBRADA entre dois
     chunks vizinhos, ou AUSENTE/espalhada?
  2. Entre os k chunks recuperados, algum tem a resposta inteira?
Uso: python src/avaliar_busca.py [--colecao wiki_c800_o150] [-k 4]
"""
import argparse
import json
import re
import unicodedata

from comum import RAIZ, abrir_indice, criar_embeddings, nome_colecao

PASTA_AVALIACAO = RAIZ / "avaliacao"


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


def cortes_no_meio(documentos, metadados):
    """Chunks de artigo cujo texto termina sem pontuacao final (frase cortada)."""
    corpos = [d.split("\n", 1)[-1].rstrip() for d, m in zip(documentos, metadados) if m["tipo"] == "artigo"]
    cortados = [c for c in corpos if c and c[-1] not in '.!?:;)"»”']
    return len(cortados), len(corpos), cortados[:2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--colecao", default=nome_colecao(800, 150))
    parser.add_argument("-k", type=int, default=4)
    args = parser.parse_args()

    perguntas = json.loads((PASTA_AVALIACAO / "perguntas.json").read_text(encoding="utf-8"))
    indice = abrir_indice(args.colecao, criar_embeddings())
    base = indice.get(include=["documents", "metadatas"])
    ordem = sorted(range(len(base["ids"])), key=lambda i: int(base["ids"][i]))
    documentos = [base["documents"][i] for i in ordem]
    metadados = [base["metadatas"][i] for i in ordem]
    textos = [normalizar(d) for d in documentos]
    vizinhos = [(i, i + 1) for i in range(len(textos) - 1)
                if metadados[i]["tipo"] == "artigo"
                and (metadados[i]["fonte"], metadados[i]["secao"]) == (metadados[i + 1]["fonte"], metadados[i + 1]["secao"])]

    resultados = []
    print(f"colecao {args.colecao}, k={args.k}\n")
    print(f"{'id':>3}  {'na base':9} {'busca':10} pergunta")
    for p in perguntas:
        achados = indice.similarity_search(p["pergunta"], k=args.k)
        recuperados = [normalizar(d.page_content) for d in achados]
        linha = {"id": p["id"], "pergunta": p["pergunta"],
                 "recuperados": [f"{d.metadata['fonte']} > {d.metadata['secao']}" for d in achados]}
        if p["fatos"]:
            linha["na_base"] = situacao_na_base(textos, vizinhos, p["fatos"])
            if any(contem(t, p["fatos"]) for t in recuperados):
                linha["busca"] = "acertou"
            elif contem(" ".join(recuperados), p["fatos"]):
                linha["busca"] = "em partes"  # os k chunks juntos cobrem a resposta
            else:
                linha["busca"] = "errou"
        else:
            linha["na_base"], linha["busca"] = "-", "sem resposta"
        resultados.append(linha)
        print(f"{p['id']:>3}  {linha['na_base']:9} {linha['busca']:10} {p['pergunta']}")

    com_resposta = [r for r in resultados if r["na_base"] != "-"]
    acertos = sum(r["busca"] == "acertou" for r in com_resposta)
    contagem = {s: sum(r["na_base"] == s for r in com_resposta) for s in ("inteira", "quebrada", "ausente")}
    cortados, total, exemplos = cortes_no_meio(documentos, metadados)
    print(f"\nbusca: resposta inteira entre os {args.k} primeiros em {acertos} de {len(com_resposta)} "
          f"({100 * acertos // len(com_resposta)}%)")
    print(f"na base: {contagem}")
    print(f"chunks de artigo que terminam no meio de uma frase: {cortados} de {total} ({100 * cortados // total}%)")
    for e in exemplos:
        print(f"  ex.: ...{e[-120:]}")

    saida = PASTA_AVALIACAO / "resultados" / f"{args.colecao}_k{args.k}.json"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(json.dumps({"colecao": args.colecao, "k": args.k, "acertos": acertos,
                                 "com_resposta": len(com_resposta), "na_base": contagem,
                                 "chunks_cortados": [cortados, total], "perguntas": resultados},
                                ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
