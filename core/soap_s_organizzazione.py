# -*- coding: utf-8 -*-
"""
Organizzazione S (descrizione_sintomi): sedi anatomiche precise.

S-ORG-01  Preferire struttura/distretto + lateralità quando noti; non inventare anatomia.
S-ORG-02  Niente etichette con « / » ripetute (bug SOAP 288).
S-ORG-03  Niente meta «sede non specificata»; se manca il dettaglio → omettere / lasciare neutro.
"""
from __future__ import annotations

import re
from typing import List

# Lateralità senza struttura anatomica esplicita
_RX_SEDE_VAGA = re.compile(
    r"(?i)\b(?:"
    r"(?:nella|sulla|alla|della)\s+zona\s+(?P<lat1>sinistra|destra)\b"
    r"(?!\s+(?:della|del|delle|degli|di)\s+\w)|"
    r"(?:nella|sulla|alla)\s+parte\s+(?P<lat2>sinistra|destra)\b"
    r"(?!\s+(?:della|del|delle|degli|di|bassa|alta|posteriore|anteriore)\b)|"
    r"(?:nella|sulla|alla)\s+regione\s+(?P<lat3>sinistra|destra)\b"
    r"(?!\s+(?:della|del|delle|degli|di)\s+\w)|"
    r"(?P<head_edema_zona>gonfiore)\s+(?:nella|alla|sulla)\s+zona\s+(?P<lat4>sinistra|destra)\b"
    r"(?!\s*\(\s*sede\s+non\s+specificat)"
    r"(?!\s+(?:della|del|di)\s+\w)|"
    # «gonfiore a sinistra» / «edema destro» senza distretto anatomico
    # Non rimatchare se già annotato «(sede non specificata…)»
    r"(?:un\s+)?(?P<head_edema>gonfiore|edema|tumefazione|gonfio)\s+a\s+"
    r"(?P<lat5>sinistra|destra)\b"
    r"(?!\s*\(\s*sede\s+non\s+specificat)"
    r"(?!\s+(?:della|del|delle|degli|di)\s+\w)|"
    r"(?:un\s+)?(?P<head_edema2>gonfiore|edema|tumefazione)\s+"
    r"(?P<lat6>sinistro|destro)\b"
    r"(?!\s*\(\s*sede\s+non\s+specificat)"
    r"(?!\s+(?:della|del|delle|degli|di)\s+\w)"
    r")"
)

_RX_ZONA_DI = re.compile(
    r"(?i)\b(?:nella|sulla|alla|della)\s+zona\s+"
    r"(?P<lat>sinistra|destra)\s+(?:della|del|di)\s+(?P<str>\w[\w'’\-]*)"
)

_RX_ANATOMIA = re.compile(
    r"(?i)\b("
    r"coscia|gamba|glute\w*|iliac\w*|sacro|sacroiliac\w*|coccig\w*|lomb\w*|schiena|"
    r"cervic\w*|collo|spalla|scapol\w*|ginocch\w*|anca|trocantere|piede|dito|"
    r"polpac\w*|caviglia|tallone|dorsale|torace|pettora\w*|addom\w*|fianco|"
    r"mandibol\w*|mascell\w*|colonna|trapezi\w*|braccio|avambraccio|mano|"
    r"inguine|pub\w*|perineo|clavicol\w*|piriform\w*|arto"
    r")\b"
)

# Etichette leggibili SENZA slash (lo slash ha indotto Gemini a ripetere pezzi)
_LABEL_DISTRETTO = {
    "coccige": "Coccige",
    "lombare": "Lombare",
    "sacroiliaca": "Sacroiliaca",
    "anca_coscia": "Anca e coscia",
    "ginocchio": "Ginocchio",
    "piede": "Piede",
    "cervicale": "Cervicale",
    "spalla": "Spalla",
    "dorsale": "Dorsale",
    "cefalea_atm": "Cefalea e ATM",
    "addome": "Addome",
    "arto_superiore": "Arto superiore",
    "generale": "Quadro generale",
}

# «Anca / coscia / coscia / coscia» o «Piede / caviglia / / /»
_RX_SLASH_LABEL_SPAM = re.compile(
    r"(?i)(?:^|(?<=[.!?:]\s)|(?<=\n))"
    r"(?P<head>"
    r"anca|coscia|spalla|cintura\s+scapolare|piede|caviglia|coccige|"
    r"lombare|sacroiliaca|cervicale|dorsale|ginocchio|addome|quadro\s+generale"
    r")"
    r"(?:\s*/\s*(?:"
    r"anca|coscia|spalla|cintura\s+scapolare|piede|caviglia|coccige|"
    r"lombare|sacroiliaca|cervicale|dorsale|ginocchio|addome|"
    r"quadro\s+generale|\s*"
    r")){1,}"
    r"\s*:?\s*"
)

