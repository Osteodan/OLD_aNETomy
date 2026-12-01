# -*- coding: utf-8 -*-
"""
Polish narrativo S (EC) — prosa clinica stile referto sui bullet dominio.

Mantiene inventario/lead+elenco; riscrive dump ASR / 1ª persona grezza
in HPI clinico evidence-gated (no seconda chiamata LLM).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_DISCOURSE_ASR = re.compile(
    r"(?i)\b("
    r"cio[eè]|cioe|per\s+dire|insomma|vabb[eè]|praticamente|diciamo|"
    r"effettivamente|tipo\s+(?:questo|cos[iì])|eh\b|mah\b|quindi\s+sto|"
    r"veramente\s+io|non\s+lo\s+posso\s+fare|schierar|pugilat|bloccatissim"
    r")\b"
)
_RX_ASR_PATIENT_QUOTE = re.compile(
    r"(?i)\b("
    r"mi\s+hanno\s+spint|ero\s+completament|mi\s+era\s+impossibil|"
    r"rigida\s+da\s+questo|poi\s+un\s+po['\u2019]?\s*lo\s+sento|"
    r"subito\s+dopo\s+il\s+massagg|il\s+giorno\s+dopo\s+non\s+subito|"
    r"la\s+parte\s+destra\s+era\s+ancora"
    r")\b"
)
_RX_1P_IMPERFETTO = re.compile(
    r"(?i)(?:^|[.;]\s+|\s)(?:ero|mi\s+era|mi\s+hanno|mi\s+sentivo)\s+"
)
_RX_STUB_CERVICALE = re.compile(
    r"(?i)^(?:dolore\s+)?cervical(?:gia|gie|e)?\.?$"
)
_RX_1P_OPEN = re.compile(
    r"(?i)^(?:ho\s+|sono\s+|mi\s+(?:sono|sento|ricordo)|c['\u2019]?ho\s+|"
    r"io\s+(?:prima|ho|sono|sento)|quindi\s+sto)"
)
_RX_SEMI_FRAG = re.compile(r";\s*")
_RX_SPADA = re.compile(
    r"(?i)(?:era\s+|come\s+)?una\s+spada(?:\s+per\s+dire)?"
)
_RX_TERAPISTA_DUMP = re.compile(
    r"(?i)\b("
    r"ha\s+quindi|quello\s+sinistr\w*\s+lomb|problema\s+centrale|"
    r"primo\s+del\s+primo\s+dito|capsulit\w*.{0,40}pied"
    r")\b"
)
_RX_TELEGRAPH = re.compile(
    r"(?i)^(dolore|fastidio)(/fastidio)?\s+"
    r"(?:dorso-?lombare|cervicale)\s+riferit[oa]\.?$"
)
_RX_MOBILITA_MASSIMA = re.compile(r"(?i)massim\w*\s+mobilit")
_RX_INTENSITA_DOLLORE_MASSIMA = re.compile(
    r"(?i)(?:fortissim|spada(?:\s+per\s+dire)?|intensit[aà]\s+(?:riferita\s+)?massim)"
)


def _intensita_dolore_massima_attestata(blob: str, grezzo: str) -> bool:
    """True solo se intensità massima del dolore è attestata nel grezzo (non nel testo LLM)."""
    g = str(grezzo or "")
    if _RX_MOBILITA_MASSIMA.search(g) and not _RX_INTENSITA_DOLLORE_MASSIMA.search(g):
        return False
    return bool(_RX_INTENSITA_DOLLORE_MASSIMA.search(g))


def _frase_cronologia_incidente(grezzo: str, cerv: str = "") -> Optional[str]:
    """
    Frase cronologica incidente solo se temporalmente ancorata al grezzo.
    Mai «due anni fa» da contesti spurii (PSA, follow-up urologico, ecc.).
    """
    g = str(grezzo or "")
    try:
        from core.s_clinical_inventory import onset_post_incidente_da_grezzo

        onset = onset_post_incidente_da_grezzo(g)
    except Exception:
        onset = None
    if onset and "due anni" in onset.lower():
        return "Dopo un incidente automobilistico di circa due anni fa"
    if onset and "maggio" in onset.lower():
        return "Dopo un incidente automobilistico (maggio)"
    return None

# Marker di altri distretti (per isolamento)
_CROSS_MARKERS: Dict[str, re.Pattern[str]] = {
    "cervicale": re.compile(
        r"(?i)\b(?:lombalg|dorso-?lomb|schiena|ginocch|spall|capsulit|"
        r"pied[ei]|alluce|mtp|mastic|bite|brux)\b"
    ),
    "lombare": re.compile(
        r"(?i)\b(?:cervical|collo\b|capsulit|pied[ei]|alluce|mtp|"
        r"primo\s+dito|mastic|bite|audio[\s\-]?vestib)\b"
    ),
    "masticazione": re.compile(
        r"(?i)\b(?:cervical|lombalg|schiena|capsulit|pied[ei]|ginocch)\b"
    ),
    "voce": re.compile(
        r"(?i)\b(?:capsulit|pied[ei]|lombalg|ginocch|spall)\b"
    ),
    "piede": re.compile(
        r"(?i)\b(?:cervical|lombalg|collo\b|mastic|bite|audio[\s\-]?vestib)\b"
    ),
}


def voce_richiede_polish_narrativo(text: str) -> bool:
    """True se dump ASR / colloquiale / telegraph / leak cross-dominio."""
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return True
    if _RX_TELEGRAPH.match(s):
        return True
    if _RX_STUB_CERVICALE.match(s):
        return True
    if _RX_DISCOURSE_ASR.search(s):
        return True
    if _RX_ASR_PATIENT_QUOTE.search(s):
        return True
    if _RX_TERAPISTA_DUMP.search(s):
        return True
    if _RX_1P_OPEN.match(s):
        return True
    if _RX_1P_IMPERFETTO.search(s):
        return True
    if re.search(r"(?i)(?:^|[.:;]\s+)(?:ho\s+(?:ripreso|fatto)|eseguito\s+l)", s):
        return True
    if _RX_SPADA.search(s):
        return True
    if re.search(r"(?i)eseguito\s+l['\u2019]?esame", s):
        return True
    parts = [p.strip() for p in _RX_SEMI_FRAG.split(s) if p.strip()]
    if any(_RX_1P_OPEN.match(p) for p in parts):
        return True
    if any(_RX_ASR_PATIENT_QUOTE.search(p) for p in parts):
        return True
    if any(_RX_1P_IMPERFETTO.search(p) for p in parts):
        return True
    if len(parts) >= 2 and any(_RX_DISCOURSE_ASR.search(p) for p in parts):
        return True
    if len(parts) >= 3 and sum(1 for p in parts if len(p) < 36) >= 2:
        return True
    return False


def _capitalizza(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").strip())
    if not t:
        return ""
    if t[0].islower():
        t = t[0].upper() + t[1:]
    if not t.endswith((".", "!", "?", "…")):
        t += "."
    return t


def _norm_dom(domain: str) -> str:
    try:
        from core.s_clinical_inventory import _norm_domain_snippet_key

        return _norm_domain_snippet_key(domain)
    except Exception:
        k = str(domain or "").lower()
        if "cerv" in k or "coll" in k:
            return "cervicale"
        if "lomb" in k or "schiena" in k:
            return "lombare"
        if "mast" in k or "mandib" in k or "bite" in k:
            return "masticazione"
        if "voce" in k or "lingua" in k:
            return "voce"
        if "pied" in k or "capsul" in k:
            return "piede"
        return k


def isola_voce_sul_dominio(text: str, domain: str) -> str:
    """Toglie clausole di altri distretti e dump terapista dalla voce."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    key = _norm_dom(domain)
    # Spezza mash capsulite piede + lombalgia
    m = re.search(
        r"(?i)(?P<piede>capsulit\w*.{0,80}pied\w*.{0,40}destr\w*)"
        r".{0,30}(?P<lomb>quello\s+sinistr\w*\s+lombalg\w*.*)",
        t,
    )
    if m:
        if key == "piede":
            t = m.group("piede")
        elif key == "lombare":
            t = re.sub(
                r"(?i)^quello\s+sinistr\w*\s+",
                "Lombalgia ",
                m.group("lomb"),
            )
        else:
            t = ""
    # Rimuovi dump terapista
    t = re.sub(r"(?i)^ha\s+quindi\s+(una\s+)?", "", t).strip()
    t = re.sub(r"(?i)\bprimo\s+del\s+primo\s+dito\b", "primo dito", t)
    cross = _CROSS_MARKERS.get(key)
    if cross and cross.search(t):
        # Tieni solo segmenti senza marker cross (split su ; o ,)
        bits = re.split(r"\s*[;]\s*|\s*,\s+(?=[A-ZÀÈÉÌÒÙ])", t)
        kept: List[str] = []
        for b in bits:
            b = b.strip(" ,;")
            if not b:
                continue
            if cross.search(b) and not re.search(
                re.escape(key[:4]) if len(key) >= 4 else key,
                b,
                flags=re.I,
            ):
                # segmento di altro distretto
                if key == "lombare" and re.search(r"(?i)lombalg|schiena|dorso", b):
                    # togli solo la parte piede
                    b2 = re.sub(
                        r"(?i).{0,40}capsulit\w*.{0,60}pied\w*[^.]*",
                        "",
                        b,
                    ).strip(" ,;")
                    b2 = re.sub(
                        r"(?i)^ha\s+quindi\s+(una\s+)?",
                        "",
                        b2,
                    ).strip()
                    if b2 and not cross.search(b2):
                        kept.append(b2)
                    elif re.search(r"(?i)lombalg", b):
                        kept.append(
                            re.sub(
                                r"(?i).*?\b(lombalg\w*.*)",
                                r"\1",
                                b,
                            )
                        )
                continue
            kept.append(b)
        t = "; ".join(x for x in kept if x) if kept else t
        # Se ancora cross dominante (capsulite in lombare) → svuota e lascia compose
        if key == "lombare" and re.search(r"(?i)capsulit|pied[ei]|mtp", t):
            if re.search(r"(?i)lombalg", t):
                m2 = re.search(r"(?i)(lombalg\w*.*)", t)
                t = m2.group(1) if m2 else ""
            else:
                t = ""
    return re.sub(r"\s+", " ", t).strip(" ;,")


