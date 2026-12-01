# -*- coding: utf-8 -*-
"""
Chiarimenti di lateralità anamnestica (S-LAT-02).

Quando un intervento/trauoma su distretto bilaterale (ginocchio, anca, …) compare
in anamnesi **senza** lateralità esplicita nel racconto del paziente, o con
lateralità **inferita** dal contesto di seduta (ROM/palpazione), il sistema:

1. segnala al terapista un chiarimento da confermare;
2. dopo conferma, aggiorna il **Core Anamnesi** del paziente;
3. propaga la formulazione corretta nelle **storie cliniche** SOAP già salvate.

I colloqui **successivi** ereditano il fatto confermato via repository / prompt.

S-LAT-03  **Ereditarietà lateralità**: una volta confermata (master / chiarimenti /
           seduta precedente), la lateralità si propaga a menzioni **dello stesso distretto**
           e, con catena arto, ai segmenti collegati **solo in fase di patch testuale**
           (``mappa_lateralita_confermata``), non per sopprimere nuovi chiarimenti su
           fatti anamnestici distinti (es. spalla ≠ frattura scafoide/polso).

S-LAT-04  **Nessuna scelta autonoma**: con chiarimento ``pending`` o lateralità assente/
           ambigua nel racconto paziente, il sistema **non** propaga né inventa dx/sx
           (né default SN sui nodi master).

S-LAT-05  **Segnalazione sistematica**: ogni distretto bilaterale citato **ovunque**
           in Step 1 (sintomi attuali/invariati, evoluzione, storia recente, anamnesi,
           reperti O, esami, piano, CMR) o in SOAP operatore (``descrizione_sintomi`` /
           ``storia_clinica``) **senza** lateralità confermata o dichiarata dal paziente
           genera un chiarimento ``pending`` distinto per distretto (nessuna fusione
           per arto: spalla confermata ≠ polso/scafoide senza lato).
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from core.sintomi_step1_fidelity import lateralita_markers

# Distretti per cui la lateralità è clinicamente rilevante in anamnesi chirurgica.
_DISTRETTI_BILATERALI = frozenset(
    {
        "ginocchio",
        "anca",
        "spalla",
        "gomito",
        "polso",
        "mano",
        "caviglia",
        "piede",
        "avampiede",
        "femore",
        "omero",
        "avambraccio",
        "gamba",
        "coscia",
        "cosce",
        "polpaccio",
        "stinco",
        "braccio",
        "nervo ulnare",
        "iaca",
        "scapola",
    }
)

_RX_NERVO_ULNARE_DISTRETTO = re.compile(
    r"(?i)\b(?:nerv\w+\s+)?uln(?:ar\w*|e)\b|canale\s+cubitale|"
    r"trasposizion\w*\s+(?:del\s+)?nerv\w+\s+uln"
)

# S-LAT-03: distretti dello stesso arto condividono lateralità confermata.
_ARTO_INFERIORE = frozenset(
    {"ginocchio", "gamba", "coscia", "cosce", "femore", "caviglia", "piede", "avampiede", "polpaccio", "stinco"}
)
_ARTO_SUPERIORE = frozenset(
    {"spalla", "omero", "gomito", "avambraccio", "polso", "mano", "braccio", "nervo ulnare"}
)

_RX_INTERVENTO = re.compile(
    r"(?i)\b("
    r"intervent[oi]|operat[oaie]|operazion[ei]|chirurgic|protesi|artroscop|"
    r"ricostruzion[ei]|meniscectom|trasposizion[ei]\s+(?:del\s+)?nervo"
    r")\b"
)
_RX_TRAUMA_ANAMNESI = re.compile(
    r"(?i)\b("
    r"frattur\w*|distacc\w*|luxaz\w*|subluss\w*|traum\w*|commozion\w*|"
    r"lesion\w*|rott\w*|scafoide|epifisi\w*"
    r")\b"
)
_RX_SEZIONE_O = re.compile(
    r"(?i)\b(?:OBIETTIVO|esame\s+obiettivo|palpazione|valutazione\s+funzionale|"
    r"ROM\b|in\s+seduta)\b"
)

_LATO_CANONICO = {
    "destra": "destra",
    "destro": "destra",
    "dx": "destra",
    "sn": "sinistra",
    "sinistra": "sinistra",
    "sinistro": "sinistra",
    "sx": "sinistra",
    "bilaterale": "bilaterale",
    "bilaterali": "bilaterale",
    "bilateralmente": "bilaterale",
    "ambedue": "bilaterale",
    "entrambi": "bilaterale",
    "entrambe": "bilaterale",
}

_STATI_CHIARIMENTO_CHIUSI = frozenset(
    {"confermato", "ignorato_validazione", "risolto_testo_clinico"}
)

_STATI_CHIARIMENTO_RISOLTO_OPERATORE = frozenset(
    {"risolto_testo_clinico", "ignorato_validazione"}
)

_LATERALITA_POSTPROCESS_FLAG = "_lateralita_postprocess_applied"


@dataclass
class _LateralitaCtx:
    """Cache condivisa per un singolo passaggio di post-process lateralità (S-LAT perf)."""

    step1_parsed: Dict[str, Any]
    transcript: str
    master: Optional[Dict[str, Any]]
    baseline_prev: Optional[Dict[str, Any]]
    transcript_paziente: str
    rileva: List[Dict[str, Any]]
    _pending_raw: Optional[set] = field(default=None, repr=False)
    _pending_espanso: Optional[set] = field(default=None, repr=False)
    _mappa_piena: Optional[Dict[str, str]] = field(default=None, repr=False)
    _mappa_solo: Optional[Dict[str, str]] = field(default=None, repr=False)
    _lat_paz: Dict[Any, Optional[str]] = field(default_factory=dict, repr=False)

    def pending_raw(self) -> set:
        if self._pending_raw is None:
            self._pending_raw = _pending_distretti_da_sorgenti(
                self.step1_parsed, self.rileva
            )
        return self._pending_raw

    def pending_espanso(self) -> set:
        if self._pending_espanso is None:
            self._pending_espanso = _espandi_pending_per_arto(self.pending_raw())
        return self._pending_espanso

    def invalidate_mutation(self) -> None:
        self._pending_raw = None
        self._pending_espanso = None
        self._mappa_piena = None
        self._mappa_solo = None
        self._lat_paz.clear()

    def refresh_rileva(self) -> None:
        self.rileva = rileva_chiarimenti_lateralita(
            self.step1_parsed,
            transcript=self.transcript,
            master=self.master,
        )
        self.invalidate_mutation()

    def lat_paziente(self, distretto: str, *, contesto: str = "auto") -> Optional[str]:
        dist = (distretto or "").lower()
        key = (dist, (contesto or "auto").strip().lower())
        if key not in self._lat_paz:
            self._lat_paz[key] = _lateralita_dichiarata_paziente_distretto(
                self.transcript,
                dist,
                step1_parsed=self.step1_parsed,
                transcript_paziente=self.transcript_paziente,
                contesto=key[1],
            )
        return self._lat_paz[key]


def build_lateralita_ctx(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> _LateralitaCtx:
    t_paz = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    rileva = rileva_chiarimenti_lateralita(
        step1_parsed, transcript=transcript, master=master
    )
    return _LateralitaCtx(
        step1_parsed=step1_parsed,
        transcript=transcript,
        master=master,
        baseline_prev=baseline_prev,
        transcript_paziente=t_paz,
        rileva=rileva,
    )


def _pending_distretti_da_sorgenti(
    step1_parsed: Optional[Dict[str, Any]],
    rileva: List[Dict[str, Any]],
) -> set:
    pending: set = set()
    if isinstance(step1_parsed, dict):
        for ch in step1_parsed.get("chiarimenti_lateralita") or []:
            if not isinstance(ch, dict):
                continue
            if str(ch.get("stato") or "").strip().lower() != "pending":
                continue
            d = str(ch.get("distretto") or "").strip().lower()
            if d:
                pending.add(d)
    for ch in rileva or []:
        if not isinstance(ch, dict):
            continue
        d = str(ch.get("distretto") or "").strip().lower()
        if not d or ch.get("lateralita_paziente"):
            continue
        pending.add(d)
    return pending


def _norm_lato(raw: str) -> Optional[str]:
    k = (raw or "").strip().lower()
    return _LATO_CANONICO.get(k)


def _distretto_in_frase(frase: str) -> Optional[str]:
    f = (frase or "").lower()
    if re.search(r"(?i)\bcosci\b", f):
        return "coscia"
    if re.search(r"(?i)\bscafoide\b", f):
        return "polso"
    for d in sorted(_DISTRETTI_BILATERALI, key=len, reverse=True):
        if d in f:
            return d
    if re.search(r"(?i)\b(?:lca|lcp|crociato|menisco|rotul)\b", f):
        return "ginocchio"
    if _RX_NERVO_ULNARE_DISTRETTO.search(f):
        return "nervo ulnare"
    # Alias funzionali (stesso mapping di ``_distretti_nella_riga``).
    if _RX_ARTO_INFERIORE_FUNZ.search(f):
        return "gamba"
    if _RX_ARTO_SUPERIORE_FUNZ.search(f):
        return "braccio"
    if _RX_SENSORY_ARTO_FUNZ.search(f) and not re.search(r"(?i)\bmano\b", f):
        if re.search(r"(?i)\b(?:arto\s+superiore|braccio|spalla)\b", f):
            return "braccio"
        if re.search(r"(?i)\bfianco\b", f):
            return "anca"
        return "gamba"
    if not _riga_esclusa_da_aggravamento_posturale(f):
        if _RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(f):
            if re.search(r"(?i)\b(?:spalla|braccio|arto\s+superiore)\b", f):
                return "braccio"
            if not re.search(r"(?i)\bmano\b", f):
                return "anca"
        if _rotazione_tronco_funzionale(f):
            return "anca"
    return None


_RX_ANCORA_ARTO_INF = re.compile(
    r"(?i)\b((?:arto|arti)\s+inferior[ei]|emisoma\s+inferiore)\b"
)
_RX_ANCORA_ARTO_SUP = re.compile(
    r"(?i)\b((?:arto|arti)\s+superior[ei]|emisoma\s+superiore)\b"
)


def _ancora_match_distretto(line: str, distretto: str) -> Optional[re.Match]:
    """Match testuale del distretto o del suo alias funzionale (arto inf./sup.)."""
    s = line or ""
    d = (distretto or "").strip().lower()
    if not d:
        return None
    if d in ("coscia", "cosce"):
        return re.search(r"(?i)\bcosci\w*\b", s)
    if d == "polso":
        m = re.search(rf"(?i)\b{re.escape(d)}\b", s)
        return m or re.search(r"(?i)\bscafoide\b", s)
    if d == "scafoide":
        return re.search(r"(?i)\bscafoide\b", s)
    if d == "radio":
        return re.search(r"(?i)\bradio\b", s)
    if d == "alluce":
        return re.search(r"(?i)\balluc\w*\b", s)
    if d in ("collo", "cervicale"):
        return re.search(r"(?i)\b(?:collo|cervical\w*)\b", s)
    if d == "gamba":
        m = re.search(rf"(?i)\b{re.escape(d)}\b", s)
        if m:
            return m
        m2 = _RX_ANCORA_ARTO_INF.search(s)
        if m2:
            return m2
        return _RX_ARTO_INFERIORE_FUNZ.search(s)
    if d == "braccio":
        m = re.search(rf"(?i)\b{re.escape(d)}\b", s)
        if m:
            return m
        m2 = _RX_ANCORA_ARTO_SUP.search(s)
        if m2:
            return m2
        return _RX_ARTO_SUPERIORE_FUNZ.search(s)
    if d == "anca":
        m = re.search(rf"(?i)\b{re.escape(d)}\b", s)
        if m:
            return m
        if not _riga_esclusa_da_aggravamento_posturale(s):
            m_post = _RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(s)
            if m_post:
                return m_post
            if _rotazione_tronco_funzionale(s):
                return _RX_AGGRAVAMENTO_ROTazione_FUNZ.search(s)
        return None
    if d == "ginocchio":
        # Preferisci «ginocchio operato» al solo label «Ginocchio: …»
        m_op = re.search(
            r"(?i)\bginocchio\b(?=\s+(?:operat\w*|intervent\w*|protes\w*))",
            s,
        )
        if m_op:
            return m_op
        matches = list(re.finditer(r"(?i)\bginocchio\b", s))
        if not matches:
            return None
        if len(matches) >= 2:
            for m in matches:
                after = s[m.end() : m.end() + 3]
                if after.lstrip().startswith(":"):
                    continue
                return m
            return matches[-1]
        return matches[0]
    return re.search(rf"(?i)\b{re.escape(d)}\b", s)


def _catena_arto(distretto: str) -> Optional[frozenset[str]]:
    d = (distretto or "").lower()
    if d in _ARTO_INFERIORE:
        return _ARTO_INFERIORE
    if d in _ARTO_SUPERIORE:
        return _ARTO_SUPERIORE
    return None


# Solo da questi distretti si propaga il lato agli altri dello stesso arto (S-LAT-03).
_ARTO_ANCORE_PROPAGAZIONE = frozenset({"ginocchio", "anca", "femore", "spalla", "omero"})


def _espandi_mappa_per_arto(
    mappa: Dict[str, str],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    transcript: str = "",
) -> Dict[str, str]:
    """
    Propaga un lato **confermato sull'ancora** (ginocchio/anca/spalla…) al resto dell'arto.

    S-LAT-03: solo se il paziente non ha dichiarato un lato **diverso** per il distretto
    collegato (es. ginocchio sinistro operato ≠ gamba destra per limitazione attuale).
    """
    out = dict(mappa)
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    for dist, lato in list(mappa.items()):
        if dist not in _ARTO_ANCORE_PROPAGAZIONE:
            continue
        catena = _catena_arto(dist)
        if not catena or not lato:
            continue
        lato_norm = _norm_lato(lato)
        for alt in catena:
            if alt in out:
                continue
            # Conferma su ancora anamnestica (ginocchio, anca, …): non ereditare su
            # segmenti sintomatici dell'arto (gamba, coscia, …) senza lato esplicito.
            if alt in _DISTRETTI_LAT_SINTOMO and dist in _ARTO_ANCORE_PROPAGAZIONE:
                if t.strip():
                    lat_alt = _lateralita_dichiarata_paziente_distretto(
                        t, alt, step1_parsed=step1_parsed
                    )
                    if lat_alt:
                        out[alt] = _norm_lato(lat_alt) or lat_alt
                continue
            if t.strip():
                lat_alt = _lateralita_dichiarata_paziente_distretto(
                    t, alt, step1_parsed=step1_parsed
                )
                if lat_alt:
                    lat_alt_n = _norm_lato(lat_alt)
                    if lat_alt_n and lat_alt_n != lato_norm:
                        continue
                    if lat_alt_n:
                        out[alt] = lat_alt_n
                        continue
            out[alt] = lato_norm or lato
    return out


_RX_FRAMMENTO_INTERVENTO = re.compile(
    r"(?i)^(?:prima\s+dell'?intervento|dopo\s+l'?intervento|post[\s-]?intervento)\b"
)
# Marker forti di inizio esame/teaching: tagliano la narrativa paziente.
# NON includere «iniziamo» nudo: in ASR compare a metà anamnesi
# («Iniziamo così, poi facciamo un RM…») e troncava caviglia/piede/APR.
_RX_TAGLIO_NARRATIVA_ESAME = re.compile(
    r"(?i)\b("
    r"devi\s+stendere|spingi\s+e|palpazion|senti\s+tirare|"
    r"mobilit[aà]\s+ottima|valutazione\s+funzionale|OBIETTIVO|esame\s+obiettivo|"
    r"mano\s+deve\s+stare|attaccata\s+alla\s+mia|distendere\s+il\s+ginocchio|"
    r"metti\s+(?:adesso\s+)?(?:la\s+)?mano\s+(?:sulla|sul|qui)|"
    r"solleva\s+(?:il\s+)?braccio|"
    r"resisti\s+(?:alla\s+)?(?:mia\s+)?pression|"
    r"iniziamo\s+(?:l['']?esame|la\s+valutazione|con\s+la\s+palpaz)"
    r")\b"
)
# Per-frase: comandi seduta (non usati per troncare l'intero grezzo).
_RX_TERAPISTA_IN_SEDUTA = re.compile(
    r"(?i)\b("
    r"devi\s+stendere|spingi\s+e|brava!?|palpazion|senti\s+tirare|"
    r"mobilit[aà]\s+ottima|valutazione\s+funzionale|OBIETTIVO|esame\s+obiettivo|"
    r"mano\s+deve\s+stare|attaccata\s+alla\s+mia|distendere\s+il\s+ginocchio|"
    r"metti\s+(?:adesso\s+)?(?:la\s+)?mano|"
    r"mano\s+sulla\s+spalla|"
    r"solleva\s+(?:il\s+)?braccio|"
    r"resisti\s+(?:alla\s+)?(?:mia\s+)?pression|"
    r"iniziamo\s+(?:l['']?esame|la\s+valutazione|con\s+la\s+palpaz)"
    r")\b"
)
_RX_ESERCIZIO_SEDUTA = re.compile(
    r"(?i)\b("
    r"squat\s+profond|stare\s+in\s+ginocchio|sempre\s+la\s+gamba|"
    # Solo comandi/esercizio in seduta — NON «ginocchio destro» generico (sintomo paziente).
    r"(?:devi|spingi|distendi|stendere|brav[ao]!?).{0,50}"
    r"(?:ginocchio|gamba|iaca)\s+(?:destro|destr[ao]|sinistr\w*)|"
    r"(?:ginocchio|gamba|iaca)\s+(?:destro|destr[ao]|sinistr\w*).{0,40}"
    r"(?:spingi|distendi|stendere|devi|brav[ao])|"
    # Palpazione / trigger in seduta (es. «Trigger ginocchio destro»)
    r"trigger\s+(?:al\s+|sul\s+)?(?:ginocchio|gamba|anca|iaca)\s+"
    r"(?:destro|destr[ao]|sinistr\w*)|"
    r"(?:ginocchio|gamba|anca|iaca)\s+(?:destro|destr[ao]|sinistr\w*).{0,30}trigger"
    r")\b"
)
_RX_RIGA_STEP1_CLINICO = re.compile(
    r"(?i)^(?:-\s*)?(?:intervento\s+chirurgic|anamnesi\s+patologica|"
    r"frattura\s+legament|fisioterapia\s+post[\s-]?intervento)\b"
)
_DISTRETTI_LAT_ANAMNESI = frozenset(
    {
        "ginocchio",
        "anca",
        "spalla",
        "femore",
        "omero",
        "gomito",
        "polso",
        "mano",
        "braccio",
        "nervo ulnare",
        "iaca",
        "scapola",
    }
)
_DISTRETTI_LAT_SINTOMO = frozenset(
    {
        "gamba",
        "coscia",
        "cosce",
        "polpaccio",
        "stinco",
        "caviglia",
        "piede",
        "avampiede",
        "avambraccio",
    }
)

# Frasi funzionali/collettive senza distretto nominato → ancora bilaterale da chiarire.
# (non matchare «limitazione funzionale» generica cervicale/capo → falso gamba)
_RX_ARTO_INFERIORE_FUNZ = re.compile(
    r"(?i)\b("
    r"arto\s+inferiore|arti\s+inferiori|"
    r"emisoma\s+inferiore|"
    r"limitazione\s+funzionale.{0,50}(?:arto\s+inferiore|gamba|ginocchio|cosci)|"
    r"accavall\w*|calzin\w*|indossare\s+(?:i\s+)?calz|"
    r"mettere\s+(?:i\s+)?calzin|"
    r"sollev\w*\s+(?:la\s+)?gamba"
    r")\b"
)
_RX_ARTO_SUPERIORE_FUNZ = re.compile(
    r"(?i)\b("
    r"arto\s+superiore|arti\s+superiori|"
    r"emisoma\s+superiore|"
    r"limitazione\s+funzionale.{0,50}(?:arto\s+superiore|braccio|spalla)|"
    r"alzare\s+(?:il\s+)?braccio|sollevare\s+(?:il\s+)?braccio"
    r")\b"
)
# Postura/rotazione senza lemma anatomico (corpus: dormire sul fianco, girarsi nel letto).
# Esclusi capo/collo/testa e rotazione anche (tipico O).
_RX_ESCLUSIONE_CAPO_COLLO = re.compile(
    r"(?i)\b(?:capo|collo|cervical\w*|testa)\b"
)
_RX_AGGRAVAMENTO_POSTURALE_FUNZ = re.compile(
    r"(?i)\b("
    r"(?:dorm\w*|dormendo|a\s+letto).{0,45}(?:fianco|lato\b)|"
    r"(?:fianco|lato\b).{0,45}(?:dorm\w*|a\s+letto)|"
    r"su\s+(?:un\s+)?(?:fianco|lato)\b|"
    r"gir\w*\s+(?:nel\s+)?letto|"
    r"(?:difficolt[aà]|impossibil\w*)\s+(?:a\s+)?gir\w*"
    r")\b"
)
_RX_AGGRAVAMENTO_ROTazione_FUNZ = re.compile(
    r"(?i)\b(?:se\s+)?(?:mi\s+)?gir\w*.{0,40}(?:fa\s+mal|dol|fastid|peggior|blocc|limit)\w*"
)
# Sensoriale generico legato ad arto/fianco (mano ha percorso parestesia dedicato).
_RX_SENSORY_ARTO_FUNZ = re.compile(
    r"(?i)(?:"
    r"(?:addorment|formicol|intorpid|parestes|sensibil)\w*.{0,50}(?:fianco|arto\s+inferiore|arto\s+superiore)|"
    r"(?:fianco|arto\s+inferiore|arto\s+superiore).{0,50}(?:addorment|formicol|intorpid|parestes|sensibil)\w*"
    r")"
)
_RX_IACA = re.compile(r"(?i)\b(?:iaca|sacro[\s-]?iliac\w*|si\s+joint)\b")
_RX_SCAPOLA = re.compile(r"(?i)\bscapol\w*\b")


def _riga_esclusa_da_aggravamento_posturale(line: str) -> bool:
    """Capo/collo/testa: non mappare postura/rotazione a anca/gamba."""
    return bool(_RX_ESCLUSIONE_CAPO_COLLO.search(line or ""))


def _rotazione_tronco_funzionale(line: str) -> bool:
    """Rotazione/aggravamento tronco senza anca/anche espliciti (evita ROM O)."""
    s = str(line or "")
    if _riga_esclusa_da_aggravamento_posturale(s):
        return False
    if not _RX_AGGRAVAMENTO_ROTazione_FUNZ.search(s):
        return False
    return not re.search(r"(?i)\b(?:anche|anca)\b", s)


def _aggiungi_distretti_funzionali(found: List[str], low: str) -> None:
    """Integra ancore funzionali se la riga non ne ha già sullo stesso arto."""
    has_arto_inf = any(d in _ARTO_INFERIORE for d in found)
    has_arto_sup = any(d in _ARTO_SUPERIORE for d in found)

    if _RX_ARTO_INFERIORE_FUNZ.search(low) and not has_arto_inf and "gamba" not in found:
        found.append("gamba")
    if _RX_ARTO_SUPERIORE_FUNZ.search(low) and not has_arto_sup and "braccio" not in found:
        found.append("braccio")

    if _RX_SENSORY_ARTO_FUNZ.search(low) and not re.search(r"(?i)\bmano\b", low):
        if re.search(r"(?i)\b(?:arto\s+superiore|braccio|spalla)\b", low):
            if "braccio" not in found and not has_arto_sup:
                found.append("braccio")
        elif re.search(r"(?i)\bfianco\b", low):
            if "anca" not in found:
                found.append("anca")
        elif "gamba" not in found and not has_arto_inf:
            found.append("gamba")

    if not _riga_esclusa_da_aggravamento_posturale(low):
        posturale = bool(_RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(low))
        rotazione = _rotazione_tronco_funzionale(low)
        if posturale or rotazione:
            if re.search(r"(?i)\b(?:spalla|braccio|arto\s+superiore)\b", low):
                if "braccio" not in found and not has_arto_sup:
                    found.append("braccio")
            elif "anca" not in found and not re.search(r"(?i)\bmano\b", low):
                found.append("anca")


def _linea_intervento_sostanziale(line: str) -> bool:
    if _RX_FRAMMENTO_INTERVENTO.search(line or ""):
        return False
    if len((line or "").strip()) < 28:
        return False
    return True


def _riga_evento_anamnesi_laterabile(line: str) -> bool:
    """Intervento chirurgico o trauma anamnestico (frattura/lesione/scafoide…)."""
    s = str(line or "")
    return bool(_RX_INTERVENTO.search(s) or _RX_TRAUMA_ANAMNESI.search(s))


def _riga_anamnesi_stabile_senza_segnale_incerto(line: str) -> bool:
    """
    Evento APR/intervento remoto ereditato: non aggiungere né mantenere ``(lato?)``.
    Esclude sintomi attuali (es. coscia nuova) che non sono eventi anamnestici.
    """
    s = str(line or "").strip()
    if not s or not _riga_evento_anamnesi_laterabile(s):
        return False
    if re.search(
        r"(?i)\b(?:circa|anni\s+fa|anno\s+fa|mesi\s+fa|settimane\s+fa|"
        r"pregress[oa]|remot[oa]|successivamente\s+risolt|dal\s+20\d{2})\b",
        s,
    ):
        return True
    if re.search(
        r"(?i)\b(?:anamnesi\s+patologica|comorbidit|tiroidectom|euthyrox)\b",
        s,
    ):
        return True
    if re.search(
        r"(?i)(?:^|:\s*)(?:intervento\s+chirurgic|intervento\s+al|"
        r"frattura|lesione|distacco|trauma|operat\w*\s+al)\b",
        s,
    ):
        return True
    return False


def _linea_evento_ok_per_conferma(line: str) -> bool:
    """Soglia più bassa per trauma breve (es. «Frattura polso a 16 anni»)."""
    if _RX_FRAMMENTO_INTERVENTO.search(line or ""):
        return False
    s = str(line or "").strip()
    if not s:
        return False
    if _RX_TRAUMA_ANAMNESI.search(s) and not _RX_INTERVENTO.search(s):
        return len(s) >= 16
    return _linea_intervento_sostanziale(s)


def _testo_canonico_adatto_inserimento_anamnesi(testo: str, distretto: str) -> bool:
    """Evita di inserire sintomi/motivo di consulto o blocchi CMR in APR."""
    t = str(testo or "").strip()
    dist = (distretto or "").strip().lower()
    if not t or not dist or not _riga_contiene_distretto(t, dist):
        return False
    if len(t) > 220:
        return False
    if re.search(
        r"(?i)\b(?:come\s+motivo\s+di\s+consulto|motivo\s+di\s+consulto|"
        r"riferisce\s+lombalg|limitazione\s+funzionale|"
        r"accavall|calzin|fastidio|dolorabilit)\b",
        t,
    ) and not (_RX_INTERVENTO.search(t) or _RX_TRAUMA_ANAMNESI.search(t)):
        return False
    if not _riga_evento_anamnesi_laterabile(t):
        return False
    return _linea_evento_ok_per_conferma(t) or len(t) <= 160


def _estrai_narrativa_paziente(transcript: str) -> str:
    """Porzione anamnestica del colloquio (prima dell'obiettivo / esercizi in seduta)."""
    t = resolve_transcript_lateralita_paziente(None, transcript=transcript)
    if not t.strip():
        return ""
    # Solo taglio su marker d'esame forti — non su «Iniziamo così» conversazionale.
    m = _RX_TAGLIO_NARRATIVA_ESAME.search(t)
    if m:
        t = t[: m.start()]
    m2 = _RX_SEZIONE_O.search(t)
    if m2:
        t = t[: m2.start()]
    return t.strip()


def _frasi_narrativa(narr: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(narr or "")) if s.strip()]


def lateralita_esplicita_paziente_per_distretto(
    transcript: str,
    distretto: str,
    *,
    window: int = 120,
) -> Optional[str]:
    """
    Lateralità dichiarata dal paziente vicino al distretto nella narrativa anamnestica.
    Ritorna ``destra`` | ``sinistra`` | ``None``.

    La lateralità deve comparire **nella stessa frase** del distretto e di un marker
    chirurgico/anamnestico (evita falsi positivi tipo «compenso sulla destra» lontano
    da «intervento al ginocchio»).
    """
    if not distretto:
        return None
    narr = _estrai_narrativa_paziente(transcript)
    if not narr:
        return None
    dist = distretto.lower()
    _RX_ANAMNESI_CHIR = re.compile(
        r"(?i)\b(?:operat\w*|intervent\w*|protes\w*|artroscop\w*|ricostruzion\w*|"
        r"meniscectom\w*|rott\w*|legament\w*|menisc\w*|cadut\w*|traum\w*|frattur\w*|"
        r"distorsion\w*|sfilacciat\w*|girata|ingessat\w*|malleol\w*)\b"
    )
    for frase in _frasi_narrativa(narr):
        if _frase_esercizio_o_terapista(frase):
            continue
        if dist not in frase.lower():
            continue
        if not _RX_ANAMNESI_CHIR.search(frase):
            continue
        # Lato più vicino al distretto (non tutta la frase: evita «piede destro,
        # quello sinistro lombalgia» → None).
        sides = _lati_lemma_in_finestra_grezzo(
            frase, (rf"\b{re.escape(dist)}\b",), window=min(48, window)
        )
        if len(sides) == 1:
            return next(iter(sides))
        lat = _lat_univoca_da_markers(lateralita_markers(frase))
        if lat:
            return lat
    # Fallback: finestra stretta attorno al distretto (legacy / frasi lunghe senza punto).
    for m in re.finditer(re.escape(dist), narr, re.I):
        tight = narr[max(0, m.start() - 40) : min(len(narr), m.end() + 40)]
        wide = narr[max(0, m.start() - window) : min(len(narr), m.end() + window)]
        if _frase_esercizio_o_terapista(tight):
            continue
        if not _RX_ANAMNESI_CHIR.search(wide):
            continue
        # Non trattare «compensare sulla destra» come lato esplicito del distretto:
        # è il controlaterale → lo gestisce lateralita_da_compenso_controlaterale.
        if _RX_COMPENSO_LATO.search(tight) or _RX_COMPENSO_LATO.search(wide):
            continue
        lat = _lat_univoca_da_markers(lateralita_markers(tight))
        if lat:
            return lat
    # Compenso controlaterale: «operata al ginocchio… compensare sulla destra» → sinistra.
    return lateralita_da_compenso_controlaterale(narr, dist)


