"""
Raggruppamento codici SOAP per sezione clinica (S vs O) in UI e allineamento fonte ICF.

Regole P1/P2/P3: ``core.codici_distribuzione_regole`` (catalogo COD-*).

**UI (Visualizza):** solo `fonte_codifica` — niente euristica sul testo di O.
- **S:** `sintomi_anamnesi` (ICD‑11 da paziente/anamnesi), `icf_paziente`, altre fonti / vuoto.
- **O:** `icf_terapista`, `funzionamento_o_a` (ICF osservato dal terapista in seduta).

**Salvataggio analisi:** `allinea_fonti_icf_da_evidenza_objective` può promuovere a
`icf_terapista` le righe ICF già presenti quando l'objective strutturato lo supporta,
così DB e UI restano allineati dopo una nuova analisi.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple, Union

# Distretti / segmenti ricorrenti (IT) per incrociare motivazione ↔ O
_CORPI_CHIAVE_IT = (
    "prima costola",
    "costola",
    "spalla",
    "braccio",
    "gomito",
    "polso",
    "mano",
    "anca",
    "ginocchio",
    "caviglia",
    "polpaccio",
    "avambraccio",
    "collo",
    "schiena",
    "lombare",
    "torace",
)

_EN_DISTRETTI_IN_COND = (
    ("shoulder", "spalla"),
    ("elbow", "gomito"),
    ("wrist", "polso"),
    ("hand", "mano"),
    ("hip", "anca"),
    ("knee", "ginocchio"),
    ("ankle", "caviglia"),
    ("calf", "polpaccio"),
    ("arm", "braccio"),
    ("neck", "collo"),
    ("rib", "costola"),
    ("forearm", "avambraccio"),
    ("limb", "arto"),
)


def _norm(s: str) -> str:
    return (s or "").strip().lower()


# Valori persistiti in `classificazione_icd[]` / `codici_icd[]` — form Modifica in dashboard
_FONTI_FORM_BASE: Tuple[Tuple[str, str], ...] = (
    ("", "— Non impostata (in Visualizza: blocco S)"),
    ("sintomi_anamnesi", "S — sintomi_anamnesi (ICD‑11 da anamnesi)"),
    ("icf_paziente", "S — icf_paziente (ICF voce paziente)"),
    ("icf_terapista", "O — icf_terapista (ICF esame terapista)"),
    ("funzionamento_o_a", "O — funzionamento_o_a (limitazione in O/A)"),
    ("manuale", "Legacy / manuale"),
)


def fonti_codifica_per_select(codice: dict) -> Tuple[List[str], List[str]]:
    """(values, labels) per select UI; include il valore a DB se non è tra i canonici."""
    opts: List[Tuple[str, str]] = list(_FONTI_FORM_BASE)
    cur = _norm(str((codice or {}).get("fonte_codifica") or ""))
    keys = {k for k, _ in opts}
    if cur and cur not in keys:
        opts.append((codice.get("fonte_codifica") or cur, f"Valore attuale ({codice.get('fonte_codifica') or cur})"))
    vals = [x[0] for x in opts]
    labs = [x[1] for x in opts]
    return vals, labs


def problemi_problema_n_per_select(
    problemi_clinici: Any, codice: dict
) -> Tuple[List[Optional[Union[int, str]]], List[str]]:
    """
    (values, labels) per select `problema_n`: None = nessun collegamento.
    Se il codice punta a un problema_n assente dall'assessment, la riga resta selezionabile.
    """
    values: List[Optional[Union[int, str]]] = [None]
    labels: List[str] = ["(nessun collegamento)"]
    cur_pn = (codice or {}).get("problema_n")
    seen_pn: set[Any] = set()

    def _sort_key(p: dict) -> tuple:
        n = p.get("problema_n")
        try:
            return (0, int(n))
        except (TypeError, ValueError):
            return (1, str(n))

    plist = [
        x
        for x in (problemi_clinici or [])
        if isinstance(x, dict) and x.get("problema_n") is not None
    ]
    for p in sorted(plist, key=_sort_key):
        pn = p.get("problema_n")
        if pn in seen_pn:
            continue
        seen_pn.add(pn)
        tipo = str(p.get("tipo") or "").strip().lower() or "?"
        mark = "baseline (pregresso)" if tipo == "pregresso" else "attuale (tipo problema)"
        raw_d = str(p.get("descrizione") or "")
        desc = raw_d[:52] + ("…" if len(raw_d) > 52 else "")
        values.append(pn)
        labels.append(f"P {pn} — {mark} — {desc}")

    if cur_pn is not None and cur_pn not in seen_pn:
        values.append(cur_pn)
        labels.append(f"P {cur_pn} — (non in lista assessment — verificare)")
    return values, labels


def estrai_linee_objective_strutturate(soap: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Ritorna (segni_clinici come righe, osservazioni_esame come righe)."""
    if not isinstance(soap, dict):
        return [], []
    obj = soap.get("objective") or soap.get("obiettivo") or {}
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except (json.JSONDecodeError, TypeError):
            obj = {}
    if not isinstance(obj, dict):
        return [], []

    def _as_lines(v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return []
            return [s]
        if isinstance(v, list):
            out = []
            for x in v:
                t = str(x).strip()
                if t:
                    out.append(t)
            return out
        t = str(v).strip()
        return [t] if t else []

    return _as_lines(obj.get("segni_clinici")), _as_lines(obj.get("osservazioni_esame"))


def _corpi_in_testo(txt: str) -> List[str]:
    t = _norm(txt)
    return [b for b in _CORPI_CHIAVE_IT if b in t]


def _corpi_da_condizione_en(cond: str) -> List[str]:
    """Mappa termini anatomici inglesi dei titoli WHO → token usati in O (IT)."""
    t = _norm(cond)
    out: List[str] = []
    for en, it in _EN_DISTRETTI_IN_COND:
        if en in t and it not in out:
            out.append(it)
    return out


def _corpi_per_incrocio_codice(codice: Dict[str, Any]) -> List[str]:
    blob = " ".join(
        str(codice.get(k) or "")
        for k in ("motivazione", "condizione", "descrizione_codice", "note")
    )
    corpi = list(dict.fromkeys(_corpi_in_testo(blob) + _corpi_da_condizione_en(str(codice.get("condizione") or ""))))
    return corpi


def _riga_sembrano_icf_schema(c: Dict[str, Any]) -> bool:
    """True se la riga è ICF (non ICD‑11 MMS) per schema/codice/descrizione."""
    if not isinstance(c, dict):
        return False
    if str(c.get("tipo") or "").strip().upper() == "ICF":
        return True
    if str(c.get("schema_codifica") or "").strip().upper() == "ICF":
        return True
    s = str(c.get("codice_icd11") or c.get("codice_icf") or c.get("codice") or "").strip()
    if len(s) >= 2 and s[0].isalpha() and s[0].islower() and s[1].isdigit():
        return True
    d = _norm(str(c.get("descrizione_codice") or ""))
    if "(icf)" in d or d.endswith("icf)") or " icf " in f" {d} ":
        return True
    fc = _norm(str(c.get("fonte_codifica") or ""))
    if fc in ("icf_paziente", "icf_terapista", "funzionamento_o_a"):
        return True
    return False


def riga_e_icf(c: Dict[str, Any]) -> bool:
    """Pubblico: True se la riga è ICF (asse **funzionale**), non ICD/OSICS (asse **nosologico**).

    Serve al rendering per marcare l'ICF accanto all'OSICS in modalità sportiva, così le due
    classificazioni (complementari) non vengono lette come doppioni.
    """
    return _riga_sembrano_icf_schema(c)


def _linea_o_evidenza_strutturata(linea: str, corpo: str) -> bool:
    """True se la riga O cita il distretto e ha contesto esame (mobilità, palpazione, test…)."""
    ll = _norm(linea)
    if corpo not in ll:
        return False
    return any(
        k in ll
        for k in (
            "palpaz",
            "palpazione",
            "mobilità",
            "mobilita",
            "test ",
            " rigid",
            "rigida",
            "rigido",
            "dolor",
            "blocc",
            "limit",
            "dur",
        )
    )


def eco_strutturato_in_objective(
    codice: Dict[str, Any], linee_segni: List[str], linee_oss: List[str]
) -> bool:
    """
    True se motivazione/condizione si legano a una riga di **O** con contesto d'esame
    (palpazione, mobilità, test, rigidità…), usando distretti IT o mappa EN→IT da titolo WHO.
    """
    if not isinstance(codice, dict):
        return False
    corpi = _corpi_per_incrocio_codice(codice)
    if not corpi:
        return False
    linee = [x for x in (linee_segni or []) if str(x).strip()] + [
        x for x in (linee_oss or []) if str(x).strip()
    ]
    for corpo in corpi:
        for ln in linee:
            if _linea_o_evidenza_strutturata(ln, corpo):
                return True
    return False


def bucket_codice_ui_soggettivo_o_obiettivo(codice: Dict[str, Any], *_unused: Any) -> str:
    """
    'S' = ICD‑11 / ICF da **Soggettivo** (paziente): `sintomi_anamnesi`, `icf_paziente`, default.
    'O' = **ICF osservato dal terapista** in **O**: solo `icf_terapista` o `funzionamento_o_a`.

    Argomenti posizionali aggiuntivi (es. vecchie linee O) sono ignorati.
    """
    if not isinstance(codice, dict):
        return "S"
    fc = _norm(str(codice.get("fonte_codifica") or ""))
    if fc in ("icf_terapista", "funzionamento_o_a"):
        return "O"
    return "S"


def allinea_fonti_icf_da_evidenza_objective(
    codici: Any, soap: Dict[str, Any] | None
) -> Any:
    """
    Opzionale in salvataggio: promuove `fonte_codifica` a `icf_terapista` quando
    l'evidenza strutturata in O è chiara, così DB e chip «Fonte» restano coerenti.
    """
    if not isinstance(codici, list) or not soap:
        return codici
    segni, oss = estrai_linee_objective_strutturate(soap)
    for c in codici:
        if not isinstance(c, dict):
            continue
        fc = _norm(str(c.get("fonte_codifica") or ""))
        if fc == "icf_terapista":
            continue
        if not eco_strutturato_in_objective(c, segni, oss):
            continue
        if _riga_sembrano_icf_schema(c):
            c["fonte_codifica"] = "icf_terapista"
    return codici
