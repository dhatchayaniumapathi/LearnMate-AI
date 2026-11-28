"""Comprehensive unit tests for the embedding provider layer.

Stage 2, Process 6: Vector Database Integration (Step 4).
Tests mathematical validation, deterministic mock provider, Gemini provider
using httpx.MockTransport (0 network calls), factory, and ChromaDB integration.
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List
import httpx
import pytest

from app.core.config import settings
from app.services.vector.chroma_client import (
    ChromaClientManager,
    CollectionConfigurationMismatchError,
    get_chroma_client,
    validate_collection_for_provider,
)
from app.services.vector.embeddings import (
    EmbeddingAPIError,
    EmbeddingAuthenticationError,
    EmbeddingDimensionMismatchError,
    EmbeddingProviderRegistry,
    EmbeddingRateLimitError,
    EmbeddingServiceUnavailableError,
    EmbeddingTaskType,
    GeminiEmbeddingProvider,
    InvalidEmbeddingResponseError,
    MissingAPIKeyError,
    MockEmbeddingProvider,
    UnsupportedEmbeddingProviderError,
    get_embedding_provider,
    normalize_l2,
    validate_embedding_vector,
)


# ==============================================================================
# Group 1: Mathematical Validation & Zero-Vector Guard
# ==============================================================================

def test_validate_vector_valid_normalized():
    """Verify that a finite, non-zero, L2-normalized vector passes validation."""
    vec = [1.0 / math.sqrt(768)] * 768
    validate_embedding_vector(vec, expected_dimension=768, require_normalized=True)


def test_validate_vector_rejects_dimension_mismatch():
    """Verify that vector lengths differing from expected dimension raise EmbeddingDimensionMismatchError."""
    short_vec = [1.0 / math.sqrt(767)] * 767
    long_vec = [1.0 / math.sqrt(769)] * 769

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_short:
        validate_embedding_vector(short_vec, expected_dimension=768)
    assert "expected 768, got 767" in str(exc_short.value)

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_long:
        validate_embedding_vector(long_vec, expected_dimension=768)
    assert "expected 768, got 769" in str(exc_long.value)


def test_validate_vector_rejects_nan_and_inf():
    """Verify that vector containing NaN, +Inf, or -Inf raises InvalidEmbeddingResponseError."""
    vec_nan = [0.1] * 768
    vec_nan[42] = float("nan")
    with pytest.raises(InvalidEmbeddingResponseError) as exc_nan:
        validate_embedding_vector(vec_nan, expected_dimension=768, require_normalized=False)
    assert "invalid non-finite value" in str(exc_nan.value)

    vec_inf = [0.1] * 768
    vec_inf[100] = float("inf")
    with pytest.raises(InvalidEmbeddingResponseError) as exc_inf:
        validate_embedding_vector(vec_inf, expected_dimension=768, require_normalized=False)
    assert "invalid non-finite value" in str(exc_inf.value)


def test_validate_vector_rejects_zero_vector():
    """Verify that an all-zero or near-zero vector raises InvalidEmbeddingResponseError."""
    zero_vec = [0.0] * 768
    with pytest.raises(InvalidEmbeddingResponseError) as exc_info:
        validate_embedding_vector(zero_vec, expected_dimension=768, require_normalized=False)
    assert "zero magnitude" in str(exc_info.value)


def test_validate_vector_rejects_unnormalized():
    """Verify that an unnormalized vector raises InvalidEmbeddingResponseError when require_normalized=True."""
    unnorm_vec = [2.0 / math.sqrt(768)] * 768  # norm is 2.0
    with pytest.raises(InvalidEmbeddingResponseError) as exc_info:
        validate_embedding_vector(unnorm_vec, expected_dimension=768, require_normalized=True)
    assert "not L2-normalized" in str(exc_info.value)


def test_normalize_l2_zero_vector_rejection():
    """Verify that normalize_l2 rejects zero-magnitude input instead of dividing by zero."""
    zero_vec = [0.0] * 768
    with pytest.raises(InvalidEmbeddingResponseError) as exc_info:
        normalize_l2(zero_vec)
    assert "Cannot L2-normalize zero-magnitude vector" in str(exc_info.value)


def test_normalize_l2_success():
    """Verify normalize_l2 correctly scales vector to unit length."""
    raw = [3.0, 4.0]
    normalized = normalize_l2(raw)
    assert pytest.approx(normalized[0], rel=1e-5) == 0.6
    assert pytest.approx(normalized[1], rel=1e-5) == 0.8
    assert pytest.approx(math.sqrt(sum(x * x for x in normalized)), rel=1e-5) == 1.0


# ==============================================================================
# Group 2: Mock Provider Identity & Determinism
# ==============================================================================

def test_mock_provider_identity():
    """Verify mock provider identity adheres to mock / mock-deterministic-v1."""
    provider = MockEmbeddingProvider()
    assert provider.provider_name == "mock"
    assert provider.model_name == "mock-deterministic-v1"
    assert provider.dimension == settings.EMBEDDING_DIMENSION


@pytest.mark.asyncio
async def test_mock_provider_reproducibility():
    """Verify identical texts produce bitwise-identical vectors for documents and queries."""
    provider = MockEmbeddingProvider()
    sample_text = "LearnMate AI student study notes on biology."

    doc_vec1 = (await provider.embed_documents([sample_text]))[0]
    doc_vec2 = (await provider.embed_documents([sample_text]))[0]
    assert doc_vec1 == doc_vec2

    query_vec1 = await provider.embed_query(sample_text)
    query_vec2 = await provider.embed_query(sample_text)
    assert query_vec1 == query_vec2


@pytest.mark.asyncio
async def test_mock_provider_distinct_texts():
    """Verify distinct texts produce distinct vectors with positive cosine distance."""
    provider = MockEmbeddingProvider()
    v1 = await provider.embed_query("Quantum physics concepts")
    v2 = await provider.embed_query("Culinary recipes for Italian pasta")

    assert v1 != v2
    dot_product = sum(a * b for a, b in zip(v1, v2))
    # Dot product should be strictly less than 1.0 (distinct vectors)
    assert dot_product < 0.95


@pytest.mark.asyncio
async def test_mock_provider_all_vectors_non_zero_and_normalized():
    """Verify all vectors generated by mock provider are valid, non-zero, and unit length."""
    provider = MockEmbeddingProvider()
    texts = ["Sample A", "Sample B", "Sample C"]
    vectors = await provider.embed_documents(texts)
    assert len(vectors) == 3

    for vec in vectors:
        validate_embedding_vector(vec, expected_dimension=768, require_normalized=True)
        norm = math.sqrt(sum(x * x for x in vec))
        assert pytest.approx(norm, rel=1e-5) == 1.0


@pytest.mark.asyncio
async def test_mock_provider_configurable_dimension():
    """Verify mock provider honors custom configured dimensions."""
    provider_384 = MockEmbeddingProvider(dimension=384)
    assert provider_384.dimension == 384
    v_384 = await provider_384.embed_query("Test dimension 384")
    assert len(v_384) == 384
    validate_embedding_vector(v_384, expected_dimension=384, require_normalized=True)


@pytest.mark.asyncio
async def test_mock_provider_batch_documents_order_and_empty():
    """Verify batch document embedding order preservation and empty list handling."""
    provider = MockEmbeddingProvider()
    assert await provider.embed_documents([]) == []

    texts = [f"Chunk number {i}" for i in range(10)]
    batch_vectors = await provider.embed_documents(texts)
    assert len(batch_vectors) == 10

    for i, t in enumerate(texts):
        single_vec = (await provider.embed_documents([t]))[0]
        assert batch_vectors[i] == single_vec


# ==============================================================================
# Group 3: Gemini Provider Credentials & Mock Transport (Zero network calls)
# ==============================================================================

def test_gemini_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch):
    """Verify instantiating GeminiEmbeddingProvider without API key raises MissingAPIKeyError."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    with pytest.raises(MissingAPIKeyError) as exc_info:
        GeminiEmbeddingProvider(api_key=None)
    assert "Gemini API key is not configured" in str(exc_info.value)


