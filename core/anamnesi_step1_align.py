# -*- coding: utf-8 -*-
"""
Allinea ``subjective.storia_clinica`` (anamnesi patologica) con Step 1 / CMR.

Step 1 espone spesso interventi e baseline in ``clinical_medical_reasoning.timeline_clinica``
mentre ``anamnesi_patologica_remota`` può restare vuota (seduta evolutiva) o perdere righe
in hygiene. Questo modulo reintegra in S le voci anamnestiche storiche presenti in Step 1.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Union

_RX_REMOTO_ANCORATO = re.compile(
    r"(?i)\b("
    r"intervent\w*|operat\w*|chirurg\w*|protes\w*|ricostruz\w*|meniscectom\w*|artroscop\w*|"
    r"\blca\b|legament\w*\s+crociat|frattur\w*|lesion\w*|scafoide|traum\w*|distors\w*|"
    r"tiroidectom\w*|carcinom\w*|"
    r"protesi|ernia|artros\w*|coxartros\w*|"
    r"\d+\s*-\s*\d+\s+anni\s+fa|circa\s+\d+\s+ann\w*|molti\s+anni\s+fa|"
    r"in\s+anamnesi\s+remota|antecedent\w*\s+remot"
    r")\b"
)
_RX_ITER_RECENTE = re.compile(
    r"(?i)\b("
    r"post[\-\s]?(?:massagg|trattament)|"
    r"episodio\s+acut\w*|"
    r"insorgenza\s+(?:recente|acut\w*)|"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)\s+\d{4}|"
    r"\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)"
    r")\b"
)


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().strip())[:160]


def _lines_from_blob(blob: Union[str, Sequence[str], None]) -> List[str]:
    if isinstance(blob, list):
        return [str(x).strip() for x in blob if str(x).strip()]
    raw = str(blob or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    out: List[str] = []
    for ln in raw.split("\n"):
        s = ln.strip().lstrip("-•* ").strip()
        if s:
            out.append(s)
    return out


def _spezza_prosa_in_righe(text: str) -> List[str]:
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÀÈÉÌÒÙ\"«])", t)
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def _normalizza_voce_anamnesi_da_cmr(line: str) -> str:
    """Trasforma menzioni «operato/intervento» in voce anamnestica quando serve."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if not s:
        return s
    if re.search(r"(?i)\b(?:intervent\w*|chirurg\w*)\b", s) and _RX_REMOTO_ANCORATO.search(s):
        return s
    m_g = re.search(
        r"(?i)\b((?:ginocch\w*|spalla\w*|anca\w*|gomito\w*|polso\w*|"
        r"cavigli\w*|lombare|rachide|cervical\w*)\s*(?:sinistr\w+|dest\w+|sx|dx)?)\s+operat\w*",
        s,
    )
    if m_g:
        dist = m_g.group(1).strip()
        return f"Intervento chirurgico al {dist} in anamnesi."
    if re.search(r"(?i)\boperat\w*\b", s) and re.search(r"(?i)\bginocch", s):
        return "Intervento chirurgico al ginocchio in anamnesi."
    return s


def _riga_va_in_anamnesi_remota(line: str) -> bool:
    """True se la voce timeline/CMR è anamnesi remota (non iter/evoluzione seduta)."""
    s = str(line or "").strip()
    if len(s) < 10:
        return False
    try:
        from core.soap_subjective_separation import is_contenuto_dinamico_seduta

        if is_contenuto_dinamico_seduta(s) and not _RX_REMOTO_ANCORATO.search(s):
            return False
    except Exception:
        pass
    if _RX_ITER_RECENTE.search(s) and not _RX_REMOTO_ANCORATO.search(s):
        return False
    try:
        from core.storia_clinica_baseline import _linea_e_baseline_clinica

        if _linea_e_baseline_clinica(s):
            return True
    except Exception:
        pass
    return bool(_RX_REMOTO_ANCORATO.search(s))


_RX_DISTRETTO_COPERTURA = re.compile(
    r"(?i)\b("
    r"ginocch\w*|spall\w*|gomit\w*|anc[ae]\b|anca\b|polso\w*|mano\w*|pied\w*|"
    r"cavigl\w*|coscia\w*|femor\w*|rachide\w*|lomb\w*|cervic\w*|torac\w*|"
    r"gomito\w*|collo\b|anca\b|avambracc\w*|bracci\w*|rotul\w*|menisc\w*"
    r")\b"
)
_RX_EVENTO_COPERTURA = re.compile(
    r"(?i)\b("
    r"intervent\w*|operat\w*|chirurg\w*|protes\w*|artroscop\w*|ricostruz\w*|"
    r"frattur\w*|lesion\w*|scafoide|traum\w*|lussaz\w*|distors\w*|ernia\w*|meniscectom\w*|"
    r"\blca\b|legament\w*|epicondil\w*|tendin\w*|infiltraz\w*|pulizia\b"
    r")\b"
)


