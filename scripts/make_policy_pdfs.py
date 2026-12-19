"""Render the synthetic policy sources in data/policies_src/*.md into PDFs.

Each "=== PAGE ===" marker starts a new PDF page, so clauses land on known
page numbers that the agent can cite. The policies are fictional and exist
only to test the agent.

Usage: python scripts/make_policy_pdfs.py
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "policies_src"
OUT = ROOT / "data" / "policies"


def render(md_path: Path, pdf_path: Path) -> None:
    styles = getSampleStyleSheet()
    story = []
    parts = md_path.read_text(encoding="utf-8").split("=== PAGE ===")
    header, pages = parts[0], parts[1:]
    for page_no, page in enumerate(pages):
        block = (header + page) if page_no == 0 else page
        for line in block.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("# "):
                story.append(Paragraph(line[2:], styles["Title"]))
            elif line.startswith("## "):
                story.append(Paragraph(line[3:], styles["Heading2"]))
            else:
                story.append(Paragraph(line, styles["BodyText"]))
            story.append(Spacer(1, 6))
        if page_no < len(pages) - 1:
            story.append(PageBreak())

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(40, 25, f"{md_path.stem.replace('_', ' ').title()} - page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(pdf_path), pagesize=A4, title=md_path.stem).build(
        story, onFirstPage=footer, onLaterPages=footer
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for md in sorted(SRC.glob("*.md")):
        pdf = OUT / f"{md.stem}.pdf"
        render(md, pdf)
        print(f"wrote {pdf.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
