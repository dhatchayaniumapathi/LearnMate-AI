"""Tests for Phase 5.6 SM-2 Flashcard Scheduling.

Covers:
1. Standard SM-2 algorithm calculations (quality 0-5, ease_factor floor 1.3,
   intervals 1 -> 6 -> round(interval * EF), lapse resets, UTC timestamps).
2. Review endpoint with quality scores, validation errors (422), status synchronization
   for adaptive learning compatibility, and legacy status backwards compatibility.
3. Due flashcards endpoint (/api/v1/flashcards/due): urgency ordering (most overdue first,
   then new cards), future cards excluded, include_new=false, set/doc/limit filters,
   and legacy known-card handling.
4. Sequential Alembic migration 0009 metadata verification.
5. Authentication (401) and strict cross-user isolation (404 / empty foreign results).
"""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
from typing import List, Optional
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.db.models.document import Document
from app.db.models.flashcard import Flashcard, FlashcardReview, FlashcardSet
from app.db.models.user import User
from app.main import app
from app.schemas.flashcard import FlashcardDifficulty, FlashcardReviewStatus, FlashcardType
from app.services.flashcard_service import calculate_sm2_schedule

pytestmark = pytest.mark.anyio


async def _create_user_and_doc(
    db_session: AsyncSession,
    email: str,
    filename: str = "sm2_notes.pdf",
) -> tuple[User, Document]:
    user = User(
        email=email,
        name="SM2 Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    doc = Document(
        user_id=user.id,
        filename=f"{uuid.uuid4()}.pdf",
        original_filename=filename,
        file_path=f"/tmp/{uuid.uuid4()}.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="completed",
    )
    db_session.add(doc)
    await db_session.flush()
    return user, doc


async def _create_deck_with_cards(
    db_session: AsyncSession,
    user_id: uuid.UUID,
    document_id: Optional[uuid.UUID],
    title: str,
    card_specs: List[dict],
) -> tuple[FlashcardSet, List[Flashcard]]:
    fc_set = FlashcardSet(
        user_id=user_id,
        document_id=document_id,
        title=title,
        topic="Spaced Repetition Biology",
        card_type=FlashcardType.QUESTION_ANSWER.value,
        difficulty=FlashcardDifficulty.MEDIUM.value,
    )
    db_session.add(fc_set)
    await db_session.flush()

    cards: List[Flashcard] = []
    for idx, spec in enumerate(card_specs, start=1):
        card = Flashcard(
            set_id=fc_set.id,
            front_text=f"{title} Front {idx}",
            back_text=f"{title} Back {idx}",
            card_order=idx,
        )
        if spec.get("with_review", True):
            card.review = FlashcardReview(
                user_id=user_id,
                status=spec.get("status", FlashcardReviewStatus.NEW.value),
                review_count=spec.get("review_count", 0),
                last_reviewed_at=spec.get("last_reviewed_at"),
                ease_factor=spec.get("ease_factor", 2.5),
                interval_days=spec.get("interval_days", 0),
                repetitions=spec.get("repetitions", 0),
                next_review_at=spec.get("next_review_at"),
            )
        db_session.add(card)
        cards.append(card)
    await db_session.flush()
    return fc_set, cards


# ==============================================================================
# 1. Pure SM-2 Algorithm & Migration 0009 Metadata Tests
# ==============================================================================

def test_sm2_algorithm_intervals_ease_floor_and_lapse():
    """Verify canonical SM-2 intervals (1 -> 6 -> round(interval * EF)), EF floor 1.3, and resets."""
    t0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

    # First successful review (q=4 -> EF unchanged at 2.5, rep=1, interval=1d)
    r1 = calculate_sm2_schedule(
        ease_factor=2.5, interval_days=0, repetitions=0, quality=4, reviewed_at=t0
    )
    assert r1.repetitions == 1
    assert r1.interval_days == 1
    assert r1.ease_factor == 2.5
    assert r1.status == "learning"
    assert r1.next_review_at == t0 + timedelta(days=1)
    assert r1.next_review_at.tzinfo == timezone.utc

    # Second successful review (q=5 -> EF=2.6, rep=2, interval=6d, graduates to known)
    r2 = calculate_sm2_schedule(
        ease_factor=r1.ease_factor,
        interval_days=r1.interval_days,
        repetitions=r1.repetitions,
        quality=5,
        reviewed_at=r1.next_review_at,
    )
    assert r2.repetitions == 2
    assert r2.interval_days == 6
    assert r2.ease_factor == 2.6
    assert r2.status == "known"

    # Third successful review (q=5 -> EF=2.7, interval=round(6 * 2.7)=16d, rep=3)
    r3 = calculate_sm2_schedule(
        ease_factor=r2.ease_factor,
        interval_days=r2.interval_days,
        repetitions=r2.repetitions,
        quality=5,
        reviewed_at=r2.next_review_at,
    )
    assert r3.repetitions == 3
    assert r3.ease_factor == 2.7
    assert r3.interval_days == 16
    assert r3.status == "known"

    # Lapse (q=1 -> resets repetitions=0, interval=1, status='learning', lowers EF)
    r_lapse = calculate_sm2_schedule(
        ease_factor=r3.ease_factor,
        interval_days=r3.interval_days,
        repetitions=r3.repetitions,
        quality=1,
        reviewed_at=r3.next_review_at,
    )
    assert r_lapse.repetitions == 0
    assert r_lapse.interval_days == 1
    assert r_lapse.status == "learning"
    assert r_lapse.ease_factor == 2.16

    # Repeated blackout (q=0) clamps ease_factor at minimum 1.3
    ef = 2.5
    for _ in range(5):
        res = calculate_sm2_schedule(
            ease_factor=ef, interval_days=1, repetitions=0, quality=0, reviewed_at=t0
        )
        ef = res.ease_factor
    assert ef == 1.3

    # Validation checks
    with pytest.raises(ValueError):
        calculate_sm2_schedule(2.5, 0, 0, -1, t0)
    with pytest.raises(ValueError):
        calculate_sm2_schedule(2.5, 0, 0, 6, t0)
    with pytest.raises(ValueError):
        calculate_sm2_schedule(2.5, 0, 0, True, t0)  # type: ignore[arg-type]


