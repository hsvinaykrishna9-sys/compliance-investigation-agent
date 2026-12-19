"""The agent's three tools: policy search (FAISS), read-only SQL, and a calculator."""
from __future__ import annotations

import ast
import json
import operator
import sqlite3

from langchain_core.tools import tool

from .config import get_settings
from .retriever import get_index

MAX_ROWS = 50


@tool
def search_policy(query: str) -> str:
    """Search the company policy PDFs (travel & expense, procurement, gifts & entertainment,
    corporate card) and return the most relevant clauses. Each result has clause_id,
    source (PDF file), page, and text. Cite clause_id, source and page for every rule you use."""
    s = get_settings()
    hits = get_index(s).search(query, k=s.top_k)
    return json.dumps([h.to_dict() for h in hits])


@tool
def sql_query(sql: str) -> str:
    """Run one read-only SQL SELECT on the transactions database (SQLite).
    Tables: employees(id, name, grade, department, title, manager_id);
    vendors(id, name, on_approved_list, related_employee_id, relation_note);
    transactions(id, employee_id, expense_date, submitted_date, merchant, vendor_id, category,
    city, amount_inr, receipt_attached, description, is_travel_day, nights, flight_hours,
    cabin_class, distance_km, attendees, attendee_count, business_purpose, manager_approved,
    pre_approved, vp_approved, approver_id, payment_method, po_number, quote_count, it_approved).
    Boolean columns use 1/0. Returns rows as JSON (max 50)."""
    try:
        rows = run_readonly_sql(sql)
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    except sqlite3.Error as exc:
        return json.dumps({"error": f"SQL error: {exc}"})
    return json.dumps(rows, default=str)


def run_readonly_sql(sql: str) -> list[dict]:
    statement = sql.strip().rstrip(";").strip()
    if ";" in statement:
        raise ValueError("Only one statement is allowed.")
    if not statement.lower().startswith(("select", "with")):
        raise ValueError("Only SELECT queries are allowed.")
    db = get_settings().db_path
    # mode=ro makes SQLite itself refuse any write, even if a query slips past the checks above.
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        cur = con.execute(statement)
        return [dict(r) for r in cur.fetchmany(MAX_ROWS)]
    finally:
        con.close()


_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"min": min, "max": max, "round": round, "abs": abs, "sum": lambda *a: sum(a)}


def safe_eval(expression: str) -> float:
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            if isinstance(node.op, ast.Pow) and abs(ev(node.right)) > 10:
                raise ValueError("Exponent too large.")
            return _BIN_OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError(f"Unsupported expression element: {ast.dump(node)[:60]}")

    return ev(ast.parse(expression, mode="eval"))


@tool
def calculator(expression: str) -> str:
    """Evaluate an arithmetic expression for limits and totals, e.g. '10500 / 3' or
    '140 * 12' or 'max(0, 2100 - 1500)'. Supports + - * / // % ** min max round abs sum."""
    try:
        return json.dumps({"expression": expression, "result": safe_eval(expression)})
    except (ValueError, SyntaxError, ZeroDivisionError, TypeError) as exc:
        return json.dumps({"error": str(exc)})


TOOLS = [search_policy, sql_query, calculator]
