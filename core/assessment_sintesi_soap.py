# -*- coding: utf-8 -*-
"""Sintesi clinica per la sezione A — Contesto + Lettura.

- Contesto clinico: prosa fedele al corso paziente in **S** (``descrizione_sintomi``);
  niente dump O («All'esame obiettivo…») né riordino per distretto.
- Lettura clinica: layer interpretativo (ragionamento, panorama ipotesi, rete/O in sintesi).
- S non viene riscritta da Contesto/A (SOAP_S_CANONE).

Non è una copia SOAP S→O→A→P e non ripete A dentro sé stessa.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

PRIORITA_MOTIVO_ATTUALE = 1
PRIORITA_PREGRESSO_RILEVANTE = 2
PRIORITA_ANAMNESI_SECONDARIA = 3

_MAX_SINTESI = 2000
_MAX_S_NARR = 720
_MAX_ETICHETTA = 100
_MAX_REPERTO = 160

# Titoli legacy da SOAP-dump / frazionamento interno da non ripresentare nel quadro A.
_TITOLI_SINTESI_SKIP = frozenset(
    {
        "valutazione (a)",
        "orientamento terapeutico (p)",
        "sintesi clinica (s–o–a–p)",
        "sintesi clinica (s-o-a-p)",
    }
)
# Tutto converge su due sole sezioni funzionali di A.
_TITOLI_SINTESI_REMAP = {
    "dal colloquio (s)": "Contesto clinico",
    "esame obiettivo (o)": "Contesto clinico",
    "inquadramento clinico": "Contesto clinico",
    "riscontri essenziali": "Contesto clinico",
    "indicatori e andamento": "Contesto clinico",
    "andamento": "Contesto clinico",
    "lettura interpretativa": "Lettura clinica",
    "ipotesi di lavoro": "Lettura clinica",
}
_TITOLO_CONTESTO = "Contesto clinico"
_TITOLO_LETTURA = "Lettura clinica"


_RX_SPAZI = re.compile(r"\s+")
_RX_PUNTEGG = re.compile(r"[.!?…]+$")
_RX_CODA_INCOMPLETA = re.compile(
    r"(?i)(?:\b(?:il|lo|la|i|gli|le|un|una|uno|di|da|a|ad|al|allo|alla|ai|agli|alle|"
    r"del|dello|della|dei|degli|delle|con|come|per|su|sul|sulla|e|ed|o|od|che|"
    r"in|nel|nello|nella|nei|negli|nelle|tra|fra)\s*|"
    r"[,:;]\s*|\b(?:attenzione|livello|regione|particolare)\s*|"
    r"['\"«]\s*)$"
)
_RX_STOP_TOKEN = frozenset(
    {
        "il", "lo", "la", "i", "gli", "le", "un", "una", "uno", "di", "da", "a", "ad",
        "al", "alla", "del", "della", "dei", "delle", "con", "come", "per", "su", "e",
        "ed", "o", "che", "in", "nel", "nella", "tra", "fra", "non", "si", "se", "più",
        "piu", "molto", "anche", "ancora", "già", "gia", "the", "and", "of", "to",
        "è", "e'", "sono", "ha", "hanno", "essere", "stato", "stata",
    }
)

# Frammenti / meta / anamnesi non usabili come «filone» in sintesi.
_RX_SPAZATURA = re.compile(
    r"(?i)^(?:"
    r"ma\b|e\s+ma\b|come\b|indicando\b|con\s+intensit|"
    r"insorto\b|peggiorato\b|migliorato\b|"
    r"da\s+anamnesi|cio[eè]\s+avere|unandatura|"
    r"paziente\s+riferisce\s+che\b|"
    r"limitazione\s+funzionale\s+in\s+seduta\b"
    r")"
)
_RX_META_IN_SEDUTA = re.compile(
    r"(?i)^\s*limitazione\s+funzionale\s+in\s+seduta\s*[—–\-:]\s*"
)
_RX_ANAMNESI_SPURIA = re.compile(
    r"(?i)(?:"
    r"da\s+anamnesi\s+patologica|cio[eè]\s+avere|"
    r"soap\s*s\s*\)|cardioaspir|psa\b|assume\s+farmac"
    r")"
)
_RX_MODULO_TECNICO = re.compile(
    r"(?i)\bmodulo\s+[a-zàèéìòù\-]+(?:\s+[a-zàèéìòù\-]+){0,4}"
)
# Reperti d'esame / tag interni, non problemi clinici leggibili.
_RX_REPERT_TELEGRAM = re.compile(
    r"(?i)^(?:"
    r"tono\s+muscolare|tensione(?:\s+muscolare)?|dolorabilit|"
    r"rigidit[aà]|limitazione\s+di\s+(?:movimento|rom)|rom\b"
    r")"
)
_RX_NARRATIVA_S_IN_PROBLEMA = re.compile(
    r"(?i)^(?:il\s+|la\s+)?(?:paziente\s+)?riferisce\b|"
    r"^nuovo\s+fastidio\b|"
    r"descritto\s+come\b"
)
# Giudizi emotivi non clinici (es. «magico e bellissimo»).
_RX_FLUFF_EMPATICO = re.compile(
    r"(?i)(?:,\s*)?(?:descrivendo|descritto(?:\s+come)?|definend[oa]|considerand[oa])\s+"
    r"(?:il\s+)?(?:percorso|trattamento|terapia|esito)?[^.]{0,80}?"
    r"(?:magico|bellissimo|fantastico|miracoloso|straordinario)\w*"
    r"(?:\s+e\s+\w+){0,3}"
)
_RX_CLAUSOLA_DOLOR_RISOLTO = re.compile(
    r"(?i)(?:,\s*|\s+e\s+)(?:che\s+)?"
    r"(?:il\s+)?dolore\s+\w*\s*(?:è|e')\s+"
    r"(?:passato|scomparso|svanito|risolto)\s*(?:completamente)?"
)
_RX_MIGLIORAMENTO_DOLOR = re.compile(
    r"(?i)\b(?:netto\s+|lieve\s+|progressivo\s+|generale\s+)?miglioramento\b"
    r".{0,40}\bdolor|\bdolor\w*.{0,40}\bmiglior"
)
# «Riferisce tuttavia, il collo ha…» (connettivo mal piazzato dopo riferisce)
_RX_RIFERISCE_CONNETTIVO = re.compile(
    r"(?i)^riferisce\s+(tuttavia|inoltre|per[oò]|comunque|anzi|infatti)\s*,\s*"
)
_RX_RIFERISCE_SENZA_CHE = re.compile(
    r"(?i)^riferisce\s+((?:il|lo|la|i|gli|le|un|una)\b.+)$"
)
_RX_REPERT_O_SOGGETTIVO = re.compile(
    r"(?i)(?:^|\b)(?:paziente\s+)?riferisce\b|"
    r"^valutazione\s+funzionale\s*:|"
    r"^reperto\s+clinico\s*:"
)


def _tronca_a_parola(s: str, n: int) -> str:
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].strip(" -–—:;,.")
    return (cut + "…") if cut else s[:n].strip()


def _as_dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _as_list(v: Any) -> List[Any]:
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        return [v]
    return []


def _norm(s: Any) -> str:
    return _RX_SPAZI.sub(" ", str(s or "").strip())


def _cap(s: str) -> str:
    s = _norm(s)
    if not s:
        return ""
    return s[0].upper() + s[1:] if len(s) > 1 else s.upper()


def _lc(s: str) -> str:
    s = _norm(s)
    if not s:
        return ""
    return s[0].lower() + s[1:] if len(s) > 1 else s.lower()


def _frase(s: str) -> str:
    s = _norm(s).strip(" ;,")
    if not s:
        return ""
    if not _RX_PUNTEGG.search(s):
        s += "."
    return _cap(s)


def _join_frasi(parts: Sequence[str]) -> str:
    out: List[str] = []
    for p in parts:
        raw = _norm(p)
        if not raw or _coda_incompleta(raw.rstrip(".!?")):
            continue
        out.append(_frase(raw) if not _RX_PUNTEGG.search(raw) else _cap(raw))
    return " ".join(out)


def _coda_incompleta(s: str) -> bool:
    """True se la stringa sembra tagliata a metà."""
    t = _norm(s).rstrip(".")
    if not t:
        return True
    if t.endswith("…") or t.endswith("..."):
        return True
    if _RX_CODA_INCOMPLETA.search(t):
        return True
    if t.endswith(("/", "-", "—", "–")):
        return True
    return False


def _tokeni_significativi(s: str) -> set:
    toks = re.findall(r"[a-zàèéìòù0-9]{3,}", _lc(s), flags=re.IGNORECASE)
    return {t for t in toks if t not in _RX_STOP_TOKEN}


def _sovrapposto(a: str, b: str, soglia: float = 0.4) -> bool:
    ta, tb = _tokeni_significativi(a), _tokeni_significativi(b)
    if not ta or not tb:
        aa, bb = _lc(a), _lc(b)
        if len(aa) >= 12 and aa in bb:
            return True
        if len(bb) >= 12 and bb in aa:
            return True
        return False
    inter = len(ta & tb)
    if inter <= 0:
        return False
    return (inter / float(min(len(ta), len(tb)))) >= soglia


def _spezza_frasi_contesto(testo: str) -> List[str]:
    """Spezza prosa Contesto in frasi (punto / ; / newline), ordine cronologico."""
    raw = _norm(testo)
    if not raw:
        return []
    pezzi = re.split(r"(?<=[.!?])\s+|\n+|;\s+(?=[A-ZÀÈÉÌÒÙ\"«])", raw)
    out: List[str] = []
    for p in pezzi:
        t = _norm(p).strip(" ;,")
        if len(t) < 12:
            continue
        out.append(t)
    return out


def dedup_contesto_clinico_frasi(frasi: Sequence[str]) -> List[str]:
    """
    Cleanup leggero del Contesto: spezza e toglie near-duplicati **in ordine**.

    Non raggruppa per distretto (niente bucket cervicale/lombare/altro che
    spostano «Successivamente manipolazione…» fuori dalla cronologia S).
    Non modifica S/O in SOAP: solo il testo del blocco Contesto (voce paziente).
    """
    espansi: List[str] = []
    for f in frasi or []:
        pezzi = _spezza_frasi_contesto(str(f or ""))
        if pezzi:
            espansi.extend(pezzi)
        else:
            t = _norm(f)
            if t:
                espansi.append(t)
    return _dedup_frasi_narrativa(espansi)


def _etichetta_grezza(desc: Any) -> str:
    try:
        from core.assessment_discorso_clinico import etichetta_problema_pulita

        s = etichetta_problema_pulita(desc)
    except Exception:
        s = _norm(str(desc or "").split("| O:")[0])
    s = _RX_META_IN_SEDUTA.sub("", s).strip(" —–-:;")
    s = _norm(s)
    if s.count("'") % 2 == 1:
        s = s.rstrip("'").strip()
    if s.count('"') % 2 == 1:
        s = s.rstrip('"').strip()
    return s


def _etichetta_sintesi(desc: Any) -> str:
    """Etichetta corta e sana; mai troncata a metà — se non sta, si scarta."""
    raw = _etichetta_grezza(desc)
    if not raw or len(raw) < 8:
        return ""
    if _RX_SPAZATURA.search(raw) or _RX_ANAMNESI_SPURIA.search(raw):
        return ""
    if raw[0].islower() and not raw.lower().startswith(("atm", "vas", "phs", "scc")):
        return ""
    if _coda_incompleta(raw):
        return ""
    if len(raw) > _MAX_ETICHETTA:
        return ""
    if re.search(
        r"(?i)\b(?:è|e')\s+possibile\b|\bma\s+con\b|\bcon\s+difficol|\bunandatura\b|"
        r"\bbastoncini\b|\bbattito\s+cardiaco\b|\bdescrive\b|\bmagico\b|"
        r"\bper\s+l['']attivit",
        raw,
    ):
        return ""
    if _RX_REPERT_TELEGRAM.search(raw) or _RX_NARRATIVA_S_IN_PROBLEMA.search(raw):
        return ""
    # Tag telegrafici tipo «Tono muscolare rachide lombare» (senza articolo/preposizione)
    if (
        len(raw.split()) >= 3
        and not re.search(
            r"(?i)\b(?:di|del|dello|della|dei|degli|delle|al|alla|con|da|in|su)\b",
            raw,
        )
        and not re.search(r"(?i)(?:algia|odinia|opatia|osi|ite|oma|rome|frattura|protesi)\b", raw)
    ):
        return ""
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido

        if not problema_e_clinicamente_valido(raw):
            return ""
    except Exception:
        pass
    return raw


def _dedup(items: Sequence[str]) -> List[str]:
    out: List[str] = []
    for it in items:
        s = _norm(it)
        if not s or _coda_incompleta(s):
            continue
        replaced = False
        for i, prev in enumerate(out):
            if _lc(s) == _lc(prev) or _sovrapposto(s, prev, 0.55):
                if len(s) < len(prev):
                    out[i] = s
                replaced = True
                break
        if not replaced:
            out.append(s)
    return out


def _dedup_frasi_narrativa(frasi: Sequence[str]) -> List[str]:
    kept: List[str] = []
    for f in frasi:
        s = _norm(f)
        if not s or _coda_incompleta(s.rstrip(".!?")):
            continue
        dup_idx = None
        for i, k in enumerate(kept):
            if _sovrapposto(s, k, 0.5):
                dup_idx = i
                break
        if dup_idx is not None:
            if len(s) > len(kept[dup_idx]):
                kept[dup_idx] = s
            continue
        kept.append(s)
    return kept


def _priorita(p: Dict[str, Any]) -> int:
    try:
        from core.assessment_referto_compose import coerce_priorita_int

        return coerce_priorita_int(
            p.get("priorita"), default=PRIORITA_ANAMNESI_SECONDARIA
        )
    except Exception:
        try:
            return int(p.get("priorita") or PRIORITA_ANAMNESI_SECONDARIA)
        except (TypeError, ValueError):
            return PRIORITA_ANAMNESI_SECONDARIA


def _split_problemi(
    problemi: Sequence[Dict[str, Any]],
) -> Tuple[List[str], List[str], Dict[str, int]]:
    attivi: List[str] = []
    contesto: List[str] = []
    stati: Dict[str, int] = {}
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        raw = str(p.get("descrizione") or p.get("diagnosi") or p.get("label") or "").strip()
        lab = _etichetta_sintesi(raw)
        pr = _priorita(p)
        tipo = str(p.get("tipo") or "").strip().lower()
        if pr == PRIORITA_MOTIVO_ATTUALE or (
            pr < PRIORITA_PREGRESSO_RILEVANTE and tipo == "attuale"
        ):
            st = str(p.get("stato_evolutivo") or "").strip().lower() or "non_valutato"
            stati[st] = stati.get(st, 0) + 1
            if lab:
                attivi.append(lab)
        elif pr == PRIORITA_PREGRESSO_RILEVANTE and lab:
            contesto.append(lab)
    return _dedup(attivi)[:3], _dedup(contesto)[:2], stati


def _ripara_avvio_riferisce(s: str) -> str:
    """Corregge avvii spezzati tipo «Riferisce tuttavia, il collo ha…»."""
    t = _norm(s)
    if not t:
        return ""
    m = _RX_RIFERISCE_CONNETTIVO.match(t)
    if m:
        conn = m.group(1).lower().replace("ò", "o")
        resto = t[m.end() :].strip().strip(",")
        if not resto:
            return ""
        if conn in ("tuttavia", "pero", "però", "comunque"):
            label = "Tuttavia" if conn == "tuttavia" else ("Però" if "per" in conn else "Comunque")
            return f"{label} riferisce che {_lc(resto)}"
        if conn == "inoltre":
            return f"Riferisce inoltre che {_lc(resto)}"
        return f"Riferisce che {_lc(resto)}"
    if _RX_RIFERISCE_SENZA_CHE.match(t) and not re.match(r"(?i)^riferisce\s+che\b", t):
        corpo = _RX_RIFERISCE_SENZA_CHE.match(t).group(1)
        # Solo se sembra una proposizione (soggetto + verbo), non un SN («riferisce dolore lombare»)
        if re.search(
            r"(?i)\b(ha|hanno|è|e'|sono|presenta|d[aà]|danno|risulta|risultano|"
            r"resta|restano|compare|compaiono)\b",
            corpo,
        ):
            return "Riferisce che " + _lc(corpo)
    return t


def _ripulisci_prosa_s(s: str) -> str:
    """Toglie fluff emotivo e ridondanze sintomatiche nella stessa frase."""
    t = _norm(s)
    if not t:
        return ""
    t = _ripara_avvio_riferisce(t)
    t = _RX_FLUFF_EMPATICO.sub("", t)
    # Variante ASR/AI: «definendo lesperienza come magica…»
    t = re.sub(
        r"(?i)(?:,\s*)?(?:definend[oa]|descrivendo|considerand[oa]|descritto\s+come)\s+"
        r"(?:l['']?\s*)?(?:esperienza|percorso|esito|trattamento|terapia)?"
        r"[^.]{0,80}?(?:magico|bellissimo|fantastico|miracoloso|straordinario)\w*"
        r"(?:\s+e\s+\w+){0,3}['\"]?",
        "",
        t,
    )
    if _RX_MIGLIORAMENTO_DOLOR.search(t):
        t = _RX_CLAUSOLA_DOLOR_RISOLTO.sub("", t)
    # «passaggio completo del dolore» ≈ risoluzione (ridondante con miglioramento)
    if re.search(r"(?i)\bmiglioramento\b", t):
        t = re.sub(
            r"(?i)(?:,\s*|\s+e\s+)?(?:un\s+)?passaggio\s+completo\s+del\s+dolore",
            "",
            t,
        )
    t = re.sub(r"\s*,\s*,+", ", ", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;")
    t = t.rstrip("'\"«»").strip(" ,;")
    # Frammento nominale → frase con verbo di referenza
    if re.match(
        r"(?i)^(un|una)\s+(?:netto\s+|lieve\s+|progressivo\s+|generale\s+)?"
        r"(?:miglioramento|peggioramento|aumento|riduzione)\b",
        t,
    ) and not re.search(r"(?i)\b(?:riferisce|descrive|segnala|nota|presenta)\b", t):
        t = "Riferisce " + _lc(t)
    return _norm(t)


def _pulisci_narrativa_s(txt: str) -> str:
    s = _norm(txt)
    if not s:
        return ""
    s = re.sub(r"(?i)^#+\s*", "", s)
    pezzi = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    tenuti: List[str] = []
    for p in pezzi:
        p = _ripulisci_prosa_s(p)
        if not p:
            continue
        if _RX_ANAMNESI_SPURIA.search(p):
            continue
        if re.search(r"(?i)^(?:anamnesi|baseline|farmac|terapia\s+cronica)", p):
            continue
        if _coda_incompleta(p.rstrip(".!?")):
            continue
        if not _RX_PUNTEGG.search(p):
            p = p + "."
        tenuti.append(p)
        if len(tenuti) >= 4:
            break
    tenuti = _dedup_frasi_narrativa(tenuti)
    if not tenuti:
        fallback = _ripulisci_prosa_s(s)
        if fallback and not _RX_PUNTEGG.search(fallback):
            fallback = fallback + "."
        return (
            fallback
            if fallback
            and not _coda_incompleta(fallback.rstrip(".!?"))
            and len(fallback) <= _MAX_S_NARR
            else ""
        )
    out = " ".join(tenuti)
    while len(out) > _MAX_S_NARR and len(tenuti) > 1:
        tenuti = tenuti[:-1]
        out = " ".join(tenuti)
    if len(out) > _MAX_S_NARR:
        return ""
    return out


def _estrai_s(soap: Dict[str, Any]) -> Dict[str, Any]:
    sub = _as_dict(soap.get("subjective"))
    motivo = (
        _norm(sub.get("motivo_consulto"))
        or _norm(sub.get("motivo"))
        or _norm(sub.get("motivo_della_visita"))
    )
    if motivo and (
        _RX_SPAZATURA.search(motivo) or _coda_incompleta(motivo) or len(motivo) > 140
    ):
        motivo = ""

    raw_s = _norm(sub.get("descrizione_sintomi")) or _norm(sub.get("sintomi_riferiti"))
    # Contesto: prosa intera (niente taglio a 4 frasi), ma con ripulitura fluff.
    sintomi_full = ""
    if raw_s:
        try:
            from core.clinical_narrative_flow import _is_elenco_puntato_sintomi

            if _is_elenco_puntato_sintomi(raw_s):
                pezzi = [
                    re.sub(r"^[-*•]\s*", "", ln).strip().rstrip(".")
                    for ln in raw_s.splitlines()
                    if re.sub(r"^[-*•]\s*", "", ln).strip()
                ]
                raw_s = ". ".join(p for p in pezzi if p)
                if raw_s and not _RX_PUNTEGG.search(raw_s):
                    raw_s += "."
        except Exception:
            pass
        pezzi_ok: List[str] = []
        for p in re.split(r"(?<=[.!?])\s+", raw_s):
            cleaned = _ripulisci_prosa_s(p)
            if not cleaned or _coda_incompleta(cleaned.rstrip(".!?")):
                continue
            if _RX_ANAMNESI_SPURIA.search(cleaned):
                continue
            if not _RX_PUNTEGG.search(cleaned):
                cleaned = cleaned + "."
            pezzi_ok.append(cleaned)
        pezzi_ok = _dedup_frasi_narrativa(pezzi_ok)
        sintomi_full = " ".join(pezzi_ok).strip()
    sintomi_txt = sintomi_full
    if not sintomi_txt:
        sintomi_txt = _pulisci_narrativa_s(
            _norm(sub.get("descrizione_sintomi")) or _norm(sub.get("sintomi_riferiti"))
        )

    bullets: List[str] = []
    for key in ("sintomi_attuali", "sintomi"):
        for x in _as_list(sub.get(key)):
            lab = _etichetta_sintesi(x)
            if lab:
                bullets.append(lab)
    return {
        "motivo": motivo,
        "sintomi_txt": sintomi_txt,
        "bullets": _dedup(bullets)[:3],
    }


def _regione_corta(mod: str) -> str:
    s = _norm(mod)
    s = _RX_MODULO_TECNICO.sub("", s).strip(" —–-")
    # «Modulo Costo-Toraco-Lombare» → «costo-toraco-lombare» già tolto; fallback
    s = re.sub(r"(?i)^modulo\s+", "", s).strip()
    # semplifica nomi lunghi
    aliases = (
        (r"(?i)occipito.?cervico.?toracico|cervicale", "cervicale"),
        (r"(?i)costo.?toraco.?lombare|lombare", "lombare"),
        (r"(?i)scapolo.?palmare|spalla", "spalla"),
        (r"(?i)podalico|caviglia|piede", "arto inferiore"),
        (r"(?i)coxo|anca|pelv", "bacino/anca"),
    )
    low = s.lower()
    for rx, alias in aliases:
        if re.search(rx, low) or re.search(rx, mod):
            return alias
    if len(s) > 28:
        return ""
    return s


def _estrai_o(soap: Dict[str, Any]) -> Dict[str, Any]:
    obj = _as_dict(soap.get("objective"))
    ds = [d for d in _as_list(obj.get("disfunzioni_somatiche")) if isinstance(d, dict)]
    tp = [t for t in _as_list(obj.get("trigger_points")) if isinstance(t, dict)]

    n_tc = 0
    regioni: List[str] = []
    for d in ds:
        tart = d.get("tart") if isinstance(d.get("tart"), dict) else {}
        try:
            t_n = int(tart.get("T") or 0)
        except (TypeError, ValueError):
            t_n = 0
        try:
            tc_n = int(tart.get("Tc", tart.get("TC")) or 0)
        except (TypeError, ValueError):
            tc_n = 0
        if max(t_n, tc_n) >= 1:
            n_tc += 1
            reg = _regione_corta(
                str(d.get("regione") or d.get("modulo") or d.get("nodo") or "")
            )
            if reg:
                regioni.append(reg)

    oss: List[str] = []
    for key in ("osservazioni_esame", "osservazioni", "reperti"):
        raw = obj.get(key)
        lines = raw if isinstance(raw, list) else ([raw] if isinstance(raw, str) and raw.strip() else [])
        for x in lines:
            s = _etichetta_sintesi(x)
            if not s:
                s = _etichetta_grezza(x)
            if not s or len(s) < 12:
                continue
            if len(s) > _MAX_REPERTO or _coda_incompleta(s):
                continue
            if _RX_ANAMNESI_SPURIA.search(s) or s[0].islower():
                continue
            # Non mettere in O il racconto del paziente o etichette meta
            if _RX_REPERT_O_SOGGETTIVO.search(s):
                continue
            oss.append(s)
    return {
        "n_tc": n_tc,
        "n_ds": len(ds),
        "n_tp": len(tp),
        "regioni": _dedup(regioni)[:3],
        "osservazioni": _dedup(oss)[:2],
    }


def _estrai_p(soap: Dict[str, Any]) -> List[str]:
    plan = _as_dict(soap.get("plan"))
    keys = (
        "suggerimenti_terapeutici",
        "obiettivi_terapeutici",
        "obiettivi",
        "indicazioni_fisioterapiche",
        "piano_trattamento",
        "focus_trattamento",
        "strategie",
    )
    voci: List[str] = []
    for k in keys:
        for x in _as_list(plan.get(k)):
            s = _etichetta_sintesi(x) or _etichetta_grezza(x)
            if (
                s
                and 8 <= len(s) <= _MAX_REPERTO
                and not _coda_incompleta(s)
                and not _RX_ANAMNESI_SPURIA.search(s)
            ):
                voci.append(s)
        if not voci:
            flat = plan.get(k)
            if isinstance(flat, str) and flat.strip():
                s = _etichetta_grezza(flat)
                if s and 8 <= len(s) <= _MAX_REPERTO and not _coda_incompleta(s):
                    voci.append(s)
    return _dedup(voci)[:2]


def _cmr_rapp(step1_parsed: Optional[Dict[str, Any]]) -> str:
    if not isinstance(step1_parsed, dict):
        return ""
    try:
        from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed

        cmr = sintetizza_cmr_da_step1_parsed(step1_parsed)
    except Exception:
        raw = step1_parsed.get("clinical_medical_reasoning")
        cmr = raw if isinstance(raw, dict) else {}
    rapp = _norm((_as_dict(cmr)).get("rappresentazione_del_problema"))
    if len(rapp) < 40 or _coda_incompleta(rapp.rstrip(".!?")):
        return ""
    # Se troppo lungo: togli frasi dalla coda, non tagliare a metà
    pezzi = [p.strip() for p in re.split(r"(?<=[.!?])\s+", rapp) if p.strip()]
    while pezzi and sum(len(p) + 1 for p in pezzi) > 520:
        pezzi = pezzi[:-1]
    out = " ".join(pezzi)
    return out if out and not _coda_incompleta(out.rstrip(".!?")) else ""


def _elenco(items: Sequence[str], *, max_n: int = 3) -> str:
    xs = [x for x in items if x][:max_n]
    if not xs:
        return ""
    if len(xs) == 1:
        return _lc(xs[0])
    if len(xs) == 2:
        return f"{_lc(xs[0])} e {_lc(xs[1])}"
    return f"{', '.join(_lc(x) for x in xs[:-1])} e {_lc(xs[-1])}"


def _pattern_corto(pattern: str) -> str:
    p = _norm(pattern)
    if not p or len(p) > 60:
        return ""
    p = _RX_MODULO_TECNICO.sub("", p).strip(" ,;")
    p = re.sub(r"(?i)\bcon\s+focus\s+su\b.*$", "", p).strip(" ,;")
    if len(p) > 48:
        return ""
    return p


def _metriche_prosa(assessment: Dict[str, Any]) -> str:
    """Indicatori in prosa leggibile (non telegramma)."""
    pezzi: List[str] = []
    vm = assessment.get("vas_medio")
    if vm is not None:
        try:
            v = float(vm)
            pezzi.append(
                f"intensità media dei sintomi (VAS) pari a {v:.1f}/10".replace(".0/", "/")
            )
        except (TypeError, ValueError):
            pezzi.append(f"intensità media dei sintomi (VAS) pari a {vm}/10")
    phs = assessment.get("phs")
    if phs is None:
        phs = assessment.get("vah")
    if phs is not None:
        try:
            pezzi.append(
                f"salute percepita (PHS) {float(phs):.1f}/10".replace(".0/", "/")
            )
        except (TypeError, ValueError):
            pezzi.append(f"salute percepita (PHS) {phs}/10")
    try:
        from core.metriche_vas_scc import estrai_scc_da_assessment

        scc = estrai_scc_da_assessment(assessment)
        if scc is not None:
            pezzi.append(f"complessità sistemica (SCC) {int(round(float(scc)))}/100")
    except Exception:
        pass
    if not pezzi:
        return ""
    if len(pezzi) == 1:
        return _cap(pezzi[0]) + "."
    if len(pezzi) == 2:
        return _cap(f"{pezzi[0]}, con {pezzi[1]}") + "."
    return _cap(f"{', '.join(pezzi[:-1])} e {pezzi[-1]}") + "."


def _trend_utile(raw: Any) -> str:
    if isinstance(raw, list):
        raw = " ".join(str(x) for x in raw)
    t = _norm(raw)
    if not t:
        return ""
    t = re.sub(r"(?i)^\s*[-•]\s*", "", t)
    if re.fullmatch(
        r"(?i)(?:in\s+valutazione\s+)?phs\s*:?\s*[\d.,]+\s*(?:->|→)\s*[\d.,]+(?:\s*\([^)]*\))?",
        t,
    ):
        return ""
    m = re.match(
        r"(?i)^\s*(miglioramento|peggioramento|stabile|in\s+valutazione)\b"
        r"(?:\s+phs\b.*)?$",
        t,
    )
    if m:
        return m.group(1).lower()
    if re.search(r"(?i)phs\s*:?\s*\d", t) and not re.search(
        r"(?i)cervic|lomb|dolor|mobilit|rigid|spalla|ginocchio", t
    ):
        for key in ("miglioramento", "peggioramento", "stabile"):
            if key in t.lower():
                return key
        return ""
    if _coda_incompleta(t):
        return ""
    if len(t) > 140:
        return ""
    return t


def _frase_lettura_evolutiva(raw: Any) -> str:
    """
    Frase per blocco «Lettura clinica» da ``trend_evolutivo``.

    Evita il calco rotto «l'andamento complessivo è di in valutazione evolutiva».
    """
    tr = _trend_utile(raw)
    if not tr:
        # Placeholder grezzo non passato da _trend_utile (es. «In valutazione evolutiva»)
        raw_n = _norm(raw)
        if re.search(r"(?i)^\s*in\s+valutazione(\s+evolutiva)?\s*$", raw_n):
            return (
                "Nella lettura evolutiva, rispetto alle sedute precedenti "
                "il quadro è ancora in valutazione."
            )
        return ""
    low = tr.lower().strip()
    if low.startswith("in valutazione") or low in {
        "da valutare",
        "non valutato",
        "n/d",
        "nd",
    }:
        return (
            "Nella lettura evolutiva, rispetto alle sedute precedenti "
            "il quadro è ancora in valutazione."
        )
    if low.startswith("prima visita"):
        return (
            "Nella lettura evolutiva si tratta di prima visita: "
            "il percorso clinico è da avviare e i filoni andranno confermati al follow-up."
        )
    if low in ("miglioramento", "peggioramento", "stabile"):
        return (
            "Nella lettura evolutiva, rispetto alle sedute precedenti "
            f"l'andamento complessivo è di {low}."
        )
    if len(tr) > 40 or _RX_PUNTEGG.search(tr):
        body = tr if tr[:1].isupper() else _cap(tr)
        return body if _RX_PUNTEGG.search(body) else body + "."
    return (
        "Nella lettura evolutiva, rispetto alle sedute precedenti "
        f"l'andamento complessivo risulta {_lc(tr)}."
    )

def _ipotesi_pulite(
    ass: Dict[str, Any],
    vi: Dict[str, Any],
    *,
    extra: Optional[Sequence[str]] = None,
    max_n: int = 5,
) -> List[str]:
    """Panorama di ipotesi (fino a ``max_n``), senza troncare filoni clinici utili."""
    ipotesi_src = vi.get("ipotesi_sintesi") if isinstance(vi.get("ipotesi_sintesi"), list) else None
    if not ipotesi_src:
        ipotesi_src = ass.get("ipotesi_diagnostiche")
    raw_src = list(_as_list(ipotesi_src)) + list(extra or [])
    try:
        from core.assessment_discorso_clinico import pulisci_testo_ipotesi

        ipotesi: List[str] = []
        for x in raw_src:
            h = pulisci_testo_ipotesi(x)
            h = _etichetta_sintesi(h) or (
                h
                if h and 8 <= len(h) <= 180 and not _RX_ANAMNESI_SPURIA.search(h)
                else ""
            )
            if h and not _coda_incompleta(h):
                ipotesi.append(h)
        return _dedup(ipotesi)[:max_n]
    except Exception:
        return _dedup(
            [
                e
                for e in (_etichetta_sintesi(x) for x in raw_src)
                if e
            ]
        )[:max_n]


def _cmr_dict(step1_parsed: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(step1_parsed, dict):
        return {}
    try:
        from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed

        cmr = sintetizza_cmr_da_step1_parsed(step1_parsed)
        return cmr if isinstance(cmr, dict) else {}
    except Exception:
        raw = step1_parsed.get("clinical_medical_reasoning")
        return raw if isinstance(raw, dict) else {}


def _cmr_filoni(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    cmr = _cmr_dict(step1_parsed)
    out: List[str] = []
    for x in _as_list(cmr.get("ipotesi_o_filoni_da_verificare")):
        t = _norm(x)
        if len(t) < 12 or _coda_incompleta(t):
            continue
        out.append(t)
    return _dedup(out)[:5]


def _cmr_incertezze(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    cmr = _cmr_dict(step1_parsed)
    out: List[str] = []
    for x in _as_list(cmr.get("incertezze_e_dati_da_verificare")):
        t = _norm(x)
        if 12 <= len(t) <= 160 and not _coda_incompleta(t):
            out.append(t)
    return _dedup(out)[:3]


def _formatta_panorama_ipotesi(ipotesi: Sequence[str]) -> str:
    xs = [h for h in ipotesi if h]
    if not xs:
        return ""
    if len(xs) == 1:
        return (
            "Sul piano del ragionamento clinico, l'ipotesi di lavoro principale "
            f"è {_lc(xs[0])}."
        )
    elenco = "; ".join(f"({i}) {_lc(h)}" for i, h in enumerate(xs, 1))
    return (
        "Il panorama interpretativo offre al terapista queste ipotesi di lavoro "
        f"da pesare sul quadro della seduta: {elenco}. "
        f"La più coerente in prima battuta appare {_lc(xs[0])}."
    )


formatta_panorama_ipotesi = _formatta_panorama_ipotesi


def compose_blocchi_sintesi_clinica_soap(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    problemi: Optional[List[Dict[str, Any]]] = None,
    codici: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, str]]:
    """
    Due sezioni per A:

    - Contesto clinico: corso paziente da S (``descrizione_sintomi``), fedele e in ordine.
    - Lettura clinica: ragionamento + panorama di ipotesi (può usare O/rete).
    """
    del codici
    if not isinstance(soap, dict):
        return []

    ass = _as_dict(soap.get("assessment"))
    pc = problemi if isinstance(problemi, list) else _as_list(ass.get("problemi_clinici"))
    pc_dicts = [p for p in pc if isinstance(p, dict)]
    _attivi, contesto, _stati = _split_problemi(pc_dicts)
    del _attivi, _stati
    s_info = _estrai_s(soap)
    o_info = _estrai_o(soap)
    rapp = _cmr_rapp(step1_parsed)

    vi = _as_dict(ass.get("valutazione_interpretativa"))
    snap = _as_dict(vi.get("snapshot_rete"))
    n_tc = int(o_info["n_tc"] or 0)
    if n_tc <= 0:
        try:
            n_tc = int(snap.get("nodi_tc_positivi") or 0)
        except (TypeError, ValueError):
            n_tc = 0
    pattern = _pattern_corto(_norm(snap.get("pattern_prevalente")))

    blocchi: List[Dict[str, str]] = []

    # ——— Contesto = solo narrativa S (niente O / metriche / pattern / problemi A) ———
    s_frasi: List[str] = []
    motivo_ok = ""
    try:
        from core.assessment_motivo_seduta import motivo_coerente_con_apertura_s

        motivo_ok = motivo_coerente_con_apertura_s(
            s_info.get("motivo") or "",
            s_info.get("sintomi_txt") or "",
        )
    except Exception:
        motivo_ok = s_info.get("motivo") or ""
    if motivo_ok and (
        not s_info["sintomi_txt"] or _lc(motivo_ok) not in _lc(s_info["sintomi_txt"])
    ):
        motivo_txt = motivo_ok
        try:
            from core.assessment_motivo_seduta import (
                formatta_focus_seduta,
                normalizza_prosa_s_motivo_vs_followup,
            )

            motivo_txt = normalizza_prosa_s_motivo_vs_followup(motivo_txt)
            try:
                from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

                motivo_txt = depura_meta_incipit_sintomi(motivo_txt) or motivo_txt
            except Exception:
                pass
            _lab, _prosa = formatta_focus_seduta(motivo_txt)
            del _lab
            if _prosa:
                s_frasi.append(_prosa if _RX_PUNTEGG.search(_prosa) else _prosa + ".")
            else:
                s_frasi.append(
                    motivo_txt if _RX_PUNTEGG.search(motivo_txt) else motivo_txt + "."
                )
        except Exception:
            s_frasi.append(
                motivo_txt if _RX_PUNTEGG.search(motivo_txt) else f"{motivo_txt}."
            )
    if s_info["sintomi_txt"]:
        lead = s_info["sintomi_txt"]
        try:
            from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

            lead = normalizza_prosa_s_motivo_vs_followup(lead)
            try:
                from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

                lead = depura_meta_incipit_sintomi(lead) or lead
            except Exception:
                pass
        except Exception:
            pass
        try:
            from core.soap_s_organizzazione import segnala_sedi_anatomiche_vaghe

            lead = segnala_sedi_anatomiche_vaghe(lead) or lead
        except Exception:
            pass
        # Fedeltà: non anteporre «Riferisce» — S è già voce paziente finalizzata.
        lead = re.sub(
            r"(?i)^dal\s+colloquio\s+emerge\s+che\s+"
            r"(?=come\s+motivo\s+di\s+consulto\b|riferisce\b)",
            "",
            lead,
        ).strip()
        # Cleanup leggero meta-voce (non riscrittura narrativa).
        lead = re.sub(
            r"(?i)^(?:la|il)\s+paziente\s+riferisce\s+",
            "Riferisce ",
            lead,
        ).strip()
        if lead and lead[0].islower():
            lead = lead[0].upper() + lead[1:]
        s_frasi.append(lead if _RX_PUNTEGG.search(lead) else lead + ".")
    elif s_info["bullets"]:
        s_frasi.append(
            f"I sintomi riferiti riguardano principalmente {_elenco(s_info['bullets'])}."
        )

    # O resta disponibile per Lettura (rete / overlap), non entra nel Contesto.
    o_frasi: List[str] = []
    if n_tc > 0:
        pezzo = (
            f"All'esame obiettivo manuale {'risulta' if n_tc == 1 else 'risultano'} {n_tc} "
            + ("distretto con" if n_tc == 1 else "distretti con")
            + " segni di disfunzione somatica"
        )
        if o_info["regioni"]:
            pezzo += f", in particolare a livello di {', '.join(o_info['regioni'])}"
        o_frasi.append(pezzo + ".")
    elif o_info["n_ds"] > 0:
        o_frasi.append(
            f"In cartella sono documentate {o_info['n_ds']} disfunzioni somatiche."
        )
    if o_info["n_tp"] > 0:
        o_frasi.append(
            f"{'È stato rilevato' if o_info['n_tp'] == 1 else 'Sono stati rilevati'} "
            f"{o_info['n_tp']} "
            + ("trigger point." if o_info["n_tp"] == 1 else "trigger point.")
        )
    if o_info["osservazioni"]:
        oss_ok = [
            o
            for o in o_info["osservazioni"]
            if not (s_info["sintomi_txt"] and _sovrapposto(o, s_info["sintomi_txt"], 0.5))
        ]
        if oss_ok:
            o_frasi.append(
                f"Tra i reperti più rilevanti: {_elenco(oss_ok, max_n=3)}."
            )

    # Contesto: solo S, ordine cronologico (dedup leggero, niente bucket distretto).
    contesto_frasi: List[str] = dedup_contesto_clinico_frasi(s_frasi)

    # ——— Lettura = ragionamento + panorama ipotesi ———
    lettura_frasi: List[str] = []
    testo_gia = " ".join(
        [s_info.get("sintomi_txt") or "", " ".join(contesto_frasi), " ".join(o_frasi)]
    )

    if rapp and not _sovrapposto(rapp, testo_gia, 0.55):
        lettura_frasi.append(rapp if _RX_PUNTEGG.search(rapp) else rapp + ".")

    pezzi_rete: List[str] = []
    if pattern:
        pezzi_rete.append(f"pattern prevalente {_lc(pattern)}")
    if n_tc >= 3:
        pezzi_rete.append(
            f"impegno multi-distrettuale ({n_tc} stazioni con segni di disfunzione)"
        )
    if pezzi_rete:
        lettura_frasi.append(
            "Sul piano strutturale emerge "
            + (" e ".join(pezzi_rete) if len(pezzi_rete) == 2 else pezzi_rete[0])
            + "."
        )

    frase_tr = _frase_lettura_evolutiva(ass.get("trend_evolutivo"))
    if frase_tr:
        lettura_frasi.append(frase_tr)

    ipotesi = [
        h
        for h in _ipotesi_pulite(ass, vi, extra=_cmr_filoni(step1_parsed), max_n=5)
        if h and not _coda_incompleta(h) and not _sovrapposto(h, testo_gia, 0.55)
    ]
    panorama = _formatta_panorama_ipotesi(ipotesi)
    if panorama:
        lettura_frasi.append(panorama)

    contesto_ok = [
        c
        for c in contesto
        if c and not _coda_incompleta(c) and not _sovrapposto(c, testo_gia, 0.45)
    ]
    if contesto_ok:
        lettura_frasi.append(
            "Come filoni di baseline (contesto anamnestico, non motivo primario "
            f"di questa seduta) restano: {_elenco(contesto_ok, max_n=4)}."
        )

    incertezze = [
        x
        for x in _cmr_incertezze(step1_parsed)
        if not _sovrapposto(x, " ".join(lettura_frasi + [testo_gia]), 0.5)
    ]
    if incertezze:
        lettura_frasi.append(
            "Restano da chiarire / verificare: "
            f"{_elenco(incertezze, max_n=3)}."
        )

    if contesto_frasi:
        blocchi.append(
            {"titolo": _TITOLO_CONTESTO, "testo": _join_frasi(contesto_frasi)}
        )
    if lettura_frasi:
        blocchi.append(
            {"titolo": _TITOLO_LETTURA, "testo": _join_frasi(lettura_frasi)}
        )
    return blocchi



def normalizza_blocchi_sintesi_per_quadro_a(
    blocchi: Optional[List[Any]],
) -> List[Dict[str, str]]:
    """Riduce i blocchi legacy a Contesto clinico + Lettura clinica (merge per titolo)."""
    buckets: Dict[str, List[str]] = {_TITOLO_CONTESTO: [], _TITOLO_LETTURA: []}
    for b in blocchi or []:
        if not isinstance(b, dict):
            continue
        titolo = str(b.get("titolo") or "").strip()
        testo = str(b.get("testo") or "").strip()
        if not titolo or not testo:
            continue
        key = titolo.lower()
        if key in _TITOLI_SINTESI_SKIP:
            continue
        mapped = _TITOLI_SINTESI_REMAP.get(key, titolo)
        if mapped not in buckets:
            # Titoli già canonici o sconosciuti → contesto di default
            if mapped.lower() == _TITOLO_LETTURA.lower():
                mapped = _TITOLO_LETTURA
            else:
                mapped = _TITOLO_CONTESTO
        if testo not in buckets[mapped]:
            buckets[mapped].append(testo)
    out: List[Dict[str, str]] = []
    for tit in (_TITOLO_CONTESTO, _TITOLO_LETTURA):
        parti = buckets.get(tit) or []
        if parti:
            out.append({"titolo": tit, "testo": "\n\n".join(parti)})
    return out


def compose_sintesi_clinica_soap(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    problemi: Optional[List[Dict[str, Any]]] = None,
    codici: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Inquadramento clinico in prosa (paragrafi separati). Nessun dump SOAP."""
    text, _blocchi = compose_sintesi_clinica_soap_con_blocchi(
        soap,
        step1_parsed=step1_parsed,
        problemi=problemi,
        codici=codici,
    )
    return text


def compose_sintesi_clinica_soap_con_blocchi(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    problemi: Optional[List[Dict[str, Any]]] = None,
    codici: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, List[Dict[str, str]]]:
    """Ritorna (testo piano a paragrafi, blocchi titolati) per UI e persistenza."""
    blocchi = compose_blocchi_sintesi_clinica_soap(
        soap,
        step1_parsed=step1_parsed,
        problemi=problemi,
        codici=codici,
    )
    if not blocchi:
        return "", []
    parti = [
        str(b.get("testo") or "").strip()
        for b in blocchi
        if str(b.get("testo") or "").strip()
    ]
    text = "\n\n".join(parti)
    text = re.sub(r"[ \t]+", " ", text).strip()
    while len(text) > _MAX_SINTESI and len(parti) > 1:
        parti = parti[:-1]
        text = "\n\n".join(parti)
        text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) > _MAX_SINTESI:
        return "", []
    return text, blocchi[: len(parti)]
