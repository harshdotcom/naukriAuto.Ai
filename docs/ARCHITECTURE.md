# AutoAI Job Tracker — Architecture

AutoAI automates job applications on **Naukri**, **Instahyre**, **LinkedIn** and **YC Work at a Startup**, records every
outcome in a local SQLite tracker, and is operated entirely from a local web dashboard
(or, optionally, from Claude/ChatGPT through an MCP server).

Everything runs on your machine. The only outbound traffic is to the job sites, the Groq LLM API
and your SMTP server.

---

## 1. System overview

```mermaid
flowchart TB
    subgraph Clients["① Clients"]
        direction LR
        UI["Dashboard UI<br/><small>browser · index.html, app.js, control.js, settings.js</small>"]
        AI["Claude / ChatGPT<br/><small>MCP client · optional</small>"]
    end

    subgraph Interfaces["② Interfaces"]
        direction LR
        DS["Dashboard server<br/><small>app/dashboard/server.py · JSON API :8787</small>"]
        MCP["MCP server<br/><small>app/mcp/server.py · stdio or :8788/mcp</small>"]
    end

    subgraph Services["③ Services · app/services"]
        direction LR
        BM["bot_manager<br/><small>start · stop · status · logs</small>"]
        RD["readiness<br/><small>pre-flight checks</small>"]
        PF["profile<br/><small>resume · prompts</small>"]
        EM["email_digest<br/><small>HTML + CSV · SMTP</small>"]
        ST["core.settings<br/><small>typed registry ↔ .env</small>"]
    end

    subgraph Bots["④ Bot processes · app/platforms · one subprocess per run"]
        direction LR
        NK["Naukri<br/><small>main.py</small>"]
        IH["Instahyre<br/><small>instahyre_bot.py</small>"]
        LI["LinkedIn<br/><small>linkedin_bot.py</small>"]
        YC["YC Work at a Startup<br/><small>yc_bot.py</small>"]
    end

    subgraph AILayer["⑤ AI · app/ai"]
        direction LR
        LLM["llm<br/><small>Groq client + response cache</small>"]
        AC["answer_cache<br/><small>remembered answers</small>"]
    end

    subgraph Storage["Local storage · data/ and .env"]
        direction LR
        ENV[(".env<br/>credentials · limits")]
        DOCS[("resume.txt<br/>*_prompt.txt")]
        RUNS[("mcp_runs/<br/>runs.json · *.log")]
        DB[("applications.db<br/>jobs · qa_log · email_logs")]
        JSON[("db.json<br/>answer cache")]
    end

    subgraph External["External services"]
        direction LR
        SITES["naukri.com · instahyre.com · linkedin.com · workatastartup.com"]
        GROQ["Groq API"]
        SMTP["SMTP server"]
    end

    UI -- "HTTP / JSON" --> DS
    AI -- "MCP tools" --> MCP
    DS --> Services
    MCP --> Services
    DS -- "tracker queries" --> DB

    BM -- "spawn · SIGTERM" --> Bots
    Bots -- "stdout" --> RUNS
    Bots -- "Playwright · real Chrome or Chromium" --> SITES
    Bots -- "applied · portal · failed" --> DB
    NK & LI -- "questionnaires" --> LLM
    YC -- "note to founders" --> LLM
    NK --> AC
    Bots -. "auto digest" .-> EM

    ST <--> ENV
    PF <--> DOCS
    LLM --> GROQ
    AC <--> JSON
    EM --> SMTP
```

**Key design points**

| Concern | Decision |
|---|---|
| Single control surface | Every setting, document and bot action is exposed by the dashboard API; the CLI scripts remain only as the processes the dashboard launches. |
| Configuration | `app/core/settings.py` is the one registry of tunables (type, default, limits, secret flag). It reads and writes `.env`, so the CLI, dashboard and MCP server always agree. Secrets are write-only from the browser. |
| Browser | `app/core/browser.py` is the only place a browser is launched. With `BROWSER=chrome` (default) each bot drives the **installed Google Chrome** through Playwright with a dedicated profile in `data/browser_profiles/chrome/<site>`, so sign-ins persist and sites see a genuine Chrome; your everyday Chrome profile is never used. `BROWSER=extension` runs the bot in your **everyday Chrome** through the AutoAI Bridge extension (`extension/`): the dashboard hosts a relay (`app/core/extension_relay.py`, `ws://127.0.0.1:8789`) that the extension joins (checked by its fixed extension ID) and the bot joins with a per-session token from `data/extension_bridge.json`; the extension runs the bot's commands with `chrome.debugger`, only in the tabs of its own AutoAI window and tabs those pages open. One run at a time; the dashboard must be running. `BROWSER=chromium` restores Playwright's bundled Chromium. |
| Process isolation | Each bot run is a separate Python subprocess with its own browser. A crash or hang in a bot never takes the dashboard down, and **Stop** can always kill it. |
| Run state | `data/mcp_runs/runs.json` + one log file per run, shared by the dashboard and MCP server, so status survives restarts. |
| Data | SQLite (`applications.db`) is the system of record for jobs, Q&A and email history. When `NEONDB` is set in `.env`, a Neon Postgres database takes over that role and also holds the answer cache (`answer_cache`) and the LLM response cache (`full_md5_llm_cache`); `scripts/migrate_to_neon.py` copies local data across and verifies it. |
| Safety | Dashboard binds to `127.0.0.1`; state-changing requests must be same-origin JSON. LinkedIn stops on any security checkpoint and enforces a daily Easy Apply cap. |

