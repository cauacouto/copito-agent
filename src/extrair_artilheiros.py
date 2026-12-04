"""Extrai a lista de artilheiros de cada Copa do HTML renderizado.

No texto puro da Wikipedia essa lista perde os nomes ("5 gols ... 4 gols ...").
No HTML ela vem assim, depois do titulo "Artilharia":
  <dl>5 gols (1)</dl>  <ul><li>[bandeira title="Pais"] FRA Nome</li></ul>  <dl>4 gols</dl> ...
e termina na lista de "Gols contra".
Grava dados/artilharia/AAAA.json e confere a soma com os gols das partidas.
"""
import json
import re

from bs4 import BeautifulSoup

from baixar_artigos import ANOS, PASTA_ARTIGOS
from extrair_partidas import PASTA_PARTIDAS, abrir_html, limpar

PASTA_HTML = PASTA_ARTIGOS.parent / "html"
PASTA_ARTILHARIA = PASTA_ARTIGOS.parent / "artilharia"
GOLS = re.compile(r"^(\d+)\s+gol(?:\(o\))?s?\b", re.I)  # "5 gols", "1 gol", "2 gol(o)s"


def jogador(li):
    bandeira = li.select_one("span[typeof='mw:File'] a[title], a.mw-file-description[title], img[alt]")
    pais = (bandeira.get("title") or bandeira.get("alt") or "") if bandeira else ""
    nome = re.sub(r"^[A-Z]{3}\s+", "", limpar(li.get_text(" ")))  # tira a sigla "FRA"
    return {"jogador": nome, "pais": pais}


def tabela_jogador_gols(el):
    """Formato de 1978 e 1982: tabela com colunas Jogador | Selecao | Gols."""
    linhas = [[limpar(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in el.find_all("tr")]
    if not linhas or not {"Jogador", "Gols"} <= set(linhas[0]):
        return None
    col = {nome: i for i, nome in enumerate(linhas[0])}
    return [{"jogador": l[col["Jogador"]], "pais": l[col["Seleção"]] if "Seleção" in col else "",
             "gols": int(l[col["Gols"]])} for l in linhas[1:] if len(l) == len(linhas[0]) and l[col["Gols"]].isdigit()]


def extrair(ano):
    """Devolve (artilheiros, gols contra). Percorre a secao em ordem: cada "N gols"
    vale para os jogadores (<li>) que vem depois, onde quer que estejam."""
    sopa = abrir_html(PASTA_HTML / f"{ano}.json")
    titulo = next((h for h in sopa.find_all(["h2", "h3", "h4"]) if re.search(r"artilh", h.get_text(), re.I)), None)
    if titulo is None:
        return [], 0
    inicio = titulo.find_parent("div", class_="mw-heading") or titulo
    artilheiros, gols, contra, na_lista_contra = [], None, 0, False
    for el in inicio.find_next_siblings():
        if el.name == "div" and "mw-heading" in el.get("class", []):
            break  # proxima secao
        tabela = tabela_jogador_gols(el) if el.name == "table" else None
        if tabela is not None:
            artilheiros += tabela
            continue
        for no in el.descendants:
            if isinstance(no, str):
                if no.find_parent("li"):
                    continue
                texto = limpar(no)
                # So titulos curtos ("Gols contra", "1 gol contra"), nao frases comuns.
                if len(texto) < 40 and re.search(r"\bgols?[\s-]+contra", texto, re.I):
                    na_lista_contra = True
                achado = GOLS.match(texto)
                if achado:
                    gols = int(achado[1])
            elif no.name == "li" and gols is not None:
                if na_lista_contra:
                    contra += gols
                    continue
                j = jogador(no)
                if j["jogador"]:
                    artilheiros.append(j | {"gols": gols})
    return artilheiros, contra


def montar_frases(ano, artilheiros, limite=1100):
    """Uma frase para o artilheiro e frases por numero de gols, cada uma com ate ~limite caracteres."""
    if not artilheiros:
        return []
    nome = lambda a: f"{a['jogador']} ({a['pais']})" if a["pais"] else a["jogador"]
    maximo = max(a["gols"] for a in artilheiros)
    lideres = [a for a in artilheiros if a["gols"] == maximo]
    frases = [f"Copa do Mundo de {ano}, artilharia: o artilheiro (maior goleador) da Copa foi "
              f"{' e '.join(nome(a) for a in lideres)}, com {maximo} gols."]
    for gols in sorted({a["gols"] for a in artilheiros}, reverse=True):
        cabecalho = f"Copa do Mundo de {ano}, artilharia, jogadores com {gols} {'gol' if gols == 1 else 'gols'}: "
        atual = []
        for a in (a for a in artilheiros if a["gols"] == gols):
            if atual and len(cabecalho) + len("; ".join(atual + [nome(a)])) > limite:
                frases.append(cabecalho + "; ".join(atual) + ".")
                atual = []
            atual.append(nome(a))
        frases.append(cabecalho + "; ".join(atual) + ".")
    return frases


def main():
    PASTA_ARTILHARIA.mkdir(exist_ok=True)
    print(f"{'ano':5} {'jogadores':>9} {'gols deles':>10} {'contra':>6} {'gols nos jogos':>14} {'diferenca':>9}  artilheiro")
    for ano in ANOS:
        artilheiros, contra = extrair(ano)
        copa = json.loads((PASTA_PARTIDAS / f"{ano}.json").read_text(encoding="utf-8"))
        nos_jogos = sum(p["gols_time1"] + p["gols_time2"] for p in copa["partidas"])
        deles = sum(a["gols"] for a in artilheiros)
        frases = montar_frases(ano, artilheiros)
        (PASTA_ARTILHARIA / f"{ano}.json").write_text(json.dumps(
            {"ano": ano, "titulo": copa["titulo"], "url": copa["url"], "licenca": copa["licenca"],
             "artilheiros": artilheiros, "frases": frases}, ensure_ascii=False, indent=2), encoding="utf-8")
        lider = frases[0].split("foi ", 1)[-1] if frases else "-"
        # Gols dos artilheiros + gols contra deveriam fechar com os gols das partidas.
        print(f"{ano:5} {len(artilheiros):9} {deles:10} {contra:6} {nos_jogos:14} {nos_jogos - deles - contra:9}  {lider[:55]}")


if __name__ == "__main__":
    main()
