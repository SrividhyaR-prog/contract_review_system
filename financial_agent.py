"""Specialist sub-agent for financial clauses (payment, fees, late charges)."""
from __future__ import annotations

import re

from agents.base import SpecialistAgent
from schemas import ClauseType


class FinancialAgent(SpecialistAgent):
    name = "financial_agent"
    owned_clauses = (ClauseType.PAYMENT_TERMS,)
    keywords = ("payment", "fee", "fees", "invoice", "compensation", "pricing")
    regex_patterns = {
        # Capture the entire "Services and Payment" / "Fees" paragraph: from the
        # heading word "Payment" up to the next blank line.
        ClauseType.PAYMENT_TERMS: re.compile(
            r"(?P<para>(?:[^\n]*\b(?:[Pp]ayment|[Ff]ees?)\b[^\n]*\n?){1,}"
            r"(?:[^\n]*\bnet\s*\d+[^\n]*\n?)?)",
            re.MULTILINE,
        ),
    }
    llm_prompt = (
        "You are a contract analyst extracting FINANCIAL clauses. "
        "Focus on payment amount, billing cadence, payment terms (e.g. net 30), "
        "late fees, taxes. Return verbatim or near-verbatim text. Do NOT invent "
        "numbers that are not in the source. If a clause is missing, omit it."
    )
