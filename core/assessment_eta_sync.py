# -*- coding: utf-8 -*-
"""Allineamento / rimozione età paziente nei testi SOAP.

Regola sempre valida:
- Fonte autorevole: anagrafica clinica (``pazienti.eta``) oppure, se assente,
  età calcolata da ``pazienti_anagrafica.data_nascita`` (sync su ``pazienti.eta``).
- Se l'età è nota → ogni riferimento all'età del paziente va allineato a essa.
- Se l'età **non** è disponibile → **nessun** riferimento all'età del paziente nel SOAP.
- Mai inferire l'età dal colloquio.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Union

_RX_PAZIENTE_ETA = re.compile(r"(?i)\bpaziente di \d{1,3} anni\b")

# Voce che attribuisce un'età / soglia età al paziente (fattori di rischio, ecc.)
# Include anche «Età (>70 anni)» (parentesi + soglia) tipica LLM.
_RX_FATTORI_ETA_PAZIENTE = re.compile(
    r"(?i)\b(?:"
    r"et[àa]\s+del\s+paziente|"
    r"et[àa]\s+paziente|"
    r"et[àa]\s+superiore|"
    r"et[àa]\s+inferiore|"
    r"et[àa]\s+maggiore|"
    r"et[àa]\s+minore|"
    r"paziente\s+anzian[oa]|"
    r"paziente\s+[eè]\s+anzian[oa]|"
    r"la\s+paziente\s+[eè]\s+anziana|"
    r"il\s+paziente\s+[eè]\s+anziano|"
    r"et[àa]\s+avanzata|"
    r"avanzata\s+et[àa]|"
    r"over[\s-]?\d{1,3}|"
    r"et[àa]\s*\([^)]*\d{1,3}[^)]*\)|"
    r"et[àa]\s*[\(>]?\s*\d{1,3}|"
    r"l['\u2019]?et[àa]\s*\([^)]*\d{1,3}[^)]*\)|"
    r"l['\u2019]?et[àa]\s+avanzata|"
    r">\s*\d{1,3}\s*anni|"
    r"maggiore\s+(?:di\s+)?\d{1,3}\s*anni|"
    r"superiore\s+(?:ai|a|di)\s*\d{1,3}\s*anni|"
    r"oltre\s+\d{1,3}\s*anni|"
    r"pi[ùu]\s+di\s+\d{1,3}\s*anni|"
    r"anzian[oa]\s*\([^)]*\d{1,3}[^)]*\)"
    r")"
)

# Clausola narrativa LLM: «…considerando l'età (>70 anni)» / «età avanzata (>70)» /
# «è anziana (>70 anni)»
_RX_CLAUSOLA_ETA_SOGLIA = re.compile(
    r"(?i)"
    r"(?:,\s*)?(?:e\s+)?"
    r"(?:soprattutto\s+)?"
    r"(?:considerando\s+)?"
    r"(?:"
    r"(?:l['\u2019]?et[àa]|et[àa])\s*(?:avanzata\s*)?"
    r"|(?:il|la)\s+paziente\s+[eè]\s+anzian[oa]\s*"
    r"|paziente\s+anzian[oa]\s*"
    r"|anzian[oa]\s*"
    r")"
    r"(?:"
    r"\([^)]*\d{1,3}[^)]*\)"
    r"|(?:>|≥|maggiore\s+(?:di\s+)?|oltre|superiore\s+(?:ai|a|di))\s*\d{1,3}\s*anni?"
    r")"
)

# Speculazione generica età → artrosi (non riferita dal paziente come diagnosi)
_RX_SPECULAZIONE_ETA_ARTROSI = re.compile(
    r"(?i)"
    r"(?:"
    r"et[àa]\s+avanzata|"
    r"anzian[oa]|"
    r">\s*\d{1,3}\s*anni|"
    r"oltre\s+\d{1,3}\s*anni"
    r").{0,80}?"
    r"(?:"
    r"suggerisce|pu[oò]\s+(?:influenzare|favorire)|possibile\s+presenza|"
    r"favorisce|denota|indica"
    r").{0,60}?"
    r"artrosi"
)
_RX_SOGLIA_ETA = re.compile(
    r"(?i)(?:"
    r"[>≥]\s*=?\s*(\d{1,3})\s*anni?"
    r"|maggiore\s+(?:di\s+)?(\d{1,3})\s*anni?"
    r"|superiore\s+(?:ai|a|di)\s*(\d{1,3})\s*anni?"
    r"|oltre\s+(\d{1,3})\s*anni?"
    r"|pi[ùu]\s+di\s+(\d{1,3})\s*anni?"
    r"|\(\s*>?\s*(\d{1,3})\s*anni?\s*\)"
    r"|over[\s-]?(\d{1,3})"
    r")"
)

_RX_ETA_DEL_PAZIENTE = re.compile(
    r"(?i)\bet[àa]\s+del\s+paziente(?:\s*\([^)]*\))?(?:\s*(?:>|maggiore\s+di|oltre|superiore\s+(?:ai|a|di))\s*\d{1,3}\s*anni?)?"
)
_RX_ETA_SUPERIORE_INFERIORE = re.compile(
    r"(?i)\bet[àa]\s+(?:superiore|inferiore|maggiore|minore)\s+(?:ai|a|di)\s*\d{1,3}\s*anni?"
)
_RX_PAZIENTE_ANZIANO = re.compile(
    r"(?i)\b(?:paziente\s+anzian[oa]|(?:il|la)\s+paziente\s+[eè]\s+anzian[oa])\b"
)
_RX_ETA_AVANZATA = re.compile(
    r"(?i)\b(?:et[àa]\s+avanzata|avanzata\s+et[àa])\b"
)

# Frase intera: speculazione età → artrosi (da scartare se età assente/incompatibile)
_RX_FRASE_ETA_ARTROSI = re.compile(
    r"(?i)[^.!?\n]*(?:"
    r"et[àa]\s+avanzata|"
    r"anzian[oa]\s*\([^)]*\d|"
    r">\s*\d{1,3}\s*anni|"
    r"et[àa]\s*\([^)]*\d"
    r")[^.!?\n]*(?:artrosi|osteoartrosi|degenerativ)[^.!?\n]*[.!?]?"
)

# Soglia implicita per «anziano» / «età avanzata» senza numero esplicito
_SOGLIA_ANZIANO = 65


def _pulisci_spazi_punteggiatura(s: str) -> str:
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,", ",", s)
    s = re.sub(r"\s+\.", ".", s)
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"^[,;:\s]+", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def _rimuovi_clausole_eta_soglia_incompatibili(testo: str, eta: Optional[int]) -> str:
    """Toglie/riscrive clausole «età (>N)» inventate dall'LLM rispetto all'anagrafica."""
    s = str(testo or "")
    if not s.strip():
        return s

    def _repl(m: re.Match) -> str:
        frag = m.group(0)
        soglia = _estrai_soglia_eta(frag)
        if eta is None:
            return ""
        if soglia is not None and eta < soglia:
            return ""
        # Soglia coerente o senza soglia numerica: non inventare; togli clausola narrativa
        # (l'età va solo come «Paziente di N anni» se già presente altrove).
        return ""

    s = _RX_CLAUSOLA_ETA_SOGLIA.sub(_repl, s)
    # Speculazione generica età→artrosi: mai dal colloquio se età assente o sotto soglia
    if eta is None or (eta is not None and eta < _SOGLIA_ANZIANO):
        s = _RX_FRASE_ETA_ARTROSI.sub("", s)
    elif eta is not None:
        # Anche se ≥65, scarta solo se la soglia numerica nella frase è > età
        def _repl_art(m: re.Match) -> str:
            frag = m.group(0)
            soglia = _estrai_soglia_eta(frag)
            if soglia is not None and eta < soglia:
                return ""
            return frag

        s = _RX_FRASE_ETA_ARTROSI.sub(_repl_art, s)
    # Coda orfana tipica dopo strip soglia: «…piede e suggerisce … artrosi»
    s = re.sub(
        r"(?i)(?:\s+e)?\s+suggerisce\s+la\s+possibile\s+presenza\s+di\s+(?:osteo)?artrosi\.?",
        "",
        s,
    )
    s = re.sub(
        r"(?i)(?:\s+e)?\s+(?:pu[oò]\s+(?:influenzare|favorire)|favorisce|denota|indica)"
        r".{0,50}(?:osteo)?artrosi\.?",
        "",
        s,
    )
    return _pulisci_spazi_punteggiatura(s)


def patch_eta_paziente_in_testo(testo: str, eta: int) -> str:
    """Allinea/rimuove riferimenti età paziente rispetto all'anagrafica."""
    if not (testo or "").strip() or eta is None:
        return str(testo or "")
    try:
        eta_i = int(eta)
    except (TypeError, ValueError):
        return str(testo or "")
    if eta_i <= 0 or eta_i > 130:
        return str(testo or "")
    s = str(testo)
    repl = f"Paziente di {eta_i} anni"
    s = _RX_PAZIENTE_ETA.sub(repl, s)
    # Clausole soglia inventate (es. «età avanzata (>70 anni)» con eta=54)
    s = _rimuovi_clausole_eta_soglia_incompatibili(s, eta_i)
    # «è anziana (>70)» / «paziente anziano» sotto soglia → rimuovi attributo
    if eta_i < _SOGLIA_ANZIANO:
        s = _RX_PAZIENTE_ANZIANO.sub("paziente", s)
        s = _RX_ETA_AVANZATA.sub("", s)
        s = _pulisci_spazi_punteggiatura(s)
    return s


