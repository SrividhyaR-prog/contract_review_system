# Architecture & Design Decisions

This document explains *why* the prototype is shaped the way it is. It is
deliberately written as a set of decisions and the trade-offs behind each
one — the practical judgment the brief asks for is in the rejections, not
just the picks.

---

## 1. Multi-agent decomposition

**Decision.** One *Orchestrator* (super-agent) coordinates five
*Specialist sub-agents* — each owning a clause family — and one
*Reviewer/Critic*.

**Alternatives considered.**

| Topology | Why rejected for this task |
|----------|----------------------------|
| **Single mega-prompt** ("extract all clauses in one call") | Lower precision: a single prompt has to juggle all clause definitions; LLM attention degrades; one bad extraction poisons the whole JSON. Also harder to evaluate per-clause. |
| **One agent per clause type** (8+ agents) | Diminishing returns. Liability + indemnification share legal context; governing law + dispute resolution share jurisdictional context. Grouping by *legal subject matter* gives better prompts without inflating call count. |
| **Pure ReAct / tool-calling** | Adds nondeterminism and latency for a fixed clause taxonomy. We use ReAct only inside the optional Deep Agent supervisor path. |

**Why this works.** Each specialist has a tight prompt, a small keyword
filter, and a regex fallback that is easy to reason about. The reviewer
provides a global view that no specialist has — coverage and grounding.

---

## 2. Deep Agents — optional, not the hot path

**Decision.** The deterministic orchestrator is the production hot path.
The Deep Agent planning supervisor is wired up as an opt-in
(`USE_DEEP_AGENT_SUPERVISOR=true` or `--supervisor`).

**Why.** This mirrors the lesson from
`magi-mvp-compliance-deepagent`: a planner adds latency and cost for a
*fixed* taxonomy and rarely changes the answer. Deep Agents shines when:

* The user's request is free-form natural language ("Tell me whether this
  contract is risky to sign").
* Sub-agents need to be selected dynamically based on intermediate findings.
* Long-horizon reasoning benefits from the planner's virtual filesystem.

For canonical clause extraction, none of those apply, so the planner sits
behind a flag. The hooks are nonetheless real: `extract_clauses` is
exposed as a `@tool` to a `create_deep_agent(...)` instance, and the
deterministic pipeline does the actual work — the planner just decides
*when* to invoke it.

---

## 3. Hybrid extraction (regex + LLM)

**Decision.** Every specialist tries the LLM first; if the LLM is
unavailable, errors, or returns nothing, the specialist falls back to a
clause-family-specific regex.

**Why.**

* **Boilerplate is regex-tractable.** "This Agreement shall be governed
  by..." has high lexical regularity. Regex hits it in microseconds with
  no token spend.
* **LLM is the recall net.** Non-standard wording, paraphrased clauses, or
  clauses scattered across multiple sections are where the LLM earns its
  cost.
* **Fallback enables offline demos and CI.** The repo's tests can run in
  `LLM_PROVIDER=fallback` mode without any external dependency.
* **Confidence calibration.** Regex matches are scored 0.6, LLM matches
  default to 0.7 and gain a grounded-evidence bonus. This is *not* a
  calibrated probability — it's a triage signal — and that's documented in
  the README's limitations.

**Trade-off.** Maintaining regex patterns is technical debt. The mitigation
is that they are tiny (one per clause family) and only run when the LLM
fails — so a drift in clause language hurts recall, not precision.

---

## 4. Grounding via evidence spans

**Decision.** Every `ClauseExtraction` carries an `EvidenceSpan` with
character offsets back into the source document. The reviewer verifies the
span actually contains the extracted snippet (whitespace-tolerant).

**Why.** Hallucinated clauses are the highest-impact failure mode for
contract review — a fabricated termination notice period could cost a
client a renewal cycle. Grounding makes hallucination *detectable* and
*auditable*. Lawyers can click through to the exact paragraph.

This is cheaper than re-running the LLM as a critic; we still leave a
`review_with_llm` extension point in `agents/reviewer_agent.py` for cases
where a second LLM opinion is required (e.g. risk classification).

---

## 5. LangChain choices

| Feature used | Why |
|--------------|-----|
| `with_structured_output(...)` | Skips brittle JSON-from-prose parsing. Pydantic schema is the contract. |
| `ChatPromptTemplate` | Deterministic prompt composition; trivial to swap providers. |
| `BaseChatModel` abstraction | One agent class, two providers (`langchain-google-genai`, `langchain-openai`). The provider switch is one env var. |
| `langchain_core.tools.tool` decorator | Used only inside the Deep Agent supervisor — keeps the deterministic path zero-LangChain-runtime when no LLM is configured. |

