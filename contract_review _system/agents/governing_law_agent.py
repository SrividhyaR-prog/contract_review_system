"""Specialist sub-agent for governing law and dispute resolution."""
from __future__ import annotations

import re

from agents.base import SpecialistAgent
from schemas import ClauseType


class GoverningLawAgent(SpecialistAgent):
    name = "governing_law_agent"
    owned_clauses = (
        ClauseType.GOVERNING_LAW,
        ClauseType.DISPUTE_RESOLUTION,
    )
    keywords = (
        "governing law",
        "jurisdiction",
        "venue",
        "arbitration",
        "dispute",
        "construed",
    )
    regex_patterns = {
        ClauseType.GOVERNING_LAW: re.compile(
            r"(?P<para>(?:[Tt]his\s+Agreement\s+shall\s+be\s+governed|"
            r"[Gg]overning\s+[Ll]aw)[^\n]+(?:\n[^\n]+){0,4}?\.)",
            re.MULTILINE,
        ),
        ClauseType.DISPUTE_RESOLUTION: re.compile(
            r"(?P<para>[Aa]ny\s+dispute[^\n]+(?:\n[^\n]+){0,5}?\.)",
            re.MULTILINE,
        ),
    }
    llm_prompt = (
        "You are a contract analyst extracting GOVERNING LAW and DISPUTE "
        "RESOLUTION clauses. Capture chosen law, venue/seat, and arbitration "
        "rules. Return verbatim or near-verbatim text. Do NOT infer a "
        "jurisdiction not stated in the source."
    )
