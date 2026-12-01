# -*- coding: utf-8 -*-
"""
Interventi in seduta ↔ motivo: stesso stile dei fattori aggravanti in S,
ma **solo se il nesso è chiaro**.

Formato (se chiaro):
  «Mobilizzazione gamba sinistra (per la sciatica/piriforme).»
  «Tutore piede sinistro (per il gonfiore al piede).»

Politica restrittiva:
- Niente ``(n.X)`` né matching al problema primario.
- ``(per …)`` solo se:
  (a) già nella voce con distretto coerente, oppure
  (b) distretto/sintomo del motivo compare **esplicitamente** nella finestra
      del grezzo attorno alla tecnica (non basta deixis «qua/qui»).
- Condizioni dubbie → solo la tecnica, senza motivo.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.codici_problema_n_geo import region_labels_da_testo

_RX_TAG_PER_LUNGO = re.compile(r"(?i)\s*[—\-–]\s*per\s*:\s*(.+)$")
_RX_TAG_PER_S = re.compile(
    r"(?i)\s*\(\s*per\s+(?:il|la|lo|l['\u2019]|i|le|un|una)?\s*(.+?)\s*\)\s*\.?$"
)
_RX_PROBLEMA_N = re.compile(r"(?i)\(\s*n\.?\s*\d+\s*\)")
_RX_PER_IN_FATTORI = re.compile(
    r"(?i)\(\s*per\s+(?:il|la|lo|l['\u2019]|i|le)?\s*([^)]+?)\s*\)"
)

_RX_TECNICA = re.compile(
    r"(?i)\b("
    r"onde\s+d['\u2019]?urto|tutore|rilascio\s+miofasciale|mobilizzaz\w+|"
    r"manipolaz\w+|decompressione|stretching(?:\s+guidato)?|"
    r"thrust|HVLA|\bMET\b|dry\s+needling|taping|massaggio|"
    r"pressione\s+ischemica|crioterapia|termoterapia"
    r")\b"
)

# Solo deixis / «osso» senza nome di distretto → nesso dubbio
_RX_SOLO_DEIXIS = re.compile(
    r"(?i)\b(?:"
    r"qua|qui|questo|questa|cos[iì]|forte|"
    r"osso|mobilizz\w*|infiamm\w*|per\s+questo"
    r")\b"
)

_LABEL_IT = {
    "piede": "il piede",
    "caviglia": "la caviglia",
    "ginocchio": "il ginocchio",
    "gamba": "la gamba",
    "gluteo": "il gluteo",
    "coccige": "il coccige",
    "lombare": "la regione lombare",
    "spalla": "la spalla",
    "collo": "il collo",
    "clavicola": "la clavicola",
    "anca": "l'anca",
    "coscia": "la coscia",
    "mano_polso": "il polso/mano",
    "atm_trigemino": "il trigemino",
}

# Token anatomici/sintomo che rendono il nesso «esplicito» nel grezzo
_RX_DISTRETTO_ESPLICITO = re.compile(
    r"(?i)\b(?:"
    r"piede|caviglia|ginocchi\w*|gamba|glute\w*|coccig\w*|lombar\w*|"
    r"spall\w*|coll\w*|nuca|clavicol\w*|anc\w*|coscia|polso|mano|"
    r"pollice|alluce|dito|metatars\w*|sciatic\w*|piriforme|"
    r"gonfiore|scossa|rizoartros\w*"
    r")\b"
)


def _regs(text: str) -> Set[str]:
    """Regioni anatomiche + alias clinici usati in S/P."""
    r = set(region_labels_da_testo(text))
    t = str(text or "").lower()
    if re.search(r"\bcoccig", t):
        r.add("coccige")
    if re.search(r"\b(?:gamba|piriforme|sciatic)", t):
        r.update({"gamba", "gluteo"})
    if re.search(r"\bglute", t):
        r.add("gluteo")
    if re.search(r"\b(?:pollice|polso|rizoartros)", t):
        r.add("mano_polso")
    if re.search(r"\balluce\b", t):
        r.add("piede")
    return r


def _strip_motivo(voce: str) -> str:
    t = str(voce or "").strip()
    t = _RX_TAG_PER_LUNGO.sub("", t).strip()
    t = _RX_TAG_PER_S.sub("", t).strip()
    t = _RX_PROBLEMA_N.sub("", t).strip()
    return t.rstrip(" .;,—–-")


def _articolo_per(motivo: str) -> str:
    m = re.sub(r"\s+", " ", str(motivo or "").strip())
    m = re.sub(r"(?i)^(il|la|lo|l['\u2019]|i|le|un|una)\s+", "", m).strip()
    if not m:
        return ""
    low = m.lower()
    if low.startswith(("scossa", "sindrome", "sensazione", "mobilità", "tensione")):
        return f"la {m}" if not low.startswith("la ") else m
    if low.startswith(("gonfiore", "dolore", "tiraggio", "livido")):
        return f"il {m}" if not low.startswith("il ") else m
    if m.lower().startswith(("il ", "la ", "lo ", "l'", "l’")):
        return m
    return m


def _format_voce(base: str, motivo: Optional[str]) -> str:
    b = (base or "").strip().rstrip(" .;,—–-")
    if not b:
        return ""
    if motivo:
        m = _articolo_per(motivo)
        m = re.sub(r"(?i)^(il|la|lo)\s+(il|la|lo)\s+", r"\1 ", m).strip()
        out = f"{b} (per {m})."
    else:
        out = b + "."
    return out


def _targets_da_soap(soap: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Target clinici già in S, nello stile dei fattori aggravanti."""
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()

    def _add(label: str, *, fonte: str) -> None:
        lab = re.sub(r"\s+", " ", str(label or "").strip(" .;,"))
        lab = _RX_PROBLEMA_N.sub("", lab).strip()
        if len(lab) < 5:
            return
        if len(lab) > 64:
            cut = lab[:63]
            if " " in cut:
                cut = cut.rsplit(" ", 1)[0]
            lab = cut.rstrip(" ,;:") + "…"
        key = lab.lower()
        if key in seen:
            return
        seen.add(key)
        out.append({"label": lab, "regioni": _regs(lab), "fonte": fonte})

    sub = soap.get("subjective") if isinstance(soap, dict) else {}
    if isinstance(sub, dict):
        for key in ("fattori_aggravanti", "fattori_allevianti"):
            raw = sub.get(key)
            text = (
                " ".join(str(x) for x in raw)
                if isinstance(raw, list)
                else str(raw or "")
            )
            for m in _RX_PER_IN_FATTORI.finditer(text):
                _add(m.group(1), fonte="fattori_s")
        descr = str(sub.get("descrizione_sintomi") or "")
        candidati_s = [
            (r"(?i)sciatica|piriforme", "sciatica/piriforme"),
            (r"(?i)clavicol\w*.{0,40}cort", "tiraggio clavicola"),
            (r"(?i)coccig", "dolore al coccige"),
            (
                r"(?i)gonfiore.{0,40}piede|piede.{0,40}gonfiore|gonfiore",
                "gonfiore al piede"
                if re.search(r"(?i)piede|dito", descr)
                else "gonfiore",
            ),
            (
                r"(?i)scossa\s+elettrica.{0,40}piede|scossa\s+elettrica.{0,40}dito",
                "scossa elettrica al piede",
            ),
            (r"(?i)dolore.{0,20}glute|zona\s+glutea", "dolore gluteo"),
            (r"(?i)rizoartros|pollice", "rizoartrosi/pollice"),
            (r"(?i)alluce\s+valgo|hallux", "alluce valgo"),
        ]
        for pat, lab in candidati_s:
            if re.search(pat, descr):
                _add(lab, fonte="descrizione_s")

    ass = soap.get("assessment") if isinstance(soap, dict) else {}
    if isinstance(ass, dict):
        for p in ass.get("problemi_clinici") or []:
            if not isinstance(p, dict):
                continue
            desc = str(p.get("descrizione") or "").strip()
            if len(desc) > 56 or re.match(r"(?i)^(?:il|la)\s+paziente\b", desc):
                continue
            _add(desc, fonte="assessment")
    return out


