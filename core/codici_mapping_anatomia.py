# -*- coding: utf-8 -*-
"""
Gate anti-mapping anatomia↔codice clinicamente assurdi.

Esempi corpus-general (non paziente-specifici):
  - titolo WHO GI (IBS / bowel) etichettato su rachide cervicale via motivazione MSK
  - titolo ginecologico (cervicitis) confuso con «cervicale» muscolo-scheletrico

Regole deterministiche: famiglia clinica del titolo/codice ICD-11 vs distretto MSK
in motivazione/localizzazione. Non riscrive titoli; droppa o segnala.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional, Set

from core.codici_problema_n_geo import region_labels_da_testo

# Distretti muscolo-scheletrici / cranio-cervico-mandibolari tipici del referto.
_MSK_REGIONS: Set[str] = frozenset(
    {
        "collo",
        "lombare",
        "dorso",
        "torace",
        "spalla",
        "ginocchio",
        "anca",
        "gomito",
        "mano_polso",
        "caviglia",
        "piede",
        "tallone",
        "gluteo",
        "clavicola",
        "coscia",
        "atm_trigemino",
        "masticazione",
    }
)

# Prefissi ICD-11: apparati non-MSK (capitoli).
_ICD11_PREFIX_FAM = (
    (re.compile(r"(?i)^D[A-E]"), "gi"),
    (re.compile(r"(?i)^GA"), "gyn"),
    (re.compile(r"(?i)^GB"), "gu"),
    (re.compile(r"(?i)^GC"), "gu"),
)

_RX_TITOLO_GI = re.compile(
    r"(?i)\b(?:"
    r"irritable\s+bowel|ibs\b|bowel\s+disorder|"
    r"sindrome\s+dell['\u2019]?intestino\s+irritabile|"
    r"intestin\w*\s+irritab|gastroenterit|colitis|crohn|"
    r"functional\s+bowel|diverticul|dispeps|"
    r"reflusso\s+gastro|gastrit"
    r")\b"
)

_RX_TITOLO_GYN = re.compile(
    r"(?i)\b(?:"
    r"cervicitis|cervicite|"
    r"cervix\b|cervice\s+uterina|"
    r"endometrit|vaginism|vaginitis|"
    r"pelvic\s+inflammatory|"
    r"uterin\w*|ovar(?:y|ian|ie)|salpingit|"
    r"cervical\s+(?:cancer|intraepithelial|dysplasia|erosion|polyp|smear|canal|os)\b"
    r")\b"
)

# Falso positivo «cervic*» ginecologico (mai MSK collo).
_RX_CERVIX_GYN_TOKEN = re.compile(
    r"(?i)\b(?:"
    r"cervicitis|cervicite|"
    r"cervix\b|cervice\s+uterina|"
    r"cervical\s+(?:cancer|intraepithelial|dysplasia|erosion|polyp|smear|canal|os)\b"
    r")\b"
)


def _stem_codice_icd11(item: dict) -> str:
    raw = (
        item.get("codice_icd11")
        or item.get("codice_icd")
        or item.get("codice")
        or ""
    )
    return str(raw or "").strip().upper().replace(" ", "")


def _blob_titolo_who(item: dict) -> str:
    return " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "diagnosis", "descrizione_codice", "descrizione")
    )


def _blob_evidenza_distretto(item: dict) -> str:
    return " ".join(
        str(item.get(k) or "")
        for k in (
            "motivazione",
            "citazione_colloquio",
            "citazione_trascrizione",
            "evidenza_testuale",
            "localizzazione_distretto",
            "distretto_icf",
        )
    )


def famiglia_non_msk_titolo(item: dict) -> Optional[str]:
    """Famiglia clinica non-MSK del titolo/codice, o None."""
    if not isinstance(item, dict):
        return None
    stem = _stem_codice_icd11(item)
    for rx, fam in _ICD11_PREFIX_FAM:
        if stem and rx.match(stem):
            return fam
    blob = _blob_titolo_who(item)
    if not blob.strip():
        return None
    if _RX_TITOLO_GYN.search(blob):
        return "gyn"
    if _RX_TITOLO_GI.search(blob):
        return "gi"
    return None


def testo_ha_falso_positivo_cervix_gyn(text: str) -> bool:
    return bool(_RX_CERVIX_GYN_TOKEN.search(str(text or "")))


def regioni_msk_da_evidenza(item: dict) -> Set[str]:
    return region_labels_da_testo(_blob_evidenza_distretto(item)) & _MSK_REGIONS


def is_mapping_anatomia_codice_assurdo(item: Any) -> bool:
    """
    True se titolo/codice appartiene a famiglia non-MSK (GI/gyn/GU) ma
    motivazione/localizzazione indicano un distretto muscolo-scheletrico.
    """
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("confermato_umano") or str(item.get("stato_pipeline") or "").strip().lower() == "confermato_umano":
        return False

    fam = famiglia_non_msk_titolo(item)
    if not fam:
        return False

    title_regs = region_labels_da_testo(_blob_titolo_who(item)) & _MSK_REGIONS
    # Titolo davvero MSK (es. «cervicalgia») → non assurdo
    if title_regs:
        return False

    msk_ev = regioni_msk_da_evidenza(item)
    if not msk_ev:
        return False
    return True


def drop_codici_mapping_anatomia_assurdo(codici: Any) -> Any:
    """Rimuove voci con mapping anatomia↔codice clinicamente incoerente."""
    if not isinstance(codici, list):
        return codici
    out: List[Any] = []
    for c in codici:
        if isinstance(c, dict) and is_mapping_anatomia_codice_assurdo(c):
            continue
        out.append(c)
    return out


# --- Gate anti-mismatch sede (condizione/regione vs WHO/motivazione) ---

_RX_STUB_COND_ANATOMICA = re.compile(
    r"(?i)^\s*(?:il\s+|la\s+|un\s+|una\s+)?"
    r"(?:lombare|cervicale|dolore|fastidio|schiena|collo|anca|ginocchio|spalla)\s*$"
)

# Codice ICD-11 foglia → distretto tipico (solo foglie sintomo mono-sede)
_ICD11_SEDE_FOGLIA = (
    (re.compile(r"(?i)^ME84\.0"), "collo"),
    (re.compile(r"(?i)^ME84\.2"), "lombare"),
    (re.compile(r"(?i)^ME84\.1"), "dorso"),
)


def _voce_p1_o_attuale(item: dict) -> bool:
    tipo = str(item.get("tipo") or "").strip().lower()
    amb = str(item.get("ambito_ui") or "").strip().lower()
    fc = str(item.get("fonte_codifica") or "").strip().lower()
    # Solo ICF terapista/esame = P3; icf_paziente resta P1 (sintomo paziente).
    if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo") or amb in (
        "p3_valutazione_o",
        "p2_baseline",
    ):
        return False
    if tipo in ("pregresso", "baseline", "anamnesi", "p2", "icf"):
        return False
    if tipo in ("attuale", "sintomo", "current", "p1", "") or "p1" in amb:
        return True
    return fc in ("sintomi_anamnesi", "icf_paziente", "motivo_consulto")


def regioni_sede_riga(item: dict) -> Set[str]:
    """Distretto dichiarato dalla riga (regione/loc/condizione anatomica), senza titolo WHO EN."""
    if not isinstance(item, dict):
        return set()
    parts = [
        str(item.get("regione_anatomica") or ""),
        str(item.get("localizzazione_distretto") or ""),
        str(item.get("distretto") or ""),
        str(item.get("etichetta") or ""),
        str(item.get("etichetta_distretto") or ""),
    ]
    cond = str(item.get("condizione") or item.get("diagnosis") or "").strip()
    # Condizione IT/stub anatomico conta come sede; non mischiare descrizione_codice WHO
    if cond:
        parts.append(cond)
    return region_labels_da_testo(" ".join(parts)) & _MSK_REGIONS


def regioni_titolo_who_o_codice(item: dict) -> Set[str]:
    """Distretti implicati da descrizione_codice / codice ICD (non dalla condizione IT)."""
    if not isinstance(item, dict):
        return set()
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("descrizione_codice", "descrizione", "diagnosis")
    )
    regs = region_labels_da_testo(blob) & _MSK_REGIONS
    code = str(
        item.get("codice_icd11") or item.get("codice") or item.get("codice_icd") or ""
    ).strip()
    for rx, lab in _ICD11_SEDE_FOGLIA:
        if code and rx.match(code.replace(" ", "")):
            regs.add(lab)
    return regs


def is_sede_mismatch_voce(item: Any) -> bool:
    """
    True se la sede riga (regione/loc/condizione) e il titolo WHO/codice
    indicano distretti MSK incompatibili (es. lombare + Cervical spine pain / ME84.0).
    """
    if not isinstance(item, dict):
        return False
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(item):
            return False
    except Exception:
        pass
    if item.get("confermato_umano") or str(
        item.get("stato_pipeline") or ""
    ).strip().lower() == "confermato_umano":
        return False
    if not _voce_p1_o_attuale(item):
        return False

    sede = regioni_sede_riga(item)
    who = regioni_titolo_who_o_codice(item)
    if not sede or not who:
        # Motivazione aliena rispetto a sede dichiarata
        mot = str(item.get("motivazione") or "").strip()
        if sede and mot:
            mot_regs = region_labels_da_testo(mot) & _MSK_REGIONS
            if mot_regs and not (sede & mot_regs):
                return True
        return False
    if sede & who:
        # Anche con overlap: stub lombare + Cervical spine pain resta mismatch duro
        cond = str(item.get("condizione") or "").strip()
        if _RX_STUB_COND_ANATOMICA.match(cond) and who - sede:
            return True
        return False
    return True


def ripara_sede_mismatch_voce(item: dict) -> bool:
    """
    Auto-fix minimo: svuota codice/WHO incoerenti; allinea motivazione alla sede riga.
    Restituisce True se modificato.
    """
    if not isinstance(item, dict) or not is_sede_mismatch_voce(item):
        return False
    changed = False
    sede = regioni_sede_riga(item)
    who = regioni_titolo_who_o_codice(item)
    # Drop WHO/codice alieni
    if who and sede and not (sede & who):
        for k in ("codice", "codice_icd11", "codice_icd", "descrizione_codice", "descrizione"):
            if item.get(k):
                item.pop(k, None)
                changed = True
        item["oms_motivo"] = "sede_mismatch_who_vs_regione"
        item["pipeline_nota"] = (
            "Sede riga vs descrizione_codice/motivazione incoerenti: "
            "codice WHO svuotato (auto-fix)."
        )
        changed = True
    elif who - sede and _RX_STUB_COND_ANATOMICA.match(
        str(item.get("condizione") or "").strip()
    ):
        for k in ("codice", "codice_icd11", "codice_icd", "descrizione_codice", "descrizione"):
            if item.get(k) and (
                region_labels_da_testo(str(item.get(k))) & (who - sede)
                or str(item.get("codice") or item.get("codice_icd11") or "")
            ):
                item.pop(k, None)
                changed = True
        item["oms_motivo"] = "sede_mismatch_stub_who"
        changed = True

    # Motivazione aliena → riduci alla condizione/sede
    mot = str(item.get("motivazione") or "").strip()
    if mot:
        mot_regs = region_labels_da_testo(mot) & _MSK_REGIONS
        if sede and mot_regs and not (sede & mot_regs):
            cond = str(item.get("condizione") or "").strip()
            if cond and not _RX_STUB_COND_ANATOMICA.match(cond):
                item["motivazione"] = cond
            else:
                # Vuota: integra_motivi / riallinea la riempiranno da S
                item["motivazione"] = ""
            changed = True
    return changed


def _lab_da_stub_cond(cond: str, sede: Set[str]) -> str:
    if sede:
        lab = next(iter(sede))
        return "collo" if lab == "collo" else lab
    low = str(cond or "").strip().lower()
    if low in ("cervicale", "collo"):
        return "collo"
    if low in ("schiena", "lombare"):
        return "lombare"
    return low


def _fill_cond_da_s(c: dict, lab: str, s_testo: str) -> Optional[dict]:
    if not lab or not s_testo:
        return None
    try:
        from core.codici_coerenza_clinica import (
            _LABEL_IT_PER_REGIONE,
            _condizione_preferita_per_regione,
            _estrai_frase_per_regione,
        )

        fr = _estrai_frase_per_regione(s_testo, lab) or ""
        # Preferisci frase grezza più lunga se atomizza ha ridotto a stub anatomico
        if not fr or _RX_STUB_COND_ANATOMICA.match(fr.strip()):
            # Fallback: prima frase S che cita il distretto (senza atomizza aggressivo)
            rx_map = {
                "lombare": r"(?i)[^.!]*(?:mal\s+di\s+schiena|lombalg|lombare|schiena)[^.!]*",
                "collo": r"(?i)[^.!]*(?:cervic|collo|nuca)[^.!]*",
                "anca": r"(?i)[^.!]*(?:anca|hip)[^.!]*",
                "ginocchio": r"(?i)[^.!]*(?:ginocch|gonalg)[^.!]*",
                "spalla": r"(?i)[^.!]*(?:spalla|shoulder)[^.!]*",
            }
            rx = rx_map.get(lab)
            if rx:
                m = re.search(rx, s_testo)
                if m:
                    fr = m.group(0).strip(" .;")
        if not fr:
            fr = _LABEL_IT_PER_REGIONE.get(lab) or lab
        out = dict(c)
        preferred = _condizione_preferita_per_regione(lab, fr, fr)
        if not preferred or _RX_STUB_COND_ANATOMICA.match(preferred.strip()):
            preferred = _LABEL_IT_PER_REGIONE.get(lab) or preferred or lab
        out["condizione"] = preferred
        mot = str(out.get("motivazione") or "").strip()
        mot_regs = region_labels_da_testo(mot) & _MSK_REGIONS if mot else set()
        if (
            not mot
            or (mot_regs and lab not in mot_regs)
            or _RX_STUB_COND_ANATOMICA.match(mot)
        ):
            out["motivazione"] = fr[:500] if fr and not _RX_STUB_COND_ANATOMICA.match(fr) else (
                _LABEL_IT_PER_REGIONE.get(lab) or preferred
            )
        out["regione_anatomica"] = out.get("regione_anatomica") or lab
        out["origine_codifica"] = out.get("origine_codifica") or "riparato_stub_p1"
        # Se era slot EMPTY su icf_paziente mash, riporta a sintomi_anamnesi
        fc = str(out.get("fonte_codifica") or "").strip().lower()
        if fc == "icf_paziente" and not str(c.get("condizione") or "").strip():
            out["fonte_codifica"] = "sintomi_anamnesi"
        # Dopo fill: drop WHO alieno se ancora mismatch
        if is_sede_mismatch_voce(out):
            ripara_sede_mismatch_voce(out)
        return out
    except Exception:
        return None


def ripara_o_drop_p1_tossici(codici: Any, soap: Any = None) -> Any:
    """
    P1 tossici deterministici (no LLM):
      - reperti O (palpazione/TART/Tc/sticky/scaleni/…) → **drop** (restano in O/DS;
        non P3: P3 = attività di vita, non test/TART)
      - drop slot EMPTY (condizione vuota senza fill)
      - stub anatomico nudo → completa evidence-gated da S oppure drop
      - mismatch sede WHO ↔ regione → auto-fix minimo

    P1 resta solo voce paziente / condizione da S. Non riscrive O.
    Holdout utente = colloqui nuovi (regole corpus-general).
    """
    if not isinstance(codici, list):
        return codici

    s_testo = ""
    if isinstance(soap, dict):
        try:
            from core.codici_coerenza_clinica import estratto_sintomi_riferiti_subjective

            s_testo = estratto_sintomi_riferiti_subjective(soap) or ""
        except Exception:
            sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
            s_testo = str((sub or {}).get("descrizione_sintomi") or "")

    out: List[Any] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        try:
            from core.codici_lock_operatore import voce_lock_operatore

            if voce_lock_operatore(c) or c.get("confermato_umano"):
                out.append(c)
                continue
        except Exception:
            pass

        if not _voce_p1_o_attuale(c):
            out.append(c)
            continue

        row = dict(c)

        # Reperto O in P1 → P3 (export/PDF non lo etichetta come Attuale sintomo)
        try:
            from core.attribuzione_s_o_reperti import voce_codice_e_reperto_o_esame
            if voce_codice_e_reperto_o_esame(row):
                # Fuori da P1 e fuori da P3: reperto O/TART ≠ attività di vita
                continue
        except Exception:
            pass

        cond = str(row.get("condizione") or row.get("diagnosis") or "").strip()
        code = str(
            row.get("codice_icd11") or row.get("codice") or row.get("codice_icf") or ""
        ).strip()

        # EMPTY condizione
        if not cond:
            sede = regioni_sede_riga(row) or (
                region_labels_da_testo(str(row.get("motivazione") or "")) & _MSK_REGIONS
            )
            filled = None
            if len(sede) == 1 and s_testo:
                filled = _fill_cond_da_s(row, next(iter(sede)), s_testo)
            if filled is None:
                # Anche con descrizione OMS residuale: slot EMPTY tossico
                continue
            row = filled
            cond = str(row.get("condizione") or "").strip()
            if not cond:
                continue

        # Stub anatomico nudo
        if _RX_STUB_COND_ANATOMICA.match(cond):
            lab = _lab_da_stub_cond(cond, regioni_sede_riga(row))
            filled = _fill_cond_da_s(row, lab, s_testo) if s_testo else None
            if filled is None:
                continue
            row = filled

        # Mismatch sede ↔ WHO/motivazione
        if is_sede_mismatch_voce(row):
            ripara_sede_mismatch_voce(row)
            cond2 = str(row.get("condizione") or "").strip()
            if _RX_STUB_COND_ANATOMICA.match(cond2):
                lab = _lab_da_stub_cond(cond2, regioni_sede_riga(row))
                filled = _fill_cond_da_s(row, lab, s_testo) if s_testo else None
                if filled is None:
                    continue
                row = filled
            # Se dopo riparazione resta mismatch duro senza WHO e senza motivazione coerente
            elif is_sede_mismatch_voce(row) and not str(row.get("motivazione") or "").strip():
                continue

        out.append(row)
    return out
