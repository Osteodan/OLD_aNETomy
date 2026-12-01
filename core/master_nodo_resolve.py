# -*- coding: utf-8 -*-
"""
Risoluzione di un nome nodo candidato verso un `Nome_Nodo` esistente nella tabella master.

Evita stringhe inventate (es. «Fascia lata Mediale DX») sostituendo con voci reali
(Leg. collaterale mediale del ginocchio DX, Fascia lata DX, …).
"""
from __future__ import annotations

import re
from typing import Any, Optional, Set


def _names_set(df: Any) -> Set[str]:
    col = "Nome_Nodo"
    if col not in df.columns:
        return set()
    return set(df[col].astype(str).str.strip().unique())


def _lower_map(names: Set[str]) -> dict:
    return {x.lower(): x for x in names if x}


def risolvi_nome_nodo_master(
    nome_candidato: str, df: Any, *, allow_token_fallback: bool = True
) -> Optional[str]:
    """
    Restituisce il `Nome_Nodo` ufficiale dalla colonna Nome_Nodo, o None se non risolvibile.

    Con ``allow_token_fallback=False`` (es. rilevazioni strutturate SOAP) non si usa l’euristica
    per sovrapposizione token su stringhe lunghe: restano solo match esatti / sinonimi noti /
    regole DX–SN e vertebre — così la prosa clinica non viene «agganciata» a un nodo a caso.
    """
    if df is None or getattr(df, "empty", True):
        return None
    if not (nome_candidato or "").strip():
        return None

    col = "Nome_Nodo"
    if col not in df.columns:
        return nome_candidato.strip()

    names = _names_set(df)
    if not names:
        return nome_candidato.strip()

    lm = _lower_map(names)
    n = nome_candidato.strip()
    # Sinonimi / lateralità in italiano (elenchi «… destra: 1») prima del match DX/SN
    n = re.sub(r"(?i)\bcapsula\s+glenomerale\b", "Capsula articolare gleno-omerale", n)
    n = re.sub(r"(?i)\s+(destra|destro)\s*$", " DX", n)
    n = re.sub(r"(?i)\s+(sinistra|sinistro)\s*$", " SN", n)
    # «Fascia sinistra/destra» senza distretto: ancoraggio ai nodi PTF più ricorrenti
    low1 = n.lower().strip()
    if low1 == "fascia sinistra":
        for cand in ("Fascia crurale SN", "Fascia iliaca SN", "Fascia lata SN"):
            if cand in names:
                n = cand
                break
    elif low1 == "fascia destra":
        for cand in ("Fascia crurale DX", "Fascia iliaca DX", "Fascia lata DX"):
            if cand in names:
                n = cand
                break

    if n in names:
        return n
    if n.lower() in lm:
        return lm[n.lower()]

    # Vertebre / sacro senza DX/SN (es. C7, D10, L3, Sacro)
    if (
        re.match(r"^C[1-8]$", n, re.I)
        or re.match(r"^D(?:1[0-2]|[1-9])$", n, re.I)
        or re.match(r"^L[1-5]$", n, re.I)
        or n.strip().lower() == "sacro"
    ):
        key = n.strip().upper() if n.strip().lower() != "sacro" else "Sacro"
        for x in names:
            if x.upper() == key or x.lower() == n.lower():
                return x

    m = re.match(r"^(?P<base>.+?)\s+(DX|SN)$", n)
    if not m:
        return (
            _fallback_token_overlap(n, names, lm)
            if allow_token_fallback
            else None
        )

    base, suf = m.group("base").strip(), m.group(2)
    bl = base.lower()

    # Ginocchio: fascia lata + comparto mediale/laterale → legamenti collaterali (nomi master)
    if "fascia lata" in bl and "ginocchio" in bl:
        if "mediale" in bl:
            cand = f"Leg. collaterale mediale del ginocchio {suf}"
            if cand in names:
                return cand
        if "laterale" in bl:
            cand = f"Leg. collaterale laterale del ginocchio {suf}"
            if cand in names:
                return cand

    # Fascia lata + Mediale/Laterale senza ginocchio → solo Fascia lata DX/SN (in master non esiste «Mediale» sulla sola fascia lata)
    if "fascia lata" in bl and "ginocchio" not in bl:
        if "mediale" in bl or "laterale" in bl:
            cand = f"Fascia lata {suf}"
            if cand in names:
                return cand

    # Rimuovi qualificatori aggiunti dall’euristica ASR
    base_clean = re.sub(
        r"\s+(Mediale|Laterale|Mediano|Mediana)\s*$", "", base, flags=re.I
    ).strip()
    base_clean = re.sub(
        r"\s+(Mediale|Laterale|Mediano|Mediana)\s+", " ", base_clean, flags=re.I
    ).strip()
    cand2 = f"{base_clean} {suf}"
    if cand2 in names:
        return cand2
    if cand2.lower() in lm:
        return lm[cand2.lower()]

    # Sinonimi comuni → nomi master
    if "muscolo soleo" in bl or bl.strip() == "soleo":
        cand = f"M.soleo {suf}"
        if cand in names:
            return cand
        if cand.lower() in lm:
            return lm[cand.lower()]

    # Vertebre singole (C/D/L): in master sono nodi centrali (es. «L3»), non «L3 SN».
    if (
        re.match(r"^C[1-8]$", base, re.I)
        or re.match(r"^D(?:1[0-2]|[1-9])$", base, re.I)
        or re.match(r"^L[1-5]$", base, re.I)
    ):
        key = base.strip().upper()
        for x in names:
            if x.upper() == key:
                return x

    return (
        _fallback_token_overlap(n, names, lm) if allow_token_fallback else None
    )


