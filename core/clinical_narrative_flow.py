# -*- coding: utf-8 -*-
"""
Composizione di prosa clinica scorrevole per motivo/sintomi SOAP (offline).

Finalizzazione trasversale di tutti i box S/O/A/P: ``core.soap_narrativa_finale`` (NARR-SOAP).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_DISTRICT_TAG = re.compile(r"^\s*\([^)]{2,40}\)\s*:?\s*")
_RX_LEADING_BULLET = re.compile(r"^[\s•\-\*]+\s*")


def _clean_clause(raw: str) -> str:
    try:
        from core.step1_subjective_smistamento import strip_motivo_consulto_header

        s = strip_motivo_consulto_header(str(raw or ""))
    except Exception:
        s = re.sub(
            r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*", "", str(raw or "")
        ).strip()
    s = _RX_LEADING_BULLET.sub("", s)
    try:
        from core.sintomi_step1_fidelity import strip_distretto_tag_preserva_lateralita

        s = strip_distretto_tag_preserva_lateralita(s)
    except Exception:
        s = _RX_DISTRICT_TAG.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;.")
    if re.match(r"(?i)^traumi\s+remoti\s*:?\s*$", s):
        return ""
    return s


def _strip_redundant_parentheticals(text: str) -> str:
    """Rimuove parentesi auto-referenziali: «cervicale (cervicale)» → «cervicale».

    Toglie una parentesi `(x)` quando il suo contenuto (token singolo) ricompare già
    come parola nel testo fuori dalla parentesi (ridondanza), preservando invece le
    parentesi informative (es. «(bruxismo)» se «bruxismo» non è altrove)."""
    if not text or "(" not in text:
        return text or ""

    def _repl(m: "re.Match") -> str:
        inner = m.group(1).strip()
        if not inner or " " in inner or len(inner) < 3:
            return m.group(0)
        fuori = re.sub(r"\([^)]*\)", "", text)
        if re.search(rf"(?i)\b{re.escape(inner)}", fuori):
            return ""
        return m.group(0)

    out = re.sub(r"\s*\(([^)]{2,40})\)", _repl, text)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,;:.])", r"\1", out)
    return out.strip()


def _dedup_region_tokens(text: str) -> str:
    """Collassa ripetizioni ravvicinate dello stesso termine di regione nella frase
    («cervicale, talvolta in concomitanza cervicale» → una sola occorrenza).

    Non tocca la seconda occorrenza se la prima è solo etichetta («Ginocchio: …»)
    o se rimuoverla spezzerebbe la prosa («al ginocchio operato» → «al operato»).
    """
    if not text:
        return text or ""
    regioni = (
        "cervicale", "lombare", "dorsale", "sacrale", "cranica", "mandibolare",
        "ginocchio", "anca", "spalla", "gomito", "polso", "caviglia", "piede",
    )
    out = text
    for reg in regioni:
        # «<reg> ... <reg>» entro una stessa frase: rimuove la seconda occorrenza bare.
        pat = re.compile(
            rf"(?i)(\b{reg}\b[^.!?]*?)\b{reg}\b", flags=re.UNICODE
        )
        prev = None
        while prev != out:
            prev = out

            def _repl(m: "re.Match[str]", _reg: str = reg) -> str:
                head = m.group(1)
                # Prima occorrenza = solo etichetta di paragrafo → non dedupare il corpo
                if re.search(rf"(?i)^{re.escape(_reg)}\s*:\s*$", head.strip()) or re.search(
                    rf"(?i)\b{re.escape(_reg)}\s*:\s*$", head.rstrip()
                ):
                    return m.group(0)
                # Evita «al/alla/del … operato/intervento» senza sostantivo
                rest = out[m.end() : m.end() + 24]
                if re.match(
                    r"(?i)\s+(?:operat\w*|intervent\w*|protes\w*|ricostruzion\w*)\b",
                    rest,
                ):
                    return m.group(0)
                # Evita «intervento al» / «prima dell'» senza sostantivo dopo la rimozione
                if re.search(
                    r"(?i)\b(?:al|alla|all['\u2019]|del|della|dell['\u2019]|di|sul|sulla)\s*$",
                    head.rstrip(" ,;:"),
                ):
                    return m.group(0)
                # Fine frase subito dopo → spezzerebbe «… al.»
                if re.match(r"(?i)\s*(?:[.!?,;)]|$)", rest or ""):
                    return m.group(0)
                return head.rstrip(" ,;:")

            out2 = pat.sub(_repl, out, count=1)
            if out2 == out:
                break
            out = out2
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,;:.])", r"\1", out)
    out = re.sub(r"([,;:])\s*([,;:])", r"\1", out)
    return out.strip()


def normalizza_chiarezza_motivo(text: str) -> str:
    """Passo finale di chiarezza per motivo/sintomi: niente ridondanze, niente
    parentesi auto-referenziali, niente termini di regione ripetuti."""
    if not str(text or "").strip():
        return ""
    t = _strip_redundant_parentheticals(text)
    t = _dedup_region_tokens(t)
    # Ripulisga residui «distretto:» dopo strip parentesi
    t = re.sub(r"\b(cervicale|lombare|dorsale|mandibolare)\s*:\s*", r"\1, ", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;:-.")
    return t


# Verbi di voce paziente già attributivi (non anteporre un secondo «Riferisce»).
_RX_VERBO_VOCE_S = re.compile(
    r"(?i)^(riferisce|lamenta|segnala|descrive|presenta|denuncia|accusa|nota)\b"
)
_RX_ART_PAZIENTE = r"(?:(?:il|la)\s+)?paziente"
_RX_STACK_PAZIENTE_VERBO = re.compile(
    r"(?i)^(?:riferisce\s+)?" + _RX_ART_PAZIENTE + r"\s+"
    r"(lamenta|riferisce|segnala|descrive|presenta|denuncia|accusa)\s+"
)
_RX_RIFERISCE_POI_VERBO = re.compile(
    r"(?i)^riferisce\s+(lamenta|segnala|descrive|presenta|denuncia|accusa)\s+"
)
_RX_RIFERISCE_PAZIENTE = re.compile(
    r"(?i)^riferisce\s+" + _RX_ART_PAZIENTE + r"\s+"
)
_RX_PAZIENTE_LEAD = re.compile(r"(?i)^" + _RX_ART_PAZIENTE + r"\s+")
_RX_PAZIENTE_RIFERISCE = re.compile(
    r"(?i)^" + _RX_ART_PAZIENTE + r"\s+riferisce\s+"
)


def apri_prosa_voce_paziente(text: str) -> str:
    """
    Apertura S in italiano clinico corretto: una sola attribuzione.

    Evita stack tipo «Riferisce paziente lamenta da circa…» → «Riferisce da circa…».
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return ""

    m = _RX_STACK_PAZIENTE_VERBO.match(s)
    if m:
        rest = s[m.end() :].strip()
        s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
            f"Riferisce {rest}" if rest else "Riferisce"
        )
    elif _RX_RIFERISCE_POI_VERBO.match(s):
        m2 = _RX_RIFERISCE_POI_VERBO.match(s)
        assert m2 is not None
        rest = s[m2.end() :].strip()
        s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
            f"Riferisce {rest}" if rest else "Riferisce"
        )
    elif _RX_PAZIENTE_RIFERISCE.match(s):
        rest = _RX_PAZIENTE_RIFERISCE.sub("", s).strip()
        s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
            f"Riferisce {rest}" if rest else "Riferisce"
        )
    elif _RX_RIFERISCE_PAZIENTE.match(s):
        rest = _RX_RIFERISCE_PAZIENTE.sub("", s).strip()
        if _RX_VERBO_VOCE_S.match(rest):
            # «Riferisce paziente lamenta X» già gestito sopra; qui «Riferisce paziente dolore…»
            m3 = _RX_VERBO_VOCE_S.match(rest)
            assert m3 is not None
            if m3.group(1).lower() != "riferisce":
                rest2 = rest[m3.end() :].strip()
                s = f"Riferisce {rest2[0].lower()}{rest2[1:]}" if len(rest2) > 1 else (
                    f"Riferisce {rest2}" if rest2 else "Riferisce"
                )
            else:
                rest2 = rest[m3.end() :].strip()
                s = f"Riferisce {rest2[0].lower()}{rest2[1:]}" if len(rest2) > 1 else (
                    f"Riferisce {rest2}" if rest2 else "Riferisce"
                )
        else:
            s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
                f"Riferisce {rest}" if rest else "Riferisce"
            )
    elif _RX_PAZIENTE_LEAD.match(s):
        rest = _RX_PAZIENTE_LEAD.sub("", s).strip()
        if _RX_VERBO_VOCE_S.match(rest):
            m4 = _RX_VERBO_VOCE_S.match(rest)
            assert m4 is not None
            if m4.group(1).lower() == "riferisce":
                rest2 = rest[m4.end() :].strip()
                s = f"Riferisce {rest2[0].lower()}{rest2[1:]}" if len(rest2) > 1 else (
                    f"Riferisce {rest2}" if rest2 else "Riferisce"
                )
            else:
                # «Paziente lamenta da circa X» → «Riferisce da circa X»
                rest2 = rest[m4.end() :].strip()
                s = f"Riferisce {rest2[0].lower()}{rest2[1:]}" if len(rest2) > 1 else (
                    f"Riferisce {rest2}" if rest2 else "Riferisce"
                )
        else:
            s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
                f"Riferisce {rest}" if rest else "Riferisce"
            )
    elif _RX_VERBO_VOCE_S.match(s):
        m5 = _RX_VERBO_VOCE_S.match(s)
        assert m5 is not None
        if m5.group(1).lower() != "riferisce":
            rest = s[m5.end() :].strip()
            s = f"Riferisce {rest[0].lower()}{rest[1:]}" if len(rest) > 1 else (
                f"Riferisce {rest}" if rest else "Riferisce"
            )
    elif not re.match(
        r"(?i)^(riferisce|rispetto|come\s+motivo\s+di\s+consulto|novit[aà]\s+di\s+questa)\b",
        s,
    ):
        s = f"Riferisce {s[0].lower()}{s[1:]}" if len(s) > 1 else f"Riferisce {s}"

    try:
        from core.assessment_motivo_seduta import risistema_esposizione_motivo_consulto

        s = risistema_esposizione_motivo_consulto(s)
    except Exception:
        pass

    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    # Sicurezza: collassi residui
    s = re.sub(r"(?i)^riferisce\s+riferisce\s+", "Riferisce ", s)
    s = re.sub(r"(?i)^riferisce\s+(?:(?:il|la)\s+)?paziente\s+", "Riferisce ", s)
    s = re.sub(
        r"(?i)^riferisce\s+(lamenta|segnala|descrive|presenta|denuncia|accusa)\s+",
        "Riferisce ",
        s,
    )
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s.strip()