def test_alembic_migration_0009_chain():
    """Verify migration 0009 exists sequentially after 0008."""
    mig_path = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "0009_add_sm2_flashcard_scheduling.py"
    )
    assert mig_path.exists()
    spec = importlib.util.spec_from_file_location("mig_0009", mig_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "0009_add_sm2_flashcard_scheduling"
    assert mod.down_revision == "0008_create_learning_sessions_and_messages"


# ==============================================================================
# 2. API SM-2 Review & Validation Tests
# ==============================================================================

async def test_api_sm2_review_progression_validation_and_backwards_compatibility(
    db_session: AsyncSession,
):
    """Verify PATCH /review supports quality 0-5, syncs status/due_cards, validates bounds, and keeps status mode."""
    user, doc = await _create_user_and_doc(db_session, "sm2_review@example.com")
    fc_set, cards = await _create_deck_with_cards(
        db_session,
        user.id,
        doc.id,
        "Cell Bio SM2",
        [{"status": "new"}, {"status": "new"}],
    )
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Initial progress: 2 due, 2 new
            p0 = (await client.get(f"/api/v1/flashcards/{fc_set.id}/progress")).json()
            assert p0["due_cards"] == 2
            assert p0["new_cards"] == 2

            # Review card 0 with quality=4 (first pass: learning, rep=1, interval=1, not due now)
            r1 = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"quality": 4},
            )
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["status"] == "learning"
            assert d1["repetitions"] == 1
            assert d1["interval_days"] == 1
            assert d1["ease_factor"] == 2.5
            assert d1["review_count"] == 1
            assert d1["next_review_at"] is not None
            assert d1["is_due"] is False

            # Progress now shows 1 due (only card 1)
            p1 = (await client.get(f"/api/v1/flashcards/{fc_set.id}/progress")).json()
            assert p1["due_cards"] == 1
            assert p1["learning_cards"] == 1

            # Second pass on card 0 with quality=5 -> graduates to known (rep=2, interval=6, EF=2.6)
            r2 = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"quality": 5},
            )
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["status"] == "known"
            assert d2["repetitions"] == 2
            assert d2["interval_days"] == 6
            assert d2["ease_factor"] == 2.6
            assert d2["review_count"] == 2

            # Failed recall on card 0 (quality=1) -> resets rep=0, interval=1, status='learning'
            r3 = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"quality": 1},
            )
            assert r3.status_code == 200
            d3 = r3.json()
            assert d3["status"] == "learning"
            assert d3["repetitions"] == 0
            assert d3["interval_days"] == 1
            assert d3["ease_factor"] == 2.06

            # Legacy status-only review still works on card 1
            r_legacy = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[1].id}/review",
                json={"status": "known"},
            )
            assert r_legacy.status_code == 200
            assert r_legacy.json()["status"] == "known"
            assert r_legacy.json()["is_due"] is False

            # Validation rejections -> 422
            for bad_payload in (
                {},
                {"quality": -1},
                {"quality": 6},
                {"quality": True},
                {"status": "invalid"},
            ):
                bad_resp = await client.patch(
                    f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                    json=bad_payload,
                )
                assert bad_resp.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# 3. Due Flashcards Selection & Ordering Tests
# ==============================================================================

