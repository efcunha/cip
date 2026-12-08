"""POST /consult LLM relevance gate (retrieval + extractive answer + SIM/NAO check)."""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cip.api import consult as consult_mod
from cip.api._shared import get_tenant
from cip.api.auth import TenantContext
from cip.rag.engine import NO_GROUNDING_ANSWER, RagEngine, RagResult
from cip.rag.query_cache import QueryResultCache
from cip.rag.query_translation import reset_translation_cache
from cip.rag.relevance_gate import RELEVANCE_SYSTEM_PROMPT, parse_verdict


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


class _FakeLLM:
    """Answers the translation prompt and the gate prompt; records every call."""

    def __init__(self, verdict: str = "SIM", delay: float = 0.0, error: bool = False) -> None:
        self.verdict = verdict
        self.delay = delay
        self.error = error
        self.gate_users: list[str] = []
        self.translate_calls = 0

    async def achat(self, messages: Any, **kw: Any) -> Any:
        system = messages[0].content
        if "translation engine" in system:
            self.translate_calls += 1
            return SimpleNamespace(message=SimpleNamespace(content="how does s3 work"))
        assert system == RELEVANCE_SYSTEM_PROMPT
        assert kw["max_tokens"] == 4 and kw["temperature"] == 0.0
        self.gate_users.append(messages[1].content)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise RuntimeError("provider down")
        return SimpleNamespace(message=SimpleNamespace(content=self.verdict))

    @property
    def gate_calls(self) -> int:
        return len(self.gate_users)


@pytest.fixture(autouse=True)
def _fresh_translation_cache() -> None:
    reset_translation_cache()


def _engine(nodes: list[Any], llm: Any, cache: bool = False, **over: Any) -> RagEngine:
    eng = object.__new__(RagEngine)
    eng._index = _Index(nodes)
    eng._llm = llm
    eng._cache_enabled = cache
    eng._cache = QueryResultCache(default_ttl=60) if cache else None
    base = dict(
        llm_provider="local",
        llm_model="cip-llm",
        retrieval_top_k=8,
        retrieval_min_score=0.5,
        query_translation_enabled=True,
        query_translation_timeout_s=5.0,
        query_translation_cache_ttl_s=60.0,
        llm_context_top_k=3,
        llm_context_chunk_chars=100,
        consult_relevance_timeout_s=4.0,
    )
    base.update(over)
    eng._settings = SimpleNamespace(**base)
    return eng


async def _consult(eng: RagEngine, q: str = "how does s3 work", **kw: Any) -> RagResult:
    return await eng.query(q, force_extractive=True, relevance_gate=True, **kw)


def test_parse_verdict() -> None:
    assert parse_verdict("SIM") is True
    assert parse_verdict(" **Sim.**") is True
    assert parse_verdict("NAO") is False
    assert parse_verdict("Não") is False
    assert parse_verdict("") is None
    assert parse_verdict("talvez") is None


async def test_gate_yes_keeps_extractive_grounded_answer() -> None:
    llm = _FakeLLM("SIM")
    res = await _consult(_engine([_node(1), _node(2), _node(3), _node(4)], llm))
    assert res.has_grounding and res.refusal_reason is None
    assert len(res.sources) == 4 and res.answer
    assert llm.gate_calls == 1
    # Only llm_context_top_k chunks are sent to the gate.
    assert "[3]" in llm.gate_users[0] and "[4]" not in llm.gate_users[0]


async def test_gate_no_returns_refusal_shape() -> None:
    llm = _FakeLLM("NAO")
    res = await _consult(_engine([_node(1), _node(2)], llm))
    assert res.has_grounding is False
    assert res.refusal_reason == "model_declined"
    assert res.sources == []
    assert res.answer == NO_GROUNDING_ANSWER


@pytest.mark.parametrize(
    "llm",
    [_FakeLLM(delay=1.0), _FakeLLM(error=True), _FakeLLM(verdict="talvez")],
    ids=["timeout", "error", "unparseable"],
)
async def test_gate_failure_falls_back_to_score_gate(llm: _FakeLLM) -> None:
    eng = _engine([_node(1)], llm, cache=True, consult_relevance_timeout_s=0.3)
    res = await _consult(eng, relevance_budget_s=0.3)
    assert res.has_grounding and res.refusal_reason is None and len(res.sources) == 1
    # Failed gate is not cached: the next request retries it.
    assert eng._cache.size() == 0


@pytest.mark.parametrize(
    "llm",
    [_FakeLLM(delay=1.0), _FakeLLM(error=True), _FakeLLM(verdict="talvez")],
    ids=["timeout", "error", "unparseable"],
)
async def test_gate_failure_low_score_refuses(llm: _FakeLLM) -> None:
    eng = _engine([_node(1, 0.60)], llm, cache=True, consult_relevance_timeout_s=0.3)
    res = await _consult(eng, relevance_budget_s=0.3)
    assert res.has_grounding is False and res.sources == []
    assert res.refusal_reason == "relevance_unverified"
    assert res.answer == NO_GROUNDING_ANSWER
    assert eng._cache.size() == 0


