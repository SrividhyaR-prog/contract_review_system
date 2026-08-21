"""Orchestrator (super-agent).

Two execution modes are supported:

* **Deterministic hot path (default)** — segments the contract once, fans out
  the specialists in parallel, calls the reviewer, and assembles the
  ``ExtractionResult``. This is fast, cheap, and easy to reason about — the
  same pattern your ``magi-mvp-compliance-deepagent`` super agent uses.

* **Deep Agent supervisor (optional, ``USE_DEEP_AGENT_SUPERVISOR=true``)** —
  wraps the deterministic pipeline as a tool exposed to a planning supervisor
  built with the ``deepagents`` framework. The supervisor decides which
  specialists to invoke and writes intermediate notes to its virtual
  filesystem. We keep this path optional because for a fixed clause taxonomy
  the planner adds latency without changing the answer; it is most useful
  when the user supplies free-form natural-language instructions.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional

from agents.base import SpecialistAgent, get_llm
from agents.confidentiality_agent import ConfidentialityAgent
from agents.financial_agent import FinancialAgent
from agents.governing_law_agent import GoverningLawAgent
from agents.legal_risk_agent import LegalRiskAgent
from agents.reviewer_agent import merge_extractions, review
from agents.term_agent import TermAgent
from config import SETTINGS
from schemas import (
    DEFAULT_TARGET_CLAUSES,
    AgentReport,
    ClauseType,
    ExtractionResult,
)
from tools.document_loader import load_document
from tools.section_segmenter import segment

log = logging.getLogger(__name__)


def build_specialists() -> List[SpecialistAgent]:
    """Construct one shared LLM instance and inject it into every specialist."""
    llm = get_llm()
    return [
        FinancialAgent(llm=llm),
        TermAgent(llm=llm),
        ConfidentialityAgent(llm=llm),
        LegalRiskAgent(llm=llm),
        GoverningLawAgent(llm=llm),
    ]


# ── Deterministic hot path ────────────────────────────────────────────────────


def review_contract(
    contract_path: str,
    target_clauses: Optional[List[ClauseType]] = None,
) -> ExtractionResult:
    targets = target_clauses or DEFAULT_TARGET_CLAUSES
    document_text = load_document(contract_path)
    sections = segment(document_text)
    log.info("Loaded contract: %d chars, %d sections.", len(document_text), len(sections))

    specialists = build_specialists()
    reports = _run_specialists(specialists, document_text, sections)

    flat_extractions = [e for r in reports for e in r.extractions]
    merged = merge_extractions(flat_extractions)
    review_report = review(document_text, merged, targets)

    overall_mode = _summarise_modes(reports)
    return ExtractionResult(
        document_name=Path(contract_path).name,
        extraction_mode=overall_mode,
        clauses=merged,
        review=review_report,
        agent_reports=reports,
    )


def _run_specialists(
    specialists: List[SpecialistAgent], document_text: str, sections
) -> List[AgentReport]:
    if not SETTINGS.parallel_agents or len(specialists) <= 1:
        return [s.run(document_text, sections) for s in specialists]

    with ThreadPoolExecutor(max_workers=len(specialists)) as ex:
        futures = {
            ex.submit(s.run, document_text, sections): s.name for s in specialists
        }
        results: List[AgentReport] = []
        for fut, name in futures.items():
            try:
                results.append(fut.result())
            except Exception as e:  # noqa: BLE001
                log.exception("[%s] crashed", name)
                results.append(AgentReport(agent_name=name, error=str(e)))
        return results


def _summarise_modes(reports: List[AgentReport]) -> str:
    modes = {
        ext.extraction_mode for r in reports for ext in r.extractions
    }
    if not modes:
        return "fallback"
    if modes == {"llm"}:
        return "llm"
    if "llm" in modes:
        return "hybrid"
    return "fallback"


# ── Optional Deep Agent supervisor ────────────────────────────────────────────


def review_contract_with_supervisor(contract_path: str) -> ExtractionResult:
    """Wrap the deterministic pipeline as a tool the deep-agent planner can call.

    This is invoked only when ``USE_DEEP_AGENT_SUPERVISOR=true`` AND a real LLM
    is configured. It demonstrates the deepagents pattern (planning + virtual
    filesystem + sub-agent dispatch) without changing the public API.
    """
    if not SETTINGS.llm_enabled:
        log.info("Deep-agent supervisor skipped — no LLM configured.")
        return review_contract(contract_path)

    try:
        from deepagents import create_deep_agent
        from langchain_core.tools import tool
    except ImportError:
        log.warning("deepagents not installed; using deterministic path.")
        return review_contract(contract_path)

    final_holder: dict = {}

    @tool
    def extract_clauses(path: str) -> str:
        """Run the deterministic specialist pipeline on the contract at ``path``."""
        result = review_contract(path)
        final_holder["result"] = result
        return result.model_dump_json(indent=2)

    instructions = (
        "You are a contract review supervisor. Use the `extract_clauses` tool "
        "exactly once on the supplied contract path, then summarise coverage "
        "and flag any low-confidence or ungrounded clauses for human review."
    )
    llm = get_llm()
    agent = create_deep_agent(
        tools=[extract_clauses],
        instructions=instructions,
        model=llm,
    )
    agent.invoke({"messages": [("user", f"Review the contract at {contract_path}.")]})

    return final_holder.get("result") or review_contract(contract_path)
