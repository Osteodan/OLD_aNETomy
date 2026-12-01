# -*- coding: utf-8 -*-
"""
Step 4 — Scheda Smart (riassunto clinico operativo).

Non sostituisce Step 3 (codifica ICD/OSIICS). Compone una vista rapida da SOAP
già completa: quadro clinico, flag, interpretazione, piano.

Con sedute precedenti: resoconto evolutivo (aggiornato, senza ripetere
quanto già consolidato; mantiene solo le tracce salienti ancora rilevanti).

Persistenza: soap['_smart_scheda'].
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence

from application.smart.quadro_operativo import _as_dict, _first_text, _norm_soap
from application.smart.scrub_report_prose import scrub_smart_prose
from application.smart.smart_report_fields import (
    extract_ipotesi_lines,
    extract_plan_smart_fields,
    extract_red_flags_list,
    extract_subjective_smart_fields,
    extract_yellow_flags,
    format_red_flag_line,
)

SMART_SCHEDA_KEY = "_smart_scheda"
SMART_SCHEDA_VERSION = 13  # filo rosso andamento sintomatico
PRIOR_SEDUTE_STEP4_MAX = 5


def _clip(text: str, *, max_len: int = 900) -> str:
    t = scrub_smart_prose(str(text or "").strip())
    if len(t) <= max_len:
        return t
    cut = t[: max_len - 1]
    # non spezzare a metà parola
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


_PIANO_BUCKET_LABELS = (
    ("In seduta", "p_in_seduta", ("in_seduta", "in seduta")),
    ("Percorso", "p_percorso", ("percorso",)),
    ("Casa", "p_casa", ("casa", "esercizi", "autocura")),
    ("Consigli", "p_consigli", ("consigli",)),
    ("Accertamenti", "p_accertamenti", ("accertamenti",)),
    ("Follow-up", "p_followup", ("followup", "follow-up", "follow_up", "p_followup")),
)


def _piano_lines_from_bucket(val: Any) -> List[str]:
    if val is None or val == "":
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [ln.strip() for ln in val.replace("\r\n", "\n").split("\n") if ln.strip()]
    return [str(val).strip()] if str(val).strip() else []


def format_scheda_piano_text(val: Any, *, max_len: int = 700) -> str:
    """
    Piano scheda → testo multilinea etichettato.
    Accetta stringa, list, dict (p_in_seduta / …) o repr Python/JSON di dict.
    """
    if val is None or val == "":
        return ""
    raw: Any = val
    if isinstance(raw, str):
        s = scrub_smart_prose(raw.strip())
        if not s:
            return ""
        looks_struct = s.startswith("{") and (
            "p_in_seduta" in s or "'p_" in s or '"p_' in s or "p_percorso" in s
        )
        if looks_struct:
            parsed = None
            try:
                import json

                parsed = json.loads(s)
            except Exception:
                parsed = None
            if parsed is None:
                try:
                    import ast

                    parsed = ast.literal_eval(s)
                except Exception:
                    parsed = None
            if isinstance(parsed, (dict, list)):
                raw = parsed
            else:
                return _clip(s, max_len=max_len)
        else:
            return _clip(s, max_len=max_len)

    if isinstance(raw, list):
        lines = [str(x).strip() for x in raw if str(x).strip()]
        return _clip("\n".join(lines), max_len=max_len)

    if isinstance(raw, dict):
        parts: List[str] = []
        used_keys: set = set()
        for label, canon, alts in _PIANO_BUCKET_LABELS:
            bucket = None
            for k in (canon, *alts):
                if k in raw:
                    bucket = raw.get(k)
                    used_keys.add(k)
                    break
            if bucket is None:
                for rk, rv in raw.items():
                    rk_s = str(rk or "").strip().lower()
                    if rk_s == canon or rk_s in alts or rk_s.replace(" ", "_") == canon:
                        bucket = rv
                        used_keys.add(rk)
                        break
            lines = _piano_lines_from_bucket(bucket)
            if not lines:
                continue
            short = "; ".join(lines[:4])
            parts.append(f"{label}: {short}")
        for rk, rv in raw.items():
            if rk in used_keys:
                continue
            lines = _piano_lines_from_bucket(rv)
            if not lines:
                continue
            lab = str(rk or "").strip()
            if lab.startswith("p_"):
                lab = lab[2:].replace("_", " ").strip().capitalize() or lab
            parts.append(f"{lab}: " + "; ".join(lines[:3]))
        return _clip("\n".join(parts), max_len=max_len)

    return _clip(str(raw), max_len=max_len)


def _join_nonempty(parts: List[str], sep: str = " ") -> str:
    return sep.join(p for p in parts if p and str(p).strip())


def _norm_fp(text: str) -> str:
    import re
    import unicodedata

    s = unicodedata.normalize("NFKD", str(text or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _is_near_same(a: str, b: str, *, min_overlap: float = 0.55) -> bool:
    """True se i due testi sono sostanzialmente lo stesso contenuto."""
    fa, fb = _norm_fp(a), _norm_fp(b)
    if not fa or not fb:
        return False
    if fa == fb:
        return True
    if fa in fb or fb in fa:
        shorter, longer = (fa, fb) if len(fa) <= len(fb) else (fb, fa)
        if len(shorter) >= 28 and len(shorter) / max(len(longer), 1) >= 0.45:
            return True
    ta, tb = set(fa.split()), set(fb.split())
    if len(ta) < 6 or len(tb) < 6:
        return fa[:100] == fb[:100]
    inter = len(ta & tb)
    return inter / max(min(len(ta), len(tb)), 1) >= min_overlap


def _split_sentences(text: str) -> List[str]:
    import re

    raw = scrub_smart_prose(str(text or "").strip())
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?…])\s+", raw)
    return [p.strip() for p in parts if p.strip()]


_RX_PATIENT_VOICE = (
    r"(?i)\b(?:"
    r"lament[ao]|riferisc[e]|descrive|racconta|nota\s+che|ha\s+notato|"
    r"il\s+paziente|la\s+paziente|non\s+riesce|ha\s+iniziato|"
    r"accompagnat[ao]|disturba(?:no)?\s+il\s+sonno|nell['\u2019]?ultimo"
    r")\b"
)


def _looks_like_patient_report(sentence: str) -> bool:
    import re

    return bool(re.search(_RX_PATIENT_VOICE, sentence or ""))


def _looks_like_interpretation(sentence: str) -> bool:
    import re

    return bool(
        re.search(
            r"(?i)\b(?:"
            r"ipotesi|compatibile|suggerisc|indicativ|verosimil|"
            r"quadro\s+funzionale|deficit|pattern|in\s+fase|"
            r"sovraccarico|disfunzion|valutazion|interpret|"
            r"ragionamento|priorit[aà]|focus\s+clinico|working\s+diagnosis"
            r")\b",
            sentence or "",
        )
    )


def _compress_sintomi(sintomi: str, *, max_chars: int = 280, max_sent: int = 2) -> str:
    """Quadro: pochi fatti, non il racconto intero."""
    sents = _split_sentences(sintomi)
    if not sents:
        return _clip(sintomi, max_len=max_chars)
    keep: List[str] = []
    total = 0
    for s in sents[:max_sent]:
        if total + len(s) > max_chars and keep:
            break
        keep.append(s)
        total += len(s)
    return _clip(" ".join(keep), max_len=max_chars)


def _filter_interpretive_prose(text: str, *, quadro_clinico: str) -> str:
    """Tieni solo frasi di lettura A; scarta voce paziente e overlap con quadro."""
    kept: List[str] = []
    for sent in _split_sentences(text):
        if len(sent) < 20:
            continue
        if _is_near_same(sent, quadro_clinico, min_overlap=0.48):
            continue
        if _looks_like_patient_report(sent) and not _looks_like_interpretation(sent):
            continue
        # se overlap alto sui token del quadro → skip
        if _is_near_same(sent, quadro_clinico, min_overlap=0.40):
            continue
        kept.append(sent)
    return " ".join(kept).strip()


def _extract_interpretazione_a(
    ass: Mapping[str, Any],
    *,
    quadro_clinico: str,
    data_colloquio: Any = None,
) -> str:
    """
    Interpretazione = ipotesi + eventuale prosa A filtrata.
    Mai il racconto sintomi (anche se salvato in sintesi_clinica).
    """
    from application.smart.compose_sintesi_da_soap import (
        ripara_sintassi_sintesi_smart,
        strip_meta_lettura_clinica,
    )

    bits: List[str] = []

    # 1) Ipotesi prima — nucleo della lettura rapida
    ipotesi = extract_ipotesi_lines(ass, limit=4)
    if ipotesi:
        bits.append("Ipotesi: " + "; ".join(ipotesi))

    vi = _as_dict(ass.get("valutazione_interpretativa"))
    extras: List[str] = []

    # 2) Blocchi VI esplicitamente interpretativi
    blocchi = vi.get("sintesi_blocchi")
    if isinstance(blocchi, list):
        for b in blocchi:
            if not isinstance(b, Mapping):
                continue
            tit = str(b.get("titolo") or "").strip().lower()
            txt = str(b.get("testo") or "").strip()
            if not txt:
                continue
            if any(
                x in tit
                for x in ("contesto", "quadro clinico", "inquadramento", "sintom")
            ):
                continue
            if any(
                x in tit for x in ("lettura", "interpret", "ipotesi", "ragion", "valutaz")
            ):
                filtered = _filter_interpretive_prose(txt, quadro_clinico=quadro_clinico)
                if filtered:
                    extras.append(filtered)

    # 3) Prosa A: solo frasi interpretative residue (non voce paziente)
    for raw in (
        ass.get("ragionamento_clinico"),
        vi.get("sintesi_interpretativa"),
        ass.get("valutazione"),
        ass.get("sintesi_clinica"),
    ):
        t = ripara_sintassi_sintesi_smart(
            strip_meta_lettura_clinica(scrub_smart_prose(str(raw or "").strip()))
        )
        if not t:
            continue
        filtered = _filter_interpretive_prose(t, quadro_clinico=quadro_clinico)
        if filtered and not _is_near_same(filtered, quadro_clinico, min_overlap=0.45):
            # evita duplicare ciò che è già nelle ipotesi
            if ipotesi and _is_near_same(filtered, "; ".join(ipotesi), min_overlap=0.7):
                continue
            extras.append(filtered)

    # dedupe extras
    seen = set()
    for ex in extras:
        fp = _norm_fp(ex)[:160]
        if not fp or fp in seen:
            continue
        if any(_is_near_same(ex, prev, min_overlap=0.65) for prev in bits):
            continue
        seen.add(fp)
        bits.append(ex)
        if len(bits) >= 3:  # ipotesi + max 2 pezzi prosa
            break

    return _clip("\n".join(bits), max_len=520)


def _rf_fingerprint(entries: List[Mapping[str, Any]]) -> List[str]:
    fps: List[str] = []
    for e in entries:
        cat = str(e.get("categoria") or "").strip().lower()
        kw = str(e.get("keyword") or "").strip().lower()
        st = str(e.get("stato_suggerimento") or "").strip().lower()
        if cat or kw:
            fps.append(f"{cat}|{kw}|{st}")
    return sorted(fps)


_RX_REMOTO = (
    r"(?i)\b(?:"
    r"anni\s+fa|da\s+giovan|in\s+giovent|da\s+bambin|da\s+ragazz|"
    r"minorenne|pregress|remoto|remota|storic|in\s+passato|"
    r"tempo\s+fa|molti\s+anni|decenni|all['\u2019]?epoca"
    r")\b"
)
_RX_RECENTE = (
    r"(?i)\b(?:"
    r"ieri|oggi|questa\s+settimana|ultime?\s+(?:ore|giorni|settimane)|"
    r"recente|acut[oa]|improvvis|da\s+pochi|poco\s+fa|"
    r"insorto\s+da|da\s+\d+\s+(?:giorni|settimane)"
    r")\b"
)
_RX_LOC = r"(?i)\b(?:pers[oa]\s+conoscenza|commozione|knock[\s-]?out|svenut)\b"
_RX_SISTEMICI = r"(?i)\b(?:febbre|brividi|astenia|malessere\s+generale|pus|secrezion)\b"
_RX_ISCHEMIA = (
    r"(?i)\b(?:"
    r"dolore\s+a\s+riposo|fredd[oa]|cianosi|polsi\s+assenti|"
    r"claudicatio|gangrena|necros"
    r")\b"
)


def _rf_clinical_bag(
    *,
    motivo: str = "",
    sintomi: str = "",
    remota: str = "",
    contesto_testo: str = "",
) -> Dict[str, str]:
    return {
        "motivo": scrub_smart_prose(motivo or ""),
        "sintomi": scrub_smart_prose(sintomi or ""),
        "remota": scrub_smart_prose(remota or ""),
        "all": scrub_smart_prose(
            "\n".join(
                [
                    motivo or "",
                    sintomi or "",
                    remota or "",
                    contesto_testo or "",
                ]
            )
        ),
    }


def _kw_in(text: str, kws: List[str]) -> List[str]:
    low = (text or "").lower()
    hit = []
    for kw in kws:
        k = str(kw or "").strip().lower()
        if k and k in low:
            hit.append(kw)
    return hit


def _positive_match(pattern: str, text: str) -> bool:
    """Match regex evitando negazioni locali (senza febbre, non recente…)."""
    import re

    src = text or ""
    for m in re.finditer(pattern, src):
        before = src[max(0, m.start() - 28) : m.start()].lower()
        if any(
            n in before
            for n in (
                "senza ",
                "non ",
                "no ",
                "assenza ",
                "assente ",
                "nega ",
                "negato ",
                "negata ",
                "mai ",
            )
        ):
            continue
        return True
    return False


def _precise_rf_indication(
    cat: str,
    kws: List[str],
    bag: Mapping[str, str],
    *,
    grav_alta: bool = False,
) -> tuple[str, str]:
    """
    Ritorna (tag_corto, azione_chiara) — azione in italiano leggibile in seduta.
    """
    cat = (cat or "generico").lower()
    motivo = bag.get("motivo") or ""
    sintomi = bag.get("sintomi") or ""
    remota = bag.get("remota") or ""
    all_t = bag.get("all") or ""
    in_rem = _kw_in(remota, kws)
    in_att = _kw_in(f"{motivo}\n{sintomi}", kws)
    remoto_cue = _positive_match(_RX_REMOTO, remota) or (
        bool(in_rem) and not bool(in_att)
    )
    recente_cue = _positive_match(_RX_RECENTE, f"{motivo}\n{sintomi}") and (
        bool(in_att) or _positive_match(_RX_RECENTE, " ".join(kws))
    )
    if in_rem and not in_att:
        remoto_cue = True
        recente_cue = False
    sig = ", ".join(kws[:3]) if kws else ""

    if cat == "traumatico":
        loc = _positive_match(_RX_LOC, all_t)
        if remoto_cue and not recente_cue:
            tag = f"remoto ({sig})" if sig else "remoto"
            if loc:
                tag += " · LOC"
            act = (
                "Segna in Obiettivo eventuali sequele residue; evita manovre aggressive "
                "su distretti già traumatizzati."
            )
        elif recente_cue:
            tag = f"recente ({sig})" if sig else "recente"
            act = (
                "Prima di trattare: escludi frattura o deficit neurologico; "
                "se resta dubbio, invia a valutazione medica."
            )
        else:
            tag = f"da datare ({sig})" if sig else "da datare"
            act = (
                "Chiedi se l’evento è remoto o legato al motivo attuale; "
                "poi annota le sequele oppure fai screening di sicurezza."
            )
        if grav_alta:
            act = "Priorità alta. " + act
        return tag, act

    if cat == "infettivo":
        sist = _positive_match(_RX_SISTEMICI, all_t)
        if "rossore" in " ".join(kws).lower() and not sist:
            return (
                "rossore · no sistemici",
                "Ispeziona la cute sul focus doloroso; sospendi se calore, tumefazione o febbre.",
            )
        if sist:
            return (
                f"possibile flogosi ({sig})",
                "Non applicare tecniche sull’area; verifica febbre e stato generale; se presenti, invio oggi.",
            )
        return (
            f"({sig})" if sig else "flogosi?",
            "Controlla calore, tumefazione e febbre in sede; poi decidi se procedere o inviare.",
        )

    if cat == "vascolare":
        isch = _positive_match(_RX_ISCHEMIA, all_t)
        if "ulcere" in " ".join(kws).lower() or "ulcera" in " ".join(kws).lower():
            if isch:
                return (
                    "ulcere · rischio ischemico",
                    "Valuta polsi e colore; non trattare sulla lesione; invio prioritario se sospetto ischemico.",
                )
            return (
                "ulcere",
                "Ispeziona sede e polsi; non trattare sulla lesione; invia se aperte o dubbie.",
            )
        if isch:
            return (
                f"sofferenza periferica ({sig})",
                "Controlla polsi, colore e temperatura; se alterati, interrompi e invia.",
            )
        return (
            f"({sig})" if sig else "vascolare",
            "Escludi urgenza (riposo, freddo, polsi alterati); poi annota o invia secondo rischio.",
        )

    if cat == "neurologico":
        return (
            f"({sig})" if sig else "neuro",
            "Verifica deficit, disturbi sfinterici o progressione; se presenti, interrompi le manovre e invia.",
        )

    if cat == "oncologico":
        return (
            f"({sig})" if sig else "onco",
            "Distingui follow-up noto da quadro nuovo; se nuovo o dubbio, proponi accertamenti.",
        )

    if cat == "cardiaco":
        return (
            f"({sig})" if sig else "cardio",
            "Se dolore toracico, dispnea o sincope sono attivi: interrompi e invia in urgenza.",
        )

    if cat == "viscerale":
        return (
            f"({sig})" if sig else "viscerale",
            "Se il dolore non sembra muscoloscheletrico, approfondisci o invia: non limitarti al trattamento locale.",
        )

    return (
        f"({sig})" if sig else "segnale",
        "Collega il segnale al motivo di consulto; annota o approfondisci prima di tecniche a rischio.",
    )


def condense_red_flag_lines_for_scheda(
    entries: List[Mapping[str, Any]],
    *,
    contesto_testo: str = "",
    motivo: str = "",
    sintomi: str = "",
    remota: str = "",
) -> List[str]:
    """Una riga per categoria; include sempre «Azione: …» (cartella Smart ridotta)."""
    items = condense_red_flag_items_for_scheda(
        entries,
        contesto_testo=contesto_testo,
        motivo=motivo,
        sintomi=sintomi,
        remota=remota,
    )
    out: List[str] = []
    for it in items:
        sig = str(it.get("segnale") or "").strip()
        act = str(it.get("azione") or "").strip()
        if not sig:
            continue
        if act:
            out.append(f"{sig} — Azione: {act}")
        else:
            out.append(sig)
    return out


def condense_red_flag_items_for_scheda(
    entries: List[Mapping[str, Any]],
    *,
    contesto_testo: str = "",
    motivo: str = "",
    sintomi: str = "",
    remota: str = "",
) -> List[Dict[str, str]]:
    """Lista strutturata {segnale, azione} per la cartella Smart ridotta."""
    if not entries:
        return []
    bag = _rf_clinical_bag(
        motivo=motivo,
        sintomi=sintomi,
        remota=remota,
        contesto_testo=contesto_testo,
    )
    by_cat: Dict[str, List[Mapping[str, Any]]] = {}
    for e in entries:
        cat = str(e.get("categoria") or "generico").strip().lower() or "generico"
        by_cat.setdefault(cat, []).append(e)

    items: List[Dict[str, str]] = []
    for cat, group in by_cat.items():
        kws: List[str] = []
        stati = set()
        grav_alta = False
        for e in group:
            kw = str(e.get("keyword") or "").strip()
            if kw and kw.lower() not in {x.lower() for x in kws}:
                kws.append(kw)
            stati.add(str(e.get("stato_suggerimento") or "in_attesa"))
            if _rf_norm_grav_safe(e.get("gravita")) == "alta":
                grav_alta = True
        mark = "?"
        if stati == {"approvato"}:
            mark = "✓"
        elif "rifiutato" in stati and "approvato" not in stati and "in_attesa" not in stati:
            mark = "✗"
        label = cat.capitalize()
        if grav_alta:
            label += "!"
        tag, act = _precise_rf_indication(cat, kws, bag, grav_alta=grav_alta)
        for e in group:
            stored = str(e.get("azione_raccomandata") or "").strip()
            if stored:
                act = stored
                break
        # Se manca azione sul record, usa default clinico esteso (allineato a SOAP)
        if not act:
            try:
                from core.red_flags_soap_text import _default_azione

                act = _default_azione(cat)
            except Exception:
                act = "Verifica pertinenza e documenta in O/A."
        act = _clarify_rf_azione(act, cat=cat)
        segnale = f"{mark} {label} · {tag}"
        items.append({"segnale": segnale, "azione": act})
        if len(items) >= 4:
            break
    return items


def _clarify_rf_azione(act: str, *, cat: str = "") -> str:
    """Sostituisce stenografia legacy con frase italiana chiara."""
    raw = str(act or "").strip()
    if not raw:
        return raw
    # normalizza frecce / spazi
    norm = (
        raw.replace("→", "->")
        .replace("—", "-")
        .replace("–", "-")
    )
    low = " ".join(norm.lower().split())
    legacy_map = {
        "annota · sequele in o · no manovre aggressive": (
            "Segna in Obiettivo eventuali sequele residue; evita manovre aggressive "
            "su distretti già traumatizzati."
        ),
        "se pattern non-msk -> approfondisci/invia, non solo locale": (
            "Se il dolore non sembra muscoloscheletrico, approfondisci o invia: "
            "non limitarti al trattamento locale."
        ),
        "se pattern non-msk approfondisci/invia, non solo locale": (
            "Se il dolore non sembra muscoloscheletrico, approfondisci o invia: "
            "non limitarti al trattamento locale."
        ),
        "screening frattura/neuro · se dubbio invio prima di trattare": (
            "Prima di trattare: escludi frattura o deficit neurologico; "
            "se resta dubbio, invia a valutazione medica."
        ),
        "ispeziona cute sul focus · stop se caldo/tumefatto/febbre": (
            "Ispeziona la cute sul focus doloroso; sospendi se calore, tumefazione o febbre."
        ),
        "ispeziona cute sul focus · stop se caldo/febbre": (
            "Ispeziona la cute sul focus doloroso; sospendi se calore, tumefazione o febbre."
        ),
    }
    if low in legacy_map:
        return legacy_map[low]
    for k, v in legacy_map.items():
        if k in low:
            return v
    if _looks_like_legacy_rf_azione(raw):
        try:
            from core.red_flags_soap_text import _default_azione

            return _default_azione(cat) or raw
        except Exception:
            return raw
    return raw


def _rf_norm_grav_safe(raw: Any) -> str:
    g = str(raw or "media").strip().lower()
    return g if g in ("bassa", "media", "alta") else "media"


def _sanitize_scheda_rf_lines(lines: List[str]) -> List[str]:
    """Scarta citazioni/colloquio ASR; tiene prosa clinica + azione chairside."""
    out: List[str] = []
    for ln in lines:
        s = scrub_smart_prose(str(ln or "").strip())
        if not s:
            continue
        low = s.lower()
        # Dump ASR / citazioni: scarta
        if "«" in s or "»" in s or "[[" in s:
            continue
        if any(x in low for x in ("[paziente]", "terapista]", "mia facciata")):
            continue
        if s.count("…") >= 2:
            continue
        # Formato chairside valido: segnale — Azione: …
        if "azione:" in low or (" · " in s and "—" in s):
            out.append(s[:480])
            continue
        # Altre righe corte senza rumore
        if len(s) <= 220:
            out.append(s[:480])
    return out[:4]


def _rf_lines_missing_azione(lines: Any) -> bool:
    """True se le righe RF ridotte non espongono ancora un'azione esplicita."""
    if not isinstance(lines, (list, tuple)) or not lines:
        return True
    for ln in lines:
        if "azione:" not in str(ln or "").lower():
            return True
    return False


