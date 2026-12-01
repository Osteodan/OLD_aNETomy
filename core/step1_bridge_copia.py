# -*- coding: utf-8 -*-
"""
L2 — Bridge Copia narrativa → `estratto_strutturato` (_2 Step 1 JSON).

Converte l'output Step 1 stile Copia (ANAMNESI / OBIETTIVO / ASSESSMENT / PLAN)
in `estratto_strutturato` compatibile con `sanitize_step1_parsed_inplace` e
`compila_soap_da_narrativa_step1`.

Offline: nessuna chiamata LLM.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.colloquio_trascrizione_clinica import (
    sembra_trascrizione_clinica_organizzata,
    split_sezioni_trascrizione,
)

BRIDGE_VERSION = "l2_v2"

_ESTRATTO_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "evoluzione_rispetto_seduta_precedente",
    "storia_recente_problema_attuale",
    "anamnesi_patologica_remota",
    "farmaci_comorbidita_fattori_rischio",
    "esami_referti_citati",
    "reperti_obiettivi_terapista",
    "piano_esplicito",
    "fattori_aggravanti",
    "fattori_allevianti",
)

_RX_NOTE_OPERATORE = re.compile(r"(?is)\n\s*NOTE\s+OPERATORE\s*:\s*(.*)$")
_RX_ANAM_SUB = re.compile(
    r"(?is)^anamnesi\s*:\s*(.*?)(?=^\s*sintomi\s+riferiti\s*:|\Z)", re.M
)
_RX_SINT_SUB = re.compile(r"(?is)sintomi\s+riferiti\s*:\s*(.*)$")

_RX_FARMACI = re.compile(
    r"(?i)\b("
    r"farmaci\s+cronici|statine|cardioaspirina|metformina|ozempic|"
    r"diabete|psa\s+elevato|ipertensione|colesterolo|terapia\s+(?:con|anti)|"
    r"coronarografia|calcificazione\s+(?:polmonare|delle?\s+arterie)"
    r")\b"
)
_RX_ESAMI = re.compile(
    r"(?i)\b("
    r"risonanza\s+magnetica|\brmn\b|\btac\b|\brx\b|emocromo|ecodoppler|"
    r"fattore\s+reumatoide|esami\s+ematochimici|referto"
    r")\b"
)

_RX_ANAM_ITER_PROBLEMA = re.compile(
    r"(?i)\b("
    r"da\s+\d+[,.]?\d*\s+anni|"
    r"consulenz[ae]|"
    r"senza\s+risoluzione|"
    r"peggiorat[oa]?\s+progressiv|"
    r"numeros[ae]\s+consulenz|"
    r"motivo\s+di\s+consulto|"
    r"iter\s+del\s+problema|"
    r"fisioterapich[ae]|"
    r"osteopatic[he]\s+pregress"
    r")\b"
)
_RX_VITALI = re.compile(r"(?i)\b(altezza|peso)\b|\d+[,.]?\d*\s*m\b|\d+[,.]?\d*\s*kg\b")

# Solo seduta evolutiva: sintomi con confronto andamento → storia (non motivo attuale).
_RX_STORIA_DA_SINTOMI = re.compile(
    r"(?i)\b("
    r"dolore\s+cervicale|"
    r"limitazione\s+del\s+movimento\s+della\s+testa|"
    r"peggiorat[oa]?\s+di\s+notte|"
    r"vas\s+non\s+specificata|"
    r"addorment\w+|"
    r"intorpidimento.*(?:mano|fianco)|"
    r"beneficio.*(?:estensione|collo)|"
    r"estensione\s+d[aà]\s+beneficio|"
    r"dolore\s+al\s+collo\s+in\s+estensione"
    r")\b"
)

# Primo colloquio: solo iter/accertamenti in storia, mai il cartella sintomi.
_RX_STORIA_ITER_ACCERTAMENTI = re.compile(
    r"(?i)\b("
    r"risonanza\s+magnetica|\brmn\b|\btac\b|\brx\b|emocromo|ecodoppler|"
    r"fattore\s+reumatoide|esami\s+ematochimici|coronarografia|"
    r"antinfiammator[oi]|specialist\w*|visita\s+da|consulto\s+con|"
    r"trattament[oi]\s+(?:da|presso|conservativ)|periodo\s+durante|"
    r"esito\s+negativ|senza\s+beneficio"
    r")\b"
)

_RX_FORBIDDEN_POLICY = re.compile(
    r"(?i)\b("
    r"dell['\u2019]?anna|"
    r"prof\.\s|"
    r"note\s+operatore|"
    r"catania|"
    r"gemelli|campus\s+biomedico"
    r")\b"
)

_RX_PIANO_MONITOR_CONSULENZA = re.compile(
    r"(?i)\bmonitorare\s+la\s+risposta\s+al\s+trattamento.*consulenza\b"
)


def is_copia_narrativa_format(narrativa: str) -> bool:
    """True se il testo ha sezioni ANAMNESI/OBIETTIVO stile Copia."""
    return sembra_trascrizione_clinica_organizzata(narrativa or "")


def _dedupe_lines(lines: List[str], *, max_items: int = 40) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for raw in lines:
        s = re.sub(r"\s+", " ", (raw or "").strip())
        if not s:
            continue
        key = s.lower()[:160]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


_RX_SECTION_HEADER_LINE = re.compile(
    r"(?i)^(?:"
    r"anamnesi\s*:|"
    r"anamnesi\s+patologica\s+remota|"
    r"comorbidit[aà]\s+e\s+terapia|"
    r"esami[/\s]*referti\s+in\s+anamnesi|"
    r"sintomi\s+riferiti"
    r")\s*:?\s*\.?\s*$"
)


def _extract_bullets(blob: str) -> List[str]:
    raw = (blob or "").strip()
    if not raw:
        return []
    lines: List[str] = []
    for ln in raw.replace("\r\n", "\n").split("\n"):
        ln = ln.strip()
        if not ln or _RX_SECTION_HEADER_LINE.match(ln):
            continue
        m = re.match(r"^[-*•]\s*(.+)$", ln)
        if m:
            lines.append(m.group(1).strip())
        elif ln.startswith("-") and len(ln) > 1:
            lines.append(ln[1:].strip())
        else:
            if lines and not re.match(r"^(?i)(palpazione|valutazione|anamnesi|sintomi)\b", ln):
                lines[-1] = f"{lines[-1]} {ln}".strip()
            else:
                lines.append(re.sub(r"^(?i)(palpazione tart|valutazione funzionale)\s*:\s*", "", ln).strip())
    return [x for x in lines if x and x.lower() not in {"n/a", "nd", "-"}]


def _split_anamnesi_sintomi(anamnesi_body: str) -> Tuple[str, str]:
    raw = (anamnesi_body or "").strip()
    if not raw:
        return "", ""
    try:
        from core.copia_anamnesi_normalize import parse_copia_anamnesi_section, rebuild_anamnesi_section_copia

        parsed = parse_copia_anamnesi_section(raw)
        sint = str(parsed.get("sintomi_riferiti") or "").strip()
        anam = rebuild_anamnesi_section_copia(
            {k: v for k, v in parsed.items() if k != "sintomi_riferiti"}
        )
        if anam or sint:
            return anam, sint
    except Exception:
        pass
    anam_m = _RX_ANAM_SUB.search(raw)
    sint_m = _RX_SINT_SUB.search(raw)
    if anam_m or sint_m:
        anam = (anam_m.group(1) if anam_m else "").strip()
        sint = (sint_m.group(1) if sint_m else "").strip()
        return anam, sint
    return raw, ""


def _strip_note_operatore(text: str) -> Tuple[str, str]:
    t = (text or "").strip()
    m = _RX_NOTE_OPERATORE.search(t)
    if not m:
        return t, ""
    note = m.group(1).strip()
    body = t[: m.start()].strip()
    return body, note


def _classify_anamnesi_line(line: str) -> str:
    s = (line or "").strip()
    if not s:
        return "skip"
    if _RX_ANAM_ITER_PROBLEMA.search(s):
        return "iter"
    if _RX_ESAMI.search(s) and not _RX_FARMACI.search(s):
        return "esami"
    if _RX_FARMACI.search(s):
        return "farmaci"
    return "remota"


def _route_sintomo_line(line: str, *, modalita: str) -> str:
    s = (line or "").strip()
    if not s:
        return "skip"
    if modalita == "evolutiva" and _RX_STORIA_DA_SINTOMI.search(s):
        return "storia"
    if modalita != "evolutiva":
        if _RX_STORIA_ITER_ACCERTAMENTI.search(s):
            return "storia"
        return "attuale"
    if _RX_STORIA_DA_SINTOMI.search(s):
        return "storia"
    return "attuale"


def _extract_anamnesi_bullets_fallback(narr: str) -> List[str]:
    """Se la sezione ANAMNESI è vuota, estrae bullet dal blocco Anamnesi: nella narrativa."""
    raw = (narr or "").replace("\r\n", "\n")
    m = re.search(
        r"(?is)(?:^|\n)\s*anamnesi\s*:\s*(.*?)(?=\n\s*sintomi\s+riferiti\s*:|\n\s*OBIETTIVO|\Z)",
        raw,
    )
    if not m:
        return []
    return _extract_bullets(m.group(1))


def _split_cervical_compound(line: str) -> List[str]:
    s = (line or "").strip()
    if not s:
        return []
    if re.search(r"(?i)dolore\s+cervicale", s) and re.search(r"(?i)notte|limitazione\s+del\s+movimento", s):
        out = ["Dolore cervicale"]
        tail = re.sub(r"(?i)^.*?dolore\s+cervicale\s*,?\s*", "", s).strip(" ,.-")
        if tail:
            out.append(tail)
        return out
    return [s]


def _normalize_reperto_line(line: str) -> Optional[str]:
    s = (line or "").strip()
    if not s:
        return None
    if re.search(r"(?i)\brigidit[aà]\s+generale\b", s):
        return None
    if re.search(
        r"(?i)\bvassoio\b|piede\s+[Aa]\s+vassoio|sollevamento.*vassoio|movimento\s+del\s+vassoio",
        s,
    ):
        try:
            from core.soap_output_polish import normalizza_marker_test_vassoio

            norm = normalizza_marker_test_vassoio(s)
            if norm and re.search(r"(?i)test\s+vassoio|vassoio", norm):
                return norm
        except Exception:
            pass
        return "Test vassoio: deficit di controllo del sollevamento gamba."
    if re.search(r"(?i)(?:test\s+di\s+)?torsione.*ginocchio", s):
        return "Limitazione/torsione ginocchio in seduta."
    if re.search(r"(?i)(?:mobilit[aà]|torsione).*caviglia|caviglia.*blocc", s):
        return "Limitazione/torsione caviglia in seduta."
    s = re.sub(r"(?i)^(?:palpazione\s+)?(?:tart\s*:\s*)?", "", s).strip()
    s = re.sub(r"(?i)^mobilit[aà]\s+cervicale\s*:\s*", "Mobilità cervicale: ", s)
    s = re.sub(r"(?i)^rom\s+", "ROM ", s)
    return s or None


def _parse_obiettivo(body: str) -> List[str]:
    raw = (body or "").strip()
    if not raw:
        return []
    raw = re.sub(r"(?im)^palpazione\s+tart\s*:\s*", "", raw, count=1)
    parts = re.split(r"(?im)^valutazione\s+funzionale\s*:\s*", raw, maxsplit=1)
    chunks = parts if len(parts) > 1 else [raw]
    bullets: List[str] = []
    for chunk in chunks:
        bullets.extend(_extract_bullets(chunk))
    out: List[str] = []
    for b in bullets:
        norm = _normalize_reperto_line(b)
        if norm:
            out.append(norm)
    return _dedupe_lines(out, max_items=15)


def _scrub_policy_text(text: str) -> str:
    from core.soap_compila_da_step1 import scrub_visit_geolocation_it

    s = scrub_visit_geolocation_it(text or "")
    s = re.sub(r"(?i)\ba\s+catania\b", "specialista", s)
    s = re.sub(r"(?i)\bosteopatico\s+a\s+[A-ZÀ-Ú][a-zàèéìòù]+\b", "trattamento specialista", s)
    return s.strip()


def apply_bridge_policy_inplace(data: Dict[str, Any]) -> Dict[str, int]:
    """
    L4 minimo integrato nel bridge: rimuove voci con riferimenti vietati in SOAP anonima.
    Ritorna conteggi {escluso_n, suggerimenti_n}.
    """
    if not isinstance(data, dict):
        return {"escluso_n": 0, "suggerimenti_n": 0}
    estr = data.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return {"escluso_n": 0, "suggerimenti_n": 0}

    escluso = 0
    suggerimenti = 0

    def _filter_list(key: str, *, drop_forbidden: bool = True) -> None:
        nonlocal escluso, suggerimenti
        raw = estr.get(key)
        if not isinstance(raw, list):
            return
        kept: List[str] = []
        for item in raw:
            s = _scrub_policy_text(str(item or ""))
            if not s:
                continue
            if drop_forbidden and _RX_FORBIDDEN_POLICY.search(s):
                escluso += 1
                continue
            if drop_forbidden and key == "piano_esplicito" and _RX_PIANO_MONITOR_CONSULENZA.search(s):
                escluso += 1
                continue
            if s != str(item):
                suggerimenti += 1
            kept.append(s)
        estr[key] = kept

    for k in _ESTRATTO_KEYS:
        _filter_list(k)

    cmr = data.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        for ck in ("ipotesi_cliniche", "osservazioni_generiche", "ipotesi_o_filoni_da_verificare"):
            lst = cmr.get(ck)
            if not isinstance(lst, list):
                continue
            kept_c: List[str] = []
            for item in lst:
                s = str(item or "").strip()
                if not s or _RX_FORBIDDEN_POLICY.search(s):
                    if s:
                        escluso += 1
                    continue
                kept_c.append(s)
            cmr[ck] = kept_c

    note = str(data.get("note_operatore_integrale") or "").strip()
    if note:
        data["note_operatore_integrale"] = ""

    narr = str(data.get("narrativa_clinica_estratta") or "")
    if narr and _RX_FORBIDDEN_POLICY.search(narr):
        data["narrativa_clinica_estratta"] = re.sub(
            r"(?is)\n\s*NOTE\s+OPERATORE\s*:.*$", "", narr
        ).strip()
        escluso += 1

    data["estratto_strutturato"] = estr
    return {"escluso_n": escluso, "suggerimenti_n": suggerimenti}


def bridge_copia_narrativa_to_step1_parsed(
    narrativa: str,
    *,
    modalita: str = "primo",
    apply_policy: bool = False,
    run_sanitize: bool = True,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Converte narrativa Copia in payload Step 1 _2 (estratto_strutturato + CMR).

    `run_sanitize`: esegue `sanitize_step1_parsed_inplace` (reorganize + clinical_facts).
    """
    narr = (narrativa or "").replace("\r\n", "\n").strip()
    try:
        from core.soap_step1_invariants import apply_narrativa_step1_invariants

        narr = apply_narrativa_step1_invariants(narr)
    except Exception:
        pass
    sections = split_sezioni_trascrizione(narr)

    anam_body, sint_body = _split_anamnesi_sintomi(sections.get("ANAMNESI") or "")
    sintesi = (sections.get("SINTESI") or "").strip()
    if sintesi:
        from core.step1_subjective_smistamento import sintesi_bullets_for_sintomi

        sintesi_sintomi = sintesi_bullets_for_sintomi(sintesi)
        if sintesi_sintomi:
            prefix = "\n".join(f"- {x}" for x in sintesi_sintomi)
            sint_body = f"{prefix}\n{sint_body}".strip() if sint_body else prefix
    obj_body = sections.get("OBIETTIVO") or ""
    ass_body = sections.get("VALUTAZIONE EVOLUTIVA") or ""
    plan_body, note_op = _strip_note_operatore(sections.get("PLAN") or "")

    estratto: Dict[str, List[str]] = {k: [] for k in _ESTRATTO_KEYS}

    anam_lines = _extract_bullets(anam_body)
    if not anam_lines:
        anam_lines = _extract_anamnesi_bullets_fallback(narr)

    for line in anam_lines:
        bucket = _classify_anamnesi_line(line)
        if bucket == "remota":
            if _RX_VITALI.search(line) or not _RX_FARMACI.search(line):
                estratto["anamnesi_patologica_remota"].append(line)
            else:
                estratto["farmaci_comorbidita_fattori_rischio"].append(line)
        elif bucket == "farmaci":
            estratto["farmaci_comorbidita_fattori_rischio"].append(line)
        elif bucket == "esami":
            estratto["esami_referti_citati"].append(line)
        elif bucket == "iter":
            estratto["storia_recente_problema_attuale"].append(line)

    for line in _extract_bullets(sint_body):
        if _RX_SECTION_HEADER_LINE.match(line):
            continue
        cleaned = _scrub_policy_text(line)
        for part in _split_cervical_compound(cleaned):
            dest = _route_sintomo_line(part, modalita=modalita)
            if dest == "storia":
                estratto["storia_recente_problema_attuale"].append(part)
            elif dest == "attuale":
                estratto["sintomi_attuali"].append(part)

    estratto["reperti_obiettivi_terapista"] = _parse_obiettivo(obj_body)

    assessment = _dedupe_lines(_extract_bullets(ass_body), max_items=8)
    piano = _dedupe_lines(_extract_bullets(plan_body), max_items=6)

    estratto["piano_esplicito"] = piano

    if modalita == "evolutiva":
        pass
    else:
        estratto["evoluzione_rispetto_seduta_precedente"] = []
        estratto["sintomi_invariati_rispetto_baseline"] = []

    for key in _ESTRATTO_KEYS:
        estratto[key] = _dedupe_lines(estratto[key])

    try:
        from core.step1_subjective_smistamento import hygiene_estratto_smistamento_inplace

        hygiene_estratto_smistamento_inplace(
            estratto, evolutiva=(modalita == "evolutiva")
        )
    except Exception:
        pass

    if modalita != "evolutiva" and not estratto["anamnesi_patologica_remota"]:
        for line in _extract_anamnesi_bullets_fallback(narr):
            if _classify_anamnesi_line(line) == "remota" and not _RX_VITALI.search(line):
                estratto["anamnesi_patologica_remota"].append(line)
        estratto["anamnesi_patologica_remota"] = _dedupe_lines(
            estratto["anamnesi_patologica_remota"], max_items=18
        )

    parsed: Dict[str, Any] = {
        "narrativa_clinica_estratta": narr,
        "estratto_strutturato": estratto,
        "clinical_medical_reasoning": {
            "ipotesi_cliniche": list(assessment),
            "osservazioni_generiche": list(assessment),
        },
        "note_operatore_integrale": note_op,
        "_bridge_version": BRIDGE_VERSION,
        "_step1_modalita": modalita if modalita in ("primo", "evolutiva") else "primo",
    }
    try:
        from core.cmr_supervisione import cmr_ha_contenuto, sintetizza_cmr_da_step1_parsed

        cmr_canon = sintetizza_cmr_da_step1_parsed(parsed)
        if cmr_ha_contenuto(cmr_canon):
            parsed["clinical_medical_reasoning"] = cmr_canon
    except Exception:
        pass

    if apply_policy:
        apply_bridge_policy_inplace(parsed)

    if run_sanitize:
        from core.step1_pipeline import sanitize_step1_parsed_inplace

        sanitize_step1_parsed_inplace(parsed, transcript=(transcript or "").strip())
        try:
            from core.step1_subjective_smistamento import hygiene_estratto_smistamento_inplace

            hygiene_estratto_smistamento_inplace(
                parsed.get("estratto_strutturato") or {},
                evolutiva=(modalita == "evolutiva"),
            )
        except Exception:
            pass
    elif (transcript or "").strip():
        try:
            from core.anamnesi_remota_estrazione import (
                arricchisci_estratto_da_transcript_grezzo_inplace,
            )

            arricchisci_estratto_da_transcript_grezzo_inplace(parsed, transcript)
        except Exception:
            pass

    return parsed


