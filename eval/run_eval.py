"""Evaluate retrieval, the plain-prompting baseline and the RAG agent on the labelled cases.

    python -m eval.run_eval --modes retrieval            # no API key needed
    python -m eval.run_eval --modes retrieval baseline agent   # needs GOOGLE_API_KEY

Metrics
* retrieval hit@k  - share of cases where a gold clause is in the top-k results when the
                     flag text is used as the query (static retrieval quality).
* agent retrieval hit rate - share of cases where the agent's own search_policy calls
                     returned a gold clause at some point during the investigation.
* verdict accuracy - predicted verdict == label (NEEDS_REVIEW counts as wrong).
* clause recall    - on VIOLATION cases, share where the main gold clause is among the
                     predicted violated clauses.

LLM results are cached per case in eval/results/cache_<mode>_<model>.jsonl, so a run
that hits a rate limit can simply be started again and continues where it stopped.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.graph import build_graph, retrieved_clauses
from app.retriever import get_index

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"


def load_cases() -> list[dict]:
    return [json.loads(l) for l in (HERE / "cases.jsonl").read_text().splitlines() if l.strip()]


def eval_retrieval(cases: list[dict], ks=(1, 3, 4)) -> dict:
    index = get_index()
    per_k = {}
    for k in ks:
        hits = 0
        for c in cases:
            got = {h.chunk.clause_id for h in index.search(c["flag"], k=k)}
            hits += bool(got & set(c["gold_clauses"]))
        per_k[f"hit@{k}"] = round(hits / len(cases), 4)
    return {"embedder": index.embedder.name, "n_cases": len(cases), **per_k}


def _cached_run(mode: str, model: str, cases: list[dict], fn) -> list[dict]:
    RESULTS.mkdir(exist_ok=True)
    cache = RESULTS / f"cache_{mode}_{model.replace('/', '_')}.jsonl"
    done = {}
    if cache.exists():
        for line in cache.read_text().splitlines():
            row = json.loads(line)
            done[row["case_id"]] = row
    with cache.open("a") as fh:
        for c in cases:
            if c["case_id"] in done:
                continue
            for attempt in range(5):
                try:
                    row = {"case_id": c["case_id"], **fn(c)}
                    break
                except Exception as exc:  # rate limits / transient errors: back off and retry
                    wait = 20 * (attempt + 1)
                    print(f"  {c['case_id']}: {type(exc).__name__}: {str(exc)[:120]} - retrying in {wait}s")
                    time.sleep(wait)
            else:
                print(f"  {c['case_id']}: giving up for now; rerun to continue")
                continue
            done[c["case_id"]] = row
            fh.write(json.dumps(row) + "\n")
            fh.flush()
            print(f"  {mode} {c['case_id']}: {row['verdict']} (label {c['label']})")
    return [done[c["case_id"]] for c in cases if c["case_id"] in done]


def score(cases: list[dict], rows: list[dict]) -> dict:
    by_id = {r["case_id"]: r for r in rows}
    scored = [c for c in cases if c["case_id"] in by_id]
    correct = sum(by_id[c["case_id"]]["verdict"] == c["label"] for c in scored)
    viol = [c for c in scored if c["label"] == "VIOLATION"]
    recall = sum(c["gold_clauses"][0] in by_id[c["case_id"]]["violated_clauses"] for c in viol)
    out = {
        "n_scored": len(scored),
        "verdict_accuracy": round(correct / len(scored), 4) if scored else None,
        "clause_recall_on_violations": round(recall / len(viol), 4) if viol else None,
    }
    if scored and "retrieved" in by_id[scored[0]["case_id"]]:
        hit = sum(bool(set(by_id[c["case_id"]]["retrieved"]) & set(c["gold_clauses"])) for c in scored)
        out["agent_retrieval_hit_rate"] = round(hit / len(scored), 4)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", default=["retrieval"], choices=["retrieval", "baseline", "agent"])
    ap.add_argument("--limit", type=int, default=None, help="only the first N cases (smoke test)")
    args = ap.parse_args()

    s = get_settings()
    cases = load_cases()[: args.limit]
    labels = {l: sum(c["label"] == l for c in cases) for l in ("VIOLATION", "COMPLIANT")}
    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_cases": len(cases),
        "labels": labels,
        "llm": f"{s.llm_provider}:{s.llm_model}" if {"baseline", "agent"} & set(args.modes) else None,
    }

    if "retrieval" in args.modes:
        report["retrieval"] = eval_retrieval(cases)
        print("retrieval:", report["retrieval"])

    if {"baseline", "agent"} & set(args.modes):
        from app.llm import get_chat_model

        llm = get_chat_model(s)

    if "baseline" in args.modes:
        from app.baseline import run_baseline

        def base_fn(c):
            r = run_baseline(llm, c)
            return {"verdict": r.verdict, "violated_clauses": r.violated_clauses}

        report["baseline"] = score(cases, _cached_run("baseline", s.llm_model, cases, base_fn))
        print("baseline:", report["baseline"])

    if "agent" in args.modes:
        graph = build_graph(llm, max_tool_steps=s.max_tool_steps)

        def agent_fn(c):
            cfg = {"configurable": {"thread_id": f"eval-{c['case_id']}-{time.time()}"}}
            case = {k: c[k] for k in ("case_id", "txn_ids", "flag")}  # never show the label
            graph.invoke({"case": case}, cfg)
            v = graph.get_state(cfg).values  # verdict before human review
            return {
                "verdict": v["report"]["verdict"],
                "violated_clauses": v["report"]["violated_clauses"],
                "retrieved": sorted(retrieved_clauses(v["messages"])),
                "tool_steps": v.get("tool_steps", 0),
                "citation_issues": v.get("citation_issues", []),
            }

        report["agent"] = score(cases, _cached_run("agent", s.llm_model, cases, agent_fn))
        print("agent:", report["agent"])

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    (RESULTS / "results.md").write_text(to_markdown(report))
    print(f"wrote {RESULTS / 'results.md'}")


def pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def to_markdown(r: dict) -> str:
    lines = [
        "# Evaluation results", "",
        f"Generated {r['generated_at']} on {r['n_cases']} labelled cases "
        f"({r['labels']['VIOLATION']} violations, {r['labels']['COMPLIANT']} compliant).", "",
    ]
    if "retrieval" in r:
        rt = r["retrieval"]
        lines += [f"## Retrieval ({rt['embedder']}, flag text as query)", "",
                  "| hit@1 | hit@3 | hit@4 |", "|---|---|---|",
                  f"| {pct(rt['hit@1'])} | {pct(rt['hit@3'])} | {pct(rt['hit@4'])} |", ""]
    if "baseline" in r or "agent" in r:
        lines += [f"## Verdicts ({r['llm']})", "",
                  "| System | Cases scored | Verdict accuracy | Clause recall (violations) | Agent retrieval hit rate |",
                  "|---|---|---|---|---|"]
        for name, key in (("Plain prompting (no policies)", "baseline"), ("RAG agent (LangGraph + tools)", "agent")):
            if key in r:
                m = r[key]
                lines.append(f"| {name} | {m['n_scored']} | {pct(m['verdict_accuracy'])} | "
                             f"{pct(m['clause_recall_on_violations'])} | {pct(m.get('agent_retrieval_hit_rate'))} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
