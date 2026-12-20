const statusEl = document.getElementById("status");
const label = document.getElementById("label");
const detail = document.getElementById("detail");
const retry = document.getElementById("reconnect");

function render(s) {
  statusEl.className = "status " + (!s.connected ? "" : s.running ? "run" : "ok");
  retry.hidden = s.connected;
  if (!s.connected) {
    label.textContent = "Not connected";
    detail.innerHTML = "Start the dashboard with <code>python dashboard.py</code>, then set Settings → Browser to <b>My Chrome (AutoAI Bridge extension)</b>.";
  } else if (s.running) {
    label.textContent = "A bot is working";
    detail.textContent = `Bot is using ${s.tabs} tab(s) in the AutoAI window. Keep that window open and visible. Click "Cancel" on Chrome's debugging bar to stop it.`;
  } else {
    label.textContent = "Connected to dashboard";
    detail.textContent = "Ready. Start a bot from the dashboard's Control Center — it will open its own AutoAI window here.";
  }
}

function refresh() {
  chrome.runtime.sendMessage({ type: "status" }, (s) => render(s || { connected: false }));
}

retry.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "reconnect" }, () => setTimeout(refresh, 800));
});
refresh();
setInterval(refresh, 1500);
