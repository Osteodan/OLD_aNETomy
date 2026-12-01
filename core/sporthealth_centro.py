# -*- coding: utf-8 -*-
"""
Configurazione centro SportHealth (scheda prescrittiva cartacea).

Fonte primaria: tabella ``configurazioni_centro`` (struttura_nome=SportHealth).
Fallback hard-coded allineato al facsimile e al seed DB.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

STRUTTURA_NOME = "SportHealth"

NOME_CENTRO_DEFAULT = "SPORT HEALTH"
SOTTOTITOLO_DEFAULT = "CENTRI DI FISIOTERAPIA"

# Catalogo facsimile (24 voci, 2 colonne × 12) — etichette come in stampa cartacea
TERAPIE_FACSIMILE: Tuple[str, ...] = (
    "Ginnastica posturale di gruppo",
    "Rieducazione posturale individuale",
    "Plantare posturale",
    "Onde d'urto (EMS)",
    "Esame baropodometrico",
    "Tecarterapia",
    "Laser",
    "Ipertermia",
    "Massoterapia",
    "Magnetoterapia",
    "EVM",
    "SIS Sistema super induttivo",
    "RSQ1",
    "Riatletizzazione in campo",
    "Crioultrasuono",
    "Ultrasuono",
    "Tens",
    "Elettrostimolazione",
    "Linfodrenaggio",
    "Idrokinesiterapia",
    "Medicina Osteopatica",
    "Kinesi propriocettiva",
    "Rinforzo muscolare",
    "Game Ready",
)

TEST_MOVIMENTO_FACSIMILE: Tuple[str, ...] = (
    "Bioval",
    "Gait analysis",
    "Run analysis",
    "Squat analysis",
    "Test di salto",
    "Valutazione del ROM",
)

ESAMI_CONSIGLIATI_FACSIMILE: Tuple[str, ...] = (
    "RX",
    "Ecografia",
    "Risonanza Magnetica",
    "Tac",
    "Esami del sangue",
    "Elettromiografia",
)

CENTRI_DEFAULT: Tuple[Dict[str, Any], ...] = (
    {
        "numero": 1,
        "indirizzo": "Via dei Cessati Spiriti, 6/E - 8/A - 00179 Roma",
        "telefono": "0678851271 - 06.92599272 - 348.8414322",
        "email": "sporthealth1996@gmail.com",
    },
    {
        "numero": 2,
        "indirizzo": "Via Angelo della Pergola, 47 - 00176 Roma",
        "telefono": "0687568066",
        "email": "fisiomalatesta@gmail.com",
    },
    {
        "numero": 3,
        "indirizzo": "Viale J.F. Kennedy, 88 - 00043 Ciampino (Roma)",
        "telefono": "0686665910",
        "email": "info@fisichealthciampino.it",
    },
    {
        "numero": 4,
        "indirizzo": "Via Marco Decumio, 31 - 00174 Roma",
        "telefono": "0687568066 - 06.87568088",
        "email": "info@sporthealth.eu",
    },
    {
        "numero": 5,
        "indirizzo": "Largo Maresciallo Diaz, 13 - 00135 Roma",
        "telefono": "0645615300",
        "email": None,
    },
    {
        "numero": 6,
        "indirizzo": "Viale Ciamarra, 229 - 00173 Roma c/o Centro Benessere Caracalla",
        "telefono": "+39 06 7224976",
        "email": None,
    },
    {
        "numero": 7,
        "indirizzo": "Via Pietro Colletta, 5 - 00179 Roma",
        "telefono": "0678443201",
        "email": None,
    },
    {
        "numero": 8,
        "indirizzo": "Piazzale Konrad Adenauer, 8 - 00144 Roma",
        "telefono": "Cell. 3516281001",
        "email": "sporthealtheur@gmail.com",
    },
)

# Alias nomi catalogo aNETomy / DB → etichetta facsimile
_LABEL_ALIASES: Dict[str, str] = {
    "evm (electro-vibro-massage)": "EVM",
    "evm": "EVM",
    "tens (tens)": "Tens",
    "tens": "Tens",
    "kinesiterapia": "Idrokinesiterapia",
    "idrokinesiterapia": "Idrokinesiterapia",
    "chinesiterapia": "Idrokinesiterapia",
}


def _norm(s: str) -> str:
    return " ".join((s or "").strip().lower().replace("’", "'").split())


def etiketta_terapia_facsimile(nome: str) -> str:
    """Normalizza un nome terapia verso l'etichetta della scheda cartacea."""
    key = _norm(nome)
    if key in _LABEL_ALIASES:
        return _LABEL_ALIASES[key]
    for fac in TERAPIE_FACSIMILE:
        if _norm(fac) == key:
            return fac
    return (nome or "").strip()


