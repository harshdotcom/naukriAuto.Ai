"""Local dashboard HTTP server: static UI + JSON API.

The API is the single control surface for the whole system — settings,
profile documents, bot runs, the application tracker and email digests.
"""

from __future__ import annotations

import json
import mimetypes
import re
from dataclasses import dataclass
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from app.core import extension_relay, settings
from app.core.paths import DASHBOARD_STATIC_DIR, ensure_data_dirs
from app.database.applications_db import (
    VALID_STATUSES,
    delete_job,
    get_calendar_month,
    get_day_funnel,
    get_digest_csv,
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
from app.database.outreach_db import (
    MAX_BULK_DELETE,
    delete_outreach,
    delete_outreach_by_status,
    delete_outreach_many,
    list_outreach,
    outreach_counts,
    update_outreach,
)
from app.services import bot_manager, profile
from app.services.email_digest import build_digest_content, get_public_email_config, send_daily_digest
from app.services.readiness import get_readiness, integration_flags

JOB_FIELDS = (
    "url", "external_url", "recruiter_name", "recruiter_role", "recruiter_linkedin",
    "job_description", "location", "experience", "skills", "match_score",
)


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    body: dict[str, Any]
    params: tuple[str, ...] = ()

    def arg(self, name: str, default: str = "") -> str:
        return (self.query.get(name) or [default])[0]

    @property
    def platform(self) -> str:
        return self.arg("platform", "all")


@dataclass
class Response:
    body: bytes
    content_type: str = "application/json; charset=utf-8"
    status: int = 200
    headers: dict[str, str] | None = None


Handler = Callable[[Request], Any]
_ROUTES: list[tuple[str, re.Pattern[str], Handler]] = []


def route(method: str, pattern: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        _ROUTES.append((method, re.compile(f"^{pattern}$"), fn))
        return fn
    return register


def _valid_date(value: str | None) -> str | None:
    if not value:
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        raise ApiError("Invalid date format. Use YYYY-MM-DD.")
    return value


def _safe_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "", value.lower()) or "all"


# --------------------------------------------------------------------------
# System: readiness, settings, profile documents
# --------------------------------------------------------------------------

@route("GET", "/api/integrations")
def _integrations(req: Request):
    return integration_flags()


@route("GET", "/api/readiness")
def _readiness(req: Request):
    return get_readiness()


@route("GET", "/api/settings")
def _get_settings(req: Request):
    return settings.public_settings()


@route("PUT", "/api/settings")
def _put_settings(req: Request):
    try:
        changed = settings.update_settings(req.body.get("values") or {}, clear=req.body.get("clear") or [])
    except ValueError as e:
        raise ApiError(str(e))
    return {"ok": True, "changed": changed, **settings.public_settings()}


@route("GET", "/api/profile")
def _get_profile(req: Request):
    return {"documents": profile.get_documents()}


@route("PUT", "/api/profile/(resume|system_prompt|human_prompt)")
def _put_profile(req: Request):
    content = req.body.get("content")
    if not isinstance(content, str):
        raise ApiError("'content' must be a string.")
    try:
        profile.save_document(req.params[0], content)
    except ValueError as e:
        raise ApiError(str(e))
    return {"ok": True}


# --------------------------------------------------------------------------
# Bot runs
# --------------------------------------------------------------------------

@route("GET", "/api/runs")
def _list_runs(req: Request):
    platforms = {
        key: {
            "label": spec.label,
            "supports_dry_run": spec.supports_dry_run,
            "supports_easy_only": spec.supports_easy_only,
            "max_cap": spec.max_cap,
        }
        for key, spec in bot_manager.PLATFORMS.items()
    }
    return {"platforms": platforms, "runs": bot_manager.list_runs()}


@route("POST", "/api/runs")
def _start_run(req: Request):
    platform = str(req.body.get("platform") or "").lower()
    readiness = get_readiness().get(platform)
    if readiness and not readiness["ready"]:
        missing = [c["label"] for c in readiness["checks"] if c["required"] and not c["ok"]]
        raise ApiError(f"Missing setup: {', '.join(missing)}.")
    raw_max = req.body.get("max_applications")
    try:
        max_apps = int(raw_max) if raw_max not in (None, "") else None
    except (TypeError, ValueError):
        raise ApiError("max_applications must be a number.")
    result = bot_manager.start_bot_run(
        platform,
        max_applications=max_apps,
        dry_run=bool(req.body.get("dry_run", False)),
        easy_only=bool(req.body.get("easy_only", False)),
    )
    if not result.get("ok"):
        raise ApiError(result.get("error", "Could not start run."), status=409)
    return result


@route("GET", "/api/runs/([A-Za-z0-9_]+)")
def _run_detail(req: Request):
    tail = max(1, min(int(req.arg("tail", "300") or 300), 1000))
    result = bot_manager.get_bot_status(run_id=req.params[0], tail_lines=tail)
    if not result.get("ok"):
        raise ApiError(result.get("error", "Run not found."), status=404)
    return result["run"]


@route("POST", "/api/runs/([A-Za-z0-9_]+)/stop")
def _stop_run(req: Request):
    result = bot_manager.stop_bot_run(req.params[0])
    if not result.get("ok"):
        raise ApiError(result.get("error", "Could not stop run."), status=409)
    return result


# --------------------------------------------------------------------------
# Applications tracker
# --------------------------------------------------------------------------

@route("GET", "/api/stats")
def _stats(req: Request):
    return get_stats(platform=req.platform)


@route("GET", "/api/calendar")
def _calendar(req: Request):
    now = datetime.now()
    m = re.match(r"^(\d{4})-(\d{2})$", req.arg("month", f"{now.year:04d}-{now.month:02d}"))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ApiError("Invalid month. Use YYYY-MM.")
    return get_calendar_month(int(m.group(1)), int(m.group(2)), platform=req.platform)


@route("GET", "/api/calendar/day")
def _calendar_day(req: Request):
    day = _valid_date(req.arg("date")) or datetime.now().strftime("%Y-%m-%d")
    return get_day_funnel(day, platform=req.platform)


@route("GET", "/api/jobs")
def _jobs(req: Request):
    return {"jobs": list_jobs(
        status=req.arg("status", "all"), search=req.arg("search"),
        date=_valid_date(req.arg("date")), platform=req.platform,
    )}


@route("GET", "/api/jobs/export.csv")
def _jobs_csv(req: Request):
    date = _valid_date(req.arg("date"))
    if req.arg("scope") == "digest":
        filename, csv_text = get_digest_csv(target_date=date, platform=req.platform)
    else:
        status = req.arg("status", "all")
        rows = list_jobs(status=status, search=req.arg("search"), date=date, platform=req.platform)
        stamp = date or datetime.now().strftime("%Y-%m-%d")
        filename = f"job_tracker_{_safe_slug(req.platform)}_{_safe_slug(status)}_{stamp}.csv"
        csv_text = jobs_to_csv(rows)
    return Response(
        csv_text.encode("utf-8-sig"),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@route("POST", "/api/jobs")
def _create_job(req: Request):
    body = req.body
    title, company = (body.get("title") or "").strip(), (body.get("company") or "").strip()
    status = (body.get("status") or "external_portal").strip()
    platform = (body.get("platform") or "manual").strip().lower()
    if not title or not company:
        raise ApiError("Both 'title' and 'company' are required.")
    if status not in VALID_STATUSES:
        raise ApiError(f"Invalid status: {status}")
    job = upsert_job(
        job={"platform": platform, "title": title, "company": company, **{f: body.get(f, "") for f in JOB_FIELDS}},
        status=status,
        reason=body.get("reason", ""),
        source="manual",
        external_url=body.get("external_url", ""),
        notes=body.get("notes", ""),
        platform=platform,
    )
    return Response(json.dumps({"job": job}).encode(), status=201)


@route("PATCH", r"/api/jobs/(\d+)")
def _update_job(req: Request):
    fields = {f: req.body.get(f) for f in (*JOB_FIELDS, "status", "notes", "platform") if f != "url"}
    try:
        updated = update_job(job_id=int(req.params[0]), **fields)
    except ValueError as e:
        raise ApiError(str(e))
    if not updated:
        raise ApiError("Job not found", status=404)
    return {"job": updated}


@route("DELETE", r"/api/jobs/(\d+)")
def _delete_job(req: Request):
    if not delete_job(int(req.params[0])):
        raise ApiError("Job not found", status=404)
    return {"ok": True}


@route("GET", "/api/qa")
def _qa(req: Request):
    return {"qa": list_qa_logs()}


@route("POST", "/api/reports/import")
def _import_reports(req: Request):
    return {"ok": True, "imported_records": import_legacy_reports(), "stats": get_stats()}


# --------------------------------------------------------------------------
# Post outreach: email drafts written from LinkedIn hiring posts
# --------------------------------------------------------------------------

@route("GET", "/api/outreach")
def _outreach(req: Request):
    try:
        items = list_outreach(status=req.arg("status", "draft"))
    except ValueError as e:
        raise ApiError(str(e))
    settings.reload()
    return {"items": items, "counts": outreach_counts(), "gmail_account": settings.get_str("GMAIL_ACCOUNT")}


@route("PATCH", r"/api/outreach/(\d+)")
def _update_outreach(req: Request):
    try:
        item = update_outreach(int(req.params[0]), req.body)
    except ValueError as e:
        raise ApiError(str(e))
    if not item:
        raise ApiError("Draft not found", status=404)
    return {"item": item, "counts": outreach_counts()}


@route("POST", "/api/outreach/delete")
def _bulk_delete_outreach(req: Request):
    """Body: {"ids": [1, 2, ...]} to delete those rows, or {"status": "dismissed"} to delete all dismissed."""
    status, ids = req.body.get("status"), req.body.get("ids")
    if status is not None:
        try:
            deleted = delete_outreach_by_status(str(status))
        except ValueError as e:
            raise ApiError(str(e))
    elif isinstance(ids, list) and ids and all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        if len(ids) > MAX_BULK_DELETE:
            raise ApiError(f"At most {MAX_BULK_DELETE} items at a time.")
        deleted = delete_outreach_many(ids)
    else:
        raise ApiError("Send 'ids' (a non-empty list of numbers) or 'status'.")
    return {"ok": True, "deleted": deleted, "counts": outreach_counts()}


@route("DELETE", r"/api/outreach/(\d+)")
def _delete_outreach(req: Request):
    if not delete_outreach(int(req.params[0])):
        raise ApiError("Draft not found", status=404)
    return {"ok": True, "counts": outreach_counts()}


# --------------------------------------------------------------------------
# Email digest
# --------------------------------------------------------------------------

@route("GET", "/api/email/config")
def _email_config(req: Request):
    return get_public_email_config()


@route("GET", "/api/email/logs")
def _email_logs(req: Request):
    return {"logs": list_email_logs()}


@route("GET", "/api/email/preview")
def _email_preview(req: Request):
    return build_digest_content(
        target_date=_valid_date(req.arg("date")),
        dashboard_url=get_public_email_config()["dashboard_url"],
        platform=req.platform,
    )


@route("POST", "/api/email/send")
def _email_send(req: Request):
    body = req.body
    result = send_daily_digest(
        target_date=_valid_date(body.get("date")),
        recipient_override=body.get("to") or None,
        dry_run=bool(body.get("dry_run", False)),
        include_csv=bool(body.get("include_csv", True)),
        platform=body.get("platform") or "all",
    )
    if not result.get("ok"):
        raise ApiError(result.get("error", "Email failed."))
    return result


# --------------------------------------------------------------------------
# HTTP plumbing
# --------------------------------------------------------------------------

class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "AutoAIDashboard/2.0"

    def log_message(self, format: str, *args) -> None:
        if "/api/runs/" in self.path and self.command == "GET":
            return  # live-log polling would flood the console
        print(f"[Dashboard] {self.address_string()} - {format % args}")

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        if method == "GET" and not parsed.path.startswith("/api/"):
            self._send_static("index.html" if parsed.path in ("/", "/index.html") else parsed.path.removeprefix("/static/"))
            return
        try:
            if method != "GET":
                self._reject_cross_site()
            for route_method, pattern, handler in _ROUTES:
                match = pattern.match(parsed.path)
                if match and route_method == method:
                    body = self._read_json_body() if method in ("POST", "PUT", "PATCH") else {}
                    result = handler(Request(method, parsed.path, parse_qs(parsed.query), body, match.groups()))
                    self._send(result if isinstance(result, Response) else Response(json.dumps(result).encode()))
                    return
            raise ApiError("Not found", status=404)
        except ApiError as e:
            self._send(Response(json.dumps({"ok": False, "error": str(e)}).encode(), status=e.status))
        except Exception as e:  # never leak a stack trace to the browser
            print(f"[Dashboard] Error handling {method} {parsed.path}: {e!r}")
            self._send(Response(json.dumps({"ok": False, "error": "Internal server error"}).encode(), status=500))

    def _reject_cross_site(self) -> None:
        """State-changing calls must come from this dashboard, not another site open in the browser."""
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and urlparse(origin).netloc != host:
            raise ApiError("Cross-origin request rejected.", status=403)
        if self.command in ("POST", "PUT", "PATCH") and "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ApiError("Content-Type must be application/json.", status=415)

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError("Invalid JSON body")
        if not isinstance(data, dict):
            raise ApiError("JSON body must be an object")
        return data

    def _send(self, resp: Response) -> None:
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (resp.headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(resp.body)

    def _send_static(self, rel_path: str) -> None:
        static_root = DASHBOARD_STATIC_DIR.resolve()
        target = (static_root / rel_path).resolve()
        if static_root not in target.parents or not target.is_file():
            self._send(Response(b'{"error": "Not found"}', status=404))
            return
        mime_type, _ = mimetypes.guess_type(str(target))
        self._send(Response(target.read_bytes(), content_type=f"{mime_type or 'application/octet-stream'}; charset=utf-8"))


def run_server(host: str = "127.0.0.1", port: int = 8787) -> None:
    ensure_data_dirs()
    init_db()
    import_legacy_reports()
    extension_relay.start_in_background()
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"🚀 AutoAI Dashboard running at http://{host}:{port}")
    print("   Configure, run and monitor every bot from the browser. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Dashboard stopped.")
    finally:
        server.server_close()
