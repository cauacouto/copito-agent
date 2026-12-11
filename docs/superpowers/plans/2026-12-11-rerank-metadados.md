# Re-rank e metadados na busca do agente: plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** enriquecer os trechos com `fase` e seleções citadas, deixar o gpt-oss filtrar a busca por eles (self-query), permitir o reranker no agente e na API, e medir cada técnica.

**Architecture:** um módulo novo `src/metadados.py` concentra as regras (fase, seleções, filtro pelo código, comparação de filtros). `src/indexar.py` grava os campos novos; `Recuperador.buscar` aplica filtros explícitos no Chroma e no BM25 com plano B; `buscar` do agente ganha `fase` e `selecao`. O reranker que já existe passa a poder ser ligado na API.

**Tech Stack:** Python 3.12, LangChain, Chroma 1.5.9 (listas em metadados com `$contains`), rank-bm25, sentence-transformers (CrossEncoder), FastAPI, Groq (gpt-oss-120b).

**Spec:** `docs/superpowers/specs/2026-12-11-rerank-metadados-design.md`

## Global Constraints

- Fases (conjunto fechado, nesta grafia): `grupos`, `segunda_fase`, `dezesseis_avos`, `oitavas`, `quartas`, `semifinal`, `terceiro_lugar`, `final`.
- Nome do campo de metadados das seleções: `selecoes` (lista de nomes canônicos de `calculos.SELECOES`). Chroma recusa lista vazia: sem seleção, a chave fica fora. Sem fase, a chave `fase` fica fora (Chroma não aceita `None`).
- Alemanha Ocidental conta como Alemanha (convenção FIFA, já em `calculos.APELIDOS`).
- Reranker: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, **desligado por padrão** em todo lugar.
- Testes são scripts com `assert`, sem pytest, rodados com `.\.venv\Scripts\python.exe testes\<arquivo>.py`; não chamam modelo nem gastam cota; entram no CI (`.github/workflows`, job que já roda `testes/teste_api.py`).
- Cota do Groq: ≈120 perguntas/dia (200 mil tokens). Nenhuma rodada pode passar disso; dividir em dias.
- Nunca pedir a chave do Groq no chat; não versionar o ID da organização (o `avaliar_respostas.py` já mascara).
- Commit e push a cada tarefa, com o e-mail noreply já configurado no repositório. Mensagens terminam com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- README: editar com a ferramenta Edit, não por script (barras invertidas viram caracteres de controle).

## Review Focus

1. O modelo manda `selecao` com apelido ou nome fora da base ("Holanda", "seleção brasileira", "Brazil"): normaliza com `achar_selecao`; se não achar, o filtro de seleção é ignorado e a busca não zera. Teste na Tarefa 5.
2. O modelo manda `fase` fora do enum ("Final", "finais", "semi-final", "mata-mata"): normaliza para o enum quando dá; senão ignora, sem erro. Teste na Tarefa 5.
3. Texto com "Irlanda do Norte", "Coreia do Sul", "Alemanha Ocidental": só a seleção certa entra (sem "Irlanda", sem "Coreia do Norte"; Alemanha Ocidental → Alemanha). Teste na Tarefa 1.
4. Pergunta com "quartas de final", "oitavas de final", "semifinal": o filtro pelo código não pode dar `final`. Teste na Tarefa 1.
5. Filtro de fase tira trechos de artigo que têm a resposta (ex.: estádio da final, que está numa seção sem fase): o plano B não cobre, porque a busca não zera. Coberto por medição: o lote 5 inclui pelo menos 2 perguntas assim (Tarefa 4) e a regressão roda a 13 (Tarefa 8).

---

### Tarefa 1: regras de metadados (`src/metadados.py`)

**Files:**
- Create: `src/metadados.py`
- Create: `testes/teste_metadados.py`
- Modify: `.github/workflows/ci.yml` (job de testes: mais um passo `python testes/teste_metadados.py`)

**Interfaces:**
- Consumes: `calculos.SELECOES`, `calculos.APELIDOS`, `calculos.SINONIMOS`, `calculos.achar_selecao`.
- Produces:
  - `FASES: tuple[str, ...]` (os 8 valores das Global Constraints, nessa ordem)
  - `fase_de_secao(secao: str) -> str | None`
  - `normalizar_fase(texto: str) -> str | None`: texto livre do modelo ou da pergunta → valor de `FASES` ou `None`
  - `selecoes_citadas(texto: str) -> list[str]`: nomes canônicos, na ordem da primeira aparição, sem repetir
  - `filtro_da_pergunta(pergunta: str) -> dict`: `{"fase": str | None, "selecao": str | None}` (caminho A)
  - `comparar_filtro(esperado: dict, usado: dict) -> str`: um de `"certo"`, `"faltou"`, `"errado"`, `"sobrou"`

