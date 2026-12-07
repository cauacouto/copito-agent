"""Funcoes de calculo sobre os dados estruturados (jogos e artilharia).

Respondem o que nenhum trecho de texto responde sozinho: somas, rankings e
comparacoes entre Copas. Cada funcao devolve um texto curto, que vira um
"trecho" para o modelo redigir a resposta.
"""
import json
import re
import unicodedata
from collections import Counter, defaultdict

from comum import PASTA_DADOS

# Mesma selecao com nomes diferentes. A Alemanha herda a Alemanha Ocidental,
# como faz a FIFA; Alemanha Oriental e Uniao Sovietica ficam separadas.
APELIDOS = {"Checoslováquia": "Tchecoslováquia", "Alemanha Ocidental": "Alemanha"}
FONTE = "[cálculo sobre os jogos e a artilharia da base]"


def _sem_acento(texto):
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _carregar(pasta, chave):
    itens = []
    for arquivo in sorted((PASTA_DADOS / pasta).glob("*.json")):
        copa = json.loads(arquivo.read_text(encoding="utf-8"))
        itens += [item | {"ano": copa["ano"]} for item in copa[chave]]
    return itens


def _selecao(nome):
    return APELIDOS.get(nome, nome)


# time1/time2 unificados para as somas; nome1/nome2 guardam o nome da epoca ("Alemanha Ocidental").
JOGOS = [j | {"time1": _selecao(j["time1"]), "time2": _selecao(j["time2"]), "nome1": j["time1"], "nome2": j["time2"]}
         for j in _carregar("partidas", "partidas")]
ARTILHARIA = [a | {"pais": _selecao(a["pais"])} for a in _carregar("artilharia", "artilheiros")]
SELECOES = sorted({t for j in JOGOS for t in (j["time1"], j["time2"])})


def _vencedor(jogo):
    """Vencedor no placar; em empate, o vencedor dos penaltis (ou None)."""
    if jogo["gols_time1"] != jogo["gols_time2"]:
        return jogo["time1"] if jogo["gols_time1"] > jogo["gols_time2"] else jogo["time2"]
    if jogo["penaltis"]:
        a, b = jogo["penaltis"]
        return jogo["time1"] if a > b else jogo["time2"]
    return None


def achar_selecao(nome):
    alvo = _sem_acento(_selecao(nome.strip()))
    for s in SELECOES:
        if _sem_acento(s) == alvo:
            return s
    parecidas = [s for s in SELECOES if alvo in _sem_acento(s)]
    return parecidas[0] if len(parecidas) == 1 else None


def achar_jogador(nome):
    """Aceita nome parcial ("Messi", "pele"); devolve o nome completo da base."""
    partes = _sem_acento(nome).split()
    nomes = sorted({a["jogador"] for a in ARTILHARIA})
    exatos = [n for n in nomes if _sem_acento(n) == " ".join(partes)]
    if exatos:
        return exatos[0]
    candidatos = [n for n in nomes if all(p in _sem_acento(n).split() for p in partes)]
    return candidatos[0] if len(candidatos) == 1 else None


def titulos():
    campeoes = {}
    for ano in sorted({j["ano"] for j in JOGOS}):
        jogos = [j for j in JOGOS if j["ano"] == ano]
        final = [j for j in jogos if j["fase"].split(" > ")[-1] == "Final"]
        if final:
            campeoes[ano] = _vencedor(final[-1])
        else:  # 1950: quadrangular final, campeao por pontos
            campeoes[ano] = _pontos_quadrangular(jogos).most_common(1)[0][0]
    return campeoes


def _pontos_quadrangular(jogos):
    """1950 nao teve final: quadrangular em que todos jogam contra todos (2 pontos por vitoria)."""
    pontos = Counter()
    for j in (j for j in jogos if "Quadrangular" in j["fase"]):
        v = _vencedor(j)
        if v:
            pontos[v] += 2
        else:
            pontos[j["time1"]] += 1
            pontos[j["time2"]] += 1
    return pontos


def _nome(jogo, selecao):
    """Nome da epoca de uma selecao do jogo (Alemanha Ocidental em 1954, nao Alemanha)."""
    return jogo["nome1"] if jogo["time1"] == selecao else jogo["nome2"]


