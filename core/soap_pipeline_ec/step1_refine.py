# -*- coding: utf-8 -*-
"""
Step 1 EC — post-process deterministico su grezzo (no LLM).

- Diarizzazione: rimuove sintomi attribuiti al terapista
- Lateralità da finestra grezzo (distretti bilaterali, es. anca dx + sx)
- Timeline atomica: eventi distinti per lato quando il grezzo lo attesta
- Fallback terminologia_clinica minima se mapping LLM assente
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.sintomi_step1_fidelity import lateralita_markers

_WINDOW = 90

_DISTRETTO_RX: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("anca", re.compile(r"(?i)\b(?:anca|coxartros\w*|coxofemor\w*|iaca)\b")),
    ("ginocchio", re.compile(r"(?i)\bginocch\w*\b")),
    ("spalla", re.compile(r"(?i)\b(?:spalla|omer\w*)\b")),
    ("cervicale", re.compile(r"(?i)\b(?:cervical\w*|collo)\b")),
    ("lombare", re.compile(r"(?i)\b(?:lomb\w*|schiena)\b")),
    ("mano", re.compile(r"(?i)\b(?:man[oi]|parestes\w*)\b")),
    ("piede", re.compile(r"(?i)\b(?:pied[ei]|alluce)\b")),
    ("masticazione", re.compile(
        r"(?i)\b(?:masticaz\w*|atm|temporomandibol\w*|mandibol\w*|mascell\w*|brux)\b"
    )),
    ("voce", re.compile(
        r"(?i)\b(?:voce|lingua|parl\w*|doppiator\w*|fonazion\w*|articolazion\w*\s+(?:della\s+)?parola)\b"
    )),
)

_RX_CHIR_ANCA = re.compile(
    r"(?i)\b("
    r"protes\w*|intervent\w*|operat\w*|artroscop\w*|coxartros\w*|"
    r"da\s+operare|operat[oa]\b|sostituz\w*\s+d['\u2019]?\s*anca"
    r")\b"
)
_RX_BILAT_GLOBAL = re.compile(
    r"(?i)\b(bilater\w+|entramb[ie]|ambedue|due\s+anc[he])\b"
)
_RX_TERAPISTA = re.compile(
    r"(?i)\b("
    r"terapist\w*|faccio\s+io|proviamo|devi\s+|obiettivo\s*:|"
    r"in\s+seduta\s+le\s+|manovr\w+|palp\w+\s+(?:qui|lì)"
    r")\b"
)

_LAT_CANON = {
    "sinistra": "sinistra",
    "sinistro": "sinistra",
    "sn": "sinistra",
    "sx": "sinistra",
    "destra": "destra",
    "destro": "destra",
    "dx": "destra",
    "bilaterale": "bilaterale",
    "bilaterali": "bilaterale",
}


def _norm_lato(raw: str) -> str:
    t = (raw or "").strip().lower()
    if not t:
        return ""
    for m in lateralita_markers(t):
        c = _LAT_CANON.get(m.lower(), "")
        if c:
            return c
    if "sinistr" in t or t in ("sx", "sn"):
        return "sinistra"
    if "destr" in t or t == "dx":
        return "destra"
    if "bilater" in t or "entramb" in t:
        return "bilaterale"
    return ""


def _lato_da_finestra(grezzo: str, anchor: re.Pattern[str], *, window: int = _WINDOW) -> str:
    narr = str(grezzo or "")
    if not narr.strip():
        return ""
    for m in anchor.finditer(narr):
        start = max(0, m.start() - window)
        end = min(len(narr), m.end() + window)
        chunk = narr[start:end]
        markers = lateralita_markers(chunk)
        if "bilater" in " ".join(markers).lower() or _RX_BILAT_GLOBAL.search(chunk):
            return "bilaterale"
        lat = _norm_lato(" ".join(markers))
        if lat:
            return lat
    return ""


def _estrai_coppie_distretto_lato_grezzo(
    grezzo: str,
    distretto: str,
    dist_rx: re.Pattern[str],
) -> List[Tuple[str, str]]:
    """
    Eventi distinti (tipo_hint, lato) attestati nel grezzo per un distretto bilaterale.
    Es.: protesi anca sinistra + coxartrosi anca destra → due tuple.
    """
    narr = str(grezzo or "")
    if not narr.strip():
        return []
    seen: Set[Tuple[str, str]] = set()
    out: List[Tuple[str, str]] = []

    # Frasi spezzate su punteggiatura forte
    frasi = re.split(r"(?<=[.!?;])\s+|\n+", narr)
    for frase in frasi:
        if not dist_rx.search(frase):
            continue
        lat = _norm_lato(" ".join(lateralita_markers(frase)))
        if not lat and _RX_BILAT_GLOBAL.search(frase):
            lat = "bilaterale"
        if not lat:
            lat = _lato_da_finestra(frase, dist_rx, window=60)
        if not lat:
            continue
        tipo = "patologia"
        low_f = frase.lower()
        if re.search(r"(?i)\bcoxartros\w*\b", frase) and not re.search(
            r"(?i)\b(?:protes\w*|operat[oa]\b|intervent\w*\s+(?:all|di|del))\b", frase
        ):
            tipo = "patologia"
        elif re.search(r"(?i)\bda\s+(?:operare|trattare)\b", frase) and not re.search(
            r"(?i)\b(?:protes\w*|operat[oa]\b)\b", frase
        ):
            tipo = "patologia"
        elif _RX_CHIR_ANCA.search(frase) or re.search(
            r"(?i)\b(intervent\w*|operat\w*|protes\w*)\b", frase
        ):
            tipo = "intervento"
        key = (tipo, lat)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)

    # Pattern compatti anca+ lato non catturati da frasi lunghe
    if distretto == "anca":
        _RX = re.compile(
            r"(?i)"
            r"(?:"
            r"(?P<lat>sinistr\w*|destr\w*|\bdx\b|\bsx\b)[^.]{0,55}?"
            r"(?:protes\w*|intervent\w*|operat\w*|coxartros\w*)[^.]{0,35}?"
            r"(?:anca|coxartros\w*)"
            r"|"
            r"(?:protes\w*|intervent\w*|operat\w*)[^.]{0,45}?"
            r"(?:anca|coxartros\w*)[^.]{0,35}?"
            r"(?P<lat2>sinistr\w*|destr\w*|\bdx\b|\bsx\b)"
            r"|"
            r"(?:anca|coxartros\w*)[^.]{0,25}?"
            r"(?P<lat3>sinistr\w*|destr\w*|\bdx\b|\bsx\b)"
            r"[^.]{0,40}?"
            r"(?:protes\w*|intervent\w*|operat\w*|da\s+operare|operat[oa])"
            r")"
        )
        for m in _RX.finditer(narr):
            lat_raw = m.group("lat") or m.group("lat2") or m.group("lat3") or ""
            lat = _norm_lato(lat_raw)
            if not lat:
                continue
            tipo = "intervento" if _RX_CHIR_ANCA.search(m.group(0)) else "patologia"
            key = (tipo, lat)
            if key not in seen:
                seen.add(key)
                out.append(key)

    return out


def _distretto_in_testo(text: str) -> str:
    for name, rx in _DISTRETTO_RX:
        if rx.search(text or ""):
            return name
    return ""


def _filtra_speaker_terapista(normalized: Dict[str, Any]) -> None:
    sintomi = normalized.get("sintomi_attuali")
    if not isinstance(sintomi, list):
        return
    kept: List[Dict[str, Any]] = []
    for sym in sintomi:
        if not isinstance(sym, dict):
            continue
        sp = str(sym.get("speaker") or "paziente").lower()
        if sp == "terapista":
            continue
        voce = str(sym.get("voce_paziente") or "")
        if sp == "incerto" and _RX_TERAPISTA.search(voce):
            continue
        kept.append(sym)
    normalized["sintomi_attuali"] = kept


def _applica_lateralita_sintomi(normalized: Dict[str, Any], grezzo: str) -> None:
    for sym in normalized.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        # Ricalcola sempre (dopo polish la voce è isolata)
        sym["lato"] = ""
        dom = str(sym.get("dominio") or "")
        voce = str(sym.get("voce_paziente") or "")
        term = str(sym.get("terminologia_clinica") or "")
        blob = " ".join(x for x in (dom, voce, term) if x)
        dist = _distretto_in_testo(blob.lower()) or _distretto_in_testo(dom.lower())
        if not dist:
            continue
        # Voce/masticazione: lateralità solo se nel testo del dominio, mai da piede/spalla
        if dist in ("voce", "masticazione"):
            lat_local = _norm_lato(" ".join(lateralita_markers(blob)))
            if lat_local and not re.search(r"(?i)pied|capsul|spall|ginocch", blob):
                sym["lato"] = lat_local
            else:
                sym["lato"] = ""
            continue
        dist_rx = dict(_DISTRETTO_RX).get(dist)
        if not dist_rx:
            continue
        # Prima dal testo già polishato del dominio, poi finestra grezzo
        lat = _norm_lato(" ".join(lateralita_markers(voce + " " + term)))
        if not lat:
            lat = _lato_da_finestra(grezzo, dist_rx)
        if not lat:
            lat = _norm_lato(" ".join(lateralita_markers(blob)))
            # Lombare/cervicale: non ereditare lato da capsulite/piede nel mash
            if lat and dist in ("lombare", "cervicale"):
                if re.search(r"(?i)capsulit|pied[ei]|alluce|\bmtp\b", blob):
                    if not re.search(
                        r"(?i)(?:lomb|schiena|cervic|collo).{0,30}"
                        + re.escape(lat[:4]),
                        blob,
                    ):
                        lat = ""
        if lat:
            sym["lato"] = lat
        else:
            sym["lato"] = ""

def _timeline_key(item: Dict[str, Any]) -> str:
    tipo = str(item.get("tipo") or "").lower()
    dist = _distretto_in_testo(
        " ".join(
            str(item.get(k) or "")
            for k in ("evento", "terminologia_clinica", "voce_paziente")
        )
    )
    lat = _norm_lato(str(item.get("lato") or ""))
    return f"{tipo}|{dist}|{lat}"


def _ginocchio_patologia_attestata(grezzo: str) -> bool:
    """False se il grezzo nega problemi al ginocchio o cita solo manovre/ROM."""
    g = str(grezzo or "")
    if re.search(
        r"(?i)ginocchi\w*.{0,100}(?:non\s+danno\s+problem|neanche|non\s+da\s+problem)",
        g,
    ):
        return False
    if re.search(
        r"(?i)(?:non\s+danno\s+problem|non\s+da\s+problem).{0,100}ginocch",
        g,
    ):
        return False
    return bool(
        re.search(
            r"(?i)(?:dol|fastid|infiamm|problem|male|dolor).{0,160}ginocch|"
            r"ginocch.{0,80}(?:dol|fastid|infiamm|problem|male|dolor)",
            g,
        )
    )


def _arricchisci_timeline_bilaterale(normalized: Dict[str, Any], grezzo: str) -> None:
    timeline = normalized.get("timeline_anamnesi")
    if not isinstance(timeline, list):
        timeline = []
        normalized["timeline_anamnesi"] = timeline

    existing_keys = {_timeline_key(it) for it in timeline if isinstance(it, dict)}

    for dist, dist_rx in _DISTRETTO_RX:
        if dist not in ("anca", "ginocchio", "spalla", "piede"):
            continue
        coppie = _estrai_coppie_distretto_lato_grezzo(grezzo, dist, dist_rx)
        if not coppie:
            continue

        # Aggiorna lato su voci esistenti senza lato
        for item in timeline:
            if not isinstance(item, dict):
                continue
            blob = " ".join(
                str(item.get(k) or "")
                for k in ("evento", "terminologia_clinica", "voce_paziente")
            )
            if not dist_rx.search(blob):
                continue
            if str(item.get("lato") or "").strip():
                continue
            lat = _lato_da_finestra(grezzo, dist_rx)
            if lat:
                item["lato"] = lat

        # Aggiungi eventi mancanti per lato (es. anca sx operata + dx da trattare)
        lati_grezzo = {lat for _tipo, lat in coppie if lat and lat != "bilaterale"}
        lati_timeline = {
            _norm_lato(str(it.get("lato") or ""))
            for it in timeline
            if isinstance(it, dict)
            and dist_rx.search(
                " ".join(
                    str(it.get(k) or "")
                    for k in ("evento", "terminologia_clinica", "voce_paziente")
                )
            )
        }
        lati_timeline.discard("")

        for tipo_hint, lat in coppie:
            if lat == "bilaterale":
                continue
            if lat in lati_timeline:
                continue
            # Solo se il grezzo attesta chiaramente un secondo lato
            if len(lati_grezzo) < 2 and lat not in lati_grezzo:
                continue
            term = f"{tipo_hint} {dist} {lat}".strip()
            if dist == "anca" and tipo_hint == "intervento":
                term = f"intervento protesi coxofemorale {lat}"
            elif dist == "anca" and tipo_hint == "patologia":
                term = f"coxartrosi {lat}"
            elif dist == "ginocchio" and tipo_hint == "patologia":
                if not _ginocchio_patologia_attestata(grezzo):
                    continue
                term = f"Patologia ginocchio {lat}".strip()
            elif dist == "piede" and tipo_hint == "patologia":
                # Preferisci Capsulite/MTP/carico se attestati (no stub «Patologia piede»)
                if re.search(
                    r"(?i)\bcapsulit\w*|primo\s+(?:dito|mtp)|metatarso|alluce|"
                    r"carico.{0,40}pied|pied.{0,40}carico",
                    grezzo,
                ):
                    if re.search(r"(?i)\bcapsulit", grezzo):
                        term = f"Capsulite del primo dito / MTP piede {lat}".strip()
                    elif re.search(r"(?i)\balluce|primo\s+(?:dito|mtp)", grezzo):
                        term = f"Dolore alluce / primo raggio piede {lat}".strip()
                    else:
                        term = f"Dolore al piede in carico ({lat})".strip()
                else:
                    term = f"Patologia piede {lat}".strip()
            new_item = {
                "ordine": len(timeline) + 1,
                "periodo": "",
                "tipo": tipo_hint if tipo_hint in ("intervento", "patologia", "trauma") else "altro",
                "evento": term,
                "lato": lat,
                "voce_paziente": "",
                "terminologia_clinica": term,
                "speaker": "paziente",
            }
            key = _timeline_key(new_item)
            if key in existing_keys:
                continue
            existing_keys.add(key)
            timeline.append(new_item)
            lati_timeline.add(lat)

    # Riordina ordine
    for i, item in enumerate(timeline):
        if isinstance(item, dict):
            item["ordine"] = i + 1


def _split_sintomi_anca_bilaterale(normalized: Dict[str, Any], grezzo: str) -> None:
    """Se grezzo attesta anca dx e sx come disturbi distinti, separa domini."""
    dist_rx = dict(_DISTRETTO_RX)["anca"]
    coppie = _estrai_coppie_distretto_lato_grezzo(grezzo, "anca", dist_rx)
    lati = {lat for _t, lat in coppie if lat and lat != "bilaterale"}
    if len(lati) < 2:
        return

    sintomi = normalized.get("sintomi_attuali") or []
    anca_syms = [
        s
        for s in sintomi
        if isinstance(s, dict) and dist_rx.search(str(s.get("dominio") or "anca"))
    ]
    if len(anca_syms) != 1:
        return
    base = anca_syms[0]
    if str(base.get("lato") or "").strip():
        return

    new_syms: List[Dict[str, Any]] = []
    for sym in sintomi:
        if sym is base:
            for lat in sorted(lati):
                clone = copy.deepcopy(base)
                clone["dominio"] = f"Anca {lat}"
                clone["lato"] = lat
                term = str(clone.get("terminologia_clinica") or "").strip()
                if term and lat not in term.lower():
                    clone["terminologia_clinica"] = f"{term} — {lat}"
                new_syms.append(clone)
        else:
            new_syms.append(sym)
    normalized["sintomi_attuali"] = new_syms


def _completa_terminologia(normalized: Dict[str, Any]) -> None:
    """Mapping minimo voce → terminologia se LLM ha lasciato vuoto."""
    _MAP = (
        (re.compile(r"(?i)testa\s+bloccat"), "limitazione ROM cervicale"),
        (re.compile(r"(?i)addorment\w*|parestes"), "parestesia/disturbo sensitivo"),
        (re.compile(r"(?i)mal\s+di\s+schiena|lomb"), "lombalgia"),
        (re.compile(r"(?i)brux|mascel|mastic"), "disturbo ATM/masticatorio"),
    )
    for sym in normalized.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        if str(sym.get("terminologia_clinica") or "").strip():
            continue
        voce = str(sym.get("voce_paziente") or "").strip()
        if not voce:
            continue
        for rx, term in _MAP:
            if rx.search(voce):
                sym["terminologia_clinica"] = term
                break
        if not str(sym.get("terminologia_clinica") or "").strip():
            sym["terminologia_clinica"] = voce

    for item in normalized.get("timeline_anamnesi") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("terminologia_clinica") or "").strip():
            continue
        ev = str(item.get("evento") or "").strip()
        if ev:
            item["terminologia_clinica"] = ev


_RX_REPERTO_TART_GREZZO = re.compile(
    r"(?i)(?:"
    r"(?:cervical\w*|collo|rachide\s+cervicale|atm|temporomandibol\w*|"
    r"sacr\w*|lomb\w*|spalla|ginocch\w*|anca|apofisi|scalen\w*|"
    r"muscolatura\s+(?:cervical\w*|paravertebral\w*)|capo|"
    r"apertura\s+(?:della\s+)?bocca|resistenza\s+(?:all['’])?apertura|"
    r"lombo[\s\-]?sacr|carico\s+(?:sulla\s+)?gamba|test\s+(?:di\s+)?carico"
    r")[^.!?\n]{0,160}(?:tart|\d\s*/\s*3|lieve|moderat\w*|forte|rigidit\w*|"
    r"iperton\w*|limitat\w*|dolorabilit\w*|palpaz\w*|rom\b|range|"
    r"mobilit\w*|blocc\w*|tes[oaie]\b|positiv\w*|negativ\w*|dolor)"
    r"|(?:tart|TART)[^.!?\n]{0,100}(?:cervical\w*|atm|collo|sacr\w*|scalen)"
    r"|\bC[1-7]\b[^.!?\n]{0,80}(?:tart|\d|lieve|moderat|forte|rigidit)"
    # Note d'esame parlato / ASR senza jargon TART esplicito
    r"|(?:all['’]esame|in\s+seduta|palp\w*|vedo|sento|noto|testiamo|proviamo)[^.!?\n]{0,160}"
    r"(?:cervical|collo|capo|lomb|spalla|ginocch|rigid|limit|tes[oaie]|rom|tart|"
    r"scalen|bocca|mandibol|sacr|carico|gamba)"
    r"|(?:limitaz\w+\s+(?:del\s+|di\s+)?(?:rom|moviment\w*|capo|collo)|"
    r"rom\s+(?:molto\s+)?limit\w*|mobilit\w+\s+(?:del\s+)?capo\s+limit|"
    r"palpaz\w+\s+(?:degli?\s+)?scalen|apertura\s+(?:della\s+)?bocca|"
    r"test\s+(?:lombo[\s\-]?sacr|carico)|carico\s+(?:sulla\s+)?gamba)"
    r")"
)
_RX_ESAME_TERAPISTA = re.compile(
    r"(?i)\b(?:palp\w*|tart\b|valut\w+|esamin\w+|mobilit|rom\b|controllo|"
    r"in\s+seduta|vediamo|test\s+funzional|all['\u2019]esame|vedo|sento|noto|"
    r"limitaz\w+|rigidit\w*|iperton\w*|testiamo|proviamo|"
    r"apertura\s+(?:della\s+)?bocca|scalen\w*|carico\s+(?:sulla\s+)?gamba|"
    r"lombo[\s\-]?sacr|\btest\b|\bcarico\b|tes[oaie]\b|tension\w*|"
    r"fasc[ea]\w*|maxillo|tessut[oi]\s+moll)\b"
)

# Pattern parlati corpus-general (anche a cavallo di punti ASR)
_REPERTO_PARLATO_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)scalen\w*.{0,60}tes[oaie]|tes[oaie].{0,60}scalen\w*"
        ),
        "Cervicale: scaleni in tensione alla palpazione",
    ),
    (
        re.compile(
            r"(?i)(?:tensione|tes[oaie]).{0,50}"
            r"(?:maxillo|mandibol|atm)|"
            r"(?:maxillo|mandibol|atm).{0,50}(?:tensione|tes[oaie])"
        ),
        "ATM: tensione maxillo-mandibolare",
    ),
    (
        re.compile(
            r"(?i)fasc[ea]\w*.{0,40}profond|profond\w*.{0,40}fasc[ea]"
        ),
        "Cervicale: fasce profonde",
    ),
    (
        re.compile(
            r"(?i)(?:lomb\w*|schiena).{0,50}(?:rigid|tes[oaie]|iperton)|"
            r"(?:rigid|tes[oaie]|iperton).{0,50}(?:lomb\w*|schiena)"
        ),
        "Lombare: rigidità alla palpazione",
    ),
    (
        re.compile(
            r"(?i)mobilit\w+\s+articolar\w*|articolar\w+\s+ok|"
            r"tessut[oi]\s+moll\w*"
        ),
        "Mobilità articolare / tessuti molli valutati in seduta",
    ),
    (
        re.compile(
            r"(?i)(?:cervical\w*|collo|capo).{0,50}"
            r"(?:mobilit|rom|limit)|"
            r"(?:mobilit|rom).{0,50}(?:cervical|collo|capo)"
        ),
        "Cervicale: mobilità / ROM valutata",
    ),
)

_RX_DIALOGO_ASR_REPERTO = re.compile(
    r"(?i)\b(?:"
    r"cio[eè]|cioe|diciamo|"
    r"non\s+c['\u2019]?ho|"
    r"mi\s+posso|"
    r"cercar(?:e)?\s+di|"
    r"se\s+c['\u2019]?[eè]\s+una\s+cosa\s+da\s+fare|"
    r"io\s+(?:mi\s+)?posso\s+occupare"
    r")\b"
)


def _formatta_reperto_grezzo(frase: str) -> str:
    """
    Distretto: bullet clinico. Rifiuta dialogo ASR; se il chunk ha fatti attestati
    (TART/grado/ROM) li riformula in prosa clinica corta (evidence-gated).
    """
    raw = re.sub(r"\s+", " ", str(frase or "").strip(" .;,-"))
    if not raw:
        return ""
    try:
        from core.osservazioni_esame_referto import (
            riformula_riga_esame_clinica,
            riga_e_dialogo_asr_esame,
        )

        if riga_e_dialogo_asr_esame(raw) or _RX_DIALOGO_ASR_REPERTO.search(raw):
            ref = riformula_riga_esame_clinica(raw)
            if not ref:
                return ""
            raw = ref.split("\n")[0].strip()
    except Exception:
        if _RX_DIALOGO_ASR_REPERTO.search(raw) and not re.search(
            r"(?i)\b(?:tart\s*[0-3]|grado\s*[0-3]|limitaz\w+.{0,20}rom)\b", raw
        ):
            return ""

    s = raw
    if not s:
        return ""
    if re.match(r"(?i)^(?:cervicale|atm|sacro|lombare|ginocchio|arto)\s*:", s):
        return s[:420].strip()
    # Preferisci bullet clinici corti se il testo misto ha fatti attestati
    try:
        from core.osservazioni_esame_referto import _fatti_clinici_da_testo_esame

        fatti = _fatti_clinici_da_testo_esame(s)
        if fatti:
            return "\n".join(fatti)[:420].strip()
    except Exception:
        pass
    # «All'esame palpazione cervicale con TART 2…» → bullet corto Distretto:
    if re.search(r"(?i)\bTART\s*[0-3]\b", s) and re.search(
        r"(?i)\b(?:cervical\w*|collo|lomb\w*|ginocch\w*|sacr\w*|atm|trigemin)\b", s
    ):
        try:
            from core.osservazioni_esame_referto import _fatti_clinici_da_testo_esame

            fatti = _fatti_clinici_da_testo_esame(s)
            if fatti:
                return fatti[0][:420].strip()
        except Exception:
            pass
    if re.match(r"(?i)^(?:cervical\w*|collo|rachide\s+cervicale|atm|sacr\w*)", s):
        if ":" not in s[:40]:
            head = "Cervicale" if re.search(r"(?i)cervical|collo|rachide", s[:30]) else ""
            if re.search(r"(?i)\batm|temporomandibol|mandibol", s[:40]):
                head = "ATM"
            elif re.search(r"(?i)sacr", s[:30]):
                head = "Sacro"
            if head:
                if re.search(r"(?i)\bTART\s*([0-3])\b", s) and head == "Cervicale":
                    m = re.search(r"(?i)\bTART\s*([0-3])\b(?:\s*\(([^)]+)\))?", s)
                    if m:
                        lab = (m.group(2) or "").strip()
                        core = f"TART {m.group(1)}" + (f" ({lab})" if lab else "")
                        det = re.search(
                            r"(?i)su\s+((?:muscolatura\s+)?"
                            r"(?:paravertebral\w*|scalen\w*)[^.;]{0,50})",
                            s,
                        )
                        if det:
                            core = f"{core} su {det.group(1).strip().rstrip(',;')}"
                        elif re.search(r"(?i)limitaz|rom\b", s):
                            core = f"{core} su limitazione ROM"
                        s = f"{head}: {core}"
                    else:
                        s = f"{head}: {s}"
                elif re.search(r"(?i)limitaz\w+|rom\b|rigidit", s) and head == "Cervicale":
                    bits = []
                    if re.search(r"(?i)limitaz|rom\b", s):
                        bits.append("limitazione ROM")
                    if re.search(r"(?i)rigidit", s):
                        bits.append("rigidità")
                    s = f"{head}: " + ("; ".join(bits) if bits else s)
                else:
                    s = f"{head}: {s}"
    return s[:420].strip()


def enrich_reperti_esame_da_grezzo(
    normalized: Dict[str, Any], grezzo: str
) -> Dict[str, Any]:
    """
    Arricchisce reperti_esame_seduta da grezzo (palpazione/TART/ROM terapista).
    Non sovrascrive reperti già presenti; cattura anche note ASR senza jargon TART.
    """
    out = copy.deepcopy(normalized) if isinstance(normalized, dict) else {}
    g = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    if len(g) < 80:
        return out
    existing = [
        re.sub(r"\s+", " ", str(x or "").strip().lower())
        for x in (out.get("reperti_esame_seduta") or [])
        if str(x or "").strip()
    ]
    seen = set(existing)
    nuovi: List[str] = []

    def _push(fmt: str) -> None:
        key = re.sub(r"\s+", " ", str(fmt or "").lower())[:160]
        if not key or key in seen:
            return
        seen.add(key)
        nuovi.append(fmt)

    # 1) Pattern parlati su grezzo intero (anche a cavallo di punti ASR)
    for rx, label in _REPERTO_PARLATO_PATTERNS:
        if rx.search(g):
            _push(label)

    # 2) Frasi con marker TART/esame
    for frase in re.split(r"(?<=[.!?;])\s+", g):
        chunk = str(frase or "").strip()
        if len(chunk) < 16 or not _RX_REPERTO_TART_GREZZO.search(chunk):
            continue
        if not _RX_ESAME_TERAPISTA.search(chunk) and not re.search(
            r"(?i)\b(?:tart\b|C[1-7]\b|rom\b|all['\u2019]esame)", chunk
        ):
            continue
        if re.search(
            r"(?i)\b(?:da\s+circa|anno\s+e\s+mezzo|mi\s+sveglio|mi\s+fa\s+male)\b",
            chunk,
        ) and not re.search(
            r"(?i)\b(?:palp|tart|all['\u2019]esame|in\s+seduta|vedo|rom|tes[oaie]|tension)\b",
            chunk,
        ):
            continue
        if _RX_DIALOGO_ASR_REPERTO.search(chunk) and not re.search(
            r"(?i)\b(?:tart\s*[0-3]|grado\s*[0-3]|palpaz\w*|limitaz\w+.{0,20}rom|"
            r"all['\u2019]esame|tes[oaie]|tension|scalen|fasc)\b",
            chunk,
        ):
            continue
        fmt = _formatta_reperto_grezzo(chunk)
        if fmt:
            _push(fmt)

    # 3) Fallback classic O-line recovery se ancora vuoto
    if not nuovi and not existing:
        try:
            from core.step1_slot_completeness import _RX_O_LINES, _snippet_frase_grezzo

            for rx, label in _RX_O_LINES:
                m = rx.search(g)
                if not m:
                    continue
                snip = _snippet_frase_grezzo(g, m)
                _push(snip or label)
        except Exception:
            pass

    if nuovi:
        out["reperti_esame_seduta"] = list(out.get("reperti_esame_seduta") or []) + nuovi
        out["_enrich_reperti_grezzo"] = True
    return out



_DOMAIN_LABEL = {
    "cervicale": "Cervicale",
    "lombare": "Lombare",
    "spalla": "Spalla",
    "mano": "Mano",
    "ginocchio": "Ginocchio",
    "masticazione": "Masticazione",
    "voce": "Voce/lingua",
    "anca": "Anca",
    "piede": "Piede",
}


def _sintomo_da_linea(
    line: str,
    *,
    dist: str,
    offset_grezzo: Optional[int] = None,
    fase: Optional[str] = None,
    tempo_attestato: Optional[str] = None,
) -> Dict[str, Any]:
    lato = _norm_lato(" ".join(lateralita_markers(line)))
    lab = _DOMAIN_LABEL.get(dist, dist.title())
    voce = str(line or "").strip()
    row: Dict[str, Any] = {
        "dominio": lab,
        "lato": lato,
        "voce_paziente": voce,
        "terminologia_clinica": voce,
        "socrates": {},
        "hpi": [voce],
        "speaker": "paziente",
    }
    if offset_grezzo is not None:
        row["offset_grezzo"] = offset_grezzo
    if fase:
        row["fase"] = fase
    if tempo_attestato:
        row["tempo_attestato"] = tempo_attestato
    return row


def _attacca_cronologia_su_sintomi(
    sintomi: List[Dict[str, Any]], grezzo: str
) -> None:
    """Annota offset/fase/tempo sull'inventario (in-place, evidence-gated)."""
    g = str(grezzo or "")
    if len(g.strip()) < 60 or not sintomi:
        return
    try:
        from core.s_clinical_inventory import (
            fase_per_dominio,
            offset_dominio_in_grezzo,
            tempo_attestato_per_dominio,
        )
    except Exception:
        return
    # Prima passata: offset per dominio
    annotated = 0
    for sym in sintomi:
        if not isinstance(sym, dict):
            continue
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("dominio", "voce_paziente", "terminologia_clinica")
        )
        dist = _distretto_in_testo(blob)
        if not dist:
            continue
        if sym.get("offset_grezzo") is None:
            off = offset_dominio_in_grezzo(g, dist)
            if off is not None:
                sym["offset_grezzo"] = off
        if not sym.get("tempo_attestato"):
            tempo = tempo_attestato_per_dominio(g, dist)
            if tempo:
                sym["tempo_attestato"] = tempo
        annotated += 1
    # Lead = dominio con offset minimo
    lead_dist = ""
    best_off = 10**9
    for sym in sintomi:
        if not isinstance(sym, dict):
            continue
        try:
            off = int(sym.get("offset_grezzo")) if sym.get("offset_grezzo") is not None else 10**9
        except (TypeError, ValueError):
            off = 10**9
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("dominio", "voce_paziente", "terminologia_clinica")
        )
        dist = _distretto_in_testo(blob)
        if dist and off < best_off:
            best_off = off
            lead_dist = dist
    for sym in sintomi:
        if not isinstance(sym, dict):
            continue
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("dominio", "voce_paziente", "terminologia_clinica")
        )
        dist = _distretto_in_testo(blob)
        if not dist:
            continue
        if not sym.get("fase"):
            sym["fase"] = fase_per_dominio(g, dist, is_lead=(dist == lead_dist))