def _looks_like_legacy_rf_azione(text: Any) -> bool:
    """True se l'azione è ancora in stenografia (O / non-MSK / puntini medi)."""
    s = str(text or "").lower()
    if not s.strip():
        return False
    markers = (
        "non-msk",
        "annota · sequele in o",
        "sequele in o ·",
        "no manovre aggressive",
        "pattern non-msk",
        "approfondisci/invia",
        "stop + invio",
        "1 domanda:",
        "screening frattura/neuro",
    )
    if any(m in s for m in markers):
        return True
    # telegraphic: many middots, very short tokens
    if s.count(" · ") >= 2 and len(s) < 70:
        return True
    return False


def _scheda_rf_needs_azione_refresh(scheda: Any) -> bool:
    if not isinstance(scheda, dict):
        return True
    if _rf_lines_missing_azione(scheda.get("red_flags")):
        return True
    items = scheda.get("red_flags_items") or []
    if isinstance(items, list) and items:
        for it in items:
            if isinstance(it, dict) and _looks_like_legacy_rf_azione(it.get("azione")):
                return True
            if isinstance(it, dict) and not str(it.get("azione") or "").strip():
                return True
    for ln in scheda.get("red_flags") or []:
        if _looks_like_legacy_rf_azione(ln):
            return True
    return False


