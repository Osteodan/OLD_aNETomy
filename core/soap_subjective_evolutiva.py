# -*- coding: utf-8 -*-
"""
Regole generali **S — seduta evolutiva** (secondo incontro e follow-up).

Allineato al modello **S-PERCORSO** (``core/seduta_percorso_clinico.py``): S è il report
del racconto del paziente lungo il percorso clinico, non un template amministrativo.

  S-EVOL-01  ``descrizione_sintomi`` = **racconto longitudinale integrato** in voce paziente
             (filoni ancora attivi → delta rispetto seduta precedente → novità/cambiamenti);
             prosa continua (S-EVOL-S-NARR). Il giudizio clinico strutturato resta in **A**.
  S-EVOL-02  Il **giudizio clinico** di evoluzione va in **Assessment**
             (``trend_evolutivo``, ``problemi_clinici``), **non** in ``storia_clinica``.
  S-EVOL-03  **Vietato** in S il linguaggio amministrativo dell'iter:
             «Riguardo alle condizioni che hanno motivato la prima visita…»,
             «continuano a far parte dell'iter di indagine», ecc.
  S-EVOL-04  La **continuità** dei filoni clinici si traccia in **A** (`problemi_clinici`,
             `stato_evolutivo`, `continuita_filone`), non con paragrafi-template in S.
  S-EVOL-05  Ogni frase in S deve **nominare un sintomo o un distretto**; vietati solo
             qualificatori temporali («al risveglio mattutino») o riferimenti generici.
  S-EVOL-06  Se un filono della prima visita **non è discusso**, non inventare testo in S:
             resta tracciato in A come stabile/non valutato; eventuale nota in storia.
  S-EVOL-07  Filone baseline **non citato esplicitamente** nel colloquio odierno → **assente da S**
             (non si assume persistenza); ``sintomi_invariati`` inferiti dal modello non bastano.
  S-EVOL-08  Il motivo della seduta precedente è **archiviato** in ``storia_clinica``
             (Motivi di consulto nel percorso), **non** re-incollato in ``descrizione_sintomi``.
  S-EVOL-09  Vedi **S-SEP-01** in ``core/soap_subjective_separation.py``: ``storia_clinica``
             non accetta contenuti dinamici di seduta (delta, persistenza post-trattamento, ecc.).
  S-EVOL-10  **Regole di composizione S evolutiva** (``core/sintomi_riferiti_evolutiva.py``):
             (a) tre blocchi in ordine: persistenza attiva → delta vs seduta N-1 → novità;
             (b) il delta si **raggruppa per distretto/filone clinico** (cervicale-notturno, ginocchio),
                 con un solo aggancio temporale per blocco — non cataloghi per distretto;
             (c) miglioramento sonno/decubito con baseline cervicale-notturna → disturbo cervicale
                 con aggravamento notturno, non «sonno» generico;
             (d) voce paziente su movimento → evoluzione, non reperto O;
             (e) vietato ``smooth_continuous_prose`` che accorcia termini anatomici ripetuti;
             (f) **A** invariato (trend, problemi clinici).
  S-EVOL-11  **Linguaggio professionale** in ``descrizione_sintomi``: voce paziente in registro
             clinico (es. «Riferisce persistenza di…», «Rispetto alla seduta precedente…»,
             «Riferisce insorgenza di…»); **vietate** etichette interne al motore («filo»,
             «compare coinvolgimento», «beneficio con il movimento»).
  S-EVOL-12  **Confronto seduta N-1:** un solo aggancio «Rispetto alla seduta precedente» nel
             blocco evolutivo; sintomo **già presente** in N-1 → persistenza se ancora riferito,
             **omit** se non più citato; **insorgenza** solo per sintomi realmente nuovi.
  S-EVOL-13  **Leggibilità:** filtrare frammenti ASR, piano terapeutico e re-incolla baseline non
             discussa oggi; riformulare persistenza in frasi cliniche comprensibili; massimo ~6
             voci in persistenza.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

# Frasi-template (validator / prompt legacy) — non sono voce paziente.
_RX_INIZIO_META_ITER = re.compile(
    r"(?i)\b("
    r"riguardo\s+alle\s+condizioni\s+che\s+hanno\s+motivato|"
    r"riguardo\s+all['\u2019]?emiplegia|"
    r"riguardo\s+al(?:la)?\s+\w+\s+che\s+ha\s+motivato|"
    r"le\s+condizioni\s+motivo\s+di\s+consultazione\s+originale|"
    r"paziente\s+con\s+storia\s+di\s+.{0,80}motivo\s+di\s+consultazione\s+originale"
    r")\b"
)
_RX_FRASE_META_ITER = re.compile(
    r"(?is)"
    r"riguardo\s+alle\s+condizioni\s+che\s+hanno\s+motivato[^.!?]*[.!?]?"
    r"|riguardo\s+all['\u2019]?\w+\s+che\s+ha(?:nno)?\s+motivato\s+la\s+prima\s+visita[^.!?]*[.!?]?"
    r"|(?:le\s+)?condizioni\s+motivo\s+di\s+consultazione\s+originale[^.!?]*[.!?]?"
    r"|paziente\s+con\s+storia\s+di[^.!?]{0,120}motivo\s+di\s+consultazione\s+originale[^.!?]*[.!?]?"
    r"|[^.!?]{0,220}continuano\s+a\s+far\s+parte\s+dell['\u2019]?iter\s+di\s+indagine[^.!?]*[.!?]?"
    r"|[^.!?]{0,220}non\s+(?:sono\s+state\s+)?discusse\s+in\s+dettaglio\s+nel\s+colloquio\s+corrente[^.!?]*[.!?]?"
)
_RX_META_ITER_PAROLA = re.compile(
    r"(?i)\b("
    r"iter\s+di\s+indagine|"
    r"motivato\s+la\s+prima\s+visita|"
    r"hanno\s+motivato\s+la\s+prima\s+visita|"
    r"motivo\s+di\s+consultazione\s+originale|"
    r"parte\s+dell['\u2019]?iter"
    r")\b"
)
_RX_LEADING_CONNETTORE = re.compile(r"(?i)^(?:riferisce\s+inoltre|inoltre)\s+[,;]?\s*")


_RX_BLOCCO_ITER_VISITA = re.compile(
    r"(?is)\s*"
    r"riguardo\s+alle\s+condizioni\s+che\s+hanno\s+motivato\s+(?:la\s+)?(?:prima\s+)?visita\s*"
    r"\([^)]{0,600}\)\s*,?\s*"
    r"queste\s+continuano\s+a\s+far\s+parte\s+dell['\u2019]?iter\s+di\s+indagine\s*\.?\s*"
)


def pulisci_sintomi_senza_aggancio(text: str) -> str:
    """Rimuove frame «prosecuzione quadro noto / compare oggi…» prima dell'archivio in storia."""
    from core.seduta_percorso_clinico import _RX_GIA_AGGANCIO_S

    raw = str(text or "").strip()
    if not raw:
        return ""
    t = rimuovi_meta_iter_da_sintomi(raw)
    if _RX_GIA_AGGANCIO_S.search(t):
        for chunk in re.split(r"(?<=[.!?])\s+", t):
            c = chunk.strip()
            if c and not _RX_GIA_AGGANCIO_S.search(c):
                return c
        t = _RX_GIA_AGGANCIO_S.sub("", t).strip()
    return re.sub(r"\s+", " ", t).strip()


