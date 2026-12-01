# -*- coding: utf-8 -*-
"""Compila S/O/A/P dalla narrativa Step 1 (titoli ### …) senza rigenerare tutta la SOAP via LLM."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import _as_clean_list, _dedupe_string_list_loose
from core.step1_iter_evolutivo import anonymize_itinerary_outcome, is_evolutivo_line
from core.step1_storia_filter import _RX_PIANO_HINT

_RX_SECTION = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)

# Righe che descrivono percorsi esterni: qui i luoghi sono ridondanti per «sintomi» e
# aumentano rischio di re-identificazione su export de-identificati.
_RX_VISIT_ITINERARY_HINT = re.compile(
    r"(?is)"
    r"\bvisita\s+(?:da|dal|presso)\b|"
    r"\bconsulto\s+(?:da|con|presso)\b|"
    r"\btrattamento\s+(?:da|presso|recente|a)\b|"
    r"\bdopo\s+trattamento\b|"
    r"\bmigliorat\w+\s+dopo\s+trattamento\b|"
    r"\bambulatorio\s+(?:di|presso)\b|"
    r"\b(?:seguito|inviat\w*|indirizzat\w*|rivolto)\s+(?:da|a)\b|"
    r"\b(?:osteopat|fisioterapist|specialist|neurochirurg|dentist)\w*\s+[^.\n]{0,90}?\b(?:a|ad|presso)\s+[A-ZÀ-Ú]|"
    r"\bcollega\b[^.\n]{0,90}?\b(?:a|ad)\s+[A-ZÀ-Ú]|"
    r"\beseguit\w*\s+(?:a|presso)\s+[A-ZÀ-Ú]"
)

_RX_TAIL_PLACE = re.compile(
    r"(?i)\s+(?:a|ad|presso)\s+([A-ZÀ-Ú][a-zàèéìòù]+(?:\s+[A-ZÀ-Ú][a-zàèéìòù]+)?)\b"
)

_RX_PROVINCIA_DI = re.compile(
    r"(?i)\s+in\s+provincia\s+di\s+([A-ZÀ-Ú][a-zàèéìòù]+(?:\s+[A-ZÀ-Ú][a-zàèéìòù]+)?)\b"
)


_RX_PROTECTED_MOBILITY = re.compile(
    r"(?i)\b(?:"
    r"dall['']?(?:auto|macchina)|dalla\s+macchina|"
    r"a\s+scendere|a\s+salire|a\s+entrare|a\s+uscire|"
    r"come\s+passeggero"
    r")\b"
)

_RX_SCRUB_BROKEN_DALL = re.compile(r"\(altro centro\)\s*['']?(?=auto\b)", re.I)


def _scrub_visit_sentence(sentence: str) -> str:
    """Scrub luoghi solo su frasi con segnali di itinerario di cura."""
    line = sentence
    if not _RX_VISIT_ITINERARY_HINT.search(line):
        return line
    if _RX_PROTECTED_MOBILITY.search(line) and not re.search(
        r"(?i)\b(?:trattamento|visita|sedut\w+|osteopat|fisioterapist)\w*\s+(?:a|ad|presso)\s+[A-ZÀ-Ú]",
        line,
    ):
        return line
    line = _RX_PROVINCIA_DI.sub(" (area geografica omessa)", line)
    guard = 0
    while guard < 12:
        guard += 1
        m = _RX_TAIL_PLACE.search(line)
        if not m:
            break
        place = (m.group(1) or "").strip().lower()
        if place in {"casa", "domicilio", "letto", "scendere", "salire", "auto", "macchina"}:
            break
        if _RX_PROTECTED_MOBILITY.search(line[m.start() : m.end() + 20]):
            break
        line = line[: m.start()] + " (altro centro)" + line[m.end() :]
    return line


def scrub_visit_geolocation_it(text: str) -> str:
    """
    Riduce nomi di luogo legati a percorsi di cura esterni → «(altro centro)» / provincia omessa.
    Non tocca righe senza segnali di itinerario (evita falsi positivi su «RMN a ginocchio», ecc.).
    """
    if not (text or "").strip():
        return text
    out: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if _RX_VISIT_ITINERARY_HINT.search(line):
            parts = re.split(r"(?<=[.;])\s+", line)
            if len(parts) > 1:
                line = " ".join(_scrub_visit_sentence(p) for p in parts)
            else:
                line = _scrub_visit_sentence(line)
        out.append(line)
    return "\n".join(out)


def _normalize_exam_bullet_line(core: str) -> str:
    c = (core or "").strip()
    c = re.sub(r"(?i)^(esecuzione\s+di|effettuat\w+\s+|richiesta\s+di)\s+", "", c)
    c = re.sub(r"(?i)^visita\s+(?:per|finalizzata\s+a)\s+", "", c)
    return c.strip()


def _compress_iter_anonymous_chart(text: str) -> str:
    """
    Cartella clinica: priorità a sintomatologia/evoluzione e accertamenti essenziali.
    Figure professionali / sedute / «visita da …» → sintesi clinica breve (senza logistiche).
    """
    if not (text or "").strip():
        return text
    cores: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        core = re.sub(r"^[-*•]\s*", "", line).strip()
        if core:
            cores.append(core)

    rx_drop_starts = re.compile(
        r"(?is)^(?:"
        r"visita\s+(?:da|dal|presso)|"
        r"consulto\s+(?:con|da|presso)|"
        r"trattamento\s+(?:recente\s+)?(?:da|presso)|"
        r"indicazione\s+a\s+(?:una\s+)?visita\b|"
        r"invio\s+(?:a|in)\s+(?:reumatolog|specialist)|"
        r"iter\s+(?:ortopedic|terapeutic)\w*"
        r")\b"
    )
    rx_prof_contact = re.compile(
        r"(?i)\b(osteopat|fisioterapist|neurochirurg|dentist|reumatolog|fisiatr)\w*\b",
    )
    rx_visit_word = re.compile(r"(?i)\bvisita\b")
    rx_infiltra = re.compile(r"(?i)\binfiltraz\w*\b")

    ex_rx = re.compile(
        r"(?i)\b(?:tac\b|risonanza\b|\brm\b|rmn\b|radiograf|\brx\b|scopia\b|"
        r"emocromo|\bpcr\b|uricem|fattore\s+reumat|ecografia\b|ecodoppler\b|"
        r"coronarograf|esami\s+(?:del\s+)?sangue|analisi\s+reumat)\w*",
    )
    sym_rx = re.compile(
        r"(?i)\b(?:peggioramento|miglioramento|beneficio|progressiv|insorganza|"
        r"stabilizz|meglio\s+dell|seduta\s+precedent|personal\s+trainer|"
        r"presente\s+da|limitazione\s+(?:del\s+|dei\s+|della\s+)?moviment)\w*\b",
    )

    therapeutic_hits = 0
    outcome_variance = False
    exams_out: list[str] = []
    evolutivo_lines: list[str] = []
    symptom_lines: list[str] = []
    misc: list[str] = []
    seen: set[str] = set()

    def _tag(s: str) -> str:
        return re.sub(r"\s+", " ", s.lower())[:140]

    def _stash_evolutivo(line: str) -> None:
        clean = anonymize_itinerary_outcome(line)
        if not clean or len(clean) < 10:
            return
        t2 = _tag(clean)
        if t2 in seen:
            return
        seen.add(t2)
        evolutivo_lines.append(clean)

    for core in cores:
        low = core.lower()
        tag = _tag(core)

        if is_evolutivo_line(core):
            _stash_evolutivo(core)
            if re.search(r"(?i)beneficio|peggior|miglior|non\s+convincent", core):
                outcome_variance = True
            continue

        if rx_drop_starts.match(core):
            therapeutic_hits += 1
            if re.search(r"(?i)beneficio|peggior|miglior|non\s+convincent", core):
                outcome_variance = True
                _stash_evolutivo(core)
            continue

        if re.match(r"(?i)^consulto\s+", core) and rx_prof_contact.search(core):
            therapeutic_hits += 1
            if re.search(r"(?i)beneficio|peggior|miglior|non\s+convincent", core):
                outcome_variance = True
                _stash_evolutivo(core)
            continue

        if rx_visit_word.search(core) and rx_prof_contact.search(core):
            therapeutic_hits += 1
            if re.search(r"(?i)beneficio|peggior|miglior|non\s+convincent", core):
                outcome_variance = True
                _stash_evolutivo(core)
            continue

        if rx_prof_contact.search(core) and re.search(
            r"(?i)\b(?:da|presso|consul|trattament|contatt)\w*\b", core
        ):
            therapeutic_hits += 1
            if re.search(r"(?i)beneficio|peggior|miglior|non\s+convincent", core):
                outcome_variance = True
                _stash_evolutivo(core)
            continue

        if rx_infiltra.search(core) and not sym_rx.search(core):
            therapeutic_hits += 1
            continue

        if ex_rx.search(core):
            short = _normalize_exam_bullet_line(core)
            t2 = _tag(short)
            if t2 not in seen:
                seen.add(t2)
                exams_out.append(short)
            continue

        if sym_rx.search(core) and not rx_prof_contact.search(core):
            if tag not in seen:
                seen.add(tag)
                symptom_lines.append(core)
            continue

        if tag not in seen:
            seen.add(tag)
            misc.append(core)

    out: list[str] = []
    for x in evolutivo_lines[:10]:
        out.append(f"- {x}")
    for x in symptom_lines[:8]:
        out.append(f"- {x}")
    for x in exams_out[:14]:
        out.append(f"- {x}")
    if therapeutic_hits and not evolutivo_lines:
        out.append(
            "- Percorsi specialistici e strumentali documentati: osteopatia, fisioterapia, "
            "consulenze ortopediche/specialistiche, trattamenti infiltrativi, "
            "accertamenti per immagine e di laboratorio."
        )
    if outcome_variance and not evolutivo_lines:
        out.append(
            "- Variabilità di risposta sintomatologica ai trattamenti documentati in anamnesi."
        )
    for x in misc[:6]:
        out.append(f"- {x}")
    return "\n".join(out)


def _build_iter_body_preserving_evolutivo(iter_body: str) -> str:
    """
    Mantiene in cima le righe evolutive (beneficio, seduta precedente, stabilizzazione)
    prima della compressione anonima del resto.
    """
    if not (iter_body or "").strip():
        return iter_body
    evolutivo: list[str] = []
    rest: list[str] = []
    for raw in iter_body.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        core = re.sub(r"^[-*•]\s*", "", line).strip()
        if not core:
            continue
        if _RX_PIANO_HINT.search(core):
            rest.append(core)
            continue
        if is_evolutivo_line(core) or re.search(
            r"(?i)\b(sensazione\s+positiva|miglioramento\s+del\s+sonno|necessit[aà]\s+di\s+stabilizz)\b",
            core,
        ):
            evolutivo.append(core)
        else:
            rest.append(core)
    compressed = _compress_iter_anonymous_chart(
        "\n".join(f"- {x}" for x in rest) if rest else ""
    )
    out_lines: list[str] = []
    seen: set[str] = set()
    for x in evolutivo:
        key = re.sub(r"\s+", " ", x.lower())[:140]
        if key in seen:
            continue
        seen.add(key)
        out_lines.append(f"- {x}")
    if compressed.strip():
        for raw in compressed.split("\n"):
            ln = raw.strip()
            if ln and ln not in out_lines:
                out_lines.append(ln)
    return "\n".join(out_lines)


def scrub_privacy_clinical_text(text: str) -> str:
    """
    Privacy referto: luoghi di cura, città in itinerari, parentesi con toponimi.
    """
    t = scrub_visit_geolocation_it(text or "")
    t = re.sub(
        r"(?i)\s*\(\s*migliorat\w+\s+dopo\s+trattamento\s+a\s+[^)]+\)",
        " (migliorata con precedente trattamento)",
        t,
    )
    t = re.sub(
        r"(?i)\bmigliorat\w+\s+dopo\s+trattamento\s+(?:a|ad|presso)\s+[^,.;\n]+",
        "migliorata con precedente trattamento",
        t,
    )
    t = re.sub(
        r"(?i)(trattamento|visita|sedut\w+)\s+(?:a|ad|presso)\s+[A-ZÀ-Ú][\wàèéìòù'`-]+(?:\s+[A-ZÀ-Ú][\wàèéìòù'`-]+)?",
        r"\1 in altro centro",
        t,
    )
    t = _RX_SCRUB_BROKEN_DALL.sub(" dall'", t)
    # Preserva a capo strutturati (blocchi storia_clinica); comprime solo spazi orizzontali.
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def _reperti_to_osservazioni_list(esame: str) -> List[str]:
    """Bullet reperti Step 1 → lista O (evita blob duplicato in segni_clinici)."""
    lines: List[str] = []
    for raw in (esame or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        core = re.sub(r"^[-*•]\s*", "", line).strip()
        if core:
            lines.append(core)
    return _dedupe_string_list_loose(lines, max_items=20)


def _problemi_clinici_da_step1_cmr(step1_parsed: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(step1_parsed, dict):
        return []
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return []
    out: List[Dict[str, Any]] = []
    for i, hypo in enumerate(_as_clean_list(cmr.get("ipotesi_o_filoni_da_verificare"))[:6], 1):
        out.append(
            {
                "problema_n": i,
                "descrizione": hypo,
                "tipo": "attuale",
                "stato_evolutivo": "non_valutabile",
            }
        )
    timeline = _as_clean_list(cmr.get("timeline_clinica"))
    for t in timeline[:2]:
        if re.search(r"(?i)\b(remoto|anni\s+fa|cronico|pregress|sinusite|condrite)\b", t):
            out.append(
                {
                    "problema_n": len(out) + 1,
                    "descrizione": t[:480],
                    "tipo": "pregresso",
                    "stato_evolutivo": "stabile",
                }
            )
    for j, p in enumerate(out, 1):
        p["problema_n"] = j
    return out[:8]


_SINTOMI_MERGE_STOP = frozenset(
    {
        "riferisce", "inoltre", "anche", "della", "delle", "degli", "nella", "nelle",
        "sulla", "sullo", "dopo", "durante", "circa", "quasi", "molto", "poco", "parte",
        "zona", "lato", "destro", "destra", "sinistro", "sinistra", "con", "senza", "per",
        "una", "uno", "gli", "del", "dei", "che", "non", "valutato", "riferito", "riferita",
        "paziente", "episodio", "frequenza",
    }
)
_SINTOMI_MERGE_TOK = re.compile(r"[a-zàèéìòùáA-Z]{4,}")


def _sintomi_merge_tokens(text: str) -> set:
    return {
        t.lower()
        for t in _SINTOMI_MERGE_TOK.findall(text or "")
        if t.lower() not in _SINTOMI_MERGE_STOP
    }


def _merge_sintomi_narrativa_e_struttura(
    narrativa: str, struttura_lines: Optional[List[Any]]
) -> str:
    """
    Unisce la prosa «Sintomi riferiti» con i sintomi attuali strutturati dell'estratto.

    Evita che una narrativa incompleta (es. priva del motivo di consulto principale)
    scarti i sintomi presenti nell'estratto: ogni riga strutturata non già coperta dalla
    narrativa (overlap di token < 60%) viene riportata in coda. Generale e idempotente.
    """
    narr = (narrativa or "").strip()
    lines = [str(x).strip() for x in (struttura_lines or []) if str(x).strip()]
    if not lines:
        return narr
    if not narr:
        return _bullet_list_to_text(lines)
    narr_tok = _sintomi_merge_tokens(narr)
    mancanti: List[str] = []
    for ln in lines:
        tok = _sintomi_merge_tokens(ln)
        if not tok:
            continue
        if len(tok & narr_tok) / len(tok) >= 0.6:
            continue
        mancanti.append(ln)
    if not mancanti:
        return narr
    coda = " ".join(
        s if s.endswith((".", "!", "?")) else s + "." for s in mancanti
    )
    sep = " " if narr.endswith((".", "!", "?")) else ". "
    return f"{narr}{sep}{coda}".strip()


def _merge_righe_narrativa_e_estratto(
    righe_narrativa: Optional[List[Any]],
    righe_estratto: Any,
    *,
    max_items: int = 35,
) -> List[str]:
    """
    Unione righe sezione Copia/narrativa + array estratto_strutturato.

    La narrativa mantiene la priorità (wording operatore), ma le voci presenti
    solo nell'array (overlap token < 60%) vengono accodate: evita che una
    sezione Copia incompleta faccia perdere comorbidità/esami reali dello Step 1.
    """
    base = [str(x).strip() for x in (righe_narrativa or []) if str(x).strip()]
    extra = _as_clean_list(righe_estratto)
    if not base:
        return _dedupe_string_list_loose(extra, max_items=max_items)
    if extra:
        base_tok = _sintomi_merge_tokens("\n".join(base))
        for ln in extra:
            tok = _sintomi_merge_tokens(ln)
            if not tok:
                continue
            if len(tok & base_tok) / len(tok) >= 0.6:
                continue
            base.append(ln)
            base_tok |= tok
    return _dedupe_string_list_loose(base, max_items=max_items)


def _fattori_da_step1_estratto(step1_parsed: Optional[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """Fattori aggravanti/allevianti S: array first-class Step 1 + euristiche di sicurezza."""
    try:
        from core.fattori_modulanti_estrazione import estrai_fattori_modulanti

        return estrai_fattori_modulanti(step1_parsed)
    except Exception:
        return [], []


_STORIA_SECTION_ITER = "Altri Sintomi"
_STORIA_SECTION_RECENTE_EVOLUTIVA = "Altri Sintomi"
_STORIA_SECTION_ITER_LEGACY = "Accertamenti e percorsi pregressi"
_STORIA_SECTION_RECENTE_LEGACY = (
    "Storia recente del problema attuale / iter già svolto"
)


def _titolo_sezione_iter_storia(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    compila_mode: str = "default",
) -> str:
    """Sezione S per sintomi associati + iter clinico (label unica «Altri Sintomi»)."""
    del step1_parsed, compila_mode
    return _STORIA_SECTION_ITER


def _iter_body_already_compressed(body: str) -> bool:
    """Evita ricompressione se il blocco è già nella forma sintetica (nuova o legacy)."""
    b = body or ""
    return (
        "Percorsi specialistici e strumentali documentati:" in b
        or "Percorsi pregressi (anonimizzati):" in b
    )


def migrate_storia_clinica_ui_labels(storia: str) -> str:
    """
    Allinea etichette legacy a wording clinico (niente «anonim*» / «baseline estratta» in cartella).
    Idempotente su testo già aggiornato.
    """
    s = (storia or "").strip()
    if not s:
        return ""
    s = s.replace(
        "### Accertamenti e sintesi anonima percorsi",
        f"### {_STORIA_SECTION_ITER}",
    )
    s = s.replace(
        "Percorsi pregressi (anonimizzati):",
        "Percorsi specialistici e strumentali documentati:",
    )
    s = s.replace(
        "Anamnesi patologica remota / baseline estratta:",
        "### Antecedenti patologici\n",
    )
    s = s.replace(
        "Accertamenti e sintesi anonima percorsi:",
        f"### {_STORIA_SECTION_ITER}\n",
    )
    # Legacy → Altri Sintomi
    for old in (
        _STORIA_SECTION_RECENTE_LEGACY,
        _STORIA_SECTION_ITER_LEGACY,
        "Storia recente del problema / iter già svolto",
    ):
        s = re.sub(
            rf"(?im)^(?:###\s*)?{re.escape(old)}\s*:?\s*$",
            f"### {_STORIA_SECTION_ITER}",
            s,
        )
        s = s.replace(f"{old}:", f"{_STORIA_SECTION_ITER}:")
        s = s.replace(f"### {old}", f"### {_STORIA_SECTION_ITER}")
    s = re.sub(r"(?m)^###\s+###\s+", "### ", s)
    return s


def strip_iter_prosa_from_descrizione_sintomi(text: str) -> str:
    """
    Toglie dalla descrizione sintomi la prosa «iter/visite» spesso incollata al motivo
    (tipico output Gemini prima del merge Step 1).
    """
    s = (text or "").strip()
    if not s:
        return s
    for pat in (
        r"(?is)\s+(?:\*\*)?Iter\s+terapeutico\s+pregresso\b",
        r"(?is)\s+(?:\*\*)?Iter\s+recente\s+del\s+problema\s+attuale\b",
    ):
        m = re.search(pat, s)
        if m is not None and m.start() >= 20:
            s = s[: m.start()].rstrip(" ,.;").strip()
    return s


def compress_storia_iter_section_markdown(storia: str) -> str:
    """Sostituisce il corpo sotto l'intestazione iter legacy/nuova con versione compressa."""
    if not (storia or "").strip():
        return storia
    pat = re.compile(
        r"(?ims)^###\s+(?:Iter\s+sul\s+problema\s+attuale|"
        r"Accertamenti\s+e\s+sintesi\s+anonima\s+percorsi|"
        r"Accertamenti\s+e\s+percorsi\s+pregressi)\s*\n(.*?)(?=^###\s|\Z)",
    )

    def repl(m):
        body = (m.group(1) or "").strip()
        if _iter_body_already_compressed(body):
            return f"### {_STORIA_SECTION_ITER}\n" + migrate_storia_clinica_ui_labels(body) + (
                "\n" if body else ""
            )
        comp = _compress_iter_anonymous_chart(body)
        return f"### {_STORIA_SECTION_ITER}\n" + comp + ("\n" if comp else "")

    new_s, n = pat.subn(repl, storia, count=1)
    return migrate_storia_clinica_ui_labels(new_s if n else storia)


