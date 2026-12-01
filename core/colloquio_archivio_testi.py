# -*- coding: utf-8 -*-
"""Grezzo + bozza trascrizione clinica organizzata (Step 1); grezzo eliminato dopo verifica."""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

from core.colloquio_trascrizione_clinica import (
    normalizza_trascrizione_clinica,
    sembra_trascrizione_clinica_organizzata,
    split_sezioni_trascrizione,
    trascrizione_organizzata_valida,
)

# DB column names (unchanged for migration)
CAMPI_ARCHIVIO = (
    "testo_colloquio_grezzo",
    "testo_colloquio_pulito",
    "testo_colloquio_pulito_verificato",
    "testo_colloquio_pulito_verificato_at",
)

_PLACEHOLDER_SEZIONE = "(Nessun dato clinico esplicito in seduta per questa sezione.)"


def _bullet_block(items: Any) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    if not isinstance(items, list):
        return ""
    for raw in items:
        s = re.sub(r"\s+", " ", str(raw or "").strip())
        if not s:
            continue
        if s.startswith(("-", "*", "•")):
            s = s.lstrip("-*• ").strip()
        key = s.lower()[:120]
        if not key or key in seen:
            continue
        seen.add(key)
        lines.append(f"- {s}")
    return "\n".join(lines)


def _anamnesi_da_timeline_ec(step1_parsed: Dict[str, Any]) -> str:
    """APR da `_step1_normalized.timeline_anamnesi` (schema EC) + farmaci profilo."""
    n = step1_parsed.get("_step1_normalized")
    if not isinstance(n, dict):
        n = {}
        # A volte il normalized è solo sulla SOAP allegata
        soap = step1_parsed.get("analisi_soap") or step1_parsed.get("soap")
        if isinstance(soap, dict) and isinstance(soap.get("_step1_normalized"), dict):
            n = soap["_step1_normalized"]
    bullets: list[str] = []
    seen: set[str] = set()
    for it in n.get("timeline_anamnesi") or []:
        if not isinstance(it, dict):
            continue
        line = str(it.get("terminologia_clinica") or it.get("evento") or "").strip()
        lato = str(it.get("lato") or "").strip()
        if lato and lato.lower() not in line.lower():
            line = f"{line} ({lato})" if line else lato
        if not line:
            continue
        key = re.sub(r"\s+", " ", line.lower())[:120]
        if key in seen:
            continue
        seen.add(key)
        bullets.append(f"- {line}")
    farm = (n.get("profilo_sistemico") or {}) if isinstance(n.get("profilo_sistemico"), dict) else {}
    for f in farm.get("farmaci") or []:
        t = str(f or "").strip()
        if not t:
            continue
        key = f"farmaco {t.lower()}"[:120]
        if key in seen:
            continue
        seen.add(key)
        bullets.append(f"- Terapia farmacologica: {t}")
    return "\n".join(bullets).strip()


def _obiettivo_da_step1_ec(step1_parsed: Dict[str, Any]) -> Tuple[str, str]:
    """Palpazione / funzionale da EC normalized o estratto legacy."""
    n = step1_parsed.get("_step1_normalized")
    if not isinstance(n, dict):
        n = {}
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
    palp_items = list(n.get("reperti_esame_seduta") or []) or list(
        estr.get("reperti_obiettivi_terapista") or []
    )
    funz_items = list(n.get("test_funzionali_seduta") or [])
    return _bullet_block(palp_items), _bullet_block(funz_items)