def enrich_sintomi_attuali_da_grezzo(
    normalized: Dict[str, Any], grezzo: str, *, min_domini: int = 2
) -> Dict[str, Any]:
    """
    Safety net: inventario deterministico da grezzo.

    Non early-return se extract ha già ≥ min_domini: se il grezzo attesta
    altri domini (masticazione/voce/…) li aggiunge (anti-shrink multi-dominio).
    Upgrade anti-stub: se ``voce_paziente`` è telegraph e l'inventario è più ricco,
    sostituisce voce/hpi (non solo aggiunge domini mancanti).
    """
    out = copy.deepcopy(normalized) if isinstance(normalized, dict) else {}
    sintomi = [s for s in (out.get("sintomi_attuali") or []) if isinstance(s, dict)]
    g = str(grezzo or "")
    if len(g.strip()) < 80:
        return out
    try:
        from core.s_clinical_inventory import (
            inventario_domini_sintomatici,
            linee_sintomi_inventario_da_grezzo,
            path_cura_lines,
            voce_sintomo_e_stub,
        )
    except Exception:
        return out

    inv_dom = inventario_domini_sintomatici(g)
    inv = linee_sintomi_inventario_da_grezzo(g)
    lines = list(inv.get("sintomi_attuali") or [])

    # Mappa inventario → distretto (linea più ricca vince)
    inv_by_dist: Dict[str, str] = {}
    for line in lines:
        dist = _distretto_in_testo(line)
        if not dist:
            continue
        prev = inv_by_dist.get(dist) or ""
        if len(line) > len(prev):
            inv_by_dist[dist] = line

    upgraded = False
    for sym in sintomi:
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("dominio", "voce_paziente", "terminologia_clinica")
        )
        dist = _distretto_in_testo(blob)
        if not dist:
            continue
        rich = inv_by_dist.get(dist) or ""
        if not rich:
            continue
        voce = str(sym.get("voce_paziente") or "").strip()
        term = str(sym.get("terminologia_clinica") or "").strip()
        try:
            from core.soap_pipeline_ec.polish_narrativa_s import (
                voce_richiede_polish_narrativo,
            )
        except Exception:
            voce_richiede_polish_narrativo = lambda _t: False  # type: ignore
        needs_upgrade = voce_sintomo_e_stub(voce) or voce_richiede_polish_narrativo(
            voce
        )
        if not needs_upgrade:
            continue
        # Dump ASR lunghi: preferisci inventario anche se più corto
        if voce_richiede_polish_narrativo(voce):
            if not rich:
                continue
        elif len(rich) <= len(voce):
            continue
        # Evita swap stub→stub quasi uguale
        if (
            not voce_richiede_polish_narrativo(voce)
            and voce_sintomo_e_stub(rich)
            and len(rich) < len(voce) + 12
        ):
            continue
        sym["voce_paziente"] = rich
        if (
            voce_sintomo_e_stub(term)
            or voce_richiede_polish_narrativo(term)
            or not term
            or term.lower() in voce.lower()
        ):
            sym["terminologia_clinica"] = rich
        old_hpi = [str(h).strip() for h in (sym.get("hpi") or []) if str(h).strip()]
        new_hpi: List[str] = [rich]
        for h in old_hpi:
            if voce_sintomo_e_stub(h) or voce_richiede_polish_narrativo(h):
                continue
            if h.lower() in rich.lower():
                continue
            new_hpi.append(h)
        sym["hpi"] = new_hpi
        upgraded = True

    # Se extract già ricco (≥min) E grezzo non ha più domini → skip add, keep upgrades
    skip_add = False
    if len(sintomi) >= min_domini and len(inv_dom) <= len(sintomi):
        seen_probe: Set[str] = set()
        for sym in sintomi:
            blob = " ".join(
                str(sym.get(k) or "")
                for k in ("dominio", "voce_paziente", "terminologia_clinica")
            )
            d = _distretto_in_testo(blob)
            if d:
                seen_probe.add(d)
        inv_cmp = set()
        for d in inv_dom:
            inv_cmp.add("masticazione" if d == "mandibolare" else d)
        if not (inv_cmp - seen_probe):
            skip_add = True

    added: List[Dict[str, Any]] = []
    if not skip_add and lines:
        seen_dist: Set[str] = set()
        for sym in sintomi:
            blob = " ".join(
                str(sym.get(k) or "")
                for k in ("dominio", "voce_paziente", "terminologia_clinica")
            )
            d = _distretto_in_testo(blob)
            if d:
                seen_dist.add(d)

        for line in lines:
            dist = _distretto_in_testo(line)
            if not dist or dist in seen_dist:
                continue
            try:
                from core.soap_pipeline_ec.text_quality import reperto_negato

                if reperto_negato(line):
                    continue
            except Exception:
                pass
            added.append(_sintomo_da_linea(line, dist=dist))
            seen_dist.add(dist)

        if added:
            out["sintomi_attuali"] = sintomi + added
            try:
                from core.soap_pipeline_ec.text_quality import seleziona_motivo_lead

                lead = seleziona_motivo_lead(out)
                if lead:
                    out["_motivo_lead"] = lead
            except Exception:
                pass

    if not out.get("percorso_cure"):
        try:
            out["percorso_cure"] = path_cura_lines(g)
        except Exception:
            pass
    # Cronologia come dato (offset/fase/tempo) — prima del narratore puro
    final_sintomi = [
        s for s in (out.get("sintomi_attuali") or []) if isinstance(s, dict)
    ]
    _attacca_cronologia_su_sintomi(final_sintomi, g)
    out["sintomi_attuali"] = final_sintomi
    out["_enrich_sintomi_grezzo"] = bool(added) or upgraded
    return out


