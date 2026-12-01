# -*- coding: utf-8 -*-
"""
Caricamento tabella master nodi e filtro per UI (disfunzione somatica manuale / modifica).
- Risolve DEFINITIVA.csv o backup
- Fallback: se il filtro tessuto non produce nodi, mostra tutti i nodi della regione
- Addome: unisce Torace + Cingolo pelvico se la regione mappata è vuota per capsula-only
"""
from __future__ import annotations

import logging
import os
from typing import List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

NOMI_FILE_MASTER = (
    "tabella_master_nodi_DEFINITIVA.csv",
    "tabella_master_nodi_DEFINITIVA_backup.csv",
)

MAPPA_REGIONI_UI_TO_MASTER = {
    "Colonna cervicale": "Colonna cervicale",
    "Colonna dorsale": "Colonna dorsale",
    "Colonna lombare": "Colonna lombare",
    "Arto superiore DX": "Arto superiore",
    "Arto superiore SX": "Arto superiore",
    "Arto inferiore DX": "Arto inferiore",
    "Arto inferiore SX": "Arto inferiore",
    "Bacino": "Cingolo Pelvico e Perineo",
    "Cranio": "Cranio",
    "Torace": "Torace",
    "Regione della testa": "Cranio",
    "Regione occipito-cervicale": "Colonna cervicale",
    "Regione cervicale": "Colonna cervicale",
    "Regione cervico-toracica": "Colonna dorsale",
    "Regione toracica": "Colonna dorsale",
    "Regione toraco-lombare": "Colonna lombare",
    "Regione lombare": "Colonna lombare",
    "Regione lombo-sacrale": "Cingolo Pelvico e Perineo",
    "Regione sacrale": "Cingolo Pelvico e Perineo",
    "Regione sacro-iliaca": "Cingolo Pelvico e Perineo",
    "Regione sacro-coccigea": "Cingolo Pelvico e Perineo",
    "Regione pelvica": "Cingolo Pelvico e Perineo",
    "Regione pubica": "Cingolo Pelvico e Perineo",
    "Regione dell'anca": "Arto inferiore",
    "Arto inferiore": "Arto inferiore",
    "Arto superiore": "Arto superiore",
    "Regione sternoclavicolare": "Arto superiore",
    "Regione acromioclavicolare": "Arto superiore",
    "Gabbia toracica": "Torace",
    "Regione costocondrale": "Torace",
    "Regione costovertebrale": "Torace",
    "Regione sternocondrale": "Torace",
    "Addome": "Torace",
    "Head region": "Cranio",
    "Occipitocervical region": "Colonna cervicale",
    "Cervical region": "Colonna cervicale",
    "Cervicothoracic region": "Colonna dorsale",
    "Thoracic region": "Colonna dorsale",
    "Thoracolumbar region": "Colonna lombare",
    "Lumbar region": "Colonna lombare",
    "Lumbosacral region": "Cingolo Pelvico e Perineo",
    "Sacral region": "Cingolo Pelvico e Perineo",
    "Sacroiliac region": "Cingolo Pelvico e Perineo",
    "Saccrococcygeal region": "Cingolo Pelvico e Perineo",
    "Pelvic region": "Cingolo Pelvico e Perineo",
    "Pubic region": "Cingolo Pelvico e Perineo",
    "Hip region": "Arto inferiore",
    "Lower extremity": "Arto inferiore",
    "Upper extremity": "Arto superiore",
    "Sternoclavicular region": "Arto superiore",
    "Acromioclavicular region": "Arto superiore",
    "Rib cage": "Torace",
    "Costochondral region": "Torace",
    "Costovertebral region": "Torace",
    "Sternochondral region": "Torace",
    "Abdomen": "Torace",
}

# Regioni master aggiuntive per "Addome" (viscere/fascia bacino)
REGIONI_ADDOME_EXTRA = ("Cingolo Pelvico e Perineo", "Colonna lombare")

MAPPA_TESSUTO_UI_TO_TYPES = {
    "Muscolare": ["Muscolo"],
    "Fasciale": ["Fascia", "Membrana", "Aponeurosi"],
    "Articolare": ["Capsula articolare"],
    "Connettivo": ["Legamento", "Tendine", "Aponeurosi", "Membrana"],
    "Nervoso": ["Nervo", "Dura madre"],
    "Vascolare": ["Vaso"],
    "Viscerale": ["Organo"],
    "Endocrino": ["Ghiandola"],
    # Nessun tipo in master → non filtrare per tessuto (tutti i nodi della regione)
    "Linfatico": [],
    "Psicosomatico": [],
}


