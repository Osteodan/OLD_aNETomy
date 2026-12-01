# -*- coding: utf-8 -*-
"""
Regole generali SOAP / Step 1 (stile aNETomy-Copia) — valgono per **ogni** colloquio.

**Contratto canonico v2:** ``core.soap_build.contract`` (BUILD-*, MODE-*, pipeline).

Pipeline:
  LLM narrativa → `apply_narrativa_step1_invariants` → bridge/compile
  SOAP compilata → `finalize_soap_for_persist` (SOAP-BUILD v2) **oppure**
    `apply_compiled_soap_invariants` → … → `finalizza_narrazione_soap` (NARR-SOAP)

I pattern specifici (distretti attivi, leak piano, ecc.) vivono in `copia_anamnesi_normalize`;
questo modulo è il catalogo legacy delle regole + validazione QA inline.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# --- Catalogo regole (id → descrizione per log, test, documentazione interna) ---
SOAP_STEP1_INVARIANTS: Dict[str, str] = {
    "ATTR-01": "S = anamnesi/sintomi paziente; O = reperti terapista in seduta; A = giudizio; P = piano.",
    "S-STRUCT-01": "ANAMNESI con sottosezioni fisse (remota, comorbidità, esami riferiti, anamnesi prossima, sintomi P1), ciascuna una volta.",
    "S-STRUCT-02": "Vietato doppio titolo «Anamnesi:» prima di «Anamnesi patologica remota».",
    "S-SINTESI-01": "«Distretti attivi:» solo in SINTESI CLINICA, mai in Sintomi riferiti / motivo / storia.",
    "S-SINTOMI-01": "Sintomi riferiti: solo disturbi attuali (dolore, limitazione, pattern), non anamnesi remota.",
    "S-SINTOMI-02": "Vietato reinserire titoli di sezione (Comorbidità, Esami, Anamnesi patologica) dentro Sintomi.",
    "S-SINTOMI-03": "Vietato piano terapeutico, monitoraggi generici, Nordic walking, Tachipirina nei sintomi.",
    "S-ANAM-01": "Interventi/traumi/protesi/artroplastica in anamnesi remota, non in sintomi attuali.",
    "S-ANAM-02": "Farmaci e comorbidità in blocco dedicato; niente frammenti ASR «assume farmaci);» negli esami.",
    "COD-SO-01": "Anamnesi (S) → codici P1/P2; reperti esame (O) e DS → codici P3 (vedi codici_distribuzione_regole).",
    "O-01": "OBIETTIVO solo con reperti reali in seduta; se assente in trascrizione, omettere sezione (no placeholder).",
    "A-01": "VALUTAZIONE: solo ragionamento clinico; no ripetizione elenco sintomi o anamnesi.",
    "A-02": "Prima visita: categorizzazione «persistenti» vuota (sintomi già in S), non elenco duplicato.",
    "P-01": "PLAN: solo indicazioni esplicite del terapista in seduta.",
    "S-MOTIVO-01": "Motivo/sintomi attuali: solo disturbi odierni; no anamnesi/comorbidità/giudizio O.",
    "S-PREFIX-01": "Vietato prefisso lettera SOAP nel testo («S -», «O -», «P -» o bare «O Sindrome»): ATTR-01 è meta, non bullet.",
}
try:
    from core.step1_soap_sync import STEP1_SOAP_SYNC_RULES

    SOAP_STEP1_INVARIANTS.update(STEP1_SOAP_SYNC_RULES)
except Exception:
    pass

# Prefissi lettera-sezione che il LLM a volte inserisce dopo ATTR-01 (artefatto, non contenuto clinico)
_RX_SOAP_LETTER_PREFIX_LINE = re.compile(
    r"(?im)^(\s*(?:[-*•○◦▪]\s*)?)([SOAP])\s*[-–—:.)]\s*"
)
_RX_SOAP_LETTER_PREFIX_INLINE = re.compile(
    r"(?i)(?<=[,;.])\s*([soap])\s*[-–—:.)]\s*"
)
_RX_SOAP_LETTER_PREFIX_MID = re.compile(
    r"(?i)\s+([soap])\s*[-–—:.)]\s+"
)
# Variante senza trattino: «O Sindrome…», «S Dolore…», «P Monitoraggio…»
# (non «A …»: in italiano «A sinistra / A volte» è legittimo)
_RX_SOAP_LETTER_BARE_LINE = re.compile(
    r"(?im)^(\s*(?:[-*•○◦▪]\s*)?)([SOP])\s+(?=[A-ZÀÈÉÌÒÙ])"
)
_RX_SOAP_LETTER_BARE_BOUNDARY = re.compile(
    r"(?i)(?<=[.!?]\s)([SOP])\s+(?=[A-ZÀÈÉÌÒÙ])"
)
_RX_SOAP_LETTER_BARE_INLINE = re.compile(
    r"(?i)(?<=[,;:]\s)([SOP])\s+(?=[A-ZÀÈÉÌÒÙ])"
)
# Pallino unicode confuso con «O» in PDF/export
_RX_SOAP_BULLET_CIRCLE = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s)|(?<=[,;:]\s))[○◦▪]\s+(?=[A-ZÀÈÉÌÒÙ])"
)


def strip_soap_section_prefix_leak(text: str) -> str:
    """
    Rimuove prefissi lettera SOAP («S -», «O Sindrome», «P: …») dal testo clinico.
    Leak ATTR-01 / etichette di sezione: non sono contenuto clinico.
    """
    t = (text or "").replace("\r\n", "\n")
    if not t.strip():
        return ""
    lines: List[str] = []
    for ln in t.split("\n"):
        line = _RX_SOAP_LETTER_PREFIX_LINE.sub(r"\1", ln)
        line = _RX_SOAP_LETTER_BARE_LINE.sub(r"\1", line)
        line = _RX_SOAP_LETTER_PREFIX_INLINE.sub(" ", line)
        line = _RX_SOAP_LETTER_BARE_INLINE.sub("", line)
        line = _RX_SOAP_BULLET_CIRCLE.sub("", line)
        prev = None
        while prev != line:
            prev = line
            line = _RX_SOAP_LETTER_PREFIX_MID.sub(" ", line)
            line = _RX_SOAP_LETTER_BARE_BOUNDARY.sub("", line)
        line = re.sub(r"\s{2,}", " ", line).strip()
        lines.append(line)
    return "\n".join(lines).strip()

_RX_LEAK_IN_MOTIVO = re.compile(
    r"(?i)\b(?:"
    r"artroplastica|artroprotesi|"
    r"aritmia\s+cardiaca|"
    r"ipercolesterolemia|ipertensione\s+arteriosa|"
    r"cardioaspirina|metformina|ozempic|"
    r"mobilit[aà]\s+articolare\s+.*globalmente|"
    r"globalmente\s+ridotta|"
    # «Riferisce inoltre» è un connettivo aggiunto da compose: è un leak solo quando
    # introduce contenuto anamnestico (interventi/protesi), non un sintomo attuale.
    r"riferisce\s+inoltre\s+(?:operazione|protesi|pulizia|intervent)|"
    r"sperone\s+calcaneare|"
    r"in\s+terapia\s+per\s+regolare"
    r")\b"
)
_RX_GARBLED_MEDICAZIONI = re.compile(r"(?i)(?:\)\s*;|\)\s*;\s*assume|in\s+terapia\s+con\s+statine\)\s*;)")

# Pattern vietati nella sezione Sintomi (qualsiasi colloquio)
_FORBIDDEN_IN_SINTOMI: Tuple[Tuple[str, str], ...] = (
    (r"(?i)\bdistretti\s+attivi\s*:", "S-SINTESI-01"),
    (r"(?i)\bcomorbidit[aà]\s+e\s+terapia", "S-SINTOMI-02"),
    (r"(?i)\besami[/\s]*referti\s+in\s+anamnesi", "S-SINTOMI-02"),
    (r"(?i)\banamnesi\s+patologica\s+remota", "S-SINTOMI-02"),
    (r"(?i)\b(?:monitorare\s*:|rivalutare\s*:|nordic\s+walking|tachipirina)", "S-SINTOMI-03"),
    (r"(?i)\btrattamento\s+odierno\b", "S-SINTOMI-03"),
    (r"(?i)\bartroplastica|artroprotesi\b", "S-ANAM-01"),
    (r"(?i)\boperazione\s+per\s+distacco", "S-ANAM-01"),
    # Leak O/A → S (rete DS, esame, sintesi assessment)
    (r"(?i)\btc\s*[≥>=]\s*\d", "S-MOTIVO-01"),
    (r"(?i)\brete\s+somatica\b", "S-MOTIVO-01"),
    (r"(?i)\bsintesi\s+interpretativa\b", "S-MOTIVO-01"),
    (r"(?i)\bpattern\s+di\s+rigidit[aà]\s+segmentaria\b", "S-MOTIVO-01"),
    (r"(?i)\bmodulo\s+costo[- ]?toraco[- ]?lombar", "S-MOTIVO-01"),
    (r"(?i)\bvalutazione\s+mobilit[aà]\s+articolare\b", "S-MOTIVO-01"),
    (r"(?i)\bil\s+terapista\s+(?:rileva|osserva|nota|palpa|evidenzia)\b", "S-MOTIVO-01"),
    (r"(?i)\ball['’]esame\b", "S-MOTIVO-01"),
    (r"(?i)\bsi\s+evidenzia\b", "S-MOTIVO-01"),
)

# Frasi monche / meta senza contenuto clinico (scarto LLM)
_RX_FRASE_MONCA_SINTOMI = re.compile(
    r"(?i)^(?:"
    r"(?:riferisce\s+)?(?:che\s+)?(?:il\s+)?quadro\s+attuale\s+riguarda|"
    r"riferisce\s+(?:il\s+)?quadro(?:\s+attuale)?|"
    r".*\b(?:riguarda|consiste\s+in|include)\s*$"
    r")\.?$"
)

# Contenuto clinico minimo perché una frase «citi» davvero un sintomo: un termine
# sintomatologico oppure un riferimento anatomico. Evita che restino in «Sintomi riferiti»
# frammenti-qualificatore senza sintomo (es. «soprattutto al risveglio mattutino»).
_RX_CONTENUTO_SINTOMO = re.compile(
    r"(?i)\b("
    # sintomi / descrittori
    r"dolor\w*|dolent\w*|indolenz\w*|brucior\w*|fastidi\w*|fitt\w*|"
    r"rigid\w*|limitazion\w*|limitat\w*|blocc\w*|contrattur\w*|tension\w*|"
    r"gonfior\w*|tumefazion\w*|edem\w*|infiammazion\w*|infiammat\w*|"
    r"parestesi\w*|formicoli\w*|intorpidiment\w*|addormentament\w*|"
    r"debolezz\w*|ipostenia|instabilit\w*|cediment\w*|"
    r"cramp\w*|spasm\w*|tremor\w*|scrosci\w*|click|"
    r"cefale\w*|mal\s+di\s+testa|emicrani\w*|vertigin\w*|nause\w*|insonni\w*|"
    r"lombalg\w*|cervicalg\w*|bruxism\w*|digrign\w*|"
    r"sensibilit\w*|calore|prurit\w*|disturb\w*|deficit|difficolt\w*|"
    # riferimenti anatomici
    r"coll\w|cervical\w*|nuc\w*|spall\w*|braccio|gomit\w*|polso|man[oi]|dit[oa]|"
    r"schien\w*|dorsal\w*|lombar\w*|sacr\w*|bacin\w*|anc\w*|cosci\w*|"
    r"ginocchi\w*|gamb\w*|cavigli\w*|pied\w*|alluce|tallone|calcag\w*|"
    r"toric\w*|torac\w*|addom\w*|mascell\w*|mandibol\w*|test[ae]|cran\w*|"
    r"rachid\w*|colonna|muscol\w*|tendin\w*|articolazion\w*|nerv\w*|sciatic\w*|atm"
    r")\b"
)


# Contesto clinico utile anche senza un sintomo nominato: durata, decorso, iter del
# problema attuale (per le prime visite l'iter va in S, non solo in storia).
_RX_CONTENUTO_CONTESTO = re.compile(
    r"(?i)\b("
    r"\d+[.,]?\d*\s*(?:anni|anno|mesi|mese|settiman\w*|giorn\w*)|"
    r"da\s+(?:circa\s+)?\d|"
    r"peggiorament\w*|miglioramen\w*|progressiv\w*|acuto|cronic\w*|"
    r"insort\w*|massagg\w*|"
    r"recidiv\w*|riacutizz\w*|episodi\w*|"
    r"consulenz\w*|fisioterap\w*|osteopat\w*|specialist\w*|ortopedic\w*|"
    r"beneficio|antinfiammator\w*|terapi\w*|infiltrazion\w*|intervent\w*|"
    r"esam\w*|risonanz\w*|radiograf\w*|ecograf\w*|visit\w*|trauma\w*|cadut\w*"
    r")\b"
)


def _chunk_cita_sintomo(chunk: str) -> bool:
    """True se la frase nomina un sintomo/riferimento anatomico o un contesto clinico
    utile (durata, decorso, iter): solo i frammenti-qualificatore puri vanno scartati."""
    c = chunk or ""
    return bool(_RX_CONTENUTO_SINTOMO.search(c) or _RX_CONTENUTO_CONTESTO.search(c))


_PLACEHOLDER = "(Nessun dato clinico esplicito in seduta per questa sezione.)"

STEP1_NARRATIVA_LETTURA_RAPIDA = """
**LETTURA RAPIDA (`narrativa_clinica_estratta`) — canovaccio seduta:**
- Un fatto = una riga `-`. Prosa clinica autonoma. Niente JSON/ICD/dialogo verbatim / «S -» «O -».
- Target ≤ 6.000 caratteri.
- Smista per fase: P1 (motivo ora) | prossima/iter | remota (1 riga/evento) | esami strumentali |
  O (solo lettino/teaching odierno) | A (sintesi breve) | P (solo esplicito).
