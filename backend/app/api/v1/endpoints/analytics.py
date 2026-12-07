"""Learning Performance Analytics API endpoints (Phase 6.1, Option A)."""
from datetime import date
import logging
from typing import Annotated, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.analytics import (
    AnalyticsDocumentsResponse,
    AnalyticsOverviewResponse,
    AnalyticsTopicsResponse,
    AnalyticsTrendsResponse,
    validate_analytics_timezone,
)
from app.services.analytics_service import (
    AnalyticsDocumentNotFoundError,
    AnalyticsService,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _validate_tz_query(timezone_name: str) -> str:
    try:
        return validate_analytics_timezone(timezone_name)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Learning Analytics Overview",
)
async def get_analytics_overview(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    window_days: int = Query(default=30, ge=1, le=365, description="Lookback window in days (1 to 365)"),
    timezone_name: str = Query(default="UTC", max_length=64, description="IANA timezone for daily/streak boundaries"),
    document_id: Optional[uuid.UUID] = Query(default=None, description="Optional document ID filter"),
    reference_date: Optional[date] = Query(default=None, description="Optional local reference date"),
) -> AnalyticsOverviewResponse:
    valid_tz = _validate_tz_query(timezone_name)
    service = AnalyticsService()
    try:
        return await service.get_overview(
            session=db,
            user_id=current_user.id,
            window_days=window_days,
            timezone_name=valid_tz,
            document_id=document_id,
            reference_date=reference_date,
        )
    except AnalyticsDocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/trends",
    response_model=AnalyticsTrendsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Study Activity Trends & SM-2 Forecast",
)
async def get_analytics_trends(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    window_days: int = Query(default=30, ge=1, le=365, description="Lookback window in days (1 to 365)"),
    timezone_name: str = Query(default="UTC", max_length=64, description="IANA timezone for daily grouping"),
    document_id: Optional[uuid.UUID] = Query(default=None, description="Optional document ID filter"),
    reference_date: Optional[date] = Query(default=None, description="Optional local reference date"),
) -> AnalyticsTrendsResponse:
    valid_tz = _validate_tz_query(timezone_name)
    service = AnalyticsService()
    try:
        return await service.get_trends(
            session=db,
            user_id=current_user.id,
            window_days=window_days,
            timezone_name=valid_tz,
            document_id=document_id,
            reference_date=reference_date,
        )
    except AnalyticsDocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/topics",
    response_model=AnalyticsTopicsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Topic Mastery & SM-2 Breakdown",
)
async def get_analytics_topics(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(default=None, description="Optional document ID filter"),
    limit: int = Query(default=20, ge=1, le=50, description="Maximum topics to return (1 to 50)"),
    timezone_name: str = Query(default="UTC", max_length=64, description="IANA timezone for due-date boundary"),
    reference_date: Optional[date] = Query(default=None, description="Optional local reference date"),
) -> AnalyticsTopicsResponse:
    valid_tz = _validate_tz_query(timezone_name)
    service = AnalyticsService()
    try:
        return await service.get_topics(
            session=db,
            user_id=current_user.id,
            document_id=document_id,
            limit=limit,
            timezone_name=valid_tz,
            reference_date=reference_date,
        )
    except AnalyticsDocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/documents",
    response_model=AnalyticsDocumentsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Per-Document Coverage & Mastery Analytics",
)
async def get_analytics_documents(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AnalyticsDocumentsResponse:
    service = AnalyticsService()
    return await service.get_documents(session=db, user_id=current_user.id)
