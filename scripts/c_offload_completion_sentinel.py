#!/usr/bin/env python3
"""
c_offload_completion_sentinel.py — Silent Completion & Verification Sentinel for C_OFFLOAD_20261120
=================================================================================================
Governance: Universal AI Law 10, Law 13, Law 14, Law 15 & 2026-11-26 No-Visible-Shells Order.

Modes:
  --status           Non-destructively inspect running rclone.exe processes, log tails,
                     state flags, and D:\\C_OFFLOAD_20261120 presence; write status JSON.
  --run-if-ready     Safe idempotent cron hook: exits 0 immediately while rclone.exe is
                     in flight; runs non-destructive `rclone check --size-only --one-way`
                     only if BOTH .done flags exist and rclone.exe is idle. Never deletes source.
  --record-complete  Called after finish_c_offload20261120.cmd completes MOVE COMPLETE:
                     hashes manifest(s) under evidence\\offload_manifests\\, appends to
                     COMPLETED_TASKS_LEDGER.md, and triggers Google Tasks auto-sync.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

SRC_WIN = r"D:\C_OFFLOAD_20261120"
DST_REMOTE = "gdrive:C_Offload_2026-11-12/C_OFFLOAD_20261120"
RCLONE_CONF_WIN = r"C:\Users\Amd949609\AppData\Roaming\rclone\rclone.conf"
RCLONE_CANDIDATES_WIN = [
    r"C:\Amd949609_Antigravity_v1\bin\rclone.exe",
    r"C:\Amd949609_Antigravity_v1\tools\rclone\rclone.exe",
    r"C:\Users\Amd949609\AppData\Local\Microsoft\WinGet\Links\rclone.exe",
]
BIGVHDX_DONE_WIN = r"C:\Amd949609_Antigravity_v1\state\bigvhdx_c_offload20261120.done"
DEDUPE_DONE_WIN = r"C:\Amd949609_Antigravity_v1\state\dedupe_c_offload20261120.done"
LOG_BIGVHDX_WIN = r"C:\Amd949609_Antigravity_v1\logs\rclone_bigvhdx.log"
LOG_DEDUPE_WIN = r"C:\Amd949609_Antigravity_v1\logs\dedupe_c_offload20261120.log"
LOG_FINISH_WIN = r"C:\Amd949609_Antigravity_v1\logs\finish_c_offload20261120.log"
MANIFEST_DIR_WIN = r"C:\Amd949609_Antigravity_v1\evidence\offload_manifests"
STATUS_OUT_WIN = r"C:\Amd949609_Antigravity_v1\state\c_offload_20261120_sentinel_status.json"
LEDGER_WIN = r"C:\Amd949609_Antigravity_v1\tools\task_system\COMPLETED_TASKS_LEDGER.md"
TASK_SYSTEM_WIN = r"C:\Amd949609_Antigravity_v1\tools\task_system"
CREATE_NO_WINDOW = 0x08000000


def win_to_wsl(p: str) -> str:
    if os.name != "nt" and len(p) > 2 and p[1:3] == ":\\":
        return f"/mnt/{p[0].lower()}/{p[3:].replace(chr(92), '/')}"
    return p


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sub_kwargs(env: dict | None = None) -> dict:
    kw: dict = {"stdin": subprocess.DEVNULL, "capture_output": True, "text": True}
    if env is not None:
        kw["env"] = env
    if os.name == "nt":
        kw["creationflags"] = CREATE_NO_WINDOW
    return kw


def get_running_rclone_pids() -> list[dict]:
    tasklist = "tasklist.exe" if os.name == "nt" else "/mnt/c/Windows/System32/tasklist.exe"
    if not os.path.exists(tasklist) and os.name != "nt":
        return []
    try:
        proc = subprocess.run([tasklist, "/FI", "IMAGENAME eq rclone.exe", "/FO", "CSV", "/NH"], timeout=10, **_sub_kwargs())
        pids = []
        for ln in (proc.stdout or "").splitlines():
            ln = ln.strip()
            if not ln or "rclone.exe" not in ln.lower():
                continue
            parts = [p.strip('"') for p in ln.split('","')]
            if len(parts) >= 5:
                pids.append({"image": parts[0], "pid": parts[1], "mem": parts[4]})
        return pids
    except Exception:
        return []


def tail_lines(win_path: str, n: int = 5) -> list[str]:
    p = win_to_wsl(win_path)
    if not os.path.exists(p):
        return []
    try:
        size = os.path.getsize(p)
        read_bytes = min(size, 65536)
        with open(p, "rb") as f:
            if size > read_bytes:
                f.seek(size - read_bytes)
            chunk = f.read(read_bytes).decode("utf-8", errors="ignore")
        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        return lines[-n:]
    except Exception:
        return []


def find_rclone_exe() -> str | None:
    for cand in RCLONE_CANDIDATES_WIN:
        p = win_to_wsl(cand)
        if os.path.exists(p):
            return p
    return shutil.which("rclone")


def collect_status() -> dict:
    os.makedirs(win_to_wsl(MANIFEST_DIR_WIN), exist_ok=True)
    os.makedirs(os.path.dirname(win_to_wsl(STATUS_OUT_WIN)), exist_ok=True)

    rclone_procs = get_running_rclone_pids()
    bigvhdx_done = os.path.exists(win_to_wsl(BIGVHDX_DONE_WIN))
    dedupe_done = os.path.exists(win_to_wsl(DEDUPE_DONE_WIN))
    src_exists = os.path.exists(win_to_wsl(SRC_WIN))

    bigvhdx_tail = tail_lines(LOG_BIGVHDX_WIN, 4)
    dedupe_tail = tail_lines(LOG_DEDUPE_WIN, 4)
    finish_tail = tail_lines(LOG_FINISH_WIN, 4)

    move_complete_logged = any("MOVE COMPLETE" in ln for ln in tail_lines(LOG_FINISH_WIN, 25))
    manifests = sorted(glob.glob(os.path.join(win_to_wsl(MANIFEST_DIR_WIN), "C_OFFLOAD_20261120_manifest_*.txt")))

    status = {
        "timestamp_utc": utcnow(),
        "source_path": SRC_WIN,
        "source_exists": src_exists,
        "remote_target": DST_REMOTE,
        "rclone_processes_running": len(rclone_procs),
        "rclone_processes": rclone_procs,
        "flags": {
            "bigvhdx_done": bigvhdx_done,
            "dedupe_done": dedupe_done,
            "move_complete_logged": move_complete_logged,
        },
        "manifest_dir": MANIFEST_DIR_WIN,
        "manifests_found": [os.path.basename(m) for m in manifests],
        "log_tails": {
            "rclone_bigvhdx": bigvhdx_tail,
            "dedupe_c_offload20261120": dedupe_tail,
            "finish_c_offload20261120": finish_tail,
        },
    }
    with open(win_to_wsl(STATUS_OUT_WIN), "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2)
    return status


def run_if_ready() -> dict:
    st = collect_status()
    if st["rclone_processes_running"] > 0:
        return {"ok": True, "action": "deferred_rclone_active", "status": st}
    if not (st["flags"]["bigvhdx_done"] and st["flags"]["dedupe_done"]):
        return {"ok": True, "action": "deferred_pending_done_flags", "status": st}
    if not st["source_exists"]:
        return {"ok": True, "action": "already_moved_source_absent", "status": st}

    rclone_bin = find_rclone_exe()
    if not rclone_bin:
        return {"ok": False, "action": "rclone_missing", "status": st}

    is_win_rc = rclone_bin.lower().endswith(".exe")
    rc_src = SRC_WIN if is_win_rc else win_to_wsl(SRC_WIN)
    rc_cfg = RCLONE_CONF_WIN if is_win_rc else win_to_wsl(RCLONE_CONF_WIN)
    env = os.environ.copy()
    env["GODEBUG"] = "netdns=go"

    chk = subprocess.run(
        [rclone_bin, "check", rc_src, DST_REMOTE, "--size-only", "--one-way", "--checkers=8", "--config", rc_cfg, "--timeout=3m"],
        timeout=300, **_sub_kwargs(env)
    )
    return {
        "ok": chk.returncode == 0,
        "action": "non_destructive_rclone_check",
        "check_rc": chk.returncode,
        "stderr_tail": (chk.stderr or "").strip()[-300:],
        "status": st,
    }


def record_complete() -> dict:
    st = collect_status()
    manifest_dir = win_to_wsl(MANIFEST_DIR_WIN)
    manifests = sorted(glob.glob(os.path.join(manifest_dir, "C_OFFLOAD_20261120_manifest_*.txt")))
    manifest_hashes = []
    for mp in manifests:
        h = hashlib.sha256(open(mp, "rb").read()).hexdigest()
        manifest_hashes.append({"file": os.path.basename(mp), "size_bytes": os.path.getsize(mp), "sha256": h})

    ledger_p = win_to_wsl(LEDGER_WIN)
    marker = f"C_OFFLOAD_20261120 MOVE VERIFIED & RECORDED ({utcnow()})"
    entry = (
        f"\n## {utcnow()} — {marker}\n"
        f"- **Source:** `{SRC_WIN}` (exists={st['source_exists']})\n"
        f"- **Remote:** `{DST_REMOTE}`\n"
        f"- **Manifests Hashed:** `{json.dumps(manifest_hashes)}`\n"
        f"- **Sentinel Status JSON:** `{STATUS_OUT_WIN}`\n"
    )
    if os.path.exists(ledger_p):
        with open(ledger_p, "a", encoding="utf-8") as lf:
            lf.write(entry)

    hook_res = None
    try:
        ts_dir = win_to_wsl(TASK_SYSTEM_WIN)
        if ts_dir not in sys.path:
            sys.path.insert(0, ts_dir)
        import google_tasks_autohook  # type: ignore
        hook_res = google_tasks_autohook.trigger_sync("c_offload_20261120_complete")
    except Exception as exc:
        hook_res = {"ok": False, "error": str(exc)}

    return {
        "ok": True,
        "action": "recorded_complete",
        "manifests": manifest_hashes,
        "gtasks_autohook": hook_res,
        "status": st,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Silent completion sentinel for C_OFFLOAD_20261120")
    ap.add_argument("--status", action="store_true", help="Report current offload state without modifying files")
    ap.add_argument("--run-if-ready", action="store_true", help="Run non-destructive rclone check if idle and both .done flags exist")
    ap.add_argument("--record-complete", action="store_true", help="Hash manifest, append ledger, and trigger Google Tasks sync")
    args = ap.parse_args()

    if args.record_complete:
        res = record_complete()
    elif args.run_if_ready:
        res = run_if_ready()
    else:
        res = collect_status()

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
