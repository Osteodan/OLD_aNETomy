"""
Selezione modello per analisi SOAP (UI + orchestrator).
Gemini: https://ai.google.dev/gemini-api/docs/models
Gemma (stessa API): https://ai.google.dev/gemma/docs/core/gemma_on_gemini_api
"""
from __future__ import annotations

from core.config import Config

GEMINI_MODEL_IDS: tuple[str, ...] = (
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
    "gemini-3.1-pro-preview",
)

# Marker tipici Google quando un id modello non è più servito a quella API key.
_UNAVAILABLE_MODEL_MARKERS: tuple[str, ...] = (
    "no longer available",
    "not found",
    "is not found",
    "was not found",
    "not available to new users",
    "not supported for generatecontent",
)

GEMINI_MODEL_LABELS: dict[str, str] = {
    "gemini-2.5-flash-lite": "2.5 Flash-Lite (predefinito — economia)",
    "gemini-2.5-flash": "2.5 Flash (più precisione, costo intermedio)",
    "gemma-4-26b-a4b-it": "Gemma 4 26B MoE (256K ctx, no context cache API)",
    "gemma-4-31b-it": "Gemma 4 31B (alta precisione SOAP — benchmark interno)",
    "gemini-3.1-pro-preview": "3.1 Pro preview (massima qualità ragionativa)",
}

SESSION_KEY_MODELLO = "gemini_modello_analisi"

# Legenda UI: default economia (Flash-Lite); modelli alternativi per maggiore precisione.
GEMINI_MODEL_LEGEND_MARKDOWN_IT = """
**Come orientarsi**

| Obiettivo | Modelli tipici |
|-----------|----------------|
| **Predefinito app (analisi colloquio)** | **2.5 Flash-Lite** — massima **economia** per token; adatto al volume. **Revisione** del referto consigliata (test interno: maggiore rischio di errori / artefatti). |
| **Più precisione (SOAP, lateralità, TART)** | **Gemma 4 31B** o **2.5 Flash** — nel benchmark interno Gemma 31B ha spesso dato referti più coerenti; Flash è un **compromesso** costo/robustezza. |
| **Contesti molto lunghi** | *Gemma 4* (26B / 31B) — finestra ampia (es. 256K); su questa API **non** è disponibile il context cache. |
| **Ragionamento profondo** | *3.1 Pro preview* — costo tipicamente **più alto**; utile per casi complessi; **validare** sempre in cartella. |

**Suggerimento:** se il caso è **critico** o serve **meno revisione**, passa dal menu a un modello **sopra** Flash-Lite (Flash → Gemma 31B → Pro). Listino: [prezzi API Google AI](https://ai.google.dev/pricing).
""".strip()


def render_gemini_model_legend_colloquio() -> None:
    """Blocco esplicativo per la pagina colloquio (economia vs qualità dei modelli)."""
    import streamlit as st

    st.markdown(GEMINI_MODEL_LEGEND_MARKDOWN_IT)


def gemini_model_ids_set() -> set[str]:
    return set(GEMINI_MODEL_IDS)


def is_gemini_model_unavailable_error(exc_or_msg) -> bool:
    """
    True se l'errore indica modello non disponibile (404 / NotFound /
    «no longer available to new users»), non rate-limit o timeout generici.
    """
    if exc_or_msg is None:
        return False
    text = str(exc_or_msg).strip().lower()
    if not text:
        return False
    name = ""
    code = None
    if not isinstance(exc_or_msg, str):
        name = type(exc_or_msg).__name__.lower()
        for attr in ("code", "status_code", "grpc_status_code"):
            try:
                raw = getattr(exc_or_msg, attr, None)
                if raw is None and hasattr(exc_or_msg, "args") and exc_or_msg.args:
                    # google.api_core.exceptions often stash code in args[0]
                    pass
                if raw is not None:
                    code = int(getattr(raw, "value", raw))
                    break
            except Exception:
                continue
        try:
            # google.api_core.exceptions.GoogleAPICallError
            code = code if code is not None else int(getattr(exc_or_msg, "code", None) or 0) or None
        except Exception:
            pass
    if name in ("notfound", "notfounderror") or code == 404:
        return True
    if "404" in text and (
        "model" in text
        or "models/" in text
        or any(m in text for m in _UNAVAILABLE_MODEL_MARKERS)
    ):
        return True
    return any(m in text for m in _UNAVAILABLE_MODEL_MARKERS)


def unavailable_model_fallback(model_name: str | None) -> str | None:
    """
    Modello di ripiego primario solo su unavailable/404.
    flash-lite → Config.GEMINI_MODEL_UNAVAILABLE_FALLBACK (default gemini-2.5-flash).
    Altri modelli: None (nessun auto-swap qualità).
    """
    m = (model_name or "").replace("models/", "").strip()
    if not m:
        return None
    if "lite" not in m.lower():
        return None
    fb = (getattr(Config, "GEMINI_MODEL_UNAVAILABLE_FALLBACK", "") or "").strip()
    if not fb:
        fb = "gemini-2.5-flash"
    fb = fb.replace("models/", "").strip()
    if not fb or fb.lower() == m.lower():
        # Se fallback non configurato o coincide, strip -lite via path browser.
        try:
            from core.soap_browser_path import browser_nonlite_upgrade_model

            fb = browser_nonlite_upgrade_model(m)
        except Exception:
            fb = "gemini-2.5-flash"
    if fb.lower() == m.lower():
        return None
    return fb