- Tag ASR `[Paziente]` spesso errati: teaching/esame → O.
- Se nessun esame in seduta → ometti sezione O (niente placeholder).

**Schema (ordine):**
SINTESI CLINICA: motivo oggi + max 5 righe (O chiave solo se eseguito; prossimo passo)
ANAMNESI: remota | comorbidità | esami/referti | prossima/scatenante | sintomi P1
OBIETTIVO (se eseguito) | ASSESSMENT | PLAN | NOTE OPERATORE (se presenti)
"""


def motivo_sintomi_from_step1_parsed(
    step1_parsed: Optional[Dict[str, Any]],
) -> str:
    """
    Motivo/sintomi attuali da Step 1 (estratto strutturato + narrativa integrativa).
    """
    if not isinstance(step1_parsed, dict):
        return ""
    try:
        from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1
        from core.soap_step1_invariants import scrub_descrizione_sintomi_field

        out = compila_descrizione_sintomi_da_step1(step1_parsed)
        if out.strip():
            return scrub_descrizione_sintomi_field(out, step1_parsed=None)
    except Exception:
        pass
    return ""


_RX_META_TITOLI_SINTOMI = re.compile(
    r"(?i)\b("
    r"altri\s+sintomi\s+riferiti|"
    r"motivo\s+(?:centrale\s+)?di\s+consult(?:o|azione)(?:\s+primari[oa])?|"
    r"sintomi\s+riferiti|"
    r"motivo\s+del\s+consulto\s+e\s+sintom(?:i|atologia)\s+attual(?:i|e)"
    r")\s*:?\s*"
)


def _rimuovi_intestazioni_meta_sintomi(text: str) -> str:
    """Rimuove titoli-sezione finiti nel testo (leak da pipeline Step 1)."""
    t = _RX_META_TITOLI_SINTOMI.sub("", str(text or ""))
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\.\s+\.", ".", t)
    return t.strip()


def scrub_descrizione_sintomi_operatore(text: str) -> str:
    """
    Ripulitura minima quando il terapista ha salvato «Sintomi riferiti»:
    niente ricomposizione né riordino (compose_motivo_lines_to_prose).
    """
    from core.copia_anamnesi_normalize import strip_distretti_attivi_meta

    raw = strip_distretti_attivi_meta((text or "").strip())
    if not raw:
        return ""
    try:
        from core.soap_compila_da_step1 import scrub_privacy_clinical_text

        raw = scrub_privacy_clinical_text(raw)
    except Exception:
        pass
    raw = strip_soap_section_prefix_leak(raw)
    raw = _rimuovi_intestazioni_meta_sintomi(raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    return raw


def scrub_descrizione_sintomi_field(
    text: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Ripulisce motivo/sintomi attuali (regole S-MOTIVO-01, S-SINTESI-01).

    Invariante: se lo scrub lascia stringa vuota, **resta vuota**.
    Non ripristinare mai ``original``: quel fallback reintroduceva leak O
    (alluce, teaching ASR) in qualunque tipo di colloquio.
    Una S vuota è recuperabile da Step 1; un reperto O in S no.
    """
    original = str(text or "").strip()
    if step1_parsed and not original:
        pref = motivo_sintomi_from_step1_parsed(step1_parsed)
        if pref:
            return pref

    from core.copia_anamnesi_normalize import strip_distretti_attivi_meta

    raw = strip_distretti_attivi_meta(original)
    try:
        from core.soap_compila_da_step1 import scrub_privacy_clinical_text

        raw = scrub_privacy_clinical_text(raw)
    except Exception:
        pass
    if not raw:
        return ""

    if re.search(r"\n\s*\n", raw):
        blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
        puliti = [
            _scrub_descrizione_sintomi_paragrafo(b, step1_parsed=step1_parsed)
            for b in blocks
        ]
        puliti = [p for p in puliti if p.strip()]
        out = "\n\n".join(puliti).strip()
    else:
        out = _scrub_descrizione_sintomi_paragrafo(raw, step1_parsed=step1_parsed)

    if not out:
        return ""

    try:
        from core.soap_s_organizzazione import (
            organizza_descrizione_sintomi,
            raffina_prosa_sintomi_referto,
        )

        out = organizza_descrizione_sintomi(out) or out
        out = raffina_prosa_sintomi_referto(out) or out
    except Exception:
        pass
    try:
        from core.attribuzione_s_o_reperti import rimuovi_reperti_o_da_testo_s

        # Risultato anche vuoto: non tenere leak O residui.
        out = rimuovi_reperti_o_da_testo_s(out)
    except Exception:
        pass
    return out


