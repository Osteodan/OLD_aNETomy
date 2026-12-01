# -*- coding: utf-8 -*-
"""
Raggruppamento codici ICD/ICF per il PDF: più righe sullo stesso distretto anatomico
(es. cervicale) → un unico paragrafo descrittivo (referto leggibile, meno ripetizioni).

Etichetta Tipo: voci P3 (fonte esame/ICF terapista) → «Esame (O)», non «Attuale»
(sintomo paziente). Allineato a separazione P1↔O in ``codici_distribuzione_regole``.

Non modifica i dati salvati in analisi; è solo presentazione in dashboard PDF.
"""
from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional, Tuple


def _blob_testo_codice(c: Dict[str, Any]) -> str:
    return " ".join(
        str(x or "")
        for x in (
            c.get("condizione"),
            c.get("descrizione_codice"),
            c.get("descrizione"),
            c.get("motivazione"),
            c.get("localizzazione_distretto"),
        )
    )


def _blob_titolo_e_sede(c: Dict[str, Any]) -> str:
    """Titolo WHO + sede esplicita (senza motivazione narrativa)."""
    return " ".join(
        str(x or "")
        for x in (
            c.get("condizione"),
            c.get("descrizione_codice"),
            c.get("descrizione"),
            c.get("localizzazione_distretto"),
            c.get("distretto_icf"),
        )
    )


def _regione_da_blob(blob: str) -> str:
    if not blob or not str(blob).strip():
        return ""
    t = str(blob).lower()
    # Strip ginecologico «cervicitis/cervix» prima del match MSK «cervic»
    try:
        from core.codici_mapping_anatomia import _RX_CERVIX_GYN_TOKEN

        t = _RX_CERVIX_GYN_TOKEN.sub(" ", t)
    except Exception:
        pass
    mapping = {
        "ginocchio": "ginocchio",
        "anca": "anca",
        "spalla": "spalla",
        "gomito": "gomito",
        "polso": "polso",
        "mano": "mano",
        "caviglia": "caviglia",
        "piede": "piede",
        "achille": "achille",
        "gamba": "gamba",
        "coscia": "coscia",
        "lomb": "lombare",
        "rachide": "rachide",
        "cervic": "cervicale",
        "dors": "dorsale",
        "atm": "atm",
        "mandib": "atm",
        "torace": "torace",
        "costol": "torace",
        "bacino": "bacino",
        "pelvi": "bacino",
    }
    for k, v in mapping.items():
        if k in t:
            return v
    return ""


def regione_anatomica_key(codice: Dict[str, Any]) -> str:
    """
    Chiave interna omogenea (es. «lombare», «cervicale») da testo condizione/descrizione.
    Allineato alla logica conservativa usata in ``models.analisi.AnalisiModel._estrai_regione_anatomica_key``.

    Preferisci sede esplicita (``distretto_icf`` / ``regione_anatomica`` / localizzazione)
    prima del blob motivazione: evita che un B710 lombare finisca sotto «Piede» solo perché
    la motivazione cita anche carico sul piede.

    Titoli non-MSK (GI/gyn/GU): non ereditano distretto dalla sola motivazione
    (evita IBS/cervicitis → «Rachide cervicale»).
    """
    if not isinstance(codice, dict):
        return ""
    try:
        from core.codici_mapping_anatomia import famiglia_non_msk_titolo

        if famiglia_non_msk_titolo(codice):
            return _regione_da_blob(_blob_titolo_e_sede(codice))
    except Exception:
        pass
    # Sede strutturata: priorità su motivazione narrativa multi-distretto.
    for fld in ("distretto_icf", "regione_anatomica", "localizzazione_distretto"):
        explicit = _regione_da_blob(str(codice.get(fld) or ""))
        if explicit:
            return explicit
    return _regione_da_blob(_blob_testo_codice(codice))


