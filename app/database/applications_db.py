import csv
import io
import json
import os
import sqlite3
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

from app.core.paths import APPLICATIONS_DB_PATH, DATA_DIR, REPORTS_DIR

DB_PATH = str(APPLICATIONS_DB_PATH)

VALID_STATUSES = {"applied", "external_portal", "walkin", "failed", "ignored"}
VALID_PLATFORMS = {"naukri", "instahyre", "linkedin", "yc", "manual"}

_EXTRA_COLUMNS = [
    ("platform", "TEXT NOT NULL DEFAULT 'naukri'"),
    ("recruiter_name", "TEXT DEFAULT ''"),
    ("recruiter_role", "TEXT DEFAULT ''"),
    ("recruiter_linkedin", "TEXT DEFAULT ''"),
    ("job_description", "TEXT DEFAULT ''"),
    ("location", "TEXT DEFAULT ''"),
    ("experience", "TEXT DEFAULT ''"),
    ("skills", "TEXT DEFAULT ''"),
    ("match_score", "TEXT DEFAULT ''"),
    ("hiring_team", "TEXT DEFAULT '[]'"),
]


def _normalize_hiring_team(raw: Any, fallback_name: str = "", fallback_role: str = "", fallback_url: str = "") -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if isinstance(raw, str):
        raw_s = raw.strip()
        if raw_s.startswith("["):
            try:
                raw = json.loads(raw_s)
            except Exception:
                raw = []
        else:
            raw = []
    if isinstance(raw, list):
        seen_urls: set[str] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            name = (entry.get("name") or "").strip()
            role = (entry.get("role") or "").strip()
            url = (entry.get("profile_url") or entry.get("linkedin_url") or entry.get("url") or "").strip()
            if not name and not url:
                continue
            key = url.lower() or name.lower()
            if key in seen_urls:
                continue
            seen_urls.add(key)
            items.append({"name": name or "Hiring Contact", "role": role, "profile_url": url})
    if not items and (fallback_name or fallback_url):
        items.append({"name": fallback_name or "Hiring Contact", "role": fallback_role, "profile_url": fallback_url})
    return items


def normalize_job_url(url: str | None, platform: str = "naukri") -> str:
    if not url:
        return ""
    cleaned = url.strip()
    if cleaned.startswith("/"):
        if platform == "instahyre":
            return f"https://www.instahyre.com{cleaned}"
        if platform == "yc":
            return f"https://www.workatastartup.com{cleaned}"
        return f"https://www.naukri.com{cleaned}"
    return cleaned


def build_linkedin_search_url(recruiter_name: str, company: str = "") -> str:
    name = (recruiter_name or "").strip()
    if not name:
        return ""
    query = f"{name} {company}".strip() if company and company != "Unknown" else name
    return f"https://www.linkedin.com/search/results/people/?keywords={quote_plus(query)}"


def _normalize_platform(platform: str | None) -> str:
    p = (platform or "naukri").strip().lower()
    return p if p in VALID_PLATFORMS else "naukri"


def _make_job_key(job: dict[str, Any], platform: str = "naukri") -> str:
    plat = _normalize_platform(platform or job.get("platform"))
    raw_id = str(job.get("job_id") or job.get("naukri_job_id") or job.get("instahyre_job_id") or "").strip()
    if raw_id and raw_id.lower() not in {"-1", "0", "none", "null"}:
        return f"{plat}:{raw_id}"
    url = normalize_job_url(job.get("url"), platform=plat)
    if url:
        return f"url:{url.split('?')[0].rstrip('/')}"
    title = (job.get("title") or "Unknown").strip().lower()
    company = (job.get("company") or "Unknown").strip().lower()
    return f"{plat}:tc:{title}|{company}"


def _classify_failure_status(reason: str) -> str:
    r = (reason or "").lower()
    if "external" in r or "career portal" in r or "redirect" in r or "company website" in r:
        return "external_portal"
    if "walk-in" in r or "walkin" in r:
        return "walkin"
    return "failed"


