#!/usr/bin/env python3
"""
push_azure_devops_backup.py — Non-Interactive Azure DevOps Backup Push Tool
===========================================================================
Enforces Universal AI Law 10, Law 13, and Law 14.

Safely pushes C:\\OsintNeoAi (main) to remote `azure-devops`
(https://dev.azure.com/anthonydimarcello/osintneoai/_git/osintneoai) without
interactive prompts, secret leakage, or modifying `.git/config`.

Auth cascade (checked in order):
  1. AZURE_DEVOPS_PAT environment variable or
     C:\\Amd949609_Antigravity_v1\\Amd949609_keys\\azure_devops_pat.env
  2. SSH public-key auth to git@ssh.dev.azure.com:v3/anthonydimarcello/osintneoai/osintneoai
     trying registered ~/.ssh/id_rsa (with +ssh-rsa) and ~/.ssh/id_ed25519 (copied to 0600 temp file on WSL/DrvFS)
  3. Live Azure CLI Entra ID bearer token for Azure DevOps resource
     (499b84ac-1321-427f-aa17-267ca6975798)

If Azure DevOps rejects the credential (e.g. identity not materialized,
MFA/interactive browser sign-in required, 401/203) or times out on a saturated
network, writes a structured JSON diagnostic proof (zero secrets) and exits cleanly.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ADO_REMOTE = "azure-devops"
ADO_ORG_URL = "https://dev.azure.com/anthonydimarcello/osintneoai/_git/osintneoai"
ADO_SSH_URL = "git@ssh.dev.azure.com:v3/anthonydimarcello/osintneoai/osintneoai"
ADO_REFS_API = "https://dev.azure.com/anthonydimarcello/osintneoai/_apis/git/repositories/osintneoai/refs?api-version=7.0"
ADO_RESOURCE_ID = "499b84ac-1321-427f-aa17-267ca6975798"

REPO_WIN = r"C:\OsintNeoAi"
PAT_ENV_WIN = r"C:\Amd949609_Antigravity_v1\Amd949609_keys\azure_devops_pat.env"
SSH_KEY_WIN = r"C:\Users\Amd949609\.ssh\id_ed25519"
SSH_RSA_KEY_WIN = r"C:\Users\Amd949609\.ssh\id_rsa"
AZ_PYTHON_WIN = r"C:\Program Files\Microsoft SDKs\Azure\CLI2\python.exe"
TASK_SYSTEM_WIN = r"C:\Amd949609_Antigravity_v1\tools\task_system"
DEFAULT_REPORT_WIN = r"C:\Amd949609_Antigravity_v1\backups\sync_repair_20261124\azure_devops_push_attempt.json"
CREATE_NO_WINDOW = 0x08000000


def win_to_wsl(path: str) -> str:
    if os.name != "nt" and len(path) > 2 and path[1:3] == ":\\":
        return f"/mnt/{path[0].lower()}/{path[3:].replace(chr(92), '/')}"
    return path


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sub_kwargs() -> dict:
    kw: dict = {"stdin": subprocess.DEVNULL, "capture_output": True, "text": True}
    if os.name == "nt":
        kw["creationflags"] = CREATE_NO_WINDOW
    return kw


def read_pat_from_env_or_file() -> tuple[str | None, str]:
    pat = os.environ.get("AZURE_DEVOPS_PAT", "").strip()
    if pat:
        return pat, "env:AZURE_DEVOPS_PAT"
    p = win_to_wsl(PAT_ENV_WIN)
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8-sig", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if s.startswith("AZURE_DEVOPS_PAT="):
                    val = s.split("=", 1)[1].strip().strip("\"'")
                    if val:
                        return val, PAT_ENV_WIN
    return None, ""


def get_az_devops_token() -> tuple[str | None, str]:
    az_py = win_to_wsl(AZ_PYTHON_WIN)
    cmd = [az_py if os.path.exists(az_py) else "az",
           *(["-m", "azure.cli"] if os.path.exists(az_py) else []),
           "account", "get-access-token",
           "--resource", ADO_RESOURCE_ID,
           "--query", "accessToken", "-o", "tsv"]
    try:
        proc = subprocess.run(cmd, timeout=20, **_sub_kwargs())
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip(), "az_cli_access_token"
        return None, (proc.stderr or proc.stdout or f"az rc={proc.returncode}").strip()[:240]
    except Exception as exc:
        return None, f"az token lookup exception: {type(exc).__name__}"


def probe_ado_api(auth_header_value: str) -> dict:
    curl_bin = shutil.which("curl") or "/usr/bin/curl"
    cfg = f'header = "Authorization: {auth_header_value}"\nurl = "{ADO_REFS_API}"\n'
    try:
        proc = subprocess.run(
            [curl_bin, "-4", "-sS", "--max-time", "15", "-w", "\n__HTTP_CODE__:%{http_code}", "-K", "-"],
            input=cfg,
            capture_output=True,
            text=True,
            timeout=18,
            **({"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}),
        )
        raw_out = proc.stdout or ""
        http_code = 0
        m_http = re.search(r"__HTTP_CODE__:(\d+)", raw_out)
        if m_http:
            http_code = int(m_http.group(1))
        body = re.sub(r"\n?__HTTP_CODE__:\d+\s*$", "", raw_out).strip()

        title_m = re.search(r"<title>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
        summary = title
        if not summary and body.startswith("{"):
            try:
                j = json.loads(body)
                if "value" in j:
                    summary = f"refs_count={len(j['value'])}"
                else:
                    summary = j.get("message") or j.get("typeKey") or body[:160]
            except Exception:
                summary = body[:160]
        elif not summary:
            summary = body[:160]

        return {
            "http_code": http_code,
            "curl_rc": proc.returncode,
            "curl_error": (proc.stderr or "").strip()[:200],
            "title_or_summary": summary[:260],
        }
    except subprocess.TimeoutExpired:
        return {
            "http_code": 0,
            "curl_rc": 28,
            "curl_error": "probe timed out after 18s",
            "title_or_summary": "",
        }


def git_ref_info(repo_path: str) -> dict:
    info = {"local_head": "", "azure_devops_main": "", "commits_ahead": None}
    for ref, key in (("refs/heads/main", "local_head"), ("refs/remotes/azure-devops/main", "azure_devops_main")):
        r = subprocess.run(["git", "-C", repo_path, "rev-parse", ref], timeout=10, **_sub_kwargs())
        if r.returncode == 0:
            info[key] = r.stdout.strip()
    if info["local_head"] and info["azure_devops_main"]:
        r2 = subprocess.run(
            ["git", "-C", repo_path, "rev-list", "--count", f"{info['azure_devops_main']}..{info['local_head']}"],
            timeout=10, **_sub_kwargs()
        )
        if r2.returncode == 0 and r2.stdout.strip().isdigit():
            info["commits_ahead"] = int(r2.stdout.strip())
    return info


def push_with_pat(repo_path: str, pat: str) -> dict:
    """Push using GIT_ASKPASS temporary 0700 helper cleaned up in finally."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    env["AZURE_DEVOPS_ASKPASS_PAT"] = pat

    fd, askpass_path = tempfile.mkstemp(prefix="ado_askpass_", suffix=".sh")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  *Username*|*username*) printf '%s\\n' 'azdo' ;;\n"
                "  *) printf '%s\\n' \"$AZURE_DEVOPS_ASKPASS_PAT\" ;;\n"
                "esac\n"
            )
        os.chmod(askpass_path, stat.S_IRWXU)
        env["GIT_ASKPASS"] = askpass_path
        proc = subprocess.run(
            ["git", "-C", repo_path, "-c", "credential.helper=", "-c", "http.version=HTTP/1.1",
             "push", ADO_REMOTE, "main"],
            env=env,
            timeout=120,
            **_sub_kwargs(),
        )
        return {
            "pushed": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:400],
            "stderr": (proc.stderr or "").strip()[:400],
        }
    except subprocess.TimeoutExpired:
        return {"pushed": False, "returncode": 124, "stdout": "", "stderr": "git push timed out after 120s"}
    finally:
        env.pop("AZURE_DEVOPS_ASKPASS_PAT", None)
        if os.path.exists(askpass_path):
            os.remove(askpass_path)


