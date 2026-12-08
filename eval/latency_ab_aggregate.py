"""Aggregate latency A/B raw files (eval/reports/*latency-ab-*) into a Markdown table."""

import glob
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, "eval")
import ollama_compare as oc  # noqa: E402

pattern = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "eval/reports/deepinfra-gemma3-latency-ab-b*-generation-raw.json"
)
qs = {
    q["id"]: q
    for q in json.loads(Path("eval/ollama_questions.json").read_text(encoding="utf-8"))["in_rag"]
}
groups: dict[tuple[str, str], list[dict]] = {}
for f in sorted(glob.glob(pattern)):
    m = re.search(r"-b(\d+)-k(\d+)-r(\d+)-", f)
    d = json.loads(Path(f).read_text(encoding="utf-8"))
    recs = list(d["models"].values())[0]
    for key in ((m.group(1), m.group(2)), ("all", m.group(2))):
        groups.setdefault(key, []).extend(recs)

print(
    "| batch | k | n | TTFT med | TTFT p95 | total med | total p95 | tok in (mean) "
    "| tok out (mean) | tok/s med | in-10 ok | on-topic |"
)
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
for (b, k), recs in sorted(groups.items()):
    ok = [
        r
        for r in recs
        if not r.get("error")
        and r.get("ttft_s") is not None
        and r.get("outcome") not in ("gated", "invalid")
    ]
    tt = [r["ttft_s"] for r in ok]
    to = [r["total_s"] for r in ok]
    pin = [r["prompt_tokens"] for r in ok if r.get("prompt_tokens")]
    pout = [r["eval_count"] for r in ok if r.get("eval_count")]
    tps = [r["tokens_per_s"] for r in ok if r.get("tokens_per_s")]
    i10 = [r for r in ok if r["id"] == "in-10"]
    i10ok = sum(1 for r in i10 if oc.is_on_topic(r, qs["in-10"].get("must_mention") or []))
    ontopic = sum(1 for r in ok if oc.is_on_topic(r, qs[r["id"]].get("must_mention") or []))
    print(
        f"| {b} | {k} | {len(ok)} | {statistics.median(tt):.2f} | {oc.pct(tt, 95):.2f} | "
        f"{statistics.median(to):.2f} | {oc.pct(to, 95):.2f} | {statistics.mean(pin):.0f} | "
        f"{statistics.mean(pout):.0f} | {statistics.median(tps):.1f} | "
        f"{i10ok}/{len(i10)} | {ontopic}/{len(ok)} |"
    )
