# -*- coding: utf-8 -*-
"""
Modello di ancoraggio note d'esame → nodi / moduli master.

Principio (indipendente dal distretto):
  1. Reperto su **parte specifica** (C4, ginocchio SN, fascia media DX) → nodo esplicito.
  2. Reperto **anatomico multi-livello** in un segmento (apofisi, faccette, paravertebrali…)
     → **tutte le vertebre** del segmento inferito (C1–C7, D1–D12, L1–L5, …).
  3. Struttura anatomica specifica accostata alla regione (scaleni, capsula, ATM…) →
     risoluzione puntuale su **quella struttura**, mai modulo/segmento intero.
  4. Reperto **solo regionale/funzionale** (ROM, limitazione, rigidità, dolore…) senza
     struttura specifica:
       - **regione vertebrale** (cervicale, dorsale, lombare…) → **le vertebre di quella
         regione** (C1–C7 / D1–D12 / L1–L5), NON il modulo intero (che è più ampio della
         regione descritta). Se la nota nomina un **sotto-tratto** (alta/media/bassa,
         superiore/inferiore) o **vertebre esplicite** (es. «D3-D4»), si restringe a quel
         tratto (es. «dorsale media» → D5–D8) invece dell'intero segmento;
       - **regione non vertebrale** (gamba, coscia, arto…) → **modulo biomeccanico**
         (o coppia di moduli se composita, es. arto inferiore), con lateralità se indicata.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from core.regione_anatomica_ancora_master import inferisci_lateralita_da_testo

SCOPE_SEGMENTO_VERTEBRALE = "segmento_vertebrale"
SCOPE_MODULO_DISTRETTUALE = "modulo_distrettuale"

_RX_VERTEBRA_SINGOLA = re.compile(
    r"^(C[1-7]|D(?:[1-9]|1[0-2])|L[1-5])$",
    re.IGNORECASE,
)
_RX_VERTEBRA_NEL_DISTRETTO = re.compile(r"(?i)\b[CFDL]\d\b")
_RX_PREFISSO_OSSERVAZIONE = re.compile(
    r"(?i)^(?:rom|palpazione|valutazione\s+funzionale|test\s+di|reperto\s+clinico)\s+"
)

# Strutture/anatomia che attraversano più livelli del segmento (non legate a una sola vertebra).
_RX_ANATOMIA_MULTI_LIVELLO = re.compile(
    r"(?i)\b("
    r"apofisi\s+(?:trasvers\w+|spin\w+)|"
    r"process(?:o|i)\s+(?:trasvers\w+|spin\w+)|"
    r"faccett\w+\s+articolar\w+|"
    r"faccett\w+\s+(?:dorsal\w+|torac\w+|lombar\w+|cervical\w+)|"
    r"arch\w+\s+(?:vertebr\w+|posterior\w+)|"
    r"lamin\w+|"
    r"vertebr\w+\s+(?:cervical\w+|dorsal\w+|torac\w+|lombar\w+)|"
    r"paravertebr\w+|"
    r"multifid\w+|"
    r"erettor\w+\s+(?:della\s+)?spina|"
    r"colonna\s+(?:vertebr\w+\s+)?(?:cervical\w+|dorsal\w+|lombar\w+|torac\w+)|"
    r"segmento\s+rachideo|"
    r"muscolatura\s+(?:para)?vertebr\w+"
    r")\b"
)

# Reperto regionale/funzionale: stato globale della regione (rigidità/rigida, dolore,
# limitazione, ROM, blocco, mobilizzazione, tensione…) SENZA una struttura specifica.
# Comprende sia il sostantivo «rigidità» sia l'aggettivo «rigida/rigido», sia
# «mobilizzazione» oltre a «mobilità», così la granularità non dipende dalla forma lessicale.
# Inclusi giudizi clinici osteopatici («necessita di riordino», «in disfunzione», …).
_RX_REPERTO_REGIONALE = re.compile(
    r"(?i)\b(?:"
    r"rom|mobilit\w*|mobilizz\w*|"
    r"rigid\w*|"
    r"limitat\w*|limitazion\w*|torsion\w*|blocc\w*|ipomobil\w*|restriz\w*|valgism\w*|"
    r"dolor\w*|dolent\w*|dolorab\w*|"
    r"tension\w*|tes[oaei]|contrattur\w*|iperton\w*|resistenz\w*|"
    r"palpazion\w*|pression\w*|"
    r"riordin\w*|disfunzion\w*|alterat\w*|alterazion\w*|"
    r"necessit\w*\s+di\s+(?:riordin|trattament|lavor)|"
    r"da\s+(?:trattare|lavorare|sbloccare|riordinare)|"
    r"fuori\s+(?:asse|posto)|non\s+in\s+asse|"
    r"disallineat\w*|mal\s+allineat\w*|"
    r"dens\w*|compress\w*"
    r")\b"
)

# Struttura anatomica specifica nominata (joint/muscolo/fascia): se accostata a una regione,
# il reperto si ancora a QUELLA struttura, non al modulo/segmento intero. I gambi usano `\w*`
# per matchare le flessioni (scaleni/scaleno, capsula, spalle, ginocchia…), non solo la radice.
_RX_STRUTTURA_ARTICOLARE_ESPLICITA = re.compile(
    r"\b(?:ginocch|spall|gomit|cavigl|scapol|clavic|capsul|scalen|mandibol|"
    r"temporomandibol|coxofemoral)\w*"
    r"|\b(?:anca|anche|polso|polsi|atm)\b"
    # «fascia cervicale …» e aggettivo «fasciale» (es. tensione fasciale profonda)
    r"|fascia\s+cervical\w*|fascial\w*|fascia\s+toracolomb\w*|fascia\s+profond\w*",
    re.IGNORECASE,
)

_VERT_CERVICALE = ("C1", "C2", "C3", "C4", "C5", "C6", "C7")
_VERT_DORSALE = tuple(f"D{i}" for i in range(1, 13))
_VERT_LOMBARE = ("L1", "L2", "L3", "L4", "L5")
_VERT_TORACO_LOMBARE = ("D10", "D11", "D12", "L1", "L2", "L3", "L4", "L5")

# Qualificatori di sotto-tratto del segmento: la nota nomina solo una porzione della regione
# (es. «dorsale media», «cervicale alta», «lombare bassa») → si ancora solo a quel tratto.
_RX_QUALIF_ALTO = re.compile(r"(?i)\b(?:alt[ao]|superior\w*|cranial\w*|prossimal\w*)\b")
_RX_QUALIF_MEDIO = re.compile(r"(?i)\b(?:medi[ao]|median\w*|met[àa]|mezz[ao])\b")
_RX_QUALIF_BASSO = re.compile(r"(?i)\b(?:bass[ao]|inferior\w*|caudal\w*|distal\w*)\b")

# Vertebre citate esplicitamente nel testo della nota (es. «dolore tra D3 e D4»).
_RX_VERTEBRA_TOKEN = re.compile(r"(?i)\b(C[1-7]|D(?:[1-9]|1[0-2])|L[1-5])\b")

# Suddivisione clinica per regione (alto/medio/basso). La cervicale NON si divide in terzi:
# alta = C1–C3 (rachide cervicale superiore), bassa = C4–C7 (rachide cervicale inferiore).
_SOTTO_SEGMENTO_PER_REGIONE: dict = {
    _VERT_CERVICALE: {
        "alto": ("C1", "C2", "C3"),
        "medio": ("C3", "C4", "C5"),
        "basso": ("C4", "C5", "C6", "C7"),
    },
    _VERT_DORSALE: {
        "alto": ("D1", "D2", "D3", "D4"),
        "medio": ("D5", "D6", "D7", "D8"),
        "basso": ("D9", "D10", "D11", "D12"),
    },
    _VERT_LOMBARE: {
        "alto": ("L1", "L2"),
        "medio": ("L3",),
        "basso": ("L4", "L5"),
    },
}

# Cerniere/passaggi di transizione: attraversano DUE regioni → set fisso di nodi a cavallo
# del passaggio (due vertebre per lato). Riconosciute dai nomi composti, senza richiedere
# necessariamente la parola «cerniera». Il sacro è un nodo unico («Sacro»).
_GIUNZIONI: Tuple[Tuple[Any, Tuple[str, ...], str], ...] = (
    (
        re.compile(
            r"(?i)occipito[-\s]?(?:cervical\w*|atlant\w*|atloid\w*)"
            r"|atlanto[-\s]?occipit\w*|c0[-\s/]*c1\b"
        ),
        ("Occipite", "C1", "C2"),
        "cerniera_occipito_cervicale",
    ),
    (
        re.compile(r"(?i)cervico[-\s]?(?:dorsal\w*|torac\w*)|c7[-\s/]*d1\b"),
        ("C6", "C7", "D1", "D2"),
        "cerniera_cervico_dorsale",
    ),
    (
        re.compile(r"(?i)(?:dorso|toraco)[-\s]?lombar\w*|lombo[-\s]?dorsal\w*|d12[-\s/]*l1\b"),
        ("D11", "D12", "L1", "L2"),
        "cerniera_dorso_lombare",
    ),
    (
        re.compile(r"(?i)lombo[-\s]?sacral\w*|lombosacral\w*|l5[-\s/]*s1\b"),
        ("L4", "L5", "Sacro"),
        "cerniera_lombo_sacrale",
    ),
)


def giunzione_da_testo(testo: str) -> Optional[Tuple[Tuple[str, ...], str]]:
    """Se il testo nomina una cerniera/passaggio di transizione, ritorna (nodi, id)."""
    blob = testo or ""
    for rx, nodi, gid in _GIUNZIONI:
        if rx.search(blob):
            return nodi, gid
    return None


def restringi_segmento_per_tratto(verts: Tuple[str, ...], testo: str) -> Tuple[str, ...]:
    """Restringe le vertebre del segmento al **tratto effettivamente descritto**.

    Priorità:
      1. Vertebre citate esplicitamente nel testo (e compatibili col segmento) → solo quelle.
      2. Qualificatore di tratto (alta/media/bassa, superiore/inferiore…). La suddivisione
         è clinica per regione (cervicale alta C1–C3 / bassa C4–C7); per gli altri segmenti
         e per quelli compositi si usa la ripartizione in terzi. Tratti compositi sono uniti
         (es. «medio-bassa»).
      3. Nessun tratto specificato → l'intero segmento (comportamento invariato).
    """
    if not verts:
        return verts

    valid = {v.upper() for v in verts}
    espliciti: list[str] = []
    for m in _RX_VERTEBRA_TOKEN.finditer(testo or ""):
        v = m.group(1).upper()
        if v in valid and v not in espliciti:
            espliciti.append(v)
    if espliciti:
        return tuple(v for v in verts if v.upper() in set(espliciti))

    tratti = _SOTTO_SEGMENTO_PER_REGIONE.get(tuple(verts))
    if tratti is not None:
        alto, medio, basso = tratti["alto"], tratti["medio"], tratti["basso"]
    else:
        n = len(verts)
        if n < 3:
            return verts
        terzo = max(1, n // 3)
        alto = verts[:terzo]
        basso = verts[-terzo:]
        medio = verts[terzo : n - terzo] or verts[terzo - 1 : terzo + 1]

    sel: list[str] = []
    if _RX_QUALIF_ALTO.search(testo or ""):
        sel.extend(alto)
    if _RX_QUALIF_MEDIO.search(testo or ""):
        sel.extend(medio)
    if _RX_QUALIF_BASSO.search(testo or ""):
        sel.extend(basso)
    if not sel:
        return verts
    sel_set = set(sel)
    return tuple(v for v in verts if v in sel_set)

# (id, keywords regione, vertebre segmento | None, moduli base, richiede_lateralità)
# Arti: «gamba» → Podalico-Crurale; «coscia» → Addomino-Pelvi-Crurale; «arto inferiore» generico → entrambi.
_MOD_PODALICO_CRURALE = "Modulo Podalico-Crurale"
_MOD_ADDOMINO_PELVI_CRURALE = "Modulo Addomino-Pelvi-Crurale"

_CATALOGO_REGIONE: Tuple[Tuple[str, Tuple[str, ...], Optional[Tuple[str, ...]], Tuple[str, ...], bool], ...] = (
    (
        "cervicale",
        ("cervic", "collo", "nuca", "occipit", "occipito-cervic"),
        _VERT_CERVICALE,
        ("Modulo Occipito-Cervico-Toracico",),
        False,
    ),
    (
        "dorsale",
        ("dors", "torac", "gabbia torac", "costovertebr", "intercost"),
        _VERT_DORSALE,
        ("Modulo Toraco-Costale Medio",),
        False,
    ),
    (
        "lombare",
        ("lomb", "lombosacral", "schiena"),
        _VERT_LOMBARE,
        ("Modulo Costo-Toraco-Lombare",),
        False,
    ),
    (
        "toraco_lombare",
        ("toraco-lomb", "toracolomb", "lombo-dors", "lombodors"),
        _VERT_TORACO_LOMBARE,
        ("Modulo Costo-Toraco-Lombare",),
        False,
    ),
    (
        "gamba",
        ("gamba", "gambe", "piede", "piedi", "podalic", "tibia", "perone", "crurale distale"),
        None,
        (_MOD_PODALICO_CRURALE,),
        True,
    ),
    (
        "coscia",
        ("coscia", "cosce", "femore", "pelvi-crurale"),
        None,
        (_MOD_ADDOMINO_PELVI_CRURALE,),
        True,
    ),
    (
        "arto_inferiore",
        ("arto inferiore", "arto inf"),
        None,
        (_MOD_PODALICO_CRURALE, _MOD_ADDOMINO_PELVI_CRURALE),
        True,
    ),
    (
        "arto_superiore",
        ("arto superiore", "arto sup", "braccio", "braccia", "mano", "mani", "avambraccio"),
        None,
        ("Modulo Scapolo-Palmare",),
        True,
    ),
)


@dataclass(frozen=True)
class StrategiaAncoraggioNota:
    scope: str
    nodi: Tuple[str, ...]
    regione_id: str
    motivo: str


def _distretto_normalizzato(distretto: str) -> str:
    d = re.sub(r"\s+", " ", (distretto or "").strip().lower())
    d = re.sub(_RX_PREFISSO_OSSERVAZIONE, "", d).strip()
    d = re.sub(r"\b(sinistr[oa]?|destro|destra|dx|sn|sx)\b", "", d, flags=re.I).strip()
    return re.sub(r"\s+", " ", d).strip(" ,-")


def _estrai_lateralita_blob(blob: str) -> Optional[str]:
    lat = inferisci_lateralita_da_testo(blob)
    if lat in ("DX", "SN"):
        return lat
    if re.search(r"(?i)\b(sinistr[oa]?|sx\b|sn\b|left)\b", blob):
        return "SN"
    if re.search(r"(?i)\b(destr[oa]?|dx\b|right)\b", blob):
        return "DX"
    return None


def _modulo_con_lateralita(modulo: str, blob: str, *, needs_lat: bool) -> Tuple[str, ...]:
    if not needs_lat:
        return (modulo,)
    lat = _estrai_lateralita_blob(blob)
    if lat in ("DX", "SN"):
        if re.search(r"\s+(?:DX|SN)\s*$", modulo, re.I):
            return (modulo,)
        return (f"{modulo} {lat}",)
    return (f"{modulo} DX", f"{modulo} SN")


def _moduli_con_lateralita(
    moduli: Tuple[str, ...], blob: str, *, needs_lat: bool
) -> Tuple[str, ...]:
    out: Tuple[str, ...] = ()
    seen: set = set()
    for modulo in moduli:
        for m in _modulo_con_lateralita(modulo, blob, needs_lat=needs_lat):
            key = m.lower()
            if key not in seen:
                seen.add(key)
                out += (m,)
    return out


def _infer_regione(blob: str, distretto_norm: str) -> Optional[
    Tuple[str, Tuple[str, ...], Optional[Tuple[str, ...]], Tuple[str, ...], bool]
]:
    testo = f"{distretto_norm} {blob}".lower()
    ranked = sorted(_CATALOGO_REGIONE, key=lambda row: -max(len(k) for k in row[1]))
    for reg_id, keys, verts, moduli, needs_lat in ranked:
        if any(k in testo for k in keys):
            return reg_id, keys, verts, moduli, needs_lat
    return None


def _reperto_anatomia_multi_livello(blob: str) -> bool:
    return bool(_RX_ANATOMIA_MULTI_LIVELLO.search(blob))


def strategia_ancoraggio_nota_esame(
    distretto: str,
    dettaglio: str,
) -> Optional[StrategiaAncoraggioNota]:
    """
    Decide se una riga «distretto: dettaglio» richiede espansione segmentale o modulo intero.
    Ritorna None se vale la risoluzione standard (nodo singolo / coppia DX-SN / riduzione).
    """
    d_norm = _distretto_normalizzato(distretto)
    blob = f"{distretto} {dettaglio}".lower()

    if _RX_VERTEBRA_SINGOLA.match(d_norm):
        return None
    if _RX_VERTEBRA_NEL_DISTRETTO.search(distretto or ""):
        return None

    # 0. Cerniera/passaggio di transizione (cervico-dorsale, dorso-lombare, lombo-sacrale):
    #    attraversa due regioni → nodi fissi a cavallo del passaggio. Va valutata PRIMA
    #    dell'inferenza di una singola regione.
    giunz = giunzione_da_testo(blob)
    if giunz is not None:
        nodi_g, gid = giunz
        return StrategiaAncoraggioNota(
            scope=SCOPE_SEGMENTO_VERTEBRALE,
            nodi=nodi_g,
            regione_id=gid,
            motivo="cerniera_transizione",
        )

    regione = _infer_regione(blob, d_norm)
    if not regione:
        return None

    reg_id, _keys, verts, moduli, needs_lat = regione
    multi = _reperto_anatomia_multi_livello(blob)
    struttura_esplicita = bool(_RX_STRUTTURA_ARTICOLARE_ESPLICITA.search(blob))

    # 1. Anatomia multi-livello esplicita (apofisi/faccette/paravertebrali…) → vertebre
    #    del segmento. Vince anche quando è nominata pure una struttura (es. + scaleni).
    if multi and verts:
        return StrategiaAncoraggioNota(
            scope=SCOPE_SEGMENTO_VERTEBRALE,
            nodi=restringi_segmento_per_tratto(verts, blob),
            regione_id=reg_id,
            motivo="anatomia_multi_livello",
        )

    # 2. Struttura anatomica specifica accostata alla regione (scaleni, capsula, ATM…):
    #    si ancora a quella struttura a valle (risoluzione standard), mai al modulo/segmento.
    if struttura_esplicita:
        return None

    # 3. Reperto regionale/funzionale senza struttura specifica.
    if _RX_REPERTO_REGIONALE.search(blob):
        if verts:
            # Regione VERTEBRALE → solo le vertebre di quella regione (non il modulo, che
            # è anatomicamente più ampio della regione descritta).
            return StrategiaAncoraggioNota(
                scope=SCOPE_SEGMENTO_VERTEBRALE,
                nodi=restringi_segmento_per_tratto(verts, blob),
                regione_id=reg_id,
                motivo="regione_vertebrale_funzionale",
            )
        # Regione NON vertebrale (gamba, coscia, arto…) → modulo biomeccanico.
        moduli_lat = _moduli_con_lateralita(moduli, blob, needs_lat=needs_lat)
        return StrategiaAncoraggioNota(
            scope=SCOPE_MODULO_DISTRETTUALE,
            nodi=moduli_lat,
            regione_id=reg_id,
            motivo="reperto_regionale_funzionale",
        )

    return None


def espansione_segmentale_attiva(distretto: str, dettaglio: str) -> bool:
    st = strategia_ancoraggio_nota_esame(distretto, dettaglio)
    return st is not None and st.scope == SCOPE_SEGMENTO_VERTEBRALE
