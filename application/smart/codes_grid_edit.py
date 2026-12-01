# -*- coding: utf-8 -*-
"""Griglia editabile Codici per Smart (logica pura, no FastAPI/Streamlit).

MVP: l'operatore corregge codice / descrizione / ambito P1-P2-P3 / tipo
attuale|pregresso / lateralità / VAS in una tabella, poi salva a batch
(fetch JSON o form). Riusa ``applica_modifiche_griglia`` di Clinica.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from core.codici_griglia_editor import (
    COL_CODICE,
    COL_CONFERMA,
    COL_DESCRIZIONE,
    COL_ELIMINA,
    COL_IDX,
    COL_MOTIVAZIONE,
    COL_TIPO,
    COL_VAS,
    STATO_AUTO,
    STATO_CONFERMATO,
    STATO_DA_VERIFICARE,
    applica_modifiche_griglia,
    codice_str,
    marca_confermato,
    stato_triage,
    strato_operatore_da_voce,
)

_CODICI_VUOTI = frozenset({"", "N/D", "ND", "—", "-", "NONE", "NAN"})

_AMBITO_TO_TIPO = {
    "p1": "attuale",
    "p1_attuali": "attuale",
    "attuale": "attuale",
    "p2": "pregresso",
    "p2_baseline": "pregresso",
    "pregresso": "pregresso",
    "p3": "valutazione_o",
    "p3_valutazione_o": "valutazione_o",
    "valutazione_o": "valutazione_o",
    "esame": "valutazione_o",
}

_TIPO_TO_AMBITO_UI = {
    "attuale": "P1",
    "pregresso": "P2",
    "valutazione_o": "P3",
}

_LATI_OK = frozenset(
    {
        "",
        "destra",
        "sinistra",
        "bilaterale",
        "non specificato",
        "dx",
        "sx",
    }
)


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def _as_codes_list(raw: Any) -> List[Dict[str, Any]]:
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []
    return [copy.deepcopy(c) for c in raw if isinstance(c, dict)]


def resolve_codes_for_smart(
    soap: Any,
    *,
    codes_fallback: Any = None,
) -> List[Dict[str, Any]]:
    """Lista codici SSOT: SOAP.classificazione_icd → assessment.codici → colonna."""
    data = soap if isinstance(soap, dict) else {}
    ass = data.get("assessment") if isinstance(data.get("assessment"), dict) else {}
    for cand in (
        data.get("classificazione_icd"),
        ass.get("codici") if isinstance(ass, dict) else None,
        data.get("codici"),
        codes_fallback,
    ):
        lst = _as_codes_list(cand)
        if lst:
            return lst
    return []


def ambito_ui_label(c: Mapping[str, Any]) -> str:
    """Etichetta corta P1|P2|P3 per la griglia Smart."""
    if not isinstance(c, dict):
        return "P1"
    amb = _s(c.get("ambito_ui")).lower()
    if amb in ("p1_attuali", "p1"):
        return "P1"
    if amb in ("p2_baseline", "p2"):
        return "P2"
    if amb in ("p3_valutazione_o", "p3", "valutazione_o"):
        return "P3"
    tipo = strato_operatore_da_voce(dict(c))
    return _TIPO_TO_AMBITO_UI.get(tipo, "P1")


def _lato_voce(c: Mapping[str, Any]) -> str:
    for k in ("lato", "lateralita", "side"):
        v = _s(c.get(k)).lower()
        if not v:
            continue
        if v in ("dx", "destro", "destra", "right"):
            return "destra"
        if v in ("sx", "sinistro", "sinistra", "left"):
            return "sinistra"
        if v.startswith("bilat"):
            return "bilaterale"
        if v in ("non specificato", "ns", "n/d", "nd"):
            return "non specificato"
        return v
    return ""


def _vas_num(c: Mapping[str, Any]) -> Optional[float]:
    v = c.get("vas_condizione", c.get("vas"))
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _descrizione_voce(c: Mapping[str, Any]) -> str:
    for k in (
        "condizione",
        "termine_who_operatore",
        "descrizione",
        "descrizione_codice",
        "label",
        "nome",
    ):
        t = _s(c.get(k))
        if t:
            return t
    return ""


def _stato_smart_label(stato: str) -> str:
    if stato == STATO_CONFERMATO:
        return "Confermato"
    if stato == STATO_DA_VERIFICARE:
        return "Da verif"
    if stato == STATO_AUTO:
        return "Automatico"
    return stato or "—"


def codici_a_righe_smart_edit(codici: Any) -> List[Dict[str, Any]]:
    """Righe per la griglia Smart (ordine = indici globali in lista)."""
    out: List[Dict[str, Any]] = []
    for i, c in enumerate(_as_codes_list(codici)):
        tipo = strato_operatore_da_voce(c)
        vas = _vas_num(c)
        stato = stato_triage(c)
        out.append(
            {
                "idx": i,
                "codice": codice_str(c) or "",
                "descrizione": _descrizione_voce(c),
                "termine_who": _s(
                    c.get("termine_who_operatore")
                    or c.get("descrizione_codice")
                    or c.get("descrizione")
                ),
                "ambito": ambito_ui_label(c),
                "tipo": tipo,
                "lato": _lato_voce(c),
                "vas": vas,
                "vas_label": f"{vas:g}" if vas is not None else "",
                "elimina": False,
                "stato": stato,
                "stato_label": _stato_smart_label(stato),
                "verificato_who": bool(c.get("verificato_who") or c.get("verificato_lookup_locale")),
                "confermato": bool(c.get("confermato_umano")),
            }
        )
    return out


def patch_riga_da_risultato_who(
    risultato: Mapping[str, Any],
    *,
    conferma: bool = True,
) -> Dict[str, Any]:
    """Campi griglia Smart da un risultato ``cerca_codici_griglia_standard``.

    Compila codice + termine WHO e marca verificato; con ``conferma`` anche
    ``confermato_umano`` (triage Da verif → Confermato) per verifica rapida in Smart.
    """
    from core.classification_card_search import (
        inferisce_asse_codice_ricerca,
        termine_who_da_applicazione_who,
    )

    code = _s(risultato.get("codice") or risultato.get("code"))
    desc = _s(risultato.get("descrizione") or risultato.get("title") or risultato.get("termine_who"))
    fonte = _s(risultato.get("fonte")).lower()
    asse = inferisce_asse_codice_ricerca(code, risultato.get("asse"))
    term = termine_who_da_applicazione_who(code, desc) or desc
    stato = STATO_CONFERMATO if (conferma and code and code.upper() not in _CODICI_VUOTI) else (
        STATO_DA_VERIFICARE if (not code or code.upper() in _CODICI_VUOTI) else STATO_AUTO
    )
    return {
        "codice": code,
        "descrizione": desc or term,
        "termine_who": term,
        "asse": asse,
        "verificato_who": bool(code),
        "verificato_lookup_locale": "locale" in fonte or "mms" in fonte,
        "confermato": bool(conferma and code and code.upper() not in _CODICI_VUOTI),
        "stato": stato,
        "stato_label": _stato_smart_label(stato),
    }


def clear_codice_nd() -> Dict[str, Any]:
    """Opzione «N/D»: codice vuoto/N/D, non verificato."""
    return {
        "codice": "N/D",
        "descrizione": "",
        "termine_who": "",
        "verificato_who": False,
        "verificato_lookup_locale": False,
        "confermato": False,
        "stato": STATO_DA_VERIFICARE,
        "stato_label": _stato_smart_label(STATO_DA_VERIFICARE),
    }


def _normalize_row_patch(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    elimina = raw.get("elimina")
    if isinstance(elimina, str):
        elimina = elimina.strip().lower() in ("1", "true", "on", "yes", "si", "sì")
    else:
        elimina = bool(elimina)

    idx = raw.get("idx", raw.get("_idx"))
    if idx is None or idx == "":
        idx_out: Any = None
    else:
        try:
            idx_out = int(idx)
        except (TypeError, ValueError):
            idx_out = None

    ambito = _s(raw.get("ambito") or raw.get("strato") or "").lower()
    tipo = _s(raw.get("tipo") or "").lower()
    if ambito:
        tipo = _AMBITO_TO_TIPO.get(ambito, tipo or "attuale")
    elif tipo in _AMBITO_TO_TIPO:
        tipo = _AMBITO_TO_TIPO[tipo]
    elif tipo not in ("attuale", "pregresso", "valutazione_o"):
        tipo = "attuale"

    vas = raw.get("vas")
    if vas is None or vas == "":
        vas_out: Any = None
    else:
        try:
            vas_out = float(vas)
        except (TypeError, ValueError):
            vas_out = None

    lato_present = "lato" in raw or "lateralita" in raw or "_lato" in raw
    lato = _s(raw.get("lato") or raw.get("lateralita") or raw.get("_lato")).lower()
    if lato in ("dx", "destro"):
        lato = "destra"
    elif lato in ("sx", "sinistro"):
        lato = "sinistra"
    elif lato.startswith("bilat"):
        lato = "bilaterale"
    elif lato and lato not in _LATI_OK and len(lato) > 40:
        lato = lato[:40]

    codice = _s(raw.get("codice") or raw.get("code"))
    desc = _s(
        raw.get("descrizione")
        or raw.get("condizione")
        or raw.get("label")
        or raw.get("motivazione")
    )
    term_who = _s(
        raw.get("termine_who")
        or raw.get("termine_who_operatore")
        or raw.get("descrizione_codice")
    )

    def _flag(key: str) -> Optional[bool]:
        if key not in raw:
            return None
        v = raw.get(key)
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "on", "yes", "si", "sì")
        if v is None:
            return None
        return bool(v)

    confermato = _flag("confermato")
    if confermato is None and COL_CONFERMA in raw:
        confermato = _flag(COL_CONFERMA)
    if confermato is None and "stato" in raw:
        confermato = _s(raw.get("stato")).lower() == STATO_CONFERMATO

    return {
        COL_IDX: idx_out,
        COL_CODICE: codice,
        COL_DESCRIZIONE: desc,
        COL_MOTIVAZIONE: desc,
        COL_TIPO: tipo,
        COL_VAS: vas_out,
        COL_ELIMINA: elimina,
        COL_CONFERMA: bool(confermato) if confermato is not None else False,
        "_conferma_present": confermato is not None,
        "_lato": lato,
        "_lato_present": lato_present,
        "_ambito_label": _TIPO_TO_AMBITO_UI.get(tipo, "P1"),
        "_termine_who": term_who,
        "_verificato_who": _flag("verificato_who"),
        "_verificato_lookup_locale": _flag("verificato_lookup_locale"),
        "_asse": _s(raw.get("asse")),
    }


def rows_from_form(form: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Parse ``cg_idx_N``, ``cg_codice_N``, … oppure ``rows`` JSON."""
    form = dict(form or {})
    raw_json = form.get("rows") or form.get("cg_rows_json")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                return [r for r in (_normalize_row_patch(x) for x in parsed) if r]
        except Exception:
            pass
    if isinstance(raw_json, list):
        return [r for r in (_normalize_row_patch(x) for x in raw_json) if r]

    indices: set[int] = set()
    for k in form.keys():
        sk = str(k)
        for prefix in (
            "cg_codice_",
            "cg_desc_",
            "cg_ambito_",
            "cg_tipo_",
            "cg_lato_",
            "cg_vas_",
            "cg_elimina_",
            "cg_idx_",
        ):
            if sk.startswith(prefix):
                try:
                    indices.add(int(sk[len(prefix) :]))
                except ValueError:
                    pass
    out: List[Dict[str, Any]] = []
    for n in sorted(indices):
        patch = {
            "idx": form.get(f"cg_idx_{n}"),
            "codice": form.get(f"cg_codice_{n}"),
            "descrizione": form.get(f"cg_desc_{n}"),
            "ambito": form.get(f"cg_ambito_{n}"),
            "tipo": form.get(f"cg_tipo_{n}"),
            "lato": form.get(f"cg_lato_{n}"),
            "vas": form.get(f"cg_vas_{n}"),
            "elimina": form.get(f"cg_elimina_{n}"),
        }
        # Riga template nuova senza idx: tratta come add
        if patch["idx"] in ("", None) and not any(
            _s(patch.get(k)) for k in ("codice", "descrizione", "vas")
        ):
            if not form.get(f"cg_elimina_{n}"):
                # slot vuoto (template nascosto) → skip
                if not _s(form.get(f"cg_new_{n}")):
                    continue
        row = _normalize_row_patch(patch)
        if row:
            out.append(row)
    return out


