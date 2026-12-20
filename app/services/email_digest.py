import html
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from app.core import settings
from app.database.applications_db import get_daily_digest_data, get_digest_csv, log_email


def get_email_config() -> dict[str, Any]:
    settings.reload()
    user = settings.get_str("SMTP_USER")
    password = settings.get_str("SMTP_PASSWORD")
    cfg = {
        "host": settings.get_str("SMTP_HOST"),
        "port": settings.get_int("SMTP_PORT"),
        "user": user,
        "password_set": bool(password),
        "to_email": settings.get_str("DIGEST_TO_EMAIL") or user,
        "use_tls": settings.get_bool("SMTP_USE_TLS"),
        "send_auto": settings.get_bool("SEND_DAILY_EMAIL"),
        "dashboard_url": settings.get_str("DASHBOARD_URL"),
        "_password": password,
    }
    cfg["configured"] = bool(cfg["host"] and cfg["port"] and user and password and cfg["to_email"])
    return cfg


def get_public_email_config() -> dict[str, Any]:
    cfg = get_email_config()
    cfg.pop("_password", None)
    return cfg


def build_digest_content(
    target_date: str | None = None,
    dashboard_url: str = "http://127.0.0.1:8787",
    platform: str | None = None,
) -> dict[str, Any]:
    data = get_daily_digest_data(target_date, platform=platform)
    day = data["date"]
    plat = data.get("platform", "all")
    plat_label = {"naukri": "Naukri", "instahyre": "Instahyre", "linkedin": "LinkedIn", "yc": "YC Work at a Startup"}.get(
        plat, "Naukri + Instahyre + LinkedIn + YC")
    applied = data["applied_today"]
    pending = data["pending_external"]
    failed = data["failed_today"]

    subject = f"AutoAI Job Digest ({plat_label} · {day}) — {len(applied)} Applied, {len(pending)} Portal Action(s)"

    # Plain-text version
    text_lines = [
        f"AutoAI Job Tracker — Daily Digest ({plat_label} · {day})",
        "=" * 58,
        f"Applied Today: {len(applied)}",
        f"Pending External Portal / Walk-in: {len(pending)}",
        f"Failed Today: {len(failed)}",
        f"Dashboard: {dashboard_url}",
        "",
    ]

    text_lines.append("PENDING EXTERNAL PORTAL / WALK-IN (Apply Directly)")
    text_lines.append("-" * 58)
    if pending:
        for i, job in enumerate(pending, start=1):
            p_tag = (job.get("platform") or "naukri").upper()
            link = job.get("external_url") or job.get("url") or "No URL"
            text_lines.append(f"{i}. [{p_tag}] {job['title']} @ {job['company']}")
            text_lines.append(f"   Direct Link: {link}")
            if job.get("external_url") and job.get("url"):
                text_lines.append(f"   Listing Link: {job['url']}")
            if job.get("recruiter_name"):
                rec = job["recruiter_name"]
                if job.get("recruiter_role"):
                    rec += f" ({job['recruiter_role']})"
                text_lines.append(f"   Recruiter: {rec}")
                if job.get("recruiter_linkedin"):
                    text_lines.append(f"   LinkedIn: {job['recruiter_linkedin']}")
            if job.get("reason"):
                text_lines.append(f"   Note: {job['reason']}")
    else:
        text_lines.append("None pending.")
    text_lines.append("")

    text_lines.append(f"APPLIED TODAY ({day})")
    text_lines.append("-" * 58)
    if applied:
        for i, job in enumerate(applied, start=1):
            p_tag = (job.get("platform") or "naukri").upper()
            text_lines.append(f"{i}. [{p_tag}] {job['title']} @ {job['company']}")
            if job.get("recruiter_name"):
                rec_line = f"   Recruiter: {job['recruiter_name']}"
                if job.get("recruiter_linkedin"):
                    rec_line += f" | {job['recruiter_linkedin']}"
                text_lines.append(rec_line)
            if job.get("url"):
                text_lines.append(f"   Link: {job['url']}")
    else:
        text_lines.append("No applications recorded for this date.")

    if failed:
        text_lines.append("")
        text_lines.append(f"FAILED ATTEMPTS ({day})")
        text_lines.append("-" * 58)
        for i, job in enumerate(failed, start=1):
            p_tag = (job.get("platform") or "naukri").upper()
            text_lines.append(f"{i}. [{p_tag}] {job['title']} @ {job['company']} — {job.get('reason', '')}")
            if job.get("url"):
                text_lines.append(f"   Link: {job['url']}")

    plain_text = "\n".join(text_lines)

    # HTML version
    def render_job_rows(items: list[dict[str, Any]], include_reason: bool = False) -> str:
        if not items:
            return '<tr><td colspan="3" style="padding:14px;color:#64748b;font-size:13px;">No entries.</td></tr>'
        rows = []
        for job in items:
            p_key = (job.get("platform") or "naukri").lower()
            p_bg, p_fg = {"instahyre": ("#ccfbf1", "#0f766e"), "linkedin": ("#e0f2fe", "#0369a1"),
                          "yc": ("#ffedd5", "#c2410c")}.get(p_key, ("#dbeafe", "#1d4ed8"))
            p_text = {"instahyre": "Instahyre", "linkedin": "LinkedIn", "yc": "YC", "manual": "Manual"}.get(p_key, "Naukri")
            plat_badge = f'<span style="display:inline-block;padding:2px 6px;border-radius:4px;font-size:10px;font-weight:700;background:{p_bg};color:{p_fg};margin-right:6px;">{p_text}</span>'

            title = html.escape(job.get("title") or "Unknown")
            company = html.escape(job.get("company") or "Unknown")
            job_url = html.escape(job.get("url") or "")
            ext_url = html.escape(job.get("external_url") or "")
            reason = html.escape(job.get("reason") or "")
            rec_name = html.escape(job.get("recruiter_name") or "")
            rec_role = html.escape(job.get("recruiter_role") or "")
            rec_li = html.escape(job.get("recruiter_linkedin") or "")

            rec_html = ""
            team_raw = job.get("hiring_team") or ""
            team_items = []
            if isinstance(team_raw, str) and team_raw.strip().startswith("["):
                try:
                    import json as _json
                    team_items = _json.loads(team_raw)
                except Exception:
                    team_items = []
            elif isinstance(team_raw, list):
                team_items = team_raw

            if team_items:
                parts = []
                for m in team_items[:3]:
                    m_name = html.escape(str(m.get("name") or "Contact"))
                    m_url = html.escape(str(m.get("profile_url") or ""))
                    if m_url:
                        parts.append(f'<a href="{m_url}" style="color:#0284c7;text-decoration:none;font-weight:600;">{m_name} ↗</a>')
                    else:
                        parts.append(f"<strong>{m_name}</strong>")
                extra_cnt = f" (+{len(team_items) - 3} more)" if len(team_items) > 3 else ""
                rec_html = f'<div style="color:#475569;font-size:11px;margin-top:3px;">Referral / Team: {", ".join(parts)}{extra_cnt}</div>'
            elif rec_name:
                li_part = f' · <a href="{rec_li}" style="color:#0284c7;text-decoration:none;font-weight:600;">LinkedIn ↗</a>' if rec_li else ""
                role_part = f" ({rec_role})" if rec_role else ""
                rec_html = f'<div style="color:#475569;font-size:11px;margin-top:3px;">Recruiter: <strong>{rec_name}</strong>{role_part}{li_part}</div>'

            links_html = []
            if ext_url:
                links_html.append(
                    f'<a href="{ext_url}" style="display:inline-block;padding:5px 10px;background:#2563eb;color:#ffffff;text-decoration:none;border-radius:6px;font-size:12px;font-weight:600;margin-right:6px;">Open Portal</a>'
                )
            if job_url:
                bg = "#eef2ff" if ext_url else "#2563eb"
                fg = "#3730a3" if ext_url else "#ffffff"
                label = "Listing" if ext_url else "Open Job"
                links_html.append(
                    f'<a href="{job_url}" style="display:inline-block;padding:5px 10px;background:{bg};color:{fg};text-decoration:none;border-radius:6px;font-size:12px;font-weight:600;">{label}</a>'
                )
            link_cell = "".join(links_html) or '<span style="color:#94a3b8;font-size:12px;">No link</span>'
            extra = f'<div style="color:#64748b;font-size:11px;margin-top:3px;">{reason}</div>' if include_reason and reason else ""
            rows.append(
                f"""
                <tr style="border-top:1px solid #e2e8f0;">
                  <td style="padding:12px 14px;font-size:13px;color:#0f172a;font-weight:600;">{plat_badge}{title}{rec_html}{extra}</td>
                  <td style="padding:12px 14px;font-size:13px;color:#334155;">{company}</td>
                  <td style="padding:12px 14px;white-space:nowrap;">{link_cell}</td>
                </tr>
                """
            )
        return "".join(rows)

    safe_dash = html.escape(dashboard_url)
    html_body = f"""<!doctype html>
<html>
<body style="margin:0;padding:24px;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
  <div style="max-width:740px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;">
    <div style="padding:20px 24px;background:#0f172a;color:#ffffff;">
      <h1 style="margin:0;font-size:18px;font-weight:700;">AutoAI Job Tracker — Daily Digest</h1>
      <p style="margin:4px 0 0;font-size:13px;color:#cbd5e1;">{html.escape(plat_label)} · {html.escape(day)}</p>
    </div>

    <div style="padding:20px 24px;">
      <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom:20px;">
        <tr>
          <td width="33%" style="padding:12px;background:#ecfdf5;border-radius:8px;text-align:center;">
            <div style="font-size:22px;font-weight:700;color:#047857;">{len(applied)}</div>
            <div style="font-size:12px;color:#065f46;margin-top:2px;">Applied Today</div>
          </td>
          <td width="2%"></td>
          <td width="31%" style="padding:12px;background:#fffbeb;border-radius:8px;text-align:center;">
            <div style="font-size:22px;font-weight:700;color:#b45309;">{len(pending)}</div>
            <div style="font-size:12px;color:#92400e;margin-top:2px;">Apply on Portal</div>
          </td>
          <td width="2%"></td>
          <td width="32%" style="padding:12px;background:#fef2f2;border-radius:8px;text-align:center;">
            <div style="font-size:22px;font-weight:700;color:#b91c1c;">{len(failed)}</div>
            <div style="font-size:12px;color:#991b1b;margin-top:2px;">Failed Today</div>
          </td>
        </tr>
      </table>

      <h2 style="margin:0 0 10px;font-size:14px;color:#0f172a;text-transform:uppercase;letter-spacing:.04em;">Needs Manual Apply (Company Portal / Walk-in)</h2>
      <table width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:collapse;margin-bottom:22px;">
        <tr style="background:#f8fafc;text-align:left;">
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Role</th>
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Company</th>
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Link</th>
        </tr>
        {render_job_rows(pending, include_reason=True)}
      </table>

      <h2 style="margin:0 0 10px;font-size:14px;color:#0f172a;text-transform:uppercase;letter-spacing:.04em;">Applied Today ({html.escape(day)})</h2>
      <table width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #e2e8f0;border-radius:8px;border-collapse:collapse;margin-bottom:22px;">
        <tr style="background:#f8fafc;text-align:left;">
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Role</th>
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Company</th>
          <th style="padding:10px 14px;font-size:11px;color:#64748b;text-transform:uppercase;">Link</th>
        </tr>
        {render_job_rows(applied)}
      </table>

      <p style="margin:0;font-size:12px;color:#64748b;text-align:center;">
        Manage all Naukri, Instahyre, LinkedIn &amp; YC applications at <a href="{safe_dash}" style="color:#2563eb;text-decoration:none;font-weight:600;">{safe_dash}</a>
      </p>
    </div>
  </div>
</body>
</html>"""

    return {
        "date": day,
        "platform": plat,
        "subject": subject,
        "plain_text": plain_text,
        "html": html_body,
        "applied_count": len(applied),
        "external_count": len(pending),
        "failed_count": len(failed),
    }


