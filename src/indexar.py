"""Corta os textos em chunks, gera os embeddings e grava tudo no Chroma.

Uso: python src/indexar.py [--tamanho 1200] [--overlap 200]
Cada combinacao de tamanho e overlap vira uma colecao separada, para comparar.
"""
import argparse
import json
import re
import time
from collections import Counter

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from comum import OVERLAP_PADRAO, PASTA_DADOS, TAMANHO_PADRAO, abrir_indice, criar_embeddings, nome_colecao
from metadados import fase_de_secao, selecoes_citadas

TITULO_SECAO = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)
IGNORAR = re.compile(r"^(Refer[eê]ncias|Notas|Notas e refer[eê]ncias|Liga[cç][oõ]es externas|"
                     r"Ver tamb[eé]m|Bibliografia|Leitura adicional)$", re.I)
MINIMO_CARACTERES = 40
# O divisor tenta o primeiro separador; se o pedaco ainda for grande, tenta o proximo.
# O overlap so aparece quando um chunk e montado juntando pedacos menores: cortando
# por paragrafo ele e raro; cortando por frase ele quase sempre acontece.
SEPARADORES = {
    "paragrafo": ["\n\n", "\n", ". ", " ", ""],
    "frase": [". ", "\n", " ", ""],
}


def secoes(texto):
    """Gera (caminho, corpo) de cada secao. A introducao tem caminho vazio."""
    partes = TITULO_SECAO.split(texto)
    yield [], partes[0]
    caminho = []
    for marca, titulo, corpo in zip(partes[1::3], partes[2::3], partes[3::3]):
        nivel = len(marca) - 2  # "==" e nivel 0, "===" e nivel 1...
        caminho = caminho[:nivel] + [titulo]
        yield caminho, corpo


def ano_de(chave):
    achado = re.search(r"\d{4}", chave)
    return int(achado[0]) if achado else 0


def enriquecer(metadata, texto):
    """Copia dos metadados com "fase" e "selecoes" (as selecoes que o texto cita).
    Cada chave so entra quando tem valor: o Chroma nao aceita None nem lista vazia.
    Os artigos proprios das finais ("Final da Copa do Mundo FIFA de 1998") sao todos sobre a
    final, mesmo em secoes como "Pos-jogo"; menos "Caminho(s) ate a final", que conta as fases
    anteriores."""
    secao = metadata.get("secao", "")
    fase = fase_de_secao(secao)
    if (not fase and metadata.get("fonte", "").startswith("Final da Copa")
            and not re.search(r"caminhos? at[eé] a final", secao, re.I)):
        fase = "final"
    extras = {"fase": fase, "selecoes": selecoes_citadas(texto)}
    return metadata | {chave: valor for chave, valor in extras.items() if valor}


def documentos_dos_artigos(divisor):
    documentos = []
    for arquivo in sorted((PASTA_DADOS / "artigos").glob("*.json")):
        artigo = json.loads(arquivo.read_text(encoding="utf-8"))
        texto = re.sub(r"\[\s*carece de fontes\s*\]\s*\??", "", artigo["texto"])
        for caminho, corpo in secoes(texto):
            corpo = corpo.strip()
            if any(IGNORAR.match(t) for t in caminho) or len(corpo) < MINIMO_CARACTERES:
                continue
            secao = " > ".join(caminho) or "Introdução"
            # O cabecalho vai junto do texto: um chunk solto ("Pele cabeceou...")
            # nao diz de que Copa esta falando.
            cabecalho = f"{artigo['titulo']} > {secao}"
            for pedaco in divisor.split_text(corpo):
                documentos.append(Document(
                    page_content=f"{cabecalho}\n{pedaco}",
                    # as selecoes vem so do texto: o cabecalho e o mesmo em toda a secao
                    metadata=enriquecer({"tipo": "artigo", "fonte": artigo["titulo"], "secao": secao,
                                         "ano": ano_de(artigo["chave"]), "url": artigo["url"]}, pedaco),
                ))
    return documentos


def documentos_das_partidas():
    """Cada jogo ja e uma frase curta e completa: vira um chunk sozinho."""
    documentos = []
    for arquivo in sorted((PASTA_DADOS / "partidas").glob("*.json")):
        copa = json.loads(arquivo.read_text(encoding="utf-8"))
        for partida in copa["partidas"]:
            documentos.append(Document(
                page_content=partida["frase"],
                metadata=enriquecer({"tipo": "partida", "fonte": copa["titulo"], "secao": partida["fase"],
                                     "ano": copa["ano"], "url": copa["url"]}, partida["frase"]),
            ))
    return documentos


