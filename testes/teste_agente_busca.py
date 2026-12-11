"""Teste da ferramenta buscar do agente com filtros (self-query): o que o modelo pede chega ao
Recuperador, o filtro fica registrado no passo e o esquema aceita null no Groq.

Conexao e recuperador falsos: nao chama modelo nem le o indice.
Uso: .\\.venv\\Scripts\\python.exe testes\\teste_agente_busca.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from langchain_core.documents import Document  # noqa: E402

from metadados import FASES  # noqa: E402
from modo_agente import AgenteFerramentas, ferramentas  # noqa: E402


class LLMFalso:
    def bind_tools(self, lista, **opcoes):
        self.ferramentas = lista
        return self


class ConexaoFalsa:
    remoto = True

    def __init__(self):
        self.llm = LLMFalso()

    def chat(self, **opcoes):
        return self.llm


class RecuperadorFalso:
    """Guarda cada chamada de buscar; as copias (model_copy) dividem a mesma lista."""

    def __init__(self, chamadas=None, k=4, descartar=False):
        self.chamadas, self.k, self.descartar = ([] if chamadas is None else chamadas), k, descartar

    def model_copy(self, update=None):
        return RecuperadorFalso(self.chamadas, (update or {}).get("k", self.k), self.descartar)

    def buscar(self, consulta, *, anos=None, fase=None, selecao=None):
        self.chamadas.append((consulta, {"anos": anos, "fase": fase, "selecao": selecao}))
        doc = Document(page_content=f"trecho para {consulta}", metadata={"tipo": "partida", "fonte": "f", "secao": "s"})
        return [doc], {"anos": sorted(anos or []), "fase": fase, "selecao": selecao, "descartado": self.descartar}


def busca(propriedades_de):
    return next(f for f in propriedades_de if f["function"]["name"] == "buscar")["function"]["parameters"]["properties"]


falso = RecuperadorFalso()
conexao = ConexaoFalsa()
ag = AgenteFerramentas(conexao, recuperador=falso)

passo = {}
ag._executar("buscar", {"consulta": "placar", "ano": 2014, "fase": "semifinal", "selecao": "Brasil"}, [], None, passo)
assert falso.chamadas[-1] == ("placar", {"anos": {2014}, "fase": "semifinal", "selecao": "Brasil"}), falso.chamadas
assert passo["filtro"] == {"anos": [2014], "fase": "semifinal", "selecao": "Brasil"} and "filtro_descartado" not in passo

ag._executar("buscar", {"consulta": "placar", "fase": None, "selecao": None}, [], None, {})  # nulos do gpt-oss
assert falso.chamadas[-1] == ("placar", {"anos": None, "fase": None, "selecao": None})

ag._executar("buscar", {"consulta": "placar", "ano": "2014"}, [], None, {})  # ano como texto
assert falso.chamadas[-1][1]["anos"] == {2014}
ag._executar("buscar", {"consulta": "placar", "ano": "dois mil"}, [], None, {})  # ano que nao e numero: ignorado
assert falso.chamadas[-1][1]["anos"] is None

# Primeira busca: a pergunta original e a consulta do modelo, com os mesmos filtros nas duas.
antes = len(falso.chamadas)
ag._executar("buscar", {"consulta": "gols croacia", "ano": 2018, "fase": "semifinal"}, [], "Quem marcou?", {})
assert [c[0] for c in falso.chamadas[antes:]] == ["Quem marcou?", "gols croacia"]
assert falso.chamadas[-1][1] == falso.chamadas[-2][1] == {"anos": {2018}, "fase": "semifinal", "selecao": None}

# Plano B registrado no passo.
ag_b = AgenteFerramentas(ConexaoFalsa(), recuperador=RecuperadorFalso(descartar=True))
passo = {}
ag_b._executar("buscar", {"consulta": "placar", "fase": "final"}, [], None, passo)
assert passo["filtro_descartado"] is True

# Sem filtros: os parametros novos nem existem, e o que o modelo mandar a mais e descartado.
assert set(busca(ferramentas(True))) == {"consulta", "ano", "fase", "selecao"}
assert set(busca(ferramentas(False))) == {"consulta", "ano"}
assert busca(ferramentas(True))["fase"]["enum"] == list(FASES)
sem = AgenteFerramentas(ConexaoFalsa(), recuperador=RecuperadorFalso(), filtros=False)
sem._executar("buscar", {"consulta": "placar", "fase": "final", "selecao": "Brasil"}, [], None, {})
assert sem.recuperador.chamadas[-1] == ("placar", {"anos": None, "fase": None, "selecao": None})

# No Groq o esquema aceita null nos opcionais, inclusive no enum da fase (senao: erro 400).
fase_remota = busca(conexao.llm.ferramentas)["fase"]
assert fase_remota["type"] == ["string", "null"] and None in fase_remota["enum"], fase_remota

print("teste_agente_busca: ok")