def _scrub_terapeutic_jargon_inline(t: str) -> str:
    if not (t or "").strip():
        return t
    s = t
    s = re.sub(r"(?i)\bterapie\s+conservative\b", "follow-up clinico documentato", s)
    s = re.sub(r"(?i)\bpercorsi\s+conservativi\b", "percorsi di cura (non dettagliati)", s)
    s = re.sub(r"(?i)\bsedute\s+terapeutiche\b", "sedute di controllo", s)
    s = re.sub(
        r"(?is)\(\s*accertamenti\s*,\s*terapie\s+conservative\s*\)",
        "(accertamenti clinici documentati)",
        s,
    )
    s = re.sub(r"(?i),\s*terapie\s+conservative\b", ", follow-up clinico documentato", s)
    return s


def _strip_documentazione_enumeration_from_prosa_chunk(chunk: str) -> str:
    """Toglie dalla prosa anamnestica le frasi-tipo elenco esami (non cartella-friendly)."""
    if not (chunk or "").strip():
        return chunk
    orig = chunk.strip()
    t = orig
    pats = [
        r"\s*\bUltimi\s+accertamenti\s+strumentali\b[^.!?]*[.!?]",
        r"\s*\baccertamenti\s+strumentali\s+(?:includono|citate|riferite|citati|complessivi)\b[^.!?]*[.!?]",
        r"\s*\bGli\s+ultimi\s+accertamenti\b[^.!?]*[.!?]",
        r"\s*\bUltimi\s+accertamenti\b[^.!?]*[.!?]",
        r"\s*\baccertamenti\s+(?:strumentali|di\s+laboratorio)\s+(?:recenti|effettuati|citate)\b[^.!?]*[.!?]",
    ]
    removed_chars = 0
    for p in pats:
        nu = re.sub(p, " ", t, flags=re.IGNORECASE | re.DOTALL)
        if nu != t:
            removed_chars += max(0, len(t) - len(nu))
            t = nu
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if removed_chars > 35:
        base = t.rstrip(" ;.")
        if base and base[-1] not in ".!?":
            base += "."
        t = (
            base
            + " Documentazione strumentale/laboratoriale citata nel colloquio "
            "(elenco sintetico non ripetuto in questa sintesi)."
        )
    return _scrub_terapeutic_jargon_inline(t)


