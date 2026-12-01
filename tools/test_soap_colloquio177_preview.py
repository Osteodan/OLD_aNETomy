# -*- coding: utf-8 -*-
"""
Anteprima SOAP colloquio 177 — scenari offline (no LLM) prima delle modifiche.

Confronta:
  S0 — compile solo narrativa Copia (fallback _2 attuale)
  S3 — compile da estratto bridge (01_STEP1_primo_estratto.json, policy applicata)
  O+A — pipeline completa (10_SOAP_finale_o_a.json se presente)
  DB  — analisi SOAP persistita su colloquio 177 (se esiste)

Uso:
  python tools/test_soap_colloquio177_preview.py
  python tools/test_soap_colloquio177_preview.py --pytest
"""
from __future__ import annotations

import argparse
import json
import sys
import types
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

if "streamlit" not in sys.modules:
    _st = types.ModuleType("streamlit")

    class _SessionState(dict):
        def __getattr__(self, name):
            try:
                return self[name]
            except KeyError as e:
                raise AttributeError(name) from e

        def __setattr__(self, name, value):
            self[name] = value

    _st.session_state = _SessionState(user={"user_id": 12}, logged_in=True)
    for _n in ("success", "warning", "error", "info", "caption"):
        setattr(_st, _n, lambda *a, **k: None)
    _st.cache_data = lambda *a, **k: (lambda fn: fn)
    sys.modules["streamlit"] = _st

ART = Path(__file__).resolve().parent / "benchmark_step1_results" / "SIM_ARTIFACTS"
OUT = Path(__file__).resolve().parent / "benchmark_step1_results" / "SOAP_177_PREVIEW.txt"


def _fmt_soap(soap: dict) -> str:
    from core.colloquio_trascrizione_clinica import ricostruisci_trascrizione_da_soap

    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    ass = soap.get("assessment") or {}
    plan = soap.get("plan") or {}

    lines = ["=" * 72]

    def _block(title: str, body: str) -> None:
        lines.append(f"\n--- {title} ---")
        lines.append((body or "(vuoto)").strip() or "(vuoto)")

    _block("S — STORIA CLINICA", sub.get("storia_clinica") or "")
    _block("S — DESCRIZIONE SINTOMI", sub.get("descrizione_sintomi") or "")
    _block("S — MEDICAZIONI", sub.get("medicazioni_attuali") or "")
    _block("O — SEGNI CLINICI", obj.get("segni_clinici") or "")
    _block("O — LIMITAZIONI FUNZIONALI", obj.get("limitazioni_funzionali") or "")
    obs = obj.get("osservazioni_esame")
    if isinstance(obs, list):
        _block("O — OSSERVAZIONI ESAME", "\n".join(f"  - {x}" for x in obs if x))
    else:
        _block("O — OSSERVAZIONI ESAME", str(obs or ""))
    ds = obj.get("disfunzioni_somatiche")
    if isinstance(ds, list) and ds:
        ds_lines = []
        for d in ds[:8]:
            if isinstance(d, dict):
                ds_lines.append(
                    f"  - {d.get('nodo') or d.get('distretto_osservazione')} | Tc={((d.get('tart') or {}).get('T') if isinstance(d.get('tart'), dict) else '?')}"
                )
        if len(ds) > 8:
            ds_lines.append(f"  ... +{len(ds) - 8} nodi")
        _block("O — DISFUNZIONI SOMATICHE (prime 8)", "\n".join(ds_lines))

    ass_txt = []
    for k in ("osservazioni_generiche", "ipotesi_diagnostiche", "problemi_clinici"):
        v = ass.get(k)
        if isinstance(v, list):
            ass_txt.extend(str(x) for x in v if x)
        elif isinstance(v, str) and v.strip():
            ass_txt.append(v.strip())
    _block("A — VALUTAZIONE", "\n".join(ass_txt))

    plan_lines = []
    for k in ("raccomandazioni_immediate", "esami_consigliati", "terapie_prescritte", "monitoraggio"):
        v = plan.get(k)
        if isinstance(v, list):
            plan_lines.extend(str(x) for x in v if x)
        elif isinstance(v, str) and v.strip():
            plan_lines.append(v.strip())
    _block("P — PIANO", "\n".join(plan_lines))

    tpl = ricostruisci_trascrizione_da_soap(soap)
    lines.append(f"\n--- Ricostruzione template ({len(tpl)} char) ---")
    lines.append(tpl[:2500] + ("..." if len(tpl) > 2500 else ""))
    return "\n".join(lines)