_RX_COMPENSO_LATO = re.compile(
    r"(?i)\bcompens\w*.{0,60}?\b(?:sulla|sul|alla|al|verso\s+la|sulla\s+gamba|la\s+gamba)?\s*"
    r"(?P<lato>destr\w*|sinistr\w*|\bdx\b|\bsx\b)\b"
)
_RX_DISTRETTO_CHIR_O_SINTOMO = re.compile(
    r"(?i)\b(?:operat\w*|intervent\w*|protes\w*|ricostruzion\w*|legament\w*|menisc\w*|"
    r"dolorin\w*|fastid\w*|dolor\w*)\b"
)


def lateralita_da_compenso_controlaterale(
    transcript: str,
    distretto: str,
    *,
    window: int = 320,
) -> Optional[str]:
    """
    Inferisce il lato del distretto come **opposto** al lato di compenso dichiarato.

    Regola generale (tutti i colloqui): se il paziente non dice dx/sx sull'intervento
    ma dichiara di compensare sul controlaterale vicino allo stesso distretto,
    il lato del problema/intervento è quello opposto al compenso.
    Es. ginocchio operato + «compensare sulla destra» → ``sinistra``.
    """
    if not distretto or not (transcript or "").strip():
        return None
    narr = str(transcript)
    dist = distretto.lower()
    _RX_LATO_SU_DIST = re.compile(
        rf"(?i)\b{re.escape(dist)}\s+(?:destr\w*|sinistr\w*|dx|sx)\b|"
        rf"(?:destr\w*|sinistr\w*|dx|sx)\s+{re.escape(dist)}\b"
    )
    _RX_COMANDO_SEDUTA = re.compile(
        r"(?i)\b(?:trigger|devi|stendere|spingi|distendi|obiettivo\s*:|sempre\s+la\s+gamba)\b"
    )

    # Lato già dichiarato sul distretto in contesto anamnestico/chirurgico → non inferire
    for m in re.finditer(rf"(?i)\b{re.escape(dist)}\b", narr):
        around = narr[max(0, m.start() - 60) : min(len(narr), m.end() + 60)]
        if _RX_COMANDO_SEDUTA.search(around):
            continue
        if _RX_COMPENSO_LATO.search(around):
            continue
        if _RX_LATO_SU_DIST.search(around) and _RX_DISTRETTO_CHIR_O_SINTOMO.search(around):
            return None

    for m in re.finditer(rf"(?i)\b{re.escape(dist)}\b", narr):
        start = max(0, m.start() - window)
        end = min(len(narr), m.end() + window)
        chunk = narr[start:end]
        if not _RX_DISTRETTO_CHIR_O_SINTOMO.search(chunk):
            continue
        cm = _RX_COMPENSO_LATO.search(chunk)
        if not cm:
            continue
        lato_comp = _lat_da_markers({cm.group("lato").lower()})
        if not lato_comp or lato_comp == "bilaterale":
            continue
        if lato_comp.startswith("destr") or lato_comp == "destra":
            return "sinistra"
        if lato_comp.startswith("sinistr") or lato_comp == "sinistra":
            return "destra"
    return None

def _lat_da_markers(markers: set[str]) -> Optional[str]:
    if not markers:
        return None
    low = " ".join(markers)
    if "bilater" in low:
        return "bilaterale"
    if any(x in low for x in ("sinistr", "sx", "sn")):
        return "sinistra"
    if any(x in low for x in ("destr", "dx")):
        return "destra"
    return None


def _lat_univoca_da_markers(markers: set[str]) -> Optional[str]:
    """Come ``_lat_da_markers`` ma ``None`` se dx e sx compaiono insieme (ambiguo)."""
    if not markers:
        return None
    low = " ".join(markers)
    has_sin = any(x in low for x in ("sinistr", "sx", "sn"))
    has_des = any(x in low for x in ("destr", "dx"))
    if "bilater" in low:
        return "bilaterale"
    if has_sin and has_des:
        return None
    if has_sin:
        return "sinistra"
    if has_des:
        return "destra"
    return None


def _frase_esercizio_o_terapista(frase: str) -> bool:
    return bool(_RX_ESERCIZIO_SEDUTA.search(frase or "") or _RX_TERAPISTA_IN_SEDUTA.search(frase or ""))


def resolve_transcript_lateralita_paziente(
    step1_parsed: Optional[Dict[str, Any]] = None,
    transcript: str = "",
) -> str:
    """
    Testo da usare per lateralità paziente: preferisce il **grezzo** ASR.

    La bozza organizzata (template ANAMNESI-O) può contenere lateralità inferite
    dal modello e non va usata come voce paziente.
    """
    if isinstance(step1_parsed, dict):
        for key in ("_testo_colloquio_grezzo", "testo_colloquio_grezzo"):
            g = str(step1_parsed.get(key) or "").strip()
            if g:
                return g
    t = (transcript or "").strip()
    if not t:
        return ""
    try:
        from core.colloquio_trascrizione_clinica import (
            sembra_trascrizione_clinica_organizzata,
            split_sezioni_trascrizione,
        )

        if sembra_trascrizione_clinica_organizzata(t):
            if isinstance(step1_parsed, dict):
                g = str(
                    step1_parsed.get("_testo_colloquio_grezzo")
                    or step1_parsed.get("testo_colloquio_grezzo")
                    or ""
                ).strip()
                if g:
                    return g
            sec = split_sezioni_trascrizione(t)
            body = (sec.get("ANAMNESI") or "").strip()
            if body:
                lines = []
                for ln in body.splitlines():
                    s = ln.strip()
                    if not s or _RX_RIGA_STEP1_CLINICO.match(s):
                        continue
                    if re.match(r"(?i)^(?:anamnesi|comorbidit|sintomi\s+riferiti)\s*:", s):
                        continue
                    if s.startswith("- "):
                        s = s[2:].strip()
                    if re.search(r"(?i)\briferisce\b", s):
                        lines.append(s)
                if lines:
                    return " ".join(lines)
            return ""
    except Exception:
        pass
    return t


def _lateralita_dichiarata_paziente_distretto(
    transcript: str,
    distretto: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    transcript_paziente: Optional[str] = None,
    contesto: str = "auto",
) -> Optional[str]:
    """
    Lateralità paziente per distretto.

    ``contesto``:
      - ``anamnesi``: solo dichiarazione con marker chirurgico/trauma (mai inventare
        il lato dell'intervento dal sintomo/ADL su altro segmento);
      - ``sintomo``: voce sintomo/ADL sul distretto;
      - ``sintomo_o_anam``: sintomo, oppure chir. esplicito (per sintomi residui);
      - ``auto``: anamnesi-distretti → chir.; sintomo-distretti → sintomo.
    """
    t = (transcript_paziente or "").strip()
    if not t:
        t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    if not t.strip() or not distretto:
        return None
    dist = distretto.lower()
    lat_anam = lateralita_esplicita_paziente_per_distretto(t, dist)
    lat_sint = lateralita_esplicita_paziente_sintomo_per_distretto(t, dist)
    # Contesto stesso-arto (tendini/mano operata → spalla; parestesia → mano):
    # conta come dichiarazione clinica anche se lemma+lato non sono adiacenti.
    lat_ctx = lateralita_clinica_da_contesto_arto_grezzo(t, dist)
    if lat_ctx:
        if dist == "spalla":
            if not lat_anam:
                lat_anam = lat_ctx
            if not lat_sint:
                lat_sint = lat_ctx
        elif dist == "mano":
            # Preferisci cue di parestesia rispetto a «Mano destra» di positioning terapia.
            lat_sint = lat_ctx
    ctx = (contesto or "auto").strip().lower()
    if ctx == "anamnesi":
        return lat_anam
    if ctx == "sintomo":
        return lat_sint
    if ctx == "sintomo_o_anam":
        if lat_anam and lat_sint and _norm_lato(lat_anam) != _norm_lato(lat_sint):
            return None
        return lat_sint or lat_anam
    if dist in _DISTRETTI_LAT_ANAMNESI:
        # Mano: chirurgia (es. operata dx) e parestesia (es. addorment sx) possono
        # coesistere con lati diversi — non unificare; lascia alla riga/depura.
        if dist == "mano":
            if (
                lat_sint
                and lat_anam
                and _norm_lato(lat_anam) != _norm_lato(lat_sint)
            ):
                return None
            return lat_sint or lat_anam
        # Non usare il lato sintomo/ADL per «risolvere» un intervento senza lato
        # quando il chiamante chiede esplicitamente contesto anamnesi (vedi
        # ``_lateralita_paziente_per_riga``). In auto: se manca il lato chirurgico,
        # il lato HPI/sintomo resta valido (es. «dolore alla spalla destra»).
        return lat_anam or lat_sint
    if dist in _DISTRETTI_LAT_SINTOMO:
        return lat_sint
    if lat_anam == "bilaterale" or lat_sint == "bilaterale":
        return "bilaterale"
    if lat_anam and lat_sint and _norm_lato(lat_anam) != _norm_lato(lat_sint):
        return None
    return lat_anam or lat_sint


def _lateralita_paziente_per_riga(
    transcript: str,
    distretto: str,
    line: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Lato paziente coerente col tipo di riga (intervento vs sintomo)."""
    is_intervento = bool(
        _RX_INTERVENTO.search(line or "") or _RX_TRAUMA_ANAMNESI.search(line or "")
    )
    return _lateralita_dichiarata_paziente_distretto(
        transcript,
        distretto,
        step1_parsed=step1_parsed,
        contesto="anamnesi" if is_intervento else "sintomo",
    )


def _lateralita_step1_in_riga(line: str, distretto: str) -> Optional[str]:
    """Lateralità presente in Step 1 vicino al distretto (evita falsi positivi su righe multi-distretto)."""
    if not _riga_contiene_distretto(line, distretto):
        return None
    m = _ancora_match_distretto(line, distretto)
    if not m:
        return None
    tight = line[max(0, m.start() - 36) : min(len(line), m.end() + 36)]
    return _lat_da_markers(lateralita_markers(tight))


def _lateralita_attestata_step1_distretto(
    step1_parsed: Optional[Dict[str, Any]],
    distretto: str,
) -> Optional[str]:
    """Lateralità già presente nell'inventario Step 1 per il distretto."""
    if not isinstance(step1_parsed, dict) or not distretto:
        return None
    dist = distretto.lower()
    found: Optional[str] = None
    for line, _src in _righe_estratto_per_lateralita(step1_parsed):
        if not _riga_contiene_distretto(line, dist):
            continue
        lat = _lateralita_step1_in_riga(line, dist)
        if not lat:
            continue
        if found and _norm_lato(found) != _norm_lato(lat):
            return None
        found = lat
    return found


def _lateralita_step1_confermata_grezzo(
    step1_parsed: Optional[Dict[str, Any]],
    distretto: str,
    *,
    transcript: str = "",
) -> Optional[str]:
    """
    Step1 + grezzo concordi (S-LAT-04): preferisci lato condiviso; se grezzo
    attesta un lato sintomo, usalo per risolvere ``(lato?)``.
    """
    lat_step1 = _lateralita_attestata_step1_distretto(step1_parsed, distretto)
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    lat_grezzo = _lateralita_dichiarata_paziente_distretto(
        t,
        distretto,
        step1_parsed=step1_parsed,
        transcript_paziente=t,
        contesto="sintomo",
    )
    if lat_step1 and lat_grezzo and _norm_lato(lat_grezzo) == _norm_lato(lat_step1):
        return lat_step1
    if lat_grezzo:
        return lat_grezzo
    return lat_step1


def _righe_anamnesi_remota(step1_parsed: Dict[str, Any]) -> List[str]:
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return []
    raw = estr.get("anamnesi_patologica_remota") or []
    return [str(x).strip() for x in raw if str(x).strip()]


# S-LAT-05: tutte le sorgenti Step 1 / SOAP con possibile anatomia bilaterale.
_ESTRATTO_ARRAY_LAT_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "storia_recente_problema_attuale",
    "evoluzione_rispetto_seduta_precedente",
    "anamnesi_patologica_remota",
    "reperti_obiettivi_terapista",
    "esami_referti_citati",
    "piano_esplicito",
)

_CMR_LAT_ARRAY_FIELDS = (
    "timeline_clinica",
    "fattori_contribuenti",
    "ipotesi_o_filoni_da_verificare",
    "incertezze_e_dati_da_verificare",
)

_SOAP_STEP1_PROSA_LAT = (
    ("_soap_sintomi_riferiti", "soap.sintomi_riferiti"),
    ("_soap_storia_clinica", "soap.storia_clinica"),
)

# Usato anche da depura inferenze e propaga lateralità su estratto.
_ESTRATTO_LAT_KEYS = _ESTRATTO_ARRAY_LAT_KEYS


def _spezza_prosa_soap_in_righe(blob: str) -> List[str]:
    text = str(blob or "").strip()
    if not text:
        return []
    try:
        from core.step1_evolutivo import _parse_soap_descrizione_sintomi

        parsed = _parse_soap_descrizione_sintomi(text)
        if parsed:
            return parsed
    except Exception:
        pass
    return [text]