def _token_distretto_evento(text: str) -> tuple[str, str]:
    """Restituisce (radice distretto, famiglia evento) se entrambi presenti."""
    t = str(text or "")
    # Alias scafoide → polso prima del match distretto generico.
    if re.search(r"(?i)\bscafoide\b", t) and not re.search(r"(?i)\bpolso\b", t):
        t_for_dist = t + " polso"
    else:
        t_for_dist = t
    md = _RX_DISTRETTO_COPERTURA.search(t_for_dist)
    me = _RX_EVENTO_COPERTURA.search(t)
    if not md or not me:
        return "", ""
    dist = re.sub(r"[^a-z]", "", md.group(1).lower())[:6]
    if dist.startswith("scafoi"):
        dist = "polso"
    ev_raw = re.sub(r"[^a-z]", "", me.group(1).lower())
    if ev_raw.startswith(
        (
            "intervent",
            "operat",
            "chirurg",
            "protes",
            "artroscop",
            "ricostruz",
            "meniscect",
            "pulizia",
            "infiltraz",
            "lca",
            "legament",
        )
    ):
        ev = "chir"
    elif ev_raw.startswith(("frattur",)):
        ev = "fratt"
    elif ev_raw.startswith(("lesion", "scafoide")):
        ev = "lesion"
    elif ev_raw.startswith(("traum", "lussaz", "distors")):
        ev = "traum"
    elif ev_raw.startswith(("ernia",)):
        ev = "ernia"
    elif ev_raw.startswith(("epicondil", "tendin")):
        ev = "tend"
    else:
        ev = ev_raw[:8]
    return dist, ev


def _lat_evento_in_testo(text: str) -> str:
    """Lateralità esplicita in una voce anamnestica ('' se assente/ambigua)."""
    try:
        from core.lateralita_chiarimenti_anamnesi import _lat_da_markers
        from core.sintomi_step1_fidelity import lateralita_markers

        return str(_lat_da_markers(lateralita_markers(text)) or "").strip().lower()
    except Exception:
        return ""


def _gia_coperta_in_anamnesi(line: str, existing: Sequence[str]) -> bool:
    s = str(line or "").strip()
    if not s:
        return True
    try:
        from core.step1_longitudinale import _near_duplicate_line

        for ex in existing:
            if _near_duplicate_line(s, str(ex)):
                return True
    except Exception:
        pass
    k = _norm_key(s)
    d_line, e_line = _token_distretto_evento(s)
    lat_line = _lat_evento_in_testo(s)
    for ex in existing:
        ek = _norm_key(str(ex))
        if not ek:
            continue
        lat_ex = _lat_evento_in_testo(str(ex))
        # Non fondere lati opposti sullo stesso distretto (protesi anca SX ≠ DX).
        if (
            lat_line
            and lat_ex
            and lat_line != lat_ex
            and lat_line != "bilaterale"
            and lat_ex != "bilaterale"
        ):
            continue
        if k == ek or k in ek or ek in k:
            return True
        # Stesso evento distrettuale (es. intervento ginocchio / frattura polso)
        d_ex, e_ex = _token_distretto_evento(str(ex))
        if d_line and e_line and d_line == d_ex and e_line == e_ex:
            return True
        if "ginocch" in k and "ginocch" in ek:
            if ("intervent" in k or "operat" in k or "lca" in k) and (
                "intervent" in ek or "operat" in ek or "lca" in ek
            ):
                return True
    return False


