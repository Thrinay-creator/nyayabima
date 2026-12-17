from dataclasses import dataclass
import re

from app.services.pdf_processor import PageText


@dataclass
class ChunkDraft:
    page_number: int
    section_heading: str | None
    clause_number: str | None
    chunk_index: int
    extracted_text: str


_HEADING_RE = re.compile(
    r"^(?:SECTION\s+\d+[:.\-\s]*.*|[A-Z][A-Z0-9\s,&/\-]{4,70}|(?:EXCLUSIONS|DEFINITIONS|WAITING\s+PERIODS?|COVERAGE|CONDITIONS|GRIEVANCE\s+REDRESSAL).*)$"
)
_CLAUSE_RE = re.compile(
    r"^(?:Clause\s+)?(\d+(?:\.\d+){0,3}(?:\([a-z0-9]+\))?|[a-z]\)|[ivx]+\))\s+(.+)",
    re.IGNORECASE,
)


def chunk_pages(
    pages: list[PageText],
    max_chars: int = 850,
    overlap_chars: int = 120,
) -> list[ChunkDraft]:
    """Split extracted PDF pages into clause-aware chunks preserving page and clause metadata."""
    chunks: list[ChunkDraft] = []
    current_section: str | None = None
    current_clause: str | None = None
    chunk_idx = 0

    for page in pages:
        lines = [line.strip() for line in page.text.splitlines() if line.strip()]
        if not lines:
            continue

        buffer = ""
        buffer_clause = current_clause
        buffer_section = current_section

        for line in lines:
            clause_match = _CLAUSE_RE.match(line)
            if clause_match:
                # Flush previous clause buffer if substantial
                if len(buffer) >= 220:
                    chunks.append(
                        ChunkDraft(
                            page_number=page.page_number,
                            section_heading=buffer_section,
                            clause_number=buffer_clause,
                            chunk_index=chunk_idx,
                            extracted_text=buffer.strip(),
                        )
                    )
                    chunk_idx += 1
                    buffer = buffer[-overlap_chars:] if overlap_chars > 0 else ""
                current_clause = clause_match.group(1)
                buffer_clause = current_clause
            elif _HEADING_RE.match(line) and len(line) <= 90:
                current_section = line[:120]
                if not buffer:
                    buffer_section = current_section

            candidate = f"{buffer}\n{line}".strip() if buffer else line
            if len(candidate) > max_chars and buffer:
                chunks.append(
                    ChunkDraft(
                        page_number=page.page_number,
                        section_heading=buffer_section,
                        clause_number=buffer_clause,
                        chunk_index=chunk_idx,
                        extracted_text=buffer.strip(),
                    )
                )
                chunk_idx += 1
                tail = buffer[-overlap_chars:] if overlap_chars > 0 else ""
                buffer = f"{tail}\n{line}".strip()
                buffer_section = current_section
                buffer_clause = current_clause
            else:
                buffer = candidate

        if buffer.strip():
            chunks.append(
                ChunkDraft(
                    page_number=page.page_number,
                    section_heading=buffer_section,
                    clause_number=buffer_clause,
                    chunk_index=chunk_idx,
                    extracted_text=buffer.strip(),
                )
            )
            chunk_idx += 1

    return chunks