def documentos_da_artilharia():
    """Frases de artilharia extraidas do HTML (o texto puro perde os nomes)."""
    documentos = []
    for arquivo in sorted((PASTA_DADOS / "artilharia").glob("*.json")):
        copa = json.loads(arquivo.read_text(encoding="utf-8"))
        for frase in copa["frases"]:
            documentos.append(Document(
                page_content=frase,
                metadata=enriquecer({"tipo": "artilharia", "fonte": copa["titulo"], "secao": "Artilharia",
                                     "ano": copa["ano"], "url": copa["url"]}, frase),
            ))
    return documentos


def mostrar_overlap(documentos):
    """Conta quantos pares de chunks vizinhos repetem um trecho e mostra um exemplo."""
    pares, repetidos, exemplo = 0, [], None
    for anterior, atual in zip(documentos, documentos[1:]):
        if (anterior.metadata["fonte"], anterior.metadata["secao"]) != (atual.metadata["fonte"], atual.metadata["secao"]):
            continue
        pares += 1
        fim = anterior.page_content.split("\n", 1)[1]
        inicio = atual.page_content.split("\n", 1)[1]
        comum = next((fim[i:] for i in range(len(fim) - 20) if inicio.startswith(fim[i:])), "")
        if comum:
            repetidos.append(len(comum))
            exemplo = exemplo or (fim, inicio, comum)
    media = sum(repetidos) // len(repetidos) if repetidos else 0
    print(f"vizinhos com overlap: {len(repetidos)} de {pares} ({100 * len(repetidos) // max(pares, 1)}%), "
          f"trecho repetido medio {media} caracteres")
    if exemplo:
        fim, inicio, comum = exemplo
        print(f"  exemplo: fim do chunk 1 ...{fim[-120:]!r}")
        print(f"           inicio do 2   {inicio[:120]!r}...")


def mostrar_metadados(documentos):
    """Conta os trechos por fase e os que ficaram sem selecao, por tipo (para conferir as regras)."""
    fases, sem_selecao = Counter(), Counter()
    for d in documentos:
        fases[(d.metadata["tipo"], d.metadata.get("fase", "-"))] += 1
        if "selecoes" not in d.metadata:
            sem_selecao[d.metadata["tipo"]] += 1
    print("trechos por (tipo, fase):", dict(sorted(fases.items())))
    print("trechos sem selecao citada:", dict(sem_selecao))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tamanho", type=int, default=TAMANHO_PADRAO)
    parser.add_argument("--overlap", type=int, default=OVERLAP_PADRAO)
    parser.add_argument("--corte", choices=SEPARADORES, default="paragrafo")
    args = parser.parse_args()

    divisor = RecursiveCharacterTextSplitter(
        chunk_size=args.tamanho,
        chunk_overlap=args.overlap,
        separators=SEPARADORES[args.corte],
        keep_separator="end",
    )
    artigos = documentos_dos_artigos(divisor)
    partidas = documentos_das_partidas()
    artilharia = documentos_da_artilharia()
    documentos = artigos + partidas + artilharia

    tamanhos = sorted(len(d.page_content) for d in artigos)
    print(f"chunks de artigos: {len(artigos)} (tamanho medio {sum(tamanhos) // len(tamanhos)}, "
          f"menor {tamanhos[0]}, maior {tamanhos[-1]} caracteres, com cabecalho)")
    print(f"chunks de partidas: {len(partidas)}")
    print(f"chunks de artilharia: {len(artilharia)}")
    mostrar_overlap(artigos)
    mostrar_metadados(documentos)

    colecao = nome_colecao(args.tamanho, args.overlap, args.corte)
    print(f"\ngerando embeddings para a colecao {colecao}...")
    inicio = time.time()
    embeddings = criar_embeddings(mostrar_progresso=True)
    indice = abrir_indice(colecao, embeddings)
    indice.delete_collection()  # recomeca do zero ao reindexar
    indice = abrir_indice(colecao, embeddings)
    indice.add_documents(documentos, ids=[str(i) for i in range(len(documentos))])
    print(f"{len(documentos)} chunks indexados em {time.time() - inicio:.0f} s")


if __name__ == "__main__":
    main()
