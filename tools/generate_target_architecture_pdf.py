"""
Genera PDF: albero target architettura + elenco pagine (Clinica, Anagrafica, Portale, HTTP).
Uso (dalla root del progetto):
  python tools/generate_target_architecture_pdf.py
  python tools/generate_target_architecture_pdf.py --out percorso/custom.pdf
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_OUT = ROOT / "docs" / "anetomy_albero_target_architettura.pdf"


def _esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def build_story():
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "H1",
        parent=styles["Heading1"],
        fontSize=16,
        spaceAfter=12,
        textColor=colors.HexColor("#1e3a5f"),
    )
    h2 = ParagraphStyle(
        "H2",
        parent=styles["Heading2"],
        fontSize=12,
        spaceBefore=14,
        spaceAfter=8,
        textColor=colors.HexColor("#0f172a"),
    )
    body = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        alignment=TA_JUSTIFY,
    )
    small = ParagraphStyle(
        "Small",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.grey,
    )
    mono = ParagraphStyle(
        "Mono",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=7,
        leading=8.5,
        leftIndent=0,
    )

    story = []
    story.append(Paragraph(_esc("aNETomy — Albero target architettura"), h1))
    story.append(
        Paragraph(
            _esc(
                f"Documento generato automaticamente il {datetime.now().strftime('%Y-%m-%d %H:%M')} — "
                "Struttura proposta (interfaces / application / domain / infrastructure) e inventario pagine Streamlit + gate HTTP."
            ),
            small,
        )
    )
    story.append(Spacer(1, 0.4 * cm))

    # --- Elenco pagine ---
    story.append(Paragraph(_esc("1. Elenco di tutte le pagine (interfacce utente)"), h2))

    pages_clinica = """
    <b>App Clinica</b> (streamlit run app.py — chiave menu o routing dedicato)
    <br/>• Login (schermata iniziale, non in sidebar)
    <br/>• Home — 🏠 Home
    <br/>• I Miei Pazienti — 👥 I Miei Pazienti
    <br/>• Nuovo Paziente — 👤 Nuovo Paziente
    <br/>• Cerca Paziente — 🔍 Cerca Paziente
    <br/>• Nuovo Colloquio — 🎙️ Nuovo Colloquio
    <br/>• Dashboard Paziente — 📊 Dashboard Paziente (navigazione dedicata da ricerca / elenco)
    <br/>• Gestione Utenti — 👥 Gestione Utenti
    <br/>• Backup — 💾 Backup
    <br/>• Gestione Apprendimenti — 📚 Gestione Apprendimenti
    <br/>• Dashboard Compliance — 🛡️ Dashboard Compliance
    <br/>• Gestione Fasi — 🔬 Gestione Fasi
    <br/>• Statistiche (analisi / sistema) — Statistiche
    """

    pages_anagrafica = """
    <b>App Anagrafica</b> (streamlit run app_anagrafica.py)
    <br/>• Login Anagrafica
    <br/>• Home — 🏠 Home
    <br/>• Elenco pazienti — 👥 Elenco pazienti
    <br/>• Nuovo paziente — ➕ Nuovo paziente
    <br/>• Sistema FSE — 📤 Sistema FSE (ex Coda FSE)
    <br/>• Fatturazione — 💶 Fatturazione
    <br/>• Sistema TS — 📡 Sistema TS
    <br/>• <i>Dettaglio paziente</i> — vista da stato (<code>dettaglio_codice_paziente</code>), non voce menu separata
    """

    pages_portale = """
    <b>Portale paziente</b> (flussi URL nell&apos;app Anagrafica)
    <br/>• Portale Launcher (token)
    <br/>• Portale PIN (impostazione / verifica)
    <br/>• Area portale paziente (viste dopo autenticazione token/PIN)
    """

    pages_http = """
    <b>HTTP / FastAPI</b> (api/main.py — gate accesso)
    <br/>• Pagina gate login e redirect verso app Streamlit Clinica/Anagrafica con session token
    """

    note_legacy = """
    <b>Nota codice</b>: esiste la classe <code>PaginaColloquiVecchia</code> in <code>ui/pages.py</code> (legacy);
    non risulta nel dizionario <code>pagine</code> di <code>app.py</code> — non conteggiata come pagina menu attiva.
    """

    for block in (pages_clinica, pages_anagrafica, pages_portale, pages_http, note_legacy):
        story.append(Paragraph(block, body))
        story.append(Spacer(1, 0.25 * cm))

    story.append(PageBreak())
    story.append(Paragraph(_esc("2. Albero target (directory logica)"), h2))
    story.append(
        Paragraph(
            _esc(
                "Convenzioni: page.py = entry Streamlit sottile; application/ = use case senza UI; "
                "infrastructure/ = DB, file, API esterne, PDF engine; domain/ = regole e tipi."
            ),
            body,
        )
    )
    story.append(Spacer(1, 0.3 * cm))

    tree = r"""
