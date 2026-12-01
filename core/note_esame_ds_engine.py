# -*- coding: utf-8 -*-
"""
Motore dedicato note d'esame → DS/TART (stabilità).

Contratto di prodotto (vedi ``docs/NOTE_ESAME_DS_TART.md``):
  stessa grezzo + stesse note operatore → stessa lista DS ``note_esame_tart``.

Autorità:
  - IN: finding d'esame (palpazione, TART, test, ROM/asimmetrie strutturali)
  - OUT: HPI/voce paziente, ADL/P3, piano, assessment, dialogo ASR
  - Seed primario: ``extract_exam`` + ``note_operatore`` (deterministico)
  - Anti-wipe: se seed << harvest O attestato nel grezzo → merge/union, non blind replace
  - Gate anti-collapse: se DS collassa vs fingerprint domini attestati → warn+recover
  - Con seed presente (e non anti-wipe), le chiavi Gemini alias
    (``Palpazione``/``Movimenti``) NON entrano nell'autorità DS (solo prosa UI).
  - Senza seed: harvest da tutte le chiavi O (legacy / rescue).

Questo modulo è lo strato di stabilità; il parse/TART resta in ``ds_da_note_esame``.
"""

from __future__ import annotations

import copy
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Contratto IN/OUT (costanti — lock per test e wiring)
# ---------------------------------------------------------------------------

# Chiavi objective da cui harvestare candidati (ordine irrilevante: poi dedupe).
NOTE_ESAME_HARVEST_KEYS: Tuple[str, ...] = (
    "osservazioni_esame",
    "segni_clinici",
    "limitazioni_funzionali",
    "Palpazione",
    "palpazione",
    "Movimenti",
    "movimenti",
)

# Con seed grezzo/note: autorità DS solo da SSOT note (già seedate).
NOTE_ESAME_SSOT_KEYS: Tuple[str, ...] = ("osservazioni_esame",)

NOTE_ESAME_IN_FAMILIES: Tuple[str, ...] = (
    "palpazione",
    "tart",
    "test_ortopedico",
    "rom_osservato",
    "asimmetria_strutturale",
    "imaging_obiettivo",
)

NOTE_ESAME_OUT_FAMILIES: Tuple[str, ...] = (
    "hpi_voce_paziente",
    "adl_p3",
    "piano_terapeutico",
    "assessment_narrativo",
    "dialogo_asr",
    "metadato_dizionario_tart",
    "setting_procedurale",
)

ORIGINE_DS_STABILE = "note_esame_tart"

_RX_S_LEAK = re.compile(
    r"(?i)\b(?:"
    r"la\s+paziente\s+riferisce|il\s+paziente\s+riferisce|riferisce\s+che|"
    r"riferisce\b|"
    r"da\s+quanto\s+tempo|ci\s+combatto|prossima\s+seduta|"
    r"esercizi?\s+da\s+fare|antinfiammator|fans\b"
    r")\b"
)

_RX_FINDING_SIGNAL = re.compile(
    r"(?i)\b(?:"
    r"palpaz\w*|dolorabilit\w*|doloros\w*|dolent\w*|dolore\b|"
    r"tension\w*|tesi\b|indolenz\w*|iperton\w*|"
    r"contrattur\w*|rigid\w*|trigger|tart\b|sticky|fascial\w*|"
    r"limitaz\w*|limitat\w*|rom\b|test\b|jobe|neer|hawkins|impingement|"
    r"coracoacrom\w*|positivo|negativo|valgism\w*|asimmetr\w*|"
    r"estensione|flessione|apertura\s+(?:della\s+)?bocca|"
    r"dimensione\s+verticale|rotazione\s+del\s+bacino|"
    r"spalla\s+\w+\s+pi[uù]\s+alta|spalle?\s+(?:ruotat|arrotolat)|"
    r"cifosi|rotazion\w*|abduzion\w*|gonfior\w*|edem\w*|paravertebr\w*"
    r")\b"
)

_HARVEST_MAX_LINES = 48
_SEED_MAX_LINES = 48

# Domini anatomici / finding strutturali per fingerprint anti-collapse (corpus-general).
_RX_EXAM_DOMAIN = re.compile(
    r"(?i)\b(?:"
    r"cervical\w*|lomb\w*|dorsal\w*|torac\w*|sacr\w*|bacino|pelvi|"
    r"spalla|gleno\w*|omero|gomito|polso|mano|"
    r"anca|ginocchi\w*|femor\w*|tibial\w*|caviglia|piede|alluce|"
    r"atm|temporomandibol\w*|masseter\w*|bocca|mandibol\w*|"
    r"paravertebr\w*|trapez\w*|scapol\w*|coracoacrom\w*|"
    r"impingement|valgism\w*|cifosi|trigemin\w*"
    r")\b"
)

# Token generici: non bastano da soli per attestare un harvest Gemini.
_ATTEST_STOP = frozenset(
    {
        "destra",
        "sinistra",
        "destro",
        "sinistro",
        "bilaterale",
        "paziente",
        "livello",
        "distretto",
        "osservato",
        "seduta",
        "completo",
        "completa",
        "anche",
        "questa",
        "questo",
        "quella",
        "quello",
    }
)


