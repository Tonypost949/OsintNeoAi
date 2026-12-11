#!/usr/bin/env python3
"""Read-only public handle availability probe & DJ Drop brand-kit generator.

Performs zero signups, zero logins, zero first contact (respects Muse row 759 rule).
Probes candidate handles across YouTube, TikTok, Instagram, X, Facebook, and Linktree
using public HTTP GET requests and classifies each conservatively per Trinity Gate 1.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HANDLES = [
    "djdropofficial",
    "djdrop.live",
    "djdropbeats",
    "djdropmusic",
    "djdropmixes",
    "djdrop.sets",
]
PLATFORMS = [
    ("YouTube", "https://www.youtube.com/@{h}"),
    ("TikTok", "https://www.tiktok.com/@{h}"),
    ("Instagram", "https://www.instagram.com/{h}/"),
    ("X", "https://x.com/{h}"),
    ("Facebook", "https://www.facebook.com/{h}"),
    ("Linktree", "https://linktr.ee/{h}"),
]


def _p(win_path: str, wsl_path: str) -> Path:
    return Path(win_path) if os.name == "nt" else Path(wsl_path)


VAULT_ROOT = _p(r"C:\Amd949609_Antigravity_v1", "/mnt/c/Amd949609_Antigravity_v1")
AI_ARMY_DIR = VAULT_ROOT / "tools" / "ai_army"
EVIDENCE_DIRS = [
    VAULT_ROOT / "evidence",
    VAULT_ROOT / "EVIDENCE_LOCKER_MASTER",
    VAULT_ROOT / "OFFLINE_EVIDENCE_VAULT",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_handle_platform(task: tuple[str, str, str]) -> dict[str, Any]:
    handle, platform, url_tpl = task
    url = url_tpl.format(h=handle)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            status = resp.status
            final_url = resp.geturl()
            body = resp.read(16384).decode("utf-8", errors="replace")
        low_url = final_url.lower()
        low_body = body.lower()
        title_m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.DOTALL)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:120] if title_m else ""

        if "accounts/login" in low_url or "/login" in low_url or "checkpoint" in low_url:
            verdict = "INCONCLUSIVE_LOGIN_OR_WAF"
        elif any(tok in low_body for tok in ("page isn't available", "couldn't find this account", "this account doesn't exist", "the page you're looking for doesn't exist")):
            verdict = "LIKELY_AVAILABLE_SOFT_404"
        elif handle.lower().replace(".", "") in title.lower().replace(".", "") or platform.lower() in title.lower():
            verdict = "LIKELY_TAKEN_OR_ACTIVE"
        else:
            verdict = "INCONCLUSIVE_HTTP_200_SHELL"
        return {
            "handle": handle,
            "platform": platform,
            "url": url,
            "final_url": final_url,
            "http_status": status,
            "title": title,
            "verdict": verdict,
        }
    except urllib.error.HTTPError as exc:
        st = exc.code
        if st == 404:
            verdict = "LIKELY_AVAILABLE_HTTP_404"
        elif st in (401, 403, 429, 999):
            verdict = "INCONCLUSIVE_LOGIN_OR_WAF"
        else:
            verdict = f"INCONCLUSIVE_HTTP_{st}"
        return {
            "handle": handle,
            "platform": platform,
            "url": url,
            "final_url": getattr(exc, "url", url),
            "http_status": st,
            "title": "",
            "verdict": verdict,
            "error": str(exc)[:140],
        }
    except Exception as exc:
        return {
            "handle": handle,
            "platform": platform,
            "url": url,
            "final_url": None,
            "http_status": None,
            "title": "",
            "verdict": "INCONCLUSIVE_NETWORK_ERROR",
            "error": str(exc)[:140],
        }


def run_check() -> dict[str, Any]:
    tasks = [(h, p, tpl) for h in HANDLES for (p, tpl) in PLATFORMS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(probe_handle_platform, tasks))

    by_handle: dict[str, dict[str, Any]] = {h: {} for h in HANDLES}
    verdict_counts: dict[str, int] = {}
    for item in results:
        by_handle[item["handle"]][item["platform"]] = item
        v = item["verdict"]
        verdict_counts[v] = verdict_counts.get(v, 0) + 1

    payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy": "READ_ONLY_PUBLIC_HTTP_NO_SIGNUPS_NO_LOGINS_MUSE_ROW_759",
        "handles_checked": HANDLES,
        "platforms_checked": [p for p, _ in PLATFORMS],
        "total_probes": len(results),
        "verdict_counts": verdict_counts,
        "results": results,
        "brand_kit_templates": {
            "instagram_meta_hub_bio": "DJ Drop | Sets, edits & live cuts | Booking & mixes in bio",
            "short_bio": "DJ Drop — Live sets, edits & mixes. New drops weekly.",
            "linktree_slug_candidates": ["djdropofficial", "djdropbeats", "djdropmusic"],
        },
        "remaining_user_muse_steps": "Steps 01-14 of C:\\Amd949609_Antigravity_v1\\tools\\ai_army\\DJ_DROP_SOCIAL_PLAN_2026-12-10.md require Tony/Muse interactive account creation.",
    }

    md_lines = [
        "# DJ Drop Pre-Signup Public Handle Availability & Brand Kit (2026-12-10)",
        "",
        f"- **Generated (UTC):** `{payload['generated_at_utc']}`",
        f"- **Policy:** Read-only public HTTP GET checks only (zero signups, zero logins, zero first contact per Muse row 759 rule)",
        f"- **Total Probes:** `{len(results)}` (`{len(HANDLES)}` handles x `{len(PLATFORMS)}` platforms)",
        f"- **Summary Counts:** `{json.dumps(verdict_counts)}`",
        "",
        "## Availability Matrix",
        "",
        "| Handle | YouTube | TikTok | Instagram | X | Facebook | Linktree |",
        "|---|---|---|---|---|---|---|",
    ]
    for h in HANDLES:
        cells = []
        for p, _ in PLATFORMS:
            rec = by_handle[h][p]
            cells.append(f"`{rec['http_status']}` ({rec['verdict']})")
        md_lines.append(f"| `@{h}` | " + " | ".join(cells) + " |")

    md_lines.extend([
        "",
        "## Ready-to-Paste Bio & Brand Kit (Zero Spend / Steps 01-14)",
        "",
        f"- **Hub Bio (Instagram/Meta):** `{payload['brand_kit_templates']['instagram_meta_hub_bio']}`",
        f"- **Short Bio (TikTok/X/YouTube):** `{payload['brand_kit_templates']['short_bio']}`",
        f"- **Human/Muse Execution Checklist:** `C:\\Amd949609_Antigravity_v1\\tools\\ai_army\\DJ_DROP_SOCIAL_PLAN_2026-12-10.md`",
        "",
    ])
    md_text = "\n".join(md_lines)

    AI_ARMY_DIR.mkdir(parents=True, exist_ok=True)
    md_path = AI_ARMY_DIR / "DJ_DROP_HANDLE_AVAILABILITY_AND_BRAND_KIT_20261210.md"
    json_path = AI_ARMY_DIR / "DJ_DROP_HANDLE_AVAILABILITY_AND_BRAND_KIT_20261210.json"
    md_path.write_text(md_text, encoding="utf-8")
    md_sha = sha256_file(md_path)
    payload["artifacts"] = {"ai_army_md": str(md_path), "md_sha256": md_sha, "mirrored_dirs": [str(d) for d in EVIDENCE_DIRS]}
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    json_sha = sha256_file(json_path)
    payload["artifacts"]["ai_army_json"] = str(json_path)
    payload["artifacts"]["json_sha256"] = json_sha
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    for d in EVIDENCE_DIRS:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(md_path, d / md_path.name)
        shutil.copy2(json_path, d / json_path.name)

    return payload


if __name__ == "__main__":
    res = run_check()
    compact = {k: res[k] for k in ("generated_at_utc", "total_probes", "verdict_counts", "artifacts")}
    print(json.dumps(compact, indent=2, ensure_ascii=False))
