# Agente da Copa: site + API (FastAPI) numa imagem so, para o Google Cloud Run.
# Modelo de linguagem: gpt-oss no Groq (a chave entra como segredo, GROQ_API_KEY, no deploy).
# Imagem base fixada pelo digest (o Dependabot propoe a troca quando sai uma nova).
# O estagio "base" aplica as correcoes de seguranca do Debian que ainda nao chegaram a imagem oficial;
# o CI monta so ele (docker build --target base) e o Trivy escaneia o sistema da imagem de producao.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

FROM base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface \
    LLM_PROVEDOR=groq

WORKDIR /app
COPY requirements-producao.txt .
RUN pip install -r requirements-producao.txt

COPY src/ src/
COPY dados/artigos/ dados/artigos/
COPY dados/partidas/ dados/partidas/
COPY dados/artilharia/ dados/artilharia/
COPY dados/sedes.json dados/sedes.json
COPY front/ front/

# O indice de busca e montado aqui, a partir dos artigos do repositorio (so a colecao padrao),
# e o modelo de embeddings fica baixado na imagem: o servidor sobe sem baixar nada.
RUN cd src && python indexar.py
ENV HF_HUB_OFFLINE=1

# Roda sem privilegios de administrador.
RUN useradd --create-home copito && chown -R copito /app
USER copito
WORKDIR /app/src

# O Cloud Run informa a porta em $PORT.
CMD exec uvicorn api:app --host 0.0.0.0 --port ${PORT:-8080}
