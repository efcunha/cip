# CIP closeout: in-07 de base do in-07 (DynamoDB provisionado x sob demanda), 2026-12-08
> Fonte: execução na VPS-01 e eval local. Sem segredos neste arquivo. Método: o mesmo de `cip-answer-quality/reingest.md` e `cip-banner-reingest-context/reingest-part-a.md` (one-shot `podman run --rm`, imagem `ghcr.io/efcunha/cip-api:5db75df`, `cip.env`, rede `cloudpilot`, volume `cip-model`). Script: `reingest_capacity.py` (nesta pasta), variante add-only de `reingest_pages.py`.

## Resultado
**Concluída.** 3 páginas novas ingeridas (17 chunks). O in-07 passou a explicar os dois modos nas 3 execuções. Guardrails intactos.

## Backup (antes de qualquer escrita)
`/home/deploy/backups/cip/20261208T163631Z/` (deploy:deploy)
| Arquivo | Bytes | sha256 |
|---|---|---|
| `data_cloud_docs.dump` (pg_dump -Fc, só a tabela) | 17.399.822 | `85310739e44c3d2bec15b006fa7f26535367f317486b8e17cac3d212e24b0f4f` |
| `all_rows.md5` (md5 por linha, 2969) | 111.990 | `f2feaf5b2386e01860ce4241e52511ee02f5c37ca9e5bca4e14a16cf99c0f267` |
| `pages_rows.copy.tsv` (0 linhas: URLs ainda não existiam) | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
`rowcount_total.txt` = 2969. `SHA256SUMS` no mesmo diretório (verificado).

## Páginas (dry run e depois apply, uma transação por página)
Metadados copiados da página irmã `Introduction.html` (cloud aws, service dynamodb, category database, source aws-docs, doc_type reference, maturity intermediate).
| URL (`.../amazondynamodb/latest/developerguide/`) | Caracteres | Chunks inseridos | Já existia | Dup. em outra URL | Banner | Dims |
|---|---|---|---|---|---|---|
| `capacity-mode.html` | 2469 | 3 | não (0 apagadas) | 0 | 0 | 1024 |
| `provisioned-capacity-mode.html` | 7957 | 8 | não | 0 | 0 | 1024 |
| `on-demand-capacity-mode.html` | 5748 | 6 | não | 0 | 0 | 1024 |
Nenhuma página falhou no fetch. Nenhuma linha apagada (`deleted=0` nas três).

## Verificações
| Item | Antes | Depois |
|---|---|---|
| Linhas totais de `data_cloud_docs` | 2969 | 2986 (+17) |
| Linhas de `amazondynamodb` | 27 (3 URLs) | 44 (6 URLs) |
| md5 das outras 2969 linhas | snapshot | idêntico (`cmp` OK, dry run e apply) |
| Dims de todas as linhas | 1024 | 1024 |
| Banner (`scripts/detect_banners.py` sobre os 2986 chunks) | n/d | `urls_com_banner=0` |
Modelo de embedding inalterado (BAAI/bge-large-en-v1.5, 1024), `retrieval_min_score` inalterado, `LLM_API_KEY` do `cip.env` não tocado, `cip-api` não reiniciado (o cache de consulta dele é em processo; expira sozinho). Saída bruta do apply: `kb_apply.out`.
Mudança de repo (não commitada): as 3 URLs foram adicionadas ao serviço dynamodb de `src/cip/ingestion/sources.yaml`, para o `cip-ingest` mensal não perder as páginas. `pytest -k "source or ingest"`: 50 passed.

## Eval (DeepInfra gemma-3-27b-it, tradução ON, 3 execuções)
Retrieval via ssh + psql somente leitura na VPS-01 (mecanismo do `eval/ollama_compare.py`), sem banco efêmero. Saídas em `eval/` nesta pasta. `eval/reports/ollama-retrieval-raw.json` foi restaurado ao valor rastreado.
| Métrica | Resultado |
|---|---|
| Falsa recusa in-RAG | 0% |
| Out-of-RAG recusado | 100% (33/34 pelo modelo, 1/34 pelo gate de score) |
| Vazamentos off-topic (`out_forbidden`) | 0 |
| Citação válida | 100% |
| Chamadas LLM / erros | 105 / 0 |
| On-topic por palavra-chave | 47/48 (97,9%); a exceção é in-10 execução 1 (não citou system/user pool), variação já conhecida |
| TTFT mediana / total mediana (respostas) | 0,65 s / 4,28 s (p95 8,88 s) |
Trecho do in-07 (execução 2, explica os dois modos, com citação):
> Em modo sob demanda, você não precisa especificar a quantidade de leituras e gravações por segundo que sua aplicação requer [2]. Você é cobrado com base no preço por solicitação para leituras e gravações, pagando apenas pelo que usa [2]. No modo provisionado, você deve especificar o número de leituras e gravações por segundo que sua aplicação requer [2] e é cobrado com base na capacidade de leitura e gravação provisionada por hora, independentemente do quanto dessa capacidade provisionada você realmente consumiu [2].
As execuções 1 e 3 também têm um parágrafo para cada modo. Antes (relatório `cip-eval-depth-latency.md`) o lado provisionado não era explicado.

## Limpeza
Container one-shot removido (`--rm`). Arquivos temporários em `/tmp` da VPS removidos. Nenhum banco ou volume efêmero foi criado. A chave DeepInfra só foi lida da variável de usuário, dentro do processo.

## Rollback (não foi necessário)
Remover só as 3 URLs: `DELETE FROM data_cloud_docs WHERE metadata_->>'url' LIKE '%amazondynamodb%capacity-mode.html'` (17 linhas), ou restaurar a tabela a partir de `data_cloud_docs.dump` no diretório de backup.


Verificação posterior: `sha256sum -c SHA256SUMS` OK nos 3 arquivos.