def probe_and_push_ssh(repo_path: str) -> dict:
    """Probe SSH to ssh.dev.azure.com using registered id_rsa (or id_ed25519 fallback); push if authorized."""
    candidates = [
        ("ssh_rsa", SSH_RSA_KEY_WIN, True),
        ("ssh_ed25519", SSH_KEY_WIN, False),
    ]
    failures: list[dict] = []

    for method_name, key_win, enable_legacy_rsa in candidates:
        key_src = win_to_wsl(key_win)
        if not os.path.exists(key_src):
            failures.append({"method": method_name, "status": "key_missing", "key_path": key_win})
            continue

        with tempfile.TemporaryDirectory(prefix="ado_ssh_") as td:
            key_use = key_src
            if os.name != "nt":
                key_use = os.path.join(td, os.path.basename(key_win))
                shutil.copy2(key_src, key_use)
                os.chmod(key_use, 0o600)

            rsa_opts = "-o PubkeyAcceptedAlgorithms=+ssh-rsa -o HostkeyAlgorithms=+ssh-rsa " if enable_legacy_rsa else ""
            ssh_cmd = (
                f"ssh -i \"{key_use}\" -4 -o BatchMode=yes -o IdentitiesOnly=yes "
                f"{rsa_opts}-o StrictHostKeyChecking=accept-new -o ConnectTimeout=8"
            )
            env = os.environ.copy()
            env["GIT_SSH_COMMAND"] = ssh_cmd
            env["GIT_TERMINAL_PROMPT"] = "0"

            try:
                ls_proc = subprocess.run(
                    ["git", "-C", repo_path, "ls-remote", ADO_SSH_URL, "refs/heads/main"],
                    env=env,
                    timeout=15,
                    **_sub_kwargs(),
                )
                if ls_proc.returncode != 0:
                    failures.append({
                        "method": method_name,
                        "status": "probe_failed",
                        "returncode": ls_proc.returncode,
                        "detail": (ls_proc.stderr or ls_proc.stdout or "").strip()[:260],
                    })
                    continue

                push_proc = subprocess.run(
                    ["git", "-C", repo_path, "push", ADO_SSH_URL, "main:refs/heads/main"],
                    env=env,
                    timeout=120,
                    **_sub_kwargs(),
                )
                if push_proc.returncode == 0:
                    subprocess.run(
                        ["git", "-C", repo_path, "update-ref", "refs/remotes/azure-devops/main", "refs/heads/main"],
                        timeout=10,
                        **_sub_kwargs(),
                    )
                    return {
                        "method": method_name,
                        "status": "pushed",
                        "returncode": 0,
                        "remote_head_before_push": ls_proc.stdout.strip().split()[0] if ls_proc.stdout.strip() else "",
                        "stdout": (push_proc.stdout or "").strip()[:400],
                        "stderr": (push_proc.stderr or "").strip()[:400],
                        "pushed": True,
                        "prior_ssh_failures": failures,
                    }
                failures.append({
                    "method": method_name,
                    "status": "push_failed",
                    "returncode": push_proc.returncode,
                    "stdout": (push_proc.stdout or "").strip()[:300],
                    "stderr": (push_proc.stderr or "").strip()[:300],
                })
            except subprocess.TimeoutExpired:
                failures.append({
                    "method": method_name,
                    "status": "timeout",
                    "detail": "SSH probe/push to ssh.dev.azure.com timed out",
                })

    return {
        "method": "ssh_cascade",
        "status": "probe_failed",
        "pushed": False,
        "attempts": failures,
    }


