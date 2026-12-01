# -*- coding: utf-8 -*-
"""
Repository «Core Anamnesis»: atomi APR longitudinali per paziente (source of truth).

Acquisizione → `pazienti.core_anamnesi_json["voci"]` → sedute successive (qualsiasi tipo).
Ogni voce è un atomo strutturato (id, testo, tipo, lateralità, fonte, created/updated).
Iniezione in `storia_clinica`: render da core (+ nuovi stabili della seduta), non dump acuti S.

Campo DB: `pazienti.core_anamnesi_json` (chiave `voci`).
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

MAX_VOCI_MASTER = 280
# Tetto righe iniettate da repository (evita muri di bullet ingestibili in UI/PDF)
MAX_INJECT_BULLETS = 22
MAX_INJECT_CHARS_PER_VOCE = 260

_REPO_INJECTION_MARKERS = (
    "\n\n**Anamnesi remota",
    "\n**Anamnesi remota",
    "\n\n*Anamnesi remota",
    "\n*Anamnesi remota",
    "\n- Anamnesi remota (repository",
    "\n- **Anamnesi remota",
    "\nAnamnesi remota (repository",
    "**Anamnesi remota",
)

# Unica sezione da tagliare: da header «Anamnesi remota…repository…» fino a fine testo
_RX_REPO_BLOCK = re.compile(
    r"(?:^|\n)\s*\*{0,2}\s*Anamnesi\s+remota\s*\([^)]*repository[^)]*\)[^\n:]*:?\s*\*{0,3}.*",
    re.I | re.S,
)
_RX_REPO_BULLET_HEADER = re.compile(
    r"(?:^|\n)\s*-\s*Anamnesi\s+remota\s*\([^)]*repository[^)]*\)\s*:?\s*\*{0,3}.*",
    re.I | re.S,
)


def _strip_blocchi_repository_iniettati(storia: str) -> str:
    """
    Rimuove dalla storia il/i blocchi aggiunti da `applica_core_anamnesi_a_subjective`,
    così non vengono ri-processati come «fatti» né duplicati in PDF.
    """
    if not (storia or "").strip():
        return ""
    s = storia.replace("\r\n", "\n").strip()
    # Itera: possono esserci header annidati o spezzati
    for _ in range(12):
        cut = len(s)
        for m in _REPO_INJECTION_MARKERS:
            i = s.find(m)
            if i != -1 and i < cut:
                cut = i
        if cut < len(s):
            s = s[:cut].rstrip()
            continue
        t2 = _RX_REPO_BULLET_HEADER.sub("", s, count=1).strip()
        if t2 != s:
            s = t2
            continue
        t3 = _RX_REPO_BLOCK.sub("", s, count=1).strip()
        if t3 != s:
            s = t3
            continue
        break
    return s.rstrip()


_RX_REPO_SECTION_HEADER = re.compile(
    r"(?:^|\n)\s*\*{1,2}\s*Anamnesi\s+remota\s*\([^)]*repository[^)]*\)[^\n]*:\*{1,3}\s*",
    re.I | re.M,
)

# Meta-tag / log tecnici da eliminare nei testi PDF (SOAP e box anamnesi)
_RX_PDF_TECH_BRACKETS = re.compile(
    r"\[(?:Auto|DEBUG|Debug|FIXME|Problema\s*\d+|paziente|struttura|terapista|medico|operatore)[^\]]{0,480}\]",
    re.I,
)


def sanifica_testo_pdf_clinico(testo: Optional[str]) -> str:
    """
    Rimuove residui di log tecnico e segmenti tra parentesi quadre tipici di meta-output / ASR.
    Usare solo su stringhe destinate al PDF o export «consegnabile».
    """
    if not (testo or "").strip():
        return ""
    t = str(testo).replace("\r\n", "\n")
    t = _RX_PDF_TECH_BRACKETS.sub("", t)
    # Qualsiasi altro [...] corto (tag interni, correzioni automatiche)
    t = re.sub(r"\[[^\]\n]{1,220}\]", "", t)
    # TeX/markdown ($7/8$, $T=0$…) → testo piano per ReportLab
    t = re.sub(r"\$(\d+(?:/\d+)?)\$", r"\1", t)
    t = re.sub(r"\$([^$\n]{0,60})\$", r"\1", t)
    t = t.replace("$", "").replace("~", " ")
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        t = normalize_clinical_italian_orthography(t)
    except Exception:
        pass
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()

# Stopword leggere: non contano nel calcolo sovrapposizione token (dedup semantico)
_ITA_STOP = frozenset(
    {
        "una",
        "uno",
        "un",
        "il",
        "lo",
        "la",
        "i",
        "gli",
        "le",
        "di",
        "da",
        "in",
        "a",
        "per",
        "con",
        "su",
        "tra",
        "fra",
        "che",
        "non",
        "più",
        "come",
        "della",
        "del",
        "delle",
        "dei",
        "degli",
        "nel",
        "nella",
        "allo",
        "alla",
        "questo",
        "questa",
        "quello",
        "questi",
        "quelle",
        "anche",
        "solo",
        "molto",
        "anni",
        "circa",
        "intorno",
        "presso",
        "durante",
    }
)

# Token clinici troppo generici per dichiarare due fatti «lo stesso»
# (altrimenti «Frattura del naso» collassa su «Frattura omero» via frattura+pregressa).
_GENERIC_FACT_OVERLAP_TOKENS = frozenset(
    {
        "frattura",
        "fratture",
        "pregressa",
        "pregresso",
        "pregressi",
        "trauma",
        "traumi",
        "lesione",
        "lesioni",
        "intervento",
        "interventi",
        "chirurgia",
        "chirurgico",
        "terapia",
        "storia",
        "history",
        "incidente",
        "incidenti",
        "diagnosi",
        "diagnosticata",
        "diagnosticato",
        "anamnesi",
        "baseline",
        "who",
    }
)

# Abbreviazioni cliniche da considerare anche se corte (overlap PSA / ecc.)
_MED_TOK_SHORT = frozenset({"psa", "hrv", "ptf", "ttp"})

_RX_NUCLEO_STRIP = re.compile(
    r"^(?:"
    r"in\s+passato\s*,?\s*|"
    r"in\s+età\s+adolescenziale\s*,?\s*|"
    r"in\s+età\s+minorile\s*,?\s*|"
    r"ha\s+subito\s+|"
    r"assume\s+|"
    r"riferisce\s+(?:anche\s+)?|"
    r"si\s+riferisce\s+(?:che\s+)?|"
    r"ha\s+un\s+|"
    r"ha\s+una\s+|"
    r"presenta\s+|"
    r"è\s+stata\s+diagnosticata\s+(?:una\s+)?|"
    r"è\s+stato\s+diagnosticato\s+|"
    r"diagnosi\s+di\s+|"
    r"a\s+circa\s+\d+[\s\-]?\d*\s+anni\s*,?\s*|"
    r"dolore\s+al\s+|"
    r"dolore\s+riferito\s+come\s+"
    r")",
    re.I,
)


def _norm_key(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").lower().strip())
    s = re.sub(r"[^\w\sàèéìòù]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:200]


def _nucleo_anamnestico(text: str) -> str:
    """Rimuove incipit ripetuti per confrontare lo stesso fatto clinico con formulazioni diverse."""
    s = _norm_key(text)
    for _ in range(6):
        t2 = _RX_NUCLEO_STRIP.sub("", s)
        if t2 == s:
            break
        s = t2.strip()
    return s


def _new_atom_id() -> str:
    return f"apr_{uuid.uuid4().hex[:12]}"


def _infer_tipo_evento(text: str) -> str:
    low = (text or "").lower()
    if re.search(r"\b(?:protesi|artroscop|intervent|operat|chirurg)\b", low):
        return "intervento"
    if re.search(r"\b(?:frattur|trauma|incidente|distacco|contusion|ematoma)\b", low):
        return "trauma"
    if re.search(r"\b(?:farmac|terapia|assume|euthyrox|ramipril|cardioaspir)\b", low):
        return "farmaco"
    if re.search(r"\b(?:diagnosticat|patolog|coxartros|ipertens|tiroid|diabet)\b", low):
        return "patologia"
    if re.search(r"\b(?:rm|risonanza|rx|radiograf|ecograf|coronarograf|psa)\b", low):
        return "esame"
    return "evento"


def _infer_laterality(text: str) -> str:
    low = (text or "").lower()
    has_dx = bool(
        re.search(r"\b(?:destr[oa]|dx\.?|right)\b", low)
        or re.search(r"\bdx\b", low)
    )
    has_sx = bool(
        re.search(r"\b(?:sinistr[oa]|sx\.?|left)\b", low)
        or re.search(r"\bsx\b", low)
    )
    if has_dx and has_sx:
        return "bilaterale"
    if has_dx:
        return "destra"
    if has_sx:
        return "sinistra"
    return ""


def enrich_atomo_apr(
    voce: Dict[str, Any],
    *,
    analisi_id: Optional[Any] = None,
    locked: Optional[bool] = None,
    source: str = "",
) -> Dict[str, Any]:
    """Normalizza un atomo APR (id stabile, tipo, lateralità, fonti seduta)."""
    out = dict(voce) if isinstance(voce, dict) else {}
    t = str(out.get("t") or "").strip()
    if not t:
        return out
    out["t"] = t[:900]
    if not str(out.get("id") or "").strip():
        out["id"] = _new_atom_id()
    nk = str(out.get("k") or "").strip() or _norm_key(t)
    if nk:
        out["k"] = nk
    if not str(out.get("tipo") or "").strip():
        out["tipo"] = _infer_tipo_evento(t)
    if "lat" not in out or not str(out.get("lat") or "").strip():
        lat = _infer_laterality(t)
        if lat:
            out["lat"] = lat
    src_tag = str(analisi_id).strip() if analisi_id is not None else ""
    if src_tag:
        out["src"] = src_tag
        if not str(out.get("created_src") or "").strip():
            out["created_src"] = src_tag
        out["updated_src"] = src_tag
    if source and not str(out.get("source") or "").strip():
        out["source"] = str(source)[:40]
    if locked is True:
        out["locked"] = True
    elif locked is False and "locked" not in out:
        out["locked"] = False
    return out


def apr_atom_texts(voci: List[Any]) -> List[str]:
    """Testi atomi in ordine di store (senza riordino cronologico)."""
    out: List[str] = []
    for v in voci or []:
        if isinstance(v, dict):
            t = str(v.get("t") or "").strip()
        else:
            t = str(v or "").strip()
        if t:
            out.append(t)
    return out


def _estrai_sezioni_non_apr(storia: str) -> Dict[str, Any]:
    """Preserva comorbidità/esami/evoluzione/motivazioni quando si rende APR da core."""
    sc = _strip_blocchi_repository_iniettati(str(storia or "")).strip()
    out: Dict[str, Any] = {
        "comorbidita": [],
        "esami": [],
        "evoluzione": "",
        "motivazioni": "",
        "iter": "",
    }
    if not sc:
        return out
    try:
        from core.storia_clinica_baseline import _parse_sezioni_storia
        from core.storia_clinica_ui import _estrai_blocchi_longitudinali

        base, evo, ite = _estrai_blocchi_longitudinali(sc)
        sez = _parse_sezioni_storia(base)
        out["comorbidita"] = list(sez.get("comorbidita") or [])
        out["esami"] = list(sez.get("esami") or [])
        out["evoluzione"] = evo or ""
        out["iter"] = ite or ""
    except Exception:
        pass
    try:
        from core.seduta_percorso_clinico import (
            estrai_motivazioni_da_storia,
            sezione_storia_motivazioni_percorso,
        )

        mots = estrai_motivazioni_da_storia(sc)
        if mots:
            out["motivazioni"] = sezione_storia_motivazioni_percorso(mots[:14])
    except Exception:
        pass
    return out


def _nuovi_atomi_stabili_da_storia(
    storia: str,
    core_testi: List[str],
) -> List[str]:
    """Solo fatti APR stabili della seduta corrente non già nel core (no sintomi acuti)."""
    sc = _strip_blocchi_repository_iniettati(str(storia or "")).strip()
    if not sc:
        return []
    candidati = estrai_fatti_da_soap({"subjective": {"storia_clinica": sc}})
    # Preferisci atomizzazione scrub se disponibile (mashup → bullet)
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        scrubbed = scrub_storia_clinica_apr(sc, transcript="")
        if scrubbed:
            for line in scrubbed.replace("\r\n", "\n").split("\n"):
                st = re.sub(r"^[-•*]\s*", "", line.strip()).strip()
                if len(st) >= 12:
                    candidati.append(st)
    except Exception:
        pass
    nuovi: List[str] = []
    for c in candidati:
        tt = str(c or "").strip()
        if len(tt) < 12:
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(tt):
            continue
        if _sembra_trascrizione_asr_o_dialogo(tt):
            continue
        if any(_simile_fatto_anamnestico(tt, ex) for ex in core_testi):
            continue
        if any(_simile_fatto_anamnestico(tt, n) for n in nuovi):
            # preferisci formulazione più ricca
            for i, n in enumerate(nuovi):
                if _simile_fatto_anamnestico(tt, n) and len(tt) > len(n):
                    nuovi[i] = tt
            continue
        nuovi.append(tt)
    return nuovi


def compone_storia_apr_da_core(
    storia_corrente: str,
    voci_core: List[Dict[str, Any]],
    *,
    include_nuovi_da_seduta: bool = True,
) -> Tuple[str, bool]:
    """
    Rende ``storia_clinica`` APR da atomi core + eventuali nuovi stabili.

    Split mashup unlocked → un evento per bullet; locked single-event restano.
    Ordine di lettura canone (età → famiglia clinica → insert order) solo in render:
    non wipe/reshuffle distruttivo dello store.
    """
    core_rows: List[Tuple[str, bool]] = []
    for v in voci_core or []:
        if not isinstance(v, dict):
            continue
        t = str(v.get("t") or "").strip()
        if not t:
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(t):
            continue
        if _sembra_trascrizione_asr_o_dialogo(t):
            continue
        core_rows.append((t, bool(v.get("locked"))))

    # Atomizza mashup unlocked in render (SoT resta; merge spezza al save)
    core_testi: List[str] = []
    try:
        from core.soap_extract_quality import _ripulisci_atomo_apr, _spezza_atomi_apr

        for t, locked in core_rows:
            atoms = _spezza_atomi_apr(t) or [t]
            if locked and len(atoms) <= 1:
                core_testi.append(t)
                continue
            if locked:
                # Locked mashup: rispetta il testo operatore come unità
                core_testi.append(t)
                continue
            for a in atoms:
                cleaned = _ripulisci_atomo_apr(a) or a
                if cleaned.strip():
                    core_testi.append(cleaned.strip())
    except Exception:
        core_testi = [t for t, _ in core_rows]

    # Dedup semantico preservando primo inserimento
    deduped: List[str] = []
    for t in core_testi:
        if any(_simile_fatto_anamnestico(t, d) for d in deduped):
            continue
        deduped.append(t)
    core_testi = deduped

    nuovi: List[str] = []
    if include_nuovi_da_seduta:
        nuovi = _nuovi_atomi_stabili_da_storia(storia_corrente, core_testi)
    merged = list(core_testi)
    for n in nuovi:
        if not any(_simile_fatto_anamnestico(n, m) for m in merged):
            merged.append(n)
    if not merged:
        return str(storia_corrente or ""), False

    # Ordine di lettura stabile (età → famiglia → indice insert)
    merged = [
        t
        for _, t in sorted(
            enumerate(merged),
            key=lambda it: (_chiave_ordinamento_anamnesi_remota(it[1]), it[0]),
        )
    ]

    sez = _estrai_sezioni_non_apr(storia_corrente)
    try:
        from core.storia_clinica_ui import (
            _lines_to_edit_text,
            compone_storia_clinica_da_blocchi_ui,
        )

        text = compone_storia_clinica_da_blocchi_ui(
            anamnesi_remota=_lines_to_edit_text(merged),
            comorbidita=_lines_to_edit_text(sez.get("comorbidita") or []),
            esami=_lines_to_edit_text(sez.get("esami") or []),
            evoluzione=str(sez.get("evoluzione") or ""),
            iter_problema=str(sez.get("iter") or ""),
            motivazioni_percorso=str(sez.get("motivazioni") or ""),
        )
        # Evita riordino cronologico distruttivo: ricompone con preserve se possibile
        try:
            from core.copia_anamnesi_normalize import rebuild_storia_clinica_soap
            from core.storia_clinica_baseline import _parse_sezioni_storia
            from core.storia_clinica_ui import _estrai_blocchi_longitudinali
            from core.seduta_percorso_clinico import inserisci_sezione_motivazioni

            base, evo, ite = _estrai_blocchi_longitudinali(text)
            sez2 = _parse_sezioni_storia(base)
            body = rebuild_storia_clinica_soap(
                {
                    "anamnesi_remota": merged,
                    "comorbidita": sez2.get("comorbidita") or sez.get("comorbidita") or [],
                    "esami": sez2.get("esami") or sez.get("esami") or [],
                },
                evoluzione=evo or str(sez.get("evoluzione") or ""),
                preserve_anamnesi_order=True,
            )
            if ite or sez.get("iter"):
                from core.step1_soap_bozza_evolutiva import _inject_iter_dopo_anamnesi
                from core.storia_clinica_ui import LABEL_ITER

                iter_lines = [
                    x.strip().lstrip("-•* ").strip()
                    for x in str(ite or sez.get("iter") or "").split("\n")
                    if x.strip() and not re.match(r"(?i)^iter\b", x.strip())
                ]
                if iter_lines:
                    body = _inject_iter_dopo_anamnesi(
                        body,
                        f"{LABEL_ITER}:\n" + "\n".join(f"- {x}" for x in iter_lines),
                    )
            if sez.get("motivazioni"):
                body = inserisci_sezione_motivazioni(body, str(sez["motivazioni"]))
            text = body.strip()
        except Exception:
            pass
    except Exception:
        body = "\n".join(f"- {a}" for a in merged)
        motiv = str(sez.get("motivazioni") or "").strip()
        text = f"{body}\n\n{motiv}".strip() if motiv else body

    changed = text.strip() != _strip_blocchi_repository_iniettati(
        str(storia_corrente or "")
    ).strip()
    return text, changed


def upsert_atomo_apr(
    db,
    paziente_id: str,
    testo: str,
    *,
    analisi_id: Optional[Any] = None,
    locked: bool = False,
    source: str = "operatore",
    atom_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Aggiunge o aggiorna un singolo atomo nel core (senza wipe / senza reshuffle)."""
    tt = str(testo or "").strip()
    if len(tt) < 8 or not db or not paziente_id:
        return None
    if _escluso_da_anamnesi_remota_per_transitorieta(tt):
        return None
    master = carica_master_dict(db, paziente_id)
    voci = list(master.get("voci") or []) if isinstance(master, dict) else []
    hit_i: Optional[int] = None
    if atom_id:
        for i, v in enumerate(voci):
            if isinstance(v, dict) and str(v.get("id") or "") == str(atom_id):
                hit_i = i
                break
    if hit_i is None:
        for i, v in enumerate(voci):
            if not isinstance(v, dict):
                continue
            tv = str(v.get("t") or "").strip()
            if tv and _simile_fatto_anamnestico(tt, tv):
                hit_i = i
                break
    if hit_i is None:
        atom = enrich_atomo_apr(
            {"t": tt, "id": atom_id or _new_atom_id()},
            analisi_id=analisi_id,
            locked=locked,
            source=source,
        )
        voci.append(atom)
    else:
        cur = dict(voci[hit_i])
        # locked operator wins: non accorciare testo locked da merge automatico
        if cur.get("locked") and not locked and len(tt) < len(str(cur.get("t") or "")):
            atom = cur
        else:
            cur["t"] = tt[:900]
            atom = enrich_atomo_apr(
                cur, analisi_id=analisi_id, locked=locked or bool(cur.get("locked")), source=source
            )
            voci[hit_i] = atom
    out_master: Dict[str, Any] = {"voci": voci[:MAX_VOCI_MASTER]}
    if isinstance(master.get("memoria_stabile"), dict):
        out_master["memoria_stabile"] = master["memoria_stabile"]
    if isinstance(master.get("conferme_lateralita"), list):
        out_master["conferme_lateralita"] = master["conferme_lateralita"]
    salva_master_dict(db, paziente_id, out_master)
    return atom


