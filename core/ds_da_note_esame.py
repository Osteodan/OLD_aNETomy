# -*- coding: utf-8 -*-
"""
Da righe «Note d'esame» (objective.osservazioni_esame / segni_clinici) con pattern
«Distretto: TART N (lieve|moderato|…) su …» → voci `objective.disfunzioni_somatiche`.

Stabilità DS (prodotto): non usare questo modulo come unico entrypoint da UI.
Preferire ``core.note_esame_ds_engine.allinea_ds_stabile`` / ``allinea_objective_ssot``:
harvest da tutte le chiavi O (anche alias Gemini) → note canoniche → compile qui.
Contratto IN/OUT e piano: ``docs/NOTE_ESAME_DS_TART.md``.
Variaza DS tra ri-analisi dello stesso grezzo+note = bug di architettura, non tolleranza LLM.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.ds_ancoraggio_nota_esame import (
    SCOPE_MODULO_DISTRETTUALE,
    SCOPE_SEGMENTO_VERTEBRALE,
    espansione_segmentale_attiva,
    restringi_segmento_per_tratto,
    strategia_ancoraggio_nota_esame,
)
from core.dizionario_estrazione_ds import TERMINI_BILATERALI_PREDEF, TERMINI_UNILATERALI_PREDEF
from core.master_nodo_resolve import (
    nodo_specifico_e_voce_master_tabella,
    risolvi_nome_nodo_master_progressivo,
)
from functools import lru_cache

from core.regione_anatomica_ancora_master import inferisci_lateralita_da_testo

_RX_SYNC_O_PLACEHOLDER = re.compile(
    r"(?i)sincronizzato\s+da\s+estrazione\s+(?:sezione\s+)?o\b"
)


@lru_cache(maxsize=1)
def load_master_df_default() -> Any:
    """Carica tabella master nodi (best-effort) per ancoraggio DS da note d'esame."""
    try:
        import pandas as pd
        from pathlib import Path

        mp = Path(__file__).resolve().parents[1] / "tabella_master_nodi_DEFINITIVA_backup.csv"
        if mp.is_file():
            return pd.read_csv(mp)
    except Exception:
        pass
    return None


def is_nota_sincronizzazione_o_artefatto(testo: str) -> bool:
    """True se la stringa è solo il placeholder di sync estrazione→DS (no contenuto clinico)."""
    s = str(testo or "").strip()
    if not s or not _RX_SYNC_O_PLACEHOLDER.search(s):
        return False
    rest = _RX_SYNC_O_PLACEHOLDER.sub("", s).strip(" :().-")
    rest = re.sub(r"(?i)^\([^)]*\)\s*:?\s*", "", rest).strip()
    if not rest:
        return True
    if re.match(r"^[\w_]+$", rest):
        return True
    return len(rest) < 8


def sync_osservazioni_esame_a_disfunzioni_somatiche(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
    promuovi_in_note: bool = True,
) -> Dict[str, Any]:
    """
    Sync note→DS (SSOT ``osservazioni_esame``).

    Preferire ``core.soap_ssot_objective.allinea_objective_ssot`` dai path UI/export/P3:
    lì scrub + sync + purge + ICF restano un unico hook. Questa funzione resta il
    motore note→DS (confluenza segni/lim → note, poi estrazione, purge orfane).
    """
    return integra_ds_da_note_esame_in_soap(
        soap, master_df=master_df, promuovi_in_note=promuovi_in_note
    )


_RX_TART_BULLET = re.compile(
    r"^(?:[•\-\*●]\s*)?"
    r"(?P<distretto>.+?)"
    r"\s*:\s*"
    r"TART\s*(?P<grado>[0-3])\s*"
    r"(?:\((?P<label>[^)]+)\))?"
    r"(?:\s+su\s+(?P<dettaglio>.+))?"
    r"\.?\s*$",
    re.IGNORECASE | re.UNICODE,
)

# «Distretto: descrizione clinica» (formato reale post-AI, senza «TART N» esplicito)
_RX_NOTA_BULLET = re.compile(
    r"^(?:[•\-\*●]\s*)?(?P<distretto>.+?)\s*:\s*(?P<dettaglio>.+?)\.?\s*$",
    re.IGNORECASE | re.UNICODE,
)

# Plurali frequenti in osservazioni_esame AI → forma canonica
_PLURALE_DISTRETTO: Dict[str, str] = {
    "ginocchia": "ginocchio",
    "caviglie": "caviglia",
    "spalle": "spalla",
    "anche": "anca",
    "polsi": "polso",
    "gomiti": "gomito",
    "braccia": "braccio",
    "mani": "mano",
    "gambe": "gamba",
    "piedi": "piede",
    "cosce": "coscia",
}

_RX_SKIP_DISTRETTO = re.compile(
    r"\b(?:postura\s+globale|sistema\s+nervoso|pavimento\s+della\s+bocca)\b",
    re.IGNORECASE,
)

_RX_PREFISSO_OSSERVAZIONE = re.compile(
    r"(?i)^(?:rom|palpazione|valutazione\s+funzionale|test\s+di)\s+"
)

# Distretto nominato senza struttura/tessuto specifico → modulo biomeccanico (non vertebra/fascia inventata)
_DISTRETTO_MODULO: Tuple[Tuple[Tuple[str, ...], str, bool], ...] = (
    (("cervicale", "collo", "nuca", "rachide cervicale", "occipito-cervicale"), "Modulo Occipito-Cervico-Toracico", False),
    (("dorsale", "toracica", "torace", "toracico", "rachide dorsale", "rachide toracico"), "Modulo Toraco-Costale Medio", False),
    (("lombare", "lombari", "rachide lombare", "lombosacrale", "schiena"), "Modulo Costo-Toraco-Lombare", False),
    (("sacro", "sacroiliac", "bacino", "pelvi", "pelvica"), "Modulo Costo-Toraco-Lombare", False),
    (("avambraccio",), "Modulo Scapolo-Palmare", True),
    (("braccio", "braccia"), "Modulo Scapolo-Palmare", True),
    (("mano", "mani"), "Modulo Scapolo-Palmare", True),
    (("gamba", "gambe", "crurale", "tibia", "perone"), "Modulo Podalico-Crurale", True),
    (("piede", "piedi", "podalic"), "Modulo Podalico-Crurale", True),
    (("coscia", "cosce", "femore"), "Modulo Addomino-Pelvi-Crurale", True),
    (("paravertebrale", "paravertebrali", "perispinale"), "Modulo Costo-Toraco-Lombare", False),
    # «dito/dita» è ambiguo (mano vs piede): se il testo cita il piede vince il modulo
    # podalico (la keyword «piede» è valutata prima in lista); altrimenti default mano.
    (("dito", "dita", "pollice", "mignolo", "anulare"), "Modulo Scapolo-Palmare", True),
    (("testa", "cranio", "cranic", "capo cranico"), "Modulo Cranio-Facciale", False),
    (("orecchio", "orecchie", "seni paranasali", "sinusite", "seni"), "Modulo Cranio-Facciale", False),
)

# Organi cavitari/visceri: ancorati all'asse durale cranio-spino-sacrale (Dura madre
# craniale + spinale + Sacro), per le relazioni neurovegetative tra nervi cranici e visceri.
_RX_ORGANO_CAVITARIO = re.compile(
    r"(?i)\b(?:"
    r"stomac\w*|gastric\w*|intestin\w*|colon|colit\w*|duoden\w*|cec\w*|sigma|retto\b|"
    r"vescic\w*|fegat\w*|epat\w*|milz\w*|splen\w*|pancrea\w*|"
    r"utero|uterin\w*|ovai\w*|prostat\w*|"
    r"addome|addominal\w*|pancia|ombelic\w*|viscer\w*|epigastr\w*|ipocondr\w*"
    r")\b"
)
_NODI_ASSE_CRANIO_SPINO_SACRALE: Tuple[str, ...] = (
    "Dura madre craniale DX",
    "Dura madre craniale SN",
    "Dura madre spinale",
    "Sacro",
)


def _nodi_da_organo_cavitario(distretto: str, dettaglio: str) -> List[str]:
    """Organo cavitario nominato → asse durale cranio-spino-sacrale (nodi centrali)."""
    blob = f"{distretto} {dettaglio}".lower()
    if _RX_ORGANO_CAVITARIO.search(blob):
        return list(_NODI_ASSE_CRANIO_SPINO_SACRALE)
    return []

# Strutture localizzabili: se presenti nel distretto, NON usare solo il modulo regionale
_RX_STRUTTURA_SPECIFICA = re.compile(
    r"(?i)\b("
    r"ginocchi|spall|gomit|anc[ae]|cavigl|polso|alluce|metatarso|atm|mandibol|temporomandibol|trigemin|"
    r"scapol|clavic|stern|costol|"
    r"c[1-8]|d(?:[1-9]|1[0-2])|l[1-5]|sacro|occipit"
    r")\b"
)

# Riga d'esame senza prefisso «Distretto:» → riconosci il distretto dal testo libero
# (es. «Anche rigide…», «Ginocchia rigide», «Dorsale media molto rigida»), così OGNI
# reperto distrettuale gradabile genera la DS corretta invece di collassare in etichette
# generiche («Valutazione funzionale» / «Reperto clinico»). Ordine: strutture specifiche
# prima dei moduli regionali. Pattern pensati per testo naturale (plurali inclusi).
_DISTRETTO_KEYWORDS: Tuple[Tuple[Any, str], ...] = (
    (re.compile(r"(?i)\b(?:alluce|metatars\w*|alluce\s+valg\w*|primo\s+dito|dito\s+del\s+piede)"), "Alluce"),
    (re.compile(r"(?i)\b(?:atm|temporomandibol\w*|maxillo[-\s]?mandibol\w*|mandibol\w*|masticazion\w*)"), "ATM"),
    (re.compile(r"(?i)\bginocchi\w*"), "Ginocchio"),
    (re.compile(r"(?i)\bcavigli\w*"), "Caviglia"),
    (re.compile(r"(?i)\b(?:mezzo\s+piede|avampied\w*|retropied\w*|mesopied\w*|pied[ei]|podalic\w*)"), "Piede"),
    (re.compile(r"(?i)\bspall\w*"), "Spalla"),
    (re.compile(r"(?i)\b(?:coracoacrom\w*|subacrom\w*|impingement|jobe)\b"), "Spalla"),
    (re.compile(r"(?i)\bgomit\w*"), "Gomito"),
    (re.compile(r"(?i)\bpols[oi]\b"), "Polso"),
    (re.compile(r"(?i)\bman[oi]\b"), "Mano"),
    (re.compile(r"(?i)\b(?:anc[ahe]\w*|coxofemoral\w*)\b"), "Anca"),
    (re.compile(r"(?i)\b(?:cervical\w*|collo|nuca)\b"), "Cervicale"),
    (re.compile(r"(?i)\b(?:dorsal\w*|toracic\w*|dorso)\b"), "Dorsale"),
    (re.compile(r"(?i)\b(?:lombar\w*|lombosacr\w*|schiena)\b"), "Lombare"),
    (re.compile(r"(?i)\b(?:las[eè]gue|slump\s+test|straight\s+leg)\b"), "Lombare"),
    (re.compile(r"(?i)\b(?:sacr\w*|bacino|pelvi\w*|sacroiliac\w*)\b"), "Sacro"),
    (re.compile(r"(?i)\b(?:scapol\w*|omoplat\w*)\b"), "Scapola"),
    (re.compile(r"(?i)\bomer[oi]\b"), "Omero"),
    (re.compile(r"(?i)\btrapezi\w*"), "Trapezio"),
    (re.compile(r"(?i)\bmenisc\w*"), "Menisco"),
    (re.compile(r"(?i)\brotul\w*"), "Rotula"),
    (re.compile(r"(?i)\b(?:polpacc\w*|gastrocnemi\w*|sole[oi]\b)"), "Polpaccio"),
    (re.compile(r"(?i)\b(?:tallon\w*|calcagn\w*|achill\w*)\b"), "Tallone"),
    (re.compile(r"(?i)\b(?:glute[oi]|glute[ao]\w*|natic\w*)\b"), "Gluteo"),
    (re.compile(r"(?i)\btrocanter\w*\b"), "Trocantere"),
    (re.compile(r"(?i)\bclavicol\w*\b"), "Clavicola"),
    (re.compile(r"(?i)\bpsoas\b"), "Psoas"),
    (re.compile(r"(?i)\bpiriform\w*"), "Piriforme"),
    (re.compile(r"(?i)\badduttor\w*"), "Adduttori"),
    (re.compile(r"(?i)\bquadricip\w*"), "Quadricipite"),
    (re.compile(r"(?i)\bdiaframm\w*"), "Diaframma"),
    (re.compile(r"(?i)\b(?:tempi[ae]|temporale)\b"), "Temporale"),
    (re.compile(r"(?i)\b(?:front[ae]|frontale)\b"), "Frontale"),
    (re.compile(r"(?i)\b(?:occhi[oi]|orbit\w*)\b"), "Occhio"),
    (re.compile(r"(?i)\b(?:orecchi\w*|sinusit\w*|seni\s+paranasal\w*)\b"), "Orecchio"),
    # Dito mano: non «dito del piede» (già coperto sopra)
    (re.compile(r"(?i)\b(?:dit[oa](?!\s+del\s+pied)|pollic\w*|mignol\w*|anular\w*)\b"), "Dito"),
    (re.compile(r"(?i)\bparavertebr\w*"), "Paravertebrali"),
    (re.compile(_RX_ORGANO_CAVITARIO.pattern), "Viscere"),
    (re.compile(r"(?i)\b(?:test[ae]|capo|cranio)\b"), "Cranio"),
)


