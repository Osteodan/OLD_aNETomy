# -*- coding: utf-8 -*-
"""Rigenera holdout gold da grezzo DB + extra O/A/P tipizzati.

Gli holdout numerati sono **solo validazione**: le correzioni in `_extra_*`
sono fatti clinico/esame tipizzati (ROM, treatment, ASR review), non pezze
`if colloquio_id==…` nell'extractor di produzione.

La regressione obbligatoria resta sui grezzi sintetici `testdata/soap_facts/synth_*.txt`.

Uso:
  python tools/build_soap_facts_pilot_gold.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "testdata" / "soap_facts"
DB = ROOT / "data" / "anetomy_database.db"


def _load_grezzo(cid: int) -> tuple[str, str, str]:
    conn = sqlite3.connect(str(DB))
    row = conn.execute(
        """
        SELECT id, paziente_id, data_colloquio,
               COALESCE(testo_colloquio_grezzo, testo_colloquio, '') AS g
        FROM colloqui WHERE id=?
        """,
        (cid,),
    ).fetchone()
    conn.close()
    if not row:
        raise SystemExit(f"colloquio {cid} assente")
    return str(row[3] or ""), str(row[1] or ""), str(row[2] or "")


def _extra_153() -> list[dict]:
    """Extra tipizzati holdout (esame/P/farmaco ASR) — validazione, non regola di produzione."""
    return [
        {
            "id": "gold_153_o_cerv_rom",
            "kind": "limitation",
            "source": "clinico",
            "dest": "O",
            "text_norm": "Limitazione ROM cervicale osservata in seduta",
            "text_raw": "cervicale movimento della testa molto limitato",
            "anatomy_ref": "cervicale",
            "laterality": "unspecified",
            "confidence": 0.7,
            "needs_review": False,
            "section_affinity": "O",
            "extractor": "gold",
        },
        {
            "id": "gold_153_a_trigemino",
            "kind": "interpretation",
            "source": "clinico",
            "dest": "A",
            "text_norm": "Possibile componente di irritazione trigeminale / stato di allerta",
            "anatomy_ref": "cervicale",
            "confidence": 0.45,
            "needs_review": True,
            "ambiguity_reason": "interpretation_hypothesis_only",
            "section_affinity": "A",
            "extractor": "gold",
        },
        {
            "id": "gold_153_p_done",
            "kind": "treatment_done",
            "source": "clinico",
            "dest": "P",
            "text_norm": "Mobilizzazione e lavoro su cingoli / cervicale in seduta",
            "confidence": 0.6,
            "section_affinity": "P",
            "extractor": "gold",
        },
        {
            "id": "gold_153_p_plan",
            "kind": "treatment_plan",
            "source": "clinico",
            "dest": "P",
            "text_norm": "Rivalutazione dopo Pasqua; avvio ginnastica mirata con trainer indicato",
            "confidence": 0.65,
            "section_affinity": "P",
            "extractor": "gold",
        },
        {
            "id": "gold_153_drug_asr",
            "kind": "drug",
            "source": "incerto",
            "dest": "S",
            "text_norm": "Farmaco ipoglicemizzante / metformina riferito (ASR dubbio su nome)",
            "text_raw": "prende anche a me formina e adesso sta prendendo il Bulldog",
            "confidence": 0.35,
            "needs_review": True,
            "ambiguity_reason": "drug_name_asr_unclear;drug_dosage_unclear",
            "section_affinity": "APR",
            "extractor": "gold",
        },
    ]


def _extra_212() -> list[dict]:
    """Extra tipizzati holdout (ASR anatomico / livelli) — validazione only."""
    return [
        {
            "id": "gold_212_o_spalla",
            "kind": "test",
            "source": "clinico",
            "dest": "O",
            "text_norm": "Test mobilità spalla / arto superiore in seduta",
            "anatomy_ref": "spalla",
            "laterality": "left",
            "confidence": 0.6,
            "needs_review": True,
            "ambiguity_reason": "missing_laterality;source_attribution_exam_mix",
            "attributes": {"laterality_expected": True},
            "section_affinity": "O",
            "extractor": "gold",
        },
        {
            "id": "gold_212_asr_tora",
            "kind": "palpation",
            "source": "incerto",
            "dest": "O",
            "text_norm": "Reperto fascia / regione toraco-lombare (ASR dubbio)",
            "text_raw": "Fascia Tora Colombare",
            "anatomy_ref": "lombare",
            "confidence": 0.3,
            "needs_review": True,
            "ambiguity_reason": "fascia_toraco_lombare_asr",
            "section_affinity": "O",
            "extractor": "gold",
        },
        {
            "id": "gold_212_asr_l1l32",
            "kind": "finding",
            "source": "incerto",
            "dest": "ignore",
            "text_norm": "Livello vertebrale ASR non affidabile",
            "text_raw": "L1. L32",
            "confidence": 0.2,
            "needs_review": True,
            "ambiguity_reason": "vertebral_level_asr_garbled",
            "section_affinity": "O",
            "extractor": "gold",
        },
        {
            "id": "gold_212_a_infiamm",
            "kind": "interpretation",
            "source": "clinico",
            "dest": "A",
            "text_norm": "Componente infiammatoria sospetta su vertigini (risposta a cortisone riferita)",
            "confidence": 0.5,
            "needs_review": True,
            "ambiguity_reason": "interpretation_hypothesis_only",
            "section_affinity": "A",
            "extractor": "gold",
        },
        {
            "id": "gold_212_p_plan",
            "kind": "treatment_plan",
            "source": "clinico",
            "dest": "P",
            "text_norm": "Controllo tra 3 settimane / un mese; lavoro spalla e mandibola",
            "confidence": 0.65,
            "section_affinity": "P",
            "extractor": "gold",
        },
    ]


def _verifica_expected(cid: int, verifica: list) -> dict:
    reasons = sorted({str(v.get("reason") or "") for v in verifica if v.get("reason")})
    notes = {
        153: (
            "Holdout misto anamnesi/esame: farmaci ASR, interpretazioni come ipotesi, "
            "speaker incerto in tratti di esame. Non promuovere A a certezza."
        ),
        212: (
            "Holdout ASR anatomico: fascia toraco-lombare garbled e livelli vertebrali "
            "non compilabili come score certi; laterality su test da confermare."
        ),
    }
    return {
        "colloquio_id": cid,
        "expected_reason_substrings": _expected_substrings(cid),
        "n_verifica_min": 1,
        "notes": notes.get(cid, ""),
        "observed_reasons": reasons,
    }


def _expected_substrings(cid: int) -> list[str]:
    if cid == 153:
        return ["drug_name_asr_unclear", "interpretation_hypothesis_only"]
    return ["fascia_toraco_lombare_asr", "vertebral_level_asr_garbled"]


def build_one(cid: int, extra: list[dict]) -> dict:
    from core.soap_strangler.facts_pipeline import run_facts_pipeline
    from core.soap_strangler.facts_schema import fact_to_consult_dict

    grezzo, pid, data = _load_grezzo(cid)
    # Persist raw for review
    (OUT / f"_raw_{cid}_grezzo.txt").write_text(grezzo, encoding="utf-8")
    result = run_facts_pipeline(
        grezzo,
        grezzo_ref=f"colloquio:{cid}",
        extra_facts=extra,
    )
    facts = result["facts"]
    # Prefer consult dict from factset after extras
    fs = result["factset"]
    facts = [fact_to_consult_dict(f) for f in fs.facts]

    gold = {
        "schema_version": "soap-facts.v1",
        "status": "draft_needs_clinician",
        "refs": {
            "paziente_id": pid,
            "colloquio_id": cid,
            "data_colloquio": data,
        },
        "grezzo_sha1": fs.grezzo_sha1,
        "grezzo_ref": fs.grezzo_ref,
        "metrics": result["metrics"],
        "facts": facts,
        "notes": (
            "Gold bozza: extractor shadow + correzioni manuali pilot. "
            "NON firmato clinico. Review text_norm/source/dest/needs_review."
        ),
    }
    verifica = result["verifica"]
    exp = _verifica_expected(cid, verifica)
    draft_path = OUT / f"{cid}_draft_soap.txt"
    draft_path.write_text(result["draft_text"], encoding="utf-8")
    (OUT / f"{cid}_facts_gold.json").write_text(
        json.dumps(gold, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / f"{cid}_verifica_expected.json").write_text(
        json.dumps(exp, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "cid": cid,
        "n_facts": len(facts),
        "n_needs_review": sum(1 for f in facts if f.get("needs_review")),
        "n_verifica": len(verifica),
        "draft": str(draft_path),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [
        build_one(153, _extra_153()),
        build_one(212, _extra_212()),
    ]
    summary = {
        "pilots": rows,
        "doc": "docs/SOAP_FACTS_PIPELINE.md",
    }
    (OUT / "PILOT_SUMMARY.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "README.md").write_text(
        """# SOAP Facts — testdata

| File | Ruolo |
|------|--------|
| `synth_*.txt` | Regressione obbligatoria (pattern clinici diversi) |
| `<id>_facts_gold.json` | Holdout — validazione only |
| `<id>_verifica_expected.json` | Ambiguità attese (holdout) |
| `<id>_draft_soap.txt` | Output compiler da regole generali |

Rigenera holdout: `python tools/build_soap_facts_pilot_gold.py`
""",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
