"""Converte os quadros de partida de cada Copa em frases.

Le dados/html/AAAA.json e grava dados/partidas/AAAA.json. Cada quadro e uma tabela:
  linha 1: data | time 1 | placar | time 2 | estadio
  linha 2: hora | gols 1 | relatorio | gols 2 | publico e arbitro
Os penaltis vem em uma tabela logo abaixo. Quando falta o quadro de um jogo (1930 e
parte de 2014), ele e completado por tabelas resumidas, sem os autores dos gols.
"""
import json
import re

from bs4 import BeautifulSoup

from baixar_artigos import ANOS, PASTA_ARTIGOS

PASTA_HTML = PASTA_ARTIGOS.parent / "html"
PASTA_PARTIDAS = PASTA_ARTIGOS.parent / "partidas"
PLACAR = re.compile(r"^(\d{1,2})\s*[–-]\s*(\d{1,2})\s*(.*)$")
# Total de jogos disputados em cada Copa, para conferir a extracao.
JOGOS_ESPERADOS = dict(zip(ANOS, [18, 17, 18, 22, 26, 35, 32, 32, 32, 38, 38, 52,
                                  52, 52, 52, 64, 64, 64, 64, 64, 64, 64, 104]))


def limpar(texto):
    texto = re.sub(r"\s+", " ", texto)
    texto = re.sub(r"\[ ?carece de fontes ?\] ?\??", "", texto)
    texto = re.sub(r" +", " ", texto).strip()
    texto = re.sub(r"\s+([,.;:)])", r"\1", texto)
    return texto.replace("( ", "(")


def separar_autores(celula):
    """Um item de lista (ou linha) por autor, separados por ponto e virgula."""
    marca = "␞"
    for quebra in celula.find_all("br"):
        quebra.replace_with(marca)
    for item in celula.find_all(["li", "p"]):
        item.append(marca)
    textos = celula.get_text(" ").split(marca)
    return "; ".join(t for t in map(limpar, textos) if t)


def linhas_proprias(tabela):
    """Celulas de cada linha da tabela, ignorando linhas de tabelas internas."""
    return [[limpar(c.get_text(" ")) for c in tr.find_all(["td", "th"], recursive=False)]
            for tr in tabela.find_all("tr") if tr.find_parent("table") is tabela]


def fase_de(tabela):
    """Titulos de secao acima da tabela, do mais geral ao mais especifico."""
    titulos, nivel = [], 7
    for h in tabela.find_all_previous(["h2", "h3", "h4"]):
        if int(h.name[1]) < nivel:
            nivel = int(h.name[1])
            titulos.insert(0, limpar(h.get_text(" ")))
        if nivel == 2:
            break
    return " > ".join(titulos)


def resultado(p):
    """Diz com todas as letras quem venceu, com o placar do vencedor primeiro.

    Modelos pequenos erram ao deduzir o vencedor de "Franca 4 x 6 Inglaterra".
    """
    g1, g2 = p["gols_time1"], p["gols_time2"]
    if g1 != g2:
        vencedor = p["time1"] if g1 > g2 else p["time2"]
        return f"Resultado: {vencedor} venceu por {max(g1, g2)} x {min(g1, g2)}."
    texto = f"Resultado: empate por {g1} x {g2}"
    if p["penaltis"]:
        a, b = p["penaltis"]
        vencedor = p["time1"] if a > b else p["time2"]
        texto += f"; {vencedor} venceu nos pênaltis por {max(a, b)} x {min(a, b)}"
    return texto + "."


