"""Focused unit, integration, and endpoint tests for Phase 5.1 Student Learning Profile.

Tests:
1. Profile creation with custom preferences and with sensible defaults.
2. Profile retrieval (GET /api/v1/learning-profile).
3. Profile updates (PUT /api/v1/learning-profile - partial and full updates).
4. Profile deletion (DELETE /api/v1/learning-profile) and re-creation lifecycle.
5. Duplicate profile creation rejection (409 Conflict).
6. Missing profile handling across GET, PUT, DELETE (404 Not Found).
7. Validation of styles, difficulties, daily_study_goal_minutes bounds, text lengths, and lists.
8. Authentication checks (401 Unauthorized on all 4 endpoints).
9. Strict user ownership and cross-user isolation + User deletion cascade.
"""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.user import User
from app.main import app
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helpers
# ==============================================================================

async def create_test_user(session: AsyncSession, email: str, name: str = "Student") -> User:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name=name,
        hashed_password="hashed_test_password",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return user


# ==============================================================================
# Lifecycle Tests: Create, Retrieve, Update, Delete, Duplicate, Missing
# ==============================================================================

async def test_profile_create_get_update_delete_lifecycle(db_session: AsyncSession):
    """Verify full CRUD lifecycle for a student's learning profile."""
    user = await create_test_user(db_session, "lp_lifecycle@example.com")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Missing profile before creation -> 404
            assert (await client.get("/api/v1/learning-profile")).status_code == 404

            # 2. Create profile with custom preferences and deduplication check
            r_create = await client.post(
                "/api/v1/learning-profile",
                json={
                    "preferred_explanation_style": "step_by_step",
                    "preferred_difficulty": "advanced",
                    "daily_study_goal_minutes": 90,
                    "learning_goals": ["Pass finals", "pass finals", "  Master Calculus  "],
                    "subjects_of_interest": ["Mathematics", "Computer Science", "mathematics"],
                    "preferred_language": "English",
                },
            )
            assert r_create.status_code == 201
            created = r_create.json()
            assert created["user_id"] == str(user.id)
            assert created["preferred_explanation_style"] == "step_by_step"
            assert created["preferred_difficulty"] == "advanced"
            assert created["daily_study_goal_minutes"] == 90
            assert created["learning_goals"] == ["Pass finals", "Master Calculus"]
            assert created["subjects_of_interest"] == ["Mathematics", "Computer Science"]
            assert created["preferred_language"] == "English"

            # 3. Retrieve profile
            r_get = await client.get("/api/v1/learning-profile")
            assert r_get.status_code == 200
            assert r_get.json()["id"] == created["id"]

            # 4. Partial update (update difficulty and study goal only)
            r_upd1 = await client.put(
                "/api/v1/learning-profile",
                json={
                    "preferred_difficulty": "intermediate",
                    "daily_study_goal_minutes": 45,
                },
            )
            assert r_upd1.status_code == 200
            updated1 = r_upd1.json()
            assert updated1["preferred_difficulty"] == "intermediate"
            assert updated1["daily_study_goal_minutes"] == 45
            assert updated1["preferred_explanation_style"] == "step_by_step"
            assert updated1["learning_goals"] == ["Pass finals", "Master Calculus"]

            # 5. Full update
            r_upd2 = await client.put(
                "/api/v1/learning-profile",
                json={
                    "preferred_explanation_style": "example_first",
                    "preferred_difficulty": "beginner",
                    "daily_study_goal_minutes": 60,
                    "learning_goals": ["Review organic chemistry"],
                    "subjects_of_interest": ["Chemistry"],
                    "preferred_language": "Spanish",
                },
            )
            assert r_upd2.status_code == 200
            updated2 = r_upd2.json()
            assert updated2["preferred_explanation_style"] == "example_first"
            assert updated2["preferred_difficulty"] == "beginner"
            assert updated2["learning_goals"] == ["Review organic chemistry"]
            assert updated2["subjects_of_interest"] == ["Chemistry"]
            assert updated2["preferred_language"] == "Spanish"

            # 6. Delete profile
            r_del = await client.delete("/api/v1/learning-profile")
            assert r_del.status_code == 200
            assert r_del.json()["id"] == created["id"]

            # 7. Confirm profile is missing after delete -> 404
            assert (await client.get("/api/v1/learning-profile")).status_code == 404

            # 8. Re-create profile with defaults
            r_recreate = await client.post("/api/v1/learning-profile", json={})
            assert r_recreate.status_code == 201
            recreated = r_recreate.json()
            assert recreated["preferred_explanation_style"] == ExplanationStyle.SIMPLE.value
            assert recreated["preferred_difficulty"] == LearningDifficulty.INTERMEDIATE.value
            assert recreated["daily_study_goal_minutes"] == 30
            assert recreated["learning_goals"] == []
            assert recreated["subjects_of_interest"] == []
            assert recreated["preferred_language"] == "English"
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_duplicate_profile_creation_returns_409(db_session: AsyncSession):
    """Verify creating a second profile for the same user returns 409 Conflict."""
    user = await create_test_user(db_session, "lp_dup@example.com")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.post(
                "/api/v1/learning-profile",
                json={"daily_study_goal_minutes": 40},
            )
            assert r1.status_code == 201

            r2 = await client.post(
                "/api/v1/learning-profile",
                json={"daily_study_goal_minutes": 120},
            )
            assert r2.status_code == 409
            assert "already exists" in r2.json()["detail"].lower()

            # Confirm original profile remains unchanged
            r_get = await client.get("/api/v1/learning-profile")
            assert r_get.status_code == 200
            assert r_get.json()["daily_study_goal_minutes"] == 40
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_missing_profile_returns_404_across_get_put_delete(db_session: AsyncSession):
    """Verify GET, PUT, and DELETE all return 404 when no profile exists for the user."""
    user = await create_test_user(db_session, "lp_missing@example.com")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/v1/learning-profile")).status_code == 404
            assert (
                await client.put("/api/v1/learning-profile", json={"daily_study_goal_minutes": 60})
            ).status_code == 404
            assert (await client.delete("/api/v1/learning-profile")).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Validation Tests
