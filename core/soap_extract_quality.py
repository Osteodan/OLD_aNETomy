# -*- coding: utf-8 -*-
"""Post-process deterministici: completezza e precisione estrazione colloquio → SOAP.

Regole generali (tutti i colloqui), senza tuning ad hoc per singola seduta:
- A: ipotesi solo se ancorate a termini presenti in S+O (o marcatore «da confermare»).
- Imaging / referti in O → rimossi da O (restano in S).
- S motivo: inventario domini + prosa riparata + HPI/path/lateralità da grezzo.
- Formato S: lead breve (motivo) + elenco ``- Label:`` per dominio.
- Anti-stub etichettato; mai arricchire S da dump SOAP organizzato.
- APR: atomi clinici, lateralità su interventi, no mashup.
- Fattori: voce paziente only (no leak piano/esame); un fattore/evento per ``-``
  (liste virgola → atomi; etichette «Per la X:» restano sede→fattori).
- Orchestratore: ``finalizza_subjective_s_completezza`` (no LLM, single pass).
- A allineata al canone S (filo rosso / problemi).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_IMAGING = re.compile(
    r"(?i)\b(?:"
    r"eco(?:graf\w*)?|ecografia|r\.?\s*m\.?\s*n\.?|rmn|risonanza|"
    r"radiograf\w*|rx\b|tac\b|tc\b|tc\s*/\s*rm|"
    r"referto\s+(?:di\s+)?(?:eco|rm|rx|tac)|"
    r"esito\s+(?:di\s+)?(?:eco|rm|rx|tac)"
    r")\b"
)

_RX_TOKEN_CLINICO = re.compile(
    r"(?i)\b(?:"
    r"ginocchi\w*|anca|lombar\w*|cervical\w*|dorsal\w*|sacr\w*|sacroiliac\w*|"
    r"spalla|gomito|polso|mano|piede|caviglia|coscia|gamba|alluce|"
    r"menisc\w*|lca|lcl|lcm|legament\w*|tendin\w*|borsit\w*|capsul\w*|"
    r"radicol\w*|sciatic\w*|ernia|protrus\w*|artros\w*|miofascial\w*|"
    r"tunnel\s+carpale|cuffia|rotator\w*|vertigin\w*|cefalea|emicran\w*|"
    r"dolore|rigidit\w*|limitazion\w*|infiammazion\w*|edema|gonfiore"
    r")\b"
)

_RX_DA_CONFERMARE = re.compile(
    r"(?i)\b(?:da\s+confermare|da\s+escludere|sospett[ao]|possibil\w*|probabil\w*|dd\b|diagnosi\s+differenziale)\b"
)

_RX_SINTOMO_LETTERALE = re.compile(
    r"(?i)^(?:dolore|fastidio|formicolio|gonfiore|rigidit[aà]|limitazione)\b"
    r"(?:\s+(?:al|alla|ai|alle|del|della|dei|delle|in|sul|sulla))?\s+"
    r"[\w\s]{0,40}$"
)


def _blob_so(soap: Dict[str, Any]) -> str:
    parts: List[str] = []
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    for k in (
        "descrizione_sintomi",
        "storia_clinica",
        "anamnesi_remota",
        "iter_recente",
        "esami",
        "fattori_aggravanti",
        "fattori_allevianti",
    ):
        v = sub.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(str(x) for x in v if str(x).strip())
    for k in (
        "osservazioni_esame",
        "segni_clinici",
        "limitazioni_funzionali",
        "note",
        "osservazioni",
    ):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(str(x) for x in v if str(x).strip())
    return " ".join(parts).lower()


def _tokens_clinici(text: str) -> set[str]:
    return {m.group(0).lower() for m in _RX_TOKEN_CLINICO.finditer(text or "")}


def _ipotesi_ancorata(ip: str, so_blob: str, so_tokens: set[str]) -> bool:
    s = str(ip or "").strip()
    if not s or len(s) < 8:
        return False
    # Sintomo letterale senza nosologia → non è ipotesi A
    if _RX_SINTOMO_LETTERALE.match(s) and not _RX_DA_CONFERMARE.search(s):
        return False
    ip_tokens = _tokens_clinici(s)
    if not ip_tokens:
        # Ipotesi senza token anatomico noto: tieni solo se «da confermare» ed è breve
        return bool(_RX_DA_CONFERMARE.search(s)) and len(s) <= 80
    # Almeno un token clinico dell'ipotesi deve comparire in S+O
    if ip_tokens & so_tokens:
        return True
    # Fallback: sottostringa significativa (≥5) presente nel blob S+O
    for tok in sorted(ip_tokens, key=len, reverse=True):
        if len(tok) >= 5 and tok in so_blob:
            return True
    return False


def filtra_ipotesi_assessment_ancorate(soap: Dict[str, Any]) -> int:
    """Rimuove ipotesi A non supportate da materiale in S+O. Ritorna n. scartate."""
    if not isinstance(soap, dict):
        return 0
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return 0
    raw = ass.get("ipotesi_diagnostiche")
    if not isinstance(raw, list) or not raw:
        return 0
    so_blob = _blob_so(soap)
    so_tokens = _tokens_clinici(so_blob)
    kept: List[Any] = []
    dropped = 0
    for item in raw:
        if isinstance(item, dict):
            text = str(
                item.get("testo") or item.get("ipotesi") or item.get("descrizione") or ""
            ).strip()
            if _ipotesi_ancorata(text, so_blob, so_tokens):
                kept.append(item)
            else:
                dropped += 1
            continue
        s = str(item or "").strip()
        if _ipotesi_ancorata(s, so_blob, so_tokens):
            kept.append(s)
        else:
            dropped += 1
    ass["ipotesi_diagnostiche"] = kept
    return dropped


def _e_riga_imaging_referto(s: str) -> bool:
    """True se la riga è referto/imaging anamnestico (va in S, non in O)."""
    t = str(s or "").strip()
    if not t or not _RX_IMAGING.search(t):
        return False
    # Reperto fisico che cita «ecografia» solo per confronto raro → tieni se c'è palpazione/ROM
    if re.search(r"(?i)\b(?:palpazion\w*|rom\b|grado|trigger|test\s+di)\b", t):
        return False
    return True


def _pulisci_lista_o_imaging(val: Any) -> Any:
    if isinstance(val, list):
        return [x for x in val if str(x or "").strip() and not _e_riga_imaging_referto(str(x))]
    if isinstance(val, str) and val.strip():
        sep = "\n" if "\n" in val else "; "
        lines = [ln.strip() for ln in re.split(r"[\n;]+", val) if ln.strip()]
        kept = [ln for ln in lines if not _e_riga_imaging_referto(ln)]
        return sep.join(kept)
    return val


def rimuovi_imaging_da_objective(soap: Dict[str, Any]) -> int:
    """Toglie da O frasi tipiche di eco/RM/RX (devono restare in S esami)."""
    if not isinstance(soap, dict):
        return 0
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return 0
    n = 0
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali", "note", "osservazioni"):
        before = obj.get(key)
        after = _pulisci_lista_o_imaging(before)
        if after != before:
            obj[key] = after
            n += 1
    return n


# --- APR / anamnesi patologica: mashup, frammenti, lateralità -----------------

# Solo etichette APR/comorbidità (SOAP_211 mash). NON evoluzione/motivazioni/esami:
# altrimenti peel + atom-split rovinano prosa longitudinale in storia_clinica.
_RX_APR_HEADER = re.compile(
    r"(?i)^(?:anamnesi\s+patologica(?:\s+e\s+comorbidit[aà]|\s+remota)?|"
    r"comorbidit[aà](?:\s+e\s+terapia(?:\s+cronica)?)?)\b"
)

# Spezza fatti clinici distinti incollati nello stesso bullet/riga.
# Soft starters: case-insensitive. Eventi clinici: solo se capitalizzati
# (nuovo atomo) — evita split mid-frase su «per distacco/ricostruzione».
# Timing mid-frase: SOLO se capitalizzato («…fa Molti anni fa…»);
# mai su minuscolo («terapista molti anni fa» → un solo atomo).
_RX_APR_ATOM_SPLIT = re.compile(
    r"(?<=[a-zàèéìòù0-9\)\.])\s+(?=(?:"
    r"(?i:Presenta\b|"
    r"Soffre\b|"
    r"Risolto\b|"
    r"Per\s+il\s+problema\b|"
    r"Diagnosticate?\b|"
    r"Senza\s+dolore|"
    r"Ha\s+provato|"
    r"Ha\s+sofferto|"
    r"Ha\s+sperimentato|"
    r"Ha\s+iniziato(?:\s+un)?|"
    r"Ha\s+intrapreso(?:\s+un)?|"
    r"Ha\s+effettuato(?:\s+un)?|"
    r"Provando\s+(?:due\s+|dei\s+|un\s+)?"
    r"(?:bite|device|apparecchi)|"
    r"Con\s+terapia|"
    r"Tiroidectom\w*|"
    r"Euthyrox|Eutirox|Levotirox\w*|"
    r"Endometriosi|"
    r"Emicrania|"
    r"Sottopost[ao]|"
    r"Operat[aoe]\s+(?:per|di|due)|"
    r"Diagnosi\s+di|"
    r"Infiltrazion\w*|"
    r"Fisioterap\w*|"
    # Qualificatori sintomatici interi (mai spezzare «Soprattutto|durante»)
    r"(?:Soprattutto|In\s+particolare|Principalmente)\s+"
    r"(?:durante|al|all['\u2019]|di\s+notte|a\s+riposo)"
    r")"
    r"|"
    # Timing capitalizzato = nuovo atomo (non mid-frase minuscolo)
    r"(?:Molti\s+anni\s+fa|"
    r"Circa\s+(?:\w+\s+)?(?:anni|mesi|settimane)\s+fa|"
    r"(?:Uno|Due|Tre|Quattro|Cinque|Sei|Sette|Otto|Nove|Dieci|\d+)\s+"
    r"(?:anni|mesi|settimane)\s+fa)"
    r"|"
    # Evento clinico capitalizzato = inizio fatto successivo
    r"(?:Distacco|Distorsione|Lesione|Frattura|Trauma|Contusione|Commozione|"
    r"Capsulite|"
    r"Digrignament\w*|Bruxism\w*|"
    r"Nevrit\w*|Neurit\w*|"
    r"Intervent[io](?:\s+chirurgic\w*|/\s*protesi\w*)?|"
    r"Protesi|Artroscopia|Pulizia(?:/\s*artroscopia)?|"
    r"Ematoma|PSA|Terapia\s+farmacologica|Cardioaspirina|"
    r"Un\s+incidente|Incidente\b|"
    r"Intorno\s+ai|"
    r"Coxartrosi|"
    r"Patologia\s+(?:piede|ginocchio|spalla|anca|mano)|"
    # Bite / device / uso (nuovo atomo capitalizzato o soft starter)
    r"Utilizza\b|Usa\s+(?:un\s+)?bite|Uso\s+(?:di\s+)?(?:un\s+)?bite|"
    r"Ha\s+ripreso\s+(?:l['\u2019])?uso\s+(?:di\s+)?(?:un\s+)?bite|"
    r"Il\s+paziente\s+ha\s+ripreso"
    r")"
    r")\b)"
)

# Timing come nuovo atomo solo dopo punteggiatura (non mid-frase).
_RX_APR_ATOM_SPLIT_TEMPORAL = re.compile(
    r"(?<=[.!?])\s+(?=(?:"
    r"(?i:Molti\s+anni\s+fa|"
    r"Circa\s+(?:\w+\s+)?(?:anni|mesi|settimane)\s+fa|"
    r"(?:Uno|Due|Tre|Quattro|Cinque|Sei|Sette|Otto|Nove|Dieci|\d+)\s+"
    r"(?:anni|mesi|settimane)\s+fa"
    r")"
    r")\b)"
)

# Frammenti inventati/troncati o sintomi orfani non da APR.
_RX_APR_DROP = re.compile(
    r"(?i)^(?:"
    r"(?:molti|alcuni|vari|parecchi)\s+anni(?:\s+fa)?(?:\s*\([^)]*\))?|"
    r"(?:uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|\d+)\s+"
    r"(?:anni|mesi|settimane)(?:\s+fa)?|"
    r"circa(?:\s+(?:\w+\s+)?(?:anni|mesi|settimane)(?:\s+fa)?)?|"
    r"diagnosticat\w*\s+in\s+precedenza\.?|"
    r"non\s+specificat\w*\.?|"
    r"nessun[aoe]?\s+specificat\w*\.?|"
    r"non\s+ricostruit\w*\.?|"
    r"n/?d\.?|"
    r"prima\s+di\s+questo\s+evento\.?|"
    r"prima\s+dell['\u2019]?\s*intervent\w*(?:\s+(?:al|alla|all['\u2019]|del|della))?\s*\)?|"
    r".*?\(\s*prima\s+dell['\u2019]?\s*intervent\w*(?:\s+(?:al|alla|all['\u2019]|del))?\s*\)?|"
    r"senza\s+dolore\s+articolar\w*|"
    # Orphan negation-only APR stub (843-class): keep «Calcificazioni…, senza intervento».
    r"senza\s+intervento\.?|"
    r"nessun\s+intervento\.?|"
    r"non\s+operat[oa]\.?|"
    r".*?\bintervent\w*\s+(?:al|alla|all['\u2019]|del|della)\s*\)?\s*|"
    # Vague unspecified fracture stub (844/153-class) — lean drop, no inventiva.
    # Live leak: «Fratture pregressa (non specificate)» (singular + parens).
    r"frattur[ae]\s+pregress[aei]?\s*"
    r"[\(\[]?\s*(?:non\s+(?:meglio\s+)?)?specificat\w*\s*[\)\]]?\.?|"
    r"frattur[ae]\s*"
    r"[\(\[]?\s*(?:non\s+(?:meglio\s+)?)?specificat\w*\s*[\)\]]?\.?|"
    r"frattur[ae]\s+pregress[aei]?\s*"
    r"(?:senza\s+(?:sede|localizzazion\w*|distretto)|"
    r"di\s+sede\s+(?:non\s+)?specificat\w*)\.?|"
    # Intensificatore orfano o timing/sintomo puro (→ S, non APR)
    r"soprattutto|in\s+particolare|principalmente|"
    r"(?:soprattutto|in\s+particolare|principalmente)\s+"
    r"(?:durante\s+(?:il\s+)?sonno|all['\u2019]?addormentamento|"
    r"al\s+risveglio(?:\s+mattutin\w*)?|di\s+notte|a\s+riposo|"
    r"in\s+posizione\s+seduta|in\s+piedi)|"
    r"durante\s+(?:il\s+)?sonno|"
    r"al\s+risveglio(?:\s+mattutin\w*)?"
    r")\.?\s*$"
)

# Verbo ausiliario / azione senza complemento («Ha effettuato», «Ha subito»).
_RX_APR_VERB_SENZA_OGGETTO = re.compile(
    r"(?i)^(?:ha|hanno|è|sono)\s+"
    r"(?:effettuato|subito|avuto|iniziato|intrapreso|provato|ricevuto|"
    r"soffert[oa]|sperimentato|eseguito|fatto)\.?$"
)

# Intervento/chirurgia nudo senza sede/procedura («Ha subito un intervento»).
# Keep when anatomy/procedure complement is present («… all'anca», «… di miomi»).
_RX_APR_BARE_SURGERY = re.compile(
    r"(?i)^(?:"
    r"(?:ha|hanno|è|sono)\s+(?:subito|effettuato|avuto|eseguito|fatto)\s+"
    r"(?:un[oa]?\s+|degli\s+|dei\s+|delle\s+)?"
    r"(?:intervent[oi]|operazion\w*|chirurgi[ae])"
    r"(?:\s+chirurgic\w*)?|"
    r"(?:è\s+stato\s+|sono\s+stat[ei]\s+)?"
    r"(?:sottopost[oaie]\s+a\s+)?"
    r"(?:un[oa]?\s+|degli\s+|dei\s+|delle\s+)?"
    r"(?:intervent[oi]|operazion\w*|chirurgi[ae])"
    r"(?:\s+chirurgic\w*)?|"
    r"(?:operat[oaie]|è\s+stato\s+operat[oa]|sono\s+stat[ei]\s+operat[ei])"
    r")\.?$"
)

# Coda purpose orfana («Per problemi cervicali…» senza verbo/evento).
_RX_APR_PURPOSE_ORFANO = re.compile(
    r"(?i)^per\s+(?:problemi?|il\s+problema|la\s+problematica)\b"
)

# Apertura a metà frase / participio (frammento da split mashup, non atomo APR).
# Es. «Culminato con la caduta…», «Seguito da fisioterapia…», «A seguito della quale…».
_RX_APR_MID_SENTENCE_OPEN = re.compile(
    r"(?i)^(?:"
    r"culminat[oaie]\b|"
    r"seguit[oaie]\s+(?:da|dal|dalla|dallo|dai|dagli|dalle|con)\b|"
    r"precedut[oaie]\s+(?:da|dal|dalla|dallo|dai|dagli|dalle)\b|"
    r"causat[oaie]\s+(?:da|dal|dalla|dallo|dai|dagli|dalle)\b|"
    r"determinat[oaie]\s+(?:da|dal|dalla|dallo)\b|"
    r"associat[oaie]\s+(?:a|ad|al|alla|allo|ai|agli|alle|con)\b|"
    r"aggravat[oaie]\s+(?:da|dal|dalla|dallo)\b|"
    r"conclus[oaie]\s+(?:con|da|dal|dalla)\b|"
    r"a\s+seguito\s+(?:di\s+cui|della\s+qual[ei]|del\s+qual[ei]|dei\s+quali)\b|"
    r"in\s+seguito\s+(?:a\s+cui|alla\s+qual[ei]|al\s+qual[ei])\b|"
    r"dopo\s+(?:di\s+(?:che|cui)|le\s+quali|i\s+quali|la\s+qual[ei]|il\s+qual[ei])\b|"
    r"per\s+cui\s+(?:ha|è|sono|fu|venne)\b"
    r")"
)

# Leak dialogo / meta logistica (non fatto clinico APR).
_RX_APR_META_DIALOGUE = re.compile(
    r"(?i)(?:"
    r"\bconosciut[oa]\s+(?:il\s+)?terapista\b|"
    r"\bha\s+conosciuto\s+(?:il\s+)?terapista\b|"
    r"\bproject\s+management\b|"
    r"\besame\s+di\s+certificazione\b|"
    r"\bnon\s+attendibile\b|"
    r"\bnon\s+ricostruit"
    r")"
)

# Esito terapeutico orfano senza soggetto («Risolto con…» / «Risolto in tre giorni»).
_RX_APR_ORPHAN_RISOLTO = re.compile(
    r"(?i)^(?:è\s+stat[oaie]\s+)?risolt[oaie]\s+"
    r"(?:con\b|in\s+(?:\d+|un[oa]?|due|tre|quattro|cinque|sei|sette|otto|nove|dieci)\s+"
    r"(?:giorn|settiman|mes)\w*)"
)
_RX_APR_SOGGETTO_RISOLTO = re.compile(
    r"(?i)\b(?:"
    r"vertigin|dizziness|cefale|emicran|dolor|alg|sintom|episod|"
    r"maless|crisi|quadro|condizione|patolog|sindrome|fastidio|"
    r"instabilit|formicol|parestes|nausea|vomito|sciatic|lombalg|cervicalg"
    r")\w*\b"
)

# Gerundio / participio appeso senza complemento («… riportando», «… riportando un»).
_RX_APR_HANGING_GERUND = re.compile(
    r"(?i)\b(?:riportando|causando|provocando|subendo|presentando|"
    r"accusando|lamentando)(?:\s+un[oa]?)?\.?$"
)

# Coda troncata tipica ASR/LLM («… con una possibile.», «… Un.»).
_RX_APR_HANGING_INCOMPLETE = re.compile(
    r"(?i)(?:"
    r"\bcon\s+una?\s+possibil\w*\.?$|"
    r"\bpossibil\w*\.?$|"
    r"\bun[oa]?\s*\.?$|"
    r"\buna?\s*\.?$"
    r")"
)

# Timing + gerundio incompleto («Due anni fa cadendo lateralmente»).
# Richiede cue temporale: evita drop di proposizioni valide («sollevando un peso…»).
_RX_APR_TIMING_GERUND_ORFANO = re.compile(
    r"(?i)^(?:circa\s+)?(?:\d+|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
    r"molti|alcuni)\s+(?:anni|mesi|settimane)\s+fa\s+"
    r"(?:cadendo|cascando|correndo|camminando|piegandosi)\b"
    r"(?:\s+\w+){0,6}\.?$"
)

# Anatomia / sede orfana («cervicale», «e cervicale»).
_RX_APR_ANATOMY_ORFANO = re.compile(
    r"(?i)^(?:e\s+)?(?:la\s+|il\s+|lo\s+|l['\u2019]\s*)?"
    r"(?:cervicale|lombare|dorsale|spalla|ginocchio|fianco|caviglia|piede|"
    r"gomito|polso|mano|anca|stomaco)\.?$"
)

# Coda mashup «… (altro centro) e cervicale» / «… osteopatico e cervicale».
_RX_APR_STRIP_TRAILING_ANATOMY_GLUE = re.compile(
    r"(?i)(?:\s*\)\s*|\s+)"
    r"e\s+(?:la\s+|il\s+)?"
    r"(?:cervicale|lombare|dorsale|spalla|ginocchio|fianco|stomaco)\s*\.?\s*$"
)

# Congiunzione temporale che incolla due eventi APR distinti.
_RX_APR_SPLIT_E_RECENTEMENTE = re.compile(
    r"(?<=[a-zàèéìòù0-9\)])\s+e\s+recentemente\s+",
    re.IGNORECASE,
)

# Coda sintomatica incollata dopo un fatto APR (con o senza capitalizzazione).
_RX_APR_STRIP_TRAILING_SINTOMO = re.compile(
    r"(?i)\s+"
    r"(?:(?:soprattutto|in\s+particolare|principalmente)\s+)?"
    r"(?:durante\s+(?:il\s+)?sonno|all['\u2019]?addormentamento|"
    r"al\s+risveglio(?:\s+mattutin\w*)?)\s*\.?\s*$"
)

# Prep/luogo appesso a fine bullet («… intervento al», «… ipertermia … presso»).
_RX_APR_HANGING_PREP = re.compile(
    r"(?i)\b(?:al|alla|all['\u2019]|del|della|dell['\u2019]|di|sul|sulla|"
    r"presso|da|dal|dalla|verso)\s*\)?\s*$"
)


# Fatto clinico APR (corpus-general): serve a distinguere atomi validi da dialogo puro.
_RX_APR_CLINICAL_FACT = re.compile(
    r"(?i)\b(?:"
    # traum* covers trauma/traumi/traumatico (plural cranial family)
    r"traum|frattur|contusion|distorsion|lesione|commozione|distacco|"
    r"intervent|protesi|artroscopia|arthroscop|operat|chirurg|\w*ectom|"
    r"asportazion|miom|fibrom(?!ialg)|"
    r"digrignament|bruxism|bite|"
    r"nevrit|neurit|"
    r"capsulite|coxartrosi|artros|osteoarthr|"
    r"patologia|diagnosi|"
    r"terapia\s+farmacolog|euthyrox|eutirox|cardioaspirin|ace[- ]?inibitor|"
    r"tiroid|ematoma|hematoma|haematoma|psa\b|"
    r"incident|caduta|ernia|scolios|"
    r"protrus\w*|herniat\w*|epifis\w*|epiphys\w*|"
    r"infiltrazion|fisioterap|"
    r"\brmn?\b|\brx\b|\btac\b|\beco(?:graf\w*)?\b|risonanza|radiograf|"
    # Comorbidità brevi ammesse come atomo APR monouso
    r"ipertens|diabet|ipercolesterol|asma|allerg|emicran|"
    r"fibromialg|osteoporos|celiach|endometriosi|ipotiroid|ipertiroid|"
    r"metformin|jardiance"
    r")\w*\b"
)

# Dialogo / opinione / logistica di seduta (mai in anamnesi SOAP).
_RX_APR_DIALOGUE_GLUE = re.compile(
    r"(?i)(?:"
    r"\bnoi\s+ci\s+eravamo\b|"
    r"\bsecondo\s+me\b|"
    r"\bparliamo\s+di\b|"
    r"\bvuoi\s+questa\b|"
    r"\bquesta\s+questa\s+terapia\b|"
    r"\bmi\s+sono\s+fatt[ao]\b|"
    r"\bper\s+cui\s+vuoi\b|"
    r"\bche\s+proprio\s+stat[oa]\b|"
    r"\bdove\s+per[oò]\b|"
    r"\bquindi\s+(?:ora|parliamo|le\s+passo)\b|"
    r"\b(?:le\s+)?passo\s+le\s+immagini\b|"
    r"\bti\s+(?:mando|invio)\b|"
    r"\bappuntament\w*\b|"
    r"\bci\s+vediamo\b|"
    r"\bora\s+le\s+passo\b|"
    r"\bdiciamo\b|"
    r"\bproblematica\s+pregressa\b|"
    r"\bper\s+cui\s+vuoi\s+questa\b"
    r")"
)

# Inizio coda dialogo dopo fatto clinico (anche starter capitalizzati di turno parlato).
_RX_APR_DIALOGUE_TAIL_START = re.compile(
    r"(?i)(?:"
    r"\s+(?:Ah|Eh|Uhm|Ok)\s+(?:il\s+|la\s+)?(?:referto|CD|RMN?|eco(?:graf\w*)?)\b|"
    r"\s+(?:No|S[iì])\s*,?\s+(?:il\s+|la\s+)?(?:referto|CD|RMN?|eco(?:graf\w*)?)\b|"
    r"\s+(?:Noi\s+ci\s+eravamo|Secondo\s+me|Parliamo\s+di|Dove\s+per[oò]|"
    r"Quindi\s+(?:ora|parliamo|le\s+passo)|Mi\s+sono\s+fatt|"
    r"Che\s+proprio\s+stat|Allora\s+(?:ora|le\s+passo)|"
    r"Per[oò]\s+secondo\s+me)\b|"
    r"\s+(?:le\s+)?passo\s+le\s+immagini\b|"
    r"\s+diciamo\b"
    r").*$"
)

# Truncazione ASR a fine bullet («… dischetto c», «… bite Dove però il»)
_RX_APR_TRUNCATED_TAIL = re.compile(
    r"(?i)\s+(?!dx\b|sx\b|rm\b|rx\b|cd\b|psa\b|lca\b|mtp\b)"
    r"[a-zàèéìòù]{1,2}\s*$"
)


def _e_dialogo_apr_puro(t: str) -> bool:
    """True se l'atomo è solo dialogo/opinione/logistica, senza fatto clinico APR."""
    s = re.sub(r"\s+", " ", str(t or "").strip()).strip(" -•*;,.")
    if not s:
        return True
    has_fact = bool(_RX_APR_CLINICAL_FACT.search(s))
    # Deixis ASR in APR (838-class) — even when a clinical lemma is present:
    # «Quello destro di meno perché è stato operato», «Questo è quello operata
    # sui tendini», «Naso rotto e che ci ho avuto però ematoma…».
    if re.match(r"(?i)^(?:quello|questa|questo|quella)\b", s) and re.search(
        r"(?i)(?:"
        r"\bdi\s+meno\b|"
        r"perch[eé]\s+[eè]\s+stat[oa]\s+operat|"
        r"\bquello\s+operat|"
        r"operat[oa]\s+sui\s+tendin|"
        r"[eè]\s+quello\s+operat"
        r")",
        s,
    ):
        return True
    if re.search(
        r"(?i)(?:\be\s+che\s+ci\s+ho\s+avuto\s+per[oò]\b|"
        r"^naso\s+rott[oa].{0,40}\bche\s+ci\s+ho\s+avuto\b)",
        s,
    ):
        return True
    if _RX_APR_DIALOGUE_GLUE.search(s) and not has_fact:
        return True
    if re.match(
        r"(?i)^(?:che|quindi|per[oò]|allora|mah|beh|noi|io|dove)\b",
        s,
    ) and not has_fact:
        return True
    if re.search(r"(?i)\b(?:passo\s+le\s+immagini|appuntament|ci\s+vediamo)\b", s):
        return True
    if re.search(r"(?i)\bsecondo\s+me\b", s) and not has_fact:
        return True
    # Run-on parlato senza lemma clinico (ASR grezzo)
    if (
        not has_fact
        and len(s) > 60
        and re.search(
            r"(?i)\b(?:questa\s+terapia|mi\s+sono|per\s+cui|diciamo|vuoi)\b",
            s,
        )
    ):
        return True
    return False


# Dump dialogo / logistica ASR in Subjective S (non fatto clinico paziente).
# Corpus-general: marker operatore, timestamp turno, mash ASR, volgarità ASR.
_RX_S_TIMESTAMP = re.compile(
    r"(?i)(?:^|[\s\[\(,;])\d{1,2}:\d{2}(?::\d{2})?(?=(?:\s|[\]\)\.,;:]|$))"
)
_RX_S_VULGAR_ASR = re.compile(
    r"(?i)(?:\bfrattura\s+del\s+cazzo\b|\bcazzo\b|\bmerda\b|\bstronz\w*\b)"
)
# Token ASR concatenati (es. ubriacaallucinante…, stregadolorino).
_RX_S_ASR_GLUE_TOKEN = re.compile(
    r"(?i)([\"'«]?)([A-Za-zÀ-ÿ]{16,})([\"'»]?)"
)
_S_ASR_GLUE_STEMS = (
    "ubriac",
    "allucin",
    "durezz",
    "strega",
    "dolorin",
    "barcoll",
    "sbarell",
    "pienadi",
    "aria",
    "raschiara",
    "tiratas",
    "capsulit",
    "mening",
    "spada",
)
# Mash ASR clinicamente nonsenso (corpus-general, non pezza paziente).
_RX_S_ASR_MASH_PHRASE = re.compile(
    r"(?i)(?:"
    r"\bmanipolazioni\s+anali\b|"
    r"\braschiara\b|"
    r"\btiratas\w*\b|"
    r"sensazione\s+di\s+[\"'«]?raschiara[\"'»]?"
    r")"
)
_RX_S_DIALOGUE_DUMP = re.compile(
    r"(?i)(?:"
    r"\bdischetto\b|"
    r"\b(?:le\s+)?passo\s+le\s+immagini\b|"
    r"\bsenza\s+che\s+(?:li|le)\s+copio\b|"
    r"\bcome\s+va\s+digrigno\b|"
    r"\bdove\s+per[oò]\b|"
    r"\bquindi\s+(?:ora\s+)?le\s+passo\b|"
    r"\bquindi\s+sto\b|"
    r"\bma\s+veramente\s+io\b|"
    r"\bio\s+che\s+(?:facevo|faccio)\b|"
    r"\bnoi\s+ci\s+(?:siamo|eravamo)\s+conosciut|"
    r"\[(?:Paziente|Terapista|Medico|Operatore)\]|"
    r"\buna\s+cosa\s*,\s*la\s+masticazione\s+come\s+va\b|"
    r"\bok\s+senza\s+che\b|"
    r"\be\s+non\s+so\s+se\s+ha\s+visto\b|"
    r"\btutte\s+e\s+due\s+ok\b|"
    r"\bc['\u2019]?ho\s+delle\s+delle\b|"
    r"\bparliamo\s+di\b|"
    r"\bci\s+vediamo\b|"
    r"\bappuntament\w*\b|"
    r"\bti\s+(?:mando|invio)\b|"
    # Voce operatore / intake ASR (audit 471–475 / 476–479)
    r"\bquindi\s+io\s+vedo\b|"
    r"\bio\s+vedo\s+che\b|"
    r"\bc['\u2019]?hai\s+le\s+dolor|"
    r"\boggi\s+ho\s+visitat|"
    r"\bmi\s+spiega\s+adesso\b|"
    r"\bintanto\s+velocemente\b|"
    r"\bsono\s+veramente\s+fatte\s+tutte\b|"
    r"\bno\s+et[aà]\s+e\s+peso\b|"
    r"\bquadro\s+di\s+accesso\b|"
    r"\baltezza\s+\d|"
    r"\bpeso\s+\d{2,3}(?:[,.]\d+)?\s*ok\b|"
    r"\bquesta\s+[eè]\s+la\s+massima\s+mobilit|"
    r"\bpartiamo\s+(?:partiamo|prima\s+di\s+tutto)\b|"
    r"\banalisi\s+ortopedica\s+di\s+tutti\b|"
    r"\bho\s+visto\s+che\s+si\s+[eè]\s+toccat|"
    r"\bper\s+la\s+mia\s+facciata\b|"
    r"\bfrattura\s+del\s+cazzo\b|"
    r"\bappare\s+una\s+componente\s+degenerativa\b"
    r")"
)
# Coda dialogo incollata dopo fatto clinico (taglia da qui a fine clausola).
_RX_S_DIALOGUE_DUMP_TAIL = re.compile(
    r"(?i)(?:\s*[;,]?\s+|\s+)(?:"
    r"Dove\s+per[oò]\b|"
    r"Quindi\s+(?:ora\s+)?le\s+passo\b|"
    r"Quindi\s+sto\b|"
    r"Quindi\s+io\s+vedo\b|"
    r"ma\s+veramente\s+io\b|"
    r"io\s+che\s+(?:facevo|faccio)\b|"
    r"io\s+vedo\s+che\b|"
    r"Altezza\s+\d|"
    r"Questa\s+[eè]\s+la\s+massima\s+mobilit|"
    r"Quadro\s+di\s+accesso\b|"
    r"Per[oò]\s+non\s+si\s+sta\s+ripristinando\b|"
    r"Una\s+cosa\s*,\s*la\s+masticazione\s+come\s+va\b|"
    r"Per[oò]\s+quando\s+noi\s+ci\b|"
    r"\[(?:Paziente|Terapista|Medico|Operatore)\]|"
    r"Ok\s+senza\s+che\b|"
    r"E\s+non\s+so\s+se\s+ha\s+visto\b|"
    r"Allora\s+(?:io\s+ho|ora\s+le)\b|"
    r"Oggi\s+ho\s+visitat|"
    r"Mi\s+spiega\s+adesso\b|"
    r"Ho\s+visto\s+che\s+si\s+[eè]\s+toccat"
    r").*$"
)


def _strip_asr_glue_tokens(text: str) -> str:
    """Rimuove token ASR concatenati; lascia prosa clinica contigua."""

    def _repl(m: re.Match) -> str:
        tok = m.group(2) or ""
        low = tok.lower()
        hits = sum(1 for s in _S_ASR_GLUE_STEMS if s in low)
        # Lunghi glue (22+) o ≥2 stem clinici fusi → drop
        if len(tok) >= 22 or hits >= 2 or (hits >= 1 and len(tok) >= 16):
            return " "
        return m.group(0)

    out = _RX_S_ASR_GLUE_TOKEN.sub(_repl, str(text or ""))
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    out = re.sub(r"(?i)\bcome\s+se\s+fosse\s*[,.]?\s*", " ", out)
    out = re.sub(r"[\"'«»]{2,}", "", out)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,;")
    return out


