# Quadlet de produção (VPS-01), cópias de referência

Cópias das unidades Podman Quadlet do usuário `deploy` em `~/.config/containers/systemd/`. Sem segredos (só caminhos de `EnvironmentFile`). A VPS é a fonte da verdade; estas cópias documentam o estado de 2026-12-08.

## Convenção de imagem do cip-api

- `cip-api.container` aponta sempre para a **tag SHA imutável** (`ghcr.io/efcunha/cip-api:<sha>`). Rollback = trocar a tag SHA, `daemon-reload`, `stackctl restart cip-api`.
- `:stable` é **alias** da imagem em produção, só para consulta e pull manual. Nunca use `:stable` no Quadlet. Depois de cada deploy: `podman tag ...:<sha> ...:stable && podman push ...:stable` e confira que os digests são iguais.
- Em 2026-12-03 `:stable` apontava para uma imagem de 2026-11-02 sem `cip.rag.query_translation` e quebrou o `/ask`. Em 2026-12-08 virou alias de `:5db75df` (`sha256:51ef997a...`).

## Postgres

- Imagem fixada no `postgres.container` base: `docker.io/pgvector/pgvector:pg17` (Debian, glibc 2.36). Não existe mais drop-in `20-*`.
- `postgres.container.d/10-private.conf` publica `10.0.0.1:5432` para o split com a VPS-02. Manter.

## Cache do modelo de embedding

- `cip-api.container` monta `cip-model.volume` em `/home/cip/.cache` (`:U`), com `HF_HUB_OFFLINE=1` e `TRANSFORMERS_OFFLINE=1`. O modelo `BAAI/bge-large-en-v1.5` (1,3 GB) fica em `llama_index/models--BAAI--bge-large-en-v1.5`.
- Para trocar `EMBED_MODEL`, remova o offline por um start para baixar o novo modelo.