def _rileva_distretto_canonico(s: str) -> str:
    """Distretto anatomico canonico dedotto dal testo libero (vuoto se nessun match).

    Preferisce ancoraggio a Regione_Anatomica / Nome_Nodo master sulla clausola,
    poi fallback keyword (ordine storico).
    """
    testo = s or ""
    try:
        from core.distretto_da_master import risolvi_distretto_da_clausola

        hit = risolvi_distretto_da_clausola(testo)
        if hit:
            return hit
    except Exception:
        pass
    for rx, label in _DISTRETTO_KEYWORDS:
        if rx.search(testo):
            return label
    return ""



# Ambito anatomico grezzo: due etichette nello stesso ambito possono condividere una riga;
# ambiti diversi non vanno uniti (evita «Clavicola: … trocantere …»).
_AMBITO_DISTRETTO: Dict[str, str] = {
    "cervicale": "rachide_c",
    "collo": "rachide_c",
    "nuca": "rachide_c",
    "dorsale": "rachide_d",
    "toracica": "rachide_d",
    "lombare": "rachide_l",
    "paravertebrali": "rachide_l",
    "sacro": "pelvi",
    "gluteo": "pelvi",
    "trocantere": "pelvi",
    "piriforme": "pelvi",
    "anca": "pelvi",
    "psoas": "pelvi",
    "adduttori": "pelvi",
    "ginocchio": "arto_inf",
    "caviglia": "arto_inf",
    "piede": "arto_inf",
    "alluce": "arto_inf",
    "polpaccio": "arto_inf",
    "tallone": "arto_inf",
    "spalla": "arto_sup",
    "clavicola": "arto_sup",
    "scapola": "arto_sup",
    "omero": "arto_sup",
    "trapezio": "arto_sup",
    "gomito": "arto_sup",
    "polso": "arto_sup",
    "mano": "arto_sup",
    "dito": "arto_sup",
    "atm": "cranio",
    "atm / trigemino": "cranio",
    "trigemino": "cranio",
    "cranio": "cranio",
    "temporale": "cranio",
    "frontale": "cranio",
    "occhio": "cranio",
    "orecchio": "cranio",
    "addome": "addome",
    "viscere": "addome",
}


def _ambito_distretto(label: str) -> str:
    lab = re.sub(r"(?i)\s+(?:sinistr\w*|destr\w*|dx|sn|sx)\b", "", str(label or "")).strip().lower()
    if not lab:
        return ""
    if lab in _AMBITO_DISTRETTO:
        return _AMBITO_DISTRETTO[lab]
    for k, amb in _AMBITO_DISTRETTO.items():
        if k in lab or lab.startswith(k):
            return amb
    return lab


def _stesso_ambito_distrettuale(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a.strip().lower() == b.strip().lower():
        return True
    aa, bb = _ambito_distretto(a), _ambito_distretto(b)
    return bool(aa and bb and aa == bb)


def _prefisso_distretto_da_riga(riga: str) -> str:
    """Etichetta prima di «:» se presente, altrimenti distretto rilevato nel testo."""
    s = str(riga or "").strip()
    m = re.match(r"^([^:]{2,60})\s*:\s+\S", s)
    if m:
        return (m.group(1) or "").strip()
    return _rileva_distretto_canonico(s)


_RX_CLAUSOLA_NOTA = re.compile(r"\s*;\s*|,\s+(?=[A-ZÀÈÉÌÒÙ])")


def _esplodi_prefisso_con_clausole_estranee(riga: str) -> List[str]:
    """
    Spezza «Distretto: reperto A, Reperto altro distretto» in più righe.
    Classe generale: clausola che nomina un ambito anatomico diverso dal prefisso
    non resta agganciata al prefisso (evita leak cross-sede → DS sbagliate).
    """
    s = str(riga or "").strip()
    if not s or ":" not in s:
        return [s] if s else []
    m = re.match(r"^([^:]{2,60})\s*:\s*(.+)$", s, flags=re.DOTALL)
    if not m:
        return [s]
    pref = (m.group(1) or "").strip()
    det = (m.group(2) or "").strip()
    if not pref or not det:
        return [s]
    pref_lab = _rileva_distretto_canonico(pref) or pref
    clausole = [c.strip(" .") for c in _RX_CLAUSOLA_NOTA.split(det) if c and c.strip()]
    if len(clausole) <= 1:
        return [s]
    same: List[str] = []
    out: List[str] = []
    for c in clausole:
        d = _rileva_distretto_canonico(c)
        if d and not _stesso_ambito_distrettuale(pref_lab, d):
            if same:
                out.append(f"{pref}: {'; '.join(same)}")
                same = []
            out.append(f"{d}: {c}")
        else:
            same.append(c)
    if same:
        out.append(f"{pref}: {'; '.join(same)}")
    return out if out else [s]


# ─────────────────────────────────────────────────────────────────────────────
# Riconciliazione prefisso↔testo (generale, conservativa).
#
# A volte l'estrazione etichetta una nota con un distretto-prefisso che NON è quello
# descritto nel testo (es. «Cervicale: Zona lombare più rigida della cervicale»). Per
# evitare di ancorare il reperto al distretto sbagliato, si confronta il prefisso con
# le REGIONI MAGGIORI mutuamente esclusive nominate nel testo e, in casi NON ambigui,
# si ri-ancora alla regione effettivamente descritta.
#
# Si usa un set ristretto di regioni (non i descrittori di tessuto come «paravertebrale»,
# «scaleni», «trapezio», che possono appartenere a più regioni) per non destabilizzare
# le note già corrette.
# ─────────────────────────────────────────────────────────────────────────────
_REGIONI_RICONCILIAZIONE: Tuple[Tuple[Any, str], ...] = (
    (re.compile(r"(?i)\b(?:cervical\w*|collo|nuca)\b"), "Cervicale"),
    (re.compile(r"(?i)\b(?:dorsal\w*|toracic\w*|dorso)\b"), "Dorsale"),
    (re.compile(r"(?i)\b(?:lombar\w*|lombosacr\w*)\b"), "Lombare"),
    (re.compile(r"(?i)\b(?:sacro|sacral\w*|sacroiliac\w*|bacino)\b"), "Sacro"),
    (re.compile(r"(?i)\bspall\w*"), "Spalla"),
    (re.compile(r"(?i)\bgomit\w*"), "Gomito"),
    (re.compile(r"(?i)\bpols[oi]\b"), "Polso"),
    (re.compile(r"(?i)\b(?:anc[ahe]\w*|coxofemoral\w*)\b"), "Anca"),
    (re.compile(r"(?i)\bginocchi\w*"), "Ginocchio"),
    (re.compile(r"(?i)\bcavigli\w*"), "Caviglia"),
    # Avampiede/alluce: «metatarso» appartiene all'avampiede → etichetta «Alluce» (non «Piede»),
    # così non confligge con un prefisso «Alluce» (stessa regione, nessun ri-ancoraggio spurio).
    (re.compile(r"(?i)\b(?:alluce\w*|metatars\w*)\b"), "Alluce"),
    (re.compile(r"(?i)\b(?:pied[ei]|avampied\w*|retropied\w*|mesopied\w*|podalic\w*)\b"), "Piede"),
    (re.compile(r"(?i)\b(?:atm|temporomandibol\w*|mandibol\w*|masticazion\w*|maxillo[-\s]?mandibol\w*)\b"), "ATM"),
    (re.compile(r"(?i)\b(?:cranio|test[ae]|capo)\b"), "Cranio"),
)

# Frase di paragone che cita un'altra regione (es. «più rigida della cervicale»): va
# rimossa dal testo usato per l'ANCORAGGIO quando il distretto è stato riconciliato, così
# la regione di paragone non inquina la scelta dei nodi. Non altera la nota mostrata.
_RX_RIFERIMENTO_COMPARATIVO = re.compile(
    r"(?i)\s*(?:dell[oa’']|degli|dei|delle|del|rispetto\s+all?[oae]?|come|simile\s+a|quanto)\s+"
    r"(?:cervical\w*|collo|nuca|dorsal\w*|toracic\w*|lombar\w*|lombosacr\w*|sacr\w*|"
    r"spall\w*|gomit\w*|pols[oi]|anc[ahe]\w*|coxofemoral\w*|ginocchi\w*|cavigli\w*|"
    r"pied[ei]|avampied\w*|retropied\w*|alluce\w*|metatars\w*|"
    r"atm|temporomandibol\w*|mandibol\w*|cranio|test[ae])\b"
)


def _pulisci_dettaglio_per_ancoraggio(dettaglio: str) -> str:
    """Rimuove i riferimenti di paragone ad altre regioni (uso: solo per l'ancoraggio)."""
    return _RX_RIFERIMENTO_COMPARATIVO.sub(" ", str(dettaglio or "")).strip(" ,.;")

# Il distretto è citato nel testo solo come termine di PARAGONE (es. «più rigida della
# cervicale», «rispetto alla spalla»): in tal caso non è il soggetto del reperto.
_RX_COMPARAZIONE_PREP = re.compile(
    r"(?i)(?:dell[oa’']|degli|dei|delle|del|rispetto\s+all?[oae]?|come|simile\s+a|quanto)\s+$"
)


def _regione_prefisso(prefisso: str) -> str:
    """Regione maggiore del prefisso-distretto (vuoto se non è una regione del set)."""
    for rx, label in _REGIONI_RICONCILIAZIONE:
        if rx.search(prefisso or ""):
            return label
    return ""


def _regioni_nel_testo(testo: str) -> List[Tuple[int, str, bool]]:
    """Regioni maggiori citate nel testo: lista di (posizione, etichetta, è_paragone)."""
    s = str(testo or "")
    out: List[Tuple[int, str, bool]] = []
    for rx, label in _REGIONI_RICONCILIAZIONE:
        for m in rx.finditer(s):
            comparativo = bool(_RX_COMPARAZIONE_PREP.search(s[: m.start()]))
            out.append((m.start(), label, comparativo))
    out.sort(key=lambda t: t[0])
    return out


def riconcilia_distretto_da_testo(prefisso: str, dettaglio: str) -> str:
    """
    Ritorna il distretto corretto per l'ancoraggio, ri-allineando il prefisso al testo
    SOLO in casi non ambigui (altrimenti lascia il prefisso → comportamento stabile):

    - Scenario A: il prefisso compare nel testo unicamente come termine di paragone
      (es. «più rigida della cervicale») e c'è un'altra regione-soggetto → usa quella.
    - Scenario B: il prefisso NON compare nel testo e il testo nomina UNA SOLA regione
      maggiore distinta → usa quella (mislabel evidente).

    Note con più regioni o senza conflitto restano invariate.
    """
    pref_lab = _regione_prefisso(prefisso)
    if not pref_lab:
        return prefisso
    info = _regioni_nel_testo(dettaglio)
    if not info:
        return prefisso
    non_paragone_altre = [t for t in info if not t[2] and t[1] != pref_lab]
    pref_occorrenze = [t for t in info if t[1] == pref_lab]
    distinte_altre = sorted({t[1] for t in non_paragone_altre})

    pref_solo_paragone = bool(pref_occorrenze) and all(t[2] for t in pref_occorrenze)
    if pref_solo_paragone and non_paragone_altre:
        return min(non_paragone_altre, key=lambda t: t[0])[1]
    if not pref_occorrenze and len(distinte_altre) == 1:
        return distinte_altre[0]
    return prefisso


# Intestazioni di sezione (NON distretti) in testa alla riga: vanno rimosse prima dello
# splitting, così «Alla valutazione: anche rigide; dorsale…» espone i veri distretti.
_RX_LABEL_SEZIONE_LEADING = re.compile(
    r"(?i)^\s*(?:"
    r"alla\s+valutazione|all['\u2019\s]*esame(?:\s+obiettivo)?|esame\s+obiettivo|"
    r"all['\u2019\s]*ispezione|all['\u2019\s]*osservazione|"
    r"obiettivamente|obiettivit[aà]|reperti(?:\s+obiettivi)?"
    r")\s*:\s*"
)

# Alternanza dei distretti per separare due distretti uniti da «e/ed» sulla stessa riga
# (es. «cervicale e spalle inizialmente rigide» → due reperti, quindi due DS).
_DISTRETTO_ALT = (
    r"ginocchi\w*|cavigli\w*|spall\w*|gomit\w*|pols[oi]|man[oi]|"
    r"anc[ahe]\w*|coxofemoral\w*|dorsal\w*|toracic\w*|cervical\w*|collo|nuca|"
    r"lombar\w*|lombosacr\w*|sacr\w*|bacino|pelvi\w*|"
    r"pied[ei]|avampied\w*|retropied\w*|mesopied\w*|test[ae]|cranio"
)
_RX_CONGIUNZIONE = re.compile(
    rf"(?i)^(?P<a>{_DISTRETTO_ALT})\s+(?:e|ed)\s+(?P<b>{_DISTRETTO_ALT})\s*:?\s+(?P<pred>\S.*\S)\s*$"
)


def _esplodi_distretti_congiunti(s: str) -> List[str]:
    """«distrettoA e distrettoB <predicato>» → due righe, una per distretto."""
    m = _RX_CONGIUNZIONE.match((s or "").strip())
    if not m:
        return [s]
    pred = (m.group("pred") or "").strip()
    if ":" in pred:
        pred = pred.split(":", 1)[1].strip()
    if not pred:
        return [s]
    return [f"{m.group('a')} {pred}", f"{m.group('b')} {pred}"]


def _atomizza_per_distretto(parts: List[str]) -> List[str]:
    """Una riga = un ambito distrettuale.

    Frammenti senza distretto restano continuazione della riga precedente.
    Frammenti che nominano un altro ambito diventano una nuova riga etichettata
    (non vengono uniti al prefisso precedente).
    """
    out: List[str] = []
    for p in parts:
        p = (p or "").strip()
        if not p:
            continue
        for pezzo in _esplodi_prefisso_con_clausole_estranee(p):
            pezzo = (pezzo or "").strip()
            if not pezzo:
                continue
            dist_p = _rileva_distretto_canonico(pezzo)
            if out and not dist_p:
                out[-1] = out[-1].rstrip(" .;,") + ", " + pezzo
                continue
            if out and dist_p:
                prev_lab = _prefisso_distretto_da_riga(out[-1])
                if prev_lab and _stesso_ambito_distrettuale(prev_lab, dist_p):
                    out[-1] = out[-1].rstrip(" .;,") + ", " + pezzo
                elif re.match(r"^[^:]{2,60}\s*:\s+\S", pezzo):
                    out.append(pezzo)
                else:
                    out.append(f"{dist_p}: {pezzo}")
                continue
            out.append(pezzo)
    return out

_RX_TESSUTO = (
    ("articolare", re.compile(r"(?i)\b(capsul|articolaz|faccett|menisc|artros)\w*\b")),
    ("muscolare", re.compile(r"(?i)\b(muscol\w*|scalen\w*|paravertebr\w*|epicondil\w*|addutt\w*|quadricip\w*)\b")),
    ("fasciale", re.compile(r"(?i)\b(fascia\w*|aponeuros\w*)\b")),
    ("nervoso", re.compile(r"(?i)\b(nerv\w*|trigemin\w*|radice\w*)\b")),
    ("vascolare", re.compile(r"(?i)\b(vascol\w*|arter\w*|vena\b|venos\w*)\b")),
)

_NODO_DA_LESSEMMA_TESSUTO: Tuple[Tuple[str, str, bool], ...] = (
    ("scalen", "M.scaleno medio", True),
    ("fascia cervicale profonda", "Fascia cervicale profonda", False),
    ("fascia cervicale media", "Fascia cervicale media", True),
    ("fascia cervicale superficiale", "Fascia cervicale superficiale", True),
    ("fascia toracolombare", "Fascia toracolombare (lamina posteriore o superficiale)", False),
    ("trigemin", "Capsula articolare temporomandibolare", True),
)

_MARKER_MODULO = "__MODULO__:"

# (chiave nel distretto normalizzato, nodo base master, richiede_lateralità)
_DISTRETTO_ESPLICITO: Tuple[Tuple[str, str, bool], ...] = (
    ("spalla", "Capsula articolare gleno-omerale", True),
    ("spalle", "Capsula articolare gleno-omerale", True),
    ("caviglia", "Capsula articolare tibio-tarsica", True),
    ("caviglie", "Capsula articolare tibio-tarsica", True),
    ("gomito", "Capsula articolare del gomito", True),
    ("gomiti", "Capsula articolare del gomito", True),
    ("ginocchio", "Capsula articolare del ginocchio", True),
    ("ginocchia", "Capsula articolare del ginocchio", True),
    ("polso", "Scafoide", True),
    ("polsi", "Scafoide", True),
    ("anca", "Capsula articolare coxo-femorale", True),
    ("anche", "Capsula articolare coxo-femorale", True),
    ("fascia cervicale media", "Fascia cervicale media", True),
    ("trigemino", "Capsula articolare temporomandibolare", True),
    ("atm", "Capsula articolare temporomandibolare", True),
    ("masticazione", "Capsula articolare temporomandibolare", True),
    ("maxillo", "Capsula articolare temporomandibolare", True),
    ("mandibol", "Capsula articolare temporomandibolare", True),
    ("temporomandibol", "Capsula articolare temporomandibolare", True),
    ("alluce", "Capsula articolare metatarso-falangea dell'alluce", True),
    ("metatars", "Capsula articolare metatarso-falangea dell'alluce", True),
    # Estensione copertura: termini muscolo-scheletrici (anche laici) emersi dai colloqui,
    # ancorati al nodo master rappresentativo del distretto.
    ("scapol", "Scapola", True),
    ("omoplat", "Scapola", True),
    ("omero", "Omero", True),
    ("rotul", "Rotula", True),
    ("menisc", "Menisco mediale", True),
    ("trapezio", "M.trapezio", True),
    ("polpacc", "M.gastrocnemio (capo mediale)", True),
    ("gastrocnemio", "M.gastrocnemio (capo mediale)", True),
    ("soleo", "M.soleo", True),
    ("tallon", "Calcagno", True),
    ("calcagn", "Calcagno", True),
    ("achill", "Tendine calcaneale", True),
    ("psoas", "M.grande psoas", True),
    ("piriform", "M.piriforme", True),
    ("adduttor", "M.grande adduttore", True),
    ("quadricip", "M.retto femorale", True),
    ("gluteo", "Aponeurosi glutea", True),
    ("glute", "Aponeurosi glutea", True),
    ("natic", "Aponeurosi glutea", True),
    ("trocanter", "Aponeurosi glutea", True),
    ("clavicol", "Clavicola", True),
    ("tempia", "Temporale", True),
    ("temporale", "Temporale", True),
    ("frontale", "Frontale", False),
    ("fronte", "Frontale", False),
    ("diaframm", "Diaframma (centro frenico)", False),
    ("occhio", "Anello tendineo comune dell'occhio", True),
    ("orbit", "Anello tendineo comune dell'occhio", True),
    ("epicondil", "Capsula articolare del gomito", True),
)

_RX_LAT_IN_DISTRETTO = re.compile(
    r"\b(sinistr[oa]?|destro|destra|dx|sn|sx)\b",
    re.IGNORECASE,
)

# Distretto (senza lateralità) → nodo base master (singolo, se non è un segmento rachideo)
_DISTRETTO_NODO: Dict[str, str] = {
    **{k: v for k, v in TERMINI_UNILATERALI_PREDEF.items()},
    **{k: v for k, v in TERMINI_BILATERALI_PREDEF.items()},
    "gomito": "Capsula articolare del gomito",
    "gomiti": "Capsula articolare del gomito",
    "polso": "Scafoide",
}

# Distretti regionali rachidei → tutte le vertebre del segmento in master
_SEGMENTO_VERTEBRALE: Dict[str, Tuple[str, ...]] = {
    "cervicale": ("C1", "C2", "C3", "C4", "C5", "C6", "C7"),
    "rachide cervicale": ("C1", "C2", "C3", "C4", "C5", "C6", "C7"),
    "collo": ("C1", "C2", "C3", "C4", "C5", "C6", "C7"),
    "muscolatura cervicale": ("C1", "C2", "C3", "C4", "C5", "C6", "C7"),
    "muscoli scaleni": ("C1", "C2", "C3", "C4", "C5", "C6", "C7"),
    "muscolatura paravertebrale": ("L1", "L2", "L3", "L4", "L5"),
    "paravertebrale": ("L1", "L2", "L3", "L4", "L5"),
    "paravertebrali": ("L1", "L2", "L3", "L4", "L5"),
    "muscolatura perispinale": ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "L1", "L2", "L3", "L4", "L5"),
    "muscolatura delle spalle": ("Capsula articolare gleno-omerale DX", "Capsula articolare gleno-omerale SN"),
    "rachide lombare": ("L1", "L2", "L3", "L4", "L5"),
    "lombare": ("L1", "L2", "L3", "L4", "L5"),
    "lombari": ("L1", "L2", "L3", "L4", "L5"),
    "rachide dorsale": tuple(f"D{i}" for i in range(1, 13)),
    "rachide toracico": tuple(f"D{i}" for i in range(1, 13)),
    "dorsale": tuple(f"D{i}" for i in range(1, 13)),
    "toracica": tuple(f"D{i}" for i in range(1, 13)),
    "rachide toraco-lombare": ("D10", "D11", "D12", "L1", "L2", "L3", "L4", "L5"),
}