def _connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_key TEXT UNIQUE NOT NULL,
                naukri_job_id TEXT DEFAULT '',
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                url TEXT DEFAULT '',
                external_url TEXT DEFAULT '',
                status TEXT NOT NULL,
                reason TEXT DEFAULT '',
                source TEXT NOT NULL DEFAULT 'bot',
                notes TEXT DEFAULT '',
                applied_at TEXT DEFAULT '',
                first_seen_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                platform TEXT NOT NULL DEFAULT 'naukri',
                recruiter_name TEXT DEFAULT '',
                recruiter_role TEXT DEFAULT '',
                recruiter_linkedin TEXT DEFAULT '',
                job_description TEXT DEFAULT '',
                location TEXT DEFAULT '',
                experience TEXT DEFAULT '',
                skills TEXT DEFAULT '',
                match_score TEXT DEFAULT '',
                hiring_team TEXT DEFAULT '[]'
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_updated_at ON jobs(updated_at);

            CREATE TABLE IF NOT EXISTS qa_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                options TEXT DEFAULT '',
                answer TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                UNIQUE(question, answer)
            );

            CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                applied_count INTEGER NOT NULL DEFAULT 0,
                external_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL,
                error TEXT DEFAULT '',
                sent_at TEXT NOT NULL
            );
            """
        )

        # Idempotent schema migration for existing DBs created before Instahyre support
        existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        for col_name, col_def in _EXTRA_COLUMNS:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_def}")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_platform ON jobs(platform)")


def _format_skills(skills: Any) -> str:
    if not skills:
        return ""
    if isinstance(skills, list):
        return ", ".join(str(s).strip() for s in skills if str(s).strip())
    return str(skills).strip()


def upsert_job(
    job: dict[str, Any],
    status: str,
    reason: str = "",
    source: str = "bot",
    timestamp: str | None = None,
    external_url: str = "",
    notes: str = "",
    platform: str | None = None,
) -> dict[str, Any]:
    init_db()
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Must be one of {sorted(VALID_STATUSES)}")

    now = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    plat = _normalize_platform(platform or job.get("platform"))
    job_key = _make_job_key(job, platform=plat)
    raw_job_id = str(job.get("job_id") or job.get("naukri_job_id") or job.get("instahyre_job_id") or "").strip()
    title = (job.get("title") or "Unknown").strip()
    company = (job.get("company") or "Unknown").strip()
    url = normalize_job_url(job.get("url"), platform=plat)
    ext_url = normalize_job_url(external_url or job.get("external_url"), platform=plat)
    applied_at = now if status == "applied" else ""

    hiring_team_list = _normalize_hiring_team(
        job.get("hiring_team"),
        fallback_name=(job.get("recruiter_name") or "").strip(),
        fallback_role=(job.get("recruiter_role") or "").strip(),
        fallback_url=(job.get("recruiter_linkedin") or "").strip(),
    )
    hiring_team_json = json.dumps(hiring_team_list)

    recruiter_name = (job.get("recruiter_name") or "").strip() or (hiring_team_list[0]["name"] if hiring_team_list else "")
    recruiter_role = (job.get("recruiter_role") or "").strip() or (hiring_team_list[0]["role"] if hiring_team_list else "")
    recruiter_linkedin = (job.get("recruiter_linkedin") or "").strip() or (hiring_team_list[0]["profile_url"] if hiring_team_list else "")
    if recruiter_name and not recruiter_linkedin:
        recruiter_linkedin = build_linkedin_search_url(recruiter_name, company)

    job_description = (job.get("job_description") or "").strip()
    location = (job.get("location") or "").strip()
    experience = (job.get("experience") or "").strip()
    skills = _format_skills(job.get("skills"))
    match_score = (job.get("match_score") or "").strip()

    with _connect() as conn:
        existing = conn.execute("SELECT * FROM jobs WHERE job_key = ?", (job_key,)).fetchone()
        if existing:
            # Never downgrade a job already marked applied/ignored back to failed/external by an automated rerun.
            final_status = status
            if source == "bot" and existing["status"] in {"applied", "ignored"} and status != "applied":
                final_status = existing["status"]

            final_applied_at = existing["applied_at"] or (now if final_status == "applied" else "")
            final_reason = "" if (final_status == "applied" and not reason and "dry run" in (existing["reason"] or "").lower()) else (reason if reason else existing["reason"])
            existing_team = _normalize_hiring_team(existing["hiring_team"] if "hiring_team" in existing.keys() else "[]")
            merged_team = hiring_team_list if len(hiring_team_list) >= len(existing_team) else existing_team
            merged_team_json = json.dumps(merged_team)
            conn.execute(
                """
                UPDATE jobs
                SET naukri_job_id = ?, title = ?, company = ?, url = ?, external_url = ?,
                    status = ?, reason = ?, notes = ?, applied_at = ?, updated_at = ?,
                    platform = ?, recruiter_name = ?, recruiter_role = ?, recruiter_linkedin = ?,
                    job_description = ?, location = ?, experience = ?, skills = ?, match_score = ?,
                    hiring_team = ?
                WHERE id = ?
                """,
                (
                    raw_job_id or existing["naukri_job_id"],
                    title or existing["title"],
                    company or existing["company"],
                    url or existing["url"],
                    ext_url or existing["external_url"],
                    final_status,
                    final_reason,
                    notes if notes else existing["notes"],
                    final_applied_at,
                    now,
                    existing["platform"] or plat,
                    recruiter_name or existing["recruiter_name"],
                    recruiter_role or existing["recruiter_role"],
                    recruiter_linkedin or existing["recruiter_linkedin"],
                    job_description or existing["job_description"],
                    location or existing["location"],
                    experience or existing["experience"],
                    skills or existing["skills"],
                    match_score or existing["match_score"],
                    merged_team_json,
                    existing["id"],
                ),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (existing["id"],)).fetchone()
        else:
            cur = conn.execute(
                """
                INSERT INTO jobs (
                    job_key, naukri_job_id, title, company, url, external_url,
                    status, reason, source, notes, applied_at, first_seen_at, updated_at,
                    platform, recruiter_name, recruiter_role, recruiter_linkedin,
                    job_description, location, experience, skills, match_score, hiring_team
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_key,
                    raw_job_id,
                    title,
                    company,
                    url,
                    ext_url,
                    status,
                    reason,
                    source,
                    notes,
                    applied_at,
                    now,
                    now,
                    plat,
                    recruiter_name,
                    recruiter_role,
                    recruiter_linkedin,
                    job_description,
                    location,
                    experience,
                    skills,
                    match_score,
                    hiring_team_json,
                ),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def record_failed_job(
    job: dict[str, Any],
    reason: str,
    timestamp: str | None = None,
    external_url: str = "",
    platform: str | None = None,
) -> dict[str, Any]:
    status = _classify_failure_status(reason)
    return upsert_job(
        job=job,
        status=status,
        reason=reason,
        source="bot",
        timestamp=timestamp,
        external_url=external_url,
        platform=platform,
    )


