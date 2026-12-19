import json
import mimetypes
import os
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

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
from app.instahyre.login import is_instahyre_configured
from app.linkedin.config import is_linkedin_configured
from app.utils.email_digest import (
    build_digest_content,
    get_public_email_config,
    send_daily_digest,
)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        print(f"[Dashboard] {self.address_string()} - {format % args}")

    def _send_json(self, payload: dict | list, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, rel_path: str) -> None:
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path))
        if not safe_path.startswith(STATIC_DIR) or not os.path.isfile(safe_path):
            self._send_json({"error": "Not found"}, status=404)
            return
        mime_type, _ = mimetypes.guess_type(safe_path)
        with open(safe_path, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> dict:
        length_raw = self.headers.get("Content-Length", "0")
        try:
            length = int(length_raw)
        except ValueError:
            return {}
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        platform = (qs.get("platform") or ["all"])[0]

        if path == "/api/integrations":
            self._send_json({
                "naukri_configured": bool(os.getenv("NAUKRI_EMAIL") and os.getenv("NAUKRI_PASSWORD")),
                "instahyre_configured": is_instahyre_configured(),
                "linkedin_configured": is_linkedin_configured(),
                "email_configured": get_public_email_config().get("configured", False),
            })
            return

        if path == "/api/stats":
            self._send_json(get_stats(platform=platform))
            return

        if path == "/api/calendar":
            now = datetime.now()
            month_param = (qs.get("month") or [f"{now.year:04d}-{now.month:02d}"])[0]
            m = re.match(r"^(\d{4})-(\d{2})$", month_param)
            if not m:
                self._send_json({"error": "Invalid month format. Use YYYY-MM."}, status=400)
                return
            year, month_num = int(m.group(1)), int(m.group(2))
            if not (1 <= month_num <= 12):
                self._send_json({"error": "Month must be between 01 and 12."}, status=400)
                return
            self._send_json(get_calendar_month(year, month_num, platform=platform))
            return

        if path == "/api/calendar/day":
            day_param = (qs.get("date") or [datetime.now().strftime("%Y-%m-%d")])[0]
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", day_param):
                self._send_json({"error": "Invalid date format. Use YYYY-MM-DD."}, status=400)
                return
            self._send_json(get_day_funnel(day_param, platform=platform))
            return

        if path == "/api/jobs/export.csv":
            scope = (qs.get("scope") or [""])[0]
            date = (qs.get("date") or [""])[0] or None
            if scope == "digest":
                filename, csv_text = get_digest_csv(target_date=date, platform=platform)
            else:
                status = (qs.get("status") or ["all"])[0]
                search = (qs.get("search") or [""])[0]
                rows = list_jobs(status=status, search=search, date=date, platform=platform)
                stamp = date or datetime.now().strftime("%Y-%m-%d")
                safe_plat = re.sub(r"[^a-z0-9_-]", "", platform.lower()) or "all"
                safe_status = re.sub(r"[^a-z0-9_-]", "", status.lower()) or "all"
                filename = f"job_tracker_{safe_plat}_{safe_status}_{stamp}.csv"
                csv_text = jobs_to_csv(rows)
            payload = csv_text.encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            return

        if path == "/api/jobs":
            status = (qs.get("status") or ["all"])[0]
            search = (qs.get("search") or [""])[0]
            date = (qs.get("date") or [""])[0] or None
            self._send_json({"jobs": list_jobs(status=status, search=search, date=date, platform=platform)})
            return

        if path == "/api/qa":
            self._send_json({"qa": list_qa_logs()})
            return

        if path == "/api/email/config":
            self._send_json(get_public_email_config())
            return

        if path == "/api/email/logs":
            self._send_json({"logs": list_email_logs()})
            return

        if path == "/api/email/preview":
            date = (qs.get("date") or [""])[0] or None
            cfg = get_public_email_config()
            self._send_json(
                build_digest_content(target_date=date, dashboard_url=cfg["dashboard_url"], platform=platform)
            )
            return

        if path == "/" or path == "/index.html":
            self._send_static("index.html")
            return

        if path.startswith("/static/"):
            self._send_static(path[len("/static/"):])
            return

        self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception:
            self._send_json({"error": "Invalid JSON body"}, status=400)
            return

        if path == "/api/jobs":
            title = (body.get("title") or "").strip()
            company = (body.get("company") or "").strip()
            status = (body.get("status") or "external_portal").strip()
            platform = (body.get("platform") or "naukri").strip().lower()
            if not title or not company:
                self._send_json({"error": "Both 'title' and 'company' are required."}, status=400)
                return
            if status not in VALID_STATUSES:
                self._send_json({"error": f"Invalid status: {status}"}, status=400)
                return
            job = upsert_job(
                job={
                    "platform": platform,
                    "title": title,
                    "company": company,
                    "url": body.get("url", ""),
                    "external_url": body.get("external_url", ""),
                    "recruiter_name": body.get("recruiter_name", ""),
                    "recruiter_role": body.get("recruiter_role", ""),
                    "recruiter_linkedin": body.get("recruiter_linkedin", ""),
                    "job_description": body.get("job_description", ""),
                    "location": body.get("location", ""),
                    "experience": body.get("experience", ""),
                    "skills": body.get("skills", ""),
                    "match_score": body.get("match_score", ""),
                },
                status=status,
                reason=body.get("reason", ""),
                source="manual",
                external_url=body.get("external_url", ""),
                notes=body.get("notes", ""),
                platform=platform,
            )
            self._send_json({"job": job}, status=201)
            return

        if path == "/api/reports/import":
            count = import_legacy_reports()
            self._send_json({"ok": True, "imported_records": count, "stats": get_stats()})
            return

        if path == "/api/email/send":
            target_date = body.get("date") or None
            to_override = body.get("to") or None
            dry_run = bool(body.get("dry_run", False))
            include_csv = bool(body.get("include_csv", True))
            platform = body.get("platform") or "all"
            result = send_daily_digest(
                target_date=target_date,
                recipient_override=to_override,
                dry_run=dry_run,
                include_csv=include_csv,
                platform=platform,
            )
            status_code = 200 if result.get("ok") else 400
            self._send_json(result, status=status_code)
            return

        self._send_json({"error": "Not found"}, status=404)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        match = re.match(r"^/api/jobs/(\d+)$", parsed.path)
        if not match:
            self._send_json({"error": "Not found"}, status=404)
            return

        job_id = int(match.group(1))
        try:
            body = self._read_json_body()
        except Exception:
            self._send_json({"error": "Invalid JSON body"}, status=400)
            return

        try:
            updated = update_job(
                job_id=job_id,
                status=body.get("status"),
                notes=body.get("notes"),
                external_url=body.get("external_url"),
                recruiter_name=body.get("recruiter_name"),
                recruiter_role=body.get("recruiter_role"),
                recruiter_linkedin=body.get("recruiter_linkedin"),
                job_description=body.get("job_description"),
                location=body.get("location"),
                experience=body.get("experience"),
                skills=body.get("skills"),
                match_score=body.get("match_score"),
                platform=body.get("platform"),
            )
        except ValueError as e:
            self._send_json({"error": str(e)}, status=400)
            return

        if not updated:
            self._send_json({"error": "Job not found"}, status=404)
            return
        self._send_json({"job": updated})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        match = re.match(r"^/api/jobs/(\d+)$", parsed.path)
        if not match:
            self._send_json({"error": "Not found"}, status=404)
            return
        job_id = int(match.group(1))
        deleted = delete_job(job_id)
        if not deleted:
            self._send_json({"error": "Job not found"}, status=404)
            return
        self._send_json({"ok": True})


def run_server(host: str = "127.0.0.1", port: int = 8787) -> None:
    init_db()
    import_legacy_reports()
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"🚀 AutoAI Job Tracker Dashboard running at http://{host}:{port}")
    print("   Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Dashboard stopped.")
    finally:
        server.server_close()