def testo_e_dump_dialogo_asr_s(text: str) -> bool:
    """True se il pezzo è (o contiene) dump dialogo/logistica ASR non clinico."""
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return False
    if _RX_S_VULGAR_ASR.search(s):
        return True
    if _RX_S_DIALOGUE_DUMP.search(s):
        return True
    # Timestamp ASR di turno (MM:SS) → dump dialogico
    if _RX_S_TIMESTAMP.search(s):
        return True
    # Domanda operatore nuda / turno parlato senza lemma clinico forte
    if re.search(r"(?i)\bcome\s+va\b.{0,40}\?", s) and not _RX_APR_CLINICAL_FACT.search(
        s
    ):
        return True
    # Solo mash ASR glue senza lemma clinico chiaro
    for m in _RX_S_ASR_GLUE_TOKEN.finditer(s):
        tok = m.group(2) or ""
        low = tok.lower()
        hits = sum(1 for st in _S_ASR_GLUE_STEMS if st in low)
        if len(tok) >= 20 or hits >= 2 or (hits >= 1 and len(tok) >= 16):
            # Se il pezzo è quasi solo il mash → dump
            rest = (s[: m.start()] + s[m.end() :]).strip(" ,;\"'«»")
            if len(rest) < 28 and not _RX_APR_CLINICAL_FACT.search(rest):
                return True
    return False


# Lead telegrafico ASR (apertura grezzo / domanda operatore) — non è dump
# «completo» ma non va glueato davanti all'inventario HPI (rianalisi ripetuta).
_RX_S_TELEGRAPHIC_ASR_LEAD = re.compile(
    r"(?i)(?:"
    r"\bda\s+quanto\s+tempo\b|"
    r"\bpartiamo\s+dal\b|"
    r"\bquindi\s+(?:cervicale|lombare|sto|io)\b|"
    r"(?<![.!?]\s)Da\s+(?:quanto|quando)\b"
    r")"
)


def lead_s_e_telegraphic_asr_mash(text: str) -> bool:
    """
    True se il lead S è un frammento telegrafico ASR (non prosa clinica).

    Tipico: apertura grezzo «Con dolori… quindi cervicale… Da quanto tempo…»
    che supera ``testo_e_dump_dialogo_asr_s`` (ha lemmi clinici) ma non va
    prepended all'inventario in anti-shrink / S-completezza rebuild.

    Non flaggare prosa HPI legittima «Ha ripreso attività in palestra, con
    insorgenza… al ginocchio» (usata dal seed inventario post-#34).
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return False
    if _RX_S_TELEGRAPHIC_ASR_LEAD.search(s):
        return True
    # palestra+ginocchio solo se telegrafico ASR (no narrativo «Ha ripreso»)
    if re.search(r"(?i)\bpalestra\b.{0,80}\bginocch", s):
        if not re.search(
            r"(?i)ha\s+ripreso|ripresa\s+(?:dell['\u2019]?\s*)?attivit",
            s,
        ):
            return True
    # Run-on senza punteggiatura + connettivi dialogo
    if len(s) >= 90 and not re.search(r"[.!?]", s):
        if re.search(r"(?i)\b(?:quindi|per[oò]|allora)\b", s):
            return True
    return False



# Atomi HPI telegrafici tipici del seed inventario (anti-shrink rebuild).
# Lookahead sul periodo: non consumarlo, altrimenti atomi consecutivi
# («dolore notturno. limitazione…») contano come 1 soli (buco 594).
_RX_S_INVENTORY_TELEGRAPHIC_ATOM = re.compile(
    r"(?i)(?:^|[.!?]\s+)(?:"
    r"dopo\s+incidente|"
    r"dolore\s+notturno|"
    r"limitazione\s+dei\s+movimenti\s+del\s+capo|"
    r"con\s+insorgenza(?:/peggioramento)?|"
    r"con\s+peggioramento\b"
    r")(?=\s*[.]|$)"
)

_RX_S_NARRATIVE_CLINICAL_LEAD = re.compile(
    r"(?i)^(?:il\s+paziente|la\s+paziente|viene\s+per|si\s+presenta|"
    r"lamenta|riferisce|il\s+motivo)"
)

_RX_S_SOFT_CLINICAL_ATOM = re.compile(
    r"(?i)\b(?:dolor|cervic|lombar|ginocch|spalla|mastic|mano|anca|"
    r"palestra|limitazione|formicol|parestes)"
)


def inventory_seed_e_telegraphic_mash(text: str) -> bool:
    """
    True se la S ricostruita da inventario è mash di atomi telegrafici.

    Tipico post-#34 (lead ASR già scartato): «…dopo incidente. dolore notturno.
    limitazione…» o «Ha ripreso… palestra. con insorgenza/peggioramento…».
    Non è prosa canone; anti-shrink deve ripulire o rifiutare il rebuild.
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return False
    if re.search(
        r"(?i)(?:^|[.!?]\s+)dopo\s+incidente\.\s+"
        r"(?:dolore\s+notturno|limitazione)",
        s,
    ):
        return True
    if re.search(
        r"(?i)\b(?:palestra|allenamento|attivit[aà]\s+sportiva)\.\s+"
        r"con\s+(?:insorgenza|peggioramento)",
        s,
    ):
        return True
    atoms = _RX_S_INVENTORY_TELEGRAPHIC_ATOM.findall(s)
    return len(atoms) >= 2


def s_e_telegraphic_soft_mash(text: str) -> bool:
    """
    True se S è mush «morbido» post-retry (594-style) non coperto dagli atomi HPI.

    Casi: dump inventario capitalizzato (quasi tutte frasi <48, nessuna ≥80);
    glue minuscolo dopo periodo su frasi telegrafiche; lista di frasi ultramicro.

    Non flagga prosa inventario/canone con clausole lunghe («Riferisce inoltre…»,
    HPI cervicale multi-clausola) né lead narrativo («Il paziente…» / «Viene per…»).
    Né prosa ricca demashata (~1.5–3.5k) con sole glue minuscole post-periodo
    (248: demash 2084→2059 poi mash_abort falso su lower_joins).
    """
    raw = str(text or "")
    s = re.sub(r"\s+", " ", raw.strip())
    if not s or len(s) < 40:
        return False
    # Bullet clinici strutturati (- Dominio:) non sono mash inventario
    if re.search(r"(?m)^\s*-\s+\S", raw) and raw.count("\n-") >= 1:
        return False
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    short = sum(1 for p in parts if len(p) < 48)
    longish = sum(1 for p in parts if len(p) >= 80)
    avg = (sum(len(p) for p in parts) / max(1, len(parts))) if parts else 0.0
    narrative = bool(_RX_S_NARRATIVE_CLINICAL_LEAD.search(s))
    # Rich clinical prose: long clauses and/or narrative lead — not soft mash.
    rich_prose = bool(
        longish >= 1
        or (len(s) >= 500 and avg >= 55)
        or (narrative and len(s) >= 200 and avg >= 45)
    )
    lower_joins = len(re.findall(r"[.!?]\s+[a-zàèéìòù]", s))
    if lower_joins >= 2 and not rich_prose:
        # Glue minuscolo alone only flags telegraphic/short-clause dumps.
        return True
    if len(parts) >= 4 and not narrative:
        # Dump telegrafico: maggioranza frasi corte, zero prosa lunga
        if (
            short >= 3
            and longish == 0
            and (short / len(parts)) >= 0.65
        ):
            clin = sum(1 for p in parts if _RX_S_SOFT_CLINICAL_ATOM.search(p))
            if clin >= 3:
                return True
    return False


_RX_S_A_LIVELLO_ECHO_MASH = re.compile(
    r"(?i)\b(a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_S_ALLA_SEDE_ECHO_MASH = re.compile(
    r"(?i)\b((?:al|alla|allo|ai|alle)\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_S_DISTRICT_A_LIVELLO_MASH = re.compile(
    r"(?i)(?:^|[\n;])\s*-?\s*"
    r"(cervicale|collo|lombare|schiena|piede|spalla|ginocchio|anca|"
    r"masticazione|mandibolare|mano|dorsale|cefalea)\s*:\s*"
    r"(?:a\s+livello\s+(?:della\s+|del\s+)?\1|(?:al|alla|allo)\s+\1)\b"
)


def descrizione_sintomi_e_a_livello_echo_mash(text: str) -> bool:
    """
    True se S ha eco locativa / etichetta+«A livello» (caso phased mash).

    Tipico: «Cervicale: A livello cervicale, a livello cervicale… Lombare: …»
    o «Alla spalla, alla spalla, …». Non flagga una sola «A livello X» isolata.
    """
    s = str(text or "").strip()
    if not s or len(s) < 24:
        return False
    try:
        from core.sintomi_prose_normalize import (
            sintomi_prose_is_distretto_a_livello_mash,
        )

        if sintomi_prose_is_distretto_a_livello_mash(s):
            return True
    except Exception:
        pass
    if _RX_S_A_LIVELLO_ECHO_MASH.search(s):
        return True
    if _RX_S_ALLA_SEDE_ECHO_MASH.search(s):
        return True
    # ≥2 etichette dominio con locativo ridondante sotto il label
    if len(_RX_S_DISTRICT_A_LIVELLO_MASH.findall(s)) >= 2:
        return True
    if _RX_S_DISTRICT_A_LIVELLO_MASH.search(s) and (
        s.lower().count("a livello") >= 2 or s.lower().count("alla spalla") >= 2
    ):
        return True
    return False


def descrizione_sintomi_e_browser_grezzo_mash(text: str) -> bool:
    """True se descrizione_sintomi è mash telegrafico ASR e/o inventario."""
    s = str(text or "").strip()
    if not s:
        return False
    if lead_s_e_telegraphic_asr_mash(s):
        return True
    if inventory_seed_e_telegraphic_mash(s):
        return True
    if s_e_telegraphic_soft_mash(s):
        return True
    if descrizione_sintomi_e_a_livello_echo_mash(s):
        return True
    return False


def strip_dialogo_asr_da_s_text(text: str) -> str:
    """
    Rimuove frasi/code di dialogo ASR e logistica di seduta da prosa S.
    Deterministico, idempotente; conserva fatti clinici contigui.
    """
    s0 = str(text or "").strip()
    if not s0:
        return s0
    # Mash ASR noti («raschiara», «manipolazioni anali») — strip prima dello split
    s0 = _RX_S_ASR_MASH_PHRASE.sub(" ", s0)
    s0 = re.sub(r"\s{2,}", " ", s0)
    s0 = re.sub(r"\s+([,.!?;:])", r"\1", s0)
    s0 = re.sub(r"([,;]\s*){2,}", r"\1", s0)
    s0 = s0.strip(" ,;")
    if not s0:
        return ""
    # Solo fine frase .!? — NON split su «;»: l'inventario HPI usa «;» per
    # clausole cliniche; split+periodo produce mash «dopo incidente. dolore notturno.»
    parts = re.split(r"(?<=[.!?])\s+", s0)
    kept: List[str] = []
    for part in parts:
        p = part.strip()
        if not p:
            continue
        # Timestamp turno: togli marker; se resta intake → scarta sotto
        p = _RX_S_TIMESTAMP.sub(" ", p)
        p = re.sub(r"\s{2,}", " ", p).strip(" ,;")
        if not p:
            continue
        # Mash ASR concatenato (quote o token lunghi)
        p = _strip_asr_glue_tokens(p)
        if not p:
            continue
        # Volgarità ASR: drop clausola
        if _RX_S_VULGAR_ASR.search(p):
            continue
        # Taglia coda dump incollata dopo fatto clinico
        p2 = _RX_S_DIALOGUE_DUMP_TAIL.sub("", p).strip(" ,;")
        if not p2:
            continue
        if testo_e_dump_dialogo_asr_s(p2):
            # Se dopo strip tail resta ancora dump-dominated, scarta
            # ma tenta un'ulteriore cut sul primo marker dump inline
            m = _RX_S_DIALOGUE_DUMP.search(p2)
            if m and m.start() > 24:
                head = p2[: m.start()].strip(" ,;")
                head = _strip_asr_glue_tokens(head)
                if head and not testo_e_dump_dialogo_asr_s(head):
                    p2 = head
                else:
                    continue
            else:
                continue
        if len(p2) < 8:
            continue
        # Ripristina punteggiatura frase se tolta
        if p2 and not p2.endswith((".", "!", "?", ";", "…")):
            # Se il pezzo originale finiva con .!? ripristina
            if part.rstrip().endswith((".", "!", "?")):
                p2 = p2 + part.rstrip()[-1]
            else:
                p2 = p2 + "."
        kept.append(p2)
    if not kept:
        return ""
    out = " ".join(kept)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([.!?;,])", r"\1", out)
    out = re.sub(r"([.!?]){2,}", r"\1", out)
    return out.strip()


def scrub_dialogo_asr_da_s_su_soap(soap: Dict[str, Any]) -> int:
    """
    Strip dump dialogo/ASR da ``descrizione_sintomi`` (e correlati).
    Opera anche sotto V1 / browser lock (solo drop, no rewrite strutturale).
    Incl. ``storia_clinica``: drop-only per riga/bullet contaminata.
    """
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    n = 0
    for key in (
        "descrizione_sintomi",
        "sintomi_riferiti",
        "motivo_consulto",
        "storia_clinica",
    ):
        raw = sub.get(key)
        if raw is None:
            continue
        if key == "storia_clinica":
            s = str(raw or "")
            if not s.strip():
                continue
            lines = s.replace("\r\n", "\n").split("\n")
            out_lines: List[str] = []
            changed = False
            for ln in lines:
                raw_ln = ln.rstrip()
                if not raw_ln.strip():
                    out_lines.append(raw_ln)
                    continue
                m_bullet = re.match(r"^(\s*[-•*]\s*)(.*)$", raw_ln)
                prefix, body = ("", raw_ln)
                if m_bullet:
                    prefix, body = m_bullet.group(1), m_bullet.group(2)
                cleaned_body = strip_dialogo_asr_da_s_text(body)
                if not cleaned_body or testo_e_dump_dialogo_asr_s(cleaned_body):
                    if body.strip():
                        changed = True
                    continue
                if cleaned_body != body.strip():
                    changed = True
                # Mantieni bullet se c'era
                if prefix:
                    if not cleaned_body.endswith((".", "!", "?", "…")):
                        cleaned_body = cleaned_body.rstrip(" ,;") + "."
                    out_lines.append(f"{prefix}{cleaned_body}")
                else:
                    out_lines.append(cleaned_body)
            new_sc = "\n".join(out_lines).strip()
            new_sc = re.sub(r"\n{3,}", "\n\n", new_sc)
            if changed and new_sc != s.strip():
                sub[key] = new_sc
                n += 1
            continue
        if isinstance(raw, list):
            parts = [str(x).strip() for x in raw if str(x).strip()]
            cleaned_parts = []
            changed_list = False
            for p in parts:
                c = strip_dialogo_asr_da_s_text(p)
                if c != p:
                    changed_list = True
                if c:
                    cleaned_parts.append(c)
            if changed_list or len(cleaned_parts) != len(parts):
                sub[key] = cleaned_parts if key != "descrizione_sintomi" else (
                    " ".join(cleaned_parts).strip()
                )
                n += 1
            continue
        s = str(raw or "")
        if not s.strip():
            continue
        cleaned = strip_dialogo_asr_da_s_text(s)
        if cleaned != s:
            sub[key] = cleaned
            n += 1
    return n


def _e_orphan_risolto_apr(s: str) -> bool:
    """True se «Risolto con…» senza soggetto di malattia (orfano da mashup)."""
    t = re.sub(r"\s+", " ", str(s or "").strip()).strip(" -•*;,.")
    if not t or not _RX_APR_ORPHAN_RISOLTO.match(t):
        return False
    return not bool(_RX_APR_SOGGETTO_RISOLTO.search(t))


def _e_frammento_apr_da_scartare(s: str) -> bool:
    t = re.sub(r"\s+", " ", str(s or "").strip()).strip(" -•*;,.")
    if not t or len(t) < 6:
        # Time-only orphans can be short («In passato»); defer to merge.
        try:
            from core.apr_inventiva_gate import e_orphan_time_only_apr

            if e_orphan_time_only_apr(t):
                return False
        except Exception:
            pass
        return True
    # Solo timing senza fatto clinico → keep until merge_orphan_time_apr_lines
    # (attach to clear clinical neighbor, else drop). Must run before DROP.
    try:
        from core.apr_inventiva_gate import e_orphan_time_only_apr

        if e_orphan_time_only_apr(t):
            return False
    except Exception:
        pass
    if re.match(r"(?i)^per\s+cui\.?$", t):
        return True
    if _RX_APR_DROP.match(t):
        return True
    if _RX_APR_VERB_SENZA_OGGETTO.match(t):
        return True
    # Intervento nudo senza sede/procedura («Ha subito un intervento»).
    if _RX_APR_BARE_SURGERY.match(t):
        return True
    # Mid-frase / participio: drop anche se contiene lemma clinico (caduta, trauma…).
    if _RX_APR_MID_SENTENCE_OPEN.match(t):
        return True
    # Timing + gerundio incompleto («Due anni fa cadendo lateralmente»)
    if _RX_APR_TIMING_GERUND_ORFANO.match(t):
        return True
    # Gerundio appeso senza complemento («È caduta da cavallo riportando»)
    if _RX_APR_HANGING_GERUND.search(t):
        return True
    # Coda troncata residua dopo strip («possibile.» orfano / «Un.» solo)
    if _RX_APR_HANGING_INCOMPLETE.match(t) or re.match(
        r"(?i)^(?:un[oa]?|possibil\w*)\.?$", t
    ):
        return True
    # Sede anatomica orfana («cervicale», «e cervicale»)
    if _RX_APR_ANATOMY_ORFANO.match(t):
        return True
    if _RX_APR_PURPOSE_ORFANO.match(t) and not _RX_APR_CLINICAL_FACT.search(t):
        return True
    # «Per problemi…» senza soggetto/verbo di evento: sempre frammento di coda.
    if _RX_APR_PURPOSE_ORFANO.match(t) and not re.search(
        r"(?i)\b(?:ha\s+(?:avuto|subito|effettuato|iniziato)|intervent|operat|"
        r"frattur|trauma|diagnos)\b",
        t,
    ):
        return True
    if _RX_APR_META_DIALOGUE.search(t) and not _RX_APR_CLINICAL_FACT.search(t):
        return True
    # Bullet troppo corto senza lemma clinico (timing / meta / dialogo)
    n_words = len(t.split())
    if n_words <= 3 and not _RX_APR_CLINICAL_FACT.search(t):
        if not re.search(
            r"(?i)\b(?:euthyrox|eutirox|levotirox|cardioaspirin|aspirin|bite|psa)\b",
            t,
        ):
            return True
    # Orphan «Risolto con…»: gestito da _merge_orphan_risolto_apr_lines
    # (merge sul bullet precedente con soggetto, altrimenti drop).
    # Dialogo ASR puro (referto/CD sì-no) senza fatto clinico
    if _RX_APR_ASR_DIALOGUE_ONLY.match(t):
        return True
    if _e_dialogo_apr_puro(t):
        return True
    # Volgarità / dump ASR in APR (es. «Frattura del cazzo»)
    if _RX_S_VULGAR_ASR.search(t):
        return True
    # Timestamp turno ASR in bullet APR → dump dialogo
    if _RX_S_TIMESTAMP.search(t) and (
        testo_e_dump_dialogo_asr_s(t) or not _RX_APR_CLINICAL_FACT.search(t)
    ):
        return True
    # Voce operatore / intake fusa in APR
    if re.search(
        r"(?i)(?:"
        r"\bho\s+visto\s+che\s+si\s+[eè]\s+toccat|"
        r"\bper\s+la\s+mia\s+facciata\b|"
        r"\boggi\s+ho\s+visitat"
        r")",
        t,
    ):
        return True
    if re.match(
        r"(?i)^(?:diagnosi\s+note\s+da\s+tempo|s[iì]\s+diagnosi\s+note)\.?$",
        t,
    ):
        return True
    # Stub incompleto: prep/luogo appesso («… intervento al», «… presso»)
    if _RX_APR_HANGING_PREP.search(t):
        return True
    # Timing-only stubs («Cinque anni fa») already deferred above via
    # e_orphan_time_only_apr → merge_orphan_time_apr_lines.
    if re.match(r"(?i)^patologia\s+ginocchio(?:\s+(?:sinistr[oa]|destr[oa]|sx|dx))?\.?$", t):
        return True
    # Reperti d'esame (O) riversati in APR: valgismo/postura/palpazione/TART
    if re.search(
        r"(?i)(?:"
        r"\bvalgismo\b|"
        r"angolo\s+di\s+valgism|"
        r"spall\w*.{0,48}pi[uù]\s+(?:alt|bass)|"
        r"pi[uù]\s+(?:alt|bass)\w*.{0,36}spall|"
        r"\btart\b|"
        r"\bpalpazion|"
        r"all['\u2019]esame"
        r")",
        t,
    ) and not re.search(
        r"(?i)\b(?:intervent|operat|chirurg|protesi|frattur|anni\s+fa)\b",
        t,
    ):
        return True
    # Episodio acuto di seduta precedente riversato in APR (blocco/massaggio/…)
    if re.search(
        r"(?i)\b(?:ha\s+sperimentato|blocco\s+lombar|a\s+seguito\s+di\s+un\s+massaggio|"
        r"impossibil\w*\s+(?:ad?\s+)?accavall|indossare\s+(?:i\s+)?calzin)\b",
        t,
    ) and not re.search(
        r"(?i)\b(?:intervent|operat|chirurg|tiroidectom|frattur|anni\s+fa)\b",
        t,
    ):
        return True
    # Stub generico senza fatto clinico («Ha avuto problemi alla spalla»)
    if re.match(
        r"(?i)^(?:ha\s+avuto\s+)?problemi?\s+(?:alla|al|ai|alle|del|della)\s+"
        r"(?:spalla|cervical|lombar|ginocch|anca|piede)\w*"
        r"(?:\s+(?:sinistr[oa]|destr[oa]|sx|dx))?\.?$",
        t,
    ):
        return True
    # «Trauma cranico» nudo resta un atomo APR valido (dopo split mashup).
    return False


def _merge_orphan_risolto_apr_lines(lines: List[str]) -> List[str]:
    """
    Se un bullet «Risolto con…» orfano segue un atomo con soggetto clinico
    (es. vertigini), unisce l'esito a quel bullet; altrimenti lo scarta.
    Non inventa «causa scatenante». Guarda indietro oltre atomi anatomici
    senza soggetto di malattia (es. protrusioni) per trovare l'episodio risolto.
    Non mergea su bullet HPI attuale (lamenta/riferisce dolore…) né imaging puro.
    """
    out: List[str] = []
    for ln in lines:
        st = str(ln or "")
        stripped = st.strip()
        if not stripped:
            out.append(st)
            continue
        core = re.sub(r"^[-•*]\s*", "", stripped).strip()
        if not _e_orphan_risolto_apr(core):
            out.append(st)
            continue
        prev_i = None
        for j in range(len(out) - 1, -1, -1):
            pj = out[j].strip()
            if not pj or _e_header_apr(pj):
                continue
            prev_core = re.sub(r"^[-•*]\s*", "", pj).strip()
            if _RX_APR_ORPHAN_RISOLTO.search(prev_core):
                continue
            if re.search(r"(?i)\brisolt", prev_core):
                continue
            # Non attaccare esito passato a HPI attuale o solo imaging
            if _e_hpi_attuale_in_apr(prev_core):
                continue
            if re.search(
                r"(?i)^(?:ha\s+)?(?:effettuato|eseguito)\s+(?:una?\s+)?"
                r"(?:risonanza|rmn?|rx|tac|eco)",
                prev_core,
            ) and not _RX_APR_SOGGETTO_RISOLTO.search(
                re.sub(
                    r"(?i)\b(?:risonanza|rmn?|rx|tac|eco|evidenziat|tendin)\w*\b",
                    " ",
                    prev_core,
                )
            ):
                continue
            if _RX_APR_SOGGETTO_RISOLTO.search(prev_core):
                prev_i = j
                break
        if prev_i is None:
            continue
        prev_core = re.sub(r"^[-•*]\s*", "", out[prev_i].strip()).strip()
        merged = (
            f"{prev_core.rstrip(' .;')}: "
            f"{core[0].lower() + core[1:] if core else core}"
        ).strip()
        prev_bullet = bool(re.match(r"^[-•*]\s+", out[prev_i].strip()))
        out[prev_i] = f"- {merged}" if prev_bullet else merged
    return out


_RX_APR_HANGING_CONNECTOR = re.compile(
    r"(?i)\s+(?:per\s+cui|pertanto|quindi|per[oò]|tuttavia)\s*$"
)


def _strip_apr_dialogue_tail(atom: str) -> str:
    """Toglie coda dialogo/ASR dopo il fatto clinico; lascia solo atomo clinico."""
    a = re.sub(r"\s+", " ", str(atom or "")).strip(" ,;")
    if not a:
        return ""
    # Time-only orphan («Cinque anni fa»): keep intact for merge_orphan_time —
    # truncated-tail regex would otherwise strip the 2-letter «fa».
    try:
        from core.apr_inventiva_gate import e_orphan_time_only_apr

        if e_orphan_time_only_apr(a):
            return a
    except Exception:
        pass
    # Referto/CD sì-no (legacy)
    a = _RX_APR_ASR_DIALOGUE_TAIL.sub("", a).strip(" ,;")
    # Coda turno parlato / logistica / opinione
    a2 = _RX_APR_DIALOGUE_TAIL_START.sub("", a).strip(" ,;")
    if a2 and a2 != a:
        a = a2
    elif _RX_APR_DIALOGUE_GLUE.search(a) and _RX_APR_CLINICAL_FACT.search(a):
        m = _RX_APR_DIALOGUE_GLUE.search(a)
        if m and m.start() > 12:
            head = a[: m.start()].strip(" ,;")
            if _RX_APR_CLINICAL_FACT.search(head) and len(head) >= 8:
                a = head
    # Truncazione mid-word in coda («dischetto c»)
    a = _RX_APR_TRUNCATED_TAIL.sub("", a).strip(" ,;")
    # Virgole/congiunzioni appese dopo strip
    a = re.sub(r"[,;]\s*$", "", a).strip()
    a = re.sub(r"(?i)\s+(?:dove|per[oò]|quindi|allora)\s*$", "", a).strip(" ,;")
    return a


def _ripulisci_atomo_apr(atom: str) -> str:
    """Toglie code sintomatiche non-APR e normalizza spazi."""
    a = re.sub(r"\s+", " ", str(atom or "")).strip(" ,;")
    if not a:
        return ""
    try:
        from core.apr_inventiva_gate import e_orphan_time_only_apr

        if e_orphan_time_only_apr(a):
            return a
    except Exception:
        pass
    # Mashup «Per cui ha provato due bite» / «Provando due bite…»
    a = re.sub(r"(?i)^(?:per\s+cui|provando)\s+", "", a).strip(" ,;")
    # Dopo split congiunzione: «una distorsione…» → «Distorsione…»
    # Non togliere «Un incidente» (starter APR canone).
    a = re.sub(
        r"(?i)^(una?|un|la|il|lo|l['\u2019])\s+"
        r"(?=(?:distorsione|frattura|trauma|contusione|lesione|distacco|"
        r"intervento|protesi|artroscopia|capsulite|ematoma|"
        r"digrignament|bruxism)\w*)",
        "",
        a,
    ).strip(" ,;")
    if a and a[0].islower():
        a = a[0].upper() + a[1:]
    a = _RX_APR_STRIP_TRAILING_SINTOMO.sub("", a).strip(" ,;")
    # Mashup «… osteopatico (altro centro) e cervicale» → togli sede orfana in coda
    if _RX_APR_STRIP_TRAILING_ANATOMY_GLUE.search(a):
        a = _RX_APR_STRIP_TRAILING_ANATOMY_GLUE.sub(
            lambda m: ")" if ")" in (m.group(0) or "") else "",
            a,
        ).strip(" ,;")
        a = re.sub(r"\s+\)", ")", a).strip(" ,;")
    # Coda troncata «…, con una possibile.» / «… Un.» → taglia senza droppare il fatto
    if _RX_APR_HANGING_INCOMPLETE.search(a):
        a2 = _RX_APR_HANGING_INCOMPLETE.sub("", a).strip(" ,;.")
        # Se resta un fatto clinico, tieni il head; altrimenti lascia per drop successivo
        if a2 and (_RX_APR_CLINICAL_FACT.search(a2) or len(a2.split()) >= 4):
            a = a2
    # Mashup spezzato: lascia «… fa Per cui» sul bullet intervento
    a = _RX_APR_HANGING_CONNECTOR.sub("", a).strip(" ,;")
    a = re.sub(r"(?i)\s+per\s+cui(?:\s+ha)?\s*$", "", a).strip(" ,;")
    a = re.sub(r"(?i)^per\s+cui\.?\s*$", "", a).strip()
    # Coda dialogo ASR / turno parlato / logistica fusa dopo il fatto clinico
    a = _strip_apr_dialogue_tail(a)
    return a


def _upgrade_stub_patologia_piede(atom: str, transcript: str) -> str:
    """
    Sostituisce stub «Patologia piede» con Capsulite/MTP/carico se il grezzo
    attesta dettagli specifici (corpus-general).
    """
    a = str(atom or "").strip()
    tr = str(transcript or "")
    if not a or not tr:
        return a
    if not re.search(r"(?i)^patologia\s+pied", a):
        return a
    lato_m = re.search(r"(?i)\b(sinistr[oa]|destr[oa]|sx|dx)\b", a)
    lato = (" " + lato_m.group(1)) if lato_m else ""
    if re.search(r"(?i)\bcapsulit", tr):
        return f"Capsulite del primo dito / MTP piede{lato}".strip()
    if re.search(r"(?i)\b(?:primo\s+(?:dito|mtp)|metatarso|alluce)\b", tr):
        return f"Dolore alluce / primo raggio piede{lato}".strip()
    if re.search(r"(?i)(?:carico.{0,40}pied|pied.{0,40}carico)", tr):
        return f"Dolore al piede in carico{lato}".strip()
    return a


def _norm_core_apr(line: str) -> str:
    core = re.sub(r"^[-•*]\s*", "", str(line or "").strip()).strip().lower()
    return re.sub(r"\s+", " ", core).rstrip(" .;,:")


def _stem_apr(core: str) -> str:
    t = re.sub(
        r"\b(sinistr[oa]|destr[oa]|bilater(?:ale|al)?|sx|dx|left|right)\b",
        "",
        core,
        flags=re.I,
    )
    t = re.sub(r"\bdel\b|\bdella\b|\bdello\b|\bdei\b|\bdelle\b|\bdi\b|\bof\b", " ", t)
    t = re.sub(r"[/]+", " ", t)
    return re.sub(r"\s+", " ", t).strip().rstrip(" .;,:")


def _has_lato_apr(core: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b(sinistr[oa]|destr[oa]|sx|dx|left|right|bilater(?:al)?)\b",
            core,
        )
    )


def _apr_event_family_keys(core: str) -> set[str]:
    """
    Chiavi evento per near-dedupe APR (corpus-general).

    Stesso fatto clinico (caduta da cavallo, trauma fianco, vertigini datate…)
    → una sola riga; pattern diversi restano distinti.
    """
    t = re.sub(r"\s+", " ", str(core or "").strip()).lower()
    if not t:
        return set()
    keys: set[str] = set()
    if re.search(r"cadut\w*\s+da\s+cavallo|da\s+cavallo", t):
        keys.add("caduta_cavallo")
    if re.search(r"trauma\w*.{0,24}fianco|fianco\s+(?:destr|sinistr)", t):
        keys.add("trauma_fianco")
    if re.search(r"vertigin", t):
        tm = re.search(
            r"((?:\d+|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
            r"molti|alcuni)\s+anni\s+fa|post[- ]?manipolazion\w*)",
            t,
        )
        keys.add("vertigini:" + (tm.group(1) if tm else "undated"))
    if re.search(r"risonanza|rmn?\b", t) and re.search(r"spalla", t):
        keys.add("rm_spalla")
    if re.search(r"ipertermia", t):
        keys.add("ipertermia")
    if re.search(r"digrign|brux|bite", t):
        keys.add("brux_bite")
    if re.search(r"trauma\s+infantile|da\s+bambin", t):
        keys.add("trauma_infantile")
    # Thin «Trauma cranico» / «Trauma cranico minore» ⊂ «diversi traumi cranici…»
    # / richer «Trauma cranio-facciale…» / «commozione» (843/844/875).
    # Do NOT fold frattura naso / ematoma alone into the same family.
    if re.search(
        r"(?:"
        r"traum[aei]\s+cran|"
        r"traum[aei].{0,28}cranic|"
        r"cranic\w*.{0,20}traum|"
        r"divers[ei]\s+traum[aei].{0,28}cran|"
        r"numer\w*\s+traum[aei].{0,28}cran|"
        r"pi[uù]\s+traum[aei].{0,28}cran|"
        r"traum[aei]\s+(?:cranio[- ]?faccial|alla\s+testa|al\s+capo)"
        r")",
        t,
    ):
        keys.add("trauma_cranico")
    if re.search(r"commozion", t) and (
        re.search(r"cran|cerebr|moto|incident|cadut|testa|capo", t)
        or re.match(r"(?i)^(?:[-•*]\s*)?commozione\s+cerebral", t)
        or re.match(r"(?i)^commozione\b", t)
    ):
        keys.add("trauma_cranico")
    # Thin LOC stub next to cranio cluster (153 extras) → same family.
    if re.match(
        r"(?i)^(?:[-•*]\s*)?perdita\s+(?:di\s+)?conoscenza\.?$",
        t,
    ) or re.match(
        r"(?i)^(?:[-•*]\s*)?(?:breve\s+)?perdita\s+(?:di\s+)?coscienza\.?$",
        t,
    ):
        keys.add("trauma_cranico")
    return keys


def _apr_bullet_richness(core: str) -> tuple:
    """Preferisci bullet completo: lunghezza, non truncato, con esito/lateralità."""
    t = str(core or "").strip()
    hanging = 1 if (
        _RX_APR_HANGING_GERUND.search(t)
        or _RX_APR_HANGING_PREP.search(t)
        or re.search(r"(?i)\briportando\.?$", t)
    ) else 0
    has_outcome = 1 if re.search(r"(?i)\brisolt", t) else 0
    has_lato = 1 if _has_lato_apr(t) else 0
    return (hanging == 0, has_outcome, has_lato, len(t))


def _apr_taxonomy_key(core: str):
    """Region×event×lato (#82-style) per bullet APR; None se non classificabile."""
    try:
        from core.codici_coerenza_clinica import taxonomy_key_apr_testo

        return taxonomy_key_apr_testo(core)
    except Exception:
        return None


def _apr_prefer_line(a: str, b: str) -> str:
    """Preferisci riga più ricca / EN catalog (gemelli IT↔EN)."""
    try:
        from core.codici_coerenza_clinica import prefer_apr_line

        return prefer_apr_line(a, b)
    except Exception:
        return a if len(str(a or "")) >= len(str(b or "")) else b


