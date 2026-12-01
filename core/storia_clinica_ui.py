# -*- coding: utf-8 -*-
"""
Split/merge di ``subjective.storia_clinica`` per l'editor S (3 blocchi baseline).

Rimuove la necessità di campi separati ``medicazioni_attuali`` e ``interventi_chirurgici``
in UI: farmaci → comorbidità; interventi → anamnesi remota (+ sync silenzioso per P2).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

LABEL_ANAMNESI = "Anamnesi patologica remota (baseline)"
LABEL_COMORB = "Comorbidità e terapia cronica"
LABEL_ESAMI = "Esami/referti in anamnesi"
LABEL_EVOLUZIONE = "Evoluzione rispetto seduta precedente"
LABEL_ITER = "Altri Sintomi"
# Alias legacy (cartelle già salvate)
LABEL_ITER_LEGACY = "Storia recente del problema / iter già svolto"

_BLOCCHI_ORDINE = (
    ("anamnesi_remota", LABEL_ANAMNESI),
    ("comorbidita", LABEL_COMORB),
    ("esami", LABEL_ESAMI),
)

_BLOCCHI_VISTA_ORDINE = (
    ("iter", LABEL_ITER),
    ("evoluzione", LABEL_EVOLUZIONE),
    *_BLOCCHI_ORDINE,
)

_RX_EVO_STORIA = re.compile(
    r"(?is)(?:^|\n)\s*(?:###\s*)?Evoluzione\s+rispetto\s+seduta\s+precedente\s*:?\s*"
)
_RX_ITER_STORIA = re.compile(
    r"(?is)(?:^|\n)\s*(?:###\s*)?"
    r"(?:Altri\s+Sintomi|"
    r"Storia\s+recente\s+del\s+problema[^\n]*|"
    r"Accertamenti\s+e\s+percorsi\s+pregressi)\s*:?\s*"
)
_RX_NEXT_BLOCCO_STORIA = re.compile(
    r"(?is)\n\s*(?:###\s*)?"
    r"(?:Anamnesi\s+patologica|Comorbidit|Esami[/\s]*referti|Evoluzione\s+rispetto|"
    r"Motivazioni|Altri\s+Sintomi|Storia\s+recente|Accertamenti)"
)


def _estrai_evoluzione_da_storia(storia: str) -> Tuple[str, str]:
    return _estrai_e_rimuovi_blocco(storia, _RX_EVO_STORIA)


def _estrai_e_rimuovi_blocco(storia: str, header_rx: re.Pattern) -> Tuple[str, str]:
    """Estrae il corpo di una sezione Copia/markdown e lo rimuove dal testo residuo."""
    raw = (storia or "").replace("\r\n", "\n").strip()
    m = header_rx.search(raw)
    if not m:
        return raw, ""
    tail = raw[m.end() :]
    nxt = _RX_NEXT_BLOCCO_STORIA.search(tail)
    body = (tail[: nxt.start()] if nxt else tail).strip()
    residuo = (raw[: m.start()] + (tail[nxt.start() :] if nxt else "")).strip()
    residuo = re.sub(r"\n{3,}", "\n\n", residuo)
    if not body:
        return residuo, ""
    return residuo, _lines_to_edit_text(_edit_text_to_lines(body))


def _estrai_iter_da_storia(storia: str) -> Tuple[str, str]:
    return _estrai_e_rimuovi_blocco(storia, _RX_ITER_STORIA)


def _estrai_blocchi_longitudinali(storia: str) -> Tuple[str, str, str]:
    """Separa evoluzione e iter dal corpo baseline (anamnesi/comorbidità/esami)."""
    corpo, evoluzione = _estrai_evoluzione_da_storia(storia or "")
    corpo, iter_txt = _estrai_iter_da_storia(corpo)
    return corpo.strip(), evoluzione, iter_txt


def _lines_to_edit_text(lines: List[str]) -> str:
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        if re.match(r"^[-*•]\s+", s):
            out.append(s)
        else:
            out.append(f"- {s}")
    return "\n".join(out)


def _edit_text_to_lines(text: str) -> List[str]:
    from core.copia_anamnesi_normalize import _lines_from_blob

    return _lines_from_blob(text or "")


def _dedupe_append(existing: List[str], extra: List[str]) -> List[str]:
    try:
        from core.anamnesi_step1_align import _gia_coperta_in_anamnesi

        out = list(existing)
        for x in extra:
            s = str(x or "").strip().lstrip("-•* ").strip()
            if not s:
                continue
            if _gia_coperta_in_anamnesi(s, out):
                continue
            out.append(s)
        return out
    except Exception:
        pass
    seen = {re.sub(r"\s+", " ", x.strip().lower())[:120] for x in existing if x.strip()}
    out = list(existing)
    for x in extra:
        s = str(x or "").strip().lstrip("-•* ").strip()
        if not s:
            continue
        k = re.sub(r"\s+", " ", s.lower())[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


def _legacy_medicazioni_lines(subjective: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(subjective, dict):
        return []
    raw = subjective.get("medicazioni_attuali")
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return [x.strip() for x in re.split(r"[\n;]+", raw) if x.strip()]
    return []


def _legacy_interventi_lines(subjective: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(subjective, dict):
        return []
    raw = subjective.get("interventi_chirurgici")
    if isinstance(raw, list):
        return [str(x).strip().lstrip("-•* ").strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return [
            x.strip().lstrip("-•* ").strip()
            for x in re.split(r"[\n;]+", raw)
            if x.strip()
        ]
    return []


def _motivazioni_percorso_testo(storia: str) -> str:
    try:
        from core.seduta_percorso_clinico import (
            estrai_motivazioni_da_storia,
            sezione_storia_motivazioni_percorso,
        )

        bullets = estrai_motivazioni_da_storia(storia or "")
        return sezione_storia_motivazioni_percorso(bullets) if bullets else ""
    except Exception:
        return ""


def split_storia_clinica_per_ui(
    storia: str,
    *,
    subjective: Optional[Dict[str, Any]] = None,
    preserva_voci_curate: bool = True,
) -> Dict[str, str]:
    """
    Divide ``storia_clinica`` in tre text_area (+ archivio motivi percorso preservato).
    Integra eventuali campi legacy ``medicazioni_attuali`` / ``interventi_chirurgici``.

    ``preserva_voci_curate`` (default ``True``): ``storia_clinica`` è già l'output
    curato della pipeline (incl. anamnesi digitata nel profilo paziente), quindi
    vista/editor/PDF non devono riapplicarci il filtro «ancora clinica» pensato
    per il testo estratto: una voce come «Appendicectomia nel 2015» spariva dal
    box pur essendo presente in S.
    """
    from core.storia_clinica_baseline import _parse_sezioni_storia

    storia_base, evoluzione, iter_txt = _estrai_blocchi_longitudinali(storia or "")
    motivazioni_raw = _motivazioni_percorso_testo(storia or "")
    sez = _parse_sezioni_storia(
        storia_base or "", preserva_voci_curate=preserva_voci_curate
    )

    anam = list(sez.get("anamnesi_remota") or [])
    comorb = list(sez.get("comorbidita") or [])
    esami = list(sez.get("esami") or [])

    try:
        from core.storia_clinica_format import _promuovi_voci_cliniche_da_comorb_ad_anam

        anam, comorb = _promuovi_voci_cliniche_da_comorb_ad_anam(anam, comorb)
    except Exception:
        pass

    comorb = _dedupe_append(comorb, _legacy_medicazioni_lines(subjective))
    anam = _dedupe_append(anam, _legacy_interventi_lines(subjective))
    try:
        from core.storia_clinica_format import (
            format_motivazioni_percorso_bullets,
            format_storia_clinica_parsed,
        )

        # Dopo ripopola canone (WHO) o lock operatore: non espandere/accoppiare bullet.
        _preserve = False
        if isinstance(subjective, dict) and subjective.get("storia_clinica_operatore"):
            _preserve = True
        elif sum(1 for x in (anam + comorb) if "[who:" in str(x).lower()) >= 2:
            _preserve = True
        fmt = format_storia_clinica_parsed(
            {
                "anamnesi_remota": anam,
                "comorbidita": comorb,
                "esami": esami,
            },
            preserve_order=_preserve,
            preserva_voci_curate=preserva_voci_curate,
        )
        anam = fmt.get("anamnesi_remota") or []
        comorb = fmt.get("comorbidita") or []
        esami = fmt.get("esami") or []
        if motivazioni_raw:
            from core.seduta_percorso_clinico import (
                estrai_motivazioni_da_storia,
                sezione_storia_motivazioni_percorso,
            )

            mot_lines = estrai_motivazioni_da_storia(storia or "")
            if mot_lines:
                motivazioni_raw = sezione_storia_motivazioni_percorso(
                    format_motivazioni_percorso_bullets(mot_lines)
                )
    except Exception:
        pass

    # Display/edit: atomizza mash monolinea in bullet (stesso canone APR, no invent)
    try:
        from core.memoria_anamnestica_paziente import format_bullet_body_anamnesi

        anam_txt = format_bullet_body_anamnesi(_lines_to_edit_text(anam))
        comorb_txt = format_bullet_body_anamnesi(_lines_to_edit_text(comorb))
        esami_txt = format_bullet_body_anamnesi(_lines_to_edit_text(esami))
    except Exception:
        anam_txt = _lines_to_edit_text(anam)
        comorb_txt = _lines_to_edit_text(comorb)
        esami_txt = _lines_to_edit_text(esami)

    return {
        "evoluzione": evoluzione,
        "anamnesi_remota": anam_txt,
        "comorbidita": comorb_txt,
        "esami": esami_txt,
        "iter": iter_txt,
        "motivazioni_percorso": motivazioni_raw,
    }


def compone_storia_clinica_da_blocchi_ui(
    anamnesi_remota: str,
    comorbidita: str,
    esami: str,
    *,
    evoluzione: str = "",
    iter_problema: str = "",
    motivazioni_percorso: str = "",
    preserva_voci_curate: bool = True,
) -> str:
    """Ricompone ``storia_clinica`` strutturata (S-STRUCT-01) + archivio motivi in coda.

    ``preserva_voci_curate`` (default ``True``): i blocchi arrivano dall'editor S
    dell'operatore, quindi «Salva» non deve perdere voci corte o senza «ancora
    clinica» da corpus (es. anamnesi digitata nel profilo paziente).
    """
    from core.copia_anamnesi_normalize import rebuild_storia_clinica_soap
    from core.seduta_percorso_clinico import (
        estrai_motivazioni_da_storia,
        inserisci_sezione_motivazioni,
        sezione_storia_motivazioni_percorso,
    )
    from core.step1_soap_bozza_evolutiva import _inject_iter_dopo_anamnesi

    evo_block = ""
    evo_lines = _edit_text_to_lines(evoluzione)
    if evo_lines:
        evo_block = (
            "Evoluzione rispetto seduta precedente:\n"
            + "\n".join(f"- {x}" for x in evo_lines)
        )

    # preserve_order: Salva S non deve collassare il canone voce+[WHO:]
    # dopo «Ripopola anamnesi da Codici» (naso↔omero, HTN↔cardioaspirina).
    body = rebuild_storia_clinica_soap(
        {
            "anamnesi_remota": _edit_text_to_lines(anamnesi_remota),
            "comorbidita": _edit_text_to_lines(comorbidita),
            "esami": _edit_text_to_lines(esami),
        },
        evoluzione=evo_block,
        preserve_anamnesi_order=True,
        preserva_voci_curate=preserva_voci_curate,
    )

    iter_lines = _edit_text_to_lines(iter_problema)
    if iter_lines:
        iter_block = (
            f"{LABEL_ITER}:\n"
            + "\n".join(f"- {x}" for x in iter_lines)
        )
        body = _inject_iter_dopo_anamnesi(body, iter_block)
    motivazioni_fmt = motivazioni_percorso or ""
    try:
        from core.storia_clinica_format import format_motivazioni_percorso_bullets

        mot_lines = estrai_motivazioni_da_storia(motivazioni_percorso or "")
        if not mot_lines and motivazioni_percorso.strip():
            mot_lines = _edit_text_to_lines(motivazioni_percorso)
        if mot_lines:
            motivazioni_fmt = sezione_storia_motivazioni_percorso(
                format_motivazioni_percorso_bullets(mot_lines)
            )
    except Exception:
        pass
    return inserisci_sezione_motivazioni(body, motivazioni_fmt).strip()


def _interventi_da_testo_anamnesi(anamnesi_remota: str, storia_composta: str) -> List[str]:
    try:
        from core.interventi_chirurgici_estrazione import estrai_interventi_chirurgici
    except Exception:
        return []
    blob = "\n".join(x for x in (anamnesi_remota, storia_composta) if x.strip())
    out: List[str] = []
    seen: set[str] = set()
    for item in estrai_interventi_chirurgici(blob):
        frase = str(item.get("frase") or "").strip()
        if not frase:
            continue
        k = frase.lower()[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(frase)
    for line in _edit_text_to_lines(anamnesi_remota):
        if re.search(r"(?i)\b(intervent|operat|chirurg|artroplast|protesi|meniscectom)\b", line):
            k = line.lower()[:120]
            if k not in seen:
                seen.add(k)
                out.append(line)
    return out


def _coalesce_blocco_ui(nuovo: str, precedente: str) -> str:
    """Se il widget è vuoto ma il blocco precedente aveva testo, non wipeare la sezione."""
    if str(nuovo or "").strip():
        return str(nuovo)
    return str(precedente or "")


def _blocchi_ui_anti_wipe(
    subjective: Optional[Dict[str, Any]],
    anamnesi_remota: str,
    comorbidita: str,
    esami: str,
    *,
    evoluzione: str = "",
    iter_problema: str = "",
    motivazioni_percorso: str = "",
) -> Dict[str, str]:
    """
    Prima del compose: se un text_area arriva vuoto (stale Streamlit / non toccato)
    ma ``storia_clinica`` precedente aveva quella sezione, riusa il precedente.

    Evita che un edit sul solo box Anamnesi azzeri Altri Sintomi / Esami / Evoluzione
    (o viceversa), tipico dopo quarantena legacy writers spenti.
    """
    old_raw = ""
    if isinstance(subjective, dict):
        old_raw = str(subjective.get("storia_clinica") or "").strip()
    old: Dict[str, str] = {}
    if old_raw:
        try:
            old = split_storia_clinica_per_ui(old_raw, subjective=subjective)
        except Exception:
            old = {}

    anam_n = str(anamnesi_remota or "").strip()
    comorb_n = str(comorbidita or "").strip()
    if not anam_n and not comorb_n:
        anam_n = str(old.get("anamnesi_remota") or "")
        comorb_n = str(old.get("comorbidita") or "")

    return {
        "anamnesi_remota": anam_n,
        "comorbidita": comorb_n,
        "esami": _coalesce_blocco_ui(esami, old.get("esami", "")),
        "evoluzione": _coalesce_blocco_ui(evoluzione, old.get("evoluzione", "")),
        "iter_problema": _coalesce_blocco_ui(iter_problema, old.get("iter", "")),
        "motivazioni_percorso": _coalesce_blocco_ui(
            motivazioni_percorso, old.get("motivazioni_percorso", "")
        ),
    }


def _normalizza_blocco_bullet_ui(text: str) -> str:
    """Ingresso box/salva: mash → ``- evento`` per riga; newline esistenti preservate."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    try:
        from core.memoria_anamnestica_paziente import format_bullet_body_anamnesi

        return format_bullet_body_anamnesi(raw)
    except Exception:
        return _lines_to_edit_text(_edit_text_to_lines(raw))


