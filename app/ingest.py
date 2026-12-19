"""Turn policy PDFs into clause-level chunks that remember their source file and page.

Every clause in the policies starts with an id such as ``TE-2.1``. Splitting on
those ids gives one chunk per rule, so a retrieved chunk can be cited exactly
(clause id + PDF + page number).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from pypdf import PdfReader

CLAUSE_START = re.compile(r"(?=\b[A-Z]{2}-\d+\.\d+ [A-Z])")
CLAUSE_ID = re.compile(r"^([A-Z]{2}-\d+\.\d+) ")
FOOTER = re.compile(r"^.*- page \d+\s*$", re.MULTILINE)
SECTION = re.compile(r"Section \d+\.[^\n]*")


@dataclass(frozen=True)
class Chunk:
    clause_id: str
    source: str  # PDF file name
    page: int  # 1-based page number
    section: str
    text: str

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def embed_text(self) -> str:
        return f"{self.section}. {self.text}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def chunk_pdf(path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    reader = PdfReader(str(path))
    for page_no, page in enumerate(reader.pages, start=1):
        raw = FOOTER.sub("", page.extract_text() or "")
        section_match = SECTION.search(raw)
        section = _clean(section_match.group(0)) if section_match else ""
        for part in CLAUSE_START.split(raw):
            part = _clean(SECTION.sub("", part))
            m = CLAUSE_ID.match(part)
            if not m:
                continue  # page preamble (title, version line, section heading)
            chunks.append(Chunk(m.group(1), path.name, page_no, section, part))
    return chunks


def load_policy_chunks(policies_dir: Path) -> list[Chunk]:
    pdfs = sorted(policies_dir.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"No policy PDFs in {policies_dir}. Run scripts/make_policy_pdfs.py")
    return [c for pdf in pdfs for c in chunk_pdf(pdf)]
