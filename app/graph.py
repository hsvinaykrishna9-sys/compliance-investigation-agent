"""LangGraph investigation agent.

    START -> investigate <-> tools        (LLM picks search_policy / sql_query / calculator)
                 |
                 v
              report  -> validate_citations -> human_review (interrupt, VIOLATION only) -> finalize -> END
                                             \\-----------------------------------------> finalize

* ``investigate`` is a tool-calling loop capped at MAX_TOOL_STEPS.
* ``report`` asks the model for an ``InvestigationReport`` (structured output).
* ``validate_citations`` checks every cited clause against what the policy search
  actually returned and fixes or drops citations that don't match the PDFs.
* ``human_review`` pauses the graph with ``interrupt()``: nothing is marked as a
  violation until a reviewer approves.
"""
from __future__ import annotations

import json
from typing import Annotated, Any, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from .retriever import get_index
from .schemas import InvestigationReport, ReviewDecision
from .tools import TOOLS

SYSTEM_PROMPT = """You are a compliance investigator at Meridian Labs. You receive a case flagged by \
an automated monitor and must decide whether it violates company policy.

Work step by step:
1. Use sql_query to read the flagged transaction(s) and any related employee or vendor rows.
2. Use search_policy to find every clause that could apply (search more than once if the case \
touches several topics, e.g. amount limits AND approvals AND receipts).
3. Use calculator for any limit, per-person, per-night or per-km arithmetic. Never do maths in your head.
4. Check the case against each relevant clause. Only rely on clauses returned by search_policy.

Verdicts: VIOLATION if at least one clause is clearly broken; COMPLIANT if the relevant clauses \
are satisfied; NEEDS_REVIEW if the data is insufficient. When you have enough evidence, stop \
calling tools and say you are ready to write the report."""

REPORT_PROMPT = """Write the investigation report for case {case_id} from the evidence above.
Rules: every finding needs a citation (clause_id, source PDF, page) taken from a search_policy \
result; violated_clauses lists only clauses with status "violated"; confidence reflects how \
clear-cut the evidence is."""


class AgentState(TypedDict, total=False):
    case: dict[str, Any]
    messages: Annotated[list[AnyMessage], add_messages]
    tool_steps: int
    report: dict[str, Any]
    citation_issues: list[str]
    review: dict[str, Any]
    final_status: str


def case_prompt(case: dict[str, Any]) -> str:
    return (
        f"Case {case['case_id']}\nFlag: {case['flag']}\n"
        f"Transaction ids: {', '.join(case['txn_ids'])}\nInvestigate and decide."
    )


def retrieved_clauses(messages: list[AnyMessage]) -> dict[str, dict]:
    """All clauses that search_policy returned during this run, keyed by clause id."""
    found: dict[str, dict] = {}
    for m in messages:
        if isinstance(m, ToolMessage) and m.name == "search_policy":
            try:
                for hit in json.loads(m.content):
                    found[hit["clause_id"]] = hit
            except (json.JSONDecodeError, TypeError, KeyError):
                continue
    return found