def has_applied_job(job: dict[str, Any], platform: str = "instahyre") -> bool:
    init_db()
    job_key = _make_job_key(job, platform=platform)
    with _connect() as conn:
        row = conn.execute(
            "SELECT status FROM jobs WHERE job_key = ?", (job_key,)
        ).fetchone()
        return bool(row and row["status"] == "applied")


def has_tracked_job(job: dict[str, Any], platform: str = "linkedin") -> bool:
    """Return True if this job is already saved as applied, external_portal, walkin, or ignored."""
    init_db()
    job_key = _make_job_key(job, platform=platform)
    with _connect() as conn:
        row = conn.execute(
            "SELECT status FROM jobs WHERE job_key = ?", (job_key,)
        ).fetchone()
        return bool(row and row["status"] in {"applied", "external_portal", "walkin", "ignored"})


def record_qa_entry(question: str, options: str, answer: str, recorded_at: str | None = None) -> None:
    init_db()
    now = recorded_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    q = (question or "").strip()
    a = (answer or "").strip()
    if not q or not a:
        return
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO qa_log (question, options, answer, recorded_at)
            VALUES (?, ?, ?, ?)
            """,
            (q, options or "", a, now),
        )


def import_legacy_reports() -> int:
    init_db()
    if not os.path.isdir(REPORTS_DIR):
        return 0
    imported = 0
    for name in sorted(os.listdir(REPORTS_DIR)):
        if not (name.startswith("report_") and name.endswith(".json")):
            continue
        path = os.path.join(REPORTS_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        fallback_ts = data.get("generated_at", "").replace("_", " ")
        for job in data.get("jobs", []):
            upsert_job(
                job=job,
                status="applied",
                source="bot",
                timestamp=job.get("applied_at") or fallback_ts or None,
                platform=job.get("platform") or "naukri",
            )
            imported += 1
        for job in data.get("failed_jobs", []):
            record_failed_job(
                job=job,
                reason=job.get("reason", ""),
                timestamp=job.get("attempted_at") or fallback_ts or None,
                external_url=job.get("external_url", ""),
                platform=job.get("platform") or "naukri",
            )
            imported += 1
        for qa in data.get("questions_answered", []):
            record_qa_entry(
                question=qa.get("question", ""),
                options=qa.get("options", ""),
                answer=qa.get("answer", ""),
                recorded_at=fallback_ts or None,
            )
    return imported


def _platform_clause(platform: str | None) -> tuple[str, list[Any]]:
    p = (platform or "all").strip().lower()
    if p and p != "all" and p in VALID_PLATFORMS:
        return "platform = ?", [p]
    return "", []


def list_jobs(
    status: str | None = None,
    search: str | None = None,
    date: str | None = None,
    platform: str | None = None,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []

    p_clause, p_params = _platform_clause(platform)
    if p_clause:
        clauses.append(p_clause)
        params.extend(p_params)

    if status and status != "all":
        if status == "pending_portal":
            clauses.append("status IN ('external_portal', 'walkin')")
        else:
            clauses.append("status = ?")
            params.append(status)

    if search:
        like = f"%{search.strip()}%"
        clauses.append(
            "(title LIKE ? OR company LIKE ? OR reason LIKE ? OR notes LIKE ? "
            "OR recruiter_name LIKE ? OR skills LIKE ? OR location LIKE ? OR job_description LIKE ?)"
        )
        params.extend([like] * 8)

    if date:
        clauses.append("(substr(updated_at, 1, 10) = ? OR substr(applied_at, 1, 10) = ? OR substr(first_seen_at, 1, 10) = ?)")
        params.extend([date, date, date])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"SELECT * FROM jobs {where} ORDER BY updated_at DESC, id DESC"
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_job(job_id: int) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None


def update_job(
    job_id: int,
    status: str | None = None,
    notes: str | None = None,
    external_url: str | None = None,
    recruiter_name: str | None = None,
    recruiter_role: str | None = None,
    recruiter_linkedin: str | None = None,
    job_description: str | None = None,
    location: str | None = None,
    experience: str | None = None,
    skills: Any = None,
    match_score: str | None = None,
    platform: str | None = None,
) -> dict[str, Any] | None:
    init_db()
    existing = get_job(job_id)
    if not existing:
        return None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    new_status = status if status is not None else existing["status"]
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{new_status}'.")
    new_platform = _normalize_platform(platform) if platform is not None else existing["platform"]
    new_notes = notes if notes is not None else existing["notes"]
    new_ext_url = normalize_job_url(external_url, platform=new_platform) if external_url is not None else existing["external_url"]
    new_applied_at = existing["applied_at"]
    if new_status == "applied" and not new_applied_at:
        new_applied_at = now

    new_rec_name = recruiter_name.strip() if recruiter_name is not None else existing["recruiter_name"]
    new_rec_role = recruiter_role.strip() if recruiter_role is not None else existing["recruiter_role"]
    new_rec_li = recruiter_linkedin.strip() if recruiter_linkedin is not None else existing["recruiter_linkedin"]
    if new_rec_name and not new_rec_li:
        new_rec_li = build_linkedin_search_url(new_rec_name, existing["company"])

    new_jd = job_description.strip() if job_description is not None else existing["job_description"]
    new_loc = location.strip() if location is not None else existing["location"]
    new_exp = experience.strip() if experience is not None else existing["experience"]
    new_skills = _format_skills(skills) if skills is not None else existing["skills"]
    new_match = match_score.strip() if match_score is not None else existing["match_score"]

    with _connect() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = ?, notes = ?, external_url = ?, applied_at = ?, updated_at = ?,
                platform = ?, recruiter_name = ?, recruiter_role = ?, recruiter_linkedin = ?,
                job_description = ?, location = ?, experience = ?, skills = ?, match_score = ?
            WHERE id = ?
            """,
            (
                new_status,
                new_notes,
                new_ext_url,
                new_applied_at,
                now,
                new_platform,
                new_rec_name,
                new_rec_role,
                new_rec_li,
                new_jd,
                new_loc,
                new_exp,
                new_skills,
                new_match,
                job_id,
            ),
        )
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None