def descrizione_contratto_note_esame_it() -> str:
    """Testo breve IT (UI/help) — allineato al doc."""
    return (
        "Sintesi dell'esame obiettivo = sunto di segni/limitazioni/fattori "
        "destinato a compilare le DS (palpazione/TART/pattern + breve motivazione). "
        "Non ripetere prosa da segni clinici (ROT, Lasègue, dump test). "
        "Vietati HPI/«riferisce», ADL/P3, piano e assessment. "
        "Seed da extract_exam + note operatore; DS compilate in modo deterministico "
        "(stesso input → stessa lista). Vedi docs/NOTE_ESAME_DS_TART.md."
    )


# ---------------------------------------------------------------------------
# Split / filtri
# ---------------------------------------------------------------------------


def _split_lines(raw: Any) -> List[str]:
    out: List[str] = []
    if raw is None or raw == "":
        return out
    if isinstance(raw, list):
        for x in raw:
            out.extend(_split_lines(x))
        return out
    s = str(raw).strip()
    if not s:
        return out
    if "\n" in s:
        for ln in s.splitlines():
            t = ln.strip(" -•*\t")
            if t:
                out.append(t)
        return out
    # Prosa senza newline: spezza su fine frase — MAI su «:» (Distretto: dettaglio).
    for piece in re.split(r"(?<=[.;])\s+", s):
        t = piece.strip(" -•*\t")
        if t:
            out.append(t)
    return out


def _norm_key(line: str) -> str:
    return re.sub(r"\s+", " ", str(line or "")).strip().lower().rstrip(".")


def riga_ammessa_in_note_esame(line: str) -> bool:
    """
    Filtro IN/OUT leggero pre-compile.

    Conservativo: drop leak S/piano, comandi d'esame e pile imaging/diagnosi
    non da palpazione/test; il parse DS fa il resto.
    """
    s = str(line or "").strip()
    if not s or len(s) < 4:
        return False
    if _RX_S_LEAK.search(s):
        return False
    if re.search(r"(?i)^(?:termine|contesto)\s*:", s):
        return False
    if re.search(r"(?i)decubito\s+(?:supino|prono)|paziente\s+esaminat", s):
        return False
    # Exam-cmd / Manovra wrappers and imaging dumps are not DS-acquisition seeds.
    try:
        from core.soap_o_loop_clean import (
            detect_exam_cmd_mash,
            detect_imaging_diag_dump,
            detect_manovra_esame_mash,
        )

        if detect_exam_cmd_mash(s) or detect_manovra_esame_mash(s):
            # Pure instruction lines → out; mixed with findings still fail-loud here
            # (operator should Pulisci testo O first). Reject if no finding density.
            if not _RX_FINDING_SIGNAL.search(s):
                return False
            if re.search(r"(?i)^\s*(?:[-*•]\s*)?(?:manovra\s+d['\u2019]?esame|stendi|distendi|spingi)\b", s):
                return False
        if detect_imaging_diag_dump(s) and not _RX_FINDING_SIGNAL.search(
            re.sub(
                r"(?i)\b(?:ernie?\s+discal\w*|ernia\s+discale|compressione\s+(?:della\s+)?"
                r"radice|disidratazione\s+discale|(?:protrus\w*|estrus\w*)\s+discal\w*)\b",
                " ",
                s,
            )
        ):
            return False
    except Exception:
        pass
    return True


def resolve_fonti_seed_ds(
    soap: Optional[Dict[str, Any]] = None,
    *,
    grezzo: str = "",
    note_operatore: str = "",
) -> Tuple[str, str]:
    """Risolve (grezzo dialogo, note operatore) da args + metadati soap."""
    g = str(grezzo or "").strip()
    n = str(note_operatore or "").strip()
    if isinstance(soap, dict):
        if not g:
            g = str(
                soap.get("_trascrizione_riferimento")
                or soap.get("_testo_colloquio_grezzo")
                or soap.get("testo_colloquio_grezzo")
                or ""
            ).strip()
        if not n:
            n = str(
                soap.get("note_operatore")
                or soap.get("_note_operatore")
                or soap.get("note_cliniche")
                or ""
            ).strip()
    if g:
        try:
            from core.acquisizione_sessione import split_analisi_grezzo_e_note

            dialogo, notes_split = split_analisi_grezzo_e_note(g)
            if notes_split:
                if not n:
                    n = notes_split.strip()
                if dialogo:
                    g = dialogo.strip()
        except Exception:
            pass
    return g, n


# ---------------------------------------------------------------------------
# Seed da extract_exam + note_operatore
# ---------------------------------------------------------------------------


def _lat_it(laterality: Any) -> str:
    v = getattr(laterality, "value", None) or str(laterality or "")
    v = str(v).strip().lower()
    if v in ("right", "dx", "destra"):
        return "destra"
    if v in ("left", "sx", "sinistra", "sn"):
        return "sinistra"
    if v in ("bilateral", "bilaterale"):
        return "bilaterale"
    return ""