def project_root_from_file(caller_file: str) -> str:
    """Root progetto da path di un file in ui/ o core/."""
    return os.path.dirname(os.path.dirname(os.path.abspath(caller_file)))


def resolve_master_csv_path(project_root: str) -> Optional[str]:
    for nome in NOMI_FILE_MASTER:
        p = os.path.join(project_root, nome)
        if os.path.isfile(p) and os.path.getsize(p) > 10:
            return p
    return None


def _read_master_csv(path: str) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path)


def load_master_specifici_dataframe(project_root: str) -> Tuple[pd.DataFrame, Optional[str]]:
    """
    Carica solo nodi Tipo_Nodo == Specifico. Ritorna (DataFrame, path usato o None).
    """
    path = resolve_master_csv_path(project_root)
    if not path:
        logger.warning("Nessun file tabella master trovato (DEFINITIVA o backup).")
        return pd.DataFrame(), None
    try:
        df = _read_master_csv(path)
        df.columns = [str(c).strip() for c in df.columns]
        if "Tipo_Nodo" not in df.columns or "Nome_Nodo" not in df.columns:
            logger.error("CSV master: colonne attese mancanti (Tipo_Nodo, Nome_Nodo).")
            return pd.DataFrame(), path
        tn = df["Tipo_Nodo"].astype(str).str.strip()
        df = df[tn == "Specifico"].copy()
        if "Regione_Anatomica" not in df.columns:
            df["Regione_Anatomica"] = ""
        if "Tipo_Tessuto" not in df.columns:
            df["Tipo_Tessuto"] = ""
        if "Lateralita" not in df.columns:
            df["Lateralita"] = "Centrale"
        return df, path
    except Exception as e:
        logger.exception("Errore lettura tabella master: %s", e)
        return pd.DataFrame(), path


def _filtra_lateralita(df: pd.DataFrame, regione_ui: str) -> pd.DataFrame:
    if "DX" in regione_ui:
        return df[(df["Lateralita"] == "DX") | (df["Lateralita"] == "Centrale")]
    if "SX" in regione_ui or "SN" in regione_ui:
        return df[(df["Lateralita"] == "SN") | (df["Lateralita"] == "Centrale")]
    return df


def filtra_dataframe_per_lateralita_regione_ui(df: pd.DataFrame, regione_ui: str) -> pd.DataFrame:
    """Per regioni arti DX/SX: restringe alle righe con lateralità coerente (o Centrale)."""
    if df is None or getattr(df, "empty", True) or "Lateralita" not in df.columns:
        return df
    return _filtra_lateralita(df, regione_ui)


def _nomi_unici(df: pd.DataFrame) -> List[str]:
    if df is None or df.empty:
        return []
    s = df["Nome_Nodo"].dropna().astype(str).str.strip()
    s = s[s != ""]
    return sorted(s.unique().tolist())


def lista_nodi_filtrati(
    df: pd.DataFrame,
    regione_ui: str,
    tessuto: Optional[str],
) -> List[str]:
    """
    Elenco nodi per selectbox: regione + tessuto, con fallback se combinazione vuota.
    """
    if df is None or df.empty or not regione_ui:
        return []

    regione_master = MAPPA_REGIONI_UI_TO_MASTER.get(regione_ui, regione_ui)
    regioni_cercate = [regione_master]

    if regione_ui in ("Addome", "Abdomen"):
        regioni_cercate = list(dict.fromkeys([regione_master, *REGIONI_ADDOME_EXTRA]))

    mask = df["Regione_Anatomica"].isin(regioni_cercate)
    df_reg = df.loc[mask].copy()
    if df_reg.empty:
        df_reg = df.loc[df["Regione_Anatomica"].astype(str).str.strip() == str(regione_ui).strip()].copy()
    if df_reg.empty:
        return []

    df_lat = _filtra_lateralita(df_reg, regione_ui)
    if df_lat.empty:
        df_lat = df_reg

    tessuto = (tessuto or "").strip()
    if not tessuto or tessuto == "N/A":
        return _nomi_unici(df_lat)

    tipi = MAPPA_TESSUTO_UI_TO_TYPES.get(tessuto)
    if tipi is None:
        tipi = []
    if not tipi:
        return _nomi_unici(df_lat)

    sub = df_lat[df_lat["Tipo_Tessuto"].astype(str).isin(tipi)]
    if not sub.empty:
        return _nomi_unici(sub)

    # Fallback: nessun nodo per tessuto scelto → mostra tutti i nodi della regione (stessa lateralità)
    return _nomi_unici(df_lat)


