# -*- coding: utf-8 -*-
"""
Genera i PDF per PROMPT_AI_SUMMARY e PROMPT_ORGANIZATION_REPORT.
Uso: python scripts/create_pdf_prompt_docs.py
"""
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
os.chdir(PROJECT_ROOT)


def create_html_from_markdown(md_path, html_path, page_title="Document"):
    """Converte il file Markdown in HTML con stile adatto alla stampa PDF."""
    import markdown
    with open(md_path, 'r', encoding='utf-8') as f:
        md_content = f.read()
    html_body = markdown.markdown(
        md_content,
        extensions=['extra', 'nl2br', 'tables']
    )
    full_html = _html_template(page_title, html_body)
    os.makedirs(os.path.dirname(html_path) or '.', exist_ok=True)
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(full_html)
    return html_path


def _html_template(page_title, body_content):
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{page_title}</title>
    <style>
        @page {{ size: A4; margin: 2cm; }}
        body {{
            font-family: 'Segoe UI', 'Calibri', Arial, sans-serif;
            line-height: 1.5;
            max-width: 900px;
            margin: 0 auto;
            padding: 20px;
            color: #333;
            font-size: 10pt;
        }}
        h1 {{
            color: #2c3e50;
            border-bottom: 3px solid #3498db;
            padding-bottom: 10px;
            page-break-after: avoid;
            font-size: 20pt;
        }}
        h2 {{
            color: #34495e;
            margin-top: 22px;
            border-bottom: 2px solid #ecf0f1;
            padding-bottom: 5px;
            page-break-after: avoid;
            font-size: 14pt;
        }}
        h3 {{ color: #7f8c8d; margin-top: 16px; page-break-after: avoid; font-size: 12pt; }}
        h4 {{ color: #95a5a6; margin-top: 12px; font-size: 11pt; }}
        table {{
            border-collapse: collapse;
            width: 100%;
            margin: 12px 0;
            page-break-inside: avoid;
            font-size: 9pt;
        }}
        th, td {{ border: 1px solid #ddd; padding: 6px 8px; text-align: left; }}
        th {{ background-color: #3498db; color: white; font-weight: bold; }}
        tr:nth-child(even) {{ background-color: #f8f9fa; }}
        code {{ background-color: #f4f4f4; padding: 2px 5px; border-radius: 3px; font-family: Consolas, monospace; font-size: 9pt; }}
        pre {{ background-color: #f4f4f4; padding: 12px; border-radius: 5px; overflow-x: auto; page-break-inside: avoid; font-size: 8pt; border: 1px solid #ddd; }}
        pre code {{ background: none; padding: 0; }}
        blockquote {{ border-left: 4px solid #3498db; margin: 12px 0; padding-left: 16px; color: #555; }}
        ul, ol {{ margin: 10px 0; padding-left: 28px; }}
        li {{ margin: 4px 0; }}
        hr {{ border: none; border-top: 2px solid #ecf0f1; margin: 20px 0; }}
        strong {{ color: #2c3e50; font-weight: bold; }}
        a {{ color: #3498db; text-decoration: none; }}
        .page-break {{ page-break-before: always; }}
        @media print {{ body {{ max-width: 100%; padding: 0; }} h1, h2, h3 {{ page-break-after: avoid; }} table, pre {{ page-break-inside: avoid; }} }}
    </style>
</head>
<body>
{body_content}
</body>
</html>
"""


def create_pdf_from_html(html_path, pdf_path):
    """Converte HTML in PDF (xhtml2pdf, weasyprint o pdfkit)."""
    with open(html_path, 'r', encoding='utf-8') as f:
        html_content = f.read()
    try:
        from xhtml2pdf import pisa
        with open(pdf_path, 'w+b') as out_file:
            status = pisa.CreatePDF(html_content, dest=out_file, encoding='utf-8')
        if not status.err:
            print(f"  PDF creato: {pdf_path}")
            return True
    except Exception as e:
        print(f"  xhtml2pdf: {e}")
    try:
        from weasyprint import HTML
        HTML(filename=os.path.abspath(html_path)).write_pdf(pdf_path)
        print(f"  PDF creato (weasyprint): {pdf_path}")
        return True
    except Exception:
        pass
    try:
        import pdfkit
        pdfkit.from_string(html_content, pdf_path, options={'page-size': 'A4', 'encoding': 'UTF-8', 'margin-top': '2cm', 'margin-bottom': '2cm', 'margin-left': '2cm', 'margin-right': '2cm'})
        print(f"  PDF creato (pdfkit): {pdf_path}")
        return True
    except Exception:
        pass
    return False


def main():
    html_dir = os.path.join(PROJECT_ROOT, "docs", "export_html")
    pdf_dir = os.path.join(PROJECT_ROOT, "docs", "export_pdf")
    os.makedirs(html_dir, exist_ok=True)
    os.makedirs(pdf_dir, exist_ok=True)

    jobs = [
        (os.path.join(PROJECT_ROOT, "PROMPT_AI_SUMMARY.md"), "PROMPT_AI_SUMMARY", "Prompt AI – Contenuto e struttura (aNETomy)"),
        (os.path.join(PROJECT_ROOT, "docs", "PROMPT_ORGANIZATION_REPORT.md"), "PROMPT_ORGANIZATION_REPORT", "Report organizzazione prompt (aNETomy)"),
    ]

    for md_path, base_name, title in jobs:
        if not os.path.exists(md_path):
            print(f"File non trovato: {md_path}")
            continue
        html_path = os.path.join(html_dir, base_name + ".html")
        pdf_path = os.path.join(pdf_dir, base_name + ".pdf")
        print(f"Elaborazione: {base_name}...")
        create_html_from_markdown(md_path, html_path, page_title=title)
        if not create_pdf_from_html(html_path, pdf_path):
            print(f"  Fallback: apri {html_path} e Stampa > Salva come PDF.")
        print()

    print("Operazione completata.")


if __name__ == "__main__":
    main()
