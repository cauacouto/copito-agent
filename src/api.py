"""API do Agente das Copas (FastAPI): o modo agente atras de um endereco HTTP, e o site junto.

Rotas:
  GET  /api/saude      -> {"ok": true, "modelo": ...}
  GET  /api/copas      -> as 23 Copas (ano, campea, sede), para a linha do tempo
  GET  /api/uso        -> limites de hoje da pessoa e do site
  POST /api/perguntar  {"pergunta": "...", "historico": [{"pergunta", "resposta"}]}
  /                    -> o site (pasta front/), se existir

"componentes" sao dados estruturados para a interface desenhar (card de final, ranking).
Os numeros deles vem das funcoes de calculo, nunca do texto do modelo.

Limites (o plano gratuito do Groq da cerca de 200 mil tokens por dia NO TOTAL):
  por pessoa: LIMIT_PER_USER_REQUESTS perguntas por dia (padrao 15). A pessoa e um ID anonimo
              em cookie; o IP e um reforco (LIMIT_PER_IP_REQUESTS, padrao 45), para quem apaga o cookie.
  do site:    para em LIMIT_SITE_SAFETY (95%) de LIMIT_SITE_TOKENS (200000) tokens no dia.
  Tudo zera a meia-noite de Brasilia. Os contadores ficam na memoria: reiniciar a API zera.

Outras variaveis: LLM_PROVEDOR (local | groq), LLM_MODELO, CORS_ORIGENS (padrao: so o proprio site).

Rodar (na pasta src):  ..\\.venv\\Scripts\\uvicorn.exe api:app --port 8000
Documentacao interativa: http://127.0.0.1:8000/docs
"""
import os
import secrets
import threading
import time
from collections import Counter
from contextlib import ExitStack, asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import APIConnectionError, APIStatusError, RateLimitError
from pydantic import BaseModel, Field

from agente import NAO_ENCONTREI
from calculos import copas, dados_final, dados_ranking
from comum import RAIZ
from modo_agente import AgenteFerramentas
from recuperar import Recuperador
from servidor_llm import conectar_llm

PROVEDOR = os.environ.get("LLM_PROVEDOR", "local")
MODELO = os.environ.get("LLM_MODELO") or None
LIMITE_PESSOA = int(os.environ.get("LIMIT_PER_USER_REQUESTS", "15"))
LIMITE_IP = int(os.environ.get("LIMIT_PER_IP_REQUESTS", str(3 * LIMITE_PESSOA)))
TOKENS_SITE = int(os.environ.get("LIMIT_SITE_TOKENS", "200000"))
MARGEM_SITE = float(os.environ.get("LIMIT_SITE_SAFETY", "0.95"))
ORIGENS = [o.strip() for o in os.environ.get("CORS_ORIGENS", "").split(",") if o.strip()]
# Reranker (CrossEncoder) da busca: desligado por padrao. Ex.: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1
RERANKER = os.environ.get("BUSCA_RERANKER", "").strip() or None
PASTA_FRONT = RAIZ / "front"
BRASILIA = timezone(timedelta(hours=-3))  # sem horario de verao desde 2019
COOKIE = "copito_id"

estado = {}
# Uma pergunta por vez: o llama-server local tem 1 vaga, e no Groq isso tambem segura o
# consumo por minuto. Para um projeto de demonstracao basta.
trava = threading.Lock()
uso = {"dia": None, "pessoas": Counter(), "ips": Counter(), "tokens": 0}


@asynccontextmanager
async def ciclo_de_vida(app):
    # Carrega uma vez ao subir (busca, embeddings e conexao com o modelo) e fecha ao desligar.
    with ExitStack() as pilha:
        conexao = pilha.enter_context(conectar_llm(PROVEDOR, MODELO, tentativas=2))
        estado["agente"] = AgenteFerramentas(conexao, recuperador=Recuperador.criar(modelo_reranker=RERANKER))
        estado["modelo"] = conexao.modelo if conexao.remoto else "gemma local (llama.cpp)"
        yield
    estado.clear()


app = FastAPI(title="Agente da Copa", lifespan=ciclo_de_vida)
if ORIGENS:  # so preciso se o front estiver em outro endereco
    app.add_middleware(CORSMiddleware, allow_origins=ORIGENS, allow_credentials=True,
                       allow_methods=["GET", "POST"], allow_headers=["*"])
api = APIRouter(prefix="/api")


class Turno(BaseModel):
    pergunta: str = Field(max_length=300)
    resposta: str = Field(max_length=4000)


class Pedido(BaseModel):
    pergunta: str = Field(min_length=3, max_length=300, examples=["Quem venceu a final de 2026?"])
    historico: list[Turno] = Field(default_factory=list, max_length=20)


# ---------- limites ----------

def _agora():
    return datetime.now(BRASILIA)


def _zerar_se_mudou_o_dia():
    hoje = _agora().date()
    if uso["dia"] != hoje:
        uso.update(dia=hoje, pessoas=Counter(), ips=Counter(), tokens=0)


def _ip(request):
    """IP do visitante. Atras do proxy da hospedagem (Cloud Run) ele vem em X-Forwarded-For, e o proxy
    ACRESCENTA o IP que viu no fim da lista: o ultimo valor e o confiavel. O primeiro pode ter sido
    escrito pelo proprio visitante para driblar o limite por IP."""
    encaminhado = [ip.strip() for ip in request.headers.get("x-forwarded-for", "").split(",") if ip.strip()]
    return encaminhado[-1] if encaminhado else (request.client.host if request.client else "?")


def _pessoa(request, response):
    """ID anonimo em cookie (criado na primeira visita). Sem login, sem dado pessoal."""
    pessoa = request.cookies.get(COOKIE)
    if not pessoa or len(pessoa) > 64:
        pessoa = secrets.token_urlsafe(16)
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(COOKIE, pessoa, max_age=365 * 24 * 3600, httponly=True, samesite="lax", secure=https)
    return pessoa


