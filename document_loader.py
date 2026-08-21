"""Load contract documents from disk.

Supports ``.txt``, ``.pdf`` (via ``pypdf``) and ``.docx`` (via ``python-docx``).
PDF and DOCX libraries are imported lazily so the prototype runs even if the
user only has ``.txt`` samples and skipped those optional installs.
"""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


def load_document(path: str | Path) -> str:
    """Return the raw text content of ``path``.

    Raises ``FileNotFoundError`` or ``ValueError`` for unsupported types.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Contract not found: {p}")

    suffix = p.suffix.lower()
    if suffix in {".txt", ".md"}:
        return p.read_text(encoding="utf-8")

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise ValueError(
                "pypdf is required to read PDF contracts. "
                "Install with `pip install pypdf`."
            ) from e
        reader = PdfReader(str(p))
        return "\n".join((page.extract_text() or "") for page in reader.pages)

    if suffix == ".docx":
        try:
            import docx  # python-docx
        except ImportError as e:
            raise ValueError(
                "python-docx is required to read DOCX contracts. "
                "Install with `pip install python-docx`."
            ) from e
        document = docx.Document(str(p))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)

    raise ValueError(f"Unsupported contract file type: {suffix}")