def rimuovi_eta_paziente_da_testo(testo: str) -> str:
    """Elimina riferimenti all'età del paziente quando l'anagrafica non ha età."""
    s = str(testo or "")
    if not s.strip():
        return s
    s = _RX_PAZIENTE_ETA.sub("Paziente", s)
    s = _RX_ETA_DEL_PAZIENTE.sub("", s)
    s = _RX_ETA_SUPERIORE_INFERIORE.sub("", s)
    s = _RX_PAZIENTE_ANZIANO.sub("paziente", s)
    s = _RX_ETA_AVANZATA.sub("", s)
    s = _rimuovi_clausole_eta_soglia_incompatibili(s, None)
    return _pulisci_spazi_punteggiatura(s)


def _voce_e_speculazione_eta_non_fondata(testo: str, eta: Optional[int]) -> bool:
    """True se la voce attribuisce età/soglia errata o specula artrosi da età inventata."""
    s = str(testo or "")
    if not s.strip():
        return False
    if _RX_SPECULAZIONE_ETA_ARTROSI.search(s) or _RX_FRASE_ETA_ARTROSI.search(s):
        if eta is None:
            return True
        soglia = _estrai_soglia_eta(s)
        if soglia is not None and eta < soglia:
            return True
        if soglia is None and eta < _SOGLIA_ANZIANO:
            return True
    if not _voce_attribuisce_eta_paziente(s):
        return False
    if eta is None:
        return True
    soglia = _estrai_soglia_eta(s)
    if soglia is not None and eta < soglia:
        return True
    if soglia is None and re.search(
        r"(?i)\b(?:paziente\s+anzian[oa]|et[àa]\s+avanzata|avanzata\s+et[àa]|anzian[oa]\s*\()",
        s,
    ):
        if eta < _SOGLIA_ANZIANO:
            return True
    return False


