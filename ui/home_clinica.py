"""Home Clinica aNETomy — hub post-login (v7.5.3+), stile navy/oro allineato all'Anagrafica."""

from __future__ import annotations

import base64
import os
import time
from datetime import date

import streamlit as st

from ui.page_state import (
    PAGINA_CERCA_PAZIENTE,
    PAGINA_NUOVO_COLLOQUIO,
    PAGINA_NUOVO_PAZIENTE,
    naviga_dashboard_paziente,
    vai_a_pagina,
)


def _opificio_font_face() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fonts = os.path.join(root, "static", "fonts")
    for name in ("Opificio-Bold.woff2", "Opificio.woff2"):
        path = os.path.join(fonts, name)
        if os.path.isfile(path) and os.path.getsize(path) < 2_000_000:
            try:
                with open(path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return (
                    "@font-face{font-family:'Opificio';src:url(data:font/woff2;base64,%s)format('woff2');"
                    "font-weight:700;font-display:swap;}" % b64
                )
            except Exception:
                pass
    return ""


def _home_styles() -> str:
    return (
        """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
"""
        + _opificio_font_face()
        + """
    .stApp {
        background: linear-gradient(165deg, #0f172a 0%, #1e3a5f 48%, #0f172a 100%) !important;
    }
    .main .block-container {
        padding-top: 1rem !important;
        padding-bottom: 1.5rem !important;
        max-width: 1100px !important;
        margin: 0 auto;
    }
    .hc-hero {
        text-align: center;
        padding: 1.75rem 1.25rem 1.35rem;
        background: linear-gradient(180deg, rgba(15, 23, 42, 0.96) 0%, rgba(30, 58, 95, 0.9) 100%);
        border: 1px solid rgba(201, 162, 39, 0.35);
        border-radius: 16px;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.22);
        margin-bottom: 1.25rem;
        animation: hc-fade-up 0.55s ease-out both;
    }
    .hc-logo {
        font-family: 'Opificio', 'Bebas Neue', sans-serif;
        font-size: clamp(2rem, 4.5vw, 2.65rem);
        font-weight: 700;
        letter-spacing: 0.03em;
        line-height: 1.12;
        margin: 0 0 0.45rem 0;
    }
    .hc-logo .hc-red { color: #94a3b8; }
    .hc-logo .hc-net { color: #ff3b4a; text-shadow: 0 0 14px rgba(255, 59, 74, 0.4); }
    .hc-logo .hc-reg {
        font-family: 'Outfit', sans-serif !important;
        font-size: 0.22em !important;
        font-weight: 400 !important;
        vertical-align: super;
        margin-left: 0.02em;
        color: #94a3b8 !important;
        position: relative;
        top: -0.15em;
    }
    .hc-logo .hc-clinic {
        font-family: 'Outfit', sans-serif;
        font-size: 0.36em;
        font-weight: 500;
        letter-spacing: 0.08em;
        color: #cbd5e1;
        margin-left: 0.28rem;
    }
    .hc-underlines {
        display: flex;
        justify-content: center;
        width: 180px;
        margin: 0 auto 0.7rem;
    }
    .hc-underlines span { height: 2px; flex: 1; }
    .hc-underlines .u-red { background: #ff3b4a; border-radius: 1px 0 0 1px; }
    .hc-underlines .u-blue { background: #64748b; border-radius: 0 1px 1px 0; }
    .hc-tagline {
        font-family: 'Outfit', sans-serif;
        font-size: 0.68rem;
        font-weight: 400;
        color: #94a3b8;
        letter-spacing: 0.18em;
        text-transform: uppercase;
        margin: 0 0 0.85rem 0;
        line-height: 1.45;
    }
    .hc-meta {
        font-family: 'Outfit', sans-serif;
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: center;
        gap: 0.45rem 0.75rem;
        font-size: 0.78rem;
        color: #cbd5e1;
    }
    .hc-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.3rem;
        background: rgba(201, 162, 39, 0.22);
        border: 1px solid rgba(201, 162, 39, 0.5);
        color: #fef08a;
        font-size: 0.68rem;
        font-weight: 600;
        letter-spacing: 0.06em;
        padding: 0.28rem 0.7rem;
        border-radius: 999px;
    }
    .hc-section-label {
        font-family: 'Outfit', sans-serif;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #c9a227;
        margin: 0.35rem 0 0.65rem 0;
    }
    .hc-action {
        background: rgba(30, 58, 95, 0.55);
        border: 1px solid rgba(201, 162, 39, 0.3);
        border-left: 3px solid #c9a227;
        border-radius: 12px;
        padding: 1rem 1.05rem 0.85rem;
        margin-bottom: 0.45rem;
        min-height: 118px;
        box-sizing: border-box;
        transition: border-color 0.25s ease, transform 0.25s ease, box-shadow 0.25s ease;
        animation: hc-fade-up 0.6s ease-out both;
    }
    .hc-action:hover {
        border-color: rgba(201, 162, 39, 0.55);
        transform: translateY(-2px);
        box-shadow: 0 8px 18px rgba(0, 0, 0, 0.18);
    }
    .hc-action .ttl {
        font-family: 'Outfit', sans-serif;
        font-size: 1rem;
        font-weight: 600;
        color: #f8fafc;
        margin: 0 0 0.35rem 0;
    }
    .hc-action .ttl i { color: #c9a227; margin-right: 0.4rem; width: 1.1rem; }
    .hc-action .desc {
        font-family: 'Outfit', sans-serif;
        font-size: 0.82rem;
        color: #cbd5e1;
        line-height: 1.45;
        margin: 0;
    }
    .hc-research {
        font-family: 'Outfit', sans-serif;
        background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(201, 162, 39, 0.28);
        border-radius: 12px;
        padding: 1rem 1.15rem;
        margin: 1rem 0 0.85rem 0;
        animation: hc-fade-up 0.7s ease-out both;
    }
    .hc-research h3 {
        color: #fef08a;
        font-size: 0.82rem;
        font-weight: 600;
        letter-spacing: 0.1em;
        text-transform: uppercase;
        margin: 0 0 0.55rem 0;
        text-align: center;
    }
    .hc-research .title {
        color: #e2e8f0;
        font-size: 0.88rem;
        line-height: 1.55;
        text-align: center;
        margin: 0 0 0.75rem 0;
    }
    .hc-research .note {
        color: #94a3b8;
        font-size: 0.78rem;
        line-height: 1.45;
        text-align: center;
        margin: 0.55rem 0 0 0;
        padding-top: 0.55rem;
        border-top: 1px solid rgba(148, 163, 184, 0.25);
    }
    .hc-fase {
        border-radius: 8px;
        padding: 0.65rem 0.8rem;
        margin-top: 0.55rem;
        font-size: 0.8rem;
        line-height: 1.45;
        color: #e2e8f0;
    }
    .hc-fase strong { color: #ffffff; }
    .hc-fase-progetto {
        background: rgba(59, 130, 246, 0.18);
        border-left: 3px solid #60a5fa;
    }
    .hc-fase-f2 {
        background: rgba(30, 58, 95, 0.55);
        border-left: 3px solid #93c5fd;
    }
    .hc-fase-f1 {
        background: rgba(16, 185, 129, 0.14);
        border-left: 3px solid #34d399;
    }
    .hc-fase-guest {
        background: rgba(148, 163, 184, 0.16);
        border-left: 3px solid #94a3b8;
    }
    .hc-gate {
        margin: 0 0 1.25rem 0;
        padding: 1.05rem 1.15rem 1.1rem;
        border-radius: 14px;
        background: linear-gradient(145deg, rgba(30,58,95,0.72), rgba(15,23,42,0.92));
        border: 1px solid rgba(201, 162, 39, 0.38);
        border-left: 4px solid #c9a227;
        box-shadow: 0 6px 22px rgba(0,0,0,0.18);
        font-family: 'Outfit', sans-serif;
        animation: hc-fade-up 0.45s ease-out both;
    }
    .hc-gate .kicker {
        font-size: 0.68rem;
        font-weight: 650;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: #fbbf24;
        margin: 0 0 0.35rem 0;
    }
    .hc-gate .ttl {
        font-size: 1.05rem;
        font-weight: 650;
        color: #f8fafc;
        margin: 0 0 0.45rem 0;
        line-height: 1.3;
    }
    .hc-gate .s {
        font-size: 0.84rem;
        line-height: 1.5;
        color: rgba(226,232,240,0.92);
        margin: 0 0 0.65rem 0;
    }
    .hc-gate ul {
        margin: 0 0 0.65rem 0;
        padding-left: 1.15rem;
        color: #e2e8f0;
        font-size: 0.84rem;
        line-height: 1.5;
    }
    .hc-gate li { margin: 0.2rem 0; }
    .hc-gate-map {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 0.45rem;
        margin: 0 0 0.75rem 0;
    }
    @media (max-width: 720px) {
        .hc-gate-map { grid-template-columns: 1fr; }
    }
    .hc-gate-map .cell {
        background: rgba(15, 23, 42, 0.45);
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 10px;
        padding: 0.5rem 0.6rem;
    }
    .hc-gate-map .k {
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        color: #fbbf24;
        margin: 0 0 0.2rem 0;
    }
    .hc-gate-map .v {
        font-size: 0.78rem;
        line-height: 1.4;
        color: rgba(226, 232, 240, 0.92);
        margin: 0;
    }
    .hc-gate .path {
        font-size: 0.78rem;
        color: #94a3b8;
        margin: 0;
        padding-top: 0.55rem;
        border-top: 1px solid rgba(148,163,184,0.28);
        line-height: 1.45;
    }
    .hc-guides-intro {
        font-family: 'Outfit', sans-serif;
        color: #94a3b8;
        font-size: 0.85rem;
        margin: 0.25rem 0 0.75rem 0;
    }
    .hc-footer {
        font-family: 'Outfit', sans-serif;
        text-align: center;
        color: #64748b;
        font-size: 0.72rem;
        margin-top: 1.5rem;
        padding-top: 0.85rem;
        border-top: 1px solid rgba(148, 163, 184, 0.2);
    }
    @keyframes hc-fade-up {
        from { opacity: 0; transform: translateY(10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    .hc-msg-alert {
        margin: 0 0 1.15rem 0;
        padding: 1.05rem 1.15rem 0.35rem;
        border-radius: 14px;
        background: linear-gradient(165deg, rgba(30, 41, 59, 0.95) 0%, rgba(15, 23, 42, 0.98) 100%);
        border: 1.5px solid rgba(217, 115, 115, 0.65);
        animation: hc-msg-pulse 1.55s ease-in-out infinite;
    }
    .hc-msg-alert .hc-msg-title {
        font-family: 'Outfit', sans-serif;
        font-size: 1.15rem;
        font-weight: 700;
        color: #f8fafc;
        margin: 0 0 0.35rem 0;
        line-height: 1.3;
    }
    .hc-msg-alert .hc-msg-sub {
        font-family: 'Outfit', sans-serif;
        font-size: 0.88rem;
        color: #94a3b8;
        margin: 0 0 0.65rem 0;
        line-height: 1.4;
    }
    @keyframes hc-msg-pulse {
        0%, 100% {
            border-color: rgba(217, 115, 115, 0.45);
            box-shadow: 0 0 0 0 rgba(217, 115, 115, 0.15), 0 6px 18px rgba(0, 0, 0, 0.2);
        }
        50% {
            border-color: rgba(248, 113, 113, 0.95);
            box-shadow: 0 0 0 4px rgba(217, 115, 115, 0.28), 0 0 22px rgba(217, 115, 115, 0.35);
        }
    }
    @media (prefers-reduced-motion: reduce) {
        .hc-msg-alert { animation: none; border-color: rgba(248, 113, 113, 0.85); }
    }
    div[data-testid="stExpander"] {
        background: rgba(30, 58, 95, 0.4) !important;
        border: 1px solid rgba(201, 162, 39, 0.25) !important;
        border-radius: 10px !important;
    }
</style>
"""
    )


_FEATURES = (
    {
        "key": "analizzare_colloqui",
        "label": "Analizzare valutazioni SOAP",
        "icon": "microphone",
        "body": """
**Funzionalità:** raccogli e analizza valutazioni SOAP (Soggettivo, Oggettivo, Analisi, Piano) con supporto AI, per finalità di ricerca.

**Come funziona**
- Vai a **Nuovo Colloquio** e inserisci il testo della valutazione
- Anonimizzazione local-first prima dell'elaborazione AI
- L'interruttore di linguaggio (Gemini) struttura il testo; i calcoli quantitativi restano algoritmi interni su dati confermati
- Dalla **dashboard paziente** completa la **validazione cartella (SOP-003)** prima dell'uso definitivo
- Dopo l'analisi, in **Piano (P)** e nella mattonella **Prescrizione** puoi allineare terapie e indicazioni per il trattamento

**Suggerimenti:** sii dettagliato nella SOAP, verifica il consenso informato, fornisci feedback usabilità (O3).
""",
    },
    {
        "key": "identificare_codici",
        "label": "Identificare codici ICD-11",
        "icon": "qrcode",
        "body": """
**Funzionalità:** riconoscimento assistito dei codici ICD-11 per disfunzioni somatiche (obiettivo O2, concordanza ≥ 85%).

**Come funziona**
- Durante l'analisi SOAP l'AI propone codici rilevanti
- Verifica tramite API WHO dove applicabile
- In **Codici & VAS** conferma i suggerimenti e completa SOP-003
- Puoi sempre aggiungere, modificare o rimuovere codici manualmente
""",
    },
    {
        "key": "prescrizione_trattamento",
        "label": "Prescrizione e indicazioni per il trattamento",
        "icon": "prescription",
        "body": """
**Funzionalità:** scheda operativa per colleghi della stessa struttura (catalogo terapie, sedute, indicazioni), distinta dal referto SOAP completo.

**Come funziona**
1. Apri la cartella del paziente → mattonella **Prescrizione** (o **Visualizza tutto** → Modifica Prescrizione)
2. Seleziona le terapie del catalogo e, se serve, il **numero di sedute per voce**
3. In **Altre terapie** aggiungi voci fuori catalogo (es. `Idrokinesiterapia | 6`)
4. In **Indicazioni per il trattamento** trovi già gli **interventi in seduta da Piano P**; aggiungi solo note extra (precauzioni, focus, cosa evitare)
5. **Salva**, poi **Stampa / scarica PDF** della sola scheda Prescrizione (logo, sintesi clinica, terapie, indicazioni)

**Solo Valutazione (prima visita / Inquadramento):** in conferma profilo prima dell’analisi, attiva il flag **Solo Valutazione (scheda Prescrizione)**. Parte uno Step 2 dedicato che assembla la scheda da colloquio/interventi (senza codifica ICD completa). Il paziente resta in memoria: i colleghi con accesso alla cartella possono aggiornare ai controlli successivi.

**Auto-compilazione:** se nel colloquio o in P compaiono indicazioni esplicite (es. tecar, massaggio, ciclo di N sedute), puoi proporre le voci catalogo senza inventare terapie non dette.

**Attenzione:** non sostituisce la cartella SOAP né è una certificazione diagnostica; è coordinamento clinico interno.
""",
    },
    {
        "key": "creare_report",
        "label": "Creare report e PDF",
        "icon": "file-pdf",
        "body": """
**Funzionalità:** PDF per documentazione di ricerca e per passaggio operativo al collega.

**Report ricerca:** Completo, Iter terapeutico, Dettagliato, SOAP — layout professionale, metriche, dati anonimizzati, conformità privacy e protocollo.

**Scheda Prescrizione:** dalla mattonella **Prescrizione**, PDF dedicato con sintesi clinica, terapie (con sedute) e **indicazioni per il trattamento** (interventi da P + note). Ideale da condividere in struttura senza stampare tutta la SOAP.

**Caratteristiche comuni:** branding/logo utente, footer struttura, uso interno di ricerca (non prodotto commerciale di mercato).
""",
    },
    {
        "key": "generare_soap",
        "label": "Generare analisi SOAP",
        "icon": "notes-medical",
        "body": """
**Componenti SOAP**
- **S** — sintomi e percezioni riferite
- **O** — osservazioni oggettive e misurazioni
- **A** — interpretazione, disfunzioni, ICD-11
- **P** — piano: interventi in seduta, monitoraggio, follow-up (fonte anche per la Prescrizione)

**Flusso:** Nuovo Colloquio → Analizza con AI → dashboard → valida P e **Prescrizione** se serve passare il trattamento → SOP-003 → feedback (O3).
""",
    },
    {
        "key": "monitorare_followup",
        "label": "Monitorare il follow-up",
        "icon": "chart-line",
        "body": """
**Funzionalità:** dashboard evolutiva del partecipante (metriche, QR, follow-up programmati) a supporto di O1–O5.

Apri il paziente da **I Miei Pazienti**, consulta i grafici di progressione e programma i controlli previsti dal protocollo.
""",
    },
    {
        "key": "privacy_codice",
        "label": "Privacy e anonimizzazione",
        "icon": "shield-alt",
        "body": """
**Anonimizzazione local-first** su infrastruttura UE prima di qualsiasi elaborazione AI esterna.

- Codice univoco (es. P-123456) e QR per accesso rapido
- Nessun dato identificativo inviato all'AI esterna
- Conformità Art. 9(2)(i) GDPR per ricerca scientifica
""",
    },
)


class PaginaHome:
    """Hub Clinica post-login: brand, azioni rapide, contesto ricerca, guide."""

    def mostra(self):
        from core.auth import AuthManager
        from core.config import Config
        from core.database import DatabaseManager
        from ui.page_state import admin_hub_page, session_user_is_admin

        # Admin: la Home clinica non è il suo posto — hub utenti
        if session_user_is_admin():
            st.session_state.pagina_corrente = admin_hub_page()
            st.session_state.admin_inbox_tab_first = True
            st.rerun()
            return

        db = DatabaseManager(Config.DB_PATH)
        auth = AuthManager(db)
        user_sess = st.session_state.get("user")
        user_fase = None
        if user_sess and user_sess.get("user_id"):
            user_fase = auth.get_user_fase_progetto(user_sess["user_id"]) or "Fase 1"

        st.markdown(_home_styles(), unsafe_allow_html=True)

        if user_fase is None:
            fase_info = "Progetto in Fase 2 — accedi per la tua area clinica"
        elif user_fase == "Fase 2":
            fase_info = "Progetto e account in Fase 2 (validazione clinica)"
        else:
            fase_info = "Progetto in Fase 2 — account ancora in Fase 1 (sandbox)"

        st.markdown(
            f"""
<div class="hc-hero">
  <div class="hc-logo">
    <span class="hc-red">a</span><span class="hc-net">NET</span><span class="hc-red">omy</span><span class="hc-reg">®</span>
    <span class="hc-clinic">Clinic AI</span>
  </div>
  <div class="hc-underlines"><span class="u-red"></span><span class="u-blue"></span></div>
  <p class="hc-tagline">Clinical Intelligence System for Scientific Research</p>
  <div class="hc-meta">
    <span class="hc-badge">v{Config.APP_VERSION}</span>
    <span>GDPR Compliant</span>
    <span>·</span>
    <span>{fase_info}</span>
  </div>
</div>
""",
            unsafe_allow_html=True,
        )

        # Messaggi admin non letti: in evidenza subito dopo il login / home
        try:
            uid_home = (user_sess or {}).get("user_id")
            if uid_home:
                n_msg = int(auth.conta_messaggi_feedback_admin_non_letti(uid_home) or 0)
                if n_msg > 0:
                    st.markdown(
                        f"""
<div class="hc-msg-alert" role="status" aria-live="polite">
  <p class="hc-msg-title">Messaggi dall’amministratore · {n_msg} da leggere</p>
  <p class="hc-msg-sub">Apri il profilo per leggere il testo completo (documenti, fase, piano).</p>
</div>
""",
                        unsafe_allow_html=True,
                    )
                    if st.button(
                        "Apri messaggi nel profilo",
                        key="hc_apri_messaggi_admin",
                        type="primary",
                    ):
                        try:
                            from ui import layout_kit

                            layout_kit.request_profilo_nav("Dati personali")
                        except Exception:
                            pass
                        from ui.page_state import PAGINA_GESTIONE_UTENTI

                        vai_a_pagina(PAGINA_GESTIONE_UTENTI)
        except Exception:
            pass

        self._gate_documenti(auth, user_sess, user_fase)

        paziente_corrente = st.session_state.get("paziente_corrente")
        if paziente_corrente:
            st.markdown(
                '<p class="hc-section-label">Continua</p>',
                unsafe_allow_html=True,
            )
            st.markdown(
                f"""
<div class="hc-action" style="border-left-color:#38bdf8;">
  <div class="ttl"><i class="fas fa-folder-open"></i>Paziente in sessione</div>
  <p class="desc">Riprendi la cartella <strong>{paziente_corrente}</strong> senza cercarlo di nuovo.</p>
</div>
""",
                unsafe_allow_html=True,
            )
            cc1, cc2 = st.columns(2)
            with cc1:
                if st.button(
                    f"Apri dashboard {paziente_corrente}",
                    key="hc_cta_continua_paziente",
                    type="primary",
                    width="stretch",
                ):
                    naviga_dashboard_paziente(paziente_corrente)
            with cc2:
                if st.button(
                    "Nuovo colloquio su questo paziente",
                    key="hc_cta_continua_colloquio",
                    type="secondary",
                    width="stretch",
                ):
                    st.session_state.paziente_corrente = paziente_corrente
                    vai_a_pagina(PAGINA_NUOVO_COLLOQUIO)

        st.markdown('<p class="hc-section-label">Azioni rapide</p>', unsafe_allow_html=True)
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.markdown(
                """
<div class="hc-action">
  <div class="ttl"><i class="fas fa-microphone-lines"></i>Nuovo Colloquio</div>
  <p class="desc">Avvia una valutazione SOAP e l'analisi assistita.</p>
</div>
""",
                unsafe_allow_html=True,
            )
            if st.button("Apri", key="hc_cta_colloquio", type="primary", width="stretch"):
                vai_a_pagina(PAGINA_NUOVO_COLLOQUIO)
        with c2:
            st.markdown(
                """
<div class="hc-action">
  <div class="ttl"><i class="fas fa-users"></i>I Miei Pazienti</div>
  <p class="desc">Elenco partecipanti e accesso alle dashboard.</p>
</div>
""",
                unsafe_allow_html=True,
            )
            if st.button("Apri", key="hc_cta_pazienti", type="primary", width="stretch"):
                vai_a_pagina("👥 I Miei Pazienti")
        with c3:
            st.markdown(
                """
<div class="hc-action">
  <div class="ttl"><i class="fas fa-magnifying-glass"></i>Cerca avanzata</div>
  <p class="desc">QR, filtri e ricerca per codice oltre all’elenco.</p>
</div>
""",
                unsafe_allow_html=True,
            )
            if st.button("Apri", key="hc_cta_cerca", type="primary", width="stretch"):
                vai_a_pagina(PAGINA_CERCA_PAZIENTE)
        with c4:
            st.markdown(
                """
<div class="hc-action">
  <div class="ttl"><i class="fas fa-user-plus"></i>Nuovo Paziente</div>
  <p class="desc">Collega un codice clinico ai parametri di studio.</p>
</div>
""",
                unsafe_allow_html=True,
            )
            if st.button("Apri", key="hc_cta_nuovo", type="primary", width="stretch"):
                vai_a_pagina(PAGINA_NUOVO_PAZIENTE)

        self._research_banner(user_fase)

        st.markdown(
            '<p class="hc-section-label">Come funziona l’AI</p>',
            unsafe_allow_html=True,
        )
        with st.expander(
            "ETL cognitivo Gemini — non è un decisore clinico",
            expanded=False,
        ):
            st.markdown(
                """
**Interruttore di linguaggio (parsing):** il modello riceve testo **de-identificato** e propone **dati strutturati** (campi SOAP, codici classificativi, metadati serializzabili / JSON di supporto). Funzione assimilabile a estrazione-trasformazione-caricamento **cognitivo**; *non* è diagnosi autonoma né prescrizione.

**Algoritmi statistici interni:** ipotesi quantitative (es. propagazione su grafo anatomico) sono calcolate da **moduli software deterministici** su dati già persistiti; **Gemini non esegue** tali calcoli.

**Validazione cartella (SOP-003):** dalla dashboard paziente conferma di aver **verificato** che l'estrazione rifletta correttamente il caso prima della convalida in archivio e dell'uso definitivo nei flussi clinici e nella statistica interna.
                """.strip()
            )

        st.markdown('<p class="hc-section-label">Guide rapide</p>', unsafe_allow_html=True)
        st.markdown(
            '<p class="hc-guides-intro">Apri una voce per il flusso operativo e i richiami al protocollo di ricerca.</p>',
            unsafe_allow_html=True,
        )
        for feat in _FEATURES:
            with st.expander(f"{feat['label']}", expanded=False):
                st.markdown(feat["body"])

        year = date.today().year
        st.markdown(
            f'<div class="hc-footer">aNETomy® Clinic AI · Created by aNETomy® {year}</div>',
            unsafe_allow_html=True,
        )

    @staticmethod
    def _gate_documenti(auth, user, user_fase) -> None:
        if not user or user.get("ruolo") == "admin":
            return
        user_id = user.get("user_id")
        if not user_id:
            return

        ruolo = user.get("ruolo")
        nome_pagina = (
            "Il Mio Profilo"
            if ruolo in ["operatore", "supervisore"]
            else "Gestione Utenti"
        )
        dest_pagina = "👥 Gestione Utenti"

        def _vai_al_profilo_documenti() -> None:
            if ruolo == "operatore":
                st.session_state[f"profilo_nav_op_v3_{user_id}"] = "Documenti"
            elif ruolo == "supervisore":
                st.session_state[f"profilo_nav_sup_v3_{user_id}"] = "Documenti"
            st.session_state[f"contr_gdpr_inner_v3_profilo_personale_{user_id}"] = "Contratti"
            vai_a_pagina(dest_pagina)

        from html import escape

        def _render_gate_card(*, fase_label: str, mancanti: list, note: str) -> None:
            docs_html = "".join(f"<li>{escape(str(d))}</li>" for d in mancanti) if mancanti else ""
            lista = (
                f'<p class="s" style="margin-bottom:0.25rem;"><strong>Da completare ora</strong></p>'
                f"<ul>{docs_html}</ul>"
                if docs_html
                else ""
            )
            st.markdown(
                f"""
<div class="hc-gate">
  <p class="kicker">Accesso limitato · account in {escape(fase_label)}</p>
  <p class="ttl">Completa i documenti per sbloccare la piattaforma</p>
  <p class="s">
    Il sistema è organizzato in due fasi operative (assegnate dall’amministratore).
    <strong>Contratto di partecipazione</strong> e <strong>NDA</strong> sono unici: valgono per Fase&nbsp;1 e Fase&nbsp;2.
  </p>
  <div class="hc-gate-map">
    <div class="cell">
      <p class="k">Fase 1 · sandbox</p>
      <p class="v">Contratto + NDA + dichiarazione di collaborazione (sandbox / dati sintetici).</p>
    </div>
    <div class="cell">
      <p class="k">Fase 2 · ricerca</p>
      <p class="v">Stessi Contratto e NDA, più Nomina incaricato e Integrazione al Registro (Art.&nbsp;30) in GDPR e Privacy.
      Il consenso del paziente si raccoglie in App Anagrafica → Consensi (anche via portale).</p>
    </div>
  </div>
  {lista}
  <p class="s" style="margin-bottom:0.35rem;">{escape(note)}</p>
  <p class="path">
    Percorso: <strong>{escape(nome_pagina)}</strong> → <strong>Documenti</strong>
    (Contratti / GDPR e Privacy). Dopo la firma, l’accesso completo si attiva con l’approvazione admin.
  </p>
</div>
""",
                unsafe_allow_html=True,
            )
            if st.button(
                f"Vai a {nome_pagina} → Documenti",
                key=f"hc_gate_vai_profilo_{fase_label.replace(' ', '_')}",
                type="primary",
                width="stretch",
            ):
                _vai_al_profilo_documenti()
            st.stop()

        if user_fase == "Fase 1":
            cache_key = f"documenti_fase1_{user_id}"
            if cache_key not in st.session_state or time.time() - st.session_state.get(
                f"{cache_key}_time", 0
            ) > 60:
                ok, mancanti = auth.verifica_documenti_fase1(user_id)
                st.session_state[cache_key] = (ok, mancanti)
                st.session_state[f"{cache_key}_time"] = time.time()
            else:
                ok, mancanti = st.session_state[cache_key]

            if not ok:
                _render_gate_card(
                    fase_label="Fase 1",
                    mancanti=mancanti or [],
                    note=(
                        "Ora sei in Fase 1: completa gli elementi elencati sopra. "
                        "Quando passerai in Fase 2 ti saranno richiesti anche Nomina e Integrazione Art. 30."
                    ),
                )
            return

        cache_key = f"documenti_fase2_gate_{user_id}"
        if cache_key not in st.session_state or time.time() - st.session_state.get(
            f"{cache_key}_time", 0
        ) > 60:
            st_ok = auth.get_user_status_legale(user_id) == "Approved"
            st.session_state[cache_key] = st_ok
            st.session_state[f"{cache_key}_time"] = time.time()
        else:
            st_ok = st.session_state[cache_key]

        if not st_ok:
            _render_gate_card(
                fase_label="Fase 2",
                mancanti=[
                    "Contratto di partecipazione",
                    "NDA",
                    "Nomina come incaricato del trattamento",
                    "Integrazione al Registro dei Trattamenti (Art. 30)",
                ],
                note=(
                    "Ora sei in Fase 2 (ricerca): oltre a Contratto e NDA completa Nomina e Integrazione "
                    "in Documenti → GDPR e Privacy. La sola dichiarazione sandbox di Fase 1 non basta."
                ),
            )
    @staticmethod
    def _research_banner(user_fase) -> None:
        if user_fase is None:
            account_cls = "hc-fase-guest"
            account_html = (
                "<strong>Account</strong> — Accedi per vedere la <strong>tua</strong> fase operativa "
                "(Fase 1 o Fase 2), assegnata dall'amministratore."
            )
        elif user_fase == "Fase 2":
            account_cls = "hc-fase-f2"
            account_html = (
                "<strong>Il tuo profilo:</strong> <strong>Fase 2</strong> "
                "(validazione clinica — stessi requisiti di consenso e GDPR del progetto)."
            )
        else:
            account_cls = "hc-fase-f1"
            account_html = (
                "<strong>Il tuo profilo:</strong> <strong>Fase 1 (sandbox)</strong> — demo e dati sintetici; "
                "per l'AI in sandbox non è richiesto il consenso informato come in Fase 2. "
                "Il passaggio a <strong>Fase 2</strong> è deciso dall'amministratore sul tuo utente."
            )

        html = f"""
<div class="hc-research">
  <h3>Progetto di ricerca scientifica</h3>
  <p class="title">
    «Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata
    della valutazione medico/fisioterapica basata sul metodo SOAP e sulla codifica ICD-11,
    con anonimizzazione local-first dei dati sensibili»
  </p>
  <div class="hc-fase hc-fase-progetto">
    <strong>FASE 2 — Validazione clinica (progetto):</strong>
    fase corrente dello studio con consensi informati, trattamento dati reali e documentazione GDPR
    (nomina / registro) secondo protocollo.
  </div>
  <div class="hc-fase {account_cls}">{account_html}</div>
  <p class="note">
    Questo è un progetto di ricerca scientifica pura.
    <strong style="color:#e2e8f0;">Non è un prodotto commerciale</strong> pronto per il mercato.
    I dati sono trattati esclusivamente per finalità di ricerca nel rispetto del protocollo.
  </p>
</div>
"""
        st.markdown("\n".join(line.lstrip() for line in html.splitlines()), unsafe_allow_html=True)
