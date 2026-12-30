/* Control Center: start, monitor and stop bot runs.
   Depends on helpers defined in app.js (api, escapeHtml, showToast, setActiveView). */

const BOT_INFO = {
  naukri: {
    blurb: "Quick-applies to recommended jobs in batches of 5 and answers recruiter questionnaires with AI.",
    liveWarning: "This submits real applications on Naukri.",
  },
  instahyre: {
    blurb: "Opens each opportunity, captures recruiter, LinkedIn and JD, then applies (or just saves in dry run).",
    liveWarning: "This submits real applications on Instahyre.",
  },
  linkedin: {
    blurb: "Easy Apply with AI-filled forms, and curates company-site jobs with hiring-team contacts.",
    liveWarning: "This submits real Easy Apply applications on LinkedIn.",
  },
  linkedin_posts: {
    blurb: "Searches LinkedIn posts where people say they're hiring, picks out the email to apply to, and drafts a subject and message from your resume. Nothing is sent: review drafts in Post Outreach and open them in Gmail.",
    maxLabel: "Max posts to draft",
    noConfirm: true,
  },
  yc: {
    blurb: "Scans YC startups on Work at a Startup, keeps Bengaluru, Gurugram and India-friendly remote roles, and applies with a short AI-written note to the founders. Sign in once in the bot's window.",
    liveWarning: "This sends real applications (with a note to the founders) on Work at a Startup. Jobs with extra questions are saved for you to finish.",
  },
};

const SETTINGS_SECTION_BY_HINT = {
  Browser: "browser",
  "AI engine": "ai",
  Naukri: "naukri",
  Instahyre: "instahyre",
  LinkedIn: "linkedin",
  "YC Work at a Startup": "yc",
  "LinkedIn hiring posts": "outreach",
  Profile: "profile",
  "Email digest": "email",
};

const control = {
  platforms: {},
  runs: [],
  readiness: null,
  selectedRunId: "",
  options: {
    naukri: { max: "", dry_run: false, easy_only: false },
    instahyre: { max: "", dry_run: true, easy_only: false },
    linkedin: { max: "", dry_run: true, easy_only: false },
    linkedin_posts: { max: "", dry_run: false, easy_only: false },
    yc: { max: "", dry_run: true, easy_only: false },
  },
  pollTimer: null,
  busy: new Set(),
};

function activeRuns() {
  return control.runs.filter((r) => r.status === "running");
}

function runForPlatform(platform) {
  return control.runs.find((r) => r.platform === platform && r.status === "running") || null;
}

function parseLocalTimestamp(raw) {
  if (!raw) return null;
  const d = new Date(String(raw).replace(" ", "T"));
  return Number.isNaN(d.getTime()) ? null : d;
}

