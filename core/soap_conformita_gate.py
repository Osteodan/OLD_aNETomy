# -*- coding: utf-8 -*-
"""
Gate di conformità SOAP ↔ Codici (motore di controllo).

Verifica le regole fissate (confini S, P1/P2/P3, dedup, evidenza, anti-leak)
e produce un report tipizzato. Non riscrive la clinica: controlla e segnala.

Esito: ``ok`` | ``warning`` | ``blocco``.
Le violazioni alimentano l'apprendimento (`soap_conformita_apprendimento`).
"""
from __future__ import annotations

import hashlib
import os
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

ESITO_OK = "ok"
ESITO_WARNING = "warning"
ESITO_BLOCCO = "blocco"

# Severità: hard → può produrre blocco; soft → warning
SEVERITA_HARD = "hard"
SEVERITA_SOFT = "soft"

# Codici violazione (stabili per apprendimento / test)
V_S_APR_IN_SINTOMI = "S_APR_IN_SINTOMI"
V_S_FRASE_SPEZZATA = "S_FRASE_SPEZZATA"
V_S_PLACEHOLDER_LATO = "S_PLACEHOLDER_LATO"
V_S_TROPPO_LUNGA = "S_TROPPO_LUNGA"
V_S_LEAK_O = "S_LEAK_O"
V_COD_DUPLICATO_FILONE = "COD_DUPLICATO_FILONE"
V_COD_P1_DA_APR = "COD_P1_DA_APR"
V_COD_P3_ICD = "COD_P3_ICD"
V_COD_SENZA_EVIDENZA = "COD_SENZA_EVIDENZA"
V_OMS_DIAGNOSI_NON_GIUSTIFICATA = "OMS_DIAGNOSI_NON_GIUSTIFICATA"
V_RF_SU_NEGAZIONE = "RF_SU_NEGAZIONE"
V_ANAM_MASHUP_FISIO_IMAGING = "ANAM_MASHUP_FISIO_IMAGING"
V_ANAM_DIAGNOSI_IMAGING_MASH = "ANAM_DIAGNOSI_IMAGING_MASH"
V_ANAM_IMAGING_DUPLICATO = "ANAM_IMAGING_DUPLICATO"
V_ANAM_FRAMMENTO = "ANAM_FRAMMENTO"
V_ANAM_LATO_PLACEHOLDER = "ANAM_LATO_PLACEHOLDER"
V_ANAM_TRAUMA_DUPLICATO = "ANAM_TRAUMA_DUPLICATO"

_RX_APR_IN_SINTOMI = re.compile(
    r"(?i)\b("
    r"frattura|intervento|operat\w*|chirurg\w*|protesi|distorsione|"
    r"trauma\s+pregress|traumi\s+pregress|da\s+bambino|anni\s+fa\s+ha\s+subito|"
    r"incidente\s+d['']?auto|incidente\s+stradale|colpo\s+di\s+frusta"
    r")\b"
)
_RX_FRASE_SPEZZATA = re.compile(
    r"(?:"
    r"(?:^|[\n\r]|[-*•]\s*)[\),;]\w"  # inizio riga/bullet o dopo «- » con )parola
    r"|(?:\.\s+\)\w)"  # spezzatura a metà frase «. )che…»
    r"|(?:\bdivi\s+di\s+cuore\b)"
    r"|(?:\btendinite\s+o\s+qualcosa\b)"
    r"|(?:\(\s*lato\s*\?\s*$)"  # parentesi non chiusa a fine riga
    r")"
)
_RX_LATO_PH = re.compile(r"\(lato\s*\?\)", re.I)
_RX_LEAK_O = re.compile(
    r"(?i)\b(tart|palpazione|rom\b|sticky|disfunzione\s+somatica|"
    r"all['']esame|reperto\s+o:|tc\s*max)\b"
)
_RX_NEGAZIONE_INTESTINO = re.compile(
    r"(?i)\bintestino\s+funziona\s+regolarmente\b|"
    r"\bsenza\s+disturbi\s+significativi\b"
)