def _looks_like_generic_rf_template(lines: Any) -> bool:
    """True se RF troppo lunghi/boilerplate (non usable chairside)."""
    if not isinstance(lines, (list, tuple)) or not lines:
        return False
    markers = (
        "chiarire se eventi remoti o recenti e il nesso col motivo attuale",
        "verificare segni sistemici/locali attuali",
        "escludere urgenza vascolare; se dubbio",
        "contestualizzare rispetto al motivo di consulto; decidere se",
        "anamnesi traumatica remota",
        "segnalato rossore senza chiari segni",
        "segnalate ulcere/lesioni cutanee",
        "indicazione: annotare in cartella",
        "indicazione: ispezionare sede",
    )
    hits = 0
    for ln in lines:
        s = str(ln or "")
        low = s.lower()
        if len(s) > 160:
            hits += 1
        if "indicazione:" in low and len(s) > 120:
            hits += 1
        if any(m in low for m in markers):
            hits += 1
    return hits >= max(1, (len(lines) + 1) // 2)

def build_smart_scheda(soap: Any, *, data_colloquio: Any = None) -> Dict[str, Any]:
    """
    Costruisce la scheda operativa Smart da SOAP (deterministico, senza LLM).
    Quadro = fatti S compressi; Interpretazione = ipotesi / lettura A (no sintomi).
    """
    data = _norm_soap(soap)
    sub_f = extract_subjective_smart_fields(data)
    ass = _as_dict(data.get("assessment"))
    plan = _as_dict(data.get("plan"))

    motivo = (sub_f.get("s_motivo") or "").strip()
    sintomi = (sub_f.get("s_sintomi") or "").strip()
    lat = (sub_f.get("s_lateralita") or "").strip()
    remota = (sub_f.get("s_remota") or "").strip()

    # Evita doppio: se motivo ≈ inizio sintomi, tieni solo sintomi compressi
    clinico_bits: List[str] = []
    if motivo and not (sintomi and _is_near_same(motivo, sintomi[: max(80, len(motivo) + 20)], min_overlap=0.6)):
        clinico_bits.append(_clip(motivo if motivo.endswith(".") else motivo + ".", max_len=160))
    if lat:
        clinico_bits.append(f"Lateralità: {lat}.")
    if sintomi:
        clinico_bits.append(_compress_sintomi(sintomi, max_chars=300, max_sent=2))
    if remota:
        rem_lines = [
            ln.strip(" -–—•*")
            for ln in remota.replace("\r\n", "\n").split("\n")
            if ln.strip()
        ][:3]
        if rem_lines:
            clinico_bits.append("Remota: " + "; ".join(rem_lines) + ".")
    if not clinico_bits:
        fallback = _first_text(
            _as_dict(data.get("subjective")).get("descrizione_sintomi"),
            _as_dict(data.get("subjective")).get("motivo_consulto"),
            max_len=300,
            data_colloquio=data_colloquio,
        )
        if fallback:
            clinico_bits.append(_compress_sintomi(fallback, max_chars=300, max_sent=2))

    quadro_clinico = _clip(_join_nonempty(clinico_bits, " "), max_len=520)

    from application.smart.smart_report_fields import soap_text_for_red_flag_context

    rf_ctx = soap_text_for_red_flag_context(data)
    rf = extract_red_flags_list(data, include_rifiutati=False)
    red_items = condense_red_flag_items_for_scheda(
        rf,
        contesto_testo=rf_ctx,
        motivo=motivo,
        sintomi=sintomi,
        remota=remota,
    )
    red_lines = [
        (
            f"{it['segnale']} — Azione: {it['azione']}"
            if it.get("azione")
            else str(it.get("segnale") or "")
        )
        for it in red_items
        if it.get("segnale")
    ]

    yf = extract_yellow_flags(data)
    yellow_lines: List[str] = []
    if yf.get("attivo") or yf.get("motivi"):
        if yf.get("livello"):
            yellow_lines.append(f"Livello: {yf['livello']}")
        for m in (yf.get("motivi") or [])[:4]:
            yellow_lines.append(str(m))
        if yf.get("nota") and yf["nota"] not in yellow_lines:
            yellow_lines.append(yf["nota"])

    interpretazione = _extract_interpretazione_a(
        ass, quadro_clinico=quadro_clinico, data_colloquio=data_colloquio
    )

    _tx = ""
    if isinstance(data, dict):
        _tx = str(
            data.get("_trascrizione_riferimento")
            or data.get("_testo_colloquio_grezzo")
            or data.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    plan_f = extract_plan_smart_fields(plan, trascrizione=_tx)
    try:
        from application.smart.smart_report_fields import (
            format_piano_labeled_from_plan_fields,
        )

        piano = format_piano_labeled_from_plan_fields(plan_f, max_len=8000)
    except Exception:
        piano_parts: List[str] = []
        for label, key in (
            ("In seduta", "p_in_seduta"),
            ("Percorso", "p_percorso"),
            ("Casa", "p_casa"),
            ("Consigli", "p_consigli"),
            ("Accertamenti", "p_accertamenti"),
            ("Follow-up", "p_followup"),
        ):
            lines = plan_f.get(key) or []
            if not lines:
                continue
            short = "; ".join(str(x) for x in lines[:12])
            piano_parts.append(f"{label}: {short}")
        # No ellissi mid-clinica sul piano terapista.
        piano = "\n".join(piano_parts).strip()

    has_content = bool(
        quadro_clinico or red_lines or yellow_lines or interpretazione or piano
    )
    snap = build_sintomi_snapshot_for_step4(data, data_colloquio=data_colloquio)
    andamento = build_andamento_sintomi_deterministic(snap, None)
    has_content = bool(has_content or andamento)
    return {
        "version": SMART_SCHEDA_VERSION,
        "step": "step4_scheda_smart",
        "quadro_clinico": quadro_clinico,
        "red_flags": red_lines,
        "red_flags_items": red_items,
        "yellow_flags": yellow_lines,
        "interpretazione": interpretazione or "",
        "andamento_sintomi": andamento,
        "piano": piano,
        "has_content": has_content,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "deterministic",
        "red_flags_fp": _rf_fingerprint(rf),
        "percorso_n_prior": 0,
    }


def build_soap_digest_for_step4(soap: Any, *, data_colloquio: Any = None) -> Dict[str, Any]:
    """Estratto compatto SOAP per il prompt Step 4 (niente dump intero)."""
    data = _norm_soap(soap)
    sub_f = extract_subjective_smart_fields(data)
    ass = _as_dict(data.get("assessment"))
    obj = _as_dict(data.get("objective"))
    plan = _as_dict(data.get("plan"))
    _tx = ""
    if isinstance(data, dict):
        _tx = str(
            data.get("_trascrizione_riferimento")
            or data.get("_testo_colloquio_grezzo")
            or data.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    plan_f = extract_plan_smart_fields(plan, trascrizione=_tx)
    rf = extract_red_flags_list(data, include_rifiutati=True)
    yf = extract_yellow_flags(data)
    from application.smart.smart_report_fields import (
        extract_limitazioni_o,
        extract_reperti_o,
    )

    snap = build_sintomi_snapshot_for_step4(data, data_colloquio=data_colloquio)
    return {
        "motivo": sub_f.get("s_motivo") or "",
        "sintomi": _clip(sub_f.get("s_sintomi") or "", max_len=900),
        "sintomi_snapshot": snap,
        "lateralita": sub_f.get("s_lateralita") or "",
        "remota": _clip(sub_f.get("s_remota") or "", max_len=500),
        "limitazioni_o": extract_limitazioni_o(obj, limit=6),
        "reperti_o": extract_reperti_o(obj, limit=6),
        "sintesi_a": _clip(str(ass.get("sintesi_clinica") or ""), max_len=700),
        "ipotesi": extract_ipotesi_lines(ass, limit=6),
        # Solo metadati clinici: niente citazioni/ASR (l'LLM interpreta, non riporta).
        "red_flags_segnali": [
            {
                "categoria": e.get("categoria"),
                "keyword": e.get("keyword"),
                "stato": e.get("stato_suggerimento"),
                "gravita": e.get("gravita"),
            }
            for e in rf[:10]
        ],
        "yellow": yf,
        "piano": {k: (plan_f.get(k) or [])[:4] for k in plan_f},
        "data_colloquio": str(data_colloquio or "").strip()[:16] or None,
    }


def build_sintomi_snapshot_for_step4(
    soap: Any, *, data_colloquio: Any = None
) -> Dict[str, Any]:
    """
    Istantanea sintomatica per il filo rosso: principali, correlati, evoluzione S, VAS.

    Se ``data_colloquio`` è nota, ancora «N giorni fa» → mese/anno della seduta fonte
    così lo Step4 non riusa orologi relativi fluttuanti sul quadro corrente.
    """
    data = _norm_soap(soap)
    sub = _as_dict(data.get("subjective"))
    ass = _as_dict(data.get("assessment"))
    sub_f = extract_subjective_smart_fields(data)
    try:
        from core.relative_time_anchor import reanchor_or_strip_for_cross_seduta

        for k in ("s_motivo", "s_sintomi"):
            if sub_f.get(k):
                sub_f[k] = reanchor_or_strip_for_cross_seduta(
                    str(sub_f[k]), source_data_colloquio=data_colloquio
                )
    except Exception:
        pass
    sintomi_full = (sub_f.get("s_sintomi") or "").strip()
    principali = _compress_sintomi(sintomi_full, max_chars=220, max_sent=2)

    correlati = ""
    for key in (
        "sintomi_correlati",
        "sintomi_associati",
        "sintomi_secondari",
        "altro_sintomi",
    ):
        v = str(sub.get(key) or "").strip()
        if v:
            correlati = _compress_sintomi(v, max_chars=160, max_sent=2)
            break
    if not correlati and sintomi_full:
        # seconda metà / frasi successive = spesso correlati nel racconto
        sents = _split_sentences(sintomi_full)
        if len(sents) >= 3:
            correlati = _compress_sintomi(
                " ".join(sents[2:4]), max_chars=160, max_sent=2
            )

    evoluzione = str(sub.get("evoluzione") or "").strip()
    if not evoluzione:
        try:
            from core.storia_clinica_ui import split_storia_clinica_per_ui

            split = split_storia_clinica_per_ui(
                str(sub.get("storia_clinica") or ""),
                subjective=sub,
            )
            evoluzione = str(split.get("evoluzione") or "").strip()
        except Exception:
            evoluzione = ""
    evoluzione = _clip(scrub_smart_prose(evoluzione), max_len=220)
    try:
        from core.relative_time_anchor import reanchor_or_strip_for_cross_seduta

        evoluzione = reanchor_or_strip_for_cross_seduta(
            evoluzione, source_data_colloquio=data_colloquio
        )
        if correlati:
            correlati = reanchor_or_strip_for_cross_seduta(
                correlati, source_data_colloquio=data_colloquio
            )
    except Exception:
        pass

    # Hint da A: evoluzione / delta se presenti
    evo_a = _clip(
        scrub_smart_prose(
            str(
                ass.get("evoluzione_sintomi")
                or ass.get("andamento_sintomi")
                or ass.get("delta_clinico")
                or ""
            )
        ),
        max_len=180,
    )
    try:
        from core.relative_time_anchor import reanchor_or_strip_for_cross_seduta

        evo_a = reanchor_or_strip_for_cross_seduta(
            evo_a, source_data_colloquio=data_colloquio
        )
    except Exception:
        pass

    vas = None
    for src in (
        ass.get("vas_medio"),
        ass.get("vas"),
        _as_dict(ass.get("metriche_codici")).get("vas_medio_solo_attuali"),
    ):
        if src is None or src == "":
            continue
        try:
            if isinstance(src, dict):
                src = src.get("score_totale") or src.get("value")
            vas = round(float(src), 1)
            break
        except (TypeError, ValueError):
            continue

    return {
        "data": str(data_colloquio or "").strip()[:16] or None,
        "motivo": _clip(sub_f.get("s_motivo") or "", max_len=120),
        "principali": principali,
        "correlati": correlati,
        "evoluzione": evoluzione or evo_a,
        "vas": vas,
    }


def _merge_non_redundant_prose(
    *parts: Any, sep: str = ". ", max_len: int = 280
) -> str:
    """
    Unisce pezzi di prosa senza ripetere la stessa frase (es. motivo ≈ principali
    con em-dash: «X — X»).
    """
    import re

    kept: List[str] = []
    for raw in parts:
        t = scrub_smart_prose(str(raw or "").strip())
        if not t:
            continue
        # spezza anche pezzi già uniti con em-dash (dati legacy / LLM)
        chunks = [c.strip() for c in re.split(r"\s*[—–]\s*", t) if c.strip()]
        if not chunks:
            chunks = [t]
        for chunk in chunks:
            c = scrub_smart_prose(chunk)
            if not c:
                continue
            replaced = False
            for i, prev in enumerate(kept):
                if _is_near_same(c, prev, min_overlap=0.45):
                    # tieni il pezzo più informativo
                    if len(c) > len(prev) + 8:
                        kept[i] = c
                    replaced = True
                    break
            if not replaced:
                kept.append(c)
    if not kept:
        return ""
    return _clip(sep.join(kept), max_len=max_len)


def _strip_glued_metric_stubs(text: str) -> str:
    """Toglie stub VAS/PHS appiccicati in coda o dopo em-dash (non interrompono la prosa)."""
    import re

    t = scrub_smart_prose(str(text or "").strip())
    if not t:
        return ""
    t = re.sub(
        r"(?:^|[\s.·;,—–-]+)(?:VAS|PHS|VAH)\s*\d+(?:[.,]\d+)?(?:\s*/\s*10)?\.?\s*$",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\s*[—–-]\s*(?:VAS|PHS|VAH)\s*\d+(?:[.,]\d+)?(?:\s*/\s*10)?",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"\s{2,}", " ", t).strip(" .;,—–-")
    return t


def dedupe_presentazione_prose(text: str, *, max_len: int = 520) -> str:
    """Rete di sicurezza: rimuove ripetizioni e stub metriche da presentazione/andamento."""
    import re

    t = _strip_glued_metric_stubs(text)
    if not t:
        return ""
    # Ripetizione «frase — stessa frase» / frasi consecutive quasi uguali
    parts = re.split(r"\s*[—–]\s*|(?<=[.!?…])\s+", t)
    merged = _merge_non_redundant_prose(*parts, sep=". ", max_len=max_len)
    return merged or _clip(t, max_len=max_len)


def build_andamento_sintomi_deterministic(
    current_snap: Mapping[str, Any],
    prior_snaps: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """
    Filo rosso sintetico senza LLM: basale → punti intermedi → attuale.
    Senza prior: solo presentazione attuale (niente narrazione multi-seduta).
    prior_snaps: più recente prima (come STORICO) — invertiamo per basale→oggi.

    VAS/PHS non vanno nella prosa: vivono nella toolbar metriche (uso rapido).
    """
    snaps: List[Dict[str, Any]] = []
    for s in prior_snaps or []:
        if isinstance(s, Mapping) and (
            s.get("principali") or s.get("motivo") or s.get("evoluzione")
        ):
            snaps.append(dict(s))
    snaps = list(reversed(snaps))
    if isinstance(current_snap, Mapping) and (
        current_snap.get("principali")
        or current_snap.get("motivo")
        or current_snap.get("evoluzione")
    ):
        snaps.append(dict(current_snap))
    if not snaps:
        return ""

    # Prima seduta / nessun storico: presentazione, non filo rosso
    if len(snaps) == 1:
        cur = snaps[0]
        bits: List[str] = []
        head = _merge_non_redundant_prose(
            cur.get("motivo") or "",
            cur.get("principali") or "",
            sep=". ",
            max_len=280,
        )
        if head:
            bits.append(head)
        if cur.get("correlati"):
            corr = scrub_smart_prose(str(cur["correlati"]))
            if corr and not (head and _is_near_same(corr, head, min_overlap=0.5)):
                bits.append("Correlati: " + _clip(corr, max_len=140))
        # evoluzione anamnestica del paziente (non sedute) — ok se non parla di sedute
        evo = scrub_smart_prose(str(cur.get("evoluzione") or ""))
        if evo and not _andamento_invents_prior_sessions(evo):
            if not any(_is_near_same(evo, b, min_overlap=0.5) for b in bits):
                bits.append(_clip(evo, max_len=160))
        return dedupe_presentazione_prose(". ".join(bits), max_len=420)

    parts: List[str] = []
    first = snaps[0]
    basale = _merge_non_redundant_prose(
        first.get("motivo") or "",
        first.get("principali") or "",
        sep=". ",
        max_len=200,
    )
    if basale:
        d0 = first.get("data") or ""
        prefix = f"Inizio{(' ' + str(d0)) if d0 else ''}: "
        parts.append(prefix + basale)

    if first.get("correlati"):
        parts.append("Correlati iniziali: " + _clip(str(first["correlati"]), max_len=140))

    mid = snaps[1:-1] if len(snaps) > 2 else []
    for m in mid[-2:]:
        bit = m.get("evoluzione") or m.get("principali") or ""
        if not bit:
            continue
        dm = m.get("data") or ""
        lab = f"Poi{(' ' + str(dm)) if dm else ''}: "
        parts.append(lab + _clip(str(bit), max_len=140))

    last = snaps[-1]
    now_bits = []
    if last.get("evoluzione"):
        now_bits.append(str(last["evoluzione"]))
    elif last.get("principali"):
        now_bits.append(str(last["principali"]))
    if last.get("correlati"):
        now_bits.append("correlati: " + str(last["correlati"]))
    if now_bits:
        dn = last.get("data") or ""
        parts.append(
            f"Oggi{(' ' + str(dn)) if dn else ''}: "
            + _clip("; ".join(now_bits), max_len=240)
        )

    return dedupe_presentazione_prose(" ".join(parts), max_len=520)


def _andamento_invents_prior_sessions(text: str) -> bool:
    """True se il testo inventa/assume sedute precedenti (inappropriato in prima seduta)."""
    import re

    s = scrub_smart_prose(str(text or "")).lower()
    if not s:
        return False
    cues = (
        r"sedute?\s+precedenti",
        r"sedute?\s+passate",
        r"nelle?\s+sedute\s+",
        r"dalle?\s+sedute\s+",
        r"quadro\s+iniziale\s+era",
        r"all['’]inizio\s+del\s+percorso",
        r"rispetto\s+alle?\s+prime?\s+sedute",
        r"nelle?\s+visite\s+precedenti",
        r"follow-?up\s+ha\s+mostrato",
        r"miglioramento\s+generale.{0,40}sedut",
    )
    return any(re.search(p, s) for p in cues)


def sanitize_andamento_sintomi_for_sequenza(
    text: str,
    *,
    n_prior: int,
    fallback: str = "",
) -> str:
    """
    Se è la prima seduta del percorso (n_prior=0), elimina narrazioni multi-seduta
    inventate dall'LLM e usa il fallback (presentazione) se serve.

    Con storico (n_prior>0): toglie orologi relativi fluttuanti («N giorni/settimane fa»)
    che l'LLM ha riusato sul quadro corrente da una seduta precedente (tutti i pazienti).
    """
    t = dedupe_presentazione_prose(str(text or "").strip())
    fb = dedupe_presentazione_prose(str(fallback or "").strip())
    if int(n_prior or 0) > 0:
        try:
            from core.relative_time_anchor import strip_unanchored_relative_clock

            t = strip_unanchored_relative_clock(t)
            fb = strip_unanchored_relative_clock(fb)
            t = dedupe_presentazione_prose(t)
            fb = dedupe_presentazione_prose(fb)
        except Exception:
            pass
        return t or fb
    if not t:
        return fb
    if _andamento_invents_prior_sessions(t):
        return fb
    # evita etichette da percorso anche senza la parola «sedute»
    low = t.lower()
    if low.startswith("inizio ") or " oggi:" in low or low.startswith("oggi "):
        if "sedut" in low or "iniziale era" in low:
            return fb
    return t

def build_prior_seduta_digest_for_step4(
    soap: Any,
    *,
    data_colloquio: Any = None,
    profilo: Any = None,
    colloquio_id: Any = None,
) -> Optional[Dict[str, Any]]:
    """
    Compressione di una seduta precedente per lo Step 4 evolutivo.
    Preferisce `_smart_scheda` già distillata; altrimenti SOAP digest ridotto.
    """
    data = _norm_soap(soap)
    if not isinstance(data, dict) or not data:
        return None
    scheda = data.get(SMART_SCHEDA_KEY)
    if not isinstance(scheda, dict):
        scheda = {}
    quadro = _clip(str(scheda.get("quadro_clinico") or ""), max_len=280)
    interp = _clip(str(scheda.get("interpretazione") or ""), max_len=220)
    piano = format_scheda_piano_text(scheda.get("piano"), max_len=220)
    tracce: List[str] = []
    for it in (scheda.get("red_flags_items") or [])[:3]:
        if isinstance(it, dict) and it.get("segnale"):
            tracce.append(_clip(str(it["segnale"]), max_len=120))
    for ln in (scheda.get("red_flags") or [])[:2]:
        s = _clip(str(ln or ""), max_len=120)
        if s and s not in tracce:
            tracce.append(s)
    if not quadro:
        digest = build_soap_digest_for_step4(data, data_colloquio=data_colloquio)
        bits = [
            digest.get("motivo") or "",
            _clip(str(digest.get("sintomi") or ""), max_len=160),
            _clip(str(digest.get("sintesi_a") or ""), max_len=160),
        ]
        quadro = _clip(" · ".join(b for b in bits if b), max_len=280)
        if not interp:
            ip = digest.get("ipotesi") or []
            if ip:
                interp = _clip("Ipotesi: " + "; ".join(str(x) for x in ip[:2]), max_len=220)
        if not tracce:
            for e in (digest.get("red_flags_segnali") or [])[:3]:
                if not isinstance(e, dict):
                    continue
                lab = " · ".join(
                    str(x)
                    for x in (e.get("categoria"), e.get("keyword"))
                    if x
                )
                if lab:
                    tracce.append(_clip(lab, max_len=100))
    snap = build_sintomi_snapshot_for_step4(data, data_colloquio=data_colloquio)
    has_sintomi = bool(
        snap.get("principali") or snap.get("motivo") or snap.get("evoluzione")
    )
    if not (quadro or interp or piano or tracce or has_sintomi):
        return None
    try:
        from core.relative_time_anchor import reanchor_or_strip_for_cross_seduta

        quadro = reanchor_or_strip_for_cross_seduta(
            quadro or "", source_data_colloquio=data_colloquio
        )
        interp = reanchor_or_strip_for_cross_seduta(
            interp or "", source_data_colloquio=data_colloquio
        )
    except Exception:
        pass
    out: Dict[str, Any] = {
        "data": str(data_colloquio or "").strip()[:16] or None,
        "profilo": _clip(str(profilo or ""), max_len=80) or None,
        "quadro": quadro or "",
        "interpretazione": interp or "",
        "piano": piano or "",
        "tracce_salienti": tracce[:4],
        "sintomi": {
            "motivo": snap.get("motivo") or "",
            "principali": snap.get("principali") or "",
            "correlati": snap.get("correlati") or "",
            "evoluzione": snap.get("evoluzione") or "",
            "vas": snap.get("vas"),
        },
    }
    try:
        if colloquio_id is not None:
            out["colloquio_id"] = int(colloquio_id)
    except (TypeError, ValueError):
        pass
    return out


def build_percorso_digest_for_step4(
    prior_entries: Sequence[Mapping[str, Any]] | None,
    *,
    max_n: int = PRIOR_SEDUTE_STEP4_MAX,
) -> List[Dict[str, Any]]:
    """
    Elenco cronologico (più recente prima) di digest sedute precedenti.
    Ogni entry: soap obbligatorio; opzionali data_colloquio, profilo, colloquio_id.
    """
    if not prior_entries:
        return []
    out: List[Dict[str, Any]] = []
    for ent in prior_entries:
        if not isinstance(ent, Mapping):
            continue
        soap = ent.get("soap") if "soap" in ent else ent.get("analisi_soap")
        dig = build_prior_seduta_digest_for_step4(
            soap,
            data_colloquio=ent.get("data_colloquio") or ent.get("data"),
            profilo=ent.get("profilo"),
            colloquio_id=ent.get("colloquio_id"),
        )
        if dig:
            out.append(dig)
        if len(out) >= max(1, int(max_n)):
            break
    return out


def _parse_scheda_json(raw: str) -> Optional[Dict[str, Any]]:
    import json
    import re

    t = (raw or "").strip()
    if not t:
        return None
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    try:
        data = json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.DOTALL)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except Exception:
            return None
    if not isinstance(data, dict):
        return None
    return data


def _normalize_llm_scheda(data: Mapping[str, Any], *, fallback: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalizza JSON LLM e riempie buchi da scheda deterministica."""
    def _as_lines(val: Any) -> List[str]:
        if val is None or val == "":
            return []
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        return [ln.strip() for ln in str(val).replace("\r\n", "\n").split("\n") if ln.strip()]

    quadro = scrub_smart_prose(str(data.get("quadro_clinico") or "").strip())
    interp = scrub_smart_prose(str(data.get("interpretazione") or "").strip())
    andamento = scrub_smart_prose(str(data.get("andamento_sintomi") or "").strip())
    piano = format_scheda_piano_text(data.get("piano"), max_len=700)
    red = _as_lines(data.get("red_flags"))
    yellow = _as_lines(data.get("yellow_flags"))

    # Anti-duplicazione dura: se interpretazione ≈ quadro, scarta e usa fallback
    if quadro and interp and _is_near_same(interp, quadro, min_overlap=0.45):
        interp = str(fallback.get("interpretazione") or "")
    if not quadro:
        quadro = str(fallback.get("quadro_clinico") or "")
    if not interp:
        interp = str(fallback.get("interpretazione") or "")
    if not andamento:
        andamento = str(fallback.get("andamento_sintomi") or "")
    andamento = sanitize_andamento_sintomi_for_sequenza(
        andamento,
        n_prior=int(fallback.get("percorso_n_prior") or 0),
        fallback=str(fallback.get("andamento_sintomi") or ""),
    )
    if not piano:
        piano = format_scheda_piano_text(fallback.get("piano"), max_len=700)
    if not red:
        red = list(fallback.get("red_flags") or [])
    else:
        red = _sanitize_scheda_rf_lines(red)
        if not red:
            red = list(fallback.get("red_flags") or [])
    if not yellow:
        yellow = list(fallback.get("yellow_flags") or [])
    yellow = _sanitize_scheda_rf_lines([str(x) for x in yellow]) or list(
        fallback.get("yellow_flags") or []
    )

    # Se ancora overlap, forza ipotesi-only dal fallback
    if quadro and interp and _is_near_same(interp, quadro, min_overlap=0.40):
        fb_i = str(fallback.get("interpretazione") or "")
        interp = fb_i if fb_i and not _is_near_same(fb_i, quadro, min_overlap=0.40) else ""

    has_content = bool(quadro or red or yellow or interp or piano or andamento)
    items = list(fallback.get("red_flags_items") or [])
    if not items and red:
        items = []
        for ln in red[:4]:
            s = str(ln or "")
            low = s.lower()
            if "— azione:" in low:
                idx = low.index("— azione:")
                items.append(
                    {"segnale": s[:idx].strip(), "azione": s[idx + len("— azione:") :].strip()}
                )
            elif "—" in s:
                sig, act = s.split("—", 1)
                items.append({"segnale": sig.strip(), "azione": act.strip()})
            else:
                items.append({"segnale": s.strip(), "azione": ""})
    # Se LLM ha stenografia o manca azione, forza items deterministici chiari
    if (
        _rf_lines_missing_azione(red)
        or _scheda_rf_needs_azione_refresh({"red_flags": red, "red_flags_items": items})
    ) and fallback.get("red_flags_items"):
        items = list(fallback.get("red_flags_items") or [])
        red = [
            (
                f"{it['segnale']} — Azione: {it['azione']}"
                if it.get("azione")
                else str(it.get("segnale") or "")
            )
            for it in items
            if it.get("segnale")
        ]
    return {
        "version": SMART_SCHEDA_VERSION,
        "step": "step4_scheda_smart",
        "quadro_clinico": _clip(quadro, max_len=650),
        "red_flags": red[:4],
        "red_flags_items": items[:4],
        "yellow_flags": yellow[:5],
        "interpretazione": _clip(interp, max_len=520),
        "andamento_sintomi": _clip(andamento, max_len=520),
        "piano": _clip(piano, max_len=700),
        "has_content": has_content,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "llm",
        "red_flags_fp": list(fallback.get("red_flags_fp") or []),
        "percorso_n_prior": int(fallback.get("percorso_n_prior") or 0),
    }


def _step4_prompt(
    digest: Mapping[str, Any],
    percorso: Sequence[Mapping[str, Any]],
) -> str:
    import json

    base = (
        "Sei un clinico osteopata/fisioterapista senior. Ti passo un ESTRATTO strutturato della SOAP "
        "della seduta CORRENTE"
        + (", più uno STORICO delle sedute precedenti dello stesso paziente." if percorso else ".")
        + "\n"
        "Scrivi una SCHEDA SMART operativa in italiano: sintetica, professionale, "
        "senza duplicare la stessa informazione in più campi.\n\n"
        "Campi JSON obbligatori (ruoli ESCLUSIVI):\n"
        "- quadro_clinico: SOLO fatti clinici già distillati (motivo attuale, lateralità, "
        "remota utile ancora rilevante). Max 3 frasi. Niente diagnosi, niente piano, "
        "niente citazioni dialogiche. NON raccontare qui tutta la storia sintomatica "
        "(quella va in andamento_sintomi).\n"
        "- andamento_sintomi: sintomi principali e correlati. Max 4 frasi.\n"
        "  · Se PRIMA_SEDUTA / senza STORICO_PERCORSO: SOLO presentazione attuale "
        "(motivo + principali + correlati). "
        "VIETATO: «sedute precedenti», «quadro iniziale era», «nelle sedute passate», "
        "filo rosso multi-visita, confronti con visite precedenti.\n"
        "  · Se c'è STORICO_PERCORSO: filo rosso inizio → tappe → oggi "
        "(migliorati / peggiorati / stabili), distinguendo principali e correlati; "
        "usa VAS/evoluzione dallo storico se presenti.\n"
        "- interpretazione: SOLO lettura / ipotesi di lavoro. Max 3 frasi.\n"
        "- red_flags: 0–3 stringhe. Formato: \"? Categoria · tag — Azione: frase chiara\".\n"
        "  Esempi:\n"
        "  \"? Traumatico · remoto (trauma) · LOC — Azione: Segna in Obiettivo eventuali sequele; evita manovre aggressive.\"\n"
        "  \"? Infettivo · rossore — Azione: Ispeziona la cute sul focus; sospendi se calore, tumefazione o febbre.\"\n"
        "  \"? Viscerale · (ulcera) — Azione: Se il dolore non sembra muscoloscheletrico, approfondisci o invia.\"\n"
        "  Tag = contesto breve. Azione = frase completa in italiano (niente stenografia tipo O, non-MSK, · bullet). "
        "Max ~160 caratteri.\n"
        "  VIETATO: 'Indicazione:', citazioni ASR, boilerplate lunghi, abbreviazioni telegraphic.\n"
        "  Se assenti: [].\n"
        "- yellow_flags: 0–3 stringhe interpretazione+indicazione; stesso divieto di citazioni; [] se no.\n"
        "- piano: UNA STRINGA multilinea con etichette "
        "(In seduta: … / Percorso: … / Casa: … / Follow-up: …). Max 5 righe.\n"
        "  VIETATO: oggetto JSON, dict, chiavi p_in_seduta/p_percorso.\n\n"
        "REGOLA ANTI-DUPLICAZIONE: ogni fatto clinico in UN solo campo "
        "(quadro ≠ andamento_sintomi ≠ interpretazione).\n"
        "Non inventare. Se manca un pezzo, usa stringa vuota o [].\n"
    )
    if percorso:
        base += (
            "\nRESOCONTO EVOLUTIVO (obbligatorio se c'è STORICO_PERCORSO):\n"
            "- Usa i campi sintomi.* di ogni seduta storica + sintomi_snapshot corrente "
            "per costruire andamento_sintomi (inizio → tappe → oggi).\n"
            "- Il quadro_clinico è lo STATO ATTUALE aggiornato, non un riassunto cronologico.\n"
            "- NON ripetere fatti già consolidati nello storico (stessa remota/lateralità) "
            "salvo traccia breve ancora utile.\n"
            "- TIMING CROSS-SEDUTA (ogni paziente/seduta): non applicare "
            "«N giorni/settimane/mesi fa» o «ieri» di una seduta storica al quadro "
            "di OGGI. Usa solo timing già ancorato nello STORICO (mese+anno, es. "
            "«verso fine giugno 2026») oppure ometti l'orologio relativo e tieni "
            "il fatto clinico (sede/evento attestato).\n"
            "- interpretazione: come cambia (o si conferma) la lettura rispetto allo storico.\n"
            "- piano: priorità ORA nel percorso, non ricopiare piani già eseguiti.\n"
            "- Mantieni solo TRACCE SALIENTI ancora utili (RF aperti, vincoli, comorbidità decisive).\n"
        )
    else:
        base += (
            "\nSEQUENZA: PRIMA_SEDUTA (nessuno STORICO_PERCORSO).\n"
            "- andamento_sintomi = sola presentazione di OGGI. Non inventare un percorso.\n"
            "- Non usare formulazioni da follow-up o da serie di sedute.\n"
        )
    base += (
        "Output SOLO JSON valido, nessun markdown.\n\n"
        f"SEQUENZA_SEDUTA: {'follow-up / percorso' if percorso else 'prima_seduta'}\n"
        f"N_SEDUTE_PRECEDENTI: {len(percorso)}\n"
        f"ESTRATTO_SOAP_CORRENTE:\n{json.dumps(digest, ensure_ascii=False)}\n"
    )
    if percorso:
        base += f"\nSTORICO_PERCORSO (più recente prima, max {len(percorso)}):\n"
        base += f"{json.dumps(list(percorso), ensure_ascii=False)}\n"
    return base


def synthesize_smart_scheda_llm(
    soap: Any,
    *,
    api_key: str,
    modello: Optional[str] = None,
    data_colloquio: Any = None,
    timeout_sec: float = 55.0,
    prior_sedute: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Step 4 LLM: riinterpreta la SOAP in una scheda non ridondante.
    Con prior_sedute: resoconto evolutivo sul percorso.
    Ritorna None se Gemini non disponibile / fallisce (usa fallback deterministico).
    """
    if not (api_key or "").strip():
        return None
    fallback = build_smart_scheda(soap, data_colloquio=data_colloquio)
    digest = build_soap_digest_for_step4(soap, data_colloquio=data_colloquio)
    percorso = build_percorso_digest_for_step4(prior_sedute)
    prior_snaps = [
        e.get("sintomi")
        for e in percorso
        if isinstance(e.get("sintomi"), Mapping)
    ]
    cur_snap = digest.get("sintomi_snapshot") if isinstance(digest, dict) else None
    if not isinstance(cur_snap, Mapping):
        cur_snap = build_sintomi_snapshot_for_step4(soap, data_colloquio=data_colloquio)
    andamento_fb = build_andamento_sintomi_deterministic(cur_snap, prior_snaps)
    if andamento_fb:
        fallback["andamento_sintomi"] = andamento_fb
    fallback["percorso_n_prior"] = len(percorso)
    try:
        import google.generativeai as genai
        from services.gemini_service import GeminiService

        model_name = (modello or "").strip() or "gemini-2.5-flash-lite"
        if "lite" not in model_name.lower():
            # Step 4: preferisci lite (veloce, scheda breve)
            model_name = "gemini-2.5-flash-lite"
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name=model_name,
            generation_config={
                "temperature": 0.25,
                "max_output_tokens": 2048,
            },
        )
        prompt = _step4_prompt(digest, percorso)
        gs = GeminiService()
        resp = gs._generate_content_with_rpc_timeout(model, prompt, float(timeout_sec))
        raw = ""
        try:
            raw = (resp.text or "").strip()
        except Exception:
            raw = str(getattr(resp, "text", "") or "").strip()
        parsed = _parse_scheda_json(raw)
        if not parsed:
            return None
        out = _normalize_llm_scheda(parsed, fallback=fallback)
        if percorso:
            out["source"] = "llm_percorso"
            out["percorso_n_prior"] = len(percorso)
        return out
    except Exception:
        return None


def attach_smart_scheda(
    soap: Any,
    *,
    data_colloquio: Any = None,
    api_key: Optional[str] = None,
    modello: Optional[str] = None,
    use_llm: bool = True,
    prior_sedute: Optional[Sequence[Mapping[str, Any]]] = None,
    paziente_id: Optional[str] = None,
    sesso: Optional[str] = None,
    professionista: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Scrive soap['_smart_scheda']. Preferisce Step 4 LLM; fallback deterministico.

    Persiste anche ``nota_collega`` (lettera PDF) se è noto ``paziente_id``.
    """
    scheda: Optional[Dict[str, Any]] = None
    if use_llm and api_key:
        scheda = synthesize_smart_scheda_llm(
            soap,
            api_key=api_key,
            modello=modello,
            data_colloquio=data_colloquio,
            prior_sedute=prior_sedute,
        )
    if not scheda:
        scheda = build_smart_scheda(soap, data_colloquio=data_colloquio)
        if prior_sedute:
            percorso = build_percorso_digest_for_step4(prior_sedute)
            prior_snaps = [
                e.get("sintomi")
                for e in percorso
                if isinstance(e.get("sintomi"), Mapping)
            ]
            cur_snap = build_sintomi_snapshot_for_step4(
                soap, data_colloquio=data_colloquio
            )
            andamento = build_andamento_sintomi_deterministic(cur_snap, prior_snaps)
            if andamento:
                scheda["andamento_sintomi"] = andamento
            scheda["percorso_n_prior"] = len(percorso)
            scheda["has_content"] = bool(
                scheda.get("has_content") or andamento
            )
    # Lettera collegiale (Nota PDF) — prodotto Step 4, non solo al download.
    try:
        from application.smart.soap_pdf import (
            articolo_paziente_from_sesso,
            attach_nota_collega_to_scheda,
        )

        pid = str(paziente_id or "").strip()
        if not pid and isinstance(soap, dict):
            pid = str(soap.get("paziente_id") or "").strip()
        if pid:
            attach_nota_collega_to_scheda(
                scheda,
                paziente_id=pid,
                professionista=professionista,
                articolo=articolo_paziente_from_sesso(sesso),
            )
    except Exception:
        pass
    # Path A view: Smart step 4 is presentation of Path A SOAP output.
    # TODO(path-a): step4 LLM must NOT overwrite SOAP S fields
    # (descrizione_sintomi / storia_clinica). Digest stays sourced from Path A
    # SOAP; scheda is UX-only (not a second clinical SSOT).
    if isinstance(scheda, dict) and isinstance(soap, dict):
        try:
            from core.soap_phased_pipeline import soap_is_path_a

            if soap_is_path_a(soap):
                scheda = dict(scheda)
                scheda["_path_a_view"] = True
                scheda["_path_a_digest_source"] = "path_a_soap"
        except Exception:
            if soap.get("_soap_phased") or soap.get("_soap_path") == "path_a":
                scheda = dict(scheda)
                scheda["_path_a_view"] = True
                scheda["_path_a_digest_source"] = "path_a_soap"
    if isinstance(soap, dict):
        soap[SMART_SCHEDA_KEY] = scheda
        return soap
    data = _norm_soap(soap)
    if isinstance(data, dict):
        data[SMART_SCHEDA_KEY] = scheda
        return data
    return {SMART_SCHEDA_KEY: scheda}


def _refresh_scheda_flags_from_soap(
    scheda: Dict[str, Any], soap: Any, *, data_colloquio: Any = None
) -> Dict[str, Any]:
    """
    Allinea yellow flags alla SOAP viva.
    Se la scheda è LLM e i fingerprint RF non sono cambiati, conserva la lettura condensata.
    Altrimenti ricostruisce RF in modo deterministico (raggruppato, senza ASR grezzo).
    """
    from application.smart.smart_report_fields import (
        extract_yellow_flags,
        soap_text_for_red_flag_context,
    )

    out = dict(scheda)
    data = soap if isinstance(soap, dict) else _norm_soap(soap)
    rf = extract_red_flags_list(data, include_rifiutati=False)
    fp_now = _rf_fingerprint(rf)
    fp_saved = [str(x) for x in (out.get("red_flags_fp") or [])]
    keep_llm_rf = (
        str(out.get("source") or "") == "llm"
        and bool(out.get("red_flags"))
        and (not fp_saved or fp_saved == fp_now)
        and not _looks_like_raw_rf_dump(out.get("red_flags"))
        and not _looks_like_generic_rf_template(out.get("red_flags"))
        and not _rf_lines_missing_azione(out.get("red_flags"))
        and not _scheda_rf_needs_azione_refresh(out)
        and bool(_sanitize_scheda_rf_lines([str(x) for x in (out.get("red_flags") or [])]))
    )
    if keep_llm_rf:
        out["red_flags"] = _sanitize_scheda_rf_lines(
            [str(x) for x in (out.get("red_flags") or [])]
        )
        # deriva items da righe «segnale — Azione: …»
        items = []
        for ln in out["red_flags"]:
            s = str(ln or "")
            if "— Azione:" in s:
                sig, act = s.split("— Azione:", 1)
            elif "— azione:" in s.lower():
                idx = s.lower().index("— azione:")
                sig, act = s[:idx], s[idx + len("— azione:") :]
            else:
                sig, act = s, ""
            items.append({"segnale": sig.strip(), "azione": act.strip()})
        out["red_flags_items"] = items
    else:
        from application.smart.smart_report_fields import extract_subjective_smart_fields

        sub_f = extract_subjective_smart_fields(data)
        rf_ctx = soap_text_for_red_flag_context(data)
        items = condense_red_flag_items_for_scheda(
            rf,
            contesto_testo=rf_ctx,
            motivo=sub_f.get("s_motivo") or "",
            sintomi=sub_f.get("s_sintomi") or "",
            remota=sub_f.get("s_remota") or "",
        )
        out["red_flags_items"] = items
        out["red_flags"] = [
            (
                f"{it['segnale']} — Azione: {it['azione']}"
                if it.get("azione")
                else str(it.get("segnale") or "")
            )
            for it in items
            if it.get("segnale")
        ]
    out["red_flags_fp"] = fp_now

    yf = extract_yellow_flags(data)
    yellow_lines: List[str] = []
    if yf.get("attivo") or yf.get("motivi"):
        if yf.get("livello"):
            yellow_lines.append(f"Livello: {yf['livello']}")
        for m in (yf.get("motivi") or [])[:4]:
            yellow_lines.append(str(m))
        if yf.get("nota") and yf["nota"] not in yellow_lines:
            yellow_lines.append(yf["nota"])
    out["yellow_flags"] = yellow_lines
    out["piano"] = format_scheda_piano_text(out.get("piano"), max_len=700)
    n_prior = int(out.get("percorso_n_prior") or 0)
    try:
        snap = build_sintomi_snapshot_for_step4(data, data_colloquio=data_colloquio)
        # In refresh non abbiamo lo storico completo: se n_prior==0 forza presentazione
        fb_and = build_andamento_sintomi_deterministic(snap, None)
        andamento = sanitize_andamento_sintomi_for_sequenza(
            str(out.get("andamento_sintomi") or ""),
            n_prior=n_prior,
            fallback=fb_and,
        )
        if not andamento:
            andamento = fb_and
        out["andamento_sintomi"] = andamento
    except Exception:
        pass
    out["has_content"] = bool(
        out.get("quadro_clinico")
        or out.get("red_flags")
        or out.get("yellow_flags")
        or out.get("interpretazione")
        or out.get("andamento_sintomi")
        or out.get("piano")
    )
    try:
        from application.smart.soap_pdf import attach_nota_collega_to_scheda

        attach_nota_collega_to_scheda(out)
    except Exception:
        pass
    return out


def _looks_like_raw_rf_dump(lines: Any) -> bool:
    """True se le righe RF sembrano ancora elenco keyword + snippet ASR."""
    if not isinstance(lines, (list, tuple)) or not lines:
        return False
    rawish = 0
    for ln in lines:
        s = str(ln or "")
        low = s.lower()
        if " · " in s and "—" in s:
            rawish += 1
        if "«…" in s or "[[paziente]" in low or s.count("…") >= 2:
            rawish += 1
    return rawish >= max(1, len(lines) // 2)


def get_smart_scheda(soap: Any, *, data_colloquio: Any = None, rebuild: bool = False) -> Dict[str, Any]:
    """Legge scheda salvata o la ricostruisce al volo."""
    data = soap if isinstance(soap, dict) else _norm_soap(soap)
    if not rebuild and isinstance(data, dict):
        existing = data.get(SMART_SCHEDA_KEY)
        # Accetta v11+ (compat RF) senza buttare schede LLM già buone
        ver = existing.get("version") if isinstance(existing, dict) else None
        if (
            isinstance(existing, dict)
            and isinstance(ver, int)
            and 11 <= ver <= SMART_SCHEDA_VERSION
        ):
            # Testo editato dall'operatore in Smart: non ricostruire il quadro.
            if existing.get("_operator_edited"):
                refreshed = dict(existing)
                refreshed["red_flags_items"] = parse_scheda_red_flag_items(refreshed)
                andamento = dedupe_presentazione_prose(
                    str(refreshed.get("andamento_sintomi") or "")
                )
                if andamento:
                    refreshed["andamento_sintomi"] = andamento
                elif "andamento_sintomi" in refreshed:
                    refreshed.pop("andamento_sintomi", None)
                try:
                    from application.smart.soap_pdf import attach_nota_collega_to_scheda

                    if not refreshed.get("nota_collega"):
                        attach_nota_collega_to_scheda(refreshed)
                except Exception:
                    pass
                return refreshed
            refreshed = _refresh_scheda_flags_from_soap(
                existing, data, data_colloquio=data_colloquio
            )
            andamento = dedupe_presentazione_prose(
                str(refreshed.get("andamento_sintomi") or "")
            )
            if andamento != str(refreshed.get("andamento_sintomi") or ""):
                refreshed = dict(refreshed)
                if andamento:
                    refreshed["andamento_sintomi"] = andamento
                else:
                    refreshed.pop("andamento_sintomi", None)
            # Se restano azioni stenografiche, forza rebuild RF (non tutto il quadro)
            if _scheda_rf_needs_azione_refresh(refreshed):
                from application.smart.smart_report_fields import (
                    extract_subjective_smart_fields,
                    soap_text_for_red_flag_context,
                )

                rf = extract_red_flags_list(data, include_rifiutati=False)
                sub_f = extract_subjective_smart_fields(data)
                rf_ctx = soap_text_for_red_flag_context(data)
                items = condense_red_flag_items_for_scheda(
                    rf,
                    contesto_testo=rf_ctx,
                    motivo=sub_f.get("s_motivo") or "",
                    sintomi=sub_f.get("s_sintomi") or "",
                    remota=sub_f.get("s_remota") or "",
                )
                refreshed = dict(refreshed)
                refreshed["red_flags_items"] = items
                refreshed["red_flags"] = [
                    (
                        f"{it['segnale']} — Azione: {it['azione']}"
                        if it.get("azione")
                        else str(it.get("segnale") or "")
                    )
                    for it in items
                    if it.get("segnale")
                ]
            else:
                refreshed["red_flags_items"] = parse_scheda_red_flag_items(refreshed)
            return refreshed
    built = build_smart_scheda(soap, data_colloquio=data_colloquio)
    built["red_flags_items"] = parse_scheda_red_flag_items(built)
    return built


def parse_scheda_red_flag_items(scheda: Any) -> List[Dict[str, str]]:
    """
    Normalizza RF della cartella ridotta in {segnale, azione}.
    Funziona anche con schede legacy (una sola riga con « — »).
    """
    if not isinstance(scheda, dict):
        return []
    items = scheda.get("red_flags_items")
    out: List[Dict[str, str]] = []
    if isinstance(items, list) and items:
        for it in items:
            if not isinstance(it, dict):
                continue
            sig = str(it.get("segnale") or "").strip()
            act = str(it.get("azione") or "").strip()
            if not sig and not act:
                continue
            if sig and not act and "—" in sig:
                left, right = sig.split("—", 1)
                sig, act = left.strip(), right.strip()
                if act.lower().startswith("azione:"):
                    act = act.split(":", 1)[-1].strip()
            if sig:
                out.append({"segnale": sig, "azione": act})
        # Non riusare items in stenografia legacy
        if out and any(x.get("azione") for x in out):
            if not any(_looks_like_legacy_rf_azione(x.get("azione")) for x in out):
                return out[:4]
            out = []

    lines = scheda.get("red_flags") or []
    if not isinstance(lines, (list, tuple)):
        return out[:4]
    parsed: List[Dict[str, str]] = []
    for ln in lines:
        s = str(ln or "").strip()
        if not s:
            continue
        low = s.lower()
        if "— azione:" in low:
            idx = low.index("— azione:")
            sig = s[:idx].strip()
            act = s[idx + len("— azione:") :].strip()
        elif "—" in s:
            sig, act = s.split("—", 1)
            sig, act = sig.strip(), act.strip()
            if act.lower().startswith("azione:"):
                act = act.split(":", 1)[-1].strip()
        else:
            sig, act = s, ""
        if sig:
            parsed.append({"segnale": sig, "azione": _clarify_rf_azione(act)})
    return parsed[:4] if parsed else out[:4]


def apply_scheda_form_to_soap(soap: Any, form: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Applica i campi compatti della scheda (sc_*) sulla SOAP e ricostruisce _smart_scheda.
    sc_quadro_clinico → motivo/sintomi (best-effort)
    sc_interpretazione → A sintesi
    sc_piano → plan buckets (linee etichettate)
    """
    from application.smart.soap_report_edit import apply_report_edit_to_soap

    # Se il form ha già i campi S/A/P completi, apply_report_edit li gestisce;
    # qui mappiamo solo sc_* se presenti.
    bridged = dict(form)
    if "sc_quadro_clinico" in form and "s_sintomi" not in form:
        q = scrub_smart_prose(str(form.get("sc_quadro_clinico") or "").strip())
        bridged["s_sintomi"] = q
        # prova a estrarre lateralità
        lat = ""
        for ln in q.replace("\r\n", "\n").split("\n"):
            low = ln.strip().lower()
            if low.startswith("lateralit"):
                lat = ln.split(":", 1)[-1].strip() if ":" in ln else ""
                break
        if lat:
            bridged["s_lateralita"] = lat
        if "s_motivo" not in bridged:
            # prima frase come motivo se corta
            first = q.split(".")[0].strip()
            if first and len(first) < 160:
                bridged["s_motivo"] = first

    if "sc_interpretazione" in form and "a_sintesi" not in form:
        bridged["a_sintesi"] = str(form.get("sc_interpretazione") or "")

    if "sc_piano" in form and "p_in_seduta" not in form:
        piano = str(form.get("sc_piano") or "")
        buckets = {
            "p_in_seduta": [],
            "p_percorso": [],
            "p_casa": [],
            "p_consigli": [],
            "p_accertamenti": [],
            "p_followup": [],
        }
        map_label = {
            "in seduta": "p_in_seduta",
            "percorso": "p_percorso",
            "casa": "p_casa",
            "consigli": "p_consigli",
            "accertamenti": "p_accertamenti",
            "follow-up": "p_followup",
            "followup": "p_followup",
        }
        current = "p_in_seduta"
        for ln in piano.replace("\r\n", "\n").split("\n"):
            t = ln.strip()
            if not t:
                continue
            low = t.lower()
            matched = False
            for lab, key in map_label.items():
                if low.startswith(lab + ":") or low.startswith(lab + " :"):
                    current = key
                    rest = t.split(":", 1)[-1].strip()
                    if rest:
                        buckets[current].append(rest)
                    matched = True
                    break
            if not matched:
                buckets[current].append(t)
        for k, lines in buckets.items():
            bridged[k] = "\n".join(lines)

    out = apply_report_edit_to_soap(soap, bridged)
    return attach_smart_scheda(out)
