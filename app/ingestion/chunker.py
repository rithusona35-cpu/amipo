"""Paragraph and heading-aware document chunker.

Produces chunk records with exact schema:
{ chunk_id, document_id, source_file, document_type, page, section, text, chunk_index, char_count }
"""

from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import yaml

from app.core.config import settings
from app.ingestion.pdf_loader import LoadedDocument


@dataclass(frozen=True)
class ChunkRecord:
    """Standardized chunk schema for vectorstore and retrieval layers."""
    chunk_id: str
    document_id: str
    source_file: str
    document_type: str
    page: int
    section: str
    text: str
    chunk_index: int
    char_count: int
    authority_rank: int = 1
    effective_date: str = ""
    version: str = "1.0"
    supersedes: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_DOC_REGISTRY: Optional[Dict[str, Any]] = None


def load_document_registry() -> Dict[str, Any]:
    """Loads document authority and version registry from config/documents.yaml."""
    global _DOC_REGISTRY
    if _DOC_REGISTRY is not None:
        return _DOC_REGISTRY
    reg_path = Path("config/documents.yaml")
    if reg_path.exists():
        try:
            with open(reg_path, "r", encoding="utf-8") as f:
                _DOC_REGISTRY = yaml.safe_load(f) or {}
                return _DOC_REGISTRY
        except Exception:
            pass
    _DOC_REGISTRY = {}
    return _DOC_REGISTRY


def get_document_metadata(document_id: str, doc_text: str = "", source_file: str = "") -> Dict[str, Any]:
    """Resolves document_type, authority_rank, effective_date, version, and supersedes
    from front matter, filenames, inline text headers, or config/documents.yaml."""
    registry = load_document_registry()
    docs_conf = registry.get("documents", {})

    stem = Path(source_file).stem if source_file else document_id
    doc_entry = docs_conf.get(document_id) or docs_conf.get(stem)

    doc_type = "policy"
    authority_rank = 1
    effective_date = ""
    version = "1.0"
    supersedes = None

    # 1. Config registry defaults if known
    if doc_entry:
        doc_type = str(doc_entry.get("document_type", "policy"))
        authority_rank = int(doc_entry.get("authority_rank", 1))
        effective_date = str(doc_entry.get("effective_date") or "")
        version = str(doc_entry.get("version") or "1.0")
        supersedes = doc_entry.get("supersedes")

    # 2. YAML front matter check in document text
    if doc_text:
        fm_match = re.match(r"^---\s*\n(.*?)\n---", doc_text, re.DOTALL)
        if fm_match:
            try:
                fm_data = yaml.safe_load(fm_match.group(1))
                if isinstance(fm_data, dict):
                    if "document_type" in fm_data and (not doc_entry or "document_type" not in doc_entry):
                        doc_type = str(fm_data["document_type"])
                    if "authority_rank" in fm_data and (not doc_entry or "authority_rank" not in doc_entry):
                        authority_rank = int(fm_data["authority_rank"])
                    if "effective_date" in fm_data and not effective_date:
                        effective_date = str(fm_data["effective_date"])
                    if "version" in fm_data and version in ("1.0", ""):
                        version = str(fm_data["version"])
                    if "supersedes" in fm_data and not supersedes:
                        supersedes = str(fm_data["supersedes"]) if fm_data["supersedes"] else None
            except Exception:
                pass

        # 3. Inline header regex checks
        m_dt = re.search(r"(?:Document Type|Doc Type|Type):\s*([^\n]+)", doc_text, re.IGNORECASE)
        if m_dt and (not doc_entry or "document_type" not in doc_entry):
            doc_type = m_dt.group(1).strip()
        m_ar = re.search(r"(?:Authority Rank|Authority|Rank):\s*([^\n]+)", doc_text, re.IGNORECASE)
        if m_ar and (not doc_entry or "authority_rank" not in doc_entry):
            try:
                authority_rank = int(m_ar.group(1).strip())
            except ValueError:
                pass
        m_eff = re.search(r"Effective Date:\s*([^\n\(\)\|;]+)", doc_text, re.IGNORECASE)
        if m_eff and not effective_date:
            effective_date = m_eff.group(1).strip()
        m_ver = re.search(r"Version:\s*([^\n\|;]+)", doc_text, re.IGNORECASE)
        if m_ver and version in ("1.0", ""):
            version = m_ver.group(1).strip()
        m_sup = re.search(r"Supersedes:\s*([^\n\|;]+)", doc_text, re.IGNORECASE)
        if m_sup and not supersedes:
            supersedes = m_sup.group(1).strip()

    # 4. Filename heuristics if still default or unspecified
    lower_name = (source_file or document_id).lower()
    if not doc_entry:
        if "faq" in lower_name:
            doc_type = "FAQ"
            authority_rank = 2
        elif "course" in lower_name or "syllabus" in lower_name:
            doc_type = "course_material"
            authority_rank = 3
        elif "log" in lower_name or "query" in lower_name:
            doc_type = "logged_query"
            authority_rank = 4
        else:
            doc_type = "policy"
            authority_rank = 1

    if not effective_date:
        m_fname_yr = re.search(r"(202\d)", lower_name)
        if m_fname_yr:
            effective_date = f"{m_fname_yr.group(1)}-08-01"

    if version in ("1.0", ""):
        m_fname_ver = re.search(r"v?(\d+\.\d+)", lower_name)
        if m_fname_ver:
            version = m_fname_ver.group(1)

    # 5. Normalize authority rank to known hierarchy if rank wasn't manually overridden
    AUTH_MAP = {
        "policy": 1,
        "faq": 2,
        "course_material": 3,
        "logged_query": 4,
    }
    if doc_type.lower() in AUTH_MAP and (not doc_entry or "authority_rank" not in doc_entry):
        authority_rank = AUTH_MAP[doc_type.lower()]

    return {
        "document_type": doc_type,
        "authority_rank": authority_rank,
        "effective_date": effective_date,
        "version": version,
        "supersedes": supersedes,
    }


