"""Pre-flight checks: what each bot needs before it can run.

Used by the dashboard (setup checklist, start buttons) and the MCP server.
Never exposes secret values — only whether they are set.
"""

from typing import Any

from app.core import settings
from app.core.browser import CHROME, EXTENSION, browser_mode, chrome_executable
from app.core.extension_relay import read_state as relay_state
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


def _browser_check() -> dict[str, Any]:
    if browser_mode() == EXTENSION:
        state = relay_state()
        return _check("AutoAI Bridge extension connected", bool(state and state.get("extension_connected")),
                      hint="Install it: chrome://extensions → Developer mode → Load unpacked → extension/ · or Settings → Browser")
    if browser_mode() == CHROME:
        return _check("Google Chrome installed", chrome_executable() is not None,
                      hint="Install from google.com/chrome, or Settings → Browser")
    return _check("Bundled Chromium selected", True, hint="Settings → Browser")


def get_readiness() -> dict[str, Any]:
    settings.reload()
    browser = _browser_check()
    groq = settings.is_set("GROQ_API_KEY")
    resume = _file_has_content(RESUME_PATH)
    prompts = _file_has_content(SYSTEM_PROMPT_PATH) and _file_has_content(HUMAN_PROMPT_PATH)
    smtp = settings.is_set("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    yc_urls = settings.get_lines("YC_COMPANIES_URLS")

    return {
        "browser": _platform([browser]),
        "naukri": _platform([
            browser,
            _check("Naukri email & password", settings.is_set("NAUKRI_EMAIL", "NAUKRI_PASSWORD"), hint="Settings → Naukri"),
            _check("Groq API key", groq, hint="Settings → AI engine"),
            _check("Resume", resume, hint="Settings → Profile"),
            _check("Prompt templates", prompts, hint="Settings → Profile"),
        ]),
        "instahyre": _platform([
            browser,
            _check("Instahyre email & password", settings.is_set("INSTAHYRE_EMAIL", "INSTAHYRE_PASSWORD"),
                   required=False, hint="Optional — you can sign in manually in the browser"),
        ]),
        "linkedin": _platform([
            browser,
            _check("LinkedIn email & password", settings.is_set("LINKEDIN_EMAIL", "LINKEDIN_PASSWORD"), hint="Settings → LinkedIn"),
            _check("Job search URL", bool(settings.get_str("LINKEDIN_JOB_LINK")), hint="Settings → LinkedIn"),
            _check("Groq API key", groq, required=False, hint="Needed to answer Easy Apply questions (not for dry runs)"),
            _check("Resume", resume, required=False, hint="Improves Easy Apply answers"),
        ]),
        "linkedin_posts": _platform([
            browser,
            _check("Post searches", bool(settings.get_lines("LINKEDIN_POSTS_KEYWORDS")), hint="Settings → LinkedIn hiring posts"),
            _check("Groq API key", groq, hint="Settings → AI engine"),
            _check("Resume", resume, hint="Settings → Profile"),
            _check("LinkedIn email & password", settings.is_set("LINKEDIN_EMAIL", "LINKEDIN_PASSWORD"),
                   required=False, hint="Optional — you can sign in yourself in the bot's window"),
        ]),
        "yc": _platform([
            browser,
            _check("Companies search URLs", bool(yc_urls) and all(u.startswith("https://www.workatastartup.com/companies") for u in yc_urls),
                   hint="Settings → YC Work at a Startup"),
            _check("Groq API key", groq, required=False, hint="Writes a tailored note to founders (otherwise your template is used)"),
            _check("Resume", resume, required=False, hint="Used to write the note to founders"),
        ]),
        "email": _platform([
            _check("SMTP host, user & password", smtp, hint="Settings → Email digest"),
        ]),
    }


def integration_flags() -> dict[str, bool]:
    """Compact booleans for the header status pills: each site's own setup, browser aside."""
    r = get_readiness()
    browser_label = r["browser"]["checks"][0]["label"]

    def site_ready(name: str) -> bool:
        return all(c["ok"] for c in r[name]["checks"] if c["required"] and c["label"] != browser_label)

    return {
        "naukri_configured": site_ready("naukri"),
        "instahyre_configured": next(c["ok"] for c in r["instahyre"]["checks"] if c["label"].startswith("Instahyre")),
        "linkedin_configured": site_ready("linkedin"),
        "yc_configured": site_ready("yc"),
        "email_configured": r["email"]["ready"],
    }
