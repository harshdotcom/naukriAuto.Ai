const state = {
  platform: "all",
  view: "jobs",
  filter: "all",
  search: "",
  date: "",
  qaSearch: "",
  stats: null,
  jobs: [],
  qaRows: [],
  dayJobsCache: [],
  calMonth: "",
  calSelectedDate: "",
  currentJdText: "",
};

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const SHORT_MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

const STATUS_LABELS = {
  applied: "Applied",
  external_portal: "Needs Portal",
  walkin: "Walk-in",
  failed: "Failed",
  ignored: "Ignored",
};

const PLATFORM_LABELS = {
  naukri: "Naukri",
  instahyre: "Instahyre",
  linkedin: "LinkedIn",
  yc: "YC Startups",
  manual: "Manual",
};

const BOILERPLATE_REASONS = new Set([
  "apply on company website (external portal)",
  "external portal",
]);

function localToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function localYesterday() {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function formatFriendlyDateTime(raw) {
  if (!raw) return "—";
  const str = String(raw).trim();
  const datePart = str.slice(0, 10);
  const timePart = str.slice(11, 16);
  const m = datePart.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return str.slice(0, 16);

  const year = Number(m[1]);
  const monthIdx = Number(m[2]) - 1;
  const day = Number(m[3]);
  const nowYear = new Date().getFullYear();

  if (datePart === localToday()) {
    return timePart ? `Today, ${timePart}` : "Today";
  }
  if (datePart === localYesterday()) {
    return timePart ? `Yesterday, ${timePart}` : "Yesterday";
  }
  const short = `${day} ${SHORT_MONTHS[monthIdx] || m[2]}`;
  return year !== nowYear ? `${short} ${year}` : short;
}

function formatShortDate(raw) {
  if (!raw) return "";
  const datePart = String(raw).trim().slice(0, 10);
  const m = datePart.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return datePart;
  if (datePart === localToday()) return "today";
  if (datePart === localYesterday()) return "yesterday";
  return `${Number(m[3])} ${SHORT_MONTHS[Number(m[2]) - 1] || m[2]}`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function safeUrl(url) {
  if (!url) return "";
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.toString() : "";
  } catch {
    return "";
  }
}

let toastTimer = null;
function showToast(message) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add("hidden"), 3200);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function platformBadgeHtml(platform) {
  const p = (platform || "naukri").toLowerCase();
  const label = PLATFORM_LABELS[p] || p;
  return `<span class="plat-pill plat-${escapeHtml(p)}">${escapeHtml(label)}</span>`;
}

function setCountEl(id, value, accentWhenPositive = false) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = value;
  el.classList.toggle("count-zero", value === 0);
  if (accentWhenPositive) {
    el.classList.toggle("count-accent", value > 0);
  }
}

function updateFilterUi() {
  const hasFilters = Boolean(state.search.trim() || state.date || state.filter !== "all");
  const clearBtn = document.getElementById("clearFiltersBtn");
  if (clearBtn) clearBtn.classList.toggle("hidden", !hasFilters);

  const searchBox = document.getElementById("searchBox");
  if (searchBox) searchBox.classList.toggle("has-value", Boolean(state.search));

  document.querySelectorAll(".status-chip").forEach((chip) => {
    chip.classList.toggle("active", chip.dataset.filter === state.filter);
  });
}

function updateResultsCount() {
  const label = document.getElementById("resultsCountLabel");
  if (!label) return;
  const shown = state.jobs.length;
  const totalForSource = state.stats ? state.stats.total : shown;
  const isFiltered = Boolean(state.search.trim() || state.date || state.filter !== "all");

  if (isFiltered && totalForSource !== shown) {
    label.textContent = `Showing ${shown} of ${totalForSource}`;
  } else {
    label.textContent = `${shown} ${shown === 1 ? "job" : "jobs"}`;
  }
}

async function loadIntegrations() {
  try {
    const integ = await api("/api/integrations");
    const items = [
      { label: "Naukri", ok: integ.naukri_configured, section: "naukri" },
      { label: "Instahyre", ok: integ.instahyre_configured, section: "instahyre" },
      { label: "LinkedIn", ok: integ.linkedin_configured, section: "linkedin" },
      { label: "YC", ok: integ.yc_configured, section: "yc" },
      { label: "Email", ok: integ.email_configured, section: "email" },
    ];
    document.getElementById("integrationDots").innerHTML = items
      .map(
        (i) =>
          `<button type="button" class="integ-pill" data-goto-settings="${i.section}" title="${i.ok ? "Configured — open settings" : "Not configured — click to set up"}"><i class="dot ${i.ok ? "dot-green" : "dot-amber"}"></i>${escapeHtml(i.label)}</button>`
      )
      .join("");
  } catch {
    // Non-blocking
  }
}

function renderOverviewSummary(stats) {
  const total = stats.total || 0;
  const applied = stats.applied || 0;
  const pending = stats.pending_portal || 0;
  const failed = stats.failed || 0;
  const pct = total > 0 ? Math.round((applied / total) * 100) : 0;

  const summaryEl = document.getElementById("overviewSummary");
  if (summaryEl) {
    if (total === 0) {
      summaryEl.textContent = "No applications tracked yet. Add a job or sync your latest reports to get started.";
    } else {
      const sourceLabel =
        state.platform === "all"
          ? "across Naukri, Instahyre, LinkedIn, and YC"
          : `on ${PLATFORM_LABELS[state.platform] || state.platform}`;
      const parts = [
        `<strong>${total}</strong> ${total === 1 ? "job" : "jobs"} tracked ${sourceLabel}`,
        `<strong>${applied}</strong> applied`,
      ];
      if (pending > 0) parts.push(`<strong>${pending}</strong> waiting on company portals`);
      if (failed > 0) parts.push(`<strong>${failed}</strong> failed`);
      summaryEl.innerHTML = `${parts[0]} — ${parts.slice(1).join(", ")}.`;
    }
  }

  const bar = document.getElementById("overviewProgressBar");
  const barLabel = document.getElementById("overviewProgressLabel");
  if (bar) bar.style.width = `${pct}%`;
  if (barLabel) barLabel.textContent = `${pct}% applied`;

  const lastDigestEl = document.getElementById("lastDigestMeta");
  const lastDigestSep = document.getElementById("lastDigestSep");
  if (lastDigestEl && lastDigestSep) {
    if (stats.last_email && stats.last_email.sent_at) {
      lastDigestEl.textContent = `Last digest sent ${formatShortDate(stats.last_email.sent_at)}`;
      lastDigestSep.classList.remove("hidden");
    } else {
      lastDigestEl.textContent = "";
      lastDigestSep.classList.add("hidden");
    }
  }
}