def is_markdown_table(text: str) -> bool:
    """Checks if text contains a structured markdown table."""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if len(lines) >= 2 and lines[0].startswith("|") and lines[1].startswith("|"):
        return any(c in lines[1] for c in ("---", ":---", "---:"))
    return False


def chunk_markdown_table(table_text: str, max_size: int) -> List[str]:
    """Splits a markdown table while preserving column headers on every chunk."""
    lines = [l.strip() for l in table_text.split("\n") if l.strip()]
    if len(lines) < 3:
        return [table_text]

    header_block = f"{lines[0]}\n{lines[1]}"
    data_rows = lines[2:]

    chunks: List[str] = []
    current_rows: List[str] = []
    current_len = len(header_block)

    for row in data_rows:
        row_len = len(row) + 1
        if current_rows and (current_len + row_len > max_size):
            chunk_content = header_block + "\n" + "\n".join(current_rows)
            chunks.append(chunk_content)
            current_rows = [row]
            current_len = len(header_block) + row_len
        else:
            current_rows.append(row)
            current_len += row_len

    if current_rows:
        chunks.append(header_block + "\n" + "\n".join(current_rows))

    return chunks



# Patterns to recognize section headers (e.g., "# Title", "1. Header", "Section 2: ...")
HEADING_PATTERNS = [
    re.compile(r"^#+\s+(.+)$", re.MULTILINE),
    re.compile(r"^(\d+\.\s+[A-Z][^\n:]+):?", re.MULTILINE),
    re.compile(r"^(Section\s+\d+[:\-]?\s+[^\n]+)", re.IGNORECASE | re.MULTILINE),
]


def detect_section_header(text: str) -> Optional[str]:
    """Extracts a section title if the paragraph begins with a heading pattern."""
    first_line = text.strip().split("\n")[0]
    for pattern in HEADING_PATTERNS:
        match = pattern.match(first_line)
        if match:
            return match.group(1).strip()
    return None


def split_large_text(text: str, max_size: int, overlap: int) -> List[str]:
    """Splits a single long paragraph into overlapping character segments preserving words."""
    if len(text) <= max_size:
        return [text]

    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = start + max_size
        if end >= len(text):
            chunk = text[start:].strip()
            if chunk:
                chunks.append(chunk)
            break

        # Attempt to split at sentence end or whitespace before hard limit
        boundary = -1
        for sep in [". ", "? ", "! ", "\n", "; "]:
            idx = text.rfind(sep, start, end)
            if idx > boundary:
                boundary = idx + len(sep)

        if boundary == -1 or boundary <= start:
            # Fallback to word boundary
            space_idx = text.rfind(" ", start, end)
            if space_idx > start:
                boundary = space_idx + 1
            else:
                boundary = end

        chunk = text[start:boundary].strip()
        if chunk:
            chunks.append(chunk)

        start = max(start + 1, boundary - overlap)

    return chunks


