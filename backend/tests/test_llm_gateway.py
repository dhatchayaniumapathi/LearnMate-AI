"""Tests for Phase 5 LLM Gateway Foundation.

Covers:
1. Provider registration, default selection, and validation (LLMProviderRegistry / get_llm_provider).
2. Provider-neutral chat message validation (normalize_chat_messages).
3. GeminiGeneratorService adaptation (normalized user/assistant -> Gemini user/model + parts,
   plus legacy parts backwards compatibility and generate() regression).
4. Consumer decoupling (AssistantRAGService, LearningSessionService, QuizEvaluationService)
   working against custom BaseLLMProvider implementations without Gemini coupling.
"""
import json
from typing import Any, Dict, List, Mapping, Optional, Sequence
import uuid

import httpx
import pytest

from app.core.config import settings
from app.db.models.learning_session import LearningMessage
from app.schemas.learning_session import LearningMessageRole
from app.schemas.quiz import QuizQuestionType
from app.services.assistant import (
    AssistantGenerationError,
    AssistantRAGService,
    BaseLLMProvider,
    GeminiGeneratorService,
    LLMChatRole,
    LLMProviderRegistry,
    UnsupportedLLMProviderError,
    get_llm_provider,
    normalize_chat_messages,
)
from app.services.learning_session_service import LearningSessionService
from app.services.quiz_evaluation_service import QuizEvaluationService


class _FakeCustomLLMProvider(BaseLLMProvider):
    """Minimal in-memory BaseLLMProvider used to verify registry & consumer decoupling."""

    def __init__(self, model_name: str = "fake-model-v1") -> None:
        self._model_name = model_name
        self.generate_calls: List[Dict[str, Optional[str]]] = []
        self.chat_calls: List[Dict[str, Any]] = []

    @property
    def provider_name(self) -> str:
        return "fake_custom"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
    ) -> str:
        self.generate_calls.append({"prompt": prompt, "system_instruction": system_instruction})
        return '{"is_correct": true, "feedback": "Graded by custom LLM provider."}'

    async def generate_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        system_instruction: Optional[str] = None,
    ) -> str:
        normalized = normalize_chat_messages(messages)
        self.chat_calls.append({"messages": normalized, "system_instruction": system_instruction})
        return "Custom provider chat answer"


# ==============================================================================
# 1. Registry & Provider Selection Tests
# ==============================================================================

