# Report Varianti File

Report storico (generatore `tools/audit_varianti_file.py` ritirato nella purge strangler; vedi `docs/SOAP_STRANGLER_PURGE.md`).

- Moduli canonici con varianti: **12**
- File variante trovati: **16**

## core/informativa_paziente.py
- Canonico presente: **SI**
- Varianti:
  - `core/informativa_paziente-Laptop_Osteodan.py`

## core/pdf_generator_reportlab.py
- Canonico presente: **SI**
- Varianti:
  - `core/pdf_generator_reportlab-Laptop_Osteodan.py`

## core/privacy_anonymizer.py
- Canonico presente: **SI**
- Varianti:
  - `core/privacy_anonymizer-Laptop_Osteodan.py`

## models/analisi.py
- Canonico presente: **SI**
- Varianti:
  - `models/analisi-Laptop_Osteodan.py`

## models/colloqui.py
- Canonico presente: **SI**
- Varianti:
  - `models/colloqui-Laptop_Osteodan.py`

## models/pazienti.py
- Canonico presente: **SI**
- Varianti:
  - `models/pazienti-Laptop_Osteodan.py`

## models/tart.py
- Canonico presente: **SI**
- Varianti:
  - `models/tart-Laptop_Osteodan.py`

## services/gemini_service.py
- Canonico presente: **SI**
- Varianti:
  - `services/gemini_service-Laptop_Osteodan.py`

## services/who_service.py
- Canonico presente: **SI**
- Varianti:
  - `services/who_service-STUDIO.py`

## ui/dashboard.py
- Canonico presente: **SI**
- Varianti:
  - `ui/dashboard-Laptop_Osteodan.py`
  - `ui/dashboard-STUDIO.py`

## ui/pages.py
- Canonico presente: **SI**
- Varianti:
  - `ui/pages-Laptop_Osteodan-Laptop_Osteodan.py`
  - `ui/pages-Laptop_Osteodan.py`
  - `ui/pages-STUDIO.py`

## ui/pages_anagrafica.py
- Canonico presente: **SI**
- Varianti:
  - `ui/pages_anagrafica-Laptop_Osteodan-2.py`
  - `ui/pages_anagrafica-Laptop_Osteodan.py`

## Azione consigliata

1. Confrontare ogni variante con il file canonico.
2. Portare eventuali differenze utili nel file canonico.
3. Solo dopo verifica test, archiviare/eliminare le varianti.