_RX_META_PROBABILMENTE_INTESO = re.compile(
    r"(?i)\s*\(\s*probabilmente\s+inteso\s+come[^)]*\)"
)


def sede_anatomica_vaga(frase: str) -> bool:
    s = str(frase or "").strip()
    if not s:
        return False
    if not _RX_SEDE_VAGA.search(s):
        return False
    # Edema/gonfiore: vaga se nel intorno del match non c'è anatomia (anche se
    # altrove nella stessa prosa lunga c'è «gamba» di un altro sintomo).
    for m in _RX_SEDE_VAGA.finditer(s):
        if _testa_edema_da_match(m):
            window = s[max(0, m.start() - 12) : m.end() + 40]
            if not _RX_ANATOMIA.search(window):
                return True
        else:
            if not _RX_ANATOMIA.search(s):
                return True
    return False


def _lat_da_match(m: re.Match) -> str:
    for k in ("lat1", "lat2", "lat3", "lat4", "lat5", "lat6", "lat"):
        try:
            v = m.group(k)
        except IndexError:
            continue
        if v:
            return v.lower()
    return ""


def _testa_edema_da_match(m: re.Match) -> str:
    for k in ("head_edema", "head_edema2", "head_edema_zona"):
        try:
            v = m.group(k)
        except IndexError:
            continue
        if v:
            return str(v).strip().lower()
    return ""

def _inferisci_struttura(contesto: str, frase: str) -> str:
    """
    Inferisci distretto solo dalla frase corrente.

    Non usare il paragrafo intero come contesto: altrimenti «gonfiore a sinistra»
    eredita «gamba» da un altro sintomo (sciatica) e inventa una sede falsa.
    """
    del contesto
    blob = str(frase or "").strip()
    hits = _RX_ANATOMIA.findall(blob)
    if not hits:
        return ""
    return str(hits[-1]).lower()


_RX_PREFISSO_GENERICO_O = re.compile(
    r"(?i)^(?:reperto\s+clinico|valutazione\s+funzionale|palpazione(?:\s+tart)?)\s*:\s*"
)
_PREFISSI_GENERICI_O = frozenset(
    {
        "reperto clinico",
        "valutazione funzionale",
        "palpazione",
        "palpazione tart",
    }
)


def arricchisci_riga_esame_anatomia(line: str, *, contesto: str = "") -> str:
    """
    Stile ACTIVE su O: sede anatomica precisa + titolo distretto.
    Evita «Reperto clinico: … parte sinistra» senza struttura.
    Titolo distretto: ancoraggio master sul **corpo** della clausola;
    il grezzo/contesto ripara solo sedi vaghe, non sovrascrive anatomia del corpo.
    """
    raw = re.sub(r"^[-*•]\s*", "", str(line or "").strip()).strip()
    if not raw or len(raw) < 6:
        return raw

    titolo = ""
    corpo = raw
    if ":" in raw[:48]:
        head, body = raw.split(":", 1)
        head_l = head.strip().lower()
        if head_l in _PREFISSI_GENERICI_O:
            corpo = body.strip() or raw
        else:
            titolo = head.strip()
            corpo = body.strip()

    ctx = f"{contesto} {raw}".strip()
    corpo = ripara_sede_anatomica_vaga(corpo, contesto=ctx)
    corpo = scrub_etichette_slash_ripetute(corpo)
    corpo = _RX_PREFISSO_GENERICO_O.sub("", corpo).strip()
    if not corpo:
        return ""

    # Ancoraggio master sul corpo: ri-titola se il titolo confligge con l'anatomia attestata
    try:
        from core.distretto_da_master import (
            ritolola_titolo_se_corpo_master,
            risolvi_distretto_da_clausola,
        )

        if titolo and titolo.lower() not in _PREFISSI_GENERICI_O:
            titolo = ritolola_titolo_se_corpo_master(titolo, corpo)
        elif not titolo:
            titolo = risolvi_distretto_da_clausola(corpo) or ""
    except Exception:
        pass

    if titolo and titolo.lower() not in _PREFISSI_GENERICI_O:
        out = f"{titolo}: {corpo.rstrip('.')}"
        return out if out.endswith((".", "!", "?")) else f"{out}."

    distretto = ""
    try:
        from core.ds_da_note_esame import _rileva_distretto_canonico
        from core.ds_da_note_esame import _DISTRETTO_KEYWORDS

        # 1) Anatomia nel corpo (master + keyword)
        distretto = _rileva_distretto_canonico(corpo) or ""
        # 2) Solo sede vaga: indizio anatomico dal contesto via keyword (non dump master sul grezzo)
        if not distretto and contesto and sede_anatomica_vaga(corpo):
            for rx, label in _DISTRETTO_KEYWORDS:
                if rx.search(contesto or ""):
                    distretto = label
                    break
    except Exception:
        distretto = ""
    if not distretto:
        hit = _inferisci_struttura("", corpo)
        if hit:
            distretto = hit[0].upper() + hit[1:]
    if distretto:
        # ACTIVE: sostituisci «parte/zona sinistra» con la struttura inferita
        if sede_anatomica_vaga(corpo):
            corpo = _riscrivi_sede_vaga_con_distretto(corpo, distretto)
        if re.match(rf"(?i)^{re.escape(distretto)}\s*:", corpo):
            return corpo if corpo.endswith((".", "!", "?")) else f"{corpo}."
        out = f"{distretto}: {corpo.rstrip('.')}"
        return out if out.endswith((".", "!", "?")) else f"{out}."
    return corpo if corpo.endswith((".", "!", "?")) else f"{corpo}."


