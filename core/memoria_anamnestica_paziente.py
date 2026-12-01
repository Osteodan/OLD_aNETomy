# -*- coding: utf-8 -*-
"""
Memoria anamnestica **stabile** del paziente (traumi, chirurgia, patologie, farmaci).

Separata dalla sintomatologia variabile di seduta (``descrizione_sintomi`` / Altri Sintomi /
Evoluzione). Persistita in ``pazienti.core_anamnesi_json["memoria_stabile"]`` e
sincronizzata anche in ``anamnesi_persistente`` (testo leggibile per i prompt).

Box referto / UI: **Anamnesi patologica e comorbidità**
(= anamnesi remota + comorbidità/farmaci; esami restano sezione a parte).
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from core.storia_clinica_ui import (
    LABEL_ANAMNESI,
    LABEL_COMORB,
    LABEL_ESAMI,
    split_storia_clinica_per_ui,
)

SEZIONI = ("anamnesi_remota", "comorbidita", "esami")

# Voci curate con ``fonte_operatore=True`` (ex form «Modifica Dati Paziente»,
# ora nascosto in UI profilo). Non passa dai filtri corpus
# (``_is_fatto_stabile_valido`` / esclusioni remota): è anamnesi curata a mano.
KEY_OPERATORE = "operatore"

# Titolo unico richiesto in UI/PDF
LABEL_BOX_ANAMNESI_COMORB = "Anamnesi patologica e comorbidità"

_RX_SINTOMO_VARIABILE = re.compile(
    r"(?i)\b(?:"
    r"oggi|in\s+questa\s+seduta|nel\s+colloquio\s+attuale|"
    r"ultimamente|di\s+recente|da\s+qualche\s+giorno|"
    r"peggiorat[oa]|migliorat[oa]|rispetto\s+alla\s+scorsa|"
    r"motivo\s+di\s+consulto|sintomi?\s+riferit|"
    r"senza\s+risoluzione\s+del\s+problema|"
    r"ha\s+consultato\s+diversi\s+specialisti"
    r")\b"
)

# Frammenti narrativi / ASR non ammessi come fatto atomico
_RX_SPAZZATURA_NARRATIVA = re.compile(
    r"(?i)(?:"
    r"^complessa\.?|"
    r"^con\s+pregressi|"
    r"pregressi\s+traumi\s+significativi\s+includono|"
    r"^trattata\s+con|"
    r"^probabilmente\s+correlat|"
    r"\bstoria\s+clinica\s+recente\b|"
    r"\bha\s+frequentato\s+il\s+centro\b|"
    r"\bsenza\s+risoluzione\b|"
    r".{0,40}\ba\s+circa\s*$|"
    r".{0,20}\bdiagnosticata\s+a\s+circa\s*$|"
    # Prosa multi-evento: «… a 17 anni. A circa 50 anni è stata diagnosticata…»
    r"\.\s+A\s+circa\s+\d+\s+anni\b|"
    r"\bdiagnosticata\s+coxartrosi\b.*\bprotesi\b|"
    r"\bprotesi\b.*\bepicondilit"
    r")"
)

# Terapie PRN / occasionali → non memoria stabile cronica
_RX_TERAPIA_TRANSITORIA = re.compile(
    r"(?i)\b(?:"
    r"se\s+necessario|al\s+bisogno|sos|prn|"
    r"uso\s+occasionale|uso\s+parziale|se\s+serve|"
    r"per\s+la\s+sera,\s+se"
    r")\b"
)

_RX_FATTI_STABILI = re.compile(
    r"(?i)\b(?:"
    r"frattur|trauma|incident|intervent|operat|chirurg|protesi|artroscop|"
    r"distacco|ricostruzion|coxartros|artros|epat|diabet|ipertens|"
    r"farmac|terapia|aspirin|cardioaspirin|tiroid|ernia|epicondilit|"
    r"commozion|ematoma|scafoide|omero|anca|spalla|gomito|polso|"
    r"radio|naso|cranio|PSA|pressione|calcificaz"
    r")\b"
)


def _vuota() -> Dict[str, List[str]]:
    return {k: [] for k in SEZIONI}


def _norm_line(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    t = re.sub(r"^[-*•]\s*", "", t).strip()
    t = re.sub(r"^[;,:.\-–—]+\s*", "", t).strip()
    return t


def _norm_key(s: str) -> str:
    t = _norm_line(s).lower()
    t = re.sub(r"[^\wàèéìòù\s]", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


# Dopo ``[WHO: …]`` un nuovo fatto clinico (maiuscola / bullet), non dettaglio della stessa voce.
_RX_WHO_NEXT_FACT = re.compile(
    r"(\[[Ww][Hh][Oo]\s*:[^\]]*\])\s+(?=(?:[-•*]\s*)?[A-ZÀ-Ü0-9])"
)
# Fatti APR concatenati senza [WHO:] tra loro (es. «…(in terapia) Intervento/protesi…»).
# Solo dopo ``)`` / ``]``: evita split mid-frase («diagnosticata coxartrosi»).
_RX_APR_STARTER_INLINE = re.compile(
    r"(?<=[\)\]])\s+(?=("
    r"Intervento(?:/protesi)?|Frattura\b|Trauma\s+cran|Ematoma\b|"
    r"Diabete\b|Ipertensione\b|Ipercolesterolemia\b|"
    r"Terapia\s+(?:farmacologica|antiaggregante)|Coxartrosi\b|Artroplast"
    r")\b)",
    re.I,
)


def _spezza_blob_canone_who(raw: str) -> str:
    """Inserisce newline tra fatti canone P2 concatenati su una riga (``…] NextFact``)."""
    s = str(raw or "")
    if not s.strip():
        return s
    if re.search(r"(?i)\[who:", s) and (
        len(re.findall(r"(?i)\[who:", s)) >= 2 or "\n" not in s
    ):
        s = _RX_WHO_NEXT_FACT.sub(r"\1\n- ", s)
    # Anche senza WHO: starter clinici tipici dopo chiusura fatto precedente
    if re.search(r"(?i)\[who:", s) or len(s) > 120:
        s = _RX_APR_STARTER_INLINE.sub("\n- ", s)
    return s


def _spezza_riga_apr_se_mash(line: str) -> List[str]:
    """Se la riga è un mash di eventi APR, spezza con lo stesso splitter dello scrub.

    Solo layout: non inventa fatti. Se lo splitter non trova più atomi, lascia la riga.
    """
    t = _norm_line(line)
    if not t:
        return []
    # Riga già corta / un solo fatto: non toccare
    if len(t) < 70 and t.count(" ") < 10:
        return [t]
    try:
        from core.soap_extract_quality import _spezza_atomi_apr

        parts = [_norm_line(p) for p in (_spezza_atomi_apr(t) or []) if _norm_line(p)]
    except Exception:
        parts = []
    if len(parts) > 1:
        return [p for p in parts if len(p) >= 8]
    return [t]


def _atomizza_testo(text: str) -> List[str]:
    """Spezza sia newline sia elenchi inline « - » / «; ».

    Non spezza su em/en dash `` — `` / `` – ``: nel canone P2 sono
    separatori voce—dettaglio ([WHO:]), non elenchi.

    Spezza anche mashup canone ``… [WHO: X] FattoDue [WHO: Y]`` senza newline
    e mash Gemini monolinea senza ``-`` (bug UI: box anamnesi come unico paragrafo).
    """
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    # Tolgi solo il titolo di sezione in testa (resto = fatti)
    raw = re.sub(
        r"(?is)^\s*(?:###\s*)?anamnesi\s+patologica(?:\s+e\s+comorbidit[aà]|\s+remota)?"
        r"(?:\s*\([^)]*\))?\s*:?\s*",
        "",
        raw,
        count=1,
    ).strip()
    raw = _spezza_blob_canone_who(raw)
    raw = re.sub(r"\s+[•]\s+", "\n- ", raw)
    # Solo hyphen ASCII come bullet inline (non —/– del canone voce+[WHO:])
    raw = re.sub(r"(?:^|\s)-\s+", "\n- ", raw)
    out: List[str] = []
    for line in raw.splitlines():
        t = _norm_line(line)
        if not t:
            continue
        if re.match(
            r"(?i)^(?:anamnesi\s+patologica|comorbidit[aà]\s+e\s+terapia|esami[/\s]*referti)\b",
            t,
        ):
            continue
        # Una riga può ancora contenere più [WHO:] se il lookahead ha fallito
        if len(re.findall(r"(?i)\[who:", t)) >= 2:
            sub = _spezza_blob_canone_who(t)
            if "\n" in sub:
                for sub_ln in sub.splitlines():
                    for st in _spezza_riga_apr_se_mash(sub_ln):
                        if len(st) >= 8:
                            out.append(st)
                continue
        if t.count(";") >= 1 and len(t) > 80 and not re.search(r"(?i)\[who:", t):
            pezzi = [_norm_line(p) for p in t.split(";")]
        else:
            pezzi = [t]
        for p in pezzi:
            if not p:
                continue
            for atom in _spezza_riga_apr_se_mash(p):
                if len(atom) < 8:
                    continue
                try:
                    from core.soap_extract_quality import _e_frammento_apr_da_scartare

                    if _e_frammento_apr_da_scartare(atom):
                        continue
                except Exception:
                    pass
                out.append(atom)
    return out


def format_bullet_body_anamnesi(text: str) -> str:
    """Corpo box anamnesi: un fatto per riga con ``- `` (anche da blob monolinea / mash)."""
    atoms = _atomizza_testo(text)
    if not atoms:
        # Preserva newline esistenti anche se atomize non ha trovato pezzi ≥8
        raw = (text or "").replace("\r\n", "\n").strip()
        if not raw:
            return ""
        kept: List[str] = []
        for ln in raw.split("\n"):
            s = _norm_line(ln)
            if s and not re.match(
                r"(?i)^(?:anamnesi\s+patologica|comorbidit[aà]\s+e\s+terapia|esami[/\s]*referti)\b",
                s,
            ):
                kept.append(f"- {s}")
        return "\n".join(kept) if kept else raw
    return "\n".join(f"- {a}" for a in atoms if a)


def _lines_from_text(text: str) -> List[str]:
    return _atomizza_testo(text)


def _conta_marcatori_stabili(t: str) -> int:
    return len(_RX_FATTI_STABILI.findall(t or ""))


def _is_fatto_stabile_valido(line: str) -> bool:
    t = _norm_line(line)
    if len(t) < 8 or len(t) > 180:
        return False
    try:
        from core.soap_extract_quality import _e_frammento_apr_da_scartare

        if _e_frammento_apr_da_scartare(t):
            return False
    except Exception:
        pass
    if _RX_SPAZZATURA_NARRATIVA.search(t):
        return False
    if _RX_SINTOMO_VARIABILE.search(t):
        return False
    if _RX_TERAPIA_TRANSITORIA.search(t):
        return False
    if re.match(r"(?i)^(con|e|che|di|a|in|per|trattata|trattato|probabilmente)\b", t) and not _RX_FATTI_STABILI.search(
        t[:40]
    ):
        return False
    if t.endswith((" a circa", " diagnosticata a circa", " includono")):
        return False
    # Titoli di sezione finiti nel corpo come «fatti»
    if re.match(
        r"(?i)^(?:anamnesi\s+patologica|comorbidit[aà]\s+e\s+terapia|esami[/\s]*referti)\b",
        t,
    ):
        return False
    n_dot = t.count(".")
    n_mark = _conta_marcatori_stabili(t)
    if n_dot >= 1 and len(t) > 110:
        return False
    if n_mark >= 3 and len(t) > 100:
        return False
    try:
        from core.soap_subjective_separation import is_contenuto_dinamico_seduta

        if is_contenuto_dinamico_seduta(t):
            return False
    except Exception:
        pass
    if not _RX_FATTI_STABILI.search(t) and len(t) > 90:
        return False
    return True


def _is_transitorio(line: str) -> bool:
    return not _is_fatto_stabile_valido(line)


_RX_LATERALITA = re.compile(r"\b(?:sinistr[oa]|destr[oa]|sx|dx)\b", re.I)


def _norm_key_dedupe(s: str) -> str:
    """Chiave per merge: ignora lateralità così «omero» e «omero sinistro» collassano."""
    t = _norm_key(s)
    t = _RX_LATERALITA.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _preferisci_bullet(a: str, b: str) -> str:
    """Tra due fatti equivalenti preferisci lateralità / dettaglio clinico (più lungo)."""
    a_n, b_n = _norm_line(a), _norm_line(b)
    a_lat = bool(_RX_LATERALITA.search(a_n))
    b_lat = bool(_RX_LATERALITA.search(b_n))
    if a_lat and not b_lat:
        return a_n
    if b_lat and not a_lat:
        return b_n
    return a_n if len(a_n) >= len(b_n) else b_n


def _merge_lines(existing: Sequence[str], incoming: Sequence[str]) -> List[str]:
    """Preferisce il fatto più specifico (lateralità) a pari contenuto."""
    out: List[str] = []
    keys: List[str] = []
    for raw in list(existing or []) + list(incoming or []):
        t = _norm_line(raw)
        if not t or not _is_fatto_stabile_valido(t):
            continue
        k = _norm_key_dedupe(t)
        if not k:
            continue
        done = False
        for i, ek in enumerate(keys):
            if k == ek or (len(k) > 18 and (k in ek or ek in k)):
                out[i] = _preferisci_bullet(out[i], t)
                keys[i] = _norm_key_dedupe(out[i])
                done = True
                break
        if not done:
            out.append(t)
            keys.append(k)
    return out[:60]


def normalizza_memoria(raw: Any) -> Dict[str, List[str]]:
    base = _vuota()
    if not isinstance(raw, dict):
        return base
    for k in SEZIONI:
        lines = raw.get(k)
        if isinstance(lines, str):
            lines = _lines_from_text(lines)
        if not isinstance(lines, list):
            continue
        base[k] = _merge_lines([], [str(x) for x in lines if str(x).strip()])
    return base


def _atomizza_operatore(text: str) -> List[str]:
    """Layout-only per il testo digitato dall'operatore: una voce per riga.

    Nessun filtro clinico: l'operatore è la fonte, non un candidato da validare.
    """
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    raw = re.sub(
        r"(?is)^\s*(?:###\s*)?anamnesi\s+patologica(?:\s+e\s+comorbidit[aà]|\s+remota)?"
        r"(?:\s*\([^)]*\))?\s*:?\s*",
        "",
        raw,
        count=1,
    ).strip()
    raw = re.sub(r"\s+[•]\s+", "\n- ", raw)
    raw = re.sub(r"(?:^|\s)-\s+", "\n- ", raw)
    out: List[str] = []
    for line in raw.splitlines():
        t = _norm_line(line)
        if not t or len(t) < 3:
            continue
        if re.match(
            r"(?i)^(?:anamnesi\s+patologica|comorbidit[aà]\s+e\s+terapia|esami[/\s]*referti)\b",
            t,
        ):
            continue
        out.append(t)
    return out


def _merge_lines_operatore(*gruppi: Sequence[str]) -> List[str]:
    """Unione additiva senza filtro clinico: dedupe per chiave, ordine preservato."""
    out: List[str] = []
    keys: List[str] = []
    for gruppo in gruppi:
        for raw in gruppo or []:
            for t in _atomizza_operatore(str(raw or "")):
                k = _norm_key_dedupe(t)
                if not k:
                    continue
                done = False
                for i, ek in enumerate(keys):
                    if k == ek or (len(k) > 18 and (k in ek or ek in k)):
                        # A pari contenuto tieni la voce più specifica (lateralità/dettaglio)
                        out[i] = _preferisci_bullet(out[i], t)
                        keys[i] = _norm_key_dedupe(out[i])
                        done = True
                        break
                if not done:
                    out.append(t)
                    keys.append(k)
    return out[:60]


def normalizza_memoria_operatore(raw: Any) -> Dict[str, List[str]]:
    """Come ``normalizza_memoria`` ma senza scartare righe: voci operatore."""
    base = _vuota()
    if not isinstance(raw, dict):
        return base
    for k in SEZIONI:
        v = raw.get(k)
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            continue
        base[k] = _merge_lines_operatore([str(x) for x in v if str(x).strip()])
    return base


def _blocco_operatore_da_master(master: Any) -> Dict[str, List[str]]:
    ms = master.get("memoria_stabile") if isinstance(master, dict) else None
    blocco = ms.get(KEY_OPERATORE) if isinstance(ms, dict) else None
    return normalizza_memoria_operatore(blocco if isinstance(blocco, dict) else {})


def _unisci_blocco_operatore(
    mem: Dict[str, List[str]],
    op: Dict[str, List[str]],
) -> Dict[str, List[str]]:
    """Riaccoda le voci operatore: mai perse dai filtri corpus né da un merge auto."""
    if not memoria_ha_contenuto(op):
        return mem
    return {
        k: _merge_lines_operatore(mem.get(k) or [], op.get(k) or []) for k in SEZIONI
    }


def carica_anamnesi_operatore(db, paziente_id: str) -> Dict[str, List[str]]:
    """Voci anamnestiche digitate dall'operatore nel profilo paziente."""
    if not db or not paziente_id:
        return _vuota()
    try:
        from core.anamnesi_master_core import (
            carica_master_dict,
            ensure_pazienti_anamnesi_columns,
        )

        ensure_pazienti_anamnesi_columns(db)
        return _blocco_operatore_da_master(carica_master_dict(db, paziente_id))
    except Exception:
        return _vuota()