def reconcile_estratto_da_copia_transcript_inplace(
    data: Dict[str, Any],
    transcript: str,
) -> List[str]:
    """
    Allinea ``estratto_strutturato`` al blocco ANAMNESI del colloquio Copia (testo operatore).

    Quando il terapista incolla la cartella strutturata, quella sezione è la fonte
    autorevole per anamnesi remota, comorbidità ed esami — il JSON Step 1 LLM spesso
    omette voci (es. «Rachide lombare») o misclassifica sintomi attuali in remoto.
    """
    warnings: List[str] = []
    if not isinstance(data, dict) or not (transcript or "").strip():
        return warnings
    try:
        from core.colloquio_trascrizione_clinica import (
            sembra_trascrizione_clinica_organizzata,
            split_sezioni_trascrizione,
        )
        from core.copia_anamnesi_normalize import parse_copia_anamnesi_section
        from core.step1_subjective_smistamento import classifica_riga_subiettiva
    except Exception:
        return warnings
    if not sembra_trascrizione_clinica_organizzata(transcript):
        return warnings

    anam_sec = (split_sezioni_trascrizione(transcript).get("ANAMNESI") or "").strip()
    if not anam_sec:
        return warnings

    parsed = parse_copia_anamnesi_section(anam_sec)
    estr = data.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return warnings

    evolutiva = data.get("_step1_modalita") == "evolutiva"

    rem_src = [
        str(x).strip()
        for x in (parsed.get("anamnesi_remota") or [])
        if str(x).strip()
    ]
    if rem_src:
        rem_clean: List[str] = []
        for ln in rem_src:
            dest = classifica_riga_subiettiva(ln, evolutiva=evolutiva)
            if dest == "sintomo":
                continue
            rem_clean.append(ln)
        rem_clean = _dedupe_lines(rem_clean, max_items=18)
        n_before = len(estr.get("anamnesi_patologica_remota") or [])
        if rem_clean != list(estr.get("anamnesi_patologica_remota") or []):
            estr["anamnesi_patologica_remota"] = rem_clean
            warnings.append(
                f"anamnesi_patologica: allineata a Copia transcript ({n_before}→{len(rem_clean)})."
            )

    com_src = [
        str(x).strip()
        for x in (parsed.get("comorbidita") or [])
        if str(x).strip()
    ]
    if com_src:
        com_ded = _dedupe_lines(com_src, max_items=35)
        cur = [
            str(x).strip()
            for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
            if str(x).strip()
        ]
        if len(com_ded) >= len(cur):
            estr["farmaci_comorbidita_fattori_rischio"] = com_ded

    ex_src = [
        str(x).strip()
        for x in (parsed.get("esami") or [])
        if str(x).strip()
    ]
    if ex_src:
        ex_ded = _dedupe_lines(ex_src, max_items=35)
        cur_ex = [
            str(x).strip()
            for x in (estr.get("esami_referti_citati") or [])
            if str(x).strip()
        ]
        if len(ex_ded) >= len(cur_ex):
            estr["esami_referti_citati"] = ex_ded

    data["estratto_strutturato"] = estr
    data["_copia_transcript_reconciled"] = True
    return warnings


def estratto_strutturato_usabile(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    """True se gli array contengono abbastanza contenuto per compilare SOAP."""
    from core.soap_compila_da_step1 import _estratto_strutturato_usabile

    return _estratto_strutturato_usabile(step1_parsed) is not None
