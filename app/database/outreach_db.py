"""Email drafts written from LinkedIn hiring posts (table ``outreach_emails``).

A row is created once per LinkedIn post (``post_key``), so later runs never redraft a post you
already saw. Statuses:

* ``draft``     — a hiring post that matches your resume; ready to open in Gmail.
* ``low_match`` — a hiring post that scored below the minimum match; recorded with no draft.
* ``skipped``   — not a hiring post (the AI found nothing to apply to); no draft.
* ``sent``      — you marked it sent.
* ``dismissed`` — you hid it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.database import connection as db
from app.database.applications_db import init_db

OUTREACH_STATUSES = ("draft", "low_match", "skipped", "sent", "dismissed")
EDITABLE_FIELDS = ("to_email", "subject", "body", "status")
_TEXT_LIMITS = {"to_email": 320, "subject": 300, "body": 20000}

_COLUMNS = (
    "post_key", "post_url", "author_name", "author_headline", "author_url", "post_text", "search_query",
    "company", "role", "to_email", "other_emails", "subject", "body", "fit_score", "fit_reason", "status",
)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def has_post(post_key: str) -> bool:
    init_db()
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM outreach_emails WHERE post_key = ?", (post_key,)).fetchone() is not None


def save_outreach(record: dict[str, Any]) -> dict[str, Any] | None:
    """Insert a draft for a post. Returns the new row, or ``None`` if the post was already saved."""
    init_db()
    values = {c: record.get(c, "") for c in _COLUMNS}
    values["fit_score"] = int(record.get("fit_score") or 0)
    values["status"] = record.get("status") if record.get("status") in OUTREACH_STATUSES else "draft"
    now = _now()
    cols = (*_COLUMNS, "created_at", "updated_at")
    with db.connect() as conn:
        row = conn.execute(
            f"INSERT INTO outreach_emails ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
            "ON CONFLICT (post_key) DO NOTHING RETURNING *",
            (*(values[c] for c in _COLUMNS), now, now),
        ).fetchone()
        return dict(row) if row else None


def list_outreach(status: str = "draft", limit: int = 300) -> list[dict[str, Any]]:
    init_db()
    limit = max(1, min(int(limit), 1000))
    with db.connect() as conn:
        if status == "all":
            rows = conn.execute(
                "SELECT * FROM outreach_emails ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            if status not in OUTREACH_STATUSES:
                raise ValueError(f"Unknown status: {status}")
            rows = conn.execute(
                "SELECT * FROM outreach_emails WHERE status = ? ORDER BY fit_score DESC, id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        return [dict(r) for r in rows]


def outreach_counts() -> dict[str, int]:
    init_db()
    with db.connect() as conn:
        rows = conn.execute("SELECT status, COUNT(*) AS n FROM outreach_emails GROUP BY status").fetchall()
    counts = {s: 0 for s in OUTREACH_STATUSES}
    for r in rows:
        counts[r["status"]] = int(r["n"])
    return counts


def update_outreach(item_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
    init_db()
    updates: dict[str, str] = {}
    for key in EDITABLE_FIELDS:
        value = fields.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError(f"'{key}' must be a string.")
        if key == "status" and value not in OUTREACH_STATUSES:
            raise ValueError(f"Invalid status: {value}")
        if key in _TEXT_LIMITS and len(value) > _TEXT_LIMITS[key]:
            raise ValueError(f"'{key}' is too long.")
        updates[key] = value.strip() if key != "body" else value.replace("\r\n", "\n")
    with db.connect() as conn:
        if updates:
            assignments = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE outreach_emails SET {assignments}, updated_at = ? WHERE id = ?",
                (*updates.values(), _now(), item_id),
            )
        row = conn.execute("SELECT * FROM outreach_emails WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None


def delete_outreach(item_id: int) -> bool:
    init_db()
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM outreach_emails WHERE id = ? RETURNING id", (item_id,))
        return cur.fetchone() is not None


MAX_BULK_DELETE = 1000
BULK_DELETABLE_STATUSES = ("dismissed",)  # "delete all" is never allowed on drafts or sent mail


def delete_outreach_many(ids: list[int]) -> int:
    """Delete the given rows. Returns how many were deleted."""
    init_db()
    ids = list(dict.fromkeys(int(i) for i in ids))[:MAX_BULK_DELETE]
    if not ids:
        return 0
    with db.connect() as conn:
        rows = conn.execute(
            f"DELETE FROM outreach_emails WHERE id IN ({', '.join('?' for _ in ids)}) RETURNING id", ids
        ).fetchall()
        return len(rows)


def delete_outreach_by_status(status: str) -> int:
    """Delete every row with this status (only statuses in ``BULK_DELETABLE_STATUSES``)."""
    if status not in BULK_DELETABLE_STATUSES:
        raise ValueError(f"Delete all is only allowed for: {', '.join(BULK_DELETABLE_STATUSES)}.")
    init_db()
    with db.connect() as conn:
        rows = conn.execute("DELETE FROM outreach_emails WHERE status = ? RETURNING id", (status,)).fetchall()
        return len(rows)
