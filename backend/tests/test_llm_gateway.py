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
    AnthropicGeneratorService,
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRAGService,
    AssistantRateLimitError,
    AssistantSafetyBlockError,
    AssistantServiceUnavailableError,
    BaseLLMProvider,
    GeminiGeneratorService,
    GroqGeneratorService,
    LLMChatRole,
    LLMProviderRegistry,
    OpenAIGeneratorService,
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


# ==============================================================================
# 5. Multi-Provider Gateway Tests (Groq, Anthropic Claude, OpenAI)
# ==============================================================================

def test_registry_multi_provider_selection_and_claude_alias(monkeypatch: pytest.MonkeyPatch):
    """Verify Groq, Anthropic (and 'claude' alias), and OpenAI register with independent defaults."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_key")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-test-key")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-openai-test-key")

    providers = LLMProviderRegistry.list_providers()
    assert {"anthropic", "gemini", "groq", "openai"}.issubset(set(providers))

    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    groq = get_llm_provider()
    assert isinstance(groq, GroqGeneratorService)
    assert groq.provider_name == "groq"
    assert groq.model_name == settings.GROQ_MODEL

    monkeypatch.setattr(settings, "LLM_PROVIDER", "claude")
    claude = get_llm_provider()
    assert isinstance(claude, AnthropicGeneratorService)
    assert claude.provider_name == "anthropic"
    assert claude.model_name == settings.ANTHROPIC_MODEL

    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    openai = get_llm_provider()
    assert isinstance(openai, OpenAIGeneratorService)
    assert openai.provider_name == "openai"
    assert openai.model_name == settings.OPENAI_MODEL

    # Consumers resolve active non-Gemini providers lazily without GEMINI_API_KEY
    rag = AssistantRAGService()
    assert isinstance(rag.generator_service, OpenAIGeneratorService)


@pytest.mark.parametrize(
    ("provider_name", "cls", "setting_attr", "expected_msg"),
    [
        ("groq", GroqGeneratorService, "GROQ_API_KEY", "GROQ_API_KEY"),
        ("anthropic", AnthropicGeneratorService, "ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
        ("claude", AnthropicGeneratorService, "ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
        ("openai", OpenAIGeneratorService, "OPENAI_API_KEY", "OPENAI_API_KEY"),
    ],
)
def test_multi_provider_missing_api_key_guards(
    monkeypatch: pytest.MonkeyPatch,
    provider_name: str,
    cls: type[BaseLLMProvider],
    setting_attr: str,
    expected_msg: str,
):
    """Verify every registered provider fails fast with AssistantMissingAPIKeyError when unconfigured."""
    monkeypatch.setattr(settings, setting_attr, "")
    with pytest.raises(AssistantMissingAPIKeyError, match=expected_msg):
        get_llm_provider(provider_name)
    with pytest.raises(AssistantMissingAPIKeyError, match=expected_msg):
        cls(api_key="   ")


async def test_openai_and_groq_chat_completions_adapter():
    """Verify OpenAI and Groq adapters format /chat/completions payloads, headers, and refusals."""
    requests_seen: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "body": body,
            }
        )
        if body.get("messages", [{}])[-1].get("content") == "trigger_content_filter":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": "content_filter"}]},
            )
        if body.get("messages", [{}])[-1].get("content") == "trigger_refusal":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": None, "refusal": "Policy refusal"}, "finish_reason": "stop"}]},
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "  Provider answer  "}, "finish_reason": "stop"}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        groq = GroqGeneratorService(api_key="gsk_secret", model_name="llama-3.3-70b-versatile", http_client=client)
        out_groq = await groq.generate_chat(
            messages=[
                {"role": "user", "content": "What is glycolysis?"},
                {"role": "assistant", "content": "Breakdown of glucose."},
                {"role": "user", "content": "Where does it occur?"},
            ],
            system_instruction="Tutor concisely.",
        )
        assert out_groq == "Provider answer"
        assert requests_seen[0]["url"] == "https://api.groq.com/openai/v1/chat/completions"
        assert requests_seen[0]["auth"] == "Bearer gsk_secret"
        assert requests_seen[0]["body"]["model"] == "llama-3.3-70b-versatile"
        assert requests_seen[0]["body"]["messages"] == [
            {"role": "system", "content": "Tutor concisely."},
            {"role": "user", "content": "What is glycolysis?"},
            {"role": "assistant", "content": "Breakdown of glucose."},
            {"role": "user", "content": "Where does it occur?"},
        ]

        openai = OpenAIGeneratorService(api_key="sk-openai-secret", model_name="gpt-4o-mini", http_client=client)
        out_openai = await openai.generate("Summarize photosynthesis.", system_instruction="Be precise.")
        assert out_openai == "Provider answer"
        assert requests_seen[1]["url"] == "https://api.openai.com/v1/chat/completions"
        assert requests_seen[1]["auth"] == "Bearer sk-openai-secret"
        assert requests_seen[1]["body"]["messages"] == [
            {"role": "system", "content": "Be precise."},
            {"role": "user", "content": "Summarize photosynthesis."},
        ]

        with pytest.raises(AssistantSafetyBlockError):
            await openai.generate("trigger_content_filter")
        with pytest.raises(AssistantSafetyBlockError):
            await groq.generate("trigger_refusal")


async def test_anthropic_messages_adapter():
    """Verify Anthropic adapter targets /v1/messages with x-api-key, top-level system, and blocks."""
    captured: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured.append(
            {
                "url": str(request.url),
                "api_key": request.headers.get("x-api-key"),
                "version": request.headers.get("anthropic-version"),
                "body": body,
            }
        )
        if body["messages"][-1]["content"] == "trigger_refusal":
            return httpx.Response(200, json={"stop_reason": "refusal", "content": []})
        return httpx.Response(
            200,
            json={
                "stop_reason": "end_turn",
                "content": [
                    {"type": "text", "text": "Part 1. "},
                    {"type": "text", "text": "Part 2."},
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        claude = AnthropicGeneratorService(
            api_key="sk-ant-secret",
            model_name="claude-3-5-haiku-latest",
            http_client=client,
        )
        reply = await claude.generate_chat(
            messages=[
                {"role": "user", "content": "Define osmosis."},
                {"role": "assistant", "content": "Water movement across a membrane."},
                {"role": "user", "content": "Which direction?"},
            ],
            system_instruction="Be Socratic.",
        )
        assert reply == "Part 1. Part 2."
        assert captured[0]["url"] == "https://api.anthropic.com/v1/messages"
        assert captured[0]["api_key"] == "sk-ant-secret"
        assert captured[0]["version"] == "2023-06-01"
        assert captured[0]["body"]["system"] == "Be Socratic."
        assert captured[0]["body"]["messages"] == [
            {"role": "user", "content": "Define osmosis."},
            {"role": "assistant", "content": "Water movement across a membrane."},
            {"role": "user", "content": "Which direction?"},
        ]

        with pytest.raises(AssistantSafetyBlockError):
            await claude.generate("trigger_refusal")


@pytest.mark.parametrize(
    ("status_code", "expected_exc"),
    [
        (401, AssistantAuthenticationError),
        (403, AssistantAuthenticationError),
        (429, AssistantRateLimitError),
        (503, AssistantServiceUnavailableError),
        (400, AssistantAPIError),
    ],
)
async def test_multi_provider_error_mapping_and_secret_redaction(
    status_code: int,
    expected_exc: type[AssistantAPIError],
):
    """Verify upstream HTTP errors map consistently and never leak API keys."""
    secret_key = "super-secret-provider-key"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={"error": {"message": f"Rejected credential {secret_key}"}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for provider in (
            OpenAIGeneratorService(api_key=secret_key, http_client=client),
            GroqGeneratorService(api_key=secret_key, http_client=client),
            AnthropicGeneratorService(api_key=secret_key, http_client=client),
        ):
            with pytest.raises(expected_exc) as exc_info:
                await provider.generate("Hello")
            assert secret_key not in str(exc_info.value)
            assert "[REDACTED]" in str(exc_info.value)
            assert exc_info.value.status_code == status_code


async def test_multi_provider_network_and_malformed_response_errors():
    """Verify network failures and malformed JSON map to domain exceptions."""
    def network_fail(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    async with httpx.AsyncClient(transport=httpx.MockTransport(network_fail)) as client:
        groq = GroqGeneratorService(api_key="gsk_key", http_client=client)
        with pytest.raises(AssistantServiceUnavailableError):
            await groq.generate("Hello")

    def bad_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_json)) as client:
        claude = AnthropicGeneratorService(api_key="sk-ant-key", http_client=client)
        with pytest.raises(AssistantGenerationError):
            await claude.generate("Hello")
