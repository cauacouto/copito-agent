"""Metadados dos trechos: fase normalizada e selecoes citadas.

Enriquecimento: na indexacao, cada trecho ganha "fase" (um valor de FASES) e "selecoes"
(as selecoes que o texto cita). Com eles a busca pode filtrar ("so jogos da semifinal
de 2014", "so trechos sobre o Brasil").
Tambem ficam aqui o filtro tirado da pergunta por regras (para comparar com o filtro
que o modelo escolhe) e a comparacao entre o filtro usado e o esperado.
"""
import re

from calculos import APELIDOS, SELECOES, SINONIMOS, _sem_acento, achar_selecao

FASES = ("grupos", "segunda_fase", "dezesseis_avos", "oitavas", "quartas", "semifinal",
         "terceiro_lugar", "final")

# A Wikipedia escreve a mesma fase de varios jeitos ("Semi-finais", "Quartas-de-Final",
# "Decisao do 3o lugar"). A ordem importa: "quartas de final" contem "final", entao as
# fases especificas sao testadas antes de "final".
PADROES_FASE = [
    ("terceiro_lugar", r"\b(?:terceiro|3o?)\s*lugar"),
    ("semifinal", r"\bsemi\s*fina"),
    ("quartas", r"\bquartas\b"),
    ("oitavas", r"\boitavas\b|\bprimeira rodada\b"),  # 1934 e 1938 comecavam no mata-mata
    ("dezesseis_avos", r"\b(?:dezesseis|16)\s*avos\b"),
    ("segunda_fase", r"\bsegunda fase\b"),
    ("grupos", r"\bgrupos?\b|\bprimeira fase\b|\bfase inicial\b"),
    ("final", r"\bquadrangular final\b|\bfina(?:l|is)\b"),
]


def _limpo(texto):
    """Sem acento, minusculas, hifens viram espaco ("Oitavas-de-Final" -> "oitavas de final")."""
    return re.sub(r"\s+", " ", re.sub(r"[-–]", " ", _sem_acento(texto or ""))).strip()


def _fase_do_texto(texto):
    # "Final" que nao e a final: "Fase final" e o mata-mata inteiro; "Classificacao final",
    # "Sorteio final" e "Caminho(s) ate a final" falam de outra coisa.
    texto = re.sub(r"\b(?:fase|classificacao|sorteio) final\b|\bcaminhos? ate a final\b", " ", _limpo(texto))
    return next((fase for fase, padrao in PADROES_FASE if re.search(padrao, texto)), None)


def fase_de_secao(secao):
    """"Fase final > Semi-finais" -> "semifinal"; None se a secao nao e de uma fase.
    Le do segmento mais especifico (o ultimo) para o mais geral: "Jogo desempate" nao diz
    a fase, entao vale a do pai."""
    segmentos = [s for s in (secao or "").split(" > ") if s.strip()]
    for segmento in reversed(segmentos):
        fase = _fase_do_texto(segmento)
        if fase == "grupos" and any(_fase_do_texto(s) == "segunda_fase" for s in segmentos):
            return "segunda_fase"
        if fase:
            return fase
    return None


def normalizar_fase(texto):
    """Texto livre (do modelo ou da pergunta) -> valor de FASES, ou None."""
    texto = str(texto or "").strip()
    return texto if texto in FASES else _fase_do_texto(texto)


# Nomes que reconhecem uma selecao no texto: os da base, os nomes antigos e os sinonimos.
# "usa" fica fora: em portugues e verbo ("ele usa").
_NOMES = sorted({_sem_acento(s): s for s in SELECOES}.items()
                | {(_sem_acento(a), achar_selecao(a)) for a in APELIDOS}
                | {(s, achar_selecao(s)) for s in SINONIMOS if s != "usa"},
                key=lambda par: -len(par[0]))
_PADROES_NOMES = [(re.compile(rf"\b{re.escape(nome)}\b"), canonico) for nome, canonico in _NOMES if canonico]


def selecoes_citadas(texto):
    """Selecoes que o texto cita, pelo nome da base, na ordem em que aparecem.
    Os nomes mais longos sao procurados antes e apagados do texto: assim "Irlanda do Norte"
    nao conta tambem como "Irlanda"."""
    texto = _sem_acento(texto or "")
    achadas = []
    for padrao, canonico in _PADROES_NOMES:
        for achado in padrao.finditer(texto):
            achadas.append((achado.start(), canonico))
        texto = padrao.sub(lambda m: " " * len(m[0]), texto)  # mesmo tamanho: as posicoes valem
    return list(dict.fromkeys(canonico for _, canonico in sorted(achadas)))


def filtro_da_pergunta(pergunta):
    """Filtro por regras (o "filtro pelo codigo"): a fase citada e a primeira selecao citada."""
    selecoes = selecoes_citadas(pergunta)
    return {"fase": _fase_do_texto(pergunta), "selecao": selecoes[0] if selecoes else None}


def comparar_filtro(esperado, usado):
    """Compara fase e selecao: "errado" (valor diferente), "faltou" (o esperado pedia e nao
    veio), "sobrou" (veio sem ser pedido) ou "certo".
    O esperado pode trazer uma lista de alternativas: em "Italia x Alemanha" as duas servem."""
    situacoes = set()
    for campo in ("fase", "selecao"):
        pedido, veio = esperado.get(campo), usado.get(campo)
        aceitos = pedido if isinstance(pedido, list) else [pedido]
        if pedido and veio and veio not in aceitos:
            situacoes.add("errado")
        elif pedido and not veio:
            situacoes.add("faltou")
        elif veio and not pedido:
            situacoes.add("sobrou")
    return next((s for s in ("errado", "faltou", "sobrou") if s in situacoes), "certo")