def _righe_estratto_per_lateralita(step1_parsed: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Righe Step 1 / SOAP da analizzare per chiarimenti lateralità (S-LAT-05)."""
    if not isinstance(step1_parsed, dict):
        return []
    out: List[Tuple[str, str]] = []
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        for key in _ESTRATTO_ARRAY_LAT_KEYS:
            for raw in estr.get(key) or []:
                line = str(raw or "").strip()
                if line:
                    out.append((line, key))
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        rep = str(cmr.get("rappresentazione_del_problema") or "").strip()
        if rep:
            out.append((rep, "clinical_medical_reasoning.rappresentazione_del_problema"))
        for field in _CMR_LAT_ARRAY_FIELDS:
            for raw in cmr.get(field) or []:
                line = str(raw or "").strip()
                if line:
                    out.append((line, f"clinical_medical_reasoning.{field}"))
    for field_key, source_key in _SOAP_STEP1_PROSA_LAT:
        blob = str(step1_parsed.get(field_key) or "").strip()
        for line in _spezza_prosa_soap_in_righe(blob):
            if line.strip():
                out.append((line.strip(), source_key))
    return out


def _lateralita_paziente_dichiarata(
    transcript: str,
    distretto: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Lateralità esplicita del paziente (anamnesi chirurgica o sintomo), esclusa sezione O."""
    return _lateralita_dichiarata_paziente_distretto(
        transcript, distretto, step1_parsed=step1_parsed
    )


def _linea_ammissibile_per_chiarimento(line: str, source_key: str) -> bool:
    if _RX_FRAMMENTO_INTERVENTO.search(line or ""):
        return False
    s = (line or "").strip()
    if not s:
        return False
    # Dump dialogo/ASR: mai testo di conferma lateralità (evita anca←intervento ginocchio).
    try:
        from core.step1_subjective_smistamento import is_riga_dump_dialogo_sintomi

        if is_riga_dump_dialogo_sintomi(s):
            return False
    except Exception:
        if len(s) > 340 or re.search(r"(?i)\[(?:paziente|terapista)", s):
            return False
    if source_key == "anamnesi_patologica_remota":
        if _RX_INTERVENTO.search(s):
            return _linea_intervento_sostanziale(s)
        return len(s) >= 18
    # Sintomi: soglia più bassa se cita già un distretto bilaterale (es. «Dolore ginocchio»).
    if len(s) >= 12:
        return True
    if len(s) >= 8 and _distretto_in_frase(s) in _DISTRETTI_BILATERALI:
        return True
    return False


def _miglior_testo_chiarimento_per_distretto(line: str, distretto: str) -> str:
    """Preferisci clausola locale sul distretto, non l'intero dump multi-frase."""
    s = str(line or "").strip()
    if not s:
        return ""
    dist = (distretto or "").strip().lower()
    clauses = _clausole_testo_clinico(s) if len(s) > 100 else [s]
    if len(clauses) <= 1:
        clauses = [c.strip() for c in re.split(r"(?<=[.!?])\s+|\s*;\s+", s) if c.strip()] or [s]
    cands = [
        c
        for c in clauses
        if _riga_contiene_distretto(c, dist) or dist in _distretti_nella_riga(c)
    ]
    if not cands:
        cands = [s]
    best = min(
        cands,
        key=lambda c: (
            0 if (_RX_INTERVENTO.search(c) or _RX_TRAUMA_ANAMNESI.search(c)) else 1,
            0 if len(c) <= 180 else 1,
            len(c),
        ),
    )
    return best[:500]


def _score_candidato_lateralita(
    line: str,
    *,
    is_intervento: bool,
    source_key: str = "",
) -> int:
    """Punteggio: preferisci anamnesi/intervento e clausole corte rispetto a dump lunghi."""
    s = str(line or "").strip()
    score = min(len(s), 160)
    if is_intervento:
        score += 200
    if source_key == "anamnesi_patologica_remota":
        score += 80
    if len(s) > 220:
        score -= 120
    return score


_ARTO_PRIORITA_ANCORA: Dict[str, int] = {
    "ginocchio": 90,
    "anca": 88,
    "femore": 86,
    "coscia": 84,
    "cosce": 84,
    "gamba": 82,
    "polpaccio": 80,
    "stinco": 78,
    "caviglia": 76,
    "piede": 74,
    "avampiede": 72,
    "spalla": 90,
    "omero": 88,
    "braccio": 86,
    "gomito": 84,
    "avambraccio": 82,
    "polso": 80,
    "mano": 78,
    "nervo ulnare": 83,
}


def _ancora_distretto_arto(distretti: List[str]) -> str:
    return max(distretti, key=lambda d: _ARTO_PRIORITA_ANCORA.get(d, len(d)))


def _distretti_chiarimento_risolto_operatore(
    step1_parsed: Optional[Dict[str, Any]],
) -> set[str]:
    """Distretti chiusi dall'operatore con solo correzione testo (senza lato S/D)."""
    out: set[str] = set()
    if not isinstance(step1_parsed, dict):
        return out
    for c in step1_parsed.get("chiarimenti_lateralita") or []:
        if not isinstance(c, dict) or not c.get("distretto"):
            continue
        if str(c.get("stato") or "") in _STATI_CHIARIMENTO_RISOLTO_OPERATORE:
            out.add(str(c["distretto"]).lower())
    return out


def _distretti_lateralita_gia_risolti(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
) -> set[str]:
    """Distretti con lateralità confermata o dichiarata dal paziente (senza chiamare ``rileva``)."""
    out = _distretti_gia_confermati(master)
    out |= _distretti_chiarimento_risolto_operatore(step1_parsed)
    for c in step1_parsed.get("chiarimenti_lateralita") or []:
        if isinstance(c, dict) and c.get("stato") == "confermato" and c.get("distretto"):
            out.add(str(c["distretto"]).lower())
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    if t.strip():
        for line, _src in _righe_estratto_per_lateralita(step1_parsed):
            for dist in _distretti_nella_riga(line):
                if dist in out:
                    continue
                # Intervento/trauma: risolto solo con lato chir. esplicito.
                # Sintomo: risolto con lato sintomo esplicito. Mai cross-contaminare.
                lat = _lateralita_paziente_per_riga(
                    t, dist, line, step1_parsed=step1_parsed
                )
                if lat:
                    out.add(dist)
    return out


def _motivo_chiarimento_lateralita(
    *,
    lat_step1: Optional[str],
    lat_paz: Optional[str],
    is_intervento: bool,
) -> Optional[str]:
    """
    Motivo per aprire il sistema di scelta S/D/bilaterale.

    Regola universale (ogni distretto bilaterale e ogni lateralità funzionale):
    se il lato non è chiaro e definito nel racconto paziente → accertare con scelta;
    mai inventare destra/sinistra.
    """
    if lat_step1 == "bilaterale" or lat_paz == "bilaterale":
        return None
    if lat_paz and lat_step1:
        if _norm_lato(lat_paz) == _norm_lato(lat_step1):
            return None
        return (
            "lateralità Step 1 discordante rispetto al racconto paziente — "
            "confermare sinistra/destra/bilaterale"
        )
    if lat_paz and not lat_step1:
        # Lato chiaro nel colloquio: la propagazione lo inserisce nel box.
        return None
    if lat_step1 and not lat_paz:
        scope = "anamnesi Step 1" if is_intervento else "Step 1"
        return (
            f"lateralità presente in {scope} ma non esplicitata dal paziente "
            "nel colloquio (possibile inferenza da seduta/ROM o dal modello)"
        )
    if not lat_step1 and not lat_paz:
        if is_intervento:
            return (
                "intervento/trauoma su distretto bilaterale senza lateralità — "
                "confermare con il paziente"
            )
        return (
            "distretto bilaterale o limitazione funzionale senza lateralità — "
            "confermare sinistra/destra/bilaterale"
        )
    return None


def _consolida_candidati_lateralita_per_arto(
    candidati: Dict[str, Tuple[str, Optional[str], Optional[str], bool]],
) -> Dict[str, Tuple[str, Optional[str], Optional[str], bool]]:
    """Un solo chiarimento per arto (ancora sul distretto più rilevante)."""
    gruppi: Dict[Optional[frozenset], List[str]] = {}
    for dist in candidati:
        catena = _catena_arto(dist) or frozenset({dist})
        gruppi.setdefault(catena, []).append(dist)
    out: Dict[str, Tuple[str, Optional[str], Optional[str], bool]] = {}
    for dists in gruppi.values():
        anchor = _ancora_distretto_arto(dists)
        best = max(
            dists,
            key=lambda d: len(candidati[d][0]) + (120 if candidati[d][3] else 0),
        )
        out[anchor] = candidati[best]
    return out


def rileva_chiarimenti_lateralita(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Elenco chiarimenti da sottoporre al terapista.

    Ogni voce: ``id``, ``distretto``, ``testo_step1``, ``motivo``,
    ``lateralita_step1``, ``lateralita_paziente``, ``stato``.

    S-LAT-05: analizza sintomi, anamnesi, evoluzione, reperti O, esami, CMR e SOAP S.
    """
    if not isinstance(step1_parsed, dict):
        return []
    risolti = _distretti_lateralita_gia_risolti(
        step1_parsed, transcript=transcript, master=master
    )
    candidati: Dict[str, Tuple[str, Optional[str], Optional[str], bool, int]] = {}
    for line, source in _righe_estratto_per_lateralita(step1_parsed):
        if not _linea_ammissibile_per_chiarimento(line, source):
            continue
        if _lat_da_markers(lateralita_markers(line)) == "bilaterale":
            continue
        is_intervento = bool(
            _RX_INTERVENTO.search(line) or _RX_TRAUMA_ANAMNESI.search(line)
        )
        for dist in _distretti_nella_riga(line):
            if dist not in _DISTRETTI_BILATERALI or dist in risolti:
                continue
            testo_loc = _miglior_testo_chiarimento_per_distretto(line, dist)
            if not _linea_ammissibile_per_chiarimento(testo_loc, source):
                continue
            lat_step1 = _lateralita_step1_in_riga(testo_loc, dist) or _lateralita_step1_in_riga(
                line, dist
            )
            lat_paz = _lateralita_paziente_per_riga(
                transcript, dist, testo_loc, step1_parsed=step1_parsed
            )
            score = _score_candidato_lateralita(
                testo_loc, is_intervento=is_intervento, source_key=source
            )
            prev = candidati.get(dist)
            prev_score = prev[4] if prev else -1
            if prev is None or score > prev_score:
                candidati[dist] = (testo_loc, lat_step1, lat_paz, is_intervento, score)

    # Consolida per arto usando il testo già locale (non il dump intero).
    consolidati: Dict[str, Tuple[str, Optional[str], Optional[str], bool]] = {}
    gruppi: Dict[Optional[frozenset], List[str]] = {}
    for dist in candidati:
        catena = _catena_arto(dist) or frozenset({dist})
        gruppi.setdefault(catena, []).append(dist)
    for dists in gruppi.values():
        anchor = _ancora_distretto_arto(dists)
        best = max(dists, key=lambda d: candidati[d][4])
        t, ls, lp, ii, _sc = candidati[best]
        consolidati[anchor] = (t, ls, lp, ii)

    out: List[Dict[str, Any]] = []
    for dist, (line, lat_step1, lat_paz, is_intervento) in consolidati.items():
        if dist in risolti:
            continue
        if _lat_da_markers(lateralita_markers(line)) == "bilaterale":
            continue
        motivo = _motivo_chiarimento_lateralita(
            lat_step1=lat_step1,
            lat_paz=lat_paz,
            is_intervento=is_intervento,
        )
        if not motivo:
            continue
        cid = f"{dist}_{uuid.uuid4().hex[:8]}"
        out.append(
            {
                "id": cid,
                "distretto": dist,
                "testo_step1": line[:500],
                "motivo": motivo,
                "lateralita_step1": lat_step1,
                "lateralita_paziente": lat_paz,
                "stato": "pending",
            }
        )
    return out


def _clausole_testo_clinico(blob: str) -> List[str]:
    """Spezza prosa clinica in clausole (frasi) per analisi lateralità locale."""
    text = str(blob or "").strip()
    if not text:
        return []
    try:
        from core.step1_evolutivo import _parse_soap_descrizione_sintomi

        parsed = _parse_soap_descrizione_sintomi(text)
        if parsed and len(parsed) > 1:
            return [p.strip() for p in parsed if len(p.strip()) >= 6]
    except Exception:
        pass
    parts = re.split(r"(?<=[.!?])\s+|\s*;\s+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 6]


def _carica_soap_da_analisi(
    db: Any,
    *,
    analisi_id: Optional[Any] = None,
    colloquio_id: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    if not db:
        return None
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            if analisi_id is not None:
                cur.execute("SELECT analisi_soap FROM analisi WHERE id = ?", (analisi_id,))
            elif colloquio_id is not None:
                cur.execute(
                    "SELECT analisi_soap FROM analisi WHERE colloquio_id = ? "
                    "ORDER BY data_analisi DESC, id DESC LIMIT 1",
                    (colloquio_id,),
                )
            else:
                return None
            row = cur.fetchone()
            if not row or not row[0]:
                return None
            raw = row[0]
            return json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return None


def _inietta_soap_in_step1(
    step1: Dict[str, Any],
    soap: Optional[Dict[str, Any]],
) -> None:
    if not isinstance(step1, dict) or not isinstance(soap, dict):
        return
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if ds and not str(step1.get("_soap_sintomi_riferiti") or "").strip():
        step1["_soap_sintomi_riferiti"] = ds
    sc = str(sub.get("storia_clinica") or "").strip()
    if sc and not str(step1.get("_soap_storia_clinica") or "").strip():
        step1["_soap_storia_clinica"] = sc


def rileva_chiarimenti_lateralita_sintomi(
    soap: Any,
    *,
    master: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    escludi_distretti: Optional[set[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Chiarimenti da ``descrizione_sintomi``: distretto bilaterale citato nella stessa
    clausola senza lato esplicito (indipendente dalla lateralità altrove nel colloquio).
    """
    if not isinstance(soap, dict):
        return []
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return []
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds:
        return []
    confermati = _distretti_gia_confermati(master)
    confermati |= _distretti_chiarimento_risolto_operatore(step1_parsed)
    if escludi_distretti:
        confermati |= {str(d).lower() for d in escludi_distretti if d}
    candidati: Dict[str, Tuple[str, str]] = {}
    for clause in _clausole_testo_clinico(ds):
        if _lat_da_markers(lateralita_markers(clause)) == "bilaterale":
            continue
        for dist in _distretti_nella_riga(clause):
            if dist not in _DISTRETTI_BILATERALI or dist in confermati:
                continue
            if _lateralita_step1_in_riga(clause, dist):
                continue
            prev = candidati.get(dist)
            if prev is None or len(clause) > len(prev[0]):
                candidati[dist] = (clause, "sintomi_riferiti")
    out: List[Dict[str, Any]] = []
    for dist, (clause, ambito) in candidati.items():
        out.append(
            {
                "id": f"sint_{dist}_{uuid.uuid4().hex[:8]}",
                "distretto": dist,
                "testo_step1": clause[:500],
                "motivo": (
                    "sintomo attuale su distretto bilaterale senza lateralità nella frase — "
                    "confermare sinistra/destra/bilaterale"
                ),
                "ambito": ambito,
                "fonte": "soap.descrizione_sintomi",
                "stato": "pending",
            }
        )
    return out


def lati_osservati_in_soap_a_o(
    soap: Optional[Dict[str, Any]],
    distretti: List[str],
) -> Dict[str, str]:
    """
    Lato citato in **A/O** per i distretti dati (lateralità osservata in seduta:
    ROM, palpazione, reasoning) quando in S il lato è omesso perché non
    confermato in voce paziente. Serve da **suggerimento** al terapista in fase
    di verifica: non viene mai scritto in S senza conferma (S-LAT-04).
    """
    if not isinstance(soap, dict) or not distretti:
        return {}
    blobs: List[str] = []
    for sec in ("assessment", "objective"):
        val = soap.get(sec)
        if isinstance(val, (dict, list)):
            try:
                blobs.append(json.dumps(val, ensure_ascii=False))
            except Exception:
                blobs.append(str(val))
        elif val:
            blobs.append(str(val))
    testo = "\n".join(blobs)
    if not testo.strip():
        return {}
    out: Dict[str, str] = {}
    ambigui: set[str] = set()
    for frase in re.split(r"[\n.;·]|\\n", testo):
        for dist in distretti:
            d = str(dist or "").strip().lower()
            if not d or d in ambigui or not _riga_contiene_distretto(frase, d):
                continue
            lat = _lat_univoca_da_markers(lateralita_markers(frase))
            if lat not in ("destra", "sinistra", "bilaterale"):
                continue
            if d in out and out[d] != lat:
                # Lati discordanti in A/O: nessun suggerimento affidabile.
                del out[d]
                ambigui.add(d)
                continue
            out[d] = lat
    return out


def etichetta_ambito_chiarimento(item: dict) -> str:
    amb = str(item.get("ambito") or "").strip().lower()
    if amb == "sintomi_riferiti":
        return "Sintomi riferiti (S)"
    if amb in ("anamnesi_remota", "storia_clinica"):
        return "Storia clinica / anamnesi (S)"
    return "Anamnesi / baseline (S)"


def _merge_pending_lateralita(
    base: List[Dict[str, Any]], extra: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Un solo pending per distretto: preferisci anamnesi/storia rispetto a sintomi."""
    priority = {
        "anamnesi_remota": 0,
        "storia_clinica": 1,
        "anamnesi": 2,
        "baseline": 3,
        "sintomi": 8,
        "sintomi_attuali": 8,
        "descrizione_sintomi": 8,
    }
    by_dist: Dict[str, Dict[str, Any]] = {}
    for c in list(base or []) + list(extra or []):
        if not isinstance(c, dict):
            continue
        dist = str(c.get("distretto") or "").strip().lower()
        if not dist:
            continue
        amb = str(c.get("ambito") or "anamnesi").lower()
        prev = by_dist.get(dist)
        if prev is None:
            by_dist[dist] = c
            continue
        prev_amb = str(prev.get("ambito") or "anamnesi").lower()
        if priority.get(amb, 5) < priority.get(prev_amb, 5):
            by_dist[dist] = c
    return list(by_dist.values())


def conta_chiarimenti_lateralita_pending(
    db,
    *,
    colloquio_id: Any,
    paziente_id: Optional[str] = None,
    analisi_id: Optional[Any] = None,
) -> int:
    return len(
        carica_chiarimenti_pending_da_db(
            db,
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            analisi_id=analisi_id,
        )
    )


def _imposta_flag_edit_operatore_subjective(
    db,
    analisi_id: Any,
    *,
    sintomi: bool = False,
    storia: bool = False,
) -> None:
    """Evita che sync Step 1 sovrascriva S dopo correzione lateralità operatore."""
    if not db or analisi_id is None:
        return
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT analisi_soap FROM analisi WHERE id = ?", (analisi_id,))
            row = cur.fetchone()
            if not row or not row[0]:
                return
            soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            if not isinstance(soap, dict):
                return
            sub = dict(soap.get("subjective") or {})
            if sintomi:
                sub["sintomi_riferiti_operatore"] = True
            if storia:
                sub["storia_clinica_operatore"] = True
            soap["subjective"] = sub
            cur.execute(
                "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                (json.dumps(soap, ensure_ascii=False), analisi_id),
            )
            conn.commit()
    except Exception:
        pass


def applica_testo_sintomi_operatore(
    db,
    paziente_id: str,
    *,
    distretto: str,
    testo: str,
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
    chiarimento_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Aggiorna la clausola in ``descrizione_sintomi`` (con o senza lato esplicito)."""
    testo = str(testo or "").strip()
    dist = (distretto or "").strip().lower()
    if not testo or not dist:
        return {"ok": False, "error": "testo o distretto mancante"}

    lat = _lateralita_da_testo_per_distretto(testo, dist)
    if lat:
        res = registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=dist,
            lato=lat,
            testo_origine=testo,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            chiarimento_id=chiarimento_id,
            prefer_testo_operatore=True,
        )
        if res.get("ok"):
            res["message"] = f"Sintomo aggiornato con lateralità **{lat}**."
            if analisi_id is not None:
                _imposta_flag_edit_operatore_subjective(
                    db, analisi_id, sintomi=True, storia=True
                )
        return res

    n_patch = 0
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            if analisi_id is not None:
                cur.execute(
                    "SELECT analisi_soap FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
            else:
                cur.execute(
                    "SELECT id, analisi_soap FROM analisi WHERE colloquio_id = ? "
                    "ORDER BY data_analisi DESC, id DESC LIMIT 1",
                    (colloquio_id,),
                )
            row = cur.fetchone()
            if not row:
                return {"ok": False, "error": "Analisi SOAP non trovata"}
            if analisi_id is not None:
                soap_raw = row[0]
            else:
                analisi_id = row[0]
                soap_raw = row[1]
            soap = json.loads(soap_raw) if isinstance(soap_raw, str) else soap_raw
            if not isinstance(soap, dict):
                return {"ok": False, "error": "SOAP non valido"}
            sub = dict(soap.get("subjective") or {})
            ds = str(sub.get("descrizione_sintomi") or "").strip()
            clauses = _clausole_testo_clinico(ds)
            nuove: List[str] = []
            replaced = False
            for cl in clauses:
                if not replaced and _riga_contiene_distretto(cl, dist):
                    nuove.append(testo)
                    replaced = True
                else:
                    nuove.append(cl)
            if not replaced:
                nuove.append(testo)
            sub["descrizione_sintomi"] = ". ".join(nuove)
            sub["sintomi_riferiti_operatore"] = True
            soap["subjective"] = sub
            cur.execute(
                "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                (json.dumps(soap, ensure_ascii=False), analisi_id),
            )
            conn.commit()
            n_patch = 1
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    if colloquio_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cur.fetchone()
                if row and row[0]:
                    s1 = json.loads(row[0])
                    if isinstance(s1, dict):
                        estr = s1.get("estratto_strutturato")
                        if not isinstance(estr, dict):
                            estr = {}
                            s1["estratto_strutturato"] = estr
                        raw = estr.get("sintomi_attuali")
                        lines = (
                            [str(x).strip() for x in raw if str(x).strip()]
                            if isinstance(raw, list)
                            else []
                        )
                        nuove_s1: List[str] = []
                        replaced_s1 = False
                        for ln in lines:
                            if not replaced_s1 and _riga_contiene_distretto(ln, dist):
                                nuove_s1.append(testo)
                                replaced_s1 = True
                            else:
                                nuove_s1.append(ln)
                        if not replaced_s1:
                            nuove_s1.append(testo)
                        estr["sintomi_attuali"] = nuove_s1
                        cur.execute(
                            "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                            (json.dumps(s1, ensure_ascii=False), colloquio_id),
                        )
                        conn.commit()
        except Exception:
            pass
        _chiudi_chiarimento_step1_in_db(
            db,
            colloquio_id,
            distretto=dist,
            stato="risolto_testo_clinico",
            motivo="Testo sintomi corretto dall'operatore (senza conferma lateralità)",
        )

    if analisi_id is not None:
        _imposta_flag_edit_operatore_subjective(db, analisi_id, sintomi=True)

    return {
        "ok": True,
        "soap_aggiornate": n_patch,
        "message": "Testo sintomi aggiornato in cartella; avviso lateralità chiuso.",
    }


def applica_testo_chiarimento_lateralita(
    db,
    paziente_id: str,
    *,
    distretto: str,
    testo: str,
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
    chiarimento_id: Optional[str] = None,
    ambito: str = "",
) -> Dict[str, Any]:
    if str(ambito or "").strip().lower() == "sintomi_riferiti":
        return applica_testo_sintomi_operatore(
            db,
            paziente_id,
            distretto=distretto,
            testo=testo,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            chiarimento_id=chiarimento_id,
        )
    return applica_testo_anamnesi_operatore(
        db,
        paziente_id,
        distretto=distretto,
        testo=testo,
        colloquio_id=colloquio_id,
        analisi_id=analisi_id,
        chiarimento_id=chiarimento_id,
    )


def arricchisci_step1_con_chiarimenti_lateralita(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> None:
    """In-place: popola ``chiarimenti_lateralita`` senza sovrascrivere conferme (S-LAT-03)."""
    esistenti = step1_parsed.get("chiarimenti_lateralita")
    if not isinstance(esistenti, list):
        esistenti = []
    gia = _distretti_gia_confermati(master)
    confermati_keep: List[Dict[str, Any]] = []
    for c in esistenti:
        if isinstance(c, dict) and c.get("stato") == "confermato" and c.get("distretto"):
            gia.add(str(c["distretto"]).lower())
            confermati_keep.append(dict(c))
    sorgente_rileva = (
        ctx.rileva
        if ctx is not None
        else rileva_chiarimenti_lateralita(
            step1_parsed, transcript=transcript, master=master
        )
    )
    nuovi = [
        c
        for c in sorgente_rileva
        if str(c.get("distretto") or "").lower() not in gia
    ]
    # Solo conferme storiche + pending live (evita pending stale dopo propaga/enrich).
    merged = _merge_chiarimenti_lateralita(confermati_keep, nuovi)
    if not merged and not nuovi:
        # Pulisci anche eventuali pending obsoleti lasciati da un passaggio precedente.
        if any(
            isinstance(c, dict)
            and str(c.get("stato") or "").lower() == "pending"
            for c in esistenti
        ):
            step1_parsed["chiarimenti_lateralita"] = confermati_keep
        return
    step1_parsed["chiarimenti_lateralita"] = merged
    if not nuovi:
        return
    ui = step1_parsed.get("uncertain_items")
    if not isinstance(ui, list):
        ui = []
    esistenti_ui = {str(x.get("testo") or "") for x in ui if isinstance(x, dict)}
    for c in nuovi:
        msg = (
            f"Lateralità {c['distretto']}: {c['motivo']}. "
            f"Confermare sinistra/destra con il paziente."
        )
        if msg in esistenti_ui:
            continue
        ui.append(
            {
                "testo": c["testo_step1"],
                "motivo": msg,
                "tipo": "lateralita_anamnesi",
                "chiarimento_id": c["id"],
            }
        )
    step1_parsed["uncertain_items"] = ui


_DISTRETTI_FEMMINILI = frozenset(
    {
        "coscia",
        "cosce",
        "gamba",
        "spalla",
        "anca",
        "mano",
        "caviglia",
        "piede",
        "avampiede",
        "scapola",
        "iaca",
    }
)


def _iniezione_aggettivo_su_ancora(s: str, distretto: str, lato: str) -> Optional[str]:
    """Inietta l'aggettivo di lato sull'ancora testuale; None se nessuna ancora trovata."""
    m = _ancora_match_distretto(s, distretto)
    if not m:
        return None
    # Evita doppio aggettivo se già presente subito dopo l'ancora.
    after = s[m.end() : m.end() + 24]
    if re.match(
        r"(?i)^\s*(?:destro|destra|sinistro|sinistra|dx|sx|bilaterale)\b",
        after,
    ):
        return s
    anchor = (m.group(0) or "").lower()
    # «arto/arti/emisoma» sono maschili anche se il distretto canonico è «gamba».
    gender_dist = (
        "braccio"
        if re.match(r"(?i)(?:arto|arti|emisoma)", anchor)
        else distretto
    )
    lat_adj = _aggettivo_lateralita(lato, gender_dist)
    return s[: m.end()] + f" {lat_adj}" + s[m.end() :]


def _aggettivo_lateralita(lato: str, distretto: str = "") -> str:
    l = _norm_lato(lato) or lato
    if l == "bilaterale":
        return "bilaterale"
    fem = (distretto or "").lower() in _DISTRETTI_FEMMINILI
    if l == "sinistra":
        return "sinistra" if fem else "sinistro"
    return "destra" if fem else "destro"


def _formulazione_confermata(
    distretto: str,
    lato: str,
    testo_origine: str,
) -> str:
    """Testo canonico per repository e sostituzione SOAP."""
    lato_c = _norm_lato(lato) or lato
    lat_adj = _aggettivo_lateralita(lato_c, distretto)
    base = (testo_origine or "").strip()
    dist = (distretto or "").strip().lower()
    if not base:
        base = f"Intervento chirurgico al {distretto}"
    base = _rimuovi_lateralita_da_linea(base, distretto)
    if lato_c == "bilaterale":
        injected = _iniezione_aggettivo_su_ancora(base, distretto, lato_c)
        if injected is not None:
            return re.sub(r"\s+", " ", injected).strip()
        if dist not in base.lower() and (
            _RX_INTERVENTO.search(base) or _RX_TRAUMA_ANAMNESI.search(base)
        ):
            return re.sub(r"\s+", " ", base).strip()
        base = f"{base} — {distretto} {lat_adj}"
        return re.sub(r"\s+", " ", base).strip()
    injected = _iniezione_aggettivo_su_ancora(base, distretto, lato_c)
    if injected is not None:
        return re.sub(r"\s+", " ", injected).strip()
    if not _riga_contiene_distretto(base, dist) and (
        _RX_INTERVENTO.search(base) or _RX_TRAUMA_ANAMNESI.search(base)
    ):
        return re.sub(r"\s+", " ", base).strip()
    base = f"{base} — {distretto} {lat_adj}"
    return re.sub(r"\s+", " ", base).strip()


def _punteggio_base_anamnesi_conferma(testo: str, distretto: str) -> int:
    """Preferisce intervento/trauma anamnestico rispetto a righe sintomatiche Step 1."""
    t = str(testo or "").strip()
    dist = (distretto or "").strip().lower()
    if not t or not _riga_contiene_distretto(t, dist):
        return -1
    score = len(t)
    try:
        from core.anamnesi_step1_align import _riga_va_in_anamnesi_remota

        if _riga_va_in_anamnesi_remota(t):
            score += 500
    except Exception:
        pass
    if _RX_INTERVENTO.search(t) or _RX_TRAUMA_ANAMNESI.search(t):
        score += 300
    if re.search(r"(?i)\b(?:intervent\w*|operat\w*|chirurg\w*|traum\w*|lca|menisc)\b", t):
        score += 120
    if re.search(r"(?i)\b(?:fastidio|dolore|saltell|squat|parestes)\b", t) and not (
        _RX_INTERVENTO.search(t) or _RX_TRAUMA_ANAMNESI.search(t)
    ):
        score -= 450
    if len(t) > 180 and re.search(r"(?i)\briferisce\b", t):
        score -= 700
    return score


def risolvi_testo_canonico_conferma_lateralita(
    distretto: str,
    lato: str,
    testo_origine: str,
    *,
    soap: Optional[Dict[str, Any]] = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    master: Optional[Dict[str, Any]] = None,
    prefer_operatore: bool = False,
) -> str:
    """
    Testo anamnestico per conferma lateralità: preferisce intervento/trauma storico
    (anamnesi, timeline CMR, storia SOAP) rispetto a righe sintomatiche Step 1.
    """
    dist = (distretto or "").strip().lower()
    lato_c = _norm_lato(lato) or lato
    orig = str(testo_origine or "").strip()
    pool: List[str] = []
    if orig:
        pool.append(orig)

    if isinstance(soap, dict):
        sub = soap.get("subjective")
        if isinstance(sub, dict):
            sc_blob = str(sub.get("storia_clinica") or "")
            try:
                from core.anamnesi_step1_align import _lines_from_blob
                from core.storia_clinica_baseline import _parse_sezioni_storia
                from core.storia_clinica_ui import _estrai_blocchi_longitudinali

                storia_base, _, _ = _estrai_blocchi_longitudinali(sc_blob)
                sez = _parse_sezioni_storia(storia_base)
                pool.extend(str(x) for x in (sez.get("anamnesi_remota") or []) if str(x).strip())
            except Exception:
                try:
                    from core.anamnesi_step1_align import _lines_from_blob

                    pool.extend(_lines_from_blob(sc_blob))
                except Exception:
                    pass

    try:
        from core.anamnesi_step1_align import candidati_anamnesi_remota_da_step1

        for c in candidati_anamnesi_remota_da_step1(step1_parsed):
            if dist in c.lower():
                pool.append(c)
    except Exception:
        pass

    if isinstance(master, dict):
        for v in master.get("voci") or []:
            if not isinstance(v, dict):
                continue
            t = str(v.get("t") or "").strip()
            if t and dist in t.lower():
                pool.append(t)

    best = orig
    best_score = _punteggio_base_anamnesi_conferma(orig, dist) if orig else -1
    seen: set[str] = set()
    for raw in pool:
        s = str(raw or "").strip()
        if not s:
            continue
        k = re.sub(r"\s+", " ", s.lower())[:160]
        if k in seen:
            continue
        seen.add(k)
        sc = _punteggio_base_anamnesi_conferma(s, dist)
        if prefer_operatore and s == orig and sc >= 400:
            sc += 40
        if sc > best_score:
            best_score = sc
            best = s

    return _formulazione_confermata(dist, lato_c, best)


def _lateralita_conflitto_voce_master(testo: str, distretto: str, lato_confermato: str) -> bool:
    """True se la voce master cita lo stesso distretto con lateralità diversa da quella confermata."""
    if not testo or distretto not in testo.lower():
        return False
    lat = _lat_da_markers(lateralita_markers(testo))
    if not lat:
        return False
    ok = _norm_lato(lato_confermato)
    if ok == "bilaterale":
        return False
    if ok == "sinistra":
        return lat == "destra"
    if ok == "destra":
        return lat == "sinistra"
    return False


def _depura_voci_master_dopo_conferma(
    master: Dict[str, Any],
    *,
    distretto: str,
    lato: str,
    testo_canonico: str,
) -> Dict[str, Any]:
    """Rimuove voci master obsolete con lateralità errata; mantiene testo confermato."""
    voci = master.get("voci") if isinstance(master.get("voci"), list) else []
    lato_c = _norm_lato(lato) or lato
    kept: List[Dict[str, Any]] = []
    for v in voci:
        if not isinstance(v, dict):
            continue
        t = str(v.get("t") or "").strip()
        if t and _lateralita_conflitto_voce_master(t, distretto, lato_c):
            continue
        kept.append(v)
    conf = master.get("conferme_lateralita")
    master = dict(master)
    master["voci"] = kept
    from core.anamnesi_master_core import merge_voci_master

    out = merge_voci_master(master, [testo_canonico], analisi_id=None)
    if isinstance(conf, list):
        out["conferme_lateralita"] = conf
    return out


def _assicura_intervento_in_timeline_cmr(
    cmr: Dict[str, Any],
    *,
    dist: str,
    testo_canonico: str,
) -> None:
    """Garantisce che l'intervento confermato resti in ``timeline_clinica`` (allineamento S/A)."""
    if not isinstance(cmr, dict):
        return
    canon = re.sub(r"\s+", " ", str(testo_canonico or "").strip())
    if not canon or not dist:
        return
    raw = cmr.get("timeline_clinica")
    lines = [str(x).strip() for x in raw] if isinstance(raw, list) else []
    nuove: List[str] = []
    replaced_int = False
    for ln in lines:
        if not ln:
            continue
        if not _riga_contiene_distretto(ln, dist):
            nuove.append(ln)
            continue
        if _RX_TRAUMA_ANAMNESI.search(ln) and not _RX_INTERVENTO.search(ln):
            # Mantieni trauma; allinea lato se presente nel canon.
            lat = _lat_da_markers(lateralita_markers(canon))
            if lat:
                nuove.append(
                    applica_lateralita_confermata_a_riga(
                        ln, dist, lat, integra_se_assente=True
                    )
                )
            else:
                nuove.append(ln)
            continue
        if _RX_INTERVENTO.search(ln) and not replaced_int:
            nuove.append(canon)
            replaced_int = True
            continue
        if _RX_INTERVENTO.search(ln):
            nuove.append(ln)
            continue
        nuove.append(ln)
    if not replaced_int:
        nuove.insert(0, canon)
    cmr["timeline_clinica"] = nuove


def aggiorna_step1_dopo_conferma_lateralita(
    db,
    colloquio_id: Any,
    *,
    distretto: str,
    lato: str,
    testo_canonico: str,
    chiarimento_id: Optional[str] = None,
) -> None:
    """Allinea ``estratto_strutturato`` Step 1 e chiude il chiarimento pending."""
    if not db or colloquio_id is None:
        return
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                s1: Dict[str, Any] = {
                    "estratto_strutturato": {"anamnesi_patologica_remota": []},
                }
            else:
                s1 = json.loads(row[0])
                if not isinstance(s1, dict):
                    s1 = {
                        "estratto_strutturato": {"anamnesi_patologica_remota": []},
                    }
            estr = s1.get("estratto_strutturato")
            if not isinstance(estr, dict):
                estr = {}
                s1["estratto_strutturato"] = estr
            raw = estr.get("anamnesi_patologica_remota")
            lines = [str(x).strip() for x in raw] if isinstance(raw, list) else []
            nuove: List[str] = []
            dist = distretto.lower()
            lato_c = _norm_lato(lato) or lato
            updated_any = False
            updated_intervento = False
            for ln in lines:
                if not ln:
                    continue
                if not _riga_contiene_distretto(ln, dist):
                    nuove.append(ln)
                    continue
                if _RX_FRAMMENTO_INTERVENTO.search(ln):
                    continue
                if not _riga_evento_anamnesi_laterabile(ln) or not _linea_evento_ok_per_conferma(ln):
                    nuove.append(ln)
                    continue
                # Tutte le voci laterabili del distretto: trauma e interventi.
                if _RX_TRAUMA_ANAMNESI.search(ln) and not _RX_INTERVENTO.search(ln):
                    nuove.append(
                        applica_lateralita_confermata_a_riga(
                            ln, dist, lato_c, integra_se_assente=True
                        )
                    )
                    updated_any = True
                    continue
                if _RX_INTERVENTO.search(ln):
                    if (
                        not updated_intervento
                        and testo_canonico.strip()
                        and _RX_INTERVENTO.search(testo_canonico)
                        and _riga_contiene_distretto(testo_canonico, dist)
                    ):
                        nuove.append(testo_canonico.strip())
                        updated_intervento = True
                    else:
                        nuove.append(
                            applica_lateralita_confermata_a_riga(
                                ln, dist, lato_c, integra_se_assente=True
                            )
                        )
                    updated_any = True
                    continue
                nuove.append(
                    applica_lateralita_confermata_a_riga(
                        ln, dist, lato_c, integra_se_assente=True
                    )
                )
                updated_any = True
            if not updated_any and _testo_canonico_adatto_inserimento_anamnesi(
                testo_canonico, dist
            ):
                nuove.insert(0, testo_canonico)
                updated_any = True
            if (
                not updated_intervento
                and testo_canonico.strip()
                and _RX_INTERVENTO.search(testo_canonico)
                and _riga_contiene_distretto(testo_canonico, dist)
            ):
                # Canon intervento assente: aggiungilo senza eliminare i traumi già patchati.
                try:
                    from core.anamnesi_step1_align import _gia_coperta_in_anamnesi

                    if not _gia_coperta_in_anamnesi(testo_canonico, nuove):
                        nuove.insert(0, testo_canonico.strip())
                        updated_any = True
                except Exception:
                    if not any(
                        _riga_contiene_distretto(x, dist) and _RX_INTERVENTO.search(x)
                        for x in nuove
                    ):
                        nuove.insert(0, testo_canonico.strip())
                        updated_any = True
            if (
                not updated_any
                and _testo_canonico_adatto_inserimento_anamnesi(testo_canonico, dist)
            ):
                nuove.insert(0, testo_canonico.strip())
            estr["anamnesi_patologica_remota"] = nuove
            _patch_estratto_lateralita_confermata(
                estr, distretto=dist, lato=lato_c, testo_canonico=testo_canonico
            )
            cmr = s1.get("clinical_medical_reasoning")
            if not isinstance(cmr, dict):
                cmr = {}
            _assicura_intervento_in_timeline_cmr(cmr, dist=dist, testo_canonico=testo_canonico)
            s1["clinical_medical_reasoning"] = patch_cmr_lateralita_confermata(
                cmr,
                s1,
                master={"conferme_lateralita": [{"distretto": dist, "lato": lato_c}]},
            )
            ch = s1.get("chiarimenti_lateralita")
            if not isinstance(ch, list):
                ch = []
            ch = [
                c
                for c in ch
                if not (isinstance(c, dict) and c.get("distretto") == dist and c.get("stato") != "confermato")
            ]
            ch.append(
                {
                    "id": chiarimento_id or f"{dist}_ok",
                    "distretto": dist,
                    "testo_step1": testo_canonico,
                    "motivo": "Confermato operatore",
                    "lateralita_step1": _norm_lato(lato),
                    "lateralita_paziente": _norm_lato(lato),
                    "stato": "confermato",
                    "lato_confermato": _norm_lato(lato),
                }
            )
            s1["chiarimenti_lateralita"] = ch
            ui = s1.get("uncertain_items")
            if isinstance(ui, list):
                s1["uncertain_items"] = [
                    x
                    for x in ui
                    if not (
                        isinstance(x, dict)
                        and (
                            (
                                x.get("tipo") == "lateralita_anamnesi"
                                and (
                                    x.get("chiarimento_id") == chiarimento_id
                                    or str(x.get("chiarimento_id") or "").startswith(f"{dist}_")
                                )
                            )
                            or (
                                str(x.get("motivo") or "").lower().find(f"lateralit") >= 0
                                and dist in str(x.get("motivo") or "").lower()
                            )
                        )
                    )
                ]
            cur.execute(
                "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                (json.dumps(s1, ensure_ascii=False), colloquio_id),
            )
            conn.commit()
    except Exception:
        pass


def _carica_master_esteso(db, paziente_id: str) -> Dict[str, Any]:
    from core.anamnesi_master_core import carica_master_dict

    master = carica_master_dict(db, paziente_id)
    if not isinstance(master, dict):
        master = {"voci": []}
    master.setdefault("voci", [])
    master.setdefault("conferme_lateralita", [])
    return master


def _salva_master_esteso(db, paziente_id: str, master: Dict[str, Any]) -> None:
    from core.anamnesi_master_core import salva_master_dict

    salva_master_dict(db, paziente_id, master)


def arricchisci_step1_da_colloquio_db(
    step1_parsed: Optional[Dict[str, Any]],
    db: Any,
    colloquio_id: Any,
) -> Optional[Dict[str, Any]]:
    """
    Unisce in ``step1_parsed`` i chiarimenti lateralità (e estratto) dal colloquio DB.

    Dopo ``registra_conferma_lateralita`` la conferma vive in ``step1_clinical_extract_json``;
    ``clinical_source_json`` dell'analisi può restare stale e far rigenerare A con destro/sx errato.
    """
    if db is None or colloquio_id is None:
        return step1_parsed
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
        if not row or not row[0]:
            return step1_parsed
        s1_db = json.loads(row[0])
        if not isinstance(s1_db, dict):
            return step1_parsed
        base = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
        ch_db = s1_db.get("chiarimenti_lateralita")
        if isinstance(ch_db, list) and ch_db:
            base["chiarimenti_lateralita"] = ch_db
        estr_db = s1_db.get("estratto_strutturato")
        if isinstance(estr_db, dict):
            estr = base.get("estratto_strutturato")
            op_baseline = bool(s1_db.get("_soap_operatore_baseline"))
            replace_keys = (
                "anamnesi_patologica_remota",
                "farmaci_comorbidita_fattori_rischio",
                "esami_referti_citati",
                "storia_recente_problema_attuale",
                "evoluzione_rispetto_seduta_precedente",
                "sintomi_attuali",
            )
            if not isinstance(estr, dict):
                base["estratto_strutturato"] = dict(estr_db)
            else:
                estr = dict(estr)
                for key in replace_keys:
                    val = estr_db.get(key)
                    if isinstance(val, list) and val:
                        estr[key] = list(val)
                base["estratto_strutturato"] = estr
            cmr_db = s1_db.get("clinical_medical_reasoning")
            if isinstance(cmr_db, dict):
                cmr = base.get("clinical_medical_reasoning")
                if not isinstance(cmr, dict):
                    base["clinical_medical_reasoning"] = dict(cmr_db)
                else:
                    cmr_m = dict(cmr)
                    for key in (
                        "timeline_clinica",
                        "fattori_contribuenti",
                        "ipotesi_o_filoni_da_verificare",
                        "incertezze_e_dati_da_verificare",
                        "rappresentazione_del_problema",
                    ):
                        val = cmr_db.get(key)
                        if isinstance(val, list) and val:
                            cmr_m[key] = list(val)
                        elif isinstance(val, str) and val.strip():
                            cmr_m[key] = val.strip()
                    base["clinical_medical_reasoning"] = cmr_m
            if op_baseline:
                for flag in (
                    "_soap_operatore_baseline",
                    "_soap_sintomi_riferiti",
                    "_soap_operatore_sync",
                ):
                    if s1_db.get(flag) is not None:
                        base[flag] = s1_db.get(flag)
                soap_desc = str(s1_db.get("_soap_sintomi_riferiti") or "").strip()
                if soap_desc:
                    base["_soap_sintomi_riferiti"] = soap_desc
                    narr = str(base.get("narrativa_clinica_estratta") or "").strip()
                    if not narr or narr != soap_desc:
                        base["narrativa_clinica_estratta"] = soap_desc
        return base if base else s1_db
    except Exception:
        return step1_parsed


def riallinea_assessment_lateralita_analisi(
    db: Any,
    analisi_id: Any,
    *,
    paziente_id: str,
    colloquio_id: Optional[Any] = None,
) -> bool:
    """
    Dopo conferma lateralità: patch **chirurgica** di A/P/codici/CMR sul testo esistente.

    Non richiama ``compose_assessment_referto`` (ricomporrebbe sintesi e problemi
    e riscriverebbe il discorso clinico quasi per intero).
    """
    if not db or analisi_id is None:
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT analisi_soap, codici_icd, colloquio_id, clinical_source_json "
                "FROM analisi WHERE id = ?",
                (analisi_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return False
            cid = colloquio_id if colloquio_id is not None else row[2]
            soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            codici_raw = row[1]
            cs_raw = row[3]
            clinical_source: Dict[str, Any] = {}
            if cs_raw:
                try:
                    clinical_source = (
                        json.loads(cs_raw) if isinstance(cs_raw, str) else cs_raw
                    )
                except (json.JSONDecodeError, TypeError):
                    clinical_source = {}
            if not isinstance(clinical_source, dict):
                clinical_source = {}
            codici: List[Dict[str, Any]] = []
            if codici_raw:
                codici = json.loads(codici_raw) if isinstance(codici_raw, str) else codici_raw
            if not isinstance(soap, dict):
                return False
            step1 = arricchisci_step1_da_colloquio_db(None, db, cid)
            master = _carica_master_esteso(db, paziente_id)

            ass = soap.get("assessment")
            if isinstance(ass, dict):
                soap["assessment"] = patch_assessment_lateralita_confermata(
                    ass, step1, master=master
                )
            plan = soap.get("plan")
            if isinstance(plan, dict):
                soap["plan"] = patch_plan_lateralita_confermata(
                    dict(plan), step1, master=master
                )
            if isinstance(codici, list) and codici:
                codici = patch_codici_lateralita_confermata(
                    codici, step1, master=master
                )
            cmr_cs = clinical_source.get("clinical_medical_reasoning")
            if isinstance(cmr_cs, dict):
                clinical_source["clinical_medical_reasoning"] = (
                    patch_cmr_lateralita_confermata(cmr_cs, step1, master=master)
                )
            cur.execute(
                "UPDATE analisi SET analisi_soap = ?, codici_icd = ?, "
                "clinical_source_json = ? WHERE id = ?",
                (
                    json.dumps(soap, ensure_ascii=False),
                    json.dumps(codici, ensure_ascii=False) if codici else codici_raw,
                    json.dumps(clinical_source, ensure_ascii=False)
                    if clinical_source
                    else cs_raw,
                    analisi_id,
                ),
            )
            conn.commit()
            return True
    except Exception:
        return False


def riallinea_storia_clinica_dopo_lateralita(
    db: Any,
    analisi_id: Any,
    *,
    paziente_id: str,
    colloquio_id: Optional[Any] = None,
    distretto: str,
    lato: str,
    testo_canonico: str,
) -> bool:
    """
    Dopo conferma lateralità: patch **leggera** su ``storia_clinica``.

    Solo inserisce/allinea la voce confermata e la lateralità; non ricompone
    tutta la storia da Step 1 (evita di riscrivere il racconto).
    """
    del colloquio_id  # riservato per chiamate future / firma stabile
    if not db or analisi_id is None:
        return False
    dist = (distretto or "").strip().lower()
    lato_c = _norm_lato(lato)
    if not dist or not lato_c:
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT analisi_soap FROM analisi WHERE id = ?",
                (analisi_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return False
            soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            if not isinstance(soap, dict):
                return False
            sub = soap.get("subjective")
            if not isinstance(sub, dict):
                sub = {}
                soap["subjective"] = sub
            sc = str(sub.get("storia_clinica") or "")
            try:
                from core.anamnesi_step1_align import assicura_voce_anamnesi_baseline_in_storia

                new_sc = assicura_voce_anamnesi_baseline_in_storia(
                    sc,
                    distretto=dist,
                    testo_canonico=testo_canonico,
                    lato=lato_c,
                )
            except Exception:
                new_sc = sc
            if dist in new_sc.lower():
                new_sc = _sostituisci_lateralita_in_testo(
                    new_sc, dist, lato_c, testo_canonico
                )
            if new_sc != sc:
                sub["storia_clinica"] = new_sc
                sub["storia_clinica_operatore"] = True
                soap["subjective"] = sub
                cur.execute(
                    "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                    (json.dumps(soap, ensure_ascii=False), analisi_id),
                )
                conn.commit()
                return True
            return False
    except Exception:
        return False


def registra_conferma_lateralita(
    db,
    paziente_id: str,
    *,
    distretto: str,
    lato: str,
    testo_origine: str = "",
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
    chiarimento_id: Optional[str] = None,
    prefer_testo_operatore: bool = False,
) -> Dict[str, Any]:
    """
    Registra la conferma del terapista, aggiorna Core Anamnesi e propaga alle SOAP salvate.
    """
    dist = (distretto or "").strip().lower()
    lato_c = _norm_lato(lato)
    if not dist or not lato_c:
        return {"ok": False, "error": "distretto o lato mancante"}

    master = _carica_master_esteso(db, paziente_id)
    soap_ctx: Optional[Dict[str, Any]] = None
    step1_ctx: Optional[Dict[str, Any]] = None
    if db and analisi_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT analisi_soap FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
                if row and row[0]:
                    soap_ctx = (
                        json.loads(row[0]) if isinstance(row[0], str) else row[0]
                    )
        except Exception:
            soap_ctx = None
    if colloquio_id is not None and db:
        try:
            step1_ctx = arricchisci_step1_da_colloquio_db(None, db, colloquio_id)
        except Exception:
            step1_ctx = None

    testo = risolvi_testo_canonico_conferma_lateralita(
        dist,
        lato_c,
        testo_origine,
        soap=soap_ctx,
        step1_parsed=step1_ctx,
        master=master,
        prefer_operatore=prefer_testo_operatore,
    )
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conferma = {
        "id": chiarimento_id or f"{dist}_{uuid.uuid4().hex[:8]}",
        "distretto": dist,
        "lato": lato_c,
        "testo_canonico": testo,
        "confermato_at": now,
        "colloquio_origine": colloquio_id,
        "analisi_origine": analisi_id,
    }
    conf_list = master.get("conferme_lateralita")
    if not isinstance(conf_list, list):
        conf_list = []
    conf_list = [c for c in conf_list if isinstance(c, dict) and c.get("distretto") != dist]
    conf_list.append(conferma)
    master["conferme_lateralita"] = conf_list

    from core.anamnesi_master_core import merge_voci_master

    master = _depura_voci_master_dopo_conferma(
        master, distretto=dist, lato=lato_c, testo_canonico=testo
    )
    _salva_master_esteso(db, paziente_id, master)

    if colloquio_id is not None:
        aggiorna_step1_dopo_conferma_lateralita(
            db,
            colloquio_id,
            distretto=dist,
            lato=lato_c,
            testo_canonico=testo,
            chiarimento_id=chiarimento_id,
        )

    n_patch = propaga_lateralita_a_soap_paziente(
        db,
        paziente_id,
        distretto=dist,
        lato=lato_c,
        testo_canonico=testo,
    )
    if analisi_id is not None:
        riallinea_storia_clinica_dopo_lateralita(
            db,
            analisi_id,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            distretto=dist,
            lato=lato_c,
            testo_canonico=testo,
        )
    if analisi_id is not None:
        riallinea_assessment_lateralita_analisi(
            db,
            analisi_id,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        )
        _imposta_flag_edit_operatore_subjective(
            db, analisi_id, sintomi=True, storia=True
        )
    if colloquio_id is not None and analisi_id is not None and db:
        try:
            from core.dubbi_chiarimenti import (
                _carica_step1_colloquio,
                _salva_step1_colloquio,
                _sync_clinical_source_da_step1,
                depura_uncertain_lateralita_obsoleti,
            )

            step1_sync = _carica_step1_colloquio(db, colloquio_id)
            if step1_sync:
                depura_uncertain_lateralita_obsoleti(step1_sync)
                _salva_step1_colloquio(db, colloquio_id, step1_sync)
                _sync_clinical_source_da_step1(db, analisi_id, step1_sync)
        except Exception:
            pass
    return {"ok": True, "testo_canonico": testo, "soap_aggiornate": n_patch, "conferma": conferma}


def _sostituisci_lateralita_in_testo(
    testo: str,
    distretto: str,
    lato: str,
    testo_canonico: str,
) -> str:
    if not testo or not _riga_contiene_distretto(testo, distretto):
        return testo
    lato_c = _norm_lato(lato) or lato
    wrong_lat = {"destra", "destro", "dx"} if lato_c == "sinistra" else {"sinistra", "sinistro", "sx"}
    righe = testo.splitlines()
    nuove: List[str] = []
    for r in righe:
        rl = r.lower()
        if not _riga_contiene_distretto(r, distretto):
            nuove.append(r)
            continue
        if not _riga_evento_anamnesi_laterabile(r):
            nuove.append(r)
            continue
        has_wrong = any(w in rl for w in wrong_lat) and lato_c not in rl
        try:
            from core.anamnesi_step1_align import _riga_va_in_anamnesi_remota

            canon_ok = _riga_va_in_anamnesi_remota(testo_canonico)
        except Exception:
            canon_ok = _riga_evento_anamnesi_laterabile(testo_canonico or "")

        prefix = ""
        core = r.strip()
        if core.startswith("- "):
            prefix, core = "- ", core[2:].strip()
        elif core.startswith("* "):
            prefix, core = "* ", core[2:].strip()

        # Trauma/lesione: mantieni la formulazione e inietta il lato (es. polso/scafoide).
        if _RX_TRAUMA_ANAMNESI.search(core) and not _RX_INTERVENTO.search(core):
            patched = applica_lateralita_confermata_a_riga(
                core, distretto, lato_c, integra_se_assente=True
            )
            nuove.append(f"{prefix}{patched}" if prefix else patched)
            continue

        if has_wrong or (
            lato_c not in rl
            and _linea_evento_ok_per_conferma(r)
            and canon_ok
            and testo_canonico.strip()
            and _RX_INTERVENTO.search(core)
        ):
            nuove.append(
                f"{prefix}{testo_canonico.strip()}" if prefix else testo_canonico.strip()
            )
            continue

        if lato_c not in rl:
            patched = applica_lateralita_confermata_a_riga(
                core, distretto, lato_c, integra_se_assente=True
            )
            nuove.append(f"{prefix}{patched}" if prefix else patched)
            continue
        nuove.append(r)
    return "\n".join(nuove)


def _master_conferme_lateralita(master: Optional[Dict[str, Any]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not isinstance(master, dict):
        return out
    for c in master.get("conferme_lateralita") or []:
        if not isinstance(c, dict):
            continue
        dist = str(c.get("distretto") or "").strip().lower()
        lato = _norm_lato(str(c.get("lato") or ""))
        if dist and lato:
            out[dist] = lato
    return out


def patch_assessment_lateralita_confermata(
    assessment: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Allinea l'intera sezione A alla mappa distretto→lato **confermata** (S-LAT-03).

    Da invocare dopo ``depura_lateralita_in_soap`` / ricostruzione da codici, così
    la lateralità scelta in S si propaga a problemi, categorizzazione, ipotesi e VI.
    """
    if not isinstance(assessment, dict):
        return assessment or {}
    mappa = mappa_lateralita_solo_confermata(
        step1_parsed, master=master, baseline_prev=baseline_prev
    )
    for dist, lato in _master_conferme_lateralita(master).items():
        mappa.setdefault(dist, lato)
    if not mappa:
        return assessment
    ass = dict(assessment)
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        nuovi_pc: List[Any] = []
        for p in pc:
            if not isinstance(p, dict):
                nuovi_pc.append(p)
                continue
            row = dict(p)
            desc = str(row.get("descrizione") or "")
            if desc and any(_riga_contiene_distretto(desc, d) for d in mappa):
                row["descrizione"] = _patch_prosa_con_mappa_lateralita(desc, mappa)
            nuovi_pc.append(row)
        ass["problemi_clinici"] = nuovi_pc
    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        cat_out: Dict[str, List[str]] = {}
        for key in ("risolti", "persistenti", "nuovi"):
            cat_out[key] = [
                _patch_prosa_con_mappa_lateralita(str(x), mappa)
                for x in (cat.get(key) or [])
                if str(x).strip()
            ]
        ass["categorizzazione_sintomi"] = cat_out
    ip = ass.get("ipotesi_diagnostiche")
    if isinstance(ip, list):
        ass["ipotesi_diagnostiche"] = [
            _patch_prosa_con_mappa_lateralita(str(x), mappa)
            for x in ip
            if str(x).strip()
        ]
    trend = ass.get("trend_evolutivo")
    if isinstance(trend, str) and trend.strip():
        ass["trend_evolutivo"] = _patch_prosa_con_mappa_lateralita(trend, mappa)
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        ass["valutazione_interpretativa"] = patch_valutazione_interpretativa_lateralita(
            dict(vi), mappa
        )
    elif isinstance(vi, str) and vi.strip():
        ass["valutazione_interpretativa"] = _patch_prosa_con_mappa_lateralita(vi, mappa)
    og = ass.get("osservazioni_generiche")
    if isinstance(og, list):
        ass["osservazioni_generiche"] = [
            _patch_prosa_con_mappa_lateralita(str(x), mappa)
            for x in og
            if str(x).strip()
        ]
    return ass


def patch_codici_lateralita_confermata(
    codici: List[Dict[str, Any]],
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Allinea le righe codici alla mappa distretto→lato **confermata** (S-LAT-03).

    Da invocare dopo ``depura_lateralita_in_codici``, simmetricamente a
    ``patch_assessment_lateralita_confermata``.
    """
    if not codici:
        return codici or []
    mappa = mappa_lateralita_solo_confermata(
        step1_parsed, master=master, baseline_prev=baseline_prev
    )
    for dist, lato in _master_conferme_lateralita(master).items():
        mappa.setdefault(dist, lato)
    if not mappa:
        return codici
    out: List[Dict[str, Any]] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        row = dict(c)
        for key in ("condizione", "descrizione_codice", "descrizione", "testo", "motivazione"):
            raw = row.get(key)
            if not raw:
                continue
            row[key] = _patch_prosa_con_mappa_lateralita(str(raw), mappa)
        out.append(row)
    return out


def patch_valutazione_interpretativa_lateralita(
    vi: Dict[str, Any],
    mappa: Dict[str, str],
) -> Dict[str, Any]:
    """Allinea i campi testuali di ``valutazione_interpretativa`` alla mappa distretto→lato."""
    if not isinstance(vi, dict) or not mappa:
        return vi if isinstance(vi, dict) else {}
    out = dict(vi)
    sint = str(out.get("sintesi_interpretativa") or "").strip()
    if sint:
        out["sintesi_interpretativa"] = _patch_prosa_con_mappa_lateralita(sint, mappa)
    blocchi = out.get("sintesi_blocchi")
    if isinstance(blocchi, list):
        nuovi_b: List[Any] = []
        for b in blocchi:
            if not isinstance(b, dict):
                nuovi_b.append(b)
                continue
            row = dict(b)
            t = str(row.get("testo") or "").strip()
            if t:
                row["testo"] = _patch_prosa_con_mappa_lateralita(t, mappa)
            nuovi_b.append(row)
        out["sintesi_blocchi"] = nuovi_b
    ip = out.get("ipotesi_sintesi")
    if isinstance(ip, list):
        out["ipotesi_sintesi"] = [
            _patch_prosa_con_mappa_lateralita(str(x), mappa)
            for x in ip
            if str(x).strip()
        ]
    ds = out.get("dinamica_sistemi")
    if isinstance(ds, list):
        nuovi_ds: List[Dict[str, Any]] = []
        for row in ds:
            if not isinstance(row, dict):
                nuovi_ds.append(row)
                continue
            r = dict(row)
            filoni = r.get("filoni")
            if isinstance(filoni, list):
                r["filoni"] = [
                    _patch_prosa_con_mappa_lateralita(str(f), mappa)
                    for f in filoni
                    if str(f).strip()
                ]
            nota = str(r.get("nota") or "").strip()
            if nota:
                r["nota"] = _patch_prosa_con_mappa_lateralita(nota, mappa)
            nuovi_ds.append(r)
        out["dinamica_sistemi"] = nuovi_ds
    return out


def _patch_prosa_con_mappa_lateralita(testo: str, mappa: Dict[str, str]) -> str:
    """Applica mappa distretto→lato a prosa (clausole « - », frasi o righe)."""
    s = str(testo or "").strip()
    if not s or not mappa:
        return s
    if not any(_riga_contiene_distretto(s, d) for d in mappa):
        return s
    # Clausole SOAP unite con « - »: patch per pezzo (evita crosstalk ginocchio↔gamba).
    clausole = _clausole_testo_clinico(s)
    if len(clausole) > 1:
        patched = [
            applica_mappa_lateralita_a_riga(c.strip(), mappa)
            for c in clausole
            if c.strip()
        ]
        # Ricostruisci con lo stesso separatore usato in S.
        if re.search(r"\s+-\s+", s):
            return " - ".join(patched)
        return " ".join(patched)
    frasi = re.split(r"(?<=[.!?])\s+", s)
    if len(frasi) > 1:
        out = [
            applica_mappa_lateralita_a_riga(f.strip(), mappa)
            for f in frasi
            if f.strip()
        ]
        return " ".join(out)
    if "\n" in s:
        return "\n".join(
            applica_mappa_lateralita_a_riga(ln.strip(), mappa)
            for ln in s.splitlines()
            if ln.strip()
        )
    return applica_mappa_lateralita_a_riga(s, mappa)


_RX_CLAUSOLA_LAT_CORROTTA = re.compile(
    r"(?i)^\s*(?:dolore|fastidio)(?:\s*/\s*(?:dolore|fastidio))?\s+"
    r"al\s+(?:destro|destra|sinistro|sinistra|)\s*riferito\.?\s*$"
)
_RX_AL_LATO_SENZA_NOME = re.compile(
    r"(?i)\b(al|alla|del|della)\s+(destro|destra|sinistro|sinistra)\b"
)
_RX_AL_RIFERITO_VUOTO = re.compile(
    r"(?i)\b((?:dolore|fastidio)(?:\s*/\s*(?:dolore|fastidio))?)\s+al\s+riferito\b"
)


def scrub_frasi_lateralita_corrotte(
    testo: str,
    *,
    distretto_fallback: str = "ginocchio",
) -> str:
    """
    Ripara prosa S dove il patch lateralità ha mangiato il lemma anatomico
    (es. «Dolore / fastidio al destro riferito», «al riferito»).
    """
    s = str(testo or "").strip()
    if not s:
        return s
    parts = _clausole_testo_clinico(s) if re.search(r"\s+-\s+", s) else [s]
    if len(parts) <= 1 and "\n" in s:
        parts = [p.strip() for p in s.splitlines() if p.strip()]
    if not parts:
        parts = [s]
    dist = (distretto_fallback or "ginocchio").strip().lower() or "ginocchio"
    out: List[str] = []
    seen: set[str] = set()
    for part in parts:
        p = part.strip().lstrip("-•* ").strip()
        if not p:
            continue
        if _RX_CLAUSOLA_LAT_CORROTTA.match(p) or re.search(
            r"(?i)\bal\s+riferito\b", p
        ):
            m_lato = re.search(
                r"(?i)\b(destro|destra|sinistro|sinistra)\b", p
            )
            if m_lato:
                lat = _norm_lato(m_lato.group(1))
                adj = _aggettivo_lateralita(lat or "destra", dist)
                p = f"Dolore / fastidio al {dist} {adj} riferito"
            else:
                # Clausola vuota irreparabile → scarta.
                continue
        else:
            p = _RX_AL_LATO_SENZA_NOME.sub(
                lambda m: f"{m.group(1)} {dist} {m.group(2)}",
                p,
                count=1,
            )
            p = _RX_AL_RIFERITO_VUOTO.sub(
                rf"\1 al {dist} riferito",
                p,
                count=1,
            )
        key = re.sub(r"\s+", " ", p.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    if not out:
        return s
    if re.search(r"\s+-\s+", s):
        return " - ".join(out)
    if "\n" in s:
        return "\n".join(out)
    return " ".join(out)


_PLAN_LIST_FIELDS = (
    "raccomandazioni_immediate",
    "esami_consigliati",
    "esami_stratificati",
    "terapie_prescritte",
    "suggerimenti_terapeutici",
    "monitoraggio_followup",
)
_PLAN_STRING_FIELDS = ("monitoraggio",)


def _patch_valore_plan_ricorsivo(val: Any, mappa: Dict[str, str]) -> Any:
    if isinstance(val, str) and val.strip():
        if not any(_riga_contiene_distretto(val, d) for d in mappa):
            return val
        if " · " in val or " • " in val:
            sep = " · " if " · " in val else " • "
            parts = [p.strip() for p in val.split(sep) if p.strip()]
            return sep.join(
                _patch_prosa_con_mappa_lateralita(p, mappa) for p in parts
            )
        return _patch_prosa_con_mappa_lateralita(val, mappa)
    if isinstance(val, list):
        return [_patch_valore_plan_ricorsivo(x, mappa) for x in val]
    if isinstance(val, dict):
        return {k: _patch_valore_plan_ricorsivo(v, mappa) for k, v in val.items()}
    return val


def patch_plan_lateralita_confermata(
    plan: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Allinea sezione P (Plan) alla mappa distretto→lato confermata."""
    if not isinstance(plan, dict):
        return plan or {}
    mappa = mappa_lateralita_solo_confermata(
        step1_parsed, master=master, baseline_prev=baseline_prev
    )
    for dist, lato in _master_conferme_lateralita(master).items():
        mappa.setdefault(dist, lato)
    if not mappa:
        return plan
    out = dict(plan)
    for key in _PLAN_LIST_FIELDS:
        raw = out.get(key)
        if isinstance(raw, list):
            out[key] = [
                _patch_prosa_con_mappa_lateralita(str(x), mappa)
                for x in raw
                if str(x).strip()
            ]
    for key in _PLAN_STRING_FIELDS:
        raw = out.get(key)
        if isinstance(raw, str) and raw.strip():
            out[key] = _patch_valore_plan_ricorsivo(raw, mappa)
    pe = out.get("piano_evolutivo")
    if isinstance(pe, dict):
        out["piano_evolutivo"] = _patch_valore_plan_ricorsivo(dict(pe), mappa)
    return out


def _applica_lateralita_confermata_in_soap(
    soap: Dict[str, Any],
    *,
    distretto: str,
    lato: str,
    testo_canonico: str,
) -> bool:
    """Allinea S, A, O e P del SOAP al lato confermato dal terapista."""
    if not isinstance(soap, dict):
        return False
    lato_c = _norm_lato(lato)
    dist = (distretto or "").strip().lower()
    if not dist or not lato_c:
        return False
    mappa = {dist: lato_c}
    changed = False

    def _touch(old: str, new: str) -> str:
        nonlocal changed
        if new != old:
            changed = True
        return new

    sub = soap.get("subjective")
    if isinstance(sub, dict):
        sub = dict(sub)
        sc = str(sub.get("storia_clinica") or "")
        try:
            from core.anamnesi_step1_align import assicura_voce_anamnesi_baseline_in_storia

            new_sc = assicura_voce_anamnesi_baseline_in_storia(
                sc,
                distretto=dist,
                testo_canonico=testo_canonico,
                lato=lato_c,
            )
            sub["storia_clinica"] = _touch(sc, new_sc)
        except Exception:
            if dist in sc.lower():
                new_sc = _sostituisci_lateralita_in_testo(sc, dist, lato_c, testo_canonico)
                sub["storia_clinica"] = _touch(sc, new_sc)
        ds = str(sub.get("descrizione_sintomi") or "")
        if any(_riga_contiene_distretto(ds, d) for d in mappa):
            ds_new = _patch_prosa_con_mappa_lateralita(ds, mappa)
            ds_new = scrub_frasi_lateralita_corrotte(
                ds_new, distretto_fallback=dist if dist in _DISTRETTI_BILATERALI else "ginocchio"
            )
            if ds_new != ds:
                sub["descrizione_sintomi"] = _touch(ds, ds_new)
                sub["sintomi_riferiti_operatore"] = True
        elif ds.strip():
            ds_scrub = scrub_frasi_lateralita_corrotte(ds, distretto_fallback=dist)
            if ds_scrub != ds:
                sub["descrizione_sintomi"] = _touch(ds, ds_scrub)
                sub["sintomi_riferiti_operatore"] = True
        if str(sub.get("storia_clinica") or "") != str(
            (soap.get("subjective") or {}).get("storia_clinica") or ""
        ):
            sub["storia_clinica_operatore"] = True
        if changed or sub != soap.get("subjective"):
            soap["subjective"] = sub

    ass = soap.get("assessment")
    if isinstance(ass, dict):
        ass = dict(ass)
        pc = ass.get("problemi_clinici")
        if isinstance(pc, list):
            nuovi_pc: List[Any] = []
            for p in pc:
                if not isinstance(p, dict):
                    nuovi_pc.append(p)
                    continue
                row = dict(p)
                desc = str(row.get("descrizione") or "")
                if any(_riga_contiene_distretto(desc, d) for d in mappa):
                    row["descrizione"] = _touch(
                        desc, _patch_prosa_con_mappa_lateralita(desc, mappa)
                    )
                nuovi_pc.append(row)
            ass["problemi_clinici"] = nuovi_pc
        cat = ass.get("categorizzazione_sintomi")
        if isinstance(cat, dict):
            cat_out: Dict[str, List[str]] = {}
            for key in ("risolti", "persistenti", "nuovi"):
                cat_out[key] = [
                    _touch(str(x), _patch_prosa_con_mappa_lateralita(str(x), mappa))
                    for x in (cat.get(key) or [])
                    if str(x).strip()
                ]
            ass["categorizzazione_sintomi"] = cat_out
        vi = ass.get("valutazione_interpretativa")
        if isinstance(vi, dict):
            patched_vi = patch_valutazione_interpretativa_lateralita(dict(vi), mappa)
            if patched_vi != vi:
                ass["valutazione_interpretativa"] = patched_vi
                changed = True
        elif isinstance(vi, str) and vi.strip():
            ass["valutazione_interpretativa"] = _touch(
                vi, _patch_prosa_con_mappa_lateralita(vi, mappa)
            )
        trend = ass.get("trend_evolutivo")
        if isinstance(trend, str) and trend.strip():
            ass["trend_evolutivo"] = _touch(
                trend, _patch_prosa_con_mappa_lateralita(trend, mappa)
            )
        soap["assessment"] = ass

    obj = soap.get("objective")
    if isinstance(obj, dict):
        obj = dict(obj)
        for key in ("segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
            raw = obj.get(key)
            if isinstance(raw, str) and raw.strip():
                obj[key] = _touch(
                    raw, _patch_prosa_con_mappa_lateralita(raw, mappa)
                )
            elif isinstance(raw, list):
                obj[key] = [
                    _touch(str(x), _patch_prosa_con_mappa_lateralita(str(x), mappa))
                    for x in raw
                    if str(x).strip()
                ]
        oe = obj.get("osservazioni_esame")
        if isinstance(oe, list):
            obj["osservazioni_esame"] = [
                _touch(str(x), _patch_prosa_con_mappa_lateralita(str(x), mappa))
                for x in oe
                if str(x).strip()
            ]
        soap["objective"] = obj

    plan = soap.get("plan")
    if isinstance(plan, dict):
        patched_plan = patch_plan_lateralita_confermata(
            dict(plan),
            None,
            master={"conferme_lateralita": [{"distretto": dist, "lato": lato_c}]},
        )
        if patched_plan != plan:
            soap["plan"] = patched_plan
            changed = True

    return changed


def _applica_lateralita_confermata_in_codici(
    codici: List[Dict[str, Any]],
    *,
    distretto: str,
    lato: str,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Allinea righe codici SOAP al lato confermato."""
    lato_c = _norm_lato(lato)
    dist = (distretto or "").strip().lower()
    if not dist or not lato_c or not codici:
        return codici, False
    mappa = {dist: lato_c}
    changed = False
    out: List[Dict[str, Any]] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        row = dict(c)
        for key in ("condizione", "descrizione_codice", "descrizione", "testo", "motivazione"):
            raw = row.get(key)
            if not raw:
                continue
            nuovo = _patch_prosa_con_mappa_lateralita(str(raw), mappa)
            if nuovo != raw:
                row[key] = nuovo
                changed = True
        out.append(row)
    return out, changed


def propaga_lateralita_a_soap_paziente(
    db,
    paziente_id: str,
    *,
    distretto: str,
    lato: str,
    testo_canonico: str,
) -> int:
    """Aggiorna storia clinica, sintomi, assessment e O in tutte le analisi SOAP del paziente."""
    if not db or not paziente_id:
        return 0
    n = 0
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, analisi_soap, codici_icd FROM analisi "
                "WHERE paziente_id = ? AND analisi_soap IS NOT NULL",
                (paziente_id,),
            )
            rows = cur.fetchall()
            for aid, blob, cod_blob in rows:
                if not blob:
                    continue
                try:
                    soap = json.loads(blob) if isinstance(blob, str) else blob
                except (json.JSONDecodeError, TypeError):
                    continue
                if not isinstance(soap, dict):
                    continue
                changed = _applica_lateralita_confermata_in_soap(
                    soap,
                    distretto=distretto,
                    lato=lato,
                    testo_canonico=testo_canonico,
                )
                codici: List[Dict[str, Any]] = []
                if cod_blob:
                    try:
                        raw_c = json.loads(cod_blob) if isinstance(cod_blob, str) else cod_blob
                        if isinstance(raw_c, list):
                            codici = raw_c
                    except (json.JSONDecodeError, TypeError):
                        pass
                if codici:
                    codici, cod_changed = _applica_lateralita_confermata_in_codici(
                        codici, distretto=distretto, lato=lato
                    )
                    if cod_changed:
                        changed = True
                if not changed:
                    continue
                cur.execute(
                    "UPDATE analisi SET analisi_soap = ?, codici_icd = ? WHERE id = ?",
                    (
                        json.dumps(soap, ensure_ascii=False),
                        json.dumps(codici, ensure_ascii=False) if codici else cod_blob,
                        aid,
                    ),
                )
                n += 1
            conn.commit()
    except Exception:
        pass
    return n


def conferme_lateralita_per_prompt(master: Optional[Dict[str, Any]]) -> List[str]:
    """Righe da iniettare nel prompt / repository per colloqui successivi."""
    if not isinstance(master, dict):
        return []
    conf = master.get("conferme_lateralita") or []
    out: List[str] = []
    for c in conf:
        if isinstance(c, dict) and c.get("testo_canonico"):
            out.append(str(c["testo_canonico"]).strip())
    return out


def _distretti_gia_confermati(master: Optional[Dict[str, Any]]) -> set[str]:
    if not isinstance(master, dict):
        return set()
    out: set[str] = set()
    for c in master.get("conferme_lateralita") or []:
        if isinstance(c, dict) and c.get("distretto"):
            out.add(str(c["distretto"]).strip().lower())
    return out


def _rimuovi_lateralita_da_linea(line: str, distretto: str) -> str:
    d = re.escape(distretto)
    s = str(line or "")
    s = re.sub(
        rf"(?i)\b((?:al|alla|all['\u2019]|del|della|dell['\u2019]|la|il|lo|le|i|gli)\s+{d})\s+"
        rf"(?:destro|destra|sinistro|sinistra|dx|sx)\b",
        r"\1",
        s,
    )
    s = re.sub(
        rf"(?i)\b({d})\s+(?:destro|destra|sinistro|sinistra|dx|sx)\b",
        r"\1",
        s,
    )
    # Alias funzionali: «arto inferiore sinistro» → «arto inferiore».
    if (distretto or "").lower() == "gamba":
        s = re.sub(
            r"(?i)\b((?:arto|arti)\s+inferior[ei]|emisoma\s+inferiore)\s+"
            r"(?:destro|destra|sinistro|sinistra|dx|sx|bilaterale)\b",
            r"\1",
            s,
        )
    elif (distretto or "").lower() == "braccio":
        s = re.sub(
            r"(?i)\b((?:arto|arti)\s+superior[ei]|emisoma\s+superiore)\s+"
            r"(?:destro|destra|sinistro|sinistra|dx|sx|bilaterale)\b",
            r"\1",
            s,
        )
    # Modificatori tra ancora e lato (es. «coscia antero-laterale destra»).
    m = _ancora_match_distretto(s, distretto)
    if m:
        head, tail = s[: m.end()], s[m.end() :]
        tail_new = re.sub(
            r"(?i)^(\s+[\w-]+(?:\s+[\w-]+)*)\s+(?:destro|destra|sinistro|sinistra|dx|sx)\b",
            r"\1",
            tail,
            count=1,
        )
        if tail_new != tail:
            s = head + tail_new
    return re.sub(r"\s+", " ", s).strip()


_SEGNO_LATERALITA_INCERTA = "(lato?)"
SEGNO_LATERALITA_INCERTA = _SEGNO_LATERALITA_INCERTA
_RX_SEGNO_LAT_INCERTA = re.compile(r"\(lato\?\)|\(\?\)")
_RX_SEGNO_LAT_INCERTA_DOPO_ANCORA = re.compile(r"^\s*(?:\(lato\?\)|\(\?\))")


def _upgrade_segnale_lateralita_incerta_testo(s: str) -> str:
    """Allinea eventuali ``(?)`` legacy al canone ``(lato?)``."""
    return re.sub(r"\(\?\)", _SEGNO_LATERALITA_INCERTA, str(s or ""))


def _strip_lato_ph_se_lato_gia_presente(s: str) -> str:
    """
    Se il bullet ha già destro/sinistra/dx/sx → togli ``(lato?)`` / ``(?)``.
    Es.: «caviglia sinistra … (lato?)» → «caviglia sinistra …».
    """
    t = str(s or "")
    if not t or not _RX_SEGNO_LAT_INCERTA.search(t):
        return t
    if not lateralita_markers(t):
        return t
    cleaned = _RX_SEGNO_LAT_INCERTA.sub("", t)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip(" ,;")


def _ha_segnale_lateralita_incerta(s: str, distretto: str) -> bool:
    m = _ancora_match_distretto(s, distretto)
    if not m:
        return False
    return bool(_RX_SEGNO_LAT_INCERTA_DOPO_ANCORA.match((s or "")[m.end() :]))


def _rimuovi_segnale_incerta_distretto(s: str, distretto: str) -> str:
    """Rimuove ``(lato?)`` / legacy ``(?)`` subito dopo l'ancora del distretto."""
    m = _ancora_match_distretto(s, distretto)
    if not m:
        return s
    head, tail = s[: m.end()], s[m.end() :]
    tail = _RX_SEGNO_LAT_INCERTA_DOPO_ANCORA.sub(" ", tail, count=1)
    return re.sub(r"\s+", " ", (head + tail)).strip()


def _segna_lateralita_incerta(line: str, distretto: str) -> str:
    """
    Segna ``(lato?)`` sul distretto quando la lateralità non è attestata nel grezzo.
    Il terapista completa manualmente in modifica SOAP.
    """
    s = str(line or "").strip()
    if not s or not _riga_contiene_distretto(s, distretto):
        return s
    if _riga_anamnesi_stabile_senza_segnale_incerto(s):
        return _depura_segnale_incerto_da_anamnesi_stabile(s)
    # Lato già nel testo → mai accodare/lasciare (lato?)
    if lateralita_markers(s):
        return _strip_lato_ph_se_lato_gia_presente(s)
    if _ha_segnale_lateralita_incerta(s, distretto):
        return _upgrade_segnale_lateralita_incerta_testo(s)
    m = _ancora_match_distretto(s, distretto)
    if not m:
        return s
    return s[: m.end()] + f" {_SEGNO_LATERALITA_INCERTA}" + s[m.end() :]


def _rimuovi_lateralita_segnala_incerta(line: str, distretto: str) -> str:
    """Rimuove dx/sx non attestati e lascia ``(lato?)`` al posto del lato incerto."""
    s = _rimuovi_lateralita_da_linea(line, distretto)
    if not _riga_contiene_distretto(s, distretto) or lateralita_markers(s):
        return s
    if _RX_SEGNO_LAT_INCERTA.search(s):
        return _upgrade_segnale_lateralita_incerta_testo(s)
    m = _ancora_match_distretto(s, distretto)
    if not m:
        return s
    head = s[: m.end()]
    tail = s[m.end() :]
    # Dopo modificatori («coscia antero-laterale (lato?)») se presenti.
    m_mod = re.match(r"^(\s+[\w-]+(?:\s+[\w-]+)*)", tail)
    if m_mod:
        pos = m.end() + m_mod.end()
        return s[:pos] + f" {_SEGNO_LATERALITA_INCERTA}" + s[pos:]
    return s[: m.end()] + f" {_SEGNO_LATERALITA_INCERTA}" + tail


def _depura_segnale_incerto_da_anamnesi_stabile(line: str) -> str:
    """Rimuove ``(lato?)`` / ``(?)`` legacy su APR stabile ereditata."""
    s = str(line or "").strip()
    if not s or not _riga_anamnesi_stabile_senza_segnale_incerto(s):
        return s
    if not _RX_SEGNO_LAT_INCERTA.search(s):
        return s
    for dist in _distretti_nella_riga(s):
        s = _rimuovi_segnale_incerta_distretto(s, dist)
    return re.sub(r"\s+", " ", s).strip()


def _riga_contiene_distretto(testo: str, distretto: str) -> bool:
    low = (testo or "").lower()
    d = (distretto or "").lower()
    if d in ("coscia", "cosce"):
        return bool(re.search(r"(?i)\bcosci\w*\b", low))
    if d == "nervo ulnare":
        return bool(_RX_NERVO_ULNARE_DISTRETTO.search(low))
    # Alias clinico: scafoide → polso (stesso chiarimento / conferma).
    if d == "polso" and re.search(r"(?i)\bscafoide\b", low):
        return True
    if d == "iaca" and _RX_IACA.search(low):
        return True
    if d == "scapola" and _RX_SCAPOLA.search(low):
        return True
    if d == "gamba" and (
        d in low or _RX_ARTO_INFERIORE_FUNZ.search(low)
    ):
        return True
    if d == "braccio" and (
        d in low or _RX_ARTO_SUPERIORE_FUNZ.search(low)
    ):
        return True
    if d == "anca" and (
        d in low
        or (
            not _riga_esclusa_da_aggravamento_posturale(low)
            and (
                _RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(low)
                or _rotazione_tronco_funzionale(low)
            )
            and not re.search(r"(?i)\bmano\b", low)
        )
    ):
        return True
    return d in low


def lateralita_esplicita_paziente_sintomo_per_distretto(
    transcript: str,
    distretto: str,
    *,
    window: int = 40,
) -> Optional[str]:
    """
    Lateralità dichiarata dal paziente vicino al distretto (sintomi/motivo), esclusa sezione O.
    S-LAT-03: finestra stretta sul distretto, senza richiedere marker chirurgico.
    """
    if not distretto:
        return None
    narr = _estrai_narrativa_paziente(transcript)
    if not narr:
        return None
    dist = distretto.lower()
    _RX_COMANDO_TERAPISTA = re.compile(
        r"(?i)\b(?:devi|obiettivo\s*:|spingi|distendi|stendere|sempre\s+la\s+gamba|"
        r"trigger\s+(?:al\s+|sul\s+)?(?:ginocchio|gamba|anca)|"
        r"brava!?|esatto|lasciare\s+morbida|mobilit[aà]\s+ottima|"
        r"metti\s+(?:adesso\s+)?(?:la\s+)?mano|mano\s+sulla\s+spalla|"
        r"solleva\s+(?:il\s+)?braccio|resisti\s+(?:alla\s+)?(?:mia\s+)?pression)\b"
    )
    _RX_LAT_MARK = re.compile(
        r"(?i)\b(?:destr\w*|sinistr\w*|bilater\w*|\bdx\b|\bsx\b)\b"
    )
    _RX_SINTOMO_NEAR = re.compile(
        r"(?i)\b(?:dolor\w*|fastid\w*|male|limitaz\w*|rigid\w*|tendinos|cuffia)\b"
    )

    def _lat_tight_su_distretto(chunk: str) -> Optional[str]:
        """Lato più vicino a QUESTO distretto (non annullato da altro lato più lontano)."""
        if dist == "coscia":
            pats = (r"\bcosci\w*\b",)
        else:
            pats = (rf"\b{re.escape(dist)}\b",)
        # Nearest-side per occorrenza: «piede destro, … sinistro lombalgia» → destra
        sides = _lati_lemma_in_finestra_grezzo(chunk or "", pats, window=32)
        if len(sides) == 1:
            return next(iter(sides))
        if dist == "coscia":
            matches = list(re.finditer(r"(?i)\bcosci\w*\b", chunk or ""))
        else:
            matches = list(re.finditer(rf"(?i)\b{re.escape(dist)}\b", chunk or ""))
        if not matches:
            return None
        best: Optional[str] = None
        best_score = -1
        for m in matches:
            local_start = max(0, m.start() - 28)
            local = chunk[local_start : min(len(chunk), m.end() + 28)]
            # Token lato immediatamente dopo il lemma (più affidabile del window ampio)
            after = chunk[m.end() : m.end() + 24]
            mlat = re.match(
                r"(?i)^\s*(?:del\s+|della\s+)?(destro|destra|sinistro|sinistra|dx|sx)\b",
                after,
            )
            lat = _norm_lato_da_token(mlat.group(1)) if mlat else None
            if not lat:
                local_sides = _lati_lemma_in_finestra_grezzo(local, pats, window=28)
                if len(local_sides) == 1:
                    lat = next(iter(local_sides))
            if not lat:
                continue
            ctx = chunk[max(0, m.start() - 50) : min(len(chunk), m.end() + 50)]
            score = 2 if _RX_SINTOMO_NEAR.search(ctx) else 1
            # Bonus se il lato è adiacente al lemma
            if mlat:
                score += 2
            if score > best_score:
                best_score = score
                best = lat
        return best

    # Preferisci frasi con segnale sintomo; evita che un comando seduta successivo
    # («mano sulla spalla sinistra») sovrascriva «dolore alla spalla destra».
    found_sintomo: Optional[str] = None
    found_altro: Optional[str] = None
    for frase in _frasi_narrativa(narr):
        if _RX_COMANDO_TERAPISTA.search(frase) or _frase_esercizio_o_terapista(frase):
            continue
        if dist not in frase.lower() and not (dist == "coscia" and "cosci" in frase.lower()):
            continue
        lat = _lat_tight_su_distretto(frase)
        if not lat:
            continue
        if _RX_SINTOMO_NEAR.search(frase):
            found_sintomo = lat
            break
        if found_altro is None:
            found_altro = lat
    if found_sintomo:
        return found_sintomo
    if found_altro:
        return found_altro
    for m in re.finditer(r"(?i)\b(?:cosci\w*|%s)\b" % re.escape(dist), narr):
        tight = narr[max(0, m.start() - window) : min(len(narr), m.end() + window)]
        if _RX_SEZIONE_O.search(tight) or _frase_esercizio_o_terapista(tight):
            continue
        if _RX_COMANDO_TERAPISTA.search(tight):
            continue
        lat = _lat_tight_su_distretto(tight)
        if lat:
            return lat
    return None


# ---------------------------------------------------------------------------
# Lateralità generica anatomia + traumi/interventi (S-completezza, no LLM)
# ---------------------------------------------------------------------------

# (key, pattern_in_S, transcript_search_patterns, allow_compenso)
# Attacca dx/sx solo se univoco in finestra sul grezzo; mai inventare.
_LEMMI_LATERALITA_ANATOMIA_TRAUMA: Tuple[Tuple[str, str, Tuple[str, ...], bool], ...] = (
    ("ginocchio", r"ginocchi\w*", (r"ginocchi\w*",), True),
    ("anca", r"\banca\b", (r"\banca\b", r"coxartros\w*"), True),
    ("spalla", r"spall\w*", (r"spall\w*",), True),
    ("gomito", r"gomit\w*|epicondil\w*", (r"gomit\w*", r"epicondil\w*"), False),
    ("polso", r"\bpolso\b|\bpolsi\b", (r"\bpolso\b", r"\bpolsi\b", r"\bscafoide\b"), False),
    ("scafoide", r"\bscafoide\b", (r"\bscafoide\b", r"\bpolso\b"), False),
    ("radio", r"\bradio\b", (r"\bradio\b", r"epifisi\w*\s+(?:del\s+)?radio"), False),
    ("omero", r"\bomero\b|testa\s+dell['\u2019]?\s*omero", (r"\bomero\b", r"spaccatur\w*\s+(?:la\s+)?testa", r"incidente\s+con\s+la\s+macchina"), False),
    ("mano", r"\bmano\b|\bmani\b", (r"\bmano\b", r"\bmani\b"), False),
    ("caviglia", r"cavigli\w*", (r"cavigli\w*",), False),
    ("piede", r"\bpiede\b|\bpiedi\b", (r"\bpiede\b", r"\bpiedi\b"), False),
    ("alluce", r"alluc\w*", (r"alluc\w*",), False),
    ("femore", r"femor\w*", (r"femor\w*",), True),
    ("avambraccio", r"avambracc\w*", (r"avambracc\w*",), False),
    ("braccio", r"\bbracc\w*", (r"\bbracc\w*",), False),
    ("gamba", r"\bgamba\b|\bgambe\b", (r"\bgamba\b", r"\bgambe\b"), True),
    ("coscia", r"cosci\w*", (r"cosci\w*",), True),
    ("polpaccio", r"polpacc\w*", (r"polpacc\w*",), False),
    ("stinco", r"\bstinc\w*", (r"\bstinc\w*",), False),
    ("scapola", r"scapol\w*", (r"scapol\w*",), False),
    ("collo", r"\bcollo\b", (r"\bcollo\b",), False),
    ("cervicale", r"cervical\w*", (r"cervical\w*",), False),
    ("cranio", r"crani\w*|trauma\s+cranic\w*", (r"crani\w*", r"trauma\s+cranic\w*"), False),
)

# ASR spesso spezza «spalla destra»: lato su tendini/operazione/mano operata, non sul lemma spalla.
# Solo cue con lato **prima** del marker chirurgico (un lato *dopo* i tendini cattura sintomi altri, es. parestesia).
_RX_LAT_SPALLA_CHIR_CUES: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)(?:a\s+)?(?P<l>destr[oaie]|sinistr[oaie]|\bdx\b|\bsx\b)\b"
        r".{0,160}(?:distaccat\w*\s+(?:i\s+)?tendini|tendini\s+distacc|"
        r"operazion\w*.{0,50}tendin|ricostruzion\w*.{0,50}tendin|"
        r"(?:intervent|operat)\w*.{0,40}tendin)",
        re.DOTALL,
    ),
    re.compile(
        r"(?i)\bmano\s+(?P<l>destr[oaie]|sinistr[oaie])\b.{0,90}"
        r"operat\w*.{0,50}tendin",
        re.DOTALL,
    ),
    re.compile(
        r"(?i)(?:spall\w*\s+(?:per\s+)?(?:distacco|ricostruzion|tendin)|"
        r"tendin\w*\s+(?:della\s+)?spall\w*)"
        r".{0,40}(?P<l>destr[oaie]|sinistr[oaie]|\bdx\b|\bsx\b)\b",
        re.DOTALL,
    ),
    re.compile(
        r"(?i)(?P<l>destr[oaie]|sinistr[oaie]|\bdx\b|\bsx\b)\b.{0,40}"
        r"(?:spall\w*\s+(?:per\s+)?(?:distacco|ricostruzion|tendin)|"
        r"tendin\w*\s+(?:della\s+)?spall\w*)",
        re.DOTALL,
    ),
)

_RX_PARESTESIA_TOKEN = re.compile(
    r"(?i)(?:addorment|parestes|formicol|intorpid)\w*"
)
_RX_MANO_NEAR_PAREST = re.compile(
    r"(?i)(?:addorment\w*\s+la\s+mano|mano.{0,30}(?:addorment|parestes|formicol|intorpid)|"
    r"(?:addorment|parestes|formicol|intorpid)\w*.{0,30}mano)"
)


def lateralita_spalla_chirurgica_da_grezzo(transcript: str) -> Optional[str]:
    """
    Lato univoco per spalla / ricostruzione tendini arto superiore.

    Quando l'ASR non co-locaziona «spalla»+dx/sx ma attesta il lato su
    tendini distaccati / operazione / «mano X operata sui tendini».
    Corpus-general; ritorna None se bilaterale o assente.
    """
    tr = str(transcript or "")
    if not tr:
        return None
    sides: set[str] = set()
    for rx in _RX_LAT_SPALLA_CHIR_CUES:
        for m in rx.finditer(tr):
            lat = _norm_lato_da_token(m.group("l") or "")
            if lat in ("destra", "sinistra"):
                sides.add(lat)
    if len(sides) == 1:
        return next(iter(sides))
    return None


def lateralita_parestesia_mano_da_grezzo(transcript: str) -> Optional[str]:
    """
    Lato univoco per parestesia/addormentamento mano (non comandi terapia «Mano destra»).

    Usa il lato **più vicino** prima del token parestesia (evita «a destra … a sinistra
    … addormentava» che catturerebbe destra con una finestra ampia).
    """
    tr = str(transcript or "")
    if not tr or not _RX_MANO_NEAR_PAREST.search(tr):
        return None
    sides: set[str] = set()
    for m in _RX_PARESTESIA_TOKEN.finditer(tr):
        local = tr[max(0, m.start() - 30) : min(len(tr), m.end() + 40)]
        if not re.search(r"(?i)\bmano\b", local) and not re.search(
            r"(?i)addorment\w*\s+la\s+mano", tr[max(0, m.start() - 5) : m.end() + 25]
        ):
            continue
        win = tr[max(0, m.start() - 70) : m.start()]
        lati = list(_RX_LATO_TOKEN.finditer(win))
        if not lati:
            continue
        lat = _norm_lato_da_token(lati[-1].group("lato") or "")
        if lat in ("destra", "sinistra"):
            sides.add(lat)
    if len(sides) == 1:
        return next(iter(sides))
    return None


def lateralita_clinica_da_contesto_arto_grezzo(
    transcript: str,
    distretto: str,
) -> Optional[str]:
    """
    Lato clinicamente univoco da contesto stesso-arto (chirurgia tendini / parestesia),
    anche se lemma e lato non sono adiacenti. Usato da dichiarazione paziente + depura.
    """
    dist = (distretto or "").strip().lower()
    if dist == "spalla":
        return lateralita_spalla_chirurgica_da_grezzo(transcript)
    if dist == "mano":
        return lateralita_parestesia_mano_da_grezzo(transcript)
    return None

_RX_LATO_TOKEN = re.compile(
    r"(?i)\b(?P<lato>destr[oaie]|sinistr[oaie]|\bdx\b|\bsx\b)\b"
)
_RX_ALTRO_ANATOMIA_LAT = re.compile(
    r"(?i)\b(?:"
    r"ginocchi\w*|anca|anche|spall\w*|gomit\w*|polso|polsi|scafoide|radio|"
    r"omer\w*|mano|mani|cavigli\w*|piede|piedi|alluc\w*|femor\w*|avambracc\w*|"
    r"bracc\w*|gamba|gambe|cosci\w*|polpacc\w*|stinc\w*|scapol\w*|"
    r"collo|cervical\w*|crani\w*"
    r")\b"
)
_RX_EVENTO_TRAUMA_CHIR = re.compile(
    r"(?i)\b(?:"
    r"traum\w*|frattur\w*|distacc\w*|spaccatur\w*|contusion\w*|lussaz\w*|"
    r"incident\w*|cadut\w*|operat\w*|intervent\w*|protes\w*|artroprotes\w*|"
    r"artroscop\w*|ricostruzion\w*|epifisi\w*|lesion\w*"
    r")\b"
)


def _norm_lato_da_token(raw: str) -> Optional[str]:
    t = (raw or "").strip().lower()
    if t.startswith("destr") or t == "dx":
        return "destra"
    if t.startswith("sinistr") or t == "sx":
        return "sinistra"
    return _norm_lato(t)


def _lati_lemma_in_finestra_grezzo(
    transcript: str,
    search_patterns: Tuple[str, ...],
    *,
    window: int = 60,
) -> set[str]:
    """
    Insieme di lati (destra/sinistra) attestati in finestra sui pattern.

    Per ogni occorrenza del lemma prende solo il lato **più vicino** (entro
    ``window``), non tutti i marker nella finestra. Evita che
    «piede destro, quello sinistro lombalgia» annulli destra.
    """
    narr = str(transcript or "")
    sides: set[str] = set()
    if not narr or not search_patterns:
        return sides
    for pat in search_patterns:
        try:
            rx = re.compile(pat, re.I)
        except re.error:
            continue
        for m in rx.finditer(narr):
            a = max(0, m.start() - window)
            b = min(len(narr), m.end() + window)
            chunk = narr[a:b]
            if _RX_COMPENSO_LATO.search(chunk):
                continue
            if _frase_esercizio_o_terapista(chunk):
                continue
            mid_self = (m.start() + m.end()) // 2
            best_lat: Optional[str] = None
            best_dist = 10**9
            for lm in _RX_LATO_TOKEN.finditer(chunk):
                abs_lat = a + lm.start()
                other_closer = False
                for om in _RX_ALTRO_ANATOMIA_LAT.finditer(chunk):
                    abs_other = a + om.start()
                    if abs_other == m.start():
                        continue
                    if om.start() == m.start() - a and om.end() == m.end() - a:
                        continue
                    mid_other = abs_other + (om.end() - om.start()) // 2
                    if abs(abs_lat - mid_other) + 2 < abs(abs_lat - mid_self):
                        other_closer = True
                        break
                if other_closer:
                    continue
                lat = _norm_lato_da_token(lm.group("lato"))
                if lat not in ("destra", "sinistra"):
                    continue
                dist = abs(abs_lat - mid_self)
                if dist < best_dist:
                    best_dist = dist
                    best_lat = lat
            if best_lat:
                sides.add(best_lat)
    return sides


def lateralita_lemma_in_finestra_grezzo(
    transcript: str,
    search_patterns: Tuple[str, ...],
    *,
    window: int = 60,
) -> Optional[str]:
    """
    Lato univoco (destra|sinistra) entro ``window`` char da un lemma anatomico
    nel grezzo. Se compaiono entrambi i lati o nessuno → None (non inventa).
    Ignora marker di compenso («compensare sulla destra»).
    """
    sides = _lati_lemma_in_finestra_grezzo(
        transcript, search_patterns, window=window
    )
    if len(sides) == 1:
        return next(iter(sides))
    return None


def _lemma_gia_con_lato(text: str, match: re.Match) -> bool:
    """True se subito prima/dopo l'ancora c'è già un aggettivo di lato."""
    s = text or ""
    after = s[match.end() : match.end() + 28]
    if re.match(
        r"(?i)^\s*(?:destro|destra|sinistro|sinistra|dx|sx|bilaterale)\b",
        after,
    ):
        return True
    before = s[max(0, match.start() - 28) : match.start()]
    if re.search(
        r"(?i)\b(?:destro|destra|sinistro|sinistra|dx|sx)\s*$",
        before,
    ):
        return True
    if re.search(
        r"(?i)\b(?:al|alla|del|della|dell['\u2019])\s+(?:destro|destra|sinistro|sinistra)\b",
        s[match.start() : match.end() + 40],
    ):
        return True
    return False


def _inietta_lato_su_match(text: str, match: re.Match, lemma_key: str, lato: str) -> str:
    """Inserisce l'aggettivo di lato subito dopo l'ancora matchata."""
    adj = _aggettivo_lateralita(lato, lemma_key)
    if lemma_key == "cervicale":
        # «cervicale destro/sinistro» (lato del rachide)
        adj = (
            "destro"
            if (_norm_lato(lato) or lato or "").startswith("destr")
            else "sinistro"
        )
    return text[: match.end()] + f" {adj}" + text[match.end() :]


def assicura_lateralita_anatomia_e_traumi_da_grezzo(
    text: str,
    transcript: str,
    *,
    window: int = 60,
) -> str:
    """
    Per ogni lemma anatomico/trauma in S senza lato, attacca dx/sx solo se il
    grezzo lo attesta in finestra (o via compenso controlaterale certo).

    Copre sedi (polso, scafoide, omero, anca, gomito, spalla, …) ed eventi
    («frattura X», «trauma X», «protesi X», «incidente … sede»). No LLM.
    """
    s = str(text or "")
    tr = str(transcript or "")
    if not s or not tr:
        return s

    # Eventi trauma/chirurgia: ASR spezza lato e sede → finestra più ampia.
    win_eff = max(int(window or 60), 140) if _RX_EVENTO_TRAUMA_CHIR.search(s) else int(
        window or 60
    )

    lemmi = sorted(
        _LEMMI_LATERALITA_ANATOMIA_TRAUMA,
        key=lambda t: len(t[1]),
        reverse=True,
    )

    for key, pat, search_pats, allow_compenso in lemmi:
        try:
            rx = re.compile(rf"(?i)(?:{pat})")
        except re.error:
            continue
        targets: List[re.Match] = []
        for m in rx.finditer(s):
            if _lemma_gia_con_lato(s, m):
                continue
            if key in ("cranio", "collo", "cervicale"):
                local = s[max(0, m.start() - 40) : min(len(s), m.end() + 40)]
                if key == "cranio" and not _RX_EVENTO_TRAUMA_CHIR.search(local):
                    if not re.search(r"(?i)traum|frattur|incident", m.group(0)):
                        continue
            targets.append(m)
        if not targets:
            continue

        sides = _lati_lemma_in_finestra_grezzo(tr, search_pats, window=win_eff)
        if len(sides) > 1:
            # Bilaterale ambiguo sul lemma grezzo: prova cue specifici (non inventare).
            lat = None
            if key == "spalla":
                lat = lateralita_spalla_chirurgica_da_grezzo(tr)
            elif key == "mano":
                lat = lateralita_parestesia_mano_da_grezzo(tr)
            if not lat:
                continue
        else:
            lat = next(iter(sides)) if len(sides) == 1 else None
        if not lat and allow_compenso:
            try:
                lat = lateralita_da_compenso_controlaterale(tr, key)
            except Exception:
                lat = None
        if not lat:
            try:
                if key in _DISTRETTI_LAT_ANAMNESI or key in (
                    "ginocchio",
                    "anca",
                    "spalla",
                    "omero",
                    "gomito",
                    "polso",
                ):
                    lat = lateralita_esplicita_paziente_per_distretto(tr, key)
                if not lat and key in _DISTRETTI_LAT_SINTOMO | {
                    "ginocchio",
                    "spalla",
                    "anca",
                }:
                    lat = lateralita_esplicita_paziente_sintomo_per_distretto(tr, key)
            except Exception:
                pass
        if not lat and key == "spalla":
            lat = lateralita_spalla_chirurgica_da_grezzo(tr)
        if not lat and key == "mano":
            lat = lateralita_parestesia_mano_da_grezzo(tr)
        if not lat or lat == "bilaterale":
            continue

        for m in reversed(targets):
            if m.end() > len(s):
                continue
            if not rx.match(s, m.start()):
                continue
            if _lemma_gia_con_lato(s, m):
                continue
            # Se c'è già «(lato?)» dopo il lemma, toglilo prima di iniettare il lato reale
            tail = s[m.end() :]
            tail2 = re.sub(r"^\s*\((?:lato\s*\?|\?)\)", "", tail, count=1, flags=re.I)
            if tail2 != tail:
                s = s[: m.end()] + tail2
            s = _inietta_lato_su_match(s, m, key, lat)
    # Mai lasciare «sinistra (lato?)» / «destro (lato?)»
    return _strip_lato_ph_se_lato_gia_presente(s)


def _lateralita_da_righe_step1(step1_parsed: Dict[str, Any]) -> Dict[str, str]:
    """Lateralità già presenti nelle righe Step 1 (sintomi/anamnesi)."""
    out: Dict[str, str] = {}
    if not isinstance(step1_parsed, dict):
        return out
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return out
    for key in _ESTRATTO_ARRAY_LAT_KEYS:
        for raw in estr.get(key) or []:
            line = str(raw or "").strip()
            if not line:
                continue
            dist = _distretto_in_frase(line)
            if not dist:
                continue
            lat = _lat_da_markers(lateralita_markers(line))
            if lat:
                out[dist] = lat
    return out


def _distretti_lateralita_pending(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    ctx: Optional[_LateralitaCtx] = None,
) -> set[str]:
    """Distretti per cui la lateralità non va applicata finché non confermata."""
    if ctx is not None:
        return set(ctx.pending_raw())
    pending: set[str] = set()
    if isinstance(step1_parsed, dict):
        for ch in step1_parsed.get("chiarimenti_lateralita") or []:
            if not isinstance(ch, dict):
                continue
            if str(ch.get("stato") or "").strip().lower() != "pending":
                continue
            d = str(ch.get("distretto") or "").strip().lower()
            if d:
                pending.add(d)
    if transcript.strip() and isinstance(step1_parsed, dict):
        for ch in rileva_chiarimenti_lateralita(step1_parsed, transcript=transcript):
            d = str(ch.get("distretto") or "").strip().lower()
            if not d:
                continue
            if ch.get("lateralita_paziente"):
                continue
            pending.add(d)
    return pending


_ARTO_COLLEGATI: Dict[str, Tuple[str, ...]] = {
    "ginocchio": ("gamba", "coscia", "polpaccio", "stinco", "piede", "caviglia"),
    "anca": ("coscia", "gamba", "femore", "ginocchio"),
    "femore": ("coscia", "gamba", "ginocchio"),
    "coscia": ("gamba", "ginocchio", "polpaccio", "anca"),
    "caviglia": ("piede", "gamba", "polpaccio", "stinco", "ginocchio"),
    "piede": ("caviglia", "gamba", "polpaccio", "stinco"),
    "spalla": ("braccio", "omero", "avambraccio", "gomito"),
    "gomito": ("avambraccio", "braccio", "polso", "mano"),
    "polso": ("mano", "avambraccio"),
}


def _espandi_pending_per_arto(pending: set[str]) -> set[str]:
    """Se il ginocchio è pending, non inferire destra/sinistra su gamba/coscia ecc."""
    out = set(pending)
    for d in list(pending):
        for linked in _ARTO_COLLEGATI.get(d, ()):
            out.add(linked)
    return out


def depura_lateralita_inferita_estratto(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    ctx: Optional[_LateralitaCtx] = None,
) -> int:
    """
    Rimuove lateralità inferita (LLM / ROM / propagazione) da tutti gli array Step 1
    quando il paziente non l'ha esplicitata o il distretto è in chiarimento pending.
    """
    if not isinstance(step1_parsed, dict):
        return 0
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return 0
    if ctx is not None:
        pending = ctx.pending_espanso()
        t_paz = ctx.transcript_paziente
        mappa_confermata = mappa_lateralita_confermata(
            step1_parsed,
            transcript=transcript,
            master=ctx.master,
            baseline_prev=ctx.baseline_prev,
            espandi_arto=False,
            ctx=ctx,
        )
    else:
        pending = _espandi_pending_per_arto(
            _distretti_lateralita_pending(step1_parsed, transcript=transcript)
        )
        t_paz = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
        mappa_confermata = mappa_lateralita_confermata(
            step1_parsed, transcript=transcript, espandi_arto=False
        )
    n = 0
    for key in _ESTRATTO_LAT_KEYS:
        raw = estr.get(key)
        if not isinstance(raw, list):
            continue
        out: List[str] = []
        for line in raw:
            ln = str(line or "").strip()
            if not ln:
                continue
            original = ln
            for dist in _distretti_nella_riga(ln):
                if dist not in _DISTRETTI_BILATERALI:
                    continue
                is_int = bool(
                    _RX_INTERVENTO.search(ln) or _RX_TRAUMA_ANAMNESI.search(ln)
                ) or key == "anamnesi_patologica_remota"
                contesto_lat = "anamnesi" if is_int else "sintomo_o_anam"
                if ctx is not None:
                    lat_p = ctx.lat_paziente(dist, contesto=contesto_lat)
                else:
                    lat_p = _lateralita_dichiarata_paziente_distretto(
                        t_paz,
                        dist,
                        step1_parsed=step1_parsed,
                        transcript_paziente=t_paz,
                        contesto=contesto_lat,
                    )
                if lat_p:
                    if not lateralita_markers(ln):
                        if is_int or re.search(
                            rf"(?i)\b{re.escape(dist)}\b.*\b(?:dolorin\w*|fastid\w*|dolor\w*|residu\w*)\b",
                            ln,
                        ):
                            ln = applica_lateralita_confermata_a_riga(
                                ln, dist, lat_p, integra_se_assente=True
                            )
                        continue
                    lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                        lateralita_markers(ln)
                    )
                    if lat_line and _norm_lato(lat_line) != _norm_lato(lat_p):
                        ln = applica_lateralita_confermata_a_riga(
                            ln, dist, lat_p, integra_se_assente=False
                        )
                    continue
                if not lateralita_markers(ln):
                    continue
                if mappa_confermata.get(dist):
                    continue
                if dist in pending:
                    ln = _rimuovi_lateralita_da_linea(ln, dist)
                    continue
                ln = _rimuovi_lateralita_da_linea(ln, dist)
            if ln != original:
                n += 1
            if ln:
                out.append(ln)
        estr[key] = out
    return n


def _bundle_depura_lateralita_prosa_s(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
) -> Dict[str, Any]:
    """Cache per ``depura_lateralita_in_prosa_s`` (evita rilevazioni ripetute in pipeline)."""
    cache_key = "_depura_lat_prosa_s_bundle"
    if isinstance(step1_parsed, dict) and isinstance(step1_parsed.get(cache_key), dict):
        return step1_parsed[cache_key]
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    bundle = {
        "t": t,
        "ctx": build_lateralita_ctx(step1_parsed, transcript=transcript),
        "mappa_esatta": mappa_lateralita_confermata(
            step1_parsed, transcript=transcript, espandi_arto=False
        ),
        "chiusi": _distretti_lateralita_chiusa_ufficiale(step1_parsed),
        "pending": _espandi_pending_per_arto(
            _distretti_lateralita_pending(step1_parsed, transcript=transcript)
        ),
    }
    if isinstance(step1_parsed, dict):
        step1_parsed[cache_key] = bundle
    return bundle


def depura_lateralita_in_prosa_s(
    testo: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
) -> str:
    """
    In ``descrizione_sintomi``: lateralità solo se confermata o dichiarata/clinicamente
    univoca dal grezzo (S-LAT-04), incluso contesto stesso-arto (tendini→spalla,
    parestesia→mano). Rimuove dx/sx arbitrari su distretti pending o non supportati.
    """
    s = str(testo or "").strip()
    if not s:
        return s
    # Elenco lead+bullet / multi-riga: depura riga per riga senza ricompattare newline.
    if "\n" in s and re.search(r"(?m)^[-*•]\s+\S", s):
        out_lines: List[str] = []
        for raw_ln in s.splitlines():
            if not raw_ln.strip():
                out_lines.append("")
                continue
            prefix_bullet = bool(re.match(r"^[-*•]\s+", raw_ln.strip()))
            core = re.sub(r"^[-*•]\s+", "", raw_ln.strip())
            fixed = depura_lateralita_in_prosa_s(
                core,
                step1_parsed,
                transcript=transcript,
            )
            fixed = re.sub(r"\s+", " ", str(fixed or "").strip())
            if prefix_bullet:
                fixed = f"- {fixed.lstrip('-•* ').strip()}"
            out_lines.append(fixed)
        cleaned: List[str] = []
        blank = 0
        for ln in out_lines:
            if not ln.strip():
                blank += 1
                if blank <= 1:
                    cleaned.append("")
            else:
                blank = 0
                cleaned.append(ln)
        return "\n".join(cleaned).strip()

    bundle = _bundle_depura_lateralita_prosa_s(step1_parsed, transcript=transcript)
    mappa_esatta = bundle["mappa_esatta"]
    chiusi = bundle["chiusi"]
    pending = bundle["pending"]
    frasi: List[str] = []
    for frase in re.split(r"(?<=[.!?])\s+", s):
        ln = frase.strip()
        if not ln:
            continue
        ln = _depura_segnale_incerto_da_anamnesi_stabile(ln)
        # Ripara spezzatura da dedup etichetta: «Ginocchio: … al operato»
        if re.match(r"(?i)^ginocchio\s*:", ln):
            ln = re.sub(
                r"(?i)\b(al|alla|del|della|dell['\u2019])\s+operat",
                r"\1 ginocchio operato",
                ln,
            )
        for dist in _distretti_nella_riga(ln):
            # ``(lato?)``: risolvi con Step1+grezzo / lato paziente (anti-shrink)
            if _ha_segnale_lateralita_incerta(ln, dist):
                lat_fix = (
                    mappa_esatta.get(dist)
                    or _lateralita_step1_confermata_grezzo(
                        step1_parsed, dist, transcript=transcript
                    )
                    or bundle["ctx"].lat_paziente(dist, contesto="sintomo")
                    or bundle["ctx"].lat_paziente(dist)
                )
                if lat_fix:
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lat_fix, integra_se_assente=True
                    )
                    continue
            if dist in mappa_esatta:
                # Allinea al lato noto (confermato / dichiarato), non saltare se conflitto
                lato_m = mappa_esatta[dist]
                lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                    lateralita_markers(ln)
                )
                if lat_line and _norm_lato(lat_line) != _norm_lato(lato_m):
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lato_m, integra_se_assente=True
                    )
                continue
            lat_paz = bundle["ctx"].lat_paziente(dist)
            if lat_paz and lateralita_markers(ln):
                lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                    lateralita_markers(ln)
                )
                if lat_line and _norm_lato(lat_line) != _norm_lato(lat_paz):
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lat_paz, integra_se_assente=False
                    )
                continue
            if lat_paz and not lateralita_markers(ln):
                # Lato noto (esplicito o da compenso controlaterale) ma assente in prosa:
                # integra su intervento/sintomo del distretto (evita «ginocchio operato» senza lato).
                if re.search(
                    rf"(?i)\b{re.escape(dist)}\b.*\b(?:operat\w*|intervent\w*|protes\w*|"
                    rf"dolorin\w*|fastid\w*|dolor\w*|residu\w*)\b|"
                    rf"\b(?:operat\w*|intervent\w*)\b.*\b{re.escape(dist)}\b",
                    ln,
                ) or (
                    dist == "ginocchio"
                    and re.search(r"(?i)\b(?:operat\w*|intervent\w*|LCA|menisc)", ln)
                ):
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lat_paz, integra_se_assente=True
                    )
                continue
            if (
                dist in _DISTRETTI_LAT_SINTOMO
                and chiusi & _ARTO_ANCORE_PROPAGAZIONE
                and dist not in chiusi
                and lateralita_markers(ln)
                and not lat_paz
            ):
                ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
                continue
            # Laterality in prose without patient declaration / confirmation /
            # same-limb clinical cue in grezzo → strip (legacy SOAP invents lato from exam).
            if (
                dist in _DISTRETTI_BILATERALI
                and lateralita_markers(ln)
                and not lat_paz
                and dist not in mappa_esatta
            ):
                # Non togliere il lato di compenso («compensare sulla gamba destra»).
                if re.search(r"(?i)\bcompens\w*", ln) and dist in (
                    "gamba",
                    "ginocchio",
                    "coscia",
                ):
                    continue
                # Ultima rete: contesto stesso-arto nel grezzo (anche se lat_paz cache miss).
                if lateralita_clinica_da_contesto_arto_grezzo(
                    bundle.get("t") or transcript or "", dist
                ):
                    continue
                ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
                continue
            # Solo distretti **pending** (non espansi ad arto): non strippare gamba/coscia
            # se il paziente ha dichiarato dx/sx su ADL lombare (accavallare, calzini).
            if dist in pending and lateralita_markers(ln) and not lat_paz:
                if re.search(r"(?i)\bcompens\w*", ln) and dist in (
                    "gamba",
                    "ginocchio",
                    "coscia",
                ):
                    continue
                # Pending espanso: non cancellare lateralità su segmenti collegati
                # se la riga non parla del distretto ancora (ginocchio) ma di ADL.
                pending_raw = bundle["ctx"].pending_raw() if hasattr(bundle["ctx"], "pending_raw") else pending
                if dist not in pending_raw and dist in _DISTRETTI_LAT_SINTOMO:
                    continue
                ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
            elif (
                dist in pending
                and dist in _DISTRETTI_BILATERALI
                and _riga_contiene_distretto(ln, dist)
                and not lat_paz
                and dist not in mappa_esatta
                and not lateralita_markers(ln)
            ):
                if _riga_anamnesi_stabile_senza_segnale_incerto(ln):
                    continue
                pending_raw = (
                    bundle["ctx"].pending_raw()
                    if hasattr(bundle["ctx"], "pending_raw")
                    else pending
                )
                if dist in pending_raw:
                    ln = _segna_lateralita_incerta(ln, dist)
        # Gemini a volte scrive «sinistra (lato?)»: togli il placeholder ridondante
        ln = _strip_lato_ph_se_lato_gia_presente(ln)
        frasi.append(ln)
    out = ". ".join(x.rstrip(".") for x in frasi if x)
    return _ensure_dot_prosa(out) if out else ""


