# -*- coding: utf-8 -*-
"""
Anti-loop e smistamento per `storia_recente_problema_attuale` (cataloghi mobilità LLM).
"""

from __future__ import annotations

import re
from typing import List, Sequence, Tuple

MAX_STORIA_ITEMS_AFTER_FILTER = 14

_RX_TRATTAMENTO_TEMPLATE = re.compile(
    r"(?i)^trattamento\s+per\s+problematiche\s+(?:al|alla|alle|ai|agli|all['\u2019])",
)
_RX_TRATTAMENTO_PER_CATALOG = re.compile(r"(?i)^trattamento\s+per\s+")
_RX_TRATTAMENTO_GENERIC = re.compile(
    r"(?i)^trattamento\s+(?:osteopatico|fisioterapico|conservativo)",
)
_RX_TRATTAMENTO_ITER_RICCO = re.compile(
    r"(?i)\b("
    r"a\s+catania|con\s+beneficio|beneficio\s+temporaneo|"
    r"eseguit[ao]|infiltraz|integratori|neurochirurg|osteopat[ao]"
    r")\b",
)
_RX_ITER_IN_SINTOMI = re.compile(
    r"(?i)\b("
    r"consulto\s+(?:ortopedico|neurochirurgico|con\s+)|"
    r"esecuzione\s+di\s+(?:risonanza|infiltrazion|tac|rx|esami)|"
    r"terapie?\s+per\s+la\s+schiena|"
    r"prescrizione\s+di\s+integratori"
    r")\b",
)
_RX_ANAM_DA_STORIA = re.compile(
    r"(?i)\b("
    r"protesi\s+d['\u2019]?anca|coxartrosi|epicondilite|distacco\s+epifisario|"
    r"commozione\s+cerebrale|frattura\s+del\s+naso|artroscop|meniscectom|"
    r"laminectom|discectom|ernia\s+discale|patologia\s+discale|"
    r"intervento\s+(?:chirurgico|all['\u2019])|appendicectom|"
    r"contusion|lussazion|rottura\s+tendin|"
    r"a\s+\d{1,2}\s+anni\b|anni\s+fa|minorenne"
    r")\b",
)