def _step1_e_seduta_evolutiva(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        return bool(is_seduta_evolutiva(step1_parsed))
    except Exception:
        return False


def _scrub_descrizione_sintomi_paragrafo(
    raw: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """Ripulisce un singolo paragrafo motivo/sintomi (regole S-MOTIVO-01, S-SINTESI-01)."""
    if not (raw or "").strip():
        return ""

    kept: List[str] = []
    # Anche `;` : Gemini spesso concatena leak O/A con sintomi reali.
    for chunk in re.split(r"(?<=[.!?])\s+|\n+|;\s*", raw):
        c = chunk.strip().lstrip("-•*").strip()
        if len(c) < 8:
            continue
        # Toglie clausole «e il terapista rileva…» lasciando eventuale voce paziente.
        c = re.sub(
            r"(?i),?\s*(?:e\s+)?il\s+terapista\s+(?:rileva|osserva|nota|palpa|evidenzia)\b[^.;]*",
            "",
            c,
        ).strip(" ,;")
        if len(c) < 8:
            continue
        if _RX_FRASE_MONCA_SINTOMI.match(c):
            continue
        if _RX_LEAK_IN_MOTIVO.search(c):
            continue
        try:
            from core.attribuzione_s_o_reperti import e_reperto_o_non_voce_paziente

            if e_reperto_o_non_voce_paziente(c):
                continue
        except Exception:
            pass
        skip = False
        for rx, _rule in _FORBIDDEN_IN_SINTOMI:
            if re.search(rx, c):
                skip = True
                break
        if skip:
            continue
        if not _step1_e_seduta_evolutiva(step1_parsed):
            try:
                from core.soap_subjective_separation import is_leak_cross_visita_in_sintomi

                if is_leak_cross_visita_in_sintomi(c):
                    continue
            except Exception:
                pass
        kept.append(c)

    if not kept:
        return ""
    # Scarta i frammenti-qualificatore che non nominano alcun sintomo (riferimenti
    # temporali/contestuali dangling), purché restino frasi che citano un sintomo reale.
    con_sintomo = [c for c in kept if _chunk_cita_sintomo(c)]
    if con_sintomo and len(con_sintomo) < len(kept):
        kept = con_sintomo
    try:
        from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

        kept_joined = ". ".join(kept)
        stripped = rimuovi_meta_iter_da_sintomi(kept_joined)
        if stripped:
            kept = [s.strip().rstrip(".") for s in re.split(r"(?<=[.!?])\s+", stripped) if s.strip()]
    except Exception:
        pass
    # Nessuna ricomposizione per distretto: spezza/perde sintomi (clavicola, gonfiore…).
    out = ". ".join(kept)
    if not _step1_e_seduta_evolutiva(step1_parsed):
        try:
            from core.soap_subjective_separation import depura_delta_seduta_da_descrizione_sintomi

            out = depura_delta_seduta_da_descrizione_sintomi(out, evolutiva=False)
        except Exception:
            pass
    return out


def reconcile_medicazioni_with_storia(subjective: Dict[str, Any]) -> None:
    """
    Se la terapia cronica è già in storia_clinica (blocco comorbidità), evita
    «Stato farmacologico» parziale/duplicato nel PDF.
    """
    if not isinstance(subjective, dict):
        return
    med = str(subjective.get("medicazioni_attuali") or "").strip()
    if not med:
        return
    sc = str(subjective.get("storia_clinica") or "")
    if re.search(r"(?i)comorbidit[aà].*terapia\s+cronica", sc):
        subjective["medicazioni_attuali"] = ""
        return
    farmaci_in_med = len(re.findall(r"(?i)\b(?:statine|metformina|ozempic|cardioaspirina|arcoxia|tachipirina)\b", med))
    farmaci_in_sc = len(re.findall(r"(?i)\b(?:statine|metformina|ozempic|cardioaspirina|arcoxia|tachipirina)\b", sc))
    if farmaci_in_sc >= 2 and farmaci_in_med <= 1:
        subjective["medicazioni_attuali"] = ""


def scrub_medicazioni_field(text: str) -> str:
    """Rimuove frammenti ASR tipo «in terapia con statine);»."""
    t = (text or "").strip()
    if not t:
        return ""
    t = re.sub(r"\)\s*;\s*", "; ", t)
    if not _RX_GARBLED_MEDICAZIONI.search(t) and ");" not in t:
        return t
    lines: List[str] = []
    for ln in re.split(r"[\n;]+", t):
        s = ln.strip().lstrip("-").strip()
        if len(s) < 6:
            continue
        if re.match(r"(?i)^in\s+terapia\s+con\s+statine\s*$", s):
            continue
        if re.match(r"(?i)^\)\s*;?\s*$", s):
            continue
        if _RX_GARBLED_MEDICAZIONI.search(s) and len(s) < 35:
            continue
        lines.append(s)
    return "; ".join(lines) if lines else ""


def scrub_assessment_categorizzazione(
    assessment: Dict[str, Any],
    descrizione_sintomi: str = "",
) -> Dict[str, Any]:
    """A-02: toglie da «persistenti» le righe già presenti nel motivo (prima visita)."""
    if not isinstance(assessment, dict):
        return assessment or {}
    ass = dict(assessment)
    cat = ass.get("categorizzazione_sintomi")
    if not isinstance(cat, dict):
        return ass
    cat = dict(cat)
    ds_norm = re.sub(r"\s+", " ", (descrizione_sintomi or "").lower())[:400]
    kept_p: List[str] = []
    for item in cat.get("persistenti") or []:
        s = str(item or "").strip()
        if not s:
            continue
        sn = re.sub(r"\s+", " ", s.lower())[:120]
        if ds_norm and sn in ds_norm:
            continue
        if _RX_LEAK_IN_MOTIVO.search(s):
            continue
        kept_p.append(s)
    cat["persistenti"] = kept_p
    ass["categorizzazione_sintomi"] = cat
    return ass


def apply_narrativa_step1_invariants(narrativa: str) -> str:
    """
    Normalizzazione deterministica post-LLM (tutti i colloqui).
    Ripara ANAMNESI/O/A secondo invarianti Copia.
    """
    from core.copia_anamnesi_normalize import normalize_narrativa_step1_copia

    cleaned = strip_soap_section_prefix_leak((narrativa or "").strip())
    cleaned = normalize_narrativa_step1_copia(cleaned)
    try:
        from core.attribuzione_s_o_reperti import scrub_leak_o_da_narrativa

        cleaned = scrub_leak_o_da_narrativa(cleaned)
    except Exception:
        pass
    try:
        from core.anamnesi_remota_estrazione import ripulisci_prosa_blocco_anamnesi_in_narrativa

        cleaned = ripulisci_prosa_blocco_anamnesi_in_narrativa(cleaned)
    except Exception:
        pass
    return cleaned


def _extract_anamnesi_sintomi_blob(narrativa: str) -> Tuple[str, str]:
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
        from core.copia_anamnesi_normalize import parse_copia_anamnesi_section

        anam = (split_sezioni_trascrizione(narrativa).get("ANAMNESI") or "").strip()
        if not anam:
            return "", ""
        parsed = parse_copia_anamnesi_section(anam)
        return anam, str(parsed.get("sintomi_riferiti") or "").strip()
    except Exception:
        return "", ""


def check_narrativa_invariant_violations(narrativa: str) -> List[str]:
    """
    Controllo QA generale (non legato a un paziente).
    Ritorna lista messaggi «RULE_ID: …» per warning/error in gate o log.
    """
    violations: List[str] = []
    narr = (narrativa or "").strip()
    if not narr:
        return ["ATTR-01: narrativa vuota"]

    u = narr.upper()
    if re.search(r"(?im)^anamnesi\s*:\s*anamnesi\s+patologica", narr):
        violations.append("S-STRUCT-02: doppio titolo Anamnesi")

    _, sint = _extract_anamnesi_sintomi_blob(narr)
    if sint:
        for rx, rule_id in _FORBIDDEN_IN_SINTOMI:
            if re.search(rx, sint):
                violations.append(f"{rule_id}: pattern vietato in Sintomi riferiti")

    if re.search(r"(?is)assume\s+\w+\)\s*;", narr) and "ESAMI" in u:
        violations.append("S-ANAM-02: frammento farmaci ASR dopo Esami")

    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        sec = split_sezioni_trascrizione(narr)
        obj = (sec.get("OBIETTIVO") or "").strip()
        if obj and _PLACEHOLDER.lower() in obj.lower():
            rest = re.sub(re.escape(_PLACEHOLDER.lower()), "", obj.lower())
            if len(re.sub(r"(?i)palpazione|valutazione|:|\s", "", rest)) < 30:
                violations.append("O-01: OBIETTIVO solo placeholder")

        val = (sec.get("VALUTAZIONE EVOLUTIVA") or "").strip()
        if val:
            for rx, rule_id in (
                (r"(?i)^dolore\s+cervicale\.?\s*$", "A-01"),
                (r"(?i)^notturno\.?\s*$", "A-01"),
                (r"(?i)distretti\s+attivi", "A-01"),
            ):
                for ln in val.split("\n"):
                    body = ln.strip().lstrip("-").strip()
                    if body and re.search(rx, body):
                        violations.append(f"{rule_id}: riga assessment non è giudizio clinico")
    except Exception:
        pass

    return violations


def subjective_sintomi_editato_operatore(sub: Any) -> bool:
    """True se il terapista ha salvato manualmente «Sintomi riferiti» (non rigenerare da Step 1)."""
    return isinstance(sub, dict) and bool(sub.get("sintomi_riferiti_operatore"))


def subjective_storia_editato_operatore(sub: Any) -> bool:
    """True se storia clinica (anamnesi) è stata corretta manualmente dall'operatore."""
    return isinstance(sub, dict) and bool(sub.get("storia_clinica_operatore"))


def apply_compiled_soap_invariants(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    skip_step1_sync: bool = False,
) -> Dict[str, Any]:
    """
    Ripulisce SOAP già compilata (tutti i colloqui) prima di PDF/UI/persistenza.

    ``skip_step1_sync``: True durante ``compila_soap_da_narrativa_step1`` per evitare
    ricorsione sync → compila → invariants → sync.
    """
    if not isinstance(soap, dict):
        return soap or {}
    out = dict(soap)
    if isinstance(step1_parsed, dict) and not skip_step1_sync and not out.get("_step1_sync_applied"):
        try:
            from core.step1_soap_sync import sync_soap_da_step1

            out = sync_soap_da_step1(
                out,
                step1_parsed,
                db=db,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
            )
        except Exception:
            pass
    try:
        from core.copia_anamnesi_normalize import _clean_valutazione_body
        from core.soap_compila_da_step1 import scrub_subjective_visit_geolocation

        scrub_subjective_visit_geolocation(out)
        sub = out.get("subjective")
        if isinstance(sub, dict):
            sub = dict(sub)
            try:
                from core.soap_compila_da_step1 import scrub_privacy_clinical_text

                for key in ("descrizione_sintomi",):
                    val = sub.get(key)
                    if isinstance(val, str) and val.strip():
                        sub[key] = scrub_privacy_clinical_text(val)
            except Exception:
                pass
            out["subjective"] = sub
        sub = out.get("subjective")
        if isinstance(sub, dict):
            sub = dict(sub)
            operator_sintomi = subjective_sintomi_editato_operatore(sub)
            evolutiva = False
            if isinstance(step1_parsed, dict):
                try:
                    from core.soap_subjective_evolutiva import is_seduta_evolutiva_soap

                    evolutiva = bool(is_seduta_evolutiva_soap(out, step1_parsed))
                except Exception:
                    evolutiva = False
            for key in ("descrizione_sintomi", "storia_clinica", "medicazioni_attuali"):
                val = sub.get(key)
                if isinstance(val, str) and val.strip():
                    sub[key] = strip_soap_section_prefix_leak(val)
            ds = str(sub.get("descrizione_sintomi") or "").strip()
            try:
                from core.soap_pipeline_b.guards import skip_s_postwriters

                _skip_s_b = skip_s_postwriters(out)
            except Exception:
                _skip_s_b = False
            if _skip_s_b:
                # Pipeline B: S già compilata — non ricompilare da Step1 / scrub aggressivo.
                # S-EVOL-03: togli comunque template meta-iter (validator legacy / spill).
                if ds and not operator_sintomi:
                    try:
                        from core.soap_subjective_evolutiva import rimuovi_meta_iter_da_sintomi

                        cleaned = rimuovi_meta_iter_da_sintomi(ds)
                        if cleaned and cleaned != ds:
                            sub["descrizione_sintomi"] = cleaned
                    except Exception:
                        pass
                out["subjective"] = sub
            elif operator_sintomi and ds:
                sub["descrizione_sintomi"] = scrub_descrizione_sintomi_operatore(ds)
            elif not operator_sintomi and isinstance(step1_parsed, dict):
                already_synced = bool(out.get("_step1_sync_applied"))
                projection_det = bool(out.get("_step1_projection_deterministic"))
                if not already_synced and not projection_det:
                    if evolutiva:
                        try:
                            from core.narrazione_evolutiva_seduta import compila_descrizione_sintomi_coerente
                            from core.step1_evolutivo import (
                                arricchisci_analisi_evolutiva_thin,
                                build_analisi_evolutiva_from_step1,
                            )
                            from core.step1_soap_bozza_evolutiva import (
                                _aggiorna_problemi_stato_da_confronto,
                            )

                            evo_block = out.get("analisi_evolutiva")
                            if not isinstance(evo_block, dict):
                                evo_block = build_analisi_evolutiva_from_step1(step1_parsed)
                            else:
                                evo_block = arricchisci_analisi_evolutiva_thin(evo_block)
                                cs = evo_block.get("confronto_sintomi") or {}
                                if not any(
                                    cs.get(k)
                                    for k in (
                                        "migliorati",
                                        "peggiorati",
                                        "invariati",
                                        "nuovi_emersi",
                                    )
                                ):
                                    built = build_analisi_evolutiva_from_step1(step1_parsed)
                                    if built:
                                        evo_block = {**evo_block, **built}
                                        evo_block["confronto_sintomi"] = built.get(
                                            "confronto_sintomi"
                                        ) or cs
                            if evo_block:
                                out["analisi_evolutiva"] = evo_block
                                ass = out.get("assessment")
                                if isinstance(ass, dict):
                                    _aggiorna_problemi_stato_da_confronto(ass, evo_block)
                            fed = compila_descrizione_sintomi_coerente(
                                step1_parsed,
                                evo_block,
                                previous_soap=out if isinstance(out, dict) else None,
                                assessment=ass if isinstance(ass, dict) else None,
                            )
                            if fed.strip():
                                try:
                                    from core.assessment_motivo_seduta import (
                                        ripulisci_abuso_motivo_consulto,
                                    )

                                    fed = ripulisci_abuso_motivo_consulto(fed) or fed
                                except Exception:
                                    pass
                                sub["descrizione_sintomi"] = fed.strip()
                        except Exception:
                            pass
                    elif ds:
                        sub["descrizione_sintomi"] = scrub_descrizione_sintomi_field(ds, step1_parsed)
                    else:
                        try:
                            from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

                            fed = compila_descrizione_sintomi_da_step1(step1_parsed)
                            if fed.strip():
                                sub["descrizione_sintomi"] = fed
                        except Exception:
                            pass
                if evolutiva:
                    try:
                        from core.seduta_percorso_clinico import aggancio_natura_seduta_in_s

                        ds_evo = str(sub.get("descrizione_sintomi") or "").strip()
                        if ds_evo:
                            sub["descrizione_sintomi"] = aggancio_natura_seduta_in_s(
                                ds_evo, step1_parsed
                            )
                    except Exception:
                        pass
            elif ds:
                sub["descrizione_sintomi"] = scrub_descrizione_sintomi_field(
                    ds, step1_parsed if isinstance(step1_parsed, dict) else None
                )
            if not _skip_s_b and not operator_sintomi and not evolutiva:
                ds_fin = str(sub.get("descrizione_sintomi") or "").strip()
                if ds_fin:
                    try:
                        from core.soap_subjective_separation import (
                            depura_delta_seduta_da_descrizione_sintomi,
                        )

                        depurato = depura_delta_seduta_da_descrizione_sintomi(
                            ds_fin, evolutiva=False
                        )
                        if depurato.strip():
                            sub["descrizione_sintomi"] = depurato
                    except Exception:
                        pass
            sc = sub.get("storia_clinica")
            if isinstance(sc, str) and sc.strip():
                from core.copia_anamnesi_normalize import (
                    normalize_storia_clinica_soap,
                    strip_distretti_attivi_meta,
                )

                sc = normalize_storia_clinica_soap(sc)
                sc = strip_distretti_attivi_meta(sc)
                try:
                    from core.anamnesi_remota_estrazione import (
                        ripulisci_prosa_blocco_anamnesi_in_narrativa,
                        polish_testo_anamnesi_remota_bullets,
                    )

                    # Tipografia / doppioni ASR; non impone etichette canoniche.
                    sc = ripulisci_prosa_blocco_anamnesi_in_narrativa(sc)
                    sc = polish_testo_anamnesi_remota_bullets(sc)
                except Exception:
                    pass
                if not operator_sintomi:
                    try:
                        from core.seduta_percorso_clinico import integra_motivazioni_percorso_in_storia

                        sc = integra_motivazioni_percorso_in_storia(
                            sc,
                            step1_parsed=step1_parsed,
                            prev_storia=sc,
                            motivo_seduta_precedente=str(
                                step1_parsed.get("_motivo_seduta_precedente_archivio") or ""
                            ).strip()
                            if isinstance(step1_parsed, dict)
                            else "",
                            periodo_seduta_precedente=str(
                                step1_parsed.get("_periodo_seduta_precedente") or ""
                            ).strip()
                            if isinstance(step1_parsed, dict)
                            else "",
                        )
                    except Exception:
                        pass
                sc = strip_distretti_attivi_meta(sc)
                try:
                    from core.soap_compila_da_step1 import scrub_privacy_clinical_text

                    sc = scrub_privacy_clinical_text(sc)
                except Exception:
                    pass
                sub["storia_clinica"] = sc
            med = sub.get("medicazioni_attuali")
            if isinstance(med, str) and med.strip():
                sub["medicazioni_attuali"] = scrub_medicazioni_field(med)
            reconcile_medicazioni_with_storia(sub)
            for key in ("descrizione_sintomi", "storia_clinica", "medicazioni_attuali"):
                val = sub.get(key)
                if isinstance(val, str) and val.strip():
                    sub[key] = strip_soap_section_prefix_leak(val)
            out["subjective"] = sub
            try:
                from core.soap_s_distribuzione import redistribuisci_campi_subjective_objective

                out = redistribuisci_campi_subjective_objective(out)
                sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else sub
            except Exception:
                pass
            ds_final = str(sub.get("descrizione_sintomi") or "") if isinstance(sub, dict) else ""
        else:
            ds_final = ""
        ass = out.get("assessment")
        if isinstance(ass, dict):
            ass = scrub_assessment_categorizzazione(dict(ass), ds_final)
            for key in ("osservazioni_generiche", "osservazioni_specifiche"):
                raw = ass.get(key)
                if isinstance(raw, list):
                    cleaned = []
                    for item in raw:
                        s = str(item or "").strip()
                        if not s:
                            continue
                        c = _clean_valutazione_body(s)
                        if c:
                            cleaned.append(c)
                    ass[key] = cleaned
                elif isinstance(raw, str) and raw.strip():
                    ass[key] = _clean_valutazione_body(raw)
            out["assessment"] = ass
        plan = out.get("plan")
        if isinstance(plan, dict):
            plan = dict(plan)
            for pk in (
                "raccomandazioni_immediate",
                "terapie_prescritte",
                "suggerimenti_terapeutici",
                "monitoraggio",
            ):
                raw = plan.get(pk)
                if isinstance(raw, list):
                    cleaned_list = []
                    for x in raw:
                        # Conserva dict strutturati (es. {nome, numero_sedute}):
                        # str(dict) + scrub prosa corrompeva le terapie al salvataggio.
                        if isinstance(x, dict):
                            y = dict(x)
                            for nk in ("nome", "terapia", "name", "label"):
                                if isinstance(y.get(nk), str) and y.get(nk).strip():
                                    y[nk] = strip_soap_section_prefix_leak(y[nk])
                            cleaned_list.append(y)
                            continue
                        s = strip_soap_section_prefix_leak(str(x))
                        if s:
                            cleaned_list.append(s)
                    plan[pk] = cleaned_list
                elif isinstance(raw, str) and raw.strip():
                    plan[pk] = strip_soap_section_prefix_leak(raw)
            out["plan"] = plan
    except Exception:
        pass
    try:
        from core.objective_seduta_enrich import enrich_objective_clinico
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        if not soap_post_gemini_light_enabled():
            out = enrich_objective_clinico(out, step1_parsed=step1_parsed)
    except Exception:
        pass
    try:
        from core.attribuzione_s_o_reperti import scrub_esami_strumentali_da_objective

        out = scrub_esami_strumentali_da_objective(out)
    except Exception:
        pass
    try:
        from core.plan_trattamento import normalizza_plan_trattamento

        plan = out.get("plan")
        if isinstance(plan, dict):
            out["plan"] = normalizza_plan_trattamento(dict(plan))
    except Exception:
        pass
    try:
        from core.soap_output_polish import consolidate_objective_sections
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        # Edit manuale UI su O: non ri-spezzare (ATM / temporo-mandibolare).
        # `_soap_user_edited` globale (edit S/A) NON forza preserve: altrimenti O sporca
        # resta flattenata e lo heal UI non converge.
        _o_lock = bool(
            out.get("_objective_user_edited")
            or (
                isinstance(out.get("objective"), dict)
                and (
                    out["objective"].get("_user_edited")
                    or out["objective"].get("limitazioni_funzionali_operatore")
                    or out["objective"].get("segni_clinici_operatore")
                    or out["objective"].get("osservazioni_esame_operatore")
                )
            )
        )
        if not soap_post_gemini_light_enabled() and not _o_lock:
            consolidate_objective_sections(out)
        elif _o_lock:
            consolidate_objective_sections(out, preserve_user_objective=True)
    except Exception:
        pass
    try:
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled
        from core.soap_ssot_objective import allinea_objective_ssot

        if not soap_post_gemini_light_enabled():
            # Hook SSOT: ICF. note→DS già fatto in consolidate (mid-path note complete);
            # un secondo sync qui post-format perderebbe nodi.
            out = allinea_objective_ssot(
                out,
                scrub=False,
                sync_ds=False,
                sanitize_icf=True,
                preserve_prosa=False,
            )
    except Exception:
        pass
    try:
        from core.narrazione_evolutiva_seduta import riapplica_narrazione_evolutiva_post_polish
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        if not soap_post_gemini_light_enabled():
            out = riapplica_narrazione_evolutiva_post_polish(out, step1_parsed)
    except Exception:
        pass
    try:
        from core.subjective_s_gate import applica_gate_subjective_soap
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        if not soap_post_gemini_light_enabled():
            out = applica_gate_subjective_soap(
                out,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
    except Exception:
        pass
    try:
        from core.soap_narrativa_finale import finalizza_narrazione_soap
        from core.soap_post_gemini_light import soap_post_gemini_light_enabled

        if not soap_post_gemini_light_enabled():
            out = finalizza_narrazione_soap(
                out,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
                inplace=True,
            )
    except Exception:
        pass
    return out


def merge_invariant_gate_result(
    gate: Dict[str, Any],
    narrativa: str,
    *,
    invariant_errors_as_blocking: bool = False,
) -> Dict[str, Any]:
    """Arricchisce il risultato di `validate_step1_output_gate` con violazioni invarianti."""
    result = dict(gate or {})
    errors = list(result.get("errors") or [])
    warnings = list(result.get("warnings") or [])
    for msg in check_narrativa_invariant_violations(narrativa):
        if invariant_errors_as_blocking:
            errors.append(msg)
        else:
            warnings.append(msg)
    result["errors"] = errors
    result["warnings"] = warnings
    result["ok"] = len(errors) == 0
    result["invariant_violations"] = check_narrativa_invariant_violations(narrativa)
    return result