@pytest.mark.asyncio
async def test_gemini_credentials_never_in_url():
    """Verify Gemini request uses x-goog-api-key header and never leaks key in URL query string."""
    captured_requests: List[httpx.Request] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "embedding": {
                    "values": [1.0 / math.sqrt(768)] * 768
                }
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(
        api_key="secret-api-key-12345",
        http_client=client,
    )

    await provider.embed_query("Test query")

    assert len(captured_requests) == 1
    req = captured_requests[0]
    # Assert key is NOT in query string
    assert "key=" not in str(req.url)
    assert "secret-api-key-12345" not in str(req.url)
    # Assert key IS in header
    assert req.headers.get("x-goog-api-key") == "secret-api-key-12345"


@pytest.mark.asyncio
async def test_gemini_batch_embed_success():
    """Verify batchEmbedContents payload formatting, response parsing, and normalization."""
    captured_requests: List[httpx.Request] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        req_data = json.loads(request.content)
        req_count = len(req_data["requests"])
        # Return mock unnormalized vectors with norm 2.0 to test normalization
        mock_embeddings = [
            {"values": [2.0 / math.sqrt(768)] * 768}
            for _ in range(req_count)
        ]
        return httpx.Response(200, json={"embeddings": mock_embeddings})

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key="test-key", http_client=client)

    vectors = await provider.embed_documents(["Chunk 1", "Chunk 2"])

    assert len(vectors) == 2
    assert len(captured_requests) == 1
    req_body = json.loads(captured_requests[0].content)

    assert len(req_body["requests"]) == 2
    first_req = req_body["requests"][0]
    assert first_req["model"] == "models/gemini-embedding-001"
    assert first_req["taskType"] == "RETRIEVAL_DOCUMENT"
    assert first_req["outputDimensionality"] == 768
    assert first_req["content"]["parts"][0]["text"] == "Chunk 1"

    # Verify returned vectors are normalized to unit length
    for vec in vectors:
        norm = math.sqrt(sum(x * x for x in vec))
        assert pytest.approx(norm, rel=1e-5) == 1.0