MODULI_BIOMECCANICI_FALLBACK = [
    "Modulo Addomino-Pelvi-Crurale DX",
    "Modulo Addomino-Pelvi-Crurale SN",
    "Modulo Costo-Toraco-Lombare",
    "Modulo Cranio-Facciale",
    "Modulo Occipito-Cervico-Toracico",
    "Modulo Podalico-Crurale DX",
    "Modulo Podalico-Crurale SN",
    "Modulo Scapolo-Palmare DX",
    "Modulo Scapolo-Palmare SN",
    "Modulo Sterno-Pettorale",
    "Modulo Toraco-Costale Medio",
    "Disfunzione_Somatica",
]


def moduli_biomeccanici_ordinati(project_root: str) -> List[str]:
    """Elenco moduli dalla colonna Modulo_Biomeccanico della master (+ fallback)."""
    df, _ = load_master_specifici_dataframe(project_root)
    col = "Modulo_Biomeccanico"
    if df is not None and not getattr(df, "empty", True) and col in df.columns:
        seen = set()
        out: List[str] = []
        for x in df[col].dropna():
            s = str(x).strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        out.sort()
        if "Disfunzione_Somatica" not in out:
            out.append("Disfunzione_Somatica")
            out.sort()
        return out
    return sorted(MODULI_BIOMECCANICI_FALLBACK)


def normalizza_modulo_scelta(modulo: Optional[str], opzioni: List[str]) -> str:
    """Allinea il modulo suggerito alle stringhe esatte della lista (es. spazi in master)."""
    if not opzioni:
        return (modulo or "").strip() or "Disfunzione_Somatica"
    m = (modulo or "").strip()
    if not m:
        return opzioni[0]
    if m in opzioni:
        return m
    for o in opzioni:
        if o.strip() == m:
            return o
        if o.lower() == m.lower():
            return o
    # Non forzare opzioni[0]: altrimenti le righe CSV con modulo leggermente diverso dal DB
    # collassano tutte sul primo modulo e l'elenco nodi TP risulta vuoto o errato.
    return m


def regione_ui_suggerita_da_modulo_biomeccanico(
    modulo: Optional[str], opzioni_regioni: List[str]
) -> str:
    """
    Regione UI (lista corta dashboard) coerente con il modulo biomeccanico.
    Usata per sincronizzare Modulo → Regione (TP / disfunzione).
    """
    if not opzioni_regioni:
        return (modulo or "").strip() or ""
    m = (modulo or "").strip().lower()
    # Mapping esplicito moduli standard
    if "occipito" in m or ("cervico" in m and "toracico" in m):
        return "Colonna cervicale" if "Colonna cervicale" in opzioni_regioni else opzioni_regioni[0]
    if "costo-toraco-lombare" in m or ("toraco" in m and "lombare" in m):
        return "Colonna lombare" if "Colonna lombare" in opzioni_regioni else opzioni_regioni[0]
    if "toraco-costale" in m or ("toraco" in m and "costale" in m):
        return "Colonna dorsale" if "Colonna dorsale" in opzioni_regioni else opzioni_regioni[0]
    if "sterno" in m or "pettorale" in m:
        return "Torace" if "Torace" in opzioni_regioni else opzioni_regioni[0]
    if "scapolo-palmare" in m:
        if " dx" in m or m.endswith("dx"):
            return "Arto superiore DX" if "Arto superiore DX" in opzioni_regioni else opzioni_regioni[0]
        return "Arto superiore SX" if "Arto superiore SX" in opzioni_regioni else opzioni_regioni[0]
    if "podalico" in m or "crurale" in m:
        if " dx" in m or m.endswith("dx"):
            return "Arto inferiore DX" if "Arto inferiore DX" in opzioni_regioni else opzioni_regioni[0]
        return "Arto inferiore SX" if "Arto inferiore SX" in opzioni_regioni else opzioni_regioni[0]
    if "cranio" in m or "facciale" in m:
        return "Cranio" if "Cranio" in opzioni_regioni else opzioni_regioni[0]
    if "addomino" in m or "pelvi" in m:
        return "Bacino" if "Bacino" in opzioni_regioni else opzioni_regioni[0]
    return opzioni_regioni[0]


