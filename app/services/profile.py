"""Candidate profile documents: resume and the two LLM prompt templates."""

from pathlib import Path

from app.core.paths import HUMAN_PROMPT_PATH, RESUME_PATH, SYSTEM_PROMPT_PATH

DEFAULT_SYSTEM_PROMPT = "You are an AI assistant filling job applications on behalf of the candidate."
DEFAULT_HUMAN_PROMPT = 'Resume:\n"""\n{resume}\n"""\n\nOptions:\n{options}\n\nQuestion:\n{question}'
REQUIRED_HUMAN_PLACEHOLDERS = ("{resume}", "{options}", "{question}")

DOCUMENTS: dict[str, tuple[Path, str]] = {
    "resume": (RESUME_PATH, ""),
    "system_prompt": (SYSTEM_PROMPT_PATH, DEFAULT_SYSTEM_PROMPT),
    "human_prompt": (HUMAN_PROMPT_PATH, DEFAULT_HUMAN_PROMPT),
}


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default


def get_resume() -> str:
    return _read(RESUME_PATH)


def get_system_prompt() -> str:
    return _read(SYSTEM_PROMPT_PATH, DEFAULT_SYSTEM_PROMPT)


def get_human_prompt() -> str:
    return _read(HUMAN_PROMPT_PATH, DEFAULT_HUMAN_PROMPT)


def get_documents() -> dict[str, str]:
    return {name: _read(path, default) for name, (path, default) in DOCUMENTS.items()}


def save_document(name: str, content: str) -> None:
    if name not in DOCUMENTS:
        raise ValueError(f"Unknown document: {name}")
    if name == "human_prompt":
        missing = [p for p in REQUIRED_HUMAN_PLACEHOLDERS if p not in content]
        if missing:
            raise ValueError(f"Human prompt must contain {', '.join(missing)}.")
    path, _ = DOCUMENTS[name]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.replace("\r\n", "\n"), encoding="utf-8")
