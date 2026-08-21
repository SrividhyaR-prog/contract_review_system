"""Reviewer / critic agent.

Responsibilities:

1. **Grounding** — every extraction must be locatable in the source document.
   This is the strongest hallucination guard for clause extraction and is
   cheaper than re-running the LLM.
2. **Coverage** — fraction of target clauses that were actually extracted with
   acceptable confidence.
3. **De-duplication** — when two specialists extract the same clause type,
   prefer the higher-confidence, evidence-grounded one.

The reviewer is intentionally rule-based by default. An optional LLM critique
layer can be added later (commented in the docstring of ``review_with_llm``).
"""
from __future__ import annotations

import logging
from typing import Dict, List

from schemas import (
    ClauseExtraction,
    ClauseType,
    ReviewerFinding,
    ReviewReport,
)
from tools.evidence import verify_span

log = logging.getLogger(__name__)


def merge_extractions(
    extractions: List[ClauseExtraction],
) -> Dict[ClauseType, ClauseExtraction]:
    """Pick the best extraction per clause type.

    Preference order: grounded evidence > higher confidence > longer text.
    """
    best: Dict[ClauseType, ClauseExtraction] = {}
    for ext in extractions:
        current = best.get(ext.clause_type)
        if current is None:
            best[ext.clause_type] = ext
            continue
        if _score(ext) > _score(current):
            best[ext.clause_type] = ext
    return best


def _score(ext: ClauseExtraction) -> float:
    grounded_bonus = 0.5 if ext.evidence is not None else 0.0
    return ext.confidence + grounded_bonus + min(len(ext.text) / 1000, 0.2)


def review(
    document_text: str,
    clauses: Dict[ClauseType, ClauseExtraction],
    target_clauses: List[ClauseType],
) -> ReviewReport:
    findings: List[ReviewerFinding] = []
    notes: List[str] = []
    grounded = True

    for ctype in target_clauses:
        ext = clauses.get(ctype)
        if ext is None:
            findings.append(
                ReviewerFinding(
                    clause_type=ctype,
                    issue="Missing — no specialist returned this clause.",
                    severity="warning",
                )
            )
            continue

        if ext.evidence is None:
            grounded = False
            findings.append(
                ReviewerFinding(
                    clause_type=ctype,
                    issue="No evidence span — extraction not grounded in source.",
                    severity="error",
                )
            )
        elif not verify_span(document_text, ext.evidence):
            grounded = False
            findings.append(
                ReviewerFinding(
                    clause_type=ctype,
                    issue="Evidence span does not match source text (possible hallucination).",
                    severity="error",
                )
            )
        elif ext.confidence < 0.5:
            findings.append(
                ReviewerFinding(
                    clause_type=ctype,
                    issue=f"Low confidence ({ext.confidence:.2f}); recommend human review.",
                    severity="warning",
                )
            )

    found = sum(1 for c in target_clauses if c in clauses)
    coverage = found / max(len(target_clauses), 1)

    if coverage == 1.0:
        notes.append("All target clauses were extracted.")
    elif coverage >= 0.6:
        notes.append("Coverage acceptable for first-pass triage.")
    else:
        notes.append("Coverage low — escalate to a human reviewer.")

    return ReviewReport(
        coverage=round(coverage, 3),
        grounded=grounded,
        findings=findings,
        notes=notes,
    )
