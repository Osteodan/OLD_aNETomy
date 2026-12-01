# -*- coding: utf-8 -*-
"""
S — Sintomi riferiti da Contesto clinico (A).

Il Contesto clinico (``assessment.valutazione_interpretativa.sintesi_blocchi``)
spesso conserva la narrativa paziente completa (composta prima del sync Step 1).
Dopo lo sync, ``descrizione_sintomi`` può essere più povera o invertita: in quel
caso S riprende la **prosa paziente** del Contesto (senza O / reperti), soprattutto
se il motivo primario (es. piriforme/sciatica) è in A e assente in S.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_TITOLO_CONTESTO = "contesto clinico"

_RX_CUT_O = re.compile(
    r"(?is)\s*(?:"
    r"all['\u2019]?\s*esame\s+obiettivo|"
    r"tra\s+i\s+reperti\s+pi[uù]\s+rilevanti|"
    r"in\s+cartella\s+sono\s+documentat\w*|"
    r"(?:sono\s+stati\s+rilevati|è\s+stato\s+rilevato)\s+\d+\s+trigger|"
    r"all['\u2019]?\s*esame\s+obiettivo\s+manuale|"
    # Leak A / rete (non è voce paziente)
    r"in\s+sintesi\s+interpretativa\s*:|"
    r"rete\s+somatica\s+con\s+\d+\s+nodi|"
    r"tc\s*[≥>=]\s*1\b"
    r")"
)

_RX_LEAD_VOCE = re.compile(
    r"(?i)^(?:il\s+|la\s+)?(?:paziente\s+)?"
    r"(?:riferisce|descrive|segnala|nota|presenta|lamenta)\s+"
    r"(?:anche\s+|inoltre\s+|comunque\s+)?"
)

_RX_CONTESTO_TEMPLATE_A = re.compile(
    r"(?i)(?:"
    r"quadro\s+attuale\s+riguarda|"
    r"in\s+sintesi\s+interpretativa|"
    r"rete\s+somatica|"
    r"tc\s*[≥>=]\s*1|"
    r"pattern\s+di\s+rigidit|"
    r"modulo\s+costo[\s\-]?toraco|"
    r"sintomi\s+suggestivi\s+di"
    r")"
)


def _contesto_e_template_assessment(testo: str) -> bool:
    """True se il Contesto è sintesi A ricomposta, non narrativa paziente."""
    s = str(testo or "").strip()
    if not s:
        return True
    if _RX_CONTESTO_TEMPLATE_A.search(s):
        # Template puro (apre col quadro A) o mix con leak A dominante
        if re.match(r"(?i)^(?:riferisce\s+)?(?:il\s+)?quadro\s+attuale\b", s):
            return True
        if re.search(r"(?i)in\s+sintesi\s+interpretativa|rete\s+somatica|tc\s*[≥>=]\s*1", s):
            return True
    return False


def leggi_testo_contesto_clinico(soap: Optional[Dict[str, Any]]) -> str:
    """Testo del blocco «Contesto clinico», se presente."""
    if not isinstance(soap, dict):
        return ""
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    vi = (
        ass.get("valutazione_interpretativa")
        if isinstance(ass.get("valutazione_interpretativa"), dict)
        else {}
    )
    for b in vi.get("sintesi_blocchi") or []:
        if not isinstance(b, dict):
            continue
        if str(b.get("titolo") or "").strip().lower() == _TITOLO_CONTESTO:
            return str(b.get("testo") or "").strip()
    # Fallback: prima metà di sintesi_interpretativa (prima di Lettura / doppio a capo)
    sintesi = str(vi.get("sintesi_interpretativa") or "").strip()
    if not sintesi:
        return ""
    parts = re.split(r"\n\s*\n", sintesi, maxsplit=1)
    return (parts[0] or "").strip()


def parte_paziente_da_contesto(testo: str) -> str:
    """Taglia O / reperti / coda A: resta solo la narrativa paziente."""
    s = str(testo or "").strip()
    if not s:
        return ""
    m = _RX_CUT_O.search(s)
    if m:
        s = s[: m.start()].strip()
    return s.strip(" .;,\n")


def _voci_da_prosa_paziente(prosa: str) -> List[str]:
    s = str(prosa or "").strip()
    if not s:
        return []
    voci: List[str] = []
    try:
        from core.sintomi_s_elenco import prosa_sintomi_a_voci

        voci = prosa_sintomi_a_voci(s) or []
    except Exception:
        voci = []
    if not voci:
        for pezzo in re.split(r"(?<=[.!?])\s+", s):
            t = pezzo.strip()
            if len(t) >= 12:
                voci.append(t)
    out: List[str] = []
    for raw in voci:
        t = _RX_LEAD_VOCE.sub("", str(raw or "").strip()).strip()
        t = re.sub(r"(?i)^(anche|inoltre|comunque)\s+", "", t).strip()
        if not t or len(t) < 12:
            continue
        if t[0].islower():
            t = t[0].upper() + t[1:]
        out.append(t.rstrip(" .;"))
    return out


def descrizione_sintomi_da_contesto_clinico(
    soap: Optional[Dict[str, Any]],
) -> str:
    """Prosa clinica paziente dal Contesto (senza O/reperti)."""
    return descrizione_sintomi_prosa_da_contesto(soap)


_RX_CONTESTO_GARBLED = re.compile(
    r"(?i)(?:^|[\n.])\s*(?:lombare|ginocchio|piede|cervicale|spalla|anca)\s*:"
    r"|la\s+prima\s+visita\s*\(|componente\s+cervico-cranio"
    r"|\[paziente\]|sensazione\s+di\s*\.\s*$"
)


def contesto_e_garbled_per_s(testo: str) -> bool:
    """True se il testo non è narrativa paziente affidabile per S."""
    s = str(testo or "").strip()
    if len(s) < 24:
        return True
    if _contesto_e_template_assessment(s):
        return True
    if _RX_CONTESTO_GARBLED.search(s):
        return True
    return False


def descrizione_sintomi_prosa_da_contesto(
    soap: Optional[Dict[str, Any]],
) -> str:
    """
    Parte paziente del Contesto clinico come prosa S (registro referto).

    Taglia O/reperti; normalizza apertura «Riferisce…»; evita doppio «riferisce».
    Non usa Contesto ricomposto da A («quadro attuale riguarda…»).
    """
    parte = parte_paziente_da_contesto(leggi_testo_contesto_clinico(soap))
    if len(parte) < 24 or _contesto_e_template_assessment(parte):
        return ""
    s = re.sub(r"\s+", " ", parte).strip()
    # Evita doppi «riferisce» e aperture goffe («Riferisce da un periodo, riferisce…»)
    s = re.sub(
        r"(?i)\briferisce\s+da\s+un\s+periodo\s*,\s*riferisce\b",
        "Riferisce da un periodo",
        s,
    )
    s = re.sub(r"(?i)\briferisce\s+,?\s*riferisce\b", "Riferisce", s)
    s = re.sub(r"(?i),\s*riferisce\s+", ", ", s)
    # Formulazioni vaghe Contesto → formulazione clinica più netta
    s = re.sub(
        r"(?i)sintomatologia\s+a\s+sinistra\s+che\s+si\s+manifesta\s+con\s+una\s+"
        r"sensazione\s+di\s+tiraggio\s+nella\s+zona\s+della\s+sciatica\s+o\s+"
        r"sindrome\s+del\s+piriforme",
        "sintomatologia a sinistra tipo sciatica/sindrome del piriforme "
        "con sensazione di tiraggio",
        s,
    )
    s = re.sub(
        r"(?i)sintomatologia\s+a\s+sinistra\s+che\s+si\s+manifesta\s+come\s+una\s+"
        r"sorta\s+di\s+sciatica\s+o\s+sindrome\s+del\s+piriforme",
        "sintomatologia a sinistra tipo sciatica/sindrome del piriforme",
        s,
    )
    # Non anteporre «Riferisce» a template A residui
    if re.match(r"(?i)^(?:il\s+)?quadro\s+attuale\b", s):
        return ""
    if s and not re.match(r"(?i)^(?:il\s+paziente\s+)?riferisce\b", s):
        if s[0].islower():
            s = s[0].upper() + s[1:]
        if not re.match(r"(?i)^(?:il\s+paziente\b|rispetto\b)", s):
            s = f"Riferisce {s[0].lower()}{s[1:]}" if len(s) > 1 else f"Riferisce {s}"
    if s and not s.endswith((".", "!", "?")):
        s += "."
    try:
        from core.soap_s_organizzazione import raffina_prosa_sintomi_referto

        s = raffina_prosa_sintomi_referto(s) or s
    except Exception:
        pass
    return s.strip()


def _contesto_ha_motivo_assente_in_s(soap: Optional[Dict[str, Any]]) -> bool:
    """True se Contesto ha segnali di motivo primario assenti in S (es. piriforme/sciatica)."""
    if not isinstance(soap, dict):
        return False
    parte = parte_paziente_da_contesto(leggi_testo_contesto_clinico(soap))
    if _contesto_e_template_assessment(parte):
        return False
    parte_l = parte.lower()
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    s_txt = str(sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or "").lower()
    if len(parte) < 40:
        return False
    markers = (
        "piriforme",
        "sciatic",
        "yoga",
        "clavicol",
        "coccig",
    )
    for m in markers:
        if m in parte_l and m not in s_txt:
            return True
    return False


def _ricchezza_testo(text: str) -> int:
    s = str(text or "").strip()
    if not s:
        return 0
    if _contesto_e_template_assessment(s):
        return max(0, len(s) // 4)  # penalizza template A
    n_frasi = len([x for x in re.split(r"[.!?\n]+", s) if len(x.strip()) > 15])
    pen = 80 if re.match(r"(?i)^riferisce\s+anche\b", s) else 0
    return len(s) + 40 * n_frasi - pen


def contesto_paziente_piu_ricco_di_s(soap: Optional[Dict[str, Any]]) -> bool:
    """True se la parte paziente del Contesto è più informativa di descrizione_sintomi."""
    if not isinstance(soap, dict):
        return False
    parte = parte_paziente_da_contesto(leggi_testo_contesto_clinico(soap))
    if not parte or re.match(r"(?i)^riferisce\s+anche\b", parte):
        return False
    if _contesto_e_template_assessment(parte):
        return False
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    s_txt = str(sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or "")
    return _ricchezza_testo(parte) > _ricchezza_testo(s_txt) + 60


def allinea_descrizione_sintomi_da_contesto(
    soap: Dict[str, Any],
    *,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Legacy: se Contesto paziente è più ricco di S, copia Contesto → descrizione_sintomi.

    Con ``SOAP_S_CANONE`` (default) questa allineazione è **disattivata**: S resta
    canone LLM; Contesto/A si costruiscono da S+O, non il contrario.
    Riattiva solo con ``ANETOMY_SOAP_S_DA_CONTESTO=1`` o ``force=True``.
    """
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            return soap
    except Exception:
        pass
    if not force:
        try:
            from core.config import Config

            if not getattr(Config, "SOAP_S_DA_CONTESTO_ENABLED", False):
                return soap
        except Exception:
            # Fail-safe: preferisci non riscrivere S
            return soap
    if soap.get("_soap_lock_operatore_sintomi") or soap.get("_operator_lock_sintomi"):
        return soap
    sub = soap.get("subjective")
    motivo_gap = _contesto_ha_motivo_assente_in_s(soap)
    # ``sintomi_riferiti_operatore`` è un flag booleano di pipeline, non testo.
    # Rispettalo per mere arricchimenti; bypass se il motivo primario è in A e non in S.
    op_lock = bool(isinstance(sub, dict) and sub.get("sintomi_riferiti_operatore"))
    if op_lock and not force and not motivo_gap:
        return soap
    if not force and not contesto_paziente_piu_ricco_di_s(soap) and not motivo_gap:
        return soap
    prosa = descrizione_sintomi_prosa_da_contesto(soap)
    if len(prosa) < 40 or _contesto_e_template_assessment(prosa) or contesto_e_garbled_per_s(prosa):
        return soap
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    sub["descrizione_sintomi"] = prosa
    soap["_s_da_contesto_clinico"] = True
    return soap


