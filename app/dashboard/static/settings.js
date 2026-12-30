/* Settings: credentials, limits, profile documents and prompts.
   The form is generated from the server's settings schema (/api/settings).
   Depends on helpers defined in app.js (api, escapeHtml, showToast, setActiveView). */

const SECTION_NOTES = {
  browser: "Google Chrome: a separate AutoAI profile per site. My Chrome: your everyday Chrome and logins through the AutoAI Bridge extension (install it from the project's extension folder; the dashboard must be running). Bundled Chromium: Playwright's test browser.",
  profile: "Your resume and the prompts the AI uses to answer recruiter questions on your behalf.",
  ai: "Groq answers recruiter questionnaires from your resume. Create a key at console.groq.com.",
  naukri: "Used to sign in to Naukri. The bot applies to recommended jobs in batches of five.",
  instahyre: "Optional — leave the credentials blank and sign in yourself in the bot's browser window.",
  linkedin: "Your LinkedIn sign-in is kept in the bot's browser profile (or your own Chrome in extension mode), so you normally sign in only once.",
  yc: "No password needed: on the first run the bot opens YC's sign-in page in its browser window. Enter your email, then open the sign-in link YC emails you in that same window (paste it into its address bar). The session is kept for next time.",
  outreach: "Used by the LinkedIn Hiring Posts bot (Control Center). It signs in with your LinkedIn settings, searches recent posts for each line below, and drafts an email from your resume for every hiring post. Drafts wait in the Post Outreach tab; nothing is sent until you press Send in Gmail.",
  email: "For Gmail, use an App Password (Google Account → Security → App passwords), not your normal password.",
  server: "Used by the MCP server and for links inside digest emails.",
};

const PROFILE_DOCS = [
  {
    key: "resume",
    label: "Resume",
    rows: 16,
    help: "Plain text. The AI reads this to answer questions like notice period, CTC or years of experience.",
  },
  {
    key: "system_prompt",
    label: "System prompt",
    rows: 10,
    help: "Rules the AI follows when answering. Keep answers short and factual.",
  },
  {
    key: "human_prompt",
    label: "Question template",
    rows: 8,
    help: "Must contain {resume}, {options} and {question}.",
  },
];

const settingsState = {
  schema: null,
  documents: null,
  section: "profile",
  saving: false,
};

function sectionReadiness(key) {
  const r = control.readiness;
  if (!r) return null;
  const docsOk = (name) => r.naukri?.checks.find((c) => c.label === name)?.ok;
  switch (key) {
    case "profile": return docsOk("Resume") && docsOk("Prompt templates");
    case "ai": return docsOk("Groq API key");
    case "browser": return r.browser?.ready;
    case "naukri": return r.naukri?.checks.find((c) => c.label.startsWith("Naukri"))?.ok;
    case "instahyre": return true;
    case "linkedin": return r.linkedin?.checks.filter((c) => c.required && c.label !== r.browser?.checks[0]?.label).every((c) => c.ok);
    case "yc": return r.yc?.checks.filter((c) => c.required && c.label !== r.browser?.checks[0]?.label).every((c) => c.ok);
    case "outreach": return r.linkedin_posts?.checks.find((c) => c.label === "Post searches")?.ok;
    case "email": return r.email?.ready;
    default: return null;
  }
}

function renderSettingsNav() {
  const nav = document.getElementById("settingsNav");
  const items = [{ key: "profile", title: "Profile & prompts" }, ...(settingsState.schema?.sections || [])];
  nav.innerHTML = items
    .map((s) => {
      const ok = sectionReadiness(s.key);
      const dot = ok === false ? `<i class="dot dot-amber" title="Needs setup"></i>` : "";
      const active = s.key === settingsState.section ? "active" : "";
      return `<button class="settings-nav-item ${active}" data-section="${escapeHtml(s.key)}">${escapeHtml(s.title)}${dot}</button>`;
    })
    .join("");
}

