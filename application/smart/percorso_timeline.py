# -*- coding: utf-8 -*-
"""Timeline percorso clinico paziente per Smart (senza LLM)."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional

from application.smart.andamento_stato import build_andamento_chart, metrics_from_analisi, tono_carico
from application.smart.quadro_operativo import _as_dict, _first_text, _items, _norm_soap

_KIND_BY_TIPO = {
    "inquadramento": "start",
    "follow_up_stesso_motivo": "follow",
    "manutenzione_preventiva": "maint",
    "riattivazione_da_manutenzione": "reactivate",
    "nuova_valutazione": "reassess",
}
_KIND_LABEL = {
    "start": "Inquadramento",
    "follow": "In trattamento",
    "maint": "Manutenzione",
    "reactivate": "Riattivazione",
    "reassess": "Nuovo motivo",
    "draft": "Da confermare",
    "session": "Seduta",
}


def _profilo_meta(raw_json: Any) -> Dict[str, Optional[str]]:
    """tipo profilo, kind icona, etichetta completa."""
    out: Dict[str, Optional[str]] = {"tipo": None, "kind": "session", "label": None}
    if not raw_json:
        return out
    try:
        from core.percorso_clinico_profilo import (
            deserializza_profilo_colloquio,
            etichetta_natura,
            etichetta_profilo,
        )
        from core.seduta_percorso_clinico import TipoSedutaPercorso

        payload = deserializza_profilo_colloquio(raw_json)
        if not payload or not payload.get("tipo"):
            return out
        tipo = TipoSedutaPercorso(str(payload["tipo"]))
        tipo_key = tipo.value
        lab = etichetta_profilo(tipo)
        nat = payload.get("natura_ui") or payload.get("natura")
        if nat:
            en = etichetta_natura(nat)
            if en:
                lab = f"{lab} · {en}"
        out["tipo"] = tipo_key
        out["kind"] = _KIND_BY_TIPO.get(tipo_key, "session")
        out["label"] = lab
        return out
    except Exception:
        return out


def _profilo_label(raw_json: Any) -> Optional[str]:
    return _profilo_meta(raw_json).get("label")


def _snippet_from_soap(soap: Any) -> str:
    data = _norm_soap(soap)
    ass = _as_dict(data.get("assessment"))
    try:
        from application.smart.smart_report_fields import extract_sintesi_from_assessment

        text = extract_sintesi_from_assessment(ass, max_len=140)
    except Exception:
        text = _first_text(
            ass.get("sintesi_clinica"),
            ass.get("lettura_clinica"),
            ass.get("ragionamento_clinico"),
            max_len=140,
        )
    if text:
        return text
    ip = _items(ass.get("ipotesi_diagnostiche") or ass.get("problemi"), limit=1)
    return ip[0][:140] if ip else ""


def _fmt_data(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return "—"
    # YYYY-MM-DD or datetime → short
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return s[:16]


def _data_short(data: Any) -> str:
    d = str(data or "")
    if len(d) >= 10 and d[4] == "-" and d[7] == "-":
        return f"{d[8:10]}.{d[5:7]}"
    return d or "—"


def build_seduta_neighbors(
    events: List[Mapping[str, Any]],
    *,
    current_colloquio_id: Optional[int] = None,
    edit_mode: bool = False,
    inpage: bool = False,
) -> Dict[str, Any]:
    """
    Prev/next seduta in ordine cronologico (stesso paziente / timeline).

    · Dettaglio ``/sedute/{id}``: href alle pagine seduta (sticky nav).
    · Elenco andamento (``inpage=True``): href ``#seduta-{id}`` per salto
      in-page tra card senza risalire ai chip data in cima.
    """
    empty: Dict[str, Any] = {
        "has_nav": False,
        "prev": None,
        "next": None,
        "current": None,
        "n_total": 0,
        "inpage": bool(inpage),
    }
    if current_colloquio_id is None:
        return empty
    try:
        cur = int(current_colloquio_id)
    except (TypeError, ValueError):
        return empty

    chrono = sorted(
        [
            e
            for e in (events or [])
            if isinstance(e, dict) and e.get("colloquio_id") is not None
        ],
        key=lambda e: (str(e.get("data") or ""), int(e.get("colloquio_id") or 0)),
    )
    if not chrono:
        return empty

    idx = None
    for i, e in enumerate(chrono):
        try:
            if int(e.get("colloquio_id")) == cur:
                idx = i
                break
        except (TypeError, ValueError):
            continue
    if idx is None:
        return empty

    q = "?edit=1" if edit_mode else ""

    def _node(e: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            cid = int(e.get("colloquio_id"))
        except (TypeError, ValueError):
            cid = 0
        n = e.get("n")
        label_n = f"n. {n}" if n else f"#{cid}"
        dshort = _data_short(e.get("data"))
        if inpage:
            href = f"#seduta-{cid}"
        else:
            href = f"/smart/sedute/{cid}{q}"
        return {
            "colloquio_id": cid,
            "data": e.get("data"),
            "data_short": dshort,
            "n": n,
            "label": f"{label_n} · {dshort}",
            "href": href,
            "stato": e.get("stato"),
            "inpage": bool(inpage),
        }

    prev_e = chrono[idx - 1] if idx > 0 else None
    next_e = chrono[idx + 1] if idx + 1 < len(chrono) else None
    return {
        "has_nav": bool(prev_e or next_e) or len(chrono) >= 1,
        "prev": _node(prev_e) if prev_e else None,
        "next": _node(next_e) if next_e else None,
        "current": _node(chrono[idx]),
        "n_total": len(chrono),
        "index": idx + 1,
        "inpage": bool(inpage),
    }


def build_percorso_timeline(
    *,
    colloqui: List[Mapping[str, Any]],
    analisi_by_colloquio: Mapping[int, Mapping[str, Any]],
    current_colloquio_id: Optional[int] = None,
    paziente_id: Optional[str] = None,
    limit: int = 12,
) -> Dict[str, Any]:
    """
    events: lista cronologica (più recente prima)
    next_step: CTA per evolvere il percorso
    """
    events: List[Dict[str, Any]] = []
    for c in colloqui or []:
        cid = c.get("id")
        try:
            cid_i = int(cid)
        except (TypeError, ValueError):
            continue
        an = analisi_by_colloquio.get(cid_i)
        soap = (an or {}).get("analisi_soap") if an else None
        has_soap = bool(soap)
        meta = _profilo_meta(c.get("profilo_percorso_json"))
        profilo = meta.get("label")
        if has_soap:
            stato = "analizzata"
            stato_label = "Analizzata"
            href = f"/smart/sedute/{cid_i}"
        elif c.get("profilo_percorso_json"):
            stato = "in_attesa"
            stato_label = "Profilo ok · da analizzare"
            href = f"/smart/sedute/{cid_i}/profilo"
        else:
            stato = "bozza"
            stato_label = "Da confermare / analizzare"
            href = f"/smart/sedute/{cid_i}"
        kind = meta.get("kind") or "session"
        if kind == "session" and stato != "analizzata":
            kind = "draft"

        m = metrics_from_analisi(an or {})
        events.append(
            {
                "colloquio_id": cid_i,
                "data": _fmt_data(c.get("data_colloquio") or (an or {}).get("data_analisi")),
                "profilo": profilo or (c.get("tipo_colloquio") or "Seduta"),
                "tipo": meta.get("tipo"),
                "kind": kind,
                "kind_label": _KIND_LABEL.get(kind, "Seduta"),
                "stato": stato,
                "stato_label": stato_label,
                "snippet": _snippet_from_soap(soap) if has_soap else "",
                "href": href,
                "current": current_colloquio_id is not None and int(current_colloquio_id) == cid_i,
                "analisi_id": (an or {}).get("id"),
                "vas": m.get("vas"),
                "scc": m.get("scc"),
                "phs": m.get("phs"),
                "carico": m.get("carico"),
                "carico_tono": tono_carico(m.get("carico")),
            }
        )

    events = events[: max(1, int(limit))]
    chrono = sorted(
        events,
        key=lambda e: (str(e.get("data") or ""), int(e.get("colloquio_id") or 0)),
    )
    for i, e in enumerate(chrono, start=1):
        e["n"] = i
    n_analizzate = sum(1 for e in events if e["stato"] == "analizzata")
    n_aperte = sum(1 for e in events if e["stato"] != "analizzata")

    last = events[0] if events else None
    pid = str(paziente_id or "").strip() or None
    if not pid and colloqui:
        pid = str(colloqui[0].get("paziente_id") or "").strip() or None

    def _nuovo_colloquio_href() -> str:
        if pid:
            return f"/smart/pazienti/{pid}/colloquio"
        return "/smart/pazienti"

    # Sempre disponibile: nuova seduta anche se esistono già colloqui
    # (aperti/non analizzati). Nessun obbligo di chiudere/analizzare prima.
    nuovo_href = _nuovo_colloquio_href()
    nuovo_label = "Nuovo colloquio"

    if not events:
        next_step = {
            "title": "Avvia il percorso",
            "text": "Nessuna seduta ancora. Registra il primo colloquio per costruire la timeline.",
            "cta_label": nuovo_label,
            "cta_href": nuovo_href,
            "kind": "start",
            "nuovo_cta_label": nuovo_label,
            "nuovo_cta_href": nuovo_href,
            "riprendi_cta_label": None,
            "riprendi_cta_href": None,
        }
    elif n_aperte:
        open_ev = next(e for e in events if e["stato"] != "analizzata")
        # Neutral «evolve» panel (no gold force-close / «Chiudi la seduta»).
        # Open sedute stay on path icons; Riprendi is optional secondary only.
        next_step = {
            "title": "Nuovo colloquio",
            "text": "Aggiungi una nuova seduta. Le sedute in attesa restano sulle icone.",
            "cta_label": nuovo_label,
            "cta_href": nuovo_href,
            "kind": "evolve",
            "nuovo_cta_label": nuovo_label,
            "nuovo_cta_href": nuovo_href,
            "riprendi_cta_label": "Riprendi",
            "riprendi_cta_href": open_ev["href"],
        }
    else:
        next_step = {
            "title": "Fai evolvere il percorso",
            "text": (
                "Ultima seduta analizzata"
                + (f" ({last['data']})" if last else "")
                + ". Aggiungi un nuovo colloquio per aggiornare quadro e piano."
            ),
            "cta_label": "Nuovo colloquio (follow-up)",
            "cta_href": nuovo_href,
            "kind": "evolve",
            "nuovo_cta_label": nuovo_label,
            "nuovo_cta_href": nuovo_href,
            "riprendi_cta_label": None,
            "riprendi_cta_href": None,
        }

    try:
        from application.smart.codes_trajectory import build_codes_trajectory

        codes_trajectory = build_codes_trajectory(
            events,
            analisi_by_colloquio,
            current_colloquio_id=current_colloquio_id,
        )
    except Exception:
        codes_trajectory = {
            "has_data": False,
            "items": [],
            "n_p1": 0,
            "n_p2": 0,
            "n_ricorrenti": 0,
            "prior_vas_by_stem": {},
        }

    # Prev/next seduta in ordine cronologico (per nav sticky su dettaglio)
    seduta_nav = build_seduta_neighbors(
        events, current_colloquio_id=current_colloquio_id
    )

    return {
        "events": events,
        "n_total": len(events),
        "n_analizzate": n_analizzate,
        "n_aperte": n_aperte,
        "next_step": next_step,
        "nuovo_colloquio_href": nuovo_href,
        "nuovo_colloquio_label": nuovo_label,
        "has_content": bool(events),
        "paziente_id": pid,
        "andamento": build_andamento_chart(events, analisi_by_colloquio),
        "codes_trajectory": codes_trajectory,
        "seduta_nav": seduta_nav,
    }


def load_percorso_timeline_from_db(
    db: Any,
    paziente_id: str,
    *,
    current_colloquio_id: Optional[int] = None,
    limit: int = 12,
) -> Dict[str, Any]:
    """Carica colloqui + ultima analisi per colloquio (query leggere, no cache Streamlit)."""
    pid = str(paziente_id or "").strip()
    if not pid:
        return build_percorso_timeline(
            colloqui=[],
            analisi_by_colloquio={},
            current_colloquio_id=current_colloquio_id,
            paziente_id=None,
        )

    colloqui: List[Dict[str, Any]] = []
    analisi_by: Dict[int, Dict[str, Any]] = {}
    with db.get_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                SELECT id, paziente_id, data_colloquio, tipo_colloquio,
                       profilo_percorso_json, data_analisi
                FROM colloqui
                WHERE paziente_id = ?
                ORDER BY
                    CASE WHEN data_colloquio IS NULL THEN 0 ELSE 1 END DESC,
                    data_colloquio DESC,
                    id DESC
                LIMIT ?
                """,
                (pid, max(limit * 2, 20)),
            )
        except Exception:
            cur.execute(
                """
                SELECT id, paziente_id, data_colloquio, tipo_colloquio
                FROM colloqui
                WHERE paziente_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (pid, max(limit * 2, 20)),
            )
        cols = [d[0] for d in (cur.description or [])]
        for row in cur.fetchall():
            colloqui.append(dict(zip(cols, row)) if cols else {})

        try:
            cur.execute(
                """
                SELECT a.id, a.colloquio_id, a.data_analisi, a.analisi_soap, a.codici_icd
                FROM analisi a
                WHERE a.paziente_id = ?
                ORDER BY a.data_analisi DESC, a.id DESC
                """,
                (pid,),
            )
            acols = [d[0] for d in (cur.description or [])]
            for row in cur.fetchall():
                d = dict(zip(acols, row)) if acols else {}
                try:
                    cid = int(d.get("colloquio_id"))
                except (TypeError, ValueError):
                    continue
                if cid in analisi_by:
                    continue
                soap = d.get("analisi_soap")
                if isinstance(soap, str) and soap.strip():
                    try:
                        d["analisi_soap"] = json.loads(soap)
                    except Exception:
                        d["analisi_soap"] = {}
                elif not isinstance(soap, dict):
                    d["analisi_soap"] = {}
                cod = d.get("codici_icd")
                if isinstance(cod, str) and cod.strip():
                    try:
                        d["codici_icd"] = json.loads(cod)
                    except Exception:
                        d["codici_icd"] = []
                elif not isinstance(cod, list):
                    d["codici_icd"] = []
                analisi_by[cid] = d
        except Exception:
            pass

    tl = build_percorso_timeline(
        colloqui=colloqui,
        analisi_by_colloquio=analisi_by,
        current_colloquio_id=current_colloquio_id,
        paziente_id=pid,
        limit=limit,
    )
    # Internal: reuse parsed SOAP for O(1) selected-panel hydrate (not for UI).
    if isinstance(tl, dict):
        tl['_analisi_by'] = analisi_by
    return tl