def _normalize_freeform_storia_for_cartella(storia: str) -> str:
    """Cartella clinica: evita che RX/TAC/RM/emocromo finiscano nel paragrafo «anamnesi»."""
    if not (storia or "").strip():
        return storia
    if "###" not in storia:
        return _strip_documentazione_enumeration_from_prosa_chunk(storia)
    out: list[str] = []
    for block in re.split(r"(?m)(?=^###\s)", storia):
        if not block.strip():
            continue
        hdr = block.split("\n", 1)[0].strip().lower()
        if hdr.startswith("### esami citati") or hdr.startswith("### comorbid"):
            out.append(block.rstrip())
            continue
        if re.search(r"(?m)^\s*-\s+", block):
            out.append(block.rstrip())
            continue
        body = block
        out.append(_strip_documentazione_enumeration_from_prosa_chunk(body).rstrip())
    return "\n\n".join(out).strip()


def normalize_assessment_cartella(soap: Dict[str, Any]) -> None:
    """Ripulisce timeline / osservazioni A da jargon terapeutico non necessario in cartella."""
    if not isinstance(soap, dict):
        return
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return

    def scrub(val: Any) -> Any:
        if isinstance(val, str):
            return _scrub_terapeutic_jargon_inline(val.strip()) if val.strip() else val
        if isinstance(val, list):
            return [scrub(x) if isinstance(x, str) else x for x in val]
        return val

    for key in ("osservazioni_generiche", "osservazioni_specifiche"):
        if key in ass:
            ass[key] = scrub(ass.get(key))


def scrub_subjective_visit_geolocation(soap: Dict[str, Any]) -> None:
    """Applica scrub luoghi sul soggettivo (dict o JSON string legacy)."""
    if not isinstance(soap, dict):
        return
    raw_sub = soap.get("subjective")
    from_json = False
    sub: Dict[str, Any]
    if isinstance(raw_sub, dict):
        sub = raw_sub
    elif isinstance(raw_sub, str):
        try:
            import json as _json

            parsed = _json.loads(raw_sub)
            if not isinstance(parsed, dict):
                return
            sub = parsed
            from_json = True
        except Exception:
            return
    else:
        return
    for key in ("descrizione_sintomi", "storia_clinica"):
        val = sub.get(key)
        if isinstance(val, str) and val.strip():
            new_val = scrub_privacy_clinical_text(val)
            if new_val != val:
                sub[key] = new_val
    ds = sub.get("descrizione_sintomi")
    if isinstance(ds, str) and ds.strip():
        ds = strip_iter_prosa_from_descrizione_sintomi(ds)
        try:
            from core.copia_anamnesi_normalize import strip_distretti_attivi_meta

            ds = strip_distretti_attivi_meta(ds)
        except Exception:
            pass
        sub["descrizione_sintomi"] = ds
    sc = sub.get("storia_clinica")
    if isinstance(sc, str) and sc.strip():
        sc = migrate_storia_clinica_ui_labels(sc)
        sc = compress_storia_iter_section_markdown(sc)
        sc = _normalize_freeform_storia_for_cartella(sc)
        sc = migrate_storia_clinica_ui_labels(sc)
        try:
            from core.copia_anamnesi_normalize import (
                dedupe_storia_vs_sintomi,
                strip_sintomi_embedded_in_storia,
            )

            ds = sub.get("descrizione_sintomi") or ""
            sc = strip_sintomi_embedded_in_storia(sc)
            sc = dedupe_storia_vs_sintomi(sc, ds)
            sc = strip_distretti_attivi_meta(sc)
        except Exception:
            pass
        try:
            from core.copia_anamnesi_normalize import normalize_storia_clinica_soap

            sc = normalize_storia_clinica_soap(sc)
        except Exception:
            pass
        sub["storia_clinica"] = sc
    if from_json:
        soap["subjective"] = sub


def _split_sections(narrativa: str) -> Dict[str, str]:
    t = (narrativa or "").replace("\r\n", "\n").strip()
    if not t:
        return {}
    ms = list(_RX_SECTION.finditer(t))
    if ms:
        out: Dict[str, str] = {}
        for i, m in enumerate(ms):
            title = (m.group(1) or "").strip()
            start = m.end()
            end = ms[i + 1].start() if i + 1 < len(ms) else len(t)
            body = t[start:end].strip()
            if title:
                out[title] = body
        return out
    # Fallback: titoli tipo «ANAMNESI:», «OBIETTIVO:», «PLAN:» (referto / test)
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        mapped = split_sezioni_trascrizione(t)
        if isinstance(mapped, dict) and any(
            str(mapped.get(k) or "").strip()
            for k in ("ANAMNESI", "OBIETTIVO", "PLAN", "VALUTAZIONE EVOLUTIVA")
        ):
            out2: Dict[str, str] = {}
            if mapped.get("ANAMNESI"):
                out2["Anamnesi patologica remota e baseline"] = str(mapped["ANAMNESI"])
                # Sintomi spesso sotto lo stesso blocco
                out2["Motivo del consulto e sintomi attuali"] = str(mapped["ANAMNESI"])
            if mapped.get("OBIETTIVO"):
                out2["Esame obiettivo (reperti)"] = str(mapped["OBIETTIVO"])
            if mapped.get("PLAN"):
                out2["Piano esplicito"] = str(mapped["PLAN"])
            if mapped.get("VALUTAZIONE EVOLUTIVA"):
                out2["Clinical Medical Reasoning"] = str(mapped["VALUTAZIONE EVOLUTIVA"])
            if out2:
                return out2
    except Exception:
        pass
    return {"__body__": t}


def _pick_section(sections: Dict[str, str], needles: Tuple[str, ...]) -> str:
    for title, body in sections.items():
        if title == "__body__":
            continue
        tl = title.lower()
        if all(n.lower() in tl for n in needles):
            return body
    return ""


def _dedupe_anamnesi_bullet_text(text: str) -> str:
    """Dedup semantico su elenco bullet anamnesi remota (F6)."""
    s = (text or "").strip()
    if not s:
        return s
    try:
        from core.anamnesi_master_core import deduplica_elenco_anamnesi_testualmente
    except Exception:
        return s
    prosa: List[str] = []
    bullets: List[str] = []
    for raw in s.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^[-*•]\s*(.+)$", line)
        if m:
            bullets.append(m.group(1).strip())
        else:
            prosa.append(line)
    if not bullets:
        return s
    ded = deduplica_elenco_anamnesi_testualmente(bullets)
    bullet_text = "\n".join(f"- {x}" for x in ded)
    if prosa:
        return "\n".join(prosa) + "\n" + bullet_text
    return bullet_text


