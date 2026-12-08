"""Configuração central via variáveis de ambiente (pydantic-settings)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CloudName = Literal["aws", "gcp", "azure", "multi", "architecture", "case-studies"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # App
    cip_env: str = "dev"
    cip_readonly: bool = Field(default=True, description="Trava global: bloqueia ações mutantes.")
    log_level: str = "INFO"

    # Banco
    database_url: str = "postgresql://cip:cip@localhost:5432/cip"
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "cip"
    db_user: str = "cip"
    db_password: str = "cip"

    # LLM
    llm_provider: Literal["bedrock", "openai", "local", "stub", "minimax", "deepseek", "extractive"] = "bedrock"
    llm_model: str = "anthropic.claude-sonnet-4-5-20250929-v1:0"
    # Contexto depende do provider. Bedrock Sonnet 4.5 = 200k. MiniMax M3 = 1M (verified).
    llm_context_size: int = 200_000
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048          # teto de saída (default do SDK é 512 = trunca)
    llm_timeout_s: float = 60.0         # timeout da chamada ao provedor
    llm_max_retries: int = 2            # baixo: evita retry storm sob carga
    # Caminho local (Ollama): timeout do 1o token e quanto contexto vai ao modelo pequeno.
    llm_first_token_timeout_s: float = 30.0
    llm_context_top_k: int = 5          # chunks enviados ao LLM local (<= retrieval_top_k)
    llm_context_chunk_chars: int = 1200  # trunca cada chunk no prompt
    # Query translation (PT-BR -> EN) antes do retrieval; so com LLM real.
    query_translation_enabled: bool = True
    query_translation_timeout_s: float = 5.0
    query_translation_cache_ttl_s: float = 86400.0
    # /consult (consumed by CloudPilot, 10 s client timeout): default is retrieval +
    # deterministic extractive synthesis. CONSULT_USE_LLM=true restores the LLM answer.
    consult_use_llm: bool = False
    # Cap on the PT-BR -> EN query translation inside /consult (extractive mode only).
    consult_translation_timeout_s: float = 2.0
    # LLM yes/no relevance gate after retrieval (extractive mode only). The timeout is the
    # gate's OWN window, counted after retrieval; it never shortens the translation
    # (consult_translation_timeout_s). Worst case ~2 s translation + retrieval + 4 s gate < 8 s.
    # On error/timeout the gate is skipped (score-aware fallback below).
    consult_relevance_gate: bool = True
    consult_relevance_timeout_s: float = 4.0
    # When the gate verdict is unavailable (timeout/error/unparseable), refuse unless the top-1
    # retrieval score is >= this value. Calibrated on the measured distribution: in-RAG top-1
    # >= 0.70 with translation, out-of-RAG max 0.697.
    consult_gate_fallback_min_score: float = 0.70
    # OpenAI-compatible providers (openai, local, minimax, deepseek) — credenciais + base URL.
    # Para MiniMax M3 o DSH canônico é MINIMAX_API_KEY — também aceito.
    llm_api_key: str = ""               # override de LLM_API_KEY
    # Alias explícito para MINIMAX_API_KEY (variavel canonica do DSH). Round 22+.
    minimax_api_key: str = Field(default="", validation_alias="MINIMAX_API_KEY")
    # Alias explícito para DEEPSEEK_API_KEY (fallback DeepSeek-V4-Flash). Round 22+.
    deepseek_api_key: str = Field(default="", validation_alias="DEEPSEEK_API_KEY")
    # Base URL próprio do DeepSeek (isolado do LLM_BASE_URL global, que no .env
    # pode estar apontando para o MiniMax). Round 22+.
    deepseek_base_url: str = Field(default="", validation_alias="DEEPSEEK_BASE_URL")
    llm_base_url: str = ""              # override de LLM_BASE_URL
                                         #   MiniMax: https://api.minimax.io/v1 (padrão)
                                         #   DeepSeek: https://api.deepseek.com/v1 (padrão)

    # Concorrência / robustez (backpressure em vez de derreter sob carga)
    max_concurrent_requests: int = 200  # acima disso -> HTTP 429
    request_timeout_s: float = 90.0     # timeout total por request -> HTTP 504
    # Pool de conexões do banco (pgvector). Dimensione ~ concorrência por worker.
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    db_pool_recycle_s: int = 1800

    # Embeddings (perfil integrado por padrão: bge-large-en-v1.5, 1024 dims,
    # casado com o docker-compose.yml e com a calibração Round 25).
    #   provider local   -> HuggingFace local (custo zero, sem dependência externa)
    #   provider bedrock -> Amazon Titan Embeddings (sem ML local; embed_dim=1024)
    #   provider openai  -> text-embedding-3-small (sem ML local; embed_dim=1536)
    # ATENÇÃO: embed_dim deve casar com o modelo escolhido; trocar exige re-ingestão.
    embed_provider: Literal["local", "bedrock", "openai"] = "local"
    embed_model: str = "BAAI/bge-large-en-v1.5"
    embed_dim: int = 1024
    embed_device: str = "cpu"
    # Prefixos de instrução (E5/BGE recomendam). Vazio = sem prefixo.
    embed_query_instruction: str = "query: "
    embed_text_instruction: str = "passage: "

    @model_validator(mode="after")
    def _validate_embed_dim_matches_provider(self) -> Settings:
        # Whitelist explícita por provider. Trocar o modelo exige re-ingestão
        # completa; bloquear mismatch na boot evita servir dados inconsistentes.
        expected_dims: dict[str, set[int]] = {
            "local": {384, 768, 1024},
            "bedrock": {1024, 1536},
            "openai": {1536, 3072},
        }
        allowed = expected_dims.get(self.embed_provider, set())
        if self.embed_dim not in allowed:
            raise ValueError(
                f"embed_dim={self.embed_dim} inconsistente com embed_provider="
                f"{self.embed_provider!r}. Dimensões aceitas: {sorted(allowed) or 'nenhuma'}. "
                f"Trocar a dimensão exige re-ingestão completa da base."
            )
        return self

    # Retrieval
    # ATENÇÃO: min_score depende do MODELO de embeddings.
    #   - bge-large-en-v1.5 (default integrado, 1024 dims): calibração real
    #     (Round 25, cosine) mostrou grounded ~0.57-0.81 e off-topic ~0.49;
    #     use RETRIEVAL_MIN_SCORE=0.50 (o antigo 0.35 admitia off-topic).
    #   - e5-small (384 dims): scores comprimidos (~0.75-0.85) → 0.80.
    # Revalide com eval/run_eval.py ao trocar o modelo.
    retrieval_top_k: int = 8
    retrieval_min_score: float = 0.50

    # AWS
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None

    # Azure
    azure_subscription_id: str | None = None
    azure_tenant_id: str | None = None
    azure_client_id: str | None = None
    azure_client_secret: str | None = None

    # GCP
    gcp_project_id: str | None = None
    google_application_credentials: str | None = None

    # Observabilidade
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    # ─── JWT (Round 22+ Phase 2) ─────────────────────────────────
    # Dev: HS256 com secret compartilhado. Prod: RS256 com JWKS endpoint.
    jwt_secret: str = ""                          # default dev: vazio = usa "dev-secret"
    jwt_algorithm: str = "HS256"                   # HS256 | RS256
    jwt_issuer: str | None = None                  # validar `iss` em prod
    jwt_audience: str | None = None                # validar `aud` em prod


@lru_cache
def get_settings() -> Settings:
    return Settings()
