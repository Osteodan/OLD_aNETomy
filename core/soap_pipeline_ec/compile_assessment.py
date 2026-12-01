# -*- coding: utf-8 -*-
"""
Assessment EC deterministico — indipendente da codici ICD LLM.

Costruisce filo rosso, ipotesi e filoni per sistema da:
- Step1 normalizzato (sintomi, ragionamento terapista)
- Sezione O (disfunzioni somatiche / note esame)
- S compilata (lead breve, no dump intero)
- Scaffold evidence-gated da S/O/problemi se inventario thin (enrich, non gate)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.soap_pipeline_ec.text_quality import (
    frase_incompleta,
    pulisci_testo_clinico,
    reperto_negato,
    tronca_all_ultimo_punto_valido,
)

_RX_STUB_FILO = re.compile(
    r"(?i)^\s*(?:"
    r"prima\s+visita\s*:\s*filoni\s+clinici\s+da\s+confermare|"
    r"inquadramento\s+clinico\s+da\s+confermare|"
    r"classificazione\s+icd/?icf\s*:\s*\d+\s+voc"
    r")"
)

# Domini clinici corpus-general → (chiave famiglia, etichetta prosa, regex su testo)
_DOMAIN_SPECS: Tuple[Tuple[str, str, "re.Pattern[str]"], ...] = (
    (
        "spalla",
        "spalla",
        re.compile(r"(?i)\bspall\w*|cuffia|glen[oa]|sovraspinat|crepit"),
    ),
    (
        "cervicale",
        "rachide cervicale",
        re.compile(
            r"(?i)cervic\w*|collo\b|vertigin\w*|instabilit\w*|"
            r"manipolazion\w*\s+cervic|protrusion\w*\s+cervic|"
            r"ritardo\s+visiv|pressione\s+temporal|vestibol"
        ),
    ),
    (
        "atm",
        "ATM/mandibola",
        re.compile(r"(?i)\batm\b|mandibol\w*|masticaz|brux|digrign|temporomandib"),
    ),
    (
        "lombare",
        "rachide lombare",
        re.compile(r"(?i)lombar\w*|lombo|dorsalg|schien\w*"),
    ),
    (
        "mano",
        "arto superiore (mano/parestesie)",
        re.compile(r"(?i)\bman[oi]\b|parestes|formicol"),
    ),
    (
        "ginocchio",
        "ginocchio",
        re.compile(r"(?i)ginocch\w*"),
    ),
    (
        "anca",
        "anca/coxo-femorale",
        re.compile(r"(?i)\banca\b|coxo.?fem|protesi\s+(?:d[''])?anca"),
    ),
)


def _lead_da_descrizione(desc: str) -> str:
    s = str(desc or "").strip()
    if not s:
        return ""

    patterns = (
        r"(?is)come\s+motivo\s+di\s+consulto\s+riferisce\s+(.+?)(?:\.\s*(?:\n|$)|\Z)",
        r"(?is)(?:la\s+paziente|il\s+paziente)\s+si\s+presenta\s+per\s+(.+?)(?:\.\s+|\n|\Z)",
        r"(?is)^viene\s+per\s+(.+?)(?:\.\s+|\n|\Z)",
        r"(?is)^(?:paziente\s+)?riferisce\s+(?:persistente\s+)?(.+?)(?:\.\s+|\n|\Z)",
    )
    for pat in patterns:
        m = re.search(pat, s)
        if not m:
            continue
        lead = tronca_all_ultimo_punto_valido(pulisci_testo_clinico(m.group(1).strip()))
        lead = re.split(
            r"(?i)\s+-\s+(?:cervicale|lombare|spalla|mano|masticazione)\s*:", lead
        )[0]
        lead = tronca_all_ultimo_punto_valido(lead.strip())
        if lead and not frase_incompleta(lead) and not reperto_negato(lead):
            return lead

    # Canone narrativo: prima frase/paragrafo senza bullet
    first = ""
    for block in re.split(r"\n\s*\n", s):
        line = (block or "").strip().split("\n")[0].strip()
        if not line or line.startswith("-") or line.startswith("•"):
            continue
        first = line
        break
    if not first:
        return ""
    # Una o due frasi, senza coda dump
    parts = re.split(r"(?<=[.!?])\s+", first)
    lead = " ".join(parts[:2]).strip()
    lead = tronca_all_ultimo_punto_valido(pulisci_testo_clinico(lead))
    if len(lead) > 320:
        lead = _tronca_parola(lead, 300)
    if lead and not frase_incompleta(lead) and not reperto_negato(lead):
        return lead
    return ""


def _tronca_parola(s: str, n: int) -> str:
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].strip(" -–—:;,.")
    return (cut + "…") if cut else s[:n].strip()


def _lc_join(bits: List[str]) -> str:
    vals = [b for b in bits if str(b).strip()]
    if not vals:
        return ""
    if len(vals) == 1:
        return vals[0]
    if len(vals) == 2:
        return f"{vals[0]} e {vals[1]}"
    return ", ".join(vals[:-1]) + f" e {vals[-1]}"


def _domains_from_text(blob: str) -> List[str]:
    t = str(blob or "")
    out: List[str] = []
    for key, _lab, rx in _DOMAIN_SPECS:
        if rx.search(t) and key not in out:
            out.append(key)
    return out


def _label_domain(key: str) -> str:
    for k, lab, _rx in _DOMAIN_SPECS:
        if k == key:
            return lab
    return key


def _concomitanti_narrativi(normalized: Dict[str, Any]) -> str:
    """Frase unica sui domini secondari (niente etichette bullet)."""
    bits: List[str] = []
    seen: Set[str] = set()
    for sym in normalized.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        dom = str(sym.get("dominio") or "").lower()
        term = pulisci_testo_clinico(
            str(sym.get("terminologia_clinica") or sym.get("voce_paziente") or "")
        )
        if not term or reperto_negato(term) or frase_incompleta(term):
            continue
        k = term.lower()[:60]
        if k in seen:
            continue
        seen.add(k)
        if "cervic" in dom:
            continue  # già nel lead se motivo cervicale
        if "lomb" in dom:
            bits.append(
                f"lombalgia/dorsalgia ({term[0].lower() + term[1:] if term[0].isupper() else term})"
            )
        elif "spalla" in dom:
            lato = str(sym.get("lato") or "").strip()
            lab = f"spalla {lato}".strip() if lato else "spalla"
            bits.append(f"fastidio alla {lab}")
        elif "mano" in dom or "parestes" in term.lower():
            lato = str(sym.get("lato") or "").strip()
            lab = f"mano {lato}".strip() if lato else "arto superiore"
            bits.append(f"parestesie a livello di {lab}")
        elif "mastic" in dom or "atm" in dom or "mandib" in dom:
            bits.append("discomfort alla masticazione / ATM")
        elif "anca" in dom:
            bits.append("interessamento coxo-femorale riferito")
        elif "vertig" in term.lower() or "instab" in term.lower():
            bits.append(term[0].lower() + term[1:] if term[0].isupper() else term)
        if len(bits) >= 4:
            break
    if not bits:
        return ""
    if len(bits) == 1:
        return f"In concomitante riferisce {bits[0]}."
    return f"In concomitante riferisce {', '.join(bits[:-1])} e {bits[-1]}."


def _concomitanti_da_s_prosa(desc: str, lead: str) -> str:
    """Se manca inventario Step1, ricava concomitanti dalla prosa S (evidence-gated)."""
    s = str(desc or "").strip()
    if not s:
        return ""
    # Frasi tipiche di concomitanti
    for pat in (
        r"(?is)riferisce\s+inoltre\s+(.+?)(?:\.\s+[A-ZÀÈÉÌÒÙ]|\.\s*$|\n\n)",
        r"(?is)a\s+questi\s+si\s+associano\s+(.+?)(?:\.\s+[A-ZÀÈÉÌÒÙ]|\.\s*$|\n\n)",
        r"(?is)completa\s+il\s+quadro\s+(.+?)(?:\.\s*$|\n\n)",
    ):
        m = re.search(pat, s)
        if m:
            frag = tronca_all_ultimo_punto_valido(pulisci_testo_clinico(m.group(1).strip()))
            if frag and len(frag) >= 20 and not frase_incompleta(frag):
                frag = _tronca_parola(frag, 280)
                body = frag[0].lower() + frag[1:] if frag[0].isupper() else frag
                body = body.rstrip(".")
                return f"In concomitante riferisce {body}."

    # Domini attestati oltre il lead
    lead_doms = set(_domains_from_text(lead))
    all_doms = _domains_from_text(s)
    extra = [d for d in all_doms if d not in lead_doms]
    if not extra:
        return ""
    labs = [_label_domain(d) for d in extra[:4]]
    return f"In concomitante emergono anche {_lc_join(labs)}."


def _nodi_da_objective(obj: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        n = str(d.get("nodo_specifico") or d.get("nodo") or "").strip()
        if n:
            out.append(n)
    return out


def _distretti_o(obj: Dict[str, Any]) -> List[str]:
    """Distretti O da DS / note (spalla, ATM, cervicale…), non solo C1–C7."""
    labs: List[str] = []
    seen: Set[str] = set()

    def _add(lab: str) -> None:
        k = re.sub(r"\s+", " ", lab.lower()).strip()
        if not k or k in seen:
            return
        seen.add(k)
        labs.append(lab)

    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        dist = str(d.get("distretto_osservazione") or d.get("distretto") or "").strip()
        nodo = str(d.get("nodo_specifico") or d.get("nodo") or "").strip()
        blob = f"{dist} {nodo} {d.get('note') or ''}"
        if re.search(r"(?i)spalla|glen[oa]|cuffia|scapolo", blob):
            _add("spalla")
        if re.search(r"(?i)atm|temporomandib|mandibol", blob):
            _add("ATM/mandibola")
        if re.search(r"(?i)cervic|collo\b|C[1-7]\b", blob):
            _add("rachide cervicale")
        if re.search(r"(?i)lombar|L[1-5]\b|sacro", blob):
            _add("rachide lombare")
        if re.match(r"(?i)^C[1-7]$", nodo):
            _add("rachide cervicale")
        if re.match(r"(?i)^L[1-5]$|^Sacro$", nodo):
            _add("rachide lombare")

    oxe = obj.get("osservazioni_esame")
    if isinstance(oxe, list):
        blob_o = " ".join(str(x) for x in oxe)
    else:
        blob_o = str(oxe or "")
    lim = obj.get("limitazioni_funzionali")
    if isinstance(lim, list):
        blob_o += " " + " ".join(str(x) for x in lim)
    else:
        blob_o += " " + str(lim or "")
    for key, lab, rx in _DOMAIN_SPECS:
        if rx.search(blob_o):
            _add(lab if key != "atm" else "ATM/mandibola")
    return labs[:6]


def _norm_key(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").strip().lower())
    return t.rstrip(" .;,:")


def _filone_family_key(text: str) -> str:
    """Collassa filoni canned / near-dup (stesso distretto clinico)."""
    t = _norm_key(text)
    # ATM/brux distinto da cervicale/vestibolare (stesso sistema, filoni diversi)
    if re.search(r"\batm\b|mandib|brux|mastic|temporomandib|cranio.?mandib", t):
        if not re.search(r"vertig|instabilit|vestibol|manipolazion|cervic", t):
            return "fam:atm_brux"
    if re.search(r"cervic|vertig|instabilit|vestibol|post-?manip|collo\b", t):
        return "fam:cervicale"
    if re.search(r"assiale|lombare|dorsale", t) and re.search(
        r"sollecit|biomeccan|carico|rachide", t
    ):
        return "fam:assiale"
    if re.search(r"arto\s+superiore|spalla|mano|cuffia", t):
        return "fam:arto_sup"
    if re.search(r"arto\s+inferiore|anca|ginocch|coxo", t):
        return "fam:arto_inf"
    return t[:80]


def _filoni_dominio(normalized: Dict[str, Any]) -> List[str]:
    filoni: List[str] = []
    seen: Set[str] = set()
    domini_blob = " ".join(
        str(s.get("dominio") or "") + " " + str(s.get("terminologia_clinica") or "")
        for s in (normalized.get("sintomi_attuali") or [])
        if isinstance(s, dict)
    ).lower()
    candidates: List[str] = []
    if re.search(r"cervic|vertig|instabil|vestibol|collo", domini_blob) or re.search(
        r"mastic|atm|brux", domini_blob
    ):
        candidates.append(
            "Componente cervico-cranio-mandibolare (sintomi riferiti + reperti obiettivi se presenti)"
        )
    if "lomb" in domini_blob or "schiena" in domini_blob:
        candidates.append("Sollecitazione biomeccanica assiale lombare/dorsale")
    if "spalla" in domini_blob or "mano" in domini_blob or "cuffia" in domini_blob:
        candidates.append("Disturbo arto superiore (spalla/mano) in quadro concomitante")
    if "ginocch" in domini_blob or "anca" in domini_blob:
        candidates.append("Compromissione funzionale arto inferiore")
    for c in candidates:
        k = _filone_family_key(c)
        if k not in seen:
            seen.add(k)
            filoni.append(c)
    return filoni


def _filoni_da_s_o(
    desc_s: str,
    obj: Dict[str, Any],
    problemi: List[Any],
) -> List[str]:
    """Scaffold filoni da atomi S/O/problemi se inventario Step1 assente/thin."""
    blob = desc_s
    for p in problemi or []:
        if isinstance(p, dict):
            blob += " " + str(p.get("descrizione") or "")
        else:
            blob += " " + str(p)
    for d in obj.get("disfunzioni_somatiche") or []:
        if isinstance(d, dict):
            blob += " " + str(d.get("distretto_osservazione") or "")
            blob += " " + str(d.get("nodo_specifico") or d.get("nodo") or "")
    keys = _domains_from_text(blob)
    out: List[str] = []
    mapping = {
        "cervicale": (
            "Componente cervico-vestibolare / post-manipolazione cervicale "
            "(sintomi riferiti di instabilità/vertigini se attestati)"
        ),
        "spalla": "Disturbo spalla (dolore/limitazione) in quadro concomitante",
        "atm": "Componente ATM/bruxismo in quadro cranio-mandibolare",
        "lombare": "Sollecitazione biomeccanica assiale lombare/dorsale",
        "mano": "Parestesie / arto superiore in quadro concomitante",
        "ginocchio": "Compromissione funzionale ginocchio",
        "anca": "Interessamento coxo-femorale",
    }
    # Solo se il testo attesta davvero i marker (già filtrato da _domains_from_text)
    for k in keys:
        # Cervical: evita label «post-manip» se non attestata
        if k == "cervicale" and not re.search(
            r"(?i)manipolazion\w*|vertigin|instabilit|vestibol|ritardo\s+visiv|"
            r"pressione\s+temporal|cervic",
            blob,
        ):
            continue
        if k == "cervicale" and not re.search(r"(?i)manipolazion", blob):
            text = (
                "Componente cervico-craniale (sintomi cervicali/vestibolari riferiti "
                "se presenti in S)"
            )
        else:
            text = mapping.get(k)
        if text:
            out.append(text)
    return out[:6]


def _filoni_per_sistema(normalized: Dict[str, Any], desc_s: str = "") -> Dict[str, List[str]]:
    buckets: Dict[str, List[str]] = {}
    seen: Set[str] = set()

    def _add(sys_key: str, text: str) -> None:
        t = tronca_all_ultimo_punto_valido(pulisci_testo_clinico(str(text or "").strip()))
        if not t or frase_incompleta(t) or reperto_negato(t):
            return
        k = re.sub(r"\s+", " ", t.lower())[:100]
        if k in seen:
            return
        seen.add(k)
        buckets.setdefault(sys_key, []).append(t)

    for sym in normalized.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        dom = str(sym.get("dominio") or "").lower()
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("terminologia_clinica", "voce_paziente")
        ).strip()
        if not blob:
            continue
        if "cervic" in dom or "collo" in dom or "vertig" in blob.lower():
            _add("Cefalico-cervicale / ATM", blob)
        elif "mastic" in dom or "mascell" in dom or "atm" in dom:
            _add("Cefalico-cervicale / ATM", blob)
        elif "lomb" in dom or "dors" in dom:
            _add("Assiale (dorsale-lombare-sacrale)", blob)
        elif "spalla" in dom or "mano" in dom:
            _add("Periferico superiore", blob)
        elif "ginocch" in dom or "anca" in dom or "pied" in dom:
            _add("Pelvico-coxofemorale", blob)

    # Fallback da prosa S se buckets vuoti
    if not buckets and desc_s:
        for key in _domains_from_text(desc_s):
            lab = _label_domain(key)
            if key in ("cervicale", "atm"):
                _add("Cefalico-cervicale / ATM", lab)
            elif key == "lombare":
                _add("Assiale (dorsale-lombare-sacrale)", lab)
            elif key in ("spalla", "mano"):
                _add("Periferico superiore", lab)
            elif key in ("ginocchio", "anca"):
                _add("Pelvico-coxofemorale", lab)

    return {k: v[:8] for k, v in buckets.items() if v}


def _is_sintesi_thin(sintesi: str) -> bool:
    t = str(sintesi or "").strip()
    if not t:
        return True
    if _RX_STUB_FILO.search(t):
        return True
    # Solo conteggio ICD senza lettura clinica
    if re.fullmatch(r"(?i)\s*classificazione\s+icd/?icf\s*:\s*\d+\s+voci[^.]*\.?\s*", t):
        return True
    if len(t) < 60 and "quadro" not in t.lower() and "filone" not in t.lower():
        return True
    return False


def _bridge_interpretativo(
    desc_s: str,
    distretti_o: List[str],
    domini: List[str],
    smart: Optional[Dict[str, Any]] = None,
    *,
    apr_hint: str = "",
) -> str:
    """Frase di lettura clinica che collega filoni attestati (niente invenzioni)."""
    bits: List[str] = []
    blob = desc_s.lower()

    if "spalla" in domini and ("cervicale" in domini or "atm" in domini):
        bits.append(
            "quadro multi-distrettuale con spalla e componente cervico-cranio-mandibolare "
            "documentate in S"
        )
    elif len(domini) >= 2:
        labs = [_label_domain(d) for d in domini[:4]]
        bits.append(f"filoni concomitanti su {_lc_join(labs)}")

    # Onset / trigger evidence-gated
    if re.search(r"(?i)sollevat\w*.{0,40}pes[oa]|pes[oa].{0,40}sollevat", blob):
        if "spalla" in domini:
            bits.append("onset spalla temporalmente legato a sollevamento di un peso riferito")
    if re.search(r"(?i)dopo\s+(?:un['']?\s*)?(?:incidente|trauma|caduta)", blob):
        bits.append("decorso post-traumatico riferito in anamnesi attuale")

    if re.search(r"(?i)manipolazion\w*.{0,40}cervic|cervic.{0,40}manipolazion", blob):
        if re.search(
            r"(?i)vertigin|instabilit|vestibol|ritardo\s+visiv|pressione\s+(?:temporal|alla\s+testa)|"
            r"sballament|ubriac",
            blob,
        ):
            bits.append(
                "sintomi vestibolari/sensoriali temporalmente legati a manipolazione cervicale "
                "riferita"
            )
        else:
            bits.append("peggioramento cervicale dopo manipolazione riferita")

    # Path of care attestato
    path_bits: List[str] = []
    if re.search(r"(?i)fisioterap", blob):
        path_bits.append("fisioterapia")
    if re.search(r"(?i)ortopedic", blob):
        path_bits.append("ortopedico")
    if re.search(r"(?i)\b(?:rm|risonanza|eco(?:grafia)?|rx)\b", blob):
        path_bits.append("imaging")
    if path_bits:
        bits.append(f"percorso di cure già intrapreso ({_lc_join(path_bits[:3])})")

    if apr_hint:
        bits.append(
            "anamnesi remota rilevante: "
            + (apr_hint[0].lower() + apr_hint[1:] if apr_hint[0].isupper() else apr_hint)
        )

    if distretti_o:
        bits.append(
            f"all'esame obiettivo reperti su {_lc_join(distretti_o[:4])}"
        )

    # Smart scheda: usa interpretazione solo se corta e non inventa oltre S
    if isinstance(smart, dict):
        inter = str(smart.get("interpretazione") or "").strip()
        if inter and 40 <= len(inter) <= 280 and not re.search(
            r"(?i)potrebbe essere correlato a patologie", inter
        ):
            inter_l = inter.lower()
            if any(_label_domain(d).split("/")[0].lower()[:5] in inter_l for d in domini) or any(
                x.lower()[:5] in inter_l for x in distretti_o
            ):
                bits.append(inter.rstrip("."))

    if not bits:
        return ""
    uniq: List[str] = []
    seen: Set[str] = set()
    for b in bits[:5]:
        k = _norm_key(b)[:80]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(b)
    return "In sintesi interpretativa: " + "; ".join(uniq) + "."


def _osservazioni_per_filone(
    desc_s: str,
    domini: List[str],
    distretti_o: List[str],
    apr_hint: str = "",
) -> List[str]:
    """Una riga di lettura per filone attestato (evidence-gated, no invenzioni)."""
    blob = str(desc_s or "")
    low = blob.lower()
    out: List[str] = []
    for key in domini[:5]:
        lab = _label_domain(key)
        if key == "spalla":
            detail = "dolore/limitazione"
            if re.search(r"(?i)sollevat\w*.{0,40}pes|pes.{0,40}sollevat|crepit", low):
                detail = "dolore/limitazione con onset da carico/sollevamento attestato"
            if any("spalla" in d.lower() for d in distretti_o):
                detail += "; reperti O su spalla in seduta"
            out.append(f"{lab.capitalize()}: {detail}.")
        elif key == "cervicale":
            detail = "sintomi cervicali/cervico-craniali riferiti"
            if re.search(r"(?i)manipolazion", low):
                detail = "peggioramento post-manipolazione cervicale con sintomi sensoriali/vestibolari se attestati"
            out.append(f"Cervicale / vestibolare: {detail}.")
        elif key == "atm":
            detail = "discomfort ATM/masticazione"
            if re.search(r"(?i)brux|digrign|bite", low) or re.search(
                r"(?i)brux|digrign|bite", apr_hint
            ):
                detail = "ATM/bruxismo (bite o digrignamento se in APR/S)"
            if any("atm" in d.lower() or "mandib" in d.lower() for d in distretti_o):
                detail += "; reperti O su ATM/mandibola"
            out.append(f"ATM/mandibola: {detail}.")
        elif key == "lombare":
            out.append("Rachide lombare: dolore/limitazione funzionale attestata in S.")
        elif key == "ginocchio":
            out.append("Ginocchio: dolore/limitazione attestata in S.")
        elif key == "mano":
            out.append("Arto superiore/parestesie: sintomi riferiti in S.")
        elif key == "anca":
            out.append("Anca/coxo-femorale: interessamento riferito in S.")
    if apr_hint and len(out) >= 1:
        out.append(
            "APR: "
            + (apr_hint[0].lower() + apr_hint[1:] if apr_hint[0].isupper() else apr_hint)
            + " (contesto, non focus primario se remoto)."
        )
    return out[:6]


def _narrativa_evolutiva(soap: Dict[str, Any]) -> List[str]:
    """Filo rosso da analisi_evolutiva (follow-up), senza inventare correlazioni."""
    ae = soap.get("analisi_evolutiva")
    if not isinstance(ae, dict):
        return []
    conf = ae.get("confronto_sintomi")
    if not isinstance(conf, dict):
        return []
    paragrafi: List[str] = []
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    pc = ass.get("problemi_clinici") if isinstance(ass.get("problemi_clinici"), list) else []
    ip = ass.get("ipotesi_diagnostiche") if isinstance(ass.get("ipotesi_diagnostiche"), list) else []

    attuali: List[str] = []
    for p in pc:
        if isinstance(p, dict) and str(p.get("tipo") or "attuale").lower() == "attuale":
            d = str(p.get("descrizione") or "").split("| O:")[0].strip()
            if d:
                attuali.append(d)
    for x in ip:
        t = str(x or "").strip().lstrip("- ").strip()
        if t and t.lower() not in {a.lower() for a in attuali}:
            attuali.append(t)
    if attuali:
        paragrafi.append(
            "Seduta evolutiva: filoni attuali — " + _lc_join(attuali[:4]) + "."
        )
    else:
        paragrafi.append("Seduta evolutiva: aggiornamento sui filoni già in carico.")

    def _list_bucket(key: str, lead: str) -> None:
        raw = conf.get(key)
        if not isinstance(raw, list) or not raw:
            return
        items = [str(x).strip() for x in raw if str(x).strip()][:3]
        if items:
            paragrafi.append(f"{lead}: {_lc_join(items)}.")

    _list_bucket("migliorati", "In miglioramento")
    _list_bucket("peggiorati", "In peggioramento")
    _list_bucket("invariati", "Invariati")
    _list_bucket("nuovi_emersi", "Nuovi filoni")
    return paragrafi


def _enrich_problemi_da_domini(
    problemi: List[Dict[str, Any]],
    domini: List[str],
    desc_s: str,
) -> List[Dict[str, Any]]:
    """Se problemi_clinici omette un dominio attestato in S, aggiunge filone descrittivo."""
    out = [dict(p) for p in problemi if isinstance(p, dict)]
    blob_pc = " ".join(str(p.get("descrizione") or "") for p in out).lower()
    max_n = 0
    for p in out:
        try:
            max_n = max(max_n, int(p.get("problema_n") or 0))
        except (TypeError, ValueError):
            pass

    labels = {
        "spalla": "Dolore/limitazione alla spalla",
        "cervicale": "Quadro cervicale / sintomi vestibolari post-manipolazione"
        if re.search(r"(?i)manipolazion", desc_s)
        else "Quadro cervicale / sintomi cervico-craniali",
        "atm": "Disfunzione ATM / bruxismo",
        "lombare": "Dolore/limitazione lombare",
        "mano": "Parestesie arto superiore",
        "ginocchio": "Dolore/limitazione ginocchio",
        "anca": "Interessamento anca/coxo-femorale",
    }
    markers = {
        "spalla": r"spall|cuffia|glen",
        "cervicale": r"cervic|vertig|instabil|vestibol|collo",
        "atm": r"atm|mandib|brux|mastic",
        "lombare": r"lombar|lombo",
        "mano": r"\bman[oi]\b|parestes|formicol",
        "ginocchio": r"ginocch",
        "anca": r"\banca\b|coxo",
    }
    for key in domini:
        rx = markers.get(key)
        if not rx or re.search(rx, blob_pc, re.I):
            continue
        lab = labels.get(key)
        if not lab:
            continue
        max_n += 1
        out.append(
            {
                "problema_n": max_n,
                "descrizione": lab,
                "tipo": "attuale",
                "stato_evolutivo": "non_valutabile",
                "nota": "Scaffold deterministico da domini S/O (enrich A)",
            }
        )
        blob_pc += " " + lab.lower()
    return out


def compile_assessment_ec(
    soap: Dict[str, Any],
    normalized: Dict[str, Any],
    *,
    codici: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Popola/rafforza Assessment senza dipendere da codici ICD.
    Se codici presenti, aggiunge solo metadati leggeri (conteggio), non rewrite.
    Enrich: se Filo rosso è stub/thin ma S/O/problemi hanno materiale → scaffold.
    """
    out = dict(soap) if isinstance(soap, dict) else {}
    ass = dict(out.get("assessment") or {}) if isinstance(out.get("assessment"), dict) else {}
    sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
    obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
    n = normalized if isinstance(normalized, dict) else {}
    desc_s = str(sub.get("descrizione_sintomi") or "")
    smart = out.get("_smart_scheda") if isinstance(out.get("_smart_scheda"), dict) else None

    # Evolutiva: priorità al confronto strutturato
    evo_pars = _narrativa_evolutiva(out)
    if evo_pars:
        n_icd = len(codici) if isinstance(codici, list) else 0
        if n_icd:
            evo_pars.append(f"Classificazione ICD/ICF: {n_icd} voci in codifica.")
        vi = ass.get("valutazione_interpretativa")
        if not isinstance(vi, dict):
            vi = {}
        vi["sintesi_interpretativa"] = tronca_all_ultimo_punto_valido(" ".join(evo_pars))
        ass["valutazione_interpretativa"] = vi
        ass.setdefault("problemi_clinici", [])
        ass.setdefault(
            "categorizzazione_sintomi", {"risolti": [], "persistenti": [], "nuovi": []}
        )
        if not str(ass.get("priorita_clinica") or "").strip():
            ass["priorita_clinica"] = "media"
        if not str(ass.get("livello_certezza_globale") or "").strip():
            ass["livello_certezza_globale"] = "basso"
        out["assessment"] = ass
        out["_assessment_ec_compiled"] = True
        return out

    filoni = list(ass.get("ipotesi_diagnostiche") or [])
    filoni_seen: Set[str] = set()
    for x in filoni:
        if str(x).strip():
            filoni_seen.add(_filone_family_key(str(x)))

    strat = str(n.get("strategia_terapeutica") or "").strip()

    for r in n.get("ragionamento_terapista") or []:
        t = str(r or "").strip()
        if not t:
            continue
        fk = _filone_family_key(t)
        if fk in filoni_seen:
            continue
        filoni.append(t)
        filoni_seen.add(fk)

    for f in _filoni_dominio(n):
        fk = _filone_family_key(f)
        if fk in filoni_seen:
            continue
        filoni.append(f)
        filoni_seen.add(fk)

    pc_in = ass.get("problemi_clinici")
    pc_list: List[Dict[str, Any]] = (
        [p for p in pc_in if isinstance(p, dict)] if isinstance(pc_in, list) else []
    )

    # Scaffold filoni da S/O: aggiungi famiglie dominio mancanti (dedupe), anche se già ci sono 1–2 ipotesi LLM
    for f in _filoni_da_s_o(desc_s, obj if isinstance(obj, dict) else {}, pc_list):
        fk = _filone_family_key(f)
        if fk in filoni_seen:
            continue
        filoni.append(f)
        filoni_seen.add(fk)

    ass["ipotesi_diagnostiche"] = [f for f in filoni if f][:8]
    ass["osservazioni_generiche"] = []

    # Dedupe problemi_clinici
    if pc_list:
        pc_out: List[Dict[str, Any]] = []
        pc_seen: Set[str] = set()
        for p in pc_list:
            desc = str(p.get("descrizione") or "").strip()
            if not desc:
                continue
            fk = _filone_family_key(desc)
            nk = re.sub(r"\s+", " ", desc.lower()).strip().rstrip(" .;,:")[:100]
            if fk in pc_seen or nk in pc_seen:
                continue
            pc_seen.add(fk)
            pc_seen.add(nk)
            pc_out.append(dict(p))
        pc_list = pc_out

    lead = _lead_da_descrizione(desc_s)
    nodi = _nodi_da_objective(obj if isinstance(obj, dict) else {})
    cerv = [x for x in nodi if re.match(r"(?i)^C[1-7]$", x)]
    assiali = [x for x in nodi if re.match(r"(?i)^L[1-5]$|^Sacro$", x)]
    distretti_o = _distretti_o(obj if isinstance(obj, dict) else {})

    domini = _domains_from_text(desc_s)
    for p in pc_list:
        domini.extend(_domains_from_text(str(p.get("descrizione") or "")))
    # unique preserve order
    seen_d: Set[str] = set()
    domini_u: List[str] = []
    for d in domini:
        if d not in seen_d:
            seen_d.add(d)
            domini_u.append(d)
    domini = domini_u

    # Enrich problemi: aggiungi ogni dominio S/O assente (anche se già 2 problemi LLM)
    if len(domini) >= 2:
        pc_list = _enrich_problemi_da_domini(pc_list, domini, desc_s)
    ass["problemi_clinici"] = pc_list

    paragrafi: List[str] = []
    if lead:
        p1 = (
            f"Quadro di accesso: {lead[0].lower() + lead[1:] if lead[0].isupper() else lead}"
        )
        if not p1.endswith("."):
            p1 += "."
        paragrafi.append(p1)
    elif n.get("_motivo_lead"):
        ml = tronca_all_ultimo_punto_valido(str(n.get("_motivo_lead") or ""))
        if ml and not frase_incompleta(ml):
            paragrafi.append(
                f"Quadro di accesso: {ml[0].lower() + ml[1:] if ml[0].isupper() else ml}."
            )
    elif pc_list:
        # Fallback: primo problema attuale
        for p in pc_list:
            if str(p.get("tipo") or "attuale").lower() != "attuale":
                continue
            d = str(p.get("descrizione") or "").split("| O:")[0].strip()
            if d:
                paragrafi.append(f"Quadro di accesso: {d[0].lower() + d[1:] if d[0].isupper() else d}.")
                break

    conc = _concomitanti_narrativi(n)
    if not conc:
        conc = _concomitanti_da_s_prosa(desc_s, lead)
    if conc:
        paragrafi.append(conc)

    apr_hint = ""
    for it in n.get("timeline_anamnesi") or []:
        if not isinstance(it, dict):
            continue
        ev = str(it.get("terminologia_clinica") or it.get("evento") or "").strip()
        if re.search(r"(?i)trauma\s+cran|protesi|anca|scafoide|spalla", ev):
            apr_hint = ev
            break
    if not apr_hint:
        storia = str(sub.get("storia_clinica") or "")
        # Solo bullet/frasi APR pulite — niente coda dialogo ASR
        for line in storia.splitlines():
            line = line.strip().lstrip("-•* ").strip()
            if not line or len(line) < 12:
                continue
            if re.search(
                r"(?i)^(trauma\s+cran|protesi|frattura|intervento|nevrite|neurite)",
                line,
            ):
                # Taglia coda dialogica («Ah il referto…»)
                line = re.split(
                    r"(?i)\s+(?:Ah\b|No\b|Il\s+referto|\[Paziente\]|Ok\b)",
                    line,
                    maxsplit=1,
                )[0].strip(" .;,-")
                if line and not re.search(r"(?i)\b(?:referto|dischetto|whatsapp)\b", line):
                    apr_hint = line[:120]
                    break

    p2_bits: List[str] = []
    if cerv:
        p2_bits.append(
            f"all'esame obiettivo disfunzioni somatiche cervicali ({', '.join(sorted(set(cerv))[:7])})"
        )
    elif assiali:
        p2_bits.append(
            f"all'esame obiettivo reperti assiali ({', '.join(assiali[:4])})"
        )
    elif distretti_o:
        p2_bits.append(f"all'esame obiettivo reperti su {_lc_join(distretti_o[:4])}")
    if apr_hint:
        p2_bits.append(
            f"anamnesi positiva per {apr_hint[0].lower() + apr_hint[1:] if apr_hint[0].isupper() else apr_hint}"
        )
    if strat and len(strat) < 160:
        p2_bits.append(f"orientamento terapeutico: {strat}")

    bridge = _bridge_interpretativo(
        desc_s, distretti_o, domini, smart, apr_hint=apr_hint
    )
    if bridge:
        # Evita doppio «In sintesi interpretativa» se p2_bits già usati
        if p2_bits and bridge.startswith("In sintesi interpretativa:"):
            # Unisci p2 in un solo blocco interpretativo
            extra = [b for b in p2_bits if b not in bridge]
            if extra:
                core = bridge[len("In sintesi interpretativa:") :].strip().rstrip(".")
                paragrafi.append(
                    "In sintesi interpretativa: " + "; ".join([core] + extra[:2]) + "."
                )
            else:
                paragrafi.append(bridge)
        else:
            if p2_bits:
                paragrafi.append("In sintesi interpretativa: " + "; ".join(p2_bits) + ".")
            paragrafi.append(bridge)
    elif p2_bits:
        paragrafi.append("In sintesi interpretativa: " + "; ".join(p2_bits) + ".")

    n_icd = len(codici) if isinstance(codici, list) else 0
    if n_icd and paragrafi:
        paragrafi.append(f"Classificazione ICD/ICF: {n_icd} voci in codifica.")
    elif n_icd and not paragrafi:
        paragrafi.append(f"Classificazione ICD/ICF: {n_icd} voci in codifica.")
    elif not paragrafi:
        # Ultimo fallback: ancora stub solo se davvero zero materiale
        if domini or pc_list or distretti_o:
            labs = [_label_domain(d) for d in (domini or [])] or [
                str(p.get("descrizione") or "")[:60] for p in pc_list[:3]
            ]
            paragrafi.append(
                "Quadro clinico multi-filone da confermare al follow-up: "
                + _lc_join([x for x in labs if x][:4])
                + "."
            )
        else:
            paragrafi.append(
                "Prima visita: filoni clinici da confermare al follow-up; "
                "codifica ICD da completare se necessario."
            )

    vi = ass.get("valutazione_interpretativa")
    if not isinstance(vi, dict):
        vi = {}
    prev_sint = str(vi.get("sintesi_interpretativa") or "").strip()
    sintesi = tronca_all_ultimo_punto_valido(" ".join(paragrafi))
    # Guardrail: mai ripubblicare dump S
    if re.search(r"(?im)^\s*-\s*(?:cervicale|lombare|spalla|mano|masticazione)\s*:", sintesi):
        sintesi = re.split(
            r"(?im)\s*-\s*(?:cervicale|lombare|spalla|mano|masticazione)\s*:", sintesi
        )[0].strip()
        sintesi = tronca_all_ultimo_punto_valido(sintesi)
    # Non sostituire una sintesi già ricca con una più stubby
    if prev_sint and not _is_sintesi_thin(prev_sint):
        if _is_sintesi_thin(sintesi) or len(sintesi) + 40 < len(prev_sint):
            sintesi = prev_sint
        elif len(domini) >= 2:
            # Arricchisci prev thin-ish multi-filone se manca ponte interpretativo
            prev_l = prev_sint.lower()
            need_enrich = (
                "sintesi interpretativa" not in prev_l
                or (
                    "manipolazion" in desc_s.lower()
                    and "manipolazion" not in prev_l
                    and "vestibol" not in prev_l
                    and "instabil" not in prev_l
                )
            )
            if need_enrich and len(sintesi) > len(prev_sint) + 20:
                sintesi = sintesi
    vi["sintesi_interpretativa"] = sintesi
    fps = _filoni_per_sistema(n, desc_s)
    if fps:
        vi["filoni_per_sistema"] = fps
    ass["valutazione_interpretativa"] = vi

    # osservazioni_specifiche: lettura per filone se multi-dominio
    ospec = ass.get("osservazioni_specifiche")
    if not isinstance(ospec, list):
        ospec = []
    per_filone = (
        _osservazioni_per_filone(desc_s, domini, distretti_o, apr_hint)
        if len(domini) >= 2
        else []
    )
    # Sostituisci se vuote/thin o se manca copertura domini
    ospec_blob = " ".join(str(x) for x in ospec).lower()
    thin_ospec = (not ospec) or all(len(str(x).strip()) < 40 for x in ospec)
    missing_dom = any(
        _label_domain(d).split("/")[0].lower()[:5] not in ospec_blob for d in domini[:3]
    ) if domini else False
    if per_filone and (thin_ospec or missing_dom or "possibili correlazioni" in ospec_blob):
        ass["osservazioni_specifiche"] = per_filone
    elif thin_ospec and len(domini) >= 2:
        labs = [_label_domain(d) for d in domini[:4]]
        ass["osservazioni_specifiche"] = [
            f"Sintomatologia multi-distrettuale ({_lc_join(labs)}) "
            f"con lettura clinica evidence-gated su S+O; filoni da confermare al follow-up."
        ]

    if not str(ass.get("priorita_clinica") or "").strip():
        ass["priorita_clinica"] = "media"
    if not str(ass.get("livello_certezza_globale") or "").strip():
        ass["livello_certezza_globale"] = "basso"

    ass.setdefault("problemi_clinici", [])
    ass.setdefault("categorizzazione_sintomi", {"risolti": [], "persistenti": [], "nuovi": []})

    out["assessment"] = ass
    out["_assessment_ec_compiled"] = True
    return out
