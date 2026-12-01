# -*- coding: utf-8 -*-
"""
Analisi di copertura anatomica sui colloqui grezzi.

Obiettivo: verificare se l'attuale impostazione di estrazione automatica di parti/moduli
anatomici risolve le possibilità che emergono dai colloqui reali, ed evidenziare le lacune.

Due analisi complementari:
  A) COPERTURA LESSICO: per un lessico anatomico clinico/laico di riferimento, conta le
     occorrenze nel corpus e verifica se la pipeline (risolutore reale) le ancora a un nodo.
  B) SCOPERTA DATA-DRIVEN: tokens che compaiono vicino a parole-sintomo (dolore, rigido,
     contrattura, blocco, teso, gonfio, infiammato…) e non sono già coperti/stopword.

Uso:
    python tools/analisi_copertura_anatomica.py "C:\\percorso\\cartella"
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.ds_da_note_esame import (
    _nodi_candidati_per_distretto,
    _rileva_distretto_canonico,
    load_master_df_default,
)
from core.master_nodo_resolve import nodo_specifico_e_voce_master_tabella

_CACHE = Path(__file__).resolve().parent / "_corpus_colloqui_cache.txt"
_RX_VERT = re.compile(r"^(C[1-7]|D(?:[1-9]|1[0-2])|L[1-5]|Sacro|Occipite)$", re.IGNORECASE)


# --------------------------------------------------------------------------- corpus
def leggi_corpus(root: Path) -> Tuple[str, int]:
    if _CACHE.is_file() and "--refresh" not in sys.argv:
        txt = _CACHE.read_text(encoding="utf-8")
        nfile = txt.count("\f") + 1
        return txt, nfile
    testi: List[str] = []
    n = 0
    for p in root.rglob("*.txt"):
        try:
            raw = p.read_bytes()
        except Exception:
            continue
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                testi.append(raw.decode(enc))
                break
            except Exception:
                continue
        n += 1
    corpus = "\f".join(testi).lower()
    try:
        _CACHE.write_text(corpus, encoding="utf-8")
    except Exception:
        pass
    return corpus, n


# --------------------------------------------------------------------------- lessico
# Lessico anatomico di riferimento (clinico + laico). Ogni voce: (etichetta, regex_corpus).
LESSICO: Tuple[Tuple[str, str], ...] = (
    # rachide / tronco
    ("collo", r"\bcoll[oi]\b"),
    ("nuca", r"\bnuca\b"),
    ("cervicale", r"\bcervical\w*"),
    ("dorsale/toracica", r"\b(?:dorsal\w*|toracic\w*|dorso)\b"),
    ("lombare", r"\blombar\w*"),
    ("schiena", r"\bschiena\b"),
    ("lombi/reni", r"\b(?:lombi|reni)\b"),
    ("sacro", r"\bsacr\w*"),
    ("coccige", r"\bcoccig\w*"),
    ("bacino", r"\bbacin\w*"),
    ("ileo/iliaca", r"\b(?:ileo|iliac\w*)\b"),
    ("sacroiliaca", r"\bsacro[-\s]?iliac\w*"),
    ("pube/inguine", r"\b(?:pube|inguin\w*)\b"),
    ("torace/petto", r"\b(?:torace|petto|sterno|costol\w*|costa)\b"),
    ("addome/pancia", r"\b(?:addome|addominal\w*|pancia|ombelic\w*)\b"),
    ("diaframma", r"\bdiaframm\w*"),
    ("scapola/omoplata", r"\b(?:scapol\w*|omoplat\w*)\b"),
    ("trapezio", r"\btrapezi\w*"),
    # arto superiore
    ("spalla", r"\bspall\w*"),
    ("clavicola", r"\bclavicol\w*"),
    ("braccio", r"\bbracci\w*"),
    ("avambraccio", r"\bavambracci\w*"),
    ("gomito", r"\bgomit\w*"),
    ("polso", r"\bpols[oi]\b"),
    ("mano", r"\bman[oi]\b"),
    ("dito/dita", r"\b(?:dit[oa]|pollic\w*)\b"),
    ("omero", r"\bomer\w*"),
    ("epicondilo", r"\bepicondil\w*"),
    # arto inferiore
    ("anca", r"\b(?:anc[ahe]|coxofemoral\w*|coxo[-\s]?femoral\w*)\b"),
    ("coscia", r"\bcosc\w*"),
    ("femore", r"\bfemor\w*"),
    ("ginocchio", r"\bginocchi\w*"),
    ("rotula", r"\brotul\w*"),
    ("menisco", r"\bmenisc\w*"),
    ("gamba", r"\bgamb[ae]\b"),
    ("polpaccio", r"\bpolpacc\w*"),
    ("tibia", r"\btibi\w*"),
    ("perone", r"\bperon\w*"),
    ("stinco", r"\bstinc\w*"),
    ("caviglia", r"\bcavigli\w*"),
    ("tallone/calcagno", r"\b(?:tallon\w*|calcagn\w*)\b"),
    ("piede", r"\bpied[ei]\b"),
    ("alluce", r"\balluc\w*"),
    ("tendine d'achille", r"\bachill\w*"),
    ("fascia plantare", r"\b(?:plantar\w*|fascite)\b"),
    ("gluteo/natica", r"\b(?:glute\w*|natic\w*)\b"),
    ("psoas", r"\bpsoas\b"),
    ("quadricipite", r"\bquadricip\w*"),
    ("ischiocrurali", r"\b(?:ischiocrural\w*|femorale\s+posteriore|hamstring)\w*"),
    ("adduttori", r"\badduttor\w*"),
    # cranio / testa
    ("testa/cranio", r"\b(?:test[ae]|crani\w*|capo)\b"),
    ("mandibola/mascella", r"\b(?:mandibol\w*|mascell\w*|maxillo\w*)\b"),
    ("atm", r"\batm\b|\btemporomandibol\w*"),
    ("tempia/temporale", r"\btempor\w*"),
    ("fronte/frontale", r"\bfrontal\w*"),
    ("occipite", r"\boccipit\w*"),
    ("sfenoide", r"\bsfenoid\w*"),
    ("occhio/orbita", r"\b(?:occhi\w*|orbit\w*)\b"),
    ("orecchio", r"\borecchi\w*"),
    ("seni/sinusite", r"\b(?:sinusit\w*|seni\s+paranasal\w*)\b"),
    # muscoli / fasce comuni
    ("scaleni", r"\bscalen\w*"),
    ("sternocleidomastoideo", r"\b(?:sternocleidomastoid\w*|scom\b)"),
    ("paravertebrali", r"\bparavertebr\w*"),
    ("piriforme", r"\bpiriform\w*"),
    ("fascia toracolombare", r"\btoracolombar\w*"),
    # visceri (spesso citati nei colloqui)
    ("stomaco", r"\bstomac\w*"),
    ("intestino/colon", r"\b(?:intestin\w*|colon|colite)\b"),
    ("fegato", r"\bfegat\w*"),
    ("vescica", r"\bvescic\w*"),
)


def costruisci_indice_master(df) -> dict:
    """token -> True per ogni parola che compare in un Nome_Nodo del master."""
    idx: dict = {}
    if df is None:
        return idx
    try:
        for nome in df["Nome_Nodo"].dropna().astype(str):
            for tok in re.findall(r"[a-zàèéìòù]{3,}", nome.lower()):
                idx[tok] = True
    except Exception:
        pass
    return idx


# stem→token del master per riconoscere termini laici/varianti
_SINONIMI_MASTER = {
    "polpaccio": "gastrocnemio",
    "stinco": "tibiale",
    "natica": "gluteo",
    "gluteo": "gluteo",
    "omoplata": "scapola",
    "tallone": "calcagno",
    "achille": "achilleo",
    "fronte": "frontale",
    "tempia": "temporale",
    "inguine": "inguinale",
}


def termine_nel_master(label: str, idx: dict) -> bool:
    base = label.split("/")[0].lower()
    for w in re.findall(r"[a-zàèéìòù]{3,}", base):
        stem = w[:-1] if len(w) > 4 else w
        if any(k.startswith(stem) for k in idx):
            return True
        syn = _SINONIMI_MASTER.get(w)
        if syn and any(k.startswith(syn[:5]) for k in idx):
            return True
    return False


def _candidato_reale(c: str, df) -> bool:
    """Un candidato è 'vero' solo se è un modulo, una vertebra/sacro/occipite o un Nome_Nodo master."""
    s = str(c).strip()
    if s.startswith("__MODULO__:"):
        return True
    if _RX_VERT.match(s):
        return True
    try:
        return bool(nodo_specifico_e_voce_master_tabella(s, df))
    except Exception:
        return False


def voce_risolta(label: str, df) -> Tuple[bool, str]:
    """True solo se la pipeline ancora il termine ad almeno un nodo/modulo REALE del master.

    Il risolutore, come ultimo fallback, rieccheggia il distretto stesso (non un nodo): quei
    casi vanno contati come LACUNE, non come coperture.
    """
    base = label.split("/")[0]
    for forma in (base, f"{base} destro", f"{base} destra"):
        try:
            cand = _nodi_candidati_per_distretto(forma, "rigido e dolente alla palpazione")
        except Exception:
            cand = []
        reali = [c for c in cand if _candidato_reale(c, df)]
        if reali:
            return True, ", ".join(str(x) for x in reali[:4])
    return False, ""


# --------------------------------------------------------------------------- collocazioni
TRIGGER = re.compile(
    r"(?i)\b(?:dolor\w*|dolent\w*|rigid\w*|contrattur\w*|blocc\w*|tes[oaei]|"
    r"gonfi\w*|infiamm\w*|tension\w*|fastidi\w*|fitt\w*|formicoli\w*|indolenzi\w*)\b"
)
STOPWORD = frozenset(
    """il lo la i gli le un uno una di a da in con su per tra fra e ed o ma se che chi cui non più
    molto poco tanto come quando dove perché anche pure già ancora sempre mai ecco cioè quindi
    allora però quasi sopra sotto dentro fuori qui qua lì là questo quello questa quella questi
    quelle suo sua sue suoi mio mia mie miei tuo tua sono era ho hai ha abbiamo avete hanno fa
    fare fatto detto dice dico sì no ok adesso poi prima dopo oggi ieri domani parte zona lato
    destra sinistra destro sinistro punto livello senso modo cosa cose volta volte giorno giorni
    settimana mese anno anni ore ora minuti po pò bene male meglio peggio tutto tutta tutti tutte
    si mi ti ci vi ne lei lui loro noi voi io tu del della dei delle degli al allo alla ai agli
    alle dal dalla nel nella sul sulla essere stato stata molto tipo verso paziente""".split()
)
PAROLA = re.compile(r"[a-zàèéìòùä]{4,}")


def collocazioni_sintomo(corpus: str, coperti: frozenset, top: int = 50) -> List[Tuple[str, int]]:
    tokens = PAROLA.findall(corpus)
    # indice posizioni dei trigger sul testo tokenizzato
    cnt: Counter = Counter()
    # ricostruzione finestra: scorri tokens, marca quelli entro ±3 da un trigger
    is_trig = [bool(TRIGGER.fullmatch(t)) for t in tokens]
    for i, t in enumerate(tokens):
        if t in STOPWORD or is_trig[i] or t in coperti:
            continue
        lo, hi = max(0, i - 3), min(len(tokens), i + 4)
        if any(is_trig[j] for j in range(lo, hi)):
            cnt[t] += 1
    return cnt.most_common(top)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0] if args else ".")
    corpus, nfile = leggi_corpus(root)
    df = load_master_df_default()
    print(f"# Corpus: {nfile} file .txt, {len(corpus):,} caratteri | master: {'ok' if df is not None else 'ASSENTE'}\n")

    idx = costruisci_indice_master(df)

    print("=" * 78)
    print("A) COPERTURA LESSICO ANATOMICO DI RIFERIMENTO")
    print("=" * 78)
    risolti, da_agganciare, assenti = [], [], []
    for label, rx in LESSICO:
        occ = len(re.findall(rx, corpus, re.IGNORECASE))
        if occ == 0:
            continue
        ok, esempio = voce_risolta(label, df)
        if ok:
            risolti.append((label, occ, esempio))
        elif termine_nel_master(label, idx):
            da_agganciare.append((label, occ, ""))
        else:
            assenti.append((label, occ, ""))

    print(f"\n-- [1] RISOLTE (ancorate a nodo/modulo reale) — {len(risolti)} --")
    for label, occ, esempio in sorted(risolti, key=lambda x: -x[1]):
        print(f"  {occ:6d}  {label:24s} -> {esempio}")

    print(
        f"\n-- [2] MAPPABILI ma NON agganciate (il master ha il nodo, manca la keyword) "
        f"— {len(da_agganciare)} --"
    )
    for label, occ, _ in sorted(da_agganciare, key=lambda x: -x[1]):
        print(f"  {occ:6d}  {label}")

    print(
        f"\n-- [3] ASSENTI nel master (servirebbe nuovo nodo o mappatura a modulo) "
        f"— {len(assenti)} --"
    )
    for label, occ, _ in sorted(assenti, key=lambda x: -x[1]):
        print(f"  {occ:6d}  {label}")

    coperti_tok = frozenset(
        re.sub(r"[^a-zàèéìòù].*$", "", lbl.split("/")[0]) for lbl, _, _ in risolti
    )
    print("\n" + "=" * 78)
    print("B) PAROLE FREQUENTI VICINO A SINTOMI (controllo: nessuna parte anatomica sfuggita)")
    print("=" * 78)
    for tok, occ in collocazioni_sintomo(corpus, coperti_tok, top=40):
        print(f"  {occ:6d}  {tok}")


if __name__ == "__main__":
    main()