def _dedupe_atomi_apr_lines(lines: List[str]) -> List[str]:
    """Dedup bullet APR per chiave normalizzata + near-merge stesso evento.

    Collassa stub nudi ripetuti («Patologia ginocchio»×2) senza fondere sx/dx.
    Preferisce la variante con lateralità quando lo stesso stem compare nudo + lato.
    Near-merge: stesso event-family (caduta cavallo, trauma fianco, vertigini datate…)
    → tiene il bullet più ricco/completo.
    Taxonomy region×event (IT/EN twins: protesi anca, tendini gomito, face/nasal,
    diabete) → tiene la riga più ricca / catalog EN.
    """
    out: List[str] = []
    seen: set[str] = set()
    seen_stem: set[str] = set()
    stem_idx: Dict[str, int] = {}
    family_idx: Dict[str, int] = {}
    tax_idx: Dict[Tuple[str, str, str], int] = {}

    for ln in lines:
        st = str(ln or "").strip()
        if not st:
            out.append("")
            continue
        if _e_header_apr(st):
            out.append(st)
            continue
        core = _norm_core_apr(st)
        if core in seen:
            continue
        # Region×event taxonomy (IT/EN paraphrase twins) — prima delle famiglie legacy
        tax = _apr_taxonomy_key(core)
        if tax is not None:
            prev_i = None
            # Match exact key, or same region×event with compatible laterality
            # (empty lat ↔ left/right: «Protesi anca» ≡ «History of left hip…»).
            if tax in tax_idx:
                prev_i = tax_idx[tax]
            else:
                for prev_tax, idx in tax_idx.items():
                    if prev_tax[0] != tax[0] or prev_tax[1] != tax[1]:
                        continue
                    lat_a, lat_b = prev_tax[2], tax[2]
                    if not lat_a or not lat_b or lat_a == lat_b:
                        prev_i = idx
                        break
            if prev_i is not None and 0 <= prev_i < len(out):
                prev = out[prev_i]
                chosen = _apr_prefer_line(prev, st)
                if chosen != prev:
                    seen.discard(_norm_core_apr(prev))
                    out[prev_i] = chosen
                    seen.add(_norm_core_apr(chosen))
                    # Aggiorna chiave tassonomica al survivor (lato più specifico)
                    chosen_tax = _apr_taxonomy_key(_norm_core_apr(chosen)) or tax
                    for k, v in list(tax_idx.items()):
                        if v == prev_i:
                            tax_idx.pop(k, None)
                    tax_idx[chosen_tax] = prev_i
                continue
        # Near-dedupe per famiglia evento (prima dello stem nudo)
        fams = _apr_event_family_keys(core)
        drop_near = False
        for fam in fams:
            prev_i = family_idx.get(fam)
            if prev_i is None or not (0 <= prev_i < len(out)):
                continue
            prev_core = _norm_core_apr(out[prev_i])
            # Stessa famiglia → tieni il più ricco / EN catalog
            chosen = _apr_prefer_line(out[prev_i], st)
            if chosen != out[prev_i]:
                seen.discard(prev_core)
                # Rimuovi famiglie del precedente e riassegna
                for pf in _apr_event_family_keys(prev_core):
                    if family_idx.get(pf) == prev_i:
                        family_idx.pop(pf, None)
                out[prev_i] = chosen
                seen.add(_norm_core_apr(chosen))
                for pf in _apr_event_family_keys(_norm_core_apr(chosen)):
                    family_idx[pf] = prev_i
                if tax is not None:
                    tax_idx[tax] = prev_i
                drop_near = True
                break
            # Precedente già più ricco (o pari) → drop corrente
            drop_near = True
            break
        if drop_near:
            # Se abbiamo upgradato in-place, families già aggiornate; se drop, skip
            if core in seen:
                continue
            continue
        stem = _stem_apr(core)
        if stem and stem in seen_stem:
            if not _has_lato_apr(core):
                # Nudo già visto (con o senza lato) → drop
                continue
            # Lato nuovo: se precedente era nudo → upgrade in-place; altrimenti tieni sx/dx
            prev_i = stem_idx.get(stem)
            if prev_i is not None and 0 <= prev_i < len(out):
                prev_core = _norm_core_apr(out[prev_i])
                if prev_core and not _has_lato_apr(prev_core):
                    seen.discard(prev_core)
                    out[prev_i] = st
                    seen.add(core)
                    for fam in fams:
                        family_idx[fam] = prev_i
                    if tax is not None:
                        tax_idx[tax] = prev_i
                    continue
            # Entrambi lateralizzati (sx vs dx) → due fatti distinti
            if core in seen:
                continue
            seen.add(core)
            for fam in fams:
                family_idx[fam] = len(out)
            if tax is not None:
                tax_idx[tax] = len(out)
            out.append(st)
            continue
        seen.add(core)
        if stem:
            seen_stem.add(stem)
            stem_idx[stem] = len(out)
        for fam in fams:
            family_idx[fam] = len(out)
        if tax is not None:
            tax_idx[tax] = len(out)
        out.append(st)
    return out


# Secondo passaggio: capitale clinica dopo clausola chiusa (a-z/digit/)).
# Copre starter già in _RX_APR_ATOM_SPLIT se la prima passata lascia residui.
# Es. «…adolescenziale Intervento…», «…incidente Distorsione…»
_RX_APR_ATOM_SPLIT_CAP = re.compile(
    r"(?<=[a-zàèéìòù0-9\)])\s+(?="
    r"[A-ZÀ-Ü](?:istacco|istorsione|esione|rattura|rauma|ontusione|ommozione|"
    r"apsulite|"
    r"igrignament\w*|ruxism\w*|"
    r"evrit\w*|eurit\w*|"
    r"ntervent[io]|rotesi|rtroscopia|ulizia(?:/\s*artroscopia)?|"
    r"matoma|SA\b|erapia\s+farmacologica|ardioaspirina|"
    r"ncidente\b|"
    r"iagnosi\s+di|oxartrosi|atologia\s+(?:piede|ginocchio|spalla|anca|mano)|"
    r"a\s+iniziato(?:\s+un)?|a\s+intrapreso(?:\s+un)?|a\s+effettuato(?:\s+un)?|"
    r"tilizza\b|sa\s+(?:un\s+)?bite|so\s+(?:di\s+)?(?:un\s+)?bite)"
    r")"
)

# Terzo passaggio: congiunzione + evento clinico (anche minuscolo).
# Es. «…da bambino … e una distorsione … della caviglia…»
_RX_APR_ATOM_SPLIT_CONJ = re.compile(
    r"(?<=[a-zàèéìòù0-9\)])\s+(?:e|ed)\s+"
    r"(?:(?:una?|un|la|il|lo|l['\u2019])\s+)?"
    r"(?=(?i:"
    r"distorsione|frattura|trauma|contusione|commozione|lesione|distacco|"
    r"intervento|protesi|artroscopia|capsulite|ematoma|incidente|"
    r"digrignament\w*|bruxism\w*"
    r")\b)"
)

# Quarto: lista comorbidità/eventi separati da virgola (prosa Gemini senza bullet).
# Es. «ipertensione, pregressa frattura…, asportazione melanoma…, trauma cranico…»
_RX_APR_ATOM_SPLIT_COMMA = re.compile(
    r",\s+(?=(?:"
    r"(?i:"
    r"pregress[aoe]\s+(?:frattur\w*|traum\w*|lesion\w*|intervent\w*|operat\w*|patolog\w*)|"
    r"(?:leggero|lieve)\s+traum\w*|"
    r"frattur\w*|traum\w*|contusion\w*|distorsion\w*|lesion\w*|distacco|"
    r"asportazion\w*|intervent\w*|protesi|artroscopia|capsulite|ematoma|"
    r"incident\w*|fistola|crisi\s+ipertens\w*|"
    r"insulino[- ]?resistenza|ipertension\w*|ipertrigliceridemia|"
    r"ipercolesterol\w*|diabete|tiroidectom\w*|endometriosi|emicrania|"
    r"digrignament\w*|bruxism\w*|bite\b|melanoma|"
    r"operat[aoe]\b|sottopost[ao]\b|"
    r"patologia\s+(?:piede|ginocchio|spalla|anca|mano)"
    r")"
    r")\b)"
)

# Marker clinici APR (anche minuscoli) per forzare atomizzazione su prosa mash.
_RX_APR_CLINICAL_STARTERS_LOOSE = re.compile(
    r"(?i)\b(?:"
    r"intervento(?:/protesi)?|protesi|frattur\w*|traum\w*|lesion\w*|distacco|"
    r"infiltraz\w*|fisioterap\w*|bite|terapia\s+farmacologica|"
    r"ematoma|pulizia|artroscopia|un\s+incidente|incident\w*|intorno\s+ai|"
    r"asportazion\w*|fistola|crisi\s+ipertens\w*|insulino[- ]?resistenza|"
    r"ipertension\w*|ipertrigliceridemia|melanoma|tiroidectom\w*|"
    r"digrignament\w*|bruxism\w*|capsulite|contusion\w*|distorsion\w*"
    r")\b"
)

# Coda dialogo ASR fusa dopo fatto clinico («…caduta di testa) Ah il referto No…»)
_RX_APR_ASR_DIALOGUE_TAIL = re.compile(
    r"(?i)\s+(?:"
    r"(?:Ah|Eh|Uhm|Ok)\s+(?:il\s+|la\s+)?(?:referto|CD|RMN?|eco(?:graf\w*)?)\b|"
    r"(?:No|S[iì])\s*,?\s+(?:il\s+|la\s+)?(?:referto|CD|RMN?|eco(?:graf\w*)?)\b"
    r").*$"
)

# Atomo intero = solo ping-pong referto/CD / conferma dialogo
_RX_APR_ASR_DIALOGUE_ONLY = re.compile(
    r"(?i)^(?:Ah|Eh|Uhm|Ok|No|S[iì])\b.{0,120}\b(?:referto|CD|RMN?|eco(?:graf\w*)?)\b"
)


def _spezza_atomi_apr(line: str) -> List[str]:
    """Spezza un bullet mashup in fatti clinici atomici (un evento = un atomo)."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -•*")
    if not s:
        return []
    # Prima: timing solo a confine di frase («…. Cinque anni fa …»)
    s = _RX_APR_ATOM_SPLIT_TEMPORAL.sub("\n", s)
    # «Trauma al fianco … e recentemente è caduta da cavallo» → due eventi
    s = _RX_APR_SPLIT_E_RECENTEMENTE.sub("\nRecentemente ", s)
    chunks: List[str] = []
    for frase in re.split(r"(?<=[.!?])\s+|\n+", s):
        frase = frase.strip()
        if not frase:
            continue
        pieces = [p.strip(" ,;") for p in _RX_APR_ATOM_SPLIT.split(frase) if p.strip()]
        if not pieces:
            pieces = [frase]
        # Secondo passaggio: starter capitalizzati («…incidente Distorsione…»)
        refined: List[str] = []
        for p in pieces:
            sub = [x.strip(" ,;") for x in _RX_APR_ATOM_SPLIT_CAP.split(p) if x.strip()]
            refined.extend(sub if sub else [p])
        # Terzo passaggio: «… e una distorsione…» / «… ed un trauma…»
        conjed: List[str] = []
        for p in refined:
            sub = [x.strip(" ,;") for x in _RX_APR_ATOM_SPLIT_CONJ.split(p) if x.strip()]
            conjed.extend(sub if sub else [p])
        # Quarto: lista comorbidità/eventi su virgola (prosa senza bullet).
        # Ricorsivo fino a stabilità: «ipertensione, pregressa frattura, trauma…».
        final: List[str] = []
        for p in conjed:
            queue = [p]
            done: List[str] = []
            while queue:
                cur = queue.pop(0)
                if (
                    _RX_APR_ATOM_SPLIT_COMMA.search(cur)
                    and len(_RX_APR_CLINICAL_STARTERS_LOOSE.findall(cur)) >= 2
                ):
                    sub = [
                        x.strip(" ,;")
                        for x in _RX_APR_ATOM_SPLIT_COMMA.split(cur)
                        if x.strip()
                    ]
                    if len(sub) >= 2:
                        queue.extend(sub)
                        continue
                done.append(cur)
            final.extend(done if done else [p])
        chunks.extend(final)
    return chunks


def _e_apr_prosa_da_atomizzare(core: str) -> bool:
    """True se la prosa APR ha ≥2 fatti clinici distinti da spezzare in bullet."""
    t = str(core or "").strip()
    if not t or len(t) < 24:
        return False
    hits = _RX_APR_CLINICAL_STARTERS_LOOSE.findall(t)
    uniq = {h.lower()[:14] for h in hits}
    if len(uniq) >= 2:
        return True
    # Multi-frase con almeno un marker clinico → atomizza per frase
    if len(re.findall(r"[.!?]\s+\S", t)) >= 1 and hits:
        return True
    # Lista comma con ≥2 item clinici tipici
    if _RX_APR_ATOM_SPLIT_COMMA.search(t) and len(hits) >= 1:
        return True
    return False


def filtra_stub_frammenti_storia_clinica(storia: str) -> str:
    """
    Approccio A–safe: drop solo bullet monchi / placeholder / meta.

    Nessun rewrite narrativo, nessuno split mashup: rimuove righe che
    ``_e_frammento_apr_da_scartare`` segnala (es. «Culminato…»,
    «Per problemi…», «Ha effettuato», «Nessuna specificata», leak terapista).
    Time-only orphans («Cinque anni fa», «Risalenti al periodo…») are
    attach-or-dropped via ``merge_orphan_time_apr_lines``.
    Idempotente; preserva header di sezione e prosa non-bullet.
    """
    raw = str(storia or "")
    if not raw.strip():
        return raw
    out: List[str] = []
    changed = False
    for ln in raw.replace("\r\n", "\n").split("\n"):
        st = ln.rstrip()
        stripped = st.strip()
        if not stripped:
            out.append(st)
            continue
        if _e_header_apr(stripped):
            out.append(st)
            continue
        m = re.match(r"^(\s*[-•*]\s*)(.+)$", st)
        if m:
            core = m.group(2).strip()
            if _e_frammento_apr_da_scartare(core):
                changed = True
                continue
            out.append(st)
            continue
        # Riga senza bullet: drop solo se intera riga è stub/meta
        if _e_frammento_apr_da_scartare(stripped) and len(stripped.split()) <= 6:
            changed = True
            continue
        out.append(st)
    # Attach-or-drop orphan time-only bullets (may change even if no stub drop).
    try:
        from core.apr_inventiva_gate import merge_orphan_time_apr_lines

        merged = merge_orphan_time_apr_lines(out)
        if merged != out:
            changed = True
            out = merged
    except Exception:
        pass
    if not changed:
        return raw
    # Collassa blank multipli lasciati dai drop
    cleaned: List[str] = []
    for ln in out:
        if not ln.strip():
            if cleaned and cleaned[-1].strip():
                cleaned.append("")
            continue
        cleaned.append(ln)
    return "\n".join(cleaned).strip()


def _e_header_apr(line: str) -> bool:
    """True solo se la riga è *solo* un'etichetta di sezione (niente fatto clinico dopo)."""
    st = str(line or "").strip()
    if not st:
        return False
    if st.startswith("###"):
        return True
    body = re.sub(r"^[-•*]\s*", "", st)
    m = _RX_APR_HEADER.match(body)
    if not m:
        return False
    rest = body[m.end() :].strip().lstrip(":").strip()
    return not rest


def _ordina_atomi_apr_lettura(lines: List[str]) -> List[str]:
    """
    Ordine di lettura clinico per bullet APR (stabile, no reshuffle random).

    Regola (documentata anche nei test):
    1. Cue età/tempo → cronologico (infanzia → adolescenza → adulto → recente)
    2. Altrimenti famiglia clinica: traumi/fratture/distorsioni → interventi →
       patologie/comorbidità → terapie/farmaci/bite/bruxismo
    3. A parità di bucket: preserva ordine relativo di inserimento (indice)
    Header / blank / non-bullet restano ancore di sezione.
    """
    if not lines:
        return lines
    try:
        from core.anamnesi_master_core import _chiave_ordinamento_anamnesi_remota
    except Exception:
        return lines

    out: List[str] = []
    i = 0
    n = len(lines)
    while i < n:
        st = str(lines[i] or "")
        stripped = st.strip()
        if not stripped or _e_header_apr(stripped) or not re.match(r"^[-•*]\s+", stripped):
            out.append(st)
            i += 1
            continue
        block: List[Tuple[int, str]] = []
        while i < n:
            cur = str(lines[i] or "")
            cs = cur.strip()
            if not cs or _e_header_apr(cs) or not re.match(r"^[-•*]\s+", cs):
                break
            block.append((len(block), cur))
            i += 1
        block.sort(
            key=lambda it: (
                _chiave_ordinamento_anamnesi_remota(
                    re.sub(r"^[-•*]\s*", "", it[1].strip())
                ),
                it[0],
            )
        )
        out.extend(b for _, b in block)
    return out


def _peel_header_apr_inline(line: str) -> Tuple[Optional[str], str, bool]:
    """
    Separa «Anamnesi patologica e comorbidità: <fatti…>» su una sola riga.

    Ritorna (header_line | None, core_clinico, was_bullet).
    Se la riga è solo header → (header, '', False).
    Se non c'è header → (None, core, was_bullet).
    """
    stripped = str(line or "").strip()
    if not stripped:
        return None, "", False
    was_bullet = bool(re.match(r"^[-•*]\s+", stripped))
    body = re.sub(r"^[-•*]\s*", "", stripped).strip()
    m = _RX_APR_HEADER.match(body)
    if not m:
        return None, body, was_bullet
    header = body[: m.end()].rstrip(" :")
    rest = body[m.end() :].strip().lstrip(":").strip()
    if not rest:
        return f"{header}:", "", False
    # Contenuto clinico incollato dopo l'etichetta → forza bullet APR
    return f"{header}:", rest, True


