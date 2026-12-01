# -*- coding: utf-8 -*-
"""Calm stop + operator restart for MAX_TOKENS / truncated S+O / browser_grezzo HARD FAIL.

Keeps restore-first prose path unchanged: on budget/truncation failure we stop
cleanly and invite a controlled restart — no hard_cap raise, no o_only_salvage,
no telegraphic lean auto-repair as the product response.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

# Stable reason codes stored on SOAP stub / session retry payload.
REASON_MAX_TOKENS_SO = "max_tokens_so_incomplete"
REASON_JSON_UNDECODEABLE = "json_undecodable"
REASON_BUDGET_EXHAUSTED = "budget_exhausted"
REASON_AI_ABSENT = "ai_absent_or_unparseable"
REASON_PATH_A_FAILED = "path_a_failed"

# Session key: pending params to re-run analysis after calm stop.
KEY_SOAP_TOKEN_FAIL_RETRY = "_soap_token_fail_retry"

# Primary operator-facing copy (Italian, non-alarming, no token/Gemini jargon).
MSG_TITOLO = "Analisi interrotta"
MSG_CORPO = (
    "L'analisi automatica non è riuscita a terminare in modo completo "
    "(la risposta era troppo lunga o incompleta). "
    "Il colloquio resta salvato: i tuoi dati non sono andati persi."
)
MSG_INVITO = (
    "Puoi riprendere quando vuoi: «Riprendi analisi» riesegue sullo stesso "
    "testo, senza bisogno di ricaricare il colloquio."
)
MSG_CTA_RIPRENDI = "Riprendi analisi"
MSG_CTA_RIANALIZZA = "Rianalizza"
MSG_PROGRESS = (
    "Analisi interrotta: l'analisi automatica non è terminata in modo completo. "
    "Il colloquio è salvato — puoi riprendere l'analisi."
)
MSG_ERRORI_LIST = (
    "Analisi interrotta: l'analisi automatica non è terminata in modo completo. "
    "Il colloquio è salvato. Usa Riprendi analisi per riprovare."
)
MSG_DETTAGLIO_LABEL = "Dettaglio tecnico (opzionale)"
# Smart UI query flag / SmartError.code after MAX_TOKENS stop on profilo gate.
CODE_TOKEN_FAIL_CALM = "token_fail_calm"
QUERY_RIPRENDI = "riprendi"


_TOKEN_FAIL_MARKERS = (
    "hard fail",
    "max_tokens",
    "budget esaurito",
    "budget_exhausted",
    "s+o incompleti",
    "map_so_incomplete",
    "risposta ai troncata",
    "json non decodificabile",
    "jsondecodeerror",
    "fail-fast",
    "fail_fast_max_tokens",
    "troncata e s+o",
    "output troncato",
    # Operator-facing calm copy (Smart ?error= / errori_list) — must still classify.
    "analisi interrotta",
    "analisi automatica",
    "riprendi analisi",
    "troppo lunga o incompleta",
    "non è terminata in modo completo",
    "non e terminata in modo completo",
    "path_a_failed",
    "path a",
    "soap phased",
    "phased failed",
    "niente fallback monolite",
)


def classify_token_fail_reason(
    text: Any = None,
    *,
    soap: Optional[Mapping[str, Any]] = None,
    errori: Any = None,
) -> Optional[str]:
    """
    Return a stable reason code if this looks like a token/truncation hard-fail,
    else None (generic error — do not use calm token-fail UX).
    """
    if isinstance(soap, Mapping):
        tagged = str(soap.get("_soap_hard_fail_reason") or "").strip().lower()
        if tagged in {
            REASON_MAX_TOKENS_SO,
            REASON_JSON_UNDECODEABLE,
            REASON_BUDGET_EXHAUSTED,
            REASON_AI_ABSENT,
            REASON_PATH_A_FAILED,
        }:
            if tagged == REASON_AI_ABSENT:
                # Stub default: only treat as token-fail if errori/text agree.
                pass
            elif tagged == REASON_PATH_A_FAILED:
                return REASON_PATH_A_FAILED
            else:
                return tagged
        if soap.get("_soap_analisi_fallita") or soap.get("_soap_token_fail_calm"):
            blob_soap = " ".join(
                str(x)
                for x in (
                    soap.get("_soap_hard_fail_reason"),
                    (soap.get("assessment") or {}).get("osservazioni_chiave")
                    if isinstance(soap.get("assessment"), dict)
                    else "",
                )
            ).lower()
            if any(m in blob_soap for m in _TOKEN_FAIL_MARKERS):
                return _reason_from_blob(blob_soap) or REASON_MAX_TOKENS_SO

    parts: list[str] = []
    if text is not None:
        parts.append(str(text))
    if errori is not None:
        if isinstance(errori, (list, tuple)):
            parts.extend(str(x) for x in errori)
        else:
            parts.append(str(errori))
    blob = " ".join(parts).lower()
    if not blob:
        if isinstance(soap, Mapping) and (
            soap.get("_soap_analisi_fallita") or soap.get("_soap_token_fail_calm")
        ):
            return REASON_MAX_TOKENS_SO
        return None
    if not any(m in blob for m in _TOKEN_FAIL_MARKERS):
        return None
    return _reason_from_blob(blob) or REASON_MAX_TOKENS_SO


def _reason_from_blob(blob: str) -> Optional[str]:
    b = (blob or "").lower()
    if "path_a_failed" in b or ("path a" in b and "fallit" in b):
        return REASON_PATH_A_FAILED
    if "budget" in b and ("esaurit" in b or "exhausted" in b):
        return REASON_BUDGET_EXHAUSTED
    if "json" in b and ("decodific" in b or "decode" in b or "parse" in b):
        return REASON_JSON_UNDECODEABLE
    if "s+o" in b or "incompleti" in b or "max_tokens" in b or "troncat" in b:
        return REASON_MAX_TOKENS_SO
    if "hard fail" in b or "fail-fast" in b or "fail_fast" in b:
        return REASON_MAX_TOKENS_SO
    if (
        "analisi interrotta" in b
        or "riprendi analisi" in b
        or "analisi automatica" in b
        or "troppo lunga o incompleta" in b
        or "modo completo" in b
    ):
        return REASON_MAX_TOKENS_SO
    return None


def is_token_fail_calm_case(
    text: Any = None,
    *,
    soap: Optional[Mapping[str, Any]] = None,
    errori: Any = None,
) -> bool:
    return classify_token_fail_reason(text, soap=soap, errori=errori) is not None


def calm_operator_messages(reason: Optional[str] = None) -> dict[str, str]:
    """Operator-facing strings (Italian). ``reason`` reserved for future nuance."""
    del reason  # same calm copy for all token-fail subtypes for now
    return {
        "titolo": MSG_TITOLO,
        "corpo": MSG_CORPO,
        "invito": MSG_INVITO,
        "cta_riprendi": MSG_CTA_RIPRENDI,
        "cta_rianalizza": MSG_CTA_RIANALIZZA,
        "progress": MSG_PROGRESS,
        "errori_list": MSG_ERRORI_LIST,
        "dettaglio_label": MSG_DETTAGLIO_LABEL,
    }


def format_calm_primary(reason: Optional[str] = None) -> str:
    m = calm_operator_messages(reason)
    return f"**{m['titolo']}** — {m['corpo']}"


def format_calm_progress(reason: Optional[str] = None) -> str:
    return calm_operator_messages(reason)["progress"]


def format_calm_errori_list(reason: Optional[str] = None) -> str:
    return calm_operator_messages(reason)["errori_list"]


def smart_profilo_token_fail_ui(
    *,
    error_text: Any = None,
    riprendi_flag: Any = None,
) -> Optional[dict[str, str]]:
    """
    Smart «Prima di analizzare» gate: calm banner + CTA label when this is a
    token/truncation hard-fail (``?riprendi=1`` or calm errori text).
    Returns None for generic errors (caller keeps default Conferma CTA).
    """
    flag = str(riprendi_flag or "").strip().lower()
    if flag in {"1", "true", "yes", "riprendi", CODE_TOKEN_FAIL_CALM}:
        return calm_operator_messages()
    if is_token_fail_calm_case(error_text):
        return calm_operator_messages(classify_token_fail_reason(error_text))
    return None


def build_retry_payload(
    *,
    paziente_id: Any,
    colloquio_id: Any,
    testo_per_analisi: str = "",
    modalita: str = "intelligente",
    modalita_classificazione: str = "standard",
    tipo_rilevazione_anatomica: str = "PTF,Disfunzione_Somatica,Trigger_Point",
    tipo_colloquio: Any = None,
    finalizza_kwargs: Optional[dict] = None,
    extra_clear_keys: Any = (),
    analisi_entry: str = "salva_e_analizza",
    solo_valutazione: bool = False,
    reason: str = REASON_MAX_TOKENS_SO,
    dettaglio_tecnico: str = "",
) -> dict[str, Any]:
    """Session payload so Riprendi can re-run without re-confirming profilo."""
    return {
        "paziente_id": paziente_id,
        "colloquio_id": colloquio_id,
        "testo_per_analisi": testo_per_analisi or "",
        "modalita": modalita or "intelligente",
        "modalita_classificazione": modalita_classificazione or "standard",
        "tipo_rilevazione_anatomica": (
            tipo_rilevazione_anatomica or "PTF,Disfunzione_Somatica,Trigger_Point"
        ),
        "tipo_colloquio": tipo_colloquio,
        "finalizza_kwargs": dict(finalizza_kwargs or {}),
        "extra_clear_keys": list(extra_clear_keys or ()),
        "analisi_entry": analisi_entry or "salva_e_analizza",
        "solo_valutazione": bool(solo_valutazione),
        "reason": str(reason or REASON_MAX_TOKENS_SO),
        "dettaglio_tecnico": str(dettaglio_tecnico or "")[:4000],
    }


def tag_soap_token_fail(
    soap: Any,
    *,
    reason: str = REASON_MAX_TOKENS_SO,
    dettaglio: str = "",
) -> Any:
    """Mark failure stub for calm UI; keep clinical stub fields honest."""
    if not isinstance(soap, dict):
        return soap
    out = dict(soap)
    out["_soap_analisi_fallita"] = True
    out["_soap_token_fail_calm"] = True
    out["_soap_hard_fail_reason"] = str(reason or REASON_MAX_TOKENS_SO)[:120]
    if dettaglio:
        out["_soap_hard_fail_detail"] = str(dettaglio)[:2000]
    msgs = calm_operator_messages(reason)
    ass = out.get("assessment")
    if not isinstance(ass, dict):
        ass = {}
        out["assessment"] = ass
    ass["osservazioni_chiave"] = (
        f"{msgs['titolo']}: {msgs['corpo']} {msgs['invito']}"
    )
    pla = out.get("plan")
    if not isinstance(pla, dict):
        pla = {}
        out["plan"] = pla
    pla["raccomandazioni_immediate"] = [msgs["cta_riprendi"]]
    pla["monitoraggio"] = ""
    pla["suggerimenti_terapeutici"] = []
    return out
