# -*- coding: utf-8 -*-
"""
Normalizza narrativa Step 1 stile aNETomy-Copia: ANAMNESI a 4 blocchi, O/A senza leak né placeholder vuoti.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from core.step1_soggettivo_split import is_step1_section_placeholder

_PLACEHOLDER = "(Nessun dato clinico esplicito in seduta per questa sezione.)"

_RX_SUB_REMOTA = re.compile(
    r"(?is)\b(?:anamnesi\s*:\s*)?anamnesi\s+patologica(?:\s+e\s+comorbidit[aà]|\s+remota)?\s*(?:\(baseline\))?\s*:?\s*"
)
_RX_SUB_ITER = re.compile(
    r"(?is)\b(?:"
    r"accertamenti\s+e\s+percorsi\s+pregressi|"
    r"iter\s+del\s+problema\s+attuale|"
    r"storia\s+recente\s+del\s+problema(?:\s+attuale)?(?:\s*/\s*iter\s+gi[aà]\s+svolto)?"
    r")\s*:?\s*"
)
_RX_SUB_COMORB = re.compile(r"(?is)\bcomorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*")
_RX_SUB_ESAMI = re.compile(r"(?is)\besami[/\s]*referti\s+in\s+anamnesi\s*:?\s*")
_RX_SUB_SINTOMI = re.compile(r"(?is)\bsintomi\s+riferiti\s*:?\s*")
_RX_NESTED_SECTION_IN_SINT = re.compile(
    r"(?is)\b(?:"
    r"anamnesi\s+patologica\s+remota|"
    r"comorbidit[aà]\s+e\s+terapia|"
    r"esami[/\s]*referti\s+in\s+anamnesi|"
    r"anamnesi\s*:\s*"
    r")\b"
)
_RX_LEAK_SINTOMO = re.compile(
    r"(?i)(?:"
    r"\btrattamento\s+odierno\b|"
    r"\bha\s+mirato\s+a\s+scaricare\b|"
    r"\bobiettivo\s*:|"
    r"\bmodulare\s+lo\s+stato\s+neuro\b|"
    r"\bproseguire\s+con\s+trattament\b|"
    r"\brivalutazion[ei]\s+clinica\b|"
    r"\bnordic\s+walking\b|"
    r"\btachipirina\b|"
    r"monitorare\s*:|"
    r"\bconfermare\s+al\s+follow-up\b|"
    r"\binsegnamento\s+di\s+esercizi\b"
    r")"
)
_RX_LEAK_ANAM_IN_SINT = re.compile(
    r"(?i)\b("
    r"artroplastica|artroprotesi|"
    r"tecnica\s+different|"
    r"seguita\s+da\s+artroplastica|"
    r"anca\s+destra\s+da\s+operare|"
    r"ipercolesterolemia|"
    r"aritmia\s+cardiaca|"
    r"ipertensione\s+arteriosa|"
    r"psa\s+elevato|"
    r"diabete\s*\(|"
    r"assunzione\s+occasionale\s+di\s+arcoxia|"
    r"in\s+terapia\s+per\s+regolare\s+il\s+ritmo"
    r")\b"
)
_RX_ORPHAN_FARMACO = re.compile(
    r"(?i)^(?:cardioaspirina|metformina|ozempic|arcoxia|mugiano|jardiance|labcopsi|bulldog)"
    r"(?:\s*\([^)]*\))?(?:\s*(?:per\s+prevenzione|e\s+\w+)|;.*terapia.*)?\s*$"
)
_RX_GARBLED_COMORB_FRAGMENT = re.compile(
    r"(?i)(?:"
    r"assume\s+\w+\)\s*;|"
    r"\)\s*;\s*assume|"
    r"labcopsi|bulldog|statine\)|"
    r"^in\s+terapia\s+con\s+statine|"
    r"cardioaspirina\s*\([^)]*;\s*in\s+terapia"
    r")"
)
_RX_SINTESI_META = re.compile(
    r"(?i)\b(?:distretti\s+attivi\s*:|riferisce\s+inoltre\s+operazione|"
    r"riferisce\s+inoltre\s+(?:protesi|pulizia|intervento))"
)
_RX_INTERVENTO_IN_SINTOMI = re.compile(
    r"(?i)\b(?:"
    r"operazione\s+per\s+distacco|"
    r"distacco\s+dei\s+tendini|"
    r"pulizia\s+artroscopica|"
    r"protesi\s+all[a']?\s*anca|"
    r"intervento\s+(?:chirurgico|alla\s+spalla)"
    r")\b"
)
_RX_DISTRICT_LABEL = re.compile(r"^\s*([A-Za-zÀ-ÿ]+)\s*:\s*(.+)$")
_RX_ASSESSMENT_GARBAGE = re.compile(
    r"(?i)^(?:"
    r"anamnesi\s+patologica\s+remota|"
    r"comorbidit[aà]\s+e\s+terapia|"
    r"artroprotesi|artroplastica|"
    r"ipercolesterolemia|"
    r"ipertensione|"
    r"aritmia|"
    r"dolore\s+cervicale\.?\s*$|"
    r"^notturno\.?\s*$|"
    r"distretti\s+attivi|"
    r"operazione\s+per\s+distacco|"
    r"notturno\s+e\s+(?:marcata|limitazione)|"
    r"limitazione\s+del\s+movimento\s+della\s+testa|"
    r"persistente\s+da|"
    r"l['\u2019]?esame\s+obiettivo\s+rileva|"
    r"rigidit[aà]\s+marcata\s+e\s+limitazione\s+del\s+rom"
    r")"
)
_RX_DISTRETTI_ATTIVI_INLINE = re.compile(
    r"(?is)\s*[,;]?\s*distretti\s+attivi\s*:\s*[^.!?\n]*"
)
_RX_DISTRETTI_ATTIVI_LINE = re.compile(r"(?i)^\s*distretti\s+attivi\s*:")
_RX_ASSESSMENT_KEEP = re.compile(
    r"(?i)\b("
    r"ipotesi|interpretazione|trigemin|neuro-infiammator|"
    r"multifattorial|biomeccanic|masticazione\s+monolater|"
    r"sollecitazione\s+cronica|reattivit[aà]\s+del\s+sistema|"
    r"tensione\s+o\s+irritazione"
    r")\b"
)


def strip_distretti_attivi_meta(text: str) -> str:
    """
    Rimuove etichetta/meta «Distretti attivi: …» (solo SINTESI Step 1).
    Conserva eventuale «notturno» / «limitazione» se presenti nella stessa frase.
    """
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw or not re.search(r"(?i)distretti\s+attivi", raw):
        return raw
    multiline = raw.count("\n") >= 1
    parts: List[str] = []
    for ln in raw.split("\n"):
        s = ln.strip()
        if not s:
            continue
        if _RX_DISTRETTI_ATTIVI_LINE.match(s):
            tail = re.search(
                r"(?i)\b((?:notturno|limitazione\s+del\s+movimento|dolore\s+cervical)[^.]{0,60})",
                s,
            )
            if tail:
                parts.append(tail.group(1).strip())
            continue
        s = _RX_DISTRETTI_ATTIVI_INLINE.sub("", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" ,;.")
        if s and not _RX_DISTRETTI_ATTIVI_LINE.match(s):
            parts.append(s)
    if multiline:
        out = "\n".join(parts)
    else:
        out = _RX_DISTRETTI_ATTIVI_INLINE.sub("", raw)
        out = re.sub(r"\s{2,}", " ", out).strip(" ,;.")
        m = re.search(
            r"(?i)\b(notturno|limitazione\s+del\s+movimento)\b",
            raw,
        )
        if m and m.group(1).lower() not in out.lower():
            if re.search(r"(?i)dolore\s+cervical", out):
                out = f"{out.rstrip('.')}, {m.group(1).strip()}."
            else:
                out = f"{out} {m.group(1).strip()}.".strip()
    out = re.sub(r"\.\s*\.+", ".", out)
    out = re.sub(r",\s*,", ",", out)
    return out.strip()


def _is_garbled_comorb_fragment(line: str) -> bool:
    t = (line or "").strip()
    if not t or len(t) < 12:
        return False
    if _RX_GARBLED_COMORB_FRAGMENT.search(t):
        return True
    if t.count(");") >= 2:
        return True
    if re.match(r"(?i)^assume\s+", t) and ");" in t:
        return True
    return False


def _reclassify_sintomo_chunk(chunk: str) -> str:
    """Toglie prefissi «Riferisce inoltre» e meta SINTESI; ritorna '' se solo rumore."""
    c = (chunk or "").strip()
    if not c or len(c) < 8:
        return ""
    if _RX_INTERVENTO_IN_SINTOMI.search(c):
        return c
    c = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", c).strip()
    if re.search(r"(?i)distretti\s+attivi", c):
        m = re.search(
            r"(?i)\b((?:notturno|limitazione|dolore|fastidio|rigidit)[^.]{0,80})",
            c,
        )
        return m.group(1).strip() if m and len(m.group(1).strip()) >= 6 else ""
    if _RX_NESTED_SECTION_IN_SINT.search(c):
        return ""
    if _RX_LEAK_ANAM_IN_SINT.search(c) and not re.search(
        r"(?i)\b(?:dolore|limitazione|fastidio)\b", c
    ):
        return c
    return c


def _lines_from_blob(blob: str) -> List[str]:
    try:
        from core.soap_step1_invariants import strip_soap_section_prefix_leak
    except Exception:
        strip_soap_section_prefix_leak = lambda x: x  # type: ignore
    lines: List[str] = []
    for raw in (blob or "").replace("\r\n", "\n").split("\n"):
        line = strip_soap_section_prefix_leak(raw.strip())
        if not line:
            continue
        if is_step1_section_placeholder(line):
            continue
        m = re.match(r"^[-*•]\s*(.+)$", line)
        if m:
            chunk = strip_soap_section_prefix_leak(m.group(1).strip())
            if chunk:
                # Canone P2 voce+[WHO:]: 1 riga = 1 bullet; non spezzare su virgole.
                # Se però ci sono *più* [WHO:] sulla stessa riga (blob monolinea), spezza.
                if re.search(r"(?i)\[who:", chunk):
                    if len(re.findall(r"(?i)\[who:", chunk)) >= 2:
                        try:
                            from core.memoria_anamnestica_paziente import _atomizza_testo

                            parts = _atomizza_testo(chunk)
                            if len(parts) > 1:
                                lines.extend(parts)
                            else:
                                lines.append(chunk)
                        except Exception:
                            lines.append(chunk)
                    else:
                        lines.append(chunk)
                else:
                    try:
                        from core.storia_clinica_format import spezza_elenco_coma_clinico

                        parts = spezza_elenco_coma_clinico(chunk)
                        if len(parts) > 1:
                            lines.extend(parts)
                        else:
                            lines.append(chunk)
                    except Exception:
                        lines.append(chunk)
            continue
        chunks: List[str] = []
        try:
            from core.storia_clinica_format import spezza_elenco_coma_clinico

            chunks = spezza_elenco_coma_clinico(line)
        except Exception:
            chunks = [line]
        if len(chunks) <= 1:
            chunks = [line]
            for pezzo in re.split(r"(?<=[.!?])\s+-\s+", line):
                p = strip_soap_section_prefix_leak(pezzo.strip().lstrip("-").strip())
                if (
                    len(p) > 8
                    and not _RX_ORPHAN_FARMACO.match(p)
                    and not _is_garbled_comorb_fragment(p)
                ):
                    lines.append(p)
            continue
        for pezzo in chunks:
            p = strip_soap_section_prefix_leak(pezzo.strip().lstrip("-").strip())
            if len(p) >= 3 and not _is_garbled_comorb_fragment(p):
                lines.append(p)
    return lines


def _dedupe_lines(lines: List[str]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for x in lines:
        k = re.sub(r"\s+", " ", (x or "").strip().lower())[:120]
        if not k or k in seen:
            continue
        seen.add(k)
        out.append((x or "").strip())
    return out


def _truncate_sintomi_at_nested_sections(text: str) -> str:
    """Taglia «Sintomi riferiti» al primo re-inserimento di titoli ANAMNESI/comorbidità/esami."""
    s = (text or "").strip()
    if not s:
        return ""
    m = _RX_NESTED_SECTION_IN_SINT.search(s)
    if m and m.start() > 20:
        s = s[: m.start()].strip().rstrip(" ,;.")
    return s


def _slice_subsections(anam_body: str) -> Dict[str, str]:
    t = (anam_body or "").replace("\r\n", "\n").strip()
    t = re.sub(r"(?is)^anamnesi\s*:\s*", "", t).strip()
    markers: List[Tuple[int, str, re.Match]] = []
    for key, rx in (
        ("remota", _RX_SUB_REMOTA),
        ("iter", _RX_SUB_ITER),
        ("comorb", _RX_SUB_COMORB),
        ("esami", _RX_SUB_ESAMI),
        ("sintomi", _RX_SUB_SINTOMI),
    ):
        m = rx.search(t)
        if m:
            markers.append((m.start(), key, m))
    markers.sort(key=lambda x: x[0])
    out = {"remota": "", "iter": "", "comorb": "", "esami": "", "sintomi": "", "preamble": ""}
    if not markers:
        out["remota"] = t
        return out
    if markers[0][0] > 0:
        out["preamble"] = t[: markers[0][0]].strip()
    for i, (_pos, key, m) in enumerate(markers):
        start = m.end()
        end = markers[i + 1][0] if i + 1 < len(markers) else len(t)
        out[key] = t[start:end].strip()
    if out["preamble"] and not out["remota"]:
        out["remota"] = out["preamble"]
        out["preamble"] = ""
    return out


def _is_short_sintomo_clause(c: str) -> bool:
    if len(c) >= 12:
        return True
    return bool(
        re.match(
            r"(?i)^(?:notturno|dolore|emicrania|cefalea|fastidio|rigidit|vas\b|cronico)",
            (c or "").strip(),
        )
    )


def _split_sintomo_chunks(text: str) -> List[str]:
    s = _truncate_sintomi_at_nested_sections(text)
    if not s:
        return []
    chunks: List[str] = []
    buf: List[str] = []
    for piece in re.split(r"(?<=[.!?])\s+|\n+", s):
        c = piece.strip().lstrip("-").strip()
        if not c or is_step1_section_placeholder(c):
            continue
        if _RX_NESTED_SECTION_IN_SINT.search(c):
            break
        dm = _RX_DISTRICT_LABEL.match(c)
        if dm and len(dm.group(2).strip()) < 25 and not _RX_LEAK_SINTOMO.search(dm.group(2)):
            if buf:
                chunks.append(" ".join(buf))
                buf = []
            buf.append(c)
            continue
        if buf and len(c) > 15:
            buf.append(c)
            chunks.append(" ".join(buf))
            buf = []
            continue
        if _is_short_sintomo_clause(c):
            chunks.append(c)
    if buf:
        chunks.append(" ".join(buf))
    return chunks


def _estrai_sintomi_aspecifici(lines: List[str]) -> Tuple[List[str], List[str]]:
    """Separa le sindromi dolorose aspecifiche (cervicalgia/lombalgia… anche croniche) dal resto.

    Ritorna (restano_nella_baseline, da_spostare_in_sintomi). Le algie aspecifiche NON sono
    baseline cronica: la baseline accoglie malattie croniche, farmaci e interventi.
    """
    try:
        from core.step1_subjective_smistamento import is_sintomo_aspecifico_cronico
    except Exception:
        return list(lines), []
    resta: List[str] = []
    sposta: List[str] = []
    for ln in lines or []:
        (sposta if is_sintomo_aspecifico_cronico(ln) else resta).append(ln)
    return resta, sposta


def _reclassify_leak_lines(parsed: Dict[str, List[str] | str]) -> Dict[str, List[str] | str]:
    rem = list(parsed.get("anamnesi_remota") or [])
    com = list(parsed.get("comorbidita") or [])
    sint_raw = str(parsed.get("sintomi_riferiti") or "")
    # Le sindromi dolorose aspecifiche non sono baseline cronica → vanno tra i sintomi.
    rem, sposta_rem = _estrai_sintomi_aspecifici(rem)
    com, sposta_com = _estrai_sintomi_aspecifici(com)
    try:
        from core.storia_clinica_format import filtra_righe_comorbidita

        com = filtra_righe_comorbidita(com)
    except Exception:
        pass
    try:
        from core.soap_subjective_separation import filtra_righe_storia_clinica

        rem = filtra_righe_storia_clinica(rem)
        com = filtra_righe_storia_clinica(com)
    except Exception:
        pass
    sintomi_aspecifici = sposta_rem + sposta_com
    kept: List[str] = list(sintomi_aspecifici)

    def _accept_sintomo(c: str) -> bool:
        return _is_short_sintomo_clause(c)

    for c in _split_sintomo_chunks(sint_raw):
        c = _reclassify_sintomo_chunk(c)
        if _RX_LEAK_SINTOMO.search(c):
            head = re.split(
                r"(?i)\s*(?:monitorare\s*:|nordic\s+walking|tachipirina|"
                r"rivalutazion[ei]\s+clinica|insegnamento\s+di\s+esercizi)\b",
                c,
                maxsplit=1,
            )[0].strip().rstrip(" ,;.")
            c = head if head and len(head) >= 6 else ""
        if not _accept_sintomo(c):
            if kept and re.match(r"(?i)^notturno", c):
                kept[-1] = f"{kept[-1].rstrip('.')}, {c.rstrip('.')}."
            continue
        if _RX_LEAK_SINTOMO.search(c):
            continue
        if _RX_ORPHAN_FARMACO.match(c) or _is_garbled_comorb_fragment(c):
            continue
        if _RX_LEAK_ANAM_IN_SINT.search(c) or _RX_INTERVENTO_IN_SINTOMI.search(c):
            rem.append(c)
            continue
        if _RX_SINTESI_META.search(c):
            continue
        kept.append(c)
    out = dict(parsed)
    out["anamnesi_remota"] = _dedupe_lines(rem)
    out["comorbidita"] = _dedupe_lines(com)
    out["sintomi_riferiti"] = strip_distretti_attivi_meta(" ".join(kept))
    return out


def _orphan_line_dest_comorb(line: str) -> bool:
    if _RX_ORPHAN_FARMACO.match(line):
        return True
    try:
        from core.storia_clinica_format import _is_farmaco_comorbidita_line

        if _is_farmaco_comorbidita_line(line):
            return True
    except Exception:
        pass
    return bool(re.search(r"(?i)\bfarmaci\s+per\b", line))


def parse_copia_anamnesi_section(
    anamnesi_body: str,
    *,
    preserva_voci_curate: bool = False,
) -> Dict[str, List[str] | str]:
    """``preserva_voci_curate=True``: il corpo è già curato (``storia_clinica``
    persistita / voci del profilo paziente), quindi il parse non deve scartare
    righe corte o senza «ancora clinica» da corpus."""
    body = re.sub(r"(?is)^anamnesi\s*:\s*", "", (anamnesi_body or "")).strip()
    subs = _slice_subsections(body)
    orphan = _lines_from_blob(subs.get("preamble") or "")
    rem = _lines_from_blob(subs.get("remota") or "") + [
        x for x in orphan if not _orphan_line_dest_comorb(x)
    ]
    com = _lines_from_blob(subs.get("comorb") or "") + [
        x for x in orphan if _orphan_line_dest_comorb(x)
    ]
    esami_blob = (subs.get("esami") or "").strip()
    tail_orphan = re.split(r"(?is)\bsintomi\s+riferiti\s*:", esami_blob)
    esami_lines = _lines_from_blob(tail_orphan[0])
    for o in _lines_from_blob(tail_orphan[1] if len(tail_orphan) > 1 else ""):
        if _RX_ORPHAN_FARMACO.match(o):
            com.append(o)
    esami_kept: List[str] = []
    for line in esami_lines:
        if (
            _RX_ORPHAN_FARMACO.match(line)
            or _is_garbled_comorb_fragment(line)
        ):
            continue
        esami_kept.append(line)
    sint_blob = subs.get("sintomi") or ""
    if not sint_blob.strip() and len(tail_orphan) > 1:
        sint_blob = tail_orphan[1]
    iter_body = (subs.get("iter") or "").strip()
    if iter_body:
        m_inline = re.search(
            r"(?is)\.?\s*(Comorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*)(.*)$",
            iter_body,
        )
        if m_inline:
            iter_body = iter_body[: m_inline.start()].strip().rstrip(" ,;.")
            inline_com = str(m_inline.group(2) or "").strip()
            if inline_com:
                com.extend(_lines_from_blob(inline_com))
    try:
        from core.storia_clinica_format import smista_righe_anamnesi_remota

        rem, smist_com = smista_righe_anamnesi_remota(
            rem, preserva_voci_curate=preserva_voci_curate
        )
        com.extend(smist_com)
    except Exception:
        pass
    raw = {
        "anamnesi_remota": rem,
        "iter_problema": iter_body,
        "comorbidita": com,
        "esami": esami_kept,
        "sintomi_riferiti": " ".join(_split_sintomo_chunks(sint_blob)),
    }
    return _reclassify_leak_lines(raw)


def rebuild_anamnesi_section_copia(parsed: Dict[str, List[str] | str]) -> str:
    blocks: List[str] = []
    rem = list(parsed.get("anamnesi_remota") or [])
    com = _dedupe_lines(list(parsed.get("comorbidita") or []))
    if rem or com:
        try:
            from core.storia_clinica_format import (
                compila_testo_anamnesi_baseline,
                format_comorbidita_bullets,
            )

            rem_txt = compila_testo_anamnesi_baseline(rem) if rem else ""
            if com:
                com = format_comorbidita_bullets(com)
            com_txt = "\n".join(f"- {x}" for x in com) if com else ""
            body = "\n".join(x for x in (rem_txt, com_txt) if x)
        except Exception:
            body = "\n".join(f"- {x}" for x in rem + com)
        try:
            from core.memoria_anamnestica_paziente import LABEL_BOX_ANAMNESI_COMORB

            box_label = LABEL_BOX_ANAMNESI_COMORB
        except Exception:
            box_label = "Anamnesi patologica e comorbidità"
        blocks.append(f"{box_label}:\n{body}")
    iter_p = parsed.get("iter_problema") or ""
    if isinstance(iter_p, list):
        iter_p = ". ".join(str(x).strip().rstrip(".") + "." for x in iter_p if str(x).strip())
    iter_p = str(iter_p or "").strip()
    if iter_p:
        try:
            from core.soap_compila_da_step1 import _STORIA_SECTION_ITER

            iter_title = _STORIA_SECTION_ITER
        except Exception:
            iter_title = "Accertamenti e percorsi pregressi"
        blocks.append(f"{iter_title}:\n{iter_p}")
    ex = parsed.get("esami") or []
    if ex:
        blocks.append(
            "Esami/referti in anamnesi:\n" + "\n".join(f"- {x}" for x in ex)
        )
    sint = strip_distretti_attivi_meta(str(parsed.get("sintomi_riferiti") or ""))
    if sint:
        blocks.append(f"Sintomi riferiti: {sint}")
    return "\n\n".join(blocks)


def _objective_is_placeholder_only(body: str) -> bool:
    t = (body or "").strip()
    if not t:
        return True
    low = t.lower()
    if _PLACEHOLDER.lower() in low:
        rest = re.sub(re.escape(_PLACEHOLDER.lower()), "", low)
        rest = re.sub(r"(?i)palpazione\s+tart\s*:|valutazione\s+funzionale\s*:", "", rest).strip()
        if len(rest) < 40:
            return True
    return False


def _clean_valutazione_body(body: str) -> str:
    """Assessment: solo giudizio clinico, no sintomi/anamnesi ripetuti."""
    raw = strip_distretti_attivi_meta((body or "").replace("\r\n", "\n").strip())
    if not raw:
        return ""
    kept: List[str] = []
    for ln in raw.split("\n"):
        line = ln.strip().lstrip("-").strip()
        if not line or is_step1_section_placeholder(line):
            continue
        line = re.sub(r"^\[(?:Ipotesi di lavoro|Interpretazione)[^\]]*\]\s*", "", line).strip()
        if _RX_ASSESSMENT_GARBAGE.search(line) and not _RX_ASSESSMENT_KEEP.search(line):
            continue
        if re.match(r"(?i)^anamnesi\s+patologica\s+remota", line):
            continue
        if _RX_SINTESI_META.search(line) or _RX_INTERVENTO_IN_SINTOMI.search(line):
            continue
        if re.match(r"(?i)^notturno\.?\s*$", line):
            continue
        if len(line) < 8:
            continue
        kept.append(line)
    return "\n".join(f"- {x}" if not x.startswith("-") else x for x in _dedupe_lines(kept))


def normalize_narrativa_step1_copia(narrativa: str) -> str:
    """Ripara ANAMNESI, O (placeholder), VALUTAZIONE dentro narrativa Step 1."""
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
    except Exception:
        return narrativa or ""

    sections = split_sezioni_trascrizione(narrativa or "")
    if not sections or sections.get("__body__"):
        return narrativa or ""

    anam = (sections.get("ANAMNESI") or "").strip()
    if anam:
        parsed = parse_copia_anamnesi_section(anam)
        sections["ANAMNESI"] = rebuild_anamnesi_section_copia(parsed)

    obj = (sections.get("OBIETTIVO") or "").strip()
    if _objective_is_placeholder_only(obj):
        sections.pop("OBIETTIVO", None)
    elif obj:
        obj = re.sub(
            r"(?im)^palpazione\s+tart\s*:\s*" + re.escape(_PLACEHOLDER),
            "Palpazione TART:",
            obj,
        )
        obj = re.sub(
            r"(?im)^valutazione\s+funzionale\s*:\s*" + re.escape(_PLACEHOLDER),
            "Valutazione funzionale:",
            obj,
        )
        sections["OBIETTIVO"] = obj.strip()

    val = (sections.get("VALUTAZIONE EVOLUTIVA") or "").strip()
    if val:
        cleaned = _clean_valutazione_body(val)
        sections["VALUTAZIONE EVOLUTIVA"] = cleaned if cleaned else val

    parts: List[str] = []
    for key in ("SINTESI", "ANAMNESI", "OBIETTIVO", "VALUTAZIONE EVOLUTIVA", "PLAN", "NOTE OPERATORE"):
        body = (sections.get(key) or "").strip()
        if not body:
            continue
        title = key
        if key == "SINTESI":
            title = "SINTESI CLINICA (colpo d'occhio)"
        elif key == "ANAMNESI":
            title = "ANAMNESI (Soggettivo)"
        elif key == "OBIETTIVO":
            title = "OBIETTIVO (se eseguito)"
        elif key == "VALUTAZIONE EVOLUTIVA":
            title = "VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT"
        parts.append(f"{title}:\n{body}")
    return "\n\n".join(parts).strip()


def normalize_anamnesi_in_narrativa(narrativa: str) -> str:
    """Alias: normalizzazione completa narrativa Copia."""
    return normalize_narrativa_step1_copia(narrativa)


def dedupe_storia_vs_sintomi(storia: str, sintomi: str) -> str:
    return strip_sintomi_embedded_in_storia(storia)


def strip_sintomi_embedded_in_storia(storia: str) -> str:
    s = (storia or "").strip()
    m = re.search(r"(?is)\n\s*sintomi\s+riferiti\s*:", s)
    if m:
        return s[: m.start()].strip()
    m2 = re.search(r"(?is)sintomi\s+riferiti\s*:", s)
    if m2 and m2.start() > 80:
        return s[: m2.start()].strip()
    m3 = _RX_NESTED_SECTION_IN_SINT.search(s)
    if m3 and m3.start() > 80:
        return s[: m3.start()].strip()
    return s


_RX_EVO_STORIA = re.compile(
    r"(?is)(?:^|\n)\s*(?:###\s*)?Evoluzione\s+rispetto\s+seduta\s+precedente\s*:?\s*"
)
_RX_NOTE_OP_STORIA = re.compile(r"(?is)\n\s*\*\*Note operatore[^*]*\*\*")


def _markdown_headers_to_copia(text: str) -> str:
    out: List[str] = []
    for ln in (text or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^###\s*(.+?)\s*$", ln.strip())
        if m:
            title = m.group(1).strip().rstrip(":")
            out.append(f"{title}:")
        else:
            out.append(ln)
    return "\n".join(out).strip()


def _extract_side_blocks(storia: str) -> Tuple[str, str, str]:
    """Ritorna (corpo principale, blocco evoluzione formattato, coda note operatore)."""
    raw = (storia or "").replace("\r\n", "\n").strip()
    note = ""
    nm = _RX_NOTE_OP_STORIA.search(raw)
    if nm:
        note = raw[nm.start() :].strip()
        raw = raw[: nm.start()].strip()

    evo_fmt = ""
    em = _RX_EVO_STORIA.search(raw)
    if em:
        start = em.end()
        tail = raw[start:]
        nxt = re.search(
            r"(?is)\n\s*(?:###\s*)?(?:Comorbidit|Esami[/\s]*referti|Anamnesi\s+patologica)\b",
            tail,
        )
        evo_body = (tail[: nxt.start()] if nxt else tail).strip()
        raw = (raw[: em.start()] + (tail[nxt.start() :] if nxt else "")).strip()
        if evo_body and not is_step1_section_placeholder(evo_body):
            lines = _dedupe_lines(_lines_from_blob(evo_body))
            if lines:
                evo_fmt = (
                    "Evoluzione rispetto seduta precedente:\n"
                    + "\n".join(f"- {x}" for x in lines)
                )
    return raw.strip(), evo_fmt, note


def rebuild_storia_clinica_soap(
    parsed: Dict[str, List[str] | str],
    *,
    evoluzione: str = "",
    preserve_blocchi_order: bool = False,
    preserve_anamnesi_order: Optional[bool] = None,
    preserva_voci_curate: bool = False,
) -> str:
    """Ricostruisce `subjective.storia_clinica` a 3–4 blocchi Copia (senza sintomi attuali).

    ``preserva_voci_curate=True`` (compose dall'editor S / voci del profilo
    paziente): nessuna riga viene scartata per lunghezza o mancanza di «ancora
    clinica» da corpus.
    """
    if preserve_anamnesi_order is not None:
        preserve_blocchi_order = preserve_anamnesi_order
    blocks: List[str] = []
    try:
        from core.storia_clinica_format import format_storia_clinica_parsed

        rem_raw = parsed.get("anamnesi_remota") or []
        if isinstance(rem_raw, str):
            rem_raw = _lines_from_blob(rem_raw)
        com_raw = parsed.get("comorbidita") or []
        if isinstance(com_raw, str):
            com_raw = _lines_from_blob(com_raw)
        ex_raw = parsed.get("esami") or []
        if isinstance(ex_raw, str):
            ex_raw = _lines_from_blob(ex_raw)
        fmt = format_storia_clinica_parsed(
            {
                "anamnesi_remota": list(rem_raw),
                "comorbidita": list(com_raw),
                "esami": list(ex_raw),
            },
            preserve_order=preserve_blocchi_order,
            preserva_voci_curate=preserva_voci_curate,
        )
        rem = fmt.get("anamnesi_remota") or []
        com = fmt.get("comorbidita") or []
        ex = fmt.get("esami") or []
    except Exception:
        rem = _dedupe_lines(list(parsed.get("anamnesi_remota") or []))
        com = _dedupe_lines(list(parsed.get("comorbidita") or []))
        ex = _dedupe_lines(list(parsed.get("esami") or []))

    if rem or com:
        try:
            from core.memoria_anamnestica_paziente import LABEL_BOX_ANAMNESI_COMORB

            box_label = LABEL_BOX_ANAMNESI_COMORB
        except Exception:
            box_label = "Anamnesi patologica e comorbidità"
        body_lines = [f"- {x}" for x in rem] + [f"- {x}" for x in com]
        blocks.append(f"{box_label}:\n" + "\n".join(body_lines))
    iter_p = parsed.get("iter_problema") or ""
    if isinstance(iter_p, list):
        iter_p = ". ".join(str(x).strip().rstrip(".") + "." for x in iter_p if str(x).strip())
    iter_p = str(iter_p or "").strip()
    if iter_p:
        try:
            from core.soap_compila_da_step1 import _STORIA_SECTION_ITER

            iter_title = _STORIA_SECTION_ITER
        except Exception:
            iter_title = "Accertamenti e percorsi pregressi"
        blocks.append(f"{iter_title}:\n{iter_p}")
    if evoluzione.strip():
        blocks.append(evoluzione.strip())

    if ex:
        blocks.append(
            "Esami/referti in anamnesi:\n" + "\n".join(f"- {x}" for x in ex)
        )
    return "\n\n".join(blocks)


def _extract_iter_block(storia: str) -> Tuple[str, str]:
    """Separa blocco iter/accertamenti dal corpo anamnesi (prosa non bullet)."""
    raw = (storia or "").replace("\r\n", "\n").strip()
    if not raw:
        return "", ""
    m = _RX_SUB_ITER.search(raw)
    if not m:
        return raw, ""
    start = m.end()
    tail = raw[start:]
    nxt = re.search(
        r"(?is)\n\s*(?:Comorbidit|Esami[/\s]*referti|Anamnesi\s+patologica|###\s)",
        tail,
    )
    iter_body = (tail[: nxt.start()] if nxt else tail).strip()
    before = raw[: m.start()].strip()
    after = (tail[nxt.start() :] if nxt else "").strip()
    core = "\n\n".join(x for x in (before, after) if x).strip()
    return core, iter_body


def normalize_storia_clinica_soap(storia: str) -> str:
    """
    Normalizza `subjective.storia_clinica` SOAP: baseline strutturata + archivio motivi in coda.
    Idempotente su testo già conforme (S-STORIA-01).
    """
    try:
        from core.soap_step1_invariants import strip_soap_section_prefix_leak
    except Exception:
        strip_soap_section_prefix_leak = lambda x: x  # type: ignore

    from core.seduta_percorso_clinico import estrai_motivazioni_da_storia, rimuovi_sezione_motivazioni

    motivazioni = estrai_motivazioni_da_storia(storia or "")
    raw = strip_soap_section_prefix_leak(
        rimuovi_sezione_motivazioni((storia or "").replace("\r\n", "\n").strip())
    )
    if not raw and not motivazioni:
        return ""

    core, evo, note = _extract_side_blocks(raw)
    core = strip_sintomi_embedded_in_storia(core)
    core = _markdown_headers_to_copia(core)
    core = strip_distretti_attivi_meta(core)

    if not re.search(
        r"(?i)anamnesi\s+patologica(?:\s+e\s+comorbidit|\s+remota)",
        core,
    ):
        try:
            from core.memoria_anamnestica_paziente import LABEL_BOX_ANAMNESI_COMORB

            box_label = LABEL_BOX_ANAMNESI_COMORB
        except Exception:
            box_label = "Anamnesi patologica e comorbidità"
        core = f"{box_label}:\n{core}" if core else ""

    parsed = parse_copia_anamnesi_section(core)
    parsed["sintomi_riferiti"] = ""
    parsed = _reclassify_leak_lines(parsed)

    iter_body = str(parsed.get("iter_problema") or "").strip()
    if not iter_body:
        _, iter_body = _extract_iter_block(raw)

    # S-EVOL-02 / S-SEP-01: il delta seduta non va in storia_clinica (→ Assessment).
    rebuilt = rebuild_storia_clinica_soap(
        {**parsed, "iter_problema": iter_body},
        evoluzione="",
    )
    try:
        from core.soap_subjective_separation import sanitizza_storia_clinica_testo

        rebuilt = sanitizza_storia_clinica_testo(rebuilt)
    except Exception:
        pass
    if note:
        rebuilt = (rebuilt + "\n\n" + note).strip() if rebuilt else note
    try:
        from core.storia_clinica_baseline import (
            _parse_sezioni_storia,
            compone_storia_clinica_structured,
        )

        p = _parse_sezioni_storia(rebuilt)
        mot = motivazioni or p.get("motivazioni") or []
        return compone_storia_clinica_structured(
            anamnesi_remota=p.get("anamnesi_remota") or list(parsed.get("anamnesi_remota") or []),
            comorbidita=p.get("comorbidita") or list(parsed.get("comorbidita") or []),
            esami=p.get("esami") or list(parsed.get("esami") or []),
            motivazioni=mot,
            iter_problema=iter_body or p.get("iter_problema") or "",
        ).strip()
    except Exception:
        return rebuilt.strip()
