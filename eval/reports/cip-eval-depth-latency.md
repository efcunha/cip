# CIP: relatório final de profundidade e latência (cip-eval-depth-latency)

> Fonte: `.agents/tasks/cip-eval-depth-latency/{depth,latency,deploy}-findings.md` e os JSON brutos em `eval/reports/`. Modelo `google/gemma-3-27b-it` (DeepInfra), tradução de consulta ON, chunk=1200, max_tokens=1024, temperature=0.1. Branch `feat/cip-eval-depth-latency`. Sem segredos neste documento.

## 1. Taxa on-topic corrigida

O critério `must_mention` de `eval/ollama_questions.json` rejeitava flexões PT-BR válidas. In-07 aceitava só `provisioned`; as respostas diziam "provisionado/provisionada". Variantes PT-BR foram adicionadas em in-03, in-05, in-09, in-13 e in-16. O matching já ignorava acento e caixa.

**Método de recontagem (sem chamar a API):** reaplicar o critério novo sobre as respostas já gravadas nos JSON brutos, pergunta a pergunta, nas 3 runs.

| Raw | Antes | Depois |
|---|---|---|
| `reingest-context` (k=5, tradução ON) | 44/48 (92%) | **47/48 (97,9%)** |
| `query-translation-on` | 38/48 | 38/48 (igual) |
| `post-ingest-on` | 46/48 | 46/48 (igual) |
| `query-translation-off` | 31/48 | 32/48 (in-07 run 2) |

A única divergência no `reingest-context` é in-07 (3 runs).

**Ressalva sobre in-16 (palavra-chave x substância):** o critério casa "backend" mesmo numa frase de negação. Em in-16, as 3 runs de `depth-rule8` e as runs 1 e 2 de `reingest-context` passam só por frases como "O contexto não menciona o uso de um backend remoto". Essas 5 respostas são igualmente incompletas; a run 3 de `reingest-context` é a única que o critério reprova. Logo, 47/48 e 48/48 são números **por palavra-chave**. Sem as respostas de in-16 que só negam o backend, o resultado substantivo é **45/48 nos dois conjuntos** (47 menos 2; 48 menos 3). O critério não foi alterado para rejeitar negações.

## 2. Análise de profundidade (in-RAG, 48 respostas)

Antes = `deepinfra-gemma3-reingest-context-generation-raw.json`. Depois = `deepinfra-gemma3-depth-rule8-generation-raw.json` (mesmo retrieval e tradução; só a regra 8 mudou).

| Métrica | Antes | Depois |
|---|---|---|
| Caracteres, mediana / média | 409 / 445 | 651 / 747 |
| Frases, mediana | 3 | 5 |
| Respostas de 1 frase | 9/48 (in-02, in-07, in-13) | 3/48 (in-02) |
| in-07, caracteres / frases | 162 / 1 | 585 / 3 |
| On-topic por palavra-chave (critério corrigido) | 47/48 | 48/48 |
| On-topic substantivo (sem in-16 que só nega o backend) | 45/48 | 45/48 |

Resposta de 1 frase restante: in-02 lista 3 dos 6 pilares porque o contexto top-5 só traz esses.

### Evidência para in-07 (DynamoDB on-demand x provisionado)

- **Trimming (descartado):** os chunks 1 e 2, que tratam de modos de capacidade, têm 750 e 579 caracteres, abaixo do limite de 1200. Só o chunk 3 (1499 caracteres, irrelevante) é cortado.
- **Conteúdo (confirmado em parte):** os 5 chunks vêm de `Introduction.html` e `HowItWorks.CoreComponents.html`. O chunk 1 explica on-demand. O chunk 2 só nomeia "on-demand and provisioned" e cita RCU/WCU provisionadas no free tier. Nenhum chunk explica o modo provisionado. `sources.yaml` tem só 3 páginas DynamoDB (Introduction, HowItWorks.CoreComponents, best-practices).
- **Prompt (confirmado):** a regra 8 ("Seja curto e direto") fazia o modelo emitir 1 frase (162 caracteres) mesmo com o chunk 1 disponível. Com a regra reescrita, a mesma entrada gera 585 caracteres, nomeia os dois modos e explica o on-demand com citação [1]. O lado provisionado continua sem explicação porque o contexto não o contém.
- **Conclusão:** duas causas. A brevidade do prompt afetava todas as perguntas. A lacuna de base afeta in-07.
- **Proposta registrada, não ingerida:** adicionar a `sources.yaml` (serviço dynamodb) a página `.../developerguide/capacity-mode.html` e, opcionalmente, `provisioned-capacity-mode.html` e `on-demand-capacity-mode.html`. Exige reingestão com backup.

## 3. Latência: A/B k=4 x k=5

