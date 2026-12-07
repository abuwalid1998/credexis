from __future__ import annotations

import io
import logging
from pathlib import Path

log = logging.getLogger(__name__)


def extract_text(filename: str, data: bytes, max_chars: int = 400_000) -> str:
    ext = Path(filename or "").suffix.lower()
    text = ""
    try:
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            pages = []
            for i, page in enumerate(reader.pages, 1):
                pages.append(f"\n[Page {i}]\n" + (page.extract_text() or ""))
            text = "\n".join(pages)
            # Include AcroForm values (filled contracts)
            fields = reader.get_fields() or {}
            values = [f"{k}: {v.get('/V')}" for k, v in fields.items() if v.get("/V") not in (None, "")]
            if values:
                text += "\n[Form fields]\n" + "\n".join(values)
        elif ext == ".docx":
            import docx

            doc = docx.Document(io.BytesIO(data))
            parts = []
            for p in doc.paragraphs:
                style = (p.style.name or "").lower() if p.style is not None else ""
                parts.append(("# " if style.startswith("heading") else "") + p.text)
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            text = "\n".join(parts)
        elif ext in {".txt", ".md", ".csv"}:
            text = data.decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001 - extraction must never break an upload
        log.warning("Text extraction failed for %s: %s", filename, exc)
        return ""
    return text[:max_chars]