def nodi_specifici_per_modulo_biomeccanico(project_root: str, modulo_scelto: str) -> List[str]:
    """
    Elenco ordinato di Nome_Nodo (Tipo Specifico) la cui riga in master ha Modulo_Biomeccanico
    uguale al modulo scelto (confronto dopo strip).
    """
    df, _ = load_master_specifici_dataframe(project_root)
    if df is None or getattr(df, "empty", True):
        return []
    if "Modulo_Biomeccanico" not in df.columns or "Nome_Nodo" not in df.columns:
        return []
    target = (modulo_scelto or "").strip()
    if not target or target == "Disfunzione_Somatica":
        return []
    seen = set()
    out: List[str] = []
    for _, row in df.iterrows():
        mod = str(row.get("Modulo_Biomeccanico", "")).strip()
        if mod != target:
            continue
        nom = str(row.get("Nome_Nodo", "")).strip()
        if nom and nom not in seen:
            seen.add(nom)
            out.append(nom)
    out.sort()
    return out


def ordina_nodi_modulo_per_tessuto(
    project_root: str,
    modulo_scelto: str,
    tessuto_ui: Optional[str],
) -> List[str]:
    """
    Elenco **tutti** i nodi Specifico del modulo (il tessuto non esclude l'appartenenza al modulo).
    I nodi la cui riga in master ha Tipo_Tessuto compatibile con il tessuto UI sono messi **per primi**;
    seguono gli altri nodi dello stesso modulo. Se il tessuto non ha mapping o non c'è match, ordine alfabetico completo.
    """
    all_mod = nodi_specifici_per_modulo_biomeccanico(project_root, modulo_scelto)
    if not all_mod:
        return []
    tessuto_ui = (tessuto_ui or "").strip()
    tipi = MAPPA_TESSUTO_UI_TO_TYPES.get(tessuto_ui)
    if not tipi:
        return sorted(all_mod)
    df, _ = load_master_specifici_dataframe(project_root)
    if df is None or getattr(df, "empty", True) or "Modulo_Biomeccanico" not in df.columns:
        return sorted(all_mod)
    target = (modulo_scelto or "").strip()
    set_mod = set(all_mod)
    nodes_match: List[str] = []
    seen_m = set()
    for _, row in df.iterrows():
        if str(row.get("Modulo_Biomeccanico", "")).strip() != target:
            continue
        if str(row.get("Tipo_Tessuto", "")).strip() not in tipi:
            continue
        nom = str(row.get("Nome_Nodo", "")).strip()
        if nom in set_mod and nom not in seen_m:
            seen_m.add(nom)
            nodes_match.append(nom)
    nodes_match.sort()
    rest = sorted(n for n in all_mod if n not in seen_m)
    if not nodes_match:
        return rest
    return nodes_match + rest


def modulo_biomeccanico_per_nome_nodo(
    df: pd.DataFrame,
    nome_nodo: str,
    regione_ui: Optional[str] = None,
) -> Optional[str]:
    """
    Dalla tabella master: ``Modulo_Biomeccanico`` per il ``Nome_Nodo`` indicato.
    Se più righe con lo stesso nome, si preferisce la riga la cui ``Regione_Anatomica``
    corrisponde alla regione UI (mappata come in ``lista_nodi_filtrati``).
    """
    if df is None or getattr(df, "empty", True):
        return None
    nn = (nome_nodo or "").strip()
    if not nn or "Nome_Nodo" not in df.columns or "Modulo_Biomeccanico" not in df.columns:
        return None
    sub = df[df["Nome_Nodo"].astype(str).str.strip() == nn]
    if sub.empty:
        return None
    if regione_ui and str(regione_ui).strip() and "Regione_Anatomica" in sub.columns:
        regione_master = MAPPA_REGIONI_UI_TO_MASTER.get(str(regione_ui).strip(), str(regione_ui).strip())
        sub2 = sub[sub["Regione_Anatomica"].astype(str).str.strip() == regione_master]
        if not sub2.empty:
            sub = sub2
    mod = sub.iloc[0].get("Modulo_Biomeccanico")
    if mod is None:
        return None
    s = str(mod).strip()
    return s if s else None