def chunk_document(
    doc: LoadedDocument,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> List[ChunkRecord]:
    """Chunks a loaded document page into structured ChunkRecord items with metadata and table awareness."""
    target_size = chunk_size or settings.chunk_size
    target_overlap = chunk_overlap or settings.chunk_overlap

    meta = get_document_metadata(doc.document_id, doc.text, doc.source_file)
    doc_type = meta["document_type"]
    auth_rank = meta["authority_rank"]
    eff_date = meta["effective_date"]
    ver = meta["version"]
    sup = meta["supersedes"]

    paragraphs = [p.strip() for p in doc.text.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [doc.text.strip()] if doc.text.strip() else []

    chunk_records: List[ChunkRecord] = []
    current_section = "General"
    current_buffer = ""
    chunk_counter = 0

    def append_chunk(text: str, sec: str) -> None:
        nonlocal chunk_counter
        t = text.strip()
        if not t:
            return
        base_doc_id = doc.document_id
        if doc.document_type == "csv" and "_csv" not in base_doc_id.lower():
            import hashlib
            fp_src = str((doc.metadata or {}).get("file_path") or doc.source_file or base_doc_id)
            fp6 = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()[:6]
            base_doc_id = f"{base_doc_id}_csv_{fp6}"
        chunk_records.append(
            ChunkRecord(
                chunk_id=f"{base_doc_id}_p{doc.page}_c{chunk_counter}",
                document_id=base_doc_id,
                source_file=doc.source_file,
                document_type=doc_type,
                page=doc.page,
                section=sec,
                text=t,
                chunk_index=chunk_counter,
                char_count=len(t),
                authority_rank=auth_rank,
                effective_date=eff_date,
                version=ver,
                supersedes=sup,
            )
        )
        chunk_counter += 1

    for para in paragraphs:
        # Check if paragraph is a markdown table
        if is_markdown_table(para):
            if current_buffer.strip():
                append_chunk(current_buffer, current_section)
                current_buffer = ""

            table_chunks = chunk_markdown_table(para, target_size)
            for tbl_chunk in table_chunks:
                append_chunk(tbl_chunk, current_section)
            continue

        # Check if this paragraph introduces a new section
        header = detect_section_header(para)
        if header and current_buffer.strip():
            append_chunk(current_buffer, current_section)
            current_buffer = ""

        if header:
            current_section = header

        # If adding paragraph exceeds target size and buffer isn't empty, flush buffer
        if current_buffer and (len(current_buffer) + len(para) + 2 > target_size):
            append_chunk(current_buffer, current_section)
            if target_overlap > 0 and len(current_buffer) > target_overlap:
                overlap_text = current_buffer[-target_overlap:]
                current_buffer = overlap_text + " " + para
            else:
                current_buffer = para
        else:
            if current_buffer:
                current_buffer += "\n\n" + para
            else:
                current_buffer = para

        # If current_buffer itself is larger than target_size, split it
        if len(current_buffer) > target_size:
            sub_chunks = split_large_text(current_buffer, target_size, target_overlap)
            for sub_text in sub_chunks[:-1]:
                append_chunk(sub_text, current_section)
            current_buffer = sub_chunks[-1]

    # Flush remaining buffer
    if current_buffer.strip():
        append_chunk(current_buffer, current_section)

    return chunk_records


def chunk_documents(
    docs: List[LoadedDocument],
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> List[ChunkRecord]:
    """Chunks a list of loaded documents, propagating doc metadata and preventing chunk_id collisions."""
    import hashlib

    # Pre-scan earliest/primary metadata (Effective Date / Version / Supersedes) per source document
    doc_primary_meta: Dict[str, Dict[str, Any]] = {}
    for d in docs:
        src_key = str((d.metadata or {}).get("file_path") or d.source_file or d.document_id)
        if src_key not in doc_primary_meta and d.text:
            m = get_document_metadata(d.document_id, d.text, d.source_file)
            if m.get("effective_date") or m.get("supersedes") or m.get("version") != "1.0":
                doc_primary_meta[src_key] = m

    all_chunks: List[ChunkRecord] = []
    seen_chunk_ids: Dict[str, str] = {}
    for doc in docs:
        src_key = str((doc.metadata or {}).get("file_path") or doc.source_file or doc.document_id)
        doc_chunks = chunk_document(doc, chunk_size, chunk_overlap)
        prim = doc_primary_meta.get(src_key, {})
        for ch in doc_chunks:
            if prim:
                if prim.get("effective_date") and not ch.effective_date:
                    ch.effective_date = prim["effective_date"]
                if prim.get("supersedes") and not ch.supersedes:
                    ch.supersedes = prim["supersedes"]
                if prim.get("version") and prim["version"] != "1.0" and ch.version == "1.0":
                    ch.version = prim["version"]
            if ch.chunk_id in seen_chunk_ids and seen_chunk_ids[ch.chunk_id] != src_key:
                fp6 = hashlib.sha256(src_key.encode("utf-8")).hexdigest()[:6]
                ch.document_id = f"{ch.document_id}_{fp6}"
                ch.chunk_id = f"{ch.document_id}_p{ch.page}_c{ch.chunk_index}"
            seen_chunk_ids[ch.chunk_id] = src_key
            all_chunks.append(ch)
    return all_chunks