function formatElapsed(startRaw, endRaw) {
  const start = parseLocalTimestamp(startRaw);
  if (!start) return "";
  const end = parseLocalTimestamp(endRaw) || new Date();
  const secs = Math.max(0, Math.round((end - start) / 1000));
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins}m ${secs % 60}s`;
  return `${Math.floor(mins / 60)}h ${mins % 60}m`;
}

const RUN_STATUS_LABEL = {
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  stopped: "Stopped",
};

function runStatusHtml(status) {
  const s = status || "stopped";
  return `<span class="run-status run-${escapeHtml(s)}">${escapeHtml(RUN_STATUS_LABEL[s] || s)}</span>`;
}

function settingsLinkFromHint(hint) {
  const match = /Settings\s*→\s*(.+)$/.exec(hint || "");
  const section = match ? SETTINGS_SECTION_BY_HINT[match[1].trim()] : "";
  return section
    ? `<button type="button" class="inline-link" data-goto-settings="${section}">Set up</button>`
    : "";
}

function renderChecklist(platform) {
  const info = control.readiness ? control.readiness[platform] : null;
  if (!info) return "";
  return `<ul class="check-list">${info.checks
    .map((c) => {
      const cls = c.ok ? "ok" : c.required ? "missing" : "optional";
      const mark = c.ok ? "✓" : c.required ? "✕" : "○";
      const hint = !c.ok && c.hint && !c.hint.startsWith("Settings") ? `<span class="check-hint">${escapeHtml(c.hint)}</span>` : "";
      return `<li class="check-${cls}"><span class="check-mark" aria-hidden="true">${mark}</span><span>${escapeHtml(c.label)}${hint}</span>${c.ok ? "" : settingsLinkFromHint(c.hint)}</li>`;
    })
    .join("")}</ul>`;
}

function renderBotCards() {
  const grid = document.getElementById("botGrid");
  const keys = Object.keys(control.platforms);
  if (!keys.length) {
    grid.innerHTML = `<p class="muted">No bots available.</p>`;
    return;
  }
  grid.innerHTML = keys
    .map((key) => {
      const spec = control.platforms[key];
      const opts = control.options[key] || (control.options[key] = { max: "", dry_run: false, easy_only: false });
      const running = runForPlatform(key);
      const ready = control.readiness ? control.readiness[key]?.ready : true;
      const busy = control.busy.has(key);

      const stateHtml = running
        ? `<span class="bot-state state-running"><i class="pulse-dot"></i>Running · ${escapeHtml(formatElapsed(running.started_at))}</span>`
        : ready
          ? `<span class="bot-state state-ready">Ready</span>`
          : `<span class="bot-state state-setup">Needs setup</span>`;

      const dryRun = spec.supports_dry_run
        ? `<label class="checkbox-row checkbox-compact"><input type="checkbox" data-opt="dry_run" ${opts.dry_run ? "checked" : ""} ${running ? "disabled" : ""} /><span>Dry run — save jobs, don't apply</span></label>`
        : "";
      const easyOnly = spec.supports_easy_only
        ? `<label class="checkbox-row checkbox-compact"><input type="checkbox" data-opt="easy_only" ${opts.easy_only ? "checked" : ""} ${running ? "disabled" : ""} /><span>Easy Apply jobs only</span></label>`
        : "";

      const action = running
        ? `<button class="btn btn-secondary btn-sm" data-action="stop" data-run="${escapeHtml(running.run_id)}" ${busy ? "disabled" : ""}>${busy ? "Stopping…" : "Stop"}</button>
           <button class="btn btn-text-sm" data-action="view" data-run="${escapeHtml(running.run_id)}">View log</button>`
        : `<button class="btn btn-primary btn-sm" data-action="start" ${!ready || busy ? "disabled" : ""}>${busy ? "Starting…" : opts.dry_run ? "Start dry run" : "Start"}</button>
           ${ready ? "" : `<button class="btn btn-text-sm" data-goto-settings="${escapeHtml(key)}">Finish setup</button>`}`;

      return `
        <article class="bot-card ${running ? "is-running" : ""}" data-platform="${escapeHtml(key)}">
          <header class="bot-card-head">
            <h3><i class="spine-tick tick-${escapeHtml(key)}"></i>${escapeHtml(spec.label)}</h3>
            ${stateHtml}
          </header>
          <p class="bot-blurb">${escapeHtml(BOT_INFO[key]?.blurb || "")}</p>
          ${renderChecklist(key)}
          <div class="bot-options">
            <div class="form-group">
              <label for="max-${escapeHtml(key)}">${escapeHtml(BOT_INFO[key]?.maxLabel || "Max applications")}</label>
              <input type="number" id="max-${escapeHtml(key)}" data-opt="max" min="1" max="${spec.max_cap}" placeholder="Default from settings" value="${escapeHtml(opts.max)}" ${running ? "disabled" : ""} />
            </div>
            ${dryRun}${easyOnly}
          </div>
          <footer class="bot-card-foot">${action}</footer>
        </article>`;
    })
    .join("");
}