- [ ] **Passo 1: escrever o teste que falha** em `testes/teste_metadados.py` (mesmo cabeçalho de `sys.path` de `teste_api.py`). Asserções:

```python
assert FASES == ("grupos", "segunda_fase", "dezesseis_avos", "oitavas", "quartas", "semifinal", "terceiro_lugar", "final")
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
    "Quadrangular final": "final", "Introdução": None, "História > Origem": None, "Artilharia": None,
}
for secao, fase in casos.items():
    assert fase_de_secao(secao) == fase, (secao, fase_de_secao(secao))
assert normalizar_fase("Final") == "final" and normalizar_fase("semi-final") == "semifinal"
assert normalizar_fase("quartas de final") == "quartas" and normalizar_fase("disputa do 3º lugar") == "terceiro_lugar"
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
print("teste_metadados: ok")
```

Confira antes nos dados a grafia exata de "Irlanda do Norte", "Coreia do Sul" e "Países Baixos" em `calculos.SELECOES` e ajuste o teste se a base usar outra.

- [ ] **Passo 2: rodar e ver falhar** — `.\.venv\Scripts\python.exe testes\teste_metadados.py` → `ModuleNotFoundError: No module named 'metadados'`.

- [ ] **Passo 3: implementar `src/metadados.py`.** Comparações sem acento e em minúsculas (reaproveitar a ideia de `calculos._sem_acento`). `fase_de_secao`: percorre os segmentos de `secao.split(" > ")` do último para o primeiro e devolve o primeiro que casa; um segmento "Grupo X" devolve `segunda_fase` se algum segmento casa com "segunda fase", senão `grupos`; "jogo(s) desempate" não casa (sobe para o pai); "primeira rodada" é `oitavas` (1934 e 1938 eram mata-mata); "quadrangular final" é `final`. Testar `terceiro`/`3º lugar`, `semi`, `quartas`, `oitavas`, `dezesseis avos` antes de `final`. `normalizar_fase` usa as mesmas regras num texto solto. `selecoes_citadas`: casa por palavra inteira os nomes de `SELECOES` mais as chaves de `APELIDOS` e `SINONIMOS`, do nome mais longo para o mais curto, apagando o trecho casado antes de seguir (assim "Irlanda do Norte" não gera "Irlanda"); devolve canônicos via `achar_selecao`, na ordem de aparição. `filtro_da_pergunta`: fase pela primeira expressão de fase achada (com `final` só quando não for "quartas/oitavas/semi... de final"), seleção = primeira de `selecoes_citadas`. `comparar_filtro` olha só `fase` e `selecao`: o que o esperado pede e o usado não tem → `faltou`; valor diferente → `errado`; usado tem o que o esperado não pede → `sobrou`; senão `certo` (`faltou` e `errado` ganham de `sobrou`).

- [ ] **Passo 4: rodar e ver passar** — mesmo comando → `teste_metadados: ok`.

- [ ] **Passo 5: rodar nas fases reais** — um comando curto que aplica `fase_de_secao` a todas as `secao` distintas de `dados/partidas/*.json` e lista as que dão `None`. Esperado: nenhuma. Se aparecer alguma, acrescentar a regra e um caso no teste.

- [ ] **Passo 6: commit e push** — `git add src/metadados.py testes/teste_metadados.py .github/workflows/` ; mensagem "Metadados: fase normalizada, selecoes citadas e filtro pelo codigo (com testes)".

---

### Tarefa 2: indexação com os campos novos

**Files:**
- Modify: `src/indexar.py` (`documentos_dos_artigos`, `documentos_das_partidas`, `documentos_da_artilharia`, `main`)

**Interfaces:**
- Consumes: `fase_de_secao`, `selecoes_citadas` (Tarefa 1).
- Produces: cada trecho no Chroma com `fase` (quando houver) e `selecoes` (quando houver), além dos campos de hoje. Função `enriquecer(metadata: dict, texto: str) -> dict` em `src/indexar.py`, usada pelos três geradores.

- [ ] **Passo 1: acrescentar ao `teste_metadados.py`** um teste de `enriquecer`:

