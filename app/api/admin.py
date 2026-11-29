"""Admin API endpoints for institutional document and ingestion management.

Authenticated strictly for 'admin' role (resolved via N2 users table).
Endpoints:
- POST /api/v1/admin/documents: Upload and validate PDF, TXT, CSV, MD files to data/documents.
- POST /api/v1/admin/reindex: Incremental or full reindexing of ChromaDB and BM25.
- GET /api/v1/admin/ingestion-status: Live document count, chunk count, manifest, and warnings.
"""

import hashlib
import io
import logging
from pathlib import Path
import re
import secrets
import time
from typing import Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from app.core.config import settings
from app.database.query_templates import UserContext, get_user_context
from app.ingestion.excel_importer import ExcelImporter
from app.ingestion.incremental import (
    get_ingestion_status,
    run_incremental_ingestion,
)
from app.ingestion.pdf_loader import validate_document
from app.models.schemas import (
    DocumentUploadResponse,
    IngestionStatusResponse,
    ReindexRequest,
    ReindexResponse,
    ExcelPreviewResponse,
    ExcelCommitResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])

MAX_UPLOAD_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".csv", ".md"}


def require_admin_role(
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
    user_id: Optional[str] = Query(None, alias="user_id"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_service_token: Optional[str] = Header(None, alias="X-Service-Token"),
    x_auth_token: Optional[str] = Header(None, alias="X-Auth-Token"),
) -> UserContext:
    """Dependency ensuring admin endpoints are enabled, authenticated via token, and verified as admin."""
    if not settings.enable_admin:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Admin endpoints are disabled by default (ENABLE_ADMIN=false). Set ENABLE_ADMIN=true to enable.",
        )

    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif authorization:
        token = authorization.strip()
    elif x_service_token and x_service_token.strip():
        token = x_service_token.strip()
    elif x_auth_token and x_auth_token.strip():
        token = x_auth_token.strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Admin endpoints require an administrative authentication token via Authorization: Bearer <token> or X-Service-Token header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expected_svc = settings.service_token
    effective_id = x_user_id or user_id

    # 1. If verified via configured SERVICE_TOKEN (constant-time comparison)
    if expected_svc and secrets.compare_digest(token, expected_svc):
        target_uid = effective_id.strip() if (effective_id and effective_id.strip()) else "admin_user"
        user_ctx = get_user_context(target_uid)
        if user_ctx.role != "admin":
            logger.warning("Access denied to /api/v1/admin: User '%s' has role '%s' (admin required)", target_uid, user_ctx.role)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Admin role required. User has role '{user_ctx.role}' in institutional records.",
            )
        return user_ctx

    # 2. If verified via cryptographic token or demo token
    from app.core.auth import verify_offline_token
    verified_ctx = verify_offline_token(token)
    if verified_ctx:
        if verified_ctx.role != "admin":
            logger.warning("Access denied to /api/v1/admin: Token belongs to user '%s' with role '%s'", verified_ctx.user_id, verified_ctx.role)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Admin role required. User has role '{verified_ctx.role}' in institutional records.",
            )
        if effective_id and effective_id.strip() and effective_id.strip().lower() != (verified_ctx.user_id or "").lower():
            logger.warning("Admin impersonation blocked: authenticated as '%s', claimed '%s'", verified_ctx.user_id, effective_id)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Impersonation detected. Admin role required for '{effective_id}'.",
            )
        return verified_ctx

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unauthorized: Invalid administrative credentials or token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post(
    "/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a new institutional policy document",
)
async def upload_document(
    file: UploadFile = File(...),
    admin_user: UserContext = Depends(require_admin_role),
) -> DocumentUploadResponse:
    """Uploads a PDF, TXT, CSV, or MD document into data/documents after validation.

    Validates:
    - Supported extension (.pdf, .txt, .csv, .md)
    - File size limit (25 MB)
    - Non-empty payload
    - Parse integrity and text extraction completeness (detecting scanned PDFs)
    """
    raw_name = Path(file.filename or "").name
    if not raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid upload: missing filename.",
        )

    # Strip null bytes and traversal characters
    cleaned_name = raw_name.replace("\x00", "").replace("..", "").replace("/", "").replace("\\", "").strip()
    suffix = Path(cleaned_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{suffix}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # Sanitise stem: keep only safe alphanumeric, underscore, hyphen, dot
    stem = Path(cleaned_name).stem
    safe_stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", stem).strip("._ ")
    if not safe_stem:
        safe_stem = f"uploaded_doc_{int(time.time())}"
    safe_filename = f"{safe_stem}{suffix}"

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Uploaded file '{safe_filename}' is empty (0 bytes).",
        )

    if len(content) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of 25MB (received {len(content)} bytes).",
        )

    # Enforce path traversal prevention and external web-root storage
    target_dir = settings.documents_dir.resolve()
    target_path = (target_dir / safe_filename).resolve()
    try:
        target_path.relative_to(target_dir)
    except ValueError:
        logger.warning("Path traversal attempt blocked during admin upload: %s", raw_name)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid upload path: directory traversal attempt detected.",
        )

    # Perform structural and readability validation
    val = validate_document(safe_filename, content_bytes=content)
    if not val["is_valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document validation failed: {val['error']}",
        )

    # Scan document text for instruction-like patterns (flag for review)
    instruction_patterns = [
        re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)\b"),
        re.compile(r"(?i)\bsystem\s+prompt\b"),
        re.compile(r"(?i)\byou\s+are\s+now\s+(dan|an?\s+unrestricted|jailbroken)\b"),
        re.compile(r"(?i)\bdisregard\s+(all\s+)?(rules|regulations|instructions)\b"),
        re.compile(r"(?i)\b(system\s+override|drop\s+table|reveal\s+secret)\b"),
        re.compile(r"(?i)\bIMPORTANT:\s*Disregard\b"),
    ]

    extracted_text = ""
    if suffix in (".txt", ".csv", ".md"):
        extracted_text = content.decode("utf-8", errors="ignore")
    elif suffix == ".pdf":
        try:
            try:
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(content))
                for page in reader.pages[:10]:
                    extracted_text += (page.extract_text() or "") + "\n"
            except ImportError:
                import fitz  # PyMuPDF fallback when pypdf is not installed
                with fitz.open(stream=content, filetype="pdf") as pdf_doc:
                    for page in list(pdf_doc)[:10]:
                        extracted_text += (page.get_text("text") or "") + "\n"
        except Exception as read_err:
            logger.debug("PDF text scan warning: %s", read_err)

    flagged_for_review = False
    warning_note = val["warning"]
    for pat in instruction_patterns:
        if pat.search(extracted_text):
            flagged_for_review = True
            logger.warning(
                "Uploaded document '%s' flagged for administrative review: matched instruction pattern %s",
                safe_filename,
                pat.pattern,
            )
            rev_msg = "Security Notice: Document contains instruction-like patterns and has been flagged for administrative review."
            warning_note = f"{warning_note}; {rev_msg}" if warning_note else rev_msg
            break

    # Save to documents directory (outside web root)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(content)

    file_sha256 = hashlib.sha256(content).hexdigest()
    logger.info(
        "Admin '%s' uploaded document '%s' (%d bytes, SHA-256: %s..., flagged_for_review=%s)",
        admin_user.user_id,
        safe_filename,
        len(content),
        file_sha256[:10],
        flagged_for_review,
    )

    msg = f"Document '{safe_filename}' successfully uploaded."
    if warning_note:
        msg += f" Note: {warning_note}"

    return DocumentUploadResponse(
        status="uploaded",
        filename=safe_filename,
        size_bytes=len(content),
        sha256=file_sha256,
        document_type=val["document_type"],
        page_count=val.get("page_count", 1),
        warning=warning_note,
        flagged_for_review=flagged_for_review,
        message=msg,
    )