def _blocco_contesto(blocchi: Any) -> Optional[Dict[str, str]]:
    for b in blocchi or []:
        if not isinstance(b, dict):
            continue
        if str(b.get("titolo") or "").strip().lower() == _TITOLO_CONTESTO:
            return b
    return None


def _parte_o_da_contesto(testo: str) -> str:
    s = str(testo or "").strip()
    if not s:
        return ""
    m = _RX_CUT_O.search(s)
    if not m:
        return ""
    return s[m.start() :].strip()


def preserva_contesto_se_piu_ricco(
    prev_vi: Optional[Dict[str, Any]],
    nuovi_blocchi: Optional[List[Dict[str, str]]],
    nuova_sintesi: str = "",
) -> Tuple[List[Dict[str, str]], str]:
    """
    Se il Contesto già in assessment (es. Gemini) è più ricco del ricomposto da S,
    conserva la parte paziente precedente e aggiorna solo l'O dal nuovo Contesto.
    """
    nuovi = [dict(b) for b in (nuovi_blocchi or []) if isinstance(b, dict)]
    prev = prev_vi if isinstance(prev_vi, dict) else {}
    old_b = _blocco_contesto(prev.get("sintesi_blocchi"))
    if not old_b:
        # Fallback: prima metà sintesi_interpretativa precedente
        old_txt = str(prev.get("sintesi_interpretativa") or "").strip()
        if old_txt:
            old_txt = re.split(r"\n\s*\n", old_txt, maxsplit=1)[0].strip()
            old_b = {"titolo": "Contesto clinico", "testo": old_txt}
    if not old_b:
        text = nuova_sintesi or "\n\n".join(
            str(b.get("testo") or "").strip() for b in nuovi if str(b.get("testo") or "").strip()
        )
        return nuovi, text

    old_full = str(old_b.get("testo") or "").strip()
    old_paz = parte_paziente_da_contesto(old_full)
    new_b = _blocco_contesto(nuovi)
    new_full = str((new_b or {}).get("testo") or "").strip()
    new_paz = parte_paziente_da_contesto(new_full)

    if _ricchezza_testo(old_paz) <= _ricchezza_testo(new_paz) + 40:
        # Non sostituire un Contesto paziente ricco con un template A ricomposto.
        if not (
            _contesto_e_template_assessment(new_paz)
            and old_paz
            and not _contesto_e_template_assessment(old_paz)
        ):
            text = nuova_sintesi or "\n\n".join(
                str(b.get("testo") or "").strip() for b in nuovi if str(b.get("testo") or "").strip()
            )
            return nuovi, text

    # Conserva paziente Gemini; aggiorna O dal Contesto ricomposto (esame attuale)
    o_new = _parte_o_da_contesto(new_full)
    merged = old_paz.rstrip(".")
    if o_new:
        merged = f"{merged}. {o_new.lstrip()}" if merged else o_new
    else:
        o_old = _parte_o_da_contesto(old_full)
        if o_old:
            merged = f"{merged}. {o_old.lstrip()}" if merged else o_old
        elif merged and not merged.endswith((".", "!", "?")):
            merged += "."

    out_blocchi: List[Dict[str, str]] = []
    contesto_messo = False
    for b in nuovi:
        titolo = str(b.get("titolo") or "").strip()
        if titolo.lower() == _TITOLO_CONTESTO:
            out_blocchi.append({"titolo": "Contesto clinico", "testo": merged})
            contesto_messo = True
        else:
            out_blocchi.append(b)
    if not contesto_messo:
        out_blocchi.insert(0, {"titolo": "Contesto clinico", "testo": merged})

    text = "\n\n".join(
        str(b.get("testo") or "").strip() for b in out_blocchi if str(b.get("testo") or "").strip()
    )
    return out_blocchi, text


# Alias retrocompatibile (evitare nome ``testo_*``: pytest lo raccoglie come test)
testo_contesto_clinico = leggi_testo_contesto_clinico