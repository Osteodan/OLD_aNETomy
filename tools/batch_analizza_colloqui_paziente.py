# -*- coding: utf-8 -*-
"""Batch analisi colloqui senza analisi per un paziente (CLI). Mock Streamlit per import DB."""
from __future__ import annotations

import os
import sys
import types
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Mock Streamlit prima di qualsiasi import che lo usa
if "streamlit" not in sys.modules:
    _st = types.ModuleType("streamlit")

    class _SessionState(dict):
        """Come SessionState: supporta sia ss['user'] sia ss.user."""

        def __getattr__(self, name):
            try:
                return self[name]
            except KeyError as e:
                raise AttributeError(name) from e

        def __setattr__(self, name, value):
            self[name] = value

    _st.session_state = _SessionState(
        user={"user_id": 1, "ruolo": "admin"},
        logged_in=True,
    )

    def _noop(*_a, **_k):
        return None

    def _code(body, *_, **__):
        if body:
            print("--- st.code ---\n", body[:8000], sep="")

    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def markdown(self, *_a, **_k):
            pass

        def write(self, *_a, **_k):
            pass

        def code(self, *_a, **_k):
            pass

    _st.success = _st.warning = _st.error = _st.info = _st.caption = _noop
    _st.metric = _noop
    _st.code = _code

    def _expander(_title, expanded=False):
        return _Ctx()

    _st.expander = _expander
    _st.button = lambda *a, **k: False
    sys.modules["streamlit"] = _st

# Se streamlit era già importato (es. PYTHONPATH / tool), completa attributi mancanti per la CLI
_st_mod = sys.modules.get("streamlit")
if _st_mod is not None:
    if not callable(getattr(_st_mod, "code", None)):

        def _code_cli(body, *_, **__):
            if body:
                print("--- st.code ---\n", str(body)[:8000], sep="")

        _st_mod.code = _code_cli


def main():
    codice = sys.argv[1] if len(sys.argv) > 1 else "P-2E7E7C"
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(_ROOT, ".env"))
    except ImportError:
        pass
    from core.config import Config
    from core.database import DatabaseManager
    from models.pazienti import PazienteModel
    from models.colloqui import ColloquioModel
    from models.analisi import AnalisiModel
    from services.gemini_service import GeminiService
    from services.who_service import WHOService
    from services.analysis_service import AnalysisService
    from core.api_key_manager import APIKeyManager

    api_key = APIKeyManager.get_gemini_api_key()
    if not api_key:
        print("ERRORE: API key Gemini non configurata (APIKeyManager / .env).")
        sys.exit(1)

    db = DatabaseManager(Config.DB_PATH)
    paz_model = PazienteModel(db)
    coll_model = ColloquioModel(db)
    analisi_model = AnalisiModel(db)

    paziente = paz_model.get_paziente_by_id(codice)
    if not paziente:
        print(f"Paziente non trovato (id): {codice}")
        sys.exit(2)

    pid = paziente["id"]
    print(f"Paziente id={pid}")

    colloqui = coll_model.get_colloqui_paziente(pid) or []

    def sort_key(x):
        return str(x.get("data_colloquio") or "")

    colloqui = sorted(colloqui, key=sort_key)

    senza_analisi = []
    for cl in colloqui:
        cid = cl.get("id")
        existing = analisi_model.get_analisi_by_colloquio_id(cid)
        if not existing:
            senza_analisi.append(cl)

    senza_analisi = sorted(senza_analisi, key=sort_key)

    print(f"Colloqui totali: {len(colloqui)}, senza analisi: {len(senza_analisi)}")
    if not senza_analisi:
        return

    gemini = GeminiService(colloquio_model=coll_model, analisi_model=analisi_model)
    who = WHOService()
    analysis = AnalysisService(gemini, who, tart_model=None)

    t0_global = time.perf_counter()
    for i, cl in enumerate(senza_analisi):
        cid = cl["id"]
        from reingegnerizzazione_v2.application.colloquio_analysis_service import (
            ColloquioAnalysisServiceV2,
        )

        testo = ColloquioAnalysisServiceV2.compose_testo_per_analisi(
            cl.get("testo_colloquio") or "",
            cl.get("note_operatore"),
        ).strip()
        modalita_class = (cl.get("modalita_classificazione") or "standard").strip().lower()
        if not testo:
            print(f"  [{i+1}] colloquio_id={cid}: SKIP testo vuoto")
            continue

        # Primo colloquio in ordine cronologico senza analisi → intelligente; poi evolutivo (storia si arricchisce dopo ogni salvataggio)
        modalita = "intelligente" if i == 0 else "evolutiva"
        print(
            f"\n--- [{i+1}/{len(senza_analisi)}] colloquio_id={cid} data={cl.get('data_colloquio')} "
            f"modalita={modalita} class={modalita_class} chars={len(testo)} ---"
        )
        t0 = time.perf_counter()
        ris = analysis.analizza_colloquio_completo(
            testo,
            pid,
            api_key,
            modalita=modalita,
            tart_model=None,
            colloquio_id=cid,
            modalita_classificazione=modalita_class if modalita_class else "standard",
            modello_gemini=os.environ.get("GEMINI_MODEL_DEFAULT"),
        )
        dt = time.perf_counter() - t0
        ok = ris.get("successo")
        print(
            f"  successo={ok} wall_time={dt:.1f}s gemini_reported_s={ris.get('tempo_impiegato')}"
        )

        if not ok:
            print("  errori:", ris.get("errori"))
            continue

        soap = ris.get("analisi_soap") or {}
        codici = ris.get("codici_icd") or []
        subj_preview = ""
        if isinstance(soap, dict):
            s = soap.get("subjective") or {}
            if isinstance(s, dict):
                subj_preview = (s.get("descrizione_sintomi") or "")[:100]
        sezioni = []
        for c in codici:
            if isinstance(c, dict):
                sezioni.append(c.get("sezione_ui") or "")
        print(f"  codici_n={len(codici)} sezioni_ui={set(sezioni)} subjective[:100]={subj_preview!r}")

        try:
            aid = analisi_model.salva_analisi(
                paziente_id=pid,
                colloquio_id=cid,
                analisi_soap=soap,
                codici_icd=codici,
                note_operatore="batch tools/batch_analizza_colloqui_paziente.py",
                modello_ai="Gemini AI",
                api_key_hash="batch_cli",
            )
            print(f"  salvata analisi_id={aid}")
        except Exception as e:
            print(f"  ERRORE salvataggio: {e}")

    print(f"\nTOTALE wall {time.perf_counter() - t0_global:.1f}s")


if __name__ == "__main__":
    main()