anetomy/
├── domain/
├── application/
├── infrastructure/
├── interfaces/
│   ├── streamlit/
│   │   ├── clinic/
│   │   │   ├── shell/                 (app_shell, routing, CSS globale)
│   │   │   └── pages/
│   │   │       ├── login/
│   │   │       ├── home/
│   │   │       ├── patient_create/
│   │   │       ├── patient_search/
│   │   │       ├── patient_mine/
│   │   │       ├── colloquio/
│   │   │       ├── dashboard_paziente/
│   │   │       │   ├── soap/
│   │   │       │   ├── analisi/
│   │   │       │   ├── codici_icd_osics/
│   │   │       │   ├── metriche_vitali/
│   │   │       │   ├── hrv/
│   │   │       │   ├── myoton/
│   │   │       │   ├── ptf_rete/
│   │   │       │   ├── tart_ds_tp/
│   │   │       │   ├── stabilometria/
│   │   │       │   ├── scale_valutazione/
│   │   │       │   ├── referti_documenti/
│   │   │       │   ├── laboratorio/
│   │   │       │   ├── condivisione_accesso/
│   │   │       │   ├── paziente_scheda/
│   │   │       │   └── reingegnerizzazione_bridge/
│   │   │       ├── admin_users/
│   │   │       ├── admin_backup/
│   │   │       ├── admin_learning/
│   │   │       ├── admin_compliance/
│   │   │       ├── admin_phases/
│   │   │       └── admin_statistics/
│   │   ├── anagrafica/
│   │   │   ├── shell/
│   │   │   └── pages/
│   │   │       ├── login/
│   │   │       ├── home/
│   │   │       ├── patient_list/
│   │   │       ├── patient_create/
│   │   │       ├── patient_detail/
│   │   │       ├── fse_queue/
│   │   │       ├── billing/
│   │   │       ├── ts_system/
│   │   │       └── portale/           (launcher, pin, home)
│   │   └── shared/                    (page_state, components, pdf_flowables, ...)
│   └── http/                          (FastAPI gate oggi; routers API domani)
├── packages/features/                 (soap_validator, red_flags, ... — gia' features/)
└── clinical_dialogue_core/
"""
    story.append(Preformatted(tree.strip("\n"), mono))
    story.append(Spacer(1, 0.4 * cm))
    story.append(
        Paragraph(
            _esc(
                "Eliminare a refactoring completato le copie monolitiche in root "
                "(dashboard.py, pages_management.py) mantenendo solo il percorso canonico sotto interfaces/streamlit/ "
                "(oggi ui/)."
            ),
            body,
        )
    )

    # --- Sezione marketing: tier e entitlement (core/product_entitlements.py) ---
    from core.product_entitlements import TIER_ORDER, tier_matrix_rows

    story.append(PageBreak())
    story.append(Paragraph(_esc("3. Livelli prodotto (marketing) e entitlement"), h2))
    story.append(
        Paragraph(
            _esc(
                "Le funzionalità possono essere offerte in pacchetti progressivi (Base → Studio → Completa). "
                "Il codice usa chiavi stabili in ENTITLEMENT_MIN_TIER; allineare le voci al foglio di lavoro commerciale. "
                "Override installazione: variabile d'ambiente ANETOMY_PRODUCT_TIER; oppure secrets Streamlit product.tier; "
                "oppure flag utente product_tier (Gestione Utenti)."
            ),
            body,
        )
    )
    story.append(Spacer(1, 0.2 * cm))
    story.append(
        Paragraph(
            _esc("Ordine tier: " + " < ".join(TIER_ORDER)),
            small,
        )
    )
    story.append(Spacer(1, 0.35 * cm))

    matrix = [["Entitlement (chiave)", "Tier minimo"]] + [list(r) for r in tier_matrix_rows()]
    tbl = Table(matrix, colWidths=[10.5 * cm, 4.2 * cm], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 7),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 0.3 * cm))
    story.append(
        Paragraph(
            _esc(
                "Nota: la copia annotata (es. «2.pdf») va allineata manualmente a queste chiavi in ENTITLEMENT_MIN_TIER "
                "oppure si aggiungono nuove righe al dict in core/product_entitlements.py."
            ),
            small,
        )
    )
    return story


def main() -> int:
    p = argparse.ArgumentParser(description="Genera PDF albero target + elenco pagine")
    p.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="Percorso file PDF di output",
    )
    args = p.parse_args()
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title="aNETomy — Albero target architettura",
    )
    doc.build(build_story())
    print(f"PDF creato: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
