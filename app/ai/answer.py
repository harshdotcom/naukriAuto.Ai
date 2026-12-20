"""Generate a questionnaire answer from the resume using the configured prompts."""

from typing import Any

from langchain_core.prompts import ChatPromptTemplate


async def generate_answer(
    llm: Any,
    system_prompt: str,
    human_prompt: str,
    resume: str,
    question: str,
    options: list[str] | None,
) -> str:
    template = ChatPromptTemplate.from_messages([("system", system_prompt), ("human", human_prompt)])
    messages = template.format_messages(resume=resume, options=options or [], question=question)
    response = await llm.ainvoke(messages)
    return str(response.content).strip().replace("**", "")