```python
from indexar import enriquecer
m = enriquecer({"tipo": "partida", "secao": "Fase final > Semifinais", "ano": 2014}, "Alemanha 7 x 1 Brasil")
assert m["fase"] == "semifinal" and m["selecoes"] == ["Alemanha", "Brasil"]
m = enriquecer({"tipo": "artigo", "secao": "História", "ano": 0}, "texto sem seleção")
assert "fase" not in m and "selecoes" not in m
```

- [ ] **Passo 2: rodar e ver falhar** (`ImportError: enriquecer`).
- [ ] **Passo 3: implementar `enriquecer`** (devolve uma cópia com as chaves novas só quando têm valor) e chamá-la nos três geradores. Em trechos de artigo, as seleções vêm do texto **sem** o cabeçalho "Título > Seção" (o título "Copa do Mundo FIFA de 2014" não cita seleção, mas títulos de seção podem citar). Em `main`, depois das contagens que já existem, imprimir quantos trechos há por `fase` e por `tipo` sem `selecoes`.
- [ ] **Passo 4: rodar e ver passar.**
- [ ] **Passo 5: refazer o índice** — `cd src; ..\.venv\Scripts\python.exe indexar.py` (gera embeddings dos 2216 trechos; pode levar vários minutos). Esperado: 2216 trechos, contagem por fase sem nenhum trecho de partida fora das fases, e a conferência:

```
.\.venv\Scripts\python.exe -c "import chromadb; c=chromadb.PersistentClient('indice').get_collection('wiki_c1200_o200'); print(len(c.get(where={'$and':[{'ano':2014},{'fase':'final'}]})['ids']), c.get(where={'selecoes':{'$contains':'Alemanha'}}, limit=1)['metadatas'])"
```
→ pelo menos 1 trecho na final de 2014 e um trecho com `Alemanha` em `selecoes`.

- [ ] **Passo 6: rodar `avaliar_busca.py`** sem mudanças nela (`cd src; ..\.venv\Scripts\python.exe avaliar_busca.py`) e confirmar o mesmo total de antes em `hibrida+ano` (37/38 com k=4). O índice novo não pode mudar a busca sem filtro.
- [ ] **Passo 7: commit e push** — "Indexacao grava fase e selecoes citadas em cada trecho".

---

### Tarefa 3: filtros explícitos no `Recuperador`, com plano B

**Files:**
- Modify: `src/recuperar.py`
- Create: `testes/teste_recuperar.py`
- Modify: `.github/workflows/ci.yml` (mais um passo de teste)

**Interfaces:**
- Consumes: `normalizar_fase`, `calculos.achar_selecao`.
- Produces:
  - `Recuperador.buscar(consulta: str, *, anos: set[int] | None = None, fase: str | None = None, selecao: str | None = None) -> tuple[list[Document], dict]`. O dict diz o que valeu: `{"anos": [...], "fase": str | None, "selecao": str | None, "descartado": bool}`.
  - `Recuperador.invoke(consulta)` continua igual (equivale a `buscar(consulta)[0]`).

Regras: anos = `anos` explícitos ∪ `anos_citados(consulta)` (este só se `filtrar_ano`); `fase` passa por `normalizar_fase` e `selecao` por `achar_selecao` (o que não normaliza é ignorado e não entra no dict). O filtro vira `where` do Chroma (`$and` de `ano $in`, `fase $eq`, `selecoes $contains`, com só um termo quando há só um) e o mesmo teste em Python na lista do BM25. **Plano B:** se `fase` ou `selecao` estavam ativos e a fusão não trouxe nenhum trecho, refaz só com os anos e marca `descartado: True`. O reranker continua agindo depois da fusão, como hoje.

- [ ] **Passo 1: escrever o teste que falha** em `testes/teste_recuperar.py`: monta um `Recuperador` sem o e5, com `langchain_chroma.Chroma(client=chromadb.EphemeralClient(), collection_name="teste_filtros", embedding_function=DeterministicFakeEmbedding(size=64))`, uns 8 documentos com metadados no formato da Tarefa 2 (ex.: final de 2014 Alemanha x Argentina, semifinal de 2014 Alemanha x Brasil, final de 2010, um artigo de 2014 sem fase, artilharia) e `BM25Okapi` sobre `tokens(...)`. Asserções:

