# -*- coding: utf-8 -*-
"""
Sintassi espositiva italiana per la prosa SOAP.

Uno strato unico (oltre l'ortografia) che normalizza **ogni tipo di frase**
riportata in S/O/A/P, tenendo conto del **tipo di seduta**:

  - inquadramento → motivo di consulto ammissibile (vero primo accesso)
  - riattivazione_da_manutenzione / nuova_valutazione → nuovo motivo con storia,
    **senza** cornice da prima visita
  - follow_up_stesso_motivo / manutenzione_preventiva → andamento, non «motivo» ripetuto

Regole generali (indipendenti dal tipo):
  - un solo verbo attributivo (niente stack «riferisce descrive…»)
  - ordine naturale: cornice → verbo → contenuto
  - niente meta «paziente riferisce» residua
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Dict, Optional, Union

try:
    from core.seduta_percorso_clinico import TipoSedutaPercorso
except Exception:  # pragma: no cover
    class TipoSedutaPercorso(str, Enum):  # type: ignore[no-redef]
        INQUADRAMENTO = "inquadramento"
        FOLLOW_UP_STESSO_MOTIVO = "follow_up_stesso_motivo"
        MANUTENZIONE_PREVENTIVA = "manutenzione_preventiva"
        RIATTIVAZIONE_DA_MANUTENZIONE = "riattivazione_da_manutenzione"
        NUOVA_VALUTAZIONE = "nuova_valutazione"


class TipoFraseSoap(str, Enum):
    VOCE_PAZIENTE = "voce_paziente"
    MOTIVO_CONSULTO = "motivo_consulto"
    ANDAMENTO_FOLLOWUP = "andamento_followup"
    REPERTI_O = "reperti_o"
    FILONE_A = "filone_a"
    PIANO_P = "piano_p"
    GENERICA = "generica"


# Contesti in cui il «motivo di consulto» è la cornice corretta in apertura S (solo primo accesso)
_CONTESTI_MOTIVO_APERTURA = frozenset(
    {
        TipoSedutaPercorso.INQUADRAMENTO,
        "inquadramento",
        "primo",
        "prima_visita",
        "nuovo",
    }
)

# Riapertura piano: paziente già noto — nuovo motivo senza cornice da prima visita
_CONTESTI_RIAPERTURA_PIANO = frozenset(
    {
        TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE,
        TipoSedutaPercorso.NUOVA_VALUTAZIONE,
        "riattivazione_da_manutenzione",
        "nuova_valutazione",
    }
)

# Contesti in cui prevale l'andamento (follow-up / manutenzione)
_CONTESTI_FOLLOWUP = frozenset(
    {
        TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO,
        TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA,
        "follow_up_stesso_motivo",
        "manutenzione_preventiva",
        "evolutiva",
        "follow_up",
        "followup",
    }
)


def _as_contesto(raw: Any) -> Optional[str]:
    if raw is None:
        return None
    if isinstance(raw, TipoSedutaPercorso):
        return raw.value
    s = str(raw or "").strip().lower()
    return s or None


def risolvi_contesto_seduta(
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    soap: Optional[Dict[str, Any]] = None,
    modalita: Optional[str] = None,
    contesto: Optional[Union[str, TipoSedutaPercorso]] = None,
) -> str:
    """
    Risolve il tipo di seduta per le regole di sintassi.

    Priorità: argomento esplicito → step1 ``_tipo_seduta_percorso`` →
    ``_step1_modalita`` → soap meta → default ``inquadramento``.
    """
    if contesto is not None:
        c = _as_contesto(contesto)
        if c:
            return c
    if isinstance(step1_parsed, dict):
        explicit = step1_parsed.get("_tipo_seduta_percorso")
        if explicit:
            return _as_contesto(explicit) or "inquadramento"
        mod = str(step1_parsed.get("_step1_modalita") or modalita or "").strip().lower()
        if mod in ("evolutiva", "follow_up", "followup"):
            return TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value
        if mod in ("primo", "prima", "inquadramento", ""):
            # Se c'è storia precedente annotata, preferisci follow-up
            if step1_parsed.get("_ha_sedute_precedenti") or step1_parsed.get(
                "_giorni_da_seduta_precedente"
            ):
                return TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value
            return TipoSedutaPercorso.INQUADRAMENTO.value
        try:
            from core.seduta_percorso_clinico import classifica_tipo_seduta_percorso

            ha_prec = bool(
                step1_parsed.get("_ha_sedute_precedenti")
                or step1_parsed.get("_giorni_da_seduta_precedente")
                or mod == "evolutiva"
            )
            tipo = classifica_tipo_seduta_percorso(
                "",
                step1_parsed=step1_parsed,
                ha_sedute_precedenti=ha_prec,
            )
            return tipo.value
        except Exception:
            pass
    if modalita:
        m = str(modalita).strip().lower()
        if m in _CONTESTI_FOLLOWUP:
            return TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value
        if m in ("primo", "prima", "nuovo"):
            return TipoSedutaPercorso.INQUADRAMENTO.value
    if isinstance(soap, dict):
        meta = soap.get("_meta") if isinstance(soap.get("_meta"), dict) else {}
        for key in ("tipo_seduta", "modalita", "contesto_seduta"):
            v = meta.get(key) or soap.get(key)
            if v:
                return _as_contesto(v) or "inquadramento"
    return TipoSedutaPercorso.INQUADRAMENTO.value


def contesto_e_followup(contesto: Optional[Union[str, TipoSedutaPercorso]]) -> bool:
    c = _as_contesto(contesto)
    return bool(c and (c in _CONTESTI_FOLLOWUP or c in _CONTESTI_RIAPERTURA_PIANO))


def contesto_e_riapertura_piano(contesto: Optional[Union[str, TipoSedutaPercorso]]) -> bool:
    c = _as_contesto(contesto)
    return bool(c and c in _CONTESTI_RIAPERTURA_PIANO)


def contesto_ammmette_motivo_apertura(
    contesto: Optional[Union[str, TipoSedutaPercorso]],
) -> bool:
    c = _as_contesto(contesto)
    if not c:
        return True
    if c in _CONTESTI_FOLLOWUP:
        return False
    return c in _CONTESTI_MOTIVO_APERTURA or c not in _CONTESTI_FOLLOWUP


def inferisci_tipo_frase(
    *,
    sezione: str,
    campo: str,
    testo: str,
    contesto: Optional[Union[str, TipoSedutaPercorso]] = None,
) -> TipoFraseSoap:
    """Classifica il tipo di frase dal campo SOAP + indizi nel testo + contesto seduta."""
    sec = str(sezione or "").strip().upper()[:1] or "S"
    campo_l = str(campo or "").strip().lower()
    t = str(testo or "").strip()
    low = t.lower()

    if sec == "P" or "piano" in campo_l or campo_l in ("plan", "raccomandazioni"):
        return TipoFraseSoap.PIANO_P
    if sec == "O" or campo_l in (
        "osservazioni_esame",
        "segni_clinici",
        "limitazioni_funzionali",
        "disfunzioni_somatiche",
    ):
        return TipoFraseSoap.REPERTI_O
    if sec == "A" or "filone" in campo_l or campo_l in (
        "problemi_clinici",
        "valutazione_interpretativa",
        "focus_seduta",
    ):
        if "motivo" in campo_l or "focus" in campo_l:
            if contesto_e_followup(contesto) or re.search(
                r"(?i)\b(?:rispetto\s+alle\s+sedute|migliorat|diminuit|scompars)\b",
                low,
            ):
                return TipoFraseSoap.ANDAMENTO_FOLLOWUP
            return TipoFraseSoap.MOTIVO_CONSULTO
        return TipoFraseSoap.FILONE_A

    # S / voce paziente
    if contesto_e_followup(contesto) and re.search(
        r"(?i)\b(?:rispetto\s+(?:alla|alle)\s+sedut\w*|migliorat\w*|diminuit\w*|scompars\w*|"
        r"in\s+miglioramento|vas\s+quasi|follow-?up)\b",
        low,
    ):
        return TipoFraseSoap.ANDAMENTO_FOLLOWUP
    if "motivo" in campo_l or re.search(
        r"(?i)(?:come\s+)?motivo\s+di\s+consulto", low
    ):
        if contesto_e_followup(contesto) and not contesto_ammmette_motivo_apertura(
            contesto
        ):
            # In follow-up il «motivo» stampigliato su andamento → tratta come andamento
            try:
                from core.assessment_motivo_seduta import e_prosa_prevalentemente_followup

                if e_prosa_prevalentemente_followup(t):
                    return TipoFraseSoap.ANDAMENTO_FOLLOWUP
            except Exception:
                pass
        return TipoFraseSoap.MOTIVO_CONSULTO
    if campo_l in ("descrizione_sintomi", "sintomi_riferiti", "subjective"):
        return TipoFraseSoap.VOCE_PAZIENTE
    return TipoFraseSoap.GENERICA


def _regole_comuni(text: str, *, applica_depura_s: bool = False) -> str:
    """Regole sintattiche valide per ogni tipo di frase."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    if applica_depura_s:
        try:
            from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

            if re.search(
                r"(?i)\b(?:riferisce|descrive|motivo\s+di\s+consulto|paziente\s+riferisce)\b",
                t,
            ):
                t = depura_meta_incipit_sintomi(t) or t
        except Exception:
            pass
        try:
            from core.assessment_motivo_seduta import risistema_esposizione_motivo_consulto

            t = risistema_esposizione_motivo_consulto(t)
        except Exception:
            pass
    t = re.sub(r"(?i)\b(?:il\s+|la\s+)?paziente\s+riferisce\s+", "", t)
    t = re.sub(
        r"(?i)\briferisce\s+(?:descrive|lamenta|segnala|presenta|denuncia|accusa)\s+",
        "riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)(come\s+motivo\s+di\s+consulto)\s+"
        r"(?:descrive|lamenta|segnala|presenta|denuncia|accusa)\s+",
        r"\1 riferisce ",
        t,
    )
    try:
        from core.sintomi_riferiti_narrativa import ripara_attribuzione_e_meta_sintomi

        t = ripara_attribuzione_e_meta_sintomi(t)
    except Exception:
        pass
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _normalizza_voce_o_motivo(
    text: str,
    *,
    tipo: TipoFraseSoap,
    contesto: str,
) -> str:
    t = _regole_comuni(text, applica_depura_s=True)
    if not t:
        return ""
    follow = contesto_e_followup(contesto)
    riapertura = contesto_e_riapertura_piano(contesto)
    try:
        from core.assessment_motivo_seduta import (
            e_prosa_prevalentemente_followup,
            formatta_frase_motivo_consulto,
            normalizza_prosa_s_motivo_vs_followup,
            risistema_esposizione_motivo_consulto,
            ripulisci_abuso_motivo_consulto,
        )

        if follow or tipo == TipoFraseSoap.ANDAMENTO_FOLLOWUP:
            if riapertura:
                # Riapertura piano: nuovo motivo in voce paziente, non cornice prima visita
                t = re.sub(
                    r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+)?riferisce\s+",
                    "Riferisce ",
                    t,
                )
                t = re.sub(
                    r"(?i)^come\s+motivo\s+di\s+consulto\s+riferisce\s+",
                    "Riferisce ",
                    t,
                )
                t = re.sub(
                    r"(?i)\briferisce\s+come\s+motivo\s+di\s+consulto\s+",
                    "Riferisce ",
                    t,
                )
                return normalizza_prosa_s_motivo_vs_followup(t)
            # Follow-up / manutenzione: mai «Come motivo di consulto» su andamento
            if "motivo di consulto" in t.lower() or e_prosa_prevalentemente_followup(t):
                t = ripulisci_abuso_motivo_consulto(t) or t
            else:
                t = normalizza_prosa_s_motivo_vs_followup(t)
            return t

        # Primo / nuova valutazione: esposizione motivo se presente o se tipo lo richiede
        if tipo == TipoFraseSoap.MOTIVO_CONSULTO:
            if re.match(
                r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+riferisce|"
                r"riferisce\s+come\s+motivo\s+di\s+consulto)\b",
                t,
            ):
                t = risistema_esposizione_motivo_consulto(t)
            elif not re.match(r"(?i)^(?:rispetto\s+alle\s+sedute|novit[aà])\b", t):
                # Solo se non è già andamento
                if not e_prosa_prevalentemente_followup(t):
                    t = formatta_frase_motivo_consulto(t) or t
            return t

        t = normalizza_prosa_s_motivo_vs_followup(t)
        if not e_prosa_prevalentemente_followup(t):
            t = risistema_esposizione_motivo_consulto(t)
    except Exception:
        pass
    return t


