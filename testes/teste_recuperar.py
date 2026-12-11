"""Teste dos filtros do Recuperador (ano, fase, selecao) e do plano B.

Usa um Chroma em memoria com embeddings falsos (sem o e5) e poucos trechos: o que se testa
e o filtro, no Chroma e no BM25, nao a qualidade da busca.
Uso: .\\.venv\\Scripts\\python.exe testes\\teste_recuperar.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import chromadb  # noqa: E402
from langchain_chroma import Chroma  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402

from recuperar import Recuperador, tokens  # noqa: E402


def partida(texto, ano, fase, *selecoes):
    return Document(page_content=texto, metadata={"tipo": "partida", "fonte": f"Copa de {ano}", "secao": fase,
                                                  "ano": ano, "fase": fase, "selecoes": list(selecoes)})


docs = [
    partida("Alemanha 1 x 0 Argentina, placar da final de 2014", 2014, "final", "Alemanha", "Argentina"),
    partida("Alemanha 7 x 1 Brasil, placar da semifinal de 2014", 2014, "semifinal", "Alemanha", "Brasil"),
    partida("Argentina 0 x 0 Países Baixos, placar da semifinal de 2014", 2014, "semifinal", "Argentina", "Países Baixos"),
    partida("Brasil 3 x 1 Croácia, placar do grupo A de 2014", 2014, "grupos", "Brasil", "Croácia"),
    partida("Espanha 1 x 0 Países Baixos, placar da final de 2010", 2010, "final", "Espanha", "Países Baixos"),
    partida("Países Baixos 3 x 2 Uruguai, placar da semifinal de 2010", 2010, "semifinal", "Países Baixos", "Uruguai"),
    Document(page_content="Copa de 2014 > Estádios: o Maracanã recebeu o placar da final",
             metadata={"tipo": "artigo", "fonte": "Copa de 2014", "secao": "Estádios", "ano": 2014}),
    Document(page_content="James Rodríguez (Colômbia) fez 6 gols, placar de artilheiro em 2014",
             metadata={"tipo": "artilharia", "fonte": "Copa de 2014", "secao": "Artilharia", "ano": 2014,
                       "selecoes": ["Colômbia"]}),
]
for i, d in enumerate(docs):
    d.id = str(i)

indice = Chroma(client=chromadb.EphemeralClient(), collection_name="teste_filtros",
                embedding_function=DeterministicFakeEmbedding(size=64))
indice.add_documents(docs, ids=[d.id for d in docs])
r = Recuperador(indice=indice, documentos=docs, bm25=BM25Okapi([tokens(d.page_content) for d in docs]))

docs_, info = r.buscar("placar Alemanha 2014", fase="semifinal")
assert docs_ and all(d.metadata["fase"] == "semifinal" and d.metadata["ano"] == 2014 for d in docs_), docs_
assert info == {"anos": [2014], "fase": "semifinal", "selecao": None, "descartado": False}, info

docs_, info = r.buscar("placar 2014", selecao="Brasil")
assert docs_ and all("Brasil" in d.metadata.get("selecoes", []) for d in docs_), docs_

docs_, info = r.buscar("placar", anos={2010}, fase="final")
assert [d.page_content for d in docs_] == ["Espanha 1 x 0 Países Baixos, placar da final de 2010"], docs_

docs_, info = r.buscar("placar", selecao="holanda")  # sinonimo: vira o nome da base
assert info["selecao"] == "Países Baixos" and all("Países Baixos" in d.metadata["selecoes"] for d in docs_)

docs_, info = r.buscar("placar 2014", fase="dezesseis_avos")  # nenhum trecho com essa fase: plano B
assert docs_ and info["descartado"] is True and info["anos"] == [2014], info
assert all(d.metadata["ano"] == 2014 for d in docs_)

docs_, info = r.buscar("placar 2014", selecao="Seleção Inventada")  # nome que nao existe: ignorado
assert docs_ and info["selecao"] is None and info["descartado"] is False, info

docs_, info = r.buscar("placar 2014", fase="finais")  # fora do enum, mas normaliza
assert info["fase"] == "final"

docs_, info = r.buscar("placar 2014", fase="mata-mata")  # nao normaliza: ignorado
assert info["fase"] is None and docs_

docs_, info = r.buscar("placar", anos={1930})  # sem fase/selecao nao ha plano B: o ano continua valendo
assert docs_ == [] and info["descartado"] is False

assert [d.page_content for d in r.invoke("placar 2014")] == [d.page_content for d in r.buscar("placar 2014")[0]]
print("teste_recuperar: ok")