def etichetta_distretto_pdf(key: str) -> str:
    if not key:
        return ""
    titoli = {
        "lombare": "Rachide lombare",
        "cervicale": "Rachide cervicale",
        "dorsale": "Rachide dorsale",
        "rachide": "Rachide",
        "atm": "ATM / mandibola",
        "bacino": "Bacino",
        "torace": "Torace",
        "ginocchio": "Ginocchio",
        "anca": "Anca",
        "spalla": "Spalla",
        "gomito": "Gomito",
        "polso": "Polso",
        "mano": "Mano",
        "caviglia": "Caviglia",
        "piede": "Piede",
        "achille": "Tendine di Achille",
        "gamba": "Gamba",
        "coscia": "Coscia",
    }
    return titoli.get(key, key.replace("_", " ").title())


def raggruppa_codici_standard_pdf(codici: List[Any]) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """
    Ordine preservato: prima occorrenza di una regione apre il bucket;
    codici senza regione restano un gruppo per voce (titolo vuoto = rendering «classico» su una riga).
    """
    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    bucket_merge: Dict[str, List[Dict[str, Any]]] = {}
    bucket_order: List[str] = []

    for c in codici:
        if not isinstance(c, dict):
            continue
        rk = regione_anatomica_key(c)
        if rk:
            if rk not in bucket_merge:
                bucket_merge[rk] = []
                bucket_order.append(rk)
            bucket_merge[rk].append(c)
        else:
            out.append(("", [c]))

    for rk in bucket_order:
        rows = bucket_merge.get(rk) or []
        if not rows:
            continue
        label = etichetta_distretto_pdf(rk)
        out.append((label, rows))
    return out


_RE_HTML_PARA = re.compile(r"</?para>", re.I)


def normalizza_frammento_paragrafo_pdf(html_frag: str) -> str:
    s = (html_frag or "").strip()
    s = _RE_HTML_PARA.sub("", s)
    return s


_RE_ICD_IN_COND = re.compile(
    r"(?i)\(([A-Z]\d{2}(?:\.\d+)?|ICF[^)]*)\)"
)


def _codice_display(codice: Dict[str, Any], *, sportiva: bool) -> str:
    if sportiva:
        raw = (
            codice.get("codice_icd11")
            or codice.get("codice_osics")
            or codice.get("codice_icd")
            or codice.get("codice")
        )
    else:
        raw = (
            codice.get("codice_icd11")
            or codice.get("codice_osics")
            or codice.get("codice_icd")
            or codice.get("codice")
        )
    val = str(raw or "").strip()
    if val and val.upper() not in ("N/D", "ND", "N/A", "—", "-"):
        return val
    cond = str(codice.get("condizione") or codice.get("descrizione") or "")
    m = _RE_ICD_IN_COND.search(cond)
    if m:
        return m.group(1).strip()
    desc = str(codice.get("descrizione_codice") or "").strip()
    if desc and len(desc) <= 24 and re.match(r"(?i)^[A-Z]\d", desc):
        return desc
    return ""


def _vas_numerico(val: Any) -> Optional[float]:
    try:
        if val is None or val == "" or str(val).strip().upper() in ("N/D", "ND", "NA"):
            return None
        return float(str(val).replace(",", ".").split("/")[0].strip())
    except (TypeError, ValueError):
        return None


def _is_pregresso_vas0(codice: Dict[str, Any]) -> bool:
    tipo = str(codice.get("tipo") or "").strip().lower()
    if tipo not in ("pregresso", "anamnesi", "remoto", "baseline"):
        return False
    vas = _vas_numerico(codice.get("vas_condizione"))
    return vas is not None and vas <= 0


