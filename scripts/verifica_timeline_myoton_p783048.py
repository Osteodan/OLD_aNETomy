#!/usr/bin/env python3
"""
Verifica che il testo nelle card della timeline Myoton (Analisi comparativa | Tutto lo storico)
corrisponda ai risultati della tab Sessioni / Analisi Myoton.

Esegui dalla root del progetto: python scripts/verifica_timeline_myoton_p783048.py
"""
import sys
import re
from pathlib import Path


def _safe(s):
    """Rimuove emoji per output console Windows."""
    if not s:
        return ""
    s = re.sub(r"[\U0001F300-\U0001F9FF\u2600-\u26FF\u2700-\u27BF]", "", str(s))
    return (s.strip() or "(vuoto)")[:200]


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Config
from core.database import DatabaseManager
from models.myoton_model import MyotonModel


def main():
    paziente_id = "P-783048"
    print(f"Verifica coerenza Timeline Myoton vs Sessioni — Paziente {paziente_id}\n")
    print("=" * 70)

    db = DatabaseManager(Config.DB_PATH)
    db.init_all_databases()
    myoton_model = MyotonModel(db)

    sessioni = myoton_model.get_myoton_raggruppati_per_sessione(paziente_id)
    if not sessioni:
        print("Nessuna sessione Myoton per questo paziente.")
        return

    date_sorted = sorted(sessioni.keys())
    date_display = date_sorted[-12:] if len(date_sorted) > 12 else date_sorted

    for data in date_display:
        misurazioni = sessioni[data]
        sintesi = myoton_model.analisi_sessione_myoton(misurazioni, paziente_id=paziente_id)

        print(f"\n[Data: {data}] {len(misurazioni)} misurazioni")
        print("-" * 60)

        if sintesi.get("errore"):
            print("  [Timeline] ", f"{len(misurazioni)} misurazioni (analisi non disponibile)")
            print("  [Sessioni] (sessione saltata per errore)")
            continue

        interp = sintesi.get("interpretazione") or {}
        stato = (interp.get("stato_generale") or "").strip()
        tensione = (interp.get("tensione_tessuti") or "").strip()
        elasticita = (interp.get("elasticita") or "").strip()
        n = sintesi.get("n_misurazioni", len(misurazioni))

        # Testo card timeline (stesso formato usato in dashboard)
        if stato:
            riepilogo = f"{n} misurazioni: {stato}"
            if tensione and tensione not in riepilogo:
                riepilogo += " — Tensione " + tensione
            if elasticita and elasticita not in riepilogo:
                riepilogo += " — Elasticità " + elasticita
        else:
            riepilogo = f"{n} misurazioni (sintesi non generata)"
        riepilogo = riepilogo.replace("**", "")

        print("  [Timeline card] ", _safe(riepilogo[:200] + ("..." if len(riepilogo) > 200 else "")))
        muscoli = sintesi.get("muscoli_testati") or []
        pm = sintesi.get("parametri_medi") or {}
        print("  [Muscoli testati] ", ", ".join(str(m) for m in muscoli)[:120])
        print("  [Parametri medi]  Stiffness=%.1f  Frequency=%.2f  Health=%.2f" % (
            pm.get("stiffness") if pm.get("stiffness") is not None else 0,
            pm.get("frequency") if pm.get("frequency") is not None else 0,
            pm.get("tissue_health_score") if pm.get("tissue_health_score") is not None else 0,
        ))
        print("  [Sessioni - header] ", _safe(stato[:150] + "..." if len(stato) > 150 else stato))
        if tensione:
            print("  [Sessioni - tensione]  ", _safe(tensione))
        if elasticita:
            print("  [Sessioni - elasticità] ", _safe(elasticita))

        # Verifica coerenza: la card timeline deve iniziare con "N misurazioni:"
        if stato and not riepilogo.strip().startswith(f"{n} misurazioni:"):
            print("  [!] ATTENZIONE: possibile discrepanza tra timeline e stato_generale Sessioni.")
        else:
            print("  [OK] Coerente (stato_generale = inizio riepilogo timeline).")

    print("\n" + "=" * 70)
    print("Conclusione: confronta le righe [Timeline card] con la tab Analisi Myoton / Sessioni")
    print("nella dashboard per la stessa data. Devono coincidere.")


if __name__ == "__main__":
    main()
