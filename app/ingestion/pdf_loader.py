"""PDF and document extraction module using PyMuPDF (fitz).

Preserves page numbers, handles formatting normalization, tags document types,
and validates files for corruption or empty text extraction (scanned PDFs).
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import sys

try:
    import pymupdf as fitz
except ImportError:
    import fitz  # type: ignore
    sys.modules["pymupdf"] = fitz

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoadedDocument:
    """Represents text extracted from a single document page or section."""
    document_id: str
    source_file: str
    document_type: str
    page: int
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)


def clean_extracted_text(raw_text: str) -> str:
    """Normalizes whitespace while preserving distinct paragraph structures, section breaks, and tables."""
    lines = [line.strip() for line in raw_text.splitlines()]
    cleaned_paragraphs: List[str] = []
    current_para: List[str] = []

    def flush_para():
        nonlocal current_para
        if not current_para:
            return
        if any(l.startswith("|") for l in current_para):
            cleaned_paragraphs.append("\n".join(current_para))
        else:
            cleaned_paragraphs.append(" ".join(current_para))
        current_para = []

    for line in lines:
        if not line:
            flush_para()
            continue

        # If line starts a new numbered section or markdown heading, flush previous paragraph
        is_new_section = (
            line.startswith("# ")
            or line.startswith("## ")
            or (len(line) > 2 and line[0].isdigit() and line[1:3] in (". ", ") "))
        )
        is_table_row = line.startswith("|")
        was_table_row = any(l.startswith("|") for l in current_para)

        if (is_new_section and current_para) or (is_table_row != was_table_row and current_para):
            flush_para()

        current_para.append(line)

    flush_para()
    return "\n\n".join(cleaned_paragraphs).strip()



def validate_document(file_path: Path | str, content_bytes: Optional[bytes] = None) -> Dict[str, Any]:
    """Validates document structure, readability, and detects empty/scanned content.

    Returns dict with keys:
        is_valid (bool), error (Optional[str]), warning (Optional[str]),
        page_count (int), char_count (int), document_type (str)
    """
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix not in (".pdf", ".txt", ".md", ".csv"):
        return {
            "is_valid": False,
            "error": f"Unsupported file extension '{suffix}'. Allowed: .pdf, .txt, .csv, .md",
            "warning": None,
            "page_count": 0,
            "char_count": 0,
            "document_type": suffix.lstrip("."),
        }

    raw_bytes = content_bytes if content_bytes is not None else (path.read_bytes() if path.exists() else None)
    if raw_bytes is None:
        return {
            "is_valid": False,
            "error": f"File does not exist: {path}",
            "warning": None,
            "page_count": 0,
            "char_count": 0,
            "document_type": suffix.lstrip("."),
        }

    if len(raw_bytes) == 0:
        return {
            "is_valid": False,
            "error": f"Uploaded file '{path.name}' is empty (0 bytes).",
            "warning": None,
            "page_count": 0,
            "char_count": 0,
            "document_type": suffix.lstrip("."),
        }

    if suffix == ".pdf":
        try:
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:
            return {
                "is_valid": False,
                "error": f"Corrupt or unreadable PDF: {str(exc)}",
                "warning": None,
                "page_count": 0,
                "char_count": 0,
                "document_type": "pdf",
            }

        try:
            page_count = len(doc)
            total_chars = 0
            for page in doc:
                text = page.get_text("text").strip()
                total_chars += len(text)
            doc.close()

            warning = None
            if page_count > 0 and total_chars == 0:
                warning = (
                    f"Scanned PDF detected in '{path.name}': file contains {page_count} page(s) "
                    "but no extractable text. Chunks will be empty unless OCR is applied."
                )

            return {
                "is_valid": True,
                "error": None,
                "warning": warning,
                "page_count": page_count,
                "char_count": total_chars,
                "document_type": "pdf",
            }
        except Exception as exc:
            return {
                "is_valid": False,
                "error": f"Failed inspecting PDF pages: {str(exc)}",
                "warning": None,
                "page_count": 0,
                "char_count": 0,
                "document_type": "pdf",
            }

    elif suffix in (".txt", ".md"):
        try:
            text = raw_bytes.decode("utf-8", errors="replace")
            char_count = len(clean_extracted_text(text))
            warning = "Text file contains only whitespace." if char_count == 0 else None
            return {
                "is_valid": True,
                "error": None,
                "warning": warning,
                "page_count": 1,
                "char_count": char_count,
                "document_type": suffix.lstrip("."),
            }
        except Exception as exc:
            return {
                "is_valid": False,
                "error": f"Failed decoding text: {str(exc)}",
                "warning": None,
                "page_count": 0,
                "char_count": 0,
                "document_type": suffix.lstrip("."),
            }

    elif suffix == ".csv":
        try:
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            char_count = len(clean_extracted_text(text))
            warning = "CSV file contains no readable text." if char_count == 0 else None
            return {
                "is_valid": True,
                "error": None,
                "warning": warning,
                "page_count": 1,
                "char_count": char_count,
                "document_type": "csv",
            }
        except Exception as exc:
            return {
                "is_valid": False,
                "error": f"Failed decoding CSV: {str(exc)}",
                "warning": None,
                "page_count": 0,
                "char_count": 0,
                "document_type": "csv",
            }

    return {"is_valid": False, "error": "Unknown format", "warning": None, "page_count": 0, "char_count": 0, "document_type": suffix}


def extract_from_pdf(pdf_path: Path | str) -> List[LoadedDocument]:
    """Extracts text from each page of a PDF document using PyMuPDF."""
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF document not found: {path}")

    doc_id = path.stem
    documents: List[LoadedDocument] = []

    try:
        with fitz.open(path) as doc:
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                page_number = page_idx + 1
                raw_text = page.get_text("text")
                cleaned_text = clean_extracted_text(raw_text)

                if cleaned_text:
                    documents.append(
                        LoadedDocument(
                            document_id=doc_id,
                            source_file=path.name,
                            document_type="pdf",
                            page=page_number,
                            text=cleaned_text,
                            metadata={
                                "total_pages": len(doc),
                                "file_path": str(path.as_posix()),
                            },
                        )
                    )
            if len(doc) > 0 and not documents:
                logger.warning("Scanned PDF detected with no extractable text layer: %s", path.name)
        logger.info("Extracted %d pages from PDF %s", len(documents), path.name)
    except Exception as exc:
        logger.error("Error reading PDF %s: %s", path.name, exc)
        raise

    return documents


def extract_from_text(text_path: Path | str) -> List[LoadedDocument]:
    """Extracts text from a plain text or markdown policy document with encoding resilience."""
    path = Path(text_path)
    if not path.exists():
        raise FileNotFoundError(f"Text document not found: {path}")

    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        logger.warning("UTF-8 decoding failed for %s; falling back to replacement decoding.", path.name)
        raw_bytes = path.read_bytes()
        try:
            content = raw_bytes.decode("utf-8-sig", errors="replace")
        except Exception:
            content = raw_bytes.decode("latin-1", errors="replace")

    cleaned = clean_extracted_text(content)
    if not cleaned:
        return []

    return [
        LoadedDocument(
            document_id=path.stem,
            source_file=path.name,
            document_type="txt",
            page=1,
            text=cleaned,
            metadata={"file_path": str(path.as_posix())},
        )
    ]


def load_document(file_path: Path | str) -> List[LoadedDocument]:
    """Dispatches document extraction based on file extension."""
    from app.ingestion.csv_loader import extract_from_csv

    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_from_pdf(path)
    elif suffix in (".txt", ".md"):
        return extract_from_text(path)
    elif suffix == ".csv":
        return extract_from_csv(path)
    else:
        logger.warning("Unsupported document format skipped: %s", path.name)
        return []


NOMINAL_ROLL_FILENAME_PATTERN = re.compile(r"nominal[_\s\-]*roll", re.IGNORECASE)


def is_excluded_from_policy_rag(file_path: Path | str) -> bool:
    """Returns True for bulk student nominal-roll documents belonging in SQLite rather than policy ChromaDB."""
    name = Path(file_path).name
    return bool(NOMINAL_ROLL_FILENAME_PATTERN.search(name))


def load_documents_from_dir(dir_path: Path | str) -> List[LoadedDocument]:
    """Loads all supported documents (.pdf, .txt, .md, .csv) from a directory, excluding bulk nominal rolls."""
    from app.ingestion.csv_loader import extract_from_csv

    target_dir = Path(dir_path)
    if not target_dir.exists():
        logger.warning("Directory does not exist: %s", target_dir)
        return []

    loaded: List[LoadedDocument] = []
    # Prefer PDFs if both .pdf and .txt exist for the same document stem
    pdf_files = [p for p in target_dir.glob("*.pdf") if not is_excluded_from_policy_rag(p)]
    handled_stems = set()

    for pdf in pdf_files:
        try:
            docs = extract_from_pdf(pdf)
            loaded.extend(docs)
            handled_stems.add(pdf.stem)
        except Exception as exc:
            logger.error("Failed loading PDF %s: %s", pdf.name, exc)

    for txt in target_dir.glob("*.txt"):
        if not is_excluded_from_policy_rag(txt) and txt.stem not in handled_stems:
            try:
                loaded.extend(extract_from_text(txt))
            except Exception as exc:
                logger.error("Failed loading TXT %s: %s", txt.name, exc)

    for md in target_dir.glob("*.md"):
        if not is_excluded_from_policy_rag(md) and md.stem not in handled_stems:
            try:
                loaded.extend(extract_from_text(md))
            except Exception as exc:
                logger.error("Failed loading MD %s: %s", md.name, exc)

    for csv_file in target_dir.glob("*.csv"):
        if not is_excluded_from_policy_rag(csv_file) and csv_file.stem not in handled_stems:
            try:
                loaded.extend(extract_from_csv(csv_file))
            except Exception as exc:
                logger.error("Failed loading CSV %s: %s", csv_file.name, exc)

    return loaded
