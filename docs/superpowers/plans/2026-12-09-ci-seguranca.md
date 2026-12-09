# Pipeline de CI com gates de seguranca: plano de implementacao

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CI no GitHub Actions que roda o teste da API e reprova o build por segredo no historico ou vulnerabilidade alta/critica com correcao; Dependabot semanal.

**Architecture:** Um workflow `.github/workflows/ci.yml` com quatro jobs independentes (testes, segredos, trivy-arquivos, trivy-imagem-base). Trivy e Gitleaks rodam pelas imagens Docker oficiais fixadas por digest (nao por actions de terceiros); as actions do GitHub ficam fixadas por SHA. `.github/dependabot.yml` para pip, docker e github-actions.

**Tech Stack:** GitHub Actions, Trivy (`aquasec/trivy`), Gitleaks (`ghcr.io/gitleaks/gitleaks`), actionlint (`rhysd/actionlint`), Dependabot, Python 3.12.

**Spec:** `docs/superpowers/specs/2026-12-09-ci-seguranca-design.md`

## Global Constraints

- Gatilhos: push e pull_request na `main`, `schedule` semanal, `workflow_dispatch`.
- `permissions: contents: read` no topo; `security-events: write` so no job que envia SARIF.
- Gate do Trivy: `--severity HIGH,CRITICAL --ignore-unfixed --exit-code 1`.
- Gitleaks: historico inteiro (`fetch-depth: 0`); qualquer achado reprova.
- Toda action por SHA completo com `# vX.Y.Z` ao lado; imagens Docker por `@sha256:` com a tag em comentario.
- Excecao do Trivy so em `.trivyignore`, cada linha com comentario do motivo.
- Push direto na `main` (sem PR obrigatorio). Commit com o e-mail noreply ja configurado e a linha Co-Authored-By.
- Escrever README pelo Edit, nunca por script (barra invertida vira caractere de controle).
- Sem a CLI `gh`: status das execucoes pela API publica (`curl https://api.github.com/repos/cauacouto/worldcup-archive/actions/runs`).

## Review Focus

- `.env` local (com a chave do Groq) nunca pode ser escaneado nem aparecer em log: os scans locais rodam num clone limpo em scratchpad, nunca na pasta do projeto.
- Achado do Trivy em `requirements.txt` (ambiente local, nao vai para producao): corrigir subindo a versao e rodando o teste; `.trivyignore` so se nao houver versao corrigida compativel.
- `torch==2.15.0+cpu` com `--extra-index-url`: o Dependabot pode falhar ao resolver; se falhar, `ignore` do torch no `dependabot.yml` com comentario.
- Agendamento semanal reprovando sem commit novo (CVE nova): esperado; o README explica como agir.
- Job de testes instalando PyTorch: usar cache do pip (`setup-python` com `cache: pip` e `cache-dependency-path: requirements-producao.txt`).

---

### Task 1: Linha de base local dos scans (e correcoes)

**Files:**
- Create (se preciso): `.trivyignore`
- Modify (se preciso): `requirements.txt`, `requirements-producao.txt`, `Dockerfile`

**Interfaces:**
- Produces: versoes fixas de Trivy e Gitleaks (tag + digest) e os comandos exatos de scan, reusados no workflow da Task 2.

- [ ] **Step 1: Fixar versoes**: ultima versao estavel de `aquasec/trivy` e `ghcr.io/gitleaks/gitleaks`; anotar tag e digest (`docker pull` + `docker inspect --format '{{index .RepoDigests 0}}'`).
- [ ] **Step 2: Clone limpo** do commit atual em `<scratchpad>/ci-scan` (`git clone` da pasta local, sem `.env`, `.venv`, `indice`).
- [ ] **Step 3: Rodar os gates (esperado: podem falhar = linha de base)**
  - `trivy fs --scanners vuln,misconfig,secret --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 /src`
  - `trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 python:3.12-slim`
  - `gitleaks git /src --redact --exit-code 1` (historico completo)
- [ ] **Step 4: Tratar cada achado**: dependencia -> subir para a versao corrigida; Dockerfile -> corrigir; imagem base sem correcao nao reprova (`--ignore-unfixed`); falso positivo -> `.trivyignore` ou `.gitleaks.toml` com motivo. Segredo real no historico -> PARAR e avisar o usuario (revogar a chave vale mais que reescrever o historico).
- [ ] **Step 5: Se mexeu em dependencia**, rodar `.venv\Scripts\python.exe testes\teste_api.py`. Esperado: `teste da API: tudo certo`.
- [ ] **Step 6: Repetir o Step 3 ate os tres saírem com codigo 0.**
- [ ] **Step 7: Commit** (so se houve mudanca): `git commit -m "Correcoes apontadas pelo Trivy/Gitleaks"`.

### Task 2: Workflow `ci.yml`

**Files:**
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: digests e comandos da Task 1.
- Produces: nome do workflow `CI` (o selo da Task 3 usa `actions/workflows/ci.yml/badge.svg`).

- [ ] **Step 1: Resolver SHAs** de `actions/checkout`, `actions/setup-python`, `github/codeql-action` (ultima versao estavel; `git ls-remote --tags`).
- [ ] **Step 2: Escrever o workflow** com os jobs:
  - `testes`: checkout, setup-python 3.12 com cache pip, `pip install -r requirements-producao.txt`, `python testes/teste_api.py`.
  - `segredos`: checkout `fetch-depth: 0`, `docker run` do Gitleaks (digest) com `git /repo --redact --exit-code 1`.
  - `trivy-arquivos` (`security-events: write`): Trivy fs com `--format sarif --output trivy.sarif` sem gate (todas as severidades) -> `codeql-action/upload-sarif` (`if: always()`); depois o passo de gate com as flags globais.
  - `trivy-imagem-base`: Trivy image `python:3.12-slim` com o gate.
  - `concurrency` por ref com `cancel-in-progress: true`; `timeout-minutes` em cada job.
- [ ] **Step 3: Validar**: `docker run --rm -v <repo>:/repo -w /repo rhysd/actionlint:<versao>`. Esperado: sem saida, codigo 0.
- [ ] **Step 4: Commit e push**; acompanhar pela API publica ate `conclusion: success` nos quatro jobs. Falhou -> ler o log, corrigir, repetir.

### Task 3: Dependabot, README e configuracoes do GitHub

**Files:**
- Create: `.github/dependabot.yml`
- Modify: `README.md` (secao nova no fim + selo abaixo do titulo)

- [ ] **Step 1: `dependabot.yml`** (version 2): `pip` em `/`, `docker` em `/`, `github-actions` em `/`; `schedule.interval: weekly`; grupo por ecossistema para `minor` e `patch`; `open-pull-requests-limit: 5`.
- [ ] **Step 2: Validar**: o YAML abre sem erro (`python -c "import yaml,sys; yaml.safe_load(open(sys.argv[1]))" .github/dependabot.yml`) e as chaves batem com a documentacao oficial do Dependabot (o actionlint nao cobre esse arquivo).
- [ ] **Step 3: README**: secao "CI e seguranca" (o que cada job faz, o gate, como tratar uma falha: subir versao ou `.trivyignore` com motivo; como rodar os scans localmente pelo Docker) e o selo do workflow.
- [ ] **Step 4: Commit e push**; confirmar o CI verde de novo.
- [ ] **Step 5: Entregar ao usuario o passo a passo no navegador**: Settings > Advanced Security: Dependabot alerts, Dependabot security updates, Secret Protection (secret scanning) e Push protection; aba Insights > Dependency graph > Dependabot para ver as primeiras execucoes.