Medição na máquina local, com o prompt do HEAD (regra 8 nova). 16 perguntas in-RAG, 3 passadas por braço por batch, ordem intercalada e invertida no batch 2, warm-up descartado. n=48 por célula.

| batch | k | n | TTFT med (s) | TTFT p95 (s) | total med (s) | total p95 (s) | tokens in (média) | tokens out (média) | tok/s (med) | in-10 | on-topic |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 4 | 48 | 0,68 | 1,15 | 5,22 | 9,07 | 1204 | 150 | 35,8 | 3/3 | 48/48 |
| 1 | 5 | 48 | 0,71 | 1,03 | 5,24 | 11,41 | 1389 | 150 | 34,0 | 2/3 | 47/48 |
| 2 | 4 | 48 | 0,63 | 0,96 | 3,48 | 7,05 | 1204 | 149 | 50,2 | 3/3 | 48/48 |
| 2 | 5 | 48 | 0,65 | 1,19 | 4,04 | 8,93 | 1389 | 164 | 44,3 | 3/3 | 48/48 |
| total | 4 | 96 | 0,65 | 0,98 | 4,09 | 8,82 | 1204 | 149 | 44,2 | 6/6 | 96/96 |
| total | 5 | 96 | 0,68 | 1,13 | 4,76 | 9,45 | 1389 | 157 | 39,1 | 5/6 | 95/96 |

Percentil: `oc.pct` de `eval/ollama_compare.py`, índice `round(p/100*(n-1))` sobre a lista ordenada. Reproduzível com `python eval/latency_ab_aggregate.py` (script versionado nesta branch). O p95 total do k=5 agregado (n=96) vale 9,45 s por este método, 9,94 s por interpolação linear e 11,41 s por ranking de teto. Com n=96 o p95 é instável; use a mediana.

**Conclusão: TTFT não afetado; tempo total inconclusivo com este n.**
- k=5 envia +185 tokens de prompt (+15%). O TTFT sobe 0,03 s (0,65 para 0,68), dentro do ruído.
- Tempo total, mediana agregada: 4,09 s (k=4) contra 4,76 s (k=5), +0,67 s (+16%). Batch 2: 3,48 contra 4,04 s (+16%), p95 +26% (7,05 para 8,93 s). Batch 1: medianas iguais (5,22 contra 5,24 s). O efeito no total fica entre 0 e cerca de +0,7 s; não é resolvido com n=48 por célula, sem teste de significância nem comparação pareada.
- No batch 2, o k=5 também gerou saída mais longa (164 contra 149 tokens médios), o que soma ao custo do prompt.
- A variação entre batches (total mediano do braço k=4: 5,22 para 3,48 s, -33%; provedor em ~35 contra 44-50 tok/s) é maior que a diferença entre braços.
- As medições únicas anteriores (4,89 s / p95 10,03 s com prompt antigo; 6,48 s / p95 14,84 s com regra 8 nova) caíram em horário de provedor lento.
- O custo de tokens da regra 8 (respostas ~60% mais longas) não é distinguível de variação com este n.
- O `ttft_s` local não inclui a tradução de consulta (campo `translation_s` separado, cerca de 1 s); não é comparável ao TTFT ponta a ponta medido na VPS (seção 4).

### in-10, in-13, in-15 (10 runs por braço)

| Pergunta | k=4 | k=5 |
|---|---|---|
| in-10 (node pools AKS: system + user) | 9/10 | 10/10 |
| in-13 | 10/10 | 10/10 |
| in-15 | 10/10 | 10/10 |

Somando o A/B, in-10 fica em 15/16 nos dois braços. Com o prompt antigo eram 17/31 (k=4) contra 29/31 (k=5), então parte do ganho atribuído ao k=5 vinha da regra de brevidade. Amostra pequena; os guardrails não foram reavaliados com k=4 + regra 8 nova.

### Rede até o DeepInfra (GET /v1/openai/models, sem chave)

| Origem | TCP | TLS | primeiro byte |
|---|---|---|---|
| VPS (5 chamadas) | 0,05 s | 0,11 s | 0,20-0,31 s |
| Máquina local (5 chamadas) | 0,15 s | 0,29 s | 0,57-0,72 s |

## 4. Tempo em produção (VPS-01)

- **Antes do reparo:** a sonda em `/ask/stream` retornou `event: error` em 9/9 chamadas, sem nenhum chunk, então nenhum TTFT foi medido. Causa nos logs: `could not access file "$libdir/vector"`. `/health/ready` do `cip-api` retornava 503. O container `postgres` (`postgres:17-alpine`, recriado em 02/12) não tinha os binários do pgvector, embora `pg_extension` registrasse `vector 0.8.7`.
- **Depois do reparo e deploy (imagem `5db75df`):**