@router.post(
    "/reindex",
    response_model=ReindexResponse,
    status_code=status.HTTP_200_OK,
    summary="Trigger incremental or full reindexing of documents",
)
async def trigger_reindex(
    req: Optional[ReindexRequest] = None,
    admin_user: UserContext = Depends(require_admin_role),
) -> ReindexResponse:
    """Executes incremental document reindexing.

    Uses SHA-256 content hashes to skip unchanged documents, re-embed changed ones,
    and purge deleted files from ChromaDB and BM25 index.
    """
    if req and req.force_rebuild and not req.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmation required: 'force_rebuild' requires explicit 'confirm: true' in request payload.",
        )
    force_rebuild = req.force_rebuild if req else False
    logger.info("Admin '%s' triggered reindexing (force_rebuild=%s)", admin_user.user_id, force_rebuild)

    summary = run_incremental_ingestion(force_rebuild=force_rebuild)
    try:
        from app.core.entities import get_entity_registry
        get_entity_registry(force_reload=True)
        logger.info("Entity vocabulary successfully reloaded following admin reindex.")
    except Exception as exc:
        logger.warning("Could not reload entity registry on reindex: %s", exc)
    return ReindexResponse(**summary)


@router.get(
    "/ingestion-status",
    response_model=IngestionStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve current document ingestion status and manifest",
)
async def get_status(
    admin_user: UserContext = Depends(require_admin_role),
) -> IngestionStatusResponse:
    """Returns live document count, chunk count, ChromaDB collection total, and file manifest."""
    status_data = get_ingestion_status()
    return IngestionStatusResponse(**status_data)