@pytest.mark.asyncio
async def test_gemini_query_embed_success():
    """Verify embedContent payload formatting for search query."""
    captured_requests: List[httpx.Request] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={"embedding": {"values": [1.0 / math.sqrt(768)] * 768}},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key="test-key", http_client=client)

    vec = await provider.embed_query("Search term")

    assert len(captured_requests) == 1
    req_body = json.loads(captured_requests[0].content)
    assert req_body["model"] == "models/gemini-embedding-001"
    assert req_body["taskType"] == "RETRIEVAL_QUERY"
    assert req_body["outputDimensionality"] == 768
    assert req_body["content"]["parts"][0]["text"] == "Search term"
    assert len(vec) == 768


@pytest.mark.asyncio
async def test_gemini_batch_subchunking():
    """Verify that batches > 100 are partitioned into sequential sub-batches of <= 100."""
    call_counts: List[int] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        req_data = json.loads(request.content)
        count = len(req_data["requests"])
        call_counts.append(count)
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [1.0 / math.sqrt(768)] * 768} for _ in range(count)]},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key="test-key", http_client=client)

    texts = [f"Text item {i}" for i in range(150)]
    vectors = await provider.embed_documents(texts)

    assert len(vectors) == 150
    # Expected two calls: 100 texts then 50 texts
    assert call_counts == [100, 50]


@pytest.mark.asyncio
async def test_gemini_error_status_mapping():
    """Verify HTTP status codes map to domain exceptions."""
    def make_error_client(status: int, body: Dict[str, Any]) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(status, json=body)
            )
        )

    # 401 Unauthorized
    client_401 = make_error_client(401, {"error": {"message": "Invalid API key"}})
    p_401 = GeminiEmbeddingProvider(api_key="test", http_client=client_401)
    with pytest.raises(EmbeddingAuthenticationError):
        await p_401.embed_query("test")

    # 429 Rate Limit
    client_429 = make_error_client(429, {"error": {"message": "Resource has been exhausted"}})
    p_429 = GeminiEmbeddingProvider(api_key="test", http_client=client_429)
    with pytest.raises(EmbeddingRateLimitError):
        await p_429.embed_query("test")

    # 503 Service Unavailable
    client_503 = make_error_client(503, {"error": {"message": "Service unavailable"}})
    p_503 = GeminiEmbeddingProvider(api_key="test", http_client=client_503)
    with pytest.raises(EmbeddingServiceUnavailableError):
        await p_503.embed_query("test")