def candidati_anamnesi_remota_da_step1(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    """Righe anamnestiche da estratto + timeline CMR + frasi storiche in rappresentazione."""
    if not isinstance(step1_parsed, dict):
        return []
    out: List[str] = []
    seen: set[str] = set()

    def _push(raw: Any) -> None:
        s = _normalizza_voce_anamnesi_da_cmr(str(raw or "").strip())
        if not s or not _riga_va_in_anamnesi_remota(s):
            return
        k = _norm_key(s)
        if k in seen:
            return
        seen.add(k)
        out.append(s)

    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        for x in estr.get("anamnesi_patologica_remota") or []:
            _push(x)

    cmr = step1_parsed.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        for x in cmr.get("timeline_clinica") or []:
            _push(x)
        rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
        for sent in _spezza_prosa_in_righe(rapp):
            _push(sent)

    try:
        from core.cmr_supervisione import sintetizza_cmr_da_step1_parsed, cmr_ha_contenuto

        if not isinstance(cmr, dict) or not cmr_ha_contenuto(cmr):
            synth = sintetizza_cmr_da_step1_parsed(step1_parsed)
            for x in synth.get("timeline_clinica") or []:
                _push(x)
    except Exception:
        pass

    return out


def integra_anamnesi_patologica_da_step1(
    storia_anam: Union[str, Sequence[str], None],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    max_aggiunte: int = 12,
) -> str:
    """
    Unisce voci mancanti da Step 1/CMR nel blob anamnesi patologica remota.

    Ritorna testo bullet-ready (righe ``- …``) o stringa vuota.
    """
    existing = _lines_from_blob(storia_anam)
    candidates = candidati_anamnesi_remota_da_step1(step1_parsed)
    merged = list(existing)
    added = 0
    for c in candidates:
        if added >= max_aggiunte:
            break
        if _gia_coperta_in_anamnesi(c, merged):
            continue
        merged.append(c)
        added += 1
    if not merged:
        return ""
    merged = depura_righe_anamnesi_duplicate(merged)
    try:
        from core.storia_clinica_format import compila_testo_anamnesi_baseline

        formatted = compila_testo_anamnesi_baseline(merged)
        if formatted.strip():
            return formatted
    except Exception:
        formatted = ""
    return "\n".join(f"- {x.lstrip('-•* ').strip()}" for x in merged if x.strip())


def integra_linee_anamnesi_patologica_da_step1(
    lines: Sequence[str],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    max_aggiunte: int = 12,
) -> List[str]:
    """Variante lista: per merge longitudinale / baseline."""
    blob = integra_anamnesi_patologica_da_step1(lines, step1_parsed, max_aggiunte=max_aggiunte)
    return _lines_from_blob(blob) if blob else list(lines or [])


def _sostituisci_voce_anamnesi_stesso_evento(
    anam: List[str],
    canon: str,
    *,
    distretto: str = "",
) -> List[str]:
    """Sostituisce la riga anamnestica dello stesso evento con il testo canonico confermato."""
    out = list(anam)
    dist = (distretto or "").strip().lower()
    for i, ex in enumerate(out):
        if _gia_coperta_in_anamnesi(canon, [ex]):
            out[i] = canon.lstrip("-•* ").strip()
            return out
        if dist and dist in str(ex).lower() and _gia_coperta_in_anamnesi(canon, [ex]):
            out[i] = canon.lstrip("-•* ").strip()
            return out
    return out


def integra_conferme_lateralita_in_anamnesi(
    lines: Sequence[str],
    *,
    master: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Reintegra interventi confermati (master / chiarimenti) in anamnesi remota."""
    merged = [str(x).strip().lstrip("-•* ").strip() for x in (lines or []) if str(x).strip()]
    conferme: List[Dict[str, Any]] = []
    if isinstance(master, dict):
        for c in master.get("conferme_lateralita") or []:
            if isinstance(c, dict):
                conferme.append(c)
    if isinstance(step1_parsed, dict):
        for ch in step1_parsed.get("chiarimenti_lateralita") or []:
            if not isinstance(ch, dict) or ch.get("stato") != "confermato":
                continue
            dist = str(ch.get("distretto") or "").strip().lower()
            lato = ch.get("lato_confermato") or ch.get("lateralita_paziente")
            testo = str(ch.get("testo_step1") or "").strip()
            if dist and lato and testo:
                try:
                    from core.lateralita_chiarimenti_anamnesi import _formulazione_confermata

                    testo = _formulazione_confermata(dist, str(lato), testo)
                except Exception:
                    pass
                conferme.append(
                    {
                        "distretto": dist,
                        "lato": lato,
                        "testo_canonico": testo,
                    }
                )
    for c in conferme:
        tc = str(c.get("testo_canonico") or "").strip()
        dist = str(c.get("distretto") or "").strip().lower()
        lato = str(c.get("lato") or "").strip()
        if not tc:
            continue
        if _gia_coperta_in_anamnesi(tc, merged):
            merged = _sostituisci_voce_anamnesi_stesso_evento(
                merged, tc, distretto=dist
            )
        else:
            merged.insert(0, tc.lstrip("-•* ").strip())
        if dist and lato:
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    applica_lateralita_confermata_a_riga,
                    _norm_lato,
                )

                lato_n = _norm_lato(lato) or lato
                from core.lateralita_chiarimenti_anamnesi import _riga_contiene_distretto

                merged = [
                    applica_lateralita_confermata_a_riga(
                        ln, dist, lato_n, integra_se_assente=True
                    )
                    if _riga_contiene_distretto(ln, dist)
                    else ln
                    for ln in merged
                ]
            except Exception:
                pass
    return merged


def assicura_voce_anamnesi_baseline_in_storia(
    storia: str,
    *,
    distretto: str,
    testo_canonico: str,
    lato: str = "",
) -> str:
    """
    Garantisce che ``testo_canonico`` compaia nel blocco «Anamnesi patologica remota (baseline)».

    Patch chirurgica: modifica solo le righe anamnestiche, senza risplit UI completo
    (evita duplicati in comorbidità/esami da ricomposizione doppia).
    """
    canon = re.sub(r"\s+", " ", str(testo_canonico or "").strip())
    dist = (distretto or "").strip().lower()
    if not canon or not dist:
        return str(storia or "")

    sc = str(storia or "")
    lato_c = (lato or "").strip()
    lato_n = ""
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            _lat_da_markers,
            _norm_lato,
            _sostituisci_lateralita_in_testo,
            lateralita_markers,
        )

        lato_n = _norm_lato(lato_c) or _norm_lato(
            _lat_da_markers(lateralita_markers(canon)) or ""
        )
        if lato_n and dist in sc.lower():
            sc = _sostituisci_lateralita_in_testo(sc, dist, lato_n, canon)
    except Exception:
        lato_n = (lato_c or "").strip().lower()
        if lato_n in ("sx", "sn", "sinistro"):
            lato_n = "sinistra"
        elif lato_n in ("dx", "destro"):
            lato_n = "destra"

    try:
        from core.storia_clinica_baseline import _parse_sezioni_storia
        from core.storia_clinica_ui import (
            _estrai_blocchi_longitudinali,
            _lines_to_edit_text,
            compone_storia_clinica_da_blocchi_ui,
        )

        storia_base, evoluzione, iter_txt = _estrai_blocchi_longitudinali(sc)
        sez = _parse_sezioni_storia(storia_base)
        anam = list(sez.get("anamnesi_remota") or [])
        comorb = list(sez.get("comorbidita") or [])
        esami = list(sez.get("esami") or [])
        canon_clean = canon.lstrip("-•* ").strip()
        # Voce esplicita (operatore / conferma): sempre tenuta, anche senza ancore
        # automatiche di anamnesi remota.
        if _gia_coperta_in_anamnesi(canon_clean, anam):
            anam = _sostituisci_voce_anamnesi_stesso_evento(
                anam, canon_clean, distretto=dist
            )
        else:
            anam.append(canon_clean)
        try:
            from core.storia_clinica_format import format_anamnesi_bullets

            anam = format_anamnesi_bullets(anam)
        except Exception:
            pass
        # Preferisci il testo con lateralità già allineata come voce “garantita”.
        canon_guard = canon_clean
        if lato_n:
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    applica_lateralita_confermata_a_riga,
                )

                canon_guard = applica_lateralita_confermata_a_riga(
                    canon_clean, dist, lato_n, integra_se_assente=True
                )
            except Exception:
                pass
        anam = _garantisci_voce_in_elenco_anamnesi(anam, canon_guard)
        # Dopo garantisci: allinea TUTTE le voci del distretto (lesioni incluse).
        if lato_n:
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    applica_lateralita_confermata_a_riga,
                    _riga_contiene_distretto,
                )

                anam = [
                    applica_lateralita_confermata_a_riga(
                        ln, dist, lato_n, integra_se_assente=True
                    )
                    if _riga_contiene_distretto(ln, dist)
                    else ln
                    for ln in anam
                ]
            except Exception:
                pass
        motivazioni_raw = ""
        try:
            from core.seduta_percorso_clinico import (
                estrai_motivazioni_da_storia,
                sezione_storia_motivazioni_percorso,
            )

            mot = estrai_motivazioni_da_storia(sc)
            if mot:
                motivazioni_raw = sezione_storia_motivazioni_percorso(mot)
        except Exception:
            pass
        return compone_storia_clinica_da_blocchi_ui(
            anamnesi_remota=_lines_to_edit_text(anam),
            comorbidita=_lines_to_edit_text(comorb),
            esami=_lines_to_edit_text(esami),
            evoluzione=evoluzione,
            iter_problema=iter_txt,
            motivazioni_percorso=motivazioni_raw,
        )
    except Exception:
        pass

    # Fallback: inserisci solo se non già presente (evita doppioni grezzi).
    hdr = "Anamnesi patologica remota (baseline):"
    bullet_body = canon.lstrip("-•* ").strip()
    if _gia_coperta_in_anamnesi(bullet_body, [ln.strip() for ln in sc.splitlines()]):
        return sc
    bullet = f"- {bullet_body}"
    low = sc.lower()
    if hdr.lower() in low:
        idx = low.find(hdr.lower())
        insert_at = idx + len(hdr)
        while insert_at < len(sc) and sc[insert_at] in ":\n\r ":
            insert_at += 1
        return f"{sc[:insert_at]}\n{bullet}\n{sc[insert_at:].lstrip()}".strip()
    return f"{hdr}\n{bullet}\n\n{sc}".strip() if sc else f"{hdr}\n{bullet}"


def depura_righe_anamnesi_duplicate(lines: Sequence[str]) -> List[str]:
    """Elimina righe anamnesi ridondanti (stesso evento, formulazioni diverse)."""
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip().lstrip("-•* ").strip()
        if not s:
            continue
        if _gia_coperta_in_anamnesi(s, out):
            for i, ex in enumerate(out):
                if _gia_coperta_in_anamnesi(s, [ex]):
                    if len(s) > len(str(ex)):
                        out[i] = s
                    break
            continue
        out.append(s)
    return out


def applica_riga_in_estratto_step1(
    step1: Dict[str, Any],
    testo: str,
    *,
    distretto: str = "",
    testo_origine: str = "",
) -> None:
    """Sostituisce (non duplica) una riga intervento in ``anamnesi_patologica_remota``."""
    canon = re.sub(r"\s+", " ", str(testo or "").strip())
    if not canon:
        return
    estr = step1.setdefault("estratto_strutturato", {})
    if not isinstance(estr, dict):
        estr = {}
        step1["estratto_strutturato"] = estr
    lines = [
        str(x).strip()
        for x in (estr.get("anamnesi_patologica_remota") or [])
        if str(x).strip()
    ]
    dist = (distretto or "").strip().lower()
    orig_k = _norm_key(testo_origine) if testo_origine else ""
    filtered: List[str] = []
    for ln in lines:
        if orig_k and _norm_key(ln) == orig_k:
            continue
        if _norm_key(ln) == _norm_key(canon):
            continue
        if dist and dist in ln.lower() and _gia_coperta_in_anamnesi(canon, [ln]):
            continue
        filtered.append(ln)
    merged = _sostituisci_voce_anamnesi_stesso_evento(filtered, canon, distretto=dist)
    if not _gia_coperta_in_anamnesi(canon, merged):
        merged.insert(0, canon)
    estr["anamnesi_patologica_remota"] = depura_righe_anamnesi_duplicate(merged)


def riallinea_storia_clinica_da_step1(
    db: Any,
    analisi_id: Any,
    *,
    paziente_id: str,
    colloquio_id: Optional[Any] = None,
    distretto: str = "",
    lato: str = "",
    testo_canonico: str = "",
) -> bool:
    """
    Ricompone ``subjective.storia_clinica`` da Step 1 senza ``sync_soap_da_step1`` pieno.

    Usato dopo conferma dubbi in sezione A (lateralità / motivazione intervento).
    """
    if not db or analisi_id is None:
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT analisi_soap, colloquio_id FROM analisi WHERE id = ?",
                (analisi_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return False
            soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            if not isinstance(soap, dict):
                return False
            sub = soap.get("subjective")
            if not isinstance(sub, dict):
                sub = {}
                soap["subjective"] = sub
            sc = str(sub.get("storia_clinica") or "")
            if testo_canonico.strip() and distretto.strip():
                sc = assicura_voce_anamnesi_baseline_in_storia(
                    sc,
                    distretto=distretto,
                    testo_canonico=testo_canonico,
                    lato=lato,
                )
            cid = colloquio_id or (row[1] if len(row) > 1 else None)
            step1_for_integra: Optional[Dict[str, Any]] = None
            if cid is not None:
                cur.execute(
                    "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                    (cid,),
                )
                srow = cur.fetchone()
                if srow and srow[0]:
                    step1_for_integra = json.loads(srow[0])
            if isinstance(step1_for_integra, dict):
                from core.storia_clinica_baseline import _parse_sezioni_storia
                from core.storia_clinica_ui import (
                    _estrai_blocchi_longitudinali,
                    _lines_to_edit_text,
                    compone_storia_clinica_da_blocchi_ui,
                )

                storia_base, evoluzione, iter_txt = _estrai_blocchi_longitudinali(sc)
                sez = _parse_sezioni_storia(storia_base)
                anam_blob = integra_anamnesi_patologica_da_step1(
                    _lines_to_edit_text(sez.get("anamnesi_remota") or []),
                    step1_for_integra,
                )
                anam_lines = _lines_from_blob(anam_blob) if anam_blob else []
                try:
                    master_lat = None
                    if paziente_id:
                        from core.lateralita_chiarimenti_anamnesi import _carica_master_esteso

                        master_lat = _carica_master_esteso(db, str(paziente_id))
                    anam_lines = integra_conferme_lateralita_in_anamnesi(
                        anam_lines,
                        master=master_lat,
                        step1_parsed=step1_for_integra,
                    )
                    anam_lines = depura_righe_anamnesi_duplicate(anam_lines)
                    from core.storia_clinica_format import compila_testo_anamnesi_baseline

                    anam_blob = compila_testo_anamnesi_baseline(anam_lines)
                except Exception:
                    pass
                sc = compone_storia_clinica_da_blocchi_ui(
                    anamnesi_remota=anam_blob,
                    comorbidita=_lines_to_edit_text(sez.get("comorbidita") or []),
                    esami=_lines_to_edit_text(sez.get("esami") or []),
                    evoluzione=evoluzione,
                    iter_problema=iter_txt,
                )
            sub["storia_clinica"] = sc
            sub["storia_clinica_operatore"] = True
            cur.execute(
                "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                (json.dumps(soap, ensure_ascii=False), analisi_id),
            )
            conn.commit()
            return True
    except Exception:
        return False
    return False


def _garantisci_voce_in_elenco_anamnesi(anam: List[str], canon: str) -> List[str]:
    """Dopo filtri/format: se la voce operatore è sparita, la riaccoda (senza doppioni)."""
    c = re.sub(r"\s+", " ", str(canon or "").strip()).lstrip("-•* ").strip()
    if not c:
        return depura_righe_anamnesi_duplicate(list(anam or []))
    out = [str(x).strip() for x in (anam or []) if str(x).strip()]
    if _gia_coperta_in_anamnesi(c, out):
        out = _sostituisci_voce_anamnesi_stesso_evento(out, c)
    else:
        out.append(c)
    return depura_righe_anamnesi_duplicate(out)


def inserisci_voce_anamnesi_in_storia(storia: str, testo: str) -> str:
    """Aggiunge una voce in anamnesi remota e riordina cronologicamente."""
    from core.lateralita_griglia_ui import pulisci_testo_evento_anamnesi

    canon = pulisci_testo_evento_anamnesi(testo)
    if not canon:
        return str(storia or "")
    sc = str(storia or "")
    try:
        from core.storia_clinica_baseline import _parse_sezioni_storia
        from core.storia_clinica_format import format_anamnesi_bullets
        from core.storia_clinica_ui import (
            _estrai_blocchi_longitudinali,
            _lines_to_edit_text,
            compone_storia_clinica_da_blocchi_ui,
        )

        storia_base, evoluzione, iter_txt = _estrai_blocchi_longitudinali(sc)
        sez = _parse_sezioni_storia(storia_base)
        anam = list(sez.get("anamnesi_remota") or [])
        if not _gia_coperta_in_anamnesi(canon, anam):
            anam.append(canon)
        try:
            anam = format_anamnesi_bullets(anam)
        except Exception:
            pass
        anam = _garantisci_voce_in_elenco_anamnesi(anam, canon)
        motivazioni_raw = ""
        try:
            from core.seduta_percorso_clinico import (
                estrai_motivazioni_da_storia,
                sezione_storia_motivazioni_percorso,
            )

            mot = estrai_motivazioni_da_storia(sc)
            if mot:
                motivazioni_raw = sezione_storia_motivazioni_percorso(mot)
        except Exception:
            pass
        return compone_storia_clinica_da_blocchi_ui(
            anamnesi_remota=_lines_to_edit_text(anam),
            comorbidita=_lines_to_edit_text(sez.get("comorbidita") or []),
            esami=_lines_to_edit_text(sez.get("esami") or []),
            evoluzione=evoluzione,
            iter_problema=iter_txt,
            motivazioni_percorso=motivazioni_raw,
        )
    except Exception:
        hdr = "Anamnesi patologica remota (baseline):"
        bullet = f"- {canon}"
        if hdr.lower() in sc.lower():
            idx = sc.lower().find(hdr.lower())
            insert_at = idx + len(hdr)
            while insert_at < len(sc) and sc[insert_at] in ":\n\r ":
                insert_at += 1
            return f"{sc[:insert_at]}\n{bullet}\n{sc[insert_at:].lstrip()}".strip()
        return f"{hdr}\n{bullet}\n\n{sc}".strip() if sc else f"{hdr}\n{bullet}"


def aggiungi_evento_anamnesi_operatore(
    db: Any,
    paziente_id: str,
    *,
    testo: str,
    distretto: str = "",
    lato: str = "",
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Inserisce un evento anamnestico mancante (operatore) in Step 1, Core e SOAP S.

    Fonte primaria: la **descrizione testuale** (distretto e lato vanno nel testo se
    rilevanti). ``distretto`` / ``lato`` restano opzionali per chiamate programmatiche;
    se assenti, il distretto si ricava dalla frase e la lateralità dal testo (se presente).
    """
    from core.lateralita_griglia_ui import (
        normalizza_lato_griglia,
        pulisci_testo_evento_anamnesi,
    )

    canon = pulisci_testo_evento_anamnesi(testo)
    if len(canon) < 8:
        return {"ok": False, "error": "Descrizione evento troppo breve."}
    if not paziente_id or not db:
        return {"ok": False, "error": "Contesto paziente/database mancante."}

    dist = (distretto or "").strip().lower()
    if not dist:
        try:
            from core.lateralita_chiarimenti_anamnesi import _distretto_in_frase

            dist = (_distretto_in_frase(canon) or "").strip().lower()
        except Exception:
            dist = ""

    lato_c = normalizza_lato_griglia(lato)
    if not lato_c:
        # Lateralità già nella descrizione (es. «anca sinistra») → usala senza UI dedicata.
        try:
            from core.sintomi_step1_fidelity import lateralita_markers
            from core.lateralita_chiarimenti_anamnesi import _lat_univoca_da_markers

            lato_c = normalizza_lato_griglia(
                _lat_univoca_da_markers(lateralita_markers(canon)) or ""
            )
        except Exception:
            lato_c = ""

    # 1) Core Anamnesi (sempre) — atomo locked operatore, no wipe
    try:
        from core.anamnesi_master_core import upsert_atomo_apr

        upsert_atomo_apr(
            db,
            paziente_id,
            canon,
            analisi_id=analisi_id,
            locked=True,
            source="operatore_add",
        )
    except Exception:
        try:
            from core.anamnesi_master_core import merge_voci_master
            from core.lateralita_chiarimenti_anamnesi import (
                _carica_master_esteso,
                _salva_master_esteso,
            )

            master = _carica_master_esteso(db, paziente_id)
            master = merge_voci_master(master, [canon], analisi_id=analisi_id)
            _salva_master_esteso(db, paziente_id, master)
        except Exception:
            pass

    # 2) Step 1: anamnesi_patologica_remota (sempre, anche con lato)
    if colloquio_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cur.fetchone()
                s1: Dict[str, Any]
                if row and row[0]:
                    s1 = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                    if not isinstance(s1, dict):
                        s1 = {}
                else:
                    s1 = {}
                estr = s1.get("estratto_strutturato")
                if not isinstance(estr, dict):
                    estr = {}
                    s1["estratto_strutturato"] = estr
                anam = [
                    str(x).strip()
                    for x in (estr.get("anamnesi_patologica_remota") or [])
                    if str(x).strip()
                ]
                if _gia_coperta_in_anamnesi(canon, anam):
                    anam = _sostituisci_voce_anamnesi_stesso_evento(
                        anam, canon, distretto=dist
                    )
                else:
                    anam.append(canon)
                try:
                    from core.storia_clinica_format import format_anamnesi_bullets

                    anam = format_anamnesi_bullets(anam, preserve_order=True)
                except Exception:
                    pass
                anam = _garantisci_voce_in_elenco_anamnesi(anam, canon)

                # Distretto bilaterale senza lato → chiarimento pending in griglia.
                if dist and not lato_c:
                    bilaterali = set()
                    try:
                        from core.lateralita_chiarimenti_anamnesi import (
                            _DISTRETTI_BILATERALI,
                        )

                        bilaterali = set(_DISTRETTI_BILATERALI)
                    except Exception:
                        bilaterali = set()
                    if dist in bilaterali:
                        import uuid

                        ch = s1.get("chiarimenti_lateralita")
                        if not isinstance(ch, list):
                            ch = []
                        already = any(
                            isinstance(c, dict)
                            and str(c.get("distretto") or "").lower() == dist
                            and str(c.get("stato") or "pending").lower()
                            in ("pending", "")
                            for c in ch
                        )
                        if not already:
                            ch.append(
                                {
                                    "id": f"{dist}_op_{uuid.uuid4().hex[:8]}",
                                    "distretto": dist,
                                    "testo_step1": canon,
                                    "motivo": (
                                        "Evento aggiunto dall'operatore: "
                                        "confermare lateralità."
                                    ),
                                    "ambito": "anamnesi_remota",
                                    "stato": "pending",
                                }
                            )
                            s1["chiarimenti_lateralita"] = ch

                estr["anamnesi_patologica_remota"] = anam
                cur.execute(
                    "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                    (json.dumps(s1, ensure_ascii=False), colloquio_id),
                )
                conn.commit()
        except Exception as exc:
            return {"ok": False, "error": f"Step 1 non aggiornato: {exc}"}

    # 3) SOAP S storia_clinica (sempre)
    if analisi_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT analisi_soap FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
                if row and row[0]:
                    soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                    if isinstance(soap, dict):
                        sub = soap.get("subjective")
                        if not isinstance(sub, dict):
                            sub = {}
                            soap["subjective"] = sub
                        sc = str(sub.get("storia_clinica") or "")
                        if dist:
                            sc = assicura_voce_anamnesi_baseline_in_storia(
                                sc,
                                distretto=dist,
                                testo_canonico=canon,
                                lato=lato_c or "",
                            )
                        else:
                            sc = inserisci_voce_anamnesi_in_storia(sc, canon)
                        # Dedup senza reshuffle cronologico (core/SoT preserva ordine)
                        try:
                            from core.storia_clinica_baseline import _parse_sezioni_storia
                            from core.storia_clinica_format import format_anamnesi_bullets
                            from core.storia_clinica_ui import (
                                _estrai_blocchi_longitudinali,
                                _lines_to_edit_text,
                                compone_storia_clinica_da_blocchi_ui,
                            )

                            base, evo, ite = _estrai_blocchi_longitudinali(sc)
                            sez = _parse_sezioni_storia(base)
                            anam_ord = format_anamnesi_bullets(
                                sez.get("anamnesi_remota") or [],
                                preserve_order=True,
                            )
                            anam_ord = _garantisci_voce_in_elenco_anamnesi(
                                anam_ord, canon
                            )
                            sc = compone_storia_clinica_da_blocchi_ui(
                                anamnesi_remota=_lines_to_edit_text(anam_ord),
                                comorbidita=_lines_to_edit_text(
                                    sez.get("comorbidita") or []
                                ),
                                esami=_lines_to_edit_text(sez.get("esami") or []),
                                evoluzione=evo,
                                iter_problema=ite,
                            )
                        except Exception:
                            pass
                        sub["storia_clinica"] = sc
                        sub["storia_clinica_operatore"] = True
                        sub["apr_core_authoritative"] = True
                        cur.execute(
                            "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                            (json.dumps(soap, ensure_ascii=False), analisi_id),
                        )
                        conn.commit()
        except Exception as exc:
            return {"ok": False, "error": f"SOAP non aggiornata: {exc}"}

    # 4) Lateralità opzionale (dopo che la voce è già in anamnesi)
    if dist and lato_c:
        from core.lateralita_chiarimenti_anamnesi import registra_conferma_lateralita

        res = registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=dist,
            lato=lato_c,
            testo_origine=canon,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            prefer_testo_operatore=True,
        )
        if not res.get("ok"):
            return {
                "ok": True,
                "message": (
                    f"Evento aggiunto in anamnesi, ma lateralità non salvata: "
                    f"{res.get('error') or 'errore'}."
                ),
                "flash_level": "warning",
                "testo": canon,
            }
        # Riconferma presenza + dedupe dopo propagazione lateralità.
        if analisi_id is not None:
            try:
                with db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT analisi_soap FROM analisi WHERE id = ?",
                        (analisi_id,),
                    )
                    row = cur.fetchone()
                    if row and row[0]:
                        soap = (
                            json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        )
                        if isinstance(soap, dict):
                            sub = soap.get("subjective")
                            if isinstance(sub, dict):
                                sc = assicura_voce_anamnesi_baseline_in_storia(
                                    str(sub.get("storia_clinica") or ""),
                                    distretto=dist,
                                    testo_canonico=canon,
                                    lato=lato_c,
                                )
                                try:
                                    from core.storia_clinica_baseline import (
                                        _parse_sezioni_storia,
                                    )
                                    from core.storia_clinica_format import (
                                        format_anamnesi_bullets,
                                    )
                                    from core.storia_clinica_ui import (
                                        _estrai_blocchi_longitudinali,
                                        _lines_to_edit_text,
                                        compone_storia_clinica_da_blocchi_ui,
                                    )

                                    base, evo, ite = _estrai_blocchi_longitudinali(sc)
                                    sez = _parse_sezioni_storia(base)
                                    anam_ord = _garantisci_voce_in_elenco_anamnesi(
                                        format_anamnesi_bullets(
                                            sez.get("anamnesi_remota") or []
                                        ),
                                        canon,
                                    )
                                    sc = compone_storia_clinica_da_blocchi_ui(
                                        anamnesi_remota=_lines_to_edit_text(anam_ord),
                                        comorbidita=_lines_to_edit_text(
                                            sez.get("comorbidita") or []
                                        ),
                                        esami=_lines_to_edit_text(
                                            sez.get("esami") or []
                                        ),
                                        evoluzione=evo,
                                        iter_problema=ite,
                                    )
                                except Exception:
                                    pass
                                sub["storia_clinica"] = sc
                                sub["storia_clinica_operatore"] = True
                                cur.execute(
                                    "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                                    (json.dumps(soap, ensure_ascii=False), analisi_id),
                                )
                                conn.commit()
            except Exception:
                pass
        return {
            "ok": True,
            "message": (
                f"Evento aggiunto e lateralità **{lato_c}** registrata per **{dist}**."
            ),
            "flash_level": "success",
            "testo": canon,
        }

    msg = f"Evento aggiunto in anamnesi: «{canon[:80]}»."
    if dist and not lato_c:
        msg += f" Distretto **{dist}**: conferma il lato in griglia."
    return {"ok": True, "message": msg, "flash_level": "success", "testo": canon}
