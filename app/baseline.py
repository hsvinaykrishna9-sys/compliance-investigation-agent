"""Plain-prompting baseline: the same model sees the flag and the transaction data,
but gets no policy retrieval and no tools. Used in the eval to show what RAG adds."""
from __future__ import annotations

import json
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from .schemas import BaselineVerdict
from .tools import run_readonly_sql

BASELINE_SYSTEM = """You are a compliance investigator at Meridian Labs, an Indian company. \
Decide whether the flagged case violates typical corporate travel & expense, procurement, \
gifts & entertainment or corporate card policy. You do not have the policy documents; use \
your general knowledge of such policies. Answer VIOLATION, COMPLIANT or NEEDS_REVIEW."""


def case_facts(case: dict[str, Any]) -> dict[str, Any]:
    ids = ",".join(f"'{t}'" for t in case["txn_ids"])
    txns = run_readonly_sql(f"SELECT * FROM transactions WHERE id IN ({ids})")
    emp_ids = ",".join(sorted({f"'{t['employee_id']}'" for t in txns}))
    vendor_ids = ",".join(sorted({f"'{t['vendor_id']}'" for t in txns if t.get("vendor_id")}))
    return {
        "transactions": txns,
        "employees": run_readonly_sql(f"SELECT * FROM employees WHERE id IN ({emp_ids})") if emp_ids else [],
        "vendors": run_readonly_sql(f"SELECT * FROM vendors WHERE id IN ({vendor_ids})") if vendor_ids else [],
    }


def run_baseline(llm: BaseChatModel, case: dict[str, Any]) -> BaselineVerdict:
    prompt = (
        f"Case {case['case_id']}\nFlag: {case['flag']}\n"
        f"Data:\n{json.dumps(case_facts(case), indent=1, default=str)}"
    )
    result = llm.with_structured_output(BaselineVerdict).invoke(
        [SystemMessage(BASELINE_SYSTEM), HumanMessage(prompt)]
    )
    return result if isinstance(result, BaselineVerdict) else BaselineVerdict.model_validate(result)
