"""Modo agente (--agente): o modelo conduz um ciclo de ferramentas (tool calling).

Diferenca para a v2: la o modelo escolhe UMA rota e o codigo executa. Aqui ele
recebe a lista de ferramentas e decide, passo a passo, qual chamar; ve cada
resultado antes do passo seguinte e pode encadear chamadas (buscar quem foi o
artilheiro de 2026, depois somar os gols dele). Quando nao pede mais nenhuma
ferramenta, o texto que ele escreveu e a resposta final.

O ciclo e escrito a mao, sem o agente pronto do LangChain, para cada passo
ficar visivel:
  mensagens = [regras, pergunta]
  repete ate MAX_PASSOS: modelo -> pediu ferramentas? executa e devolve o resultado : fim
"""
import difflib
import re
import uuid
from itertools import zip_longest

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from openai import BadRequestError

from agente import NAO_ENCONTREI, limpar_resposta, numeros_estranhos
from calculos import FONTE as FONTE_CALCULO
from calculos import FUNCOES, achar_jogador, achar_selecao, final_de, selecao_por_posicao
from metadados import FASES
from recuperar import Recuperador
from roteador import AGREGADO

MAX_PASSOS = 4  # rodadas de ferramentas por pergunta; depois disso o modelo tem de responder
MAX_TOKENS = 250


def _ferramenta(nome, descricao, **parametros):
    """Descricao no formato da OpenAI, que o llama.cpp (--jinja) poe no prompt do Gemma.
    parametros: nome=(tipo, descricao); os que comecam com "opcional" nao sao obrigatorios."""
    return {"type": "function", "function": {
        "name": nome, "description": descricao,
        "parameters": {"type": "object",
                       "properties": {p: {"type": t, "description": d} for p, (t, d) in parametros.items()},
                       "required": [p for p, (_, d) in parametros.items() if not d.startswith("opcional")]}}}


def _aceitando_nulo(ferramenta):
    """Copia em que os parametros opcionais aceitam null. A API do Groq valida os argumentos contra
    o esquema e recusa a resposta inteira (erro 400) quando o modelo manda "ano": null; o llama.cpp
    nao valida. So vale para o remoto: o esquema vai no prompt, e mudar o do Gemma mudaria a base."""
    funcao = ferramenta["function"]
    parametros = funcao["parameters"]
    propriedades = {p: (v if p in parametros["required"] else
                        {**v, "type": [v["type"], "null"], **({"enum": [*v["enum"], None]} if "enum" in v else {})})
                    for p, v in parametros["properties"].items()}
    return {**ferramenta, "function": {**funcao, "parameters": {**parametros, "properties": propriedades}}}


def _ferramenta_buscar(filtros):
    """buscar com ou sem os filtros de metadados (fase e selecao), para medir com e sem."""
    parametros = {"consulta": ("string", "o que procurar, em português"),
                  "ano": ("integer", "opcional: ano da Copa, se a pergunta citar um")}
    if filtros:
        parametros |= {"fase": ("string", "opcional: fase do jogo, só se a pergunta citar uma"),
                       "selecao": ("string", "opcional: seleção, só se a pergunta for sobre um jogo ou a "
                                             "campanha de uma seleção")}
    ferramenta = _ferramenta("buscar", "Busca trechos dos artigos da Wikipédia: fatos de UMA Copa ou de um jogo "
                             "(campeão, final, placar, artilheiro de uma Copa, mascote, sede, história).",
                             **parametros)
    if filtros:
        ferramenta["function"]["parameters"]["properties"]["fase"]["enum"] = list(FASES)
    return ferramenta