def memoria_ha_contenuto(mem: Dict[str, List[str]]) -> bool:
    return any(mem.get(k) for k in SEZIONI)


def memoria_sembra_inquinata(mem: Dict[str, List[str]]) -> bool:
    """True se predominano frammenti narrativi / ASR / prose multi-evento."""
    lines = []
    for k in SEZIONI:
        lines.extend(mem.get(k) or [])
    if not lines:
        return False
    bad = 0
    long_n = 0
    for x in lines:
        t = str(x or "")
        if (
            not _is_fatto_stabile_valido(t)
            or _RX_SPAZZATURA_NARRATIVA.search(t)
            or (t.count(".") >= 1 and len(t) > 110)
            or (_conta_marcatori_stabili(t) >= 3 and len(t) > 100)
        ):
            bad += 1
        if len(t) > 140:
            long_n += 1
    return bad >= 1 or long_n >= 1


def compone_testo_anamnesi_persistente(
    mem: Dict[str, List[str]],
    *,
    filtra: bool = True,
) -> str:
    """Testo libero per ``pazienti.anamnesi_persistente`` / prompt.

    ``filtra=False``: memoria già normalizzata o curata dall'operatore — nessuna
    riga va scartata, altrimenti il blocco che entra nel prompt SOAP perde voci.
    """
    m = normalizza_memoria(mem) if filtra else normalizza_memoria_operatore(mem)
    parti: List[str] = []
    # Un unico box logico in testa
    anam = m.get("anamnesi_remota") or []
    comorb = m.get("comorbidita") or []
    if anam or comorb:
        body_lines = [f"- {x}" for x in anam] + [f"- {x}" for x in comorb]
        parti.append(f"{LABEL_BOX_ANAMNESI_COMORB}:\n" + "\n".join(body_lines))
    esami = m.get("esami") or []
    if esami:
        parti.append(f"{LABEL_ESAMI}:\n" + "\n".join(f"- {x}" for x in esami))
    return "\n\n".join(parti).strip()