def final_de(ano):
    """Campeao, vice, a final e a disputa do 3o lugar de uma Copa, direto dos dados dos jogos."""
    try:
        ano = int(ano)
    except (TypeError, ValueError):
        return None
    jogos = [j for j in JOGOS if j["ano"] == ano]
    if not jogos:
        return None
    final = [j for j in jogos if j["fase"].split(" > ")[-1] == "Final"]
    terceiro = [j for j in jogos if "terceiro" in j["fase"].lower()]
    if final:
        jogo = final[-1]
        campeao = _vencedor(jogo)
        vice = jogo["time2"] if campeao == jogo["time1"] else jogo["time1"]
        texto = (f"{FONTE} Copa de {ano}: campeã {_nome(jogo, campeao)}, vice-campeã {_nome(jogo, vice)}. "
                 f"Final: {jogo['frase']}")
    else:  # 1950: o jogo decisivo foi o do quadrangular entre os dois primeiros
        (campeao, p1), (vice, p2) = _pontos_quadrangular(jogos).most_common(2)
        jogo = next(j for j in jogos if "Quadrangular" in j["fase"] and {j["time1"], j["time2"]} == {campeao, vice})
        texto = (f"{FONTE} Copa de {ano}: não houve final; o título foi decidido num quadrangular final por pontos. "
                 f"Campeã {campeao} ({p1} pontos), vice-campeã {vice} ({p2} pontos). Jogo decisivo: {jogo['frase']}")
    if terceiro:
        texto += f" Terceiro lugar: {terceiro[-1]['frase']}"
    return texto


def dados_final(ano):
    """Os mesmos fatos de final_de, em campos, para a interface desenhar um card (o modelo nao
    escreve esses numeros: vem tudo da tabela de jogos). None se o ano nao tem Copa."""
    try:
        ano = int(ano)
    except (TypeError, ValueError):
        return None
    jogos = [j for j in JOGOS if j["ano"] == ano]
    if not jogos:
        return None
    posicoes = _posicoes(ano)
    campea, vice = posicoes["campea"], posicoes["vice"]
    final = [j for j in jogos if j["fase"].split(" > ")[-1] == "Final"]
    # 1950 nao teve final: o card mostra o jogo decisivo do quadrangular
    jogo = final[-1] if final else next(j for j in jogos if "Quadrangular" in j["fase"]
                                        and {j["time1"], j["time2"]} == {campea, vice})
    lado = "1" if jogo["time1"] == campea else "2"
    outro = "2" if lado == "1" else "1"
    penaltis = None
    if jogo["penaltis"]:
        a, b = jogo["penaltis"]
        penaltis = [a, b] if lado == "1" else [b, a]
    anos_titulo = [a for a, c in titulos().items() if c == campea]
    return {
        "ano": ano,
        "edicao": sorted({j["ano"] for j in JOGOS}).index(ano) + 1,
        "tem_final": bool(final),
        "data": jogo["data"],
        "campea": _nome(jogo, campea),
        "vice": _nome(jogo, vice),
        "placar": [jogo[f"gols_time{lado}"], jogo[f"gols_time{outro}"]],  # campea primeiro
        "prorrogacao": "pro" in jogo["nota_placar"].lower(),
        "penaltis": penaltis,
        "estadio": jogo["estadio"],
        "gols_campea": jogo[f"autores{lado}"],
        "gols_vice": jogo[f"autores{outro}"],
        "titulo_numero": anos_titulo.index(ano) + 1,  # 2o titulo da Espanha em 2026
        "terceiro": posicoes.get("terceiro"),
        "frase": jogo["frase"],
    }


def _posicoes(ano):
    """{"campea": ..., "vice": ..., "terceiro": ...} de uma Copa, com os nomes unificados (Alemanha)."""
    jogos = [j for j in JOGOS if j["ano"] == ano]
    final = [j for j in jogos if j["fase"].split(" > ")[-1] == "Final"]
    if final:
        jogo = final[-1]
        campeao = _vencedor(jogo)
        vice = jogo["time2"] if campeao == jogo["time1"] else jogo["time1"]
    elif jogos:  # 1950
        (campeao, _), (vice, _) = _pontos_quadrangular(jogos).most_common(2)
    else:
        return {}
    posicoes = {"campea": campeao, "vice": vice}
    terceiro = [j for j in jogos if "terceiro" in j["fase"].lower()]
    if terceiro:
        posicoes["terceiro"] = _vencedor(terceiro[-1])
    return posicoes