def _normalizza_reperti_o(text: str) -> str:
    """O: niente voce paziente; se filtrata, ripulisci meta e formato distretto."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    # Se è entrata voce paziente per errore, togli stack meta
    if re.search(r"(?i)\b(?:riferisce|descrive|motivo\s+di\s+consulto)\b", t):
        t = _regole_comuni(t, applica_depura_s=False)
        t = re.sub(
            r"(?i)^\s*(?:come\s+motivo\s+di\s+consulto\s+)?(?:riferisce\s+)?",
            "",
            t,
        ).strip()
    try:
        from core.ds_da_note_esame import canonicalizza_riga_nota_esame

        # Multi-riga: canonicalizza ogni bullet
        if "\n" in t or t.lstrip().startswith("-"):
            lines = []
            for raw in re.split(r"[\n;]+", t):
                s = re.sub(r"^[•\-\*●]\s*", "", raw.strip())
                if not s:
                    continue
                lines.append(canonicalizza_riga_nota_esame(s))
            if lines:
                return "\n".join(
                    f"- {ln}" if not ln.startswith("-") else ln for ln in lines
                )
        return canonicalizza_riga_nota_esame(t)
    except Exception:
        return t


def _normalizza_filone_a(text: str) -> str:
    t = _regole_comuni(text, applica_depura_s=False)
    t = re.sub(
        r"(?i)^\s*(?:riferisce\s+)?come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?",
        "",
        t,
    ).strip()
    t = re.sub(
        r"(?i)^\s*(?:riferisce|descrive|lamenta|segnala|presenta)\s+",
        "",
        t,
    ).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _normalizza_piano_p(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    # Niente voce paziente nel piano
    t = re.sub(r"(?i)^\s*(?:il\s+|la\s+)?paziente\s+riferisce\s+", "", t)
    t = re.sub(r"(?i)^\s*riferisce\s+", "", t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def normalizza_sintassi_campo_soap(
    sezione: str,
    campo: str,
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    soap: Optional[Dict[str, Any]] = None,
    contesto: Optional[Union[str, TipoSedutaPercorso]] = None,
    modalita: Optional[str] = None,
    tipo_frase: Optional[TipoFraseSoap] = None,
) -> str:
    """
    Choke-point unico: normalizza la sintassi espositiva di un campo SOAP.

    ``sezione``: S | O | A | P (anche ``subjective`` / ``objective`` …).
    """
    raw = str(testo or "").strip()
    if not raw:
        return ""

    sec = str(sezione or "S").strip().lower()
    if sec.startswith("sub"):
        sec = "S"
    elif sec.startswith("obj") or sec == "obiettivo":
        sec = "O"
    elif sec.startswith("ass") or sec == "valutazione":
        sec = "A"
    elif sec.startswith("pla"):
        sec = "P"
    else:
        sec = sec[:1].upper() if sec else "S"

    ctx = risolvi_contesto_seduta(
        step1_parsed,
        soap=soap,
        modalita=modalita,
        contesto=contesto,
    )
    tipo = tipo_frase or inferisci_tipo_frase(
        sezione=sec, campo=campo, testo=raw, contesto=ctx
    )

    if tipo == TipoFraseSoap.REPERTI_O:
        out = _normalizza_reperti_o(raw)
    elif tipo == TipoFraseSoap.FILONE_A:
        out = _normalizza_filone_a(raw)
    elif tipo == TipoFraseSoap.PIANO_P:
        out = _normalizza_piano_p(raw)
    elif tipo in (
        TipoFraseSoap.VOCE_PAZIENTE,
        TipoFraseSoap.MOTIVO_CONSULTO,
        TipoFraseSoap.ANDAMENTO_FOLLOWUP,
    ):
        out = _normalizza_voce_o_motivo(raw, tipo=tipo, contesto=ctx)
    else:
        out = _regole_comuni(raw, applica_depura_s=False)

    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        out = normalize_clinical_italian_orthography(out)
    except Exception:
        pass
    return (out or "").strip()


def normalizza_sintassi_descrizione_sintomi(
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    contesto: Optional[Union[str, TipoSedutaPercorso]] = None,
    modalita: Optional[str] = None,
) -> str:
    """Scorciatoia per ``subjective.descrizione_sintomi``."""
    return normalizza_sintassi_campo_soap(
        "S",
        "descrizione_sintomi",
        testo,
        step1_parsed=step1_parsed,
        contesto=contesto,
        modalita=modalita,
    )