def corpi_anamnesi_sintomi_da_step1(step1_parsed: Dict[str, Any]) -> Tuple[str, str]:
    """
    Corpi «Anamnesi:» / «Sintomi riferiti:» da inventario Step 1 (no LLM).

    Sintomi: ``_soap_sintomi_riferiti`` (lead+domini) se ricco, altrimenti da estratto.
    Anamnesi: APR atomici + farmaci/comorbidità (+ esami citati se presenti).
    Con pipeline EC: fallback da ``timeline_anamnesi`` se lo schema legacy è vuoto.
    """
    if not isinstance(step1_parsed, dict):
        return "", ""
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}

    anam_parts: list[str] = []
    for key in (
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
    ):
        block = _bullet_block(estr.get(key))
        if block:
            anam_parts.append(block)
    anam = "\n".join(anam_parts).strip()
    if not anam:
        anam = _anamnesi_da_timeline_ec(step1_parsed)
        # Specchio su estratto legacy così i sync successivi non riscrivono placeholder
        if anam and isinstance(estr, dict):
            lines = [
                re.sub(r"^[-•*]\s*", "", ln).strip()
                for ln in anam.splitlines()
                if ln.strip()
            ]
            if lines:
                estr.setdefault("anamnesi_patologica_remota", lines)
                step1_parsed["estratto_strutturato"] = estr

    sint = str(step1_parsed.get("_soap_sintomi_riferiti") or "").strip()
    if len(sint) < 80 or (
        sint
        and not re.search(r"(?m)^\s*-\s+\S", sint)
        and len(estr.get("sintomi_attuali") or []) >= 2
    ):
        try:
            from core.step1_longitudinale import (
                format_motivo_descrizione,
                motivo_sintomi_da_estratto,
            )

            mot = motivo_sintomi_da_estratto(estr, evolutiva=False)
            if mot:
                rebuilt = format_motivo_descrizione(mot).strip()
                if rebuilt and (
                    len(sint) < 80
                    or (
                        not re.search(r"(?m)^\s*-\s+\S", sint)
                        and re.search(r"(?m)^\s*-\s+\S", rebuilt)
                    )
                ):
                    sint = rebuilt
        except Exception:
            pass
    if sint:
        try:
            from core.soap_extract_quality import arricchisci_completezza_hpi_motivo_s

            transcript = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("testo_colloquio_grezzo")
                or ""
            ).strip()
            sint = arricchisci_completezza_hpi_motivo_s(
                sint, transcript=transcript
            ).strip()
        except Exception:
            try:
                from core.soap_extract_quality import formatta_descrizione_sintomi_elenco_domini

                transcript = str(
                    step1_parsed.get("_testo_colloquio_grezzo")
                    or step1_parsed.get("testo_colloquio_grezzo")
                    or ""
                ).strip()
                sint = formatta_descrizione_sintomi_elenco_domini(
                    sint, transcript=transcript
                ).strip()
            except Exception:
                pass
    if not sint:
        sintomi_lines = _bullet_block(estr.get("sintomi_attuali"))
        storia_lines = _bullet_block(estr.get("storia_recente_problema_attuale"))
        sint = "\n".join(x for x in (sintomi_lines, storia_lines) if x).strip()
    # Anti-empty Anamnesi: se APR/farmaci presenti, non lasciare placeholder
    if not anam:
        for key in (
            "anamnesi_patologica_remota",
            "farmaci_comorbidita_fattori_rischio",
            "esami_referti_citati",
        ):
            block = _bullet_block(estr.get(key))
            if block:
                anam = block
                break
    return anam, sint


def _score_corpo_s(text: str) -> int:
    """Euristica anti-shrink: lunghezza + marker multi-dominio / HPI / APR."""
    t = (text or "").strip()
    if not t or t == _PLACEHOLDER_SEZIONE:
        return 0
    score = len(t)
    low = t.lower()
    for m in (
        "cervical",
        "lomb",
        "mastic",
        "spalla",
        "ginocch",
        "anno",
        "mesi",
        "notturn",
        "ortoped",
        "percorso",
        "sinistr",
        "destr",
        "scafoide",
        "come motivo",
        "\n- ",
    ):
        if m in low:
            score += 40
    score += 25 * len(re.findall(r"(?m)^\s*-\s+", t))
    return score


def _sintomi_riferiti_sono_mash(text: str) -> bool:
    """True se Sintomi riferiti (o blocco S) è prosa mash senza lead+bullet etichettati."""
    t = str(text or "")
    if not t.strip():
        return False
    # Estrai corpo Sintomi se presente
    m = re.search(
        r"(?is)sintomi\s+riferiti\s*:\s*(.*?)(?=\n\s*OBIETTIVO|\n\s*VALUTAZIONE|\n\s*PLAN|\Z)",
        t,
    )
    body = (m.group(1) if m else t).strip()
    if len(body) < 40:
        return False
    n_bullets = len(re.findall(r"(?m)^\s*-\s+\S", body))
    if n_bullets >= 2:
        return False
    # Prosa continua con ≥2 domini senza elenco → mash
    low = body.lower()
    dom_hits = sum(
        1
        for d in ("cervical", "lomb", "spalla", "mano", "mastic", "ginocch", "brux")
        if d in low
    )
    return dom_hits >= 2 and "come motivo" not in low


