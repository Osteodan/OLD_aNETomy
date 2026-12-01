# -*- coding: utf-8 -*-
"""
Separazione temporale del Subjective SOAP (regola generale anti-leak).

S-SEP-01  **Principio di separazione temporale**
          ``storia_clinica`` = solo fatti **storici o strutturalmente atemporali**:
          anamnesi remota, comorbidità/farmaci cronici, esami passati, archivio
          «Motivi di consulto nel percorso» (``Seduta {data}: …``) — **in coda**, dopo baseline ed esami.

          **Vietato** in ``storia_clinica`` (→ ``descrizione_sintomi`` se motivo odierno,
          → Assessment se delta clinico):
          - confronto con seduta precedente o andamento nel percorso;
          - miglioramento/peggioramento/persistenza **rispetto a trattamento o seduta**;
          - frasi «nonostante il miglioramento…», «post-trattamento», «rispetto all'ultima…».

          Implementazione: ``is_contenuto_dinamico_seduta`` + ``sanitizza_storia_clinica_testo``.
"""
from __future__ import annotations

import re
from typing import List, Sequence

# Sezioni da rimuovere interamente (varianti titolo).
_RX_BLOCCO_EVO_STORIA = re.compile(
    r"(?is)(?:^|\n)\s*(?:###\s*)?"
    r"(?:"
    r"Evoluzione\s+rispetto\s+seduta\s+precedente|"
    r"Evoluzione\s+(?:clinica\s+)?rispetto\s+(?:alla\s+)?(?:seduta|visita)\s+precedente|"
    r"Andamento\s+rispetto\s+(?:alla\s+)?seduta\s+precedente|"
    r"Delta\s+(?:clinico\s+)?(?:rispetto\s+)?(?:seduta|visita)"
    r")\s*:?\s*"
)

# Archivio motivi: snapshot di una seduta passata (consentito).
_RX_ARCHIVIO_SEDUTA = re.compile(
    r"(?i)^seduta\s+(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}[/.-]\d{1,2}[/.-]\d{1,2}|precedente|\d+)\s*:"
)

# Contesto chiaramente storico/remoto (non delta di percorso).
_RX_CONTESTO_STORICO = re.compile(
    r"(?i)\b("
    r"anni\s+fa|decenni\s+fa|molti\s+anni\s+fa|"
    r"in\s+anamnesi\s+remota|anamnesi\s+positiva\s+per|"
    r"intervent(?:o|i)\s+(?:chirurgic\w*\s+)?(?:circa\s+)?(?:\d{4}|\d+\s*-\s*\d+\s+anni\s+fa)|"
    r"episodio\s+(?:di\s+)?\w+\s+(?:acut\w+\s+)?(?:insort\w+\s+)?(?:molti\s+)?anni\s+fa|"
    r"antecedent\w*\s+remot|baseline\s+nota"
    r")\b"
)

_RX_DELTA_SEDUTA = re.compile(
    r"(?i)\b("
    r"persist(?:e|ono|enza)(?:\s+(?:il|la|lo|i|gli|le|del|della|dei|nonostante))?|"
    r"nonostante\s+(?:il\s+)?(?:miglioramento|beneficio|trattamento|intervento)|"
    r"malgrado\s+(?:il\s+)?(?:miglioramento|beneficio)|"
    r"pur\s+(?:avendo|con)\s+(?:migliorato|beneficio)|"
    r"post[\-\s]trattament\w*|"
    # «dopo seduta prolungata» = stare seduti a lungo (sintomo), NON post-trattamento
    r"dopo\s+l['\u2019]?ultima\s+(?:seduta|visita|manipolazione|sessione)|"
    r"dopo\s+(?:la\s+)?(?:seduta|visita)\s+(?:precedente|osteopatic\w*|di\s+trattamento|di\s+controllo)|"
    r"dopo\s+(?:manipolazione|sessione\s+(?:di\s+)?trattamento)|"
    r"rispetto\s+(?:all['\u2019]?ultima|alla\s+(?:seduta|visita)\s+precedent\w*)|"
    r"confronto\s+con\s+(?:la\s+)?(?:seduta|visita)\s+precedent\w*|"
    r"peggior(?:amento|ato|a)\s+(?:dei\s+)?sintom\w*|"
    r"miglior(?:amento|ato|a)\s+(?:della\s+)?(?:sensibilit\w*|sintomat\w*|tolleranza\s+post)|"
    r"beneficio\s+(?:percepito\s+)?(?:dal|dalla|dopo)\s+(?:trattament\w*|seduta|terapia)|"
    r"andamento\s+(?:sintomatologico\s+)?(?:rispetto|vs\.?|negativo|positivo)|"
    r"delta\s+(?:clinic\w*|seduta)|"
    r"in\s+(?:variazione|miglioramento|peggioramento)\s+rispetto"
    r")\b"
)

