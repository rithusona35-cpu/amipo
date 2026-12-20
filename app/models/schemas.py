"""Pydantic boundary schemas shared across API, orchestrator, and grounding layers."""

import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, PrivateAttr, field_validator


class SourceCitation(BaseModel):
    """Grounding source citation linked to retrieved document chunk or SQL record."""
    record_id: str = Field(..., description="Unique document chunk ID or SQL table primary key")
    snippet: str = Field(..., max_length=300, description="Direct quote or serialized SQL result row supporting the statement")

    @field_validator("snippet", mode="before")
    @classmethod
    def validate_snippet(cls, v: str) -> str:
        if isinstance(v, str) and len(v) > 300:
            return v[:300]
        return v


class AskRequest(BaseModel):
    """Incoming user question schema with resilient input handling."""
    question: str = Field(
        ...,
        max_length=1000,
        description="Natural language question",
    )
    user_id: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Optional alphanumeric user identifier for session and audit logging",
    )
    session_id: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Optional client session identifier for multi-turn conversation follow-ups",
    )

    @field_validator("question")
    @classmethod
    def validate_question_not_whitespace(cls, v: str) -> str:
        s = str(v or "").strip()
        if not s:
            raise ValueError("Question cannot be empty or whitespace only.")
        return str(v)

    @field_validator("user_id")
    @classmethod
    def validate_user_id_safe(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            return None
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", stripped):
            raise ValueError("user_id must contain only alphanumeric characters, underscores, or dashes (max 64 chars).")
        return stripped


class AskResponse(BaseModel):
    """Outgoing response schema matching exact API contract: {answer, sources, confidence}."""
    answer: str = Field(..., description="Grounded natural language answer")
    sources: List[SourceCitation] = Field(default_factory=list, description="Validated source citations (max 5)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Explainable confidence score between 0.0 and 1.0 (2 decimals)")

    _query_type: Optional[str] = PrivateAttr(default=None)
    _intent: Optional[str] = PrivateAttr(default=None)
    _refusal_reason: Optional[str] = PrivateAttr(default=None)
    _timing: Optional[dict] = PrivateAttr(default_factory=dict)
    _closest_topics: Optional[List[str]] = PrivateAttr(default=None)

    def __init__(self, **data: Any):
        query_type = data.pop("query_type", None)
        intent = data.pop("intent", None)
        refusal_reason = data.pop("refusal_reason", None)
        timing = data.pop("timing", None)
        closest_topics = data.pop("closest_topics", None)
        # Enforce confidence: float in [0,1], 2 decimals. Refusals, greetings, or no sources: 0.0
        sources_list = data.get("sources", [])
        if not sources_list:
            data["confidence"] = 0.0
        elif "confidence" in data and isinstance(data["confidence"], (int, float)):
            data["confidence"] = round(float(data["confidence"]), 2)
        super().__init__(**data)
        if query_type is not None:
            self._query_type = str(query_type)
        if intent is not None:
            self._intent = str(intent)
        if refusal_reason is not None:
            self._refusal_reason = str(refusal_reason)
        if timing is not None:
            self._timing = timing
        if closest_topics is not None:
            self._closest_topics = list(closest_topics)

    @field_validator("confidence")
    @classmethod
    def validate_confidence(cls, v: float) -> float:
        return round(float(v), 2)

    @property
    def query_type(self) -> Optional[str]:
        return self._query_type

    @query_type.setter
    def query_type(self, val: Optional[str]):
        self._query_type = val

    @property
    def intent(self) -> Optional[str]:
        return self._intent

    @intent.setter
    def intent(self, val: Optional[str]):
        self._intent = val

    @property
    def closest_topics(self) -> Optional[List[str]]:
        return self._closest_topics

    @closest_topics.setter
    def closest_topics(self, val: Optional[List[str]]):
        self._closest_topics = list(val) if val is not None else None


class HealthResponse(BaseModel):
    """Health check response schema with additive hardware metadata."""
    status: str = Field(default="ok", description="Overall service status")
    profile: Optional[str] = Field(default=None, description="Active hardware runtime profile")
    model: Optional[str] = Field(default=None, description="Active LLM model name")
    gpu: Optional[str] = Field(default=None, description="Detected GPU model name")
    time_to_first_answer_seconds: Optional[float] = Field(default=None, description="Cold start time to first answer in seconds")
    checks: Optional[Dict[str, Any]] = Field(default=None, description="Deep diagnostic component checks when deep=True")


class FeedbackRequest(BaseModel):
    """Incoming user feedback rating and optional comment."""
    request_id: Optional[str] = Field(default=None, description="Optional request correlation ID")
    user_id: Optional[str] = Field(default=None, max_length=64, description="Optional user ID")
    question: str = Field(..., min_length=1, max_length=1000, description="The question asked")
    answer: str = Field(..., min_length=1, description="The answer received")
    rating: int = Field(..., description="Rating: 1 for thumbs up, -1 for thumbs down")
    comment: Optional[str] = Field(default=None, max_length=2000, description="Optional feedback comment")

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, v: int) -> int:
        if v not in (-1, 1):
            raise ValueError("Rating must be 1 (thumbs up) or -1 (thumbs down)")
        return v


