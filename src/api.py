"""API do Agente das Copas (FastAPI): o modo agente atras de um endereco HTTP, para o front.

Rotas:
  GET  /saude       -> {"ok": true, "modelo": ...}
  POST /perguntar   {"pergunta": "..."} -> resposta, fontes, componentes, passos

"componentes" sao dados estruturados para a interface desenhar (ex.: o card de uma final).
Os numeros deles vem das funcoes de calculo, nunca do texto do modelo.

Configuracao por variaveis de ambiente:
  LLM_PROVEDOR   local (padrao, llama-server) ou groq (chave em GROQ_API_KEY ou no .env)
  LLM_MODELO     opcional: .gguf local ou nome do modelo na API
  LIMITE_POR_IP  perguntas por IP por dia (padrao 30): o plano gratuito do Groq da ~120 por dia
  CORS_ORIGENS   enderecos do front separados por virgula (padrao *)

Rodar (na pasta src):  ..\\.venv\\Scripts\\uvicorn.exe api:app --port 8000
Documentacao interativa: http://127.0.0.1:8000/docs
"""
import os
import threading
import time
from collections import Counter
from contextlib import ExitStack, asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from openai import APIConnectionError, APIStatusError, RateLimitError
from pydantic import BaseModel, Field

from agente import NAO_ENCONTREI
from calculos import dados_final
from modo_agente import AgenteFerramentas
from recuperar import Recuperador
from servidor_llm import conectar_llm

PROVEDOR = os.environ.get("LLM_PROVEDOR", "local")
MODELO = os.environ.get("LLM_MODELO") or None
LIMITE_POR_IP = int(os.environ.get("LIMITE_POR_IP", "30"))
ORIGENS = [o.strip() for o in os.environ.get("CORS_ORIGENS", "*").split(",") if o.strip()]

estado = {}
# Uma pergunta por vez: o llama-server local tem 1 vaga, e no Groq isso tambem segura o
# consumo por minuto. Para um projeto de demonstracao basta.
trava = threading.Lock()
usos = Counter()  # (ip, dia) -> perguntas feitas


@asynccontextmanager
async def ciclo_de_vida(app):
    # Carrega uma vez ao subir (busca, embeddings e conexao com o modelo) e fecha ao desligar.
    with ExitStack() as pilha:
        conexao = pilha.enter_context(conectar_llm(PROVEDOR, MODELO, tentativas=2))
        estado["agente"] = AgenteFerramentas(conexao, recuperador=Recuperador.criar())
        estado["modelo"] = conexao.modelo if conexao.remoto else "gemma local (llama.cpp)"
        yield
    estado.clear()


app = FastAPI(title="Agente das Copas", lifespan=ciclo_de_vida)
app.add_middleware(CORSMiddleware, allow_origins=ORIGENS, allow_methods=["GET", "POST"], allow_headers=["*"])


class Pedido(BaseModel):
    pergunta: str = Field(min_length=3, max_length=300, examples=["Quem venceu a final de 2026?"])


def _ip(request):
    # Atras do proxy da hospedagem o IP real vem no cabecalho X-Forwarded-For.
    encaminhado = request.headers.get("x-forwarded-for", "")
    return encaminhado.split(",")[0].strip() or (request.client.host if request.client else "?")


def _componentes(trechos, citados):
    """Um card por final consultada pelo agente (final_de, chamada pelo modelo ou pela troca
    automatica de "vice-campea de 2014" pelo nome)."""
    componentes, vistos = [], set()
    for n, doc in enumerate(trechos, 1):
        if doc.metadata.get("secao") != "final_de":
            continue
        ano = doc.metadata.get("argumentos", {}).get("ano")
        dados = dados_final(ano)
        if dados and dados["ano"] not in vistos:
            vistos.add(dados["ano"])
            componentes.append({"tipo": "final", "trecho": n, "citado": n in citados, **dados})
    return componentes


@app.get("/saude")
def saude():
    return {"ok": "agente" in estado, "modelo": estado.get("modelo")}


@app.post("/perguntar")
def perguntar(pedido: Pedido, request: Request):
    chave = (_ip(request), date.today())
    if usos[chave] >= LIMITE_POR_IP:
        raise HTTPException(429, f"Limite de {LIMITE_POR_IP} perguntas por dia atingido. Volte amanhã.")
    usos[chave] += 1
    inicio = time.time()
    with trava:
        try:
            r = estado["agente"].responder(pedido.pergunta.strip())
        except RateLimitError:
            raise HTTPException(503, "O modelo atingiu o limite de uso do plano gratuito. Tente mais tarde.")
        except (APIConnectionError, APIStatusError):
            raise HTTPException(502, "Não foi possível falar com o modelo agora. Tente de novo.")
    citados = set(r["citados"])
    recusou = NAO_ENCONTREI in r["resposta"]
    return {
        "pergunta": pedido.pergunta,
        "resposta": r["resposta"],
        "encontrou": not recusou,
        "fontes": [{"n": n, "tipo": d.metadata.get("tipo", "artigo"), "fonte": d.metadata.get("fonte"),
                    "secao": d.metadata.get("secao"), "url": d.metadata.get("url"),
                    "texto": d.page_content, "citada": n in citados}
                   for n, d in enumerate(r["trechos"], 1)],
        "componentes": [] if recusou else _componentes(r["trechos"], citados),
        "passos": r["rota"]["passos"],
        "verificacao": r["verificacao"],
        "modelo": estado["modelo"],
        "segundos": round(time.time() - inicio, 1),
    }