def _line_from_exam_fact(fact: Any) -> str:
    """ClinicalFact O tipizzato → riga «Distretto: …» o label compatta."""
    try:
        from core.soap_strangler.schema import FactDest, FactKind, FactSource
    except Exception:
        return ""

    kind = getattr(fact, "kind", None)
    dest = getattr(fact, "dest", None)
    source = getattr(fact, "source", None)
    if dest in (FactDest.IGNORE, FactDest.S, FactDest.A, FactDest.P):
        return ""
    if kind not in (
        FactKind.TEST,
        FactKind.PALPATION,
        FactKind.FINDING,
        FactKind.LIMITATION,
    ):
        return ""
    if source == FactSource.PAZIENTE:
        return ""

    lab = re.sub(
        r"\s+", " ", str(getattr(fact, "label", None) or getattr(fact, "text_norm", None) or "")
    ).strip()
    if not lab or not riga_ammessa_in_note_esame(lab):
        return ""
    # FINDING generici senza segnale clinico → skip (anti-dump)
    if kind == FactKind.FINDING and not _RX_FINDING_SIGNAL.search(lab):
        if not getattr(fact, "anatomy_ref", None):
            return ""

    anat = ""
    ref = str(getattr(fact, "anatomy_ref", None) or "").strip()
    if ref:
        try:
            from core.soap_strangler.anatomy import label_it

            anat = str(label_it(ref) or ref).strip()
        except Exception:
            anat = ref
    lat = _lat_it(getattr(fact, "laterality", None))
    if lat and re.search(r"(?i)\b(?:dx|sx|destr|sinistr|destra|sinistra|bilat)", lab):
        lat = ""
    if anat and anat.lower() not in lab.lower():
        prefix = f"{anat} {lat}".strip() if lat else anat
        return f"{prefix}: {lab}"
    return lab


def collect_seed_note_esame_lines(
    grezzo: str = "",
    note_operatore: str = "",
) -> List[str]:
    """
    Estrae righe note d'esame stabili da grezzo clinico + note operatore.

    Usa ``extract_exam`` / fatti clinico; ignora HPI e dest non-O.
    """
    g = str(grezzo or "").strip()
    n = str(note_operatore or "").strip()
    lines: List[str] = []
    seen: set = set()

    def _add(line: str) -> None:
        s = str(line or "").strip()
        if not s or not riga_ammessa_in_note_esame(s):
            return
        k = _norm_key(s)
        if not k or k in seen:
            return
        seen.add(k)
        lines.append(s)

    # 1) Marker tipizzati sul dialogo / grezzo (test, palp, ROM in seduta)
    if g and len(g) >= 20:
        try:
            from core.soap_strangler.extract_exam import extract_exam_treatment_facts

            for f in extract_exam_treatment_facts(g):
                _add(_line_from_exam_fact(f))
        except Exception:
            pass

    # 2) Note operatore + segmenti ⟦clinico⟧ (autorità primaria)
    if n or (g and ("⟦" in g or "CLINICO" in g.upper() or "mic:" in g.lower())):
        try:
            from core.soap_strangler.extract_clinico_narrative import (
                extract_facts_from_clinico_sources,
            )

            for f in extract_facts_from_clinico_sources(g, note_cliniche=n):
                _add(_line_from_exam_fact(f))
        except Exception:
            pass
        if n and len(n) >= 8:
            try:
                from core.soap_strangler.extract_exam import extract_exam_treatment_facts

                for f in extract_exam_treatment_facts(n):
                    _add(_line_from_exam_fact(f))
            except Exception:
                pass

    # 3) Fallback: bullet grezzi delle note operatore con segnale clinico
    if n:
        for ln in _split_lines(n):
            if _RX_FINDING_SIGNAL.search(ln) and riga_ammessa_in_note_esame(ln):
                _add(ln)

    # Canonicalizza Distretto:
    out: List[str] = []
    try:
        from core.ds_da_note_esame import canonicalizza_riga_nota_esame

        for ln in lines:
            out.append(canonicalizza_riga_nota_esame(ln) or ln)
    except Exception:
        out = list(lines)

    uniq: List[str] = []
    seen2: set = set()
    for ln in out:
        k = _norm_key(ln)
        if not k or k in seen2:
            continue
        seen2.add(k)
        uniq.append(ln)
        if len(uniq) >= _SEED_MAX_LINES:
            break
    uniq.sort(key=_norm_key)
    return uniq


# ---------------------------------------------------------------------------
# Anti-wipe / attestazione / fingerprint domini (524-class)
# ---------------------------------------------------------------------------


def exam_domains_from_text(text: str) -> Set[str]:
    """Insieme di token dominio anatomico/strutturale da una riga o blob."""
    return {m.group(0).lower() for m in _RX_EXAM_DOMAIN.finditer(str(text or ""))}