def _ensure_period(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    if s.endswith((".", "!", "?")):
        return s
    return s + "."


def _strip_trailing_dangling_conj(s: str) -> str:
    """Toglie « e» / « di» orfani a fine clausola prima di chiudere il periodo."""
    t = (s or "").rstrip()
    t = re.sub(
        r"(?i)\s+(?:e|ed|o|od|di|da|con|per|a|in|su|tra|fra)\s*$",
        "",
        t,
    ).rstrip(" ,;")
    return t


def _lc_join(prev: str, nxt: str) -> str:
    nxt = (nxt or "").strip().rstrip(".")
    if not nxt:
        return prev
    if not prev:
        return _ensure_period(nxt)
    prev = _strip_trailing_dangling_conj(prev)
    sep = ", "
    if len(nxt) > 72 or re.search(r"(?i)^(?:inoltre|episod|riferisce|da\s+circa)", nxt):
        sep = ". "
        if not prev.rstrip().endswith((".", "!", "?")):
            prev = prev.rstrip() + "."
        c0 = nxt[0].upper() + nxt[1:] if len(nxt) > 1 else nxt.upper()
        return f"{prev} {c0}"
    c0 = nxt[0].lower() + nxt[1:] if nxt[0].isupper() and len(nxt) > 1 else nxt
    return f"{prev.rstrip().rstrip('.')}{sep}{c0}"


def _merge_clauses(clauses: List[str]) -> str:
    out = ""
    for c in clauses:
        c = _clean_clause(c)
        if not c:
            continue
        if not out:
            out = c
            continue
        if len(c) < 55 and not re.search(r"(?i)\bda\s+\d", c):
            out = _lc_join(out, c)
        else:
            out = _lc_join(_ensure_period(out), c)
    return _ensure_period(out)


def _motivo_priority(line: str) -> int:
    try:
        from core.step1_longitudinale import _motivo_line_priority

        return _motivo_line_priority(line)
    except Exception:
        s = (line or "").lower()
        if "cervical" in s or "notte" in s or "testa" in s:
            return 0
        return 5


def _is_cervicale_cluster(clause: str) -> bool:
    s = (clause or "").lower()
    # Cluster "primario" = motivo di consulto saliente (acuto/recente/intenso → priorità
    # negativa) o motivo primario regionale di fallback (priorità 0).
    if _motivo_priority(clause) <= 0:
        return True
    return bool(
        re.search(
            r"(?i)\b(rigidit[aà]\s+mattutina|risveglio\s+mattutino|progressiva\s+riduzione)",
            s,
        )
    )


def _split_primary_secondary(clauses: List[str]) -> Tuple[List[str], List[str]]:
    primary: List[str] = []
    secondary: List[str] = []
    for c in clauses:
        if _is_cervicale_cluster(c):
            primary.append(c)
        else:
            secondary.append(c)
    if not primary and secondary:
        primary.append(secondary.pop(0))
    return primary, secondary


def compose_motivo_lines_to_prose(lines: List[str]) -> str:
    """
    Trasforma elenco frammenti Step 1 in prosa leggibile (motivo di consulto + sintomi).
    S-MOTIVO-01: il disturbo con priorità più alta (acuto/recente/intenso) apre il testo.
    S-NARR-01: delega al compositore cronologico per distretto quando disponibile.
    """
    try:
        from core.sintomi_riferiti_narrativa import compila_sintomi_riferiti_narrativa

        out = compila_sintomi_riferiti_narrativa(lines or [])
        if out.strip():
            return out
    except Exception:
        pass
    raw_cleaned = [_clean_clause(x) for x in (lines or []) if _clean_clause(x)]
    if not raw_cleaned:
        return ""
    raw_cleaned.sort(key=_motivo_priority)

    # Evita di incollare micro-frammenti ASR al capofila (causa «testa: sinistra: spinta…»)
    merged_in: List[str] = []
    for s in raw_cleaned:
        if merged_in and len(s) < 32 and not re.search(r"(?i)\b(dolor\w*|lomb\w*|ginocch\w*|massagg\w*)", s):
            if len(merged_in[-1]) < 80:
                merged_in[-1] = _lc_join(merged_in[-1], s).rstrip(".")
                continue
        merged_in.append(s)

    if len(merged_in) == 1:
        text = _ensure_period(merged_in[0])
    else:
        chief = _ensure_period(merged_in[0])
        tail_parts = merged_in[1:]
        tail = _merge_clauses(tail_parts)
        if tail:
            t = tail.rstrip(".")
            if not re.match(r"(?i)^(riferisce|inoltre|episod)", t):
                t = f"Riferisce inoltre {t[0].lower()}{t[1:]}" if len(t) > 1 else t
            text = f"{chief} {_ensure_period(t)}".strip()
        else:
            text = chief

    text = re.sub(r"\.\s*\.", ".", text)
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r",\s*\.", ".", text)
    try:
        from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

        if soap_regole_evolutive_abilitate():
            text = normalizza_chiarezza_motivo(text)
    except Exception:
        pass
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        text = normalize_clinical_italian_orthography(text)
    except Exception:
        pass
    text = re.sub(r"(?i)^(?:riferisce\s+inoltre|inoltre)\s+[,;]?\s*", "", (text or "").strip())
    return text.strip()