_RX_TITOLO_SEZIONE_STORIA = re.compile(
    r"(?i)^(?:###\s*)?"
    r"(?:"
    r"Anamnesi\s+patologica|Anamnesi\s+remota|"
    r"Motivazioni\s+di\s+consulto|"
    r"Comorbidit\w*|Esami[/\s]*referti|"
    r"Evoluzione|Andamento|Delta"
    r")"
)


def is_contenuto_dinamico_seduta(text: str) -> bool:
    """
    True se la riga descrive andamento/delta di percorso (non anamnesi storica).

    S-SEP-01: tali righe non devono finire in ``storia_clinica``.
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if len(t) < 10:
        return False
    if _RX_ARCHIVIO_SEDUTA.match(t):
        return False
    if _RX_CONTESTO_STORICO.search(t) and not _RX_DELTA_SEDUTA.search(t):
        return False
    try:
        from core.step1_iter_evolutivo import is_evolutivo_line

        if is_evolutivo_line(t):
            return True
    except Exception:
        pass
    if _RX_DELTA_SEDUTA.search(t):
        return True
    return False


def filtra_righe_storia_clinica(lines: Sequence[str]) -> List[str]:
    """Rimuove righe di delta/andamento seduta da elenchi anamnesi."""
    out: List[str] = []
    for raw in lines or []:
        line = str(raw or "").strip()
        if not line:
            continue
        if is_contenuto_dinamico_seduta(line):
            continue
        out.append(line)
    return out


def _prossima_sezione_storia(text: str) -> re.Match[str] | None:
    return re.search(
        r"(?is)\n\s*(?:###\s*)?"
        r"(?:"
        r"Anamnesi\s+patologica|Anamnesi\s+remota|"
        r"Motivazioni\s+di\s+consulto|"
        r"Comorbidit\w*|Esami[/\s]*referti"
        r")\s",
        text or "",
    )


def _titolo_e_blocco_evoluzione(title: str) -> bool:
    return bool(re.search(r"(?i)\b(?:evoluzione|andamento|delta)\b", title or ""))


def _rimuovi_blocco_evoluzione_storia(text: str) -> str:
    raw = (text or "").replace("\r\n", "\n")
    while True:
        m = _RX_BLOCCO_EVO_STORIA.search(raw)
        if not m:
            break
        start = m.start()
        tail = raw[m.end() :]
        nxt = _prossima_sezione_storia(tail)
        if nxt:
            raw = (raw[:start] + tail[nxt.start() :]).strip()
        else:
            raw = raw[:start].strip()
    return raw.strip()


def _filtra_bullet_nel_testo(blob: str) -> str:
    lines_out: List[str] = []
    for raw in (blob or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            if lines_out and lines_out[-1] != "":
                lines_out.append("")
            continue
        m = re.match(r"^(\s*[-*•]\s*)(.+)$", line)
        if m:
            body = m.group(2).strip()
            if is_contenuto_dinamico_seduta(body):
                continue
            lines_out.append(f"{m.group(1)}{body}")
            continue
        if is_contenuto_dinamico_seduta(line.strip()):
            continue
        lines_out.append(line)
    return "\n".join(lines_out).strip()


def sanitizza_storia_clinica_testo(storia: str) -> str:
    """
    Applica S-SEP-01: rimuove blocchi/sezioni evoluzione e righe di delta seduta.
    Idempotente; sicuro su SOAP già normalizzate.
    """
    raw = _rimuovi_blocco_evoluzione_storia(str(storia or "").strip())
    if not raw:
        return ""
    parts: List[str] = []
    current_title = ""
    current_body: List[str] = []

    def flush() -> None:
        nonlocal current_title, current_body
        if not current_title and not current_body:
            return
        if current_title and _titolo_e_blocco_evoluzione(current_title):
            current_title = ""
            current_body = []
            return
        body_txt = "\n".join(current_body).strip()
        if body_txt:
            body_txt = _filtra_bullet_nel_testo(body_txt)
        if current_title:
            block = f"{current_title}\n{body_txt}".strip() if body_txt else current_title.strip()
        else:
            block = _filtra_bullet_nel_testo(body_txt)
        if block.strip() and not _titolo_e_blocco_evoluzione(block.split("\n", 1)[0]):
            parts.append(block.strip())
        current_title = ""
        current_body = []

    for ln in raw.split("\n"):
        if _RX_TITOLO_SEZIONE_STORIA.match(ln.strip()):
            flush()
            current_title = ln.strip().rstrip(":")
            if not current_title.endswith(":"):
                current_title += ":"
            continue
        current_body.append(ln)

    flush()
    return "\n\n".join(parts).strip()


def is_leak_cross_visita_in_sintomi(text: str) -> bool:
    """
    True se la frase descrive delta di **altra seduta** (post-trattamento, vs N-1…).

    Più stretto di ``is_contenuto_dinamico_seduta``: non rimuove durata/iter del
  motivo attuale in prima visita (es. «peggioramento da 1.5 anni»).
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if len(t) < 10:
        return False
    if _RX_ARCHIVIO_SEDUTA.match(t):
        return False
    return bool(_RX_DELTA_SEDUTA.search(t))


