"""Roteador da v2: o modelo so classifica a pergunta; o codigo executa.

Saida estruturada (JSON schema): o llama.cpp restringe a geracao ao formato
pedido, entao o modelo nao consegue inventar uma funcao que nao existe.
Cada funcao tem seu proprio formato, so com os campos que usa: menos texto
para gerar e nenhum campo inutil ("selecao2": "N/A").
"""
import re
from typing import Literal, Union

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, ConfigDict

from calculos import FUNCOES, achar_jogador, achar_selecao


class _Formato(BaseModel):
    model_config = ConfigDict(extra="forbid")  # vira "additionalProperties": false no schema


class Texto(_Formato):
    tipo: Literal["texto"]


class CalculoSemArgumento(_Formato):
    tipo: Literal["calculo"]
    funcao: Literal["ranking_titulos", "artilheiros_historicos", "recordes_em_uma_copa",
                    "gols_por_copa", "maiores_goleadas", "penaltis"]


class CalculoJogador(_Formato):
    tipo: Literal["calculo"]
    funcao: Literal["gols_de"]
    jogador: str


class CalculoSelecao(_Formato):
    tipo: Literal["calculo"]
    funcao: Literal["estatisticas_de"]
    selecao1: str


class CalculoConfronto(_Formato):
    tipo: Literal["calculo"]
    funcao: Literal["confronto"]
    selecao1: str
    selecao2: str


class Rota(BaseModel):
    escolha: Union[Texto, CalculoSemArgumento, CalculoJogador, CalculoSelecao, CalculoConfronto]


PROMPT_ROTA = ChatPromptTemplate.from_messages([
    ("system",
     "Classifique perguntas sobre as Copas do Mundo.\n"
     "Use tipo \"texto\" para fatos de uma Copa ou de um jogo específico (quem venceu, placar, mascote, "
     "artilheiro DE UMA Copa, história), que estão escritos nos artigos.\n"
     "Use tipo \"calculo\" só quando for preciso somar ou comparar dados de várias Copas, escolhendo a função:\n"
     "- ranking_titulos: quem tem mais títulos, quantos títulos cada seleção tem\n"
     "- artilheiros_historicos: maiores artilheiros somando todas as Copas\n"
     "- gols_de (jogador): total de gols de um jogador somando todas as Copas\n"
     "- recordes_em_uma_copa: quem fez mais gols numa única Copa\n"
     "- estatisticas_de (selecao1): jogos, vitórias, gols, participações de uma seleção em todas as Copas\n"
     "- confronto (selecao1, selecao2): histórico de jogos entre duas seleções\n"
     "- gols_por_copa: Copa com mais gols, maior média de gols\n"
     "- maiores_goleadas: maiores goleadas da história\n"
     "- penaltis: quantos jogos foram decididos nos pênaltis, quem mais venceu disputas\n"
     "Exemplos:\n"
     "\"Quem venceu a final de 1970?\" -> {{\"escolha\": {{\"tipo\": \"texto\"}}}}\n"
     "\"Quantos gols Ronaldo fez em todas as Copas?\" -> "
     "{{\"escolha\": {{\"tipo\": \"calculo\", \"funcao\": \"gols_de\", \"jogador\": \"Ronaldo\"}}}}\n"
     "\"Quantas vezes Itália e França se enfrentaram?\" -> {{\"escolha\": {{\"tipo\": \"calculo\", "
     "\"funcao\": \"confronto\", \"selecao1\": \"Itália\", \"selecao2\": \"França\"}}}}"),
    ("human", "{pergunta}"),
])

# Filtro previo: pergunta sobre UMA Copa (cita o ano) e sem palavras de soma ou
# comparacao vai direto para a busca, sem gastar uma chamada ao modelo.
ANO = re.compile(r"\b(19[3-9]\d|20[0-2]\d)\b")
AGREGADO = re.compile(r"\b(todas|somando|soma|total|hist[oó]ria|hist[oó]rico|ranking|recorde|"
                      r"mais t[ií]tulos|quantas vezes|enfrentaram|m[eé]dia|em copas|nas copas)\b", re.I)


def parece_texto(pergunta):
    return bool(ANO.search(pergunta)) and not AGREGADO.search(pergunta)


def criar_roteador(llm):
    """Cadeia pergunta -> Rota. O llm e o mesmo ChatOpenAI apontando para o llama.cpp."""
    return PROMPT_ROTA | llm.with_structured_output(Rota, method="json_schema")


def executar(escolha):
    """Chama a funcao escolhida. Devolve (nome da funcao, texto) ou (None, None) para ir a busca."""
    if escolha.tipo != "calculo":
        return None, None
    nome = escolha.funcao
    argumentos = {campo: valor for campo, valor in escolha.model_dump().items() if campo not in ("tipo", "funcao")}
    # Rede de seguranca: "gols do Brasil" as vezes vem como gols_de(jogador="Brasil").
    if nome == "gols_de" and not achar_jogador(argumentos["jogador"]) and achar_selecao(argumentos["jogador"]):
        nome, argumentos = "estatisticas_de", {"selecao1": argumentos["jogador"]}
    funcao, parametros = FUNCOES[nome]
    try:
        texto = funcao(*(argumentos[p] for p in parametros))
    except Exception:
        texto = None
    return (nome, texto) if texto else (None, None)