def _distretto_prosa(s: str) -> str:
    try:
        from core.sintomi_riferiti_narrativa import _classifica_distretto

        return _classifica_distretto(s)
    except Exception:
        return "generale"


def _same_prosa_cluster(prev: str, nxt: str) -> bool:
    """True se due frasi possono essere unite senza perdere chiarezza."""
    if _distretto_prosa(prev) != _distretto_prosa(nxt):
        return False
    if re.search(r"(?i)\bmotivo\s+di\s+consulto\b", prev) and _distretto_prosa(nxt) != _distretto_prosa(prev):
        return False
    if len(nxt) >= 56:
        return False
    if re.search(r"(?i)^(?:inoltre|episod|riferisce|da\s+circa|cervicalg|fastidio|mal\s+di\s+testa)", nxt):
        return False
    return True


def smooth_continuous_prose(text: str) -> str:
    """Rende più fluido un blocco già in prosa (senza ricollassare distretti diversi)."""
    if not (text or "").strip():
        return text or ""
    if re.search(
        r"(?i)\b("
        r"rispetto\s+alla\s+seduta\s+precedente|seduta\s+precedente|"
        r"riferisce\s+ancora|miglioramento\s+parziale\s+del\s+dolore"
        r")\b",
        text,
    ):
        t = re.sub(r"\s+", " ", text.replace("\r\n", "\n").replace("\n", " ")).strip()
        t = normalizza_chiarezza_motivo(t)
        try:
            from core.clinical_text_orthography import normalize_clinical_italian_orthography

            t = normalize_clinical_italian_orthography(t)
        except Exception:
            pass
        return t.strip()
    t = re.sub(r"\s+", " ", text.replace("\r\n", "\n").replace("\n", " ")).strip()
    t = _RX_DISTRICT_TAG.sub("", t)
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    if len(parts) <= 1:
        return t
    merged: List[str] = []
    buf = ""
    for p in parts:
        p = p.rstrip(".")
        if not buf:
            buf = p
        elif _same_prosa_cluster(buf, p):
            buf = _lc_join(buf, p).rstrip(".")
        else:
            merged.append(_ensure_period(buf))
            buf = p
    if buf:
        merged.append(_ensure_period(buf))
    out = " ".join(merged)
    try:
        from core.sintomi_riferiti_narrativa import leviga_prosa_sintomi_riferiti

        out = leviga_prosa_sintomi_riferiti(out)
    except Exception:
        out = normalizza_chiarezza_motivo(out)
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        out = normalize_clinical_italian_orthography(out)
    except Exception:
        pass
    return out.strip()


