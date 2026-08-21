"""Shared building blocks for specialist sub-agents.

Each specialist is responsible for a clause family. Concrete subclasses
provide:

* ``name`` — a short identifier used in logs and reports.
* ``owned_clauses`` — the canonical clause types this agent extracts.
* ``keywords`` — keywords used to pre-filter sections (cheap recall).
* ``regex_patterns`` — deterministic fallback when no LLM is available.
* ``llm_prompt`` — instructions for the LLM extraction call.

The base class encapsulates the hybrid pipeline:

    1. Pre-filter the segmented sections using ``keywords``.
    2. If the LLM is enabled, ask it to extract structured clauses from the
       candidate sections (Pydantic-validated output).
    3. Otherwise (or on LLM failure) fall back to ``regex_patterns``.

This shape is identical to your ``magi-mvp-compliance-deepagent`` sub-agents:
prefetch -> LLM verify -> structured output, with a deterministic safety net.
"""
from __future__ import annotations

import logging
from abc import ABC
from typing import Dict, List, Optional, Pattern, Tuple

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from config import SETTINGS
from schemas import (
    AgentReport,
    ClauseExtraction,
    ClauseType,
    EvidenceSpan,
)
from tools.evidence import build_span
from tools.section_segmenter import Section, find_sections_by_keywords

log = logging.getLogger(__name__)


# ── LLM factory ───────────────────────────────────────────────────────────────


def get_llm() -> Optional[BaseChatModel]:
    """Return a LangChain chat model based on env config, or None for fallback."""
    if not SETTINGS.llm_enabled:
        return None
    try:
        if SETTINGS.llm_provider == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=SETTINGS.gemini_model,
                temperature=0.1,
                google_api_key=SETTINGS.google_api_key,
            )
        if SETTINGS.llm_provider == "openai":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=SETTINGS.openai_model,
                temperature=0.1,
                api_key=SETTINGS.openai_api_key,
            )
    except Exception as e:  # noqa: BLE001
        log.warning("LLM init failed (%s); falling back to regex-only extraction.", e)
        return None
    return None


# ── Structured-output schema for the LLM call ─────────────────────────────────


class _LLMExtraction(BaseModel):
    clause_type: str = Field(description="snake_case clause name")
    text: str = Field(description="verbatim or near-verbatim clause text")
    summary: str = Field(default="", description="one sentence plain-english summary")
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class _LLMResponse(BaseModel):
    extractions: List[_LLMExtraction] = Field(default_factory=list)


# ── Specialist base class ─────────────────────────────────────────────────────


class SpecialistAgent(ABC):
    name: str = "specialist"
    owned_clauses: Tuple[ClauseType, ...] = ()
    keywords: Tuple[str, ...] = ()
    regex_patterns: Dict[ClauseType, Pattern[str]] = {}
    llm_prompt: str = ""

    def __init__(self, llm: Optional[BaseChatModel] = None) -> None:
        self._llm = llm

    # Public API the orchestrator calls.
    def run(self, document_text: str, sections: List[Section]) -> AgentReport:
        candidate_sections = find_sections_by_keywords(sections, list(self.keywords))
        if not candidate_sections:
            candidate_sections = sections  # widen — better recall on short docs

        if self._llm is not None:
            try:
                extractions = self._extract_with_llm(candidate_sections)
                if extractions:
                    return AgentReport(
                        agent_name=self.name,
                        extractions=extractions,
                        notes=[f"llm:{SETTINGS.llm_provider}"],
                    )
                log.info("[%s] LLM returned no extractions; using regex fallback.", self.name)
            except Exception as e:  # noqa: BLE001
                log.warning("[%s] LLM extraction failed: %s", self.name, e)

        return AgentReport(
            agent_name=self.name,
            extractions=self._extract_with_regex(candidate_sections),
            notes=["regex_fallback"],
        )

    # ── LLM path ──────────────────────────────────────────────────────────────

    def _extract_with_llm(
        self, candidate_sections: List[Section]
    ) -> List[ClauseExtraction]:
        if not self._llm or not self.llm_prompt:
            return []

        joined = "\n\n".join(
            f"[Section {s.heading}]\n{s.text}" for s in candidate_sections
        )
        targets = ", ".join(c.value for c in self.owned_clauses)

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", self.llm_prompt),
                (
                    "human",
                    "Target clause types: {targets}\n\n"
                    "Candidate sections:\n{sections}\n\n"
                    "Return ONLY clauses you can ground in the text above. "
                    "Use verbatim text where possible.",
                ),
            ]
        )
        structured_llm = self._llm.with_structured_output(_LLMResponse)
        chain = prompt | structured_llm
        response: _LLMResponse = chain.invoke({"targets": targets, "sections": joined})

        results: List[ClauseExtraction] = []
        for ext in response.extractions:
            try:
                ctype = ClauseType(ext.clause_type)
            except ValueError:
                continue
            if ctype not in self.owned_clauses:
                continue
            evidence = self._locate_evidence(ext.text, candidate_sections)
            results.append(
                ClauseExtraction(
                    clause_type=ctype,
                    text=ext.text.strip(),
                    summary=ext.summary or None,
                    evidence=evidence,
                    confidence=ext.confidence if evidence else min(ext.confidence, 0.5),
                    source_agent=self.name,
                    extraction_mode="llm" if evidence else "hybrid",
                )
            )
        return results

    @staticmethod
    def _locate_evidence(
        snippet: str, candidate_sections: List[Section]
    ) -> Optional[EvidenceSpan]:
        for s in candidate_sections:
            span = build_span(s, snippet)
            if span:
                return span
        return None

    # ── Regex fallback path ───────────────────────────────────────────────────

    def _extract_with_regex(
        self, candidate_sections: List[Section]
    ) -> List[ClauseExtraction]:
        results: List[ClauseExtraction] = []
        for ctype, pattern in self.regex_patterns.items():
            if ctype not in self.owned_clauses:
                continue
            for section in candidate_sections:
                m = pattern.search(section.text)
                if not m:
                    continue
                snippet = m.group(0).strip()
                evidence = build_span(section, snippet)
                results.append(
                    ClauseExtraction(
                        clause_type=ctype,
                        text=snippet,
                        evidence=evidence,
                        confidence=0.6 if evidence else 0.4,
                        source_agent=self.name,
                        extraction_mode="regex_fallback",
                    )
                )
                break  # one match per clause type per agent is enough for a triage
        return results
