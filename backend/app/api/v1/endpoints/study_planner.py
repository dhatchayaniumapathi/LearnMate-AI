"""Dynamic Multi-Day Study Planner API endpoints.

Phase 5.7: Persistent Exam Targets, Multi-Day Schedules, Completion/Skip,
Missed-Day Rescheduling, and Idempotent Schedule Regeneration.
"""
from datetime import date
import logging
from typing import Annotated, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.study_planner import (
    MissedRescheduleResponse,
    StudyExamCreateRequest,
    StudyExamDeleteResponse,
    StudyExamListResponse,
    StudyExamResponse,
    StudyExamUpdateRequest,
    StudyScheduleDeleteResponse,
    StudyScheduleGenerateRequest,
    StudyScheduleItemUpdateRequest,
    StudyScheduleListResponse,
    StudyScheduleRegenerateRequest,
    StudyScheduleRescheduleRequest,
    StudyScheduleResponse,
)
from app.services.study_planner_service import (
    StudyExamNotFoundError,
    StudyPlannerResourceNotFoundError,
    StudyPlannerService,
    StudyPlannerValidationError,
    StudyScheduleItemNotFoundError,
    StudyScheduleNotFoundError,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# ==============================================================================
# Exam Targets Endpoints
# ==============================================================================

@router.post(
    "/exams",
    response_model=StudyExamResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Study Exam Target",
)
async def create_study_exam(
    request: StudyExamCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyExamResponse:
    service = StudyPlannerService()
    try:
        return await service.create_exam(session=db, user_id=current_user.id, data=request)
    except StudyPlannerResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/exams",
    response_model=StudyExamListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Study Exam Targets",
)
async def list_study_exams(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    include_archived: bool = Query(default=False, description="Include archived exams"),
) -> StudyExamListResponse:
    service = StudyPlannerService()
    exams = await service.list_exams(
        session=db,
        user_id=current_user.id,
        include_archived=include_archived,
    )
    return StudyExamListResponse(exams=exams, total=len(exams))


@router.patch(
    "/exams/{exam_id}",
    response_model=StudyExamResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Study Exam Target",
)
async def update_study_exam(
    exam_id: uuid.UUID,
    request: StudyExamUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyExamResponse:
    service = StudyPlannerService()
    try:
        return await service.update_exam(
            session=db,
            user_id=current_user.id,
            exam_id=exam_id,
            data=request,
        )
    except (StudyExamNotFoundError, StudyPlannerResourceNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete(
    "/exams/{exam_id}",
    response_model=StudyExamDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Study Exam Target",
)
async def delete_study_exam(
    exam_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyExamDeleteResponse:
    service = StudyPlannerService()
    try:
        await service.delete_exam(session=db, user_id=current_user.id, exam_id=exam_id)
        return StudyExamDeleteResponse(id=exam_id)
    except StudyExamNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ==============================================================================
# Multi-Day Study Schedule Endpoints
# ==============================================================================

@router.post(
    "/schedules/generate",
    response_model=StudyScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate & Persist Multi-Day Study Schedule",
)
async def generate_study_schedule(
    request: StudyScheduleGenerateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyScheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.generate_schedule(session=db, user_id=current_user.id, data=request)
    except StudyPlannerResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except StudyPlannerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    "/schedules",
    response_model=StudyScheduleListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Saved Study Schedules",
)
async def list_study_schedules(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyScheduleListResponse:
    service = StudyPlannerService()
    schedules = await service.list_schedules(session=db, user_id=current_user.id)
    return StudyScheduleListResponse(schedules=schedules, total=len(schedules))


@router.get(
    "/schedules/active",
    response_model=StudyScheduleResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Active Multi-Day Study Schedule",
)
async def get_active_study_schedule(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    reference_date: Optional[date] = Query(
        default=None,
        description="Optional reference calendar date inside schedule timezone",
    ),
) -> StudyScheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.get_active_schedule(
            session=db,
            user_id=current_user.id,
            reference_date=reference_date,
        )
    except StudyScheduleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/schedules/{schedule_id}",
    response_model=StudyScheduleResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Study Schedule Details",
)
async def get_study_schedule(
    schedule_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    reference_date: Optional[date] = Query(
        default=None,
        description="Optional reference calendar date inside schedule timezone",
    ),
) -> StudyScheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.get_schedule(
            session=db,
            user_id=current_user.id,
            schedule_id=schedule_id,
            reference_date=reference_date,
        )
    except StudyScheduleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete(
    "/schedules/{schedule_id}",
    response_model=StudyScheduleDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Study Schedule",
)
async def delete_study_schedule(
    schedule_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyScheduleDeleteResponse:
    service = StudyPlannerService()
    try:
        await service.delete_schedule(session=db, user_id=current_user.id, schedule_id=schedule_id)
        return StudyScheduleDeleteResponse(id=schedule_id)
    except StudyScheduleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch(
    "/schedules/{schedule_id}/items/{item_id}",
    response_model=StudyScheduleResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete or Skip Scheduled Task",
)
async def update_schedule_item(
    schedule_id: uuid.UUID,
    item_id: uuid.UUID,
    request: StudyScheduleItemUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StudyScheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.update_item_status(
            session=db,
            user_id=current_user.id,
            schedule_id=schedule_id,
            item_id=item_id,
            data=request,
        )
    except (StudyScheduleNotFoundError, StudyScheduleItemNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except StudyPlannerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/schedules/{schedule_id}/reschedule-missed",
    response_model=MissedRescheduleResponse,
    status_code=status.HTTP_200_OK,
    summary="Reschedule Missed Study Tasks",
)
async def reschedule_missed_items(
    schedule_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Optional[StudyScheduleRescheduleRequest] = None,
) -> MissedRescheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.reschedule_missed(
            session=db,
            user_id=current_user.id,
            schedule_id=schedule_id,
            data=request,
        )
    except StudyScheduleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/schedules/{schedule_id}/regenerate",
    response_model=StudyScheduleResponse,
    status_code=status.HTTP_200_OK,
    summary="Idempotently Regenerate Future Study Schedule Slots",
)
async def regenerate_study_schedule(
    schedule_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Optional[StudyScheduleRegenerateRequest] = None,
) -> StudyScheduleResponse:
    service = StudyPlannerService()
    try:
        return await service.regenerate_schedule(
            session=db,
            user_id=current_user.id,
            schedule_id=schedule_id,
            data=request,
        )
    except (StudyScheduleNotFoundError, StudyPlannerResourceNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except StudyPlannerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