def finalizza_prosa_descrizione_sintomi(
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    allow_ricompila_da_step1: bool = True,
) -> str:
    """
    Levigatura unica della prosa S (sintomi riferiti) per ogni analisi:
    depura meta/ASR, fluidità, chiarezza, ortografia, registro professionale.
    """
    s = str(testo or "").strip()
    if not s or len(s) < 6:
        return s
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters():
            return s
    except Exception:
        pass
    depth = 0
    if isinstance(step1_parsed, dict):
        depth = int(step1_parsed.get("_fin_s_depth") or 0)
        if depth >= 3:
            return s
        step1_parsed["_fin_s_depth"] = depth + 1
    try:
        return _finalizza_prosa_descrizione_sintomi_impl(
            s,
            step1_parsed=step1_parsed,
            allow_ricompila_da_step1=allow_ricompila_da_step1 and depth < 2,
        )
    finally:
        if isinstance(step1_parsed, dict):
            step1_parsed["_fin_s_depth"] = max(0, depth)


def _is_elenco_puntato_sintomi(text: str) -> bool:
    """True se ``descrizione_sintomi`` è già un elenco bullet (da preservare)."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    return all(re.match(r"^[-*•]\s+\S", ln) for ln in lines)


def _is_elenco_motivo_domini(text: str) -> bool:
    """True se lead motivo + bullet etichettati per dominio (formato canone S)."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    if re.match(r"^[-*•]\s+", lines[0]):
        return False
    bullets = [ln for ln in lines[1:] if re.match(r"^[-*•]\s+\S", ln)]
    labeled = [ln for ln in bullets if re.match(r"^[-*•]\s+[^:\n]+:\s*\S", ln)]
    return len(labeled) >= 1 and len(labeled) >= max(1, len(lines) - 2)


