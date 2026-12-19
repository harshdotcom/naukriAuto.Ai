"""LinkedIn bot configuration, read from the shared settings store."""

from app.core import settings
from app.core.paths import LINKEDIN_SESSION_DIR

SESSION_DIR = str(LINKEDIN_SESSION_DIR)


def get_linkedin_config() -> dict:
    settings.reload()
    cfg = {
        "email": settings.get_str("LINKEDIN_EMAIL"),
        "password": settings.get_str("LINKEDIN_PASSWORD"),
        "job_link": settings.get_str("LINKEDIN_JOB_LINK"),
        "phone_number": settings.get_str("PHONE_NUMBER"),
        "default_location": settings.get_str("LINKEDIN_DEFAULT_LOCATION"),
        "max_apps": settings.get_int("LINKEDIN_MAX_APPS"),
        "daily_easy_limit": settings.get_int("LINKEDIN_DAILY_EASY_LIMIT"),
        "auto_connect": settings.get_bool("AUTO_CONNECT_HIRING_TEAM"),
        "connection_note_template": settings.get_str("CONNECTION_NOTE_TEMPLATE"),
    }
    cfg["configured"] = bool(cfg["email"] and cfg["password"] and cfg["job_link"])
    return cfg


def is_linkedin_configured() -> bool:
    return get_linkedin_config()["configured"]