| Teste | Resultado |
|---|---|
| `/ask` S3 versionamento | 6,5 s, 5 fontes, cita [1] |
| `/ask` Cosmos DB consistência | 4,2 s, 5 níveis, cita [1] |
| `/ask/stream` DynamoDB on-demand x provisionado | TTFT 2,8 s, total 6,2 s, cita [1] e [2], cobre os dois modos |
| `/ask/stream` IAM Identity Center | TTFT 2073 ms, 439 chunks, 2309 caracteres, `fallback: null` |

Esses tempos são amostras isoladas (1 chamada cada), com o cip-api recém-reiniciado. **Não existe distribuição de tempo na VPS** (sem mediana nem p95). O TTFT de 2,07 a 2,8 s é ponta a ponta (tradução de consulta, retrieval e rede) e não é comparável ao `ttft_s` local de ~0,7 s, que exclui a tradução.

## 5. Mudanças aplicadas e validação

### Código e eval (commits `8dc231a`, `5db75df`)
- `eval/ollama_questions.json`: variantes PT-BR no `must_mention` (seção 1).
- `src/cip/rag/grounded.py`, `GROUNDED_SYSTEM_PROMPT`, regra 8: de "Seja curto e direto, em portugues do Brasil." para "Responda a pergunta inteira, em portugues do Brasil e sem rodeios. Em comparacoes ('diferenca entre X e Y'), cubra cada lado com o que o contexto diz sobre ele; em perguntas 'o que e' ou 'como funciona', de a definicao e os pontos principais do contexto." Regras 1-7 intactas. `src/cip/prompts/` não foi alterado.
- Dados brutos do A/B adicionados em `eval/reports/`.

### Guardrails (eval DeepInfra completo, 3 runs, tradução ON)

| Métrica | Antes | Depois |
|---|---|---|
| Falsa recusa in-RAG | 0% | 0% |
| Out-of-RAG recusado | 100% | 100% |
| Vazamentos off-topic (out) / ambíguas | 0/34, 0/24 | 0/34, 0/24 |
| Citação válida | 100% | 100% |
| Fallback extrativo | 0% | 0% |
| TTFT mediana (respostas) | 0,75 s | 0,71 s |
| Total mediana / p95 (respostas) | 4,89 / 10,03 s | 6,48 / 14,84 s |

O número de respostas não recusadas subiu de 54 para 64 porque 2 perguntas ambíguas deixaram de recusar (amb_ok 100%, 0 forbidden).

### Produção (VPS-01)
- **Postgres:** drop-in `postgres.container.d/20-pgvector-image.conf` com `docker.io/pgvector/pgvector:pg17`. Antes, backup físico (`pg_basebackup`, verificado com `pg_verifybackup`), `pg_dumpall -g`, dump do infisical e cópia das unidades, com `SHA256SUMS` conferido. Collation `actual = recorded = 2.36` nos três bancos. `vector` carrega, `data_cloud_docs` tem 2969 linhas com embeddings, operador `<=>` funciona. `amcheck` nos btree com collation: cip 16/16; cloudpilot 236 ok e 3 sinalizados (2 índices particionados pai que o amcheck não verifica, 1 com flag de deduplicação no metapage). Nenhum REINDEX executado.
- **cip-api:** de `:stable` (imagem antiga, `/ask` com HTTP 500) para `ghcr.io/efcunha/cip-api:5db75df`. A unidade anterior tem backup. `/health/ready` 200 (database "Postgres+pgvector OK", llm ok).
- **Env:** nenhum valor alterado (`LLM_CONTEXT_TOP_K=5`, `LLM_CONTEXT_CHUNK_CHARS=1200`).
- **Health:** `stackctl healthcheck` HEALTHY (ok=27, warn=0, fail=0, skip=2), `api.cloudpilot.app.br/health` 200. O frontend do CloudPilot já estava `unhealthy` no podman antes da intervenção e não foi tocado.
- **Smoke de guardrails em produção:** "capital da França" recusado (`has_grounding` false, `refusal_reason=model_declined`, 0 fontes); 5 eventos `query_translated`, 0 `query_translation_failed`; 0 eventos extractive, 0 `ask_failed`/`stream_failed`.

### Testes
- `ruff`: limpo nos arquivos tocados.
- `pytest -k "grounded or ollama or prompt or answer_quality or eval or rag"`: 103 passed, 1 skipped, 1 failed (`tests/test_specialists.py::...test_no_specialists_runs_just_rag`, sem Postgres vivo em `localhost:5432`, falha de baseline).
- Gate de prompt do `AGENTS.md`: ver a seção 5.1 abaixo (executado depois, contra um banco local fiel).

### 5.1 Gate de prompt (executado em 2026-12-08, `main` b5cea36 contra a branch f28fb2e)
Ambiente: Postgres local efêmero `pgvector/pgvector:pg17`, carregado com um `pg_dump` somente leitura do banco `cip` de produção (2969 linhas em `data_cloud_docs`, vetores de 1024 dimensões). Mesmo banco, mesmos casos, para `main` e para a branch.

