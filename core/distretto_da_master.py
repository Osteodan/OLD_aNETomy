# -*- coding: utf-8 -*-
"""
Ancoraggio titoli distretto (Segni clinici / note d'esame) → tabella master.

Risolve Regione_Anatomica / Nome_Nodo dalla **clausola** (non dal dump grezzo)
e produce l'etichetta display. Preferito alle sole keyword ordinate (es. Spalla
prima di Cervicale) quando il corpo nomina anatomia master diversa dal titolo.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, List, Optional, Sequence, Tuple

# (regex sul testo clinico, Regione_Anatomica master, etichetta display)
# Le regioni devono esistere in tabella_master_nodi; display = titolo referto.
_ANCORE_CLINICHE_MASTER: Tuple[Tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"(?i)\b(?:rachide\s+cervic\w*|vertebr\w*\s+cervic\w*|cervical\w*|"
            r"collo\b|nuca\b|scalen\w*|fascia\s+cervical\w*)\b"
        ),
        "Colonna cervicale",
        "Cervicale",
    ),
    (
        re.compile(r"(?i)\b(?:trigemin\w*)\b"),
        "Cranio",
        "ATM / trigemino",
    ),
    (
        re.compile(
            r"(?i)\b(?:atm\b|temporomandibol\w*|mandibol\w*|masticazion\w*|"
            r"pavimento\s+(?:della\s+)?bocca|"
            r"apertura\s+(?:massima\s+)?(?:della\s+)?bocca)\b"
        ),
        "Cranio",
        "ATM / trigemino",
    ),
    (
        re.compile(r"(?i)\b(?:addom\w*|addome|abdomen)\b"),
        "Addome",
        "Addome",
    ),
    (
        re.compile(
            r"(?i)\b(?:spall\w*|gleno[\s\-]?omer\w*|jobe\b|cuffia\s+(?:dei\s+)?rotator|"
            r"supraspin\w*|sopraspin\w*|infraspin\w*|deltoid\w*|"
            # Test ortopedici cuffia / empty-can (anche senza lemma «spalla»)
            r"empty\s*[\-\s]?can|full\s*[\-\s]?can|"
            r"pollice\s+(?:in\s+|verso\s+(?:il\s+)?)basso|"
            r"test\s+di\s+resistenza.{0,50}pollice|"
            r"abduzione\s+resistit\w*"
            r")\b"
        ),
        "Arto superiore",
        "Spalla",
    ),
    (
        re.compile(r"(?i)\b(?:gomit\w*|epicondil\w*)\b"),
        "Arto superiore",
        "Gomito",
    ),
    (
        re.compile(r"(?i)\b(?:pols[oi]\b|scafoid\w*|radio[\s\-]?ulnar\w*)\b"),
        "Arto superiore",
        "Polso",
    ),
    # «dit[oa]» nudo è ambiguo: escludi «dito del piede»; «primo dito» → ancora Piede.
    # «pollice in basso» = test spalla (Jobe/empty-can), non anatomia mano.
    (
        re.compile(
            r"(?i)\b(?:man[oi]\b|metacarp\w*|"
            r"dit[oa](?!\s+del\s+pied)|"
            r"dit[oa]\s+dell[ae]?\s+mano|"
            r"pollice(?!\s+(?:in\s+|verso\s+(?:il\s+)?)basso)|mignolo)\b"
        ),
        "Arto superiore",
        "Mano",
    ),
    (
        re.compile(r"(?i)\b(?:clavicol\w*|acromion[\s\-]?clavicol\w*)\b"),
        "Arto superiore",
        "Clavicola",
    ),
    (
        re.compile(r"(?i)\b(?:scapol\w*|omoplat\w*)\b"),
        "Arto superiore",
        "Scapola",
    ),
    (
        re.compile(r"(?i)\b(?:ginocchi\w*|menisc\w*|rotul\w*)\b"),
        "Arto inferiore",
        "Ginocchio",
    ),
    (
        re.compile(r"(?i)\b(?:cavigli\w*|tibio[\s\-]?tars\w*)\b"),
        "Arto inferiore",
        "Caviglia",
    ),
    (
        re.compile(
            r"(?i)\b(?:pied[ei]\b|avampied\w*|alluce\w*|metatars\w*|mtp\b|"
            r"primo\s+dito|dito\s+del\s+piede|dita\s+del\s+piede)\b"
        ),
        "Arto inferiore",
        "Piede",
    ),
    (
        re.compile(r"(?i)\b(?:anc[ahe]\w*|coxofemoral\w*|coxo[\s\-]?femoral\w*)\b"),
        "Arto inferiore",
        "Anca",
    ),
    (
        re.compile(r"(?i)\b(?:lombar\w*|lombosacr\w*)\b"),
        "Colonna lombare",
        "Lombare",
    ),
    (
        re.compile(r"(?i)\b(?:dorsal\w*|toracic\w*|rachide\s+torac\w*)\b"),
        "Colonna dorsale",
        "Dorsale",
    ),
    (
        re.compile(r"(?i)\b(?:glute\w*|natic\w*|trocanter\w*|piriform\w*)\b"),
        "Cingolo Pelvico e Perineo",
        "Gluteo",
    ),
    (
        re.compile(r"(?i)\b(?:sacr\w*|sacroiliac\w*|bacino|pelvi\w*)\b"),
        "Cingolo Pelvico e Perineo",
        "Sacro",
    ),
    (
        re.compile(r"(?i)\b(?:diaframm\w*|stern\w*|costol\w*)\b"),
        "Torace",
        "Torace",
    ),
)

# Stems Nome_Nodo → (Regione, display) per match diretto su voci master
_NODO_STEM_EXTRA: Tuple[Tuple[str, str, str], ...] = (
    ("scaleno", "Colonna cervicale", "Cervicale"),
    ("gleno-omerale", "Arto superiore", "Spalla"),
    ("gleno omerale", "Arto superiore", "Spalla"),
    ("temporomandibolare", "Cranio", "ATM / trigemino"),
    ("retto dell'addome", "Addome", "Addome"),
    ("obliquo", "Addome", "Addome"),
    ("trasverso dell'addome", "Addome", "Addome"),
)


def _norm_titolo(s: str) -> str:
    t = re.sub(r"(?i)\s+(?:sinistr\w*|destr\w*|dx|sn|sx)\b", "", str(s or "")).strip()
    t = re.sub(r"\s+", " ", t).lower()
    return t


def _ambito_display(label: str) -> str:
    lab = _norm_titolo(label)
    if not lab:
        return ""
    if any(k in lab for k in ("cervical", "collo", "nuca")):
        return "rachide_c"
    if any(k in lab for k in ("dorsal", "torac")):
        return "rachide_d"
    if "lombar" in lab:
        return "rachide_l"
    if any(k in lab for k in ("sacr", "bacino", "pelvi", "piriform")):
        return "pelvi"
    if any(k in lab for k in ("glute", "trocanter", "natic")):
        return "gluteo"
    if any(k in lab for k in ("addom", "addome")):
        return "addome"
    if any(k in lab for k in ("atm", "trigemin", "mandibol", "mastic", "cranio", "temporale")):
        return "cranio"
    if any(k in lab for k in ("spall", "gleno", "scapol", "clavicol", "omer")):
        return "spalla"
    if "gomit" in lab:
        return "gomito"
    # Piede prima di «dit*» (altrimenti «primo dito» / «Piede, primo dito» → mano)
    if any(k in lab for k in ("pied", "alluce", "metatars", "mtp")):
        return "piede"
    if "primo dito" in lab or "dito del piede" in lab or "dita del piede" in lab:
        return "piede"
    if any(k in lab for k in ("ginocchi", "menisc", "rotul")):
        return "ginocchio"
    if "cavigl" in lab:
        return "caviglia"
    if any(k in lab for k in ("polso", "mano")):
        return "mano_polso"
    if re.search(r"(?i)\bdit[oaie]\b", lab):
        return "mano_polso"
    if any(k in lab for k in ("anca", "coxo")):
        return "anca"
    if "torace" in lab or "diaframm" in lab:
        return "torace"
    return lab


def stesso_ambito_titolo(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if _norm_titolo(a) == _norm_titolo(b):
        return True
    aa, bb = _ambito_display(a), _ambito_display(b)
    return bool(aa and bb and aa == bb)


@lru_cache(maxsize=1)
def _load_master_df() -> Any:
    try:
        from core.ds_da_note_esame import load_master_df_default

        return load_master_df_default()
    except Exception:
        return None


@lru_cache(maxsize=1)
def _regioni_master_set() -> frozenset:
    df = _load_master_df()
    if df is None or getattr(df, "empty", True) or "Regione_Anatomica" not in getattr(df, "columns", []):
        # Fallback: regioni canoniche della tabella (note senza CSV)
        return frozenset(
            {
                "Colonna cervicale",
                "Colonna dorsale",
                "Colonna lombare",
                "Arto superiore",
                "Arto inferiore",
                "Cranio",
                "Addome",
                "Torace",
                "Bacino",
                "Cingolo Pelvico e Perineo",
            }
        )
    return frozenset(str(x).strip() for x in df["Regione_Anatomica"].dropna().unique() if str(x).strip())


@lru_cache(maxsize=1)
def _nodo_stems_da_master() -> Tuple[Tuple[str, str, str], ...]:
    """Stems Nome_Nodo (senza DX/SN) → regione/display, solo se regione in master."""
    out: List[Tuple[str, str, str]] = list(_NODO_STEM_EXTRA)
    df = _load_master_df()
    if df is None or getattr(df, "empty", True):
        return tuple(out)
    if "Nome_Nodo" not in df.columns or "Regione_Anatomica" not in df.columns:
        return tuple(out)
    seen = {s for s, _, _ in out}
    # Display grezzo da regione
    reg_disp = {
        "Colonna cervicale": "Cervicale",
        "Colonna dorsale": "Dorsale",
        "Colonna lombare": "Lombare",
        "Addome": "Addome",
        "Cranio": "Cranio",
        "Torace": "Torace",
        "Bacino": "Sacro",
        "Cingolo Pelvico e Perineo": "Sacro",
    }
    for _, row in df.iterrows():
        nome = str(row.get("Nome_Nodo") or "").strip()
        reg = str(row.get("Regione_Anatomica") or "").strip()
        if not nome or not reg or reg not in _regioni_master_set():
            continue
        stem = re.sub(r"(?i)\s+(?:DX|SN|SX)\s*$", "", nome).strip()
        stem = re.sub(r"(?i)^(?:M\.|Mm\.)\s*", "", stem).strip()
        stem_l = stem.lower()
        if len(stem_l) < 6 or stem_l in seen:
            continue
        # Evita stems troppo generici
        if stem_l in {"fascia", "capsula", "legamento", "tendine", "muscolo"}:
            continue
        disp = reg_disp.get(reg)
        if reg == "Arto superiore":
            if re.search(r"(?i)gleno|spalla|deltoid|supraspin|infraspin|cuffia", stem_l):
                disp = "Spalla"
            elif re.search(r"(?i)gomit|epicondil", stem_l):
                disp = "Gomito"
            elif re.search(r"(?i)polso|scafoide|radio", stem_l):
                disp = "Polso"
            else:
                continue  # non forzare Arto superiore generico da ogni nodo
        elif reg == "Arto inferiore":
            if re.search(r"(?i)ginocchi|menisc|rotul", stem_l):
                disp = "Ginocchio"
            elif re.search(r"(?i)cavigl|tibio", stem_l):
                disp = "Caviglia"
            elif re.search(r"(?i)anca|coxo", stem_l):
                disp = "Anca"
            else:
                continue
        if not disp:
            continue
        seen.add(stem_l)
        out.append((stem_l, reg, disp))
    # Match più lunghi prima
    out.sort(key=lambda t: -len(t[0]))
    return tuple(out)


# Marker piede: se presenti, Polso/Mano non possono vincere (mash «alla mano… dito del piede»).
_RX_MARKER_PIEDE_CLAUSOLA = re.compile(
    r"(?i)\b(?:pied[ei]\b|avampied\w*|alluce\w*|metatars\w*|mtp\b|"
    r"primo\s+dito|dito\s+del\s+piede|dita\s+del\s+piede)\b"
)


def hits_master_da_clausola(testo: str) -> List[Tuple[int, str, str]]:
    """
    Hit anatomici nella clausola: (posizione, Regione_Anatomica, display).
    Solo regioni presenti in master.
    """
    s = str(testo or "")
    if not s.strip():
        return []
    regioni_ok = _regioni_master_set()
    hits: List[Tuple[int, str, str]] = []
    for rx, reg, disp in _ANCORE_CLINICHE_MASTER:
        if reg not in regioni_ok and reg != "Bacino":
            # Bacino a volte assente; Cingolo è il surrogate
            if reg == "Bacino" and "Cingolo Pelvico e Perineo" in regioni_ok:
                reg = "Cingolo Pelvico e Perineo"
            elif reg not in regioni_ok:
                continue
        for m in rx.finditer(s):
            hits.append((m.start(), reg, disp))
    low = s.lower()
    for stem, reg, disp in _nodo_stems_da_master():
        if reg not in regioni_ok:
            continue
        idx = low.find(stem)
        if idx >= 0:
            hits.append((idx, reg, disp))
    hits.sort(key=lambda t: t[0])
    return hits


# Test ortopedici cuffia / empty-can: vincono su hit «mano/pollice» spurio.
_RX_TEST_ORTOPEDICO_SPALLA = re.compile(
    r"(?i)\b(?:"
    r"jobe\b|"
    r"empty\s*[\-\s]?can|full\s*[\-\s]?can|"
    r"sopraspin\w*|supraspin\w*|"
    r"pollice\s+(?:in\s+|verso\s+(?:il\s+)?)basso|"
    r"test\s+di\s+resistenza.{0,60}pollice|"
    r"abduzione\s+(?:resistit\w*|con\s+pollice)|"
    r"resistenza.{0,40}(?:abduzione|pollice)|"
    r"conflitto\s+(?:sub)?acromiale|"
    r"impingement|"
    r"cuffia\s+(?:dei\s+)?rotator"
    r")\b"
)


def _display_preferito_da_hits(testo: str, hits: Sequence[Tuple[int, str, str]]) -> str:
    """
    Prima occorrenza, salvo conflitti corpus-general:
    - test ortopedici spalla (pollice in basso / empty-can / Jobe) → Spalla
    - marker piede vs mano/polso → Piede
    """
    if not hits:
        return ""
    body = str(testo or "")
    if _RX_TEST_ORTOPEDICO_SPALLA.search(body):
        for _pos, _reg, disp in hits:
            if _ambito_display(disp) == "spalla":
                return disp
        return "Spalla"
    if not _RX_MARKER_PIEDE_CLAUSOLA.search(body):
        return hits[0][2]
    for _pos, _reg, disp in hits:
        if _ambito_display(disp) == "piede":
            return disp
    return "Piede"


def risolvi_distretto_da_clausola(testo: str, *, master_df: Any = None) -> str:
    """
    Etichetta display distretto dalla sola clausola, ancorata a master.
    Vuoto se nessun hit.
    """
    if master_df is not None:
        # cache già carica default; master_df esplicito usato solo per validare regioni
        pass
    hits = hits_master_da_clausola(testo)
    if not hits:
        # Marker piede senza ancora master (es. solo «primo dito» già coperto; fallback)
        if _RX_MARKER_PIEDE_CLAUSOLA.search(str(testo or "")):
            return "Piede"
        return ""
    return _display_preferito_da_hits(testo, hits)


def distretti_master_distinti_da_clausola(testo: str) -> List[str]:
    """Display labels unici in ordine di apparizione (ambiti diversi)."""
    seen_amb: set = set()
    out: List[str] = []
    for _, _reg, disp in hits_master_da_clausola(testo):
        amb = _ambito_display(disp)
        if amb in seen_amb:
            continue
        seen_amb.add(amb)
        out.append(disp)
    return out


def ritolola_titolo_se_corpo_master(
    titolo: str,
    corpo: str,
    *,
    master_df: Any = None,
) -> str:
    """
    Se il corpo mappa a una regione master diversa dal titolo, restituisce
    il display master; altrimenti lascia il titolo.
    """
    tit = (titolo or "").strip()
    body = (corpo or "").strip()
    if not body:
        return tit
    # Hit nel solo corpo (mai grezzo esterno)
    hits = hits_master_da_clausola(body)
    if not hits:
        if _RX_MARKER_PIEDE_CLAUSOLA.search(body) and _ambito_display(tit) == "mano_polso":
            return "Piede"
        return tit
    display_hits = distretti_master_distinti_da_clausola(body)
    if not display_hits:
        return tit
    preferito = _display_preferito_da_hits(body, hits)
    if not tit:
        return preferito or display_hits[0]
    # Mash polso/mano + piede nel corpo: il titolo mano non tiene se c'è marker piede
    tit_amb = _ambito_display(tit)
    body_ambs = {_ambito_display(d) for d in display_hits}
    if tit_amb == "mano_polso" and (
        "piede" in body_ambs or _RX_MARKER_PIEDE_CLAUSOLA.search(body)
    ):
        return preferito if _ambito_display(preferito) == "piede" else "Piede"
    # Titolo Polso/mano su test cuffia / empty-can → Spalla
    if tit_amb == "mano_polso" and _RX_TEST_ORTOPEDICO_SPALLA.search(body):
        return "Spalla"
    # Titolo coerente con almeno un hit nel corpo → ok
    if any(stesso_ambito_titolo(tit, d) for d in display_hits):
        return tit
    # Conflitto: corpo non attesta il titolo → ri-titola (con preferenza piede)
    return preferito or display_hits[0]


def preferisci_distretto_master_su_keyword(
    testo: str,
    keyword_label: str = "",
) -> str:
    """Master hit della clausola, altrimenti label keyword già calcolata."""
    hit = risolvi_distretto_da_clausola(testo)
    if hit:
        return hit
    return (keyword_label or "").strip()
