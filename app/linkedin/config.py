import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, "data")
SESSION_DIR = os.path.join(DATA_DIR, "linkedin_session")

DEFAULT_NOTE_TEMPLATE = (
    "Hi {name}, I applied for the {job_title} role at {company}. "
    "I would be glad to connect and follow updates from your hiring team."
)


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "y", "on"}


def get_linkedin_config() -> dict:
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    raw_max = os.getenv("LINKEDIN_MAX_APPS", "50").strip()
    try:
        max_apps = int(raw_max) if raw_max else 50
    except ValueError:
        max_apps = 50

    raw_easy_limit = os.getenv("LINKEDIN_DAILY_EASY_LIMIT", "20").strip()
    try:
        daily_easy_limit = int(raw_easy_limit) if raw_easy_limit else 20
    except ValueError:
        daily_easy_limit = 20

    email = os.getenv("LINKEDIN_EMAIL", "").strip()
    password = os.getenv("LINKEDIN_PASSWORD", "").strip()
    job_link = os.getenv("LINKEDIN_JOB_LINK", "").strip()

    return {
        "email": email,
        "password": password,
        "job_link": job_link,
        "phone_number": os.getenv("PHONE_NUMBER", "").strip(),
        "default_location": os.getenv("LINKEDIN_DEFAULT_LOCATION", "").strip(),
        "max_apps": max_apps,
        "daily_easy_limit": daily_easy_limit,
        "auto_connect": _env_bool("AUTO_CONNECT_HIRING_TEAM", "false"),
        "connection_note_template": os.getenv("CONNECTION_NOTE_TEMPLATE", DEFAULT_NOTE_TEMPLATE).strip() or DEFAULT_NOTE_TEMPLATE,
        "configured": bool(email and password and job_link),
    }


def is_linkedin_configured() -> bool:
    return get_linkedin_config()["configured"]
