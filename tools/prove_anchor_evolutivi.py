# -*- coding: utf-8 -*-
"""
Prove locali (senza DB/Gemini) per codici_anchor_evolutivi.
Esegui dalla root progetto Copia:

    python tools/prove_anchor_evolutivi.py
"""
from __future__ import annotations

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def test_partizione_s_o():
    from core.codici_anchor_evolutivi import partiziona_codici_s_o

    codici = [
        {"codice_icd11": "ME84.1", "fonte_codifica": "sintomi_anamnesi", "condizione": "x"},
        {"codice_icf": "d450", "fonte_codifica": "icf_terapista", "condizione": "y"},
        {"codice_icd11": "MG30", "fonte_codifica": "altro", "condizione": "z"},
    ]
    p = partiziona_codici_s_o(codici)
    assert len(p["S"]) == 1 and p["S"][0]["codice_icd11"] == "ME84.1"
    assert len(p["O"]) == 1 and p["O"][0]["codice_icf"] == "d450"
    assert len(p["altro"]) == 1
    print("OK test_partizione_s_o")


def test_merge_reinietta_baseline():
    from core.codici_anchor_evolutivi import merge_codici_con_anchor_precedente

    anchor_soap = {
        "assessment": {
            "problemi_clinici": [
                {"problema_n": 1, "tipo": "pregresso", "descrizione": "Rinite"},
                {"problema_n": 2, "tipo": "attuale", "descrizione": "Dolore ginocchio"},
            ]
        }
    }
    anchor = {
        "analisi_soap": anchor_soap,
        "codici_icd": [
            {
                "codice_icd11": "4A80.0",
                "condizione": "Rinite allergica stagionale",
                "fonte_codifica": "sintomi_anamnesi",
                "problema_n": 1,
                "vas_condizione": 3,
            },
            {
                "codice_icd11": "ME84.2",
                "condizione": "Dolore ginocchio",
                "fonte_codifica": "sintomi_anamnesi",
                "problema_n": 2,
                "vas_condizione": 6,
            },
        ],
    }
    # Gemini "dimentica" la baseline ma tiene il dolore
    ai = [
        {
            "codice_icd11": "ME84.2",
            "condizione": "Dolore ginocchio dx",
            "fonte_codifica": "sintomi_anamnesi",
            "problema_n": 2,
            "vas_condizione": 5,
            "sezione_ui": "codici_soap",
        }
    ]
    out = merge_codici_con_anchor_precedente(anchor, ai, {}, testo_colloquio="oggi il ginocchio migliora")
    stems = {
        (c.get("codice_icd11") or c.get("codice_icf") or "").strip().upper()
        for c in out
        if isinstance(c, dict)
    }
    assert "ME84.2" in stems and "4A80.0" in stems, stems
    # ME84.2: identità precedente + solo VAS da AI; 4A80.0: reiniettata
    knee = next(c for c in out if c.get("codice_icd11") == "ME84.2")
    assert knee.get("condizione") == "Dolore ginocchio"
    assert knee.get("vas_condizione") == 5
    assert knee.get("ripreso_da_seduta_precedente")
    ripresi_baseline = [
        c for c in out if c.get("codice_icd11") == "4A80.0" and c.get("ripreso_da_seduta_precedente")
    ]
    assert len(ripresi_baseline) == 1
    print("OK test_merge_reinietta_baseline")


def test_merge_non_reinietta_se_guarigione():
    from core.codici_anchor_evolutivi import merge_codici_con_anchor_precedente

    anchor_soap = {
        "assessment": {
            "problemi_clinici": [
                {"problema_n": 1, "tipo": "pregresso", "descrizione": "Rinite"},
            ]
        }
    }
    anchor = {
        "analisi_soap": anchor_soap,
        "codici_icd": [
            {
                "codice_icd11": "4A80.0",
                "condizione": "Rinite allergica",
                "fonte_codifica": "sintomi_anamnesi",
                "problema_n": 1,
            },
        ],
    }
    ai = []
    out = merge_codici_con_anchor_precedente(
        anchor,
        ai,
        {},
        testo_colloquio="la rinite allergica è finalmente guarita, non ho più sintomi",
    )
    assert out == [], out
    print("OK test_merge_non_reinietta_se_guarigione")


def test_prompt_non_vuoto():
    from core.codici_anchor_evolutivi import serializza_anchor_per_prompt

    analisi = {
        "analisi_soap": {
            "assessment": {
                "problemi_clinici": [
                    {"problema_n": 1, "tipo": "pregresso", "descrizione": "X"},
                    {"problema_n": 2, "tipo": "attuale", "descrizione": "Y"},
                ]
            }
        },
        "codici_icd": [
            {
                "codice_icd11": "ME93",
                "fonte_codifica": "sintomi_anamnesi",
                "problema_n": 2,
                "condizione": "cervicale",
            },
            {
                "codice_icf": "d455",
                "fonte_codifica": "icf_terapista",
                "problema_n": 2,
                "condizione": "camminare",
            },
        ],
    }
    t = serializza_anchor_per_prompt(analisi)
    assert "Sezione S" in t and "Sezione O" in t and "ME93" in t and "d455" in t
    print("OK test_prompt_non_vuoto")


if __name__ == "__main__":
    test_partizione_s_o()
    test_merge_reinietta_baseline()
    test_merge_non_reinietta_se_guarigione()
    test_prompt_non_vuoto()
    print("\nTutte le prove anchor evolutivi: OK")