def _dedupe_esami_iter_vs_citati(iter_body: str, esami_citati: str) -> Tuple[str, str]:
    """Rimuove da iter esami già elencati in «Esami citati» (F6)."""
    it = (iter_body or "").strip()
    ex = (esami_citati or "").strip()
    if not it or not ex:
        return iter_body, esami_citati
    esami_cores: List[str] = []
    for line in ex.replace("\r\n", "\n").split("\n"):
        raw = line.strip()
        if not raw:
            continue
        core = re.sub(r"^[-*•]\s*", "", raw).strip()
        if len(core) >= 8:
            esami_cores.append(core)
    if not esami_cores:
        return iter_body, esami_citati
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico
    except Exception:
        return iter_body, esami_citati
    kept: List[str] = []
    for line in it.replace("\r\n", "\n").split("\n"):
        raw = line.strip()
        if not raw:
            continue
        core = re.sub(r"^[-*•]\s*", "", raw).strip()
        if len(core) >= 8 and any(_simile_fatto_anamnestico(core, e) for e in esami_cores):
            continue
        kept.append(raw if raw == line else line)
    return "\n".join(kept).strip(), esami_citati


def _section_block(title: str, body: str, *, copia_style: bool = False) -> str:
    body = (body or "").strip()
    if not body:
        return ""
    if copia_style:
        return f"{title}:\n{body}"
    return f"### {title}\n{body}"


def _join_blocks(*blocks: str) -> str:
    return "\n\n".join(str(b).strip() for b in blocks if str(b or "").strip())


def _split_anamnesi_sintomi(blob: str) -> Tuple[str, str]:
    """
    Separa storia pregressa vs sintomi attuali come nello Step 1.

    Non usare «sintomi correlati» come ancora: in referti reali compare la sottovoce
    «Sintomi correlati alla masticazione» a metà/fine blocco e sposta per errore
    dolore cervicale + anamnesi remota tutta in `storia_clinica`.

    Confine preferito: titolo/incipit **Anamnesi patologica remota** (tipico dell'estratto Step 1).
    """
    blob = (blob or "").strip()
    if not blob:
        return "", ""

    rx_remota = re.compile(r"(?is)(?:^|\n)\s*Anamnesi\s+patologica\s+remota\b")
    m_rem = rx_remota.search(blob)
    if m_rem is not None and m_rem.start() > 25:
        sintomi = blob[: m_rem.start()].strip()
        storia = blob[m_rem.start() :].strip()
        if sintomi and storia:
            return storia, sintomi

    # Confine chiaro verso anamnesi remota (bullet o incipit «Riferisce una storia…»)
    rx_storia_remota = re.compile(
        r"(?is)(?:^|\n)\s*Riferisce\s+(?:una\s+)?storia\s+di\b|"
        r"(?:^|\n)\s*[-*•]\s*(?:frattur|trauma|distacco\s+epifisario|coxartrosi|intervento|protesi)\b"
    )
    m_sr = rx_storia_remota.search(blob)
    if m_sr is not None and m_sr.start() >= 12:
        sintomi = blob[: m_sr.start()].strip()
        storia = blob[m_sr.start() :].strip()
        if sintomi and storia:
            return storia, sintomi

    rx = re.compile(
        r"(?is)\b((?:il\s+|la\s+)?paziente\s+(?:riferisce|lamenta)\b|"
        r"nel\s+colloquio\s+attuale\b)",
    )
    m = rx.search(blob)
    if m and m.start() >= 40:
        return blob[: m.start()].strip(), blob[m.start() :].strip()
    if m and m.start() > 0:
        pre = blob[: m.start()].strip()
        post = blob[m.start() :].strip()
        if len(pre) >= 20:
            return pre, post
    return "", blob


def _promuovi_coda_sintomi_correlati(storia: str, sintomi: str) -> Tuple[str, str]:
    """
    Dopo lo split su «Anamnesi patologica remota», lo Step 1 spesso chiude con
    «Sintomi correlati…» / «Interventi chirurgici non ortopedici» — contenuto attuale, non pregresso.
    """
    s = (storia or "").strip()
    if not s:
        return storia, sintomi
    m = re.search(r"(?is)\n\s*Sintomi\s+correlati\b", s)
    if not m:
        return storia, sintomi
    head = s[: m.start()].strip()
    tail = s[m.start() :].strip()
    if not tail:
        return storia, sintomi
    sint_new = f"{(sintomi or '').rstrip()}\n\n{tail}".strip()
    return head, sint_new