_RX_MOB_CATALOG = re.compile(
    r"(?i)^miglioramento\s+(?:generale\s+)?della\s+mobilit[aà]\s+"
    r"(?:articolare\s+)?(?:del|della|dell['\u2019])\s+.+$",
)
_RX_BENEF_MOB_CATALOG = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+esercizi\s+di\s+"
    r"(?:mobilizzazione|stretching)\s+(?:del|della|dell['\u2019])\s+.+$",
)
_RX_BENEFICIO_FLESSIONE_CATALOG = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+esercizi\s+di\s+flessione",
)
_RX_BENEFICIO_ESERCIZI_ANY = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+esercizi\s+di\s+",
)
_RX_BENEFICIO_TORSIONE = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+esercizi\s+di\s+torsione\b",
)
_RX_MIGLIORAMENTO_MOB_DISTRETTO = re.compile(
    r"(?i)^miglioramento\s+(?:della\s+)?mobilit[aà]\s+(?:del|della|dell['\u2019]|a\s+|articolare\s+a\s+)",
)
_RX_AUMENTO_MOB_DISTRETTO = re.compile(
    r"(?i)^aumento\s+(?:della\s+)?mobilit[aà]\s+(?:del|della|dell['\u2019])",
)
_RX_RIDUZIONE_FASTIDIO = re.compile(
    r"(?i)^riduzione\s+(?:del\s+)?fastidio\s+(?:alla|al|della|del)",
)
_RX_VALUTAZIONE_SEDUTA = re.compile(
    r"(?i)^valutazione\s+(?:della|del|di)\s+",
)
_RX_MOBILIZZAZIONE_SEDUTA = re.compile(
    r"(?i)^mobilizzazione\s+articolare\s+(?:di|del|della)",
)
_RX_DISCUSSIONE_PIANO_SEDUTA = re.compile(
    r"(?i)^(?:discussione\s+(?:su|sulla)|consigli\s+comportamentali|"
    r"esercizi\s+domiciliari\s+proposti|valutazione\s+della\s+risposta)",
)
_RX_BENEFICIO_TRATTAMENTO_CATALOG = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+trattamento\s+per\b",
)
_RX_BENEFICIO_MOV_TERAPIA = re.compile(
    r"(?i)^beneficio\s+riferito\s+da\s+movimento/terapia\b",
)
_RX_MIGLIORAMENTO_MOB_PAREN = re.compile(
    r"(?i)^miglioramento\s+(?:generale\s+)?della\s+mobilit[aà]\s+articolare\s*[\(:]",
)
_RX_RIDUZIONE_RIGIDITA = re.compile(r"(?i)^riduzione\s+(?:della\s+)?rigidit")
_RX_SBLOCCO_ARTICOLARE = re.compile(r"(?i)^sblocco\s+del\s+")
_RX_ITER_REALE = re.compile(
    r"(?i)\b("
    r"visita\s+(?:ortopedic|fisioterap|osteopat|da\s+fisiatra|reumatolog)|"
    r"consulto\s+(?:ortopedic|neurochirurg|reumatolog)|"
    r"infiltraz|risonanza\s+magnetica|\brmn\b|\btac\b|"
    r"\brx\s+(?:bacino|rachide)|esami\s+ematici|"
    r"terapie\s+per\s+la\s+schiena|prescrizione\s+di\s+integratori|"
    r"valutazione\s+del\s+nervo|in\s+programma"
    r")\b",
)
_RX_MOB_GENERIC = re.compile(
    r"(?i)^(?:"
    r"beneficio\s+da\s+esercizi\s+di\s+(?:mobilizzazione|stretching)\b.+"
    r"|miglioramento\s+(?:generale\s+)?della\s+mobilit[aà]\s+articolare\s+generale"
    r"|beneficio\s+da\s+esercizi\s+.+ripristinare\s+la\s+mobilit"
    r")",
)
_RX_CATALOGO_SYNTH = re.compile(
    r"(?i)catalogo\s+ripetuto\s+dal\s+modello|miglioramenti\s+di\s+mobilit[aà]\s+riferiti\s+su\s+pi[uù]\s+distretti",
)
_RX_FUNZIONALE_CARICO = re.compile(
    r"(?i)\b(fare\s+la\s+spesa|zaino|carico|trasport\w*\s+peso|spesa\s+con)\b",
)
_RX_PIANO_HINT = re.compile(
    r"(?i)\b("
    r"nuot(?:o|are)|vasche|stile\s+libero|stile\s+rana|onde\s+d['\u2019]?urto|"
    r"dosaggio\s+dei\s+carichi|tecnica\s+nel\s+nuoto|orizzontalizz|"
    r"palestra|personal\s+trainer|ginnastica\s+(?:mirata|personalizzat)|"
    r"contattare\s+(?:un\s+)?personal|fare\s+la\s+spesa|zaino|percorso\s+di\s+ginnastica|"
    r"incoraggiare\s+il\s+nuoto|pianificare\s+un\s+percorso|"
    r"monitorare\s+la\s+stabilizzazione|stabilizzazione\s+dei\s+sintomi|"
    r"proseguire\s+(?:il\s+)?percorso\s+riabilitativ|follow\s*-?\s*up|"
    r"valutazione\s+di\s+onde|valutare\s+onde"
    r")\b",
)
_RX_ANAM_REMOTA = re.compile(
    r"(?i)\b("
    r"sinusite\s+cronica|anni\s+fa\b|osgood|osteocondrite\s+giovanile|"
    r"condrite\s+giovanile|storia\s+di\s+dolore\s+lombare\s+acuto"
    r")\b",
)
_RX_META_VUOTA = re.compile(
    r"(?i)\b("
    r"orchestra\s+armonizzat|parametri\s+di\s+bilanciamento|"
    r"autoregolazione\s+del\s+corpo"
    r")\b",
)
_RX_SINTOMO_IN_STORIA = re.compile(
    r"(?i)^(dolore|limitazione|rigidit[aà]|tensione)\b",
)
_RX_BENEFICIO_EVOLUTIVO = re.compile(
    r"(?i)^beneficio\s+(?:riferito\s+da|da)\s+",
)


