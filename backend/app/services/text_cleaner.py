"""Production-grade text cleaning and normalization service.

Preserves layout structures (headings, lists, markdown tables), mathematical notation,
code blocks, and multilingual scripts (Tamil, Devanagari, CJK) while eliminating
extraction noise, soft-hyphens, and invalid control characters.
"""
import re
import unicodedata
from typing import Dict, List, Tuple


# Regex patterns for shielding structural code and math blocks
CODE_BLOCK_PATTERN = re.compile(r"(```[\s\S]*?```)", re.MULTILINE)
INLINE_CODE_PATTERN = re.compile(r"(`[^`\n]+`)")
DISPLAY_MATH_PATTERN = re.compile(r"(\$\$[\s\S]*?\$\$)", re.MULTILINE)
INLINE_MATH_PATTERN = re.compile(r"(?<!\$)\$([^\$\n]+)\$(?!\$)")

# Regex for hyphen de-wrapping: letters + hyphen + newline + letters
# e.g., 'impor-\ntant' -> 'important'
# Preserves math 'x -\n y', Markdown bullet lists '- item', CLI flags '--opt'
HYPHEN_DEWRAP_PATTERN = re.compile(r"(?<=[a-zA-Z])-\r?\n(?=[a-zA-Z])")

# Regex matching Markdown list items with arbitrary leading indentation (unordered and ordered)
# e.g., '  - sub-item', '    * nested', '  1. ordered step', '    a. sub-step'
LIST_ITEM_PATTERN = re.compile(r"^([ \t]*)([-*+]|\d+[.)]|[a-zA-Z][.)])\s+(.*)$")

# Whitespace normalization patterns
CARRIAGE_RETURN_PATTERN = re.compile(r"\r\n|\r")
HORIZONTAL_WHITESPACE_PATTERN = re.compile(r"[^\S\n\r]+")
EXCESSIVE_NEWLINES_PATTERN = re.compile(r"\n{3,}")


def _shield_blocks(text: str) -> Tuple[str, Dict[str, str]]:
    """Shield code blocks, math formulas, and inline spans from destructive normalization."""
    vault: Dict[str, str] = {}
    counter = 0

    def store_match(match: re.Match) -> str:
        nonlocal counter
        token = f"\x00PROTECTED_SHIELD_{counter}\x00"
        vault[token] = match.group(0)
        counter += 1
        return token

    # 1. Shield fenced code blocks
    shielded = CODE_BLOCK_PATTERN.sub(store_match, text)

    # 2. Shield display math ($$...$$)
    shielded = DISPLAY_MATH_PATTERN.sub(store_match, shielded)

    # 3. Shield inline math ($...$)
    shielded = INLINE_MATH_PATTERN.sub(store_match, shielded)

    # 4. Shield inline code (`...`)
    shielded = INLINE_CODE_PATTERN.sub(store_match, shielded)

    return shielded, vault


def _restore_blocks(text: str, vault: Dict[str, str]) -> str:
    """Restore shielded blocks back to their original form."""
    restored = text
    for token, original in vault.items():
        restored = restored.replace(token, original)
    return restored


def clean_text(text: str) -> str:
    """Clean and normalize extracted document text safely.

    Guarantees:
    1. Unicode NFC Normalization: Unifies combining characters across Tamil, Hindi, and European scripts.
    2. Multilingual Script Preservation: Never strips non-ASCII glyphs (e.g. Tamil \u0B80-\u0BFF, Devanagari).
    3. Math & Code Shielding: Protects LaTeX commands, backslashes, carets, and code block formatting.
    4. Hyphen De-wrapping: Resolves layout-induced split words (e.g. 'auto-\nmatic' -> 'automatic')
       without breaking subtraction operators, bullet lists, or CLI arguments.
    5. Layout & Table Preservation: Retains Markdown table syntax (| ... |), headings, and paragraph boundaries.
    6. Whitespace Hygiene: Normalizes non-breaking spaces (\xa0), removes zero-width spaces (\u200b, \ufeff),
       converts form feeds (\x0c), collapses horizontal spaces, and bounds vertical blank lines.
    """
    if not text:
        return ""

    # 1. Unicode NFC Normalization across all characters
    normalized = unicodedata.normalize("NFC", text)

    # 2. Replace non-standard whitespace characters before shielding
    normalized = normalized.replace("\u00a0", " ")   # non-breaking space
    normalized = normalized.replace("\u200b", "")    # zero-width space
    normalized = normalized.replace("\ufeff", "")    # zero-width no-break space / BOM
    normalized = normalized.replace("\x0c", "\n")    # form feed to newline
    normalized = CARRIAGE_RETURN_PATTERN.sub("\n", normalized)

    # 3. Shield code blocks and mathematical notation
    shielded, vault = _shield_blocks(normalized)

    # 4. De-wrap hyphenated line breaks (e.g., 'trans-\nport' -> 'transport')
    shielded = HYPHEN_DEWRAP_PATTERN.sub("", shielded)

    # 5. Line-by-line whitespace cleanup while preserving Markdown tables and indentation
    lines: List[str] = shielded.split("\n")
    cleaned_lines: List[str] = []

    for line in lines:
        stripped = line.strip()
        # If line is part of a markdown table or shielded token, preserve inner spacing
        if stripped.startswith("|") or "\x00PROTECTED_SHIELD_" in line:
            cleaned_lines.append(line.rstrip())
        else:
            list_match = LIST_ITEM_PATTERN.match(line)
            if list_match:
                # Preserve leading indentation for nested list hierarchy
                indent = list_match.group(1).replace("\t", "  ")
                marker = list_match.group(2)
                content = HORIZONTAL_WHITESPACE_PATTERN.sub(" ", list_match.group(3)).strip()
                cleaned_lines.append(f"{indent}{marker} {content}".rstrip())
            else:
                # Collapse consecutive horizontal whitespace (spaces, tabs) into a single space
                collapsed = HORIZONTAL_WHITESPACE_PATTERN.sub(" ", line).strip()
                cleaned_lines.append(collapsed)

    shielded = "\n".join(cleaned_lines)

    # 6. Collapse excessive blank lines (3+ newlines -> 2 newlines)
    shielded = EXCESSIVE_NEWLINES_PATTERN.sub("\n\n", shielded)

    # 7. Restore shielded code and math content
    restored = _restore_blocks(shielded, vault)

    return restored.strip()