class FeedbackResponse(BaseModel):
    """Outgoing feedback confirmation schema."""
    status: str = Field(default="recorded", description="Status of feedback submission")
    id: Optional[int] = Field(default=None, description="Inserted feedback record ID")


class DocumentUploadResponse(BaseModel):
    """Confirmation payload returned upon successful document upload."""
    status: str = Field(default="uploaded", description="Upload outcome status")
    filename: str = Field(..., description="Uploaded document filename")
    size_bytes: int = Field(..., description="Size of uploaded document in bytes")
    sha256: str = Field(..., description="Calculated SHA-256 hash of the document")
    document_type: str = Field(..., description="Normalized document type (.pdf, .txt, .csv)")
    page_count: int = Field(default=1, description="Detected page or table section count")
    warning: Optional[str] = Field(default=None, description="Parser warning such as empty text or scanned PDF")
    flagged_for_review: bool = Field(default=False, description="Flag indicating instruction-like patterns detected in text")
    message: str = Field(..., description="User-facing summary message")


class ReindexRequest(BaseModel):
    """Parameters for triggering incremental or full reindexing."""
    force_rebuild: bool = Field(default=False, description="When true, purges and re-embeds all documents")
    confirm: bool = Field(default=False, description="Explicit confirmation required when force_rebuild=True")


class ReindexResponse(BaseModel):
    """Summary of reindexing outcome."""
    status: str = Field(..., description="Reindexing status")
    force_rebuild: bool = Field(default=False)
    added_files: List[str] = Field(default_factory=list)
    updated_files: List[str] = Field(default_factory=list)
    deleted_files: List[str] = Field(default_factory=list)
    skipped_files: List[str] = Field(default_factory=list)
    document_count: int = Field(...)
    chunk_count: int = Field(...)
    collection_total: int = Field(...)
    errors: List[str] = Field(default_factory=list)
    last_indexed_time: Optional[str] = None
    duration_seconds: float = Field(...)


class IngestionStatusResponse(BaseModel):
    """Current live ingestion state and document breakdown."""
    status: str = Field(default="ok")
    document_count: int = Field(...)
    chunk_count: int = Field(...)
    collection_total: int = Field(...)
    last_indexed_time: Optional[str] = None
    files: List[dict] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


class ExcelSheetPreview(BaseModel):
    """Preview metadata for a single worksheet in an uploaded workbook."""
    sheet_name: str = Field(...)
    total_rows: int = Field(...)
    valid_rows: int = Field(...)
    recognized_columns: List[str] = Field(default_factory=list)
    unmapped_columns: List[str] = Field(default_factory=list)
    sample_records: List[Dict[str, Any]] = Field(default_factory=list)


class ExcelPreviewResponse(BaseModel):
    """Workbook-level preview before committing to the institutional database."""
    batch_id: str = Field(...)
    filename: str = Field(...)
    file_sha256: str = Field(...)
    file_size_bytes: int = Field(...)
    total_sheets: int = Field(...)
    sheets: List[ExcelSheetPreview] = Field(default_factory=list)
    total_rows_read: int = Field(...)
    valid_rows_count: int = Field(...)
    duplicate_rows_count: int = Field(...)
    rejected_rows_count: int = Field(...)
    row_errors: List[Dict[str, Any]] = Field(default_factory=list)
    duplicate_details: List[Dict[str, Any]] = Field(default_factory=list)


class ExcelCommitRequest(BaseModel):
    """Parameters for committing a previewed Excel workbook."""
    update_policy: str = Field(default="skip", description="'skip', 'update', or 'reject_all'")


class ExcelCommitResponse(BaseModel):
    """Outcome of committing an Excel nominal-roll workbook."""
    status: str = Field(...)
    batch_id: str = Field(...)
    filename: str = Field(...)
    file_sha256: str = Field(...)
    total_sheets: int = Field(...)
    total_rows_read: int = Field(...)
    rows_inserted: int = Field(...)
    rows_updated: int = Field(...)
    rows_skipped: int = Field(...)
    rows_rejected: int = Field(...)
    update_policy: str = Field(...)
