#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ripristina `testo_colloquio_grezzo` da file ASR originali (bypass UI Streamlit).

Evita re-anonimizzazioni a catena e widget stale: legge il file grezzo, bonifica
eventuali artefatti «oltre oltre…», anonimizza una sola volta e scrive su DB
(grezzo + testo_colloquio, azzera bozza Step 1 e cache).

Esempi:
  python tools/ripristina_grezzo_da_asr.py --colloquio 177
  python tools/ripristina_grezzo_da_asr.py --colloquio 177 --file "D:\\path\\trascrizione.txt"
  python tools/ripristina_grezzo_da_asr.py --manifest tools/grezzo_asr_manifest.json
  python tools/ripristina_grezzo_da_asr.py --scan-corrotti
  python tools/ripristina_grezzo_da_asr.py --restore-corrotti
  python tools/ripristina_grezzo_da_asr.py --suggest-manifest > tools/grezzo_asr_manifest.json
  python tools/ripristina_grezzo_da_asr.py --colloquio 177 --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_MANIFEST = Path(__file__).resolve().parent / "grezzo_asr_manifest.json"
DEFAULT_AUDIO_ROOT = Path(r"c:\Users\sfeno\OneDrive\Pazienti-Audio")

from core.colloquio_grezzo_repair import (  # noqa: E402
    anonimizza_grezzo_una_volta,
    ha_artifacti_grezzo_corrotti,
    repair_grezzo_anonymization_artifacts,
)
from core.config import Config  # noqa: E402
from core.database import DatabaseManager  # noqa: E402
from core.date_utils import DateUtils  # noqa: E402
from models.colloqui import ColloquioModel  # noqa: E402
from tools.asr_file_finder import find_asr_for_colloquio  # noqa: E402


def _parse_data_colloquio(raw) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if raw:
        parsed = DateUtils.parse_date(str(raw))
        if parsed:
            return parsed
    return datetime.now()


def _leggi_asr(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"File ASR non trovato: {path}")
    return path.read_text(encoding="utf-8", errors="replace").strip()


def _clear_step1_sql() -> str:
    return """
        testo_colloquio_pulito = NULL,
        testo_colloquio_pulito_verificato = 0,
        testo_colloquio_pulito_verificato_at = NULL,
        data_analisi = NULL,
        step1_snapshot_json = NULL,
        step1_clinical_extract = NULL,
        step1_clinical_extract_json = NULL,
        step1_clinical_extract_hash = NULL,
        step1_clinical_extract_model = NULL,
        step1_clinical_extract_updated_at = NULL,
        step1_source_replaced = 0,
        step1_source_replaced_at = NULL
    """


def _carica_colloquio(cm: ColloquioModel, colloquio_id: int) -> dict | None:
    return cm.get_colloquio_by_id(colloquio_id)


