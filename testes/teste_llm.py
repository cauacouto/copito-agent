"""Teste de compatibilidade: llama-server + Qwen3 + LangChain nesta maquina."""
import subprocess
import time
import urllib.request
from pathlib import Path

from langchain_openai import ChatOpenAI

RAIZ = Path(__file__).resolve().parent.parent
SERVIDOR = RAIZ / "ferramentas" / "llama.cpp" / "llama-server.exe"
MODELO = RAIZ / "modelos" / "gemma-4-E2B-it-Q4_0.gguf"
PORTA = 8089

TRECHO = (
    "A Copa do Mundo de 1950 foi disputada no Brasil. O jogo decisivo aconteceu no "
    "Maracana, em 16 de julho. O Brasil abriu o placar com Friaca, mas o Uruguai virou "
    "para 2 a 1, com gols de Schiaffino e Ghiggia, e conquistou o titulo. "
)

log = open(RAIZ / "testes" / "llama-server.log", "w", encoding="utf-8")
servidor = subprocess.Popen(
    [str(SERVIDOR), "-m", str(MODELO), "--host", "127.0.0.1", "--port", str(PORTA),
     "-c", "4096", "-t", "4", "--jinja", "--reasoning-budget", "0"],
    stdout=log, stderr=subprocess.STDOUT,
)
try:
    inicio = time.time()
    while True:
        if servidor.poll() is not None:
            raise SystemExit(f"servidor encerrou com codigo {servidor.returncode}")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/health", timeout=2)
            break
        except OSError:
            if time.time() - inicio > 300:
                raise SystemExit("servidor nao ficou pronto em 5 min")
            time.sleep(2)
    print(f"servidor pronto em {time.time() - inicio:.0f} s")

    llm = ChatOpenAI(base_url=f"http://127.0.0.1:{PORTA}/v1", api_key="local",
                     model="qwen3", temperature=0, max_tokens=200, timeout=900)
    # Trecho repetido para simular ~4 chunks de contexto.
    prompt = (f"Use apenas o contexto para responder em portugues.\n\n"
              f"Contexto: {TRECHO * 10}\n\nPergunta: Quem venceu a Copa de 1950 e por qual placar?")
    inicio = time.time()
    resposta = llm.invoke(prompt)
    total = time.time() - inicio
    print(f"resposta: {resposta.content}")
    print(f"tempo total: {total:.1f} s")
    print(f"tokens: {resposta.usage_metadata}")
finally:
    servidor.terminate()
    servidor.wait(timeout=30)
    log.close()