def delete_job(job_id: int) -> bool:
    init_db()
    with _connect() as conn:
        cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        return cur.rowcount > 0


def get_stats(platform: str | None = None) -> dict[str, Any]:
    init_db()
    today = datetime.now().strftime("%Y-%m-%d")
    p_clause, p_params = _platform_clause(platform)
    where_sql = f"WHERE {p_clause}" if p_clause else ""
    and_sql = f"AND {p_clause}" if p_clause else ""

    with _connect() as conn:
        rows = conn.execute(
            f"SELECT status, COUNT(*) as cnt FROM jobs {where_sql} GROUP BY status",
            p_params,
        ).fetchall()
        counts = {s: 0 for s in VALID_STATUSES}
        for r in rows:
            counts[r["status"]] = r["cnt"]

        applied_today = conn.execute(
            f"SELECT COUNT(*) as cnt FROM jobs WHERE status = 'applied' AND substr(applied_at, 1, 10) = ? {and_sql}",
            [today, *p_params],
        ).fetchone()["cnt"]

        plat_rows = conn.execute(
            "SELECT platform, status, COUNT(*) as cnt FROM jobs GROUP BY platform, status"
        ).fetchall()
        platform_totals: dict[str, int] = {"naukri": 0, "instahyre": 0, "linkedin": 0, "yc": 0, "manual": 0}
        platform_applied: dict[str, int] = {"naukri": 0, "instahyre": 0, "linkedin": 0, "yc": 0, "manual": 0}
        for pr in plat_rows:
            p_name = pr["platform"] or "naukri"
            platform_totals[p_name] = platform_totals.get(p_name, 0) + pr["cnt"]
            if pr["status"] == "applied":
                platform_applied[p_name] = platform_applied.get(p_name, 0) + pr["cnt"]

        qa_count = conn.execute("SELECT COUNT(*) as cnt FROM qa_log").fetchone()["cnt"]
        email_sent_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM email_logs WHERE status = 'sent'"
        ).fetchone()["cnt"]
        last_email = conn.execute(
            "SELECT * FROM email_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()

    return {
        "platform": (platform or "all").lower(),
        "total": sum(counts.values()),
        "applied": counts["applied"],
        "applied_today": applied_today,
        "external_portal": counts["external_portal"],
        "walkin": counts["walkin"],
        "pending_portal": counts["external_portal"] + counts["walkin"],
        "failed": counts["failed"],
        "ignored": counts["ignored"],
        "platform_totals": platform_totals,
        "platform_applied": platform_applied,
        "instahyre_total": platform_totals.get("instahyre", 0),
        "instahyre_applied": platform_applied.get("instahyre", 0),
        "linkedin_total": platform_totals.get("linkedin", 0),
        "linkedin_applied": platform_applied.get("linkedin", 0),
        "yc_total": platform_totals.get("yc", 0),
        "yc_applied": platform_applied.get("yc", 0),
        "naukri_total": platform_totals.get("naukri", 0),
        "naukri_applied": platform_applied.get("naukri", 0),
        "qa_count": qa_count,
        "email_sent_count": email_sent_count,
        "last_email": dict(last_email) if last_email else None,
        "db_path": DB_PATH,
    }


def get_daily_digest_data(target_date: str | None = None, platform: str | None = None) -> dict[str, Any]:
    init_db()
    day = target_date or datetime.now().strftime("%Y-%m-%d")
    p_clause, p_params = _platform_clause(platform)
    and_sql = f"AND {p_clause}" if p_clause else ""

    with _connect() as conn:
        applied_today = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT * FROM jobs
                WHERE status = 'applied' AND (substr(applied_at, 1, 10) = ? OR substr(updated_at, 1, 10) = ?)
                {and_sql}
                ORDER BY platform ASC, applied_at DESC, id DESC
                """,
                [day, day, *p_params],
            ).fetchall()
        ]
        pending_external = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT * FROM jobs
                WHERE status IN ('external_portal', 'walkin')
                {and_sql}
                ORDER BY updated_at DESC, id DESC
                """,
                p_params,
            ).fetchall()
        ]
        failed_today = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT * FROM jobs
                WHERE status = 'failed' AND substr(updated_at, 1, 10) = ?
                {and_sql}
                ORDER BY updated_at DESC, id DESC
                """,
                [day, *p_params],
            ).fetchall()
        ]
    return {
        "date": day,
        "platform": (platform or "all").lower(),
        "applied_today": applied_today,
        "pending_external": pending_external,
        "failed_today": failed_today,
    }


def list_qa_logs(limit: int = 200) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM qa_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def log_email(
    recipient: str,
    subject: str,
    applied_count: int,
    external_count: int,
    status: str,
    error: str = "",
) -> dict[str, Any]:
    init_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO email_logs (recipient, subject, applied_count, external_count, status, error, sent_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (recipient, subject, applied_count, external_count, status, error, now),
        )
        row = conn.execute("SELECT * FROM email_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def list_email_logs(limit: int = 30) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM email_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def jobs_to_csv(jobs: list[dict[str, Any]]) -> str:
    """Serialize job rows to RFC-4180 CSV with UTF-8 BOM-friendly columns for Excel/Sheets."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Platform",
        "Company",
        "Job Title",
        "Status",
        "Applied At",
        "Location",
        "Experience",
        "Match Score",
        "Skills",
        "Recruiter Name",
        "Recruiter Role",
        "Recruiter LinkedIn",
        "Hiring Team (All Contacts)",
        "External Portal URL",
        "Job URL",
        "Reason",
        "Notes",
        "Job Description",
        "Source",
        "Updated At",
    ])
    for job in jobs:
        team_list = _normalize_hiring_team(job.get("hiring_team"))
        team_str = "; ".join(
            f"{m['name']}" + (f" ({m['role']})" if m.get("role") else "") + (f" - {m['profile_url']}" if m.get("profile_url") else "")
            for m in team_list
        )
        writer.writerow([
            job.get("platform", "naukri"),
            job.get("company", ""),
            job.get("title", ""),
            job.get("status", ""),
            job.get("applied_at", ""),
            job.get("location", ""),
            job.get("experience", ""),
            job.get("match_score", ""),
            job.get("skills", ""),
            job.get("recruiter_name", ""),
            job.get("recruiter_role", ""),
            job.get("recruiter_linkedin", ""),
            team_str,
            job.get("external_url", ""),
            job.get("url", ""),
            job.get("reason", ""),
            job.get("notes", ""),
            job.get("job_description", ""),
            job.get("source", ""),
            job.get("updated_at", ""),
        ])
    return buf.getvalue()