def fingerprint_exam_domains(lines: Sequence[str]) -> str:
    """
    Metric documentata anti-collapse: domini esame attestati (sorted, uno per riga).

    Confrontabile tra seed, harvest O e set DS (via note/nodo).
    """
    doms: Set[str] = set()
    for ln in lines or []:
        doms |= exam_domains_from_text(ln)
    return "\n".join(sorted(doms))


def _corpus_fonti_esame(grezzo: str = "", note_operatore: str = "") -> str:
    return f"{grezzo or ''}\n{note_operatore or ''}".lower()


def finding_line_attested_in_fonti(
    line: str,
    grezzo: str = "",
    note_operatore: str = "",
) -> bool:
    """
    True se la riga harvest è evidence-gated sul grezzo/note (mai inventare).

    Richiede segnale finding + almeno un dominio (se presente) nel corpus fonti;
    token distintivi della riga devono comparire nel grezzo/note.
    """
    s = str(line or "").strip()
    if not s or not riga_ammessa_in_note_esame(s):
        return False
    corpus = _corpus_fonti_esame(grezzo, note_operatore)
    if len(corpus.strip()) < 20:
        return False
    has_signal = bool(_RX_FINDING_SIGNAL.search(s))
    if not has_signal:
        try:
            from core.ds_da_note_esame import (
                canonicalizza_riga_nota_esame,
                parse_riga_nota_esame,
            )

            has_signal = bool(parse_riga_nota_esame(canonicalizza_riga_nota_esame(s)))
        except Exception:
            has_signal = False
    if not has_signal:
        return False
    domains = exam_domains_from_text(s)
    if domains and not any(d in corpus for d in domains):
        return False
    tokens = [
        t
        for t in re.findall(r"[a-zàèéìòù]{5,}", s.lower())
        if t not in _ATTEST_STOP
    ]
    if not tokens:
        return bool(domains) and any(d in corpus for d in domains)
    hits = sum(1 for t in tokens if t in corpus)
    need = 1 if len(tokens) <= 2 else 2
    return hits >= need


def filter_harvest_attested(
    lines: Sequence[str],
    grezzo: str = "",
    note_operatore: str = "",
) -> List[str]:
    """Harvest O filtrato: solo finding attestati in grezzo/note; no HPI puro."""
    out: List[str] = []
    seen: set = set()
    for ln in lines or []:
        if not finding_line_attested_in_fonti(ln, grezzo, note_operatore):
            continue
        k = _norm_key(ln)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(str(ln).strip())
    out.sort(key=_norm_key)
    return out


