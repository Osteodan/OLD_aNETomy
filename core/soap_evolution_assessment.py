# -*- coding: utf-8 -*-
"""
Assessment evolutivo: `problemi_clinici` come fonte di verità;
`categorizzazione_sintomi` come sintesi di transizione (non secondo S).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from core.assessment_sezione_a_ui import dedup_voci_cliniche_testo

_STATO_RISOLTI = frozenset({"risolto"})
_STATO_NUOVI = frozenset({"iniziale", "in_valutazione_iniziale", "emerso_in_seduta"})
_STATO_PERSISTENTI = frozenset(
    {
        "stabile",
        "peggiorato",
        "in_peggioramento",
        "migliorato",
        "in_miglioramento",
        "in_risoluzione",
        "evoluto_stesso_filone",
        "non_valutabile",
    }
)


def _dedup_descrizioni(items: List[str]) -> List[str]:
    return dedup_voci_cliniche_testo(items)


def _desc_problema(p: Dict[str, Any]) -> str:
    raw = str(p.get("descrizione") or p.get("condition") or "").strip()
    try:
        from core.assessment_evoluzione_voci import pulisci_voce_evoluzione_display

        return pulisci_voce_evoluzione_display(raw)
    except Exception:
        return raw.split("| O:")[0].strip()


def derive_categorizzazione_from_problemi(
    problemi: List[Dict[str, Any]],
) -> Dict[str, List[str]]:
    """Deriva risolti/persistenti/nuovi dai filoni `attuale` e `stato_evolutivo`."""
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido
    except Exception:
        problema_e_clinicamente_valido = None

    risolti: List[str] = []
    persistenti: List[str] = []
    nuovi: List[str] = []
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        desc = _desc_problema(p)
        if not desc:
            continue
        # Scarta i frammenti non clinici (es. «bluastro»).
        if problema_e_clinicamente_valido is not None and not problema_e_clinicamente_valido(desc):
            continue
        try:
            from core.assessment_evoluzione_voci import voce_adatta_evoluzione_sintomi

            if not voce_adatta_evoluzione_sintomi(desc):
                continue
        except Exception:
            pass
        if str(p.get("tipo") or "attuale").strip().lower() == "pregresso":
            continue
        if p.get("evoluzione_sintomi") is False:
            continue
        stato = str(p.get("stato_evolutivo") or "non_valutabile").strip().lower()
        if stato in _STATO_RISOLTI:
            risolti.append(desc)
        elif stato in _STATO_NUOVI:
            nuovi.append(desc)
        elif stato in _STATO_PERSISTENTI:
            persistenti.append(desc)
    return {
        "risolti": _dedup_descrizioni(risolti),
        "persistenti": _dedup_descrizioni(persistenti),
        "nuovi": _dedup_descrizioni(nuovi),
    }


def integra_evoluzione_seduta_in_assessment(
    soap: Dict[str, Any],
    evo_block: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Persiste in ``assessment.evoluzione_seduta`` i delta di seduta (migliorati/peggiorati globali)
    per la vista Focus / Evoluzione in A.
    """
    if not isinstance(soap, dict):
        return soap
    ae = evo_block if isinstance(evo_block, dict) else soap.get("analisi_evolutiva")
    if not isinstance(ae, dict):
        return soap
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    cs = ae.get("confronto_sintomi") or {}
    mig = [
        str(x).strip()
        for x in ((cs.get("migliorati") if isinstance(cs, dict) else None) or [])
        if str(x).strip()
    ]
    peg = [
        str(x).strip()
        for x in ((cs.get("peggiorati") if isinstance(cs, dict) else None) or [])
        if str(x).strip()
    ]
    andamento = str(ae.get("andamento_globale") or "").strip()
    evo_sed: Dict[str, Any] = {}
    if mig:
        evo_sed["migliorati"] = mig[:12]
    if peg:
        evo_sed["peggiorati"] = peg[:12]
    if andamento:
        evo_sed["andamento_globale"] = andamento
    if evo_sed:
        ass["evoluzione_seduta"] = evo_sed
        soap["assessment"] = ass
    return soap


def _normalizza_cat(cat: Any) -> Dict[str, List[str]]:
    if not isinstance(cat, dict):
        return {"risolti": [], "persistenti": [], "nuovi": []}
    out: Dict[str, List[str]] = {}
    for key in ("risolti", "persistenti", "nuovi"):
        raw = cat.get(key) or []
        if isinstance(raw, list):
            out[key] = [str(x).strip() for x in raw if str(x).strip()]
        elif raw:
            out[key] = [str(raw).strip()]
        else:
            out[key] = []
    return out


def _overlap_ratio(a: List[str], b: List[str]) -> float:
    if not a or not b:
        return 0.0
    sa = {x.lower() for x in a}
    sb = {x.lower() for x in b}
    inter = len(sa & sb)
    return inter / max(len(sa), len(sb), 1)