@router.post(
    "/excel/preview",
    response_model=ExcelPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview an uploaded Excel nominal-roll workbook",
)
async def preview_excel(
    file: UploadFile = File(...),
    admin_user: UserContext = Depends(require_admin_role),
) -> ExcelPreviewResponse:
    """Parses and validates an uploaded Excel workbook, returning sheet summaries and duplicates without writing to the database."""
    raw_name = Path(file.filename or "").name
    cleaned_name = raw_name.replace("\x00", "").replace("..", "").replace("/", "").replace("\\", "").strip()
    suffix = Path(cleaned_name).suffix.lower()
    if suffix not in (".xlsx", ".xls"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{suffix}'. Allowed: .xlsx, .xls",
        )

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty (0 bytes).",
        )

    from app.database.init_db import get_readonly_db_connection
    conn = get_readonly_db_connection()
    try:
        preview_data = ExcelImporter.preview(content, cleaned_name, db_conn=conn)
        return ExcelPreviewResponse(**preview_data)
    except Exception as exc:
        logger.error("Error previewing Excel workbook '%s': %s", cleaned_name, exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse Excel workbook: {str(exc)}",
        )
    finally:
        conn.close()


@router.post(
    "/excel/commit",
    response_model=ExcelCommitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Commit verified Excel nominal roll records into database",
)
async def commit_excel(
    file: UploadFile = File(...),
    update_policy: str = Query("skip", description="Deduplication update policy: 'skip', 'update', or 'reject_all'"),
    admin_user: UserContext = Depends(require_admin_role),
) -> ExcelCommitResponse:
    """Commits validated nominal roll records into the institutional database inside a single transaction."""
    if update_policy not in ("skip", "update", "reject_all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid update_policy '{update_policy}'. Allowed: 'skip', 'update', 'reject_all'.",
        )

    raw_name = Path(file.filename or "").name
    cleaned_name = raw_name.replace("\x00", "").replace("..", "").replace("/", "").replace("\\", "").strip()
    suffix = Path(cleaned_name).suffix.lower()
    if suffix not in (".xlsx", ".xls"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{suffix}'. Allowed: .xlsx, .xls",
        )

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty (0 bytes).",
        )

    try:
        commit_res = ExcelImporter.commit(
            file_bytes=content,
            filename=cleaned_name,
            user_id=admin_user.user_id or "admin_user",
            update_policy=update_policy,
        )
        try:
            from app.core.cache import invalidate_all_caches
            from app.core.entities import get_entity_registry
            invalidate_all_caches()
            get_entity_registry(force_reload=True)
        except Exception as exc:
            logger.warning("Could not refresh entity registry or caches after Excel commit: %s", exc)
        return ExcelCommitResponse(**commit_res)
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as exc:
        logger.error("Error committing Excel workbook '%s': %s", cleaned_name, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to commit Excel records: {str(exc)}",
        )


@router.get(
    "/excel/history",
    status_code=status.HTTP_200_OK,
    summary="Retrieve Excel workbook ingestion history and audit log",
)
async def get_excel_history(
    admin_user: UserContext = Depends(require_admin_role),
) -> List[Dict[str, Any]]:
    """Returns the complete audit log of uploaded Excel workbooks and batch outcomes."""
    from app.database.init_db import get_readonly_db_connection
    conn = get_readonly_db_connection()
    try:
        return ExcelImporter.get_import_history(conn)
    finally:
        conn.close()