def aggiorna_atomo_apr_testo(
    db,
    paziente_id: str,
    atom_id: str,
    nuovo_testo: str,
    *,
    analisi_id: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Edit manuale: aggiorna solo quell'atomo (lock operatore)."""
    return upsert_atomo_apr(
        db,
        paziente_id,
        nuovo_testo,
        analisi_id=analisi_id,
        locked=True,
        source="operatore_edit",
        atom_id=atom_id,
    )


def _tokens_fact(norm_v: str) -> set[str]:
    """Token da usare per overlap (≥4 char o sigle cliniche note)."""
    out: set[str] = set()
    for p in (norm_v or "").split():
        if (len(p) >= 4 and p not in _ITA_STOP) or p in _MED_TOK_SHORT:
            out.add(p)
    return out


def _significant_tokens(norm: str) -> set[str]:
    """Compat: token significativi (≥5 char), preferire `_tokens_fact` su nucleo."""
    parts = (norm or "").split()
    return {p for p in parts if len(p) >= 5 and p not in _ITA_STOP}


def _simile_fatto_anamnestico(a: str, b: str) -> bool:
    """
    True se due formulazioni descrivono lo stesso fatto clinico (varianti ASR / età diverse).
    Usato per dedup nel repository e nella coda «Anamnesi remota».
    """
    if not a or not b:
        return False
    if a.strip() == b.strip():
        return True
    if _voce_ridondante_con_testo(a, b) or _voce_ridondante_con_testo(b, a):
        return True
    na, nb = _norm_key(a), _norm_key(b)
    for anchor in (
        "coxartrosi",
        "epicondilite",
        "sperone calcaneare",
        "tendinite quadricipite",
        "trauma cranico",
        "frattura del naso",
        "frattura nasale",
        "fratture costali",
        "commozione cerebrale",
        "ematoma intradurale",
        "protesi anca",
        "distacco epifisario",
        "frattura scafoide",
        "coronarograf",
        "calcificazion",
        "stent coronar",
    ):
        if anchor in na and anchor in nb:
            return True
    # Frasi corte che ripetono lo stesso tema (es. cardioaspirina / prevenzione in 5 varianti)
    if max(len(a), len(b)) < 145:
        ta = _tokens_fact(na)
        tb = _tokens_fact(nb)
        inter = ta & tb
        if inter and any(len(tok) >= 13 for tok in inter):
            return True
        if len(inter) >= 3:
            uni = len(ta | tb)
            if uni and len(inter) / uni >= 0.34:
                return True
    ca, cb = _nucleo_anamnestico(a), _nucleo_anamnestico(b)
    if len(ca) >= 16 and ca in nb:
        return True
    if len(cb) >= 16 and cb in na:
        return True
    ta = _tokens_fact(ca if ca else na)
    tb = _tokens_fact(cb if cb else nb)
    if len(ta) < 3 or len(tb) < 3:
        return False
    inter = len(ta & tb)
    uni = len(ta | tb)
    if uni == 0:
        return False
    j = inter / uni
    # Es. stessa storia (coxartrosi/anca/intervento) con cifre diverse
    if inter >= 5 and j >= 0.38:
        return True
    if inter >= 4 and j >= 0.42:
        return True
    return False


_DOMINI_ANCHOR = (
    "coronar",
    "stent",
    "calcific",
    "angioplast",
    "bypass",
    "tiroid",
    "euthyrox",
    "levotirox",
    "ipertens",
    "ramipril",
    "cardioaspir",
    "diabet",
    "insulin",
    "metformin",
    "protesi",
    "artroscop",
    "coxartros",
    "epicondilit",
    "sperone calcane",
    "commozion cerebr",
    "trauma cran",
    "frattur",
    "scafoide",
    "epifisi",
)


def _domini_clinici(text: str) -> set[str]:
    n = _norm_key(text)
    if not n:
        return set()
    return {a for a in _DOMINI_ANCHOR if a in n}


_RX_NEG_INTERVENTO = re.compile(
    r"\b(senza\s+intervent|negativ(?:a|e|o|i)|no\s+stent|non\s+(?:è\s+stato|sono\s+stati|ha\s+subito))\b",
    re.I,
)
_RX_POS_INTERVENTO = re.compile(
    r"\b(stent|angioplast|ponte\s+a\s+|bypass|intervent(?:o|i)\s+(?:coronar|cardiac))\b",
    re.I,
)


def _fatti_contradittori(a: str, b: str) -> bool:
    na, nb = _norm_key(a), _norm_key(b)
    if not na or not nb:
        return False
    a_pos = bool(_RX_POS_INTERVENTO.search(na))
    a_neg = bool(_RX_NEG_INTERVENTO.search(na))
    b_pos = bool(_RX_POS_INTERVENTO.search(nb))
    b_neg = bool(_RX_NEG_INTERVENTO.search(nb))
    return (a_pos and b_neg) or (a_neg and b_pos)


def voce_conflitto_con_baseline(voce: str, baseline_lines: List[str]) -> bool:
    """
    True se ``voce`` riguarda lo stesso dominio clinico di una baseline operatore
    ma descrive un fatto diverso (correzione terapista vs grezzo/LLM).
    """
    if not (voce or "").strip() or not baseline_lines:
        return False
    dv = _domini_clinici(voce)
    if not dv:
        return False
    for b in baseline_lines:
        db = _domini_clinici(b)
        if not (db & dv):
            continue
        if _fatti_contradittori(voce, b):
            return True
        if _simile_fatto_anamnestico(voce, b):
            return False
        return True
    return False


def raccogli_fatti_da_soap_operatore(soap: Any) -> List[str]:
    """Fatti anamnestici dalla SOAP con lock operatore (autorevoli)."""
    try:
        from core.soap_to_step1_operatore import estratto_operatore_da_soap, soap_ha_lock_operatore
    except Exception:
        return []
    if not soap_ha_lock_operatore(soap):
        return []
    out: List[str] = []
    seen: set[str] = set()
    op = estratto_operatore_da_soap(soap)
    estr = op.get("estratto_strutturato") if isinstance(op, dict) else {}
    if isinstance(estr, dict):
        for key in (
            "anamnesi_patologica_remota",
            "farmaci_comorbidita_fattori_rischio",
            "esami_referti_citati",
            "storia_recente_problema_attuale",
            "evoluzione_rispetto_seduta_precedente",
        ):
            for line in estr.get(key) or []:
                t = str(line).strip()
                if len(t) < 8:
                    continue
                k = _norm_key(t)
                if k in seen:
                    continue
                seen.add(k)
                out.append(t)
    for t in estrai_fatti_da_soap(soap):
        k = _norm_key(t)
        if k and k not in seen:
            seen.add(k)
            out.append(t)
    return out


def raccogli_fatti_operatore_autorevoli_paziente(db, paziente_id: str) -> List[str]:
    """Baseline longitudinali da Step1 operatore e Core Anamnesi del paziente."""
    if not db or not paziente_id:
        return []
    out: List[str] = []
    seen: set[str] = set()

    def _add(t: str) -> None:
        tt = (t or "").strip()
        if len(tt) < 8:
            return
        k = _norm_key(tt)
        if not k or k in seen:
            return
        seen.add(k)
        out.append(tt)

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT c.step1_clinical_extract_json
                FROM colloqui c
                INNER JOIN analisi a ON a.colloquio_id = c.id
                WHERE a.paziente_id = ?
                  AND c.step1_clinical_extract_json IS NOT NULL
                ORDER BY a.data_analisi DESC, a.id DESC
                """,
                (paziente_id,),
            )
            rows = cur.fetchall()
        for row in rows or []:
            if not row or not row[0]:
                continue
            try:
                step1 = json.loads(row[0])
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(step1, dict) or not step1.get("_soap_operatore_baseline"):
                continue
            estr = step1.get("estratto_strutturato") or {}
            if not isinstance(estr, dict):
                continue
            for key in (
                "anamnesi_patologica_remota",
                "farmaci_comorbidita_fattori_rischio",
                "esami_referti_citati",
                "storia_recente_problema_attuale",
            ):
                for line in estr.get(key) or []:
                    _add(str(line))
    except Exception:
        pass
    try:
        master = carica_master_dict(db, paziente_id)
        for v in master.get("voci") or []:
            if isinstance(v, dict):
                _add(str(v.get("t") or ""))
    except Exception:
        pass
    return out


def sincronizza_master_da_soap_operatore(
    db,
    paziente_id: str,
    soap: Any,
    analisi_id: Optional[Any] = None,
) -> None:
    """
    Dopo salvataggio S operatore: Core Anamnesi allineato alla SOAP,
    rimuovendo voci in conflitto (es. stent vs calcificazioni senza intervento).
    """
    try:
        from core.config import Config

        if not getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True):
            return
    except Exception:
        pass
    if not db or not paziente_id:
        return
    op_lines = raccogli_fatti_da_soap_operatore(soap)
    if not op_lines:
        return
    try:
        cur_m = carica_master_dict(db, paziente_id)
        voci_in = cur_m.get("voci") if isinstance(cur_m.get("voci"), list) else []
        kept: List[Dict[str, Any]] = []
        for v in voci_in:
            if not isinstance(v, dict):
                continue
            t = str(v.get("t") or "").strip()
            if not t:
                continue
            if voce_conflitto_con_baseline(t, op_lines):
                continue
            kept.append(dict(v))
        merged = merge_voci_master({"voci": kept}, op_lines, analisi_id=analisi_id)
        salva_master_dict(db, paziente_id, merged)
    except Exception:
        pass


def deduplica_elenco_anamnesi_testualmente(voci: List[str]) -> List[str]:
    """Mantiene una sola formulazione per fatto; preferisce il testo più lungo/informativo."""
    out: List[str] = []
    for raw in voci:
        t = (raw or "").strip()
        if not t:
            continue
        done = False
        for i, o in enumerate(out):
            if _simile_fatto_anamnestico(t, o):
                if len(t) > len(o):
                    out[i] = t
                done = True
                break
        if not done:
            out.append(t)
    return out


def _chiave_ordinamento_anamnesi_remota(testo: str) -> tuple:
    """
    Chiave di ordinamento leggibile per «Anamnesi patologica e comorbidità».

    Ordine canone (documentato nei test APR):
    1. Cronologico se ci sono cue di età/fase (infanzia → adolescenza → adulto → recente)
    2. Altrimenti famiglia clinica: traumi/fratture/distorsioni → interventi/chirurgia →
       patologie/comorbidità → terapie/farmaci/bite/bruxismo
    3. A parità: chiave normalizzata (stabile; il caller aggiunge l'indice di insert)

    Non è una data clinica certa: solo ordine di lettura in referto/UI/PDF.
    """
    s = (testo or "").strip()
    low = s.lower()
    nk = _norm_key(s)
    if not low:
        return (5, 50, 9, nk, s)
    # Seduta corrente / aggiornamenti recenti — in coda
    if re.search(
        r"\b(nel\s+colloquio\s+attuale|oggi\s+riferisce|"
        r"ultimamente|di\s+recente|in\s+questa\s+sede\s+riferisce)\b",
        low,
    ):
        return (4, 95, 9, nk, s)
    # Infanzia / prima infanzia (prima dell’adolescenza nella scala)
    if re.search(
        r"\b(?:infanz[a-z]*|bambin[a-z]*|età\s+scolar[ei]|pediatric[a-z]*)\b",
        low,
    ):
        ages_y: List[int] = []
        for m in re.finditer(r"\b(\d{1,2})\s+anni\b", low):
            ai = int(m.group(1))
            if 5 <= ai <= 22:
                ages_y.append(ai)
        proxy_y = min(ages_y) if ages_y else 8
        return (0, proxy_y, _famiglia_clinica_apr(low), nk, s)
    # Adolescenza / minorennità
    if re.search(
        r"\b(?:adolescenz[a-z]*|minor(?:en|il)[a-z]*|minorenn[a-z]*|ragazz[oi])\b",
        low,
    ):
        ages_y = []
        for m in re.finditer(r"\b(\d{1,2})\s+anni\b", low):
            ai = int(m.group(1))
            if 5 <= ai <= 22:
                ages_y.append(ai)
        proxy_y = min(ages_y) if ages_y else 14
        return (0, proxy_y, _famiglia_clinica_apr(low), nk, s)
    # Età adulta esplicita (anche senza numero)
    if re.search(r"\b(?:giovane\s+)?et[aà]\s+adult", low):
        return (1, 25 if "giovane" in low else 40, _famiglia_clinica_apr(low), nk, s)
    # Età numeriche (prendi la minima citata = primo ancoraggio temporale).
    # Include adolescenza (es. «a 17 anni») e età adulte («a circa 60 anni»).
    ages_all: List[int] = []
    for m in re.finditer(
        r"(?i)(?:a|circa|verso|all\s*['′`´]\s*età\s+di|all\s*eta\s+di|intorno\s+ai|"
        r"intorno\s+agli|verso\s+i)\s*(?:circa\s+)?(\d{1,2})\s+anni",
        low,
    ):
        ai = int(m.group(1))
        if 5 <= ai <= 105:
            ages_all.append(ai)
    for m in re.finditer(
        r"(?i)tra\s+(?:i\s+)?(\d{1,2})\s+e\s+(?:i\s+)?(\d{1,2})\s+anni",
        low,
    ):
        for g in m.groups():
            ai = int(g)
            if 5 <= ai <= 105:
                ages_all.append(ai)
    for m in re.finditer(r"\b(\d{1,2})\s+anni\b", low):
        ai = int(m.group(1))
        # Età isolate senza preposizione: solo adulti certi (evita «da 2 anni» durata)
        if 30 <= ai <= 105:
            ages_all.append(ai)
    if ages_all:
        band = 0 if min(ages_all) < 18 else 1
        return (band, min(ages_all), _famiglia_clinica_apr(low), nk, s)
    fam = _famiglia_clinica_apr(low)
    # Terapie croniche / assunzioni senza età — dopo gli eventi
    if fam >= 3 or re.search(
        r"\b(assume|in\s+trattamento|terapia\s+cronica|"
        r"monitoraggio\s+special|seguenza\s+ambulator|"
        r"prevenzione\s+primaria|prevenzione\s+cardiovascol)\b",
        low,
    ):
        return (3, 72, fam, nk, s)
    # Eventi passati non datati: famiglia clinica come sotto-ordine
    if fam <= 2 or re.search(
        r"\b(?:frattur[a-z]*|intervento|operat[a-z]*|operazion[a-z]*|trauma|incidente|"
        r"diagnosi\s+di|protes[ei]|artroscop[a-z]*|commozion[a-z]*|distorsion)\b",
        low,
    ):
        return (2, 40 + fam, fam, nk, s)
    return (2, 58, fam, nk, s)


def _famiglia_clinica_apr(low: str) -> int:
    """0 traumi/fratture/distorsioni → 1 interventi → 2 patologie → 3 terapie/bite."""
    s = low or ""
    if re.search(
        r"\b(?:bite|bruxism|digrignament|euthyrox|eutirox|levotirox|"
        r"terapia\s+farmacolog|cardioaspirin|ramipril|assume|"
        r"in\s+terapia|farmac)\w*\b",
        s,
    ):
        return 3
    if re.search(
        r"\b(?:intervent|operat|operazion|protes|artroscop|chirurg|"
        r"tiroidectom|pulizia)\w*\b",
        s,
    ):
        return 1
    if re.search(
        r"\b(?:frattur|trauma|contusion|distorsion|lesione|distacco|"
        r"commozion|incident|caduta)\w*\b",
        s,
    ):
        return 0
    if re.search(
        r"\b(?:ipertension|diabete|ipotiroid|emicran|endometrios|"
        r"artros|coxartros|patolog|comorbid|diagnosi)\w*\b",
        s,
    ):
        return 2
    return 2


def _voce_ridondante_con_testo(
    voce: str,
    contesto: str,
    *,
    min_token_ratio: float = 0.52,
) -> bool:
    """
    True se il contenuto della voce è già coperto dal testo contesto (stessa notizia,
    formulazioni diverse: «Ha subito pulizia…» vs «Pulizia artroscopica…», PSA vs Ha un PSA).

    I token generici (frattura/pregressa/trauma/…) non bastano da soli: se la voce ha
    anatomia/concetto distintivo (naso, omero, scafoide, …) deve comparire nel contesto.
    """
    if not voce or not (contesto or "").strip():
        return False
    nv = _norm_key(voce)
    nc = _norm_key(contesto)
    if len(nv) < 10:
        return False
    if len(nv) >= 18 and nv in nc:
        return True
    # Confronto su nucleo (senza incipit) + token incluso PSA e termini ≥4
    core = _nucleo_anamnestico(voce)
    if len(core) >= 14 and core in nc:
        return True
    tv = _tokens_fact(core if core else nv)
    if not tv:
        return False
    distinctive = {t for t in tv if t not in _GENERIC_FACT_OVERLAP_TOKENS}
    if distinctive and not all(t in nc for t in distinctive):
        return False
    hit = sum(1 for t in tv if t in nc)
    ratio = hit / len(tv)
    if len(tv) >= 2:
        return ratio >= min_token_ratio
    # Un solo token distintivo (es. solo «psa»): duplicato se compare già nel contesto
    only = next(iter(tv))
    return len(nv) <= 72 and only in nc and ratio >= 1.0


def _sembra_frammento_repository_meso(t: str) -> bool:
    """
    Spezzoni ASR / sintesi incollati nel repository privi di incipit referto (non sono bullet utilizzabili).
    """
    s = (t or "").strip()
    if len(s) < 10:
        return True
    low = s.lower()
    if re.match(r"^scafoide\)\s*[,.]", low):
        return True
    if re.match(r"^\)\s*[,.]?\s*(?:in\s+adolescenza|in\s+età)", low):
        return True
    if re.match(r"^i\s+è\s+stata\b", low) or re.match(r"^i\s+è\s+ stata\b", low):
        return True
    if re.match(r"^a\s+diagnosticata\b", low):
        return True
    if re.match(r"^a\s+destra\b.*calcificazione\b", low) and len(s) < 55:
        return True
    if re.match(r"^[\-,]\s*scafoide", low):
        return True
    return False


def _dedupe_head_bullets(head: str) -> str:
    """Deduplica bullet nella parte modello (anche se formulazioni diverse)."""
    if not (head or "").strip():
        return ""
    acc_ctx: List[str] = []
    out: List[str] = []
    for raw_line in head.replace("\r\n", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        mm = re.match(r"^[\s•\-\*]+\s*(.+)$", line)
        if mm:
            body = mm.group(1).strip()
            prev = " ".join(acc_ctx)
            if _voce_ridondante_con_testo(body, prev):
                continue
            acc_ctx.append(body)
            out.append(f"- {body}")
        else:
            out.append(line)
    return "\n".join(out)


_RX_PARENT_ATTUALE = re.compile(r"\(\s*attuale\s*\)", re.I)


def _ammissibile_in_anamnesi_remota_strutturata(t: str) -> bool:
    """
    Whitelist per il repository remoto: solo fatti longitudinali duri.

    Non basta che una voce sia clinica: deve essere una patologia/diagnosi definita,
    un intervento/procedura, un trauma con lesione, una terapia cronica o un reperto
    diagnostico stabile. Sintomi, problemi generici e reperti di seduta restano fuori.
    """

    low = (t or "").lower()
    if not low.strip():
        return False
    if re.search(
        r"\b(?:assume|assunzione|terapia|trattamento|farmac[oi]|cardioaspirina|"
        r"statin[ae]|metformina|antipertensiv|ipocolesterolemizzant|"
        r"bite|bruxism\w*|digrignament\w*|euthyrox|eutirox|levotirox\w*)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:intervent\w*|operazion\w*|operat\w*|chirurgic\w*|protes\w*|"
        r"artroscop\w*|meniscectom\w*|laminectom\w*|discectom\w*|appendicectom\w*|"
        r"colectom\w*|isterectom\w*|colecistectom\w*|tiroidectom\w*|coronarograf|pulizia\s+artroscopica)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:frattur\w*|distacco\s+epifisario|lussazion\w*|lesion\w*|rottur\w*|"
        r"trauma\s+cran(?:ico|io)|commozion\w*\s+cerebral|ematoma\s+(?:intra|extra)durale|"
        r"perdita\s+di\s+conoscenza|naso\s+rotto|contusion\w*|distors\w*)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:ernia\s+discale|patologia\s+discale|ernia\s+inguinale|"
        r"carcinom|neoplas|tumor|linfom)\b",
        low,
    ) and re.search(
        r"\b(?:diagnosticat|pregress|intervent|operat|chirurgic|anni\s+fa|\d{1,2}\s+anni)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:diagnosi\s+di|diagnosticat[oaie]|anamnesi\s+di|pregress[oaie])\b",
        low,
    ) and re.search(
        r"\b(?:ipertensione|ipercolesterolemia|diabete|coxartrosi|artrosi|"
        r"epicondilit[ei]|sperone\s+calcaneare|calcificazion[ei]\s+tendine[ae]?|"
        r"aumento\s+del\s+volume\s+prostatico|ipertrofia\s+prostatica|"
        r"psa\s+(?:elevato|riferito|intorno)|calcificazioni?\s+coronaric(?:a|he|o|i)|"
        r"cardiopati[ae])\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:ipertensione\s+arteriosa|ipercolesterolemia|diabete|coxartrosi|"
        r"epicondilit[ei]|sperone\s+calcaneare|calcificazion[ei]\s+tendine[ae]?|"
        r"aumento\s+del\s+volume\s+prostatico|ipertrofia\s+prostatica|"
        r"psa\s+(?:elevato|riferito|intorno)|calcificazioni?\s+coronaric(?:a|he|o|i))\b",
        low,
    ):
        return True
    if re.search(
        r"(?i)\b(?:incidente|trauma|commozion\w*|frattur\w*|distacco\s+epifisario|ematoma|"
        r"contusion\w*|lussazion\w*|lesion\w*|meniscectom\w*|artroscop\w*)\b",
        low,
    ):
        if re.search(
            r"(?i)\b(?:minorenne|\d{1,2}\s+anni|anni\s+fa|pregress|adolescenz|"
            r"giovanil|infanzia|intervent|operat|chirurgic)\b",
            low,
        ):
            return True
        if re.search(r"(?i)\b(?:sinistr[oaie]|destr[oaie]|bilaterale|\bdx\b|\bsx\b)\b", low):
            return True
    return False


def _rumore_esplicito_anamnesi_remota(t: str) -> bool:
    """Meta, piano e attualità — esclusi dalla anamnesi remota SOAP (senza whitelist repository)."""
    s = (t or "").strip()
    if not s:
        return True
    if s.lstrip().startswith("#"):
        return True
    if _RX_PARENT_ATTUALE.search(s):
        return True
    low = s.lower()
    if re.fullmatch(
        r"[\s#*\-•]*(?:anamnesi|sintomi|comorbidit[aà].*farmaci|farmaci|esami\s+citati|piano.*)",
        low,
    ):
        return True
    noise_patterns = [
        r"\banca\s+destra\b.*\b(?:da\s+(?:trattare|operare|fare)|indicazione\s+riferita)\b",
        r"\binterventi?\s+addominali\s+non\s+specificat",
        r"\bdue\s+interventi\s+al\s+ginocchio\b",
        r"\b(?:sperone\s+calcaneare|calcificazione\s+tendinea|calcificazione\s+tallonare).*\briferit[oa]\b",
        r"\b(?:nel\s+colloquio\s+attuale|oggi\s+riferisce|in\s+questa\s+sede\s+riferisce|"
        r"al\s+momento|attualmente|di\s+recente|ultimamente)\b",
        r"\bantinfiammatori\b",
        r"\bstoria\s+di\s+traumi\s+multipli\b",
        r"(?i)\bil\s+paziente\s+(?:ha|presenta)\s+(?:una\s+)?storia\s+clinica\b",
        r"(?i)\b(?:monitorare\s+risposta|rivalutare\s+(?:in\s+seduta|al\s+follow)|"
        r"confermare\s+al\s+follow|confermare\s+al\s+follow[\-\s]?up)\b",
        r"(?i)\bprecedente\s+problema\s+al\b",
        r"(?i)\b(?:citata?\s+in\s+riferimento|non\s+confermat[oa]\s+come\s+in\s+uso|"
        r"ma\s+non\s+confermat[oa])\b",
    ]
    for pat in noise_patterns:
        if re.search(pat, low):
            return True
    if "oggi" in low and re.search(r"\b(?:dolore|fastidio|problema|riferit[oa])\b", low):
        return True
    if re.search(r"\binterventi\s+ortopedici\b", low) and "storia" in low:
        return True
    if re.search(r"\babbandonat[oa]\s+l['\u2019]?\s*uso\s+del\s+motorino\b", low):
        return True
    if re.search(r"\bproblemi\s+alle\s+caviglie\s+e\s+ginocchia\b", low):
        return True
    if re.search(
        r"\briferisce\s+problemi\s+al\s+ginocchio\b.*\b(?:tendine\s+del\s+quadricipite|"
        r"sperone\s+calcaneare|calcificazione)\b",
        low,
    ):
        return True
    if re.search(
        r"\b(?:ginocchio|tallone|cavigli[ae])\b.*\b(?:infiammazione|sperone\s+calcaneare|"
        r"calcificazione)\b",
        low,
    ) and not re.search(
        r"\b(?:pregress[oaie]|in\s+passato|anni\s+fa|intervento|operat[oaie]|frattur|occasionale|tendinit)\w*",
        low,
    ):
        return True
    if re.search(r"\bfastidi\s+occasionali\b", low) and re.search(
        r"\b(schiena|collo|cervical|lomb)\b", low
    ):
        return True
    if re.search(r"(?i)\briferisce\s+(?:anche|inoltre)\b", low) and re.search(
        r"(?i)\bda\s+verificare\b", low
    ):
        return True
    return False


def _escluso_da_anamnesi_remota_per_transitorieta(t: str) -> bool:
    """
    Voci da non mostrare né accumulare in «Anamnesi remota»: sintomatologia transitoria
    o esplicitamente marcata come attuale (non fatto remoto stabilizzato).
    """
    if _rumore_esplicito_anamnesi_remota(t):
        return True
    if not _ammissibile_in_anamnesi_remota_strutturata(t):
        return True
    return False


def _strizza_narrativa_sopra_repository(head: Optional[str], bullet_bodies: List[str]) -> str:
    """
    Rimuove dalla parte «curata dal modello» paragrafi/frasi già coperti dalle bullet repository,
    per evitare due volte lo stesso quadro (narrazione + elenco).

    **Default disattivato** (`Config.CORE_ANAMNESI_STRIP_STORIA_VS_REPO_ENABLED`): la striatura
    euristica poteva cancellare quasi tutto l'estratto Step 1 valido; attivare solo se serve
    (`ANETOMY_CORE_ANAMNESI_STRIP_STORIA_VS_REPO=1`).
    """
    h = (head or "").strip()
    if not h or not bullet_bodies:
        return h
    try:
        from core.config import Config

        if not getattr(Config, "CORE_ANAMNESI_STRIP_STORIA_VS_REPO_ENABLED", False):
            return h
    except Exception:
        return h
    blob = "\n".join(bullet_bodies)
    chunks = re.split(r"\n\s*\n+", h)
    kept_blocks: List[str] = []
    for chunk in chunks:
        c = chunk.strip()
        if not c:
            continue
        if len(c) >= 50 and _voce_ridondante_con_testo(c, blob, min_token_ratio=0.36):
            continue
        sents = re.split(r"(?<=[.!?])\s+", c)
        kept_s: List[str] = []
        for sent in sents:
            s = sent.strip()
            if not s:
                continue
            if len(s) >= 55 and _voce_ridondante_con_testo(s, blob, min_token_ratio=0.40):
                continue
            drop = False
            for b in bullet_bodies:
                if len(b) < 10:
                    continue
                if _simile_fatto_anamnestico(s, b) or _voce_ridondante_con_testo(
                    s, b, min_token_ratio=0.34
                ):
                    drop = True
                    break
            if not drop:
                kept_s.append(s)
        if kept_s:
            kept_blocks.append(" ".join(kept_s))
    return "\n\n".join(kept_blocks).strip()


def rifinisci_storia_clinica_per_pdf(raw: Optional[str]) -> str:
    """
    Mantiene la parte clinica curata dal modello; sul blocco «Anamnesi remota (repository…)»
    elimina voci rumorose (ASR/sintesi) e duplicati. Dedup anche sulla parte superiore.
    """
    s = (raw or "").replace("\r\n", "\n").strip()
    if not s:
        return ""
    m = _RX_REPO_SECTION_HEADER.search(s)
    if not m:
        return _dedupe_head_bullets(s)
    head = s[: m.start()].rstrip()
    tail = s[m.end() :].strip()
    head_clean = _dedupe_head_bullets(head)
    bodies_accettati: List[str] = []
    # Contesto = narrativa sopra il repository: non ripetere in elenco ciò che è già detto lì
    for raw_line in tail.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        mm = re.match(r"^[\s•\-\*]+\s*(.+)$", line)
        body = mm.group(1).strip() if mm else line
        if _escluso_da_anamnesi_remota_per_transitorieta(body):
            continue
        if _sembra_frammento_repository_meso(body):
            continue
        if _sembra_trascrizione_asr_o_dialogo(body):
            continue
        if _voce_ridondante_con_testo(body, head_clean, min_token_ratio=0.30):
            continue
        if len(head_clean) > 80:
            dup_narrativa = False
            for chunk in re.split(r"(?<=[.;])\s+", head_clean):
                ch = (chunk or "").strip()
                if len(ch) < 55:
                    continue
                if _simile_fatto_anamnestico(body, ch):
                    dup_narrativa = True
                    break
            if dup_narrativa:
                continue
        dup_altro_bullet = False
        for alt in bodies_accettati:
            if _simile_fatto_anamnestico(body, alt):
                dup_altro_bullet = True
                break
        if dup_altro_bullet:
            continue
        bodies_accettati.append(body)
    if bodies_accettati:
        bodies_accettati.sort(key=_chiave_ordinamento_anamnesi_remota)
    bullets_out = [f"- {b}" for b in bodies_accettati]
    hdr = "**Anamnesi remota (repository paziente — dati da mantenere nel tempo):**"
    if not bodies_accettati:
        return head_clean
    head_slim = _strizza_narrativa_sopra_repository(head_clean, bodies_accettati)
    if not head_slim.strip():
        return f"{hdr}\n" + "\n".join(bullets_out)
    return f"{head_slim}\n\n{hdr}\n" + "\n".join(bullets_out)


def pulisci_storia_clinica_per_export(
    storia: Optional[str],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> str:
    """
    PDF/dashboard: narrativa + blocco «Anamnesi remota» ripuliti (dedup semantico sul repository,
    no rumore ASR laddove applicabile) e sanificazione parentesi/meta-output.

    Applica anche scrub APR (mashup header+fatti, atomi, lateralità se transcript disponibile)
    così il PDF non ripete il mashup anche se la SOAP salvata è ancora grezza.
    """
    src = storia or ""
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        src = scrub_storia_clinica_apr(
            src, transcript=transcript or "", step1_parsed=step1_parsed
        )
    except Exception:
        pass
    refined = rifinisci_storia_clinica_per_pdf(src)
    out = sanifica_testo_pdf_clinico(refined)
    try:
        from core.clinical_narrative_flow import smooth_continuous_prose

        # Non ricollassare APR già atomizzata in bullet (uno per rigo).
        # Anche header «Anamnesi…» senza ancora \n- (mash) non va flattenato:
        # lo split display/export gestisce l'atomizzazione.
        _is_apr_block = bool(
            re.search(r"(?i)^\s*anamnesi\s+patologica", out or "")
            or (out or "").count("\n-") >= 1
            or "\n-" in (out or "")[:400]
        )
        if out and not _is_apr_block and "\n-" not in out[:400] and out.count("\n-") < 2:
            out = smooth_continuous_prose(out)
    except Exception:
        pass
    return out


def _storia_subjective_finale(testo: Optional[str]) -> Optional[str]:
    """Atomizza mashup APR (1 dash = 1 evento) prima del rifinisci PDF/UI."""
    src = testo or ""
    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr

        src = scrub_storia_clinica_apr(src, transcript="")
    except Exception:
        pass
    t = rifinisci_storia_clinica_per_pdf(src)
    return t if t else None


def _sembra_trascrizione_asr_o_dialogo(t: str) -> bool:
    """
    True = testo da NON mettere nel repository (dialogo ASR / rumore evidente).
    """
    s = (t or "").strip()
    if len(s) < 12:
        return True
    low = s.lower()
    # Liste concatenate tipo ASR / bullet spezzati incollati
    if s.count(" - ") >= 2 and len(s) > 55:
        return True
    if re.search(r"\bitato\.\s+Ha\s", low):
        return True
    if "scarso beneficio" in low and len(s) > 95:
        return True
    if re.search(
        r"\b(?:descritto come infiammazione|patologica remota|gestione terapeutica attuale)\b",
        low,
    ) and len(s) > 110:
        return True
    if re.search(
        r"^(?:la valut|listico\s|intrad\s|specificare la natura|ecco di nuovo|"
        r"ale\s*,|ria\s+di\s|cco\s+epifisario|el\s+radio|ebrale\s+e|matoma\s+i|"
        r"on\s+commozione|dineo\.|scafoide\)\.|scafoide\)\s|tradurale\s+extradurale\s+è|"
        r"all'anca\s+sinistra\.\s+ha\s+subito|dineo\.\s+riferisce)\b",
        low,
    ):
        return True
    # Dialogo / seduta (non referto).
    # NB: non usare sottostringhe tipo «frattu» (matcherebbe «frattura» clinica).
    if any(
        x in low
        for x in (
            "beh naso",
            "sotto osservazione",
            "perché guardi",
            "insomma cranio",
            "non sono morto",
            "è andata bene",
            "situazioni perturbative",
            "verticalizzazione fratto",
            "passiamo nel",
            "sente ago i denti",
            "dov'è più dorsato",
            "immagino con poster",
            "cranio facciale non è",
            "ma se è stato molto forte",
        )
    ):
        return True
    # Truncazione ASR «frattu» isolata — non «frattura/fratture/fratturato».
    if re.search(r"\bfrattu\b", low):
        return True
    if re.search(r"\bc'?ha\s+un\s+perché\b", low):
        return True
    if re.search(r"\bebrale\b", low) and len(s) < 95:
        return True
    if re.search(r"\[(?:paziente|struttura|terapista|medico|operatore)", low):
        return True
    if "repository paziente" in low:
        return True
    # Non escludere il referto standard «Anamnesi patologica remota…»: serve per estrazione master.
    if "###" in s and len(s) > 40:
        return True
    if re.search(r"\bHa\s+perso\s+conoscenza\s*\?", low):
        return True
    if re.search(r"\bMa\s+questo\s+diciamo\b", low):
        return True
    if re.search(r"\b(?:nastroscopia|promozione\s+cerebrale|colpi\s+di\s+testa)\b", low):
        return True
    if s.count("?") >= 3:
        return True
    if s.count("?") >= 2 and len(s) > 90:
        return True
    if len(re.findall(r"\boltre\b", low)) >= 5:
        return True
    if len(s) > 340:
        return True
    if len(s) > 190 and s.count(",") >= 6:
        return True
    if re.search(r"\bper\s+quale\s+motivo\b", low) and "?" in s:
        return True
    if len(re.findall(r"\b(?:minorenne|eh\s*,|diciamo)\b", low)) >= 3 and len(s) > 80:
        return True
    if re.search(
        r"\b(?:allunghiamo|spingere e stendere|lettino|apertura della bocca|"
        r"io provo a chiudere|disteso pancia|vassoio)\b",
        low,
    ):
        return True
    # Sintesi lunghe multi-evento (non bullet singoli)
    if len(s) > 160 and s.count(".") >= 4 and s.count("-") >= 3:
        return True
    if len(s) > 140 and s.count(".") >= 3 and "associata a una storia" in low:
        return True
    return False


def _split_fatti_testo(testo: str) -> List[str]:
    """Spezza storia/referto in candidati fatti (bullet o frasi significative)."""
    if not (testo or "").strip():
        return []
    t = testo.replace("\r\n", "\n")
    # Bullet / elenchi
    pezzi: List[str] = []
    for line in t.split("\n"):
        line = re.sub(r"^[\s•\-\*]+", "", line).strip()
        if len(line) >= 12:
            pezzi.append(line)
    if len(pezzi) <= 1 and ";" in t:
        for chunk in t.split(";"):
            c = chunk.strip()
            if len(c) >= 12:
                pezzi.append(c)
    # Grosso blocco senza newline: spezza per punti se molto lungo
    if len(pezzi) <= 1 and len(t) > 80:
        for chunk in re.split(r"(?<=[.!?])\s+", t):
            c = chunk.strip()
            if len(c) >= 12:
                pezzi.append(c)
    out: List[str] = []
    seen: set[str] = set()
    for p in pezzi:
        k = _norm_key(p)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(p[:900])
    return out[:120]


def carica_master_dict(db, paziente_id: str) -> Dict[str, Any]:
    """Restituisce struttura `{ voci: [...] }` dal DB."""
    from core.anagrafica_access_codici import norm_codice_paziente

    pid = norm_codice_paziente(paziente_id) if paziente_id else ""
    if not pid or not db:
        return {"voci": []}
    ensure_pazienti_anamnesi_columns(db)
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT core_anamnesi_json FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
                (pid,),
            )
            row = cur.fetchone()
            raw = row[0] if row else None
        if not raw or not str(raw).strip():
            return {"voci": []}
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {"voci": []}
        voci = data.get("voci")
        if not isinstance(voci, list):
            return {"voci": []}
        clean = []
        for v in voci:
            if isinstance(v, dict) and isinstance(v.get("t"), str) and v["t"].strip():
                if _sembra_trascrizione_asr_o_dialogo(v["t"]):
                    continue
                if _sembra_frammento_repository_meso(v["t"]):
                    continue
                if _escluso_da_anamnesi_remota_per_transitorieta(v["t"]):
                    continue
                clean.append(enrich_atomo_apr(v))
        # Ordine di store: niente sort cronologico (evita reshuffle a ogni load)
        out_v = compatta_voci_master_per_similarita(clean)[:MAX_VOCI_MASTER]
        out: Dict[str, Any] = {"voci": out_v}
        conf = data.get("conferme_lateralita")
        if isinstance(conf, list):
            out["conferme_lateralita"] = conf
        # Memoria strutturata stabile (traumi/chirurgia/patologie/farmaci)
        ms = data.get("memoria_stabile")
        if isinstance(ms, dict):
            out["memoria_stabile"] = ms
        return out
    except Exception:
        return {"voci": []}


def salva_master_dict(db, paziente_id: str, data: Dict[str, Any]) -> None:
    from core.anagrafica_access_codici import norm_codice_paziente

    pid = norm_codice_paziente(paziente_id) if paziente_id else ""
    if not pid or not db:
        return
    ensure_pazienti_anamnesi_columns(db)
    voci = data.get("voci") if isinstance(data, dict) else []
    if not isinstance(voci, list):
        voci = []
    slim: Dict[str, Any] = {"voci": voci[:MAX_VOCI_MASTER]}
    # Chiavi assenti: preserva da riga esistente (prune voci non deve cancellare memoria).
    # Chiave presente (anche dict vuoto): persisti esplicitamente.
    conf = data.get("conferme_lateralita") if isinstance(data, dict) else None
    if isinstance(data, dict) and "conferme_lateralita" in data:
        if isinstance(conf, list) and conf:
            slim["conferme_lateralita"] = conf
    ms = data.get("memoria_stabile") if isinstance(data, dict) else None
    if isinstance(data, dict) and "memoria_stabile" in data:
        if isinstance(ms, dict):
            slim["memoria_stabile"] = ms
    if (
        isinstance(data, dict)
        and ("memoria_stabile" not in data or "conferme_lateralita" not in data)
    ):
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT core_anamnesi_json FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
                    (pid,),
                )
                row = cur.fetchone()
            if row and row[0] and str(row[0]).strip():
                old = json.loads(row[0])
                if isinstance(old, dict):
                    if "memoria_stabile" not in slim and isinstance(
                        old.get("memoria_stabile"), dict
                    ):
                        slim["memoria_stabile"] = old["memoria_stabile"]
                    if "conferme_lateralita" not in slim and isinstance(
                        old.get("conferme_lateralita"), list
                    ):
                        slim["conferme_lateralita"] = old["conferme_lateralita"]
        except Exception:
            pass
    blob = json.dumps(slim, ensure_ascii=False)
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE pazienti SET core_anamnesi_json = ? WHERE id = ? AND data_eliminazione IS NULL",
                (blob, pid),
            )
            conn.commit()
    except Exception as e:
        try:
            print(f"[WARN] salva_master_dict fallito per paziente {pid}: {e}")
        except Exception:
            pass


def ensure_pazienti_anamnesi_columns(db) -> None:
    """
    Garantisce colonne pazienti usate da master/memoria.

    ``init_main_db()`` crea una tabella pazienti minimale; ``data_eliminazione``,
    ``anamnesi_persistente`` e ``core_anamnesi_json`` arrivano da PazienteModel /
    migrazioni. SELECT/UPDATE con ``data_eliminazione IS NULL`` falliscono
    silenziosamente se la colonna manca — qui le aggiungiamo on-demand.
    """
    if not db:
        return
    needed = (
        ("core_anamnesi_json", "TEXT"),
        ("data_eliminazione", "TEXT"),
        ("anamnesi_persistente", "TEXT"),
    )
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(pazienti)")
            cols = {r[1] for r in cur.fetchall()}
            changed = False
            for name, sql_type in needed:
                if name not in cols:
                    cur.execute(f"ALTER TABLE pazienti ADD COLUMN {name} {sql_type}")
                    changed = True
            if changed:
                conn.commit()
    except Exception:
        pass


def ensure_core_anamnesi_column(db) -> None:
    """Compat: alias di ``ensure_pazienti_anamnesi_columns``."""
    ensure_pazienti_anamnesi_columns(db)


def compatta_voci_master_per_similarita(voci: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Unifica voci con lo stesso contenuto clinico (chiavi `_norm_key` diverse per varianti ASR)."""
    out: List[Dict[str, Any]] = []
    for v in voci:
        if not isinstance(v, dict):
            continue
        t = str(v.get("t") or "").strip()
        if not t:
            continue
        hit: Optional[int] = None
        for i, w in enumerate(out):
            tw = str(w.get("t") or "").strip()
            if tw and _simile_fatto_anamnestico(t, tw):
                hit = i
                break
        if hit is None:
            nv = dict(v)
            nv["t"] = t[:900]
            nk = _norm_key(t)
            if nk:
                nv["k"] = nk
            out.append(nv)
        else:
            tw = str(out[hit].get("t") or "")
            if len(t) > len(tw):
                nv = dict(out[hit])
                nv["t"] = t[:900]
                nk = _norm_key(t)
                if nk:
                    nv["k"] = nk
                out[hit] = nv
    return out


def merge_voci_master(
    master: Dict[str, Any],
    nuovi_fatti: List[str],
    analisi_id: Optional[Any] = None,
    *,
    preserve_order: bool = True,
    source: str = "analisi",
) -> Dict[str, Any]:
    """
    Merge non distruttivo: aggiunge/aggiorna atomi per fatto clinico (dedup semantico).
    Ordine di store preservato (niente reshuffle cronologico a ogni save).
    """
    voci_in = master.get("voci") if isinstance(master, dict) else []
    if not isinstance(voci_in, list):
        voci_in = []
    by_k: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for v in voci_in:
        if not isinstance(v, dict):
            continue
        t = str(v.get("t") or "").strip()
        if not t or _sembra_trascrizione_asr_o_dialogo(t):
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(t):
            continue
        if _sembra_frammento_repository_meso(t):
            continue
        enriched = enrich_atomo_apr(v, analisi_id=None, source=str(v.get("source") or "persistito"))
        k = str(enriched.get("k") or "") or _norm_key(t)
        if k not in by_k:
            by_k[k] = enriched
            order.append(k)
        else:
            cur = by_k[k]
            if cur.get("locked"):
                continue
            if len(t) > len(str(cur.get("t") or "")):
                nv = dict(cur)
                nv["t"] = t[:900]
                by_k[k] = enrich_atomo_apr(nv, source=str(cur.get("source") or ""))
    src_tag = str(analisi_id) if analisi_id is not None else ""
    fatti_atomici: List[str] = []
    try:
        from core.soap_extract_quality import _ripulisci_atomo_apr, _spezza_atomi_apr

        for fact in nuovi_fatti:
            tt0 = str(fact or "").strip()
            if len(tt0) < 12:
                continue
            pieces = _spezza_atomi_apr(tt0) or [tt0]
            for p in pieces:
                cleaned = (_ripulisci_atomo_apr(p) or p).strip()
                if len(cleaned) >= 12:
                    fatti_atomici.append(cleaned)
    except Exception:
        fatti_atomici = [str(f).strip() for f in (nuovi_fatti or []) if str(f or "").strip()]

    for fact in fatti_atomici:
        tt = fact.strip()
        if len(tt) < 12 or _sembra_trascrizione_asr_o_dialogo(tt):
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(tt):
            continue
        if _sembra_frammento_repository_meso(tt):
            continue
        # Dedup semantico vs chiavi già presenti (non solo exact k)
        hit_k: Optional[str] = None
        for ek, ev in by_k.items():
            tv = str(ev.get("t") or "").strip()
            if tv and _simile_fatto_anamnestico(tt, tv):
                hit_k = ek
                break
        if hit_k is None:
            k = _norm_key(tt)
            if not k:
                continue
            row = enrich_atomo_apr(
                {"t": tt[:900], "k": k},
                analisi_id=analisi_id,
                source=source,
            )
            by_k[k] = row
            order.append(k)
        else:
            cur = by_k[hit_k]
            if cur.get("locked"):
                continue
            if len(tt) > len(str(cur.get("t") or "")):
                cur["t"] = tt[:900]
            if src_tag:
                cur["src"] = src_tag
                cur["updated_src"] = src_tag
                if not str(cur.get("created_src") or "").strip():
                    cur["created_src"] = src_tag
            by_k[hit_k] = enrich_atomo_apr(cur, analisi_id=analisi_id, source=source)
    out_voci = compatta_voci_master_per_similarita([by_k[k] for k in order if k in by_k])
    # Enrich ids after compact; preserve order — no chronological reshuffle
    out_voci = [
        enrich_atomo_apr(v, analisi_id=None, source=str((v or {}).get("source") or source))
        for v in out_voci
        if isinstance(v, dict)
    ]
    if not preserve_order:
        out_voci.sort(
            key=lambda v: _chiave_ordinamento_anamnesi_remota(str((v or {}).get("t") or ""))
        )
    # Preserve other master keys
    out: Dict[str, Any] = {"voci": out_voci[:MAX_VOCI_MASTER]}
    if isinstance(master, dict):
        if isinstance(master.get("memoria_stabile"), dict):
            out["memoria_stabile"] = master["memoria_stabile"]
        if isinstance(master.get("conferme_lateralita"), list):
            out["conferme_lateralita"] = master["conferme_lateralita"]
    return out


def rimuovi_voci_master_da_analisi(
    db,
    paziente_id: str,
    analisi_id: Any,
    *,
    fatti_soap: Optional[List[str]] = None,
) -> int:
    """
    Tolgie dal repository Core Anamnesis le voci etichettate con ``src`` = analisi eliminata.

    Se ``fatti_soap`` è passato, rimuove anche voci **senza** ``src`` simili a quei fatti
    (overlay tipico quando il merge non aveva etichettato la fonte).
    """
    if not db or not paziente_id or analisi_id is None:
        return 0
    try:
        from core.config import Config

        if not getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True):
            return 0
    except Exception:
        pass
    src_tag = str(analisi_id).strip()
    if not src_tag:
        return 0
    fatti_ref = [
        str(x).strip()
        for x in (fatti_soap or [])
        if str(x or "").strip() and len(str(x).strip()) >= 12
    ]
    try:
        master = carica_master_dict(db, paziente_id)
        voci = master.get("voci") if isinstance(master, dict) else None
        if not isinstance(voci, list) or not voci:
            return 0
        kept: List[Dict[str, Any]] = []
        removed = 0
        for v in voci:
            if not isinstance(v, dict):
                continue
            src = str(v.get("src") or "").strip()
            testo = str(v.get("t") or "").strip()
            if src == src_tag:
                removed += 1
                continue
            if not src and fatti_ref and testo:
                if any(_simile_fatto_anamnestico(testo, f) for f in fatti_ref):
                    removed += 1
                    continue
            kept.append(v)
        if removed:
            # Mantieni memoria_stabile / conferme: solo le voci vengono ripulite.
            out_master: Dict[str, Any] = {"voci": kept[:MAX_VOCI_MASTER]}
            ms = master.get("memoria_stabile") if isinstance(master, dict) else None
            if isinstance(ms, dict):
                out_master["memoria_stabile"] = ms
            conf = master.get("conferme_lateralita") if isinstance(master, dict) else None
            if isinstance(conf, list) and conf:
                out_master["conferme_lateralita"] = conf
            salva_master_dict(db, paziente_id, out_master)
        return removed
    except Exception:
        return 0


def svuota_core_anamnesi_paziente(db, paziente_id: str) -> bool:
    """Azzera ``core_anamnesi_json`` del paziente (repository derivato dalle analisi)."""
    if not db or not paziente_id:
        return False
    try:
        ensure_pazienti_anamnesi_columns(db)
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE pazienti SET core_anamnesi_json = NULL WHERE id = ?",
                (str(paziente_id),),
            )
            conn.commit()
        return True
    except Exception:
        return False