function renderRunsList() {
  const list = document.getElementById("runsList");
  if (!control.runs.length) {
    list.innerHTML = `<li class="muted empty-line">No runs yet. Start a bot above.</li>`;
    return;
  }
  list.innerHTML = control.runs
    .map((r) => {
      const label = control.platforms[r.platform]?.label || r.platform;
      const mode = r.mode === "dry_run" ? "Dry run" : "Live";
      const selected = r.run_id === control.selectedRunId ? "selected" : "";
      return `
        <li>
          <button class="run-item ${selected}" data-run="${escapeHtml(r.run_id)}">
            <span class="run-item-top"><strong>${escapeHtml(label)}</strong>${runStatusHtml(r.status)}</span>
            <span class="run-item-meta">${escapeHtml(mode)} · ${escapeHtml(formatFriendlyDateTime(r.started_at))} · ${escapeHtml(formatElapsed(r.started_at, r.finished_at))}</span>
          </button>
        </li>`;
    })
    .join("");
}

function logLineClass(line) {
  if (/❌|error|traceback|exception/i.test(line)) return "log-err";
  if (/⚠️|warning|skipp/i.test(line)) return "log-warn";
  if (/✅|🎉|applied \(|selected job/i.test(line)) return "log-ok";
  return "";
}

async function loadRunLog() {
  const out = document.getElementById("consoleOutput");
  const title = document.getElementById("consoleTitle");
  const statusEl = document.getElementById("consoleStatus");
  const stopBtn = document.getElementById("consoleStopBtn");
  if (!control.selectedRunId) {
    title.textContent = "Live log";
    statusEl.innerHTML = "";
    stopBtn.classList.add("hidden");
    out.textContent = "Select a run to see its log.";
    return;
  }
  try {
    const run = await api(`/api/runs/${encodeURIComponent(control.selectedRunId)}?tail=400`);
    const label = control.platforms[run.platform]?.label || run.platform;
    title.textContent = `${label} · ${run.mode === "dry_run" ? "dry run" : "live"} · ${run.run_id}`;
    statusEl.innerHTML = runStatusHtml(run.status);
    stopBtn.classList.toggle("hidden", run.status !== "running");
    stopBtn.dataset.run = run.run_id;

    const lines = run.recent_logs || [];
    const atBottom = out.scrollTop + out.clientHeight >= out.scrollHeight - 24;
    out.innerHTML = lines.length
      ? lines.map((l) => `<span class="${logLineClass(l)}">${escapeHtml(l)}</span>`).join("\n")
      : `<span class="muted">${run.status === "running" ? "Waiting for output… (the first launch can take a minute)" : "No output was captured."}</span>`;
    if (document.getElementById("consoleFollow").checked || atBottom) {
      out.scrollTop = out.scrollHeight;
    }
  } catch (err) {
    out.textContent = `Could not load log: ${err.message}`;
  }
}

function updateRunIndicator() {
  const running = activeRuns();
  const indicator = document.getElementById("runIndicator");
  const tabCount = document.getElementById("viewTabRunCount");
  indicator.classList.toggle("hidden", running.length === 0);
  tabCount.classList.toggle("hidden", running.length === 0);
  tabCount.textContent = running.length;
  if (running.length) {
    const names = running.map((r) => control.platforms[r.platform]?.label || r.platform);
    document.getElementById("runIndicatorText").textContent = `${names.join(", ")} running`;
  }
}

async function loadControl({ includeReadiness = true } = {}) {
  const [runsData, readiness] = await Promise.all([
    api("/api/runs"),
    includeReadiness || !control.readiness ? api("/api/readiness") : Promise.resolve(control.readiness),
  ]);
  const wasRunning = new Set(activeRuns().map((r) => r.run_id));
  control.platforms = runsData.platforms || {};
  control.runs = runsData.runs || [];
  control.readiness = readiness;

  // A run just finished: refresh tracker numbers so new applications show up.
  const finished = [...wasRunning].filter((id) => !runForPlatformId(id));
  if (finished.length && typeof loadStats === "function") {
    loadStats().catch(() => {});
    if (typeof refreshOutreachCount === "function") refreshOutreachCount();
    showToast("A bot run finished. Applications updated.");
  }

  if (!control.selectedRunId && control.runs.length) {
    control.selectedRunId = (activeRuns()[0] || control.runs[0]).run_id;
  }
  updateRunIndicator();
  if (state.view === "control") {
    // Don't re-render cards under the user's cursor while they edit an option.
    if (!document.getElementById("botGrid").contains(document.activeElement)) renderBotCards();
    renderRunsList();
    await loadRunLog();
  }
  scheduleRunPolling();
}

function runForPlatformId(runId) {
  return control.runs.find((r) => r.run_id === runId && r.status === "running");
}

function scheduleRunPolling() {
  clearTimeout(control.pollTimer);
  const delay = activeRuns().length ? 2500 : 20000;
  control.pollTimer = setTimeout(() => {
    loadControl({ includeReadiness: state.view === "control" && !activeRuns().length }).catch(() => scheduleRunPolling());
  }, delay);
}

async function startBot(platform) {
  const spec = control.platforms[platform];
  const opts = control.options[platform];
  const live = !(spec.supports_dry_run && opts.dry_run);
  if (live && !BOT_INFO[platform]?.noConfirm && !window.confirm(`Start a live ${spec.label} run?\n\n${BOT_INFO[platform]?.liveWarning || ""}`)) return;

  control.busy.add(platform);
  renderBotCards();
  try {
    const res = await api("/api/runs", {
      method: "POST",
      body: JSON.stringify({
        platform,
        max_applications: opts.max === "" ? null : Number(opts.max),
        dry_run: Boolean(opts.dry_run),
        easy_only: Boolean(opts.easy_only),
      }),
    });
    control.selectedRunId = res.run.run_id;
    showToast(`${spec.label} bot started. A browser window will open.`);
  } catch (err) {
    showToast(err.message);
  } finally {
    control.busy.delete(platform);
    await loadControl({ includeReadiness: false });
  }
}

async function stopRun(runId) {
  const run = control.runs.find((r) => r.run_id === runId);
  if (run) control.busy.add(run.platform);
  renderBotCards();
  try {
    await api(`/api/runs/${encodeURIComponent(runId)}/stop`, { method: "POST", body: "{}" });
    showToast("Run stopped.");
  } catch (err) {
    showToast(err.message);
  } finally {
    if (run) control.busy.delete(run.platform);
    await loadControl({ includeReadiness: false });
  }
}

function bindControlEvents() {
  const grid = document.getElementById("botGrid");

  grid.addEventListener("input", (e) => {
    const card = e.target.closest(".bot-card");
    const opt = e.target.dataset.opt;
    if (!card || !opt) return;
    const opts = control.options[card.dataset.platform];
    opts[opt] = e.target.type === "checkbox" ? e.target.checked : e.target.value;
    if (opt === "dry_run") renderBotCards();
  });

  grid.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const card = btn.closest(".bot-card");
    if (btn.dataset.action === "start") startBot(card.dataset.platform);
    if (btn.dataset.action === "stop") stopRun(btn.dataset.run);
    if (btn.dataset.action === "view") {
      control.selectedRunId = btn.dataset.run;
      renderRunsList();
      loadRunLog();
      document.querySelector(".console-layout").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  document.getElementById("runsList").addEventListener("click", (e) => {
    const item = e.target.closest(".run-item");
    if (!item) return;
    control.selectedRunId = item.dataset.run;
    renderRunsList();
    loadRunLog();
  });

  document.getElementById("consoleStopBtn").addEventListener("click", (e) => stopRun(e.currentTarget.dataset.run));
  document.getElementById("refreshRunsBtn").addEventListener("click", () => loadControl().catch((err) => showToast(err.message)));
  document.getElementById("runIndicator").addEventListener("click", () => setActiveView("control"));

  // "Set up" links anywhere on the page jump to the matching Settings section.
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-goto-settings]");
    if (!link) return;
    e.preventDefault();
    openSettingsSection(link.dataset.gotoSettings);
  });
}