function fieldHtml(f) {
  const id = `set-${f.key}`;
  const help = f.help ? `<span class="field-help">${escapeHtml(f.help)}</span>` : "";
  let control;
  switch (f.kind) {
    case "secret":
      control = `
        <div class="secret-input">
          <input type="password" id="${id}" data-key="${f.key}" autocomplete="new-password"
            placeholder="${f.is_set ? "Saved — type to replace" : "Not set"}" />
          <button type="button" class="btn btn-text-sm" data-toggle-secret="${id}">Show</button>
          ${f.is_set ? `<button type="button" class="btn btn-text-sm muted-action" data-clear-secret="${f.key}">Remove</button>` : ""}
        </div>
        ${f.is_set ? `<span class="field-status"><i class="dot dot-green"></i>Saved</span>` : `<span class="field-status"><i class="dot dot-amber"></i>Not set</span>`}`;
      break;
    case "bool":
      return `
        <label class="toggle-row" for="${id}">
          <span class="toggle-text"><span class="toggle-label">${escapeHtml(f.label)}</span>${help}</span>
          <input type="checkbox" class="toggle" id="${id}" data-key="${f.key}" ${f.value === "true" ? "checked" : ""} />
        </label>`;
    case "select":
      control = `<select id="${id}" data-key="${f.key}">${(f.choices || [])
        .map((c) => `<option value="${escapeHtml(c.value)}" ${c.value === f.value ? "selected" : ""}>${escapeHtml(c.label)}</option>`)
        .join("")}</select>`;
      break;
    case "textarea":
      // Grow to fit the saved value (long URLs wrap), between 3 and 8 rows.
      control = `<textarea id="${id}" data-key="${f.key}" rows="${Math.min(8, Math.max(3, String(f.value || "").split("\n").reduce((n, line) => n + Math.ceil((line.length || 1) / 90), 0)))}">${escapeHtml(f.value)}</textarea>`;
      break;
    case "number":
      control = `<input type="number" id="${id}" data-key="${f.key}" value="${escapeHtml(f.value)}"
        ${f.min != null ? `min="${f.min}"` : ""} ${f.max != null ? `max="${f.max}"` : ""} placeholder="${escapeHtml(f.default)}" />`;
      break;
    default: {
      const type = f.kind === "email" ? "email" : f.kind === "url" ? "url" : "text";
      control = `<input type="${type}" id="${id}" data-key="${f.key}" value="${escapeHtml(f.value)}" placeholder="${escapeHtml(f.default)}" />`;
    }
  }
  return `<div class="form-group"><label for="${id}">${escapeHtml(f.label)}</label>${control}${help}</div>`;
}

function renderSettingsSection() {
  const panel = document.getElementById("settingsPanel");
  const key = settingsState.section;
  const note = SECTION_NOTES[key] ? `<p class="muted">${escapeHtml(SECTION_NOTES[key])}</p>` : "";

  if (key === "profile") {
    const docs = settingsState.documents || {};
    panel.innerHTML = `
      <div class="section-intro-tight"><h2>Profile &amp; prompts</h2>${note}</div>
      ${PROFILE_DOCS.map((d) => `
        <div class="doc-editor" data-doc="${d.key}">
          <div class="doc-editor-head">
            <label for="doc-${d.key}">${escapeHtml(d.label)}</label>
            <span class="field-help" data-doc-count="${d.key}">${(docs[d.key] || "").length.toLocaleString()} characters</span>
          </div>
          <textarea id="doc-${d.key}" class="doc-textarea" rows="${d.rows}" spellcheck="false">${escapeHtml(docs[d.key] || "")}</textarea>
          <div class="doc-editor-foot">
            <span class="field-help">${escapeHtml(d.help)}</span>
            <button class="btn btn-primary btn-sm" data-save-doc="${d.key}" disabled>Save</button>
          </div>
        </div>`).join("")}`;
    return;
  }

  const section = settingsState.schema?.sections.find((s) => s.key === key);
  if (!section) {
    panel.innerHTML = `<p class="muted">Unknown section.</p>`;
    return;
  }
  const extra = key === "email"
    ? `<button type="button" class="btn btn-text-sm" data-view-link="email">Preview &amp; send a digest →</button>`
    : "";
  panel.innerHTML = `
    <form id="settingsForm" class="settings-form" autocomplete="off">
      <div class="section-intro-tight"><h2>${escapeHtml(section.title)}</h2>${note}</div>
      <div class="settings-fields">${section.fields.map(fieldHtml).join("")}</div>
      <div class="settings-actions">
        <button type="submit" class="btn btn-primary btn-sm" id="saveSettingsBtn" disabled>Save changes</button>
        <button type="button" class="btn btn-ghost btn-sm" id="resetSettingsBtn" disabled>Discard</button>
        ${extra}
        <span class="field-help settings-path">Saved to <code>.env</code></span>
      </div>
    </form>`;
}

function currentSectionFields() {
  return settingsState.schema?.sections.find((s) => s.key === settingsState.section)?.fields || [];
}