def scrub_storia_clinica_apr(
    storia: str,
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Ripulisce l'anamnesi patologica/comorbidità da mashup Gemini:
    spezza atomi clinici, scarta frammenti troncati/inventati, applica lateralità.
    """
    raw = str(storia or "").replace("\r\n", "\n")
    if not raw.strip():
        return raw

    out_lines: List[str] = []
    for line in raw.split("\n"):
        stripped = line.strip()
        if not stripped:
            out_lines.append("")
            continue

        header_ln, core, was_bullet = _peel_header_apr_inline(stripped)
        if header_ln is not None and not core:
            out_lines.append(header_ln)
            continue
        if header_ln is not None:
            out_lines.append(header_ln)

        if not core:
            continue

        # Bullet/atomizzazione solo su mash APR (header inline, già bullet, o
        # marker clinici incollati / lista comma / multi-starter).
        # Prosa multi-frase non-clinica (Evoluzione, ecc.) resta prosa.
        had_clinical_atom_split = bool(
            _RX_APR_ATOM_SPLIT.search(core)
            or _RX_APR_ATOM_SPLIT_CAP.search(core)
            or _RX_APR_ATOM_SPLIT_CONJ.search(core)
            or _RX_APR_ATOM_SPLIT_COMMA.search(core)
            or _e_apr_prosa_da_atomizzare(core)
        )
        force_bullets = (
            was_bullet or header_ln is not None or had_clinical_atom_split
        )
        if force_bullets:
            atoms = _spezza_atomi_apr(core)
        else:
            atoms = [core]
        kept: List[str] = []
        for atom in atoms or [core]:
            a = _ripulisci_atomo_apr(atom)
            if transcript:
                a = _upgrade_stub_patologia_piede(a, transcript)
            if _e_frammento_apr_da_scartare(a):
                continue
            try:
                from core.anamnesi_remota_estrazione import ripulisci_prosa_riga_anamnesi

                a2 = ripulisci_prosa_riga_anamnesi(a)
                if a2:
                    a = _ripulisci_atomo_apr(a2)
                    if transcript:
                        a = _upgrade_stub_patologia_piede(a, transcript)
            except Exception:
                pass
            if a and not _e_frammento_apr_da_scartare(a):
                # Traiettoria P1 (cure/esiti attuali) → non in remota; merge orphan
                # «Risolto in N giorni» avviene dopo, su atomi già tenuti.
                if _e_p1_trajectory_in_apr(a) and not _e_orphan_risolto_apr(a):
                    continue
                kept.append(a)

        for a in kept:
            out_lines.append(f"- {a}" if force_bullets else a)

    out_lines = _merge_orphan_risolto_apr_lines(out_lines)
    # Orphan time-only («Risalenti al periodo universitario…»): attach to clear
    # clinical neighbor, else drop — before lean cleaner would discard the cue.
    try:
        from core.apr_inventiva_gate import merge_orphan_time_apr_lines

        out_lines = merge_orphan_time_apr_lines(out_lines)
    except Exception:
        pass
    # Drop P1 residui (anche dopo merge); orphan «Risolto in…» già fuso o scartato
    filtered_p1: List[str] = []
    for ln in out_lines:
        st = str(ln or "").strip()
        if not st or _e_header_apr(st):
            filtered_p1.append(ln)
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if _e_p1_trajectory_in_apr(core):
            continue
        filtered_p1.append(ln)
    out_lines = filtered_p1
    # Lean remota cleaner BEFORE dedupe: otherwise «episodio di vertigini»
    # can win over «già sofferto di vertigini» (same family, richer wording).
    try:
        from core.anamnesi_remota_cleaner import should_keep_in_anamnesi_remota

        lean_lines: List[str] = []
        for ln in out_lines:
            st = str(ln or "").strip()
            if not st or _e_header_apr(st):
                lean_lines.append(ln)
                continue
            core = re.sub(r"^[-•*]\s*", "", st).strip()
            if should_keep_in_anamnesi_remota(core):
                lean_lines.append(ln)
        out_lines = lean_lines
    except Exception:
        pass
    out_lines = _dedupe_atomi_apr_lines(out_lines)
    out_lines = _ordina_atomi_apr_lettura(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()

    # Gate grezzo→APR anti-inventiva: drop atomi non attestati + false «nessun altro»;
    # poi assicura atomi grezzo-positivi (cartilagine/microfrattura/laparoscopia…).
    if transcript and len(str(transcript or "").strip()) >= 40 and text.strip():
        try:
            from core.apr_inventiva_gate import (
                assicura_atomi_apr_da_grezzo,
                filtra_atomi_apr_inventiva,
                scrub_orphan_time_apr_text,
            )

            text = filtra_atomi_apr_inventiva(text, transcript)
            text = assicura_atomi_apr_da_grezzo(text, transcript)
            text = scrub_orphan_time_apr_text(text)
            text = "\n".join(_ordina_atomi_apr_lettura(text.split("\n"))).strip()
        except Exception:
            pass

    if transcript or step1_parsed:
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                assicura_lateralita_anatomia_e_traumi_da_grezzo,
                depura_lateralita_in_prosa_s,
            )

            step1: Dict[str, Any] = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
            if transcript and not str(step1.get("_testo_colloquio_grezzo") or "").strip():
                step1["_testo_colloquio_grezzo"] = (transcript or "")[:200000]
            new_lines: List[str] = []
            for ln in text.split("\n"):
                st = ln.strip()
                if not st:
                    new_lines.append("")
                    continue
                if _e_header_apr(st):
                    new_lines.append(st)
                    continue
                bullet = bool(re.match(r"^[-•*]\s+", st))
                core = re.sub(r"^[-•*]\s*", "", st).strip()
                fixed = depura_lateralita_in_prosa_s(
                    core, step1, transcript=transcript or ""
                ).strip()
                core_out = (fixed or core).rstrip(".")
                # Dopo depura: integra lato su anatomia/trauma se univoco nel grezzo.
                if transcript:
                    core_out = assicura_lateralita_anatomia_e_traumi_da_grezzo(
                        core_out, transcript, window=140
                    ).rstrip(".")
                    try:
                        from core.s_clinical_inventory import (
                            correggi_bilaterale_non_attestato,
                        )

                        core_out = correggi_bilaterale_non_attestato(
                            core_out, transcript
                        ).rstrip(".")
                    except Exception:
                        pass
                if _e_frammento_apr_da_scartare(core_out):
                    continue
                if re.search(r"(?i)\b(?:al|alla|del)\s+operat", core_out):
                    continue
                new_lines.append(f"- {core_out}" if bullet else core_out)
            new_lines = _merge_orphan_risolto_apr_lines(new_lines)
            try:
                from core.apr_inventiva_gate import merge_orphan_time_apr_lines

                new_lines = merge_orphan_time_apr_lines(new_lines)
            except Exception:
                pass
            new_lines_p1: List[str] = []
            for ln2 in new_lines:
                st2 = str(ln2 or "").strip()
                if not st2 or _e_header_apr(st2):
                    new_lines_p1.append(ln2)
                    continue
                core2 = re.sub(r"^[-•*]\s*", "", st2).strip()
                if _e_p1_trajectory_in_apr(core2):
                    continue
                new_lines_p1.append(ln2)
            try:
                from core.anamnesi_remota_cleaner import should_keep_in_anamnesi_remota

                lean2: List[str] = []
                for ln2 in new_lines_p1:
                    st2 = str(ln2 or "").strip()
                    if not st2 or _e_header_apr(st2):
                        lean2.append(ln2)
                        continue
                    core2 = re.sub(r"^[-•*]\s*", "", st2).strip()
                    if should_keep_in_anamnesi_remota(core2):
                        lean2.append(ln2)
                new_lines_p1 = lean2
            except Exception:
                pass
            new_lines = _dedupe_atomi_apr_lines(new_lines_p1)
            text = "\n".join(_ordina_atomi_apr_lettura(new_lines)).strip()
            # Re-gate after laterality rebuild (no reintroduce unattested).
            if transcript and len(str(transcript or "").strip()) >= 40 and text.strip():
                try:
                    from core.apr_inventiva_gate import (
                        assicura_atomi_apr_da_grezzo,
                        filtra_atomi_apr_inventiva,
                    )

                    text = filtra_atomi_apr_inventiva(text, transcript)
                    text = assicura_atomi_apr_da_grezzo(text, transcript)
                    text = "\n".join(
                        _ordina_atomi_apr_lettura(text.split("\n"))
                    ).strip()
                except Exception:
                    pass
        except Exception:
            pass

    return text if text else raw


def scrub_storia_clinica_apr_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> int:
    """Applica ``scrub_storia_clinica_apr`` su ``subjective.storia_clinica``. Ritorna 1 se modificata."""
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    if sub.get("storia_clinica_operatore"):
        return 0
    sc = str(sub.get("storia_clinica") or "")
    if not sc.strip():
        return 0
    tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
    if tr and not str(soap.get("_trascrizione_riferimento") or "").strip():
        soap["_trascrizione_riferimento"] = tr[:200000]
    step1 = step1_parsed
    if not isinstance(step1, dict):
        step1 = soap.get("_step1_parsed") if isinstance(soap.get("_step1_parsed"), dict) else None
    changed = 0

    def _lean_cleaner_after(base_sc: str) -> None:
        """Move/drop remota lean rules; capture moves from pre-scrub text."""
        nonlocal changed
        try:
            from core.anamnesi_remota_cleaner import (
                apply_moves_to_soap,
                clean_anamnesi_remota_on_soap,
                clean_storia_clinica_apr_text,
            )

            # Moves from original (scrub may drop before on_soap sees them).
            _txt, result = clean_storia_clinica_apr_text(base_sc, log_audit=True)
            apply_moves_to_soap(soap, result)
            if clean_anamnesi_remota_on_soap(soap, log_audit=False):
                changed = 1
            elif result.moved or result.dropped:
                # Text may already match; moves still count as a change.
                cur = str(sub.get("storia_clinica") or "")
                if _txt != base_sc or cur != base_sc:
                    changed = 1
        except Exception:
            pass

    try:
        from core.s_prosa_lock import soap_v1_locked

        # Approccio A: prosa continua Gemini senza bullet → solo drop stub/meta.
        # Elenco bullet (anche Gemini) → scrub deterministico (frammenti/P1/dedupe).
        if soap_v1_locked(soap):
            has_bullets = any(
                re.match(r"^[-•*]\s+", ln.strip())
                for ln in sc.replace("\r\n", "\n").split("\n")
                if ln.strip()
            )
            if not has_bullets:
                filtered = filtra_stub_frammenti_storia_clinica(sc)
                if filtered != sc:
                    sub["storia_clinica"] = filtered
                    changed = 1
            else:
                cleaned_v1 = scrub_storia_clinica_apr(
                    sc, transcript=tr, step1_parsed=step1
                )
                if cleaned_v1 != sc:
                    sub["storia_clinica"] = cleaned_v1
                    changed = 1
            _lean_cleaner_after(sc)
            return changed
    except Exception:
        pass
    cleaned = scrub_storia_clinica_apr(sc, transcript=tr, step1_parsed=step1)
    if cleaned != sc:
        sub["storia_clinica"] = cleaned
        changed = 1
    _lean_cleaner_after(sc)
    return changed


# «Per la lombalgia: … Per il ginocchio: …» sulla stessa riga
_RX_PER_DISTRETTO_SPLIT = re.compile(
    r"(?=(?<![A-Za-zÀ-ÿ])Per\s+(?:la|il|lo|l['\u2019]|i|le)\s+[^:]{1,48}:)",
    re.IGNORECASE,
)
# Variante etichette «Dolore lombare: … Dolore al ginocchio: … Bruxismo: …»
_RX_FATTORI_LABEL_SPLIT = re.compile(
    r"(?=(?<![A-Za-zÀ-ÿ])(?:"
    r"Dolore\s+(?:lombare|cervicale|al\s+ginocchio[^:]{0,24}|ginocchio)|"
    r"Bruxismo|Digrignanza|Serramento|"
    r"Per\s+(?:la|il|lo|l['\u2019]|i|le)\s+[^:]{1,48}"
    r"):)",
    re.IGNORECASE,
)
# Parentetiche senza senso tipo «(sebbene…)» / «(a seconda del riposo)»
_RX_FATTORI_PAREN_SPURIA = re.compile(
    r"\(\s*sebbene\s+[^)]{0,120}\)|"
    r"\(\s*anche\s+se\s+[^)]{0,80}\s+dipend\w*[^)]{0,40}\)|"
    r"\(\s*a\s+seconda\s+(?:del|del\s+)?riposo\s*\)|"
    r"\(\s*dipende\s+dal\s+riposo\s*\)",
    re.IGNORECASE,
)
_RX_FATTORI_SPURIA_INLINE = re.compile(
    r"(?i)(?:,?\s*)?(?:sebbene\s+camminare\s+dipenda\s+dal\s+riposo|"
    r"a\s+seconda\s+del\s+riposo)\b"
)

# Leak voce terapista / esame / piano in fattori (non moduli paziente).
_RX_FATTORI_THERAPIST_LEAK = re.compile(
    r"(?i)(?:"
    r"\b(?:si\s+)?consigliat\w*\b|"
    r"\bsi\s+consiglia\b|"
    r"\bsi\s+raccomanda\b|"
    r"\braccomandat\w*\b|"
    r"\beseguire\s+ginnastica\b|"
    r"\bginnastica\s+(?:consigliat|domiciliar|mirat|per\s+mantenere)\w*\b|"
    r"\bhomework\b|"
    r"\bautocura\s+consigliat\w*\b|"
    r"\birritazione\s+(?:del\s+)?(?:nervo\s+)?trigemino\b|"
    r"\btrigemino\s+(?:alert|irritaz\w*|da\s+monitorare)\b|"
    r"\balert\s+trigemin\w*\b|"
    r"\bpalpazion\w*\b|"
    r"\btrigger\s+point\b|"
    r"\bpiano\s+terapeutic\w*\b|"
    r"\bda\s+eseguire\s+a\s+casa\b"
    r")"
)

# Meta-filler operatore: assenza di fattori (non voce paziente).
_RX_FATTORI_META_NEGATIVO = re.compile(
    r"(?i)(?:"
    r"\bnon\s+(?:sono|è|viene|vengono)?\s*(?:stat[oie]\s+)?"
    r"(?:esplicitamente\s+)?(?:menzionat|riferit|indicat|segnalat|riportat)\w*\b|"
    r"\bnessun\w*\s+fattore\s+alleviant\w*\b|"
    r"\bfattori?\s+alleviant\w*\s+non\s+(?:riferit|menzionat|indicat|esplicit)\w*\b|"
    r"\bnon\s+(?:esplicitamente\s+)?(?:menzionat|riferit)\w*.{0,60}\bfattor"
    r")"
)

# Path-of-care / risoluzione episodio passato: non è fattore modulante attuale.
_RX_FATTORI_PATH_PASSATO = re.compile(
    r"(?i)(?:"
    r"precedenti\s+episod\w*.{0,80}risolt|"
    r"risolt[oaie]\s+con\s+(?:trattamento|fisioterap|osteopat|manipolaz|sedut)|"
    r"trattamento\s+osteopatico\s+(?:focalizzat|su\b|per\b)|"
    r"migliorat\w*\s+(?:dopo|con)\s+(?:trattamento|fisioterap|osteopat)|"
    r"risolt[oaie]\s+(?:dopo|con)\s+(?:fisioterap|osteopat|manipolaz)"
    r")"
)

# HPI attuale (voce paziente) riversato in anamnesi remota.
_RX_HPI_ATTUALE_IN_APR = re.compile(
    r"(?i)^(?:(?:la|il)\s+paziente\s+)?"
    r"(?:lamenta|riferisce|segnala|descrive)\s+"
    r"(?:anche\s+)?(?:"
    r"dolore|fastidio|alg|rigidit|limitazion|formicol|brucior|"
    r"sensazione|instabilit|gonfiore"
    r")"
)

# Framing remoto: lasciare in APR (dato/evento stabile).
_RX_APR_REMOTE_EVENT_LEAD = re.compile(
    r"(?i)^(?:(?:nel|in|il)\s+)?"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre|\d{1,2}[\/\-]\d{1,4}|\d{4})\b|"
    r"^(?:circa\s+)?(?:\d+|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
    r"molti|alcuni)\s+(?:anni|mesi|settimane)\s+fa\b|"
    r"^trauma\b|^frattur|^intervent|^distorsione|^contusion|^caduta\b|"
    r"^ha\s+subito\s+(?:un\s+)?(?:infortunio|trauma|frattur|intervent|lesione)\b"
)

# Peel imaging/stabile da mashup HPI+RM in remota.
_RX_PEEL_IMAGING_DA_HPI = re.compile(
    r"(?i)(?:,?\s*)?(?:per\s+(?:il|la)\s+qual[ei]\s+)?"
    r"(?:ha\s+(?:già\s+)?)?(?:effettuato|eseguito|fatto)\s+"
    r"(?:una?\s+)?(?:risonanza(?:\s+magnetica)?|rmn?|rx|tac|eco(?:grafia)?)"
    r"[^.\n]*"
    r"(?:(?:che|la\s+quale)\s+ha\s+evidenziat[oa]\s+[^.\n]+)?"
)

# Spezza mega-bullet multi-frase: «…. La corsa provoca…»
_RX_FATTORI_SENTENCE_SPLIT = re.compile(
    r"(?<=[.!?])\s+(?=[A-ZÀ-Ü\"«])"
)

# Etichetta sede→fattori: non spezzare la lista virgola interna (resta un dominio).
_RX_FATTORI_DOMAIN_LABEL_START = re.compile(
    r"(?i)^(?:per\s+(?:la|il|lo|l['\u2019]|i|le)\s+[^:]{1,48}:|"
    r"dolore\s+[^:]{1,40}:|"
    r"bruxismo:|digrignanza:|serramento:)"
)

# Domini per ordine leggibile fattori (allineato a elenco sintomi quando possibile).
_FATTORI_DOMAIN_ORDER: Tuple[str, ...] = (
    "cervicale",
    "cefalea",
    "spalla",
    "mano",
    "ginocchio",
    "piede",
    "lombare",
    "mandibolare",
    "generale",
)

_FATTORI_DOMAIN_RX: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("cervicale", re.compile(r"(?i)\b(?:cervicalg\w*|cervical\w*|\bcoll[oi]\b)\b")),
    ("cefalea", re.compile(r"(?i)\b(?:mal\s+di\s+testa|cefale\w*|emicran\w*|testa\s+seral)\b")),
    ("spalla", re.compile(r"(?i)\bspall")),
    ("mano", re.compile(r"(?i)\b(?:mano|polso|dit[aoi])\b")),
    ("ginocchio", re.compile(r"(?i)\bginocch")),
    ("piede", re.compile(r"(?i)\b(?:pied[ei]|alluce|cavigl)\b")),
    ("lombare", re.compile(
        r"(?i)\b(?:lombalg\w*|lombar\w*|mal\s+di\s+schiena|blocco\s+lombar|schiena)\b"
    )),
    ("mandibolare", re.compile(r"(?i)\b(?:brux|mastic|mandibol|atm|digrign)\w*")),
    ("generale", re.compile(
        r"(?i)\b(?:rigidit|tensione\s+generale|condizione|respiraz|stretching|"
        r"stress\s+lavorativ)\b"
    )),
)


def _dominio_fattore(line: str) -> str:
    """Primo dominio anatomico/sintomatico attestato nella proposizione."""
    s = str(line or "")
    for key, rx in _FATTORI_DOMAIN_RX:
        if key == "generale":
            continue
        if rx.search(s):
            return key
    if _FATTORI_DOMAIN_RX[-1][1].search(s):
        return "generale"
    return "generale"


def _bucket_ordine_fattore(line: str) -> int:
    dom = _dominio_fattore(line)
    try:
        return _FATTORI_DOMAIN_ORDER.index(dom)
    except ValueError:
        return len(_FATTORI_DOMAIN_ORDER)


def _split_virgole_fuori_paren(s: str) -> List[str]:
    """Spezza su virgole fuori da parentesi (preserva «fisioterapia (con …)»)."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in str(s or ""):
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            piece = "".join(buf).strip()
            if piece:
                parts.append(piece)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _spezza_lista_virgola_fattori(part: str) -> List[str]:
    """
    Lista piatta «A, B, C» → un fattore per elemento.

    Non tocca etichette sede («Per la lombalgia: saltelli, squat») né prosa
    multi-frase già spezzata altrove. Non spezza su «e» mid-frase.
    """
    s = re.sub(r"^[-•*]\s*", "", str(part or "").strip()).strip()
    if not s:
        return []
    if _RX_FATTORI_DOMAIN_LABEL_START.match(s):
        return [s]
    # Prosa con più frasi: lascia al sentence-split
    if re.search(r"[.!?]\s+\S", s):
        return [s]
    parts = _split_virgole_fuori_paren(s)
    if len(parts) < 2:
        return [s]
    if any(len(p) < 3 for p in parts):
        return [s]
    # Continuazioni subordinate dopo virgola → non lista fattori
    if any(
        re.match(
            r"(?i)^(?:che|cui|dove|quando|mentre|perch[eéè]|sebbene|anche\s+se)\b",
            p,
        )
        for p in parts[1:]
    ):
        return [s]
    return parts


def _spezza_proposizioni_fattore(part: str) -> List[str]:
    """Un dominio/proposizione/fattore per pezzo: label distretto, frasi, liste virgola."""
    part = re.sub(r"^[-•*]\s*", "", str(part or "").strip()).strip()
    if not part:
        return []
    pieces = [p.strip() for p in _RX_PER_DISTRETTO_SPLIT.split(part) if p.strip()]
    if len(pieces) <= 1:
        pieces = [p.strip() for p in _RX_FATTORI_LABEL_SPLIT.split(part) if p.strip()]
    if len(pieces) <= 1:
        pieces = [part]
    out: List[str] = []
    for p in pieces:
        # Mega-bullet multi-frase senza etichette → una proposizione per riga
        sents = [x.strip() for x in _RX_FATTORI_SENTENCE_SPLIT.split(p) if x.strip()]
        candidates: List[str]
        if len(sents) > 1:
            domains = {_dominio_fattore(x) for x in sents}
            if len(domains) > 1 or all(len(x) >= 28 for x in sents):
                candidates = sents
            else:
                candidates = [p]
        else:
            candidates = [p]
        for c in candidates:
            out.extend(_spezza_lista_virgola_fattori(c))
    return out


def _ripulisci_riga_fattore(line: str) -> str:
    """Prosa clinica chiara: togli parentetiche spuriosi, normalizza spazi."""
    s = re.sub(r"^[-•*]\s*", "", str(line or "")).strip()
    if not s:
        return ""
    # Meta-filler «non … menzionati fattori…» / «nessun fattore alleviante»
    if _RX_FATTORI_META_NEGATIVO.search(s):
        return ""
    # Path/risoluzione passata: non droppare qui — ``scrub_pertinenza`` estrae
    # prima verso APR, poi ripulisce i fattori.
    # Riga interamente leak terapista/piano/esame → drop
    body = re.sub(
        r"(?i)^(?:per\s+(?:la|il|lo|l['\u2019]|i|le)\s+[^:]{1,48}:|"
        r"dolore\s+[^:]{1,40}:|"
        r"bruxismo:|digrignanza:|serramento:)\s*",
        "",
        s,
    ).strip()
    if body and _RX_FATTORI_THERAPIST_LEAK.search(body):
        # Se l'intero contenuto dopo l'etichetta è leak → scarta riga
        if re.match(
            r"(?i)^(?:si\s+)?(?:consigliat|raccomandat|eseguire|irritazione|"
            r"trigemino|alert|palpazion|homework|ginnastica|piano|da\s+eseguire)",
            body,
        ) or (
            len(body) < 90
            and _RX_FATTORI_THERAPIST_LEAK.search(body)
            and not re.search(
                r"(?i)\b(?:peggiora|migliora|aumenta|riduce|allevia|"
                r"quando|se\s+sto|in\s+piedi|sedut|cammin|riposo|stress|"
                r"nervos|notte|mattin)\b",
                body,
            )
        ):
            return ""
        # Altrimenti togli solo il frammento leak inline
        s = _RX_FATTORI_THERAPIST_LEAK.sub("", s)
    s = _RX_FATTORI_PAREN_SPURIA.sub("", s)
    s = _RX_FATTORI_SPURIA_INLINE.sub("", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([.,;:])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = s.strip(" ,;.-–—")
    # Etichetta orfana («Cervicale:» / «Dolore lombare:») senza contenuto
    if re.match(
        r"(?i)^(?:per\s+(?:la|il|lo|l['\u2019]|i|le)\s+[^:]{1,48}|"
        r"dolore\s+[^:]{1,40}|bruxismo|digrignanza|serramento)\s*:\s*$",
        s,
    ):
        return ""
    return s.strip()


def scrub_fattori_modulanti_text(text: str) -> str:
    """
    Un fattore/evento per riga (bullet).

    Ordine di lettura (stabile):
    1. Spezza mashup etichettati («Per la X: … Per il Y: …»), mega-bullet multi-frase
       con domini diversi, e liste piatte «A, B, C» (una proposizione/fattore per `-`).
       Etichette sede restano raggruppate sede→fattori.
    2. Ordina per dominio (cervicale → cefalea → … → lombare → generale),
       preservando l'ordine relativo di inserimento a parità di dominio.
    Non inventa fattori assenti; non aggiunge «nessun alleviante».
    Drop meta-filler («non … menzionati…»). Path/risoluzione passata resta
    fino a ``scrub_pertinenza_sottocampi_su_soap`` (estrazione → APR).
    """
    raw = str(text or "").replace("\r\n", "\n").strip()
    if not raw:
        return raw

    # Inline «- A. - B. - C.» (export/Gemini monolinea) → newline prima di ogni bullet
    raw = re.sub(r"(?<=[.!?])\s*-\s+", "\n- ", raw)
    raw = re.sub(r"(?<![.\n])\s+-\s+(?=[A-ZÀ-Ü\"«])", "\n- ", raw)

    chunks: List[str] = []
    # Prima spezza su newline / bullet / punto-e-virgola
    for part in re.split(r"\n+|;\s*", raw):
        part = part.strip()
        if not part:
            continue
        chunks.extend(_spezza_proposizioni_fattore(part))

    kept: List[str] = []
    seen: set[str] = set()
    for c in chunks:
        cleaned = _ripulisci_riga_fattore(c)
        if not cleaned:
            continue
        if cleaned[0].islower():
            cleaned = cleaned[0].upper() + cleaned[1:]
        key = re.sub(r"\s+", " ", cleaned.lower())
        if key in seen:
            continue
        seen.add(key)
        kept.append(cleaned)

    if not kept:
        # Tutto scartato (es. solo leak terapista / meta) → campo vuoto
        return ""
    # Ordine leggibile per dominio + insert order (stabile)
    ordered = sorted(
        enumerate(kept),
        key=lambda it: (_bucket_ordine_fattore(it[1]), it[0]),
    )
    return "\n".join(f"- {x}" for _, x in ordered)


def _normalizza_path_passato_per_apr(line: str) -> str:
    """
    Converte path/risoluzione da fattori in atomo APR mergeable.
    Es. «Precedenti episodi di vertigini … risolti con trattamento osteopatico…»
    → lascia soggetto+esito, o orphan «Risolto con…» se il soggetto è già in remota.
    """
    t = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -•*;,.")
    if not t:
        return ""
    # Preferisci forma «<soggetto>: risolto con…» se c'è soggetto clinico
    m = re.search(
        r"(?i)(precedenti\s+episod\w*\s+di\s+[^,]{3,60}?)\s+"
        r"(?:sono\s+stat[oie]\s+|fu\s+|venne\s+)?risolt[oaie]\s+con\s+(.+)$",
        t,
    )
    if m:
        sog = m.group(1).strip()
        esito = m.group(2).strip(" .;")
        if sog[0].islower():
            sog = sog[0].upper() + sog[1:]
        return f"{sog}: risolto con {esito}".rstrip(".")
    m2 = re.search(r"(?i)risolt[oaie]\s+con\s+(.+)$", t)
    if m2 and _RX_APR_SOGGETTO_RISOLTO.search(t):
        if t[0].islower():
            t = t[0].upper() + t[1:]
        return t.rstrip(".")
    if t[0].islower():
        t = t[0].upper() + t[1:]
    return t.rstrip(".")


def _estrai_path_passato_da_fattori_raw(raw: str) -> List[str]:
    """Righe path/risoluzione passata da fattori (prima dello scrub drop)."""
    out: List[str] = []
    seen: set[str] = set()
    for part in re.split(r"\n+|;\s*", str(raw or "")):
        part = re.sub(r"^[-•*]\s*", "", part.strip()).strip()
        if not part or _RX_FATTORI_META_NEGATIVO.search(part):
            continue
        if not _RX_FATTORI_PATH_PASSATO.search(part):
            continue
        norm = _normalizza_path_passato_per_apr(part)
        if not norm:
            continue
        key = re.sub(r"\s+", " ", norm.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(norm)
    return out


def _e_hpi_attuale_in_apr(core: str) -> bool:
    """True se il bullet remota è voce/sintomo attuale o traiettoria P1 (non APR stabile)."""
    t = re.sub(r"\s+", " ", str(core or "").strip()).strip(" -•*;,.")
    if not t or len(t) < 8:
        return False
    # Framing remoto datato → resta APR (anni fa / mese-anno / trauma lead)
    if _RX_APR_REMOTE_EVENT_LEAD.match(t):
        return False
    # Traiettoria P1: esiti/cure recenti o sintomi post-manipolazione (→ sintomi / path)
    if _e_p1_trajectory_in_apr(t):
        return True
    if not _RX_HPI_ATTUALE_IN_APR.match(t):
        return False
    # Onset acuto / provocazione tipica HPI, o plain «lamenta dolore…»
    if re.search(
        r"(?i)\b(?:iniziat[oa]|insort[oa]|sollevando|dopo\s+aver|da\s+quando|"
        r"attualment|in\s+questi\s+giorni|nelle?\s+scorse)\b",
        t,
    ):
        return True
    # Voce paziente + sintomo senza framing remoto già escluso sopra
    return True


def _e_p1_trajectory_in_apr(core: str) -> bool:
    """
    True se il bullet è traiettoria sintomo/cure P1 (attuale/recente), non remota P2.

    Esempi: vertigini post-manipolazione; ipertermia senza data remota;
    «Risolto in tre giorni» orfano. Non tocca eventi datati «N anni fa».
    """
    t = re.sub(r"\s+", " ", str(core or "").strip()).strip(" -•*;,.")
    if not t:
        return False
    if _RX_APR_REMOTE_EVENT_LEAD.match(t):
        return False
    # Vertigini / neurovegetativi / formicolio dopo manipolazione (HPI/path attuale)
    if re.search(
        r"(?i)(?:vertigin|neurovegetativ|formicol|blocco|parestes)\w*"
        r".{0,60}post[- ]?manipolazion|"
        r"post[- ]?manipolazion\w*.{0,60}"
        r"(?:vertigin|neurovegetativ|formicol|blocco|parestes|risolt)|"
        r"dopo\s+(?:la\s+)?manipolazion\w*.{0,40}"
        r"(?:vertigin|neurovegetativ|formicol|blocco|parestes)",
        t,
    ):
        return True
    # Cure recenti senza framing remoto (ipertermia / ciclo fisio attuale)
    if re.search(r"(?i)\bipertermia\b", t) and not re.search(
        r"(?i)\b(?:anni\s+fa|\d{4}|nel\s+(?:gennaio|febbraio|marzo|aprile|maggio|"
        r"giugno|luglio|agosto|settembre|ottobre|novembre|dicembre))\b",
        t,
    ):
        return True
    # Esito acuto orfano («Risolto in tre giorni») senza soggetto + data remota
    if _e_orphan_risolto_apr(t) and re.search(
        r"(?i)\brisolt[oaie]\s+in\s+",
        t,
    ):
        return True
    # Sintomo attuale masticazione riversato in remota (voce P1) — solo se
    # formulato come problematica attuale senza framing device/terapia cronica
    if re.search(
        r"(?i)^(?:la\s+)?masticazione\s+(?:è|risulta)\s+problematic",
        t,
    ) and not re.search(r"(?i)\b(?:bite|brux|digrign)\b", t):
        return True
    return False


def _peel_imaging_apr_da_hpi(core: str) -> Tuple[str, str]:
    """
    Separa mashup HPI+imaging: (hpi_text, imaging_atom_or_empty).
    Evidence-gated sul testo già presente; non inventa.
    """
    t = re.sub(r"\s+", " ", str(core or "").strip()).strip(" -•*;,.")
    if not t:
        return "", ""
    m = _RX_PEEL_IMAGING_DA_HPI.search(t)
    if not m:
        return t, ""
    img = re.sub(r"\s+", " ", m.group(0)).strip(" ,;.")
    hpi = (t[: m.start()] + " " + t[m.end() :]).strip(" ,;.")
    hpi = re.sub(r"\s{2,}", " ", hpi).strip(" ,;.")
    # Normalizza imaging atom
    img = re.sub(
        r"(?i)^(?:per\s+(?:il|la)\s+qual[ei]\s+)?(?:ha\s+(?:già\s+)?)?",
        "",
        img,
    ).strip(" ,;.")
    if img and img[0].islower():
        img = img[0].upper() + img[1:]
    if not re.search(r"(?i)\b(?:risonanza|rmn?|rx|tac|eco|tendin|evidenziat)\b", img):
        img = ""
    return hpi, img


def _append_bullet_storia(sc: str, atom: str) -> str:
    a = re.sub(r"\s+", " ", str(atom or "").strip()).strip(" -•*;,.")
    if not a:
        return sc
    if a[0].islower():
        a = a[0].upper() + a[1:]
    low = str(sc or "").lower()
    # Dedup soft solo se quasi tutta la frase tipizzata è già presente
    key = re.sub(r"[^a-zàèéìòù0-9]+", " ", a.lower()).strip()
    if key and key in re.sub(r"[^a-zàèéìòù0-9]+", " ", low):
        return sc
    # Se è esito «…: risolto con…» e soggetto già in remota, evita doppio soggetto
    m = re.match(r"(?i)^(.{8,80}?):\s*risolt[oaie]\s+con\s+(.+)$", a)
    if m and _RX_APR_SOGGETTO_RISOLTO.search(m.group(1)):
        sog_toks = re.findall(r"[a-zàèéìòù]{5,}", m.group(1).lower())
        if sog_toks and any(t in low for t in sog_toks[:3]):
            # orphan mergeable → «Risolto con …»
            a = f"Risolto con {m.group(2).strip()}"
            if a.lower() in low:
                return sc
    bullet = f"- {a}"
    base = str(sc or "").rstrip()
    return f"{base}\n{bullet}".strip() if base else bullet


def _append_hpi_a_descrizione(ds: str, hpi: str) -> str:
    h = re.sub(r"\s+", " ", str(hpi or "").strip()).strip(" -•*;,.")
    if not h:
        return ds
    # Dedup: se i token clinici principali sono già in S
    low = str(ds or "").lower()
    toks = re.findall(
        r"(?i)\b(?:spalla|cervical|lomb|ginocch|dolor|fastid|vertigin|"
        r"sollev|tendin|formicol|instabilit)\w*\b",
        h,
    )
    if toks and sum(1 for t in toks if t.lower() in low) >= min(2, len(toks)):
        return ds
    if h[0].islower():
        h = h[0].upper() + h[1:]
    if not h.endswith((".", "!", "?")):
        h += "."
    base = str(ds or "").rstrip()
    if base and not base.endswith((".", "!", "?", ":", ";")):
        base += "."
    return f"{base} {h}".strip() if base else h


def scrub_pertinenza_sottocampi_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
) -> int:
    """
    Confini sottocampo S (deterministico, evidence-gated sul testo già presente):

    1. Meta-negativi fattori → drop (via scrub fattori).
    2. Path/risoluzione passata in fattori_allevianti → storia_clinica (APR/path).
    3. HPI attuale in storia_clinica → descrizione_sintomi; imaging stabile resta in APR.
    4. Stub hanging «presso» già gestito da ``_e_frammento_apr_da_scartare``.

    Ritorna n campi modificati. Rispetta lock prosa: sotto V1 drop HPI da remota
    senza rewrite descrizione se locked.
    """
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    n = 0
    tr = transcript or str(soap.get("_trascrizione_riferimento") or "")

    # --- Path/passato da fattori_allevianti → storia ---
    fat_raw = sub.get("fattori_allevianti")
    if fat_raw is not None:
        if isinstance(fat_raw, list):
            raw_txt = "\n".join(str(x).strip() for x in fat_raw if str(x).strip())
        else:
            raw_txt = str(fat_raw or "")
        path_lines = _estrai_path_passato_da_fattori_raw(raw_txt)
        # Drop path (+ meta) dai fattori dopo l'estrazione
        if path_lines or _RX_FATTORI_META_NEGATIVO.search(raw_txt):
            # Filtra path a mano poi scrub (meta)
            kept_parts: List[str] = []
            for part in re.split(r"\n+|;\s*", raw_txt):
                part = re.sub(r"^[-•*]\s*", "", part.strip()).strip()
                if not part:
                    continue
                if _RX_FATTORI_PATH_PASSATO.search(part):
                    continue
                if _RX_FATTORI_META_NEGATIVO.search(part):
                    continue
                kept_parts.append(part)
            raw_for_scrub = "\n".join(kept_parts)
        else:
            raw_for_scrub = raw_txt
        cleaned_fat = (
            scrub_fattori_modulanti_text(raw_for_scrub) if raw_for_scrub.strip() else ""
        )
        if cleaned_fat != raw_txt:
            sub["fattori_allevianti"] = cleaned_fat
            n += 1
        if path_lines and not sub.get("storia_clinica_operatore"):
            sc0 = str(sub.get("storia_clinica") or "")
            sc1 = sc0
            for pl in path_lines:
                sc1 = _append_bullet_storia(sc1, pl)
            if sc1 != sc0:
                # Merge orphan «Risolto con…» sul bullet soggetto se presente
                lines = sc1.replace("\r\n", "\n").split("\n")
                sc1 = "\n".join(_merge_orphan_risolto_apr_lines(lines)).strip()
                sub["storia_clinica"] = sc1
                n += 1

    # Meta anche su aggravanti (solo drop)
    fat_ag = sub.get("fattori_aggravanti")
    if fat_ag is not None:
        if isinstance(fat_ag, list):
            raw_ag = "\n".join(str(x).strip() for x in fat_ag if str(x).strip())
        else:
            raw_ag = str(fat_ag or "")
        if raw_ag.strip():
            cleaned_ag = scrub_fattori_modulanti_text(raw_ag)
            if cleaned_ag != raw_ag:
                sub["fattori_aggravanti"] = cleaned_ag
                n += 1

    # --- HPI attuale da storia → descrizione ---
    if sub.get("storia_clinica_operatore"):
        return n
    sc = str(sub.get("storia_clinica") or "")
    if not sc.strip():
        return n

    allow_ds = True
    try:
        from core.s_prosa_lock import soap_v1_locked, s_prosa_locked

        if soap_v1_locked(soap) or s_prosa_locked(soap):
            allow_ds = False
    except Exception:
        pass
    # Document-level ownership only (not global Pipeline B flag — same as S-agent).
    if (
        soap.get("_soap_browser_grezzo")
        or soap.get("_soap_pipeline_b")
        or soap.get("_s_da_compose_stabile")
        or soap.get("_soap_lock_operatore_sintomi")
        or soap.get("_operator_lock_sintomi")
    ):
        allow_ds = False

    new_lines: List[str] = []
    hpi_moved: List[str] = []
    imaging_keep: List[str] = []
    changed_sc = False
    ds_existing = str(sub.get("descrizione_sintomi") or "")
    for ln in sc.replace("\r\n", "\n").split("\n"):
        st = ln.rstrip()
        stripped = st.strip()
        if not stripped:
            new_lines.append(st)
            continue
        if _e_header_apr(stripped):
            new_lines.append(st)
            continue
        m = re.match(r"^(\s*[-•*]\s*)(.+)$", st)
        core = m.group(2).strip() if m else stripped
        if not _e_hpi_attuale_in_apr(core):
            new_lines.append(st)
            continue
        hpi, img = _peel_imaging_apr_da_hpi(core)
        if img:
            imaging_keep.append(img)
        # Sotto lock prosa: togli da remota solo se HPI già coperto in descrizione
        # (anti-duplicazione), altrimenti lascia il mashup per non perdere fatti.
        if not allow_ds:
            covered = False
            probe = hpi or core
            toks = re.findall(
                r"(?i)\b(?:spalla|cervical|lomb|ginocch|dolor|fastid|vertigin|"
                r"sollev|tendin|formicol|instabilit)\w*\b",
                probe,
            )
            ds_low = ds_existing.lower()
            if toks and sum(1 for t in toks if t.lower() in ds_low) >= min(2, len(toks)):
                covered = True
            if covered:
                changed_sc = True
                # drop HPI from remota; imaging already queued
                continue
            # Non coperto: lascia bullet originale (no loss sotto lock)
            new_lines.append(st)
            continue
        changed_sc = True
        if hpi and _e_hpi_attuale_in_apr(hpi):
            hpi_moved.append(hpi)
        elif hpi and not _e_hpi_attuale_in_apr(hpi):
            imaging_keep.append(hpi)
        # else: drop intero bullet HPI dalla remota

    if changed_sc:
        for img in imaging_keep:
            new_lines.append(f"- {img}")
        rebuilt = "\n".join(new_lines)
        rebuilt = re.sub(r"\n{3,}", "\n\n", rebuilt).strip()
        # Drop hanging stub residuali (presso) via filtro leggero
        rebuilt = filtra_stub_frammenti_storia_clinica(rebuilt)
        if rebuilt != sc:
            sub["storia_clinica"] = rebuilt
            n += 1
        if allow_ds and hpi_moved:
            ds0 = str(sub.get("descrizione_sintomi") or "")
            ds1 = ds0
            for h in hpi_moved:
                # Evidence-gate opzionale: se transcript dato, richiedi overlap token
                if tr:
                    toks = [
                        w
                        for w in re.findall(r"[a-zàèéìòù]{4,}", h.lower())
                        if w
                        not in {
                            "paziente",
                            "lamenta",
                            "riferisce",
                            "anche",
                            "dolore",
                            "per",
                            "quale",
                            "molto",
                        }
                    ]
                    tr_low = tr.lower()
                    if toks and sum(1 for w in toks[:5] if w in tr_low) < max(
                        1, min(2, len(toks[:5]))
                    ):
                        continue
                ds1 = _append_hpi_a_descrizione(ds1, h)
            if ds1 != ds0:
                sub["descrizione_sintomi"] = ds1
                n += 1
    else:
        # Anche senza HPI move: drop stub hanging presso residui
        filtered = filtra_stub_frammenti_storia_clinica(sc)
        if filtered != sc:
            sub["storia_clinica"] = filtered
            n += 1

    return n


def scrub_fattori_modulanti_su_soap(soap: Dict[str, Any]) -> int:
    """Applica scrub su ``fattori_aggravanti`` / ``fattori_allevianti``. Ritorna n campi modificati."""
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    n = 0
    for key in ("fattori_aggravanti", "fattori_allevianti"):
        val = sub.get(key)
        if val is None:
            continue
        if isinstance(val, list):
            raw = "\n".join(str(x).strip() for x in val if str(x).strip())
        else:
            raw = str(val or "")
        if not raw.strip():
            continue
        cleaned = scrub_fattori_modulanti_text(raw)
        if cleaned != raw:
            sub[key] = cleaned
            n += 1
    return n

def _skip_descrizione_sintomi_rewrite(soap: Optional[Dict[str, Any]] = None) -> bool:
    """Hard guard: Path A / Pipeline B / browser_grezzo own prosa S — no rewrite descrizione_sintomi."""
    if isinstance(soap, dict) and soap.get("_soap_browser_grezzo"):
        return True
    # Path A (phased) with usable S: phase-S owns prosa — rival rewriters skip.
    try:
        from core.soap_phased_pipeline import path_a_s_owned

        if path_a_s_owned(soap):
            return True
    except Exception:
        if isinstance(soap, dict) and (
            soap.get("_soap_phased") or soap.get("_soap_path") == "path_a"
        ):
            return True
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters, soap_pipeline_b_enabled

        if soap_pipeline_b_enabled():
            return True
        if skip_s_postwriters(soap):
            return True
    except Exception:
        pass
    return False


def finalizza_subjective_s_completezza(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, int]:
    """
    Orchestratore S-completezza in un solo passaggio deterministico (no LLM):
    motivo/HPI+domini, APR atomica+lateralità, fattori voce-paziente.
    No-op grazioso se manca subjective; senza transcript gli scrub restano
    limitati (niente restore da grezzo). Idempotente su re-entry.
    """
    if not isinstance(soap, dict):
        return {
            "motivo_s_scrubbed": 0,
            "apr_scrubbed": 0,
            "fattori_scrubbed": 0,
        }
    # Anti-dump ASR/dialogo: sempre, anche sotto V1/browser (solo drop).
    dump_n0 = scrub_dialogo_asr_da_s_su_soap(soap)
    # Light sintomi readability: only when clearly broken (no LLM; no invent).
    try:
        from core.sintomi_prose_normalize import apply_sintomi_prose_normalize_on_soap

        apply_sintomi_prose_normalize_on_soap(soap)
    except Exception:
        pass
    skip_prosa = _skip_descrizione_sintomi_rewrite(soap)
    # Canone EC/B: compose stabile + scrub APR/fattori; no rewriter distruttivi su prosa S.
    try:
        from core.soap_pipeline_ec.guards import should_run_stable_s_compose

        if should_run_stable_s_compose(soap):
            tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
            sc_before = ""
            sub0 = soap.get("subjective")
            if isinstance(sub0, dict):
                sc_before = str(sub0.get("storia_clinica") or "")
            try:
                from core.soap_s_compose import finalizza_s_ec_safe

                finalizza_s_ec_safe(soap, grezzo=tr, step1_parsed=step1_parsed)
            except Exception:
                pass
            apr_n = scrub_storia_clinica_apr_su_soap(
                soap, transcript=tr, step1_parsed=step1_parsed
            )
            # Compose già applica lo scrub APR: se la storia è cambiata, conta 1.
            if apr_n == 0 and isinstance(soap.get("subjective"), dict):
                sc_after = str(soap["subjective"].get("storia_clinica") or "")
                if sc_after != sc_before:
                    apr_n = 1
            fat_n = scrub_fattori_modulanti_su_soap(soap)
            agent_stats = _run_s_agent_stats(soap, tr, step1_parsed)
            # Dopo agent: confini sottocampo (path→APR, HPI→S, meta drop) restano.
            pert_n = scrub_pertinenza_sottocampi_su_soap(soap, transcript=tr)
            fat_n = max(fat_n, scrub_fattori_modulanti_su_soap(soap))
            dump_n = max(dump_n0, scrub_dialogo_asr_da_s_su_soap(soap))
            return {
                "motivo_s_scrubbed": 0,
                "apr_scrubbed": apr_n,
                "fattori_scrubbed": fat_n,
                "pertinenza_s": pert_n,
                "skipped_legacy": 0,
                "s_compose_stable": 1,
                "s_anti_dump": dump_n,
                **agent_stats,
            }
    except Exception:
        pass
    try:
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

        if skip_legacy_soap_rewriters(soap):
            tr_skip = transcript or str(soap.get("_trascrizione_riferimento") or "")
            agent_stats = _run_s_agent_stats(soap, tr_skip, step1_parsed)
            pert_n = scrub_pertinenza_sottocampi_su_soap(soap, transcript=tr_skip)
            dump_n = max(dump_n0, scrub_dialogo_asr_da_s_su_soap(soap))
            return {
                "motivo_s_scrubbed": 0,
                "apr_scrubbed": 0,
                "fattori_scrubbed": scrub_fattori_modulanti_su_soap(soap),
                "pertinenza_s": pert_n,
                "skipped_legacy": 1,
                "s_anti_dump": dump_n,
                **agent_stats,
            }
    except Exception:
        pass
    tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
    if tr and not str(soap.get("_trascrizione_riferimento") or "").strip():
        soap["_trascrizione_riferimento"] = tr[:200000]
    stats: Dict[str, int] = {
        "motivo_s_scrubbed": 0,
        "apr_scrubbed": scrub_storia_clinica_apr_su_soap(
            soap, transcript=tr, step1_parsed=step1_parsed
        ),
        "fattori_scrubbed": scrub_fattori_modulanti_su_soap(soap),
    }
    if not skip_prosa:
        stats["motivo_s_scrubbed"] = scrub_descrizione_sintomi_motivo_su_soap(
            soap, transcript=tr, step1_parsed=step1_parsed
        )
    elif skip_prosa:
        stats["skipped_prosa_b"] = 1
    # S completeness agent: gap report + evidence-gated patch (lock-aware).
    stats.update(_run_s_agent_stats(soap, tr, step1_parsed))
    # Dopo agent: pertinenza sottocampo (meta/path/HPI) — ultima rete di sicurezza.
    stats["pertinenza_s"] = scrub_pertinenza_sottocampi_su_soap(soap, transcript=tr)
    stats["fattori_scrubbed"] = max(
        int(stats.get("fattori_scrubbed") or 0),
        scrub_fattori_modulanti_su_soap(soap),
    )
    stats["s_anti_dump"] = max(dump_n0, scrub_dialogo_asr_da_s_su_soap(soap))
    # Evolutiva: fidelity gate anti-allucinazione (rete di sicurezza post-scrub)
    if tr and isinstance(step1_parsed, dict):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            if is_seduta_evolutiva(step1_parsed):
                from core.soap_evidence_gate import soap_evolutiva_fidelity_gate

                soap_evolutiva_fidelity_gate(soap, tr, step1_parsed=step1_parsed)
                stats["evidence_gate"] = 1
        except Exception:
            pass
    return stats


def _run_s_agent_stats(
    soap: Dict[str, Any],
    transcript: str,
    step1_parsed: Optional[Dict[str, Any]],
) -> Dict[str, int]:
    """Hook S-agent: fail-closed; returns counters for finalize stats."""
    out: Dict[str, int] = {}
    try:
        from core.soap_s_agent import run_soap_s_agent

        s_agent = run_soap_s_agent(
            soap, transcript=transcript or "", step1_parsed=step1_parsed, apply=True
        )
        if isinstance(s_agent, dict):
            out["s_agent_gaps"] = int(s_agent.get("n_gaps") or 0)
            if s_agent.get("applied"):
                out["s_agent_applied"] = 1
            if s_agent.get("skipped_reason"):
                out["s_agent_skipped"] = 1
    except Exception:
        pass
    return out


def finalizza_s_extract_quality_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    previous_soap: Optional[Dict[str, Any]] = None,
    previous_baseline: Optional[Dict[str, Any]] = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    db: Any = None,
    analisi_model: Any = None,
) -> Dict[str, int]:
    """
    Passo finale (dopo sync/memoria/box): S-completezza + allineamento A al canone S.
    Idempotente; da chiamare in coda a rianalisi / sync / export
    (anche via ``soap_corpus_gate.applica_motori_soap_corpus``).
    Con lock EC: compose stabile + scrub APR/fattori (no overwrite prosa S).
    Contratto: anti-stub, APR atomici, no leak OAP, lateralità evidence-gated.
    """
    skip_prosa = _skip_descrizione_sintomi_rewrite(soap if isinstance(soap, dict) else None)
    if skip_prosa and isinstance(soap, dict):
        tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
        dump_n = scrub_dialogo_asr_da_s_su_soap(soap)
        stats_b = {
            "motivo_s_scrubbed": 0,
            "apr_scrubbed": scrub_storia_clinica_apr_su_soap(
                soap, transcript=tr, step1_parsed=step1_parsed
            ),
            "fattori_scrubbed": scrub_fattori_modulanti_su_soap(soap),
            "coerenza_s_a": 0,
            "skipped_prosa_b": 1,
        }
        stats_b.update(_run_s_agent_stats(soap, tr, step1_parsed))
        stats_b["pertinenza_s"] = scrub_pertinenza_sottocampi_su_soap(
            soap, transcript=tr
        )
        stats_b["fattori_scrubbed"] = max(
            int(stats_b.get("fattori_scrubbed") or 0),
            scrub_fattori_modulanti_su_soap(soap),
        )
        stats_b["s_anti_dump"] = max(dump_n, scrub_dialogo_asr_da_s_su_soap(soap))
        try:
            from core.s_riapertura_segregation import (
                applica_segregazione_riapertura_su_soap,
            )

            seg = applica_segregazione_riapertura_su_soap(
                soap,
                transcript=tr,
                step1_parsed=step1_parsed,
                previous_soap=previous_soap,
            )
            if any(seg.values()):
                stats_b["riapertura_segregation"] = 1
        except Exception:
            pass
        return stats_b
    try:
        from core.soap_pipeline_ec.guards import should_run_stable_s_compose

        if should_run_stable_s_compose(soap):
            tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
            dump_n = scrub_dialogo_asr_da_s_su_soap(soap)
            try:
                from core.soap_s_compose import finalizza_s_ec_safe

                finalizza_s_ec_safe(
                    soap,
                    grezzo=tr,
                    step1_parsed=step1_parsed,
                    previous_soap=previous_soap,
                    previous_baseline=previous_baseline,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                    db=db,
                    analisi_model=analisi_model,
                )
            except Exception:
                pass
            stats = {
                "motivo_s_scrubbed": 0,
                "apr_scrubbed": scrub_storia_clinica_apr_su_soap(
                    soap, transcript=tr, step1_parsed=step1_parsed
                ),
                "fattori_scrubbed": scrub_fattori_modulanti_su_soap(soap),
                "coerenza_s_a": 0,
                "s_compose_stable": 1,
            }
            stats.update(_run_s_agent_stats(soap, tr, step1_parsed))
            stats["pertinenza_s"] = scrub_pertinenza_sottocampi_su_soap(
                soap, transcript=tr
            )
            stats["fattori_scrubbed"] = max(
                int(stats.get("fattori_scrubbed") or 0),
                scrub_fattori_modulanti_su_soap(soap),
            )
            stats["s_anti_dump"] = max(dump_n, scrub_dialogo_asr_da_s_su_soap(soap))
            try:
                from core.s_riapertura_segregation import (
                    applica_segregazione_riapertura_su_soap,
                )

                seg = applica_segregazione_riapertura_su_soap(
                    soap,
                    transcript=tr,
                    step1_parsed=step1_parsed,
                    previous_soap=previous_soap,
                )
                if any(seg.values()):
                    stats["riapertura_segregation"] = 1
            except Exception:
                pass
            return stats
    except Exception:
        pass
    try:
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

        if skip_legacy_soap_rewriters(soap):
            tr_leg = transcript or str(soap.get("_trascrizione_riferimento") or "")
            dump_n = scrub_dialogo_asr_da_s_su_soap(soap)
            out_leg = {
                "motivo_s_scrubbed": 0,
                "apr_scrubbed": 0,
                "fattori_scrubbed": 0,
                "coerenza_s_a": 0,
                "skipped_legacy": 1,
            }
            out_leg.update(_run_s_agent_stats(soap, tr_leg, step1_parsed))
            out_leg["pertinenza_s"] = scrub_pertinenza_sottocampi_su_soap(
                soap, transcript=tr_leg
            )
            out_leg["fattori_scrubbed"] = scrub_fattori_modulanti_su_soap(soap)
            out_leg["s_anti_dump"] = max(dump_n, scrub_dialogo_asr_da_s_su_soap(soap))
            return out_leg
    except Exception:
        pass
    stats = finalizza_subjective_s_completezza(
        soap, transcript=transcript, step1_parsed=step1_parsed
    )
    try:
        from core.s_riapertura_segregation import applica_segregazione_riapertura_su_soap

        seg = applica_segregazione_riapertura_su_soap(
            soap,
            transcript=transcript or "",
            step1_parsed=step1_parsed,
            previous_soap=previous_soap,
        )
        if any(seg.values()):
            stats["riapertura_segregation"] = 1
            stats.update({f"riapertura_{k}": v for k, v in seg.items() if v})
    except Exception:
        pass
    stats["coerenza_s_a"] = allinea_coerenza_s_a_su_soap(
        soap, transcript=transcript, step1_parsed=step1_parsed
    )
    return stats


def applica_guardrail_estrazione_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    previous_soap: Optional[Dict[str, Any]] = None,
) -> Dict[str, int]:
    """Applica i guardrail post-Gemini. Ritorna contatori per log/test."""
    s_stats = finalizza_subjective_s_completezza(
        soap, transcript=transcript, step1_parsed=step1_parsed
    )
    try:
        from core.s_riapertura_segregation import applica_segregazione_riapertura_su_soap

        seg = applica_segregazione_riapertura_su_soap(
            soap,
            transcript=transcript or "",
            step1_parsed=step1_parsed,
            previous_soap=previous_soap,
        )
        if any(seg.values()):
            s_stats["riapertura_segregation"] = 1
    except Exception:
        pass
    stats = {
        "ipotesi_dropped": filtra_ipotesi_assessment_ancorate(soap),
        "imaging_o_scrubbed": rimuovi_imaging_da_objective(soap),
        **s_stats,
        "coerenza_s_a": allinea_coerenza_s_a_su_soap(
            soap, transcript=transcript, step1_parsed=step1_parsed
        ),
    }
    return stats

