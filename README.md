# AutoAI Job Tracker (Naukri + Instahyre + LinkedIn + YC)

**AutoAI Job Tracker** automates job applications on **Naukri.com**, **Instahyre.com**, **LinkedIn.com** (Easy Apply, integrated from [Zozo-bot](https://github.com/harshdotcom/Zozo-bot)), and Y Combinator's **Work at a Startup**, saves every applied and external-portal listing to a local SQLite disk database, provides a unified web dashboard with a **Calendar Funnel**, and sends a daily HTML + CSV email digest.

Built with Python, Playwright, LangChain, Groq, and zero-dependency stdlib services (`sqlite3`, `http.server`, `smtplib`). All credentials, resume context, and application history stay locally on your machine.

**Everything is operated from the dashboard**: set credentials and limits, edit your resume and prompts, start/stop each bot and watch its live log — no terminal needed after `python dashboard.py`.

📐 See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system diagram, bot flowcharts, data model and API.

## Key Capabilities

### Naukri Automation
- **Automated bulk apply flow**: Signs in to Naukri, switches across the recommended-jobs tabs (`Applies`, `Handpicked for you`, `Profile`, `Preferences`, `You might like`), selects eligible listings (up to 5 per batch), and clicks `Apply`.
- **Company-website & walk-in capture**: Passively reads Naukri's `jobapi/v2/search/recom-jobs` metadata (`companyApplyJob`, `walkinJob`, `showMultipleApply`) so jobs without quick-apply checkboxes are saved under **Apply on Portal** with direct links instead of being silently skipped.
- **External redirect tracking**: Captures newly opened company career portal URLs when an apply redirects externally.
- **Resume-aware AI questionnaire handling**: Uses Groq via LangChain + local semantic caching (`data/db.json` and `naukri_autoai_memory.db`) to answer recruiter questions automatically.
- **Per-run reports**: Generates JSON and Excel summaries under `data/reports/` and persists records in real time to `data/applications.db`.

### Instahyre Automation
- **Automated login & apply flow**: Uses verified selectors on `https://www.instahyre.com/login/` (`input#email`, `input#password`, `Log in`), with automatic fallback to manual sign-in in the open browser window if credentials are blank or 2FA/CAPTCHA appears.
- **Full opportunity scraping**: Opens each opportunity modal (`.candidate-apply-modal .application-modal-wrap`) and combines DOM data with passive Instahyre API metadata to store:
  - Company, title, and direct Instahyre job URL
  - Recruiter name & designation (from `.new-posted-by`)
  - Recruiter LinkedIn link (direct `/in/` link if present, or agency-aware LinkedIn People search link)
  - Location, experience range, InstaMatch score (`HIGH` / etc.), skill keywords, and full Job Description (JD)
- **Safe controls**: Supports `--dry-run` (scrape without applying), `--max N` cap, deduplication against `data/applications.db`, and human-like delays.

### LinkedIn Easy Apply Automation
Integrated from [Zozo-bot](https://github.com/harshdotcom/Zozo-bot) and unified with the same disk DB, Groq LLM, and email digest:
- **Persistent browser session**: Keeps your sign-in in the bot's local Chrome profile (`data/browser_profiles/`, gitignored), or uses your own Chrome in extension mode, so you don't have to repeat 2FA on every run.
- **Mixed mode (default: 50 total jobs)**: Automatically removes `f_AL=true` from `LINKEDIN_JOB_LINK` so results include both **Easy Apply** and **external company-website** jobs (pass `--easy-only` to restrict to Easy Apply only).
- **Curates non-Easy-Apply jobs**: Detects external `Apply` links/buttons, captures and unwraps the direct company career portal URL (when available), and saves them to `data/applications.db` under **Apply on Portal** alongside the LinkedIn link, JD, location, and hiring-team recruiter link.
- **Dynamic AI form filler**: Reuses the shared Groq client (`app/ai/llm.py`) and your resume to answer Easy Apply text, numeric, dropdown, and radio questions, fills `PHONE_NUMBER` and `LINKEDIN_DEFAULT_LOCATION`, and unchecks `Follow company` before submitting.
- **Hiring-team extraction & optional outreach**: Captures `"Meet the hiring team"` names and exact LinkedIn `/in/` profile URLs into `data/applications.db`. When `AUTO_CONNECT_HIRING_TEAM="true"`, sends personalized connection requests using `CONNECTION_NOTE_TEMPLATE`.

### YC Work at a Startup
- **You sign in, once**: YC uses an emailed sign-in link, so there is no password to store. The first run opens YC's sign-in page in the bot's browser window; enter your email, then open the link from the email *in that window* (paste it into its address bar). The session is kept for later runs (in extension mode it's your own Chrome, so the link just works).
- **Precise location filter**: keeps **Bengaluru**, **Gurugram** and **Remote roles open to India** by default (`YC_LOCATIONS`). Bangalore/Gurgaon spellings match; "Remote (US)" or "Remote (Dallas, TX, US)" are skipped.
- **Exact job data**: reads YC's own page data (title, location, minimum experience, salary, skills, full JD, founders) instead of scraping text, then filters by title keywords and max experience.
- **Note to founders**: Groq writes a short, specific note from your resume and the job (facts from your resume only); without a key, your template is used. Dry runs save the note with each job so you can review it.
- **Safe applying**: submits only when YC's form is exactly a message box and a send button, and confirms it went through. Jobs with extra questions are saved under **Needs Portal** for you to finish.

### Local Web Dashboard (`dashboard.py`) — the control panel
- **Control Center**: one card per bot with a setup checklist, run options (max applications, dry run, Easy Apply only), **Start / Stop**, recent runs, and a live colour-coded log. A header pill shows whenever a bot is running.
- **Settings**: every credential, limit and option from `.env` as a form (passwords are write-only and never sent back to the browser), plus editors for your resume and AI prompts.
- **Unified platform switcher**: Filter everything across **All Sources**, **Naukri**, **Instahyre**, **LinkedIn**, or **YC Startups**.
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
- Google Chrome (default), or Chromium installed via `playwright install chromium`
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

### 3. Install Google Chrome

The bots drive your **real Google Chrome** by default (Settings → Browser). Install it from [google.com/chrome](https://www.google.com/chrome/). Each site gets its own AutoAI Chrome profile under `data/browser_profiles/chrome/`, separate from your everyday Chrome, so you only sign in (and pass any 2FA) once. To use Playwright's bundled Chromium instead, choose **Bundled Chromium** in Settings → Browser.

**Optional — use your everyday Chrome (AutoAI Bridge extension).** To let the bots work in the Chrome you already use, with its existing logins:

1. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and select this project's `extension/` folder.
2. In Settings → Browser choose **My Chrome (AutoAI Bridge extension)**.

The extension icon shows **ON** when connected to the dashboard and **RUN** while a bot works. Each run opens its own AutoAI window (your other tabs are never touched), only one run can use your Chrome at a time, and the dashboard must stay running. Chrome shows a "started debugging this browser" bar during a run; clicking **Cancel** on it stops the bot.

### 4. Start the dashboard and finish setup in the browser

```bash
python dashboard.py
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787) and go to **Settings**:

1. **Profile & prompts** — paste your plain-text resume (required for AI answers). The system prompt and question template come pre-filled.
2. **AI engine** — your Groq API key.
3. **Naukri / Instahyre / LinkedIn / YC** — credentials, filters and per-run limits for the sites you use.
4. **Email digest** — optional SMTP settings (see Gmail notes below).

Settings are saved to `.env` (created from scratch if missing; [.env.example](.env.example) lists every key if you prefer editing the file). Each bot card in the **Control Center** shows exactly what is still missing.

> Do not commit `.env`, `data/resume.txt`, or any `*.db` files. They are already listed in `.gitignore`.

## Usage

### From the dashboard (recommended)

1. Open **Control Center**.
2. Pick a bot, optionally set **Max applications**, and keep **Dry run** ticked for the first Instahyre/LinkedIn/YC run to review what it finds.
3. Click **Start** — a Google Chrome window opens (the sites block headless browsers) and the log streams live. Click **Stop** at any time.
4. Review results under **Applications**, **Calendar** and **Q&A Log**; send or preview the summary under **Email Digest**.

| Setting | Default | What it controls |
|---|---|---|
| `NAUKRI_MAX_APPS` | 100 | Applications per Naukri run |
| `NAUKRI_MAX_EXPERIENCE_YEARS` | 3 | Skip Naukri jobs requiring more experience |
| `INSTAHYRE_MAX_APPS` | 50 | Applications per Instahyre run |
| `LINKEDIN_MAX_APPS` / `LINKEDIN_DAILY_EASY_LIMIT` | 50 / 20 | Jobs per run / Easy Apply submissions per day |
| `YC_LOCATIONS` | Bengaluru, Gurugram, Remote | Locations kept on Work at a Startup (Remote only when open to India) |
| `YC_COMPANIES_URLS` | remote-only + all companies, newest first | Companies searches to scan, one URL per line |
| `YC_TITLE_KEYWORDS` / `YC_MAX_EXPERIENCE_YEARS` | engineer, developer, … / 3 | Title and experience filters |
| `YC_MAX_APPS` / `YC_MAX_COMPANIES` | 20 / 150 | Applications and companies scanned per run |
| `BROWSER` | `chrome` | `chrome` = installed Google Chrome with saved per-site profiles · `extension` = your everyday Chrome via the AutoAI Bridge extension · `chromium` = bundled Chromium |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model used for questionnaire answers |
| `SEND_DAILY_EMAIL` | false | Email the digest after every live run |

### From the command line (optional)

The dashboard runs these same scripts; you can also call them directly:

```bash
python main.py [--max 50]                                  # Naukri
python instahyre_bot.py [--dry-run] [--max 25]             # Instahyre
python linkedin_bot.py [--dry-run] [--easy-only] [--max 50] # LinkedIn
python yc_bot.py [--dry-run] [--max 20]                    # YC Work at a Startup
python send_daily_email.py [--dry-run] [--date YYYY-MM-DD] [--to you@example.com] [--no-csv]
```

### MCP server (optional — control from Claude or ChatGPT)

```bash
python mcp_server.py --transport stdio
python mcp_server.py --transport streamable-http --port 8788
```

See [MCP_SETUP.md](MCP_SETUP.md).

## Gmail App Password Setup (for Email Digest)

1. Enable **2-Step Verification** at [myaccount.google.com/security](https://myaccount.google.com/security).
2. Create an App Password at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) (e.g., named `AutoAI`).
3. Paste the 16-character password **without spaces** into **Settings → Email digest → SMTP password**.
4. Use **Email Digest → Dry Run** to preview, then **Send Email Now**.

## Project Structure

```
├── dashboard.py          # start here: the control panel (http://127.0.0.1:8787)
├── main.py               # Naukri bot process
├── instahyre_bot.py      # Instahyre bot process
├── linkedin_bot.py       # LinkedIn bot process
├── yc_bot.py             # YC Work at a Startup bot process
├── mcp_server.py         # optional MCP server
├── send_daily_email.py   # one-shot digest (cron-friendly)
├── docs/ARCHITECTURE.md  # diagrams, flows, data model, API
├── extension/            # AutoAI Bridge Chrome extension (optional "My Chrome" mode)
├── app/
│   ├── core/             # paths, typed settings (.env), browser launcher, console, human-like input
│   ├── ai/               # Groq client, answer generation, answer cache
│   ├── database/         # applications.db: jobs, Q&A, email logs
│   ├── services/         # bot_manager, readiness, profile, email_digest
│   ├── platforms/        # naukri/, instahyre/, linkedin/, yc/
│   ├── dashboard/        # HTTP API + static UI
│   └── mcp/              # MCP tools over the same services
└── data/                 # resume, prompts, databases, run logs (mostly gitignored)
```

## Responsible Use

Use this project only with accounts you own and in accordance with the terms and policies of the platforms involved. Review generated answers and `--dry-run` results before relying on them for important applications, and keep your `.env`, resume, and local database files private.
