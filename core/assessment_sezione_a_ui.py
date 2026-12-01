# -*- coding: utf-8 -*-
"""Helper UI (puramente dati/HTML) per la sezione A — Valutazione SOAP."""

from __future__ import annotations

import html
import hashlib
import re
from typing import Any, Callable, Dict, List, Optional, Tuple


def _s(v: Any) -> str:
    return str(v or "").strip()


def estrai_trend_evolutivo(assessment: Dict[str, Any], soap_data_dict: Optional[Dict[str, Any]] = None) -> str:
    """Trend evolutivo da assessment o analisi_evolutiva."""
    ae = (soap_data_dict or {}).get("analisi_evolutiva")
    if not isinstance(ae, dict):
        ae = {}
    trend = assessment.get("trend_evolutivo") or ae.get("trend_evolutivo") or ""
    if isinstance(trend, list):
        trend = " ".join(_s(x) for x in trend if _s(x))
    try:
        from core.assessment_evoluzione_voci import trend_evoluzione_informativo

        return trend_evoluzione_informativo(_s(trend))
    except Exception:
        return _s(trend)


def estrai_delta_evolutivo_seduta(
    assessment: Dict[str, Any],
    soap_data_dict: Optional[Dict[str, Any]] = None,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Delta seduta (miglioramenti/peggioramenti globali) per Focus ed Evoluzione in A.
    """
    evo_sed = assessment.get("evoluzione_seduta")
    mig: List[str] = []
    peg: List[str] = []
    andamento = ""

    if isinstance(evo_sed, dict):
        mig = _filtra_voci_cliniche(evo_sed.get("migliorati"))
        peg = _filtra_voci_cliniche(evo_sed.get("peggiorati"))
        andamento = _s(evo_sed.get("andamento_globale"))

    ae = (soap_data_dict or {}).get("analisi_evolutiva")
    if not isinstance(ae, dict) and isinstance(step1_parsed, dict):
        try:
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            ae = build_analisi_evolutiva_from_step1(step1_parsed)
        except Exception:
            ae = {}
    if isinstance(ae, dict):
        cs = ae.get("confronto_sintomi") or {}
        if isinstance(cs, dict):
            for x in _filtra_voci_cliniche(cs.get("migliorati")):
                if x not in mig:
                    mig.append(x)
            for x in _filtra_voci_cliniche(cs.get("peggiorati")):
                if x not in peg:
                    peg.append(x)
        if not andamento:
            andamento = _s(ae.get("andamento_globale"))

    trend = estrai_trend_evolutivo(assessment, soap_data_dict)
    if not mig and andamento and re.search(r"(?i)\bmiglior", andamento):
        mig = [andamento]
    return {
        "migliorati": mig,
        "peggiorati": peg,
        "andamento_globale": andamento,
        "trend": trend,
        "ha_delta": bool(mig or peg or andamento),
    }


def formatta_delta_evolutivo_focus(delta: Dict[str, Any]) -> str:
    """Righe da anteporre al box Focus (↗ miglioramento, ↘ peggioramento — non filoni 🆕)."""
    lines: List[str] = []
    for m in delta.get("migliorati") or []:
        s = _s(m)
        if s:
            lines.append(f"• ↗ {s}")
    for p in delta.get("peggiorati") or []:
        s = _s(p)
        if s:
            lines.append(f"• ↘ {s}")
    return "\n\n".join(lines)


def _filtra_voci_cliniche(
    items: Any,
    valido: Optional[Callable[[str], bool]] = None,
) -> List[str]:
    try:
        from core.assessment_evoluzione_voci import filtra_e_pulisci_voci_evoluzione

        return filtra_e_pulisci_voci_evoluzione(
            items,
            valido=valido,
            dedup=dedup_voci_cliniche_testo,
        )
    except Exception:
        out: List[str] = []
        for x in items or []:
            s = _s(x)
            if not s:
                continue
            if valido is not None and not valido(s):
                continue
            out.append(s)
        return dedup_voci_cliniche_testo(out)


def _norm_voce_clinica(s: str) -> str:
    return re.sub(r"[^\w]+", "", _s(s).lower())


def dedup_voci_cliniche_testo(items: List[str]) -> List[str]:
    """Rimuove duplicati esatti e voci contenute in descrizioni più complete."""
    out: List[str] = []
    seen: set[str] = set()
    for x in items or []:
        s = _s(x)
        if not s:
            continue
        k = _norm_voce_clinica(s)[:160]
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(s)
    if len(out) < 2:
        return out
    norms = [_norm_voce_clinica(x) for x in out]
    final: List[str] = []
    for i, s in enumerate(out):
        ni = norms[i]
        if not ni:
            continue
        if any(
            i != j and nj and len(ni) < len(nj) and ni in nj
            for j, nj in enumerate(norms)
        ):
            continue
        final.append(s)
    return final


def estrai_blocchi_evoluzione(
    assessment: Dict[str, Any],
    *,
    valido: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """
    Categorizzazione sintomi per la vista A (risolti / persistenti / nuovi + flag presenza).
    """
    cat = assessment.get("categorizzazione_sintomi")
    if not isinstance(cat, dict):
        cat = {}
    risolti = _filtra_voci_cliniche(cat.get("risolti"), valido)
    persistenti = _filtra_voci_cliniche(cat.get("persistenti"), valido)
    nuovi = _filtra_voci_cliniche(cat.get("nuovi"), valido)
    return {
        "risolti": risolti,
        "persistenti": persistenti,
        "nuovi": nuovi,
        "ha_dati": bool(risolti or persistenti or nuovi),
    }


def ha_sezione_evoluzione_visibile(
    assessment: Dict[str, Any],
    soap_data_dict: Optional[Dict[str, Any]] = None,
    *,
    valido: Optional[Callable[[str], bool]] = None,
) -> bool:
    blocchi = estrai_blocchi_evoluzione(assessment, valido=valido)
    trend = estrai_trend_evolutivo(assessment, soap_data_dict)
    delta_evo = estrai_delta_evolutivo_seduta(assessment, soap_data_dict)
    delta = assessment.get("vah_percentuale_miglioramento")
    ha_delta = delta is not None and _s(delta) != ""
    return bool(blocchi["ha_dati"] or trend or ha_delta or delta_evo.get("ha_delta"))


def formatta_lista_bullet(items: List[str]) -> str:
    if not items:
        return ""
    return "\n".join(f"• {_s(x)}" for x in items if _s(x))


def corpo_evoluzione_essenziale(
    delta_evo: Dict[str, Any],
    evo: Dict[str, Any],
    trend: str,
) -> str:
    """Andamento follow-up senza ripetere Δ PHS (già nelle metriche)."""
    parti: List[str] = []
    if delta_evo.get("migliorati"):
        parti.append("In miglioramento\n" + formatta_lista_bullet(delta_evo["migliorati"]))
    if delta_evo.get("peggiorati"):
        parti.append("In peggioramento\n" + formatta_lista_bullet(delta_evo["peggiorati"]))
    if evo.get("risolti"):
        parti.append("Risolti\n" + formatta_lista_bullet(evo["risolti"]))
    if evo.get("persistenti"):
        parti.append("Persistenti\n" + formatta_lista_bullet(evo["persistenti"]))
    if evo.get("nuovi"):
        parti.append("Emerse in questa seduta\n" + formatta_lista_bullet(evo["nuovi"]))
    if _s(trend):
        parti.append(f"Trend: {_s(trend)}")
    return "\n\n".join(parti)


def corpo_cmr_readonly(cmr: Any) -> str:
    """Testo multisezione per card CMR (vista sola lettura), senza voci duplicate."""
    try:
        from core.cmr_supervisione import CMR_ETICHETTE, _norm_key, normalizza_cmr

        n = normalizza_cmr(cmr)
    except Exception:
        n = cmr if isinstance(cmr, dict) else {}
    if not n:
        return ""
    visto: set[str] = set()
    parti: List[str] = []
    for key, label in CMR_ETICHETTE:
        val = n.get(key)
        if key == "rappresentazione_del_problema":
            txt = _s(val)
            if txt:
                k = _norm_key(txt)
                if k not in visto:
                    visto.add(k)
                    parti.append(f"{label}\n{txt}")
            continue
        items = val if isinstance(val, list) else ([_s(val)] if _s(val) else [])
        dedup: List[str] = []
        for x in items:
            s = _s(x)
            if not s:
                continue
            k = _norm_key(s)
            if k in visto:
                continue
            visto.add(k)
            if key == "ipotesi_o_filoni_da_verificare" and not re.match(
                r"(?i)^\s*filone\b", s
            ):
                s = f"Filone da verificare: {s}"
            dedup.append(s)
        if dedup:
            parti.append(f"{label}\n" + formatta_lista_bullet(dedup))
    return "\n\n".join(parti)


def card_html_sezione_a(titolo: str, corpo: str, *, bordo: str = "#9b59b6") -> str:
    """Card in stile S/O per la sezione A."""
    titolo_e = html.escape(titolo)
    if corpo.strip().startswith("<"):
        corpo_html = corpo
    else:
        corpo_html = html.escape(corpo).replace("\n", "<br>")
    return f"""
<div style="background: rgba(248,249,250,0.95); border-left: 4px solid {bordo}; padding: 12px 16px; margin-bottom: 14px; border-radius: 0 8px 8px 0; box-shadow: 0 1px 3px rgba(0,0,0,0.06);">
    <div style="font-weight: 600; color: #2c3e50; font-size: 0.9rem; margin-bottom: 6px;">{titolo_e}</div>
    <div style="color: #34495e; font-size: 0.95rem; line-height: 1.55; white-space: pre-wrap;">{corpo_html}</div>
</div>
"""


def html_corpo_discorso_clinico(blocchi: List[Dict[str, Any]]) -> str:
    """
    Corpo HTML per A: se i blocchi sono Contesto/Lettura, prosa continua per sezione;
    altrimenti fallback a sotto-titoli (legacy).
    """
    if not blocchi:
        return ""
    titoli = [str(b.get("titolo") or "").strip().lower() for b in blocchi if isinstance(b, dict)]
    due_sezioni = all(
        t in ("contesto clinico", "lettura clinica") for t in titoli if t
    ) and len([t for t in titoli if t]) <= 2
    if due_sezioni or (len(blocchi) == 1 and titoli and titoli[0] in ("contesto clinico", "lettura clinica", "inquadramento clinico")):
        # Una sola prosa continua (il titolo della card è già Contesto/Lettura).
        parti = [
            str(b.get("testo") or "").strip()
            for b in blocchi
            if isinstance(b, dict) and str(b.get("testo") or "").strip()
        ]
        if not parti:
            return ""
        return html.escape("\n\n".join(parti)).replace("\n", "<br>")

    parti_html: List[str] = []
    for i, blocco in enumerate(blocchi):
        if not isinstance(blocco, dict):
            continue
        titolo = str(blocco.get("titolo") or "").strip()
        testo = str(blocco.get("testo") or "").strip()
        if not titolo or not testo:
            continue
        margin_top = "0" if i == 0 else "14px"
        titolo_e = html.escape(titolo)
        testo_e = html.escape(testo).replace("\n", "<br>")
        parti_html.append(
            f'<div style="margin-top:{margin_top};">'
            f'<div style="font-weight:600;color:#5b2c6f;font-size:0.82rem;margin-bottom:5px;'
            f'letter-spacing:0.02em;text-transform:uppercase;">{titolo_e}</div>'
            f'<div style="color:#34495e;font-size:0.93rem;line-height:1.58;">{testo_e}</div>'
            f"</div>"
        )
    return "\n".join(parti_html)


def corpo_cmr_prosa_continua(cmr: Any) -> str:
    """CMR in prosa continua (senza etichette di sezione), per Lettura clinica."""
    try:
        from core.cmr_supervisione import CMR_ETICHETTE, _norm_key, normalizza_cmr

        n = normalizza_cmr(cmr)
    except Exception:
        n = cmr if isinstance(cmr, dict) else {}
    if not n:
        return ""
    visto: set[str] = set()
    frasi: List[str] = []
    for key, _label in CMR_ETICHETTE:
        val = n.get(key)
        if key == "rappresentazione_del_problema":
            txt = _s(val)
            if txt:
                k = _norm_key(txt)
                if k not in visto:
                    visto.add(k)
                    frasi.append(txt if txt.endswith((".", "!", "?", "…")) else txt + ".")
            continue
        items = val if isinstance(val, list) else ([_s(val)] if _s(val) else [])
        for x in items:
            s = _s(x)
            if not s:
                continue
            k = _norm_key(s)
            if k in visto:
                continue
            visto.add(k)
            if key == "ipotesi_o_filoni_da_verificare" and not re.match(r"(?i)^\s*filone\b", s):
                s = f"Filone da verificare: {s}"
            frasi.append(s if s.endswith((".", "!", "?", "…")) else s + ".")
    return " ".join(frasi)


def etichetta_ruolo_filone(ruolo: str) -> str:
    return {
        "focus": "Focus della seduta",
        "secondario": "Problemi associati",
        "modulatore_contesto": "Comorbidità di contesto (attive)",
        "baseline_pregressa": "Baseline e pregressi (P2)",
    }.get(str(ruolo or "").strip(), str(ruolo or "").replace("_", " ").title())


def etichetta_ruolo_filone_breve(ruolo: str) -> str:
    """Ruolo in una riga di dichiarazione (minuscolo, leggibile)."""
    return {
        "focus": "focus della seduta",
        "secondario": "filone associato",
        "modulatore_contesto": "contesto / comorbidità",
        "baseline_pregressa": "baseline / pregresso",
    }.get(str(ruolo or "").strip().lower(), "")


def etichetta_filone_per_focus(desc: Any) -> str:
    """Etichetta leggibile per i filoni in Focus seduta (senza meta/voce grezza)."""
    try:
        from core.assessment_discorso_clinico import etichetta_problema_pulita

        s = etichetta_problema_pulita(desc)
    except Exception:
        s = str(desc or "").split("| O:")[0].strip()
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    try:
        from core.sintassi_clinica_italiana import normalizza_sintassi_campo_soap

        s = normalizza_sintassi_campo_soap("A", "filone", s) or s
    except Exception:
        try:
            from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

            s = depura_meta_incipit_sintomi(s) or s
        except Exception:
            pass
    # Meta di cartella / osservazione operatore → nucleo clinico
    s = re.sub(
        r"(?i)^\s*limitazione\s+funzionale\s+in\s+seduta\s*[—–\-:]\s*",
        "",
        s,
    ).strip()
    s = re.sub(r"(?i)^\s*terapista\s+osserva\s+", "", s).strip()
    s = re.sub(
        r"(?i)^\s*(?:il\s+|la\s+)?paziente\s+riferisce\s+",
        "",
        s,
    ).strip()
    s = re.sub(
        r"(?i)^\s*(?:riferisce\s+)?come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?",
        "",
        s,
    ).strip()
    s = re.sub(
        r"(?i)^\s*(?:riferisce|descrive|lamenta|segnala|presenta)\s+",
        "",
        s,
    ).strip()
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def formatta_dichiarazione_filone(
    problema: Dict[str, Any],
    *,
    descrizione: str = "",
    ruolo: str = "",
    indice: Optional[int] = None,
) -> str:
    """
    Dichiarazione chiara di un filone clinico.

    Esempio::
        Filone 1 — focus della seduta
        Quasi completa risoluzione del dolore lombare (VAS quasi a zero)
        in miglioramento
    """
    if not isinstance(problema, dict):
        return ""
    raw_desc = _s(descrizione) or _s(problema.get("descrizione")).split("| O:")[0].strip()
    d = etichetta_filone_per_focus(raw_desc)
    if not d:
        return ""
    # Scarta meta puramente procedurale senza contenuto clinico
    if re.match(r"(?i)^limitazione\s+funzionale\s+in\s+seduta\s*$", d):
        return ""

    pn = problema.get("problema_n")
    if indice is not None:
        head = f"Filone {indice}"
    elif pn is not None and str(pn).strip() != "":
        head = f"Filone P{pn}"
    else:
        head = "Filone clinico"

    ruolo_b = etichetta_ruolo_filone_breve(ruolo) if ruolo else ""
    if not ruolo_b:
        try:
            from core.assessment_filoni import ruolo_problema

            ruolo_b = etichetta_ruolo_filone_breve(ruolo_problema(problema))
        except Exception:
            ruolo_b = ""
    if ruolo_b:
        head = f"{head} — {ruolo_b}"

    parti = [head, d]

    meta: List[str] = []
    st = str(problema.get("stato_evolutivo") or "").strip().lower()
    # Se il testo parla di risoluzione/miglioramento, non mostrare «persistente» grezzo
    if re.search(
        r"(?i)\b(?:risoluzione|scompars|quasi\s+(?:assente|a\s+zero)|passat[oa]|migliorat)\b",
        d,
    ):
        stl = etichetta_stato_evolutivo_problema(problema)
        if st in ("stabile", "evoluto_stesso_filone", "") or not stl:
            meta.append("in miglioramento" if "miglior" in d.lower() or "risoluz" in d.lower() or "scompars" in d.lower() or "passat" in d.lower() else "in risoluzione")
        elif stl and stl not in ("non valutabile",):
            meta.append(stl)
    else:
        badge = etichetta_badge_continuita_problema(problema)
        if badge:
            meta.append(re.sub(r"[🔁🆕↗]\s*", "", badge).strip())
        elif not problema_emerso_in_seduta(problema):
            stl = etichetta_stato_evolutivo_problema(problema)
            if stl and stl not in ("non valutabile", ""):
                meta.append(f"andamento: {stl}")

    g = _s(problema.get("gravita"))
    if g and g.lower() not in ("n/a", "da_valutare", "—", "-"):
        meta.append(f"gravità {g}")

    if meta:
        parti.append(" · ".join(meta))
    return "\n".join(parti)


def corpo_focus_seduta_essenziale(
    problemi: List[Dict[str, Any]],
    formatta_riga: Callable[[Dict[str, Any]], str],
    *,
    motivo: str = "",
    mostra_motivo: bool = True,
    ruoli_per_problema: Optional[Dict[Any, str]] = None,
) -> str:
    """Corpo unico «Focus seduta»: motivo/andamento + filoni dichiarati in modo leggibile."""
    parti: List[str] = []
    if mostra_motivo and _s(motivo):
        try:
            from core.assessment_motivo_seduta import formatta_focus_seduta

            etichetta, prosa = formatta_focus_seduta(motivo)
        except Exception:
            etichetta, prosa = "Motivo di questa seduta", _s(motivo)
        if prosa:
            parti.append(f"{etichetta or 'Focus della seduta'}\n{prosa}")
    n = 0
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        n += 1
        ruolo = ""
        if isinstance(ruoli_per_problema, dict):
            ruolo = str(ruoli_per_problema.get(id(p)) or ruoli_per_problema.get(p.get("problema_n")) or "")
        try:
            r = _s(formatta_riga(p, ruolo=ruolo, indice=n))  # type: ignore[call-arg]
        except TypeError:
            r = _s(formatta_riga(p))
        if r:
            parti.append(r)
    return "\n\n".join(parti)


def problema_emerso_in_seduta(problema: Dict[str, Any]) -> bool:
    """Filone/sintomo segnalato per la prima volta in questa seduta (follow-up), non prima visita assoluta."""
    if not isinstance(problema, dict):
        return False
    st = str(problema.get("stato_evolutivo") or "").strip().lower()
    cf = str(problema.get("continuita_filone") or "").strip().lower()
    if st == "emerso_in_seduta":
        return True
    return st == "iniziale" and cf == "nuovo"


def etichetta_badge_continuita_problema(problema: Dict[str, Any]) -> str:
    if not isinstance(problema, dict):
        return ""
    cf = str(problema.get("continuita_filone") or "").strip().lower()
    st = str(problema.get("stato_evolutivo") or "").strip().lower()
    mig = st in ("in_miglioramento", "migliorato", "in_risoluzione")
    if cf == "persistente":
        return "🔁 persistente · ↗ in miglioramento" if mig else "🔁 persistente"
    if cf == "nuovo" or st == "emerso_in_seduta":
        return "🆕 emerso in seduta"
    if mig:
        return "↗ in miglioramento"
    return ""


def etichetta_stato_evolutivo_problema(problema: Dict[str, Any]) -> str:
    """Etichetta leggibile; distingue emerso in seduta vs iniziale (prima visita)."""
    if not isinstance(problema, dict):
        return ""
    st = str(problema.get("stato_evolutivo") or "").strip().lower()
    if problema_emerso_in_seduta(problema):
        return "prima segnalazione in questa seduta"
    labels = {
        "risolto": "risolto",
        "in_risoluzione": "in risoluzione",
        "stabile": "stabile",
        "peggiorato": "peggiorato",
        "in_peggioramento": "in peggioramento",
        "in_miglioramento": "in miglioramento",
        "migliorato": "migliorato",
        "iniziale": "in valutazione iniziale",
        "in_valutazione_iniziale": "in valutazione iniziale",
        "evoluto_stesso_filone": "evoluto",
        "non_valutabile": "non valutabile",
    }
    return labels.get(st, st.replace("_", " "))


def dedup_problemi_per_etichetta(
    items: List[Dict[str, Any]],
    pulisci_label: Callable[[Any], str],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for p in items or []:
        if not isinstance(p, dict):
            continue
        k = re.sub(r"[^\w]+", "", pulisci_label(p.get("descrizione", "")).lower())
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


def _codici_soap_clinici(codici: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        su = str(c.get("sezione_ui") or "").strip().lower() or "codici_soap"
        if su != "codici_soap":
            continue
        out.append(c)
    return out


def partiziona_codici_vista_a(
    codici: List[Dict[str, Any]],
    problemi_clinici: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Partizione P1 / P2 / P3 per card «Contesto codificato» in sezione A."""
    try:
        from core.codici_ambito_clinico import (
            AMBITO_COSTANTE,
            AMBITO_DINAMICO,
            AMBITO_VALUTAZIONE_O,
            partiziona_codici_soap,
        )

        part = partiziona_codici_soap(_codici_soap_clinici(codici), problemi_clinici or [])
        return {
            "p1": part.get(AMBITO_DINAMICO) or [],
            "p2": part.get(AMBITO_COSTANTE) or [],
            "p3": part.get(AMBITO_VALUTAZIONE_O) or [],
        }
    except Exception:
        return {"p1": [], "p2": [], "p3": []}


def formatta_riga_codice_contesto(c: Dict[str, Any]) -> str:
    try:
        from core.assessment_filoni import etichetta_codice_ancora

        lab = etichetta_codice_ancora(c)
    except Exception:
        lab = ""
    if lab:
        return f"• {lab}"
    motiv = _s(c.get("motivazione") or c.get("condizione"))
    return f"• {motiv}" if motiv else ""


def corpo_card_contesto_codificato(parti: Dict[str, List[Dict[str, Any]]]) -> str:
    """Testo multiblocco P2/P3 per card sezione A."""
    blocchi: List[str] = []
    p2 = parti.get("p2") or []
    p3 = parti.get("p3") or []
    if p2:
        righe = [formatta_riga_codice_contesto(c) for c in p2]
        righe = [r for r in righe if r]
        if righe:
            blocchi.append("P2 — Baseline cronica e pregressi\n" + "\n".join(righe))
    if p3:
        righe = [formatta_riga_codice_contesto(c) for c in p3]
        righe = [r for r in righe if r]
        if righe:
            blocchi.append("P3 — Valutazione obiettivo (ICF/O)\n" + "\n".join(righe))
    return "\n\n".join(blocchi)


MSG_A_RIALLINEATA_CODICI = (
    "Sezione **A** riallineata ai codici (problemi clinici, VAS, ipotesi)."
)

MSG_MODIFICA_P_VIA_CODICI = (
    "I **problemi clinici P1** (filoni collegati a Codici & VAS / ICD-ICF) si possono "
    "**modificare, aggiungere o rimuovere** qui sotto: il salvataggio aggiorna "
    "``problemi_clinici`` in Assessment, riallinea evoluzione/categorizzazione e "
    "propaga le etichette alle righe codice collegate. "
    "Codici WHO/OSIICS, VAS per condizione, baseline (**P2**) e valutazione obiettivo (**P3**) "
    "restano in **Codici & VAS** (pulsante sotto)."
)

_RX_DUBBIO_DUP = re.compile(r"\s+")
_RX_LAT_MOTIV_UNCERTAIN = re.compile(r"(?i)lateralit[aà]\s+([\w]+)")


def _id_dubbio(prefix: str, testo: str, index: int) -> str:
    raw = f"{prefix}:{index}:{(testo or '')[:160]}".encode("utf-8", errors="ignore")
    return f"{prefix}_{index}_{hashlib.md5(raw).hexdigest()[:10]}"


def _distretti_lateralita_chiusi_in_step1(step1_parsed: Optional[Dict[str, Any]]) -> set[str]:
    chiusi: set[str] = set()
    if not isinstance(step1_parsed, dict):
        return chiusi
    for c in step1_parsed.get("chiarimenti_lateralita") or []:
        if not isinstance(c, dict):
            continue
        st = str(c.get("stato") or "").strip().lower()
        if st in ("confermato", "ignorato_validazione", "risolto_testo_clinico"):
            d = _s(c.get("distretto")).lower()
            if d:
                chiusi.add(d)
    return chiusi


def _uncertain_e_dubbio_lateralita(item: Dict[str, Any]) -> bool:
    tipo = _s(item.get("tipo")).lower()
    if tipo == "lateralita_anamnesi":
        return True
    motiv = _s(item.get("motivo"))
    return bool(_RX_LAT_MOTIV_UNCERTAIN.search(motiv))


def _distretto_da_uncertain_lateralita(item: Dict[str, Any]) -> str:
    cid = _s(item.get("chiarimento_id"))
    if cid and "_" in cid:
        return cid.split("_", 1)[0].lower()
    m = _RX_LAT_MOTIV_UNCERTAIN.search(_s(item.get("motivo")))
    if m:
        return m.group(1).lower()
    testo = _s(item.get("testo"))
    try:
        from core.lateralita_chiarimenti_anamnesi import _distretto_in_frase

        d = _distretto_in_frase(testo)
        if d:
            return d
    except Exception:
        pass
    return ""


def raccogli_dubbi_azionabili(
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    cmr: Optional[Dict[str, Any]] = None,
    chiarimenti_pending: Optional[List[Dict[str, Any]]] = None,
    chiarimenti_motivazione_pending: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Dubbi con metadati per risoluzione inline in sezione A.

    ``kind``: ``lateralita`` | ``motivazione_intervento`` | ``uncertain`` | ``cmr``
    """
    out: List[Dict[str, Any]] = []
    seen_lat_dist: set[str] = set()
    seen_mot_key: set[str] = set()
    seen_text: set[str] = set()
    chiusi = _distretti_lateralita_chiusi_in_step1(step1_parsed)

    for c in chiarimenti_pending or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("stato") or "pending").lower() not in ("pending", ""):
            continue
        dist = _s(c.get("distretto")).lower()
        if dist in chiusi or dist in seen_lat_dist:
            continue
        cid = _s(c.get("id")) or _id_dubbio("lat", dist, len(out))
        motiv = _s(c.get("motivo")) or "Confermare lateralità."
        testo = f"{dist.capitalize()}: {motiv}" if dist else motiv
        seen_lat_dist.add(dist)
        out.append(
            {
                "id": cid,
                "kind": "lateralita",
                "categoria": "Lateralità",
                "testo": testo,
                "azione": "Confermare sinistra/destra/bilaterale",
                "distretto": dist.lower(),
                "chiarimento_id": cid,
                "testo_step1": _s(c.get("testo_step1")),
                "motivo": motiv,
                "ambito": _s(c.get("ambito")),
            }
        )

    for c in chiarimenti_motivazione_pending or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("stato") or "pending").lower() not in ("pending", ""):
            continue
        testo_step = _s(c.get("testo_step1"))
        if not testo_step:
            continue
        k = _RX_DUBBIO_DUP.sub(" ", testo_step.lower())[:120]
        if k in seen_mot_key:
            continue
        seen_mot_key.add(k)
        cid = _s(c.get("id")) or _id_dubbio("mot", testo_step, len(out))
        dist = _s(c.get("distretto")) or "intervento"
        motiv = _s(c.get("motivo")) or "Documentare la motivazione clinica dell'intervento."
        out.append(
            {
                "id": cid,
                "kind": "motivazione_intervento",
                "categoria": "Motivazione intervento",
                "testo": f"{dist.capitalize()}: {motiv}",
                "azione": "Integrare indicazione clinica in anamnesi",
                "distretto": dist.lower(),
                "chiarimento_id": cid,
                "testo_step1": testo_step,
                "motivo": motiv,
            }
        )

    if isinstance(step1_parsed, dict):
        for i, u in enumerate(step1_parsed.get("uncertain_items") or []):
            if not isinstance(u, dict):
                continue
            motiv = _s(u.get("motivo")) or _s(u.get("testo"))
            if not motiv or len(motiv) < 8:
                continue
            if _uncertain_e_dubbio_lateralita(u):
                dist = _distretto_da_uncertain_lateralita(u)
                if not dist or dist in chiusi or dist in seen_lat_dist:
                    continue
                cid = _s(u.get("chiarimento_id")) or _id_dubbio("lat", dist, i)
                seen_lat_dist.add(dist)
                out.append(
                    {
                        "id": cid,
                        "kind": "lateralita",
                        "categoria": "Lateralità",
                        "testo": motiv,
                        "azione": "Confermare sinistra/destra/bilaterale",
                        "distretto": dist,
                        "chiarimento_id": cid,
                        "testo_step1": _s(u.get("testo")),
                        "motivo": motiv,
                        "uncertain_index": i,
                    }
                )
                continue
            if str(u.get("tipo") or "").lower() == "motivazione_intervento":
                testo_u = _s(u.get("testo"))
                k = _RX_DUBBIO_DUP.sub(" ", testo_u.lower())[:120]
                if testo_u and k not in seen_mot_key:
                    seen_mot_key.add(k)
                    cid = _s(u.get("chiarimento_id")) or _id_dubbio("mot", testo_u, i)
                    out.append(
                        {
                            "id": cid,
                            "kind": "motivazione_intervento",
                            "categoria": "Motivazione intervento",
                            "testo": motiv,
                            "azione": "Integrare indicazione clinica in anamnesi",
                            "chiarimento_id": cid,
                            "testo_step1": testo_u,
                            "motivo": motiv,
                            "uncertain_index": i,
                        }
                    )
                continue
            tipo = _s(u.get("tipo")).lower()
            k = _RX_DUBBIO_DUP.sub(" ", motiv.lower())[:140]
            if k in seen_text:
                continue
            seen_text.add(k)
            cat_map = {
                "periodo": "Periodo storico",
                "trauma": "Tipo trauma / intervento",
                "intervento": "Tipo intervento",
                "data": "Periodo storico",
            }
            out.append(
                {
                    "id": _s(u.get("chiarimento_id")) or _id_dubbio("uncertain", motiv, i),
                    "kind": "uncertain",
                    "categoria": cat_map.get(tipo, "Dato da verificare"),
                    "testo": motiv,
                    "azione": "Chiarire in seduta",
                    "uncertain_index": i,
                    "tipo": tipo,
                }
            )

    try:
        from core.cmr_supervisione import normalizza_cmr

        n = normalizza_cmr(cmr if cmr is not None else (step1_parsed or {}).get("clinical_medical_reasoning"))
        for i, inc in enumerate(n.get("incertezze_e_dati_da_verificare") or []):
            t = _s(inc)
            if not t or len(t) < 8:
                continue
            k = _RX_DUBBIO_DUP.sub(" ", t.lower())[:140]
            if k in seen_text:
                continue
            seen_text.add(k)
            out.append(
                {
                    "id": _id_dubbio("cmr", t, i),
                    "kind": "cmr",
                    "categoria": "Incertezza clinica",
                    "testo": t,
                    "azione": "Chiarire o documentare in cartella",
                    "cmr_index": i,
                }
            )
    except Exception:
        pass

    return out[:12]


def raccogli_dubbi_da_chiarire(
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    cmr: Optional[Dict[str, Any]] = None,
    chiarimenti_pending: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, str]]:
    """
    Vista sintetica (solo testo) dei dubbi — per export/HTML statico.
    Per UI interattiva in sezione A usare ``raccogli_dubbi_azionabili``.
    """
    return [
        {
            "categoria": d.get("categoria") or "Da verificare",
            "testo": d.get("testo") or "",
            "azione": d.get("azione") or "Chiarire in seduta",
        }
        for d in raccogli_dubbi_azionabili(
            step1_parsed=step1_parsed,
            cmr=cmr,
            chiarimenti_pending=chiarimenti_pending,
        )
    ]


def corpo_card_dubbi_da_chiarire(dubbi: List[Dict[str, str]]) -> str:
    if not dubbi:
        return ""
    righe: List[str] = []
    for d in dubbi:
        cat = _s(d.get("categoria"))
        testo = _s(d.get("testo"))
        if cat:
            righe.append(f"• [{cat}] {testo}")
        else:
            righe.append(f"• {testo}")
    return "\n".join(righe)
