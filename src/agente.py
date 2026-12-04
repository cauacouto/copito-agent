"""Agente das Copas: busca hibrida + modelo local respondendo com base nos trechos.

Uso: python src/agente.py [--mostrar-trechos]
"""
import argparse
import re
import time

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from recuperar import Recuperador
from servidor_llm import servidor_llm

NAO_ENCONTREI = "Não encontrei essa informação na base."

PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "Você responde perguntas sobre as Copas do Mundo de futebol masculino (1930 a 2026).\n"
     "Regras:\n"
     "1. Use somente as informações dos trechos numerados. Não use conhecimento próprio.\n"
     f"2. Se os trechos não trazem a resposta, responda exatamente: \"{NAO_ENCONTREI}\"\n"
     "3. Responda em português, de forma curta e direta (até 3 frases).\n"
     "4. Depois de cada informação, indique entre colchetes o número do trecho de onde ela veio, por exemplo [2].\n"
     "Exemplo: se perguntarem algo que não aparece nos trechos (como a capital de um país, "
     f"ou o resultado de uma Copa que não está nos trechos), responda apenas \"{NAO_ENCONTREI}\""),
    # Modelos pequenos esquecem regras distantes: repetimos a principal junto da pergunta.
    ("human", "Trechos:\n{contexto}\n\nPergunta: {pergunta}\n\n"
              "Responda usando só os trechos acima, citando os números. Se a resposta não estiver "
              f"neles, escreva apenas: {NAO_ENCONTREI}"),
])


def montar_contexto(trechos):
    return "\n\n".join(f"[{i}] {doc.page_content}" for i, doc in enumerate(trechos, 1))


class Agente:
    def __init__(self, url_llm, recuperador=None):
        self.recuperador = recuperador or Recuperador.criar()
        llm = ChatOpenAI(base_url=url_llm, api_key="local", model="local",
                         temperature=0, max_tokens=250, timeout=900)
        # LCEL: o prompt preenchido vai para o modelo, e o texto da resposta e extraido.
        self.cadeia = PROMPT | llm | StrOutputParser()

    def responder(self, pergunta):
        trechos = self.recuperador.invoke(pergunta)
        texto = self.cadeia.invoke({"contexto": montar_contexto(trechos), "pergunta": pergunta})
        texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S).strip()
        citados = sorted({int(n) for n in re.findall(r"\[(\d+)\]", texto) if 1 <= int(n) <= len(trechos)})
        return {"resposta": texto, "trechos": trechos, "citados": citados}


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
    args = parser.parse_args()

    print("Carregando a busca e o modelo...")
    with servidor_llm() as url:
        agente = Agente(url)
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
            print(f"\n{resultado['resposta']}\n")
            if NAO_ENCONTREI not in resultado["resposta"]:
                mostrar_fontes(resultado)
            print(f"({time.time() - inicio:.0f} s)")


if __name__ == "__main__":
    main()
