# -*- coding: utf-8 -*-
"""
Composizione ``storia_clinica`` longitudinale (S-STORIA-01).

Ordine obbligatorio:
  1. Anamnesi patologica remota — malattie, traumi, interventi chirurgici (baseline clinica).
  2. Comorbidità e terapia cronica.
  3. Esami/referti in anamnesi.
  4. **In coda** — archivio «Motivazioni di consulto nel percorso» (sedute precedenti).

La baseline non è un rimando: va elencata anche nelle sedute evolutive/referto, ereditando
dalla SOAP precedente (wording fedele) e dal Core Anamnesis solo per fatti mancanti.
Nelle sedute evolutive, senza novità anamnestiche, il testo della remota resta quello
già compilato (tipicamente al primo colloquio), senza riscrittura/riordino.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_HEADER_COMORB = re.compile(r"(?i)^comorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*")
_RX_EVO_LEAK = re.compile(r"(?i)\bevoluzione\s+rispetto\s+seduta\s+precedente\b")
_RX_INTERVENTO_ORTOPEDICO = re.compile(
    r"(?i)\b(?:intervent|operat|chirurg|ricostruz|lca|legament\w*\s+crociat|menisc)\b"
)
_RX_DISTRETTO_INTERVENTO = re.compile(
    r"(?i)\b(?:ginocchi[oi]|anca|spalla|gomito|polso|cavigli[ae]|lombare|rachide)\b"
)


def _consolida_interventi_ripetuti(lines: List[str]) -> List[str]:
    """Un solo bullet per distretto quando più righe descrivono lo stesso intervento."""
    if len(lines) <= 1:
        return list(lines or [])
    # Prima occorrenza per distretto: mantiene l'ordine di input (carry evolutivo).
    first_idx: Dict[str, int] = {}
    clusters: Dict[str, List[str]] = {}
    others: List[Tuple[int, str]] = []
    for i, raw in enumerate(lines):
        s = str(raw or "").strip()
        if not s:
            continue
        if re.match(r"(?i)^fisioterapia\b", s):
            others.append((i, s))
            continue
        if _RX_INTERVENTO_ORTOPEDICO.search(s) and _RX_DISTRETTO_INTERVENTO.search(s):
            m = _RX_DISTRETTO_INTERVENTO.search(s)
            key = (m.group(0) if m else "generico").lower()
            clusters.setdefault(key, []).append(s)
            first_idx.setdefault(key, i)
        else:
            others.append((i, s))
    chosen: List[Tuple[int, str]] = list(others)
    for key, group in clusters.items():
        if len(group) == 1:
            chosen.append((first_idx[key], group[0]))
            continue
        best = max(
            group,
            key=lambda x: (
                len(x),
                bool(re.search(r"(?i)\blca\b|menisc|ricostruz", x)),
                bool(re.search(r"(?i)\b\d{4}|\d+\s*-\s*\d+\s+anni", x)),
            ),
        )
        chosen.append((first_idx[key], best))
    chosen.sort(key=lambda t: t[0])
    return [t[1] for t in chosen]


def _depura_righe_baseline_anamnesi(lines: List[str]) -> Tuple[List[str], List[str]]:
    """Filtra sintomi/ASR e smista farmaci prima della composizione finale."""
    try:
        from core.storia_clinica_format import smista_righe_anamnesi_remota

        anam, comorb = smista_righe_anamnesi_remota(lines)
    except Exception:
        anam, comorb = list(lines or []), []
    anam = _consolida_interventi_ripetuti(anam)
    cleaned: List[str] = []
    for raw in anam:
        s = re.sub(r"(?i),\s*(?:terapia|trattamento)\.?\s*$", "", str(raw or "").strip()).strip(" ,;.")
        s = re.sub(r"(?i),\s*gravidanz\w*\.?\s*$", "", s).strip(" ,;.")
        if re.search(r"(?i)^gravidanz\w*\.?\s*$", s):
            continue
        if len(s) >= 10:
            cleaned.append(s)
    return cleaned, comorb


def _normalizza_righe_baseline(lines: List[str]) -> Tuple[List[str], List[str]]:
    """Spezza run-on, rimuove leak evolutivo, filtra sintomi/ASR e consolida interventi."""
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        s = _RX_HEADER_COMORB.sub("", s).strip()
        s = s.lstrip("-•* ").strip()
        if _RX_EVO_LEAK.search(s):
            parts = re.split(r"(?<=[.!?])\s+|\s+-\s+", s)
            for p in parts:
                p = p.strip()
                if len(p) >= 12 and not _RX_EVO_LEAK.search(p):
                    out.append(p)
            continue
        if " - " in s and s.count(" - ") >= 1:
            for p in re.split(r"\s+-\s+", s):
                p = _RX_HEADER_COMORB.sub("", p).strip()
                if len(p) >= 12:
                    out.append(p)
            continue
        if len(s) >= 8:
            out.append(s)
    try:
        from core.soap_subjective_separation import filtra_righe_storia_clinica

        out = filtra_righe_storia_clinica(out)
    except Exception:
        out = [x for x in out if not _RX_EVO_LEAK.search(x)]
    anam, _spill = _depura_righe_baseline_anamnesi(out)
    return _dedupe_lines(anam), _dedupe_lines(_spill, max_items=12)


_RX_SEDUTA_ARCHIVIO = re.compile(r"(?i)^seduta\s+\d")
_RX_MOTIVAZIONI_INLINE = re.compile(r"(?i)motivazioni\s+di\s+consulto\s+nel\s+percorso")
_RX_BASELINE_CLINICA = re.compile(
    r"(?i)\b("
    r"intervent|operat|chirurg|frattur|protesi|artroscop|meniscectom|"
    r"ricostruz|LCA|ligament|tiroidectom|carcinom|euthyrox|farmac|terapia|"
    r"comorbid|patolog|trauma|incident|ernia|artros|lombalg|distec"
    r")\b"
)


def _lines_from_blob(blob: str) -> List[str]:
    out: List[str] = []
    for ln in (blob or "").replace("\r\n", "\n").split("\n"):
        s = ln.strip().lstrip("-•* ").strip()
        if s:
            out.append(s)
    return out


def _dedupe_lines(
    lines: List[str],
    *,
    max_items: int = 24,
    min_len: int = 8,
) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in lines:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;.")
        if len(s) < min_len:
            continue
        k = s.lower()[:140]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def _linea_e_archivio_motivo(line: str) -> bool:
    s = str(line or "").strip()
    if not s:
        return False
    if _RX_SEDUTA_ARCHIVIO.search(s):
        return True
    if _RX_MOTIVAZIONI_INLINE.search(s):
        return True
    return False


def _linea_e_baseline_clinica(line: str) -> bool:
    s = str(line or "").strip()
    if not s or _linea_e_archivio_motivo(s):
        return False
    return bool(_RX_BASELINE_CLINICA.search(s))


def _with_conn(db: Any):
    """Connessione sqlite (raw o da db manager)."""
    if hasattr(db, "get_connection"):
        return db.get_connection()
    return db


def _previous_colloquio_id_conn(conn: Any, paziente_id: str, colloquio_id_escluso: Any) -> Optional[int]:
    """Colloquio precedente **con analisi SOAP** (cronologico), non l'ultimo id diverso."""
    excl = colloquio_id_escluso if colloquio_id_escluso is not None else -1
    data_corrente = None
    if excl not in (-1, None, ""):
        try:
            row_d = conn.execute(
                "SELECT data_colloquio FROM colloqui WHERE id = ?",
                (int(excl),),
            ).fetchone()
            data_corrente = row_d[0] if row_d else None
        except Exception:
            data_corrente = None
    if data_corrente:
        row = conn.execute(
            """
            SELECT a.colloquio_id
            FROM analisi a
            JOIN colloqui c ON c.id = a.colloquio_id
            WHERE a.paziente_id = ?
              AND a.colloquio_id != ?
              AND a.analisi_soap IS NOT NULL
              AND TRIM(a.analisi_soap) != ''
              AND c.data_colloquio < ?
            ORDER BY c.data_colloquio DESC, a.id DESC
            LIMIT 1
            """,
            (str(paziente_id), int(excl), data_corrente),
        ).fetchone()
        if row and row[0] is not None:
            return int(row[0])
    row = conn.execute(
        """
        SELECT a.colloquio_id
        FROM analisi a
        JOIN colloqui c ON c.id = a.colloquio_id
        WHERE a.paziente_id = ?
          AND a.colloquio_id != ?
          AND a.analisi_soap IS NOT NULL
          AND TRIM(a.analisi_soap) != ''
        ORDER BY c.data_colloquio DESC, a.id DESC
        LIMIT 1
        """,
        (str(paziente_id), int(excl)),
    ).fetchone()
    return int(row[0]) if row and row[0] is not None else None


