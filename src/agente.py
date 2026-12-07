"""Agente das Copas: busca hibrida + modelo local respondendo com base nos trechos.

Uso: python src/agente.py [--mostrar-trechos] [--pensar] [--v2 | --agente] [--modelo arquivo.gguf]
"""
import argparse
import re
import time

from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from recuperar import Recuperador
from calculos import FONTE as FONTE_CALCULO
from roteador import criar_roteador, executar, parece_texto
from servidor_llm import MODELO, PROVEDORES, conectar_llm

NAO_ENCONTREI = "Não encontrei essa informação na base."

REGRAS = (
    "Você responde perguntas sobre as Copas do Mundo de futebol masculino (1930 a 2026).\n"
    "Regras:\n"
    "1. Use somente as informações dos trechos numerados. Não use conhecimento próprio.\n"
    f"2. Se os trechos não trazem a resposta, responda exatamente: \"{NAO_ENCONTREI}\"\n"
    "3. Responda em português, de forma curta e direta (até 3 frases).\n"
    "4. Depois de cada informação, indique entre colchetes o número do trecho de onde ela veio, por exemplo [2].\n"
    "Exemplo: se perguntarem algo que não aparece nos trechos (como a capital de um país, "
    f"ou o resultado de uma Copa que não está nos trechos), responda apenas \"{NAO_ENCONTREI}\""
)
# Modelos pequenos esquecem regras distantes: repetimos a principal junto da pergunta.
LEMBRETE = ("Responda usando só os trechos acima, citando os números. Se a resposta não estiver "
            f"neles, escreva apenas: {NAO_ENCONTREI}")
PERGUNTA = "Trechos:\n{contexto}\n\nPergunta: {pergunta}\n\n" + LEMBRETE

PROMPT = ChatPromptTemplate.from_messages([
    ("system", REGRAS),
    ("human", PERGUNTA + " Escreva somente a resposta final, sem explicar o raciocínio."),
])
# Tokens que o modelo pode gerar. Pensando, o raciocinio tambem conta nesse limite.
MAX_TOKENS = {False: 250, True: 700}


def _numeros(texto):
    """Numeros do texto, sem as citacoes [1] e com virgula decimal igual a ponto."""
    texto = re.sub(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]", " ", texto)
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", texto)}


def numeros_estranhos(resposta, fonte):
    """Numeros que o modelo escreveu e que nao existem no resultado do calculo."""
    return sorted(_numeros(resposta) - _numeros(fonte), key=float)


def limpar_resposta(texto):
    """Tira o raciocinio (<think>) e padroniza citacoes: o gpt-oss escreve 【1】 ou 【1†L2】 em vez de [1]."""
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S)
    texto = re.sub(r"【\s*(\d+(?:\s*,\s*\d+)*)[^】]*】", r"[\1]", texto)
    return texto.strip() or "[sem resposta final]"


def montar_contexto(trechos):
    return "\n\n".join(f"[{i}] {doc.page_content}" for i, doc in enumerate(trechos, 1))