def _estrai_corpo_anamnesi_da_organizzato(organizzato: str) -> str:
    """Corpo dopo «Anamnesi:» (prima di Sintomi riferiti), senza placeholder."""
    raw = (organizzato or "").replace("\r\n", "\n")
    m = re.search(
        r"(?is)Anamnesi\s*:\s*(.*?)(?=\n\s*Sintomi\s+riferiti\s*:|\n\s*OBIETTIVO|\Z)",
        raw,
    )
    if not m:
        return ""
    body = (m.group(1) or "").strip()
    if not body or body == _PLACEHOLDER_SEZIONE:
        return ""
    return body


def patch_sezione_anamnesi_in_organizzato(
    organizzato: str,
    *,
    anamnesi: str,
    sintomi: str,
) -> str:
    """
    Sostituisce solo il blocco ANAMNESI (Anamnesi + Sintomi riferiti).
    Preserva OBIETTIVO / ASSESSMENT / PLAN se già presenti.
    Non forza placeholder Anamnesi se il testo precedente aveva già APR.
    """
    prev_anam = _estrai_corpo_anamnesi_da_organizzato(organizzato)
    anam = (anamnesi or "").strip() or prev_anam or _PLACEHOLDER_SEZIONE
    sint = (sintomi or "").strip() or _PLACEHOLDER_SEZIONE
    # Evita doppio prefisso «Anamnesi:» / leak OAP nella prosa S
    sint = re.sub(r"(?is)\bOBIETTIVO(?:\s*\([^)]*\))?\s*:.*$", "", sint).strip()
    new_sog = f"Anamnesi: {anam}\nSintomi riferiti: {sint}"

    raw = (organizzato or "").replace("\r\n", "\n").strip()
    if not raw:
        out = f"ANAMNESI (Soggettivo):\n{new_sog}"
        return normalizza_trascrizione_clinica(out) or out

    sec = split_sezioni_trascrizione(raw)
    if sec.get("__body__") and "ANAMNESI" not in sec:
        # Nessuna sezione riconosciuta: se sembra stub S, sostituisci tutto col soggettivo
        out = f"ANAMNESI (Soggettivo):\n{new_sog}"
        return normalizza_trascrizione_clinica(out) or out

    parts = [f"ANAMNESI (Soggettivo):\n{new_sog}"]
    obj = (sec.get("OBIETTIVO") or "").strip()
    if obj:
        parts.append(f"OBIETTIVO (se eseguito):\n{obj}")
    ass = (sec.get("VALUTAZIONE EVOLUTIVA") or "").strip()
    if ass:
        parts.append(f"VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\n{ass}")
    plan = (sec.get("PLAN") or "").strip()
    if plan:
        parts.append(f"PLAN:\n{plan}")
    out = "\n\n".join(parts).strip()
    return normalizza_trascrizione_clinica(out) or out


def patch_sezione_obiettivo_in_organizzato(
    organizzato: str,
    *,
    palpazione: str = "",
    funzionale: str = "",
) -> str:
    """Riempie Palpazione TART / Valutazione funzionale se ancora placeholder."""
    raw = (organizzato or "").replace("\r\n", "\n").strip()
    if not raw:
        return raw
    palp = (palpazione or "").strip()
    funz = (funzionale or "").strip()
    if not palp and not funz:
        return raw
    sec = split_sezioni_trascrizione(raw)
    obj = (sec.get("OBIETTIVO") or "").strip()

    def _is_ph(s: str) -> bool:
        t = (s or "").strip()
        return (not t) or t == _PLACEHOLDER_SEZIONE or "nessun dato clinico" in t.lower()

    # Estrai corpi esistenti
    m_p = re.search(
        r"(?is)Palpazione\s+TART\s*:\s*(.*?)(?=\n\s*Valutazione\s+funzionale\s*:|\Z)",
        obj,
    )
    m_f = re.search(r"(?is)Valutazione\s+funzionale\s*:\s*(.*)\Z", obj)
    cur_p = (m_p.group(1).strip() if m_p else "")
    cur_f = (m_f.group(1).strip() if m_f else "")
    new_p = cur_p if not _is_ph(cur_p) else (palp or _PLACEHOLDER_SEZIONE)
    new_f = cur_f if not _is_ph(cur_f) else (funz or _PLACEHOLDER_SEZIONE)
    if new_p == cur_p and new_f == cur_f and obj:
        return raw
    new_obj = f"Palpazione TART: {new_p}\nValutazione funzionale: {new_f}"
    parts: list[str] = []
    anam = (sec.get("ANAMNESI") or "").strip()
    if anam:
        parts.append(f"ANAMNESI (Soggettivo):\n{anam}")
    parts.append(f"OBIETTIVO (se eseguito):\n{new_obj}")
    ass = (sec.get("VALUTAZIONE EVOLUTIVA") or "").strip()
    if ass:
        parts.append(f"VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\n{ass}")
    plan = (sec.get("PLAN") or "").strip()
    if plan:
        parts.append(f"PLAN:\n{plan}")
    out = "\n\n".join(parts).strip()
    return normalizza_trascrizione_clinica(out) or out


