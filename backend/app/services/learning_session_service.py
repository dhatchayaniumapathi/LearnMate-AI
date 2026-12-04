"""Service layer for persistent AI Tutor Learning Sessions & Conversation History.

Phase 5.4: Learning Sessions & Conversation History.
"""
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.models.learning_session import LearningMessage, LearningSession
from app.schemas.assistant import Citation
from app.schemas.learning_session import (
    LearningMessageResponse,
    LearningMessageRole,
    LearningSessionCreateRequest,
    LearningSessionDetailResponse,
    LearningSessionMessageCreateRequest,
    LearningSessionSummaryResponse,
    LearningSessionTurnResponse,
    LearningSessionUpdateRequest,
)
from app.services.assistant.base import LLMChatRole
from app.services.tutor_service import (
    TUTOR_SYSTEM_INSTRUCTION,
    TutorInvalidQuestionError,
    TutorService,
)

logger = logging.getLogger(__name__)

DEFAULT_SESSION_TITLE = "New Learning Session"


class LearningSessionServiceError(Exception):
    """Base exception for learning session operations."""
    pass


class LearningSessionNotFoundError(LearningSessionServiceError):
    """Raised when a learning session does not exist or is not owned by the user."""
    pass


class LearningSessionConflictError(LearningSessionServiceError):
    """Raised when concurrent updates modify session history during generation."""
    pass