def is_piano_hint_line(line: str) -> bool:
    """Piano terapeutico esplicito — non beneficio/evoluzione in seduta."""
    t = (line or "").strip()
    if not t or not _RX_PIANO_HINT.search(t):
        return False
    if _RX_BENEFICIO_EVOLUTIVO.match(t) or is_beneficio_esercizio_catalog_line(t):
        return False
    if re.match(r"(?i)^beneficio\s+riferito\b", t):
        return False
    return True


def is_beneficio_esercizio_catalog_line(text: str) -> bool:
    """Spam LLM: «Beneficio riferito da esercizi di …» ripetuto (flessione, torsione, ecc.)."""
    t = (text or "").strip()
    if not t:
        return False
    return bool(
        _RX_BENEFICIO_ESERCIZI_ANY.match(t)
        or _RX_BENEFICIO_FLESSIONE_CATALOG.match(t)
        or _RX_BENEFICIO_TORSIONE.match(t)
        or _RX_BENEFICIO_TRATTAMENTO_CATALOG.match(t)
        or _RX_BENEFICIO_MOV_TERAPIA.match(t)
        or _RX_BENEF_MOB_CATALOG.match(t)
    )


def is_valutazione_terapista_seduta_line(text: str) -> bool:
    """Catalogo valutazione/mobilizzazione in seduta — non iter anamnestico."""
    t = (text or "").strip()
    if not t:
        return False
    if _RX_VALUTAZIONE_SEDUTA.match(t) and len(t) < 220:
        return True
    if _RX_MOBILIZZAZIONE_SEDUTA.match(t):
        return True
    if _RX_DISCUSSIONE_PIANO_SEDUTA.match(t):
        return True
    return False


def is_seduta_outcome_catalog_line(text: str) -> bool:
    """Esiti in seduta catalogati per distretto (non iter anamnestico)."""
    t = (text or "").strip()
    if not t:
        return False
    if is_beneficio_esercizio_catalog_line(t):
        return True
    if is_valutazione_terapista_seduta_line(t):
        return True
    if is_mobility_catalog_line(t):
        return True
    if is_trattamento_problematiche_template(t):
        return True
    if _RX_MIGLIORAMENTO_MOB_PAREN.match(t):
        return True
    if _RX_MIGLIORAMENTO_MOB_DISTRETTO.match(t):
        return True
    if _RX_AUMENTO_MOB_DISTRETTO.match(t):
        return True
    if _RX_RIDUZIONE_FASTIDIO.match(t):
        return True
    if _RX_RIDUZIONE_RIGIDITA.match(t):
        return True
    if _RX_SBLOCCO_ARTICOLARE.match(t) and len(t) < 140:
        return True
    if re.match(r"(?i)^miglioramento\s+della\s+mobilit", t) and len(t) < 200:
        return True
    return False


