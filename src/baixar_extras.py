"""Baixa os artigos das finais e a pagina renderizada (HTML) de cada Copa.

Artigos das finais: dados/artigos/final-AAAA.json (mesmo formato dos demais).
HTML renderizado: dados/html/AAAA.json (cache local, fora do Git). E pedido na
mesma revisao usada no texto, para os dois baterem.
"""
import json
import re
import time
from datetime import date

from baixar_artigos import ANOS, PASTA_ARTIGOS, consultar

PASTA_HTML = PASTA_ARTIGOS.parent / "html"


def salvar(caminho, dados):
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def baixar_final(ano):
    destino = PASTA_ARTIGOS / f"final-{ano}.json"
    if destino.exists():
        return
    pagina = consultar(action="query", prop="extracts|revisions", explaintext="1", rvprop="ids",
                       titles=f"Final da Copa do Mundo FIFA de {ano}")["query"]["pages"][0]
    revisao = pagina["revisions"][0]["revid"]
    salvar(destino, {
        "chave": f"final-{ano}",
        "titulo": pagina["title"],
        "revisao": revisao,
        "url": f"https://pt.wikipedia.org/w/index.php?oldid={revisao}",
        "baixado_em": date.today().isoformat(),
        "licenca": "CC BY-SA 4.0",
        "texto": pagina["extract"],
    })
    print(f"final {ano}: '{pagina['title']}', {len(pagina['extract'])} caracteres")
    time.sleep(2)


def baixar_html(ano):
    destino = PASTA_HTML / f"{ano}.json"
    if destino.exists():
        return
    artigo = json.loads((PASTA_ARTIGOS / f"{ano}.json").read_text(encoding="utf-8"))
    parametros = {"action": "parse", "oldid": artigo["revisao"], "prop": "text"}
    salvar(destino, {"revisao": artigo["revisao"], "html": consultar(**parametros)["parse"]["text"]})
    print(f"html {ano} salvo")
    time.sleep(2)


def baixar_grupos(ano):
    """De 2006 a 2022 os jogos da fase de grupos ficam em uma pagina por grupo."""
    pagina = json.loads((PASTA_HTML / f"{ano}.json").read_text(encoding="utf-8"))["html"]
    padrao = rf'title="(Copa do Mundo FIFA de {ano} [-\u2013] Grupo ([A-H]))"'
    titulos = {letra: titulo for titulo, letra in re.findall(padrao, pagina)}
    for letra, titulo in sorted(titulos.items()):
        destino = PASTA_HTML / f"{ano}-grupo-{letra}.json"
        if destino.exists():
            continue
        resposta = consultar(action="parse", page=titulo, prop="text|revid")["parse"]
        salvar(destino, {"titulo": titulo, "revisao": resposta["revid"], "html": resposta["text"]})
        print(f"html {ano} grupo {letra} salvo")
        time.sleep(2)


def main():
    PASTA_HTML.mkdir(parents=True, exist_ok=True)
    for ano in ANOS:
        baixar_final(ano)
        baixar_html(ano)
        if 2006 <= ano <= 2022:
            baixar_grupos(ano)


if __name__ == "__main__":
    main()