def depura_delta_seduta_da_descrizione_sintomi(
    text: str,
    *,
    evolutiva: bool = False,
) -> str:
    """
    S-SEP-01 su ``descrizione_sintomi``: in prima visita / non evolutiva rimuove
    frasi di delta di percorso (post-trattamento, persistenza vs seduta precedente…).
    """
    raw = str(text or "").strip()
    if not raw or evolutiva:
        return raw
    chunks = [
        c.strip().lstrip("-").strip()
        for c in re.split(r"(?<=[.!?])\s+|\n+", raw)
        if c.strip()
    ]
    kept = [c for c in chunks if not is_leak_cross_visita_in_sintomi(c)]
    if not kept:
        return ""
    if len(kept) == 1:
        return kept[0]
    return ". ".join(kept)


_RX_INLINE_EVO_SUFFIX = re.compile(
    r"(?i)\s*[.\-–—]?\s*(?:"
    r"Evoluzione\s+rispetto\s+(?:alla\s+)?(?:seduta|visita)\s+precedente|"
    r"Andamento\s+rispetto\s+(?:alla\s+)?(?:seduta|visita)\s+precedente|"
    r"Delta\s+(?:clinico\s+)?rispetto\s+(?:alla\s+)?(?:seduta|visita)\s+precedente"
    r")\s*[:\-–—]?\s*"
)


def depura_delta_seduta_da_riga_step1(text: str, *, evolutiva: bool = False) -> str:
    """
    Rimuove suffissi «Evoluzione rispetto seduta precedente — …» e frasi delta
    di percorso da righe Step 1 (anamnesi, timeline, sintomi).
    """
    raw = str(text or "").strip()
    if not raw or evolutiva:
        return raw
    head = _RX_INLINE_EVO_SUFFIX.split(raw, maxsplit=1)[0].strip()
    if not head:
        return ""
    parts = re.split(r"(?<=[.!?])\s+|\s+;\s+", head)
    kept: List[str] = []
    for p in parts:
        chunk = p.strip().lstrip("-•* ").strip()
        if not chunk or len(chunk) < 8:
            continue
        if _RX_BLOCCO_EVO_STORIA.match(chunk):
            continue
        if is_leak_cross_visita_in_sintomi(chunk):
            continue
        kept.append(chunk)
    if not kept:
        return ""
    if len(kept) == 1:
        return kept[0]
    return ". ".join(kept)


def depura_delta_seduta_da_lista_step1(
    lines: Sequence[str],
    *,
    evolutiva: bool = False,
) -> List[str]:
    """Applica ``depura_delta_seduta_da_riga_step1`` a ogni riga, deduplicando."""
    if evolutiva:
        return [str(x).strip() for x in lines if str(x).strip()]
    out: List[str] = []
    seen: set[str] = set()
    for raw in lines:
        cleaned = depura_delta_seduta_da_riga_step1(str(raw or ""), evolutiva=False)
        if not cleaned:
            continue
        key = re.sub(r"\s+", " ", cleaned.lower().strip())[:160]
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
    return out