async def test_api_due_flashcards_ordering_filters_and_legacy_compatibility(
    db_session: AsyncSession,
):
    """Verify GET /due orders overdue earliest-first, handles include_new/filters, and excludes future/legacy known."""
    now = datetime.now(timezone.utc)
    user, doc1 = await _create_user_and_doc(db_session, "sm2_due@example.com", "doc1.pdf")
    doc2 = Document(
        user_id=user.id,
        filename=f"{uuid.uuid4()}.pdf",
        original_filename="doc2.pdf",
        file_path=f"/tmp/{uuid.uuid4()}.pdf",
        file_type="pdf",
        file_size=512,
        processing_status="completed",
    )
    db_session.add(doc2)
    await db_session.flush()

    set1, cards1 = await _create_deck_with_cards(
        db_session,
        user.id,
        doc1.id,
        "Deck One",
        [
            # 0: Future card (NOT due)
            {
                "status": "known",
                "review_count": 2,
                "repetitions": 2,
                "interval_days": 6,
                "next_review_at": now + timedelta(days=3),
            },
            # 1: New card (due after overdue)
            {"status": "new", "review_count": 0, "next_review_at": None},
            # 2: Overdue card (-1 hour)
            {
                "status": "learning",
                "review_count": 1,
                "repetitions": 1,
                "interval_days": 1,
                "next_review_at": now - timedelta(hours=1),
            },
            # 3: Legacy pre-SM2 'known' card with null next_review_at (NOT due)
            {"status": "known", "review_count": 2, "next_review_at": None},
        ],
    )
    set2, cards2 = await _create_deck_with_cards(
        db_session,
        user.id,
        doc2.id,
        "Deck Two",
        [
            # 0: Most overdue card (-2 days)
            {
                "status": "known",
                "review_count": 3,
                "repetitions": 2,
                "interval_days": 6,
                "next_review_at": now - timedelta(days=2),
            },
            # 1: Card without FlashcardReview row at all (due as new)
            {"with_review": False},
        ],
    )
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # All due cards: expected order = set2.card0 (-2d), set1.card2 (-1h), set1.card1 (new), set2.card1 (no review)
            r_all = await client.get("/api/v1/flashcards/due")
            assert r_all.status_code == 200
            body = r_all.json()
            assert body["total_due"] == 4
            assert body["returned_count"] == 4
            returned_ids = [c["id"] for c in body["cards"]]
            assert returned_ids == [
                str(cards2[0].id),
                str(cards1[2].id),
                str(cards1[1].id),
                str(cards2[1].id),
            ]
            assert body["cards"][0]["set_title"] == "Deck Two"
            assert body["cards"][0]["topic"] == "Spaced Repetition Biology"
            assert all(c["is_due"] is True for c in body["cards"])

            # include_new=false excludes unreviewed cards (set1.card1 and set2.card1)
            r_no_new = await client.get("/api/v1/flashcards/due?include_new=false")
            assert r_no_new.status_code == 200
            assert r_no_new.json()["total_due"] == 2
            assert [c["id"] for c in r_no_new.json()["cards"]] == [
                str(cards2[0].id),
                str(cards1[2].id),
            ]

            # Filter by set_id & limit
            r_set1 = await client.get(f"/api/v1/flashcards/due?set_id={set1.id}&limit=1")
            assert r_set1.status_code == 200
            assert r_set1.json()["total_due"] == 2
            assert r_set1.json()["returned_count"] == 1
            assert r_set1.json()["cards"][0]["id"] == str(cards1[2].id)

            # Filter by document_id
            r_doc2 = await client.get(f"/api/v1/flashcards/due?document_id={doc2.id}")
            assert r_doc2.status_code == 200
            assert r_doc2.json()["total_due"] == 2
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# 4. Authentication & Cross-User Isolation Tests
# ==============================================================================

async def test_sm2_due_and_review_authentication_and_cross_user_isolation(
    db_session: AsyncSession,
):
    """Verify unauthenticated 401 and strict user isolation on /due and /review."""
    user_a, doc_a = await _create_user_and_doc(db_session, "sm2_iso_a@example.com")
    user_b, _ = await _create_user_and_doc(db_session, "sm2_iso_b@example.com")
    set_a, cards_a = await _create_deck_with_cards(
        db_session,
        user_a.id,
        doc_a.id,
        "User A Deck",
        [{"status": "new"}],
    )
    await db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/api/v1/flashcards/due")).status_code == 401

    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # User B sees 0 due cards
            r_due_b = await client.get("/api/v1/flashcards/due")
            assert r_due_b.status_code == 200
            assert r_due_b.json()["total_due"] == 0
            assert r_due_b.json()["cards"] == []

            # Probing User A's set_id or document_id returns 404
            assert (await client.get(f"/api/v1/flashcards/due?set_id={set_a.id}")).status_code == 404
            assert (await client.get(f"/api/v1/flashcards/due?document_id={doc_a.id}")).status_code == 404

            # Reviewing User A's card with quality returns 404
            r_rev_foreign = await client.patch(
                f"/api/v1/flashcards/{set_a.id}/cards/{cards_a[0].id}/review",
                json={"quality": 5},
            )
            assert r_rev_foreign.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
