/* Post Outreach: email drafts written from LinkedIn hiring posts.
   Each draft opens in Gmail's compose window, pre-filled; you attach your resume and press Send.
   Depends on helpers defined in app.js (api, escapeHtml, safeUrl, showToast, formatFriendlyDateTime, setActiveView)
   and control.js (control, startBot). */

const outreach = {
  status: "draft",
  items: [],
  counts: {},
  gmailAccount: "",
};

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

function outreachActionsHtml(item) {
  const s = item.status;
  const hasDraft = Boolean(item.subject || item.body);
  const gmail = hasDraft
    ? `<a class="btn btn-primary btn-sm" data-action="gmail" href="${escapeHtml(gmailComposeUrl(item, outreach.gmailAccount))}" target="_blank" rel="noopener noreferrer">Open in Gmail ↗</a>
       <button type="button" class="btn btn-secondary btn-sm" data-action="copy">Copy</button>`
    : "";
  const move = {
    draft: `<button type="button" class="btn btn-secondary btn-sm" data-action="status" data-to="sent">Mark sent</button>
            <button type="button" class="btn btn-ghost btn-sm" data-action="status" data-to="dismissed">Dismiss</button>`,
    low_match: `<button type="button" class="btn btn-ghost btn-sm" data-action="status" data-to="dismissed">Dismiss</button>
                <button type="button" class="btn btn-ghost btn-sm" data-action="delete">Delete</button>`,
    sent: `<button type="button" class="btn btn-ghost btn-sm" data-action="status" data-to="draft">Move back to drafts</button>`,
    dismissed: `<button type="button" class="btn btn-ghost btn-sm" data-action="status" data-to="draft">Restore</button>
                <button type="button" class="btn btn-ghost btn-sm" data-action="delete">Delete</button>`,
    skipped: `<button type="button" class="btn btn-ghost btn-sm" data-action="delete">Delete</button>`,
  }[s] || "";
  return `${gmail}${move}<span class="outreach-saved" aria-live="polite"></span>`;
}

function outreachCardHtml(item) {
  const authorUrl = safeUrl(item.author_url);
  const postUrl = safeUrl(item.post_url);
  const author = item.author_name || "LinkedIn member";
  const authorHtml = authorUrl
    ? `<a href="${escapeHtml(authorUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(author)}</a>`
    : escapeHtml(author);
  const headline = item.author_headline ? ` · <span class="outreach-headline">${escapeHtml(item.author_headline)}</span>` : "";
  const title = item.role || (item.status === "skipped" ? "Not a hiring post" : "Hiring post");
  const company = item.company ? ` <span class="outreach-company">at ${escapeHtml(item.company)}</span>` : "";
  const score = Number(item.fit_score) || 0;
  const badge = item.status === "skipped" ? "" : `<span class="fit-badge ${fitClass(score)}">${score}% match</span>`;
  const others = item.other_emails
    ? `<span class="field-hint">Also in the post: ${escapeHtml(item.other_emails)}</span>`
    : "";
  const fields = item.subject || item.body
    ? `<div class="outreach-fields">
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
           <textarea id="oBo-${item.id}" data-field="body" rows="10">${escapeHtml(item.body)}</textarea>
         </div>
       </div>`
    : "";

  return `
    <article class="outreach-card" data-id="${item.id}">
      <header class="outreach-head">
        <div class="outreach-title">
          <h3>${escapeHtml(title)}${company}</h3>
          <p class="outreach-meta">Posted by ${authorHtml}${headline}</p>
        </div>
        ${badge}
      </header>
      ${item.fit_reason ? `<p class="outreach-reason">${escapeHtml(item.fit_reason)}</p>` : ""}
      <details class="outreach-post">
        <summary>LinkedIn post${item.search_query ? ` · found by “${escapeHtml(item.search_query)}”` : ""} · ${escapeHtml(formatFriendlyDateTime(item.created_at))}</summary>
        <div class="outreach-post-body">${escapeHtml(item.post_text)}</div>
        ${postUrl ? `<a class="btn btn-text-sm" href="${escapeHtml(postUrl)}" target="_blank" rel="noopener noreferrer">Open post on LinkedIn ↗</a>` : ""}
      </details>
      ${fields}
      <footer class="outreach-foot">${outreachActionsHtml(item)}</footer>
    </article>`;
}