function collectSettingsChanges() {
  const values = {};
  for (const f of currentSectionFields()) {
    const el = document.getElementById(`set-${f.key}`);
    if (!el) continue;
    if (f.kind === "secret") {
      if (el.value.trim()) values[f.key] = el.value;
    } else if (f.kind === "bool") {
      const v = el.checked ? "true" : "false";
      if (v !== f.value) values[f.key] = v;
    } else if (el.value !== f.value) {
      values[f.key] = el.value;
    }
  }
  return values;
}

function updateSettingsDirtyState() {
  const dirty = Object.keys(collectSettingsChanges()).length > 0;
  const save = document.getElementById("saveSettingsBtn");
  const reset = document.getElementById("resetSettingsBtn");
  if (save) save.disabled = !dirty || settingsState.saving;
  if (reset) reset.disabled = !dirty;
}

async function saveSettings(values, clear = []) {
  settingsState.saving = true;
  updateSettingsDirtyState();
  try {
    const res = await api("/api/settings", { method: "PUT", body: JSON.stringify({ values, clear }) });
    settingsState.schema = res;
    showToast(res.changed.length ? `Saved ${res.changed.length} setting${res.changed.length === 1 ? "" : "s"}.` : "No changes to save.");
    await refreshSetupStatus();
    renderSettingsSection();
  } catch (err) {
    showToast(err.message);
  } finally {
    settingsState.saving = false;
    updateSettingsDirtyState();
  }
}

async function saveDocument(name) {
  const textarea = document.getElementById(`doc-${name}`);
  const btn = document.querySelector(`[data-save-doc="${name}"]`);
  btn.disabled = true;
  btn.textContent = "Saving…";
  try {
    await api(`/api/profile/${name}`, { method: "PUT", body: JSON.stringify({ content: textarea.value }) });
    settingsState.documents[name] = textarea.value;
    showToast("Saved.");
    await refreshSetupStatus();
  } catch (err) {
    showToast(err.message);
    btn.disabled = false;
  } finally {
    btn.textContent = "Save";
  }
}

async function refreshSetupStatus() {
  control.readiness = await api("/api/readiness");
  renderSettingsNav();
  if (typeof loadIntegrations === "function") loadIntegrations();
}

async function loadSettings() {
  const [schema, profile, readiness] = await Promise.all([
    api("/api/settings"),
    api("/api/profile"),
    api("/api/readiness"),
  ]);
  settingsState.schema = schema;
  settingsState.documents = profile.documents;
  control.readiness = readiness;
  renderSettingsNav();
  renderSettingsSection();
}

function openSettingsSection(key) {
  settingsState.section = key || "profile";
  setActiveView("settings");
}

function bindSettingsEvents() {
  document.getElementById("settingsNav").addEventListener("click", (e) => {
    const item = e.target.closest(".settings-nav-item");
    if (!item) return;
    if (Object.keys(collectSettingsChanges()).length && !window.confirm("Discard unsaved changes?")) return;
    settingsState.section = item.dataset.section;
    renderSettingsNav();
    renderSettingsSection();
  });

  const panel = document.getElementById("settingsPanel");

  panel.addEventListener("input", (e) => {
    if (e.target.matches(".doc-textarea")) {
      const name = e.target.id.replace("doc-", "");
      document.querySelector(`[data-save-doc="${name}"]`).disabled = e.target.value === (settingsState.documents[name] || "");
      document.querySelector(`[data-doc-count="${name}"]`).textContent = `${e.target.value.length.toLocaleString()} characters`;
      return;
    }
    updateSettingsDirtyState();
  });
  panel.addEventListener("change", updateSettingsDirtyState);

  panel.addEventListener("submit", (e) => {
    e.preventDefault();
    const values = collectSettingsChanges();
    if (Object.keys(values).length) saveSettings(values);
  });

  panel.addEventListener("click", (e) => {
    const t = e.target;
    if (t.dataset.saveDoc) saveDocument(t.dataset.saveDoc);
    if (t.id === "resetSettingsBtn") {
      renderSettingsSection();
    }
    if (t.dataset.toggleSecret) {
      const input = document.getElementById(t.dataset.toggleSecret);
      input.type = input.type === "password" ? "text" : "password";
      t.textContent = input.type === "password" ? "Show" : "Hide";
    }
    if (t.dataset.clearSecret && window.confirm("Remove this saved value?")) {
      saveSettings({}, [t.dataset.clearSecret]);
    }
    if (t.dataset.viewLink) setActiveView(t.dataset.viewLink);
  });
}
