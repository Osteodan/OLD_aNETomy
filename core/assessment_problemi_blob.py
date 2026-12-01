# -*- coding: utf-8 -*-
"""Separa descrizioni-problema «blob» (più sintomi distinti in un'unica voce).

Esempio da evitare::
  «Riferisce inoltre difficoltà ad articolare la lingua, mordersi la lingua
  durante il sonno, mal di testa serale» → un solo problema/codice (8A81).

Regole deterministiche:
  - split su virgola/punto e virgola solo se ≥2 segmenti plausibili (≥8 char);
  - oppure se i segmenti mappano a ≥2 concetti nosologici distinti (_IT_EN_CLINICA);
  - preserva tipo/gravità/stato_evolutivo; rinumerazione ``problema_n`` a valle.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_PREFIX_RIFERISCE = re.compile(
    r"(?i)^(?:riferisce\s+(?:inoltre\s+)?|(?:il\s+)?paziente\s+riferisce\s+|presenta\s+)"
)
# Narrativa di presentazione («Il paziente Luca, 41 anni, si presenta…») — NON blob.
_RX_NARRATIVA_PAZIENTE = re.compile(
    r"(?i)^(?:il\s+)?paziente\s+(?:riferisce\b|[A-ZÀÉÈÌÒÙ]|\[[Pp]aziente\])"
)
_RX_NARRATIVA_SI_PRESENTA = re.compile(
    r"(?i)^(?:il\s+)?paziente\b.{0,80}?\bsi\s+presenta\b"
)
_RX_FRAMMENTO_SEGMENTO = re.compile(
    r"(?i)^(?:"
    r"con\s+(?:sensazione|persistente)|"
    r"specialmente\s+(?:in|durante|nei|nelle)|"
    r"inoltre\s+|"
    r"e\s+(?:con|in)\s+"
    r")"
)
_RX_LIMITAZIONE_O = re.compile(r"\s*\|\s*O\s*:", re.I)


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _en_distinti(testo: str) -> List[str]:
    """Concetti EN nosologici distinti riconosciuti nel testo (via mappa IT→EN)."""
    try:
        from core.codici_selezione_da_soap import _IT_EN_CLINICA, _termini_ricerca
    except Exception:
        return []
    t = _norm(testo)
    ens: List[str] = []
    for it_kw in sorted(_IT_EN_CLINICA.keys(), key=len, reverse=True):
        if it_kw in t:
            for en in _termini_ricerca(it_kw, t):
                if en and en not in ens:
                    ens.append(en)
    return ens


def _segmenti_descrizione(desc: str) -> List[str]:
    """Spezza la descrizione in segmenti candidati (senza suffisso | O:)."""
    d = _RX_LIMITAZIONE_O.split(str(desc or ""), maxsplit=1)[0].strip()
    d = _RX_PREFIX_RIFERISCE.sub("", d).strip()
    if not d:
        return []
    parts = re.split(r"\s*,\s*|\s*;\s*", d)
    out = [p.strip().rstrip(".") for p in parts if len(p.strip()) >= 8]
    return out if len(out) >= 2 else [d]


def _segmento_plausibile(seg: str) -> bool:
    """Scarta code di frase e sintomi isolati senza ancoraggio anatomico."""
    s = str(seg or "").strip()
    if len(s) < 12:
        return False
    if _RX_FRAMMENTO_SEGMENTO.match(s):
        return False
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido

        return problema_e_clinicamente_valido(s)
    except Exception:
        return True


def descrizione_e_blob(desc: str) -> bool:
    """True se la descrizione va separata in più problemi."""
    raw = str(desc or "").split("| O:")[0].strip()
    # Prosa «Paziente riferisce …» / «Il paziente X, si presenta…»: le virgole
    # elencano qualificatori o apposizioni, non filoni distinti.
    if _RX_NARRATIVA_PAZIENTE.match(raw) or _RX_NARRATIVA_SI_PRESENTA.match(raw):
        return False
    # Frammenti monchi da split precedente (es. «si presenta per…», «che ha causato…»)
    if re.match(r"(?i)^(?:si\s+presenta|che\s+ha\s+causato)\b", raw):
        return False
    segs = _segmenti_descrizione(desc)
    if len(segs) < 2:
        return False
    if len(segs) >= 3:
        return True
    # 2 segmenti: split solo se concetti nosologici distinti
    ens_all: set[str] = set()
    for s in segs:
        ens_all.update(_en_distinti(s))
    if len(ens_all) >= 2:
        return True
    # due segmenti lunghi e indipendenti (es. lingua + mal di testa senza mappa lingua)
    return all(len(s) >= 12 for s in segs)


def split_problema_blob(problema: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(problema, dict):
        return []
    desc = str(problema.get("descrizione") or "").strip()
    if not desc or not descrizione_e_blob(desc):
        return [problema]
    segs = [s for s in _segmenti_descrizione(desc) if _segmento_plausibile(s)]
    if len(segs) < 2:
        return [problema]
    out: List[Dict[str, Any]] = []
    for seg in segs:
        cp = dict(problema)
        cp["descrizione"] = seg[:280]
        out.append(cp)
    return out


def split_problemi_blob(problemi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Espande problemi blob; rinumerazione ``problema_n`` 1..N."""
    flat: List[Dict[str, Any]] = []
    for p in problemi or []:
        if isinstance(p, dict):
            flat.extend(split_problema_blob(p))
    for i, p in enumerate(flat, start=1):
        p["problema_n"] = i
    return flat


