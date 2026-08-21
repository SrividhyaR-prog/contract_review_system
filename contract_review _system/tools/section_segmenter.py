"""Heuristic section segmenter.

Most commercial contracts use numbered headings (``1. SERVICES``,
``2.1 Payment``...). A simple regex-based segmenter recovers ~90% of these
without paying an LLM. The segmenter returns ``Section`` objects with absolute
character offsets so downstream agents can produce verifiable evidence spans.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List


_HEADING_RE = re.compile(
    # Matches "1.", "1.1", "12.3.4" optionally followed by a title in caps or
    # title case, possibly followed by a period.
    r"^\s*(?P<num>\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(?P<title>[A-Z][^\n]{2,100})$",
    re.MULTILINE,
)


@dataclass
class Section:
    number: str
    title: str
    char_start: int
    char_end: int
    text: str

    @property
    def heading(self) -> str:
        return f"{self.number}. {self.title}".strip()


def segment(document_text: str) -> List[Section]:
    """Split ``document_text`` into numbered sections.

    Falls back to a single synthetic section covering the full document when
    no headings are found (very short letter contracts, MoUs, etc.).
    """
    matches = list(_HEADING_RE.finditer(document_text))
    if not matches:
        return [
            Section(
                number="0",
                title="Full Document",
                char_start=0,
                char_end=len(document_text),
                text=document_text,
            )
        ]

    sections: List[Section] = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(document_text)
        sections.append(
            Section(
                number=m.group("num"),
                title=m.group("title").strip().rstrip("."),
                char_start=start,
                char_end=end,
                text=document_text[start:end].strip(),
            )
        )
    return sections


def find_sections_by_keywords(
    sections: List[Section], keywords: List[str]
) -> List[Section]:
    """Return sections whose heading or body matches any keyword (case-insensitive)."""
    if not keywords:
        return []
    needles = [k.lower() for k in keywords]
    hits: List[Section] = []
    for s in sections:
        haystack = f"{s.title}\n{s.text}".lower()
        if any(n in haystack for n in needles):
            hits.append(s)
    return hits