def match_terapia_selezionata(nome_voce: str, catalogo: Sequence[str]) -> Optional[str]:
    """Restituisce l'etichetta catalogo se la voce prescritta vi corrisponde."""
    target = etiketta_terapia_facsimile(nome_voce)
    tkey = _norm(target)
    for c in catalogo:
        if _norm(etiketta_terapia_facsimile(c)) == tkey or _norm(c) == tkey:
            return etiketta_terapia_facsimile(c)
    # match parziale (es. «Massoterapia lombare»)
    for c in catalogo:
        ck = _norm(etiketta_terapia_facsimile(c))
        if ck and (ck in tkey or tkey in ck):
            return etiketta_terapia_facsimile(c)
    return None


def logo_sporthealth_path() -> Optional[str]:
    candidates = (
        os.path.join("logos_brand", "sporthealth.png"),
        os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "logos_brand", "sporthealth.png")
        ),
    )
    for p in candidates:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def corpo_umano_path() -> Optional[str]:
    candidates = (
        "CORPO_UMANO.jpg",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "CORPO_UMANO.jpg")),
    )
    for p in candidates:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def load_config_sporthealth(db_manager: Any = None) -> Dict[str, Any]:
    """Carica config SportHealth da DB o fallback facsimile."""
    out: Dict[str, Any] = {
        "struttura_nome": STRUTTURA_NOME,
        "nome_centro": NOME_CENTRO_DEFAULT,
        "sottotitolo": SOTTOTITOLO_DEFAULT,
        "terapie": list(TERAPIE_FACSIMILE),
        "centri_info": [dict(c) for c in CENTRI_DEFAULT],
        "logo_path": logo_sporthealth_path(),
        "test_movimento": list(TEST_MOVIMENTO_FACSIMILE),
        "esami_consigliati": list(ESAMI_CONSIGLIATI_FACSIMILE),
    }
    if not db_manager:
        return out
    try:
        with db_manager.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT nome_centro, sottotitolo, terapie, centri_info, logo_path "
                "FROM configurazioni_centro WHERE struttura_nome = ? AND attivo = 1",
                (STRUTTURA_NOME,),
            )
            row = cur.fetchone()
            if not row:
                return out
            if hasattr(row, "keys"):
                nome = row["nome_centro"]
                sotto = row["sottotitolo"]
                ter = row["terapie"]
                centri = row["centri_info"]
                logo = row["logo_path"]
            else:
                nome, sotto, ter, centri, logo = row
            if nome:
                out["nome_centro"] = str(nome).strip() or NOME_CENTRO_DEFAULT
            if sotto:
                out["sottotitolo"] = str(sotto).strip() or SOTTOTITOLO_DEFAULT
            ter_list = [str(x).strip() for x in _parse_json_list(ter) if str(x).strip()]
            if ter_list:
                # Allinea etichette facsimile (Kinesiterapia → Idrokinesiterapia, ecc.)
                out["terapie"] = [etiketta_terapia_facsimile(t) for t in ter_list]
            centri_list = _parse_json_list(centri)
            if centri_list:
                out["centri_info"] = [
                    dict(c) if isinstance(c, dict) else {"indirizzo": str(c)}
                    for c in centri_list
                ]
            if logo and os.path.isfile(str(logo)):
                out["logo_path"] = str(logo)
            elif not out.get("logo_path"):
                out["logo_path"] = logo_sporthealth_path()
    except Exception:
        pass
    return out


def terapie_colonne(terapie: Sequence[str]) -> Tuple[List[str], List[str]]:
    items = [etiketta_terapia_facsimile(t) for t in terapie if str(t).strip()]
    mid = (len(items) + 1) // 2
    return list(items[:mid]), list(items[mid:])