---

## 2. Code layout

```
.
├── dashboard.py            # start the dashboard  → app/dashboard/server.py
├── main.py                 # Naukri bot process    → app/platforms/naukri/runner.py
├── instahyre_bot.py        # Instahyre bot process → app/platforms/instahyre/runner.py
├── linkedin_bot.py         # LinkedIn bot process  → app/platforms/linkedin/runner.py
├── yc_bot.py               # YC bot process        → app/platforms/yc/runner.py
├── linkedin_posts_bot.py   # LinkedIn hiring posts → app/platforms/linkedin_posts/runner.py (email drafts)
├── mcp_server.py           # MCP server            → app/mcp/server.py
├── send_daily_email.py     # one-shot digest (cron-friendly)
└── app/
    ├── core/               # no business logic
    │   ├── paths.py        #   every file location
    │   ├── settings.py     #   typed settings registry backed by .env
    │   ├── browser.py      #   opens real Google Chrome (own profile per site) or bundled Chromium
    │   ├── console.py      #   UTF-8 stdout for Windows
    │   └── human.py        #   human-like delays, typing, mouse moves
    ├── ai/
    │   ├── llm.py          #   Groq client + SQLite response cache
    │   ├── answer.py       #   prompt → answer
    │   ├── answer_cache.py #   remembered questionnaire answers (data/db.json)
    │   └── embeddings.py   #   lazy sentence-transformer
    ├── database/
    │   ├── applications_db.py  # jobs / qa_log / email_logs, stats, calendar, CSV
    │   └── outreach_db.py      # outreach_emails: drafts written from LinkedIn hiring posts
    ├── services/           # used by both dashboard and MCP
    │   ├── bot_manager.py  #   subprocess lifecycle + logs
    │   ├── readiness.py    #   what each bot still needs
    │   ├── profile.py      #   resume & prompt documents
    │   └── email_digest.py #   HTML/CSV digest + SMTP
    ├── platforms/          # one package per job site
    │   ├── naukri/         #   runner · login · job_page · select_jobs · apply · questionnaire · report
    │   ├── instahyre/      #   runner · login · scraper
    │   ├── linkedin/       #   runner · config · login · click_* · fill_form · connect_hiring_team · safety · …
    │   ├── yc/             #   runner · login · jobs (page data + filters) · note · apply
    │   └── linkedin_posts/ #   runner · scraper (post search, emails) · writer (AI verdict + draft)
    ├── dashboard/
    │   ├── server.py       #   route table + JSON API + static files
    │   └── static/         #   index.html · app.js · control.js · settings.js · styles.css
    └── mcp/
        └── server.py       #   MCP tools/resources over the same services
```

Dependency direction is strictly downward: **interfaces → services → platforms/ai/database → core**.
Platforms never import the dashboard or MCP server.

---

## 3. Operating from the UI: starting a run

```mermaid
sequenceDiagram
    actor U as You
    participant UI as Dashboard UI
    participant API as Dashboard API
    participant RD as readiness
    participant BM as bot_manager
    participant BOT as Bot subprocess
    participant DB as applications.db

    U->>UI: Control Center → Start (max, dry run, easy only)
    UI->>API: POST /api/runs
    API->>RD: get_readiness()
    alt setup incomplete
        API-->>UI: 400 "Missing setup: …"
        UI-->>U: toast + "Set up" link → Settings
    else ready
        API->>BM: start_bot_run()
        BM->>BM: reload .env, write runs.json
        BM->>BOT: spawn python <bot>.py --max N [--dry-run] [--easy-only]
        API-->>UI: run_id
        loop every 2.5 s while running
            UI->>API: GET /api/runs, GET /api/runs/{id}?tail=400
            API->>BM: status + log tail
            BOT-->>BM: stdout → data/mcp_runs/{id}.log
        end
        BOT->>DB: upsert applied / portal / failed jobs
        BOT-->>BM: exit code
        UI-->>U: "Run finished" → stats refresh
    end
    opt Stop
        U->>UI: Stop
        UI->>API: POST /api/runs/{id}/stop
        API->>BM: SIGTERM process group → SIGKILL after 5 s
    end
```

