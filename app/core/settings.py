"""Typed, UI-editable application settings backed by the project's ``.env`` file.

Every tunable value lives in ``SETTINGS`` below. Bots, the dashboard and the MCP
server read values through ``get_str`` / ``get_int`` / ``get_bool``; the
dashboard's Settings screen edits them through ``public_settings`` and
``update_settings``. Secrets are never returned to the browser — only whether
they are set.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import re

from dotenv import load_dotenv

from app.core.paths import ENV_PATH

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_TRUE = {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    section: str
    kind: str = "text"  # text | secret | email | url | number | bool | textarea | select
    default: str = ""
    help: str = ""
    minimum: int | None = None
    maximum: int | None = None
    choices: tuple[tuple[str, str], ...] = ()  # (value, label) pairs for kind="select"


SECTIONS: dict[str, str] = {
    "browser": "Browser",
    "ai": "AI engine",
    "naukri": "Naukri",
    "instahyre": "Instahyre",
    "linkedin": "LinkedIn",
    "yc": "YC Work at a Startup",
    "outreach": "LinkedIn hiring posts",
    "email": "Email digest",
    "server": "Dashboard & MCP",
}

_YC_COMPANIES = (
    "https://www.workatastartup.com/companies?demographic=any&hasEquity=any&hasSalary=any&industry=any"
    "&interviewProcess=any&layout=list-compact&remote={remote}&sortBy=created_desc&tab=any&usVisaNotRequired=any"
)
# Remote-friendly companies first, then all newest companies (for Bengaluru / Gurugram on-site roles).
YC_DEFAULT_COMPANIES_URLS = "\n".join(_YC_COMPANIES.format(remote=r) for r in ("only", "any"))

YC_DEFAULT_NOTE = (
    "Hi {founders},\n\nI'm excited about the {job_title} role at {company}. My background matches what you're "
    "building, and I'd love to help. My profile has the details, and I'm happy to share more or jump on a quick call.\n\nThanks!"
)

DEFAULT_CONNECTION_NOTE = (
    "Hi {name}, I applied for the {job_title} role at {company}. "
    "I would be glad to connect and follow updates from your hiring team."
)

DEFAULT_POST_KEYWORDS = "\n".join((
    "hiring software engineer",
    "hiring backend developer",
    "looking for python developer",
))

SETTINGS: tuple[Setting, ...] = (
    # Browser
    Setting("BROWSER", "Browser the bots use", "browser", "select", "chrome",
            help="Choose Bundled Chromium if Google Chrome isn't installed.",
            choices=(
                ("chrome", "Google Chrome — separate AutoAI profile"),
                ("extension", "My Chrome (AutoAI Bridge extension)"),
                ("chromium", "Bundled Chromium (Playwright)"),
            )),
    # AI
    Setting("GROQ_API_KEY", "Groq API key", "ai", "secret", help="Used to answer recruiter questionnaires."),
    Setting("GROQ_MODEL", "Model", "ai", default="openai/gpt-oss-120b", help="Any chat model id available on Groq."),
    # Naukri
    Setting("NAUKRI_EMAIL", "Email / username", "naukri", "email"),
    Setting("NAUKRI_PASSWORD", "Password", "naukri", "secret"),
    Setting("NAUKRI_MAX_APPS", "Max applications per run", "naukri", "number", "100", minimum=1, maximum=500),
    Setting("NAUKRI_MAX_EXPERIENCE_YEARS", "Max experience required (years)", "naukri", "number", "3",
            help="Skip jobs whose minimum experience is above this.", minimum=0, maximum=40),
    # Instahyre
    Setting("INSTAHYRE_EMAIL", "Email", "instahyre", "email", help="Leave blank to sign in manually in the browser."),
    Setting("INSTAHYRE_PASSWORD", "Password", "instahyre", "secret"),
    Setting("INSTAHYRE_MAX_APPS", "Max applications per run", "instahyre", "number", "50", minimum=1, maximum=200),
    # LinkedIn
    Setting("LINKEDIN_EMAIL", "Email", "linkedin", "email"),
    Setting("LINKEDIN_PASSWORD", "Password", "linkedin", "secret"),
    Setting("LINKEDIN_JOB_LINK", "Job search URL", "linkedin", "url",
            "https://www.linkedin.com/jobs/search/?keywords=software%20engineer&f_TPR=r86400&f_AL=true&sortBy=DD",
            help="Paste a LinkedIn jobs search URL with your filters applied."),
    Setting("PHONE_NUMBER", "Phone number", "linkedin", help="Filled into Easy Apply forms."),
    Setting("LINKEDIN_DEFAULT_LOCATION", "Default location", "linkedin"),
    Setting("LINKEDIN_MAX_APPS", "Max jobs per run", "linkedin", "number", "50", minimum=1, maximum=200),
    Setting("LINKEDIN_DAILY_EASY_LIMIT", "Daily Easy Apply limit", "linkedin", "number", "20", minimum=1, maximum=100),
    Setting("AUTO_CONNECT_HIRING_TEAM", "Send connection requests to hiring team", "linkedin", "bool", "false"),
    Setting("CONNECTION_NOTE_TEMPLATE", "Connection note", "linkedin", "textarea", DEFAULT_CONNECTION_NOTE,
            help="Placeholders: {name}, {job_title}, {company}."),
    # YC Work at a Startup
    Setting("YC_EMAIL", "Email / username", "yc", "email", help="Optional — leave blank to sign in manually in the browser. Also reads YCOMBIUSERNAME."),
    Setting("YC_PASSWORD", "Password", "yc", "secret", help="Optional — also reads YCOMBIPASSWORD."),
    Setting("YC_COMPANIES_URLS", "Companies search URLs", "yc", "textarea", YC_DEFAULT_COMPANIES_URLS,
            help="One per line. Set filters on workatastartup.com/companies while signed in and paste the URL. "
                 "Companies from every URL are scanned in turn; the location filter below decides which jobs are kept."),
    Setting("YC_LOCATIONS", "Locations to keep", "yc", default="Bengaluru, Gurugram, Remote",
            help="Comma-separated. Bangalore/Gurgaon spellings match too. Remote counts only when open to India "
                 "(plain Remote, or Remote listing India/worldwide); 'Remote (US)' is skipped."),
    Setting("YC_TITLE_KEYWORDS", "Job title keywords", "yc",
            default="engineer, developer, software, sde, backend, frontend, full stack, fullstack",
            help="Keep jobs whose title has any of these words. Leave blank for every role."),
    Setting("YC_MAX_EXPERIENCE_YEARS", "Max experience required (years)", "yc", "number", "3",
            help="Skip jobs whose minimum experience is above this.", minimum=0, maximum=40),
    Setting("YC_MAX_APPS", "Max applications per run", "yc", "number", "20", minimum=1, maximum=100),
    Setting("YC_MAX_COMPANIES", "Companies to scan per run", "yc", "number", "150", minimum=10, maximum=1000,
            help="Across all URLs above."),
    Setting("YC_NOTE_TEMPLATE", "Note to founders (fallback)", "yc", "textarea", YC_DEFAULT_NOTE,
            help="Each application includes a short note. With a Groq key the AI writes it from your resume and the job; "
                 "otherwise this template is used. Placeholders: {founders}, {company}, {job_title}."),
    # LinkedIn hiring posts → email drafts
    Setting("LINKEDIN_POSTS_KEYWORDS", "Post searches", "outreach", "textarea", DEFAULT_POST_KEYWORDS,
            help="One LinkedIn post search per line, e.g. \"hiring react developer\". Each line is searched in turn."),
    Setting("LINKEDIN_POSTS_DATE", "Posted within", "outreach", "select", "past-week",
            choices=(("past-24h", "Past 24 hours"), ("past-week", "Past week"), ("past-month", "Past month"))),
    Setting("LINKEDIN_POSTS_MAX", "Max posts to draft per run", "outreach", "number", "25", minimum=1, maximum=200,
            help="New posts sent to the AI per run. Posts already drafted are never redrafted."),
    Setting("LINKEDIN_POSTS_MIN_MATCH", "Minimum resume match (0-100)", "outreach", "number", "50", minimum=0, maximum=100,
            help="Posts scoring below this get no email draft; they're listed under \"Low match\" with the reason."),
    Setting("LINKEDIN_POSTS_REQUIRE_EMAIL", "Only posts that include an email address", "outreach", "bool", "true",
            help="Turn off to also draft emails for posts without one (you fill in the recipient)."),
    Setting("OUTREACH_SIGNATURE", "Email signature", "outreach", "textarea", "",
            help="Added to the end of every draft, e.g. \"Best regards,\" then your name, phone and LinkedIn. "
                 "Leave blank and the AI signs with the name on your resume."),
    Setting("GMAIL_ACCOUNT", "Gmail account to send from", "outreach", "email",
            help="Optional. If you're signed in to several Google accounts, Gmail opens this one."),
    # Email
    Setting("SMTP_HOST", "SMTP host", "email", default="smtp.gmail.com"),
    Setting("SMTP_PORT", "SMTP port", "email", "number", "587", minimum=1, maximum=65535),
    Setting("SMTP_USER", "SMTP user", "email", "email"),
    Setting("SMTP_PASSWORD", "SMTP password / app password", "email", "secret"),
    Setting("DIGEST_TO_EMAIL", "Send digest to", "email", "email", help="Defaults to the SMTP user."),
    Setting("SMTP_USE_TLS", "Use STARTTLS", "email", "bool", "true"),
    Setting("SEND_DAILY_EMAIL", "Email a digest after every live run", "email", "bool", "false"),
    # Server
    Setting("DASHBOARD_URL", "Dashboard URL (linked in emails)", "server", "url", "http://127.0.0.1:8787"),
    Setting("MCP_AUTH_TOKEN", "MCP bearer token", "server", "secret",
            help="Required when exposing the MCP HTTP endpoint through a tunnel."),
)

_BY_KEY: dict[str, Setting] = {s.key: s for s in SETTINGS}


def reload() -> None:
    """Re-read ``.env`` so edits made from the UI apply without a restart."""
    load_dotenv(ENV_PATH, override=True, interpolate=False)


reload()


def get_str(key: str) -> str:
    setting = _BY_KEY.get(key)
    default = setting.default if setting else ""
    value = (os.getenv(key) or "").strip()
    return value or default


def get_int(key: str) -> int:
    setting = _BY_KEY.get(key)
    raw = get_str(key)
    try:
        value = int(raw)
    except ValueError:
        value = int(setting.default) if setting and setting.default else 0
    if setting and setting.minimum is not None:
        value = max(setting.minimum, value)
    if setting and setting.maximum is not None:
        value = min(setting.maximum, value)
    return value


def get_lines(key: str) -> list[str]:
    """Non-empty, stripped lines of a textarea setting."""
    return [line.strip() for line in get_str(key).splitlines() if line.strip()]


def get_bool(key: str) -> bool:
    return get_str(key).lower() in _TRUE


def is_set(*keys: str) -> bool:
    return all(bool((os.getenv(k) or "").strip()) for k in keys)


def public_settings() -> dict[str, Any]:
    """Settings grouped by section for the UI. Secret values are never included."""
    reload()
    sections = []
    for section_key, title in SECTIONS.items():
        fields = []
        for s in SETTINGS:
            if s.section != section_key:
                continue
            raw = (os.getenv(s.key) or "").strip()
            fields.append({
                "key": s.key,
                "label": s.label,
                "kind": s.kind,
                "help": s.help,
                "default": "" if s.kind == "secret" else s.default,
                "value": "" if s.kind == "secret" else (raw or s.default),
                "is_set": bool(raw),
                "min": s.minimum,
                "max": s.maximum,
                "choices": [{"value": v, "label": label} for v, label in s.choices],
            })
        sections.append({"key": section_key, "title": title, "fields": fields})
    return {"sections": sections, "env_path": str(ENV_PATH)}


def _coerce(setting: Setting, value: Any) -> str:
    if setting.kind == "bool":
        return "true" if (value is True or str(value).strip().lower() in _TRUE) else "false"
    text = "" if value is None else str(value).strip()
    if setting.kind == "select" and text not in {v for v, _ in setting.choices}:
        raise ValueError(f"{setting.label} must be one of: {', '.join(v for v, _ in setting.choices)}.")
    if setting.kind == "number" and text:
        try:
            number = int(text)
        except ValueError as exc:
            raise ValueError(f"{setting.label} must be a whole number.") from exc
        if setting.minimum is not None and number < setting.minimum:
            raise ValueError(f"{setting.label} must be at least {setting.minimum}.")
        if setting.maximum is not None and number > setting.maximum:
            raise ValueError(f"{setting.label} must be at most {setting.maximum}.")
        text = str(number)
    if setting.kind == "url" and text and not text.startswith(("http://", "https://")):
        raise ValueError(f"{setting.label} must start with http:// or https://.")
    if setting.kind == "textarea":
        return text.replace("\r\n", "\n")
    return " ".join(text.split())


def _encode(value: str) -> str:
    """Double-quoted .env value; python-dotenv decodes these escapes on load."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _write_env(updates: dict[str, str]) -> None:
    """Update or append keys in .env, preserving comments and ordering."""
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    remaining = dict(updates)
    for i, line in enumerate(lines):
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match and match.group(1) in remaining:
            key = match.group(1)
            lines[i] = f"{key}={_encode(remaining.pop(key))}"
    lines += [f"{key}={_encode(value)}" for key, value in remaining.items()]
    tmp = ENV_PATH.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, ENV_PATH)


def update_settings(values: dict[str, Any], clear: list[str] | None = None) -> list[str]:
    """Validate and persist settings to ``.env``. Blank secrets keep their stored value.

    Returns the list of keys that changed. Raises ``ValueError`` on invalid input.
    """
    pending: dict[str, str] = {}
    for key, value in (values or {}).items():
        setting = _BY_KEY.get(key)
        if setting is None:
            raise ValueError(f"Unknown setting: {key}")
        if setting.kind == "secret" and not str(value or "").strip():
            continue
        pending[key] = _coerce(setting, value)
    for key in clear or []:
        if key not in _BY_KEY:
            raise ValueError(f"Unknown setting: {key}")
        pending[key] = ""

    changed = {k: v for k, v in pending.items() if (os.getenv(k) or "") != v}
    if changed:
        _write_env(changed)
        for key, value in changed.items():
            os.environ[key] = value
        reload()
    return list(changed)