def send_daily_digest(
    target_date: str | None = None,
    recipient_override: str | None = None,
    dry_run: bool = False,
    include_csv: bool = True,
    platform: str | None = None,
) -> dict[str, Any]:
    cfg = get_email_config()
    recipient = (recipient_override or "").strip() or cfg["to_email"]
    digest = build_digest_content(target_date=target_date, dashboard_url=cfg["dashboard_url"], platform=platform)
    csv_filename, csv_content = get_digest_csv(target_date=target_date, platform=platform) if include_csv else ("", "")

    if dry_run:
        log = log_email(
            recipient=recipient or "(not configured)",
            subject=digest["subject"],
            applied_count=digest["applied_count"],
            external_count=digest["external_count"],
            status="dry_run",
        )
        return {
            "ok": True,
            "dry_run": True,
            "csv_attached": include_csv,
            "csv_filename": csv_filename,
            "digest": digest,
            "log": log,
        }

    if not cfg["host"] or not cfg["user"] or not cfg["_password"] or not recipient:
        error = "Missing SMTP settings in .env (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, DIGEST_TO_EMAIL)."
        log_email(
            recipient=recipient or "(missing)",
            subject=digest["subject"],
            applied_count=digest["applied_count"],
            external_count=digest["external_count"],
            status="failed",
            error=error,
        )
        return {"ok": False, "error": error}

    msg = EmailMessage()
    msg["Subject"] = digest["subject"]
    msg["From"] = cfg["user"]
    msg["To"] = recipient
    msg.set_content(digest["plain_text"])
    msg.add_alternative(digest["html"], subtype="html")
    if include_csv and csv_content:
        msg.add_attachment(
            csv_content.encode("utf-8-sig"),
            maintype="text",
            subtype="csv",
            filename=csv_filename,
        )

    try:
        if cfg["port"] == 465:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(cfg["host"], cfg["port"], context=context, timeout=20) as server:
                server.login(cfg["user"], cfg["_password"])
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as server:
                if cfg["use_tls"]:
                    server.starttls(context=ssl.create_default_context())
                server.login(cfg["user"], cfg["_password"])
                server.send_message(msg)

        log = log_email(
            recipient=recipient,
            subject=digest["subject"],
            applied_count=digest["applied_count"],
            external_count=digest["external_count"],
            status="sent",
        )
        return {
            "ok": True,
            "dry_run": False,
            "recipient": recipient,
            "subject": digest["subject"],
            "csv_attached": include_csv,
            "csv_filename": csv_filename,
            "log": log,
        }
    except Exception as e:
        error = str(e)
        log = log_email(
            recipient=recipient,
            subject=digest["subject"],
            applied_count=digest["applied_count"],
            external_count=digest["external_count"],
            status="failed",
            error=error,
        )
        return {"ok": False, "error": error, "log": log}


def send_auto_digest_if_enabled(source: str = "AutoAI") -> None:
    """Called at the end of a live bot run; emails today's digest when SEND_DAILY_EMAIL is on."""
    try:
        if not get_email_config().get("send_auto"):
            return
        result = send_daily_digest()
        if result.get("ok"):
            print(f"📧 {source}: Daily digest sent to {result.get('recipient')}.")
        else:
            print(f"⚠️ {source}: Daily digest email failed: {result.get('error')}")
    except Exception as e:
        print(f"⚠️ {source}: Could not send daily digest: {e}")