def _finalizza_elenco_motivo_domini(
    s: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Preserva lead + bullet: leviga lead e ogni riga senza ricompattare."""
    lines = str(s or "").splitlines()
    lead_parts: List[str] = []
    bullet_lines: List[str] = []
    for ln in lines:
        st = ln.strip()
        if not st:
            continue
        if re.match(r"^[-*•]\s+\S", st):
            bullet_lines.append(st)
        elif not bullet_lines:
            lead_parts.append(st)
        else:
            # coda non-bullet: accoda all'ultimo bullet se presente
            if bullet_lines:
                bullet_lines[-1] = bullet_lines[-1].rstrip() + " " + st
    lead = re.sub(r"\s+", " ", " ".join(lead_parts)).strip()
    if lead:
        try:
            from core.clinical_text_orthography import normalize_clinical_italian_orthography

            lead = normalize_clinical_italian_orthography(lead) or lead
        except Exception:
            pass
    bullets = _finalizza_elenco_puntato_sintomi(
        "\n".join(bullet_lines), step1_parsed=step1_parsed
    )
    if lead and bullets:
        return f"{lead}\n\n{bullets}"
    return bullets or lead


def _finalizza_elenco_puntato_sintomi(
    s: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Levigatura riga-per-riga: non ricompattare i bullet in prosa."""
    out_lines: List[str] = []
    for ln in str(s or "").splitlines():
        core = re.sub(r"^[-*•]\s*", "", ln).strip()
        if not core:
            continue
        try:
            from core.clinical_text_orthography import normalize_clinical_italian_orthography

            core = normalize_clinical_italian_orthography(core) or core
        except Exception:
            pass
        if isinstance(step1_parsed, dict):
            try:
                from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

                transcript = str(
                    step1_parsed.get("_testo_colloquio_grezzo")
                    or step1_parsed.get("_testo_colloquio_per_tipo")
                    or step1_parsed.get("testo_sorgente")
                    or ""
                )
                core = depura_lateralita_in_prosa_s(
                    core, step1_parsed, transcript=transcript
                ) or core
            except Exception:
                pass
        core = re.sub(r"\s+", " ", str(core or "").strip())
        if core:
            out_lines.append(f"- {core}")
    return "\n".join(out_lines)


def _finalizza_prosa_descrizione_sintomi_impl(
    s: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    allow_ricompila_da_step1: bool = True,
) -> str:
    # Prima di depura_prosa_s_finale: quella ricompone le frasi e distrugge i bullet
    if _is_elenco_motivo_domini(s):
        return _finalizza_elenco_motivo_domini(s, step1_parsed=step1_parsed)
    if _is_elenco_puntato_sintomi(s):
        if isinstance(step1_parsed, dict):
            try:
                from core.sintomi_riferiti_narrativa import (
                    depura_asr_prosa_sintomi,
                    prosa_contiene_junk_asr,
                )

                if prosa_contiene_junk_asr(s) and allow_ricompila_da_step1:
                    from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

                    step1_parsed["_fin_s_ricompila_guard"] = True
                    try:
                        ricomp = compila_descrizione_sintomi_da_step1(
                            step1_parsed, finalize=False
                        )
                    finally:
                        step1_parsed.pop("_fin_s_ricompila_guard", None)
                    if ricomp and (
                        _is_elenco_puntato_sintomi(ricomp) or _is_elenco_motivo_domini(ricomp)
                    ):
                        s = ricomp
                    elif ricomp and len(ricomp) > 24 and not prosa_contiene_junk_asr(ricomp):
                        s = ricomp
                    else:
                        s = depura_asr_prosa_sintomi(s) or s
            except Exception:
                pass
        if _is_elenco_motivo_domini(s):
            return _finalizza_elenco_motivo_domini(s, step1_parsed=step1_parsed)
        return _finalizza_elenco_puntato_sintomi(s, step1_parsed=step1_parsed)

    try:
        from core.narrazione_evolutiva_seduta import depura_prosa_s_finale

        s = depura_prosa_s_finale(s)
    except Exception:
        pass
    if not s:
        return ""
    if _is_elenco_motivo_domini(s):
        return _finalizza_elenco_motivo_domini(s, step1_parsed=step1_parsed)
    if _is_elenco_puntato_sintomi(s):
        return _finalizza_elenco_puntato_sintomi(s, step1_parsed=step1_parsed)

    s = polish_subjective_field("descrizione_sintomi", s)
    s = normalizza_chiarezza_motivo(s) or s
    try:
        from core.soap_extract_quality import ripara_prosa_motivo_s

        _tr_fin = ""
        if isinstance(step1_parsed, dict):
            _tr_fin = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("_testo_colloquio_per_tipo")
                or step1_parsed.get("testo_sorgente")
                or ""
            )
        s = ripara_prosa_motivo_s(s, transcript=_tr_fin) or s
    except Exception:
        pass
    if isinstance(step1_parsed, dict):
        try:
            from core.sintomi_riferiti_narrativa import (
                depura_asr_prosa_sintomi,
                prosa_contiene_junk_asr,
            )

            if prosa_contiene_junk_asr(s):
                if allow_ricompila_da_step1:
                    from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

                    step1_parsed["_fin_s_ricompila_guard"] = True
                    try:
                        ricomp = compila_descrizione_sintomi_da_step1(
                            step1_parsed, finalize=False
                        )
                    finally:
                        step1_parsed.pop("_fin_s_ricompila_guard", None)
                    if ricomp and len(ricomp) > 24 and not prosa_contiene_junk_asr(ricomp):
                        s = ricomp
                    elif ricomp and len(ricomp) > 24:
                        s = depura_asr_prosa_sintomi(ricomp) or s
                else:
                    dep = depura_asr_prosa_sintomi(s)
                    if dep.strip():
                        s = dep
        except Exception:
            pass
    if _is_elenco_puntato_sintomi(s):
        return _finalizza_elenco_puntato_sintomi(s, step1_parsed=step1_parsed)
    try:
        from core.sintomi_riferiti_narrativa import leviga_prosa_sintomi_riferiti

        s = leviga_prosa_sintomi_riferiti(s)
    except Exception:
        s = smooth_continuous_prose(s)
    try:
        from core.sintomi_riferiti_evolutiva import _applica_linguaggio_professionale_s

        s = _applica_linguaggio_professionale_s(s)
    except Exception:
        pass
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        s = normalize_clinical_italian_orthography(s)
    except Exception:
        pass
    if isinstance(step1_parsed, dict):
        try:
            from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

            transcript = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("_testo_colloquio_per_tipo")
                or step1_parsed.get("testo_sorgente")
                or ""
            )
            s = depura_lateralita_in_prosa_s(s, step1_parsed, transcript=transcript)
        except Exception:
            pass
    s = apri_prosa_voce_paziente(s)
    try:
        from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

        s = normalizza_prosa_s_motivo_vs_followup(s)
    except Exception:
        pass
    try:
        from core.sintassi_clinica_italiana import normalizza_sintassi_descrizione_sintomi

        s = normalizza_sintassi_descrizione_sintomi(
            s,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        )
    except Exception:
        pass
    return s.strip()


