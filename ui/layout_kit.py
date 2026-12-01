"""
Kit layout UI aNETomy — linea moderna/compatta (Profilo / Documenti / Home gate).

Usare questi helper invece di inventare card/header ad hoc.
Non usare st.success/st.info come “box di stato” permanenti nelle sezioni contenuto;
riservarli a feedback post-azione. Preferire card bordered + preview-head + caption.
"""
from __future__ import annotations

from html import escape
from typing import Optional

import streamlit as st

_PROFILO_NAV_GOTO = "_anet_profilo_nav_goto"
_PROFILO_NAV_RETURN = "_anet_profilo_nav_return"


def ensure_styles() -> None:
    """Inietta CSS condiviso a ogni run (Streamlit rimuove i markdown non riprodotti)."""
    st.markdown(
        """
        <style>
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) {
          margin: 0.1rem 0 1.1rem 0 !important;
          padding-bottom: 0.45rem;
          border-bottom: 1px solid rgba(128,128,128,0.28);
          background: transparent !important;
          border-radius: 0 !important;
          border-top: none !important;
          border-left: none !important;
          border-right: none !important;
          padding-left: 0 !important;
          padding-right: 0 !important;
          padding-top: 0 !important;
        }
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) [role="radiogroup"] {
          gap: 0.2rem 1.25rem !important;
          flex-wrap: wrap !important;
        }
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] {
          background: transparent !important;
          border: none !important;
          box-shadow: none !important;
          border-radius: 0 !important;
          padding: 0.15rem 0.05rem 0.4rem 0.05rem !important;
          margin: 0 !important;
        }
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] > div:first-child {
          display: none !important;
        }
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] p {
          font-size: 0.95rem !important;
          font-weight: 500 !important;
          opacity: 0.7 !important;
          color: inherit !important;
          margin: 0 !important;
          border-bottom: 2px solid transparent;
          padding-bottom: 0.28rem;
        }
        div:has(> .anet-prof-nav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"]:has(input:checked) p {
          opacity: 1 !important;
          font-weight: 600 !important;
          border-bottom-color: #2E86AB !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) {
          margin: 0.05rem 0 0.75rem 0 !important;
          padding: 0.28rem 0.35rem !important;
          background: rgba(15, 30, 52, 0.55) !important;
          border: 1px solid rgba(148,163,184,0.28) !important;
          border-radius: 10px !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) [role="radiogroup"] {
          gap: 0.25rem 0.3rem !important;
          flex-wrap: wrap !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] {
          background: transparent !important;
          border: 1px solid transparent !important;
          box-shadow: none !important;
          border-radius: 8px !important;
          padding: 0.28rem 0.65rem !important;
          margin: 0 !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] > div:first-child {
          display: none !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"] p {
          font-size: 0.8rem !important;
          font-weight: 550 !important;
          opacity: 0.72 !important;
          color: inherit !important;
          margin: 0 !important;
          border-bottom: none !important;
          padding-bottom: 0 !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"]:has(input:checked) {
          background: rgba(46,134,171,0.38) !important;
          border-color: rgba(56,189,248,0.55) !important;
        }
        div:has(> .anet-prof-subnav) + div:has([data-testid="stRadio"]) label[data-baseweb="radio"]:has(input:checked) p {
          opacity: 1 !important;
          font-weight: 700 !important;
          border-bottom: none !important;
        }
        .anet-prof-head { margin: 0.35rem 0 0.65rem 0; }
        .anet-prof-head .t {
          font-size: 1.2rem; font-weight: 600; line-height: 1.25; margin: 0;
        }
        .anet-guide, .anet-gdpr-guide {
          margin: 0.1rem 0 0.75rem 0;
          padding: 0.7rem 0.85rem;
          border-radius: 12px;
          background: linear-gradient(145deg, rgba(16,185,129,0.12), rgba(30,58,95,0.5));
          border: 1px solid rgba(52,211,153,0.4);
          border-left: 4px solid #34d399;
        }
        .anet-guide .t, .anet-gdpr-guide .t {
          font-size: 0.9rem; font-weight: 750; margin: 0 0 0.3rem 0; color: #ecfdf5;
        }
        .anet-guide .s, .anet-gdpr-guide .s {
          font-size: 0.78rem; line-height: 1.45; margin: 0; color: rgba(226,232,240,0.95);
        }
        .anet-guide ul, .anet-gdpr-guide ul {
          margin: 0.35rem 0 0 0; padding-left: 1.1rem; font-size: 0.78rem; line-height: 1.45;
          color: rgba(226,232,240,0.95);
        }
        .anet-guide li, .anet-gdpr-guide li { margin: 0.15rem 0; }
        /* Codici & VAS — triage compatto + toolbar sticky */
        .anet-codici-triage {
          display: flex; flex-wrap: wrap; gap: 0.25rem 0.45rem; align-items: center;
          padding: 0.18rem 0.4rem; margin: 0.05rem 0 0.25rem 0;
          border: 1px solid rgba(148,163,184,0.28); border-radius: 8px;
          background: rgba(15,23,42,0.35); font-size: 0.72rem; line-height: 1.25;
        }
        .anet-codici-triage .chip {
          display: inline-flex; align-items: center; gap: 0.2rem;
          padding: 0.08rem 0.38rem; border-radius: 999px;
          background: rgba(148,163,184,0.12); border: 1px solid rgba(148,163,184,0.22);
        }
        .anet-codici-triage .hint { opacity: 0.62; }
        .anet-codici-triage .warn { color: #fcd34d; opacity: 0.9; margin-left: auto; font-size: 0.68rem; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-sticky-marker) {
          position: sticky !important;
          bottom: 0 !important;
          z-index: 999 !important;
          background: rgba(15,23,42,0.97) !important;
          backdrop-filter: blur(10px);
          border-color: rgba(148,163,184,0.38) !important;
          box-shadow: 0 -4px 18px rgba(0,0,0,0.35);
          margin-top: 0.35rem !important;
          padding: 0.2rem 0.45rem 0.15rem 0.45rem !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-sticky-marker)
          [data-testid="stVerticalBlock"] { gap: 0.15rem !important; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-sticky-marker)
          [data-testid="stCaptionContainer"] p { font-size: 0.7rem !important; margin: 0.1rem 0 !important; }
        section.main .block-container:has(.anet-codici-sticky-marker) {
          padding-bottom: 3.2rem !important;
        }
        /* Codici & VAS — toolbar unificata (ricerca auto + aggiungi) */
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-toolbar-marker) {
          margin: 0.1rem 0 0.35rem 0 !important;
          padding: 0.25rem 0.45rem 0.35rem 0.45rem !important;
          border-color: rgba(148,163,184,0.22) !important;
          background: rgba(15,23,42,0.28) !important;
          border-radius: 8px !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-toolbar-marker) [data-testid="stTextInput"] input {
          font-size: 0.8rem !important;
          padding: 0.22rem 0.4rem !important;
          min-height: 1.85rem !important;
          background-color: #1e293b !important;
          border: 1px solid rgba(186, 230, 253, 0.4) !important;
          color: #f8fafc !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-toolbar-marker) [data-testid="stTextInput"] label {
          font-size: 0.7rem !important;
          margin-bottom: 0.08rem !important;
        }
        /* Pagina Codici & VAS — header + select contrasto (griglia esclusa dal restyle colonne) */
        section.main .block-container:has(.anet-codici-page-marker)
          [data-baseweb="select"] > div {
          background-color: #1e293b !important;
          border: 1px solid rgba(186, 230, 253, 0.4) !important;
          color: #f8fafc !important;
          min-height: 1.9rem !important;
        }
        section.main .block-container:has(.anet-codici-page-marker)
          [data-baseweb="select"] span {
          color: #f8fafc !important;
        }
        .anet-codici-page-marker { display: none !important; }
        [data-testid="stMarkdownContainer"]:has(.anet-codici-page-marker) {
          display: none !important; margin: 0 !important; padding: 0 !important;
          height: 0 !important; min-height: 0 !important; overflow: hidden !important;
        }
        /* Meta + A/da S: una riga densa (niente strip Seduta flottante) */
        [data-testid="stMarkdownContainer"]:has(.anet-codici-meta-actions) {
          display: none !important; margin: 0 !important; padding: 0 !important;
          height: 0 !important; min-height: 0 !important; overflow: hidden !important;
        }
        .anet-codici-meta-actions { display: none !important; }
        section.main .block-container:has(.anet-codici-page-marker)
          div[data-testid="stHorizontalBlock"]:has(.dash-page-meta) {
          align-items: center !important;
          gap: 0.3rem !important;
          margin: 0.02rem 0 0.18rem 0 !important;
        }
        section.main .block-container:has(.anet-codici-page-marker) .dash-page-meta {
          font-size: 0.72rem !important;
          line-height: 1.25 !important;
          padding: 0.06rem 0 !important;
          margin: 0 !important;
          color: rgba(148,163,184,0.92);
        }
        section.main .block-container:has(.anet-codici-page-marker)
          .dash-page-meta b { color: rgba(226,232,240,0.94); font-weight: 600; }
        section.main .block-container:has(.anet-codici-page-marker)
          [data-testid="stRadio"] { margin: 0.02rem 0 0.12rem 0 !important; }
        section.main .block-container:has(.anet-codici-page-marker)
          [data-testid="stSelectbox"] { margin: 0.02rem 0 0.12rem 0 !important; }
        section.main .block-container:has(.anet-codici-page-marker)
          div[data-testid="stHorizontalBlock"]:has(.dash-page-meta)
          [data-testid="column"]:last-child {
          flex: 0 0 auto !important;
          min-width: 7.5rem !important;
          max-width: 9.5rem !important;
        }
        /* A / da S compatti sulla meta row (selettore affidabile vs ~ su marker) */
        section.main .block-container:has(.anet-codici-page-marker)
          div[data-testid="stHorizontalBlock"]:has(.dash-page-meta) button {
          min-height: 1.55rem !important;
          padding: 0.08rem 0.4rem !important;
          font-size: 0.74rem !important;
          font-weight: 500 !important;
          border: none !important;
          background: transparent !important;
          box-shadow: none !important;
          color: rgba(148,163,184,0.9) !important;
        }
        section.main .block-container:has(.anet-codici-page-marker)
          div[data-testid="stHorizontalBlock"]:has(.dash-page-meta) button:hover {
          background: rgba(148,163,184,0.12) !important;
          color: rgba(248,250,252,0.95) !important;
        }
        /* Sync S ↔ Codici / Sync O ↔ Codici (P3) — barra ponte (navy hub + cyan) */
        .anet-sync-s-codici-marker,
        .anet-sync-o-p3-marker { display: none !important; }
        [data-testid="stMarkdownContainer"]:has(.anet-sync-s-codici-marker),
        [data-testid="stMarkdownContainer"]:has(.anet-sync-o-p3-marker) {
          display: none !important; margin: 0 !important; padding: 0 !important;
          height: 0 !important; min-height: 0 !important; overflow: hidden !important;
        }
        [class*="st-key-anet_sync_s_codici_"],
        [class*="st-key-anet_sync_o_p3_"] {
          margin: 0.2rem 0 0.55rem 0 !important;
          padding: 0.42rem 0.65rem 0.38rem 0.65rem !important;
          border-radius: 12px !important;
          border: 1px solid rgba(56,189,248,0.28) !important;
          background:
            linear-gradient(135deg, rgba(11,22,40,0.96) 0%, rgba(15,35,58,0.94) 55%, rgba(14,48,72,0.9) 100%) !important;
          box-shadow:
            0 1px 0 rgba(56,189,248,0.12) inset,
            0 4px 16px rgba(2,8,23,0.35) !important;
        }
        [class*="st-key-anet_sync_s_codici_"] > [data-testid="stVerticalBlock"],
        [class*="st-key-anet_sync_o_p3_"] > [data-testid="stVerticalBlock"] {
          gap: 0.28rem !important;
        }
        [class*="st-key-anet_sync_s_codici_"] .anet-sync-s-codici-label,
        [class*="st-key-anet_sync_o_p3_"] .anet-sync-o-p3-label {
          display: flex; align-items: baseline; flex-wrap: wrap; gap: 0.35rem 0.75rem;
          margin: 0; padding: 0;
        }
        [class*="st-key-anet_sync_s_codici_"] .anet-sync-s-codici-label .t,
        [class*="st-key-anet_sync_o_p3_"] .anet-sync-o-p3-label .t {
          font-size: 0.78rem; font-weight: 700; letter-spacing: 0.04em;
          text-transform: uppercase; color: #e0f2fe; margin: 0;
        }
        [class*="st-key-anet_sync_s_codici_"] .anet-sync-s-codici-label .s,
        [class*="st-key-anet_sync_o_p3_"] .anet-sync-o-p3-label .s {
          font-size: 0.72rem; font-weight: 500; color: rgba(148,163,184,0.88); margin: 0;
        }
        [class*="st-key-anet_sync_s_codici_"]
          div[data-testid="stHorizontalBlock"],
        [class*="st-key-anet_sync_o_p3_"]
          div[data-testid="stHorizontalBlock"] {
          gap: 0.35rem !important;
          align-items: center !important;
        }
        [class*="st-key-anet_sync_s_codici_"] button,
        [class*="st-key-anet_sync_o_p3_"] button {
          min-height: 1.85rem !important;
          padding: 0.22rem 0.7rem !important;
          font-size: 0.78rem !important;
          font-weight: 600 !important;
          letter-spacing: 0.01em !important;
          border-radius: 999px !important;
          border: 1px solid rgba(56,189,248,0.42) !important;
          background: linear-gradient(180deg, rgba(14,165,233,0.22), rgba(14,116,144,0.18)) !important;
          color: #e0f2fe !important;
          box-shadow: none !important;
        }
        [class*="st-key-anet_sync_s_codici_"] button:hover:not(:disabled),
        [class*="st-key-anet_sync_o_p3_"] button:hover:not(:disabled) {
          border-color: rgba(125,211,252,0.75) !important;
          background: linear-gradient(180deg, rgba(56,189,248,0.32), rgba(14,165,233,0.22)) !important;
          color: #f0f9ff !important;
        }
        [class*="st-key-anet_sync_s_codici_"] button p,
        [class*="st-key-anet_sync_o_p3_"] button p {
          font-size: 0.78rem !important;
          font-weight: 600 !important;
          color: inherit !important;
        }
        div[data-testid="stExpander"]:has(.anet-codici-side-marker) details > summary p {
          font-size: 0.82rem !important;
        }
        /* WHO selettiva compatta — marker nascosto (niente box vuoto) */
        [data-testid="stMarkdownContainer"]:has(.anet-who-compact-marker) {
          display: none !important;
          margin: 0 !important; padding: 0 !important; height: 0 !important;
          min-height: 0 !important; border: none !important; overflow: hidden !important;
        }
        .anet-who-compact-marker { display: none !important; }
        /* Marker HTML nascosti: non devono creare box vuoti / gap (Streamlit markdown wrapper) */
        [data-testid="stMarkdownContainer"]:has(.anet-codici-side-marker),
        [data-testid="stMarkdownContainer"]:has(.anet-codici-intervento-marker),
        [data-testid="stMarkdownContainer"]:has(.anet-codici-conferma-marker),
        [data-testid="stMarkdownContainer"]:has(.anet-codici-elimina-marker) {
          display: none !important;
          margin: 0 !important;
          padding: 0 !important;
          height: 0 !important;
          min-height: 0 !important;
          border: none !important;
          overflow: hidden !important;
        }
        .anet-codici-side-marker,
        .anet-codici-intervento-marker,
        .anet-codici-conferma-marker,
        .anet-codici-elimina-marker {
          display: none !important;
        }
        /* Marker pill: niente box vuoto tra triage e st.pills */
        div[data-testid="element-container"]:has(.anet-codici-pills),
        [data-testid="stMarkdownContainer"]:has(.anet-codici-pills) {
          display: none !important;
          margin: 0 !important; padding: 0 !important; height: 0 !important;
          min-height: 0 !important; border: none !important; overflow: hidden !important;
        }
        .anet-codici-pills { display: none !important; }
        /* Riga triage + ℹ️: colonna info compatta, niente stretch verticale */
        div[data-testid="stHorizontalBlock"]:has(.anet-codici-triage) {
          align-items: center !important;
          gap: 0.25rem !important;
          margin: 0 0 0.15rem 0 !important;
        }
        div[data-testid="stHorizontalBlock"]:has(.anet-codici-triage)
          [data-testid="stColumn"]:last-child {
          flex: 0 0 auto !important;
          width: auto !important;
          min-width: 2.2rem !important;
          max-width: 3rem !important;
        }
        /* Codici & VAS — filtro blocchi a pill (sibling del marker, sopra la griglia) */
        div[data-testid="element-container"]:has(.anet-codici-filtro-wrap)
          ~ div[data-testid="element-container"] [data-baseweb="button-group"] {
          flex-wrap: wrap !important;
          gap: 0.2rem 0.25rem !important;
        }
        div[data-testid="element-container"]:has(.anet-codici-filtro-wrap)
          ~ div[data-testid="element-container"] [data-baseweb="button-group"] button {
          padding: 0.12rem 0.55rem !important;
          min-height: 1.6rem !important;
          color: #e2e8f0 !important;
          border-color: rgba(148, 163, 184, 0.45) !important;
          background: rgba(30, 41, 59, 0.55) !important;
          opacity: 1 !important;
        }
        div[data-testid="element-container"]:has(.anet-codici-filtro-wrap)
          ~ div[data-testid="element-container"] [data-baseweb="button-group"] button[aria-checked="true"] {
          color: #ffffff !important;
          border-color: rgba(96, 165, 250, 0.9) !important;
          background: rgba(37, 99, 235, 0.38) !important;
        }
        div[data-testid="element-container"]:has(.anet-codici-filtro-wrap)
          ~ div[data-testid="element-container"] [data-baseweb="button-group"] button p {
          font-size: 0.74rem !important;
          font-weight: 600 !important;
          color: inherit !important;
          opacity: 1 !important;
        }
        /* Codici & VAS — pannello Intervento riga (denso) */
        div[data-testid="stExpander"]:has(.anet-codici-side-marker) {
          margin-top: 0.3rem !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker) {
          padding: 0.2rem 0.45rem 0.3rem 0.45rem !important;
          border-color: rgba(148,163,184,0.22) !important;
          background: rgba(15,23,42,0.3) !important;
          border-radius: 10px !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="tab"] { padding: 0.2rem 0.45rem !important; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="tab"] p { font-size: 0.78rem !important; font-weight: 600 !important; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stVerticalBlock"] { gap: 0.18rem !important; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stExpander"] {
          margin: 0.15rem 0 !important;
          border-color: rgba(148,163,184,0.28) !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stExpander"] details summary {
          padding: 0.28rem 0.45rem !important;
          font-size: 0.8rem !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stWidgetLabel"] p {
          font-size: 0.74rem !important;
          margin-bottom: 0.05rem !important;
        }
        /* Select / input: contrasto sul fondo teal (Riga attiva, Tipo, Codice, …) */
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stSelectbox"] [data-baseweb="select"] > div,
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="select"] > div {
          font-size: 0.78rem !important;
          min-height: 1.85rem !important;
          background-color: #1e293b !important;
          border: 1px solid rgba(186, 230, 253, 0.45) !important;
          border-radius: 6px !important;
          color: #f8fafc !important;
          box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.35);
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="select"] > div:hover {
          border-color: rgba(125, 211, 252, 0.75) !important;
          background-color: #334155 !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="select"] span {
          color: #f8fafc !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-baseweb="select"] svg {
          fill: #e2e8f0 !important;
          color: #e2e8f0 !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stTextInput"] input,
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stNumberInput"] input {
          font-size: 0.78rem !important;
          min-height: 1.85rem !important;
          padding: 0.22rem 0.4rem !important;
          background-color: #1e293b !important;
          border: 1px solid rgba(186, 230, 253, 0.4) !important;
          color: #f8fafc !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          [data-testid="stCaptionContainer"] p { font-size: 0.68rem !important; margin: 0.05rem 0 !important; }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-side-marker)
          button p { font-size: 0.76rem !important; }
        /* Identità riga + chip origine (una sola riga) */
        .anet-codici-rowid {
          display: flex; flex-wrap: wrap; gap: 0.15rem 0.35rem; align-items: center;
          font-size: 0.7rem; line-height: 1.25; margin: 0.05rem 0 0.12rem 0;
          color: rgba(203,213,225,0.9);
        }
        .anet-codici-rowid code {
          font-size: 0.7rem; padding: 0.02rem 0.28rem; border-radius: 4px;
          background: rgba(56,189,248,0.16); color: #bae6fd;
        }
        .anet-codici-rowid .anet-codici-hint {
          margin-left: 0.15rem;
          padding: 0.02rem 0.35rem;
          border-radius: 999px;
          border: 1px solid rgba(148,163,184,0.35);
          background: rgba(51,65,85,0.55);
          color: #e2e8f0;
          font-size: 0.66rem;
          white-space: nowrap;
        }
        /* Conferma: card verde compatta (solo wrapper con marker) */
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-conferma-marker) {
          margin: 0 !important;
          padding: 0.15rem 0.4rem 0.25rem 0.4rem !important;
          border-color: rgba(52,211,153,0.45) !important;
          background: rgba(16,185,129,0.14) !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-conferma-marker)
          [data-testid="stCheckbox"] label p {
          font-size: 0.84rem !important;
          font-weight: 650 !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.anet-codici-conferma-marker)
          [data-testid="stVerticalBlock"] { gap: 0.05rem !important; }
        /* Elimina — expander danger in fondo */
        div[data-testid="stExpander"]:has(.anet-codici-elimina-marker) {
          margin: 0.2rem 0 0.05rem 0 !important;
          border-color: rgba(248,113,113,0.4) !important;
          background: rgba(127,29,29,0.1) !important;
        }
        .anet-prof-account-head {
          display: flex; align-items: baseline; justify-content: space-between;
          gap: 0.75rem; flex-wrap: wrap; margin: 0 0 0.55rem 0;
        }
        .anet-prof-account-head .t {
          font-size: 0.95rem; font-weight: 700; margin: 0; color: #e2e8f0;
        }
        .anet-prof-account-head .s {
          font-size: 0.75rem; opacity: 0.72; margin: 0;
        }
        .anet-prof-api-status {
          display: inline-flex; align-items: center; gap: 0.35rem;
          padding: 0.22rem 0.55rem; border-radius: 999px;
          font-size: 0.75rem; font-weight: 650; margin: 0 0 0.45rem 0;
        }
        .anet-prof-api-status.on {
          background: rgba(16,185,129,0.14); border: 1px solid rgba(52,211,153,0.45); color: #a7f3d0;
        }
        .anet-prof-api-status.off {
          background: rgba(245,158,11,0.14); border: 1px solid rgba(251,191,36,0.45); color: #fde68a;
        }
        .anet-prof-api-status .dot {
          width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0;
        }
        .anet-prof-api-status.on .dot { background: #34d399; }
        .anet-prof-api-status.off .dot { background: #fbbf24; }
        .anet-prof-pwd-box {
          background: rgba(30,58,95,0.35);
          border: 1px solid rgba(148,163,184,0.28);
          border-radius: 10px;
          padding: 0.65rem 0.75rem;
          height: 100%;
        }
        .anet-prof-pwd-box .t {
          font-size: 0.82rem; font-weight: 650; margin: 0 0 0.2rem 0; color: #e2e8f0;
        }
        .anet-prof-pwd-box .s {
          font-size: 0.72rem; opacity: 0.75; margin: 0 0 0.55rem 0; line-height: 1.35;
        }
        .anet-doc-intro {
          margin: 0.15rem 0 0.75rem 0; padding: 0.7rem 0.85rem; border-radius: 12px;
          background: linear-gradient(135deg, rgba(46,134,171,0.16), rgba(30,58,95,0.45));
          border: 1px solid rgba(46,134,171,0.35);
        }
        .anet-doc-intro .t {
          font-size: 0.95rem; font-weight: 700; margin: 0 0 0.25rem 0; color: #e2e8f0;
        }
        .anet-doc-intro .s {
          font-size: 0.78rem; line-height: 1.4; margin: 0; color: rgba(203,213,225,0.92);
        }
        .anet-doc-preview-head {
          display: flex; align-items: baseline; justify-content: space-between;
          gap: 0.75rem; flex-wrap: wrap; margin: 0 0 0.35rem 0;
        }
        .anet-doc-preview-head .t {
          font-size: 0.95rem; font-weight: 700; margin: 0; color: #e2e8f0;
        }
        .anet-doc-preview-head .s {
          font-size: 0.75rem; opacity: 0.72; margin: 0;
        }
        .anet-doc-grid {
          display: grid; grid-template-columns: 1fr 1fr; gap: 0.55rem 1rem;
          margin: 0.35rem 0 0.25rem 0;
        }
        .anet-doc-grid-compact {
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: 0.28rem 0.75rem;
          margin: 0.15rem 0 0.35rem 0;
        }
        .anet-doc-grid-compact .anet-doc-field .l {
          font-size: 0.6rem; margin: 0 0 0.04rem 0;
        }
        .anet-doc-grid-compact .anet-doc-field .v {
          font-size: 0.8rem; font-weight: 600; line-height: 1.2;
        }
        @media (max-width: 900px) {
          .anet-doc-grid-compact { grid-template-columns: 1fr 1fr; }
        }
        @media (max-width: 720px) {
          .anet-doc-grid { grid-template-columns: 1fr; }
          .anet-doc-grid-compact { grid-template-columns: 1fr 1fr; }
        }
        .anet-doc-field .l {
          font-size: 0.66rem; font-weight: 650; letter-spacing: 0.04em;
          text-transform: uppercase; color: rgba(148,163,184,0.95); margin: 0 0 0.12rem 0;
        }
        .anet-doc-field .v {
          font-size: 0.88rem; font-weight: 600; color: #f1f5f9; margin: 0; line-height: 1.3;
          word-break: break-word;
        }
        .anet-doc-field .v.miss {
          color: #fbbf24; font-weight: 550;
        }
        .anet-kpi-grid {
          display: grid;
          grid-template-columns: repeat(5, minmax(0, 1fr));
          gap: 0.45rem;
          margin: 0.15rem 0 0.1rem 0;
        }
        @media (max-width: 900px) {
          .anet-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        }
        @media (max-width: 560px) {
          .anet-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        .anet-kpi {
          background: rgba(30,58,95,0.4);
          border: 1px solid rgba(148,163,184,0.22);
          border-top: 2px solid #38bdf8;
          border-radius: 10px;
          padding: 0.45rem 0.55rem;
          min-height: 3.4rem;
        }
        .anet-kpi.ok { border-top-color: #34d399; }
        .anet-kpi.warn { border-top-color: #fbbf24; }
        .anet-kpi.muted { border-top-color: #94a3b8; }
        .anet-kpi .l {
          font-size: 0.65rem; font-weight: 650; letter-spacing: 0.04em;
          text-transform: uppercase; color: rgba(148,163,184,0.95); margin: 0 0 0.15rem 0;
        }
        .anet-kpi .v {
          font-size: 1.25rem; font-weight: 750; color: #f8fafc; margin: 0; line-height: 1.1;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def request_profilo_nav(label: str, *, return_to: Optional[str] = None) -> None:
    """Imposta la voce nav profilo da aprire al prossimo run (prima del radio)."""
    st.session_state[_PROFILO_NAV_GOTO] = label
    if return_to:
        st.session_state[_PROFILO_NAV_RETURN] = return_to


def peek_profilo_nav_return() -> Optional[str]:
    return st.session_state.get(_PROFILO_NAV_RETURN)


def consume_profilo_nav_return() -> Optional[str]:
    return st.session_state.pop(_PROFILO_NAV_RETURN, None)


def clear_profilo_nav_return() -> None:
    st.session_state.pop(_PROFILO_NAV_RETURN, None)


def page_header(title: str, subtitle: Optional[str] = None) -> None:
    ensure_styles()
    st.markdown(
        f'<div class="anet-prof-head"><p class="t">{escape(title)}</p></div>',
        unsafe_allow_html=True,
    )
    _ = subtitle


def block_title(title: str) -> None:
    ensure_styles()
    st.markdown(
        f'<div class="bt" style="font-size:0.78rem;font-weight:600;letter-spacing:0.04em;'
        f'text-transform:uppercase;opacity:0.7;margin:0.55rem 0 0.35rem 0">{escape(title)}</div>',
        unsafe_allow_html=True,
    )


def preview_head(title: str, subtitle: str = "") -> None:
    ensure_styles()
    sub = f'<p class="s">{escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'<div class="anet-doc-preview-head"><p class="t">{escape(title)}</p>{sub}</div>',
        unsafe_allow_html=True,
    )


def intro_banner(title: str, body_html: str) -> None:
    ensure_styles()
    st.markdown(
        f'<div class="anet-doc-intro"><p class="t">{escape(title)}</p>'
        f'<p class="s">{body_html}</p></div>',
        unsafe_allow_html=True,
    )


def guide_banner(title: str, body_html: str, items_html: Optional[str] = None) -> None:
    ensure_styles()
    ul = f"<ul>{items_html}</ul>" if items_html else ""
    st.markdown(
        f'<div class="anet-guide"><p class="t">{escape(title)}</p>'
        f'<p class="s">{body_html}</p>{ul}</div>',
        unsafe_allow_html=True,
    )


def guide_expander(title: str, body_html: str, items_html: Optional[str] = None, *, expanded: bool = False) -> None:
    """Guida collassabile (meno scroll rispetto a guide_banner sempre visibile)."""
    ensure_styles()
    ul = f"<ul>{items_html}</ul>" if items_html else ""
    with st.expander(title, expanded=expanded):
        st.markdown(
            f'<div class="anet-guide" style="margin:0;border:none;background:transparent;padding:0;">'
            f'<p class="s">{body_html}</p>{ul}</div>',
            unsafe_allow_html=True,
        )


def guide_popover(
    title: str,
    body_html: str,
    items_html: Optional[str] = None,
    *,
    key: Optional[str] = None,
    help: Optional[str] = None,
) -> bool:
    """Guida in popover (toolbar / icone sopra contenuto).

    ``key`` è accettato per compat API ma **non** passato a ``st.popover``
    (Streamlit ≥1.51 non lo supporta: altrimenti TypeError → fallback expander
    in colonna stretta = tab verticale + vuoto enorme).

    Returns:
        True se il popover è stato renderizzato; False se serve fallback esterni.
    """
    ensure_styles()
    ul = f"<ul>{items_html}</ul>" if items_html else ""
    body = (
        f'<div class="anet-guide" style="margin:0;border:none;background:transparent;padding:0;">'
        f'<p class="s">{body_html}</p>{ul}</div>'
    )
    _help = help or title
    if hasattr(st, "popover"):
        try:
            import inspect

            _params = inspect.signature(st.popover).parameters
            _kw: dict = {}
            if "help" in _params and _help:
                _kw["help"] = _help
            # Mai passare key: non è nel signature di st.popover (1.51+).
            _ = key  # reserved / documentato; evita unused se caller lo passa
            with st.popover(title, **_kw):
                st.markdown(body, unsafe_allow_html=True)
            return True
        except TypeError:
            pass
    return False


def nav_tabs(options, *, key: str, default=None, label: str = "Sezione"):
    """Navigazione primaria: tab sottolineate."""
    ensure_styles()
    goto = st.session_state.pop(_PROFILO_NAV_GOTO, None)
    if goto is not None and goto in options:
        st.session_state[key] = goto
    st.markdown('<div class="anet-prof-nav" aria-hidden="true"></div>', unsafe_allow_html=True)
    fallback = default if default is not None else options[0]
    if key in st.session_state and st.session_state[key] not in options:
        st.session_state[key] = fallback
    sel = st.radio(
        label,
        options=options,
        horizontal=True,
        key=key,
        label_visibility="collapsed",
    )
    # Se l’utente cambia tab a mano, non forzare più il ritorno post-Modifica
    ret = st.session_state.get(_PROFILO_NAV_RETURN)
    if ret and sel != "Dati personali":
        st.session_state.pop(_PROFILO_NAV_RETURN, None)
    return sel if sel in options else fallback


def nav_chips(options, *, key: str, default=None, label: str = "Sottosezione"):
    """Sottomenu a chip."""
    ensure_styles()
    st.markdown('<div class="anet-prof-subnav" aria-hidden="true"></div>', unsafe_allow_html=True)
    fallback = default if default is not None else options[0]
    if key in st.session_state and st.session_state[key] not in options:
        st.session_state[key] = fallback
    sel = st.radio(
        label,
        options=options,
        horizontal=True,
        key=key,
        label_visibility="collapsed",
    )
    return sel if sel in options else fallback


def doc_field_html(label: str, value: str, *, missing: bool = False) -> str:
    cls = "v miss" if missing else "v"
    return (
        f'<div class="anet-doc-field"><p class="l">{escape(label)}</p>'
        f'<p class="{cls}">{escape(value)}</p></div>'
    )
