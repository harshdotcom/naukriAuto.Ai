import os
import json
from datetime import datetime
from openpyxl import Workbook

from app.database.applications_db import (
    DB_PATH,
    normalize_job_url,
    record_failed_job as db_record_failed_job,
    record_qa_entry as db_record_qa_entry,
    upsert_job as db_upsert_job,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPORTS_DIR = os.path.join(BASE_DIR, "data", "reports")

_applied_jobs: list[dict] = []
_failed_jobs: list[dict] = []
_qa_log: list[dict] = []
_seen_questions: set[str] = set()


def record_applied_jobs(jobs: list[dict]) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for job in jobs:
        normalized = {**job, "url": normalize_job_url(job.get("url")), "applied_at": timestamp}
        _applied_jobs.append(normalized)
        try:
            db_upsert_job(normalized, status="applied", source="bot", timestamp=timestamp)
        except Exception as e:
            print(f"⚠️ Naukri AutoAI: Could not persist applied job to disk DB: {e}")


def record_failed_jobs(jobs: list[dict], reason: str, external_url: str = "") -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    clean_ext = normalize_job_url(external_url)
    for job in jobs:
        normalized = {
            **job,
            "url": normalize_job_url(job.get("url")),
            "external_url": clean_ext or normalize_job_url(job.get("external_url")),
            "attempted_at": timestamp,
            "reason": reason,
        }
        _failed_jobs.append(normalized)
        try:
            db_record_failed_job(normalized, reason=reason, timestamp=timestamp, external_url=clean_ext)
        except Exception as e:
            print(f"⚠️ Naukri AutoAI: Could not persist failed/portal job to disk DB: {e}")


def record_qa(question: str, options: list[str] | None, answer: str) -> None:
    key = question.strip().lower()
    if key in _seen_questions:
        return
    _seen_questions.add(key)
    opts_str = ", ".join(options) if options else ""
    _qa_log.append({
        "question": question,
        "options": opts_str,
        "answer": answer,
    })
    try:
        db_record_qa_entry(question, opts_str, answer)
    except Exception as e:
        print(f"⚠️ Naukri AutoAI: Could not persist Q&A to disk DB: {e}")


def save_and_print_report() -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    print("\n📋 Naukri AutoAI: Application Report")
    print("=" * 40)
    print(f"Total Jobs Applied: {len(_applied_jobs)}")

    if _applied_jobs:
        for i, job in enumerate(_applied_jobs, start=1):
            print(f"{i}. {job.get('title', 'Unknown')} @ {job.get('company', 'Unknown')}")
    else:
        print("No jobs were applied to in this run.")

    if _qa_log:
        print("\nQuestions Answered On Your Behalf:")
        for qa in _qa_log:
            print(f"- {qa['question']} -> {qa['answer']}")

    if _failed_jobs:
        print(f"\nSkipped / Failed Attempts: {len(_failed_jobs)}")
        for job in _failed_jobs:
            print(f"- {job.get('title', 'Unknown')} @ {job.get('company', 'Unknown')} ({job.get('reason', '')})")

    os.makedirs(REPORTS_DIR, exist_ok=True)

    json_path = os.path.join(REPORTS_DIR, f"report_{timestamp}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": timestamp,
            "total_applied": len(_applied_jobs),
            "jobs": _applied_jobs,
            "questions_answered": _qa_log,
            "failed_jobs": _failed_jobs,
        }, f, indent=2)

    excel_path = os.path.join(REPORTS_DIR, f"report_{timestamp}.xlsx")
    _write_excel_report(excel_path)

    print(f"\n📋 Naukri AutoAI: Full report saved to:\n  - {json_path}\n  - {excel_path}\n  - {DB_PATH}")
    print("=" * 40)

    # Optionally send daily email digest if enabled in .env
    try:
        from app.utils.email_digest import get_email_config, send_daily_digest

        email_cfg = get_email_config()
        if email_cfg.get("send_auto"):
            res = send_daily_digest()
            if res.get("ok"):
                print(f"📧 Naukri AutoAI: Daily digest email sent to {res.get('recipient')}.")
            else:
                print(f"⚠️ Naukri AutoAI: Daily digest email failed: {res.get('error')}")
    except Exception as e:
        print(f"⚠️ Naukri AutoAI: Could not run daily email digest: {e}")


def _write_excel_report(path: str) -> None:
    wb = Workbook()

    jobs_sheet = wb.active
    jobs_sheet.title = "Applied Jobs"
    jobs_sheet.append(["#", "Title", "Company", "Job URL", "Applied At"])
    for i, job in enumerate(_applied_jobs, start=1):
        jobs_sheet.append([
            i,
            job.get("title", "Unknown"),
            job.get("company", "Unknown"),
            job.get("url", ""),
            job.get("applied_at", ""),
        ])
    _autosize_columns(jobs_sheet)

    qa_sheet = wb.create_sheet("Answers Filled")
    qa_sheet.append(["Question", "Options Shown", "Answer Submitted"])
    for qa in _qa_log:
        qa_sheet.append([qa["question"], qa["options"], qa["answer"]])
    _autosize_columns(qa_sheet)

    failed_sheet = wb.create_sheet("Skipped or Failed")
    failed_sheet.append(["#", "Title", "Company", "Job URL", "Attempted At", "Reason"])
    for i, job in enumerate(_failed_jobs, start=1):
        failed_sheet.append([
            i,
            job.get("title", "Unknown"),
            job.get("company", "Unknown"),
            job.get("url", ""),
            job.get("attempted_at", ""),
            job.get("reason", ""),
        ])
    _autosize_columns(failed_sheet)

    wb.save(path)


def _autosize_columns(sheet) -> None:
    for column_cells in sheet.columns:
        length = max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=10)
        sheet.column_dimensions[column_cells[0].column_letter].width = min(length + 2, 80)