def push_with_bearer_env(repo_path: str, token: str) -> dict:
    """Push using transient GIT_CONFIG_COUNT env vars (never CLI argv)."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    env["GIT_CONFIG_COUNT"] = "2"
    env["GIT_CONFIG_KEY_0"] = "http.https://dev.azure.com.extraHeader"
    env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: bearer {token}"
    env["GIT_CONFIG_KEY_1"] = "http.version"
    env["GIT_CONFIG_VALUE_1"] = "HTTP/1.1"
    try:
        proc = subprocess.run(
            ["git", "-C", repo_path, "-c", "credential.helper=", "push", ADO_REMOTE, "main"],
            env=env,
            timeout=120,
            **_sub_kwargs(),
        )
        return {
            "pushed": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip()[:400],
            "stderr": (proc.stderr or "").strip()[:400],
        }
    except subprocess.TimeoutExpired:
        return {"pushed": False, "returncode": 124, "stdout": "", "stderr": "git push timed out after 120s"}


def _trigger_gtasks_autohook() -> dict | None:
    try:
        ts_dir = win_to_wsl(TASK_SYSTEM_WIN)
        if ts_dir not in sys.path:
            sys.path.insert(0, ts_dir)
        import google_tasks_autohook  # type: ignore
        return google_tasks_autohook.trigger_sync("push_azure_devops_backup")
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-interactive Azure DevOps backup push tool")
    ap.add_argument("--report", default=win_to_wsl(DEFAULT_REPORT_WIN), help="Path for JSON attempt report")
    ap.add_argument("--strict", action="store_true", help="Exit 1 if push could not complete")
    ap.add_argument("--no-gtasks-hook", action="store_true", help="Skip Google Tasks auto-sync hook")
    args = ap.parse_args()

    repo_path = win_to_wsl(REPO_WIN)
    refs = git_ref_info(repo_path)

    report: dict = {
        "timestamp_utc": utcnow(),
        "remote": ADO_REMOTE,
        "remote_url": ADO_ORG_URL,
        "git_state_before": refs,
        "attempts": [],
        "pushed": False,
        "blocked": False,
        "blocker_reason": "",
    }

    # 1. Try PAT if configured
    pat, pat_source = read_pat_from_env_or_file()
    if pat:
        b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        probe = probe_ado_api(f"Basic {b64}")
        attempt = {"method": "pat", "source": pat_source, "probe": probe}
        if probe["http_code"] == 200:
            push_res = push_with_pat(repo_path, pat)
            attempt["push"] = push_res
            report["pushed"] = bool(push_res["pushed"])
        report["attempts"].append(attempt)
    else:
        report["attempts"].append({
            "method": "pat",
            "status": "not_configured",
            "expected_env": "AZURE_DEVOPS_PAT",
            "expected_file": PAT_ENV_WIN,
        })

    # 2. Try SSH id_ed25519 if not pushed yet
    if not report["pushed"]:
        ssh_res = probe_and_push_ssh(repo_path)
        report["attempts"].append(ssh_res)
        if ssh_res.get("pushed"):
            report["pushed"] = True

    # 3. Try Azure CLI Entra ID bearer token if not pushed yet
    if not report["pushed"]:
        tok, tok_source = get_az_devops_token()
        if tok:
            probe = probe_ado_api(f"Bearer {tok}")
            attempt = {"method": "az_cli_bearer", "source": tok_source, "probe": probe}
            if probe["http_code"] == 200:
                push_res = push_with_bearer_env(repo_path, tok)
                attempt["push"] = push_res
                report["pushed"] = bool(push_res["pushed"])
            else:
                report["blocked"] = True
                report["blocker_reason"] = (
                    probe["title_or_summary"]
                    or probe["curl_error"]
                    or f"HTTP {probe['http_code']}"
                )
            report["attempts"].append(attempt)
        else:
            report["blocked"] = True
            report["blocker_reason"] = tok_source
            report["attempts"].append({"method": "az_cli_bearer", "status": "unavailable", "detail": tok_source})

    if report["pushed"]:
        report["blocked"] = False
        report["blocker_reason"] = ""
        report["git_state_after"] = git_ref_info(repo_path)

    if not args.no_gtasks_hook:
        hook_res = _trigger_gtasks_autohook()
        if hook_res is not None:
            report["gtasks_autohook"] = hook_res

    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(json.dumps(report, indent=2))
    if args.strict and not report["pushed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