class Agente:
    def __init__(self, conexao, recuperador=None, pensar=False, v2=False):
        """conexao: ConexaoLLM (servidor_llm.py), local ou remota."""
        self.recuperador = recuperador or Recuperador.criar()
        llm = conexao.chat(max_tokens=MAX_TOKENS[pensar])
        # LCEL: o prompt preenchido vai para o modelo, e o texto da resposta e extraido.
        # Com o pensamento ligado, o servidor devolve o raciocinio em outro campo:
        # aqui chega so a resposta final.
        self.cadeia = PROMPT | llm | StrOutputParser()
        # v2: antes de buscar, o roteador decide se a pergunta pede um calculo.
        self.roteador = None
        if v2:
            llm_rota = conexao.chat(max_tokens=120)
            self.roteador = criar_roteador(llm_rota)

    def responder(self, pergunta):
        rota, funcao, calculo = None, None, None
        if self.roteador:
            if parece_texto(pergunta):
                rota = {"tipo": "texto", "filtro_previo": True}
            else:
                escolha = self.roteador.invoke({"pergunta": pergunta}).escolha
                rota = escolha.model_dump()
                funcao, calculo = executar(escolha)
        if calculo:  # o resultado do calculo vira o unico trecho
            trechos = [Document(page_content=calculo, metadata={
                "tipo": "calculo", "fonte": "Cálculo sobre a base", "secao": funcao, "url": "dados/"})]
        else:
            trechos = self.recuperador.invoke(pergunta)
        texto = self.cadeia.invoke({"contexto": montar_contexto(trechos), "pergunta": pergunta})
        texto = limpar_resposta(texto)
        verificacao = None
        if calculo:
            estranhos = numeros_estranhos(texto, calculo)
            verificacao = f"falhou: {', '.join(estranhos)}" if estranhos else "ok"
            if estranhos:  # o modelo copiou errado: mostra o calculo como ele e
                texto = calculo.replace(FONTE_CALCULO, "").strip() + " [1]"
        numeros = re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", texto)
        citados = sorted({int(n) for grupo in numeros for n in grupo.split(",")
                          if 1 <= int(n) <= len(trechos)})
        return {"resposta": texto, "trechos": trechos, "citados": citados,
                "rota": rota, "verificacao": verificacao}


def mostrar_fontes(resultado):
    numeros = resultado["citados"] or range(1, len(resultado["trechos"]) + 1)
    titulo = "Fontes citadas:" if resultado["citados"] else "Trechos consultados (nenhum foi citado):"
    print(titulo)
    for n in numeros:
        m = resultado["trechos"][n - 1].metadata
        print(f"  [{n}] {m['fonte']} > {m['secao']} ({m['url']})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mostrar-trechos", action="store_true")
    parser.add_argument("--pensar", action="store_true", help="liga o modo de pensamento do modelo")
    parser.add_argument("--v2", action="store_true", help="liga o roteador de calculos (somas e rankings)")
    parser.add_argument("--agente", action="store_true", help="modo agente: o modelo encadeia ferramentas")
    parser.add_argument("--reranker", help="modelo CrossEncoder do Hugging Face")
    parser.add_argument("-k", type=int, default=4, help="quantos trechos vao para o modelo")
    parser.add_argument("--provedor", choices=["local", *PROVEDORES], default="local",
                        help="local (llama-server) ou uma API; a chave fica no .env")
    parser.add_argument("--modelo", help=f"local: arquivo .gguf em modelos/ (padrao {MODELO.name}); API: nome do modelo")
    args = parser.parse_args()

    print("Carregando a busca e o modelo...")
    with conectar_llm(args.provedor, args.modelo, pensar=args.pensar) as conexao:
        recuperador = Recuperador.criar(modelo_reranker=args.reranker, k=args.k)
        if args.agente:
            from modo_agente import AgenteFerramentas  # importa daqui: modo_agente usa este modulo
            agente = AgenteFerramentas(conexao, recuperador=recuperador)
        else:
            agente = Agente(conexao, recuperador=recuperador, pensar=args.pensar, v2=args.v2)
        print("Pronto. Texto da Wikipédia (CC BY-SA 4.0). Enter vazio para sair.")
        while True:
            pergunta = input("\nPergunta: ").strip()
            if not pergunta:
                break
            inicio = time.time()
            resultado = agente.responder(pergunta)
            if args.mostrar_trechos:
                for i, doc in enumerate(resultado["trechos"], 1):
                    print(f"  [{i}] {doc.page_content[:200]}...")
            if args.agente:
                for passo in resultado["rota"]["passos"]:
                    print(f"  passo: {passo}")
            print(f"\n{resultado['resposta']}\n")
            if NAO_ENCONTREI not in resultado["resposta"]:
                mostrar_fontes(resultado)
            print(f"({time.time() - inicio:.0f} s)")


if __name__ == "__main__":
    main()
