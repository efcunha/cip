# Latência de produção do /ask/stream com pgvector restaurado (2026-12-08)
> Fonte: 12 chamadas PT-BR feitas dentro do container `cip-api` (VPS-01, imagem `ghcr.io/efcunha/cip-api:5db75df`, Postgres `pgvector/pgvector:pg17`) contra `127.0.0.1:8000/ask/stream`. Modelo `google/gemma-3-27b-it` (DeepInfra), `LLM_CONTEXT_TOP_K=5`, tradução ON. Cache do modelo em volume, `HF_HUB_OFFLINE=1`. 1 warm-up descartado, 1 run por pergunta, em sequência, às 17:03 UTC.
| # | Pergunta (resumo) | TTFT (s) | Total (s) | Chunks | Caracteres | Fontes |
|---|---|---|---|---|---|---|
| 1 | versionamento S3 | 1,23 | 3,24 | 98 | 523 | 5 |
| 2 | DynamoDB provisionada x sob demanda | 2,56 | 5,88 | 132 | 728 | 5 |
| 3 | node pools AKS | 1,20 | 9,34 | 363 | 1930 | 5 |
| 4 | IAM Identity Center | 1,43 | 3,48 | 112 | 613 | 5 |
| 5 | níveis de consistência Cosmos DB | 1,30 | 5,57 | 161 | 981 | 5 |
| 6 | VPC pública/privada | 1,54 | 4,07 | 139 | 876 | 5 |
| 7 | Cloud Run (GCP) | 2,40 | 2,40 | 1 | 173 | 0 (recusa) |
| 8 | Security Groups x NACLs | 1,14 | 4,20 | 61 | 488 | 5 |
| 9 | HPA no Kubernetes | 1,11 | 5,90 | 134 | 797 | 5 |
| 10 | Managed Identities Azure | 1,71 | 2,93 | 50 | 357 | 5 |
| 11 | classes de armazenamento S3 | 1,47 | 12,64 | 407 | 2293 | 5 |
| 12 | custo do BigQuery (GCP) | 2,68 | 2,68 | 1 | 173 | 0 (recusa) |
| | **Mediana** | **1,45** | **4,13** | | | |
| | **p95** (12 amostras, ordem 11 de 12) | **2,56** | **9,34** | | | |
| | **Máximo** | 2,68 | 12,64 | | | |
12/12 sem erro. 1 `query_translation_failed` (TimeoutError) na janela, com fallback.
## Comparação com os números anteriores
| Fonte | Onde | k | TTFT med / p95 (s) | Total med / p95 (s) |
|---|---|---|---|---|
| Esta medição | VPS-01, produção, ponta a ponta | 5 | 1,45 / 2,56 | 4,13 / 9,34 |
| `cip-eval-depth-latency` A/B (n=96) | máquina local, só geração | 5 | 0,68 / 1,13 | 4,76 / 9,45 |
| A/B (n=96) | idem | 4 | 0,65 / 0,98 | 4,09 / 8,82 |
| Medição única anterior (prompt antigo) | local | 5 | n/d | 4,89 / 10,03 |
| Medição única anterior (regra 8 nova) | local | 5 | n/d | 6,48 / 14,84 |
| Smoke do deploy de 08/12 (DynamoDB) | VPS-01 | 5 | 2,8 | 6,2 |
Leitura:
- O total mediano de produção (4,13 s) fica no mesmo nível do eval local (4,09 a 4,76 s) e abaixo das medições únicas ruins. O p95 (9,34 s) também.
- O TTFT de produção é ~0,8 s maior que o do eval local (1,45 contra 0,68 s). O eval local mede a geração a partir de um contexto já recuperado; em produção o TTFT inclui a tradução da pergunta (chamada ao LLM), o embedding da pergunta (bge-large em CPU) e a busca pgvector antes do primeiro token. Não são grandezas equivalentes.
- Com 12 amostras, o p95 é essencialmente o 11º valor ordenado; a cauda (12,64 s) é uma resposta longa de 2293 caracteres, e não latência de infra.
- O 2,8 s de TTFT do smoke de 08/12 e o 1,45 s de agora vêm de picos distintos do provedor (DeepInfra), como já visto no eval.

