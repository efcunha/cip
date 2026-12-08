# CIP — Relatório final: gate de relevância do /consult

> Fonte: PR #9 (`fix/cip-consult-fast-path`), commits `b3d45fd`, `cfa5f4d`, `d267f10`; `eval/results/consult_gate_*.json`; `.agents/tasks/cip-consult-gate-fallback/`.

**Veredito: PASS, com deploy validado em produção (VPS-01, imagem `ghcr.io/efcunha/cip-api:d267f10`).**

## O que mudou

- O gate de relevância do `/consult` recebeu janela própria. A tradução da query mantém `consult_translation_timeout_s` e nunca é encurtada pelo gate (`cfa5f4d`).
- Quando o gate não dá veredito (timeout ou erro), o fallback decide pelo score do retriever (`b3d45fd`): aceita se score >= 0,70, senão recusa com `relevance_unverified`.

## Medições (36 perguntas: 12 out-of-RAG, 16 in-RAG, 8 ambíguas)

| Modo (gate ON) | out-of-RAG recusadas | in-RAG falsas recusas | Mediana | p95 |
|---|---|---|---|---|
| Normal (3 execuções, `b3d45fd`) | 36/36 | 0/48 | 1,445 s | 3,040 s |
| Só gate forçado a falhar (`CONSULT_RELEVANCE_TIMEOUT_S=0.001`, `cfa5f4d`) | 12/12 | 0/16 | 0,780 s | 2,132 s |
| Tradução + gate forçados (antes da correção) | 12/12 | 2/16 (in-04, in-08) | 0,222 s | 0,464 s |

- Só gate forçado: veredito `SKIPPED` nas 36 perguntas, scores in-RAG entre 0,74 e 0,86, ambíguas 6/8 recusadas. Gate OFF na mesma execução: mediana 0,706 s.
- A terceira linha mostra o defeito corrigido: o orçamento compartilhado pulava também a tradução.

## Validação em produção

- Imagem anterior `5db75df`; atual `d267f10`. Um restart (20:28:43Z), `/health/ready` 200 após ~100 s. `stackctl healthcheck`: HEALTHY (ok=27, warn=0, fail=0, skip=2).
- `/consult` (tenant `cloudpilot`): in-03 1,56 s, in-04 2,97 s, in-08 1,75 s (respondidas, 8 fontes); pergunta fora do escopo (Copa do Mundo) 1,22 s, recusada (`model_declined`, 0 fontes); in-06 (EN) 0,71 s.
- Formato JSON do `/consult`, `/ask` e `/ask/stream` idêntico ao anterior ao deploy.
- **Ponto aberto:** "Savings Plans vs Reserved Instances" (know-001) e "limites do AWS Lambda" foram recusadas com `model_declined`. Não há baseline na `5db75df` para essas duas; vale investigar separadamente.

## Rollback

Restaurar `cip-api.container.bak-pre-20261208T202843Z`, `daemon-reload` como `deploy`, `sudo -n stackctl restart cip-api`. A imagem `5db75df` continua na VPS.

## Configuração e padrões

| Variável | Padrão | Efeito |
|---|---|---|
| `CONSULT_USE_LLM` | `false` | síntese extrativa determinística |
| `CONSULT_TRANSLATION_TIMEOUT_S` | `2.0` | janela da tradução, independente do gate |
| `CONSULT_RELEVANCE_GATE` | `true` | liga o gate |
| `CONSULT_RELEVANCE_TIMEOUT_S` | `4.0` | janela do gate, contada após o retrieval (piso 0,2 s) |
| `CONSULT_GATE_FALLBACK_MIN_SCORE` | `0.70` | score mínimo para aceitar sem veredito do gate |

Pior caso: ~2 s de tradução + retrieval + 4 s de gate, abaixo de 8 s.

## Trade-off conhecido

Se a query não puder ser traduzida e o gate também não der veredito, o fallback recusa abaixo de 0,70. Prefere recusar a vazar conteúdo fora do escopo. Coberto por teste (`relevance_unverified`).

## Testes

`tests/test_consult_relevance_gate.py`: 34 testes de consult passam. Suíte completa: 20 falhas preexistentes e não relacionadas (baseline: 21), 729 passaram. `ruff`: sem erro novo.

## Pendente

Aplicação das 7 atualizações no AFFiNE (sessão MCP sem autenticação): texto pronto em `.agents/tasks/cip-consult-gate-fallback/affine-pending.md`.