def compone_box_anamnesi_comorbidita(mem_or_blocchi: Dict[str, Any]) -> str:
    """Testo unico per il box UI/PDF (remota + comorbidità).

    Editor operatore: nessuna riga viene scartata, altrimenti una voce digitata
    a mano sparisce dal box al reload e sembra «non salvata».
    """
    if "anamnesi_remota" in (mem_or_blocchi or {}) or "comorbidita" in (mem_or_blocchi or {}):
        anam = _atomizza_operatore(
            mem_or_blocchi.get("anamnesi_remota", "")
            if isinstance(mem_or_blocchi.get("anamnesi_remota"), str)
            else "\n".join(mem_or_blocchi.get("anamnesi_remota") or [])
        )
        comorb = _atomizza_operatore(
            mem_or_blocchi.get("comorbidita", "")
            if isinstance(mem_or_blocchi.get("comorbidita"), str)
            else "\n".join(mem_or_blocchi.get("comorbidita") or [])
        )
    else:
        anam, comorb = [], []
    all_lines = _merge_lines_operatore(anam, comorb)
    return "\n".join(f"- {x}" for x in all_lines if x)


def split_box_anamnesi_comorbidita(
    testo: str,
    *,
    strict: bool = True,
) -> Dict[str, List[str]]:
    """Dal box unico → smista in remota vs comorbidità/farmaci.

    ``strict=True`` (default): filtra con ``_is_fatto_stabile_valido`` (memoria/core).
    ``strict=False``: salvataggio editor operatore — tiene ogni riga non vuota,
    altrimenti testi lunghi/multi-frase digitati in S vengono scartati e
    ``storia_clinica`` si salva vuota con lock operatore. Non passa dal filtro
    esclusione di ``smista_righe_anamnesi_remota`` (che droppava edit liberi).
    """
    # Normalizza layout prima dello split (mash monolinea → un bullet per riga)
    lines = _lines_from_text(format_bullet_body_anamnesi(testo) if testo else "")
    if strict:
        try:
            from core.storia_clinica_format import smista_righe_anamnesi_remota

            anam, comorb = smista_righe_anamnesi_remota(lines)
        except Exception:
            anam, comorb = list(lines), []
        return {
            "anamnesi_remota": _merge_lines([], anam),
            "comorbidita": _merge_lines([], comorb),
        }
    # Operatore: classifica farmaci vs remota senza scartare righe
    anam: List[str] = []
    comorb: List[str] = []
    try:
        from core.storia_clinica_format import _is_farmaco_comorbidita_line
    except Exception:
        _is_farmaco_comorbidita_line = lambda _s: False  # type: ignore
    for raw in lines:
        s = _norm_line(raw)
        if not s:
            continue
        if _is_farmaco_comorbidita_line(s):
            comorb.append(s)
        else:
            anam.append(s)
    return {
        "anamnesi_remota": anam,
        "comorbidita": comorb,
    }