@pytest.mark.asyncio
async def test_gemini_error_sanitization():
    """Verify exception messages do not leak API key."""
    secret = "secret-super-confidential-key-999"

    def transport_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"error": {"message": f"Permission denied for key {secret}"}},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key=secret, http_client=client)

    with pytest.raises(EmbeddingAuthenticationError) as exc_info:
        await provider.embed_query("test")

    # The sanitized error must NOT contain the secret key string
    assert secret not in str(exc_info.value)


@pytest.mark.asyncio
async def test_gemini_upstream_zero_vector_rejection():
    """Verify that an all-zero vector from Gemini raises InvalidEmbeddingResponseError."""
    def transport_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"embedding": {"values": [0.0] * 768}},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key="test", http_client=client)

    with pytest.raises(InvalidEmbeddingResponseError) as exc_info:
        await provider.embed_query("test")
    assert "zero magnitude" in str(exc_info.value)


@pytest.mark.asyncio
async def test_gemini_empty_documents_fast_path():
    """Verify empty input list returns empty list immediately without making network calls."""
    called = False

    def transport_handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    provider = GeminiEmbeddingProvider(api_key="test", http_client=client)

    result = await provider.embed_documents([])
    assert result == []
    assert not called


# ==============================================================================
# Group 4: Provider Registry & Factory
# ==============================================================================

def test_factory_instantiates_mock():
    """Verify get_embedding_provider('mock') returns MockEmbeddingProvider."""
    provider = get_embedding_provider("mock")
    assert isinstance(provider, MockEmbeddingProvider)
    assert provider.provider_name == "mock"
    assert provider.model_name == "mock-deterministic-v1"


def test_factory_instantiates_gemini():
    """Verify get_embedding_provider('gemini', api_key=...) returns GeminiEmbeddingProvider."""
    provider = get_embedding_provider("gemini", api_key="explicit-test-key")
    assert isinstance(provider, GeminiEmbeddingProvider)
    assert provider.provider_name == "gemini"
    assert provider.model_name == "models/gemini-embedding-001"


def test_factory_unknown_provider_raises():
    """Verify requesting an unregistered provider raises UnsupportedEmbeddingProviderError."""
    with pytest.raises(UnsupportedEmbeddingProviderError) as exc_info:
        get_embedding_provider("unsupported-llm-provider")
    assert "Unsupported embedding provider: 'unsupported-llm-provider'" in str(exc_info.value)


# ==============================================================================
# Group 5: ChromaDB Metadata Guard with Actual Providers
# ==============================================================================

def test_chroma_validation_accepts_matching_gemini(tmp_path: Path):
    """Verify ChromaDB collection with Gemini metadata passes validation with Gemini provider."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="gemini_col",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": 768,
        },
    )

    gemini_provider = GeminiEmbeddingProvider(api_key="test-key")
    # Must succeed without error
    validate_collection_for_provider(col, gemini_provider)


def test_chroma_validation_accepts_matching_mock(tmp_path: Path):
    """Verify ChromaDB collection with Mock metadata passes validation with Mock provider."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="mock_col",
        metadata={
            "embedding_provider": "mock",
            "embedding_model": "mock-deterministic-v1",
            "embedding_dimension": 768,
        },
    )

    mock_provider = MockEmbeddingProvider()
    # Must succeed without error
    validate_collection_for_provider(col, mock_provider)


def test_chroma_validation_rejects_mock_on_gemini_collection(tmp_path: Path):
    """Verify attempting to validate Mock provider on Gemini collection raises mismatch error."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="gemini_col",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": 768,
        },
    )

    mock_provider = MockEmbeddingProvider()
    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_for_provider(col, mock_provider)

    assert "embedding provider mismatch" in str(exc_info.value)
    assert "expected 'mock', found 'gemini'" in str(exc_info.value)