def depura_lateralita_propagata_arto_su_estratto(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
) -> int:
    """
    Rimuove lateralità ereditata da ancora arto (ginocchio/anca…) su segmenti
    sintomatici (gamba, coscia…) negli array Step 1, preservando la voce paziente.
    """
    if not isinstance(step1_parsed, dict):
        return 0
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return 0
    chiusi = _distretti_lateralita_chiusa_ufficiale(step1_parsed)
    if not chiusi & _ARTO_ANCORE_PROPAGAZIONE:
        return 0
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    n = 0
    for key in (
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
    ):
        raw = estr.get(key)
        if not isinstance(raw, list):
            continue
        out: List[str] = []
        for line in raw:
            ln = str(line or "").strip()
            if not ln:
                continue
            original = ln
            for dist in _distretti_nella_riga(ln):
                if dist not in _DISTRETTI_LAT_SINTOMO or dist in chiusi:
                    continue
                if not lateralita_markers(ln):
                    continue
                lat_paz = _lateralita_dichiarata_paziente_distretto(
                    t, dist, step1_parsed=step1_parsed
                )
                if lat_paz:
                    lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                        lateralita_markers(ln)
                    )
                    if lat_line and _norm_lato(lat_line) != _norm_lato(lat_paz):
                        ln = applica_lateralita_confermata_a_riga(
                            ln, dist, lat_paz, integra_se_assente=False
                        )
                else:
                    ln = _rimuovi_lateralita_da_linea(ln, dist)
            if ln != original:
                n += 1
            if ln:
                out.append(ln)
        estr[key] = out
    return n