_RX_STUB_PAZIENTE = re.compile(
    r"(?i)^(?:il\s+|la\s+)?paziente\s*[·•\-\u2013\u2014:]?\s*$"
)
_RX_FRAG_NARRATIVA = re.compile(
    r"(?i)^(?:si\s+presenta\b|che\s+ha\s+causato\b|a\s+seguito\s+di\b|"
    r"avvenuto\b|insorte\s+(?:a\s+seguito|dopo)\b)"
)
_RX_INTRO_PAZIENTE = re.compile(
    r"(?i)^(?:il\s+|la\s+)?paziente\b"
)


def descrizione_e_stub_paziente(desc: str) -> bool:
    """True se resta solo «Il paziente» / «Il paziente ·» dopo name-scrub."""
    d = str(desc or "").split("| O:")[0].strip().strip(" ·•-–—:")
    if not d:
        return True
    if _RX_STUB_PAZIENTE.match(d):
        return True
    # «Il paziente,» / «Il paziente.» senza coda clinica
    if re.match(r"(?i)^(?:il\s+|la\s+)?paziente\s*[,.]?\s*$", d):
        return True
    return False


def descrizione_e_frammento_narrativa_split(desc: str) -> bool:
    """Frammento monco da split errato di «Il paziente… si presenta… che ha causato…»."""
    d = str(desc or "").split("| O:")[0].strip()
    if not d:
        return False
    if _RX_FRAG_NARRATIVA.match(d):
        return True
    return False


def scrub_etichetta_problema_distretto(desc: str) -> str:
    """
    Allinea etichette P1 / motivazione codici al distretto reale del corpo
    (es. «Mano: … dito del piede» → «Piede: …»).
    """
    raw = str(desc or "").strip()
    if not raw:
        return ""
    o_suffix = ""
    if "| O:" in raw:
        head, _, tail = raw.partition("| O:")
        raw = head.strip()
        o_suffix = " | O:" + tail
    titolo = ""
    corpo = raw
    m = re.match(r"^([^:]{2,40})\s*:\s+(.+)$", raw, re.DOTALL)
    if m:
        titolo, corpo = m.group(1).strip(), m.group(2).strip()
    try:
        from core.osservazioni_esame_referto import _scrub_prefissi_mano_se_corpo_piede

        corpo = _scrub_prefissi_mano_se_corpo_piede(corpo)
    except Exception:
        pass
    try:
        from core.distretto_da_master import ritolola_titolo_se_corpo_master

        nuovo_tit = ritolola_titolo_se_corpo_master(titolo, corpo)
        if nuovo_tit and nuovo_tit.strip():
            titolo = nuovo_tit.strip()
    except Exception:
        # Fallback locale: mash mano/polso + piede
        if titolo and re.search(r"(?i)\b(?:mano|polso)\b", titolo) and re.search(
            r"(?i)\b(?:pied[ei]\b|alluce|dito\s+del\s+piede|primo\s+dito)\b", corpo
        ):
            titolo = "Piede"
    corpo = re.sub(r"\s+", " ", corpo).strip(" ,;:-")
    if corpo and corpo[0].islower():
        corpo = corpo[0].upper() + corpo[1:]
    if titolo and corpo:
        out = f"{titolo}: {corpo}"
    else:
        out = corpo or titolo or raw
    return (out + o_suffix).strip()