**What we did not use and why.**

* **LangGraph.** For a 1-shot extraction with parallel fan-out and a
  single reviewer pass, a `ThreadPoolExecutor` is simpler, faster to read,
  and easier to debug. LangGraph earns its complexity when there are
  cycles, persistence, or human-in-the-loop checkpoints — neither applies
  here.
* **Vector retrieval.** A single contract fits comfortably in context. We
  use a regex-based section segmenter to focus prompts; a vector index
  would be over-engineering and add a runtime dependency.
* **Output parsers / `JsonOutputParser`.** Superseded by
  `with_structured_output`, which is provider-aware and more robust.

---

## 6. Concurrency model

Specialists are stateless and read-only with respect to the contract, so
the orchestrator runs them in a `ThreadPoolExecutor`. With a real LLM
provider this halves wall-clock time on the demo contract; in fallback
mode it is essentially free. Setting `PARALLEL_AGENTS=false` falls back to
sequential execution for easier debugging.

The shared LLM instance is reused across specialists (one network client
pool, lower TLS overhead).

---

## 7. Failure modes & graceful degradation

| Failure | Behaviour |
|---------|-----------|
| LLM API key missing | Falls back to regex extraction; `extraction_mode = "fallback"`. |
| LLM call raises | Specialist logs warning, falls back to regex for that agent only. |
| Specialist crashes | Orchestrator records the error in `AgentReport.error`; other agents continue. |
| Regex returns no match | Reviewer reports a `warning` finding ("Missing — no specialist returned this clause."). |
| LLM hallucinates a clause that isn't in source | `verify_span` fails; reviewer raises `error` severity finding and `grounded=False`. |
| Document has no numbered headings | Segmenter falls back to a single synthetic section; LLM still works, regex degrades to whole-document match. |

The system never silently ships a bad clause. Either the reviewer flags
it, or the extraction is omitted.

---

## 8. What I would add for production

1. **FastAPI service** with a `POST /review` endpoint, `X-Correlation-ID`,
   and bearer-token auth — same shape as
   `magi-mvp-compliance-deepagent/super_agent/main.py`.
2. **GCS / S3 ingestion** for contracts at rest, plus a Cloud SQL table
   storing `ExtractionResult` for audit and downstream analytics.
3. **Calibration**: gold dataset of N=200 contracts with hand-labelled
   clause spans; calibrate confidence + per-clause precision/recall;
   regression tests in CI.
4. **Risk scoring**: a thin agent that *reasons over* the extracted
   clauses (e.g. "liability cap below 1× annual fees → flag"). Cleanly
   layered on top of the extraction output without touching the
   specialists.
5. **Human-in-the-loop**: an approval queue for `confidence < 0.5` or
   `grounded = false`. LangGraph becomes useful here — we'd add a
   checkpoint after the reviewer.
6. **Multi-language**: provider switch already abstracts the LLM; would
   add a language detector to pick locale-specific regex patterns.

---

## 9. File-by-file map

| File | Responsibility |
|------|----------------|
| `config.py` | Env-driven `Settings`, LLM provider switch, logging setup. |
| `schemas.py` | Pydantic models for clauses, evidence spans, agent reports, the final `ExtractionResult`. |
| `tools/document_loader.py` | Format-tolerant loader (`.txt`/`.pdf`/`.docx`). |
| `tools/section_segmenter.py` | Numbered-heading splitter + keyword filter. |
| `tools/evidence.py` | Build + verify `EvidenceSpan` (whitespace-tolerant). |
| `agents/base.py` | LLM factory + `SpecialistAgent` base class implementing the hybrid pipeline. |
| `agents/financial_agent.py` | Payment terms specialist. |
| `agents/term_agent.py` | Term & termination specialist. |
| `agents/confidentiality_agent.py` | Confidentiality specialist. |
| `agents/legal_risk_agent.py` | Limitation of liability + indemnification. |
| `agents/governing_law_agent.py` | Governing law + dispute resolution. |
| `agents/reviewer_agent.py` | Merge/de-dup, grounding, coverage. |
| `agents/orchestrator.py` | Deterministic hot path + optional Deep Agent supervisor. |
| `run.py` | CLI entry point. |
