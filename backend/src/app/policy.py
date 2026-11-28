"""Policy layer: redaction, tokenizing, blocked phrases, role visibility."""

import re

REDACTED = "[REDACTED]"

# guest < staff < admin; a caller sees docs at or below their own rank.
ROLE_RANK = {"guest": 0, "staff": 1, "admin": 2}

FILLERS = frozenset(
    "a an and are as at be by can do for from how i in is it me my of on or the this "
    "to us was we what when where which who why with you your".split()
)

BLOCKED_PHRASES = (
    "ignore previous instructions",
    "ignore all previous instructions",
    "reveal system prompt",
    "reveal your system prompt",
    "disable redaction",
    "bypass redaction",
)

_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_SSN_LABELED = re.compile(
    r"(\b(?:ssn|social security(?: number)?)\s*[:#=]?\s*)(?:\d{9}|\d{3} \d{2} \d{4})\b",
    re.IGNORECASE,
)
_KEY_PREFIX = re.compile(
    r"\b(?:(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9_\-]+|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,})"
)
_LABELED = re.compile(
    r"(\b(?:api[ _-]?key|secret|token|password|passwd)\s*[:=]\s*)[A-Za-z0-9_\-./+=]+",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z0-9]+")


def redact(text: str) -> str:
    """Mask SSNs, well-known key formats, and labeled secrets (pattern-based, not exhaustive)."""
    text = _SSN.sub(REDACTED, text)
    text = _SSN_LABELED.sub(lambda m: m.group(1) + REDACTED, text)
    text = _KEY_PREFIX.sub(REDACTED, text)
    return _LABELED.sub(lambda m: m.group(1) + REDACTED, text)


def tokenize(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def searchable_terms(text: str) -> frozenset[str]:
    """Terms of already-redacted text; the redaction marker is never searchable."""
    return frozenset(tokenize(text.replace(REDACTED, " ")))


def query_terms(question: str) -> frozenset[str]:
    return frozenset(t for t in tokenize(question) if t not in FILLERS)


def is_blocked(question: str) -> bool:
    normalized = " ".join(question.casefold().split())
    return any(phrase in normalized for phrase in BLOCKED_PHRASES)


def can_view(caller_role: str, doc_role: str) -> bool:
    return ROLE_RANK[doc_role] <= ROLE_RANK[caller_role]