OUTRAS_FERRAMENTAS = [
    _ferramenta("gols_de", "Total de gols de um jogador somando TODAS as Copas.",
                jogador=("string", "nome do jogador (se a pergunta não diz o nome, descubra antes com buscar)")),
    _ferramenta("estatisticas_de", "Participações, jogos, vitórias, empates, derrotas, gols e títulos de uma "
                "seleção somando TODAS as Copas.",
                selecao=("string", "nome da seleção em português (se a pergunta não diz, descubra antes com buscar)")),
    _ferramenta("confronto", "Histórico de jogos entre duas seleções em Copas.",
                selecao1=("string", "primeira seleção"), selecao2=("string", "segunda seleção")),
    _ferramenta("final_de", "Sede, campeã, vice-campeã, placar e gols da final de uma Copa, e a disputa do "
                "terceiro lugar, direto dos dados dos jogos.",
                ano=("integer", "ano da Copa")),
    _ferramenta("campanha", "Todos os jogos de uma seleção em UMA Copa, fase por fase, e onde ela terminou.",
                selecao=("string", "nome da seleção em português"), ano=("integer", "ano da Copa")),
    _ferramenta("ranking_titulos", "Quantos títulos cada seleção tem."),
    _ferramenta("artilheiros_historicos", "Maiores artilheiros da história, somando todas as Copas."),
    _ferramenta("recordes_em_uma_copa", "Jogadores que fizeram mais gols numa única Copa."),
    _ferramenta("gols_por_copa", "Copas com mais gols no total e com maior média de gols por jogo."),
    _ferramenta("maiores_goleadas", "Maiores goleadas da história das Copas."),
    _ferramenta("penaltis", "Quantos jogos foram decididos nos pênaltis e quem mais venceu disputas."),
]


def ferramentas(filtros=True):
    return [_ferramenta_buscar(filtros), *OUTRAS_FERRAMENTAS]


def parametros_de(lista):
    return {f["function"]["name"]: set(f["function"]["parameters"]["properties"]) for f in lista}


FERRAMENTAS = ferramentas()
PARAMETROS = parametros_de(FERRAMENTAS)
CALCULOS = {nome: funcao for nome, (funcao, _) in FUNCOES.items()}

REGRAS = (
    "Você responde perguntas sobre as Copas do Mundo de futebol masculino (1930 a 2026) usando ferramentas.\n"
    "Regras:\n"
    "1. Sempre chame uma ferramenta antes de responder. Não use conhecimento próprio, nem em perguntas fáceis.\n"
    "2. Use buscar para fatos de uma Copa ou de um jogo. Use as outras ferramentas para somas e "
    "comparações entre várias Copas.\n"
    "3. Se a pergunta depende de um nome que ela não diz (por exemplo \"o artilheiro de 2026\" ou "
    "\"a campeã de 2010\"), descubra o nome antes (com final_de para campeã, vice ou terceiro lugar; "
    "senão com buscar) e só depois chame a ferramenta de cálculo.\n"
    "4. A resposta final usa só o que as ferramentas mostraram e indica o número do trecho entre "
    "colchetes, por exemplo [2].\n"
    f"5. Se as ferramentas não trazem a resposta, responda exatamente: \"{NAO_ENCONTREI}\"\n"
    "6. Responda em português, de forma curta e direta (até 3 frases)."
)
# Vai junto de cada resultado: modelos pequenos esquecem regras distantes e a propria
# pergunta (sem repeti-la, paravam no 1o passo: achavam o artilheiro e nao somavam os gols).
LEMBRETE = ("Pergunta: {pergunta}\nSe os resultados já respondem TUDO o que a pergunta pede, escreva a "
            "resposta final citando os números dos trechos. Se falta alguma parte (por exemplo uma soma de "
            "todas as Copas), chame outra ferramenta.")
# Rede de seguranca no codigo: o modelo as vezes para depois de buscar ("o artilheiro foi
# Mbappe, com 10 gols") sem fazer a soma pedida. Regra no prompt nao resolveu (piorou outras
# respostas); aqui, se a pergunta tem palavra de soma e nenhum calculo foi feito, o ciclo
# devolve um aviso e da mais uma rodada. Uma vez so por pergunta.
PEDE_CALCULO = re.compile(AGREGADO.pattern + r"|\bt[ií]tulos\b", re.I)
AVISO_CALCULO = ("Atenção: a pergunta pede um total ou uma comparação entre Copas, e você ainda não usou "
                 "nenhuma ferramenta de cálculo. Chame a ferramenta adequada (por exemplo gols_de, "
                 "estatisticas_de, confronto ou ranking_titulos), usando os nomes que você já encontrou.")
ULTIMO_PASSO = ("Não chame mais ferramentas. Responda agora só com o que as ferramentas mostraram, citando os "
                f"números dos trechos; se não for suficiente, escreva apenas: {NAO_ENCONTREI}")


HISTORICO_MAX = 3  # turnos anteriores que voltam para o modelo


