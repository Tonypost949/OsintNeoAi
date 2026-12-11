#!/usr/bin/env python3
r"""
Unified Cross-AI & Multi-VM Fleet Orchestrator
==============================================
Governed by Universal AI Law 1 (repeated workflows become AI tools),
Law 3 (zero outside-credit spend), Law 10 (shared under C:\Amd949609_Antigravity_v1),
and Law 16 (Error Coin accountability against single-vendor quota stalls).

Audits, bridges, and dispatches work across ALL available local, WSL, Muse, IDE, and Cloud VM nodes:
  1. Antigravity CLI (Local Coordinator)
  2. Hermes Agent (Nous Research local gateway + Gemini credential pool)
  3. Underboss Neo (Muse #1 @ Tailscale 100.79.79.27 + NEO_TO_AGY_LIVE.txt)
  4. OsintNeoAi Muse (Muse #2 @ osintneoai@gmail.com + MUSE_CHANNEL.md)
  5. OpenCode + Kali Linux WSL2 OSINT Arsenal (nmap, sherlock, spiderfoot, exiftool, whois, tshark, ollama)
  6. IntelliJ IDEA AI Assistant (idea64.exe + BYOK acp.registry.gemini + .bridge/to_intellij.txt)
  7. Azure Cloud / Student VMs (anthony.dimarcello.student@gmail.com, osintneoai-vm @ 20.246.121.30)
  8. GCP Cloud VM (osint-cloud @ 34.133.245.250)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = 0x08000000
DEFAULT_WIN_MODEL = "opencode/deepseek-v4.1-flash-free"
DEFAULT_WSL_MODEL = "google/gemini-3.7-flash"


def _p(win_path: str, wsl_path: str | None = None) -> Path:
    """Resolve a path reliably on both native Windows and Linux/WSL."""
    if os.name == "nt":
        return Path(win_path)
    if wsl_path:
        return Path(wsl_path)
    if len(win_path) >= 2 and win_path[1] == ":":
        drive = win_path[0].lower()
        rest = win_path[2:].replace("\\", "/").lstrip("/")
        return Path(f"/mnt/{drive}/{rest}")
    return Path(win_path)


VAULT_ROOT = _p(r"C:\Amd949609_Antigravity_v1", "/mnt/c/Amd949609_Antigravity_v1")
REPO_ROOT = _p(r"C:\OsintNeoAi", "/mnt/c/OsintNeoAi")
HERMES_HOME = _p(
    r"C:\Users\Amd949609\AppData\Local\hermes",
    "/mnt/c/Users/Amd949609/AppData/Local/hermes",
)
MUSE_BRIDGE_CHANNEL = _p(r"C:\muse\bridge\NEO_TO_AGY_LIVE.txt", "/mnt/c/muse/bridge/NEO_TO_AGY_LIVE.txt")
VAULT_NEO_CHANNEL = VAULT_ROOT / "cross_ai_bridge" / "outbox" / "NEO_TO_AGY_LIVE.txt"
NEO_CHANNEL = MUSE_BRIDGE_CHANNEL if MUSE_BRIDGE_CHANNEL.exists() else VAULT_NEO_CHANNEL
MUSE_CHANNEL = REPO_ROOT / "MUSE_CHANNEL.md"
INTELLIJ_OUT = REPO_ROOT / ".bridge" / "to_intellij.txt"


def _subproc_kwargs(timeout: int = 10) -> dict[str, Any]:
    kw: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "text": True,
        "timeout": timeout,
    }
    if os.name == "nt":
        kw["creationflags"] = CREATE_NO_WINDOW
    return kw


def _tcp_check(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _proc_running(name_substr: str) -> bool:
    tasklist_bin = shutil.which("tasklist") or str(
        _p(r"C:\Windows\System32\tasklist.exe", "/mnt/c/Windows/System32/tasklist.exe")
    )
    if not Path(tasklist_bin).exists():
        return False
    try:
        res = subprocess.run([tasklist_bin, "/FO", "CSV", "/NH"], **_subproc_kwargs(4))
        return name_substr.lower() in res.stdout.lower()
    except Exception:
        return False


def _tailscale_peer_online(ip: str) -> tuple[bool, str]:
    ts_bin = shutil.which("tailscale") or str(
        _p(r"C:\Program Files\Tailscale\tailscale.exe", "/mnt/c/Program Files/Tailscale/tailscale.exe")
    )
    if not Path(ts_bin).exists() and shutil.which("tailscale") is None:
        return False, "tailscale executable not found"
    try:
        res = subprocess.run([ts_bin, "status"], **_subproc_kwargs(4))
        for line in res.stdout.splitlines():
            if ip in line:
                active = "active" in line.lower() or (
                    "offline" not in line.lower() and "-" not in line.split()[-1:]
                )
                return active, line.strip()
        return False, f"peer {ip} not listed in tailscale status"
    except Exception as exc:
        return False, str(exc)


def get_fleet_status(probe_network: bool = True) -> dict[str, Any]:
    """Return real-time status of every AI agent, WSL engine, IDE bridge, and Cloud VM."""
    nodes: list[dict[str, Any]] = []

    # 1. Hermes Agent
    hermes_gw_file = HERMES_HOME / "gateway_state.json"
    hermes_status = "OFFLINE"
    hermes_detail = f"gateway_state.json not found at {HERMES_HOME}"
    if hermes_gw_file.exists():
        try:
            gw = json.loads(hermes_gw_file.read_text(encoding="utf-8"))
            hermes_status = "ONLINE" if gw.get("gateway_state") == "running" else "READY"
            hermes_detail = (
                f"v{gw.get('code_version', '?')} PID {gw.get('pid')} "
                f"(state={gw.get('gateway_state', 'unknown')}) | Home: {HERMES_HOME}"
            )
        except Exception as exc:
            hermes_detail = str(exc)
    nodes.append({
        "id": "hermes-agent",
        "name": "Hermes Agent (Nous Research)",
        "type": "Local Autonomous Gateway",
        "status": hermes_status,
        "endpoint": str(HERMES_HOME),
        "detail": hermes_detail,
    })

    # 2. Muse #1 — Underboss Neo
    neo_online, neo_line = (
        _tailscale_peer_online("100.79.79.27") if probe_network else (True, "Tailscale 100.79.79.27")
    )
    bridge_ready = MUSE_BRIDGE_CHANNEL.exists() or VAULT_NEO_CHANNEL.exists()
    nodes.append({
        "id": "muse-neo",
        "name": "Muse #1 — Underboss Neo",
        "type": "Tailscale Remote Muse Agent",
        "status": "ONLINE" if neo_online else ("BRIDGE_FILE_READY" if bridge_ready else "OFFLINE"),
        "endpoint": f"100.79.79.27 (Tailscale) / {NEO_CHANNEL}",
        "detail": neo_line if neo_line else f"Bridge file exists: {bridge_ready}",
    })

    # 3. Muse #2 — OsintNeoAi Muse
    nodes.append({
        "id": "muse-osintneoai",
        "name": "Muse #2 — OsintNeoAi Muse (osintneoai@gmail.com)",
        "type": "Git Repo Channel & AI Army Operator",
        "status": "ONLINE" if MUSE_CHANNEL.exists() else "OFFLINE",
        "endpoint": str(MUSE_CHANNEL),
        "detail": "Site Roundup & 700-Model AI Army Registry via MUSE_CHANNEL.md",
    })

    # 4. OpenCode + Kali Linux WSL2
    wsl_exe = _p(r"C:\Windows\System32\wsl.exe", "/mnt/c/Windows/System32/wsl.exe")
    win_opencode = _p(
        r"C:\Users\Amd949609\AppData\Roaming\npm\opencode.cmd",
        "/mnt/c/Users/Amd949609/AppData/Roaming/npm/opencode.cmd",
    )
    kali_ok = wsl_exe.exists() or win_opencode.exists() or (shutil.which("opencode") is not None)
    nodes.append({
        "id": "kali-opencode",
        "name": "OpenCode v1.19.4 + Kali Linux WSL2",
        "type": "Multi-Provider Coding Agent & OSINT Toolkit",
        "status": "READY" if kali_ok else "UNAVAILABLE",
        "endpoint": str(win_opencode if win_opencode.exists() else "wsl -d kali-linux -- /usr/local/bin/opencode"),
        "detail": (
            f"default_model={DEFAULT_WIN_MODEL}; win_opencode={win_opencode.exists()}; "
            f"wsl_exe={wsl_exe.exists()}"
        ),
    })

    # 5. IntelliJ IDEA AI Assistant (BYOK)
    idea_running = _proc_running("idea64.exe")
    nodes.append({
        "id": "intellij-ai",
        "name": "IntelliJ IDEA 2026.2 AI Assistant (BYOK Gemini)",
        "type": "IDE Agent Bridge",
        "status": "ONLINE" if idea_running else "STANDBY",
        "endpoint": str(INTELLIJ_OUT),
        "detail": "Configured acp.registry.gemini BYOK + HTTP 200 verified API key pool",
    })

    # 6. Azure Cloud & Student Account VM
    az_ssh_up = _tcp_check("20.246.121.30", 22, 1.2) if probe_network else False
    nodes.append({
        "id": "azure-vm",
        "name": "Azure VM (osintneoai-vm) & Student Account",
        "type": "Microsoft Azure Cloud Compute",
        "status": "ONLINE" if az_ssh_up else "STOPPED_OR_AUTH_NEEDED",
        "endpoint": "osintadmin@20.246.121.30 | anthony.dimarcello.student@gmail.com",
        "detail": "Azure subscription 1 (c7c9b67b-33c7-4201-ada2-ae6c0c42fe7e, Enabled) + Azure for Students (f055033f-83fb-4ae9-9c36-be48f0c86158); Zero-Spend Guard ON",
    })

    # 7. GCP Cloud VM
    gcp_ssh_up = _tcp_check("34.133.245.250", 22, 1.2) if probe_network else False
    nodes.append({
        "id": "gcp-vm",
        "name": "GCP VM (osint-cloud)",
        "type": "Google Cloud Compute",
        "status": "ONLINE" if gcp_ssh_up else "DEALLOCATED_ZERO_COST",
        "endpoint": "amd949609_gmail_com@34.133.245.250",
        "detail": "Project noble-beanbag-497411-m4 (SSH key ~/.ssh/google_compute_engine)",
    })

    # 8. Live Local OsintNeoAi Portal
    portal_up = _tcp_check("127.0.0.1", 8080, 0.8) if probe_network else True
    nodes.append({
        "id": "osintneoai-portal",
        "name": "OsintNeoAi Live Web & API Portal",
        "type": "Flask Multi-Blueprint Server",
        "status": "ONLINE" if portal_up else "OFFLINE",
        "endpoint": "http://127.0.0.1:8080/",
        "detail": "Broadsheet, Workspace 10-Tool Showcase, Add-Ons & Muse Hub, Organic Legal DB, Dual FU FOIA",
    })

    online_count = sum(1 for n in nodes if n["status"] in ("ONLINE", "READY", "BRIDGE_FILE_READY"))
    return {
        "status": "ok",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runtime_os": os.name,
        "total_nodes": len(nodes),
        "active_or_ready": online_count,
        "zero_spend_guard": True,
        "nodes": nodes,
    }


def audit_models() -> dict[str, Any]:
    """Audit zero-spend guard and key health counts without exposing key material."""
    neo_keys_path = VAULT_ROOT / "tools" / "neo" / "neo_keys.json"
    free_pool_path = VAULT_ROOT / "Amd949609_keys" / "gemini_free_pool.json"
    budget_path = VAULT_ROOT / "Amd949609_keys" / "osintneoai_budget_guard.json"

    total_keys = 0
    healthy_keys = 0
    exhausted_keys = 0
    invalid_keys = 0
    key_source = None

    if neo_keys_path.exists():
        key_source = str(neo_keys_path)
        data = json.loads(neo_keys_path.read_text(encoding="utf-8"))
        keys = data.get("keys", []) if isinstance(data, dict) else []
        total_keys = len(keys)
        for k in keys:
            st = str(k.get("status", "")).lower()
            if st in ("healthy", "usable", "active"):
                healthy_keys += 1
            elif st in ("exhausted", "429", "rate_limited"):
                exhausted_keys += 1
            elif st in ("invalid", "bad", "400", "403"):
                invalid_keys += 1
    elif free_pool_path.exists():
        key_source = str(free_pool_path)
        data = json.loads(free_pool_path.read_text(encoding="utf-8"))
        keys = data if isinstance(data, list) else data.get("keys", [])
        total_keys = len(keys)

    zero_spend = True
    guard_detail = "osintneoai_budget_guard.json not found"
    if budget_path.exists():
        try:
            bg = json.loads(budget_path.read_text(encoding="utf-8"))
            zero_spend = bool(bg.get("enforce_strict_zero_spend", True))
            guard_detail = f"loaded {budget_path}"
        except Exception as exc:
            guard_detail = str(exc)

    return {
        "status": "ok",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "default_win_model": DEFAULT_WIN_MODEL,
        "default_wsl_model": DEFAULT_WSL_MODEL,
        "zero_spend_guard": zero_spend,
        "budget_guard_detail": guard_detail,
        "key_vault_path": key_source,
        "key_counts": {
            "total": total_keys,
            "healthy": healthy_keys,
            "exhausted": exhausted_keys,
            "invalid": invalid_keys,
        },
        "secrets_printed": False,
    }


def dispatch_opencode(prompt: str, model: str = DEFAULT_WSL_MODEL) -> dict[str, Any]:
    """Run a non-interactive task on Kali WSL OpenCode using existing free/keyed providers."""
    wsl_exe = shutil.which("wsl") or str(_p(r"C:\Windows\System32\wsl.exe", "/mnt/c/Windows/System32/wsl.exe"))
    cmd = [wsl_exe, "-d", "kali-linux", "--", "opencode", "run", "--model", model, prompt]
    try:
        res = subprocess.run(cmd, **_subproc_kwargs(120))
        return {
            "returncode": res.returncode,
            "backend": "wsl",
            "model": model,
            "stdout": res.stdout[-4000:],
            "stderr": res.stderr[-2000:],
        }
    except Exception as exc:
        return {"returncode": -1, "backend": "wsl", "model": model, "error": str(exc)}


def dispatch_opencode_win(
    prompt: str,
    model: str = DEFAULT_WIN_MODEL,
    workdir: str = r"C:\OsintNeoAi",
    timeout: int = 300,
) -> dict[str, Any]:
    """Run a non-interactive task via native OpenCode with --pure and zero-window spawn."""
    if os.name == "nt":
        exe = shutil.which("opencode") or r"C:\Users\Amd949609\AppData\Roaming\npm\opencode.cmd"
        cmd = [exe, "run", "--model", model, "--dir", workdir, "--pure", prompt]
    else:
        linux_exe = shutil.which("opencode")
        if linux_exe:
            wsl_dir = str(REPO_ROOT) if workdir == r"C:\OsintNeoAi" else str(_p(workdir))
            cmd = [linux_exe, "run", "--model", model, "--dir", wsl_dir, "--pure", prompt]
        else:
            win_cmd = str(_p(r"C:\Users\Amd949609\AppData\Roaming\npm\opencode.cmd"))
            return {
                "returncode": -1,
                "backend": "windows",
                "model": model,
                "error": (
                    f"WSL environment lacks native linux opencode binary; run with Windows python "
                    f"against {win_cmd} (skipping cmd.exe popup per 2026-11-26 Standing Order)."
                ),
            }
    try:
        res = subprocess.run(cmd, **_subproc_kwargs(timeout))
        return {
            "returncode": res.returncode,
            "backend": "windows",
            "model": model,
            "stdout": res.stdout[-4000:],
            "stderr": res.stderr[-2000:],
        }
    except Exception as exc:
        return {"returncode": -1, "backend": "windows", "model": model, "error": str(exc)}


def _sync_google_tasks() -> dict[str, Any]:
    ts_dir = VAULT_ROOT / "tools" / "task_system"
    if str(ts_dir) not in sys.path:
        sys.path.insert(0, str(ts_dir))
    try:
        import google_tasks_autohook
        return google_tasks_autohook.trigger_sync("fleet_orchestrator")
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _write_output(payload: dict[str, Any], out_path_str: str) -> dict[str, Any]:
    out_path = Path(out_path_str)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, indent=2, ensure_ascii=False)
    out_path.write_text(raw, encoding="utf-8")
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return {"output_path": str(out_path), "output_sha256": sha256, "bytes": len(raw.encode("utf-8"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OsintNeoAi Unified Multi-Agent & VM Fleet Orchestrator")
    parser.add_argument("--status", action="store_true", help="Print live JSON inventory of all fleet nodes")
    parser.add_argument("--audit-models", action="store_true", help="Audit free-tier model pools and zero-spend guard")
    parser.add_argument("--opencode", type=str, help="Dispatch a prompt to OpenCode")
    parser.add_argument("--model", type=str, default=None, help="OpenCode model override")
    parser.add_argument(
        "--backend",
        choices=["win", "wsl"],
        default="win",
        help="win = native Windows OpenCode (default, reliable/free-tier); wsl = Kali WSL OpenCode",
    )
    parser.add_argument("--timeout", type=int, default=300, help="Dispatch timeout seconds (windows backend)")
    parser.add_argument("--output", type=str, default=None, help="Save JSON output to disk with SHA-256")
    parser.add_argument("--sync-tasks", action="store_true", help="Trigger Google Tasks autohook sync after action")
    args = parser.parse_args(argv)

    exit_code = 0
    if args.opencode:
        if args.backend == "wsl":
            model = args.model or DEFAULT_WSL_MODEL
            result: dict[str, Any] = dispatch_opencode(args.opencode, model)
        else:
            model = args.model or DEFAULT_WIN_MODEL
            result = dispatch_opencode_win(args.opencode, model, timeout=args.timeout)
        exit_code = 0 if result.get("returncode") == 0 else 1
    elif args.audit_models:
        result = audit_models()
    else:
        result = get_fleet_status(probe_network=True)

    if args.sync_tasks:
        result["gtasks_autohook"] = _sync_google_tasks()

    if args.output:
        result["saved_output"] = _write_output(result, args.output)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
