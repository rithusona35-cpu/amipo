"""Generates clean institutional PDF documents from text files using PyMuPDF (fitz)."""

from pathlib import Path
try:
    import pymupdf as fitz
except ImportError:
    import fitz  # type: ignore


def create_pdf_from_text(txt_path: Path, output_pdf_path: Path) -> None:
    content = txt_path.read_text(encoding="utf-8")
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4 size

    rect = fitz.Rect(50, 50, 545, 792)
    # Insert formatted text
    rc = page.insert_textbox(
        rect,
        content,
        fontsize=11,
        fontname="helv",
        color=(0.1, 0.1, 0.1),
        align=fitz.TEXT_ALIGN_LEFT,
    )
    if rc < 0:
        # If text overflows one page, add a second page
        page2 = doc.new_page(width=595, height=842)
        rect2 = fitz.Rect(50, 50, 545, 792)
        page2.insert_textbox(rect2, content, fontsize=10, fontname="helv")

    doc.save(str(output_pdf_path))
    doc.close()
    print(f"Generated clean PDF: {output_pdf_path}")


if __name__ == "__main__":
    docs_dir = Path("data/documents")
    for txt in docs_dir.glob("*.txt"):
        pdf = txt.with_suffix(".pdf")
        create_pdf_from_text(txt, pdf)