def montar_frase(ano, p):
    frase = (f"Copa do Mundo de {ano}, {p['fase']}, {p['data']}: "
             f"{p['time1']} {p['gols_time1']} x {p['gols_time2']} {p['time2']}")
    nota = p["nota_placar"]
    if re.search(r"pro", nota, flags=re.I):
        nota = "(na prorrogação)"
    frase += f" {nota}." if nota else "."
    frase += f" {resultado(p)}"
    if p["estadio"]:
        frase += f" Estádio: {p['estadio']}."
    for time, autores in ((p["time1"], p["autores1"]), (p["time2"], p["autores2"])):
        if autores:
            frase += f" Gols de {time}: {autores}."
    if p["publico_arbitro"]:
        frase += f" {p['publico_arbitro']}."
    if p["observacao"]:
        frase += f" Observação: {p['observacao']}."
    return frase


def penaltis_de(tabela):
    """A disputa de penaltis vem em uma tabela logo depois do quadro do jogo."""
    seguinte = tabela.find_next_sibling()
    if seguinte is None or seguinte.name != "table":
        return None
    texto = limpar(seguinte.get_text(" "))
    if not re.match(r"(Penalidades|P[eê]naltis|Grandes penalidades)", texto, flags=re.I):
        return None
    achado = re.search(r"(\d{1,2})\s*[–-]\s*(\d{1,2})", texto)
    return [int(achado[1]), int(achado[2])] if achado else None


def abrir_html(caminho):
    sopa = BeautifulSoup(json.loads(caminho.read_text(encoding="utf-8"))["html"], "html.parser")
    for lixo in sopa.select("style, sup.reference"):
        lixo.decompose()
    return sopa


def quadros(sopa, fase_fixa=None):
    for tabela in sopa.find_all("table"):
        linhas = linhas_proprias(tabela)
        if not linhas or len(linhas[0]) != 5 or not PLACAR.match(linhas[0][2]):
            continue
        data, time1, placar, time2, estadio = linhas[0]
        gols1, gols2, nota = PLACAR.match(placar).groups()
        tem_segunda = len(linhas) > 1 and len(linhas[1]) == 5
        segunda = linhas[1] if tem_segunda else ["", "", "", "", ""]
        autores = ["", ""]
        if tem_segunda:
            trs = [tr for tr in tabela.find_all("tr") if tr.find_parent("table") is tabela]
            celulas = trs[1].find_all(["td", "th"], recursive=False)
            autores = [separar_autores(celulas[1]), separar_autores(celulas[3])]
        extras = linhas[2:] if tem_segunda else linhas[1:]
        publico = re.sub(r"(Árbitro:) [A-Z]{3} ", r"\1 ", segunda[4])
        yield {
            "fase": fase_fixa or fase_de(tabela), "data": data, "time1": time1, "time2": time2,
            "gols_time1": int(gols1), "gols_time2": int(gols2), "nota_placar": nota,
            "estadio": estadio, "autores1": autores[0], "autores2": autores[1],
            "publico_arbitro": publico.replace(" Árbitro:", ". Árbitro:"),
            "penaltis": penaltis_de(tabela),
            "observacao": "; ".join(" ".join(c for c in l if c) for l in extras if any(l)),
        }


def tabelas_resumidas(sopa):
    """Resumo com linha de data seguida de linhas: time 1 | placar | time 2 | local."""
    for tabela in sopa.find_all("table"):
        data = ""
        for linha in linhas_proprias(tabela):
            if len(linha) == 1:
                data = linha[0]
            elif len(linha) == 4 and PLACAR.match(linha[1]):
                gols1, gols2, nota = PLACAR.match(linha[1]).groups()
                yield {
                    "fase": fase_de(tabela), "data": data, "time1": linha[0], "time2": linha[2],
                    "gols_time1": int(gols1), "gols_time2": int(gols2), "nota_placar": nota,
                    "estadio": linha[3], "autores1": "", "autores2": "",
                    "publico_arbitro": "", "penaltis": None, "observacao": "",
                }


