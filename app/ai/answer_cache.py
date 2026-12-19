"""Remembers questionnaire answers so the same question is never sent to the LLM twice.

Stored in ``data/db.json`` as a list of ``{question, normalized, embedding, answer}``.
Lookups are by exact normalized key (question + sorted options).
"""

import json
from typing import TypedDict

from app.core.paths import ANSWER_CACHE_PATH


class CachedAnswer(TypedDict):
    question: str
    normalized: str
    embedding: list[float]
    answer: str


_cache: list[CachedAnswer] | None = None


def build_key(question: str, options: list[str] | None = None) -> str:
    key = question.strip().lower()
    cleaned = sorted(o.strip().lower() for o in options or [] if o and o.strip())
    return " | ".join([key, *cleaned]) if cleaned else key


def _entries() -> list[CachedAnswer]:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(ANSWER_CACHE_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            _cache = []
    return _cache


def find(question: str, options: list[str] | None) -> str | None:
    key = build_key(question, options)
    return next((e["answer"] for e in _entries() if e["normalized"] == key), None)


def save(question: str, options: list[str] | None, answer: str) -> None:
    from app.ai.embeddings import get_embedding

    key = build_key(question, options)
    _entries().append({
        "question": question,
        "normalized": key,
        "embedding": get_embedding(key),
        "answer": answer,
    })
    ANSWER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ANSWER_CACHE_PATH.write_text(json.dumps(_entries(), indent=2), encoding="utf-8")


def count() -> int:
    return len(_entries())