def conta_analisi_paziente(db, paziente_id: str) -> int:
    if not db or not paziente_id:
        return 0
    try:
        with db.get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM analisi WHERE paziente_id = ?",
                (str(paziente_id),),
            ).fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def pulisci_repository_dopo_elimina_analisi(
    db,
    paziente_id: str,
    *,
    analisi_ids: Optional[List[Any]] = None,
    fatti_per_analisi: Optional[Dict[Any, List[str]]] = None,
) -> Dict[str, int]:
    """
    Dopo eliminazione analisi: prune repository per ``src`` (+ fatti SOAP) e,
    se il paziente non ha più analisi, svuota l'intero Core Anamnesi.
    Inoltre **ricostruisce** la memoria stabile dalle sole SOAP residue
    (evita residui di prosa mashup di analisi cancellate).
    """
    out = {"rimossi": 0, "svuotato": 0, "memoria_ricostruita": 0}
    if not db or not paziente_id:
        return out
    fatti_map = fatti_per_analisi or {}
    for aid in analisi_ids or []:
        out["rimossi"] += rimuovi_voci_master_da_analisi(
            db,
            str(paziente_id),
            aid,
            fatti_soap=fatti_map.get(aid) or fatti_map.get(str(aid)),
        )
    if conta_analisi_paziente(db, str(paziente_id)) == 0:
        if svuota_core_anamnesi_paziente(db, str(paziente_id)):
            out["svuotato"] = 1
        try:
            from core.memoria_anamnestica_paziente import salva_memoria_stabile

            # Svuota memoria_stabile + anamnesi_persistente (sync=True)
            salva_memoria_stabile(
                db,
                str(paziente_id),
                {"anamnesi_remota": [], "comorbidita": [], "esami": []},
            )
            out["memoria_ricostruita"] = 1
        except Exception:
            pass
    else:
        try:
            from core.memoria_anamnestica_paziente import (
                ricostruisci_memoria_stabile_da_analisi_residue,
            )

            # Solo fatti APR dalle SOAP residue (scrubbate) + sync anamnesi_persistente
            ricostruisci_memoria_stabile_da_analisi_residue(db, str(paziente_id))
            out["memoria_ricostruita"] = 1
        except Exception:
            pass
    return out


