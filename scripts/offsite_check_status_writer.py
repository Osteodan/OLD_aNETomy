#!/usr/bin/env python3
"""Scrive offsite_repo_check_status.json per la UI admin (Streamlit). Chiamato da check_offsite_backup_repo_plaintext.sh."""
from __future__ import annotations

import argparse
import json
import pathlib
from datetime import datetime, timezone


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("output_path", help="Es. .../data/offsite_repo_check_status.json")
    ap.add_argument("--ok", action="store_true", help="Check riuscito")
    ap.add_argument("--exit-code", type=int, required=True)
    ap.add_argument("--repo", default="")
    ap.add_argument("--error", default="", help="Messaggio se repo non valido")
    ap.add_argument(
        "--bad-files-file",
        default="",
        help="File con un path per riga (git ls-files problematici)",
    )
    args = ap.parse_args()

    bad: list[str] = []
    if args.bad_files_file:
        p = pathlib.Path(args.bad_files_file)
        if p.is_file():
            bad = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]

    err = (args.error or "").strip() or None
    out = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": bool(args.ok),
        "exit_code": args.exit_code,
        "repo_dir": args.repo,
        "bad_files": bad,
        "error": err,
    }

    op = pathlib.Path(args.output_path)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