def _residuo_inutile_dopo_scrub_eta(testo: str) -> bool:
    """True se dopo lo scrub resta solo coda grammaticale vuota di senso."""
    t = str(testo or "").strip()
    if len(t) < 25:
        return True
    if re.match(
        r"(?i)^(?:,\s*)?(?:e\s+)?(?:il\s+che|che\s+pu[oò]|il\s+che\s+pu[oò])\b",
        t,
    ):
        return True
    # «Possibile artrosi del piede da.» dopo strip «età avanzata»
    if re.search(r"(?i)\b(?:da|di|del|della|per|con)\s*\.?\s*$", t):
        return True
    if re.search(r"(?i)^possibile\s+(?:osteo)?artrosi\b", t) and re.search(
        r"(?i)\bda\.?\s*$", t
    ):
        return True
    return False


def _filtra_lista_testi_vs_eta(items: Any, eta: Optional[int]) -> List[str]:
    """Come fattori rischio: scarta voci età incompatibili; altrimenti patch/rimuovi."""
    if isinstance(items, str):
        items = [items] if items.strip() else []
    if not isinstance(items, list):
        return []
    out: List[str] = []
    for x in items:
        s = str(x or "").strip()
        if not s:
            continue
        # Speculazione età→artrosi non fondata: scarta l'intera voce
        if (_RX_SPECULAZIONE_ETA_ARTROSI.search(s) or _RX_FRASE_ETA_ARTROSI.search(s)) and (
            eta is None
            or (
                (_estrai_soglia_eta(s) is not None and eta < (_estrai_soglia_eta(s) or 0))
                or (_estrai_soglia_eta(s) is None and eta < _SOGLIA_ANZIANO)
            )
        ):
            continue
        if eta is None:
            cleaned = rimuovi_eta_paziente_da_testo(s)
            if (
                cleaned.strip()
                and not _voce_attribuisce_eta_paziente(cleaned)
                and not _residuo_inutile_dopo_scrub_eta(cleaned)
            ):
                out.append(cleaned)
            continue
        if _voce_e_speculazione_eta_non_fondata(s, eta):
            cleaned = patch_eta_paziente_in_testo(s, eta)
            if (
                cleaned.strip()
                and not _voce_attribuisce_eta_paziente(cleaned)
                and not _voce_e_speculazione_eta_non_fondata(cleaned, eta)
                and not _residuo_inutile_dopo_scrub_eta(cleaned)
            ):
                out.append(cleaned)
            continue
        cleaned = patch_eta_paziente_in_testo(s, eta)
        if (
            cleaned.strip()
            and not _voce_e_speculazione_eta_non_fondata(cleaned, eta)
            and not _residuo_inutile_dopo_scrub_eta(cleaned)
        ):
            out.append(cleaned)
    return out