def is_mobility_catalog_line(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    return bool(
        _RX_MOB_CATALOG.match(t)
        or _RX_BENEF_MOB_CATALOG.match(t)
        or _RX_MOB_GENERIC.match(t)
        or _RX_MIGLIORAMENTO_MOB_PAREN.match(t)
    )


def is_iter_anamnestico_line(text: str) -> bool:
    """Visite/esami/iter — da tenere in storia (non comprimere come catalogo seduta)."""
    t = (text or "").strip()
    if not t or is_seduta_outcome_catalog_line(t):
        return False
    if _RX_ITER_REALE.search(t):
        return True
    if re.match(
        r"(?i)^(visite?|consulto|infiltraz|risonanza|rm\b|tac\b|rx\b|terapie\b)",
        t,
    ):
        return True
    return False


def is_catalog_synthesis_line(text: str) -> bool:
    return bool(_RX_CATALOGO_SYNTH.search(text or ""))


def is_trattamento_problematiche_template(text: str) -> bool:
    """Catalogo LLM: «Trattamento per problematiche al X» e «Trattamento per rigidità/…»."""
    t = (text or "").strip()
    if not t:
        return False
    if _RX_TRATTAMENTO_TEMPLATE.match(t) or _RX_TRATTAMENTO_GENERIC.match(t):
        return True
    if _RX_TRATTAMENTO_PER_CATALOG.match(t):
        if _RX_TRATTAMENTO_ITER_RICCO.search(t) and not re.match(
            r"(?i)^trattamento\s+per\s+(?:rigidit|infiammazione|disfunzione|irritazione)\b",
            t,
        ):
            return False
        if len(t) > 130:
            return False
        return True
    return False


def count_trattamento_template_spam(lines: Sequence[str]) -> int:
    return sum(1 for x in lines if is_trattamento_problematiche_template(str(x)))


def _distretto_da_trattamento_template(line: str) -> str:
    s = (line or "").strip()
    m = re.search(
        r"(?i)problematiche\s+(?:al|alla|alle|ai|agli|all['\u2019])\s+(.+?)\s*\.?\s*$",
        s,
    )
    if m:
        return m.group(1).strip(".,;").lower()
    m2 = re.search(r"(?i)^trattamento\s+per\s+(.+?)\s*\.?\s*$", s)
    if m2:
        return m2.group(1).strip(".,;").lower()[:80]
    return ""


def collapse_trattamento_problematiche_spam(lines: Sequence[str]) -> List[str]:
    """Collassa centinaia di «Trattamento per problematiche al X» in una sintesi."""
    kept: List[str] = []
    template_buf: List[str] = []
    seen_kept: set[str] = set()

    def _push(line: str) -> None:
        key = _norm_key(line)
        if not key or key in seen_kept:
            return
        seen_kept.add(key)
        kept.append(line)

    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        if is_trattamento_problematiche_template(line):
            template_buf.append(line)
            continue
        _push(line)

    if len(template_buf) >= 2:
        parts: List[str] = []
        seen_d: set[str] = set()
        for ln in template_buf:
            d = _distretto_da_trattamento_template(ln)
            if not d:
                continue
            k = _norm_key(d)
            if k in seen_d:
                continue
            seen_d.add(k)
            parts.append(d)
        if parts:
            if len(parts) <= 8:
                joined = ", ".join(parts)
            else:
                joined = ", ".join(parts[:8]) + f" e altri {len(parts) - 8} distretti"
            _push(
                "Percorsi conservativi/specialistici pregressi su più distretti "
                f"(sintesi: {joined})."
            )
        else:
            _push(
                "Percorsi conservativi/specialistici pregressi "
                "(sintesi: voci ripetute dal modello compresse)."
            )
    elif len(template_buf) == 1:
        _push(template_buf[0])

    return kept


def is_generic_mobility_benefit_line(text: str) -> bool:
    """Benefici mobilità ripetuti per distretto (spam evolutivo Step 1)."""
    return is_mobility_catalog_line(text)


def _is_delta_globale_seduta(text: str) -> bool:
    """Delta globale vs seduta precedente (mobilità/sonno/persistenza), non catalogo distretti."""
    t = re.sub(r"\s+", " ", str(text or "").strip()).lower()
    if len(t) < 20:
        return False
    if not re.search(
        r"(?i)\b("
        r"rispetto\s+(?:alla\s+)?seduta\s+precedente|"
        r"dopo\s+(?:la\s+)?(?:precedente\s+)?seduta|"
        r"seduta\s+precedente|"
        r"ma\s+persistono|"
        r"tuttavia\s+persist"
        r")\b",
        t,
    ):
        return False
    return bool(
        re.search(
            r"(?i)\b("
            r"miglior\w*|beneficio|sonno|mobilit|benessere|peggior\w*"
            r")\b",
            t,
        )
    )


def filter_evolution_lines(
    lines: Sequence[str],
    *,
    max_items: int = 12,
) -> List[str]:
    """
    Mantiene delta clinici (sonno, terapia, confronto seduta); collassa cataloghi mobilità
    solo se supererebbero il budget di righe.
    """
    kept: List[str] = []
    mob_buf: List[str] = []
    seen: set[str] = set()

    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", (s or "").lower())[:140]

    for raw in lines:
        line = str(raw or "").strip()
        if not line or is_catalog_synthesis_line(line):
            continue
        key = _norm(line)
        if key in seen:
            continue
        if is_generic_mobility_benefit_line(line):
            if _is_delta_globale_seduta(line):
                seen.add(key)
                kept.append(line)
                continue
            mob_buf.append(line)
            continue
        seen.add(key)
        kept.append(line)

    budget = max(0, max_items - len(kept))
    if mob_buf and budget > 0:
        if len(mob_buf) >= 2 and len(mob_buf) > budget:
            kept.append(
                "In seduta: miglioramenti di mobilità su più distretti "
                "(sintesi; dettaglio per articolazione non ripetuto)."
            )
        else:
            for line in mob_buf[:budget]:
                key = _norm(line)
                if key in seen:
                    continue
                seen.add(key)
                kept.append(line)

    return kept[:max_items]


def dedupe_lines(lines: Sequence[str], *, max_items: int = 24) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        key = _norm_key(line)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(line)
    return out[:max_items]


def count_mobility_catalog_spam(lines: Sequence[str]) -> int:
    return sum(1 for x in lines if is_mobility_catalog_line(str(x)))


def count_storia_catalog_spam(lines: Sequence[str]) -> int:
    """Cataloghi seduta + trattamento + beneficio esercizi (tutti i template spam)."""
    return sum(1 for x in lines if is_seduta_outcome_catalog_line(str(x)))


def count_beneficio_esercizio_spam(lines: Sequence[str]) -> int:
    return sum(1 for x in lines if is_beneficio_esercizio_catalog_line(str(x)))


def count_storia_near_duplicate_spam(lines: Sequence[str]) -> int:
    """Righe quasi identiche ripetute (loop LLM su beneficio/mobilità)."""
    seen: set[str] = set()
    dup = 0
    for raw in lines:
        k = _norm_key(str(raw))
        if not k:
            continue
        if k in seen:
            dup += 1
        else:
            seen.add(k)
    return dup


def collapse_storia_seduta_catalog_spam(lines: Sequence[str]) -> List[str]:
    """
    Separa iter reale (visite, RM) da cataloghi seduta e comprime questi ultimi.
    Usare quando storia_recente > ~15 righe o centinaia di template beneficio/trattamento.
    """
    iter_lines: List[str] = []
    beneficio_buf: List[str] = []
    mob_buf: List[str] = []
    tratt_buf: List[str] = []
    altri: List[str] = []
    seen_iter: set[str] = set()

    def _push_iter(line: str) -> None:
        key = _norm_key(line)
        if key in seen_iter:
            return
        seen_iter.add(key)
        iter_lines.append(line)

    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        if is_iter_anamnestico_line(line):
            _push_iter(line)
            continue
        if is_beneficio_esercizio_catalog_line(line):
            beneficio_buf.append(line)
            continue
        if is_trattamento_problematiche_template(line):
            tratt_buf.append(line)
            continue
        if is_valutazione_terapista_seduta_line(line):
            mob_buf.append(line)
            continue
        if is_mobility_catalog_line(line) or _RX_RIDUZIONE_RIGIDITA.match(line):
            mob_buf.append(line)
            continue
        if is_seduta_outcome_catalog_line(line):
            mob_buf.append(line)
            continue
        key = _norm_key(line)
        if key and key not in seen_iter:
            seen_iter.add(key)
            altri.append(line)

    out: List[str] = list(iter_lines)
    if len(beneficio_buf) >= 2:
        out.append(
            "Benefici riferiti da esercizi o trattamento in seduta su più distretti "
            "(dettaglio per articolazione omesso)."
        )
    elif len(beneficio_buf) == 1:
        out.append(beneficio_buf[0])
    if len(mob_buf) >= 2:
        out.append(_collapse_mobility_catalog(mob_buf))
    elif len(mob_buf) == 1:
        out.append(mob_buf[0])
    if len(tratt_buf) >= 2:
        out.extend(collapse_trattamento_problematiche_spam(tratt_buf))
    elif len(tratt_buf) == 1:
        out.append(tratt_buf[0])
    for ln in altri[:6]:
        if ln not in out:
            out.append(ln)
    return dedupe_lines(out, max_items=MAX_STORIA_ITEMS_AFTER_FILTER)


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())[:160]