NOME_TENTADO = re.compile(r"attempted to call tool '([^']+)'")
SEM_PARAMETROS = sorted(f["function"]["name"] for f in FERRAMENTAS if not f["function"]["parameters"]["required"])


def _invocar(llm, mensagens):
    """Chama o modelo, contornando chamadas de ferramenta que a API recusa.
    O Groq valida o que o modelo gerou e devolve 400 ("Tool call validation failed") quando o nome
    ou os argumentos nao batem com as ferramentas. O gpt-oss escreve "artits_historicos" no lugar de
    "artilheiros_historicos" sempre (nao e acaso: errou igual em duas rodadas). A mensagem de erro
    diz o nome tentado: se ele parece o de uma ferramenta SEM parametros, a chamada e refeita aqui,
    com o nome certo (nao falta nenhum argumento). Senao, tenta o modelo mais uma vez."""
    try:
        return llm.invoke(mensagens)
    except BadRequestError as erro:
        texto = str(erro)
        if "tool call validation" not in texto.lower():
            raise
        tentado = NOME_TENTADO.search(texto)
        parecido = difflib.get_close_matches(tentado.group(1), SEM_PARAMETROS, n=1, cutoff=0.6) if tentado else []
        if parecido:
            chamada = {"name": parecido[0], "args": {}, "id": f"corrigida-{uuid.uuid4().hex[:8]}", "type": "tool_call"}
            return AIMessage(content="", tool_calls=[chamada], additional_kwargs={"nome_corrigido": tentado.group(1)})
        return llm.invoke(mensagens)


def _tokens(resposta):
    """Tokens gastos numa chamada (entrada + saida), para o limite diario do site."""
    uso = getattr(resposta, "usage_metadata", None) or {}
    return int(uso.get("total_tokens") or 0)