def sync_narrativa_organizzata_da_inventario_inplace(step1_parsed: Dict[str, Any]) -> bool:
    """
    Dopo enrich inventario S: riscrive ANAMNESI in ``narrativa_clinica_estratta``
    (e quindi la bozza pulito se ricostruita da lì). Idempotente, no LLM, anti-shrink.
    """
    if not isinstance(step1_parsed, dict):
        return False
    anam, sint = corpi_anamnesi_sintomi_da_step1(step1_parsed)
    if not anam and not sint:
        return False

    prev = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    prev_sec = split_sezioni_trascrizione(prev) if prev else {}
    prev_anam_body = (prev_sec.get("ANAMNESI") or prev or "").strip()

    patched = patch_sezione_anamnesi_in_organizzato(
        prev, anamnesi=anam, sintomi=sint
    )
    if not (patched or "").strip():
        return False

    palp, funz = _obiettivo_da_step1_ec(step1_parsed)
    if palp or funz:
        patched = patch_sezione_obiettivo_in_organizzato(
            patched, palpazione=palp, funzionale=funz
        )

    new_sec = split_sezioni_trascrizione(patched)
    new_anam_body = (new_sec.get("ANAMNESI") or patched).strip()
    # Preferisci lead+bullet inventario se la S precedente è mash LLM senza elenco.
    force_bullets = _sintomi_riferiti_sono_mash(prev_anam_body) and bool(
        re.search(r"(?m)^\s*-\s+\S", new_anam_body)
    )
    if (
        not force_bullets
        and _score_corpo_s(new_anam_body) < _score_corpo_s(prev_anam_body)
        and prev_anam_body
    ):
        # Anti-shrink: non sostituire una S già più ricca
        return False

    if patched.strip() == prev:
        return False
    step1_parsed["narrativa_clinica_estratta"] = patched.strip()
    return True


def trascrizione_template_da_step1_parsed(step1_parsed: Dict[str, Any]) -> str:
    """Template ANAMNESI/OBIETTIVO/PLAN da estratto Step 1 (sanitizzato), non da SOAP Gemini."""
    from core.clinical_extract_step1 import _narrativa_da_estratto_strutturato
    from core.colloquio_trascrizione_clinica import ricostruisci_trascrizione_da_soap
    from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

    narr = (_narrativa_da_estratto_strutturato(step1_parsed) or "").strip()
    if not narr:
        # Fallback: narrativa già sincronizzata da inventario (lead+domini / APR)
        return str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    soap = compila_soap_da_narrativa_step1(narr, step1_parsed=step1_parsed)
    rebuilt = (ricostruisci_trascrizione_da_soap(soap) or "").strip()
    if not rebuilt:
        return str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    anam, sint = corpi_anamnesi_sintomi_da_step1(step1_parsed)
    if anam or sint:
        return patch_sezione_anamnesi_in_organizzato(
            rebuilt, anamnesi=anam, sintomi=sint
        )
    return rebuilt


