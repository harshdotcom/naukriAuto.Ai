/* Post Outreach: email drafts written from LinkedIn hiring posts.
   Each post is one compact row (overview + actions); "Details" expands the post and the editable email.
   Each draft opens in Gmail's compose window, pre-filled; you attach your resume and press Send.
   Depends on helpers defined in app.js (api, escapeHtml, safeUrl, showToast, formatFriendlyDateTime, setActiveView)
   and control.js (control, startBot). */

const outreach = {
  status: "draft",
  items: [],
  counts: {},
  gmailAccount: "",
  expanded: new Set(), // ids whose details are open
  selected: new Set(), // ids ticked for bulk delete
};

// Lists that get checkboxes, "Delete selected" and "Delete all".
const OUTREACH_BULK_STATUSES = new Set(["dismissed"]);

const OUTREACH_EMPTY = {
  draft: "No drafts yet. Press <strong>Find new posts</strong> to search LinkedIn for hiring posts that match your resume.",
  low_match: "No low-match posts. Hiring posts scoring below your minimum match are listed here without a draft.",
  sent: "Nothing marked as sent yet.",
  dismissed: "Nothing dismissed.",
  skipped: "No posts were set aside as not hiring.",
};

function gmailComposeUrl({ to_email, subject, body }, account) {
  const params = [];
  if (account) params.push(["authuser", account]);
  params.push(["view", "cm"], ["fs", "1"], ["to", to_email || ""], ["su", subject || ""], ["body", body || ""]);
  // encodeURIComponent (not URLSearchParams): Gmail shows "+" literally instead of a space.
  return `https://mail.google.com/mail/?${params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&")}`;
}

function fitClass(score) {
  if (score >= 75) return "fit-high";
  if (score >= 50) return "fit-mid";
  return "fit-low";
}

function isBulkList() {
  return OUTREACH_BULK_STATUSES.has(outreach.status);
}

function renderOutreachCounts() {
  const c = outreach.counts || {};
  const set = (id, n) => {
    const el = document.getElementById(id);
    if (el) el.textContent = n || 0;
  };
  set("outreachCountDraft", c.draft);
  set("outreachCountLow", c.low_match);
  set("outreachCountSent", c.sent);
  set("outreachCountDismissed", c.dismissed);
  set("outreachCountSkipped", c.skipped);
  set("viewTabOutreachCount", c.draft);
  document.querySelectorAll("#outreachFilters .status-chip").forEach((chip) => {
    chip.classList.toggle("active", chip.dataset.ostatus === outreach.status);
  });
}

function renderBulkBar() {
  const bar = document.getElementById("outreachBulkBar");
  const show = isBulkList() && outreach.items.length > 0;
  bar.classList.toggle("hidden", !show);
  if (!show) return;
  const n = outreach.selected.size;
  const total = outreach.counts[outreach.status] || outreach.items.length;
  const all = document.getElementById("outreachSelectAll");
  all.checked = n > 0 && n === outreach.items.length;
  all.indeterminate = n > 0 && n < outreach.items.length;
  document.getElementById("outreachSelectedLabel").textContent = n ? `${n} selected` : "Select all";
  const delSel = document.getElementById("outreachDeleteSelectedBtn");
  delSel.disabled = n === 0;
  delSel.textContent = n ? `Delete selected (${n})` : "Delete selected";
  document.getElementById("outreachDeleteAllBtn").textContent = `Delete all (${total})`;
}

/* Buttons shown on the row itself. Everything else lives in the expandable details. */
function outreachRowActionsHtml(item) {
  const hasDraft = Boolean(item.subject || item.body);
  const gmail = hasDraft
    ? `<a class="btn btn-primary btn-xs" data-action="gmail" title="Open this email in Gmail" href="${escapeHtml(gmailComposeUrl(item, outreach.gmailAccount))}" target="_blank" rel="noopener noreferrer">Gmail ↗</a>`
    : "";
  const btn = (action, label, extra = "") =>
    `<button type="button" class="btn btn-ghost btn-xs" data-action="${action}" ${extra}>${label}</button>`;
  const move = {
    draft: btn("status", "Mark sent", 'data-to="sent"') + btn("status", "Dismiss", 'data-to="dismissed"'),
    low_match: btn("status", "Dismiss", 'data-to="dismissed"'),
    sent: btn("status", "Back to drafts", 'data-to="draft"'),
    dismissed: btn("status", "Restore", 'data-to="draft"') + btn("delete", "Delete"),
    skipped: btn("delete", "Delete"),
  }[item.status] || "";
  const open = outreach.expanded.has(item.id);
  const toggle = `<button type="button" class="btn btn-ghost btn-xs orow-toggle" data-action="toggle" aria-expanded="${open}">${open ? "Hide" : "Details"}</button>`;
  return `${gmail}${move}${toggle}`;
}