def _finestra_tecnica(trascrizione: str, tecnica_rx: str, *, radius: int = 550) -> str:
    t = trascrizione or ""
    if not t.strip():
        return ""
    m = re.search(tecnica_rx, t, flags=re.I)
    if not m:
        return ""
    a = max(0, m.start() - radius)
    b = min(len(t), m.end() + radius)
    return t[a:b]


def _tecnica_da_voce(voce: str) -> Optional[str]:
    m = _RX_TECNICA.search(voce or "")
    return m.group(1) if m else None


def _finestra_ha_distretto_esplicito(finestra: str) -> bool:
    return bool(_RX_DISTRETTO_ESPLICITO.search(finestra or ""))


def _target_ancorato_in_finestra(target: Dict[str, Any], finestra: str) -> bool:
    """True solo se almeno un token clinico del target compare nel grezzo locale."""
    fin = (finestra or "").lower()
    if not fin.strip():
        return False
    lab = str(target.get("label") or "").lower()
    keys = [
        w
        for w in re.findall(r"[a-zàèéìòù]{4,}", lab)
        if w
        not in {
            "dolore",
            "sinistra",
            "destro",
            "destra",
            "sinistro",
            "zona",
            "regione",
            "tipo",
        }
    ]
    if any(k in fin for k in keys):
        return True
    regs_t = set(target.get("regioni") or set())
    regs_f = _regs(finestra)
    return bool(regs_t and regs_f and (regs_t & regs_f) and _finestra_ha_distretto_esplicito(finestra))


