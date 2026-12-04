"""Mostra os chunks recuperados para uma ou mais perguntas (sem modelo de resposta).

Uso: python src/buscar.py "pergunta 1" "pergunta 2" [-k 4] [--colecao wiki_c800_o150]
"""
import argparse

from comum import abrir_indice, criar_embeddings, nome_colecao


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("perguntas", nargs="+")
    parser.add_argument("-k", type=int, default=4)
    parser.add_argument("--colecao", default=nome_colecao(800, 150))
    args = parser.parse_args()

    indice = abrir_indice(args.colecao, criar_embeddings())
    for pergunta in args.perguntas:
        print(f"\n? {pergunta}")
        for posicao, (doc, distancia) in enumerate(indice.similarity_search_with_score(pergunta, k=args.k), 1):
            m = doc.metadata
            texto = doc.page_content.split("\n", 1)[-1].replace("\n", " ")
            # Similaridade de cosseno = 1 - distancia; quanto mais perto de 1, mais parecido.
            print(f"  {posicao}. {1 - distancia:.3f} [{m['tipo']}] {m['fonte']} > {m['secao']}")
            print(f"     {texto[:220]}{'...' if len(texto) > 220 else ''}")


if __name__ == "__main__":
    main()
