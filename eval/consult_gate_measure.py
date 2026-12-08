"""Offline measurement of the /consult relevance gate (gate ON vs gate OFF).

Runs ``RagEngine.query`` exactly as ``POST /consult`` does (extractive fast path,
translation + gate sharing one budget) over the 36 questions of
``eval/ollama_questions.json`` against a database reachable via ``DATABASE_URL``.
The LLM key is read from the process env (``LLM_API_KEY``) and is never printed
or written. Query-result cache is disabled so every call hits retrieval + LLM.

Usage (env: DATABASE_URL, LLM_PROVIDER=local, LLM_MODEL, LLM_BASE_URL, LLM_API_KEY):
    python eval/consult_gate_measure.py --runs 3 --out eval/results/consult_gate_iter1.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Any

QUESTIONS = Path(__file__).with_name("ollama_questions.json")
GROUPS = ("in_rag", "out_of_rag", "ambiguous")


def pct(values: list[float], p: float) -> float:
    """Nearest-rank percentile (0-100)."""
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1))
    return s[k]


async def run(args: argparse.Namespace) -> dict[str, Any]:
    from cip.config import get_settings
    from cip.rag import relevance_gate
    from cip.rag.engine import get_engine
    from cip.rag.query_translation import get_translation_cache

    settings = get_settings()
    engine = get_engine()
    engine._cache_enabled = False  # noqa: SLF001 - measure real calls, not cache hits

    verdicts: dict[str, Any] = {}
    original = relevance_gate.check_relevance

    async def spy(question: str, nodes: list[Any], llm: Any, **kw: Any) -> bool | None:
        v = await original(question, nodes, llm, **kw)
        verdicts["last"] = v
        return v

    relevance_gate.check_relevance = spy  # type: ignore[assignment]

    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    items = [(g, q) for g in GROUPS for q in data[g]]
    # Warm-up: loads the embedding model so run 1 latency is comparable.
    await engine.query("warmup", force_extractive=True, include_global=True)

    records: list[dict[str, Any]] = []
    for run_idx in range(1, args.runs + 1):
        for gate in (False, True):
            for group, q in items:
                verdicts.pop("last", None)
                # Cold translation cache each call: cached translations would hide
                # the translation cost and favor whichever config runs second.
                get_translation_cache(settings.query_translation_cache_ttl_s).invalidate()
                t0 = time.perf_counter()
                res = await engine.query(
                    q["question"],
                    cloud=q.get("cloud"),
                    include_global=True,
                    force_extractive=True,
                    translate_timeout_s=settings.consult_translation_timeout_s,
                    relevance_gate=gate,
                    relevance_budget_s=settings.consult_relevance_timeout_s,
                )
                ms = (time.perf_counter() - t0) * 1000
                if gate:
                    v = verdicts.get("last", "skipped")
                    gate_verdict = "SIM" if v is True else "NAO" if v is False else (
                        "FALLBACK" if v is None else "SKIPPED"
                    )
                else:
                    gate_verdict = "-"
                records.append(
                    {
                        "run": run_idx,
                        "gate": gate,
                        "group": group,
                        "id": q["id"],
                        "refused": not res.has_grounding,
                        "reason": res.refusal_reason,
                        "gate_verdict": gate_verdict,
                        "top_score": max((s.score or 0 for s in res.sources), default=None),
                        "ms": round(ms, 1),
                    }
                )
                print(f"run{run_idx} gate={int(gate)} {q['id']} "
                      f"refused={not res.has_grounding} v={gate_verdict} {ms:.0f}ms", flush=True)
    return {"records": records, "model": settings.llm_model, "runs": args.runs}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = asyncio.run(run(args))
    recs = out["records"]
    summary: dict[str, Any] = {}
    for gate in (False, True):
        sub = [r for r in recs if r["gate"] == gate]
        lat = [r["ms"] for r in sub]
        entry: dict[str, Any] = {
            "latency_ms_median": round(statistics.median(lat), 1),
            "latency_ms_p95": round(pct(lat, 95), 1),
        }
        for g in GROUPS:
            gs = [r for r in sub if r["group"] == g]
            entry[g] = {
                "n": len(gs),
                "refused": sum(r["refused"] for r in gs),
                "refusal_pct": round(100 * sum(r["refused"] for r in gs) / max(1, len(gs)), 1),
                "verdicts": {
                    v: sum(1 for r in gs if r["gate_verdict"] == v)
                    for v in sorted({r["gate_verdict"] for r in gs})
                },
                "latency_ms_median": round(statistics.median([r["ms"] for r in gs]), 1),
                "latency_ms_p95": round(pct([r["ms"] for r in gs], 95), 1),
            }
        summary["gate_on" if gate else "gate_off"] = entry
    out["summary"] = summary
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
