# Indice locale ICD-11 MMS (inglese)

## Cosa serve

1. PDF ufficiale **print** WHO: `ICD-11-MMS-en.pdf` (cartella tipo `print-ICD-11-MMS-en`).
2. Python con **pypdf**: `pip install pypdf` (in `requirements.txt`).

## Generare il CSV

```bash
python tools/build_icd11_mms_en_index.py --pdf "C:/Users/TUO_UTENTE/Downloads/print-ICD-11-MMS-en/ICD-11-MMS-en.pdf"
```

**Output:** `data/classifications/icd11_mms_en.csv`  
Percorso alternativo: variabile d’ambiente `ANETOMY_ICD11_MMS_EN_CSV` (vedi `core/config.py`).

> **Nota:** Lo script `build_icd11_mms_index.py` (SQLite + PyMuPDF) è un’alternativa; il flusso principale in app usa il **CSV** tramite `core/icd11_mms_local_lookup.py`.

## Uso in codice

```python
from core.icd11_mms_local_lookup import get_icd11_mms_local_lookup

look = get_icd11_mms_local_lookup()
if look.is_available():
    print(look.search("bruxism", 10))
    print(look.get_exact("DA0E.7"))
```

In **Streamlit** (Codici & VAS → aggiungi codice) compare la sezione **Ricerca rapida — ICD-11 MMS (tabella locale)** quando il CSV esiste.

## Licenza e attribuzione

Il contenuto ICD-11 è di proprietà **WHO** (licenza indicata nel PDF). Non ridistribuire il CSV o il PDF senza rispettare [ICD-11 license](https://icd.who.int/en/docs/ICD11-license.pdf). Uso in software conforme a tale licenza.
