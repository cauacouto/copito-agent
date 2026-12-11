"""Teste da API (src/api.py) com um agente falso: rotas, cards, sugestoes e limites diarios.

Nao chama modelo nem gasta cota. Uso: .\\.venv\\Scripts\\python.exe testes\\teste_api.py
"""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.update(LIMIT_PER_USER_REQUESTS="3", LIMIT_SITE_TOKENS="10000", LIMIT_SITE_SAFETY="0.95")

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.documents import Document  # noqa: E402

import api  # noqa: E402

TOKENS_POR_PERGUNTA = 2000


class AgenteFalso:
    def __init__(self, *args, **kwargs):
        self.historicos = []

    def responder(self, pergunta, historico=None):
        self.historicos.append(historico)
        calculo = {"tipo": "calculo", "fonte": "Cálculo sobre a base", "url": "dados/"}
        trechos = [Document(page_content="final de 2026", metadata={**calculo, "secao": "final_de",
                                                                     "argumentos": {"ano": 2026}}),
                   Document(page_content="ranking", metadata={**calculo, "secao": "ranking_titulos",
                                                              "argumentos": {}})]
        return {"resposta": "A Espanha venceu a final de 2026 [1].", "trechos": trechos, "citados": [1],
                "rota": {"tipo": "agente", "passos": []}, "verificacao": "ok", "tokens": TOKENS_POR_PERGUNTA}


class ConexaoFalsa:
    remoto, modelo = True, "modelo-falso"


@contextmanager
def conectar_falso(*args, **kwargs):
    yield ConexaoFalsa()


api.conectar_llm = conectar_falso
api.AgenteFerramentas = AgenteFalso
recuperadores_criados = []
api.Recuperador.criar = staticmethod(lambda *a, **k: recuperadores_criados.append(k))


def zerar():
    api.uso.update(dia=None)


with TestClient(api.app) as cliente:
    assert cliente.get("/api/saude").json() == {"ok": True, "modelo": "modelo-falso"}

    copas = cliente.get("/api/copas").json()
    assert len(copas) == 23 and copas[0] == {"ano": 2026, "campea": "Espanha",
                                             "sede": ["Canadá", "Estados Unidos", "México"]}, copas[0]
    assert next(c for c in copas if c["ano"] == 1954)["campea"] == "Alemanha Ocidental"

    # Resposta: card da final (com sede), ranking, sugestoes, uso, cookie anonimo
    zerar()
    r = cliente.post("/api/perguntar", json={"pergunta": "Quem venceu a final de 2026?",
                                             "historico": [{"pergunta": "Oi", "resposta": "E aí [1]"}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert "copito_id" in cliente.cookies
    final, ranking = d["componentes"]
    assert final["tipo"] == "final" and final["citado"] and final["placar"] == [1, 0]
    assert final["sede"] == ["Canadá", "Estados Unidos", "México"] and final["titulo_numero"] == 2
    assert ranking["tipo"] == "ranking" and not ranking["citado"] and ranking["itens"][0]["selecao"] == "Brasil"
    assert d["sugestoes"] == ["Artilheiros de 2026", "Jogos da campanha de Espanha em 2026",
                              "Como foi a final de 2022?"], d["sugestoes"]
    assert d["usage"]["user_requests_used"] == 1 and d["usage"]["user_requests_limit"] == 3
    assert api.estado["agente"].historicos[-1] == [{"pergunta": "Oi", "resposta": "E aí [1]"}]

    # Pergunta invalida
    assert cliente.post("/api/perguntar", json={"pergunta": "ab"}).status_code == 422

    # Limite por pessoa: 3 perguntas; a 4a e bloqueada com o motivo
    cliente.post("/api/perguntar", json={"pergunta": "Pergunta 2"})
    cliente.post("/api/perguntar", json={"pergunta": "Pergunta 3"})
    r = cliente.post("/api/perguntar", json={"pergunta": "Pergunta 4"})
    assert r.status_code == 429 and r.json()["code"] == "user_limit_reached", r.text
    assert cliente.get("/api/uso").json()["blocked"] == "user_limit_reached"

    # Outra pessoa (cookie novo, mesmo IP) ainda pergunta: o IP tem limite maior
    outro = TestClient(api.app)
    assert outro.post("/api/perguntar", json={"pergunta": "Pergunta 5"}).status_code == 200

    # Limite do site: 10000 x 95% = 9500 tokens; com 2000 por pergunta, a 5a ja passou
    zerar()
    pessoas = [TestClient(api.app) for _ in range(6)]
    codigos = [p.post("/api/perguntar", json={"pergunta": "Pergunta do site"}).status_code for p in pessoas]
    assert codigos == [200, 200, 200, 200, 200, 429], codigos
    r = pessoas[0].post("/api/perguntar", json={"pergunta": "De novo"})
    assert r.json()["code"] == "site_limit_reached" and r.json()["usage"]["site_used_ratio"] == 1.0

    # Virou o dia: tudo zera
    zerar()
    assert cliente.post("/api/perguntar", json={"pergunta": "Novo dia"}).status_code == 200
    assert "resets_at" in cliente.get("/api/uso").json()

# Reranker: desligado por padrao (BUSCA_RERANKER ausente); com o nome do modelo, vai para a busca.
assert recuperadores_criados[0].get("modelo_reranker") is None, recuperadores_criados
api.RERANKER = "modelo-de-reranker"
with TestClient(api.app):
    pass
assert recuperadores_criados[-1]["modelo_reranker"] == "modelo-de-reranker", recuperadores_criados

print("teste da API: tudo certo")
