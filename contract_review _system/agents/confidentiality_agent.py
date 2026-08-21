"""Specialist sub-agent for confidentiality / NDA clauses."""
from __future__ import annotations

import re

from agents.base import SpecialistAgent
from schemas import ClauseType


class ConfidentialityAgent(SpecialistAgent):
    name = "confidentiality_agent"
    owned_clauses = (ClauseType.CONFIDENTIALITY,)
    keywords = ("confidential", "non-disclosure", "nda", "proprietary")
    regex_patterns = {
        ClauseType.CONFIDENTIALITY: re.compile(
            r"(?P<para>\d+\.\s*[Cc]onfidentiality[^\n]*\n(?:.+\n?)+?)\n\s*\n",
            re.MULTILINE,
        ),
    }
    llm_prompt = (
        "You are a contract analyst extracting CONFIDENTIALITY clauses. "
        "Focus on what counts as confidential information, the standard of care, "
        "permitted use, and survival period. Return verbatim or near-verbatim text. "
        "If the clause is missing, omit it — do NOT fabricate."
    )