function outreachDetailsHtml(item) {
  const postUrl = safeUrl(item.post_url);
  const authorUrl = safeUrl(item.author_url);
  const hasDraft = Boolean(item.subject || item.body);
  const others = item.other_emails ? `<span class="field-hint">Also in the post: ${escapeHtml(item.other_emails)}</span>` : "";
  const links = [
    postUrl ? `<a href="${escapeHtml(postUrl)}" target="_blank" rel="noopener noreferrer">Open post ↗</a>` : "",
    authorUrl ? `<a href="${escapeHtml(authorUrl)}" target="_blank" rel="noopener noreferrer">Poster's profile ↗</a>` : "",
  ].filter(Boolean).join(" · ");
  const fields = hasDraft
    ? `<div class="orow-fields">
         <div class="form-group">
           <label for="oTo-${item.id}">To</label>
           <input type="email" id="oTo-${item.id}" data-field="to_email" value="${escapeHtml(item.to_email)}" placeholder="Recipient email" />
           ${others}
         </div>
         <div class="form-group">
           <label for="oSu-${item.id}">Subject</label>
           <input type="text" id="oSu-${item.id}" data-field="subject" value="${escapeHtml(item.subject)}" />
         </div>
         <div class="form-group">
           <label for="oBo-${item.id}">Message</label>
           <textarea id="oBo-${item.id}" data-field="body" rows="8">${escapeHtml(item.body)}</textarea>
         </div>
         <div class="orow-edit-foot">
           <button type="button" class="btn btn-secondary btn-xs" data-action="copy">Copy email</button>
           <span class="outreach-saved" aria-live="polite"></span>
         </div>
       </div>`
    : "";
  return `
    <div class="orow-details" ${outreach.expanded.has(item.id) ? "" : "hidden"}>
      ${item.fit_reason ? `<p class="orow-reason">${escapeHtml(item.fit_reason)}</p>` : ""}
      <p class="orow-source">${item.author_headline ? `${escapeHtml(item.author_headline)} · ` : ""}${item.search_query ? `found by “${escapeHtml(item.search_query)}”` : ""}${links ? ` · ${links}` : ""}</p>
      <div class="orow-post">${escapeHtml(item.post_text)}</div>
      ${fields}
    </div>`;
}

function outreachRowHtml(item) {
  const title = item.role || (item.status === "skipped" ? "Not a hiring post" : "Hiring post");
  const company = item.company ? `<span class="orow-company"> · ${escapeHtml(item.company)}</span>` : "";
  const score = Number(item.fit_score) || 0;
  const badge = item.status === "skipped" ? "" : `<span class="fit-badge fit-sm ${fitClass(score)}">${score}%</span>`;
  const meta = [
    escapeHtml(item.author_name || "LinkedIn member"),
    item.to_email ? `to <span class="orow-email">${escapeHtml(item.to_email)}</span>` : "",
    escapeHtml(formatFriendlyDateTime(item.created_at)),
  ].filter(Boolean).join(" · ");
  // Third line: the subject when there's a draft, otherwise why there isn't one.
  const line3 = item.subject
    ? `<span class="orow-subject">${escapeHtml(item.subject)}</span>`
    : item.fit_reason ? `<span class="orow-note">${escapeHtml(item.fit_reason)}</span>` : "";
  const check = isBulkList()
    ? `<label class="orow-check"><input type="checkbox" data-select ${outreach.selected.has(item.id) ? "checked" : ""} aria-label="Select ${escapeHtml(title)}" /></label>`
    : "";
  const open = outreach.expanded.has(item.id);

  return `
    <article class="orow ${open ? "is-open" : ""} ${outreach.selected.has(item.id) ? "is-selected" : ""}" data-id="${item.id}">
      <div class="orow-main">
        ${check}
        <div class="orow-overview" data-action="toggle">
          <div class="orow-line1">${badge}<strong class="orow-title">${escapeHtml(title)}</strong>${company}</div>
          <div class="orow-meta">${meta}</div>
          ${line3 ? `<div class="orow-line3">${line3}</div>` : ""}
        </div>
        <div class="orow-actions">${outreachRowActionsHtml(item)}</div>
      </div>
      ${outreachDetailsHtml(item)}
    </article>`;
}