def _distretto_da_catalogo(line: str) -> str:
    t = line.strip()
    m = re.search(
        r"(?i)mobilit[aà]\s+articolare\s+(?:del|della|dell['\u2019])\s+(.+?)\s*\.?\s*$",
        t,
    )
    if m:
        return m.group(1).strip(".,;").lower()
    m2 = re.search(
        r"(?i)esercizi\s+di\s+(?:mobilizzazione|stretching|torsione)\s+"
        r"(?:del|della|dell['\u2019])?\s*(.+?)\s*\.?\s*$",
        t,
    )
    if m2:
        return m2.group(1).strip(".,;").lower()
    m3 = re.search(
        r"(?i)mobilit[aà]\s+(?:del|della|dell['\u2019])\s+(.+?)\s*\.?\s*$",
        t,
    )
    if m3:
        return m3.group(1).strip(".,;").lower()
    return ""


def _collapse_mobility_catalog(lines: Sequence[str]) -> str:
    parts: List[str] = []
    seen: set[str] = set()
    for ln in lines:
        d = _distretto_da_catalogo(str(ln))
        if not d:
            continue
        key = _norm_key(d)
        if key in seen:
            continue
        seen.add(key)
        parts.append(d)
    if not parts:
        return (
            "Miglioramenti di mobilità riferiti su più distretti "
            "(sintesi: catalogo ripetuto dal modello compresso)."
        )
    if len(parts) <= 6:
        joined = ", ".join(parts)
    else:
        joined = ", ".join(parts[:6]) + f" e altri {len(parts) - 6} distretti"
    return f"Miglioramenti di mobilità articolare riferiti: {joined}."