# ==============================================================================

@pytest.mark.parametrize(
    "style",
    ["simple", "detailed", "example_first", "step_by_step"],
)
async def test_all_explanation_styles_accepted(db_session: AsyncSession, style: str):
    """Verify every documented explanation style is accepted."""
    user = await create_test_user(db_session, f"lp_style_{style}@example.com")
    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/learning-profile",
                json={"preferred_explanation_style": style},
            )
            assert resp.status_code == 201
            assert resp.json()["preferred_explanation_style"] == style
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


@pytest.mark.parametrize("difficulty", ["beginner", "intermediate", "advanced"])
async def test_all_difficulties_accepted(db_session: AsyncSession, difficulty: str):
    """Verify every documented difficulty tier is accepted."""
    user = await create_test_user(db_session, f"lp_diff_{difficulty}@example.com")
    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/learning-profile",
                json={"preferred_difficulty": difficulty},
            )
            assert resp.status_code == 201
            assert resp.json()["preferred_difficulty"] == difficulty
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


@pytest.mark.parametrize(
    "invalid_payload",
    [
        {"preferred_explanation_style": "humorous"},
        {"preferred_difficulty": "impossible"},
        {"daily_study_goal_minutes": 4},     # Below minimum (5)
        {"daily_study_goal_minutes": 721},   # Above maximum (720)
        {"preferred_language": "A"},         # Too short (< 2)
        {"preferred_language": "L" * 51},    # Too long (> 50)
        {"learning_goals": [""]},            # Blank list entry
        {"learning_goals": ["G" * 201]},     # Exceeds item max length
        {"learning_goals": [f"Goal {i}" for i in range(21)]},        # Exceeds max 20 items
        {"subjects_of_interest": ["   "]},                           # Whitespace-only subject
        {"subjects_of_interest": ["S" * 101]},                       # Exceeds subject max length
        {"subjects_of_interest": [f"Sub {i}" for i in range(21)]},   # Exceeds max 20 items
    ],
)
async def test_invalid_create_values_return_422(db_session: AsyncSession, invalid_payload: dict):
    """Verify invalid field values fail Pydantic validation with HTTP 422."""
    user = await create_test_user(db_session, f"lp_invalid_{uuid.uuid4().hex[:8]}@example.com")
    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/learning-profile", json=invalid_payload)
            assert resp.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_invalid_update_empty_or_explicit_null_returns_422(db_session: AsyncSession):
    """Verify empty update body or explicit null values fail validation with HTTP 422."""
    user = await create_test_user(db_session, "lp_invalid_upd@example.com")
    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.post("/api/v1/learning-profile", json={})).status_code == 201

            r_empty = await client.put("/api/v1/learning-profile", json={})
            r_null = await client.put(
                "/api/v1/learning-profile",
                json={"preferred_explanation_style": None},
            )
            assert r_empty.status_code == 422
            assert r_null.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Authentication, Ownership, Isolation, and Cascade Tests