def enrich_indicazioni_terapista_da_grezzo(
    normalized: Dict[str, Any], grezzo: str
) -> Dict[str, Any]:
    """
    Estrae indicazioni P evidence-gated dal grezzo (no LLM, corpus-general).

    Famiglie: scarico 24–48h, riprogramma fisio, Mézières/respirazione,
    onde d'urto, follow-up a settimane.
    """
    out = copy.deepcopy(normalized) if isinstance(normalized, dict) else {}
    g = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    if len(g) < 80:
        return out

    try:
        from core.plan_da_grezzo import (
            estrai_slot_plan_da_grezzo,
            indicazioni_flat_da_slot,
        )

        slots = estrai_slot_plan_da_grezzo(g)
        nuovi = indicazioni_flat_da_slot(slots)
    except Exception:
        nuovi = []

    if nuovi:
        existing = [
            re.sub(r"\s+", " ", str(x or "").strip().lower())
            for x in (out.get("indicazioni_terapista") or [])
            if str(x or "").strip()
        ]
        seen = set(existing)
        merged = list(out.get("indicazioni_terapista") or [])
        for line in nuovi:
            k = line.lower()[:160]
            if k in seen or any(k[:40] in x or x[:40] in k for x in seen):
                continue
            seen.add(k)
            merged.append(line)
        out["indicazioni_terapista"] = merged
        out["_enrich_indicazioni_grezzo"] = True
    return out