def filter_storia_recente_antiloop(
    lines: Sequence[str],
    *,
    max_items: int = MAX_STORIA_ITEMS_AFTER_FILTER,
) -> Tuple[List[str], List[str], List[str], List[str]]:
    """
    Ritorna (storia_filtrata, righe_per_piano, righe_per_anamnesi_remota, righe_per_sintomi).
    """
    storia_out: List[str] = []
    piano_moves: List[str] = []
    anam_moves: List[str] = []
    sint_moves: List[str] = []
    catalog_buf: List[str] = []
    seen: set[str] = set()

    def _keep(line: str) -> None:
        key = _norm_key(line)
        if not key or key in seen:
            return
        seen.add(key)
        storia_out.append(line)

    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue

        if _RX_META_VUOTA.search(line):
            continue

        if is_piano_hint_line(line):
            piano_moves.append(line)
            continue

        if _RX_FUNZIONALE_CARICO.search(line) and not _RX_SINTOMO_IN_STORIA.match(line):
            continue

        if is_catalog_synthesis_line(line):
            continue

        if _RX_ANAM_REMOTA.search(line):
            anam_moves.append(line)
            continue

        try:
            from core.anamnesi_remota_eventi import is_evento_chirurgico_o_trauma

            if is_evento_chirurgico_o_trauma(line) and not re.search(
                r"(?i)\b(?:programmat|in\s+corso|attualmente|oggi|questa\s+seduta)\b",
                line,
            ):
                anam_moves.append(line)
                continue
        except Exception:
            pass

        if is_seduta_outcome_catalog_line(line):
            catalog_buf.append(line)
            continue

        try:
            from core.soap_fedele_colloquio import is_storia_ipotesi_terapista_line

            if is_storia_ipotesi_terapista_line(line):
                continue
        except Exception:
            pass

        if _RX_ANAM_DA_STORIA.search(line) and not re.search(
            r"(?i)\b(?:programmat|in\s+corso|attualmente|oggi|questa\s+seduta)\b",
            line,
        ):
            anam_moves.append(line)
            continue

        if _RX_SINTOMO_IN_STORIA.match(line) and not re.search(
            r"(?i)\b(?:rispetto|precedent|seduta|valutazione|recupero|fase\s+di)\b",
            line,
        ):
            # Non scartare: promuovi a sintomi (evita sintomi «striminziti»).
            sint_moves.append(line)
            continue

        try:
            from core.step1_soggettivo_split import is_riga_limitazione_funzionale_paziente

            if is_riga_limitazione_funzionale_paziente(line):
                sint_moves.append(line)
                continue
        except Exception:
            pass

        _keep(line)

    if len(catalog_buf) >= 2:
        collapsed = collapse_storia_seduta_catalog_spam(
            storia_out + catalog_buf
        )
        storia_out = collapsed[:max_items]
    elif len(catalog_buf) == 1:
        _keep(catalog_buf[0])

    return storia_out[:max_items], piano_moves, anam_moves, sint_moves