```python
docs, info = r.buscar("placar Alemanha 2014", fase="semifinal")
assert docs and all(d.metadata["fase"] == "semifinal" for d in docs) and info["descartado"] is False
docs, info = r.buscar("placar 2014", selecao="Brasil")
assert all("Brasil" in d.metadata.get("selecoes", []) for d in docs)
docs, info = r.buscar("placar", anos={2010}, fase="final")
assert all(d.metadata["ano"] == 2010 for d in docs)
docs, info = r.buscar("placar 2014", fase="dezesseis_avos")        # nenhum trecho com essa fase
assert docs and info["descartado"] is True and info["anos"] == [2014]
docs, info = r.buscar("placar 2014", selecao="Seleção Inventada")  # nome que não existe: ignorado
assert docs and info["selecao"] is None and info["descartado"] is False
docs, info = r.buscar("placar 2014", fase="finais")                 # fora do enum, mas normaliza
assert info["fase"] == "final"
assert [d.page_content for d in r.invoke("placar 2014")] == [d.page_content for d in r.buscar("placar 2014")[0]]
print("teste_recuperar: ok")
```

- [ ] **Passo 2: rodar e ver falhar** (`AttributeError: buscar`).
- [ ] **Passo 3: implementar `buscar`** e fazer `_get_relevant_documents` chamá-la. `_vetorial` e `_palavras` recebem o filtro montado no lugar de `anos`.
- [ ] **Passo 4: rodar e ver passar**; rodar também `teste_api.py` e `teste_metadados.py`.
- [ ] **Passo 5: `avaliar_busca.py`** de novo: `hibrida+ano` igual ao da Tarefa 2.
- [ ] **Passo 6: commit e push** — "Recuperador.buscar: filtros por ano, fase e selecao no Chroma e no BM25, com plano B".

---

### Tarefa 4: lote 5 e medição da busca sem modelo

**Files:**
- Modify: `avaliacao/perguntas.json` (ids 127 a 138, `"origem": "filtro"`)
- Modify: `src/avaliar_busca.py`

**Interfaces:**
- Consumes: `Recuperador.buscar`, `filtro_da_pergunta`, `comparar_filtro`.
- Produces: perguntas com o campo novo `filtro_esperado: {"fase": str | None, "selecao": str | None}` (o ano continua vindo do texto); resultados em `avaliacao/resultados/`.

- [ ] **Passo 1: escrever as 12 perguntas.** Perguntas de texto, com `fatos` no formato atual, em que a busca sem filtro tende a trazer o jogo ou a fase errada: final x semifinal do mesmo ano, jogo de uma seleção numa Copa com muitos jogos parecidos, "decisão", "jogo que valeu o bronze", 3º lugar, um jogo de grupo de uma seleção. Incluir pelo menos 2 perguntas cuja resposta esteja num trecho de **artigo sem fase**, embora a pergunta cite uma fase (ex.: estádio ou público de uma final) — ver Review Focus 5. Antes de gravar, confirmar com `avaliar_busca.situacao_na_base` (ou buscando nos `dados/`) que cada resposta existe na base (`inteira`). Não rodar nenhuma busca antes da revisão do usuário: é uma medida limpa.
- [ ] **Passo 2: PARAR e mostrar as 12 perguntas ao usuário** (pergunta, resposta esperada, filtro esperado). Ajustar o que ele pedir. Só seguir com a aprovação dele.
- [ ] **Passo 3: `avaliar_busca.py`**: novas configurações, todas híbridas com ano: `+codigo` (filtros de `filtro_da_pergunta`), `+esperado` (filtros de `filtro_esperado`, que é o teto: o melhor que um filtro perfeito daria), e, com `--reranker`, `+rerank` e `+codigo+rerank`. As perguntas sem `filtro_esperado` usam filtro vazio em `+esperado`. Imprimir também, para o lote 5, a contagem de `comparar_filtro(esperado, filtro_da_pergunta)` e quantas vezes o plano B entrou. Nomes de saída: os de hoje.
- [ ] **Passo 4: medir** — `cd src; ..\.venv\Scripts\python.exe avaliar_busca.py` e `..\.venv\Scripts\python.exe avaliar_busca.py --reranker cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`. Guardar os dois JSON. Esperado: as 38 antigas sem queda em `+codigo`; anotar o ganho no lote 5, a posição média e o tempo por pergunta.
- [ ] **Passo 5: commit e push** — "Lote 5 (busca com filtro) e medicao sem modelo: codigo, filtro esperado e reranker".

---

