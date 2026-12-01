# -*- coding: utf-8 -*-
"""
Riorganizza `estratto_strutturato` quando il modello mescola array (primo colloquio).

Sposta iter/visite da sintomi_attuali → storia_recente; remoto → anamnesi;
comprime template «Trattamento per problematiche…».
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from core.step1_storia_filter import (
    collapse_trattamento_problematiche_spam,
    count_trattamento_template_spam,
    dedupe_lines,
    filter_storia_recente_antiloop,
    is_piano_hint_line,
    is_trattamento_problematiche_template,
)

def _riga_promuovibile_ad_anamnesi_remota(line: str) -> bool:
    """Recupera traumi/interventi/patologie finiti per errore in sintomi o storia."""
    s = str(line or "").strip()
    if not s:
        return False
    try:
        from core.step1_soggettivo_split import is_riga_limitazione_funzionale_paziente

        if is_riga_limitazione_funzionale_paziente(s):
            return False
    except Exception:
        pass
    try:
        from core.anamnesi_remota_eventi import is_evento_anamnesi_remota

        return is_evento_anamnesi_remota(s)
    except Exception:
        return bool(
            re.search(
                r"(?i)\b("
                r"protesi|frattur|intervent|artroscop|meniscectom|commozion|"
                r"distacco\s+epifisario|coxartrosi|epicondilite"
                r")\b",
                s,
            )
        )
_RX_ITER_VISITA = re.compile(
    r"(?i)^("
    r"consulto\s+|esecuzione\s+di\s+|terapie?\s+per\s+|infiltrazion|"
    r"prescrizione\s+di\s+integratori|consulto\s+con\s+"
    r")",
)
_RX_ESAME_ITER = re.compile(
    r"(?i)\b("
    r"risonanza\s+magnetica|rmn\b|\btac\b|rx\s+bacino|emocromo|ecodoppler|"
    r"fattore\s+reumatoide|esami\s+ematici"
    r")\b",
)
_RX_SINTOMO_VOCE = re.compile(
    r"(?i)^(dolore|limitazione|rigidit[aà]|fastidio|parestesia|difficolt[aà])\b",
)
_RX_DOLORE_BARE = re.compile(
    r"(?i)^dolore\s+(?:al|alla|alle|ai|agli|all['\u2019])\s*(.+?)\s*\.?\s*$",
)
_RX_RIGIDITA_CATALOG = re.compile(
    r"(?i)^rigidit[aà]\b.*\blimitazione\b.*\bmoviment",
)
_RX_RIGIDITA_DIFFUSA = re.compile(
    r"(?i)\brigidit[aà]\s+diffusa\b",
)
_RX_LIMITAZIONE_BARE = re.compile(
    r"(?i)^limitazione\s+(?:significativa\s+)?(?:della\s+)?(?:mobilit[aà]|del\s+movimento)\b",
)
_RX_LIMITAZIONE_REPERTO = re.compile(
    r"(?i)^limitazione\s+(?:significativa\s+)?della\s+mobilit",
)
# Piano dettato vs ipotesi/filoni CMR (restano nel reasoning, non in P)
_RX_PIANO_SOLO_CMR = re.compile(
    r"(?i)\b("
    r"componente\s+neuro[\s-]*infiammator|"
    r"componente\s+trigeminale|"
    r"componente\s+odontoiatric|"
    r"sistema\s+nervoso\s+centrale|"
    r"terapista\s+del\s+dolore|"
    r"modulazione\s+(?:del\s+)?sistema\s+nervoso|"
    r"valutazione\s+(?:e\s+gestione\s+)?della\s+componente|"
    r"gestione\s+della\s+componente|"
    r"consigli\s+comportamentali\s+per\s+la\s+gestione|"
    r"gestione\s+della\s+(?:componente\s+)?neuro|"
    r"necessit[aà]\s+di\s+rinforzo\s+muscolare\s+e\s+miglioramento\s+mobilit|"
    r"recupero\s+della\s+mobilit[aà]\s+articolare|"
    r"attivazione\s+della\s+muscolatura\s+adduttor|"
    r"valutazione\s+della\s+funzionalit[aà]|"
    r"approccio\s+mirato\s+a\s+sbloccare|"
    r"biomeccanica\s+generale|"
    r"strutture\s+rigide\s+e\s+migliorare|"
    r"terapia\s+del\s+dolore|"
    r"monitoraggio\s+psa|"
    r"sedute\s+di\s+follow[\s-]*up\s+per\s+valutare|"
    r"valutazione\s+specialistica"
    r")\b",
)
_RX_PIANO_GENERICO_VAGO = re.compile(
    r"(?i)^("
    r"valutazione\s+(?:e\s+gestione\s+)?della\s+componente|"
    r"gestione\s+della\s+componente|"
    r"consigli\s+comportamentali|"
    r"possibile\s+valutazione\s+da\b"
    r")",
)
_RX_ASR_FRAGMENT_TAIL = re.compile(
    r"(?i)^(.+?)\.\s*"
    r"(cervicale|ginocchio(?:\s+(?:destro|sinistro))?|collo|"
    r"spalla(?:\s+(?:sinistra|destra))?)\s*\.?\s*$"
)
_RX_ASR_ORPHAN_DIST = re.compile(
    r"(?i)^(ginocchio(?:\s+(?:destro|sinistro))?|cervicale|collo|"
    r"spalla(?:\s+(?:sinistra|destra))?)\s*\.?$"
)
_RX_DOL_MULTI = re.compile(r"(?i)^dolore\s+riferito\s+su\s+più\s+distretti\s*\((.+)\)\s*\.?\s*$")
_RX_ANAM_GARBAGE = re.compile(
    r"(?i)\b(frattura\s+del\s+cazzo|frattura\s+del\s+cranio/orbita)\b"
)
_RX_PRECEDENTE_FRATTURA = re.compile(
    r"(?i)^[\.\-\s]*precedente\s+frattura\s+(?:del|della|dell|dei|dello|delle)\s+"
)
_RX_FRATTURA_META_SPAM = re.compile(
    r"(?i)\b("
    r"sistema\s+(?:frattale|cosmico|quantico|olistico|universale|esistenziale|spirituale|"
    r"integrato|caotico|complesso|emotivo|cognitivo|motorio|sensoriale|riproduttivo|"
    r"endocrino|urinario|digerente|respiratorio|cardiovascolare|muscolo-scheletrico|nervoso|"
    r"immunitario|tegumentario|sociale|frattale-caotico"
    r")|"
    r"midollo\s+spinale|nervi\s+cranici|nervi\s+spinali|ghiandole\s+surrenali|"
    r"intestino\s+(?:tenue|crasso)|cartilagini\s+tiroidea|"
    r"frattura\s+del(?:la|l['\u2019])?\s+(?:fegato|milza|pancreas|reni|vescica|stomaco|"
    r"esofago|trachea|timo|ipofisi|epifisi|linfonodi|turbinati|palato|ioide)"
    r")\b"
)
_RX_COMORBID_IN_ANAM = re.compile(
    r"(?i)\b("
    r"ipertensione\s+arteriosa|ipercolesterolemia|"
    r"psa\s+elevato|aritmia|diabete\s+mellito|"
    r"calcificazione\s+arterie\s+cardiache|"
    r"intervento\s+coronar"
    r")\b",
)
_RX_ANAM_IN_SINTOMI = re.compile(
    r"(?i)(?:"
    r"\b(distacco|spaccatura).*(?:omero|testa\s+dell)|"
    r"(?:omero|testa\s+dell).*(distacco|spaccatura)"
    r")"
)
_RX_LIM_MOV_REPERTO = re.compile(
    r"(?i)^limitazione\s+(?:significativa\s+)?(?:(?:del|della)\s+)?movimento\b|"
    r"^limitazione\s+(?:della\s+)?mobilit"
)

MAX_SINTOMI_PRIMO = 16
MAX_SINTOMI_EVOLUTIVA = 10


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())[:160]


def _near_dup(a: str, b: str) -> bool:
    ka, kb = _norm(a), _norm(b)
    if not ka or not kb:
        return False
    if ka == kb or (len(ka) > 16 and (ka in kb or kb in ka)):
        return True
    return False


def _ha_marker_lateralita(line: str) -> bool:
    try:
        from core.sintomi_step1_fidelity import lateralita_markers

        return bool(lateralita_markers(line))
    except Exception:
        return bool(
            re.search(r"(?i)\b(?:destr\w*|sinistr\w*|bilater\w*|\bdx\b|\bsx\b)\b", line or "")
        )


def _is_dolore_bare_catalog(line: str) -> bool:
    """«Dolore al ginocchio» senza qualificatori clinici = catalogo anatomico."""
    m = _RX_DOLORE_BARE.match((line or "").strip())
    if not m:
        return False
    # Con lateralità esplicita non comprimere: è un fatto clinico utile in S.
    if _ha_marker_lateralita(line):
        return False
    if re.search(
        r"(?i)\b("
        r"notturno|flessione|estensione|tendinite|masticazione|risveglio|sciatic|"
        r"quadricip|calcane|micidial|preferenza|parestesia"
        r")\b",
        line,
    ):
        return False
    return len(m.group(1).strip()) < 48


def _distretto_label_dolore(line: str) -> str:
    from core.step1_pipeline import normalize_distretto

    m = _RX_DOLORE_BARE.match((line or "").strip())
    if not m:
        return ""
    d = normalize_distretto(m.group(1))
    if d and d != "generale":
        return d.replace("_", " ")
    return m.group(1).strip(".,; ").lower()[:40]


def collapse_sintomi_attuali_catalog(
    lines: List[str],
) -> Tuple[List[str], List[str]]:
    """
    Comprime cataloghi «Dolore al X» / «Rigidità … movimenti del X».
    Ritorna (sintomi_puliti, righe_per_reperti_obiettivi).
    Preferisce sempre la riga con lateralità rispetto al generico near-dup.
    """
    keep: List[str] = []
    dolore_buf: List[str] = []
    rigidita_buf: List[str] = []
    reperti_add: List[str] = []
    seen_keep: set[str] = set()

    def _push_sintomo(line: str) -> None:
        k = _norm(line)
        if not k:
            return
        if k in seen_keep:
            return
        for i, x in enumerate(keep):
            if not _near_dup(line, x):
                continue
            # Preferisci la variante con lateralità (non far vincere il generico).
            if _ha_marker_lateralita(line) and not _ha_marker_lateralita(x):
                seen_keep.discard(_norm(x))
                keep[i] = line
                seen_keep.add(k)
            return
        seen_keep.add(k)
        keep.append(line)

    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        if _RX_RIGIDITA_CATALOG.match(line) or (
            _RX_LIMITAZIONE_BARE.match(line) and len(line) < 70
        ):
            rigidita_buf.append(line)
            continue
        if _is_dolore_bare_catalog(line):
            dolore_buf.append(line)
            continue
        _push_sintomo(line)

    if len(dolore_buf) >= 2:
        labels: List[str] = []
        seen_d: set[str] = set()
        for ln in dolore_buf:
            lab = _distretto_label_dolore(ln)
            if not lab:
                continue
            k = _norm(lab)
            if k in seen_d:
                continue
            seen_d.add(k)
            labels.append(lab)
        if labels:
            if len(labels) <= 8:
                joined = ", ".join(labels)
            else:
                joined = ", ".join(labels[:8]) + f" e altri {len(labels) - 8} distretti"
            _push_sintomo(f"Dolore riferito su più distretti ({joined}).")
        elif len(dolore_buf) == 1:
            _push_sintomo(dolore_buf[0])
    elif len(dolore_buf) == 1:
        _push_sintomo(dolore_buf[0])

    if len(rigidita_buf) >= 2:
        parts: List[str] = []
        seen_r: set[str] = set()
        for ln in rigidita_buf:
            m = re.search(
                r"(?i)(?:movimenti\s+(?:del|della|delle|degli|di)\s+)(.+?)\s*\.?\s*$",
                ln,
            )
            label = (m.group(1).strip(".,; ") if m else "").lower()[:30]
            if label and _norm(label) not in seen_r:
                seen_r.add(_norm(label))
                parts.append(label)
        if parts:
            if len(parts) <= 6:
                joined = ", ".join(parts)
            else:
                joined = ", ".join(parts[:6]) + f" e altri {len(parts) - 6}"
            reperti_add.append(
                f"Rigidità e limitazione articolare in seduta ({joined})."
            )
        else:
            reperti_add.append(
                "Rigidità e limitazione articolare diffuse rilevate in seduta."
            )
    elif len(rigidita_buf) == 1:
        reperti_add.append(rigidita_buf[0])

    return keep, reperti_add


def normalize_bullet_line(line: str) -> str:
    """Corregge artefatti ASR su singola riga (distretto duplicato, spazi)."""
    s = (line or "").strip()
    if not s:
        return s
    s = re.sub(r"(?i)\b(al|alla|alle|ai)\s+(\w+)\s+\(\2\)\s*", r"\1 \2 ", s)
    s = re.sub(r"\s{2,}", " ", s)
    if re.match(r"(?i)^dolore\s+al\s+risveglio\s+mattutino\s*\.?\s*$", s):
        s = "Dolore al risveglio mattutino a livello cervicale."
    return s.strip()


def repair_asr_fragment_lines(lines: List[str]) -> List[str]:
    """Unisce spezzoni ASR tipo «…quadricipitale. ginocchio» o «micidiale». cervicale»."""
    out: List[str] = []
    for raw in lines:
        s = str(raw or "").strip()
        if not s:
            continue
        m = _RX_ASR_FRAGMENT_TAIL.match(s)
        if m and out:
            prev = out[-1].rstrip(". ")
            core = m.group(1).strip().strip('"')
            dist = m.group(2)
            out[-1] = f"{prev} ({dist}): {core}."
            continue
        if len(s) < 28 and _RX_ASR_ORPHAN_DIST.match(s) and out:
            out[-1] = f"{out[-1].rstrip('.')}, {s.strip('.')}."
            continue
        out.append(normalize_bullet_line(s))
    return [normalize_bullet_line(x) for x in out]


# Marcatore temporale inline che introduce un NUOVO evento anamnestico in un bullet
# run-on (mesi, fasi di età, «N anni fa»). Generale: nessun termine specifico del caso.
_RX_ANAMNESI_EVENT_LABEL = re.compile(
    r"(?i)([\.\)])\s+"
    r"((?:"
    r"in\s+et[aà]\s+\w+|in\s+giovent[uù]|infanzia|adolescenz\w*|giovent[uù]|"
    r"da\s+bambin[oa]|da\s+giovane|da\s+ragazz[oa]|in\s+gioventu|"
    r"all['\u2019]?\s*et[aà]\s+di\s+\d+|a\s+\d+\s+anni|"
    r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|"
    r"agosto|settembre|ottobre|novembre|dicembre|"
    r"circa\s+\d+\s+anni\s+fa|\d+\s+anni\s+fa|nel\s+\d{4}"
    r")[^:.]{0,40}:\s)"
)

_ANAMNESI_RUNON_MIN_LEN = 90


def split_run_on_anamnesi_items(lines: List[str]) -> List[str]:
    """
    Spezza i bullet anamnestici «run-on» (più eventi datati in un'unica stringa)
    in fatti atomici, sui marcatori temporali inline («… frusta. Infanzia: …»).

    Regola generale: il prompt chiede «un fatto per stringa»; quando il modello la
    viola, qui si ripristina l'atomicità senza dipendere dal contenuto del colloquio.
    """
    out: List[str] = []
    for raw in lines:
        s = str(raw or "").strip()
        if len(s) <= _ANAMNESI_RUNON_MIN_LEN or not _RX_ANAMNESI_EVENT_LABEL.search(s):
            out.append(s)
            continue
        marked = _RX_ANAMNESI_EVENT_LABEL.sub(
            lambda m: f"{m.group(1)}\u0001{m.group(2)}", s
        )
        for chunk in marked.split("\u0001"):
            atom = chunk.strip().strip(";, ").strip()
            if len(atom) >= 8:
                out.append(atom)
    return out


def coalesce_short_anamnesi_fragments(lines: List[str]) -> List[str]:
    """Unisce spezzoni ASR consecutivi troppo corti (es. «Incidente» + «auto in adolescenza»)."""
    rx_complete = re.compile(
        r"(?i)\b(?:diagnosticat\w*|intervent\w*|protesi|frattur\w+|operat\w*|"
        r"commozione|ematoma|tendinite|sperone|coxartrosi|epicondilite)\b"
    )
    out: List[str] = []
    for raw in lines:
        s = str(raw or "").strip()
        if not s:
            continue
        if out and len(s) < 18 and not rx_complete.search(s):
            prev = out[-1].rstrip(". ")
            if not rx_complete.search(prev) or len(prev) < 22:
                out[-1] = f"{prev}, {s.strip('.')}."
                continue
        out.append(s)
    return out


def merge_dolore_multidistretto_sintomi(lines: List[str]) -> List[str]:
    """Unisce più righe «Dolore riferito su più distretti (…)» in una sola."""
    summaries: List[str] = []
    other: List[str] = []
    for ln in lines:
        if _RX_DOL_MULTI.match(ln):
            summaries.append(ln)
        else:
            other.append(ln)
    if len(summaries) < 2:
        return lines
    parts: List[str] = []
    seen: set[str] = set()
    for s in summaries:
        m = _RX_DOL_MULTI.match(s)
        if not m:
            continue
        for p in re.split(r",\s*", m.group(1)):
            p = p.strip()
            if not p:
                continue
            k = _norm(p)
            if k not in seen:
                seen.add(k)
                parts.append(p)
    if parts:
        joined = ", ".join(parts[:14])
        other.insert(0, f"Dolore riferito su più distretti ({joined}).")
    return other


def merge_adjacent_cervicale_limitazione(lines: List[str]) -> List[str]:
    out: List[str] = []
    i = 0
    while i < len(lines):
        if i + 1 < len(lines):
            a, b = lines[i], lines[i + 1]
            if re.search(r"(?i)\bdolore\s+cervicale\b", a) and (
                re.match(
                    r"(?i)^limitazione\s+(?:marcata|significativa)\s+del\s+movimento",
                    b,
                )
                or re.match(r"(?i)^limitazione\s+movimento\s+(?:della\s+)?testa", b)
            ):
                out.append(f"{a.rstrip('.')}, {b[0].lower() + b[1:]}")
                i += 2
                continue
        out.append(lines[i])
        i += 1
    return out


def line_prefix_key(text: str, *, words: int = 3) -> str:
    """Prime N parole normalizzate — rileva template ripetuti (prefix-flood)."""
    s = re.sub(r"^[\.\-\*\s]+", "", str(text or "").strip().lower())
    s = re.sub(r"\s+", " ", s)
    if not s:
        return ""
    return " ".join(s.split()[:words])


def prefix_flood_ratio(lines: List[str], *, min_run: int = 4) -> float:
    """Frazione di righe appartenenti a run con stesso prefisso (>= min_run)."""
    clean = [str(x).strip() for x in lines if str(x).strip()]
    if not clean:
        return 0.0
    from collections import Counter

    keys = [line_prefix_key(x) for x in clean]
    counts = Counter(k for k in keys if len(k) >= 8)
    flooded = sum(n for k, n in counts.items() if n >= min_run)
    return flooded / len(clean)


def collapse_prefix_flood(
    lines: List[str],
    *,
    min_run: int = 4,
    max_keep: int = 3,
) -> List[str]:
    """
    Comprime run di bullet con lo stesso prefisso (es. «Precedente frattura del …»,
    «Beneficio da mobilizzazione del …», «Dolore al/alla …»).
    """
    clean = [str(x).strip() for x in lines if str(x).strip()]
    if len(clean) < min_run:
        return clean
    out: List[str] = []
    i = 0
    while i < len(clean):
        key = line_prefix_key(clean[i])
        j = i + 1
        while j < len(clean) and line_prefix_key(clean[j]) == key and key:
            j += 1
        run = clean[i:j]
        if len(run) >= min_run and len(key) >= 8:
            if len(run) <= max_keep:
                out.extend(run)
            else:
                head = run[0]
                tail = run[-1] if _norm(run[-1]) != _norm(run[0]) else ""
                summary = f"{head} (sintesi: {len(run)} voci con prefisso «{key}…» compresse)."
                out.append(summary)
                if tail and tail != head:
                    out.append(tail)
                if len(out) > max_keep:
                    out = out[:max_keep]
        else:
            out.extend(run)
        i = j
    return out


def collapse_prefix_flood_arrays_inplace(structured: Dict[str, Any]) -> List[str]:
    """Applica collapse_prefix_flood a tutti gli array estratto_strutturato rilevanti."""
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings
    for key in (
        "sintomi_attuali",
        "storia_recente_problema_attuale",
        "evoluzione_rispetto_seduta_precedente",
        "reperti_obiettivi_terapista",
        "piano_esplicito",
        "farmaci_comorbidita_fattori_rischio",
    ):
        raw = structured.get(key)
        if not isinstance(raw, list) or len(raw) < 4:
            continue
        before = len(raw)
        collapsed = collapse_prefix_flood([str(x) for x in raw if str(x).strip()])
        if len(collapsed) < before:
            structured[key] = collapsed
            warnings.append(f"{key}: prefix-flood ({before}→{len(collapsed)}).")
    return warnings


def is_precedente_frattura_catalog_line(text: str) -> bool:
    """Loop LLM «Precedente frattura del …» (catalogo anatomico / meta-sistemi)."""
    s = re.sub(r"^[\.\-\s]+", "", str(text or "").strip())
    if not s:
        return False
    if _RX_FRATTURA_META_SPAM.search(s):
        return True
    return bool(_RX_PRECEDENTE_FRATTURA.match(s))


def count_anamnesi_frattura_catalog_spam(lines: List[str]) -> int:
    return sum(1 for x in lines if is_precedente_frattura_catalog_line(str(x)))


def collapse_anamnesi_frattura_flood(lines: List[str]) -> List[str]:
    """
    Rimuove cataloghi «Precedente frattura del X» generati dal modello.
    Conserva anamnesi reale (traumi/interventi descritti normalmente).
    """
    clean = [str(x).strip() for x in lines if str(x).strip()]
    if not clean:
        return []
    meta_free = [ln for ln in clean if not _RX_FRATTURA_META_SPAM.search(ln)]
    n_catalog = count_anamnesi_frattura_catalog_spam(meta_free)
    if n_catalog < 3:
        return meta_free
    kept = [ln for ln in meta_free if not is_precedente_frattura_catalog_line(ln)]
    return kept if kept else meta_free[:12]


def filter_anamnesi_garbage(lines: List[str]) -> List[str]:
    out: List[str] = []
    for ln in lines:
        s = str(ln or "").strip()
        if not s or _RX_ANAM_GARBAGE.search(s):
            continue
        if is_precedente_frattura_catalog_line(s):
            continue
        if re.search(r"(?i)probabilmente\s+frattura\s+del\s+cranio", s):
            s = re.sub(
                r"(?i)frattura\s+del\s+cazzo[^.]*",
                "Trauma cranico facciale (referto ASR da verificare)",
                s,
            )
        out.append(s)
    return collapse_anamnesi_frattura_flood(out)


def smistare_comorbidita_da_anamnesi(
    anamnesi: List[str],
    farmaci: List[str],
) -> Tuple[List[str], List[str]]:
    """Ipertensione/PSA/aritmia non sono anamnesi ortopedica remota → farmaci/comorbidità."""
    an_out: List[str] = []
    farm_out = list(farmaci)
    seen_f = {_norm(x) for x in farmaci}
    for ln in anamnesi:
        s = str(ln or "").strip()
        if not s:
            continue
        if _RX_COMORBID_IN_ANAM.search(s):
            k = _norm(s)
            if k not in seen_f:
                seen_f.add(k)
                farm_out.append(s)
            continue
        an_out.append(s)
    return an_out, farm_out


def collapse_limitazione_reperti_catalog(lines: List[str]) -> List[str]:
    """≥4 righe «Limitazione movimento X» → una sintesi in O."""
    lim_buf: List[str] = []
    other: List[str] = []
    for ln in lines:
        s = str(ln or "").strip()
        if not s:
            continue
        if _RX_LIM_MOV_REPERTO.match(s):
            lim_buf.append(s)
        else:
            other.append(s)
    if len(lim_buf) < 4:
        return lines
    parts: List[str] = []
    seen: set[str] = set()
    for ln in lim_buf:
        m = re.search(
            r"(?i)movimento\s+(?:di\s+)?(.+?)\s*\.?\s*$|mobilit[aà]\s+(.+?)\s*\.?\s*$",
            ln,
        )
        label = ""
        if m:
            label = (m.group(1) or m.group(2) or "").strip(".,; ")
        if not label:
            label = ln.replace("Limitazione", "").strip()[:40]
        k = _norm(label)
        if k and k not in seen:
            seen.add(k)
            parts.append(label)
    if parts:
        if len(parts) <= 8:
            joined = ", ".join(parts)
        else:
            joined = ", ".join(parts[:8]) + f" e altri {len(parts) - 8} distretti"
        other.append(f"Limitazioni di mobilità in seduta ({joined}).")
    return other


def apply_farmaci_comorbidita_hygiene_inplace(
    structured: Dict[str, Any],
    *,
    evolutiva: bool = False,
) -> List[str]:
    """
    Pulisce ``farmaci_comorbidita_fattori_rischio``: toglie sintomi, demografia e
    interventi storici; smista fuori posto verso anamnesi/sintomi.
    """
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings
    farm = structured.get("farmaci_comorbidita_fattori_rischio")
    if not isinstance(farm, list):
        return warnings
    try:
        from core.storia_clinica_format import (
            _is_farmaco_comorbidita_line,
            espandi_righe_farmaci_comorbidita,
            filtra_righe_comorbidita,
            is_riga_non_comorbidita,
        )
        from core.step1_subjective_smistamento import classifica_riga_subiettiva
    except Exception:
        return warnings

    farm = espandi_righe_farmaci_comorbidita([str(x) for x in farm if str(x).strip()])
    farm_out: List[str] = []
    moved = 0
    for raw in farm:
        s = str(raw or "").strip()
        if not s:
            continue
        if is_riga_non_comorbidita(s):
            dest = classifica_riga_subiettiva(s, evolutiva=evolutiva)
            if dest == "sintomo":
                sint = structured.setdefault("sintomi_attuali", [])
                if isinstance(sint, list) and s not in sint:
                    sint.append(s)
                    moved += 1
            elif dest == "anamnesi_remota":
                anam = structured.setdefault("anamnesi_patologica_remota", [])
                if isinstance(anam, list) and s not in anam:
                    anam.append(s)
                    moved += 1
            continue
        if _is_farmaco_comorbidita_line(s):
            farm_out.append(s)
            continue
        if re.search(
            r"(?i)\b(?:tiroidectom|intervent\w*|operat\w*|carcinom\w*\s+tiroideo)\b",
            s,
        ):
            anam = structured.setdefault("anamnesi_patologica_remota", [])
            if isinstance(anam, list) and s not in anam:
                anam.append(s)
                moved += 1
            continue
        dest = classifica_riga_subiettiva(s, evolutiva=evolutiva)
        if dest == "sintomo":
            sint = structured.setdefault("sintomi_attuali", [])
            if isinstance(sint, list) and s not in sint:
                sint.append(s)
                moved += 1
        elif dest == "anamnesi_remota":
            anam = structured.setdefault("anamnesi_patologica_remota", [])
            if isinstance(anam, list) and s not in anam:
                anam.append(s)
                moved += 1
        else:
            farm_out.append(s)
    cleaned = filtra_righe_comorbidita(farm_out)
    structured["farmaci_comorbidita_fattori_rischio"] = dedupe_lines(cleaned, max_items=22)
    if moved:
        warnings.append(f"farmaci_comorbidita: {moved} righe smistate fuori dal blocco comorbidità.")
    return warnings


def polish_estratto_text_arrays(structured: Dict[str, Any]) -> List[str]:
    """Ripara frammenti ASR, unisce sintesi duplicate, pulisce anamnesi."""
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings

    sint = structured.get("sintomi_attuali")
    if isinstance(sint, list):
        n0 = len(sint)
        s1 = repair_asr_fragment_lines([str(x) for x in sint if str(x).strip()])
        s2 = merge_dolore_multidistretto_sintomi(s1)
        s3 = merge_adjacent_cervicale_limitazione(s2)
        structured["sintomi_attuali"] = s3
        if len(s3) != n0:
            warnings.append(f"sintomi_attuali: polish ASR ({n0}→{len(s3)} righe).")

    st = structured.get("storia_recente_problema_attuale")
    if isinstance(st, list):
        structured["storia_recente_problema_attuale"] = repair_asr_fragment_lines(
            [str(x) for x in st if str(x).strip()]
        )

    evo = structured.get("evoluzione_rispetto_seduta_precedente")
    if isinstance(evo, list) and evo:
        from core.step1_storia_filter import filter_evolution_lines

        evo_lines = repair_asr_fragment_lines([str(x) for x in evo if str(x).strip()])
        n0 = len(evo_lines)
        evo_f = filter_evolution_lines(evo_lines, max_items=8)
        structured["evoluzione_rispetto_seduta_precedente"] = evo_f
        if len(evo_f) < n0:
            warnings.append(f"evoluzione: sintesi anti-catalogo ({n0}→{len(evo_f)}).")

    an = structured.get("anamnesi_patologica_remota")
    farm = structured.get("farmaci_comorbidita_fattori_rischio")
    if isinstance(an, list):
        n0 = len(an)
        an_clean = filter_anamnesi_garbage([str(x) for x in an if str(x).strip()])
        try:
            from core.storia_clinica_format import espandi_righe_anamnesi_remota

            an_clean = espandi_righe_anamnesi_remota(an_clean)
        except Exception:
            pass
        an_clean = split_run_on_anamnesi_items(an_clean)
        an_clean = repair_asr_fragment_lines(an_clean)
        an_clean = coalesce_short_anamnesi_fragments(an_clean)
        farm_list = (
            [str(x) for x in farm if str(x).strip()] if isinstance(farm, list) else []
        )
        an_clean, farm_list = smistare_comorbidita_da_anamnesi(an_clean, farm_list)
        structured["anamnesi_patologica_remota"] = dedupe_lines(an_clean, max_items=35)
        try:
            from core.anamnesi_master_core import deduplica_elenco_anamnesi_testualmente

            structured["anamnesi_patologica_remota"] = deduplica_elenco_anamnesi_testualmente(
                structured["anamnesi_patologica_remota"]
            )
        except Exception:
            pass
        structured["farmaci_comorbidita_fattori_rischio"] = dedupe_lines(farm_list, max_items=22)
        if len(structured["anamnesi_patologica_remota"]) < n0:
            warnings.append("anamnesi: pulizia voci spurie o smistate in comorbidità.")

    warnings.extend(collapse_prefix_flood_arrays_inplace(structured))

    rep = structured.get("reperti_obiettivi_terapista")
    if isinstance(rep, list) and len(rep) >= 4:
        n0 = len(rep)
        collapsed = collapse_limitazione_reperti_catalog(
            [str(x) for x in rep if str(x).strip()]
        )
        if len(collapsed) < n0:
            structured["reperti_obiettivi_terapista"] = dedupe_lines(collapsed, max_items=18)
            warnings.append(f"reperti: sintesi limitazioni mobilità ({n0}→{len(collapsed)}).")

    return warnings


_RX_ANAMNESI_O_LEAK = re.compile(
    r"(?i)\b("
    r"durante\s+l['\u2019]?estensione|"
    r"tiraggio\s+durante|"
    r"provoca\s+tiraggio|"
    r"sensazione\s+di\s+tiraggio|"
    r"\b(?:alla|durante\s+la)\s+palpazione|"
    r"palpazione\s*/\s*movimento|"
    r"pressione\s+sul|"
    r"in\s+seduta|"
    r"valutazione\s+funzionale|"
    r"estensione\s+del\s+ginocchio|"
    r"distensione\s+del\s+ginocchio|"
    r"\brom\b|"
    r"test\s+di\s+"
    r")\b"
)
_RX_ANAMNESI_REMOTA_STORICA = re.compile(
    r"(?i)\b("
    r"\d+\s*(?:anni|mesi)\s+fa|"
    r"nel\s+\d{4}|"
    r"tiroidectom|tiroide|carcinoma|"
    r"intervento\s+chirurgic|operat[oa]\s+(?:al|all)|"
    r"protesi|artroscop|meniscectom|ricostruzion|"
    r"anamnesi\s+patologica|fisioterapia\s+post"
    r")\b"
)


def _is_riga_anamnesi_remota_storica(line: str) -> bool:
    """Evento anamnestico remoto (intervento/trauma/diagnosi), non repertorio O."""
    t = (line or "").strip()
    if not t or not _RX_ANAMNESI_REMOTA_STORICA.search(t):
        return False
    if _RX_ANAMNESI_O_LEAK.search(t):
        return False
    if re.search(
        r"(?i)\b(?:palpazione|tiraggio|in\s+seduta|valutazione\s+funzionale|"
        r"durante\s+l['\u2019]?estensione)\b",
        t,
    ):
        return False
    return True


def _is_contenuto_o_in_anamnesi(line: str) -> bool:
    """
    True se la riga è repertorio O / seduta e non deve restare in anamnesi remota.

    L'anamnesi accetta solo il racconto paziente (S); ROM, palpazione e comandi
    in seduta vanno in ``reperti_obiettivi_terapista``.
    """
    t = (line or "").strip()
    if not t:
        return False
    if _is_riga_anamnesi_remota_storica(t):
        return False
    if _RX_ANAMNESI_O_LEAK.search(t):
        return True
    if _is_rigidita_o_limitazione_reperto(t):
        return True
    if re.search(
        r"(?i)\b(?:indicato\s+da\s+terapista|riferito\s+dal\s+terapista|"
        r"durante\s+la\s+valutazione|osservato\s+in\s+seduta)\b",
        t,
    ):
        return True
    try:
        from core.lateralita_chiarimenti_anamnesi import _RX_TERAPISTA_IN_SEDUTA

        if _RX_TERAPISTA_IN_SEDUTA.search(t):
            return True
    except Exception:
        pass
    return False


def apply_anamnesi_reperti_o_hygiene(structured: Dict[str, Any]) -> List[str]:
    """
    Sposta da ``anamnesi_patologica_remota``:
    - voci O/seduta → ``reperti_obiettivi_terapista``;
    - limitazioni funzionali/ADL paziente → ``sintomi_attuali``.
    """
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings
    anam = [
        str(x).strip()
        for x in (structured.get("anamnesi_patologica_remota") or [])
        if str(x).strip()
    ]
    if not anam:
        return warnings
    rep = [
        str(x).strip()
        for x in (structured.get("reperti_obiettivi_terapista") or [])
        if str(x).strip()
    ]
    sint = [
        str(x).strip()
        for x in (structured.get("sintomi_attuali") or [])
        if str(x).strip()
    ]
    anam_out: List[str] = []
    rep_add: List[str] = []
    sint_add: List[str] = []
    moved_o = 0
    moved_s = 0
    for line in anam:
        ln = normalize_bullet_line(line)
        try:
            from core.step1_soggettivo_split import is_riga_limitazione_funzionale_paziente

            if is_riga_limitazione_funzionale_paziente(ln):
                sint_add.append(ln)
                moved_s += 1
                continue
        except Exception:
            pass
        if _is_riga_anamnesi_remota_storica(ln):
            anam_out.append(ln)
            continue
        if _is_contenuto_o_in_anamnesi(ln):
            rep_add.append(_reperto_wording_from_sintomo(ln))
            moved_o += 1
            continue
        anam_out.append(ln)
    if moved_o:
        warnings.append(
            f"anamnesi_patologica_remota: {moved_o} voci O/seduta spostate in reperti (O)."
        )
    if moved_s:
        warnings.append(
            f"anamnesi_patologica_remota: {moved_s} limitazioni funzionali spostate in sintomi."
        )
    structured["anamnesi_patologica_remota"] = dedupe_lines(anam_out, max_items=35)
    if rep_add:
        structured["reperti_obiettivi_terapista"] = dedupe_lines(
            rep + rep_add, max_items=18
        )
    if sint_add:
        structured["sintomi_attuali"] = dedupe_lines(sint + sint_add, max_items=24)
    return warnings


def _is_rigidita_o_limitazione_reperto(line: str) -> bool:
    """Voce da terapista / esame obiettivo: non in sintomi riferiti (S paziente)."""
    t = (line or "").strip()
    if not t:
        return False
    try:
        from core.step1_soggettivo_split import is_riga_limitazione_funzionale_paziente

        # Limitazione funzionale / ADL paziente resta in S, non in O.
        if is_riga_limitazione_funzionale_paziente(t) and not re.search(
            r"(?i)\b(?:in\s+seduta|all['\u2019]?esame|rilevat|rom\b|obiettiv)\b",
            t,
        ):
            return False
    except Exception:
        pass
    if re.match(
        r"(?i)^limitazione\s+(?:marcata|significativa\s+)?(?:del\s+)?movimento\s+(?:della\s+)?testa",
        t,
    ):
        return True
    if re.match(r"(?i)^limitazione\s+movimento\s+(?:della\s+)?testa", t):
        return True
    if _RX_RIGIDITA_CATALOG.match(t) or _RX_RIGIDITA_DIFFUSA.search(t):
        return True
    if _RX_LIMITAZIONE_REPERTO.match(t):
        return True
    if _RX_LIMITAZIONE_BARE.match(t) and not re.search(
        r"(?i)\b(riferisce|dolore|fastidio|notturno|masticazione|paziente|micidial|"
        r"funzionale|accavall|calzin|impossibil)\b",
        t,
    ):
        return True
    if re.search(r"(?i)\brilevat[ae]\s+in\s+seduta\b", t):
        return True
    if re.search(
        r"(?i)\btensione\s+(?:nervosa\s+e\s+)?del\s+trigemin|"
        r"\birritazione\s+del\s+trigemin|\btensione.*trigemin",
        t,
    ):
        return True
    try:
        from core.attribuzione_s_o_reperti import e_reperto_o_non_voce_paziente

        if e_reperto_o_non_voce_paziente(t):
            return True
    except Exception:
        pass
    return False


def _is_piano_solo_cmr(line: str) -> bool:
    """Ipotesi/filone clinico: Assessment (CMR), non Plan operativo."""
    t = (line or "").strip()
    if not t:
        return False
    if _RX_PIANO_SOLO_CMR.search(t):
        return True
    if _RX_PIANO_GENERICO_VAGO.match(t):
        return True
    return False


def _reperto_wording_from_sintomo(line: str) -> str:
    t = line.strip()
    if _RX_RIGIDITA_DIFFUSA.search(t):
        return "Rigidità diffusa e limitazione articolare rilevate in seduta."
    if _RX_LIMITAZIONE_REPERTO.match(t) or _RX_LIMITAZIONE_BARE.match(t):
        return t[0].upper() + t[1:] if t else t
    if _RX_RIGIDITA_CATALOG.match(t):
        return t[0].upper() + t[1:] if t else t
    return t


def apply_sintomi_reperti_piano_hygiene(structured: Dict[str, Any]) -> List[str]:
    """
    - Rigidità/limitazioni oggettive: sintomi_attuali → reperti_obiettivi_terapista.
    - Voci piano che ripetono solo filoni CMR: rimosse da piano_esplicito.
    """
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings

    sintomi = [str(x).strip() for x in (structured.get("sintomi_attuali") or []) if str(x).strip()]
    rep = [str(x).strip() for x in (structured.get("reperti_obiettivi_terapista") or []) if str(x).strip()]
    piano = [str(x).strip() for x in (structured.get("piano_esplicito") or []) if str(x).strip()]

    sintomi_out: List[str] = []
    rep_add: List[str] = []
    moved = 0
    for line in sintomi:
        if _is_rigidita_o_limitazione_reperto(line):
            rep_add.append(_reperto_wording_from_sintomo(line))
            moved += 1
            continue
        if re.search(
            r"(?i)\b(?:indicato\s+da\s+terapista|riferito\s+dal\s+terapista|"
            r"durante\s+la\s+valutazione)\b",
            line,
        ):
            rep_add.append(
                re.sub(
                    r"(?i)\s*\((?:indicato\s+da\s+terapista|riferito\s+dal\s+terapista"
                    r"|durante\s+la\s+valutazione)[^)]*\)",
                    "",
                    line,
                ).strip()
                or line
            )
            moved += 1
            continue
        sintomi_out.append(normalize_bullet_line(line))

    if moved:
        warnings.append(
            f"sintomi_attuali: {moved} voci rigidità/limitazione spostate in reperti (O)."
        )

    piano_out: List[str] = []
    dropped_p = 0
    for line in piano:
        ln = normalize_bullet_line(line)
        if _is_piano_solo_cmr(ln):
            dropped_p += 1
            continue
        piano_out.append(ln)

    if dropped_p:
        warnings.append(
            f"piano_esplicito: rimosse {dropped_p} voci generiche/CMR (restano in Assessment)."
        )

    evo = structured.get("evoluzione_rispetto_seduta_precedente")
    max_sint = MAX_SINTOMI_EVOLUTIVA if isinstance(evo, list) and evo else MAX_SINTOMI_PRIMO

    structured["sintomi_attuali"] = dedupe_lines(sintomi_out, max_items=max_sint)
    if rep_add:
        structured["reperti_obiettivi_terapista"] = dedupe_lines(rep + rep_add, max_items=18)
    structured["piano_esplicito"] = dedupe_lines(piano_out, max_items=12)
    return warnings


def collapse_identical_flood(items: List[str], *, min_repeat: int = 2) -> List[str]:
    """Rimuove ripetizioni identiche massive (eco ASR / loop LLM)."""
    from collections import Counter

    from core.step1_pipeline import normalize_for_dedup

    norms = [normalize_for_dedup(x) for x in items]
    counts = Counter(norms)
    flooded = {k for k, n in counts.items() if n >= min_repeat and k}
    if not flooded:
        return items
    out: List[str] = []
    seen_flood: set[str] = set()
    for item in items:
        k = normalize_for_dedup(item)
        if k in flooded:
            if k in seen_flood:
                continue
            seen_flood.add(k)
        out.append(item)
    return out


def _merge_unique(target: List[str], additions: List[str], *, max_items: int) -> List[str]:
    out = list(target)
    for line in additions:
        s = str(line).strip()
        if not s or len(s) < 8:
            continue
        if any(_near_dup(s, x) for x in out):
            continue
        out.append(s)
    return out[:max_items]


def reorganize_estratto_strutturato_inplace(structured: Dict[str, Any]) -> List[str]:
    """
    Smista righe fuori posto e comprime spam. Ritorna messaggi di warning per la pipeline.
    """
    warnings: List[str] = []
    if not isinstance(structured, dict):
        return warnings

    warnings.extend(polish_estratto_text_arrays(structured))
    warnings.extend(apply_farmaci_comorbidita_hygiene_inplace(structured))

    sintomi = collapse_identical_flood(
        [str(x).strip() for x in (structured.get("sintomi_attuali") or []) if str(x).strip()]
    )
    storia = collapse_identical_flood(
        [str(x).strip() for x in (structured.get("storia_recente_problema_attuale") or []) if str(x).strip()]
    )
    piano_da_storia: List[str] = []
    storia_senza_piano: List[str] = []
    for line in storia:
        if is_piano_hint_line(line):
            piano_da_storia.append(line)
        else:
            storia_senza_piano.append(line)
    storia = storia_senza_piano
    anam = [str(x).strip() for x in (structured.get("anamnesi_patologica_remota") or []) if str(x).strip()]
    esami = [str(x).strip() for x in (structured.get("esami_referti_citati") or []) if str(x).strip()]

    sintomi_out: List[str] = []
    storia_moves: List[str] = []
    anam_moves: List[str] = []
    esami_moves: List[str] = []

    n_before_s = len(sintomi)
    n_before_catalog = len(sintomi)
    sintomi, reperti_da_sintomi = collapse_sintomi_attuali_catalog(sintomi)
    if len(sintomi) < n_before_catalog:
        warnings.append(
            f"sintomi_attuali: compresso catalogo dolore/rigidità "
            f"({n_before_catalog}→{len(sintomi)})."
        )

    for line in sintomi:
        if (
            _RX_ANAM_IN_SINTOMI.search(line)
            or _riga_promuovibile_ad_anamnesi_remota(line)
        ) and not re.search(r"(?i)\b(attual|oggi|peggior|miglior)\b", line):
            anam_moves.append(line)
            continue
        if is_trattamento_problematiche_template(line):
            storia_moves.append(line)
            continue
        if _RX_ITER_VISITA.match(line) or (
            _RX_ESAME_ITER.search(line) and not _RX_SINTOMO_VOCE.match(line)
        ):
            storia_moves.append(line)
            continue
        if _riga_promuovibile_ad_anamnesi_remota(line) and not _RX_SINTOMO_VOCE.match(line):
            anam_moves.append(line)
            continue
        if re.search(r"(?i)\b(consulto|visita|terapia\s+effettuat|osteopat|fisioterap)\b", line) and not _RX_SINTOMO_VOCE.match(
            line
        ):
            storia_moves.append(line)
            continue
        if _is_rigidita_o_limitazione_reperto(line):
            reperti_da_sintomi.append(_reperto_wording_from_sintomo(line))
            continue
        if re.search(
            r"(?i)\b(?:indicato\s+da\s+terapista|riferito\s+dal\s+terapista|"
            r"terapista\s+(?:ha|durante)|durante\s+la\s+valutazione)\b",
            line,
        ):
            reperti_da_sintomi.append(
                line.replace("(riferito dal terapista durante la valutazione)", "")
                .replace("(indicato da terapista)", "")
                .strip()
                or line
            )
            continue
        sintomi_out.append(line)

    if len(sintomi_out) < n_before_s:
        warnings.append(
            f"sintomi_attuali: smistate {n_before_s - len(sintomi_out)} righe verso storia/anamnesi."
        )

    storia = _merge_unique(storia, storia_moves, max_items=80)
    anam = _merge_unique(anam, anam_moves, max_items=40)
    esami = _merge_unique(esami, esami_moves, max_items=30)

    if count_trattamento_template_spam(storia) >= 2:
        n0 = len(storia)
        storia = collapse_trattamento_problematiche_spam(storia)
        warnings.append(f"storia_recente: compresso template trattamento ({n0}→{len(storia)}).")

    try:
        from core.step1_storia_filter import count_storia_catalog_spam
    except Exception:
        count_storia_catalog_spam = lambda _x: 0  # type: ignore

    if (
        len(storia) > 12
        or count_trattamento_template_spam(storia) >= 1
        or count_storia_catalog_spam(storia) >= 2
    ):
        n0 = len(storia)
        storia, piano_mv, anam_mv, sint_mv = filter_storia_recente_antiloop(storia, max_items=14)
        if len(storia) < n0:
            warnings.append(f"storia_recente: anti-loop ({n0}→{len(storia)}).")
        if piano_mv:
            piano = structured.get("piano_esplicito")
            if not isinstance(piano, list):
                piano = []
            structured["piano_esplicito"] = dedupe_lines(
                [str(x).strip() for x in piano if str(x).strip()] + piano_mv,
                max_items=14,
            )
        if anam_mv:
            anam = _merge_unique(anam, anam_mv, max_items=35)
        if sint_mv:
            sintomi_out = _merge_unique(sintomi_out, sint_mv, max_items=40)

    if reperti_da_sintomi:
        rep = structured.get("reperti_obiettivi_terapista")
        if not isinstance(rep, list):
            rep = []
        structured["reperti_obiettivi_terapista"] = dedupe_lines(
            [str(x).strip() for x in rep if str(x).strip()] + reperti_da_sintomi,
            max_items=18,
        )

    storia_kept: List[str] = []
    for line in storia:
        s = str(line or "").strip()
        if not s:
            continue
        if (
            _riga_promuovibile_ad_anamnesi_remota(s)
            and not _RX_SINTOMO_VOCE.match(s)
            and not _RX_ITER_VISITA.match(s)
        ):
            anam = _merge_unique(anam, [s], max_items=35)
            continue
        storia_kept.append(s)
    storia = storia_kept

    evo = structured.get("evoluzione_rispetto_seduta_precedente")
    max_sint = MAX_SINTOMI_EVOLUTIVA if isinstance(evo, list) and evo else MAX_SINTOMI_PRIMO
    structured["sintomi_attuali"] = dedupe_lines(sintomi_out, max_items=max_sint)
    structured["storia_recente_problema_attuale"] = storia
    structured["anamnesi_patologica_remota"] = dedupe_lines(anam, max_items=35)
    structured["esami_referti_citati"] = dedupe_lines(esami, max_items=25)
    if piano_da_storia:
        piano = structured.get("piano_esplicito")
        if not isinstance(piano, list):
            piano = []
        structured["piano_esplicito"] = dedupe_lines(
            [str(x).strip() for x in piano if str(x).strip()] + piano_da_storia,
            max_items=14,
        )

    warnings.extend(apply_sintomi_reperti_piano_hygiene(structured))
    warnings.extend(apply_anamnesi_reperti_o_hygiene(structured))
    return warnings
