from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

# Allow running as a script from repo root (Windows-friendly).
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.privacy_anonymizer import PrivacyAnonymizer  # noqa: E402


def run_cases() -> None:
    a = PrivacyAnonymizer()
    ref = datetime(2026, 4, 24)

    cases: list[str] = [
        # Dialogo in inglese (trascrizione, minuscolo)
        "Whats, your name miryem gorgouske. how old are you? i was born in turkkey the 29 may 1996",
        # Nomi e cognomi composti + luoghi + date vari formati + documento + medico
        "Daniele Della Posta nato a Roma il 16 051965 e vive a Parigi dal 12/8/1999. "
        "La sua carta di identità è numero CD347HB. Oggi viene qui perché inviato dal dr. Giovanni Pascoli "
        "che lo segue per artrite reumatica dal 1998.",
        # Contatti
        "Contatti: mario.rossi+test@gmail.com, tel +39 333-123-4567, fisso 06 1234567.",
        # Identificativi economici
        "IBAN IT60X0542811101000000123456. Partita IVA: IT 12345678901. VAT 12345678901.",
        # URL/IP
        "Referto su https://intranet.local/pazienti/P-AB12CD?token=segreto, IP 192.168.1.10",
        # Targa
        "Incidente in auto targa AB 123 CD.",
    ]

    for i, text in enumerate(cases, start=1):
        out, subs = a.anonymize_text(text, paziente_id="P-ABC123", data_riferimento=ref)
        print("=" * 80)
        print(f"CASE {i}")
        print("IN :", text)
        print("OUT:", out)
        print("SUBS:", len(subs))


if __name__ == "__main__":
    run_cases()

