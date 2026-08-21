"""Helpers for building and validating ``EvidenceSpan`` objects.

Grounding (every extraction must point back to source text) is the single most
effective hallucination guard for clause extraction, so we centralise the logic.
"""
from __future__ import annotations

import re
from typing import Optional

from schemas import EvidenceSpan
from tools.section_segmenter import Section


def build_span(section: Section, snippet: str) -> Optional[EvidenceSpan]:
    """Return an EvidenceSpan locating ``snippet`` within ``section``.

    The match is whitespace-tolerant: collapsed whitespace is compared so that
    LLMs that lightly normalise quoted text still pass grounding.
    """
    if not snippet:
        return None

    norm_snippet = _collapse_ws(snippet)
    norm_section = _collapse_ws(section.text)

    pos = norm_section.find(norm_snippet)
    if pos < 0:
        # Try a looser match on the first ~100 chars of the snippet — useful when
        # the LLM truncates or trails off.
        head = norm_snippet[:100]
        pos = norm_section.find(head) if head else -1
        if pos < 0:
            return None

    # Map the normalised offset back to the raw section text by walking forward.
    raw_offset = _map_norm_to_raw_offset(section.text, pos)
    if raw_offset is None:
        return None

    char_start = section.char_start + raw_offset
    char_end = char_start + len(snippet)
    return EvidenceSpan(
        section_title=section.heading,
        char_start=char_start,
        char_end=min(char_end, section.char_end),
        snippet=snippet,
    )


def verify_span(document_text: str, span: EvidenceSpan) -> bool:
    """Return True when ``span.snippet`` (whitespace-tolerant) appears in source."""
    if span.char_start >= len(document_text):
        return False
    window = document_text[
        max(0, span.char_start - 5) : min(len(document_text), span.char_end + 5)
    ]
    return _collapse_ws(span.snippet) in _collapse_ws(window) or (
        _collapse_ws(span.snippet) in _collapse_ws(document_text)
    )


_WS_RE = re.compile(r"\s+")


def _collapse_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _map_norm_to_raw_offset(raw: str, norm_pos: int) -> Optional[int]:
    """Walk ``raw`` collapsing whitespace until the normalised cursor reaches
    ``norm_pos`` and return the raw-text offset. ``None`` on overrun."""
    norm_cursor = 0
    in_ws = False
    for i, ch in enumerate(raw):
        if ch.isspace():
            if not in_ws:
                if norm_cursor == norm_pos:
                    return i
                norm_cursor += 1
                in_ws = True
        else:
            if norm_cursor == norm_pos:
                return i
            norm_cursor += 1
            in_ws = False
    return None
