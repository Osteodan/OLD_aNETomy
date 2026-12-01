# -*- coding: utf-8 -*-
"""Modifica report Smart → aggiornamento campi SOAP S/A/O/P + red/yellow flags."""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List, Mapping, Optional, Tuple

from application.smart.quadro_operativo import _as_dict, _is_voce_percorso_terapia, _norm_soap
from application.smart.scrub_report_prose import scrub_smart_line, scrub_smart_prose
from application.smart.smart_report_fields import (
    RF_EDIT_SLOTS,
    RF_GRAV_OPTS,
    RF_STATO_OPTS,
    _rf_norm_grav,
    _rf_norm_stato,
    build_smart_report_fields,
    extract_red_flags_list,
    lines_from_field,
    red_flags_edit_slots,
)


def _scrub_lines(lines: List[str]) -> List[str]:
    out: List[str] = []
    for ln in lines:
        cleaned = scrub_smart_line(ln)
        if cleaned:
            out.append(cleaned)
    return out


def edit_form_from_soap(soap: Any, *, data_colloquio: Any = None) -> Dict[str, str]:
    """Valori iniziali form modifica report (schema canone Smart)."""
    return build_smart_report_fields(soap, data_colloquio=data_colloquio)


def parse_red_flags_from_form(form: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """
    Accetta:
    - form['_red_flags']: lista già strutturata
    - oppure campi rf_stato_i / rf_cat_i / rf_kw_i / rf_grav_i
    """
    raw = form.get("_red_flags")
    if isinstance(raw, list):
        out: List[Dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            cat = str(item.get("categoria") or "").strip()
            kw = str(item.get("keyword") or "").strip()
            if not cat and not kw:
                continue
            entry = {
                "categoria": (cat.lower() or "generico"),
                "keyword": kw,
                "gravita": _rf_norm_grav(item.get("gravita")),
                "trovato": True,
                "stato_suggerimento": _rf_norm_stato(
                    item.get("stato_suggerimento") or item.get("stato")
                ),
            }
            for k in ("descrizione", "azione_raccomandata"):
                if item.get(k):
                    entry[k] = item[k]
            out.append(entry)
        return out

    out = []
    for i in range(RF_EDIT_SLOTS + 4):
        cat = str(form.get(f"rf_cat_{i}") or "").strip()
        kw = str(form.get(f"rf_kw_{i}") or "").strip()
        if not cat and not kw:
            continue
        out.append(
            {
                "categoria": (cat.lower() or "generico"),
                "keyword": kw,
                "gravita": _rf_norm_grav(form.get(f"rf_grav_{i}")),
                "trovato": True,
                "stato_suggerimento": _rf_norm_stato(form.get(f"rf_stato_{i}")),
            }
        )
    return out


def parse_yellow_from_form(form: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """None = non toccare yellow; dict = sovrascrivi soap['yellow_flags_anamnestici']."""
    if "yf_attivo" not in form and "yf_motivi" not in form and "yf_nota" not in form:
        return None
    attivo_raw = str(form.get("yf_attivo") or "").strip().lower()
    attivo = attivo_raw in ("1", "true", "si", "sì", "yes", "on", "attivo")
    motivi = _scrub_lines(lines_from_field(form, "yf_motivi"))
    livello = str(form.get("yf_livello") or "").strip().lower()
    if livello not in ("nessuno", "moderato", "elevato"):
        livello = (
            "elevato"
            if len(motivi) >= 2
            else ("moderato" if attivo or motivi else "nessuno")
        )
    if not attivo and not motivi:
        livello = "nessuno"
    elif attivo and livello == "nessuno":
        livello = "moderato"
    nota = scrub_smart_prose(str(form.get("yf_nota") or "").strip())
    if attivo and not nota:
        nota = (
            "Yellow flag anamnestico: possibile complessità bio-psico-sociale; "
            "prevedere più tempo per accordo terapeutico e gestione delle aspettative."
        )
    return {
        "attivo": bool(attivo or motivi),
        "livello": livello,
        "motivi": motivi,
        "nota": nota if (attivo or motivi) else "",
    }


def _apply_subjective_from_form(data: Dict[str, Any], form: Mapping[str, Any]) -> None:
    """Aggiorna subjective (motivo, sintomi, remota, lateralità)."""
    if not any(k in form for k in ("s_motivo", "s_sintomi", "s_remota", "s_lateralita")):
        return
    sub = _as_dict(data.get("subjective"))
    if "s_motivo" in form:
        motivo = scrub_smart_prose(str(form.get("s_motivo") or "").strip())
        if motivo:
            sub["motivo_consulto"] = motivo
        else:
            sub.pop("motivo_consulto", None)

    if "s_sintomi" in form:
        sintomi = scrub_smart_prose(str(form.get("s_sintomi") or "").strip())
    else:
        sintomi = str(sub.get("descrizione_sintomi") or "").strip()

    lat = ""
    if "s_lateralita" in form:
        lat = scrub_smart_line(str(form.get("s_lateralita") or "").strip()) or ""

    if sintomi:
        kept = []
        for ln in sintomi.replace("\r\n", "\n").split("\n"):
            low = ln.strip().lower()
            if low.startswith("lateralit") or low.startswith("lato confermato"):
                continue
            kept.append(ln)
        sintomi = "\n".join(kept).strip()
    if lat:
        lat_line = f"Lateralità: {lat}"
        sintomi = f"{lat_line}\n{sintomi}".strip() if sintomi else lat_line
    if "s_sintomi" in form or "s_lateralita" in form:
        if sintomi:
            sub["descrizione_sintomi"] = sintomi
            sub["sintomi_riferiti"] = sintomi
        else:
            sub.pop("descrizione_sintomi", None)
            sub.pop("sintomi_riferiti", None)

    if "s_remota" in form:
        remota = str(form.get("s_remota") or "")
        try:
            from core.storia_clinica_ui import (
                split_storia_clinica_per_ui,
                subjective_storia_da_salvataggio_ui,
            )

            split = split_storia_clinica_per_ui(
                str(sub.get("storia_clinica") or ""),
                subjective=sub,
            )
            sub = subjective_storia_da_salvataggio_ui(
                sub,
                remota,
                split.get("comorbidita") or "",
                split.get("esami") or "",
                evoluzione=split.get("evoluzione") or "",
                iter_problema=split.get("iter") or "",
                motivazioni_percorso=split.get("motivazioni_percorso") or "",
            )
        except Exception:
            cleaned = "\n".join(_scrub_lines(lines_from_field(form, "s_remota")))
            if cleaned:
                sub["storia_clinica"] = cleaned
            else:
                sub.pop("storia_clinica", None)

    data["subjective"] = sub


def apply_report_edit_to_soap(soap: Any, form: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Applica i campi del form al dict SOAP (deep copy).
    Schema Smart: S anamnesi, A/O/P, red_flags top-level, yellow_flags_anamnestici.
    Accetta anche sc_* (scheda Step 4) che mappano sui campi SOAP.
    """
    if isinstance(soap, str):
        try:
            soap = json.loads(soap)
        except Exception:
            soap = {}
    base = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    data = _norm_soap(base)
    form = dict(form or {})

    # Step 4 compact fields → bridge su S/A/P se valorizzati
    sc_q = scrub_smart_prose(str(form.get("sc_quadro_clinico") or "").strip())
    if sc_q:
        form["s_sintomi"] = sc_q
        for ln in sc_q.replace("\r\n", "\n").split("\n"):
            low = ln.strip().lower()
            if low.startswith("lateralit"):
                form["s_lateralita"] = ln.split(":", 1)[-1].strip() if ":" in ln else ""
                break
        first = sc_q.split(".")[0].strip()
        if first and len(first) < 160 and not str(form.get("s_motivo") or "").strip():
            form["s_motivo"] = first
    sc_i = scrub_smart_prose(str(form.get("sc_interpretazione") or "").strip())
    if sc_i:
        form["a_sintesi"] = sc_i
    sc_p = str(form.get("sc_piano") or "").strip()
    if sc_p:
        buckets = {
            "p_in_seduta": [],
            "p_percorso": [],
            "p_casa": [],
            "p_consigli": [],
            "p_accertamenti": [],
            "p_followup": [],
        }
        map_label = {
            "in seduta": "p_in_seduta",
            "percorso": "p_percorso",
            "casa": "p_casa",
            "consigli": "p_consigli",
            "accertamenti": "p_accertamenti",
            "follow-up": "p_followup",
            "followup": "p_followup",
        }
        current = "p_in_seduta"
        for ln in sc_p.replace("\r\n", "\n").split("\n"):
            t = ln.strip()
            if not t:
                continue
            low = t.lower()
            matched = False
            for lab, key in map_label.items():
                if low.startswith(lab + ":") or low.startswith(lab + " :"):
                    current = key
                    rest = t.split(":", 1)[-1].strip()
                    if rest:
                        buckets[current].append(rest)
                    matched = True
                    break
            if not matched:
                buckets[current].append(t)
        for k, lines in buckets.items():
            form[k] = "\n".join(lines)

    ass = _as_dict(data.get("assessment"))
    obj = _as_dict(data.get("objective"))
    plan = _as_dict(data.get("plan"))

    _apply_subjective_from_form(data, form)

    sintesi = scrub_smart_prose(str(form.get("a_sintesi") or "").strip())
    if sintesi:
        try:
            from application.smart.ripara_dettatura import ripara_prosa_dettatura

            sintesi = ripara_prosa_dettatura(sintesi) or sintesi
        except Exception:
            pass
        ass["sintesi_clinica"] = sintesi
        vi = _as_dict(ass.get("valutazione_interpretativa"))
        vi["sintesi_interpretativa"] = sintesi
        ass["valutazione_interpretativa"] = vi
    else:
        ass.pop("sintesi_clinica", None)
        vi = _as_dict(ass.get("valutazione_interpretativa"))
        if vi:
            vi.pop("sintesi_interpretativa", None)
            ass["valutazione_interpretativa"] = vi

    ipotesi = _scrub_lines(lines_from_field(form, "a_ipotesi"))
    ass["ipotesi_diagnostiche"] = ipotesi
    ass["problemi"] = list(ipotesi)
    ass["problemi_clinici"] = [
        {
            "problema_n": i,
            "tipo": "attuale",
            "priorita": 1,
            "descrizione": desc,
        }
        for i, desc in enumerate(ipotesi, 1)
    ]

    lim = _scrub_lines(lines_from_field(form, "o_limitazioni"))
    if lim:
        obj["limitazioni_funzionali"] = "\n".join(lim)
    else:
        if "o_limitazioni" in form:
            obj.pop("limitazioni_funzionali", None)

    reperti = _scrub_lines(lines_from_field(form, "o_reperti"))
    if not reperti:
        reperti = _scrub_lines(
            lines_from_field(form, "o_note") + lines_from_field(form, "o_segni")
        )
    obj["osservazioni_esame"] = reperti
    obj["segni_clinici"] = []

    plan["interventi_in_seduta"] = _scrub_lines(lines_from_field(form, "p_in_seduta"))
    plan["educazione"] = _scrub_lines(lines_from_field(form, "p_consigli"))
    plan["esami_consigliati"] = _scrub_lines(lines_from_field(form, "p_accertamenti"))
    percorso = _scrub_lines(lines_from_field(form, "p_percorso"))
    clean_ter: List[Any] = []
    extra_casa: List[str] = []
    for x in percorso:
        if x.strip().startswith("{"):
            continue
        if _is_voce_percorso_terapia(x):
            clean_ter.append({"nome": x})
        else:
            extra_casa.append(x)
    plan["terapie_prescritte"] = clean_ter
    casa = _scrub_lines(lines_from_field(form, "p_casa"))
    for x in extra_casa:
        if x not in casa:
            casa.append(x)
    plan["esercizi_autocura"] = casa
    # Canone Clinica: lista su monitoraggio_followup; legacy stringa su monitoraggio.
    # Scrivere solo la lista su «monitoraggio» veniva ignorata da
    # normalizza_plan_trattamento (_espandi_monitoraggio_legacy) → edit rebounced.
    fu_lines = _scrub_lines(lines_from_field(form, "p_followup"))
    plan["monitoraggio_followup"] = fu_lines
    if fu_lines:
        plan["monitoraggio"] = " · ".join(fu_lines)
    else:
        plan["monitoraggio"] = "da definire con il terapista"
    plan["raccomandazioni_immediate"] = []
    # Come aggiorna_plan_da_caselle_ui: evita re-merge grezzo su persist invariants.
    if any(
        k in form
        for k in (
            "p_followup",
            "p_in_seduta",
            "p_percorso",
            "p_casa",
            "p_consigli",
            "p_accertamenti",
            "sc_piano",
        )
    ):
        plan["_plan_from_ui"] = True

    data["assessment"] = ass
    data["objective"] = obj
    data["plan"] = plan
    if "subjective" not in data and "S" in base:
        data["subjective"] = base.get("S")

    # Lock operatore: evita che update_analisi / sync Step1 riscrivano S e A.
    sub_lock = _as_dict(data.get("subjective"))
    if any(
        k in form
        for k in (
            "s_motivo",
            "s_sintomi",
            "s_remota",
            "s_lateralita",
            "sc_quadro_clinico",
            "a_sintesi",
            "sc_interpretazione",
            "p_followup",
            "p_in_seduta",
            "p_percorso",
            "p_casa",
            "p_consigli",
            "p_accertamenti",
            "sc_piano",
        )
    ):
        if any(
            k in form
            for k in (
                "s_motivo",
                "s_sintomi",
                "s_remota",
                "s_lateralita",
                "sc_quadro_clinico",
                "a_sintesi",
                "sc_interpretazione",
            )
        ):
            sub_lock["sintomi_riferiti_operatore"] = True
            data["subjective"] = sub_lock
            data["_soap_lock_operatore_sintomi"] = True
        data["_smart_report_edited"] = True

    has_rf = "_red_flags" in form or any(str(k).startswith("rf_") for k in form.keys())
    if has_rf:
        data["red_flags"] = parse_red_flags_from_form(form)
        ass2 = _as_dict(data.get("assessment"))
        ass2.pop("red_flags", None)
        data["assessment"] = ass2

    yf = parse_yellow_from_form(form)
    if yf is not None:
        data["yellow_flags_anamnestici"] = yf

    try:
        from core.soap_pipeline_b.polish_referto import polish_soap_after_pipeline_b

        data = polish_soap_after_pipeline_b(data)
    except Exception:
        pass
    try:
        from application.smart.step4_scheda import SMART_SCHEDA_KEY, attach_smart_scheda

        attach_smart_scheda(data, use_llm=False)
        # Conserva il testo digitato nel riassunto (Step 4): altrimenti la vista
        # rilegge _smart_scheda ricostruita e sembra che «Modifica» non funzioni.
        if any(k in form for k in ("sc_quadro_clinico", "sc_interpretazione", "sc_piano")):
            scheda = dict(data.get(SMART_SCHEDA_KEY) or {})
            if "sc_quadro_clinico" in form:
                q = scrub_smart_prose(str(form.get("sc_quadro_clinico") or "").strip())
                if q:
                    scheda["quadro_clinico"] = q
                else:
                    scheda.pop("quadro_clinico", None)
            if "sc_interpretazione" in form:
                interp = scrub_smart_prose(
                    str(form.get("sc_interpretazione") or "").strip()
                )
                if interp:
                    scheda["interpretazione"] = interp
                else:
                    scheda.pop("interpretazione", None)
            if "sc_piano" in form:
                piano = str(form.get("sc_piano") or "").replace("\r\n", "\n").strip()
                if piano:
                    scheda["piano"] = piano
                else:
                    scheda.pop("piano", None)
            scheda["has_content"] = bool(
                scheda.get("quadro_clinico")
                or scheda.get("interpretazione")
                or scheda.get("piano")
                or scheda.get("andamento_sintomi")
                or scheda.get("red_flags")
                or scheda.get("red_flags_items")
            )
            scheda["_operator_edited"] = True
            try:
                from application.smart.soap_pdf import attach_nota_collega_to_scheda

                attach_nota_collega_to_scheda(scheda)
            except Exception:
                pass
            data[SMART_SCHEDA_KEY] = scheda
    except Exception:
        pass
    return data


def _coerce_metric_0_10(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        v = float(str(val).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, round(v, 1)))


def extract_smart_quick_metrics(
    soap: Any,
    *,
    codici_icd: Any = None,
) -> Dict[str, Any]:
    """
    Valori per toolbar uso rapido: PHS + sintesi codici attuali (P1) con VAS.

    ``codici_icd``: fallback dalla colonna analisi quando SOAP non ha
    ``classificazione_icd`` (caso frequente su Smart / browser_grezzo).
    Solo strato P1 in ``qm.codes`` (toolbar / modal VAS); P2/P3 restano
    nell'excursus unificato (traiettoria).
    """
    data = _norm_soap(soap if isinstance(soap, dict) else {})
    ass = _as_dict(data.get("assessment"))
    vas = _coerce_metric_0_10(ass.get("vas_medio"))
    if vas is None:
        vas = _coerce_metric_0_10(ass.get("vas"))
    if vas is None:
        met = _as_dict(ass.get("metriche_codici"))
        vas = _coerce_metric_0_10(met.get("vas_medio_solo_attuali"))
    phs = _coerce_metric_0_10(ass.get("phs"))
    if phs is None:
        phs = _coerce_metric_0_10(ass.get("vah"))

    codes_raw = data.get("classificazione_icd") or ass.get("codici") or data.get("codici")
    if not isinstance(codes_raw, list) or not codes_raw:
        extra = codici_icd
        if isinstance(extra, str) and extra.strip():
            try:
                import json as _json

                extra = _json.loads(extra)
            except Exception:
                extra = []
        if isinstance(extra, list) and extra:
            codes_raw = extra
        else:
            codes_raw = codes_raw if isinstance(codes_raw, list) else []

    pb: Dict[Any, dict] = {}
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        pb = {
            p.get("problema_n"): p
            for p in pc
            if isinstance(p, dict) and p.get("problema_n") is not None
        }

    codes_out: List[Dict[str, Any]] = []
    try:
        from core.metriche_vas_scc import TIPO_ATTUALE, classifica_tipo_codice
    except Exception:
        classifica_tipo_codice = None  # type: ignore
        TIPO_ATTUALE = "attuale"

    try:
        from application.smart.codes_trajectory import strato_p1_p2
    except Exception:
        strato_p1_p2 = None  # type: ignore

    for i, c in enumerate(codes_raw):
        if not isinstance(c, dict):
            continue
        amb_ui = str(c.get("ambito_ui") or "").strip().lower()
        fonte = str(c.get("fonte_codifica") or "").strip().lower()
        if amb_ui in ("p3_valutazione_o", "valutazione_o"):
            continue
        if fonte in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
            continue

        strato = None
        if strato_p1_p2 is not None:
            try:
                strato = strato_p1_p2(c, pb)
            except Exception:
                strato = None

        tipo_attuale = False
        if classifica_tipo_codice is not None:
            try:
                tipo_attuale = classifica_tipo_codice(c) == TIPO_ATTUALE
            except Exception:
                tipo_attuale = False
        if not tipo_attuale:
            tipo_attuale = str(c.get("tipo") or "").strip().lower() in (
                "attuale",
                "sintomo",
                "acuto",
                "corrente",
            )

        # Attuali: P1 oppure tipo=attuale (anche se ambit etichetta P2 per «cronica» in label)
        if not (strato == "P1" or tipo_attuale):
            continue

        code = str(
            c.get("codice")
            or c.get("codice_icd11")
            or c.get("codice_icd")
            or c.get("codice_icf")
            or ""
        ).strip()
        lab = str(
            c.get("condizione")
            or c.get("descrizione")
            or c.get("label")
            or c.get("nome")
            or code
            or ""
        ).strip()
        lab = " ".join(lab.split())
        if not lab and not code:
            if c.get("vas_condizione") in (None, "") and c.get("vas") in (None, ""):
                continue
            lab = "Condizione"
        if not lab:
            lab = "Condizione"
        if len(lab) > 42:
            lab = lab[:40] + "…"
        if not code:
            # Senza codice formale: anteprima condizione in colonna Codice
            short = lab if lab and lab != "Condizione" else ""
            code = (short[:18] + "…") if len(short) > 18 else (short or "—")
        cv = _coerce_metric_0_10(c.get("vas_condizione") or c.get("vas"))
        codes_out.append(
            {
                "idx": i,
                "codice": code,
                "label": lab,
                "vas": cv,
                "vas_label": f"{cv:g}" if cv is not None else "—",
                "strato": "P1",
            }
        )
        if len(codes_out) >= 8:
            break

    # Badge «Red flags (N)»: solo segnali ancora attivi (esclude rifiutati).
    rf_n = len(extract_red_flags_list(data, include_rifiutati=False))
    return {
        "vas": vas,
        "phs": phs,
        "vas_label": f"{vas:g}" if vas is not None else "—",
        "phs_label": f"{phs:g}" if phs is not None else "—",
        "codes": codes_out,
        "codes_count": len(codes_out),
        "rf_count": rf_n,
        "trajectory": [],
        "trajectory_has": False,
        "trajectory_n_p1": 0,
        "trajectory_n_p2": 0,
        "trajectory_n_ricorrenti": 0,
    }


def _resolve_codes_list_for_quick(
    data: Dict[str, Any],
    ass: Dict[str, Any],
    *,
    codes_fallback: Any = None,
) -> List[Any]:
    """SOAP classificazione → assessment.codici → colonna ``codici_icd`` (Clinica)."""
    codes = data.get("classificazione_icd")
    if isinstance(codes, list) and codes:
        return list(codes)
    codes = ass.get("codici") if isinstance(ass.get("codici"), list) else None
    if isinstance(codes, list) and codes:
        return list(codes)
    codes = data.get("codici") if isinstance(data.get("codici"), list) else None
    if isinstance(codes, list) and codes:
        return list(codes)
    fb = codes_fallback
    if isinstance(fb, str) and fb.strip():
        try:
            fb = json.loads(fb)
        except Exception:
            fb = []
    if isinstance(fb, list) and fb:
        return [copy.deepcopy(c) if isinstance(c, dict) else c for c in fb]
    return list(codes) if isinstance(codes, list) else []


def apply_vas_patches_to_codes(
    codes: Any,
    form: Mapping[str, Any],
) -> Tuple[List[Any], bool]:
    """
    Applica ``qe_cod_vas_{idx}`` e ``qe_traj_vas_{stem}`` su una lista codici.
    Stesso campo Clinica: ``vas_condizione``.
    """
    if not isinstance(codes, list):
        codes = []
    else:
        codes = [copy.deepcopy(c) if isinstance(c, dict) else c for c in codes]
    touched = False
    stem_fn = None
    try:
        from application.smart.codes_trajectory import _stem as stem_fn
    except Exception:
        stem_fn = None

    for k, v in (form or {}).items():
        sk = str(k)
        if sk.startswith("qe_cod_vas_"):
            try:
                idx = int(sk.replace("qe_cod_vas_", "", 1))
            except ValueError:
                continue
            if idx < 0 or idx >= len(codes) or not isinstance(codes[idx], dict):
                continue
            vas_c = _coerce_metric_0_10(v)
            if vas_c is None and str(v or "").strip() == "":
                codes[idx].pop("vas_condizione", None)
                codes[idx].pop("vas", None)
            elif vas_c is not None:
                codes[idx]["vas_condizione"] = vas_c
            touched = True
            continue
        if sk.startswith("qe_traj_vas_") and stem_fn is not None:
            stem = sk.replace("qe_traj_vas_", "", 1).strip()
            if not stem:
                continue
            vas_c = _coerce_metric_0_10(v)
            for c in codes:
                if not isinstance(c, dict):
                    continue
                if stem_fn(c) != stem:
                    continue
                if vas_c is None and str(v or "").strip() == "":
                    c.pop("vas_condizione", None)
                    c.pop("vas", None)
                elif vas_c is not None:
                    c["vas_condizione"] = vas_c
                touched = True
                break
    return codes, touched


def apply_quick_edit_to_soap(
    soap: Any,
    form: Mapping[str, Any],
    *,
    codes_fallback: Any = None,
) -> Dict[str, Any]:
    """
    Patch leggero: solo VAS / PHS / VAS per codice / red flags.
    Non svuota S/A/O/P (a differenza del form Modifica completo).

    ``codes_fallback``: lista ``codici_icd`` della colonna analisi (stesso store
    della pagina Codici Clinica) quando SOAP non ha ancora classificazione_icd.
    """
    if isinstance(soap, str):
        try:
            soap = json.loads(soap)
        except Exception:
            soap = {}
    base = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    data = _norm_soap(base)
    form = dict(form or {})
    mode = str(form.get("quick_edit") or "").strip().lower()
    ass = _as_dict(data.get("assessment"))

    if mode in ("metrics", "vas_phs", "1", "vas", "phs") or "qe_vas" in form or "qe_phs" in form:
        if "qe_vas" in form:
            vas = _coerce_metric_0_10(form.get("qe_vas"))
            if vas is not None:
                ass["vas_medio"] = vas
            elif str(form.get("qe_vas") or "").strip() == "":
                ass.pop("vas_medio", None)
        if "qe_phs" in form:
            phs = _coerce_metric_0_10(form.get("qe_phs"))
            if phs is not None:
                try:
                    from core.phs_seduta import scrivi_phs_in_assessment

                    scrivi_phs_in_assessment(
                        ass, float(phs), fonte="terapeuta_smart_quick"
                    )
                except Exception:
                    ass["phs"] = phs
                    ass["vah"] = phs
            elif str(form.get("qe_phs") or "").strip() == "":
                ass.pop("phs", None)
                ass.pop("vah", None)

    has_cod_vas = any(
        str(k).startswith("qe_cod_vas_") or str(k).startswith("qe_traj_vas_")
        for k in form.keys()
    )
    if mode in ("codici", "codes", "traj", "trajectory") or has_cod_vas:
        codes = _resolve_codes_list_for_quick(
            data, ass, codes_fallback=codes_fallback
        )
        codes, touched = apply_vas_patches_to_codes(codes, form)
        if touched:
            data["classificazione_icd"] = codes
            ass["codici"] = codes
            try:
                from core.metriche_vas_scc import arricchisci_assessment_metriche

                data["assessment"] = ass
                arricchisci_assessment_metriche(data, codes, ricalcola_scc=False)
                ass = _as_dict(data.get("assessment"))
            except Exception:
                vm = _coerce_metric_0_10(ass.get("vas_medio"))
                # fallback: media semplice dei valorizzati
                vals = [
                    _coerce_metric_0_10(c.get("vas_condizione") or c.get("vas"))
                    for c in codes
                    if isinstance(c, dict)
                ]
                vals = [x for x in vals if x is not None]
                if vals:
                    ass["vas_medio"] = round(sum(vals) / len(vals), 1)
                elif vm is None:
                    pass
            # Esponi la lista patchata per sync colonna Clinica
            data["_quick_codici_icd"] = codes

    has_rf = mode == "rf" or "_red_flags" in form or any(
        str(k).startswith("rf_") for k in form.keys()
    )
    if has_rf:
        data["red_flags"] = parse_red_flags_from_form(form)
        ass.pop("red_flags", None)

    data["assessment"] = ass
    data["_smart_report_edited"] = True

    try:
        from application.smart.step4_scheda import (
            SMART_SCHEDA_KEY,
            attach_smart_scheda,
            build_andamento_sintomi_deterministic,
            build_sintomi_snapshot_for_step4,
            dedupe_presentazione_prose,
        )

        # Conserva testo operatore su quadro/interp/piano; aggiorna andamento (VAS fuori prosa).
        prev = dict(data.get(SMART_SCHEDA_KEY) or {})
        attach_smart_scheda(data, use_llm=False)
        scheda = dict(data.get(SMART_SCHEDA_KEY) or {})
        for key in ("quadro_clinico", "interpretazione", "piano"):
            if prev.get("_operator_edited") and prev.get(key):
                scheda[key] = prev[key]
        snap = build_sintomi_snapshot_for_step4(data)
        andamento = dedupe_presentazione_prose(
            build_andamento_sintomi_deterministic(snap, None)
        )
        if andamento:
            scheda["andamento_sintomi"] = andamento
        if prev.get("_operator_edited"):
            scheda["_operator_edited"] = True
        scheda["has_content"] = bool(
            scheda.get("quadro_clinico")
            or scheda.get("interpretazione")
            or scheda.get("piano")
            or scheda.get("andamento_sintomi")
            or scheda.get("red_flags")
            or scheda.get("red_flags_items")
        )
        try:
            from application.smart.soap_pdf import attach_nota_collega_to_scheda

            attach_nota_collega_to_scheda(scheda)
        except Exception:
            pass
        data[SMART_SCHEDA_KEY] = scheda
    except Exception:
        pass
    return data


def learn_from_smart_report_edit(
    *,
    db: Any,
    user: Mapping[str, Any],
    old_soap: Any,
    new_soap: Any,
) -> int:
    """Registra apprendimenti da correzioni Smart (flag + anamnesi)."""
    n = 0
    try:
        from features.evolutive_analysis import EvolutiveAnalysis
    except Exception:
        return 0
    try:
        ea = EvolutiveAnalysis(db)
    except Exception:
        return 0
    uid = None
    if isinstance(user, Mapping):
        uid = user.get("id") or user.get("user_id")

    old_rf = extract_red_flags_list(old_soap, include_rifiutati=True)
    new_rf = extract_red_flags_list(new_soap, include_rifiutati=True)

    def _fp(e: Mapping[str, Any]) -> str:
        return (
            f"{str(e.get('categoria') or '').lower().strip()}|"
            f"{str(e.get('keyword') or '').lower().strip()}"
        )

    old_map = {_fp(e): e for e in old_rf if _fp(e) != "|"}
    new_map = {_fp(e): e for e in new_rf if _fp(e) != "|"}

    for fp, neu in new_map.items():
        old = old_map.get(fp)
        if old is None:
            try:
                ea.apprendi_da_feedback(
                    testo_originale="(nessun red flag)",
                    correzione=json.dumps(neu, ensure_ascii=False),
                    tipo_contenuto="analisi_soap",
                    user_id=uid,
                    contesto="SOAP_red_flags_smart_add",
                )
                n += 1
            except Exception:
                pass
            continue
        if _rf_norm_stato(old.get("stato_suggerimento")) != _rf_norm_stato(
            neu.get("stato_suggerimento")
        ) or str(old.get("keyword")) != str(neu.get("keyword")):
            try:
                ea.apprendi_da_feedback(
                    testo_originale=json.dumps(old, ensure_ascii=False),
                    correzione=json.dumps(neu, ensure_ascii=False),
                    tipo_contenuto="analisi_soap",
                    user_id=uid,
                    contesto="SOAP_red_flags_smart",
                )
                n += 1
            except Exception:
                pass

    for fp, old in old_map.items():
        if fp not in new_map:
            try:
                ea.apprendi_da_feedback(
                    testo_originale=json.dumps(old, ensure_ascii=False),
                    correzione="(red flag rimosso / svuotato in Smart)",
                    tipo_contenuto="analisi_soap",
                    user_id=uid,
                    contesto="SOAP_red_flags_smart_remove",
                )
                n += 1
            except Exception:
                pass

    old_sub = _as_dict(_norm_soap(old_soap).get("subjective")) if old_soap else {}
    new_sub = _as_dict(_norm_soap(new_soap).get("subjective")) if new_soap else {}
    for key, ctx in (
        ("descrizione_sintomi", "SOAP_S_sintomi_smart"),
        ("storia_clinica", "SOAP_S_remota_smart"),
        ("motivo_consulto", "SOAP_S_motivo_smart"),
    ):
        o = str(old_sub.get(key) or "").strip()
        neu = str(new_sub.get(key) or "").strip()
        if o != neu and (o or neu):
            try:
                ea.apprendi_da_feedback(
                    testo_originale=o or "(vuoto)",
                    correzione=neu or "(svuotato)",
                    tipo_contenuto="analisi_soap",
                    user_id=uid,
                    contesto=ctx,
                )
                n += 1
            except Exception:
                pass

    return n
