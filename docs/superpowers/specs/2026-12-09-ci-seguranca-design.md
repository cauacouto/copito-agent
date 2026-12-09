# Pipeline de CI com gates de seguranca (2026-12-09)

## Por que
Seguir boas praticas de seguranca no repositorio publico antes de publicar o site (Cloud Run, adiado):
nenhuma chave no codigo ou no historico, nenhuma dependencia com falha grave conhecida, e dependencias
sempre atualizadas.

## Metas / fora do escopo
- Metas: CI no GitHub Actions a cada push/PR na `main` e semanal; gates de seguranca que reprovam o build;
  Dependabot; README com a secao e o selo.
- Fora: deploy automatico no Cloud Run; exigir PR com aprovacao (push direto na `main` continua);
  escanear a imagem final (build de ~30 min por causa do indice).
- Anti-meta: pipeline que reprova por ruido (falha sem correcao, falso positivo sem como aceitar) ou que
  ela mesma vire risco (actions por tag mutavel, permissoes largas).

## Caminhos considerados
1. So Trivy (vuln + misconfig + secret) + Dependabot: simples, mas nao olha o historico do Git.
2. **Trivy + Gitleaks + Dependabot + testes (escolhido)**: Gitleaks cobre o historico inteiro; o teste da
   API garante que o gate nao aprova codigo quebrado.
3. So ferramentas nativas do GitHub (CodeQL, alertas): nao usa o Trivy, que foi pedido.

## Desenho aprovado
- `.github/workflows/ci.yml`: gatilhos push e pull_request na `main`, `schedule` semanal e `workflow_dispatch`.
  `permissions: contents: read` no topo; `security-events: write` so no job que envia SARIF.
- Job testes: Python 3.12, `requirements-producao.txt`, roda `testes/teste_api.py` (agente falso, sem cota).
- Job segredos: Gitleaks no historico inteiro (`fetch-depth: 0`); qualquer achado reprova.
- Job Trivy nos arquivos: scanners vuln, misconfig e secret; relatorio SARIF para a aba Security; gate
  reprova HIGH/CRITICAL com correcao disponivel (`--ignore-unfixed`).
- Job Trivy na imagem base (`python:3.12-slim`): pacotes do sistema, mesmo gate.
- Excecoes em `.trivyignore`, cada uma com o motivo.
- `.github/dependabot.yml`: pip (raiz), docker (raiz), github-actions; semanal; minor/patch agrupados.
- Actions fixadas por SHA completo do commit (com a versao em comentario); versao do Trivy fixa.
- Antes do primeiro push: rodar Trivy e Gitleaks localmente via Docker.
- README: secao da pipeline + selo de status. Passo a passo para o usuario ligar no navegador:
  secret scanning, push protection, alertas e atualizacoes de seguranca do Dependabot.

## Deixado para quem implementa
- Configuracao do Gitleaks (`.gitleaks.toml`) so se houver falso positivo, com justificativa.
- Como o Dependabot lida com `torch==2.15.0+cpu` e o `--extra-index-url` (ignorar o torch se der problema).
- Dependencias extras do teste (ex.: `httpx` para o `TestClient`).
