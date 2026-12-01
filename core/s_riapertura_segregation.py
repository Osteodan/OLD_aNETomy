# -*- coding: utf-8 -*-
"""
Segregazione APR / filone precedente per riapertura piano
(``nuova_valutazione`` / ``riattivazione_da_manutenzione``).

Contratto clinico:
  - Motivo di **oggi** → ``descrizione_sintomi`` (lead S).
  - APR stabile (interventi, patologie, terapie croniche) → ``storia_clinica``.
  - Filone della seduta precedente → sezione Motivazioni percorso (archivio breve),
    **non** mashup negli atomi APR né lead S né «invariati» finti.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_RX_EPISODIO_ACUTO_PREGRESSO = re.compile(
    r"(?i)\b("
    r"ha\s+sperimentato\b|"
    r"blocco\s+lombar|"
    r"rigidit[aà]\s+(?:sul\s+)?lato\s+(?:destr|sinistr)|"
    r"a\s+seguito\s+di\s+un\s+massaggio|"
    r"massaggio\s+(?:thai\s+)?(?:energico|eccessiv)|"
    r"dolore\s+lombar\w*\s+acuto|"
    r"insorto\s+il\s+giorno\s+successivo|"
    r"28\s+dicembre|"
    r"impossibil\w*\s+(?:ad?\s+)?accavall|"
    r"indossare\s+(?:i\s+)?calzin|"
    r"valutato\s+attualmente\s+a\s+\d|"
    r"occasionalmente\s+si\s+ripresenta"
    r")\b"
)

_RX_APR_STABILE = re.compile(
    r"(?i)\b("
    r"intervent\w*|operat\w*|chirurg\w*|protes\w*|artroscop\w*|"
    r"tiroidectom\w*|carcinom\w*|euthyrox|eutirox|levotirox|"
    r"frattur\w*|traum\w*|lca\b|menisc\w*|anni\s+fa|circa\s+\d|"
    r"bruxism\w*|serrament\w*|mal\s+di\s+testa|cefale\w*|emicran\w*|"
    r"digrignament\w*|ipotiroid"
    r")\b"
)

_RX_SPLIT_EPISODIO = re.compile(
    r"(?<=[a-zàèéìòù0-9\)\.])\s+(?=(?:"
    r"(?i:Ha\s+sperimentato|"
    r"Questa\s+condizione|"
    r"Blocco\s+lombar|"
    r"A\s+seguito\s+di\s+(?:un\s+)?massaggio)"
    r"))"
)

_RX_META_ITER_O_N1_A = re.compile(
    r"(?i)\b("
    r"riguardo\s+alle\s+condizioni\s+che\s+hanno\s+motivato|"
    r"iter\s+di\s+indagine|"
    r"motivo\s+di\s+consultazione\s+originale|"
    r"blocco\s+post[\-\s]?massaggio|"
    r"blocco\s+lombar\w*.{0,40}massaggio|"
    r"massaggio.{0,40}(?:blocco|lombar)"
    r")\b"
)

_RX_NOTA_MOTIVO_ORIGINALE = re.compile(
    r"(?i)motivo\s+di\s+consultazione\s+originale|parte\s+dell['\u2019]?iter\s+di\s+indagine"
)


def tipo_seduta_da_soap_o_step1(
    soap: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    if isinstance(soap, dict):
        for k in ("_profilo_percorso_operatore", "_tipo_seduta_percorso"):
            raw = soap.get(k)
            if raw:
                return str(raw).strip().lower()
    if isinstance(step1_parsed, dict):
        for k in (
            "_tipo_seduta_percorso",
            "_profilo_percorso_operatore",
            "_tipo_seduta_percorso_operatore",
        ):
            raw = step1_parsed.get(k)
            if raw:
                return str(raw).strip().lower()
    return ""


def e_profilo_riapertura(tipo: str) -> bool:
    t = str(tipo or "").strip().lower()
    return t in (
        "nuova_valutazione",
        "riattivazione_da_manutenzione",
    )


def prior_era_manutenzione(
    *,
    tipo_precedente: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    profilo_precedente_json: Any = None,
) -> bool:
    """True solo se la seduta precedente era davvero manutenzione preventiva."""
    from core.seduta_percorso_clinico import TipoSedutaPercorso

    if isinstance(tipo_precedente, TipoSedutaPercorso):
        return tipo_precedente == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA
    key = str(tipo_precedente or "").strip().lower()
    if key == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value:
        return True
    if isinstance(step1_parsed, dict):
        if step1_parsed.get("_era_in_manutenzione") in (True, 1, "1", "true", "True"):
            return True
        for k in (
            "_tipo_seduta_precedente",
            "_profilo_tipo_precedente",
            "_tipo_seduta_percorso_precedente",
        ):
            if str(step1_parsed.get(k) or "").strip().lower() == (
                TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value
            ):
                return True
    payload = profilo_precedente_json
    if isinstance(payload, str) and payload.strip():
        try:
            import json

            payload = json.loads(payload)
        except Exception:
            payload = None
    if isinstance(payload, dict):
        raw = payload.get("tipo") or payload.get("_profilo_percorso_operatore")
        if str(raw or "").strip().lower() == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value:
            return True
    return False


def normalizza_riattivazione_senza_manutenzione(
    tipo: Any,
    *,
    tipo_precedente: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    profilo_precedente_json: Any = None,
) -> Any:
    """
    ``riattivazione_da_manutenzione`` → ``nuova_valutazione`` solo se sappiamo
    che la seduta precedente **non** era manutenzione.

    Se il prior è sconosciuto, lascia la scelta operatore (niente remap cieco).
    """
    from core.seduta_percorso_clinico import TipoSedutaPercorso

    raw = tipo
    if isinstance(raw, TipoSedutaPercorso):
        key = raw.value
    else:
        key = str(raw or "").strip().lower()
    if key != TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE.value:
        return tipo

    if prior_era_manutenzione(
        tipo_precedente=tipo_precedente,
        step1_parsed=step1_parsed,
        profilo_precedente_json=profilo_precedente_json,
    ):
        return tipo

    # Evidenza esplicita che il prior NON è manutenzione
    known_non_manut = False
    if isinstance(tipo_precedente, TipoSedutaPercorso):
        known_non_manut = (
            tipo_precedente != TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA
        )
    elif str(tipo_precedente or "").strip():
        known_non_manut = (
            str(tipo_precedente).strip().lower()
            != TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value
        )
    if isinstance(step1_parsed, dict) and not known_non_manut:
        for k in (
            "_tipo_seduta_precedente",
            "_profilo_tipo_precedente",
            "_tipo_seduta_percorso_precedente",
        ):
            raw_p = str(step1_parsed.get(k) or "").strip().lower()
            if raw_p and raw_p != TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value:
                known_non_manut = True
                break
    if isinstance(profilo_precedente_json, (str, dict)) and not known_non_manut:
        payload = profilo_precedente_json
        if isinstance(payload, str) and payload.strip():
            try:
                import json

                payload = json.loads(payload)
            except Exception:
                payload = None
        if isinstance(payload, dict):
            raw_p = str(
                payload.get("tipo") or payload.get("_profilo_percorso_operatore") or ""
            ).strip().lower()
            if raw_p and raw_p != TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value:
                known_non_manut = True

    if not known_non_manut:
        return tipo

    logger.info(
        "remap profilo riattivazione→nuova_valutazione "
        "(prior non era manutenzione_preventiva)"
    )
    if isinstance(raw, TipoSedutaPercorso):
        return TipoSedutaPercorso.NUOVA_VALUTAZIONE
    return TipoSedutaPercorso.NUOVA_VALUTAZIONE.value


def _sintesi_breve_motivo(testo: str, *, max_chars: int = 160) -> str:
    t = re.sub(r"\s+", " ", str(testo or "").strip())
    if not t:
        return ""
    # Prima frase / taglio corto
    m = re.match(r"^(.{20,%d}?)(?:[.!?]|$)" % max_chars, t)
    if m:
        s = m.group(1).strip().rstrip(",;:")
        if len(s) >= 20:
            return s if s.endswith(".") else f"{s}."
    return (t[: max_chars - 1].rstrip() + "…") if len(t) > max_chars else t


def _e_episodio_acuto_pregresso(atom: str) -> bool:
    s = str(atom or "").strip()
    if not s:
        return False
    if not _RX_EPISODIO_ACUTO_PREGRESSO.search(s):
        return False
    # Solo APR stabile (intervento) senza coda acuta → keep
    if _RX_APR_STABILE.search(s) and not _RX_EPISODIO_ACUTO_PREGRESSO.search(
        _RX_SPLIT_EPISODIO.split(s, maxsplit=1)[-1] if _RX_SPLIT_EPISODIO.search(s) else ""
    ):
        # Intervento puro con lateralità: ok
        if not re.search(r"(?i)\b(?:blocco|massaggio|accavall|calzin)\b", s):
            return False
    return True


def _spezza_e_filtra_apr_line(line: str) -> Tuple[List[str], List[str]]:
    """Ritorna (atomi_stabili_kept, frammenti_acuti_archivio)."""
    raw = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -•*")
    if not raw:
        return [], []
    pieces = [p.strip(" ,;") for p in _RX_SPLIT_EPISODIO.split(raw) if p.strip()]
    if len(pieces) <= 1 and _RX_EPISODIO_ACUTO_PREGRESSO.search(raw):
        # Mashup senza split chiaro: se ha anche APR stabile, tieni solo parte stabile
        if _RX_APR_STABILE.search(raw):
            # Taglia dalla prima evidenza acuta
            m = _RX_EPISODIO_ACUTO_PREGRESSO.search(raw)
            if m and m.start() > 20:
                stabile = raw[: m.start()].strip(" ,;.-")
                acuto = raw[m.start() :].strip()
                kept = [stabile] if stabile and _RX_APR_STABILE.search(stabile) else []
                arch = [acuto] if acuto else []
                return kept, arch
        return [], [raw]
    kept: List[str] = []
    arch: List[str] = []
    for p in pieces:
        if _e_episodio_acuto_pregresso(p) and not (
            _RX_APR_STABILE.search(p)
            and not re.search(r"(?i)\b(?:blocco|massaggio|accavall|calzin)\b", p)
        ):
            if _RX_APR_STABILE.search(p) and re.search(
                r"(?i)\b(?:blocco|massaggio|accavall)\b", p
            ):
                m = _RX_EPISODIO_ACUTO_PREGRESSO.search(p)
                if m and m.start() > 15:
                    st = p[: m.start()].strip(" ,;.-")
                    if st and _RX_APR_STABILE.search(st):
                        kept.append(st)
                    arch.append(p[m.start() :].strip())
                    continue
            arch.append(p)
        else:
            kept.append(p)
    return kept, arch


def _motivo_prior_da_soap(previous_soap: Optional[Dict[str, Any]]) -> str:
    if not isinstance(previous_soap, dict):
        return ""
    sub = previous_soap.get("subjective") or {}
    if not isinstance(sub, dict):
        return ""
    return str(sub.get("descrizione_sintomi") or "").strip()


def scrub_storia_riapertura_da_filone_precedente(
    storia: str,
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    motivo_seduta_precedente: str = "",
) -> Tuple[str, bool]:
    """
    Spezza mashup APR+episodio acuto prior; archivia il filone precedente in Motivazioni.
    """
    raw = str(storia or "").replace("\r\n", "\n")
    if not raw.strip():
        return raw, False

    motivo_prev = (motivo_seduta_precedente or "").strip() or _motivo_prior_da_soap(
        previous_soap
    )
    sintesi = _sintesi_breve_motivo(motivo_prev) if motivo_prev else ""

    out_lines: List[str] = []
    archivio_bits: List[str] = []
    changed = False
    for line in raw.split("\n"):
        stripped = line.strip()
        if not stripped:
            out_lines.append("")
            continue
        if stripped.startswith("###"):
            out_lines.append(stripped)
            continue
        bullet = bool(re.match(r"^[-•*]\s+", stripped))
        core = re.sub(r"^[-•*]\s*", "", stripped).strip()
        kept, arch = _spezza_e_filtra_apr_line(core)
        if arch:
            changed = True
            archivio_bits.extend(arch)
        if not kept:
            if arch:
                continue
            out_lines.append(stripped)
            continue
        if len(kept) != 1 or kept[0] != core:
            changed = True
        for k in kept:
            out_lines.append(f"- {k}" if bullet or len(kept) > 1 else k)

    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()

    # Integra archivio Motivazioni se abbiamo sintesi prior o frammenti acuti
    need_arch = bool(sintesi) or bool(archivio_bits)
    if need_arch:
        try:
            from core.seduta_percorso_clinico import (
                estrai_motivazioni_da_storia,
                inserisci_sezione_motivazioni,
                sezione_storia_motivazioni_percorso,
            )

            existing = estrai_motivazioni_da_storia(text)
            bullets: List[str] = list(existing)
            label = sintesi or _sintesi_breve_motivo(" ".join(archivio_bits[:2]))
            if label:
                arch_line = f"Seduta precedente (archivio / non motivo odierno): {label}"
                if not any(
                    "archivio" in b.lower() and label[:40].lower() in b.lower()
                    for b in bullets
                ):
                    bullets.append(arch_line)
                    changed = True
            if bullets:
                sec = sezione_storia_motivazioni_percorso(bullets[:14])
                # Rimuovi eventuali frammenti acuti ancora in APR se finiti in remota
                text = inserisci_sezione_motivazioni(text, sec)
        except Exception as e:
            logger.debug("archivio motivazioni riapertura skip: %s", e)

    return (text if text else raw), changed


def strip_filone_precedente_da_descrizione(
    descrizione: str,
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Tuple[str, bool]:
    """
    Rimuove dalla S odierna frasi che sono solo dump del motivo N-1
    (salvo citazione esplicita nel grezzo di oggi) e template meta-iter.
    """
    text = str(descrizione or "").strip()
    if not text:
        return text, False
    changed = False
    try:
        from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

        cleaned = rimuovi_meta_iter_da_sintomi(text)
        if cleaned != text:
            text = cleaned
            changed = True
    except Exception:
        pass
    prior = _motivo_prior_da_soap(previous_soap)
    if len(prior) < 40:
        return text, changed
    g = str(grezzo or "")
    # Marker tipici del filone N-1 lombare post-massaggio (caso 190→191)
    markers = [
        r"(?i)blocco\s+(?:quasi\s+)?complet\w*.{0,40}accavall",
        r"(?i)massaggio.{0,40}(?:28\s+dicembre|lombare)",
        r"(?i)dolore\s+lombar\w*.{0,60}massaggio",
        r"(?i)condizione\s+[eè]\s+durata\s+circa\s+un\s+mese",
        r"(?i)rigidit[aà]\s+persistente\s+sul\s+lato\s+destro.{0,80}5-6",
    ]
    out = text
    for pat in markers:
        if not re.search(pat, out):
            continue
        # Se il grezzo di oggi non attesta quel filone come motivo corrente → taglia frase
        if grezzo and re.search(pat, g) and re.search(
            r"(?i)\b(?:ancora|sempre|persiste|di\s+nuovo).{0,30}\b(?:lombar|schiena|massaggio)\b",
            g,
        ):
            continue
        # Rimuovi frasi che matchano
        sentences = re.split(r"(?<=[.!?])\s+", out)
        kept_s = [s for s in sentences if not re.search(pat, s)]
        if len(kept_s) < len(sentences):
            out = " ".join(kept_s).strip()
            changed = True
    # Soft: «Il dolore al ginocchio operato è persistente… non è il problema principale»
    # resta OK se grezzo lo cita; non toccare qui.
    return out, changed


def _norm_atom_key(atom: str) -> str:
    t = re.sub(r"^[-•*]\s*", "", str(atom or "").strip()).lower()
    t = re.sub(r"\s+", " ", t).rstrip(" .;,:")
    return t


def _stem_atom_key(atom: str) -> str:
    t = _norm_atom_key(atom)
    t = re.sub(r"\b(sinistr[oa]|destr[oa]|bilaterale|sx|dx)\b", "", t)
    t = re.sub(r"\b(?:del|della|dello|dei|delle|di|al|alla|all|per)\b", " ", t)
    t = re.sub(r"\([^)]*\)", " ", t)
    return re.sub(r"\s+", " ", t).strip().rstrip(" .;,:")


def _has_lato_atom(atom: str) -> bool:
    return bool(re.search(r"(?i)\b(sinistr[oa]|destr[oa]|sx|dx)\b", atom or ""))


_RX_APR_LEMMA = re.compile(
    r"(?i)\b("
    r"intervent\w*|operat\w*|frattur\w*|traum\w*|protes\w*|artroscop\w*|"
    r"tiroidectom\w*|tiroid\w*|euthyrox|eutirox|levotirox|ipotiroid\w*|"
    r"carcinom\w*|emicran\w*|cefale\w*|bruxism\w*|serrament\w*|"
    r"mal\s+di\s+testa|digrignament\w*|menisc\w*|lca\b|"
    r"distorsion\w*|lesione|contusion\w*"
    r")\b"
)


def _lemmas_apr(atom: str) -> set[str]:
    return {m.group(0).lower() for m in _RX_APR_LEMMA.finditer(str(atom or ""))}


def _sede_apr(atom: str) -> str:
    m = re.search(
        r"(?i)\b(ginocchio|polso|spalla|anca|caviglia|gomito|mano|piede|"
        r"cervical\w*|lombar\w*|mascell\w*|tiroide)\w*\b",
        atom or "",
    )
    return m.group(1).lower() if m else ""


def _apr_redundant(new: str, existing: List[str]) -> bool:
    """True se ``new`` è già coperto da un atomo in ``existing``."""
    nn = _norm_atom_key(new)
    nl = _lemmas_apr(new)
    ns = _sede_apr(new)
    nstem = _stem_atom_key(new)
    for e in existing:
        en = _norm_atom_key(e)
        if not en:
            continue
        if nn == en or nn in en or en in nn:
            return True
        estem = _stem_atom_key(e)
        if nstem and estem and (nstem == estem or nstem in estem or estem in nstem):
            return True
        el = _lemmas_apr(e)
        es = _sede_apr(e)
        if not nl or not el:
            continue
        shared = nl & el
        if not shared:
            continue
        # Stesso farmaco / stessa tiroide / stesso lemma clinico dominante
        if shared & {
            "euthyrox",
            "eutirox",
            "levotirox",
            "tiroidectomia",
            "tiroidectomie",
            "ipotiroidismo",
            "emicrania",
            "bruxismo",
        }:
            return True
        if shared and ns and es and ns == es:
            return True
        if len(shared) >= 2:
            return True
    return False


def _dedupe_apr_atoms(atoms: List[str]) -> List[str]:
    out: List[str] = []
    for a in atoms:
        if not a:
            continue
        if _apr_redundant(a, out):
            # Upgrade: se nuovo ha lato e precedente nudo sulla stessa sede → replace
            ns = _sede_apr(a)
            for i, prev in enumerate(out):
                if ns and _sede_apr(prev) == ns and _has_lato_atom(a) and not _has_lato_atom(prev):
                    if _lemmas_apr(a) & _lemmas_apr(prev):
                        out[i] = a
                        break
            continue
        out.append(a)
    return out


def _estrai_atomi_apr_stabili(
    storia: str,
    *,
    transcript: str = "",
) -> List[str]:
    """Atomi APR stabili (no episodio acuto N-1), già atomizzati/dedupati."""
    raw = str(storia or "").strip()
    if not raw:
        return []
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        # Senza transcript: atomizza senza depura lateralità (preserva lati da prior)
        scrubbed = scrub_storia_clinica_apr(raw, transcript="")
    except Exception:
        scrubbed = raw
    atoms: List[str] = []
    for line in scrubbed.replace("\r\n", "\n").split("\n"):
        st = line.strip()
        if not st or st.startswith("###"):
            continue
        if re.match(r"(?i)^(?:anamnesi|comorbidit|motivazioni)\b", st.lstrip("-•* ")):
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if not core:
            continue
        kept, _arch = _spezza_e_filtra_apr_line(core)
        for k in kept or ([] if _arch else [core]):
            kk = re.sub(r"\s+", " ", k).strip(" -•*;,.")
            if not kk or len(kk) < 6:
                continue
            if _e_episodio_acuto_pregresso(kk) and not _RX_APR_STABILE.search(kk):
                continue
            if not _RX_APR_STABILE.search(kk) and not re.search(
                r"(?i)\b(?:mal\s+di\s+testa|cefale|brux|serrament|farmac|patolog|diagnos|emicran)\b",
                kk,
            ):
                continue
            atoms.append(kk)
    return _dedupe_apr_atoms(atoms)


def sync_apr_stabile_da_precedente(
    storia_corrente: str,
    previous_soap: Optional[Dict[str, Any]] = None,
    *,
    transcript: str = "",
    core_atoms: Optional[List[str]] = None,
) -> Tuple[str, bool]:
    """
    Per riapertura: ``storia_clinica`` = atomi APR stabili (core paziente se dato,
    altrimenti seduta precedente) + solo fatti cronici nuovi della corrente.
    Non inventa; non reintroduce l'episodio acuto N-1.
    """
    prior_sub = (previous_soap or {}).get("subjective") if isinstance(previous_soap, dict) else None
    prior_sc = ""
    if isinstance(prior_sub, dict):
        prior_sc = str(prior_sub.get("storia_clinica") or "").strip()
    # Preferisci atomi core (SoT longitudinale) se forniti
    core_list = [str(x).strip() for x in (core_atoms or []) if str(x or "").strip()]
    if core_list:
        prior_atoms = _dedupe_apr_atoms(list(core_list))
    else:
        prior_atoms = _estrai_atomi_apr_stabili(prior_sc, transcript="")
    cur_atoms = _estrai_atomi_apr_stabili(storia_corrente, transcript="")

    if not prior_atoms and not cur_atoms:
        return str(storia_corrente or ""), False

    # Base = prior/core 1:1; dalla corrente solo atomi con lemmi clinici nuovi
    if prior_atoms:
        merged: List[str] = list(prior_atoms)
        for a in cur_atoms:
            if _apr_redundant(a, merged):
                # Preferisci laterality / formulazione più ricca sul match
                for i, prev in enumerate(merged):
                    if not _apr_redundant(a, [prev]):
                        continue
                    if _has_lato_atom(a) and not _has_lato_atom(prev):
                        merged[i] = a
                    elif len(a) > len(prev) + 20 and _norm_atom_key(prev) in _norm_atom_key(a):
                        merged[i] = a
                continue
            if _e_episodio_acuto_pregresso(a):
                continue
            merged.append(a)
        merged = _dedupe_apr_atoms(merged)
    else:
        merged = _dedupe_apr_atoms(list(cur_atoms))

    # Conserva sezione Motivazioni se già presente nella storia corrente
    motiv_block = ""
    try:
        from core.seduta_percorso_clinico import estrai_motivazioni_da_storia

        mots = estrai_motivazioni_da_storia(str(storia_corrente or ""))
        if mots:
            from core.seduta_percorso_clinico import sezione_storia_motivazioni_percorso

            motiv_block = sezione_storia_motivazioni_percorso(mots[:14])
    except Exception:
        pass

    body = "\n".join(f"- {a}" for a in merged if a)
    if motiv_block:
        text = f"{body}\n\n{motiv_block}".strip() if body else motiv_block
    else:
        text = body

    # Atomizza senza transcript: non depura via grezzo i lati già certi dal prior
    # Skip scrub reshuffle se gli atomi vengono già dal core (ordine SoT)
    if not core_list:
        try:
            from core.soap_extract_quality import scrub_storia_clinica_apr

            text = scrub_storia_clinica_apr(text, transcript="")
            # Re-dedupe dopo scrub (Euthyrox stub vs full)
            atoms2 = _estrai_atomi_apr_stabili(text, transcript="")
            if atoms2:
                body2 = "\n".join(f"- {a}" for a in atoms2)
                text = f"{body2}\n\n{motiv_block}".strip() if motiv_block else body2
        except Exception:
            pass

    changed = text.strip() != str(storia_corrente or "").strip()
    return text, changed


def scrub_assessment_riapertura_n1(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
) -> int:
    """
    Cheap A scrub per nuova_valutazione: toglie spillover N-1
    (meta-iter, blocco post-massaggio) da ipotesi / problemi_clinici / sintesi.
    Non riscrive l'intera pipeline Assessment.
    """
    if not isinstance(soap, dict):
        return 0
    n = 0
    g = str(grezzo or "")
    grezzo_attesta_lombar_attuale = bool(
        g
        and re.search(
            r"(?i)\b(?:ancora|persiste|sempre|di\s+nuovo).{0,30}\b(?:lombar|schiena|massaggio)\b",
            g,
        )
    )

    def _is_n1_spill(text: str) -> bool:
        t = str(text or "").strip()
        if not t:
            return False
        if _RX_META_ITER_O_N1_A.search(t):
            if grezzo_attesta_lombar_attuale and re.search(
                r"(?i)\b(?:lombar|massaggio|blocco)\b", t
            ):
                return False
            # Meta-iter sempre spill; blocco/massaggio spill se non attuale
            if re.search(r"(?i)iter\s+di\s+indagine|motivato\s+la\s+prima|consultazione\s+originale", t):
                return True
            if re.search(r"(?i)blocco|massaggio", t) and not grezzo_attesta_lombar_attuale:
                return True
        return False

    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return 0

    # Ipotesi
    ip = ass.get("ipotesi_diagnostiche")
    if isinstance(ip, list):
        before = list(ip)
        after = [x for x in before if not _is_n1_spill(str(x))]
        if after != before:
            ass["ipotesi_diagnostiche"] = after
            n += 1
    elif isinstance(ip, str) and _is_n1_spill(ip):
        # Multi-line string
        lines = [ln for ln in ip.split("\n") if ln.strip() and not _is_n1_spill(ln)]
        new_ip = "\n".join(lines).strip()
        if new_ip != ip.strip():
            ass["ipotesi_diagnostiche"] = new_ip
            n += 1

    # Problemi clinici
    prob = ass.get("problemi_clinici")
    if isinstance(prob, list):
        before = list(prob)
        after = []
        for p in before:
            if not isinstance(p, dict):
                after.append(p)
                continue
            desc = str(p.get("descrizione") or "")
            nota = str(p.get("nota") or "")
            if _RX_NOTA_MOTIVO_ORIGINALE.search(nota) or _is_n1_spill(desc):
                n += 1
                continue
            after.append(p)
        if after != before:
            # Rinumera problema_n residui
            for i, p in enumerate(after, 1):
                if isinstance(p, dict) and p.get("problema_n") is not None:
                    p["problema_n"] = i
            ass["problemi_clinici"] = after

    # Sintesi / contesto con coda meta-iter
    for key in (
        "contesto",
        "filo_rosso",
        "lettura_clinica",
        "sintesi_interpretativa",
        "valutazione_interpretativa",
    ):
        val = ass.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        try:
            from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

            cleaned = rimuovi_meta_iter_da_sintomi(val)
        except Exception:
            cleaned = val
        # Taglia coda ipotesi N-1 «…blocco post-massaggio»
        cleaned2 = re.sub(
            r"(?is)(?:\.\s*)?(?:l['\u2019]?ipotesi\s+di\s+lavoro\s+principale\s+[eè]\s+)?"
            r"[^.!?]{0,160}blocco\s+post[\-\s]?massaggio[^.!?]*[.!]?",
            ".",
            cleaned,
        ).strip()
        cleaned2 = re.sub(r"\s{2,}", " ", cleaned2)
        cleaned2 = re.sub(r"\.\s*\.", ".", cleaned2).strip()
        if cleaned2 != val.strip():
            ass[key] = cleaned2
            n += 1

    return n


def scrub_invariati_da_filone_precedente(
    soap: Dict[str, Any],
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> int:
    """Pulisce bucket/evolutiva e Contesto da dump «invariati» = S della seduta N-1."""
    if not isinstance(soap, dict):
        return 0
    n = 0
    prior = _motivo_prior_da_soap(previous_soap)
    prior_snip = re.sub(r"\s+", " ", prior)[:80].lower() if prior else ""

    def _is_dump(s: str) -> bool:
        t = re.sub(r"\s+", " ", str(s or "").strip().lower())
        if len(t) < 40:
            return False
        if prior_snip and prior_snip[:50] in t:
            return True
        # Dump tipico S N-1 (lombare post-massaggio / durata mese / VAS residua)
        if re.search(
            r"(?i)(?:rigidit[aà].{0,40}lato\s+destr|durata\s+circa\s+un\s+mese|"
            r"occasionalmente\s+si\s+ripresenta|valutato\s+attualmente\s+a\s+\d|"
            r"blocco.{0,30}accavall|massaggio.{0,40}lombar)",
            t,
        ):
            if "coscia" in t or "bruciore" in t or "parestes" in t:
                return False
            if grezzo and re.search(
                r"(?i)\b(?:ancora|persiste|sempre).{0,25}\b(?:lombar|schiena)\b",
                grezzo,
            ):
                return False
            return True
        if _RX_EPISODIO_ACUTO_PREGRESSO.search(t) and "coscia" not in t and "bruciore" not in t:
            if grezzo and "lombare" in grezzo.lower() and re.search(
                r"(?i)\b(?:ancora|persiste).{0,20}lombar", grezzo
            ):
                return False
            return True
        return False

    ae = soap.get("analisi_evolutiva")
    if isinstance(ae, dict):
        cs = ae.get("confronto_sintomi")
        if isinstance(cs, dict) and isinstance(cs.get("invariati"), list):
            before = list(cs["invariati"])
            after = [x for x in before if not _is_dump(str(x))]
            if after != before:
                cs["invariati"] = after
                n += 1

    ass = soap.get("assessment")
    if isinstance(ass, dict):
        for key in ("contesto", "filo_rosso", "lettura_clinica", "sintesi_interpretativa"):
            val = ass.get(key)
            if not isinstance(val, str) or not val.strip():
                continue
            if not re.search(r"(?i)\binvariat", val):
                continue
            # Taglia coda «Invariati: <dump prior>»
            new_val = re.sub(
                r"(?is)(?:\.\s*)?Invariati\s*:\s*.+$",
                ".",
                val,
            ).strip()
            if new_val != val.strip() and _is_dump(val):
                ass[key] = new_val
                n += 1
            elif prior_snip and prior_snip[:40] in val.lower() and "coscia" not in val.lower():
                # Sostituisci dump lungo con nota corta
                ass[key] = re.sub(
                    r"(?is)Invariati\s*:\s*.+$",
                    "Filone precedente archiviato in anamnesi (Motivazioni percorso).",
                    val,
                ).strip()
                n += 1
    return n


def applica_segregazione_riapertura_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    previous_soap: Optional[Dict[str, Any]] = None,
) -> Dict[str, int]:
    """Entry point deterministico post-Gemini per profili di riapertura."""
    stats = {
        "storia": 0,
        "descrizione": 0,
        "invariati": 0,
        "apr_sync": 0,
        "assessment_n1": 0,
    }
    if not isinstance(soap, dict):
        return stats
    tipo = tipo_seduta_da_soap_o_step1(soap, step1_parsed)
    if not e_profilo_riapertura(tipo):
        return stats
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return stats
    tr = str(transcript or "")

    # 1) APR: sync 1:1 da seduta precedente (atomi stabili) + solo nuovi cronici
    if not sub.get("storia_clinica_operatore"):
        sc = str(sub.get("storia_clinica") or "")
        if isinstance(previous_soap, dict):
            synced, ch_sync = sync_apr_stabile_da_precedente(
                sc, previous_soap, transcript=tr
            )
            if ch_sync:
                sub["storia_clinica"] = synced
                stats["apr_sync"] = 1
                sc = synced
        fixed, ch = scrub_storia_riapertura_da_filone_precedente(
            sc, previous_soap=previous_soap
        )
        if ch:
            sub["storia_clinica"] = fixed
            stats["storia"] = 1
        # Atomizza senza transcript: preserva lateralità già certa dal prior
        try:
            from core.soap_extract_quality import scrub_storia_clinica_apr

            sc2 = str(sub.get("storia_clinica") or "")
            scrubbed = scrub_storia_clinica_apr(sc2, transcript="")
            if scrubbed != sc2:
                sub["storia_clinica"] = scrubbed
                stats["storia"] = 1
        except Exception as e:
            logger.debug("apr atomize riapertura skip: %s", e)

    # 2) S: strip filone N-1 + meta-iter (anche se reiniettato dal validator)
    if not sub.get("descrizione_sintomi_operatore"):
        ds = str(sub.get("descrizione_sintomi") or "")
        fixed_d, ch_d = strip_filone_precedente_da_descrizione(
            ds, previous_soap=previous_soap, grezzo=tr
        )
        if ch_d:
            sub["descrizione_sintomi"] = fixed_d
            stats["descrizione"] = 1

    inv_n = scrub_invariati_da_filone_precedente(
        soap, previous_soap=previous_soap, grezzo=tr
    )
    if inv_n:
        stats["invariati"] = inv_n

    a_n = scrub_assessment_riapertura_n1(soap, grezzo=tr)
    if a_n:
        stats["assessment_n1"] = a_n
    return stats
