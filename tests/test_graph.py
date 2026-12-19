from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.types import Command

from app import api
from app.graph import build_graph
from app.schemas import Citation, Finding, InvestigationReport
from tests.fakes import ScriptedChatModel

CASE = {"case_id": "C001", "txn_ids": ["T001"], "flag": "Meal claim T001 is higher than usual."}


def _tool_call(name, args, i):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{i}"}])


def scripted(report: InvestigationReport) -> ScriptedChatModel:
    return ScriptedChatModel(
        responses=[
            _tool_call("sql_query", {"sql": "SELECT * FROM transactions t JOIN employees e ON e.id = t.employee_id WHERE t.id='T001'"}, 1),
            _tool_call("search_policy", {"query": "daily meal allowance on business travel by grade"}, 2),
            _tool_call("calculator", {"expression": "2100 - 1500"}, 3),
            AIMessage(content="I have enough evidence."),
        ],
        structured=[report],
    )


def violation_report(page: int = 2) -> InvestigationReport:
    return InvestigationReport(
        case_id="C001",
        verdict="VIOLATION",
        violated_clauses=["TE-2.1"],
        findings=[
            Finding(
                clause_id="TE-2.1",
                status="violated",
                evidence="L2 employee claimed INR 2,100 for a travel day; limit is INR 1,500 (over by 600).",
                citation=Citation(clause_id="TE-2.1", source="travel_expense_policy.pdf", page=page),
            )
        ],
        summary="Meal claim exceeds the L1-L3 daily allowance.",
        confidence=0.9,
    )


def test_violation_pauses_for_human_review_then_confirms():
    graph = build_graph(scripted(violation_report()))
    cfg = {"configurable": {"thread_id": "t1"}}
    graph.invoke({"case": CASE}, cfg)

    snap = graph.get_state(cfg)
    assert snap.next == ("human_review",)  # nothing is marked as a violation yet
    assert snap.values["report"]["violated_clauses"] == ["TE-2.1"]
    assert snap.values["tool_steps"] == 3

    graph.invoke(Command(resume={"approved": True, "reviewer": "auditor@meridian", "note": "ok"}), cfg)
    assert graph.get_state(cfg).values["final_status"] == "CONFIRMED_VIOLATION"


def test_reviewer_can_reject():
    graph = build_graph(scripted(violation_report()))
    cfg = {"configurable": {"thread_id": "t2"}}
    graph.invoke({"case": CASE}, cfg)
    graph.invoke(Command(resume={"approved": False, "reviewer": "auditor@meridian"}), cfg)
    assert graph.get_state(cfg).values["final_status"] == "REJECTED_BY_REVIEWER"


def test_wrong_page_citation_is_corrected():
    graph = build_graph(scripted(violation_report(page=4)))
    cfg = {"configurable": {"thread_id": "t3"}}
    graph.invoke({"case": CASE}, cfg)
    values = graph.get_state(cfg).values
    assert values["report"]["findings"][0]["citation"]["page"] == 2
    assert any("citation fixed" in i for i in values["citation_issues"])


def test_invented_clause_is_dropped_and_verdict_downgraded():
    rep = violation_report()
    rep.findings[0].clause_id = "TE-9.9"
    graph = build_graph(scripted(rep))
    cfg = {"configurable": {"thread_id": "t4"}}
    graph.invoke({"case": CASE}, cfg)
    values = graph.get_state(cfg).values
    assert values["report"]["verdict"] == "NEEDS_REVIEW"
    assert values["final_status"] == "ESCALATED_NEEDS_REVIEW"


def test_compliant_case_closes_without_review():
    rep = violation_report()
    rep.verdict = "COMPLIANT"
    rep.violated_clauses = []
    rep.findings[0].status = "satisfied"
    graph = build_graph(scripted(rep))
    cfg = {"configurable": {"thread_id": "t5"}}
    graph.invoke({"case": CASE}, cfg)
    assert graph.get_state(cfg).values["final_status"] == "CLOSED_COMPLIANT"


def test_api_review_flow():
    api.set_graph(build_graph(scripted(violation_report())))
    client = TestClient(api.app)
    assert any(c["case_id"] == "C001" for c in client.get("/cases").json())
    assert "label" not in client.get("/cases").json()[0]

    started = client.post("/investigations", json={"case_id": "C001"}).json()
    assert started["status"] == "PENDING_REVIEW"
    tid = started["thread_id"]

    done = client.post(f"/investigations/{tid}/review", json={"approved": True, "reviewer": "a"}).json()
    assert done["status"] == "CONFIRMED_VIOLATION"
    assert client.post(f"/investigations/{tid}/review", json={"approved": True, "reviewer": "a"}).status_code == 409
    api.set_graph(None)