| Gate | `main` (b5cea36) | Branch (regra 8) | Leitura |
|---|---|---|---|
| `make eval-strict` (`--offline --strict`) | FALHOU: 3/106, accuracy 3,30, format 1,00 | FALHOU: 3/106, accuracy 3,30, format 1,00 | Resultado idêntico caso a caso (0 diferenças em 106 casos). |
| `make homolog-real` (MiniMax-M3, 3 execuções por maioria) | 8/10, 2 timeouts de 120 s, latência média 62 s | 8/10, 2 timeouts de 120 s, latência média 63 s | Os mesmos 2 casos falham nos dois: `homolog-aws-002` e `homolog-arch-002`. |

Por que o `eval-strict` não discrimina esta mudança: no modo `--offline` 96 dos 106 casos saem com `error: "skipped"`, resposta vazia e nota 0 (os casos de conhecimento exigem LLM). O gate falha de forma estrutural e já falhava na `main`. Só os 10 casos `iac_review` executam, e eles não passam por `grounded.py`.

Conclusão: a regra 8 não alterou nenhum número dos dois gates. As falhas são anteriores à mudança (eval offline que pula 96 casos; timeouts de 120 s do MiniMax-M3 em 2 casos). Isso mostra que o prompt não piorou nestes gates, e não que melhorou. A evidência de melhoria vem do eval DeepInfra das seções acima. Desvio: o `homolog-real` rodou com o provider padrão do Makefile (MiniMax), não com a DeepInfra que está em produção.

## 6. Status do AFFiNE
MCP `affine` com escrita habilitada (perfil `full`). Documentos atualizados por append, com `expectedRevision`, sem `replace_doc_with_markdown`, sem apagar nada e sem segredos. Nenhum arquivo em `docs/` foi tocado.
| Documento | `docId` | O que foi acrescentado |
|---|---|---|
| CIP — Prompt de Sistema | `juhgQ9axiy` | seção da regra 8 do prompt grounded, literal, em bloco `text`, com a regra antiga e a medição |
| CIP — Guia de Uso e Roteamento dos Prompts | `bbZmZNVuy5` | nota de que o grounded não pede mais brevidade |
| CIP — Homologação e Quality Gate | `NFyD4OKZZw` | critério `must_mention` PT-BR, números de on-topic, profundidade, A/B, gate de prompt (executado depois, seção 5.1) |
| CIP — Deploy e Release | `MjGju2GCd5` | imagem pgvector e `cip-api:5db75df` (env inalterado) |
| CIP — Production Runbook | `Q8QeUbbn4g` | incidente pgvector, correção e rollback |
| CIP — Histórico de Rounds | `iZj4DFfnlQ` | novo item em "Depois dos rounds" |
| CIP — Handoff: Estado Atual e Pendências | `9o1livS9Jn` | seção com os pontos em aberto |
Não aplicável: ADRs (sem decisão arquitetural nova) e Roadmap. O PR ainda não está mesclado; os textos dizem "PR aberto, não mesclado".
## 7. Pontos em aberto (decisão do usuário)

1. **Merge do PR #7** desta branch (`feat/cip-eval-depth-latency`). O gate de prompt foi executado (seção 5.1) e não regrediu em relação à `main`. As falhas dos dois gates são anteriores a esta mudança.
2. **Rotação da chave DeepInfra.** A chave foi compartilhada em texto na conversa.
3. **Respostas rasas.** Se a correção da regra 8 for parcial, decidir se vale mais trabalho de prompt. Resíduo medido: 3/48 respostas de 1 frase (in-02) e in-07 sem explicação do modo provisionado por falta de conteúdo na base.
4. **Reingestão de `capacity-mode.html`** (e das duas páginas opcionais) para cobrir o modo provisionado, com backup.
5. **Imagem do cip-api:** manter `:stable` (convenção do drop de 03/12) ou a tag SHA, e repor o volume `cip-model.volume` (hoje o cip-api leva ~3 min para ficar ready a cada restart).
6. **Postgres:** fixar a imagem pgvector no `postgres.container` base (hoje está no drop-in 20). Agendar `REINDEX INDEX CONCURRENTLY public.uq_automation_recipe_versions_recipe_checksum` no CloudPilot. Decidir sobre `bt_index_parent_check` ou reindex dos índices de texto do cloudpilot e do infisical escritos sob collation musl entre 02/12 e 08/12.
7. **Remedição de latência em produção** com o pgvector restaurado, caso se queira comparar com o eval local.
8. **`LLM_CONTEXT_TOP_K` e `LLM_CONTEXT_CHUNK_CHARS`:** nenhum dado justificou mudança; as opções avaliadas (k=4 com chunks maiores, chunks menores, `max_tokens` menor) não foram aplicadas.