def linhas_com_rowspan(tabela):
    """Repete nas linhas de baixo o valor de celulas que ocupam varias linhas."""
    pendentes = {}
    for tr in tabela.find_all("tr"):
        celulas, linha, col = tr.find_all(["td", "th"], recursive=False), [], 0
        while celulas or col in pendentes:
            if col in pendentes:
                valor, resta = pendentes.pop(col)
            else:
                c = celulas.pop(0)
                valor, resta = limpar(c.get_text(" ")), int(c.get("rowspan", 1))
            linha.append(valor)
            if resta > 1:
                pendentes[col] = (valor, resta - 1)
            col += 1
        yield linha


def lista_de_jogos(sopa):
    """Tabela com colunas Mandante/Placar/Visitante (usada em 1930, sem autores dos gols)."""
    for tabela in sopa.find_all("table", class_="wikitable"):
        linhas = list(linhas_com_rowspan(tabela))
        if not linhas or not {"Mandante", "Placar", "Visitante"} <= set(linhas[0]):
            continue
        for linha in linhas[1:]:
            j = dict(zip(linhas[0], linha))
            achado = PLACAR.match(j.get("Placar", ""))
            if achado:
                yield {
                    "fase": j.get("Rodada", ""), "data": j.get("Data", ""),
                    "time1": j["Mandante"], "time2": j["Visitante"],
                    "gols_time1": int(achado[1]), "gols_time2": int(achado[2]), "nota_placar": "",
                    "estadio": j.get("Estádio", ""), "autores1": "", "autores2": "",
                    "publico_arbitro": f"Público: {j['Público']}" if j.get("Público") else "",
                    "penaltis": None, "observacao": "",
                }


def extrair(ano):
    sopa = abrir_html(PASTA_HTML / f"{ano}.json")
    partidas = list(quadros(sopa))
    for caminho in sorted(PASTA_HTML.glob(f"{ano}-grupo-*.json")):
        partidas += quadros(abrir_html(caminho), f"Fase de grupos > Grupo {caminho.stem[-1]}")
    if len(partidas) < JOGOS_ESPERADOS[ano]:
        chave = lambda p: (frozenset((p["time1"], p["time2"])), p["gols_time1"] + p["gols_time2"])
        ja_tem = {chave(p) for p in partidas}
        for fonte in (tabelas_resumidas, lista_de_jogos):
            for p in fonte(sopa):
                if len(partidas) < JOGOS_ESPERADOS[ano] and chave(p) not in ja_tem:
                    partidas.append(p)
                    ja_tem.add(chave(p))
    for partida in partidas:
        partida["frase"] = montar_frase(ano, partida)
    return partidas


def main():
    PASTA_PARTIDAS.mkdir(exist_ok=True)
    total = 0
    for ano in ANOS:
        partidas = extrair(ano)
        artigo = json.loads((PASTA_ARTIGOS / f"{ano}.json").read_text(encoding="utf-8"))
        saida = {"ano": ano, "titulo": artigo["titulo"], "url": artigo["url"],
                 "licenca": artigo["licenca"], "partidas": partidas}
        (PASTA_PARTIDAS / f"{ano}.json").write_text(
            json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")
        total += len(partidas)
        esperado = JOGOS_ESPERADOS[ano]
        sem_gols = sum(1 for p in partidas
                       if p["gols_time1"] + p["gols_time2"] and not (p["autores1"] or p["autores2"]))
        marca = "ok" if len(partidas) == esperado else "CONFERIR"
        print(f"{ano}: {len(partidas):3} de {esperado:3} jogos  sem autor de gol: {sem_gols:3}  {marca}")
        for p in partidas:
            mata_mata = re.search(r"Oitavas|Quartas|Semi|Final$|terceiro|Dezesseis", p["fase"].split(" > ")[-1], re.I)
            if ano >= 1986 and mata_mata and p["gols_time1"] == p["gols_time2"] and not p["penaltis"]:
                print(f"   empate no mata-mata sem penaltis: {p['fase']}: {p['time1']} x {p['time2']}")
    print(f"total: {total} de {sum(JOGOS_ESPERADOS.values())}")


if __name__ == "__main__":
    main()
