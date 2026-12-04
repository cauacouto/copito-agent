"""Recuperadores: vetorial (semantico), por palavras-chave (BM25) e hibrido (RRF).

Todos podem filtrar pelos anos de Copa citados na pergunta.
"""
import re
import unicodedata
from typing import Any

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from rank_bm25 import BM25Okapi

from comum import COLECAO_PADRAO, abrir_indice, criar_embeddings

ANOS_COPA = {1930, 1934, 1938} | set(range(1950, 2027, 4))
PALAVRAS_VAZIAS = set("a o as os de da do das dos e em no na nos nas um uma que qual quais quem "
                      "como por para com foi foram se ao aos pelo pela ou".split())
RRF_K = 60  # constante usual da Reciprocal Rank Fusion


def tokens(texto):
    """Palavras em minusculas, sem acento e sem palavras vazias (para o BM25)."""
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return [p for p in re.findall(r"\w+", texto) if p not in PALAVRAS_VAZIAS]


def anos_citados(pergunta):
    return {int(a) for a in re.findall(r"\b(?:19|20)\d\d\b", pergunta) if int(a) in ANOS_COPA}


class Recuperador(BaseRetriever):
    indice: Any
    documentos: list[Document]
    bm25: Any
    modo: str = "hibrida"  # "vetorial", "bm25" ou "hibrida"
    filtrar_ano: bool = True
    k: int = 4
    candidatos: int = 20  # quantos de cada lista entram na fusao
    reranker: Any = None  # CrossEncoder opcional que reordena os candidatos da busca hibrida
    candidatos_rerank: int = 12  # quantos candidatos o reranker le antes de escolher os k

    @classmethod
    def criar(cls, colecao=COLECAO_PADRAO, modelo_reranker=None, **opcoes):
        indice = abrir_indice(colecao, criar_embeddings())
        base = indice.get(include=["documents", "metadatas"])
        documentos = [Document(page_content=t, metadata=m, id=i)
                      for i, t, m in zip(base["ids"], base["documents"], base["metadatas"])]
        bm25 = BM25Okapi([tokens(d.page_content) for d in documentos])
        reranker = None
        if modelo_reranker:
            from sentence_transformers import CrossEncoder
            reranker = CrossEncoder(modelo_reranker, max_length=512)
        return cls(indice=indice, documentos=documentos, bm25=bm25, reranker=reranker, **opcoes)

    def _vetorial(self, pergunta, anos):
        filtro = {"ano": {"$in": sorted(anos)}} if anos else None
        return self.indice.similarity_search(pergunta, k=self.candidatos, filter=filtro)

    def _palavras(self, pergunta, anos):
        notas = self.bm25.get_scores(tokens(pergunta))
        ordem = sorted(range(len(notas)), key=lambda i: -notas[i])
        if anos:
            ordem = [i for i in ordem if self.documentos[i].metadata["ano"] in anos]
        return [self.documentos[i] for i in ordem[:self.candidatos] if notas[i] > 0]

    def _get_relevant_documents(self, query, *, run_manager=None):
        anos = anos_citados(query) if self.filtrar_ano else set()
        if self.modo == "vetorial":
            return self._vetorial(query, anos)[:self.k]
        if self.modo == "bm25":
            return self._palavras(query, anos)[:self.k]
        # RRF: cada lista da 1/(60 + posicao) a cada chunk; quem vai bem nas duas sobe.
        notas, por_texto = {}, {}
        for lista in (self._vetorial(query, anos), self._palavras(query, anos)):
            for posicao, doc in enumerate(lista, 1):
                notas[doc.page_content] = notas.get(doc.page_content, 0) + 1 / (RRF_K + posicao)
                por_texto[doc.page_content] = doc
        ordem = sorted(notas, key=lambda t: -notas[t])
        if self.reranker is None:
            return [por_texto[t] for t in ordem[:self.k]]
        # Reranker: le cada par (pergunta, trecho) junto e da uma nota de relevancia.
        # E mais preciso que comparar vetores, mas caro: por isso so nos melhores candidatos.
        candidatos = ordem[:self.candidatos_rerank]
        relevancia = self.reranker.predict([(query, t) for t in candidatos])
        reordenados = sorted(zip(candidatos, relevancia), key=lambda par: -par[1])
        return [por_texto[t] for t, _ in reordenados[:self.k]]
