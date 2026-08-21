"""Specialist sub-agent for term & termination clauses."""
from __future__ import annotations

import re

from agents.base import SpecialistAgent
from schemas import ClauseType


class TermAgent(SpecialistAgent):
    name = "term_agent"
    owned_clauses = (ClauseType.TERM_TERMINATION,)
    keywords = ("term", "termination", "renewal", "expir", "notice")
    regex_patterns = {
        # "Term and Termination" section paragraph — heading + body until blank line.
        ClauseType.TERM_TERMINATION: re.compile(
            r"(?P<para>\d+\.\s*[Tt]erm[^\n]*\n(?:.+\n?)+?)\n\s*\n",
            re.MULTILINE,
        ),
    }
    llm_prompt = (
        "You are a contract analyst extracting TERM & TERMINATION clauses. "
        "Focus on initial term, renewal, termination for cause, termination for "
        "convenience, and notice periods. Return verbatim or near-verbatim text. "
        "Do NOT invent dates or notice periods. If a clause is missing, omit it."
    )