def strip_storia_ipotesi_terapista(
    lines: Sequence[str],
) -> Tuple[List[str], List[str]]:
    """Rimuove ipotesi/conclusioni del terapista dalla storia (→ piano/CMR)."""
    storia_out: List[str] = []
    piano_moves: List[str] = []
    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        try:
            from core.soap_fedele_colloquio import is_storia_ipotesi_terapista_line

            if is_storia_ipotesi_terapista_line(line):
                piano_moves.append(line)
                continue
        except Exception:
            pass
        storia_out.append(line)
    return storia_out, piano_moves


_RX_ITER_ASR_NOISE = re.compile(
    r"(?i)^("
    r"non\s+convincente\.?|"
    r"referto\s+non\s+disponibile|"
    r"risonanza\s+particolare\s*$|"
    r"beneficio\s+temporaneo\s+rachide\s+dorsale\s*$|"
    r"esito\s+non\s+disponibile"
    r")$"
)


def is_iter_asr_noise_line(line: str) -> bool:
    """Righe iter prive di valore clinico (ASR / commenti vaghi)."""
    t = (line or "").strip()
    if not t or len(t) < 6:
        return True
    if _RX_ITER_ASR_NOISE.match(t):
        return True
    if re.search(r"(?i)\bmugian[oa]\b", t):
        return True
    try:
        from core.anamnesi_master_core import _sembra_trascrizione_asr_o_dialogo

        if len(t) > 40 and _sembra_trascrizione_asr_o_dialogo(t):
            return True
    except Exception:
        pass
    return False


def _norm_iter_key(line: str) -> str:
    return re.sub(r"\s+", " ", (line or "").lower().strip())[:120]


def _exam_tokens(line: str) -> set[str]:
    low = re.sub(r"[^\w\sàèéìòù]", " ", (line or "").lower())
    keep = {"tac", "rx", "rmn", "rm", "ecg", "psa", "pcr"}
    return {t for t in low.split() if len(t) >= 4 or t in keep}


def dedupe_esami_contro_storia(
    esami: Sequence[str],
    storia: Sequence[str],
) -> List[str]:
    """Non ripetere in esami/referti ciò che è già nell'iter."""
    st_keys = {_norm_iter_key(x) for x in storia if str(x).strip()}
    st_tok = [_exam_tokens(x) for x in storia if str(x).strip()]
    out: List[str] = []
    seen: set[str] = set()
    for raw in esami:
        line = str(raw or "").strip()
        if not line:
            continue
        k = _norm_iter_key(line)
        if not k or k in seen:
            continue
        if k in st_keys:
            continue
        if any(k in sk or sk in k for sk in st_keys if len(sk) > 18):
            continue
        tok = _exam_tokens(line)
        if tok and any(tok & st and len(tok & st) >= 2 for st in st_tok if st):
            continue
        seen.add(k)
        out.append(line)
    return out


def polish_storia_recente_lines(
    lines: Sequence[str],
    *,
    max_items: int = MAX_STORIA_ITEMS_AFTER_FILTER,
) -> Tuple[List[str], List[str], List[str], List[str]]:
    """
    Filtro standard iter: ipotesi terapista, rumore ASR, anti-loop catalogo.
    Ritorna (storia, righe_piano, righe_anamnesi, righe_sintomi).
    """
    base, piano_ip = strip_storia_ipotesi_terapista(lines)
    cleaned: List[str] = []
    for raw in base:
        line = str(raw or "").strip()
        if not line or is_iter_asr_noise_line(line):
            continue
        cleaned.append(line)
    storia, piano_mv, anam_mv, sint_mv = filter_storia_recente_antiloop(
        cleaned, max_items=max_items
    )
    piano = list(piano_ip) + list(piano_mv)
    return storia, piano, anam_mv, sint_mv