def build_graph(llm: BaseChatModel, max_tool_steps: int = 8, checkpointer=None):
    llm_with_tools = llm.bind_tools(TOOLS)
    reporter = llm.with_structured_output(InvestigationReport)

    def investigate(state: AgentState) -> dict:
        msgs = state.get("messages") or []
        new: list[AnyMessage] = []
        if not msgs:
            new = [SystemMessage(SYSTEM_PROMPT), HumanMessage(case_prompt(state["case"]))]
        response = llm_with_tools.invoke(msgs + new)
        return {"messages": new + [response], "tool_steps": state.get("tool_steps", 0)}

    def route_after_investigate(state: AgentState) -> str:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls and state.get("tool_steps", 0) < max_tool_steps:
            return "tools"
        return "report"

    tool_node = ToolNode(TOOLS)

    def tools(state: AgentState) -> dict:
        out = tool_node.invoke({"messages": state["messages"]})
        return {"messages": out["messages"], "tool_steps": state.get("tool_steps", 0) + 1}

    def report(state: AgentState) -> dict:
        case_id = state["case"]["case_id"]
        # Drop a trailing AI message that still holds tool calls (step cap hit) so the
        # conversation stays valid for the provider.
        msgs = list(state["messages"])
        if isinstance(msgs[-1], AIMessage) and msgs[-1].tool_calls:
            msgs = msgs[:-1]
        result = reporter.invoke(msgs + [HumanMessage(REPORT_PROMPT.format(case_id=case_id))])
        rep = result if isinstance(result, InvestigationReport) else InvestigationReport.model_validate(result)
        rep.case_id = case_id
        return {"report": rep.model_dump()}

    def validate_citations(state: AgentState) -> dict:
        rep = InvestigationReport.model_validate(state["report"])
        seen = retrieved_clauses(state["messages"])
        index = get_index()
        issues: list[str] = []
        kept = []
        for f in rep.findings:
            truth = seen.get(f.clause_id)
            if truth is None:
                if f.clause_id in index.by_clause:
                    issues.append(f"{f.clause_id} cited without being retrieved; citation corrected from index")
                    truth = index.by_clause[f.clause_id].to_dict()
                else:
                    issues.append(f"{f.clause_id} does not exist in the policies; finding dropped")
                    continue
            if (f.citation.source, f.citation.page) != (truth["source"], truth["page"]):
                issues.append(f"{f.clause_id} citation fixed to {truth['source']} p.{truth['page']}")
            f.citation.clause_id, f.citation.source, f.citation.page = f.clause_id, truth["source"], truth["page"]
            kept.append(f)
        rep.findings = kept
        rep.violated_clauses = sorted({f.clause_id for f in kept if f.status == "violated"})
        if rep.verdict == "VIOLATION" and not rep.violated_clauses:
            issues.append("VIOLATION verdict had no supported violated clause; downgraded to NEEDS_REVIEW")
            rep.verdict = "NEEDS_REVIEW"
        if rep.verdict == "COMPLIANT" and rep.violated_clauses:
            issues.append("COMPLIANT verdict listed violated clauses; changed to NEEDS_REVIEW")
            rep.verdict = "NEEDS_REVIEW"
        if issues:
            rep.confidence = round(max(0.0, rep.confidence - 0.1 * len(issues)), 2)
        return {"report": rep.model_dump(), "citation_issues": issues}

    def route_after_validation(state: AgentState) -> str:
        return "human_review" if state["report"]["verdict"] == "VIOLATION" else "finalize"

    def human_review(state: AgentState) -> dict:
        decision = interrupt(
            {
                "question": "Approve marking this case as a policy violation?",
                "report": state["report"],
                "citation_issues": state.get("citation_issues", []),
            }
        )
        review = ReviewDecision.model_validate(decision)
        return {"review": review.model_dump()}

    def finalize(state: AgentState) -> dict:
        verdict = state["report"]["verdict"]
        review = state.get("review")
        if verdict == "VIOLATION":
            status = "CONFIRMED_VIOLATION" if review and review["approved"] else "REJECTED_BY_REVIEWER"
        elif verdict == "COMPLIANT":
            status = "CLOSED_COMPLIANT"
        else:
            status = "ESCALATED_NEEDS_REVIEW"
        return {"final_status": status}

    g = StateGraph(AgentState)
    g.add_node("investigate", investigate)
    g.add_node("tools", tools)
    g.add_node("report", report)
    g.add_node("validate_citations", validate_citations)
    g.add_node("human_review", human_review)
    g.add_node("finalize", finalize)
    g.add_edge(START, "investigate")
    g.add_conditional_edges("investigate", route_after_investigate, ["tools", "report"])
    g.add_edge("tools", "investigate")
    g.add_edge("report", "validate_citations")
    g.add_conditional_edges("validate_citations", route_after_validation, ["human_review", "finalize"])
    g.add_edge("human_review", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())
