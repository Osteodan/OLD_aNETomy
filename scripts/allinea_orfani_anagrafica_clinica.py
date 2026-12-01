"""
Elenca codici P- presenti in App Anagrafica ma senza scheda clinica attiva in ``pazienti``,
e opzionalmente crea in clinica il record minimo (stesso comportamento del bridge).

Anteprima:
  python scripts/allinea_orfani_anagrafica_clinica.py

Applica (usa creato_da da anagrafica se l'utente esiste; altrimenti --default-user):
  python scripts/allinea_orfani_anagrafica_clinica.py --apply --default-user 12
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.config import Config  # noqa: E402
from services.anagrafica_bridge import AnagraficaBridge  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(
        description="Orfani anagrafica vs clinica: elenco e allineamento scheda minima."
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help="Esegue crea_solo_codice_in_clinica per le voci inseribili.",
    )
    p.add_argument(
        "--default-user",
        type=int,
        default=None,
        metavar="ID",
        help="ID utente se creato_da in anagrafica è nullo o non valido in utenti.",
    )
    args = p.parse_args()

    bridge = AnagraficaBridge(
        db_clinica_path=Config.DB_PATH,
        db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
    )
    bucket = bridge.elenco_orfani_anagrafica_vs_clinica()
    ins = bucket["inseribili"]
    elim = bucket["solo_eliminata_clinica"]

    print(f"DB clinica:  {Config.DB_PATH}")
    print(f"DB anagrafica: {Config.ANAGRAFICA_DB_PATH}")
    print()
    print(f"Inseribili (anagrafica attiva, nessuna riga in pazienti): {len(ins)}")
    for it in ins:
        print(f"  - {it['codice_paziente']!r}  creato_da_anagrafica={it.get('creato_da_anagrafica')!r}")
    print()
    print(f"Solo eliminata in clinica (serve ripristino manuale, non INSERT): {len(elim)}")
    for it in elim[:30]:
        print(f"  - {it['codice_paziente']!r}  creato_da_anagrafica={it.get('creato_da_anagrafica')!r}")
    if len(elim) > 30:
        print(f"  ... e altri {len(elim) - 30}")

    if not args.apply:
        print("\nAnteprima sola. Per creare le schede cliniche minime: --apply [--default-user ID]")
        return 0

    rep = bridge.allinea_orfani_con_scheda_clinica_minima(
        default_user_id=args.default_user,
        dry_run=False,
    )
    print("\n--- Risultato --apply ---")
    print(f"Creati: {len(rep['creati_o_simulati'])}")
    for c in rep["creati_o_simulati"]:
        print(f"  OK {c}")
    if rep["saltati_senza_utente_valido"]:
        print(f"Saltati (nessun utente valido): {rep['saltati_senza_utente_valido']}")
    if rep["errori"]:
        print("Errori:")
        for c, m in rep["errori"]:
            print(f"  {c}: {m}")
    return 0 if not rep["errori"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
