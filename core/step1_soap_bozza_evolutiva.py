# -*- coding: utf-8 -*-
"""
Bozza SOAP evolutiva unificata: Step 1 + SOAP precedente → stessa struttura del referto finale.

Unico percorso per sedute evolutive con SOAP precedente: aggiorna la cartella (S/O/A/P)
senza merge pesanti né compilazione «fedele» parallela.
Gemini Step 2 resta per codici ICD e disfunzioni somatiche automatiche.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from core.step1_evolutivo import (
    apply_step1_evolutivo_postprocess_inplace,
    build_analisi_evolutiva_from_step1,
    load_previous_baseline,
    load_previous_soap_full,
)
from core.step1_longitudinale import hygiene_estratto_pre_compile, motivo_sintomi_da_estratto


def step1_ha_contenuto_subjective_evolutiva(step1_parsed: Dict[str, Any]) -> bool:
    """True se Step 1 (post-process) ha delta per aggiornare S evolutiva."""
    if not isinstance(step1_parsed, dict):
        return False
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
    for key in (
        "sintomi_attuali",
        "evoluzione_rispetto_seduta_precedente",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
        "piano_esplicito",
        "reperti_obiettivi_terapista",
    ):
        raw = estr.get(key)
        if isinstance(raw, list) and any(str(x).strip() for x in raw):
            return True
    if str(step1_parsed.get("narrativa_clinica_estratta") or "").strip():
        return True
    if str(step1_parsed.get("_testo_colloquio_per_tipo") or "").strip():
        return True
    return False


def _section_map_storia(storia: str) -> Dict[str, str]:
    from core.soap_output_polish import split_markdown_h3_sections

    m: Dict[str, str] = {}
    for title, body in split_markdown_h3_sections(storia or ""):
        k = re.sub(r"\s+", " ", title.lower())[:120]
        if k:
            m[k] = body.strip()
    return m


def _pick_section(sec_map: Dict[str, str], *needles: str) -> str:
    for k, v in sec_map.items():
        if any(n in k for n in needles):
            return v
    return ""


def _section_block(title: str, body: str) -> str:
    b = (body or "").strip()
    if not b:
        return ""
    lines = [ln.strip().lstrip("-•* ").strip() for ln in b.replace("\r\n", "\n").split("\n") if ln.strip()]
    if lines and not all(ln.startswith("-") for ln in lines):
        body_fmt = "\n".join(f"- {x}" for x in lines)
    else:
        body_fmt = b if b.startswith("-") else "\n".join(f"- {x}" for x in lines)
    return f"### {title}\n{body_fmt}"


def _bullet_list_to_text(items: Any) -> str:
    from core.soap_compila_da_step1 import _bullet_list_to_text as b

    return b(items)


def _rimuovi_sezione_iter_da_storia(storia: str) -> str:
    """Rimuove blocchi iter/storia recente (evita duplicati dopo arricchisci/integra)."""
    s = (storia or "").strip()
    if not s:
        return ""
    _RX_NEXT_BLOCCO = r"(?=\n\n(?:Anamnesi|Comorbidit[aà]|Esami|Motivazioni|###)|\Z)"
    for pat in (
        rf"(?is)\n*Storia\s+recente\s+del\s+problema\s+attuale\s*/?\s*iter[^\n]*:\s*\n.*?{_RX_NEXT_BLOCCO}",
        r"(?is)^###\s+Storia\s+recente[^\n]*\n.*?(?=^###\s|\Z)",
        rf"(?is)\n*Accertamenti\s+e\s+percorsi\s+pregressi\s*:\s*\n.*?{_RX_NEXT_BLOCCO}",
    ):
        s = re.sub(pat, "\n\n", s, flags=re.MULTILINE).strip()
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _inject_iter_dopo_anamnesi(storia: str, iter_block: str) -> str:
    """Inserisce il blocco iter subito dopo l'anamnesi remota (ordine Copia)."""
    ib = (iter_block or "").strip()
    sc = (storia or "").strip()
    if not ib:
        return sc
    if not sc:
        return ib
    sc = _rimuovi_sezione_iter_da_storia(sc)
    pat = re.compile(
        r"(?is)"
        r"(Anamnesi\s+patologica\s+remota\s*(?:\([^)]*\))?\s*:\s*"
        r"(?:\n(?:[-*•][^\n]*|[^\n]+))+)"
    )
    m = pat.search(sc)
    if m:
        pos = m.end()
        return f"{sc[:pos].rstrip()}\n\n{ib}\n\n{sc[pos:].lstrip()}".strip()
    pat_md = re.compile(
        r"(?is)(###\s+Anamnesi[^\n]+\n(?:[-*•][^\n]*\n?|[^\n#][^\n]*\n?)+)"
    )
    m2 = pat_md.search(sc)
    if m2:
        pos = m2.end()
        return f"{sc[:pos].rstrip()}\n\n{ib}\n\n{sc[pos:].lstrip()}".strip()
    return f"{ib}\n\n{sc}".strip()


