"""Extrai o pais-sede de cada Copa do quadro de informacoes do artigo (linha "Anfitriao").

No HTML a linha e assim:  <th>Anfitrião</th> <td>[bandeira] Coreia do Sul [bandeira] Japão</td>
Cada pais e um link; as bandeiras sao imagens sem texto. Grava dados/sedes.json.
"""
import json

from baixar_artigos import ANOS, PASTA_ARTIGOS
from extrair_partidas import abrir_html, limpar

PASTA_HTML = PASTA_ARTIGOS.parent / "html"
ARQUIVO_SEDES = PASTA_ARTIGOS.parent / "sedes.json"


def sede(ano):
    sopa = abrir_html(PASTA_HTML / f"{ano}.json")
    rotulo = next(th for th in sopa.select("table.infobox th") if limpar(th.get_text(" ")) == "Anfitrião")
    celula = rotulo.find_next_sibling("td")
    paises = [limpar(a.get_text(" ")) for a in celula.select("a") if limpar(a.get_text(" "))]
    return paises or [limpar(celula.get_text(" "))]


def main():
    artigos = {ano: json.loads((PASTA_ARTIGOS / f"{ano}.json").read_text(encoding="utf-8")) for ano in ANOS}
    sedes = {str(ano): {"sede": sede(ano), "url": artigos[ano]["url"], "licenca": artigos[ano]["licenca"]}
             for ano in ANOS}
    ARQUIVO_SEDES.write_text(json.dumps(sedes, ensure_ascii=False, indent=1), encoding="utf-8")
    for ano, dados in sedes.items():
        print(ano, " / ".join(dados["sede"]))


if __name__ == "__main__":
    main()