_RX_DISTRETTI_FILO = (
    ("lombare", re.compile(r"(?i)\blomb")),
    ("ginocchio", re.compile(r"(?i)\bginocch")),
    ("cervicale", re.compile(r"(?i)\bcervical|\bcollo\b|(?:mal\s+di\s+)?capo\b")),
    (
        "mandibolare",
        re.compile(
            r"(?i)\b(?:mandibol|atm|digrign|bruxism|bite|serrament|grignament|mascella|masticaz)\b"
        ),
    ),
    ("spalla", re.compile(r"(?i)\bspall")),
    (
        "mano",
        re.compile(r"(?i)\b(?:mano|mani)\b"),
    ),
    ("piede", re.compile(r"(?i)\b(?:piede|piedi|alluce|plantare)\b")),
    ("anca", re.compile(r"(?i)\banca\b|\bcoxartros")),
)

# Leak O/A/P attaccato in coda a S (grezzo-SOAP o sync spill). Tagliare, non ricomporre.
# Non matchare «esame obiettivo» / prosa A: serve header di sezione ( : o (se…) ).
_RX_LEAK_SEZIONI_OAP = re.compile(
    r"(?i)(?:"
    r"\bOBIETTIVO(?:\s*\([^)]*\))?\s*:"
    r"|\bVALUTAZIONE\s+EVOLUTIVA(?:\s+DELLO\s+STATO\s+CLINICO)?\b"
    r"|\bVALUTAZIONE\s+PALPATORIA\s*:"
    r"|\bVALUTAZIONE\s+OBIETTIVA\s*:"
    r"|(?<![A-Za-z])ASSESSMENT\b"
    r"|\bPLAN\s*:"
    r"|\bPalpazione\s+TART\s*:"
    r")"
)

# Prosa già a etichette distretto (Step1 / operatore): non passare da compose.
# Accetta anche elenco «- Cervicale: …».
_RX_ETICHETTE_DOMINIO_S = re.compile(
    r"(?i)(?:^|[.\n]\s*|[-*•]\s+)(?:Cervicale|Lombare|Dorso-?lombare|Schiena|Ginocchio|"
    r"Masticazione|Spalla|Mascella|Mandibola|Mano|Arto\s+superiore|Piede|Dorsale|"
    r"Cefalea\s+e\s+ATM|Percorso\s+di\s+cure)"
    r"(?:\s+(?:sinistr\w*|destr\w*))?\s*:"
)

# Stub etichettato: «Distretto: Fastidio» senza modificatore attestato.
_RX_STUB_ETICHETTA_LINE = re.compile(
    r"(?im)^(?:[-*•]\s+)?(?P<label>Cervicale|Lombare|Dorso-?lombare|Schiena|Ginocchio|"
    r"Masticazione|Spalla|Mascella|Mandibola|Mano|Piede|Dorsale)"
    r"(?P<lat>\s+(?:sinistr\w*|destr\w*))?\s*:\s*"
    r"(?P<body>Fastidio|Dolore|Rigidit[aà]|Limitazione)\.?\s*$"
)

# Etichetta dominio: «Label: body» sempre; «Label, body» solo per distretto nudo
# (Cervicale/Lombare/…), non per *algia che è nome del sintomo in prosa continua.
_RX_LABEL_DOMINIO_COLON = re.compile(
    r"(?i)(?:^|(?<=[.!?])\s+|(?<=\n)\s*)"
    r"(?P<label>Cervicale|Cervicalgia|Lombare|Lombalgia|Dorso-?lombare|Schiena|"
    r"Ginocchio|Gonalgia|Masticazione|Spalla|Mascella|Mandibola|Mano|"
    r"Arto\s+superiore|Cefalea\s+e\s+ATM|Piede|Dorsale|"
    r"Percorso\s+di\s+cure)"
    r"(?P<lat>\s+(?:sinistr\w*|destr\w*))?\s*:\s+"
)
_RX_LABEL_DOMINIO_COMMA = re.compile(
    r"(?i)(?:^|(?<=[.!?])\s+|(?<=\n)\s*)"
    r"(?P<label>Cervicale|Lombare|Dorso-?lombare|Schiena|Ginocchio|"
    r"Masticazione|Spalla|Mascella|Mandibola|Mano|Piede|Dorsale)"
    r"(?P<lat>\s+(?:sinistr\w*|destr\w*))?\s*,\s+"
)
_RX_LABEL_DOMINIO_INLINE = re.compile(
    r"(?i)(?:^|(?<=[.!?])\s+|(?<=\n)\s*)"
    r"(?:"
    r"(?P<label>Cervicale|Cervicalgia|Lombare|Lombalgia|Dorso-?lombare|Schiena|"
    r"Ginocchio|Gonalgia|Masticazione|Spalla|Mascella|Mandibola|Mano|"
    r"Arto\s+superiore|Cefalea\s+e\s+ATM|Piede|Dorsale|"
    r"Percorso\s+di\s+cure)"
    r"(?P<lat>\s+(?:sinistr\w*|destr\w*))?\s*:\s+"
    r"|"
    r"(?P<label2>Cervicale|Lombare|Dorso-?lombare|Schiena|Ginocchio|"
    r"Masticazione|Spalla|Mascella|Mandibola|Mano|Piede|Dorsale)"
    r"(?P<lat2>\s+(?:sinistr\w*|destr\w*))?\s*,\s+"
    r")"
)

_RX_PATH_CURA_FRASE = re.compile(
    r"(?i)\b(?P<full>Percorso\s+di\s+cure(?:\s+gi[aà]\s+intrapreso)?\s*:?\s*"
    r"(?P<body>[^.]+))\."
)

_RX_MOTIVO_APERTURA = re.compile(
    r"(?is)^(?P<pre>Come\s+motivo\s+di\s+consulto\s+riferisce)\s+"
    r"(?P<body>.+?)(?=\n\s*[-*•]\s|\Z)"
)

_RX_ELENCO_BULLET_LINE = re.compile(
    r"(?im)^[-*•]\s+(?P<label>[^:\n]+):\s*(?P<body>.+)$"
)

# Nested «Label:» dentro body di un bullet (prosa narrativa mash)
_RX_NESTED_DOMAIN_LABEL = re.compile(
    r"(?i)(?P<label>Arto\s+superiore|Cefalea\s+e\s+ATM|Masticazione|Mano|"
    r"Spalla|Lombare|Cervicale|Ginocchio|Piede|Anca(?:\s+e\s+coscia)?|"
    r"Percorso\s+di\s+cure)"
    r"(?P<lat>\s+(?:sinistr\w*|destr\w*))?\s*:\s+"
)

_DOMAIN_LABEL_CANON = {
    "cervicale": "Cervicale",
    "lombare": "Lombare",
    "ginocchio": "Ginocchio",
    "mandibolare": "Masticazione",
    "spalla": "Spalla",
    "mano": "Mano",
    "piede": "Piede",
    "path": "Percorso di cure",
}

_DOMAIN_ORDER_ELENCO = (
    "cervicale",
    "lombare",
    "spalla",
    "mano",
    "ginocchio",
    "mandibolare",
    "piede",
    "path",
)

_STUB_BODY_ONLY = re.compile(
    r"(?i)^(fastidio|dolore|rigidit[aà]|limitazione)\.?$"
)

# Dump SOAP già organizzato (non narrativa paziente) — non usarlo per enrich S.
_RX_SOAP_DUMP_ORGANIZZATO = re.compile(
    r"(?i)^\s*(?:SUBJECTIVE|S\s*:\s*(?:Motivo|Descrizione)|Motivo\s+del\s+consulto|"
    r"Anamnesi\s+patologic|Fattori\s+aggravanti|"
    r"OBIETTIVO\s*:|ASSESSMENT\b|PLAN\s*:)"
)

# Finestre tipiche di esame/comando (non conteggiare come sintomo paziente).
_RX_EXAM_ONLY_HINT = re.compile(
    r"(?i)\b(?:palpazion\w*|trigger\s+(?:point|ginocchio|iaca)|"
    r"devi\s+(?:stendere|spingere)|spingi\s+e\s+distendi|"
    r"spingi\s+con\s+il\s+piede|toccare\s+con\s+il\s+piede|"
    r"pianta\s+del\s+piede|dove\s+spingo|"
    r"allunga\s+(?:il\s+)?ginocchio|"
    r"mano\s+(?:sinistra|destra)\s*\.|dietro\s+la\s+schiena|"
    r"inversione\s+ed\s+eversione|(?:sul|il)\s+lettino|"
    r"all['\u2019]?esame|obiettivo\s*:|rom\b|"
    r"non\s+(?:mi\s+)?d[aà]\s+problem|"
    r"sul\s+volto\s+sticky)\b"
)

# Negazione sintomo in finestra anatomica (no falso positivo inventario).
_RX_SINTOMO_NEGATO = re.compile(
    r"(?i)\b(?:non\s+(?:mi\s+)?d[aà]\s+problem|"
    r"non\s+(?:ti\s+|mi\s+|gli\s+)?(?:ha\s+|ho\s+|hai\s+)?"
    r"(?:fatto\s+)?(?:pi[uù]\s+)?male|"
    r"non\s+(?:fa|d[aà])\s+(?:pi[uù]\s+)?(?:male|fastid)|"
    r"senza\s+(?:dolor|fastid|problem)|"
    r"rimess\w*\s+a\s+posto)\b"
)

# Aggettivo anatomico nudo dopo «riferisce» (apertura monca).
_RX_MONCA_ADJ = re.compile(
    r"(?i)(?P<pre>(?:come\s+motivo\s+di\s+consulto\s+)?riferisce)\s+"
    r"(?P<adj>lombare|cervicale|dorsale|sacrale|mandibolare)\b"
    r"(?!\s*(?:dolor|alg|rigid|blocc|fastid|acut|cronic|insort|limitaz))"
)

_ADJ_TO_ALGIA = {
    "lombare": ("lombalgia", re.compile(r"(?i)\blombalg\w*")),
    "cervicale": ("cervicalgia", re.compile(r"(?i)\bcervicalg\w*|mal\s+di\s+collo")),
    "dorsale": ("dorsalgia", re.compile(r"(?i)\bdorsalg\w*")),
    "sacrale": ("dolore sacrale", re.compile(r"(?i)\bsacralg\w*|dolor\w*\s+sacr")),
    "mandibolare": (
        "dolore mandibolare",
        re.compile(r"(?i)\b(?:dolor\w*\s+mandibol|bruxism|atm)\b"),
    ),
}

# «…, ha sviluppato una lombalgia acuta» ridondante dopo monca espansa.
_RX_SVILUPPATO_ALGIA = re.compile(
    r"(?i),\s*ha\s+sviluppato\s+(?:una?\s+)?(?P<algia>lombalgia|cervicalgia|dorsalgia|"
    r"gonalgia|sacralgia)\s+(?P<qual>acuta\w*|cronic\w*)?"
)

# «con inizialmente era / si è sentita completamente bloccata…»
_RX_CON_INIZIALMENTE_BLOCCO = re.compile(
    r"(?i),\s*con\s+inizialmente\s+"
    r"(?:era\s+|si\s+(?:è|e)\s+(?:sentit[oa]\s+)?)"
    r"(?:completamente\s+)?"
    r"(?:bloccata|bloccato|bloccati|bloccate)\b"
    r"(?:\s*,?\s*(?:e\s+)?)?"
    r"(?P<imp>impossibilit[aà]\b)?"
)

# Compenso senza lato: «compensare sulla gamba» / «compensare sulla».
_RX_COMPENSO_SENZA_LATO = re.compile(
    r"(?i)\b(?P<head>compens\w*\s+(?:sulla|sul|verso\s+la|alla)\s+"
    r"(?:gamba|arto)?)\s*(?P<tail>(?![^\s,.;]*(?:destr|sinistr|dx|sx)\b)[,.;]|$)"
)
_RX_COMPENSO_LATO_TR = re.compile(
    r"(?i)\bcompens\w*.{0,40}?\b(?:sulla|sul|alla|al|verso\s+la)?\s*"
    r"(?:gamba\s+|arto\s+)?(?P<lato>destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b"
)

# Capitalizzazione spuriosa dopo virgola mid-frase (mesi / avverbi / «La paziente»).
_RX_CAP_DOPO_VIRGOLA = re.compile(
    r"(?i)(?<=,)\s+(?P<w>"
    r"Dal|Dalla|Dallo|Dai|Dalle|Dopo|Prima|Durante|Secondo|Circa|"
    r"A|Ad|In|Con|Per|Su|Tra|Fra|Da|"
    r"La|Il|Lo|Le|I|Gli|"
    r"Sente|Sentiva|Ha|Aveva|Di|Del|Della|"
    r"Gennaio|Febbraio|Marzo|Aprile|Maggio|Giugno|Luglio|Agosto|"
    r"Settembre|Ottobre|Novembre|Dicembre"
    r")\b"
)

# «riferisce il paziente lamenta …» → drop soggetto ridondante.
_RX_RIFERISCE_PAZIENTE_LAMENTA = re.compile(
    r"(?i)\briferisce\s+(?:il|la)\s+paziente\s+(?:lamenta|riferisce|segnala|descrive)\s+"
)

# «Ginocchio: Di camminare…» → «Ginocchio: di camminare…»
_RX_LABEL_DI_INFINITO = re.compile(
    r"(?i)\b(?P<label>Ginocchio|Lombare|Cervicale|Spalla|Mascella|Piede)"
    r"(?:\s+(?:sinistr\w*|destr\w*))?\s*:\s*Di\s+"
)

# Sede spostata: «blocco … della parte destra» senza lombare.
_RX_BLOCCO_PARTE_SENZA_SEDE = re.compile(
    r"(?i)\bblocco\s+(?:completo\s+)?(?:della\s+|nella\s+)?"
    r"parte\s+(?P<lato>destr\w*|sinistr\w*)\b"
    r"(?!\s+(?:della\s+|nella\s+)?(?:regione\s+|zona\s+)?lomb)"
)

# Cornice follow-up spuria su contenuto da prima visita / motivo acuto.
_RX_NOVITA_FRAME = re.compile(
    r"(?i)^\s*novit[aà]\s+di\s+questa\s+seduta\s*:\s*"
)
_RX_ANDAMENTO_FOLLOWUP_HINT = re.compile(
    r"(?i)\b(?:rispetto\s+(?:alla|alle)\s+sedute?\s+precedent|"
    r"rispetto\s+all['\u2019]?ultima\s+seduta|"
    r"in\s+miglioramento|in\s+peggioramento|"
    r"come\s+la\s+volta\s+scorsa|dalla\s+seduta\s+precedente)\b"
)

# Doppio lead: «Come motivo… riferisce X, La paziente lamenta …»
_RX_DOPPIO_LEAD_MOTIVO = re.compile(
    r"(?i)^(?P<head>Come\s+motivo\s+di\s+consulto\s+riferisce\s+)"
    r"(?P<label>[^.]{2,48}?),\s+"
    r"(?:la|il)\s+paziente\s+(?:lamenta|riferisce|segnala|descrive)\s+"
    r"(?P<body>.+)$"
)

# «Ginocchio sinistro: Il destro operato» → lato coerente sul lemma operato.
_RX_LABEL_OPERATO_CONFLITTO = re.compile(
    r"(?i)\b(?P<label>Ginocchio)(?:\s+(?P<label_lat>sinistr\w*|destr\w*))?\s*:\s*"
    r"(?:Il|Lo|La)\s+(?P<body_lat>destro|sinistro|destra|sinistra)\s+"
    r"(?P<op>operat\w*)\b"
)

# Frammenti bruxismo orfani (soggetto mancante / ASR spezzato).
_RX_BRUXISMO_ORFANO = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s)|,\s*)"
    r"(?:"
    r"dal\s+familiare\s+e\s+che\s+si\s+manifesta[^.!?]*"
    r"|l\s+familiare\s+e\s+che\s+si\s+manifesta[^.!?]*"
    r"|e\s+che\s+si\s+manifesta\s+con\s+(?:tensioni|bruxismo)[^.!?]*"
    r")"
    r"(?=[.!?]|$)"
)

# «. l familiare e che si manifesta…» → bruxismo clinico leggibile.
_RX_L_FAMILIARE_BRUX = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s))"
    r"l\s+familiare\s+e\s+che\s+si\s+manifesta\s+"
    r"(?P<rest>[^.!?]*)"
)

# Mashup lead: «riferisce lombalgia, di essere giunta… un dolore insorto»
_RX_MOTIVO_JUNK_DI_ESSERE = re.compile(
    r"(?i)(?P<head>Come\s+motivo\s+di\s+consulto\s+riferisce\s+"
    r"(?P<label>lombalgia|cervicalgia|dorsalgia|gonalgia))"
    r"\s*,\s*di\s+essere\s+giunt[ao]\s+.{0,120}?"
    r"(?P<body>(?:un\s+)?dolore\s+insort\w*)"
)

# «con il dolore l'ha lasciata completamente bloccata»
_RX_CON_IL_DOLORE_HA = re.compile(
    r"(?i),\s*con\s+il\s+dolore\s+l['\u2019]?ha\s+lasciat[ao]\s+"
    r"(?:completamente\s+)?bloccata\b"
)

# ASR spezzato: «anza frequente» ← digrignanza / serranza.
_RX_ANZA_FREQUENTE = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s)|,\s*)anza\s+frequente\b"
)

# --- Completezza HPI (SOCRATES) su motivo S: sede ± lato da grezzo ----------
# Contratto: ogni filone clinico in descrizione_sintomi dovrebbe esporre
# carattere + sede; sui segmenti bilaterali anche il lato se nel colloquio.

_RX_DOLORE_SENZA_SEDE = re.compile(
    r"(?i)\b(?P<pre>un\s+)?dolore\b(?!\s+"
    r"(?:lombare|cervicale|dorsale|sacrale|toracico|toracica|"
    r"articolare|mandibolare|muscolare|"
    r"al\s+|alla\s+|ai\s+|alle\s+|del\s+|della\s+|di\s+))"
)

_RX_GAMBA_ADL_SENZA_LATO = re.compile(
    r"(?i)\b(?P<head>"
    r"accavallar\w*\s+(?:la\s+)?|"
    r"(?:indossare|mettere)\s+(?:i\s+)?calzini\s+(?:alla\s+|sulla\s+)?|"
    r"calzini\s+(?:alla\s+|sulla\s+)|"
    r"(?:alla|sulla|la)\s+"
    r")gamba\b(?!\s*(?:destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b)"
)

_RX_PARTE_LOMBARE_SENZA_LATO = re.compile(
    r"(?i)\b(?P<head>parte|regione|zona)\s+lombare\b"
    r"(?!\s*(?:destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b)"
)

_RX_LATO_GAMBA_GREZZO = re.compile(
    r"(?:accavall\w*|calzin\w*).{0,48}?\b(?:gamba\s+)?"
    r"(?P<lato>destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b|"
    r"\bgamba\s+(?P<lato2>destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b"
    r".{0,48}?(?:accavall\w*|calzin\w*)",
    re.IGNORECASE,
)

_RX_LATO_LOMBARE_GREZZO = re.compile(
    r"(?:parte|regione|zona|lato)\s+(?P<lato>destr\w*|sinistr\w*)\w*"
    r".{0,50}?\blomb|"
    r"\blomb\w*.{0,50}?(?:parte|regione|zona|lato)\s+"
    r"(?P<lato2>destr\w*|sinistr\w*)",
    re.IGNORECASE,
)


def _norm_lato_fem(raw: str) -> Optional[str]:
    t = (raw or "").lower().strip()
    if t.startswith("destr") or t == "dx":
        return "destra"
    if t.startswith("sinistr") or t == "sx":
        return "sinistra"
    return None


def _lato_da_grezzo_per_adl_gamba(transcript: str) -> Optional[str]:
    """Lato gamba da grezzo vicino ad ADL (accavallare/calzini), non da comandi seduta."""
    tr = str(transcript or "")
    if not tr:
        return None
    # Escludi finestre tipiche di comando terapista
    tr_work = re.sub(
        r"(?i)(?:devi|stendere|spingi|trigger|obiettivo\s*:).{0,40}gamba\s+"
        r"(?:destr\w*|sinistr\w*)",
        " ",
        tr,
    )
    m = _RX_LATO_GAMBA_GREZZO.search(tr_work)
    if m:
        return _norm_lato_fem(m.group("lato") or m.group("lato2") or "")
    # Fallback clinico: lato della regione lombare riferito dal paziente
    m2 = _RX_LATO_LOMBARE_GREZZO.search(tr_work)
    if m2:
        return _norm_lato_fem(m2.group("lato") or m2.group("lato2") or "")
    return None


def _lato_da_grezzo_per_lombare(transcript: str) -> Optional[str]:
    tr = str(transcript or "")
    if not tr:
        return None
    m = _RX_LATO_LOMBARE_GREZZO.search(tr)
    if m:
        return _norm_lato_fem(m.group("lato") or m.group("lato2") or "")
    return None


def _assicura_sede_su_carattere(text: str) -> str:
    """
    SOCRATES Site: se c'è sindrome (lombalgia/…) e «dolore» senza sede, ancorala.
    Es. lombalgia + «un dolore insorto» → «un dolore lombare insorto».
    """
    s = str(text or "")
    head = s[:280]
    if re.search(r"(?i)\blombalg", head) and _RX_DOLORE_SENZA_SEDE.search(s):
        # Solo la prima occorrenza nel blocco motivo (evita ginocchio)
        cut = re.search(r"(?i)\bGinocchio\s*:", s)
        zone_end = cut.start() if cut else len(s)
        zone = s[:zone_end]

        def _repl(m: re.Match) -> str:
            pre = m.group("pre") or ""
            return f"{pre}dolore lombare"

        zone2, n = _RX_DOLORE_SENZA_SEDE.subn(_repl, zone, count=1)
        if n:
            return zone2 + s[zone_end:]
    if re.search(r"(?i)\bcervicalg", head) and _RX_DOLORE_SENZA_SEDE.search(s):
        cut = re.search(r"(?i)\bGinocchio\s*:", s)
        zone_end = cut.start() if cut else len(s)
        zone = s[:zone_end]

        def _repl_c(m: re.Match) -> str:
            pre = m.group("pre") or ""
            return f"{pre}dolore cervicale"

        zone2, n = _RX_DOLORE_SENZA_SEDE.subn(_repl_c, zone, count=1)
        if n:
            return zone2 + s[zone_end:]
    return s


def _assicura_lateralita_segmenti_da_grezzo(text: str, transcript: str) -> str:
    """
    SOCRATES Site±lato: segmenti bilaterali citati senza lato → completa dal grezzo
    se il paziente lo ha dichiarato (ADL / regione / anatomia / trauma), senza inventare.
    """
    s = str(text or "")
    tr = str(transcript or "")
    if not s or not tr:
        return s

    lato_g = _lato_da_grezzo_per_adl_gamba(tr)
    if lato_g and _RX_GAMBA_ADL_SENZA_LATO.search(s):
        s = _RX_GAMBA_ADL_SENZA_LATO.sub(
            lambda m: f"{m.group('head')}gamba {lato_g}",
            s,
        )

    lato_l = _lato_da_grezzo_per_lombare(tr)
    if lato_l and _RX_PARTE_LOMBARE_SENZA_LATO.search(s):
        s = _RX_PARTE_LOMBARE_SENZA_LATO.sub(
            lambda m: f"{m.group('head')} lombare {lato_l}",
            s,
            count=1,
        )

    # Inventario anatomia + traumi/interventi: finestra univoca sul grezzo (no LLM).
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            assicura_lateralita_anatomia_e_traumi_da_grezzo,
        )

        s = assicura_lateralita_anatomia_e_traumi_da_grezzo(s, tr, window=140)
    except Exception:
        pass
    return s


def _taglia_leak_sezioni_oap(text: str) -> str:
    """
    Se S contiene spill O/A/P (OBIETTIVO / ASSESSMENT / PLAN / TART…),
    conserva solo la testa sintomatica. No-op se il leak è quasi tutto il testo.
    """
    s = str(text or "")
    m = _RX_LEAK_SEZIONI_OAP.search(s)
    if not m:
        return s
    head = s[: m.start()].strip().rstrip(" :;,")
    if len(head) < 40:
        return s
    return head


def _e_dump_soap_organizzato(transcript: str) -> bool:
    """True se il «grezzo» è già un SOAP organizzato (non dialogo/ASR paziente)."""
    tr = str(transcript or "").lstrip()
    if not tr or len(tr) < 40:
        return False
    head = tr[:1200]
    if _RX_SOAP_DUMP_ORGANIZZATO.search(head):
        return True
    # Header multipli O/A/P nella prima porzione senza dialoghi tipici ASR
    n_sec = len(
        re.findall(
            r"(?i)\b(?:SUBJECTIVE|OBJECTIVE|OBIETTIVO\s*:|ASSESSMENT\b|PLAN\s*:)\b",
            head,
        )
    )
    if n_sec >= 2 and not re.search(
        r"(?i)\b(?:allora|quindi|ecco|va\s+bene|mi\s+spiega|che\s+succede)\b",
        head,
    ):
        return True
    return False


def _transcript_per_hpi_s(transcript: str) -> str:
    """
    Usa solo narrativa paziente pre-O/A/P.
    Hard rule corpus: mai arricchire S da dump SOAP organizzato.
    """
    tr = str(transcript or "")
    if not tr:
        return tr
    if _e_dump_soap_organizzato(tr):
        return ""
    m = _RX_LEAK_SEZIONI_OAP.search(tr)
    if m and m.start() >= 40:
        return tr[: m.start()].strip()
    return tr


def _ha_etichette_dominio_s(text: str) -> bool:
    """True se la prosa ha già etichette «Distretto:» (struttura Step1 da non ricomporre)."""
    s = str(text or "").strip()
    if not s:
        return False
    # Solo «:» — «lombare, a dicembre…» è monca post-novità, non struttura etichettata.
    return bool(_RX_ETICHETTE_DOMINIO_S.search(s))


def _e_stub_motivo_s(text: str) -> bool:
    """True se S è stub etichettato (Distretto: Fastidio/Dolore) o troppo corto vs grezzo ricco."""
    s = str(text or "").strip()
    if not s:
        return True
    if _RX_STUB_ETICHETTA_LINE.search(s):
        return True
    # Una sola etichetta + body corto senza onset/ADL/percorso
    if _ha_etichette_dominio_s(s) and len(s) < 90:
        if not re.search(
            r"(?i)\b(?:da\s+\d|mese|ann|notte|ortoped|fisiot|infiltraz|"
            r"risonanza|\brm\b|impossibil|accavall|calzin|compens)\b",
            s,
        ):
            return True
    return False


def _serve_integra_filoni_da_grezzo(text: str, transcript: str) -> bool:
    """
    Inventario-first: integra filoni se grezzo ha domini assenti in S.
    Anche con etichette Step1 (anti-stub corpus: ~90% multi-domain).
    """
    tr = str(transcript or "")
    s = str(text or "")
    if not tr or not s:
        return False
    needed = _inventario_domini_da_grezzo(tr)
    present = _filoni_nel_testo(s)
    if needed - present:
        return True
    # Etichette stub: lascia passare integra (no-op se già presenti) + espandi dopo
    if _e_stub_motivo_s(s) and needed:
        return True
    # Prosa libera senza etichette: integra sempre i mancanti (già coperto sopra)
    return False


def _canon_label_dominio(raw: str) -> Tuple[str, str]:
    """Ritorna (chiave dominio, etichetta display senza lato)."""
    lab = re.sub(r"\s+", " ", str(raw or "").strip())
    low = lab.lower()
    lat = ""
    m_lat = re.search(r"(?i)\s+(sinistr\w*|destr\w*)$", lab)
    if m_lat:
        lat = m_lat.group(1).lower()
        lab = lab[: m_lat.start()].strip()
        low = lab.lower()
    if low.startswith("percorso"):
        return "path", "Percorso di cure"
    if low.startswith("cervical") or low in ("collo",):
        return "cervicale", "Cervicale"
    if low.startswith("dorso") or low in ("schiena", "dorsale"):
        if "lomb" in low or low == "schiena":
            return "lombare", "Dorso-lombare" if "dorso" in low or low == "schiena" else "Lombare"
        return "lombare", "Dorsale"
    if low.startswith("lomb"):
        return "lombare", "Lombare"
    if low.startswith("ginocch") or low.startswith("gonalg"):
        return "ginocchio", "Ginocchio"
    if low.startswith(("mastica", "mascell", "mandib", "brux")) or low.startswith(
        "cefalea"
    ):
        return "mandibolare", "Masticazione"
    if low.startswith("spall"):
        return "spalla", "Spalla"
    if low.startswith("mano") or low.startswith("arto superiore"):
        return "mano", "Mano"
    if low.startswith(("pied", "alluce", "plantar")):
        return "piede", "Piede"
    if low.startswith("anca"):
        return "lombare", "Lombare"
    return "", lab


def _dominio_key_da_chunk(chunk: str) -> str:
    s = str(chunk or "")
    if re.search(r"(?i)\bpercorso\s+di\s+cure\b", s):
        return "path"
    # Mano/parestesia prima di spalla (evita mash arto superiore → spalla)
    if re.search(
        r"(?i)\b(?:addorment\w*|parestes\w*|formicol\w*|intorpid\w*).{0,40}\bmano|"
        r"\bmano.{0,40}(?:addorment|parestes|formicol|intorpid)",
        s,
    ):
        return "mano"
    for name, rx in _RX_DISTRETTI_FILO:
        if rx.search(s):
            return name
    return ""


def _lato_da_chunk_dominio(key: str, chunk: str) -> str:
    """Lato attestato nel segmento (no invent); forma breve per etichetta."""
    s = str(chunk or "")
    if key == "ginocchio":
        m = re.search(
            r"(?i)\bginocch\w*\s+(?P<l>sinistr\w*|destr\w*)|"
            r"\b(?P<l2>sinistr\w*|destr\w*)\s+ginocch",
            s,
        )
        if m:
            raw = (m.group("l") or m.group("l2") or "").lower()
            if raw.startswith("sinistr"):
                return "sinistro"
            if raw.startswith("destr"):
                return "destro"
    if key == "spalla":
        m = re.search(
            r"(?i)\bspall\w*\s+(?P<l>sinistr\w*|destr\w*)|"
            r"\b(?P<l2>sinistr\w*|destr\w*)\s+spall",
            s,
        )
        if m:
            raw = (m.group("l") or m.group("l2") or "").lower()
            if raw.startswith("sinistr"):
                return "sinistra"
            if raw.startswith("destr"):
                return "destra"
    if key == "mano":
        m = re.search(
            r"(?i)\b(?:mano|mani)\s+(?P<l>sinistr\w*|destr\w*)|"
            r"\b(?P<l2>sinistr\w*|destr\w*)\s+(?:mano|mani)|"
            r"(?:a\s+)?(?P<l3>sinistra|destra).{0,40}(?:addorment|parestes)|"
            r"(?:addorment|parestes).{0,40}(?P<l4>sinistr\w*|destr\w*)",
            s,
        )
        if m:
            raw = (
                m.group("l") or m.group("l2") or m.group("l3") or m.group("l4") or ""
            ).lower()
            if raw.startswith("sinistr"):
                return "sinistra"
            if raw.startswith("destr"):
                return "destra"
    if key == "piede":
        m = re.search(
            r"(?i)\b(?:piede|piedi|alluce)\s+(?P<l>sinistr\w*|destr\w*)|"
            r"\b(?P<l2>sinistr\w*|destr\w*)\s+(?:piede|piedi|alluce)",
            s,
        )
        if m:
            raw = (m.group("l") or m.group("l2") or "").lower()
            if raw.startswith("sinistr"):
                return "sinistro"
            if raw.startswith("destr"):
                return "destro"
    return ""