def estrai_fatti_da_testo_colloquio(testo: str) -> List[str]:
    """
    Estrae finestre di testo attorno a marcatori anamnestici nel transcript (backup ASR).

    Serve quando il modello omette un fatto in `storia_clinica`: il Master non può recuperarlo
    se alimentiamo solo dalla SOAP. Qui si usa il colloquio grezzo/anonimizzato salvato su `colloqui`.
    """
    if not (testo or "").strip():
        return []
    flat = re.sub(r"\s+", " ", testo.replace("\r\n", "\n")).strip()
    if len(flat) < 25:
        return []
    # Marcatori forti (traumi, interventi, patologie stabili) — ampia tolleranza ASR italiano
    rx_kw = re.compile(
        r"(?:frattur[aei]?|distacc[oi]|spaccatur|testa\s+dell\s*['′\"]?\s*omero|testa\s+dell\s*omero|"
        r"l\s*['′\"]?\s*omero|\bomero\b.{0,48}\bsinistr|\bomero\s+sinistr|polso\s+sinistr|scafoide|epifisi.{0,24}radio|coxartros|"
        r"protesi\s+d['\u2019]?\s*anca|artroscop|commozion\s+cerebral|frattura\s+del\s+naso|"
        r"incidente\s+con\s+la\s+macchina|trauma\s+cran|ematoma\s+intradur|"
        r"sperone\s+calcane|epicondilit)",
        re.I,
    )
    seen: set[str] = set()
    out: List[str] = []
    for m in rx_kw.finditer(flat):
        start = max(0, m.start() - 88)
        end = min(len(flat), m.end() + 88)
        snippet = flat[start:end].strip()
        if len(snippet) < 22:
            continue
        snippet = snippet[:280]
        # Escludi spezzoni chiaramente procedurali / lettino (riduce rumore)
        if re.search(
            r"\b(allunghiamo|spingere e stendere|disteso pancia|mi siedo qua|"
            r"pianta del piede verso il soffitto|vassoio)\b",
            snippet,
            re.I,
        ):
            continue
        if _sembra_trascrizione_asr_o_dialogo(snippet):
            continue
        k = _norm_key(snippet)
        if len(k) < 14 or k in seen:
            continue
        seen.add(k)
        out.append(snippet[:280])
        if len(out) >= 120:
            break
    return out


