"""FastAPI service: open an investigation, read the report, approve or reject it.

    POST /investigations                 start a case (by case_id from the inbox, or ad hoc)
    GET  /investigations/{thread_id}     current state and report
    POST /investigations/{thread_id}/review   human-in-the-loop decision for VIOLATION verdicts
    GET  /cases                          demo inbox of flagged cases
"""
from __future__ import annotations

import json
import uuid
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field

from .config import ROOT, get_settings
from .graph import build_graph
from .llm import MissingAPIKey, get_chat_model
from .schemas import ReviewDecision

app = FastAPI(title="Compliance Investigation Agent", version="1.0.0")
CASES_FILE = ROOT / "eval" / "cases.jsonl"


@lru_cache
def _cases() -> dict[str, dict[str, Any]]:
    out = {}
    for line in CASES_FILE.read_text().splitlines():
        if line.strip():
            c = json.loads(line)
            # The inbox only exposes what an investigator would see, never the eval label.
            out[c["case_id"]] = {k: c[k] for k in ("case_id", "txn_ids", "flag")}
    return out


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        s = get_settings()
        try:
            _graph = build_graph(get_chat_model(s), max_tool_steps=s.max_tool_steps)
        except MissingAPIKey as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    return _graph


def set_graph(graph) -> None:
    """Used by tests to plug in a graph built on a fake model."""
    global _graph
    _graph = graph


class StartRequest(BaseModel):
    case_id: str | None = Field(None, description="A case from GET /cases")
    txn_ids: list[str] | None = Field(None, description="Ad hoc case: transaction ids")
    flag: str | None = Field(None, description="Ad hoc case: why it was flagged")


def _view(thread_id: str) -> dict[str, Any]:
    snap = get_graph().get_state({"configurable": {"thread_id": thread_id}})
    if not snap.values:
        raise HTTPException(status_code=404, detail="Unknown investigation")
    v = snap.values
    waiting = bool(snap.next) and "human_review" in snap.next
    return {
        "thread_id": thread_id,
        "case": v.get("case"),
        "status": "PENDING_REVIEW" if waiting else v.get("final_status", "RUNNING"),
        "report": v.get("report"),
        "citation_issues": v.get("citation_issues", []),
        "review": v.get("review"),
        "tool_steps": v.get("tool_steps", 0),
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/cases")
def list_cases() -> list[dict[str, Any]]:
    return list(_cases().values())


@app.post("/investigations")
def start(req: StartRequest) -> dict[str, Any]:
    if req.case_id:
        case = _cases().get(req.case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Unknown case_id")
    elif req.txn_ids and req.flag:
        case = {"case_id": f"ADHOC-{uuid.uuid4().hex[:6]}", "txn_ids": req.txn_ids, "flag": req.flag}
    else:
        raise HTTPException(status_code=422, detail="Give case_id, or txn_ids and flag")
    thread_id = uuid.uuid4().hex
    get_graph().invoke({"case": case}, {"configurable": {"thread_id": thread_id}})
    return _view(thread_id)


@app.get("/investigations/{thread_id}")
def get_investigation(thread_id: str) -> dict[str, Any]:
    return _view(thread_id)


@app.post("/investigations/{thread_id}/review")
def review(thread_id: str, decision: ReviewDecision) -> dict[str, Any]:
    current = _view(thread_id)
    if current["status"] != "PENDING_REVIEW":
        raise HTTPException(status_code=409, detail="This investigation is not waiting for review")
    get_graph().invoke(Command(resume=decision.model_dump()), {"configurable": {"thread_id": thread_id}})
    return _view(thread_id)
