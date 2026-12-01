# -*- coding: utf-8 -*-
"""Vista operativa Smart: quadro clinico + azioni suggerite dalla SOAP già elaborata.

Niente LLM aggiuntivo: composizione deterministica da S/O/A/P.
Le azioni sono in bucket esclusivi (un testo non compare due volte).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


# Ordine UI
_BUCKET_META = (
    ("in_seduta", "In seduta", "trattamento"),
    ("consigli", "Consigli in seduta", "azione"),
    ("casa", "Lavoro a casa", "casa"),
    ("accertamenti", "Accertamenti", "accertamenti"),
    ("percorso", "Prescrizione / percorso", "prescrizione"),
    ("followup", "Monitoraggio / follow-up", "followup"),
)


def _as_dict(val: Any) -> Dict[str, Any]:
    return val if isinstance(val, dict) else {}


def _norm_soap(soap: Any) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return {}
    aliases = {
        "S": "subjective",
        "O": "objective",
        "A": "assessment",
        "P": "plan",
        "soggettivo": "subjective",
        "obiettivo": "objective",
        "valutazione": "assessment",
        "piano": "plan",
    }
    out = dict(soap)
    for k, v in list(soap.items()):
        key = aliases.get(str(k).strip().lower())
        if key and key not in out:
            out[key] = v
    return out


def _plain(val: Any, *, max_len: int = 520) -> str:
    if val is None or val == "" or val == [] or val == {}:
        return ""
    if isinstance(val, (list, tuple)):
        parts: List[str] = []
        for item in val:
            t = _plain(item, max_len=max_len)
            if t:
                parts.append(t)
        text = "; ".join(parts)
    elif isinstance(val, dict):
        # DS / nodi anatomici: etichetta corta, non dump TART/origine
        ds_lab = _label_from_ds_item(val)
        if ds_lab:
            text = ds_lab
        elif val.get("nodo_specifico") or val.get("nodo") or val.get("stato_rilevazione"):
            # DS anamnestica / scartata: non serializzare i metadati
            text = ""
        else:
            nome = val.get("nome") or val.get("terapia") or val.get("label") or val.get("titolo")
            if nome:
                extra = val.get("numero_sedute") or val.get("sedute")
                text = str(nome).strip()
                if extra not in (None, "", 0, "0"):
                    text = f"{text} ({extra} sedute)"
                note = val.get("indicazioni") or val.get("note") or val.get("descrizione")
                if note and str(note).strip():
                    text = f"{text}: {_plain(note, max_len=160)}"
            else:
                bits = []
                for ik, iv in val.items():
                    if str(ik).startswith("_") or iv in (None, "", [], {}):
                        continue
                    if str(ik).lower() in {
                        "origine",
                        "stato_rilevazione",
                        "t",
                        "a",
                        "r",
                        "tenderness",
                        "asimm",
                        "restrizione",
                        "tissue",
                        "problema_n",
                        "tipo",
                        "priorita",
                        "id",
                        "uuid",
                    }:
                        continue
                    bit = _plain(iv, max_len=180)
                    if bit:
                        bits.append(bit)
                text = " · ".join(bits)
    else:
        text = str(val).strip()
    text = " ".join(text.split())
    if max_len and len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def _label_from_ds_item(item: Any) -> str:
    """Etichetta clinica da voce disfunzione somatica (niente dump 0·0·origine)."""
    item = _coerce_mapping_item(item) if not isinstance(item, dict) else item
    if not isinstance(item, dict):
        return ""
    nodo = (
        item.get("nodo_specifico")
        or item.get("nodo")
        or item.get("struttura")
        or item.get("sede")
        or item.get("regione")
        or ""
    )
    nodo = " ".join(str(nodo or "").split()).strip()
    if not nodo:
        return ""
    stato = str(item.get("stato_rilevazione") or "").strip()
    origine = str(item.get("origine") or "").strip().lower()
    # Anamnesi-only: non è un reperto d'esame Smart
    if origine == "anamnesi_colloquio" or "anamnest" in stato.lower():
        return ""
    lato = str(item.get("lateralita") or item.get("lato") or "").strip()
    if lato and lato not in ("—", "-", "N/A", "n/a") and lato.lower() not in nodo.lower():
        return f"{nodo} ({lato})"
    return nodo


_RE_O_PLACEHOLDER = re.compile(
    r"(?i)\b("
    r"non\s+sono\s+stati\s+riportati|"
    r"nessun\s+(?:segno|reperto)\s+clinic|"
    r"al\s+di\s+fuori\s+delle\s+osservazioni|"
    r"non\s+(?:rilevat|osservat|documentat)\w*\s+(?:segni|reperti)|"
    r"anamnesi_colloquio|"
    r"sospetta\s*\(\s*anamnestica\s*\)"
    r")\b"
)


def _is_o_placeholder_or_meta(text: str) -> bool:
    t = " ".join(str(text or "").split()).strip()
    if len(t) < 3:
        return True
    if _RE_O_PLACEHOLDER.search(t):
        return True
    # dump TART residuo: "… · 0 · 0 · 0 · —"
    if t.count("·") >= 3 and re.search(r"(?:·\s*){2,}0\b", t):
        return True
    if t.count("·") >= 4 and re.search(r"—\s*·\s*—", t):
        return True
    return False


def extract_disfunzioni_reperti_lines(obj: Any, *, limit: int = 6) -> List[str]:
    """Solo DS rilevate in esame (non ipotesi anamnestiche grezze)."""
    raw = obj.get("disfunzioni_somatiche") if isinstance(obj, dict) else obj
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw:
        lab = _label_from_ds_item(item)
        if not lab or _is_o_placeholder_or_meta(lab):
            continue
        fp = _fingerprint(lab)
        if _is_near_duplicate(fp, seen):
            continue
        seen.add(fp)
        out.append(lab)
        if len(out) >= limit:
            break
    return out


def _fingerprint(text: str) -> str:
    """Chiave dedupe: minuscolo, senza accenti/punteggiatura, spazi collassati."""
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # tronca per catturare ripetizioni con coda diversa
    return s[:140]


def _is_near_duplicate(fp: str, seen: Set[str]) -> bool:
    if not fp:
        return True
    if fp in seen:
        return True
    for prev in seen:
        if not prev:
            continue
        # uno contiene l'altro (stesso consiglio riscritto più lungo/corto)
        if fp in prev or prev in fp:
            return True
        if len(fp) >= 36 and len(prev) >= 36 and fp[:48] == prev[:48]:
            return True
    return False


def _collect_lines(val: Any, *, limit: int = 12) -> List[str]:
    """Estrae voci atomiche: se una stringa ha elenco con ; o newline, spezza."""
    from application.smart.scrub_report_prose import scrub_smart_line

    if val is None or val == "" or val == [] or val == {}:
        return []
    raw: List[Any]
    if isinstance(val, (list, tuple)):
        raw = list(val)
    else:
        raw = [val]
    out: List[str] = []
    for item in raw:
        if isinstance(item, dict):
            t = _label_from_problema_item(item) or _plain(item, max_len=280)
            cleaned = scrub_smart_line(t) if t else None
            if cleaned:
                out.append(cleaned)
            continue
        t = _plain(item, max_len=900)
        if not t:
            continue
        try:
            from application.smart.note_operatore_export import heal_false_elision_periods

            t = heal_false_elision_periods(t)
        except Exception:
            pass
        chunks = re.split(r"[\n•]+|(?<=[.;])\s+(?=[A-ZÀÈÉÌÒÙ0-9])", t)
        if len(chunks) <= 1 and ";" in t and t.count(";") >= 2:
            chunks = [c.strip() for c in t.split(";")]
        for ch in chunks:
            c = scrub_smart_line(ch.strip(" \t-–—•*;,"))
            if not c or len(c) < 8:
                continue
            out.append(c)
            if len(out) >= limit:
                return out
    return out[:limit]


def _items(val: Any, *, limit: int = 8) -> List[str]:
    return _collect_lines(val, limit=limit)


def _coerce_mapping_item(item: Any) -> Any:
    """Se la terapia è stata salvata come stringa-dict, la riporta a dict."""
    if isinstance(item, dict):
        return item
    if not isinstance(item, str):
        return item
    s = item.strip()
    if not s or s[0] not in "{[":
        return item
    try:
        import ast

        parsed = ast.literal_eval(s)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    try:
        import json

        parsed = json.loads(s.replace("'", '"'))
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return item


def _format_terapia_label(item: Any) -> str:
    item = _coerce_mapping_item(item)
    if isinstance(item, dict):
        nome = (
            item.get("nome")
            or item.get("terapia")
            or item.get("label")
            or item.get("titolo")
            or ""
        )
        nome = " ".join(str(nome).split()).strip()
        if not nome:
            return ""
        extra = item.get("numero_sedute")
        if extra in (None, "", 0, "0", "None"):
            return nome
        try:
            n = int(extra)
            if n > 0:
                return f"{nome} ({n} sedute)"
        except (TypeError, ValueError):
            s = str(extra).strip()
            if s and s.lower() != "none":
                return f"{nome} ({s} sedute)"
        return nome
    if isinstance(item, str):
        # evita mostrare repr residui
        if "numero_sedute" in item and "nome" in item:
            coerced = _coerce_mapping_item(item)
            if coerced is not item:
                return _format_terapia_label(coerced)
        return " ".join(item.split()).strip()
    return " ".join(str(item or "").split()).strip()


_RE_TERAPIA_AUTOCURA = re.compile(
    r"(?i)\b("
    r"continuare|continua|applicare|applica|evitare|evita|"
    r"stretching|eserciz|autocura|a\s+casa|ghiaccio|calore|"
    r"cammino|camminare|riposo|non\s+caricare|due\s+volte\s+al\s+giorno|"
    r"al\s+bisogno|quotidiano|ogni\s+giorno"
    r")\b"
)
_RE_TERAPIA_MODALITA = re.compile(
    r"(?i)\b("
    r"laser|tecar|tecarterapia|onde\s+d['’]?urto|shockwave|ems|"
    r"massoterap|fisioterap|ultrasuon|magnetoterap|elettroterap|"
    r"tens\b|ionoforesi|laserterap|iperm\w*|crioterap|idrokines|"
    r"chinesi|riabilitaz|manipolaz|osteopat|mobilizzaz"
    r")\b"
)


def _is_voce_percorso_terapia(label: str) -> bool:
    """True se sembra una terapia/prescrizione di percorso, non un consiglio a casa."""
    t = " ".join(str(label or "").split()).strip()
    if len(t) < 3:
        return False
    if t.startswith("{") and "nome" in t:
        return False  # repr grezzo non ancora coercibile: scarta in UI
    if _RE_TERAPIA_MODALITA.search(t):
        return True
    if _RE_TERAPIA_AUTOCURA.search(t):
        return False
    # nome corto tipo "Laser", "Massoterapia" senza verbo imperativo
    if len(t) <= 40 and not re.search(r"(?i)\b(il|la|lo|di|del|della|per|con)\b", t):
        return True
    if len(t) <= 48 and t[:1].isupper() and " " not in t.strip():
        return True
    # frasi lunghe senza modalità note → probabilmente consiglio
    if len(t) > 48 and _RE_TERAPIA_AUTOCURA.search(t):
        return False
    if len(t) > 60 and not _RE_TERAPIA_MODALITA.search(t):
        return False
    return True


def extract_terapie_percorso_lines(
    plan: Any,
    *,
    limit: int = 10,
    trascrizione: str = "",
) -> Tuple[List[str], List[str]]:
    """
    Restituisce (terapie_percorso, spill_autocura).
    Spill: stretching/ghiaccio/ecc. da non mostrare come prescrizione.
    Se ``trascrizione`` è nota, esclude modalità citate solo come già effettuate
    (iter pregresso ≠ piano prescritto).
    """
    pl = _as_dict(plan)
    raw = pl.get("terapie_prescritte")
    if raw is None or raw == "" or raw == []:
        raw = pl.get("prescrizione")
    if raw is None or raw == "":
        return [], []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]

    junk: Set[str] = set()
    tx = (trascrizione or "").strip() or str(pl.get("_trascrizione_riferimento") or "").strip()
    if tx:
        try:
            from core.prescrizione_fisioterapica import (
                mappa_terapie_da_voci,
                nome_voce_prescrizione,
                terapie_pregresse_solo_in_trascrizione,
            )

            da_piano = set(
                mappa_terapie_da_voci(
                    list(pl.get("interventi_in_seduta") or [])
                    + list(pl.get("raccomandazioni_immediate") or [])
                )
            )
            junk = set(terapie_pregresse_solo_in_trascrizione(tx, eccezioni=da_piano))
        except Exception:
            junk = set()

    terapie: List[str] = []
    spill: List[str] = []
    seen: Set[str] = set()
    for item in raw:
        lab = _format_terapia_label(item)
        if not lab or len(lab) < 2:
            continue
        try:
            from core.prescrizione_fisioterapica import (
                mappa_terapie_da_testo,
                nome_voce_prescrizione,
            )

            nome = nome_voce_prescrizione(item) or lab
            if nome in junk or any(c in junk for c in mappa_terapie_da_testo(nome)):
                continue
        except Exception:
            pass
        fp = _fingerprint(lab)
        if _is_near_duplicate(fp, seen):
            continue
        if _is_voce_percorso_terapia(lab):
            seen.add(fp)
            terapie.append(lab)
            if len(terapie) >= limit:
                break
        else:
            seen.add(fp)
            spill.append(lab)
    return terapie, spill


_RE_PROBLEMA_META = re.compile(
    r"(?i)^(?:"
    r"attuale|pregresso|secondari[oa]?|persistente|risolt[oa]|nuov[oa]|"
    r"non[_\s-]?valutato|in[_\s-]?miglioramento|in[_\s-]?peggioramento|"
    r"problema[_\s-]?\d+|priorit[aà]\s*\d+|tipo\s*:|stato\s*:|"
    r"continuit[aà]|filone|baseline|anamnesi\s+secondaria"
    r")$"
)
_RE_PROBLEMA_JUNK = re.compile(
    r"(?i)("
    r"valutazione\s*\(a\)|sintesi\s+clinica\s*\(s|"
    r"orientamento\s+terapeutico|quality_warning|"
    r"problema_n\b|stato_evolutivo|continuita_filone"
    r")"
)


def _label_from_problema_item(item: Any) -> str:
    """Solo etichetta clinica: non dump di metadati del dict SOAP."""
    if item is None or item == "":
        return ""
    if isinstance(item, str):
        return " ".join(item.split()).strip()
    if not isinstance(item, dict):
        return " ".join(str(item).split()).strip()
    for key in ("descrizione", "diagnosi", "label", "titolo", "nome", "problema"):
        raw = item.get(key)
        if raw is None or raw == "":
            continue
        if isinstance(raw, (list, dict)):
            continue
        t = " ".join(str(raw).split()).strip()
        if t:
            return t
    return ""


def _problema_priority_rank(item: Any) -> int:
    """1 = motivo attuale, 2 = pregresso rilevante, 3 = altro/secondario."""
    if not isinstance(item, dict):
        return 1
    try:
        pr = int(item.get("priorita") or 0)
        if pr in (1, 2, 3):
            return pr
    except (TypeError, ValueError):
        pass
    tipo = str(item.get("tipo") or "").strip().lower()
    if tipo in ("attuale", "acuto", "motivo"):
        return 1
    if tipo in ("pregresso", "cronico", "baseline"):
        return 2
    if tipo in ("secondario", "anamnesi", "contesto"):
        return 3
    return 2


def _is_clinical_problema_label(text: str) -> bool:
    t = " ".join(str(text or "").split()).strip()
    if len(t) < 8:
        return False
    if _RE_PROBLEMA_META.match(t):
        return False
    if _RE_PROBLEMA_JUNK.search(t):
        return False
    # solo cifre / codice corto
    if re.fullmatch(r"[\d.\s]+", t):
        return False
    # dump tipo "attuale · 1 · persistente · Dolore…"
    if t.count(" · ") >= 2 and re.search(r"(?i)\b(attuale|pregresso|persistente|\d+)\b", t):
        # se inizia con meta, scarta
        head = t.split(" · ", 1)[0].strip().lower()
        if head in ("attuale", "pregresso", "secondario", "1", "2", "3"):
            return False
    return True


def extract_problemi_clinici_lines(
    assessment: Any,
    *,
    limit: int = 8,
    prefer_attuali: bool = True,
) -> List[str]:
    """
    Popola il box Smart «Problemi clinici» da ``problemi_clinici`` (preferito)
    o ``problemi``, solo descrizioni cliniche, senza metadati e senza doppioni.
    """
    ass = _as_dict(assessment)
    raw = ass.get("problemi_clinici")
    if not isinstance(raw, list) or not raw:
        raw = ass.get("problemi")
    if raw is None or raw == "":
        return []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]

    ranked: List[Tuple[int, str]] = []
    for item in raw:
        lab = _label_from_problema_item(item)
        if not _is_clinical_problema_label(lab):
            continue
        ranked.append((_problema_priority_rank(item), lab))

    has_attuali = any(pr == 1 for pr, _ in ranked)
    out: List[str] = []
    seen: Set[str] = set()
    n_pregressi = 0

    def _push(lab: str) -> bool:
        fp = _fingerprint(lab)
        if _is_near_duplicate(fp, seen):
            return False
        seen.add(fp)
        out.append(lab)
        return True

    # Prima gli attuali (motivo di consulto)
    for pr, lab in ranked:
        if pr != 1:
            continue
        _push(lab)
        if len(out) >= limit:
            return out

    # Poi fino a 2 pregressi rilevanti (se ci sono già attuali) oppure tutti se non ci sono attuali
    for pr, lab in ranked:
        if pr != 2:
            continue
        if prefer_attuali and has_attuali and n_pregressi >= 2:
            continue
        if _push(lab):
            n_pregressi += 1
        if len(out) >= limit:
            return out

    # Solo se ancora vuoto: secondari (meglio qualcosa di filtrato che metadati)
    if not out:
        for pr, lab in ranked:
            if pr != 3:
                continue
            _push(lab)
            if len(out) >= limit:
                break

    return out[:limit]


def _first_text(*vals: Any, max_len: int = 420, data_colloquio: Any = None) -> str:
    from application.smart.scrub_report_prose import scrub_smart_prose

    for v in vals:
        t = scrub_smart_prose(
            _plain(v, max_len=max_len * 2 if max_len else 0) or "",
            data_colloquio=data_colloquio,
        )
        if max_len and len(t) > max_len:
            t = t[: max_len - 1].rstrip() + "…"
        if t:
            return t
    return ""


_RE_ESAME = re.compile(
    r"(?i)\b("
    r"esam\w*|rx\b|radiograf\w*|risonanza|\bmri\b|\brm\b|ecograf\w*|"
    r"tac\b|tc\b|ematochimic\w*|laboratorio|visita\s+specialistic\w*|"
    r"accertament\w*|richied(?:ere|i)\s+(?:una?\s+)?(?:rx|rm|ecografia)|"
    r"referto|imaging"
    r")\b"
)
_RE_CASA = re.compile(
    r"(?i)\b("
    r"a\s+casa|domicilio|autocura|auto[- ]?trattamento|"
    r"eserciz\w*|stretching|cammino|camminare|passeggiat\w*|"
    r"quotidiano|ogni\s+giorno|home\s+exercise|compiti\s+a\s+casa|"
    r"tra\s+una\s+seduta|tra\s+le\s+sedute"
    r")\b"
)
_RE_SEDUTA = re.compile(
    r"(?i)\b("
    r"in\s+seduta|in\s+studio|manipolaz\w*|mobilizzaz\w*|"
    r"trattamento\s+(?:osteopatic\w*|manuale|eseguito)|"
    r"tecnica\s+(?:applicata|eseguita)|durante\s+la\s+seduta|"
    r"oggi\s+in\s+seduta|intervento\s+in\s+seduta"
    r")\b"
)


def _classify_free_advice(text: str) -> str:
    """Classifica una raccomandazione libera nel bucket più adatto."""
    if _RE_ESAME.search(text):
        return "accertamenti"
    if _RE_CASA.search(text):
        return "casa"
    if _RE_SEDUTA.search(text):
        return "in_seduta"
    return "consigli"


class _ActionBuckets:
    def __init__(self) -> None:
        self.buckets: Dict[str, List[str]] = {k: [] for k, _, _ in _BUCKET_META}
        self._seen: Set[str] = set()
        self._limits = {
            "in_seduta": 4,
            "consigli": 4,
            "casa": 4,
            "accertamenti": 4,
            "percorso": 5,
            "followup": 3,
        }

    def add(self, bucket: str, text: str) -> bool:
        t = " ".join(str(text or "").split()).strip()
        if len(t) < 3:
            return False
        fp = _fingerprint(t)
        if _is_near_duplicate(fp, self._seen):
            return False
        lim = self._limits.get(bucket, 4)
        if len(self.buckets.get(bucket, [])) >= lim:
            return False
        self._seen.add(fp)
        self.buckets.setdefault(bucket, []).append(t)
        return True

    def add_many(self, bucket: str, values: Any, *, limit: int = 8) -> None:
        for line in _collect_lines(values, limit=limit):
            self.add(bucket, line)

    def as_azioni(self) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for key, title, kind in _BUCKET_META:
            for detail in self.buckets.get(key) or []:
                out.append({"title": title, "detail": detail, "kind": kind, "bucket": key})
        return out

    def as_groups(self) -> List[Dict[str, Any]]:
        groups: List[Dict[str, Any]] = []
        for key, title, kind in _BUCKET_META:
            pts = self.buckets.get(key) or []
            if pts:
                groups.append({"key": key, "title": title, "kind": kind, "points": pts})
        return groups


def _assessment_report(
    ass: Dict[str, Any],
    sub: Dict[str, Any],
    *,
    data_colloquio: Any = None,
    soap: Any = None,
) -> List[Dict[str, Any]]:
    """Nucleo Smart: sezione A (sintesi + ipotesi; red/yellow flag da SOAP canone)."""
    from application.smart.smart_report_fields import (
        extract_ipotesi_lines,
        extract_red_flags_list,
        extract_sintesi_from_assessment,
        extract_yellow_flags,
        format_red_flag_line,
    )

    blocks: List[Dict[str, Any]] = []
    sintesi = extract_sintesi_from_assessment(
        ass, max_len=900, data_colloquio=data_colloquio, soap=soap
    )
    if sintesi:
        blocks.append({"label": "Sintesi clinica", "text": sintesi, "section": "A"})

    ipotesi = extract_ipotesi_lines(ass, limit=8)
    if ipotesi:
        blocks.append({"label": "Ipotesi di lavoro", "points": ipotesi, "section": "A"})

    # Top-level soap['red_flags'] (Clinica); esclude rifiutati in vista
    rf_rows = extract_red_flags_list(soap if soap is not None else {}, include_rifiutati=False)
    if not rf_rows:
        # fallback legacy nested (stringhe/liste in A/S)
        rf_rows = extract_red_flags_list(
            {"red_flags": ass.get("red_flags") or sub.get("red_flags")},
            include_rifiutati=False,
        )
    from application.smart.smart_report_fields import soap_text_for_red_flag_context

    rf_ctx = soap_text_for_red_flag_context(soap if soap is not None else {})
    attenzioni = [
        format_red_flag_line(e, contesto_testo=rf_ctx)
        for e in rf_rows
        if format_red_flag_line(e, contesto_testo=rf_ctx)
    ]
    if attenzioni:
        blocks.append(
            {
                "label": "Attenzioni / red flag",
                "points": attenzioni[:6],
                "tone": "warn",
                "section": "A",
            }
        )

    yf = extract_yellow_flags(soap if soap is not None else {})
    if yf.get("attivo") or yf.get("motivi"):
        y_pts = list(yf.get("motivi") or [])
        if yf.get("nota") and yf["nota"] not in y_pts:
            y_pts.append(yf["nota"])
        if not y_pts:
            y_pts = [f"Yellow flag ({yf.get('livello') or 'attivo'})"]
        blocks.append(
            {
                "label": f"Yellow flag · {yf.get('livello') or 'attivo'}",
                "points": y_pts[:5],
                "tone": "warn",
                "section": "A",
            }
        )
    return blocks


def _objective_notes(obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    """O allineato alla Clinica: limitazioni funzionali + note d'esame."""
    from application.smart.smart_report_fields import (
        extract_limitazioni_o,
        extract_reperti_o,
    )

    blocks: List[Dict[str, Any]] = []
    lim = extract_limitazioni_o(obj, limit=8)
    if lim:
        blocks.append(
            {
                "label": "Limitazioni funzionali",
                "points": lim,
                "section": "O",
            }
        )
    note = extract_reperti_o(obj, limit=10)
    if note:
        blocks.append(
            {
                "label": "Note d'esame",
                "points": note,
                "section": "O",
            }
        )
    return blocks