def _core_anamnesi_json_conn(conn: Any, paziente_id: str) -> List[str]:
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        pid = norm_codice_paziente(paziente_id) if paziente_id else ""
        if not pid:
            return []
        row = conn.execute(
            "SELECT core_anamnesi_json FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
            (pid,),
        ).fetchone()
        if not row or not row[0]:
            return []
        import json

        data = json.loads(row[0])
        voci = data.get("voci") if isinstance(data, dict) else []
        return [str(v.get("t") or "").strip() for v in voci if isinstance(v, dict) and v.get("t")]
    except Exception:
        return []


def _parse_sezioni_storia(
    storia: str,
    *,
    preserva_voci_curate: bool = False,
) -> Dict[str, List[str]]:
    """Estrae blocchi baseline da testo storia (Copia o ### markdown).

    ``preserva_voci_curate=True``: la storia è già curata (persistita in S /
    voci del profilo paziente) e il parse non deve perdere righe corte o senza
    «ancora clinica» da corpus.
    """
    from core.seduta_percorso_clinico import estrai_motivazioni_da_storia, rimuovi_sezione_motivazioni

    raw = rimuovi_sezione_motivazioni(storia or "").strip()
    motivazioni = estrai_motivazioni_da_storia(storia or "")

    anam: List[str] = []
    comorb: List[str] = []
    esami: List[str] = []
    iter_problema = ""

    if raw:
        try:
            from core.copia_anamnesi_normalize import parse_copia_anamnesi_section

            parsed = parse_copia_anamnesi_section(
                raw, preserva_voci_curate=preserva_voci_curate
            )
            anam = [
                x
                for x in _lines_from_blob("\n".join(f"- {y}" for y in (parsed.get("anamnesi_remota") or [])))
                if not _linea_e_archivio_motivo(x)
            ]
            for raw_line in _lines_from_blob(
                "\n".join(f"- {y}" for y in (parsed.get("anamnesi_remota") or []))
            ):
                if _linea_e_archivio_motivo(raw_line):
                    m = re.search(r"(?i)(seduta\s+.+)$", raw_line)
                    if m:
                        motivazioni.append(m.group(1).strip())
            # parse_copia può troncare «Motivazioni… - Seduta …»: recupera dal testo grezzo
            for raw_line in _lines_from_blob(storia or ""):
                if not _linea_e_archivio_motivo(raw_line):
                    continue
                m = re.search(r"(?i)(seduta\s+.+)$", raw_line)
                if m:
                    motivazioni.append(m.group(1).strip())
            comorb = _lines_from_blob(
                "\n".join(f"- {y}" for y in (parsed.get("comorbidita") or []))
            )
            esami = _lines_from_blob("\n".join(f"- {y}" for y in (parsed.get("esami") or [])))
            iter_problema = str(parsed.get("iter_problema") or "").strip()
        except Exception:
            pass

    if not iter_problema and raw:
        try:
            from core.copia_anamnesi_normalize import _extract_iter_block

            _, iter_problema = _extract_iter_block(raw)
        except Exception:
            pass

    if not anam and raw:
        try:
            from core.step1_soap_bozza_evolutiva import _pick_section, _section_map_storia

            sec = _section_map_storia(raw)
            anam = [
                x
                for x in _lines_from_blob(_pick_section(sec, "anamnesi", "baseline", "remota", "antecedent"))
                if not _linea_e_archivio_motivo(x)
            ]
            if not comorb:
                comorb = _lines_from_blob(_pick_section(sec, "comorbid", "farmaci"))
            if not esami:
                esami = _lines_from_blob(_pick_section(sec, "esami"))
        except Exception:
            pass

    _min_len = 3 if preserva_voci_curate else 8
    return {
        "anamnesi_remota": _dedupe_lines(anam, min_len=_min_len),
        "comorbidita": _dedupe_lines(comorb, min_len=_min_len),
        "esami": _dedupe_lines(esami, max_items=16, min_len=_min_len),
        "motivazioni": _dedupe_lines(motivazioni, max_items=16),
        "iter_problema": iter_problema,
    }


