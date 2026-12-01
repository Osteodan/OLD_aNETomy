# -*- coding: utf-8 -*-
"""
Dizionario lessicale unificato: linguaggio naturale del terapista → Tc (0–3).

Gerarchia deterministica:
  1. Grado esplicito (TART N, Grado N, etichetta tra parentesi, C4: 2)
  2. Negazioni / normalità → 0 (priorità su altri match)
  3. Max tra livelli lessicali 1–3
  4. Intensificatori (+1, max 3) se base > 0
  5. Default 0 (nessun match clinico)
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

# --- Livello 0: negazioni / normalità ---
_RX_NEGAZIONE = re.compile(
    r"(?i)\b("
    r"normale|fisiologic\w*|negativo|"
    r"ottim[oaie]|nella\s+norma|nei\s+limiti|"
    r"non\s+dolorabile|non\s+dolente|"
    r"non\s+alterat\w*|senza\s+disfunzion\w*|non\s+in\s+disfunzion\w*|"
    r"non\s+necessit\w*|senza\s+necessit\w*|"
    r"non\s+presenta(?:no)?|"
    r"assenza\s+di|"
    r"senza\s+(?:gonfiore|edema|dolore|dolorabilit\w*)|"
    r"n[eé]\s+dolor|"
    r"liber[oa]"
    r")\b"
)

# --- Livelli 1–3: radici (stem) ---
# Ogni reperto clinico positivo deve produrre Tc≥1 (così diventa una DS): oltre a
# tensione/rigidità includiamo dolore, dolorabilità, tessuto teso, sensibilità, ecc.
_PATTERNS_L1: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\btension\w*\b"),
    re.compile(r"(?i)\btes[oaei]\b"),               # muscolo teso/tesa/tese/tesi
    re.compile(r"(?i)\bdolor\w*\b"),                # dolore, dolorabile, dolorabilità, doloroso
    re.compile(r"(?i)\bdolen\w*\b"),                # dolente, dolenzia
    re.compile(r"(?i)\bdolorabil\w*\b"),
    re.compile(r"(?i)\bsensibil\w*\b"),             # sensibilità / sensibile alla palpazione
    re.compile(r"(?i)\bindolenzi\w*\b"),
    re.compile(r"(?i)\bliev\w*\b"),
    re.compile(r"(?i)\bfastidi\w*\b"),
    re.compile(r"(?i)\baccenn\w*\b"),
    re.compile(r"(?i)\bminim\w*\b"),
    # Reperti articolari/ROM: una limitazione o un deficit di movimento È un reperto
    # (anche senza dolore), quindi deve produrre Tc≥1 → diventa DS.
    re.compile(r"(?i)\blimitat\w*\b"),                # estensione/flessione limitata
    re.compile(r"(?i)\blimitazion\w*\b"),             # limitazione del movimento
    re.compile(r"(?i)\bdeficit\w*\b"),                # deficit di estensione
    re.compile(r"(?i)\bipomobil\w*\b"),               # ipomobilità
    re.compile(r"(?i)\brestriz\w*\b"),                # restrizione di movimento
    re.compile(r"(?i)\bridott\w*\b"),                 # escursione/ROM ridotto/a
    re.compile(r"(?i)\bincomplet\w*\b"),              # estensione incompleta
    re.compile(r"(?i)\bnon\s+complet\w*\b"),          # estensione non completa
    # Shorthand osteopatico / giudizio clinico positivo (nota d'esame → DS)
    re.compile(r"(?i)\briordin\w*\b"),                # riordino / da riordinare
    re.compile(r"(?i)\bdisfunzion\w*\b"),             # in disfunzione
    re.compile(r"(?i)\balterat\w*\b"),                # alterata / alterazione
    re.compile(r"(?i)\balterazion\w*\b"),
    re.compile(r"(?i)\bnecessit\w*\s+di\s+(?:riordin|trattament|lavor)"),
    re.compile(r"(?i)\bda\s+(?:trattare|lavorare|sbloccare|riordinare)\b"),
    re.compile(r"(?i)\bfuori\s+(?:asse|posto)\b"),
    re.compile(r"(?i)\bnon\s+in\s+asse\b"),
    re.compile(r"(?i)\bdisallineat\w*\b"),
    re.compile(r"(?i)\bmal\s+allineat\w*\b"),
    re.compile(r"(?i)\bdens\w*\b"),                   # denso / densità
    # Pattern motorio / test funzionali (note d'esame O senza TART numerico)
    re.compile(r"(?i)\bdisorganizz\w*\b"),
    re.compile(r"(?i)\basimmetr\w*\b"),
    re.compile(r"(?i)\basimetri\w*\b"),
    re.compile(r"(?i)\bpattern\s+motor"),
    re.compile(r"(?i)\bpositiv[oaie]\b"),             # test positivo / Lasègue positivo
    re.compile(r"(?i)\bcompenso\w*\b"),
    re.compile(r"(?i)\banticipation\w*\b"),
    re.compile(r"(?i)\bguarding\b"),
    re.compile(r"(?i)\bclaudic\w*\b"),
)

_PATTERNS_L2: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\brigid\w*\b"),
    re.compile(r"(?i)\blimitazione\s+evidente\b"),
    re.compile(r"(?i)\bmoderat\w*\b"),
    re.compile(r"(?i)\bresistenz\w*\b"),
    re.compile(r"(?i)\bcontrattur\w*\b"),           # contrattura muscolare
    re.compile(r"(?i)\biperton\w*\b"),              # ipertono / ipertonia
    re.compile(r"(?i)\bspasm\w*\b"),
    re.compile(r"(?i)\bgonfi\w*\b"),                # gonfio / gonfiore
    re.compile(r"(?i)\bedem\w*\b"),                 # edema / edematoso
    re.compile(r"(?i)\btumefa\w*\b"),               # tumefatto / tumefazione
    re.compile(r"(?i)\bversament\w*\b"),
    re.compile(r"(?i)\biperlass\w*\b"),             # iperlassità articolare
    re.compile(r"(?i)\blassit\w*\b"),
    re.compile(r"(?i)\binstabil\w*\b"),
    re.compile(r"(?i)\bcompress\w*\b"),             # compressione / compresso
)

_PATTERNS_L3: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bblocc\w*\b"),
    re.compile(r"(?i)\bsever\w*\b"),
    re.compile(r"(?i)\bmarcat\w*\b"),
    re.compile(r"(?i)\bcongest\w*\b"),
)

_RX_INTENSIFICATORE = re.compile(
    r"(?i)\b(?:molto|significativ\w*|notevole|assai)\b"
)

# --- Fattori TART separati ---------------------------------------------------
# Il Tc non è solo "texture": è la SINTESI dei quattro fattori che caratterizzano
# la TART. Ogni fattore ha un proprio lessico con livello intrinseco (1–3); i
# qualificatori generici (lieve/moderato/marcato) e gli intensificatori (molto…)
# modulano il fattore EFFETTIVAMENTE presente nel testo.
#   T  = Tissue texture  (alterazione del tessuto)
#   A  = Asymmetry       (asimmetria / atteggiamento)
#   R  = Restriction     (restrizione di mobilità / ROM)
#   Tn = Tenderness      (dolorabilità alla pressione)
_FATTORE_TEXTURE: Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...] = (
    (1, (
        re.compile(r"(?i)\btension\w*\b"),
        re.compile(r"(?i)\btes[oaei]\b"),               # teso/tesa/tese/tesi
        re.compile(r"(?i)\bdens\w*\b"),                 # tessuto denso / densità
        re.compile(r"(?i)\balterat\w*\b"),              # tessuto/segmento alterato
        re.compile(r"(?i)\balterazion\w*\b"),
    )),
    (2, (
        re.compile(r"(?i)\bcontrattur\w*\b"),
        re.compile(r"(?i)\biperton\w*\b"),
        re.compile(r"(?i)\bspasm\w*\b"),
        re.compile(r"(?i)\bgonfi\w*\b"),
        re.compile(r"(?i)\bedem\w*\b"),
        re.compile(r"(?i)\btumefa\w*\b"),
        re.compile(r"(?i)\bversament\w*\b"),
        re.compile(r"(?i)\bindur\w*\b"),
        re.compile(r"(?i)\bfibros\w*\b"),
        re.compile(r"(?i)\biperlass\w*\b"),
        re.compile(r"(?i)\blassit\w*\b"),
        re.compile(r"(?i)\binstabil\w*\b"),
        re.compile(r"(?i)\bcompress\w*\b"),             # compressione / compresso
    )),
    (3, (
        re.compile(r"(?i)\bcongest\w*\b"),
    )),
)
_FATTORE_ASIMMETRIA: Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...] = (
    (1, (
        re.compile(r"(?i)\basimmetr\w*\b"),
        re.compile(r"(?i)\basimetri\w*\b"),
        re.compile(r"(?i)\bslivell\w*\b"),
        re.compile(r"(?i)\bruotat\w*\b"),
        re.compile(r"(?i)\bdeviat\w*\b"),
        re.compile(r"(?i)\bdismetr\w*\b"),
        re.compile(r"(?i)\binclinat\w*\b"),
        re.compile(r"(?i)\bscoliotic\w*\b"),
        re.compile(r"(?i)\bpi[uù]\s+(?:alt|bass)\w*\b"),  # «spalla più alta/bassa»
        re.compile(r"(?i)\bfuori\s+(?:asse|posto)\b"),
        re.compile(r"(?i)\bnon\s+in\s+asse\b"),
        re.compile(r"(?i)\bdisallineat\w*\b"),
        re.compile(r"(?i)\bmal\s+allineat\w*\b"),
        # Pattern motorio / organizzazione del movimento (note d'esame O)
        re.compile(r"(?i)\bdisorganizz\w*\b"),
        re.compile(r"(?i)\bpattern\s+motor"),
        re.compile(r"(?i)\bcompenso\w*\b"),
        re.compile(r"(?i)\bclaudic\w*\b"),
        re.compile(r"(?i)\bguarding\b"),
    )),
)
_FATTORE_RESTRIZIONE: Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...] = (
    (1, (
        re.compile(r"(?i)\blimitat\w*\b"),
        re.compile(r"(?i)\blimitazion\w*\b"),
        re.compile(r"(?i)\bipomobil\w*\b"),
        re.compile(r"(?i)\brestriz\w*\b"),
        re.compile(r"(?i)\bridott\w*\b"),
        re.compile(r"(?i)\bincomplet\w*\b"),
        re.compile(r"(?i)\bnon\s+complet\w*\b"),
        re.compile(r"(?i)\bdeficit\w*\b"),
        # Giudizio clinico osteopatico = DS positiva (anche senza «tensione/dolore»)
        re.compile(r"(?i)\briordin\w*\b"),              # «Necessita di riordino»
        re.compile(r"(?i)\bdisfunzion\w*\b"),           # «in disfunzione»
        re.compile(r"(?i)\bnecessit\w*\s+di\s+(?:riordin|trattament|lavor)"),
        re.compile(r"(?i)\bda\s+(?:trattare|lavorare|sbloccare|riordinare)\b"),
        # Test ortopedici/neurologici positivi in nota d'esame
        re.compile(r"(?i)\bpositiv[oaie]\b"),
        re.compile(r"(?i)\blasegue\b"),
        re.compile(r"(?i)\blasègue\b"),
        re.compile(r"(?i)\bslump\b"),
        re.compile(r"(?i)\bspurling\b"),
    )),
    (2, (
        re.compile(r"(?i)\brigid\w*\b"),
        re.compile(r"(?i)\bresistenz\w*\b"),
        re.compile(r"(?i)\blimitazione\s+evidente\b"),
    )),
    (3, (
        re.compile(r"(?i)\bblocc\w*\b"),
    )),
)
_FATTORE_TENDERNESS: Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...] = (
    (1, (
        re.compile(r"(?i)\bdolor\w*\b"),
        re.compile(r"(?i)\bdolen\w*\b"),
        re.compile(r"(?i)\bdolorabil\w*\b"),
        re.compile(r"(?i)\bsensibil\w*\b"),
        re.compile(r"(?i)\bindolenzi\w*\b"),
        re.compile(r"(?i)\bfastidi\w*\b"),
    )),
    (2, (
        re.compile(r"(?i)\btrigger\s*point\w*\b"),
    )),
)
_FATTORI_TART: Tuple[Tuple[str, Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...]], ...] = (
    ("T", _FATTORE_TEXTURE),
    ("A", _FATTORE_ASIMMETRIA),
    ("R", _FATTORE_RESTRIZIONE),
    ("Tenderness", _FATTORE_TENDERNESS),
)

_RX_TART_ESPLICITO = re.compile(
    r"(?i)\btart\s*(?:[:=]?\s*)?([0-3])\b"
)
_RX_GRADO_ESPLICITO = re.compile(
    r"(?i)\bgrado\s*(?:[:=]?\s*)?([0-3])\b"
)
_RX_TC_ESPLICITO = re.compile(
    r"(?i)\btc\s*(?:[:=]?\s*)?([0-3])\b"
)
_RX_NODO_COLON_VALORE = re.compile(
    r"(?i)^[^:]+:\s*([0-3])\s*$"
)

_LABEL_LIVELLO: Tuple[Tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"(?i)\b(?:lieve|minim\w*|legger\w*)\b"), 1),
    (re.compile(r"(?i)\bmoderat\w*\b"), 2),
    (re.compile(r"(?i)\b(?:marc\w*|sever\w*|grav\w*|blocc\w*)\b"), 3),
)

_DESCRITTORI_LIVELLO: Tuple[Tuple[int, str], ...] = (
    (3, "Marcata restrizione / blocco (G3)"),
    (2, "Rigidità / limitazione moderata"),
    (1, "Tensione / reperto lieve"),
    (0, "Assente / nella norma"),
)


def _clamp_tc(val: int) -> int:
    return max(0, min(3, int(val)))


def _livello_da_patterns(testo: str, patterns: Tuple[re.Pattern[str], ...]) -> bool:
    return any(p.search(testo) for p in patterns)


def _livello_base_da_lessico(testo: str) -> int:
    """Max tra L1, L2, L3 (senza intensificatori)."""
    livello = 0
    if _livello_da_patterns(testo, _PATTERNS_L1):
        livello = max(livello, 1)
    if _livello_da_patterns(testo, _PATTERNS_L2):
        livello = max(livello, 2)
    if _livello_da_patterns(testo, _PATTERNS_L3):
        livello = max(livello, 3)
    return livello


def _applica_intensificatori(testo: str, base: int) -> int:
    if base <= 0:
        return base
    if _RX_INTENSIFICATORE.search(testo):
        return _clamp_tc(base + 1)
    return base


def parse_grado_esplicito(testo: str) -> Optional[int]:
    """
    TART N, Grado N, Tc N, (moderato), oppure «Distretto: 2» a fine riga.
    """
    s = str(testo or "").strip()
    if not s:
        return None

    for rx in (_RX_TART_ESPLICITO, _RX_GRADO_ESPLICITO, _RX_TC_ESPLICITO):
        m = rx.search(s)
        if m:
            return _clamp_tc(int(m.group(1)))

    m = _RX_NODO_COLON_VALORE.match(s)
    if m:
        return _clamp_tc(int(m.group(1)))

    try:
        from core.soap_valori_scanditi import _split_riga_nodo_valore

        pair = _split_riga_nodo_valore(s)
        if pair:
            return _clamp_tc(pair[1])
    except Exception:
        pass

    for rx_paren in re.finditer(r"\(([^)]+)\)", s):
        chunk = rx_paren.group(1)
        for rx_label, lvl in _LABEL_LIVELLO:
            if rx_label.search(chunk):
                return _clamp_tc(lvl)

    return None


def ha_negazione_o_normalita(testo: str) -> bool:
    return bool(_RX_NEGAZIONE.search(str(testo or "")))


def _livello_generico_qualificatore(testo: str) -> int:
    """Massimo livello dai qualificatori generici (lieve/moderato/marcato…)."""
    livello = 0
    for rx_label, lvl in _LABEL_LIVELLO:
        if rx_label.search(testo):
            livello = max(livello, lvl)
    return livello


def _livello_fattore(testo: str, spec: Tuple[Tuple[int, Tuple[re.Pattern[str], ...]], ...]) -> int:
    """Livello intrinseco (0–3) del fattore dai suoi stem specifici."""
    livello = 0
    for lvl, patterns in spec:
        if _livello_da_patterns(testo, patterns):
            livello = max(livello, lvl)
    return livello


def infer_tart_da_testo(testo: str) -> dict:
    """
    Coglie i quattro fattori TART dal testo e ne assegna un valore 0–3 ciascuno.

    Restituisce ``{"T": .., "A": .., "R": .., "Tenderness": ..}``.

    Logica:
      - grado esplicito (TART N / Tc N / «(moderato)») → numero globale, riportato
        sullo slot T (gli altri 0): l'operatore ha già sintetizzato un valore unico;
      - negazione/normalità → tutti 0;
      - altrimenti, per ogni fattore presente nel testo: livello intrinseco dello
        stem, elevato dal qualificatore generico (lieve/moderato/marcato) e
        dall'intensificatore (molto…).
    """
    out = {"T": 0, "A": 0, "R": 0, "Tenderness": 0}
    s = str(testo or "").strip()
    if not s:
        return out

    esplicito = parse_grado_esplicito(s)
    if esplicito is not None:
        out["T"] = esplicito
        return out

    if ha_negazione_o_normalita(s):
        return out

    generico = _livello_generico_qualificatore(s)
    intensifica = bool(_RX_INTENSIFICATORE.search(s))
    for nome, spec in _FATTORI_TART:
        base = _livello_fattore(s, spec)
        if base <= 0:
            continue
        base = max(base, generico)
        if intensifica:
            base = base + 1
        out[nome] = _clamp_tc(base)
    return out


def sintesi_tc_da_tart(tart: dict) -> int:
    """
    Tc di sintesi (0–3) dai quattro fattori = il fattore più severo (massimo).

    Scelta robusta su dati di colloquio (sparsi, 1–2 fattori per reperto): la
    somma SDSS (T+A+R+Tenderness, 0–12) resta disponibile come metrica di carico,
    ma la gravità della DS è guidata dal fattore dominante.
    """
    if not isinstance(tart, dict):
        return 0
    valori = []
    for k in ("T", "A", "R", "Tenderness", "t"):
        if k in tart:
            try:
                valori.append(_clamp_tc(int(round(float(tart.get(k) or 0)))))
            except (TypeError, ValueError):
                continue
    return max(valori) if valori else 0


def infer_tc_da_testo_clinico(testo: str) -> int:
    """
    Inferisce Tc 0–3 da testo libero (note d'esame, colloquio, DS note).

    Tc = sintesi (massimo) dei quattro fattori TART colti dal testo.
    """
    return sintesi_tc_da_tart(infer_tart_da_testo(testo))


def infer_tc_con_descrittore(testo: str) -> Tuple[int, Optional[str]]:
    """Come ``infer_tc_da_testo_clinico`` con etichetta umana per UI / Gemini."""
    tc = infer_tc_da_testo_clinico(testo)
    desc: Optional[str] = None
    for lvl, label in _DESCRITTORI_LIVELLO:
        if tc == lvl:
            desc = label
            break
    return tc, desc


def infer_tc_da_grado_e_label(grado: str, label: str) -> int:
    """Compat: riga «TART N (etichetta)» già parsata."""
    try:
        g = int(grado)
        if 0 <= g <= 3:
            return g
    except (TypeError, ValueError):
        pass
    lab = str(label or "").strip()
    if lab:
        tc, _ = infer_tc_con_descrittore(lab)
        if tc > 0:
            return tc
        # Etichetta = puro qualificatore di gravità (es. «marcato», «moderato»):
        # non è un fattore TART ma descrive la severità → usalo direttamente.
        generico = _livello_generico_qualificatore(lab)
        if generico > 0:
            return generico
    return 1 if lab else 0
