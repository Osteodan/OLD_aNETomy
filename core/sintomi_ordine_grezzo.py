# -*- coding: utf-8 -*-
"""
Ordine dei sintomi in S e pulizia duplicati.

Contesto→S può omettere priorità presenti solo nel grezzo (es. clavicola) e
invertire/duplicare pezzi. Qui si ripristina l'ordine dell'apertura colloquio
e si eliminano frasi quasi uguali.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def _norm_key(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").lower()).strip()
    t = re.sub(r"[^a-zàèéìòù0-9\s]", "", t)
    # sinistra/sinistro → stessa chiave
    t = re.sub(r"\bsinistr[oaie]\b", "sinistr", t)
    t = re.sub(r"\bdestr[oaie]\b", "destr", t)
    return t


def _marker_voce(s: str) -> str:
    low = _norm_key(s)
    if re.search(r"piriform|sciatic", low):
        return "piriforme"
    if re.search(r"clavicol", low):
        return "clavicola"
    if re.search(r"coccig", low):
        return "coccige"
    if re.search(r"scossa|elettric|ipersensibilit", low) and re.search(
        r"piede|dito", low
    ):
        return "scossa_piede"
    if re.search(r"intestin|addom", low):
        return "intestinale"
    return ""


def _ensure_sentence_breaks(prosa: str) -> str:
    """Inserisce punti mancanti tra frasi attaccate (…yoga Sensazione…)."""
    s = re.sub(r"\s+", " ", str(prosa or "").strip())
    if not s:
        return ""
    # minuscola/virgola + spazio + Maiuscola → punto
    s = re.sub(
        r"([a-zàèéìòù0-9\)])\s+([A-ZÀÈÉÌÒÙ])",
        r"\1. \2",
        s,
    )
    return s


def _split_frasi(prosa: str) -> List[str]:
    s = _ensure_sentence_breaks(prosa)
    if not s:
        return []
    parts = re.split(r"(?<=[.!?])\s+", s)
    out: List[str] = []
    for p in parts:
        t = p.strip()
        if len(t) < 12:
            continue
        if not t.endswith((".", "!", "?")):
            t += "."
        out.append(t)
    return out


def _near_dup(a: str, b: str) -> bool:
    ka, kb = _norm_key(a), _norm_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if len(ka) >= 28 and (ka[:48] in kb or kb[:48] in ka):
        return True
    ma, mb = _marker_voce(a), _marker_voce(b)
    if ma and ma == mb:
        # Stesso motivo clinico: tieni una sola frase
        return True
    return False


def dedupe_frasi_prosa(prosa: str) -> str:
    """Elimina frasi consecutive/globali quasi duplicate in prosa S."""
    frasi = _split_frasi(prosa)
    if not frasi:
        return _ensure_sentence_breaks(str(prosa or "").strip())
    out: List[str] = []
    for f in frasi:
        if any(_near_dup(f, x) for x in out):
            continue
        out.append(f)
    if not out:
        return _ensure_sentence_breaks(str(prosa or "").strip())
    text = " ".join(out)
    if text and not re.match(r"(?i)^(?:il\s+paziente\s+)?riferisce\b", text):
        if text[0].islower():
            text = text[0].upper() + text[1:]
        if not re.match(r"(?i)^(?:il\s+paziente\b|rispetto\b|da\s+)", text):
            text = f"Riferisce {text[0].lower()}{text[1:]}" if len(text) > 1 else f"Riferisce {text}"
    return text.strip()


def ripristina_ordine_s_da_grezzo(
    descrizione_sintomi: str,
    transcript: str,
) -> str:
    """
    Ordina S secondo le priorità del grezzo (piriforme → clavicola → coccige → scossa)
    e reintegra eventuali motivi grezzo assenti in Contesto/S.
    """
    raw = str(transcript or "").strip()
    s_now = _ensure_sentence_breaks(str(descrizione_sintomi or "").strip())
    if not raw or len(raw) < 40:
        return dedupe_frasi_prosa(s_now)

    try:
        from core.motivo_consulto_estrazione import (
            estrai_sintomi_principali_esaustivi_da_grezzo,
        )

        princ = estrai_sintomi_principali_esaustivi_da_grezzo(raw) or []
    except Exception:
        princ = []

    frasi_s = _split_frasi(s_now)
    used: set[int] = set()
    ordered: List[str] = []

    def _has_marker(marker: str) -> bool:
        if not marker:
            return False
        return any(_marker_voce(x) == marker for x in ordered)

    def _pick_for_template(tmpl: str) -> Optional[str]:
        mt = _marker_voce(tmpl)
        for i, f in enumerate(frasi_s):
            if i in used:
                continue
            if mt and _marker_voce(f) == mt:
                used.add(i)
                return f
            if _near_dup(tmpl, f):
                used.add(i)
                return f
        return None

    def _ensure_period(s: str) -> str:
        t = str(s or "").strip()
        if t and not t.endswith((".", "!", "?")):
            t += "."
        return t

    for tmpl in princ:
        mt = _marker_voce(tmpl)
        if _has_marker(mt):
            continue
        picked = _pick_for_template(tmpl)
        if picked:
            ordered.append(_ensure_period(picked))
        else:
            t = str(tmpl).strip()
            if t:
                ordered.append(_ensure_period(t))

    for i, f in enumerate(frasi_s):
        if i in used:
            continue
        if any(_near_dup(f, x) for x in ordered):
            continue
        if _has_marker(_marker_voce(f)):
            continue
        ordered.append(_ensure_period(f))

    if not ordered:
        return dedupe_frasi_prosa(s_now)

    text = " ".join(ordered)
    if text and not re.match(r"(?i)^(?:il\s+paziente\s+)?riferisce\b", text):
        first = ordered[0]
        if re.match(
            r"(?i)^(?:sintomatologia|sensazione|dolore|tiraggio)\b",
            first,
        ):
            ordered[0] = _ensure_period(
                f"Riferisce {first[0].lower()}{first[1:]}"
                if first and first[0].isupper()
                else f"Riferisce {first}"
            )
            text = " ".join(ordered)
    return dedupe_frasi_prosa(text)


def applica_ordine_s_da_grezzo_su_soap(
    soap: Dict[str, Any],
    transcript: str = "",
) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            return soap
    except Exception:
        pass
    if soap.get("_soap_lock_operatore_sintomi") or soap.get("_operator_lock_sintomi"):
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    if sub.get("sintomi_riferiti_operatore") and not soap.get("_s_da_contesto_clinico"):
        # Lock operatore: solo dedupe soft
        ds = str(sub.get("descrizione_sintomi") or "")
        if ds:
            sub["descrizione_sintomi"] = dedupe_frasi_prosa(ds)
        return soap

    grezzo = str(transcript or "").strip()
    if not grezzo:
        grezzo = str(
            soap.get("_testo_colloquio_grezzo")
            or soap.get("testo_colloquio_grezzo")
            or ""
        ).strip()

    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds and not grezzo:
        return soap
    sub["descrizione_sintomi"] = ripristina_ordine_s_da_grezzo(ds, grezzo)
    soap["_s_ordine_grezzo"] = True
    return soap


_RX_BULLET = re.compile(r"^\s*[-•*]\s+")


def scrub_storia_clinica_rimuovi_sintomi_e_dup(
    storia: str,
) -> str:
    """
    Toglie dalla storia (soprattutto Comorbidità) sintomi acuti di seduta
    e bullet quasi duplicati (es. sinistra/sinistro).
    """
    text = str(storia or "")
    if not text.strip():
        return text

    try:
        from core.storia_clinica_format import is_riga_non_comorbidita
    except Exception:
        is_riga_non_comorbidita = None

    lines = text.replace("\r\n", "\n").split("\n")
    out: List[str] = []
    seen_keys: List[str] = []
    for line in lines:
        raw = line.rstrip()
        body = _RX_BULLET.sub("", raw).strip()
        if not body:
            out.append(raw)
            continue
        # Header sezioni
        if body.startswith("###") or re.match(
            r"(?i)^(?:anamnesi|comorbidit|esami|evoluzione)\b", body
        ):
            out.append(raw)
            continue
        if is_riga_non_comorbidita is not None:
            try:
                if is_riga_non_comorbidita(body):
                    continue
            except Exception:
                pass
        # Sintomi muscolo-scheletrici acuti non vanno in remota/comorbidità
        if _marker_voce(body) in {
            "piriforme",
            "clavicola",
            "coccige",
            "scossa_piede",
            "intestinale",
        }:
            continue
        if re.search(
            r"(?i)\b(?:scossa\s+elettric|piriform|sciatic|coccig|clavicol|"
            r"torsioni?\s+(?:nello\s+)?yoga)\b",
            body,
        ):
            continue
        nk = _norm_key(body)
        if nk and any(
            nk == sk or (len(nk) >= 28 and (nk[:48] in sk or sk[:48] in nk))
            for sk in seen_keys
        ):
            continue
        if nk:
            seen_keys.append(nk)
        out.append(raw)

    # Sezione comorbidità vuota → togli header orfano
    cleaned: List[str] = []
    i = 0
    while i < len(out):
        line = out[i]
        if re.search(r"(?i)comorbidit", line) and (
            line.strip().startswith("###") or line.strip().endswith(":")
        ):
            j = i + 1
            bullets = []
            while j < len(out) and (
                _RX_BULLET.match(out[j]) or not out[j].strip()
            ):
                if _RX_BULLET.match(out[j]):
                    bullets.append(out[j])
                j += 1
            if not bullets:
                i = j
                continue
            cleaned.append(line)
            cleaned.extend(bullets)
            i = j
            continue
        cleaned.append(line)
        i += 1

    # Collassa ### vuoti multipli
    text2 = "\n".join(cleaned)
    text2 = re.sub(r"(?m)^###\s*\n+(?=###|\Z)", "", text2)
    text2 = re.sub(r"\n{3,}", "\n\n", text2).strip()
    return text2


def applica_scrub_storia_su_soap(soap: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    sc = str(sub.get("storia_clinica") or "")
    if not sc.strip():
        return soap
    sub["storia_clinica"] = scrub_storia_clinica_rimuovi_sintomi_e_dup(sc)
    return soap