def _voci_baseline_da_core(db: Any, paziente_id: Optional[str]) -> Tuple[List[str], List[str]]:
    """Voci Core Anamnesis → (anamnesi remota, comorbidità)."""
    if not db or not paziente_id:
        return [], []
    try:
        from core.anamnesi_master_core import (
            carica_master_dict,
            deduplica_elenco_anamnesi_testualmente,
            _escluso_da_anamnesi_remota_per_transitorieta,
            _sembra_frammento_repository_meso,
            _sembra_trascrizione_asr_o_dialogo,
        )

        master = carica_master_dict(db, paziente_id)
        raw_voci = master.get("voci") if isinstance(master.get("voci"), list) else []
        if not raw_voci:
            conn = _with_conn(db)
            if hasattr(conn, "__enter__"):
                with conn as c:
                    texts = _core_anamnesi_json_conn(c, paziente_id)
            else:
                texts = _core_anamnesi_json_conn(conn, paziente_id)
            raw_voci = [{"t": t} for t in texts]
        anam: List[str] = []
        comorb: List[str] = []
        for v in raw_voci:
            if not isinstance(v, dict):
                continue
            t = str(v.get("t") or "").strip()
            if len(t) < 8 or _sembra_trascrizione_asr_o_dialogo(t):
                continue
            if _escluso_da_anamnesi_remota_per_transitorieta(t):
                continue
            if _sembra_frammento_repository_meso(t):
                continue
            try:
                from core.storia_clinica_format import _is_riga_esclusa_anamnesi_remota

                if _is_riga_esclusa_anamnesi_remota(t):
                    continue
            except Exception:
                pass
            if re.search(r"(?i)\b(comorbidit|farmaci|terapia\s+cronica)\b", t):
                comorb.append(t)
            elif _linea_e_baseline_clinica(t) or not _linea_e_archivio_motivo(t):
                anam.append(t)
        from core.storia_clinica_format import filtra_righe_comorbidita

        return (
            deduplica_elenco_anamnesi_testualmente(anam)[:20],
            filtra_righe_comorbidita(
                deduplica_elenco_anamnesi_testualmente(comorb)[:12]
            ),
        )
    except Exception:
        return [], []


