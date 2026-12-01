# -*- coding: utf-8 -*-
"""Discorso clinico in prosa per la sezione A (Valutazione).

Compone, in modo **deterministico** e indipendente dal singolo colloquio, un breve
discorso clinico scorrevole a partire dai dati strutturati dell'assessment
(problemi attuali, riscontri dell'esame O, contesto anamnestico, ipotesi di lavoro,
intensità dei sintomi). Obiettivo: rendere il quadro comprensibile a qualsiasi
terapeuta, anche il meno esperto, senza gergo nei concetti principali.

Funzione pura (no Streamlit): riutilizzabile in UI, PDF e prosa del referto.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


_MAX_LEN_VOCE = 160  # taglio di sicurezza per singola voce in prosa

# Etichette ripetute in lista ipotesi / problemi (il titolo di sezione le sostituisce).
_RX_ETICHETTA_IPOTESI = re.compile(
    r"(?i)^(?:\[?\s*)?"
    r"(?:ipotesi\s+di\s+lavoro"
    r"(?:\s*[—–-]\s*confidenza\s+(?:alta|media|bassa|elevata|moderata))?"
    r"|osservazione\s+strutturata"
    r"|interpretazione(?:\s+(?:clinica|di\s+lavoro))?"
    r"|quadro\s+(?:clinico|iniziale)\s*[—–-]\s*(?:sintesi|da\s+confermare))"
    r"(?:[^\]]*\])?\s*:?\s*"
)
_RX_BLOCCO_IPOTESI_INLINE = re.compile(
    r"(?i)\[(?:Ipotesi di lavoro|Interpretazione|Osservazione strutturata)[^\]]*\]\s*"
)


def pulisci_testo_ipotesi(raw: Any) -> str:
    """Corpo dell'ipotesi senza etichette ripetitive («[Ipotesi di lavoro — …]»)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = _RX_BLOCCO_IPOTESI_INLINE.sub("", s).strip()
    prev = None
    while prev != s:
        prev = s
        s = _RX_ETICHETTA_IPOTESI.sub("", s).strip()
    s = re.sub(r"\s+", " ", s).strip(" .;,—-")
    if len(s) > _MAX_LEN_VOCE:
        s = s[:_MAX_LEN_VOCE].rsplit(" ", 1)[0].strip(" .;,—-") + "…"
    return s


def _clean_desc(d: Any) -> str:
    """Descrizione problema → frase pulita (senza coda tecnica «| O: …», codici e markup)."""
    s = str(d or "").split("| O:")[0]
    # Rimuove eventuali marcatori longitudinali/codici in testa o coda (generale).
    s = re.sub(r"\[\s*n\.?\s*\d+\s*\]", " ", s)
    s = re.sub(r"(?i)^\s*P[123]\b[\s:.\-]*", " ", s)
    for ch in ("*", "_", "`"):
        s = s.replace(ch, " ")
    s = re.sub(r"\s+", " ", s).strip(" .;,—-")
    if len(s) > _MAX_LEN_VOCE:
        s = s[:_MAX_LEN_VOCE].rsplit(" ", 1)[0].strip(" .;,—-") + "…"
    return s


# Codici clinici: ICF (b/d/e/s + 3 cifre), ICD-11 (es. ME84.0, FA01), OSICS (es. TKL-12).
_RX_CODICE_CLINICO = re.compile(
    r"(?i)(?<![A-Za-z0-9])"
    r"(?:[bdes]\d{3}(?:\.\d+)?|[A-Z]{2}\d{1,2}(?:\.\d+)?|[A-Z]{2,4}-\d{2,4})"
    r"(?![A-Za-z0-9])"
)
# Parentetica «tecnica»: lista di nodi/tessuti master o lateralità (≠ etichetta clinica).
_RX_PAREN_TECNICA = re.compile(
    r"\s*\([^()]*(?:capsul|modul|articolar|muscol|legament|tendin|fasci|\bDX\b|\bSN\b|;)[^()]*\)",
    re.IGNORECASE,
)
_RX_TECNICA_MARKER = re.compile(r"(?i)capsul|modul|articolar|legament|tendin|fasci|;|\bDX\b|\bSN\b")
# Lead ASR da domanda anamnestica finito in etichetta P2 / Lettura clinica.
_RX_ASR_LEAD_ETICHETTA = re.compile(
    r"(?i)^(?:ad\s+eccezione\s+di\s+|eccetto\s+|a\s+parte\s+(?:di\s+)?|"
    r"salvo\s+|tranne\s+|oltre\s+(?:a\s+)?)"
)