### Tarefa 5: self-query no agente

**Files:**
- Modify: `src/modo_agente.py` (`FERRAMENTAS`/`PARAMETROS`, `AgenteFerramentas.__init__`, `_buscar`, `_executar`)
- Modify: `src/avaliar_respostas.py`
- Create: `testes/teste_agente_busca.py`
- Modify: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `Recuperador.buscar` (Tarefa 3), `FASES`.
- Produces:
  - `ferramentas(filtros: bool) -> list[dict]`: com `filtros=True`, `buscar` tem `consulta`, `ano`, `fase` (string com `enum` = `FASES`) e `selecao` (string). Com `False`, só `consulta` e `ano`. `FERRAMENTAS = ferramentas(True)` continua existindo para quem já importa.
  - `AgenteFerramentas(conexao, recuperador=None, filtros=True)`.
  - Cada passo de `buscar` registra `passo["filtro"] = {"anos", "fase", "selecao"}` (o que valeu) e `passo["filtro_descartado"] = True` quando o plano B entrou em alguma das listas.
  - `avaliar_respostas.py --sem-filtros` (sufixo `_semfiltros` no nome do arquivo). Cada resultado ganha `"filtro_usado"` (o filtro do primeiro `buscar`, ou `{}`) e, quando a pergunta tem `filtro_esperado`, `"filtro"`: `comparar_filtro(...)`. O resumo final imprime a contagem de `filtro`.

Descrições (curtas, sem regra nova no prompt de sistema, porque regra no prompt já piorou o agente antes): `fase` = "opcional: fase do jogo, só se a pergunta citar uma"; `selecao` = "opcional: seleção, só se a pergunta for sobre um jogo ou a campanha de uma seleção". O `ano` deixa de ser colado na consulta e vai como `anos={ano}`. Na primeira busca (intercalada), os mesmos filtros valem nas duas listas. O reranker, quando existe, age em cada lista antes da intercalação: é o que já acontece, porque `recuperador_amplo` é cópia do `recuperador`; deixar isso escrito no docstring de `_buscar`.

- [ ] **Passo 1: escrever o teste que falha** em `testes/teste_agente_busca.py`: cria o agente com `AgenteFerramentas.__new__(AgenteFerramentas)` e põe `recuperador` e `recuperador_amplo` falsos, que registram os argumentos de `buscar` e devolvem um `Document` fixo com `info` fixo. Asserções:

```python
passo = {}
ag._executar("buscar", {"consulta": "placar", "ano": 2014, "fase": "semifinal", "selecao": "Brasil"}, [], None, passo)
assert falso.chamadas[-1] == ("placar", {"anos": {2014}, "fase": "semifinal", "selecao": "Brasil"})
assert passo["filtro"]["fase"] == "semifinal"
ag._executar("buscar", {"consulta": "placar", "fase": None, "selecao": None}, [], None, {})   # nulos do gpt-oss
assert falso.chamadas[-1] == ("placar", {"anos": None, "fase": None, "selecao": None})
ag._executar("buscar", {"consulta": "placar", "ano": "2014"}, [], None, {})                  # ano como texto
assert falso.chamadas[-1][1]["anos"] == {2014}
nomes = lambda fs: set(next(f for f in fs if f["function"]["name"] == "buscar")["function"]["parameters"]["properties"])
assert nomes(ferramentas(True)) == {"consulta", "ano", "fase", "selecao"} and nomes(ferramentas(False)) == {"consulta", "ano"}
print("teste_agente_busca: ok")
```

(Nome desconhecido e fase fora do enum já ficaram cobertos no `Recuperador`, na Tarefa 3.) O falso também precisa provar que, com `pergunta` preenchida, as duas listas recebem os mesmos filtros.

- [ ] **Passo 2: rodar e ver falhar.**
- [ ] **Passo 3: implementar** conforme as Interfaces. `PARAMETROS` e `SEM_PARAMETROS` passam a vir das ferramentas da instância (`self.ferramentas`) onde forem usados.
- [ ] **Passo 4: rodar e ver passar** os quatro testes (`teste_api`, `teste_metadados`, `teste_recuperar`, `teste_agente_busca`).
- [ ] **Passo 5: fumaça com o modelo** (gasta 3 perguntas de cota): `cd src; ..\.venv\Scripts\python.exe avaliar_respostas.py --provedor groq --agente --ids 4 13 127`. Esperado: respostas coerentes e `filtro` aparecendo nos passos impressos.
- [ ] **Passo 6: commit e push** — "Agente: buscar com fase e selecao (self-query) e comparacao do filtro na avaliacao".