def _norm_frase_per_dedupe(s: str) -> str:
    """Normalizza frase per near-dedupe (case, punteggiatura, prefissi riferisce)."""
    t = re.sub(r"\s+", " ", str(s or "")).strip().lower()
    t = re.sub(
        r"(?i)^(?:riferisce(?:\s+inoltre)?|il\s+familiare\s+segnala)\s+",
        "",
        t,
    )
    t = re.sub(r"[.;:,!?]+$", "", t).strip()
    t = re.sub(r"\s+", " ", t)
    return t


def _frasi_sono_near_dup(a: str, b: str) -> bool:
    na, nb = _norm_frase_per_dedupe(a), _norm_frase_per_dedupe(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # Contenimento sostanziale (evita ri-append lead HPI / FANS già nel body)
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(shorter) >= 20 and shorter in longer:
        return True
    return False


def _dedupe_frasi_merge(frasi: List[str]) -> List[str]:
    """Dedupe sentence-level: drop near-duplicates preservando ordine."""
    out: List[str] = []
    for raw in frasi:
        chunk = re.sub(r"\s+", " ", str(raw or "")).strip(" ;,")
        if not chunk:
            continue
        # Spezza blob multi-frase prima del confronto
        parts = re.split(r"(?<=[.!?])\s+", chunk)
        for p in parts:
            p = p.strip(" ;,")
            if not p:
                continue
            if any(_frasi_sono_near_dup(p, prev) for prev in out):
                continue
            out.append(p)
    return out


def _collapse_frasi_ripetute_in_body(body: str) -> str:
    """Safety net: collassa frasi identiche/near-dup ripetute nello stesso bullet."""
    t = re.sub(r"\s+", " ", str(body or "")).strip()
    if not t:
        return ""
    merged = _dedupe_frasi_merge([t])
    out = " ".join(merged).strip()
    # Regex extra: stesso periodo ripetuto in coda («X. X. X.»)
    out = re.sub(
        r"(?i)(\b([^.!?]{8,}[.!?])\s*)(\2\s*)+",
        r"\1",
        out,
    )
    return re.sub(r"\s{2,}", " ", out).strip()


def _is_pure_brux_mastic_sentence(p: str) -> bool:
    """Frase solo brux/masticazione, senza token di altri distretti S."""
    if not p or not p.strip():
        return False
    has_bm = bool(
        re.search(
            r"(?i)\b(?:bruxism|digrign|serrament|grignament|masticaz)\b",
            p,
        )
    )
    if not has_bm:
        return False
    return not bool(
        re.search(
            r"(?i)\b(?:lomb|cervical|ginocch|spall|mano|percorso|ortoped|"
            r"schiena|collo|capo|notturn|fans|antinfiamm|calzin|accavall)\b",
            p,
        )
    )


def _strip_brux_mastic_da_altro_dominio(key: str, body: str) -> str:
    """Toglie da lombare/path/… solo spam atomico o frasi pure brux/mastic."""
    if key == "mandibolare":
        return body
    t = str(body or "")
    if not t:
        return t
    parts = re.split(r"(?<=[.!?])\s+", t)
    kept: List[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # Spam ripetuto «Riferisce bruxismo.»
        if re.match(r"(?i)^(?:riferisce\s+)?bruxismo\.?$", p):
            continue
        if _is_pure_brux_mastic_sentence(p):
            continue
        kept.append(p if p.endswith((".", "!", "?")) else p + ".")
    return " ".join(kept).strip()


def _rialloca_brux_mastic_da_buckets(
    by_key: Dict[str, List[str]],
    labels: Dict[str, str],
) -> None:
    """Sposta frasi pure brux/mastic da altri bucket → mandibolare (inplace)."""
    moved: List[str] = []
    for key in list(by_key.keys()):
        if key == "mandibolare":
            continue
        frasi = by_key.get(key) or []
        if not frasi:
            continue
        kept_frasi: List[str] = []
        for fr in frasi:
            parts = re.split(r"(?<=[.!?])\s+", str(fr or "").strip())
            local: List[str] = []
            for p in parts:
                p = p.strip()
                if not p:
                    continue
                if re.match(r"(?i)^(?:riferisce\s+)?bruxismo\.?$", p):
                    moved.append(p if p.endswith(".") else p + ".")
                    continue
                if _is_pure_brux_mastic_sentence(p):
                    moved.append(p if p.endswith((".", "!", "?")) else p + ".")
                    continue
                local.append(p)
            if local:
                kept_frasi.append(" ".join(local))
        by_key[key] = kept_frasi
    if not moved:
        return
    existing = by_key.setdefault("mandibolare", [])
    for m in moved:
        if not any(_frasi_sono_near_dup(m, e) for e in existing):
            existing.append(m)
    labels.setdefault("mandibolare", "Masticazione")


def _strip_template_meta_placeholders(text: str) -> str:
    """Rimuove leak meta «se riferito/detto/attestata» da clausole definitive."""
    t = str(text or "")
    if not t:
        return t
    t = re.sub(
        r"(?i)\s*\(?\s*anche\s+notturno\s*/\s*a\s+riposo\s+se\s+riferito\s*\)?",
        " (anche notturno / a riposo)",
        t,
    )
    t = re.sub(
        r"(?i),?\s*con\s+miglioramento\s+dopo\s+terapia\s+se\s+detto",
        ", con miglioramento dopo terapia",
        t,
    )
    t = re.sub(
        r"(?i)\s+se\s+(?:riferito|detto|attestata)\b",
        "",
        t,
    )
    t = re.sub(r"(?i)\s+\(es\.\s+([^)]+)\)\s+se\s+attestata", r" (\1)", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ;,")


def _merge_frasi_dominio(key: str, frasi: List[str]) -> str:
    """Join + dedupe + anti-cross-contaminate per un bullet dominio."""
    deduped = _dedupe_frasi_merge(frasi)
    merged = re.sub(r"\s{2,}", " ", " ".join(deduped)).strip()
    merged = _strip_template_meta_placeholders(merged)
    merged = _strip_brux_mastic_da_altro_dominio(key, merged)
    return _collapse_frasi_ripetute_in_body(merged)


def _pulisci_body_dominio(key: str, body: str, *, label_has_lat: bool) -> str:
    t = re.sub(r"\s+", " ", str(body or "")).strip(" ;,.")
    if not t:
        return ""
    t = _strip_template_meta_placeholders(t)
    t = _strip_brux_mastic_da_altro_dominio(key, t)
    t = _collapse_frasi_ripetute_in_body(t)
    if not t:
        return ""
    # Togli prefissi ridondanti se il lato è già sull'etichetta
    if key == "ginocchio":
        t = re.sub(
            r"(?i)^(?:al|il)\s+ginocchio(?:\s+(?:sinistr\w*|destr\w*))?\s+"
            r"(?:persiste\s+(?:un\s+)?)?",
            "",
            t,
        ).strip()
        if label_has_lat:
            t = re.sub(r"(?i)^(sinistr\w*|destr\w*)\s+", "", t).strip()
    elif key == "spalla":
        t = re.sub(
            r"(?i)^(?:alla|la)\s+spalla(?:\s+(?:sinistr\w*|destr\w*))?\s+",
            "",
            t,
        ).strip()
    elif key == "mandibolare":
        t = re.sub(
            r"(?i)^(?:il\s+familiare\s+segnala|riferisce(?:\s+inoltre)?)\s+",
            "",
            t,
        ).strip()
    elif key == "cervicale":
        t = re.sub(
            r"(?i)^(?:riferisce(?:\s+inoltre)?\s+)",
            "",
            t,
        ).strip()
    elif key == "path":
        t = re.sub(
            r"(?i)^percorso\s+di\s+cure(?:\s+gi[aà]\s+intrapreso)?\s*:?\s*",
            "",
            t,
        ).strip()
    t = _collapse_frasi_ripetute_in_body(t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    if t and not t.endswith((".", "!", "?")):
        t += "."
    return t


def _e_formato_elenco_domini(text: str) -> bool:
    """True se già elenco bullet etichettati (con o senza lead breve)."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    bullets = [ln for ln in lines if re.match(r"^[-*•]\s+\S", ln)]
    labeled = [ln for ln in bullets if _RX_ELENCO_BULLET_LINE.match(ln)]
    if len(labeled) < 1:
        return False
    non_bullets = [ln for ln in lines if not re.match(r"^[-*•]\s+", ln)]
    # Elenco-only (niente «Come motivo…»)
    if not non_bullets:
        return True
    # Lead + bullets: maggioranza labeled
    return len(labeled) >= max(1, len(lines) - 2)


def _split_nested_labels_in_bullet_body(label: str, body: str) -> List[Tuple[str, str]]:
    """
    Spezza «Spalla: … Arto superiore: … Cefalea e ATM: …» in atomi (label, body).
    Corpus-general: etichette narrative → canone dominio.
    """
    raw_lab = str(label or "").strip()
    raw_body = str(body or "").strip()
    if not raw_body:
        return [(raw_lab, "")] if raw_lab else []
    matches = list(_RX_NESTED_DOMAIN_LABEL.finditer(raw_body))
    if not matches:
        return [(raw_lab, raw_body)]
    out: List[Tuple[str, str]] = []
    head = raw_body[: matches[0].start()].strip(" ;,.")
    if head:
        out.append((raw_lab, head))
    elif raw_lab:
        # Nested starts immediately: keep parent label only if it still has meaning later
        pass
    for i, m in enumerate(matches):
        nest_lab = (m.group("label") or "").strip()
        nest_lat = (m.group("lat") or "").strip()
        if nest_lat:
            nest_lab = f"{nest_lab} {nest_lat}".strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw_body)
        nest_body = raw_body[start:end].strip(" ;,.")
        if nest_body or nest_lab:
            out.append((nest_lab, nest_body))
    if not out and raw_lab:
        out.append((raw_lab, raw_body))
    return out


def _fans_senza_recupero_attestato(transcript: str) -> bool:
    try:
        from core.s_clinical_inventory import _fans_senza_recupero_da_grezzo

        return bool(_fans_senza_recupero_da_grezzo(transcript))
    except Exception:
        tr = str(transcript or "")
        if not tr:
            return False
        return bool(
            re.search(
                r"(?i)(?:antinfiammator|\bfans\b).{0,160}"
                r"(?:senza\s+recupero|scarso\s+beneficio|poca\s+risposta|"
                r"movimento.{0,50}ridu|non\s+passa|resta\s+limitat)",
                tr,
            )
        )


def _completa_bullets_da_grezzo(
    lead: str,
    bullets: List[str],
    transcript: str,
) -> Tuple[str, List[str]]:
    """
    Polish elenco: split nested labels; path/FANS/mano/masticazione evidence-gated.
    Nessun invent; nessuna stringa paziente-specifica.
    """
    tr = str(transcript or "")
    expanded: List[Tuple[str, str]] = []
    for ln in bullets:
        m = _RX_ELENCO_BULLET_LINE.match(ln.strip())
        if not m:
            expanded.append(("", ln.strip()))
            continue
        for lab, body in _split_nested_labels_in_bullet_body(
            m.group("label"), m.group("body")
        ):
            if body or lab:
                expanded.append((lab, body))

    # Rebuild labeled bullets with canon keys
    by_key: Dict[str, List[str]] = {k: [] for k in _DOMAIN_ORDER_ELENCO}
    labels: Dict[str, str] = {}
    leftovers: List[str] = []
    for lab, body in expanded:
        if not lab:
            if body:
                leftovers.append(body)
            continue
        key, canon = _canon_label_dominio(lab)
        if not key:
            leftovers.append(f"{lab}: {body}".strip(": "))
            continue
        lat = _lato_da_chunk_dominio(key, lab + " " + body)
        if not lat:
            m2 = re.search(r"(?i)\s+(sinistr\w*|destr\w*)$", lab.strip())
            lat = m2.group(1).lower() if m2 else ""
        display = f"{canon} {lat}".strip() if lat else canon
        labels[key] = display
        if body:
            # Conserva anche stub nudi: perdere il dominio è peggio;
            # anti-stub espande a monte / in arricchisci_completezza.
            # Near-dedupe: non accumulare la stessa HPI più volte.
            existing = by_key.setdefault(key, [])
            if not any(_frasi_sono_near_dup(body, e) for e in existing):
                existing.append(body)

    blob = " ".join(
        " ".join(v) for v in by_key.values()
    ).lower() + " " + (lead or "").lower()

    # Path from grezzo
    if tr and not re.search(
        r"(?i)percorso\s+di\s+cure|valutazione\s+ortoped|infiltraz|"
        r"fisioterap|osteopat",
        blob,
    ):
        try:
            from core.s_clinical_inventory import path_cura_lines

            for pl in path_cura_lines(tr):
                m = re.search(
                    r"(?i)percorso\s+di\s+cure(?:\s+gi[aà]\s+intrapreso)?\s*:?\s*(.+)$",
                    pl,
                )
                body = (m.group(1) if m else pl).strip(" .")
                if body:
                    by_key["path"].append(body)
                    labels["path"] = "Percorso di cure"
        except Exception:
            cues = _path_cura_attestato_grezzo(tr)
            if len(cues) >= 2:
                by_key["path"].append(", ".join(cues[:6]))
                labels["path"] = "Percorso di cure"

    # FANS senza recupero → slot HPI sul dominio dominante (cervicale > lombare > altro)
    if tr and _fans_senza_recupero_attestato(tr):
        fans_slot = (
            "assunzione di antinfiammatori/FANS senza recupero utile della mobilità"
        )
        target = (
            "cervicale"
            if by_key.get("cervicale")
            else (
                "lombare"
                if by_key.get("lombare")
                else next(
                    (
                        k
                        for k in _DOMAIN_ORDER_ELENCO
                        if by_key.get(k) and k not in ("path", "mandibolare", "mano")
                    ),
                    "cervicale",
                )
            )
        )
        fans_rx = re.compile(
            r"(?i)\s*(?:assunzione di\s+)?antinfiammatori/FANS[^.]*\.?"
            r"|\s*(?:antinfiammator|\bfans\b)[^.]*\.?"
        )
        for k, frasi in list(by_key.items()):
            if k in (target, "path"):
                continue
            cleaned: List[str] = []
            for f in frasi:
                if re.search(r"(?i)(?:antinfiammator|\bfans\b)", f):
                    f2 = fans_rx.sub("", f).strip(" ;,.")
                    if f2:
                        cleaned.append(f2)
                else:
                    cleaned.append(f)
            by_key[k] = cleaned
        if not any(
            re.search(r"(?i)(?:antinfiammator|\bfans\b)", f)
            for f in (by_key.get(target) or [])
        ):
            by_key.setdefault(target, []).append(fans_slot)
            labels.setdefault(
                target, _DOMAIN_LABEL_CANON.get(target, target.capitalize())
            )
        else:
            # Già presente: non ri-append; collassa eventuali FANS multipli
            cleaned_t: List[str] = []
            fans_kept = False
            for f in by_key.get(target) or []:
                if re.search(r"(?i)(?:antinfiammator|\bfans\b)", f):
                    if fans_kept:
                        # Tieni solo la prima menzione FANS
                        f2 = fans_rx.sub("", f).strip(" ;,.")
                        if f2 and not any(
                            _frasi_sono_near_dup(f2, c) for c in cleaned_t
                        ):
                            cleaned_t.append(f2)
                        continue
                    fans_kept = True
                if not any(_frasi_sono_near_dup(f, c) for c in cleaned_t):
                    cleaned_t.append(f)
            by_key[target] = cleaned_t

    # Mano / masticazione / spalla da grezzo se bullet assente; upgrade lato se manca
    if tr:
        present = {k for k, v in by_key.items() if v}
        needed = _inventario_domini_da_grezzo(tr)
        # Inventario locale: mano/masticazione (anche oltre brux)
        if re.search(
            r"(?i)(?:addorment\w*.{0,50}mano|mano.{0,50}addorment|"
            r"parestes\w*.{0,40}mano|mano.{0,40}parestes)",
            tr,
        ):
            needed.add("mano")
        if re.search(
            r"(?i)(?:fastidio|difficolt).{0,80}masticazion|"
            r"masticazion[ei].{0,100}(?:cibi|duro|impiant)",
            tr,
        ):
            needed.add("mandibolare")
        builders = {
            "mano": _frase_mano_da_grezzo,
            "mandibolare": _frase_brux_o_masticazione_da_grezzo,
            "spalla": _frase_spalla_da_grezzo,
            "ginocchio": _frase_ginocchio_da_grezzo,
            "cervicale": _frase_cervicale_da_grezzo,
            "lombare": _frase_lombare_da_grezzo,
            "piede": _frase_piede_da_grezzo,
        }
        for dom in (
            "mano",
            "mandibolare",
            "spalla",
            "ginocchio",
            "cervicale",
            "lombare",
            "piede",
        ):
            if dom in needed and dom not in present:
                fr = builders[dom](tr) if dom in builders else ""
                if fr:
                    fr2 = re.sub(
                        r"(?i)^(?:riferisce\s+inoltre|il\s+familiare\s+segnala)\s+",
                        "",
                        fr,
                    ).strip()
                    if fr2:
                        existing = by_key.setdefault(dom, [])
                        if not any(_frasi_sono_near_dup(fr2, e) for e in existing):
                            existing.append(fr2)
                        labels[dom] = _DOMAIN_LABEL_CANON.get(dom, dom.capitalize())
        # Upgrade laterality su spalla/mano già presenti senza lato
        for dom, helper_name in (
            ("spalla", "lateralita_spalla_chirurgica_da_grezzo"),
            ("mano", "lateralita_parestesia_mano_da_grezzo"),
        ):
            if not by_key.get(dom):
                continue
            disp = labels.get(dom) or ""
            body_blob = " ".join(by_key[dom])
            if re.search(r"(?i)\b(?:sinistr|destr)", disp + " " + body_blob):
                continue
            try:
                from core import lateralita_chiarimenti_anamnesi as _latmod

                lat = getattr(_latmod, helper_name)(tr)
            except Exception:
                lat = None
            if lat in ("destra", "sinistra"):
                canon = _DOMAIN_LABEL_CANON.get(dom, dom.capitalize())
                labels[dom] = f"{canon} {lat}"
                # Inietta anche nel body se manca
                patched: List[str] = []
                for f in by_key[dom]:
                    if re.search(r"(?i)\b(?:sinistr|destr)", f):
                        patched.append(f)
                    elif dom == "spalla" and re.search(r"(?i)spall", f):
                        patched.append(
                            re.sub(
                                r"(?i)\bspalla\b",
                                f"spalla {lat}",
                                f,
                                count=1,
                            )
                        )
                    elif dom == "mano" and re.search(r"(?i)\bmano\b", f):
                        patched.append(
                            re.sub(
                                r"(?i)\bmano\b",
                                f"mano {lat}",
                                f,
                                count=1,
                            )
                        )
                    else:
                        patched.append(f)
                by_key[dom] = patched

    _rialloca_brux_mastic_da_buckets(by_key, labels)

    out_bullets: List[str] = []
    for key in _DOMAIN_ORDER_ELENCO:
        frasi = by_key.get(key) or []
        if not frasi:
            continue
        merged = _merge_frasi_dominio(key, frasi)
        display = labels.get(key) or _DOMAIN_LABEL_CANON.get(key, key.capitalize())
        has_lat = bool(re.search(r"(?i)\b(?:sinistr|destr)", display))
        body = _pulisci_body_dominio(key, merged, label_has_lat=has_lat)
        if not body:
            continue
        out_bullets.append(f"- {display}: {body}")
    for left in leftovers:
        if left and left not in " ".join(out_bullets):
            out_bullets.append(f"- {left}" if not left.startswith("-") else left)
    return lead, out_bullets


def _abbrevia_lead_motivo(body: str, main_key: str) -> str:
    """Lead breve: 1–2 clausole sul motivo principale, senza mash di altri domini."""
    t = re.sub(r"\s+", " ", str(body or "")).strip(" ;,.")
    if not t:
        return ""
    # Taglia alla prima frase di un altro dominio evidente
    other_rx = []
    for name, rx in _RX_DISTRETTI_FILO:
        if name != main_key:
            other_rx.append(rx)
    # Clausole separate da ". " o da " Inoltre"/" Al "
    parts = re.split(r"(?<=[.!?])\s+|(?=\s+(?:Inoltre|Al\s+ginocch|Il\s+familiare)\b)", t)
    kept: List[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if kept and any(rx.search(p) for rx in other_rx):
            break
        kept.append(p)
        # Lead corto: stop dopo ~1 frase sostanziale
        if len(" ".join(kept)) > 90 and kept:
            break
    lead = " ".join(kept).strip(" ;,.")
    # Se ancora troppo lungo e mash di virgole, tieni prime 2 clausole
    if len(lead) > 140:
        bits = [b.strip() for b in re.split(r",\s*", lead) if b.strip()]
        if len(bits) >= 2:
            lead = ", ".join(bits[:2])
    if lead and not lead.endswith((".", "!", "?")):
        lead += "."
    return lead


def _estrai_path_da_testo(text: str) -> Tuple[str, str]:
    """Rimuove frase percorso cure; ritorna (testo_senza, body_path)."""
    s = str(text or "")
    m = _RX_PATH_CURA_FRASE.search(s)
    if not m:
        return s, ""
    body = (m.group("body") or "").strip()
    s2 = (s[: m.start()] + " " + s[m.end() :]).strip()
    s2 = re.sub(r"\s{2,}", " ", s2)
    return s2, body


def _segmenti_etichettati(text: str) -> List[Tuple[str, str, str]]:
    """
    Parse «Label: body» / «Label, body» in (key, label_display, body).
    """
    s = str(text or "").strip()
    if not s:
        return []
    # Già bullet
    if _RX_ELENCO_BULLET_LINE.search(s):
        out: List[Tuple[str, str, str]] = []
        for ln in s.splitlines():
            m = _RX_ELENCO_BULLET_LINE.match(ln.strip())
            if not m:
                continue
            key, canon = _canon_label_dominio(m.group("label"))
            if not key:
                continue
            lat = _lato_da_chunk_dominio(key, m.group("label") + " " + m.group("body"))
            label = f"{canon} {lat}".strip() if lat else canon
            out.append((key, label, m.group("body").strip()))
        return out

    matches = list(_RX_LABEL_DOMINIO_INLINE.finditer(s))
    if not matches:
        return []
    out2: List[Tuple[str, str, str]] = []
    for i, m in enumerate(matches):
        start_body = m.end()
        end_body = matches[i + 1].start() if i + 1 < len(matches) else len(s)
        body = s[start_body:end_body].strip(" ;,.")
        raw_lab = (m.group("label") or m.group("label2") or "").strip()
        key, canon = _canon_label_dominio(raw_lab)
        if not key:
            continue
        lat_g = (m.group("lat") or m.group("lat2") or "").strip()
        if lat_g:
            lat = lat_g.lower()
            if key == "ginocchio" and lat.startswith("sinistr"):
                lat = "sinistro"
            elif key == "ginocchio" and lat.startswith("destr"):
                lat = "destro"
            elif key == "spalla" and lat.startswith("sinistr"):
                lat = "sinistra"
            elif key == "spalla" and lat.startswith("destr"):
                lat = "destra"
        else:
            lat = _lato_da_chunk_dominio(key, body)
        label = f"{canon} {lat}".strip() if lat else canon
        if body:
            out2.append((key, label, body))
    return out2


def _bucket_frasi_per_dominio(text: str) -> Dict[str, List[str]]:
    """Assegna frasi/clausole a bucket dominio via inventario regex."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    buckets: Dict[str, List[str]] = {k: [] for k in _DOMAIN_ORDER_ELENCO}
    if not s:
        return buckets
    # Spezza per frasi; sotto-spezza su «Inoltre» / «Al ginocchio» / familiare
    frasi = re.split(
        r"(?<=[.!?])\s+|(?=\s*(?:Inoltre|Al\s+ginocch|Il\s+familiare|Riferisce\s+inoltre)\b)",
        s,
    )
    for fr in frasi:
        fr = fr.strip(" ;,")
        if not fr:
            continue
        key = _dominio_key_da_chunk(fr)
        if not key:
            # Brux/mastic orfani → mandibolare (non contaminare ultimo bucket)
            if re.search(
                r"(?i)\b(?:bruxism|digrign|serrament|grignament|masticaz)\b",
                fr,
            ):
                buckets["mandibolare"].append(fr)
                continue
            # Accoda all'ultimo bucket non vuoto se possibile
            for k in reversed(_DOMAIN_ORDER_ELENCO):
                if buckets[k]:
                    buckets[k][-1] = buckets[k][-1].rstrip(". ") + ". " + fr
                    break
            continue
        existing = buckets[key]
        if not any(_frasi_sono_near_dup(fr, e) for e in existing):
            existing.append(fr)
    return buckets


def formatta_descrizione_sintomi_elenco_domini(
    text: str, *, transcript: str = ""
) -> str:
    """
    Formato canone S sintomi: lead breve (motivo) + elenco ``- Label: body`` per dominio.

    Deterministico, idempotente se già ben formato. Non inventa fatti.
    """
    s = str(text or "").strip()
    if not s or len(s) < 12:
        return s
    tr = str(transcript or "")

    if _e_formato_elenco_domini(s):
        # Polish idempotente + completezza evidence-gated (path/FANS/mano split)
        lines = [ln.rstrip() for ln in s.splitlines()]
        lead_parts: List[str] = []
        bullets: List[str] = []
        for ln in lines:
            st = ln.strip()
            if not st:
                continue
            if re.match(r"^[-*•]\s+", st):
                m = _RX_ELENCO_BULLET_LINE.match(st)
                if m:
                    bullets.append(st if st.startswith("-") else re.sub(r"^[*•]\s+", "- ", st))
                else:
                    bullets.append(re.sub(r"^[*•]\s+", "- ", st))
            else:
                lead_parts.append(st)
        lead = re.sub(r"\s+", " ", " ".join(lead_parts)).strip()
        # Righe «Label: body» senza «-» (anti-stub a volte le lascia nude) → bullet
        still_lead: List[str] = []
        for part in lead_parts:
            p = str(part or "").strip()
            if not p:
                continue
            if re.match(r"(?i)^come\s+motivo\s+di\s+consulto\b", p):
                continue
            m_lab = _RX_LABEL_DOMINIO_COLON.match(p) or _RX_LABEL_DOMINIO_COMMA.match(
                p
            )
            if m_lab:
                lab = (m_lab.group("label") or "").strip()
                lat = (m_lab.group("lat") or "").strip()
                body = p[m_lab.end() :].strip()
                if lab:
                    display = f"{lab} {lat}".strip() if lat else lab
                    bullets.append(
                        f"- {display}: {body}" if body else f"- {display}:"
                    )
                    continue
            still_lead.append(p)
        lead = re.sub(r"\s+", " ", " ".join(still_lead)).strip()
        lead = re.sub(
            r"(?i)^\s*come\s+motivo\s+di\s+consulto\s+"
            r"(?:riferisce\s+|segnala\s+|lamenta\s+)?",
            "",
            lead,
        ).strip()
        # Sezione sintomi: apre sui bullet, senza cornice fissa
        if bullets:
            lead = ""
        if not bullets:
            return s
        lead, bullets = _completa_bullets_da_grezzo(lead, bullets, tr)
        out = "\n".join(bullets) if not lead else f"{lead}\n\n" + "\n".join(bullets)
        if not out:
            out = "\n".join(bullets)
        if tr:
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    assicura_lateralita_anatomia_e_traumi_da_grezzo,
                )

                parts = out.split("\n")
                fixed: List[str] = []
                for ln in parts:
                    if ln.strip().startswith("-"):
                        fixed.append(
                            assicura_lateralita_anatomia_e_traumi_da_grezzo(
                                ln, tr, window=140
                            )
                        )
                    else:
                        fixed.append(ln)
                out = "\n".join(fixed)
            except Exception:
                pass
        return out.strip()

    s, path_body = _estrai_path_da_testo(s)
    buckets: Dict[str, List[str]] = {k: [] for k in _DOMAIN_ORDER_ELENCO}
    labels: Dict[str, str] = {}
    lead = ""
    main_key = ""

    m_lead = _RX_MOTIVO_APERTURA.match(s)
    if m_lead:
        lead_body_raw = m_lead.group("body").strip()
        rest_after = s[m_lead.end() :].strip()
        # Prima frase = motivo; resto (anche etichette) → bucket
        m_sent = re.search(r"[.!?]\s+", lead_body_raw)
        if m_sent:
            lead_core = lead_body_raw[: m_sent.end()].strip()
            rest = (lead_body_raw[m_sent.end() :] + " " + rest_after).strip()
        else:
            lead_core = lead_body_raw
            rest = rest_after
        main_key = (
            _dominio_key_da_chunk(lead_core)
            or _dominio_key_da_chunk(s)
            or "lombare"
        )
        keys_in_lead = {n for n, rx in _RX_DISTRETTI_FILO if rx.search(lead_core)}
        if len(keys_in_lead) > 1:
            rest = (lead_core + " " + rest).strip()
            main_key = next(
                (n for n, rx in _RX_DISTRETTI_FILO if rx.search(lead_core)),
                main_key,
            )
            short = _abbrevia_lead_motivo(lead_core, main_key)
        else:
            short = _abbrevia_lead_motivo(lead_core, main_key)
            # Seed HPI nel bucket solo se rest non ha già un segmento etichettato
            # per lo stesso dominio (evita lead_core + Cervicale grezzo identici).
            rest_keys = {k for k, _, _ in _segmenti_etichettati(rest)}
            if lead_core and main_key not in rest_keys:
                buckets[main_key].append(lead_core)
                labels[main_key] = _DOMAIN_LABEL_CANON.get(
                    main_key, main_key.capitalize()
                )
        lead = f"{m_lead.group('pre')} {short}".strip()
        if lead and not lead.endswith("."):
            lead += "."
        # Non tenere la cornice in testa: i fatti sono già nei bucket/bullet
        if re.match(r"(?i)^\s*come\s+motivo\s+di\s+consulto\b", lead):
            lead = ""
    else:
        rest = s

    segs = _segmenti_etichettati(rest)
    if segs:
        first_m = _RX_LABEL_DOMINIO_INLINE.search(rest)
        preface = rest[: first_m.start()].strip() if first_m else ""
        if preface:
            pk = _dominio_key_da_chunk(preface) or segs[0][0]
            buckets.setdefault(pk, []).append(preface)
            labels.setdefault(
                pk, _DOMAIN_LABEL_CANON.get(pk, pk.capitalize())
            )
            if not lead:
                main_key = pk
                # Nessuna cornice «Come motivo di consulto» — apre sui bullet
                lead = ""
        for key, lab, body in segs:
            # Spezza coda «. Lombalgia, …» / «. Cervicalgia…» attaccata ad altro dominio
            chunks = re.split(
                r"(?i)(?<=[.!?])\s+(?=(?:Lombalgia|Cervicalgia|Gonalgia|Dorsalgia)\b)",
                body,
            )
            if len(chunks) > 1:
                existing = buckets.setdefault(key, [])
                if chunks[0].strip() and not any(
                    _frasi_sono_near_dup(chunks[0].strip(), e) for e in existing
                ):
                    existing.append(chunks[0].strip())
                labels[key] = lab
                for ch in chunks[1:]:
                    ch = ch.strip()
                    if not ch:
                        continue
                    ck = _dominio_key_da_chunk(ch)
                    if not ck:
                        ck = key
                    existing_c = buckets.setdefault(ck, [])
                    if not any(_frasi_sono_near_dup(ch, e) for e in existing_c):
                        existing_c.append(ch)
                    labels.setdefault(
                        ck, _DOMAIN_LABEL_CANON.get(ck, ck.capitalize())
                    )
            else:
                existing = buckets.setdefault(key, [])
                if body and not any(_frasi_sono_near_dup(body, e) for e in existing):
                    existing.append(body)
                labels[key] = lab
        if not lead and segs:
            key0, _lab0, body0 = segs[0]
            main_key = key0
            # Apre sull'elenco domini, senza prefisso fisso «Come motivo di consulto»
            lead = ""
    else:
        for key, frasi in _bucket_frasi_per_dominio(rest).items():
            if not frasi:
                continue
            # Evita doppio seed se già messo da lead_core
            for fr in frasi:
                if any(
                    fr.lower().rstrip(".") == x.lower().rstrip(".")
                    for x in buckets.get(key) or []
                ):
                    continue
                buckets[key].append(fr)

    if path_body:
        buckets["path"].append(path_body)
        labels["path"] = "Percorso di cure"

    _rialloca_brux_mastic_da_buckets(buckets, labels)

    if not lead:
        for key in _DOMAIN_ORDER_ELENCO:
            if buckets.get(key):
                # Nessun lead formulaico: la S sintomi apre sui bullet dominio
                lead = ""
                break

    bullets_out: List[str] = []
    for key in _DOMAIN_ORDER_ELENCO:
        frasi = buckets.get(key) or []
        if not frasi:
            continue
        merged = _merge_frasi_dominio(key, frasi)
        lat = _lato_da_chunk_dominio(key, merged)
        if key in labels and re.search(r"(?i)\b(?:sinistr|destr)", labels[key]):
            display = labels[key]
            has_lat = True
        else:
            base = _DOMAIN_LABEL_CANON.get(key) or labels.get(key) or key.capitalize()
            display = f"{base} {lat}".strip() if lat else base
            has_lat = bool(lat)
        body = _pulisci_body_dominio(key, merged, label_has_lat=has_lat)
        if not body:
            continue
        # Non eliminare il dominio per stub nudo: anti-stub espande a monte;
        # qui preferiamo tenere il bullet piuttosto che perdere il filone.
        bullets_out.append(f"- {display}: {body}")

    if not bullets_out:
        return (
            s.strip()
            if not path_body
            else (s + f" Percorso di cure: {path_body}.").strip()
        )

    if tr:
        lead, bullets_out = _completa_bullets_da_grezzo(lead, bullets_out, tr)

    # Non stampare cornice «Come motivo di consulto…» in testa alla sezione
    if lead and re.match(
        r"(?i)^\s*come\s+motivo\s+di\s+consulto\b", lead
    ):
        lead = ""
    out = f"{lead}\n\n" + "\n".join(bullets_out) if lead else "\n".join(bullets_out)
    if tr:
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                assicura_lateralita_anatomia_e_traumi_da_grezzo,
            )

            parts = out.split("\n")
            fixed: List[str] = []
            for ln in parts:
                if ln.strip().startswith("-"):
                    fixed.append(
                        assicura_lateralita_anatomia_e_traumi_da_grezzo(
                            ln, tr, window=140
                        )
                    )
                else:
                    fixed.append(ln)
            out = "\n".join(fixed)
        except Exception:
            pass
    return out.strip()


def arricchisci_completezza_hpi_motivo_s(text: str, *, transcript: str = "") -> str:
    """
    Completa slot HPI mancanti in prosa S usando solo ciò che è nel colloquio:
    sede sul carattere, lateralità da grezzo, filoni concomitanti documentati
    se omessi nella prosa troncata, durata/onset e percorso cure attestati.
    """
    s = str(text or "").strip()
    if not s:
        return s
    s = _taglia_leak_sezioni_oap(s)
    s = _strip_novita_frame_se_non_followup(s)
    tr = _transcript_per_hpi_s(transcript)
    if not tr:
        # Dump SOAP / grezzo inutilizzabile: solo riparazioni locali + formato elenco
        return formatta_descrizione_sintomi_elenco_domini(s, transcript="").strip()
    s = _ripara_sede_blocco_spostata(s, tr)
    s = _assicura_sede_su_carattere(s)
    s = _assicura_lateralita_segmenti_da_grezzo(s, tr)
    # Anti-stub prima dell'append filoni (altrimenti la riga etichetta non matcha più).
    s = _espandi_stub_etichette_da_grezzo(s, tr)
    # Inventario domini: integra mancanti anche se etichettata/stub.
    if _serve_integra_filoni_da_grezzo(s, tr) or not _ha_etichette_dominio_s(s):
        s = _integra_filoni_mancanti_da_grezzo(s, tr)
    s = _arricchisci_hpi_minima_da_grezzo(s, tr)
    s = _arricchisci_path_cura_da_grezzo(s, tr)
    s = _arricchisci_fans_senza_recupero_da_grezzo(s, tr)
    s = _arricchisci_onset_post_manipolazione_da_grezzo(s, tr)
    s = _demote_anca_passeggero_da_grezzo(s, tr)
    s = formatta_descrizione_sintomi_elenco_domini(s, transcript=tr)
    return s.strip()


def _filoni_nel_testo(text: str) -> set[str]:
    s = str(text or "")
    out: set[str] = set()
    for name, rx in _RX_DISTRETTI_FILO:
        if rx.search(s):
            out.add(name)
    return out


def _finestra_evidenza_dominio(transcript: str, match_start: int, match_end: int) -> str:
    tr = str(transcript or "")
    a = max(0, match_start - 80)
    b = min(len(tr), match_end + 80)
    return tr[a:b]


def _evidenza_dominio_paziente(
    transcript: str,
    token_rx: re.Pattern[str],
    symptom_rx: re.Pattern[str],
) -> bool:
    """True se token anatomico + sintomo in finestra, fuori da comandi esame-only."""
    tr = str(transcript or "")
    if not tr:
        return False
    for m in token_rx.finditer(tr):
        win = _finestra_evidenza_dominio(tr, m.start(), m.end())
        # Comando/manovra d'esame: non inventare dominio sintomatico anche se
        # nella stessa finestra c'è «male/fastidio» da provocazione sul lettino.
        if _RX_EXAM_ONLY_HINT.search(win):
            continue
        if symptom_rx.search(win):
            # Escludi negazioni («non dà problemi», «non fa più male», …)
            if _RX_SINTOMO_NEGATO.search(win):
                continue
            return True
    return False


def _evidenza_ginocchio_sintomo_grezzo(transcript: str) -> bool:
    """Anatomia ginocchio + sintomo in finestra (anche «dolore al ginocchio»)."""
    if _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\bginocch\w*"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|gonalg\w*|rigidit\w*|limitazion\w*|"
            r"male|squat|saltell\w*|deambul)\b"
        ),
    ):
        return True
    tr = str(transcript or "")
    if not tr:
        return False
    return bool(
        re.search(
            r"(?i)(?:fastidio\s+(?:il\s+)?ginocchio|ginocchio.{0,48}fastidio|"
            r"dolorino.{0,40}ginocchio|ginocchio.{0,40}dolor|"
            r"dolor\w*.{0,48}ginocch|ginocch\w*.{0,48}dolor|"
            r"stare\s+in\s+ginocchio|squat.{0,40}(?:fastidio|dolor)|"
            r"fastidio.{0,40}squat|squat.{0,60}ginocchio|ginocchio.{0,60}squat|"
            r"saltell\w*.{0,40}ginocchio|ginocchio.{0,40}saltell|"
            r"(?:coperte|umide).{0,60}ginocchio|ginocchio.{0,60}(?:coperte|umide)|"
            r"non\s+(?:è|e)\s+proprio\s+(?:al\s+)?100|ginocchio.{0,30}100%|"
            r"ginocchio.{0,80}(?:d[aà]\s+fastidio|fa\s+male|dolor))",
            tr,
        )
    )