def ripristina_uno(
    cm: ColloquioModel,
    colloquio_id: int,
    asr_path: Path,
    *,
    dry_run: bool = False,
    skip_anonymize: bool = False,
) -> bool:
    coll = _carica_colloquio(cm, colloquio_id)
    if not coll:
        print(f"  [ERR] Colloquio {colloquio_id} non trovato.")
        return False

    paziente_id = coll.get("paziente_id")
    grezzo_db = (coll.get("testo_colloquio_grezzo") or coll.get("testo_colloquio") or "").strip()
    grezzo_file = _leggi_asr(asr_path)
    if not grezzo_file:
        print(f"  [ERR] File ASR vuoto: {asr_path}")
        return False

    repaired_raw, was_repaired = repair_grezzo_anonymization_artifacts(grezzo_file)
    if skip_anonymize:
        grezzo_finale = repaired_raw
        n_anon = 0
    else:
        data_ref = _parse_data_colloquio(coll.get("data_colloquio"))
        grezzo_finale, n_anon = anonimizza_grezzo_una_volta(
            repaired_raw,
            paziente_id=paziente_id,
            data_riferimento=data_ref,
        )

    corrupt_db = ha_artifacti_grezzo_corrotti(grezzo_db)
    print(f"--- Colloquio {colloquio_id} (paziente {paziente_id}) ---")
    print(f"  ASR: {asr_path} ({len(grezzo_file)} char file)")
    print(f"  DB grezzo attuale: {len(grezzo_db)} char{'  [CORROTTO]' if corrupt_db else ''}")
    print(f"  Grezzo ripristinato: {len(grezzo_finale)} char (anonimizzazioni: {n_anon})")
    if was_repaired:
        print("  Bonifica artefatti sul file ASR applicata.")

    if dry_run:
        print("  [dry-run] Nessuna scrittura su DB.")
        return True

    if skip_anonymize:
        with cm.db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""
                UPDATE colloqui
                SET testo_colloquio = ?,
                    testo_colloquio_grezzo = ?,
                    durata_minuti = ?,
                    {_clear_step1_sql()}
                WHERE id = ?
                """,
                (
                    grezzo_finale,
                    grezzo_finale,
                    max(1, len(grezzo_finale) // 100),
                    colloquio_id,
                ),
            )
            conn.commit()
    else:
        ok, _n = cm.ripristina_grezzo_da_asr_testo(colloquio_id, grezzo_file)
        if not ok:
            print(f"  [ERR] Scrittura grezzo fallita per colloquio {colloquio_id}.")
            return False
        with cm.db.get_connection() as conn:
            conn.execute(
                "UPDATE colloqui SET durata_minuti = ? WHERE id = ?",
                (max(1, len(grezzo_finale) // 100), colloquio_id),
            )
            conn.commit()

    cm.invalidate_colloqui_list_cache(paziente_id)
    print(f"  [OK] Grezzo ripristinato su colloquio {colloquio_id}.")
    return True


def scan_corrotti(db: DatabaseManager) -> list[tuple[int, str, int]]:
    out: list[tuple[int, str, int]] = []
    with db.get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, paziente_id,
                   COALESCE(testo_colloquio_grezzo, testo_colloquio, '') AS g
            FROM colloqui
            """
        ).fetchall()
    for cid, pid, g in rows:
        txt = (g or "").strip()
        if txt and ha_artifacti_grezzo_corrotti(txt):
            out.append((int(cid), str(pid), len(txt)))
    return out


def _load_manifest(path: Path) -> dict[int, Path]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[int, Path] = {}
    for k, v in data.items():
        out[int(k)] = Path(str(v))
    return out


def _resolve_asr_path(
    cm: ColloquioModel,
    colloquio_id: int,
    *,
    manifest: dict[int, Path],
    audio_root: Path | None,
    file_override: Path | None,
) -> Path | None:
    if file_override is not None:
        return file_override
    if colloquio_id in manifest:
        return manifest[colloquio_id]
    if audio_root is None or not audio_root.is_dir():
        return None
    coll = _carica_colloquio(cm, colloquio_id)
    if not coll:
        return None
    return find_asr_for_colloquio(coll, audio_root)


