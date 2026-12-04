"""Configuracoes compartilhadas: caminhos, modelo de embeddings e indice Chroma."""
import os
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

RAIZ = Path(__file__).resolve().parent.parent
PASTA_DADOS = RAIZ / "dados"
PASTA_INDICE = RAIZ / "indice"
MODELO_EMBEDDINGS = "intfloat/multilingual-e5-small"
# Escolhido na comparacao de chunking (ver README): 1200 caracteres, overlap de 200.
TAMANHO_PADRAO, OVERLAP_PADRAO = 1200, 200


def nome_colecao(tamanho, overlap, corte="paragrafo"):
    return f"wiki_c{tamanho}_o{overlap}" + ("" if corte == "paragrafo" else f"_{corte}")


COLECAO_PADRAO = nome_colecao(TAMANHO_PADRAO, OVERLAP_PADRAO)


def criar_embeddings(mostrar_progresso=False):
    from langchain_huggingface import HuggingFaceEmbeddings

    # O e5 foi treinado com estes prefixos: "passage: " no que e guardado,
    # "query: " na pergunta. Normalizar deixa os vetores com tamanho 1.
    return HuggingFaceEmbeddings(
        model_name=MODELO_EMBEDDINGS,
        show_progress=mostrar_progresso,
        encode_kwargs={"prompt": "passage: ", "normalize_embeddings": True, "batch_size": 16},
        query_encode_kwargs={"prompt": "query: ", "normalize_embeddings": True},
    )


def abrir_indice(colecao, embeddings):
    from langchain_chroma import Chroma

    return Chroma(
        collection_name=colecao,
        embedding_function=embeddings,
        persist_directory=str(PASTA_INDICE),
        collection_metadata={"hnsw:space": "cosine"},
    )