def risolvi_nome_nodo_master_solo_voce_tabella(
    nome_candidato: str, df: Any
) -> Optional[str]:
    """Alias: risoluzione senza token-fallback (solo voci reali della tabella master)."""
    return risolvi_nome_nodo_master(
        nome_candidato, df, allow_token_fallback=False
    )


def risolvi_nome_nodo_master_progressivo(nome_candidato: str, df: Any) -> Optional[str]:
    """
    Massima aderenza alla tabella master: prima solo voci ufficiali (stretto),
    poi ``allow_token_fallback=True`` (token overlap controllato su nomi lunghi).
    """
    s = risolvi_nome_nodo_master_solo_voce_tabella(nome_candidato, df)
    if s:
        return s
    return risolvi_nome_nodo_master(nome_candidato, df, allow_token_fallback=True)


def ds_ancorata_a_modulo(ds: Any) -> bool:
    """True se la DS è ancorata a livello di **modulo distrettuale** (non a un Nome_Nodo).

    Sono DS legittime, derivate da una nota d'esame regionale (es. «Lombare: rigida e
    dolente» → Modulo Costo-Toraco-Lombare). «Modulo …» non è una voce della tabella
    master, quindi vanno riconosciute a parte per non escluderle dalle viste read-only.
    """
    if not isinstance(ds, dict):
        return False
    if str(ds.get("ancoraggio") or "").strip().lower() == "modulo_distrettuale":
        return True
    nodo = str(ds.get("nodo_specifico") or ds.get("nodo") or "").strip()
    return nodo.lower().startswith("modulo ")


def ds_visibile_in_rilevazioni_strutturate(ds: Any, df: Any) -> bool:
    """True se la DS va mostrata tra le Rilevazioni strutturate (read-only / PDF / KPI).

    Tiene sia le voci ancorate a un ``Nome_Nodo`` master sia quelle ancorate a un
    **modulo distrettuale** (che la tabella master non contiene per costruzione).
    """
    if not isinstance(ds, dict):
        return False
    if ds_ancorata_a_modulo(ds):
        return True
    return nodo_specifico_e_voce_master_tabella(
        str(ds.get("nodo_specifico") or ds.get("nodo") or ""), df
    )


def nodo_specifico_e_voce_master_tabella(nodo: str, df: Any) -> bool:
    """
    True se ``nodo`` è (o risolve a) un ``Nome_Nodo`` in master con regole strette.
    Esclude prosa lunga anche quando la master non è caricata in memoria.
    """
    t = (nodo or "").strip()
    if not t or t.upper() in ("N/A", "—", "-", "N/D", "NA"):
        return False
    try:
        from core.regione_anatomica_ancora_master import sembra_testo_clinico_lungo
    except Exception:
        def sembra_testo_clinico_lungo(s):  # type: ignore
            return len((s or "").strip()) > 72

    if sembra_testo_clinico_lungo(t):
        return False
    if df is None or getattr(df, "empty", True):
        return True
    return risolvi_nome_nodo_master_solo_voce_tabella(t, df) is not None


def _fallback_token_overlap(
    n: str, names: Set[str], lm: dict
) -> Optional[str]:
    """Ultimo tentativo: tutte le parole lunghe ≥3 del candidato devono comparire in un Nome_Nodo."""
    words = [w for w in re.split(r"\s+", n) if len(w) >= 3 and w.upper() not in ("DX", "SN")]
    if len(words) < 2:
        return None
    best: Optional[tuple] = None
    low_words = [w.lower() for w in words]
    for official in names:
        ol = official.lower()
        if all(w in ol for w in low_words):
            score = (len(official), official)
            if best is None or score > best:
                best = score
    return best[1] if best else None