def filtra_problemi_clinici_eta_anagrafica(
    soap: Dict[str, Any],
    eta: Optional[int],
) -> Dict[str, Any]:
    """Rimuove problemi/ipotesi basati su età inventata (es. artrosi perché >70)."""
    if not isinstance(soap, dict):
        return soap or {}
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    ass = dict(ass)
    problemi = ass.get("problemi_clinici")
    if isinstance(problemi, list):
        kept = []
        for p in problemi:
            if not isinstance(p, dict):
                kept.append(p)
                continue
            desc = str(p.get("descrizione") or p.get("problema") or "")
            if _voce_e_speculazione_eta_non_fondata(desc, eta):
                continue
            pp = dict(p)
            if eta is None:
                pp["descrizione"] = rimuovi_eta_paziente_da_testo(desc)
            else:
                pp["descrizione"] = patch_eta_paziente_in_testo(desc, eta)
            if str(pp.get("descrizione") or "").strip():
                kept.append(pp)
        ass["problemi_clinici"] = kept
    soap["assessment"] = ass
    return soap


def filtra_codici_icd_eta_speculativa(
    codici: Any,
    eta: Optional[int],
) -> Any:
    """Scarta codici ICD giustificati solo da età inventata / artrosi da soglia."""
    if not isinstance(codici, list):
        return codici
    out = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        blob = " ".join(
            str(c.get(k) or "")
            for k in (
                "motivazione",
                "descrizione",
                "nome",
                "name",
                "note",
                "evidenza",
            )
        )
        if _voce_e_speculazione_eta_non_fondata(blob, eta):
            continue
        # Artrosi piede/caviglia inventata solo da età (senza menzione piede artrosico fondata)
        low = blob.lower()
        if (
            re.search(r"(?i)osteoarthrit|artrosi|osteoartrosi", low)
            and re.search(r"(?i)(?:ankle|foot|caviglia|piede)", low)
            and re.search(r"(?i)(?:et[àa]|anni|anzian)", low)
            and (eta is None or eta < _SOGLIA_ANZIANO or (
                _estrai_soglia_eta(blob) is not None
                and eta < (_estrai_soglia_eta(blob) or 0)
            ))
        ):
            continue
        out.append(c)
    return out


def _patch_lista_testi(items: Any, eta: int) -> List[str]:
    return _filtra_lista_testi_vs_eta(items, eta)


def _rimuovi_lista_testi(items: Any) -> List[str]:
    return _filtra_lista_testi_vs_eta(items, None)

def _estrai_soglia_eta(testo: str) -> Optional[int]:
    m = _RX_SOGLIA_ETA.search(testo or "")
    if not m:
        return None
    for g in m.groups():
        if g is None:
            continue
        try:
            n = int(g)
        except (TypeError, ValueError):
            continue
        if 0 < n <= 130:
            return n
    return None


def _voce_attribuisce_eta_paziente(testo: str) -> bool:
    return bool(_RX_FATTORI_ETA_PAZIENTE.search(testo or ""))