def conformita_gate_enabled() -> bool:
    raw = os.getenv("ANETOMY_SOAP_CONFORMITA_GATE", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _s(v: Any) -> str:
    return str(v or "").strip()


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", _s(s).lower())


def _hash(s: str) -> str:
    raw = _norm(s).encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:16] if raw else ""


def _sintomi_text(soap: dict) -> str:
    try:
        from core.codici_sync_soap_s_o import testo_sezione_s

        _, sintomi = testo_sezione_s(soap)
        return sintomi or ""
    except Exception:
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        ds = sub.get("descrizione_sintomi")
        if isinstance(ds, list):
            return "\n".join(str(x) for x in ds if x)
        return _s(ds)


def _storia_text(soap: dict) -> str:
    try:
        from core.codici_sync_soap_s_o import testo_sezione_s

        storia, _ = testo_sezione_s(soap)
        return storia or ""
    except Exception:
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        return _s(sub.get("storia_clinica"))


def _violation(
    code: str,
    *,
    severita: str,
    messaggio: str,
    evidenza_hash: str = "",
    meta: Optional[dict] = None,
) -> Dict[str, Any]:
    return {
        "code": code,
        "severita": severita,
        "messaggio": messaggio[:400],
        "evidenza_hash": evidenza_hash,
        "meta": meta or {},
    }


def _check_s(soap: dict) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    sintomi = _sintomi_text(soap)
    if not sintomi:
        return out
    h = _hash(sintomi)

    # APR / traumi pregressi nei sintomi attuali
    if _RX_APR_IN_SINTOMI.search(sintomi):
        # Se la stessa info è già in storia, è spill; altrimenti comunque violazione confini
        out.append(
            _violation(
                V_S_APR_IN_SINTOMI,
                severita=SEVERITA_HARD,
                messaggio="Anamnesi patologica/trauma/intervento presente in descrizione_sintomi (va in storia/APR).",
                evidenza_hash=h,
            )
        )

    if _RX_FRASE_SPEZZATA.search(sintomi):
        out.append(
            _violation(
                V_S_FRASE_SPEZZATA,
                severita=SEVERITA_HARD,
                messaggio="Frasi spezzate o ASR incomprensibile in sintomi riferiti.",
                evidenza_hash=h,
            )
        )

    n_lato = len(_RX_LATO_PH.findall(sintomi))
    if n_lato >= 2:
        out.append(
            _violation(
                V_S_PLACEHOLDER_LATO,
                severita=SEVERITA_SOFT,
                messaggio=f"Placeholder lateralità (lato?) ripetuti ({n_lato}) in sintomi.",
                evidenza_hash=h,
                meta={"count": n_lato},
            )
        )

    # Dump prolisso: soglia caratteri (caso 459 ~ multi-k)
    if len(sintomi) > 1800:
        out.append(
            _violation(
                V_S_TROPPO_LUNGA,
                severita=SEVERITA_SOFT,
                messaggio=f"descrizione_sintomi molto lunga ({len(sintomi)} char): rischia dump narrativo.",
                evidenza_hash=h,
                meta={"chars": len(sintomi)},
            )
        )

    if _RX_LEAK_O.search(sintomi):
        out.append(
            _violation(
                V_S_LEAK_O,
                severita=SEVERITA_HARD,
                messaggio="Jargon/reperti da O presenti in sintomi riferiti (voce paziente).",
                evidenza_hash=h,
            )
        )
    return out