def _stats(soap: dict) -> dict:
    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    plan = soap.get("plan") or {}
    obs = obj.get("osservazioni_esame")
    obs_n = len(obs) if isinstance(obs, list) else (1 if obs else 0)
    rac = plan.get("raccomandazioni_immediate")
    rac_n = len(rac) if isinstance(rac, list) else (1 if rac else 0)
    return {
        "storia_len": len(sub.get("storia_clinica") or ""),
        "sintomi_len": len(sub.get("descrizione_sintomi") or ""),
        "medic_len": len(sub.get("medicazioni_attuali") or ""),
        "o_segni_len": len(obj.get("segni_clinici") or ""),
        "o_lim_len": len(obj.get("limitazioni_funzionali") or ""),
        "o_obs_n": obs_n,
        "ds_n": len(obj.get("disfunzioni_somatiche") or []) if isinstance(obj.get("disfunzioni_somatiche"), list) else 0,
        "plan_items": rac_n,
        "has_valgismo": "valgism" in json.dumps(soap, ensure_ascii=False).lower(),
        "has_catania": "catania" in json.dumps(soap, ensure_ascii=False).lower(),
        "has_dell_anna": "dell" in json.dumps(soap, ensure_ascii=False).lower() and "anna" in json.dumps(soap, ensure_ascii=False).lower(),
        "has_note_op": "note operatore" in json.dumps(soap, ensure_ascii=False).lower(),
    }


def _compile_s0(narr: str) -> dict:
    from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

    return compila_soap_da_narrativa_step1(narr, step1_parsed=None)


def _compile_s3(parsed: dict) -> dict:
    from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

    narr = (parsed.get("narrativa_clinica_estratta") or "").strip()
    return compila_soap_da_narrativa_step1(narr, step1_parsed=parsed)


def _load_db_soap(colloquio_id: int = 177) -> tuple[dict | None, str]:
    try:
        from core.config import Config
        from core.database import DatabaseManager

        db = DatabaseManager(Config.DB_PATH)
        with db.get_connection() as conn:
            row = conn.cursor().execute(
                """
                SELECT a.id, a.analisi_soap
                FROM analisi a
                WHERE a.colloquio_id = ?
                ORDER BY a.id DESC
                LIMIT 1
                """,
                (colloquio_id,),
            ).fetchone()
        if not row or not row[1]:
            return None, "nessuna analisi in DB"
        soap = json.loads(row[1]) if isinstance(row[1], str) else row[1]
        return soap, f"analisi_id={row[0]}"
    except Exception as e:
        return None, str(e)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pytest", action="store_true")
    args = ap.parse_args()

    if args.pytest:
        import subprocess

        tests = [
            "tests/test_soap_compila_da_step1.py",
            "tests/test_step1_finalize_f5_f6.py",
            "tests/test_gate177_fixtures.py",
        ]
        code = 0
        for t in tests:
            rc, out = 0, ""
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", t, "-q", "--tb=no"],
                cwd=str(_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            print(f"pytest {t}: exit={proc.returncode}")
            print((proc.stdout or proc.stderr or "").strip()[-500:])
            code = code or proc.returncode
        if code:
            return code

    est_path = ART / "01_STEP1_primo_estratto.json"
    full_path = ART / "10_SOAP_finale_o_a.json"
    if not est_path.is_file():
        print(f"Manca fixture: {est_path}")
        return 1

    parsed = json.loads(est_path.read_text(encoding="utf-8"))
    narr = parsed.get("narrativa_clinica_estratta") or ""

    sections: list[str] = []
    sections.append("SOAP COLLOQUIO 177 — ANTEPRIMA TEST (offline, fixture Copia + bridge simulato)")
    sections.append(f"Fixture Step1: {est_path.name}")
    sections.append("")

    scenarios: list[tuple[str, dict]] = []

    soap_s0 = _compile_s0(narr)
    scenarios.append(("S0 — compile SOLO narrativa (fallback pipeline attuale)", soap_s0))

    soap_s3 = _compile_s3(parsed)
    scenarios.append(("S3 — compile con estratto_strutturato (bridge integrato sim)", soap_s3))

    if full_path.is_file():
        soap_full = json.loads(full_path.read_text(encoding="utf-8"))
        scenarios.append(("O+A — pipeline simulata completa (10_SOAP_finale_o_a.json)", soap_full))

    db_soap, db_note = _load_db_soap(177)
    if db_soap:
        scenarios.append((f"DB — ultima analisi persistita ({db_note})", db_soap))

    for title, soap in scenarios:
        st = _stats(soap)
        sections.append("=" * 72)
        sections.append(title)
        sections.append(
            f"Stats: storia={st['storia_len']} sintomi={st['sintomi_len']} "
            f"O_obs={st['o_obs_n']} ds_n={st['ds_n']} plan={st['plan_items']} | "
            f"valgismo={st['has_valgismo']} catania={st['has_catania']} "
            f"dell_anna={st['has_dell_anna']} note_op={st['has_note_op']}"
        )
        sections.append(_fmt_soap(soap))

    text = "\n".join(sections)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")

    try:
        print(text[:12000])
        if len(text) > 12000:
            print(f"\n... [troncato stdout, file completo: {OUT}]")
    except UnicodeEncodeError:
        print(f"Report scritto in: {OUT}")
    print(f"\nReport completo: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