def partiziona_codici_pdf_attuali_vs_remoti(
    codici: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Attuali / clinicamente attivi vs pregressi VAS=0 (anamnesi remota PDF)."""
    attuali: List[Dict[str, Any]] = []
    remoti: List[Dict[str, Any]] = []
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        if _is_pregresso_vas0(c):
            remoti.append(c)
        else:
            attuali.append(c)
    return attuali, remoti


def conteggi_codici_pdf_partizione(
    codici: List[Any],
) -> Dict[str, int]:
    """
    Conteggi allineati pagina Codici ↔ SOAP/PDF.

    ``totali`` = voci dict valide; ``seduta`` = non pregresso-VAS0;
    ``remoti`` = pregresso VAS≤0; ``blocchi_seduta`` = gruppi distretto
    dopo ``raggruppa_codici_standard_pdf`` (può essere < seduta).
    """
    rows = [c for c in (codici or []) if isinstance(c, dict)]
    att, rem = partiziona_codici_pdf_attuali_vs_remoti(rows)
    gruppi = raggruppa_codici_standard_pdf(att)
    return {
        "totali": len(rows),
        "seduta": len(att),
        "remoti": len(rem),
        "blocchi_seduta": len(gruppi),
    }


def testo_riepilogo_conteggi_codici_pdf(conteggi: Dict[str, int]) -> str:
    """Es. «8 totali · 5 seduta · 3 remoti»."""
    n_tot = int(conteggi.get("totali") or 0)
    n_sed = int(conteggi.get("seduta") or 0)
    n_rem = int(conteggi.get("remoti") or 0)
    return f"{n_tot} totali · {n_sed} seduta · {n_rem} remoti"


def caption_organizzazione_codici_pdf(conteggi: Dict[str, int]) -> str:
    """Caption sotto il titolo CLASSIFICAZIONE: spiega partizione ≠ elenco piatto."""
    riep = testo_riepilogo_conteggi_codici_pdf(conteggi)
    n_blocchi = int(conteggi.get("blocchi_seduta") or 0)
    n_sed = int(conteggi.get("seduta") or 0)
    extra = ""
    if n_sed > 0 and n_blocchi > 0 and n_blocchi < n_sed:
        extra = (
            f" Nella sezione seduta i {n_sed} codici sono raggruppati in "
            f"{n_blocchi} blocchi per distretto (non è un elenco 1 riga = 1 codice)."
        )
    return (
        f"Conteggi: {riep}. "
        "«Codici clinici» = solo seduta (attuali / clinicamente attivi); "
        "i pregressi a VAS 0 sono in «Anamnesi remota — codici». "
        "Non confrontare il solo blocco seduta col totale della pagina Codici."
        f"{extra}"
    )


def titolo_sezione_codici_clinici_pdf(conteggi: Dict[str, int]) -> str:
    """Titolo con conteggio esplicito (seduta di totali)."""
    n_sed = int(conteggi.get("seduta") or 0)
    n_tot = int(conteggi.get("totali") or 0)
    return f"Codici clinici — seduta ({n_sed} di {n_tot})"


def titolo_sezione_anamnesi_remota_codici_pdf(conteggi: Dict[str, int]) -> str:
    """Titolo allineato a Storia clinica (anamnesi remota) + conteggio remoti."""
    n_rem = int(conteggi.get("remoti") or 0)
    n_tot = int(conteggi.get("totali") or 0)
    return f"Anamnesi remota — codici ({n_rem} di {n_tot})"


def caption_sezione_codici_clinici_pdf(conteggi: Dict[str, int]) -> str:
    n_sed = int(conteggi.get("seduta") or 0)
    n_rem = int(conteggi.get("remoti") or 0)
    n_blocchi = int(conteggi.get("blocchi_seduta") or 0)
    bits = [
        f"Solo sintomi e rilievi della seduta attuale ({n_sed} voci).",
        "Non è l’elenco completo della pagina Codici.",
    ]
    if n_rem:
        bits.append(f"I {n_rem} pregressi a VAS 0 sono sotto in Anamnesi remota — codici.")
    if n_sed > 0 and n_blocchi > 0 and n_blocchi < n_sed:
        bits.append(
            f"Raggruppamento per distretto: {n_blocchi} blocchi (più codici possono "
            "comparire sulla stessa riga)."
        )
    return " ".join(bits)


def caption_sezione_anamnesi_remota_codici_pdf(conteggi: Dict[str, int]) -> str:
    n_rem = int(conteggi.get("remoti") or 0)
    return (
        f"Baseline / storia (tipo pregresso, VAS 0): {n_rem} voci. "
        "Allineata a «Storia clinica (anamnesi remota)» in S; "
        "contesto anamnestico, non focus primario della seduta."
    )


def _riga_codice_pdf(
    codice: Dict[str, Any],
    *,
    modalita_classificazione: str,
    idx: Optional[int],
    omit_vas_zero: bool = False,
) -> str:
    """Una riga codice in HTML reportlab (senza meta-tag tecnici tra quadre)."""
    sportiva = modalita_classificazione == "sportiva"
    if sportiva:
        condizione = codice.get("diagnosis", codice.get("condizione", "N/D"))
    else:
        condizione = codice.get("condizione", "N/D")
    descrizione_codice = codice.get("descrizione_codice", "")
    tipo = codice.get("tipo", "attuale")
    vas_condizione = codice.get("vas_condizione", "N/D")

    codice_val = _codice_display(codice, sportiva=sportiva)
    cond_raw = str(condizione or "").strip()
    # «Anca: - Anca: Anca: protesi…» → «protesi…»
    cond_raw = re.sub(
        r"(?i)^(?:-\s*)?(?:([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s/]{1,40}):\s*)+",
        "",
        cond_raw,
    ).strip()
    cond_raw = re.sub(r"(?i)^(?:-\s*)+", "", cond_raw).strip() or str(condizione or "").strip()
    cond_e = html.escape(cond_raw)
    vas_e = html.escape(str(vas_condizione))
    prefix = f"{idx}. " if idx is not None else ""
    if codice_val:
        codice_text = f"{prefix}<b>{html.escape(codice_val)}</b>: {cond_e}"
    else:
        codice_text = f"{prefix}{cond_e}"
    if descrizione_codice and str(descrizione_codice).strip() not in (
        "",
        str(condizione).strip(),
        cond_raw,
    ):
        codice_text += f" <i>({html.escape(str(descrizione_codice))})</i>"
    vas_n = _vas_numerico(vas_condizione)
    if not (omit_vas_zero and vas_n is not None and vas_n <= 0):
        codice_text += f" (VAS {vas_e}/10)"
    # P3 (esame O): non etichettare come «Attuale» sintomo anche se tipo=attuale in griglia.
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    amb = str(codice.get("ambito_ui") or "").strip().lower()
    orig = str(codice.get("origine_codifica") or "").strip().lower()
    if (
        fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo")
        or amb in ("p3_valutazione_o", "valutazione_o")
        or orig
        in (
            "accorpato_nodo_regione",
            "disfunzione_somatica",
            "ds_strutturata",
            "esame_obiettivo_componente",
            "componente_o",
        )
    ):
        tipo_disp = "Esame (O)"
    elif str(tipo or "").strip().lower() == "pregresso":
        tipo_disp = "Pregresso"
    elif str(tipo or "").strip().lower() == "valutazione_o":
        tipo_disp = "Esame (O)"
    else:
        tipo_disp = str(tipo).capitalize() if tipo is not None else ""
    if tipo_disp:
        codice_text += f" · Tipo: {html.escape(tipo_disp)}"
    return codice_text


def paragrafo_gruppo_codici_pdf(
    titolo: str,
    rows: List[Dict[str, Any]],
    *,
    modalita_classificazione: str,
    global_idx_start: int,
    omit_vas_zero: bool = False,
) -> str:
    """
    Un paragrafo per gruppo: più codici stesso distretto → titolo + frasi unite da ';'.
    ``global_idx_start``: numerazione globale continua come nell'elenco SOAP (1-based).
    Con più voci nello stesso distretto il titolo porta l'intervallo (es. «1–3.»).
    """
    if not rows:
        return ""
    if not titolo.strip():
        # Una sola riga, formato originale con indice globale
        return _riga_codice_pdf(
            rows[0],
            modalita_classificazione=modalita_classificazione,
            idx=global_idx_start,
            omit_vas_zero=omit_vas_zero,
        )
    inner_parts: List[str] = []
    for codice in rows:
        inner_parts.append(
            _riga_codice_pdf(
                codice,
                modalita_classificazione=modalita_classificazione,
                idx=None,
                omit_vas_zero=omit_vas_zero,
            )
        )
    body = "; ".join(inner_parts)
    n = len(rows)
    if n > 1:
        end_n = int(global_idx_start) + n - 1
        num_prefix = f"{int(global_idx_start)}–{end_n}. "
    else:
        num_prefix = f"{int(global_idx_start)}. "
    head = html.escape(titolo.strip())
    return f"<b>{num_prefix}{head}</b>: {body}"