_RX_ITER_PERCORSO_TERAPIA = re.compile(
    r"(?i)\b("
    r"beneficio|terapia|trattament|personal\s+trainer|nuoto|riabilit|"
    r"obiettivo\s+(?:di\s+)?stabiliz|piano\s+(?:di\s+)?|"
    r"eserciz|moviment(?:o|i)\s+(?:guidat|terapeutic)|"
    r"risposta\s+(?:sintomatologica\s+)?(?:ai\s+)?trattament|"
    r"efficac(?:e|ia)|follow[\s-]?up|onde\s+d['\u2019]?urto|"
    r"riarmonizz|stabilizz(?:azione|are)"
    r")\b"
)


def _riga_iter_percorso_terapeutico(line: str) -> bool:
    """Delta evolutivo che descrive il percorso terapeutico, non il sintomo in S."""
    s = str(line or "").strip()
    if not s:
        return False
    try:
        from core.step1_iter_evolutivo import is_mobility_catalog_spam_line

        if is_mobility_catalog_spam_line(s):
            return False
    except Exception:
        pass
    return bool(_RX_ITER_PERCORSO_TERAPIA.search(s))


def _righe_iter_percorso_da_estratto(estr: Dict[str, Any]) -> List[str]:
    """Iter terapeutico seduta corrente: storia recente + delta evolutivo sul percorso."""
    iter_sources = [
        str(x).strip()
        for x in (estr.get("storia_recente_problema_attuale") or [])
        if str(x).strip()
    ]
    try:
        from core.step1_longitudinale import _near_duplicate_line
        from core.step1_storia_filter import filter_evolution_lines

        evo_raw = [
            str(x).strip()
            for x in (estr.get("evoluzione_rispetto_seduta_precedente") or [])
            if str(x).strip()
        ]
        for line in filter_evolution_lines(evo_raw, max_items=5):
            if not _riga_iter_percorso_terapeutico(line):
                continue
            if any(_near_duplicate_line(line, x) for x in iter_sources):
                continue
            iter_sources.append(line)
    except Exception:
        pass
    return iter_sources


def _build_iter_block_evolutiva(
    step1_parsed: Dict[str, Any],
    estr: Dict[str, Any],
) -> str:
    """Iter/accertamenti della seduta corrente (solo Step 1, non ereditato dalla seduta precedente)."""
    from core.soap_compila_da_step1 import (
        _section_block,
        _titolo_sezione_iter_storia,
    )

    iter_b = _bullet_list_to_text(_righe_iter_percorso_da_estratto(estr))
    try:
        from core.soap_subjective_separation import filtra_righe_storia_clinica

        if iter_b.strip():
            iter_lines = [
                ln.strip().lstrip("-•* ").strip()
                for ln in iter_b.replace("\r\n", "\n").split("\n")
                if ln.strip()
            ]
            iter_clean = filtra_righe_storia_clinica(iter_lines)
            iter_b = "\n".join(f"- {x}" for x in iter_clean) if iter_clean else ""
    except Exception:
        pass
    if not iter_b.strip():
        return ""
    try:
        from core.clinical_narrative_flow import compose_iter_prose
        from core.storia_clinica_format import _lines_from_anamnesi_blob

        motivo_blob = ""
        try:
            from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

            motivo_blob = compila_descrizione_sintomi_da_step1(step1_parsed) or ""
        except Exception:
            pass
        iter_b = compose_iter_prose(
            _lines_from_anamnesi_blob(iter_b),
            motivo_blob=motivo_blob,
        )
        if iter_b.strip() and not iter_b.lstrip().startswith("-"):
            iter_b = "\n".join(
                f"- {ln.strip().lstrip('-•* ')}"
                for ln in iter_b.replace("\r\n", "\n").split("\n")
                if ln.strip()
            )
    except Exception:
        pass
    title = _titolo_sezione_iter_storia(step1_parsed)
    return _section_block(title, iter_b.strip(), copia_style=True)