def get_digest_csv(target_date: str | None = None, platform: str | None = None) -> tuple[str, str]:
    data = get_daily_digest_data(target_date, platform=platform)
    combined = data["pending_external"] + data["applied_today"] + data["failed_today"]
    plat_suffix = f"_{data['platform']}" if data["platform"] != "all" else ""
    filename = f"job_tracker_digest{plat_suffix}_{data['date']}.csv"
    return filename, jobs_to_csv(combined)


def get_calendar_month(year: int, month: int, platform: str | None = None) -> dict[str, Any]:
    """Return day-by-day funnel counts and summary stats for a YYYY-MM month."""
    init_db()
    prefix = f"{year:04d}-{month:02d}"
    p_clause, p_params = _platform_clause(platform)
    where_sql = f"WHERE {p_clause}" if p_clause else ""
    days: dict[str, dict[str, Any]] = {}

    def ensure_day(day_str: str) -> dict[str, Any]:
        if day_str not in days:
            days[day_str] = {
                "date": day_str,
                "applied": 0,
                "pending_portal": 0,
                "external_portal": 0,
                "walkin": 0,
                "failed": 0,
                "total": 0,
            }
        return days[day_str]

    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM jobs {where_sql} ORDER BY updated_at DESC, id DESC",
            p_params,
        ).fetchall()

    for r in rows:
        job = dict(r)
        status = job.get("status", "")
        if status == "ignored":
            continue

        if status == "applied":
            day_key = (job.get("applied_at") or job.get("updated_at") or "")[:10]
        elif status in ("external_portal", "walkin"):
            day_key = (job.get("first_seen_at") or job.get("updated_at") or "")[:10]
        else:
            day_key = (job.get("updated_at") or job.get("first_seen_at") or "")[:10]

        if not day_key.startswith(prefix):
            continue

        bucket = ensure_day(day_key)
        if status == "applied":
            bucket["applied"] += 1
        elif status == "external_portal":
            bucket["external_portal"] += 1
            bucket["pending_portal"] += 1
        elif status == "walkin":
            bucket["walkin"] += 1
            bucket["pending_portal"] += 1
        elif status == "failed":
            bucket["failed"] += 1
        bucket["total"] += 1

    total_applied = sum(d["applied"] for d in days.values())
    total_pending = sum(d["pending_portal"] for d in days.values())
    total_failed = sum(d["failed"] for d in days.values())
    active_days = sum(1 for d in days.values() if d["total"] > 0)
    avg_applied = round(total_applied / active_days, 1) if active_days else 0.0

    return {
        "month": prefix,
        "year": year,
        "month_num": month,
        "platform": (platform or "all").lower(),
        "days": days,
        "summary": {
            "applied": total_applied,
            "pending_portal": total_pending,
            "failed": total_failed,
            "total": total_applied + total_pending + total_failed,
            "active_days": active_days,
            "avg_applied_per_active_day": avg_applied,
        },
    }