class LearningSessionService:
    """Manages persistent multi-turn learning sessions, history truncation, and concurrency-safe turns."""

    def __init__(
        self,
        tutor_service: Optional[TutorService] = None,
        history_max_messages: Optional[int] = None,
        history_max_chars: Optional[int] = None,
        history_max_message_chars: Optional[int] = None,
    ) -> None:
        self._tutor_service = tutor_service
        self.history_max_messages = (
            history_max_messages
            if history_max_messages is not None
            else settings.TUTOR_HISTORY_MAX_MESSAGES
        )
        self.history_max_chars = (
            history_max_chars
            if history_max_chars is not None
            else settings.TUTOR_HISTORY_MAX_CHARS
        )
        self.history_max_message_chars = (
            history_max_message_chars
            if history_max_message_chars is not None
            else settings.TUTOR_HISTORY_MAX_MESSAGE_CHARS
        )

    @property
    def tutor_service(self) -> TutorService:
        """Lazily initialize TutorService reusing Phase 5.2 personalization and RAG."""
        if self._tutor_service is None:
            self._tutor_service = TutorService()
        return self._tutor_service

    def _derive_auto_title(self, first_question: str) -> str:
        """Derive a concise readable session title from the first question."""
        cleaned = " ".join(first_question.strip().split())
        if len(cleaned) <= 80:
            return cleaned
        return cleaned[:77].rstrip() + "..."

    def _serialize_summary(self, ls: LearningSession) -> LearningSessionSummaryResponse:
        messages = ls.__dict__.get("messages") or []
        ordered = sorted(messages, key=lambda m: m.sequence_number)
        last_preview: Optional[str] = None
        if ordered:
            raw_last = ordered[-1].content.strip()
            last_preview = raw_last[:120].rstrip() + "..." if len(raw_last) > 120 else raw_last

        parsed_doc_ids = (
            [uuid.UUID(str(d)) for d in ls.document_ids]
            if ls.document_ids is not None
            else None
        )

        return LearningSessionSummaryResponse(
            id=ls.id,
            user_id=ls.user_id,
            title=ls.title,
            topic=ls.topic,
            document_ids=parsed_doc_ids,
            message_count=len(ordered),
            last_message_preview=last_preview,
            created_at=ls.created_at,
            updated_at=ls.updated_at,
        )

    def _serialize_message(self, msg: LearningMessage) -> LearningMessageResponse:
        citations_list: Optional[List[Citation]] = None
        if msg.citations is not None:
            citations_list = [Citation.model_validate(c) for c in msg.citations]
        return LearningMessageResponse(
            id=msg.id,
            session_id=msg.session_id,
            role=LearningMessageRole(msg.role),
            content=msg.content,
            citations=citations_list,
            context_found=msg.context_found,
            sequence_number=msg.sequence_number,
            created_at=msg.created_at,
        )

    def _serialize_detail(self, ls: LearningSession) -> LearningSessionDetailResponse:
        summary = self._serialize_summary(ls)
        ordered = sorted(ls.messages, key=lambda m: m.sequence_number)
        return LearningSessionDetailResponse(
            **summary.model_dump(),
            messages=[self._serialize_message(m) for m in ordered],
        )

    def _pair_history_messages(
        self,
        ordered_messages: Sequence[LearningMessage],
    ) -> List[Tuple[str, str]]:
        """Group ordered history into complete (student, tutor) text pairs."""
        pairs: List[Tuple[str, str]] = []
        pending_student: Optional[str] = None
        for msg in ordered_messages:
            if msg.role == LearningMessageRole.STUDENT.value:
                pending_student = msg.content
            elif msg.role == LearningMessageRole.TUTOR.value and pending_student is not None:
                pairs.append((pending_student, msg.content))
                pending_student = None
        return pairs

    def _truncate_single_message(self, text: str) -> str:
        if len(text) <= self.history_max_message_chars:
            return text
        if self.history_max_message_chars <= 3:
            return text[: self.history_max_message_chars]
        return text[: self.history_max_message_chars - 3].rstrip() + "..."

    def _select_bounded_pairs(
        self,
        ordered_messages: Sequence[LearningMessage],
    ) -> List[Tuple[str, str]]:
        """Truncate individual turns and drop oldest complete pairs to respect history limits."""
        pairs = self._pair_history_messages(ordered_messages)
        bounded_pairs: List[Tuple[str, str]] = [
            (self._truncate_single_message(s), self._truncate_single_message(t))
            for s, t in pairs
        ]

        max_pairs = max(0, self.history_max_messages // 2)
        if len(bounded_pairs) > max_pairs:
            bounded_pairs = bounded_pairs[-max_pairs:] if max_pairs > 0 else []

        while bounded_pairs:
            total_chars = sum(len(s) + len(t) for s, t in bounded_pairs)
            if total_chars <= self.history_max_chars:
                break
            bounded_pairs.pop(0)  # Evict oldest complete pair
        return bounded_pairs

    def build_bounded_chat_messages(
        self,
        ordered_messages: Sequence[LearningMessage],
        current_turn_prompt: str,
    ) -> List[Dict[str, str]]:
        """Build provider-neutral chat messages dropping oldest (student, tutor) pairs when over limits."""
        bounded_pairs = self._select_bounded_pairs(ordered_messages)
        messages: List[Dict[str, str]] = []
        for student_text, tutor_text in bounded_pairs:
            messages.append({"role": LLMChatRole.USER.value, "content": student_text})
            messages.append({"role": LLMChatRole.ASSISTANT.value, "content": tutor_text})

        messages.append({"role": LLMChatRole.USER.value, "content": current_turn_prompt})
        return messages

    def build_bounded_chat_contents(
        self,
        ordered_messages: Sequence[LearningMessage],
        current_turn_prompt: str,
    ) -> List[Dict[str, Any]]:
        """Build Gemini-native contents array (preserved for backwards compatibility)."""
        bounded_pairs = self._select_bounded_pairs(ordered_messages)
        contents: List[Dict[str, Any]] = []
        for student_text, tutor_text in bounded_pairs:
            contents.append({"role": "user", "parts": [{"text": student_text}]})
            contents.append({"role": "model", "parts": [{"text": tutor_text}]})

        contents.append({"role": "user", "parts": [{"text": current_turn_prompt}]})
        return contents

    async def create_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        data: LearningSessionCreateRequest,
    ) -> LearningSessionDetailResponse:
        """Create a new learning session after validating ownership of any supplied document_ids."""
        if data.document_ids:
            await self.tutor_service.rag_service._validate_document_ownership(
                session=session,
                user_id=user_id,
                document_ids=data.document_ids,
            )

        ls = LearningSession(
            user_id=user_id,
            title=data.title or DEFAULT_SESSION_TITLE,
            topic=data.topic,
            document_ids=[str(d) for d in data.document_ids] if data.document_ids else None,
        )
        session.add(ls)
        await session.commit()
        return await self.get_session(session=session, user_id=user_id, session_id=ls.id)

    async def list_sessions(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[LearningSessionSummaryResponse], int]:
        """List learning sessions owned by user_id ordered by most recently updated first."""
        count_stmt = (
            select(func.count())
            .select_from(LearningSession)
            .where(LearningSession.user_id == user_id)
        )
        total = int((await session.execute(count_stmt)).scalar_one())

        list_stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.user_id == user_id)
            .order_by(LearningSession.updated_at.desc(), LearningSession.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        sessions = list((await session.execute(list_stmt)).scalars().all())
        return [self._serialize_summary(s) for s in sessions], total

    async def get_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
    ) -> LearningSessionDetailResponse:
        """Retrieve a user-owned learning session and its ordered messages."""
        stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.id == session_id, LearningSession.user_id == user_id)
        )
        ls = (await session.execute(stmt)).scalar_one_or_none()
        if ls is None:
            raise LearningSessionNotFoundError("Learning session not found.")
        return self._serialize_detail(ls)

    async def update_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        data: LearningSessionUpdateRequest,
    ) -> LearningSessionDetailResponse:
        """Update title, topic, or scoped document_ids on a user-owned learning session."""
        stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.id == session_id, LearningSession.user_id == user_id)
        )
        ls = (await session.execute(stmt)).scalar_one_or_none()
        if ls is None:
            raise LearningSessionNotFoundError("Learning session not found.")

        fields = data.model_fields_set
        if "document_ids" in fields:
            if data.document_ids:
                await self.tutor_service.rag_service._validate_document_ownership(
                    session=session,
                    user_id=user_id,
                    document_ids=data.document_ids,
                )
                ls.document_ids = [str(d) for d in data.document_ids]
            else:
                ls.document_ids = None

        if "title" in fields and data.title:
            ls.title = data.title
        if "topic" in fields:
            ls.topic = data.topic

        ls.updated_at = datetime.now(timezone.utc)
        await session.commit()
        return await self.get_session(session=session, user_id=user_id, session_id=ls.id)

    async def delete_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
    ) -> None:
        """Delete a user-owned learning session (cascades to all LearningMessage rows)."""
        stmt = select(LearningSession).where(
            LearningSession.id == session_id,
            LearningSession.user_id == user_id,
        )
        ls = (await session.execute(stmt)).scalar_one_or_none()
        if ls is None:
            raise LearningSessionNotFoundError("Learning session not found.")

        await session.delete(ls)
        await session.commit()
        logger.info(f"Deleted learning session id={session_id} user={user_id}")

    async def send_message(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        data: LearningSessionMessageCreateRequest,
    ) -> LearningSessionTurnResponse:
        """Process a conversational turn with RAG, history context, and concurrency-safe persistence.

        Locking & Isolation Guarantees:
        - Phase A reads session snapshot & validates ownership without taking write locks.
        - Ends read transaction before RAG vector search and Gemini API network I/O.
        - Phase C acquires SELECT ... FOR UPDATE on the LearningSession row only for the final
          atomic insert, verifying expected_last_seq == current_max_seq to reject stale concurrent
          turns (409 Conflict) and prevent duplicate sequence numbers.
        """
        clean_question = (data.question or "").strip()
        if not clean_question:
            raise TutorInvalidQuestionError("Question cannot be empty.")

        # Phase A: Short read snapshot
        stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.id == session_id, LearningSession.user_id == user_id)
        )
        ls = (await session.execute(stmt)).scalar_one_or_none()
        if ls is None:
            await session.rollback()
            raise LearningSessionNotFoundError("Learning session not found.")

        effective_doc_ids: Optional[List[uuid.UUID]] = None
        if data.document_ids is not None:
            effective_doc_ids = list(data.document_ids)
        elif ls.document_ids:
            effective_doc_ids = [uuid.UUID(str(d)) for d in ls.document_ids]

        if effective_doc_ids:
            await self.tutor_service.rag_service._validate_document_ownership(
                session=session,
                user_id=user_id,
                document_ids=effective_doc_ids,
            )

        ordered_msgs = sorted(ls.messages, key=lambda m: m.sequence_number)
        history_snapshots = [
            LearningMessage(
                role=m.role,
                content=m.content,
                sequence_number=m.sequence_number,
            )
            for m in ordered_msgs
        ]
        expected_last_seq = ordered_msgs[-1].sequence_number if ordered_msgs else 0
        last_student_msg = next(
            (m.content for m in reversed(ordered_msgs) if m.role == LearningMessageRole.STUDENT.value),
            None,
        )

        personalization = await self.tutor_service._resolve_personalization(
            session=session,
            user_id=user_id,
        )

        # Build retrieval query enriched with prior student context for short follow-ups
        if last_student_msg and len(clean_question) < 120:
            retrieval_query = f"{clean_question} ({last_student_msg})"
        else:
            retrieval_query = clean_question

        effective_top_k = data.top_k or self.tutor_service.DEFAULT_TOP_K

        # Retrieve chunks using active session (read-only SELECTs), then end read tx before Gemini I/O
        chunks = await self.tutor_service.rag_service.search_service.search(
            session=session,
            user_id=user_id,
            query=retrieval_query,
            top_k=effective_top_k,
            document_ids=effective_doc_ids,
        )
        await session.rollback()

        # Phase B: Generate response with ZERO DB locks or active transactions held
        total_chars = sum(len((chunk.text or "").strip()) for chunk in chunks)
        if not chunks or total_chars < self.tutor_service.MIN_CONTEXT_CHARS:
            tutor_answer = (
                "I cannot find sufficient relevant information in your uploaded study documents "
                "to answer this question accurately. Please upload or select a document covering "
                "this topic, or rephrase your question."
            )
            citations_dicts: List[Dict[str, Any]] = []
            context_found = False
        else:
            context_block = self.tutor_service.rag_service._build_context_block(chunks)
            current_turn_prompt = self.tutor_service._build_personalized_prompt(
                question=clean_question,
                context_block=context_block,
                personalization=personalization,
            )
            chat_messages = self.build_bounded_chat_messages(
                ordered_messages=history_snapshots,
                current_turn_prompt=current_turn_prompt,
            )
            tutor_answer = await self.tutor_service.rag_service.generator_service.generate_chat(
                messages=chat_messages,
                system_instruction=TUTOR_SYSTEM_INSTRUCTION,
            )
            citations = self.tutor_service.rag_service._build_citations(chunks)
            citations_dicts = [c.model_dump(mode="json") for c in citations]
            context_found = True

        # Phase C: Lock LearningSession row strictly for atomic sequence allocation & pair insert
        lock_stmt = (
            select(LearningSession)
            .where(LearningSession.id == session_id, LearningSession.user_id == user_id)
            .with_for_update()
        )
        locked_session = (await session.execute(lock_stmt)).scalar_one_or_none()
        if locked_session is None:
            await session.rollback()
            raise LearningSessionNotFoundError("Learning session not found.")

        max_seq_stmt = select(
            func.coalesce(func.max(LearningMessage.sequence_number), 0)
        ).where(LearningMessage.session_id == session_id)
        current_max_seq = int((await session.execute(max_seq_stmt)).scalar_one())

        if current_max_seq != expected_last_seq:
            await session.rollback()
            raise LearningSessionConflictError(
                "This learning session was updated by another request while generating a response. "
                "Please retry so the tutor can respond using the latest conversation history."
            )

        student_seq = current_max_seq + 1
        tutor_seq = current_max_seq + 2

        student_msg = LearningMessage(
            session_id=locked_session.id,
            role=LearningMessageRole.STUDENT.value,
            content=clean_question,
            citations=None,
            context_found=None,
            sequence_number=student_seq,
        )
        tutor_msg = LearningMessage(
            session_id=locked_session.id,
            role=LearningMessageRole.TUTOR.value,
            content=tutor_answer,
            citations=citations_dicts,
            context_found=context_found,
            sequence_number=tutor_seq,
        )

        if expected_last_seq == 0 and locked_session.title == DEFAULT_SESSION_TITLE:
            locked_session.title = self._derive_auto_title(clean_question)
        locked_session.updated_at = datetime.now(timezone.utc)

        session.add(student_msg)
        session.add(tutor_msg)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise LearningSessionConflictError(
                "Concurrent message conflict occurred; please retry."
            ) from exc

        await session.refresh(student_msg)
        await session.refresh(tutor_msg)
        await session.refresh(locked_session)

        return LearningSessionTurnResponse(
            session_id=locked_session.id,
            title=locked_session.title,
            student_message=self._serialize_message(student_msg),
            tutor_message=self._serialize_message(tutor_msg),
            personalization=personalization,
        )