def _merge_line_lists(*groups: List[str]) -> List[str]:
    return _dedupe_lines([x for g in groups for x in (g or [])])


def _simile_linee_baseline(a: str, b: str) -> bool:
    """True se due bullet descrivono lo stesso fatto (preferisci wording precedente)."""
    sa, sb = str(a or "").strip(), str(b or "").strip()
    if not sa or not sb:
        return False
    if sa.lower() == sb.lower():
        return True
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico

        return bool(_simile_fatto_anamnestico(sa, sb))
    except Exception:
        ka = re.sub(r"\s+", " ", sa.lower())[:120]
        kb = re.sub(r"\s+", " ", sb.lower())[:120]
        return bool(ka and kb and (ka in kb or kb in ka))


def _merge_prefer_prev_wording(*groups: List[str], max_items: int = 40) -> List[str]:
    """
    Accumula voci mantenendo il testo del primo gruppo (SOAP precedente).
    Appende solo fatti davvero nuovi dalle liste successive.
    """
    out: List[str] = []
    for g in groups:
        for raw in g or []:
            s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;.")
            if len(s) < 8:
                continue
            if any(_simile_linee_baseline(s, existing) for existing in out):
                continue
            out.append(s)
            if len(out) >= max_items:
                return out
    return out


def _linee_novita_rispetto(candidate: List[str], baseline: List[str]) -> List[str]:
    """Sottoinsieme di ``candidate`` non già coperto da ``baseline``."""
    return [
        x
        for x in (candidate or [])
        if str(x or "").strip()
        and not any(_simile_linee_baseline(x, b) for b in (baseline or []))
    ]


def baseline_sufficiente(anamnesi: List[str]) -> bool:
    """Almeno una voce di baseline clinica (non solo archivio motivi)."""
    clin = [x for x in anamnesi if _linea_e_baseline_clinica(x)]
    return len(clin) >= 1 or (
        len([x for x in anamnesi if not _linea_e_archivio_motivo(x)]) >= 2
    )


