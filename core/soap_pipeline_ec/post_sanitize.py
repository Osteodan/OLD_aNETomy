# -*- coding: utf-8 -*-
"""Post-process EC: anti-loop Assessment, dedupe, no dump S in osservazioni_generiche."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

_MAX_OG_ITEMS = 2
_MAX_OG_WORDS = 150
_MAX_PROBLEMA_DESC = 320

_RX_S_DUMP = re.compile(
    r"(?i)^\s*-\s*(?:cervicale|lombare|spalla|mano|ginocchio|masticazione|percorso)"
)
_RX_RAPP_STEP1 = re.compile(
    r"(?i)rappresentazione\s+del\s+problema\s*\(\s*sintesi\s+step\s*1\s*\)"
)
_RX_DUP_RIFERISCE = re.compile(r"(?i)\b(riferisce\s+){2,}")


def _norm_key(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").strip().lower())
    return t.rstrip(" .;,:")


def _filone_family_key(text: str) -> str:
    """Collassa filoni canned / near-dup (stesso distretto clinico)."""
    t = _norm_key(text)
    if re.search(r"cervico|cranio.?mandib|atm", t):
        return "fam:cervico_atm"
    if re.search(r"assiale|lombare|dorsale", t) and re.search(
        r"sollecit|biomeccan|carico|rachide", t
    ):
        return "fam:assiale"
    if re.search(r"arto\s+superiore|spalla|mano", t):
        return "fam:arto_sup"
    if re.search(r"arto\s+inferiore|anca|ginocch|coxo", t):
        return "fam:arto_inf"
    return t[:80]


def _word_count(s: str) -> int:
    return len(re.findall(r"\w+", str(s or "")))


def _truncate_words(s: str, max_words: int) -> str:
    words = re.findall(r"\S+", str(s or "").strip())
    if len(words) <= max_words:
        return str(s or "").strip()
    return " ".join(words[:max_words]).strip() + "…"


def _dedupe_list(items: List[str], *, seen: Optional[Set[str]] = None) -> List[str]:
    pool = seen if seen is not None else set()
    out: List[str] = []
    for x in items:
        t = str(x or "").strip()
        if not t or len(t) < 4:
            continue
        k = _norm_key(t)
        if k in pool:
            continue
        if len(k) >= 40:
            for s in pool:
                if len(s) >= 40 and (k in s or s in k):
                    break
            else:
                pool.add(k)
                out.append(t)
            continue
        pool.add(k)
        out.append(t)
    return out


def _is_s_dump(text: str, desc_s: str = "") -> bool:
    """
    True solo se il testo ripubblica la S (bullet/elenco etichettato o copia quasi integrale).

    Non flaggare la narrativa Filo rosso EC («Quadro di accesso… In concomitante…»)
    solo perché cita ≥3 distretti: altrimenti sanitize/PDF ricadono sul lead S.
    """
    t = str(text or "").strip()
    if not t:
        return True
    # Narrativa assessment EC — non è dump di S
    if re.match(r"(?is)^\s*quadro\s+di\s+accesso\s*:", t):
        return False
    if _RX_S_DUMP.search(t):
        return True
    if _RX_RAPP_STEP1.search(t):
        return True
    ds = _norm_key(desc_s)
    tk = _norm_key(t)
    if ds and len(tk) >= 80 and (tk in ds or ds in tk):
        return True
    # Solo etichette stile S («- Cervicale:» / «Cervicale: … Lombare: …»), non parole anatomiche nude
    labeled = len(
        re.findall(
            r"(?im)(?:^|\n)\s*-?\s*(?:cervicale|lombare|dorso-?lombare|spalla(?:\s+\w+)?|"
            r"mano(?:\s+\w+)?|ginocchio(?:\s+\w+)?|masticazione|percorso\s+di\s+cure)\s*:",
            t,
        )
    )
    return labeled >= 3


def sanitize_osservazioni_generiche_ec(
    items: Any,
    *,
    desc_sintomi: str = "",
) -> List[str]:
    """Max 2 voci, max 150 parole, no dump S / no duplicati."""
    raw: List[str] = []
    if isinstance(items, str):
        raw = [items] if items.strip() else []
    elif isinstance(items, list):
        raw = [str(x).strip() for x in items if str(x).strip()]
    cleaned: List[str] = []
    for t in raw:
        t = _RX_DUP_RIFERISCE.sub("riferisce ", t).strip()
        if _is_s_dump(t, desc_sintomi):
            continue
        t = _truncate_words(t, _MAX_OG_WORDS)
        if t:
            cleaned.append(t)
    cleaned = _dedupe_list(cleaned)
    return cleaned[:_MAX_OG_ITEMS]


def sanitize_problemi_clinici_ec(problemi: Any, *, desc_sintomi: str = "") -> List[Dict[str, Any]]:
    if not isinstance(problemi, list):
        return []
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for p in problemi:
        if not isinstance(p, dict):
            continue
        row = dict(p)
        desc = str(row.get("descrizione") or "").strip()
        if not desc or _is_s_dump(desc, desc_sintomi):
            desc = _truncate_words(desc.split(".")[0], 40) if desc else ""
        else:
            desc = _truncate_words(desc, 48)
        if not desc or len(desc) < 8:
            continue
        k = _norm_key(desc)[:100]
        fam = _filone_family_key(desc)
        if k in seen or fam in seen:
            continue
        seen.add(k)
        seen.add(fam)
        row["descrizione"] = desc
        if len(desc) > _MAX_PROBLEMA_DESC:
            row["descrizione"] = desc[:_MAX_PROBLEMA_DESC].rsplit(" ", 1)[0] + "…"
        out.append(row)
    return out[:6]


def sanitize_assessment_ec(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Pulizia A post-codifica/sync: anti-loop, no dump S."""
    if not isinstance(soap, dict):
        return soap or {}
    if not (
        soap.get("_soap_pipeline_ec")
        or soap.get("_soap_lock_ec")
    ):
        return soap

    out = dict(soap)
    ass = dict(out.get("assessment") or {}) if isinstance(out.get("assessment"), dict) else {}
    sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
    desc_s = str((sub or {}).get("descrizione_sintomi") or "")

    # EC: osservazioni_generiche disabilitate (no cestino dump)
    ass["osservazioni_generiche"] = []

    pc_raw = ass.get("problemi_clinici")
    pc = sanitize_problemi_clinici_ec(pc_raw, desc_sintomi=desc_s)
    # Rimuovi appendice seeded o duplicati S
    if ass.get("_problemi_seeded_from_s"):
        pc = []
        ass.pop("_problemi_seeded_from_s", None)
    elif pc_raw and not pc:
        pc = []
    ass["problemi_clinici"] = pc

    ip = ass.get("ipotesi_diagnostiche")
    if isinstance(ip, list):
        from core.soap_pipeline_ec.text_quality import (
            frase_incompleta,
            pulisci_testo_clinico,
            tronca_all_ultimo_punto_valido,
        )

        cleaned_ip: List[str] = []
        for x in ip:
            t = tronca_all_ultimo_punto_valido(pulisci_testo_clinico(str(x or "").strip()))
            if t and not frase_incompleta(t) and not _is_s_dump(t, desc_s):
                cleaned_ip.append(_truncate_words(t, 80))
        ass["ipotesi_diagnostiche"] = _dedupe_list(cleaned_ip)[:8]

    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        from core.soap_pipeline_ec.text_quality import (
            frase_incompleta,
            tronca_all_ultimo_punto_valido,
        )

        for bucket in ("risolti", "persistenti", "nuovi"):
            raw = cat.get(bucket)
            if not isinstance(raw, list):
                continue
            cleaned_cat: List[str] = []
            for x in raw:
                t = tronca_all_ultimo_punto_valido(str(x or "").strip())
                if t and not frase_incompleta(t) and not _is_s_dump(t, desc_s):
                    cleaned_cat.append(_truncate_words(t, 60))
            cat[bucket] = _dedupe_list(cleaned_cat)[:12]
        ass["categorizzazione_sintomi"] = cat

    pc_raw = ass.get("problemi_clinici")
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        from core.soap_pipeline_ec.text_quality import (
            pulisci_testo_clinico,
            tronca_all_ultimo_punto_valido,
        )

        sint = str(vi.get("sintesi_interpretativa") or "").strip()
        if sint:
            if _is_s_dump(sint, desc_s):
                try:
                    from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec

                    n_ec = out.get("_step1_normalized")
                    tmp = compile_assessment_ec(
                        out,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=None,
                    )
                    ass_tmp = tmp.get("assessment") if isinstance(tmp.get("assessment"), dict) else {}
                    vi_tmp = ass_tmp.get("valutazione_interpretativa") if isinstance(ass_tmp.get("valutazione_interpretativa"), dict) else {}
                    sint = str(vi_tmp.get("sintesi_interpretativa") or "").strip()
                except Exception:
                    m = re.search(
                        r"(?is)come\s+motivo\s+di\s+consulto\s+riferisce\s+(.+?)(?:\.\s*(?:\n|$)|\Z)",
                        desc_s,
                    )
                    if m:
                        sint = f"Quadro di accesso: {m.group(1).strip()}."
            vi["sintesi_interpretativa"] = tronca_all_ultimo_punto_valido(
                pulisci_testo_clinico(sint)
            ) if sint else ""
        filoni = vi.get("filoni_per_sistema")
        if isinstance(filoni, dict):
            for k, items in list(filoni.items()):
                if isinstance(items, list):
                    filoni[k] = [
                        tronca_all_ultimo_punto_valido(pulisci_testo_clinico(str(x)))
                        for x in items
                        if tronca_all_ultimo_punto_valido(pulisci_testo_clinico(str(x)))
                    ]
        ass["valutazione_interpretativa"] = vi

    out["assessment"] = ass
    out["_assessment_ec_sanitized"] = True
    return out