_RX_VERTEBRA_SINGOLA = re.compile(
    r"^(C[1-7]|D(?:[1-9]|1[0-2])|L[1-5])$",
    re.IGNORECASE,
)


_RX_AVAMPIEDE_MTP = re.compile(
    r"(?i)\b(?:"
    r"alluce\w*|metatars\w*|mtp\b|"
    r"primo\s+dito|1\s*[°ºo.]?\s*dito|dito\s+(?:del\s+)?pied\w*|"
    r"capsulite\s+(?:del\s+)?(?:primo\s+)?dito"
    r")\b"
)
_RX_PLANTARE_ESPLICITO = re.compile(
    r"(?i)\b(?:"
    r"plantar\w*|pianta(?:\s+del\s+piede)?|"
    r"sotto\s+(?:il\s+)?pied\w*|aponeurosi\s+plantar\w*"
    r")\b"
)


def _nodi_da_reperto_podalico(distretto: str, dettaglio: str) -> List[str]:
    """
    Reperti avampiede/MTP e/o plantare attestati → nodi mirati.

    Evita il collasso generico «piede»→Aponeurosi/Modulo quando la nota nomina
    metatarso/primo dito/alluce (e mantiene plantare solo se davvero detto).
    """
    blob = f"{distretto or ''} {dettaglio or ''}"
    has_mtp = bool(_RX_AVAMPIEDE_MTP.search(blob))
    has_plant = bool(_RX_PLANTARE_ESPLICITO.search(blob))
    if not has_mtp and not has_plant:
        return []
    d_norm = _distretto_normalizzato(distretto)
    footish = d_norm in {
        "piede",
        "piedi",
        "alluce",
        "avampiede",
        "mesopiede",
        "retropiede",
    } or has_mtp or has_plant
    if not footish:
        return []
    lat = _estrai_lateralita(distretto, dettaglio)
    out: List[str] = []

    def _sided(base: str) -> None:
        if lat:
            out.append(_nodo_con_lateralita(base, lat))
        else:
            out.extend([f"{base} DX", f"{base} SN"])

    if has_mtp:
        _sided("Capsula articolare metatarso-falangea dell'alluce")
    if has_plant:
        _sided("Aponeurosi plantare")
    return out


def _nodi_da_strategia_ancoraggio(distretto: str, dettaglio: str) -> Optional[List[str]]:
    """Applica il modello generale regione × granularità (segmento vs modulo)."""
    st = strategia_ancoraggio_nota_esame(distretto, dettaglio)
    if not st:
        return None
    if st.scope == SCOPE_SEGMENTO_VERTEBRALE:
        return _nodi_aggiuntivi_tessuto_esplicito(distretto, dettaglio, list(st.nodi))
    if st.scope == SCOPE_MODULO_DISTRETTUALE:
        return [f"{_MARKER_MODULO}{m}" for m in st.nodi]
    return None


def _nodi_aggiuntivi_tessuto_esplicito(distretto: str, dettaglio: str, candidati: List[str]) -> List[str]:
    """Unisce nodi tessuto/fascia nominati esplicitamente (es. fascia profonda, scaleni)."""
    extra = _nodi_da_tessuto_esplicito(distretto, dettaglio)
    if not extra:
        return candidati
    seen = {str(x).lower() for x in candidati}
    out = list(candidati)
    for n in extra:
        key = str(n).lower()
        if key not in seen:
            out.append(n)
            seen.add(key)
    return out


def _tart_t_da_grado_e_label(grado: str, label: str) -> int:
    from core.ds_gravita_tc import infer_tc_da_grado_e_label

    return infer_tc_da_grado_e_label(grado, label)


def _infer_tart_t_da_testo_clinico(testo: str) -> int:
    from core.ds_gravita_tc import infer_tc_da_testo_clinico

    return infer_tc_da_testo_clinico(testo)


def _infer_tart_full_da_testo(testo: str) -> Dict[str, int]:
    """Quattro fattori TART (T/A/R/Tenderness, 0–3 ciascuno) dal testo clinico."""
    from core.ds_gravita_tc import infer_tart_da_testo

    return infer_tart_da_testo(testo)


_RX_BILATERALE = re.compile(
    r"(?i)\b(?:bilateral\w*|entramb\w*|ambo\s+i\s+lati|"
    r"destr[oaie]\s+e\s+sinistr[oaie]|sinistr[oaie]\s+e\s+destr[oaie])\b"
)


def _estrai_lateralita(distretto: str, contesto: str) -> Optional[str]:
    # Indicazione bilaterale esplicita → nessun lato singolo (lascia espandere DX+SN).
    if _RX_BILATERALE.search(f"{distretto or ''} {contesto or ''}"):
        return None
    for chunk in (distretto, contesto):
        if not chunk:
            continue
        m = re.search(r"(?i)monolater(?:e|ale)\s+a\s+(destra|sinistra)", chunk)
        if m:
            w = m.group(1).lower()
            return "SN" if w.startswith("sin") else "DX"
    for chunk in (distretto, contesto):
        lat = inferisci_lateralita_da_testo(chunk)
        if lat:
            return lat
    m = _RX_LAT_IN_DISTRETTO.search(distretto or "")
    if not m:
        return None
    w = m.group(1).lower()
    if w.startswith("sin") or w in ("sn", "sx"):
        return "SN"
    if w.startswith("dest") or w == "dx":
        return "DX"
    return None


def _distretto_normalizzato(distretto: str) -> str:
    d = re.sub(r"\s+", " ", (distretto or "").strip().lower())
    d = re.sub(_RX_PREFISSO_OSSERVAZIONE, "", d).strip()
    d = re.sub(_RX_LAT_IN_DISTRETTO, "", d).strip()
    d = re.sub(r"\s+", " ", d).strip(" ,-")
    if d in _PLURALE_DISTRETTO:
        d = _PLURALE_DISTRETTO[d]
    return d


def _modulo_da_distretto_regionale(distretto: str) -> Optional[Tuple[str, bool]]:
    """Modulo biomeccanico se il distretto è solo regionale (es. cervicale, gamba)."""
    d = _distretto_normalizzato(distretto)
    if not d:
        return None
    for termini, modulo, needs_lat in _DISTRETTO_MODULO:
        for term in termini:
            if d == term or term in d:
                return modulo, needs_lat
    return None


