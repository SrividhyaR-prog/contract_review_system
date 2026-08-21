"""Command-line entry point for the contract review prototype.

Usage:
    python run.py samples/master_services_agreement.txt
    python run.py samples/master_services_agreement.txt --out extracted_clauses.json
    python run.py samples/master_services_agreement.txt --supervisor

The output is a compact JSON document with the canonical clause map,
average confidence, and the reviewer report. The full per-agent trace is
available on the in-memory ``ExtractionResult`` if you import the function
programmatically.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from agents.orchestrator import review_contract, review_contract_with_supervisor
from config import SETTINGS
from schemas import DEFAULT_TARGET_CLAUSES

log = logging.getLogger("contract_review")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI-driven contract clause extractor")
    parser.add_argument("contract", help="Path to a .txt / .pdf / .docx contract")
    parser.add_argument(
        "--out",
        default="extracted_clauses.json",
        help="Where to write the compact JSON result (default: extracted_clauses.json)",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include full agent trace + evidence spans in the output JSON",
    )
    parser.add_argument(
        "--supervisor",
        action="store_true",
        help="Force the Deep Agent planning supervisor (requires an LLM key)",
    )
    args = parser.parse_args(argv)

    contract_path = Path(args.contract)
    if not contract_path.exists():
        log.error("Contract not found: %s", contract_path)
        return 2

    log.info(
        "Provider=%s  llm_enabled=%s  parallel=%s  supervisor=%s",
        SETTINGS.llm_provider,
        SETTINGS.llm_enabled,
        SETTINGS.parallel_agents,
        args.supervisor or SETTINGS.use_deep_agent_supervisor,
    )

    use_supervisor = args.supervisor or SETTINGS.use_deep_agent_supervisor
    if use_supervisor and SETTINGS.llm_enabled:
        result = review_contract_with_supervisor(str(contract_path))
    else:
        result = review_contract(str(contract_path))

    payload = (
        result.model_dump(mode="json") if args.full else result.to_compact_dict()
    )

    out_path = Path(args.out)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(json.dumps(result.to_compact_dict(), indent=2))
    log.info(
        "Wrote %s — coverage=%.2f grounded=%s targets=%d/%d",
        out_path,
        result.review.coverage if result.review else 0,
        result.review.grounded if result.review else False,
        len(result.clauses),
        len(DEFAULT_TARGET_CLAUSES),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
