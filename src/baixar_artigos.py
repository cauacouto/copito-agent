"""Baixa da Wikipedia em portugues o artigo geral e o de cada Copa (1930 a 2026).

Cada artigo vira um JSON em dados/artigos/ com o texto puro (secoes marcadas com
"== Titulo ==") e os dados necessarios para citar a fonte (licenca CC BY-SA).
"""
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

API = "https://pt.wikipedia.org/w/api.php"
PASTA_ARTIGOS = Path(__file__).resolve().parent.parent / "dados" / "artigos"
ANOS = [1930, 1934, 1938] + list(range(1950, 2027, 4))
TITULOS = {"geral": "Copa do Mundo FIFA"} | {str(a): f"Copa do Mundo FIFA de {a}" for a in ANOS}


def consultar(**parametros):
    parametros |= {"format": "json", "formatversion": "2", "redirects": "1"}
    pedido = urllib.request.Request(
        f"{API}?{urllib.parse.urlencode(parametros)}",
        headers={"User-Agent": "estudo-rag/0.1"},
    )
    for tentativa in range(5):
        try:
            with urllib.request.urlopen(pedido, timeout=60) as resposta:
                return json.load(resposta)
        except OSError as erro:
            if tentativa == 4:
                raise
            espera = 10 * (tentativa + 1)
            print(f"  falha ({erro}); nova tentativa em {espera} s")
            time.sleep(espera)


def main():
    PASTA_ARTIGOS.mkdir(parents=True, exist_ok=True)
    print(f"{'chave':6} {'texto':>7} {'secoes':>6} {'vazias':>6} {'tabelas':>7} {'modelos de jogo':>15}")
    for chave, titulo in TITULOS.items():
        pagina = consultar(action="query", prop="extracts|revisions", explaintext="1",
                           rvprop="ids|content", rvslots="main", titles=titulo)["query"]["pages"][0]
        if pagina.get("missing") or not pagina.get("extract"):
            print(f"{chave:6} NAO ENCONTRADO: {titulo}")
            continue
        texto = pagina["extract"]
        revisao = pagina["revisions"][0]
        fonte = revisao["slots"]["main"]["content"]
        artigo = {
            "chave": chave,
            "titulo": pagina["title"],
            "revisao": revisao["revid"],
            "url": f"https://pt.wikipedia.org/w/index.php?oldid={revisao['revid']}",
            "baixado_em": date.today().isoformat(),
            "licenca": "CC BY-SA 4.0",
            "texto": texto,
        }
        (PASTA_ARTIGOS / f"{chave}.json").write_text(
            json.dumps(artigo, ensure_ascii=False, indent=2), encoding="utf-8")

        # Diagnostico do que o texto puro deixa de fora.
        partes = re.split(r"^(={2,6})\s*(.*?)\s*\1\s*$", texto, flags=re.M)
        niveis = [len(m) for m in partes[1::3]]
        corpos = [c.strip() for c in partes[3::3]]
        # Vazia = sem texto proprio e sem subsecao logo abaixo.
        vazias = sum(1 for i, c in enumerate(corpos)
                     if not c and not (i + 1 < len(niveis) and niveis[i + 1] > niveis[i]))
        tabelas = len(re.findall(r"^\s*:*\{\|", fonte, flags=re.M))
        jogos = len(re.findall(r"\{\{\s*(?:footballbox|football box|footebox|caixa de jogo|jogo de futebol|partida|jogo)\b",
                               fonte, flags=re.I))
        print(f"{chave:6} {len(texto):7} {len(corpos):6} {vazias:6} {tabelas:7} {jogos:15}")
        time.sleep(1)


if __name__ == "__main__":
    main()
