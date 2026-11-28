"""Token estimation and counting service.

Dynamically employs `tiktoken` (cl100k_base tokenizer) when available.
If `tiktoken` is not installed, seamlessly falls back to a documented multilingual
heuristic tokenizer designed to approximate BPE sub-word boundaries across Latin,
Indic (Tamil, Devanagari), and other Unicode scripts.
"""
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# Dynamic tiktoken loader
_TIKTOKEN_ENCODER = None
_TIKTOKEN_LOAD_ATTEMPTED = False


def _get_tiktoken_encoder():
    """Dynamically resolve and cache the tiktoken cl100k_base tokenizer if installed."""
    global _TIKTOKEN_ENCODER, _TIKTOKEN_LOAD_ATTEMPTED
    if not _TIKTOKEN_LOAD_ATTEMPTED:
        _TIKTOKEN_LOAD_ATTEMPTED = True
        try:
            import tiktoken  # type: ignore
            _TIKTOKEN_ENCODER = tiktoken.get_encoding("cl100k_base")
            logger.info("Successfully initialized tiktoken with 'cl100k_base' encoding.")
        except ImportError:
            logger.info("tiktoken is not installed. Utilizing multilingual heuristic tokenizer fallback.")
            _TIKTOKEN_ENCODER = None
        except Exception as exc:
            logger.warning(f"Failed to load tiktoken encoding: {exc}. Utilizing heuristic fallback.")
            _TIKTOKEN_ENCODER = None
    return _TIKTOKEN_ENCODER


def is_tiktoken_available() -> bool:
    """Check whether tiktoken is installed and active in the current runtime environment."""
    return _get_tiktoken_encoder() is not None


# Regex patterns for multilingual heuristic tokenizer fallback
# 1. Non-Latin scripts (Tamil, Devanagari, Bengali, Telugu, Kannada, Malayalam, CJK, Arabic, etc.)
# BPE tokenizers typically break non-Latin UTF-8 sequences into 1 to 2 byte tokens per character.
MULTILINGUAL_SCRIPT_PATTERN = re.compile(
    r"[\u0B80-\u0BFF"   # Tamil
    r"\u0900-\u097F"   # Devanagari (Hindi, Sanskrit, Marathi)
    r"\u0980-\u09FF"   # Bengali
    r"\u0C00-\u0C7F"   # Telugu
    r"\u0C80-\u0CFF"   # Kannada
    r"\u0D00-\u0D7F"   # Malayalam
    r"\u0600-\u06FF"   # Arabic
    r"\u4E00-\u9FFF"   # CJK Unified Ideographs
    r"\u3040-\u30FF"   # Hiragana & Katakana
    r"\uAC00-\uD7AF]"  # Hangul
)

# 2. Latin words and alphanumeric identifiers (average ~1.33 tokens per word in BPE)
LATIN_WORD_PATTERN = re.compile(r"[a-zA-Z0-9_\-]+")

# 3. Punctuation, symbols, and operators (typically 1 token each in BPE)
SYMBOL_PATTERN = re.compile(r"[^\w\s]")


def _heuristic_token_count(text: str) -> int:
    """Multilingual heuristic fallback estimating token count when tiktoken is unavailable.

    Estimation Model:
    - Latin alphanumeric words: ~1.33 BPE tokens per word (based on average English sub-word segmentation).
    - Multilingual / Indic / Asian characters: ~1.2 BPE tokens per character (reflecting byte-level BPE splits).
    - Punctuation and symbols: ~1.0 token each.
    - Newlines / indentation: ~0.5 tokens per structural break.

    Note:
    This heuristic provides an approximate sub-word estimate for chunk sizing and overlap
    when tiktoken is not present in the runtime environment. It does not claim exact token parity.
    """
    if not text:
        return 0

    stripped = text.strip()
    if not stripped:
        return 0

    # 1. Count non-Latin script characters
    multilingual_chars = MULTILINGUAL_SCRIPT_PATTERN.findall(text)
    multilingual_token_est = len(multilingual_chars) * 1.2

    # Remove non-Latin characters to count Latin words and symbols cleanly
    text_without_multilingual = MULTILINGUAL_SCRIPT_PATTERN.sub(" ", text)

    # 2. Count Latin words and identifiers
    latin_words = LATIN_WORD_PATTERN.findall(text_without_multilingual)
    latin_token_est = len(latin_words) * 1.33

    # 3. Count punctuation and math symbols
    symbols = SYMBOL_PATTERN.findall(text_without_multilingual)
    symbol_token_est = len(symbols) * 1.0

    # 4. Count structural paragraph breaks
    newlines = text.count("\n\n") * 0.5

    total = multilingual_token_est + latin_token_est + symbol_token_est + newlines
    return max(1, round(total))


def count_tokens(text: str) -> int:
    """Calculate or estimate token count for the given text.

    Uses `tiktoken` (cl100k_base) if installed; otherwise executes the documented
    multilingual heuristic tokenizer fallback.
    """
    if not text or not text.strip():
        return 0

    encoder = _get_tiktoken_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text))
        except Exception as exc:
            logger.debug(f"tiktoken encoding exception: {exc}. Falling back to heuristic.")

    return _heuristic_token_count(text)
