# Compliance Investigation Agent

A multi-step LLM agent that investigates flagged expense claims and transactions against company policy. It reads the case from a transactions database, retrieves the relevant clauses from policy PDFs, checks the case against each rule, and writes a structured report with a page citation for every claim. A human reviewer has to approve before any case is marked as a violation.

Built with **LangGraph**, **LangChain**, **FAISS**, **FastAPI** and **Gemini** (OpenAI also works).

> All policies, employees, vendors and transactions in this repo are synthetic. "Meridian Labs" is a fictional company.

## How it works

```mermaid
flowchart LR
    A[Flagged case] --> B(investigate<br/>LLM decides next step)
    B -- tool call --> T{{tools}}
    T --> B
    T --- T1[search_policy<br/>FAISS over policy PDFs]
    T --- T2[sql_query<br/>read-only SQLite]
    T --- T3[calculator<br/>limits and totals]
    B -- enough evidence --> R(report<br/>structured output)
    R --> V(validate_citations)
    V -- VIOLATION --> H[[human_review<br/>interrupt]]
    V -- COMPLIANT / NEEDS_REVIEW --> F(finalize)
    H -- approve / reject --> F
```

1. **Investigate.** The model gets the flag text and transaction ids, then chooses which tool to call at each step: look up the transaction, employee and vendor in SQL, search the policies, or compute a limit (for example INR 10,500 / 3 attendees). The loop stops when the model has enough evidence, or after `MAX_TOOL_STEPS`.
2. **Report.** The model fills an `InvestigationReport`: verdict, violated clauses, findings with evidence, a summary and a confidence score.
3. **Validate citations.** Every cited clause is checked against what `search_policy` actually returned. Wrong page numbers are corrected from the index, invented clauses are dropped, and a VIOLATION with no supported clause is downgraded to NEEDS_REVIEW. Each fix lowers the confidence score.
4. **Human review.** For a VIOLATION the graph pauses with LangGraph's `interrupt()`. The case becomes `CONFIRMED_VIOLATION` only after a reviewer approves through the API, or `REJECTED_BY_REVIEWER` if they don't.

### Retrieval

The four policy PDFs in `data/policies/` are split into one chunk per clause (`TE-2.1`, `PR-1.2`, ...), and each chunk keeps its PDF file name and page number, so a hit can be cited exactly. Chunks are embedded into a FAISS inner-product index on L2-normalised vectors (cosine similarity).

| `EMBEDDINGS` | Vectors | Needs a key |
|---|---|---|
| `local` (default) | TF-IDF, 1-2 grams | No |
| `gemini` | `models/gemini-embedding-001`, cached in `.index/` | Yes |

### Example report

```json
{
  "case_id": "C001",
  "verdict": "VIOLATION",
  "violated_clauses": ["TE-2.1"],
  "findings": [{
    "clause_id": "TE-2.1",
    "status": "violated",
    "evidence": "L2 employee claimed INR 2,100 for a travel day; the L1-L3 limit is INR 1,500 (over by INR 600).",
    "citation": {"clause_id": "TE-2.1", "source": "travel_expense_policy.pdf", "page": 2}
  }],
  "summary": "Meal claim exceeds the L1-L3 daily allowance.",
  "confidence": 0.9
}
```

## Quick start (macOS / Linux)

```bash
python3 -m venv .venv && source .venv/bin/activate
make setup            # installs deps, builds the policy PDFs and the SQLite DB
make test             # 13 tests, no API key needed
make eval-retrieval   # retrieval eval, no API key needed

cp .env.example .env  # then put your Gemini key in .env (GOOGLE_API_KEY=...)
make serve            # http://localhost:8000/docs
```

Get a Gemini API key at [Google AI Studio](https://aistudio.google.com/apikey). The key is read from the environment only; it is never stored in code.

### Docker

```bash
docker build -t compliance-agent .
docker run --env-file .env -p 8000:8000 compliance-agent
```

## API

| Method | Path | What it does |
|---|---|---|
| `GET` | `/cases` | Demo inbox of 40 flagged cases (labels hidden) |
| `POST` | `/investigations` | Start an investigation: `{"case_id": "C012"}` or `{"txn_ids": ["T012"], "flag": "..."}` |
| `GET` | `/investigations/{thread_id}` | Status, report and citation fixes |
| `POST` | `/investigations/{thread_id}/review` | Human decision: `{"approved": true, "reviewer": "you@company.com", "note": "..."}` |

```bash
curl -s localhost:8000/investigations -H 'content-type: application/json' -d '{"case_id":"C012"}' | jq '.status, .report.verdict'
# "PENDING_REVIEW"  "VIOLATION"
```

## Evaluation

`eval/cases.jsonl` holds **40 labelled cases** (25 violations, 15 compliant) covering meal and hotel limits, late claims, missing receipts, alcohol, client entertainment per-head limits, flight class, pre-approval, self-approval, mileage, split purchases, quotations, unapproved and related-party vendors, gift limits, gift cards, gifts to officials, and corporate card misuse. Each case has a verdict label and the gold clause(s).

`eval/run_eval.py` compares two systems on the same cases with the same model:

* **Plain prompting:** the model sees the flag and the transaction rows, but no policy text and no tools.
* **RAG agent:** the full LangGraph agent above.

It reports retrieval hit@k, the agent's own retrieval hit rate, verdict accuracy and clause recall.

### Results

Retrieval, flag text as the query, `local` TF-IDF embeddings (measured, see `eval/results/results.md`):

| hit@1 | hit@3 | hit@4 |
|---|---|---|
| 45.0% | 77.5% | 80.0% |

Verdict accuracy (plain prompting vs RAG agent) needs an LLM key. To run it:

* **On GitHub:** add a repository secret named `GEMINI_API_KEY` (Settings > Secrets and variables > Actions), then run the **LLM eval** workflow from the Actions tab. The results table appears in the run summary.
* **Locally:** `make eval` with `GOOGLE_API_KEY` set in `.env`.

Free-tier Gemini keys have per-minute and per-day request limits. The eval throttles itself (`LLM_RPM`), retries on rate-limit errors, and caches each finished case, so if it stops you can run it again and it continues where it left off.

## Project layout

```
app/
  graph.py        LangGraph agent (investigate -> tools -> report -> validate -> human_review)
  tools.py        search_policy, sql_query (read-only), calculator (safe AST evaluator)
  retriever.py    FAISS index, TF-IDF or Gemini embeddings
  ingest.py       PDF -> clause chunks with page numbers
  baseline.py     plain-prompting baseline for the eval
  schemas.py      Pydantic models for the report and review
  api.py          FastAPI service
data/policies/    synthetic policy PDFs (sources in data/policies_src/)
scripts/          build the PDFs and seed the SQLite DB
eval/             labelled cases and the eval runner
tests/            pytest suite with a scripted fake LLM
```

## Design notes

* **Safety of the SQL tool.** The database is opened with SQLite's `mode=ro`, and only a single `SELECT`/`WITH` statement is accepted, so the model cannot change data.
* **No eval in the calculator.** Expressions are parsed with Python's `ast` and only arithmetic plus `min/max/round/abs/sum` is allowed.
* **Citations are verified, not trusted.** The model's citations are checked against the retrieved chunks, because LLMs often get page numbers wrong.
* **Checkpointing.** The graph uses LangGraph's in-memory checkpointer, so a paused investigation survives between API calls. For production, swap in a persistent checkpointer (SQLite or Postgres).

## License

MIT
