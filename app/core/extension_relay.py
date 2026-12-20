"""Relay between a bot (Playwright speaking CDP) and the AutoAI Bridge extension.

Hosted by the dashboard on ``ws://127.0.0.1:8789``:

* ``/extension`` — the AutoAI Bridge extension connects here (only that
  extension: the WebSocket ``Origin`` must be its fixed ID).
* ``/cdp?token=…`` — one bot at a time connects here with
  ``chromium.connect_over_cdp``. Browser pages are refused (they always send an
  ``Origin``), and the token is only readable from ``data/extension_bridge.json``.

Playwright expects a whole browser; the extension can only debug individual
tabs. The relay answers the browser-level commands itself (version, auto-attach,
create/close target) and forwards page-level commands to the extension, which
runs them with ``chrome.debugger`` in the tabs it opened for the bot.
"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import secrets
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from app.core.paths import DATA_DIR

HOST = "127.0.0.1"
PORT = 8789
EXTENSION_ID = "obckpgpnefpblmbdaimellhphcbmhllp"  # fixed by the "key" in extension/manifest.json
STATE_PATH = DATA_DIR / "extension_bridge.json"
BROWSER_TARGET_ID = "autoai-bridge-browser"
DEFAULT_CONTEXT_ID = "autoai-bridge-default-context"
EXTENSION_TIMEOUT = 60.0

# Browser-level commands Playwright may send that have no tab-level equivalent; safe to acknowledge.
_ACKNOWLEDGE = {
    "Browser.setDownloadBehavior",
    "Browser.grantPermissions",
    "Browser.resetPermissions",
    "Browser.setPermission",
    "Target.setDiscoverTargets",
    "Browser.close",  # never close the user's own Chrome
}


class ExtensionError(RuntimeError):
    pass


# ---------------------------------------------------------------- state file (shared with bot processes)

def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def read_state() -> dict[str, Any] | None:
    """Relay status as last written by the dashboard, or None if no relay is running."""
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    return state if _pid_alive(int(state.get("pid") or 0)) else None


# ---------------------------------------------------------------- relay

class Relay:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(24)
        self.extension: ServerConnection | None = None
        self.extension_info: dict[str, Any] = {}
        self.client: ServerConnection | None = None
        self._next_id = 0
        # id → Future (relay's own calls) or the bot's original message (forwarded CDP command,
        # answered inline so replies keep Chrome's ordering relative to events)
        self._pending: dict[int, asyncio.Future | dict[str, Any]] = {}
        self._tab_sessions: dict[int, str] = {}  # tabId → session id given to Playwright
        self._tab_targets: dict[int, dict[str, Any]] = {}  # tabId → targetInfo
        self._child_sessions: dict[str, int] = {}  # Chrome child session (iframe/worker) → tabId

    # -- state

    def write_state(self) -> None:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "pid": os.getpid(),
            "port": PORT,
            "token": self.token,
            "extension_connected": self.extension is not None,
            "extension_version": self.extension_info.get("version", ""),
            "busy": self.client is not None,
        }), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, STATE_PATH)

    # -- routing

    async def handler(self, ws: ServerConnection) -> None:
        url = urlparse(ws.request.path)
        if url.path == "/extension":
            await self._serve_extension(ws)
        elif url.path == "/cdp":
            await self._serve_client(ws, parse_qs(url.query))
        else:
            await ws.close(1008, "Unknown path")

    # -- extension side

    async def _serve_extension(self, ws: ServerConnection) -> None:
        if ws.request.headers.get("Origin") != f"chrome-extension://{EXTENSION_ID}":
            await ws.close(1008, "Only the AutoAI Bridge extension may connect")
            return
        if self.extension is not None:
            await self.extension.close(1000, "Replaced by a newer connection")
        self.extension = ws
        self.write_state()
        print("🔌 AutoAI Bridge extension connected.", flush=True)
        pinger = asyncio.create_task(self._ping(ws))
        try:
            async for raw in ws:
                await self._on_extension_message(json.loads(raw))
        except (ConnectionClosed, json.JSONDecodeError):
            pass
        finally:
            pinger.cancel()
            if self.extension is ws:
                self.extension = None
                self.extension_info = {}
                for entry in self._pending.values():
                    if isinstance(entry, asyncio.Future) and not entry.done():
                        entry.set_exception(ExtensionError("Extension disconnected"))
                self._pending.clear()
                if self.client is not None:
                    await self.client.close(1011, "AutoAI Bridge extension disconnected")
                self.write_state()
                print("🔌 AutoAI Bridge extension disconnected.", flush=True)

    async def _ping(self, ws: ServerConnection) -> None:
        # App-level messages keep the extension's service worker awake.
        while True:
            await asyncio.sleep(20)
            try:
                await ws.send(json.dumps({"event": "ping"}))
            except ConnectionClosed:
                return

    async def _on_extension_message(self, msg: dict[str, Any]) -> None:
        if "id" in msg:
            entry = self._pending.pop(msg["id"], None)
            if isinstance(entry, asyncio.Future):
                if not entry.done():
                    if "error" in msg:
                        entry.set_exception(ExtensionError(msg["error"]))
                    else:
                        entry.set_result(msg.get("result") or {})
            elif entry is not None:
                await self._reply(entry, msg.get("result"), msg.get("error"))
            return
        event = msg.get("event")
        if event == "hello":
            self.extension_info = msg
            self.write_state()
        elif event == "cdp":
            await self._on_tab_event(msg)
        elif event == "tabAttached":
            await self._announce_tab(msg["tabId"], msg["targetInfo"])
        elif event == "tabDetached":
            await self._forget_tab(msg["tabId"])

    async def _send_extension(self, method: str, params: dict[str, Any], waiter: asyncio.Future | dict[str, Any]) -> None:
        if self.extension is None:
            raise ExtensionError("AutoAI Bridge extension is not connected")
        self._next_id += 1
        self._pending[self._next_id] = waiter
        await self.extension.send(json.dumps({"id": self._next_id, "method": method, "params": params}))

    async def _call_extension(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        fut = asyncio.get_running_loop().create_future()
        await self._send_extension(method, params, fut)
        return await asyncio.wait_for(fut, EXTENSION_TIMEOUT)

    # -- tabs ↔ Playwright sessions

    async def _emit(self, message: dict[str, Any]) -> None:
        if self.client is not None:
            try:
                await self.client.send(json.dumps(message))
            except ConnectionClosed:
                pass

    async def _announce_tab(self, tab_id: int, target_info: dict[str, Any]) -> None:
        info = {**target_info, "attached": True, "browserContextId": target_info.get("browserContextId") or DEFAULT_CONTEXT_ID}
        session_id = f"autoai-tab-{tab_id}"
        self._tab_sessions[tab_id] = session_id
        self._tab_targets[tab_id] = info
        await self._emit({
            "method": "Target.attachedToTarget",
            "params": {"sessionId": session_id, "targetInfo": info, "waitingForDebugger": False},
        })

    async def _forget_tab(self, tab_id: int) -> None:
        session_id = self._tab_sessions.pop(tab_id, None)
        info = self._tab_targets.pop(tab_id, None)
        for child in [s for s, t in self._child_sessions.items() if t == tab_id]:
            del self._child_sessions[child]
        if session_id:
            await self._emit({
                "method": "Target.detachedFromTarget",
                "params": {"sessionId": session_id, "targetId": (info or {}).get("targetId", "")},
            })

    async def _on_tab_event(self, msg: dict[str, Any]) -> None:
        tab_id, child, method, params = msg["tabId"], msg.get("sessionId"), msg["method"], msg.get("params") or {}
        if method == "Target.attachedToTarget" and params.get("sessionId"):
            self._child_sessions[params["sessionId"]] = tab_id
        elif method == "Target.detachedFromTarget" and params.get("sessionId"):
            self._child_sessions.pop(params["sessionId"], None)
        session_id = child or self._tab_sessions.get(tab_id)
        if session_id:
            await self._emit({"method": method, "params": params, "sessionId": session_id})

    def _tab_for_session(self, session_id: str) -> tuple[int, str | None] | None:
        for tab_id, sid in self._tab_sessions.items():
            if sid == session_id:
                return tab_id, None
        if session_id in self._child_sessions:
            return self._child_sessions[session_id], session_id
        return None

    # -- bot (Playwright) side

    async def _serve_client(self, ws: ServerConnection, query: dict[str, list[str]]) -> None:
        if ws.request.headers.get("Origin"):
            await ws.close(1008, "Browser pages may not connect")
            return
        if not secrets.compare_digest((query.get("token") or [""])[0], self.token):
            await ws.close(1008, "Invalid token")
            return
        if self.extension is None:
            await ws.close(1013, "AutoAI Bridge extension is not connected")
            return
        if self.client is not None:
            await ws.close(1013, "Another AutoAI run is already using your Chrome")
            return
        self.client = ws
        self.write_state()
        try:
            async for raw in ws:
                await self._on_client_message(json.loads(raw))
        except (ConnectionClosed, json.JSONDecodeError):
            pass
        finally:
            self.client = None
            self._tab_sessions.clear()
            self._tab_targets.clear()
            self._child_sessions.clear()
            if self.extension is not None:
                try:
                    await self._call_extension("detachAll", {})
                except Exception:
                    pass
            self.write_state()

    async def _reply(self, msg: dict[str, Any], result: dict[str, Any] | None = None, error: str | None = None) -> None:
        out: dict[str, Any] = {"id": msg["id"]}
        if msg.get("sessionId"):
            out["sessionId"] = msg["sessionId"]
        if error is not None:
            out["error"] = {"code": -32000, "message": error}
        else:
            out["result"] = result or {}
        await self._emit(out)

    async def _on_client_message(self, msg: dict[str, Any]) -> None:
        session_id = msg.get("sessionId")
        if not session_id:
            try:
                await self._reply(msg, await self._browser_command(msg["method"], msg.get("params") or {}))
            except Exception as e:
                await self._reply(msg, error=str(e))
            return

        route = self._tab_for_session(session_id)
        if route is None:
            await self._reply(msg, error=f"Unknown session {session_id}")
            return
        tab_id, child = route
        params = {"tabId": tab_id, "method": msg["method"], "params": msg.get("params") or {}}
        if child:
            params["sessionId"] = child
        try:
            # Sent in arrival order; the reply is emitted when the extension answers (see above).
            await self._send_extension("cdp", params, msg)
        except (ExtensionError, ConnectionClosed) as e:
            await self._reply(msg, error=str(e))

    async def _browser_command(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "Browser.getVersion":
            info = self.extension_info
            return {
                "protocolVersion": "1.3",
                "product": info.get("product") or "Chrome/0",
                "revision": "",
                "userAgent": info.get("userAgent", ""),
                "jsVersion": "",
            }
        if method == "Target.setAutoAttach":
            if not self._tab_sessions:  # first attach: open the bot's AutoAI window
                created = await self._call_extension("createTab", {"url": "about:blank"})
                await self._announce_tab(created["tabId"], created["targetInfo"])
            return {}
        if method == "Target.getTargetInfo":
            target_id = params.get("targetId")
            for info in self._tab_targets.values():
                if info.get("targetId") == target_id:
                    return {"targetInfo": info}
            return {"targetInfo": {"targetId": BROWSER_TARGET_ID, "type": "browser", "title": "", "url": "",
                                   "attached": True, "canAccessOpener": False}}
        if method == "Target.getTargets":
            return {"targetInfos": list(self._tab_targets.values())}
        if method == "Target.createTarget":
            created = await self._call_extension("createTab", {"url": params.get("url") or "about:blank"})
            await self._announce_tab(created["tabId"], created["targetInfo"])
            return {"targetId": created["targetInfo"]["targetId"]}
        if method == "Target.closeTarget":
            tab_id = next((t for t, i in self._tab_targets.items() if i.get("targetId") == params.get("targetId")), None)
            if tab_id is None:
                return {"success": False}
            await self._call_extension("closeTab", {"tabId": tab_id})
            await self._forget_tab(tab_id)
            return {"success": True}
        if method in _ACKNOWLEDGE:
            return {}
        raise ExtensionError(f"{method} is not supported through the AutoAI Bridge extension")


# ---------------------------------------------------------------- lifecycle

_relay: Relay | None = None


def _cleanup() -> None:
    state = read_state()
    if state and state.get("pid") == os.getpid():
        STATE_PATH.unlink(missing_ok=True)


async def _run(started: threading.Event) -> None:
    global _relay
    relay = Relay()
    try:
        server = await serve(relay.handler, HOST, PORT, max_size=64 * 1024 * 1024, ping_interval=20)
    except OSError as e:
        print(f"⚠️ AutoAI Bridge relay could not start on {HOST}:{PORT} ({e}). "
              "Extension mode is unavailable in this dashboard.", flush=True)
        started.set()
        return
    _relay = relay
    relay.write_state()
    atexit.register(_cleanup)
    print(f"🔌 AutoAI Bridge relay listening on ws://{HOST}:{PORT} (waiting for the Chrome extension).", flush=True)
    started.set()
    async with server:
        await server.serve_forever()


def start_in_background() -> None:
    """Start the relay on a daemon thread (called by the dashboard)."""
    started = threading.Event()
    threading.Thread(target=lambda: asyncio.run(_run(started)), name="autoai-bridge-relay", daemon=True).start()
    started.wait(timeout=5)
