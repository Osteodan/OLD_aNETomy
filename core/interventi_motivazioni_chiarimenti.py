# -*- coding: utf-8 -*-
"""
Chiarimenti post-analisi: motivazione clinica degli interventi chirurgici in anamnesi.

Parallelo a ``chiarimenti_lateralita``: se un intervento è documentato senza indicazione
del perché (sindrome, lesione, indicazione clinica…), il terapista può integrarla in sezione A.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

_RX_INTERVENTO_RIGA = re.compile(
    r"(?i)\b("
    r"intervent\w*|operazion\w*|chirurgic\w*|protes\w*|artroscop\w*|meniscectom\w*|"
    r"trasposiz\w*|osteosintes\w*|ricostruzion\w*|tenorraf|tenotom|laminectom|discectom|"
    r"sostituit\w*\s+il\s+ginocchio"
    r")\b"
)

_RX_MOTIVAZIONE_CLINICA = re.compile(
    r"(?i)\b("
    r"a\s+causa\s+di|indicat[oa]\s+per|in\s+occasione\s+di|"
    r"per\s+(?:una\s+)?(?:sindrome|frattura|lesion|lca|lcp|menisc|legament|"
    r"epicondil|coxartros|artros|stenosi|ernia|calcolo|cisti|parestes|addorment|"
    r"intorpid|instabilit|rottura|distacc|infiamm|tendinopat|calcific|stenosi|"
    r"protrusion|ernia\s+disc|tunnel\s+carp|canalicol|canale\s+cubit)"
    r")\b"
)

_RX_PER_TEMPO = re.compile(
    r"(?i)\bper\s+(?:circa\s+)?(?:\d+|un|una|il|la|l['\u2019]?)\s*(?:anno|anni|mese|mesi)\b"
)

_RX_ASR_PRIMA_PERSONA = re.compile(
    r"(?i)^(?:mi\s+sono|ero\s+stato|mi\s+era|sono\s+stato|mi\s+hanno)\s+"
)

_RX_NERVO_ULNARE = re.compile(r"(?i)\b(?:nerv\w+\s+)?uln(?:ar\w*|e)\b")

_STATI_CHIUSI = frozenset(
    {"confermato", "ignorato", "ignorato_validazione", "risolto_testo_clinico"}
)


def _norm_lato(frase: str) -> Optional[str]:
    if re.search(r"(?i)\b(?:sinistr\w*|sx)\b", frase or ""):
        return "sinistro"
    if re.search(r"(?i)\b(?:destr\w*|dx)\b", frase or ""):
        return "destro"
    return None


def e_riga_intervento_chirurgico(line: str) -> bool:
    s = str(line or "").strip()
    if not s or len(s) < 14:
        return False
    if not _RX_INTERVENTO_RIGA.search(s):
        return False
    try:
        from core.interventi_chirurgici_estrazione import _e_chirurgica

        return _e_chirurgica(s)
    except Exception:
        return True


def ha_motivazione_intervento(line: str) -> bool:
    """True se la riga anamnesi indica già il perché dell'intervento."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if not s:
        return False
    if _RX_MOTIVAZIONE_CLINICA.search(s):
        return True
    if _RX_PER_TEMPO.search(s):
        return False
    for m in re.finditer(r"(?i)\bper\s+(.{3,60})", s):
        chunk = m.group(1).lower()
        if re.match(r"^(circa|il|la|l'|un|una|\d)", chunk):
            continue
        if re.search(
            r"(?i)\b(?:lca|lcp|menisc|legament|epicondil|coxartros|artros|frattur|"
            r"sindrome|cisti|parestes|addorment|intorpid|ernia|stenosi|lesion|"
            r"tendin|rotur|distacc|infiamm|calcific|protrus|instabil|dita)\b",
            chunk,
        ):
            return True
    if re.search(r"(?i)\b(?:lca|lcp|menisc\w*|legament\w*)\b", s) and _RX_INTERVENTO_RIGA.search(s):
        return True
    return False


