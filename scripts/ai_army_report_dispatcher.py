#!/usr/bin/env python3
"""Consolidate, QA-audit, and SMTP-dispatch AI Army per-row reports (Law 15).

Reads all per_row_reports_2026-12-10_*.json files without modifying originals,
flags template QA mismatches where `new` contradicts `why`, writes mirrored MD/JSON/CSV
artifacts, loads SMTP credentials strictly from env or smtp_osintneoai.env, and
with --send dispatches one consolidated audit email + attachment and writes a receipt.
"""

from __future__ import annotations

import argparse
import csv
import email.utils
import hashlib
import json
import os
import re
import shutil
import smtplib
import ssl
from collections import Counter
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any


def _p(win_path: str, wsl_path: str) -> Path:
    return Path(win_path) if os.name == "nt" else Path(wsl_path)


VAULT_ROOT = _p(r"C:\Amd949609_Antigravity_v1", "/mnt/c/Amd949609_Antigravity_v1")
REPORTS_DIR = VAULT_ROOT / "tools" / "ai_army" / "reports"
SMTP_ENV_PATH = VAULT_ROOT / "Amd949609_keys" / "smtp_osintneoai.env"
I1163_PACKET_JSON = VAULT_ROOT / "evidence" / "I1163_OVERWRITE_DECISION_PACKET_20261210.json"
EVIDENCE_DIRS = [
    VAULT_ROOT / "evidence",
    VAULT_ROOT / "EVIDENCE_LOCKER_MASTER",
    VAULT_ROOT / "OFFLINE_EVIDENCE_VAULT",
]
RECIPIENTS = ["osintneoai@muse.ai", "amd949609@gmail.com"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_smtp_config() -> dict[str, str]:
    cfg: dict[str, str] = {}
    if SMTP_ENV_PATH.exists():
        for raw_line in SMTP_ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    for key in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_RECIPIENT_EMAIL"):
        if os.environ.get(key):
            cfg[key] = os.environ[key]
    return cfg


def classify_verdict(new_text: str) -> str:
    low = new_text.strip().lower()
    if low.startswith("checked"):
        return "Checked"
    if low.startswith("dead"):
        return "Dead"
    if low.startswith("blocked"):
        return "Blocked"
    return "Other"


def detect_qa_mismatch(verdict: str, new_text: str, why_text: str) -> str | None:
    new_l = new_text.lower()
    why_l = why_text.lower()
    if verdict == "Blocked" and ("503" in new_l or "502" in new_l or "404" in new_l):
        if "http 200" in why_l or "reachable (http 200)" in why_l:
            return "Blocked_status_paired_with_HTTP_200_why"
    if verdict == "Dead" and "404" in new_l and "http 200" in why_l:
        return "Dead_404_status_paired_with_HTTP_200_why"
    if verdict == "Checked" and ("404" in why_l or "503" in why_l) and "200" not in why_l:
        return "Checked_status_paired_with_error_why"
    return None


def consolidate_and_audit() -> tuple[dict[str, Any], dict[str, Path]]:
    batch_files = sorted(REPORTS_DIR.glob("per_row_reports_2026-12-10_*.json"))
    if not batch_files:
        raise FileNotFoundError(f"No per_row_reports_2026-12-10_*.json found in {REPORTS_DIR}")

    batch_records: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []
    verdict_counts: Counter[str] = Counter()
    qa_mismatches: list[dict[str, Any]] = []
    row_numbers: list[int] = []

    for bf in batch_files:
        b_sha = sha256_file(bf)
        data = json.loads(bf.read_text(encoding="utf-8"))
        reports = data.get("reports", []) if isinstance(data, dict) else []
        batch_records.append({
            "file": bf.name,
            "path": str(bf),
            "sha256": b_sha,
            "generated": data.get("generated") if isinstance(data, dict) else None,
            "status": data.get("status") if isinstance(data, dict) else None,
            "report_count": len(reports),
        })
        for r in reports:
            row_num = int(r.get("row", 0) or 0)
            new_val = str(r.get("new", ""))
            why_val = str(r.get("why", ""))
            verdict = classify_verdict(new_val)
            verdict_counts[verdict] += 1
            if row_num:
                row_numbers.append(row_num)
            mismatch = detect_qa_mismatch(verdict, new_val, why_val)
            if mismatch:
                qa_mismatches.append({
                    "batch_file": bf.name,
                    "row": row_num,
                    "name": r.get("name", ""),
                    "verdict": verdict,
                    "mismatch_type": mismatch,
                    "new": new_val,
                    "why": why_val,
                })
            all_rows.append({
                "batch_file": bf.name,
                "to": r.get("to", ""),
                "sheet": r.get("sheet", ""),
                "row": row_num,
                "column": r.get("column", ""),
                "name": r.get("name", ""),
                "old": r.get("old", ""),
                "verdict": verdict,
                "new": new_val,
                "why": why_val,
                "qa_mismatch": mismatch or "",
            })

    all_rows.sort(key=lambda item: (item["row"], item["batch_file"]))
    unique_rows = sorted(set(row_numbers))
    duplicate_rows = [
        {"row": r_num, "count": cnt}
        for r_num, cnt in sorted(Counter(row_numbers).items())
        if cnt > 1
    ]

    i1163_ref: dict[str, Any] = {}
    if I1163_PACKET_JSON.exists():
        try:
            pkt = json.loads(I1163_PACKET_JSON.read_text(encoding="utf-8"))
            i1163_ref = {
                "packet_path": str(I1163_PACKET_JSON),
                "gate1_verdict": pkt.get("gate1_verdict"),
                "overwritten": pkt.get("overwritten"),
                "current_i1163_value": pkt.get("current_i1163_value"),
                "recommended_replacement_value": pkt.get("recommended_replacement_value"),
            }
        except Exception as exc:
            i1163_ref = {"error": str(exc)}

    primary_dir = EVIDENCE_DIRS[0]
    primary_dir.mkdir(parents=True, exist_ok=True)
    csv_path = primary_dir / "AI_ARMY_FREE_TRIALS_CONSOLIDATED_20261210.csv"
    md_path = primary_dir / "AI_ARMY_FREE_TRIALS_AUDIT_AND_DISPATCH_20261210.md"
    json_path = primary_dir / "AI_ARMY_FREE_TRIALS_AUDIT_AND_DISPATCH_20261210.json"

    with csv_path.open("w", encoding="utf-8", newline="") as cf:
        writer = csv.DictWriter(
            cf,
            fieldnames=["row", "name", "verdict", "old", "new", "why", "qa_mismatch", "batch_file", "to", "sheet", "column"],
        )
        writer.writeheader()
        for r in all_rows:
            writer.writerow(r)
    csv_sha = sha256_file(csv_path)

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "reports_dir": str(REPORTS_DIR),
        "batch_files_count": len(batch_files),
        "total_row_reports": len(all_rows),
        "unique_row_count": len(unique_rows),
        "row_range": {"min_row": unique_rows[0] if unique_rows else None, "max_row": unique_rows[-1] if unique_rows else None},
        "duplicate_rows": duplicate_rows,
        "verdict_counts": dict(verdict_counts),
        "qa_mismatch_count": len(qa_mismatches),
        "qa_mismatches": qa_mismatches,
        "i1163_decision_packet": i1163_ref,
        "source_batches": batch_records,
        "consolidated_csv": {"path": str(csv_path), "sha256": csv_sha, "size_bytes": csv_path.stat().st_size},
    }

    md_lines = [
        "# AI Army FREE TRIALS Per-Row Audit & Dispatch Summary (2026-12-10)",
        "",
        f"- **Generated (UTC):** `{summary['generated_at_utc']}`",
        f"- **Source Batch Files:** `{len(batch_files)}` files in `{REPORTS_DIR}` (originals preserved)",
        f"- **Total Row Reports:** `{len(all_rows)}` (`{len(unique_rows)}` unique rows, range `{summary['row_range']['min_row']}..{summary['row_range']['max_row']}`)",
        f"- **Verdict Breakdown:** `Checked={verdict_counts.get('Checked', 0)}`, `Dead={verdict_counts.get('Dead', 0)}`, `Blocked={verdict_counts.get('Blocked', 0)}`, `Other={verdict_counts.get('Other', 0)}`",
        f"- **QA Mismatches (`new` vs `why`):** `{len(qa_mismatches)}`",
        f"- **Consolidated CSV:** `{csv_path}` (SHA-256 `{csv_sha}`)",
        "",
        "## I1163 Overwrite Decision Reference",
        "",
        f"- **Packet:** `{i1163_ref.get('packet_path', str(I1163_PACKET_JSON))}`",
        f"- **Gate 1 Verdict:** `{i1163_ref.get('gate1_verdict', 'N/A')}` | **Overwritten:** `{i1163_ref.get('overwritten', False)}`",
        "",
        "## QA Mismatch Findings (`new` vs `why`)",
        "",
    ]
    if qa_mismatches:
        md_lines.append("| Row | Name | Verdict | Mismatch Type | Batch File |")
        md_lines.append("|---:|---|---|---|---|")
        for m in qa_mismatches:
            md_lines.append(f"| {m['row']} | {m['name']} | {m['verdict']} | {m['mismatch_type']} | {m['batch_file']} |")
    else:
        md_lines.append("- None detected.")

    md_lines.extend([
        "",
        "## Source Batch Files (SHA-256 Verified)",
        "",
        "| Batch File | Reports | Status | SHA-256 |",
        "|---|---:|---|---|",
    ])
    for b in batch_records:
        md_lines.append(f"| {b['file']} | {b['report_count']} | {b['status']} | `{b['sha256']}` |")

    md_text = "\n".join(md_lines) + "\n"
    md_path.write_text(md_text, encoding="utf-8")
    md_sha = sha256_file(md_path)
    summary["consolidated_md"] = {"path": str(md_path), "sha256": md_sha, "size_bytes": md_path.stat().st_size}
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    json_sha = sha256_file(json_path)
    summary["consolidated_json"] = {"path": str(json_path), "sha256": json_sha}
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    for target_dir in EVIDENCE_DIRS[1:]:
        target_dir.mkdir(parents=True, exist_ok=True)
        for p in (csv_path, md_path, json_path):
            shutil.copy2(p, target_dir / p.name)

    return summary, {"csv": csv_path, "md": md_path, "json": json_path}