def _riscrivi_sede_vaga_con_distretto(corpo: str, distretto: str) -> str:
    """«gonfiore nella parte sinistra» + distretto Piede → «gonfiore al piede sinistro»."""
    s = str(corpo or "").strip()
    d = re.sub(r"(?i)\s+(?:sinistr\w*|destr\w*|dx|sn|sx)\b", "", str(distretto or "")).strip()
    if not s or not d:
        return s
    lab = d[0].lower() + d[1:] if d else d
    masc = lab.lower() in {
        "piede",
        "gomito",
        "polso",
        "ginocchio",
        "collo",
        "coccige",
        "sacro",
        "gluteo",
        "trocantere",
        "dito",
        "tallone",
        "braccio",
        "avambraccio",
        "femore",
        "arto",
        "addome",
    }

    def _sub(m: re.Match) -> str:
        lat = (_lat_da_match(m) or "sinistra").lower()
        head = _testa_edema_da_match(m)
        if masc:
            lato_m = "sinistro" if lat.startswith("sinistr") else "destro"
            sede = f"al {lab} {lato_m}"
        else:
            lato_m = "sinistra" if lat.startswith("sinistr") else "destra"
            sede = f"alla {lab} {lato_m}"
        if head:
            return f"{head} {sede}"
        return sede

    s2 = _RX_SEDE_VAGA.sub(_sub, s, count=1)
    return re.sub(r"\s{2,}", " ", s2).strip()


