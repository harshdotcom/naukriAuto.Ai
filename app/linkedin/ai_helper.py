import re
from langchain_core.prompts import ChatPromptTemplate

from app.utils.file_loader import get_resume

_RESUME_KEYWORDS = (
    "skill", "project", "technology", "linkedin", "github",
    "portfolio", "email", "phone", "contact", "experience", "year",
)


def _should_include_resume(question: str) -> bool:
    q = (question or "").lower()
    return any(k in q for k in _RESUME_KEYWORDS)


async def answer_linkedin_question(
    llm,
    available_options: list[str] | None,
    question: str,
    is_numeric: bool = False,
) -> str:
    if not llm:
        return "0" if is_numeric else (available_options[0] if available_options else "Yes")

    resume = get_resume() if _should_include_resume(question) else "N/A"
    system_msg = (
        "You are an accurate job application assistant. Answer concisely with ONLY the value to enter or select. "
        "Do not add explanations, quotes, or markdown."
    )
    if is_numeric:
        system_msg += " The field requires a single integer number only (e.g. 2). Output digits only."
    elif available_options:
        system_msg += " Choose the single best option verbatim from the provided options list."

    human_msg = "Resume:\n{resume}\n\nOptions:\n{options}\n\nQuestion:\n{question}"
    prompt_tpl = ChatPromptTemplate.from_messages([("system", system_msg), ("human", human_msg)])
    messages = prompt_tpl.format_messages(
        resume=resume or "N/A",
        options=available_options or [],
        question=question,
    )
    raw = await llm.ainvoke(messages)
    answer = str(raw.content).strip().replace("**", "")
    if is_numeric:
        m = re.search(r"\d+", answer)
        return m.group(0) if m else "1"
    return answer