async function loadStats() {
  const stats = await api(`/api/stats?platform=${encodeURIComponent(state.platform)}`);
  state.stats = stats;

  renderOverviewSummary(stats);

  // Ledger values
  document.getElementById("statApplied").textContent = stats.applied;
  document.getElementById("statAppliedToday").textContent = `${stats.applied_today} today`;

  const pendingEl = document.getElementById("statPendingPortal");
  pendingEl.textContent = stats.pending_portal;
  pendingEl.classList.toggle("is-pending", stats.pending_portal > 0);
  pendingEl.classList.toggle("is-zero", stats.pending_portal === 0);
  document.getElementById("statPortalBreakdown").textContent =
    stats.walkin > 0 ? `${stats.external_portal} external · ${stats.walkin} walk-in` : `${stats.external_portal} external`;

  const failedEl = document.getElementById("statFailed");
  failedEl.textContent = stats.failed;
  failedEl.classList.toggle("is-failed", stats.failed > 0);
  failedEl.classList.toggle("is-zero", stats.failed === 0);

  document.getElementById("statQa").textContent = stats.qa_count;
  const sent = stats.email_sent_count || 0;
  document.getElementById("statEmailCount").textContent = `${sent} ${sent === 1 ? "digest" : "digests"} sent`;

  // Primary view tab counts
  setCountEl("viewTabJobsCount", stats.total);
  setCountEl("viewTabQaCount", stats.qa_count);

  // Status filter counts
  setCountEl("badgeAll", stats.total);
  setCountEl("badgePortal", stats.pending_portal, false);
  setCountEl("badgeApplied", stats.applied);
  setCountEl("badgeFailed", stats.failed, true);
  setCountEl("badgeIgnored", stats.ignored);

  // Source totals
  const totals = stats.platform_totals || {};
  const grandTotal = (totals.naukri || 0) + (totals.instahyre || 0) + (totals.linkedin || 0) + (totals.yc || 0) + (totals.manual || 0);
  setCountEl("platCountAll", grandTotal);
  setCountEl("platCountNaukri", totals.naukri || 0);
  setCountEl("platCountInstahyre", totals.instahyre || 0);
  setCountEl("platCountLinkedin", totals.linkedin || 0);
  setCountEl("platCountYc", totals.yc || 0);

  updateResultsCount();
}

async function loadJobs() {
  const params = new URLSearchParams();
  params.set("platform", state.platform);
  if (state.filter) params.set("status", state.filter);
  if (state.search.trim()) params.set("search", state.search.trim());
  if (state.date) params.set("date", state.date);

  const data = await api(`/api/jobs?${params.toString()}`);
  state.jobs = data.jobs || [];
  updateFilterUi();
  updateResultsCount();
  renderJobs();
}

function cleanReason(job) {
  const raw = (job.reason || "").trim();
  if (!raw) return "";
  if (job.status === "external_portal" && BOILERPLATE_REASONS.has(raw.toLowerCase())) {
    return "";
  }
  return raw;
}