def subjective_storia_da_salvataggio_ui(
    subjective: Dict[str, Any],
    anamnesi_remota: str,
    comorbidita: str,
    esami: str,
    *,
    evoluzione: str = "",
    iter_problema: str = "",
    motivazioni_percorso: str = "",
) -> Dict[str, Any]:
    """
    Aggiorna il dict subjective dopo salvataggio editor a blocchi:
    compone storia, rimuove campi legacy ridondanti, mantiene sync interventi per P2.

    Anti-wipe: sezioni non toccate (widget vuoto) restano dal ``storia_clinica``
    precedente; se il compose collassa a stub/vuoto ma c'era contenuto, si conserva
    la storia precedente (niente ripopola P2 legacy).

    Layout: normalizza i blocchi anamnesi/comorb a ``- evento`` per riga prima del
    compose, così un mash monolinea (Gemini / whitespace collapse) non viene
    ripersistito come paragrafo unico.
    """
    sub = dict(subjective or {})
    sub.pop("quadro_soggettivo", None)
    old_storia = str(sub.get("storia_clinica") or "").strip()
    merged = _blocchi_ui_anti_wipe(
        sub,
        anamnesi_remota,
        comorbidita,
        esami,
        evoluzione=evoluzione,
        iter_problema=iter_problema,
        motivazioni_percorso=motivazioni_percorso,
    )
    merged["anamnesi_remota"] = _normalizza_blocco_bullet_ui(merged["anamnesi_remota"])
    merged["comorbidita"] = _normalizza_blocco_bullet_ui(merged["comorbidita"])
    merged["esami"] = _normalizza_blocco_bullet_ui(merged["esami"])
    merged["evoluzione"] = _normalizza_blocco_bullet_ui(merged["evoluzione"])
    merged["iter_problema"] = _normalizza_blocco_bullet_ui(merged["iter_problema"])
    storia = compone_storia_clinica_da_blocchi_ui(
        merged["anamnesi_remota"],
        merged["comorbidita"],
        merged["esami"],
        evoluzione=merged["evoluzione"],
        iter_problema=merged["iter_problema"],
        motivazioni_percorso=merged["motivazioni_percorso"],
    )
    try:
        from core.storia_clinica_da_codici_apr import storia_clinica_senza_contenuto

        if storia_clinica_senza_contenuto(storia):
            if old_storia and not storia_clinica_senza_contenuto(old_storia):
                # Anti-wipe: ripristina precedente ma normalizza layout bullet
                storia = _normalizza_storia_clinica_layout_bullet(old_storia)
            else:
                storia = ""
    except Exception:
        if str(storia or "").strip() in ("###", "##", "#"):
            storia = old_storia if old_storia else ""
    storia = _normalizza_storia_clinica_layout_bullet(storia or "")
    sub["storia_clinica"] = storia.strip() or None
    sub["medicazioni_attuali"] = None
    interventi = _interventi_da_testo_anamnesi(merged["anamnesi_remota"], storia or "")
    sub["interventi_chirurgici"] = interventi if interventi else None
    return sub


