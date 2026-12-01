# -*- coding: utf-8 -*-
"""
Estrazione evidence-gated del Piano (P) dal grezzo — Binario A.

Solo indicazioni esplicite del terapista: niente sedute/terapie inventate.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.soap_prosa_referto import pulisci_voce_piano

SlotPlan = str  # in_seduta | autocura | followup | esami | farmaci | restrizione


def _norm_key(s: str) -> str:
    t = re.sub(r"[^\w\sàèéìòù']", " ", str(s or "").lower())
    return re.sub(r"\s+", " ", t).strip()[:160]


def _dedupe(voci: List[str]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for v in voci:
        t = pulisci_voce_piano(v)
        if not t:
            continue
        k = _norm_key(t)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(t)
    return out


def classifica_voce_plan(testo: str) -> SlotPlan:
    """Instrada una voce piano verso lo slot referto (deterministico)."""
    t = str(testo or "").strip()
    low = t.lower()
    if not t:
        return "ignora"  # type: ignore[return-value]

    if re.search(
        r"(?i)\b(?:follow[\s\-]?up|rivalutaz\w*|controllo\s+(?:tra|a)|"
        r"rived(?:o|rei|iamo)|rivediamoci|ci\s+(?:vediamo|rivediamo)|"
        r"appuntamento\s+(?:tra|a))\b",
        low,
    ) and re.search(
        r"(?i)\b(?:"
        r"\d+\s*[-–/]?\s*\d*\s*(?:settiman\w*|mes\w*|giorn\w*|gg)\b|"
        r"(?:un|una|due|tre|qualche)\s+(?:settiman\w*|mes\w*|giorn\w*)|"
        r"mese\s+e\s+mezzo"
        r")\b",
        low,
    ):
        return "followup"
    if re.search(r"(?i)\b(?:follow[\s\-]?up|rivalutaz\w*)\b", low) and re.search(
        r"(?i)\b(?:settiman\w*|mes\w*|mese|giorn\w*)\b", low
    ):
        return "followup"

    if re.search(
        r"(?i)\b(?:no|senza|evitare|non\s+(?:fare|usare)|vietat\w*|sospend\w*)\s+"
        r"(?:farmaci|antinfiammator|fans|analgesic|medicin)\b",
        low,
    ) or re.search(r"(?i)\bniente\s+farmaci\b", low):
        return "farmaci"

    if re.search(
        r"(?i)\b(?:rm\b|risonanza|tac\b|rx\b|radiograf|ecograf|esame\s+da\s+"
        r"prescriver|prescriver\w*\s+(?:rm|tac|rx|ecograf))\b",
        low,
    ):
        return "esami"

    if re.search(
        r"(?i)(?:(?:24|48)\s*(?:h|ore?).{0,80}(?:carico|massagg|caric)|"
        r"(?:no|senza|evitare|non\s+(?:fare|caricare)).{0,60}"
        r"(?:carico|massagg|sovraccaric)|"
        r"(?:carico|massagg|sovraccaric).{0,60}(?:24|48)\s*(?:h|ore?)|"
        r"riposo\s+(?:assoluto|relativo)|"
        r"no\s+carico\b)",
        low,
    ):
        return "restrizione"

    if any(
        k in low
        for k in (
            "eserciz",
            "ginnast",
            "autocura",
            "a casa",
            "domiciliar",
            "respiraz",
            "mézières",
            "mezieres",
            "stretching",
            "risveglio",
        )
    ):
        return "autocura"

    if re.search(
        r"(?i)\b(?:"
        r"onde\s+d['\u2019]?\s*urto|manipolaz|mobilizzaz|massaggio|massoterap|"
        r"rilascio|taping|dry\s+needling|fisioterap|riprogramm|spost\w*\s+la\s+fisio"
        r")\b",
        low,
    ):
        return "in_seduta"

    if re.search(r"(?i)\b(?:follow|rivalut|controllo)\b", low):
        return "followup"

    return "in_seduta"


def _voce_onde_urto(grezzo: str) -> str:
    g = str(grezzo or "")
    dist = ""
    if re.search(r"(?i)\b(?:mtp|alluce|primo\s+dito|primo\s+raggio|capsul)\b", g):
        dist = " sul primo raggio / MTP"
    if re.search(r"(?i)\bems\b", g):
        return f"Onde d'urto (EMS){dist}."
    return f"Onde d'urto{dist}."


def estrai_slot_plan_da_grezzo(grezzo: str) -> Dict[str, List[str]]:
    """
    Estrae slot P strutturati dal grezzo (corpus-general, no LLM).
    """
    g = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    out: Dict[str, List[str]] = {
        "interventi_in_seduta": [],
        "esercizi_autocura": [],
        "monitoraggio_followup": [],
        "esami_da_prescrivere": [],
        "farmaci_post_seduta": [],
        "raccomandazioni_immediate": [],
        "terapie_in_corso": [],
    }
    if len(g) < 80:
        return out

    def _add(slot: str, line: str) -> None:
        s = pulisci_voce_piano(line)
        if not s:
            return
        key = {
            "interventi_in_seduta": "interventi_in_seduta",
            "in_seduta": "interventi_in_seduta",
            "autocura": "esercizi_autocura",
            "restrizione": "esercizi_autocura",
            "followup": "monitoraggio_followup",
            "esami": "esami_da_prescrivere",
            "farmaci": "farmaci_post_seduta",
            "terapie_in_corso": "terapie_in_corso",
            "in_corso": "terapie_in_corso",
        }.get(slot, "raccomandazioni_immediate")
        out[key].append(s)

    # No carico / no massaggio 24–48h
    if re.search(
        r"(?i)(?:(?:24|48)\s*((?:h|ore?)).{0,100}(?:carico|massagg|caric)|"
        r"(?:no|senza|evitare|non\s+(?:fare|fare\s+)|vietat\w*).{0,60}"
        r"(?:carico|massagg).{0,80}(?:24|48)|"
        r"(?:carico|massagg).{0,60}(?:24|48)\s*(?:h|ore?)|"
        r"no\s+carico\s+(?:24|48|per\s+\d+))",
        g,
    ):
        m_h = re.search(r"(?i)(?:24|48)\s*(?:h|ore?)", g)
        ore = m_h.group(0).replace("ore", " ore").replace("h", " ore") if m_h else "24–48 ore"
        _add("restrizione", f"Evitare carico e massaggi per {ore}.")

    # Riprogramma fisioterapia
    m_fisio = re.search(
        r"(?i)(?:fisioterap|fisio|riabilitaz).{0,120}"
        r"(?:da\s+)?(?P<da>luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabat\w*)"
        r".{0,40}(?:a\s+|verso\s+|→|->\s*)?"
        r"(?P<a>luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabat\w*)",
        g,
    )
    if not m_fisio:
        m_fisio = re.search(
            r"(?i)(?:spost\w*|rimand\w*|pass\w*|muov\w*).{0,80}"
            r"fisioterap.{0,100}"
            r"(?:da\s+)?(?P<da>luned[iì]|marted[iì]|mercoled[iì]|gioved[iì])"
            r".{0,40}(?:a\s+|verso\s+)?"
            r"(?P<a>luned[iì]|marted[iì]|mercoled[iì]|gioved[iì])",
            g,
        )
    if m_fisio:
        da = (m_fisio.group("da") or "").strip()
        a = (m_fisio.group("a") or "").strip()
        if da and a and da.lower() != a.lower():
            _add("in_seduta", f"Riprogrammare la fisioterapia da {da} a {a}.")

    # Fisio senza carico (se esplicito)
    if re.search(r"(?i)fisio\w*.{0,40}(?:no|senza|evitare)\s+carico", g):
        _add("restrizione", "Fisioterapia senza carico fino a rivalutazione.")

    # Mézières / respirazione
    if re.search(
        r"(?i)\bm[eé]zi[eè]res\b|respirazion\w*.{0,60}"
        r"(?:diafrag|costal|addomin|torac)|"
        r"(?:lavor\w*|eserciz\w*).{0,40}respiraz",
        g,
    ):
        if re.search(r"(?i)\bm[eé]zi[eè]res\b", g):
            _add("autocura", "Esercizi di respirazione (lavoro Mézières).")
        else:
            _add("autocura", "Esercizi di respirazione diaframmatica/costale.")

    # Massaggio leggero consentito
    if re.search(
        r"(?i)(?:massagg\w*.{0,40}(?:legger|lieve|delicat)|"
        r"(?:legger|lieve|delicat).{0,40}massagg)",
        g,
    ):
        _add("autocura", "Massaggio leggero consentito.")

    # Continuare esercizi domiciliari (autocura)
    if re.search(
        r"(?i)(?:continua\w*|continua\s+a\s+fare|ricominciat\w*|tutti\s+i\s+giorni)"
        r".{0,60}eserciz|"
        r"eserciz.{0,60}(?:tutti\s+i\s+giorni|a\s+casa|domiciliar)",
        g,
    ):
        _add("autocura", "Continuare gli esercizi domiciliari concordati.")

    # Fisioterapia già in corso (altro professionista) — non in autocura né in seduta
    if re.search(
        r"(?i)\b(?:sto\s+(?:facendo|andando)|col\s+fisioterapista|"
        r"dal\s+fisioterapista|ricominciat\w*\s+a\s+fare\s+(?:solo\s+)?"
        r"fisioterap|(?:mese|settiman)\w*.{0,20}fisioterap)\b",
        g,
    ):
        _add(
            "terapie_in_corso",
            "Fisioterapia in corso (altro professionista / percorso già avviato).",
        )

    # Esercizi di oscillazione (es. recupero tendineo — colloquio 222-like)
    if re.search(
        r"(?i)\boscillaz\w*\b.{0,80}\b(?:arto|gamba|braccio|avambraccio)\b|"
        r"\b(?:arto|gamba|braccio)\b.{0,80}\boscillaz\w*\b|"
        r"(?:eserciz\w*|attivit\w*|recupero).{0,60}\boscillaz\w*\b",
        g,
    ):
        _add(
            "autocura",
            "Esercizi di oscillazione dell'arto come indicato in seduta "
            "(recupero funzionalità tendinea).",
        )

    # Evitare/evitando corsa / salto / sollecitazioni (restrizione → bucket autocura)
    if re.search(
        r"(?i)\bevit\w*\b.{0,80}\b(?:corsa|salto|sollecitaz|carichi?\s+di\s+corsa)\w*\b|"
        r"\b(?:corsa|salto)\b.{0,60}\bevit\w*\b|"
        r"\bsenza\b.{0,40}\b(?:corsa|salto)\b|"
        r"\bcarichi?\s+di\s+(?:corsa|salto)\b",
        g,
    ):
        _add(
            "restrizione",
            "Evitare corsa, salto e sollecitazioni importanti sulla regione interessata.",
        )

    # KNT / sblocco eseguito in seduta (solo se esplicito)
    if re.search(
        r"(?i)\b(?:knt|sblocco)\b.{0,60}"
        r"(?:lombo|emilombo|lombosacr|anca|anche|cervical|dorsal)|"
        r"(?:trattamento|sottopost\w*).{0,40}\bknt\b",
        g,
    ):
        _add("in_seduta", "Trattamento KNT / sblocco eseguito in seduta.")

    # Massaggio piede / tendine in percorso di cure (se esplicito)
    if re.search(
        r"(?i)massagg\w*.{0,40}(?:pied|alluce|tendine)|"
        r"(?:pied|alluce|tendine).{0,40}massagg",
        g,
    ):
        _add("in_seduta", "Lavoro/massaggio su piede–tendine come da percorso in corso.")

    # Onde d'urto — no EMS salvo menzione esplicita
    if re.search(
        r"(?i)(?:onde\s+d['\u2019]?\s*urto|\bshockwave\b|shock\s*wave)"
        r"(?:.{0,100}(?:mtp|alluce|primo\s+dito|pied|capsul)|"
        r"(?:mtp|alluce|primo\s+dito|pied|capsul).{0,100}(?:onde\s+d['\u2019]?\s*urto|\bshockwave\b|shock\s*wave)|"
        r"(?:onde\s+d['\u2019]?\s*urto|\bshockwave\b|shock\s*wave))",
        g,
    ):
        _add("in_seduta", _voce_onde_urto(g))

    # Follow-up: timing esplicito (settimane numeriche + «mese e mezzo» / rivedo tra…)
    for line in _estrai_followup_da_grezzo(g):
        _add("followup", line)

    # No farmaci
    if re.search(
        r"(?i)\b(?:no|senza|evitare|non\s+(?:prendere|usare)|niente)\s+"
        r"(?:farmaci|antinfiammator|fans|analgesic)\b",
        g,
    ):
        _add("farmaci", "Nessun farmaco/antinfiammatorio indicato.")

    for k in out:
        out[k] = _dedupe(out[k])
    return out


def indicazioni_flat_da_slot(slots: Dict[str, List[str]]) -> List[str]:
    """Lista piatta per ``indicazioni_terapista`` Step1."""
    ordine = (
        "raccomandazioni_immediate",
        "interventi_in_seduta",
        "esercizi_autocura",
        "monitoraggio_followup",
        "esami_da_prescrivere",
        "farmaci_post_seduta",
    )
    out: List[str] = []
    seen: Set[str] = set()
    for key in ordine:
        for v in slots.get(key) or []:
            k = _norm_key(v)
            if k in seen:
                continue
            seen.add(k)
            out.append(v)
    return out


def _merge_lista_esistente(cur: Any, nuovi: List[str]) -> List[str]:
    base = []
    if isinstance(cur, list):
        base = [str(x).strip() for x in cur if str(x).strip()]
    elif isinstance(cur, str) and cur.strip():
        base = [cur.strip()]
    return _dedupe(base + list(nuovi or []))


def _ripulisci_sedute_non_attestate(plan: Dict[str, Any], grezzo: str) -> None:
    """Rimuove numero_sedute se non compare nel grezzo (anti-allucinazione)."""
    if not (grezzo or "").strip():
        return
    try:
        from core.prescrizione_fisioterapica import (
            estrai_numero_sedute,
            normalizza_voci_prescrizione,
            numero_sedute_globale_da_voci,
            serializza_voci_prescrizione,
        )
    except Exception:
        return

    n_grezzo = estrai_numero_sedute(grezzo)
    n_plan = plan.get("numero_sedute")
    if n_plan and not n_grezzo:
        plan.pop("numero_sedute", None)
        voci = normalizza_voci_prescrizione(plan.get("terapie_prescritte"))
        for v in voci:
            if v.get("numero_sedute") and not n_grezzo:
                v.pop("numero_sedute", None)
        plan["terapie_prescritte"] = serializza_voci_prescrizione(voci)
        glob = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
        if glob is not None:
            plan["numero_sedute"] = glob


_STUB_PLAN_FRAGMENTS = (
    "indicazioni di esercizi/autocura domiciliari",
    "follow-up / rivalutazione concordata",
    "indicazioni di autocura (attività/ginnastica",
    "da definire con il terapista",
    "trattamento manuale / mobilizzazione eseguiti",
    "programmate poche sedute a breve termine",
)

# Follow-up Gemini «canned» senza timing dal grezzo (colloquio 222-like).
_GENERIC_FOLLOWUP_FRAGMENTS = (
    "evoluzione sintomi motivo di consulto",
    "tolleranza alle attività quotidiane",
    "tolleranza alle attivita quotidiane",
    "risposta a trattamento/ esercizi concordati",
    "risposta a trattamento/esercizi concordati",
    "in seduta successiva: mobilità distretti",
    "in seduta successiva: mobilita distretti",
    "sintomi notturni",
)


def _estrai_followup_da_grezzo(grezzo: str) -> List[str]:
    """
    Timing follow-up evidence-gated (corpus-general).

    Copre: «tra 3 settimane», «tra 3-4 settimane», «tra un mese e mezzo»,
    «ti rivedo tra circa un mese», «controllo tra due mesi».
    """
    g = str(grezzo or "")
    if not g.strip():
        return []
    out: List[str] = []

    # 1) N / N–M settimane (pattern storico)
    m_fu = re.search(
        r"(?i)(?:follow[\s\-]?up|rivalutaz\w*|controllo|rivediamoci|ci\s+vediamo|"
        r"tra\s+un\s+mesett)"
        r".{0,60}(?P<n>\d+)\s*[-–/]?\s*(?P<n2>\d+)?\s*settiman",
        g,
    )
    if m_fu:
        n1 = m_fu.group("n")
        n2 = m_fu.group("n2")
        if n2:
            out.append(f"Follow-up tra {n1}–{n2} settimane.")
        else:
            out.append(f"Follow-up tra circa {n1} settimane.")

    # 2) Verbo rivedo/rivalutazione/controllo + «tra <span temporale>»
    #    (anche senza cifra: un mese / un mese e mezzo / due mesi)
    m_span = re.search(
        r"(?i)\b(?:"
        r"(?:ti\s+)?rived(?:o|rei|iamo)|rivediamoci|"
        r"ci\s+(?:rive)?vediamo|"
        r"rivalutaz\w*|controllo|follow[\s\-]?up|appuntamento"
        r")\b.{0,48}\btra\s+(?P<span>"
        r"(?:circa\s+)?"
        r"(?:"
        r"\d+\s*[-–/]?\s*\d*\s*(?:settiman\w*|giorn\w*|mes\w*)|"
        r"(?:un|una)\s+mese(?:\s+e\s+mezzo)?|"
        r"(?:una|un['\u2019]?)\s+settimana|"
        r"(?:due|tre|qualche)\s+(?:settiman\w*|mes\w*|giorn\w*)"
        r")"
        r")",
        g,
    )
    if m_span:
        span = re.sub(r"\s+", " ", (m_span.group("span") or "").strip())
        span = re.sub(r"^(?:circa\s+)+", "circa ", span, flags=re.I).strip()
        if span:
            # Evita doppio se già coperto da pattern settimane numeriche uguale
            cand = f"Rivalutazione tra {span}."
            if not any(_norm_key(cand)[:40] in _norm_key(x) for x in out):
                out.append(cand)

    return out


def _lista_followup_generica(cur: Any) -> bool:
    """True se il follow-up attuale è solo template generico senza timing grezzo."""
    items: List[str] = []
    if isinstance(cur, list):
        items = [str(x).strip() for x in cur if str(x).strip()]
    elif isinstance(cur, str) and cur.strip():
        # monitoraggio spesso è una riga con « · »
        items = [p.strip() for p in re.split(r"\s*·\s*|\n+", cur) if p.strip()]
    if not items:
        return False
    blob = " ".join(items).lower()
    # Se c'è già un timing concreto, non è generico
    if re.search(
        r"(?i)\b(?:\d+\s*(?:settiman|giorn|mes)|mese\s+e\s+mezzo|"
        r"tra\s+(?:circa\s+)?(?:un|una|due|tre)\s+)",
        blob,
    ):
        return False
    hits = sum(1 for frag in _GENERIC_FOLLOWUP_FRAGMENTS if frag in blob)
    return hits >= 2 or (
        hits >= 1 and not re.search(r"(?i)\b(?:rived|appuntament|controllo\s+tra)\b", blob)
    )


def _voce_plan_e_stub(voce: str) -> bool:
    low = str(voce or "").strip().lower()
    if not low:
        return True
    return any(frag in low for frag in _STUB_PLAN_FRAGMENTS)


def _lista_solo_stub(cur: Any) -> bool:
    if cur in (None, "", []):
        return True
    items: List[str] = []
    if isinstance(cur, list):
        items = [str(x).strip() for x in cur if str(x).strip()]
    elif isinstance(cur, str) and cur.strip():
        items = [cur.strip()]
    if not items:
        return True
    return all(_voce_plan_e_stub(x) for x in items)


def arricchisci_plan_da_grezzo(
    plan: Dict[str, Any],
    *,
    grezzo: str = "",
    merge: bool = True,
) -> Dict[str, Any]:
    """
    Integra slot P mancanti dal grezzo (in-place). Binario A: solo esplicito.

    Se lo slot attuale è solo placeholder generico (canned Step1), lo sostituisce
    con i fatti grezzo quando disponibili.
    """
    if not isinstance(plan, dict):
        return {}
    g = str(grezzo or plan.pop("_trascrizione_riferimento", "") or "").strip()
    if len(g) < 80:
        return plan

    slots = estrai_slot_plan_da_grezzo(g)
    mapping = {
        "interventi_in_seduta": "interventi_in_seduta",
        "esercizi_autocura": "esercizi_autocura",
        "monitoraggio_followup": "monitoraggio_followup",
        "esami_da_prescrivere": "esami_da_prescrivere",
        "farmaci_post_seduta": "farmaci_post_seduta",
        "raccomandazioni_immediate": "raccomandazioni_immediate",
        "terapie_in_corso": "terapie_in_corso",
    }

    for src, dst in mapping.items():
        nuovi = slots.get(src) or []
        if not nuovi:
            continue
        cur = plan.get(dst)
        # Follow-up: se il grezzo ha timing concreto e il piano ha solo template
        # generico (evoluzione sintomi / tolleranza ADL…), sostituisci.
        replace_generic_fu = (
            dst == "monitoraggio_followup" and _lista_followup_generica(cur)
        )
        if _lista_solo_stub(cur) or replace_generic_fu:
            # Sostituisci stub/canned con fatti grezzo
            plan[dst] = _dedupe(list(nuovi))
        elif merge and cur not in (None, "", []):
            # Evita di re-introdurre stub già presenti
            cur_clean = [
                x
                for x in (
                    [str(i).strip() for i in cur]
                    if isinstance(cur, list)
                    else ([cur.strip()] if isinstance(cur, str) and cur.strip() else [])
                )
                if not _voce_plan_e_stub(x)
            ]
            # Prefissa timing grezzo (più specifico) alle voci residue
            if dst == "monitoraggio_followup":
                plan[dst] = _merge_lista_esistente(nuovi, cur_clean)
            else:
                plan[dst] = _merge_lista_esistente(cur_clean, nuovi)
        else:
            plan[dst] = _dedupe(list(nuovi))

    # Anche il campo stringa «monitoraggio» generico va sostituito se c'è FU grezzo
    mf_new = plan.get("monitoraggio_followup") or slots.get("monitoraggio_followup") or []
    if isinstance(mf_new, list) and mf_new and _lista_followup_generica(
        plan.get("monitoraggio")
    ):
        plan["monitoraggio"] = " · ".join(str(x) for x in mf_new if str(x).strip())

    # Se il grezzo ha dato fatti concreti, togli stub canned residue
    if any(slots.get(k) for k in slots):
        for key in mapping.values():
            cur = plan.get(key)
            if isinstance(cur, list) and cur:
                cleaned = [x for x in cur if not _voce_plan_e_stub(str(x))]
                plan[key] = cleaned
        mon_s = str(plan.get("monitoraggio") or "").strip()
        if _voce_plan_e_stub(mon_s):
            mf = plan.get("monitoraggio_followup") or []
            if isinstance(mf, list) and mf:
                plan["monitoraggio"] = " · ".join(str(x) for x in mf if str(x).strip())
            else:
                plan["monitoraggio"] = ""

    # Legacy mirror
    if plan.get("interventi_in_seduta") and (
        not plan.get("raccomandazioni_immediate")
        or _lista_solo_stub(plan.get("raccomandazioni_immediate"))
    ):
        plan["raccomandazioni_immediate"] = list(plan["interventi_in_seduta"])
    # Fase A Plan P: non promuovere esercizi_autocura → terapie_prescritte
    # (catalogo / mattonella solo con conferma terapista o cue prescrittivo esplicito).
    if plan.get("esami_da_prescrivere") and not plan.get("esami_consigliati"):
        plan["esami_consigliati"] = list(plan["esami_da_prescrivere"])
    mf = plan.get("monitoraggio_followup")
    if isinstance(mf, list) and mf:
        plan["monitoraggio"] = " · ".join(str(x) for x in mf if str(x).strip())
    elif isinstance(mf, str) and mf.strip():
        plan["monitoraggio"] = mf.strip()

    _ripulisci_sedute_non_attestate(plan, g)
    plan["_plan_arricchito_grezzo"] = True
    return plan


def instrada_indicazioni_a_extract(
    indicazioni: List[str],
) -> Tuple[List[str], List[str], List[str]]:
    """Split indicazioni terapista → in_seduta, autocura, followup."""
    in_seduta: List[str] = []
    autocura: List[str] = []
    followup: List[str] = []
    for ind in indicazioni or []:
        t = str(ind or "").strip()
        if not t:
            continue
        slot = classifica_voce_plan(t)
        if slot == "followup":
            followup.append(t)
        elif slot in ("autocura", "restrizione"):
            autocura.append(t)
        elif slot == "farmaci":
            autocura.append(t)
        elif slot == "esami":
            in_seduta.append(t)
        else:
            in_seduta.append(t)
    return _dedupe(in_seduta), _dedupe(autocura), _dedupe(followup)