def applica_righe_smart_su_codici(
    codici_orig: Any,
    righe: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Applica patch griglia Smart → lista codici (Clinica-compatible)."""
    orig = _as_codes_list(codici_orig)
    normed: List[Dict[str, Any]] = []
    meta_by_kept: List[Dict[str, Any]] = []
    for raw in righe or []:
        if isinstance(raw, dict) and COL_CODICE in raw and COL_TIPO in raw:
            row = dict(raw)
            if "_lato" not in row and isinstance(raw, Mapping):
                row["_lato"] = _s(raw.get("lato") or raw.get("lateralita"))
                row["_lato_present"] = "lato" in raw or "lateralita" in raw or "_lato" in raw
            if "_termine_who" not in row and isinstance(raw, Mapping):
                # Riusa _normalize per flag WHO se la riga arriva già "normata" parziale.
                extra = _normalize_row_patch(raw)
                if extra:
                    for k in (
                        "_termine_who",
                        "_verificato_who",
                        "_verificato_lookup_locale",
                        "_asse",
                        "_conferma_present",
                        COL_CONFERMA,
                    ):
                        if k in extra and k not in row:
                            row[k] = extra[k]
        else:
            row = _normalize_row_patch(raw)
        if not row:
            continue
        meta = {
            "lato": _s(row.pop("_lato", "")),
            "lato_present": bool(row.pop("_lato_present", False)),
            "termine_who": _s(row.pop("_termine_who", "")),
            "verificato_who": row.pop("_verificato_who", None),
            "verificato_lookup_locale": row.pop("_verificato_lookup_locale", None),
            "asse": _s(row.pop("_asse", "")),
            "conferma_present": bool(row.pop("_conferma_present", False)),
        }
        row.pop("_ambito_label", None)
        if not meta["conferma_present"]:
            row.pop(COL_CONFERMA, None)
        normed.append(row)
        if not row.get(COL_ELIMINA):
            meta_by_kept.append(meta)

    merged = applica_modifiche_griglia(orig, normed, parziale=False, applica_elimina=True)

    for j, c in enumerate(merged):
        if j < len(meta_by_kept):
            meta = meta_by_kept[j]
            if meta["lato_present"]:
                lato_v = meta["lato"]
                if lato_v:
                    c["lato"] = lato_v
                    c["lateralita"] = lato_v
                    c["lato_operatore"] = True
                else:
                    c.pop("lato", None)
                    c.pop("lateralita", None)
            term = meta["termine_who"]
            if term:
                c["termine_who_operatore"] = term[:140]
                c["descrizione_codice"] = term
                if not _s(c.get("descrizione")):
                    c["descrizione"] = term
            if meta["verificato_who"] is True:
                c["verificato_who"] = True
                c.pop("salta_verifica_who", None)
                c["origine_codifica"] = c.get("origine_codifica") or "manuale_who"
            elif meta["verificato_who"] is False:
                c["verificato_who"] = False
            if meta["verificato_lookup_locale"] is True:
                c["verificato_lookup_locale"] = True
            asse = meta["asse"].upper()
            code = codice_str(c)
            if code and code.upper() not in _CODICI_VUOTI:
                if asse == "ICF" or (not asse and code[:1].lower() == "b" and code[1:2].isdigit()):
                    c["codice_icf"] = code
                elif asse == "OSICS":
                    c["codice_osics"] = code
                elif code:
                    c["codice_icd11"] = code
            if meta["conferma_present"] and c.get("confermato_umano"):
                marca_confermato(c)
        c["origine_codifica"] = c.get("origine_codifica") or "operatore_griglia"
        c["fonte_codifica"] = c.get("fonte_codifica") or "operatore"
        c["modificato_operatore"] = True
    return merged


def apply_grid_edit_to_soap(
    soap: Any,
    rows: Sequence[Mapping[str, Any]],
    *,
    codes_fallback: Any = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Patch SOAP + lista codici da righe griglia Smart."""
    if isinstance(soap, str):
        try:
            soap = json.loads(soap)
        except Exception:
            soap = {}
    data = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    ass = data.get("assessment") if isinstance(data.get("assessment"), dict) else {}
    ass = dict(ass)
    codes = resolve_codes_for_smart(data, codes_fallback=codes_fallback)
    merged = applica_righe_smart_su_codici(codes, rows)
    data["classificazione_icd"] = merged
    ass["codici"] = merged
    data["assessment"] = ass
    data["_quick_codici_icd"] = merged
    data["_smart_report_edited"] = True
    try:
        from core.metriche_vas_scc import arricchisci_assessment_metriche

        arricchisci_assessment_metriche(data, merged, ricalcola_scc=False)
    except Exception:
        pass
    return data, merged


def ensure_p1_da_subjective(
    soap: Any,
    codici: Any,
) -> Tuple[Any, List[Dict[str, Any]], bool]:
    """Se S ha domini senza P1, integra deterministico (corpus-general).

    Ritorna ``(soap, codici, changed)``. Non tocca banner seed ICF.
    """
    soap_work = copy.deepcopy(soap) if isinstance(soap, dict) else soap
    codes = _as_codes_list(codici)
    before = len(codes)
    try:
        from core.codici_coerenza_clinica import (
            gap_domini_p1_da_subjective,
            integra_motivi_p1_da_subjective,
        )
    except Exception:
        return soap_work, codes, False

    if not isinstance(soap_work, dict):
        return soap_work, codes, False

    gap = gap_domini_p1_da_subjective(soap_work, codes)
    if not gap and codes:
        return soap_work, codes, False

    try:
        filled = integra_motivi_p1_da_subjective(soap_work, codes)
    except Exception:
        return soap_work, codes, False
    filled = _as_codes_list(filled)
    changed = len(filled) != before or bool(gap)
    if not changed and not gap:
        return soap_work, codes, False
    soap_work["classificazione_icd"] = filled
    ass = soap_work.get("assessment")
    if isinstance(ass, dict):
        ass = dict(ass)
        ass["codici"] = filled
        soap_work["assessment"] = ass
    return soap_work, filled, True