def _normalizza_storia_clinica_layout_bullet(storia: str) -> str:
    """Se ``storia_clinica`` è mash monolinea, ricompone a bullet senza inventare fatti."""
    raw = str(storia or "").replace("\r\n", "\n").strip()
    if not raw:
        return ""
    # Già multilinea con almeno 2 bullet: lascia (round-trip stabile)
    if raw.count("\n-") >= 1 or raw.count("\n- ") >= 1:
        return raw
    # Header + corpo senza newline tra eventi
    try:
        parts = split_storia_clinica_per_ui(raw)
        anam = _normalizza_blocco_bullet_ui(parts.get("anamnesi_remota") or "")
        comorb = _normalizza_blocco_bullet_ui(parts.get("comorbidita") or "")
        esami = _normalizza_blocco_bullet_ui(parts.get("esami") or "")
        # Se split non ha trovato sezioni, atomizza tutto il corpo
        if not anam.strip() and not comorb.strip():
            try:
                from core.memoria_anamnestica_paziente import format_bullet_body_anamnesi

                body = format_bullet_body_anamnesi(raw)
                if body.count("\n") >= 1 or body.strip().startswith("-"):
                    return compone_storia_clinica_da_blocchi_ui(body, "", esami)
            except Exception:
                pass
            return raw
        return compone_storia_clinica_da_blocchi_ui(
            anam,
            comorb,
            esami,
            evoluzione=parts.get("evoluzione") or "",
            iter_problema=parts.get("iter") or "",
            motivazioni_percorso=parts.get("motivazioni_percorso") or "",
        )
    except Exception:
        return raw