function renderOutreach() {
  renderOutreachCounts();
  const list = document.getElementById("outreachList");
  if (!outreach.items.length) {
    list.innerHTML = `<p class="empty">${OUTREACH_EMPTY[outreach.status] || "Nothing here."}</p>`;
    return;
  }
  list.innerHTML = outreach.items.map(outreachCardHtml).join("");
}

async function loadOutreach() {
  const data = await api(`/api/outreach?status=${encodeURIComponent(outreach.status)}`);
  outreach.items = data.items || [];
  outreach.counts = data.counts || {};
  outreach.gmailAccount = data.gmail_account || "";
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

function outreachItem(card) {
  return outreach.items.find((i) => String(i.id) === card.dataset.id);
}

function readCardFields(card) {
  const values = {};
  card.querySelectorAll("[data-field]").forEach((el) => {
    values[el.dataset.field] = el.value;
  });
  return values;
}

function refreshGmailLink(card) {
  const item = outreachItem(card);
  const link = card.querySelector('[data-action="gmail"]');
  if (item && link) link.href = gmailComposeUrl({ ...item, ...readCardFields(card) }, outreach.gmailAccount);
}

async function saveCardEdits(card) {
  const item = outreachItem(card);
  if (!item) return;
  const values = readCardFields(card);
  const changed = Object.keys(values).some((k) => (item[k] || "") !== values[k]);
  if (!changed) return;
  const savedEl = card.querySelector(".outreach-saved");
  try {
    const res = await api(`/api/outreach/${item.id}`, { method: "PATCH", body: JSON.stringify(values) });
    Object.assign(item, res.item);
    if (savedEl) savedEl.textContent = "Saved";
  } catch (err) {
    if (savedEl) savedEl.textContent = "";
    showToast(`Could not save: ${err.message}`);
  }
}

async function setOutreachStatus(card, status) {
  const item = outreachItem(card);
  if (!item) return;
  try {
    const res = await api(`/api/outreach/${item.id}`, {
      method: "PATCH",
      body: JSON.stringify({ ...readCardFields(card), status }),
    });
    outreach.counts = res.counts || outreach.counts;
    outreach.items = outreach.items.filter((i) => i.id !== item.id);
    renderOutreach();
    const labels = { sent: "Marked as sent.", dismissed: "Dismissed.", draft: "Moved to drafts." };
    showToast(labels[status] || "Updated.");
  } catch (err) {
    showToast(err.message);
  }
}

async function deleteOutreach(card) {
  const item = outreachItem(card);
  if (!item || !window.confirm("Delete this post from the list? It may be drafted again if a later run finds it.")) return;
  try {
    const res = await api(`/api/outreach/${item.id}`, { method: "DELETE" });
    outreach.counts = res.counts || outreach.counts;
    outreach.items = outreach.items.filter((i) => i.id !== item.id);
    renderOutreach();
  } catch (err) {
    showToast(err.message);
  }
}

async function copyOutreach(card) {
  const v = readCardFields(card);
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
    outreach.status = chip.dataset.ostatus;
    loadOutreach().catch((err) => showToast(err.message));
  });
  document.getElementById("outreachRefreshBtn").addEventListener("click", () => loadOutreach().catch((err) => showToast(err.message)));
  document.getElementById("outreachFindBtn").addEventListener("click", findNewPosts);

  const list = document.getElementById("outreachList");
  list.addEventListener("input", (e) => {
    const card = e.target.closest(".outreach-card");
    if (!card || !e.target.dataset.field) return;
    refreshGmailLink(card);
    const savedEl = card.querySelector(".outreach-saved");
    if (savedEl) savedEl.textContent = "";
  });
  list.addEventListener("change", (e) => {
    const card = e.target.closest(".outreach-card");
    if (card && e.target.dataset.field) saveCardEdits(card);
  });
  list.addEventListener("click", (e) => {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    const card = el.closest(".outreach-card");
    const action = el.dataset.action;
    if (action === "gmail") {
      // The link opens Gmail itself; keep any edits so the dashboard matches what was sent.
      refreshGmailLink(card);
      saveCardEdits(card);
      showToast("Gmail opened. Attach your resume, send, then press Mark sent.");
      return;
    }
    e.preventDefault();
    if (action === "copy") copyOutreach(card);
    if (action === "status") setOutreachStatus(card, el.dataset.to);
    if (action === "delete") deleteOutreach(card);
  });
}
