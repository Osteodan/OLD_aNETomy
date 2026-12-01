# -*- coding: utf-8 -*-
"""
Contesto cartella paziente per analisi SOAP: antropometria anagrafica +
sintesi compact di dati strumentali / clinici già in archivio.

Fonte autorevole antropometria = tabella ``pazienti`` (non colloquio).
I blocchi prompt dicono al modello di usarli per coerenza O/A/P senza inventare.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _fnum(v: Any) -> Optional[float]:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _inum(v: Any) -> Optional[int]:
    try:
        if v is None or v == "":
            return None
        n = int(float(v))
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def calcola_bmi(peso_kg: Any, altezza_cm: Any) -> Optional[float]:
    p = _fnum(peso_kg)
    h = _fnum(altezza_cm)
    if not p or not h or h <= 0:
        return None
    m = h / 100.0
    if m <= 0:
        return None
    return round(p / (m * m), 1)


def carica_antropometria_anagrafica(
    db: Any,
    paziente_id: Optional[str],
) -> Dict[str, Any]:
    """Carica eta/sesso/peso/altezza da anagrafica (+ BMI)."""
    out: Dict[str, Any] = {
        "eta": None,
        "sesso": None,
        "peso": None,
        "altezza": None,
        "bmi": None,
        "fonte": "anagrafica",
    }
    if not db or not paziente_id:
        return out
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        pid = norm_codice_paziente(paziente_id)
    except Exception:
        pid = str(paziente_id or "").strip()
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT eta, sesso, peso, altezza FROM pazienti "
                "WHERE id = ? AND (data_eliminazione IS NULL OR data_eliminazione = '')",
                (pid,),
            )
            row = cur.fetchone()
        if not row:
            return out
        out["eta"] = _inum(row[0])
        out["sesso"] = (str(row[1]).strip().upper()[:1] if row[1] else None) or None
        out["peso"] = _fnum(row[2])
        out["altezza"] = _fnum(row[3])
        out["bmi"] = calcola_bmi(out["peso"], out["altezza"])
    except Exception as e:
        logger.debug("carica_antropometria_anagrafica: %s", e)
    return out


def formatta_blocco_antropometria(antrop: Optional[Dict[str, Any]]) -> str:
    if not isinstance(antrop, dict):
        return ""
    pezzi: List[str] = []
    if antrop.get("eta") is not None:
        pezzi.append(f"Età anagrafica: {antrop['eta']} anni")
    if antrop.get("sesso"):
        pezzi.append(f"Sesso: {antrop['sesso']}")
    if antrop.get("peso") is not None:
        pezzi.append(f"Peso: {antrop['peso']:g} kg")
    if antrop.get("altezza") is not None:
        pezzi.append(f"Altezza: {antrop['altezza']:g} cm")
    if antrop.get("bmi") is not None:
        pezzi.append(f"BMI: {antrop['bmi']}")
    if not pezzi:
        return (
            "**═══════════════════════════════════════════════════════════════════════════════════**\n"
            "**DATI ANAGRAFICI ANTROPOMETRICI**\n"
            "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
            "Età / peso / altezza **non** disponibili in anagrafica. "
            "**Vietato** inferirli dal colloquio o inventare soglie demografiche "
            "(es. età >70, paziente anziano).\n\n"
            "**Fine dati antropometrici.**\n\n"
        )
    body = "\n".join(f"- {x}" for x in pezzi)
    sesso_line = ""
    if antrop.get("sesso"):
        try:
            from core.soap_gender_agreement import gender_prompt_directive

            sesso_line = gender_prompt_directive(antrop.get("sesso")) + " "
        except Exception:
            sesso_line = (
                f"Sesso anagrafico {antrop.get('sesso')}: allinea accordo di genere "
                "in prosa S/O/P (il/la paziente). "
            )
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**DATI ANAGRAFICI ANTROPOMETRICI (fonte cartella — autorevoli)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Usa **solo** questi valori per età/peso/altezza/BMI. "
        "**Non** inferire età o morfologia dal trascritto. "
        "**Non** attribuire artrosi/prognosi a soglie età non presenti qui. "
        "Se un dato manca sotto, non inventarlo. "
        f"{sesso_line}\n\n"
        f"{body}\n\n"
        "**Fine dati antropometrici.**\n\n"
    )


def _safe_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        logger.debug("contesto clinico skip %s: %s", getattr(fn, "__name__", fn), e)
        return None


def _sintesi_hrv(db: Any, paziente_id: str) -> Optional[str]:
    try:
        from models.hrv_model import HRVModel

        hrv = HRVModel(db)
        sessioni = hrv.get_sessioni_hrv_paziente(paziente_id, limit=1) or []
        if not sessioni:
            rows = hrv.get_hrv_paziente(paziente_id, limit=3) or []
            if not rows:
                return None
            r0 = rows[0] if isinstance(rows[0], dict) else {}
            data = r0.get("data_rilevazione") or r0.get("data") or "?"
            bits = [f"ultima rilevazione {data}"]
            for k, lab in (
                ("rmssd", "RMSSD"),
                ("sdnn", "SDNN"),
                ("hf_power", "HF"),
                ("lf_power", "LF"),
            ):
                if r0.get(k) is not None:
                    bits.append(f"{lab}={r0.get(k)}")
            return "HRV: " + "; ".join(bits)
        s0 = sessioni[0] if isinstance(sessioni[0], dict) else {}
        data = s0.get("data_sessione") or s0.get("data") or "?"
        return f"HRV: ultima sessione {data}"
    except Exception as e:
        logger.debug("sintesi HRV: %s", e)
        return None


def _sintesi_stabilometria(db: Any, paziente_id: str) -> Optional[str]:
    try:
        from models.stabilometria_model import StabilometriaModel

        st = StabilometriaModel(db)
        syn = st.get_sintesi_stabilometria_per_soap(paziente_id)
        if not syn or not syn.get("presente"):
            return None
        pezzi = [f"profilo={syn.get('profilo') or 'N/D'}"]
        if syn.get("livello_stabilita"):
            pezzi.append(f"stabilità={syn.get('livello_stabilita')}")
        if syn.get("data_ultimo_esame"):
            pezzi.append(f"data={syn.get('data_ultimo_esame')}")
        fr = syn.get("fattori_rischio") or []
        if isinstance(fr, list) and fr:
            pezzi.append("rischio: " + "; ".join(str(x)[:80] for x in fr[:2]))
        return "Stabilometria: " + "; ".join(pezzi)
    except Exception as e:
        logger.debug("sintesi stabilometria: %s", e)
        return None


def _sintesi_myoton(db: Any, paziente_id: str) -> Optional[str]:
    try:
        from models.myoton_model import MyotonModel

        m = MyotonModel(db)
        row = m.get_ultima_misurazione(paziente_id)
        if not row or not isinstance(row, dict):
            return None
        muscolo = row.get("muscolo") or "?"
        data = row.get("data_rilevazione") or row.get("created_at") or "?"
        bits = [f"muscolo={muscolo}", f"data={data}"]
        for k in ("frequency", "stiffness", "decrement", "relaxation", "creep"):
            if row.get(k) is not None:
                bits.append(f"{k}={row.get(k)}")
        return "Myoton: " + "; ".join(bits[:6])
    except Exception as e:
        logger.debug("sintesi myoton: %s", e)
        return None


def _sintesi_metriche_e_referti(db: Any, paziente_id: str) -> List[str]:
    lines: List[str] = []
    try:
        from models.followup import FollowupModel

        fu = FollowupModel(db)
        metriche = fu.get_metriche_paziente(paziente_id, limit=12) or []
        # Dedup per tipo (ultima)
        seen = set()
        for m in metriche:
            if not isinstance(m, dict):
                continue
            tipo = str(m.get("tipo_metrica") or "").strip()
            if not tipo or tipo.lower() in seen:
                continue
            seen.add(tipo.lower())
            val = m.get("valore")
            unita = str(m.get("unita_misura") or "").strip()
            data = m.get("data_rilevazione") or ""
            lines.append(
                f"Metrica {tipo}: {val}{(' ' + unita) if unita else ''}"
                + (f" ({data})" if data else "")
            )
            if len(lines) >= 6:
                break
        referti = fu.get_referti_radiologici_paziente(paziente_id, limit=4) or []
        for r in referti:
            if not isinstance(r, dict):
                continue
            tipo = str(r.get("tipo_referto") or "referto").strip()
            data = r.get("data_esame") or r.get("data_caricamento") or ""
            dx = str(r.get("diagnosi") or "").strip()
            if len(dx) > 160:
                dx = dx[:160] + "…"
            bit = f"Referto {tipo}"
            if data:
                bit += f" ({data})"
            if dx:
                bit += f": {dx}"
            lines.append(bit)
    except Exception as e:
        logger.debug("sintesi metriche/referti: %s", e)
    return lines


def carica_sintesi_strumentali_clinici(
    db: Any,
    paziente_id: Optional[str],
) -> List[str]:
    """Elenco compact di esami/strumentali disponibili in cartella."""
    if not db or not paziente_id:
        return []
    pid = str(paziente_id).strip()
    lines: List[str] = []
    for syn in (
        _sintesi_hrv(db, pid),
        _sintesi_stabilometria(db, pid),
        _sintesi_myoton(db, pid),
    ):
        if syn:
            lines.append(syn)
    lines.extend(_sintesi_metriche_e_referti(db, pid))
    return lines[:14]


def formatta_blocco_strumentali_clinici(lines: Optional[List[str]]) -> str:
    items = [str(x).strip() for x in (lines or []) if str(x).strip()]
    if not items:
        return (
            "**═══════════════════════════════════════════════════════════════════════════════════**\n"
            "**DATI STRUMENTALI / CLINICI IN CARTELLA**\n"
            "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
            "Nessun esame strumentale o metrica clinico-strumentale recente in archivio. "
            "Usa solo ciò che emerge dal colloquio odierno; **non inventare** referti o valori.\n\n"
            "**Fine dati strumentali.**\n\n"
        )
    body = "\n".join(f"- {x}" for x in items)
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**DATI STRUMENTALI / CLINICI IN CARTELLA (già acquisiti)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Sintesi degli esami/metriche già presenti per il paziente. "
        "Usali per **coerenza** di Obiettivo / Assessment / Plan e correlazioni cliniche. "
        "**Non inventare** valori assenti. Se un reperto non è pertinente alla seduta odierna, "
        "non forzarlo in S; puoi citarlo in A/O solo se clinicamente rilevante.\n\n"
        f"{body}\n\n"
        "**Fine dati strumentali.**\n\n"
    )


def build_blocchi_contesto_cartella_paziente(
    db: Any,
    paziente_id: Optional[str],
) -> Tuple[str, Dict[str, Any], List[str]]:
    """
    Ritorna ``(blocco_prompt, antropometria_dict, linee_strumentali)``.
    """
    antrop = carica_antropometria_anagrafica(db, paziente_id)
    strumentali = carica_sintesi_strumentali_clinici(db, paziente_id)
    blocco = (
        formatta_blocco_antropometria(antrop)
        + formatta_blocco_strumentali_clinici(strumentali)
    )
    return blocco, antrop, strumentali


def applica_antropometria_a_soap(
    soap: Dict[str, Any],
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Marca antropometria anagrafica e allinea accordo di genere S/O/P se sesso noto."""
    if not isinstance(soap, dict):
        return soap or {}
    antrop = carica_antropometria_anagrafica(db, paziente_id)
    soap["_paziente_antropometria"] = {
        k: antrop.get(k) for k in ("eta", "sesso", "peso", "altezza", "bmi", "fonte")
    }
    # Se c'è età, allinea anche il gate età (idempotente)
    try:
        from core.assessment_eta_sync import applica_eta_paziente_a_soap

        soap = applica_eta_paziente_a_soap(soap, db=db, paziente_id=paziente_id)
    except Exception:
        pass
    # Accordo genere da sesso anagrafica (il/la paziente) — rete di sicurezza post-LLM.
    try:
        from core.soap_gender_agreement import allinea_accordo_genere_soap

        soap = allinea_accordo_genere_soap(
            soap,
            antrop.get("sesso"),
            db=db,
            paziente_id=paziente_id,
        )
    except Exception:
        pass
    return soap