def _distretto_in_riga(line: str) -> str:
    try:
        from core.interventi_chirurgici_estrazione import _distretto

        d = _distretto(line)
        if d:
            return d
    except Exception:
        pass
    try:
        from core.lateralita_chiarimenti_anamnesi import _distretto_in_frase

        d = _distretto_in_frase(line)
        return d or ""
    except Exception:
        return ""


def _frase_gia_professionale(frase: str) -> bool:
    s = re.sub(r"\s+", " ", str(frase or "").strip())
    if not s or _RX_ASR_PRIMA_PERSONA.search(s):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:sottopost\w*|intervento\s+chirurgic|trasposiz\w+|operazione\s+di|"
            r"intervento/protesi|artroscop\w*|meniscectom\w*)\b",
            s,
        )
    )


def _motivi_da_frase(frase: str) -> List[str]:
    motivi: List[str] = []
    low = str(frase or "").lower()
    if re.search(r"(?i)sindrome\s+(?:del\s+)?canale\s+cubitale|canalicol\w*", frase or ""):
        motivi.append("sindrome canalicolare")
    if re.search(r"(?i)\bcisti\b", frase or ""):
        motivi.append("cisti associata")
    if re.search(r"(?i)\b(?:lca|lcp|legament\w*\s+anter|crociato\s+anter)", frase or ""):
        motivi.append("lesione del legamento crociato anteriore")
    if re.search(r"(?i)\bmenisc\w*", frase or ""):
        motivi.append("lesione meniscale")
    if re.search(r"(?i)\bepicondil\w*", frase or ""):
        motivi.append("epicondilite")
    if re.search(r"(?i)\bcoxartros\w*", frase or ""):
        motivi.append("coxartrosi")
    if re.search(r"(?i)\bartros\w*", frase or "") and "coxartros" not in low:
        motivi.append("artrosi")
    if not motivi and (
        re.search(r"(?i)addorment|parestes|intorpid", frase or "")
        or re.search(r"(?i)\bdita\b", frase or "")
    ):
        motivi.append("parestesie alle dita")
    return motivi


def _append_motivi(testo: str, motivi: List[str]) -> str:
    if not motivi:
        return testo
    if motivi[0].startswith("parestes"):
        return f"{testo} per {motivi[0]}"
    if len(motivi) == 1:
        return f"{testo} a causa di una {motivi[0]}"
    return f"{testo} a causa di una {motivi[0]} con {motivi[1]}"


def formatta_riga_intervento_anamnesi(frase: str, distretto: str = "") -> str:
    """
    Prosa clinica per anamnesi remota: terza persona, motivazione se presente nel grezzo.
    """
    frase = str(frase or "").strip()
    dist = (distretto or _distretto_in_riga(frase)).strip().lower()
    if not frase:
        return ""

    if _frase_gia_professionale(frase) and ha_motivazione_intervento(frase):
        try:
            from core.interventi_chirurgici_estrazione import _condizione_pulita

            return _condizione_pulita(frase)
        except Exception:
            pass

    lat = _norm_lato(frase)
    motivi = _motivi_da_frase(frase)

    if _RX_NERVO_ULNARE.search(frase) or dist == "nervo ulnare":
        if re.search(r"(?i)trasposiz\w*", frase):
            testo = "Sottoposto a intervento chirurgico per la trasposizione del nervo ulnare"
        else:
            testo = "Sottoposto a intervento chirurgico sul nervo ulnare"
        testo = _append_motivi(testo, motivi)
        if lat:
            testo = re.sub(r"(?i)\bnervo ulnare\b", f"nervo ulnare {lat}", testo, count=1)
        testo = re.sub(r"\s+", " ", testo).strip()
        return testo[:1].upper() + testo[1:] if testo else ""

    if re.search(r"(?i)\bprotes\w*\b", frase) and dist in ("anca", "ginocchio", ""):
        d = dist or _distretto_in_riga(frase) or "anca"
        testo = f"Sottoposto a intervento di protesi {('all' + chr(39)) if d == 'anca' else 'al'} {d}"
        if lat:
            testo += f" {lat}"
        testo = _append_motivi(testo, motivi)
        return testo[:1].upper() + testo[1:]

    if re.search(r"(?i)\bartroscop\w*", frase):
        d = dist or _distretto_in_riga(frase) or "articolazione"
        testo = f"Sottoposto ad artroscopia {'del' if d in ('ginocchio', 'gomito') else 'della'} {d}"
        if lat:
            testo += f" {lat}"
        testo = _append_motivi(testo, motivi)
        return testo[:1].upper() + testo[1:]

    if re.search(r"(?i)\b(?:meniscectom|ricostruzion\w*\s+(?:del\s+)?(?:legament|lca))", frase):
        d = dist or "ginocchio"
        testo = f"Sottoposto a intervento chirurgico al {d}"
        if lat:
            testo += f" {lat}"
        testo = _append_motivi(testo, motivi)
        return testo[:1].upper() + testo[1:]

    if dist:
        testo = f"Sottoposto a intervento chirurgico al {dist}"
        if lat:
            testo += f" {lat}"
        testo = _append_motivi(testo, motivi)
        if testo:
            return testo[:1].upper() + testo[1:]

    try:
        from core.interventi_chirurgici_estrazione import _condizione_pulita

        return _condizione_pulita(frase)
    except Exception:
        s = re.sub(r"\s+", " ", frase).strip()
        return s[:140]