def _memoria_da_voci_master(master: Dict[str, Any]) -> Dict[str, List[str]]:
    voci = master.get("voci") if isinstance(master, dict) else None
    if not isinstance(voci, list):
        return _vuota()
    lines = []
    for v in voci:
        if isinstance(v, dict):
            t = str(v.get("t") or "").strip()
        else:
            t = str(v or "").strip()
        if t:
            lines.append(t)
    try:
        from core.storia_clinica_format import smista_righe_anamnesi_remota

        anam, comorb = smista_righe_anamnesi_remota(lines)
    except Exception:
        anam, comorb = lines, []
    return normalizza_memoria({"anamnesi_remota": anam, "comorbidita": comorb, "esami": []})


def carica_memoria_stabile(db, paziente_id: str) -> Dict[str, List[str]]:
    """Memoria stabile + voci operatore (queste ultime sempre incluse)."""
    return _unisci_blocco_operatore(
        _carica_memoria_stabile_auto(db, paziente_id),
        carica_anamnesi_operatore(db, paziente_id),
    )


def _carica_memoria_stabile_auto(db, paziente_id: str) -> Dict[str, List[str]]:
    if not db or not paziente_id:
        return _vuota()
    try:
        from core.anamnesi_master_core import (
            carica_master_dict,
            ensure_pazienti_anamnesi_columns,
        )
        from core.anagrafica_access_codici import norm_codice_paziente

        ensure_pazienti_anamnesi_columns(db)
        master = carica_master_dict(db, paziente_id)
        mem = normalizza_memoria(master.get("memoria_stabile"))
        if memoria_ha_contenuto(mem) and not memoria_sembra_inquinata(mem):
            return mem
        # Preferisci voci master pulite se memoria_stabile è inquinata/vuota
        from_voci = _memoria_da_voci_master(master)
        if memoria_ha_contenuto(from_voci):
            return from_voci
        pid = norm_codice_paziente(paziente_id)
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT anamnesi_persistente FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
                (pid,),
            )
            row = cur.fetchone()
        testo = str(row[0] or "") if row else ""
        if testo.strip() and not memoria_sembra_inquinata(
            normalizza_memoria({"anamnesi_remota": _lines_from_text(testo)})
        ):
            blocchi = split_storia_clinica_per_ui(testo)
            parsed = normalizza_memoria(
                {
                    "anamnesi_remota": _lines_from_text(blocchi.get("anamnesi_remota", "")),
                    "comorbidita": _lines_from_text(blocchi.get("comorbidita", "")),
                    "esami": _lines_from_text(blocchi.get("esami", "")),
                }
            )
            # Anche header «Anamnesi patologica e comorbidità»
            if not memoria_ha_contenuto(parsed):
                parsed = normalizza_memoria(
                    split_box_anamnesi_comorbidita(testo)
                )
            if memoria_ha_contenuto(parsed) and not memoria_sembra_inquinata(parsed):
                return parsed
    except Exception:
        pass
    return _vuota()


