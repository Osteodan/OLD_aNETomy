# Export documenti GDPR (HTML)

Questa cartella contiene **copie statiche** in HTML dei documenti privacy e dei template legali, utili per pacchetti di conformità o revisione senza aprire l’IDE.

## Rigenerazione

Dalla root del progetto:

```bash
python tools/export_gdpr_docs_html.py
```

Lo script:

1. Converte in HTML (stile coerente con `tools/create_pdf_report_sicurezza.py`) i file Markdown elencati nello script, inclusi Manuale, Presentazione, Guida sintetica, Gerarchia utenti e `docs/ARCHITETTURA_APP_ANAGRAFICA.md`.
2. Copia da `templates/pdf_legali/` tutti i file `.html` (incluse informative, modulo consenso, nomine, contratti) così restano **allineati** ai template usati dall’app per la generazione PDF.

Dopo modifiche a `MANUALE_*.md` o ai template in `templates/pdf_legali/`, rieseguire il comando prima di distribuire lo zip.

Per una **checklist pre-audit** (documentazione, query SQL, VPS): vedi **`docs/AUDIT_READINESS.md`**.

## Nota

Il file `PROGETTO_RICERCA_COMPLETO_PARTNER.html`, se presente, non è generato automaticamente dallo script: va aggiornato manualmente o rimosso se obsoleto.