def compone_storia_clinica_structured(
    *,
    anamnesi_remota: List[str],
    comorbidita: List[str],
    esami: List[str],
    motivazioni: Optional[List[str]] = None,
    iter_problema: str = "",
    preserve_anamnesi_order: bool = False,
) -> str:
    """Ricostruisce storia con baseline strutturata e archivio motivi in coda."""
    from core.copia_anamnesi_normalize import rebuild_storia_clinica_soap
    from core.seduta_percorso_clinico import sezione_storia_motivazioni_percorso

    anam_src = [
        x for x in (anamnesi_remota or []) if not _linea_e_archivio_motivo(str(x or ""))
    ]
    anam_clean = _consolida_interventi_ripetuti(_dedupe_lines(anam_src))
    comorb_clean = _dedupe_lines(comorbidita or [])
    try:
        from core.anamnesi_master_core import deduplica_elenco_anamnesi_testualmente

        comorb_clean = deduplica_elenco_anamnesi_testualmente(comorb_clean)[:24]
    except Exception:
        pass
    body = rebuild_storia_clinica_soap(
        {
            "anamnesi_remota": anam_clean,
            "comorbidita": comorb_clean,
            "esami": _dedupe_lines(esami or [], max_items=16),
            "iter_problema": str(iter_problema or "").strip(),
        },
        preserve_anamnesi_order=preserve_anamnesi_order,
    )
    mot = _dedupe_lines(list(motivazioni or []), max_items=16)
    mot = [x for x in mot if _linea_e_archivio_motivo(x) or len(x) > 20]
    try:
        from core.storia_clinica_format import format_motivazioni_percorso_bullets

        mot = format_motivazioni_percorso_bullets(mot)
    except Exception:
        pass
    sec = sezione_storia_motivazioni_percorso(mot) if mot else ""
    if body and sec:
        return f"{body.strip()}\n\n{sec.strip()}".strip()
    return (body or sec or "").strip()


