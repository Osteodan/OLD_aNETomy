# -*- coding: utf-8 -*-
import json
from core.soap_browser_path import (
    browser_response_usable_for_accept,
    browser_storia_has_stub_frammenti,
    browser_s_under_extracted,
    map_browser_json_to_app_risultato,
)

good = (
    '{"analisi_soap":{"subjective":{"descrizione_sintomi":'
    '"Viene per dolore spalla destra e cervicale.",'
    '"storia_clinica":"APR ok"},'
    '"objective":{"segni_clinici":"","osservazioni_esame":[]},'
    '"assessment":{},"plan":{}},"classificazione_icd":[]}'
)
m = map_browser_json_to_app_risultato(json.loads(good))
g = "paziente con dolore spalla e cervicale " * 20
print("usable", browser_response_usable_for_accept(m, grezzo_chars=len(g)))
print("under", browser_s_under_extracted(m, grezzo_chars=len(g)))
print("stub", browser_storia_has_stub_frammenti(m))
print("ds", len(m["analisi_soap"]["subjective"]["descrizione_sintomi"]), "g", len(g))
print("sc", repr(m["analisi_soap"]["subjective"]["storia_clinica"]))
