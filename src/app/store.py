"""Store layer: load + validate docs once, redact before indexing, search."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .policy import REDACTED, ROLE_RANK, can_view, redact, searchable_terms

EXCERPT_MAX = 200
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_REQUIRED = ("id", "title", "role", "body")


class DocStoreError(ValueError):
    """Raised when the document file is missing or invalid."""


@dataclass(frozen=True)
class Doc:
    id: str
    title: str  # redacted
    role: str
    body: str  # redacted
    terms: frozenset[str]


@dataclass(frozen=True)
class Hit:
    doc: Doc
    excerpt: str


def _truncate(text: str, limit: int = EXCERPT_MAX) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    start = cut.rfind("[")
    tail = cut[start:]
    if start != -1 and tail != REDACTED and REDACTED.startswith(tail):  # cut inside a marker
        cut = cut[:start]
    return cut.rstrip()


def _sentences(body: str) -> list[str]:
    return [s for s in _SENTENCE_SPLIT.split(body.strip()) if s]


def load_docs(path: Path) -> list[Doc]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DocStoreError(
            f"cannot read documents file ({exc.__class__.__name__}); set DOCS_PATH to a valid file"
        ) from exc
    if not isinstance(raw, list) or not raw:
        raise DocStoreError("documents file must be a non-empty JSON list")

    docs: list[Doc] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise DocStoreError(f"document #{i} must be an object")
        for field in _REQUIRED:
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise DocStoreError(f"document #{i} missing or blank field '{field}'")
        if item["role"] not in ROLE_RANK:
            raise DocStoreError(f"document #{i} has invalid role")
        if item["id"] in seen:
            raise DocStoreError(f"duplicate document id '{item['id']}'")
        seen.add(item["id"])
        title, body = redact(item["title"]), redact(item["body"])
        docs.append(Doc(item["id"], title, item["role"], body, searchable_terms(f"{title} {body}")))
    return docs


class DocStore:
    def __init__(self, docs: list[Doc]):
        self._docs = docs

    @classmethod
    def from_file(cls, path: Path) -> "DocStore":
        return cls(load_docs(path))

    def search(self, terms: frozenset[str], role: str, limit: int = 2) -> list[Hit]:
        scored = []
        for doc in self._docs:
            if not can_view(role, doc.role):
                continue
            score = len(terms & doc.terms)
            if score:
                scored.append((-score, doc.id, doc))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [Hit(doc, self._excerpt(doc, terms)) for _, _, doc in scored[:limit]]

    @staticmethod
    def _excerpt(doc: Doc, terms: frozenset[str]) -> str:
        sentences = _sentences(doc.body)
        for sentence in sentences:
            if terms & searchable_terms(sentence):
                return _truncate(sentence)
        return _truncate(sentences[0]) if sentences else ""