def salva_memoria_stabile(
    db,
    paziente_id: str,
    memoria: Dict[str, Any],
    *,
    sync_anamnesi_persistente: bool = True,
    fonte_operatore: bool = False,
) -> Dict[str, List[str]]:
    """Persiste la memoria stabile del paziente.

    ``fonte_operatore=True`` (path API / ex form profilo, ora nascosto in UI):
    le voci sono curate a mano, quindi vengono salvate **senza** filtro clinico
    e tracciate nel sotto-blocco ``operatore``, così nessun merge automatico
    successivo può scartarle.
    """
    mem = (
        normalizza_memoria_operatore(memoria)
        if fonte_operatore
        else normalizza_memoria(memoria)
    )
    if not db or not paziente_id:
        return mem
    try:
        from core.anamnesi_master_core import (
            carica_master_dict,
            ensure_pazienti_anamnesi_columns,
            salva_master_dict,
        )
        from core.anagrafica_access_codici import norm_codice_paziente

        ensure_pazienti_anamnesi_columns(db)
        master = carica_master_dict(db, paziente_id)
        if not isinstance(master, dict):
            master = {"voci": []}
        if fonte_operatore:
            op = mem
        else:
            op = _blocco_operatore_da_master(master)
            mem = _unisci_blocco_operatore(mem, op)
        master["memoria_stabile"] = {
            **{k: list(mem.get(k) or []) for k in SEZIONI},
            KEY_OPERATORE: {k: list(op.get(k) or []) for k in SEZIONI},
            "aggiornato_at": datetime.now().isoformat(timespec="seconds"),
        }
        salva_master_dict(db, paziente_id, master)

        if sync_anamnesi_persistente:
            testo = compone_testo_anamnesi_persistente(mem, filtra=False)
            pid = norm_codice_paziente(paziente_id)
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE pazienti SET anamnesi_persistente = ? WHERE id = ? AND data_eliminazione IS NULL",
                    (testo, pid),
                )
                conn.commit()
    except Exception as e:
        try:
            print(f"[WARN] salva_memoria_stabile fallito per paziente {paziente_id}: {e}")
        except Exception:
            pass
    return mem


