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


# Como as pessoas escrevem -> como a base escreve.
SINONIMOS = {"holanda": "Países Baixos", "eua": "Estados Unidos", "usa": "Estados Unidos"}


def achar_selecao(nome):
    alvo = _sem_acento(_selecao(nome.strip()))
    alvo = _sem_acento(SINONIMOS.get(alvo, alvo))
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


def _e_terceiro(jogo):
    """Disputa do 3o lugar. Os artigos escrevem de varios jeitos ("Disputa do 3º lugar",
    "Terceiro-Lugar"...). So o ultimo pedaco da fase: em 1978 a final e "Terceira fase > Final"."""
    return bool(re.search(r"terceiro|3º", jogo["fase"].split(" > ")[-1], re.I))


# Pais-sede de cada Copa, da linha "Anfitriao" do artigo (src/extrair_sedes.py).
_ARQUIVO_SEDES = PASTA_DADOS / "sedes.json"
SEDES = ({int(a): d["sede"] for a, d in json.loads(_ARQUIVO_SEDES.read_text(encoding="utf-8")).items()}
         if _ARQUIVO_SEDES.exists() else {})


def sede_texto(ano):
    """["Canadá", "Estados Unidos", "México"] -> "Canadá, Estados Unidos e México"."""
    paises = SEDES.get(ano, [])
    return " e ".join([", ".join(paises[:-1]), paises[-1]]) if len(paises) > 1 else "".join(paises)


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
    terceiro = [j for j in jogos if _e_terceiro(j)]
    copa = f"Copa de {ano} (sede: {sede_texto(ano)})" if SEDES.get(ano) else f"Copa de {ano}"
    if final:
        jogo = final[-1]
        campeao = _vencedor(jogo)
        vice = jogo["time2"] if campeao == jogo["time1"] else jogo["time1"]
        texto = (f"{FONTE} {copa}: campeã {_nome(jogo, campeao)}, vice-campeã {_nome(jogo, vice)}. "
                 f"Final: {jogo['frase']}")
    else:  # 1950: o jogo decisivo foi o do quadrangular entre os dois primeiros
        (campeao, p1), (vice, p2) = _pontos_quadrangular(jogos).most_common(2)
        jogo = next(j for j in jogos if "Quadrangular" in j["fase"] and {j["time1"], j["time2"]} == {campeao, vice})
        texto = (f"{FONTE} {copa}: não houve final; o título foi decidido num quadrangular final por pontos. "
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
        "sede": SEDES.get(ano, []),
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
    terceiro = [j for j in jogos if _e_terceiro(j)]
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


# Ordem das fases dentro de uma Copa (o arquivo de jogos lista o mata-mata antes dos grupos).
_FASES = [(r"dezesseis", 1), (r"oitavas", 2), (r"quartas", 3), (r"semi", 4), (r"terceiro|3º", 5), (r"^final$", 6)]


def _ordem_fase(jogo):
    ultima = jogo["fase"].split(" > ")[-1].strip()
    for padrao, ordem in _FASES:
        if re.search(padrao, ultima, re.I):
            return ordem
    return 0.5 if "segunda" in jogo["fase"].lower() else 0  # 1974-1982 tiveram segunda fase de grupos


def campanha(selecao, ano):
    """Todos os jogos de uma selecao numa Copa, na ordem das fases, e onde ela terminou."""
    nome = achar_selecao(selecao)
    try:
        ano = int(ano)
    except (TypeError, ValueError):
        return None
    if not nome or ano not in {j["ano"] for j in JOGOS}:
        return None
    jogos = sorted((j for j in JOGOS if j["ano"] == ano and nome in (j["time1"], j["time2"])), key=_ordem_fase)
    if not jogos:
        return f"{FONTE} {nome} não disputou a Copa de {ano}."
    linhas, v, e, pro, contra = [], 0, 0, 0, 0
    for j in jogos:
        meus, deles = (j["gols_time1"], j["gols_time2"]) if j["time1"] == nome else (j["gols_time2"], j["gols_time1"])
        pro, contra = pro + meus, contra + deles
        venceu = _vencedor(j) == nome
        if meus == deles:
            e += 1
        elif venceu:
            v += 1
        extra = " (na prorrogação)" if "pro" in j["nota_placar"].lower() else ""
        if j["penaltis"]:
            extra += f", {_vencedor(j)} venceu nos pênaltis por {max(j['penaltis'])} x {min(j['penaltis'])}"
        linhas.append(f"{j['fase'].split(' > ')[-1]}: {j['nome1']} {j['gols_time1']} x {j['gols_time2']} {j['nome2']}{extra}")
    posicoes = _posicoes(ano)
    ultimo = jogos[-1]
    if posicoes.get("campea") == nome:
        fim = "campeã"
    elif posicoes.get("vice") == nome:
        fim = "vice-campeã"
    elif posicoes.get("terceiro") == nome:
        fim = "terceira colocada"
    elif _e_terceiro(ultimo):
        fim = "quarta colocada"
    elif _ordem_fase(ultimo) < 1:
        fim = "eliminada na fase de grupos"
    else:
        fim = f"eliminada em: {ultimo['fase'].split(' > ')[-1]}"
    d = len(jogos) - v - e
    return (f"{FONTE} Campanha de {_nome(ultimo, nome)} na Copa de {ano}: {len(jogos)} jogos, {v} vitórias, "
            f"{e} empates (decisões por pênaltis contam como empate), {d} derrotas, {pro} gols marcados e "
            f"{contra} sofridos; terminou {fim}. Jogos: " + "; ".join(linhas) + ".")


def copas():
    """Linha do tempo da interface: cada Copa com campea e sede, da mais recente para a mais antiga."""
    itens = []
    for ano, campea in sorted(titulos().items(), reverse=True):
        final = dados_final(ano)
        itens.append({"ano": ano, "campea": final["campea"] if final else campea, "sede": SEDES.get(ano, [])})
    return itens


def dados_ranking():
    """Os mesmos numeros de ranking_titulos, em campos, para o grafico de barras da interface."""
    por_selecao = defaultdict(list)
    for ano, campeao in titulos().items():
        por_selecao[campeao].append(ano)
    linhas = sorted(por_selecao.items(), key=lambda x: (-len(x[1]), x[1][0]))
    anos = sorted(titulos())
    return {"periodo": [anos[0], anos[-1]], "total_copas": len(anos),
            "itens": [{"selecao": s, "titulos": len(a), "anos": a} for s, a in linhas],
            "nota": "A Alemanha inclui os títulos da Alemanha Ocidental (1954, 1974 e 1990)."}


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
    "campanha": (campanha, ["selecao", "ano"]),  # so no modo agente
}


if __name__ == "__main__":
    for chamada in (ranking_titulos(), artilheiros_historicos(5), gols_de("Pelé"), gols_de("messi"),
                    recordes_em_uma_copa(3), estatisticas_de("brasil"), estatisticas_de("Alemanha"),
                    confronto("Brasil", "argentina"), gols_por_copa(), maiores_goleadas(3), penaltis()):
        print(chamada, "\n")