function renderJobs() {
  const tbody = document.getElementById("jobsTableBody");
  if (!state.jobs.length) {
    const filtered = Boolean(state.search.trim() || state.date || state.filter !== "all");
    tbody.innerHTML = filtered
      ? `<tr><td colspan="4" class="empty">No matching jobs found. Try clearing your search or switching filters.</td></tr>`
      : `<tr><td colspan="4" class="empty">No applications tracked yet. Click <strong>+ Add Job</strong> or <strong>Sync</strong> to import reports.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.jobs
    .map((job) => {
      const extUrl = safeUrl(job.external_url);
      const jobUrl = safeUrl(job.url);
      const liUrl = safeUrl(job.recruiter_linkedin);
      const hasJd = Boolean((job.job_description || "").trim() || (job.skills || "").trim());
      const isPending = job.status === "external_portal" || job.status === "walkin" || job.status === "failed";

      const submeta = [];
      if (job.location) submeta.push(`<span>${escapeHtml(job.location)}</span>`);
      if (job.experience) submeta.push(`<span>${escapeHtml(job.experience)}</span>`);
      if (job.match_score) submeta.push(`<span class="match-pill">Match: ${escapeHtml(job.match_score)}</span>`);
      const team = parseHiringTeam(job);
      if (team.length) {
        const first = team[0];
        const recText = first.role
          ? `${escapeHtml(first.name)} (${escapeHtml(first.role)})`
          : escapeHtml(first.name);
        const liPart = first.profile_url
          ? ` · <a class="inline-link" href="${escapeHtml(first.profile_url)}" target="_blank" rel="noopener noreferrer">LinkedIn ↗</a>`
          : "";
        const morePart =
          team.length > 1
            ? ` · <button type="button" class="inline-team-btn" data-action="jd" data-id="${job.id}">+${team.length - 1} more (Referral DM)</button>`
            : ` · <button type="button" class="inline-team-btn" data-action="jd" data-id="${job.id}">Referral DM</button>`;
        submeta.push(`<span>Contact: ${recText}${liPart}${morePart}</span>`);
      }

      const noteParts = [];
      const meaningfulReason = cleanReason(job);
      if (meaningfulReason) noteParts.push(meaningfulReason);
      if (job.notes) noteParts.push(`Note: ${job.notes}`);

      const statusLabel = STATUS_LABELS[job.status] || job.status;
      const rawUpdated = job.applied_at || job.updated_at || "";
      const friendlyDate = formatFriendlyDateTime(rawUpdated);

      const actions = [];
      if (extUrl) {
        actions.push(`<a class="btn btn-sm ${isPending ? "btn-link-portal" : "btn-link-naukri"}" href="${escapeHtml(extUrl)}" target="_blank" rel="noopener noreferrer">Portal ↗</a>`);
      } else if (jobUrl) {
        actions.push(`<a class="btn btn-sm ${isPending ? "btn-link-portal" : "btn-link-naukri"}" href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener noreferrer">${isPending ? "Open ↗" : "Listing ↗"}</a>`);
      }
      if (hasJd) {
        actions.push(`<button type="button" class="btn btn-sm btn-link-jd" data-action="jd" data-id="${job.id}">JD</button>`);
      }
      if (job.status === "applied") {
        actions.push(`<button type="button" class="btn btn-sm btn-ghost" data-action="status" data-id="${job.id}" data-status="external_portal">Reopen</button>`);
      } else {
        actions.push(`<button type="button" class="btn btn-sm btn-secondary" data-action="status" data-id="${job.id}" data-status="applied">Mark Applied</button>`);
      }
      actions.push(`<button type="button" class="btn btn-sm btn-ghost" data-action="edit" data-id="${job.id}">Edit</button>`);
      actions.push(`<button type="button" class="btn-icon-del" data-action="delete" data-id="${job.id}" aria-label="Delete job" title="Delete job">×</button>`);

      return `
        <tr>
          <td>
            <div class="job-head-line">
              <span class="job-company">${escapeHtml(job.company)}</span>
              ${platformBadgeHtml(job.platform)}
            </div>
            <div class="job-title">${escapeHtml(job.title)}</div>
            ${submeta.length ? `<div class="job-submeta">${submeta.join(" · ")}</div>` : ""}
            ${noteParts.length ? `<div class="job-note">${escapeHtml(noteParts.join(" · "))}</div>` : ""}
          </td>
          <td><span class="status-pill status-${escapeHtml(job.status)}">${escapeHtml(statusLabel)}</span></td>
          <td><span class="time-cell" title="${escapeHtml(rawUpdated)}">${escapeHtml(friendlyDate)}</span></td>
          <td class="align-right"><div class="row-actions">${actions.join("")}</div></td>
        </tr>
      `;
    })
    .join("");
}

function parseHiringTeam(job) {
  let list = [];
  if (job && job.hiring_team) {
    if (Array.isArray(job.hiring_team)) {
      list = job.hiring_team;
    } else if (typeof job.hiring_team === "string" && job.hiring_team.trim().startsWith("[")) {
      try {
        list = JSON.parse(job.hiring_team);
      } catch {
        list = [];
      }
    }
  }
  const normalized = list
    .filter((m) => m && (m.name || m.profile_url))
    .map((m) => ({
      name: (m.name || "Hiring Contact").trim(),
      role: (m.role || "").trim(),
      profile_url: safeUrl(m.profile_url || m.linkedin_url || m.url || ""),
    }));
  if (!normalized.length && job && (job.recruiter_name || job.recruiter_linkedin)) {
    normalized.push({
      name: (job.recruiter_name || "Hiring Contact").trim(),
      role: (job.recruiter_role || "").trim(),
      profile_url: safeUrl(job.recruiter_linkedin || ""),
    });
  }
  return normalized;
}

function buildReferralMessage(memberName, job) {
  const first = (memberName || "").split(/\s+/)[0] || "there";
  const role = job.title || "this role";
  const company = job.company || "your team";
  const link = safeUrl(job.external_url) || safeUrl(job.url) || "";
  const linkPart = link ? ` (${link})` : "";
  return `Hi ${first}, I came across the ${role} role at ${company}${linkPart} and my experience aligns closely with the requirements. Would you be open to referring me or pointing me to the right person on the hiring team? Thank you!`;
}