def etichetta_problema_pulita(desc: Any) -> str:
    """Etichetta clinica leggibile di un problema, SENZA codici e liste di nodi.

    Serve a rendere il box «Problemi attuali» **diverso dalla sezione Codici** e a
    bonificare descrizioni malformate prodotte a monte (codici duplicati «B735 — B735»,
    parentesi non chiuse da troncamento, liste di nodi master). Funzione pura e generale.
    """
    s = str(desc or "").split("| O:")[0]
    s = s.replace("\n", " ")
    for ch in ("*", "_", "`"):
        s = s.replace(ch, " ")
    # 1) via i codici (anche se ripetuti)
    s = _RX_CODICE_CLINICO.sub(" ", s)
    # 2) via le parentetiche tecniche chiuse (liste nodi/tessuti), anche annidate
    prev = None
    while prev != s:
        prev = s
        s = _RX_PAREN_TECNICA.sub(" ", s)
    # 3) parentetica aperta e non chiusa (residuo di troncamento): se tecnica la elimino,
    #    altrimenti tengo il contenuto togliendo solo la «(»
    m = re.search(r"\([^()]*$", s)
    if m:
        tail = m.group(0)
        s = s[: m.start()] if _RX_TECNICA_MARKER.search(tail) else (s[: m.start()] + tail[1:])
    # 4) separatori orfani, spazi e parentesi vuote
    s = re.sub(r"(?:\s*[—–-]\s*){2,}", " — ", s)
    s = re.sub(r"\(\s*\)", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[\s\-–—:;,.()]+", "", s)
    s = re.sub(r"[\s\-–—:;,.(]+$", "", s)
    # 5) lead ASR anamnestico («Ad eccezione di un intervento…» → «Un intervento…»)
    cleaned = _RX_ASR_LEAD_ETICHETTA.sub("", s).strip()
    if cleaned:
        s = cleaned
        if s[0].islower():
            s = s[0].upper() + s[1:]
    return s.strip()


def _num(v: Any) -> Optional[float]:
    """Primo numero contenuto nel valore (gestisce 5, '5', '5/10', 'VAS 5')."""
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(v or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def _dedup(items: List[str]) -> List[str]:
    """Dedup conservando l'ordine, su chiave normalizzata (case/spazi)."""
    out: List[str] = []
    seen: set = set()
    for it in items:
        s = str(it).strip()
        if not s:
            continue
        k = re.sub(r"\s+", " ", s.lower()).strip(" .;,")
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


def _cap_first(s: str) -> str:
    s = (s or "").strip()
    return s[:1].upper() + s[1:] if s else s


def _lc_first(s: str) -> str:
    s = (s or "").strip()
    # Non abbassare acronimi/sigle (es. «ATM», «RM»): solo se la parola non è tutta maiuscola.
    first = s.split(" ", 1)[0] if s else ""
    if first and first.isupper() and len(first) > 1:
        return s
    return s[:1].lower() + s[1:] if s else s


def _cong(parola: str) -> str:
    """Congiunzione eufonica: «ed» davanti a parola che inizia per «e», altrimenti «e»."""
    return "ed" if re.match(r"(?i)^\s*e", parola or "") else "e"


def _elenco_in_prosa(items: List[str], *, lc: bool = False) -> str:
    vals = [(_lc_first(i) if lc else i) for i in items if str(i).strip()]
    if not vals:
        return ""
    if len(vals) == 1:
        return vals[0]
    if len(vals) == 2:
        return f"{vals[0]} {_cong(vals[1])} {vals[1]}"
    return ", ".join(vals[:-1]) + f" {_cong(vals[-1])} {vals[-1]}"


def _vas_in_parole(vas: Any) -> Optional[str]:
    v = _num(vas)
    if v is None:
        return None
    if v <= 0:
        return "assente"
    if v <= 3:
        return "lieve"
    if v <= 6:
        return "moderata"
    if v <= 8:
        return "importante"
    return "severa"


def _phs_in_parole(phs: Any) -> Optional[str]:
    v = _num(phs)
    if v is None:
        return None
    if v <= 3:
        return "compromessa"
    if v <= 6:
        return "discreta"
    if v <= 8:
        return "buona"
    return "ottima"


def _to_int(v: Any) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def _problema_e_meta(desc: Any) -> bool:
    try:
        from core.assessment_filoni import descrizione_e_meta_non_problema

        return descrizione_e_meta_non_problema(str(desc or ""))
    except Exception:
        return bool(re.match(r"(?i)^\s*ipotesi\s+(?:di\s+lavoro|diagnostic)", str(desc or "")))


def _normalizza_testo_discorso(testo: str) -> str:
    discorso = re.sub(r"\s+", " ", (testo or "").strip())
    discorso = re.sub(r"\.\.+", ".", discorso)
    return discorso


def _append_blocco(blocchi: List[Dict[str, str]], titolo: str, frasi: List[str]) -> None:
    parti = [f.strip() for f in frasi if str(f or "").strip()]
    if not parti:
        return
    testo = _normalizza_testo_discorso(" ".join(parti))
    if testo:
        blocchi.append({"titolo": titolo, "testo": testo})


def blocchi_discorso_clinico(
    assessment: Dict[str, Any],
    soap: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Blocchi titolati per la «Sintesi interpretativa» in sezione A."""
    if not isinstance(assessment, dict):
        return []
    vi = assessment.get("valutazione_interpretativa")
    vi = vi if isinstance(vi, dict) else {}
    sintesi = str(vi.get("sintesi_interpretativa") or "").strip()

    # Inquadramento A: blocchi interpretativi (anche legacy soap_completa filtrati).
    fonte = str(vi.get("sintesi_fonte") or "").strip()
    if fonte in ("soap_completa", "inquadramento"):
        try:
            from core.assessment_sintesi_soap import normalizza_blocchi_sintesi_per_quadro_a

            raw_blocchi = normalizza_blocchi_sintesi_per_quadro_a(vi.get("sintesi_blocchi"))
        except Exception:
            raw_blocchi = []
            for b in vi.get("sintesi_blocchi") or []:
                if isinstance(b, dict) and b.get("titolo") and b.get("testo"):
                    tit = str(b.get("titolo") or "")
                    if re.search(r"(?i)^valutazione\s*\(a\)|^orientamento\s+terapeutico", tit):
                        continue
                    raw_blocchi.append({"titolo": tit, "testo": str(b.get("testo") or "")})
        if raw_blocchi:
            return raw_blocchi
        if sintesi:
            testo = sintesi if sintesi.endswith((".", "!", "?", "…")) else sintesi + "."
            return [{"titolo": "Inquadramento clinico", "testo": testo}]

    pc = assessment.get("problemi_clinici") or []
    if not isinstance(pc, list):
        pc = []
    attuali = _dedup(
        [
            _clean_desc(p.get("descrizione"))
            for p in pc
            if isinstance(p, dict)
            and p.get("tipo") == "attuale"
            and not _problema_e_meta(p.get("descrizione"))
        ]
    )
    pregressi = _dedup(
        [
            _clean_desc(p.get("descrizione"))
            for p in pc
            if isinstance(p, dict)
            and p.get("tipo") == "pregresso"
            and not _problema_e_meta(p.get("descrizione"))
        ]
    )

    snap = vi.get("snapshot_rete") if isinstance(vi.get("snapshot_rete"), dict) else {}

    blocchi: List[Dict[str, str]] = []
    apertura_generica = False

    sintesi_utile = bool(sintesi) and not re.match(
        r"(?i)^\s*il quadro attuale riguarda", sintesi
    )
    if sintesi_utile:
        _append_blocco(
            blocchi,
            "Inquadramento clinico",
            [sintesi if sintesi.endswith(".") else sintesi + "."],
        )

    carico_frasi: List[str] = []
    n_att = len(attuali)
    vas_w = _vas_in_parole(assessment.get("vas_medio"))
    phs_src = assessment.get("phs")
    if phs_src is None:
        phs_src = assessment.get("vah")
    phs_w = _phs_in_parole(phs_src)

    if n_att:
        capo = (
            f"Il quadro clinico attuale comprende {n_att} "
            + ("problematica clinica attiva" if n_att == 1 else "problematiche cliniche attive")
        )
        if vas_w:
            capo += f", con sintomi di intensità {vas_w} (VAS {assessment.get('vas_medio')}/10)"
        carico_frasi.append(capo + ".")
        if phs_w:
            carico_frasi.append(f"La salute percepita dal paziente è {phs_w} (PHS {phs_src}/10).")
    else:
        metr: List[str] = []
        if vas_w:
            metr.append(
                f"i sintomi riferiti hanno un'intensità {vas_w} (VAS {assessment.get('vas_medio')}/10)"
            )
        if phs_w:
            metr.append(f"la salute percepita dal paziente è {phs_w} (PHS {phs_src}/10)")
        if metr:
            carico_frasi.append(_cap_first("; ".join(metr)) + ".")
        elif not sintesi_utile:
            apertura_generica = True
            carico_frasi.append(
                "Il quadro clinico è in fase di valutazione iniziale sui distretti emersi in seduta."
            )
    _append_blocco(blocchi, "Carico clinico attuale", carico_frasi)

    esame_frasi: List[str] = []
    n_tc = _to_int(snap.get("nodi_tc_positivi"))
    pattern = str(snap.get("pattern_prevalente") or "").strip()
    if n_tc <= 0 and isinstance(soap, dict):
        obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
        ds = obj.get("disfunzioni_somatiche") if isinstance(obj.get("disfunzioni_somatiche"), list) else []
        n_tc = sum(
            1
            for d in ds
            if isinstance(d, dict) and _to_int((d.get("tart") or {}).get("T")) >= 1
        )
    if n_tc > 0:
        f = (
            f"All'esame manuale {n_tc} "
            + ("distretto presenta" if n_tc == 1 else "distretti presentano")
            + " segni di disfunzione somatica (tensione e ridotta mobilità dei tessuti)"
        )
        if pattern:
            f += f", con un coinvolgimento prevalentemente {_lc_first(pattern)}"
        esame_frasi.append(f + ".")
    _append_blocco(blocchi, "Riscontri obiettivi", esame_frasi)

    anam_frasi: List[str] = []
    if pregressi:
        n_pre = len(pregressi)
        if n_pre >= 2:
            campioni = [_lc_first(_clean_desc(p)) for p in pregressi[:4]]
            campioni = [c for c in campioni if c]
            if campioni:
                coda_extra = " e altri fattori di contesto" if n_pre > len(campioni) else ""
                anam_frasi.append(
                    "Sul piano anamnestico concorrono filoni come "
                    + _elenco_in_prosa(campioni, lc=True)
                    + coda_extra
                    + ", da considerare nel mantenimento del quadro."
                )
            else:
                anam_frasi.append(
                    "Sul piano anamnestico concorrono "
                    + (
                        "un fattore di contesto pregresso"
                        if n_pre == 1
                        else f"{n_pre} fattori di contesto pregressi"
                    )
                    + " (dettaglio nel contesto storico), da considerare nel mantenimento del quadro."
                )
        else:
            anam_frasi.append(
                "Sul piano anamnestico concorrono "
                + _elenco_in_prosa([_lc_first(_clean_desc(pregressi[0]))], lc=True)
                + ", da considerare nel mantenimento del quadro."
            )
    _append_blocco(blocchi, "Contesto anamnestico", anam_frasi)

    ipotesi_frasi: List[str] = []
    ipotesi_src = vi.get("ipotesi_sintesi")
    if not (isinstance(ipotesi_src, list) and ipotesi_src):
        ipotesi_src = assessment.get("ipotesi_diagnostiche")
    if isinstance(ipotesi_src, str):
        ipotesi_src = [ipotesi_src]
    ipotesi = _dedup(
        [
            pulisci_testo_ipotesi(x)
            for x in (ipotesi_src or [])
            if pulisci_testo_ipotesi(x)
        ]
    )
    if ipotesi:
        corpi = [_lc_first(x) for x in ipotesi[:2]]
        if len(corpi) == 1:
            ipotesi_frasi.append(f"Sul piano interpretativo, {corpi[0]}.")
        else:
            ipotesi_frasi.append(
                f"Sul piano interpretativo emergono {_elenco_in_prosa(corpi, lc=True)}."
            )
    _append_blocco(blocchi, "Ipotesi di lavoro", ipotesi_frasi)

    coda_frasi: List[str] = []
    prior = str(assessment.get("priorita_clinica") or "").strip()
    urg = str(assessment.get("urgenza_valutazione") or "").strip()
    coda: List[str] = []
    if prior:
        coda.append(f"priorità clinica {_lc_first(prior)}")
    if urg and urg.lower() != "routine":
        coda.append(f"urgenza {_lc_first(urg)}")
    if coda:
        coda_frasi.append(_cap_first(_elenco_in_prosa(coda)) + ".")

    trend = assessment.get("trend_evolutivo")
    if isinstance(trend, list):
        trend = " ".join(str(x) for x in trend)
    trend = str(trend or "").strip()
    if trend:
        coda_frasi.append(f"Andamento rispetto alle sedute precedenti: {_lc_first(trend)}.")
    _append_blocco(blocchi, "Priorità e andamento", coda_frasi)

    if apertura_generica and len(blocchi) <= 1:
        return []

    return blocchi


def componi_discorso_clinico(
    assessment: Dict[str, Any],
    soap: Optional[Dict[str, Any]] = None,
) -> str:
    """Discorso clinico in prosa (più frasi) per il «Quadro clinico» della A.

    Regole generali (valide per qualsiasi colloquio):
      1. apertura sul quadro attuale (problemi P1 in prosa, o sintesi CMR);
      2. intensità sintomi (VAS) e salute percepita (PHS) tradotte in parole;
      3. riscontri dell'esame O (distretti con disfunzione somatica e pattern);
      4. contesto anamnestico (pregressi rilevanti) come fattori di mantenimento;
      5. ipotesi di lavoro, priorità/urgenza ed eventuale andamento.
    Ritorna stringa vuota se non c'è materiale sufficiente.
    """
    blocchi = blocchi_discorso_clinico(assessment, soap)
    if not blocchi:
        return ""
    return _normalizza_testo_discorso(" ".join(b["testo"] for b in blocchi))