# Descricao no lugar do nome ("Vice-campea de 2014"). Ordem importa: "vice-campea" tambem contem "campea".
POSICOES = [
    ("vice", re.compile(r"\bvice|perde\w*\s+(a\s+)?final|derrotad\w*\s+na\s+final")),
    ("terceiro", re.compile(r"terceir|\b3\s*[ºo°]")),
    ("campea", re.compile(r"campe|(venc|ganh)\w*\s+(a\s+)?(copa|final)")),
]


def selecao_por_posicao(texto):
    """"Selecao campea de 1958" -> ("Brasil", 1958); None se o texto nao diz posicao + ano."""
    alvo = _sem_acento(texto)
    ano = re.search(r"\b(19[3-9]\d|20[0-3]\d)\b", alvo)
    if not ano:
        return None
    for posicao, padrao in POSICOES:
        if padrao.search(alvo):
            selecao = _posicoes(int(ano.group(1))).get(posicao)
            return (selecao, int(ano.group(1))) if selecao else None
    return None


def ranking_titulos():
    por_selecao = defaultdict(list)
    for ano, campeao in titulos().items():
        por_selecao[campeao].append(ano)
    linhas = sorted(por_selecao.items(), key=lambda x: (-len(x[1]), x[1][0]))
    corpo = "; ".join(f"{s}: {len(anos)} ({', '.join(map(str, anos))})" for s, anos in linhas)
    return (f"{FONTE} Títulos de Copa do Mundo por seleção (a Alemanha inclui a Alemanha Ocidental): {corpo}.")


def artilheiros_historicos(n=10):
    gols, copas = Counter(), defaultdict(set)
    for a in ARTILHARIA:
        gols[a["jogador"]] += a["gols"]
        copas[a["jogador"]].add(a["ano"])
    corpo = "; ".join(f"{i}º {nome}, {g} gols (Copas de {', '.join(map(str, sorted(copas[nome])))})"
                      for i, (nome, g) in enumerate(gols.most_common(n), 1))
    return f"{FONTE} Maiores artilheiros da história das Copas, somando todas as edições: {corpo}."


def gols_de(jogador):
    nome = achar_jogador(jogador)
    if not nome:
        return None
    por_copa = sorted((a["ano"], a["gols"]) for a in ARTILHARIA if a["jogador"] == nome)
    total = sum(g for _, g in por_copa)
    detalhe = ", ".join(f"{g} em {ano}" for ano, g in por_copa)
    return f"{FONTE} {nome} marcou {total} gols em Copas do Mundo, somando todas as edições ({detalhe})."


def recordes_em_uma_copa(n=5):
    melhores = sorted(ARTILHARIA, key=lambda a: -a["gols"])[:n]
    corpo = "; ".join(f"{a['jogador']} ({a['pais']}), {a['gols']} gols em {a['ano']}" for a in melhores)
    return f"{FONTE} Mais gols de um jogador em uma única Copa: {corpo}."


def estatisticas_de(selecao):
    nome = achar_selecao(selecao)
    if not nome:
        return None
    jogos = [j for j in JOGOS if nome in (j["time1"], j["time2"])]
    vitorias = sum(1 for j in jogos if j["gols_time1"] != j["gols_time2"] and _vencedor(j) == nome)
    empates = sum(1 for j in jogos if j["gols_time1"] == j["gols_time2"])
    pro = sum(j["gols_time1"] if j["time1"] == nome else j["gols_time2"] for j in jogos)
    contra = sum(j["gols_time2"] if j["time1"] == nome else j["gols_time1"] for j in jogos)
    copas = sorted({j["ano"] for j in jogos})
    tit = [ano for ano, c in titulos().items() if c == nome]
    return (f"{FONTE} {nome} em Copas do Mundo: {len(copas)} participações, {len(jogos)} jogos, "
            f"{vitorias} vitórias, {empates} empates (decisões por pênaltis contam como empate), "
            f"{len(jogos) - vitorias - empates} derrotas, {pro} gols marcados e {contra} sofridos; "
            f"{len(tit)} títulos{' (' + ', '.join(map(str, tit)) + ')' if tit else ''}.")