def estrai_baseline_da_soap(soap: Dict[str, Any]) -> Dict[str, List[str]]:
    """Solo blocchi stabili da S — esclude sintomi/evoluzione/Altri Sintomi."""
    if not isinstance(soap, dict):
        return _vuota()
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except Exception:
            sub = {}
    if not isinstance(sub, dict):
        return _vuota()
    storia = str(sub.get("storia_clinica") or "")
    blocchi = split_storia_clinica_per_ui(storia, subjective=sub)
    return normalizza_memoria(
        {
            "anamnesi_remota": _lines_from_text(blocchi.get("anamnesi_remota", "")),
            "comorbidita": _lines_from_text(blocchi.get("comorbidita", "")),
            "esami": _lines_from_text(blocchi.get("esami", "")),
        }
    )


def aggiorna_memoria_da_soap(
    db,
    paziente_id: str,
    soap: Dict[str, Any],
) -> Dict[str, List[str]]:
    """
    Aggiorna memoria da SOAP baseline.
    Se la memoria salvata è inquinata, la **sostituisce** con i fatti puliti.
    """
    nuovo = estrai_baseline_da_soap(soap)
    raw_saved_unfiltered: Dict[str, List[str]] = _vuota()
    op: Dict[str, List[str]] = _vuota()
    # Integra voci master; valuta inquinamento sul raw non filtrato
    try:
        from core.anamnesi_master_core import carica_master_dict

        master = carica_master_dict(db, paziente_id)
        ms = master.get("memoria_stabile") if isinstance(master, dict) else {}
        op = _blocco_operatore_da_master(master)
        op_keys = {
            _norm_key_dedupe(x) for k in SEZIONI for x in (op.get(k) or []) if x
        }
        if isinstance(ms, dict):
            for k in SEZIONI:
                v = ms.get(k) or []
                if isinstance(v, str):
                    v = _lines_from_text(v)
                # Le voci operatore non entrano nel giudizio di inquinamento:
                # sono curate a mano e non devono far scartare il resto.
                raw_saved_unfiltered[k] = [
                    str(x)
                    for x in v
                    if str(x).strip() and _norm_key_dedupe(str(x)) not in op_keys
                ]
        from_voci = _memoria_da_voci_master(master if isinstance(master, dict) else {})
        nuovo = {
            k: _merge_lines(nuovo.get(k) or [], from_voci.get(k) or []) for k in SEZIONI
        }
    except Exception:
        pass

    raw_norm = normalizza_memoria(raw_saved_unfiltered)
    if (
        memoria_sembra_inquinata(raw_saved_unfiltered)
        or not memoria_ha_contenuto(raw_norm)
    ):
        merged = nuovo
    else:
        merged = {
            k: _merge_lines(raw_norm.get(k) or [], nuovo.get(k) or []) for k in SEZIONI
        }
    # Le voci operatore sopravvivono a qualsiasi ricostruzione automatica.
    merged = _unisci_blocco_operatore(merged, op)
    return salva_memoria_stabile(db, paziente_id, merged)


def ricostruisci_memoria_stabile_da_analisi_residue(
    db,
    paziente_id: str,
) -> Dict[str, List[str]]:
    """
    Dopo eliminazione analisi/colloquio: **sostituisce** la memoria stabile
    con i soli fatti APR ancora presenti nelle SOAP residue (scrubbate).

    Evita che mashup / prosa S-A di un'analisi cancellata restino in
    ``memoria_stabile`` / ``anamnesi_persistente`` e rientrino alla ri-analisi.
    """
    if not db or not paziente_id:
        return _vuota()
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        pid = norm_codice_paziente(paziente_id)
    except Exception:
        pid = str(paziente_id)

    soaps: List[Dict[str, Any]] = []
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT analisi_soap FROM analisi WHERE paziente_id = ? "
                "AND analisi_soap IS NOT NULL",
                (pid,),
            )
            for row in cur.fetchall() or []:
                raw = row[0]
                if isinstance(raw, str) and raw.strip():
                    try:
                        obj = json.loads(raw)
                    except Exception:
                        continue
                elif isinstance(raw, dict):
                    obj = raw
                else:
                    continue
                if isinstance(obj, dict):
                    soaps.append(obj)
    except Exception:
        soaps = []

    if not soaps:
        return salva_memoria_stabile(db, paziente_id, _vuota())

    merged = _vuota()
    for soap in soaps:
        try:
            from core.soap_extract_quality import scrub_storia_clinica_apr_su_soap

            scrub_storia_clinica_apr_su_soap(soap)
        except Exception:
            pass
        part = estrai_baseline_da_soap(soap)
        for k in SEZIONI:
            merged[k] = _merge_lines(merged.get(k) or [], part.get(k) or [])

    return salva_memoria_stabile(db, paziente_id, normalizza_memoria(merged))


