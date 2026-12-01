# -*- coding: utf-8 -*-
"""
Catalogo regole tipizzate per associazione/distribuzione codici OMS.

Stile ``soap_conformita_regole``: ogni regola ha ``code`` stabile, vietato/azione,
severità. Le famiglie lemma→pattern ammessi sono **corpus-general** (non stringhe
paziente): impediscono first-hit per solo distretto anatomico (es. capsulite piede
≠ Metatarsalgia; tendinopatia Achille ≠ ankle sprain; cervicalgia ≠ low back pain).

Applicazione:
  - ``valida_lemma_condizione_vs_codice`` → post-ricerca / ``valida_appropriatezza_clinica``
  - ``sanitizza_voce_per_regole_associazione`` → svuota codice mismatch (non tenere sbagliato)
  - ``P1_SOLO_SINTOMO_ATTUALE`` riusa i detector APR di ``codici_distribuzione_regole``
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# --- Codici regola (stabili, riusabili da gate / audit) ---
COND_CODICE_LEMMA_MISMATCH = "COND_CODICE_LEMMA_MISMATCH"
P1_SOLO_SINTOMO_ATTUALE = "P1_SOLO_SINTOMO_ATTUALE"
NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO = "NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO"

QUERY_LEMMA_PRIMARIA = "QUERY_LEMMA_PRIMARIA"

REGOLE_ASSOCIAZIONE: Tuple[Dict[str, Any], ...] = (
    {
        "code": QUERY_LEMMA_PRIMARIA,
        "ambito": "associazione_oms",
        "severita": "hard",
        "builtin": True,
        "titolo": "Query OMS = lemma clinico attestato (± sede/lato), non solo distretto",
        "vietato": (
            "Usare il distretto anatomico (piede, caviglia, rachide…) come query "
            "primaria o promuovere un first-hit generico del distretto quando il "
            "grezzo/inventario/condizione attesta un lemma (capsulite, lombalgia, …)."
        ),
        "azione": (
            "Query primaria = lemma attestato (IT→EN famiglia); sede/lato solo "
            "filtro secondario. Se nessun hit fedele → N/D, non Metatarsalgia «per piede»."
        ),
    },
    {
        "code": COND_CODICE_LEMMA_MISMATCH,
        "ambito": "associazione_oms",
        "severita": "hard",
        "builtin": True,
        "titolo": "Lemma clinico in condizione deve essere fedele al codice OMS",
        "vietato": (
            "Accettare un codice solo perché condivide il distretto anatomico "
            "(piede, caviglia, rachide…) se il lemma dominante della condizione "
            "(capsulite, tendinopatia, frattura, lombalgia, cervicalgia, …) "
            "non compare né appartiene a una famiglia ammessa nel titolo/descrizione."
        ),
        "azione": (
            "Rifiutare il candidato, svuotare il codice (N/D / defer), conservare "
            "la condizione clinica. Non tenere il first-hit sbagliato."
        ),
    },
    {
        "code": NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO,
        "ambito": "associazione_oms",
        "severita": "hard",
        "builtin": True,
        "titolo": "Diagnosi specifica non sostituibile con dolore generico del distretto",
        "vietato": (
            "Sovrascrivere capsulite / rizoartrosi / tendinopatia / … con codice di "
            "dolore generico dello stesso distretto (metatarsalgia, foot pain, "
            "hand pain, ankle sprain generico) senza match lemma esplicito."
        ),
        "azione": "Svuotare il codice; lasciare la diagnosi in condizione senza ICD spurio.",
    },
    {
        "code": P1_SOLO_SINTOMO_ATTUALE,
        "ambito": "distribuzione_p1",
        "severita": "hard",
        "builtin": True,
        "titolo": "P1 attuale = solo sintomi attuali fedeli (non eventi APR)",
        "vietato": (
            "In P1/sintomi_anamnesi/attuale una condizione che è solo evento APR "
            "(trauma/contusione/intervento/frattura pregressa)."
        ),
        "azione": (
            "Spostare in P2 (allinea distribuzione) o rifiutare/svuotare codice "
            "se resta etichettata come attuale sintomatica."
        ),
    },
)

# Stem lemma → query EN primaria (sede/lato si accodano come secondari, non sostituiscono).
_STEM_QUERY_EN: Dict[str, str] = {
    "capsulite": "capsulitis",
    "rizoartrosi": "rhizarthrosis",
    "tendinopatia": "tendinopathy",
    "frattura": "fracture",
    "lombalgia": "low back pain",
    "cervicalgia": "cervical spine pain",
    "gonalgia": "knee pain",
}

_SEDE_EN_SECONDARIA: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?i)\b(spalla|shoulder)\b"), "shoulder"),
    (re.compile(r"(?i)\b(pied\w*|alluce|metatars\w*|toe|hallux|mtp)\b"), "foot"),
    (re.compile(r"(?i)\b(achill\w*|tallone|heel)\b"), "achilles"),
    (re.compile(r"(?i)\b(cavigli\w*|ankle)\b"), "ankle"),
    (re.compile(r"(?i)\b(ginocchi\w*|knee)\b"), "knee"),
    (re.compile(r"(?i)\b(cervic\w*|collo|neck)\b"), "neck"),
    (re.compile(r"(?i)\b(lomb\w*|low\s+back|sacr\w*)\b"), "low back"),
)


# Famiglie stem clinico → pattern ammessi / vietati nel blob codice (titolo+code).
# Ordine: più specifici prima (match dominante).
_FAMIGLIE_LEMMA: Tuple[Dict[str, Any], ...] = (
    {
        "stem": "capsulite",
        "specific_diag": True,
        "cond_rx": re.compile(r"(?i)\bcapsulit"),
        "code_ok_rx": (
            re.compile(r"(?i)\bcapsulit"),
            re.compile(r"(?i)\badhesive\s+capsul"),
        ),
        "code_near_pain_rx": (
            re.compile(r"(?i)\bmetatarsalgia\b"),
            re.compile(r"(?i)\bfoot\s+pain\b"),
            re.compile(r"(?i)\bpain\s+in\s+(?:the\s+)?foot\b"),
            re.compile(r"(?i)\bhallux\s+(?:valgus|rigidus)\b"),
        ),
    },
    {
        "stem": "rizoartrosi",
        "specific_diag": True,
        "cond_rx": re.compile(r"(?i)\b(rizoartros|rhizarthros)"),
        "code_ok_rx": (
            re.compile(r"(?i)\brhizarthros"),
            re.compile(r"(?i)\bcarpometacarpal"),
            re.compile(r"(?i)\bosteoarthr\w*.{0,40}\b(thumb|hand)\b"),
            re.compile(r"(?i)\b(thumb|hand).{0,40}\bosteoarthr"),
        ),
        "code_near_pain_rx": (
            re.compile(r"(?i)\bhand\s+pain\b"),
            re.compile(r"(?i)\bwrist\s+pain\b"),
            re.compile(r"(?i)\bpain\s+in\s+(?:the\s+)?hand\b"),
        ),
    },
    {
        "stem": "tendinopatia",
        "specific_diag": True,
        "cond_rx": re.compile(r"(?i)\b(tendinopat|tendinit|tendinos|tenosinovit)"),
        "code_ok_rx": (
            re.compile(r"(?i)\btendin"),
            re.compile(r"(?i)\bachill"),
            re.compile(r"(?i)\btenosynov"),
        ),
        "code_near_pain_rx": (
            re.compile(r"(?i)\b(sprain|strain)\b"),
            re.compile(r"(?i)\bankle\s+sprain\b"),
            re.compile(r"(?i)\bstrain\s+or\s+sprain\b"),
            re.compile(r"(?i)\bdislocation\s+or\s+strain"),
        ),
    },
    {
        "stem": "frattura",
        "specific_diag": True,
        "cond_rx": re.compile(r"(?i)\b(frattur\w*|fracture)"),
        "code_ok_rx": (re.compile(r"(?i)\bfracture"),),
        "code_near_pain_rx": (
            re.compile(r"(?i)\b(sprain|contusion)\b"),
        ),
    },
    {
        "stem": "lombalgia",
        "specific_diag": False,
        "cond_rx": re.compile(
            r"(?i)\b(lombalg\w*|lumbago|low\s+back\s+pain|mal\s+di\s+schiena\s+(?:bass|lomb))"
        ),
        "code_ok_rx": (
            re.compile(r"(?i)\blow\s+back"),
            re.compile(r"(?i)\blumbago"),
            re.compile(r"(?i)\bME84\.2"),
        ),
        "code_forbid_rx": (
            re.compile(r"(?i)\bcervical\s+spine\s+pain"),
            re.compile(r"(?i)\bneck\s+pain"),
            re.compile(r"(?i)\bME84\.0\b"),
        ),
        "code_near_pain_rx": (),
    },
    {
        "stem": "cervicalgia",
        "specific_diag": False,
        "cond_rx": re.compile(
            r"(?i)\b(cervicalg\w*|cervical\s+spine\s+pain|neck\s+pain|"
            r"dolore\s+(?:al\s+|del\s+)?collo|mal\s+di\s+collo)"
        ),
        "code_ok_rx": (
            re.compile(r"(?i)\bcervical"),
            re.compile(r"(?i)\bneck\s+pain"),
            re.compile(r"(?i)\bME84\.0"),
        ),
        "code_forbid_rx": (
            re.compile(r"(?i)\blow\s+back"),
            re.compile(r"(?i)\blumbago"),
            re.compile(r"(?i)\bME84\.2\b"),
        ),
        "code_near_pain_rx": (),
    },
    {
        "stem": "gonalgia",
        "specific_diag": False,
        "cond_rx": re.compile(r"(?i)\b(gonalg\w*|knee\s+pain|dolore\s+(?:al\s+)?ginocchio)"),
        "code_ok_rx": (
            re.compile(r"(?i)\bknee"),
            re.compile(r"(?i)\bgonalg"),
            re.compile(r"(?i)\bME82"),
        ),
        "code_forbid_rx": (
            re.compile(r"(?i)\blow\s+back"),
            re.compile(r"(?i)\bhip\s+pain"),
            re.compile(r"(?i)\bankle\s+pain"),
        ),
        "code_near_pain_rx": (),
    },
)


def query_oms_da_lemma_attestato(
    testo: str,
    *,
    sede: str = "",
    lateralita: str = "",
) -> str:
    """
    Query OMS primaria dal lemma clinico attestato (± sede/lato secondari).

    Riusa lo stesso catalogo famiglie della validazione. Vuoto se nessun lemma tipizzato.
    L'hint inventario grezzo (browser) oggi non entra in griglia: la ``condizione`` /
    motivazione fedele all'ASR deve portare lo stesso lemma.
    """
    blob = _norm_blob(testo, sede, lateralita)
    fam = lemma_dominante_da_testo(blob)
    if not fam:
        return ""
    base = _STEM_QUERY_EN.get(str(fam.get("stem") or ""), "")
    if not base:
        return ""
    # Capsulite: senza sede → query ambigua (MMS → spalla); meglio nessuna query.
    if fam["stem"] == "capsulite":
        if re.search(r"(?i)\b(spalla|shoulder)\b", blob):
            return "adhesive capsulitis"
        if not re.search(r"(?i)\b(pied\w*|alluce|mtp|metatars\w*|toe|hallux|dito)\b", blob):
            return ""
    parts = [base]
    for rx, en_site in _SEDE_EN_SECONDARIA:
        if rx.search(blob) and en_site not in base:
            # Non sostituire lemma con solo distretto; accoda sede se informativa.
            if fam["stem"] in ("lombalgia", "cervicalgia", "gonalgia"):
                break
            parts.append(en_site)
            break
    if re.search(r"(?i)\b(destr\w*|right|dx)\b", blob):
        parts.append("right")
    elif re.search(r"(?i)\b(sinistr\w*|left|sx)\b", blob):
        parts.append("left")
    return " ".join(parts)[:140]


def etichetta_breve_da_lemma(testo: str) -> str:
    """Titolo condizione corto dal lemma attestato (evita label distretto generica)."""
    fam = lemma_dominante_da_testo(testo)
    if not fam:
        return ""
    stem = str(fam.get("stem") or "")
    labels = {
        "capsulite": "Capsulite",
        "rizoartrosi": "Rizoartrosi",
        "tendinopatia": "Tendinopatia",
        "frattura": "Frattura",
        "lombalgia": "Lombalgia",
        "cervicalgia": "Cervicalgia",
        "gonalgia": "Gonalgia",
    }
    head = labels.get(stem, stem.capitalize())
    t = _norm_blob(testo)
    sede = ""
    if stem == "capsulite" and re.search(r"(?i)\b(pied|alluce|mtp|dito)\b", t):
        sede = "1° dito piede"
    elif stem == "capsulite" and re.search(r"(?i)\bspalla\b", t):
        sede = "spalla"
    elif stem == "tendinopatia" and re.search(r"(?i)\bachill|tallone\b", t):
        sede = "Achille"
    lato = ""
    if re.search(r"(?i)\b(destr\w*|dx)\b", t):
        lato = "destro" if sede and not sede.endswith("a") else "destra"
        if sede in ("1° dito piede", "Achille"):
            lato = "destro"
    elif re.search(r"(?i)\b(sinistr\w*|sx)\b", t):
        lato = "sinistro" if sede in ("1° dito piede", "Achille") else "sinistra"
    bits = [head]
    if sede:
        bits.append(sede)
    if lato:
        bits.append(lato)
    return " ".join(bits)[:72]


def regola_associazione_per_code(code: str) -> Optional[Dict[str, Any]]:
    c = (code or "").strip()
    for r in REGOLE_ASSOCIAZIONE:
        if r["code"] == c:
            return dict(r)
    return None


def codici_regole_associazione_builtin() -> List[str]:
    return [str(r["code"]) for r in REGOLE_ASSOCIAZIONE if r.get("builtin")]


def _norm_blob(*parts: Any) -> str:
    return re.sub(r"\s+", " ", " ".join(str(p or "") for p in parts).strip().lower())


def _ha_match(rx_list: Tuple[re.Pattern, ...], text: str) -> bool:
    return any(rx.search(text) for rx in rx_list if rx)


def lemma_dominante_da_testo(testo: str) -> Optional[Dict[str, Any]]:
    """Prima famiglia lemma che matcha (ordine = specificità catalogo)."""
    t = _norm_blob(testo)
    if not t:
        return None
    for fam in _FAMIGLIE_LEMMA:
        if fam["cond_rx"].search(t):
            return fam
    return None


_SEDE_CONFLITTO: Tuple[Tuple[str, re.Pattern, re.Pattern], ...] = (
    (
        "piede_vs_spalla",
        re.compile(r"(?i)\b(pied\w*|alluce|mtp|metatars\w*|toe|hallux|falang\w*)\b"),
        re.compile(r"(?i)\b(shoulder|spalla|gleno)\b"),
    ),
    (
        "spalla_vs_piede",
        re.compile(r"(?i)\b(spalla|shoulder|gleno)\b"),
        re.compile(r"(?i)\b(foot|metatars\w*|toe|hallux)\b"),
    ),
    (
        "achille_vs_ankle_sprain",
        re.compile(r"(?i)\b(achill\w*|tallone)\b"),
        re.compile(r"(?i)\b(sprain\s+of\s+ankle|ankle\s+sprain)\b"),
    ),
)


def _sede_lemma_in_conflitto(cond: str, code: str) -> bool:
    for _name, rx_cond, rx_code in _SEDE_CONFLITTO:
        if rx_cond.search(cond) and rx_code.search(code):
            return True
    return False


def valida_lemma_condizione_vs_codice(
    condizione_blob: str,
    codice_blob: str,
) -> Tuple[bool, str]:
    """
    True se il codice è fedele al lemma clinico dominante (o assente).

    Motivi rifiuto: ``COND_CODICE_LEMMA_MISMATCH`` | ``NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO``.
    """
    cond = _norm_blob(condizione_blob)
    code = _norm_blob(codice_blob)
    if not cond or not code:
        return True, "ok"

    fam = lemma_dominante_da_testo(cond)
    if not fam:
        return True, "ok"

    # Stesso lemma ma sede incompatibile (capsulite piede ≠ adhesive capsulitis shoulder)
    if _sede_lemma_in_conflitto(cond, code):
        return False, COND_CODICE_LEMMA_MISMATCH

    if _ha_match(tuple(fam.get("code_ok_rx") or ()), code):
        return True, "ok"

    near = tuple(fam.get("code_near_pain_rx") or ())
    if fam.get("specific_diag") and near and _ha_match(near, code):
        return False, NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO

    forbid = tuple(fam.get("code_forbid_rx") or ())
    if forbid and _ha_match(forbid, code):
        return False, COND_CODICE_LEMMA_MISMATCH

    # Diagnosi specifica: qualsiasi codice senza famiglia ammessa = mismatch
    if fam.get("specific_diag"):
        # Evita falsi positivi su blob solo numerici vuoti / N/D
        if re.search(r"(?i)\b(n/?d|n/?a|—|-)\b", code) and len(code) < 8:
            return True, "ok"
        return False, COND_CODICE_LEMMA_MISMATCH

    # Sintomo famiglia (lombalgia/cervicalgia): mismatch se un'altra famiglia anatomica
    # tipizzata è presente nel codice senza ok-match (già coperto da forbid).
    # Se il codice sembra un titolo clinico ma non è nella famiglia → mismatch.
    if re.search(
        r"(?i)\b(pain|sprain|fracture|disorder|syndrome|osteoarthr|tendin|capsulit)\b",
        code,
    ):
        return False, COND_CODICE_LEMMA_MISMATCH

    return True, "ok"


def voce_p1_solo_evento_apr(row: dict) -> bool:
    """True se riga P1/attuale contiene solo contenuto APR (da spostare/svuotare)."""
    if not isinstance(row, dict):
        return False
    try:
        from core.codici_distribuzione_regole import _voce_apr_pregresso_in_p1

        return bool(_voce_apr_pregresso_in_p1(row))
    except Exception:
        return False


def valida_p1_solo_sintomo_attuale(row: dict) -> Tuple[bool, str]:
    if voce_p1_solo_evento_apr(row):
        return False, P1_SOLO_SINTOMO_ATTUALE
    return True, "ok"


def blob_condizione_per_lemma(row: dict, elemento: Optional[dict] = None) -> str:
    parts: List[str] = []
    if isinstance(elemento, dict):
        parts.extend(
            [
                str(elemento.get("testo_originale") or ""),
                str(elemento.get("concetto_normalizzato") or ""),
            ]
        )
    if isinstance(row, dict):
        for k in (
            "testo_originale",
            "condizione",
            "motivazione",
            "citazione_colloquio",
            "evidenza_testuale",
            "concetto_normalizzato",
        ):
            parts.append(str(row.get(k) or ""))
    return _norm_blob(*parts)


def blob_codice_candidato(candidato: dict) -> str:
    if not isinstance(candidato, dict):
        return ""
    return _norm_blob(
        *(
            candidato.get(k)
            for k in (
                "codice",
                "theCode",
                "code",
                "codice_icd11",
                "title",
                "descrizione",
                "descrizione_codice",
                "label",
            )
        )
    )


def blob_codice_voce(row: dict) -> str:
    if not isinstance(row, dict):
        return ""
    return _norm_blob(
        *(
            row.get(k)
            for k in (
                "codice",
                "codice_icd11",
                "descrizione_codice",
                "descrizione",
                "termine_who_operatore",
            )
        )
    )


def valuta_regole_associazione(
    row: dict,
    candidato: Optional[dict] = None,
    *,
    elemento: Optional[dict] = None,
) -> Tuple[bool, str]:
    """
    Valuta tutte le regole associazione su voce ± candidato.

    Ritorna ``(False, CODE)`` al primo hard fail.
    """
    ok_p1, why_p1 = valida_p1_solo_sintomo_attuale(row if isinstance(row, dict) else {})
    if not ok_p1:
        # Solo se c'è già un codice / candidato da invalidare, o riga esplicitamente P1
        code_blob = blob_codice_candidato(candidato) if candidato else blob_codice_voce(row)
        if code_blob or (isinstance(row, dict) and row.get("tipo") == "attuale"):
            return False, why_p1

    cond_blob = blob_condizione_per_lemma(row if isinstance(row, dict) else {}, elemento)
    code_blob = blob_codice_candidato(candidato) if candidato else blob_codice_voce(row)
    return valida_lemma_condizione_vs_codice(cond_blob, code_blob)


def _svuota_codice_voce(out: dict, motivo: str) -> dict:
    for k in ("codice", "codice_icd11"):
        val = str(out.get(k) or "").strip()
        if val and val.upper() not in ("N/D", "N/A", "—", "-"):
            out.pop(k, None)
    desc = str(out.get("descrizione_codice") or "").strip()
    cond = str(out.get("condizione") or "").strip()
    # Titolo WHO spurio: rimuovi anche se condizione==descrizione (es. entrambe
    # «Metatarsalgia» mentre S attesta capsulite → riallinea poi svuota).
    drop_desc = False
    if desc:
        if desc.lower() == cond.lower() and motivo in (
            NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO,
            COND_CODICE_LEMMA_MISMATCH,
        ):
            drop_desc = True
        elif desc.lower() != cond.lower():
            ok, _ = valida_lemma_condizione_vs_codice(
                blob_condizione_per_lemma(out),
                _norm_blob(desc, out.get("descrizione")),
            )
            drop_desc = not ok
    if drop_desc:
        out.pop("descrizione_codice", None)
        if str(out.get("descrizione") or "").strip() == desc:
            out.pop("descrizione", None)
        out.pop("termine_who_operatore", None)
    out["oms_esito"] = out.get("oms_esito") or "nessuna_corrispondenza_adeguata"
    out["oms_motivo"] = motivo
    out["stato_pipeline"] = "nessuna_corrispondenza_adeguata"
    out["verificato_who"] = False
    out.pop("verificato_lookup_locale", None)
    out["pipeline_nota"] = (
        f"Regola associazione `{motivo}`: codice svuotato, condizione clinica conservata."
    )
    out["associazione_regola"] = motivo
    return out


def sanitizza_voce_per_regole_associazione(row: dict) -> dict:
    """Post-associazione: se mismatch → svuota codice, non tenere quello sbagliato."""
    if not isinstance(row, dict):
        return row
    out = dict(row)
    ok, why = valuta_regole_associazione(out)
    if ok:
        return out
    # P1 APR: non svuotare qui se la distribuzione sposta in P2 — solo se ha codice spurio
    if why == P1_SOLO_SINTOMO_ATTUALE:
        if not blob_codice_voce(out):
            out["associazione_regola"] = why
            return out
    return _svuota_codice_voce(out, why)


def blocco_prompt_regole_associazione() -> str:
    """Testo opzionale per prompt Gemini §2g (vincoli verificabili a runtime)."""
    lines = [
        "**Regole associazione codici OMS (motore — non violare):**",
    ]
    for r in REGOLE_ASSOCIAZIONE:
        lines.append(
            f"- `{r['code']}` {r['titolo']}. **Vietato:** {r['vietato']} "
            f"**Invece:** {r['azione']}"
        )
    return "\n".join(lines)
