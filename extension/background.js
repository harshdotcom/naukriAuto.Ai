/* AutoAI Bridge — service worker.
 *
 * Connects to the AutoAI dashboard's relay on this computer and executes the
 * Chrome DevTools Protocol commands a bot sends, but only in tabs this
 * extension opened for the bot (inside a dedicated "AutoAI" window) and tabs
 * those pages open themselves. Your other tabs are never attached.
 *
 * Relay → extension:  {id, method, params}       method: createTab | closeTab | cdp | detachAll
 * Extension → relay:  {id, result} | {id, error}
 *                     {event: hello | cdp | tabAttached | tabDetached | pong, ...}
 */

const RELAY_URL = "ws://127.0.0.1:8789/extension";
const PROTOCOL_VERSION = "1.3";

let ws = null;
let botWindowId = null;
let mainTabId = null;
const botTabs = new Set(); // tabs with the debugger attached for the bot
const ownTabs = new Set(); // tabs created on the relay's request (not popups)

// ---------------------------------------------------------------- connection

function isOpen() {
  return ws && ws.readyState === WebSocket.OPEN;
}

function send(message) {
  if (isOpen()) ws.send(JSON.stringify(message));
}

function connect() {
  if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
  let socket;
  try {
    socket = new WebSocket(RELAY_URL);
  } catch {
    return;
  }
  ws = socket;
  socket.onopen = () => {
    const chromeVersion = (/Chrome\/([\d.]+)/.exec(navigator.userAgent) || [])[1] || "";
    send({
      event: "hello",
      version: chrome.runtime.getManifest().version,
      userAgent: navigator.userAgent,
      product: `Chrome/${chromeVersion}`,
    });
    updateBadge();
  };
  socket.onmessage = (e) => onRelayMessage(e.data);
  socket.onclose = () => {
    if (ws === socket) ws = null;
    detachAll();
    updateBadge();
    setTimeout(connect, 3000);
  };
  socket.onerror = () => {}; // onclose follows; nothing listening is normal when the dashboard is stopped
}

// Service workers sleep when idle; the alarm wakes us to reconnect.
chrome.alarms.create("autoai-reconnect", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "autoai-reconnect") connect();
});
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();

function updateBadge() {
  const running = botTabs.size > 0;
  const text = !isOpen() ? "" : running ? "RUN" : "ON";
  chrome.action.setBadgeText({ text });
  chrome.action.setBadgeBackgroundColor({ color: running ? "#b7361c" : "#2f5d40" });
}

// ---------------------------------------------------------------- relay → extension

async function onRelayMessage(raw) {
  let msg;
  try {
    msg = JSON.parse(raw);
  } catch {
    return;
  }
  if (msg.event === "ping") {
    send({ event: "pong" });
    return;
  }
  if (msg.id === undefined) return;
  try {
    const result = await handle(msg.method, msg.params || {});
    send({ id: msg.id, result: result ?? {} });
  } catch (err) {
    send({ id: msg.id, error: String((err && err.message) || err) });
  }
}

async function handle(method, params) {
  switch (method) {
    case "createTab":
      return createTab(params.url || "about:blank");
    case "closeTab":
      if (!botTabs.has(params.tabId) && !ownTabs.has(params.tabId)) throw new Error("Not an AutoAI tab");
      await chrome.tabs.remove(params.tabId);
      if (mainTabId !== null && params.tabId !== mainTabId) {
        chrome.tabs.update(mainTabId, { active: true }).catch(() => {});
      }
      return { success: true };
    case "cdp": {
      if (!botTabs.has(params.tabId)) throw new Error(`Tab ${params.tabId} is not attached`);
      const target = params.sessionId ? { tabId: params.tabId, sessionId: params.sessionId } : { tabId: params.tabId };
      return chrome.debugger.sendCommand(target, params.method, params.params || {});
    }
    case "detachAll":
      await detachAll();
      return {};
    default:
      throw new Error(`Unknown method ${method}`);
  }
}

async function createTab(url) {
  let tab;
  if (botWindowId !== null) {
    try {
      tab = await chrome.tabs.create({ windowId: botWindowId, url, active: true });
    } catch {
      botWindowId = null; // the AutoAI window was closed
    }
  }
  if (!tab) {
    const win = await chrome.windows.create({ url, focused: true, type: "normal", width: 1366, height: 900 });
    botWindowId = win.id;
    tab = win.tabs[0];
  }
  ownTabs.add(tab.id);
  if (mainTabId === null) mainTabId = tab.id;
  const targetInfo = await attach(tab.id);
  return { tabId: tab.id, targetInfo };
}

async function attach(tabId) {
  await chrome.debugger.attach({ tabId }, PROTOCOL_VERSION);
  botTabs.add(tabId);
  updateBadge();
  const { targetInfo } = await chrome.debugger.sendCommand({ tabId }, "Target.getTargetInfo");
  return targetInfo;
}

async function detachAll() {
  const tabs = [...botTabs];
  botTabs.clear();
  ownTabs.clear();
  mainTabId = null;
  botWindowId = null;
  await Promise.all(tabs.map((tabId) => chrome.debugger.detach({ tabId }).catch(() => {})));
  updateBadge();
}

// ---------------------------------------------------------------- browser → relay

chrome.debugger.onEvent.addListener((source, method, params) => {
  if (!botTabs.has(source.tabId)) return;
  send({ event: "cdp", tabId: source.tabId, sessionId: source.sessionId, method, params });
});

chrome.debugger.onDetach.addListener((source, reason) => {
  if (!botTabs.delete(source.tabId)) return;
  ownTabs.delete(source.tabId);
  if (source.tabId === mainTabId) mainTabId = null;
  send({ event: "tabDetached", tabId: source.tabId, reason });
  updateBadge();
});

// Tabs a bot page opens (new-tab links, window.open) or any tab opened inside
// the AutoAI window belong to the bot too — attach them so the bot can see them.
chrome.tabs.onCreated.addListener((tab) => {
  if (!isOpen() || botTabs.size === 0) return;
  const fromBot = (tab.openerTabId !== undefined && botTabs.has(tab.openerTabId)) ||
    (botWindowId !== null && tab.windowId === botWindowId);
  if (!fromBot) return;
  // Give createTab a moment to claim tabs it opened itself.
  setTimeout(async () => {
    if (ownTabs.has(tab.id) || botTabs.has(tab.id)) return;
    try {
      const targetInfo = await attach(tab.id);
      send({ event: "tabAttached", tabId: tab.id, targetInfo });
    } catch {
      // Tab closed before we could attach, or a page Chrome doesn't allow (chrome://)
    }
  }, 250);
});

// ---------------------------------------------------------------- popup

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg && msg.type === "status") {
    reply({ connected: isOpen(), running: botTabs.size > 0, tabs: botTabs.size });
  } else if (msg && msg.type === "reconnect") {
    connect();
    reply({ ok: true });
  }
});