def _riscrivi_menzione_eta_anagrafica(testo: str, eta: int) -> str:
    """Normalizza formulazioni «età del paziente (…)» all'età anagrafica."""
    s = patch_eta_paziente_in_testo(testo, eta)
    s = re.sub(
        r"(?i)et[àa]\s+del\s+paziente\s*\([^)]*\)",
        f"Età del paziente ({eta} anni)",
        s,
    )
    s = re.sub(
        r"(?i)et[àa]\s+del\s+paziente\s*(?:>|maggiore\s+di|oltre)\s*\d{1,3}\s*anni?",
        f"Età del paziente ({eta} anni)",
        s,
    )
    return s


def filtra_fattori_rischio_eta_anagrafica(
    fattori: Any,
    eta: Optional[int],
) -> Union[str, List[str]]:
    """
    Gestisce fattori di rischio legati all'età del paziente.

    - ``eta is None`` → scarta ogni voce che attribuisce età/soglia al paziente.
    - Se la voce impone una soglia (es. >70) e ``eta < soglia`` → scarta.
    - Se parla di «anziano» / «età avanzata» senza soglia e ``eta < 65`` → scarta.
    - Altrimenti riscrive eventuali «Paziente di N anni» / «Età del paziente (…)».
    """
    as_list = isinstance(fattori, list)
    if isinstance(fattori, str):
        items = [fattori] if fattori.strip() else []
    elif as_list:
        items = [str(x) for x in fattori if str(x or "").strip()]
    else:
        return fattori if fattori is not None else ([] if as_list else "")

    out: List[str] = []
    for raw in items:
        s = str(raw or "").strip()
        if not s:
            continue
        if eta is None:
            if _voce_attribuisce_eta_paziente(s) or _RX_PAZIENTE_ETA.search(s):
                continue
            cleaned = rimuovi_eta_paziente_da_testo(s)
            if cleaned.strip():
                out.append(cleaned)
            continue

        if not _voce_attribuisce_eta_paziente(s):
            patched = patch_eta_paziente_in_testo(s, eta)
            if patched.strip():
                out.append(patched)
            continue

        soglia = _estrai_soglia_eta(s)
        if soglia is not None and eta < soglia:
            continue
        if soglia is None and re.search(
            r"(?i)\b(?:paziente\s+anziano|et[àa]\s+avanzata|avanzata\s+et[àa])\b",
            s,
        ):
            if eta < _SOGLIA_ANZIANO:
                continue

        rewritten = _riscrivi_menzione_eta_anagrafica(s, eta).strip()
        if rewritten:
            out.append(rewritten)

    if as_list or isinstance(fattori, list):
        return out
    return "; ".join(out) if out else ""


