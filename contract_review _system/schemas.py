"""Pydantic schemas shared across all agents.

The data model is intentionally small and stable: every specialist returns a
``ClauseExtraction`` keyed by a canonical ``ClauseType``, and the orchestrator
merges them into a single ``ExtractionResult``.

Keeping the contract narrow (rather than bespoke schemas per specialist) is a
deliberate trade-off: it makes the critic agent simple to write and lets us
swap or add specialists without changing the public output shape.
"""
from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class ClauseType(str, Enum):
    PAYMENT_TERMS = "payment_terms"
    TERM_TERMINATION = "term_termination"
    CONFIDENTIALITY = "confidentiality"
    LIMITATION_LIABILITY = "limitation_liability"
    INDEMNIFICATION = "indemnification"
    INTELLECTUAL_PROPERTY = "intellectual_property"
    GOVERNING_LAW = "governing_law"
    DISPUTE_RESOLUTION = "dispute_resolution"


# Default target set for the prototype demo. Specialists own subsets of this.
DEFAULT_TARGET_CLAUSES: List[ClauseType] = [
    ClauseType.PAYMENT_TERMS,
    ClauseType.TERM_TERMINATION,
    ClauseType.CONFIDENTIALITY,
    ClauseType.LIMITATION_LIABILITY,
    ClauseType.GOVERNING_LAW,
]


class EvidenceSpan(BaseModel):
    """A pointer back into the source document for grounding/audit."""

    section_title: Optional[str] = None
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    snippet: str

    @field_validator("char_end")
    @classmethod
    def _end_after_start(cls, v: int, info):
        start = info.data.get("char_start", 0)
        if v < start:
            raise ValueError("char_end must be >= char_start")
        return v


class ClauseExtraction(BaseModel):
    clause_type: ClauseType
    text: str = Field(description="Verbatim or near-verbatim clause text")
    summary: Optional[str] = Field(
        default=None, description="One-sentence plain-English summary"
    )
    evidence: Optional[EvidenceSpan] = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    source_agent: str = "unknown"
    extraction_mode: str = Field(
        default="llm", description="One of: llm | regex_fallback | hybrid"
    )


class AgentReport(BaseModel):
    """What every specialist sub-agent returns to the orchestrator."""

    agent_name: str
    extractions: List[ClauseExtraction] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class ReviewerFinding(BaseModel):
    clause_type: ClauseType
    issue: str
    severity: str = Field(description="info | warning | error")


class ReviewReport(BaseModel):
    coverage: float = Field(
        ge=0.0, le=1.0,
        description="Fraction of target clauses with a confident extraction",
    )
    grounded: bool = Field(
        description="True when every extraction's evidence span exists in source",
    )
    findings: List[ReviewerFinding] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    """Final output assembled by the orchestrator."""

    document_name: str
    extraction_mode: str = Field(
        description="overall mode: llm | hybrid | fallback",
    )
    clauses: Dict[ClauseType, ClauseExtraction] = Field(default_factory=dict)
    review: Optional[ReviewReport] = None
    agent_reports: List[AgentReport] = Field(default_factory=list)

    def to_compact_dict(self) -> dict:
        """Compact rendering used by the CLI/JSON output (and grading)."""
        return {
            "document_name": self.document_name,
            "extraction_mode": self.extraction_mode,
            "clauses": {
                k.value: v.text for k, v in self.clauses.items()
            },
            "confidence": (
                round(
                    sum(c.confidence for c in self.clauses.values())
                    / max(len(self.clauses), 1),
                    3,
                )
            ),
            "review": (
                self.review.model_dump(mode="json") if self.review else None
            ),
        }
