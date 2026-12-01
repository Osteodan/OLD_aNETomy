# -*- coding: utf-8 -*-
"""Patch dashboard.py: sync DS list su objective, helper gravità 0–3, loop DS con editor semplice + avanzato."""
from __future__ import annotations

import pathlib

PATH = pathlib.Path(__file__).resolve().parents[1] / "ui" / "dashboard.py"


def _add_leading(spaces: int, s: str) -> str:
    return " " * spaces + s.lstrip() if s.strip() else s


def main() -> None:
    raw = PATH.read_text(encoding="utf-8")
    if "_dashboard_ds_gravita_default_da_tart" in raw:
        print("Patch già applicata (helper presente). Uscita.")
        return

    lines = raw.splitlines(keepends=True)

    # --- 1) objective sync dopo normalizzazione ---
    needle_norm = "                                    disfunzioni_soap = disfunzioni_soap_normalizzate\n"
    needle_obj = '                                    objective["disfunzioni_somatiche"] = disfunzioni_soap\n'
    joined = "".join(lines)
    if needle_obj not in joined:
        if needle_norm not in joined:
            raise SystemExit("marker normalizzazione non trovato")
        joined = joined.replace(needle_norm, needle_norm + needle_obj, 1)
        lines = joined.splitlines(keepends=True)

    # --- 2) helper methods prima di _aggiorna_soap_con_disfunzioni ---
    helpers = '''

    @staticmethod
    def _dashboard_ds_gravita_default_da_tart(tart: dict) -> int:
        """Da TART completo a un unico 0–3 (inverso di gravità solo su T)."""
        if not isinstance(tart, dict):
            return 0
        try:
            t = int(tart.get("T", 0) or 0)
            a = int(tart.get("A", 0) or 0)
            r = int(tart.get("R", 0) or 0)
            te = int(tart.get("Tenderness", 0) or 0)
        except (TypeError, ValueError):
            return 0
        t = max(0, min(3, t))
        a, r, te = max(0, min(3, a)), max(0, min(3, r)), max(0, min(3, te))
        if a == 0 and r == 0 and te == 0:
            return t
        sdss = t + a + r + te
        if sdss <= 3:
            return 0
        if sdss <= 6:
            return 1
        if sdss <= 9:
            return 2
        return 3

    @staticmethod
    def _dashboard_ds_applica_gravita_semplice(ds: dict, g: int, note: str) -> dict:
        """Gravità 0–3 → T=g, A/R/Tenderness=0, SDSS=g (coerente con salva_disfunzione_somatica)."""
        g = max(0, min(3, int(g)))
        out = dict(ds)
        out["tart"] = {"T": g, "A": 0, "R": 0, "Tenderness": 0}
        out.pop("sdss_score", None)
        out["note"] = (note or "").strip()
        return out

'''
    anchor = "    def _aggiorna_soap_con_disfunzioni(self, analisi_id, soap_data_dict):"
    text = "".join(lines)
    if anchor not in text:
        raise SystemExit("anchor _aggiorna_soap_con_disfunzioni non trovato")
    text = text.replace(anchor, helpers + anchor, 1)
    lines = text.splitlines(keepends=True)

    # --- 3) estendi clear keys ---
    text = "".join(lines)
    old_clear = """        for suffix in (
            f"tart_t_ds_{aid}_{idx}",
            f"tart_a_ds_{aid}_{idx}",
            f"tart_r_ds_{aid}_{idx}",
            f"tart_tenderness_ds_{aid}_{idx}",
            f"note_ds_{aid}_{idx}",
        ):
            st.session_state.pop(suffix, None)"""
    new_clear = """        for suffix in (
            f"tart_t_ds_{aid}_{idx}",
            f"tart_a_ds_{aid}_{idx}",
            f"tart_r_ds_{aid}_{idx}",
            f"tart_tenderness_ds_{aid}_{idx}",
            f"note_ds_{aid}_{idx}",
            f"gravita_ds_simple_{aid}_{idx}",
            f"note_ds_simple_{aid}_{idx}",
        ):
            st.session_state.pop(suffix, None)"""
    if old_clear not in text:
        raise SystemExit("blocco _soap_clear_disfunzione_form_keys non trovato")
    text = text.replace(old_clear, new_clear, 1)

    # --- 4) sostituisci il for-loop DS ---
    lines = text.splitlines(keepends=True)
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("                                    for idx, ds in enumerate(disfunzioni_soap):"):
            start = i
            break
    if start is None:
        raise SystemExit("for disfunzioni_soap non trovato")
    end = None
    for j in range(start + 1, len(lines)):
        if "Pulsante per salvare le modifiche alle disfunzioni" in lines[j]:
            end = j
            break
    if end is None:
        raise SystemExit("fine loop non trovata")

    old_loop = "".join(lines[start:end])

    # Estrai blocco avanzato originale (regione → annulla)
    m_adv = "# 🆕 Regione e Tessuto FUORI dal form per aggiornamento dinamico"
    m_end = 'if st.form_submit_button("❌ Annulla"):'
    ia = old_loop.find(m_adv)
    if ia < 0:
        raise SystemExit("marker avanzato non trovato")
    # Inizio riga (find può puntare al # nel mezzo della riga se mai accadesse)
    ia = old_loop.rfind("\n", 0, ia) + 1
    ib = old_loop.find(m_end)
    if ib < 0:
        raise SystemExit("marker annulla non trovato")
    ic = old_loop.find("st.rerun()", ib)
    ic = old_loop.find("\n", ic)
    advanced_block = old_loop[ia : ic + 1]
    # +8 spazi: da livello "per riga dopo if is_editing" a dentro else use_adv
    adv_lines = advanced_block.splitlines(keepends=True)
    advanced_bumped = "".join(_add_leading(len(ln) - len(ln.lstrip(" ")) + 8, ln) for ln in adv_lines)

    # Estrai ramo visualizzazione (vecchio else del for): da "                                    else:" dopo cancel
    view_marker = "                                    else:\n                                        # Visualizzazione normale"
    pos_else = old_loop.find(view_marker)
    if pos_else < 0:
        raise SystemExit("else visualizzazione normale non trovato")
    view_block = old_loop[pos_else:]
    vb_lines = view_block.splitlines(keepends=True)
    fixed_view = []
    for k, ln in enumerate(vb_lines):
        if k == 0 and ln.strip() == "else:":
            fixed_view.append(" " * 40 + "else:\n")
        else:
            fixed_view.append(_add_leading(len(ln) - len(ln.lstrip(" ")) + 4, ln))
    view_fixed = "".join(fixed_view)

    head = """                                    for idx, ds in enumerate(disfunzioni_soap):
                                        editing_key = f'editing_ds_{analisi_id}_{idx}'
                                        is_editing = st.session_state.get(editing_key, False)

                                        if is_editing:
                                            st.markdown("### ✏️ Modifica Disfunzione Somatica")
                                            adv_k = f"ds_adv_edit_{analisi_id}_{idx}"
                                            use_adv = st.checkbox(
                                                "Editor avanzato (regione, tessuto, nodo e 4 parametri TART)",
                                                value=st.session_state.get(adv_k, False),
                                                key=f"{adv_k}_cb",
                                            )
                                            st.session_state[adv_k] = use_adv

                                            if not use_adv:
                                                st.caption(
                                                    "Gravità **0–3** → **T** con **A/R/Tenderness = 0** e **SDSS = gravità** "
                                                    "(come in `salva_disfunzione_somatica` per `tart_globale`). "
                                                    "Anatomia invariata salvo **Elimina voce**."
                                                )
                                                st.markdown(
                                                    f"**Regione:** {ds.get('regione', '—')} · **Tessuto:** {ds.get('tessuto', '—')} · "
                                                    f"**Nodo:** {ds.get('nodo_specifico', '—')}"
                                                )
                                                _t0 = ds.get("tart") if isinstance(ds.get("tart"), dict) else {}
                                                _g_def = self._dashboard_ds_gravita_default_da_tart(_t0)
                                                with st.form(f"form_ds_simple_{analisi_id}_{idx}"):
                                                    g_val = st.slider(
                                                        "Gravità DS (0–3)",
                                                        0,
                                                        3,
                                                        int(_g_def),
                                                        key=f"gravita_ds_simple_{analisi_id}_{idx}",
                                                    )
                                                    note_s = st.text_area(
                                                        "Note",
                                                        value=ds.get("note", "") or "",
                                                        key=f"note_ds_simple_{analisi_id}_{idx}",
                                                    )
                                                    c1, c2, c3, c4 = st.columns(4)
                                                    with c1:
                                                        sub_sv = st.form_submit_button("💾 Salva gravità", type="primary")
                                                    with c2:
                                                        sub_cf = st.form_submit_button("✅ Conferma anatomia")
                                                    with c3:
                                                        sub_dl = st.form_submit_button("🗑️ Elimina voce")
                                                    with c4:
                                                        sub_cn = st.form_submit_button("⬅ Annulla")
                                                if sub_sv:
                                                    disfunzioni_soap[idx] = self._dashboard_ds_applica_gravita_semplice(
                                                        ds, int(g_val), note_s
                                                    )
                                                    disfunzioni_soap[idx]["stato_rilevazione"] = disfunzioni_soap[idx].get(
                                                        "stato_rilevazione", "Sospetta (Anamnestica)"
                                                    )
                                                    objective["disfunzioni_somatiche"] = disfunzioni_soap
                                                    soap_data_dict["objective"] = objective
                                                    self._aggiorna_soap_con_disfunzioni(analisi_id, soap_data_dict)
                                                    st.session_state[editing_key] = False
                                                    self._soap_clear_disfunzione_form_keys(analisi_id, idx)
                                                    self._soap_queue_save_feedback(
                                                        analisi_id, "✅ Gravità DS aggiornata."
                                                    )
                                                    st.rerun()
                                                if sub_cf:
                                                    _st = disfunzioni_soap[idx].get("stato_rilevazione")
                                                    if _st in ("Sospetta (Anamnestica)", "N/A", None, "") or not _st:
                                                        disfunzioni_soap[idx]["stato_rilevazione"] = "Validata (da Sospetta)"
                                                    else:
                                                        disfunzioni_soap[idx]["stato_rilevazione"] = "Validata (Palpatoria)"
                                                    objective["disfunzioni_somatiche"] = disfunzioni_soap
                                                    soap_data_dict["objective"] = objective
                                                    self._aggiorna_soap_con_disfunzioni(analisi_id, soap_data_dict)
                                                    st.session_state[editing_key] = False
                                                    self._soap_clear_disfunzione_form_keys(analisi_id, idx)
                                                    self._soap_queue_save_feedback(
                                                        analisi_id, "✅ Anatomia confermata / validata."
                                                    )
                                                    st.rerun()
                                                if sub_dl:
                                                    disfunzioni_soap.pop(idx)
                                                    objective["disfunzioni_somatiche"] = disfunzioni_soap
                                                    soap_data_dict["objective"] = objective
                                                    self._aggiorna_soap_con_disfunzioni(analisi_id, soap_data_dict)
                                                    st.session_state[editing_key] = False
                                                    self._soap_clear_disfunzione_form_keys(analisi_id, idx)
                                                    self._soap_queue_save_feedback(
                                                        analisi_id, "✅ Disfunzione rimossa."
                                                    )
                                                    st.rerun()
                                                if sub_cn:
                                                    st.session_state[editing_key] = False
                                                    self._soap_clear_disfunzione_form_keys(analisi_id, idx)
                                                    st.rerun()
                                            else:
"""

    new_loop = head + advanced_bumped + view_fixed

    new_text = "".join(lines[:start]) + new_loop + "".join(lines[end:])
    PATH.write_text(new_text, encoding="utf-8")
    print("Patch applicata:", PATH)


if __name__ == "__main__":
    main()
