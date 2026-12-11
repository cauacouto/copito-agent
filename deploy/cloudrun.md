# Publicar no Google Cloud Run

O site e a API sao um servico so (Dockerfile na raiz). O modelo e o gpt-oss no Groq; a chave entra
como segredo do Google, nunca no codigo nem na imagem.

## 1. Conta e projeto (uma vez, no navegador)

1. Em https://console.cloud.google.com crie um projeto (ex.: `agente-da-copa`).
2. Ative a cobranca do projeto (pede cartao). O uso deste site fica dentro do gratuito do Cloud Run;
   o unico custo previsto e o armazenamento da imagem no Artifact Registry (a imagem tem cerca de
   2 GB e o gratuito e 0,5 GB: centavos de dolar por mes).
3. Crie um alerta de orcamento: Faturamento > Orcamentos e alertas > Criar orcamento, valor R$ 5,
   alertas por e-mail em 50%, 90% e 100%. O alerta avisa; ele nao desliga o servico.

## 2. Deploy (no Cloud Shell: o icone `>_` no topo do console)

```bash
# projeto
gcloud config set project SEU_PROJETO
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com

# chave do Groq como segredo: digite a chave quando pedir (nao aparece na tela nem no historico)
read -s -p "Chave do Groq: " CHAVE; echo
printf %s "$CHAVE" | gcloud secrets create groq-api-key --data-file=-
unset CHAVE

# o servico pode ler o segredo
NUMERO=$(gcloud projects describe "$(gcloud config get-value project)" --format='value(projectNumber)')
gcloud secrets add-iam-policy-binding groq-api-key \
  --member="serviceAccount:${NUMERO}-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor

# codigo e deploy (o Cloud Build monta a imagem a partir do Dockerfile)
# O repositorio e privado: o clone pede usuario (cauacouto) e senha. Na senha, cole um token
# fine-grained do GitHub (Settings > Developer settings > Fine-grained tokens) com acesso SO a este
# repositorio, permissao Contents: Read-only e validade curta. Apague o token depois do deploy.
git clone https://github.com/cauacouto/copito-agent.git
cd copito-agent
gcloud run deploy agente-da-copa --source . --region us-central1 \
  --memory 2Gi --cpu 1 --cpu-boost --min-instances 0 --max-instances 1 --timeout 120 \
  --allow-unauthenticated --set-secrets GROQ_API_KEY=groq-api-key:latest
```

No fim o comando mostra o endereco do site (`https://agente-da-copa-....run.app`).

Por que essas opcoes:
- `--memory 2Gi`: a API usa ~1,2 GB (o e5-small roda no PyTorch).
- `--max-instances 1`: os contadores de limite (15 perguntas por pessoa, 95% da cota do Groq) ficam
  na memoria; com uma instancia so, eles valem para todo mundo. Tambem limita o custo.
- `--min-instances 0`: sem visitas, o servico dorme e nao gasta; a primeira visita depois disso espera
  o servidor acordar (carregar o modelo de embeddings). `--cpu-boost` acelera essa subida.
- Quando a instancia dorme, os contadores zeram. O limite real do Groq continua valendo: se a cota
  acabar, o site mostra "O Copito descansa ate amanha".
- Reranker da busca (`BUSCA_RERANKER`): fica desligado (variavel ausente). Liga-lo pede baixar o
  modelo na imagem (como o e5 no Dockerfile), mais ~120 MB de RAM e alguns segundos por pergunta
  (~5 s medidos com o Gemma na maquina local). Ver a secao "Re-rank e metadados" do README.

## 3. Atualizar depois

```bash
cd copito-agent && git pull   # pede usuario e token de novo (crie outro, se apagou o anterior)
gcloud run deploy agente-da-copa --source . --region us-central1
```
As opcoes do primeiro deploy (memoria, segredo...) ficam guardadas no servico.

## 4. Trocar a chave do Groq

```bash
read -s -p "Nova chave: " CHAVE; echo
printf %s "$CHAVE" | gcloud secrets versions add groq-api-key --data-file=-; unset CHAVE
gcloud run services update agente-da-copa --region us-central1 --set-secrets GROQ_API_KEY=groq-api-key:latest
```
