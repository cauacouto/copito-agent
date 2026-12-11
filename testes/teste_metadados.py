"""Teste das regras de metadados (src/metadados.py): fase normalizada, selecoes citadas,
filtro tirado da pergunta e comparacao de filtros.

Nao chama modelo nem le o indice. Uso: .\\.venv\\Scripts\\python.exe testes\\teste_metadados.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from metadados import (FASES, comparar_filtro, fase_de_secao, filtro_da_pergunta,  # noqa: E402
                       normalizar_fase, selecoes_citadas)

assert FASES == ("grupos", "segunda_fase", "dezesseis_avos", "oitavas", "quartas", "semifinal",
                 "terceiro_lugar", "final")

casos = {
    "Fase de grupos > Grupo A": "grupos", "Primeira fase > Grupo 1": "grupos", "Fase Inicial > Grupo 2": "grupos",
    "Primeira Fase > Grupo E": "grupos", "Segunda Fase > Grupo A": "segunda_fase", "Segunda fase > Grupo B": "segunda_fase",
    "Resultados > Primeira rodada": "oitavas", "Resultados > Primeira rodada > Jogos desempate": "oitavas",
    "Fase final > Dezesseis avos de final": "dezesseis_avos", "Fase final > Oitavas-de-Final": "oitavas",
    "Fase final > Quartas de Finais": "quartas", "Resultados > Quartas de final > Jogo desempate": "quartas",
    "Fase final > Semi-finais": "semifinal", "Fase final > Semifinal": "semifinal", "Resultados > Semifinais": "semifinal",
    "Fase final > Decisão do terceiro lugar": "terceiro_lugar", "Resultados > Disputa do 3º lugar": "terceiro_lugar",
    "Terceira fase > Decisão pelo 3º lugar": "terceiro_lugar", "Fase final > Terceiro-Lugar": "terceiro_lugar",
    "Fase final > Final": "final", "Terceira fase > Final": "final", "Resultados > Final": "final",
    "Quadrangular final": "final", "Resumo > A final": "final", "Contexto > Final > Doping": "final",
    # "final" que nao e a final: classificacao, sorteio e o caminho ate a final
    "Classificação final": None, "Estatísticas > Classificação final": None, "Sorteio final": None,
    "Caminhos até a final > Brasil": None, "Caminho até a final > Espanha": None, "Introdução": None, "História > Origem": None, "Artilharia": None,
}
for secao, fase in casos.items():
    assert fase_de_secao(secao) == fase, (secao, fase_de_secao(secao))

assert normalizar_fase("Final") == "final" and normalizar_fase("semi-final") == "semifinal"
assert normalizar_fase("quartas de final") == "quartas" and normalizar_fase("disputa do 3º lugar") == "terceiro_lugar"
assert normalizar_fase("finais") == "final"
assert normalizar_fase("mata-mata") is None and normalizar_fase("") is None

assert selecoes_citadas("A Irlanda do Norte empatou com a Alemanha Ocidental") == ["Irlanda do Norte", "Alemanha"]
assert selecoes_citadas("Coreia do Sul 2 x 0 Itália; a Holanda ficou fora") == ["Coreia do Sul", "Itália", "Países Baixos"]
assert selecoes_citadas("Brasil 7 x 1 brasil") == ["Brasil"]
assert selecoes_citadas("o estádio lotou") == []

assert filtro_da_pergunta("Qual foi o placar de Brasil x Alemanha na semifinal de 2014?") == {"fase": "semifinal", "selecao": "Brasil"}
assert filtro_da_pergunta("Quem a Holanda enfrentou nas quartas de final de 1974?")["fase"] == "quartas"
assert filtro_da_pergunta("Quem fez os gols nas oitavas de final de 2010?") == {"fase": "oitavas", "selecao": None}
assert filtro_da_pergunta("Quem apitou a final da Copa de 2002?") == {"fase": "final", "selecao": None}
assert filtro_da_pergunta("Qual foi o mascote de 1966?") == {"fase": None, "selecao": None}

assert comparar_filtro({"fase": "final", "selecao": None}, {"fase": "final"}) == "certo"
assert comparar_filtro({"fase": "final", "selecao": None}, {}) == "faltou"
assert comparar_filtro({"fase": "final", "selecao": None}, {"fase": "semifinal"}) == "errado"
assert comparar_filtro({"fase": None, "selecao": None}, {"selecao": "Brasil"}) == "sobrou"
# pergunta com duas selecoes ("Italia x Alemanha"): qualquer uma das duas serve
duas = {"fase": "semifinal", "selecao": ["Itália", "Alemanha"]}
assert comparar_filtro(duas, {"fase": "semifinal", "selecao": "Alemanha"}) == "certo"
assert comparar_filtro(duas, {"fase": "semifinal", "selecao": "Brasil"}) == "errado"
assert comparar_filtro(duas, {"fase": "semifinal"}) == "faltou"

from indexar import enriquecer  # noqa: E402

m = enriquecer({"tipo": "partida", "secao": "Fase final > Semifinais", "ano": 2014}, "Alemanha 7 x 1 Brasil")
assert m["fase"] == "semifinal" and m["selecoes"] == ["Alemanha", "Brasil"]
m = enriquecer({"tipo": "artigo", "secao": "História", "ano": 0}, "texto sem seleção")
assert "fase" not in m and "selecoes" not in m
# artigo proprio da final: a secao nao diz a fase ("Pos-jogo"), mas o documento inteiro e sobre a final
final = {"tipo": "artigo", "fonte": "Final da Copa do Mundo FIFA de 1998", "ano": 1998}
assert enriquecer(final | {"secao": "Pós-jogo"}, "Ronaldo teve uma convulsão")["fase"] == "final"
assert "fase" not in enriquecer(final | {"secao": "Caminhos até a final > Brasil"}, "Brasil 2 x 1 Escócia")
assert "fase" not in enriquecer({"tipo": "artigo", "fonte": "Copa do Mundo FIFA de 1998", "secao": "Pós-jogo", "ano": 1998}, "x")

print("teste_metadados: ok")
