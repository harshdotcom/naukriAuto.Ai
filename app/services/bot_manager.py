"""Launches bots as background subprocesses and tracks them.

Each run writes its stdout/stderr to ``data/mcp_runs/<run_id>.log`` and is
recorded in ``data/mcp_runs/runs.json`` so status survives dashboard / MCP
restarts. Shared by the dashboard Control Center and the MCP server.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core import settings
from app.core.paths import BASE_DIR, RUNS_DIR

STATE_FILE = RUNS_DIR / "runs.json"
MAX_TRACKED_RUNS = 40


@dataclass(frozen=True)
class BotSpec:
    script: str
    label: str
    supports_dry_run: bool
    supports_easy_only: bool = False
    max_cap: int = 200
    browser_profile: str = ""  # bots sharing a browser profile (and its sign-in) can't run at the same time


PLATFORMS: dict[str, BotSpec] = {
    "naukri": BotSpec("main.py", "Naukri", supports_dry_run=False, max_cap=500),
    "instahyre": BotSpec("instahyre_bot.py", "Instahyre", supports_dry_run=True),
    "linkedin": BotSpec("linkedin_bot.py", "LinkedIn", supports_dry_run=True, supports_easy_only=True,
                        browser_profile="linkedin"),
    "linkedin_posts": BotSpec("linkedin_posts_bot.py", "LinkedIn Hiring Posts", supports_dry_run=False,
                              browser_profile="linkedin"),
    "yc": BotSpec("yc_bot.py", "YC Work at a Startup", supports_dry_run=True, max_cap=100),
}

_LOCK = threading.Lock()
_ACTIVE: dict[str, subprocess.Popen] = {}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _load_runs() -> list[dict[str, Any]]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save_runs(runs: list[dict[str, Any]]) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(runs[-MAX_TRACKED_RUNS:], indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def tail_log(path: str | None, lines: int = 30) -> list[str]:
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read().splitlines()
        return content[-max(1, min(lines, 1000)):]
    except OSError:
        return []


def _refresh(entry: dict[str, Any]) -> bool:
    """Update a 'running' entry whose process has exited. Returns True if changed."""
    if entry.get("status") != "running":
        return False
    proc = _ACTIVE.get(entry["run_id"])
    if proc is not None:
        rc = proc.poll()
        if rc is None:
            return False
        entry.update(exit_code=rc, finished_at=_now(), status="completed" if rc == 0 else "failed")
        _ACTIVE.pop(entry["run_id"], None)
        return True
    if not _pid_alive(entry.get("pid")):
        entry.update(finished_at=entry.get("finished_at") or _now(), status="stopped")
        return True
    return False


def _refreshed_runs() -> list[dict[str, Any]]:
    runs = _load_runs()
    if any([_refresh(r) for r in runs]):
        _save_runs(runs)
    return runs


def _python_bin() -> str:
    for candidate in (BASE_DIR / ".venv" / "bin" / "python", BASE_DIR / ".venv" / "Scripts" / "python.exe"):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _build_command(spec: BotSpec, max_applications: int | None, dry_run: bool, easy_only: bool) -> list[str]:
    cmd = [_python_bin(), "-u", str(BASE_DIR / spec.script)]
    if max_applications is not None:
        cmd += ["--max", str(max(1, min(int(max_applications), spec.max_cap)))]
    if dry_run and spec.supports_dry_run:
        cmd.append("--dry-run")
    if easy_only and spec.supports_easy_only:
        cmd.append("--easy-only")
    return cmd


def start_bot_run(
    platform: str,
    max_applications: int | None = None,
    dry_run: bool = True,
    easy_only: bool = False,
) -> dict[str, Any]:
    plat = (platform or "").strip().lower()
    spec = PLATFORMS.get(plat)
    if spec is None:
        return {"ok": False, "error": f"Unsupported platform '{platform}'. Use one of: {', '.join(PLATFORMS)}."}
    dry_run = dry_run and spec.supports_dry_run

    with _LOCK:
        runs = _refreshed_runs()
        active = next((r for r in runs if r.get("platform") == plat and r.get("status") == "running"), None)
        if active:
            return {"ok": False, "error": f"A {spec.label} run is already active ({active['run_id']}).", "active_run": active}
        if spec.browser_profile:
            sharing = next(
                (r for r in runs if r.get("status") == "running"
                 and getattr(PLATFORMS.get(r.get("platform", "")), "browser_profile", "") == spec.browser_profile),
                None,
            )
            if sharing:
                other = PLATFORMS[sharing["platform"]].label
                return {
                    "ok": False,
                    "error": f"The {other} bot is running and uses the same browser sign-in. Wait for it to finish or stop it.",
                    "active_run": sharing,
                }

        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        run_id = f"{plat}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        log_path = RUNS_DIR / f"{run_id}.log"

        settings.reload()  # child inherits the latest values saved from the UI
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        cmd = _build_command(spec, max_applications, dry_run, easy_only)
        popen_kwargs: dict[str, Any] = {"start_new_session": True} if os.name != "nt" else {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        }
        with open(log_path, "w", encoding="utf-8", buffering=1) as log_file:
            try:
                proc = subprocess.Popen(
                    cmd, cwd=BASE_DIR, stdout=log_file, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, env=env, text=True, **popen_kwargs,
                )
            except Exception as exc:
                return {"ok": False, "error": f"Failed to launch {spec.label} bot: {exc}"}
        _ACTIVE[run_id] = proc

        entry = {
            "run_id": run_id,
            "platform": plat,
            "mode": "dry_run" if dry_run else "apply",
            "easy_only": bool(easy_only and spec.supports_easy_only),
            "max_applications": max_applications,
            "pid": proc.pid,
            "status": "running",
            "exit_code": None,
            "started_at": _now(),
            "finished_at": None,
            "log_path": str(log_path),
        }
        runs.append(entry)
        _save_runs(runs)
        return {"ok": True, "run": entry, "message": f"Started {spec.label} bot ({entry['mode']}), run_id={run_id}."}


def get_bot_status(run_id: str | None = None, tail_lines: int = 30) -> dict[str, Any]:
    with _LOCK:
        runs = _refreshed_runs()

    if run_id:
        target = next((r for r in runs if r.get("run_id") == run_id), None)
        if not target:
            return {"ok": False, "error": f"No bot run found with run_id='{run_id}'."}
        return {"ok": True, "run": {**target, "recent_logs": tail_log(target.get("log_path"), tail_lines)}}

    recent = [
        {**r, "recent_logs": tail_log(r.get("log_path"), min(tail_lines, 15 if r.get("status") == "running" else 8))}
        for r in reversed(runs[-10:])
    ]
    active = [r for r in recent if r.get("status") == "running"]
    return {"ok": True, "active_count": len(active), "active_runs": active, "recent_runs": recent}


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        runs = _refreshed_runs()
    return list(reversed(runs[-limit:]))


def _terminate(pid: int, proc: subprocess.Popen | None) -> None:
    def send(sig: int) -> None:
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(pid), sig)
                return
        except Exception:
            pass
        if proc is not None:
            proc.terminate() if sig == signal.SIGTERM else proc.kill()
        else:
            os.kill(pid, sig)

    def alive() -> bool:
        # poll() reaps our own child; os.kill(pid, 0) would report a zombie as alive.
        return proc.poll() is None if proc is not None else _pid_alive(pid)

    send(signal.SIGTERM)
    deadline = time.time() + 5.0
    while time.time() < deadline and alive():
        time.sleep(0.2)
    if alive():
        send(getattr(signal, "SIGKILL", signal.SIGTERM))


def stop_bot_run(run_id: str) -> dict[str, Any]:
    with _LOCK:
        runs = _load_runs()
        target = next((r for r in runs if r.get("run_id") == run_id), None)
        if not target:
            return {"ok": False, "error": f"No bot run found with run_id='{run_id}'."}
        _refresh(target)
        if target.get("status") != "running":
            _save_runs(runs)
            return {"ok": False, "error": f"Run '{run_id}' is not running (status={target.get('status')}).", "run": target}

        proc = _ACTIVE.pop(run_id, None)
        pid = target.get("pid")
        try:
            if pid and _pid_alive(pid):
                _terminate(pid, proc)
        except ProcessLookupError:
            pass
        except Exception as exc:
            return {"ok": False, "error": f"Failed to stop run '{run_id}': {exc}"}

        if proc is not None:
            try:
                target["exit_code"] = proc.wait(timeout=1.0)
            except Exception:
                target["exit_code"] = -15
        target.update(status="stopped", finished_at=_now())
        _save_runs(runs)
        return {"ok": True, "message": f"Stopped bot run '{run_id}'.", "run": target}
