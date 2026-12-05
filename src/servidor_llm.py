"""Inicia o llama-server com o modelo local e encerra ao sair do bloco `with`."""
import subprocess
import time
import urllib.request
from contextlib import contextmanager

from comum import RAIZ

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