def estrai_fatti_atomici_anamnesi_da_testo(testo: str) -> List[str]:
    """Fatti anamnestici duri da Step 1 atomico, sicuri anche con ASR rumoroso."""

    if not (testo or "").strip():
        return []
    try:
        from core.clinical_pipeline_step1 import extract_atomic_rule_facts
    except Exception:
        return []
    allowed_categories = {"anamnesi_remota", "trauma", "intervento", "farmaco", "fattore_rischio"}
    out: List[str] = []
    seen: set[str] = set()
    for fact in extract_atomic_rule_facts(testo):
        if fact.category not in allowed_categories:
            continue
        label = (fact.label or "").strip()
        if not label:
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(label):
            continue
        k = _norm_key(label)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(label)
    return out


def alimenta_master_da_testo_colloquio(
    db,
    paziente_id: str,
    colloquio_id: Any,
    analisi_id: Optional[Any] = None,
) -> None:
    """Aggiorna il Master con fatti ricavati dal testo del colloquio (non dalla sola SOAP)."""
    include_legacy_windows = False
    try:
        from core.config import Config

        if not getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True):
            return
        include_legacy_windows = getattr(Config, "CORE_ANAMNESI_FROM_TRANSCRIPT_ENABLED", False)
    except Exception:
        pass
    if not db or not paziente_id or colloquio_id is None or colloquio_id == "":
        return
    try:
        text = ""
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT testo_colloquio FROM colloqui WHERE id = ? AND testo_colloquio IS NOT NULL",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if row and row[0]:
                text = str(row[0])
        fatti = estrai_fatti_atomici_anamnesi_da_testo(text)
        if include_legacy_windows:
            fatti.extend(estrai_fatti_da_testo_colloquio(text))
        if not fatti:
            return
        baseline = raccogli_fatti_operatore_autorevoli_paziente(db, paziente_id)
        if baseline:
            fatti = [f for f in fatti if not voce_conflitto_con_baseline(f, baseline)]
        if not fatti:
            return
        cur_m = carica_master_dict(db, paziente_id)
        merged = merge_voci_master(cur_m, fatti, analisi_id=analisi_id)
        salva_master_dict(db, paziente_id, merged)
    except Exception:
        pass