def _score_target(
    target: Dict[str, Any],
    *,
    base: str,
    finestra: str,
) -> int:
    """Punteggio solo con evidenza esplicita (niente bonus deixis→piede)."""
    if finestra and not _target_ancorato_in_finestra(target, finestra):
        return 0
    if not finestra and not (_regs(base) & set(target.get("regioni") or set())):
        return 0

    regs_t: Set[str] = set(target.get("regioni") or set())
    regs_b = _regs(base)
    regs_f = _regs(finestra)
    score = 0
    if regs_b and regs_t and (regs_b & regs_t):
        score += 6
    if regs_f and regs_t and (regs_f & regs_t) and _finestra_ha_distretto_esplicito(finestra):
        score += 5

    lab = str(target.get("label") or "").lower()
    keys = [
        w
        for w in re.findall(r"[a-zàèéìòù]{4,}", lab)
        if w not in {"dolore", "sinistra", "destro", "destra", "sinistro", "zona", "regione"}
    ]
    hit = sum(1 for k in keys if k in (finestra or "").lower())
    score += min(4, hit * 2)

    fonte = str(target.get("fonte") or "")
    score += {"fattori_s": 1, "descrizione_s": 1, "assessment": 0}.get(fonte, 0)

    if regs_t & {"atm_trigemino", "masticazione"} and not (regs_b & regs_t):
        if not re.search(r"(?i)trigemin|atm|mandibol", base):
            score -= 4
    return score


def _scegli_motivo(
    base: str,
    *,
    trascrizione: str,
    targets: Sequence[Dict[str, Any]],
) -> Optional[str]:
    tech = _tecnica_da_voce(base)
    finestra = ""
    if tech and (trascrizione or "").strip():
        rx = re.escape(tech).replace(r"\ ", r"\s+")
        finestra = _finestra_tecnica(trascrizione, rx)

    regs_base = _regs(base)

    # Senza grezzo: solo se la tecnica ha già un distretto esplicito
    if not finestra:
        if not regs_base:
            return None
        ranked_local: List[Tuple[int, str]] = []
        for t in targets:
            sc = _score_target(t, base=base, finestra="")
            if sc >= 6:
                ranked_local.append((sc, str(t["label"])))
        if not ranked_local:
            # Distretto nella voce, senza target: non inventare sintomo — solo distretto
            lab = next(iter(sorted(regs_base)))
            return _LABEL_IT.get(lab, lab)
        ranked_local.sort(key=lambda x: (-x[0], len(x[1])))
        return ranked_local[0][1]

    # Grezzo presente ma solo deixis/osso senza nome distretto → dubbio → niente motivo
    if not _finestra_ha_distretto_esplicito(finestra) and not regs_base:
        return None

    ranked: List[Tuple[int, str]] = []
    for t in targets:
        sc = _score_target(t, base=base, finestra=finestra)
        if sc > 0:
            ranked.append((sc, str(t["label"])))
    if not ranked:
        if regs_base and _finestra_ha_distretto_esplicito(finestra):
            lab = next(iter(sorted(regs_base)))
            return _LABEL_IT.get(lab, lab)
        return None

    ranked.sort(key=lambda x: (-x[0], len(x[1])))
    best_sc, best_lab = ranked[0]
    second = ranked[1][0] if len(ranked) > 1 else 0
    # soglia alta: condizioni dubbie → None
    if best_sc < 7:
        return None
    if second and best_sc - second < 3:
        return None
    return best_lab