def _union_note_lines(*groups: Sequence[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for group in groups:
        for ln in group or []:
            s = str(ln or "").strip()
            if not s or not riga_ammessa_in_note_esame(s):
                continue
            k = _norm_key(s)
            if not k or k in seen:
                continue
            seen.add(k)
            out.append(s)
            if len(out) >= _SEED_MAX_LINES:
                break
        if len(out) >= _SEED_MAX_LINES:
            break
    try:
        from core.ds_da_note_esame import canonicalizza_riga_nota_esame

        out = [canonicalizza_riga_nota_esame(x) or x for x in out]
    except Exception:
        pass
    uniq: List[str] = []
    seen2: set = set()
    for ln in out:
        k = _norm_key(ln)
        if not k or k in seen2:
            continue
        seen2.add(k)
        uniq.append(ln)
    uniq.sort(key=_norm_key)
    return uniq


def seed_is_strictly_thinner(
    seed_lines: Sequence[str],
    attested_harvest: Sequence[str],
) -> bool:
    """
    True se seed (righe o domini) è strettamente più magro dell'harvest attestato.

    Metrica: confronti ``len(lines)`` e ``fingerprint_exam_domains`` (cardinalità).
    """
    seed = [str(x).strip() for x in (seed_lines or []) if str(x).strip()]
    harv = [str(x).strip() for x in (attested_harvest or []) if str(x).strip()]
    if not harv:
        return False
    if not seed:
        return True
    seed_doms = {d for d in fingerprint_exam_domains(seed).splitlines() if d}
    harv_doms = {d for d in fingerprint_exam_domains(harv).splitlines() if d}
    if harv_doms and len(seed_doms) < len(harv_doms):
        return True
    if len(seed) < len(harv) and (
        not seed_doms or len(seed_doms) <= len(harv_doms)
    ):
        return True
    return False


def count_ds_note_esame(soap: Dict[str, Any]) -> int:
    """Conteggio DS autorità note_esame_tart (+ manuali operatore)."""
    if not isinstance(soap, dict):
        return 0
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return 0
    n = 0
    for item in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(item, dict):
            continue
        orig = str(item.get("origine") or "").strip().lower()
        if orig and orig != ORIGINE_DS_STABILE:
            if orig not in ("manuale", "manuale_operatore", "operatore"):
                continue
        if str(item.get("nodo_specifico") or item.get("nodo") or "").strip():
            n += 1
    return n


def ds_collapse_vs_attested(
    ds_count: int,
    attested_domain_n: int,
    *,
    attested_line_n: int = 0,
) -> bool:
    """
    Invariante: DS non devono collassare rispetto ai domini esame attestati.

    Collapse (524-class) se domini attestati ≥3 e
    ``ds_count <= max(1, attested_domain_n // 2)``, oppure se harvest attestato
    ≥4 righe e DS ≤ metà (floor 1). Es.: 2 DS vs 5 domini → collapse.
    """
    if attested_domain_n >= 3 and ds_count <= max(1, attested_domain_n // 2):
        return True
    if attested_line_n >= 4 and ds_count <= max(1, attested_line_n // 2):
        return True
    return False


# --- ANTI-BLOB (2026-11-30) -------------------------------------------------
# Il ping-pong note<->segni con dedup solo letterale gonfiava
# `osservazioni_esame` fino a centinaia di KB (analisi 920: 571K) piantando
# il gate a ogni salvataggio. Qui: tetto riga, tetto righe, dedup parafrasi.
_NOTE_RIGA_MAX_CHARS = 1500
_NOTE_MAX_RIGHE = 48
_NOTE_MAX_CHARS = 24000


def _fuzzy_stessa_riga(a: str, b: str) -> bool:
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.90


def potatura_note_esame_anti_blob(objective: Dict[str, Any]) -> bool:
    """Igiene di ``osservazioni_esame``: fuori righe blob, duplicati, parafrasi."""
    if not isinstance(objective, dict):
        return False
    righe = _split_lines(objective.get("osservazioni_esame"))
    if not righe:
        return False
    out: List[str] = []
    viste: set = set()
    blob = 0
    changed = False
    for ln in righe:
        s = str(ln or "").strip()
        if not s:
            continue
        if len(s) > _NOTE_RIGA_MAX_CHARS:
            blob += 1
            changed = True
            continue
        k = _norm_key(s)
        if not k or k in viste:
            continue
        if any(_fuzzy_stessa_riga(k, _norm_key(x)) for x in out[-24:]):
            changed = True
            continue
        viste.add(k)
        out.append(s)
        if len(out) >= _NOTE_MAX_RIGHE:
            changed = True
            break
    if changed:
        logger.warning(
            "NOTE_ESAME_ANTI_BLOB: righe %d->%d, blob>1500char scartate=%d",
            len(righe), len(out), blob,
        )
    tot = sum(len(x) for x in out)
    if tot > _NOTE_MAX_CHARS:
        keep, acc = [], 0
        for x in out:
            if acc + len(x) > _NOTE_MAX_CHARS:
                break
            keep.append(x)
            acc += len(x)
        out = keep
        changed = True
        logger.warning("NOTE_ESAME_ANTI_BLOB: tetto totale %d char applicato", _NOTE_MAX_CHARS)
    if changed:
        objective["osservazioni_esame"] = out
    return bool(changed)


def seed_note_esame_da_extract(
    objective: Dict[str, Any],
    *,
    grezzo: str = "",
    note_operatore: str = "",
    replace_authority: bool = True,
) -> int:
    """
    Scrive in ``osservazioni_esame`` i finding seedati da grezzo+note.

    Con ``replace_authority=True`` (default se ci sono seed lines): sostituisce
    l'autorità note con il set seed (chiude varianza Gemini tra ri-analisi),
    **salvo anti-wipe**: se seed è strettamente più magro dell'harvest O già
    presente e grezzo/note attestano quei finding → merge/union (mai HPI, mai inventare).
    Ritorna il numero di righe scritte in autorità (seed o merge).
    """
    if not isinstance(objective, dict):
        return 0
    seed_lines = collect_seed_note_esame_lines(grezzo, note_operatore)
    if not seed_lines:
        return 0

    # Snapshot harvest pre-wipe (tutte le chiavi O exam-like).
    harvest_pre = harvest_finding_esame_lines(objective)
    attested = filter_harvest_attested(
        harvest_pre, grezzo=grezzo, note_operatore=note_operatore
    )
    objective["_note_esame_harvest_pre_n"] = len(harvest_pre)
    objective["_note_esame_harvest_attested_n"] = len(attested)
    objective["_note_esame_harvest_domains"] = fingerprint_exam_domains(attested)

    anti_wipe = False
    if replace_authority:
        if seed_is_strictly_thinner(seed_lines, attested):
            merged = _union_note_lines(seed_lines, attested)
            objective["osservazioni_esame"] = merged
            anti_wipe = True
            logger.warning(
                "NOTE_ESAME_ANTI_WIPE: seed=%s < harvest_attestato=%s (domini seed=%s vs %s) → merge",
                len(seed_lines),
                len(attested),
                len(fingerprint_exam_domains(seed_lines).splitlines()),
                len(fingerprint_exam_domains(attested).splitlines()),
            )
        else:
            objective["osservazioni_esame"] = list(seed_lines)
    else:
        existing = _split_lines(objective.get("osservazioni_esame"))
        objective["osservazioni_esame"] = _union_note_lines(existing, seed_lines)

    final_lines = _split_lines(objective.get("osservazioni_esame"))
    objective["_note_esame_seed_n"] = len(seed_lines)
    objective["_note_esame_seed_authority"] = bool(replace_authority) and not anti_wipe
    objective["_note_esame_anti_wipe"] = anti_wipe
    objective["_note_esame_authority_n"] = len(final_lines)
    return len(final_lines)


# ---------------------------------------------------------------------------
# Harvest / materialize
# ---------------------------------------------------------------------------


def harvest_finding_esame_lines(
    objective: Dict[str, Any],
    *,
    keys: Optional[Sequence[str]] = None,
) -> List[str]:
    """
    Raccoglie candidati finding dalle chiavi harvest.
    Ordine stabile (sorted by norm key).
    """
    if not isinstance(objective, dict):
        return []
    use_keys = tuple(keys) if keys is not None else NOTE_ESAME_HARVEST_KEYS
    seen: set = set()
    raw_lines: List[str] = []
    for key in use_keys:
        if key not in objective:
            continue
        for ln in _split_lines(objective.get(key)):
            if not riga_ammessa_in_note_esame(ln):
                continue
            key_l = key.lower()
            if key_l not in ("osservazioni_esame",):
                has_signal = bool(_RX_FINDING_SIGNAL.search(ln))
                # lim/segni: ammetti anche se il parser DS riconosce la riga
                # (ex-P3 ROM/apertura bocca senza keyword harvest).
                parse_ok = False
                if not has_signal and key_l in (
                    "limitazioni_funzionali",
                    "segni_clinici",
                ):
                    try:
                        from core.ds_da_note_esame import (
                            canonicalizza_riga_nota_esame,
                            parse_riga_nota_esame,
                        )

                        parse_ok = bool(
                            parse_riga_nota_esame(canonicalizza_riga_nota_esame(ln))
                        )
                    except Exception:
                        parse_ok = False
                if not has_signal and not parse_ok:
                    continue
            k = _norm_key(ln)
            if not k or k in seen:
                continue
            seen.add(k)
            raw_lines.append(ln)
            if len(raw_lines) >= _HARVEST_MAX_LINES:
                break
        if len(raw_lines) >= _HARVEST_MAX_LINES:
            break
    raw_lines.sort(key=_norm_key)
    return raw_lines


def materializza_note_esame_canoniche(
    objective: Dict[str, Any],
    *,
    merge_existing: bool = True,
    keys: Optional[Sequence[str]] = None,
) -> int:
    """
    Scrive in ``osservazioni_esame`` i finding harvestati (dedupe + sort).

    Non svuota Palpazione/Movimenti (resti per UI); l'autorità DS è solo sulle note.
    """
    if not isinstance(objective, dict):
        return 0
    harvested = harvest_finding_esame_lines(objective, keys=keys)
    if merge_existing:
        existing = _split_lines(objective.get("osservazioni_esame"))
        seen = {_norm_key(x) for x in existing}
        for ln in harvested:
            if len(str(ln or '')) > _NOTE_RIGA_MAX_CHARS:
                continue  # anti-blob
            k = _norm_key(ln)
            if k and k not in seen:
                existing.append(ln)
                seen.add(k)
        lines = sorted(existing, key=_norm_key)
    else:
        lines = harvested
    try:
        from core.ds_da_note_esame import canonicalizza_riga_nota_esame

        lines = [canonicalizza_riga_nota_esame(x) for x in lines if x]
    except Exception:
        pass
    uniq: List[str] = []
    seen2: set = set()
    for ln in lines:
        k = _norm_key(ln)
        if not k or k in seen2:
            continue
        seen2.add(k)
        uniq.append(ln)
    prev = _split_lines(objective.get("osservazioni_esame"))
    objective["osservazioni_esame"] = uniq
    return max(0, len(uniq) - len(prev))


# ---------------------------------------------------------------------------
# Fingerprint / allinea / gate
# ---------------------------------------------------------------------------


def fingerprint_ds_stabile(soap: Dict[str, Any]) -> str:
    """
    Fingerprint delle sole DS da note d'esame (selezione palpatoria stabile).

    Esclude Sospettate anamnestiche / rumore Gemini.
    """
    if not isinstance(soap, dict):
        return ""
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return ""
    rows: List[str] = []
    for item in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(item, dict):
            continue
        orig = str(item.get("origine") or "").strip().lower()
        if orig and orig != ORIGINE_DS_STABILE:
            if orig not in ("manuale", "manuale_operatore", "operatore"):
                continue
        nodo = str(item.get("nodo_specifico") or item.get("nodo") or "").strip().lower()
        if not nodo:
            continue
        tart = item.get("tart") if isinstance(item.get("tart"), dict) else {}
        t_vals = []
        for k in ("T", "A", "R", "Tenderness"):
            try:
                t_vals.append(str(int(tart.get(k, 0) or 0)))
            except (TypeError, ValueError):
                t_vals.append("0")
        rows.append(f"{nodo}|{'/'.join(t_vals)}|{orig or ORIGINE_DS_STABILE}")
    return "\n".join(sorted(rows))


def _sync_ds_into_soap(
    soap: Dict[str, Any],
    obj: Dict[str, Any],
    *,
    master_df: Any = None,
    materialize: bool = True,
) -> Dict[str, Any]:
    """Sync note→DS e riporta objective sul soap caller."""
    try:
        from core.ds_da_note_esame import (
            load_master_df_default,
            sync_osservazioni_esame_a_disfunzioni_somatiche,
        )

        df = master_df if master_df is not None else load_master_df_default()
        synced = sync_osservazioni_esame_a_disfunzioni_somatiche(
            soap, master_df=df, promuovi_in_note=not materialize
        )
        if isinstance(synced, dict) and isinstance(synced.get("objective"), dict):
            new_obj = synced["objective"]
            if isinstance(obj, dict) and obj is not new_obj:
                obj.clear()
                obj.update(new_obj)
                soap["objective"] = obj
                if "obiettivo" in soap:
                    soap["obiettivo"] = obj
            else:
                soap["objective"] = new_obj
                if "obiettivo" in soap:
                    soap["obiettivo"] = new_obj
            return soap
        return synced if isinstance(synced, dict) else soap
    except Exception:
        return soap


def gate_ds_anti_collapse(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    note_operatore: str = "",
    master_df: Any = None,
    materialize: bool = True,
    attested_lines: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """
    Invariante post-sync: se il set DS collassa rispetto ai finding attestati
    in grezzo/O → warn + recover (union note + re-sync una volta).

    Metrica: ``fingerprint_exam_domains`` / conteggi documentati su objective
    (``_note_esame_anti_collapse``).
    """
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return soap

    potatura_note_esame_anti_blob(obj)

    g, n = resolve_fonti_seed_ds(soap, grezzo=grezzo, note_operatore=note_operatore)
    lines = list(attested_lines) if attested_lines is not None else []
    if not lines:
        # Ricostruisci candidati: harvest attuale + note SSOT + seed da fonti.
        harv = harvest_finding_esame_lines(obj)
        seed_l = collect_seed_note_esame_lines(g, n) if (g or n) else []
        lines = filter_harvest_attested(
            _union_note_lines(harv, seed_l, _split_lines(obj.get("osservazioni_esame"))),
            grezzo=g,
            note_operatore=n,
        )
    dom_fp = fingerprint_exam_domains(lines)
    dom_n = len([x for x in dom_fp.splitlines() if x])
    ds_n = count_ds_note_esame(soap)
    collapsed = ds_collapse_vs_attested(ds_n, dom_n, attested_line_n=len(lines))
    meta = {
        "ds_n": ds_n,
        "attested_line_n": len(lines),
        "attested_domain_n": dom_n,
        "attested_domains": dom_fp,
        "collapsed": collapsed,
        "recovered": False,
    }
    if not collapsed:
        obj["_note_esame_anti_collapse"] = meta
        return soap

    logger.warning(
        "NOTE_ESAME_DS_COLLAPSE: ds=%s << attested_lines=%s domains=%s → recover merge",
        ds_n,
        len(lines),
        dom_n,
    )
    try:
        merged = _union_note_lines(_split_lines(obj.get("osservazioni_esame")), lines)
        obj["osservazioni_esame"] = merged
        if materialize:
            materializza_note_esame_canoniche(
                obj, merge_existing=True, keys=NOTE_ESAME_SSOT_KEYS
            )
            try:
                from core.ds_da_note_esame import (
                    CONFLUISCI_LIM_SEGNI_KEYS,
                    confluisci_reperti_funzionali_in_note_esame,
                )

                confluisci_reperti_funzionali_in_note_esame(
                    obj, keys=CONFLUISCI_LIM_SEGNI_KEYS
                )
            except Exception:
                pass
        soap = _sync_ds_into_soap(
            soap, obj, master_df=master_df, materialize=materialize
        )
        obj = soap.get("objective") or soap.get("obiettivo") or obj
        meta["recovered"] = True
        meta["ds_n_after"] = count_ds_note_esame(soap)
        meta["collapsed_after"] = ds_collapse_vs_attested(
            meta["ds_n_after"],
            dom_n,
            attested_line_n=len(lines),
        )
        if isinstance(obj, dict):
            obj["_note_esame_anti_collapse"] = meta
    except Exception as exc:
        meta["recover_error"] = str(exc)[:200]
        obj["_note_esame_anti_collapse"] = meta
    return soap


def allinea_ds_stabile(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
    materialize: bool = True,
    grezzo: str = "",
    note_operatore: str = "",
    seed: bool = True,
) -> Dict[str, Any]:
    """
    Entry point stabilità:
      seed (extract_exam + note_operatore) → note canoniche → sync note→DS
      → gate anti-collapse (warn+recover).

    Con fonti seed presenti e seed non vuoto: autorità = seed (no alias Gemini),
    con merge anti-wipe se harvest O attestato è più ricco.
    Senza seed: harvest da tutte le chiavi O (legacy).
    """
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return soap

    potatura_note_esame_anti_blob(obj)

    g, n = resolve_fonti_seed_ds(soap, grezzo=grezzo, note_operatore=note_operatore)
    if g and not str(soap.get("_trascrizione_riferimento") or "").strip():
        soap["_trascrizione_riferimento"] = g[:200000]
    if n and not str(soap.get("note_operatore") or "").strip():
        soap["note_operatore"] = n

    # Snapshot harvest attestato PRIMA del seed/replace (per gate e anti-wipe).
    attested_pre = filter_harvest_attested(
        harvest_finding_esame_lines(obj),
        grezzo=g,
        note_operatore=n,
    )

    seeded_n = 0
    if seed and (g or n):
        try:
            seeded_n = seed_note_esame_da_extract(
                obj, grezzo=g, note_operatore=n, replace_authority=True
            )
        except Exception:
            seeded_n = 0

    if materialize:
        try:
            if seeded_n > 0:
                # Seed/merge = autorità: solo SSOT note; no Palpazione Gemini blind.
                materializza_note_esame_canoniche(
                    obj, merge_existing=True, keys=NOTE_ESAME_SSOT_KEYS
                )
            else:
                materializza_note_esame_canoniche(obj, merge_existing=True)
        except Exception:
            pass
        # Dopo seed/replace: ripristina lim/segni strutturali (ex-P3 ROM/valgismo/
        # apertura bocca) in note→DS. Mai Palpazione/Movimenti Gemini (varianza).
        try:
            from core.ds_da_note_esame import (
                CONFLUISCI_LIM_SEGNI_KEYS,
                confluisci_reperti_funzionali_in_note_esame,
            )

            confluisci_reperti_funzionali_in_note_esame(
                obj, keys=CONFLUISCI_LIM_SEGNI_KEYS
            )
        except Exception:
            pass

    soap = _sync_ds_into_soap(
        soap, obj, master_df=master_df, materialize=materialize
    )
    # Gate: se DS collassa vs harvest fingerprint attestato → recover.
    attested_for_gate = attested_pre
    if isinstance(soap.get("objective"), dict):
        # Arricchisci con seed attuale (post-extract) se più informativo.
        try:
            seed_now = collect_seed_note_esame_lines(g, n) if (g or n) else []
            attested_for_gate = filter_harvest_attested(
                _union_note_lines(attested_pre, seed_now),
                grezzo=g,
                note_operatore=n,
            )
        except Exception:
            attested_for_gate = attested_pre
    return gate_ds_anti_collapse(
        soap,
        grezzo=g,
        note_operatore=n,
        master_df=master_df,
        materialize=materialize,
        attested_lines=attested_for_gate,
    )


def assert_ds_idempotente(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
    grezzo: str = "",
    note_operatore: str = "",
) -> str:
    """Esegue allinea ×2 e ritorna il fingerprint; AssertionError se diverge."""
    s1 = allinea_ds_stabile(
        copy.deepcopy(soap),
        master_df=master_df,
        grezzo=grezzo,
        note_operatore=note_operatore,
    )
    fp1 = fingerprint_ds_stabile(s1)
    s2 = allinea_ds_stabile(
        copy.deepcopy(s1),
        master_df=master_df,
        grezzo=grezzo,
        note_operatore=note_operatore,
    )
    fp2 = fingerprint_ds_stabile(s2)
    if fp1 != fp2:
        raise AssertionError(
            f"DS non idempotenti:\n--- run1 ---\n{fp1}\n--- run2 ---\n{fp2}"
        )
    return fp1


def verifica_ds_stabile_su_fonti(
    grezzo: str,
    note_operatore: str = "",
    *,
    objective_variants: Optional[Sequence[Dict[str, Any]]] = None,
    master_df: Any = None,
) -> str:
    """
    Gate fingerprint: stesso grezzo+note → stesso set DS su ≥1 varianti O Gemini
    e su due passate allinea. Ritorna il fingerprint canonico; solleva AssertionError.
    """
    variants = list(objective_variants) if objective_variants else [{}]
    if len(variants) < 1:
        variants = [{}]
    fps: List[str] = []
    for i, obj_extra in enumerate(variants):
        base_obj = {
            "osservazioni_esame": [],
            "segni_clinici": "",
            "limitazioni_funzionali": "",
            "disfunzioni_somatiche": [],
        }
        if isinstance(obj_extra, dict):
            base_obj.update(copy.deepcopy(obj_extra))
        soap = {
            "objective": base_obj,
            "_trascrizione_riferimento": str(grezzo or "")[:200000],
            "note_operatore": str(note_operatore or ""),
        }
        fp = assert_ds_idempotente(
            soap,
            master_df=master_df,
            grezzo=grezzo,
            note_operatore=note_operatore,
        )
        fps.append(fp)
    canon = fps[0]
    for i, fp in enumerate(fps[1:], start=1):
        if fp != canon:
            raise AssertionError(
                f"DS_STABILITY: variante O[{i}] diverge dal seed:\n"
                f"--- canon ---\n{canon}\n--- var[{i}] ---\n{fp}"
            )
    return canon