def get_day_funnel(day_str: str, platform: str | None = None) -> dict[str, Any]:
    """Return the exact categorized job funnel for a single YYYY-MM-DD day."""
    init_db()
    p_clause, p_params = _platform_clause(platform)
    where_sql = f"WHERE {p_clause}" if p_clause else ""
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM jobs {where_sql} ORDER BY updated_at DESC, id DESC",
            p_params,
        ).fetchall()

    applied: list[dict[str, Any]] = []
    pending_portal: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for r in rows:
        job = dict(r)
        status = job.get("status", "")
        if status == "ignored":
            continue
        if status == "applied":
            if (job.get("applied_at") or job.get("updated_at") or "")[:10] == day_str:
                applied.append(job)
        elif status in ("external_portal", "walkin"):
            if (job.get("first_seen_at") or job.get("updated_at") or "")[:10] == day_str:
                pending_portal.append(job)
        elif status == "failed":
            if (job.get("updated_at") or job.get("first_seen_at") or "")[:10] == day_str:
                failed.append(job)

    total_actionable = len(applied) + len(pending_portal)
    completion_pct = round((len(applied) / total_actionable) * 100) if total_actionable else 0

    return {
        "date": day_str,
        "platform": (platform or "all").lower(),
        "applied": applied,
        "pending_portal": pending_portal,
        "failed": failed,
        "summary": {
            "applied": len(applied),
            "pending_portal": len(pending_portal),
            "failed": len(failed),
            "completion_pct": completion_pct,
        },
    }
