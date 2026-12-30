"""Decide whether a LinkedIn post is a job opening that fits the resume, and draft the email."""

from __future__ import annotations

import json
import re
from typing import Any

SYSTEM_PROMPT = """You help a job seeker reply to LinkedIn posts where someone announces they are hiring.
You get the candidate's resume, one LinkedIn post (with the poster's name and headline) and the email
addresses found in the post. Return ONLY a JSON object, no markdown, with exactly these keys:

  "is_hiring_post": true if the post advertises one or more open roles people can apply to, else false.
                    Posts by job seekers, course ads, "I got a new job" posts and generic advice are false.
  "fit_score":      integer 0-100, how well the resume matches the role(s) in the post (skills, seniority,
                    location). 0 when is_hiring_post is false.
  "fit_reason":     one short sentence explaining the score.
  "company":        the hiring company, or "" if not stated.
  "role":           the role title that best matches the resume, or "".
  "to_email":       the address from EMAILS FOUND to apply to, exactly as given, or "" if none fits.
  "recipient_name": first name of the person who will read the email if clear (usually the poster when the
                    address looks personal), else "".
  "subject":        the email subject.
  "body":           the email body.

Write subject and body ONLY when is_hiring_post is true AND fit_score is at least {min_match}.
Otherwise set both to "" (do not draft an email for a weak match). Score honestly: never raise fit_score
just to reach {min_match}.

Subject rules:
- If the post asks for a specific subject line or format, follow it exactly, filling in values from the resume.
- Otherwise under 80 characters: "Application for <role> - <years> yrs <top 1-2 skills>" style, using only
  facts from the resume.

Body rules:
- Plain text, first person, 90 to 160 words, short paragraphs separated by blank lines. No markdown,
  no bullet symbols, no emojis.
- Greet "Hi <recipient_name>," when known, else "Hello Hiring Team,".
- Say you saw their LinkedIn post about the <role> role at <company>.
- Give 2 or 3 concrete reasons you fit, taken ONLY from the resume. Never invent experience, numbers,
  employers, degrees or skills.
- If the post asks applicants to include details (notice period, location, current CTC, etc.), include
  them only when the resume states them; otherwise say you are happy to share them.
- Say your resume is attached.
- {signoff_rule}
- Never leave placeholders such as [Name] or {role}."""

HUMAN_PROMPT = """RESUME:
{resume}

POSTED BY: {author_name}
HEADLINE: {author_headline}

EMAILS FOUND: {emails}

POST:
{post_text}"""

SIGNOFF_WITH_SIGNATURE = (
    "End with one closing line such as \"Looking forward to hearing from you.\" and nothing after it: "
    "no \"Regards\", no name. A signature is added automatically."
)
SIGNOFF_FROM_RESUME = "End with \"Best regards,\" on its own line, then the candidate's full name from the resume."

_PLACEHOLDER_RE = re.compile(r"\[[^\]]{1,40}\]|\{[^}]{1,40}\}|<[^>]{1,40}>")


def _parse_json(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _as_int(value: Any) -> int:
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return 0


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "yes", "1"}


async def draft_email(
    llm: Any, resume: str, post: dict[str, Any], signature: str, min_match: int
) -> dict[str, Any] | None:
    """Ask the AI about one post. Returns the cleaned verdict, or ``None`` if the AI failed.

    ``draft_ok`` is true only for a hiring post scoring at least ``min_match``; only then do
    ``subject`` and ``body`` hold an email. Weak matches come back with both empty.
    """
    from langchain_core.prompts import ChatPromptTemplate

    signature = (signature or "").strip()
    system = (
        SYSTEM_PROMPT
        .replace("{signoff_rule}", SIGNOFF_WITH_SIGNATURE if signature else SIGNOFF_FROM_RESUME)
        .replace("{min_match}", str(min_match))
    )
    # The system text is passed as a value (it contains literal example braces); only the human turn is a template.
    prompt = ChatPromptTemplate.from_messages([("system", "{system}"), ("human", HUMAN_PROMPT)])
    messages = prompt.format_messages(
        system=system,
        resume=resume[:6000],
        author_name=post.get("author_name") or "unknown",
        author_headline=post.get("author_headline") or "unknown",
        emails=", ".join(post.get("emails") or []) or "none",
        post_text=(post.get("post_text") or post.get("full_text") or "")[:5000],
    )
    try:
        reply = await llm.ainvoke(messages)
    except Exception as e:
        print(f"⚠️ LinkedIn Posts: AI request failed ({e}).")
        return None

    data = _parse_json(str(reply.content))
    if data is None:
        print("⚠️ LinkedIn Posts: AI reply was not valid JSON; skipping this post.")
        return None

    emails = post.get("emails") or []
    to_email = str(data.get("to_email") or "").strip().lower()
    if to_email not in emails:  # never trust an address that isn't actually in the post
        to_email = emails[0] if emails else ""

    is_hiring = _as_bool(data.get("is_hiring_post"))
    fit_score = _as_int(data.get("fit_score"))
    draft_ok = is_hiring and fit_score >= min_match

    # Enforce the threshold here too: a weak match never keeps a draft, even if the AI wrote one.
    subject = " ".join(str(data.get("subject") or "").split())[:250] if draft_ok else ""
    body = str(data.get("body") or "").replace("**", "").strip() if draft_ok else ""
    if body and signature:
        body = f"{body}\n\n{signature}"

    result = {
        "is_hiring_post": is_hiring,
        "draft_ok": draft_ok,
        "fit_score": fit_score,
        "fit_reason": str(data.get("fit_reason") or "").strip()[:500],
        "company": str(data.get("company") or "").strip()[:200],
        "role": str(data.get("role") or "").strip()[:200],
        "to_email": to_email,
        "other_emails": ", ".join(e for e in emails if e != to_email),
        "subject": subject,
        "body": body,
    }
    if draft_ok and (not subject or not body):
        print("⚠️ LinkedIn Posts: AI scored a good match but wrote no email; skipping it.")
        return None
    if draft_ok and _PLACEHOLDER_RE.search(subject + "\n" + body.replace(signature, "")):
        result["fit_reason"] = (result["fit_reason"] + " (Check the draft: it may contain a placeholder.)").strip()
    return result