function openJdModal(job) {
  document.getElementById("jdModalTitle").textContent = job.title || "Job Description";
  document.getElementById("jdModalSubtitle").textContent = `${job.company || ""} · ${PLATFORM_LABELS[job.platform] || job.platform || ""}`;

  const recCard = document.getElementById("jdRecruiterCard");
  const team = parseHiringTeam(job);
  if (team.length) {
    recCard.classList.remove("hidden");
    const rowsHtml = team
      .map((member, idx) => {
        const liBtn = member.profile_url
          ? `<a class="btn btn-sm btn-link-li" href="${escapeHtml(member.profile_url)}" target="_blank" rel="noopener noreferrer">LinkedIn ↗</a>`
          : "";
        return `
          <div class="jd-team-row">
            <div>
              <div class="rec-name">${escapeHtml(member.name)}</div>
              ${member.role ? `<div class="rec-role">${escapeHtml(member.role)}</div>` : ""}
            </div>
            <div class="jd-team-actions">
              <button type="button" class="btn btn-sm btn-secondary" data-copy-referral="${idx}">Copy Referral DM</button>
              ${liBtn}
            </div>
          </div>
        `;
      })
      .join("");
    recCard.innerHTML = `
      <div class="jd-team-wrap">
        <div class="jd-team-head">Hiring Team &amp; Referral Contacts (${team.length})</div>
        ${rowsHtml}
      </div>
    `;
    recCard.querySelectorAll("button[data-copy-referral]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const member = team[Number(btn.dataset.copyReferral)];
        if (!member) return;
        const msg = buildReferralMessage(member.name, job);
        try {
          await navigator.clipboard.writeText(msg);
          showToast(`Referral DM copied for ${member.name}!`);
        } catch {
          showToast("Could not copy automatically — please copy manually.");
        }
      });
    });
  } else {
    recCard.classList.add("hidden");
  }

  const chips = [];
  if (job.location) chips.push(`<span class="jd-meta-chip">Location: ${escapeHtml(job.location)}</span>`);
  if (job.experience) chips.push(`<span class="jd-meta-chip">Experience: ${escapeHtml(job.experience)}</span>`);
  if (job.match_score) chips.push(`<span class="jd-meta-chip">Match: ${escapeHtml(job.match_score)}</span>`);
  document.getElementById("jdMetaRow").innerHTML = chips.join("");

  const skills = (job.skills || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  document.getElementById("jdSkillsRow").innerHTML = skills
    .map((s) => `<span class="skill-chip">${escapeHtml(s)}</span>`)
    .join("");

  const jdText = job.job_description || "No job description saved for this listing yet.";
  state.currentJdText = jdText;
  document.getElementById("jdTextContent").textContent = jdText;

  const openLink = document.getElementById("jdOpenJobLink");
  const targetUrl = safeUrl(job.external_url) || safeUrl(job.url);
  if (targetUrl) {
    openLink.href = targetUrl;
    openLink.classList.remove("hidden");
  } else {
    openLink.classList.add("hidden");
  }

  document.getElementById("jdModal").classList.remove("hidden");
}

function closeJdModal() {
  document.getElementById("jdModal").classList.add("hidden");
}

function renderQa() {
  const tbody = document.getElementById("qaTableBody");
  const q = state.qaSearch.trim().toLowerCase();
  const rows = q
    ? state.qaRows.filter(
        (r) =>
          (r.question || "").toLowerCase().includes(q) ||
          (r.answer || "").toLowerCase().includes(q) ||
          (r.options || "").toLowerCase().includes(q)
      )
    : state.qaRows;

  if (!rows.length) {
    tbody.innerHTML = q
      ? `<tr><td colspan="4" class="empty">No answers match "${escapeHtml(state.qaSearch)}".</td></tr>`
      : `<tr><td colspan="4" class="empty">No questionnaire answers recorded yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map(
      (item) => `
      <tr>
        <td><strong>${escapeHtml(item.question)}</strong></td>
        <td class="muted">${escapeHtml(item.options || "Free text")}</td>
        <td>${escapeHtml(item.answer)}</td>
        <td class="time-cell align-right" title="${escapeHtml(item.recorded_at || "")}">${escapeHtml(formatFriendlyDateTime(item.recorded_at))}</td>
      </tr>`
    )
    .join("");
}

async function loadQa() {
  const data = await api("/api/qa");
  state.qaRows = data.qa || [];
  renderQa();
}

async function loadEmailPanel() {
  const [cfg, logsData] = await Promise.all([
    api("/api/email/config"),
    api("/api/email/logs"),
  ]);

  const box = document.getElementById("smtpStatusBox");
  if (cfg.configured) {
    box.className = "callout ok";
    box.innerHTML = `Ready to send digests to <strong>${escapeHtml(cfg.to_email)}</strong>.`;
  } else {
    box.className = "callout warn";
    box.innerHTML = `Email delivery is not configured yet. Add SMTP credentials and <code>DIGEST_TO_EMAIL</code> in <code>.env</code>.`;
  }

  const logsList = document.getElementById("emailLogsList");
  const logs = logsData.logs || [];
  if (!logs.length) {
    logsList.innerHTML = `<li class="muted empty-line">No digests sent yet.</li>`;
  } else {
    logsList.innerHTML = logs
      .map(
        (l) => `
        <li>
          <strong>${escapeHtml(l.status.toUpperCase())}</strong> · ${escapeHtml(formatFriendlyDateTime(l.sent_at))}
          <div class="muted">${escapeHtml(l.recipient)} · ${l.applied_count} applied, ${l.external_count} portal</div>
          ${l.error ? `<div style="color:var(--accent);margin-top:2px;">${escapeHtml(l.error)}</div>` : ""}
        </li>`
      )
      .join("");
  }

  await loadEmailPreview();
}

async function loadEmailPreview() {
  const date = document.getElementById("emailDateInput").value;
  const params = new URLSearchParams({ platform: state.platform });
  if (date) params.set("date", date);
  const preview = await api(`/api/email/preview?${params.toString()}`);
  document.getElementById("previewSubject").textContent = preview.subject;
  document.getElementById("emailPreviewFrame").srcdoc = preview.html;
}

function setPlatform(platform) {
  state.platform = platform;
  document.querySelectorAll(".plat-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.platform === platform);
  });
  refreshAll().catch((err) => showToast(`Error: ${err.message}`));
}

const VIEW_SECTIONS = {
  control: "controlView",
  jobs: "jobsView",
  calendar: "calendarView",
  qa: "qaView",
  outreach: "outreachView",
  email: "emailView",
  settings: "settingsView",
};

// Views that don't depend on the platform (source) filter.
const PLATFORM_AGNOSTIC_VIEWS = new Set(["control", "settings", "qa", "outreach"]);

function loadView(view) {
  const loaders = {
    control: () => loadControl(),
    jobs: loadJobs,
    calendar: loadCalendar,
    qa: loadQa,
    outreach: loadOutreach,
    email: loadEmailPanel,
    settings: loadSettings,
  };
  return (loaders[view] || (() => Promise.resolve()))();
}

function setActiveView(view, filter = null) {
  if (!VIEW_SECTIONS[view]) view = "jobs";
  state.view = view;
  if (filter !== null) state.filter = filter;

  for (const [key, id] of Object.entries(VIEW_SECTIONS)) {
    document.getElementById(id).classList.toggle("hidden", key !== view);
  }
  document.querySelectorAll(".view-tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.view === view);
  });
  document.querySelector(".platform-switcher").classList.toggle("is-inert", PLATFORM_AGNOSTIC_VIEWS.has(view));
  if (location.hash.slice(1) !== view) history.replaceState(null, "", `#${view}`);

  updateFilterUi();
  Promise.resolve(loadView(view)).catch((err) => showToast(`Error: ${err.message}`));
}

function formatPrettyDate(isoDate) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return dt.toLocaleDateString(undefined, { weekday: "short", year: "numeric", month: "long", day: "numeric" });
}