_RX_ANAM_SUB = re.compile(
    r"(?is)^anamnesi\s*:\s*(.*?)(?=^\s*sintomi\s+riferiti\s*:|\Z)", re.M
)
_RX_SINTOMI_START = re.compile(r"(?is)^\s*sintomi\s+riferiti\s*:")
_RX_FARMACI_LINE = re.compile(
    r"(?i)\b(farmaci\s+cronici|statine|cardioaspirina|metformina|ozempic|jardiance|"
    r"diabete|psa\s+elevato|ipertensione|colesterolo|terapia\s+(?:con|anti)|coronarografia)\b"
)
_RX_ESAMI_LINE = re.compile(
    r"(?i)\b(rmn|tac\b|\brx\b|emocromo|ecodoppler|fattore\s+reumatoide|esami\s+ematic)\b"
)


def _extract_anamnesi_body_from_narrativa(narrativa: str) -> str:
    """Blocco «Anamnesi:» della sezione ANAMNESI Step 1 (prima di Sintomi riferiti)."""
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        sections = split_sezioni_trascrizione(narrativa or "")
        anam = (sections.get("ANAMNESI") or "").strip()
    except Exception:
        anam = (narrativa or "").strip()
    if not anam:
        return ""
    m = _RX_ANAM_SUB.search(anam)
    if m:
        return m.group(1).strip()
    parts = _RX_SINTOMI_START.split(anam, maxsplit=1)
    return parts[0].strip()