def ripara_sintomi_riferiti_dopo_lateralita(
    subjective: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], bool, bool]:
    """
    Ripara ``descrizione_sintomi`` dopo propagazione lateralità eccessiva
    (es. ginocchio sinistro confermato → gamba destra da lombalgia resta destra).

    **Non** ricompila il racconto da Step 1: altrimenti si perdono frasi già in SOAP
    (es. ginocchio operato come fastidio secondario) assenti negli array strutturati.

    Ritorna ``(subjective, step1_parsed, changed_subjective, changed_step1)``.
    """
    if not isinstance(subjective, dict):
        return subjective or {}, step1_parsed, False, False
    sub = dict(subjective)
    ds_old = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds_old and not isinstance(step1_parsed, dict):
        return sub, step1_parsed, False, False
    operatore = bool(sub.get("sintomi_riferiti_operatore"))
    storia_lock = bool(sub.get("storia_clinica_operatore"))
    changed_step1 = False
    if isinstance(step1_parsed, dict):
        if depura_lateralita_propagata_arto_su_estratto(step1_parsed, transcript=transcript):
            changed_step1 = True
    # Sempre ripara frasi «al destro riferito» / «al riferito» (corruzione patch).
    if ds_old:
        ds_scrub = scrub_frasi_lateralita_corrotte(ds_old)
        if ds_scrub.strip() != ds_old:
            sub["descrizione_sintomi"] = ds_scrub
            ds_old = ds_scrub
            # Lock operatore / post-conferma: non toccare oltre la prosa S (solo Step 1 sopra).
            if operatore or storia_lock:
                return sub, step1_parsed, True, changed_step1
    # Lock operatore / post-conferma: non toccare la prosa S (solo Step 1 sopra).
    if operatore or storia_lock:
        return sub, step1_parsed, False, changed_step1
    if not ds_old:
        return sub, step1_parsed, False, changed_step1
    # Solo patch chirurgica della lateralità sul testo esistente (niente ricompilazione).
    ds_new = depura_lateralita_in_prosa_s(ds_old, step1_parsed, transcript=transcript)
    ds_new = scrub_frasi_lateralita_corrotte(ds_new)
    if ds_new.strip() != str(sub.get("descrizione_sintomi") or "").strip():
        sub["descrizione_sintomi"] = ds_new
        return sub, step1_parsed, True, changed_step1
    return sub, step1_parsed, False, changed_step1


