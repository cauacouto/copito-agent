"""Template de chat revisado para o llama-server (em vez do template embutido no modelo).

Todo .gguf traz um template Jinja (chave "tokenizer.chat_template") que monta o prompt a partir das
mensagens e das ferramentas. Com --jinja, o llama-server o executa sem perguntar. Um template
adulterado poderia, por exemplo, colar instrucoes escondidas em todo prompt ou mudar as ferramentas,
sem nada aparecer no nosso codigo. Por isso o servidor usa um arquivo revisado por nos
(src/templates/), conferido pelo SHA-256 antes de subir; se o arquivo mudar, ele nao sobe.

Uso:
  python src/template_chat.py extrair modelos/X.gguf src/templates/X.jinja   # tira o embutido, para revisar
  python src/template_chat.py comparar modelos/X.gguf src/templates/X.jinja  # o embutido mudou desde a revisao?
"""
import hashlib
import struct
import sys
from pathlib import Path

PASTA_TEMPLATES = Path(__file__).resolve().parent / "templates"

# Templates revisados: modelo (.gguf) -> (arquivo em src/templates, SHA-256 do arquivo revisado).
REVISADOS = {
    # Revisado em 2026-12-07: so formata mensagens e ferramentas nos tokens do Gemma; nenhuma instrucao
    # em linguagem natural, URL ou acesso a internos do Python.
    "gemma-4-E2B-it-Q4_0.gguf": ("gemma-4-E2B-it.jinja",
                                 "0a2c8073c878ab1da004bee933a998606537bbb62016310352c7285c3f01c5b5"),
}

# Tipos de valor do formato GGUF (versao 3)
_ESCALARES = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
_STRING, _ARRAY = 8, 9


def _ler(arquivo, formato):
    return struct.unpack(formato, arquivo.read(struct.calcsize(formato)))[0]


def _string(arquivo):
    return arquivo.read(_ler(arquivo, "<Q")).decode("utf-8", errors="replace")


def _pular(arquivo, tipo):
    if tipo in _ESCALARES:
        arquivo.read(struct.calcsize(_ESCALARES[tipo]))
    elif tipo == _STRING:
        arquivo.seek(_ler(arquivo, "<Q"), 1)
    elif tipo == _ARRAY:
        subtipo, quantidade = _ler(arquivo, "<I"), _ler(arquivo, "<Q")
        if subtipo in _ESCALARES:
            arquivo.seek(quantidade * struct.calcsize(_ESCALARES[subtipo]), 1)
        else:
            for _ in range(quantidade):
                _pular(arquivo, subtipo)
    else:
        raise ValueError(f"tipo GGUF desconhecido: {tipo}")


def template_embutido(caminho_gguf):
    """Le so o cabecalho do .gguf (sem carregar o modelo nem executar o template)."""
    with open(caminho_gguf, "rb") as arquivo:
        if arquivo.read(4) != b"GGUF":
            raise ValueError(f"{caminho_gguf} nao e um arquivo GGUF")
        versao, _tensores, pares = _ler(arquivo, "<I"), _ler(arquivo, "<Q"), _ler(arquivo, "<Q")
        if versao < 2:
            raise ValueError(f"GGUF versao {versao} nao suportada")
        for _ in range(pares):
            chave, tipo = _string(arquivo), _ler(arquivo, "<I")
            if chave == "tokenizer.chat_template" and tipo == _STRING:
                return _string(arquivo)
            _pular(arquivo, tipo)
    return None


def sha256(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def template_revisado(modelo):
    """Caminho do template revisado do modelo, conferido pelo hash. Erro se nao houver ou se mudou."""
    nome = Path(modelo).name
    if nome not in REVISADOS:
        raise RuntimeError(f"Nao ha template revisado para {nome}: extraia com src/template_chat.py, "
                           f"revise e registre em REVISADOS.")
    arquivo, esperado = REVISADOS[nome]
    caminho = PASTA_TEMPLATES / arquivo
    if not esperado:
        raise RuntimeError(f"O template {arquivo} ainda nao foi revisado (sem hash em REVISADOS).")
    atual = sha256(caminho)
    if atual != esperado:
        raise RuntimeError(f"O template {caminho} mudou desde a revisao (SHA-256 {atual[:12]}..., "
                           f"esperado {esperado[:12]}...). Revise de novo antes de usar.")
    return caminho


if __name__ == "__main__":
    acao, gguf, destino = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    embutido = template_embutido(gguf)
    if embutido is None:
        sys.exit(f"{gguf.name} nao tem template embutido")
    if acao == "extrair":
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(embutido.encode("utf-8"))  # bytes exatos, sem converter quebras de linha
        print(f"{len(embutido)} caracteres -> {destino}\nSHA-256: {sha256(destino)}")
    elif acao == "comparar":
        igual = embutido.encode("utf-8") == destino.read_bytes()
        print("o embutido e igual ao revisado" if igual else "o embutido MUDOU: revise antes de trocar")