Saving settings follows the same path: `PUT /api/settings` → `settings.update_settings()` validates
types/ranges, rewrites only the changed keys in `.env`, and the next run picks them up.

---

## 4. Bot flows

### 4.1 Naukri

```mermaid
flowchart TD
    A([Start]) --> B{Groq key & resume?}
    B -- no --> X([Exit with error])
    B -- yes --> C[Login with NAUKRI_EMAIL / PASSWORD]
    C --> D[Open Recommended Jobs]
    D --> E[Next tab: Applies → Handpicked → Profile → Preferences → You might like]
    E --> F[Scan job cards]
    F --> G{Card type?}
    G -- company site / walk-in / no checkbox --> H[(Save as Needs Portal / Walk-in)]
    G -- min experience above NAUKRI_MAX_EXPERIENCE_YEARS --> I[Skip]
    G -- quick apply --> J[Tick checkbox · up to 5]
    J --> K{Batch selected?}
    K -- no, try next tab --> E
    K -- no tabs left --> Z
    K -- yes --> L[Click bulk Apply]
    L --> M{Redirected or error toast?}
    M -- yes --> N[(Save batch as Needs Portal / Failed)]
    M -- no --> Q[Answer questionnaire — see 4.5]
    Q --> R[(Save batch as Applied)]
    N --> S{applied ≥ NAUKRI_MAX_APPS?}
    R --> S
    S -- no --> D
    S -- yes --> Z[Write JSON + Excel report · optional email digest]
    Z --> END([Done])
```

### 4.2 Instahyre

```mermaid
flowchart TD
    A([Start]) --> B[Login: credentials or manual sign-in in the browser]
    B --> C[Open Opportunities · capture API job metadata]
    C --> D[Open next unseen opportunity modal]
    D --> E[Scrape title, company, recruiter, LinkedIn, JD, skills, match]
    E --> F{Already applied in DB?}
    F -- yes --> D
    F -- no --> G{Dry run?}
    G -- yes --> H[(Save as Needs Portal for review)]
    G -- no --> I{Apply clicked?}
    I -- yes --> J[(Save as Applied)]
    I -- no --> K[(Save as Failed)]
    H & J & K --> L{cap reached or 3 empty rounds?}
    L -- no --> D
    L -- yes --> M([Summary · optional email digest])
```

### 4.3 LinkedIn

```mermaid
flowchart TD
    A([Start]) --> B[Persistent browser session · login if needed]
    B --> C[Open search page from LINKEDIN_JOB_LINK]
    C --> CP{Security checkpoint<br/>or daily-limit banner?}
    CP -- yes --> STOP([Stop immediately])
    CP -- no --> D[Next job card]
    D --> E{Already applied, tracked,<br/>or excluded title/company?}
    E -- yes --> D
    E -- no --> F[Read job · extract hiring team]
    F --> G{Apply button}
    G -- external --> H[(Save as Needs Portal + portal URL)]
    G -- Easy Apply --> I{Daily Easy Apply cap reached?}
    I -- yes --> J[(Save for tomorrow)]
    I -- no --> K{Dry run?}
    K -- yes --> L[(Save as Needs Portal)]
    K -- no --> M[Fill form with AI answers · submit]
    M -- submitted --> N[(Save as Applied)]
    N --> O{AUTO_CONNECT_HIRING_TEAM?}
    O -- yes --> P[Send connection notes]
    M -- failed --> Q[(Save as Failed)]
    H & J & L & O & P & Q --> R{cap reached?}
    R -- no --> D
    R -- yes --> S([Summary · optional email digest])
```

### 4.4 YC Work at a Startup

workatastartup.com is an Inertia.js app: each page carries its data as JSON in a `data-page` attribute.
The bot reads jobs from that JSON (fetched inside the signed-in tab, so it works in every browser mode)
rather than scraping visible text.

