"""Specialist sub-agent for liability / risk allocation clauses."""
from __future__ import annotations

import re

from agents.base import SpecialistAgent
from schemas import ClauseType


class LegalRiskAgent(SpecialistAgent):
    name = "legal_risk_agent"
    owned_clauses = (
        ClauseType.LIMITATION_LIABILITY,
        ClauseType.INDEMNIFICATION,
    )
    keywords = (
        "liability",
        "limitation of liability",
        "indemnif",
        "consequential",
        "damages",
    )
    regex_patterns = {
        ClauseType.LIMITATION_LIABILITY: re.compile(
            r"(?P<para>\d+\.\s*[Ll]imitation\s+of\s+[Ll]iability[^\n]*\n(?:.+\n?)+?)\n\s*\n",
            re.MULTILINE,
        ),
        ClauseType.INDEMNIFICATION: re.compile(
            r"(?P<para>\d+\.\s*[Ii]ndemnif[^\n]*\n(?:.+\n?)+?)\n\s*\n",
            re.MULTILINE,
        ),
    }
    llm_prompt = (
        "You are a contract analyst extracting RISK ALLOCATION clauses: "
        "limitation of liability and indemnification. Capture caps, carve-outs "
        "(willful misconduct, IP infringement, confidentiality breach), and "
        "indemnity scope. Return verbatim or near-verbatim text. Never invent "
        "caps or carve-outs that are not in the source."
    )