class AgenteFerramentas:
    def __init__(self, conexao, recuperador=None, filtros=True):
        """filtros: buscar recebe fase e selecao (self-query); False volta ao buscar so com ano."""
        self.recuperador = recuperador or Recuperador.criar()
        self.ferramentas = ferramentas(filtros)
        self.parametros = parametros_de(self.ferramentas)
        # Copia que devolve o dobro de candidatos, para a fusao das duas consultas ter o que escolher.
        self.recuperador_amplo = self.recuperador.model_copy(update={"k": 2 * self.recuperador.k})
        llm = conexao.chat(max_tokens=MAX_TOKENS)  # ConexaoLLM: local ou API
        lista = [_aceitando_nulo(f) for f in self.ferramentas] if conexao.remoto else self.ferramentas
        self.llm = llm.bind_tools(lista)
        # Ultimo passo: as mesmas ferramentas no prompt (o inicio fica igual e o cache do
        # llama.cpp e reaproveitado), mas proibidas na resposta.
        self.llm_final = llm.bind_tools(lista, tool_choice="none")

    def _buscar(self, consulta, pergunta=None, **filtros):
        """Busca com a consulta do modelo. Na primeira busca de cada pergunta, busca tambem com a
        pergunta original: a consulta escrita pelo modelo as vezes perde o foco ("gol do titulo de
        2026" virou "artilheiro de 2026"). As listas sao intercaladas (1o da pergunta, 1o da
        consulta, 2o da pergunta...). RRF nao serve aqui: ele premia o que aparece nas duas
        listas, e com consultas tao diferentes o melhor de cada uma (o trecho com Zagallo)
        perdia para trechos medianos presentes nas duas.
        filtros (anos, fase, selecao) valem nas duas listas. O reranker, quando ligado, reordena cada
        lista antes da intercalacao (recuperador_amplo e copia do recuperador, com o mesmo reranker).
        Devolve (trechos, filtro), como Recuperador.buscar."""
        if not pergunta:
            return self.recuperador.buscar(consulta, **filtros)
        (da_pergunta, f1), (da_consulta, f2) = (self.recuperador_amplo.buscar(pergunta, **filtros),
                                                self.recuperador_amplo.buscar(consulta, **filtros))
        escolhidos = {}
        for par in zip_longest(da_pergunta, da_consulta):  # zip pararia na lista mais curta
            for doc in filter(None, par):
                escolhidos.setdefault(doc.page_content, doc)
        filtro = f2 | {"anos": sorted(set(f1["anos"]) | set(f2["anos"])), "descartado": f1["descartado"] or f2["descartado"]}
        return list(escolhidos.values())[:self.recuperador.k], filtro

    def _executar(self, nome, argumentos, trechos, pergunta=None, passo=None):
        """Roda uma ferramenta e devolve o texto que o modelo vai ler.
        Os trechos recebem numeros unicos na pergunta inteira, para as citacoes [n] valerem.
        pergunta: a pergunta original, passada so na primeira busca (ver _buscar).
        passo: o registro do passo, onde fica anotada a troca de descricao por nome."""
        # Descarta argumentos que a ferramenta nao tem (o gpt-oss as vezes manda {"": {}} para as
        # que nao tem parametros) e os nulos: assim a chamada vale em vez de virar erro.
        argumentos = {k: v for k, v in argumentos.items() if k in self.parametros.get(nome, ()) and v is not None}
        if nome == "buscar":
            consulta = str(argumentos.get("consulta") or "").strip()
            ano = str(argumentos.get("ano", "")).strip()
            # Self-query: o modelo escolhe o filtro; fase e selecao sao conferidas no Recuperador
            # (nome desconhecido e ignorado, e se o filtro zera a busca ela e refeita sem ele).
            documentos, filtro = self._buscar(consulta, pergunta, anos={int(ano)} if ano.isdigit() else None,
                                              fase=argumentos.get("fase"), selecao=argumentos.get("selecao"))
            if passo is not None:
                passo["filtro"] = {chave: filtro[chave] for chave in ("anos", "fase", "selecao")}
                if filtro["descartado"]:
                    passo["filtro_descartado"] = True
        elif nome in CALCULOS:
            # Mesma rede de seguranca do roteador: "gols do Brasil" vindo como gols_de(jogador="Brasil").
            if (nome == "gols_de" and not achar_jogador(str(argumentos.get("jogador", "")))
                    and achar_selecao(str(argumentos.get("jogador", "")))):
                nome, argumentos = "estatisticas_de", {"selecao": argumentos["jogador"]}
            # O modelo as vezes passa a descricao no lugar do nome: confronto("Vice-campea de 2014", ...).
            # Se o texto diz posicao + ano, o codigo troca pela selecao e mostra a final como fonte.
            anos, trocas = [], {}
            for campo in ("selecao", "selecao1", "selecao2"):
                valor = str(argumentos.get(campo) or "")
                achado = valor and not achar_selecao(valor) and selecao_por_posicao(valor)
                if achado:
                    argumentos = {**argumentos, campo: achado[0]}
                    trocas[valor] = achado[0]
                    anos.append(achado[1])
            if trocas and passo is not None:
                passo["trocou"] = trocas
            try:
                texto = CALCULOS[nome](**argumentos)
            except Exception as erro:  # argumento errado ou faltando: o modelo le o erro e tenta de novo
                return f"Erro ao chamar {nome}({argumentos}): {erro}"
            if not texto:
                return (f"{nome} não encontrou {argumentos} na base. Confira o nome; se a pergunta não diz "
                        "o nome, descubra com final_de (campeã, vice, terceiro) ou com buscar.")
            # "argumentos" guarda com que dados o calculo rodou: a API usa para montar os cards.
            documentos = [Document(page_content=final_de(ano), metadata={
                "tipo": "calculo", "fonte": "Cálculo sobre a base", "secao": "final_de", "url": "dados/",
                "argumentos": {"ano": ano}})
                for ano in dict.fromkeys(anos)]
            documentos.append(Document(page_content=texto, metadata={
                "tipo": "calculo", "fonte": "Cálculo sobre a base", "secao": nome, "url": "dados/",
                "argumentos": argumentos}))
        else:
            return f"A ferramenta {nome} não existe."
        if not documentos:
            return "Nenhum trecho encontrado."
        linhas = []
        for doc in documentos:
            ja_visto = next((i for i, t in enumerate(trechos, 1) if t.page_content == doc.page_content), None)
            if ja_visto:  # nao repete o texto: economiza o contexto de 4096 tokens
                linhas.append(f"[{ja_visto}] (já mostrado acima)")
            else:
                trechos.append(doc)
                linhas.append(f"[{len(trechos)}] {doc.page_content}")
        return "\n\n".join(linhas)

    def responder(self, pergunta, historico=None):
        """historico: turnos anteriores da conversa, [{"pergunta": ..., "resposta": ...}], para
        perguntas de continuacao ("E em 2018?"). Entram so as ultimas, como texto: os trechos e as
        ferramentas de antes nao voltam (o contexto do Gemma e de 4096 tokens)."""
        mensagens = [SystemMessage(REGRAS)]
        for turno in (historico or [])[-HISTORICO_MAX:]:
            anterior = re.sub(r"\s*\[\d+(?:\s*,\s*\d+)*\]", "", str(turno.get("resposta", "")))  # [n] de antes nao vale aqui
            mensagens += [HumanMessage(str(turno.get("pergunta", ""))[:300]), AIMessage(anterior[:600])]
        mensagens.append(HumanMessage(pergunta))
        trechos, passos, erro, avisou, tokens = [], [], None, False, 0
        try:
            for _ in range(MAX_PASSOS):
                resposta = _invocar(self.llm, mensagens)
                tokens += _tokens(resposta)
                mensagens.append(resposta)
                if not resposta.tool_calls:  # nao pediu ferramenta: o texto e a resposta final...
                    # final_de so identifica a selecao (1o passo): nao conta como a soma pedida
                    fez_calculo = any(t.metadata.get("tipo") == "calculo" and t.metadata.get("secao") != "final_de"
                                      for t in trechos)
                    if trechos and not fez_calculo and not avisou and PEDE_CALCULO.search(pergunta):
                        # ...a menos que falte a soma pedida: avisa e da mais uma rodada
                        avisou = True
                        passos.append({"aviso": "falta calculo"})
                        mensagens.append(HumanMessage(AVISO_CALCULO))
                        continue
                    break
                for chamada in resposta.tool_calls:
                    primeira_busca = chamada["name"] == "buscar" and not any(
                        p.get("ferramenta") == "buscar" for p in passos)
                    passos.append({"ferramenta": chamada["name"], "argumentos": chamada["args"]})
                    if resposta.additional_kwargs.get("nome_corrigido"):  # ver _invocar
                        passos[-1]["nome_corrigido"] = resposta.additional_kwargs["nome_corrigido"]
                    resultado = self._executar(chamada["name"], chamada["args"], trechos,
                                               pergunta if primeira_busca else None, passos[-1])
                    mensagens.append(ToolMessage(f"{resultado}\n\n{LEMBRETE.format(pergunta=pergunta)}", tool_call_id=chamada["id"]))
            else:  # gastou os passos e ainda queria ferramentas
                passos.append({"limite": MAX_PASSOS})
                mensagens.append(HumanMessage(ULTIMO_PASSO))
                resposta = _invocar(self.llm_final, mensagens)
                tokens += _tokens(resposta)
            texto = resposta.content or ""
        except BadRequestError as e:  # tipicamente: a conversa passou do contexto do servidor
            erro, texto = str(e)[:200], ""
        texto = limpar_resposta(texto)

        if not trechos and NAO_ENCONTREI not in texto:
            # Respondeu sem chamar nenhuma ferramenta: e conhecimento proprio, sem fonte.
            passos.append({"respondeu_sem_ferramenta": texto})
            texto = NAO_ENCONTREI

        verificacao = None
        calculos = [t for t in trechos if t.metadata.get("tipo") == "calculo"]
        if calculos:  # como na v2: todo numero da resposta tem de vir de algum resultado
            fonte = pergunta + " " + " ".join(t.page_content for t in trechos)
            estranhos = numeros_estranhos(texto, fonte)
            verificacao = f"falhou: {', '.join(estranhos)}" if estranhos else "ok"
            if estranhos and len(calculos) == 1:  # copiou errado: mostra o calculo como ele e
                n = trechos.index(calculos[0]) + 1
                texto = calculos[0].page_content.replace(FONTE_CALCULO, "").strip() + f" [{n}]"

        numeros = re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", texto)
        citados = sorted({int(n) for grupo in numeros for n in grupo.split(",")
                          if 1 <= int(n) <= len(trechos)})
        return {"resposta": texto, "trechos": trechos, "citados": citados,
                "rota": {"tipo": "agente", "passos": passos, **({"erro": erro} if erro else {})},
                "verificacao": verificacao, "tokens": tokens}