def confronto(selecao1, selecao2):
    a, b = achar_selecao(selecao1), achar_selecao(selecao2)
    if not a or not b:
        return None
    jogos = [j for j in JOGOS if {j["time1"], j["time2"]} == {a, b}]
    if not jogos:
        return f"{FONTE} {a} e {b} nunca se enfrentaram em Copas do Mundo."
    v = Counter(_vencedor(j) for j in jogos if j["gols_time1"] != j["gols_time2"])
    empates = sum(1 for j in jogos if j["gols_time1"] == j["gols_time2"])
    lista = "; ".join(f"{j['ano']} ({j['fase'].split(' > ')[-1]}): {j['time1']} {j['gols_time1']} x {j['gols_time2']} {j['time2']}"
                      for j in jogos)
    return (f"{FONTE} {a} x {b} em Copas: {len(jogos)} jogos, {v[a]} vitórias de {a}, {v[b]} vitórias de {b} "
            f"e {empates} empates. Jogos: {lista}.")


def gols_por_copa():
    gols, jogos = Counter(), Counter()
    for j in JOGOS:
        gols[j["ano"]] += j["gols_time1"] + j["gols_time2"]
        jogos[j["ano"]] += 1
    por_total = sorted(gols, key=lambda a: -gols[a])
    por_media = sorted(gols, key=lambda a: -gols[a] / jogos[a])
    fmt = lambda a: f"{a}: {gols[a]} gols em {jogos[a]} jogos (média {gols[a] / jogos[a]:.2f})".replace(".", ",")
    return (f"{FONTE} Copas com mais gols no total: {'; '.join(fmt(a) for a in por_total[:3])}. "
            f"Copas com maior média de gols por jogo: {'; '.join(fmt(a) for a in por_media[:3])}.")


def maiores_goleadas(n=5):
    ordem = sorted(JOGOS, key=lambda j: (-abs(j["gols_time1"] - j["gols_time2"]), -(j["gols_time1"] + j["gols_time2"])))
    corpo = "; ".join(f"{j['time1']} {j['gols_time1']} x {j['gols_time2']} {j['time2']} ({j['ano']})" for j in ordem[:n])
    return f"{FONTE} Maiores goleadas (maior diferença de gols) da história das Copas: {corpo}."


def penaltis():
    jogos = [j for j in JOGOS if j["penaltis"]]
    vit = Counter(_vencedor(j) for j in jogos)
    der = Counter(j["time1"] if _vencedor(j) == j["time2"] else j["time2"] for j in jogos)
    mais = "; ".join(f"{s}: {v} vitórias e {der[s]} derrotas" for s, v in vit.most_common(5))
    return (f"{FONTE} {len(jogos)} jogos de Copa do Mundo foram decididos nos pênaltis "
            f"(o primeiro em {min(j['ano'] for j in jogos)}). Seleções que mais venceram disputas: {mais}.")


# Nome da funcao -> (funcao, parametros que ela pede). Usado pelo roteador.
FUNCOES = {
    "ranking_titulos": (ranking_titulos, []),
    "artilheiros_historicos": (artilheiros_historicos, []),
    "gols_de": (gols_de, ["jogador"]),
    "recordes_em_uma_copa": (recordes_em_uma_copa, []),
    "estatisticas_de": (estatisticas_de, ["selecao1"]),
    "confronto": (confronto, ["selecao1", "selecao2"]),
    "gols_por_copa": (gols_por_copa, []),
    "maiores_goleadas": (maiores_goleadas, []),
    "penaltis": (penaltis, []),
    "final_de": (final_de, ["ano"]),  # so no modo agente (o roteador da v2 nao a oferece)
}


if __name__ == "__main__":
    for chamada in (ranking_titulos(), artilheiros_historicos(5), gols_de("Pelé"), gols_de("messi"),
                    recordes_em_uma_copa(3), estatisticas_de("brasil"), estatisticas_de("Alemanha"),
                    confronto("Brasil", "argentina"), gols_por_copa(), maiores_goleadas(3), penaltis()):
        print(chamada, "\n")