function renderOutreach() {
  renderOutreachCounts();
  const list = document.getElementById("outreachList");
  list.innerHTML = outreach.items.length
    ? outreach.items.map(outreachRowHtml).join("")
    : `<p class="empty">${OUTREACH_EMPTY[outreach.status] || "Nothing here."}</p>`;
  renderBulkBar();
}

async function loadOutreach() {
  const data = await api(`/api/outreach?status=${encodeURIComponent(outreach.status)}`);
  outreach.items = data.items || [];
  outreach.counts = data.counts || {};
  outreach.gmailAccount = data.gmail_account || "";
  const ids = new Set(outreach.items.map((i) => i.id));
  outreach.selected = new Set([...outreach.selected].filter((id) => ids.has(id)));
  renderOutreach();
}

/** Header tab badge only; cheap enough to call on start-up and after a run. */
async function refreshOutreachCount() {
  try {
    const data = await api("/api/outreach?status=draft");
    outreach.counts = data.counts || {};
    renderOutreachCounts();
    if (state.view === "outreach") await loadOutreach();
  } catch {
    /* the badge is cosmetic */
  }
}

function outreachItem(row) {
  return outreach.items.find((i) => String(i.id) === row.dataset.id);
}

function readCardFields(row) {
  const values = {};
  row.querySelectorAll("[data-field]").forEach((el) => {
    values[el.dataset.field] = el.value;
  });
  return values;
}

/** Keep the row's Gmail link and overview in step with what's typed in the details. */
function refreshRowFromFields(row) {
  const item = outreachItem(row);
  if (!item) return;
  const values = { ...item, ...readCardFields(row) };
  const link = row.querySelector('[data-action="gmail"]');
  if (link) link.href = gmailComposeUrl(values, outreach.gmailAccount);
  const subject = row.querySelector(".orow-subject");
  if (subject) subject.textContent = values.subject;
  const email = row.querySelector(".orow-email");
  if (email) email.textContent = values.to_email;
}

async function saveCardEdits(row) {
  const item = outreachItem(row);
  if (!item) return;
  const values = readCardFields(row);
  const changed = Object.keys(values).some((k) => (item[k] || "") !== values[k]);
  if (!changed) return;
  const savedEl = row.querySelector(".outreach-saved");
  try {
    const res = await api(`/api/outreach/${item.id}`, { method: "PATCH", body: JSON.stringify(values) });
    Object.assign(item, res.item);
    if (savedEl) savedEl.textContent = "Saved";
  } catch (err) {
    if (savedEl) savedEl.textContent = "";
    showToast(`Could not save: ${err.message}`);
  }
}

function dropItems(ids) {
  const gone = new Set(ids);
  outreach.items = outreach.items.filter((i) => !gone.has(i.id));
  gone.forEach((id) => {
    outreach.selected.delete(id);
    outreach.expanded.delete(id);
  });
}

async function setOutreachStatus(row, status) {
  const item = outreachItem(row);
  if (!item) return;
  try {
    const res = await api(`/api/outreach/${item.id}`, {
      method: "PATCH",
      body: JSON.stringify({ ...readCardFields(row), status }),
    });
    outreach.counts = res.counts || outreach.counts;
    dropItems([item.id]);
    renderOutreach();
    const labels = { sent: "Marked as sent.", dismissed: "Dismissed.", draft: "Moved to drafts." };
    showToast(labels[status] || "Updated.");
  } catch (err) {
    showToast(err.message);
  }
}

async function deleteOutreach(row) {
  const item = outreachItem(row);
  if (!item || !window.confirm("Delete this post from the list? It may be drafted again if a later run finds it.")) return;
  try {
    const res = await api(`/api/outreach/${item.id}`, { method: "DELETE" });
    outreach.counts = res.counts || outreach.counts;
    dropItems([item.id]);
    renderOutreach();
  } catch (err) {
    showToast(err.message);
  }
}

async function bulkDelete(payload, confirmText) {
  if (!window.confirm(confirmText)) return;
  try {
    const res = await api("/api/outreach/delete", { method: "POST", body: JSON.stringify(payload) });
    showToast(`Deleted ${res.deleted} post${res.deleted === 1 ? "" : "s"}.`);
    outreach.selected.clear();
    await loadOutreach();
  } catch (err) {
    showToast(err.message);
  }
}