def _lines_from_anamnesi_blob(blob: str) -> List[str]:
    lines: List[str] = []
    for raw in (blob or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^[-*•]\s*(.+)$", line)
        if m:
            lines.append(m.group(1).strip())
            continue
        for pezzo in re.split(r"(?<=[.!?])\s+-\s+", line):
            p = pezzo.strip().lstrip("-").strip()
            if len(p) > 10:
                lines.append(p)
    return lines


def _is_farmaci_or_esami_line(line: str) -> bool:
    s = line or ""
    return bool(_RX_FARMACI_LINE.search(s) or _RX_ESAMI_LINE.search(s))


# Àncore temporali esplicite: se presenti, NON va inventata una cornice tipo
# «In età giovanile ha riportato …» (sarebbe ridondante o clinicamente falsa).
_RX_TEMPORAL_ANCHOR = re.compile(
    r"(?i)\b("
    r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre|"
    r"infanzia|adolescenz\w*|giovent[uù]|et[aà]\s+minor\w*|minoren\w*|et[aà]\s+adult\w*|"
    r"da\s+bambin[oa]|da\s+ragazz[oa]|da\s+giovane|"
    r"all['\u2019]?\s*et[aà]\s+di\s+\d+|a\s+\d+\s+anni|circa\s+\d+\s+anni|"
    r"\d+\s+anni\s+fa|nel\s+\d{4}"
    r")\b"
)
# Etichetta inline «Parola: » che segnala una struttura già datata/sezionata.
_RX_INLINE_LABEL = re.compile(r"(?:^|[\.\)]\s)[A-Za-zÀ-Ù][^:.\n]{1,40}:\s")


def _bucket_traumi_ha_ancora_temporale(lines: List[str], merged: str) -> bool:
    if any(_RX_TEMPORAL_ANCHOR.search(str(x or "")) for x in lines or []):
        return True
    return bool(_RX_INLINE_LABEL.search(merged or ""))


def compose_anamnesi_paragraphs(lines: List[str]) -> str:
    """Bullet/frasi sparse → paragrafi cronologici (racconto anamnestico)."""
    try:
        from core.storia_clinica_format import _bucket_anamnesi
    except Exception:

        def _bucket_anamnesi(x: str) -> int:
            s = (x or "").lower()
            if re.search(r"(?i)\b(incidente|commozion|17\s+anni|minoren)", s):
                return 1
            if re.search(r"(?i)\b(coxartros|protesi|anca|gomito|frattura)", s):
                return 2
            return 4

    buckets: dict[int, List[str]] = {0: [], 1: [], 2: [], 3: [], 4: []}
    for raw in lines or []:
        s = _clean_clause(raw)
        if not s or _is_farmaci_or_esami_line(s):
            continue
        buckets[_bucket_anamnesi(s)].append(s)

    parts: List[str] = []
    if buckets[1]:
        tail = _merge_clauses(buckets[1]).rstrip(".")
        if _bucket_traumi_ha_ancora_temporale(buckets[1], tail):
            # Gli eventi hanno già una collocazione temporale propria: presenta la
            # frase così com'è, senza anteporre una cornice inventata.
            sent = (tail[0].upper() + tail[1:]) if tail else tail
            parts.append(_ensure_period(sent))
        else:
            if tail and tail[0].isupper():
                tail = tail[0].lower() + tail[1:]
            parts.append(f"In età giovanile ha riportato {tail}.")
    if buckets[2]:
        parts.append(
            "Per il profilo osteo-articolare e traumatologico dell'età adulta: "
            + _merge_clauses(buckets[2]).rstrip(".")
            + "."
        )
    if buckets[3]:
        parts.append(_merge_clauses(buckets[3]))
    if buckets[4]:
        parts.append(_merge_clauses(buckets[4]))
    if buckets[0]:
        lead = _merge_clauses(buckets[0])
        if lead and parts:
            parts[0] = f"{lead.rstrip('.')}. {parts[0][0].lower()}{parts[0][1:]}" if len(parts[0]) > 1 else f"{lead}. {parts[0]}"
        elif lead:
            parts.insert(0, lead)
    text = "\n\n".join(p for p in parts if p.strip())
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        return normalize_clinical_italian_orthography(text)
    except Exception:
        return text.strip()


def build_anamnesi_storia_from_narrativa(narrativa: str) -> str:
    """
    Ricostruisce anamnesi remota come racconto (fonte: narrativa Step 1 / colloquio),
    non come elenco spezzettato dall'estratto post-sanitize.
    """
    try:
        from core.copia_anamnesi_normalize import parse_copia_anamnesi_section
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        anam_sec = (split_sezioni_trascrizione(narrativa or "").get("ANAMNESI") or "").strip()
        parsed = parse_copia_anamnesi_section(anam_sec)
        lines = list(parsed.get("anamnesi_remota") or [])
        if lines:
            return compose_anamnesi_paragraphs(lines)
        # Sezione ANAMNESI con solo comorbidità/sintomi: non ricostruire baseline dal blob intero.
        if anam_sec and (
            parsed.get("comorbidita") or str(parsed.get("sintomi_riferiti") or "").strip()
        ):
            return ""
    except Exception:
        pass
    body = _extract_anamnesi_body_from_narrativa(narrativa)
    if not body:
        return ""
    lines = _lines_from_anamnesi_blob(body)
    if len(lines) >= 1:
        return compose_anamnesi_paragraphs(lines)
    return smooth_continuous_prose(body)


def compose_iter_prose(lines: List[str], *, motivo_blob: str = "") -> str:
    """Iter del problema in prosa breve (non elenco telegrafico)."""
    try:
        from core.storia_clinica_format import _filter_iter_vs_motivo

        kept = _filter_iter_vs_motivo(
            [_clean_clause(x) for x in (lines or []) if _clean_clause(x)],
            motivo_blob,
        )
    except Exception:
        kept = [_clean_clause(x) for x in (lines or []) if _clean_clause(x)]
    if not kept:
        return ""
    if len(kept) == 1:
        return _ensure_period(kept[0])
    return _merge_clauses(kept)


def polish_subjective_field(key: str, text: str) -> str:
    """PDF/UI: bullet list → solo ortografia; motivo/sintomi → leviga la prosa."""
    if not (text or "").strip():
        return text or ""
    if key in ("fattori_aggravanti", "fattori_allevianti"):
        try:
            from core.soap_extract_quality import scrub_fattori_modulanti_text

            text = scrub_fattori_modulanti_text(text)
        except Exception:
            pass
    bulletish = text.count("\n-") >= 2 or text.count("\n•") >= 2
    if key == "descrizione_sintomi" and not bulletish:
        try:
            from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

            return finalizza_prosa_descrizione_sintomi(
                text,
                allow_ricompila_da_step1=False,
            )
        except Exception:
            pass
        try:
            from core.soap_step1_invariants import scrub_descrizione_sintomi_field

            text = scrub_descrizione_sintomi_field(text)
        except Exception:
            pass
        return smooth_continuous_prose(text)
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        return normalize_clinical_italian_orthography(text)
    except Exception:
        return text
