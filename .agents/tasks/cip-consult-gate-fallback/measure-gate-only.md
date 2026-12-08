# Re-medição do fallback do gate: só o gate forçado a falhar
**Veredito: PASS.** Modo normal (já medido) passa; fallback com só o gate indisponível tem 12/12 out-of-RAG recusadas e 0/16 falsas recusas in-RAG (limite: <= 1/16).

Método: mesmo script `eval/consult_gate_measure.py` (36 perguntas x 1 execução, gate OFF e ON), commit `cfa5f4d` (o gate tem janela própria e não encurta mais a tradução). Cópia somente-leitura do banco `cip` da produção (pg_dump só do `cip` na VPS-01, 2986 linhas em `data_cloud_docs`, restaurado em `pgvector/pgvector:pg17` efêmero), LLM `google/gemma-3-27b-it` na DeepInfra, embeddings `bge-large-en-v1.5`, cache de resultado desligado, cache de tradução limpo a cada chamada. Chave lida da variável de usuário só no processo. `CONSULT_RELEVANCE_TIMEOUT_S=0.001` só nesse processo; tradução com o padrão de 2,0 s. Dados: `eval/results/consult_gate_fallback_gate_only.json`.

## Resultado por modo (gate ON)
| Modo | out-of-RAG recusadas | in-RAG falsas recusas | ambíguas recusadas | Mediana | p95 |
|---|---|---|---|---|---|
| Normal (3 execuções, `b3d45fd`, já medido) | 36/36 | 0/48 | 15/24 | 1,445 s | 3,040 s |
| **Só gate indisponível** (1 execução, `cfa5f4d`) | **12/12** | **0/16** | 6/8 | **0,780 s** | **2,132 s** |
| Tradução + gate indisponíveis (1 execução, `b3d45fd`, medição anterior) | 12/12 | 2/16 (in-04, in-08, `relevance_unverified`) | 8/8 | 0,222 s | 0,464 s |

No modo só-gate o veredito ficou `SKIPPED` nas 36 perguntas, então todas as decisões vieram do fallback por score. Os top scores in-RAG ficaram entre 0,74 e 0,86. A mediana de 0,78 s, contra 0,222 s antes, mostra que a tradução rodou. Gate OFF na mesma execução: mediana 0,706 s, 0/12 out-of-RAG recusadas.

A linha "tradução + gate" vem de `consult_gate_fallback_forced.json`. Ela mostra o trade-off já documentado no `cfa5f4d`: sem tradução e sem veredito, um score abaixo de 0,70 é recusado.

## Critérios
- Modo normal: out-of-RAG 100% recusadas, in-RAG 0 falsas recusas, mediana < 3 s, p95 < 8 s. OK.
- Só gate forçado: out-of-RAG 100% recusadas (12/12), in-RAG falsas recusas 0/16 <= 1/16. OK.

Limpeza: contêiner `cip-gate-pg`, volume `cip_gate_pgdata`, dump local e dumps na VPS-01 (`/tmp/cip_gate.dump` e `/tmp/cip.dump` no contêiner postgres) removidos. `.audit/audit.jsonl` não commitado.