def rimuovi_meta_iter_da_sintomi(text: str) -> str:
    """Rimuove blocchi amministrativi dall'iter in «Sintomi riferiti» (S-EVOL-03)."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    t = _RX_BLOCCO_ITER_VISITA.sub(" ", raw)
    m = _RX_INIZIO_META_ITER.search(t)
    if m:
        t = t[: m.start()].strip().rstrip(",;") + " " + t[m.end() :].strip()
    t = _RX_FRASE_META_ITER.sub(" ", t)
    kept: list[str] = []
    for chunk in re.split(r"(?<=[.!?])\s+|\n+", t):
        c = chunk.strip().lstrip("-•*").strip()
        if not c or len(c) < 8:
            continue
        if _RX_META_ITER_PAROLA.search(c):
            continue
        kept.append(c)
    if not kept and t.strip():
        # Prosa senza punti: conserva solo se non è meta puro
        c = t.strip()
        if c and not _RX_META_ITER_PAROLA.search(c):
            kept = [c]
    out = ". ".join(s if s.endswith((".", "!", "?")) else s + "." for s in kept)
    out = _RX_LEADING_CONNETTORE.sub("", out.strip())
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\.\s*\.", ".", out)
    return out.strip()


def normalizza_descrizione_sintomi_evolutiva(
    text: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Pulizia finale S per sedute evolutive: niente template iter, preferenza Step 1 se presente.
    """
    from core.soap_step1_invariants import scrub_descrizione_sintomi_field

    cleaned = rimuovi_meta_iter_da_sintomi(text)
    if isinstance(step1_parsed, dict) and step1_parsed.get("estratto_strutturato"):
        try:
            from core.narrazione_evolutiva_seduta import compila_descrizione_sintomi_coerente
            from core.step1_evolutivo import build_analisi_evolutiva_from_step1

            evo_block = build_analisi_evolutiva_from_step1(step1_parsed)
            compiled = compila_descrizione_sintomi_coerente(step1_parsed, evo_block)
            if compiled.strip():
                return rimuovi_meta_iter_da_sintomi(compiled)
        except Exception:
            try:
                from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

                compiled = compila_descrizione_sintomi_da_step1(step1_parsed)
                if compiled.strip():
                    return rimuovi_meta_iter_da_sintomi(compiled)
            except Exception:
                pass
    if not cleaned:
        return scrub_descrizione_sintomi_field(text, step1_parsed)
    return scrub_descrizione_sintomi_field(cleaned, step1_parsed)


_RX_TREND_SOLO_PRIMA_VISITA = re.compile(
    r"(?i)\b(?:prima\s+visita|percorso\s+clinico\s+da\s+avviare)\b"
)


def is_seduta_evolutiva_soap(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    if isinstance(soap, dict) and soap.get("_prima_visita_compose"):
        return False
    if isinstance(step1_parsed, dict):
        try:
            from core.prima_visita_pipeline import is_prima_visita_step1

            if is_prima_visita_step1(step1_parsed):
                return False
        except Exception:
            pass
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            if is_seduta_evolutiva(step1_parsed):
                return True
        except Exception:
            pass
    if not isinstance(soap, dict):
        return False
    if soap.get("analisi_evolutiva"):
        return True
    if soap.get("_seduta_evolutiva") or soap.get("_evolutiva"):
        return True
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    trend = str(ass.get("trend_evolutivo") or "").strip()
    if trend and not _RX_TREND_SOLO_PRIMA_VISITA.search(trend):
        return True
    if ass.get("analisi_evolutiva"):
        return True
    for p in ass.get("problemi_clinici") or []:
        if isinstance(p, dict) and str(p.get("continuita_filone") or "").strip():
            return True
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    sc = str(sub.get("storia_clinica") or "").lower()
    if "evoluzione rispetto seduta precedente" in sc:
        return True
    ds = str(sub.get("descrizione_sintomi") or "")
    if _RX_META_ITER_PAROLA.search(ds) or _RX_FRASE_META_ITER.search(ds):
        return True
    return False
