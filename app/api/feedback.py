"""User feedback API router for capturing evaluations."""

import logging
from fastapi import APIRouter, Request, status
from app.database.init_db import get_db_connection
from app.models.schemas import FeedbackRequest, FeedbackResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Feedback"])


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
async def record_feedback(request: FeedbackRequest, raw_request: Request) -> FeedbackResponse:
    """Stores user thumbs up/down rating and comment in the SQLite feedback table."""
    req_id = getattr(raw_request.state, "request_id", None) or request.request_id
    try:
        conn = get_db_connection()
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO feedback (request_id, user_id, question, answer, rating, comment)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    req_id,
                    request.user_id,
                    request.question,
                    request.answer,
                    request.rating,
                    request.comment,
                ),
            )
            inserted_id = cursor.lastrowid
            logger.info(
                "Feedback recorded: ID=%s, rating=%s, user=%s",
                inserted_id,
                request.rating,
                request.user_id,
            )
            return FeedbackResponse(status="recorded", id=inserted_id)
    except Exception as exc:
        logger.exception("Failed to record feedback: %s", exc)
        return FeedbackResponse(status="error", id=None)