def build_quadro_operativo(
    soap: Any,
    *,
    profilo: Optional[Dict[str, Any]] = None,
    data_colloquio: Any = None,
    trascrizione: str = "",
) -> Dict[str, Any]:
    """
    Report Smart in tre livelli:

    1. **A** valutazione / sintesi
    2. **O** osservazioni cliniche (limitazioni funzionali + note d'esame)
    3. **P** piano terapeutico (bucket azioni)

    ``trascrizione`` (grezzo colloquio) arricchisce P evidence-gated in export
    (follow-up timing, esercizi, restrizioni) anche se il plan DB è generico.

    {
      "has_content": bool,
      "valutazione": [...],   # da A
      "osservazioni": [...],  # da O
      "quadro": [...],        # valutazione + osservazioni (retrocompat template)
      "azioni" / "azione_groups": piano P,
      "summary_line": str,
    }
    """
    data = _norm_soap(soap)
    try:
        from core.temporalita_prosa import resolve_data_colloquio, stamp_data_colloquio_on_soap

        dc = resolve_data_colloquio(
            data_riferimento=data_colloquio,
            soap=data if isinstance(data, dict) else None,
        )
        if dc is not None and isinstance(soap, dict):
            stamp_data_colloquio_on_soap(soap, dc)
        elif dc is not None and isinstance(data, dict):
            stamp_data_colloquio_on_soap(data, dc)
    except Exception:
        dc = data_colloquio

    sub = _as_dict(data.get("subjective"))
    obj = _as_dict(data.get("objective"))
    ass = _as_dict(data.get("assessment"))
    plan = _as_dict(data.get("plan"))

    valutazione = _assessment_report(
        ass, sub, data_colloquio=dc, soap=data
    )
    osservazioni = _objective_notes(obj)
    # Se A è povera, una riga di contesto da S (non come nucleo del report)
    if not valutazione:
        motivo = _first_text(
            sub.get("motivo_consulto"),
            sub.get("descrizione_sintomi"),
            max_len=360,
            data_colloquio=dc,
        )
        if motivo:
            valutazione = [
                {
                    "label": "Contesto (da S)",
                    "text": motivo,
                    "section": "A",
                }
            ]

    quadro = list(valutazione) + list(osservazioni)

    buckets = _ActionBuckets()

    # P — stessa popolazione del form Modifica (extract_plan_smart_fields)
    from application.smart.smart_report_fields import extract_plan_smart_fields

    _tx = (trascrizione or "").strip()
    if not _tx and isinstance(data, dict):
        _tx = str(
            data.get("_trascrizione_riferimento")
            or data.get("_testo_colloquio_grezzo")
            or data.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    if not _tx and isinstance(soap, dict):
        _tx = str(
            soap.get("_trascrizione_riferimento")
            or soap.get("_testo_colloquio_grezzo")
            or soap.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    plan_f = extract_plan_smart_fields(plan, trascrizione=_tx)
    for form_key, bucket_key in (
        ("p_in_seduta", "in_seduta"),
        ("p_consigli", "consigli"),
        ("p_casa", "casa"),
        ("p_accertamenti", "accertamenti"),
        ("p_percorso", "percorso"),
        ("p_followup", "followup"),
    ):
        for line in plan_f.get(form_key) or []:
            buckets.add(bucket_key, line)

    azioni = buckets.as_azioni()
    groups = buckets.as_groups()

    summary_bits: List[str] = []
    if profilo and isinstance(profilo, dict):
        lab = profilo.get("etichetta_profilo") or profilo.get("tipo")
        if lab:
            summary_bits.append(str(lab))
    for b in valutazione:
        if b.get("text"):
            summary_bits.append(str(b["text"])[:110] + ("…" if len(str(b["text"])) > 110 else ""))
            break
        pts = b.get("points") or []
        if pts:
            summary_bits.append(str(pts[0])[:110])
            break

    has_content = bool(quadro or azioni)
    # Step 4 scheda (riassunto operativo) — se assente si ricostruisce al volo
    scheda: Dict[str, Any] = {}
    try:
        from application.smart.step4_scheda import (
            condense_red_flag_items_for_scheda,
            get_smart_scheda,
        )
        from application.smart.smart_report_fields import (
            extract_red_flags_list,
            extract_subjective_smart_fields,
            soap_text_for_red_flag_context,
        )

        soap_data = data if data else soap
        scheda = get_smart_scheda(soap_data, data_colloquio=dc)
        scheda = dict(scheda) if isinstance(scheda, dict) else {}
        # Sempre ricalcola RF+azioni al volo (evita stenografia legacy in cache/DB/LLM)
        # Nota: le azioni devono essere frasi italiane chiare, non bullet tipo «O / non-MSK».
        sub_f = extract_subjective_smart_fields(soap_data)
        rf_items = condense_red_flag_items_for_scheda(
            extract_red_flags_list(soap_data, include_rifiutati=False),
            contesto_testo=soap_text_for_red_flag_context(soap_data),
            motivo=sub_f.get("s_motivo") or "",
            sintomi=sub_f.get("s_sintomi") or "",
            remota=sub_f.get("s_remota") or "",
        )
        scheda["red_flags_items"] = rf_items
        scheda["red_flags"] = [
            (
                f"{it['segnale']} — Azione: {it['azione']}"
                if it.get("azione")
                else str(it.get("segnale") or "")
            )
            for it in rf_items
            if it.get("segnale")
        ]
        # Allinea piano scheda ai bucket P evidence-gated (follow-up/casa dal grezzo)
        # così relazione/PDF non restano sul Follow-up canned della cache Step4.
        try:
            from application.smart.smart_report_fields import (
                format_piano_labeled_from_plan_fields,
            )

            piano_aligned = format_piano_labeled_from_plan_fields(plan_f)
            if piano_aligned:
                scheda["piano"] = piano_aligned
        except Exception:
            pass
    except Exception:
        scheda = {}

    red_flags_cards: List[Dict[str, Any]] = []
    try:
        from core.red_flags_soap_text import iter_red_flags_soap_cards

        red_flags_cards = iter_red_flags_soap_cards(
            data if data else soap, include_rifiutati=False
        )
    except Exception:
        red_flags_cards = []

    return {
        "has_content": has_content or bool(scheda.get("has_content")),
        "valutazione": valutazione,
        "osservazioni": osservazioni,
        "quadro": quadro,
        "azioni": azioni,
        "azione_groups": groups,
        "summary_line": " · ".join(summary_bits) if summary_bits else "",
        "n_azioni": len(azioni),
        "scheda": scheda,
        "red_flags_cards": red_flags_cards,
    }


def quadro_operativo_as_test_tuple(soap: Any) -> Tuple[int, int]:
    """Helper test: (n_blocchi_quadro, n_azioni)."""
    q = build_quadro_operativo(soap)
    return len(q.get("quadro") or []), int(q.get("n_azioni") or 0)
