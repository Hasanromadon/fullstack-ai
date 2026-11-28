from typing import List
from fastapi import APIRouter, Depends
from app.schemas.common import StandardResponse
from app.schemas.feedback import FeedbackRequest, FeedbackRecord, FeedbackStats
from app.services.feedback_service import FeedbackService
from app.api.deps import get_feedback_service, require_admin

router = APIRouter()

@router.post(
    "",
    response_model=StandardResponse[FeedbackRecord],
    summary="Submit Human-in-the-Loop Feedback (Thumbs Up / Down)"
)
async def submit_feedback(
    request: FeedbackRequest,
    service: FeedbackService = Depends(get_feedback_service)
):
    """Mencatat rating dan umpan balik pengguna untuk continuous learning & evaluasi kualitas."""
    record = await service.record_feedback(request)
    return StandardResponse(
        success=True,
        message="Feedback recorded successfully",
        data=record
    )

@router.get(
    "/stats",
    response_model=StandardResponse[FeedbackStats],
    summary="Get User Satisfaction & Feedback Telemetry Stats"
)
async def get_feedback_stats(
    service: FeedbackService = Depends(get_feedback_service),
    _admin=Depends(require_admin),
):
    """Mengambil agregasi kepuasan pengguna (Satisfaction Rate) atas jawaban AI."""
    stats = await service.get_stats()
    return StandardResponse(
        success=True,
        message="Feedback stats retrieved successfully",
        data=stats
    )

@router.get(
    "/recent",
    response_model=StandardResponse[List[FeedbackRecord]],
    summary="Get Recent Feedback Records"
)
async def get_recent_feedbacks(
    limit: int = 20,
    service: FeedbackService = Depends(get_feedback_service),
    _admin=Depends(require_admin),
):
    """Mengambil daftar feedback terbaru untuk audit performa."""
    records = await service.get_recent_feedback(limit=limit)
    return StandardResponse(
        success=True,
        message=f"Retrieved {len(records)} feedback records",
        data=records
    )