def _evidenza_brux_grezzo(transcript: str) -> bool:
    """True solo con brux/serramento/digrignamento — non masticazione sola."""
    tr = str(transcript or "")
    if not tr:
        return False
    return bool(
        re.search(
            r"(?i)\b(?:bruxism\w*|serrament\w*|serrat\w*|grignament\w*|"
            r"digrign\w*|serrare)\b",
            tr,
        )
    )


def _evidenza_masticazione_grezzo(transcript: str) -> bool:
    """Fastidio/difficoltà masticatoria o ATM attestata (distinto dal brux)."""
    tr = str(transcript or "")
    if not tr:
        return False
    return bool(
        re.search(
            r"(?i)(?:fastidio|difficolt|dolor).{0,80}masticazion|"
            r"masticazion[ei].{0,100}(?:cibi\s+duri|panino|morbidi|impiant|duro|dolor)|"
            r"(?:mandibol|mascell|\batm\b|temporomandibol).{0,80}"
            r"(?:dolor|fastid|limit|bloc|rigid)|"
            r"(?:dolor|fastid|limit).{0,80}(?:mandibol|mascell|\batm\b)|"
            r"(?:dopo|da\s+quando).{0,80}incident.{0,100}"
            r"(?:mastic|mandibol|mascell|bocca|atm)",
            tr,
        )
    )


def _evidenza_voce_lingua_grezzo(transcript: str) -> bool:
    """Alterazione voce/lingua o impatto professionale vocale attestato."""
    tr = str(transcript or "")
    if not tr:
        return False
    return bool(
        re.search(
            r"(?i)(?:(?:voce|lingua|fonazion).{0,80}"
            r"(?:problem|limit|dolor|fastid|cambi|alter|dopo)|"
            r"(?:problem|limit|dolor|fastid|cambi|alter).{0,80}"
            r"(?:voce|lingua|fonazion)|"
            r"\bdoppiator\w*\b|"
            r"(?:lavor\w*|profession).{0,80}(?:voce|parl\w*|doppi))",
            tr,
        )
    )


def _evidenza_mano_sintomo_grezzo(transcript: str) -> bool:
    tr = str(transcript or "")
    if not tr:
        return False
    if _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\b(?:mano|mani|polso)\b"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|parestes\w*|formicol\w*|"
            r"addorment\w*|intorpid\w*|limitazion\w*)\b"
        ),
    ):
        return True
    return bool(
        re.search(
            r"(?i)(?:addorment\w*.{0,50}man[oi]|man[oi].{0,50}addorment|"
            r"parestes\w*.{0,40}man[oi]|man[oi].{0,40}parestes|"
            r"formicol\w*.{0,40}man[oi]|man[oi].{0,40}formicol|"
            r"intorpid\w*.{0,40}man[oi])",
            tr,
        )
    )


def _evidenza_cervicale_sintomo_grezzo(transcript: str) -> bool:
    return _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\b(?:cervical\w*|collo|capo|testa)\b"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|rigidit\w*|limitazion\w*|male|notte|notturn|"
            r"irradiat\w*|radiaz\w*|emicran\w*|cervicalg\w*|blocc\w*|"
            r"combatt\w*|moviment\w*\s+(?:del\s+)?(?:capo|collo|testa)|"
            r"mal\s+di\s+(?:collo|testa))\b"
        ),
    )


def _evidenza_spalla_sintomo_grezzo(transcript: str) -> bool:
    return _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\bspall\w*"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|rigidit\w*|limitazion\w*|operat\w*|"
            r"sintomatolog\w*|problem\w*|male|alz\w*|elevaz\w*|omotalg\w*)\b"
        ),
    )


def _evidenza_piede_sintomo_grezzo(transcript: str) -> bool:
    tr = str(transcript or "")
    # Capsulite/MTP/primo dito del piede = dominio piede anche senza «dolore»
    if re.search(
        r"(?i)capsulit\w*.{0,60}(?:pied|dito|mtp|alluce|metatarso)|"
        r"(?:pied|dito|mtp|alluce|metatarso).{0,60}capsulit|"
        r"(?:primo\s+dito|mtp).{0,40}(?:pied|destr|sinistr)",
        tr,
    ):
        return True
    # Postura «in piedi» ≠ anatomia piede (evita FP inventario).
    tr = re.sub(r"(?i)\bin\s+piedi\b", " ", tr)
    return _evidenza_dominio_paziente(
        tr,
        re.compile(r"(?i)\b(?:piede|piedi|alluce|plantare)\b"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|bruciore|infiamm\w*|capsulit\w*|male)\b"
        ),
    )


def _evidenza_anca_sintomo_grezzo(transcript: str) -> bool:
    """Anca + sintomo/protesi/ADL in finestra (no «anche»; no esame-only)."""
    tr = str(transcript or "")
    if not tr:
        return False
    # Chirurgia / coxartrosi = dominio anca anche senza «dolore» vicino
    if re.search(
        r"(?i)\banca\b.{0,80}(?:protesi|operat|intervent|coxartros|artroprotesi)|"
        r"(?:protesi|operat|coxartros|artroprotesi).{0,80}\banca\b",
        tr,
    ):
        return True
    # Passeggero/compenso ADL (inventario già lo tratta; conta come dominio)
    try:
        from core.s_clinical_inventory import anca_passeggero_compenso_da_grezzo

        if anca_passeggero_compenso_da_grezzo(tr):
            return True
    except Exception:
        pass
    if _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\banca\b"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|rigidit\w*|limitazion\w*|male|"
            r"blocc\w*|coxartros\w*|problem\w*|guidare|macchina)\b"
        ),
    ):
        return True
    return bool(
        re.search(
            r"(?i)(?:dolor\w*|fastid\w*|rigid).{0,48}\banca\b|"
            r"\banca\b.{0,48}(?:dolor|fastid|rigid|male|bloc)|"
            r"(?:guidare|macchina|auto).{0,80}(?:problem|anca)|"
            r"anca.{0,80}(?:guidare|macchina|problem)",
            tr,
        )
    )


def _evidenza_lombare_sintomo_grezzo(transcript: str) -> bool:
    """Lombare/schiena + sintomo in finestra (no «zona lombare» nuda / esame)."""
    tr = str(transcript or "")
    if not tr:
        return False
    if re.search(r"(?i)\blombalg\w*|mal\s+di\s+schiena\b", tr):
        return True
    return _evidenza_dominio_paziente(
        transcript,
        re.compile(r"(?i)\b(?:lomb\w*|schiena|dorso[\s\-]?lomb\w*)\b"),
        re.compile(
            r"(?i)\b(?:dolor\w*|fastid\w*|rigidit\w*|blocc\w*|male|alg\w*|"
            r"tir\w*|infiamm\w*|lombalg\w*)\b"
        ),
    )


def _durata_match_contesto_ok(transcript: str, start: int, end: int) -> bool:
    """False se la durata è follow-up / rehab altro distretto / aneddoto."""
    try:
        from core.s_clinical_inventory import _contesto_durata_spurio

        win = str(transcript or "")[
            max(0, start - 80) : min(len(transcript or ""), end + 80)
        ]
        return not _contesto_durata_spurio(win)
    except Exception:
        win = str(transcript or "")[
            max(0, start - 80) : min(len(transcript or ""), end + 80)
        ]
        return not re.search(
            r"(?i)(?:tra|fra)\s+(?:un|1)\s*mes|rivedr|mesett|riabilitaz|"
            r"ultimo\s+mese\s+e\s+mezzo",
            win,
        )


def _durata_attestata_grezzo(transcript: str) -> Optional[str]:
    """Estrae durata HPI attestata (mesi/anni / anno e mezzo) se presente nel grezzo."""
    tr = str(transcript or "")
    if not tr:
        return None
    m = re.search(
        r"(?i)(?:[eè]\s+)?(?:durat[ao]\s+)?"
        r"(?P<d>quasi\s+(?:un|1)\s+mese|(?:un|1)\s+mese|"
        r"circa\s+(?:un|1)\s+mese)",
        tr,
    )
    if m and _durata_match_contesto_ok(tr, m.start(), m.end()):
        raw = m.group("d").lower().strip()
        if "quasi" in raw:
            return "quasi un mese"
        return "circa un mese"
    m2 = re.search(
        r"(?i)(?P<d>un['\u2019]?\s*anno\s+e\s+mezzo|"
        r"anno\s+e\s+mezzo|1[.,]5\s+anni|18\s+mesi|"
        r"a\s+un['\u2019]?\s*anno\s+e\s+mezzo)",
        tr,
    )
    if m2 and _durata_match_contesto_ok(tr, m2.start(), m2.end()):
        raw = m2.group("d").lower()
        if "18" in raw:
            return "circa 18 mesi"
        if "1,5" in raw or "1.5" in raw:
            return "circa 1,5 anni"
        return "circa un anno e mezzo"
    # Pattern corpus frequente: «da X mesi/anni», «da qualche mese»
    for m3 in re.finditer(
        r"(?i)\bda\s+(?:quasi\s+|circa\s+)?"
        r"(?P<n>\d+|un|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
        r"qualche|vari[ei]|parecchi[ei]?)\s+"
        r"(?P<u>giorn\w*|settiman\w*|mes[ei]|ann[oi])\b",
        tr,
    ):
        if not _durata_match_contesto_ok(tr, m3.start(), m3.end()):
            continue
        n_raw = m3.group("n").lower()
        u_raw = m3.group("u").lower()
        if u_raw.startswith("giorn"):
            unit = "giorni" if n_raw not in ("un", "una", "1") else "giorno"
        elif u_raw.startswith("settiman"):
            unit = "settimane" if n_raw not in ("un", "una", "1") else "settimana"
        elif u_raw.startswith("mes"):
            unit = "mesi" if n_raw not in ("un", "una", "1") else "mese"
        else:
            unit = "anni" if n_raw not in ("un", "una", "1") else "anno"
        if n_raw in ("qualche", "vari", "varie", "parecchi", "parecchie"):
            return f"da {n_raw} {unit if unit != 'mese' else 'mesi'}"
        if n_raw in ("un", "una"):
            return f"da un {unit if unit != 'mesi' else 'mese'}"
        return f"da {n_raw} {unit}"
    return None


def _path_cura_attestato_grezzo(transcript: str) -> List[str]:
    """
    Percorso cure attestato nel grezzo (ortopedico / RM / infiltrazione / fisio / osteopata).
    Solo token presenti; ordine clinico tipico; no invent.
    """
    tr = str(transcript or "")
    if not tr:
        return []
    cues: List[str] = []
    checks = (
        (r"(?i)\bortoped", "valutazione ortopedica"),
        (r"(?i)\b(?:risonanza|\brmn?\b|r\.?\s*m\.?\s*n\.?)", "RM"),
        (r"(?i)\btac\b", "TAC"),
        (r"(?i)\binfiltraz", "infiltrazioni"),
        (r"(?i)\b(?:fisioterap|riabilitaz)", "fisioterapia"),
        (r"(?i)\bosteopat", "osteopata"),
        (r"(?i)\bneurochirurg", "neurochirurgia"),
    )
    for rx, label in checks:
        if re.search(rx, tr):
            cues.append(label)
    return cues


def _arricchisci_path_cura_da_grezzo(text: str, transcript: str) -> str:
    """
    Se S ha un dominio acuto e il grezzo attesta percorso cure assente in prosa,
    aggiunge una clausola breve evidence-only (no LLM).
    """
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr:
        return s
    cues = _path_cura_attestato_grezzo(tr)
    if len(cues) < 2:
        # Un solo cue è debole; serve almeno una catena minima di percorso
        return s
    # Già presente in S
    if re.search(
        r"(?i)\b(?:ortoped|infiltraz|fisioterap|osteopat|risonanza|\brm\b|"
        r"percorso\s+(?:di\s+)?cure|iter\s+(?:diagnost|terapeut))\b",
        s,
    ):
        return s
    # Solo se S parla di cervicale/lombare (domini tipici con path-of-care nel corpus)
    if not re.search(r"(?i)\b(?:cervical\w*|collo|lomb\w*|schiena)\b", s):
        return s
    frase = "Percorso di cure già intrapreso: " + ", ".join(cues[:5]) + "."
    body = s.rstrip()
    if not body.endswith((".", "!", "?")):
        body += "."
    return f"{body} {frase}".strip()


def _arricchisci_fans_senza_recupero_da_grezzo(text: str, transcript: str) -> str:
    """HPI slot generale: antinfiammatori/FANS senza recupero ROM/beneficio se attestato."""
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr or not _fans_senza_recupero_attestato(tr):
        return s
    if re.search(r"(?i)(?:antinfiammator|\bfans\b)", s):
        return s
    frase = (
        "Assunzione di antinfiammatori/FANS senza recupero utile della mobilità."
    )
    body = s.rstrip()
    if not body.endswith((".", "!", "?")):
        body += "."
    return f"{body} {frase}".strip()


def _arricchisci_onset_post_manipolazione_da_grezzo(text: str, transcript: str) -> str:
    """Onset post-manipolazione breve in descrizione_sintomi se attestato (non solo storia)."""
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr:
        return s
    if re.search(r"(?i)(?:dopo|post)[- ]?manipolaz", s):
        return s
    try:
        from core.s_clinical_inventory import onset_post_manipolazione_da_grezzo

        frase = onset_post_manipolazione_da_grezzo(tr)
    except Exception:
        frase = None
    if not frase:
        return s
    body = s.rstrip()
    if not body.endswith((".", "!", "?")):
        body += "."
    return f"{body} {frase}".strip()


def _demote_anca_passeggero_da_grezzo(text: str, transcript: str) -> str:
    """
    Se grezzo attesta anca come passeggero/compenso: non motivo dominante;
    rimuove flip «passeggero → sx operata» inventato in prosa S.
    """
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr:
        return s
    try:
        from core.s_clinical_inventory import (
            anca_passeggero_compenso_da_grezzo,
            frase_anca_passeggero_da_grezzo,
        )
    except Exception:
        return s
    if not anca_passeggero_compenso_da_grezzo(tr):
        return s
    # Strip lead dominante sull'anca
    s2 = re.sub(
        r"(?i)^(?:viene\s+per|come\s+motivo\s+di\s+consulto\s+riferisce)\s+"
        r"[^.!]{0,80}\banca\b[^.!]*[.!]?\s*",
        "",
        s,
    ).strip()
    # Strip flip operata/protesi nella prosa sintomi (resta in APR)
    s2 = re.sub(
        r"(?i)(?:l['\u2019]?)?anca\s+(?:sinistr\w*|destr\w*)?\s*"
        r"(?:è\s+)?(?:stata\s+)?(?:operat\w*|protesizzata\w*)[^.!]*[.!]?",
        "",
        s2,
    )
    s2 = re.sub(r"\s{2,}", " ", s2).strip(" .;")
    if not re.search(r"(?i)passegger|compenso", s2):
        fr = frase_anca_passeggero_da_grezzo(tr)
        if fr:
            body = s2.rstrip() if s2 else ""
            if body and not body.endswith((".", "!", "?")):
                body += "."
            s2 = f"{body} {fr}".strip() if body else fr
    return s2 or s


def _espandi_stub_etichette_da_grezzo(text: str, transcript: str) -> str:
    """
    Anti-stub corpus: «Cervicale: Fastidio» → body con modificatori attestati
    (notte, durata, limitazione, lateralità) senza inventare.
    """
    s = str(text or "")
    tr = str(transcript or "")
    if not s or not tr or not _RX_STUB_ETICHETTA_LINE.search(s):
        return s

    def _body_for(label: str) -> str:
        lab = label.lower()
        pezzi: List[str] = []
        if lab.startswith("cervical"):
            if re.search(r"(?i)notturn|di\s+notte|alla\s+notte", tr):
                pezzi.append("dolore notturno")
            else:
                pezzi.append("fastidio/dolore")
            if re.search(
                r"(?i)(?:moviment\w*|mobilit\w*).{0,40}(?:capo|collo|testa)|"
                r"limitaz",
                tr,
            ):
                pezzi.append("con limitazione del movimento del capo")
            dur = None
            try:
                from core.s_clinical_inventory import durata_hpi_per_dominio

                dur = durata_hpi_per_dominio(tr, "cervicale")
            except Exception:
                dur = _durata_attestata_grezzo(tr)
            if dur:
                pezzi.append(dur if str(dur).startswith("da ") else f"da {dur}")
            onset = None
            try:
                from core.s_clinical_inventory import onset_post_incidente_da_grezzo

                onset = onset_post_incidente_da_grezzo(tr)
            except Exception:
                onset = None
            if onset and "due anni" in onset:
                # Preferisci onset incidente a durata spurio
                pezzi = [p for p in pezzi if "mese" not in p.lower()]
                pezzi.append(onset)
        elif lab.startswith("ginocch"):
            pezzi.append("fastidio/dolorabilità residua")
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    lateralita_da_compenso_controlaterale,
                    lateralita_esplicita_paziente_sintomo_per_distretto,
                )

                lat = lateralita_esplicita_paziente_sintomo_per_distretto(tr, "ginocchio")
                if not lat:
                    lat = lateralita_da_compenso_controlaterale(tr, "ginocchio")
                if lat and str(lat).startswith("sinistr"):
                    pezzi.insert(0, "sinistro")
                elif lat and str(lat).startswith("destr"):
                    pezzi.insert(0, "destro")
            except Exception:
                pass
        elif lab.startswith("spall"):
            m = re.search(
                r"(?i)\bspall\w*\s+(?P<l>destr\w*|sinistr\w*)|"
                r"(?P<l2>destr\w*|sinistr\w*)\s+spall",
                tr,
            )
            lato = ""
            if m:
                raw = (m.group("l") or m.group("l2") or "").lower()
                if raw.startswith("destr"):
                    lato = "destra "
                elif raw.startswith("sinistr"):
                    lato = "sinistra "
            pezzi.append(f"fastidio/dolore {lato}".strip())
        elif lab in ("mascella", "mandibola", "masticazione"):
            if re.search(r"(?i)serrament|serrare", tr):
                pezzi.append("serramento")
            if re.search(r"(?i)grignament|digrign|brux", tr):
                pezzi.append("digrignamento/bruxismo")
            if not pezzi:
                pezzi.append("fastidio masticatorio")
        elif lab.startswith("lomb") or lab == "schiena":
            pezzi.append("dolore/rigidità")
            dur = _durata_attestata_grezzo(tr)
            if dur and re.search(r"(?i)mes|ann|giorn|settiman", dur):
                pezzi.append(dur if dur.startswith("da ") else f"da {dur}")
        else:
            pezzi.append("fastidio")
        # Se non abbiamo guadagnato rispetto allo stub, lascia invariato
        body = " ".join(pezzi).strip()
        if body.lower() in ("fastidio", "dolore", "rigidità", "rigidita", "limitazione"):
            return ""
        return body

    def _repl(m: re.Match) -> str:
        label = m.group("label")
        lat = m.group("lat") or ""
        new_body = _body_for(label)
        if not new_body:
            return m.group(0)
        return f"{label}{lat}: {new_body}"

    return _RX_STUB_ETICHETTA_LINE.sub(_repl, s)


def _frase_ginocchio_da_grezzo(transcript: str) -> str:
    """Prosa ginocchio solo da evidenza grezzo (no invent)."""
    tr = str(transcript or "")
    if not _evidenza_ginocchio_sintomo_grezzo(tr):
        return ""
    lato = ""
    # Solo lato univoco inventario (dx+sx senza maggioranza → nessun lato in voce).
    try:
        from core.s_clinical_inventory import lato_dominio_unilaterale_da_grezzo

        lat_inv = lato_dominio_unilaterale_da_grezzo(tr, "ginocchio") or ""
        if lat_inv == "sinistra":
            lato = " sinistro"
        elif lat_inv == "destra":
            lato = " destro"
    except Exception:
        lato = ""
    if not lato:
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                lateralita_da_compenso_controlaterale,
            )

            # Compenso controlaterale certo → lato sintomatico (non listing ASR)
            lat = lateralita_da_compenso_controlaterale(tr, "ginocchio")
            if lat and str(lat).lower().startswith("sinistr"):
                lato = " sinistro"
            elif lat and str(lat).lower().startswith("destr"):
                lato = " destro"
        except Exception:
            pass
    out = f"Al ginocchio{lato} persiste un fastidio/dolorabilità residua"
    trigger: List[str] = []
    if re.search(r"(?i)(?:coperte|umide)", tr):
        trigger.append("giornate coperte/umide")
    if re.search(r"(?i)saltell", tr):
        trigger.append("saltelli")
    if re.search(r"(?i)squat|stare\s+in\s+ginocchio", tr):
        trigger.append("squat profondi o stare in ginocchio")
    if trigger:
        out += " che peggiora con " + ", ".join(trigger)
    if re.search(r"(?i)compens\w*.{0,40}destr", tr):
        out += ", con tendenza a compensare sulla destra"
    out = out.strip()
    if out and not out.endswith("."):
        out += "."
    return out[0].upper() + out[1:] if out else ""


def _frase_brux_da_grezzo(transcript: str) -> str:
    """Prosa bruxismo/serramento solo da evidenza grezzo."""
    tr = str(transcript or "")
    if not _evidenza_brux_grezzo(tr):
        return ""
    pezzi: List[str] = []
    familiare = bool(
        re.search(r"(?i)\b(?:familiare|marito|moglie|compagn\w*|dice)\b", tr)
        and re.search(r"(?i)\b(?:serr|grign|digrign|brux)", tr)
    )
    if familiare and re.search(r"(?i)serrament|serrat\w*|serrare", tr):
        pezzi.append("serramento notturno della mascella")
    elif re.search(r"(?i)serrament|serrat\w*|serrare", tr):
        pezzi.append("serramento della mascella")
    if re.search(r"(?i)grignament|digrign", tr):
        pezzi.append("rumore di digrignamento")
    if not pezzi:
        pezzi.append("bruxismo")
    if familiare:
        head = "Il familiare segnala " + " e ".join(pezzi)
    else:
        head = "Riferisce " + " e ".join(pezzi)
    if re.search(
        r"(?i)(?:non\s+(?:hai|ha|ho)\s+dolore|senza\s+dolore|non\s+mi\s+(?:fa|d[aà])\s+male|"
        r"sulle\s+articolazioni\s+non\s+(?:hai|ha)\s+dolore|non\s+me\s+ne\s+rendo\s+conto)",
        tr,
    ):
        head += ", senza dolore articolare riferito dal paziente"
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_cervicale_da_grezzo(transcript: str) -> str:
    tr = str(transcript or "")
    if not _evidenza_cervicale_sintomo_grezzo(tr):
        return ""
    pezzi: List[str] = []
    if re.search(r"(?i)notturn|di\s+notte|alla\s+notte", tr):
        pezzi.append("dolore cervicale notturno")
    elif re.search(r"(?i)rigidit", tr):
        pezzi.append("rigidità cervicale")
    else:
        pezzi.append("dolore/fastidio cervicale")
    if re.search(
        r"(?i)(?:moviment\w*|mobilit\w*).{0,40}(?:capo|collo|testa)|"
        r"(?:capo|collo|testa).{0,40}(?:limit|ridott)",
        tr,
    ):
        pezzi.append("con limitazione del movimento del capo")
    head = "Riferisce inoltre " + " ".join(pezzi)
    try:
        from core.s_clinical_inventory import (
            durata_hpi_per_dominio,
            onset_post_incidente_da_grezzo,
        )

        onset = onset_post_incidente_da_grezzo(tr)
        if onset and "due anni" in onset:
            head += f", {onset}"
        else:
            dur = durata_hpi_per_dominio(tr, "cervicale")
            if dur and (
                "anno" in dur or "mesi" in dur or "1,5" in dur or "18" in dur
            ):
                head += f", {dur}" if dur.startswith("da ") else f", da {dur}"
    except Exception:
        dur = _durata_attestata_grezzo(tr)
        if dur and ("anno" in dur or "mesi" in dur or "1,5" in dur or "18" in dur):
            head += f", da {dur}"
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_spalla_da_grezzo(transcript: str) -> str:
    tr = str(transcript or "")
    if not _evidenza_spalla_sintomo_grezzo(tr):
        return ""
    lato = ""
    # Preferisci inventario unilaterale (scarta listing ASR «destra sinistra»,
    # imaging/postura e lati di altra anatomia).
    try:
        from core.s_clinical_inventory import lato_dominio_unilaterale_da_grezzo

        lat_inv = lato_dominio_unilaterale_da_grezzo(tr, "spalla") or ""
        if lat_inv == "destra":
            lato = " destra"
        elif lat_inv == "sinistra":
            lato = " sinistra"
    except Exception:
        lat_inv = ""
    if not lato:
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                lateralita_spalla_chirurgica_da_grezzo,
            )

            lat = lateralita_spalla_chirurgica_da_grezzo(tr)
            if lat == "destra":
                lato = " destra"
            elif lat == "sinistra":
                lato = " sinistra"
        except Exception:
            pass
    head = f"Riferisce inoltre fastidio/dolore alla spalla{lato}"
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_mano_da_grezzo(transcript: str) -> str:
    tr = str(transcript or "")
    if not _evidenza_mano_sintomo_grezzo(tr):
        return ""
    lato = ""
    # Solo cue di parestesia (non «Mano destra» di positioning terapia).
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            lateralita_parestesia_mano_da_grezzo,
        )

        lat = lateralita_parestesia_mano_da_grezzo(tr)
        if lat == "sinistra":
            lato = " sinistra"
        elif lat == "destra":
            lato = " destra"
    except Exception:
        m = re.search(
            r"(?i)(?:a\s+)?(?P<l>sinistra|destra).{0,60}(?:addorment|parestes|formicol)|"
            r"(?:addorment|parestes|formicol).{0,40}(?P<l2>sinistr\w*|destr\w*)",
            tr,
        )
        if m:
            raw = (m.group("l") or m.group("l2") or "").lower()
            if raw.startswith("sinistr"):
                lato = " sinistra"
            elif raw.startswith("destr"):
                lato = " destra"
    pezzi = [f"Parestesia/addormentamento della mano{lato}"]
    if re.search(r"(?i)notte|notturn|letto|5\s+minut|decubito|riposo", tr):
        pezzi.append("anche notturno / a riposo")
    if re.search(
        r"(?i)(?:dopo\s+(?:il\s+)?trattament|dopo\s+(?:l['\u2019]?osteopat)|"
        r"miglior\w*.{0,40}(?:mano|addorment)|(?:mano|addorment).{0,40}miglior)",
        tr,
    ):
        pezzi.append("con miglioramento dopo terapia")
    head = ", ".join(pezzi)
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_brux_o_masticazione_da_grezzo(transcript: str) -> str:
    """Brux/serramento oppure difficoltà masticatoria attestata (no false brux)."""
    try:
        if _evidenza_brux_grezzo(transcript):
            fr = _frase_brux_da_grezzo(transcript)
            if fr:
                return fr
    except Exception:
        pass
    tr = str(transcript or "")
    if not _evidenza_masticazione_grezzo(tr):
        return ""
    pezzi = ["Fastidio/difficoltà nella masticazione"]
    if re.search(r"(?i)cibi\s+duri|panino\s+duro|cibo\s+duro", tr):
        pezzi.append("di cibi duri")
    if re.search(r"(?i)impianti?", tr):
        pezzi.append("(impianti dentali riferiti)")
    head = " ".join(pezzi)
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_piede_da_grezzo(transcript: str) -> str:
    tr = str(transcript or "")
    if not _evidenza_piede_sintomo_grezzo(tr):
        return ""
    if re.search(r"(?i)\balluce\b", tr):
        head = "Riferisce inoltre dolore all'alluce"
    else:
        head = "Riferisce inoltre dolore al piede"
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_anca_da_grezzo(transcript: str) -> str:
    """Prosa anca evidence-gated (passeggero / sintomo / protesi); no invent."""
    tr = str(transcript or "")
    if not _evidenza_anca_sintomo_grezzo(tr):
        return ""
    try:
        from core.s_clinical_inventory import (
            anca_passeggero_compenso_da_grezzo,
            frase_anca_passeggero_da_grezzo,
        )

        if anca_passeggero_compenso_da_grezzo(tr):
            fr = frase_anca_passeggero_da_grezzo(tr)
            if fr:
                return fr
    except Exception:
        pass
    lato = ""
    try:
        from core.s_clinical_inventory import lato_dominio_unilaterale_da_grezzo

        lat_inv = lato_dominio_unilaterale_da_grezzo(tr, "anca") or ""
        if lat_inv == "destra":
            lato = " destra"
        elif lat_inv == "sinistra":
            lato = " sinistra"
    except Exception:
        pass
    if not lato:
        m = re.search(
            r"(?i)\banca\s+(?P<l>sinistr\w*|destr\w*)|"
            r"\b(?P<l2>sinistr\w*|destr\w*)\s+anca\b",
            tr,
        )
        if m:
            raw = (m.group("l") or m.group("l2") or "").lower()
            if raw.startswith("sinistr"):
                lato = " sinistra"
            elif raw.startswith("destr"):
                lato = " destra"
    if re.search(
        r"(?i)\banca\b.{0,60}(?:protesi|operat)|(?:protesi|operat).{0,60}\banca\b",
        tr,
    ):
        head = f"Riferisce inoltre anca{lato} operata/protesizzata"
    elif re.search(r"(?i)coxartros", tr):
        head = f"Riferisce inoltre coxartrosi/dolore all'anca{lato}"
    else:
        head = f"Riferisce inoltre dolore/fastidio all'anca{lato}"
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _frase_lombare_da_grezzo(transcript: str) -> str:
    """Prosa lombare/schiena solo da evidenza grezzo (no invent)."""
    tr = str(transcript or "")
    if not _evidenza_lombare_sintomo_grezzo(tr):
        return ""
    pezzi: List[str] = []
    if re.search(
        r"(?i)blocc\w*.{0,40}(?:lomb|schiena)|(?:lomb|schiena).{0,40}blocc",
        tr,
    ):
        pezzi.append("blocco/dolore lombare")
    elif re.search(r"(?i)rigid", tr) and re.search(r"(?i)(?:lomb|schiena)", tr):
        pezzi.append("rigidità/dolore lombare")
    else:
        pezzi.append("dolore/fastidio lombare")
    if re.search(
        r"(?i)(?:peggiora|da\s+seduta).{0,60}(?:lomb|schiena)|"
        r"(?:lomb|schiena).{0,60}(?:peggiora|da\s+seduta)",
        tr,
    ):
        pezzi.append("peggiora da seduta prolungata")
    head = "Riferisce inoltre " + ", ".join(pezzi)
    if not head.endswith("."):
        head += "."
    return head[0].upper() + head[1:]


