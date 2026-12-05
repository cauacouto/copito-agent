"""Roteador da v2: o modelo so classifica a pergunta; o codigo executa.

Saida estruturada (JSON schema): o llama.cpp restringe a geracao ao formato
pedido, entao o modelo nao consegue inventar uma funcao que nao existe.
"""
from typing import Literal, Optional

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from calculos import FUNCOES, achar_jogador, achar_selecao


class Rota(BaseModel):
    tipo: Literal["texto", "calculo"] = Field(description="calculo so para somas, totais, rankings e comparacoes")
    funcao: Optional[Literal[tuple(FUNCOES)]] = None
    jogador: Optional[str] = None
    selecao1: Optional[str] = None
    selecao2: Optional[str] = None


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
     "\"Quem venceu a final de 1970?\" -> {{\"tipo\": \"texto\"}}\n"
     "\"Quem foi o artilheiro da Copa de 1990?\" -> {{\"tipo\": \"texto\"}}\n"
     "\"Quantos gols Ronaldo fez em todas as Copas?\" -> {{\"tipo\": \"calculo\", \"funcao\": \"gols_de\", \"jogador\": \"Ronaldo\"}}\n"
     "\"Quantas vezes Itália e França se enfrentaram?\" -> {{\"tipo\": \"calculo\", \"funcao\": \"confronto\", "
     "\"selecao1\": \"Itália\", \"selecao2\": \"França\"}}"),
    ("human", "{pergunta}"),
])


def criar_roteador(llm):
    """Cadeia pergunta -> Rota. O llm e o mesmo ChatOpenAI apontando para o llama.cpp."""
    return PROMPT_ROTA | llm.with_structured_output(Rota, method="json_schema")


def executar(rota):
    """Chama a funcao escolhida; devolve o texto do calculo ou None (cai para a busca)."""
    if rota.tipo != "calculo" or rota.funcao is None:
        return None
    nome = rota.funcao
    # Rede de seguranca: "gols do Brasil" as vezes vem como gols_de(jogador="Brasil").
    if nome == "gols_de" and rota.jogador and not achar_jogador(rota.jogador) and achar_selecao(rota.jogador):
        nome, rota = "estatisticas_de", rota.model_copy(update={"selecao1": rota.jogador})
    funcao, parametros = FUNCOES[nome]
    argumentos = [getattr(rota, p) for p in parametros]
    if any(not a for a in argumentos):
        return None
    try:
        return funcao(*argumentos)
    except Exception:
        return None
