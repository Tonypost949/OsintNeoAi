#!/usr/bin/env python3
"""
git_delta_bundle_offload.py — Incremental Delta Git Bundle Offload via rclone
===========================================================================
Enforces Universal AI Law 10, Law 14, Law 15, and the 2026-11-26 No-Visible-Shells Order.

Generates compact incremental `git bundle` files (<base>..main) instead of multi-GB
full repo bundles, verifies them with `git bundle verify`, uploads them to
Google Drive (`gdrive:Sharedall/OsintNeoAi_archive/delta_bundles/`) via rclone,
verifies remote byte size/hash via `rclone lsjson`, appends to an immutable
JSONL manifest, and advances the cursor only after verified upload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

DEFAULT_BASE_COMMIT = "eb92fe7da4dda817531acca3b699cb39e1b0b98e"
REPO_WIN = r"C:\OsintNeoAi"
CURSOR_WIN = r"C:\Amd949609_Antigravity_v1\state\osintneoai_delta_bundle_cursor.json"
BUNDLE_DIR_WIN = r"C:\Amd949609_Antigravity_v1\backups\delta_bundles"
MANIFEST_WIN = r"C:\Amd949609_Antigravity_v1\evidence\offload_manifests\osintneoai_delta_bundle_manifest.jsonl"
RCLONE_CONF_WIN = r"C:\Users\Amd949609\AppData\Roaming\rclone\rclone.conf"
REMOTE_DIR = "gdrive:Sharedall/OsintNeoAi_archive/delta_bundles"
GIT_EXE_WIN = r"C:\Program Files\Git\cmd\git.exe"
RCLONE_CANDIDATES_WIN = [
    r"C:\Amd949609_Antigravity_v1\bin\rclone.exe",
    r"C:\Amd949609_Antigravity_v1\tools\rclone\rclone.exe",
    r"C:\Users\Amd949609\AppData\Local\Microsoft\WinGet\Links\rclone.exe",
]
CREATE_NO_WINDOW = 0x08000000


def win_to_wsl(p: str) -> str:
    if os.name != "nt" and len(p) > 2 and p[1:3] == ":\\":
        return f"/mnt/{p[0].lower()}/{p[3:].replace(chr(92), '/')}"
    return p


def wsl_to_win(p: str) -> str:
    if len(p) > 6 and p.startswith("/mnt/") and p[6] == "/":
        drive = p[5].upper()
        rest = p[7:].replace("/", "\\")
        return f"{drive}:\\{rest}"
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


def find_git_exe() -> tuple[str, bool]:
    g_wsl = win_to_wsl(GIT_EXE_WIN)
    if os.path.exists(g_wsl):
        return g_wsl, True
    return shutil.which("git") or "git", False


def find_rclone_exe() -> str | None:
    for cand in RCLONE_CANDIDATES_WIN:
        p = win_to_wsl(cand)
        if os.path.exists(p):
            return p
    return shutil.which("rclone")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Incremental git delta bundle offload over rclone")
    ap.add_argument("--force", action="store_true", help="Create bundle even if HEAD matches cursor")
    ap.add_argument("--base", default="", help="Override base commit hash")
    args = ap.parse_args()

    cursor_p = win_to_wsl(CURSOR_WIN)
    bundle_dir_p = win_to_wsl(BUNDLE_DIR_WIN)
    manifest_p = win_to_wsl(MANIFEST_WIN)
    os.makedirs(os.path.dirname(cursor_p), exist_ok=True)
    os.makedirs(bundle_dir_p, exist_ok=True)
    os.makedirs(os.path.dirname(manifest_p), exist_ok=True)

    base_commit = args.base.strip()
    if not base_commit and os.path.exists(cursor_p):
        try:
            cur = json.load(open(cursor_p, "r", encoding="utf-8-sig"))
            base_commit = cur.get("last_verified_commit", "").strip()
        except Exception:
            base_commit = ""
    if not base_commit:
        base_commit = DEFAULT_BASE_COMMIT

    git_bin, is_win_git = find_git_exe()
    repo_arg = REPO_WIN if is_win_git else win_to_wsl(REPO_WIN)

    r_head = subprocess.run([git_bin, "-C", repo_arg, "rev-parse", "refs/heads/main"], timeout=15, **_sub_kwargs())
    if r_head.returncode != 0:
        print(json.dumps({"ok": False, "error": f"Failed to resolve main HEAD: {r_head.stderr.strip()}"}))
        return 1
    head_commit = r_head.stdout.strip()

    r_cnt = subprocess.run([git_bin, "-C", repo_arg, "rev-list", "--count", f"{base_commit}..{head_commit}"], timeout=15, **_sub_kwargs())
    commit_count = int(r_cnt.stdout.strip()) if r_cnt.returncode == 0 and r_cnt.stdout.strip().isdigit() else 0

    if head_commit == base_commit and not args.force:
        print(json.dumps({
            "ok": True,
            "status": "up_to_date",
            "base_commit": base_commit,
            "head_commit": head_commit,
            "commits_in_delta": 0,
        }, indent=2))
        return 0

    if commit_count == 0 and args.force:
        rev_range = "main"
    else:
        rev_range = f"{base_commit}..main"

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bundle_name = f"osintneoai_delta_{base_commit[:8]}_to_{head_commit[:8]}_{stamp}.bundle"
    bundle_wsl = os.path.join(bundle_dir_p, bundle_name)
    bundle_win = wsl_to_win(bundle_wsl)
    bundle_arg = bundle_win if is_win_git else bundle_wsl

    r_create = subprocess.run(
        [git_bin, "-C", repo_arg, "bundle", "create", bundle_arg, rev_range],
        timeout=120, **_sub_kwargs()
    )
    if r_create.returncode != 0 or not os.path.exists(bundle_wsl):
        print(json.dumps({
            "ok": False,
            "error": "git bundle create failed",
            "rc": r_create.returncode,
            "stderr": (r_create.stderr or r_create.stdout).strip()[:400],
        }, indent=2))
        return 1

    r_verify = subprocess.run(
        [git_bin, "-C", repo_arg, "bundle", "verify", bundle_arg],
        timeout=60, **_sub_kwargs()
    )
    if r_verify.returncode != 0:
        print(json.dumps({
            "ok": False,
            "error": "git bundle verify failed",
            "rc": r_verify.returncode,
            "stderr": (r_verify.stderr or r_verify.stdout).strip()[:400],
        }, indent=2))
        return 1

    size_bytes = os.path.getsize(bundle_wsl)
    sha256_hex = sha256_file(bundle_wsl)
    md5_hex = md5_file(bundle_wsl)

    rclone_bin = find_rclone_exe()
    if not rclone_bin:
        print(json.dumps({"ok": False, "error": "rclone binary not found"}))
        return 1

    is_win_rclone = rclone_bin.lower().endswith(".exe")
    rc_src = bundle_win if is_win_rclone else bundle_wsl
    rc_cfg = RCLONE_CONF_WIN if is_win_rclone else win_to_wsl(RCLONE_CONF_WIN)
    rc_env = os.environ.copy()
    rc_env["GODEBUG"] = "netdns=go"

    r_copy = subprocess.run(
        [
            rclone_bin, "copy", rc_src, REMOTE_DIR,
            "--config", rc_cfg,
            "--transfers=1",
            "--contimeout=20s",
            "--timeout=60s",
            "--retries=3",
        ],
        timeout=180, **_sub_kwargs(rc_env)
    )
    if r_copy.returncode != 0:
        print(json.dumps({
            "ok": False,
            "error": "rclone copy failed",
            "bundle_win": bundle_win,
            "sha256": sha256_hex,
            "rc": r_copy.returncode,
            "stderr": (r_copy.stderr or r_copy.stdout).strip()[:400],
        }, indent=2))
        return 1

    remote_file = f"{REMOTE_DIR}/{bundle_name}"
    r_ls = subprocess.run(
        [rclone_bin, "lsjson", remote_file, "--hash", "--config", rc_cfg],
        timeout=45, **_sub_kwargs(rc_env)
    )
    remote_verified = False
    remote_size = None
    remote_md5 = None
    if r_ls.returncode == 0 and r_ls.stdout.strip():
        try:
            items = json.loads(r_ls.stdout)
            if isinstance(items, list) and items:
                item = items[0]
                remote_size = item.get("Size")
                remote_md5 = (item.get("Hashes") or {}).get("md5") or (item.get("Hashes") or {}).get("MD5")
                size_ok = remote_size == size_bytes
                hash_ok = True if not remote_md5 else (remote_md5.lower() == md5_hex.lower())
                remote_verified = bool(size_ok and hash_ok)
        except Exception:
            remote_verified = False

    record = {
        "timestamp_utc": utcnow(),
        "base_commit": base_commit,
        "head_commit": head_commit,
        "rev_range": rev_range,
        "commits_in_delta": commit_count,
        "bundle_name": bundle_name,
        "bundle_win_path": bundle_win,
        "size_bytes": size_bytes,
        "sha256": sha256_hex,
        "md5": md5_hex,
        "remote_path": remote_file,
        "remote_verified": remote_verified,
        "remote_size": remote_size,
        "remote_md5": remote_md5,
    }

    with open(manifest_p, "a", encoding="utf-8") as mf:
        mf.write(json.dumps(record) + "\n")

    if remote_verified:
        with open(cursor_p, "w", encoding="utf-8") as cf:
            json.dump({
                "last_verified_commit": head_commit,
                "previous_commit": base_commit,
                "updated_utc": record["timestamp_utc"],
                "last_bundle_name": bundle_name,
                "last_bundle_sha256": sha256_hex,
                "remote_path": remote_file,
            }, cf, indent=2)

    print(json.dumps(record, indent=2))
    return 0 if remote_verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
