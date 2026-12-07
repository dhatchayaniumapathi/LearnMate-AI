"""Aggregated API v1 router."""
from fastapi import APIRouter
from app.api.v1.endpoints import (
    adaptive,
    analytics,
    assistant,
    auth,
    documents,
    flashcards,
    health,
    learning_profile,
    learning_sessions,
    notes,
    quizzes,
    recommendations,
    search,
    study_planner,
    tutor,
)

api_v1_router = APIRouter()

# Mount health diagnostics
api_v1_router.include_router(
    health.router,
    prefix="",
    tags=["Health"],
)

# Mount authentication endpoints
api_v1_router.include_router(
    auth.router,
    prefix="/auth",
    tags=["Authentication"],
)

# Mount document management endpoints
api_v1_router.include_router(
    documents.router,
    prefix="/documents",
    tags=["Documents"],
)

# Mount semantic search endpoints
api_v1_router.include_router(
    search.router,
    prefix="/search",
    tags=["Search"],
)
api_v1_router.include_router(
    search.router,
    prefix="/documents/search",
    tags=["Search"],
)

# Mount AI study assistant endpoints
api_v1_router.include_router(
    assistant.router,
    prefix="/assistant",
    tags=["Assistant"],
)

# Mount AI notes generator endpoints
api_v1_router.include_router(
    notes.router,
    prefix="/notes",
    tags=["Notes"],
)

# Mount AI quiz generator endpoints
api_v1_router.include_router(
    quizzes.router,
    prefix="/quizzes",
    tags=["Quizzes"],
)

# Mount AI flashcard generator endpoints
api_v1_router.include_router(
    flashcards.router,
    prefix="/flashcards",
    tags=["Flashcards"],
)

# Mount student learning profile endpoints
api_v1_router.include_router(
    learning_profile.router,
    prefix="/learning-profile",
    tags=["Learning Profile"],
)

# Mount personalized AI tutor endpoints
api_v1_router.include_router(
    tutor.router,
    prefix="/tutor",
    tags=["Tutor"],
)
api_v1_router.include_router(
    learning_sessions.router,
    prefix="/tutor/sessions",
    tags=["Learning Sessions"],
)

# Mount adaptive learning & weak topic detection endpoints
api_v1_router.include_router(
    adaptive.router,
    prefix="/adaptive",
    tags=["Adaptive Learning"],
)

# Mount next-step learning recommendations endpoints
api_v1_router.include_router(
    recommendations.router,
    prefix="/recommendations",
    tags=["Recommendations"],
)

# Mount dynamic multi-day study planner endpoints
api_v1_router.include_router(
    study_planner.router,
    prefix="/study-planner",
    tags=["Study Planner"],
)

# Mount learning performance analytics endpoints
api_v1_router.include_router(
    analytics.router,
    prefix="/analytics",
    tags=["Analytics"],
)