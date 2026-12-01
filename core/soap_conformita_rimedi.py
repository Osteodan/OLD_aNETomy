# -*- coding: utf-8 -*-
"""
Rimedi deterministici post-gate conformità.

Applicano correzioni **sicure** (no nuove diagnosi):
  - red flag su negazione (es. intestino regolare → drop RF);
  - anamnesi: spezza mashup (fisio+RM), separa diagnosi da imaging, dedup RM/esami;
  - codici OMS: svuota ``COND_CODICE_LEMMA_MISMATCH`` / overwrite sintomo (N/D),
    così l'export non hard-faila su etichette spuríe già riconoscibili.

Il gate rivaluta dopo i rimedi; se restano hard → blocco export/pipeline.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_INTESTINO_NEGATO = re.compile(
    r"(?i)\bintestino\s+(?:è\s+)?regolare\b|"
    r"\bsenza\s+disturbi\s+(?:intestin|significativ)|"
    r"\bevacuazioni\s+normali\b|"
    r"\bnon\s+rilevati\s+disturbi\s+a\s+livello\s+intestinale\b"
)

_RX_FISIO = re.compile(
    r"(?i)\b(fisioterap\w*|riabilitazion\w*|stretching|esercizi\s+di\s+respir)\w*"
)
_RX_IMAGING = re.compile(
    r"(?i)\b(risonanza|rm\b|rnm|rx\b|radiograf\w*|eco(?:grafia)?|tac|tc\b|imaging)\b"
)
_RX_DIAG_PROSA = re.compile(
    r"(?i)^(?:la\s+condizione\s+è\s+stata\s+diagnosticata\s+come\s+|diagnosticat[ao]\s+come\s+)"
)
_RX_E_IMAGING = re.compile(
    r"(?i),\s*e\s+(?:una\s+)?(?:risonanza|rm\b|eco|rx|tac)"
)

# Frammenti / relative orfane tipiche da mashup Gemini in APR
_RX_FRAMMENTO_ORFANO = re.compile(
    r"(?i)^("
    r"prima\s+dell['']?incidente|"
    r"dopo\s+l['']?incidente|"
    r"in\s+occasione\s+di\s+incidente|"
    r"nel\s+\w+\s+precedente|"
    r"nella\s+\w+\s+precedente|"
    r"traumi?\s+remoti?\s+includ|"
    r"il\s+quale\s+|"
    r"la\s+quale\s+|"
    r"che\s+ha\s+diagnosticat|"
    r"cui\s+ha\s+|"
    r"per\s+cui\.?|"
    r"e\s+quindi\.?"
    r")"
)
# Coda troncata / articolo appeso (MAX_TOKENS / mashup)
_RX_BULLET_TRONCATO = re.compile(
    r"(?i)("
    r"\bcon\s+tratt\w*$|"
    r"\binclud\w*\s+(?:una|un|la|il|lo|le|i)\s*$|"
    r"\b(?:una|un|il|la|lo|di|da|con|per|che|e|ed)\s*$|"
    r"\b(?:migliorat|peggiorat|diagnosticat|trattat|riportat)\w*$"
    r")"
)
_RX_LATO_PH = re.compile(r"\s*\(\s*lato\s*\?\s*\)", re.I)
_RX_LATERALITA_CHIARA = re.compile(
    r"(?i)\b(destr[oa]|sinistr[oa]|dx|sx|right|left|bilaterale)\b"
)
# Spill APR in descrizione_sintomi (allineato al gate)
_RX_APR_IN_SINTOMI = re.compile(
    r"(?i)\b("
    r"frattura|intervento|operat\w*|chirurg\w*|protesi|distorsione|"
    r"trauma\s+pregress|traumi\s+pregress|da\s+bambino|anni\s+fa\s+ha\s+subito|"
    r"incidente\s+d['']?auto|incidente\s+stradale|colpo\s+di\s+frusta"
    r")\b"
)


def _s(v: Any) -> str:
    return str(v or "").strip()


def _norm(s: str) -> str:
    t = _s(s).lower()
    t = re.sub(r"[^\wàèéìòù\s]+", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def _core_bullet(line: str) -> str:
    return re.sub(r"^[-•*]\s*", "", _s(line)).strip()


def _is_header(line: str) -> bool:
    t = _s(line)
    if not t or t.endswith(":"):
        return True
    return bool(
        re.match(
            r"(?i)^(anamnesi|storia|comorbidit|patologica|remota|percorso)",
            t,
        )
    )


def _strip_lato_placeholder_ridondante(core: str) -> Tuple[str, bool]:
    """
    In APR: toglie sempre ``(lato?)``.
    Se il lato è già nel testo → resta solo il lato; se assente → ometti il placeholder
    (non inventare lateralità).
    """
    if not _RX_LATO_PH.search(core):
        return core, False
    cleaned = _RX_LATO_PH.sub("", core)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.])", r"\1", cleaned).strip(" ,;")
    return cleaned, True


def _e_frammento_anamnesi(core: str) -> bool:
    """True se il bullet è frammento / relativa orfana / non atomo clinico."""
    t = _s(core)
    if not t or len(t) < 8:
        return True
    if _RX_FRAMMENTO_ORFANO.match(t):
        return True
    if _RX_BULLET_TRONCATO.search(t):
        return True
    # Solo congiunzione temporale senza fatto clinico (anche «Nel gennaio precedente…»)
    if re.match(
        r"(?i)^(?:prima|dopo|durante|mentre|nel|nella|intorno)\b", t
    ) and not re.search(
        r"(?i)\b(frattur\w*|intervent\w*|operat\w*|distorsion\w*|bite|diagnos\w*|"
        r"contusion\w*|protesi)\b",
        t,
    ):
        # «… precedente all'incidente» senza evento clinico proprio = orfano temporale
        if re.search(r"(?i)\bprecedente\b|\bdopo\b|\bprima\b", t) or len(t) < 55:
            return True
    # Sintomo attuale / mal di testa riversato in APR (non trauma/intervento)
    if re.search(
        r"(?i)\b(?:ha\s+(?:inoltre\s+)?sperimentato|mal\s+di\s+testa|"
        r"cefalea|emicrania)\b",
        t,
    ) and not re.search(
        r"(?i)\b(frattur\w*|intervent\w*|operat\w*|chirurg|protesi|distorsion\w*)\b",
        t,
    ):
        return True
    try:
        from core.soap_extract_quality import _e_frammento_apr_da_scartare

        if _e_frammento_apr_da_scartare(t):
            return True
    except Exception:
        pass
    return False


def _rimuovi_apr_da_descrizione_sintomi(ds: str) -> Tuple[str, int]:
    """
    Toglie da descrizione_sintomi frasi/bullet di spill APR (trauma/intervento/…).
    I fatti restano in storia_clinica se già presenti; non inventa atomi nuovi.
    """
    raw = _s(ds).replace("\r\n", "\n")
    if not raw or not _RX_APR_IN_SINTOMI.search(raw):
        return raw, 0
    removed = 0
    parts: List[str] = []
    # Spezza per bullet o frase
    chunks = re.split(r"(?<=[.!?])\s+|(?=\n\s*[-•*]\s+)", raw)
    for ch in chunks:
        t = ch.strip()
        if not t:
            continue
        core = _core_bullet(t)
        if _RX_APR_IN_SINTOMI.search(core):
            removed += 1
            continue
        parts.append(t if t.startswith(("-", "•", "*")) or "\n" in ch else t)
    if not removed:
        return raw, 0
    out = " ".join(parts) if not any(p.startswith("-") for p in parts) else "\n".join(parts)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    out = re.sub(r"[ \t]{2,}", " ", out)
    # Se svuotiamo tutto, lascia un minimo (evita S vuota)
    if len(out) < 20:
        return raw, 0
    return out, removed


def _evento_trauma_key(core: str) -> str:
    """Chiave near-dedup per stesso trauma/arto (es. frattura radio-ulna DX)."""
    n = _norm(core)
    # Stem senza \b finale: frattura/distorsione/incidente non matchano con \b dopo lo stem.
    if not re.search(
        r"(?i)\b(frattur\w*|rott[oa]|rompe|trauma|contusion\w*|distorsion\w*|"
        r"colpo\s+di\s+frusta|incident\w*)\b",
        n,
    ):
        return ""
    lato = ""
    if re.search(r"(?i)\b(destr[oa]|dx|right)\b", n):
        lato = "dx"
    elif re.search(r"(?i)\b(sinistr[oa]|sx|left)\b", n):
        lato = "sx"
    sede = "na"
    if re.search(r"(?i)\b(radio|ulna|braccio|avambraccio|omero)\b", n):
        sede = "braccio"
    elif re.search(r"(?i)\b(caviglia|malleol\w*)\b", n):
        sede = "caviglia"
    elif re.search(r"(?i)\b(spalla|gleno\w*)\b", n):
        sede = "spalla"
    elif re.search(r"(?i)\b(frusta|whiplash|cervic\w*)\b", n):
        sede = "frusta"
    elif re.search(r"(?i)\b(incident\w*|auto|stradal\w*)\b", n):
        sede = "incidente"
    kind = "trauma"
    if re.search(r"(?i)\b(frattur\w*|rott[oa]|rompe)\b", n):
        kind = "frattura"
    elif re.search(r"(?i)\bdistorsion\w*\b", n):
        kind = "distorsione"
    elif re.search(r"(?i)\bcontusion\w*\b", n):
        kind = "contusione"
    elif re.search(r"(?i)\b(frusta|whiplash)\b", n):
        kind = "frusta"
    elif re.search(r"(?i)\bincident\w*\b", n):
        kind = "incidente"
    return f"{kind}:{sede}:{lato}"


def _imaging_key(core: str) -> str:
    n = _norm(core)
    if not _RX_IMAGING.search(n):
        return ""
    sede = "na"
    if re.search(r"cervic|c\d", n):
        sede = "cervicale"
    elif re.search(r"lomb|l\d|sacr", n):
        sede = "lombare"
    elif re.search(r"dorsal|torac", n):
        sede = "dorsale"
    elif re.search(r"ginocch|knee", n):
        sede = "ginocchio"
    elif re.search(r"spalla|shoulder", n):
        sede = "spalla"
    # marker livelli
    livelli = re.findall(r"\b[clt]\d(?:\s*[-–]\s*[clt]?\d)?\b", n)
    lv = "-".join(livelli[:3]) if livelli else ""
    kind = "rm"
    if re.search(r"\brx\b|radiograf", n):
        kind = "rx"
    elif re.search(r"\beco", n):
        kind = "eco"
    elif re.search(r"\btac\b|\btc\b", n):
        kind = "tac"
    return f"{kind}:{sede}:{lv}"


def _split_fisio_imaging(core: str) -> List[str]:
    """Spezza «Fisioterapia … e una risonanza…» in due atomi."""
    if not (_RX_FISIO.search(core) and _RX_IMAGING.search(core)):
        return [core]
    # Split su « e una/un » davanti a imaging
    m = re.search(
        r"(?i)\s+e\s+(?:una\s+|un\s+)?(?=(?:risonanza|rm\b|eco|rx|tac|radiograf))",
        core,
    )
    if not m:
        return [core]
    a = core[: m.start()].strip(" ,;")
    b = core[m.end() :].strip(" ,;")
    # Prefissa imaging se manca verbo
    if b and not re.match(r"(?i)^(risonanza|rm|eco|rx|tac)", b):
        b = b
    out = []
    if a:
        out.append(a[0].upper() + a[1:] if a else a)
    if b:
        # «una risonanza magnetica lombare» → «RM lombare»
        b2 = re.sub(r"(?i)^una\s+", "", b).strip()
        b2 = re.sub(r"(?i)^risonanza\s+magnetica\b", "RM", b2)
        out.append(b2[0].upper() + b2[1:] if b2 else b2)
    return out or [core]


def _split_diagnosi_imaging(core: str) -> List[str]:
    """
    Spezza «diagnosticata come X, e una risonanza ha evidenziato Y».
    """
    if not (_RX_DIAG_PROSA.search(core) or _RX_E_IMAGING.search(core)):
        if _RX_IMAGING.search(core) and re.search(
            r"(?i)diagnosticat|discopatia|protrus", core
        ):
            pass
        else:
            return [core]
    m = _RX_E_IMAGING.search(core)
    if not m:
        # Solo prosa diagnostica lunga → snellisci
        if _RX_DIAG_PROSA.search(core):
            rest = _RX_DIAG_PROSA.sub("", core).strip(" ,.")
            # Taglia coda imaging se presente con «ha evidenziato»
            parts = re.split(r"(?i),\s*e\s+(?:una\s+)?risonanza", rest, maxsplit=1)
            if len(parts) == 2:
                diag = parts[0].strip(" ,.")
                img = "RM " + parts[1].strip(" ,.")
                img = re.sub(r"(?i)^RM\s+cervicale\s+ha\s+evidenziato\s+", "RM cervicale: ", img)
                img = re.sub(r"(?i)^magnetica\s+", "", img)
                return [c for c in (diag, img) if c]
            return [rest] if rest else [core]
        return [core]
    left = core[: m.start()].strip(" ,;")
    right = core[m.start() :].lstrip(" ,")
    right = re.sub(r"(?i)^,?\s*e\s+", "", right).strip()
    right = re.sub(r"(?i)^una\s+", "", right)
    right = re.sub(r"(?i)^risonanza\s+magnetica\b", "RM", right)
    right = re.sub(
        r"(?i)^(RM\s+cervicale)\s+ha\s+evidenziato\s+",
        r"\1: ",
        right,
    )
    right = re.sub(
        r"(?i)^(RM\s+\w+)\s+(?:ha\s+)?(?:evidenziato|mostrato|ha\s+mostrato)\s+",
        r"\1: ",
        right,
    )
    left = _RX_DIAG_PROSA.sub("", left).strip(" ,.")
    out = []
    if left:
        out.append(left[0].upper() + left[1:] if left else left)
    if right:
        out.append(right[0].upper() + right[1:] if right else right)
    return out or [core]


def normalizza_anamnesi_atomi(storia: str) -> Tuple[str, Dict[str, int]]:
    """
    Spezza mashup, drop frammenti orfani, strip ``(lato?)`` ridondante,
    dedup imaging/traumi in ``storia_clinica``.
    """
    raw = _s(storia).replace("\r\n", "\n")
    if not raw:
        return raw, {"split": 0, "dedup": 0, "dropped": 0, "lato_strip": 0}
    stats = {"split": 0, "dedup": 0, "dropped": 0, "lato_strip": 0}
    lines_out: List[str] = []
    imaging_seen: Dict[str, int] = {}
    trauma_seen: Dict[str, int] = {}

    for line in raw.split("\n"):
        st = line.strip()
        if not st:
            lines_out.append("")
            continue
        if _is_header(st) and not st.startswith("-"):
            lines_out.append(st)
            continue
        bullet = bool(re.match(r"^[-•*]\s+", st))
        core = _core_bullet(st)
        atoms = _split_fisio_imaging(core)
        if len(atoms) > 1:
            stats["split"] += 1
        expanded: List[str] = []
        for a in atoms:
            parts = _split_diagnosi_imaging(a)
            if len(parts) > 1:
                stats["split"] += 1
            expanded.extend(parts)
        for a in expanded:
            a = _s(a)
            if not a:
                continue
            if _e_frammento_anamnesi(a):
                stats["dropped"] += 1
                continue
            a2, stripped = _strip_lato_placeholder_ridondante(a)
            if stripped:
                stats["lato_strip"] += 1
                a = a2
            # Dedup imaging stesso esame/livello
            ik = _imaging_key(a)
            if ik:
                prev_i = imaging_seen.get(ik)
                if prev_i is not None and 0 <= prev_i < len(lines_out):
                    prev = _core_bullet(lines_out[prev_i])
                    if len(a) > len(prev):
                        lines_out[prev_i] = (
                            f"- {a}" if bullet or lines_out[prev_i].startswith("-") else a
                        )
                    stats["dedup"] += 1
                    continue
                imaging_seen[ik] = len(lines_out)
            # Dedup stesso trauma/arto (radio-ulna DX vs frattura scomposta braccio DX)
            tk = _evento_trauma_key(a)
            if tk and not tk.endswith(":na:") and "incidente" not in tk.split(":")[0]:
                # frattura:braccio:dx collassa varianti; incidente resta distinto da frusta
                prev_i = trauma_seen.get(tk)
                if prev_i is not None and 0 <= prev_i < len(lines_out):
                    prev = _core_bullet(lines_out[prev_i])
                    if len(a) > len(prev):
                        lines_out[prev_i] = (
                            f"- {a}" if bullet or lines_out[prev_i].startswith("-") else a
                        )
                        trauma_seen[tk] = prev_i
                    stats["dedup"] += 1
                    continue
                trauma_seen[tk] = len(lines_out)
            # Dedup exact norm
            na = _norm(a)
            dup = False
            for prev_ln in lines_out:
                if _is_header(prev_ln) or not prev_ln.strip():
                    continue
                if _norm(_core_bullet(prev_ln)) == na:
                    dup = True
                    stats["dedup"] += 1
                    break
                if ik and _imaging_key(_core_bullet(prev_ln)) == ik:
                    dup = True
                    stats["dedup"] += 1
                    break
            if dup:
                continue
            lines_out.append(f"- {a}" if bullet or st.startswith("-") else a)

    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip()
    return text if text else raw, stats


def _iter_red_flag_lists(soap: dict) -> List[Tuple[str, List]]:
    """Percorsi noti dove vivono le RF."""
    out: List[Tuple[str, List]] = []
    for path, container, key in (
        ("assessment.red_flags", soap.get("assessment"), "red_flags"),
        ("soap.red_flags", soap, "red_flags"),
        ("soap.red_flags_detected", soap, "red_flags_detected"),
        ("assessment.red_flags_items", soap.get("assessment"), "red_flags_items"),
    ):
        if isinstance(container, dict):
            lst = container.get(key)
            if isinstance(lst, list):
                out.append((path, lst))
    return out


def filtra_red_flags_negazione(soap: dict) -> int:
    """Rimuove RF intestino/vescica quando il testo nega disturbi. Ritorna n rimossi."""
    if not isinstance(soap, dict):
        return 0
    blob_parts: List[str] = []
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    blob_parts.append(_s(sub.get("descrizione_sintomi")))
    blob_parts.append(_s(sub.get("storia_clinica")))
    blob_parts.append(_s(obj.get("osservazioni_esame")))
    blob_parts.append(_s(obj.get("note_esame")))
    # Note strutturate
    note = obj.get("note_esame_strutturate") or obj.get("rilevazioni")
    if isinstance(note, dict):
        blob_parts.extend(_s(v) for v in note.values())
    elif isinstance(note, list):
        blob_parts.extend(_s(x) for x in note)
    blob = "\n".join(blob_parts)
    if not _RX_INTESTINO_NEGATO.search(blob):
        # Anche «Non rilevati disturbi a livello intestinale» in O
        if not re.search(r"(?i)non\s+rilevati\s+disturbi.*intestin", blob):
            return 0

    removed = 0

    def _is_falso_intestinale(item: Any) -> bool:
        if isinstance(item, str):
            t = item.lower()
        elif isinstance(item, dict):
            t = " ".join(
                _s(item.get(k)).lower()
                for k in (
                    "categoria",
                    "tipo",
                    "motivo",
                    "motivo_clinico",
                    "keyword",
                    "testo",
                    "passaggio",
                )
            )
        else:
            return False
        if "intestin" not in t and "vescica" not in t:
            return False
        # Se la RF stessa cita «regolare» / senza disturbi → sicuramente falso
        return True

    for _path, lst in _iter_red_flag_lists(soap):
        new_lst = []
        for item in lst:
            if _is_falso_intestinale(item):
                removed += 1
                continue
            new_lst.append(item)
        lst[:] = new_lst

    return removed


def _svuota_codici_lemma_mismatch(codici: List[Any]) -> Tuple[List[Any], int]:
    """
    Svuota codici OMS non fedeli al lemma della condizione (N/D).

    Usa ``sanitizza_voce_per_regole_associazione``: conserva la condizione clinica,
    toglie codice/titolo WHO spurío. Ritorna (lista, n_voci_svuotate).
    """
    try:
        from core.codici_associazione_regole import (
            blob_codice_voce,
            sanitizza_voce_per_regole_associazione,
        )
    except Exception:
        return list(codici or []), 0

    out: List[Any] = []
    n_svuotati = 0
    for row in list(codici or []):
        if not isinstance(row, dict):
            out.append(row)
            continue
        before = blob_codice_voce(row)
        fixed = sanitizza_voce_per_regole_associazione(row)
        after = blob_codice_voce(fixed)
        if before and not after:
            n_svuotati += 1
        out.append(fixed)
    return out, n_svuotati


def applica_rimedi_conformita(
    soap: Any,
    codici: Any = None,
) -> Tuple[Any, Any, Dict[str, int]]:
    """
    Applica rimedi in-place su copia logica del soap.
    Ritorna (soap, codici, stats).
    """
    stats = {
        "rf_rimossi": 0,
        "anamnesi_split": 0,
        "anamnesi_dedup": 0,
        "anamnesi_dropped": 0,
        "anamnesi_lato_strip": 0,
        "sintomi_apr_rimossi": 0,
        "codici_lemma_svuotati": 0,
    }
    if not isinstance(soap, dict):
        return soap, codici, stats

    stats["rf_rimossi"] = filtra_red_flags_negazione(soap)

    sub = soap.get("subjective")
    if isinstance(sub, dict):
        # Spill APR → fuori da descrizione_sintomi
        ds = _s(sub.get("descrizione_sintomi"))
        if ds:
            new_ds, n_apr = _rimuovi_apr_da_descrizione_sintomi(ds)
            if n_apr and new_ds != ds:
                sub["descrizione_sintomi"] = new_ds
                stats["sintomi_apr_rimossi"] = n_apr
        if not sub.get("storia_clinica_operatore"):
            sc = _s(sub.get("storia_clinica"))
            if sc:
                new_sc, st = normalizza_anamnesi_atomi(sc)
                stats["anamnesi_split"] = int(st.get("split") or 0)
                stats["anamnesi_dedup"] = int(st.get("dedup") or 0)
                stats["anamnesi_dropped"] = int(st.get("dropped") or 0)
                stats["anamnesi_lato_strip"] = int(st.get("lato_strip") or 0)
                try:
                    from core.soap_extract_quality import scrub_storia_clinica_apr

                    scrubbed = scrub_storia_clinica_apr(new_sc)
                    if scrubbed and scrubbed.strip():
                        new_sc = scrubbed
                    # Scrub può riintrodurre (lato?): ritaglia sempre in APR
                    new_sc2, n_lato = normalizza_anamnesi_atomi(new_sc)
                    if n_lato.get("lato_strip") or n_lato.get("dropped"):
                        stats["anamnesi_lato_strip"] += int(n_lato.get("lato_strip") or 0)
                        stats["anamnesi_dropped"] += int(n_lato.get("dropped") or 0)
                        new_sc = new_sc2
                except Exception:
                    pass
                if new_sc != sc:
                    sub["storia_clinica"] = new_sc
        soap["subjective"] = sub

    working: Any = codici
    if working is None:
        working = soap.get("classificazione_icd") or soap.get("codici_icd")

    if isinstance(working, list):
        new_codici = list(working)
        # Prima lemma↔OMS (COND_CODICE_LEMMA_MISMATCH): altrimenti p1/p2
        # può già aver svuotato il codice e il conteggio rimedio resta a 0.
        try:
            new_codici, n_lemma = _svuota_codici_lemma_mismatch(new_codici)
            stats["codici_lemma_svuotati"] = int(n_lemma)
        except Exception:
            pass
        try:
            from core.codici_distribuzione_regole import allinea_coerenza_distribuzione_p1_p2

            n_in = len(new_codici)
            new_codici = allinea_coerenza_distribuzione_p1_p2(new_codici, soap=soap)
            stats["codici_p1_p2_coerenza"] = abs(n_in - len(new_codici))
        except Exception:
            pass
        soap["classificazione_icd"] = new_codici
        codici = new_codici

    return soap, codici, stats


class ConformitaExportBlocked(Exception):
    """Export PDF bloccato dal gate di conformità."""

    def __init__(self, report: Dict[str, Any]):
        self.report = report or {}
        msgs = [
            str(v.get("messaggio") or v.get("code") or "")
            for v in (self.report.get("violazioni") or [])
            if v.get("severita") == "hard"
        ][:6]
        detail = "; ".join(m for m in msgs if m) or "violazioni hard di conformità"
        super().__init__(
            f"Export SOAP bloccato (conformità={self.report.get('esito')}): {detail}"
        )
