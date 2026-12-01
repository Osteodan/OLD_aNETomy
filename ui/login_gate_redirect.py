"""Redirect verso il gate FastAPI quando Config.GATE_LOGIN_URL è impostato (login unico)."""

from __future__ import annotations

import json

import streamlit as st
import streamlit.components.v1 as components

from core.config import Config
from core.session_transfer import query_param_first
from core.streamlit_compat import link_button_compat


def maybe_redirect_to_single_login_page(*, anagrafica: bool = False) -> bool:
    """
    Se GATE_LOGIN_URL è valorizzato, invia il browser al gate e interrompe il rendering del form Streamlit.

    Il markup viene renderizzato in un iframe Streamlit: usare `window.top` per uscire dall'iframe
    e reindirizzare l'intera scheda; altrimenti si vede solo la caption e l'app resta sulla pagina.

    Args:
        anagrafica: True quando è PaginaLoginAnagrafica. Se Config.GATE_LOGIN_ANAGRAFICA è false,
            non si reindirizza mai al gate (accesso unico solo Clinica + portale paziente senza gate).

    Returns:
        True se è stato emesso il redirect (il chiamante deve uscire da mostra()).
        False se il form login Streamlit va mostrato (comportamento legacy).
    """
    if anagrafica and not getattr(Config, "GATE_LOGIN_ANAGRAFICA", True):
        return False
    # Portale paziente (?portale=1&token=...): non mandare al gate — il paziente non ha credenziali operatori.
    qp = getattr(st, "query_params", None)
    if query_param_first(qp, "portale") or query_param_first(qp, "token"):
        return False
    # Primo run: spesso st.query_params è ancora vuoto mentre la barra indirizzi ha già ?portale=&token=.
    # Un redirect JS verso il gate qui manderebbe il PAZIENTE al login operatori. Mostra il form (o attendi rerun).
    try:
        if qp is None or len(list(qp.keys())) == 0:
            return False
    except Exception:
        return False
    base = (getattr(Config, "GATE_LOGIN_URL", None) or "").strip().rstrip("/")
    if not base:
        return False
    url = f"{base}/"
    u = json.dumps(url)
    components.html(
        f"""<!DOCTYPE html><html><head><meta charset="utf-8"/></head><body>
<script>
(function () {{
  var u = {u};
  try {{ window.top.location.replace(u); }}
  catch (e1) {{
    try {{ window.top.location.href = u; }}
    catch (e2) {{ window.location.replace(u); }}
  }}
}})();
</script>
<noscript><p><a href={u}>Apri la pagina di accesso unica</a></p></noscript>
</body></html>""",
        height=0,
    )
    st.info(
        "Accesso tramite **pagina unica** (gate): non viene mostrato il form di login in questa app. "
        "Se il browser non passa automaticamente al gate, usa il pulsante sotto."
    )
    st.caption("Reindirizzamento in corso…")
    link_button_compat(
        "Apri la pagina di accesso",
        url,
        open_in_new_tab=False,
        type="primary",
        use_container_width=True,
    )
    return True


def redirect_to_unified_access_page(*, reason: str | None = None) -> bool:
    """
    Reindirizza alla pagina unificata (gate) se Config.GATE_LOGIN_URL è impostato.

    Usare tipicamente dopo il logout, per evitare di mostrare la schermata di login
    della singola app (Clinica/Anagrafica) quando l'entrypoint previsto è il gate.

    Returns:
        True se è stato emesso il redirect, False se il gate non è configurato.
    """
    base = (getattr(Config, "GATE_LOGIN_URL", None) or "").strip().rstrip("/")
    if not base:
        return False
    url = f"{base}/"
    u = json.dumps(url)
    components.html(
        f"""<!DOCTYPE html><html><head><meta charset="utf-8"/></head><body>
<script>
(function () {{
  var u = {u};
  try {{ window.top.location.replace(u); }}
  catch (e1) {{
    try {{ window.top.location.href = u; }}
    catch (e2) {{ window.location.replace(u); }}
  }}
}})();
</script>
<noscript><p><a href={u}>Apri la pagina di accesso unica</a></p></noscript>
</body></html>""",
        height=0,
    )
    if reason:
        st.info(reason)
    st.caption("Reindirizzamento in corso…")
    link_button_compat(
        "Apri la pagina di accesso",
        url,
        open_in_new_tab=False,
        type="primary",
        use_container_width=True,
    )
    return True