def _merge_storia_evolutiva(
    prev_storia: str,
    step1_parsed: Dict[str, Any],
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> str:
    """
    Baseline longitudinale + delta seduta corrente.

    - **Anamnesi remota**: accumula baseline (SOAP precedente + nuovi fatti Step 1).
    - **Iter, comorbidità, esami**: notizie della seduta corrente (Step 1); la baseline
      stabile viene reintegrata da ``arricchisci_storia_baseline_longitudinale``, senza
      copiare integralmente i box non-baseline della seduta precedente.
    """
    from core.soap_compila_da_step1 import _join_blocks, _section_block

    estr = step1_parsed.get("estratto_strutturato") or {}
    if not isinstance(estr, dict):
        estr = {}

    anam_delta = _bullet_list_to_text(estr.get("anamnesi_patologica_remota") or [])
    comorb_cur = _bullet_list_to_text(estr.get("farmaci_comorbidita_fattori_rischio") or [])
    esami_cur = _bullet_list_to_text(estr.get("esami_referti_citati") or [])
    iter_block = _build_iter_block_evolutiva(step1_parsed, estr)

    blocks: List[str] = []
    if anam_delta.strip():
        blocks.append(
            _section_block(
                "Anamnesi patologica remota (baseline)",
                anam_delta,
                copia_style=True,
            )
        )
    if comorb_cur.strip():
        blocks.append(
            _section_block(
                "Comorbidità e terapia cronica",
                comorb_cur,
                copia_style=True,
            )
        )
    if esami_cur.strip():
        blocks.append(
            _section_block(
                "Esami/referti in anamnesi",
                esami_cur,
                copia_style=True,
            )
        )

    merged = _join_blocks(*blocks)
    # Preferisci sempre la storia della SOAP precedente (completa) come base,
    # poi arricchisci con i fatti nuovi dallo Step 1 (anamnesi patologica remota cumulativa).
    prev_from_soap = ""
    if isinstance(previous_soap, dict):
        sub_prev = previous_soap.get("subjective")
        if isinstance(sub_prev, dict):
            prev_from_soap = str(sub_prev.get("storia_clinica") or "").strip()
    prev_baseline = _rimuovi_sezione_iter_da_storia(prev_from_soap or prev_storia or "")
    try:
        from core.storia_clinica_baseline import arricchisci_storia_baseline_longitudinale

        merged = arricchisci_storia_baseline_longitudinale(
            merged,
            prev_storia=prev_baseline,
            step1_parsed=step1_parsed,
            db=db,
            paziente_id=paziente_id,
        )
    except Exception:
        if not merged.strip():
            merged = (prev_baseline or prev_storia or "").strip()
        elif prev_baseline.strip():
            # Fallback duro: se merge fallisce, tieni almeno la baseline precedente.
            try:
                from core.storia_clinica_baseline import arricchisci_storia_baseline_longitudinale

                merged = arricchisci_storia_baseline_longitudinale(
                    "",
                    prev_storia=prev_baseline,
                    step1_parsed=step1_parsed,
                    db=db,
                    paziente_id=paziente_id,
                ) or prev_baseline
            except Exception:
                merged = prev_baseline

    try:
        from core.seduta_percorso_clinico import (
            archivio_motivo_da_soap_precedente,
            integra_motivazioni_percorso_in_storia,
        )

        motivo_prev = archivio_motivo_da_soap_precedente(previous_soap)
        if not motivo_prev:
            motivo_prev = str(step1_parsed.get("_motivo_seduta_precedente_archivio") or "").strip()
        periodo_prev = str(step1_parsed.get("_periodo_seduta_precedente") or "").strip()
        merged = integra_motivazioni_percorso_in_storia(
            merged,
            step1_parsed=step1_parsed,
            prev_storia=prev_baseline or merged,
            motivo_seduta_precedente=motivo_prev,
            periodo_seduta_precedente=periodo_prev,
        )
    except Exception:
        pass

    if iter_block.strip():
        merged = _inject_iter_dopo_anamnesi(merged, iter_block)

    try:
        from core.copia_anamnesi_normalize import strip_sintomi_embedded_in_storia

        merged = strip_sintomi_embedded_in_storia(merged)
    except Exception:
        pass

    return merged.strip()


_RX_REPERTO_OBIETTIVO = re.compile(
    r"(?i)\b("
    r"palpaz|esame|test|rom\b|mobilit|rigid|in\s+seduta|valutazione|dolorabilit|"
    r"tensione|disfunz|postura|ispez|apertura\s+della\s+bocca"
    r")\b"
)


def _tenere_reperto_in_objective(line: str) -> bool:
    """Mantiene in O reperti d'esame anche se descrivono miglioramento in seduta."""
    from core.soap_output_polish import _is_evolutivo_not_alleviante_line

    if not _is_evolutivo_not_alleviante_line(line):
        return True
    return bool(_RX_REPERTO_OBIETTIVO.search(line or ""))


def _sintesi_percorso_obiettivo(
    evo_block: Optional[Dict[str, Any]],
    estr: Dict[str, Any],
    *,
    nuovi_reperti: List[str],
) -> str:
    """Sintesi evolutiva per ``segni_clinici`` quando O non ha delta espliciti."""
    parts: List[str] = []
    if isinstance(evo_block, dict):
        trend = str(evo_block.get("trend_evolutivo") or "").strip()
        if trend and trend not in ("stabile", "misto"):
            parts.append(f"Andamento obiettivo-sintomatologico: {trend} rispetto alla seduta precedente.")
        elif trend == "misto":
            parts.append("Andamento misto rispetto alla seduta precedente.")
        andamento = str(evo_block.get("andamento_globale") or "").strip()
        if andamento and (not parts or andamento.lower() not in parts[0].lower()):
            parts.append(andamento.rstrip(".") + ".")
        eff = str(evo_block.get("efficacia_interventi") or "").strip()
        if eff:
            parts.append(eff.rstrip(".") + ".")
    if nuovi_reperti:
        parts.append(
            "Reperti in seduta corrente: "
            + "; ".join(nuovi_reperti[:6]).rstrip(".")
            + "."
        )
    try:
        from core.step1_storia_filter import filter_evolution_lines

        for line in filter_evolution_lines(
            [str(x).strip() for x in (estr.get("evoluzione_rispetto_seduta_precedente") or []) if str(x).strip()],
            max_items=4,
        ):
            try:
                from core.soap_build.enforce import _linea_o_junk

                if _linea_o_junk(line):
                    continue
            except Exception:
                pass
            if _RX_REPERTO_OBIETTIVO.search(line) and line not in " ".join(parts):
                parts.append(line.rstrip(".") + ".")
    except Exception:
        pass
    out = " ".join(p.strip() for p in parts if p.strip())
    return re.sub(r"\s+", " ", out).strip()


def _applica_percorso_evolutivo_objective(
    out: Dict[str, Any],
    *,
    evo_block: Optional[Dict[str, Any]],
    estr: Dict[str, Any],
    nuovi_reperti: List[str],
) -> None:
    sintesi = _sintesi_percorso_obiettivo(evo_block, estr, nuovi_reperti=nuovi_reperti)
    if not sintesi:
        return
    prev_sc = str(out.get("segni_clinici") or "").strip()
    if prev_sc and prev_sc.lower() in sintesi.lower():
        return
    out["segni_clinici"] = sintesi if not prev_sc else f"{sintesi} {prev_sc}".strip()


def _aggiorna_problemi_stato_da_confronto(
    assessment: Dict[str, Any],
    evo_block: Optional[Dict[str, Any]],
) -> None:
    """Allinea ``stato_evolutivo`` ai bucket di ``analisi_evolutiva.confronto_sintomi``."""
    if not isinstance(assessment, dict) or not isinstance(evo_block, dict):
        return
    problemi = assessment.get("problemi_clinici")
    if not isinstance(problemi, list):
        return
    cs = evo_block.get("confronto_sintomi") or {}
    if not isinstance(cs, dict):
        return
    mig = [str(x) for x in (cs.get("migliorati") or []) if str(x).strip()]
    peg = [str(x) for x in (cs.get("peggiorati") or []) if str(x).strip()]
    nuovi = [str(x) for x in (cs.get("nuovi_emersi") or []) if str(x).strip()]
    inv = [str(x) for x in (cs.get("invariati") or []) if str(x).strip()]
    stati_generici = frozenset(
        {"", "non_valutabile", "stabile", "iniziale", "in_valutazione_iniziale"}
    )

    def _distretti(text: str) -> set:
        try:
            from core.step1_evolutivo import _distretti_in_line

            return set(_distretti_in_line(text))
        except Exception:
            return set()

    def _match_pool(desc: str, pool: List[str]) -> bool:
        d = desc.lower().strip()
        if len(d) < 6:
            return False
        d_dist = _distretti(desc)
        for p in pool:
            pl = p.lower().strip()
            if len(pl) <= 8:
                continue
            if d in pl or pl in d:
                return True
            # Match per distretto anatomico (es. «cervicale» ↔ «Mobilità cervicale migliorata»)
            if d_dist and d_dist & _distretti(p):
                return True
        return False

    for p in problemi:
        if not isinstance(p, dict):
            continue
        if str(p.get("tipo") or "attuale").strip().lower() == "pregresso":
            continue
        stato = str(p.get("stato_evolutivo") or "").strip().lower()
        if stato not in stati_generici:
            continue
        desc = str(
            p.get("descrizione") or p.get("condition") or p.get("diagnosi") or ""
        ).strip()
        if not desc:
            continue
        if _match_pool(desc, peg):
            p["stato_evolutivo"] = "peggiorato"
        elif _match_pool(desc, mig):
            p["stato_evolutivo"] = "in_risoluzione"
        elif _match_pool(desc, nuovi):
            p["stato_evolutivo"] = "emerso_in_seduta"
        elif _match_pool(desc, inv):
            p["stato_evolutivo"] = "stabile"


def _applica_percorso_evolutivo_plan(
    out: Dict[str, Any],
    prev_plan: Dict[str, Any],
    *,
    evo_block: Optional[Dict[str, Any]],
) -> None:
    """Arricchisce P con continuità/modifiche del percorso terapeutico."""
    prev_rac = prev_plan.get("raccomandazioni_immediate")
    prev_list: List[str] = []
    if isinstance(prev_rac, list):
        prev_list = [str(x).strip() for x in prev_rac if str(x).strip()]
    elif isinstance(prev_rac, str) and prev_rac.strip():
        prev_list = [prev_rac.strip()]

    cur_rac = out.get("raccomandazioni_immediate")
    cur_list: List[str] = []
    if isinstance(cur_rac, list):
        cur_list = [str(x).strip() for x in cur_rac if str(x).strip()]
    elif isinstance(cur_rac, str) and cur_rac.strip():
        cur_list = [cur_rac.strip()]

    mods = [ln for ln in cur_list if ln and not any(_near_dup_piano(ln, p) for p in prev_list)]
    if mods:
        out["modifiche_terapeutiche"] = mods[:5]

    if not isinstance(evo_block, dict):
        return

    mon = out.get("monitoraggio")
    mon_list: List[str] = []
    if isinstance(mon, list):
        mon_list = [str(x).strip() for x in mon if str(x).strip()]
    elif isinstance(mon, str) and mon.strip():
        mon_list = [mon.strip()]

    trend = str(evo_block.get("trend_evolutivo") or "").strip().lower()
    eff = str(evo_block.get("efficacia_interventi") or "").strip()
    if eff and not any(eff.lower()[:40] in m.lower() for m in mon_list):
        mon_list.insert(0, f"Monitoraggio risposta terapeutica: {eff}")
    elif trend == "miglioramento":
        mon_list.insert(0, "Proseguire il percorso in corso; rivalutare efficacia alla seduta successiva.")
    elif trend == "peggioramento":
        mon_list.insert(0, "Rivalutare il piano terapeutico per peggioramento rispetto alla seduta precedente.")
    elif trend == "misto":
        mon_list.insert(0, "Monitoraggio mirato per filoni in miglioramento e in peggioramento.")

    if mon_list:
        out["monitoraggio"] = mon_list[:8]


def _merge_objective(
    prev_obj: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    *,
    evo_block: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from core.soap_compila_da_step1 import _reperti_to_osservazioni_list
    from core.soap_output_polish import objective_reperti_unificati_per_pdf

    out = copy.deepcopy(prev_obj) if isinstance(prev_obj, dict) else {}
    estr = step1_parsed.get("estratto_strutturato") or {}
    if not isinstance(estr, dict):
        estr = {}

    new_oxe = _reperti_to_osservazioni_list(_bullet_list_to_text(estr.get("reperti_obiettivi_terapista") or []))
    prev_lines = objective_reperti_unificati_per_pdf(out)
    seen = {re.sub(r"\s+", " ", x.lower())[:140] for x in prev_lines}
    merged = list(prev_lines)
    nuovi_in_seduta: List[str] = []
    for ln in new_oxe:
        if not _tenere_reperto_in_objective(ln):
            continue
        k = re.sub(r"\s+", " ", ln.lower())[:140]
        if k and k not in seen:
            seen.add(k)
            nuovi_in_seduta.append(ln)
            merged.insert(0, ln)
        elif k in seen and ln not in merged:
            merged.insert(0, ln)
    out["osservazioni_esame"] = merged[:32]
    out["segni_clinici"] = ""
    skip_evo_objective = bool(
        isinstance(estr, dict)
        and (
            estr.get("_referto_operatore_sintomi")
            or step1_parsed.get("_bootstrap_referto_operatore")
        )
    )
    if not skip_evo_objective:
        _applica_percorso_evolutivo_objective(
            out,
            evo_block=evo_block,
            estr=estr,
            nuovi_reperti=nuovi_in_seduta,
        )
    return out


def _merge_plan(
    prev_plan: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    *,
    evo_block: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from core.soap_compila_da_step1 import _piano_righe

    out = copy.deepcopy(prev_plan) if isinstance(prev_plan, dict) else {}
    estr = step1_parsed.get("estratto_strutturato") or {}
    if not isinstance(estr, dict):
        estr = {}
    piano_txt = "\n".join(str(x) for x in (estr.get("piano_esplicito") or []) if str(x).strip())
    new_rac = _piano_righe(piano_txt)
    if new_rac:
        try:
            from core.step1_longitudinale import _filter_piano_cmr_duplicati

            new_rac = _filter_piano_cmr_duplicati(new_rac)
        except Exception:
            pass
        new_rac = _filtra_righe_non_piano(new_rac)
        prev_rac = out.get("raccomandazioni_immediate")
        prev_list: List[str] = []
        if isinstance(prev_rac, list):
            prev_list = _filtra_righe_non_piano([str(x).strip() for x in prev_rac if str(x).strip()])
        elif isinstance(prev_rac, str) and prev_rac.strip():
            prev_list = _filtra_righe_non_piano([prev_rac.strip()])
        merged = _dedupe_piano_evolutivo(new_rac + prev_list)
        out["raccomandazioni_immediate"] = merged[:12]
    _applica_percorso_evolutivo_plan(out, prev_plan, evo_block=evo_block)
    return out


_RX_PIANO_NON_AZIONE_EVOL = re.compile(
    r"(?i)\b("
    r"episodio\s+remoto|pregress[oa]\w*|anamnesi\s+patolog|patologia\s+reumat|"
    r"rachide\s+dorsale.*limit|esclusa\s+una\s+patologia|"
    r"intenzione\s+di\s+contattare.*intenzione\s+di\s+contattare"
    r")\b"
)

_RX_PIANO_TEMA = re.compile(
    r"(?i)\b("
    r"personal\s+trainer|ginnastica\s+mirat|nuoto|nordic\s+walking|"
    r"onde\s+d['\u2019]?urto|esercizi\s+domiciliar|tachipirina|"
    r"sedut[ae]|follow[\-\s]?up|rivalutaz"
    r")\w*"
)


def _filtra_righe_non_piano(lines: List[str]) -> List[str]:
    out: List[str] = []
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip())
        if len(s) < 10 or _RX_PIANO_NON_AZIONE_EVOL.search(s):
            continue
        out.append(s)
    return out


def _near_dup_piano(a: str, b: str) -> bool:
    try:
        from core.step1_longitudinale import _near_duplicate_line

        if _near_duplicate_line(a, b):
            return True
    except Exception:
        pass
    la, lb = re.sub(r"\s+", " ", a.lower()).strip(), re.sub(r"\s+", " ", b.lower()).strip()
    if la == lb:
        return True
    ta = set(_RX_PIANO_TEMA.findall(la))
    tb = set(_RX_PIANO_TEMA.findall(lb))
    if ta and tb and ta & tb:
        return True
    if len(la) > 24 and la[:40] in lb:
        return True
    if len(lb) > 24 and lb[:40] in la:
        return True
    return False


def _dedupe_piano_evolutivo(lines: List[str]) -> List[str]:
    merged: List[str] = []
    for ln in lines or []:
        if not ln or any(_near_dup_piano(ln, x) for x in merged):
            continue
        merged.append(ln)
    return merged


def _merge_assessment(
    prev_ass: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    baseline_prev: Optional[Dict[str, Any]],
    *,
    evo_block: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    from core.soap_compila_da_step1 import _problemi_clinici_da_step1_cmr
    from core.soap_evolution_assessment import derive_categorizzazione_from_problemi

    out = copy.deepcopy(prev_ass) if isinstance(prev_ass, dict) else {}
    pc = _problemi_clinici_da_step1_cmr(step1_parsed)
    if pc:
        out["problemi_clinici"] = pc

    evo = evo_block if isinstance(evo_block, dict) else build_analisi_evolutiva_from_step1(
        step1_parsed, baseline_prev
    )
    if evo.get("trend_evolutivo"):
        out["trend_evolutivo"] = evo["trend_evolutivo"]
    _aggiorna_problemi_stato_da_confronto(out, evo)
    problemi = out.get("problemi_clinici")
    if isinstance(problemi, list) and problemi:
        out["categorizzazione_sintomi"] = derive_categorizzazione_from_problemi(problemi)

    try:
        from core.phs_seduta import aggiorna_phs_in_soap, phs_da_assessment

        phs_prec = phs_da_assessment(prev_ass if isinstance(prev_ass, dict) else {})
        aggiorna_phs_in_soap(
            out,
            step1_parsed=step1_parsed,
            phs_precedente=phs_prec,
            evolutiva=True,
        )
    except Exception:
        pass

    cmr = step1_parsed.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
        if rapp:
            og = out.get("osservazioni_generiche")
            if not isinstance(og, list):
                og = [og] if isinstance(og, str) and og.strip() else []
            keys = {re.sub(r"\s+", " ", str(x).lower())[:200] for x in og}
            if re.sub(r"\s+", " ", rapp.lower())[:200] not in keys:
                og.insert(0, rapp)
            out["osservazioni_generiche"] = og[:8]
        timeline = cmr.get("timeline_clinica")
        if isinstance(timeline, list):
            for item in timeline[:4]:
                s = str(item or "").strip()
                if s and "timeline" in s.lower():
                    og = out.get("osservazioni_generiche")
                    if not isinstance(og, list):
                        og = []
                    if s not in og:
                        og.append(s)
                    out["osservazioni_generiche"] = og[:12]

    return out


def _merge_gemini_ds_only(out_soap: Dict[str, Any], gemini_soap: Dict[str, Any]) -> Dict[str, Any]:
    g_obj = gemini_soap.get("objective") if isinstance(gemini_soap.get("objective"), dict) else {}
    o_obj = out_soap.get("objective")
    if not isinstance(o_obj, dict):
        o_obj = {}
        out_soap["objective"] = o_obj
    if isinstance(g_obj, dict):
        for key in ("disfunzioni_somatiche", "trigger_points"):
            val = g_obj.get(key)
            if isinstance(val, list) and val:
                o_obj[key] = val
    return out_soap


def compila_soap_evolutiva_unificata(
    previous_soap: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    *,
    baseline_prev: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id_escluso: Any = None,
) -> Dict[str, Any]:
    """Prima bozza SOAP seduta N: aggiorna la SOAP N-1 con il delta Step 1."""
    out = copy.deepcopy(previous_soap) if previous_soap else {}
    if not isinstance(step1_parsed, dict):
        return out

    work = copy.deepcopy(step1_parsed)
    estr = work.get("estratto_strutturato")
    if isinstance(estr, dict):
        hygiene_estratto_pre_compile(estr, evolutiva=True)
        work["estratto_strutturato"] = estr

    if db and paziente_id:
        try:
            from core.percorso_clinico_storico import ensure_percorso_storico_su_step1

            ensure_percorso_storico_su_step1(
                work,
                db,
                paziente_id,
                colloquio_id_escluso=colloquio_id_escluso
                or work.get("_colloquio_id")
                or work.get("colloquio_id"),
            )
        except Exception:
            pass

    try:
        from core.seduta_percorso_clinico import archivio_motivo_da_soap_precedente

        motivo_arch = archivio_motivo_da_soap_precedente(previous_soap)
        if motivo_arch:
            work["_motivo_seduta_precedente_archivio"] = motivo_arch
    except Exception:
        pass
    if isinstance(baseline_prev, dict):
        periodo = str(baseline_prev.get("_data_colloquio_precedente") or "").strip()
        if periodo:
            work["_periodo_seduta_precedente"] = periodo

    sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
    sub = dict(sub or {})
    try:
        from core.seduta_percorso_clinico import tipo_seduta_da_step1

        _ts = tipo_seduta_da_step1(work)
        _tipo_percorso = _ts.value if _ts else None
    except Exception:
        _tipo_percorso = None
    bullets = motivo_sintomi_da_estratto(
        estr if isinstance(estr, dict) else {},
        evolutiva=True,
        tipo_seduta_percorso=_tipo_percorso,
    )
    try:
        from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

        compiled = compila_descrizione_sintomi_da_step1(work)
        if compiled.strip():
            sub["descrizione_sintomi"] = compiled
        elif bullets:
            sub["descrizione_sintomi"] = "\n".join(f"- {x}" for x in bullets)
        else:
            sub["descrizione_sintomi"] = ""
    except Exception:
        sub["descrizione_sintomi"] = (
            "\n".join(f"- {x}" for x in bullets) if bullets else ""
        )
    try:
        from core.seduta_percorso_clinico import aggancio_natura_seduta_in_s

        sub["descrizione_sintomi"] = aggancio_natura_seduta_in_s(
            str(sub.get("descrizione_sintomi") or ""),
            work,
            motivo_baseline=work.get("_motivo_baseline_percorso"),
        )
    except Exception:
        pass
    try:
        from core.colloquio_referto_sintomi import arricchisci_motivo_da_referto_operatore

        narr_ref = str(work.get("_testo_colloquio_per_tipo") or "")
        if narr_ref:
            arric = arricchisci_motivo_da_referto_operatore(
                narr_ref,
                str(sub.get("descrizione_sintomi") or ""),
                step1_parsed=work,
            )
            if arric.strip():
                sub["descrizione_sintomi"] = arric
    except Exception:
        pass
    sub["storia_clinica"] = _merge_storia_evolutiva(
        str(sub.get("storia_clinica") or ""),
        work,
        previous_soap=previous_soap,
        db=db,
        paziente_id=paziente_id,
    )
    out["subjective"] = sub

    evo_block = build_analisi_evolutiva_from_step1(work, baseline_prev)
    try:
        from core.step1_evolutivo import arricchisci_analisi_evolutiva_thin

        evo_block = arricchisci_analisi_evolutiva_thin(evo_block)
    except Exception:
        pass

    out["objective"] = _merge_objective(
        out.get("objective") if isinstance(out.get("objective"), dict) else {},
        work,
        evo_block=evo_block,
    )
    out["assessment"] = _merge_assessment(
        out.get("assessment") if isinstance(out.get("assessment"), dict) else {},
        work,
        baseline_prev,
        evo_block=evo_block,
    )
    out["plan"] = _merge_plan(
        out.get("plan") if isinstance(out.get("plan"), dict) else {},
        work,
        evo_block=evo_block,
    )
    try:
        from core.soap_compila_da_step1 import _merge_cmr_in_assessment_plan

        _merge_cmr_in_assessment_plan(
            out.get("assessment") if isinstance(out.get("assessment"), dict) else {},
            out.get("plan") if isinstance(out.get("plan"), dict) else {},
            work,
        )
    except Exception:
        pass

    if evo_block:
        out["analisi_evolutiva"] = evo_block
        if isinstance(out.get("assessment"), dict):
            out["assessment"]["trend_evolutivo"] = evo_block.get("trend_evolutivo")
        try:
            from core.soap_evolution_assessment import integra_evoluzione_seduta_in_assessment

            out = integra_evoluzione_seduta_in_assessment(out, evo_block)
        except Exception:
            pass

    try:
        from core.narrazione_evolutiva_seduta import applica_coerenza_evolutiva_s_o

        out = applica_coerenza_evolutiva_s_o(
            out,
            work,
            evo_block,
            previous_soap=previous_soap,
        )
    except Exception:
        try:
            from core.sintomi_riferiti_evolutiva import integra_sintesi_globale_da_assessment_in_s

            sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
            sub = dict(sub or {})
            sub["descrizione_sintomi"] = integra_sintesi_globale_da_assessment_in_s(
                str(sub.get("descrizione_sintomi") or ""),
                out.get("assessment") if isinstance(out.get("assessment"), dict) else {},
                step1_parsed=work,
            )
            out["subjective"] = sub
        except Exception:
            pass

    out["_soap_bozza_unificata_step1"] = True
    return out


def _prepare_step1_work(
    step1_parsed: Dict[str, Any],
    *,
    db: Any,
    paziente_id: Optional[str],
    colloquio_id_escluso: Any,
    analisi_model: Any,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    work = copy.deepcopy(step1_parsed)
    baseline_prev, _ = (
        load_previous_baseline(db, str(paziente_id or ""), colloquio_id_escluso, analisi_model=analisi_model)
        if db and paziente_id and colloquio_id_escluso is not None
        else (None, "none")
    )
    try:
        apply_step1_evolutivo_postprocess_inplace(work, baseline_prev)
    except Exception:
        pass
    return work, baseline_prev


def _finalize_soap(
    out_soap: Dict[str, Any],
    risultato: Dict[str, Any],
    step1_parsed: Dict[str, Any],
    gemini_soap: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    from core.soap_output_polish import apply_soap_output_polish

    out_soap = _merge_gemini_ds_only(out_soap, gemini_soap if isinstance(gemini_soap, dict) else {})
    codici = None
    if isinstance(risultato, dict):
        codici = risultato.get("classificazione_icd") or risultato.get("codici_icd")
    try:
        codici = apply_soap_output_polish(out_soap, codici, step1_parsed)
    except Exception:
        pass
    try:
        from core.narrazione_evolutiva_seduta import riapplica_narrazione_evolutiva_post_polish

        riapplica_narrazione_evolutiva_post_polish(out_soap, step1_parsed)
    except Exception:
        pass
    try:
        from core.soap_referto_cleanup import renumera_problema_n_da_uno

        renumera_problema_n_da_uno(out_soap, codici if isinstance(codici, list) else [])
    except Exception:
        ass = out_soap.get("assessment") if isinstance(out_soap.get("assessment"), dict) else {}
        for i, p in enumerate(ass.get("problemi_clinici") or [], 1):
            if isinstance(p, dict):
                p["problema_n"] = i

    out_res = dict(risultato or {}) if isinstance(risultato, dict) else {}
    if out_soap.get("analisi_evolutiva"):
        out_res["analisi_evolutiva"] = out_soap["analisi_evolutiva"]
    out_res["analisi_soap"] = out_soap
    return out_soap, out_res


def _compila_senza_soap_precedente(
    testo_per_soap: str,
    step1_work: Dict[str, Any],
    *,
    db: Any,
    paziente_id: Optional[str],
    colloquio_id_escluso: Any = None,
) -> Dict[str, Any]:
    from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

    return compila_soap_da_narrativa_step1(
        testo_per_soap or "",
        db=db,
        paziente_id=paziente_id,
        step1_parsed=step1_work,
        colloquio_id_escluso=colloquio_id_escluso,
    )


def applica_soap_evolutiva_da_step1(
    soap: Dict[str, Any],
    risultato: Dict[str, Any],
    *,
    testo_per_soap: str,
    step1_parsed: Optional[Dict[str, Any]],
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id_escluso: Any = None,
    analisi_model: Any = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Applica bozza evolutiva unificata (con o senza SOAP precedente)."""
    work_src: Optional[Dict[str, Any]] = step1_parsed if isinstance(step1_parsed, dict) else None
    try:
        from core.colloquio_referto_sintomi import (
            bootstrap_estratto_da_referto_operatore,
            sembra_colloquio_referto_integrato,
        )

        if testo_per_soap and sembra_colloquio_referto_integrato(testo_per_soap):
            work_src = bootstrap_estratto_da_referto_operatore(testo_per_soap, work_src)
    except Exception:
        pass
    if not isinstance(work_src, dict):
        return soap, risultato

    work, baseline_prev = _prepare_step1_work(
        work_src,
        db=db,
        paziente_id=paziente_id,
        colloquio_id_escluso=colloquio_id_escluso,
        analisi_model=analisi_model,
    )
    if not step1_ha_contenuto_subjective_evolutiva(work):
        return soap, risultato

    prev = load_previous_soap_full(
        db, str(paziente_id or ""), colloquio_id_escluso, analisi_model=analisi_model
    )
    if prev:
        bozza = compila_soap_evolutiva_unificata(
            prev,
            work,
            baseline_prev=baseline_prev,
            db=db,
            paziente_id=paziente_id,
            colloquio_id_escluso=colloquio_id_escluso,
        )
    else:
        bozza = _compila_senza_soap_precedente(
            testo_per_soap,
            work,
            db=db,
            paziente_id=paziente_id,
            colloquio_id_escluso=colloquio_id_escluso,
        )
        evo_block = build_analisi_evolutiva_from_step1(work, baseline_prev)
        if evo_block:
            bozza["analisi_evolutiva"] = evo_block

    try:
        return _finalize_soap(bozza, risultato, work, soap)
    except Exception:
        # Non perdere la bozza con baseline completa se il polish finale fallisce.
        out_res = dict(risultato or {}) if isinstance(risultato, dict) else {}
        out_res["analisi_soap"] = bozza
        if bozza.get("analisi_evolutiva"):
            out_res["analisi_evolutiva"] = bozza["analisi_evolutiva"]
        return bozza, out_res
