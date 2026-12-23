"""Remembers questionnaire answers so the same question is never sent to the LLM twice.

Each entry is ``{question, normalized, embedding, answer}``. With ``NEONDB`` set they live in the
Postgres ``answer_cache`` table; otherwise in ``data/db.json``.
Lookups are by exact normalized key (question + sorted options).
"""

import json
from typing import TypedDict

from app.core.paths import ANSWER_CACHE_PATH
from app.database import connection as db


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


def _load() -> list[CachedAnswer]:
    if db.is_postgres():
        from app.database.applications_db import init_db

        init_db()
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT question, normalized, embedding, answer FROM answer_cache ORDER BY id"
            ).fetchall()
        return [
            {"question": r["question"], "normalized": r["normalized"], "embedding": list(r["embedding"] or []), "answer": r["answer"]}
            for r in rows
        ]
    try:
        return json.loads(ANSWER_CACHE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _entries() -> list[CachedAnswer]:
    global _cache
    if _cache is None:
        _cache = _load()
    return _cache


def find(question: str, options: list[str] | None) -> str | None:
    key = build_key(question, options)
    return next((e["answer"] for e in _entries() if e["normalized"] == key), None)


def save(question: str, options: list[str] | None, answer: str) -> None:
    from app.ai.embeddings import get_embedding

    key = build_key(question, options)
    entry: CachedAnswer = {
        "question": question,
        "normalized": key,
        "embedding": get_embedding(key),
        "answer": answer,
    }
    _entries().append(entry)
    if db.is_postgres():
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO answer_cache (question, normalized, embedding, answer)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (normalized) DO NOTHING
                """,
                (entry["question"], entry["normalized"], entry["embedding"], entry["answer"]),
            )
        return
    ANSWER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ANSWER_CACHE_PATH.write_text(json.dumps(_entries(), indent=2), encoding="utf-8")


def count() -> int:
    return len(_entries())