```mermaid
flowchart TD
    A([Start]) --> B{Signed in?<br/><small>/companies not redirected · nav.paths.logout set</small>}
    B -- no --> B2[Open YC sign-in in a new tab · you sign in · wait up to 10 min]
    B2 --> C
    B -- yes --> C[Open each URL in YC_COMPANIES_URLS · scroll · collect company slugs]
    C --> D[Next company: read its open jobs from page data]
    D --> E{Location · title · experience match?<br/><small>Bengaluru / Gurugram / Remote open to India</small>}
    E -- no --> D
    E -- yes --> F{Already applied / tracked?}
    F -- yes --> D
    F -- no --> G[Read the full job page · re-check filters]
    G --> H[Write note to founders<br/><small>Groq + resume, or your template</small>]
    H --> I{Dry run?}
    I -- yes --> J[(Save as Needs Portal + note)]
    I -- no --> K{Form is just message + send?}
    K -- yes --> L[Fill note · send · confirm] --> M[(Save as Applied)]
    K -- extra questions --> N[(Save as Needs Portal for you to finish)]
    L -- not confirmed --> O[(Save as Failed)]
    J & M & N & O --> P{cap or company budget reached?}
    P -- no --> D
    P -- yes --> Q([Summary · optional email digest])
```

Location rule: each " / " part of YC's location is one option. A city matches by whole word (Bengaluru/Bangalore,
Gurugram/Gurgaon). "Remote" counts when it is unrestricted or its region list names India (as a country, the
last item of an entry), Asia/APAC or worldwide — so "Remote (US)" and "Remote (Indianapolis, IN, US)" are skipped.

### 4.5 Answering a questionnaire question (Naukri)

```mermaid
flowchart LR
    Q[Read latest bot message] --> O[Collect options<br/>if not a text box]
    O --> K["key = question | sorted options"]
    K --> C{In answer_cache?}
    C -- yes --> A[Use remembered answer]
    C -- no --> L[Groq: system prompt + resume + options + question]
    L --> S[Save to data/db.json]
    S --> A
    A --> T{Text box?}
    T -- yes --> TY[Type answer]
    T -- no --> CL[Click matching option]
    TY & CL --> SV[Save → next question]
    A --> QA[(qa_log)]
```

---

## 5. Data model

```mermaid
erDiagram
    JOBS {
        int id PK
        text job_key UK "platform + id/url/title|company"
        text platform "naukri | instahyre | linkedin | yc | manual"
        text title
        text company
        text status "applied | external_portal | walkin | failed | ignored"
        text reason
        text url
        text external_url
        text recruiter_name
        text recruiter_linkedin
        text hiring_team "JSON list"
        text job_description
        text skills
        text match_score
        text notes
        text applied_at
        text first_seen_at
        text updated_at
    }
    QA_LOG {
        int id PK
        text question
        text options
        text answer
        text recorded_at
    }
    EMAIL_LOGS {
        int id PK
        text recipient
        text subject
        int applied_count
        int external_count
        text status
        text sent_at
    }
```

### Application status lifecycle

```mermaid
stateDiagram-v2
    [*] --> external_portal: company-site job / dry run / daily cap
    [*] --> walkin: walk-in listing
    [*] --> applied: bot submitted
    [*] --> failed: apply error
    external_portal --> applied: you apply on the portal and mark it
    failed --> applied: retried manually
    external_portal --> ignored
    walkin --> ignored
    failed --> ignored
    applied --> [*]
    ignored --> [*]
```

---

## 6. Dashboard API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/readiness` | Per-bot checklist of what is configured / missing |
| GET · PUT | `/api/settings` | Settings schema with current values (secrets masked) · save changes |
| GET | `/api/profile` | Resume, system prompt, question template |
| PUT | `/api/profile/{resume\|system_prompt\|human_prompt}` | Save a document |
| GET · POST | `/api/runs` | Bot capabilities + recent runs · start a run |
| GET | `/api/runs/{id}?tail=N` | Run status + last N log lines |
| POST | `/api/runs/{id}/stop` | Stop a run |
| GET | `/api/stats`, `/api/jobs`, `/api/calendar`, `/api/calendar/day`, `/api/qa` | Tracker data (`?platform=`) |
| POST · PATCH · DELETE | `/api/jobs`, `/api/jobs/{id}` | Add / edit / remove a tracked job |
| GET | `/api/jobs/export.csv` | CSV export (current filters or `scope=digest`) |
| GET · POST | `/api/email/config`, `/api/email/preview`, `/api/email/logs`, `/api/email/send` | Digest preview / send |
| POST | `/api/reports/import` | Import legacy JSON run reports |

The MCP server exposes the same capabilities as tools (`start_naukri_apply`, `start_instahyre_apply`,
`start_linkedin_apply`, `start_yc_apply`, `get_bot_status`, `stop_bot_run`, `list_applications`, `send_email_digest`, …);
see [MCP_SETUP.md](../MCP_SETUP.md).