def arricchisci_osservazioni_esame_anatomia(
    lines: List[str],
    *,
    contesto: str = "",
) -> List[str]:
    out: List[str] = []
    seen: set = set()
    for raw in lines or []:
        fixed = arricchisci_riga_esame_anatomia(str(raw), contesto=contesto)
        if not fixed:
            continue
        k = re.sub(r"\s+", " ", fixed.lower())[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(fixed)
    return out


def scrub_etichette_slash_ripetute(testo: str) -> str:
    """
    Rimuove spam tipo «Anca / coscia / coscia» o «Piede / / /».
    Tiene una sola testa anatomica come apertura di frase, se utile.
    """
    t = str(testo or "")
    if "/" not in t and " e " not in t.lower():
        # ancora utile per tautologie «Coccige: Coccige»
        pass
    else:

        def _sub(m: re.Match) -> str:
            head = (m.group("head") or "").strip()
            if not head:
                return ""
            label = head[0].upper() + head[1:] if head else ""
            return f"{label}: "

        t2 = _RX_SLASH_LABEL_SPAM.sub(_sub, t)
        t2 = re.sub(r"(?i)(?:\s*/\s*){2,}", " ", t2)
        t2 = re.sub(r"\s*/\s*", " ", t2)  # slash residui tra parole → spazio
        t = t2

    t = _RX_META_PROBABILMENTE_INTESO.sub("", t)
    # «anca sinistra e coscia e coscia e coscia» → «anca sinistra e coscia»
    t = re.sub(
        r"(?i)\b([A-Za-zÀ-ú]{3,})(?:\s+e\s+\1){2,}\b",
        r"\1",
        t,
    )
    t = re.sub(
        r"(?i)\b([A-Za-zÀ-ú]{3,})(?:\s+e\s+\1)+\b",
        r"\1",
        t,
    )
    # «Coccige: Coccige» / «Anca: Anca»
    t = re.sub(
        r"(?i)\b([A-Za-zÀ-ú][A-Za-zÀ-ú\s]{2,40}?)\s*:\s*\1\b",
        r"\1",
        t,
    )
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = re.sub(r":\s*:", ":", t)
    return t.strip()

def ripara_sede_anatomica_vaga(frase: str, *, contesto: str = "") -> str:
    s = str(frase or "").strip()
    if not s:
        return ""

    def _zona_di(m: re.Match) -> str:
        lat = (m.group("lat") or "").lower()
        struttura = (m.group("str") or "").strip()
        if lat == "sinistra":
            return f"lato sinistro della {struttura}"
        return f"lato destro della {struttura}"

    s = _RX_ZONA_DI.sub(_zona_di, s)
    s = scrub_etichette_slash_ripetute(s)

    if not sede_anatomica_vaga(s):
        return s

    lat_m = _RX_SEDE_VAGA.search(s)
    lat = _lat_da_match(lat_m) if lat_m else "sinistra"
    lato = "sinistra" if lat.startswith("sinistr") else "destra"
    head_edema = _testa_edema_da_match(lat_m) if lat_m else ""

    # Gonfiore/edema senza distretto nel match: non inventare anatomia da altri sintomi.
    if head_edema:
        struttura = ""
    else:
        struttura = _inferisci_struttura("", s)

    if struttura:
        masc = struttura.lower() in {
            "piede",
            "gomito",
            "polso",
            "ginocchio",
            "collo",
            "coccige",
            "sacro",
            "gluteo",
            "trocantere",
            "dito",
            "tallone",
            "braccio",
            "avambraccio",
            "femore",
            "arto",
        }
        # gamba / coscia / spalla = femminili
        prep = "al" if masc else "alla"
        lato_m = ("sinistro" if lat.startswith("sinistr") else "destro") if masc else lato

        def _sub_vaga(m: re.Match) -> str:
            head = _testa_edema_da_match(m)
            sede = f"{prep} {struttura} {lato_m}"
            if head:
                return f"{head} {sede}"
            return sede

        s2 = _RX_SEDE_VAGA.sub(_sub_vaga, s, count=1)
        return re.sub(r"\s{2,}", " ", s2).strip()

    def _sub_ns(m: re.Match) -> str:
        # Stabilizzazione S: non iniettare meta «(sede non specificata…)».
        # Lascia la formulazione del paziente (es. «gonfiore a sinistra»).
        return m.group(0)

    s2 = _RX_SEDE_VAGA.sub(_sub_ns, s, count=1)
    return re.sub(r"\s{2,}", " ", s2).strip()


_RX_SEDE_META_PAREN = re.compile(
    r"(?i)\s*\(\s*sede\s+non\s+specificata\s+nel\s+colloquio\s*\)"
)


def segnala_sedi_anatomiche_vaghe(text: str) -> str:
    """
    Non annota più le sedi vaghe.

    Rimuove eventuali flag «(sede non specificata nel colloquio)» già presenti
    (prosa referto stabile; il dettaglio mancante si omette, non si commenta).
    """
    t = str(text or "").strip()
    if not t:
        return t
    t = _RX_SEDE_META_PAREN.sub("", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return t.strip()


_RX_O_ESEERCIZI_IN_S = re.compile(
    r"(?i)\b(?:nonostante|dopo|durante)\s+(?:gli\s+)?esercizi\s+di\s+"
    r"(?:allungamento|stretching|mobilizzazione)\b|"
    r"\bpersiste\s+nonostante\s+(?:gli\s+)?esercizi\b"
)


def raffina_prosa_sintomi_referto(text: str) -> str:
    """
    Raffina imprecisioni tipiche della prosa S senza ricomporre il contenuto:
    cornici «si manifesta in diversi modi: 1.», sedi vaghe «parte/zona sinistra»,
    frasi da seduta (esercizi di allungamento).
    """
    t = str(text or "").strip()
    if len(t) < 20:
        return t

    # «sintomatologia a sinistra che si manifesta in diversi modi: 1. Dolore…»
    t = re.sub(
        r"(?i)((?:una\s+)?sintomatologia\s+a\s+(?:sinistra|destra))\s+"
        r"che\s+si\s+manifesta\s+in\s+diversi\s+modi\s*:\s*\d+\.\s*",
        r"\1: ",
        t,
    )
    t = re.sub(
        r"(?i)\s+che\s+si\s+manifesta\s+in\s+diversi\s+modi\s*:\s*",
        ". ",
        t,
    )
    # Numerazione orfana «1. / 2.» a inizio pezzo
    t = re.sub(r"(?i)(?<=[:.]\s)\d+\.\s+(?=[A-ZÀÈÉÌÒÙ])", "", t)
    t = re.sub(r"(?i)^\d+\.\s+(?=[A-ZÀÈÉÌÒÙ])", "", t)

    # Clavicola / tensione «nella parte sinistra del corpo» → a sinistra
    t = re.sub(
        r"(?i)(sensazione\s+di\s+clavicola\s+corta(?:\s+e\s+tensione)?)"
        r"\s+nella\s+parte\s+(sinistra|destra)\s+del\s+corpo",
        r"\1 a \2",
        t,
    )
    t = re.sub(
        r"(?i)(clavicola\s+corta(?:\s+e\s+tensione)?)\s+nella\s+parte\s+"
        r"(sinistra|destra)\s+del\s+corpo",
        r"\1 a \2",
        t,
    )
    t = re.sub(
        r"(?i)tensione\s+nella\s+parte\s+(sinistra|destra)\s+del\s+corpo",
        r"tensione a \1",
        t,
    )

    # Gonfiore/infiammazione «nella zona sinistra» → «a sinistra»
    t = re.sub(
        r"(?i)((?:sensazione\s+di\s+)?(?:infiammazione\s+e\s+)?gonfiore|"
        r"infiammazione)\s+(?:nella|alla|sulla)\s+zona\s+(sinistra|destra)\b",
        r"\1 a \2",
        t,
    )

    # Frasi da seduta (esercizi), non motivo di consulto
    pezzi = re.split(r"(?<=[.!?])\s+", t)
    tenuti: List[str] = []
    for p in pezzi:
        s = p.strip()
        if not s:
            continue
        if _RX_O_ESEERCIZI_IN_S.search(s):
            continue
        tenuti.append(s)
    if tenuti:
        t = " ".join(tenuti)

    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        t = ripara_sintassi_prosa_clinica(t) or t
    except Exception:
        pass

    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = re.sub(r"([.:])\s*\1+", r"\1", t)
    t = re.sub(r"(?i)\briferisce\s+sintomatologia\s+a\s+", "Riferisce sintomatologia a ", t)
    return t.strip()


def _split_frasi(text: str) -> List[str]:
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    if re.search(r"(?m)^[A-ZÀÈÉÌÒÙ][^:\n]{2,40}:\s*\S", raw):
        return [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    return [p.strip() for p in parts if p.strip() and len(p.strip()) >= 8]


def organizza_descrizione_sintomi(text: str) -> str:
    """
    S-ORG leggero: scrub slash-spam + sedi vaghe + taglio leak O/A/P.
    Non ricompone per distretto (quella logica spezzava il grezzo e produceva label junk).
    """
    t = str(text or "").strip()
    try:
        from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

        t = taglia_leak_oap_da_prosa_s(t)
    except Exception:
        pass
    if len(t) < 24:
        return scrub_etichette_slash_ripetute(t)

    # Preserva paragrafi se già strutturati
    if "\n\n" in t:
        blocchi = [b.strip() for b in t.split("\n\n") if b.strip()]
        out_b = []
        for b in blocchi:
            frasi = _split_frasi(b) or [b]
            riparate = [
                ripara_sede_anatomica_vaga(f, contesto=t) for f in frasi if f.strip()
            ]
            if riparate:
                out_b.append(" ".join(riparate))
        if out_b:
            joined = "\n\n".join(out_b).strip()
            try:
                from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

                return taglia_leak_oap_da_prosa_s(joined)
            except Exception:
                return joined

    t = scrub_etichette_slash_ripetute(t)
    frasi = _split_frasi(t)
    if not frasi:
        return t
    riparate = [ripara_sede_anatomica_vaga(f, contesto=t) for f in frasi]
    riparate = [f for f in riparate if f.strip()]
    if not riparate:
        return t
    out = " ".join(riparate)
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        out = ripara_sintassi_prosa_clinica(out) or out
    except Exception:
        pass
    try:
        from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

        out = taglia_leak_oap_da_prosa_s(out)
    except Exception:
        pass
    return out.strip()