def _motivo_gia_nella_voce(voce: str) -> Optional[str]:
    """Accetta un (per …) già presente solo se coerente col distretto della tecnica."""
    raw = str(voce or "").strip()
    m_s = _RX_TAG_PER_S.search(raw)
    m_l = _RX_TAG_PER_LUNGO.search(raw)
    m = m_s or m_l
    if not m:
        return None
    base = _strip_motivo(raw[: m.start()])
    motivo = re.sub(r"\s+", " ", m.group(1) or "").strip()
    motivo = _RX_PROBLEMA_N.sub("", motivo).strip(" .;,—–-")
    if m_l and not m_s:
        reg_b = _regs(base)
        reg_m = _regs(motivo)
        if reg_b and reg_m and (reg_b & reg_m):
            return motivo
        return None
    if len(base) < 8 or len(motivo) < 4:
        return None
    reg_b = _regs(base)
    reg_m = _regs(motivo)
    if reg_b and reg_m and (reg_b & reg_m):
        return motivo
    wb = {w for w in re.findall(r"[a-zàèéìòù]{5,}", base.lower())}
    wm = {w for w in re.findall(r"[a-zàèéìòù]{5,}", motivo.lower())}
    stop = {"dolore", "tensione", "sinistra", "seduta", "indicato", "indicata", "trattamento"}
    if (wb - stop) & (wm - stop):
        return motivo
    # Tecnica nuda + motivo inventato → rifiuta
    return None


def formatta_intervento_con_motivo(
    intervento: str,
    *,
    trascrizione: str = "",
    targets: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    voce = str(intervento or "").strip()
    if not voce:
        return ""
    gia = _motivo_gia_nella_voce(voce)
    base = _strip_motivo(voce)
    if not base:
        return ""
    if gia:
        return _format_voce(base, gia)
    motivo = _scegli_motivo(
        base, trascrizione=trascrizione or "", targets=list(targets or [])
    )
    return _format_voce(base, motivo)


def _tx_da_contesto(soap: Dict[str, Any], trascrizione: str = "") -> str:
    tx = (trascrizione or "").strip()
    if tx:
        return tx
    if not isinstance(soap, dict):
        return ""
    tx = str(soap.get("_trascrizione_riferimento") or "").strip()
    if tx:
        return tx
    plan = soap.get("plan")
    if isinstance(plan, dict):
        return str(plan.get("_trascrizione_riferimento") or "").strip()
    return ""


def arricchisci_interventi_motivo_esplicito(
    soap: Dict[str, Any],
    *,
    trascrizione: str = "",
) -> Dict[str, Any]:
    """
    ``tecnica (per …)`` solo con nesso chiaro; se dubbio → sola tecnica.
    """
    if not isinstance(soap, dict):
        return soap or {}
    plan = soap.get("plan")
    if not isinstance(plan, dict):
        return soap

    raw = plan.get("interventi_in_seduta")
    if not isinstance(raw, list) or not raw:
        raw = plan.get("raccomandazioni_immediate")
    if not isinstance(raw, list) or not raw:
        return soap

    tx = _tx_da_contesto(soap, trascrizione)
    targets = _targets_da_soap(soap)
    nuovi: List[str] = []
    for item in raw:
        fmt = formatta_intervento_con_motivo(
            str(item or ""), trascrizione=tx, targets=targets
        )
        if fmt:
            nuovi.append(fmt)

    if nuovi:
        plan["interventi_in_seduta"] = nuovi
        plan["raccomandazioni_immediate"] = list(nuovi)
    plan.pop("interventi_in_seduta_dettaglio", None)
    soap.pop("_plan_interventi_con_problema", None)
    soap["plan"] = plan
    soap["_plan_interventi_motivo_esplicito"] = True
    return soap


def ripulisci_interventi_problema_speculativo(soap: Dict[str, Any]) -> Dict[str, Any]:
    return arricchisci_interventi_motivo_esplicito(soap, trascrizione="")


def allinea_interventi_in_seduta_a_problemi(
    soap: Dict[str, Any],
    *,
    force: bool = False,
    trascrizione: str = "",
) -> Dict[str, Any]:
    _ = force
    return arricchisci_interventi_motivo_esplicito(soap, trascrizione=trascrizione)


def formatta_intervento_senza_problema_speculativo(intervento: str) -> str:
    return formatta_intervento_con_motivo(intervento)


def formatta_intervento_con_problema(
    intervento: str,
    problema: Optional[Dict[str, Any]] = None,
) -> str:
    _ = problema
    return formatta_intervento_con_motivo(intervento)
