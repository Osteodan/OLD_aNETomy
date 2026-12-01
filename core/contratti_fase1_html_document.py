"""
HTML per lettura in-app di Contratto co-sviluppo e NDA, stile simile all'informativa paziente.

Il PDF generato da ReportLab è l'unica fonte del testo: il Contratto disciplina **Fase 1 e Fase 2**
(co-sviluppo, accettazione anticipata Fase 2, ricerca continuativa, ecc.); l'NDA copre la partecipazione al progetto.
Qui il testo viene estratto con pypdf e mostrato in area scrollabile. Non richiede streamlit[pdf] / streamlit-pdf.
"""
from __future__ import annotations

import html
import io
import re
from typing import Any, Dict, Optional


def _wrap_legal_scrollable(inner_body: str) -> str:
    style = """
    <style>
    * { box-sizing: border-box; }
    body { margin: 0; padding: 12px 14px; background: #fff; -webkit-text-size-adjust: 100%; }
    .leg-container {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
      font-size: 15px; line-height: 1.6; color: #1a1a1a; max-width: 100%;
    }
    .leg-pre {
      margin: 0; padding: 0; white-space: pre-wrap; word-wrap: break-word;
      text-align: justify; font-family: inherit; font-size: inherit; line-height: inherit;
    }
    .leg-note {
      font-size: 0.88rem; color: #555; margin-bottom: 10px; padding: 8px 10px;
      background: #f3f4f6; border-radius: 6px; border-left: 3px solid #2563eb;
    }
    </style>
    """
    return (
        "<!DOCTYPE html><html><head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5">'
        + style
        + "</head><body>"
        '<div class="leg-container">'
        '<div class="leg-note">Lettura a schermo: stesso testo del PDF ufficiale generato dall’app. '
        "Per il procedimento basta questa lettura integrale; il download PDF sotto è solo facoltativo (stampa/archivio personale).</div>"
        + inner_body
        + "</div></body></html>"
    )


def _pdf_bytes_to_readable_html(pdf_bytes: Optional[bytes]) -> str:
    if not pdf_bytes:
        return _wrap_legal_scrollable("<p>Impossibile generare il testo del documento.</p>")
    try:
        from pypdf import PdfReader
    except ImportError:
        return _wrap_legal_scrollable(
            "<p>Installa <code>pypdf</code> per la lettura integrata del testo.</p>"
        )
    reader = PdfReader(io.BytesIO(pdf_bytes))
    parts = []
    for page in reader.pages:
        t = page.extract_text()
        if t:
            parts.append(t)
    full = "\n\n".join(parts)
    # rimuovi ripetizioni data/ora di stampa nel footer PDF
    full = re.sub(r"\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}\s*", "", full)
    full = re.sub(r"[ \t]+\n", "\n", full)
    full = full.strip()
    if not full:
        return _wrap_legal_scrollable("<p>Nessun testo estraibile dal PDF.</p>")
    escaped = html.escape(full)
    inner = f'<pre class="leg-pre">{escaped}</pre>'
    return _wrap_legal_scrollable(inner)


def get_contratto_co_sviluppo_html_document(
    user_data: Optional[Dict[str, Any]] = None,
    dati_compilati: Optional[Dict[str, Any]] = None,
) -> str:
    from ui.components import UIComponents

    pdf_b = UIComponents._genera_contratto_pdf(user_data, dati_compilati)
    return _pdf_bytes_to_readable_html(pdf_b)


def get_nda_fase1_html_document(user_data: Optional[Dict[str, Any]] = None) -> str:
    from ui.components import UIComponents

    pdf_b = UIComponents._genera_nda_pdf(user_data)
    return _pdf_bytes_to_readable_html(pdf_b)


def get_readable_html_from_pdf_bytes(pdf_bytes: Optional[bytes]) -> str:
    """HTML scrollabile da bytes PDF (GDPR, allegati, ecc.) — stesso rendering dei contratti."""
    return _pdf_bytes_to_readable_html(pdf_bytes)