function deleteSelected() {
  const ids = [...outreach.selected];
  if (!ids.length) return;
  bulkDelete(
    { ids },
    `Delete ${ids.length} selected post${ids.length === 1 ? "" : "s"}? They may be drafted again if a later run finds them.`,
  );
}

function deleteAllInList() {
  const total = outreach.counts[outreach.status] || outreach.items.length;
  bulkDelete(
    { status: outreach.status },
    `Delete all ${total} dismissed post${total === 1 ? "" : "s"}? This can't be undone, and they may be drafted again if a later run finds them.`,
  );
}

function toggleDetails(row) {
  const item = outreachItem(row);
  if (!item) return;
  const open = !outreach.expanded.has(item.id);
  if (open) outreach.expanded.add(item.id);
  else outreach.expanded.delete(item.id);
  row.classList.toggle("is-open", open);
  row.querySelector(".orow-details").hidden = !open;
  const btn = row.querySelector(".orow-toggle");
  btn.textContent = open ? "Hide" : "Details";
  btn.setAttribute("aria-expanded", String(open));
}

async function copyOutreach(row) {
  const v = readCardFields(row);
  const text = `To: ${v.to_email || ""}\nSubject: ${v.subject || ""}\n\n${v.body || ""}`;
  try {
    await navigator.clipboard.writeText(text);
    showToast("Email copied.");
  } catch {
    showToast("Could not copy. Select the text and copy it yourself.");
  }
}

function findNewPosts() {
  const key = "linkedin_posts";
  if (!control.platforms[key]) {
    setActiveView("control");
    return;
  }
  if (control.readiness && control.readiness[key] && !control.readiness[key].ready) {
    showToast("Finish setup first: see the LinkedIn Hiring Posts card.");
    setActiveView("control");
    return;
  }
  startBot(key).then(() => setActiveView("control"));
}

function bindOutreachEvents() {
  document.getElementById("outreachFilters").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-ostatus]");
    if (!chip) return;
    if (chip.dataset.ostatus !== outreach.status) outreach.selected.clear();
    outreach.status = chip.dataset.ostatus;
    loadOutreach().catch((err) => showToast(err.message));
  });
  document.getElementById("outreachRefreshBtn").addEventListener("click", () => loadOutreach().catch((err) => showToast(err.message)));
  document.getElementById("outreachFindBtn").addEventListener("click", findNewPosts);

  document.getElementById("outreachSelectAll").addEventListener("change", (e) => {
    outreach.selected = e.target.checked ? new Set(outreach.items.map((i) => i.id)) : new Set();
    renderOutreach();
  });
  document.getElementById("outreachDeleteSelectedBtn").addEventListener("click", deleteSelected);
  document.getElementById("outreachDeleteAllBtn").addEventListener("click", deleteAllInList);

  const list = document.getElementById("outreachList");
  list.addEventListener("input", (e) => {
    const row = e.target.closest(".orow");
    if (!row || !e.target.dataset.field) return;
    refreshRowFromFields(row);
    const savedEl = row.querySelector(".outreach-saved");
    if (savedEl) savedEl.textContent = "";
  });
  list.addEventListener("change", (e) => {
    const row = e.target.closest(".orow");
    if (!row) return;
    if (e.target.matches("[data-select]")) {
      const item = outreachItem(row);
      if (e.target.checked) outreach.selected.add(item.id);
      else outreach.selected.delete(item.id);
      row.classList.toggle("is-selected", e.target.checked);
      renderBulkBar();
      return;
    }
    if (e.target.dataset.field) saveCardEdits(row);
  });
  list.addEventListener("click", (e) => {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    // Links inside the overview/details (profile, post) open normally.
    if (e.target.closest("a") && el.dataset.action !== "gmail") return;
    const row = el.closest(".orow");
    const action = el.dataset.action;
    if (action === "gmail") {
      // The link opens Gmail itself; keep any edits so the dashboard matches what was sent.
      refreshRowFromFields(row);
      saveCardEdits(row);
      showToast("Gmail opened. Attach your resume, send, then press Mark sent.");
      return;
    }
    e.preventDefault();
    if (action === "toggle") toggleDetails(row);
    if (action === "copy") copyOutreach(row);
    if (action === "status") setOutreachStatus(row, el.dataset.to);
    if (action === "delete") deleteOutreach(row);
  });
}