def send_audit_email(summary: dict[str, Any], paths: dict[str, Path]) -> dict[str, Any]:
    cfg = load_smtp_config()
    host = cfg.get("SMTP_HOST", "smtp.gmail.com")
    port = int(cfg.get("SMTP_PORT", "587"))
    user = cfg.get("SMTP_USER", "")
    password = cfg.get("SMTP_PASSWORD", "")
    if not user or not password:
        return {"smtp_ok": False, "error": f"SMTP credentials missing from env and {SMTP_ENV_PATH}"}

    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = ", ".join(RECIPIENTS)
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid(domain="osintneoai.local")
    msg["Subject"] = (
        f"[OsintNeoAi AI Army] Consolidated 2026-12-10 Audit: "
        f"{summary['batch_files_count']} Batches / {summary['total_row_reports']} Rows "
        f"+ I1163 Gate 1 Packet"
    )

    vc = summary["verdict_counts"]
    i1163 = summary.get("i1163_decision_packet", {})
    body_lines = [
        "OsintNeoAi Autonomous AI Army Consolidation & QA Audit Receipt",
        "=================================================================",
        f"Generated UTC: {summary['generated_at_utc']}",
        f"Source Batch Files: {summary['batch_files_count']}",
        f"Total Row Reports: {summary['total_row_reports']} (Unique rows: {summary['unique_row_count']}, range {summary['row_range']['min_row']}..{summary['row_range']['max_row']})",
        f"Verdicts: Checked={vc.get('Checked', 0)}, Dead={vc.get('Dead', 0)}, Blocked={vc.get('Blocked', 0)}, Other={vc.get('Other', 0)}",
        f"QA Mismatches (new verdict vs why text): {summary['qa_mismatch_count']}",
        "",
        "Named Blocker — FREE TRIALS Row I1163 Overwrite Decision Packet:",
        f"  Packet: {i1163.get('packet_path', str(I1163_PACKET_JSON))}",
        f"  Gate 1 Live Probe Verdict: {i1163.get('gate1_verdict', 'N/A')}",
        f"  Overwritten in Sheet: {i1163.get('overwritten', False)} (preserved pending Tony/Muse decision)",
        f"  Current I1163 Value: {i1163.get('current_i1163_value', 'N/A')}",
        f"  Recommended Value: {i1163.get('recommended_replacement_value', 'N/A')}",
        "",
        "Consolidated Artifacts (Attached CSV + Vault SHA-256):",
        f"  CSV: {paths['csv']} (SHA-256: {summary['consolidated_csv']['sha256']})",
        f"  MD:  {paths['md']} (SHA-256: {summary['consolidated_md']['sha256']})",
        f"  JSON:{paths['json']} (SHA-256: {sha256_file(paths['json'])})",
        "",
        "All 18 Source Batch SHA-256 Checksums:",
    ]
    for b in summary["source_batches"]:
        body_lines.append(f"  - {b['file']} ({b['report_count']} rows): {b['sha256']}")

    msg.set_content("\n".join(body_lines))
    csv_bytes = paths["csv"].read_bytes()
    msg.add_attachment(csv_bytes, maintype="text", subtype="csv", filename=paths["csv"].name)

    ctx = ssl.create_default_context()
    with smtplib.SMTP(host, port, timeout=25) as srv:
        srv.ehlo()
        srv.starttls(context=ctx)
        srv.ehlo()
        srv.login(user, password)
        refused = srv.send_message(msg, from_addr=user, to_addrs=RECIPIENTS)

    receipt = {
        "smtp_ok": len(refused) == 0,
        "sent_utc": datetime.now(timezone.utc).isoformat(),
        "smtp_host": host,
        "smtp_port": port,
        "sender": user,
        "recipients": RECIPIENTS,
        "refused": refused,
        "message_id": msg["Message-ID"],
        "subject": msg["Subject"],
        "attachment": {"name": paths["csv"].name, "sha256": summary["consolidated_csv"]["sha256"], "bytes": len(csv_bytes)},
        "batch_files_count": summary["batch_files_count"],
        "total_row_reports": summary["total_row_reports"],
        "qa_mismatch_count": summary["qa_mismatch_count"],
        "source_batches_sha256": {b["file"]: b["sha256"] for b in summary["source_batches"]},
    }
    receipt_path = REPORTS_DIR / "DISPATCH_RECEIPT_20261210.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    receipt["receipt_path"] = str(receipt_path)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate, QA-audit, and SMTP-dispatch AI Army per-row reports")
    parser.add_argument("--send", action="store_true", help="Dispatch consolidated digest email via STARTTLS SMTP")
    args = parser.parse_args(argv)

    summary, paths = consolidate_and_audit()
    out: dict[str, Any] = {
        "batch_files_count": summary["batch_files_count"],
        "total_row_reports": summary["total_row_reports"],
        "unique_row_count": summary["unique_row_count"],
        "verdict_counts": summary["verdict_counts"],
        "qa_mismatch_count": summary["qa_mismatch_count"],
        "consolidated_csv": summary["consolidated_csv"],
        "consolidated_md": summary["consolidated_md"],
        "consolidated_json": summary["consolidated_json"],
    }
    if args.send:
        out["dispatch_receipt"] = send_audit_email(summary, paths)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if args.send and not out["dispatch_receipt"].get("smtp_ok"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