def _distretto_ha_struttura_specifica(distretto: str, dettaglio: str) -> bool:
    d = _distretto_normalizzato(distretto)
    if _RX_STRUTTURA_SPECIFICA.search(d or ""):
        return True
    if _nodo_esplicito_da_distretto(distretto)[0]:
        return True
    return bool(_inferisci_tessuto_clinico(distretto, dettaglio))


def _inferisci_tessuto_clinico(distretto: str, dettaglio: str) -> Optional[str]:
    blob = f"{distretto} {dettaglio}".lower()
    for nome, rx in _RX_TESSUTO:
        if rx.search(blob):
            return nome
    return None


def _nodo_fascia_da_contesto(distretto: str, blob: str) -> Optional[str]:
    """Shorthand «fasciale/fascia (+ profond…)» → nodo master regionale già in catalogo."""
    b = (blob or "").lower()
    d = _distretto_normalizzato(distretto)
    if not re.search(r"(?i)\bfascial\w*|\bfascia\b|\baponeuros\w*", b):
        return None
    # Lemmi pieni già coperti da ``_NODO_DA_LESSEMMA_TESSUTO``; qui solo abbreviazioni.
    if re.search(r"(?i)\bfascia\s+cervicale\s+(?:profond|medi|superficial)", b):
        return None
    if re.search(r"(?i)\bfascia\s+toracolomb", b):
        return None
    cerv = any(x in b or x in d for x in ("cervic", "collo", "nuca", "occipit"))
    lomb = any(x in b or x in d for x in ("lomb", "toracolomb", "dorsal", "toracic"))
    if cerv:
        if re.search(r"(?i)\bsuperficial", b):
            return "Fascia cervicale superficiale"
        if re.search(r"(?i)\bmedi[ao]\b", b) and not re.search(r"(?i)\bprofond", b):
            return "Fascia cervicale media"
        # «fasciale profonda» / «fasciale» in ambito cervicale → lamina profonda (master)
        return "Fascia cervicale profonda"
    if lomb:
        return "Fascia toracolombare (lamina posteriore o superficiale)"
    return None


def _nodi_da_tessuto_esplicito(distretto: str, dettaglio: str) -> List[str]:
    """Se il testo indica tessuto (muscolare/fasciale/…), mappa a nodi master espliciti.

    Mashup «muscolare (scaleni) e fasciale profonda»: restituisce **tutti** i lemmi
    attestati (non solo il primo), così scaleni e fascia non collassano in un solo nodo.
    """
    blob = f"{distretto} {dettaglio}".lower()
    lat = _estrai_lateralita(distretto, dettaglio)
    out: List[str] = []
    seen: set = set()

    def _add(base: str, needs_lat: bool) -> None:
        if needs_lat:
            nodes = (
                [_nodo_con_lateralita(base, lat)]
                if lat
                else [f"{base} DX", f"{base} SN"]
            )
        else:
            nodes = [base]
        for n in nodes:
            key = str(n).lower()
            if key not in seen:
                seen.add(key)
                out.append(n)

    for key, base, needs_lat in _NODO_DA_LESSEMMA_TESSUTO:
        if key not in blob:
            continue
        _add(base, needs_lat)

    fascia = _nodo_fascia_da_contesto(distretto, blob)
    if fascia:
        _add(fascia, False)

    if out:
        return out

    tessuto = _inferisci_tessuto_clinico(distretto, dettaglio)
    if tessuto == "articolare":
        explicit, needs_lat = _nodo_esplicito_da_distretto(distretto)
        if explicit:
            if lat:
                return [_nodo_con_lateralita(explicit, lat)]
            if needs_lat:
                return [f"{explicit} DX", f"{explicit} SN"]
            return [explicit]
    return []


def _modulo_con_lateralita(modulo: str, lat: Optional[str]) -> str:
    m = (modulo or "").strip()
    if not m:
        return m
    if re.search(r"\s+(?:DX|SN)\s*$", m, re.I):
        return m
    if lat in ("DX", "SN") and any(
        x in m for x in ("Scapolo-Palmare", "Podalico-Crurale", "Addomino-Pelvi-Crurale")
    ):
        return f"{m} {lat}"
    return m


def _nodo_regionale_da_distretto(distretto: str) -> Optional[str]:
    """Deprecated path — usa modulo distrettuale."""
    info = _modulo_da_distretto_regionale(distretto)
    if not info:
        return None
    modulo, _ = info
    return f"{_MARKER_MODULO}{modulo}"