def suggest_manifest(
    cm: ColloquioModel,
    db: DatabaseManager,
    *,
    manifest: dict[int, Path],
    audio_root: Path,
    only_corrotti: bool = True,
) -> dict[int, Path]:
    """Propone mapping colloquio → ASR (manifest + auto-detect)."""
    ids: list[int]
    if only_corrotti:
        ids = [cid for cid, _pid, _ln in scan_corrotti(db)]
    else:
        with db.get_connection() as conn:
            ids = [int(r[0]) for r in conn.execute("SELECT id FROM colloqui ORDER BY id")]
    out: dict[int, Path] = dict(manifest)
    for cid in ids:
        if cid in out:
            continue
        path = _resolve_asr_path(cm, cid, manifest=out, audio_root=audio_root, file_override=None)
        if path is not None:
            out[cid] = path
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Ripristina grezzo colloquio da file ASR")
    ap.add_argument("--colloquio", type=int, default=None, help="ID colloquio (es. 177)")
    ap.add_argument("--file", default=None, help="Percorso file ASR (override manifest)")
    ap.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="JSON { \"id_colloquio\": \"path.txt\", ... }",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--skip-anonymize",
        action="store_true",
        help="Salva testo file bonificato senza anonimizzazione (solo emergenza)",
    )
    ap.add_argument(
        "--scan-corrotti",
        action="store_true",
        help="Elenca colloqui con grezzo corrotto in DB",
    )
    ap.add_argument(
        "--audio-root",
        default=str(DEFAULT_AUDIO_ROOT),
        help="Cartella Pazienti-Audio per auto-ricerca file ASR",
    )
    ap.add_argument(
        "--restore-corrotti",
        action="store_true",
        help="Ripristina tutti i colloqui corrotti (manifest + auto-detect ASR)",
    )
    ap.add_argument(
        "--suggest-manifest",
        action="store_true",
        help="Stampa JSON colloquio→ASR per i corrotti (manifest + auto-detect)",
    )
    args = ap.parse_args()

    db = DatabaseManager(Config.DB_PATH)
    cm = ColloquioModel(db)

    manifest_path = Path(args.manifest)
    manifest: dict[int, Path] = _load_manifest(manifest_path) if manifest_path.is_file() else {}
    audio_root = Path(args.audio_root) if args.audio_root else None

    if args.scan_corrotti:
        bad = scan_corrotti(db)
        if not bad:
            print("Nessun colloquio con artefatti «oltre oltre» / circa annidati rilevati.")
            return 0
        print(f"Colloqui con grezzo sospetto ({len(bad)}):")
        for cid, pid, ln in bad:
            print(f"  id={cid} paziente={pid} len={ln}")
        if audio_root and audio_root.is_dir():
            print("\nMapping proposto (manifest + auto-detect):")
            suggested = suggest_manifest(cm, db, manifest=manifest, audio_root=audio_root)
            for cid, pid, _ in bad:
                if cid in suggested:
                    print(f"  id={cid} -> {suggested[cid]}")
                else:
                    print(f"  id={cid} -> [ASR non trovato, usa --file]")
        elif manifest:
            print("\nRipristinabili da manifest:")
            for cid, pid, _ in bad:
                if cid in manifest:
                    print(f"  id={cid} -> {manifest[cid]}")
        return 0

    if args.suggest_manifest:
        if not audio_root or not audio_root.is_dir():
            print(f"Cartella ASR non valida: {audio_root}")
            return 1
        suggested = suggest_manifest(cm, db, manifest=manifest, audio_root=audio_root)
        payload = {str(k): str(v) for k, v in sorted(suggested.items())}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    jobs: list[tuple[int, Path]] = []

    if args.restore_corrotti:
        if not audio_root or not audio_root.is_dir():
            print(f"Cartella ASR non valida: {audio_root}")
            return 1
        suggested = suggest_manifest(cm, db, manifest=manifest, audio_root=audio_root)
        bad_ids = {cid for cid, _pid, _ln in scan_corrotti(db)}
        for cid in sorted(bad_ids):
            path = suggested.get(cid)
            if path:
                jobs.append((cid, path))
            else:
                print(f"[SKIP] Colloquio {cid}: file ASR non trovato (aggiungi al manifest o --file).")
    elif args.colloquio is not None:
        asr = Path(args.file) if args.file else _resolve_asr_path(
            cm,
            args.colloquio,
            manifest=manifest,
            audio_root=audio_root,
            file_override=None,
        )
        if asr is None:
            print(
                f"Colloquio {args.colloquio}: ASR non trovato. "
                f"Usa --file, manifest {manifest_path}, o --audio-root."
            )
            return 1
        jobs.append((args.colloquio, asr))
    elif manifest_path.is_file():
        for cid, path in manifest.items():
            jobs.append((cid, path))
    else:
        ap.print_help()
        return 1

    ok = 0
    for cid, path in jobs:
        try:
            if ripristina_uno(cm, cid, path, dry_run=args.dry_run, skip_anonymize=args.skip_anonymize):
                ok += 1
        except Exception as exc:
            print(f"  [ERR] Colloquio {cid}: {exc}")

    print(f"\nCompletati: {ok}/{len(jobs)}")
    return 0 if ok == len(jobs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
