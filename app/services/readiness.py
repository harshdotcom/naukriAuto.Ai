"""Pre-flight checks: what each bot needs before it can run.

Used by the dashboard (setup checklist, start buttons) and the MCP server.
Never exposes secret values — only whether they are set.
"""

from typing import Any

from app.core import settings
from app.core.paths import HUMAN_PROMPT_PATH, RESUME_PATH, SYSTEM_PROMPT_PATH


def _file_has_content(path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _check(label: str, ok: bool, required: bool = True, hint: str = "") -> dict[str, Any]:
    return {"label": label, "ok": ok, "required": required, "hint": hint}


def _platform(checks: list[dict[str, Any]]) -> dict[str, Any]:
    return {"ready": all(c["ok"] for c in checks if c["required"]), "checks": checks}


def get_readiness() -> dict[str, Any]:
    settings.reload()
    groq = settings.is_set("GROQ_API_KEY")
    resume = _file_has_content(RESUME_PATH)
    prompts = _file_has_content(SYSTEM_PROMPT_PATH) and _file_has_content(HUMAN_PROMPT_PATH)
    smtp = settings.is_set("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")

    return {
        "naukri": _platform([
            _check("Naukri email & password", settings.is_set("NAUKRI_EMAIL", "NAUKRI_PASSWORD"), hint="Settings → Naukri"),
            _check("Groq API key", groq, hint="Settings → AI engine"),
            _check("Resume", resume, hint="Settings → Profile"),
            _check("Prompt templates", prompts, hint="Settings → Profile"),
        ]),
        "instahyre": _platform([
            _check("Instahyre email & password", settings.is_set("INSTAHYRE_EMAIL", "INSTAHYRE_PASSWORD"),
                   required=False, hint="Optional — you can sign in manually in the browser"),
        ]),
        "linkedin": _platform([
            _check("LinkedIn email & password", settings.is_set("LINKEDIN_EMAIL", "LINKEDIN_PASSWORD"), hint="Settings → LinkedIn"),
            _check("Job search URL", bool(settings.get_str("LINKEDIN_JOB_LINK")), hint="Settings → LinkedIn"),
            _check("Groq API key", groq, required=False, hint="Needed to answer Easy Apply questions (not for dry runs)"),
            _check("Resume", resume, required=False, hint="Improves Easy Apply answers"),
        ]),
        "email": _platform([
            _check("SMTP host, user & password", smtp, hint="Settings → Email digest"),
        ]),
    }


def integration_flags() -> dict[str, bool]:
    """Compact booleans for the header status dots."""
    r = get_readiness()
    return {
        "naukri_configured": r["naukri"]["ready"],
        "instahyre_configured": r["instahyre"]["checks"][0]["ok"],
        "linkedin_configured": r["linkedin"]["ready"],
        "email_configured": r["email"]["ready"],
    }
