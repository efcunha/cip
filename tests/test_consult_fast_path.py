"""POST /consult fast path: retrieval + extractive synthesis, no LLM generation.

CONSULT_USE_LLM=true restores the LLM-written answer. /ask keeps using the LLM path.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cip.api import consult as consult_mod
from cip.api._shared import get_tenant
from cip.api.auth import TenantContext
from cip.rag.engine import RagEngine, RagResult
from cip.rag.query_cache import QueryResultCache


def _node(i: int, score: float = 0.9, **meta: Any) -> Any:
    return SimpleNamespace(
        text=f"content {i}",
        score=score,
        metadata={"title": f"Doc {i}", "url": f"https://x.test/{i}", "cloud": "aws", **meta},
    )


class _Index:
    def __init__(self, nodes: list[Any]) -> None:
        self._nodes = nodes
        self.queries: list[str] = []

    def as_retriever(self, **kw: Any) -> Any:
        outer = self

        class _R:
            async def aretrieve(self, q: str) -> list[Any]:
                outer.queries.append(q)
                return outer._nodes

        return _R()


class _ExplodingLLM:
    """Any generation attempt fails the test."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"LLM touched: {name}")


def _engine(nodes: list[Any], **over: Any) -> RagEngine:
    eng = object.__new__(RagEngine)
    eng._index = _Index(nodes)
    eng._llm = _ExplodingLLM()
    eng._cache_enabled = False
    eng._cache = None
    base = dict(
        llm_provider="local",
        llm_model="cip-llm",
        retrieval_top_k=8,
        retrieval_min_score=0.5,
        query_translation_enabled=True,
        query_translation_timeout_s=5.0,
    )
    base.update(over)
    eng._settings = SimpleNamespace(**base)
    return eng


# ── engine: forced extractive under LLM_PROVIDER=local ───────────────────


async def test_force_extractive_does_not_call_llm() -> None:
    eng = _engine([_node(1), _node(2)])
    res = await eng.query("how does s3 versioning work", force_extractive=True)
    assert res.has_grounding and res.refusal_reason is None
    assert [s.url for s in res.sources] == ["https://x.test/1", "https://x.test/2"]
    assert res.answer


async def test_force_extractive_refuses_below_min_score() -> None:
    eng = _engine([_node(1, 0.2)])
    res = await eng.query("how does s3 versioning work", force_extractive=True)
    assert not res.has_grounding
    assert res.refusal_reason == "no_grounding_above_min_score"
    assert res.sources == []


async def test_force_extractive_tenant_scoping() -> None:
    nodes = [_node(1), _node(2, workspace_id="tenant-a"), _node(3, workspace_id="tenant-b")]
    eng = _engine(nodes)
    res = await eng.query("q", tenant_id="tenant-a", force_extractive=True)
    assert [s.url for s in res.sources] == ["https://x.test/1", "https://x.test/2"]
    res = await eng.query("q", tenant_id="tenant-a", include_global=False, force_extractive=True)
    assert [s.url for s in res.sources] == ["https://x.test/2"]


async def test_force_extractive_translates_query_with_timeout_cap() -> None:
    eng = _engine([_node(1)])
    seen: dict[str, Any] = {}

    async def fake_translate(q: str, tenant: Any, g: bool, timeout_s: Any = None) -> str:
        seen["timeout_s"] = timeout_s
        return "english query"

    eng._maybe_translate = fake_translate  # type: ignore[method-assign]
    await eng.query("como funciona", force_extractive=True, translate_timeout_s=2.0)
    assert seen["timeout_s"] == 2.0
    assert eng._index.queries == ["english query"]


async def test_extractive_cache_isolated_from_llm_answer() -> None:
    eng = _engine([_node(1)])
    eng._cache_enabled = True
    eng._cache = QueryResultCache(default_ttl=60)
    llm_key = QueryResultCache.make_key("q", None, None, None, None, True)
    eng._cache.set(llm_key, {"answer": "LLM TEXT", "sources": [], "has_grounding": True})
    res = await eng.query("q", force_extractive=True)
    assert res.answer != "LLM TEXT" and not res.from_cache
    again = await eng.query("q", force_extractive=True)
    assert again.from_cache
    assert QueryResultCache.make_key("q") == QueryResultCache.make_key("q", variant="")
    assert QueryResultCache.make_key("q") != QueryResultCache.make_key("q", variant="extractive")


async def test_ask_path_keeps_llm_when_provider_local() -> None:
    """Without force_extractive and provider=local, query() goes through query_stream (LLM)."""
    eng = _engine([_node(1)])
    called: dict[str, bool] = {}

    async def fake_stream(*a: Any, **kw: Any) -> Any:
        called["stream"] = True
        yield "result", RagResult(answer="llm", sources=[], has_grounding=True)

    eng.query_stream = fake_stream  # type: ignore[method-assign]
    res = await eng.query("q")
    assert called.get("stream") and res.answer == "llm"


# ── endpoint: flag default and flag on ───────────────────────────────────


class _SpyEngine:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    async def query(self, question: str, **kw: Any) -> RagResult:
        self.kwargs = kw
        return RagResult(answer="a", sources=[], has_grounding=False, refusal_reason="r")


def _client(monkeypatch: pytest.MonkeyPatch, use_llm: bool) -> tuple[TestClient, _SpyEngine]:
    spy = _SpyEngine()
    monkeypatch.setattr("cip.rag.engine.get_engine", lambda: spy)
    monkeypatch.setattr(
        "cip.config.get_settings",
        lambda: SimpleNamespace(
            consult_use_llm=use_llm,
            consult_translation_timeout_s=2.0,
            consult_relevance_gate=True,
            consult_relevance_timeout_s=4.0,
        ),
    )
    app = FastAPI()
    app.include_router(consult_mod.router)
    app.dependency_overrides[get_tenant] = lambda: TenantContext(
        tenant_id="t1", api_key="h", rate_limit_rpm=60, authenticated_at=0.0
    )
    return TestClient(app), spy


def test_consult_default_uses_extractive_fast_path(monkeypatch: pytest.MonkeyPatch) -> None:
    client, spy = _client(monkeypatch, use_llm=False)
    r = client.post("/consult", json={"question": "q", "run_id": "r1", "prompt_hash": "abc"})
    assert r.status_code == 200
    body = r.json()
    assert spy.kwargs["force_extractive"] is True
    assert spy.kwargs["translate_timeout_s"] == 2.0
    assert spy.kwargs["tenant_id"] == "t1"
    assert body["run_id"] == "r1"
    assert set(body) == {
        "answer", "sources", "has_grounding", "refusal_reason", "run_id", "latency_ms",
    }
    assert body["has_grounding"] is False and body["refusal_reason"] == "r"


def test_consult_flag_on_uses_llm_path(monkeypatch: pytest.MonkeyPatch) -> None:
    client, spy = _client(monkeypatch, use_llm=True)
    assert client.post("/consult", json={"question": "q"}).status_code == 200
    assert spy.kwargs["force_extractive"] is False
    assert spy.kwargs["translate_timeout_s"] is None


def test_settings_defaults() -> None:
    from cip.config import Settings

    s = Settings(_env_file=None)
    assert s.consult_use_llm is False
    assert s.consult_translation_timeout_s == 2.0