def _normalizza_righe_bullet(testo: str) -> list[str]:
    """Espande righe dove più voci sono concatenate con « - » dopo un punto fermo."""
    righe: list[str] = []
    for raw in (testo or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        pezzi = re.split(r"(?<=[.!?])\s+-\s+", line)
        for pezzo in pezzi:
            p = pezzo.strip()
            if not p:
                continue
            if not re.match(r"^[-*•]\s", p):
                p = f"- {p.lstrip('-').strip()}"
            righe.append(p)
    return righe


def _bullet_sembr_anamnesi_remota_errata(core: str) -> bool:
    """Antecedenti/storia remota finiti per errore dentro «sintomi»."""
    low = core.lower()
    if "distacco epifisario" in low or ("epifisario" in low and "radio" in low):
        return True
    if re.search(r"\betà\s+minorenne\b", low) and re.search(
        r"\b(incidente|trauma|frattura|commozione|perdita\s+di\s+conoscenza)\b", low
    ):
        return True
    if (
        re.search(r"\btrauma\s+cranico\b", low)
        and "commozione" in low
        and "frattura nasale" in low
    ):
        return True
    return False


def _bullet_sembr_reperto_o_stile_esame(core: str) -> bool:
    """Sintesi tipo referto O finita in soggettivo (senza prima persona)."""
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        if classifica_riga_subiettiva(core) in ("piano_assessment",):
            return True
    except Exception:
        pass
    low = core.lower()
    if re.search(r"\bvalutazione\s+del\s+clinico\b", low):
        return True
    if re.search(r"(?i)\b(il\s+)?clinico\s+(ha|aveva|riferisce\s+di\s+aver)\b", core):
        if re.search(r"\b(test|manovr|mobilità|mobilita|palpaz|rigidità|rigidita)\w*\b", low):
            return True
    if re.search(
        r"(?is)^rigid[iì]t[aà]\s+diffusa\b.+\blimitazione\s+dei\s+movimenti\b.+\ba\s+livello\b",
        low,
    ):
        if not re.search(r"\b(io\s+|mi\s+|non\s+riesco|sent(?:o|ì))\b", low[:120]):
            return True
    return False


def _bullet_sembr_iter_visita_esame(core: str) -> bool:
    """Percorsi di cura, visite, imaging/esami laboratorio — non sintomo in prima persona."""
    low = core.lower()
    if _bullet_sembr_reperto_o_stile_esame(core):
        return True
    if re.search(r"\biter\s+terapeutico\b", low):
        return True
    if re.search(
        r"\b(visita\s+da|visita\s+dal|consulto\s+con|consulto\s+suggerito|"
        r"consulenza\s+da|prescrizione\s+di\s+integratori)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(trattamento\s+osteopatico|terapie\s+per\s+la\s+schiena|"
        r"fisioterapista|fisioterap|osteopat)\w*\b",
        low,
    ):
        return True
    if re.search(r"\binfiltraz\w*\b", low) and not re.search(r"\bdolore\b", low[:40]):
        return True
    if re.search(r"\b(eseguit[oa]|effettuat[oa])\b", low) and re.search(
        r"\b(risonanza\s+magnetica|\brm\b|\btac\b|radiograf|\brx\b|"
        r"emocromo|pcr\b|uricem|fattore\s+reumat)\w*\b",
        low,
    ):
        return True
    if re.search(r"\b(risonanza\s+magnetica|\brm\b|\btac\b)\b", low) and re.search(
        r"\b(recente|novembre|anno\s+precedente|ultim[oa])\b",
        low,
    ):
        return True
    return False


def _bullet_list_to_text(items: List[str]) -> str:
    lines = [f"- {x}" for x in items if str(x).strip()]
    return "\n".join(lines).strip()


def _estratto_strutturato_usabile(step1_parsed: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """
    Se Step 1 ha popolato `estratto_strutturato`, usa gli array come fonte primaria
    (evita errori di split su narrativa o titoli varianti).
    """
    if not isinstance(step1_parsed, dict):
        return None
    raw = step1_parsed.get("estratto_strutturato")
    if not isinstance(raw, dict):
        return None
    keys = (
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "evoluzione_rispetto_seduta_precedente",
        "storia_recente_problema_attuale",
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
        "reperti_obiettivi_terapista",
        "piano_esplicito",
    )
    out: Dict[str, Any] = {}
    total = 0
    for k in keys:
        lst = _dedupe_string_list_loose(raw.get(k), max_items=40)
        out[k] = lst
        total += len(lst)
    if total == 0:
        return None
    # Metadati (es. referto operatore) necessari a hygiene e motivo_sintomi.
    for mk, mv in raw.items():
        if mk.startswith("_"):
            out[mk] = mv
    return out


def _smista_prosa_iter_e_meta_da_sintomi(sintomi: str) -> Tuple[str, str]:
    """
    Separa da `descrizione_sintomi` blocchi introdotti in prosa (non solo bullet)
    quando il modello concatena iter o meta-etichette.
    """
    s = (sintomi or "").strip()
    if not s:
        return "", ""

    s = re.sub(
        r"(?is)^\s*(?:[-*•]\s*)?Dettagli\s+attuali\s+emersi\s+dall['\u2019]?estratto\s+clinico\s*:?\s*",
        "",
        s,
    ).strip()
    s = re.sub(
        r"(?is)\n\s*(?:[-*•]\s*)?Dettagli\s+attuali\s+emersi\s+dall['\u2019]?estratto\s+clinico\s*:?\s*",
        "\n",
        s,
    ).strip()

    iter_chunk = ""
    m = re.search(
        r"(?is)(?:^|\n)\s*(?:[-*•]\s*)?Iter\s+recente\s+del\s+problema\s+attuale\s*:?\s*",
        s,
    )
    if m is not None and m.start() >= 8:
        head = s[: m.start()].strip()
        tail = s[m.end() :].strip()
        if tail:
            iter_chunk = tail
            s = head

    return s.strip(), iter_chunk.strip()


def _merge_cmr_in_assessment_plan(
    assessment: Dict[str, Any],
    plan: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
) -> None:
    """Arricchisce A/P con `clinical_medical_reasoning` dello Step 1 (senza inventare terapie)."""
    if not isinstance(step1_parsed, dict):
        return
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if not isinstance(cmr, dict):
        return
    try:
        from core.cmr_supervisione import propaga_cmr_in_assessment_plan

        propaga_cmr_in_assessment_plan(assessment, plan, cmr)
    except Exception:
        pass


def _smista_bullet_sintomi_step1(sintomi: str) -> Tuple[str, list[str], list[str], list[str]]:
    """
    Toglie da descrizione_sintomi le voci che appartengono a iter, anamnesi remota o O.
    Ritorna (sintomi_puliti, righe_iter, righe_anamnesi, righe_o).
    """
    bullets = _normalizza_righe_bullet(sintomi)
    kept: list[str] = []
    iter_m: list[str] = []
    anam_m: list[str] = []
    o_m: list[str] = []
    for b in bullets:
        core = re.sub(r"^[-*•]\s*", "", b).strip()
        if not core:
            continue
        row = f"- {core}"
        if _bullet_sembr_anamnesi_remota_errata(core):
            anam_m.append(row)
        elif _bullet_sembr_reperto_o_stile_esame(core):
            o_m.append(row)
        elif _bullet_sembr_iter_visita_esame(core):
            iter_m.append(row)
        else:
            kept.append(row)
    sint_clean = "\n".join(kept).strip()
    return sint_clean, iter_m, anam_m, o_m


def _sintomi_attuali_da_anamnesi(blob: str) -> str:
    """Estrae l'incipit sintomatologico evitando di duplicare tutta l'anamnesi remota."""

    text = (blob or "").strip()
    if not text:
        return ""
    markers = (
        r"\bRiferisce\s+una\s+storia\s+di\b",
        r"\bRiferisce\s+storia\s+di\b",
        r"\bHa\s+avuto\s+un\s+problema\b",
        r"\bIn\s+adolescenza\b",
        r"\bA\s+\d{1,2}\s+anni\b",
        r"\bA\s+circa\s+\d{1,2}",
        r"\bHa\s+subito\b",
        r"\bInterventi\s+chirurgici\b",
    )
    rx = re.compile("|".join(markers), flags=re.IGNORECASE)
    m = rx.search(text)
    head = text[: m.start()].strip() if m else text
    head = re.sub(r"\bRiferisce\s+una\s+storia\s+di\s+traumi\s+e\s*$", "", head, flags=re.I).strip()
    head = re.sub(r"\bRiferisce\s+storia\s+di\s*$", "", head, flags=re.I).strip()
    if len(head) < 25:
        return text[:400].strip()
    return head


def _anamnesi_remota_da_anamnesi(blob: str) -> str:
    """Restituisce solo la coda anamnestica, togliendo il motivo attuale già in S."""

    text = (blob or "").strip()
    if not text:
        return ""
    markers = (
        r"\bRiferisce\s+una\s+storia\s+di\b",
        r"\bRiferisce\s+storia\s+di\b",
        r"\bHa\s+avuto\s+un\s+problema\b",
        r"\bIn\s+adolescenza\b",
        r"\bA\s+\d{1,2}\s+anni\b",
        r"\bA\s+circa\s+\d{1,2}",
        r"\bHa\s+subito\b",
        r"\bInterventi\s+chirurgici\b",
    )
    m = re.search("|".join(markers), text, flags=re.IGNORECASE)
    if not m:
        return ""
    tail = text[m.start() :].strip()
    filtered = _solo_fatti_anamnestici_duri(tail)
    if filtered.strip():
        return filtered
    return _anamnesi_remota_fallback_bullets(tail)


def _anamnesi_remota_fallback_bullets(text: str) -> str:
    """
    Se il filtro «solo fatti duri» svuota tutto (encoding / varianti lessicali),
    mantiene comunque le bullet anamnestiche esplicitamente elencate nello Step 1.
    """
    out: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        body = line.strip(" \t-*•").strip()
        if not body:
            continue
        if re.match(r"(?i)^riferisce\s+(?:una\s+)?storia\s+di\s+traumi", body):
            continue
        low = body.lower()
        if re.search(r"\b(?:dolore\s+al\s+ginocchio|dolore\s+lombare|dolore\s+dorsale|fastidio\s+nella\s+masticazione)\b", low):
            continue
        if re.search(r"^\s*[-*•]", raw):
            out.append(f"- {body}")
            continue
        if re.search(
            r"\b(?:frattur|distacco\s+epifisario|trauma|commozion|perdita\s+di\s+conoscenza|"
            r"coxartrosi|protes[ei]|intervent|chirurg|artroscop|epicondilit|distacco\s+tendine)\w*\b",
            low,
        ):
            out.append(f"- {body}")
    return "\n".join(out)


def _solo_fatti_anamnestici_duri(text: str) -> str:
    """Filtra gli antecedenti Step 1: diagnosi, traumi, interventi; non sintomi correnti."""

    out: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        body = line.strip(" \t-*•").strip()
        if not body:
            continue
        if re.match(r"(?i)^riferisce\s+(?:una\s+)?storia\s+di\s+traumi", body):
            continue
        body = re.sub(r"(?is)\s+L['’]anca\s+destra\s+.+$", "", body).strip()
        low = body.lower()
        if re.search(r"\b(?:dolore|fastidio|preferenza\s+per|masticazione|lombare|dorsale)\b", low):
            continue
        if re.search(r"\b(?:sperone\s+calcaneare|calcificazion[ei]\s+(?:al\s+)?tendin)", low) and not re.search(
            r"\b(?:diagnosticat[oaie]|refertat[oaie]|radiograf|rx|pregress[oaie]|anni\s+fa)\b",
            low,
        ):
            continue
        if not re.search(
            r"\b(?:frattur\w*|distacco\s+epifisario|trauma\s+cran\w*|commozion\w*|perdita\s+di\s+conoscenza|"
            r"ematoma\w*|coxartrosi|protes[ei]|intervent\w*|chirurg\w*|artroscop\w*|epicondilit\w*|distacco\s+tendine\w*)\b",
            low,
        ):
            continue
        out.append(f"- {body}")
    return "\n".join(out)


def _medicazioni_heuristic(blob: str) -> str:
    if not blob:
        return ""
    parts: list[str] = []
    for m in re.finditer(
        r"(?i)(?:assume|assum\w*|in\s+terapia\s+con|terapia\s+farmacologica|cardioaspirina|statina\w*|anticoagulant\w*)[^.\n]{2,160}",
        blob,
    ):
        parts.append(m.group(0).strip())
    return "; ".join(parts[:10])


def _piano_righe(piano_txt: str) -> list[str]:
    from core.step1_longitudinale import _RX_PIANO_NON_AZIONE
    from core.step1_storia_filter import dedupe_lines

    lines = [ln.strip(" \t-*•").strip() for ln in (piano_txt or "").split("\n")]
    kept: List[str] = []
    for ln in lines:
        if not ln or len(ln) < 10:
            continue
        if _RX_PIANO_NON_AZIONE.search(ln):
            continue
        if re.match(r"(?i)^(il\s+nuoto|gradualit[aà])", ln):
            continue
        kept.append(ln)
    return dedupe_lines(kept, max_items=12)


def _esame_vuoto_o_negativo(esame: str) -> bool:
    s = (esame or "").strip().lower()
    if not s or len(s) < 8:
        return True
    if re.search(
        r"non\s+(?:sono\s+)?presenti?\s+repert|nessun\s+repert|reperti\s+assent|esame\s+nega|addome\s+nega",
        s,
    ):
        return True
    return False


def _antecedenti_da_fatti_atomici_o_master(
    db: Any,
    paziente_id: str | None,
    corpus: str,
) -> str:
    """
    Quando l'anamnesi remota non è in formato bullet/incipit standard, recupera
    fatti duri da regole Step 1 sul corpus (anche sezione Esami) e, in fallback,
    dalle voci del Core Anamnesis già alimentate.
    """
    corpus = (corpus or "").strip()
    out_lines: list[str] = []
    if corpus:
        try:
            from core.anamnesi_master_core import estrai_fatti_atomici_anamnesi_da_testo

            for t in estrai_fatti_atomici_anamnesi_da_testo(corpus)[:32]:
                t = (t or "").strip()
                if len(t) < 10:
                    continue
                out_lines.append(f"- {t}")
        except Exception:
            pass
    if not out_lines and db and paziente_id:
        try:
            from core.anamnesi_master_core import (
                carica_master_dict,
                deduplica_elenco_anamnesi_testualmente,
                _escluso_da_anamnesi_remota_per_transitorieta,
                _sembra_frammento_repository_meso,
                _sembra_trascrizione_asr_o_dialogo,
            )

            master = carica_master_dict(db, paziente_id)
            voci = master.get("voci") if isinstance(master.get("voci"), list) else []
            cand: list[str] = []
            for v in voci:
                if not isinstance(v, dict):
                    continue
                t = str(v.get("t") or "").strip()
                if len(t) < 8 or _sembra_trascrizione_asr_o_dialogo(t):
                    continue
                if _escluso_da_anamnesi_remota_per_transitorieta(t):
                    continue
                if _sembra_frammento_repository_meso(t):
                    continue
                cand.append(t)
            for t in deduplica_elenco_anamnesi_testualmente(cand)[:32]:
                out_lines.append(f"- {t}")
        except Exception:
            pass
    seen: set[str] = set()
    uniq: list[str] = []
    for ln in out_lines:
        key = re.sub(r"\s+", " ", ln.lower())[:220]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(ln)
    return "\n".join(uniq[:30])


def compila_soap_da_narrativa_step1(
    narrativa: str,
    *,
    db: Any = None,
    paziente_id: str | None = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    compila_mode: str = "default",
    colloquio_id_escluso: Any = None,
) -> Dict[str, Any]:
    """
    Mappa l'estratto Step 1 in struttura analisi_soap minimale per la pipeline a valle
    (merge DS, core anamnesi, TART, validazione).

    Se `db` e `paziente_id` sono passati e manca il blocco bullet remoto, si arricchisce
    con fatti atomici (anche da sezione Esami) e, in ultima istanza, con le voci Core Anamnesis.
    """
    narr_work = (narrativa or "").replace("\r\n", "\n").strip()
    try:
        from core.colloquio_referto_sintomi import (
            bootstrap_estratto_da_referto_operatore,
            sembra_colloquio_referto_integrato,
        )

        if narr_work and sembra_colloquio_referto_integrato(narr_work):
            step1_parsed = bootstrap_estratto_da_referto_operatore(narr_work, step1_parsed)
    except Exception:
        pass
    try:
        from core.resoconto_clinico import (
            bootstrap_estratto_da_resoconto_clinico,
            sembra_resoconto_clinico,
        )

        if narr_work and sembra_resoconto_clinico(narr_work):
            step1_parsed = bootstrap_estratto_da_resoconto_clinico(narr_work, step1_parsed)
    except Exception:
        pass
    try:
        from core.soap_step1_invariants import apply_narrativa_step1_invariants

        narr_work = apply_narrativa_step1_invariants(narr_work)
    except Exception:
        pass
    sections = _split_sections(narr_work)
    plain = (sections.get("__body__") or "").strip()

    estr = _estratto_strutturato_usabile(step1_parsed)
    if isinstance(step1_parsed, dict) and db and colloquio_id_escluso:
        try:
            from core.anamnesi_remota_estrazione import (
                arricchisci_step1_anamnesi_da_db_grezzo_inplace,
            )

            arricchisci_step1_anamnesi_da_db_grezzo_inplace(
                step1_parsed, db, colloquio_id_escluso
            )
            estr = _estratto_strutturato_usabile(step1_parsed)
        except Exception:
            pass
    anamnesi_remota_pre_hygiene: List[str] = []
    if estr is not None:
        anamnesi_remota_pre_hygiene = [
            str(x).strip()
            for x in (estr.get("anamnesi_patologica_remota") or [])
            if str(x).strip()
        ]
        try:
            from core.step1_longitudinale import hygiene_estratto_pre_compile, is_seduta_evolutiva

            hygiene_estratto_pre_compile(
                estr, evolutiva=is_seduta_evolutiva(step1_parsed)
            )
        except Exception:
            pass

    # Blob per split motivo vs anamnesi remota: solo motivo + blocco remoto (senza storia recente,
    # altrimenti visite/esami finiscono tutti in «Sintomi riferiti»).
    motivo_consulto = _pick_section(sections, ("motivo", "consulto")) or _pick_section(
        sections, ("sintomi", "attuali")
    )
    storia_recente = (
        _pick_section(sections, ("storia recente",))
        or _pick_section(sections, ("iter", "svolto"))
        or _pick_section(sections, ("iter", "già"))
        or _pick_section(sections, ("iter", "gia"))
    )
    anam_baseline = _pick_section(sections, ("anamnesi patologica remota",)) or _pick_section(
        sections, ("anamnesi", "baseline")
    )

    if estr is not None:
        from core.step1_longitudinale import motivo_sintomi_da_estratto

        from core.step1_longitudinale import is_seduta_evolutiva, motivo_sintomi_da_estratto

        try:
            from core.seduta_percorso_clinico import tipo_seduta_da_step1

            _ts = tipo_seduta_da_step1(step1_parsed)
            _tipo_percorso = _ts.value if _ts else None
        except Exception:
            _tipo_percorso = None
        sintomi_struct_lines = motivo_sintomi_da_estratto(
            estr,
            evolutiva=is_seduta_evolutiva(step1_parsed),
            tipo_seduta_percorso=_tipo_percorso,
        )
        sintomi_raw = _bullet_list_to_text(sintomi_struct_lines)
        try:
            from core.step1_longitudinale import altri_sintomi_da_estratto

            _altri = altri_sintomi_da_estratto(
                estr,
                evolutiva=is_seduta_evolutiva(step1_parsed),
                linee_motivo=sintomi_struct_lines,
            )
            # Solo associati+iter filtrati: non dumpare tutta storia_recente
            # (il motivo grezzo finirebbe duplicato in Altri Sintomi).
            _base_iter = list(_altri)
            storia_recente = _bullet_list_to_text(_base_iter) or storia_recente
        except Exception:
            storia_recente = (
                _bullet_list_to_text(estr.get("storia_recente_problema_attuale") or [])
                or storia_recente
            )
        narr_source = str(
            (step1_parsed or {}).get("narrativa_clinica_estratta") or narr_work or ""
        )
        anam_narrativa = ""
        sintomi_narrativa = ""
        comorb_lines: List[str] = []
        esami_lines: List[str] = []
        try:
            from core.copia_anamnesi_normalize import parse_copia_anamnesi_section
            from core.clinical_narrative_flow import (
                build_anamnesi_storia_from_narrativa,
                compose_motivo_lines_to_prose,
            )
            from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

            anam_sec = (split_sezioni_trascrizione(narr_source).get("ANAMNESI") or "").strip()
            parsed_anam = parse_copia_anamnesi_section(anam_sec)
            anam_narrativa = build_anamnesi_storia_from_narrativa(narr_source)
            sintomi_narrativa = str(parsed_anam.get("sintomi_riferiti") or "").strip()
            comorb_lines = list(parsed_anam.get("comorbidita") or [])
            esami_lines = list(parsed_anam.get("esami") or [])
            if sintomi_narrativa:
                from core.sintomi_step1_fidelity import merge_sintomi_narrativa_e_struttura_fedele

                sintomi_raw = merge_sintomi_narrativa_e_struttura_fedele(
                    sintomi_narrativa, sintomi_struct_lines
                )
        except Exception:
            pass
        anam_from_estr = _bullet_list_to_text(
            anamnesi_remota_pre_hygiene
            or estr.get("anamnesi_patologica_remota")
            or []
        )
        if anam_from_estr.strip():
            anam_baseline = anam_from_estr
        elif anam_narrativa.strip():
            anam_baseline = anam_narrativa
        elif not (anam_baseline or "").strip():
            anam_baseline = ""
        # Comorbidità/esami: unione narrativa (Copia) + array estratto, non
        # sostituzione — l'una o l'altro possono omettere voci reali.
        comorb_merged = _merge_righe_narrativa_e_estratto(
            comorb_lines, estr.get("farmaci_comorbidita_fattori_rischio")
        )
        if comorb_merged:
            comorbidita_farmaci = "\n".join(f"- {x}" for x in comorb_merged)
        else:
            comorbidita_farmaci = ""
        esami_merged = _merge_righe_narrativa_e_estratto(
            esami_lines, estr.get("esami_referti_citati")
        )
        if esami_merged:
            esami_citati = "\n".join(f"- {x}" for x in esami_merged)
        else:
            esami_citati = ""
        esame = _bullet_list_to_text(estr.get("reperti_obiettivi_terapista") or [])
        piano_raw = "\n".join(estr.get("piano_esplicito") or []) if estr.get("piano_esplicito") else ""
        sintesi = _pick_section(sections, ("sintesi", "clinica"))
        note_op = _pick_section(sections, ("note", "operatore"))
        motivo_consulto = sintomi_raw or motivo_consulto
        anam_blob = _join_blocks(motivo_consulto, anam_baseline)
    else:
        comorbidita_farmaci = (
            _pick_section(sections, ("comorbid",))
            or _pick_section(sections, ("farmaci",))
            or _pick_section(sections, ("terapie",))
        )
        esami_citati = _pick_section(sections, ("esami", "citati")) or _pick_section(
            sections, ("esami",)
        )
        sintesi = _pick_section(sections, ("sintesi", "clinica"))
        piano_raw = _pick_section(sections, ("piano", "esplicito")) or _pick_section(sections, ("piano",))
        note_op = _pick_section(sections, ("note", "operatore"))

        esame = _pick_section(sections, ("esame", "obiettivo")) or _pick_section(sections, ("reperti",))
        anam_blob = _join_blocks(motivo_consulto, anam_baseline)
        if not anam_blob.strip():
            anam_blob = (
                _pick_section(sections, ("anamnesi", "sintomi"))
                or _pick_section(sections, ("anamnesi",))
                or ""
            )
        if plain and not anam_blob.strip() and not _pick_section(sections, ("esame", "obiettivo")):
            anam_blob = plain

    storia_split: str
    sintomi: str
    if motivo_consulto.strip() or anam_baseline.strip():
        # Step 1 già separato per titoli: non usare euristiche sul blob unito (spezzano al primo
        # «distacco epifisario» / trauma nel motivo e infilano righe in anamnesi per errore).
        sintomi = motivo_consulto.strip()
        storia_split = anam_baseline.strip()
    else:
        storia_split, sintomi = _split_anamnesi_sintomi(anam_blob)

    storia_split, sintomi = _promuovi_coda_sintomi_correlati(storia_split, sintomi)
    if not storia_split and not sintomi and anam_blob:
        sintomi = anam_blob
    if sintomi and anam_blob.strip() and sintomi.strip() == anam_blob.strip():
        sintomi = _sintomi_attuali_da_anamnesi(anam_blob)
    if not storia_split:
        if anam_baseline.strip():
            storia_split = anam_baseline.strip()
        elif not motivo_consulto.strip():
            storia_split = _anamnesi_remota_da_anamnesi(anam_blob)
    if not (storia_split or "").strip():
        corpus_ant = "\n\n".join(
            x.strip()
            for x in (anam_blob, storia_recente, esami_citati, comorbidita_farmaci)
            if isinstance(x, str) and x.strip()
        )
        storia_split = _antecedenti_da_fatti_atomici_o_master(db, paziente_id, corpus_ant)

    _evolutiva_soap = False
    if isinstance(step1_parsed, dict):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            _evolutiva_soap = is_seduta_evolutiva(step1_parsed)
        except Exception:
            pass

    prev_ctx: Dict[str, Any] = {}
    if _evolutiva_soap and isinstance(step1_parsed, dict) and db and paziente_id:
        try:
            from core.storia_clinica_baseline import load_previous_soap_context

            prev_ctx = load_previous_soap_context(
                db, str(paziente_id), colloquio_id_escluso=colloquio_id_escluso
            )
            if prev_ctx.get("motivo"):
                step1_parsed.setdefault(
                    "_motivo_seduta_precedente_archivio", prev_ctx["motivo"]
                )
            if prev_ctx.get("periodo"):
                step1_parsed.setdefault(
                    "_periodo_seduta_precedente", prev_ctx["periodo"]
                )
            try:
                from core.percorso_clinico_storico import ensure_percorso_storico_su_step1

                ensure_percorso_storico_su_step1(
                    step1_parsed,
                    db,
                    str(paziente_id),
                    colloquio_id_escluso=colloquio_id_escluso,
                )
            except Exception:
                pass
        except Exception:
            pass

    sintomi, iter_prosa = _smista_prosa_iter_e_meta_da_sintomi(sintomi or "")
    sintomi, moved_iter, moved_anam, moved_o = _smista_bullet_sintomi_step1(sintomi or "")
    if moved_anam:
        storia_split = _join_blocks(storia_split, "\n".join(moved_anam)).strip()
    if not _evolutiva_soap and moved_iter:
        sintomi = _join_blocks(sintomi, "\n".join(moved_iter)).strip()
        moved_iter = []

    iter_body = "\n\n".join(
        x.strip()
        for x in (storia_recente.strip(), iter_prosa, "\n".join(moved_iter).strip())
        if isinstance(x, str) and x.strip()
    ).strip()
    iter_body = scrub_visit_geolocation_it(iter_body)
    iter_body = _build_iter_body_preserving_evolutivo(iter_body)
    iter_body, esami_citati = _dedupe_esami_iter_vs_citati(iter_body, esami_citati or "")
    storia_split = _dedupe_anamnesi_bullet_text(storia_split)
    try:
        from core.anamnesi_remota_estrazione import polish_testo_anamnesi_remota_bullets

        storia_split = polish_testo_anamnesi_remota_bullets(storia_split)
        comorbidita_farmaci = polish_testo_anamnesi_remota_bullets(comorbidita_farmaci)
    except Exception:
        pass

    try:
        from core.step1_subjective_smistamento import (
            classifica_riga_subiettiva,
            split_embedded_storia_prose,
        )

        storia_split, iter_emb, esami_emb = split_embedded_storia_prose(storia_split)
        if iter_emb.strip() and not _evolutiva_soap:
            for raw in re.split(r"[\n;]+", iter_emb):
                line = raw.strip().lstrip("-").strip()
                if not line or classifica_riga_subiettiva(line) != "sintomo":
                    continue
                sintomi = _join_blocks(sintomi, f"- {line}").strip()
        if esami_emb.strip():
            esami_citati = _join_blocks(esami_citati, esami_emb).strip()
    except Exception:
        pass

    if (storia_split or "").strip():
        try:
            from core.storia_clinica_format import compila_testo_anamnesi_baseline

            storia_split = compila_testo_anamnesi_baseline(storia_split)
        except Exception:
            pass
    elif isinstance(step1_parsed, dict):
        storia_split = ""
    if isinstance(step1_parsed, dict):
        try:
            from core.anamnesi_step1_align import integra_anamnesi_patologica_da_step1

            storia_split = integra_anamnesi_patologica_da_step1(storia_split, step1_parsed)
        except Exception:
            pass

    if moved_o:
        esame = _join_blocks((esame or "").strip(), "\n".join(moved_o)).strip()

    # Primo colloquio: iter problema attuale è già in motivo_sintomi → non duplicare in storia.
    if not _evolutiva_soap:
        iter_body = ""

    # La Storia Clinica deve essere una copia strutturata dello Step 1: niente
    # seconda sintesi del composer, niente repository e niente duplicazione del motivo attuale.
    evoluzione_block = ""
    if estr is not None and not _evolutiva_soap:
        evo_lines = _as_clean_list(estr.get("evoluzione_rispetto_seduta_precedente"))
        if evo_lines:
            evoluzione_block = _section_block(
                "Evoluzione rispetto seduta precedente",
                "\n".join(f"- {x}" for x in evo_lines),
            )

    med = _medicazioni_heuristic(f"{motivo_consulto}\n{sintomi}\n{comorbidita_farmaci}")

    sint_fin = strip_iter_prosa_from_descrizione_sintomi((sintomi or "").strip())
    try:
        from core.copia_anamnesi_normalize import strip_distretti_attivi_meta

        sint_fin = strip_distretti_attivi_meta(sint_fin)
    except Exception:
        pass
    if isinstance(step1_parsed, dict) and estr is not None:
        try:
            from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

            compiled = compila_descrizione_sintomi_da_step1(
                step1_parsed,
                sintomi_narrativa=sintomi_narrativa,
                estr=estr,
            )
            if compiled.strip():
                sint_fin = compiled
        except Exception:
            pass
    try:
        from core.colloquio_referto_sintomi import arricchisci_motivo_da_referto_operatore

        arric = arricchisci_motivo_da_referto_operatore(
            narr_work, sint_fin, step1_parsed=step1_parsed
        )
        if arric.strip():
            sint_fin = arric
    except Exception:
        pass

    motivo_blob_storia = sint_fin or sintomi or motivo_consulto or ""
    try:
        from core.clinical_narrative_flow import compose_iter_prose
        from core.storia_clinica_format import format_esami_bullets, _lines_from_anamnesi_blob

        if iter_body.strip():
            iter_body = compose_iter_prose(
                _lines_from_anamnesi_blob(iter_body), motivo_blob=motivo_blob_storia
            )
        if esami_citati:
            ex_lines = format_esami_bullets(_lines_from_anamnesi_blob(esami_citati))
            esami_citati = "\n".join(f"- {x}" for x in ex_lines) if ex_lines else esami_citati
    except Exception:
        pass

    iter_title = _titolo_sezione_iter_storia(step1_parsed, compila_mode=compila_mode)
    storia = _join_blocks(
        _section_block(
            "Anamnesi patologica remota (baseline)", storia_split, copia_style=True
        ),
        evoluzione_block,
        _section_block(iter_title, iter_body, copia_style=True)
        if iter_body.strip()
        else "",
        _section_block(
            "Comorbidità e terapia cronica", comorbidita_farmaci, copia_style=True
        ),
        _section_block(
            "Esami/referti in anamnesi", esami_citati, copia_style=True
        ),
    )

    if _evolutiva_soap and isinstance(step1_parsed, dict):
        prev_sc = str(prev_ctx.get("storia") or "").strip()
        try:
            from core.storia_clinica_baseline import arricchisci_storia_baseline_longitudinale

            storia = arricchisci_storia_baseline_longitudinale(
                storia,
                prev_storia=prev_sc,
                step1_parsed=step1_parsed,
                db=db,
                paziente_id=paziente_id,
            )
        except Exception:
            pass
        try:
            from core.seduta_percorso_clinico import integra_motivazioni_percorso_in_storia

            storia = integra_motivazioni_percorso_in_storia(
                storia,
                step1_parsed=step1_parsed,
                prev_storia=prev_sc or storia,
                motivo_seduta_precedente=str(prev_ctx.get("motivo") or "").strip(),
                periodo_seduta_precedente=str(prev_ctx.get("periodo") or "").strip(),
            )
        except Exception:
            pass
        try:
            from core.seduta_percorso_clinico import aggancio_natura_seduta_in_s

            sint_fin = aggancio_natura_seduta_in_s(sint_fin, step1_parsed)
        except Exception:
            pass

    if note_op:
        tag = f"\n\n**Note operatore (testo integrale):**\n{note_op.strip()}"
        if storia:
            storia = (storia + tag).strip()
        elif sint_fin:
            sint_fin = (sint_fin + tag).strip()
        else:
            storia = note_op.strip()

    aggr, allev = _fattori_da_step1_estratto(step1_parsed)
    subjective: Dict[str, Any] = {
        "storia_clinica": storia or "",
        "descrizione_sintomi": sint_fin or "",
        "medicazioni_attuali": med,
    }
    if aggr:
        subjective["fattori_aggravanti"] = aggr if len(aggr) > 1 else aggr[0]
    if allev:
        subjective["fattori_allevianti"] = allev if len(allev) > 1 else allev[0]

    oxe = _reperti_to_osservazioni_list(esame or "")
    # Forma canonica «Distretto: reperto» al popolamento: uniforma le note d'esame e
    # rende affidabile l'estrazione DS a valle (vedi ds_da_note_esame).
    try:
        from core.ds_da_note_esame import canonicalizza_note_esame

        oxe = canonicalizza_note_esame(oxe)
    except Exception:
        pass

    # Seed O completo: smista reperti in osservazioni / segni / limitazioni
    segni_seed = ""
    lim_seed: Any = ""
    try:
        from core.step1_soap_seed import extract_soap_seed_from_step1

        _seed0 = extract_soap_seed_from_step1(step1_parsed)
        _sobj = (_seed0 or {}).get("objective") or {}
        if isinstance(_sobj, dict):
            if _sobj.get("osservazioni_esame"):
                oxe = list(_sobj.get("osservazioni_esame") or oxe)
                try:
                    from core.ds_da_note_esame import canonicalizza_note_esame

                    oxe = canonicalizza_note_esame(oxe)
                except Exception:
                    pass
            segni_seed = str(_sobj.get("segni_clinici") or "").strip()
            lim_seed = _sobj.get("limitazioni_funzionali") or ""
    except Exception:
        pass

    objective: Dict[str, Any] = {
        "segni_clinici": segni_seed,
        "limitazioni_funzionali": lim_seed if lim_seed not in (None, "") else "",
        "fattori_rischio": "",
        "osservazioni_esame": oxe,
        "disfunzioni_somatiche": [],
        "trigger_points": [],
    }

    sintesi_strip = (sintesi or "").strip()
    ipotesi_cmr = []
    if isinstance(step1_parsed, dict):
        cmr = step1_parsed.get("clinical_medical_reasoning")
        if isinstance(cmr, dict):
            ipotesi_cmr = _as_clean_list(cmr.get("ipotesi_o_filoni_da_verificare"))[:8]
    assessment: Dict[str, Any] = {
        "vah": 5,
        "vas_medio": 5,
        "priorita_clinica": "media",
        "problemi_clinici": _problemi_clinici_da_step1_cmr(step1_parsed),
        "categorizzazione_sintomi": {"risolti": [], "persistenti": [], "nuovi": []},
        "ipotesi_diagnostiche": ipotesi_cmr,
        "osservazioni_specifiche": [],
        "osservazioni_generiche": [],
    }
    rapp = ""
    if isinstance(step1_parsed, dict):
        cmr = step1_parsed.get("clinical_medical_reasoning")
        if isinstance(cmr, dict):
            rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    val_narr = ""
    try:
        from core.copia_anamnesi_normalize import _clean_valutazione_body
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        val_narr = _clean_valutazione_body(
            (split_sezioni_trascrizione(narr_work).get("VALUTAZIONE EVOLUTIVA") or "").strip()
        )
    except Exception:
        pass
    if rapp:
        assessment["osservazioni_generiche"] = [rapp]
    elif val_narr:
        assessment["osservazioni_generiche"] = [val_narr]
    elif sintesi_strip:
        assessment["osservazioni_generiche"] = [sintesi_strip]

    raccom = _piano_righe(piano_raw)
    # Il PDF «Prossimi passi» concatena monitoraggio + raccomandazioni: se c’è testo da Piano
    # Step 1, evitare il placeholder generico che duplica la frase (criticità referto).
    monitoraggio_txt = "" if raccom else "da definire con il terapista"
    plan: Dict[str, Any] = {
        "raccomandazioni_immediate": raccom,
        "esami_consigliati": [],
        "esami_stratificati": [],
        "monitoraggio": monitoraggio_txt,
        "terapie_prescritte": [],
        "numero_sedute": 0,
        "suggerimenti_terapeutici": [],
    }

    _merge_cmr_in_assessment_plan(assessment, plan, step1_parsed)

    soap_min = {
        "subjective": subjective,
        "objective": objective,
        "assessment": assessment,
        "plan": plan,
    }
    try:
        from core.step1_soap_seed import applica_soap_seed_a_soap

        soap_min = applica_soap_seed_a_soap(soap_min, step1_parsed)
    except Exception:
        pass
    scrub_subjective_visit_geolocation(soap_min)
    try:
        from core.soap_output_polish import (
            consolidate_objective_sections,
            infer_fattori_allevianti_da_contesto,
        )

        consolidate_objective_sections(soap_min)
        infer_fattori_allevianti_da_contesto(soap_min, step1_parsed)
    except Exception:
        pass
    try:
        from core.prima_visita_pipeline import (
            apply_prima_visita_soap_compose,
            is_prima_visita_step1,
        )

        if is_prima_visita_step1(step1_parsed):
            soap_min = apply_prima_visita_soap_compose(soap_min, step1_parsed)
    except Exception:
        pass
    try:
        from core.step1_longitudinale import is_seduta_evolutiva
        from core.phs_seduta import aggiorna_phs_in_soap, carica_phs_seduta_precedente

        _evo_phs = is_seduta_evolutiva(step1_parsed) if isinstance(step1_parsed, dict) else False
        _phs_prec = None
        if _evo_phs and db and paziente_id:
            _col_escl = None
            if isinstance(step1_parsed, dict):
                _col_escl = step1_parsed.get("_colloquio_id") or step1_parsed.get("colloquio_id")
            _phs_prec = carica_phs_seduta_precedente(
                db,
                str(paziente_id),
                _col_escl,
            )
        soap_min = aggiorna_phs_in_soap(
            soap_min,
            testo_colloquio=narr_work,
            step1_parsed=step1_parsed,
            phs_precedente=_phs_prec,
            evolutiva=_evo_phs,
        )
    except Exception:
        pass
    try:
        from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

        _cod_vas = soap_min.get("classificazione_icd")
        soap_min = aggiorna_vas_in_soap(
            soap_min,
            testo_colloquio=narr_work,
            codici=_cod_vas if isinstance(_cod_vas, list) else None,
        )
    except Exception:
        pass
    try:
        from core.soap_step1_invariants import apply_compiled_soap_invariants

        soap_min = apply_compiled_soap_invariants(
            soap_min, step1_parsed=step1_parsed, skip_step1_sync=True
        )
        from core.assessment_da_codici import scrub_objective_placeholders

        soap_min = scrub_objective_placeholders(soap_min)
    except Exception:
        pass
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        if (
            isinstance(step1_parsed, dict)
            and is_seduta_evolutiva(step1_parsed)
            and db
            and paziente_id
        ):
            from core.storia_clinica_baseline import (
                arricchisci_storia_baseline_longitudinale,
                load_previous_soap_context,
            )
            from core.seduta_percorso_clinico import integra_motivazioni_percorso_in_storia

            prev_ctx = load_previous_soap_context(
                db, str(paziente_id), colloquio_id_escluso=colloquio_id_escluso
            )
            sub_fin = soap_min.get("subjective") if isinstance(soap_min.get("subjective"), dict) else {}
            sub_fin = dict(sub_fin or {})
            sc_fin = arricchisci_storia_baseline_longitudinale(
                str(sub_fin.get("storia_clinica") or ""),
                prev_storia=str(prev_ctx.get("storia") or ""),
                step1_parsed=step1_parsed,
                db=db,
                paziente_id=str(paziente_id),
            )
            sc_fin = integra_motivazioni_percorso_in_storia(
                sc_fin,
                step1_parsed=step1_parsed,
                prev_storia=str(prev_ctx.get("storia") or ""),
                motivo_seduta_precedente=str(prev_ctx.get("motivo") or "").strip(),
                periodo_seduta_precedente=str(prev_ctx.get("periodo") or "").strip(),
            )
            sub_fin["storia_clinica"] = sc_fin
            soap_min["subjective"] = sub_fin
    except Exception:
        pass
    try:
        from core.subjective_referto_compose import strip_subjective_quadro_legacy

        soap_min = strip_subjective_quadro_legacy(soap_min)
    except Exception:
        pass
    return soap_min


def sovrascrivi_assessment_da_step1(
    soap: Dict[str, Any],
    soap_step1: Dict[str, Any],
) -> Dict[str, Any]:
    """Assessment e problemi da Step 1 (CMR), non carry-forward numerazione seduta precedente."""
    out = dict(soap or {})
    step_ass = (soap_step1 or {}).get("assessment") or {}
    if not isinstance(step_ass, dict):
        return out
    ass = out.get("assessment") if isinstance(out.get("assessment"), dict) else {}
    ass = dict(ass or {})
    for key in (
        "problemi_clinici",
        "ipotesi_diagnostiche",
        "osservazioni_generiche",
        "osservazioni_specifiche",
        "categorizzazione_sintomi",
    ):
        val = step_ass.get(key)
        if val not in (None, "", []):
            ass[key] = val
    pc = step_ass.get("problemi_clinici")
    if isinstance(pc, list) and pc:
        ass["problemi_clinici"] = list(pc)
        try:
            from core.soap_referto_cleanup import renumera_problema_n_da_uno

            renumera_problema_n_da_uno(out, [])
        except Exception:
            for i, p in enumerate(ass.get("problemi_clinici") or [], 1):
                if isinstance(p, dict):
                    p["problema_n"] = i
    out["assessment"] = ass
    return out


def _soap_field_empty(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, list):
        return not val or not any(str(x).strip() for x in val)
    if isinstance(val, str):
        return not val.strip()
    return True


def sovrascrivi_subjective_plan_da_step1(
    soap: Dict[str, Any],
    soap_step1: Dict[str, Any],
) -> Dict[str, Any]:
    """Forza S e piano esplicito a restare quelli compilati dall'estratto Step 1."""

    out = dict(soap or {})
    # Canone EC: non lasciare che uno Step1 scribe legacy sovrascriva S/O/A/P già lockati.
    if out.get("_soap_lock_ec") or out.get("_soap_pipeline_ec"):
        if not (
            isinstance(soap_step1, dict)
            and (soap_step1.get("_soap_pipeline_ec") or soap_step1.get("_soap_lock_ec"))
        ):
            return out

    step_sub = (soap_step1 or {}).get("subjective") or {}
    if isinstance(step_sub, dict):
        sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
        sub = dict(sub or {})
        proteggi_sintomi = bool(sub.get("sintomi_riferiti_operatore"))
        for key in ("storia_clinica", "descrizione_sintomi", "medicazioni_attuali"):
            if key == "descrizione_sintomi" and proteggi_sintomi:
                continue
            value = step_sub.get(key)
            if isinstance(value, str) and value.strip():
                sub[key] = value
            elif isinstance(value, list) and value:
                sub[key] = value
        out["subjective"] = sub

    step_obj = (soap_step1 or {}).get("objective") or {}
    if isinstance(step_obj, dict):
        obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
        obj = dict(obj or {})
        oxe_step = step_obj.get("osservazioni_esame")
        oxe_cur = obj.get("osservazioni_esame")
        if oxe_step not in (None, "", []):
            if _soap_field_empty(oxe_cur):
                obj["osservazioni_esame"] = oxe_step
            elif isinstance(oxe_cur, list):
                seen = {str(x).strip().lower() for x in oxe_cur if str(x).strip()}
                extra = oxe_step if isinstance(oxe_step, list) else [oxe_step]
                for x in extra:
                    t = str(x or "").strip()
                    if t and t.lower() not in seen:
                        oxe_cur.append(t)
                        seen.add(t.lower())
                obj["osservazioni_esame"] = oxe_cur
        # Conserva segni/limitazioni dello Step 1 (non azzerare se già popolati)
        segni = step_obj.get("segni_clinici")
        if isinstance(segni, str) and segni.strip():
            obj["segni_clinici"] = segni.strip()
        lim = step_obj.get("limitazioni_funzionali")
        if lim not in (None, "", []):
            obj["limitazioni_funzionali"] = lim
        out["objective"] = obj

    step_plan = (soap_step1 or {}).get("plan") or {}
    if isinstance(step_plan, dict):
        plan = out.get("plan") if isinstance(out.get("plan"), dict) else {}
        plan = dict(plan or {})
        for key in (
            "raccomandazioni_immediate",
            "esami_consigliati",
            "interventi_in_seduta",
            "esercizi_autocura",
            "esami_da_prescrivere",
            "terapie_prescritte",
            "monitoraggio",
            "monitoraggio_followup",
        ):
            value = step_plan.get(key)
            if isinstance(value, list) and value:
                plan[key] = value
            elif isinstance(value, str) and value.strip():
                plan[key] = value
        out["plan"] = plan
    return out
