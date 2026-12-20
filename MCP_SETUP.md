# AutoAI Job Tracker — MCP Server Setup (Claude & ChatGPT)

Control your Naukri, Instahyre & LinkedIn apply bots, inspect applications, update portal statuses, view calendar funnels, export CSVs, and send email digests directly from **Claude** or **ChatGPT**.

Entry point: `mcp_server.py` (supports `stdio`, `streamable-http`, and `sse`).

---

## 1. Install Dependency

```bash
cd /Users/harshdotcom/Downloads/Projects/01_Naukari_Bot/naukriAuto.Ai
uv pip install --python .venv/bin/python "mcp>=2.0.0"
```

---

## 2. Connect to Claude Desktop (`stdio`)

Edit `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) and add:

```json
{
  "mcpServers": {
    "autoai-job-tracker": {
      "command": "/Users/harshdotcom/Downloads/Projects/01_Naukari_Bot/naukriAuto.Ai/.venv/bin/python",
      "args": [
        "/Users/harshdotcom/Downloads/Projects/01_Naukari_Bot/naukriAuto.Ai/mcp_server.py"
      ]
    }
  }
}
```

Restart Claude Desktop. You will see all AutoAI tools and resources (`autoai://stats`, `autoai://resume`).

---

## 3. Connect to Claude Code (`stdio`)

```bash
claude mcp add autoai-job-tracker -- \
  /Users/harshdotcom/Downloads/Projects/01_Naukari_Bot/naukriAuto.Ai/.venv/bin/python \
  /Users/harshdotcom/Downloads/Projects/01_Naukari_Bot/naukriAuto.Ai/mcp_server.py
```

---

## 4. Connect to ChatGPT (`streamable-http`)

ChatGPT requires a reachable HTTPS MCP endpoint (`streamable-http`).

1. Set a strong secret in `.env`:
   ```env
   MCP_AUTH_TOKEN="replace-with-a-random-secret"
   ```
2. Start the MCP server locally:
   ```bash
   .venv/bin/python mcp_server.py --transport streamable-http --host 127.0.0.1 --port 8788
   ```
   - MCP endpoint: `http://127.0.0.1:8788/mcp`
   - Health check: `http://127.0.0.1:8788/health`
3. Expose it over HTTPS with a tunnel (e.g., Cloudflare Tunnel or ngrok):
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8788
   ```
4. In ChatGPT (**Settings → Connectors / Apps → Create custom MCP connector**):
   - Server URL: `https://<your-tunnel-domain>/mcp`
   - Authentication: Bearer token matching `MCP_AUTH_TOKEN`

---

## Available Tools

### Bot Control (Runs safely in background with logs under `data/mcp_runs/`)
- `get_integrations_status` — Check credentials & prerequisites (booleans only, never leaks secrets)
- `start_naukri_apply` — Launch Naukri auto-apply bot (`main.py`, optional `max_applications`)
- `start_instahyre_apply` — Launch Instahyre bot (`dry_run=True` by default for safety)
- `start_linkedin_apply` — Launch LinkedIn bot (`dry_run=True` by default; `easy_only` optional)
- `get_bot_status` — Inspect active/recent runs and tail live logs
- `stop_bot_run` — Gracefully terminate a running bot by `run_id`

### Read & Search
- `get_dashboard_stats` — Overall & per-platform KPI counts
- `list_applications` — Filter by status, platform, search text, or date
- `get_application_details` — Full single job record (incl. full JD & recruiter links)
- `get_calendar_funnel` — Monthly summary or single-day funnel breakdown
- `list_qa_history` — Search saved questionnaire Q&A answers

### Manage Applications
- `add_application` — Create/upsert a job entry
- `update_application` — Update status (e.g. mark portal job `applied`), notes, links, or recruiter info
- `delete_application` — Remove a job by `job_id`
- `sync_legacy_reports` — Import JSON reports from `data/reports/`

### Email Digest & Export
- `preview_daily_digest` — Preview subject, counts, and plain-text digest
- `send_email_digest` — Send or dry-run digest email with optional CSV (`dry_run=True` by default)
- `export_applications_csv` — Save filtered or digest CSV under `data/exports/`

### Resources
- `autoai://stats` — Current summary JSON
- `autoai://resume` — Read-only `data/resume.txt`
