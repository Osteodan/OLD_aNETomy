# -*- coding: utf-8 -*-
"""Policy centrale di runtime per routing analisi.

Default produzione: Step 1-first (`ANETOMY_LEGACY_DIRECT_SOAP=0`).
Con `ANETOMY_LEGACY_DIRECT_SOAP=1` la pipeline veloce grezzo→SOAP (una chiamata)
è attiva solo senza grezzo utilizzabile, oppure con override esplicito
``ANETOMY_LEGACY_DIRECT_FORCE=1``.
"""

from __future__ import annotations

# Soglia allineata a readiness / audit corpus (~500 char di dialogo usabile).
_MIN_GREZZO_CHARS_STEP1 = 500


def legacy_direct_runtime_enabled() -> bool:
    """True se il flag env legacy direct è attivo."""
    try:
        from core.config import Config

        return bool(getattr(Config, "LEGACY_DIRECT_SOAP_ENABLED", False))
    except Exception:
        return False


def legacy_direct_force_skip_step1() -> bool:
    """Override esplicito: salta Step 1 anche con grezzo (debug/benchmark)."""
    try:
        from core.config import Config

        return bool(getattr(Config, "LEGACY_DIRECT_FORCE_SKIP_STEP1", False))
    except Exception:
        return False


def grezzo_usabile_per_step1(testo_proc: str = "") -> bool:
    """True se il testo anonimizzato è abbastanza lungo da giustificare Step 1."""
    return len((testo_proc or "").strip()) >= _MIN_GREZZO_CHARS_STEP1


def legacy_direct_skips_step1(*, testo_proc: str = "") -> bool:
    """
    True solo se la pipeline deve bypassare Step 1 (legacy_direct).

    Con grezzo utilizzabile Step 1 resta obbligatorio, anche se
    ``ANETOMY_LEGACY_DIRECT_SOAP=1``, salvo ``ANETOMY_LEGACY_DIRECT_FORCE=1``.
    """
    if not legacy_direct_runtime_enabled():
        return False
    if legacy_direct_force_skip_step1():
        return True
    if grezzo_usabile_per_step1(testo_proc):
        return False
    return True


def step1_canonical_runtime_enabled() -> bool:
    """True se il runtime Step 1-first è attivo (flag legacy direct disattivo)."""
    try:
        from core.config import Config

        step1_enabled = bool(getattr(Config, "STEP1_CLINICAL_EXTRACT_ENABLED", True))
    except Exception:
        step1_enabled = True
    return step1_enabled and not legacy_direct_runtime_enabled()


def soap_unified_extract_runtime_enabled() -> bool:
    """True se il ramo sperimentale unified extract è attivo nel runtime canonico."""
    if not step1_canonical_runtime_enabled():
        return False
    try:
        from core.soap_unified_extract import soap_unified_extract_enabled

        return soap_unified_extract_enabled()
    except Exception:
        return False


def should_use_step1_soap_body(*, step1_applied: bool, use_step1_soap: bool) -> bool:
    """Abilita il corpo SOAP da Step 1 quando Step 1 è stato applicato.

    Con ``ANETOMY_SOAP_BROWSER_PATH=1`` (default) restituisce sempre False:
    Gemini costruisce SOAP dal grezzo, non dal compresso Step1-codifica.
    """
    try:
        from core.soap_browser_path import soap_browser_path_enabled

        if soap_browser_path_enabled():
            return False
    except Exception:
        pass
    # Anche con flag legacy ON: se Step 1 è girato (grezzo obbligatorio), usalo.
    return bool(step1_applied and use_step1_soap)
