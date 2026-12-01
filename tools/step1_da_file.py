# -*- coding: utf-8 -*-
"""Genera lo STEP 1 a partire da un file di colloquio grezzo (.txt), senza DB.

Flusso fedele alla pipeline app (solo Step 1 + compilazione SOAP deterministica):
  grezzo file -> (opz.) anonimizzazione -> LLM Step 1 (narrativa + facts)
  -> parse/bonifica -> compila_soap_da_narrativa_step1 (O ripartito, DS->ICF, ecc.)

Richiede la chiave Gemini (NON viene salvata):
  PowerShell:  $env:GEMINI_API_KEY="la-tua-chiave"; python tools/step1_da_file.py --input "C:/percorso/colloquio.txt"
  oppure:      python tools/step1_da_file.py --input "..." --api-key "la-tua-chiave"

Output completo (UTF-8) in: tools/_step1_da_file_<nomefile>.txt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_ANETOMY_DIR = Path(__file__).resolve().parent.parent
if str(_ANETOMY_DIR) not in sys.path:
    sys.path.insert(0, str(_ANETOMY_DIR))

from core.clinical_extract_step1 import build_step1_user_prompt, parse_step1_json_response


def _run_llm_raw(svc, grezzo: str, api_key: str, modello: str) -> tuple[str, float]:
    """Chiamata LLM Step 1 (replica fedele di tools/diag_step1.py)."""
    import time

    import google.generativeai as genai

    genai.configure(api_key=api_key)
    generation_config = {"temperature": 0.15, "top_p": 0.85, "top_k": 25, "max_output_tokens": 8192}
    model = genai.GenerativeModel(model_name=modello, generation_config=generation_config)
    full_prompt = (
        f"{svc.SYSTEM_INSTRUCTIONS}\n\n"
        "**STEP 1 — Medical Clinical Scribe: JSON con `narrativa_clinica_estratta` "
        "(sezioni ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN); **vietato** JSON `analisi_soap`, codici ICD/ICF:**\n"
        + build_step1_user_prompt(grezzo)
    )
    t0 = time.time()
    response = svc._generate_content_with_rpc_timeout(model, full_prompt, svc.GEMINI_RPC_TIMEOUT_SEC)
    return (svc._extract_response_text(response) or ""), time.time() - t0


def _api_key_da_db(user_id: int | None = None) -> str:
    """Recupera (e decifra) la chiave Gemini salvata in utenti.gemini_api_key_encrypted."""
    try:
        from core.config import Config
        from core.crypto_manager import CryptoManager
        from core.database import DatabaseManager

        db = DatabaseManager(Config.DB_PATH)
        with db.get_connection() as conn:
            cur = conn.cursor()
            if user_id is not None:
                row = cur.execute(
                    "SELECT gemini_api_key_encrypted FROM utenti WHERE id=?", (user_id,)
                ).fetchone()
            else:
                row = cur.execute(
                    "SELECT gemini_api_key_encrypted FROM utenti "
                    "WHERE gemini_api_key_encrypted IS NOT NULL "
                    "AND length(trim(gemini_api_key_encrypted))>0 ORDER BY id LIMIT 1"
                ).fetchone()
        if row and row[0]:
            return (CryptoManager.decrypt_api_key(row[0]) or "").strip()
    except Exception:
        pass
    return ""


def _e_icf(c: dict) -> bool:
    try:
        from core.codici_soap_sezioni import riga_e_icf

        return riga_e_icf(c)
    except Exception:
        return str(c.get("tipo") or "").strip().upper() == "ICF"


def _genera_codici(narrativa: str, soap: dict, modalita: str, *, usa_who: bool, api_key: str) -> list:
    """Selezione DETERMINISTICA: concetti da S/O → codici da tabella locale (→ WHO fallback).

    Niente generazione-codice da LLM: ICD/OSICS dalle tabelle, ICF dalle DS (regole).
    """
    from core.codici_selezione_da_soap import (
        concetti_da_testo,
        concetti_nosologici_da_soap,
        seleziona_codici_da_soap,
        unisci_concetti,
    )

    # Unione: problemi_clinici ∪ sintomi S (già in concetti_nosologici_da_soap) ∪ narrativa nota.
    concetti = unisci_concetti(
        concetti_nosologici_da_soap(soap),
        concetti_da_testo(narrativa),
    )
    print(f"[codici] concetti nosologici: {len(concetti)} -> {[c.get('termine') for c in concetti]}")
    return seleziona_codici_da_soap(
        soap,
        modalita=modalita,
        concetti=concetti,
        usa_who=usa_who,
        api_key=api_key if usa_who else None,
        testo_anamnesi=narrativa,
    )


def _popola_assessment_da_codici(soap: dict, codici: list, step1_parsed: dict, modalita: str):
    """Normalizza i codici (incl. DS->ICF) e popola A considerandoli tutti validi."""
    sportiva = (modalita or "standard").strip().lower() == "sportiva"
    try:
        from core.codici_pipeline import MODE_DISPLAY, normalizza_codici_soap_sessione

        soap, codici = normalizza_codici_soap_sessione(soap, codici, mode=MODE_DISPLAY, sportiva=sportiva)
    except Exception as e:
        print(f"[warn] normalizza codici: {e}")
    try:
        from core.assessment_da_codici import apply_assessment_da_codici

        soap = apply_assessment_da_codici(soap, codici, step1_parsed=step1_parsed, prima_visita=None)
    except Exception as e:
        print(f"[warn] apply_assessment_da_codici: {e}")
    try:
        from core.assessment_referto_compose import compose_assessment_referto

        soap = compose_assessment_referto(soap, codici, step1_parsed=step1_parsed)
    except Exception as e:
        print(f"[warn] compose_assessment_referto: {e}")
    return soap, codici


def _anonimizza(testo: str) -> str:
    """Best-effort: anonimizza PII se il modulo è disponibile; altrimenti restituisce il testo."""
    try:
        from core.privacy_anonymizer import PrivacyAnonymizer

        anon = PrivacyAnonymizer()
        out = anon.anonymize_text(testo)
        if isinstance(out, tuple):
            out = out[0]
        return str(out or testo)
    except Exception:
        return testo


def _bullets(v) -> str:
    if isinstance(v, list):
        if not v:
            return "  (vuoto)"
        return "\n".join(f"  - {x if not isinstance(x, (dict, list)) else json.dumps(x, ensure_ascii=False)}" for x in v)
    if isinstance(v, dict):
        return "\n".join(f"  {k}: {json.dumps(val, ensure_ascii=False)}" for k, val in v.items())
    s = str(v or "").strip()
    return f"  {s}" if s else "  (vuoto)"


def main() -> int:
    ap = argparse.ArgumentParser(description="Step 1 da file colloquio grezzo (senza DB).")
    ap.add_argument("--input", "-i", required=True, help="File .txt del colloquio grezzo")
    ap.add_argument("--api-key", default=None, help="Chiave Gemini (altrimenti env GEMINI_API_KEY o DB)")
    ap.add_argument("--user-id", type=int, default=None, help="ID utente da cui leggere la chiave nel DB")
    ap.add_argument("--no-anon", action="store_true", help="Disabilita l'anonimizzazione PII")
    ap.add_argument("--no-codici", action="store_true", help="Salta generazione codici + popolamento A")
    ap.add_argument("--sportiva", action="store_true", help="Modalità sportiva (OSICS) invece di standard (ICD)")
    ap.add_argument("--who", action="store_true", help="Abilita fallback API WHO quando la tabella locale non basta")
    ap.add_argument("--model", default=None, help="Override modello (default: Config.GEMINI_MODEL_DEFAULT)")
    ap.add_argument("--output", "-o", default=None, help="File di output (default: tools/_step1_da_file_<nome>.txt)")
    args = ap.parse_args()

    api_key = (args.api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if not api_key:
        api_key = _api_key_da_db(args.user_id)
        if api_key:
            print(f"Chiave Gemini recuperata dal DB (utente {args.user_id or 'auto'}).")
    if not api_key:
        print("ERRORE: nessuna chiave. Usa --api-key, env GEMINI_API_KEY o salva la chiave in DB.")
        return 2

    inp = Path(args.input)
    if not inp.is_file():
        print(f"ERRORE: file non trovato: {inp}")
        return 2
    grezzo_orig = inp.read_text(encoding="utf-8", errors="replace").strip()
    if not grezzo_orig:
        print("ERRORE: file vuoto.")
        return 2

    grezzo = grezzo_orig if args.no_anon else _anonimizza(grezzo_orig)

    from core.config import Config
    from services.gemini_service import GeminiService

    svc = GeminiService()
    if not getattr(svc, "GEMINI_AVAILABLE", False):
        print("ERRORE: SDK Gemini non disponibile nell'ambiente.")
        return 2
    modello = args.model or svc._get_compatible_model(api_key, Config.GEMINI_MODEL_DEFAULT)

    print(f"Step 1 su '{inp.name}' (grezzo {len(grezzo)} char) con {modello}...")
    # Percorso robusto dell'app: retry + cap token alti + anti-troncamento/degenerazione.
    try:
        narr_sanitized, secs, parsed, meta = svc._gemini_step1_with_guard(
            grezzo, api_key, modello, modalita_step1="primo"
        )
    except Exception as ex:
        print(f"[warn] guard Step 1 non disponibile ({ex}); uso chiamata diretta.")
        raw, secs = _run_llm_raw(svc, grezzo, api_key, modello)
        narr_sanitized, parsed = parse_step1_json_response(raw)
    data = parsed if isinstance(parsed, dict) else {}
    print(f"Risposta in {secs:.1f}s | narrativa {len(narr_sanitized or '')} char.")
    facts = data.get("facts") or []

    # Compilazione SOAP deterministica (O ripartito, DS->ICF, ecc.).
    soap = {}
    try:
        from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

        soap = compila_soap_da_narrativa_step1(narr_sanitized, step1_parsed=data) or {}
    except Exception as ex:
        print(f"[warn] compilazione SOAP non riuscita: {ex}")

    # Codici (ICD/ICF o OSICS) + A popolata, considerando validi tutti i codici rilevati.
    codici = []
    modalita = "sportiva" if args.sportiva else "standard"
    if not args.no_codici and isinstance(soap, dict):
        print(f"Seleziono codici deterministici ({modalita}, who={args.who}) e popolo A...")
        codici = _genera_codici(narr_sanitized, soap, modalita, usa_who=args.who, api_key=api_key)
        soap, codici = _popola_assessment_da_codici(soap, codici, data, modalita)
        print(f"Codici rilevati: {len(codici)}")

    subj = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    ass = soap.get("assessment") or {}
    plan = soap.get("plan") or {}

    out_path = Path(args.output) if args.output else (_ANETOMY_DIR / "tools" / f"_step1_da_file_{inp.stem}.txt")
    with out_path.open("w", encoding="utf-8") as fh:
        w = lambda s="": fh.write(str(s) + "\n")
        w("=" * 72); w(f"STEP 1 da file: {inp.name} | modello {modello} | {secs:.1f}s"); w("=" * 72)
        w(f"\nINPUT grezzo (anon={'no' if args.no_anon else 'si'}): {len(grezzo)} char")

        w("\n" + "=" * 72); w("NARRATIVA CLINICA (bonificata)"); w("=" * 72)
        w(narr_sanitized or "(vuota)")

        w("\n" + "=" * 72); w(f"FACTS: {len(facts)}"); w("=" * 72)
        for f in facts:
            if isinstance(f, dict):
                w(f"  - [{f.get('tipo','-')}/{f.get('temporalita','-')}/{f.get('sezione_soap_probabile','-')}] {str(f.get('testo','')).strip()}")
            else:
                w(f"  - {f}")

        w("\n" + "=" * 72); w("SOAP COMPILATO (deterministico)"); w("=" * 72)
        w("\n[S] SUBJECTIVE — sintomi/anamnesi")
        w(_bullets(subj.get("sintomi_attuali") or subj.get("descrizione_sintomi") or subj))
        w("\n[O] OBJECTIVE — Palpazione TART / osservazioni esame")
        w(_bullets(obj.get("osservazioni_esame")))
        w("\n[O] OBJECTIVE — Valutazione funzionale / limitazioni")
        w(_bullets(obj.get("limitazioni_funzionali")))
        w("\n[O] OBJECTIVE — Disfunzioni somatiche (DS)")
        w(_bullets(obj.get("disfunzioni_somatiche")))
        vas_medio = ass.get("vas_medio")
        w(f"\n[A] ASSESSMENT — problemi clinici (VAS medio: {vas_medio})")
        for p in (ass.get("problemi_clinici") or []):
            if isinstance(p, dict):
                w(f"  - P{p.get('problema_n')} [{p.get('priorita','—')}/{p.get('tipo','—')}] {p.get('descrizione','')}")
        if not (ass.get("problemi_clinici") or []):
            w("  (vuoto)")
        w("\n[A] ASSESSMENT — ipotesi diagnostiche")
        w(_bullets(ass.get("ipotesi_diagnostiche")))
        w("\n[P] PLAN — raccomandazioni")
        w(_bullets(plan.get("raccomandazioni_immediate") or plan.get("raccomandazioni")))

        w("\n" + "=" * 72); w(f"CODICI rilevati (considerati validi): {len(codici)}  [{modalita}]"); w("=" * 72)
        for c in codici:
            if not isinstance(c, dict):
                continue
            tipo = (c.get("tipo") or c.get("schema_codifica") or "?")
            asse = "ICF (funzionale)" if _e_icf(c) else ("OSICS (nosologico)" if modalita == "sportiva" else "ICD (nosologico)")
            code = c.get("codice") or c.get("codice_icd11") or c.get("codice_icf") or c.get("codice_osics") or "—"
            w(f"  - [{asse}] {code} | {str(c.get('condizione') or c.get('descrizione_codice') or '').strip()}")
            w(f"      tipo={tipo} · fonte={c.get('fonte_codifica','—')} · problema_n={c.get('problema_n')} · VAS={c.get('vas_condizione', c.get('vas','—'))}")
        if not codici:
            w("  (nessun codice)")

    print(f"\n--- RIEPILOGO ---")
    print(f"  narrativa: {len(narr_sanitized)} char | facts: {len(facts)}")
    print(f"  O: osservazioni={len(obj.get('osservazioni_esame') or [])} funzionali={len(obj.get('limitazioni_funzionali') or [])} DS={len(obj.get('disfunzioni_somatiche') or [])}")
    print(f"  A: problemi={len(ass.get('problemi_clinici') or [])} ipotesi={len(ass.get('ipotesi_diagnostiche') or [])} | codici={len(codici)}")
    print(f"\nOutput completo (UTF-8): {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
