"""Copy every local data store into the Neon Postgres database named by ``NEONDB`` in ``.env``.

    .venv/bin/python scripts/migrate_to_neon.py            # migrate + verify
    .venv/bin/python scripts/migrate_to_neon.py --verify   # verify only, writes nothing

What moves:
  data/applications.db   jobs, qa_log, email_logs, outreach_emails -> same tables, same ids, same values
  data/db.json           remembered questionnaire answers -> answer_cache
  naukri_autoai_memory.db  LangChain LLM response cache    -> full_md5_llm_cache

Safe to re-run: rows are upserted by primary key, so a second run only brings over what changed
(e.g. applications a bot recorded after the first run). Local files are only read, never modified.
All Postgres writes happen in one transaction: on any error nothing is committed. After writing,
every row and every field is compared against the source; the script exits non-zero on any mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.paths import ANSWER_CACHE_PATH, APPLICATIONS_DB_PATH, LLM_CACHE_PATH  # noqa: E402
from app.database import connection as db  # noqa: E402

TABLES: dict[str, list[str]] = {
    "jobs": [
        "id", "job_key", "naukri_job_id", "title", "company", "url", "external_url", "status", "reason",
        "source", "notes", "applied_at", "first_seen_at", "updated_at", "platform", "recruiter_name",
        "recruiter_role", "recruiter_linkedin", "job_description", "location", "experience", "skills",
        "match_score", "hiring_team",
    ],
    "qa_log": ["id", "question", "options", "answer", "recorded_at"],
    "email_logs": ["id", "recipient", "subject", "applied_count", "external_count", "status", "error", "sent_at"],
    "outreach_emails": [
        "id", "post_key", "post_url", "author_name", "author_headline", "author_url", "post_text", "search_query",
        "company", "role", "to_email", "other_emails", "subject", "body", "fit_score", "fit_reason", "status",
        "created_at", "updated_at",
    ],
}
INTEGER_COLUMNS = {"id", "applied_count", "external_count", "fit_score"}


def _sqlite_ro(path: Path) -> sqlite3.Connection:
    # Read-only; still sees rows sitting in the -wal file, so nothing recent is missed.
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def read_sources() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if APPLICATIONS_DB_PATH.exists():
        src = _sqlite_ro(APPLICATIONS_DB_PATH)
        src.execute("BEGIN")  # one consistent snapshot even while a bot is writing
        for table, cols in TABLES.items():
            exists = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not exists:
                out[table] = []
                continue
            present = {r["name"] for r in src.execute(f"PRAGMA table_info({table})")}
            select = ", ".join(c if c in present else f"NULL AS {c}" for c in cols)
            rows = [dict(r) for r in src.execute(f"SELECT {select} FROM {table} ORDER BY id")]
            for r in rows:
                for c in cols:
                    v = r[c]
                    if c in INTEGER_COLUMNS:
                        if not isinstance(v, int):
                            raise SystemExit(f"✖ {table}.{c} id={r['id']}: expected integer, found {v!r}")
                    elif v is not None and not isinstance(v, str):
                        raise SystemExit(f"✖ {table}.{c} id={r['id']}: expected text, found {type(v).__name__} {v!r}")
            out[table] = rows
        src.rollback()
        src.close()
    else:
        out.update({t: [] for t in TABLES})

    answers = []
    if ANSWER_CACHE_PATH.exists():
        raw = json.loads(ANSWER_CACHE_PATH.read_text(encoding="utf-8"))
        seen: set[str] = set()
        for i, e in enumerate(raw, start=1):
            if e["normalized"] in seen:  # find() returns the first match, so keep the first
                continue
            seen.add(e["normalized"])
            answers.append({
                "id": i, "question": e["question"], "normalized": e["normalized"],
                "embedding": [float(x) for x in e.get("embedding") or []], "answer": e["answer"],
            })
    out["answer_cache"] = answers

    llm = []
    if LLM_CACHE_PATH.exists():
        src = _sqlite_ro(LLM_CACHE_PATH)
        has = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='full_llm_cache'").fetchone()
        if has:
            llm = [dict(r) for r in src.execute(
                "SELECT prompt, llm, idx, response FROM full_llm_cache ORDER BY prompt, llm, idx")]
        src.close()
    out["llm_cache"] = llm
    return out


def write(data: dict[str, list[dict]]) -> None:
    from app.database.applications_db import init_db

    init_db()  # app tables, exact app schema

    # LangChain's own table definition, so the cache reads it back exactly as it would its own rows.
    from langchain_community.cache import SQLAlchemyMd5Cache
    from sqlalchemy import create_engine

    engine = create_engine(db.sqlalchemy_url(), connect_args=db.PG_CONNECT_KWARGS)
    SQLAlchemyMd5Cache(engine=engine)
    engine.dispose()

    with db.connect() as conn:  # single transaction
        for table, cols in TABLES.items():
            col_sql = ", ".join(cols)
            ph = ", ".join("?" for _ in cols)
            upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "id")
            for r in data[table]:
                conn.execute(
                    f"INSERT INTO {table} ({col_sql}) VALUES ({ph}) ON CONFLICT (id) DO UPDATE SET {upd}",
                    [r[c] for c in cols],
                )

        for r in data["answer_cache"]:
            conn.execute(
                """
                INSERT INTO answer_cache (id, question, normalized, embedding, answer) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (normalized) DO UPDATE SET question = EXCLUDED.question,
                    embedding = EXCLUDED.embedding, answer = EXCLUDED.answer
                """,
                (r["id"], r["question"], r["normalized"], r["embedding"], r["answer"]),
            )

        for r in data["llm_cache"]:
            md5 = hashlib.md5(r["prompt"].encode()).hexdigest()  # same as SQLAlchemyMd5Cache.get_md5
            conn.execute(
                "DELETE FROM full_md5_llm_cache WHERE prompt_md5 = ? AND llm = ? AND prompt = ? AND idx = ?",
                (md5, r["llm"], r["prompt"], r["idx"]),
            )
            conn.execute(
                "INSERT INTO full_md5_llm_cache (id, prompt_md5, llm, idx, prompt, response) VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid1()), md5, r["llm"], r["idx"], r["prompt"], r["response"]),
            )

        # Explicit ids were inserted: move each identity sequence past the highest id.
        for table in (*TABLES, "answer_cache"):
            conn.execute(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table}), 1), (SELECT COUNT(*) > 0 FROM {table}))"
            )


def verify(data: dict[str, list[dict]]) -> bool:
    ok = True

    def report(name: str, src_n: int, problems: list[str], dst_n: int) -> None:
        nonlocal ok
        mark = "✔" if not problems else "✖"
        ok = ok and not problems
        print(f"  {mark} {name:<20} source {src_n:>5}   neon {dst_n:>5}")
        for p in problems[:10]:
            print(f"      - {p}")
        if len(problems) > 10:
            print(f"      … and {len(problems) - 10} more")

    with db.connect() as conn:
        for table, cols in TABLES.items():
            dst = {r["id"]: r for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()}
            problems = []
            for r in data[table]:
                d = dst.get(r["id"])
                if d is None:
                    problems.append(f"id {r['id']} missing")
                    continue
                for c in cols:
                    if d[c] != r[c]:
                        problems.append(f"id {r['id']} {c}: {r[c]!r} != {d[c]!r}")
            report(table, len(data[table]), problems, len(dst))

        dst = {r["normalized"]: r for r in conn.execute(
            "SELECT question, normalized, embedding, answer FROM answer_cache").fetchall()}
        problems = []
        for r in data["answer_cache"]:
            d = dst.get(r["normalized"])
            if d is None:
                problems.append(f"missing: {r['question'][:60]!r}")
            elif (d["question"], d["answer"]) != (r["question"], r["answer"]) or list(d["embedding"]) != r["embedding"]:
                problems.append(f"differs: {r['question'][:60]!r}")
        report("answer_cache", len(data["answer_cache"]), problems, len(dst))

        dst_rows = conn.execute("SELECT prompt_md5, llm, idx, prompt, response FROM full_md5_llm_cache").fetchall()
        dst = {(r["prompt"], r["llm"], r["idx"]): r for r in dst_rows}
        problems = []
        for r in data["llm_cache"]:
            d = dst.get((r["prompt"], r["llm"], r["idx"]))
            if d is None:
                problems.append(f"missing prompt {r['prompt'][:50]!r}")
            elif d["response"] != r["response"] or d["prompt_md5"] != hashlib.md5(r["prompt"].encode()).hexdigest():
                problems.append(f"differs prompt {r['prompt'][:50]!r}")
        report("llm_cache", len(data["llm_cache"]), problems, len(dst_rows))

        for table in (*TABLES, "answer_cache"):
            row = conn.execute(
                f"SELECT (SELECT COALESCE(MAX(id), 0) FROM {table}) AS max_id, "
                f"pg_sequence_last_value(pg_get_serial_sequence('{table}', 'id')::regclass) AS seq"
            ).fetchone()
            if row["max_id"] and (row["seq"] or 0) < row["max_id"]:
                ok = False
                print(f"  ✖ {table} id sequence {row['seq']} is behind max id {row['max_id']}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true", help="only compare local data with Neon")
    args = parser.parse_args()

    if not db.is_postgres():
        print("✖ NEONDB (or DATABASE_URL) is not set to a postgresql:// URL in .env")
        return 2

    print(f"Target: {db.describe()}")
    data = read_sources()
    print("Read local data: " + ", ".join(f"{k} {len(v)}" for k, v in data.items()))
    if not args.verify:
        write(data)
        print("Written to Neon (one transaction, committed).")
    print("Verifying field by field:")
    if verify(data):
        print("✔ Every row matches.")
        return 0
    print("✖ Verification found differences (see above).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
