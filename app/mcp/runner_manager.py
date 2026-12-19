import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Any

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNS_DIR = os.path.join(BASE_DIR, "data", "mcp_runs")
STATE_FILE = os.path.join(RUNS_DIR, "runs.json")

_LOCK = threading.Lock()
_ACTIVE_PROCS: dict[str, subprocess.Popen[str]] = {}


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure_dirs() -> None:
    os.makedirs(RUNS_DIR, exist_ok=True)


def _load_runs() -> list[dict[str, Any]]:
    _ensure_dirs()
    if not os.path.isfile(STATE_FILE):
        return []
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_runs(runs: list[dict[str, Any]]) -> None:
    _ensure_dirs()
    trimmed = runs[-40:]
    tmp_path = f"{STATE_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, indent=2)
    os.replace(tmp_path, STATE_FILE)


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


def _tail_file(path: str, lines: int = 30) -> list[str]:
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read().splitlines()
        return content[-max(1, min(lines, 200)):]
    except Exception:
        return []


def _refresh_run_state(entry: dict[str, Any]) -> bool:
    """Update status if a tracked subprocess exited. Returns True if changed."""
    if entry.get("status") != "running":
        return False
    run_id = entry["run_id"]
    proc = _ACTIVE_PROCS.get(run_id)
    if proc is not None:
        rc = proc.poll()
        if rc is None:
            return False
        entry["exit_code"] = rc
        entry["finished_at"] = _now_iso()
        entry["status"] = "completed" if rc == 0 else "failed"
        _ACTIVE_PROCS.pop(run_id, None)
        return True

    if not _pid_alive(entry.get("pid")):
        entry["finished_at"] = entry.get("finished_at") or _now_iso()
        entry["status"] = "stopped"
        return True
    return False


def _python_bin() -> str:
    venv_py = os.path.join(BASE_DIR, ".venv", "bin", "python")
    if os.path.isfile(venv_py):
        return venv_py
    venv_py_win = os.path.join(BASE_DIR, ".venv", "Scripts", "python.exe")
    if os.path.isfile(venv_py_win):
        return venv_py_win
    return sys.executable


def start_bot_run(
    platform: str,
    max_applications: int | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    plat = platform.strip().lower()
    if plat not in {"naukri", "instahyre"}:
        return {"ok": False, "error": f"Unsupported platform '{platform}'. Use 'naukri' or 'instahyre'."}

    with _LOCK:
        runs = _load_runs()
        changed = False
        for entry in runs:
            if _refresh_run_state(entry):
                changed = True
            if entry.get("platform") == plat and entry.get("status") == "running":
                if changed:
                    _save_runs(runs)
                return {
                    "ok": False,
                    "error": f"A {plat} bot run is already active (run_id={entry['run_id']}, pid={entry.get('pid')}).",
                    "active_run": entry,
                }

        _ensure_dirs()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_id = f"{plat}_{stamp}"
        log_path = os.path.join(RUNS_DIR, f"{run_id}.log")

        py = _python_bin()
        if plat == "naukri":
            cmd = [py, "-u", os.path.join(BASE_DIR, "main.py")]
            mode = "apply"
        else:
            cmd = [py, "-u", os.path.join(BASE_DIR, "instahyre_bot.py")]
            if max_applications is not None:
                cap = max(1, min(int(max_applications), 100))
                cmd.extend(["--max", str(cap)])
            if dry_run:
                cmd.append("--dry-run")
            mode = "dry_run" if dry_run else "apply"

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        log_file = open(log_path, "w", encoding="utf-8", buffering=1)
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=BASE_DIR,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                text=True,
                start_new_session=True,
            )
        except Exception as exc:
            log_file.close()
            return {"ok": False, "error": f"Failed to launch {plat} bot: {exc}"}

        # Close parent's handle safely — child inherits the open descriptor.
        log_file.close()
        _ACTIVE_PROCS[run_id] = proc

        entry = {
            "run_id": run_id,
            "platform": plat,
            "mode": mode,
            "max_applications": max_applications if plat == "instahyre" else None,
            "pid": proc.pid,
            "status": "running",
            "exit_code": None,
            "started_at": _now_iso(),
            "finished_at": None,
            "log_path": log_path,
        }
        runs.append(entry)
        _save_runs(runs)

        return {
            "ok": True,
            "run": entry,
            "message": (
                f"Started {plat} bot in {mode} mode (run_id={run_id}). "
                "Use get_bot_status to monitor progress and logs."
            ),
        }


def get_bot_status(run_id: str | None = None, tail_lines: int = 30) -> dict[str, Any]:
    with _LOCK:
        runs = _load_runs()
        changed = False
        for entry in runs:
            if _refresh_run_state(entry):
                changed = True
        if changed:
            _save_runs(runs)

        if run_id:
            target = next((r for r in runs if r.get("run_id") == run_id), None)
            if not target:
                return {"ok": False, "error": f"No bot run found with run_id='{run_id}'."}
            return {
                "ok": True,
                "run": {
                    **target,
                    "recent_logs": _tail_file(target.get("log_path", ""), lines=tail_lines),
                },
            }

        recent = []
        for r in reversed(runs[-10:]):
            recent.append({
                **r,
                "recent_logs": _tail_file(r.get("log_path", ""), lines=min(tail_lines, 15))
                if r.get("status") == "running"
                else _tail_file(r.get("log_path", ""), lines=min(tail_lines, 8)),
            })
        active = [r for r in recent if r.get("status") == "running"]
        return {
            "ok": True,
            "active_count": len(active),
            "active_runs": active,
            "recent_runs": recent,
        }


def stop_bot_run(run_id: str) -> dict[str, Any]:
    with _LOCK:
        runs = _load_runs()
        target = next((r for r in runs if r.get("run_id") == run_id), None)
        if not target:
            return {"ok": False, "error": f"No bot run found with run_id='{run_id}'."}

        _refresh_run_state(target)
        if target.get("status") != "running":
            _save_runs(runs)
            return {
                "ok": False,
                "error": f"Run '{run_id}' is not running (status={target.get('status')}).",
                "run": target,
            }

        pid = target.get("pid")
        proc = _ACTIVE_PROCS.pop(run_id, None)
        try:
            if pid and _pid_alive(pid):
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except Exception:
                    if proc:
                        proc.terminate()
                    else:
                        os.kill(pid, signal.SIGTERM)

                deadline = time.time() + 5.0
                while time.time() < deadline and _pid_alive(pid):
                    time.sleep(0.2)

                if _pid_alive(pid):
                    try:
                        os.killpg(os.getpgid(pid), signal.SIGKILL)
                    except Exception:
                        os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception as exc:
            return {"ok": False, "error": f"Failed to stop run '{run_id}': {exc}"}

        if proc is not None:
            try:
                target["exit_code"] = proc.wait(timeout=1.0)
            except Exception:
                target["exit_code"] = -15

        target["status"] = "stopped"
        target["finished_at"] = _now_iso()
        _save_runs(runs)

        return {
            "ok": True,
            "message": f"Stopped bot run '{run_id}'.",
            "run": target,
        }
