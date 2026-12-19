import json
import os
import re
from datetime import datetime
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from app.database.applications_db import (
    VALID_STATUSES,
    delete_job,
    get_calendar_month,
    get_day_funnel,
    get_digest_csv,
    get_job,
    get_stats,
    import_legacy_reports,
    init_db,
    jobs_to_csv,
    list_email_logs,
    list_jobs,
    list_qa_logs,
    update_job,
    upsert_job,
)
from app.instahyre.login import is_instahyre_configured
from app.mcp.runner_manager import get_bot_status as _get_bot_status
from app.mcp.runner_manager import start_bot_run, stop_bot_run as _stop_bot_run
from app.utils.email_digest import (
    build_digest_content,
    get_public_email_config,
    send_daily_digest,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXPORTS_DIR = os.path.join(BASE_DIR, "data", "exports")
RESUME_PATH = os.path.join(BASE_DIR, "data", "resume.txt")

load_dotenv(os.path.join(BASE_DIR, ".env"))
init_db()


def _create_mcp(host: str = "127.0.0.1", port: int = 8788, allow_remote_host: bool = False) -> FastMCP:
    # Allow external tunnel Host headers (e.g. ngrok / cloudflared) when running HTTP for ChatGPT.
    sec = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if allow_remote_host
        else None
    )
    kwargs: dict[str, Any] = {
        "name": "AutoAI Job Tracker",
        "instructions": (
            "Control and inspect the local AutoAI Job Tracker for Naukri and Instahyre. "
            "Bot apply tools run in the background — always monitor with get_bot_status. "
            "Prefer dry_run=True first before live applying or sending emails unless the user explicitly confirms live action."
        ),
        "host": host,
        "port": port,
    }
    if sec is not None:
        kwargs["transport_security"] = sec
    return FastMCP(**kwargs)


mcp = _create_mcp()


def _compact_job(job: dict[str, Any], include_jd: bool = False) -> dict[str, Any]:
    out = {
        "id": job.get("id"),
        "platform": job.get("platform"),
        "company": job.get("company"),
        "title": job.get("title"),
        "status": job.get("status"),
        "location": job.get("location") or "",
        "experience": job.get("experience") or "",
        "match_score": job.get("match_score") or "",
        "skills": job.get("skills") or "",
        "recruiter_name": job.get("recruiter_name") or "",
        "recruiter_role": job.get("recruiter_role") or "",
        "recruiter_linkedin": job.get("recruiter_linkedin") or "",
        "external_url": job.get("external_url") or "",
        "url": job.get("url") or "",
        "reason": job.get("reason") or "",
        "notes": job.get("notes") or "",
        "applied_at": job.get("applied_at") or "",
        "updated_at": job.get("updated_at") or "",
        "has_jd": bool((job.get("job_description") or "").strip()),
    }
    if include_jd:
        out["job_description"] = job.get("job_description") or ""
    return out


