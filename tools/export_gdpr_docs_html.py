# -*- coding: utf-8 -*-
"""
Rigenera gli HTML per documentazione GDPR e privacy:
- Markdown → HTML (stile stampa) in docs/export_gdpr_zip/ e docs/export_html/
- Copia template HTML legali da templates/pdf_legali/ in docs/export_gdpr_zip/

Uso: python tools/export_gdpr_docs_html.py
"""
import os
import shutil
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
os.chdir(PROJECT_ROOT)

from create_pdf_report_sicurezza import create_html_from_markdown  # noqa: E402

EXPORT_GDPR = os.path.join(PROJECT_ROOT, "docs", "export_gdpr_zip")
EXPORT_HTML = os.path.join(PROJECT_ROOT, "docs", "export_html")
TEMPLATES_LEGALI = os.path.join(PROJECT_ROOT, "templates", "pdf_legali")

MD_JOBS = [
    ("MANUALE_GESTIONE_PRIVACY_ANETOMY.md", "Manuale Gestione Privacy - aNETomy"),
    ("PRESENTAZIONE_FLUSSO_DATI_REVISIONE_TECNICA.md", "Presentazione flusso dati - aNETomy"),
    ("GUIDA_SINTETICA_GDPR_ANETOMY.md", "Guida sintetica GDPR - aNETomy"),
    ("GERARCHIA_UTENTI_E_PERMESSI.md", "Gerarchia utenti e permessi - aNETomy"),
    (os.path.join("docs", "ARCHITETTURA_APP_ANAGRAFICA.md"), "Architettura App Anagrafica - aNETomy"),
    (os.path.join("docs", "DPIA_MODELLO_COMPILABILE_TITOLARE.md"), "Modello DPIA compilabile (Art. 35) - aNETomy"),
    (os.path.join("docs", "CODE_PRIVACY_COHERENCE.md"), "Coerenza documentazione privacy e codice - aNETomy"),
    (os.path.join("docs", "REPORT_ALLINEAMENTO_EDPB_ANETOMY.md"), "Report allineamento EDPB ricerca - aNETomy"),
    (os.path.join("docs", "MAPPING_EDPB_202601_ANETOMY.md"), "Mapping linee guida EDPB - aNETomy"),
    (os.path.join("docs", "SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md"), "SOP aggiornamento informativa privacy (versione) - aNETomy"),
    (os.path.join("docs", "GUIDA_TS_E_FSE_ANAGRAFICA.md"), "Guida TS e FSE anagrafica - aNETomy"),
    (os.path.join("docs", "BACKUP_CRON_VPS.md"), "Backup cron e VPS - aNETomy"),
]


def main():
    os.makedirs(EXPORT_GDPR, exist_ok=True)
    os.makedirs(EXPORT_HTML, exist_ok=True)

    for rel_md, title in MD_JOBS:
        md_path = os.path.join(PROJECT_ROOT, rel_md)
        if not os.path.isfile(md_path):
            print(f"SKIP (non trovato): {md_path}")
            continue
        base = os.path.splitext(os.path.basename(rel_md))[0] + ".html"
        for out_dir in (EXPORT_GDPR, EXPORT_HTML):
            html_path = os.path.join(out_dir, base)
            create_html_from_markdown(md_path, html_path, page_title=title)
            print(f"OK {html_path}")

    if os.path.isdir(TEMPLATES_LEGALI):
        for name in os.listdir(TEMPLATES_LEGALI):
            if not name.lower().endswith(".html"):
                continue
            src = os.path.join(TEMPLATES_LEGALI, name)
            dst = os.path.join(EXPORT_GDPR, name)
            shutil.copy2(src, dst)
            print(f"COPY template -> {dst}")
    else:
        print(f"SKIP templates: {TEMPLATES_LEGALI}")

    print("Fatto.")


if __name__ == "__main__":
    main()