def prepara_trascrizione_da_step1(
    testo_per_soap: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Testo da salvare in `testo_colloquio_pulito` (normalizzato se possibile)."""
    if isinstance(step1_parsed, dict):
        try:
            import copy

            from core.step1_pipeline import sanitize_step1_parsed_inplace

            parsed = copy.deepcopy(step1_parsed)
            sanitize_step1_parsed_inplace(parsed)
            try:
                sync_narrativa_organizzata_da_inventario_inplace(parsed)
            except Exception:
                pass

            # 1) Se la narrativa organizzata ha già O/A/P + S da inventario, usala
            narr_sync = str(parsed.get("narrativa_clinica_estratta") or "").strip()
            if narr_sync and sembra_trascrizione_clinica_organizzata(narr_sync):
                anam, sint = corpi_anamnesi_sintomi_da_step1(parsed)
                if anam or sint:
                    narr_sync = patch_sezione_anamnesi_in_organizzato(
                        narr_sync, anamnesi=anam, sintomi=sint
                    )
                palp, funz = _obiettivo_da_step1_ec(parsed)
                if palp or funz:
                    narr_sync = patch_sezione_obiettivo_in_organizzato(
                        narr_sync, palpazione=palp, funzionale=funz
                    )
                norm = normalizza_trascrizione_clinica(narr_sync)
                if (norm or narr_sync).strip():
                    return (norm or narr_sync).strip()

            # 2) Patch inventario su bozza organizzata passata (preserva O/A/P dello stub)
            raw_in = (testo_per_soap or "").strip()
            if raw_in and (
                sembra_trascrizione_clinica_organizzata(raw_in) or "ANAMNESI" in raw_in.upper()
            ):
                anam, sint = corpi_anamnesi_sintomi_da_step1(parsed)
                if anam or sint:
                    patched = patch_sezione_anamnesi_in_organizzato(
                        raw_in, anamnesi=anam, sintomi=sint
                    )
                    if patched and (
                        _score_corpo_s(patched) > _score_corpo_s(raw_in)
                        or (
                            _sintomi_riferiti_sono_mash(raw_in)
                            and re.search(r"(?m)^\s*-\s+\S", patched or "")
                        )
                    ):
                        norm = normalizza_trascrizione_clinica(patched)
                        return (norm or patched).strip()

            # 3) Template da estratto + patch ANAMNESI inventario
            tpl = trascrizione_template_da_step1_parsed(parsed)
            if tpl.strip():
                norm = normalizza_trascrizione_clinica(tpl)
                return norm or tpl.strip()
        except Exception:
            pass
        from core.clinical_extract_step1 import synthesize_narrativa_from_parsed_step1

        syn = synthesize_narrativa_from_parsed_step1(step1_parsed)
        if syn.strip():
            try:
                sync_narrativa_organizzata_da_inventario_inplace(step1_parsed)
                patched = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
                if patched and _score_corpo_s(patched) >= _score_corpo_s(syn):
                    syn = patched
            except Exception:
                pass
            norm = normalizza_trascrizione_clinica(syn)
            return norm or syn.strip()

    raw = (testo_per_soap or "").strip()
    if raw:
        if isinstance(step1_parsed, dict):
            try:
                anam, sint = corpi_anamnesi_sintomi_da_step1(step1_parsed)
                if anam or sint:
                    patched = patch_sezione_anamnesi_in_organizzato(
                        raw, anamnesi=anam, sintomi=sint
                    )
                    if patched and _score_corpo_s(patched) > _score_corpo_s(raw):
                        raw = patched
            except Exception:
                pass
        norm = normalizza_trascrizione_clinica(raw)
        if norm:
            return norm
        if sembra_trascrizione_clinica_organizzata(raw):
            return raw
    return ""


def estrai_trascrizione_organizzata_da_risultati_analisi(risultati: Optional[Dict[str, Any]]) -> str:
    """Trascrizione Step 1 da payload analisi (clinical_source o SOAP)."""
    if not isinstance(risultati, dict):
        return ""
    cs = risultati.get("clinical_source_json")
    if isinstance(cs, dict):
        n = (cs.get("narrativa_organizzata") or "").strip()
        if n:
            norm = normalizza_trascrizione_clinica(n)
            return norm or n
    soap = risultati.get("analisi_soap")
    if isinstance(soap, dict):
        from core.colloquio_trascrizione_clinica import ricostruisci_trascrizione_da_soap

        return ricostruisci_trascrizione_da_soap(soap)
    return ""


def estrai_trascrizione_da_analisi_record(analisi: Optional[Dict[str, Any]]) -> str:
    """Come sopra, da riga `analisi` idratata (SOAP + clinical_source_json)."""
    if not isinstance(analisi, dict):
        return ""
    cs = analisi.get("clinical_source_json")
    if isinstance(cs, dict):
        n = (cs.get("narrativa_organizzata") or "").strip()
        if n:
            norm = normalizza_trascrizione_clinica(n)
            return norm or n
    soap = analisi.get("analisi_soap")
    if isinstance(soap, dict):
        from core.colloquio_trascrizione_clinica import ricostruisci_trascrizione_da_soap

        return ricostruisci_trascrizione_da_soap(soap)
    return ""


def arricchisci_colloquio(colloquio: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not colloquio or not isinstance(colloquio, dict):
        return colloquio
    c = colloquio
    if c.get("testo_colloquio_pulito_verificato") is None:
        c["testo_colloquio_pulito_verificato"] = 0
    grezzo = (c.get("testo_colloquio_grezzo") or "").strip()
    organizzato = (c.get("testo_colloquio_pulito") or "").strip()
    legacy = (c.get("testo_colloquio") or "").strip()
    if not grezzo and not organizzato and legacy:
        if c.get("testo_colloquio_pulito_verificato"):
            c["testo_colloquio_pulito"] = legacy
        elif c.get("data_analisi") and sembra_trascrizione_clinica_organizzata(legacy):
            # Bozza Step 1 solo con analisi attiva; altrimenti legacy minimizzato resterebbe fantasma in lista.
            c["testo_colloquio_pulito"] = legacy
        elif not sembra_trascrizione_clinica_organizzata(legacy):
            c["testo_colloquio_grezzo"] = legacy
    return c


def testo_grezzo(colloquio: Dict[str, Any]) -> str:
    arricchisci_colloquio(colloquio)
    return (colloquio.get("testo_colloquio_grezzo") or "").strip()


def testo_organizzato_bozza(colloquio: Dict[str, Any]) -> str:
    arricchisci_colloquio(colloquio)
    return (colloquio.get("testo_colloquio_pulito") or "").strip()


def testo_pulito(colloquio: Dict[str, Any]) -> str:
    """Alias colonna DB `testo_colloquio_pulito` = bozza trascrizione organizzata."""
    return testo_organizzato_bozza(colloquio)


def non_ripopolare_bozza_step1_da_analisi_archiviata() -> bool:
    """
    Policy UI: dopo «Svuota bozza» / reimport ASR la bozza resta vuota.

    L'ultima riga ``analisi`` può ancora contenere una SOAP da cui ricostruire
    ANAMNESI/OBIETTIVO/…: usarla per ripopolare il pannello (e il DB) faceva
    riapparire la vecchia bozza. La bozza torna solo da ``testo_colloquio_pulito``
    scritto da una **nuova** analisi AI.
    """
    return True


def pulizia_verificata(colloquio: Dict[str, Any]) -> bool:
    arricchisci_colloquio(colloquio)
    return bool(int(colloquio.get("testo_colloquio_pulito_verificato") or 0))


def ha_trascrizione_organizzata(colloquio: Dict[str, Any]) -> bool:
    arricchisci_colloquio(colloquio)
    pulito = testo_organizzato_bozza(colloquio)
    if not pulito:
        return False
    ok, _ = trascrizione_organizzata_valida(testo_grezzo(colloquio), pulito)
    return ok


def ha_grezzo_in_attesa_verifica(colloquio: Dict[str, Any]) -> bool:
    arricchisci_colloquio(colloquio)
    return (
        bool(testo_grezzo(colloquio))
        and bool(testo_organizzato_bozza(colloquio))
        and not pulizia_verificata(colloquio)
    )


def grezzo_per_pipeline_ai(colloquio: Dict[str, Any]) -> str:
    g = testo_grezzo(colloquio)
    if g:
        return g
    legacy = (colloquio.get("testo_colloquio") or "").strip()
    if not legacy:
        return ""
    try:
        from core.soap_pipeline_b.grezzo_source import is_step1_scaffolding

        if is_step1_scaffolding(legacy):
            return ""
    except Exception:
        pass
    return legacy


def trascrizione_per_ui(colloquio: Dict[str, Any]) -> str:
    """Testo colloquio da mostrare: bozza Step 1 se presente (anche pre-verifica)."""
    if pulizia_verificata(colloquio):
        return testo_organizzato_bozza(colloquio) or (colloquio.get("testo_colloquio") or "").strip()
    o = testo_organizzato_bozza(colloquio)
    if o:
        return o
    return ""


# Retrocompatibilità nomi precedenti
referto_per_ui = trascrizione_per_ui
ha_referto_ai = ha_trascrizione_organizzata
referto_valido_per_archivio = trascrizione_organizzata_valida
normalizza_referto_step1 = normalizza_trascrizione_clinica


def referto_simile_a_grezzo(grezzo: str, pulito: str, **kw) -> bool:
    from core.colloquio_trascrizione_clinica import organizzato_simile_a_grezzo

    return organizzato_simile_a_grezzo(grezzo, pulito, **kw)


def referto_ha_struttura_cartella(pulito: str) -> bool:
    return sembra_trascrizione_clinica_organizzata(pulito)