def _riduci_candidati_osservazione_generica(
    distretto: str,
    dettaglio: str,
    candidati: List[str],
) -> List[str]:
    """
    Una riga di osservazione → nodi mirati; evita fan-out ingiustificato da singola ROM.
    Se il reperto implica tutto un segmento rachideo (apofisi trasverse, processi trasversi, …)
    mantiene l'espansione C1–C7 / D1–D12 / L1–L5 già calcolata.
    """
    if not candidati:
        return []
    if espansione_segmentale_attiva(distretto, dettaglio):
        return candidati
    # Organo cavitario → asse durale cranio-spino-sacrale: i nodi centrali (Dura madre
    # spinale, Sacro) non vanno collassati dalla riduzione coppia DX/SN.
    if _nodi_da_organo_cavitario(distretto, dettaglio):
        return candidati
    if len(candidati) == 1 and str(candidati[0]).startswith(_MARKER_MODULO):
        return candidati
    moduli = [n for n in candidati if str(n).startswith(_MARKER_MODULO)]
    lat = _estrai_lateralita(distretto, dettaglio)
    if lat:
        sided = [n for n in candidati if re.search(rf"\b{lat}\s*$", n, re.I)]
        if sided:
            # Regione composita (più moduli sullo stesso lato, es. arto inferiore →
            # Podalico-Crurale + Addomino-Pelvi-Crurale): mantieni tutti i moduli del lato.
            # Più strutture sullo stesso lato (es. MTP + aponeurosi plantare): tutte.
            # Coppia bilaterale dello stesso nodo: scegli solo il lato corretto.
            sided_moduli = [n for n in sided if str(n).startswith(_MARKER_MODULO)]
            if len(sided_moduli) >= 2:
                return sided_moduli
            if len(sided) >= 2:
                return sided
            return [sided[0]]
        base = candidati[0]
        return [_nodo_con_lateralita(base, lat)]

    verts = [n.upper() for n in candidati if _RX_VERTEBRA_SINGOLA.match(n or "")]
    if len(verts) >= 3:
        regional = _nodo_regionale_da_distretto(distretto)
        if regional:
            return [regional]
        return [sorted(verts, key=lambda x: len(x))[len(verts) // 2]]

    caps = [n for n in candidati if re.search(r"\s+(?:DX|SN)\s*$", n, re.I)]
    if len(caps) >= 2:
        dx = next((n for n in caps if n.upper().endswith(" DX")), None)
        sn = next((n for n in caps if n.upper().endswith(" SN")), None)
        if dx and sn:
            out = [dx, sn]
            for m in moduli:
                if m not in out:
                    out.insert(0, m)
            return out
    if moduli:
        return moduli
    return [candidati[0]]


def _nodi_segmento_da_distretto(distretto: str) -> Optional[List[str]]:
    """
    Se il distretto indica un segmento rachideo (es. «Cervicale», «Rachide lombare»),
    ritorna tutte le vertebre del segmento; altrimenti None.
    """
    d = _distretto_normalizzato(distretto)
    if not d:
        return None
    if _RX_VERTEBRA_SINGOLA.match(d):
        return [d.upper()]
    if d in _SEGMENTO_VERTEBRALE:
        return list(_SEGMENTO_VERTEBRALE[d])
    for term in sorted(_SEGMENTO_VERTEBRALE.keys(), key=len, reverse=True):
        if term in d:
            return list(_SEGMENTO_VERTEBRALE[term])
    return None


def _nodo_esplicito_da_distretto(distretto: str) -> Tuple[Optional[str], bool]:
    d = _distretto_normalizzato(distretto)
    for key, base, needs_lat in _DISTRETTO_ESPLICITO:
        if key in d or d.startswith(key):
            return base, needs_lat
    return None, False


def _nodi_da_muscolatura_diffusa(distretto: str, dettaglio: str) -> List[str]:
    """Distretto «Muscolatura» con dettaglio multi-regione → nodi/moduli mirati."""
    if _distretto_normalizzato(distretto) != "muscolatura":
        return []
    blob = (dettaglio or "").lower()
    out: List[str] = []
    if any(x in blob for x in ("paravertebr", "colonna", "dorsal", "lomb", "torac")):
        out.append(f"{_MARKER_MODULO}Modulo Costo-Toraco-Lombare")
    if any(x in blob for x in ("cervic", "collo", "occipit", "nuca")):
        out.append(f"{_MARKER_MODULO}Modulo Occipito-Cervico-Toracico")
    if any(x in blob for x in ("anca", "glute", "piriform", "pelv")):
        lat = _estrai_lateralita(distretto, dettaglio)
        base = "Capsula articolare coxo-femorale"
        if lat:
            out.append(_nodo_con_lateralita(base, lat))
        else:
            out.extend([f"{base} DX", f"{base} SN"])
    return out


# Etichette di sezione/fallback senza ancoraggio anatomico: NON devono produrre una DS
# (altrimenti si crea un nodo fittizio tipo «Reperto clinico DX»). Una riga così resta
# nelle note d'esame ma non genera disfunzione finché non ha un distratto reale.
_DISTRETTI_PLACEHOLDER = frozenset(
    {
        "reperto clinico",
        "reperto",
        "valutazione funzionale",
        "valutazione",
        "osservazione",
        "note",
        "nota",
        "palpazione",
        "esame",
        "test",
        "pattern motorio",
        "pattern di movimento",
    }
)

_RX_VERTEBRA_IN_TESTO = re.compile(
    r"(?i)\b(?P<v>C[1-7]|D(?:[1-9]|1[0-2])|L[1-5]|S[1-5])\b"
)


def _distretto_e_placeholder(distretto: str) -> bool:
    d = _distretto_normalizzato(distretto)
    return d in _DISTRETTI_PLACEHOLDER


def _nodi_candidati_per_distretto(
    distretto: str,
    dettaglio: str,
    *,
    espandi_segmento: bool = True,
) -> List[str]:
    # Etichetta placeholder («Reperto clinico:», «Palpazione:», «Valutazione funzionale:»):
    # prova a recuperare il distretto reale dal dettaglio (vertebra o keyword anatomica).
    # Se non c'è ancoraggio anatomico, non si fabbrica una DS fittizia (return []).
    placeholder = _distretto_e_placeholder(distretto)
    if placeholder:
        m_vert = _RX_VERTEBRA_IN_TESTO.search(dettaglio or "")
        if m_vert:
            distretto = m_vert.group("v").upper()
            placeholder = False
        else:
            recuperato = _rileva_distretto_canonico(dettaglio)
            if recuperato:
                distretto = recuperato
                placeholder = False

    lat = _estrai_lateralita(distretto, dettaglio)
    d_norm = _distretto_normalizzato(distretto)

    # MTP/alluce/plantare attestati: prima del collasso a modulo / Aponeurosi generica.
    podalici = _nodi_da_reperto_podalico(distretto, dettaglio)
    if podalici:
        return podalici

    strategia = _nodi_da_strategia_ancoraggio(distretto, dettaglio)
    if strategia is not None:
        return strategia

    musc = _nodi_da_muscolatura_diffusa(distretto, dettaglio)
    if musc:
        return musc

    organo = _nodi_da_organo_cavitario(distretto, dettaglio)
    if organo:
        return organo

    if placeholder:
        da_tessuto = _nodi_da_tessuto_esplicito(distretto, dettaglio)
        return da_tessuto or []

    if _RX_VERTEBRA_SINGOLA.match(d_norm or ""):
        return [d_norm.upper()]

    segmento = _nodi_segmento_da_distretto(distretto)
    if segmento and espandi_segmento:
        # Restringe al sotto-tratto effettivamente descritto (es. «dorsale media» → D5–D8).
        return list(restringi_segmento_per_tratto(tuple(segmento), f"{distretto} {dettaglio}"))

    explicit, needs_lat = _nodo_esplicito_da_distretto(distretto)
    if explicit:
        if lat:
            return [_nodo_con_lateralita(explicit, lat)]
        if needs_lat:
            return [f"{explicit} DX", f"{explicit} SN"]
        return [explicit]

    da_tessuto = _nodi_da_tessuto_esplicito(distretto, dettaglio)
    if da_tessuto:
        return da_tessuto

    modulo_info = _modulo_da_distretto_regionale(distretto)
    if modulo_info and not _distretto_ha_struttura_specifica(distretto, dettaglio):
        modulo, needs_lat_mod = modulo_info
        modulo = _modulo_con_lateralita(modulo, lat if needs_lat_mod else None)
        return [f"{_MARKER_MODULO}{modulo}"]

    if segmento and not espandi_segmento:
        modulo_info = _modulo_da_distretto_regionale(distretto)
        if modulo_info:
            modulo, needs_lat_mod = modulo_info
            modulo = _modulo_con_lateralita(modulo, lat if needs_lat_mod else None)
            return [f"{_MARKER_MODULO}{modulo}"]

    base = _nodo_base_da_distretto(distretto)
    if re.match(r"^(C[1-7]|D(?:[1-9]|1[0-2])|L[1-5]|Sacro|Occipite)$", base, re.I):
        if d_norm in {k.lower() for k in _DISTRETTO_NODO} or _RX_VERTEBRA_SINGOLA.match(d_norm or ""):
            return [base.upper() if len(base) <= 3 else base]
    if lat:
        return [_nodo_con_lateralita(base, lat)]
    if "capsula" in base.lower() or "fascia" in base.lower() or "scafoide" in base.lower():
        return [f"{base} DX", f"{base} SN"]
    return [base]


def _nodo_base_da_distretto(distretto: str) -> str:
    d = _distretto_normalizzato(distretto)
    if d in _DISTRETTO_NODO:
        return _DISTRETTO_NODO[d]
    for term in sorted(_DISTRETTO_NODO.keys(), key=len, reverse=True):
        if term in d or d.startswith(term):
            return _DISTRETTO_NODO[term]
    return distretto.strip()


def _nodo_con_lateralita(base: str, lat: Optional[str]) -> str:
    b = (base or "").strip()
    if not b:
        return b
    if re.search(r"\s+(?:DX|SN)\s*$", b, re.IGNORECASE):
        return b
    # Vertebre / strutture centrali: niente suffisso
    if re.match(r"^(C[1-8]|D(?:[1-9]|1[0-2])|L[1-5]|Sacro|Occipite)$", b, re.I):
        return b
    if lat and lat in ("DX", "SN"):
        return f"{b} {lat}"
    return b


def _infer_modulo(nodo: str, distretto: str = "") -> str:
    low = (nodo or "").lower()
    d = _distretto_normalizzato(distretto)
    ctx = _modulo_da_distretto_regionale(distretto or "")
    if ctx and not _nodo_esplicito_da_distretto(distretto or "")[0]:
        # coerenza modulo↔distretto regionale (es. scaleni su palpazione cervicale)
        if any(t in d for t in ("cervicale", "collo", "nuca")) or "scalen" in low:
            return ctx[0]
    if any(x in low for x in ("temporomandibol", "mandibol", "atm", "trigemin")):
        return "Modulo Cranio-Facciale"
    if low.startswith("modulo "):
        return (nodo or "").strip()
    if any(x in low for x in ("scalen", "cervic", "occip")):
        return "Modulo Occipito-Cervico-Toracico"
    if any(x in low for x in ("l1", "l2", "l3", "l4", "l5", "lomb", "sacro", "d12", "d7")):
        return "Modulo Costo-Toraco-Lombare"
    if " sn" in low or low.endswith(" sn"):
        if any(
            x in low
            for x in ("tibio", "tarsic", "cavigl", "piede", "podalic", "alluce", "metatarso", "falange")
        ):
            return "Modulo Podalico-Crurale SN"
        if any(
            x in low
            for x in (
                "ginocchio",
                "anca",
                "coxo",
                "fascia lata",
                "crurale",
                "plantare",
                "glute",
                "trocanter",
                "piriform",
                "aponeurosi glute",
            )
        ):
            return "Modulo Addomino-Pelvi-Crurale SN"
        return "Modulo Scapolo-Palmare SN"
    if " dx" in low or low.endswith(" dx"):
        if any(
            x in low
            for x in ("tibio", "tarsic", "cavigl", "piede", "podalic", "alluce", "metatarso", "falange")
        ):
            return "Modulo Podalico-Crurale DX"
        if any(
            x in low
            for x in (
                "ginocchio",
                "anca",
                "coxo",
                "fascia lata",
                "crurale",
                "plantare",
                "glute",
                "trocanter",
                "piriform",
                "aponeurosi glute",
            )
        ):
            return "Modulo Addomino-Pelvi-Crurale DX"
        return "Modulo Scapolo-Palmare DX"
    if any(
        x in low
        for x in ("ginocchio", "anca", "coxo", "glute", "trocanter", "piriform")
    ):
        return "Modulo Addomino-Pelvi-Crurale"
    if any(x in low for x in ("spalla", "gleno", "gomito", "scafoide", "palmare")):
        return "Modulo Scapolo-Palmare"
    return ""


def _split_righe_cliniche(raw: str) -> List[str]:
    """Atomizza un blocco d'esame in righe «un distretto per riga».

    Separa su newline, bullet (•●-*), «;» e «·»; rimuove l'eventuale intestazione di
    sezione in testa («Alla valutazione:», «All'esame:», …); ricongiunge i frammenti
    privi di distretto alla descrizione precedente e separa i distretti uniti da «e/ed»
    («cervicale e spalle rigide» → due righe). Così OGNI reperto distrettuale gradabile
    può diventare la DS corrispondente, invece di restare schiacciato in una sola riga.
    """
    text = (raw or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    lines: List[str] = []
    for block in text.split("\n"):
        block = _RX_LABEL_SEZIONE_LEADING.sub("", block.strip()).strip()
        if not block:
            continue
        parts = re.split(r"\s*[•●·;]\s*|\s(?=-\s+\S)", block)
        parts = [re.sub(r"^[•\-\*●]\s*", "", p.strip()) for p in parts if p and p.strip()]
        atomiche: List[str] = []
        for p in _atomizza_per_distretto(parts):
            atomiche.extend(_esplodi_distretti_congiunti(p))
        for p in atomiche:
            p = p.strip()
            if len(p) >= 4:
                lines.append(p)
    return [ln for ln in lines if ln]


# Distretto anatomico in testa alla riga ma senza «:» → forma canonica «Distretto: reperto».
# Riusa i nomi distretto già gestiti dall'estrazione DS, così una nota d'esame popolata in
# prosa («Ginocchio sinistro limitazione in torsione») diventa parsabile e uniforme.
_RX_DISTRETTO_LEADING = re.compile(
    r"^(?P<distr>"
    r"(?:rachide\s+)?"
    r"(?:cervicale|collo|nuca|dorsale|toracic[oa]|lombare|lombari|lombosacrale|schiena|"
    r"sacro|sacroiliac[ao]|bacino|pelvi|"
    r"spalle?|gomit[oi]|pols[oi]|man[oi]|bracci[oa]|avambraccio|"
    r"anc[ae]|ginocchi[oa]|cavigli[ae]|pied[ei]|alluce|cosci[ae]|femore|tibia|perone|"
    r"clavicol\w*|trocanter\w*|glute[oi]|scapola|"
    r"atm|mandibola|temporomandibolare)"
    r"(?:\s+(?:sinistr[oa]|destr[oa]|dx|sn|sx))?"
    r")\s+(?P<rest>[^:\s].*\S)\s*$",
    re.IGNORECASE | re.UNICODE,
)

# Livello 1 DS: solo se nel testo c'è già un segnale clinico (non anatomia “neutra”).
_RX_SEGNALE_CLINICO_FORMATO = re.compile(
    r"(?i)\b("
    r"limitazion\w*|limitat\w*|rom\b|mobilit\w*|rigidit\w*|deficit\w*|ridott\w*|blocc\w*|"
    r"ipomobil\w*|iperton\w*|tension\w*|dolor\w*|tart\b|restriz\w*|valgism\w*|"
    r"iperlass\w*|resistenz\w*|impedit\w*"
    r")\b"
)

_RX_LAT_IN_RIGA = re.compile(
    r"(?i)\b(?P<lat>sinistr[oa]|destr[oa]|bilateral\w*|dx|sn|sx)\b"
)


def _etichetta_distretto_con_lato(distretto: str, testo: str) -> str:
    """Aggiunge sx/dx all'etichetta solo se già espliciti nel testo (no inventione)."""
    d = str(distretto or "").strip()
    if not d:
        return d
    m = _RX_LAT_IN_RIGA.search(str(testo or ""))
    if not m:
        return d
    lat = (m.group("lat") or "").lower()
    if re.match(r"(?i)^bilateral", lat):
        return d
    if re.search(r"(?i)\b(?:sinistr|sn|sx)\b", lat):
        if re.search(r"(?i)\b(?:sinistr|sn|sx)\b", d):
            return d
        return f"{d} sinistro" if not d.lower().endswith(("a", "e")) else f"{d} sinistra"
    if re.search(r"(?i)\b(?:destr|dx)\b", lat):
        if re.search(r"(?i)\b(?:destr|dx)\b", d):
            return d
        return f"{d} destro" if not d.lower().endswith(("a", "e")) else f"{d} destra"
    return d


def _regioni_maggiori_distinte(testo: str) -> List[str]:
    """Regioni maggiori mutuamente esclusive citate (non come solo paragone)."""
    info = _regioni_nel_testo(testo)
    out: List[str] = []
    for _pos, label, is_paragone in info:
        if is_paragone:
            continue
        if label not in out:
            out.append(label)
    return out


def canonicalizza_riga_nota_esame(riga: str) -> str:
    """
    Livello 1 (auto-safe): porta la riga in forma ``Distretto: reperto`` se il distretto
    è **già** nel testo. Non inventa anatomia né intensità.

    Casi:
    - ``Ginocchio sinistro limitazione…`` → ``Ginocchio sinistro: limitazione…``
    - ``Mobilità cervicale limitata`` → ``Cervicale: Mobilità cervicale limitata``
    - ``Valutazione funzionale: …cervicale…`` → ``Cervicale: …`` (recupero da placeholder)
    - senza distretto / più regioni ambigue / senza segnale clinico → invariata
    """
    s = re.sub(r"^[•\-\*●]\s*", "", str(riga or "").strip())
    if not s:
        return s

    # Placeholder «Valutazione funzionale: / Reperto clinico:» → distretto reale dal dettaglio
    if ":" in s:
        pref, det = s.split(":", 1)
        pref_s, det_s = pref.strip(), det.strip()
        if pref_s and det_s and _distretto_e_placeholder(pref_s):
            regioni = _regioni_maggiori_distinte(det_s)
            if len(regioni) > 1:
                return s  # ambiguo
            recuperato = regioni[0] if regioni else _rileva_distretto_canonico(det_s)
            if recuperato:
                etichetta = _etichetta_distretto_con_lato(recuperato, det_s)
                return f"{etichetta}: {det_s}"
        return s

    # Più regioni maggiori → non auto-completare (Livello 2)
    regioni = _regioni_maggiori_distinte(s)
    if len(regioni) > 1:
        return s

    m = _RX_DISTRETTO_LEADING.match(s)
    if m:
        distr = (m.group("distr") or "").strip()
        rest = (m.group("rest") or "").strip()
        if distr and rest:
            # Evita «Cervicale: e lombare…» se il resto cita un'altra regione
            if _regioni_maggiori_distinte(rest):
                rest_regs = _regioni_maggiori_distinte(rest)
                pref_lab = _regione_prefisso(distr)
                if any(r != pref_lab for r in rest_regs):
                    return s
            distr = distr[0].upper() + distr[1:]
            return f"{distr}: {rest}"

    # Distretto non in testa (es. «Mobilità cervicale limitata», «ROM ginocchio sx ridotto»)
    if not _RX_SEGNALE_CLINICO_FORMATO.search(s):
        return s
    distretto = regioni[0] if regioni else _rileva_distretto_canonico(s)
    if not distretto:
        return s
    etichetta = _etichetta_distretto_con_lato(distretto, s)
    return f"{etichetta}: {s}"


def canonicalizza_note_esame(lines: Any) -> Any:
    """Applica `canonicalizza_riga_nota_esame` a una stringa o lista di note d'esame."""
    if isinstance(lines, str):
        return canonicalizza_riga_nota_esame(lines)
    if isinstance(lines, list):
        return [canonicalizza_riga_nota_esame(str(x)) for x in lines if str(x).strip()]
    return lines


def _norm_key_nota(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower().rstrip(".")


# Alias Gemini / export: reperti palpatori/ROM finiti fuori dallo schema SSOT.
# Senza confluenza → DS collassano (note vuote) anche se i fatti sono in O.
_ALIAS_REPERTO_O_KEYS: Tuple[str, ...] = (
    "limitazioni_funzionali",
    "segni_clinici",
    "Palpazione",
    "palpazione",
    "Movimenti",
    "movimenti",
)
# Solo lim/segni strutturali (ex-P3 ROM/valgismo/asimmetrie): mai alias Gemini.
CONFLUISCI_LIM_SEGNI_KEYS: Tuple[str, ...] = (
    "limitazioni_funzionali",
    "segni_clinici",
)
_RX_REPERTO_S_LEAK = re.compile(
    r"(?i)\b(?:la\s+paziente\s+riferisce|il\s+paziente\s+riferisce|riferisce\s+che|"
    r"la\s+voce\s+non\s+arriva|mancanza\s+di\s+spinta|gesto\s+ansioso|"
    r"braccia\s+sono\s+pesanti)\b"
)
_RX_ALIAS_REPERTO_SEGNALE = re.compile(
    r"(?i)\b(?:"
    r"limitaz\w*|limitat\w*|tension\w*|tesi\b|indolenz\w*|dolorabilit\w*|"
    r"palpaz\w*|rigid\w*|valgism\w*|test\b|jobe|impingement|coracoacrom\w*|"
    r"positivo|negativo|rom\b|estensione|flessione|rotazion\w*|abduzion\w*"
    r")\b"
)
_ALIAS_REPERTO_MAX_LINES = 16


def confluisci_reperti_funzionali_in_note_esame(
    objective: Dict[str, Any],
    *,
    keys: Optional[Sequence[str]] = None,
) -> int:
    """
    Fa confluire nella nota d'esame (``osservazioni_esame``) ogni riga DS-determinante
    presente in ``limitazioni_funzionali`` o ``segni_clinici`` (valutazioni, osservazioni,
    test funzionali che descrivono una condizione → DS). La nota d'esame diventa così la
    fonte unica per la generazione delle DS.

    Conservativo: aggiunge solo righe riconosciute dal parser DS (distretto anatomico +
    intensità clinica), in forma canonica, senza duplicati e **senza svuotare** i campi
    sorgente (resa invariata). Ritorna il numero di righe aggiunte.

    ``keys``: sottoinsieme di chiavi O da cui promuovere (default: tutte le alias).
    Usare ``CONFLUISCI_LIM_SEGNI_KEYS`` dopo seed autorità per non reintrodurre
    Palpazione/Movimenti Gemini (varianza) ma salvare ROM/valgismo ex-P3.
    """
    if not isinstance(objective, dict):
        return 0
    raw_oxe = objective.get("osservazioni_esame")
    if isinstance(raw_oxe, str):
        oxe = _split_righe_cliniche(raw_oxe)
    elif isinstance(raw_oxe, list):
        oxe = [str(x).strip() for x in raw_oxe if str(x).strip()]
    else:
        oxe = []
    seen = {_norm_key_nota(x) for x in oxe}
    added = 0
    alias_added = 0
    use_keys = tuple(keys) if keys is not None else _ALIAS_REPERTO_O_KEYS
    for key in use_keys:
        raw = objective.get(key)
        if raw is None or raw == "":
            continue
        righe: List[str] = []
        if isinstance(raw, list):
            for x in raw:
                righe.extend(_split_righe_cliniche(str(x)))
        elif isinstance(raw, str) and raw.strip():
            # Alias lunghi (es. Movimenti con loop LLM): split per frase, non solo newline.
            if key.lower() in ("palpazione", "movimenti") and "\n" not in raw:
                for piece in re.split(r"(?<=[.:;])\s+", raw):
                    piece = piece.strip(" -•\t")
                    if piece:
                        righe.append(piece)
            else:
                righe.extend(_split_righe_cliniche(raw))
        is_alias = key.lower() in ("palpazione", "movimenti")
        for r in righe:
            if len(r) > 1500:
                continue  # anti-blob: non e' una riga clinica
            if _RX_REPERTO_S_LEAK.search(r):
                continue
            if is_alias and alias_added >= _ALIAS_REPERTO_MAX_LINES:
                break
            if is_alias and not _RX_ALIAS_REPERTO_SEGNALE.search(r):
                continue
            candidate = r
            # Alias Gemini spesso senza «Distretto:» → prefissa se riconoscibile.
            if is_alias and ":" not in r[:48]:
                dist = _rileva_distretto_canonico(r)
                if dist:
                    candidate = f"{dist}: {r}"
            canon = canonicalizza_riga_nota_esame(candidate)
            if not parse_riga_nota_esame(canon):
                continue
            k = _norm_key_nota(canon)
            if not k or k in seen:
                continue
            seen.add(k)
            oxe.append(canon)
            added += 1
            if is_alias:
                alias_added += 1
    if added:
        objective["osservazioni_esame"] = oxe
    return added


# Segnale clinico sufficiente per tenere un atomo dopo lo split per virgola
# (evita frammenti solo anatomici tipo «lombare dx» senza reperto).
_RX_ATOMO_SEGNALE = re.compile(
    r"(?i)\b(?:"
    r"palpaz\w*|dolorabilit\w*|dolor\w*|dolent\w*|"
    r"tension\w*|tes[oaie]\b|iperton\w*|contrattur\w*|"
    r"rigid\w*|blocc\w*|limitaz\w*|limitat\w*|mobilit\w*|rom\b|"
    r"pression\w*|gonfior\w*|edem\w*|trigger|tart\b|"
    r"fascial\w*|scalen\w*|metatars\w*|capsul\w*|plantar\w*|"
    r"sotto\s+(?:il\s+)?pied|paravertebr\w*|colonna|"
    r"maxillo|mandibol|ipomobil\w*|restriz\w*"
    r")\b"
)


def _lato_ereditabile_da_dettaglio(distretto: str, dettaglio: str) -> Optional[str]:
    """Lateralità unica del blocco; None se bilaterale / ambigua / assente."""
    blob = f"{distretto or ''} {dettaglio or ''}"
    if _RX_BILATERALE.search(blob):
        return None
    has_dx = bool(re.search(r"(?i)\b(?:destr\w*|dx)\b", blob))
    has_sn = bool(re.search(r"(?i)\b(?:sinistr\w*|sn|sx)\b", blob))
    if has_dx and has_sn:
        return None
    return _estrai_lateralita(distretto, dettaglio)


_RX_SEGNALE_TESSUTO_STRUTTURA = re.compile(
    r"(?i)\b(?:"
    r"muscol\w*|scalen\w*|fascial\w*|fascia\w*|aponeuros\w*|"
    r"paravertebr\w*|capsul\w*|plantar\w*|articolaz\w*"
    r")\b"
)
_RX_QUAL_REPERTO_TESSUTO = re.compile(
    r"(?i)^(tensione|rigidit\w*|iperton\w*|contrattur\w*)\b"
)


def _esplodi_tessuti_congiunti_in_dettaglio(dettaglio: str) -> List[str]:
    """Atomizza «tensione muscolare (scaleni) e fasciale profonda» in 2 reperti.

    Split su «e/ed» solo fuori dalle parentesi e solo se ≥2 pezzi hanno segnale
    tessuto/struttura (muscolare/scaleni vs fasciale/fascia…). Il qualificatore
    iniziale (tensione/rigidità…) viene ereditato dal pezzo nudo («fasciale profonda»).
    """
    s = (dettaglio or "").strip()
    if not s or not re.search(r"(?i)\s+e(?:d)?\s+", s):
        return [s] if s else []
    chunks: List[str] = []
    start = 0
    depth = 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "(":
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0:
            m = re.match(r"(?i)\s+e(?:d)?\s+", s[i:])
            if m:
                piece = s[start:i].strip(" ,;")
                if piece:
                    chunks.append(piece)
                i += m.end()
                start = i
                continue
        i += 1
    tail = s[start:].strip(" ,;")
    if tail:
        chunks.append(tail)
    if len(chunks) <= 1:
        return [s]
    with_tissue = [c for c in chunks if _RX_SEGNALE_TESSUTO_STRUTTURA.search(c)]
    if len(with_tissue) < 2:
        return [s]
    m_qual = _RX_QUAL_REPERTO_TESSUTO.match(chunks[0])
    qual = m_qual.group(1) if m_qual else None
    out: List[str] = []
    for c in chunks:
        if not _RX_SEGNALE_TESSUTO_STRUTTURA.search(c):
            if out:
                out[-1] = f"{out[-1]} e {c}"
            else:
                out.append(c)
            continue
        if qual and not _RX_QUAL_REPERTO_TESSUTO.match(c):
            c = f"{qual} {c}"
        out.append(c)
    return out if len(out) >= 2 else [s]


def espandi_atomi_riga_nota_esame(riga: str) -> List[str]:
    """
    Spezza «Distretto: reperto A, reperto B, …» in atomi indipendenti.

    Contratto: ogni reperto clinico atomico deve poter mappare a nodi DS propri
    (es. dolorabilità cervicale → C1–C7 e scaleno teso → M.scaleno, non solo scaleno).
    Frammenti senza segnale clinico vengono scartati. Se il blocco ha un solo lato
    attestato, lo eredita l'atomo senza lato proprio.

    Prima dello split si riconcilia il prefisso sul dettaglio intero (anti-mislabel).
    Se una clausola senza segnale porta lateralità/monolateralità, non si atomizza
    (evita di perdere «ATM: … a destra, tensione a sinistra»).
    Anche «muscolare (scaleni) e fasciale profonda» → 2 atomi tessuto.
    """
    raw = (riga or "").strip()
    if not raw:
        return []
    if _RX_TART_BULLET.match(raw):
        return [raw]
    m = _RX_NOTA_BULLET.match(raw)
    if not m:
        return [raw]
    distretto = (m.group("distretto") or "").strip()
    dettaglio = (m.group("dettaglio") or "").strip()
    if not distretto or not dettaglio:
        return [raw]
    distretto_ric = riconcilia_distretto_da_testo(distretto, dettaglio)
    dettaglio_use = (
        dettaglio
        if distretto_ric == distretto
        else _pulisci_dettaglio_per_ancoraggio(dettaglio)
    )
    distretto = distretto_ric or distretto
    parts = [p.strip(" .;") for p in re.split(r",\s*", dettaglio_use) if p and p.strip()]
    # Livello 2b: tessuto congiunto («… e fasciale …») dentro ogni pezzo virgola
    flat: List[str] = []
    for p in parts:
        flat.extend(_esplodi_tessuti_congiunti_in_dettaglio(p))
    parts = [p.strip(" .;") for p in flat if p and p.strip()]
    if len(parts) <= 1:
        if distretto_ric != (m.group("distretto") or "").strip():
            return [f"{distretto}: {dettaglio_use}"]
        return [raw]
    # Clausole solo-laterality senza segnale → non spezzare (un unico reperto multi-lato)
    for p in parts:
        if _RX_ATOMO_SEGNALE.search(p):
            continue
        if _estrai_lateralita(distretto, p) or re.search(
            r"(?i)\b(?:monolater\w*|bilater\w*|entramb\w*)\b", p
        ):
            if distretto_ric != (m.group("distretto") or "").strip():
                return [f"{distretto}: {dettaglio_use}"]
            return [raw]
    lat_eredit = _lato_ereditabile_da_dettaglio(distretto, dettaglio_use)
    out: List[str] = []
    for p in parts:
        if len(p) < 3 or not _RX_ATOMO_SEGNALE.search(p):
            continue
        atom_det = p
        if lat_eredit and not _estrai_lateralita(distretto, p):
            atom_det = f"{p} {'destra' if lat_eredit == 'DX' else 'sinistra'}"
        out.append(f"{distretto}: {atom_det}")
    return out or [raw]


def is_reperto_strutturale_nota(dettaglio: str) -> bool:
    """
    True se il reperto è strutturale/palpatorio (obbliga ≥1 nodo DS).

    Funzionale puro (mobilità/ROM/carico/vassoio senza marker strutturale) → False.
    """
    d = str(dettaglio or "").strip()
    if not d:
        return False
    if re.search(
        r"(?i)\b(?:"
        r"palpaz\w*|dolorabilit\w*|tension\w*|tes[oaie]\b|iperton\w*|"
        r"contrattur\w*|trigger|tart\b|sticky|fascial\w*|scalen\w*|"
        r"gonfior\w*|edem\w*|metatars\w*|capsul\w*|plantar\w*|"
        r"sotto\s+(?:il\s+)?pied|rigid\w*|blocc\w*|pression\w*|"
        r"paravertebr\w*|colonna|maxillo|mandibol|dolor\w*\s+alla\s+palpaz"
        r")\b",
        d,
    ):
        return True
    return False


def is_reperto_funzionale_puro_nota(dettaglio: str) -> bool:
    """True se solo funzionale (mobilità/carico/ADL) senza reperto strutturale."""
    d = str(dettaglio or "").strip()
    if not d or is_reperto_strutturale_nota(d):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:"
            r"mobilit\w*|rom\b|caric[oa]\b|vassoio|accavall\w*|"
            r"difficolt[aà]\s+a|limitazione\s+funzionale|"
            r"deambul\w*|equilibrio|calzini"
            r")\b",
            d,
        )
    )


def _norm_nodo_ds_key(nodo: str) -> str:
    s = str(nodo or "").strip()
    if s.startswith(_MARKER_MODULO):
        s = s[len(_MARKER_MODULO) :].strip()
    return re.sub(r"\s+", " ", s).lower()


def _righe_note_esame(objective: Dict[str, Any]) -> List[str]:
    """Solo ``osservazioni_esame`` (SSOT). Segni/lim → note via confluisci, non qui."""
    from core.osservazioni_esame_referto import filtra_metadati_righe_note_esame

    lines: List[str] = []
    raw = objective.get("osservazioni_esame")
    chunk: List[str] = []
    if isinstance(raw, list):
        for x in raw:
            s = str(x).strip()
            if s:
                chunk.extend(_split_righe_cliniche(s))
    elif isinstance(raw, str) and raw.strip():
        chunk.extend(_split_righe_cliniche(raw))
    chunk = filtra_metadati_righe_note_esame(chunk)
    # Livello 1: formato Distretto: se il distretto è già nel testo
    chunk = [canonicalizza_riga_nota_esame(ln) for ln in chunk]
    # Livello 2: atomizza reperti multipli nella stessa riga (virgola)
    expanded: List[str] = []
    for ln in chunk:
        expanded.extend(espandi_atomi_riga_nota_esame(ln))
    lines.extend(expanded)
    return lines


def iter_atomi_strutturali_note_esame(objective: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Atomi strutturali delle note d'esame con nodi DS attesi (parseabili).

    Usato dal gate ``O_NOTE_DS_GAP``. Esclusi: funzionale puro, negazione/normalità,
    meta d'esame non ancorabile. Solo atomi che il motore note→DS sa mappare.
    """
    if not isinstance(objective, dict):
        return []
    out: List[Dict[str, Any]] = []
    for riga in _righe_note_esame(objective):
        m = _RX_NOTA_BULLET.match((riga or "").strip())
        dettaglio = (m.group("dettaglio") if m else riga) or ""
        if is_reperto_funzionale_puro_nota(dettaglio):
            continue
        if not is_reperto_strutturale_nota(dettaglio):
            if not _RX_TART_BULLET.match((riga or "").strip()):
                continue
        try:
            from core.ds_gravita_tc import ha_negazione_o_normalita

            if ha_negazione_o_normalita(dettaglio):
                continue
        except Exception:
            pass
        # Meta procedurali («ha incluso … palpazione») senza reperto ancorabile
        if re.search(
            r"(?i)\b(?:ha\s+incluso|incluso|includere)\b.*\b(?:palpaz|test\s+di)\b",
            dettaglio,
        ) and not re.search(
            r"(?i)\b(?:dolorabilit|tension|rigid|scalen|metatars|gonfior)\w*",
            dettaglio,
        ):
            continue
        parsed = parse_riga_nota_esame(riga)
        if not parsed:
            continue
        nodi = [
            _norm_nodo_ds_key(str(n))
            for n in (parsed.get("nodi_candidati") or [])
            if n
        ]
        if not nodi:
            continue
        out.append({"riga": riga, "nodi_attesi": nodi, "parse_ok": True})
    return out


def note_ds_coverage_gaps(soap: Dict[str, Any]) -> List[str]:
    """
    Atomi strutturali parseabili in note i cui nodi attesi mancano in DS.

    Confini: funzionale puro, negazione/normalità e note non mappabili dal motore
    non generano gap (il gate misura copertura sync, non recall del parser).
    """
    if not isinstance(soap, dict):
        return []
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return []
    actual: set = set()
    for item in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(item, dict):
            continue
        actual.add(_norm_nodo_ds_key(str(item.get("nodo_specifico") or item.get("nodo") or "")))
    actual.discard("")
    gaps: List[str] = []
    for atom in iter_atomi_strutturali_note_esame(obj):
        riga = str(atom.get("riga") or "")
        attesi = [n for n in (atom.get("nodi_attesi") or []) if n]
        if not attesi:
            continue
        if set(attesi).issubset(actual):
            continue
        missing = [n for n in attesi if n not in actual]
        gaps.append(f"missing:{riga[:80]}→{missing[:6]}")
    return gaps


def parse_riga_nota_esame_tart(riga: str) -> Optional[Dict[str, Any]]:
    """Estrae distretto, TART e note da «Distretto: TART N (…) su …»."""
    m = _RX_TART_BULLET.match((riga or "").strip())
    if not m:
        return None
    distretto = (m.group("distretto") or "").strip()
    grado = m.group("grado") or ""
    label = (m.group("label") or "").strip()
    dettaglio = (m.group("dettaglio") or "").strip()
    # Ri-ancora al distretto realmente descritto se il prefisso lo contraddice; in tal caso
    # l'ancoraggio usa il dettaglio ripulito dai riferimenti di paragone (la nota resta intera).
    distretto_ric = riconcilia_distretto_da_testo(distretto, dettaglio)
    dettaglio_ancora = dettaglio if distretto_ric == distretto else _pulisci_dettaglio_per_ancoraggio(dettaglio)
    distretto = distretto_ric
    tart_t = _tart_t_da_grado_e_label(grado, label)
    # Riga «TART N» esplicita: l'operatore ha già sintetizzato un valore globale →
    # lo riportiamo sullo slot T (sintesi = quel numero), poi arricchiamo con gli
    # altri fattori eventualmente descritti nel dettaglio testuale.
    tart_full = dict(_infer_tart_full_da_testo(dettaglio))
    tart_full["T"] = max(int(tart_full.get("T", 0) or 0), tart_t)
    nodi_candidati = _nodi_candidati_per_distretto(distretto, dettaglio_ancora, espandi_segmento=True)
    note_parts = [f"{distretto}: TART {tart_t}"]
    if label:
        note_parts.append(f"({label})")
    if dettaglio:
        note_parts.append(f"su {dettaglio.rstrip('.')}")
    return _parsed_row(distretto, nodi_candidati, tart_t, note_parts, riga, tart_full=tart_full)


# «Sensazione di…» senza marker d'esame = voce paziente, non reperto → no DS automatica
_RX_SENSAZIONE_SOGGETTIVA = re.compile(r"(?i)\bsensazione\s+di\b")
_RX_MARKER_ESAME_OBIETTIVO = re.compile(
    r"(?i)\b("
    r"palpaz\w*|trigger|tart\b|tension\w*|rigid\w*|dolorab\w*|iperton\w*|"
    r"duro|dura|dolente|chiusura|restriz\w*|limitazion\w*|rom\b|blocc\w*|"
    r"ipomobil\w*|grado|moderato|lieve|marcato|forte"
    r")\b"
)


def _dettaglio_solo_voce_paziente(dettaglio: str) -> bool:
    d = str(dettaglio or "").strip()
    if not d or not _RX_SENSAZIONE_SOGGETTIVA.search(d):
        return False
    return not bool(_RX_MARKER_ESAME_OBIETTIVO.search(d))


def parse_riga_nota_esame_generica(riga: str) -> Optional[Dict[str, Any]]:
    """«Distretto: descrizione» senza TART numerico (output tipico dell'AI in osservazioni_esame)."""
    raw = (riga or "").strip()
    if _RX_TART_BULLET.match(raw):
        return None
    m = _RX_NOTA_BULLET.match(raw)
    if not m:
        return None
    distretto = (m.group("distretto") or "").strip()
    dettaglio = (m.group("dettaglio") or "").strip()
    if _RX_SKIP_DISTRETTO.search(distretto):
        return None
    # Pezzi O troncati ASR («… Granc.») o monchi → no DS automatica
    try:
        from core.osservazioni_esame_referto import (
            e_clausola_o_asr_troncata,
            strip_coda_asr_troncata_o,
        )

        if e_clausola_o_asr_troncata(raw) or e_clausola_o_asr_troncata(dettaglio):
            return None
        cleaned = strip_coda_asr_troncata_o(f"{distretto}: {dettaglio}")
        if not cleaned:
            return None
        if ":" in cleaned[:48]:
            distretto, dettaglio = cleaned.split(":", 1)
            distretto = distretto.strip()
            dettaglio = dettaglio.strip().rstrip(".")
    except Exception:
        pass
    # Voce paziente pura («sensazione di…») senza marker d'esame → non genera DS automatica
    if _dettaglio_solo_voce_paziente(dettaglio):
        return None
    # Ri-ancora al distretto realmente descritto se il prefisso lo contraddice; in tal caso
    # l'ancoraggio usa il dettaglio ripulito dai riferimenti di paragone (la nota resta intera).
    distretto_ric = riconcilia_distretto_da_testo(distretto, dettaglio)
    dettaglio_ancora = dettaglio if distretto_ric == distretto else _pulisci_dettaglio_per_ancoraggio(dettaglio)
    distretto = distretto_ric
    # Test cuffia / empty-can mal etichettati Polso/mano → Spalla (corpus-general)
    try:
        from core.distretto_da_master import ritolola_titolo_se_corpo_master

        distretto = ritolola_titolo_se_corpo_master(distretto, dettaglio) or distretto
    except Exception:
        pass
    # Normale/negativo esplicito → nessuna DS automatica (anche se il distretto è ancorabile).
    try:
        from core.ds_gravita_tc import ha_negazione_o_normalita

        if ha_negazione_o_normalita(dettaglio):
            return None
    except Exception:
        pass
    tart_full = _infer_tart_full_da_testo(dettaglio)
    tart_t = max(int(tart_full.get(k, 0) or 0) for k in ("T", "A", "R", "Tenderness"))
    candidati = _nodi_candidati_per_distretto(distretto, dettaglio_ancora, espandi_segmento=False)
    nodi_candidati = _riduci_candidati_osservazione_generica(distretto, dettaglio_ancora, candidati)
    if tart_t <= 0:
        # Nota d'esame con distretto anatomico ancorabile ma senza marker di severità
        # (es. «ATM / trigemino: Maxillo-mandibolare (sinistra)») → Tc minimo 1.
        # Niente candidati → nessuna DS inventata.
        if not nodi_candidati:
            return None
        tart_t = 1
        tart_full = {"T": 1, "A": 0, "R": 0, "Tenderness": 0}
    note_parts = [f"{distretto}: {dettaglio.rstrip('.')}"]
    return _parsed_row(distretto, nodi_candidati, tart_t, note_parts, riga, tart_full=tart_full)


def parse_riga_nota_esame(riga: str) -> Optional[Dict[str, Any]]:
    return parse_riga_nota_esame_tart(riga) or parse_riga_nota_esame_generica(riga)


def _parsed_row(
    distretto: str,
    nodi_candidati: List[str],
    tart_t: int,
    note_parts: List[str],
    riga: str,
    tart_full: Optional[Dict[str, int]] = None,
) -> Optional[Dict[str, Any]]:
    nodi = [n for n in nodi_candidati if n]
    if not nodi:
        return None  # type: ignore[return-value]
    note = " ".join(note_parts)[:900]
    return {
        "distretto": distretto,
        "nodo_candidato": nodi[0],
        "nodi_candidati": nodi,
        "tart_t": tart_t,
        "tart_full": dict(tart_full) if isinstance(tart_full, dict) else None,
        "note": note,
        "tessuto_clinico": _inferisci_tessuto_clinico(distretto, note),
        "riga_origine": riga.strip()[:500],
    }


def _ds_base_fields(parsed: Dict[str, Any], tart_t: int) -> Dict[str, Any]:
    distretto = str(parsed.get("distretto") or "").strip()
    tessuto = parsed.get("tessuto_clinico") or _inferisci_tessuto_clinico(
        distretto, str(parsed.get("note") or "")
    )
    tart_full = parsed.get("tart_full")
    if isinstance(tart_full, dict) and any(
        int(tart_full.get(k, 0) or 0) for k in ("T", "A", "R", "Tenderness")
    ):
        tart = {
            "T": max(0, min(3, int(tart_full.get("T", 0) or 0))),
            "A": max(0, min(3, int(tart_full.get("A", 0) or 0))),
            "R": max(0, min(3, int(tart_full.get("R", 0) or 0))),
            "Tenderness": max(0, min(3, int(tart_full.get("Tenderness", 0) or 0))),
        }
    else:
        # Nessun fattore separabile dal testo: il Tc di sintesi resta sullo slot T
        # (la DS ha comunque sempre una gravità).
        tart = {"T": tart_t, "A": 0, "R": 0, "Tenderness": 0}
    return {
        "distretto_osservazione": distretto,
        "tessuto": tessuto or "—",
        "tart": tart,
        "note": str(parsed.get("note") or "")[:900],
        "stato_rilevazione": "🤖 Automatica",
        "origine": "note_esame_tart",
        "riga_origine": parsed.get("riga_origine"),
    }


def ds_da_riga_nota_esame(
    parsed: Dict[str, Any],
    *,
    master_df: Any = None,
) -> Optional[Dict[str, Any]]:
    nodo_raw = str(parsed.get("nodo_candidato") or "").strip()
    if not nodo_raw:
        return None
    tart_t = max(0, min(3, int(parsed.get("tart_t") or 1)))
    base = _ds_base_fields(parsed, tart_t)

    if nodo_raw.startswith(_MARKER_MODULO):
        modulo = nodo_raw[len(_MARKER_MODULO) :].strip()
        return {
            **base,
            "nodo_specifico": modulo,
            "nodo": modulo,
            "regione": modulo,
            "modulo": modulo,
            "ancoraggio": "modulo_distrettuale",
        }

    nodo = nodo_raw
    if master_df is not None and not getattr(master_df, "empty", True):
        resolved = risolvi_nome_nodo_master_progressivo(nodo_raw, master_df)
        if resolved:
            nodo = resolved
        elif not nodo_specifico_e_voce_master_tabella(nodo_raw, master_df):
            # Non scartare il reperto: ancora al modulo distrettuale (o conserva il nome).
            modulo_fb = _infer_modulo(nodo_raw, str(parsed.get("distretto") or ""))
            if modulo_fb:
                return {
                    **base,
                    "nodo_specifico": modulo_fb,
                    "nodo": modulo_fb,
                    "regione": modulo_fb,
                    "modulo": modulo_fb,
                    "ancoraggio": "modulo_distrettuale_fallback",
                }
            return {
                **base,
                "nodo_specifico": nodo_raw,
                "nodo": nodo_raw,
                "regione": str(parsed.get("distretto") or "—") or "—",
                "modulo": "—",
                "ancoraggio": "nodo_grezzo",
            }

    modulo = _infer_modulo(nodo, str(parsed.get("distretto") or "")) or (
        nodo if nodo.startswith("Modulo ") else ""
    )
    return {
        **base,
        "nodo_specifico": nodo,
        "nodo": nodo,
        "regione": modulo or "—",
        "modulo": modulo or "—",
        "ancoraggio": "nodo_master",
    }


def estrai_ds_da_note_esame(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
) -> List[Dict[str, Any]]:
    if not isinstance(soap, dict):
        return []
    objective = soap.get("objective") or soap.get("obiettivo")
    if isinstance(objective, str):
        return []
    if not isinstance(objective, dict):
        return []
    out: List[Dict[str, Any]] = []
    seen_nodi: set = set()
    for riga in _righe_note_esame(objective):
        parsed = parse_riga_nota_esame(riga)
        if not parsed:
            continue
        nodi = parsed.get("nodi_candidati") or [parsed.get("nodo_candidato")]
        for nodo_raw in nodi:
            if not nodo_raw:
                continue
            row_parsed = {**parsed, "nodo_candidato": nodo_raw}
            row = ds_da_riga_nota_esame(row_parsed, master_df=master_df)
            if not row:
                continue
            key = str(row.get("nodo_specifico") or "").strip().lower()
            if key and key in seen_nodi:
                continue
            if key:
                seen_nodi.add(key)
            out.append(row)
    return out


def _ds_tart_t(item: dict) -> int:
    """Gravità di sintesi della DS = fattore TART più severo (max di T/A/R/Tenderness)."""
    tart = item.get("tart")
    if isinstance(tart, dict):
        try:
            from core.ds_gravita_tc import sintesi_tc_da_tart

            return sintesi_tc_da_tart(tart)
        except Exception:
            valori = []
            for k in ("T", "A", "R", "Tenderness", "t"):
                if k in tart:
                    try:
                        valori.append(max(0, min(3, int(round(float(tart[k] or 0))))))
                    except (TypeError, ValueError):
                        continue
            return max(valori) if valori else 0
    return 0


def _merge_ds_lists(existing: List[dict], nuove: List[dict]) -> List[dict]:
    by_nodo: Dict[str, dict] = {}
    order: List[str] = []
    orphans: List[dict] = []

    def _ingest(item: dict) -> None:
        k = str(item.get("nodo_specifico") or item.get("nodo") or "").strip().lower()
        if not k:
            orphans.append(dict(item))
            return
        if k not in by_nodo:
            by_nodo[k] = dict(item)
            order.append(k)
            return
        cur = by_nodo[k]
        t_cur = _ds_tart_t(cur)
        t_new = _ds_tart_t(item)
        if t_new > t_cur:
            cur["tart"] = dict(item.get("tart") or {"T": t_new, "A": 0, "R": 0, "Tenderness": 0})
        n0 = str(cur.get("note") or "").strip()
        n1 = str(item.get("note") or "").strip()
        if n1 and n1 not in n0:
            cur["note"] = f"{n0} | {n1}".strip(" |")[:900] if n0 else n1[:900]

    for x in existing or []:
        if isinstance(x, dict):
            _ingest(x)
    for x in nuove or []:
        if isinstance(x, dict):
            _ingest(x)
    return [by_nodo[k] for k in order] + orphans


ORIGINE_ANAMNESI_COLLOQUIO = "anamnesi_colloquio"
ORIGINE_NOTE_ESAME_TART = "note_esame_tart"

_ORIGINI_DS_MANUALI = frozenset({"manuale", "manuale_operatore", "operatore"})
_ORIGINI_DS_PALPATORIE = frozenset({ORIGINE_NOTE_ESAME_TART})
_STATI_DS_CONFERMATI_OPERATORE = (
    "validata (palpatoria)",
    "validata (da sospetta)",
    "aggiunta (palpatoria)",
)


def ds_proviene_da_note_esame(ds: Any) -> bool:
    if not isinstance(ds, dict):
        return False
    return str(ds.get("origine") or "").strip().lower() in _ORIGINI_DS_PALPATORIE


def ds_gia_confermata_da_operatore(ds: Any) -> bool:
    if not isinstance(ds, dict):
        return False
    orig = str(ds.get("origine") or "").strip().lower()
    if orig in _ORIGINI_DS_MANUALI:
        return True
    stato = str(ds.get("stato_rilevazione") or "").strip().lower()
    if "manuale" in stato and "automatica" not in stato:
        return True
    return any(marker in stato for marker in _STATI_DS_CONFERMATI_OPERATORE)


def ds_selezionata_in_obiettivo(ds: Any) -> bool:
    """
    True se la DS è già attiva in Obiettivo (O): validata/aggiunta dall'operatore,
    oppure generata automaticamente dalle note d'esame (palpazione/test/pattern).
    Le sole ipotesi anamnestiche (Sospetta) restano da validare.
    """
    if not isinstance(ds, dict):
        return False
    if ds_gia_confermata_da_operatore(ds) or ds_proviene_da_note_esame(ds):
        return True
    stato = str(ds.get("stato_rilevazione") or "").strip().lower()
    return "automatica" in stato


def marca_ds_gemini_come_anamnesi_colloquio(ds: Any) -> dict:
    """
    DS proposte da Gemini/colloquio → ipotesi anamnestica in attesa di validazione operatore.
    Non sovrascrive DS da note d'esame né voci già validate/manuali.
    """
    if not isinstance(ds, dict):
        return {}
    if ds_proviene_da_note_esame(ds) or ds_gia_confermata_da_operatore(ds):
        return dict(ds)
    out = dict(ds)
    out["stato_rilevazione"] = "Sospetta (Anamnestica)"
    out["origine"] = ORIGINE_ANAMNESI_COLLOQUIO
    return out


def applica_politica_ds_gemini_anamnesi_in_soap(soap: Dict[str, Any]) -> None:
    """Normalizza in-place le DS AI in objective (post-analisi Gemini)."""
    if not isinstance(soap, dict):
        return
    obj = soap.get("objective") or soap.get("obiettivo")
    if isinstance(obj, str):
        try:
            import json as _json

            obj = _json.loads(obj)
        except (TypeError, ValueError):
            obj = {}
    if not isinstance(obj, dict):
        return
    ds_list = obj.get("disfunzioni_somatiche")
    if not isinstance(ds_list, list):
        return
    obj["disfunzioni_somatiche"] = [
        marca_ds_gemini_come_anamnesi_colloquio(x) if isinstance(x, dict) else x for x in ds_list
    ]
    soap["objective"] = obj
    if "obiettivo" in soap:
        soap["obiettivo"] = obj
# «Validata (Palpatoria)» da sola NON basta: è default di salva_disfunzione_somatica su DS automatiche.
_STATI_DS_MANUALI_ESPLICITI = (
    "aggiunta (palpatoria)",
    "validata (da sospetta)",
)
# Solo estrazioni AI «robot» da depurare se non rientrano nelle note d'esame.
_STATI_DS_AUTO_PURGE = (
    "automatica",
)


def ds_e_conservata_in_sync_da_note(ds: Any) -> bool:
    """
    DS da mantenere al sync note→SOAP anche se non riestratta dalle note:
    - intervento esplicito operatore;
    - ipotesi anamnestica (trauma/intervento in S) in attesa di palpazione.
    """
    if not isinstance(ds, dict):
        return False
    orig = str(ds.get("origine") or "").strip().lower()
    if orig in _ORIGINI_DS_MANUALI or orig == ORIGINE_ANAMNESI_COLLOQUIO:
        return True
    stato = str(ds.get("stato_rilevazione") or "").strip().lower()
    if not stato:
        return False
    if any(a in stato for a in _STATI_DS_AUTO_PURGE):
        return False
    if "sospetta (anamnestica)" in stato:
        return True
    if "manuale" in stato:
        return True
    return any(marker in stato for marker in _STATI_DS_MANUALI_ESPLICITI)


def _ds_manuali_da_conservare(existing: List[Any]) -> List[dict]:
    return [dict(x) for x in existing if ds_e_conservata_in_sync_da_note(x)]


def integra_ds_da_note_esame_in_soap(
    soap: Dict[str, Any],
    *,
    master_df: Any = None,
    promuovi_in_note: bool = True,
) -> Dict[str, Any]:
    """
    Sincronizza ``disfunzioni_somatiche`` dalle note d'esame (SSOT).

    - Opzionale: confluisce fatti DS-determinanti da segni/lim → ``osservazioni_esame``.
    - Rigenera DS con ``origine=note_esame_tart`` dalle note attuali.
    - Conserva DS manuali/validate e **Sospette (Anamnestica)** (ipotesi da storia clinica).
    - Rimuove DS ``🤖 Automatica`` / default tart non giustificate dalle note (orfane).
    """
    if not isinstance(soap, dict):
        return soap
    # Promuovi in SSOT note prima dell'estrazione (segni/lim non sono autorità DS).
    if promuovi_in_note:
        try:
            obj0 = soap.get("objective") or soap.get("obiettivo")
            if isinstance(obj0, dict):
                confluisci_reperti_funzionali_in_note_esame(obj0)
        except Exception:
            pass
    soap = normalizza_osservazioni_esame_per_tart(soap)
    nuove = estrai_ds_da_note_esame(soap, master_df=master_df)
    out = copy.deepcopy(soap)
    objective = out.get("objective") or out.get("obiettivo")
    if not isinstance(objective, dict):
        objective = {}
    existing = objective.get("disfunzioni_somatiche")
    if not isinstance(existing, list):
        existing = []
    manuali = _ds_manuali_da_conservare(existing)
    if nuove:
        objective["disfunzioni_somatiche"] = _merge_ds_lists(manuali, nuove)
    else:
        objective["disfunzioni_somatiche"] = manuali
    out["objective"] = objective
    if "obiettivo" in out:
        out["obiettivo"] = objective
    return out


def normalizza_osservazioni_esame_per_tart(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Garantisce formato «Distretto: descrizione» per parse_riga_nota_esame.
    Allineato alla pipeline sim 10 (prima di integra_ds / estrai DS).
    """
    if not isinstance(soap, dict):
        return soap
    out = copy.deepcopy(soap)
    obj = out.setdefault("objective", {})
    lines: List[str] = []
    for key in ("osservazioni_esame", "segni_clinici"):
        raw = obj.get(key)
        if isinstance(raw, list):
            for x in raw:
                s = str(x).strip()
                if s:
                    lines.extend(_split_righe_cliniche(s))
        elif isinstance(raw, str) and raw.strip():
            lines.extend(_split_righe_cliniche(raw))
    # Dialogo ASR → bullet clinici (o drop) prima del prefisso Distretto:
    try:
        from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

        lines = scrub_righe_esame_dialogo(lines)
    except Exception:
        pass
    # Anche limitazioni possono portare fatti DS (ROM cervicale) mescolati a dialogo
    lim_raw = obj.get("limitazioni_funzionali")
    if lim_raw:
        try:
            from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

            lim_scrub = scrub_righe_esame_dialogo(lim_raw)
            if lim_scrub:
                obj["limitazioni_funzionali"] = "\n".join(
                    f"- {x.lstrip('-').strip()}" for x in lim_scrub[:12]
                )
            else:
                # Solo dialogo → svuota limitazioni spurie
                if isinstance(lim_raw, str) and re.search(
                    r"(?i)\b(?:cio[eè]|diciamo|non\s+c['\u2019]?ho|mi\s+posso)\b",
                    lim_raw,
                ):
                    obj["limitazioni_funzionali"] = ""
        except Exception:
            pass
    fixed: List[str] = []
    limitazioni: List[str] = []
    for ln in lines:
        s = ln.lstrip("-•* ").strip()
        if not s:
            continue
        if re.match(r"(?i)^palpazione\s*:", s) and ":" not in s[10:]:
            s = re.sub(r"(?i)^palpazione\s*:\s*", "Palpazione cervicale: ", s)
        if re.match(r"(?i)^limitazione/", s):
            s = re.sub(r"(?i)^limitazione/", "Mobilità ", s)
        s = re.sub(r"(?i)^valutazione funzionale:\s*", "", s).strip()
        if re.match(r"(?i)^mobilit[aà]\s+torsione\s+ginocchio", s):
            s = "Ginocchio sinistro: limitazione/torsione in seduta"
        elif re.match(r"(?i)^mobilit[aà]\s+torsione\s+caviglia", s):
            s = "Caviglia: limitazione/torsione in seduta"
        elif re.match(r"(?i)^limitazione/torsione\s+ginocchio", s):
            s = "Ginocchio sinistro: limitazione/torsione in seduta"
        elif re.match(r"(?i)^limitazione/torsione\s+caviglia", s):
            s = "Caviglia: limitazione/torsione in seduta"
        elif re.match(r"(?i)^rigidit[aà]\s+cervicale", s):
            s = re.sub(r"(?i)^rigidit[aà]\s+cervicale\s*", "Cervicale: rigidità ", s)
        elif re.match(r"(?i)^rigidit[aà]\s+sacrale", s):
            s = re.sub(r"(?i)^rigidit[aà]\s+sacrale\s*", "Sacro: rigidità ", s)
        elif re.match(r"(?i)^rom ginocchia\s*:", s):
            s = re.sub(r"(?i)^rom ginocchia\s*:\s*", "Ginocchio sinistro: ", s)
        elif re.match(r"(?i)^rom anche\s*:", s):
            s = re.sub(r"(?i)^rom anche\s*:\s*", "Anca sinistra: ", s)
        elif re.match(r"(?i)^mobilit[aà]\s+cervicale\s*:", s):
            s = re.sub(r"(?i)^mobilit[aà]\s+cervicale\s*:\s*", "Cervicale: ", s)
        elif re.match(r"(?i)^masticazione\s*:", s):
            s = re.sub(r"(?i)^masticazione\s*:\s*", "ATM: ", s)
        if ":" not in s:
            distretto = _rileva_distretto_canonico(s)
            if distretto:
                s = f"{distretto}: {s}"
            elif re.search(r"(?i)limitat|rom|mobilit", s):
                s = f"Valutazione funzionale: {s}"
            else:
                try:
                    from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                    s = arricchisci_riga_esame_anatomia(s)
                except Exception:
                    s = f"{s}" if s.endswith((".", "!", "?")) else f"{s}."
        fixed.append(s)
        # Solo limitazioni funzionali (ROM/ADL/mobilità) → slot Limitazioni.
        # Vietato riversare dump TART/Texture/grado (restano in note → DS).
        if re.search(
            r"(?i)\b(?:tart\b|texture\s+changes?|tenderness|asymmetry|"
            r"grado\s*[0-3]|T\s*=\s*[0-3]|A\s*=\s*[0-3])\b",
            s,
        ):
            continue
        if re.search(
            r"(?i)\b(?:rom\b|mobilit|limitat|valgism|deambul|equilibri|"
            r"correre|cammin|apertura\s+(?:della\s+)?bocca)\b",
            s,
        ):
            limitazioni.append(s)
    if fixed:
        try:
            from core.osservazioni_esame_referto import filtra_metadati_righe_note_esame

            fixed = filtra_metadati_righe_note_esame(fixed)
        except Exception:
            pass
        obj["osservazioni_esame"] = fixed
    if limitazioni:
        # Non sovrascrivere limitazioni già scrubbate con dialogo residuo
        existing_lim = str(obj.get("limitazioni_funzionali") or "").strip()
        if not existing_lim:
            obj["limitazioni_funzionali"] = "\n".join(f"- {x}" for x in limitazioni[:12])
        else:
            try:
                from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

                merged_lim = scrub_righe_esame_dialogo(
                    list(_split_righe_cliniche(existing_lim)) + limitazioni
                )
                if merged_lim:
                    obj["limitazioni_funzionali"] = "\n".join(
                        f"- {x.lstrip('-').strip()}" for x in merged_lim[:12]
                    )
            except Exception:
                obj["limitazioni_funzionali"] = "\n".join(
                    f"- {x}" for x in limitazioni[:12]
                )
    out["objective"] = obj
    if "obiettivo" in out:
        out["obiettivo"] = obj
    return out