async def test_gate_failure_score_floor_is_inclusive_and_overridable() -> None:
    res = await _consult(
        _engine([_node(1, 0.70)], _FakeLLM(error=True)), relevance_budget_s=0.3
    )
    assert res.has_grounding
    low = _engine(
        [_node(1, 0.60)], _FakeLLM(error=True), consult_gate_fallback_min_score=0.55
    )
    assert (await _consult(low, relevance_budget_s=0.3)).has_grounding
    high = _engine(
        [_node(1, 0.80)], _FakeLLM(error=True), consult_gate_fallback_min_score=0.85
    )
    res = await _consult(high, relevance_budget_s=0.3)
    assert res.refusal_reason == "relevance_unverified"


async def test_exhausted_budget_low_score_refuses() -> None:
    eng = _engine([_node(1, 0.60)], _FakeLLM("SIM"))
    res = await eng.query(
        "how does s3 work", force_extractive=True, relevance_gate=True, relevance_budget_s=0.0
    )
    assert res.refusal_reason == "relevance_unverified"


async def test_min_score_still_refuses_without_calling_gate() -> None:
    llm = _FakeLLM("SIM")
    res = await _consult(_engine([_node(1, 0.2)], llm))
    assert res.refusal_reason == "no_grounding_above_min_score"
    assert llm.gate_calls == 0


async def test_gate_flag_off_makes_no_gate_call() -> None:
    llm = _FakeLLM("NAO")
    eng = _engine([_node(1)], llm)
    res = await eng.query("how does s3 work", force_extractive=True, relevance_gate=False)
    assert res.has_grounding and llm.gate_calls == 0


async def test_non_english_question_translates_and_gates() -> None:
    llm = _FakeLLM("SIM")
    eng = _engine([_node(1)], llm)
    res = await _consult(eng, "Como funciona o versionamento do S3?")
    assert res.has_grounding
    assert llm.translate_calls == 1 and llm.gate_calls == 1
    assert eng._index.queries == ["how does s3 work"]
    # The gate sees the original question.
    assert "Como funciona o versionamento do S3?" in llm.gate_users[0]


async def test_english_question_makes_no_translation_call() -> None:
    llm = _FakeLLM("SIM")
    await _consult(_engine([_node(1)], llm), "How does S3 versioning work?")
    assert llm.translate_calls == 0 and llm.gate_calls == 1


async def test_gate_budget_is_its_own_window_after_translation() -> None:
    class _SlowTranslate(_FakeLLM):
        async def achat(self, messages: Any, **kw: Any) -> Any:
            if "translation engine" in messages[0].content:
                await asyncio.sleep(0.5)
            return await super().achat(messages, **kw)

    llm = _SlowTranslate("NAO")
    eng = _engine([_node(1)], llm)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    # Translation capped at 0.3 s (times out); the gate still gets its full 0.6 s window.
    res = await eng.query(
        "Como funciona o versionamento do S3?",
        force_extractive=True,
        relevance_gate=True,
        translate_timeout_s=0.3,
        relevance_budget_s=0.6,
    )
    assert loop.time() - t0 < 1.0
    assert res.refusal_reason == "model_declined"


async def test_tiny_gate_budget_never_starves_translation() -> None:
    """Forcing ONLY the gate to fail (budget 0.001) must still translate the query."""
    llm = _FakeLLM("SIM")
    eng = _engine([_node(1, 0.90)], llm)
    res = await eng.query(
        "Como funciona o versionamento do S3?",
        force_extractive=True,
        relevance_gate=True,
        translate_timeout_s=2.0,
        relevance_budget_s=0.001,
    )
    assert llm.translate_calls == 1
    assert eng._index.queries == ["how does s3 work"]  # translated query reached retrieval
    assert llm.gate_calls == 0  # gate skipped, score-aware fallback answered
    assert res.has_grounding


async def test_untranslated_query_low_score_refuses_when_gate_unavailable() -> None:
    """Known trade-off: no translation + no gate verdict + score < 0.70 -> refuse, not leak."""
    class _NoTranslate(_FakeLLM):
        async def achat(self, messages: Any, **kw: Any) -> Any:
            if "translation engine" in messages[0].content:
                raise RuntimeError("translation down")
            return await super().achat(messages, **kw)

    eng = _engine([_node(1, 0.62)], _NoTranslate("SIM"))
    res = await eng.query(
        "Como funciona o versionamento do S3?",
        force_extractive=True,
        relevance_gate=True,
        translate_timeout_s=2.0,
        relevance_budget_s=0.001,
    )
    assert res.has_grounding is False
    assert res.refusal_reason == "relevance_unverified"

async def test_exhausted_budget_skips_gate() -> None:
    llm = _FakeLLM("NAO")
    eng = _engine([_node(1)], llm)
    res = await eng.query(
        "how does s3 work", force_extractive=True, relevance_gate=True, relevance_budget_s=0.0
    )
    assert res.has_grounding and llm.gate_calls == 0


