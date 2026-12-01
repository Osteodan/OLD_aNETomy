# -*- coding: utf-8 -*-
"""Adattatori tra schema Step1 normalizzato e extract/SOAP legacy."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from core.soap_pipeline_ec.schema import empty_extract, normalize_extract_payload
from core.soap_pipeline_ec.step1_normalize_schema import empty_step1_normalized


def legacy_extract_to_normalized(extract: Dict[str, Any]) -> Dict[str, Any]:
    """Compat: flat S/O/A/P → step1_normalized."""
    ex = normalize_extract_payload(extract)
    out = empty_step1_normalized()
    s = ex.get("S") or {}
    o = ex.get("O") or {}
    a = ex.get("A") or {}
    p = ex.get("P") or {}

    for i, apr in enumerate(s.get("apr") or []):
        out["timeline_anamnesi"].append(
            {
                "ordine": i + 1,
                "periodo": "",
                "tipo": "altro",
                "evento": str(apr),
                "lato": "",
                "voce_paziente": "",
                "terminologia_clinica": str(apr),
                "speaker": "paziente",
            }
        )

    for dom in s.get("domini") or []:
        if not isinstance(dom, dict):
            continue
        out["sintomi_attuali"].append(
            {
                "dominio": dom.get("etichetta") or "",
                "lato": dom.get("lato") or "",
                "voce_paziente": " ".join(dom.get("hpi") or []),
                "terminologia_clinica": " ".join(dom.get("hpi") or []),
                "socrates": dom.get("socrates") or {},
                "hpi": dom.get("hpi") or [],
                "speaker": "paziente",
            }
        )

    out["percorso_cure"] = list(s.get("percorso_cure") or [])
    out["profilo_sistemico"]["farmaci"] = list(s.get("farmaci") or [])
    out["fattori_aggravanti"] = [
        str(x.get("testo") or x) if isinstance(x, dict) else str(x)
        for x in (s.get("fattori_aggravanti") or [])
    ]
    out["fattori_allevianti"] = [
        str(x.get("testo") or x) if isinstance(x, dict) else str(x)
        for x in (s.get("fattori_allevianti") or [])
    ]
    out["reperti_esame_seduta"] = list(o.get("palpazione") or [])
    out["test_funzionali_seduta"] = list(o.get("funzionale") or [])
    out["ragionamento_terapista"] = list(a.get("filoni") or [])
    out["indicazioni_terapista"] = list(p.get("in_seduta") or []) + list(p.get("autocura") or [])
    out["strategia_terapeutica"] = ""
    out["_motivo_lead"] = str(s.get("motivo") or "")
    return out


def normalized_to_extract(n: Dict[str, Any]) -> Dict[str, Any]:
    """Step1 normalizzato → extract flat per compile SOAP."""
    if not isinstance(n, dict):
        return empty_extract()

    ex = empty_extract()
    s = ex["S"]
    o = ex["O"]
    a = ex["A"]
    p = ex["P"]

    s["motivo"] = str(n.get("_motivo_lead") or "").strip()
    if not s["motivo"] and n.get("sintomi_attuali"):
        first = n["sintomi_attuali"][0]
        if isinstance(first, dict):
            s["motivo"] = (
                first.get("voce_paziente")
                or first.get("terminologia_clinica")
                or first.get("dominio")
                or ""
            )

    # Grezzo per narrativa cronologica S (evidence-gated)
    grezzo = str(
        n.get("_testo_colloquio_grezzo")
        or n.get("testo_colloquio_grezzo")
        or ""
    ).strip()
    if grezzo:
        ex["_testo_colloquio_grezzo"] = grezzo
        s["_testo_colloquio_grezzo"] = grezzo

    domini: List[Dict[str, Any]] = []
    for sym in n.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        hpi: List[str] = []
        term = str(sym.get("terminologia_clinica") or "").strip()
        voce = str(sym.get("voce_paziente") or "").strip()
        # Voce paziente di default; se è stub/ASR e la terminologia è clinica → term prima
        prefer_term = False
        if voce and term:
            try:
                from core.s_clinical_inventory import voce_sintomo_e_stub
                from core.soap_pipeline_ec.polish_narrativa_s import (
                    voce_richiede_polish_narrativo,
                )

                voce_weak = (
                    voce_sintomo_e_stub(voce)
                    or voce_richiede_polish_narrativo(voce)
                    or len(voce) + 5 < len(term)
                )
                term_ok = not voce_richiede_polish_narrativo(term) and (
                    not voce_sintomo_e_stub(term)
                    or bool(
                        re.search(
                            r"(?i)limitaz|\brom\b|parestes|cervicalg|notturn|"
                            r"disfunzion|rigidit|iperton",
                            term,
                        )
                    )
                )
                prefer_term = bool(voce_weak and term_ok)
            except Exception:
                prefer_term = False
        if prefer_term:
            hpi.append(term)
        elif voce:
            hpi.append(voce)
        if term and term.lower().rstrip(".") not in " ".join(hpi).lower():
            # Evita stub telegraphici se già c'è voce ricca
            stubby = bool(
                re.match(
                    r"(?i)^(dolore|fastidio|cervicalgia|lombalgia)(/fastidio)?(\s+cervicale|\s+dorso-?lombare)?\.?$",
                    term.strip(),
                )
            )
            if not stubby or not voce or prefer_term:
                if term not in hpi:
                    hpi.append(term)
        elif term and not voce:
            hpi.append(term)
        for h in sym.get("hpi") or []:
            t = str(h or "").strip()
            if t and t not in hpi and t.lower() not in (voce or "").lower():
                hpi.append(t)
        # Slot SOCRATES attestati → HPI se non già nel racconto
        soc = sym.get("socrates") if isinstance(sym.get("socrates"), dict) else {}
        for sk in (
            "onset",
            "timing",
            "character",
            "exacerbating_relieving",
            "severity",
            "associations",
        ):
            sv = str((soc or {}).get(sk) or "").strip()
            if sv and len(sv) > 8 and sv.lower() not in " ".join(hpi).lower():
                hpi.append(sv)
        domini.append(
            {
                "etichetta": sym.get("dominio") or "",
                "lato": sym.get("lato") or "",
                "socrates": sym.get("socrates") or {},
                "hpi": hpi,
            }
        )
    s["domini"] = domini
    s["percorso_cure"] = list(n.get("percorso_cure") or [])

    apr: List[str] = []
    for it in n.get("timeline_anamnesi") or []:
        if not isinstance(it, dict):
            continue
        line = str(it.get("terminologia_clinica") or it.get("evento") or "").strip()
        lato = str(it.get("lato") or "").strip()
        if lato and lato.lower() not in line.lower():
            line = f"{line} ({lato})" if line else lato
        if line and line not in apr:
            apr.append(line)
    s["apr"] = apr
    s["farmaci"] = list((n.get("profilo_sistemico") or {}).get("farmaci") or [])
    s["fattori_aggravanti"] = [{"dominio": "", "testo": x} for x in n.get("fattori_aggravanti") or []]
    s["fattori_allevianti"] = [{"dominio": "", "testo": x} for x in n.get("fattori_allevianti") or []]

    o["palpazione"] = list(n.get("reperti_esame_seduta") or [])
    o["funzionale"] = list(n.get("test_funzionali_seduta") or [])
    if n.get("referti_strumentali"):
        o["palpazione"] = list(o["palpazione"]) + [
            f"Referto: {x}" for x in n["referti_strumentali"]
        ]

    filoni = list(n.get("ragionamento_terapista") or [])
    strat = str(n.get("strategia_terapeutica") or "").strip()
    if strat and strat not in filoni:
        filoni.insert(0, strat)
    a["filoni"] = filoni

    p["in_seduta"] = []
    p["autocura"] = []
    p["followup"] = []
    try:
        from core.plan_da_grezzo import instrada_indicazioni_a_extract

        in_s, auto, fu = instrada_indicazioni_a_extract(
            n.get("indicazioni_terapista") or []
        )
        p["in_seduta"] = in_s
        p["autocura"] = auto
        p["followup"] = fu
    except Exception:
        for ind in n.get("indicazioni_terapista") or []:
            t = str(ind or "").strip()
            if not t:
                continue
            low = t.lower()
            if any(k in low for k in ("eserciz", "ginnast", "autocura", "casa", "risveglio")):
                p["autocura"].append(t)
            else:
                p["in_seduta"].append(t)

    ex["_step1_normalized"] = n
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        if is_seduta_evolutiva(n):
            ex["_evolutiva"] = True
            ex["_compose_mode"] = "evolutiva"
    except Exception:
        if str(n.get("_step1_modalita") or "").strip().lower() == "evolutiva":
            ex["_evolutiva"] = True
            ex["_compose_mode"] = "evolutiva"
    if not ex.get("_evolutiva"):
        tipo = str(
            n.get("_tipo_seduta_percorso")
            or n.get("_profilo_percorso_operatore")
            or ""
        ).strip().lower()
        if tipo and tipo not in ("inquadramento", "primo", "prima_visita"):
            ex["_evolutiva"] = True
            ex["_compose_mode"] = "evolutiva"
    return ex