def unavailable_model_fallback_chain(model_name: str | None) -> list[str]:
    """
    Catena di ripiego su unavailable/404.
    1) primario AC-148: gemini-2.5-flash
    2) secondari se anche 2.5.* è «no longer available to new users»
       (default: 3.5-flash-lite, 3.5-flash, gemini-flash-latest)
    """
    out: list[str] = []
    primary = unavailable_model_fallback(model_name)
    if primary:
        out.append(primary)
    raw = (getattr(Config, "GEMINI_MODEL_UNAVAILABLE_FALLBACK_CHAIN", "") or "").strip()
    if not raw:
        raw = "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-latest"
    pref = (model_name or "").replace("models/", "").strip().lower()
    for part in raw.split(","):
        p = part.strip().replace("models/", "").strip()
        if not p:
            continue
        if p.lower() == pref:
            continue
        if p not in out:
            out.append(p)
    # Preferito già non-lite (es. 2.5-flash da probe) ma 404 «new users»:
    # comunque prova la catena secondaria 3.5.*
    if "lite" not in pref and pref:
        for part in raw.split(","):
            p = part.strip().replace("models/", "").strip()
            if p and p.lower() != pref and p not in out:
                out.append(p)
    return out


def models_to_try_on_unavailable(preferred: str | None) -> list[str]:
    """
    Ordine generate: preferito poi catena unavailable.
    Usato da section polish / Pipeline B e altri caller diretti lite.
    """
    pref = (preferred or "").replace("models/", "").strip()
    out: list[str] = []
    if pref:
        out.append(pref)
    for m in unavailable_model_fallback_chain(pref or preferred):
        if m and m not in out:
            out.append(m)
    # Se preferito è già flash (non lite), unavailable_model_fallback è None —
    # aggiungi comunque 2.5-flash se assente e preferito era lite-less dead id.
    if not out:
        out.append("gemini-2.5-flash")
    return out


def resolve_modello_preferito(explicit: str | None = None) -> str:
    """Parametro esplicito, altrimenti sessione Streamlit, altrimenti Config."""
    if explicit and explicit.strip():
        v = explicit.strip()
        if v in GEMINI_MODEL_IDS:
            return v
    try:
        import streamlit as st

        u = st.session_state.get(SESSION_KEY_MODELLO)
        if isinstance(u, str) and u in GEMINI_MODEL_IDS:
            return u
    except Exception:
        pass
    d = getattr(Config, "GEMINI_MODEL_DEFAULT", "gemini-2.5-flash-lite")
    if d in GEMINI_MODEL_IDS:
        return d
    fallback = "gemini-2.5-flash-lite"
    return fallback if fallback in GEMINI_MODEL_IDS else GEMINI_MODEL_IDS[0]


def resolve_browser_grezzo_modello(explicit: str | None = None) -> str:
    """
    Modello per path browser_grezzo (latenza).

    Ordine: argomento esplicito / sessione UI → ANETOMY_SOAP_BROWSER_MODEL
    (Config.GEMINI_MODEL_BROWSER) → GEMINI_MODEL_DEFAULT → flash-lite.
    Default prodotto: flash-lite (economia). Override qualità: env o menu UI.
    """
    if explicit and explicit.strip():
        v = explicit.strip()
        if v in GEMINI_MODEL_IDS:
            return v
    try:
        import streamlit as st

        u = st.session_state.get(SESSION_KEY_MODELLO)
        if isinstance(u, str) and u in GEMINI_MODEL_IDS:
            return u
    except Exception:
        pass
    browser = (getattr(Config, "GEMINI_MODEL_BROWSER", "") or "").strip()
    if browser in GEMINI_MODEL_IDS:
        return browser
    d = (getattr(Config, "GEMINI_MODEL_DEFAULT", "") or "").strip()
    if d in GEMINI_MODEL_IDS:
        return d
    fallback = "gemini-2.5-flash-lite"
    return fallback if fallback in GEMINI_MODEL_IDS else GEMINI_MODEL_IDS[0]


def render_gemini_model_selectbox(*, label: str = "Modello AI (analisi SOAP)", key: str = SESSION_KEY_MODELLO) -> str:
    import streamlit as st

    default = getattr(Config, "GEMINI_MODEL_DEFAULT", "gemini-2.5-flash-lite")
    if default not in GEMINI_MODEL_IDS:
        default = "gemini-2.5-flash-lite" if "gemini-2.5-flash-lite" in GEMINI_MODEL_IDS else GEMINI_MODEL_IDS[0]
    if key not in st.session_state:
        st.session_state[key] = default
    try:
        idx = GEMINI_MODEL_IDS.index(st.session_state[key])
    except ValueError:
        idx = GEMINI_MODEL_IDS.index(default)
    # Non assegnare a st.session_state[key] dopo il widget: con key= la chiave è gestita da Streamlit.
    choice = st.selectbox(
        label,
        options=list(GEMINI_MODEL_IDS),
        index=idx,
        format_func=lambda m: GEMINI_MODEL_LABELS.get(m, m),
        key=key,
        help="Predefinito: Flash-Lite (economia). Per più precisione scegli Flash, Gemma 31B o Pro nel menu. Gemma: contesto 256K, no CachedContent su questa API. Listino: ai.google.dev/pricing",
    )
    return choice
