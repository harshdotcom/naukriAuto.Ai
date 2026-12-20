"""The short note to founders that goes with a Work at a Startup application."""

from __future__ import annotations

import re
from typing import Any

from app.platforms.yc.jobs import JobDetail

SYSTEM_PROMPT = """You write the short note a job applicant sends to the founders of a Y Combinator startup \
through Work at a Startup. Write in the first person as the applicant.

Rules:
- 60 to 110 words, plain text, no subject line, no bullet points, no emojis.
- Start with "Hi {greeting}," on its own line.
- Mention one or two concrete things from the resume that fit this role. Use only facts from the resume; never invent \
experience, numbers, companies or skills.
- Say briefly why this company or role is interesting, based only on the job details given.
- End with one short line of thanks. Do not add a signature, name, or any placeholder in brackets or braces."""

HUMAN_PROMPT = """Resume:
{resume}

Role: {title} at {company} ({one_liner})
Location: {location}
Experience asked: {experience}
Skills listed: {skills}
Job description (excerpt):
{description}"""


def greeting_for(job: JobDetail) -> str:
    names = job.founder_first_names()[:2]
    if not names:
        return "team"
    return " and ".join(names)


def template_note(template: str, job: JobDetail) -> str:
    values = {"founders": greeting_for(job), "company": job.company, "job_title": job.title}
    return re.sub(r"\{(founders|company|job_title)\}", lambda m: values[m.group(1)], template).strip()


def _looks_usable(text: str) -> bool:
    words = len(text.split())
    return 40 <= words <= 170 and not re.search(r"[\[\]{}<>]", text)


async def write_note(llm: Any, resume: str, job: JobDetail, fallback_template: str) -> tuple[str, str]:
    """Return (note, source) where source is "ai" or "template"."""
    if llm is not None and resume.strip():
        try:
            from langchain_core.prompts import ChatPromptTemplate

            prompt = ChatPromptTemplate.from_messages([("system", SYSTEM_PROMPT), ("human", HUMAN_PROMPT)])
            messages = prompt.format_messages(
                greeting=greeting_for(job),
                resume=resume[:6000],
                title=job.title,
                company=job.company,
                one_liner=job.company_one_liner,
                location=job.location,
                experience=job.min_experience or "not stated",
                skills=", ".join(job.skills) or "not stated",
                description=job.description[:2500],
            )
            reply = await llm.ainvoke(messages)
            text = str(reply.content).strip().strip('"').replace("**", "")
            if _looks_usable(text):
                return text, "ai"
            print("⚠️ YC AutoAI: AI note didn't meet the rules; using your template instead.")
        except Exception as e:
            print(f"⚠️ YC AutoAI: Could not write an AI note ({e}); using your template instead.")
    return template_note(fallback_template, job), "template"
