#!/usr/bin/env python3
"""Silent cross-platform Google Tasks real-time auto-sync hook.

Provides trigger_sync(reason="", timeout=25) so task, key, quota, and backup
scripts immediately reflect updates on https://tasks.google.com/ via
sync_all_to_google_tasks.py without popping up console windows.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = 0x08000000


def _resolve_path(win_path: str, wsl_path: str) -> Path:
    if os.name == "nt":
        return Path(win_path)
    p_wsl = Path(wsl_path)
    if p_wsl.exists():
        return p_wsl
    return Path(win_path)


def _find_sync_script() -> Path | None:
    here = Path(__file__).resolve().parent / "sync_all_to_google_tasks.py"
    if here.exists():
        return here
    candidate = _resolve_path(
        r"C:\Amd949609_Antigravity_v1\tools\task_system\sync_all_to_google_tasks.py",
        "/mnt/c/Amd949609_Antigravity_v1/tools/task_system/sync_all_to_google_tasks.py",
    )
    return candidate if candidate.exists() else None


def _read_mirror_state() -> dict[str, Any]:
    mirror = _resolve_path(
        r"C:\Amd949609_Antigravity_v1\tools\task_system\google_tasks_mirror.json",
        "/mnt/c/Amd949609_Antigravity_v1/tools/task_system/google_tasks_mirror.json",
    )
    if not mirror.exists():
        return {}
    try:
        data = json.loads(mirror.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def trigger_sync(reason: str = "", timeout: int = 25) -> dict[str, Any]:
    """Run sync_all_to_google_tasks.py silently and return sync status metadata."""
    sync_script = _find_sync_script()
    if sync_script is None:
        return {
            "ok": False,
            "reason": reason,
            "returncode": None,
            "synced_remote": None,
            "error": "sync_all_to_google_tasks.py not found",
        }

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "cwd": str(sync_script.parent),
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = CREATE_NO_WINDOW

    try:
        proc = subprocess.run(
            [sys.executable, str(sync_script)],
            timeout=timeout,
            **popen_kwargs,
        )
        mirror = _read_mirror_state()
        api_sync = mirror.get("google_tasks_api_sync") if isinstance(mirror.get("google_tasks_api_sync"), dict) else {}
        synced_remote = api_sync.get("synced_remote", mirror.get("synced_remote"))
        list_title = api_sync.get("tasklist", mirror.get("list_title"))
        ok = proc.returncode == 0
        return {
            "ok": ok,
            "reason": reason,
            "returncode": proc.returncode,
            "synced_remote": synced_remote,
            "list_title": list_title,
            "stdout_tail": (proc.stdout or "").strip()[-300:],
            "stderr_tail": (proc.stderr or "").strip()[-300:],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "reason": reason,
            "returncode": None,
            "synced_remote": None,
            "error": f"sync timed out after {timeout}s",
        }
    except Exception as exc:
        return {
            "ok": False,
            "reason": reason,
            "returncode": None,
            "synced_remote": None,
            "error": str(exc),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trigger silent Google Tasks sync")
    parser.add_argument("--reason", default="cli", help="Caller tag recorded in output")
    parser.add_argument("--timeout", type=int, default=25, help="Subprocess timeout seconds")
    args = parser.parse_args(argv)
    result = trigger_sync(reason=args.reason, timeout=args.timeout)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