def _ensure_dot_prosa(s: str) -> str:
    t = (s or "").strip()
    if t and t[-1] not in ".!?":
        return t + "."
    return t


def mappa_lateralita_confermata(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    espandi_arto: bool = True,
    ctx: Optional[_LateralitaCtx] = None,
    paziente_contesto: str = "auto",
) -> Dict[str, str]:
    """
    Mappa distretto → lato per propagazione (S-LAT-03).

    Solo fonti **confermate**: master, baseline, chiarimenti confermati,
    voce paziente esplicita in trascrizione. Non usa lateralità
    inferita dalle righe Step 1 (S-LAT-04).
    """
    paz_ctx = (paziente_contesto or "auto").strip().lower()
    if ctx is not None and paz_ctx == "auto":
        if espandi_arto and ctx._mappa_piena is not None:
            return dict(ctx._mappa_piena)
        if not espandi_arto and ctx._mappa_solo is not None:
            return dict(ctx._mappa_solo)

    mappa: Dict[str, str] = {}
    pending = _distretti_lateralita_pending(
        step1_parsed, transcript=transcript, ctx=ctx
    )

    def _ingest_chiarimenti(src: Optional[Dict[str, Any]]) -> None:
        if not isinstance(src, dict):
            return
        for ch in src.get("chiarimenti_lateralita") or []:
            if not isinstance(ch, dict):
                continue
            if ch.get("stato") != "confermato":
                continue
            dist = str(ch.get("distretto") or "").strip().lower()
            lato = _norm_lato(str(ch.get("lato_confermato") or ch.get("lateralita_paziente") or ""))
            if dist and lato:
                mappa[dist] = lato

    _ingest_chiarimenti(baseline_prev)
    _ingest_chiarimenti(step1_parsed)

    if isinstance(master, dict):
        for c in master.get("conferme_lateralita") or []:
            if not isinstance(c, dict):
                continue
            dist = str(c.get("distretto") or "").strip().lower()
            lato = _norm_lato(str(c.get("lato") or ""))
            if dist and lato:
                mappa[dist] = lato

    if transcript.strip():
        t = (
            ctx.transcript_paziente
            if ctx is not None
            else resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
        )
        distretti_visti: set[str] = set()
        estr = (step1_parsed or {}).get("estratto_strutturato") or {}
        for key in _ESTRATTO_LAT_KEYS:
            for raw in (estr.get(key) or [] if isinstance(estr, dict) else []):
                for d in _distretti_nella_riga(str(raw or "")):
                    distretti_visti.add(d)
        for d in sorted(distretti_visti):
            if d in mappa or d in pending:
                continue
            if ctx is not None:
                lat = ctx.lat_paziente(d, contesto=paz_ctx)
            else:
                lat = _lateralita_dichiarata_paziente_distretto(
                    t, d, step1_parsed=step1_parsed, transcript_paziente=t, contesto=paz_ctx
                )
            if lat:
                mappa[d] = lat

    if not espandi_arto:
        if ctx is not None and paz_ctx == "auto":
            ctx._mappa_solo = dict(mappa)
        return mappa
    result = _espandi_mappa_per_arto(
        mappa,
        step1_parsed=step1_parsed,
        transcript=transcript,
    )
    if ctx is not None and paz_ctx == "auto":
        ctx._mappa_piena = dict(result)
    return result


