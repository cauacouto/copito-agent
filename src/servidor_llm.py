"""Conexao com o modelo de linguagem: local (llama-server) ou uma API compativel com a da OpenAI.

local: inicia o llama-server com o modelo .gguf e encerra ao sair do bloco `with`.
groq:  usa a API do Groq (modelos open source maiores, plano gratuito com limite por
       minuto). A chave vem da variavel GROQ_API_KEY ou do arquivo .env na raiz do
       projeto (fora do Git), numa linha GROQ_API_KEY=...
"""
import os
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass

from langchain_openai import ChatOpenAI

from comum import RAIZ
from template_chat import template_revisado

SERVIDOR = RAIZ / "ferramentas" / "llama.cpp" / "llama-server.exe"
MODELO = RAIZ / "modelos" / "gemma-4-E2B-it-Q4_0.gguf"  # modelo padrao
PORTA = 8089


def _pronto(url):
    try:
        urllib.request.urlopen(f"{url}/health", timeout=2)
        return True
    except OSError:
        return False


@contextmanager
def servidor_llm(modelo=MODELO, porta=PORTA, contexto=4096, pensar=False, vagas=1):
    """Devolve o endereco da API compativel com a da OpenAI (usada pelo LangChain)."""
    url = f"http://127.0.0.1:{porta}"
    if _pronto(url):  # ja existe um servidor rodando: reaproveita
        yield f"{url}/v1"
        return
    log = open(RAIZ / "llama-server.log", "w", encoding="utf-8")
    processo = subprocess.Popen(
        [str(SERVIDOR), "-m", str(modelo), "--host", "127.0.0.1", "--port", str(porta),
         # Cada vaga guarda o prompt da ultima chamada: com 2, o roteador e a resposta
         # nao apagam o cache um do outro. O contexto total fica igual e e dividido entre
         # as vagas (2 x 2048): dobra-lo empurrou o modelo para fora da RAM de 8 GB.
         "-c", str(contexto), "-np", str(vagas), "-t", "4", "--jinja",
         # Template de chat revisado por nos, conferido pelo SHA-256, no lugar do embutido no
         # modelo (que o --jinja executaria sem perguntar). Ver src/template_chat.py.
         "--chat-template-file", str(template_revisado(modelo)),
         # Sem pensar: resposta direta e mais rapida. Pensando: o servidor separa o
         # raciocinio (reasoning_content) da resposta final (content).
         "--reasoning-budget", "400" if pensar else "0",
         "--reasoning-budget-message", "Vou responder agora."],
        stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        inicio = time.time()
        while not _pronto(url):
            if processo.poll() is not None:
                raise RuntimeError(f"llama-server encerrou (codigo {processo.returncode}); veja llama-server.log")
            if time.time() - inicio > 300:
                raise RuntimeError("llama-server nao ficou pronto em 5 minutos")
            time.sleep(2)
        yield f"{url}/v1"
    finally:
        processo.terminate()
        processo.wait(timeout=30)
        log.close()


# provedor -> (endereco da API, variavel com a chave, modelo padrao)
PROVEDORES = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
}


@dataclass(frozen=True)
class ConexaoLLM:
    """Onde esta o modelo. O resto do codigo so chama .chat(): nao sabe se e local ou remoto."""
    url: str
    chave: str = "local"
    modelo: str = "local"
    remoto: bool = False
    tentativas: int = 8  # novas tentativas em 429 (remoto); a API web usa menos, para nao travar

    def chat(self, max_tokens, **opcoes):
        if self.remoto:
            # Modelos que raciocinam (gpt-oss, qwen3) gastam tokens pensando antes de responder:
            # com o limite de 250 do Gemma, a resposta final sairia vazia.
            max_tokens = max(max_tokens, 2048)
        # max_retries: o plano gratuito devolve 429 ao passar do limite por minuto; o cliente
        # da OpenAI espera o tempo que a API pede e tenta de novo.
        return ChatOpenAI(base_url=self.url, api_key=self.chave, model=self.modelo, temperature=0,
                          max_tokens=max_tokens, timeout=900, max_retries=self.tentativas if self.remoto else 2, **opcoes)


def _chave(variavel):
    if os.environ.get(variavel):
        return os.environ[variavel]
    arquivo = RAIZ / ".env"
    if arquivo.exists():
        for linha in arquivo.read_text(encoding="utf-8-sig").splitlines():
            nome, _, valor = linha.partition("=")
            if nome.strip() == variavel and valor.strip():
                return valor.strip().strip('"').strip("'")
    raise RuntimeError(f"Falta a chave: defina {variavel} no ambiente ou numa linha {variavel}=... "
                       f"do arquivo {arquivo}")


@contextmanager
def conectar_llm(provedor="local", modelo=None, pensar=False, vagas=1, tentativas=8):
    """provedor 'local': modelo = arquivo .gguf em modelos/; remoto: modelo = nome na API."""
    if provedor == "local":
        with servidor_llm(MODELO.parent / (modelo or MODELO.name), pensar=pensar, vagas=vagas) as url:
            yield ConexaoLLM(url)  # o llama-server serve um modelo so: o nome enviado nao importa
        return
    url, variavel, padrao = PROVEDORES[provedor]
    yield ConexaoLLM(url, chave=_chave(variavel), modelo=modelo or padrao, remoto=True, tentativas=tentativas)