def integra_motivazione_in_riga(line: str, motivazione: str) -> str:
    """Aggiunge o sostituisce la motivazione in una riga anamnesi."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    mot = re.sub(r"\s+", " ", str(motivazione or "").strip()).strip(" .;")
    if not s:
        return mot
    if not mot:
        return s
    if ha_motivazione_intervento(s):
        if mot.lower() in s.lower():
            return s
        return f"{s.rstrip('.')}; indicazione: {mot}"
    mot_l = mot.lower()
    if mot_l.startswith(("a causa", "per ", "per una", "indicat")):
        suffix = mot
    elif mot_l.startswith(("sindrome", "frattura", "lesion", "lca", "menisc", "epicondil")):
        suffix = f"a causa di {mot}"
    else:
        suffix = f"a causa di {mot}"
    return f"{s.rstrip('.')} {suffix}".strip()


def _righe_anamnesi_step1(step1: Dict[str, Any]) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    estr = step1.get("estratto_strutturato")
    if isinstance(estr, dict):
        for raw in estr.get("anamnesi_patologica_remota") or []:
            line = str(raw or "").strip()
            if line:
                out.append((line, "anamnesi_patologica_remota"))
    sc = str(step1.get("_soap_storia_anamnesi_remota") or "").strip()
    if sc:
        for part in re.split(r"[\r\n]+|(?<=[.;])\s+", sc):
            line = str(part or "").strip().lstrip("-• ")
            if line and e_riga_intervento_chirurgico(line):
                out.append((line, "soap_storia"))
    return out


def rileva_chiarimenti_motivazione_intervento(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
) -> List[Dict[str, Any]]:
    if not isinstance(step1_parsed, dict):
        return []
    risolti = _chiarimenti_motivazione_chiusi(step1_parsed)
    out: List[Dict[str, Any]] = []
    visti: set[str] = set()

    for line, _src in _righe_anamnesi_step1(step1_parsed):
        if not e_riga_intervento_chirurgico(line):
            continue
        if ha_motivazione_intervento(line):
            continue
        dist = _distretto_in_riga(line) or "intervento"
        key = f"{dist}|{_norm_key(line)[:80]}"
        if key in visti:
            continue
        tk = _norm_key(line)[:80]
        if tk in risolti:
            continue
        visti.add(key)
        cid = f"mot_{dist}_{uuid.uuid4().hex[:8]}"
        out.append(
            {
                "id": cid,
                "distretto": dist,
                "testo_step1": line[:500],
                "motivo": (
                    "intervento chirurgico senza motivazione clinica documentata — "
                    "confermare indicazione con il paziente"
                ),
                "stato": "pending",
            }
        )
    return out


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:200]


def _chiarimenti_motivazione_chiusi(step1: Dict[str, Any]) -> set[str]:
    """Chiavi distretto, testo normalizzato e id chiarimento già chiusi."""
    out: set[str] = set()
    for c in step1.get("chiarimenti_motivazione_intervento") or []:
        if not isinstance(c, dict):
            continue
        st = str(c.get("stato") or "").strip().lower()
        if st not in _STATI_CHIUSI:
            continue
        cid = str(c.get("id") or "").strip()
        if cid:
            out.add(cid)
        d = str(c.get("distretto") or "").lower()
        if d:
            out.add(d)
        for field in ("testo_step1", "testo_finale"):
            tk = _norm_key(str(c.get(field) or ""))[:80]
            if tk:
                out.add(tk)
    return out


def _merge_chiarimenti(esistenti: List[Any], nuovi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id: Dict[str, Dict[str, Any]] = {}
    for c in esistenti or []:
        if isinstance(c, dict) and c.get("id"):
            by_id[str(c["id"])] = dict(c)
    for c in nuovi:
        cid = str(c.get("id") or "")
        if not cid:
            continue
        prev = by_id.get(cid)
        if prev and str(prev.get("stato") or "") in _STATI_CHIUSI:
            continue
        by_id[cid] = {**(prev or {}), **c}
    return list(by_id.values())


def arricchisci_step1_con_chiarimenti_motivazione_intervento(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
) -> None:
    """In-place: ``chiarimenti_motivazione_intervento`` + voci uncertain correlate."""
    try:
        from core.config import Config

        if not getattr(Config, "INTERVENTI_MOTIVAZIONI_CHIARIMENTI_ENABLED", True):
            return
    except Exception:
        pass
    if not isinstance(step1_parsed, dict):
        return
    esistenti = step1_parsed.get("chiarimenti_motivazione_intervento")
    if not isinstance(esistenti, list):
        esistenti = []
    nuovi = rileva_chiarimenti_motivazione_intervento(step1_parsed, transcript=transcript)
    chiusi = _chiarimenti_motivazione_chiusi(step1_parsed)
    nuovi = [
        c
        for c in nuovi
        if _norm_key(str(c.get("testo_step1") or ""))[:80] not in chiusi
    ]
    merged = _merge_chiarimenti(esistenti, nuovi)
    if merged:
        step1_parsed["chiarimenti_motivazione_intervento"] = merged
    if not nuovi:
        return
    ui = step1_parsed.get("uncertain_items")
    if not isinstance(ui, list):
        ui = []
    seen = {str(x.get("testo") or "") for x in ui if isinstance(x, dict)}
    for c in nuovi:
        msg = (
            f"Motivazione intervento ({c.get('distretto') or 'chirurgia'}): {c.get('motivo')}. "
            "Integrare indicazione clinica con il paziente."
        )
        testo = str(c.get("testo_step1") or "")
        if msg in seen:
            continue
        ui.append(
            {
                "testo": testo,
                "motivo": msg,
                "tipo": "motivazione_intervento",
                "chiarimento_id": c.get("id"),
            }
        )
        seen.add(msg)
    step1_parsed["uncertain_items"] = ui


def carica_chiarimenti_motivazione_pending_da_db(
    db,
    *,
    colloquio_id: Any,
    analisi_id: Optional[Any] = None,
    skip_validazione_check: bool = False,
) -> List[Dict[str, Any]]:
    if not db or colloquio_id is None:
        return []
    if not skip_validazione_check:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                if analisi_id is not None:
                    cur.execute(
                        "SELECT validato_da_user_id FROM analisi WHERE id = ?",
                        (analisi_id,),
                    )
                else:
                    cur.execute(
                        "SELECT validato_da_user_id FROM analisi "
                        "WHERE colloquio_id = ? ORDER BY data_analisi DESC, id DESC LIMIT 1",
                        (colloquio_id,),
                    )
                row = cur.fetchone()
                if row and row[0] is not None:
                    return []
        except Exception:
            pass
    step1: Dict[str, Any] = {}
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if row and row[0]:
                loaded = json.loads(row[0])
                if isinstance(loaded, dict):
                    step1 = loaded
    except Exception:
        return []

    pending = step1.get("chiarimenti_motivazione_intervento")
    if not isinstance(pending, list) or not pending:
        pending = rileva_chiarimenti_motivazione_intervento(step1)

    chiusi = _chiarimenti_motivazione_chiusi(step1)
    out: List[Dict[str, Any]] = []
    for c in pending:
        if not isinstance(c, dict):
            continue
        if str(c.get("stato") or "pending") in _STATI_CHIUSI:
            continue
        cid = str(c.get("id") or "").strip()
        if cid and cid in chiusi:
            continue
        tk = _norm_key(str(c.get("testo_step1") or ""))[:80]
        if tk and tk in chiusi:
            continue
        dist = str(c.get("distretto") or "").lower()
        if dist and dist in chiusi and not tk:
            continue
        out.append(c)
    extra = rileva_chiarimenti_motivazione_intervento(step1)
    visti = {_norm_key(str(x.get("testo_step1") or ""))[:80] for x in out if isinstance(x, dict)}
    for c in extra:
        tk = _norm_key(str(c.get("testo_step1") or ""))[:80]
        if tk and tk not in visti:
            out.append(c)
            visti.add(tk)
    return out


def _chiudi_chiarimento_motivazione(
    step1: Dict[str, Any],
    *,
    chiarimento_id: str,
    stato: str,
    motivazione: str = "",
    testo_finale: str = "",
    testo_origine: str = "",
) -> None:
    ch = step1.get("chiarimenti_motivazione_intervento")
    if not isinstance(ch, list):
        ch = []
    tk_orig = _norm_key(testo_origine)[:80] if testo_origine else ""
    tk_fin = _norm_key(testo_finale)[:80] if testo_finale else ""
    found = False
    for c in ch:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        tk_c = _norm_key(str(c.get("testo_step1") or ""))[:80]
        match = cid == chiarimento_id
        if not match and tk_orig and tk_c == tk_orig:
            match = True
        if not match and tk_fin and tk_c == tk_fin:
            match = True
        if not match:
            continue
        c["stato"] = stato
        if motivazione:
            c["motivazione_confermata"] = motivazione
        if testo_finale:
            c["testo_finale"] = testo_finale
        if chiarimento_id and not c.get("id"):
            c["id"] = chiarimento_id
        found = True
    if not found and chiarimento_id:
        ch.append(
            {
                "id": chiarimento_id,
                "stato": stato,
                "motivazione_confermata": motivazione,
                "testo_finale": testo_finale,
                "testo_step1": testo_origine or testo_finale,
            }
        )
    step1["chiarimenti_motivazione_intervento"] = ch
    ui = step1.get("uncertain_items")
    if not isinstance(ui, list):
        return
    step1["uncertain_items"] = [
        x
        for x in ui
        if not (
            isinstance(x, dict)
            and str(x.get("tipo") or "") == "motivazione_intervento"
            and str(x.get("chiarimento_id") or "") == chiarimento_id
        )
    ]


def depura_uncertain_motivazione_obsoleti(step1: Dict[str, Any]) -> int:
    """Rimuove voci uncertain motivazione già chiuse in ``chiarimenti_motivazione_intervento``."""
    if not isinstance(step1, dict):
        return 0
    ui = step1.get("uncertain_items")
    if not isinstance(ui, list) or not ui:
        return 0
    chiusi = _chiarimenti_motivazione_chiusi(step1)
    if not chiusi:
        return 0
    nuovi: List[Any] = []
    n = 0
    for x in ui:
        if not isinstance(x, dict):
            nuovi.append(x)
            continue
        if str(x.get("tipo") or "") != "motivazione_intervento":
            nuovi.append(x)
            continue
        cid = str(x.get("chiarimento_id") or "").strip()
        testo_u = _norm_key(str(x.get("testo") or ""))[:80]
        if (cid and cid in chiusi) or (testo_u and testo_u in chiusi):
            n += 1
            continue
        nuovi.append(x)
    if n:
        step1["uncertain_items"] = nuovi
    return n


def registra_motivazione_intervento_operatore(
    db,
    paziente_id: str,
    *,
    colloquio_id: Any,
    analisi_id: Optional[Any] = None,
    chiarimento_id: str,
    testo_riga: str,
    motivazione: str = "",
    ignora: bool = False,
) -> Dict[str, Any]:
    """Applica motivazione (o riga completa) in anamnesi + SOAP; chiude il dubbio."""
    if not db or colloquio_id is None:
        return {"ok": False, "error": "DB o colloquio mancante"}
    cid = str(chiarimento_id or "").strip()
    if not cid:
        return {"ok": False, "error": "chiarimento_id mancante"}

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
        step1 = json.loads(row[0]) if row and row[0] else {}
        if not isinstance(step1, dict):
            step1 = {}
    except Exception:
        step1 = {}

    if ignora:
        testo_orig = ""
        for c in step1.get("chiarimenti_motivazione_intervento") or []:
            if isinstance(c, dict) and str(c.get("id") or "") == cid:
                testo_orig = str(c.get("testo_step1") or "")
                break
        _chiudi_chiarimento_motivazione(
            step1,
            chiarimento_id=cid,
            stato="ignorato",
            testo_origine=testo_orig,
        )
        depura_uncertain_motivazione_obsoleti(step1)
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                    (json.dumps(step1, ensure_ascii=False), colloquio_id),
                )
                conn.commit()
        except Exception:
            return {"ok": False, "error": "salvataggio Step 1 fallito"}
        if analisi_id is not None:
            try:
                from core.dubbi_chiarimenti import _sync_clinical_source_da_step1

                _sync_clinical_source_da_step1(db, analisi_id, step1)
            except Exception:
                pass
        return {"ok": True, "message": "Dubbio motivazione intervento chiuso."}

    testo = re.sub(r"\s+", " ", str(testo_riga or "").strip())
    mot = re.sub(r"\s+", " ", str(motivazione or "").strip())
    if mot and not ha_motivazione_intervento(testo):
        testo = integra_motivazione_in_riga(testo, mot)
    if not testo:
        return {"ok": False, "error": "Testo anamnesi o motivazione mancante"}

    target = ""
    for c in step1.get("chiarimenti_motivazione_intervento") or []:
        if isinstance(c, dict) and str(c.get("id") or "") == cid:
            target = str(c.get("testo_step1") or "")
            break
    dist = _distretto_in_riga(testo) or _distretto_in_riga(target) or "intervento"
    try:
        from core.anamnesi_step1_align import applica_riga_in_estratto_step1

        applica_riga_in_estratto_step1(
            step1,
            testo,
            distretto=dist,
            testo_origine=target or testo_riga,
        )
    except Exception:
        estr = step1.setdefault("estratto_strutturato", {})
        if not isinstance(estr, dict):
            estr = {}
            step1["estratto_strutturato"] = estr
        estr["anamnesi_patologica_remota"] = [testo]

    _chiudi_chiarimento_motivazione(
        step1,
        chiarimento_id=cid,
        stato="confermato",
        motivazione=mot,
        testo_finale=testo,
        testo_origine=target or testo_riga,
    )
    depura_uncertain_motivazione_obsoleti(step1)

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                (json.dumps(step1, ensure_ascii=False), colloquio_id),
            )
            conn.commit()
    except Exception:
        return {"ok": False, "error": "salvataggio Step 1 fallito"}

    try:
        from core.lateralita_chiarimenti_anamnesi import (
            _imposta_flag_edit_operatore_subjective,
            _lateralita_da_testo_per_distretto,
            applica_testo_anamnesi_operatore,
        )
        from core.anamnesi_step1_align import riallinea_storia_clinica_da_step1

        lat = _lateralita_da_testo_per_distretto(testo, dist)
        if analisi_id is not None:
            if lat:
                applica_testo_anamnesi_operatore(
                    db,
                    paziente_id,
                    distretto=dist,
                    testo=testo,
                    colloquio_id=colloquio_id,
                    analisi_id=analisi_id,
                    chiarimento_id=cid,
                )
            else:
                riallinea_storia_clinica_da_step1(
                    db,
                    analisi_id,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                )
                _imposta_flag_edit_operatore_subjective(db, analisi_id, storia=True)
    except Exception:
        pass

    if analisi_id is not None:
        try:
            from core.dubbi_chiarimenti import _sync_clinical_source_da_step1

            _sync_clinical_source_da_step1(db, analisi_id, step1)
        except Exception:
            pass

    return {
        "ok": True,
        "message": "Motivazione intervento applicata in anamnesi.",
        "testo_finale": testo,
    }