def _register_all(server: FastMCP) -> None:
    # ------------------------------------------------------------------
    # 1. INTEGRATIONS & BOT CONTROL (APPLY / DRY RUN / MONITOR / STOP)
    # ------------------------------------------------------------------

    @server.tool()
    def get_integrations_status() -> dict[str, Any]:
        """Check which AutoAI integrations and prerequisites are configured (booleans only, never exposes secrets)."""
        load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
        resume_ok = os.path.isfile(RESUME_PATH) and os.path.getsize(RESUME_PATH) > 0
        sys_prompt_ok = os.path.isfile(os.path.join(BASE_DIR, "data", "system_prompt.txt"))
        human_prompt_ok = os.path.isfile(os.path.join(BASE_DIR, "data", "human_prompt.txt"))
        groq_ok = bool(os.getenv("GROQ_API_KEY", "").strip())
        naukri_ok = bool(os.getenv("NAUKRI_EMAIL", "").strip() and os.getenv("NAUKRI_PASSWORD", "").strip())
        instahyre_ok = is_instahyre_configured()
        email_cfg = get_public_email_config()
        return {
            "naukri_credentials_configured": naukri_ok,
            "instahyre_credentials_configured": instahyre_ok,
            "groq_api_key_configured": groq_ok,
            "resume_present": resume_ok,
            "prompts_present": sys_prompt_ok and human_prompt_ok,
            "email_digest_configured": bool(email_cfg.get("configured")),
            "email_recipient": email_cfg.get("to_email") if email_cfg.get("configured") else "",
            "dashboard_url": email_cfg.get("dashboard_url", "http://127.0.0.1:8787"),
            "ready_for_naukri_apply": naukri_ok and groq_ok and resume_ok and sys_prompt_ok and human_prompt_ok,
            "ready_for_instahyre_apply": True,  # Supports manual browser login if env vars blank
        }

    @server.tool()
    def start_naukri_apply() -> dict[str, Any]:
        """Launch the Naukri automated apply bot (main.py) in the background with a visible browser window.

        Requires NAUKRI_EMAIL, NAUKRI_PASSWORD, GROQ_API_KEY, data/resume.txt, and prompt files.
        Use get_bot_status to track progress and logs, or stop_bot_run to stop it.
        """
        status = get_integrations_status()
        if not status["ready_for_naukri_apply"]:
            missing = []
            if not status["naukri_credentials_configured"]:
                missing.append("NAUKRI_EMAIL/NAUKRI_PASSWORD in .env")
            if not status["groq_api_key_configured"]:
                missing.append("GROQ_API_KEY in .env")
            if not status["resume_present"]:
                missing.append("data/resume.txt")
            if not status["prompts_present"]:
                missing.append("data/system_prompt.txt & data/human_prompt.txt")
            return {
                "ok": False,
                "error": f"Naukri bot prerequisites missing: {', '.join(missing)}.",
            }
        return start_bot_run(platform="naukri", dry_run=False)

    @server.tool()
    def start_instahyre_apply(max_applications: int = 10, dry_run: bool = True) -> dict[str, Any]:
        """Launch the Instahyre bot (instahyre_bot.py) in the background.

        Defaults to dry_run=True (scrapes recruiter, LinkedIn, and JD into the tracker without clicking Apply).
        Set dry_run=False only when the user explicitly wants to submit live applications.
        max_applications is clamped between 1 and 100.
        """
        cap = max(1, min(int(max_applications), 100))
        return start_bot_run(platform="instahyre", max_applications=cap, dry_run=bool(dry_run))

    @server.tool()
    def get_bot_status(run_id: str | None = None, tail_lines: int = 30) -> dict[str, Any]:
        """Inspect active and recent Naukri/Instahyre bot runs, including live status and tail of logs."""
        return _get_bot_status(run_id=run_id, tail_lines=max(1, min(int(tail_lines), 200)))

    @server.tool()
    def stop_bot_run(run_id: str) -> dict[str, Any]:
        """Gracefully terminate a currently running Naukri or Instahyre bot subprocess by its run_id."""
        return _stop_bot_run(run_id)

    # ------------------------------------------------------------------
    # 2. READ & SEARCH APPLICATIONS
    # ------------------------------------------------------------------

    @server.tool()
    def get_dashboard_stats(platform: str = "all") -> dict[str, Any]:
        """Get summary KPI counts (applied, pending portal, failed, ignored, Q&A count, email history) across platforms."""
        plat = (platform or "all").strip().lower()
        return get_stats(platform=plat)

    @server.tool()
    def list_applications(
        status: str = "all",
        platform: str = "all",
        search: str = "",
        date: str = "",
        limit: int = 50,
        include_jd: bool = False,
    ) -> dict[str, Any]:
        """Search and list tracked job applications.

        Args:
            status: 'all', 'applied', 'pending_portal' (external_portal + walkin), 'external_portal', 'walkin', 'failed', or 'ignored'.
            platform: 'all', 'naukri', 'instahyre', or 'manual'.
            search: Optional text filter across company, title, recruiter, location, skills, notes, and JD.
            date: Optional YYYY-MM-DD filter.
            limit: Maximum rows returned (1–200, default 50).
            include_jd: Set True only when full job description text is needed.
        """
        lim = max(1, min(int(limit), 200))
        rows = list_jobs(
            status=(status or "all").strip(),
            search=(search or "").strip(),
            date=(date or "").strip() or None,
            platform=(platform or "all").strip(),
        )
        total = len(rows)
        return {
            "total_matching": total,
            "returned": min(total, lim),
            "truncated": total > lim,
            "jobs": [_compact_job(r, include_jd=include_jd) for r in rows[:lim]],
        }

    @server.tool()
    def get_application_details(job_id: int) -> dict[str, Any]:
        """Get the complete record for a single application by job_id, including full job description and recruiter links."""
        job = get_job(int(job_id))
        if not job:
            return {"ok": False, "error": f"Job ID {job_id} not found."}
        return {"ok": True, "job": job}

    @server.tool()
    def get_calendar_funnel(
        month: str | None = None,
        date: str | None = None,
        platform: str = "all",
    ) -> dict[str, Any]:
        """Get daily or monthly job-application funnel metrics.

        Provide date (YYYY-MM-DD) for a single day's categorized lists (applied, pending portal, failed),
        or month (YYYY-MM) for a full month summary. Defaults to the current month.
        """
        plat = (platform or "all").strip().lower()
        if date:
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", date.strip()):
                return {"ok": False, "error": "Invalid date format. Use YYYY-MM-DD."}
            day_data = get_day_funnel(date.strip(), platform=plat)
            return {
                "ok": True,
                "date": day_data["date"],
                "platform": day_data["platform"],
                "summary": day_data["summary"],
                "applied": [_compact_job(j) for j in day_data["applied"]],
                "pending_portal": [_compact_job(j) for j in day_data["pending_portal"]],
                "failed": [_compact_job(j) for j in day_data["failed"]],
            }

        now = datetime.now()
        target_month = (month or f"{now.year:04d}-{now.month:02d}").strip()
        m = re.match(r"^(\d{4})-(\d{2})$", target_month)
        if not m:
            return {"ok": False, "error": "Invalid month format. Use YYYY-MM."}
        year, month_num = int(m.group(1)), int(m.group(2))
        if not (1 <= month_num <= 12):
            return {"ok": False, "error": "Month must be between 01 and 12."}
        return {"ok": True, **get_calendar_month(year, month_num, platform=plat)}

    @server.tool()
    def list_qa_history(search: str = "", limit: int = 50) -> dict[str, Any]:
        """List saved recruiter questionnaire Q&A entries, optionally filtered by keyword."""
        rows = list_qa_logs(limit=max(1, min(int(limit) * 3 if search else int(limit), 500)))
        q = (search or "").strip().lower()
        if q:
            rows = [
                r
                for r in rows
                if q in (r.get("question") or "").lower()
                or q in (r.get("answer") or "").lower()
                or q in (r.get("options") or "").lower()
            ]
        lim = max(1, min(int(limit), 200))
        return {"total_matching": len(rows), "qa": rows[:lim]}

    # ------------------------------------------------------------------
    # 3. CREATE, UPDATE, DELETE & SYNC APPLICATIONS
    # ------------------------------------------------------------------

    @server.tool()
    def add_application(
        company: str,
        title: str,
        platform: str = "manual",
        status: str = "external_portal",
        url: str = "",
        external_url: str = "",
        location: str = "",
        experience: str = "",
        skills: str = "",
        recruiter_name: str = "",
        recruiter_role: str = "",
        recruiter_linkedin: str = "",
        job_description: str = "",
        match_score: str = "",
        notes: str = "",
        reason: str = "",
    ) -> dict[str, Any]:
        """Add or upsert a job application record into the local tracker database."""
        comp = company.strip()
        role = title.strip()
        st = status.strip()
        if not comp or not role:
            return {"ok": False, "error": "Both company and title are required."}
        if st not in VALID_STATUSES:
            return {"ok": False, "error": f"Invalid status '{st}'. Allowed: {sorted(VALID_STATUSES)}."}
        job = upsert_job(
            job={
                "platform": platform.strip().lower(),
                "company": comp,
                "title": role,
                "url": url.strip(),
                "external_url": external_url.strip(),
                "location": location.strip(),
                "experience": experience.strip(),
                "skills": skills.strip(),
                "recruiter_name": recruiter_name.strip(),
                "recruiter_role": recruiter_role.strip(),
                "recruiter_linkedin": recruiter_linkedin.strip(),
                "job_description": job_description.strip(),
                "match_score": match_score.strip(),
            },
            status=st,
            reason=reason.strip(),
            source="manual",
            external_url=external_url.strip(),
            notes=notes.strip(),
            platform=platform.strip().lower(),
        )
        return {"ok": True, "job": _compact_job(job)}

    @server.tool()
    def update_application(
        job_id: int,
        status: str | None = None,
        notes: str | None = None,
        external_url: str | None = None,
        recruiter_name: str | None = None,
        recruiter_role: str | None = None,
        recruiter_linkedin: str | None = None,
        location: str | None = None,
        experience: str | None = None,
        skills: str | None = None,
        match_score: str | None = None,
        job_description: str | None = None,
        platform: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing application (e.g., mark a pending portal job as 'applied' or attach recruiter details/notes)."""
        if status is not None and status not in VALID_STATUSES:
            return {"ok": False, "error": f"Invalid status '{status}'. Allowed: {sorted(VALID_STATUSES)}."}
        try:
            updated = update_job(
                job_id=int(job_id),
                status=status,
                notes=notes,
                external_url=external_url,
                recruiter_name=recruiter_name,
                recruiter_role=recruiter_role,
                recruiter_linkedin=recruiter_linkedin,
                job_description=job_description,
                location=location,
                experience=experience,
                skills=skills,
                match_score=match_score,
                platform=platform,
            )
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        if not updated:
            return {"ok": False, "error": f"Job ID {job_id} not found."}
        return {"ok": True, "job": _compact_job(updated)}

    @server.tool()
    def delete_application(job_id: int) -> dict[str, Any]:
        """Delete an application record permanently from data/applications.db by job_id."""
        ok = delete_job(int(job_id))
        if not ok:
            return {"ok": False, "error": f"Job ID {job_id} not found."}
        return {"ok": True, "deleted_id": int(job_id)}

    @server.tool()
    def sync_legacy_reports() -> dict[str, Any]:
        """Import any new JSON application reports from data/reports/ into the tracker database."""
        count = import_legacy_reports()
        return {"ok": True, "imported_records": count, "stats": get_stats()}

    # ------------------------------------------------------------------
    # 4. EMAIL DIGEST & CSV EXPORT
    # ------------------------------------------------------------------

    @server.tool()
    def preview_daily_digest(date: str | None = None, platform: str = "all") -> dict[str, Any]:
        """Preview the subject, counts, and plain-text body of the daily email digest without sending it."""
        cfg = get_public_email_config()
        digest = build_digest_content(
            target_date=(date or "").strip() or None,
            dashboard_url=cfg["dashboard_url"],
            platform=(platform or "all").strip(),
        )
        return {
            "date": digest["date"],
            "platform": digest["platform"],
            "subject": digest["subject"],
            "applied_count": digest["applied_count"],
            "external_count": digest["external_count"],
            "failed_count": digest["failed_count"],
            "plain_text": digest["plain_text"],
            "recent_logs": list_email_logs(limit=5),
        }

    @server.tool()
    def send_email_digest(
        date: str | None = None,
        platform: str = "all",
        to_email: str = "",
        include_csv: bool = True,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Send (or dry-run) the daily email digest with optional CSV tracker attachment.

        Defaults to dry_run=True for safety. Pass dry_run=False only when the user explicitly requests sending the email.
        """
        return send_daily_digest(
            target_date=(date or "").strip() or None,
            recipient_override=(to_email or "").strip() or None,
            dry_run=bool(dry_run),
            include_csv=bool(include_csv),
            platform=(platform or "all").strip(),
        )

    @server.tool()
    def export_applications_csv(
        scope: str = "filtered",
        status: str = "all",
        platform: str = "all",
        search: str = "",
        date: str = "",
    ) -> dict[str, Any]:
        """Export applications to a CSV file inside data/exports/ and return its path and row count.

        scope: 'filtered' (uses status/platform/search/date filters) or 'digest' (daily digest scope).
        """
        os.makedirs(EXPORTS_DIR, exist_ok=True)
        clean_date = (date or "").strip() or None
        plat = (platform or "all").strip()
        if scope == "digest":
            filename, csv_text = get_digest_csv(target_date=clean_date, platform=plat)
            row_count = max(0, len(csv_text.splitlines()) - 1)
        else:
            rows = list_jobs(status=(status or "all").strip(), search=(search or "").strip(), date=clean_date, platform=plat)
            stamp = clean_date or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            safe_plat = re.sub(r"[^a-z0-9_-]", "", plat.lower()) or "all"
            safe_status = re.sub(r"[^a-z0-9_-]", "", (status or "all").lower()) or "all"
            filename = f"job_tracker_{safe_plat}_{safe_status}_{stamp}.csv"
            csv_text = jobs_to_csv(rows)
            row_count = len(rows)

        out_path = os.path.join(EXPORTS_DIR, filename)
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(csv_text)
        return {"ok": True, "file_path": out_path, "filename": filename, "row_count": row_count}

    # ------------------------------------------------------------------
    # 5. READ-ONLY RESOURCES FOR LLM CONTEXT
    # ------------------------------------------------------------------

    @server.resource("autoai://stats")
    def resource_stats() -> str:
        """Current AutoAI Job Tracker summary statistics as JSON."""
        return json.dumps(get_stats(platform="all"), indent=2)

    @server.resource("autoai://resume")
    def resource_resume() -> str:
        """Candidate resume text from data/resume.txt for tailoring answers and follow-ups."""
        if not os.path.isfile(RESUME_PATH):
            return "No resume found at data/resume.txt."
        with open(RESUME_PATH, "r", encoding="utf-8", errors="replace") as f:
            return f.read()


_register_all(mcp)


class _BearerAuthMiddleware:
    """Optional Bearer-token gate for HTTP/SSE MCP transports (skips /health)."""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path == "/health":
                resp = JSONResponse({"ok": True, "service": "autoai-job-tracker-mcp"})
                await resp(scope, receive, send)
                return
            if self.token:
                headers = dict(scope.get("headers") or [])
                auth = headers.get(b"authorization", b"").decode("utf-8", errors="ignore")
                if auth != f"Bearer {self.token}":
                    resp = JSONResponse({"error": "Unauthorized. Provide valid Bearer MCP_AUTH_TOKEN."}, status_code=401)
                    await resp(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def build_http_app(transport: str = "streamable-http", host: str = "127.0.0.1", port: int = 8788):
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    token = os.getenv("MCP_AUTH_TOKEN", "").strip()
    server = _create_mcp(host=host, port=port, allow_remote_host=True)
    _register_all(server)

    if transport == "sse":
        starlette_app = server.sse_app()
    else:
        starlette_app = server.streamable_http_app()

    return _BearerAuthMiddleware(starlette_app, token=token), bool(token)


def run_mcp(transport: str = "stdio", host: str = "127.0.0.1", port: int = 8788) -> None:
    if transport == "stdio":
        mcp.run(transport="stdio")
        return

    import uvicorn

    app, auth_enabled = build_http_app(transport=transport, host=host, port=port)
    endpoint = "/sse" if transport == "sse" else "/mcp"
    print(f"AutoAI MCP Server ({transport}) running at http://{host}:{port}{endpoint}", flush=True)
    print(f"Health check: http://{host}:{port}/health", flush=True)
    if auth_enabled:
        print("Auth: Bearer MCP_AUTH_TOKEN enabled.", flush=True)
    elif host not in {"127.0.0.1", "localhost"}:
        print("WARNING: Exposed on non-loopback host without MCP_AUTH_TOKEN set in .env!", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="info")