def _inventario_domini_da_grezzo(transcript: str) -> set[str]:
    """Inventario domini sintomatici paziente-reported dal grezzo (single pass)."""
    tr = str(transcript or "")
    out: set[str] = set()
    if not tr or len(tr) < 40:
        return out
    if _evidenza_lombare_sintomo_grezzo(tr):
        out.add("lombare")
    if _evidenza_ginocchio_sintomo_grezzo(tr):
        out.add("ginocchio")
    if _evidenza_cervicale_sintomo_grezzo(tr):
        out.add("cervicale")
    if _evidenza_brux_grezzo(tr) or _evidenza_masticazione_grezzo(tr):
        out.add("mandibolare")
    if _evidenza_voce_lingua_grezzo(tr):
        out.add("voce")
    if _evidenza_spalla_sintomo_grezzo(tr):
        out.add("spalla")
    if _evidenza_mano_sintomo_grezzo(tr):
        out.add("mano")
    if _evidenza_piede_sintomo_grezzo(tr):
        out.add("piede")
    if _evidenza_anca_sintomo_grezzo(tr):
        out.add("anca")
    return out


def _integra_filoni_mancanti_da_grezzo(text: str, transcript: str) -> str:
    """
    Se S omette filoni documentati nel grezzo, appende frasi evidence-gated.
    Non inventa; non tocca O/A. Singolo passaggio sull'inventario domini.
    """
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr or len(tr) < 80:
        return s
    present = _filoni_nel_testo(s)
    needed = _inventario_domini_da_grezzo(tr)
    extras: List[str] = []
    builders = {
        "lombare": _frase_lombare_da_grezzo,
        "ginocchio": _frase_ginocchio_da_grezzo,
        "mandibolare": _frase_brux_o_masticazione_da_grezzo,
        "cervicale": _frase_cervicale_da_grezzo,
        "spalla": _frase_spalla_da_grezzo,
        "mano": _frase_mano_da_grezzo,
        "piede": _frase_piede_da_grezzo,
        "anca": _frase_anca_da_grezzo,
    }
    for dom in (
        "cervicale",
        "lombare",
        "ginocchio",
        "mandibolare",
        "spalla",
        "mano",
        "piede",
        "anca",
    ):
        if dom in needed and dom not in present:
            fr = builders[dom](tr)
            if fr:
                extras.append(fr)
                present.add(dom)
    if not extras:
        return s
    body = s.rstrip()
    if not body.endswith((".", "!", "?")):
        body += "."
    return (body + " " + " ".join(extras)).strip()


def _arricchisci_hpi_minima_da_grezzo(text: str, transcript: str) -> str:
    """
    Se il dominio è in S e il grezzo attesta durata/onset assente in prosa,
    inserisce solo quel bit (es. quasi un mese; anno e mezzo).
    """
    s = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not s or not tr:
        return s
    dur = _durata_attestata_grezzo(tr)
    if not dur:
        return s
    # Già presente
    if re.search(re.escape(dur), s, flags=re.IGNORECASE):
        return s
    if re.search(r"(?i)\b(?:quasi\s+)?(?:un|1)\s+mese\b", s) and "mese" in dur:
        return s
    if re.search(r"(?i)(?:anno\s+e\s+mezzo|1[.,]5\s+anni|18\s+mesi)", s) and (
        "anno" in dur or "mesi" in dur or "1,5" in dur
    ):
        return s

    # Durata «mese» → ancora al filone lombare/blocco se presente
    if "mese" in dur and re.search(r"(?i)\b(?:lomb|blocc)", s):
        if re.search(r"(?i)\b(?:lomb|blocc).{0,120}\b(?:mese|settiman)", s):
            return s
        # Preferisci dopo la clausola di blocco (onset più fedele)
        m = re.search(
            r"(?i)blocco\s+(?:completo\s+)?(?:della\s+parte\s+)?lombare",
            s,
        )
        if m:
            cut = m.end()
            tail = s[cut : cut + 80]
            if re.match(r"(?i)\s*,\s*con\s+impossibilit", tail):
                s = s[:cut] + f" (durata {dur})" + s[cut:]
            else:
                s = s[:cut] + f", durata {dur}" + s[cut:]
            return re.sub(r"\s{2,}", " ", s).strip()
        m2 = re.search(r"(?i)lombalgia(?:\s+acuta)?|parte\s+lombare", s)
        if m2:
            s = s[: m2.end()] + f" (durata {dur})" + s[m2.end() :]
            return re.sub(r"\s{2,}", " ", s).strip()

    # Durata anni → cervicale
    if (
        ("anno" in dur or "mesi" in dur or "1,5" in dur)
        and re.search(r"(?i)\b(?:cervical|collo)\b", s)
        and not re.search(r"(?i)\b(?:cervical|collo).{0,80}(?:anno|mesi|1[.,]5)", s)
    ):
        m = re.search(
            r"(?i)\b(?:dolore\s+(?:al\s+)?collo|dolore\s+cervical\w*|"
            r"cervical\w*|mal\s+di\s+collo|rigidit[aà]\s+cervical\w*)",
            s,
        )
        if m:
            s = s[: m.end()] + f" da {dur}" + s[m.end() :]
            return re.sub(r"\s{2,}", " ", s).strip()
    return s


def _ripara_sede_blocco_spostata(text: str, transcript: str = "") -> str:
    """
    «blocco completo della parte destra» (sede spostata) → blocco lombare
    se il grezzo ancora il blocco alla lombare; il lato resta su ADL/gamba.
    """
    s = str(text or "")
    if not _RX_BLOCCO_PARTE_SENZA_SEDE.search(s):
        return s
    tr = str(transcript or "")
    lomb_ok = bool(
        re.search(r"(?i)\blomb", s)
        or _evidenza_lombare_sintomo_grezzo(tr)
        or re.search(
            r"(?i)massaggio[\s\S]{0,60}lomb|lomb[\s\S]{0,80}blocc|blocc[\s\S]{0,60}lomb|"
            r"parte\s+lombare",
            tr,
        )
    )
    if not lomb_ok:
        return s
    return _RX_BLOCCO_PARTE_SENZA_SEDE.sub(
        "blocco completo della parte lombare",
        s,
        count=1,
    )


def _filoni_distrettuali(frasi: List[str]) -> set[str]:
    out: set[str] = set()
    for fr in frasi:
        for name, rx in _RX_DISTRETTI_FILO:
            if rx.search(fr):
                out.add(name)
    return out


def _split_frasi_cliniche(text: str) -> List[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", str(text or "")) if x.strip()]


def _minuscola_dopo_virgola(text: str) -> str:
    def _repl(m: re.Match) -> str:
        w = m.group("w")
        return f" {w[0].lower()}{w[1:]}"

    return _RX_CAP_DOPO_VIRGOLA.sub(_repl, text)


def _strip_novita_frame_se_non_followup(text: str) -> str:
    """
    «Novità di questa seduta:» solo su follow-up reale con andamento.
    Su motivo acuto / prima visita → togli cornice (riordina potrà mettere «Come motivo»).
    """
    s = str(text or "").strip()
    if not s or not _RX_NOVITA_FRAME.match(s):
        return s
    if _RX_ANDAMENTO_FOLLOWUP_HINT.search(s):
        return s
    try:
        from core.assessment_motivo_seduta import e_prosa_prevalentemente_followup

        if e_prosa_prevalentemente_followup(s):
            return s
    except Exception:
        pass
    body = _RX_NOVITA_FRAME.sub("", s, count=1).strip()
    if not body:
        return s
    return body[0].upper() + body[1:] if body[0].islower() else body


def _espandi_apertura_monca(text: str) -> str:
    """«riferisce lombare» / «Novità…: lombare» / apertura nuda con onset → lombalgia."""
    s = str(text or "")
    m = _RX_MONCA_ADJ.search(s)
    if not m:
        m2 = re.search(
            r"(?i)(?P<pre>(?:novit[aà]\s+di\s+questa\s+seduta\s*:|"
            r"come\s+motivo\s+di\s+consulto\s+riferisce)\s+)"
            r"(?P<adj>lombare|cervicale|dorsale|sacrale|mandibolare)\b"
            r"(?!\s*(?:dolor|alg|rigid|blocc|fastid|acut|cronic|insort|limitaz))",
            s,
        )
        if m2:
            m = m2
        else:
            m3 = re.match(
                r"(?i)^(?P<adj>lombare|cervicale|dorsale|sacrale|mandibolare)\b"
                r"(?!\s*(?:dolor|alg|rigid|blocc|fastid|acut|cronic|insort|limitaz))",
                s,
            )
            if not m3:
                return s
            rest = s[m3.end() : m3.end() + 100]
            # Etichetta Step1 («Cervicale: …» / «Cervicale, massima mobilità…») → non espandere
            if re.match(r"(?i)\s*:", rest):
                return s
            if re.match(
                r"(?i)\s*,\s*(?:massima|minima|ridott\w*|aumentat\w*|mobilit)",
                rest,
            ):
                return s
            # Bare expand solo con cue di onset/decorso (post-strip «Novità»)
            if not re.search(
                r"(?i)\b(?:dicembr|gennai|febbra|marz|apri|maggi|giugn|lugli|"
                r"agost|settembr|ottobr|novembr|"
                r"massagg|ha\s+sviluppato|insort|dopo\s+un|blocc|acut)\b",
                rest,
            ):
                return s
            m = m3
    if not m:
        return s
    adj = m.group("adj").lower()
    canon, rx_algia = _ADJ_TO_ALGIA.get(adj, (f"dolore {adj}", None))
    if rx_algia:
        found = rx_algia.search(s)
        if found:
            canon = found.group(0).lower()
    qual = ""
    m_sv = _RX_SVILUPPATO_ALGIA.search(s[m.end() :])
    if m_sv and m_sv.group("qual"):
        qual = f" {m_sv.group('qual').lower()}"
    elif re.search(r"(?i)\bacuta\b", s[m.end() : m.end() + 180]):
        qual = " acuta"
    if "pre" in m.groupdict() and m.group("pre") is not None:
        pre = m.group("pre")
        replacement = f"{pre}{canon}{qual}" if pre.endswith((" ", ":")) else f"{pre} {canon}{qual}"
        # «Novità…: lombare» → dopo strip useremo motivo; qui espandi sotto cornice
        if re.match(r"(?i)novit", pre or ""):
            replacement = f"{pre}{canon}{qual}"
    else:
        replacement = f"{canon}{qual}"
    s = s[: m.start()] + replacement + s[m.end() :]
    s2, n = _RX_SVILUPPATO_ALGIA.subn("", s, count=1)
    if n:
        s = s2
    return re.sub(r"\s{2,}", " ", s).strip()


def _ripara_grammatica_blocco_iniziale(text: str) -> str:
    """«con inizialmente era/si è sentita … bloccata» → prosa coerente."""

    def _repl(m: re.Match) -> str:
        imp = m.group("imp")
        if imp:
            return f", con blocco iniziale completo e {imp}"
        return ", con blocco iniziale completo"

    return _RX_CON_INIZIALMENTE_BLOCCO.sub(_repl, str(text or ""))


def _collassa_doppio_lead_motivo(text: str) -> str:
    """
    «Come motivo… riferisce lombalgia, La paziente lamenta un dolore acuto…»
    → «Come motivo… riferisce un dolore acuto…» (niente doppio soggetto).
    Anche: «riferisce lombalgia, di essere giunta… un dolore insorto…».
    """
    s = str(text or "").strip()
    m_junk = _RX_MOTIVO_JUNK_DI_ESSERE.search(s)
    if m_junk:
        label = m_junk.group("label")
        body = m_junk.group("body")
        rest = s[m_junk.end() :].lstrip(" ,")
        s = f"Come motivo di consulto riferisce {label} acuta: {body} {rest}".strip()
        s = re.sub(r"\s{2,}", " ", s)

    m = _RX_DOPPIO_LEAD_MOTIVO.match(s)
    if not m:
        return s
    label = (m.group("label") or "").strip().rstrip(",")
    body = (m.group("body") or "").strip()
    if not body:
        return s
    # Se il body già apre con dolore/quadro clinico, droppa etichetta monca ridondante.
    if re.match(
        r"(?i)^(?:un[oa]?\s+)?(?:dolor|lombalg|cervicalg|rigid|blocc|fastid|insort)",
        body,
    ):
        return f"{m.group('head')}{body}".strip()
    # Altrimenti tieni label + body con due punti.
    return f"{m.group('head')}{label}: {body[0].lower()}{body[1:]}".strip()


def _ripara_con_il_dolore_blocco(text: str) -> str:
    """«con il dolore l'ha lasciata completamente bloccata» → blocco completo."""
    return _RX_CON_IL_DOLORE_HA.sub(
        ", che l'ha lasciata completamente bloccata",
        str(text or ""),
    )


def _ripara_l_familiare_bruxismo(text: str) -> str:
    """«l familiare e che si manifesta…» → bruxismo leggibile."""

    def _repl(m: re.Match) -> str:
        rest = (m.group("rest") or "").strip().rstrip(".,;")
        if rest:
            return f"Bruxismo riferito dal familiare, che si manifesta {rest}"
        return "Bruxismo riferito dal familiare"

    return _RX_L_FAMILIARE_BRUX.sub(_repl, str(text or ""))

def _ripara_label_operato_conflitto(text: str, *, transcript: str = "") -> str:
    """
    «Ginocchio sinistro: Il destro operato» → lato unico coerente.
    Preferisce lato da label, altrimenti da compenso nel grezzo.
    """
    s = str(text or "")

    def _lato_da_compenso(tr: str) -> Optional[str]:
        if not tr:
            return None
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                lateralita_da_compenso_controlaterale,
            )

            return lateralita_da_compenso_controlaterale(tr, "ginocchio")
        except Exception:
            m = _RX_COMPENSO_LATO_TR.search(tr)
            if not m:
                return None
            raw = (m.group("lato") or "").lower()
            # Compenso sulla destra → problema a sinistra
            if raw.startswith("destr") or raw == "dx":
                return "sinistra"
            if raw.startswith("sinistr") or raw == "sx":
                return "destra"
            return None

    def _repl(m: re.Match) -> str:
        label_lat = (m.group("label_lat") or "").lower()
        body_lat = (m.group("body_lat") or "").lower()
        op = m.group("op")
        # Lato preferito: label se presente, altrimenti inferenza, altrimenti body.
        prefer = None
        if label_lat.startswith("sinistr"):
            prefer = "sinistro"
        elif label_lat.startswith("destr"):
            prefer = "destro"
        if prefer is None:
            inf = _lato_da_compenso(transcript)
            if inf and inf.startswith("sinistr"):
                prefer = "sinistro"
            elif inf and inf.startswith("destr"):
                prefer = "destro"
        if prefer is None:
            prefer = "sinistro" if body_lat.startswith("sinistr") else "destro"
        # Label con lato + body «Il X operato» → «il ginocchio {lato} operato»
        if label_lat:
            return f"Ginocchio {prefer}: il ginocchio {prefer} {op}"
        return f"Ginocchio: il ginocchio {prefer} {op}"

    return _RX_LABEL_OPERATO_CONFLITTO.sub(_repl, s)


def _completa_compenso_da_transcript(text: str, transcript: str) -> str:
    """«compensare sulla gamba» senza lato → completa da grezzo («sulla destra»)."""
    s = str(text or "")
    if not s or not _RX_COMPENSO_SENZA_LATO.search(s):
        return s
    # Già con lato esplicito
    if re.search(
        r"(?i)\bcompens\w*.{0,40}?\b(?:destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b", s
    ):
        return s
    tr = str(transcript or "")
    m_tr = _RX_COMPENSO_LATO_TR.search(tr) if tr else None
    if not m_tr:
        return s
    lato_raw = (m_tr.group("lato") or "").lower()
    if lato_raw.startswith("destr") or lato_raw == "dx":
        lato = "destra"
    elif lato_raw.startswith("sinistr") or lato_raw == "sx":
        lato = "sinistra"
    else:
        return s

    def _repl(m: re.Match) -> str:
        head = m.group("head").rstrip()
        # «compensare sulla» / «compensare sulla gamba»
        if re.search(r"(?i)\bgamba\s*$", head):
            return f"{head} {lato}{m.group('tail')}"
        if re.search(r"(?i)(?:sulla|sul|alla|al)\s*$", head):
            return f"{head} {lato}{m.group('tail')}"
        return f"{head} {lato}{m.group('tail')}"

    return _RX_COMPENSO_SENZA_LATO.sub(_repl, s, count=1)


def ripara_prosa_motivo_s(text: str, *, transcript: str = "") -> str:
    """
    Ripara qualità tipiche di ``descrizione_sintomi`` (tutti i colloqui):
    apertura monca, grammatica spezzata, capitalizzazione mid-frase,
    doppio lead, conflitto label/operato, compenso senza lato, frammenti ASR.
    """
    s = str(text or "").strip()
    if not s or len(s) < 12:
        return s
    try:
        from core.soap_prosa_referto import ripara_prosa_descrizione_sintomi

        s = ripara_prosa_descrizione_sintomi(s)
    except Exception:
        pass
    # Prima taglia spill O/A/P, poi cornice «Novità» spuriosa, poi monca / grammatica
    s = _taglia_leak_sezioni_oap(s)
    s = _strip_novita_frame_se_non_followup(s)
    s = _RX_RIFERISCE_PAZIENTE_LAMENTA.sub("riferisce ", s)
    # «Ginocchio: Di camminare…» → togli «Di» spurio dopo l'etichetta
    s = re.sub(
        r"(?i)\b(Ginocchio|Lombare|Cervicale|Spalla|Mascella|Piede)"
        r"((?:\s+(?:sinistr\w*|destr\w*))?\s*:\s*)[Dd]i\s+",
        r"\1\2",
        s,
    )
    tr = _transcript_per_hpi_s(transcript)
    s = _ripara_sede_blocco_spostata(s, tr)
    s = _espandi_apertura_monca(s)
    s = _collassa_doppio_lead_motivo(s)
    s = _ripara_grammatica_blocco_iniziale(s)
    s = _ripara_con_il_dolore_blocco(s)
    s = _ripara_label_operato_conflitto(s, transcript=tr)
    s = _ripara_l_familiare_bruxismo(s)
    s = _minuscola_dopo_virgola(s)
    s = _completa_compenso_da_transcript(s, tr)
    s = _RX_BRUXISMO_ORFANO.sub("", s)

    def _repl_anza(m: re.Match) -> str:
        i = m.start()
        j = i - 1
        while j >= 0 and s[j] in " \t":
            j -= 1
        if i == 0 or (j >= 0 and s[j] in ".!?\n"):
            return "Digrignanza frequente"
        # Conserva virgola iniziale se catturata nel match («, anza…»)
        prefix = m.group(0)[: -len("anza frequente")]
        if prefix.strip().startswith(","):
            return ", digrignanza frequente"
        return "digrignanza frequente"

    s = _RX_ANZA_FREQUENTE.sub(_repl_anza, s)
    # Completezza HPI: sede/lato/filoni dal grezzo se omessi in prosa
    s = arricchisci_completezza_hpi_motivo_s(s, transcript=tr)
    # Preserva newline dell'elenco domini (non collassare \n in spazio).
    s = re.sub(r"[^\S\n]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = re.sub(r"[^\S\n]+([,.;:])", r"\1", s)
    s = re.sub(r",\s*,+", ", ", s)
    s = re.sub(r"\.\s*\.", ".", s)
    return s.strip()


def scrub_descrizione_sintomi_motivo(
    text: str,
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    soap: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Scrub vista/export/pipeline per motivo S: ripara prosa + lateralità da grezzo.
    Idempotente; analogo a ``scrub_storia_clinica_apr`` per la sezione sintomi.

    No-op se SOAP EC/B lockata (``skip_legacy_soap_rewriters``) o browser_grezzo
    (``_skip_descrizione_sintomi_rewrite``): non collassare prosa in bullet ``- Cervicale:``.
    """
    if soap is not None and _skip_descrizione_sintomi_rewrite(soap):
        return str(text or "").strip()
    if soap is not None:
        try:
            from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

            if skip_legacy_soap_rewriters(soap):
                return str(text or "").strip()
        except Exception:
            pass
    s = ripara_prosa_motivo_s(text, transcript=transcript)
    if not s:
        return s
    try:
        s = riordina_chiarezza_motivo_s(s, transcript=transcript)
    except Exception:
        pass
    tr = transcript or ""
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if not tr and isinstance(s1, dict):
        tr = str(
            s1.get("_testo_colloquio_grezzo")
            or s1.get("_testo_colloquio_per_tipo")
            or s1.get("testo_sorgente")
            or ""
        )
    if tr or s1:
        try:
            from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

            s = depura_lateralita_in_prosa_s(
                s,
                s1 or {"_testo_colloquio_grezzo": tr[:200000]},
                transcript=tr,
            )
        except Exception:
            pass
    # Dopo depura: può aver tolto dx/sx su «gamba» di compenso → ripristina dal grezzo.
    s = _completa_compenso_da_transcript(s, tr)
    # Completezza HPI di nuovo in coda (depura può aver lasciato sede/lato scoperti).
    s = arricchisci_completezza_hpi_motivo_s(s, transcript=tr)
    # Formato finale elenco (dopo depura che può aver ricompattato le frasi).
    s = formatta_descrizione_sintomi_elenco_domini(s, transcript=tr)
    return s.strip()


def scrub_descrizione_sintomi_motivo_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> int:
    """Applica scrub motivo S su ``subjective.descrizione_sintomi``. Ritorna 1 se modificata."""
    if not isinstance(soap, dict):
        return 0
    if _skip_descrizione_sintomi_rewrite(soap):
        return 0
    try:
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

        if skip_legacy_soap_rewriters(soap):
            return 0
    except Exception:
        pass
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    if sub.get("sintomi_riferiti_operatore"):
        return 0
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds:
        return 0
    tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if s1 is None and isinstance(soap.get("_step1_parsed"), dict):
        s1 = soap.get("_step1_parsed")
    cleaned = scrub_descrizione_sintomi_motivo(
        ds, transcript=tr, step1_parsed=s1, soap=soap
    )
    if cleaned and cleaned != ds:
        sub["descrizione_sintomi"] = cleaned
        return 1
    return 0


def riordina_chiarezza_motivo_s(text: str, *, transcript: str = "") -> str:
    """
    Ripara prosa motivo S; se convivono ≥2 filoni e manca cornice motivo,
    riordina per salienza (acuto prima) ed esplicita «Come motivo di consulto».
    Non ricompone se la cornice motivo è già presente (evita «Segnala inoltre» junk).
    Se la prosa è già multi-filone coerente o etichettata per distretto, solo ripara
    (no compose distruttivo → «Cefalea e ATM» / reorder O-A leak).
    """
    s0 = str(text or "").strip()
    if not s0:
        return s0
    s = ripara_prosa_motivo_s(s0, transcript=transcript)
    if len(s) < 80:
        return s

    # Già incorniciato: solo ripara, niente compose (distruggeva aperture monche).
    if re.search(r"(?i)\bcome\s+motivo\s+di\s+consulto\b", s):
        return s

    # Etichette distretto già presenti (Cervicale: / Schiena: / Masticazione:):
    # preserva struttura; compose inventava label («Cefalea e ATM») e rimescolava.
    if _ha_etichette_dominio_s(s):
        return s

    frasi = _split_frasi_cliniche(s)
    if len(frasi) < 2 or len(_filoni_distrettuali(frasi)) < 2:
        return s

    # Prosa già chiara (frasi lunghe multi-filone, lombare già in testa): solo cornice.
    if _prosa_multifilo_gia_ordinata(frasi):
        return _incornicia_motivo_leggero(s)

    try:
        from core.clinical_narrative_flow import compose_motivo_lines_to_prose

        out = compose_motivo_lines_to_prose(frasi).strip() or s
    except Exception:
        out = s

    out = ripara_prosa_motivo_s(out, transcript=transcript)

    if not re.search(r"(?i)\bcome\s+motivo\s+di\s+consulto\b", out):
        out = _incornicia_motivo_leggero(out)

    return out if out and out.strip() else s


def _prosa_multifilo_gia_ordinata(frasi: List[str]) -> bool:
    """True se ogni filone ha una frase sostanziale e il motivo acuto è già in testa."""
    if len(frasi) < 2:
        return False
    if any(len(f) < 40 for f in frasi[:3]):
        return False
    filoni = _filoni_distrettuali(frasi)
    if len(filoni) < 2:
        return False
    # Motivo acuto (lombare/massaggio/blocco) già nella prima frase
    head = frasi[0].lower()
    if not re.search(r"(?i)\b(?:lombalg|lombare|massagg|blocc)", head):
        return False
    # Almeno un altro filone nelle frasi successive
    tail_filoni = _filoni_distrettuali(frasi[1:])
    return bool(tail_filoni - {"lombare"})


def _incornicia_motivo_leggero(text: str) -> str:
    """
    Storico: prefissava «Come motivo di consulto riferisce».
    Ora lascia la prosa com'è (niente cornice fissa in testa ai sintomi).
    """
    return str(text or "").strip()


# --- Coerenza S → A (filo rosso / problemi / dinamica) ---

_RX_FILO_ROSSO_CODA_A = re.compile(
    r"(?is)(?P<tail>\s*(?:"
    r"All['\u2019]esame\s+obiettivo|"
    r"Sul\s+piano\s+strutturale|"
    r"Nella\s+lettura\s+evolutiva|"
    r"Il\s+panorama\s+interpretativo|"
    r"Tra\s+i\s+reperti\s+pi[uù]\s+rilevanti|"
    r"In\s+sintesi\s+interpretativa"
    r").*)$"
)

_RX_FILO_ROSSO_LEAD_S = re.compile(
    r"(?i)^\s*(?:Come\s+motivo\s+di\s+consulto|La\s+paziente\s+(?:lamenta|riferisce)|"
    r"Il\s+paziente\s+(?:lamenta|riferisce))"
)


def _scrub_prosa_allineata_a_s(
    text: str,
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Ripara prosa + lateralità (stesso canone di S) su un pezzo A."""
    s = str(text or "").strip()
    if not s:
        return s
    s = ripara_prosa_motivo_s(s, transcript=transcript)
    tr = transcript or ""
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if not tr and isinstance(s1, dict):
        tr = str(
            s1.get("_testo_colloquio_grezzo")
            or s1.get("testo_colloquio_grezzo")
            or ""
        )
    if tr or s1:
        try:
            from core.lateralita_chiarimenti_anamnesi import depura_lateralita_in_prosa_s

            s = depura_lateralita_in_prosa_s(
                s,
                s1 or {"_testo_colloquio_grezzo": tr[:200000]},
                transcript=tr,
            )
        except Exception:
            pass
    s = _ripara_label_operato_conflitto(s, transcript=tr)
    s = _completa_compenso_da_transcript(s, tr)
    return s.strip()


def allinea_sintesi_interpretativa_a_s(
    sintesi: str,
    descrizione_sintomi: str,
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Allinea il filo rosso al S canone: se la testa è una copia di S (anche rotta),
    la sostituisce con ``descrizione_sintomi`` scrubbata; preserva la coda A.
    """
    sint = str(sintesi or "").strip()
    s_canon = str(descrizione_sintomi or "").strip()
    if s_canon:
        s_canon = scrub_descrizione_sintomi_motivo(
            s_canon, transcript=transcript, step1_parsed=step1_parsed
        ).strip()
    if not sint:
        return s_canon
    sint = _scrub_prosa_allineata_a_s(
        sint, transcript=transcript, step1_parsed=step1_parsed
    )
    if not s_canon:
        return sint

    m = _RX_FILO_ROSSO_CODA_A.search(sint)
    head = sint[: m.start()].strip() if m else sint
    tail = m.group("tail").strip() if m else ""

    head_looks_like_s = bool(
        _RX_FILO_ROSSO_LEAD_S.search(head)
        or re.search(
            r"(?i)\b(?:lombalg|dolorino|ginocchio\s+(?:sinistr|destr)|massaggio|"
            r"blocco\s+iniziale|digrignanza|anza\s+frequente)\b",
            head,
        )
    )
    if head_looks_like_s and (tail or len(head) > 80):
        head_out = s_canon.rstrip(" .")
        if tail:
            return f"{head_out}. {tail.lstrip()}".strip()
        return head_out
    if not tail and head_looks_like_s and len(sint) > 60:
        return s_canon
    return sint


def allinea_coerenza_s_a_su_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Propaga il canone S alla sezione A (filo rosso, problemi, dinamica, osservazioni).
    Ritorna il numero di campi modificati.
    """
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    scrub_descrizione_sintomi_motivo_su_soap(
        soap, transcript=transcript, step1_parsed=step1_parsed
    )
    s_canon = str(sub.get("descrizione_sintomi") or "").strip()
    tr = transcript or str(soap.get("_trascrizione_riferimento") or "")
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if s1 is None and isinstance(soap.get("_step1_parsed"), dict):
        s1 = soap.get("_step1_parsed")

    def _ripara_trunc(s: str) -> str:
        try:
            from core.clinical_text_truncation import ripara_coda_troncata_da_contesto

            obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
            o_blob = " ".join(
                str(obj.get(k) or "")
                for k in (
                    "limitazioni_funzionali",
                    "segni_clinici",
                    "note_esame",
                    "osservazioni_esame",
                )
            )
            return ripara_coda_troncata_da_contesto(
                s,
                s_canon,
                tr,
                str(sub.get("storia_clinica") or ""),
                o_blob,
            )
        except Exception:
            return s

    n = 0
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return 0
    ass = dict(ass)

    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        vi2 = dict(vi)
        sint0 = str(vi2.get("sintesi_interpretativa") or "")
        if sint0.strip():
            sint1 = allinea_sintesi_interpretativa_a_s(
                sint0, s_canon, transcript=tr, step1_parsed=s1
            )
            if sint1 != sint0:
                vi2["sintesi_interpretativa"] = sint1
                n += 1
        for vk in ("contesto_clinico", "lettura_clinica", "sintesi", "testo", "narrativa"):
            raw = vi2.get(vk)
            if isinstance(raw, str) and raw.strip():
                cleaned = _scrub_prosa_allineata_a_s(raw, transcript=tr, step1_parsed=s1)
                cleaned = _ripara_trunc(cleaned)
                if cleaned != raw:
                    vi2[vk] = cleaned
                    n += 1
        ds = vi2.get("dinamica_sistemi")
        if isinstance(ds, list):
            nuovi_ds: List[Any] = []
            changed_ds = False
            for row in ds:
                if not isinstance(row, dict):
                    nuovi_ds.append(row)
                    continue
                r = dict(row)
                filoni = r.get("filoni")
                if isinstance(filoni, list):
                    nf = []
                    for f in filoni:
                        f0 = str(f or "").strip()
                        if not f0:
                            continue
                        f1 = _scrub_prosa_allineata_a_s(f0, transcript=tr, step1_parsed=s1)
                        f1 = _ripara_trunc(f1)
                        if f1 != f0:
                            changed_ds = True
                        if len(f1) < 28 and not re.search(
                            r"(?i)\b(?:dolor|lomb|ginocch|cervic|intervent|euthyrox|ipotiroid)\w*",
                            f1,
                        ):
                            changed_ds = True
                            continue
                        nf.append(f1)
                    r["filoni"] = nf
                nota = str(r.get("nota") or "").strip()
                if nota:
                    n1 = _scrub_prosa_allineata_a_s(nota, transcript=tr, step1_parsed=s1)
                    n1 = _ripara_trunc(n1)
                    if n1 != nota:
                        r["nota"] = n1
                        changed_ds = True
                nuovi_ds.append(r)
            if changed_ds:
                vi2["dinamica_sistemi"] = nuovi_ds
                n += 1
        ass["valutazione_interpretativa"] = vi2
    elif isinstance(vi, str) and vi.strip():
        cleaned = allinea_sintesi_interpretativa_a_s(
            vi, s_canon, transcript=tr, step1_parsed=s1
        )
        if cleaned != vi:
            ass["valutazione_interpretativa"] = cleaned
            n += 1

    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        nuovi_pc: List[Any] = []
        changed_pc = False
        for p in pc:
            if not isinstance(p, dict):
                nuovi_pc.append(p)
                continue
            row = dict(p)
            desc = str(row.get("descrizione") or "")
            if desc.strip():
                d1 = _scrub_prosa_allineata_a_s(desc, transcript=tr, step1_parsed=s1)
                d1 = _ripara_trunc(d1)
                if s_canon and re.search(r"(?i)ginocchio\s+sinistr", s_canon):
                    if re.search(r"(?i)ginocchio\s+destr\w*\s+operat|destr\w*\s+operat", d1):
                        d1 = re.sub(
                            r"(?i)\bginocchio\s+destr\w*\s+(operat\w*)",
                            r"ginocchio sinistro \1",
                            d1,
                        )
                        d1 = re.sub(
                            r"(?i)\bIl\s+destr\w*\s+(operat\w*)",
                            r"il ginocchio sinistro \1",
                            d1,
                        )
                if d1 != desc:
                    row["descrizione"] = d1
                    changed_pc = True
            nuovi_pc.append(row)
        if changed_pc:
            ass["problemi_clinici"] = nuovi_pc
            n += 1

    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        cat_out: Dict[str, List[str]] = {}
        changed_cat = False
        for key in ("risolti", "persistenti", "nuovi"):
            items = []
            for x in cat.get(key) or []:
                x0 = str(x or "").strip()
                if not x0:
                    continue
                x1 = _scrub_prosa_allineata_a_s(x0, transcript=tr, step1_parsed=s1)
                x1 = _ripara_trunc(x1)
                if x1 != x0:
                    changed_cat = True
                if len(x1) < 20 and not re.search(r"(?i)\b(?:dolor|lomb|ginocch)\w*", x1):
                    changed_cat = True
                    continue
                items.append(x1)
            cat_out[key] = items
        if changed_cat:
            ass["categorizzazione_sintomi"] = cat_out
            n += 1

    for key in ("osservazioni_generiche", "osservazioni_specifiche", "ipotesi_diagnostiche"):
        raw = ass.get(key)
        if isinstance(raw, list):
            out_l = []
            changed = False
            for x in raw:
                x0 = str(x or "").strip()
                if not x0:
                    continue
                x1 = _scrub_prosa_allineata_a_s(x0, transcript=tr, step1_parsed=s1)
                x1 = _ripara_trunc(x1)
                if x1 != x0:
                    changed = True
                out_l.append(x1)
            if changed:
                ass[key] = out_l
                n += 1
        elif isinstance(raw, str) and raw.strip():
            x1 = _scrub_prosa_allineata_a_s(raw, transcript=tr, step1_parsed=s1)
            x1 = _ripara_trunc(x1)
            if x1 != raw:
                ass[key] = x1
                n += 1

    soap["assessment"] = ass
    return n


def allinea_coerenza_s_a_testo(
    sintesi: str,
    descrizione_sintomi: str,
    *,
    transcript: str = "",
) -> str:
    """Helper UI/PDF: allinea una sintesi al S canone senza mutare il SOAP dict."""
    return allinea_sintesi_interpretativa_a_s(
        sintesi, descrizione_sintomi, transcript=transcript
    )
