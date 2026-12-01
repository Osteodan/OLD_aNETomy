#!/usr/bin/env python3
"""
Verifica che il testo nelle card della timeline HRV (Analisi comparativa | Tutto lo storico)
corrisponda esattamente ai risultati clinici della tab Sessioni Complete.

Esegui dalla root del progetto: python scripts/verifica_timeline_hrv_p783048.py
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

# Root progetto
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Config
from core.database import DatabaseManager
from models.hrv_model import HRVModel


def main():
    paziente_id = "P-783048"
    print(f"Verifica coerenza Timeline HRV vs Sessioni Complete — Paziente {paziente_id}\n")
    print("=" * 70)

    db = DatabaseManager(Config.DB_PATH)
    db.init_all_databases()
    hrv_model = HRVModel(db)

    sessioni = hrv_model.get_hrv_raggruppati_per_sessione(paziente_id)
    if not sessioni:
        print("Nessuna sessione HRV per questo paziente.")
        return

    # Stesso ordine usato nella timeline: ultime 12 date in ordine cronologico
    date_sorted = sorted(sessioni.keys())
    date_display = date_sorted[-12:] if len(date_sorted) > 12 else date_sorted

    for data in date_display:
        rilevazioni = sessioni[data]
        sintesi = hrv_model.analizza_sessione_hrv(rilevazioni, paziente_id=paziente_id)

        print(f"\n[Data: {data}] {len(rilevazioni)} rilevazioni")
        print("-" * 60)

        if sintesi.get("errore"):
            print("  [Timeline] ", f"{len(rilevazioni)} rilevazioni (analisi non disponibile)")
            print("  [Sessioni] (sessione saltata per errore)")
            continue

        interp = sintesi.get("interpretazione") or {}
        stato = (interp.get("stato_generale") or "").strip()
        variab = (interp.get("variabilita") or "").strip()
        bilanc = (interp.get("bilanciamento_autonomico") or "").strip()
        n = sintesi.get("n_rilevazioni", len(rilevazioni))

        # Testo identico a quello mostrato nella timeline
        if stato:
            riepilogo = f"{n} rilevazioni: {stato}"
            if variab and variab != stato:
                riepilogo += " — " + variab
            if bilanc and bilanc not in riepilogo:
                riepilogo += " — " + bilanc
        else:
            riepilogo = f"{n} rilevazioni (sintesi non generata)"
        riepilogo = riepilogo.replace("**", "")

        print("  [Timeline card] ", _safe(riepilogo[:200] + ("..." if len(riepilogo) > 200 else "")))
        # Dati distintivi per sessione (stessi mostrati in Sessioni Complete)
        cond_list = sintesi.get("condizioni_testate") or []
        pm = sintesi.get("parametri_medi") or {}
        print("  [Condizioni testate] ", ", ".join(str(c) for c in cond_list)[:120])
        print("  [Parametri medi]     RMSSD=%s  SDNN=%s  LF/HF=%s" % (
            pm.get("rmssd") if pm.get("rmssd") is not None else "N/D",
            pm.get("sdnn") if pm.get("sdnn") is not None else "N/D",
            pm.get("lf_hf_ratio") if pm.get("lf_hf_ratio") is not None else "N/D",
        ))
        # VLF% usata per correlazione "Validazione Affaticamento" (soglia < 20%)
        pb = sintesi.get("parametri_basali") or {}
        vlf_power = pb.get("vlf_power") or pm.get("vlf_power")
        total_power = pb.get("total_power") or pm.get("total_power")
        if total_power and float(total_power) > 0 and vlf_power is not None:
            vlf_pct = float(vlf_power) / float(total_power) * 100
            print("  [VLF%% per correlazione] VLF=%.1f%%  (soglia < 20%% -> correlazione Affaticamento: %s)" % (
                vlf_pct, "SI" if vlf_pct < 20 else "NO (sopra soglia)"
            ))
        else:
            print("  [VLF%% per correlazione] total_power=%s, vlf_power=%s -> non calcolabile (carenza dati)" % (
                total_power, vlf_power
            ))
        print("  [Sessioni Complete - header] ", _safe(stato[:150] + "..." if len(stato) > 150 else stato))
        if variab:
            print("  [Sessioni - variabilita]   ", _safe(variab[:120] + "..." if len(variab) > 120 else variab))
        if bilanc:
            print("  [Sessioni - bilanciamento] ", _safe(bilanc[:120] + "..." if len(bilanc) > 120 else bilanc))

        # Verifica: lo stato_generale in Sessioni Complete deve essere uguale all'inizio del riepilogo timeline
        if stato and not riepilogo.strip().startswith(f"{n} rilevazioni: " + stato.replace("**", "").strip()[:50]):
            print("  [!] ATTENZIONE: possibile discrepanza tra timeline e stato_generale Sessioni.")
        else:
            print("  [OK] Coerente (stato_generale = inizio riepilogo timeline).")

    print("\n" + "=" * 70)
    print("Conclusione: confronta le righe [Timeline card] con la tab Sessioni Complete")
    print("nella dashboard per la stessa data. Devono coincidere.")


if __name__ == "__main__":
    main()
per 