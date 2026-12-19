# AutoAI Job Tracker (Naukri + Instahyre + LinkedIn)

**AutoAI Job Tracker** automates job applications on **Naukri.com**, **Instahyre.com**, and **LinkedIn.com** (Easy Apply, integrated from [Zozo-bot](https://github.com/harshdotcom/Zozo-bot)), saves every applied and external-portal listing to a local SQLite disk database, provides a unified web dashboard with a **Calendar Funnel**, and sends a daily HTML + CSV email digest.

Built with Python, Playwright, LangChain, Groq, and zero-dependency stdlib services (`sqlite3`, `http.server`, `smtplib`). All credentials, resume context, and application history stay locally on your machine.

## Key Capabilities

### Naukri Automation (`main.py`)
- **Automated bulk apply flow**: Signs in to Naukri, switches across the recommended-jobs tabs (`Applies`, `Handpicked for you`, `Profile`, `Preferences`, `You might like`), selects eligible listings (up to 5 per batch), and clicks `Apply`.
- **Company-website & walk-in capture**: Passively reads Naukri's `jobapi/v2/search/recom-jobs` metadata (`companyApplyJob`, `walkinJob`, `showMultipleApply`) so jobs without quick-apply checkboxes are saved under **Apply on Portal** with direct links instead of being silently skipped.
- **External redirect tracking**: Captures newly opened company career portal URLs when an apply redirects externally.
- **Resume-aware AI questionnaire handling**: Uses Groq via LangChain + local semantic caching (`data/db.json` and `naukri_autoai_memory.db`) to answer recruiter questions automatically.
- **Per-run reports**: Generates JSON and Excel summaries under `data/reports/` and persists records in real time to `data/applications.db`.

### Instahyre Automation (`instahyre_bot.py`)
- **Automated login & apply flow**: Uses verified selectors on `https://www.instahyre.com/login/` (`input#email`, `input#password`, `Log in`), with automatic fallback to manual sign-in in the open browser window if credentials are blank or 2FA/CAPTCHA appears.
- **Full opportunity scraping**: Opens each opportunity modal (`.candidate-apply-modal .application-modal-wrap`) and combines DOM data with passive Instahyre API metadata to store:
  - Company, title, and direct Instahyre job URL
  - Recruiter name & designation (from `.new-posted-by`)
  - Recruiter LinkedIn link (direct `/in/` link if present, or agency-aware LinkedIn People search link)
  - Location, experience range, InstaMatch score (`HIGH` / etc.), skill keywords, and full Job Description (JD)
- **Safe controls**: Supports `--dry-run` (scrape without applying), `--max N` cap, deduplication against `data/applications.db`, and human-like delays.

### LinkedIn Easy Apply Automation (`linkedin_bot.py`)
Integrated from [Zozo-bot](https://github.com/harshdotcom/Zozo-bot) and unified with the same disk DB, Groq LLM, and email digest:
- **Persistent browser session**: Stores your login session locally in `data/linkedin_session/` (gitignored) so you don't have to repeat 2FA on every run.
- **Mixed mode (default: 50 total jobs)**: Automatically removes `f_AL=true` from `LINKEDIN_JOB_LINK` so results include both **Easy Apply** and **external company-website** jobs (pass `--easy-only` to restrict to Easy Apply only).
- **Curates non-Easy-Apply jobs**: Detects external `Apply` links/buttons, captures and unwraps the direct company career portal URL (when available), and saves them to `data/applications.db` under **Apply on Portal** alongside the LinkedIn link, JD, location, and hiring-team recruiter link.
- **Dynamic AI form filler**: Reuses `app/ai/llm.py` and `data/resume.txt` to answer Easy Apply text, numeric, dropdown, and radio questions, fills `PHONE_NUMBER` and `LINKEDIN_DEFAULT_LOCATION`, and unchecks `Follow company` before submitting.
- **Hiring-team extraction & optional outreach**: Captures `"Meet the hiring team"` names and exact LinkedIn `/in/` profile URLs into `data/applications.db`. When `AUTO_CONNECT_HIRING_TEAM="true"`, sends personalized connection requests using `CONNECTION_NOTE_TEMPLATE`.

### Local Web Dashboard (`dashboard.py`)
- **Unified platform switcher**: Filter everything across **All Sources**, **Naukri**, **Instahyre**, or **LinkedIn**.
- **KPI cards & status tabs**: `All Jobs`, `Calendar Funnel`, `Apply on Portal`, `Applied`, `Failed`, `Ignored`, `Q&A Log`, and `Daily Email Digest`.
- **Calendar Funnel**: Full 7-column monthly grid showing daily applied, still-to-apply portal, and failed counts with progress bars; click any day to inspect companies, mark portal jobs applied, download **Day CSV**, or send **Email Day Digest**.
- **Recruiter & JD tools**: Direct **LinkedIn ↗** links in the table/calendar, a **View JD** modal (with skills chips, recruiter card, and **Copy JD**), and an **Add / Edit Job** modal.
- **One-click CSV & email**: Topbar **Export CSV**, **Today** filter, **Sync Reports**, and **Send Today's Digest** buttons.

### Daily Email Digest (`send_daily_email.py`)
- Sends a clean HTML + plain-text email with today's applied jobs, pending company-portal / walk-in links, platform badges, and recruiter LinkedIn links.
- Attaches an Excel/Google Sheets–ready CSV tracker (`job_tracker_digest_*.csv`, UTF-8 with BOM) by default.
- Logs every send, failure, and dry run in `email_logs` inside `data/applications.db`.
- Sends automatically at the end of a bot run when `SEND_DAILY_EMAIL="true"`.

### MCP Server (`mcp_server.py`)
- Optional MCP server wrapper supporting `stdio`, `streamable-http`, and `sse` transports (default `127.0.0.1:8788`).

## Tech Stack

- **Automation**: Python, Playwright (Chromium)
- **AI / Caching**: LangChain, Groq, Sentence Transformers, SQLite (`naukri_autoai_memory.db`), JSON (`data/db.json`)
- **Storage & UI**: SQLite (`data/applications.db`), Python stdlib `ThreadingHTTPServer`, vanilla HTML/CSS/JS
- **Reporting & Email**: `openpyxl`, stdlib `csv`, `smtplib`, `email.message`

## Prerequisites

- Python 3.8 or later (tested on Python 3.11)
- Chromium installed via Playwright
- A Naukri.com account and Groq API key (for `main.py`)
- An Instahyre.com account (for `instahyre_bot.py`)
- A Gmail App Password (optional, for daily email digests)

## Setup

### 1. Create and activate a virtual environment

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\activate
```

### 2. Install dependencies

If installing the exact runtime packages (lightweight, avoids unused pins):

```bash
pip install playwright python-dotenv langchain-groq langchain-community langchain-core sentence-transformers scikit-learn openpyxl
playwright install chromium
```

Or install from `requirements.txt`:

```bash
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure environment variables

Copy [.env.example](.env.example) to `.env` and fill in the values you need:

```env
# Naukri credentials
NAUKRI_EMAIL="your_email@example.com"
NAUKRI_PASSWORD="your_naukri_password"

# Groq LLM API key
GROQ_API_KEY="your_groq_api_key"

# Optional: Daily application digest email (Gmail uses an App Password, no spaces)
SMTP_HOST="smtp.gmail.com"
SMTP_PORT="587"
SMTP_USER="your_sender_gmail@gmail.com"
SMTP_PASSWORD="your_16_char_app_password"
DIGEST_TO_EMAIL="receiver_email@gmail.com"
SMTP_USE_TLS="true"
SEND_DAILY_EMAIL="false"

# Optional: Instahyre automation (if blank, sign in manually in the open browser)
INSTAHYRE_EMAIL="your_instahyre_email@example.com"
INSTAHYRE_PASSWORD="your_instahyre_password"
INSTAHYRE_MAX_APPS="50"

# Optional: LinkedIn Easy Apply automation (integrated from Zozo-bot)
LINKEDIN_EMAIL="your_linkedin_email@example.com"
LINKEDIN_PASSWORD="your_linkedin_password"
LINKEDIN_JOB_LINK="https://www.linkedin.com/jobs/search/?keywords=software%20engineer&f_TPR=r86400&f_AL=true&sortBy=DD"
PHONE_NUMBER="your_phone_number"
LINKEDIN_DEFAULT_LOCATION=""
LINKEDIN_MAX_APPS="50"
AUTO_CONNECT_HIRING_TEAM="false"
CONNECTION_NOTE_TEMPLATE="Hi {name}, I applied for the {job_title} role at {company}. I would be glad to connect and follow updates from your hiring team."

# Optional: Local dashboard settings
DASHBOARD_URL="http://127.0.0.1:8787"
```

> Do not commit `.env`, `data/resume.txt`, or any `*.db` files. They are already listed in `.gitignore`.

### 4. Add resume and prompts (required for Naukri AI answers)

Inside the `data/` directory:

- `data/resume.txt` — plain-text resume used to answer Naukri questionnaires (**required** before running `main.py`).
- `data/system_prompt.txt` — system-level instructions for AI answers.
- `data/human_prompt.txt` — user prompt template for questionnaire responses.
- `data/db.json` — local Q&A cache (created automatically if missing).

## Usage

Run commands from the `naukriAuto.Ai/` directory with `.venv` active:

### Start the Dashboard

```bash
python dashboard.py
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). Optional flags: `--host` and `--port`.

### Run Naukri Bot

```bash
python main.py
```

Note: Naukri blocks headless browsers, so Playwright runs in visible Chromium (`headless=False`). Experience filtering is controlled by `MAX_EXPERIENCE_YEARS` in `app/bot/select_jobs.py` (default: `3`).

### Run Instahyre Bot

```bash
# Dry run: scrape recruiter, LinkedIn link, skills, and JD without applying
python instahyre_bot.py --dry-run --max 5

# Live run: apply to up to 25 matching opportunities
python instahyre_bot.py --max 25
```

### Run LinkedIn Bot (Mixed: Easy Apply + Company-Site)

```bash
# Dry run: inspect & save mixed jobs, portal links & hiring-team profiles without applying
python linkedin_bot.py --dry-run --max 10

# Live run (default): 50 total mixed jobs (Easy Apply + curated company-site links)
python linkedin_bot.py --max 50

# Easy Apply only
python linkedin_bot.py --easy-only --max 25
```

### Send Daily Email Digest Manually

```bash
# Preview without sending
python send_daily_email.py --dry-run

# Send today's digest with CSV attached
python send_daily_email.py

# Options: specific date, override recipient, or omit CSV attachment
python send_daily_email.py --date 2026-12-19 --to you@example.com --no-csv
```

### Run MCP Server (Optional)

```bash
python mcp_server.py --transport stdio
# Or HTTP transport on 127.0.0.1:8788
python mcp_server.py --transport streamable-http --port 8788
```

## Gmail App Password Setup (for Email Digest)

1. Enable **2-Step Verification** at [myaccount.google.com/security](https://myaccount.google.com/security).
2. Create an App Password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) (e.g., named `Naukri AutoAI`).
3. Copy the 16-character password **without spaces** into `SMTP_PASSWORD` in `.env`.
4. Verify with `python send_daily_email.py --dry-run`, then `python send_daily_email.py`.

## Project Structure

```text
naukriAuto.Ai/
├── main.py                      # Naukri bot entry point
├── instahyre_bot.py             # Instahyre bot entry point (--max, --dry-run)
├── linkedin_bot.py              # LinkedIn Easy Apply bot entry point (--max, --dry-run)
├── dashboard.py                 # Local dashboard server launcher (port 8787)
├── send_daily_email.py          # Daily digest email CLI (--dry-run, --date, --to, --no-csv)
├── mcp_server.py                # Optional MCP server launcher (stdio / HTTP / SSE)
├── .env.example                 # Environment variable template
├── requirements.txt             # Pinned Python dependencies
├── app/
│   ├── ai/                      # Groq LLM init, embeddings, and AI answer generation
│   ├── bot/                     # Naukri login, tab navigation, selection, apply, and Q&A
│   ├── config/                  # Environment and runtime configuration
│   ├── dashboard/
│   │   ├── server.py            # REST API + CSV export + calendar funnel + static server
│   │   └── static/              # index.html, styles.css, app.js
│   ├── database/
│   │   ├── applications_db.py   # Disk SQLite DB (data/applications.db) for jobs, Q&A, email logs
│   │   ├── db.py                # Legacy JSON Q&A cache helpers
│   │   └── db_record.py         # Q&A record type helper
│   ├── instahyre/
│   │   ├── login.py             # Instahyre login (auto + manual fallback)
│   │   ├── scraper.py           # Modal + API extraction (recruiter, LinkedIn, skills, JD)
│   │   └── runner.py            # Multi-opportunity apply & dry-run orchestrator
│   ├── linkedin/                # LinkedIn Easy Apply service (integrated from Zozo-bot)
│   │   ├── config.py            # Env config & persistent session path
│   │   ├── login.py             # Persistent-session login (+ 2FA wait)
│   │   ├── click_easy_apply.py  # Easy Apply modal trigger
│   │   ├── click_buttons.py     # Next, Review, Submit, and Dismiss helpers
│   │   ├── fill_form.py         # Dynamic multi-step AI form filler
│   │   ├── ai_helper.py         # Reuses Groq LLM & resume for Easy Apply questions
│   │   ├── connect_hiring_team.py # Hiring-team /in/ scraper & optional auto-connect
│   │   ├── daily_limit.py       # LinkedIn daily limit detector
│   │   ├── excluded_job.py      # Title/company exclusion list
│   │   └── runner.py            # Paginated Easy Apply orchestrator
│   ├── mcp/                     # MCP server and runner manager
│   ├── repository/              # Q&A lookup and persistence helpers
│   └── utils/                   # Human delays, file loader, report writer, email digest
└── data/
    ├── resume.txt               # Local resume context (not committed)
    ├── system_prompt.txt        # AI system prompt
    ├── human_prompt.txt         # AI human prompt template
    ├── db.json                  # Local Q&A cache (not committed)
    ├── applications.db          # Disk SQLite tracker DB (not committed)
    └── reports/                 # Per-run JSON and Excel reports (not committed)
```

## Responsible Use

Use this project only with accounts you own and in accordance with the terms and policies of the platforms involved. Review generated answers and `--dry-run` results before relying on them for important applications, and keep your `.env`, resume, and local database files private.