def _filone_key(item: dict) -> str:
    """Chiave filone anatomia+concetto per dedup (non solo stem)."""
    try:
        from core.codici_problema_n_geo import region_labels_da_testo

        blob = " ".join(
            _s(item.get(k))
            for k in (
                "condizione",
                "motivazione",
                "citazione_colloquio",
                "localizzazione_distretto",
                "regione_anatomica",
            )
        )
        regs = sorted(region_labels_da_testo(blob) or [])
        reg = ",".join(regs) if regs else "na"
    except Exception:
        reg = "na"
    tipo = _norm(item.get("tipo")) or "attuale"
    fonte = _norm(item.get("fonte_codifica"))[:20]
    # concetto grezzo: prime parole condizione
    conc = _norm(item.get("condizione") or item.get("descrizione_codice"))[:40]
    return f"{reg}|{tipo}|{fonte}|{conc}"


def _is_p3(item: dict) -> bool:
    try:
        from core.codici_termine_who_strato import voce_is_icf_p3

        return bool(voce_is_icf_p3(item))
    except Exception:
        f = _norm(item.get("fonte_codifica"))
        return f in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo")


def _is_apr_shaped(text: str) -> bool:
    return bool(_RX_APR_IN_SINTOMI.search(text or ""))


def _check_codici(soap: dict, codici: List[Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    rows = [c for c in (codici or []) if isinstance(c, dict)]
    if not rows:
        return out

    # Dedup filone
    by_filone: Dict[str, List[dict]] = defaultdict(list)
    for c in rows:
        by_filone[_filone_key(c)].append(c)
    for key, group in by_filone.items():
        if len(group) < 2:
            continue
        # Stesso filone con regioni note: duplicato
        if key.startswith("na|"):
            continue
        out.append(
            _violation(
                V_COD_DUPLICATO_FILONE,
                severita=SEVERITA_HARD,
                messaggio=f"Codici duplicati sullo stesso filone ({len(group)} voci).",
                evidenza_hash=_hash(key),
                meta={"filone": key[:120], "n": len(group)},
            )
        )

    sintomi = _sintomi_text(soap)
    for c in rows:
        fonte = _norm(c.get("fonte_codifica"))
        tipo = _norm(c.get("tipo"))
        blob = " ".join(
            _s(c.get(k))
            for k in ("condizione", "motivazione", "citazione_colloquio", "testo_originale")
        )
        # P1 seedato da APR
        if fonte in ("sintomi_anamnesi", "icf_paziente", "") and tipo in ("attuale", ""):
            if _is_apr_shaped(blob) and not _is_p3(c):
                # Intervento/trauma come "attuale" senza marker solo-sintomo
                if not re.search(r"(?i)\b(dolore|formicol|tension|rigidit|parestes)\b", blob):
                    out.append(
                        _violation(
                            V_COD_P1_DA_APR,
                            severita=SEVERITA_HARD,
                            messaggio="Voce P1/attuale con contenuto APR (trauma/intervento) — va in P2.",
                            evidenza_hash=_hash(blob),
                            meta={"condizione": _s(c.get("condizione"))[:80]},
                        )
                    )

        # P3 con ICD nosologico
        if _is_p3(c):
            code = _s(c.get("codice_icd11") or c.get("codice"))
            if code and re.match(r"^[A-Z][A-Z0-9.]+$", code) and not re.match(
                r"(?i)^[bsde]\d", code
            ):
                out.append(
                    _violation(
                        V_COD_P3_ICD,
                        severita=SEVERITA_HARD,
                        messaggio=f"P3 con codice ICD nosologico `{code}` (atteso ICF).",
                        evidenza_hash=_hash(code),
                        meta={"codice": code},
                    )
                )

        # OMS diagnosi spuría (tensione → disorders of muscles).
        # Solo se c'è un codice ICD/ICF reale: dopo rimedio lemma→N/D non
        # ri-bloccare l'export sul solo titolo/condizione residua.
        try:
            from core.codici_oms_associazione import (
                elemento_clinico_da_voce,
                valida_appropriatezza_clinica,
            )

            code_oms = _s(c.get("codice_icd11") or c.get("codice"))
            if code_oms and code_oms.upper() not in ("N/D", "N/A", "—", "-", "ND"):
                el = elemento_clinico_da_voce(c)
                cand = {
                    "codice": code_oms,
                    "title": _s(c.get("descrizione_codice") or c.get("condizione")),
                }
                ok, why = valida_appropriatezza_clinica(el, cand)
                if not ok and why:
                    out.append(
                        _violation(
                            V_OMS_DIAGNOSI_NON_GIUSTIFICATA,
                            severita=SEVERITA_HARD,
                            messaggio=f"Codice OMS non appropriato al dato: {why}",
                            evidenza_hash=_hash(blob),
                            meta={"motivo": why},
                        )
                    )
        except Exception:
            pass

        # Evidenza S/O
        try:
            from core.codici_sync_soap_s_o import voce_ha_evidenza_in_soap_s_o

            if not voce_ha_evidenza_in_soap_s_o(soap, c):
                # Non hard-bloccare voci già confermate
                if not c.get("confermato_umano"):
                    out.append(
                        _violation(
                            V_COD_SENZA_EVIDENZA,
                            severita=SEVERITA_SOFT,
                            messaggio="Codice senza evidenza chiara in S/O.",
                            evidenza_hash=_hash(blob),
                            meta={"condizione": _s(c.get("condizione"))[:80]},
                        )
                    )
        except Exception:
            pass

    # Hint: sintomi lunghi + molti codici attuali sullo stesso tema piede/collo
    if sintomi and len(rows) >= 8:
        # già coperto da duplicato filone; soft info omessa
        pass
    return out


def _messaggio_regola(code: str, fallback: str) -> str:
    try:
        from core.soap_conformita_regole import regola_per_code

        r = regola_per_code(code)
        if r:
            return f"{r['titolo']}. Vietato: {r['vietato']}"[:400]
    except Exception:
        pass
    return fallback


def _check_anamnesi(soap: dict) -> List[Dict[str, Any]]:
    """Confini e qualità bullet in storia_clinica / APR (catalogo regole)."""
    out: List[Dict[str, Any]] = []
    storia = _storia_text(soap)
    if not storia:
        return out
    lines = [
        re.sub(r"^[-•*]\s*", "", ln.strip())
        for ln in storia.replace("\r\n", "\n").split("\n")
        if ln.strip() and not ln.strip().endswith(":")
    ]
    rx_fisio = re.compile(r"(?i)\bfisioterap")
    rx_img = re.compile(r"(?i)\b(risonanza|rm\b|eco(?:grafia)?|rx\b|tac)\b")
    rx_diag = re.compile(r"(?i)diagnosticat|la\s+condizione\s+è\s+stata")
    rx_lato_ph = re.compile(r"\(lato\s*\?\)", re.I)
    img_keys: Dict[str, str] = {}
    trauma_keys: Dict[str, str] = {}
    n_lato_ph = 0
    n_lato_ridondante = 0
    for core in lines:
        try:
            from core.soap_conformita_rimedi import _e_frammento_anamnesi

            if _e_frammento_anamnesi(core):
                out.append(
                    _violation(
                        V_ANAM_FRAMMENTO,
                        severita=SEVERITA_HARD,
                        messaggio=_messaggio_regola(
                            V_ANAM_FRAMMENTO,
                            "Anamnesi: bullet frammento/relativa orfana (non atomo clinico).",
                        ),
                        evidenza_hash=_hash(core),
                        meta={"regola": V_ANAM_FRAMMENTO, "excerpt": core[:120]},
                    )
                )
                continue
        except Exception:
            pass
        if rx_lato_ph.search(core):
            n_lato_ph += 1
            try:
                from core.soap_conformita_rimedi import _RX_LATERALITA_CHIARA

                if _RX_LATERALITA_CHIARA.search(rx_lato_ph.sub(" ", core)):
                    n_lato_ridondante += 1
            except Exception:
                pass
        if rx_fisio.search(core) and rx_img.search(core):
            out.append(
                _violation(
                    V_ANAM_MASHUP_FISIO_IMAGING,
                    severita=SEVERITA_HARD,
                    messaggio=_messaggio_regola(
                        V_ANAM_MASHUP_FISIO_IMAGING,
                        "Anamnesi: fisio/percorso cure mashup con imaging nello stesso bullet.",
                    ),
                    evidenza_hash=_hash(core),
                    meta={"regola": V_ANAM_MASHUP_FISIO_IMAGING},
                )
            )
        if rx_diag.search(core) and rx_img.search(core) and len(core) > 80:
            out.append(
                _violation(
                    V_ANAM_DIAGNOSI_IMAGING_MASH,
                    severita=SEVERITA_HARD,
                    messaggio=_messaggio_regola(
                        V_ANAM_DIAGNOSI_IMAGING_MASH,
                        "Anamnesi: diagnosi e referto imaging fusi in un solo bullet (spezzare/dedup).",
                    ),
                    evidenza_hash=_hash(core),
                    meta={"regola": V_ANAM_DIAGNOSI_IMAGING_MASH},
                )
            )
        try:
            from core.soap_conformita_rimedi import _imaging_key, _evento_trauma_key

            ik = _imaging_key(core)
            tk = _evento_trauma_key(core)
        except Exception:
            ik = ""
            tk = ""
        if ik:
            if ik in img_keys:
                out.append(
                    _violation(
                        V_ANAM_IMAGING_DUPLICATO,
                        severita=SEVERITA_HARD,
                        messaggio=_messaggio_regola(
                            V_ANAM_IMAGING_DUPLICATO,
                            "Anamnesi: esame imaging duplicato (stesso distretto/livello).",
                        ),
                        evidenza_hash=_hash(ik + core),
                        meta={"regola": V_ANAM_IMAGING_DUPLICATO, "key": ik},
                    )
                )
            else:
                img_keys[ik] = core
        if tk and not tk.endswith(":na:") and not str(tk).startswith("incidente:"):
            if tk in trauma_keys:
                out.append(
                    _violation(
                        V_ANAM_TRAUMA_DUPLICATO,
                        severita=SEVERITA_HARD,
                        messaggio=_messaggio_regola(
                            V_ANAM_TRAUMA_DUPLICATO,
                            "Anamnesi: stesso trauma/arto in più bullet.",
                        ),
                        evidenza_hash=_hash(tk + core),
                        meta={"regola": V_ANAM_TRAUMA_DUPLICATO, "key": tk},
                    )
                )
            else:
                trauma_keys[tk] = core
    if n_lato_ph >= 1:
        out.append(
            _violation(
                V_ANAM_LATO_PLACEHOLDER,
                severita=SEVERITA_HARD if (n_lato_ph >= 2 or n_lato_ridondante) else SEVERITA_SOFT,
                messaggio=_messaggio_regola(
                    V_ANAM_LATO_PLACEHOLDER,
                    f"Anamnesi: placeholder (lato?) residui ({n_lato_ph}).",
                ),
                evidenza_hash=_hash(storia),
                meta={
                    "regola": V_ANAM_LATO_PLACEHOLDER,
                    "count": n_lato_ph,
                    "ridondanti": n_lato_ridondante,
                },
            )
        )
    return out


def _check_red_flags(soap: dict) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    rf = soap.get("red_flags") or soap.get("red_flags_detected")
    if not isinstance(rf, list):
        ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
        rf = ass.get("red_flags") if isinstance(ass, dict) else None
    if not isinstance(rf, list):
        return out
    sintomi = _sintomi_text(soap)
    storia = _storia_text(soap)
    blob = f"{sintomi}\n{storia}"
    for item in rf:
        if not isinstance(item, dict):
            continue
        motivo = _norm(item.get("motivo") or item.get("motivo_clinico") or item.get("testo") or "")
        cat = _norm(item.get("categoria") or item.get("tipo") or "")
        if "intestin" in motivo or "intestin" in cat:
            if _RX_NEGAZIONE_INTESTINO.search(blob):
                out.append(
                    _violation(
                        V_RF_SU_NEGAZIONE,
                        severita=SEVERITA_HARD,
                        messaggio="Red flag 'intestino' su testo che nega disturbi intestinali.",
                        evidenza_hash=_hash(motivo),
                    )
                )
    return out


def valuta_conformita_soap_codici(
    soap: Any,
    codici: Any = None,
    *,
    learn: bool = True,
    db_manager: Any = None,
    user_id: Any = None,
) -> Dict[str, Any]:
    """
    Esegue il gate. Ritorna report con esito e violazioni.

    Se ``learn`` e gate abilitato, registra pattern in memoria apprendimento.
    """
    report: Dict[str, Any] = {
        "esito": ESITO_OK,
        "n_hard": 0,
        "n_soft": 0,
        "violazioni": [],
        "enabled": conformita_gate_enabled(),
    }
    if not conformita_gate_enabled():
        return report
    if not isinstance(soap, dict):
        report["esito"] = ESITO_WARNING
        report["violazioni"] = [
            _violation(
                "SOAP_ASSENTE",
                severita=SEVERITA_SOFT,
                messaggio="SOAP non disponibile per il gate.",
            )
        ]
        report["n_soft"] = 1
        return report

    if codici is None:
        codici = soap.get("classificazione_icd") or soap.get("codici_icd") or []

    violazioni: List[Dict[str, Any]] = []
    violazioni.extend(_check_s(soap))
    violazioni.extend(_check_anamnesi(soap))
    violazioni.extend(_check_codici(soap, list(codici or [])))
    violazioni.extend(_check_red_flags(soap))

    # Dedup per code+hash
    seen: set = set()
    uniq: List[Dict[str, Any]] = []
    for v in violazioni:
        k = (v.get("code"), v.get("evidenza_hash"), v.get("messaggio"))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(v)

    # Catalogo builtin + pattern Approved: soft → hard
    try:
        from core.soap_conformita_apprendimento import regole_hard_da_apprendimento

        hard_map = regole_hard_da_apprendimento()
        if hard_map:
            for v in uniq:
                if v.get("code") in hard_map and v.get("severita") != SEVERITA_HARD:
                    v["severita"] = SEVERITA_HARD
                    v["meta"] = dict(v.get("meta") or {})
                    v["meta"]["severita_da_apprendimento"] = True
    except Exception:
        pass

    n_hard = sum(1 for v in uniq if v.get("severita") == SEVERITA_HARD)
    n_soft = sum(1 for v in uniq if v.get("severita") == SEVERITA_SOFT)
    # Staging: ≥2 hard → blocco (export/pipeline); 1 hard → warning.
    # Override: ANETOMY_SOAP_CONFORMITA_BLOCCO_MIN_HARD (default 2).
    try:
        blocco_min = int(os.getenv("ANETOMY_SOAP_CONFORMITA_BLOCCO_MIN_HARD", "2") or "2")
    except Exception:
        blocco_min = 2
    blocco_min = max(1, blocco_min)
    if n_hard >= blocco_min:
        esito = ESITO_BLOCCO
    elif n_hard >= 1:
        esito = ESITO_WARNING
    elif n_soft >= 1:
        esito = ESITO_WARNING
    else:
        esito = ESITO_OK

    report.update(
        {
            "esito": esito,
            "n_hard": n_hard,
            "n_soft": n_soft,
            "violazioni": uniq,
            "regole": sorted({str(v.get("code") or "") for v in uniq if v.get("code")}),
        }
    )

    if learn:
        try:
            from core.soap_conformita_regole import assicura_regole_builtin_apprendimento

            assicura_regole_builtin_apprendimento()
        except Exception:
            pass
    if learn and uniq:
        try:
            from core.soap_conformita_apprendimento import registra_violazioni_apprendimento

            registra_violazioni_apprendimento(
                uniq,
                contesto={"esito": esito, "n_hard": n_hard, "n_soft": n_soft},
                db_manager=db_manager,
                user_id=user_id,
            )
        except Exception:
            pass

    return report


def allega_report_a_soap(soap: dict, report: Dict[str, Any]) -> dict:
    """Persiste il report in ``soap['_conformita_gate']`` (metadato, non clinico)."""
    if not isinstance(soap, dict):
        return soap
    soap["_conformita_gate"] = {
        "esito": report.get("esito"),
        "n_hard": report.get("n_hard"),
        "n_soft": report.get("n_soft"),
        "violazioni": [
            {
                "code": v.get("code"),
                "severita": v.get("severita"),
                "messaggio": v.get("messaggio"),
                "evidenza_hash": v.get("evidenza_hash"),
                "meta": v.get("meta") or {},
            }
            for v in (report.get("violazioni") or [])
        ],
        "regole": report.get("regole") or [],
    }
    return soap


def conformita_block_export_enabled() -> bool:
    raw = os.getenv("ANETOMY_SOAP_CONFORMITA_BLOCK_EXPORT", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def esegui_gate_post_pipeline(
    soap: Any,
    codici: Any = None,
    *,
    db_manager: Any = None,
    user_id: Any = None,
    applica_rimedi: bool = True,
    learn: bool = True,
) -> Tuple[Any, Any, Dict[str, Any]]:
    """
    Hook post sync/polish:
      1) gate sul testo *prima* dei rimedi (il motore riconosce le regole violate);
      2) rimedi deterministici;
      3) gate sul testo pulito (esito export);
      4) allega report su soap.
    """
    rimedi_stats: Dict[str, int] = {}
    report_pre: Optional[Dict[str, Any]] = None
    if applica_rimedi and isinstance(soap, dict):
        report_pre = valuta_conformita_soap_codici(
            soap,
            codici,
            learn=learn,
            db_manager=db_manager,
            user_id=user_id,
        )
        try:
            from core.soap_conformita_rimedi import applica_rimedi_conformita

            soap, codici, rimedi_stats = applica_rimedi_conformita(soap, codici)
        except Exception:
            rimedi_stats = {}

    report = valuta_conformita_soap_codici(
        soap,
        codici,
        learn=False if report_pre is not None else learn,
        db_manager=db_manager,
        user_id=user_id,
    )
    report["rimedi"] = rimedi_stats
    if report_pre is not None:
        report["pre_rimedi"] = {
            "esito": report_pre.get("esito"),
            "n_hard": report_pre.get("n_hard"),
            "n_soft": report_pre.get("n_soft"),
            "regole": report_pre.get("regole") or [],
            "violazioni": [
                {
                    "code": v.get("code"),
                    "severita": v.get("severita"),
                    "messaggio": v.get("messaggio"),
                    "meta": v.get("meta") or {},
                }
                for v in (report_pre.get("violazioni") or [])
            ],
        }
    if isinstance(soap, dict):
        allega_report_a_soap(soap, report)
        soap["_conformita_gate"]["rimedi"] = rimedi_stats
        if report.get("pre_rimedi"):
            soap["_conformita_gate"]["pre_rimedi"] = report["pre_rimedi"]
    return soap, codici, report


def assert_conformita_per_export(
    soap: Any,
    codici: Any = None,
    *,
    applica_rimedi: bool = True,
) -> Tuple[Any, Any, Dict[str, Any]]:
    """
    Per export PDF: applica rimedi + gate; se esito blocco e flag ON → eccezione.
    """
    soap, codici, report = esegui_gate_post_pipeline(
        soap,
        codici,
        applica_rimedi=applica_rimedi,
        learn=True,
    )
    if (
        conformita_gate_enabled()
        and conformita_block_export_enabled()
        and report.get("esito") == ESITO_BLOCCO
    ):
        from core.soap_conformita_rimedi import ConformitaExportBlocked

        raise ConformitaExportBlocked(report)
    return soap, codici, report
