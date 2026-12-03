"""Teste de compatibilidade: embeddings (e5-small) + Chroma nesta maquina."""
import time

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

inicio = time.time()
# O e5 foi treinado com os prefixos "query: " e "passage: ".
embeddings = HuggingFaceEmbeddings(
    model_name="intfloat/multilingual-e5-small",
    encode_kwargs={"prompt": "passage: ", "normalize_embeddings": True},
    query_encode_kwargs={"prompt": "query: ", "normalize_embeddings": True},
)
print(f"modelo carregado em {time.time() - inicio:.1f} s")

frases = [
    "A final da Copa de 1950 foi vencida pelo Uruguai contra o Brasil no Maracana.",
    "A Copa de 1970 foi disputada no Mexico.",
    "A primeira Copa do Mundo aconteceu no Uruguai em 1930.",
]
banco = Chroma.from_texts(frases, embeddings)

pergunta = "Onde foi o primeiro mundial?"
inicio = time.time()
for doc, distancia in banco.similarity_search_with_score(pergunta, k=3):
    print(f"{distancia:.3f}  {doc.page_content}")
print(f"busca em {time.time() - inicio:.2f} s")

inicio = time.time()
embeddings.embed_documents(frases * 100)
print(f"300 frases vetorizadas em {time.time() - inicio:.1f} s")
