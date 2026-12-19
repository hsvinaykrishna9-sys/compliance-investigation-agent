"""Structured output models for the investigation report."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["VIOLATION", "COMPLIANT", "NEEDS_REVIEW"]


class Citation(BaseModel):
    clause_id: str = Field(description="Policy clause id, e.g. TE-2.1")
    source: str = Field(description="Policy PDF file name")
    page: int = Field(description="1-based page number in the PDF")


class Finding(BaseModel):
    clause_id: str = Field(description="Clause that was checked")
    status: Literal["violated", "satisfied", "not_applicable"]
    evidence: str = Field(description="Facts from the transaction data and any calculation that support the status")
    citation: Citation


class InvestigationReport(BaseModel):
    case_id: str
    verdict: Verdict
    violated_clauses: list[str] = Field(default_factory=list, description="Clause ids that were violated")
    findings: list[Finding] = Field(default_factory=list)
    summary: str = Field(description="Two or three sentences a reviewer can read quickly")
    confidence: float = Field(ge=0.0, le=1.0, description="0 to 1")


class BaselineVerdict(BaseModel):
    """Output of the plain-prompting baseline (no retrieval, no tools)."""

    verdict: Verdict
    violated_clauses: list[str] = Field(default_factory=list)
    reasoning: str


class ReviewDecision(BaseModel):
    approved: bool
    reviewer: str
    note: str = ""
