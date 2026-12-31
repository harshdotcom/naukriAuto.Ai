<div align="center">

<img src="docs/assets/img/favicon.svg" width="72" alt="AutoAI logo" />

# AutoAI Job Tracker

**Your job hunt, on autopilot.**

AutoAI applies to matching jobs on **Naukri**, **Instahyre**, **LinkedIn** and **YC Work at a Startup**,<br />
answers recruiter questions from your resume, and keeps every application in one private ledger on your own computer.

[![Landing page](https://img.shields.io/badge/Landing%20page-live-000000?style=for-the-badge&logo=githubpages&logoColor=white)](https://harshdotcom.github.io/naukriAuto.Ai/)
[![GitHub stars](https://img.shields.io/github/stars/harshdotcom/naukriAuto.Ai?style=for-the-badge&logo=github&label=Stars&color=f5c451)](https://github.com/harshdotcom/naukriAuto.Ai/stargazers)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](#-quick-start)
[![Runs locally](https://img.shields.io/badge/Data-stays%20on%20your%20computer-4ade80?style=for-the-badge)](#-privacy)

**[🌐 Landing page](https://harshdotcom.github.io/naukriAuto.Ai/)** · **[⚡ Quick start](#-quick-start)** · **[📸 Screenshots](#-screenshots)** · **[📐 Architecture](docs/ARCHITECTURE.md)** · **[🤖 MCP setup](MCP_SETUP.md)**

<br />

<a href="https://harshdotcom.github.io/naukriAuto.Ai/"><img src="docs/assets/img/hero-dark.png" alt="AutoAI dashboard in dark mode: every tracked job with its source, status and recruiter contact" width="100%" /></a>

<sub>Screenshots use a fictional sample profile; company and recruiter names are made up.</sub>

<br /><br />

<video src="docs/assets/video/autoai-demo.mp4" controls playsinline poster="docs/assets/video/autoai-demo-poster.jpg" width="100%">
  <a href="docs/assets/video/autoai-demo.mp4">Watch the AutoAI 3D demo video (MP4, 35s)</a>
</video>

<sub>🎬 <b><a href="docs/assets/video/autoai-demo.mp4">Watch / download the 35s 3D demo video</a></b> — also embedded on the <a href="https://harshdotcom.github.io/naukriAuto.Ai/">landing page</a>.</sub>

</div>

---

## ✨ What it does, in 30 seconds

A job search is the same loop every day: **search → open → fill the form → submit → forget where you applied.** AutoAI runs that loop for you.

| | |
|---|---|
| 🔎 **Discover** | Signs in to each job board and keeps only the roles that match your filters (experience, title, location). |
| 🧠 **Answer** | Fills recruiter questions ("Years of Python?", "Notice period?", "Expected CTC?") with AI, using **your resume**, and remembers every answer. |
| ✅ **Apply** | Submits in one pass. Jobs that only accept applications on the company's site are **saved with the direct link**, not skipped. |
| 📅 **Track** | One local ledger, a calendar of each day's results, and an email digest (with a CSV) after every run. |

Everything runs from a **local dashboard** in your browser. After `python dashboard.py`, you never need the terminal again.

```mermaid
flowchart LR
    A[▶ Press Start] --> B[🔎 Find matching jobs]
    B --> C{Can apply here?}
    C -- yes --> D[🧠 Answer questions<br/>from your resume]
    D --> E[✅ Submit]
    C -- company site only --> F[🔗 Save the direct link]
    E --> G[(📒 Your ledger)]
    F --> G
    G --> H[📅 Calendar]
    G --> I[✉️ Daily digest]
```

---

## 🧩 Supported job boards

| Board | What the bot does | Sign-in | Dry run* |
|---|---|---|:---:|
| **Naukri** | Quick-applies to recommended jobs in batches of 5 and answers recruiter questionnaires with AI | Email + password (Settings) | — |
| **Instahyre** | Opens each opportunity, captures the recruiter, their LinkedIn and the full JD, then applies | Email + password, or sign in yourself | ✅ |
| **LinkedIn** | Easy Apply with AI-filled forms; saves company-site jobs with hiring-team contacts | Email + password; the session is remembered | ✅ |
| **YC Work at a Startup** | Scans YC startups, keeps **Bengaluru, Gurugram and India-friendly Remote** roles, and applies with a short AI-written note to the founders | Magic link: you sign in once in the bot's window | ✅ |
| **LinkedIn hiring posts** | Finds posts where people say they're hiring, picks out the email to apply to, and drafts a subject and message from your resume. **Never sends**: you open each draft in Gmail with one click | Same LinkedIn sign-in | n/a |

<sub>* A **dry run** saves matching jobs to your ledger **without applying**, so you can review them first.</sub>

---

## 📸 Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/assets/img/control-center.png"><img src="docs/assets/img/control-center.png" alt="Control Center: a card per bot with setup checklist, start and dry-run options, recent runs and a live log" /></a>
      <p align="center"><b>Control Center</b><br /><sub>Start, stop and watch every bot, with a live log and a setup checklist.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/assets/img/applications.png"><img src="docs/assets/img/applications.png" alt="Applications: every job with source, match score, recruiter contact and status" /></a>
      <p align="center"><b>Applications</b><br /><sub>Every job with its source, match, recruiter contact and status.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/assets/img/calendar.png"><img src="docs/assets/img/calendar.png" alt="Calendar: applied, needs-portal and failed counts for each day of the month" /></a>
      <p align="center"><b>Calendar</b><br /><sub>What was applied, what needs the company site, and what failed, day by day.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/assets/img/qa-log.png"><img src="docs/assets/img/qa-log.png" alt="Q&amp;A log: each recruiter question with the options offered and the answer given" /></a>
      <p align="center"><b>Q&amp;A log</b><br /><sub>Every recruiter question the AI answered, so you can check it.</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/assets/img/email-digest.png"><img src="docs/assets/img/email-digest.png" alt="Email digest: settings next to a preview of the daily digest" /></a>
      <p align="center"><b>Email digest</b><br /><sub>A summary after each run, with a CSV of everything attached.</sub></p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/assets/img/settings.png"><img src="docs/assets/img/settings.png" alt="Settings: accounts, filters and limits; passwords are never shown again" /></a>
      <p align="center"><b>Settings</b><br /><sub>Accounts, filters and limits. Passwords are saved but never shown again.</sub></p>
    </td>
  </tr>
</table>

<p align="center"><b>See it animated on the <a href="https://harshdotcom.github.io/naukriAuto.Ai/">landing page →</a></b></p>

---

## ⚡ Quick start

**You need:** Python 3.10+ (3.11 recommended), [Google Chrome](https://www.google.com/chrome/), and a free [Groq API key](https://console.groq.com/keys).

**1. Install** (about two minutes)

```bash
git clone https://github.com/harshdotcom/naukriAuto.Ai.git
cd naukriAuto.Ai
python3 -m venv .venv && source .venv/bin/activate      # Windows: .\.venv\Scripts\activate
pip install -r requirements.txt
```

**2. Open the dashboard**

```bash
python dashboard.py
```

Then go to **[http://127.0.0.1:8787](http://127.0.0.1:8787)**.

**3. Fill in Settings.** Paste your resume and add your Groq key and the job-site accounts you use. Each bot card in the Control Center shows exactly what's still missing.

**4. Press Start.** Keep **Dry run** ticked for the first run, review what it found, then go live with a cap per run.

> [!TIP]
> A Chrome window opens for each run (job sites block hidden browsers). You can keep working while it runs; click **Stop** in the dashboard at any time.

---

## 🔒 Privacy

- **Not a hosted service.** Everything runs on your computer, and your history lives in a local SQLite database (`data/applications.db`), or in your own Postgres/Neon database if you set `NEONDB` in `.env` (copy existing data over with `.venv/bin/python scripts/migrate_to_neon.py`).
- **Passwords stay local** in a `.env` file and are **never sent back to the browser**: the Settings page only shows whether one is saved.
- **Minimal sharing:** only the recruiter question and your resume go to Groq to draft an answer. Digest emails go out through **your own** email account.

> [!IMPORTANT]
> Never commit `.env`, `data/resume.txt`, browser profiles or `*.db` files. They are already in `.gitignore`.

---

## 📖 Bot details

<details>
<summary><b>Naukri</b>: bulk quick-apply with AI questionnaires</summary>

- **Bulk apply:** signs in and goes through the recommended-jobs tabs (*Applies*, *Handpicked for you*, *Profile*, *Preferences*, *You might like*), selects eligible listings (up to 5 per batch) and clicks **Apply**.
- **Company-site and walk-in jobs:** reads Naukri's own job data, so jobs without quick apply are saved under **Needs Portal** with direct links instead of being skipped.
- **External redirects:** captures the company careers page when an apply redirects away from Naukri.
- **AI questionnaires:** answers recruiter questions with Groq from your resume. A local cache makes repeated questions instant and consistent.
- **Reports:** JSON and Excel summaries in `data/reports/`; every job is saved as it happens to `data/applications.db` (or Neon when `NEONDB` is set).
- **Filter:** skips jobs that need more than `NAUKRI_MAX_EXPERIENCE_YEARS`.

</details>

<details>
<summary><b>Instahyre</b>: apply with recruiter and JD capture</summary>

- **Sign-in:** uses your saved credentials, or waits for you to sign in yourself (useful for 2FA or a CAPTCHA).
- **Full capture for each opportunity:** company, title and job link; the recruiter's name, designation and LinkedIn; location, experience, InstaMatch score, skills and the full job description.
- **Safe controls:** dry run, a cap per run, no duplicates of jobs already in your ledger, and human-like pacing.

</details>

<details>
<summary><b>LinkedIn</b>: Easy Apply, plus company-site jobs with hiring-team contacts</summary>

- **Remembered session:** your sign-in is kept in the bot's Chrome profile (`data/browser_profiles/`), so you don't repeat 2FA every run.
- **Mixed mode:** includes both Easy Apply and company-site jobs from your search URL (`--easy-only` limits it to Easy Apply).
- **2026 UI & Easy Apply `<dialog open>` support:** targets the job card's `Easy Apply to this job` button directly (never the search filter pill), scopes all form inputs strictly inside the active `<dialog open>` modal, matches `Next` / `Review` / `Submit application` by accessible role and text, and confirms submission before marking a job applied.
- **Company-site jobs:** unwraps `/safety/go/?url=...` to save the direct careers link, clicks external `Apply` in live mode so LinkedIn moves the job to **In progress → Clicked apply**, and stores it under **Needs Portal** with the JD and hiring-team contacts.
- **AI form filler:** answers text, number, dropdown and radio questions from your resume, fills in your phone and location, skips pre-selected resumes, and stops cleanly on stuck validation steps. *(Tip: make sure every LinkedIn Work experience entry has start/end dates — LinkedIn blocks Step 3 if one is blank.)*
- **Hiring team & referrals:** saves all contacts from *"People you can reach out to"* / *"Meet the hiring team"* (name, role and `/in/` profile URL) with one-click **Copy Referral DM** in the dashboard, and can send personal connection notes (`AUTO_CONNECT_HIRING_TEAM`).
- **Daily cap & pacing:** `LINKEDIN_DAILY_EASY_LIMIT` keeps Easy Apply volume modest, with randomized delays, cooldown breaks, and immediate stop on any security checkpoint.

</details>

<details>
<summary><b>LinkedIn hiring posts</b>: email drafts you send from Gmail with one click</summary>

Many openings are only announced in LinkedIn posts ("We're hiring! Send your CV to jobs@…"). This bot finds them and writes the email for you.

1. **Search:** for each line in **Settings → LinkedIn hiring posts** (e.g. `hiring react developer`), opens LinkedIn's post search for recent posts and scrolls through them, expanding each "…more".
2. **Find the recipient:** pulls every email address out of the post, including written-out ones like `jobs [at] acme [dot] com`. By default posts without an email are skipped.
3. **Draft:** the AI reads the post with your resume, decides whether it's really a job opening, scores your match (0–100), and writes a subject and message. It follows any subject format the post asks for and only uses facts from your resume. The recipient is always an address that is actually in the post.
4. **Review & send:** drafts appear in the dashboard's **Post Outreach** tab as compact rows (role, company, match, recipient, subject). Press **Gmail** to open a pre-filled compose window, attach your resume, and send. Then press **Mark sent**. **Details** shows the full post and lets you edit the email first. In **Dismissed** you can tick several posts and **Delete selected**, or **Delete all**.

Posts that score under `LINKEDIN_POSTS_MIN_MATCH` get **no draft**: they're listed under **Low match** with the reason; posts that aren't job openings go to **Not hiring**. Each post is drafted once, so later runs only show new posts. Set `OUTREACH_SIGNATURE` for your sign-off and `GMAIL_ACCOUNT` if you're signed in to several Google accounts. This bot shares the LinkedIn bot's sign-in, so the two can't run at the same time.

</details>

<details>
<summary><b>YC Work at a Startup</b>: Bengaluru, Gurugram and India-friendly Remote roles at YC startups</summary>

- **Links:** browse hiring startups at [workatastartup.com/companies](https://www.workatastartup.com/companies) or the full directory at [ycombinator.com/companies](https://www.ycombinator.com/companies).

- **Sign in once:** YC uses an emailed sign-in link, so there's no password to store. The first run opens YC's sign-in page in the bot's browser window. Enter your email, then open the link from the email **in that same window** (paste it into its address bar). The session is kept for later runs. In extension mode it's your own Chrome, so the link just works.
- **Precise location filter** (`YC_LOCATIONS`): keeps **Bengaluru** (or Bangalore), **Gurugram** (or Gurgaon), and **Remote** only when it's unrestricted or open to India. "Remote (US)" or "Remote (Dallas, TX, US)" are skipped.
- **Exact job data:** reads YC's own page data (title, location, minimum experience, salary, skills, full JD, founders) instead of scraping text, then filters by title keywords and maximum experience.
- **Note to founders:** Groq writes a short, specific note from your resume and the job, using only facts from your resume. Without a key, your template is used. Dry runs save the note with each job so you can review it.
- **Safe applying:** submits only when YC's form is just a message box and a send button, and confirms it went through. Jobs with extra questions are saved under **Needs Portal** for you to finish.

</details>

<details>
<summary><b>Dashboard</b>: the control panel</summary>

- **Control Center:** a card per bot with a setup checklist, run options (max applications, dry run, Easy Apply only), **Start / Stop**, recent runs and a live colour-coded log.
- **Applications:** filter by source (**All**, **Naukri**, **Instahyre**, **LinkedIn**, **YC Startups**) and by status; view the JD, recruiter card and links; add or edit jobs by hand.
- **Calendar:** a monthly grid of applied, needs-portal and failed counts. Click a day to see its jobs, mark portal jobs as applied, or export that day.
- **Q&A log:** every question answered, with the options that were offered.
- **Email digest:** preview, dry-run or send the digest.
- **Settings:** every account, limit and option as a form, plus editors for your resume and AI prompts. Passwords can be replaced but never read back.
- **Light and dark themes.**

</details>

<details>
<summary><b>Email digest</b>: a daily summary in your inbox</summary>

- An HTML and plain-text email with the day's applied jobs, the jobs that still need a click on a company site, platform badges and recruiter links.
- A CSV tracker (`job_tracker_digest_*.csv`) is attached, ready for Excel or Google Sheets.
- Sent automatically after a live run when `SEND_DAILY_EMAIL` is on; every send is logged.

**Gmail setup:** turn on [2-Step Verification](https://myaccount.google.com/security), create an [App Password](https://myaccount.google.com/apppasswords), and paste it (without spaces) into **Settings → Email digest → SMTP password**. Use **Dry run** in the Email Digest view to preview first.

</details>

<details>
<summary><b>Browser modes</b>: separate Chrome profile, your everyday Chrome, or Chromium</summary>

Choose one in **Settings → Browser**:

| Mode | What happens |
|---|---|
| **Google Chrome** (default) | Each site gets its own AutoAI Chrome profile in `data/browser_profiles/chrome/`, separate from your everyday Chrome. You sign in once per site. |
| **My Chrome** (AutoAI Bridge extension) | Bots work in the Chrome you already use, with your existing logins. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick this project's `extension/` folder. |
| **Bundled Chromium** | Playwright's test browser. Run `playwright install chromium` first. |

In extension mode the icon shows **ON** when connected and **RUN** during a run. Each run opens its own window and never touches your other tabs. Only one run can use your Chrome at a time, and the dashboard must stay running. Clicking **Cancel** on Chrome's "started debugging this browser" bar stops the bot.

</details>

<details>
<summary><b>Control it from Claude or ChatGPT (MCP)</b></summary>

An optional MCP server offers the same actions as tools: start a bot, check its status, stop a run, search your applications and send the digest.

```bash
python mcp_server.py --transport stdio
python mcp_server.py --transport streamable-http --port 8788
```

See **[MCP_SETUP.md](MCP_SETUP.md)** to set it up in Claude Desktop or ChatGPT.

</details>

---

## ⚙️ Main settings

You edit all settings in the dashboard (**Settings**); they're saved to `.env`. [`.env.example`](.env.example) lists every key.

| Setting | Default | What it controls |
|---|---|---|
| `BROWSER` | `chrome` | `chrome` (own AutoAI profile) · `extension` (your everyday Chrome) · `chromium` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Model used for AI answers and notes |
| `NAUKRI_MAX_APPS` / `NAUKRI_MAX_EXPERIENCE_YEARS` | 100 / 3 | Applications per run / skip jobs needing more experience |
| `INSTAHYRE_MAX_APPS` | 50 | Applications per Instahyre run |
| `LINKEDIN_MAX_APPS` / `LINKEDIN_DAILY_EASY_LIMIT` | 50 / 20 | Jobs per run / Easy Apply submissions per day |
| `YC_LOCATIONS` | Bengaluru, Gurugram, Remote | Locations kept on Work at a Startup (Remote only when open to India) |
| `YC_COMPANIES_URLS` | remote-only + all companies, newest first | Company searches to scan, one URL per line |
| `YC_TITLE_KEYWORDS` / `YC_MAX_EXPERIENCE_YEARS` | engineer, developer, … / 3 | Title and experience filters |
| `YC_MAX_APPS` / `YC_MAX_COMPANIES` | 20 / 150 | Applications and companies scanned per run |
| `LINKEDIN_POSTS_KEYWORDS` / `LINKEDIN_POSTS_DATE` | hiring software engineer, … / past week | Post searches (one per line) and how recent posts must be |
| `LINKEDIN_POSTS_MAX` / `LINKEDIN_POSTS_MIN_MATCH` | 25 / 50 | New posts drafted per run / match score needed to land in Drafts |
| `SEND_DAILY_EMAIL` | off | Email the digest after every live run |

<details>
<summary><b>Command line</b> (optional: the dashboard runs these same scripts)</summary>

```bash
python main.py          [--max 50]                           # Naukri
python instahyre_bot.py [--dry-run] [--max 25]               # Instahyre
python linkedin_bot.py  [--dry-run] [--easy-only] [--max 50] # LinkedIn
python yc_bot.py        [--dry-run] [--max 20]               # YC Work at a Startup
python linkedin_posts_bot.py [--max 25]                      # LinkedIn hiring posts → email drafts
python send_daily_email.py [--dry-run] [--date YYYY-MM-DD] [--to you@example.com] [--no-csv]
```

</details>

---

## 🗂️ Project structure

```
├── dashboard.py          ← start here: the control panel (http://127.0.0.1:8787)
├── main.py               Naukri bot
├── instahyre_bot.py      Instahyre bot
├── linkedin_bot.py       LinkedIn bot
├── yc_bot.py             YC Work at a Startup bot
├── linkedin_posts_bot.py LinkedIn hiring posts → email drafts
├── mcp_server.py         optional MCP server
├── send_daily_email.py   one-shot digest (cron-friendly)
├── extension/            AutoAI Bridge Chrome extension ("My Chrome" mode)
├── docs/                 landing page (GitHub Pages) + ARCHITECTURE.md
└── app/
    ├── core/             paths, typed settings (.env), browser launcher
    ├── ai/               Groq client, answer generation, answer cache
    ├── database/         applications.db: jobs, Q&A, email logs, outreach drafts
    ├── services/         bot manager, readiness checks, profile, email digest
    ├── platforms/        naukri/ · instahyre/ · linkedin/ · linkedin_posts/ · yc/
    ├── dashboard/        HTTP API + web UI
    └── mcp/              MCP tools over the same services
```

**Tech:** Python · Playwright · LangChain + Groq · SQLite or Postgres (Neon) · a dependency-free web dashboard (Python's built-in HTTP server and plain JavaScript). See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for diagrams, bot flowcharts, the data model and the API.

---

## ❓ FAQ

<details>
<summary><b>Will it apply to jobs I don't want?</b></summary>

You choose the searches and the limits: search URLs, title keywords, locations, maximum experience and a cap per run. Start with a **dry run** to see exactly what it would apply to.
</details>

<details>
<summary><b>What happens to jobs that need the company website?</b></summary>

They're saved under **Needs Portal** with the direct link (and the hiring-team contact when there is one), and they appear in your digest so you can apply in a minute.
</details>

<details>
<summary><b>Do I have to keep the terminal open?</b></summary>

Keep `python dashboard.py` running while you use the dashboard or run bots. Everything else happens in the browser.
</details>

<details>
<summary><b>Is automating applications allowed?</b></summary>

Job sites restrict automated use; LinkedIn's User Agreement, for example, prohibits bots. Use only your own accounts, keep limits modest, review the AI's answers, and decide whether that risk is acceptable for you.
</details>

---

## ⚖️ Responsible use

Use this project only with accounts you own and within the terms of the platforms involved. Review AI-generated answers and dry-run results before relying on them for important applications, and keep your `.env`, resume and local databases private.

<div align="center">
<br />

**If AutoAI saves you time, a ⭐ on [GitHub](https://github.com/harshdotcom/naukriAuto.Ai) helps others find it.**

<sub>Not affiliated with Naukri, Instahyre, LinkedIn or Y Combinator.</sub>

</div>
