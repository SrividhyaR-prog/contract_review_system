# AI-Driven Contract Review System (Prototype)

A simplified, multi-agent contract clause extractor built with **LangChain**
and the **Deep Agents** framework. Given a contract document (`.txt`, `.pdf`,
or `.docx`), the system extracts a canonical set of key clauses
(payment terms, term & termination, confidentiality, limitation of liability,
governing law, and a few more) and emits a structured JSON report with a
grounded evidence span and confidence score for every extraction.

The prototype is intentionally narrow in scope but production-shaped: it
mirrors the orchestrator + sub-agent + reviewer topology used in real
LangGraph / Deep Agent compliance pipelines, including a deterministic
fallback so the demo runs **with or without** an LLM API key.

---

## Quick start

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Optional — copy and fill in if you want LLM-backed extraction.
cp .env.example .env

# Runs in deterministic fallback mode out of the box.
python run.py samples/master_services_agreement.txt
```

The CLI writes a compact JSON file (default `extracted_clauses.json`) and
prints it to stdout. Use `--full` to dump the full agent trace including
evidence spans, or `--supervisor` to force the Deep Agent planning supervisor
(requires an LLM key — see `.env.example`).

---

## What the system does

Pipeline at a glance:

```
       contract file
            │
            ▼
  ┌───────────────────┐
  │   Ingestion tool  │   load_document  +  segment (regex-based)
  └─────────┬─────────┘
            │  sections + full text
            ▼
  ┌────────────────────────────────────────────────────────────┐
  │                    Orchestrator (super-agent)               │
  │  - deterministic hot path (parallel)                        │
  │  - optional Deep Agent supervisor wrapper                   │
  └────┬───────┬──────────┬────────────┬───────────────┬───────┘
       ▼       ▼          ▼            ▼               ▼
  ┌─────────┬───────┬───────────────┬──────────────┬───────────────┐
  │financial│ term  │confidentiality│ legal_risk   │ governing_law │
  │ agent   │ agent │ agent         │ agent        │ agent         │
  └─────────┴───────┴───────────────┴──────────────┴───────────────┘
       │       │          │            │               │
       └───────┴────┬─────┴────────────┴───────────────┘
                    ▼
            ┌───────────────────┐
            │  Reviewer/Critic  │  grounding + coverage + de-dup
            └────────┬──────────┘
                     ▼
              ExtractionResult
              (clauses, review, agent_reports)
```

Every specialist follows the same hybrid recipe:

1. **Pre-filter sections** by domain keywords (cheap recall).
2. **LLM extraction** with structured output (`with_structured_output(...)`)
   using a clause-family-specific prompt.
3. **Regex fallback** if the LLM is unavailable, fails, or returns nothing.

The reviewer agent then re-reads the source text and checks that every
extraction's evidence span is real (the strongest hallucination guard for
clause extraction), measures coverage, and de-duplicates extractions when
multiple specialists return the same clause type.

---

## Repository layout

```
contract_review_system/
├── README.md                           # this file
├── ARCHITECTURE.md                     # design rationale + trade-offs
├── requirements.txt
├── .env.example
├── config.py                           # env-driven settings, LLM provider switch
├── schemas.py                          # Pydantic models (Clause, EvidenceSpan, …)
├── run.py                              # CLI entry point
├── samples/
│   └── master_services_agreement.txt   # demo contract
├── tools/
│   ├── document_loader.py              # .txt / .pdf / .docx loader
│   ├── section_segmenter.py            # numbered-heading splitter
│   └── evidence.py                     # build + verify EvidenceSpan
└── agents/
    ├── base.py                         # SpecialistAgent + LLM factory
    ├── financial_agent.py              # payment_terms
    ├── term_agent.py                   # term_termination
    ├── confidentiality_agent.py        # confidentiality
    ├── legal_risk_agent.py             # limitation_liability, indemnification
    ├── governing_law_agent.py          # governing_law, dispute_resolution
    ├── reviewer_agent.py               # grounding + coverage + de-dup
    └── orchestrator.py                 # deterministic + deep-agent supervisor
```

---

## Sample output (fallback mode, `samples/master_services_agreement.txt`)

```json
{
  "document_name": "master_services_agreement.txt",
  "extraction_mode": "fallback",
  "clauses": {
    "payment_terms": "1. SERVICES AND PAYMENT. ... net 30 days from invoice date.",
    "term_termination": "2. TERM AND TERMINATION. ... thirty (30) days after written notice.",
    "confidentiality": "3. CONFIDENTIALITY. ... five (5) years.",
    "limitation_liability": "4. LIMITATION OF LIABILITY. ... twelve (12) months preceding the claim.",
    "governing_law": "This Agreement shall be governed by and construed in accordance with the laws of the State of New York, ..."
  },
  "confidence": 0.6,
  "review": {
    "coverage": 1.0,
    "grounded": true,
    "findings": [],
    "notes": ["All target clauses were extracted."]
  }
}
```

When an LLM is configured, `extraction_mode` becomes `"llm"` (or `"hybrid"`
if some specialists fell back to regex), confidence rises, and the clauses
include LLM-authored summaries.

---

## Why this design

A short version — the long version (with alternatives considered) lives in
[`ARCHITECTURE.md`](./ARCHITECTURE.md).

| Decision | Why |
|----------|-----|
| **One specialist per clause family** | Tight, focused prompts beat a single mega-prompt for accuracy and let us swap models per agent (cheap model for boilerplate, stronger model for risk-laden clauses). |
| **Deep Agents as an *optional* supervisor, not the hot path** | The clause taxonomy is fixed, so the deterministic parallel path is faster and cheaper. The deep-agent supervisor is kept available for free-form natural-language requests. |
| **Hybrid regex + LLM extraction** | Regex is highly effective on boilerplate clauses (governing law, payment), runs offline, and is the deterministic fallback. The LLM is the recall safety net for non-standard wording. |
| **Reviewer agent re-reads source** | Grounding every extraction back to a verifiable character-offset span is the single highest-leverage hallucination guard for this task. |
| **LangChain `with_structured_output(...)`** | Pydantic-validated JSON eliminates the brittle "parse the model's prose" step and makes the agent output trivially testable. |
| **Fallback mode runs without API keys** | Lets graders / new contributors run the pipeline immediately and verify the architecture before paying any inference costs. |

---

## Extending

* **New clause type** — add it to `ClauseType` in `schemas.py`, point an
  existing specialist at it (or add a new specialist), and supply a regex
  fallback. The reviewer and orchestrator pick it up automatically.
* **New specialist** — subclass `SpecialistAgent`, register it in
  `orchestrator.build_specialists()`. Specialists are stateless, so they
  parallelise without extra work.
* **New document type** — extend `tools/document_loader.py`. The rest of the
  pipeline operates on plain text and is format-agnostic.

---

## Limitations (honest list)

* The segmenter assumes numbered headings. Free-form contracts (e.g. some
  letter agreements) collapse to a single section — the LLM path still works,
  the regex fallback degrades to first-match wins.
* Fallback mode does not produce summaries (regex-only).
* Confidence scores are heuristic, not calibrated. A real deployment would
  add a calibration set + reliability diagrams.
* No persistence layer, no API server. The hooks (`schemas.ExtractionResult`,
  `agents.orchestrator.review_contract`) are designed to drop into a FastAPI
  service identical to `magi-mvp-compliance-deepagent/super_agent/main.py`.
