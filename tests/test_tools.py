import json

import pytest

from app.ingest import load_policy_chunks
from app.config import get_settings
from app.tools import calculator, run_readonly_sql, safe_eval, search_policy, sql_query


def test_every_clause_is_chunked_with_page():
    chunks = load_policy_chunks(get_settings().policies_dir)
    ids = {c.clause_id for c in chunks}
    assert len(chunks) == 27
    assert {"TE-2.1", "PR-1.2", "GE-3.1", "CC-2.2"} <= ids
    te21 = next(c for c in chunks if c.clause_id == "TE-2.1")
    assert te21.source == "travel_expense_policy.pdf" and te21.page == 2


def test_search_policy_returns_citable_hits():
    hits = json.loads(search_policy.invoke({"query": "hotel nightly limit in Mumbai"}))
    assert hits[0]["clause_id"] == "TE-3.1"
    assert {"clause_id", "source", "page", "text", "score"} <= hits[0].keys()


def test_sql_lookup_reads_transactions():
    rows = run_readonly_sql("SELECT id, amount_inr FROM transactions WHERE id = 'T001'")
    assert rows == [{"id": "T001", "amount_inr": 2100.0}]


@pytest.mark.parametrize(
    "bad",
    ["DELETE FROM transactions", "SELECT 1; DROP TABLE transactions", "UPDATE employees SET grade='L6'"],
)
def test_sql_tool_refuses_writes(bad):
    assert "error" in json.loads(sql_query.invoke({"sql": bad}))


def test_calculator():
    assert safe_eval("10500 / 3") == 3500
    assert safe_eval("max(0, 2100 - 1500)") == 600
    assert json.loads(calculator.invoke({"expression": "140 * 12"}))["result"] == 1680
    assert "error" in json.loads(calculator.invoke({"expression": "__import__('os')"}))