def refine_step1_normalized_from_grezzo(
    normalized: Dict[str, Any],
    grezzo: str,
) -> Dict[str, Any]:
    """
    Post-process Step1 EC in-place (copia) usando il grezzo come ground truth
    per lateralità e eventi bilaterali.
    """
    if not isinstance(normalized, dict):
        return {}
    out = copy.deepcopy(normalized)
    g = str(grezzo or "").strip()
    if not g:
        return out

    _filtra_speaker_terapista(out)
    _completa_terminologia(out)
    _arricchisci_timeline_bilaterale(out, g)
    _split_sintomi_anca_bilaterale(out, g)
    out = enrich_sintomi_attuali_da_grezzo(out, g)
    try:
        from core.soap_pipeline_ec.polish_narrativa_s import (
            polish_sintomi_normalized_da_grezzo,
        )

        out = polish_sintomi_normalized_da_grezzo(out, g)
    except Exception:
        pass
    # Lateralità dopo polish (voce già isolata: no lato da mash piede→lombare)
    _applica_lateralita_sintomi(out, g)
    out = enrich_reperti_esame_da_grezzo(out, g)
    out = enrich_indicazioni_terapista_da_grezzo(out, g)
    out["_testo_colloquio_grezzo"] = g

    # Propaga lato su terminologia timeline se assente nel testo
    for item in out.get("timeline_anamnesi") or []:
        if not isinstance(item, dict):
            continue
        lat = _norm_lato(str(item.get("lato") or ""))
        term = str(item.get("terminologia_clinica") or "").strip()
        if lat and lat not in term.lower() and lat != "bilaterale":
            item["terminologia_clinica"] = f"{term} ({lat})".strip(" ()") if term else lat

    out["_step1_refine_grezzo"] = True
    return out