def compact_problemi_frammenti_narrativi(
    problemi: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Ricompone P spezzati da blob-split errato su narrativa di presentazione
    e scarta stub «Il paziente» post name-scrub. Rinumerazione 1..N.
    """
    items: List[Dict[str, Any]] = []
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        cp = dict(p)
        desc = scrub_etichetta_problema_distretto(str(cp.get("descrizione") or ""))
        cp["descrizione"] = desc
        if descrizione_e_stub_paziente(desc.split("| O:")[0]):
            continue
        items.append(cp)

    if len(items) < 2:
        for i, p in enumerate(items, start=1):
            p["problema_n"] = i
        return items

    def _core(p: Dict[str, Any]) -> str:
        return str(p.get("descrizione") or "").split("| O:")[0].strip()

    def _is_full_intro(d: str) -> bool:
        if not _RX_INTRO_PAZIENTE.match(d):
            return False
        return "si presenta" in d.lower() or len(d) > 60

    full_intros = [p for p in items if _is_full_intro(_core(p))]
    # Se esiste almeno una intro completa, scarta frammenti monchi e intro corte
    # già coperte dalla narrativa lunga (caso P1–P4 da split errato).
    if full_intros:
        # tieni l'intro più ricca (più lunga) tra duplicate
        best = max(full_intros, key=lambda p: len(_core(p)))
        best_n = _norm(_core(best))
        kept: List[Dict[str, Any]] = [best]
        for p in items:
            if p is best:
                continue
            d = _core(p)
            if descrizione_e_frammento_narrativa_split(d):
                continue
            if _RX_INTRO_PAZIENTE.match(d) and (
                _norm(d) in best_n or best_n.startswith(_norm(d)[:40])
            ):
                continue
            # Intro più corta quasi-duplicata
            if _is_full_intro(d) and (
                _norm(d[:50]) in best_n or _norm(d) in best_n
            ):
                continue
            kept.append(p)
        items = kept
    else:
        # Nessuna intro completa: unisci catene di frammenti contigui
        out: List[Dict[str, Any]] = []
        buf: Optional[Dict[str, Any]] = None

        def _flush() -> None:
            nonlocal buf
            if buf is not None:
                out.append(buf)
                buf = None

        for p in items:
            desc = _core(p)
            is_frag = descrizione_e_frammento_narrativa_split(desc)
            if buf is None:
                buf = dict(p)
                continue
            buf_desc = _core(buf)
            if is_frag or (
                descrizione_e_frammento_narrativa_split(buf_desc) and is_frag
            ):
                o_tail = ""
                full_buf = str(buf.get("descrizione") or "")
                if "| O:" in full_buf:
                    _, _, o_tail = full_buf.partition("| O:")
                    o_tail = " | O:" + o_tail
                merged = (
                    f"{buf_desc.rstrip(' .,;')}, "
                    f"{desc[0].lower() + desc[1:] if desc else desc}"
                )
                buf["descrizione"] = (merged.strip() + o_tail).strip()
                continue
            if is_frag and not descrizione_e_frammento_narrativa_split(buf_desc):
                o_tail = ""
                full_buf = str(buf.get("descrizione") or "")
                if "| O:" in full_buf:
                    _, _, o_tail = full_buf.partition("| O:")
                    o_tail = " | O:" + o_tail
                merged = (
                    f"{buf_desc.rstrip(' .,;')}, "
                    f"{desc[0].lower() + desc[1:] if desc else desc}"
                )
                buf["descrizione"] = (merged.strip() + o_tail).strip()
                continue
            _flush()
            buf = dict(p)
        _flush()
        items = out

    flat: List[Dict[str, Any]] = []
    for p in items:
        d0 = _core(p)
        if _RX_INTRO_PAZIENTE.match(d0) or _RX_NARRATIVA_SI_PRESENTA.match(d0):
            flat.append(p)
        elif descrizione_e_frammento_narrativa_split(d0):
            flat.append(p)
        else:
            flat.extend(split_problema_blob(p))
    for i, p in enumerate(flat, start=1):
        p["problema_n"] = i
    return flat


def concetti_distinti_da_frase(frase: str) -> List[str]:
    """Termini IT nosologici distinti in una frase (per concetti/codici, non blob UI)."""
    try:
        from core.codici_selezione_da_soap import (
            _IT_EN_CLINICA,
            _TERMINI_DISTRETTO_SENSIBILE,
            _resolve_en_distretto,
        )
    except Exception:
        return []
    t = _norm(frase)
    visti_en: set[str] = set()
    termini: List[str] = []
    for it_kw in sorted(_IT_EN_CLINICA.keys(), key=len, reverse=True):
        if it_kw not in t:
            continue
        en = _resolve_en_distretto(it_kw, t)
        if not en:
            if it_kw in _TERMINI_DISTRETTO_SENSIBILE:
                # Mantieni il termine IT: il contesto della frase intera servirà a valle.
                en_key = f"it:{it_kw}"
            else:
                en = _IT_EN_CLINICA[it_kw]
                en_key = en
        else:
            en_key = en
        if en_key in visti_en:
            continue
        visti_en.add(en_key)
        termini.append(it_kw)
    return termini
