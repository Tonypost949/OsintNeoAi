#!/usr/bin/env python3
"""Read-only Gate 1 Verifier for FREE TRIALS row I1163 and sheet hole counts.

Strictly read-only: performs zero sheet writes, zero logins, zero signups.
Verifies live HTTP status of both the primary Hugging Face URL and the `.hf.space`
embed URL for A1163:I1163, records exact sheet values, and writes a mirrored
overwrite-decision packet for Tony/Muse approval.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SHEET_ID = "1lrcV47uA3SN27ONWtE73jRkdctEFarS58dtZLkMEPPs"
GID = "1444136195"
SHEET_NAME = "FREE TRIALS"
TARGET_SHEET_ROW = 1163  # 1-based sheet row (cell I1163)
USER_AGENT = "Mozilla/5.0"


def _p(win_path: str, wsl_path: str) -> Path:
    return Path(win_path) if os.name == "nt" else Path(wsl_path)


VAULT_ROOT = _p(r"C:\Amd949609_Antigravity_v1", "/mnt/c/Amd949609_Antigravity_v1")
EVIDENCE_DIRS = [
    VAULT_ROOT / "evidence",
    VAULT_ROOT / "EVIDENCE_LOCKER_MASTER",
    VAULT_ROOT / "OFFLINE_EVIDENCE_VAULT",
]


def hf_space_embed(url: str) -> str | None:
    m = re.match(r"https?://huggingface\.co/spaces/([^/]+)/([^/]+)/?", url.strip())
    if not m:
        return None
    owner, name = m.groups()
    slug = (owner + "-" + name).lower().replace("_", "-")
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-")
    return f"https://{slug}.hf.space"


def fetch_csv_text() -> tuple[str, str]:
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GID}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return url, text


def probe_url(url: str, timeout: int = 15) -> dict[str, Any]:
    if not url:
        return {"url": url, "ok": False, "status": None, "error": "empty URL"}
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(8192).decode("utf-8", errors="replace")
            title_m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.DOTALL)
            title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
            snippet = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()[:240]
            return {
                "url": url,
                "final_url": resp.geturl(),
                "ok": True,
                "status": resp.status,
                "title": title,
                "snippet": snippet,
            }
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read(1024).decode("utf-8", errors="replace")
        except Exception:
            pass
        return {
            "url": url,
            "final_url": getattr(exc, "url", url),
            "ok": False,
            "status": exc.code,
            "error": str(exc)[:200],
            "snippet": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()[:240],
        }
    except Exception as exc:
        return {
            "url": url,
            "final_url": None,
            "ok": False,
            "status": None,
            "error": str(exc)[:200],
        }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_verification() -> dict[str, Any]:
    csv_url, csv_text = fetch_csv_text()
    rows = list(csv.reader(io.StringIO(csv_text)))
    headers = rows[0] if rows else []

    hf_remaining = 0
    nonhf_remaining = 0
    for idx, r in enumerate(rows[1:], start=2):
        name = (r[0] if len(r) > 0 else "").strip()
        if not name:
            continue
        website = (r[1] if len(r) > 1 else "").strip()
        status = (r[8] if len(r) > 8 else "").strip()
        if not status or status.lower() == "not started":
            if "huggingface.co/spaces" in website.lower():
                hf_remaining += 1
            else:
                nonhf_remaining += 1

    if len(rows) < TARGET_SHEET_ROW:
        raise RuntimeError(f"Sheet only has {len(rows)} rows; cannot read row {TARGET_SHEET_ROW}")

    target_row = rows[TARGET_SHEET_ROW - 1]
    row_dict = {}
    for col_idx in range(min(9, max(len(headers), len(target_row)))):
        col_letter = chr(ord("A") + col_idx)
        hdr = headers[col_idx] if col_idx < len(headers) else f"Col_{col_letter}"
        val = target_row[col_idx] if col_idx < len(target_row) else ""
        row_dict[f"{col_letter} ({hdr})"] = val

    name_1163 = (target_row[0] if len(target_row) > 0 else "").strip()
    website_1163 = (target_row[1] if len(target_row) > 1 else "").strip()
    status_1163 = (target_row[8] if len(target_row) > 8 else "").strip()
    embed_url = hf_space_embed(website_1163)

    main_probe = probe_url(website_1163)
    embed_probe = probe_url(embed_url or "")

    # Recommended replacement decision based strictly on observed HTTP codes
    ts_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    embed_st = embed_probe.get("status")
    main_st = main_probe.get("status")
    if embed_st == 404 or main_st == 404:
        verdict = "DEAD_404_CONFIRMED"
        recommended_cell = (
            f"Dead — HF 404; embed status={embed_st}, space status={main_st}; "
            f"embed/source not found; verified {ts_utc} (awaiting Tony/Muse overwrite approval)"
        )
    elif embed_st == 200 and main_st == 200:
        verdict = "LIVE_HTTP_200_BOTH"
        recommended_cell = status_1163
    else:
        verdict = f"REVIEW_REQUIRED_MAIN_{main_st}_EMBED_{embed_st}"
        recommended_cell = (
            f"Blocked/Review — space status={main_st}, embed status={embed_st}; "
            f"verified {ts_utc}"
        )

    packet: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sheet": SHEET_NAME,
        "sheet_id": SHEET_ID,
        "gid": GID,
        "csv_url": csv_url,
        "total_csv_rows": len(rows),
        "remaining_counts": {
            "hf_remaining": hf_remaining,
            "nonhf_remaining": nonhf_remaining,
        },
        "target_cell": f"I{TARGET_SHEET_ROW}",
        "target_range": f"A{TARGET_SHEET_ROW}:I{TARGET_SHEET_ROW}",
        "name": name_1163,
        "website": website_1163,
        "embed_url": embed_url,
        "current_i1163_value": status_1163,
        "overwritten": False,
        "overwrite_blocked_by": "no-overwrite-nonblank governance rule (awaiting explicit Tony/Muse authorization)",
        "gate1_probes": {
            "main_space_url": main_probe,
            "embed_url": embed_probe,
        },
        "gate1_verdict": verdict,
        "recommended_replacement_value": recommended_cell,
    }

    md_lines = [
        "# FREE TRIALS `I1163` Gate 1 Live Verification & Overwrite Decision Packet (2026-12-10)",
        "",
        f"- **Generated (UTC):** `{packet['generated_at_utc']}`",
        f"- **Sheet:** `{SHEET_NAME}` (`https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid={GID}`)",
        f"- **CSV Hole Scan:** `hf_remaining={hf_remaining}`, `nonhf_remaining={nonhf_remaining}` (across `{len(rows)}` CSV rows)",
        f"- **Target Range:** `A{TARGET_SHEET_ROW}:I{TARGET_SHEET_ROW}` (`I{TARGET_SHEET_ROW}`)",
        f"- **Overwritten?** `false` (`{packet['overwrite_blocked_by']}`)",
        "",
        "## Exact Row Values (`A1163:I1163`)",
        "",
    ]
    for k, v in row_dict.items():
        md_lines.append(f"- **{k}:** `{v}`")
    md_lines.extend([
        "",
        "## Live Gate 1 HTTP Probes",
        "",
        f"- **Primary URL:** `{website_1163}` -> HTTP `{main_st}` (final: `{main_probe.get('final_url')}`, title: `{main_probe.get('title', '')}`)",
        f"- **Embed URL:** `{embed_url}` -> HTTP `{embed_st}` (final: `{embed_probe.get('final_url')}`, error: `{embed_probe.get('error', '')}`)",
        f"- **Gate 1 Verdict:** `{verdict}`",
        "",
        "## Nonblank Overwrite Decision",
        "",
        f"- **Current `I{TARGET_SHEET_ROW}` value:** `{status_1163}`",
        f"- **Recommended replacement (if approved by Tony/Muse):** `{recommended_cell}`",
        "",
    ])
    md_text = "\n".join(md_lines)
    json_text = json.dumps(packet, indent=2, ensure_ascii=False)

    primary_dir = EVIDENCE_DIRS[0]
    primary_dir.mkdir(parents=True, exist_ok=True)
    md_path = primary_dir / "I1163_OVERWRITE_DECISION_PACKET_20261210.md"
    json_path = primary_dir / "I1163_OVERWRITE_DECISION_PACKET_20261210.json"
    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(json_text, encoding="utf-8")

    md_sha = sha256_file(md_path)
    json_sha = sha256_file(json_path)
    mirrored: list[str] = []
    for d in EVIDENCE_DIRS[1:]:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(md_path, d / md_path.name)
        shutil.copy2(json_path, d / json_path.name)
        mirrored.append(str(d / md_path.name))
        mirrored.append(str(d / json_path.name))

    packet["artifacts"] = {
        "md_path": str(md_path),
        "md_sha256": md_sha,
        "json_path": str(json_path),
        "json_sha256": json_sha,
        "mirrored_paths": mirrored,
    }
    json_path.write_text(json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8")
    packet["artifacts"]["json_sha256_final"] = sha256_file(json_path)
    for d in EVIDENCE_DIRS[1:]:
        shutil.copy2(json_path, d / json_path.name)

    return packet


if __name__ == "__main__":
    res = run_verification()
    print(json.dumps(res, indent=2, ensure_ascii=False))