def _pulisci_discourse_asr(text: str) -> str:
    """Trasforma frammenti 1ª persona / filler ASR in clausole cliniche."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""

    t = _RX_SPADA.sub("intensità riferita massima", t)
    t = re.sub(r"(?i)\s*,?\s*cio[eè]\s+", "; ", t)
    t = re.sub(r"(?i)\s+per\s+dire\.?", "", t)
    t = re.sub(r"(?i)\b(?:insomma|praticamente|diciamo|vabb[eè])\b[,]?", "", t)
    t = re.sub(r"(?i)\bio\s+prima\s+", "in precedenza ", t)
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))ho\s+ripreso\s+(?:per[oò]\s+)?"
        r"(?:il\s+fatto\s+(?:del|di)\s+)?",
        "Ripresa del ",
        t,
    )
    # Non «Eseguito l'esame…dolore» — spezza in due fatti clinici
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))eseguito\s+l['\u2019]?esame\s+"
        r"audio[\s\-]?vestibolare\s+(?:male\s+al\s+collo\s+|)"
        r"(?:dolore\s+cervicale\s+)?fortissimo",
        "Dolore cervicale di intensità massima in fase acuta, con esame audio-vestibolare",
        t,
    )
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))ho\s+fatto\s+l['\u2019]?esame\s+"
        r"audio[\s\-]?vestibolare",
        "Esame audio-vestibolare eseguito",
        t,
    )
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))ho\s+fatto\s+",
        "",
        t,
    )
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))eseguito\s+",
        "",
        t,
    )
    t = re.sub(
        r"(?i)(?:^|(?<=[.:;]\s)|(?<=\.\s))mi\s+sento\s+",
        "Sensazione di ",
        t,
    )
    t = re.sub(
        r"(?i)dolore\s+al\s+collo",
        "dolore cervicale",
        t,
    )
    t = re.sub(
        r"(?i)ripresa\s+(?:di|del)\s+dolore\s+cervicale",
        "Ripresa del dolore cervicale",
        t,
    )
    # Colloquiale lombare
    t = re.sub(
        r"(?i)quindi\s+sto\s+bloccatissim\w*\s+sulla\s+schiena[^.]*",
        "Blocco lombare con importante limitazione funzionale",
        t,
    )
    t = re.sub(
        r"(?i)veramente\s+io\s+che\s+facevo\s+pugilat\w*[^.]*",
        "con impossibilità a praticare pugilato",
        t,
    )

    parts = [p.strip(" ,;") for p in _RX_SEMI_FRAG.split(t) if p.strip(" ,;")]
    cleaned: List[str] = []
    seen_n: set = set()
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) < 10:
            continue
        p = re.sub(r"(?i)^ho\s+ripreso\s+(?:per[oò]\s+)?", "Ripresa del ", p)
        kn = re.sub(r"\W+", "", p.lower())[:48]
        if kn in seen_n:
            continue
        seen_n.add(kn)
        if p[0].islower() and cleaned:
            cleaned[-1] = cleaned[-1].rstrip(".") + "; " + p
        else:
            cleaned.append(p[0].upper() + p[1:] if p else p)
    t = "; ".join(cleaned) if cleaned else t
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s*;\s*;", "; ", t)
    return _capitalizza(t)


_RX_GIA_DESCRITTO_INTENSITA = re.compile(
    r"(?i),?\s*gi[aà]\s+descritt\w*\s+(?:come\s+)?(?:di\s+)?intensit[aà]\s+massima"
)


def _intensita_riferita_massima(clause: str) -> str:
    """Sostituisce «già descritto/a di intensità massima» con forma clinica leggibile."""
    t = _RX_GIA_DESCRITTO_INTENSITA.sub(", con intensità riferita massima", str(clause or ""))
    t = re.sub(r"(?i)\bintensit[aà]\s+descritta\s+come\s+massima\b", "intensità riferita massima", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,;")


def _compone_blocco_cronologia(crono_bits: List[str]) -> str:
    """
    Segmenti cronologici → frasi brevi (evita run-on con «e successivamente»).
    Opener temporale + fase acuta in una frase; ripresa/residuo in frasi separate.
    """
    bits = [re.sub(r"\s+", " ", b).strip(" ,;") for b in (crono_bits or []) if b and str(b).strip()]
    if not bits:
        return ""

    opener: Optional[str] = None
    acute: Optional[str] = None
    tail: List[str] = []

    for b in bits:
        low = b.lower()
        if low.startswith("dopo "):
            opener = b
        elif low.startswith("in fase acuta") or re.match(r"(?i)^in\s+fase\s+acuta\b", b):
            acute = b
        else:
            tail.append(_intensita_riferita_massima(b))

    sentences: List[str] = []

    if opener and acute:
        ac = acute[0].lower() + acute[1:] if acute[0].isupper() else acute
        ac = re.sub(
            r"(?i)(settiman\w*)\s+con\s+esame",
            r"\1, con esame",
            ac,
        )
        sentences.append(f"{opener}, {ac}")
    elif opener:
        sentences.append(opener)
    elif acute:
        sentences.append(acute)

    for t in tail:
        tl = t.strip()
        if re.match(r"(?i)^successivamente\b", tl):
            tl = "Successivamente" + tl[15:]
        sentences.append(_intensita_riferita_massima(tl))

    return " ".join(_capitalizza(s.rstrip(".")) for s in sentences if s)


def _prosa_italiana(parti: List[str]) -> str:
    """
    Unisce fatti clinici in **una** prosa continua (virgole / «e»),
    senza spezzare la lettura in frasi telegrafiche separate.
    """
    bits = [re.sub(r"\s+", " ", p).strip(" ;,.") for p in parti if p and str(p).strip()]
    bits = [b for b in bits if b]
    if not bits:
        return ""
    if len(bits) == 1:
        return _capitalizza(bits[0])

    # Normalizza aperture tipiche a coda fluida
    norm: List[str] = []
    for i, p in enumerate(bits):
        pl = p[0].lower() + p[1:] if p[:1].isupper() else p
        pl = re.sub(r"(?i)^in\s+fase\s+acuta\s+", "in fase acuta ", pl)
        pl = re.sub(
            r"(?i)^attualmente\s+riferisce\s+",
            "con ripresa attuale della ",
            pl,
        )
        pl = re.sub(r"(?i)^attualmente\s+", "attualmente ", pl)
        pl = re.sub(
            r"(?i)^riferisce\s+ripresa\s+(?:della\s+)?",
            "ripresa della ",
            pl,
        )
        if i > 0:
            pl = re.sub(r"(?i)^con\s+", "con ", pl)
        norm.append(pl)

    main = norm[0]
    rest = norm[1:]
    if not rest:
        return _capitalizza(main)
    if len(rest) == 1:
        joined = f"{main}, {rest[0]}"
    else:
        joined = f"{main}, {', '.join(rest[:-1])} e {rest[-1]}"
    # Evita doppi «con con» / «della della»
    joined = re.sub(r"\bcon\s+con\b", "con", joined, flags=re.I)
    joined = re.sub(r"\bdella\s+della\b", "della", joined, flags=re.I)
    joined = re.sub(r"\s{2,}", " ", joined)
    return _capitalizza(joined)


def componi_prosa_referto_dominio(domain: str, grezzo: str, raw: str = "") -> str:
    """
    Compone prosa clinica fluida (evidence-gated), una sola unità di lettura.
    """
    key = _norm_dom(domain)
    g = str(grezzo or "")
    raw_i = isola_voce_sul_dominio(raw, key)
    blob = g + " " + (raw or "") + " " + raw_i

    if key == "cervicale":
        try:
            from core.s_clinical_inventory import (
                durata_hpi_per_dominio,
                onset_post_incidente_da_grezzo,
            )

            onset = onset_post_incidente_da_grezzo(g)
            dur = durata_hpi_per_dominio(g, "cervicale")
        except Exception:
            onset, dur = None, None
        # Apertura temporale (evita «Dolore cervicale…» ridondante con etichetta)
        if onset and "due anni" in onset:
            head = "Da circa due anni dopo un incidente automobilistico"
        elif onset:
            head = onset[0].upper() + onset[1:] if onset else "Dolore cervicale"
            if not re.search(r"(?i)dolor|cervical", head):
                head = f"Dolore cervicale {onset}".strip()
        elif dur:
            head = f"Dolore cervicale {dur}".strip()
        else:
            head = "Dolore cervicale"
        parti = [head]
        if re.search(r"(?i)audio[\s\-]?vestibolar|mal\s+di\s+mare", g):
            if re.search(r"(?i)due\s+settiman", g):
                parti.append(
                    "in fase acuta mal di mare per circa due settimane "
                    "con esame audio-vestibolare"
                )
            else:
                parti.append("in fase acuta con esame audio-vestibolare")
        if re.search(
            r"(?i)ho\s+ripreso|ripresa\s+del\s+dolore|ripreso\s+per", blob
        ):
            if _intensita_dolore_massima_attestata(blob, g):
                parti.append(
                    "ripresa attuale della sintomatologia con intensità riferita massima"
                )
            else:
                parti.append("ripresa attuale della sintomatologia")
        elif _intensita_dolore_massima_attestata(blob, g):
            parti.append("intensità riferita massima in fase acuta")
        return _prosa_italiana(parti)

    if key == "lombare":
        try:
            from core.s_clinical_inventory import durata_hpi_per_dominio

            dur = durata_hpi_per_dominio(g, "lombare")
        except Exception:
            dur = None
        # Onset acuto post-massaggio lombare (pattern colloquio 190 e simili)
        if re.search(r"(?i)massagg", g) and re.search(
            r"(?i)(?:spint|troppo|lomb|schiena)", g
        ):
            if re.search(r"(?i)(?:28\s+dicembre|a\s+dicembre|dicembre|vacanza)", g):
                head = (
                    "Dolore dorso-lombare insorto a dicembre, il giorno successivo "
                    "a un massaggio lombare con pressione eccessiva"
                )
            else:
                head = (
                    "Dolore dorso-lombare insorto il giorno successivo a un "
                    "massaggio lombare con pressione eccessiva"
                )
            parti = [head]
            if re.search(r"(?i)accavall|calzini", g):
                parti.append(
                    "con iniziale impossibilità ad accavallare la gamba destra "
                    "e calzarsi"
                )
            tail_bits: List[str] = []
            if re.search(r"(?i)(?:quasi|circa)\s+un\s+mese", g):
                tail_bits.append("circa un mese")
            if re.search(
                r"(?i)(?:rigida|rigidit).{0,40}(?:destr|lato)"
                r"|(?:destr|lato).{0,40}(?:sofferente|rigid)",
                g + " " + blob,
            ):
                tail_bits.append("persistenza di rigidità al lato destro")
            if tail_bits:
                parti.append("con decorso di " + " e ".join(tail_bits))
            return _prosa_italiana(parti)
        # Lato solo nel body se non verrà già sull'etichetta (compile lo ripulisce)
        head = "Dolore dorso-lombare"
        if dur:
            head = f"{head} {dur}".strip()
        parti = [head]
        if re.search(
            r"(?i)(?:bloccat|blocco).{0,40}(?:schiena|lomb)|"
            r"(?:schiena|lomb).{0,40}(?:bloccat|blocco)",
            blob,
        ):
            if re.search(r"(?i)pugilat|box", blob):
                parti.append(
                    "con sensazione di blocco e limitazione funzionale "
                    "tale da impedire la pratica del pugilato"
                )
            else:
                parti.append("con sensazione di blocco e limitazione funzionale")
        elif re.search(r"(?i)pugilat|box", blob):
            parti.append("con impossibilità a praticare il pugilato")
        if re.search(
            r"(?i)(?:lomb|schiena).{0,60}peggiora|peggiora.{0,60}(?:lomb|seduta)",
            g,
        ):
            parti.append("peggiora con la seduta prolungata")
        # Lateralità: solo se non già nell'etichetta (gestita a compile)
        if re.search(r"(?i)sinistr\w*\s+lombalg|lombalg\w*\s+(?:a\s+)?sinistr", g):
            parti[0] = parti[0].replace(
                "Dolore dorso-lombare", "Dolore dorso-lombare a sinistra", 1
            )
        elif re.search(r"(?i)lombalg\w*\s+(?:a\s+)?destr", g):
            parti[0] = parti[0].replace(
                "Dolore dorso-lombare", "Dolore dorso-lombare a destra", 1
            )
        return _prosa_italiana(parti)

    if key == "ginocchio":
        parti: List[str] = []
        lato = ""
        if re.search(
            r"(?i)ginocch\w*.{0,24}(?:sinistr|sx\b)|(?:sinistr|sx\b).{0,24}ginocch",
            g,
        ):
            lato = " sinistro"
        elif re.search(
            r"(?i)ginocch\w*.{0,24}(?:destr|dx\b)|(?:destr|dx\b).{0,24}ginocch",
            g,
        ):
            lato = " destro"
        if re.search(r"(?i)(?:fastidio|dolor|dolore).{0,40}ginocch", g + " " + blob):
            parti.append(
                f"Fastidio/dolorabilità residua al ginocchio{lato}".strip()
            )
        else:
            parti.append(f"Sintomatologia al ginocchio{lato}".strip())
        det: List[str] = []
        if re.search(r"(?i)(?:copert|umid|umid)", g):
            det.append("peggiora con giornate coperte/umide")
        if re.search(r"(?i)saltell|squat|inginocch|stare\s+in\s+ginocchio", g):
            det.append(
                "peggiora con saltelli, squat profondi o stare in ginocchio"
            )
        if re.search(r"(?i)compens\w*\s+sulla\s+destr", g):
            det.append("con tendenza a compensare sulla destra")
        if det:
            if len(det) == 1:
                parti[0] = f"{parti[0]} che {det[0]}"
            else:
                parti[0] = f"{parti[0]} che {', '.join(det[:-1])} e {det[-1]}"
        return _prosa_italiana(parti)

    if key in ("masticazione", "mandibolare"):
        parti = ["Difficoltà alla masticazione"]
        dettagli: List[str] = []
        if re.search(r"(?i)tagli.{0,40}lingua|lingua.{0,40}tagli", g):
            dettagli.append("tagli alla lingua")
        if re.search(r"(?i)\bbite\b", g):
            dettagli.append("uso di bite notturno")
        if dettagli:
            if len(dettagli) == 1:
                parti[0] = f"{parti[0]}, con {dettagli[0]}"
            else:
                parti[0] = (
                    f"{parti[0]}, con {', '.join(dettagli[:-1])} e {dettagli[-1]}"
                )
        if re.search(r"(?i)(?:dopo|da\s+quando).{0,40}incident", g):
            parti.append("in rapporto temporale con l'incidente")
        return _prosa_italiana(parti)

    if key == "voce":
        if re.search(r"(?i)(?:dopo|da\s+quando).{0,60}incident", g):
            head = "Alterazione di voce e lingua dopo l'incidente"
        else:
            head = "Alterazione di voce e lingua"
        parti = [head]
        if re.search(r"(?i)lavor|doppiator|profession", g):
            parti.append("con impatto sull'attività lavorativa")
        return _prosa_italiana(parti)

    if key == "piede":
        if re.search(r"(?i)capsulit", g + " " + raw):
            lato = ""
            if re.search(
                r"(?i)pied\w*.{0,20}destr|destr\w*.{0,20}(?:dito|pied|capsul)", g
            ):
                lato = " destro"
            return _capitalizza(
                f"Capsulite del primo dito / MTP del piede{lato}"
            )
        return _capitalizza(isola_voce_sul_dominio(raw, key) or "Fastidio al piede")

    base = raw_i or raw
    return _pulisci_discourse_asr(base) if base else ""


def _skip_strip_durate_composed(key: str, grezzo: str, composed: str) -> bool:
    """Non strippare durate su narrative composte evidence-gated (es. massaggio lombare)."""
    if key == "lombare" and re.search(r"(?i)massagg", str(grezzo or "")):
        if re.search(r"(?i)massagg|accavall|insorto|decorso", str(composed or "")):
            return True
    return False


def riformula_voce_paziente_clinica(
    text: str,
    domain: str,
    grezzo: str,
    *,
    inventario_line: str = "",
) -> str:
    """Prosa referto: preferisce composizione da fatti; fallback inventario/ASR pulito."""
    raw = re.sub(r"\s+", " ", str(text or "").strip())
    inv = re.sub(r"\s+", " ", str(inventario_line or "").strip())
    g = str(grezzo or "")
    key = _norm_dom(domain)

    # Preferisci sempre composizione clinica per i domini principali
    composed = componi_prosa_referto_dominio(key, g, raw or inv)
    if composed and len(composed) >= 20 and key in (
        "cervicale",
        "lombare",
        "masticazione",
        "mandibolare",
        "voce",
        "piede",
        "ginocchio",
    ):
        if _skip_strip_durate_composed(key, g, composed):
            return composed
        try:
            from core.s_clinical_inventory import strip_durate_non_gate_da_voce

            return strip_durate_non_gate_da_voce(composed, key, g)
        except Exception:
            return composed

    # Se raw/inv sono dump o telegraph → componi da grezzo
    needs = (
        voce_richiede_polish_narrativo(raw)
        or voce_richiede_polish_narrativo(inv)
        or _RX_TELEGRAPH.match(raw or "")
        or _RX_TERAPISTA_DUMP.search(raw or "")
        or (key == "lombare" and re.search(r"(?i)capsulit|pied[ei]", raw or ""))
    )
    if needs and composed and len(composed) >= 20:
        if _skip_strip_durate_composed(key, g, composed):
            return composed
        try:
            from core.s_clinical_inventory import strip_durate_non_gate_da_voce

            return strip_durate_non_gate_da_voce(composed, key, g)
        except Exception:
            return composed

    preferred = inv if inv and not voce_richiede_polish_narrativo(inv) else raw
    preferred = isola_voce_sul_dominio(preferred, key)
    polished = _pulisci_discourse_asr(preferred) if preferred else ""
    if not polished or voce_richiede_polish_narrativo(polished) or len(polished) < 24:
        polished = composed or polished
    if not _skip_strip_durate_composed(key, g, polished):
        try:
            from core.s_clinical_inventory import strip_durate_non_gate_da_voce

            polished = strip_durate_non_gate_da_voce(polished, key, g)
        except Exception:
            pass
    try:
        from core.sintomi_riferiti_narrativa import leviga_prosa_sintomi_riferiti

        polished2 = leviga_prosa_sintomi_riferiti(polished)
        if polished2 and len(polished2) >= 20 and not voce_richiede_polish_narrativo(
            polished2
        ):
            polished = polished2
    except Exception:
        pass
    return _capitalizza(polished)


def polish_sintomi_normalized_da_grezzo(
    normalized: Dict[str, Any],
    grezzo: str,
) -> Dict[str, Any]:
    """In-place (su copia): polish voce/hpi + isolamento + lead corto clinico."""
    import copy

    out = copy.deepcopy(normalized) if isinstance(normalized, dict) else {}
    g = str(grezzo or "")
    if len(g.strip()) < 60:
        return out

    inv_by_dist: Dict[str, str] = {}
    try:
        from core.s_clinical_inventory import (
            linee_sintomi_inventario_da_grezzo,
            voce_sintomo_e_stub,
        )
        from core.soap_pipeline_ec.step1_refine import _distretto_in_testo

        inv = linee_sintomi_inventario_da_grezzo(g)
        for line in inv.get("sintomi_attuali") or []:
            dist = _distretto_in_testo(line)
            if not dist:
                continue
            prev = inv_by_dist.get(dist) or ""
            if len(line) > len(prev):
                inv_by_dist[dist] = line
    except Exception:
        voce_sintomo_e_stub = lambda _t: False  # type: ignore
        _distretto_in_testo = lambda _t: ""  # type: ignore

    changed = False
    sintomi = [s for s in (out.get("sintomi_attuali") or []) if isinstance(s, dict)]
    for sym in sintomi:
        blob = " ".join(
            str(sym.get(k) or "")
            for k in ("dominio", "voce_paziente", "terminologia_clinica")
        )
        dist = _distretto_in_testo(blob) or _distretto_in_testo(
            str(sym.get("dominio") or "")
        )
        voce = str(sym.get("voce_paziente") or "").strip()
        term = str(sym.get("terminologia_clinica") or "").strip()
        rich_inv = inv_by_dist.get(dist or "") or ""
        new_v = riformula_voce_paziente_clinica(
            voce or term,
            dist or str(sym.get("dominio") or "sintomo"),
            g,
            inventario_line=rich_inv,
        )
        if new_v and new_v != voce:
            sym["voce_paziente"] = new_v
            if (
                not term
                or voce_sintomo_e_stub(term)
                or voce_richiede_polish_narrativo(term)
                or term.lower() in (voce or "").lower()
                or _RX_TERAPISTA_DUMP.search(term)
            ):
                sym["terminologia_clinica"] = new_v
            sym["hpi"] = [new_v]
            changed = True
        elif voce:
            cleaned = isola_voce_sul_dominio(voce, dist or "")
            cleaned = _pulisci_discourse_asr(cleaned) if cleaned else voce
            try:
                from core.s_clinical_inventory import strip_durate_non_gate_da_voce

                cleaned = strip_durate_non_gate_da_voce(
                    cleaned, dist or str(sym.get("dominio") or ""), g
                )
            except Exception:
                pass
            if cleaned and cleaned != voce:
                sym["voce_paziente"] = cleaned
                sym["hpi"] = [cleaned]
                changed = True

    out["sintomi_attuali"] = sintomi
    try:
        from core.soap_pipeline_ec.text_quality import (
            lead_secondario_invalido,
            seleziona_motivo_lead,
        )

        out.pop("_motivo_lead", None)
        lead = seleziona_motivo_lead(out)
        # Lead deve essere corto e clinico: prima clausola del dominio primario
        ordered = sorted(
            sintomi,
            key=lambda s: (
                0
                if re.search(
                    r"(?i)cervic|collo",
                    str(s.get("dominio") or ""),
                )
                else (
                    1
                    if re.search(r"(?i)lomb|schiena", str(s.get("dominio") or ""))
                    else 2
                )
            ),
        )
        best = ""
        for sym in ordered:
            v = str(sym.get("voce_paziente") or "").strip()
            if not v or voce_richiede_polish_narrativo(v) or _RX_TELEGRAPH.match(v):
                continue
            best = re.split(r"\s*;\s*", v)[0].strip()
            best = re.split(r"(?<=[.!?])\s+", best)[0].strip()
            if len(best) >= 20:
                break
        if best and (
            not lead
            or lead_secondario_invalido(lead)
            or voce_richiede_polish_narrativo(lead)
            or _RX_TELEGRAPH.match(lead or "")
            or len(str(lead or "")) > 160
        ):
            lead = best
        if lead:
            core = re.sub(
                r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+)?(?:riferisce\s+)?",
                "",
                lead,
            ).strip()
            if core and core[0].isupper():
                core = core[0].lower() + core[1:]
            core = re.split(r"\s*;\s*", core)[0].strip()
            out["_motivo_lead"] = core
    except Exception:
        pass

    if changed:
        out["_polish_narrativa_s"] = True
    return out


_RX_GREZZO_RITORNO_VISITA = re.compile(
    r"(?i)\b("
    r"(?:sono\s+)?tornat\w*\b|"
    r"ritorn(?:o|a|ato)\b|"
    r"sono\s+(?:di\s+)?nuov\w+\b|"
    r"nuovamente\s+(?:per|in|a)\b|"
    r"rispetto\s+all['\u2019]?(?:a\s+)?seduta\s+precedent|"
    r"alla\s+seduta\s+precedent|"
    r"come\s+(?:l['\u2019]?)?(?:ultima|scorsa)\s+(?:volta|seduta|visita)"
    r")"
)
_RX_MOTIVO_LINGUAGGIO_RITORNO = re.compile(
    r"(?i)\b("
    r"ripresa\s+(?:di|del|della)\s+|"
    r"ritorn(?:a|o|ato)\s+|"
    r"nuovamente\s+"
    r")"
)


def grezzo_attesta_ritorno_visita(grezzo: str) -> bool:
    """True se il grezzo indica esplicitamente un ritorno in seduta (follow-up)."""
    return bool(_RX_GREZZO_RITORNO_VISITA.search(str(grezzo or "")))


def motivo_senza_linguaggio_ritorno(motivo: str) -> str:
    """Prima visita: toglie «ripresa/ritorna/nuovamente» dall'apertura motivo."""
    t = re.sub(r"\s+", " ", str(motivo or "").strip())
    if not t:
        return ""
    t = _RX_MOTIVO_LINGUAGGIO_RITORNO.sub("", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _cervicale_paziente_attestato(grezzo: str, cerv: str) -> bool:
    """True se il grezzo attesta dolore/fastidio cervicale paziente-reported (non solo rigidità da esame)."""
    g = str(grezzo or "")
    c = re.sub(r"\s+", " ", str(cerv or "").strip())
    if c and not _RX_STUB_CERVICALE.match(c):
        return True
    if not g:
        return False
    # Pattern clinico forte (no match ASR spezzati tipo «collo da una fastidio»)
    strong = (
        r"(?i)\b(?:dolore|dolori|male|fastidio|cervicalgia|cervicalgie)\b"
        r".{0,28}\b(?:collo|cervicale|cervical)\b"
        r"|\b(?:collo|cervicale|cervical)\b.{0,28}\b(?:dolore|dolori|male|fastidio|cervicalgia)\b"
        r"|\bdolori?\s+alla\s+(?:notte\s*,?\s*)?cervicale\b"
        r"|\bmale\s+al\s+collo\b"
    )
    return bool(re.search(strong, g[:6000]))


def _label_motivo_cervicale(cerv: str, *, evolutiva: bool, grezzo: str) -> str:
    """Motivo attuale cervicale: «ripresa» solo in seduta evolutiva con evidenza."""
    if evolutiva and (
        grezzo_attesta_ritorno_visita(grezzo)
        or re.search(r"(?i)ripresa|attual|persist", cerv)
    ):
        return "ripresa di cervicalgia"
    if re.search(r"(?i)dolore\s+cervical", cerv):
        return "dolore cervicale"
    return "cervicalgia"


def componi_narrativa_sintomi_cronologica(
    domini: Dict[str, str],
    *,
    path_items: Optional[List[str]] = None,
    grezzo: str = "",
    evolutiva: bool = False,
) -> str:
    """Stub: prosa S owned by Pipeline B — narratore template rimosso."""
    return ""
