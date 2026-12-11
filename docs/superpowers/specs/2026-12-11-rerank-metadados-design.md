# Re-rank e metadados na busca do agente

Data: 2026-12-11. Caminho escolhido pelo usuário: **B** (enriquecer por regras + o modelo decide o filtro + reranker).

## Por que

Projeto de estudo. O usuário viu no curso três técnicas de busca: enriquecer os trechos com metadados, filtrar a busca por eles e reordenar os candidatos com um reranker. Quer aplicá-las no Copito e entender, com números, o que cada uma muda. O sucesso aqui é **aprender e medir com clareza**, mais do que subir o placar: com o gpt-oss as 80 perguntas atuais já estão quase todas certas (texto 38/38, vários passos 26/26).

## Como está hoje

- Índice Chroma 1.5.9 (`wiki_c1200_o200`, 2216 trechos: 1068 partidas, 970 artigos, 178 artilharia), embeddings `multilingual-e5-small`, busca híbrida vetorial + BM25 com RRF (`src/recuperar.py`).
- Metadados de cada trecho: `tipo`, `fonte`, `secao`, `ano`, `url`. Só o `ano` filtra, e sai de uma regex no texto da consulta. O filtro vale no Chroma (`$in`) e no BM25 (filtro na lista em Python).
- Nas partidas, `secao` traz a fase como a Wikipédia escreve: "Semifinais", "Semi-finais", "Semifinal", "Quartas-de-Final", "Decisão do terceiro lugar", "Quadrangular final"... Não dá para filtrar por fase.
- A ferramenta `buscar` do agente (`src/modo_agente.py`) já tem `consulta` e `ano`; o `ano` é colado na consulta para a regex achar. A primeira busca de cada pergunta intercala a consulta do modelo com a pergunta original (`_buscar`).
- Reranker: `Recuperador` já aceita um CrossEncoder opcional (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`), que relê os 12 melhores e escolhe os k. Medido só com o Gemma: sem ganho com k=4, ~5 s por pergunta. Nem a API nem o modo agente usam.

## Objetivos

1. **Enriquecer** cada trecho, na indexação, com campos novos tirados por regras: `fase` normalizada e as seleções citadas.
2. **Filtrar**: a ferramenta `buscar` ganha `fase` e `selecao`; o gpt-oss preenche quando a pergunta pede; o filtro vale no Chroma e no BM25.
3. **Reordenar**: o reranker existente pode ser ligado no modo agente e na API.
4. **Medir** cada técnica sozinha e juntas, com um lote novo de perguntas difíceis para a busca, e registrar no README o que se aprendeu.

## Não objetivos

- Enriquecimento por LLM (resumos, perguntas hipotéticas): custo de 3 dias de cota no Groq ou horas no Gemma (caminho C, descartado).
- Otimizar para o Gemma ou mexer no roteador da v2 (decisão de 2026-12-07: foco no gpt-oss).
- Trocar o banco vetorial ou o modelo de embeddings.
- Ligar o reranker em produção por padrão antes dos números mostrarem ganho.

## Anti-objetivos (seria fracasso mesmo funcionando)

- Piorar as 80 perguntas atuais com o gpt-oss.
- Um filtro errado do modelo zerar a busca sem plano B (a resposta vira "não sei" onde antes acertava).
- Deixar a resposta bem mais lenta sem ganho medido.
- Gastar a cota do Groq a ponto de não caber no dia (≈120 perguntas/dia).

## Desenho

### 1. Enriquecimento (indexação, `src/indexar.py`)

- `fase`: um valor de um conjunto fechado: `grupos`, `segunda_fase`, `dezesseis_avos`, `oitavas`, `quartas`, `semifinal`, `terceiro_lugar`, `final`. Tirada de `secao` por regras que toleram as grafias da Wikipédia (hífen, maiúsculas, singular/plural, acentos quebrados). Partidas e artilharia sempre têm um valor quando a fase existe; trechos de artigo recebem fase só quando a seção é claramente de uma fase (ex.: "Final", "Semifinais"); senão o campo fica vazio. "Quadrangular final" (1950) e outros casos especiais: decisão do construtor, registrada no código.
- Seleções citadas: as seleções que aparecem no texto do trecho, reconhecidas com a lista e os apelidos que já existem no código (`achar_selecao` em `src/calculos.py`, incluindo Alemanha Ocidental → Alemanha). Vale para todos os tipos.
- Formato no Chroma: o construtor confere se o Chroma 1.5.9 filtra listas em metadados. Se não filtrar, usa um campo booleano por seleção (ex.: `sel_brasil: true`) ou outra forma equivalente. A interface do `Recuperador` não depende dessa escolha.
- Um script ou modo de inspeção mostra a contagem por `fase` e os trechos sem fase, para conferir as regras à mão.
- O índice precisa ser refeito (e, mais tarde, a imagem Docker).

### 2. Filtro (`src/recuperar.py`)

- O `Recuperador` passa a aceitar filtros explícitos por chamada: `anos`, `fase` e `selecao`, além do ano lido do texto, que continua como hoje.
- O mesmo filtro vale nas duas buscas: `where` no Chroma e filtro equivalente no BM25.
- **Plano B:** se a busca com `fase`/`selecao` não trouxer nenhum trecho, ela roda de novo sem esses dois filtros (mantendo o ano). Fica registrado no passo que o filtro foi descartado.
- Uma função de regras tira `fase` e `selecao` do texto da pergunta (o "filtro pelo código", caminho A). Ela serve de comparação nas medições e não é usada pelo agente.

### 3. Self-query no agente (`src/modo_agente.py`)

- `buscar` ganha `fase` (enum com os valores acima) e `selecao` (string, nome em português), ambos opcionais, com descrições curtas dizendo para preencher só quando a pergunta pede.
- A `selecao` passa por `achar_selecao` antes de filtrar. Nome desconhecido = filtro ignorado (não zera a busca).
- O `ano` deixa de ser colado na consulta e passa a ser filtro explícito.
- Na primeira busca, os filtros do modelo valem também para a lista da pergunta original.
- Os filtros usados (e se o plano B entrou) ficam nos `passos`, para a avaliação e para a API.
- Uma opção liga/desliga os parâmetros novos (para medir com e sem).

### 4. Reranker no agente e na API

- Opção de linha de comando no modo agente/avaliação (já existe `--reranker`) e variável de ambiente na API, desligada por padrão.
- O reranker reordena depois do filtro. A ordem intercalada da primeira busca continua; o construtor decide se o reranker age em cada lista antes de intercalar ou no resultado final, e explica no código.
- Custo a registrar: tempo por pergunta e RAM a mais (importa para o Cloud Run).

### 5. Avaliação

- **Lote 5 (perguntas novas, ~12):** perguntas de texto onde a busca sem filtro confunde fase ou seleção (ex.: final x semifinal do mesmo ano, jogo de uma seleção numa Copa com muitos jogos parecidos, "decisão", "mata-mata"). Cada pergunta traz `fatos` (como as atuais) e `filtro_esperado` (`ano`, `fase`, `selecao`). Escritas por Claude e revisadas pelo usuário antes de medir; não são usadas para ajustar as regras antes da primeira medição (medida limpa).
- **Busca sem LLM (`src/avaliar_busca.py`)**, nas 38 de texto + lote 5: configurações atuais + "filtro pelo código" + reranker + as duas juntas. Métricas: acerto em k e posição média do trecho certo, e o tempo.
- **Agente com gpt-oss (`src/avaliar_respostas.py --agente`):** lote 5 + as 38 de texto, em quatro rodadas: sem nada novo / filtros / reranker / os dois. Além do acerto (revisão à mão), comparar o filtro que o modelo escolheu com o `filtro_esperado`: quantas vezes acertou, errou, deixou de filtrar, e quantas o plano B salvou.
- **Regressão:** com a melhor combinação, rodar as 80 perguntas + conversas + atalhos. Planejar as rodadas para caber na cota diária (≈120 perguntas/dia), distribuindo em mais de um dia se precisar.
- README: nova seção com as tabelas e as lições (o que ajudou, o que não, quanto custou).

## Caminhos considerados

- **A) Tudo pelo código:** enriquecer e filtrar por regras. Rápido, previsível, funciona no Gemma, mas só entende o que as regras preveem. Entra como linha de comparação.
- **B) Enriquecer por regras + o modelo decide o filtro + reranker (escolhido):** cobre as três técnicas do curso e entende pedidos indiretos. Risco: filtro errado, coberto pelo plano B e medido.
- **C) Enriquecer com LLM:** descartado pelo custo (970 trechos de artigo) e por ser difícil isolar o ganho.

## Decisões de Claude (o usuário pode corrigir)

- Fases como conjunto fechado e seleções citadas para todos os tipos de trecho.
- Plano B: refazer sem `fase`/`selecao` quando o filtro zera a busca.
- Reranker existente (mMiniLM), desligado por padrão; ligar em produção só se os números mostrarem ganho.
- Lote 5 com ~12 perguntas, escrito por Claude e revisado pelo usuário.
- Ordem de trabalho: enriquecimento → filtro no Recuperador + medição sem LLM → self-query no agente → reranker no agente → medições com gpt-oss → README. Commit e push a cada etapa.

## Para o construtor

- Regras exatas de normalização de fase e de reconhecimento de seleções nos artigos.
- Formato dos metadados no Chroma (lista ou booleanos), depois de testar.
- Onde o reranker entra na busca intercalada.
- Nomes de funções, opções e campos novos no JSON das perguntas.
