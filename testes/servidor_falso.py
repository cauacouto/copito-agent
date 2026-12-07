"""Site + API com um agente falso de respostas prontas, para ver o front sem modelo nem cota.

Uso: .\\.venv\\Scripts\\python.exe testes\\servidor_falso.py   e abra http://127.0.0.1:8010
Perguntas que ele entende: "final de AAAA" (card da final), "títulos" (ranking), "lista"
(resposta com lista), "erro" (simula falha). O resto recebe uma resposta generica.
Variaveis: DEMORA (segundos de "Procurando", padrao 2.5), LIMIT_PER_USER_REQUESTS (padrao 5).
"""
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.setdefault("LIMIT_PER_USER_REQUESTS", "5")

import uvicorn  # noqa: E402
from langchain_core.documents import Document  # noqa: E402

import api  # noqa: E402
from calculos import dados_final  # noqa: E402

DEMORA = float(os.environ.get("DEMORA", "2.5"))
CALCULO = {"tipo": "calculo", "fonte": "Cálculo sobre a base", "url": "dados/"}
LISTA = """As finais decididas na prorrogação foram:
- **1934**: Itália 2 × 1 Tchecoslováquia
- **1966**: Inglaterra 4 × 2 Alemanha Ocidental
- **1978**: Argentina 3 × 1 Países Baixos
- **2010**: Espanha 1 × 0 Países Baixos
- **2014**: Alemanha 1 × 0 Argentina
- **2026**: Espanha 1 × 0 Argentina

Outras 3 finais terminaram nos pênaltis: 1994, 2006 e 2022 [1]."""


class AgenteFalso:
    def __init__(self, *args, **kwargs):
        pass

    def responder(self, pergunta, historico=None):
        time.sleep(DEMORA)
        texto, trechos = pergunta.lower(), []
        ano = re.search(r"\b(19[3-9]\d|20[0-2]\d)\b", texto)
        if "erro" in texto:
            raise RuntimeError("falha simulada")
        if "lista" in texto or "prorroga" in texto:
            resposta = LISTA
            trechos = [Document(page_content="final de 2026", metadata={**CALCULO, "secao": "final_de", "argumentos": {"ano": 2026}})]
        elif ano and dados_final(ano.group(1)):
            f = dados_final(ano.group(1))
            extra = f", nos pênaltis por {f['penaltis'][0]} a {f['penaltis'][1]}" if f["penaltis"] else (
                " na prorrogação" if f["prorrogacao"] else "")
            resposta = (f"A final de {f['ano']} terminou {f['campea']} {f['placar'][0]} × {f['placar'][1]} "
                        f"{f['vice']}{extra} [1].")
            trechos = [Document(page_content=f["frase"], metadata={**CALCULO, "secao": "final_de", "argumentos": {"ano": f["ano"]}})]
        elif "títulos" in texto or "titulos" in texto:
            resposta = "São 8 seleções campeãs em 23 Copas. O Brasil lidera com 5 títulos [1]."
            trechos = [Document(page_content="ranking", metadata={**CALCULO, "secao": "ranking_titulos", "argumentos": {}})]
        else:
            resposta = ("O **Maracanaço** foi a vitória do Uruguai por 2 × 1 sobre o Brasil, no Maracanã, "
                        "no jogo decisivo de 1950 [1].")
            trechos = [Document(page_content="Copa de 1950", metadata={"tipo": "artigo", "fonte": "Copa do Mundo FIFA de 1950",
                                                                      "secao": "Quadrangular final",
                                                                      "url": "https://pt.wikipedia.org/wiki/Copa_do_Mundo_FIFA_de_1950"})]
        return {"resposta": resposta, "trechos": trechos, "citados": [1] if trechos else [],
                "rota": {"tipo": "agente", "passos": []}, "verificacao": "ok", "tokens": 1500}


class ConexaoFalsa:
    remoto, modelo = True, "agente falso (demonstração)"


@contextmanager
def conectar_falso(*args, **kwargs):
    yield ConexaoFalsa()


api.conectar_llm = conectar_falso
api.AgenteFerramentas = AgenteFalso
api.Recuperador.criar = staticmethod(lambda *a, **k: None)

if __name__ == "__main__":
    uvicorn.run(api.app, host="127.0.0.1", port=int(os.environ.get("PORTA", "8010")))
