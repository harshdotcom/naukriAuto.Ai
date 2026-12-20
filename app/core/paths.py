"""Single source of truth for every filesystem location the app touches."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"
ENV_EXAMPLE_PATH = BASE_DIR / ".env.example"

DATA_DIR = BASE_DIR / "data"
APPLICATIONS_DB_PATH = DATA_DIR / "applications.db"
ANSWER_CACHE_PATH = DATA_DIR / "db.json"
LLM_CACHE_PATH = BASE_DIR / "naukri_autoai_memory.db"
REPORTS_DIR = DATA_DIR / "reports"
EXPORTS_DIR = DATA_DIR / "exports"
RUNS_DIR = DATA_DIR / "mcp_runs"
LINKEDIN_SESSION_DIR = DATA_DIR / "linkedin_session"  # Chromium-mode LinkedIn profile
BROWSER_PROFILES_DIR = DATA_DIR / "browser_profiles"  # Chrome-mode profiles, one per site

RESUME_PATH = DATA_DIR / "resume.txt"
SYSTEM_PROMPT_PATH = DATA_DIR / "system_prompt.txt"
HUMAN_PROMPT_PATH = DATA_DIR / "human_prompt.txt"

DASHBOARD_STATIC_DIR = BASE_DIR / "app" / "dashboard" / "static"


def ensure_data_dirs() -> None:
    for directory in (DATA_DIR, REPORTS_DIR, EXPORTS_DIR, RUNS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