def mappa_lateralita_solo_confermata(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Mappa distretto→lato solo da master/chiarimenti confermati (esclude voce paziente)."""
    return mappa_lateralita_confermata(
        step1_parsed,
        transcript="",
        master=master,
        baseline_prev=baseline_prev,
        espandi_arto=False,
    )


def _distretti_lateralita_chiusa_ufficiale(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    master: Optional[Dict[str, Any]] = None,
) -> set[str]:
    """Distretti la cui lateralità è chiusa (master o chiarimento confermato sul distretto esatto)."""
    out = _distretti_gia_confermati(master)
    if isinstance(step1_parsed, dict):
        for c in step1_parsed.get("chiarimenti_lateralita") or []:
            if not isinstance(c, dict) or c.get("stato") != "confermato":
                continue
            dist = str(c.get("distretto") or "").strip().lower()
            if dist:
                out.add(dist)
    return out


def _pending_lateralita_espanso(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    ctx: Optional[_LateralitaCtx] = None,
) -> set[str]:
    if ctx is not None:
        return set(ctx.pending_espanso())
    return _espandi_pending_per_arto(
        _distretti_lateralita_pending(step1_parsed, transcript=transcript)
    )


def _lato_attestato_paziente_o_grezzo(
    dist: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    ctx: Optional[_LateralitaCtx] = None,
    mappa: Optional[Dict[str, str]] = None,
    testi_extra: Optional[List[str]] = None,
    allow_step1_alone: bool = False,
) -> Optional[str]:
    """
    Lato usabile in O: master/confermata, oppure voce paziente in grezzo/S.
    Non usa lateralita solo-Step1 (spesso inferita) salvo ``allow_step1_alone``.
    """
    d = (dist or "").strip().lower()
    if not d:
        return None
    if mappa and mappa.get(d):
        return _norm_lato(mappa[d])
    if ctx is not None:
        lat = ctx.lat_paziente(d, contesto="sintomo") or ctx.lat_paziente(d)
        if lat:
            return _norm_lato(lat)
    t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
    lat = _lateralita_dichiarata_paziente_distretto(
        t,
        d,
        step1_parsed=step1_parsed,
        contesto="sintomo",
    )
    if lat:
        return _norm_lato(lat)
    for raw in testi_extra or []:
        lat2 = _lateralita_da_testo_per_distretto(str(raw or ""), d)
        if lat2:
            return _norm_lato(lat2)
    if allow_step1_alone:
        lat3 = _lateralita_step1_confermata_grezzo(
            step1_parsed, d, transcript=transcript
        )
        if lat3:
            return _norm_lato(lat3)
    return None


def _depura_lateralita_testo_clinico(
    testo: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    solo_confermata: bool = False,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
    testi_contesto: Optional[List[str]] = None,
) -> str:
    """
    Rimuove lateralità inferite da testo clinico (SOAP, codici, reperti O).

    ``solo_confermata=True``: per sezione O — non tenere dx/sx inventati; ma se
    grezzo/S (o testi_contesto) attestano il lato, risolvi ``(lato?)`` e non
    strippare il lato coerente (eredità esame da contesto paziente).
    """
    ln = str(testo or "").strip()
    if not ln or not isinstance(step1_parsed, dict):
        return ln
    ln = _depura_segnale_incerto_da_anamnesi_stabile(ln)
    if ctx is not None:
        pending = ctx.pending_espanso()
        mappa = mappa_lateralita_confermata(
            step1_parsed,
            transcript="" if solo_confermata else ctx.transcript,
            master=master,
            baseline_prev=baseline_prev,
            espandi_arto=not solo_confermata,
            ctx=ctx,
        )
    else:
        t = resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript)
        pending = _pending_lateralita_espanso(step1_parsed, transcript=t)
        if solo_confermata:
            mappa = mappa_lateralita_solo_confermata(
                step1_parsed, master=master, baseline_prev=baseline_prev
            )
        else:
            mappa = mappa_lateralita_confermata(
                step1_parsed,
                transcript=t,
                master=master,
                baseline_prev=baseline_prev,
            )
    pending_raw = (
        ctx.pending_raw()
        if ctx is not None
        else _distretti_lateralita_pending(step1_parsed, transcript=transcript)
    )
    extra = list(testi_contesto or [])

    def _lat_fill(dist: str) -> Optional[str]:
        return _lato_attestato_paziente_o_grezzo(
            dist,
            step1_parsed,
            transcript=transcript,
            ctx=ctx,
            mappa=mappa,
            testi_extra=extra,
            # O/codici: mai Step1-alone (inferenza). A/S: ok grezzo+Step1.
            allow_step1_alone=not solo_confermata,
        )

    for dist in _distretti_nella_riga(ln):
        if dist not in _DISTRETTI_BILATERALI:
            continue
        # Risolvi ``(lato?)`` se grezzo/S (o Step1 se non-O) attestano il lato
        if _ha_segnale_lateralita_incerta(ln, dist):
            lat_fix = _lat_fill(dist)
            if lat_fix:
                ln = applica_lateralita_confermata_a_riga(
                    ln, dist, lat_fix, integra_se_assente=True
                )
                continue
            if solo_confermata:
                continue
        if not lateralita_markers(ln):
            if dist in pending_raw and dist not in mappa:
                lat_fill = _lat_fill(dist)
                if lat_fill:
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lat_fill, integra_se_assente=True
                    )
                elif not _riga_anamnesi_stabile_senza_segnale_incerto(ln):
                    ln = _segna_lateralita_incerta(ln, dist)
            continue
        if dist in pending:
            lat_fill = _lat_fill(dist) if solo_confermata else None
            if lat_fill:
                lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                    lateralita_markers(ln)
                )
                if lat_line and _norm_lato(lat_line) == _norm_lato(lat_fill):
                    continue
                ln = applica_lateralita_confermata_a_riga(
                    ln, dist, lat_fill, integra_se_assente=True
                )
                continue
            ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
            continue
        if solo_confermata:
            if dist not in mappa:
                lat_fill = _lat_fill(dist)
                if lat_fill:
                    lat_line = _lateralita_step1_in_riga(ln, dist) or _lat_da_markers(
                        lateralita_markers(ln)
                    )
                    if lat_line and _norm_lato(lat_line) == _norm_lato(lat_fill):
                        continue
                    ln = applica_lateralita_confermata_a_riga(
                        ln, dist, lat_fill, integra_se_assente=True
                    )
                    continue
                ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
            continue
        if ctx is not None:
            if not ctx.lat_paziente(dist):
                ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
        elif not _lateralita_dichiarata_paziente_distretto(
            resolve_transcript_lateralita_paziente(step1_parsed, transcript=transcript),
            dist,
            step1_parsed=step1_parsed,
        ):
            ln = _rimuovi_lateralita_segnala_incerta(ln, dist)
    return ln


def _testi_contesto_lateralita_objective(
    soap: Optional[Dict[str, Any]] = None,
    objective: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Testi S + O da cui ereditare lato per note d'esame."""
    out: List[str] = []
    if isinstance(soap, dict):
        sub = soap.get("subjective")
        if isinstance(sub, dict):
            for sk in ("descrizione_sintomi", "storia_clinica", "motivo_consulto"):
                sv = sub.get(sk)
                if isinstance(sv, str) and sv.strip():
                    out.append(sv.strip())
    obj = objective if isinstance(objective, dict) else (
        (soap or {}).get("objective") if isinstance(soap, dict) else None
    )
    if isinstance(obj, dict):
        for key in (
            "segni_clinici",
            "limitazioni_funzionali",
            "fattori_rischio",
            "osservazioni_esame",
            "note_esame",
        ):
            raw = obj.get(key)
            if isinstance(raw, str) and raw.strip():
                out.append(raw.strip())
            elif isinstance(raw, list):
                for x in raw:
                    if isinstance(x, str) and x.strip():
                        out.append(x.strip())
    return out


def eredita_lateralita_in_objective(
    objective: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> Dict[str, Any]:
    """
    Eredita lateralità in O da grezzo, S o stesso blocco O (anti ``(lato?)``).
    Solo se il lato e attestato; non inventa da sole note O senza grezzo/S.
    """
    if not isinstance(objective, dict):
        return objective or {}
    step1 = step1_parsed if isinstance(step1_parsed, dict) else {
        "_testo_colloquio_grezzo": (transcript or "")[:200000]
    }
    contesti_s = _testi_contesto_lateralita_objective(soap=soap, objective=None)
    mappa: Dict[str, str] = {}
    # Distretti presenti in O
    distretti_o: set[str] = set()
    o_texts: List[str] = []
    for key in (
        "segni_clinici",
        "limitazioni_funzionali",
        "fattori_rischio",
        "osservazioni_esame",
        "note_esame",
    ):
        raw = objective.get(key)
        if isinstance(raw, str) and raw.strip():
            o_texts.append(raw.strip())
            distretti_o.update(_distretti_nella_riga(raw))
        elif isinstance(raw, list):
            for x in raw:
                if isinstance(x, str) and x.strip():
                    o_texts.append(x.strip())
                    distretti_o.update(_distretti_nella_riga(x))
    for dist in sorted(distretti_o):
        if dist not in _DISTRETTI_BILATERALI:
            continue
        lat = _lato_attestato_paziente_o_grezzo(
            dist,
            step1,
            transcript=transcript,
            ctx=ctx,
            testi_extra=contesti_s,
        )
        if lat:
            mappa[dist] = lat
    if not mappa:
        return objective
    # Stesso blocco O: se una riga ha gia il lato coerente, rafforza la mappa
    mappa_o = estrai_mappa_lateralita_da_testi_operatore(o_texts)
    for d, lat_o in mappa_o.items():
        if d in mappa and _norm_lato(lat_o) == _norm_lato(mappa[d]):
            continue
        if d in mappa:
            # grezzo/S vincono su O discordante
            continue
    out = dict(objective)
    for key in (
        "segni_clinici",
        "limitazioni_funzionali",
        "fattori_rischio",
        "osservazioni_esame",
        "note_esame",
    ):
        raw = out.get(key)
        if isinstance(raw, str) and raw.strip():
            out[key] = applica_mappa_lateralita_a_riga(raw, mappa)
        elif isinstance(raw, list):
            out[key] = [
                applica_mappa_lateralita_a_riga(str(x), mappa)
                if isinstance(x, str) and x.strip()
                else x
                for x in raw
            ]
    return out


def depura_lateralita_reperti_obiettivi(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> int:
    """Rimuove dx/sx inferiti dai reperti O (seduta/ROM), salvo lateralità confermata."""
    if not isinstance(step1_parsed, dict):
        return 0
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return 0
    raw = estr.get("reperti_obiettivi_terapista")
    if not isinstance(raw, list):
        return 0
    if ctx is None and transcript.strip():
        ctx = build_lateralita_ctx(
            step1_parsed,
            transcript=transcript,
            master=master,
            baseline_prev=baseline_prev,
        )
    n = 0
    out: List[str] = []
    for line in raw:
        ln = str(line or "").strip()
        if not ln:
            continue
        original = ln
        ln = _depura_lateralita_testo_clinico(
            ln,
            step1_parsed,
            transcript=transcript,
            solo_confermata=True,
            master=master,
            baseline_prev=baseline_prev,
            ctx=ctx,
        )
        if ln != original:
            n += 1
        if ln:
            out.append(ln)
    estr["reperti_obiettivi_terapista"] = out
    return n


def depura_lateralita_in_codici(
    codici: List[Dict[str, Any]],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> List[Dict[str, Any]]:
    """Depura condizioni codici SOAP (fonte O inclusa) da lateralità non confermata."""
    if not codici or not isinstance(step1_parsed, dict):
        return codici or []
    lat_ctx = ctx
    if lat_ctx is None:
        lat_ctx = build_lateralita_ctx(
            step1_parsed,
            transcript=transcript,
            master=master,
        )
    out: List[Dict[str, Any]] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        row = dict(c)
        for key in ("condizione", "descrizione_codice", "descrizione", "testo", "motivazione"):
            raw = row.get(key)
            if not raw:
                continue
            row[key] = _depura_lateralita_testo_clinico(
                str(raw),
                step1_parsed,
                transcript=transcript,
                solo_confermata=True,
                master=master,
                ctx=lat_ctx,
            )
        out.append(row)
    return out


def depura_lateralita_in_soap(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> Dict[str, Any]:
    """Depura A (problemi/categorizzazione/osservazioni) e O da lateralità inferita."""
    if not isinstance(soap, dict):
        return soap or {}
    if not isinstance(step1_parsed, dict):
        step1_parsed = {"_testo_colloquio_grezzo": (transcript or "")[:200000]}
    lat_ctx = ctx
    if lat_ctx is None:
        lat_ctx = build_lateralita_ctx(
            step1_parsed,
            transcript=transcript,
            master=master,
            baseline_prev=baseline_prev,
        )

    def _dep(txt: str, *, solo_o: bool = False) -> str:
        return _depura_lateralita_testo_clinico(
            txt,
            step1_parsed,
            transcript=transcript,
            solo_confermata=solo_o,
            master=master,
            baseline_prev=baseline_prev,
            ctx=lat_ctx,
        )

    def _dep_list(raw: Any, *, solo_o: bool = False) -> Any:
        if isinstance(raw, str) and raw.strip():
            return _dep(raw, solo_o=solo_o)
        if isinstance(raw, list):
            return [_dep(str(x), solo_o=solo_o) for x in raw if str(x).strip()]
        return raw

    out = dict(soap)
    ass = dict(out.get("assessment") or {})
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        nuovi_pc: List[Dict[str, Any]] = []
        for p in pc:
            if not isinstance(p, dict):
                nuovi_pc.append(p)
                continue
            row = dict(p)
            desc = str(row.get("descrizione") or "")
            if desc:
                row["descrizione"] = _dep(desc)
            nuovi_pc.append(row)
        ass["problemi_clinici"] = nuovi_pc
    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        cat_out: Dict[str, List[str]] = {}
        for key in ("risolti", "persistenti", "nuovi"):
            cat_out[key] = _dep_list(cat.get(key) or [])
        ass["categorizzazione_sintomi"] = cat_out
    for key in ("ipotesi_diagnostiche", "osservazioni_generiche", "osservazioni_specifiche"):
        ass[key] = _dep_list(ass.get(key))
    trend = ass.get("trend_evolutivo")
    if isinstance(trend, str) and trend.strip():
        ass["trend_evolutivo"] = _dep(trend)
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, str) and vi.strip():
        ass["valutazione_interpretativa"] = _dep(vi)
    elif isinstance(vi, dict):
        vi2 = dict(vi)
        for vk in (
            "contesto_clinico",
            "lettura_clinica",
            "sintesi",
            "sintesi_interpretativa",
            "testo",
            "narrativa",
        ):
            if isinstance(vi2.get(vk), str) and str(vi2.get(vk)).strip():
                vi2[vk] = _dep(str(vi2[vk]))
        ds = vi2.get("dinamica_sistemi")
        if isinstance(ds, list):
            nuovi_ds = []
            for row in ds:
                if not isinstance(row, dict):
                    nuovi_ds.append(row)
                    continue
                r = dict(row)
                filoni = r.get("filoni")
                if isinstance(filoni, list):
                    r["filoni"] = [_dep(str(f)) for f in filoni if str(f).strip()]
                if isinstance(r.get("nota"), str) and str(r.get("nota")).strip():
                    r["nota"] = _dep(str(r["nota"]))
                nuovi_ds.append(r)
            vi2["dinamica_sistemi"] = nuovi_ds
        ass["valutazione_interpretativa"] = vi2
    out["assessment"] = ass

    sub = dict(out.get("subjective") or {})
    for sk in ("descrizione_sintomi", "storia_clinica", "motivo_consulto"):
        sv = sub.get(sk)
        if isinstance(sv, str) and sv.strip():
            sub[sk] = depura_lateralita_in_prosa_s(sv, step1_parsed, transcript=transcript)
    for sk in ("fattori_aggravanti", "fattori_allevianti"):
        sv = sub.get(sk)
        if isinstance(sv, str) and sv.strip():
            sub[sk] = depura_lateralita_in_prosa_s(sv, step1_parsed, transcript=transcript)
    out["subjective"] = sub

    obj = dict(out.get("objective") or {})
    # Contesto per O: solo S gia depurata (non le note O grezze, che possono inventare lato)
    contesti_o = _testi_contesto_lateralita_objective(soap={"subjective": sub}, objective=None)

    def _dep_o(txt: str) -> str:
        return _depura_lateralita_testo_clinico(
            txt,
            step1_parsed,
            transcript=transcript,
            solo_confermata=True,
            master=master,
            baseline_prev=baseline_prev,
            ctx=lat_ctx,
            testi_contesto=contesti_o,
        )

    def _dep_o_list(raw: Any) -> Any:
        if isinstance(raw, str) and raw.strip():
            return _dep_o(raw)
        if isinstance(raw, list):
            return [_dep_o(str(x)) for x in raw if str(x).strip()]
        return raw

    for key in (
        "segni_clinici",
        "limitazioni_funzionali",
        "fattori_rischio",
        "osservazioni_esame",
        "note_esame",
    ):
        obj[key] = _dep_o_list(obj.get(key))
    ds_list = obj.get("disfunzioni_somatiche")
    if isinstance(ds_list, list):
        nuovi_ds: List[Any] = []
        for row in ds_list:
            if not isinstance(row, dict):
                nuovi_ds.append(row)
                continue
            r = dict(row)
            for dk in ("note", "riga_origine", "descrizione"):
                dv = r.get(dk)
                if isinstance(dv, str) and dv.strip():
                    r[dk] = _dep_o(dv)
            nuovi_ds.append(r)
        obj["disfunzioni_somatiche"] = nuovi_ds
    # Pass 2: eredita lato da grezzo/S (+ stesso blocco O solo se coerente)
    obj = eredita_lateralita_in_objective(
        obj,
        soap={"subjective": sub},
        transcript=transcript,
        step1_parsed=step1_parsed,
        ctx=lat_ctx,
    )
    out["objective"] = obj

    evo = ass.get("evoluzione_seduta")
    if isinstance(evo, dict):
        evo2 = dict(evo)
        for ek in ("migliorati", "peggiorati", "invariati", "nuovi", "risolti"):
            evo2[ek] = _dep_list(evo.get(ek) or [])
        ag = evo.get("andamento_globale")
        if isinstance(ag, str) and ag.strip():
            evo2["andamento_globale"] = _dep(ag)
        ass["evoluzione_seduta"] = evo2
    out["assessment"] = ass

    ae = out.get("analisi_evolutiva")
    if isinstance(ae, dict):
        ae2 = dict(ae)
        cs = ae.get("confronto_sintomi")
        if isinstance(cs, dict):
            ae2["confronto_sintomi"] = {
                str(k): _dep_list(v) for k, v in cs.items()
            }
        for ak in ("andamento_globale", "trend_evolutivo", "confronto_sintomatologia"):
            av = ae.get(ak)
            if isinstance(av, str) and av.strip():
                ae2[ak] = _dep(av)
        out["analisi_evolutiva"] = ae2

    scheda = out.get("_smart_scheda")
    if isinstance(scheda, dict):
        scheda2 = dict(scheda)
        for sk in (
            "quadro_clinico",
            "interpretazione",
            "andamento_sintomi",
            "sintesi",
            "nota",
            "piano",
        ):
            sv = scheda.get(sk)
            if isinstance(sv, str) and sv.strip():
                scheda2[sk] = _dep(sv)
        out["_smart_scheda"] = scheda2

    plan = out.get("plan")
    if isinstance(plan, dict):
        out["plan"] = depura_lateralita_in_plan(
            dict(plan),
            step1_parsed,
            transcript=transcript,
            master=master,
            baseline_prev=baseline_prev,
            ctx=lat_ctx,
        )

    tco = out.get("trascrizione_clinica_organizzata")
    if isinstance(tco, str) and tco.strip():
        out["trascrizione_clinica_organizzata"] = _dep(tco)

    return out


def depura_lateralita_in_plan(
    plan: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> Dict[str, Any]:
    """Depura sezione P da lateralità inferita; lascia ``(lato?)`` se incerta."""
    if not isinstance(plan, dict):
        return plan or {}
    if not isinstance(step1_parsed, dict):
        step1_parsed = {"_testo_colloquio_grezzo": (transcript or "")[:200000]}
    lat_ctx = ctx
    if lat_ctx is None:
        lat_ctx = build_lateralita_ctx(
            step1_parsed,
            transcript=transcript,
            master=master,
            baseline_prev=baseline_prev,
        )

    def _dep(txt: str) -> str:
        return _depura_lateralita_testo_clinico(
            txt,
            step1_parsed,
            transcript=transcript,
            solo_confermata=False,
            master=master,
            baseline_prev=baseline_prev,
            ctx=lat_ctx,
        )

    def _dep_rec(val: Any) -> Any:
        if isinstance(val, str) and val.strip():
            return _dep(val)
        if isinstance(val, list):
            return [_dep_rec(x) for x in val]
        if isinstance(val, dict):
            return {k: _dep_rec(v) for k, v in val.items()}
        return val

    out: Dict[str, Any] = {}
    for key, raw in plan.items():
        if str(key).startswith("_"):
            out[key] = raw
        else:
            out[key] = _dep_rec(raw)
    return out


def finalizza_lateralita_incerta_soap(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Pass finale: lateralità non attestata nel grezzo → ``(lato?)`` in tutta la SOAP.
    Da invocare **dopo** Pipeline B / reconcile / build (non solo in post-process S).
    """
    if not isinstance(soap, dict):
        return soap or {}
    step1 = step1_parsed if isinstance(step1_parsed, dict) else soap.get("_step1_parsed")
    if not isinstance(step1, dict):
        step1 = {"_testo_colloquio_grezzo": (transcript or "")[:200000]}
    elif transcript and not str(step1.get("_testo_colloquio_grezzo") or "").strip():
        step1 = dict(step1)
        step1["_testo_colloquio_grezzo"] = (transcript or "")[:200000]
    try:
        arricchisci_step1_con_chiarimenti_lateralita(step1, transcript=transcript or "")
    except Exception:
        pass
    return depura_lateralita_in_soap(soap, step1, transcript=transcript or "")


def finalizza_lateralita_incerta_codici(
    codici: List[Dict[str, Any]],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Pass finale sui codici: lateralità non attestata nel grezzo → ``(lato?)``."""
    if not codici:
        return codici or []
    step1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if not isinstance(step1, dict):
        step1 = {"_testo_colloquio_grezzo": (transcript or "")[:200000]}
    elif transcript and not str(step1.get("_testo_colloquio_grezzo") or "").strip():
        step1 = dict(step1)
        step1["_testo_colloquio_grezzo"] = (transcript or "")[:200000]
    try:
        arricchisci_step1_con_chiarimenti_lateralita(step1, transcript=transcript or "")
    except Exception:
        pass
    # Prima: bilaterale inventato (ASR listing / S errata) → lato unilaterale grezzo.
    try:
        from core.s_clinical_inventory import correggi_bilaterale_in_codici

        correggi_bilaterale_in_codici(codici, transcript or "")
    except Exception:
        pass
    return depura_lateralita_in_codici(codici, step1, transcript=transcript or "")


def applica_lateralita_incerta_analisi_per_vista(
    analisi: Dict[str, Any],
    *,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Solo visualizzazione/export: ``(lato?)`` dove il grezzo non attesta dx/sx.
    Non persiste in DB finché l'operatore non salva.
    """
    if not isinstance(analisi, dict):
        return analisi or {}
    out = dict(analisi)
    soap = out.get("analisi_soap") or out.get("soap_analysis")
    if not isinstance(soap, dict):
        return out
    step1 = soap.get("_step1_parsed") if isinstance(soap.get("_step1_parsed"), dict) else None
    tr = (transcript or "").strip() or str(soap.get("_trascrizione_riferimento") or "").strip()
    if not tr:
        return out
    out["analisi_soap"] = finalizza_lateralita_incerta_soap(
        soap, transcript=tr, step1_parsed=step1
    )
    codici = out.get("codici_icd")
    if isinstance(codici, list) and codici:
        out["codici_icd"] = finalizza_lateralita_incerta_codici(
            codici, transcript=tr, step1_parsed=step1
        )
    return out


def finalizza_lateralita_incerta_da_colloquio(
    soap: Dict[str, Any],
    colloquio: Mapping[str, Any],
    *,
    codici: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], Optional[List[Dict[str, Any]]]]:
    """
    Pass finale SOAP (+ codici opzionali) usando grezzo del colloquio.
    Da invocare **dopo** Step 4 Smart (scheda LLM) o arricchimenti Plan tardivi.
    """
    if not isinstance(soap, dict):
        return soap or {}, codici
    grezzo = str(
        colloquio.get("testo_colloquio_grezzo")
        or colloquio.get("testo_colloquio")
        or ""
    ).strip()
    step1 = soap.get("_step1_parsed") if isinstance(soap.get("_step1_parsed"), dict) else None
    soap_out = finalizza_lateralita_incerta_soap(
        soap, transcript=grezzo, step1_parsed=step1
    )
    codici_out = codici
    if codici is not None:
        codici_out = finalizza_lateralita_incerta_codici(
            codici, transcript=grezzo, step1_parsed=step1
        )
    return soap_out, codici_out


def _distretti_nella_riga(line: str) -> List[str]:
    """
    Distretti bilaterali citati nella riga (anatomici o funzionali).

    Vale per **ogni** sede in ``_DISTRETTI_BILATERALI`` e per lateralità funzionali
    (arto inf./sup., ADL tipo accavallare/calzini) anche senza nome di articolazione.
    """
    found: List[str] = []
    low = (line or "").lower()
    if re.search(r"(?i)\bcosci\w*\b", low):
        found.append("coscia")
    if re.search(r"(?i)\bscafoide\b", low) and "polso" not in found:
        found.append("polso")
    if _RX_NERVO_ULNARE_DISTRETTO.search(low) and "nervo ulnare" not in found:
        found.append("nervo ulnare")
    if _RX_IACA.search(low) and "iaca" not in found:
        found.append("iaca")
    if _RX_SCAPOLA.search(low) and "scapola" not in found:
        found.append("scapola")
    for d in sorted(_DISTRETTI_BILATERALI, key=len, reverse=True):
        if d in low and d not in found:
            found.append(d)
    # Lateralità funzionale / collettiva senza distretto anatomico esplicito.
    if not found:
        if _RX_ARTO_INFERIORE_FUNZ.search(low):
            found.append("gamba")
        elif _RX_ARTO_SUPERIORE_FUNZ.search(low):
            found.append("braccio")
        else:
            _aggiungi_distretti_funzionali(found, low)
    else:
        _aggiungi_distretti_funzionali(found, low)
    return found


def _riga_ha_lateralita_esplicita(line: str, distretto: str) -> bool:
    """True se la riga indica già un lato **per quel distretto** (non per altri)."""
    lat_step = _lateralita_step1_in_riga(line, distretto)
    return lat_step in ("destra", "sinistra", "bilaterale")


def applica_lateralita_confermata_a_riga(
    line: str,
    distretto: str,
    lato: str,
    *,
    integra_se_assente: bool = False,
) -> str:
    """
    Allinea lateralità di una riga (sintomo o anamnesi) al lato confermato dal terapista.
    """
    s = str(line or "").strip()
    if not s or not _riga_contiene_distretto(s, distretto):
        return s
    lato_c = _norm_lato(lato)
    if not lato_c:
        return s
    s = _rimuovi_segnale_incerta_distretto(s, distretto)
    # Preferisci lato locale al distretto: su prosa multi-clausola i marker globali
    # (es. «ginocchio sinistro») non devono bloccare «gamba/arto inferiore».
    lat_line = _lateralita_step1_in_riga(s, distretto) or _lat_da_markers(
        lateralita_markers(s)
    )
    # Se i marker globali appartengono ad un altro distretto, ignorali.
    if lat_line and not _lateralita_step1_in_riga(s, distretto):
        altri = [
            d
            for d in _distretti_nella_riga(s)
            if d != (distretto or "").lower()
            and _lateralita_step1_in_riga(s, d) == lat_line
        ]
        if altri:
            lat_line = None
    if lato_c == "bilaterale":
        if lat_line == "bilaterale" or re.search(r"(?i)\bbilater", s):
            return s
        s = _rimuovi_lateralita_da_linea(s, distretto)
        lat_adj = _aggettivo_lateralita(lato_c, distretto)
        injected = _iniezione_aggettivo_su_ancora(s, distretto, lato_c)
        if injected is not None:
            return injected
        dlow = (distretto or "").lower()
        if dlow == "gamba" and _RX_ARTO_INFERIORE_FUNZ.search(s):
            return f"{s} — {distretto} {lat_adj}".strip()
        if dlow == "braccio" and _RX_ARTO_SUPERIORE_FUNZ.search(s):
            return f"{s} — {distretto} {lat_adj}".strip()
        if dlow == "anca" and (
            _RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(s)
            or _rotazione_tronco_funzionale(s)
        ):
            return f"{s} — {distretto} {lat_adj}".strip()
        return f"{s} — {distretto} {lat_adj}".strip()
    if lat_line == lato_c:
        return s
    if lat_line and lat_line != lato_c:
        s = _rimuovi_lateralita_da_linea(s, distretto)
    elif lat_line is None and not integra_se_assente and not re.search(r"(?i)\boperat", s):
        return s
    lat_adj = _aggettivo_lateralita(lato_c, distretto)
    injected = _iniezione_aggettivo_su_ancora(s, distretto, lato_c)
    if injected is not None:
        return injected
    # Frasi funzionali (accavallare/calzini) senza lemma «gamba»/«arto»: appendi lato.
    dlow = (distretto or "").lower()
    if dlow == "gamba" and _RX_ARTO_INFERIORE_FUNZ.search(s):
        return f"{s} — {distretto} {lat_adj}".strip()
    if dlow == "braccio" and _RX_ARTO_SUPERIORE_FUNZ.search(s):
        return f"{s} — {distretto} {lat_adj}".strip()
    if dlow == "anca" and (
        _RX_AGGRAVAMENTO_POSTURALE_FUNZ.search(s)
        or _rotazione_tronco_funzionale(s)
    ):
        return f"{s} — {distretto} {lat_adj}".strip()
    return s


def applica_mappa_lateralita_a_riga(line: str, mappa: Dict[str, str]) -> str:
    """Applica la mappa distretto→lato a una riga (integra lateralità se assente)."""
    s = str(line or "").strip()
    if not s or not mappa:
        return s
    for dist in _distretti_nella_riga(s):
        lato = mappa.get(dist)
        if not lato:
            continue
        lat_local = _lateralita_step1_in_riga(s, dist)
        if lat_local and _norm_lato(lat_local) == _norm_lato(lato):
            continue
        if lat_local and dist in _DISTRETTI_LAT_SINTOMO:
            # Voce paziente locale sul segmento: non sovrascrivere.
            continue
        s = applica_lateralita_confermata_a_riga(s, dist, lato, integra_se_assente=True)
    return s


def applica_lateralita_su_righe_sintomi(
    lines: List[str],
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    espandi_arto: bool = False,
) -> List[str]:
    """Allinea lateralità in output S (S-LAT-03).

    Usa solo distretti confermati/dichiarati dal paziente, senza propagazione
    automatica ginocchio→gamba/coscia (compensazioni funzionali su lato opposto).
    """
    mappa = mappa_lateralita_confermata(
        step1_parsed,
        transcript=transcript,
        master=master,
        baseline_prev=baseline_prev,
        espandi_arto=espandi_arto,
    )
    if not mappa:
        return list(lines or [])
    return [applica_mappa_lateralita_a_riga(ln, mappa) for ln in (lines or [])]


def propaga_lateralita_su_estratto_step1(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
    ctx: Optional[_LateralitaCtx] = None,
) -> None:
    """Patch in-place di ``estratto_strutturato`` con lateralità ereditata/confermata."""
    if not isinstance(step1_parsed, dict):
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return
    mappa_sintomi = mappa_lateralita_confermata(
        step1_parsed,
        transcript=transcript,
        master=master,
        baseline_prev=baseline_prev,
        espandi_arto=False,
        ctx=ctx,
        paziente_contesto="sintomo_o_anam",
    )
    mappa_anam = mappa_lateralita_confermata(
        step1_parsed,
        transcript="",
        master=master,
        baseline_prev=baseline_prev,
        espandi_arto=False,
        ctx=ctx,
        paziente_contesto="anamnesi",
    )
    if not mappa_sintomi and not mappa_anam:
        return
    _keys_sintomi = (
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
    )
    for key in _keys_sintomi:
        raw = estr.get(key)
        if not isinstance(raw, list):
            continue
        estr[key] = [
            applica_mappa_lateralita_a_riga(str(ln), mappa_sintomi)
            for ln in raw
            if str(ln).strip()
        ]
    raw_anam = estr.get("anamnesi_patologica_remota")
    if isinstance(raw_anam, list) and mappa_anam:
        out_anam: List[str] = []
        for ln in raw_anam:
            s = str(ln).strip()
            if not s:
                continue
            for dist in _distretti_nella_riga(s):
                lato = mappa_anam.get(dist)
                if not lato:
                    continue
                s = applica_lateralita_confermata_a_riga(
                    s, dist, lato, integra_se_assente=True
                )
            out_anam.append(s)
        estr["anamnesi_patologica_remota"] = out_anam


def eredita_chiarimenti_lateralita_da_baseline(
    step1_parsed: Dict[str, Any],
    baseline_prev: Optional[Dict[str, Any]],
) -> None:
    """
    Eredita lateralità già confermata in seduta precedente.

    Solo ``distretto→lato`` ancora rilevanti oggi (presenti in estratto/anamnesi
    corrente); rinfresca ``testo_step1`` dal testo attuale, senza riusare dump o
    motivi stale di altre sedute.
    """
    if not isinstance(step1_parsed, dict) or not isinstance(baseline_prev, dict):
        return
    prev_ch = baseline_prev.get("chiarimenti_lateralita") or []
    if not isinstance(prev_ch, list) or not prev_ch:
        return
    cur = step1_parsed.get("chiarimenti_lateralita")
    if not isinstance(cur, list):
        cur = []
    by_dist: Dict[str, Dict[str, Any]] = {}
    for c in cur:
        if isinstance(c, dict) and c.get("distretto"):
            by_dist[str(c["distretto"]).lower()] = dict(c)

    presenti: set[str] = set()
    anam_dists: set[str] = set()
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        for key, raw in estr.items():
            if not isinstance(raw, list):
                continue
            for ln in raw:
                s = str(ln or "").strip()
                if not s:
                    continue
                for d in _distretti_nella_riga(s):
                    presenti.add(d)
                    if key == "anamnesi_patologica_remota" and (
                        _RX_INTERVENTO.search(s) or _RX_TRAUMA_ANAMNESI.search(s)
                    ):
                        anam_dists.add(d)

    for c in prev_ch:
        if not isinstance(c, dict) or c.get("stato") != "confermato":
            continue
        dist = str(c.get("distretto") or "").lower()
        if not dist:
            continue
        # Sintomo-only stale (es. gamba da lombalgia precedente): non ereditare
        # se il distretto non compare più nell'estratto odierno.
        if dist not in presenti and dist not in anam_dists:
            continue
        inherited = dict(c)
        # Rinfresca testo da riga corrente del distretto (evita dump / testo sbagliato).
        testo_nuovo = ""
        if isinstance(estr, dict):
            prefer_anam = dist in anam_dists
            pools = []
            if prefer_anam:
                pools.append(estr.get("anamnesi_patologica_remota") or [])
            pools.extend(
                [
                    estr.get("sintomi_attuali") or [],
                    estr.get("anamnesi_patologica_remota") or [],
                ]
            )
            for pool in pools:
                for ln in pool:
                    s = str(ln or "").strip()
                    if s and _riga_contiene_distretto(s, dist):
                        try:
                            from core.step1_subjective_smistamento import (
                                is_riga_dump_dialogo_sintomi,
                            )

                            if is_riga_dump_dialogo_sintomi(s):
                                continue
                        except Exception:
                            pass
                        testo_nuovo = _miglior_testo_chiarimento_per_distretto(s, dist)
                        if testo_nuovo:
                            break
                if testo_nuovo:
                    break
        if testo_nuovo:
            inherited["testo_step1"] = testo_nuovo
        by_dist[dist] = inherited
    step1_parsed["chiarimenti_lateralita"] = list(by_dist.values())


def _merge_chiarimenti_lateralita(
    esistenti: List[Dict[str, Any]],
    nuovi: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Unisce pending senza sovrascrivere conferme (S-LAT-03)."""
    out: Dict[str, Dict[str, Any]] = {}
    for c in esistenti or []:
        if isinstance(c, dict) and c.get("distretto"):
            out[str(c["distretto"]).lower()] = dict(c)
    for c in nuovi or []:
        if not isinstance(c, dict) or not c.get("distretto"):
            continue
        dist = str(c["distretto"]).lower()
        prev = out.get(dist)
        if prev and prev.get("stato") == "confermato":
            continue
        out[dist] = dict(c)
    return list(out.values())


def preserva_lateralita_step1_pre_save_inplace(
    step1_parsed: Dict[str, Any],
    db: Any,
    colloquio_id: Any,
    *,
    paziente_id: Optional[str] = None,
    transcript: str = "",
) -> None:
    """
    Prima del salvataggio Step 1: eredita chiarimenti confermati (DB + master).

    Evita che una re-analisi azzeri lateralità già confermata dall'operatore.
    """
    if not isinstance(step1_parsed, dict) or not db or colloquio_id is None:
        return
    pid = str(paziente_id or "").strip()
    if not pid:
        try:
            with db.get_connection() as conn:
                row = conn.execute(
                    "SELECT paziente_id FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                ).fetchone()
                pid = str(row[0] or "").strip() if row and row[0] else ""
        except Exception:
            pid = ""

    prev_ch: List[Dict[str, Any]] = []
    try:
        prev = arricchisci_step1_da_colloquio_db(None, db, colloquio_id)
        if isinstance(prev, dict):
            ch = prev.get("chiarimenti_lateralita")
            if isinstance(ch, list):
                prev_ch = [dict(c) for c in ch if isinstance(c, dict)]
    except Exception:
        pass

    cur = step1_parsed.get("chiarimenti_lateralita")
    if not isinstance(cur, list):
        cur = []
    step1_parsed["chiarimenti_lateralita"] = _merge_chiarimenti_lateralita(
        prev_ch, [dict(c) for c in cur if isinstance(c, dict)]
    )

    master = _carica_master_esteso(db, pid) if pid else None
    if isinstance(master, dict):
        ch_list = step1_parsed.get("chiarimenti_lateralita")
        if not isinstance(ch_list, list):
            ch_list = []
        by_dist = {
            str(c.get("distretto") or "").lower(): dict(c)
            for c in ch_list
            if isinstance(c, dict) and c.get("distretto")
        }
        for c in master.get("conferme_lateralita") or []:
            if not isinstance(c, dict):
                continue
            dist = str(c.get("distretto") or "").strip().lower()
            lato = _norm_lato(str(c.get("lato") or ""))
            testo = str(c.get("testo_canonico") or "").strip()
            if not dist or not lato:
                continue
            prev_c = by_dist.get(dist)
            if prev_c and prev_c.get("stato") == "confermato":
                continue
            by_dist[dist] = {
                "id": str(c.get("id") or f"{dist}_master"),
                "distretto": dist,
                "testo_step1": testo or str((prev_c or {}).get("testo_step1") or ""),
                "motivo": "Confermato operatore",
                "lateralita_step1": (prev_c or {}).get("lateralita_step1"),
                "lateralita_paziente": lato,
                "stato": "confermato",
                "lato_confermato": lato,
            }
            if testo:
                estr = step1_parsed.get("estratto_strutturato")
                if not isinstance(estr, dict):
                    estr = {}
                    step1_parsed["estratto_strutturato"] = estr
                raw_an = estr.get("anamnesi_patologica_remota")
                lines = [str(x).strip() for x in raw_an] if isinstance(raw_an, list) else []
                replaced = False
                for i, ln in enumerate(lines):
                    if dist in ln.lower() and (
                        _RX_INTERVENTO.search(ln) or _RX_TRAUMA_ANAMNESI.search(ln)
                    ):
                        lines[i] = testo
                        replaced = True
                        break
                if not replaced and _testo_canonico_adatto_inserimento_anamnesi(testo, dist):
                    lines.insert(0, testo)
                estr["anamnesi_patologica_remota"] = lines
        step1_parsed["chiarimenti_lateralita"] = list(by_dist.values())

    try:
        propaga_lateralita_su_estratto_step1(
            step1_parsed,
            transcript=transcript,
            master=master,
        )
    except Exception:
        pass


def _correggi_lateralita_testo_sintomi(
    testo: str,
    distretto: str,
    lato: str,
) -> str:
    """Corregge lateralità in prosa ``descrizione_sintomi`` (frase per frase)."""
    if not (testo or "").strip() or not _riga_contiene_distretto(testo, distretto):
        return testo or ""
    frasi = re.split(r"(?<=[.!?])\s+", testo.strip())
    out = [
        applica_lateralita_confermata_a_riga(f, distretto, lato, integra_se_assente=True)
        for f in frasi
        if f.strip()
    ]
    return " ".join(out).strip()


def _patch_estratto_lateralita_confermata(
    estr: Dict[str, Any],
    *,
    distretto: str,
    lato: str,
    testo_canonico: str = "",
) -> None:
    """Allinea array Step 1 (sintomi + storia + anamnesi) al lato confermato."""
    dist = distretto.lower()
    for key in (
        "anamnesi_patologica_remota",
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
    ):
        raw = estr.get(key)
        if not isinstance(raw, list):
            continue
        estr[key] = [
            applica_lateralita_confermata_a_riga(
                str(ln), dist, lato, integra_se_assente=True
            )
            for ln in raw
            if str(ln).strip()
        ]
    if testo_canonico.strip() and _testo_canonico_adatto_inserimento_anamnesi(
        testo_canonico, dist
    ):
        raw_an = estr.get("anamnesi_patologica_remota")
        lines = [str(x).strip() for x in raw_an] if isinstance(raw_an, list) else []
        if not any(
            _riga_contiene_distretto(ln, dist)
            and (_RX_INTERVENTO.search(ln) or _RX_TRAUMA_ANAMNESI.search(ln))
            for ln in lines
        ):
            lines.insert(0, testo_canonico.strip())
            estr["anamnesi_patologica_remota"] = lines


_CMR_LAT_LIST_FIELDS = (
    "timeline_clinica",
    "fattori_contribuenti",
    "ipotesi_o_filoni_da_verificare",
    "incertezze_e_dati_da_verificare",
)


def patch_cmr_lateralita_confermata(
    cmr: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Allinea il CMR Step 1 (Ragionamento clinico AI) alla mappa lateralità confermata."""
    if not isinstance(cmr, dict):
        return cmr or {}
    mappa = mappa_lateralita_solo_confermata(
        step1_parsed, master=master, baseline_prev=baseline_prev
    )
    for dist, lato in _master_conferme_lateralita(master).items():
        mappa.setdefault(dist, lato)
    if not mappa:
        return cmr
    out = dict(cmr)
    rapp = str(out.get("rappresentazione_del_problema") or "").strip()
    if rapp:
        out["rappresentazione_del_problema"] = _patch_prosa_con_mappa_lateralita(
            rapp, mappa
        )
    for key in _CMR_LAT_LIST_FIELDS:
        raw = out.get(key)
        if isinstance(raw, list):
            out[key] = [
                _patch_prosa_con_mappa_lateralita(str(x), mappa)
                for x in raw
                if str(x).strip()
            ]
    return out


def estrai_mappa_lateralita_da_testi_operatore(testi: List[str]) -> Dict[str, str]:
    """Lateralità esplicite in testi scritti/supervisionati dall'operatore."""
    mappa: Dict[str, str] = {}
    for raw in testi or []:
        t = str(raw or "").strip()
        if not t:
            continue
        for dist in _DISTRETTI_BILATERALI:
            if dist in mappa:
                continue
            if dist not in t.lower() and not (
                dist == "coscia" and re.search(r"(?i)\bcosci\w*\b", t)
            ):
                continue
            lat = _lateralita_da_testo_per_distretto(t, dist)
            if lat:
                mappa[dist] = lat
    return mappa


def _testi_da_cmr(cmr: Dict[str, Any]) -> List[str]:
    if not isinstance(cmr, dict):
        return []
    out: List[str] = []
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if rapp:
        out.append(rapp)
    for key in _CMR_LAT_LIST_FIELDS:
        for raw in cmr.get(key) or []:
            s = str(raw or "").strip()
            if s:
                out.append(s)
    return out


def sincronizza_lateralita_da_testi_operatore(
    db,
    paziente_id: str,
    *,
    testi: List[str],
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Registra lateralità esplicite in testi operatore (CMR supervisionato, note).
    Rispetta conferme già allineate; aggiorna se l'operatore indica un lato diverso.
    """
    mappa = estrai_mappa_lateralita_da_testi_operatore(testi)
    if not mappa or not db or not paziente_id:
        return {"ok": True, "registrate": 0}
    master = _carica_master_esteso(db, paziente_id)
    gia_master = _master_conferme_lateralita(master)
    step1 = (
        arricchisci_step1_da_colloquio_db(None, db, colloquio_id)
        if colloquio_id is not None
        else {}
    )
    gia_ch: Dict[str, str] = {}
    if isinstance(step1, dict):
        for c in step1.get("chiarimenti_lateralita") or []:
            if not isinstance(c, dict) or c.get("stato") != "confermato":
                continue
            d = str(c.get("distretto") or "").strip().lower()
            l = _norm_lato(str(c.get("lato_confermato") or ""))
            if d and l:
                gia_ch[d] = l
    n = 0
    for dist, lat in mappa.items():
        if gia_master.get(dist) == lat and gia_ch.get(dist) == lat:
            continue
        origin = ""
        for t in testi:
            ts = str(t or "").strip()
            if not ts or dist not in ts.lower():
                continue
            if _lateralita_da_testo_per_distretto(ts, dist) == lat:
                origin = ts[:280]
                break
        res = registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=dist,
            lato=lat,
            testo_origine=origin,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
        )
        if res.get("ok"):
            n += 1
    return {"ok": True, "registrate": n}


def sincronizza_lateralita_da_cmr_operatore(
    db,
    paziente_id: str,
    *,
    cmr: Dict[str, Any],
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
) -> Dict[str, Any]:
    """Shortcut: estrae testi dal CMR supervisionato e registra lateralità esplicite."""
    return sincronizza_lateralita_da_testi_operatore(
        db,
        paziente_id,
        testi=_testi_da_cmr(cmr),
        colloquio_id=colloquio_id,
        analisi_id=analisi_id,
    )


def correggi_lateralita_inferita_anamnesi_remota(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
) -> int:
    """Compat: delega a depura su tutti gli array Step 1."""
    return depura_lateralita_inferita_estratto(step1_parsed, transcript=transcript)


def applica_postprocess_lateralita_step1(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
    master: Optional[Dict[str, Any]] = None,
    baseline_prev: Optional[Dict[str, Any]] = None,
) -> None:
    """Bonifica anamnesi, eredita conferme, propaga lateralità su sintomi (S-LAT-03)."""
    try:
        from core.config import Config

        if not getattr(Config, "LATERALITA_CHIARIMENTI_ENABLED", True):
            return
    except Exception:
        pass
    if not isinstance(step1_parsed, dict):
        return
    try:
        from core.step1_estratto_reorganize import apply_anamnesi_reperti_o_hygiene

        estr_pre = step1_parsed.get("estratto_strutturato")
        if isinstance(estr_pre, dict):
            apply_anamnesi_reperti_o_hygiene(estr_pre)
    except Exception:
        pass
    raw_transcript = (transcript or "").strip()
    if raw_transcript and not str(step1_parsed.get("_testo_colloquio_grezzo") or "").strip():
        try:
            from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

            if not sembra_trascrizione_clinica_organizzata(raw_transcript):
                step1_parsed["_testo_colloquio_grezzo"] = raw_transcript
        except Exception:
            step1_parsed["_testo_colloquio_grezzo"] = raw_transcript
    eredita_chiarimenti_lateralita_da_baseline(step1_parsed, baseline_prev)
    ctx = build_lateralita_ctx(
        step1_parsed,
        transcript=raw_transcript,
        master=master,
        baseline_prev=baseline_prev,
    )
    arricchisci_step1_con_chiarimenti_lateralita(
        step1_parsed, transcript=raw_transcript, master=master, ctx=ctx
    )
    if ctx.transcript_paziente.strip() or raw_transcript.strip():
        depura_lateralita_inferita_estratto(step1_parsed, transcript=raw_transcript, ctx=ctx)
        depura_lateralita_reperti_obiettivi(
            step1_parsed,
            transcript=raw_transcript,
            master=master,
            baseline_prev=baseline_prev,
            ctx=ctx,
        )
    propaga_lateralita_su_estratto_step1(
        step1_parsed,
        transcript=raw_transcript,
        master=master,
        baseline_prev=baseline_prev,
        ctx=ctx,
    )
    ctx.refresh_rileva()
    arricchisci_step1_con_chiarimenti_lateralita(
        step1_parsed, transcript=raw_transcript, master=master, ctx=ctx
    )
    step1_parsed[_LATERALITA_POSTPROCESS_FLAG] = True
    try:
        from core.interventi_motivazioni_chiarimenti import (
            arricchisci_step1_con_chiarimenti_motivazione_intervento,
        )

        arricchisci_step1_con_chiarimenti_motivazione_intervento(
            step1_parsed, transcript=raw_transcript
        )
    except Exception:
        pass


def applica_testo_anamnesi_operatore(
    db,
    paziente_id: str,
    *,
    distretto: str,
    testo: str,
    colloquio_id: Optional[Any] = None,
    analisi_id: Optional[Any] = None,
    chiarimento_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Applica modifica diretta del testo anamnestico (senza obbligo di pulsante S/D).
    Se il testo contiene lateralità esplicita → conferma; altrimenti aggiorna SOAP/storia e chiude l'avviso.
    """
    testo = str(testo or "").strip()
    dist = (distretto or "").strip().lower()
    if not testo or not dist:
        return {"ok": False, "error": "testo o distretto mancante"}

    lat = _lateralita_da_testo_per_distretto(testo, dist)
    if lat:
        res = registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=dist,
            lato=lat,
            testo_origine=testo,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            chiarimento_id=chiarimento_id,
            prefer_testo_operatore=True,
        )
        if res.get("ok"):
            res["message"] = f"Testo applicato con lateralità **{lat}**."
        return res

    canonico = testo
    if colloquio_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cur.fetchone()
                if row and row[0]:
                    s1 = json.loads(row[0])
                    if isinstance(s1, dict):
                        estr = s1.get("estratto_strutturato")
                        if not isinstance(estr, dict):
                            estr = {}
                            s1["estratto_strutturato"] = estr
                        raw = estr.get("anamnesi_patologica_remota")
                        lines = [str(x).strip() for x in raw] if isinstance(raw, list) else []
                        nuove: List[str] = []
                        replaced = False
                        for ln in lines:
                            if (
                                not replaced
                                and dist in ln.lower()
                                and (_RX_INTERVENTO.search(ln) or dist in ln.lower())
                            ):
                                nuove.append(canonico)
                                replaced = True
                                continue
                            if ln:
                                nuove.append(ln)
                        if not replaced:
                            nuove.insert(0, canonico)
                        estr["anamnesi_patologica_remota"] = nuove
                        cur.execute(
                            "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                            (json.dumps(s1, ensure_ascii=False), colloquio_id),
                        )
                        conn.commit()
        except Exception:
            pass
        _chiudi_chiarimento_step1_in_db(
            db,
            colloquio_id,
            distretto=dist,
            stato="risolto_testo_clinico",
            motivo="Testo anamnestico corretto dall'operatore",
        )

    n = 0
    if analisi_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT analisi_soap FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
                if row and row[0]:
                    soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                    if isinstance(soap, dict):
                        sub = soap.setdefault("subjective", {})
                        if not isinstance(sub, dict):
                            sub = {}
                            soap["subjective"] = sub
                        storia = str(sub.get("storia_clinica") or "")
                        d_esc = re.escape(dist)
                        if re.search(rf"(?i)\b{d_esc}\b", storia):
                            righe = [r.strip() for r in storia.split("\n") if r.strip()]
                            nuove = []
                            sost = False
                            for r in righe:
                                if not sost and re.search(rf"(?i)\b{d_esc}\b", r):
                                    nuove.append(canonico)
                                    sost = True
                                else:
                                    nuove.append(r)
                            if not sost:
                                nuove.append(canonico)
                            sub["storia_clinica"] = "\n".join(nuove)
                        else:
                            sub["storia_clinica"] = (
                                f"{storia}\n{canonico}".strip() if storia else canonico
                            )
                        sub["storia_clinica_operatore"] = True
                        cur.execute(
                            "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                            (json.dumps(soap, ensure_ascii=False), analisi_id),
                        )
                        conn.commit()
                        n = 1
        except Exception:
            pass

    if analisi_id is not None and n:
        _imposta_flag_edit_operatore_subjective(db, analisi_id, storia=True)

    return {
        "ok": True,
        "message": "Testo anamnestico aggiornato in Storia clinica; avviso lateralità chiuso.",
        "soap_aggiornate": n,
    }


def _lateralita_da_testo_per_distretto(testo: str, distretto: str) -> Optional[str]:
    """Estrae sinistra/destra/bilaterale da testo clinico (storia/S) per un distretto."""
    dist = (distretto or "").strip().lower()
    if not dist or not str(testo or "").strip():
        return None
    for frase in _frasi_narrativa(str(testo)):
        low = frase.lower()
        if dist not in low and not (
            dist == "coscia" and re.search(r"(?i)\bcosci\w*\b", frase)
        ):
            continue
        if re.search(r"(?i)\b(?:bilater|ambedue|entramb[ie])\b", frase):
            return "bilaterale"
        lat = _lat_da_markers(lateralita_markers(frase))
        if lat:
            return lat
    return None


def _testo_clinico_da_soap(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return ""
    parts: List[str] = []
    for key in ("storia_clinica", "descrizione_sintomi"):
        val = sub.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
        elif isinstance(val, list):
            for x in val:
                if isinstance(x, str) and x.strip():
                    parts.append(x.strip())
    return "\n".join(parts)


def risolvi_chiarimenti_lateralita_da_soap_subjective(
    db,
    *,
    colloquio_id: Any,
    paziente_id: str,
    soap: Any,
) -> int:
    """
    Chiude i chiarimenti pending se storia clinica / S contiene lateralità esplicita.
    Restituisce il numero di chiarimenti risolti.
    """
    if not db or colloquio_id is None or not paziente_id:
        return 0
    testo = _testo_clinico_da_soap(soap)
    if not testo.strip():
        return 0
    pending = carica_chiarimenti_pending_da_db(
        db, colloquio_id=colloquio_id, paziente_id=paziente_id
    )
    master: Dict[str, Any] = {}
    try:
        master = _carica_master_esteso(db, paziente_id)
    except Exception:
        pass
    gia_confermati = _distretti_gia_confermati(master)
    n = 0
    for c in pending:
        if not isinstance(c, dict):
            continue
        dist = str(c.get("distretto") or "").strip()
        if not dist:
            continue
        if dist.lower() in gia_confermati:
            continue
        lat = _lateralita_da_testo_per_distretto(testo, dist)
        if not lat:
            continue
        res = registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=dist,
            lato=lat,
            testo_origine=str(c.get("testo_step1") or ""),
            colloquio_id=colloquio_id,
            chiarimento_id=str(c.get("id") or ""),
        )
        if res.get("ok"):
            n += 1
    return n


def _chiudi_chiarimento_step1_in_db(
    db,
    colloquio_id: Any,
    *,
    distretto: str,
    stato: str,
    motivo: str,
) -> None:
    if not db or colloquio_id is None:
        return
    dist = (distretto or "").strip().lower()
    if not dist:
        return
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return
            s1 = json.loads(row[0])
            if not isinstance(s1, dict):
                return
            ch = s1.get("chiarimenti_lateralita")
            if not isinstance(ch, list):
                ch = []
            ch = [
                c
                for c in ch
                if not (isinstance(c, dict) and str(c.get("distretto") or "").lower() == dist)
            ]
            ch.append(
                {
                    "id": f"{dist}_chiuso",
                    "distretto": dist,
                    "motivo": motivo,
                    "stato": stato,
                }
            )
            s1["chiarimenti_lateralita"] = ch
            ui = s1.get("uncertain_items")
            if isinstance(ui, list):
                s1["uncertain_items"] = [
                    x
                    for x in ui
                    if not (
                        isinstance(x, dict)
                        and x.get("tipo") == "lateralita_anamnesi"
                        and dist in str(x.get("motivo") or "").lower()
                    )
                ]
            cur.execute(
                "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                (json.dumps(s1, ensure_ascii=False), colloquio_id),
            )
            conn.commit()
    except Exception:
        pass


def chiudi_chiarimenti_lateralita_dopo_validazione_cartella(
    db,
    *,
    paziente_id: str,
    colloquio_id: Optional[Any] = None,
) -> int:
    """
    Dopo SOP-003: chiude i chiarimenti pending senza imporre un lato
    (l'operatore ha validato la cartella così com'è).
    """
    if not db or not paziente_id:
        return 0
    ids: List[Any] = []
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            if colloquio_id is not None:
                ids = [colloquio_id]
            else:
                cur.execute(
                    "SELECT id FROM colloqui WHERE paziente_id = ? ORDER BY data_colloquio DESC",
                    (paziente_id,),
                )
                ids = [r[0] for r in cur.fetchall() if r and r[0] is not None]
    except Exception:
        return 0
    n = 0
    motivo = "Chiuso dopo validazione cartella (SOP-003)"
    for cid in ids:
        pending = carica_chiarimenti_pending_da_db(
            db, colloquio_id=cid, paziente_id=paziente_id, skip_validazione_check=True
        )
        for c in pending:
            dist = str(c.get("distretto") or "").strip()
            if not dist:
                continue
            _chiudi_chiarimento_step1_in_db(
                db,
                cid,
                distretto=dist,
                stato="ignorato_validazione",
                motivo=motivo,
            )
            n += 1
    return n


_CATEGORIA_A_ESTRATTO_KEY: Dict[str, str] = {
    "sintomo": "sintomi_attuali",
    "storia_recente": "storia_recente_problema_attuale",
    "anamnesi_remota": "anamnesi_patologica_remota",
    "reperto": "reperti_obiettivi_terapista",
    "piano": "piano_esplicito",
}


def build_estratto_strutturato_da_clinical_facts(
    clinical_facts: Optional[List[Dict[str, Any]]],
) -> Dict[str, List[str]]:
    """Ricostruisce ``estratto_strutturato`` minimo da ``clinical_facts`` (analisi senza Step 1 DB)."""
    if not isinstance(clinical_facts, list):
        return {}
    estr: Dict[str, List[str]] = {}
    seen: set[tuple[str, str]] = set()
    for item in clinical_facts:
        if not isinstance(item, dict):
            continue
        key = str(item.get("_array_key") or "").strip()
        if not key:
            key = _CATEGORIA_A_ESTRATTO_KEY.get(
                str(item.get("categoria") or "").strip().lower(), ""
            )
        if not key:
            continue
        text = str(item.get("testo_grezzo") or item.get("testo") or "").strip()
        if not text:
            continue
        sig = (key, text.lower())
        if sig in seen:
            continue
        seen.add(sig)
        estr.setdefault(key, []).append(text)
    return estr


def _carica_clinical_source_da_analisi(
    db,
    *,
    colloquio_id: Any,
    analisi_id: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    if not db or colloquio_id is None:
        return None
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            if analisi_id is not None:
                cur.execute(
                    "SELECT clinical_source_json FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
            else:
                cur.execute(
                    "SELECT clinical_source_json FROM analisi "
                    "WHERE colloquio_id = ? ORDER BY data_analisi DESC, id DESC LIMIT 1",
                    (colloquio_id,),
                )
            row = cur.fetchone()
        if not row or not row[0]:
            return None
        raw = row[0]
        if isinstance(raw, str):
            data = json.loads(raw)
        elif isinstance(raw, dict):
            data = raw
        else:
            return None
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def ricostruisci_step1_da_contesto(
    db,
    *,
    colloquio_id: Any,
    paziente_id: Optional[str] = None,
    clinical_source_json: Optional[Dict[str, Any]] = None,
    analisi_id: Optional[Any] = None,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Step 1 minimo quando ``step1_clinical_extract_json`` manca (gate fallito o path degraded).

    Fonti: clinical_source dell'analisi (``clinical_facts``), baseline Step 1 precedente,
    poi pipeline S-LAT (depura inferenze + chiarimenti pending).
    """
    step1: Dict[str, Any] = {}
    if not db or colloquio_id is None:
        return step1

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json, testo_colloquio_grezzo, testo_colloquio "
                "FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
        if row and row[0]:
            loaded = json.loads(row[0])
            if isinstance(loaded, dict):
                step1 = dict(loaded)
        if row:
            grezzo = str(row[1] or "").strip()
            transcript = grezzo or transcript or str(row[2] or "").strip()
            if grezzo:
                step1.setdefault("_testo_colloquio_grezzo", grezzo)
    except Exception:
        pass

    cs = clinical_source_json if isinstance(clinical_source_json, dict) else None
    if cs is None:
        cs = _carica_clinical_source_da_analisi(
            db, colloquio_id=colloquio_id, analisi_id=analisi_id
        )

    estr = step1.get("estratto_strutturato")
    if not isinstance(estr, dict) or not any(
        isinstance(v, list) and v for v in estr.values()
    ):
        if cs:
            cf = cs.get("clinical_facts") or []
            built = build_estratto_strutturato_da_clinical_facts(cf)
            if built:
                step1["estratto_strutturato"] = built
            for field in ("clinical_facts", "clinical_medical_reasoning", "facts"):
                if cs.get(field) and not step1.get(field):
                    step1[field] = cs[field]

    baseline_prev = None
    if paziente_id:
        try:
            from core.step1_evolutivo import load_previous_step1_parsed

            baseline_prev = load_previous_step1_parsed(db, str(paziente_id), colloquio_id)
        except Exception:
            pass

    master = None
    if paziente_id:
        try:
            master = _carica_master_esteso(db, str(paziente_id))
        except Exception:
            pass

    if transcript.strip() or step1.get("estratto_strutturato"):
        try:
            soap_inj = _carica_soap_da_analisi(
                db, analisi_id=analisi_id, colloquio_id=colloquio_id
            )
            _inietta_soap_in_step1(step1, soap_inj)
            applica_postprocess_lateralita_step1(
                step1,
                transcript=transcript,
                master=master,
                baseline_prev=baseline_prev,
            )
        except Exception:
            pass

    # LTR-1: follow-up con seduta precedente — evita prima_visita_reconciliation su Step 1 ricostruito.
    _evo_baseline = baseline_prev
    if _evo_baseline and paziente_id and colloquio_id:
        try:
            from core.step1_longitudinale import ha_analisi_precedente

            if ha_analisi_precedente(
                db=db,
                paziente_id=str(paziente_id),
                colloquio_id=colloquio_id,
            ):
                step1["_step1_modalita"] = "evolutiva"
                step1["_step1_baseline_present"] = True
        except Exception:
            pass

    # Recovery slot + clinical_facts dall'estratto finale (non lasciare stub solo-anamnesi).
    if transcript.strip() or step1.get("_testo_colloquio_grezzo"):
        try:
            from core.step1_pipeline import sanitize_step1_parsed_inplace

            sanitize_step1_parsed_inplace(
                step1,
                transcript=transcript
                or str(step1.get("_testo_colloquio_grezzo") or ""),
            )
            step1["_step1_source"] = step1.get("_step1_source") or "reconstructed"
        except Exception:
            pass

    if _evo_baseline and step1.get("_step1_modalita") == "evolutiva":
        try:
            from core.step1_evolutivo import apply_step1_evolutivo_postprocess_inplace

            apply_step1_evolutivo_postprocess_inplace(step1, _evo_baseline)
        except Exception:
            pass

    return step1


def ensure_step1_lateralita_da_clinical_source(
    db,
    colloquio_id: Any,
    clinical_source_json: Optional[Dict[str, Any]],
    *,
    paziente_id: Optional[str] = None,
) -> bool:
    """
    Persiste Step 1 minimo sul colloquio se assente, così S-LAT resta disponibile post-analisi.
    """
    if not db or colloquio_id is None or not isinstance(clinical_source_json, dict):
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if row and row[0] and str(row[0]).strip():
                return False
    except Exception:
        return False

    step1 = ricostruisci_step1_da_contesto(
        db,
        colloquio_id=colloquio_id,
        paziente_id=paziente_id,
        clinical_source_json=clinical_source_json,
    )
    estr = step1.get("estratto_strutturato")
    if not isinstance(estr, dict) or not any(isinstance(v, list) and v for v in estr.values()):
        return False

    try:
        blob = json.dumps(step1, ensure_ascii=False)
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                UPDATE colloqui
                SET step1_clinical_extract_json = ?,
                    step1_clinical_extract_updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                  AND (step1_clinical_extract_json IS NULL OR TRIM(step1_clinical_extract_json) = '')
                """,
                (blob, colloquio_id),
            )
            conn.commit()
            return cur.rowcount > 0
    except Exception:
        return False


def carica_chiarimenti_pending_da_db(
    db,
    *,
    colloquio_id: Any,
    paziente_id: Optional[str] = None,
    analisi_id: Optional[Any] = None,
    skip_validazione_check: bool = False,
) -> List[Dict[str, Any]]:
    """Chiarimenti lateralità ancora da confermare per un colloquio."""
    if not db or colloquio_id is None:
        return []
    if not skip_validazione_check:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                if analisi_id is not None:
                    cur.execute(
                        "SELECT validato_da_user_id FROM analisi WHERE id = ?",
                        (analisi_id,),
                    )
                else:
                    cur.execute(
                        "SELECT validato_da_user_id FROM analisi "
                        "WHERE colloquio_id = ? ORDER BY data_analisi DESC, id DESC LIMIT 1",
                        (colloquio_id,),
                    )
                row = cur.fetchone()
                if row and row[0] is not None:
                    return []
        except Exception:
            pass
    step1: Dict[str, Any] = {}
    transcript = ""
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json, testo_colloquio_grezzo, testo_colloquio "
                "FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if row:
                if row[0]:
                    loaded = json.loads(row[0])
                    if isinstance(loaded, dict):
                        step1 = loaded
                grezzo = str(row[1] or "").strip()
                transcript = grezzo or str(row[2] or "")
                if grezzo and isinstance(step1, dict):
                    step1.setdefault("_testo_colloquio_grezzo", grezzo)
    except Exception:
        return []

    estr = step1.get("estratto_strutturato") if isinstance(step1, dict) else None
    if not isinstance(step1, dict) or not isinstance(estr, dict) or not any(
        isinstance(v, list) and v for v in estr.values()
    ):
        step1 = ricostruisci_step1_da_contesto(
            db,
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            analisi_id=analisi_id,
            transcript=transcript,
        )
        if not transcript.strip():
            transcript = str(step1.get("_testo_colloquio_grezzo") or "").strip()

    master: Dict[str, Any] = {}
    if paziente_id:
        try:
            master = _carica_master_esteso(db, paziente_id)
        except Exception:
            pass

    confermati = _distretti_lateralita_chiusa_ufficiale(step1, master=master)

    # Sempre ri-rileva: la lista salvata può essere stale (postprocess prima dell'enrich).
    pending_stored = step1.get("chiarimenti_lateralita")
    if not isinstance(pending_stored, list):
        pending_stored = []
    pending_live = rileva_chiarimenti_lateralita(
        step1, transcript=transcript, master=master
    )
    pending = _merge_chiarimenti_lateralita(pending_stored, pending_live)

    soap_ctx = _carica_soap_da_analisi(
        db, analisi_id=analisi_id, colloquio_id=colloquio_id
    )
    if isinstance(soap_ctx, dict):
        risolti_op = _distretti_chiarimento_risolto_operatore(step1)
        pending = _merge_pending_lateralita(
            pending,
            rileva_chiarimenti_lateralita_sintomi(
                soap_ctx,
                master=master,
                step1_parsed=step1,
                escludi_distretti=risolti_op,
            ),
        )

    return [
        c
        for c in pending
        if isinstance(c, dict)
        and str(c.get("stato") or "pending") not in _STATI_CHIARIMENTO_CHIUSI
        and str(c.get("distretto") or "").lower() not in confermati
    ]