RIpara_STORIA_UI_VERSION = "20260703a"


def _norm_storia_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower().strip())[:400]


def ripara_subjective_storia_per_ui(
    subjective: Optional[Dict[str, Any]],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    master: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Tuple[Dict[str, Any], Dict[str, str], bool]:
    """
    Ripara blocchi anamnesi/comorbidità (tiroidectomia, duplicati farmaci) e ricompone ``storia_clinica``.

    Con ``step1_parsed`` / ``master`` reintegra interventi da Step 1/CMR e conferme lateralità.
    Ritorna ``(subjective, blocchi_ui, changed)``.
    """
    sub = dict(subjective or {}) if isinstance(subjective, dict) else {}
    old = str(sub.get("storia_clinica") or "").strip()
    if not old and db and paziente_id:
        try:
            from core.storia_clinica_baseline import (
                arricchisci_storia_baseline_longitudinale,
                load_previous_soap_context,
            )

            prev_sc = str(
                load_previous_soap_context(
                    db, str(paziente_id), colloquio_id_escluso=colloquio_id
                ).get("storia")
                or ""
            ).strip()
            rebuilt = arricchisci_storia_baseline_longitudinale(
                "",
                prev_storia=prev_sc,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
                db=db,
                paziente_id=paziente_id,
            ).strip()
            if rebuilt:
                old = rebuilt
                sub["storia_clinica"] = rebuilt
        except Exception:
            pass
    if not old and not step1_parsed and not master:
        return sub, {}, False

    sub_work = dict(sub)
    sub_work["medicazioni_attuali"] = None
    blocchi = split_storia_clinica_per_ui(old or "", subjective=sub_work)

    anam_lines = _edit_text_to_lines(blocchi.get("anamnesi_remota", ""))
    try:
        from core.anamnesi_step1_align import (
            integra_conferme_lateralita_in_anamnesi,
            integra_linee_anamnesi_patologica_da_step1,
        )

        if isinstance(step1_parsed, dict):
            anam_lines = integra_linee_anamnesi_patologica_da_step1(
                anam_lines, step1_parsed
            )
        anam_lines = integra_conferme_lateralita_in_anamnesi(
            anam_lines,
            master=master,
            step1_parsed=step1_parsed,
        )
        if anam_lines:
            blocchi["anamnesi_remota"] = _lines_to_edit_text(anam_lines)
    except Exception:
        pass

    new_storia = compone_storia_clinica_da_blocchi_ui(
        blocchi.get("anamnesi_remota", ""),
        blocchi.get("comorbidita", ""),
        blocchi.get("esami", ""),
        evoluzione=blocchi.get("evoluzione", ""),
        iter_problema=blocchi.get("iter", ""),
        motivazioni_percorso=blocchi.get("motivazioni_percorso", ""),
    ).strip()

    changed = bool(new_storia) and _norm_storia_key(new_storia) != _norm_storia_key(old)
    if sub.get("medicazioni_attuali") not in (None, "", []):
        changed = True

    if changed and new_storia:
        sub_work["storia_clinica"] = new_storia
    else:
        sub_work = dict(sub)
        if sub.get("medicazioni_attuali") not in (None, "", []):
            sub_work["medicazioni_attuali"] = None

    sub_work["medicazioni_attuali"] = None
    return sub_work, blocchi, changed


def sync_storia_tile_widget_state(
    analisi_id: Any,
    blocchi: Dict[str, str],
    *,
    force: bool = False,
) -> None:
    """Allinea i text_area Streamlit S ai blocchi riparati (altrimenti restano valori stale)."""
    try:
        import streamlit as st
    except Exception:
        return
    if not analisi_id or not isinstance(blocchi, dict):
        return
    stamp = RIpara_STORIA_UI_VERSION + ":" + "|".join(
        _norm_storia_key(blocchi.get(k) or "")
        for k in ("anamnesi_remota", "comorbidita", "esami", "evoluzione", "iter")
    )
    stamp_key = f"_storia_ui_repair_{analisi_id}"
    if not force and st.session_state.get(stamp_key) == stamp:
        return
    for field, widget_key in (
        ("anamnesi_remota", f"tile_s_storia_{analisi_id}"),
        ("comorbidita", f"tile_s_comorb_{analisi_id}"),
        ("esami", f"tile_s_esami_{analisi_id}"),
        ("evoluzione", f"tile_s_evol_{analisi_id}"),
        ("iter", f"tile_s_iter_{analisi_id}"),
    ):
        st.session_state[widget_key] = blocchi.get(field) or ""
    # Box unico anamnesi+comorbidità (editor mattonella S)
    try:
        from core.memoria_anamnestica_paziente import compone_box_anamnesi_comorbidita

        st.session_state[f"tile_s_anam_comorb_{analisi_id}"] = (
            compone_box_anamnesi_comorbidita(
                {
                    "anamnesi_remota": blocchi.get("anamnesi_remota", "") or "",
                    "comorbidita": blocchi.get("comorbidita", "") or "",
                }
            )
        )
    except Exception:
        pass
    st.session_state[stamp_key] = stamp


def blocchi_storia_per_vista(
    storia: str,
    *,
    subjective: Optional[Dict[str, Any]] = None,
) -> List[Tuple[str, str]]:
    """Elenco (titolo, testo) per card S in sola lettura (ordine clinico)."""
    parts = split_storia_clinica_per_ui(storia or "", subjective=subjective)
    out: List[Tuple[str, str]] = []
    for key, label in _BLOCCHI_VISTA_ORDINE:
        txt = (parts.get(key) or "").strip()
        if txt:
            out.append((label, txt))
    mot = (parts.get("motivazioni_percorso") or "").strip()
    if mot:
        out.append(("Motivazioni di consulto nel percorso", mot))
    return out