def _compone_storia_seed(
    merged: Dict[str, List[str]],
    *,
    evoluzione: str = "",
    iter_problema: str = "",
    motivazioni_percorso: str = "",
) -> str:
    parti: List[str] = []
    anam = [x for x in (merged.get("anamnesi_remota") or []) if _norm_line(x)]
    comorb = [x for x in (merged.get("comorbidita") or []) if _norm_line(x)]
    if anam or comorb:
        body = "\n".join(f"- {x}" for x in anam + comorb)
        parti.append(f"{LABEL_BOX_ANAMNESI_COMORB}:\n{body}")
    esami = [x for x in (merged.get("esami") or []) if _norm_line(x)]
    if esami:
        parti.append(f"{LABEL_ESAMI}:\n" + "\n".join(f"- {x}" for x in esami))
    body = "\n\n".join(parti).strip()
    evo_lines = _lines_from_text(evoluzione)
    if evo_lines:
        body = (
            (body + "\n\n" if body else "")
            + "Evoluzione rispetto seduta precedente:\n"
            + "\n".join(f"- {x}" for x in evo_lines)
        ).strip()
    iter_lines = _lines_from_text(iter_problema)
    if iter_lines:
        from core.storia_clinica_ui import LABEL_ITER

        body = (
            (body + "\n\n" if body else "")
            + f"{LABEL_ITER}:\n"
            + "\n".join(f"- {x}" for x in iter_lines)
        ).strip()
    if (motivazioni_percorso or "").strip():
        try:
            from core.seduta_percorso_clinico import inserisci_sezione_motivazioni

            body = inserisci_sezione_motivazioni(body, motivazioni_percorso).strip()
        except Exception:
            pass
    return body


def seed_storia_clinica_da_memoria(
    soap: Dict[str, Any],
    memoria: Dict[str, List[str]],
) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    mem = normalizza_memoria(memoria)
    if not memoria_ha_contenuto(mem):
        return soap
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except Exception:
            sub = {}
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    if sub.get("storia_clinica_operatore"):
        return soap

    storia = str(sub.get("storia_clinica") or "")
    blocchi = split_storia_clinica_per_ui(storia, subjective=sub)
    cur = {
        "anamnesi_remota": _lines_from_text(blocchi.get("anamnesi_remota", "")),
        "comorbidita": _lines_from_text(blocchi.get("comorbidita", "")),
        "esami": _lines_from_text(blocchi.get("esami", "")),
    }
    merged = {k: _merge_lines(mem.get(k) or [], cur.get(k) or []) for k in SEZIONI}
    nuova = _compone_storia_seed(
        merged,
        evoluzione=blocchi.get("evoluzione", "") or "",
        iter_problema=blocchi.get("iter", "") or "",
        motivazioni_percorso=blocchi.get("motivazioni_percorso", "") or "",
    )
    if nuova.strip():
        sub["storia_clinica"] = nuova
        soap["subjective"] = sub
        soap["_memoria_anamnestica_seeded"] = True
    return soap


def applica_memoria_stabile_a_soap(db, paziente_id: str, soap: Dict[str, Any]) -> Dict[str, Any]:
    mem = carica_memoria_stabile(db, paziente_id)
    soap = seed_storia_clinica_da_memoria(soap, mem)
    soap = assicura_box_anamnesi_in_soap(soap)
    return inietta_anamnesi_operatore_in_soap(
        soap, carica_anamnesi_operatore(db, paziente_id)
    )


# Sezioni che nel box storia_clinica vengono **dopo** l'anamnesi patologica:
# i fatti operatore vanno inseriti prima di queste.
_RX_SEZIONE_POST_ANAMNESI = re.compile(
    r"(?i)^\s*(?:###\s*)?(?:"
    r"esami\s*/?\s*referti|"
    r"comorbidit[aà]\s+e\s+terapia|"
    r"evoluzione\s+rispetto|"
    r"altri\s+sintomi|"
    r"accertamenti\s+e\s+percorsi|"
    r"storia\s+recente\s+del\s+problema|"
    r"iter\s+del\s+problema|"
    r"motivazioni\b"
    r")"
)


def _fatto_gia_presente(chiave: str, presenti: Sequence[str]) -> bool:
    for p in presenti:
        if not p:
            continue
        if chiave == p:
            return True
        if len(chiave) > 18 and (chiave in p or p in chiave):
            return True
    return False


def _append_fatti_operatore_in_storia(storia: str, fatti: Sequence[str]) -> str:
    """Inserisce i fatti mancanti nel blocco anamnesi. Append-only: non riscrive."""
    raw = (storia or "").replace("\r\n", "\n").rstrip()
    lines = raw.split("\n") if raw.strip() else []
    presenti = [k for k in (_norm_key_dedupe(_norm_line(x)) for x in lines) if k]
    mancanti: List[str] = []
    for fatto in fatti:
        t = _norm_line(fatto)
        k = _norm_key_dedupe(t)
        if not k or _fatto_gia_presente(k, presenti):
            continue
        mancanti.append(t)
        presenti.append(k)
    if not mancanti:
        return storia or ""
    blocco = [f"- {x}" for x in mancanti]
    if not lines:
        return f"{LABEL_BOX_ANAMNESI_COMORB}:\n" + "\n".join(blocco)
    idx = len(lines)
    for i, ln in enumerate(lines):
        if _RX_SEZIONE_POST_ANAMNESI.match(_norm_line(ln)):
            idx = i
            break
    while idx > 0 and not lines[idx - 1].strip():
        idx -= 1
    if idx == 0:
        # Nessun blocco anamnesi in testa: aprilo con l'intestazione canone.
        blocco = [f"{LABEL_BOX_ANAMNESI_COMORB}:"] + blocco + [""]
    return "\n".join(lines[:idx] + blocco + lines[idx:]).strip()


