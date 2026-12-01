# -*- coding: utf-8 -*-
"""
Carry-forward ICD/ICF tra sedute: partizione S vs O, prompt anchor, merge post-AI.

Usato dall'analisi evolutiva quando ANETOMY_ICD_ANCHOR_EVOLUTIVO=1 (default in config).
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.codici_ambito_clinico import (
    AMBITO_COSTANTE,
    AMBITO_DINAMICO,
    AMBITO_VALUTAZIONE_O,
    classifica_ambito_codice_soap,
)
from core.codici_ambito_clinico import _parse_codici_icd as _parse_codici_list
from core.codici_ambito_clinico import _problemi_from_soap_analisi as _problemi_soap

# Fonti tipiche — allineate a gemini_service / codici_soap_sezioni
_FONTI_S = frozenset({"sintomi_anamnesi", "icf_paziente"})
_FONTI_O = frozenset({"icf_terapista", "funzionamento_o_a"})


def stem_codice(c: dict) -> str:
    if not isinstance(c, dict):
        return ""
    x = (
        c.get("codice_icd11")
        or c.get("codice_icf")
        or c.get("codice_osics")
        or c.get("codice")
        or ""
    )
    return str(x).strip().upper().replace(" ", "")


def _stem_chiavi_match(st: str) -> Set[str]:
    """Chiavi stem per match Gemini↔precedente (ME84.2 ≈ ME84.2Z)."""
    s = str(st or "").strip().upper().replace(" ", "")
    if not s or s in ("N/A", "N/D", "—", "-"):
        return set()
    keys = {s, s.split("&")[0]}
    leaf = s.split("&")[0]
    # Variante Z WHO a foglia (ME84.2 ↔ ME84.2Z)
    if leaf.endswith("Z") and "." in leaf:
        keys.add(leaf[:-1])
    elif re.match(r"^[A-Z0-9]+\.\d+$", leaf):
        keys.add(leaf + "Z")
    return {k for k in keys if k}


def _norm_fonte(fc: Any) -> str:
    return str(fc or "").strip().lower()


def partiziona_codici_s_o(codici: Any) -> Dict[str, List[dict]]:
    """Divide le righe in bucket S, O, altro (fonte non classificata)."""
    out: Dict[str, List[dict]] = {"S": [], "O": [], "altro": []}
    lst = _parse_codici_list(codici)
    for c in lst:
        fc = _norm_fonte(c.get("fonte_codifica"))
        if fc in _FONTI_S:
            out["S"].append(c)
        elif fc in _FONTI_O:
            out["O"].append(c)
        else:
            out["altro"].append(c)
    return out


def _problemi_by_n(soap: Any) -> Dict[Any, dict]:
    pc = _problemi_soap(soap)
    return {
        p.get("problema_n"): p
        for p in pc
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def _compact_codice_per_prompt(c: dict) -> dict:
    """Solo campi utili al modello (riduce token)."""
    keys = (
        "codice_icd11",
        "codice_icf",
        "codice_osics",
        "codice",
        "tipo",
        "condizione",
        "descrizione_codice",
        "vas_condizione",
        "fonte_codifica",
        "problema_n",
        "motivazione",
        "stato_temporale",
    )
    return {k: c.get(k) for k in keys if c.get(k) not in (None, "", [])}


def serializza_anchor_per_prompt(
    analisi_precedente: Optional[dict],
    *,
    anchor_stesso_colloquio: bool = False,
) -> str:
    """
    Testo da inserire nel prompt evolutivo/intelligente: codici suddivisi S / O / baseline cronica.
    Se anchor_stesso_colloquio, intestazioni riferite alla rianalisi della stessa seduta.
    """
    if not analisi_precedente or not isinstance(analisi_precedente, dict):
        return ""

    codici_raw = analisi_precedente.get("codici_icd") or []
    codici = _parse_codici_list(codici_raw)
    if not codici:
        return ""

    soap_prev = analisi_precedente.get("analisi_soap") or analisi_precedente.get(
        "soap_analysis"
    )
    problemi_by_n = _problemi_by_n(soap_prev)
    part = partiziona_codici_s_o(codici)

    baseline_rows: List[dict] = []
    s_altro_compact: List[dict] = []
    for c in part["S"] + part["altro"]:
        if not isinstance(c, dict):
            continue
        amb = classifica_ambito_codice_soap(c, problemi_by_n)
        comp = _compact_codice_per_prompt(c)
        if amb == AMBITO_COSTANTE:
            baseline_rows.append(comp)
        s_altro_compact.append(comp)

    o_compact: List[dict] = []
    for c in part["O"]:
        if not isinstance(c, dict):
            continue
        comp = _compact_codice_per_prompt(c)
        o_compact.append(comp)
        if classifica_ambito_codice_soap(c, problemi_by_n) == AMBITO_COSTANTE:
            baseline_rows.append(comp)

    if anchor_stesso_colloquio:
        titolo_anchor = "**CODICI ICD/ICF GIÀ SALVATI PER QUESTA STESSA SEDUTA (base per la rianalisi)**"
        regole = [
            "**REGOLE DI CONTINUITÀ (rianalisi stesso colloquio — obbligatorie):**",
            "- Il transcript **non** è cambiato: tratta questa lista come **referto già accettato**; **mantieni** righe S/O e codici **salvo** correzione esplicitamente richiesta dal testo.",
            "- **Non** omettere sintomi in **S**, note d’esame in **O**, sintesi in **A** né voci `icf_terapista` / `funzionamento_o_a` per «semplificare» l’output.",
            "- **Baseline cronica**: resta in lista finché non compare **conferma esplicita** di risoluzione nel transcript.",
            "- Stesso filone clinico: **aggiorna** la riga esistente (stesso `problema_n` / stem), non duplicare.",
            "- **Stesso distretto / lateralità:** evoluzione sintomatologica sullo stesso filone → **`evoluto_stesso_filone`**, non nuovo motivo.",
            "",
        ]
    else:
        titolo_anchor = "**CODICI ICD/ICF REGISTRATI (ULTIMA ANALISI SALVATA — NON COLLOQUIO CORRENTE)**"
        regole = [
            "**REGOLE DI CONTINUITÀ (obbligatorie):**",
            "- Parti da questa lista come **stato registrato**; riporta **tutti** i codici ancora clinicamente rilevanti.",
            "- **Niente doppioni:** se una condizione è ancora in **S** o **O**, **aggiorna la riga esistente** (stesso stem / `problema_n`), **non** crearne una seconda.",
            "- **Solo VAS** può cambiare su una voce già presente (intensità); codice, condizione, fonte e descrizione restano quelli registrati salvo correzione esplicita dell’operatore.",
            "- **P1 / P3**: trasferiti di default alla seduta successiva finché il terapista "
            "non li chiude in griglia («✅ Sintomo risolto» o Elimina). Assenza da S ≠ chiusura.",
            "- **Baseline cronica (P2)**: resta in lista finché non compare **conferma esplicita** di risoluzione nel transcript.",
            "- Se il colloquio introduce solo dettagli sullo stesso filone (es. braccio → gomito), **aggiorna** la riga esistente, non duplicare il filone.",
            "- **Stesso distretto + stessa lateralità:** evoluzione sintomatologica sullo stesso filone → **`evoluto_stesso_filone`**, **non** nuovo motivo di consulto.",
            "- Aggiungi **nuovi** codici solo per **nuove** condizioni documentate nel transcript (stem assente dall’elenco sopra).",
            "",
        ]

    lines = [
        "**═══════════════════════════════════════════════════════════════════════════════════**",
        titolo_anchor,
        "**Suddivisione: Sezione S (voce paziente / anamnesi) vs Sezione O (esame / terapista)**",
        "**═══════════════════════════════════════════════════════════════════════════════════**",
        "",
        "### Sezione S — fonti `sintomi_anamnesi`, `icf_paziente` (include anche voci `altro` finché non sono O)",
        "```json",
        json.dumps(s_altro_compact, ensure_ascii=False, indent=2)[:12000],
        "```",
        "",
        "### Sezione O — fonti `icf_terapista`, `funzionamento_o_a`",
        "```json",
        json.dumps(o_compact, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "### Baseline cronica (problemi `pregresso` collegati — persistenza tra sedute)",
        "```json",
        json.dumps(baseline_rows, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        *regole,
    ]
    return "\n".join(lines)


# Risoluzione esplicita (non «passato/passata» nudi: troppo comuni nel parlato).
# «miglioramento» isolato NON basta (falsi positivi); serve chiusura forte o negazione.
_PAROLE_RISOLUZIONE = re.compile(
    r"\b("
    r"guarito|guarita|guarigione|"
    r"risolt[oa]|risolti|risolte|"
    r"non\s+più\s+(?:c'?è|ce|fa\s+male|presente|dolor|fastid)|"
    r"non\s+piu\s+(?:c'?è|ce|fa\s+male|presente|dolor|fastid)|"
    r"non\s+(?:mi|gli|le|ci)?\s*d[aà]\s+pi[uù]\s+(?:fastidio|noia|dolore)|"
    r"non\s+(?:mi|gli|le)?\s*fa\s+pi[uù]\s+male|"
    r"non\s+gli\s+d[aà]\s+pi[uù]\s+fastidio|"
    r"nessun\s+dolore|nessun\s+fastidio|"
    r"più\s+mi\s+fa\s+male|piu\s+mi\s+fa\s+male|"
    r"scomparso|scomparsa|quasi\s+scompars\w*|"
    r"dolore\s+(?:è\s+)?passato|dolore\s+(?:è\s+)?passata|"
    r"è\s+passato\s+(?:del\s+tutto|completamente)|"
    r"non\s+c'è\s+più|non\s+cè\s+più|sparita|sparito|"
    r"sintomo\s+risolto|risoluzione\s+completa|"
    r"ora\s+assente|adesso\s+assente|attualmente\s+assente"
    r")\b",
    re.IGNORECASE,
)

# Finestra di prossimità risoluzione ↔ token condizione (char).
_RISOLUZIONE_FINESTRA = 100


def _token_condizione_per_risoluzione(condizione: str) -> List[str]:
    """Token anatomici/clinici della condizione (+ alias IT) per match chiusura."""
    cond = str(condizione or "").strip().lower()
    if len(cond) < 4:
        return []
    toks = [w for w in re.findall(r"[\wàèéìòù]+", cond) if len(w) >= 4]
    toks = [
        w
        for w in toks
        if w
        not in (
            "pain",
            "unspecified",
            "disorder",
            "other",
            "with",
            "left",
            "right",
            "spine",
        )
    ]
    if not toks:
        return []
    extra: List[str] = []
    blob = " ".join(toks)
    if "cervical" in blob or "neck" in blob:
        extra.extend(["cervical", "cervicale", "cervicalgia", "collo"])
    if "lumbar" in blob or "lumbago" in blob or "back" in blob:
        extra.extend(["lombare", "lombalgia", "schiena", "dorso"])
    if "brux" in blob:
        extra.extend(["bruxismo", "masticaz", "digrign"])
    if "heel" in blob or "achille" in blob or "tallone" in blob:
        extra.extend(["tallone", "achille", "heel", "calcagno"])
    if "foot" in blob or "piede" in blob or "plantare" in blob:
        extra.extend(["piede", "foot", "plantare"])
    if "knee" in blob or "ginocchi" in blob or "gonalg" in blob:
        extra.extend(["ginocchio", "ginocchi", "gonalgia", "knee"])
    if "shoulder" in blob or "spalla" in blob:
        extra.extend(["spalla", "shoulder"])
    return list(dict.fromkeys(toks + extra))


def testo_suggerisce_risoluzione_condizione(testo_colloquio: str, condizione: str) -> bool:
    """
    Euristica: parola di **risoluzione** nella stessa clausola di un token della condizione.

    Match per clausola (``.`` ``;`` ``!`` ``?`` newline), non finestra ampia: evita di
    chiudere «lombare» perché in una frase precedente si è risolto il tallone.

    Non basta «passato»/«miglioramento» isolati nel transcript.
    """
    if not testo_colloquio or not str(testo_colloquio).strip():
        return False
    t = str(testo_colloquio)
    cond = str(condizione or "").strip().lower()
    if len(cond) < 4:
        return bool(
            re.search(
                r"(?i)\b(?:guarit[oa]|guarigione|risolt[oaie]|scompars[oa]|sintomo\s+risolto)\b",
                t,
            )
        )
    toks = _token_condizione_per_risoluzione(cond)
    if not toks:
        return False

    # Clausole: evita spill-over tra sedi diverse nella stessa finestra ±100 char
    clausole = [
        c.strip()
        for c in re.split(r"[.;!?\n]+", t)
        if c and str(c).strip()
    ]
    if not clausole:
        clausole = [t]

    for clause in clausole:
        if not _PAROLE_RISOLUZIONE.search(clause):
            continue
        cl = clause.lower()
        for w in toks[:10]:
            if w in cl:
                return True
    # Fallback: stessa finestra stretta (40 char) se testo senza punteggiatura
    if len(clausole) <= 1 and len(t) > 80:
        t_low = t.lower()
        for m in _PAROLE_RISOLUZIONE.finditer(t):
            start = max(0, m.start() - 40)
            end = min(len(t_low), m.end() + 40)
            window = t_low[start:end]
            for w in toks[:8]:
                if w in window:
                    return True
    return False


def _voce_marcata_sintomo_risolto(prev: dict) -> bool:
    if not isinstance(prev, dict):
        return False
    try:
        from core.codici_overlap_controller import voce_e_sintomo_risolto

        if voce_e_sintomo_risolto(prev):
            return True
    except Exception:
        pass
    if str(prev.get("stato_clinico_voce") or "").strip().lower() == "risolto":
        return True
    return str(prev.get("ruolo_percorso") or "").strip().lower() in (
        "sintomo_risolto",
        "ex_motivo_archivio",
    )


def voce_chiusa_esplicitamente_da_terapista(codice: Any) -> bool:
    """True se il terapista ha chiuso la voce in griglia (non euristica transcript).

    Conta come **chiuso**:
    - percorso «✅ Sintomo risolto» / ``stato_clinico_voce=risolto`` / ``ex_motivo_archivio``
    - eliminazione operatore (la riga non è più in N-1 → niente da trasferire;
      la blacklist blocca solo *nuove* proposte, non i confermati ripresi)

    Non conta da sola: assenza da S, «miglioramento» isolato, «passato» nudo.
    La chiusura automatica evidence-gated è in ``applica_chiusura_codici_da_evidenza_seduta``.
    """
    if not isinstance(codice, dict):
        return False
    return _voce_marcata_sintomo_risolto(codice)


def _blob_evidenza_chiusura_seduta(soap_corrente: Any, testo_colloquio: str = "") -> str:
    """Grezzo + S (descrizione) + elenco «risolti» in categorizzazione — corpus-general."""
    parts: List[str] = []
    if testo_colloquio and str(testo_colloquio).strip():
        parts.append(str(testo_colloquio))
    if isinstance(soap_corrente, dict):
        sub = soap_corrente.get("subjective")
        if isinstance(sub, dict):
            for k in ("descrizione_sintomi", "fattori_allevianti", "storia_clinica"):
                v = sub.get(k)
                if v:
                    parts.append(str(v))
        ass = soap_corrente.get("assessment")
        if isinstance(ass, dict):
            cat = ass.get("categorizzazione_sintomi")
            if isinstance(cat, dict):
                for r in cat.get("risolti") or []:
                    if r:
                        parts.append(str(r))
            for p in ass.get("problemi_clinici") or []:
                if not isinstance(p, dict):
                    continue
                if str(p.get("stato_evolutivo") or "").strip().lower() == "risolto":
                    parts.append(str(p.get("descrizione") or p.get("problema") or ""))
    return "\n".join(parts)


def marca_codice_chiuso_da_evidenza(
    codice: dict,
    *,
    fonte: str = "evidenza_seduta",
) -> dict:
    """Marca una voce P1 come sintomo risolto (storia), senza cancellarla."""
    from core.percorso_clinico_profilo import RUOLO_SINTOMO_RISOLTO

    out = copy.deepcopy(codice) if isinstance(codice, dict) else {}
    out["stato_clinico_voce"] = "risolto"
    out["ruolo_percorso"] = RUOLO_SINTOMO_RISOLTO
    # Non impostare ruolo_percorso_operatore: chiusura automatica ≠ click terapista
    out["evoluzione"] = "chiusura_evidenza_seduta"
    out["chiusura_fonte"] = fonte
    nota = (
        " [Chiusura: evidenza di risoluzione in S/grezzo per questa seduta "
        "(resta in griglia come storia; riaprire se ripresente).]"
    )
    out["pipeline_nota"] = ((out.get("pipeline_nota") or "").strip() + nota).strip()
    return out


def applica_chiusura_codici_da_evidenza_seduta(
    codici: List[Any],
    soap_corrente: Any = None,
    testo_colloquio: str = "",
) -> List[dict]:
    """
    Chiude (``stato_clinico_voce=risolto``) le voci **P1 attuali** con evidenza
    di risoluzione nel grezzo/S della seduta corrente.

    - Corpus-general, evidence-gated (finestra risoluzione ↔ anatomia).
    - Non chiude su solo «miglioramento» / assenza da S.
    - Non tocca P2 baseline né P3 esame.
    - Se il terapista ha fissato un ruolo attivo in griglia, non sovrascrive.
    - Le voci chiuse restano in elenco (storia / SCC le esclude dal carico attivo).
    """
    blob = _blob_evidenza_chiusura_seduta(soap_corrente, testo_colloquio)
    if not blob.strip():
        return [c for c in (codici or []) if isinstance(c, dict)]

    problemi_by_n = _problemi_by_n(soap_corrente) if isinstance(soap_corrente, dict) else {}
    out: List[dict] = []
    for raw in codici or []:
        if not isinstance(raw, dict):
            continue
        c = raw
        if _voce_marcata_sintomo_risolto(c):
            out.append(c)
            continue
        # Terapista ha fissato ruolo attivo → non chiudere in automatico
        if c.get("ruolo_percorso_operatore") and not _voce_marcata_sintomo_risolto(c):
            ruolo = str(c.get("ruolo_percorso") or "").strip().lower()
            if ruolo and ruolo not in ("sintomo_risolto", "ex_motivo_archivio", ""):
                out.append(c)
                continue
        if not voce_e_p1_o_p3(c, problemi_by_n=problemi_by_n):
            out.append(c)
            continue
        # Solo P1 (voce paziente): P3 resta fino a chiusura terapista
        amb_ui = str(c.get("ambito_ui") or "").strip().lower()
        if amb_ui in ("p3_valutazione_o", "valutazione_o"):
            out.append(c)
            continue
        try:
            amb = classifica_ambito_codice_soap(c, problemi_by_n)
            if amb == AMBITO_VALUTAZIONE_O:
                out.append(c)
                continue
            if amb == AMBITO_COSTANTE:
                out.append(c)
                continue
        except Exception:
            pass

        cond = str(c.get("condizione") or c.get("descrizione") or "")
        if testo_suggerisce_risoluzione_condizione(blob, cond):
            out.append(marca_codice_chiuso_da_evidenza(c, fonte="s_grezzo"))
            continue
        # Anche descrizione codice / citazione se già «ora assente»
        try:
            from core.sintomi_negazione_risoluzione import descrive_sintomo_risolto_o_negato
            from core.codici_distribuzione_regole import blob_testo_clinico_codice

            local_blob = blob_testo_clinico_codice(c)
            if local_blob and descrive_sintomo_risolto_o_negato(local_blob):
                if testo_suggerisce_risoluzione_condizione(blob + "\n" + local_blob, cond):
                    out.append(marca_codice_chiuso_da_evidenza(c, fonte="voce_e_s"))
                    continue
        except Exception:
            pass
        out.append(c)
    return out


def voce_e_p1_o_p3(
    codice: Any,
    *,
    problemi_by_n: Optional[Dict[Any, dict]] = None,
) -> bool:
    """True se la voce è motivo/sintomo attuale (P1) o valutazione O (P3)."""
    if not isinstance(codice, dict):
        return False
    amb_ui = str(codice.get("ambito_ui") or "").strip().lower()
    if amb_ui in ("p1_attuali", "motivo_seduta"):
        return True
    if amb_ui in ("p3_valutazione_o", "valutazione_o"):
        return True
    tipo = str(codice.get("tipo") or "").strip().lower()
    if tipo in ("attuale", "corrente") and amb_ui not in (
        "p2_baseline",
        "baseline_cronica",
    ):
        # P1 tipico anche senza ambito_ui valorizzato
        fc = str(codice.get("fonte_codifica") or "").strip().lower()
        if fc in ("sintomi_anamnesi", "icf_paziente", "operatore", "manuale_who", ""):
            if amb_ui.startswith("p2"):
                return False
    try:
        amb = classifica_ambito_codice_soap(codice, problemi_by_n or {})
        return amb in (AMBITO_DINAMICO, AMBITO_VALUTAZIONE_O)
    except Exception:
        return amb_ui.startswith("p1") or amb_ui.startswith("p3") or tipo in (
            "attuale",
            "corrente",
            "valutazione_o",
        )


def _voce_junk_meta_non_trasferibile(codice: Any) -> bool:
    """Meta Ripopola / spazzatura: mai carry-forward come P1/P3."""
    if not isinstance(codice, dict):
        return True
    try:
        from core.codici_classificazione_filtro import is_codice_riga_spazzatura

        if is_codice_riga_spazzatura(codice):
            return True
    except Exception:
        pass
    blob = " ".join(
        str(codice.get(k) or "")
        for k in ("condizione", "descrizione_codice", "descrizione", "motivazione")
    ).lower()
    if "inserito da operatore" in blob or "inserito da ricerca who" in blob:
        code = stem_codice(codice)
        if not code or code in ("N/D", "N/A", "—", "-"):
            return True
        cond = str(codice.get("condizione") or "").strip().lower()
        if cond.startswith("(") and "inserito da" in cond:
            return True
    return False


def _chiave_dedup_carry(prev: dict) -> str:
    """Chiave anti-doppio per carry anche con codice N/D."""
    st = stem_codice(prev)
    if st and st not in ("N/A", "N/D", "—", "-"):
        return f"stem:{next(iter(_stem_chiavi_match(st)))}"
    cond = str(prev.get("condizione") or prev.get("descrizione_codice") or "").strip().lower()
    cond = re.sub(r"\s+", " ", cond)[:80]
    amb = str(prev.get("ambito_ui") or "").strip().lower() or "x"
    return f"txt:{amb}:{cond}" if cond else ""


def _voce_confermata_o_ripresa_da_preservare(prev: dict) -> bool:
    """Confermato/ripreso N-1: non droppare per euristica risoluzione soft (salvo flag risolto)."""
    if not isinstance(prev, dict):
        return False
    if _voce_marcata_sintomo_risolto(prev):
        return False
    if prev.get("confermato_umano") or str(prev.get("stato_pipeline") or "").strip().lower() == (
        "confermato_umano"
    ):
        return True
    if prev.get("ripreso_da_seduta_precedente") or prev.get(
        "ripreso_da_rianalisi_stesso_colloquio"
    ):
        return True
    return str(prev.get("origine_continuita") or "").strip().lower() in (
        "seduta_precedente",
        "baseline_storico",
        "rianalisi",
    )


def _vas_num(c: Any) -> Optional[float]:
    if not isinstance(c, dict):
        return None
    try:
        v = c.get("vas_condizione", c.get("vas"))
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _applica_solo_vas_da_corrente(prev_row: dict, corrente: dict) -> dict:
    """
    Continuità tra sedute: identità clinica dalla visita precedente,
    **solo** ``vas_condizione`` dalla riga corrente (Gemini / seduta odierna).
    """
    out = copy.deepcopy(prev_row)
    vas = _vas_num(corrente)
    if vas is not None:
        out["vas_condizione"] = vas
        # Allinea alias usati in UI
        if "vas" in out:
            out["vas"] = vas
    out["ripreso_da_seduta_precedente"] = True
    out["stato_temporale"] = "gia_presente"
    out["origine_continuita"] = "seduta_precedente"
    evo = str(out.get("evoluzione") or "").strip()
    if evo not in ("continuita_vas", "persistenza_baseline", "persistenza_rianalisi"):
        out["evoluzione"] = "continuita_vas"
    nota = (out.get("pipeline_nota") or "").strip()
    tag = "[Anchor: voce da seduta precedente — aggiornato solo VAS]"
    if tag not in nota:
        out["pipeline_nota"] = f"{nota} {tag}".strip()
    # Non lasciare che Gemini reinventasse fonte/condizione: restano quelle prev
    return out


def _continuita_esplicita_da_seduta_precedente(codice: dict) -> bool:
    """Flag espliciti di carry-forward (anchor / merge / baseline / rianalisi)."""
    if codice.get("ripreso_da_seduta_precedente") or codice.get(
        "ripreso_da_rianalisi_stesso_colloquio"
    ):
        return True
    if codice.get("riporto_baseline_storico"):
        return True
    return str(codice.get("origine_continuita") or "").strip().lower() in (
        "seduta_precedente",
        "baseline_storico",
        "rianalisi",
    )


def voce_rianalisi_stesso_colloquio(codice: Any) -> bool:
    """True se la voce proviene da una rianalisi dello **stesso** colloquio (non N-1)."""
    if not isinstance(codice, dict):
        return False
    if codice.get("ripreso_da_rianalisi_stesso_colloquio"):
        return True
    return str(codice.get("origine_continuita") or "").strip().lower() == "rianalisi"


def voce_baseline_storica(codice: Any) -> bool:
    """True per baseline cronica riportata dallo storico o classificata P2."""
    if not isinstance(codice, dict):
        return False
    if codice.get("riporto_baseline_storico"):
        return True
    oc = str(codice.get("origine_continuita") or "").strip().lower()
    if oc == "baseline_storico":
        return True
    st = str(codice.get("stato_temporale") or "").strip().lower()
    if st == "cronico_baseline":
        return True
    try:
        from core.codici_ambito_clinico import codice_e_baseline_cronico_fallback

        if codice_e_baseline_cronico_fallback(codice):
            return True
    except Exception:
        pass
    return False


def voce_da_seduta_precedente(codice: Any) -> bool:
    """
    True **solo** se la voce è carry-forward esplicito da analisi **validata di seduta N-1**.

    ``stato_temporale=gia_presente`` da stem storico, ``evoluzione=continuita_*`` da anchor
    interno, rianalisi dello stesso colloquio e baseline cronica **non** implicano seduta
    precedente (editabili / chip distinti).
    """
    if not isinstance(codice, dict):
        return False
    oc = str(codice.get("origine_continuita") or "").strip().lower()
    if oc == "nuovo_seduta":
        return False
    if voce_rianalisi_stesso_colloquio(codice) or voce_baseline_storica(codice):
        return False
    if codice.get("ripreso_da_seduta_precedente"):
        return True
    if oc == "seduta_precedente":
        return True
    # Inserimento manuale in seduta corrente: non carry-over N-1.
    try:
        from core.codici_sync_soap_s_o import voce_e_inserimento_manuale_operatore

        if voce_e_inserimento_manuale_operatore(codice):
            return False
    except Exception:
        pass
    return False


def voce_nuova_in_seduta(codice: Any) -> bool:
    """True se la voce è nuova in questa seduta (candidata a ricerca WHO)."""
    if not isinstance(codice, dict):
        return False
    return not voce_da_seduta_precedente(codice)


def voce_codice_mancante(codice: Any) -> bool:
    """True se manca un codice clinico utilizzabile (N/D, vuoto, …)."""
    if not isinstance(codice, dict):
        return True
    try:
        from core.codici_griglia_editor import _codice_mancante

        return bool(_codice_mancante(codice))
    except Exception:
        raw = (
            codice.get("codice_icd11")
            or codice.get("codice_icf")
            or codice.get("codice_osics")
            or codice.get("codice")
            or ""
        )
        s = str(raw).strip().upper()
        return s in ("", "N/D", "ND", "—", "-", "NONE", "NAN")


def voce_consente_ricerca_who(codice: Any) -> bool:
    """
    Ricerca WHO/MMS consentita se:
    - voce **nuova** in questa seduta, oppure
    - voce da seduta precedente ma **codice mancante** (N/D) → si può completare.
    """
    if not isinstance(codice, dict):
        return False
    if voce_codice_mancante(codice):
        return True
    return voce_nuova_in_seduta(codice)


def voce_solo_vas_aggiornabile(codice: Any) -> bool:
    """True se in griglia è previsto aggiornare solo il VAS (carry N-1 con codice valido)."""
    return voce_da_seduta_precedente(codice) and not voce_codice_mancante(codice)


def etichetta_origine_codice(codice: Any) -> str:
    """Etichetta corta per griglia / chip (riconoscibile a colpo d'occhio)."""
    if not isinstance(codice, dict):
        return ""
    if voce_baseline_storica(codice):
        return "📌 Baseline cronica"
    if voce_da_seduta_precedente(codice):
        vas_delta = codice.get("vas_delta_vs_precedente")
        try:
            d = float(vas_delta) if vas_delta is not None else None
        except (TypeError, ValueError):
            d = None
        if d is not None and abs(d) >= 0.5:
            return "♻️ Da seduta prec. (VAS↑↓)"
        return "♻️ Da seduta precedente"
    if voce_rianalisi_stesso_colloquio(codice):
        return "🔁 Rianalisi stessa seduta"
    return "🆕 Nuovo in seduta"


def hint_origine_codice_ui(codice: Any) -> str:
    """
    Spiegazione operatore (IT) per pannello griglia / card Visualizza.

    Distinzione:
    - **Attuale (P1)**: motivo/sintomi odierni estratti da S — editabili.
    - **Baseline cronica (P2)**: anamnesi pregressa/cronica — editabili in prima seduta.
    - **Da seduta precedente**: carry N-1 con codice già validato — solo VAS (salvo N/D).
    """
    if not isinstance(codice, dict):
        return ""
    if voce_solo_vas_aggiornabile(codice):
        return (
            "♻️ **Da seduta precedente** — codice già validato in analisi precedente: "
            "in griglia aggiorna solo il **VAS** se l'intensità è cambiata; "
            "motivazione e codice restano quelli registrati."
        )
    if voce_da_seduta_precedente(codice) and voce_codice_mancante(codice):
        return (
            "♻️ Voce nota da seduta precedente con **codice N/D**: completa con ricerca WHO/MMS "
            "(motivazione e codice modificabili)."
        )
    if voce_baseline_storica(codice):
        return (
            "📌 **Baseline cronica (P2)** — condizione di anamnesi/storia clinica, "
            "non «nuova in seduta». Modifica motivazione e codice se necessario."
        )
    if voce_rianalisi_stesso_colloquio(codice):
        return (
            "🔁 **Rianalisi stessa seduta** — voce già presente in un run precedente di questa analisi: "
            "puoi correggere motivazione, codice e VAS."
        )
    st = str(codice.get("stato_temporale") or "").strip().lower()
    if st == "gia_presente":
        return (
            "📋 Stem già codificato in passato per questo paziente, ma **prima comparsa "
            "in questa seduta** come voce estratta da S/O: modifica liberamente."
        )
    # Nuovo in seduta: chip allineato allo strato reale (P1/P2/P3), non sempre «P1».
    try:
        from core.codici_griglia_editor import strato_operatore_da_voce

        strato = strato_operatore_da_voce(codice)
    except Exception:
        strato = "attuale"
    if strato == "pregresso":
        return (
            "🆕 **Nuovo in seduta (P2 baseline)** — anamnesi/pregresso in questa seduta: "
            "modifica motivazione, codice WHO e VAS."
        )
    if strato == "valutazione_o":
        return (
            "🆕 **Nuovo in seduta (P3 esame)** — reperto/valutazione O in questa seduta: "
            "modifica motivazione, codice WHO e VAS."
        )
    return (
        "🆕 **Nuovo in seduta (P1 attuale)** — estratto dal colloquio corrente: "
        "modifica motivazione, codice WHO e VAS."
    )


def chip_origine_codice(codice: Any) -> str:
    """Chip UI (stesso testo di ``etichetta_origine_codice``)."""
    return etichetta_origine_codice(codice)


def _voce_ancora_in_s_o(prev: dict, soap_corrente: Any) -> bool:
    """True se la voce precedente ha ancora evidenza in S/O della seduta corrente."""
    if not isinstance(soap_corrente, dict) or not isinstance(prev, dict):
        return False
    try:
        from core.codici_sync_soap_s_o import voce_ha_evidenza_in_soap_s_o

        return bool(voce_ha_evidenza_in_soap_s_o(soap_corrente, prev))
    except Exception:
        return False


def merge_codici_con_anchor_precedente(
    analisi_anchor: Optional[dict],
    codici_da_gemini: List[Any],
    soap_gemini: Any,
    testo_colloquio: str = "",
    *,
    stesso_colloquio: bool = False,
) -> List[dict]:
    """
    Dopo l'output Gemini: riporta i codici della visita precedente **senza doppioni**.

    Regola clinico-operativa
    ------------------------
    - **P1** (motivi/sintomi): trasferiti alla seduta successiva; chiusi automaticamente
      se grezzo/S attesta risoluzione evidence-gated (anatomia + marcatore forte).
      Altrimenti restano attivi finché il terapista marca «✅ Sintomo risolto» / Elimina.
      L'assenza da S o il solo «miglioramento» **non** chiudono.
    - **P3** (valutazione O): trasferiti finché chiusura terapista (no auto da S).
    - **P2** / baseline: harden overlap; euristica risoluzione può omettere P2 non protetti.
    - Voci risolte restano in griglia come storia (SCC le esclude dal carico attivo).
    - Stesso stem Gemini↔precedente → una riga; solo VAS dalla corrente.

    Con ``stesso_colloquio=True`` (rianalisi): stessa logica su tutte le righe.
    """
    gemini_rows: List[dict] = [c for c in (codici_da_gemini or []) if isinstance(c, dict)]

    if not analisi_anchor or not isinstance(analisi_anchor, dict):
        return list(gemini_rows)

    codici_prev = _parse_codici_list(analisi_anchor.get("codici_icd"))
    if not codici_prev:
        return list(gemini_rows)

    soap_prev = analisi_anchor.get("analisi_soap") or analisi_anchor.get(
        "soap_analysis"
    )
    problemi_by_n = _problemi_by_n(soap_prev)

    gemini_by_stem: Dict[str, dict] = {}
    for c in gemini_rows:
        st = stem_codice(c)
        if st and st not in ("N/A", "N/D", "—"):
            for key in _stem_chiavi_match(st):
                prev_g = gemini_by_stem.get(key)
                if prev_g is None or (
                    _vas_num(c) is not None and _vas_num(prev_g) is None
                ):
                    gemini_by_stem[key] = c

    out: List[dict] = []
    seen_stems: Set[str] = set()
    seen_keys: Set[str] = set()

    for prev in codici_prev:
        if not isinstance(prev, dict):
            continue
        if _voce_junk_meta_non_trasferibile(prev):
            continue

        amb = classifica_ambito_codice_soap(prev, problemi_by_n)
        is_p1_p3 = voce_e_p1_o_p3(prev, problemi_by_n=problemi_by_n)

        st = stem_codice(prev)
        dedup_k = _chiave_dedup_carry(prev)
        if not st or st in ("N/A", "N/D", "—"):
            # P1/P3 senza codice ufficiale: comunque trasferisci (salvo junk già filtrato)
            if not is_p1_p3 or not dedup_k:
                continue
            if dedup_k in seen_keys:
                continue
        else:
            if any(k in seen_stems for k in _stem_chiavi_match(st)):
                continue

        cond = str(prev.get("condizione") or prev.get("descrizione") or "")
        # Soft-resolution sul grezzo: **mai** su P1/P3 (solo chiusura terapista).
        # Su P2/altro può omettere voci non ancora chiuse esplicitamente.
        if (
            not is_p1_p3
            and testo_colloquio
            and testo_suggerisce_risoluzione_condizione(testo_colloquio, cond)
            and not voce_chiusa_esplicitamente_da_terapista(prev)
            and not _voce_confermata_o_ripresa_da_preservare(prev)
        ):
            continue

        gem = None
        if st and st not in ("N/A", "N/D", "—"):
            for key in _stem_chiavi_match(st):
                gem = gemini_by_stem.get(key)
                if gem is not None:
                    break
        in_so = _voce_ancora_in_s_o(prev, soap_gemini) if isinstance(soap_gemini, dict) else False

        if gem is not None:
            carried = _applica_solo_vas_da_corrente(prev, gem)
        else:
            ccpy = copy.deepcopy(prev)
            ccpy["stato_temporale"] = "gia_presente"
            ccpy["origine_continuita"] = "seduta_precedente"
            if stesso_colloquio:
                ccpy["ripreso_da_rianalisi_stesso_colloquio"] = True
                ccpy["origine_continuita"] = "rianalisi"
                ccpy["evoluzione"] = str(ccpy.get("evoluzione") or "persistenza_rianalisi")
                ccpy["pipeline_nota"] = (
                    (ccpy.get("pipeline_nota") or "").strip()
                    + " [Anchor: riga ripristinata dall’analisi già salvata per questa seduta — rimuovere solo se il transcript contraddice esplicitamente.]"
                ).strip()
            else:
                ccpy["ripreso_da_seduta_precedente"] = True
                if amb == AMBITO_COSTANTE:
                    ccpy["evoluzione"] = str(
                        ccpy.get("evoluzione") or "persistenza_baseline"
                    )
                    ccpy["origine_continuita"] = "baseline_storico"
                    nota_extra = (
                        " [Anchor: baseline cronica riportata dall’ultima analisi salvata "
                        "— rimuovere solo con guarigione esplicita in seduta.]"
                    )
                elif is_p1_p3:
                    if voce_chiusa_esplicitamente_da_terapista(ccpy):
                        ccpy["evoluzione"] = "continuita_risolto"
                        nota_extra = (
                            " [Anchor: P1/P3 chiuso dal terapista («Sintomo risolto») — "
                            "riportato come storia, non motivo attivo.]"
                        )
                    elif in_so:
                        ccpy["evoluzione"] = "continuita_s_o"
                        nota_extra = (
                            " [Anchor: P1/P3 ancora in S/O — riportato dalla seduta precedente "
                            "(solo VAS aggiornabile; chiudere con «Sintomo risolto» o Elimina).]"
                        )
                    else:
                        ccpy["evoluzione"] = "continuita_elenco"
                        nota_extra = (
                            " [Anchor: P1/P3 trasferito di default finché non chiuso dal terapista "
                            "(«Sintomo risolto» / Elimina) — anche se assente dalla S odierna.]"
                        )
                elif in_so:
                    ccpy["evoluzione"] = "continuita_s_o"
                    nota_extra = (
                        " [Anchor: voce ancora documentata in S/O — riportata dalla seduta "
                        "precedente (solo VAS aggiornabile).]"
                    )
                else:
                    ccpy["evoluzione"] = "continuita_elenco"
                    nota_extra = (
                        " [Anchor: voce riportata dalla seduta precedente — aggiornare VAS "
                        "se cambia intensità; non duplicare.]"
                    )
                ccpy["pipeline_nota"] = (
                    (ccpy.get("pipeline_nota") or "").strip() + nota_extra
                ).strip()
            carried = ccpy
        out.append(carried)
        if st and st not in ("N/A", "N/D", "—"):
            for key in _stem_chiavi_match(st):
                seen_stems.add(key)
        if dedup_k:
            seen_keys.add(dedup_k)

    # Nuove condizioni odierne (stem assenti in precedente)
    for c in gemini_rows:
        if _voce_junk_meta_non_trasferibile(c):
            continue
        st = stem_codice(c)
        if st and st not in ("N/A", "N/D", "—"):
            if any(k in seen_stems for k in _stem_chiavi_match(st)):
                continue
            # Stesso distretto/concetto già riportato → non appendere come «nuovo»
            try:
                from core.codici_overlap_controller import candidato_gia_presente_in_codici
                from core.codici_dedup_merge import concetto_clinico_gia_presente

                if concetto_clinico_gia_presente(out, c) or candidato_gia_presente_in_codici(
                    out, c
                ):
                    continue
            except Exception:
                pass
            nc = dict(c)
            nc.setdefault("stato_temporale", "nuovo")
            nc.setdefault("origine_continuita", "nuovo_seduta")
            out.append(nc)
            for key in _stem_chiavi_match(st):
                seen_stems.add(key)
        else:
            # Senza stem: evita cloni grezzi se già c'è stessa condizione / overlap
            cond = str(c.get("condizione") or "").strip().lower()
            if cond and any(
                str(x.get("condizione") or "").strip().lower() == cond for x in out
            ):
                continue
            try:
                from core.codici_overlap_controller import candidato_gia_presente_in_codici
                from core.codici_dedup_merge import concetto_clinico_gia_presente

                if concetto_clinico_gia_presente(out, c) or candidato_gia_presente_in_codici(
                    out, c
                ):
                    continue
            except Exception:
                pass
            nc = dict(c)
            nc.setdefault("stato_temporale", "nuovo")
            nc.setdefault("origine_continuita", "nuovo_seduta")
            out.append(nc)

    # Chiusura evidence-gated P1 da S/grezzo della seduta corrente
    return applica_chiusura_codici_da_evidenza_seduta(
        out, soap_gemini, testo_colloquio or ""
    )


def blocco_istruzioni_anchor_breve() -> str:
    return """
**Anchor ICD/ICF:** è stato fornito sopra l’elenco salvato nell’**ultima analisi** (se presente).
Le voci precedenti vanno **riportate** (una sola riga per stem); l’unica variazione ammessa è il **VAS**.
"""