---

### Tarefa 6: reranker ligável na API

**Files:**
- Modify: `src/api.py` (onde cria `Recuperador.criar()`, perto da linha 69)
- Modify: `testes/teste_api.py`

**Interfaces:**
- Produces: variável de ambiente `BUSCA_RERANKER` (nome do modelo; vazia ou ausente = sem reranker), lida como as outras em `api.py` (bloco das linhas 46-52) e passada como `Recuperador.criar(modelo_reranker=...)`.

- [ ] **Passo 1: teste que falha** em `teste_api.py`: trocar o `lambda` de `api.Recuperador.criar` por um que guarda os `kwargs`; com `BUSCA_RERANKER` ausente → `modelo_reranker` é `None`; com o módulo recarregado e a variável definida → recebe o nome.
- [ ] **Passo 2: rodar e ver falhar.** **Passo 3: implementar.** **Passo 4: rodar e ver passar.**
- [ ] **Passo 5:** em `deploy/cloudrun.md`, uma linha dizendo que `BUSCA_RERANKER` fica desligada e que ligá-la exige baixar o modelo na imagem (mais ~120 MB de RAM e ~5 s por pergunta na medição do Gemma).
- [ ] **Passo 6: commit e push** — "API: reranker opcional por BUSCA_RERANKER (desligado por padrao)".

---

### Tarefa 7: medição com o gpt-oss (2 dias de cota)

**Files:**
- Create: `avaliacao/resultados/respostas_groq_*` (gerados)

Perguntas: as 38 de texto (ids 1-18 e 23-42) mais o lote 5 (127-138) = 50 por rodada, ≈85 mil tokens. Duas rodadas por dia.

- [ ] **Passo 1 (dia 1): sem nada novo** — `cd src; ..\.venv\Scripts\python.exe avaliar_respostas.py --provedor groq --agente --sem-filtros --ids 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 127 128 129 130 131 132 133 134 135 136 137 138`
- [ ] **Passo 2 (dia 1): filtros** — o mesmo comando sem `--sem-filtros`.
- [ ] **Passo 3 (dia 2): reranker** — `--sem-filtros --reranker cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`.
- [ ] **Passo 4 (dia 2): os dois** — `--reranker cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`.
Se alguma rodada parar por limite (arquivo `_parcial`), retomar no dia seguinte só com os ids que faltaram.
- [ ] **Passo 5: revisão à mão** das quatro rodadas (certa / parcial / errada), como nas avaliações anteriores, e a tabela por rodada: texto x/38, lote 5 x/12, mediana de tempo, filtro do modelo (certo/faltou/errado/sobrou) e quantas vezes o plano B entrou. Mostrar ao usuário e decidir com ele a combinação padrão (filtros ligados ou não; reranker ligado ou não).
- [ ] **Passo 6: commit e push** — "gpt-oss: medicao de filtros e reranker (texto + lote 5)".

---

### Tarefa 8: regressão, padrões e README

**Files:**
- Modify: `src/modo_agente.py` (só se a decisão do usuário mudar o padrão de `filtros`)
- Modify: `README.md`

- [ ] **Passo 1: regressão com a combinação escolhida** (1-2 dias de cota): as 80 perguntas (`avaliar_respostas.py --provedor groq --agente`), `avaliar_conversas.py` e os atalhos (`--perguntas atalhos.json`). Critério do spec: nada pior que a linha de base (texto 38/38, vários passos 26/26, recusas 4/4, cálculo 11/12, conversas 10/10). Conferir em especial a 13 (estádio da final de 2014). Se piorar, mostrar ao usuário antes de mudar qualquer padrão.
- [ ] **Passo 2: README** — seção nova "Re-rank e metadados (2026-12)": o que cada técnica faz neste projeto (bi-encoder x cross-encoder; enriquecer x filtrar; self-query), as tabelas das Tarefas 4 e 7, o custo (tempo, cota, RAM) e as lições. Atualizar a linha de uso do reranker da seção "Reranker".
- [ ] **Passo 3: commit e push** — "Re-rank e metadados: regressao, padroes e licoes no README".
- [ ] **Passo 4:** lembrar o usuário de que a imagem Docker precisa ser montada de novo antes do deploy (o índice é gerado dentro dela), e atualizar a memória do projeto com os resultados.