def test_registry_default_gemini_provider(monkeypatch: pytest.MonkeyPatch):
    """Verify 'gemini' is registered by default and returned by get_llm_provider()."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gateway-key")

    assert "gemini" in LLMProviderRegistry.list_providers()
    provider = get_llm_provider()
    assert isinstance(provider, BaseLLMProvider)
    assert isinstance(provider, GeminiGeneratorService)
    assert provider.provider_name == "gemini"
    assert provider.model_name == settings.ASSISTANT_MODEL


def test_registry_custom_provider_registration_and_selection(monkeypatch: pytest.MonkeyPatch):
    """Verify registering and selecting a custom BaseLLMProvider via registry & settings."""
    original_registry = dict(LLMProviderRegistry._registry)
    try:
        LLMProviderRegistry.register("Fake_Custom", _FakeCustomLLMProvider)
        assert "fake_custom" in LLMProviderRegistry.list_providers()

        explicit = get_llm_provider("FAKE_CUSTOM", model_name="fake-v2")
        assert isinstance(explicit, _FakeCustomLLMProvider)
        assert explicit.provider_name == "fake_custom"
        assert explicit.model_name == "fake-v2"

        monkeypatch.setattr(settings, "LLM_PROVIDER", "fake_custom")
        from_settings = get_llm_provider()
        assert isinstance(from_settings, _FakeCustomLLMProvider)
    finally:
        LLMProviderRegistry._registry = original_registry


def test_registry_validation_and_unknown_provider():
    """Verify registry rejects invalid registrations and unknown provider names."""
    with pytest.raises(ValueError):
        LLMProviderRegistry.register("   ", _FakeCustomLLMProvider)

    with pytest.raises(TypeError):
        LLMProviderRegistry.register("not_a_provider", dict)  # type: ignore[arg-type]

    with pytest.raises(UnsupportedLLMProviderError) as exc_info:
        get_llm_provider("nonexistent_provider")
    assert "nonexistent_provider" in str(exc_info.value)


# ==============================================================================
# 2. Normalized Chat Message Validation Tests
# ==============================================================================

def test_normalize_chat_messages_validation():
    """Verify standardized user/assistant message validation."""
    normalized = normalize_chat_messages(
        [
            {"role": "USER", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
        ]
    )
    assert normalized == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi there"},
    ]

    with pytest.raises(ValueError):
        normalize_chat_messages([])

    with pytest.raises(ValueError):
        normalize_chat_messages([{"role": "model", "content": "Legacy role rejected"}])

    with pytest.raises(ValueError):
        normalize_chat_messages([{"role": "user", "content": "   "}])


# ==============================================================================
# 3. Gemini Adapter Normalization & Backwards Compatibility Tests
# ==============================================================================

async def test_gemini_adapter_normalizes_assistant_messages_and_preserves_legacy():
    """Verify GeminiGeneratorService converts normalized messages and keeps generate/legacy parts working."""
    captured_payloads: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "Gemini OK"}]}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gen = GeminiGeneratorService(api_key="test-key", http_client=client)

        # Normalized user/assistant format -> Gemini user/model + parts
        out1 = await gen.generate_chat(
            messages=[
                {"role": LLMChatRole.USER.value, "content": "Explain ATP."},
                {"role": LLMChatRole.ASSISTANT.value, "content": "ATP stores cellular energy."},
                {"role": LLMChatRole.USER.value, "content": "Give an example."},
            ],
            system_instruction="Be concise.",
        )
        assert out1 == "Gemini OK"
        assert [t["role"] for t in captured_payloads[0]["contents"]] == ["user", "model", "user"]
        assert captured_payloads[0]["contents"][1]["parts"] == [
            {"text": "ATP stores cellular energy."}
        ]
        assert captured_payloads[0]["system_instruction"] == {"parts": [{"text": "Be concise."}]}

        # Legacy Gemini parts format still works
        out2 = await gen.generate_chat(
            messages=[
                {"role": "user", "parts": [{"text": "Legacy question"}]},
                {"role": "model", "parts": [{"text": "Legacy answer"}]},
            ]
        )
        assert out2 == "Gemini OK"
        assert [t["role"] for t in captured_payloads[1]["contents"]] == ["user", "model"]

        # Single-turn generate() unchanged
        out3 = await gen.generate("Single prompt", system_instruction="System")
        assert out3 == "Gemini OK"
        assert captured_payloads[2]["contents"] == [{"role": "user", "parts": [{"text": "Single prompt"}]}]

        # Invalid normalized roles or empty content raise AssistantGenerationError
        with pytest.raises(AssistantGenerationError):
            await gen.generate_chat([{"role": "system", "content": "Bad role"}])
        with pytest.raises(AssistantGenerationError):
            await gen.generate_chat([{"role": "assistant", "content": "   "}])


# ==============================================================================
# 4. Consumer Decoupling Tests
# ==============================================================================

async def test_consumers_work_with_custom_base_llm_provider(monkeypatch: pytest.MonkeyPatch):
    """Verify RAG, LearningSessionService, and QuizEvaluationService decouple from Gemini."""
    original_registry = dict(LLMProviderRegistry._registry)
    try:
        LLMProviderRegistry.register("fake_custom", _FakeCustomLLMProvider)
        monkeypatch.setattr(settings, "LLM_PROVIDER", "fake_custom")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "")  # Prove Gemini key is not required

        # 1. AssistantRAGService lazily resolves provider from LLMProviderRegistry
        rag = AssistantRAGService()
        assert isinstance(rag.generator_service, _FakeCustomLLMProvider)

        # 2. LearningSessionService builds provider-neutral user/assistant chat messages
        ls_svc = LearningSessionService(history_max_messages=4, history_max_chars=500)
        history = [
            LearningMessage(
                id=uuid.uuid4(),
                session_id=uuid.uuid4(),
                role=LearningMessageRole.STUDENT.value,
                content="Q1",
                sequence_number=1,
            ),
            LearningMessage(
                id=uuid.uuid4(),
                session_id=uuid.uuid4(),
                role=LearningMessageRole.TUTOR.value,
                content="A1",
                sequence_number=2,
            ),
        ]
        neutral_msgs = ls_svc.build_bounded_chat_messages(history, current_turn_prompt="Q2 prompt")
        assert neutral_msgs == [
            {"role": "user", "content": "Q1"},
            {"role": "assistant", "content": "A1"},
            {"role": "user", "content": "Q2 prompt"},
        ]

        # And passing neutral messages to the resolved custom provider works seamlessly
        reply = await rag.generator_service.generate_chat(neutral_msgs, system_instruction="Tutor")
        assert reply == "Custom provider chat answer"
        assert rag.generator_service.chat_calls[0]["messages"] == neutral_msgs

        # 3. QuizEvaluationService uses BaseLLMProvider for borderline short-answer grading
        eval_svc = QuizEvaluationService(enable_llm_short_answer_grading=True)
        resolved_gen = eval_svc._get_optional_generator()
        assert isinstance(resolved_gen, _FakeCustomLLMProvider)

        class _MockQuestion:
            question_type = QuizQuestionType.SHORT_ANSWER.value
            question_text = "What does mitochondria produce?"
            correct_answer = "ATP energy currency"
            key_concepts = ["ATP", "cellular respiration", "energy"]
            explanation = "Mitochondria generate ATP."

        is_correct, feedback = await eval_svc._grade_short_answer_with_llm(
            generator=resolved_gen,
            question=_MockQuestion(),  # type: ignore[arg-type]
            student_answer="It creates cellular energy molecules",
        ) or (False, "")
        assert is_correct is True
        assert "custom LLM provider" in feedback
    finally:
        LLMProviderRegistry._registry = original_registry