def estrai_fatti_da_soap(soap: Any) -> List[str]:
    """Estrae candidati dalla SOAP per alimentare il Master."""
    if not isinstance(soap, dict):
        return []
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except (json.JSONDecodeError, TypeError):
            sub = {}
    if not isinstance(sub, dict):
        return []
    pezzi: List[str] = []
    sc = sub.get("storia_clinica")
    if isinstance(sc, str) and sc.strip():
        pezzi.extend(_split_fatti_testo(_strip_blocchi_repository_iniettati(sc)))
    ds = sub.get("descrizione_sintomi")
    # Opzionale: prime righe molto «anamnestiche» — solo se marcatori
    if isinstance(ds, str) and re.search(
        r"\b(frattur|intervent|operat|trauma|anno\s+\d|anni\s+fa|sempre\s+avuto)\b",
        ds,
        re.I,
    ):
        pezzi.extend(_split_fatti_testo(ds)[:15])
    return [p for p in pezzi if not _sembra_trascrizione_asr_o_dialogo(p) and not _sembra_frammento_repository_meso(p)]


def applica_core_anamnesi_a_subjective(db, paziente_id: str, soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Source of truth APR: rende ``storia_clinica`` dagli atomi core del paziente
    (+ solo nuovi fatti stabili della seduta corrente), per qualsiasi tipo seduta.

    Quarantena: no-op se ``ANAMNESIS_LEGACY_WRITERS=0`` (vedi
    ``core/anamnesis_quarantine.py``). Rispetta lock operatore. Non mescola
    sintomi acuti S. Non reshuffle distruttivo.
    """
    if not isinstance(soap, dict) or not paziente_id:
        return soap
    try:
        from core.anamnesis_quarantine import (
            anamnesis_legacy_writers_enabled,
            log_anamnesis_quarantine_skip,
        )

        if not anamnesis_legacy_writers_enabled():
            log_anamnesis_quarantine_skip("applica_core_anamnesi_a_subjective")
            return soap
    except Exception:
        pass
    sub = soap.get("subjective")
    if sub is None:
        soap["subjective"] = {}
        sub = soap["subjective"]
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except (json.JSONDecodeError, TypeError):
            sub = {}
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    storia_raw = str(sub.get("storia_clinica") or "").strip()
    storia = _strip_blocchi_repository_iniettati(storia_raw)

    master_on = True
    inject = True
    try:
        from core.config import Config

        master_on = getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True)
        inject = getattr(Config, "CORE_ANAMNESI_INJECT_STORIA_ENABLED", True)
    except Exception:
        pass

    if not master_on:
        sub["storia_clinica"] = _storia_subjective_finale(storia)
        soap["subjective"] = sub
        return soap

    # Lock operatore su APR: non riscrivere storia curata a mano
    if sub.get("storia_clinica_operatore"):
        sub["storia_clinica"] = _storia_subjective_finale(storia)
        soap["subjective"] = sub
        return soap

    if not inject:
        sub["storia_clinica"] = _storia_subjective_finale(storia)
        soap["subjective"] = sub
        return soap

    master = carica_master_dict(db, paziente_id)
    voci = master.get("voci") if isinstance(master.get("voci"), list) else []
    # Se core vuoto: lascia storia LLM/scrub; il save popolerà il core
    if not voci:
        finale = _storia_subjective_finale(storia)
        if finale and str(finale).strip():
            sub["storia_clinica"] = finale
        elif str(storia or "").strip():
            sub["storia_clinica"] = str(storia).strip()
        else:
            sub["storia_clinica"] = finale
        soap["subjective"] = sub
        return soap

    baseline_ops = raccogli_fatti_operatore_autorevoli_paziente(db, paziente_id)
    if baseline_ops:
        voci = [
            v
            for v in voci
            if isinstance(v, dict)
            and not voce_conflitto_con_baseline(str(v.get("t") or ""), baseline_ops)
        ]

    composed, changed = compone_storia_apr_da_core(
        storia, voci, include_nuovi_da_seduta=True
    )
    # Anti-wipe: non sostituire una storia LLM/seduta non vuota con None/vuoto
    # (finale può collassare se repository/ASR filtra tutto).
    if changed or composed:
        finale = _storia_subjective_finale(composed)
        if finale and str(finale).strip():
            sub["storia_clinica"] = finale
            sub["apr_core_authoritative"] = True
        elif str(storia or "").strip():
            kept = _storia_subjective_finale(storia)
            sub["storia_clinica"] = (
                kept if (kept and str(kept).strip()) else str(storia).strip()
            )
        else:
            sub["storia_clinica"] = finale
    else:
        sub["storia_clinica"] = _storia_subjective_finale(storia)
    soap["subjective"] = sub
    return soap


def aggiorna_repository_dopo_salvataggio_analisi(
    db,
    paziente_id: str,
    soap: Any,
    analisi_id: Optional[Any],
    colloquio_id: Optional[Any] = None,
) -> None:
    """Dopo salvataggio analisi: unisce fatti APR stabili dalla SOAP nel core (merge-only)."""
    try:
        from core.soap_to_step1_operatore import soap_ha_lock_operatore

        if soap_ha_lock_operatore(soap):
            sincronizza_master_da_soap_operatore(db, paziente_id, soap, analisi_id=analisi_id)
            return
    except Exception:
        pass
    try:
        from core.config import Config

        if not getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True):
            return
    except Exception:
        pass
    if not db or not paziente_id:
        return
    include_transcript = True
    try:
        from core.config import Config

        include_transcript = getattr(Config, "CORE_ANAMNESI_FROM_TRANSCRIPT_ENABLED", False)
    except Exception:
        pass
    fatti: List[str] = []
    fatti.extend(estrai_fatti_da_soap(soap))
    # Atomizza APR dalla storia (solo stabili) per evitare mashup in core
    try:
        if isinstance(soap, dict):
            sub = soap.get("subjective")
            if isinstance(sub, dict):
                sc = str(sub.get("storia_clinica") or "")
                fatti.extend(_nuovi_atomi_stabili_da_storia(sc, []))
    except Exception:
        pass
    if (
        include_transcript
        and colloquio_id is not None
        and colloquio_id != ""
    ):
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT testo_colloquio FROM colloqui WHERE id = ? AND testo_colloquio IS NOT NULL",
                    (colloquio_id,),
                )
                row = cur.fetchone()
                blob = str(row[0]) if row and row[0] else ""
            if blob.strip():
                fatti.extend(estrai_fatti_da_testo_colloquio(blob))
        except Exception:
            pass
    # Dedup + filtro acuti
    fatti_clean: List[str] = []
    for f in fatti:
        tt = str(f or "").strip()
        if len(tt) < 12:
            continue
        if _escluso_da_anamnesi_remota_per_transitorieta(tt):
            continue
        if any(_simile_fatto_anamnestico(tt, x) for x in fatti_clean):
            for i, x in enumerate(fatti_clean):
                if _simile_fatto_anamnestico(tt, x) and len(tt) > len(x):
                    fatti_clean[i] = tt
            continue
        fatti_clean.append(tt)
    if not fatti_clean:
        return
    cur = carica_master_dict(db, paziente_id)
    merged = merge_voci_master(
        cur, fatti_clean, analisi_id=analisi_id, preserve_order=True, source="analisi"
    )
    salva_master_dict(db, paziente_id, merged)