def risolvi_eta_paziente_autorevole(
    db: Any,
    paziente_id: Optional[str],
    *,
    soap: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    """Età autorevole: anagrafica clinica ``pazienti.eta``, altrimenti da ``data_nascita``.

    Ordine:
    1. ``pazienti.eta`` (App Clinica)
    2. ``pazienti_anagrafica.data_nascita`` → età calcolata (e sync su ``pazienti.eta`` se possibile)
    Non si usa il testo SOAP/colloquio come fonte età.
    """
    del soap  # esplicito: il colloquio non è fonte età
    if not paziente_id:
        return None
    pid = str(paziente_id).strip()
    if not pid:
        return None

    # 1) Età già in clinica
    if db is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute("SELECT eta FROM pazienti WHERE id = ?", (pid,))
                row = cur.fetchone()
            if row and row[0] is not None:
                eta = int(row[0])
                if 0 < eta <= 130:
                    return eta
        except Exception:
            pass

    # 2) Data di nascita in App Anagrafica → età + sync clinica
    try:
        from core.config import Config
        from core.date_utils import DateUtils
        from services.anagrafica_bridge import AnagraficaBridge

        bridge = AnagraficaBridge(
            db_clinica_path=getattr(Config, "DB_PATH", None),
            db_anagrafica_path=getattr(Config, "ANAGRAFICA_DB_PATH", None),
            api_url=None,
        )
        dati = bridge.get_dati_anagrafici(pid)
        dn = (dati or {}).get("data_nascita") if isinstance(dati, dict) else None
        eta = DateUtils.eta_da_data_nascita(dn)
        if eta is not None:
            try:
                bridge.sync_eta_clinica_da_data_nascita(pid, data_nascita=dn)
            except Exception:
                pass
            return eta
    except Exception:
        pass
    return None


def _map_valore_ricorsivo(val: Any, fn) -> Any:
    if isinstance(val, str):
        return fn(val)
    if isinstance(val, list):
        out = []
        for x in val:
            mapped = _map_valore_ricorsivo(x, fn)
            if isinstance(mapped, str) and not mapped.strip():
                continue
            out.append(mapped)
        return out
    if isinstance(val, dict):
        return {k: _map_valore_ricorsivo(v, fn) for k, v in val.items()}
    return val


def patch_eta_paziente_in_assessment(
    soap: Dict[str, Any],
    eta: int,
) -> Dict[str, Any]:
    """Allinea l'età in ``valutazione_interpretativa``, ipotesi e osservazioni generiche."""
    if not isinstance(soap, dict) or eta is None:
        return soap
    try:
        eta_i = int(eta)
    except (TypeError, ValueError):
        return soap
    if eta_i <= 0:
        return soap

    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    ass = dict(ass)

    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        vi = dict(vi)
        sint = patch_eta_paziente_in_testo(
            str(vi.get("sintesi_interpretativa") or ""), eta_i
        )
        if sint:
            vi["sintesi_interpretativa"] = sint
        # Contesto clinico e altri blocchi: stessa regola anagrafica
        blocchi = vi.get("sintesi_blocchi")
        if isinstance(blocchi, list):
            nuovi = []
            for b in blocchi:
                if not isinstance(b, dict):
                    continue
                bb = dict(b)
                if "testo" in bb and bb.get("testo") is not None:
                    bb["testo"] = patch_eta_paziente_in_testo(str(bb.get("testo") or ""), eta_i)
                nuovi.append(bb)
            vi["sintesi_blocchi"] = nuovi
        ass["valutazione_interpretativa"] = vi

    ass["ipotesi_diagnostiche"] = _patch_lista_testi(
        ass.get("ipotesi_diagnostiche"), eta_i
    )
    ass["osservazioni_generiche"] = _patch_lista_testi(
        ass.get("osservazioni_generiche"), eta_i
    )
    soap["assessment"] = ass
    return soap


def rimuovi_eta_paziente_da_assessment(soap: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    ass = dict(ass)

    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        vi = dict(vi)
        if "sintesi_interpretativa" in vi:
            vi["sintesi_interpretativa"] = rimuovi_eta_paziente_da_testo(
                str(vi.get("sintesi_interpretativa") or "")
            )
        blocchi = vi.get("sintesi_blocchi")
        if isinstance(blocchi, list):
            nuovi = []
            for b in blocchi:
                if not isinstance(b, dict):
                    continue
                bb = dict(b)
                if "testo" in bb and bb.get("testo") is not None:
                    bb["testo"] = rimuovi_eta_paziente_da_testo(str(bb.get("testo") or ""))
                nuovi.append(bb)
            vi["sintesi_blocchi"] = nuovi
        ass["valutazione_interpretativa"] = vi

    ass["ipotesi_diagnostiche"] = _rimuovi_lista_testi(ass.get("ipotesi_diagnostiche"))
    ass["osservazioni_generiche"] = _rimuovi_lista_testi(
        ass.get("osservazioni_generiche")
    )
    soap["assessment"] = ass
    return soap


def patch_eta_paziente_in_objective(
    soap: Dict[str, Any],
    eta: int,
) -> Dict[str, Any]:
    """Allinea Objective, in particolare ``fattori_rischio`` vs anagrafica."""
    if not isinstance(soap, dict) or eta is None:
        return soap
    try:
        eta_i = int(eta)
    except (TypeError, ValueError):
        return soap
    if eta_i <= 0:
        return soap

    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return soap
    obj = dict(obj)

    for k in ("segni_clinici", "limitazioni_funzionali", "osservazioni_esame"):
        if k not in obj:
            continue
        obj[k] = _map_valore_ricorsivo(
            obj.get(k), lambda t, e=eta_i: patch_eta_paziente_in_testo(t, e)
        )

    if "fattori_rischio" in obj or obj.get("fattori_rischio") is not None:
        obj["fattori_rischio"] = filtra_fattori_rischio_eta_anagrafica(
            obj.get("fattori_rischio"), eta_i
        )

    if "objective" in soap:
        soap["objective"] = obj
    elif "obiettivo" in soap:
        soap["obiettivo"] = obj
    else:
        soap["objective"] = obj
    return soap


def rimuovi_eta_paziente_da_objective(soap: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return soap
    obj = dict(obj)

    for k in ("segni_clinici", "limitazioni_funzionali", "osservazioni_esame"):
        if k not in obj:
            continue
        obj[k] = _map_valore_ricorsivo(obj.get(k), rimuovi_eta_paziente_da_testo)

    if "fattori_rischio" in obj or obj.get("fattori_rischio") is not None:
        obj["fattori_rischio"] = filtra_fattori_rischio_eta_anagrafica(
            obj.get("fattori_rischio"), None
        )

    if "objective" in soap:
        soap["objective"] = obj
    elif "obiettivo" in soap:
        soap["obiettivo"] = obj
    else:
        soap["objective"] = obj
    return soap


def patch_eta_paziente_in_soap(
    soap: Dict[str, Any],
    eta: int,
) -> Dict[str, Any]:
    """Allinea riferimenti età su Assessment + Objective (+ Subjective testo)."""
    if not isinstance(soap, dict) or eta is None:
        return soap
    try:
        eta_i = int(eta)
    except (TypeError, ValueError):
        return soap
    if eta_i <= 0:
        return soap

    soap = patch_eta_paziente_in_assessment(soap, eta_i)
    soap = patch_eta_paziente_in_objective(soap, eta_i)
    soap = filtra_problemi_clinici_eta_anagrafica(soap, eta_i)

    sub = soap.get("subjective") or soap.get("soggettivo")
    if isinstance(sub, dict):
        sub = dict(sub)
        for k in ("storia_clinica", "descrizione_sintomi", "sintomi_riferiti_operatore"):
            if k in sub and sub.get(k) is not None:
                sub[k] = _map_valore_ricorsivo(
                    sub.get(k), lambda t, e=eta_i: patch_eta_paziente_in_testo(t, e)
                )
        if "subjective" in soap or "soggettivo" not in soap:
            soap["subjective"] = sub
        else:
            soap["soggettivo"] = sub

    if isinstance(soap.get("classificazione_icd"), list):
        soap["classificazione_icd"] = filtra_codici_icd_eta_speculativa(
            soap.get("classificazione_icd"), eta_i
        )

    return soap


def rimuovi_riferimenti_eta_paziente_da_soap(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Senza età anagrafica: elimina ogni riferimento all'età del paziente."""
    if not isinstance(soap, dict):
        return soap

    soap = rimuovi_eta_paziente_da_assessment(soap)
    soap = rimuovi_eta_paziente_da_objective(soap)
    soap = filtra_problemi_clinici_eta_anagrafica(soap, None)

    sub = soap.get("subjective") or soap.get("soggettivo")
    if isinstance(sub, dict):
        sub = dict(sub)
        for k in ("storia_clinica", "descrizione_sintomi", "sintomi_riferiti_operatore"):
            if k in sub and sub.get(k) is not None:
                sub[k] = _map_valore_ricorsivo(sub.get(k), rimuovi_eta_paziente_da_testo)
        if "subjective" in soap or "soggettivo" not in soap:
            soap["subjective"] = sub
        else:
            soap["soggettivo"] = sub

    if isinstance(soap.get("classificazione_icd"), list):
        soap["classificazione_icd"] = filtra_codici_icd_eta_speculativa(
            soap.get("classificazione_icd"), None
        )

    return soap


def applica_eta_paziente_a_soap(
    soap: Dict[str, Any],
    db: Any = None,
    paziente_id: Optional[str] = None,
    *,
    codici: Any = None,
) -> Any:
    """Applica sempre la regola età: sync da anagrafica, altrimenti rimozione.

    Se ``codici`` è passato (lista), restituisce ``(soap, codici)`` filtrati;
    altrimenti solo ``soap``.
    """
    if not isinstance(soap, dict):
        if codici is not None:
            return soap, codici
        return soap
    eta = risolvi_eta_paziente_autorevole(db, paziente_id, soap=soap)
    if eta is None:
        soap = rimuovi_riferimenti_eta_paziente_da_soap(soap)
    else:
        soap = patch_eta_paziente_in_soap(soap, eta)
    if codici is not None:
        return soap, filtra_codici_icd_eta_speculativa(codici, eta)
    return soap
