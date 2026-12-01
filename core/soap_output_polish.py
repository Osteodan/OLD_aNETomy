# -*- coding: utf-8 -*-
"""Consolidamento sezione O e helper referto evolutivo."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

_RX_EMPTY_LABEL = re.compile(
    r"(?i)^(?:reperto\s+clinico|palpazione\s+tart(?:\s*\([^)]*\))?|palpazione)\s*:\s*$"
)
_RX_OBS_PREFIX = re.compile(
    r"(?i)^(?:valutazione\s+funzionale|reperto\s+clinico|palpazione(?:\s+tart)?)\s*:\s*"
)
_RX_BULLET = re.compile(r"^[-*•]\s*")
_RX_ROM_FRAGMENT = re.compile(
    r"(?i)\b(?:mobilit[aà]|rom\b|limitat|rigid|apertura\s+della\s+bocca|torsione)\b"
)
_RX_PLACEHOLDER_SEGNI = re.compile(
    r"(?is)"
    r"alterazioni\s+somatiche\s+segmentari"
    r"|sintesi\s+discorsiva\s+della\s+palpazione"
    r"|materiale\s+sorgente"
)
_RX_SYNC_O_PLACEHOLDER = re.compile(
    r"(?i)sincronizzato\s+da\s+estrazione\s+(?:sezione\s+)?o\b"
)
_RX_KEEP_OBS_ALWAYS = re.compile(
    r"(?i)\b(?:palpaz|apofisi|tensione|irritazione|trigemin|torsione in seduta|"
    r"limitazione/torsione|scalen|sub-occip|fascia|mastic|atm\b|ginocchio|caviglia)\b"
)
_RX_LIM_PROMOTE_TO_OBS = re.compile(
    r"(?i)\b(?:palpaz|tensione|irritazione|trigemin|scalen|sub-occip|fascia|"
    r"mastic|atm\b|apertura della bocca|punti di|dolorabilit|"
    r"gonfiore|gonfio|edema|tumefaz\w*|"
    r"texture\s+changes?|tenderness|asymmetry|"
    r"tart\s*[:=]?\s*[0-3]|tart\s*\(|"
    r"a\s+livello\s+(?:cervicale|lombare|dorsale|della\s+spalla))\b"
)
_RX_LIM_EXAM_SCORE_DUMP = re.compile(
    r"(?i)\b(?:"
    r"tart\s*[:=]?\s*[0-3]|tart\s*\(|"
    r"texture\s+changes?|tenderness|asymmetry|"
    r"T\s*=\s*[0-3]|A\s*=\s*[0-3]|R\s*=\s*[0-3]|Te\s*=\s*[0-3]"
    r")\b"
)
_RX_LIM_A_LIVELLO_EXAM = re.compile(
    r"(?i)\ba\s+livello\s+(?:cervicale|lombare|dorsale|della\s+\w+)"
)
_RX_TART_LAUNDRY_CLAUSE = re.compile(
    r"(?i)(?:^|[;,.]\s*)(?:"
    r"texture\s+changes?\s*\([^)]{0,80}\)|"
    r"tenderness\s*\([^)]{0,80}\)|"
    r"asymmetry\s*\([^)]{0,80}\)|"
    r"rom\s*\([^)]{0,80}\)|"
    r"tart\s*[:=]?\s*[0-3](?:\s*\([^)]{0,80}\))?|"
    r"tart\s*\([^)]{0,120}\)|"
    # Truncated mid-paren dump (cid 190): «… cervicale (TART»
    r"\(\s*tart\b[^)]*$"
    r")"
)
_RX_TART_OPEN_TRUNC = re.compile(r"(?i)\(\s*tart\b[^)]*$")
_RX_TRUNC_TEXTURE_STUB = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:texture\s+changes?|tenderness|asymmetry|tart)\s*"
    r"(?:\([^)]*)?\.?\s*$"
)
_RX_CLAUSE_FUNCTIONAL = re.compile(
    r"(?i)\b(?:"
    r"limitazione/torsione|limitat\w*\s+(?:in\s+)?(?:rotazione|moviment|estensione|flessione|apertura)|"
    r"mobilit[aà]\w*.*limitat\w*|apertura\s+della\s+bocca|masticazione\s+monolaterale|"
    r"blocco\s+del\s+movimento|torsione\s+(?:del\s+)?ginocchio|valgismo|deambulazione|"
    r"rotazione.*(?:limitat\w*|doloros\w*)|moviment.*(?:limitat\w*|doloros\w*)|meno\s+elastica|"
    r"rigidit[aà]\w*\s+in\s+seduta|rigidit[aà]\w*\s+cervicale\s+in\s+seduta|"
    r"\brom\b.*limitat\w*|limitat\w*\s+e\s+rigido|"
    # Test motorio «vassoio» (sollevamento gamba / piede a vassoio) — non rumore ASR
    r"vassoio|test\s+vassoio|controllo\s+(?:motorio|del\s+sollevamento|del\s+movimento)"
    r")\b"
)
_RX_HAS_VASSOIO = re.compile(r"(?i)\bvassoio\b")
_RX_VASSOIO_CANON_LEAD = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:test\s+vassoio|controllo\s+sollevamento\s+gamba\s*\(test\s+vassoio\))\s*:"
)
_RX_CLAUSE_PALPATORY = re.compile(
    r"(?i)\b(?:"
    r"palpaz|dolorabilit|pressione\s+(?:sui?|sulla|sul|dei?|delle?)|"
    r"rigidit[aà]\s+palpator\w*|tensione\s+muscolare|tensione\s+(?:e\s+)?rigidit[aà]|"
    r"tensione\s+significativa|fascia\s+(?:profonda|cervicale)|"
    r"processi\s+trasvers|apofisi|muscoli\s+scaleni|scaleni|"
    r"pavimento\s+della\s+bocca|trigemin|punti\s+di\s+irritazione"
    r")\b"
)
# Reperti strutturali/ispettivi: MAI in limitazioni (note o segni)
_RX_CLAUSE_STRUCTURAL_EXAM = re.compile(
    r"(?i)\b(?:"
    r"gonfiore|gonfio|edema|tumefaz\w*|"
    r"primo\s+dito\s+gonfio|"
    r"articolazione\s+del\s+primo\s+metatarso|"
    r"metatarso\w*\s+blocc|"
    r"dolore\s+anche\s+sotto|"
    r"sotto\s+(?:il\s+)?piede|"
    r"doloros[oa]\s+alla\s+(?:flessione|trazione)|"
    r"mobilit[aà]\s+non\s+bloccata|"
    r"sensibile\s+alla\s+palpaz"
    r")\b"
)
# Spezza mega-riga mista (funzione + palpazione/struttura) prima dei marker d'esame
_RX_SPLIT_BEFORE_PALP = re.compile(
    r"(?i)(?:(?<=[,;])\s+|(?<=[.])\s+|\s+)(?="
    r"(?:a\s+livello\s+(?:cervicale|lombare|dorsale)\s*,\s*"
    r"(?:tensione|dolor|palpaz|scaleni|fascial)|"
    r"(?:dolorabilit\w*|dolore)\s+alla\s+palpaz|"
    r"palpazion\w*|"
    r"tensione\s+muscolare|"
    r"rigidit[aà]\s+palpator|"
    r"gonfiore|primo\s+dito\s+gonfio|"
    r"articolazione\s+del\s+primo\s+metatarso|"
    r"dolore\s+anche\s+sotto)"
    r")"
)
# Spezza pezzo misto prima di marker funzionali (carico/vassoio/difficoltà)
_RX_SPLIT_BEFORE_FUNC = re.compile(
    r"(?i)(?:(?<=[,;])\s+|(?<=[.])\s+|\s+e\s+|\s+)(?="
    r"difficolt\w*\s+a\s+|"
    r"caricare\s+(?:il\s+)?peso|"
    r"(?:test\s+)?vassoio|"
    r"controllo\s+del\s+(?:movimento|sollevamento)|"
    r"minore\s+tenuta|"
    r"ridotta\s+mobilit|"
    r"mobilit[aà]\s+ridott"
    r")"
)
_DISTRETTO_HINTS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"(?i)\b(?:cervicale|cervic|collo|nuca|occipit)\b"), "Cervicale"),
    (re.compile(r"(?i)\b(?:atm|trigemin|mandibol|bocca)\b"), "ATM"),
    (re.compile(r"(?i)\bginocchi"), "Ginocchio"),
    (re.compile(r"(?i)\b(?:anca|coxo)\b"), "Anca"),
    (re.compile(r"(?i)\bcavigl"), "Caviglia"),
]
_RX_POSTURA_ISPEZIONE = re.compile(
    r"(?i)\b(?:postura\s+globale|ispezione|stazione\s+eretta|cifosi|testa\s+protratt|"
    r"allineamento\s+posturale|non\s+descritt[ao])\b"
)
_RX_TEST_FUNZIONALE_PREFIX = re.compile(r"(?i)^test\s+funzionali\s+evidenziano\s*")


def _normalize_fingerprint(text: str) -> str:
    t = (text or "").strip()
    t = _RX_OBS_PREFIX.sub("", t)
    t = _RX_BULLET.sub("", t)
    t = re.sub(r"(?i)\bnell['']?", "nell", t)
    t = re.sub(r"(?i)\ball['']?", "all", t)
    t = re.sub(r"[^\w\sàèéìòù]", " ", t)
    t = re.sub(r"\s+", " ", t.lower()).strip()
    return t[:160]


def _lines_from_blob(text: str) -> List[str]:
    if not (text or "").strip():
        return []
    out: List[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        core = _RX_BULLET.sub("", line).strip()
        if core:
            out.append(core)
    return out


def _split_limitazione_atomic_clauses(core: str) -> List[str]:
    """Spezza una riga in clausole (virgola / punto e virgola / punto)."""
    core = (core or "").strip().rstrip(".")
    if not core:
        return []

    def _finalize(parts: List[str]) -> List[str]:
        out: List[str] = []
        for p in parts:
            p = _RX_BULLET.sub("", p).strip().strip("-").strip()
            if len(p) < 6:
                continue
            out.append(p if p.endswith(".") else p + ".")
        return out

    # Non spezzare dentro parentetiche (es. luci/suoni, TART: T=2)
    held: List[str] = []

    def _hold(m: re.Match) -> str:
        held.append(m.group(0))
        return f"\x00H{len(held) - 1}\x00"

    def _unhold(s: str) -> str:
        def _rest(m: re.Match) -> str:
            i = int(m.group(1))
            return held[i] if 0 <= i < len(held) else m.group(0)

        return re.sub(r"\x00H(\d+)\x00", _rest, s)

    masked = re.sub(r"\([^)]{0,160}\)", _hold, core)

    comma_parts = [p.strip() for p in re.split(r",\s+", masked) if p.strip()]
    if len(comma_parts) >= 2:
        fps = [_normalize_fingerprint(_unhold(p)) for p in comma_parts]
        if len(set(fps)) < len(fps):
            return _finalize([_unhold(p) for p in comma_parts])

    period_parts = [p.strip() for p in re.split(r"\.\s+", masked) if p.strip()]
    if len(period_parts) >= 2:
        expanded: List[str] = []
        for part in period_parts:
            part_u = _unhold(part)
            sub = _split_limitazione_atomic_clauses(part_u)
            expanded.extend(sub if sub else _finalize([part_u]))
        return expanded if expanded else _finalize([_unhold(p) for p in period_parts])

    semi_parts = [p.strip() for p in re.split(r";\s+", masked) if p.strip()]
    if len(semi_parts) >= 2:
        fps = [_normalize_fingerprint(_unhold(p)) for p in semi_parts]
        if len(set(fps)) < len(fps):
            return _finalize([_unhold(p) for p in semi_parts])

    return _finalize([_unhold(masked)])


def _expand_limitazione_line(line: str) -> List[str]:
    """Spezza bullet concatenati (es. tre frasi ROM / Distretto: … - Altro: …)."""
    core = _RX_BULLET.sub("", (line or "").strip()).strip()
    if not core:
        return []
    # Artefatti «-.» / trattini spuri da mash mega-bullet
    core = re.sub(r"\s*-\.\s*", ". ", core)
    # Prima spezza bullet già delimitati («… . - Altro»), poi normalizza trattini interni
    pre_bullets = re.split(r"(?<=[.!?])\s+-\s+", core)
    pre_bullets = [b.strip(" ,;.-") for b in pre_bullets if b and b.strip(" ,;.-")]
    if len(pre_bullets) >= 2:
        flat: List[str] = []
        for b in pre_bullets:
            flat.extend(_expand_limitazione_line(b))
        if flat:
            return flat
    # Solo trattini usati come separatore bullet («… . - Altro»), NON i trattini
    # interni di composto (temporo-mandibolare, maxillo-facciale).
    core = re.sub(r"(?i)\s+-\s+", ", ", core)
    # Spezza mash «… pugilato. A livello cervicale… TART…»
    split_livello = re.split(r"(?i)(?=\bA\s+livello\s+)", core)
    split_livello = [b.strip(" ,;.-") for b in split_livello if b and b.strip(" ,;.-")]
    if len(split_livello) >= 2:
        flat: List[str] = []
        for b in split_livello:
            sub = _split_limitazione_atomic_clauses(b)
            flat.extend(sub if sub else ([b if b.endswith(".") else b + "."]))
        if flat:
            return flat
    # Spezza mash «Anca: … Valutazione funzionale: … - Lombare: …» / «ATM/mandibola:»
    # Anche nest «, Arto superiore: …» (senza trattino bullet).
    split_bits = re.split(
        r"(?i)(?:^|(?<=[\s,;]))(?:-\s+)?(?="
        r"(?:Cervicale|Lombare|Dorsale|Anca|Spalla|Ginocchio|ATM(?:\s*/\s*mandibola)?|"
        r"Sacro|Piede|Mano|Polso|Gamba|Tallone|Gluteo|"
        r"Arto\s+superiore|Arto\s+inferiore|"
        r"Valutazione\s+funzionale|Reperto\s+clinico)\s*:"
        r")",
        core,
    )
    split_bits = [b.strip(" ,;") for b in split_bits if b and b.strip(" ,;")]
    # Evita «Al ginocchio: …» → «Al.» + «ginocchio: …» (lookahead su Ginocchio:)
    if len(split_bits) >= 2:
        merged_bits: List[str] = []
        i_bit = 0
        while i_bit < len(split_bits):
            b0 = split_bits[i_bit].strip()
            if (
                re.match(r"(?i)^al(?:la)?$", b0)
                and i_bit + 1 < len(split_bits)
            ):
                merged_bits.append(f"{b0} {split_bits[i_bit + 1].strip()}")
                i_bit += 2
                continue
            merged_bits.append(b0)
            i_bit += 1
        split_bits = merged_bits
    if len(split_bits) >= 2:
        out: List[str] = []
        for b in split_bits:
            b = re.sub(r"(?i)^valutazione\s+funzionale\s*:\s*", "", b).strip()
            if not b or _RX_O_LOC_ONLY.match(b):
                continue
            if re.match(r"(?i)^al(?:la)?\.?$", b):
                continue
            out.append(b if b.endswith(".") else b + ".")
        if out:
            return out
    # Ripeti «alla DISTRETTO, <clausola>» → spezza solo su lead «alla X,» (non «della X»)
    dist_runs = re.split(
        r"(?i)(?=\balla\s+"
        r"(?:spalla|scapola|cervicale|lombare|ginocchio|anca|mandibola)\b\s*,)"
        r"|(?=\bATM(?:\s*/\s*mandibola)?\s*:)",
        core,
    )
    dist_runs = [d.strip(" ,;") for d in dist_runs if d and d.strip(" ,;")]
    if len(dist_runs) >= 2:
        expanded_d: List[str] = []
        for d in dist_runs:
            if _RX_O_LOC_ONLY.match(d):
                continue
            # Stub vuoto «alla spalla, valutazione funzionale» senza reperto
            if re.match(
                r"(?i)^(?:alla\s+\w+\s*,\s*)?valutazione\s+funzionale\.?$",
                d.strip(),
            ):
                continue
            sub = _split_limitazione_atomic_clauses(d)
            expanded_d.extend(sub if sub else ([d if d.endswith(".") else d + "."]))
        if expanded_d:
            return expanded_d
    clauses = _split_limitazione_atomic_clauses(core)
    if len(clauses) >= 2:
        rom_clauses = [
            c for c in clauses if _RX_ROM_FRAGMENT.search(c) and not _RX_O_LOC_ONLY.match(c)
        ]
        if len(rom_clauses) >= 2:
            return rom_clauses
        return [c for c in clauses if not _RX_O_LOC_ONLY.match(c)]
    single = clauses[0] if clauses else (core if core.endswith(".") else core + ".")
    if _RX_O_LOC_ONLY.match(single):
        return []
    parts = [p.strip() for p in re.split(r"\.\s+", core) if p.strip()]
    if len(parts) <= 1:
        return [single]
    expanded: List[str] = []
    for p in parts:
        frag = p if p.endswith(".") else p + "."
        if _RX_ROM_FRAGMENT.search(frag):
            expanded.append(frag)
    if len(expanded) >= 2:
        return expanded
    return [single]


def _drop_superset_lines(lines: List[str]) -> List[str]:
    """Rimuove righe che concatenano altre già presenti (superset fingerprint)."""
    if len(lines) < 2:
        return lines
    fps = [_normalize_fingerprint(x) for x in lines]
    keep: List[str] = []
    for i, (ln, fp) in enumerate(zip(lines, fps)):
        if not fp:
            continue
        is_superset = False
        contained = 0
        for j, fp_j in enumerate(fps):
            if i == j or not fp_j or len(fp_j) < 24:
                continue
            if fp_j in fp and fp_j != fp:
                contained += 1
        if contained >= 2 and len(fp) > len(max(fps, key=len, default="")) * 0.85:
            is_superset = True
        elif contained >= 1 and len(fp) > 100:
            is_superset = True
        if not is_superset:
            keep.append(ln)
    return keep if keep else lines


def dedupe_clinical_lines(lines: List[str], *, max_items: int = 20) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for raw in lines:
        s = str(raw or "").strip()
        if not s or _RX_EMPTY_LABEL.match(s):
            continue
        if _RX_PLACEHOLDER_SEGNI.search(s):
            continue
        fp = _normalize_fingerprint(s)
        if not fp or fp in seen:
            continue
        if any(fp in other and fp != other for other in seen):
            continue
        seen.add(fp)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def _estrai_clausole_cliniche_da_testo(testo: str) -> List[str]:
    """Spezza righe/bullet in clausole cliniche atomiche."""
    from core.osservazioni_esame_referto import (
        _clausole_da_corpo,
        _normalizza_corpo_per_referto,
        _split_titolo_corpo,
    )

    out: List[str] = []
    for line in _lines_from_blob(testo):
        core = _RX_BULLET.sub("", line).strip()
        if not core:
            continue
        _tit, corpo = _split_titolo_corpo(core)
        blob = corpo or core
        for c in _clausole_da_corpo(blob):
            nc = _normalizza_corpo_per_referto(c)
            if nc and len(nc) > 8:
                out.append(nc)
    return out


_RX_O_DISTRETTO_TOKEN = re.compile(
    r"(?i)\b(?:alla|della|del|di|nella|nel|sulla|sul)?\s*"
    r"(?:spalla|scapola|cervicale|lombare|mandibolare|dorsale|atlo-occipitale|"
    r"ginocchio|anca|atm|collo|rachide)\b"
)
_RX_O_VALUTAZIONE_PREFIX = re.compile(
    r"(?i)^(?:valutazione\s+funzionale(?:\s+(?:della|del|di|alla)\s+\w+)?(?:\s+con)?\s*)"
)
_RX_O_VERB_NORM = re.compile(
    r"(?i)\b(?:valutat[aeio]|eseguit[aeio]|effettuat[aeio]|osservat[aeio]|"
    r"rilevat[aeio])\b"
)
_RX_O_LOC_ONLY = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:alla|della|del|di|nella|nel|sulla|sul)\s+"
    r"(?:spalla|scapola|cervicale|lombare|ginocchio|anca|atm|collo)\s*\.?$"
)


def _nucleo_o_funzionale(text: str) -> str:
    """Nucleo per near-dup O: ignora distretto/prefissi e sinonimi valutati/eseguiti."""
    t = _normalize_fingerprint(text)
    if not t:
        return ""
    t = _RX_O_VALUTAZIONE_PREFIX.sub("", t)
    t = re.sub(r"(?i)^(?:con|e)\s+", "", t)
    t = _RX_O_VERB_NORM.sub("valutati", t)
    t = re.sub(r"(?i)\bvalutazione\b", "valutati", t)
    t = re.sub(r"(?i)\b(?:in\s+seduta|all\s*esame|durante\s+la\s+seduta)\b", " ", t)
    t = _RX_O_DISTRETTO_TOKEN.sub(" ", t)
    t = re.sub(
        r"(?i)\b(?:alla|della|del|di)\s+(?:spalla|mandibola|atm)\b",
        " ",
        t,
    )
    t = re.sub(r"\s+", " ", t).strip()
    return t[:120]


def _collapse_clausole_simili(lines: List[str]) -> List[str]:
    """Unifica clausole quasi identiche (es. «rigidità in seduta» vs «rigidità cervicale in seduta»)."""
    out: List[str] = []
    for ln in lines:
        # Scarta residui tipo «alla spalla.» dopo split mash
        if _RX_O_LOC_ONLY.match(str(ln or "").strip()):
            continue
        if re.match(
            r"(?i)^(?:[-•*]?\s*)?(?:alla\s+\w+\s*,\s*)?valutazione\s+funzionale\.?$",
            str(ln or "").strip(),
        ):
            continue
        fp = _normalize_fingerprint(ln)
        if not fp:
            continue
        # Pulisci glue «… seduta. - alla spalla»
        cleaned = re.sub(r"(?i)\.\s*-\s*.*$", ".", str(ln or "").strip())
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        if cleaned and cleaned != ln:
            ln = cleaned if cleaned.endswith(".") else cleaned + "."
            fp = _normalize_fingerprint(ln)
        stem = re.sub(
            r"(?i)\b(?:cervicale|lombare|mandibolare|dorsale|atlo-occipitale|spalla|scapola|atm)\b",
            "",
            fp,
        )
        stem = re.sub(r"\s+", " ", stem).strip()
        nucleo = _nucleo_o_funzionale(ln)
        replaced = False
        for i, kept in enumerate(out):
            kfp = _normalize_fingerprint(kept)
            kstem = re.sub(
                r"(?i)\b(?:cervicale|lombare|mandibolare|dorsale|atlo-occipitale|spalla|scapola|atm)\b",
                "",
                kfp,
            )
            kstem = re.sub(r"\s+", " ", kstem).strip()
            knucleo = _nucleo_o_funzionale(kept)
            near = False
            if stem and kstem and stem == kstem:
                near = True
            elif stem and kstem and (stem in kfp or kstem in fp):
                # «rigidità in seduta» ⊆ mash lungo con altri fatti → non unire
                shorter, longer = (fp, kfp) if len(fp) <= len(kfp) else (kfp, fp)
                sh_stem, lo_fp = (stem, kfp) if len(stem) <= len(kstem) else (kstem, fp)
                remainder = re.sub(re.escape(sh_stem), "", lo_fp, count=1).strip()
                remainder = re.sub(r"\s+", " ", remainder).strip()
                if len(remainder) < 16:
                    near = True
            elif nucleo and knucleo and len(nucleo) >= 14 and len(knucleo) >= 14:
                if nucleo == knucleo or nucleo in knucleo or knucleo in nucleo:
                    near = True
                else:
                    tok_a = set(w for w in nucleo.split() if len(w) > 3)
                    tok_b = set(w for w in knucleo.split() if len(w) > 3)
                    if tok_a and tok_b:
                        overlap = len(tok_a & tok_b) / max(len(tok_a | tok_b), 1)
                        # Apertura/mobilità: soglia più permissiva
                        thr = 0.55 if (
                            ("apertura" in tok_a or "apertura" in tok_b)
                            and ("mobilit" in " ".join(tok_a | tok_b) or "mobilita" in tok_a or "mobilita" in tok_b)
                        ) else 0.62
                        if overlap >= thr:
                            near = True
            if near:
                # Preferisci la forma più corta e clinica (evita mash ripetuto)
                if len(fp) < len(kfp) - 8 or (
                    nucleo and knucleo and len(nucleo) <= len(knucleo) and len(fp) <= len(kfp)
                ):
                    out[i] = ln
                elif len(fp) > len(kfp) + 24 and not (
                    nucleo and knucleo and nucleo in knucleo
                ):
                    # Tenere la più informativa solo se non è parafrasi gonfia
                    out[i] = ln
                replaced = True
                break
        if not replaced:
            out.append(ln)
    return out


def normalizza_marker_test_vassoio(text: str) -> str:
    """
    Marker clinico «vassoio» / «piede a vassoio» → formulazione test motorio.

    Corpus-general: non cancellare come orfano/ASR/utensile; resta in limitazioni
    (o nota d'esame) come «Test vassoio: …» / «… (test vassoio) …».
    """
    raw = str(text or "")
    if not raw.strip() or not _RX_HAS_VASSOIO.search(raw):
        return raw
    if "\n" in raw.replace("\r\n", "\n"):
        return "\n".join(
            normalizza_marker_test_vassoio(ln)
            for ln in raw.replace("\r\n", "\n").split("\n")
        )

    m_bul = re.match(r"^([-*•]\s*)(.*)$", raw.strip(), re.S)
    bullet, body = (m_bul.group(1), m_bul.group(2)) if m_bul else ("", raw.strip())

    # ASR tipico: «piede A vassoio»
    body = re.sub(r"(?i)\bpiede\s+A\s+vassoio\b", "piede a vassoio", body)
    body = re.sub(r"(?i)\(\s*Vassoio\.?\s*\)", "(test vassoio)", body)

    if _RX_VASSOIO_CANON_LEAD.match(body):
        body = re.sub(r"(?i)\s*(?:con\s+il\s+)?piede\s+a\s+vassoio\b", "", body)
        body = re.sub(r"\s{2,}", " ", body)
        body = re.sub(r"\s+,", ",", body).strip(" ,;")
        return f"{bullet}{body}".strip()

    # Idiomi colloquio/esame → formulazione clinica
    body = re.sub(
        r"(?i)difficolt\w*\s+nel\s+controllo\s+del\s+movimento\s+di\s+"
        r"sollevamento\s+(?:della\s+)?gamba\s+con\s+(?:il\s+)?piede\s+a\s+vassoio",
        "difficoltà nel controllo del sollevamento della gamba (test vassoio)",
        body,
    )
    body = re.sub(
        r"(?i)(?:controllo\s+del\s+movimento\s+di\s+)?"
        r"sollevamento\s+(?:della\s+)?gamba\s+con\s+(?:il\s+)?piede\s+a\s+vassoio",
        "sollevamento della gamba (test vassoio)",
        body,
    )
    body = re.sub(
        r"(?i)sollev(?:amento|are)\s+(?:del\s+|il\s+|un\s+)?vassoio"
        r"(?:\s+con\s+la\s+gamba)?",
        "sollevamento della gamba (test vassoio)",
        body,
    )
    body = re.sub(
        r"(?i)movimento\s+(?:di\s+sollevamento\s+)?(?:del\s+)?vassoio",
        "sollevamento della gamba (test vassoio)",
        body,
    )
    body = re.sub(
        r"(?i)test\s+di\s+controllo\s+motorio\s+della\s+gamba"
        r"(?:\s+(destra|sinistra|dx|sx))?\s*\(?\s*Vassoio\.?\s*\)?\s*:?",
        lambda m: (
            f"Test vassoio ({m.group(1)}):"
            if m.group(1)
            else "Test vassoio:"
        ),
        body,
    )
    body = re.sub(r"(?i)(?:con\s+il\s+)?piede\s+a\s+vassoio\b", "(test vassoio)", body)
    # Residuo nudo «vassoio» senza etichetta test
    if _RX_HAS_VASSOIO.search(body) and not re.search(r"(?i)test\s+vassoio", body):
        body = re.sub(r"(?i)\bvassoio\b", "test vassoio", body)

    # Bullet dedicato se la riga è (quasi) solo il finding del test
    core = body.strip()
    if re.search(r"(?i)\(test\s+vassoio\)|test\s+vassoio", core) and not re.match(
        r"(?i)^test\s+vassoio\s*:", core
    ):
        if re.match(
            r"(?i)^(?:difficolt\w*\s+nel\s+controllo|"
            r"controllo\s+sollevamento|"
            r"sollevamento\s+della\s+gamba\s*\(test\s+vassoio\))",
            core,
        ):
            titled = re.sub(r"(?i)\s*\(test\s+vassoio\)", "", core)
            titled = re.sub(r"\s{2,}", " ", titled).strip(" ,;")
            body = f"Test vassoio: {titled}"

    body = re.sub(r"\s{2,}", " ", body)
    body = re.sub(r"\s+,", ",", body)
    body = re.sub(r",\s*,+", ", ", body)
    body = re.sub(r"\(\s*\)", "", body)
    return f"{bullet}{body}".strip()


_RX_LIM_DISTRICT_HEAD = re.compile(
    r"(?i)^(?P<header>"
    r"Cervicale|Lombare|Dorsale|Anca|Spalla|Ginocchio|"
    r"ATM(?:\s*/\s*mandibola)?|ATM\s*/\s*trigemino|"
    r"Sacro|Piede|Mano|Polso|Gamba|Tallone|Gluteo|Collo|"
    r"Arto\s+superiore|Arto\s+inferiore|Generale"
    r")\s*:\s*(?P<body>.*)$"
)

# Clausole anatomicamente fuori dal distretto-header → riassegna (corpus-general).
_LIM_CLAUSE_REASSIGN: Tuple[Tuple[Any, str], ...] = (
    (re.compile(r"(?i)\b(?:gamba|coscia|arto\s+inferiore|caviglia)\b"), "Arto inferiore"),
    (re.compile(r"(?i)\b(?:braccia|braccio)\b"), "Arto superiore"),
    (re.compile(r"(?i)\b(?:mani|mano|polso)\b"), "Mano"),
    (re.compile(r"(?i)\b(?:spalla|scapola)\b"), "Spalla"),
    (re.compile(r"(?i)\b(?:ginocchi\w*)\b"), "Ginocchio"),
    (re.compile(r"(?i)\b(?:piede|alluce|tallone)\b"), "Piede"),
)


def _lim_district_stem(header: str) -> str:
    h = re.sub(r"\s+", " ", str(header or "").strip().lower())
    if h.startswith("arto superiore"):
        return "arto_superiore"
    if h.startswith("arto inferiore") or h.startswith("gamba"):
        return "arto_inferiore"
    if h.startswith("cervical") or h in {"collo", "nuca"}:
        return "cervicale"
    if h.startswith("dorsal") or h.startswith("toracic"):
        return "dorsale"
    if h.startswith("lomb"):
        return "lombare"
    if h.startswith("ginocchi"):
        return "ginocchio"
    return h.replace(" ", "_")


def _riparti_clausole_limitazione_fuori_distretto(line: str) -> List[str]:
    """
    Se il body di «Distretto: …» contiene clausole di altri distretti (gamba sotto
    Cervicale, nest «Arto superiore:»), spezza in bullet coerenti. No inventione.
    """
    core = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not core:
        return []
    m = _RX_LIM_DISTRICT_HEAD.match(core)
    if not m:
        return [core if core.endswith(".") else core + "."]
    header = m.group("header").strip()
    body = (m.group("body") or "").strip().rstrip(".")
    if not body:
        return []
    parent_stem = _lim_district_stem(header)
    # Clausole su virgola (parentesi interne già tipiche)
    parts = [p.strip(" ,;") for p in re.split(r",\s+", body) if p.strip(" ,;")]
    if len(parts) < 2:
        parts = [body]
    buckets: Dict[str, List[str]] = {}
    order: List[str] = []

    def _put(hdr: str, clause: str) -> None:
        stem = _lim_district_stem(hdr)
        if stem not in buckets:
            buckets[stem] = []
            order.append(stem)
        c = clause.strip(" ,;.")
        if not c:
            return
        # Evita doppioni nel bucket
        fp = _normalize_fingerprint(c)
        if any(_normalize_fingerprint(x) == fp for x in buckets[stem]):
            return
        # Nest «Arto superiore: testo» già spezzato dallo split — qui solo body
        nm = re.match(
            r"(?i)^(?P<h>Arto\s+superiore|Arto\s+inferiore|Mano|Spalla|Gamba|"
            r"Cervicale|Lombare|Dorsale|Ginocchio|Piede)\s*:\s*(?P<b>.+)$",
            c,
        )
        if nm:
            _put(nm.group("h"), nm.group("b"))
            return
        buckets[stem].append(c)

    for part in parts:
        # Nested label esplicito nella clausola
        nm = re.match(
            r"(?i)^(?P<h>Arto\s+superiore|Arto\s+inferiore|Mano|Spalla|Gamba|"
            r"Cervicale|Lombare|Dorsale|Ginocchio|Piede|Polso|Tallone|Gluteo)\s*:\s*(?P<b>.+)$",
            part,
        )
        if nm:
            _put(nm.group("h"), nm.group("b"))
            continue
        target = header
        # Riassegna solo se il hint anatomico è fuori dalla famiglia del parent
        for rx, dest in _LIM_CLAUSE_REASSIGN:
            if not rx.search(part):
                continue
            if _lim_district_stem(dest) == parent_stem:
                break
            # Cervicale/dorsale: «torace, collo» resta sul parent (collo)
            if parent_stem in {"cervicale", "dorsale"} and re.search(
                r"(?i)\b(?:collo|cervical|nuca|torace|dorsal)\b", part
            ):
                # Se c'è anche arto, preferisci split solo se arto è il focus
                if re.search(r"(?i)\b(?:gamba|braccia|braccio|mani|mano)\b", part):
                    target = dest
                else:
                    target = header
                break
            target = dest
            break
        _put(target, part)

    out: List[str] = []
    stem_to_hdr = {
        "arto_superiore": "Arto superiore",
        "arto_inferiore": "Arto inferiore",
        "cervicale": "Cervicale",
        "dorsale": "Dorsale",
        "lombare": "Lombare",
        "ginocchio": "Ginocchio",
    }
    for stem in order:
        clauses = buckets.get(stem) or []
        if not clauses:
            continue
        hdr = stem_to_hdr.get(stem) or (
            header if stem == parent_stem else stem.replace("_", " ").title()
        )
        if stem == parent_stem:
            hdr = header
        body_j = ", ".join(clauses)
        line_o = f"{hdr}: {body_j}"
        out.append(line_o if line_o.endswith(".") else line_o + ".")
    return out or ([core if core.endswith(".") else core + "."])


def _collapse_near_dup_phrases(body: str) -> str:
    """Collassa frasi quasi-duplicate dentro un body (apertura/apertura/…)."""
    raw = str(body or "").strip().rstrip(".")
    if not raw:
        return ""
    parts = [p.strip(" ,;") for p in re.split(r"\s*[,;]\s*", raw) if p.strip(" ,;")]
    if len(parts) <= 1:
        return raw
    kept: List[str] = []
    fps: List[str] = []
    nuclei: List[str] = []
    for p in parts:
        fp = _normalize_fingerprint(p)
        if not fp:
            continue
        nucleo = _nucleo_o_funzionale(p)
        # Drop se uguale o contenuto in già tenuto (o viceversa → tieni più lungo)
        drop = False
        for i, prev_fp in enumerate(list(fps)):
            prev_n = nuclei[i]
            same_fp = fp == prev_fp or (len(fp) > 16 and (fp in prev_fp or prev_fp in fp))
            same_nucleo = bool(
                nucleo
                and prev_n
                and len(nucleo) >= 14
                and len(prev_n) >= 14
                and (nucleo == prev_n or nucleo in prev_n or prev_n in nucleo)
            )
            # Stesso test funzionale (isometrico/apertura) anche con «della spalla» in mezzo
            if not same_fp and not same_nucleo and nucleo and prev_n:
                tok_a = {w for w in nucleo.split() if len(w) > 3}
                tok_b = {w for w in prev_n.split() if len(w) > 3}
                if tok_a and tok_b:
                    overlap = len(tok_a & tok_b) / max(len(tok_a | tok_b), 1)
                    key = {"isometrico", "resistenza", "apertura", "mobilit", "mobilita"}
                    if overlap >= 0.62 and (tok_a & key) and (tok_b & key):
                        same_nucleo = True
            if same_fp or same_nucleo:
                # Preferisci la forma più corta/clinica se è near-dup
                if len(fp) < len(prev_fp) or (
                    same_nucleo and len(fp) <= len(prev_fp) and len(nucleo) <= len(prev_n or "")
                ):
                    kept[i] = p
                    fps[i] = fp
                    nuclei[i] = nucleo
                drop = True
                break
        if not drop:
            kept.append(p)
            fps.append(fp)
            nuclei.append(nucleo)
    return ", ".join(kept)


_RX_ALLA_DISTRETTO_LEAD = re.compile(
    r"(?i)^(?:[-•*]?\s*)?alla\s+"
    r"(?P<d>spalla|scapola|cervicale|lombare|ginocchio|anca|mandibola)\b\s*,\s*"
    r"(?P<body>.+)$"
)
_ALLA_DISTRETTO_HEADER = {
    "spalla": "Spalla",
    "scapola": "Spalla",
    "cervicale": "Cervicale",
    "lombare": "Lombare",
    "ginocchio": "Ginocchio",
    "anca": "Anca",
    "mandibola": "ATM/mandibola",
}


def _promote_alla_distretto_limitazione(line: str) -> str:
    """«alla spalla, test…» → «Spalla: test…» (merge per stem distretto)."""
    core = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not core:
        return ""
    if _RX_LIM_DISTRICT_HEAD.match(core):
        return core if core.endswith(".") else core + "."
    m = _RX_ALLA_DISTRETTO_LEAD.match(core)
    if not m:
        return core if core.endswith(".") else core + "."
    hdr = _ALLA_DISTRETTO_HEADER.get(m.group("d").lower(), m.group("d").title())
    body = (m.group("body") or "").strip().rstrip(".")
    if not body:
        return ""
    # Tolgo eco «… della spalla / alla spalla» ridondante col header
    body = re.sub(
        r"(?i)\s*(?:della|alla|nella)\s+(?:spalla|scapola|cervicale|lombare)\b",
        "",
        body,
    )
    body = re.sub(r"\s{2,}", " ", body).strip(" ,;")
    if not body:
        return ""
    out = f"{hdr}: {body}"
    return out if out.endswith(".") else out + "."


def _merge_limitazioni_stesso_distretto(lines: List[str]) -> List[str]:
    """Unisce bullet con stesso stem distretto; dedupe body; una prosa per distretto."""
    buckets: Dict[str, List[str]] = {}
    headers: Dict[str, str] = {}
    order: List[str] = []
    passthrough: List[str] = []
    for raw in lines:
        core = _RX_BULLET.sub("", str(raw or "").strip()).strip()
        if not core:
            continue
        m = _RX_LIM_DISTRICT_HEAD.match(core)
        if not m:
            passthrough.append(core if core.endswith(".") else core + ".")
            continue
        hdr = m.group("header").strip()
        body = (m.group("body") or "").strip().rstrip(".")
        stem = _lim_district_stem(hdr)
        # Eco «alla/della spalla» ridondante col header Spalla/Cervicale
        if stem in {"spalla", "cervicale", "lombare", "ginocchio", "anca"}:
            body = re.sub(
                r"(?i)\s*(?:della|alla|nella)\s+"
                + re.escape(stem.replace("_", " "))
                + r"\b",
                "",
                body,
            )
            body = re.sub(r"\s{2,}", " ", body).strip(" ,;")
        body = _collapse_near_dup_phrases(body)
        if stem not in buckets:
            buckets[stem] = []
            headers[stem] = hdr
            order.append(stem)
        if not body:
            continue
        fp = _normalize_fingerprint(body)
        nuc = _nucleo_o_funzionale(body)
        if any(_normalize_fingerprint(x) == fp for x in buckets[stem]):
            continue
        if any(
            fp in _normalize_fingerprint(x) and fp != _normalize_fingerprint(x)
            for x in buckets[stem]
        ):
            continue
        # Near-dup funzionale (test isometrico / apertura) sullo stesso distretto
        if nuc and len(nuc) >= 14:
            near_i = -1
            for i, x in enumerate(buckets[stem]):
                xn = _nucleo_o_funzionale(x)
                if not xn or len(xn) < 14:
                    continue
                if nuc == xn or nuc in xn or xn in nuc:
                    near_i = i
                    break
            if near_i >= 0:
                if len(fp) < len(_normalize_fingerprint(buckets[stem][near_i])):
                    buckets[stem][near_i] = body
                continue
        buckets[stem] = [
            x
            for x in buckets[stem]
            if not (
                _normalize_fingerprint(x) in fp
                and _normalize_fingerprint(x) != fp
            )
        ]
        buckets[stem].append(body)
    out: List[str] = []
    for stem in order:
        clauses = buckets.get(stem) or []
        if not clauses:
            continue
        hdr = headers[stem]
        body_j = _collapse_near_dup_phrases(
            "; ".join(clauses) if len(clauses) > 1 else clauses[0]
        )
        line_o = f"{hdr}: {body_j}"
        out.append(line_o if line_o.endswith(".") else line_o + ".")
    out.extend(passthrough)
    return out


def compatta_limitazioni_funzionali(text: str, obs: Optional[List[str]] = None) -> str:
    """Dedup + demash distretto (no doppioni / nest fuori sede)."""
    _ = obs
    if not (text or "").strip():
        return ""

    text = normalizza_marker_test_vassoio(text)
    raw_lines = _lines_from_blob(text)
    try:
        from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

        raw_lines = scrub_righe_esame_dialogo(raw_lines)
    except Exception:
        pass
    expanded: List[str] = []
    for line in raw_lines:
        expanded.extend(_expand_limitazione_line(line))
    if not expanded and (text or "").strip():
        blob = re.sub(r"\s{2,}", " ", (text or "").strip())
        try:
            from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

            scrubbed = scrub_righe_esame_dialogo([blob])
            if scrubbed:
                for p in scrubbed:
                    expanded.append(p if p.endswith(".") else p + ".")
            elif re.search(
                r"(?i)\b(?:cio[eè]|diciamo|non\s+c['\u2019]?ho|mi\s+posso)\b", blob
            ):
                return ""
        except Exception:
            pass
        if not expanded:
            for p in re.split(r"\.\s+", blob):
                p = p.strip()
                if p:
                    expanded.append(p if p.endswith(".") else p + ".")
    # Second pass: mash ATM ancora con «alla spalla, …» residui → re-expand
    re_exp: List[str] = []
    for line in expanded:
        core_ln = _RX_BULLET.sub("", str(line or "").strip()).strip()
        if re.search(
            r"(?i)\balla\s+(?:spalla|scapola|cervicale|lombare|ginocchio|anca)\b\s*,",
            core_ln,
        ) and (
            _RX_LIM_DISTRICT_HEAD.match(core_ln)
            or re.search(r"(?i)\bATM(?:\s*/\s*mandibola)?\s*:", core_ln)
        ):
            sub = _expand_limitazione_line(core_ln)
            re_exp.extend(sub if sub else [core_ln])
        else:
            re_exp.append(core_ln if core_ln.endswith(".") else (core_ln + "." if core_ln else ""))
    expanded = [x for x in re_exp if x] or expanded
    # Nest / mismatch anatomico → solo su bullet già intestati Distretto:
    # (prosa senza header resta al dedupe classico — evita regressioni mash ATM/spalla).
    ripartiti: List[str] = []
    for line in expanded:
        core_ln = _RX_BULLET.sub("", str(line or "").strip()).strip()
        if _RX_LIM_DISTRICT_HEAD.match(core_ln) or re.search(
            r"(?i)\b(?:Arto\s+superiore|Arto\s+inferiore)\s*:",
            core_ln,
        ):
            ripartiti.extend(_riparti_clausole_limitazione_fuori_distretto(line))
        else:
            ripartiti.append(
                core_ln if core_ln.endswith(".") else (core_ln + "." if core_ln else "")
            )
    expanded = [x for x in ripartiti if x] or expanded
    # «alla spalla, test…» → «Spalla: …» prima del merge per stem
    expanded = [
        _promote_alla_distretto_limitazione(x)
        for x in expanded
        if x and _promote_alla_distretto_limitazione(x)
    ]
    expanded = _merge_limitazioni_stesso_distretto(expanded)
    expanded = _drop_superset_lines(expanded)
    expanded.sort(key=lambda x: len(_normalize_fingerprint(x)), reverse=True)
    deduped = dedupe_clinical_lines(expanded, max_items=12)
    deduped = _collapse_clausole_simili(deduped)
    deduped = _merge_limitazioni_stesso_distretto(deduped)
    # Stub orfani da split «Al ginocchio:» → «Al.»
    deduped = [
        x
        for x in deduped
        if x and not re.match(r"(?i)^al(?:la)?\.?$", _RX_BULLET.sub("", x).strip())
    ]
    if not deduped:
        return ""
    return "\n".join(f"- {x.lstrip('-').strip()}" for x in deduped)


def dedupe_limitazioni_funzionali(text: str, obs: Optional[List[str]] = None) -> str:
    """Dedup interno limitazioni (``obs`` ignorato: compat legacy)."""
    _ = obs
    return compatta_limitazioni_funzionali(text)


def _limitazioni_fingerprints(lim: str) -> Set[str]:
    return {_normalize_fingerprint(x) for x in _lines_from_blob(lim) if _normalize_fingerprint(x)}


def _drop_obs_duplicating_limitazioni(obs: List[str], lim: str) -> List[str]:
    lim_fps = _limitazioni_fingerprints(lim)
    if not lim_fps:
        return obs
    out: List[str] = []
    for raw in obs:
        s = str(raw or "").strip()
        if not s:
            continue
        if _RX_KEEP_OBS_ALWAYS.search(s):
            out.append(s)
            continue
        fp = _normalize_fingerprint(s)
        if not fp:
            continue
        if fp in lim_fps:
            continue
        if any(len(fp) > 24 and (fp in lf or lf in fp) for lf in lim_fps):
            continue
        out.append(s)
    return out


def _line_from_ds_row(ds: Dict[str, Any]) -> Optional[str]:
    if not isinstance(ds, dict):
        return None
    for key in ("riga_origine", "note"):
        note = str(ds.get(key) or "").strip().rstrip(".")
        if not note or len(note) < 6:
            continue
        if _RX_SYNC_O_PLACEHOLDER.search(note):
            continue
        try:
            from core.osservazioni_esame_referto import riga_e_metadato_estrazione_tart

            if riga_e_metadato_estrazione_tart(note):
                continue
        except Exception:
            pass
        if ":" in note[:45]:
            return note + "."
        dist = str(ds.get("distretto_osservazione") or ds.get("nodo_specifico") or "").strip()
        if dist:
            return f"{dist}: {note}."
        try:
            from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

            return arricchisci_riga_esame_anatomia(note)
        except Exception:
            return f"{note}." if not note.endswith(".") else note
    return None


def pulisci_artefatti_sincronizzazione_objective(obj: Dict[str, Any]) -> None:
    """Rimuove capsule «Sincronizzato da estrazione Sezione O» da O e DS (in-place)."""
    if not isinstance(obj, dict):
        return
    obs_raw = obj.get("osservazioni_esame")
    if isinstance(obs_raw, str):
        obs_list = _lines_from_blob(obs_raw)
    elif isinstance(obs_raw, list):
        obs_list = [str(x).strip() for x in obs_raw if str(x).strip()]
    else:
        obs_list = []
    if obs_list:
        filtered = [
            ln
            for ln in obs_list
            if not _RX_SYNC_O_PLACEHOLDER.search(ln)
            or (":" in ln[:50] and len(ln) > 40)
        ]
        obj["osservazioni_esame"] = filtered or None
        if not filtered:
            obj.pop("osservazioni_esame", None)

    ds_list = obj.get("disfunzioni_somatiche")
    if not isinstance(ds_list, list):
        return
    cleaned: List[dict] = []
    for ds in ds_list:
        if not isinstance(ds, dict):
            continue
        row = dict(ds)
        note = str(row.get("note") or "").strip()
        riga = str(row.get("riga_origine") or "").strip()
        if _RX_SYNC_O_PLACEHOLDER.search(note):
            if riga and not _RX_SYNC_O_PLACEHOLDER.search(riga):
                row["note"] = riga[:900]
            else:
                dist = str(
                    row.get("distretto_osservazione") or row.get("nodo_specifico") or ""
                ).strip()
                if dist in ("—", "-", "N/A", "n/a"):
                    dist = ""
                tart = row.get("tart") if isinstance(row.get("tart"), dict) else {}
                t_val = tart.get("T", tart.get("t"))
                if dist and t_val is not None:
                    row["note"] = f"{dist}: TART {t_val}"[:900]
                elif not dist and not riga:
                    continue
        cleaned.append(row)
    obj["disfunzioni_somatiche"] = cleaned


def _limitazioni_gia_in_osservazioni(lim: str, obs: List[str]) -> str:
    """Rimuove da limitazioni clausole/distretti già coperti nelle note d'esame."""
    return _dedupe_limitazioni_contro_note(lim, obs)


def _distretto_titolo_riga(line: str) -> str:
    core = _RX_BULLET.sub("", (line or "").strip())
    if ":" not in core[:48]:
        return ""
    head = core.split(":", 1)[0].strip()
    if not head or len(head) > 40:
        return ""
    return head


def _corpo_dopo_titolo(line: str) -> str:
    core = _RX_BULLET.sub("", (line or "").strip())
    if ":" in core[:48]:
        return core.split(":", 1)[1].strip()
    return core


def _note_fps_e_distretti(obs: List[str]) -> Tuple[Set[str], Set[str]]:
    """Fingerprint corpi + ambiti distretto presenti nelle note d'esame."""
    fps: Set[str] = set()
    distretti: Set[str] = set()
    for raw in obs:
        s = str(raw or "").strip()
        if not s:
            continue
        tit = _distretto_titolo_riga(s)
        if tit:
            distretti.add(tit.lower())
            try:
                from core.distretto_da_master import _ambito_display

                distretti.add(_ambito_display(tit).lower())
            except Exception:
                pass
        corpo = _corpo_dopo_titolo(s)
        for part in re.split(r"\s*;\s*|\.\s+", corpo):
            fp = _normalize_fingerprint_for_lim(part)
            if fp and len(fp) >= 8:
                fps.add(fp)
        fp_full = _normalize_fingerprint_for_lim(corpo)
        if fp_full and len(fp_full) >= 8:
            fps.add(fp_full)
    return fps, distretti


_RX_LIM_SINTOMO_NON_FUNZIONALE = re.compile(
    r"(?i)^(?:riferisce\s+)?"
    r"(?:"
    r"dolore\s+diffuso|instabilit[aà]|formicol\w*|parestes\w*|"
    r"rigidit[aà]\s+mattutina|ipersensibilit[aà](?:\s+sensoriale)?|"
    r"non\s+localizzato(?:\s+solo)?\s+a\s+(?:destra|sinistra)|"
    r"vibrazion\w*\s+all['\u2019]?\s*orecch\w*(?:\s+\w+)*|"
    r"dolore\s+alla\s+masticazione"
    r")\.?$"
)


def _dedupe_limitazioni_contro_note(lim: str, obs: List[str]) -> str:
    """
    Cross-dedupe Limitazioni ↔ Note (conservativo):
    - toglie da limitazioni i leak S / sintomi non funzionali già in note o sotto
      lo stesso distretto (es. «Orecchio: Riferisce dolore diffuso»);
    - **non** toglie limitazioni funzionali misurate solo perché lo stesso distretto
      compare anche nelle note.
    """
    lim = compatta_limitazioni_funzionali(lim)
    if not lim:
        return ""
    note_fps, note_dist = _note_fps_e_distretti(obs or [])
    if not note_fps and not note_dist:
        return lim

    kept: List[str] = []
    for line in _lines_from_blob(lim):
        tit = _distretto_titolo_riga(line)
        corpo = _corpo_dopo_titolo(line)
        parts = [p.strip() for p in re.split(r"\s*;\s*|\.\s+", corpo) if p.strip()]
        if not parts:
            parts = [corpo] if corpo else []
        tit_l = tit.lower() if tit else ""
        stesso_dist = bool(
            tit_l
            and (
                tit_l in note_dist
                or any(tit_l in nd or nd in tit_l for nd in note_dist if nd)
            )
        )
        kept_parts: List[str] = []
        for p in parts:
            is_symptom = bool(_RX_LIM_SINTOMO_NON_FUNZIONALE.match(p))
            is_func = bool(_RX_CLAUSE_FUNCTIONAL.search(p)) and not is_symptom
            if not is_func and re.search(
                r"(?i)\b(?:limitazione\s+funzionale|mobilit[aà]|rom\b|"
                r"deficit\s+di|deambul|equilibri|instabilit[aà]\s+posturale)\b",
                p,
            ):
                is_func = not is_symptom
            fp = _normalize_fingerprint_for_lim(p)
            in_note = bool(
                fp
                and any(
                    fp == nf or (len(fp) > 20 and (fp in nf or nf in fp))
                    for nf in note_fps
                )
            )
            # Sintomo/S-leak non è mai una limitazione funzionale misurata
            if is_symptom:
                continue
            # Corpo che cita orecchio già coperto in Note → non in Limitazioni
            if (
                re.search(r"(?i)\borecchi", p)
                and any("orecch" in nd for nd in note_dist)
                and not is_func
            ):
                continue
            # Distretto orecchio/occhio in lim: solo se funzionale misurato
            if tit_l in ("orecchio", "occhi", "occhio") and not is_func:
                continue
            # Copia non-funzionale già nelle note (stesso fingerprint) → drop
            if in_note and not is_func and stesso_dist:
                continue
            kept_parts.append(p)
        if not kept_parts:
            continue
        if tit:
            kept.append(f"{tit}: {'; '.join(kept_parts)}")
        else:
            kept.extend(kept_parts)
    if not kept:
        return ""
    return "\n".join(f"- {x.lstrip('-').strip()}" for x in kept)


def _normalize_fingerprint_for_lim(text: str) -> str:
    t = _RX_BULLET.sub("", (text or "").strip()).lower()
    t = re.sub(r"(?i)^(?:reperto\s+clinico|valutazione\s+funzionale|palpazione)\s*:\s*", "", t)
    t = re.sub(r"^[^:]+:\s*", "", t, count=1)
    t = re.sub(r"[^\w\sàèéìòù]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:160]


def _infer_distretto_clausola(clause: str) -> str:
    # Preferisci regione master sulla clausola (evita titoli Spalla su cervicale/addome)
    try:
        from core.distretto_da_master import risolvi_distretto_da_clausola

        hit = risolvi_distretto_da_clausola(clause)
        if hit:
            return hit
    except Exception:
        pass
    low = (clause or "").lower()
    # Se c'è un prefisso «Spalla: …» ma il corpo mappa altrove, usa il corpo
    if ":" in (clause or "")[:48]:
        head, body = clause.split(":", 1)
        try:
            from core.distretto_da_master import ritolola_titolo_se_corpo_master

            fixed = ritolola_titolo_se_corpo_master(head.strip(), body.strip())
            if fixed:
                return fixed
        except Exception:
            pass
    for rx, label in _DISTRETTO_HINTS:
        if rx.search(low):
            return label
    return "Esame"


def _classifica_clausola_objective(clause: str) -> str:
    """limitazioni | osservazioni | segni (residuo)."""
    c = (clause or "").strip()
    if not c:
        return "segni"
    f = bool(_RX_CLAUSE_FUNCTIONAL.search(c))
    p = bool(_RX_CLAUSE_PALPATORY.search(c))
    if f and not p:
        return "limitazioni"
    if p and not f:
        return "osservazioni"
    if f and p:
        if re.search(r"(?i)\b(?:tensione|fascia|scaleni|processi|palpaz|pavimento|trigemin)\b", c):
            return "osservazioni"
        return "limitazioni"
    if re.search(r"(?i)\brigidit[aà]\b", c):
        return "limitazioni"
    return "segni"


def _raccogli_clausole_objective(obj: Dict[str, Any], *, include_segni: bool = False) -> List[str]:
    from core.osservazioni_esame_referto import (
        _clausole_da_corpo,
        _split_titolo_corpo,
    )

    out: List[str] = []
    keys = ("limitazioni_funzionali",)
    if include_segni:
        keys = ("limitazioni_funzionali", "segni_clinici")
    for key in keys:
        for line in _lines_from_blob(str(obj.get(key) or "")):
            core = _RX_BULLET.sub("", line).strip()
            if not core:
                continue
            _tit, corpo = _split_titolo_corpo(core)
            for c in _clausole_da_corpo(corpo or core):
                if c and len(c) > 6:
                    out.append(c)
    obs_raw = obj.get("osservazioni_esame")
    obs_list: List[str] = []
    if isinstance(obs_raw, list):
        obs_list = [str(x).strip() for x in obs_raw if str(x).strip()]
    elif isinstance(obs_raw, str) and obs_raw.strip():
        obs_list = _lines_from_blob(obs_raw)
    for line in obs_list:
        _tit, corpo = _split_titolo_corpo(_RX_BULLET.sub("", line).strip())
        blob = corpo or line
        for c in _clausole_da_corpo(blob):
            if c and len(c) > 6:
                out.append(c)
    return out


def _dedupe_clausole_list(clauses: List[str]) -> List[str]:
    from core.osservazioni_esame_referto import (
        _fingerprint_clinico,
        _frase_simile_gia_presente,
    )

    kept: List[str] = []
    seen: Set[str] = set()
    for c in clauses:
        pool = seen | set(kept)
        if _frase_simile_gia_presente(c, pool):
            continue
        fp = _fingerprint_clinico(c)
        if fp:
            seen.add(fp)
        kept.append(c)
    return kept


def _breve_clausola(clause: str, max_len: int = 88) -> str:
    c = re.sub(r"\s+", " ", (clause or "").strip())
    if not c:
        return ""
    if not c.endswith("."):
        c += "."
    if len(c) > max_len:
        try:
            from core.clinical_text_truncation import tronca_a_parola

            cut = tronca_a_parola(c.rstrip("."), max_len - 1, ellipsis=True)
        except Exception:
            cut = c[: max_len - 1].rsplit(" ", 1)[0].rstrip(" -–—:;,.") + "…"
        return ripara_parentesi_aperte_o(cut) or cut
    return c


def _sintesi_segni_clinici(
    lim_clauses: List[str], obs_clauses: List[str], extra: List[str]
) -> str:
    """Sintesi breve per distretto (solo reperti funzionali, senza ripetere le note palpatorie)."""
    by_dist: Dict[str, str] = {}
    for c in lim_clauses + extra:
        d = _infer_distretto_clausola(c)
        if d == "Esame":
            continue
        brief = _breve_clausola(c, max_len=72)
        if not brief:
            continue
        low = c.lower()
        if d in by_dist and re.search(r"(?i)^rigidit[aà]\s+in\s+seduta\.?$", c.strip()):
            continue
        if d not in by_dist:
            by_dist[d] = brief.rstrip(".")
    if not by_dist and obs_clauses:
        for c in obs_clauses[:2]:
            d = _infer_distretto_clausola(c)
            if d not in by_dist:
                by_dist[d] = _breve_clausola(c, 72).rstrip(".")
    if not by_dist:
        return ""
    parts = [f"{d.lower()}: {txt}" for d, txt in by_dist.items()]
    return "All'esame obiettivo, " + "; ".join(parts) + "."


def _obs_list_from_objective(obj: Dict[str, Any]) -> List[str]:
    raw = obj.get("osservazioni_esame")
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return _lines_from_blob(raw)
    return []


def _similitudine_segni_limitazioni(segni: str, limitazioni: str) -> float:
    fps = _normalize_fingerprint(segni)
    fpl = _normalize_fingerprint(limitazioni)
    if not fps or not fpl:
        return 0.0
    if fps == fpl:
        return 1.0
    shorter, longer = (fps, fpl) if len(fps) <= len(fpl) else (fpl, fps)
    if len(shorter) > 30 and shorter in longer:
        return len(shorter) / max(len(longer), 1)
    cl_sc = _estrai_clausole_smista(segni)
    cl_lim = _estrai_clausole_smista(limitazioni)
    if not cl_sc or not cl_lim:
        return len(shorter) / max(len(longer), 1) if shorter in longer else 0.0
    set_sc = {_normalize_fingerprint(c) for c in cl_sc}
    set_lim = {_normalize_fingerprint(c) for c in cl_lim}
    set_sc.discard("")
    set_lim.discard("")
    if not set_sc or not set_lim:
        return 0.0
    inter = len(set_sc & set_lim)
    union = len(set_sc | set_lim)
    return inter / union if union else 0.0


def _clause_present_in_pool(clause: str, pool: List[str]) -> bool:
    from core.osservazioni_esame_referto import (
        _atomizza_clausole_prosa_esame,
        _e_stesso_stem_clausola,
        _frase_simile_gia_presente,
        _stem_clausola_esame,
    )

    fp = _normalize_fingerprint(clause)
    if not fp:
        return False
    pool_norm = [str(x).strip() for x in pool if str(x).strip()]
    # Espandi titoli «Distretto: a; b; c» e prose fuse «X e Y» — evita ri-append
    # segni→note di reperti già coperti nello stesso bullet.
    expanded: List[str] = []
    for x in pool_norm:
        expanded.append(x)
        corpo = _corpo_dopo_titolo(x)
        if corpo and corpo != x:
            expanded.append(corpo)
        base = corpo or x
        for part in re.split(r"\s*;\s*|\.\s+", base):
            p = part.strip()
            if len(p) >= 6:
                expanded.append(p)
            for atom in _atomizza_clausole_prosa_esame(p or base):
                if len(atom) >= 6:
                    expanded.append(atom)
    pool_fps = {_normalize_fingerprint(x) for x in expanded}
    pool_fps.discard("")
    if fp in pool_fps:
        return True
    # Contained in a longer note d'esame line (stesso reperto, titolo già corretto in OE)
    if len(fp) >= 20:
        for px in pool_fps:
            if px and (fp in px or (len(px) >= 20 and px in fp)):
                return True
    stem_c = _stem_clausola_esame(clause)
    if stem_c and len(stem_c) >= 12:
        for x in expanded:
            if _e_stesso_stem_clausola(clause, x):
                return True
    return _frase_simile_gia_presente(clause, expanded)


def _estrai_clausole_smista(testo: str) -> List[str]:
    """Clausole atomiche per smistamento (spezza anche monoliti con più frasi)."""
    base = _estrai_clausole_cliniche_da_testo(testo)
    out: List[str] = []
    for chunk in base:
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", chunk) if p.strip()]
        if len(parts) <= 1:
            out.append(chunk)
            continue
        for p in parts:
            p = p if p.endswith((".", "!", "?")) else p + "."
            if len(p) > 8:
                out.append(p)
    return out


def _normalizza_clausola_smista(clause: str) -> str:
    c = re.sub(r"\s+", " ", (clause or "").strip()).strip(" -")
    c = _RX_TEST_FUNZIONALE_PREFIX.sub("", c).strip()
    if c and not c.endswith("."):
        c += "."
    return c


def _smista_clausole_duplicate(
    clauses: List[str],
) -> Tuple[List[str], List[str], List[str]]:
    """Ripartisce clausole duplicate in segni, limitazioni, osservazioni."""
    segni_out: List[str] = []
    lim_out: List[str] = []
    obs_out: List[str] = []
    for raw in _dedupe_clausole_list(clauses):
        c = _normalizza_clausola_smista(raw)
        if len(c) < 8:
            continue
        kind = _classifica_clausola_objective(c)
        if kind == "osservazioni":
            line = c
            if ":" not in line[:40]:
                try:
                    from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                    line = arricchisci_riga_esame_anatomia(c.rstrip("."))
                except Exception:
                    line = c
            obs_out.append(line if line.endswith(".") else line + ".")
        elif kind == "limitazioni":
            lim_out.append(c.rstrip("."))
        elif _RX_POSTURA_ISPEZIONE.search(c):
            segni_out.append(c.rstrip("."))
        elif _RX_CLAUSE_FUNCTIONAL.search(c) and not _RX_CLAUSE_PALPATORY.search(c):
            lim_out.append(c.rstrip("."))
        else:
            segni_out.append(c.rstrip("."))
    return segni_out, lim_out, obs_out


def smista_ruoli_sezioni_objective(obj: Dict[str, Any]) -> None:
    """
    Se ``segni_clinici`` e ``limitazioni_funzionali`` contengono lo stesso testo (copia Gemini),
    smista le clausole nei rispettivi campi. Non modifica contenuti realmente distinti.
    """
    if not isinstance(obj, dict):
        return
    sc = str(obj.get("segni_clinici") or "").strip()
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if not sc or not lim:
        return
    if _similitudine_segni_limitazioni(sc, lim) < 0.85:
        return

    merged = _dedupe_clausole_list(
        _estrai_clausole_smista(sc) + _estrai_clausole_smista(lim)
    )
    if not merged:
        return

    segni_parts, lim_parts, obs_promote = _smista_clausole_duplicate(merged)
    if segni_parts:
        obj["segni_clinici"] = ". ".join(segni_parts) + "."
    else:
        obj["segni_clinici"] = ""
    if lim_parts:
        obj["limitazioni_funzionali"] = "\n".join(
            f"- {x.lstrip('-').strip()}" for x in lim_parts
        )
    else:
        obj["limitazioni_funzionali"] = ""

    if obs_promote:
        obs_list = _obs_list_from_objective(obj)
        for line in obs_promote:
            if not _clause_present_in_pool(line, obs_list):
                obs_list.append(line)
        obj["osservazioni_esame"] = obs_list


_RX_SINTESI_PERCORSO_EVOLUTIVO = re.compile(
    r"(?i)\b("
    r"andamento\s+obiettivo[\-\s]sintomatologico|"
    r"monitoraggio\s+risposta\s+terapeutica|"
    r"proseguire\s+il\s+percorso\s+in\s+corso|"
    r"rivalutare\s+(?:il\s+)?piano\s+terapeutico|"
    r"rispetto\s+(?:alla\s+)?seduta\s+precedente\s+si\s+registra|"
    r"reperti\s+in\s+seduta\s+corrente|"
    r"all['\u2019]?esame\s+odierno"
    r")\b"
)


def _is_sintesi_percorso_evolutivo(text: str) -> bool:
    return bool(_RX_SINTESI_PERCORSO_EVOLUTIVO.search(str(text or "")))


def _ripulisci_segni_duplicati_limitazioni(obj: Dict[str, Any]) -> None:
    """Rimuove da segni_clinici clausole già presenti in limitazioni (non le note d'esame)."""
    sc = str(obj.get("segni_clinici") or "").strip()
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if not sc:
        return
    if _is_sintesi_percorso_evolutivo(sc):
        return
    # Solo limitazioni: i titoli master in segni devono restare visibili in PDF
    # anche se lo stesso reperto è già in osservazioni_esame.
    pool = _lines_from_blob(lim)
    if not pool:
        return
    kept: List[str] = []
    for c in _estrai_clausole_cliniche_da_testo(sc):
        if not _clause_present_in_pool(c, pool):
            kept.append(c.rstrip("."))
    if kept:
        obj["segni_clinici"] = " ".join(
            k if k.endswith((".", "!", "?")) else f"{k}." for k in kept
        )
    elif _similitudine_segni_limitazioni(sc, lim) >= 0.85:
        obj["segni_clinici"] = ""


def _ripulisci_segni_clinici_in_objective(obj: Dict[str, Any]) -> None:
    """Solo placeholder; non cancella narrativa segni clinici."""
    sc = str(obj.get("segni_clinici") or "").strip()
    if sc and _RX_PLACEHOLDER_SEGNI.search(sc):
        obj["segni_clinici"] = ""


def _formatta_segni_clinici_per_distretto(obj: Dict[str, Any]) -> None:
    """Clause-split → master → regroup su ``segni_clinici`` (come note d'esame)."""
    sc = str(obj.get("segni_clinici") or "").strip()
    if not sc or _is_sintesi_percorso_evolutivo(sc):
        return
    try:
        from core.osservazioni_esame_referto import formatta_blob_segni_clinici_referto

        fixed = formatta_blob_segni_clinici_referto(sc)
        if fixed:
            obj["segni_clinici"] = fixed
    except Exception:
        pass


def _formatta_osservazioni_esame_per_distretto(obj: Dict[str, Any]) -> None:
    """Raggruppa e formatta solo le righe già in ``osservazioni_esame`` (senza assorbire segni/limitazioni)."""
    from core.osservazioni_esame_referto import (
        filtra_metadati_righe_note_esame,
        formatta_righe_note_esame_referto,
        spezza_riga_per_distretti,
    )

    obs_raw = obj.get("osservazioni_esame")
    if isinstance(obs_raw, str):
        obs_list = _lines_from_blob(obs_raw)
    elif isinstance(obs_raw, list):
        obs_list = [str(x).strip() for x in obs_raw if str(x).strip()]
    else:
        return

    if not obs_list:
        return

    candidates: List[str] = []
    for x in obs_list:
        s = str(x or "").strip()
        if not s or _RX_EMPTY_LABEL.match(s):
            continue
        for piece in spezza_riga_per_distretti(s):
            if piece:
                candidates.append(piece)

    filtered = filtra_metadati_righe_note_esame(candidates)
    grouped = formatta_righe_note_esame_referto(filtered)
    if grouped:
        obj["osservazioni_esame"] = grouped


def ripara_parentesi_aperte_o(text: str) -> str:
    """Drop incomplete ``(…`` without closing ``)`` in O prose (or drop stub lines)."""
    t = str(text or "").strip()
    if not t:
        return ""
    if t.count("(") <= t.count(")"):
        return t
    depth = 0
    last_open = -1
    for i, ch in enumerate(t):
        if ch == "(":
            if depth == 0:
                last_open = i
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            if depth == 0:
                last_open = -1
    if last_open < 0:
        return t
    head = t[:last_open].rstrip(" ,;:-")
    if not head or _RX_TRUNC_TEXTURE_STUB.match(head):
        return ""
    if not head.endswith((".", "!", "?")):
        head += "."
    return head


def _strip_tart_laundry_from_prose(text: str) -> str:
    """Rimuove elenchi Texture/Tenderness/Asymmetry/ROM/TART score da prosa note/segni."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = _RX_TART_LAUNDRY_CLAUSE.sub("", s)
    # Explicit truncated «(TART» / «(TART:» mid-line (190-style), O only.
    s = _RX_TART_OPEN_TRUNC.sub("", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s*([;,.])\s*\1+", r"\1", s)
    s = re.sub(r"^[;,.]\s*|\s*[;,]$", "", s).strip()
    s = re.sub(r"\s+([;.])", r"\1", s)
    s = ripara_parentesi_aperte_o(s)
    if _RX_TRUNC_TEXTURE_STUB.match(s or ""):
        return ""
    return s


def _is_exam_score_clause(clause: str) -> bool:
    c = (clause or "").strip()
    if not c:
        return False
    if _RX_TRUNC_TEXTURE_STUB.match(c):
        return True
    if _RX_LIM_EXAM_SCORE_DUMP.search(c):
        return True
    return False


_RX_PALPAZIONE_DOMINANTE = re.compile(
    r"(?i)\b(?:dolore\s+alla\s+palpaz|palpazion\w*|dolorabilit\w*)\b"
)
_RX_LEAK_PAZIENTE_O = re.compile(
    r"(?i)\b(?:"
    r"riferit[ao]\s+dal\s+paziente|"
    r"secondo\s+il\s+paziente|"
    r"(?:il|la)\s+paziente\s+riferisce|"
    r"riferisce\s+(?:il|la)\s+paziente"
    r")\b"
)
_RX_ORPHAN_DASH_DOT = re.compile(r"(?i)(?:^|\s)-\.\s*")
_RX_DUP_A_LIVELLO_O = re.compile(
    r"(?i)\b(a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_DUP_ALLA_SEDE_O = re.compile(
    r"(?i)\b((?:al|alla|allo|ai|alle|nel|nella|nello|nei|nelle)\s+"
    r"[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)


def _palpazione_dominante_non_funzionale(clause: str) -> bool:
    """Palpazione/dolorabilità anche se cita apertura bocca come contesto evocativo."""
    c = (clause or "").strip()
    if not c or not _RX_PALPAZIONE_DOMINANTE.search(c):
        return False
    # Solo se non c'è un vero deficit funzionale misurato dominante
    if re.search(
        r"(?i)\b(?:difficolt\w*|mobilit[aà]\s+ridott|limitazione\s+funzionale|"
        r"deficit\s+di\s+controllo|tenuta|caricare\s+il\s+peso)\b",
        c,
    ):
        return False
    return True


def _ha_marker_palpatorio(clause: str) -> bool:
    c = (clause or "").strip()
    if not c:
        return False
    return bool(
        _RX_CLAUSE_PALPATORY.search(c)
        or _RX_PALPAZIONE_DOMINANTE.search(c)
        or _RX_CLAUSE_STRUCTURAL_EXAM.search(c)
        or re.search(
            r"(?i)\b(?:tensione\s+muscolare|scaleni|fascial|texture\s+changes?|"
            r"tart\b|processi\s+trasvers)\b",
            c,
        )
    )


def _atomizza_frammenti_misti_o(text: str) -> List[str]:
    """
    Spezza frasi/clausole: prima su ``. ``, poi prima dei marker d'esame/funzionali
    se la stessa unità mescola reperto + ADL/test.
    """
    raw = re.sub(r"\s+", " ", (text or "").strip()).strip(" -")
    if not raw:
        return []
    sentences = [p.strip() for p in re.split(r"\.\s+", raw) if p.strip()]
    if not sentences:
        sentences = [raw]
    out: List[str] = []
    for sent in sentences:
        has_exam = _ha_marker_palpatorio(sent) or bool(
            _RX_CLAUSE_STRUCTURAL_EXAM.search(sent)
        )
        # Stesso criterio di classifica slot (es. «Mobilità cervicale ridotta…»)
        sent_dot = sent if sent.endswith((".", "!", "?")) else sent + "."
        has_func = _is_functional_adl_clause(sent_dot)
        if has_exam and has_func:
            chunks = [c.strip() for c in _RX_SPLIT_BEFORE_PALP.split(sent) if c.strip()]
            if len(chunks) <= 1:
                chunks = [
                    c.strip() for c in _RX_SPLIT_BEFORE_FUNC.split(sent) if c.strip()
                ]
            if len(chunks) > 1:
                # Ricorsione leggera su pezzi ancora misti (no loop motori)
                for ch in chunks:
                    sub = _atomizza_frammenti_misti_o(ch)
                    out.extend(sub if sub else [ch])
                continue
        out.append(sent)
    return out


def _is_exam_prose_not_functional(clause: str) -> bool:
    """Reperto d'esame (palpazione / struttura / A livello) che non va in Limitazioni."""
    c = (clause or "").strip()
    if not c:
        return False
    if re.search(r"(?i)\bmobilit[aà]\s+non\s+bloccata\b", c):
        return True
    if _RX_CLAUSE_STRUCTURAL_EXAM.search(c):
        # Struttura pura o mista senza ADL misurata → esame
        if not re.search(
            r"(?i)\b(?:difficolt\w*|caricare\s+(?:il\s+)?peso|tenuta|vassoio|"
            r"deficit\s+di\s+controllo|mobilit[aà]\s+ridott|ridotta\s+mobilit)\b",
            c,
        ):
            return True
    if _palpazione_dominante_non_funzionale(c):
        return True
    # Frammento palpatorio atomico (tensione/scaleni/pressione): mai in limitazioni
    if _RX_CLAUSE_PALPATORY.search(c) or _RX_PALPAZIONE_DOMINANTE.search(c):
        if not re.search(
            r"(?i)\b(?:difficolt\w*|mobilit[aà]\s+ridott|caricare\s+il\s+peso|"
            r"tenuta|vassoio|deficit\s+di\s+controllo)\b",
            c,
        ):
            return True
    if _is_functional_adl_clause(c):
        return False
    if _is_exam_score_clause(c):
        return True
    if _RX_LIM_A_LIVELLO_EXAM.search(c):
        return True
    if _RX_CLAUSE_PALPATORY.search(c) and not _RX_CLAUSE_FUNCTIONAL.search(c):
        return True
    return bool(_RX_LIM_PROMOTE_TO_OBS.search(c) and not _is_functional_adl_clause(c))


def _is_functional_adl_clause(clause: str) -> bool:
    c = (clause or "").strip()
    if not c:
        return False
    # Reperto d'esame negativo / strutturale ≠ limitazione funzionale
    if re.search(r"(?i)\bmobilit[aà]\s+non\s+bloccata\b", c):
        return False
    if _RX_CLAUSE_STRUCTURAL_EXAM.search(c) and not re.search(
        r"(?i)\b(?:difficolt\w*|caricare\s+(?:il\s+)?peso|tenuta|vassoio|"
        r"mobilit[aà]\s+ridott|ridotta\s+mobilit|deficit\s+di\s+controllo)\b",
        c,
    ):
        return False
    # Test motorio vassoio = limitazione funzionale (non rumore/utensile)
    if _RX_HAS_VASSOIO.search(c) or re.search(r"(?i)\btest\s+vassoio\b", c):
        return True
    # Palpazione dominante (anche «durante apertura bocca») ≠ limitazione funzionale
    if _palpazione_dominante_non_funzionale(c):
        return False
    # Laundry TART/Texture/ROM-score senza verbi ADL → non è limitazione funzionale
    if _RX_LIM_EXAM_SCORE_DUMP.search(c):
        if not re.search(
            r"(?i)\b(?:difficolt\w*|deambul\w*|correre|cammin\w*|pugilat\w*|"
            r"accavall\w*|scendere|sollev\w*|mantenere\s+posizion)\b",
            c,
        ):
            return False
    if _RX_CLAUSE_FUNCTIONAL.search(c):
        # «ROM (limitato, 2)» matcha limiat/rom ma è score dump
        if _RX_LIM_EXAM_SCORE_DUMP.search(c) and not re.search(
            r"(?i)\b(?:difficolt\w*|deambul|apertura\s+della\s+bocca|masticazione)\b",
            c,
        ):
            return False
        return True
    return bool(
        re.search(
            r"(?i)(?:"
            r"\bdifficolt\w*\s+a\s+(?:mantenere|correre|cammin\w*|sollev\w*|accavall\w*|"
            r"piegar\w*|scendere|aprire|mastic\w*|caricare)\b|"
            r"\bcaricare\s+(?:il\s+)?peso\b|"
            r"\blimitaz\w*\b|"
            r"\bmobilit[aà]\w*.{0,48}(?:ridott\w*|limitat\w*)|"
            r"\b(?:ridotta|limitata)\s+mobilit\w*|"
            r"\b(?:minore\s+)?tenuta\b|"
            r"\bin\s+particolare\s+a\s+(?:destr|sinistr)\w*|"
            r"\brom\b|\bdeambul\w*|\bequilibri\w*|\badl\b|"
            r"\bpugilat\w*"
            r")",
            c,
        )
        and not (
            _RX_LIM_EXAM_SCORE_DUMP.search(c)
            and not re.search(r"(?i)\b(?:difficolt\w*|deambul|correre|cammin)\b", c)
        )
        and not re.search(r"(?i)\bmobilit[aà]\s+non\s+bloccata\b", c)
    )


_RX_STRIP_A_LIVELLO_AFTER_TITLE = re.compile(
    r"(?i)^(\s*(?:[-•*]?\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s*)"
    r"a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]{2,}[,\s:;]+"
)


def collapse_echo_asr_objective_text(text: str) -> str:
    """Collassa eco ASR «A livello X, a livello X» e orfani «-. » in campi O."""
    t = str(text or "")
    if not t.strip():
        return ""
    t = _RX_ORPHAN_DASH_DOT.sub(" ", t)
    prev = None
    for _ in range(4):
        if t == prev:
            break
        prev = t
        t = _RX_DUP_A_LIVELLO_O.sub(r"\1", t)
        t = _RX_DUP_ALLA_SEDE_O.sub(r"\1", t)
        t = re.sub(r"\s*,\s*,+", ", ", t)
        t = re.sub(r"[ \t]{2,}", " ", t)
        t = re.sub(r"\s+([.,;:])", r"\1", t)
    # Solo sotto titolo Distretto: togli filler «A livello X,» ridondante
    t = _RX_STRIP_A_LIVELLO_AFTER_TITLE.sub(r"\1", t)
    return t.strip()


_RX_A_LIVELLO_ONLY = re.compile(
    r"(?i)^(?:[-•*]?\s*)?a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*\.?$"
)


def strip_leak_paziente_da_objective_text(text: str) -> str:
    """Rimuove da O clausole/parentetiche con leak soggettivo paziente."""
    t = str(text or "").strip()
    if not t:
        return ""
    had_patient_paren = bool(
        re.search(r"(?i)\([^)]*riferit[ao]\s+dal\s+paziente[^)]*\)", t)
        or re.search(r"(?i)\([^)]*secondo\s+il\s+paziente[^)]*\)", t)
    )
    # Parentetica intera: «(riferita dal paziente …)»
    t = re.sub(
        r"(?i)\s*\([^)]*riferit[ao]\s+dal\s+paziente[^)]*\)",
        "",
        t,
    )
    t = re.sub(r"(?i)\s*\([^)]*secondo\s+il\s+paziente[^)]*\)", "", t)
    # Solo se c'era attribuzione paziente: togli stub «ipermobilità articolare» orfano
    # Non mangiare il «.» di fine frase (evita mash «profonda Dolore…»).
    if had_patient_paren:
        t = re.sub(
            r"(?i)(?:,\s*)?\bipermobilit[aà]\s+articolare\b",
            "",
            t,
        )
        t = re.sub(r"\s+\.", ".", t)
        t = re.sub(r",\s*\.", ".", t)
    # Clausole che restano con leak esplicito → drop della frase
    kept: List[str] = []
    # Preserva newline (bullet limitazioni); spezza solo frasi sullo stesso rigo
    raw_lines = t.replace("\r\n", "\n").split("\n") if "\n" in t else [t]
    for line in raw_lines:
        line_bits: List[str] = []
        for chunk in re.split(r"(?<=[.!?])\s+|;\s+", line):
            c = chunk.strip()
            c = c.strip(" ,;")
            if not c:
                continue
            core = _RX_BULLET.sub("", c).strip()
            if _RX_LEAK_PAZIENTE_O.search(core):
                continue
            if _RX_A_LIVELLO_ONLY.match(core) or _RX_O_LOC_ONLY.match(core):
                continue
            if re.match(r"(?i)^ginocchia?\)?\.?$", core):
                continue
            line_bits.append(c)
        if line_bits:
            # Se la riga era un bullet, ricomponi senza trasformare in prosa `; `
            if _RX_BULLET.match(line.strip()) or (
                len(line_bits) == 1 and line_bits[0].startswith("-")
            ):
                kept.append(" ".join(line_bits))
            elif len(line_bits) > 1 and all(
                re.match(
                    r"(?i)^[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s*\S",
                    _RX_BULLET.sub("", b).strip(),
                )
                for b in line_bits
            ):
                # Pezzi già «Distretto: …» → resta multilinea, non «A.; B.;»
                kept.extend(line_bits)
            elif re.match(
                r"(?i)^[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s*\S",
                _RX_BULLET.sub("", line).strip(),
            ) and all(re.search(r"[.!?]$", b) for b in line_bits):
                # Nota per distretto già in prosa a frasi: ricomponi con spazio,
                # mai «Sent1.; Sent2.». Se invece i bit vengono da split `;`
                # (frammenti ASR senza «.»), preserva `;` per il fuse referto.
                kept.append(" ".join(line_bits))
            else:
                kept.append("; ".join(line_bits))
    if not kept:
        return ""
    district_kept = any(
        re.match(
            r"(?i)^[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s*\S",
            _RX_BULLET.sub("", x).strip(),
        )
        for x in kept
    )
    out = (
        "\n".join(kept)
        if len(raw_lines) > 1
        or district_kept
        or any(_RX_BULLET.match(x.strip()) for x in kept)
        else "; ".join(kept)
    )
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+,", ",", out)
    out = re.sub(r",\s*;", ";", out)
    out = re.sub(r";\s*;", ";", out)
    out = re.sub(r"\s+\.", ".", out)
    return out.strip(" ,;")


def _applica_echo_e_leak_su_campo_o(val: Any) -> Any:
    if isinstance(val, list):
        out: List[str] = []
        for x in val:
            if not isinstance(x, str) or not x.strip():
                continue
            s = collapse_echo_asr_objective_text(x)
            s = strip_leak_paziente_da_objective_text(s)
            if s:
                out.append(s)
        return out
    if isinstance(val, str) and val.strip():
        s = collapse_echo_asr_objective_text(val)
        # Limitazioni: preserva newline bullet
        if "\n" in s:
            lines = []
            for ln in s.replace("\r\n", "\n").split("\n"):
                cleaned = strip_leak_paziente_da_objective_text(ln)
                if cleaned:
                    lines.append(cleaned)
            return "\n".join(lines)
        return strip_leak_paziente_da_objective_text(s)
    return val


def _e_palpatorio_o_nota_esame(clause: str) -> bool:
    c = (clause or "").strip()
    if not c:
        return False
    if _RX_CLAUSE_PALPATORY.search(c) or _RX_PALPAZIONE_DOMINANTE.search(c):
        return True
    if _RX_CLAUSE_STRUCTURAL_EXAM.search(c):
        return True
    if _RX_LIM_A_LIVELLO_EXAM.search(c):
        return True
    return bool(
        re.search(
            r"(?i)\b(?:tensione\s+muscolare|scaleni|fascial|texture\s+changes?|"
            r"tart\b|processi\s+trasvers)\b",
            c,
        )
    )


def _dedupe_segni_contro_note(segni: str, obs: List[str]) -> str:
    """
    Dedup segni ↔ note: toglie solo duplicati non-palpatori esatti.

    I reperti palpatori/ispezione restano in ``segni_clinici`` anche se già in
    ``osservazioni_esame`` (canone UI: segni = vista reperti per distretto).
    Non formatta: il render per distretto è solo in Pass C di ``canonizza_objective_o``.
    """
    sc = str(segni or "").strip()
    if not sc or not obs:
        return sc
    if _is_sintesi_percorso_evolutivo(sc):
        return sc
    pool = [str(x).strip() for x in obs if str(x).strip()]
    kept: List[str] = []
    for c in _estrai_clausole_cliniche_da_testo(sc):
        in_note = _clause_present_in_pool(c, pool)
        # Palpazione / ispezione: mai svuotare segni solo perché già in note
        if _e_palpatorio_o_nota_esame(c) or _RX_POSTURA_ISPEZIONE.search(c):
            kept.append(c.rstrip("."))
            continue
        if in_note and not _RX_POSTURA_ISPEZIONE.search(c):
            # Dup esatto non-palpatorio già in note → drop
            fp = _normalize_fingerprint(c)
            if fp and any(_normalize_fingerprint(p) == fp for p in pool):
                continue
        kept.append(c.rstrip("."))
    if not kept:
        return ""
    return " ".join(k if k.endswith((".", "!", "?")) else f"{k}." for k in kept)


def _append_clausole_a_segni_clinici(obj: Dict[str, Any], clauses: List[str]) -> None:
    """Unisce clausole palpatorie in ``segni_clinici`` senza formatta (Pass C)."""
    if not clauses or not isinstance(obj, dict):
        return
    sc = str(obj.get("segni_clinici") or "").strip()
    existing_lines = _estrai_clausole_cliniche_da_testo(sc)
    existing = {_normalize_fingerprint(c) for c in existing_lines}
    existing.discard("")
    add: List[str] = []
    for c in clauses:
        frag = re.sub(r"\s+", " ", str(c or "").strip()).rstrip(".")
        if not frag or len(frag) < 6:
            continue
        fp = _normalize_fingerprint(frag)
        if fp and fp in existing:
            continue
        if fp and any(fp in e or e in fp for e in existing if len(e) >= 16):
            continue
        # Stem clinico già nel pool segni → no ri-append (eco «Primo dito» / «Gonfiore»)
        if _clause_present_in_pool(frag, existing_lines + add):
            continue
        add.append(frag)
        if fp:
            existing.add(fp)
        existing_lines.append(frag)
    if not add:
        return
    joined = (sc + " " if sc else "") + " ".join(
        a if a.endswith((".", "!", "?")) else f"{a}." for a in add
    )
    obj["segni_clinici"] = joined.strip()


def _riporta_funzionali_da_note_a_limitazioni(obj: Dict[str, Any]) -> None:
    """ROM/ADL dalle note → limitazioni.

    - Righe miste (palpazione + ROM): il ROM torna in limitazioni.
    - Righe **solo ADL** (difficoltà a correre/sport, senza palpazione/TART):
      escono dalle note (non restano sotto titolo anatomico).
    - Righe d'esame/palpazione pure restano in note (sync DS).
    """
    obs = obj.get("osservazioni_esame")
    if not isinstance(obs, list) or not obs:
        return
    new_obs: List[str] = []
    pulled: List[str] = []
    for ln in obs:
        s = str(ln or "").strip()
        if not s:
            continue
        tit = _distretto_titolo_riga(s)
        corpo = _corpo_dopo_titolo(s)

        def _e_adl_vita_pura(text: str) -> bool:
            """ADL quotidiana/sport senza linguaggio d'esame (test/ROM/palpazione)."""
            t = str(text or "")
            if not t.strip():
                return False
            if re.search(
                r"(?i)\b(?:test\b|palpaz|tart\b|rom\b|supinaz|pronaz|"
                r"torsione|limitazione\s+(?:nel|in|di)|valutaz)\b",
                t,
            ) or _e_palpatorio_o_nota_esame(t):
                return False
            return bool(
                re.search(
                    r"(?i)\b(?:difficolt[aà]\s+a\s+(?:correre|camminare|mantenere|"
                    r"praticare|sollevare|salire|piegarsi|caricare)|"
                    r"caricare\s+(?:il\s+)?peso|"
                    r"praticare\s+(?:il\s+)?(?:pugilat\w*|sport)|"
                    r"mantenere\s+(?:lo\s+)?sport|"
                    r"posizioni\s+prolungate)\b",
                    t,
                )
            )

        # Intera riga solo-ADL (anche «difficoltà a correre e a mantenere…») → lim
        if _e_adl_vita_pura(corpo):
            pulled.append(corpo.rstrip("."))
            continue

        # Solo «Mobilità/ROM limitat*» nudi (no torsione/test/palpazione) → lim.
        # Non toccare «limitazione/torsione in seduta» (reperto d'esame → note/DS).
        if (
            re.search(r"(?i)\b(?:mobilit[aà]\w*|rom)\b.*\blimitat", corpo)
            and not re.search(
                r"(?i)limitazione/torsione|torsione\s+in\s+seduta|palpaz|tensione|"
                r"test\b|vassoio",
                corpo,
            )
            and not _e_palpatorio_o_nota_esame(corpo)
        ):
            pulled.append(corpo.rstrip("."))
            continue

        # Prosa fusa post-referto: spezza su ; / . / « e » tra clausole (non solo ;)
        parts = [
            p.strip().rstrip(".")
            for p in re.split(r"\s*;\s*|\.\s+|\s+e\s+(?=[A-ZÀÈÉÌÒÙa-zàèéìòù])", corpo)
            if p.strip()
        ]
        if len(parts) <= 1:
            new_obs.append(s)
            continue
        flags = []
        for p in parts:
            frag = p if p.endswith(".") else p + "."
            is_palp = _e_palpatorio_o_nota_esame(frag)
            is_func = (
                _is_functional_adl_clause(frag)
                and not is_palp
                and not _RX_CLAUSE_PALPATORY.search(frag)
            )
            flags.append((p, frag, is_palp, is_func))
        if not (any(f[2] for f in flags) and any(f[3] for f in flags)):
            new_obs.append(s)
            continue
        keep_parts: List[str] = []
        for p, frag, _is_palp, is_func in flags:
            if is_func:
                pulled.append(frag.rstrip("."))
            else:
                keep_parts.append(p.rstrip("."))
        if keep_parts:
            try:
                from core.osservazioni_esame_referto import fondi_frammenti_esame_in_prosa

                prosa = fondi_frammenti_esame_in_prosa(
                    keep_parts, titolo=tit or ""
                )
            except Exception:
                prosa = ""
            if tit:
                new_obs.append(f"{tit}: {(prosa or '. '.join(keep_parts)).rstrip('.')}.")
            else:
                new_obs.append((prosa or ". ".join(keep_parts)).rstrip(".") + ".")
    if not pulled:
        return
    obj["osservazioni_esame"] = new_obs
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    existing = {_normalize_fingerprint(x) for x in _lines_from_blob(lim)}
    for p in pulled:
        fp = _normalize_fingerprint(p)
        if fp and fp not in existing:
            lim = (lim + "\n" if lim else "") + f"- {p.lstrip('- ').strip()}"
            if fp:
                existing.add(fp)
    if lim:
        obj["limitazioni_funzionali"] = dedupe_limitazioni_funzionali(lim)


def _normalize_vassoio_campi_o(obj: Dict[str, Any]) -> None:
    lim0 = str(obj.get("limitazioni_funzionali") or "").strip()
    if lim0 and _RX_HAS_VASSOIO.search(lim0):
        obj["limitazioni_funzionali"] = normalizza_marker_test_vassoio(lim0)
    obs0 = obj.get("osservazioni_esame")
    if isinstance(obs0, list) and obs0:
        obj["osservazioni_esame"] = [
            normalizza_marker_test_vassoio(str(x))
            if _RX_HAS_VASSOIO.search(str(x or ""))
            else x
            for x in obs0
        ]
    elif isinstance(obs0, str) and _RX_HAS_VASSOIO.search(obs0):
        obj["osservazioni_esame"] = normalizza_marker_test_vassoio(obs0)


# ---------------------------------------------------------------------------
# Motori O (mansione unica) — chiamati solo da ``canonizza_objective_o``
# Ordine fisso: atomizza → classifica → stem → laterality → render (write unico)
# ---------------------------------------------------------------------------

def _pulisci_testo_o_in_memoria(val: Any) -> Any:
    """Echo ASR + leak paziente + marker vassoio, senza scrivere su ``obj``."""
    cleaned = _applica_echo_e_leak_su_campo_o(val)
    if isinstance(cleaned, str) and _RX_HAS_VASSOIO.search(cleaned):
        return normalizza_marker_test_vassoio(cleaned)
    if isinstance(cleaned, list):
        return [
            normalizza_marker_test_vassoio(str(x))
            if _RX_HAS_VASSOIO.search(str(x or ""))
            else x
            for x in cleaned
        ]
    return cleaned


_RX_CONTINUAZIONE_ORFANA_O = re.compile(
    r"(?i)^(?:"
    r"(?:in\s+particolare|soprattutto)\s+a\s+(?:destr|sinistr)\w*"
    r"|ma\s+"
    r"|con\s+(?:minore\s+)?tenuta\b"
    r")"
)
_RX_DROP_COMPARATIVA_ORFANA_O = re.compile(
    r"(?i)^più\s+dell[aoe]\b"
)


def _e_continua_frammento_orfano_o(text: str) -> bool:
    """Code laterali/comparative che non devono diventare bullet autonomi."""
    corpo = (_corpo_dopo_titolo(text) or text or "").strip()
    return bool(corpo and _RX_CONTINUAZIONE_ORFANA_O.match(corpo))


def _e_drop_comparativa_orfana_o(text: str) -> bool:
    """«Più della cervicale» ASR: rumore, non reperto autonomo."""
    corpo = (_corpo_dopo_titolo(text) or text or "").strip()
    return bool(corpo and _RX_DROP_COMPARATIVA_ORFANA_O.match(corpo))


def _mergia_continuazioni_atomi_o(atoms: List[str]) -> List[str]:
    """Riattacca «Ma… / In particolare… / Soprattutto…»; drop «Più della…»."""
    out: List[str] = []
    for a in atoms or []:
        frag = str(a or "").strip()
        if not frag:
            continue
        if _e_drop_comparativa_orfana_o(frag):
            continue
        if out and _e_continua_frammento_orfano_o(frag):
            prev = out[-1]
            tit = _distretto_titolo_riga(prev)
            corpo_prev = (_corpo_dopo_titolo(prev) or prev).rstrip(" .,;")
            corpo_new = (_corpo_dopo_titolo(frag) or frag).strip()
            if corpo_new[:1].isupper() and len(corpo_new) > 1:
                corpo_new = corpo_new[0].lower() + corpo_new[1:]
            joined = f"{corpo_prev}, {corpo_new}".strip()
            out[-1] = f"{tit}: {joined}" if tit and corpo_prev != prev else joined
            continue
        out.append(frag)
    return out


def _normalize_caps_dopo_punto_o(line: str) -> str:
    """Idempotenza: dopo «. » la frase riparte maiuscola."""
    t = str(line or "")
    if not t:
        return ""
    return re.sub(
        r"([.!?]\s+)([a-zàèéìòù])",
        lambda m: m.group(1) + m.group(2).upper(),
        t,
    )


def _espandi_atomi_testuali_o(text: str) -> List[str]:
    """Spezza una riga in atomi (distretto + misto esame/funzione). Solo split."""
    raw = re.sub(r"\s+", " ", str(text or "").strip())
    if not raw:
        return []
    # Bullet già «Distretto: prosa» mono-ambito: spezza `;` / funzione mista,
    # ma non ri-taglia le frasi fuse con « e » (stabilizza idempotenza).
    # Se il corpo contiene altri «Distretto:» / mash multi-sede → path normale.
    if re.match(r"(?i)^[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s+\S", raw):
        tit = _distretto_titolo_riga(raw)
        corpo = _corpo_dopo_titolo(raw)
        multi_tit = bool(
            re.search(
                r"(?i)(?:^|[.;]\s+)(?:cervicale|lombare|piede|atm|ginocchio|spalla|"
                r"maxillo|mandibol)\s*:",
                corpo or "",
            )
            or re.search(
                r"(?i)\b(?:lombare|cervicale|maxillo|mandibol|atm)\s*\(",
                corpo or "",
            )
        )
        if not multi_tit:
            semi = [p.strip() for p in re.split(r"\s*;\s*", corpo) if p.strip()]
            if len(semi) > 1:
                out_semi: List[str] = []
                for p in semi:
                    piece = f"{tit}: {p}" if tit else p
                    mixed = _atomizza_frammenti_misti_o(piece)
                    out_semi.extend(mixed if mixed else [piece])
                return _mergia_continuazioni_atomi_o(
                    [x for x in out_semi if str(x or "").strip()]
                )
            mixed = _atomizza_frammenti_misti_o(raw)
            if len(mixed) > 1:
                return _mergia_continuazioni_atomi_o(
                    [x for x in mixed if str(x or "").strip()]
                )
            return [raw]
    try:
        from core.osservazioni_esame_referto import spezza_riga_per_distretti

        seeds = spezza_riga_per_distretti(raw) or [raw]
    except Exception:
        seeds = [raw]
    out: List[str] = []
    for seed in seeds:
        seed = str(seed or "").strip()
        if not seed:
            continue
        # Spezza di nuovo pezzi ancora mash (es. «Piede: gonfiore, palpazione cervicale»)
        try:
            from core.osservazioni_esame_referto import spezza_riga_per_distretti as _spezza2

            sub = _spezza2(seed) or [seed]
        except Exception:
            sub = [seed]
        if len(sub) > 1:
            for s in sub:
                out.extend(_espandi_atomi_testuali_o(s))
            continue
        mixed = _atomizza_frammenti_misti_o(seed)
        out.extend(mixed if mixed else [seed])
    return _mergia_continuazioni_atomi_o([x for x in out if str(x or "").strip()])


def motore_atomizza_campi_o(obj: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    Motore atomizza — mansione unica.

    FA: legge segni/note/lim, pulisce in memoria, spezza mash → pezzi atomici
    con provenienza. NON scrive su ``obj``.

    NON FA: classificare slot, dedup/stem, laterality, formatta bullet, write.
    """
    sc = _pulisci_testo_o_in_memoria(str(obj.get("segni_clinici") or ""))
    lim = _pulisci_testo_o_in_memoria(str(obj.get("limitazioni_funzionali") or ""))
    obs_raw = obj.get("osservazioni_esame")
    if isinstance(obs_raw, list):
        obs_in: Any = [str(x) for x in obs_raw if str(x or "").strip()]
    elif isinstance(obs_raw, str) and obs_raw.strip():
        obs_in = obs_raw
    else:
        obs_in = []
    obs_clean = _pulisci_testo_o_in_memoria(obs_in)
    if isinstance(obs_clean, str):
        obs_lines = _lines_from_blob(obs_clean) if obs_clean.strip() else []
    else:
        obs_lines = [str(x).strip() for x in (obs_clean or []) if str(x).strip()]

    pezzi: List[Dict[str, str]] = []
    if sc and not _is_sintesi_percorso_evolutivo(str(sc)):
        for line in re.split(r"\n+", str(sc)):
            core = _RX_BULLET.sub("", (line or "").strip()).strip()
            for atom in _espandi_atomi_testuali_o(core):
                pezzi.append({"text": atom, "src": "segni"})
    for line in obs_lines:
        for atom in _espandi_atomi_testuali_o(line):
            pezzi.append({"text": atom, "src": "note"})
    for line in _lines_from_blob(str(lim or "")):
        for atom in _espandi_atomi_testuali_o(line):
            for sub in _expand_limitazione_line(atom) or [atom]:
                pezzi.append({"text": sub, "src": "limitazioni"})
    return pezzi


def _slot_canonico_pezzo_o(text: str, src: str = "") -> str:
    """Assegna un pezzo atomico a ``note`` | ``limitazioni`` | ``segni``."""
    frag = str(text or "").strip()
    if not frag:
        return "segni"
    frag_dot = frag if frag.endswith((".", "!", "?")) else frag + "."
    is_func = _is_functional_adl_clause(frag_dot)
    is_exam = bool(
        (_is_exam_score_clause(frag_dot) and not is_func)
        or _is_exam_prose_not_functional(frag_dot)
        or _e_palpatorio_o_nota_esame(frag_dot)
        or (
            _RX_LIM_PROMOTE_TO_OBS.search(frag_dot)
            and not is_func
        )
    )
    src_l = (src or "").lower()
    # Funzione/test puro → lim SEMPRE (anche se provenienza note/segni).
    # Note = solo palpazione/struttura/reperto d'esame (SSOT DS).
    if is_func and not is_exam:
        return "limitazioni"
    if is_exam:
        # Anti-migrazione idempotente: pezzi già in segni restano in segni
        # salvo palpazione/struttura SSOT (note). Evita che heal×2 fonda
        # residui segni nella prosa note («X e rigidità…»).
        if src_l == "segni" and not _e_palpatorio_o_nota_esame(frag_dot):
            return "segni"
        return "note"
    # Provenienza lim: non migrare frammenti orfani (tenuta/vassoio) verso segni
    if src_l == "limitazioni":
        return "limitazioni"
    if src_l == "note":
        return "note"
    if _RX_POSTURA_ISPEZIONE.search(frag_dot):
        return "segni"
    return "segni"


def motore_classifica_slot_o(
    pezzi: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    """
    Motore classifica slot — mansione unica.

    FA: per ogni pezzo atomico assegna ``slot`` ∈ {segni, note, limitazioni}.
    Palpazione / gonfiore / metatarso / dolore sotto piede → note (mai lim).
    Solo funzione/test → limitazioni.

    NON FA: dedup/stem, laterality, formatta, scrivere su obj, richiamare altri motori.
    """
    out: List[Dict[str, str]] = []
    for p in pezzi or []:
        text = str(p.get("text") or "").strip()
        if not text or len(text) < 3:
            continue
        src = str(p.get("src") or "")
        slot = _slot_canonico_pezzo_o(text, src=src)
        out.append(
            {
                "text": text.rstrip("."),
                "slot": slot,
                "src": src,
            }
        )
    return out


def _score_informativita_pezzo_o(text: str) -> Tuple[int, int, int]:
    """Più alto = forma preferita in stem dedup (ricchezza, lato, lunghezza)."""
    t = str(text or "")
    # Lato sul fatto (titolo/corpo), non sola parentetica «(destra)» cervicale
    has_lat = 1 if (
        re.search(r"(?i)\bpiede\s+destr", t)
        or re.search(
            r"(?i)(?:piede|dito|gonfior\w*|metatarso).{0,24}(?:destr\w*|sinistr\w*)",
            t,
        )
        or re.search(
            r"(?i)(?:destr\w*|sinistr\w*).{0,24}(?:piede|dito|gonfior\w*)",
            t,
        )
    ) else 0
    # Penalizza mash cross-distretto (piede+cervicale) rispetto al fatto atomico
    mash_penalty = (
        -8
        if (
            re.search(r"(?i)\b(?:piede|gonfior|dito)\b", t)
            and re.search(r"(?i)\b(?:cervical|palpazion)\b", t)
        )
        else 0
    )
    rich = len(re.findall(r"\w+", t)) + mash_penalty
    return (has_lat, rich, len(t))


_RX_LOCATIVO_SEDE_NUDO_O = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:al|alla|allo|ai|alle|nel|nella)\s+"
    r"[a-zàèéìòù][\wàèéìòù\-]*(?:\s+(?:destr\w*|sinistr\w*|dx|sx))?\.?$"
)


def _e_famiglia_carico_piede_o(text: str) -> bool:
    """Stesso fatto ADL: caricare peso su piede/pianta (varianti laterali/formulazione)."""
    t = str(text or "")
    return bool(
        re.search(r"(?i)\bcaricare\s+(?:il\s+)?peso\b", t)
        and re.search(r"(?i)\b(?:piede|pianta)\b", t)
    )


def _e_stesso_fatto_o(a: str, b: str) -> bool:
    """Identità clinica per stem (famiglie canoniche + stem generico)."""
    from core.osservazioni_esame_referto import _e_stesso_stem_clausola

    if _e_famiglia_carico_piede_o(a) and _e_famiglia_carico_piede_o(b):
        return True
    return _e_stesso_stem_clausola(a, b)


def _frag_funzionale_puro_o(text: str) -> bool:
    frag = str(text or "").strip()
    if not frag:
        return False
    frag_dot = frag if frag.endswith((".", "!", "?")) else frag + "."
    if not _is_functional_adl_clause(frag_dot):
        return False
    if _is_exam_prose_not_functional(frag_dot) or _e_palpatorio_o_nota_esame(frag_dot):
        return False
    return True


def motore_stem_dedup_o(pezzi: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """
    Motore stem/identità — mansione unica.

    FA: normalizza identità clinica e collassa lo stesso fatto; preferisce la
    forma più informativa (+ lato se già nel testo). Cross-slot: eco lim di un
    reperto già in note/segni → drop dal lim; eco funzionale in note/segni se
    già in lim → drop (dedup, non riclassifica).

    NON FA: cambiare slot dei pezzi tenuti, laterality attach, formatta, write.
    """
    by_slot: Dict[str, List[Dict[str, str]]] = {
        "note": [],
        "segni": [],
        "limitazioni": [],
    }
    for p in pezzi or []:
        slot = str(p.get("slot") or "segni")
        if slot not in by_slot:
            slot = "segni"
        text = str(p.get("text") or "").strip()
        if not text:
            continue
        # Locativo nudo «Al piede destra» se c'è già reperto stesso ambito → skip
        if _RX_LOCATIVO_SEDE_NUDO_O.match(_corpo_dopo_titolo(text) or text):
            anatom = re.search(
                r"(?i)\b(piede|cervicale|lombare|ginocchio|spalla|anca)\b",
                text,
            )
            if anatom and any(
                anatom.group(1).lower() in str(k.get("text") or "").lower()
                and len(str(k.get("text") or "")) > len(text) + 4
                for k in by_slot[slot]
            ):
                continue
        bucket = by_slot[slot]
        replaced = False
        for i, kept in enumerate(bucket):
            if _e_stesso_fatto_o(text, kept["text"]):
                # Preferisci ricchezza; se il perdente ha il lato, trasferiscilo
                cur = kept["text"]
                if _score_informativita_pezzo_o(text) > _score_informativita_pezzo_o(
                    cur
                ):
                    winner, loser = text, cur
                else:
                    winner, loser = cur, text
                if not re.search(
                    r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", winner
                ) and re.search(r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", loser):
                    m_lat = re.search(r"(?i)\b(destr\w*|sinistr\w*)\b", loser)
                    if m_lat:
                        try:
                            from core.osservazioni_esame_referto import (
                                _attacca_lateralita,
                            )

                            winner = _attacca_lateralita(winner, m_lat.group(1))
                        except Exception:
                            pass
                bucket[i] = {**kept, "text": winner}
                replaced = True
                break
        if not replaced:
            bucket.append(dict(p, text=text, slot=slot))

    # Secondo passaggio: drop locativi nudi rimasti dopo pezzi ricchi
    for slot, bucket in by_slot.items():
        rich = [k for k in bucket if not _RX_LOCATIVO_SEDE_NUDO_O.match(
            _corpo_dopo_titolo(k["text"]) or k["text"]
        )]
        cleaned: List[Dict[str, str]] = []
        for k in bucket:
            corpo = _corpo_dopo_titolo(k["text"]) or k["text"]
            if _RX_LOCATIVO_SEDE_NUDO_O.match(corpo):
                anatom = re.search(
                    r"(?i)\b(piede|cervicale|lombare|ginocchio|spalla|anca)\b",
                    k["text"],
                )
                if anatom and any(
                    anatom.group(1).lower() in r["text"].lower() for r in rich
                ):
                    continue
            cleaned.append(k)
        by_slot[slot] = cleaned

    # Cross lim ← note/segni: togli da lim i fatti d'esame già presenti altrove
    exam_pool = by_slot["note"] + by_slot["segni"]
    kept_lim: List[Dict[str, str]] = []
    for lim_p in by_slot["limitazioni"]:
        if any(_e_stesso_fatto_o(lim_p["text"], e["text"]) for e in exam_pool):
            # Stesso fatto d'esame eco in lim → drop (mai tenere gonfiore in lim)
            if _e_palpatorio_o_nota_esame(lim_p["text"]) or _is_exam_prose_not_functional(
                lim_p["text"] if lim_p["text"].endswith(".") else lim_p["text"] + "."
            ):
                continue
        kept_lim.append(lim_p)
    by_slot["limitazioni"] = kept_lim

    # Cross note/segni ← lim: togli funzionale già in lim (no ripeti mobilità/vassoio)
    lim_pool = list(by_slot["limitazioni"])
    for slot_name in ("note", "segni"):
        kept_ex: List[Dict[str, str]] = []
        for ep in by_slot[slot_name]:
            if _frag_funzionale_puro_o(ep["text"]) and any(
                _e_stesso_fatto_o(ep["text"], lp["text"]) for lp in lim_pool
            ):
                continue
            # Anche senza match stem: funzionale puro non resta in note/segni
            if _frag_funzionale_puro_o(ep["text"]):
                # Trasloca identity in lim se assente (dedup slot, non rewrite prosa)
                if not any(_e_stesso_fatto_o(ep["text"], lp["text"]) for lp in lim_pool):
                    moved = {**ep, "slot": "limitazioni"}
                    by_slot["limitazioni"].append(moved)
                    lim_pool.append(moved)
                continue
            kept_ex.append(ep)
        by_slot[slot_name] = kept_ex

    # Anti-shrink note: se segni ha forma più ricca dello stesso stem, upgrade note
    for sp in by_slot["segni"]:
        for i, np in enumerate(by_slot["note"]):
            if _e_stesso_fatto_o(sp["text"], np["text"]):
                if _score_informativita_pezzo_o(sp["text"]) > _score_informativita_pezzo_o(
                    np["text"]
                ):
                    by_slot["note"][i] = {**np, "text": sp["text"]}
                elif _score_informativita_pezzo_o(np["text"]) > _score_informativita_pezzo_o(
                    sp["text"]
                ):
                    # Upgrade segni stub dalla note ricca (stesso fatto, no cambio slot)
                    sp["text"] = np["text"]
                break

    # Dedup lim finale (carico pianta↔piede, pezzi traslocati)
    lim_final: List[Dict[str, str]] = []
    for lim_p in by_slot["limitazioni"]:
        hit = False
        for i, kept in enumerate(lim_final):
            if _e_stesso_fatto_o(lim_p["text"], kept["text"]):
                if _score_informativita_pezzo_o(lim_p["text"]) > _score_informativita_pezzo_o(
                    kept["text"]
                ):
                    winner, loser = lim_p["text"], kept["text"]
                else:
                    winner, loser = kept["text"], lim_p["text"]
                if not re.search(
                    r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", winner
                ) and re.search(r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", loser):
                    m_lat = re.search(r"(?i)\b(destr\w*|sinistr\w*)\b", loser)
                    if m_lat:
                        try:
                            from core.osservazioni_esame_referto import (
                                _attacca_lateralita,
                            )

                            winner = _attacca_lateralita(winner, m_lat.group(1))
                        except Exception:
                            pass
                lim_final[i] = {**kept, "text": winner}
                hit = True
                break
        if not hit:
            lim_final.append(lim_p)
    by_slot["limitazioni"] = lim_final

    return by_slot["note"] + by_slot["segni"] + by_slot["limitazioni"]


def _lato_attestato_in_pool(text: str, pool: List[str]) -> str:
    """Ritorna destro/sinistro se attestato su pezzi correlati (stesso stem/distretto)."""
    from core.osservazioni_esame_referto import _e_stesso_stem_clausola

    if re.search(r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", text or ""):
        return ""
    # Solo stesso stem (niente match anatomico largo → evita doppi «piede destra»)
    for other in pool:
        if not other or other == text:
            continue
        if not _e_stesso_stem_clausola(text, other):
            continue
        m = re.search(r"(?i)\b(destr\w*|sinistr\w*)\b", other)
        if m:
            tok = m.group(1).lower()
            if tok.startswith("destr"):
                return "destro" if not tok.endswith("a") else "destra"
            return "sinistro" if not tok.endswith("a") else "sinistra"
        if re.search(r"(?i)\bdx\b", other):
            return "destro"
        if re.search(r"(?i)\bsx\b", other):
            return "sinistro"
    # Titolo «Piede destro» sul pezzo stesso o su note correlate stesso stem già gestito;
    # fallback: titolo distretto nel pool con lato, solo se anatomia compatibile stretta
    tit_self = _distretto_titolo_riga(text)
    if tit_self and re.search(r"(?i)\b(?:destr|sinistr)\b", tit_self):
        return ""
    for other in pool:
        tit = _distretto_titolo_riga(other)
        if not tit or not re.search(r"(?i)\b(?:destr|sinistr)\b", tit):
            continue
        # Stesso ambito anatomico titolo↔corpo
        if re.search(r"(?i)\bpiede\b", tit) and re.search(
            r"(?i)\b(?:piede|dito|metatarso|gonfior)\b", text
        ):
            m = re.search(r"(?i)\b(destr\w*|sinistr\w*)\b", tit)
            if m:
                tok = m.group(1).lower()
                if tok.startswith("destr"):
                    return "destro" if not tok.endswith("a") else "destra"
                return "sinistro" if not tok.endswith("a") else "sinistra"
    return ""


def motore_laterality_o(pezzi: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """
    Motore laterality — mansione unica.

    FA: attacca il lato al pezzo solo se attestato nel pool (stesso stem/distretto).
    NON FA: riscrivere la prosa clinica, cambiare slot, dedup, formatta, write.
    """
    from core.osservazioni_esame_referto import _attacca_lateralita

    pool = [str(p.get("text") or "") for p in (pezzi or [])]
    out: List[Dict[str, str]] = []
    for p in pezzi or []:
        text = str(p.get("text") or "").strip()
        if not text:
            continue
        # Già lateralizzato (corpo o titolo) → no-op
        if re.search(r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", text):
            out.append({**p, "text": text})
            continue
        # Frammenti funzionali / code lim: non attaccare lato anatomico
        if p.get("slot") == "limitazioni" or _is_functional_adl_clause(
            text if text.endswith(".") else text + "."
        ):
            out.append({**p, "text": text})
            continue
        lato = _lato_attestato_in_pool(text, pool)
        if lato:
            tit = _distretto_titolo_riga(text)
            corpo = _corpo_dopo_titolo(text)
            if tit and corpo != text:
                new_corpo = _attacca_lateralita(corpo, lato)
                text = f"{tit}: {new_corpo}"
            else:
                text = _attacca_lateralita(text, lato)
        out.append({**p, "text": text})
    return out


def _split_lim_per_problema(text: str) -> List[str]:
    """Spezza mash limitazioni in unità per problema (solo split, no rewrite)."""
    core = _RX_BULLET.sub("", str(text or "").strip()).strip()
    if not core:
        return []
    # Nest «, Arto superiore: …» / «- Distretto:» dentro lo stesso bullet → spezza subito
    nest_bits = re.split(
        r"(?i)(?:^|(?<=[\s,;]))(?:-\s+)?(?="
        r"(?:Cervicale|Lombare|Dorsale|Anca|Spalla|Ginocchio|ATM(?:\s*/\s*mandibola)?|"
        r"Sacro|Piede|Mano|Polso|Gamba|Tallone|Gluteo|"
        r"Arto\s+superiore|Arto\s+inferiore)\s*:"
        r")",
        core,
    )
    nest_bits = [b.strip(" ,;") for b in nest_bits if b and b.strip(" ,;")]
    if len(nest_bits) >= 2:
        flat: List[str] = []
        for b in nest_bits:
            flat.extend(_split_lim_per_problema(b))
        if flat:
            return flat
    # Unità tipiche: mobilità X / difficoltà Y / test vassoio… / ridotta mobilità Z
    parts = re.split(
        r"(?i),\s*(?="
        r"difficolt|"
        r"ridotta\s+mobilit|"
        r"mobilit[aà]\s+ridott|"
        r"(?:difficolt\w*\s+nel\s+)?controllo\s+del|"
        r"sollevamento\s+della\s+gamba|"
        r"(?:test\s+)?vassoio|"
        r"minore\s+tenuta"
        r")",
        core,
    )
    parts = [p.strip(" ,;.") for p in parts if p and p.strip(" ,;.")]
    if len(parts) <= 1:
        return [core if core.endswith(".") else core + "."]
    # Riattacca code «in particolare a destra» / «con minore tenuta…» al pezzo vassoio
    merged: List[str] = []
    for p in parts:
        if merged and re.match(
            r"(?i)^(?:in\s+particolare|con\s+minore\s+tenuta|con\s+tenuta)",
            p,
        ):
            merged[-1] = f"{merged[-1].rstrip('.')}, {p}"
            continue
        # «minore tenuta…» orfana dopo split su se stessa
        if merged and re.match(r"(?i)^minore\s+tenuta", p):
            merged[-1] = f"{merged[-1].rstrip('.')}, {p}"
            continue
        merged.append(p)
    return [m if m.endswith(".") else m + "." for m in merged if m]


_DISTRETTO_RENDER_ORDER = (
    "cervicale",
    "lombare",
    "piede",
    "atm",
    "trigemino",
    "ginocchio",
    "spalla",
    "anca",
    "caviglia",
)


def _ordine_riga_distretto_o(line: str) -> Tuple[int, str]:
    tit = (_distretto_titolo_riga(line) or line[:40]).lower()
    for i, key in enumerate(_DISTRETTO_RENDER_ORDER):
        if key in tit:
            return (i, tit)
    return (80, tit)


def _collapse_eco_locativo_in_riga_o(line: str) -> str:
    """Format-only: toglie eco «al piede destra … e al piede destra»."""
    t = str(line or "").strip()
    if not t:
        return ""
    prev = None
    for _ in range(3):
        if t == prev:
            break
        prev = t
        t = re.sub(
            r"(?i)(\b(?:al|alla|allo)\s+(?:piede|spalla|ginocchio|caviglia)\s+"
            r"(?:destr\w*|sinistr\w*))\b([^.]*)\s+e\s+\1\b",
            r"\1\2",
            t,
        )
        t = re.sub(
            r"(?i)\s+e\s+(?:al|alla|allo)\s+(?:piede|spalla|ginocchio|caviglia)\s+"
            r"(?:destr\w*|sinistr\w*)\b",
            "",
            t,
        )
        t = re.sub(r"\s{2,}", " ", t).strip(" ,;")
    return t


def _strip_a_livello_dopo_titolo_o(line: str) -> str:
    """Format-only: toglie «A livello X,» ridondante sotto titolo Distretto."""
    t = str(line or "").strip()
    if not t:
        return ""
    t = _RX_STRIP_A_LIVELLO_AFTER_TITLE.sub(r"\1", t)
    # Anche in mezzo frase dopo punto: «…. A livello cervicale, …»
    tit = _distretto_titolo_riga(t)
    if tit:
        key = re.escape(re.split(r"\s+", tit)[0])
        t = re.sub(
            rf"(?i)([.!?]\s+)a\s+livello\s+{key}\w*\s*[,:]?\s*",
            r"\1",
            t,
        )
    # Drop eco ASR «, più della cervicale» già fuso in prosa
    t = re.sub(r"(?i)\s*,\s*più\s+dell[aoe]\s+\w+", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;")
    return _normalize_caps_dopo_punto_o(t)


def _assicura_titolo_lim_o(frag: str) -> str:
    """Se il bullet lim è orfano senza distretto, inferisci dal corpo."""
    core = _RX_BULLET.sub("", str(frag or "").strip()).strip()
    if not core:
        return ""
    tit = _distretto_titolo_riga(core)
    corpo = _corpo_dopo_titolo(core)
    if tit and corpo != core:
        return core if core.endswith(".") else core + "."
    low = core.lower()
    label = ""
    if re.search(r"(?i)\b(?:ginocchio|dietro\s+il\s+ginocchio)\b", low):
        label = "Ginocchio"
    elif re.search(r"(?i)\b(?:vassoio|tenuta|sollevamento\s+della\s+gamba)\b", low):
        label = "Gamba"
    elif re.search(r"(?i)\b(?:piede|pianta|metatarso)\b", low):
        label = "Piede"
    elif re.search(r"(?i)\b(?:lomb|lombosacr)\b", low):
        label = "Lombare"
    elif re.search(r"(?i)\bcervic", low):
        label = "Cervicale"
    if label:
        body = core[0].upper() + core[1:] if core else core
        out = f"{label}: {body}"
        return out if out.endswith(".") else out + "."
    return core if core.endswith(".") else core + "."


def _collapse_same_titolo_segni_lines(lines: List[str]) -> List[str]:
    """
    Collassa righe con lo stesso titolo distretto se una è stem/sottoinsieme
    dell'altra (forma ricca vince). Idempotente; corpus-general.
    """
    out: List[str] = []
    for ln in lines or []:
        tit = (_distretto_titolo_riga(ln) or "").lower()
        corpo = (_corpo_dopo_titolo(ln) or ln).strip()
        if not corpo:
            continue
        replaced = False
        for i, kept in enumerate(out):
            tit_k = (_distretto_titolo_riga(kept) or "").lower()
            if tit and tit_k and tit != tit_k:
                continue
            if not tit and not tit_k:
                pass
            elif not tit or not tit_k:
                continue
            corpo_k = (_corpo_dopo_titolo(kept) or kept).strip()
            if _e_stesso_fatto_o(corpo, corpo_k) or (
                corpo.lower().rstrip(".") in corpo_k.lower()
                or corpo_k.lower().rstrip(".") in corpo.lower()
            ):
                if _score_informativita_pezzo_o(ln) > _score_informativita_pezzo_o(kept):
                    out[i] = ln
                replaced = True
                break
        if not replaced:
            out.append(ln)
    return out


def motore_render_campi_o(obj: Dict[str, Any], pezzi: List[Dict[str, str]]) -> None:
    """
    Motore render — mansione unica; **unico write** sui campi O.

    FA: formatta note/segni a bullet per distretto; lim a bullet per problema;
    scrive ``segni_clinici``, ``osservazioni_esame``, ``limitazioni_funzionali``.

    NON FA: atomizzare, riclassificare, stem dedup, laterality (già fatti a monte).
    """
    note_bits = [
        p["text"]
        for p in pezzi
        if p.get("slot") == "note"
        and p.get("text")
        and not _frag_funzionale_puro_o(str(p["text"]))
    ]
    segni_bits = [
        p["text"]
        for p in pezzi
        if p.get("slot") == "segni"
        and p.get("text")
        and not _frag_funzionale_puro_o(str(p["text"]))
    ]
    lim_bits: List[str] = []
    for p in pezzi:
        if p.get("slot") != "limitazioni" or not p.get("text"):
            continue
        lim_bits.extend(_split_lim_per_problema(p["text"]))

    # Note: formatta per distretto (anti-shrink: pezzi già stem-preferiti)
    tmp_note: Dict[str, Any] = {"osservazioni_esame": note_bits}
    _formatta_osservazioni_esame_per_distretto(tmp_note)
    obs_out = tmp_note.get("osservazioni_esame") or []
    if isinstance(obs_out, list):
        obs_lines = [
            _strip_a_livello_dopo_titolo_o(
                _collapse_eco_locativo_in_riga_o(str(x).rstrip().rstrip("."))
            )
            for x in obs_out
            if str(x).strip()
        ]
        obs_lines = [x for x in obs_lines if x and not _frag_funzionale_puro_o(x)]
        obs_lines.sort(key=_ordine_riga_distretto_o)
        obj["osservazioni_esame"] = obs_lines
    else:
        obj["osservazioni_esame"] = []

    # Segni: vista reperti = note formattate (ricche) + residui segni non funzionali
    segni_seed = list(obj.get("osservazioni_esame") or [])
    for sb in segni_bits:
        if not any(_e_stesso_fatto_o(sb, k) for k in segni_seed):
            segni_seed.append(sb)
    seed_dedup: List[str] = []
    for s in segni_seed:
        hit = False
        for i, k in enumerate(seed_dedup):
            if _e_stesso_fatto_o(s, k):
                if _score_informativita_pezzo_o(s) > _score_informativita_pezzo_o(k):
                    seed_dedup[i] = s
                hit = True
                break
        if not hit:
            seed_dedup.append(s)
    postura_bits = [
        s for s in segni_bits if _RX_POSTURA_ISPEZIONE.search(str(s or ""))
    ]
    tmp_segni: Dict[str, Any] = {"segni_clinici": "\n".join(seed_dedup)}
    _formatta_segni_clinici_per_distretto(tmp_segni)
    sc_out = str(tmp_segni.get("segni_clinici") or "").strip()
    sc_lines = [ln for ln in sc_out.splitlines() if ln.strip()] if sc_out else []
    # Formatta per distretto può droppare postura/ispezione senza titolo anatomico
    for pb in postura_bits:
        frag = pb if str(pb).endswith((".", "!", "?")) else f"{pb}."
        if not any(
            _normalize_fingerprint(frag) == _normalize_fingerprint(x)
            or frag.rstrip(".").lower() in x.lower()
            for x in sc_lines
        ):
            sc_lines.insert(0, frag)
    if sc_lines:
        # Distretti anatomici ordinati; postura resta in testa
        dist_lines = [
            _strip_a_livello_dopo_titolo_o(_collapse_eco_locativo_in_riga_o(ln))
            for ln in sc_lines
            if not _RX_POSTURA_ISPEZIONE.search(ln)
        ]
        dist_lines = [
            x for x in dist_lines if x and not _frag_funzionale_puro_o(x)
        ]
        post_lines = [ln for ln in sc_lines if _RX_POSTURA_ISPEZIONE.search(ln)]
        # Se postura è già fusa in una riga distretto, non tenere la riga orfana
        # (anti IDEM: pass-1 lasciava Dorsale:Postura + Dorsale:Torace…e postura).
        post_kept: List[str] = []
        for pl in post_lines:
            corpo_p = (_corpo_dopo_titolo(pl) or pl).rstrip(".").lower()
            if any(
                corpo_p and corpo_p in (_corpo_dopo_titolo(d) or d).lower()
                for d in dist_lines
            ):
                continue
            post_kept.append(pl)
        dist_lines = _collapse_same_titolo_segni_lines(dist_lines)
        dist_lines.sort(key=_ordine_riga_distretto_o)
        obj["segni_clinici"] = "\n".join(post_kept + dist_lines)
    else:
        obj["segni_clinici"] = ""

    # Limitazioni: bullet per problema, solo funzione
    lim_final: List[str] = []
    seen_lim: List[str] = []
    for lb in lim_bits:
        core = _RX_BULLET.sub("", lb).strip()
        if not core or re.match(r"(?i)^mobilit[aà]\s+non\s+bloccata\.?$", core):
            continue
        corpo_lim = _corpo_dopo_titolo(core)
        # Code lateralità orfane («In particolare a destra») senza verbo funzionale
        if re.match(
            r"(?i)^(?:in\s+particolare|soprattutto)\s+a\s+(?:destr|sinistr)\w*\.?$",
            corpo_lim or core,
        ):
            continue
        if _is_exam_prose_not_functional(core) or (
            _e_palpatorio_o_nota_esame(core) and not _is_functional_adl_clause(core)
        ):
            continue
        if not _is_functional_adl_clause(core):
            continue
        frag = _assicura_titolo_lim_o(core)
        if _RX_HAS_VASSOIO.search(frag):
            frag = normalizza_marker_test_vassoio(frag)
        # Riattacca «con minore tenuta…» al bullet vassoio precedente
        if lim_final and re.match(
            r"(?i)^(?:piede:\s*|gamba:\s*)?(?:con\s+)?minore\s+tenuta\b",
            _corpo_dopo_titolo(frag) or frag,
        ):
            lim_final[-1] = lim_final[-1].rstrip(".") + ", " + (
                _corpo_dopo_titolo(frag) or frag
            ).rstrip(".")
            if not lim_final[-1].endswith("."):
                lim_final[-1] += "."
            continue
        if any(_e_stesso_fatto_o(frag, x) for x in seen_lim):
            continue
        lim_final.append(frag)
        seen_lim.append(frag)
    lim_txt = (
        "\n".join(f"- {x.lstrip('- ').strip()}" for x in lim_final) if lim_final else ""
    )
    # Gate anti-nest: mai lasciare gamba/mani sotto Cervicale o nest Arto superiore.
    if lim_txt:
        try:
            lim_txt = compatta_limitazioni_funzionali(lim_txt) or lim_txt
        except Exception:
            pass
    obj["limitazioni_funzionali"] = lim_txt


def _canonizza_objective_o_once(obj: Dict[str, Any]) -> None:
    """Una passata atomizza→classifica→stem→laterality→render (no fixed-point)."""
    pezzi = motore_atomizza_campi_o(obj)
    pezzi = motore_classifica_slot_o(pezzi)
    pezzi = motore_stem_dedup_o(pezzi)
    pezzi = motore_laterality_o(pezzi)
    motore_render_campi_o(obj, pezzi)


def canonizza_objective_o(obj: Dict[str, Any]) -> None:
    """
    Entry point unico testo O (idempotente). Motori a mansione unica in sequenza:

    1. ``motore_atomizza_campi_o`` — spezza mash → pezzi
    2. ``motore_classifica_slot_o`` — pezzo → segni|note|limitazioni
    3. ``motore_stem_dedup_o`` — stesso fatto → una menzione (forma ricca)
    4. ``motore_laterality_o`` — attacca lato se attestato
    5. ``motore_render_campi_o`` — **unico write** bullet per distretto / lim per problema
    6. ``limitazioni_prose_normalize`` — post-map: un prose block per distretto

    Fixed-point: due passate interne così ``f(f(x)) == f(x)`` per heal/export
    (la 2ª passata assorbe migrazioni note←segni residue della 1ª).

    Nessuna catena esterna scrub→formatta→promote. ``allinea`` / heal / «Pulisci O»
    / export / ``soap_corpus_gate.applica_motori_soap_corpus`` richiamano solo questo
    entrypoint per il testo O. Regressione: ``tests/test_soap_corpus_gate.py``.
    """
    if not isinstance(obj, dict):
        return
    _canonizza_objective_o_once(obj)
    # Stabilizza: empiricamente p2==p3 sui fail IDEM_SO corpus (DB50).
    _canonizza_objective_o_once(obj)
    # Post-mapping: aggregate limitazioni micro-lines by distretto into prose.
    try:
        from core.limitazioni_prose_normalize import (
            apply_limitazioni_prose_normalize_on_obj,
        )

        apply_limitazioni_prose_normalize_on_obj(obj)
    except Exception:
        pass


def riallinea_ruoli_campi_o_leggero(obj: Dict[str, Any]) -> None:
    """
    Compat post-sync: delega all'entrypoint unico ``canonizza_objective_o``.
    Non introduce una catena diversa (niente scrub→formatta→promote parallelo).
    """
    if not isinstance(obj, dict):
        return
    canonizza_objective_o(obj)


def render_canonico_objective_o(obj: Dict[str, Any]) -> None:
    """
    Compat: no-op se i campi sono già stati scritti da ``canonizza_objective_o``.
    Mantenuto per call-site legacy; non riapre una seconda pipeline.
    """
    _ = obj
    return


def scrub_objective_cross_field_quality(obj: Dict[str, Any]) -> None:
    """Compat: delega a ``canonizza_objective_o`` (pipeline A/B/C unico)."""
    canonizza_objective_o(obj)


def scrub_limitazioni_solo_funzionali(obj: Dict[str, Any]) -> None:
    """Limitazioni = solo ADL/funzione; palpazione → segni (mai drop silenzioso)."""
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if not lim:
        return
    kept: List[str] = []
    promote_segni: List[str] = []
    for line in _lines_from_blob(lim):
        core = _RX_BULLET.sub("", line).strip()
        if not core:
            continue
        core = ripara_parentesi_aperte_o(core)
        if not core or _RX_TRUNC_TEXTURE_STUB.match(core):
            continue
        # Mega-line mista: atomizza funzione vs palpazione
        parts = _atomizza_frammenti_misti_o(core)
        if not parts:
            parts = [core]
        for p in parts:
            frag = p if p.endswith(".") else p + "."
            frag = ripara_parentesi_aperte_o(frag)
            if not frag:
                continue
            if _is_exam_score_clause(frag) and not _is_functional_adl_clause(frag):
                continue
            if _is_exam_prose_not_functional(frag) or _RX_CLAUSE_PALPATORY.search(frag):
                promote_segni.append(frag.rstrip("."))
                continue
            if _is_functional_adl_clause(frag):
                kept.append(frag.rstrip("."))
                continue
            kept.append(frag.rstrip("."))
    if kept:
        # Un bullet per unità
        deduped = dedupe_clinical_lines(
            [k if k.endswith(".") else k + "." for k in kept], max_items=12
        )
        obj["limitazioni_funzionali"] = "\n".join(
            f"- {x.lstrip('-').strip()}" for x in deduped
        )
    else:
        obj["limitazioni_funzionali"] = ""
    if promote_segni:
        _append_clausole_a_segni_clinici(obj, promote_segni)
        # Anche in note (SSOT DS), senza perdere il pezzo
        try:
            obs = obj.get("osservazioni_esame")
            if isinstance(obs, str):
                obs_list = _lines_from_blob(obs)
            elif isinstance(obs, list):
                obs_list = [str(x).strip() for x in obs if str(x).strip()]
            else:
                obs_list = []
            for frag in promote_segni:
                line = frag if frag.endswith(".") else frag + "."
                if ":" not in line[:40]:
                    try:
                        from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                        line = arricchisci_riga_esame_anatomia(line)
                    except Exception:
                        pass
                if not _clause_present_in_pool(line, obs_list):
                    obs_list.append(line.rstrip("."))
            if obs_list:
                obj["osservazioni_esame"] = obs_list
        except Exception:
            pass


def _ripara_parentesi_campi_o(obj: Dict[str, Any]) -> None:
    sc = str(obj.get("segni_clinici") or "").strip()
    if sc:
        fixed = ripara_parentesi_aperte_o(sc)
        obj["segni_clinici"] = fixed
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if lim:
        lines = []
        for ln in _lines_from_blob(lim):
            f = ripara_parentesi_aperte_o(ln)
            if f:
                lines.append(f)
        obj["limitazioni_funzionali"] = (
            "\n".join(f"- {x.lstrip('-').strip()}" for x in lines) if lines else ""
        )
    obs = obj.get("osservazioni_esame")
    if isinstance(obs, list):
        cleaned = []
        for x in obs:
            f = ripara_parentesi_aperte_o(str(x or "").strip())
            if f and not _RX_TRUNC_TEXTURE_STUB.match(f):
                cleaned.append(f)
        obj["osservazioni_esame"] = cleaned
    elif isinstance(obs, str) and obs.strip():
        lines = []
        for ln in _lines_from_blob(obs):
            f = ripara_parentesi_aperte_o(ln)
            if f and not _RX_TRUNC_TEXTURE_STUB.match(f):
                lines.append(f)
        obj["osservazioni_esame"] = lines


def _strip_tart_laundry_from_notes_and_segni(obj: Dict[str, Any]) -> None:
    """Se esistono DS strutturate, togli laundry TART da note/segni; drop stub truncati."""
    ds_list = obj.get("disfunzioni_somatiche")
    has_ds = isinstance(ds_list, list) and any(isinstance(d, dict) for d in ds_list)

    sc = str(obj.get("segni_clinici") or "").strip()
    if sc:
        # Sempre drop stub truncati; laundry se DS presenti o se è solo score dump
        fixed_lines = []
        for ln in sc.replace("\r\n", "\n").split("\n"):
            ln = ln.strip()
            if not ln:
                continue
            ln = ripara_parentesi_aperte_o(ln)
            if not ln or _RX_TRUNC_TEXTURE_STUB.match(ln):
                continue
            if has_ds or _RX_LIM_EXAM_SCORE_DUMP.search(ln):
                ln2 = _strip_tart_laundry_from_prose(ln) if has_ds else ln
                if not ln2 or _RX_TRUNC_TEXTURE_STUB.match(ln2):
                    continue
                # Se dopo strip resta solo rumore score, drop
                if has_ds and _RX_LIM_EXAM_SCORE_DUMP.search(ln2) and len(ln2) < 80:
                    continue
                fixed_lines.append(ln2)
            else:
                fixed_lines.append(ln)
        obj["segni_clinici"] = "\n".join(fixed_lines) if fixed_lines else ""

    obs = obj.get("osservazioni_esame")
    if isinstance(obs, list):
        cleaned = []
        for x in obs:
            s = ripara_parentesi_aperte_o(str(x or "").strip())
            if not s or _RX_TRUNC_TEXTURE_STUB.match(s):
                continue
            if has_ds:
                s = _strip_tart_laundry_from_prose(s)
            if not s or _RX_TRUNC_TEXTURE_STUB.match(s):
                continue
            # ADL funzionale mal ancorato sotto titolo ginocchio senza ginocchio nel corpo
            tit = _distretto_titolo_riga(s)
            corpo = _corpo_dopo_titolo(s)
            if (
                tit
                and re.search(r"(?i)ginocchi", tit)
                and re.search(
                    r"(?i)\b(?:difficolt[aà]\s+a\s+(?:correre|cammin|mantenere)|pugilat)\b",
                    corpo,
                )
                and not re.search(r"(?i)ginocchi", corpo)
            ):
                # Sposta in limitazioni se funzionale, non lasciare sotto ginocchio
                lim = str(obj.get("limitazioni_funzionali") or "").strip()
                bullet = corpo if corpo.endswith(".") else corpo + "."
                if bullet.lower() not in lim.lower():
                    obj["limitazioni_funzionali"] = (
                        (lim + "\n" if lim else "") + f"- {bullet.lstrip('- ').strip()}"
                    )
                continue
            cleaned.append(s)
        obj["osservazioni_esame"] = cleaned


def _dedupe_notes_against_ds(obj: Dict[str, Any]) -> None:
    """Non ripetere in note d'esame la stessa riga già in DS (note/riga_origine)."""
    ds_list = obj.get("disfunzioni_somatiche")
    if not isinstance(ds_list, list) or not ds_list:
        return
    ds_fps: Set[str] = set()
    for ds in ds_list:
        if not isinstance(ds, dict):
            continue
        for key in ("note", "riga_origine"):
            fp = _normalize_fingerprint(str(ds.get(key) or ""))
            if fp and len(fp) >= 12:
                ds_fps.add(fp)
        tart = ds.get("tart") if isinstance(ds.get("tart"), dict) else {}
        dist = str(ds.get("distretto_osservazione") or ds.get("nodo_specifico") or "").strip()
        if dist and tart:
            t_val = tart.get("T", tart.get("t"))
            if t_val is not None:
                ds_fps.add(_normalize_fingerprint(f"{dist}: TART {t_val}"))
    if not ds_fps:
        return
    obs = obj.get("osservazioni_esame")
    if not isinstance(obs, list):
        return
    kept = []
    for ln in obs:
        s = str(ln or "").strip()
        if not s:
            continue
        fp = _normalize_fingerprint(s)
        if fp and any(
            fp == df or (len(fp) > 24 and (fp in df or df in fp)) for df in ds_fps
        ):
            # Tieni prosa clinica libera se ha contenuto oltre TART score
            if _RX_LIM_EXAM_SCORE_DUMP.search(s) and not _is_functional_adl_clause(s):
                # Solo score / echo DS → drop
                if len(fp) < 100 or _RX_LIM_EXAM_SCORE_DUMP.search(s):
                    corpo = _corpo_dopo_titolo(s)
                    if _RX_LIM_EXAM_SCORE_DUMP.search(corpo) and not re.search(
                        r"(?i)\b(?:palpaz|tensione|scaleni|fascia|test\s+di)\b", corpo
                    ):
                        continue
        kept.append(s)
    obj["osservazioni_esame"] = kept


def _unifica_segni_limitazioni_in_osservazioni_esame(obj: Dict[str, Any]) -> None:
    """Deprecato: non assorbire più segni/limitazioni nelle note d'esame."""
    _formatta_osservazioni_esame_per_distretto(obj)


def _promote_clinical_notes_from_limitazioni(obj: Dict[str, Any]) -> None:
    """Sposta reperti palpatori/TART finiti in limitazioni → note + segni."""
    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if not lim:
        return
    keep_lim: List[str] = []
    promote: List[str] = []
    for line in _lines_from_blob(lim):
        core = _RX_BULLET.sub("", line).strip()
        if not core:
            continue
        parts = _atomizza_frammenti_misti_o(core)
        if not parts:
            parts = [core]
        for p in parts:
            frag = p if p.endswith(".") else p + "."
            frag = ripara_parentesi_aperte_o(frag)
            if not frag:
                continue
            # Laundry TART/Texture puro → drop (resta in DS strutturate)
            if _is_exam_score_clause(frag) and not _is_functional_adl_clause(frag):
                if not (
                    _RX_CLAUSE_PALPATORY.search(frag)
                    or re.search(r"(?i)\b(?:fascia|scaleni|sub-occip|palpaz)\b", frag)
                ):
                    continue
            if _is_functional_adl_clause(frag) and not _is_exam_prose_not_functional(frag):
                keep_lim.append(frag)
                continue
            if (
                _is_exam_prose_not_functional(frag)
                or _RX_LIM_PROMOTE_TO_OBS.search(frag)
                or _RX_CLAUSE_PALPATORY.search(frag)
            ):
                if ":" not in frag[:40]:
                    try:
                        from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                        frag = arricchisci_riga_esame_anatomia(frag)
                    except Exception:
                        pass
                promote.append(frag)
            else:
                keep_lim.append(frag)
    if promote:
        obs = obj.get("osservazioni_esame")
        if isinstance(obs, str):
            obs_list = _lines_from_blob(obs)
        elif isinstance(obs, list):
            obs_list = [str(x).strip() for x in obs if str(x).strip()]
        else:
            obs_list = []
        for frag in promote:
            if not _clause_present_in_pool(frag, obs_list):
                obs_list.append(frag.rstrip("."))
        obj["osservazioni_esame"] = obs_list
        _append_clausole_a_segni_clinici(obj, [p.rstrip(".") for p in promote])
    if keep_lim:
        obj["limitazioni_funzionali"] = "\n".join(
            f"- {x.lstrip('-').strip()}" for x in keep_lim
        )
    elif promote or lim:
        obj["limitazioni_funzionali"] = ""


def replenish_osservazioni_esame_from_ds(obj: Dict[str, Any]) -> None:
    """Ripristina note d'esame dalle DS se mancanti; non re-dump laundry TART già strutturata."""
    ds_list = obj.get("disfunzioni_somatiche")
    if not isinstance(ds_list, list) or not ds_list:
        return
    obs_raw = obj.get("osservazioni_esame")
    if isinstance(obs_raw, str):
        obs_list = _lines_from_blob(obs_raw)
    elif isinstance(obs_raw, list):
        obs_list = [str(x).strip() for x in obs_raw if str(x).strip()]
    else:
        obs_list = []
    seen = {_normalize_fingerprint(x) for x in obs_list if _normalize_fingerprint(x)}
    lim_fps = _limitazioni_fingerprints(str(obj.get("limitazioni_funzionali") or ""))
    for ds in ds_list:
        line = _line_from_ds_row(ds)
        if not line:
            continue
        # Metadato Termine/Contesto non è nota clinica
        try:
            from core.osservazioni_esame_referto import riga_e_metadato_estrazione_tart

            if riga_e_metadato_estrazione_tart(line):
                continue
        except Exception:
            pass
        # Non riversare echo TART numerico se le note hanno già prosa e la DS ha tart strutturato
        if (
            obs_list
            and isinstance(ds.get("tart"), dict)
            and _RX_LIM_EXAM_SCORE_DUMP.search(line)
            and not re.search(r"(?i)\b(?:palpaz|tensione|fascia|scaleni|test)\b", line)
        ):
            continue
        if _RX_KEEP_OBS_ALWAYS.search(line):
            fp = _normalize_fingerprint(line)
            if fp and fp not in seen:
                obs_list.append(line)
                seen.add(fp)
            continue
        fp = _normalize_fingerprint(line)
        if not fp or fp in seen:
            continue
        if fp in lim_fps or any(len(fp) > 24 and (fp in lf or lf in fp) for lf in lim_fps):
            if re.search(r"(?i)\b(?:rom|mobilit|rigidit)\b", line) and not _RX_KEEP_OBS_ALWAYS.search(line):
                continue
        obs_list.append(line)
        seen.add(fp)
    if obs_list:
        obj["osservazioni_esame"] = obs_list


def _segni_duplica_altro(segni: str, obs: List[str], lim: str) -> bool:
    fp_s = _normalize_fingerprint(segni)
    if not fp_s:
        return True
    pool = [_normalize_fingerprint(x) for x in obs] + [
        _normalize_fingerprint(x) for x in _lines_from_blob(lim)
    ]
    pool = [p for p in pool if p]
    if fp_s in pool:
        return True
    for p in pool:
        if len(fp_s) > 40 and (fp_s in p or p in fp_s):
            return True
    return False


def _soap_preserve_user_objective(soap: Dict[str, Any], obj: Dict[str, Any]) -> bool:
    """True se O è testo operatore: non ri-spezzare limitazioni/segni/note.

    ``_soap_user_edited`` globale (edit S/A) non basta: altrimenti O sporca resta
    bloccata e il path update flattena i segni («A.\\nB.» → «A.; B.»).
    """
    if soap.get("_objective_user_edited"):
        return True
    if obj.get("_user_edited") or obj.get("limitazioni_funzionali_operatore"):
        return True
    if obj.get("segni_clinici_operatore") or obj.get("osservazioni_esame_operatore"):
        return True
    return False


def consolidate_objective_sections(
    soap: Dict[str, Any],
    *,
    preserve_user_objective: Optional[bool] = None,
) -> None:
    """Ripulisce duplicati e label vuote in objective (in-place).

    Pipeline corta:
      1) prep echo/leak + confluisci DS-determinanti → note
      2) sync note→DS (senza scrub/formatta)
      3) cleanup DS-linked (replenish / TART laundry)
      4) ``canonizza_objective_o`` una sola volta (A/B/C)
      5) sanitizza ICF (no secondo sync, no secondo canonizza)

    Con ``preserve_user_objective`` / flag operatore: solo note→DS + ICF, senza
    riscrivere la prosa O.
    """
    if not isinstance(soap, dict):
        return
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return

    pulisci_artefatti_sincronizzazione_objective(obj)

    # Echo ASR + leak S subito: evita distretti falsi da parentetiche paziente.
    for key in ("segni_clinici", "limitazioni_funzionali"):
        if key in obj:
            obj[key] = _applica_echo_e_leak_su_campo_o(obj.get(key))
    if "osservazioni_esame" in obj:
        obj["osservazioni_esame"] = _applica_echo_e_leak_su_campo_o(
            obj.get("osservazioni_esame")
        )

    preserve = (
        bool(preserve_user_objective)
        if preserve_user_objective is not None
        else _soap_preserve_user_objective(soap, obj)
    )
    def _fonti_seed_o() -> tuple:
        g = str(
            soap.get("_trascrizione_riferimento")
            or soap.get("_testo_colloquio_grezzo")
            or ""
        ).strip()
        n = str(
            soap.get("note_operatore")
            or soap.get("_note_operatore")
            or soap.get("note_cliniche")
            or ""
        ).strip()
        return g, n

    if preserve:
        try:
            from core.soap_ssot_objective import allinea_objective_ssot

            _g, _n = _fonti_seed_o()
            allinea_objective_ssot(
                soap,
                scrub=False,
                sync_ds=True,
                sanitize_icf=True,
                preserve_prosa=True,
                grezzo=_g,
                note_operatore=_n,
            )
        except Exception:
            pass
        # allinea aggiorna objective in-place; riagganciare se il riferimento cambia.
        obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else obj
        return

    # Gemini copia segni≡lim: smista prima della confluenza DS.
    smista_ruoli_sezioni_objective(obj)
    # Palpazione in lim → note (serve al sync DS); senza formatta/re-fuse.
    _promote_clinical_notes_from_limitazioni(obj)
    scrub_limitazioni_solo_funzionali(obj)
    _ripara_parentesi_campi_o(obj)

    try:
        from core.ds_da_note_esame import confluisci_reperti_funzionali_in_note_esame

        confluisci_reperti_funzionali_in_note_esame(obj)
    except Exception:
        pass

    # Sync mid-path: seed extract_exam+note → note canoniche → DS (stabilità).
    try:
        from core.soap_ssot_objective import allinea_objective_ssot

        _g, _n = _fonti_seed_o()
        allinea_objective_ssot(
            soap,
            scrub=False,
            sync_ds=True,
            sanitize_icf=False,
            preserve_prosa=False,
            grezzo=_g,
            note_operatore=_n,
        )
    except Exception:
        pass

    # sync deep-copia e sostituisce soap["objective"]: riagganciare il riferimento.
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else obj

    replenish_osservazioni_esame_from_ds(obj)
    _strip_tart_laundry_from_notes_and_segni(obj)
    _dedupe_notes_against_ds(obj)

    # Anatomia precisa (stile ACTIVE) con contesto grezzo — prima del render unico.
    try:
        from core.soap_s_organizzazione import arricchisci_osservazioni_esame_anatomia

        ctx = " ".join(
            str(x or "")
            for x in (
                soap.get("_testo_colloquio_grezzo"),
                soap.get("testo_colloquio_grezzo"),
                (soap.get("subjective") or {}).get("descrizione_sintomi")
                if isinstance(soap.get("subjective"), dict)
                else "",
            )
        )
        obs_now = obj.get("osservazioni_esame")
        if isinstance(obs_now, list) and obs_now:
            fixed = arricchisci_osservazioni_esame_anatomia(obs_now, contesto=ctx)
            if fixed:
                obj["osservazioni_esame"] = fixed
    except Exception:
        pass

    try:
        from core.clinical_text_orthography import apply_orthography_to_objective_inplace

        apply_orthography_to_objective_inplace(obj)
    except Exception:
        pass

    _ripulisci_segni_clinici_in_objective(obj)
    _ripulisci_segni_duplicati_limitazioni(obj)
    _ripara_parentesi_campi_o(obj)

    # Unico write A/B/C su segni/note/lim (no secondo scrub/formatta a catena).
    canonizza_objective_o(obj)

    # ICF dopo canonizza. NON ri-sync DS (vedi test_consolidate_preserva_ds_*).
    try:
        from core.soap_ssot_objective import allinea_objective_ssot

        allinea_objective_ssot(
            soap,
            scrub=False,
            sync_ds=False,
            sanitize_icf=True,
            preserve_prosa=False,
        )
    except Exception:
        pass


def infer_fattori_allevianti_da_contesto(
    soap: Dict[str, Any], step1_parsed: Optional[Dict[str, Any]] = None
) -> None:
    """
    Backfill non invasivo dei fattori S da Step 1 (array first-class + euristiche
    ancorate al testo). Non sovrascrive mai valori già presenti in subjective.
    """
    if not isinstance(soap, dict):
        return
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return

    def _vuoto(val: Any) -> bool:
        if val is None:
            return True
        if isinstance(val, str):
            return not val.strip()
        if isinstance(val, list):
            return not any(str(x).strip() for x in val)
        return False

    if not _vuoto(sub.get("fattori_aggravanti")) and not _vuoto(
        sub.get("fattori_allevianti")
    ):
        return
    try:
        from core.fattori_modulanti_estrazione import estrai_fattori_modulanti

        aggr, allev = estrai_fattori_modulanti(step1_parsed)
    except Exception:
        return
    if aggr and _vuoto(sub.get("fattori_aggravanti")):
        sub["fattori_aggravanti"] = aggr if len(aggr) > 1 else aggr[0]
    if allev and _vuoto(sub.get("fattori_allevianti")):
        sub["fattori_allevianti"] = allev if len(allev) > 1 else allev[0]


def split_markdown_h3_sections(text: str) -> List[Tuple[str, str]]:
    sections: List[Tuple[str, str]] = []
    title = ""
    body: List[str] = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^###\s+(.+)$", line.strip())
        if m:
            if title or body:
                sections.append((title, "\n".join(body).strip()))
            title = m.group(1).strip()
            body = []
        else:
            body.append(line)
    if title or body:
        sections.append((title, "\n".join(body).strip()))
    return sections


def _is_evolutivo_not_alleviante_line(line: str) -> bool:
    t = (line or "").lower()
    return bool(re.search(r"(?i)\b(?:beneficio|alleviant|migliorat)\b", t))


def objective_reperti_unificati_per_pdf(obj: Dict[str, Any]) -> List[str]:
    if not isinstance(obj, dict):
        return []
    lines: List[str] = []
    raw = obj.get("osservazioni_esame")
    if isinstance(raw, list):
        lines.extend(str(x).strip() for x in raw if str(x).strip())
    elif isinstance(raw, str) and raw.strip():
        lines.extend(_lines_from_blob(raw))
    sc = str(obj.get("segni_clinici") or "").strip()
    if sc and not _RX_PLACEHOLDER_SEGNI.search(sc):
        lines.append(sc)
    return dedupe_clinical_lines(lines, max_items=32)


def apply_soap_output_polish(
    soap: Dict[str, Any],
    codici: Any,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Any:
    if isinstance(soap, dict):
        consolidate_objective_sections(soap)
    return codici