# ==============================================================================

async def test_unauthenticated_requests_rejected_with_401(async_client: AsyncClient):
    """Verify all learning-profile endpoints reject unauthenticated requests with 401."""
    assert (await async_client.post("/api/v1/learning-profile", json={})).status_code == 401
    assert (await async_client.get("/api/v1/learning-profile")).status_code == 401
    assert (await async_client.put("/api/v1/learning-profile", json={"daily_study_goal_minutes": 45})).status_code == 401
    assert (await async_client.delete("/api/v1/learning-profile")).status_code == 401


async def test_user_isolation_and_user_cascade_delete(db_session: AsyncSession):
    """Verify strict user isolation (User B cannot view/modify User A's profile) and User cascade delete."""
    user_a = await create_test_user(db_session, "lp_user_a@example.com", "User A")
    user_b = await create_test_user(db_session, "lp_user_b@example.com", "User B")

    transport = ASGITransport(app=app)

    # User A creates profile
    app.dependency_overrides[get_current_active_user] = lambda: user_a
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_a = await client.post(
            "/api/v1/learning-profile",
            json={
                "preferred_explanation_style": "detailed",
                "daily_study_goal_minutes": 120,
                "learning_goals": ["Ace biology"],
            },
        )
        assert r_a.status_code == 201
        profile_a_id = r_a.json()["id"]

    # Switch to User B: User B has no profile -> GET/PUT/DELETE return 404; POST creates User B's own profile
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/v1/learning-profile")).status_code == 404
            assert (
                await client.put("/api/v1/learning-profile", json={"daily_study_goal_minutes": 15})
            ).status_code == 404
            assert (await client.delete("/api/v1/learning-profile")).status_code == 404

            r_b = await client.post(
                "/api/v1/learning-profile",
                json={
                    "preferred_explanation_style": "simple",
                    "daily_study_goal_minutes": 25,
                },
            )
            assert r_b.status_code == 201
            assert r_b.json()["id"] != profile_a_id
            assert r_b.json()["user_id"] == str(user_b.id)
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Switch back to User A and confirm User A's profile is completely intact
    app.dependency_overrides[get_current_active_user] = lambda: user_a
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_check_a = await client.get("/api/v1/learning-profile")
            assert r_check_a.status_code == 200
            assert r_check_a.json()["id"] == profile_a_id
            assert r_check_a.json()["daily_study_goal_minutes"] == 120
            assert r_check_a.json()["learning_goals"] == ["Ace biology"]
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Verify deleting User A cascades to delete User A's learning profile
    db_user_a = (await db_session.execute(select(User).where(User.id == user_a.id))).scalar_one()
    await db_session.delete(db_user_a)
    await db_session.commit()

    orphaned = (
        await db_session.execute(
            select(StudentLearningProfile).where(StudentLearningProfile.user_id == user_a.id)
        )
    ).scalar_one_or_none()
    assert orphaned is None