def _uso(pessoa):
    meia_noite = datetime.combine(_agora().date() + timedelta(days=1), datetime.min.time(), BRASILIA)
    return {"user_requests_used": uso["pessoas"][pessoa], "user_requests_limit": LIMITE_PESSOA,
            "site_used_ratio": round(min(uso["tokens"] / (TOKENS_SITE * MARGEM_SITE), 1.0), 3),
            "resets_at": meia_noite.isoformat()}


def _bloqueio(pessoa, ip):
    if uso["tokens"] >= TOKENS_SITE * MARGEM_SITE:
        return "site_limit_reached"
    if uso["pessoas"][pessoa] >= LIMITE_PESSOA or uso["ips"][ip] >= LIMITE_IP:
        return "user_limit_reached"
    return None


def _limite(codigo, pessoa, response):
    """429 com o motivo e o uso. Devolver uma resposta pronta descarta os cabecalhos do
    `response` injetado: o cookie de uma pessoa nova e copiado a mao."""
    resposta = JSONResponse({"code": codigo, "usage": _uso(pessoa)}, status_code=429)
    for cabecalho in response.headers.getlist("set-cookie"):
        resposta.headers.append("set-cookie", cabecalho)
    return resposta


# ---------- respostas estruturadas ----------

def _componentes(trechos, citados):
    """Card de cada final consultada (final_de, chamada pelo modelo ou pela troca automatica de
    "vice-campea de 2018") e o ranking de titulos, se o agente usou ranking_titulos."""
    componentes, vistos = [], set()
    for n, doc in enumerate(trechos, 1):
        secao = doc.metadata.get("secao")
        if secao == "final_de":
            dados = dados_final(doc.metadata.get("argumentos", {}).get("ano"))
            if dados and dados["ano"] not in vistos:
                vistos.add(dados["ano"])
                componentes.append({"tipo": "final", "trecho": n, "citado": n in citados, **dados})
        elif secao == "ranking_titulos" and "ranking" not in vistos:
            vistos.add("ranking")
            componentes.append({"tipo": "ranking", "trecho": n, "citado": n in citados, **dados_ranking()})
    return componentes


def _sugestoes(componentes):
    """Proximas perguntas, so sobre o que a base cobre (nada de escalacoes)."""
    final = next((c for c in componentes if c["tipo"] == "final" and c["citado"]), None)
    if final:
        ano = final["ano"]
        anos = sorted(c["ano"] for c in copas())
        outra = anos[anos.index(ano) - 1] if anos.index(ano) > 0 else anos[1]
        campea = final["campea"]
        return [f"Artilheiros de {ano}", f"Jogos da campanha de {campea} em {ano}", f"Como foi a final de {outra}?"]
    if any(c["tipo"] == "ranking" for c in componentes):
        return ["Títulos do Brasil", "Maiores artilheiros", "Como foi a final de 2026?"]
    return ["Quem tem mais títulos?", "Como foi a final de 1970?", "Maiores artilheiros"]


# ---------- rotas ----------

@api.get("/saude")
def saude():
    return {"ok": "agente" in estado, "modelo": estado.get("modelo")}


@api.get("/copas")
def lista_copas():
    return copas()


@api.get("/uso")
def ver_uso(request: Request, response: Response):
    _zerar_se_mudou_o_dia()
    pessoa = _pessoa(request, response)
    return {**_uso(pessoa), "blocked": _bloqueio(pessoa, _ip(request))}


@api.post("/perguntar")
def perguntar(pedido: Pedido, request: Request, response: Response):
    _zerar_se_mudou_o_dia()
    pessoa, ip = _pessoa(request, response), _ip(request)
    codigo = _bloqueio(pessoa, ip)
    if codigo:
        return _limite(codigo, pessoa, response)
    inicio = time.time()
    with trava:
        try:
            r = estado["agente"].responder(pedido.pergunta.strip(), [t.model_dump() for t in pedido.historico])
        except RateLimitError:  # a cota do Groq acabou antes da nossa conta: fecha o site por hoje
            uso["tokens"] = max(uso["tokens"], TOKENS_SITE)
            return _limite("site_limit_reached", pessoa, response)
        except (APIConnectionError, APIStatusError):
            raise HTTPException(502, "Não foi possível falar com o modelo agora. Tente de novo.")
    uso["pessoas"][pessoa] += 1
    uso["ips"][ip] += 1
    uso["tokens"] += r.get("tokens", 0)
    citados = set(r["citados"])
    recusou = NAO_ENCONTREI in r["resposta"]
    componentes = [] if recusou else _componentes(r["trechos"], citados)
    return {
        "pergunta": pedido.pergunta,
        "resposta": r["resposta"],
        "encontrou": not recusou,
        "fontes": [{"n": n, "tipo": d.metadata.get("tipo", "artigo"), "fonte": d.metadata.get("fonte"),
                    "secao": d.metadata.get("secao"), "url": d.metadata.get("url"),
                    "texto": d.page_content, "citada": n in citados}
                   for n, d in enumerate(r["trechos"], 1)],
        "componentes": componentes,
        "sugestoes": _sugestoes(componentes),
        "passos": r["rota"]["passos"],
        "verificacao": r["verificacao"],
        "modelo": estado["modelo"],
        "tokens": r.get("tokens", 0),
        "segundos": round(time.time() - inicio, 1),
        "usage": _uso(pessoa),
    }


app.include_router(api)
if PASTA_FRONT.exists():  # o site: index.html, css e js, no mesmo endereco da API
    app.mount("/", StaticFiles(directory=PASTA_FRONT, html=True), name="front")