async def test_cache_hit_makes_no_llm_call_and_keeps_verdict() -> None:
    llm = _FakeLLM("NAO")
    eng = _engine([_node(1)], llm, cache=True)
    first = await _consult(eng)
    again = await _consult(eng)
    assert first.refusal_reason == again.refusal_reason == "model_declined"
    assert again.from_cache and llm.gate_calls == 1


async def test_cache_variant_separates_gate_on_and_off() -> None:
    llm = _FakeLLM("NAO")
    eng = _engine([_node(1)], llm, cache=True)
    off = await eng.query("how does s3 work", force_extractive=True, relevance_gate=False)
    on = await _consult(eng)
    assert off.has_grounding and on.refusal_reason == "model_declined" and not on.from_cache


async def test_tenant_isolation_in_gate_and_cache() -> None:
    nodes = [_node(1), _node(2, workspace_id="tenant-a"), _node(3, workspace_id="tenant-b")]
    llm = _FakeLLM("SIM")
    eng = _engine(nodes, llm, cache=True)
    a = await _consult(eng, tenant_id="tenant-a")
    b = await _consult(eng, tenant_id="tenant-b")
    assert [s.url for s in a.sources] == ["https://x.test/1", "https://x.test/2"]
    assert [s.url for s in b.sources] == ["https://x.test/1", "https://x.test/3"]
    assert not b.from_cache and llm.gate_calls == 2
    assert "x.test/3" not in llm.gate_users[0] and "x.test/2" not in llm.gate_users[1]


# -- /ask and /ask/stream keep the full LLM path --------------------------


async def test_ask_path_does_not_use_gate_or_extractive() -> None:
    llm = _FakeLLM("NAO")
    eng = _engine([_node(1)], llm)
    seen: dict[str, bool] = {}

    async def fake_stream(*a: Any, **kw: Any) -> Any:
        seen["stream"] = True
        yield "result", RagResult(answer="llm", sources=[], has_grounding=True)

    eng.query_stream = fake_stream  # type: ignore[method-assign]
    res = await eng.query("q")
    assert seen["stream"] and res.answer == "llm" and llm.gate_calls == 0
    params = inspect.signature(RagEngine.query).parameters
    assert params["relevance_gate"].default is False
    assert params["force_extractive"].default is False
    assert "relevance_gate" not in inspect.signature(RagEngine.query_stream).parameters


# -- endpoint wiring -------------------------------------------------------


class _SpyEngine:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    async def query(self, question: str, **kw: Any) -> RagResult:
        self.kwargs = kw
        return RagResult(answer="a", sources=[], has_grounding=False, refusal_reason="r")


def _client(monkeypatch: pytest.MonkeyPatch, **settings: Any) -> tuple[TestClient, _SpyEngine]:
    spy = _SpyEngine()
    monkeypatch.setattr("cip.rag.engine.get_engine", lambda: spy)
    base = dict(
        consult_use_llm=False,
        consult_translation_timeout_s=2.0,
        consult_relevance_gate=True,
        consult_relevance_timeout_s=4.0,
    )
    base.update(settings)
    monkeypatch.setattr("cip.config.get_settings", lambda: SimpleNamespace(**base))
    app = FastAPI()
    app.include_router(consult_mod.router)
    app.dependency_overrides[get_tenant] = lambda: TenantContext(
        tenant_id="t1", api_key="h", rate_limit_rpm=60, authenticated_at=0.0
    )
    return TestClient(app), spy


def test_consult_default_enables_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    client, spy = _client(monkeypatch)
    r = client.post("/consult", json={"question": "q"})
    assert r.status_code == 200
    assert set(r.json()) == {
        "answer", "sources", "has_grounding", "refusal_reason", "run_id", "latency_ms",
    }
    assert spy.kwargs["force_extractive"] is True
    assert spy.kwargs["relevance_gate"] is True
    assert spy.kwargs["relevance_budget_s"] == 4.0


def test_consult_gate_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    client, spy = _client(monkeypatch, consult_relevance_gate=False)
    assert client.post("/consult", json={"question": "q"}).status_code == 200
    assert spy.kwargs["force_extractive"] is True
    assert spy.kwargs["relevance_gate"] is False


def test_consult_use_llm_true_path_has_no_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    client, spy = _client(monkeypatch, consult_use_llm=True)
    assert client.post("/consult", json={"question": "q"}).status_code == 200
    assert spy.kwargs["force_extractive"] is False
    assert spy.kwargs["relevance_gate"] is False


def test_settings_defaults() -> None:
    from cip.config import Settings

    s = Settings(_env_file=None)
    assert s.consult_relevance_gate is True
    assert s.consult_relevance_timeout_s == 4.0
    assert s.consult_gate_fallback_min_score == 0.70
    assert s.consult_use_llm is False
