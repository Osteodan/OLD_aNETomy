"""Compat utilities per supportare piu versioni di Streamlit."""

from __future__ import annotations

from functools import lru_cache
from html import escape
import inspect
import streamlit as st


def _same_tab_link_button_html(label: str, url: str, **kwargs) -> None:
    """
    Link stile pulsante con target=_self (stessa scheda).
    Streamlit `st.link_button` forza sempre target=_blank nel frontend; per passare tra
    Clinica e Anagrafica senza aprire una nuova finestra si usa questo percorso.
    """
    btn_type = kwargs.get("type", "secondary")
    help_text = kwargs.get("help")
    width = kwargs.get("width")
    use_container_width = kwargs.get("use_container_width")
    disabled = kwargs.get("disabled", False)

    stretch = width == "stretch" or use_container_width is True
    safe_url = escape(url, quote=True)
    safe_label = escape(label)
    title_attr = ""
    if help_text:
        title_attr = f' title="{escape(help_text)}"'

    if disabled:
        st.markdown(
            f'<span style="opacity:0.55;cursor:not-allowed;display:inline-block;padding:0.35rem 0.75rem;">'
            f"{safe_label}</span>",
            unsafe_allow_html=True,
        )
        return

    base_box = (
        "box-sizing:border-box;text-decoration:none;border-radius:0.5rem;"
        "padding:0.55rem 0.85rem;font-family:sans-serif;font-size:0.95rem;line-height:1.35;"
    )
    if stretch:
        base_box += "display:block;width:100%;text-align:center;"
    else:
        base_box += "display:inline-block;text-align:center;"

    if btn_type == "primary":
        style = (
            base_box
            + "font-weight:650;border:1px solid #ff4b4b;background-color:#ff4b4b;color:#ffffff;"
        )
    elif btn_type == "teal":
        # Stesso gradiente del link «Passa all'area di ricerca clinica» in app_anagrafica (sidebar)
        style = (
            base_box
            + "font-weight:650;border:none;"
            + "background:linear-gradient(135deg,#20c997 0%,#1aa179 100%);"
            + "color:#ffffff;box-shadow:0 2px 4px rgba(0,0,0,0.15);"
        )
    else:
        # Secondary leggibile su tema scuro (non #31333F su navy)
        style = (
            base_box
            + "font-weight:650;border:1px solid rgba(56,189,248,0.65);"
            + "background:rgba(30,58,95,0.85);color:#f8fafc;"
        )

    st.markdown(
        f'<a href="{safe_url}" target="_self" rel="noopener noreferrer"{title_attr} '
        f'style="{style}">{safe_label}</a>',
        unsafe_allow_html=True,
    )


@lru_cache(maxsize=1)
def _link_button_supported_kwargs() -> set[str]:
    """Ritorna i kwargs supportati da st.link_button nella versione corrente."""
    try:
        signature = inspect.signature(st.link_button)
    except (TypeError, ValueError, AttributeError):
        return set()

    supported: set[str] = set()
    for param in signature.parameters.values():
        if param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY):
            supported.add(param.name)
    return supported


def link_button_compat(label: str, url: str, **kwargs):
    """
    Wrapper compatibile per st.link_button.

    Filtra automaticamente i kwargs non supportati dalla versione Streamlit in uso.
    Se st.link_button non e disponibile, usa un link markdown come fallback.

    kwargs:
        open_in_new_tab: se False, naviga nella stessa scheda (target=_self). Default True.
          Necessario per i passaggi Clinica <-> Anagrafica: Streamlit forza _blank su link_button.
        type: "primary" (rosso), "secondary" (bordo), "teal" (verde/teal come il link verso Clinica in app_anagrafica).
    """
    open_in_new_tab = kwargs.pop("open_in_new_tab", True)

    # Non inoltrare mai `key`: non e supportato in molte versioni Streamlit.
    kwargs.pop("key", None)

    if not open_in_new_tab:
        _same_tab_link_button_html(label, url, **kwargs)
        return None

    if not hasattr(st, "link_button"):
        st.markdown(f"[{label}]({url})")
        return None

    supported = _link_button_supported_kwargs()

    # Compat tra API nuove/vecchie:
    # se arriva width='stretch' e la versione supporta use_container_width, converti.
    width = kwargs.get("width")
    if width == "stretch" and "use_container_width" in supported and "use_container_width" not in kwargs:
        kwargs["use_container_width"] = True

    # Streamlit non espone il tipo «teal» su link_button
    if kwargs.get("type") == "teal":
        kwargs["type"] = "primary"

    allowed_names = {"type", "help", "use_container_width", "disabled", "icon", "width"}
    filtered_kwargs = {k: v for k, v in kwargs.items() if k in allowed_names and k in supported}

    try:
        return st.link_button(label, url=url, **filtered_kwargs)
    except TypeError:
        try:
            # Retry minimale
            return st.link_button(label, url=url)
        except TypeError:
            try:
                # Compat extra: alcune versioni gradiscono `url` posizionale.
                return st.link_button(label, url)
            except Exception:
                st.markdown(f"[{label}]({url})")
                return None