function shiftMonth(ym, delta) {
  const [y, m] = ym.split("-").map(Number);
  const dt = new Date(y, m - 1 + delta, 1);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
}

function renderCalendarGrid(year, monthNum, daysMap, errorMsg = "") {
  document.getElementById("calMonthLabel").textContent = `${MONTH_NAMES[monthNum - 1]} ${year}`;
  const firstWeekday = new Date(year, monthNum - 1, 1).getDay();
  const daysInMonth = new Date(year, monthNum, 0).getDate();
  const prevMonthDays = new Date(year, monthNum - 1, 0).getDate();
  const today = localToday();

  const cells = [];
  if (errorMsg) {
    cells.push(`<div class="cal-error">${escapeHtml(errorMsg)}</div>`);
  }

  for (let i = firstWeekday - 1; i >= 0; i--) {
    cells.push(`<div class="cal-cell cal-empty"><div class="cal-cell-top"><span class="cal-day-num">${prevMonthDays - i}</span></div></div>`);
  }

  for (let d = 1; d <= daysInMonth; d++) {
    const iso = `${year}-${String(monthNum).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const info = daysMap[iso] || { applied: 0, pending_portal: 0, failed: 0, total: 0 };
    const classes = ["cal-cell"];
    if (info.total > 0) classes.push("cal-active");
    if (iso === today) classes.push("cal-today");
    if (iso === state.calSelectedDate) classes.push("cal-selected");

    const pills = [];
    if (info.applied > 0) pills.push(`<span class="cal-pill cal-pill-green">${info.applied} applied</span>`);
    if (info.pending_portal > 0) pills.push(`<span class="cal-pill cal-pill-amber">${info.pending_portal} pending</span>`);
    if (info.failed > 0) pills.push(`<span class="cal-pill cal-pill-red">${info.failed} failed</span>`);

    const actionable = info.applied + info.pending_portal;
    const pct = actionable > 0 ? Math.round((info.applied / actionable) * 100) : 0;
    const bar = actionable > 0 ? `<div class="cal-mini-bar"><span style="width:${pct}%"></span></div>` : "";
    const totalLabel = info.total > 0 ? `<span class="cal-total">${info.total}</span>` : "";

    cells.push(`
      <button type="button" class="${classes.join(" ")}" data-cal-date="${iso}">
        <div class="cal-cell-top">
          <span class="cal-day-num">${d}</span>
          ${totalLabel}
        </div>
        <div class="cal-pills">${pills.join("")}</div>
        ${bar}
      </button>
    `);
  }

  const totalSoFar = firstWeekday + daysInMonth;
  const trailing = (7 - (totalSoFar % 7)) % 7;
  for (let d = 1; d <= trailing; d++) {
    cells.push(`<div class="cal-cell cal-empty"><div class="cal-cell-top"><span class="cal-day-num">${d}</span></div></div>`);
  }

  document.getElementById("calGrid").innerHTML = cells.join("");
}

async function loadCalendar() {
  const [y, m] = state.calMonth.split("-").map(Number);
  renderCalendarGrid(y, m, {});

  try {
    const data = await api(`/api/calendar?month=${encodeURIComponent(state.calMonth)}&platform=${encodeURIComponent(state.platform)}`);
    document.getElementById("calSumApplied").textContent = data.summary.applied;
    document.getElementById("calSumPending").textContent = data.summary.pending_portal;

    const failedSumEl = document.getElementById("calSumFailed");
    failedSumEl.textContent = data.summary.failed;
    failedSumEl.classList.toggle("is-failed", data.summary.failed > 0);
    failedSumEl.classList.toggle("is-zero", data.summary.failed === 0);

    document.getElementById("calSumActiveDays").textContent = data.summary.active_days;
    document.getElementById("calSumAvg").textContent = data.summary.avg_applied_per_active_day;

    renderCalendarGrid(y, m, data.days || {});
    await loadDayDetail(state.calSelectedDate);
  } catch (err) {
    renderCalendarGrid(y, m, {}, `Could not load calendar data (${err.message}).`);
    showToast(`Calendar error: ${err.message}`);
  }
}

function renderDayJobItem(job, mode) {
  const extUrl = safeUrl(job.external_url);
  const jobUrl = safeUrl(job.url);
  const liUrl = safeUrl(job.recruiter_linkedin);
  const hasJd = Boolean((job.job_description || "").trim() || (job.skills || "").trim());

  const actions = [];
  if (extUrl) {
    actions.push(`<a class="btn btn-sm ${mode === "pending" ? "btn-link-portal" : "btn-link-naukri"}" href="${escapeHtml(extUrl)}" target="_blank" rel="noopener noreferrer">Portal ↗</a>`);
  } else if (jobUrl) {
    actions.push(`<a class="btn btn-sm ${mode === "pending" ? "btn-link-portal" : "btn-link-naukri"}" href="${escapeHtml(jobUrl)}" target="_blank" rel="noopener noreferrer">Open ↗</a>`);
  }
  if (liUrl) actions.push(`<a class="btn btn-sm btn-link-li" href="${escapeHtml(liUrl)}" target="_blank" rel="noopener noreferrer">LinkedIn ↗</a>`);
  if (hasJd) actions.push(`<button type="button" class="btn btn-sm btn-link-jd" data-day-view-jd="${job.id}">JD</button>`);
  if (mode === "pending" || mode === "failed") {
    actions.push(`<button class="btn btn-sm btn-secondary" data-day-mark-applied="${job.id}">Mark Applied</button>`);
  }

  const timeStr = ((mode === "applied" ? job.applied_at : job.first_seen_at) || job.updated_at || "").slice(11, 16);
  const metaParts = [];
  if (timeStr) metaParts.push(timeStr);
  if (job.recruiter_name) metaParts.push(`Contact: ${job.recruiter_name}`);
  const reason = cleanReason(job);
  if (reason && mode !== "applied") metaParts.push(reason);

  return `
    <li class="day-job-item">
      <div class="day-job-info">
        <div class="day-job-company">${escapeHtml(job.company)} ${platformBadgeHtml(job.platform)}</div>
        <div class="day-job-title">${escapeHtml(job.title)}</div>
        ${metaParts.length ? `<div class="day-job-time">${escapeHtml(metaParts.join(" · "))}</div>` : ""}
      </div>
      <div class="day-job-actions">${actions.join("")}</div>
    </li>
  `;
}

async function loadDayDetail(isoDate) {
  if (!isoDate) return;
  const data = await api(`/api/calendar/day?date=${encodeURIComponent(isoDate)}&platform=${encodeURIComponent(state.platform)}`);
  state.dayJobsCache = [...(data.pending_portal || []), ...(data.applied || []), ...(data.failed || [])];

  document.getElementById("dayDetailTitle").textContent = formatPrettyDate(isoDate);
  document.getElementById("dayDetailMeta").textContent =
    `${data.summary.applied} applied · ${data.summary.pending_portal} pending portal · ${data.summary.failed} failed`;

  document.getElementById("dayCompletionText").textContent = `${data.summary.completion_pct}% done`;
  document.getElementById("dayCompletionBar").style.width = `${data.summary.completion_pct}%`;

  document.getElementById("dayPendingCount").textContent = data.pending_portal.length;
  document.getElementById("dayAppliedCount").textContent = data.applied.length;
  document.getElementById("dayFailedCount").textContent = data.failed.length;

  document.getElementById("dayPendingList").innerHTML = data.pending_portal.length
    ? data.pending_portal.map((j) => renderDayJobItem(j, "pending")).join("")
    : `<li class="muted empty-line">Nothing pending on this day.</li>`;

  document.getElementById("dayAppliedList").innerHTML = data.applied.length
    ? data.applied.map((j) => renderDayJobItem(j, "applied")).join("")
    : `<li class="muted empty-line">No applications recorded on this day.</li>`;

  const failedWrap = document.getElementById("dayFailedWrap");
  failedWrap.classList.toggle("hidden", data.failed.length === 0);
  if (data.failed.length) {
    document.getElementById("dayFailedList").innerHTML = data.failed.map((j) => renderDayJobItem(j, "failed")).join("");
  }
}

function openModal(job = null) {
  document.getElementById("editJobId").value = job ? job.id : "";
  document.getElementById("modalTitle").textContent = job ? "Edit Job" : "Add Job";
  document.getElementById("jobPlatform").value = job ? (job.platform || "naukri") : (state.platform === "all" ? "instahyre" : state.platform);
  document.getElementById("jobStatus").value = job ? job.status : "external_portal";
  document.getElementById("jobMatchScore").value = job ? job.match_score || "" : "";
  document.getElementById("jobCompany").value = job ? job.company : "";
  document.getElementById("jobCompany").disabled = Boolean(job);
  document.getElementById("jobTitle").value = job ? job.title : "";
  document.getElementById("jobTitle").disabled = Boolean(job);
  document.getElementById("jobLocation").value = job ? job.location || "" : "";
  document.getElementById("jobExperience").value = job ? job.experience || "" : "";
  document.getElementById("jobRecruiterName").value = job ? job.recruiter_name || "" : "";
  document.getElementById("jobRecruiterRole").value = job ? job.recruiter_role || "" : "";
  document.getElementById("jobRecruiterLinkedin").value = job ? job.recruiter_linkedin || "" : "";
  document.getElementById("jobNaukriUrl").value = job ? job.url || "" : "";
  document.getElementById("jobNaukriUrl").disabled = Boolean(job);
  document.getElementById("jobExternalUrl").value = job ? job.external_url || "" : "";
  document.getElementById("jobSkills").value = job ? job.skills || "" : "";
  document.getElementById("jobDescription").value = job ? job.job_description || "" : "";
  document.getElementById("jobNotes").value = job ? job.notes || "" : "";
  document.getElementById("jobModal").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("jobModal").classList.add("hidden");
}

async function refreshAll() {
  await Promise.all([loadIntegrations(), loadStats()]);
  await loadView(state.view);
}

function bindEvents() {
  const themeBtn = document.getElementById("themeToggleBtn");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("autoai-theme", next);
      } catch {
        // Ignore storage errors
      }
      const metaTheme = document.querySelector('meta[name="theme-color"]');
      if (metaTheme) metaTheme.setAttribute("content", next === "dark" ? "#121210" : "#f3f2ee");
    });
  }

  document.getElementById("brandLink").addEventListener("click", (e) => {
    e.preventDefault();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!document.getElementById("jobModal").classList.contains("hidden")) closeModal();
      if (!document.getElementById("jdModal").classList.contains("hidden")) closeJdModal();
    } else if (e.key === "/" && !e.target.matches("input, textarea, select")) {
      const targetInput = state.view === "qa"
        ? document.getElementById("qaSearchInput")
        : document.getElementById("searchInput");
      if (targetInput && (state.view === "jobs" || state.view === "qa")) {
        e.preventDefault();
        targetInput.focus();
      }
    }
  });

  document.getElementById("jobModal").addEventListener("click", (e) => {
    if (e.target.id === "jobModal") closeModal();
  });
  document.getElementById("jdModal").addEventListener("click", (e) => {
    if (e.target.id === "jdModal") closeJdModal();
  });

  document.querySelectorAll(".plat-btn").forEach((btn) => {
    btn.addEventListener("click", () => setPlatform(btn.dataset.platform));
  });

  document.querySelectorAll(".view-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      setActiveView(tab.dataset.view);
    });
  });

  document.querySelectorAll(".status-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.filter = chip.dataset.filter || "all";
      updateFilterUi();
      loadJobs();
    });
  });

  document.querySelectorAll(".stat-card").forEach((card) => {
    const activate = () => {
      if (card.dataset.view === "qa") {
        setActiveView("qa");
      } else {
        setActiveView("jobs", card.dataset.filter || "all");
      }
    };
    card.addEventListener("click", activate);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });

  document.getElementById("openAddJobBtn").addEventListener("click", () => openModal(null));
  document.getElementById("closeModalBtn").addEventListener("click", closeModal);
  document.getElementById("cancelModalBtn").addEventListener("click", closeModal);
  document.getElementById("closeJdModalBtn").addEventListener("click", closeJdModal);
  document.getElementById("copyJdBtn").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(state.currentJdText);
      showToast("Job description copied");
    } catch {
      showToast("Could not copy — select text manually.");
    }
  });

  document.getElementById("exportCsvTopBtn").addEventListener("click", () => {
    const params = new URLSearchParams({ platform: state.platform });
    if (state.filter) params.set("status", state.filter);
    if (state.search.trim()) params.set("search", state.search.trim());
    if (state.date) params.set("date", state.date);
    window.location.href = `/api/jobs/export.csv?${params.toString()}`;
    showToast("Downloading CSV…");
  });

  document.getElementById("sendTodayTopBtn").addEventListener("click", async () => {
    const btn = document.getElementById("sendTodayTopBtn");
    const orig = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const res = await api("/api/email/send", {
        method: "POST",
        body: JSON.stringify({
          date: localToday(),
          platform: state.platform,
          include_csv: true,
          dry_run: false,
        }),
      });
      showToast(`Digest sent to ${res.recipient}`);
      await loadStats();
      if (state.view === "email") await loadEmailPanel();
    } catch (err) {
      showToast(`Send failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });

  document.getElementById("todaySummaryBtn").addEventListener("click", () => {
    const today = localToday();
    state.date = today;
    document.getElementById("dateFilter").value = today;
    loadJobs();
  });

  document.getElementById("searchClearBtn").addEventListener("click", () => {
    state.search = "";
    document.getElementById("searchInput").value = "";
    loadJobs();
    document.getElementById("searchInput").focus();
  });

  let qaTimer = null;
  document.getElementById("qaSearchInput").addEventListener("input", (e) => {
    state.qaSearch = e.target.value;
    clearTimeout(qaTimer);
    qaTimer = setTimeout(() => renderQa(), 120);
  });

  document.getElementById("calPrevBtn").addEventListener("click", () => {
    state.calMonth = shiftMonth(state.calMonth, -1);
    loadCalendar();
  });
  document.getElementById("calNextBtn").addEventListener("click", () => {
    state.calMonth = shiftMonth(state.calMonth, 1);
    loadCalendar();
  });
  document.getElementById("calTodayBtn").addEventListener("click", () => {
    const today = localToday();
    state.calMonth = today.slice(0, 7);
    state.calSelectedDate = today;
    loadCalendar();
  });
  document.getElementById("calGrid").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-cal-date]");
    if (!btn) return;
    state.calSelectedDate = btn.dataset.calDate;
    document.querySelectorAll(".cal-cell.cal-selected").forEach((el) => el.classList.remove("cal-selected"));
    btn.classList.add("cal-selected");
    loadDayDetail(state.calSelectedDate);
  });
  document.getElementById("dayDetailPanel").addEventListener("click", async (e) => {
    const jdBtn = e.target.closest("button[data-day-view-jd]");
    if (jdBtn) {
      const id = Number(jdBtn.dataset.dayViewJd);
      const job = state.dayJobsCache.find((j) => j.id === id);
      if (job) openJdModal(job);
      return;
    }
    const btn = e.target.closest("button[data-day-mark-applied]");
    if (!btn) return;
    const id = Number(btn.dataset.dayMarkApplied);
    try {
      await api(`/api/jobs/${id}`, { method: "PATCH", body: JSON.stringify({ status: "applied" }) });
      showToast("Marked as applied");
      await refreshAll();
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  });
  document.getElementById("dayDownloadCsvBtn").addEventListener("click", () => {
    const params = new URLSearchParams({ scope: "digest", date: state.calSelectedDate, platform: state.platform });
    window.location.href = `/api/jobs/export.csv?${params.toString()}`;
    showToast(`Downloading CSV for ${state.calSelectedDate}…`);
  });
  document.getElementById("daySendDigestBtn").addEventListener("click", async () => {
    const btn = document.getElementById("daySendDigestBtn");
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const res = await api("/api/email/send", {
        method: "POST",
        body: JSON.stringify({
          date: state.calSelectedDate,
          platform: state.platform,
          include_csv: true,
          dry_run: false,
        }),
      });
      showToast(`Digest sent to ${res.recipient}`);
      await loadStats();
    } catch (err) {
      showToast(`Send failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Email Day Digest";
    }
  });

  let searchTimer = null;
  document.getElementById("searchInput").addEventListener("input", (e) => {
    state.search = e.target.value;
    document.getElementById("searchBox").classList.toggle("has-value", Boolean(state.search));
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => loadJobs(), 180);
  });

  document.getElementById("dateFilter").addEventListener("change", (e) => {
    state.date = e.target.value;
    loadJobs();
  });

  document.getElementById("clearFiltersBtn").addEventListener("click", () => {
    state.search = "";
    state.date = "";
    state.filter = "all";
    document.getElementById("searchInput").value = "";
    document.getElementById("dateFilter").value = "";
    loadJobs();
  });

  document.getElementById("importReportsBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/reports/import", { method: "POST", body: "{}" });
      showToast(`Synced ${res.imported_records} report records`);
      await refreshAll();
    } catch (err) {
      showToast(`Sync failed: ${err.message}`);
    }
  });

  document.getElementById("jobsTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.action;

    if (action === "jd") {
      const job = state.jobs.find((j) => j.id === id);
      if (job) openJdModal(job);
    } else if (action === "status") {
      try {
        await api(`/api/jobs/${id}`, { method: "PATCH", body: JSON.stringify({ status: btn.dataset.status }) });
        showToast(btn.dataset.status === "applied" ? "Marked as applied" : "Moved back to portal queue");
        await refreshAll();
      } catch (err) {
        showToast(`Error: ${err.message}`);
      }
    } else if (action === "edit") {
      const job = state.jobs.find((j) => j.id === id);
      if (job) openModal(job);
    } else if (action === "delete") {
      if (!confirm("Remove this job from the tracker?")) return;
      try {
        await api(`/api/jobs/${id}`, { method: "DELETE" });
        showToast("Job removed");
        await refreshAll();
      } catch (err) {
        showToast(`Error: ${err.message}`);
      }
    }
  });

  document.getElementById("jobForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("editJobId").value;
    const payload = {
      platform: document.getElementById("jobPlatform").value,
      status: document.getElementById("jobStatus").value,
      match_score: document.getElementById("jobMatchScore").value.trim(),
      location: document.getElementById("jobLocation").value.trim(),
      experience: document.getElementById("jobExperience").value.trim(),
      recruiter_name: document.getElementById("jobRecruiterName").value.trim(),
      recruiter_role: document.getElementById("jobRecruiterRole").value.trim(),
      recruiter_linkedin: document.getElementById("jobRecruiterLinkedin").value.trim(),
      external_url: document.getElementById("jobExternalUrl").value.trim(),
      skills: document.getElementById("jobSkills").value.trim(),
      job_description: document.getElementById("jobDescription").value.trim(),
      notes: document.getElementById("jobNotes").value.trim(),
    };
    try {
      if (id) {
        await api(`/api/jobs/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
        showToast("Job updated");
      } else {
        await api("/api/jobs", {
          method: "POST",
          body: JSON.stringify({
            ...payload,
            company: document.getElementById("jobCompany").value.trim(),
            title: document.getElementById("jobTitle").value.trim(),
            url: document.getElementById("jobNaukriUrl").value.trim(),
          }),
        });
        showToast("Job added");
      }
      closeModal();
      await refreshAll();
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  });

  document.getElementById("refreshPreviewBtn").addEventListener("click", loadEmailPreview);
  document.getElementById("downloadDigestCsvBtn").addEventListener("click", () => {
    const date = document.getElementById("emailDateInput").value;
    const params = new URLSearchParams({ scope: "digest", platform: state.platform });
    if (date) params.set("date", date);
    window.location.href = `/api/jobs/export.csv?${params.toString()}`;
    showToast("Downloading digest CSV…");
  });
  document.getElementById("dryRunEmailBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/email/send", {
        method: "POST",
        body: JSON.stringify({
          date: document.getElementById("emailDateInput").value || null,
          to: document.getElementById("emailToInput").value.trim() || null,
          platform: state.platform,
          include_csv: document.getElementById("includeCsvCheckbox").checked,
          dry_run: true,
        }),
      });
      showToast(res.csv_attached ? "Dry run logged (+CSV ready)" : "Dry run logged");
      await loadStats();
      await loadEmailPanel();
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  });
  document.getElementById("sendEmailBtn").addEventListener("click", async () => {
    const btn = document.getElementById("sendEmailBtn");
    const includeCsv = document.getElementById("includeCsvCheckbox").checked;
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      const res = await api("/api/email/send", {
        method: "POST",
        body: JSON.stringify({
          date: document.getElementById("emailDateInput").value || null,
          to: document.getElementById("emailToInput").value.trim() || null,
          platform: state.platform,
          include_csv: includeCsv,
          dry_run: false,
        }),
      });
      showToast(`Digest sent to ${res.recipient}`);
      await loadStats();
      await loadEmailPanel();
    } catch (err) {
      showToast(`Send failed: ${err.message}`);
      await loadEmailPanel();
    } finally {
      btn.disabled = false;
      btn.textContent = "Send Email Now";
    }
  });
}

(function init() {
  const today = localToday();
  state.calMonth = today.slice(0, 7);
  state.calSelectedDate = today;
  document.getElementById("emailDateInput").value = today;
  bindEvents();
  bindControlEvents();
  bindSettingsEvents();
  bindOutreachEvents();
  window.addEventListener("hashchange", () => {
    const view = location.hash.slice(1);
    if (VIEW_SECTIONS[view] && view !== state.view) setActiveView(view);
  });
  setActiveView(VIEW_SECTIONS[location.hash.slice(1)] ? location.hash.slice(1) : "jobs");
  Promise.all([loadIntegrations(), loadStats()]).catch((err) => showToast(`Failed to load dashboard: ${err.message}`));
  refreshOutreachCount();
  // Keeps the header "bot running" indicator current on every view.
  if (state.view !== "control") loadControl({ includeReadiness: false }).catch(() => scheduleRunPolling());
})();