def harmonize_assessment_evolution(
    soap: Dict[str, Any],
    *,
    overwrite_categorizzazione: bool = True,
) -> Dict[str, Any]:
    """
    Allinea `categorizzazione_sintomi` a `problemi_clinici` (evoluzione filoni).
    Aggiunge `quality_warnings` se il modello ha lasciato categorizzazione incoerente.
    """
    if not isinstance(soap, dict):
        return soap
    soap = copy.deepcopy(soap)
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap

    problemi = ass.get("problemi_clinici")
    if not isinstance(problemi, list):
        problemi = []

    derived = derive_categorizzazione_from_problemi(problemi)
    try:
        from core.assessment_evoluzione_voci import filtra_e_pulisci_voci_evoluzione

        derived = {
            k: filtra_e_pulisci_voci_evoluzione(derived.get(k) or [])
            for k in ("risolti", "persistenti", "nuovi")
        }
    except Exception:
        pass
    has_problemi = any(_desc_problema(p) for p in problemi if isinstance(p, dict))

    old_cat = _normalizza_cat(ass.get("categorizzazione_sintomi"))
    if has_problemi and overwrite_categorizzazione:
        if any(old_cat.values()):
            mismatch = False
            for key in ("risolti", "persistenti", "nuovi"):
                if old_cat[key] and _overlap_ratio(old_cat[key], derived[key]) < 0.35:
                    if len(old_cat[key]) >= 2 or len(derived[key]) >= 1:
                        mismatch = True
            if mismatch:
                from features.soap_validator import SOAPValidator

                SOAPValidator._append_quality_warning(
                    soap,
                    "La **categorizzazione sintomi** è stata riallineata ai **problemi clinici** "
                    "(evoluzione dei filoni). Verifica che risolti/persistenti/nuovi riflettano "
                    "gli `stato_evolutivo` attesi.",
                )
        ass["categorizzazione_sintomi"] = derived
    elif has_problemi and not any(old_cat.values()):
        ass["categorizzazione_sintomi"] = derived

    soap["assessment"] = ass
    return soap


PROMPT_BLOCCO_ASSESSMENT_EVOLUTIVO = """
**7) Assessment (A) — evoluzione dello stato clinico (non seconda copia di S)**

- **S (Soggettivo):** racconto del paziente, sintomi riferiti **in questa seduta**, anamnesi narrata, fattori aggravanti/allevianti. La «categorizzazione» del racconto resta in **S**.
- **A (Valutazione):** **aggiornamento evolutivo** dei **filoni clinici** (`problemi_clinici[]`), non un nuovo elenco di sintomi copiato da S.

**`problemi_clinici[]` — fonte di verità in A**
- Ogni filone: `problema_n` **univoco**, `descrizione` sintetica, `tipo` (`attuale` = focus seduta / episodio; `pregresso` = baseline cronica), **`stato_evolutivo` obbligatorio** (`iniziale`, `stabile`, `peggiorato`, `in_peggioramento`, `in_risoluzione`, `risolto`, `evoluto_stesso_filone`, `non_valutabile`).
- Confronta con la seduta precedente quando il contesto lo consente: **aggiorna** descrizione e stato sullo **stesso** `problema_n` se è lo stesso distretto/filone; **nuovo** `problema_n` solo per entità o distretto davvero nuovo (**§2f**).
- **Vietato** aprire un `problema_n` per ogni comorbidità di baseline (ipertensione, PSA, calcificazioni…) se già note: **un** filone `pregresso` o lascia al repository anamnesi; non moltiplicare problemi «attuali» per storia remota.

**`categorizzazione_sintomi` — sintesi evolutiva (derivata, non indipendente)**
- Compila **dopo** `problemi_clinici`, come **vista di transizione** allineata agli `stato_evolutivo`:
  - **`risolti`:** solo filoni `tipo: attuale` con `stato_evolutivo: risolto`
  - **`nuovi`:** filoni `tipo: attuale` con `stato_evolutivo: iniziale` (o filone davvero nuovo vs precedente)
  - **`persistenti`:** filoni `tipo: attuale` con altri stati (`stabile`, `peggiorato`, `in_peggioramento`, `in_risoluzione`, `evoluto_stesso_filone`, `non_valutabile`, …)
- **Non** inserire in queste liste le baseline `pregresso` (restano nei problemi/codici baseline).
- **Vietato** copiare in categorizzazione l’intero contenuto di `descrizione_sintomi` o ripetere l’anamnesi: sono già in **S**; in A serve solo **cosa è cambiato** rispetto al follow-up.
- **`trend_evolutivo`** e **`analisi_evolutiva`** devono essere **coerenti** con problemi + categorizzazione (non contraddire gli `stato_evolutivo`).

**Prima seduta:** `problemi_clinici` definiscono i filoni iniziali; `categorizzazione_sintomi` può avere solo **`nuovi`** (filoni `iniziale` / attuali) — `risolti` e `persistenti` di solito `[]`.
"""