def inietta_anamnesi_operatore_in_soap(
    soap: Dict[str, Any],
    operatore: Dict[str, List[str]],
) -> Dict[str, Any]:
    """Voci anamnestiche del profilo paziente in ``S.storia_clinica``, append-only.

    Passa **anche** con ``storia_clinica_operatore``: quel lock protegge la
    storia curata a mano da riscritture automatiche, non dall'integrazione di
    fatti che l'operatore stesso ha inserito nel profilo paziente. Nessuna riga
    esistente viene modificata o rimossa.
    """
    if not isinstance(soap, dict):
        return soap or {}
    op = normalizza_memoria_operatore(operatore)
    fatti = [x for k in ("anamnesi_remota", "comorbidita") for x in (op.get(k) or [])]
    if not fatti:
        return soap
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except Exception:
            sub = {}
    if not isinstance(sub, dict):
        sub = {}
    storia = str(sub.get("storia_clinica") or "")
    nuova = _append_fatti_operatore_in_storia(storia, fatti)
    if (nuova or "").strip() and nuova != storia:
        sub["storia_clinica"] = nuova
        soap["subjective"] = sub
        soap["_anamnesi_operatore_iniettata"] = True
    return soap


def assicura_box_anamnesi_in_soap(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Garantisce ``storia_clinica`` con box multilinea «Anamnesi patologica e comorbidità».
    Idempotente; da chiamare **in coda** alla pipeline (dopo sync/Pipeline B).
    """
    if not isinstance(soap, dict):
        return soap or {}
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except Exception:
            sub = {}
    if not isinstance(sub, dict):
        return soap
    if sub.get("storia_clinica_operatore"):
        return soap

    storia = str(sub.get("storia_clinica") or "").strip()
    if not storia and not memoria_ha_contenuto(
        {
            "anamnesi_remota": [],
            "comorbidita": [],
            "esami": [],
        }
    ):
        return soap

    # Preferisci normalize (parse + rebuild unificato con newline)
    try:
        from core.copia_anamnesi_normalize import normalize_storia_clinica_soap

        nuova = normalize_storia_clinica_soap(storia)
    except Exception:
        nuova = ""

    if not (nuova or "").strip():
        # Fallback: ricomponi dai blocchi già parsati
        blocchi = split_storia_clinica_per_ui(storia, subjective=sub)
        nuova = _compone_storia_seed(
            {
                "anamnesi_remota": _lines_from_text(blocchi.get("anamnesi_remota", "")),
                "comorbidita": _lines_from_text(blocchi.get("comorbidita", "")),
                "esami": _lines_from_text(blocchi.get("esami", "")),
            },
            evoluzione=blocchi.get("evoluzione", "") or "",
            iter_problema=blocchi.get("iter", "") or "",
            motivazioni_percorso=blocchi.get("motivazioni_percorso", "") or "",
        )

    nuova = _strip_header_duplicati_nel_corpo(nuova)
    if (nuova or "").strip():
        sub["storia_clinica"] = nuova.strip()
        soap["subjective"] = sub
        soap["_box_anamnesi_assicura"] = True
    return soap


def _strip_header_duplicati_nel_corpo(storia: str) -> str:
    """Rimuove bullet che sono in realtà ripetizioni del titolo di sezione."""
    raw = (storia or "").replace("\r\n", "\n")
    if not raw.strip():
        return ""
    out_lines: List[str] = []
    for ln in raw.splitlines():
        body = _norm_line(ln)
        if re.match(
            r"(?i)^(?:anamnesi\s+patologica(?:\s+e\s+comorbidit[aà]|\s+remota)?|"
            r"comorbidit[aà]\s+e\s+terapia|"
            r"esami[/\s]*referti)\b",
            body,
        ) and len(body) < 80:
            # Tieni solo la prima riga-header formale «Titolo:»
            if ln.strip().endswith(":") or re.match(
                r"(?i)^anamnesi\s+patologica\s+e\s+comorbidit", ln.strip()
            ):
                if any(
                    re.match(r"(?i)^anamnesi\s+patologica\s+e\s+comorbidit", x.strip())
                    for x in out_lines
                ):
                    continue
            else:
                continue
        out_lines.append(ln.rstrip())
    # Compatta linee vuote multiple
    text = "\n".join(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def ripara_memoria_paziente_da_ultima_soap(db, paziente_id: str) -> Dict[str, List[str]]:
    """Utility: ricostruisce memoria da ultima analisi + voci master (sostituzione pulita)."""
    if not db or not paziente_id:
        return _vuota()
    try:
        from core.anagrafica_access_codici import norm_codice_paziente
        from core.anamnesi_master_core import carica_master_dict

        pid = norm_codice_paziente(paziente_id)
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT a.analisi_soap FROM analisi a
                JOIN colloqui c ON c.id = a.colloquio_id
                WHERE c.paziente_id = ?
                ORDER BY a.id DESC LIMIT 1
                """,
                (pid,),
            )
            row = cur.fetchone()
        if not row or not row[0]:
            # Solo voci master
            from_voci = _memoria_da_voci_master(carica_master_dict(db, paziente_id))
            return salva_memoria_stabile(db, paziente_id, from_voci)
        soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        nuovo = estrai_baseline_da_soap(soap if isinstance(soap, dict) else {})
        from_voci = _memoria_da_voci_master(carica_master_dict(db, paziente_id))
        merged = {
            k: _merge_lines(nuovo.get(k) or [], from_voci.get(k) or []) for k in SEZIONI
        }
        return salva_memoria_stabile(db, paziente_id, merged)
    except Exception:
        return _vuota()