def arricchisci_storia_baseline_longitudinale(
    storia: str,
    *,
    prev_storia: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> str:
    """
    S-STORIA-01: garantisce baseline clinica strutturata + archivio motivi in coda.
    """
    cur = _parse_sezioni_storia(storia or "")
    prev = _parse_sezioni_storia(prev_storia or "") if (prev_storia or "").strip() else {
        "anamnesi_remota": [],
        "comorbidita": [],
        "esami": [],
        "motivazioni": [],
    }

    estr_anam: List[str] = []
    estr_com: List[str] = []
    estr_ex: List[str] = []
    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato") or {}
        if isinstance(estr, dict):
            estr_anam = _lines_from_blob(
                "\n".join(f"- {x}" for x in (estr.get("anamnesi_patologica_remota") or []))
            )
            try:
                from core.anamnesi_step1_align import integra_linee_anamnesi_patologica_da_step1

                estr_anam = integra_linee_anamnesi_patologica_da_step1(estr_anam, step1_parsed)
            except Exception:
                pass
            estr_com = _lines_from_blob(
                "\n".join(
                    f"- {x}" for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
                )
            )
            estr_ex = _lines_from_blob(
                "\n".join(f"- {x}" for x in (estr.get("esami_referti_citati") or []))
            )

    core_anam, core_com = _voci_baseline_da_core(db, paziente_id)

    # Preferisci wording SOAP precedente; Step 1 / corrente / Core solo se novità.
    novel_estr = _linee_novita_rispetto(estr_anam, prev["anamnesi_remota"])
    novel_cur = _linee_novita_rispetto(cur["anamnesi_remota"], prev["anamnesi_remota"])
    prev_ok = baseline_sufficiente(prev["anamnesi_remota"])
    # Carry-forward fedele se baseline precedente basta e non ci sono novità anamnestiche.
    preserve_order = bool(prev_ok and not novel_estr and not novel_cur)

    if preserve_order:
        anam, spill_anam = _depura_righe_baseline_anamnesi(list(prev["anamnesi_remota"]))
        anam = _dedupe_lines(anam)
        spill_anam = _dedupe_lines(spill_anam, max_items=12)
    else:
        anam_merged = _merge_prefer_prev_wording(
            prev["anamnesi_remota"], cur["anamnesi_remota"], estr_anam
        )
        anam, spill_anam = _normalizza_righe_baseline(anam_merged)

    if core_anam:
        novel_core = _linee_novita_rispetto(core_anam, anam)
        if novel_core:
            # Appendi solo fatti nuovi; mantieni wording/ordine della baseline precedente.
            anam = _merge_prefer_prev_wording(anam, novel_core)
            spill_extra = _linee_novita_rispetto(
                _depura_righe_baseline_anamnesi(novel_core)[1], spill_anam
            )
            if spill_extra:
                spill_anam = _merge_prefer_prev_wording(spill_anam, spill_extra)

    # Comorbidità: non usare `_normalizza_righe_baseline` (filtri anamnesi scartano PSA/lab).
    comorb_merged = _merge_prefer_prev_wording(
        prev["comorbidita"], cur["comorbidita"], estr_com, core_com, spill_anam
    )
    try:
        from core.storia_clinica_format import (
            _promuovi_voci_cliniche_da_comorb_ad_anam,
            espandi_righe_farmaci_comorbidita,
            filtra_righe_comorbidita,
            smista_righe_anamnesi_remota,
        )

        comorb = filtra_righe_comorbidita(espandi_righe_farmaci_comorbidita(comorb_merged))
        anam, comorb = _promuovi_voci_cliniche_da_comorb_ad_anam(anam, comorb)
        # Farmaci/terapie restano solo in comorbidità (no doppio in anamnesi).
        anam, spill_farm = smista_righe_anamnesi_remota(anam)
        comorb = filtra_righe_comorbidita(list(comorb or []) + list(spill_farm or []))
    except Exception:
        comorb = _dedupe_lines(comorb_merged, max_items=16)
    esami = _dedupe_lines(
        _merge_prefer_prev_wording(prev["esami"], cur["esami"], estr_ex),
        max_items=16,
    )
    try:
        from core.storia_clinica_format import format_esami_bullets

        esami = format_esami_bullets(esami, preserve_order=True)
    except Exception:
        pass
    motivazioni = _merge_line_lists(prev["motivazioni"], cur["motivazioni"])

    return compone_storia_clinica_structured(
        anamnesi_remota=anam,
        comorbidita=comorb,
        esami=esami,
        motivazioni=motivazioni,
        preserve_anamnesi_order=preserve_order,
    )


def load_previous_soap_context(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any = None,
) -> Dict[str, str]:
    """SOAP precedente: storia, motivo seduta (S), periodo display."""
    out = {"storia": "", "motivo": "", "periodo": ""}
    if db is None or not paziente_id:
        return out
    try:
        conn_cm = _with_conn(db)
        if hasattr(conn_cm, "__enter__"):
            with conn_cm as conn:
                cid = _previous_colloquio_id_conn(conn, paziente_id, colloquio_id_escluso)
                if not cid:
                    return out
                row = conn.execute(
                    "SELECT analisi_soap, data_colloquio FROM analisi a "
                    "JOIN colloqui c ON c.id=a.colloquio_id "
                    "WHERE a.colloquio_id=? ORDER BY a.id DESC LIMIT 1",
                    (int(cid),),
                ).fetchone()
        else:
            conn = conn_cm
            cid = _previous_colloquio_id_conn(conn, paziente_id, colloquio_id_escluso)
            if not cid:
                return out
            row = conn.execute(
                "SELECT analisi_soap, data_colloquio FROM analisi a "
                "JOIN colloqui c ON c.id=a.colloquio_id "
                "WHERE a.colloquio_id=? ORDER BY a.id DESC LIMIT 1",
                (int(cid),),
            ).fetchone()
        if not row or not row[0]:
            return out
        import json

        soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        if isinstance(soap, dict):
            sub = soap.get("subjective") or {}
            if isinstance(sub, dict):
                out["storia"] = str(sub.get("storia_clinica") or "").strip()
                out["motivo"] = str(sub.get("descrizione_sintomi") or "").strip()
        if len(row) > 1 and row[1]:
            try:
                from models.colloqui import ColloquioModel

                out["periodo"] = ColloquioModel(db).formatta_data_per_visualizzazione(row[1])
            except Exception:
                out["periodo"] = str(row[1])[:16]
        return out
    except Exception:
        return out


def load_previous_storia_clinica(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any = None,
) -> str:
    """Storia clinica dalla SOAP del colloquio precedente (sqlite/db manager)."""
    if db is None or not paziente_id:
        return ""
    try:
        conn_cm = _with_conn(db)
        if hasattr(conn_cm, "__enter__"):
            with conn_cm as conn:
                cid = _previous_colloquio_id_conn(conn, paziente_id, colloquio_id_escluso)
                if not cid:
                    return ""
                row = conn.execute(
                    "SELECT analisi_soap FROM analisi WHERE colloquio_id=? ORDER BY id DESC LIMIT 1",
                    (int(cid),),
                ).fetchone()
        else:
            conn = conn_cm
            cid = _previous_colloquio_id_conn(conn, paziente_id, colloquio_id_escluso)
            if not cid:
                return ""
            row = conn.execute(
                "SELECT analisi_soap FROM analisi WHERE colloquio_id=? ORDER BY id DESC LIMIT 1",
                (int(cid),),
            ).fetchone()
        if not row or not row[0]:
            return ""
        import json

        soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        if not isinstance(soap, dict):
            return ""
        sub = soap.get("subjective") or {}
        return str(sub.get("storia_clinica") or "").strip() if isinstance(sub, dict) else ""
    except Exception:
        return ""
