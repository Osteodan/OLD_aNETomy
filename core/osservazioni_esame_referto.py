# -*- coding: utf-8 -*-
"""
Note d'esame **cliniche** vs metadati estrazione TART/dizionario.

Fase 1 — filtra metadati TART (``Termine:``, ``Contesto:``, placeholder).
Fase 2 — presentazione referto: prefisso **distretto** al posto di «Reperto clinico» /
«Valutazione funzionale», raggruppa righe sullo stesso distretto.

Fase 3 — prosa leggibile per distretto (corpus-general, post split/dedup SSOT):

1. Vietato iniziare un corpo/bullet con congiunzione orfana (Ma, E, Però, Soprattutto…).
2. Collassa frammenti ``;`` dello stesso distretto in prosa scorrevole (1–3 frasi).
3. Drop label anatomica nuda / eco / coda orfana («Al piede», «Più della cervicale»,
   «Lombare (destra)» senza predicato clinico).
4. Dedup near-dup nello stesso distretto (anche famiglia palpazione/dolorabilità).
5. Se resta solo sede+lato → frase minima completa (es. regione maxillo-mandibolare SX).
6. **Anti-loop permanente (idempotenza):** nello stesso bullet/distretto collassa
   clausole con lo stesso stem clinico normalizzato (near-dup / eco «X e X e …»),
   anche dopo fuse su « e ». Vale per ogni anatomia, non per singole stringhe.
   ``formatta`` / scrub / SSOT devono essere idempotenti: ``f(f(x)) == f(x)``.
   Nessun path segni→note / promote / heal deve ri-appendere testo già coperto.

Niente stringhe paziente-specifiche: solo pattern tipizzati riusabili su ogni colloquio.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.codici_problema_n_geo import region_labels_da_testo

_RX_TERMINI_DIZIONARIO = re.compile(
    r"(?i)\btermine\s*:\s*['\"]"
)
_RX_CONTESTO_SNIPPET = re.compile(
    r"(?i)^contesto\s*:\s*"
)
_RX_PALPAZIONE_METADATO = re.compile(
    r"(?i)^palpazione\s*:\s*termine\s*:"
)
_RX_SYNC_ESTRAZIONE = re.compile(
    r"(?i)sincronizzato\s+da\s+estrazione"
)
_RX_REPERTO_VUOTO = re.compile(
    r"(?i)^(?:reperto\s+clinico|palpazione(?:\s+tart)?)\s*:\s*$"
)
_RX_REPERTO_SOLO_FRAG = re.compile(
    r"(?i)^reperto\s+clinico\s*:\s*[.»«\s\-–—]*$"
)
_RX_CONTESTO_SOLO_METADATO = re.compile(
    r"(?i)^contesto\s*:\s*«[^»]{0,40}(?:grado\s*\(?\s*\d|[.»])\s*»?\s*$"
)
_RX_BULLET = re.compile(r"^[-*•●]\s*")
_RX_PREFIX_GENERICO = re.compile(
    r"(?i)^(?:reperto\s+clinico|valutazione\s+funzionale|palpazione(?:\s+tart)?)\s*:\s*"
)
_RX_SACRO = re.compile(r"(?i)\bsacro(?:iliac)?\b")
_RX_CONTESTO_PROCEDURALE = re.compile(
    r"(?i)(?:"
    r"paziente\s+esaminat\w*|"
    r"esaminat\w*\s+in\s+(?:decubito|posizione)|"
    r"(?:in\s+)?decubito\s+(?:supino|prono|laterale|dorsale)"
    r")"
)

_PREFISSI_GENERICI = frozenset(
    {
        "reperto clinico",
        "valutazione funzionale",
        "palpazione",
        "palpazione tart",
    }
)

# Priorità distretto quando il testo cita più regioni
_PRIORITA_LAB: Tuple[str, ...] = (
    "ginocchio",
    "atm_trigemino",
    "masticazione",
    "collo",
    "anca",
    "gluteo",
    "coscia",
    "piede",
    "lombare",
    "dorso",
    "sacro",
    "spalla",
    "gomito",
    "avambraccio",
    "arto_superiore",
    "mano_polso",
    "caviglia",
    "tallone",
    "arto_inferiore",
    "addome",
    "orecchio",
)

_TITOLO_DA_LAB: Dict[str, str] = {
    "collo": "Cervicale",
    "ginocchio": "Ginocchio",
    "anca": "Anca",
    "gluteo": "Gluteo",
    "coscia": "Coscia",
    "piede": "Piede",
    "atm_trigemino": "ATM / trigemino",
    "masticazione": "ATM",
    "lombare": "Lombare",
    "dorso": "Dorsale",
    "sacro": "Sacro",
    "spalla": "Spalla",
    "gomito": "Gomito",
    "avambraccio": "Avambraccio",
    "arto_superiore": "Arto superiore",
    "mano_polso": "Polso / mano",
    "caviglia": "Caviglia",
    "tallone": "Tallone",
    "arto_inferiore": "Arto inferiore",
    "addome": "Addome",
    "orecchio": "Orecchio",
}


def riga_e_contesto_procedurale_esame(line: str) -> bool:
    """Setting dell'esame (decubito, posizione): non è reperto distrettuale."""
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return False
    titolo_esplicito, corpo = _split_titolo_corpo(s)
    check = (corpo or s).strip()
    if not check:
        return False
    if titolo_esplicito and titolo_esplicito.strip().lower() == "esame":
        return True
    return bool(_RX_CONTESTO_PROCEDURALE.search(check))


def riga_e_metadato_estrazione_tart(line: str) -> bool:
    """True se la riga è metadato tecnico (dizionario TART), non reperto clinico."""
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return True
    if _RX_TERMINI_DIZIONARIO.search(s):
        return True
    if _RX_PALPAZIONE_METADATO.search(s):
        return True
    if _RX_CONTESTO_SNIPPET.match(s):
        return True
    if _RX_CONTESTO_SOLO_METADATO.match(s):
        return True
    if _RX_SYNC_ESTRAZIONE.search(s):
        return True
    if _RX_REPERTO_VUOTO.match(s):
        return True
    if _RX_REPERTO_SOLO_FRAG.match(s):
        return True
    # «Termine: 'x' - Contesto: «…»» in un'unica riga
    if re.search(r"(?i)termine\s*:\s*['\"][^'\"]+['\"]", s) and re.search(
        r"(?i)contesto\s*:\s*«", s
    ):
        return True
    return False


# Dialogo / filler ASR finiti in note d'esame o limitazioni (PDF unprofessional).
# Include sensazioni in 1ª persona durante la palpazione (leak paziente → OE).
_RX_DIALOGUE_ASR_OE = re.compile(
    r"(?i)\b(?:"
    r"cio[eè]|cioe|"
    r"diciamo|"
    r"non\s+c['\u2019]?ho|"
    r"mi\s+posso|"
    r"cercar(?:e)?\s+di|"
    r"se\s+c['\u2019]?[eè]\s+una\s+cosa\s+da\s+fare|"
    r"io\s+(?:mi\s+)?posso\s+occupare|"
    r"su\s+cui\s+non\s+c|"
    r"una\s+cosa\s+da\s+fare\s+e\s+cercar|"
    r"io\s+sento|"
    r"mi\s+d[aà]\s+fastidio|"
    r"questo\s+[eè]\s+proprio\s+il\s+fastidio|"
    r"quando\s+lei\s+mi\s+sta|"
    r"questa\s+sensazione\s+quando|"
    r"mi\s+sta\s+bloccato|"
    r"sento\s+sempre\s+questa\s+sensazione|"
    # Terapista parlato / ASR grezzo in O
    r"adesso\s+(?:la\s+)?mobilit|"
    r"diamogli|"
    r"dice\s+proprio|"
    r"ok\s*,\s*diam|"
    r"anche\s+il\s+tempo\s+perch|"
    r"perch[eé]\s+dice|"
    r"insomma\s+no\s+cernier|"
    r"da\s+dire\s+le\s+gambe|"
    r"devo\s+dire|"
    r"sono\s+sicuramente\s+bene|"
    r"comodo\s+devo\s+dire|"
    r"vado\s+bene\s+e\s+di\s+qu[aà]|"
    r"penso\s+proprio\s+una\s+cosa|"
    r"le\s+articolazioni\s+di\s+cervicali\s+sono\s+libere"
    r")\b"
)
_RX_ASR_RUNON_ESAME = re.compile(
    r"(?i)\b(?:insomma|devo\s+dire|cio[eè]|vabb[eè]|diciamo)\b"
)
_RX_NEG_PROBLEMA_OE = re.compile(
    r"(?i)\b(?:"
    r"non\s+c['\u2019]?ho\s+problemi|"
    r"non\s+ho\s+problemi|"
    r"senza\s+problemi|"
    r"non\s+presenta(?:no)?\s+problemi"
    r")\b"
)

# Token ASR monchi a fine clausola O («… sensazione di Granc.»).
_RX_O_ASR_TRUNC_SENSAZIONE = re.compile(
    r"(?i)\s+(?:provoca\s+(?:una\s+)?)?sensazione\s+di\s+"
    r"(?P<tok>[A-Za-zÀ-ÿ]{2,8})\.?\s*$"
)
_RX_O_ASR_TRUNC_KNOWN = re.compile(
    r"(?i)\s+\b(?P<tok>granc|scricchi?o?|crepita?t?i?|fastidi?o?|"
    r"rigidi?t?[aà]?|abduzi?o?n?e?|adduzi?o?n?e?|elevazi?o?n?e?|"
    r"impi?nge?m?e?n?t?|conflitt?o?)\.?\s*$"
)
_RX_O_ASR_TRUNC_CAP_STUB = re.compile(
    r"(?i)\s+(?P<tok>[A-ZÀ-Ü][a-zà-ü]{2,5})\.\s*$"
)
_O_ASR_TRUNC_WHITELIST = frozenset(
    {
        "dx",
        "sx",
        "sn",
        "rom",
        "atm",
        "ok",
        "no",
        "si",
        "sì",
        "tart",
        "tc",
        "bil",
        "pos",
        "neg",
        "l1",
        "l2",
        "l3",
        "l4",
        "l5",
        "c1",
        "c2",
        "c3",
        "c4",
        "c5",
        "c6",
        "c7",
        "d1",
        "d2",
        "d3",
        "d4",
        "d5",
        "d6",
        "d7",
        "d8",
        "d9",
        "d10",
        "d11",
        "d12",
    }
)


def _token_o_asr_monco(tok: str) -> bool:
    """True se il token finale sembra troncato ASR (non abbreviazione clinica)."""
    t = re.sub(r"[^\wÀ-ÿ]", "", str(tok or "").strip())
    if len(t) < 3 or len(t) > 8:
        return False
    if t.lower() in _O_ASR_TRUNC_WHITELIST:
        return False
    if re.match(
        r"(?i)^(granc|scricch|crepit|fastid|rigidi|dolor|abdu|addu|eleva|impi|confl)",
        t,
    ):
        return True
    # Stub capitalizzato corto a fine frase («Granc.»)
    if t[0].isupper() and t[1:].islower() and 3 <= len(t) <= 6:
        return True
    return False


def strip_coda_asr_troncata_o(text: str) -> str:
    """
    Rimuove code ASR monche da prosa O (segni/note/lim).
    Se resta troppo poco / solo etichetta → stringa vuota.
    """
    s = str(text or "").strip()
    if not s:
        return ""
    titolo = ""
    corpo = s
    if ":" in s[:48]:
        head, body = s.split(":", 1)
        if head.strip() and not re.search(r"\d", head):
            titolo = head.strip()
            corpo = body.strip()
    changed = True
    guard = 0
    while changed and guard < 4:
        changed = False
        guard += 1
        m = _RX_O_ASR_TRUNC_SENSAZIONE.search(corpo)
        if m and _token_o_asr_monco(m.group("tok")):
            corpo = corpo[: m.start()].rstrip(" ,;:")
            changed = True
            continue
        m2 = _RX_O_ASR_TRUNC_KNOWN.search(corpo)
        if m2 and _token_o_asr_monco(m2.group("tok")):
            corpo = corpo[: m2.start()].rstrip(" ,;:")
            changed = True
            continue
        m3 = _RX_O_ASR_TRUNC_CAP_STUB.search(corpo)
        if m3 and _token_o_asr_monco(m3.group("tok")):
            corpo = corpo[: m3.start()].rstrip(" ,;:")
            changed = True
    corpo = re.sub(r"\s{2,}", " ", corpo).strip(" ,;:")
    # Appeso senza complemento («… provoca una», «… sensazione di»)
    corpo = re.sub(
        r"(?i)\s+(?:provoca\s+una|sensazione\s+di|una\s+sensazione)\s*$",
        "",
        corpo,
    ).strip(" ,;:")
    if not corpo or len(corpo) < 12:
        return ""
    # Solo etichetta distretto / test nudo senza esito
    if re.match(
        r"(?i)^(?:test\s+di\s+resistenza|test\s+funzionale|valutazione)\.?$",
        corpo,
    ):
        return ""
    if titolo:
        out = f"{titolo}: {corpo}"
    else:
        out = corpo
    if out and not out.endswith((".", "!", "?")):
        out += "."
    return out


def e_clausola_o_asr_troncata(text: str) -> bool:
    """True se la clausola O è inutilizzabile per troncamento ASR residuo."""
    s = str(text or "").strip()
    if not s:
        return True
    cleaned = strip_coda_asr_troncata_o(s)
    if not cleaned:
        return True
    # Ancora coda monca dopo strip (whitelist miss)
    corpo = cleaned
    if ":" in cleaned[:48]:
        corpo = cleaned.split(":", 1)[1].strip()
    if _RX_O_ASR_TRUNC_SENSAZIONE.search(corpo):
        m = _RX_O_ASR_TRUNC_SENSAZIONE.search(corpo)
        if m and _token_o_asr_monco(m.group("tok")):
            return True
    if _RX_O_ASR_TRUNC_CAP_STUB.search(corpo):
        m = _RX_O_ASR_TRUNC_CAP_STUB.search(corpo)
        if m and _token_o_asr_monco(m.group("tok")):
            return True
    if _RX_O_ASR_TRUNC_KNOWN.search(corpo):
        return True
    return False


def riga_etichetta_corpo_incoerenti(line: str) -> bool:
    """True se Distretto: non coincide col corpo (es. Anca: … scaleni/collo)."""
    s = _RX_BULLET.sub("", str(line or "").strip())
    if ":" not in s[:48]:
        return False
    lab, corpo = s.split(":", 1)
    lab_l = lab.lower().strip()
    corpo_l = corpo.lower()
    if not corpo_l.strip():
        return False
    if re.search(r"(?i)\banca\b", lab_l):
        if re.search(r"(?i)\b(?:scalen|collo|cervical|nuca)\b", corpo_l) and not re.search(
            r"(?i)\b(?:anca|cox|femor)\b", corpo_l
        ):
            return True
    if re.search(r"(?i)\b(?:lombare|schiena)\b", lab_l):
        if re.search(r"(?i)\b(?:scalen|collo|cervical|atm|mandibol)\b", corpo_l) and not re.search(
            r"(?i)\b(?:lomb|schiena)\b", corpo_l
        ):
            return True
    if re.search(r"(?i)\bcervical", lab_l):
        if re.search(r"(?i)\b(?:anca|ginocch|piede)\b", corpo_l) and not re.search(
            r"(?i)\b(?:cervical|collo|scalen|nuca)\b", corpo_l
        ):
            return True
    return False


def riga_e_dialogo_asr_esame(line: str) -> bool:
    """True se la riga (o il corpo dopo Distretto:) contiene filler/dialogo ASR."""
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return False
    if _RX_DIALOGUE_ASR_OE.search(s):
        return True
    if riga_etichetta_corpo_incoerenti(s):
        return True
    # Dump ASR lungo: molte virgole + filler colloquiale, senza segnali d'esame
    if len(s) > 100 and s.count(",") >= 3 and _RX_ASR_RUNON_ESAME.search(s):
        if not re.search(
            r"(?i)\b(?:tart\s*[0-3]|grado\s*[0-3]|limitaz\w+|rom\b|rigidit\w+|"
            r"palpaz\w+|test\s+di|mobilit\w*)\b",
            s,
        ):
            return True
    # «Cervicale: Cioè io mi posso…» — prefisso clinico su corpo dialogico
    if ":" in s[:48]:
        corpo = s.split(":", 1)[1]
        return bool(_RX_DIALOGUE_ASR_OE.search(corpo))
    return False


# (regex anatomia, etichetta Distretto, keywords per ancorare TART vicino)
_REGIONI_ESAME_RIFORMULA: Tuple[Tuple[str, str, str], ...] = (
    (r"cervical\w*|collo|rachide\s+cervicale|capo", "Cervicale", "cervical|collo|paravertebral|scalen|capo"),
    (r"lomb\w*|schiena|rachide\s+lombare", "Lombare", "lomb|schiena|paravertebral"),
    (r"ginocch\w*", "Ginocchio", "ginocch"),
    (r"sacr\w*", "Sacro", "sacr"),
    (r"spalla|omer\w*", "Spalla", "spalla|omer"),
)


def _fatti_clinici_da_testo_esame(text: str) -> List[str]:
    """
    Estrae bullet clinici corti evidence-gated da testo misto (dialogo + reperti).
    Non inventa: solo TART/grado/ROM/rigidità/tensione/blocco attestati.
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if len(s) < 8:
        return []
    facts: List[str] = []
    neg = bool(_RX_NEG_PROBLEMA_OE.search(s))
    tart_m = re.search(r"(?i)\bTART\s*([0-3])\b(?:\s*\(([^)]+)\))?", s)
    det = re.search(
        r"(?i)su\s+((?:muscolatura\s+)?(?:paravertebral\w*|scalen\w*)[^.;]{0,60})",
        s,
    )
    det_txt = det.group(1).strip().rstrip(",;") if det else ""

    for rx_an, label, rx_near in _REGIONI_ESAME_RIFORMULA:
        if not re.search(rf"(?i)\b(?:{rx_an})\b", s):
            continue
        tart_near = bool(
            tart_m
            and re.search(
                rf"(?i)(?:{rx_near}).{{0,120}}TART|TART.{{0,120}}(?:{rx_near})",
                s,
            )
        )
        rom_lim = bool(
            re.search(
                rf"(?i)(?:"
                rf"limitaz\w+.{{0,40}}(?:rom|moviment\w*|torsione|{rx_near})|"
                rf"(?:rom|mobilit\w*).{{0,40}}limit|"
                rf"rigidit\w+.{{0,30}}(?:{rx_near})|"
                rf"(?:{rx_near}).{{0,40}}(?:rigidit|limitaz)"
                rf")",
                s,
            )
        )
        if neg and not tart_near and not rom_lim:
            continue
        if tart_near and tart_m:
            lab = (tart_m.group(2) or "").strip()
            core = f"TART {tart_m.group(1)}" + (f" ({lab})" if lab else "")
            if det_txt and label in ("Cervicale", "Lombare"):
                core = f"{core} su {det_txt}"
                if rom_lim and label == "Cervicale" and "limitaz" not in det_txt.lower():
                    core = f"{core} e limitazione ROM"
            elif rom_lim and label == "Cervicale":
                core = f"{core} su limitazione ROM"
            facts.append(f"{label}: {core}")
        elif rom_lim:
            if label == "Ginocchio" and re.search(r"(?i)torsion", s):
                lato = ""
                if re.search(r"(?i)sinistr", s):
                    lato = " sinistro"
                elif re.search(r"(?i)destr", s):
                    lato = " destro"
                facts.append(f"Ginocchio{lato}: limitazione in torsione")
            elif label == "Cervicale":
                facts.append("Cervicale: limitazione ROM")
            else:
                facts.append(f"{label}: limitazione funzionale")
        elif (
            re.search(r"(?i)\brigidit", s)
            and not neg
            and not tart_near
            and not rom_lim
        ):
            facts.append(f"{label}: rigidità")

    has_atm = bool(
        re.search(
            r"(?i)\b(?:trigemin\w*|temporomandibol\w*|\batm\b|masticaz\w*|mandibol\w*)\b", s
        )
    )
    if has_atm:
        grado_m = re.search(r"(?i)\bgrado\s*[:=]?\s*\(?\s*([0-3])\s*\)?", s)
        tart_a = re.search(r"(?i)\bTART\s*([0-3])\b", s)
        g = (grado_m.group(1) if grado_m else "") or (
            tart_a.group(1) if tart_a else ""
        )
        bits_a: List[str] = []
        if re.search(r"(?i)\btension\w*", s):
            bits_a.append("tensione")
        if re.search(r"(?i)\b(?:blocc\w*|restriz\w*|marcata)\b", s):
            bits_a.append("blocco / restrizione marcata")
        if g:
            bits_a.append(f"(Grado {g})")
        if bits_a:
            core = [b for b in bits_a if not b.startswith("(Grado")]
            grado_bit = next((b for b in bits_a if b.startswith("(Grado")), "")
            body = "; ".join(core) if core else "restrizione"
            if grado_bit:
                body = f"{body} {grado_bit}".strip()
            facts.append(f"ATM: {body}")

    # Palpazione scaleni / mobilità cervicale parlata
    if re.search(r"(?i)\bscalen\w*\b", s) and re.search(
        r"(?i)\b(?:palp\w*|dolor|tes[oaie]|iperton|tart|all['\u2019]esame|"
        r"muscolatura\s+laterale)\b",
        s,
    ):
        facts.append("Cervicale: scaleni in tensione alla palpazione")
    if re.search(
        r"(?i)(?:mobilit\w+|rom).{0,40}(?:cervical|collo|capo)|"
        r"(?:cervical|collo|capo).{0,40}(?:mobilit|rom|limit)",
        s,
    ) and re.search(r"(?i)\b(?:palp|esame|test|limit|rom|seduta)\b", s):
        if not any("limitazione ROM" in f for f in facts if f.startswith("Cervicale")):
            facts.append("Cervicale: mobilità / ROM valutata")

    # Apertura bocca / resistenza ATM
    if re.search(
        r"(?i)(?:apertura\s+(?:della\s+)?bocca|resistenza\s+(?:all['\u2019])?apertura|"
        r"test\s+(?:di\s+)?apertura)",
        s,
    ):
        bits_b: List[str] = ["apertura bocca"]
        if re.search(r"(?i)resistenz", s):
            bits_b.append("resistenza")
        if re.search(r"(?i)limit|ridott|dolor", s):
            bits_b.append("limitata/dolorosa")
        facts.append("ATM: " + "; ".join(bits_b))

    # Lombo-sacrale / carico gamba
    if re.search(
        r"(?i)(?:lombo[\s\-]?sacr|test\s+(?:lomb|sacr)|sacr\w*.{0,40}(?:test|palp|dolor))",
        s,
    ) and re.search(r"(?i)\b(?:test|palp|esame|seduta|dolor|positiv|negativ)\b", s):
        facts.append("Lombare: test lombo-sacrale")
    if re.search(
        r"(?i)(?:carico\s+(?:sulla\s+)?gamba|test\s+(?:di\s+)?carico|"
        r"gamba.{0,40}carico|carico.{0,40}gamba)",
        s,
    ):
        lato_g = ""
        if re.search(r"(?i)sinistr", s):
            lato_g = " sinistra"
        elif re.search(r"(?i)destr", s):
            lato_g = " destra"
        facts.append(f"Arto inferiore: test di carico gamba{lato_g}".rstrip())

    seen: Set[str] = set()
    out: List[str] = []
    for f in facts:
        k = re.sub(r"\s+", " ", f.lower())
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


def riformula_riga_esame_clinica(line: str) -> str:
    """
    Bullet clinico corto, o stringa vuota se la riga va scartata.

    - già clinica (no dialogo ASR) → passa invariata (o compatta TART da «all'esame»)
    - dialogo con fatti attestati (TART/grado/ROM/…) → reformulazione Distretto: …
    - dialogo senza fatti / sola negazione → ""
    """
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return ""
    if riga_e_metadato_estrazione_tart(s) or riga_e_contesto_procedurale_esame(s):
        return ""
    # Anti-troncamento ASR prima di classifica / keep
    s = strip_coda_asr_troncata_o(s)
    if not s or e_clausola_o_asr_troncata(s):
        return ""
    if not riga_e_dialogo_asr_esame(s):
        # Compatta note parlato lunghe già cliniche in bullet Distretto: TART/ROM
        if re.search(r"(?i)(?:all['\u2019]esame|palpaz\w*)", s) and re.search(
            r"(?i)\bTART\s*[0-3]\b|\blimitaz\w+.{0,20}rom\b", s
        ):
            fatti = _fatti_clinici_da_testo_esame(s)
            if fatti:
                return "\n".join(fatti)
        return s
    facts = _fatti_clinici_da_testo_esame(s)
    if not facts:
        return ""
    return "\n".join(facts)


def scrub_righe_esame_dialogo(lines: Any) -> List[str]:
    """Applica ``riformula_riga_esame_clinica`` a una lista/stringa di note o limitazioni."""
    if isinstance(lines, str):
        raw_list = [ln.strip() for ln in lines.replace("\r\n", "\n").split("\n") if ln.strip()]
        if not raw_list and lines.strip():
            raw_list = [lines.strip()]
    elif isinstance(lines, list):
        raw_list = [str(x).strip() for x in lines if str(x or "").strip()]
    else:
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for raw in raw_list:
        scrubbed = riformula_riga_esame_clinica(raw)
        if not scrubbed:
            continue
        for part in scrubbed.split("\n"):
            p = part.strip()
            if not p:
                continue
            key = re.sub(r"\s+", " ", p.lower().rstrip("."))[:160]
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    return out


def _fingerprint_clinico(line: str) -> str:
    """Similarità sul solo corpo clinico (merge righe stesso distretto)."""
    t = _RX_BULLET.sub("", str(line or "").strip()).lower()
    t = re.sub(r"(?i)^(?:reperto\s+clinico|valutazione\s+funzionale|palpazione)\s*:\s*", "", t)
    t = re.sub(r"^[^:]+:\s*", "", t, count=1)
    # Strip residui «Alla spalla» / nested titoli
    t = re.sub(
        r"(?i)\b(?:alla|della|del|di)\s+"
        r"(?:spalla|scapola|cervicale|lombare|mandibola|ginocchio|anca|atm)\b",
        " ",
        t,
    )
    t = re.sub(r"(?i)\b(destra|sinistra|destro|sinistro|dx|sn)\b", " ", t)
    t = re.sub(r"(?i)\b(del|della|dei|delle|con|in|seduta|durante la deambulazione)\b", " ", t)
    # Stem valut*/eseguit* → stesso nucleo (apertura mobilità valutata ≈ valutazione apertura)
    t = re.sub(r"\bvalutat\w*\b", "valut", t)
    t = re.sub(r"\bvalutazione\b", "valut", t)
    t = re.sub(r"\beseguit\w*\b", "valut", t)
    t = re.sub(r"\beffettuat\w*\b", "valut", t)
    t = re.sub(r"[^\w\sàèéìòù]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:140]


def _token_fp_clinico(text: str) -> frozenset:
    return frozenset(w for w in re.findall(r"\w+", _fingerprint_clinico(text)) if len(w) > 3)


def _nucleo_similitudine_clinica(text: str) -> str:
    """Nucleo per parafrasi (es. «rigidità/limitata/limitazione» + stesso ROM)."""
    t = _fingerprint_clinico(text)
    t = re.sub(r"\b(?:rigidit[àa]|limitat[ao]|limitazione|tensione)\b", " ", t)
    t = re.sub(r"\bvalut\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _frase_simile_gia_presente(frase: str, viste: Set[str]) -> bool:
    fp = _fingerprint_clinico(frase)
    if not fp or len(fp) < 12:
        return False
    tok = _token_fp_clinico(frase)
    nucleo = _nucleo_similitudine_clinica(frase)
    stem = _stem_clausola_esame(frase)
    for v in viste:
        if not v:
            continue
        if fp == v:
            return True
        if len(fp) >= 20 and len(v) >= 20 and (fp in v or v in fp):
            return True
        n = min(len(fp), len(v), 48)
        if n >= 24 and fp[:n] == v[:n]:
            return True
        # Stem clinico normalizzato (stesso reperto, prefissi locativi diversi)
        if stem and len(stem) >= 12:
            sv = _stem_clausola_esame(v) if " " in v or len(v) > 20 else v
            if sv and len(sv) >= 12:
                if stem == sv or stem in sv or sv in stem:
                    return True
        if len(nucleo) >= 12:
            nv = _nucleo_similitudine_clinica(v)
            if nv and len(nv) >= 10:
                if nucleo == nv:
                    return True
                shorter, longer = (nucleo, nv) if len(nucleo) <= len(nv) else (nv, nucleo)
                if len(shorter) >= 14 and shorter in longer:
                    return True
                # Stesso nucleo clinico a token (apertura+mobilita ± mandibola)
                nt = frozenset(w for w in nucleo.split() if len(w) > 3)
                nvt = frozenset(w for w in nv.split() if len(w) > 3)
                if nt and nvt:
                    ov = len(nt & nvt) / max(len(nt | nvt), 1)
                    if ov >= 0.65 and (nt & nvt):
                        return True
    if len(tok) >= 3:
        _rom_core = frozenset({"rotazione", "flessione", "estensione"})
        _apertura_core = frozenset({"apertura", "mobilita", "mobilit"})
        for v in viste:
            vt = _token_fp_clinico(v) if not isinstance(v, frozenset) else v
            if not vt:
                continue
            overlap = len(tok & vt) / max(len(tok | vt), 1)
            if overlap >= 0.62:
                return True
            if _rom_core <= tok and _rom_core <= vt and overlap >= 0.45:
                return True
            # Apertura/mobilità ATM: soglia più bassa su token condivisi
            if len(tok & _apertura_core) >= 1 and len(vt & _apertura_core) >= 1:
                if len(tok & vt) >= 2 and overlap >= 0.45:
                    return True
    return False


# --- Regola 6: atomizza « e » tra reperti indipendenti + stem near-dup (permanente) ---
# Solo ancore anatomiche tipizzate (mai «a correre/a mantenere» o «al»+verbo).
_RX_SEDE_ANAT_LOCATIVA = (
    r"(?:piede|piedi|caviglia|ginocchio|anca|spalla|gomito|polso|mano|dito|"
    r"alluce|collo|cervicale|lombare|dorsale|sacro|gluteo|mandibola|"
    r"maxillo[\-\s]?mandibolare|temporomandibolare|atm|trigemino|"
    r"addome|torace|clavicola|scapola|nuca|coscia|gamba|avambraccio)"
)
_RX_LOCATIVO_TESTA_ESAME = re.compile(
    rf"(?i)^(?:(?:al|alla|del|della|nel|nella|sul|sulla|in)\s+"
    rf"(?:livello\s+(?:del(?:la|lo|lo)?\s+)?)?"
    rf"{_RX_SEDE_ANAT_LOCATIVA}"
    rf"(?:\s+(?:destr\w*|sinistr\w*))?"
    rf"\s*[,:]?\s*"
    rf"|a\s+livello\s+(?:del(?:la|lo)?\s+)?{_RX_SEDE_ANAT_LOCATIVA}"
    rf"(?:\s+(?:destr\w*|sinistr\w*))?\s*[,:]?\s*)+"
)
_RX_TESTA_CLAUSOLA_CLINICA = re.compile(
    r"(?i)^(?:(?:presenza\s+di|si\s+(?:rileva|apprezza|nota)|con)\s+)?"
    r"(?:"
    r"gonfiore|edema|tumefaz\w*|dolore|dolorabilit\w*|doloros\w*|"
    r"tension\w*|rigidit\w*|limitaz\w*|mobilit\w*|palpaz\w*|"
    r"iperestes\w*|parestes\w*|blocco|restrizion\w*|infiammaz\w*|"
    r"asimmetr\w*|click|scroscio|trigger|test\s|valutaz\w*|"
    r"sensibil\w*"
    r")"
)


def _stem_clausola_esame(text: str) -> str:
    """Stem clinico normalizzato (senza locativo/lateralità) per near-dup nello stesso bullet."""
    s = _strip_cong_orfana_testa(str(text or "").strip())
    if not s:
        return ""
    s = _RX_LOCATIVO_TESTA_ESAME.sub("", s).strip() or s
    s = re.sub(r"(?i)\s*\(\s*(?:destr\w*|sinistr\w*|dx|sx)\s*\)\s*$", "", s)
    s = re.sub(r"(?i)\b(?:destr\w*|sinistr\w*|dx|sx)\b", " ", s)
    # gonfio/gonfiore = stessa radice (eco ASR / varianti morfologiche)
    s = re.sub(r"(?i)\bgonfi[oa]\b", "gonfiore", s)
    fp = _fingerprint_clinico(s)
    # Famiglia ispezione: gonfiore + primo dito → stem canonico (stesso fatto)
    if re.search(r"(?i)\bgonfiore\b", fp) and re.search(r"(?i)\bprimo\s+dito\b", fp):
        return "gonfiore primo dito"
    return fp


def _e_famiglia_gonfiore_primo_dito(text: str) -> bool:
    """True se il pezzo è il fatto ispettivo gonfio/gonfiore + primo dito."""
    t = str(text or "")
    return bool(
        re.search(r"(?i)\b(?:gonfio|gonfiore)\b", t)
        and re.search(r"(?i)\bprimo\s+dito\b", t)
    )


def _e_testa_clausola_clinica_indipendente(text: str) -> bool:
    """True se il pezzo apre un reperto clinico autonomo (non coda «e fasciale/trazione»)."""
    s = _strip_cong_orfana_testa(str(text or "").strip())
    if not s:
        return False
    s2 = _RX_LOCATIVO_TESTA_ESAME.sub("", s).strip() or s
    if _RX_TESTA_CLAUSOLA_CLINICA.match(s2):
        return True
    if len(s2) >= 28 and (
        _RX_FAMIGLIA_PALPAZIONE.search(s2) or _RX_TESTA_CLAUSOLA_CLINICA.search(s2)
    ):
        return True
    return False


def _e_stesso_stem_clausola(a: str, b: str) -> bool:
    """Near-dup per stem normalizzato (stesso reperto, formulazioni diverse)."""
    if _e_famiglia_gonfiore_primo_dito(a) and _e_famiglia_gonfiore_primo_dito(b):
        return True
    sa, sb = _stem_clausola_esame(a), _stem_clausola_esame(b)
    if not sa or not sb:
        return False
    if sa == sb:
        return True
    if len(sa) >= 12 and len(sb) >= 12 and (sa in sb or sb in sa):
        return True
    ta = frozenset(w for w in sa.split() if len(w) > 3)
    tb = frozenset(w for w in sb.split() if len(w) > 3)
    if ta and tb:
        ov = len(ta & tb) / max(len(ta | tb), 1)
        if ov >= 0.72 and (ta & tb):
            return True
    return False


def _atomizza_clausole_prosa_esame(text: str) -> List[str]:
    """
    Spezza un corpo già fuso in clausole atomiche.

    Taglia su ``;`` / ``. `` e su « e » solo tra reperti indipendenti
    (testa clinica tipizzata). Non spezza «(scaleni) e fasciale» né
    «flessione e trazione». Non usa ``_clausole_da_corpo`` (quello strippa
    titoli nested e può lasciare «Al » orfano su «Al ginocchio: …»).
    """
    raw = str(text or "").strip().rstrip(".")
    if not raw:
        return []
    # Solo corpo dopo eventuale «Titolo:» esplicito — senza mangiare «Al sedex»
    corpo = raw
    m_tit = re.match(r"^([^:]{2,40}):\s+(.+)$", raw)
    if m_tit and not re.search(r"(?i)\b(?:http|https)\b", m_tit.group(1)):
        # Mantieni il titolo attaccato solo al primo atomo; il resto resta corpo
        titolo = m_tit.group(1).strip()
        corpo = m_tit.group(2).strip()
    else:
        titolo = ""
    chunks = [p.strip() for p in re.split(r"\s*;\s*|\.\s+", corpo) if p.strip()]
    if not chunks:
        chunks = [corpo]
    out: List[str] = []
    for chunk in chunks:
        c = str(chunk or "").strip()
        if not c:
            continue
        pieces = re.split(r"\s+e(?:d)?\s+", c)
        if len(pieces) <= 1:
            out.append(c)
            continue
        acc = pieces[0].strip()
        for p in pieces[1:]:
            p = p.strip()
            if not p:
                continue
            if acc and _e_testa_clausola_clinica_indipendente(p) and (
                _e_testa_clausola_clinica_indipendente(acc) or len(acc) >= 18
            ):
                out.append(acc)
                acc = p
            else:
                acc = f"{acc} e {p}"
        if acc:
            out.append(acc)
    if not out:
        return [raw] if raw else []
    # Reintegra titolo solo sul primo atomo (bucket/lab già gestiscono il distretto)
    if titolo and out:
        first = out[0]
        if not first.lower().startswith(titolo.lower() + ":"):
            out[0] = f"{titolo}: {first}"
    return out


def _fingerprint_dedup_riga(line: str) -> str:
    """Dedup righe intere (conserva distretto: «Ginocchio» ≠ «Caviglia»)."""
    t = _RX_BULLET.sub("", str(line or "").strip()).lower()
    t = re.sub(r"(?i)^(?:reperto\s+clinico|valutazione\s+funzionale|palpazione(?:\s+tart)?)\s*:\s*", "", t)
    t = re.sub(r"[^\w\sàèéìòù]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:160]


_RX_BRACKET_BLOCK = re.compile(r"\[[^\]]*\]")
_RX_PLACEHOLDER_POSTURA = re.compile(
    r"(?i)postura\s+globale\s+non\s+descritta"
)
_RX_INLINE_CLAUSE_START = re.compile(
    r"(?i)^(?:valutazione|postura|tensione|rigidit|limitaz|mobilit|normalizzaz|irritaz)\b"
)


def _strip_artifacti_riga(testo: str) -> str:
    """Rimuove blocchi […] placeholder e punteggiatura spuria."""
    s = str(testo or "").strip()
    if not s:
        return ""

    def _drop_bracket(m: re.Match) -> str:
        inner = m.group(0) or ""
        if _RX_PLACEHOLDER_POSTURA.search(inner):
            return ""
        inner_clean = inner.strip("[]").strip()
        if not inner_clean:
            return ""
        # Blocco parentetico che ripete solo meta-commenti o frasi già fuori
        if _RX_PLACEHOLDER_POSTURA.search(inner_clean):
            return ""
        return ""

    s = _RX_BRACKET_BLOCK.sub(_drop_bracket, s)
    s = re.sub(r"\(\s*\)", "", s)
    # Frammento parentesi aperta senza chiusura (es. Texture changes (scaleni tesi.)
    if s.count("(") > s.count(")"):
        idx = s.rfind("(")
        if idx >= 0:
            head = s[:idx].rstrip(" ,;:-")
            if re.match(
                r"(?i)^(?:[-•*]?\s*)?(?:texture\s+changes?|tenderness|asymmetry|tart)\s*$",
                head or "",
            ):
                return ""
            s = head
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"[,;]\s*[,;]+", "; ", s)
    s = re.sub(r"^[,;\s]+|[,;\s]+$", "", s)
    return s.strip()


def _split_clausole_inline_corpo(corpo: str) -> List[str]:
    """Spezza un corpo in clausole per dedup (virgole/punto e virgola)."""
    c = _strip_artifacti_riga(corpo)
    if not c:
        return []
    parts: List[str] = []
    for chunk in re.split(r"\s*;\s*|\.\s+", c):
        chunk = chunk.strip().strip("[]").rstrip(".,;")
        if not chunk:
            continue
        sub = re.split(
            r",\s+(?=(?:Valutazione|Postura|Tensione|Rigidit|Limitaz|Mobilit|Normalizzaz|"
            r"Irritaz|Apertura|Test\s+isometrico|Asimmetria)\b)",
            chunk,
            flags=re.IGNORECASE,
        )
        if len(sub) <= 1 and chunk.count(",") >= 2:
            sub = [p.strip() for p in chunk.split(",") if p.strip()]
        for p in sub:
            p = _RX_NESTED_DISTRETTO.sub("", p.strip().strip("[]").rstrip(".,;")).strip()
            if _RX_LOC_ONLY_CORPO.match(p):
                continue
            if len(p) > 6:
                parts.append(p)
    return parts if parts else ([c] if c else [])


def _compatta_corpo_inline(corpo: str) -> str:
    """
    Dedup inline; collassa multi-frammento in prosa.

    Regola 6: atomizza « e » tra reperti indipendenti e collassa stem near-dup
    (anti-loop idempotente). Non espande sede+lato né droppa lateralità orfana:
    quelle decisioni sono del fuse per distretto (``fondi_frammenti_esame_in_prosa``).
    """
    raw0 = str(corpo or "").strip()
    if not raw0:
        return ""

    def _passa_frammento_grezzo(text: str) -> str:
        """Strip congiunzione; conserva lateralità / label nuda per il fuse distretto."""
        p = _strip_cong_orfana_testa(text)
        p = re.sub(r"\s+", " ", p).strip(" .;")
        if not p or _RX_ELLISSI_PURA.match(p):
            return ""
        # Coda orfana tipizzata (non lateralità, non sede+lato): drop subito
        if _RX_CODA_ORFANA_ESAME.match(p) or _RX_LOC_ONLY_CORPO.match(p):
            # «Al piede» / «Più della cervicale» — non utili a nessun livello
            if not _RX_SOLO_LATERALITA.match(p) and not _RX_SEDE_LATO_SOLA.match(p):
                return ""
        if _RX_SOLO_LATERALITA.match(p) or _RX_SEDE_LATO_SOLA.match(p):
            return _normalizza_corpo_per_referto(p) or p
        return _normalizza_corpo_per_referto(p)

    # Atomizza sempre (; / . / « e » tra reperti) — anche prosa già fusa
    seed_parts: List[str] = []
    if re.search(r"\.\s+\S", raw0):
        seed_parts = [p.strip().rstrip(".") for p in re.split(r"\.\s+", raw0) if p.strip()]
    else:
        seed_parts = _split_clausole_inline_corpo(raw0) or [raw0]

    parts: List[str] = []
    for seed in seed_parts:
        atoms = _atomizza_clausole_prosa_esame(seed)
        parts.extend(atoms if atoms else ([seed] if seed else []))

    if not parts:
        return _passa_frammento_grezzo(raw0)

    out: List[str] = []
    seen: Set[str] = set()
    for raw in parts:
        p = _passa_frammento_grezzo(raw)
        if not p:
            continue
        # Lateralità / sede nuda: tieni per fuse distretto (no near-dup aggressivo)
        if _RX_SOLO_LATERALITA.match(p) or _RX_SEDE_LATO_SOLA.match(p):
            out.append(p)
            continue
        if len(p) < 3:
            continue
        if _frase_simile_gia_presente(p, seen):
            continue
        replaced = False
        for i, kept in enumerate(out):
            if _RX_SOLO_LATERALITA.match(kept) or _RX_SEDE_LATO_SOLA.match(kept):
                continue
            kl, pl = kept.lower(), p.lower()
            if pl == kl or _e_stesso_stem_clausola(p, kept):
                if len(p) > len(kept):
                    out[i] = p
                    fp_new = _fingerprint_clinico(p)
                    st_new = _stem_clausola_esame(p)
                    if fp_new:
                        seen.add(fp_new)
                    if st_new:
                        seen.add(st_new)
                replaced = True
                break
            if len(pl) >= 18 and (pl in kl or kl in pl):
                if len(p) > len(kept):
                    out[i] = p
                replaced = True
                break
            if _e_near_dup_palpazione(p, kept):
                if len(p) >= len(kept):
                    out[i] = p
                replaced = True
                break
            tail_len = min(28, len(pl), len(kl))
            if tail_len >= 18 and pl[-tail_len:] == kl[-tail_len:]:
                if len(p) >= len(kept):
                    out[i] = p
                replaced = True
                break
        if replaced:
            continue
        fp = _fingerprint_clinico(p)
        st = _stem_clausola_esame(p)
        if fp:
            seen.add(fp)
        if st:
            seen.add(st)
        out.append(p)
    if not out:
        return ""
    # Un solo pezzo residuo (anche lateralità/label): non espandere qui
    if len(out) == 1:
        return out[0]
    return fondi_frammenti_esame_in_prosa(out)


def _ripulisci_riga_note_esame(line: str, *, contesto: str = "") -> str:
    """Normalizza una riga: artefatti, dedup inline, titolo distretto (no Reperto clinico vago)."""
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return ""
    # Drop / ripara code ASR monche prima del titolo distretto
    s = strip_coda_asr_troncata_o(s)
    if not s or e_clausola_o_asr_troncata(s):
        return ""
    titolo, corpo = _split_titolo_corpo(s)
    corpo = _compatta_corpo_inline(corpo or s)
    if not corpo:
        return ""
    if titolo and titolo.lower() not in _PREFISSI_GENERICI:
        base = f"{titolo.strip()}: {corpo}."
    else:
        base = corpo
    try:
        from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

        return arricchisci_riga_esame_anatomia(base, contesto=contesto)
    except Exception:
        if titolo and titolo.lower() not in _PREFISSI_GENERICI:
            return f"{titolo.strip()}: {corpo}."
        try:
            from core.ds_da_note_esame import _rileva_distretto_canonico

            d = _rileva_distretto_canonico(corpo)
            if d:
                return f"{d}: {corpo}."
        except Exception:
            pass
        return f"{corpo}." if not corpo.endswith(".") else corpo


def _dedupe_righe_osservazioni_final(lines: List[str]) -> List[str]:
    """Dedup tra righe intere (superset / parafrasi). Distretti diversi restano distinti."""
    ripulite = [_ripulisci_riga_note_esame(x) for x in lines]
    ripulite = [x for x in ripulite if x]
    if len(ripulite) < 2:
        return ripulite
    out: List[str] = []
    seen: Set[str] = set()
    for line in ripulite:
        titolo, corpo = _split_titolo_corpo(line)
        lab = _lab_da_titolo_esplicito(titolo or "") if titolo else None
        fp = _fingerprint_dedup_riga(line)
        if fp and fp in seen:
            continue
        skip = False
        for i, kept in enumerate(out):
            k_tit, kept_corpo = _split_titolo_corpo(kept)
            k_lab = _lab_da_titolo_esplicito(k_tit or "") if k_tit else None
            if not corpo or not kept_corpo:
                continue
            # Distretti anatomici diversi → non collassare (Spalla ≠ ATM)
            if lab and k_lab and lab != k_lab and lab != "altro" and k_lab != "altro":
                continue
            if corpo.lower() == kept_corpo.lower():
                skip = True
                break
            if corpo.lower() in kept_corpo.lower() or kept_corpo.lower() in corpo.lower():
                if len(corpo) > len(kept_corpo):
                    out[i] = line
                skip = True
                break
            # Stesso distretto (o senza titolo): parafrasi near-dup
            if (lab == k_lab) or (not lab and not k_lab):
                if _frase_simile_gia_presente(
                    corpo, {_fingerprint_clinico(kept_corpo), kept_corpo}
                ):
                    if len(corpo) > len(kept_corpo) + 12:
                        out[i] = line
                    skip = True
                    break
        if skip:
            continue
        out.append(line)
        if fp:
            seen.add(fp)
        if corpo:
            seen.add(_fingerprint_clinico(corpo))
    return out


def _split_titolo_corpo(line: str) -> Tuple[Optional[str], str]:
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return None, ""
    # Solo prefisso distretto in testa (≤48): evita di spezzare su «(TART: …)»
    if ":" in s[:48]:
        head, body = s.split(":", 1)
        head = head.strip()
        body = body.strip()
        if (
            head
            and len(head) <= 40
            and head.lower() not in _PREFISSI_GENERICI
            and body
        ):
            return head, body
    body = _RX_PREFIX_GENERICO.sub("", s).strip()
    return None, body or s


def _lab_da_titolo_esplicito(titolo: str) -> Optional[str]:
    t = (titolo or "").strip().lower()
    if not t:
        return None
    if "sacro" in t:
        return "sacro"
    if "ginocchio" in t:
        return "ginocchio"
    if t == "atm" or "atm" in t:
        return "atm_trigemino"
    if "trigemin" in t or "sistema nervoso trigeminale" in t:
        return "atm_trigemino"
    if "lombare" in t or ("regione" in t and "lomb" in t):
        return "lombare"
    if "cervic" in t or t == "collo":
        return "collo"
    if "anca" in t:
        return "anca"
    if "caviglia" in t:
        return "caviglia"
    # Arti / segmenti non sempre presenti in region_labels_da_testo
    if re.search(r"(?i)\barto\s+superiore\b", t) or t in {"braccio", "braccia", "omero"}:
        return "arto_superiore"
    if "avambracci" in t or "radio-ulnar" in t:
        return "avambraccio"
    if "gomit" in t:
        return "gomito"
    if "spall" in t:
        return "spalla"
    if "glute" in t or "trocanter" in t or "natic" in t:
        return "gluteo"
    if re.search(r"(?i)\b(?:pied[ei]|alluce|metatars|mtp|primo\s+dito)\b", t):
        return "piede"
    if re.search(r"(?i)\b(?:polso|mano|mani)\b", t):
        return "mano_polso"
    if re.search(r"(?i)\barto\s+inferiore\b", t) or t in {"gamba", "gambe", "coscia", "cosce"}:
        return "arto_inferiore"
    if re.search(r"(?i)\borecchi", t) or t in {"orecchio", "orecchie"}:
        return "orecchio"
    regs = region_labels_da_testo(t)
    for lab in _PRIORITA_LAB:
        if lab in regs:
            return lab
    if regs:
        # Qualsiasi lab geo riconosciuta anche se fuori dalla lista priorità storica
        return sorted(regs)[0]
    return None


_RX_CLAUSE_SPLIT = re.compile(
    r"\s*;\s*"
    r"|,\s+(?=(?i:caviglia|ginocchio|anca(?:\s+sinistr\w*|\s+destr\w*)?|"
    r"atm\b|trigemin|cervical|lombar|clavicol|trocanter|glute|"
    r"punti\s+trigger|rigidità dell|blocco del movimento|"
    r"apertura\s+mobilit|apertura\s+(?:massima\s+)?(?:della\s+)?bocca|"
    r"i\s+movimenti\s+di\s+(?:estension|flession)|"
    r"valutazione\s+(?:apertura|sul\s+lettino)|"
    r"test\s+isometrico|asimmetria\s+o\s+conflitto))"
    r"|\.\s+(?=(?i:[A-ZÀÈÉÌÒÙ]|Spalla|ATM|Cervicale|Lombare|Alla\s|Ginocchio))"
)

_RX_NESTED_DISTRETTO = re.compile(
    r"(?i)\b(?:spalla|atm(?:\s*/\s*mandibola)?|cervicale|lombare|ginocchio|anca)\s*:\s*"
)
_RX_LOC_ONLY_CORPO = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:"
    r"(?:alla|della|del|di|nella|nel|sulla|sul|al|a)\s+"
    r"(?:spalla|scapola|cervicale|lombare|ginocchio|anca|atm|collo|mandibola|"
    r"piede|piedi|caviglia|gomito|sacro|gluteo|nuca)"
    r"|a\s+livello\s+(?:cervicale|lombare|dorsale|della\s+\w+|del\s+\w+)"
    r"|pi[uù]\s+(?:dell[aoe]|del|di)\s+\w+"
    r")\s*\.?$"
)


def _clausole_da_corpo(corpo: str) -> List[str]:
    raw = str(corpo or "").strip()
    if not raw:
        return []
    # Non spezzare dentro parentetiche (es. TART: T=2; A=2) né su ; introdotti dall'ortografia
    held: List[str] = []

    def _hold(m: re.Match) -> str:
        held.append(m.group(0))
        return f"\x00H{len(held) - 1}\x00"

    masked = re.sub(r"\([^)]{0,120}\)", _hold, raw)

    def _unhold(s: str) -> str:
        def _rest(m: re.Match) -> str:
            i = int(m.group(1))
            return held[i] if 0 <= i < len(held) else m.group(0)

        return re.sub(r"\x00H(\d+)\x00", _rest, s)

    parts = [p.strip().strip(".") for p in _RX_CLAUSE_SPLIT.split(masked) if p.strip()]
    out: List[str] = []
    for p in parts:
        p = _unhold(p)
        # Nested «Spalla: Alla spalla» → drop loc-only; keep clinical tail
        p = _RX_NESTED_DISTRETTO.sub("", p).strip()
        if _RX_LOC_ONLY_CORPO.match(p):
            continue
        if p:
            out.append(p)
    return out if out else ([raw.strip()] if raw.strip() else [])


_RX_BOUNDARY_MULTI_DIST = re.compile(
    r"(?:[;.]\s+)|(?:,\s+)|(?:\s+e(?:d)?\s+)"
)
# «Lombare (destra) e maxillo-mandibolare (sinistra)» — cut sul « e », non mid-token.
_RX_PAIR_LATERALITA_E = re.compile(
    r"(?i)^(.+?\([^)]*\))\s+e\s+(.+?\([^)]*\))\.?$"
)


def _spezza_corpo_multi_master(corpo: str) -> List[str]:
    """Se una clausola ha ≥2 ambiti master distinti separati da ;/. /, / « e », spezza."""
    s = str(corpo or "").strip()
    if not s or len(s) < 12:
        return [s] if s else []
    # Pair laterality esplicito: evita di tagliare «maxillo-mandibolare» a metà.
    m_pair = _RX_PAIR_LATERALITA_E.match(s)
    if m_pair:
        a, b = m_pair.group(1).strip(), m_pair.group(2).strip()
        la, lb = _lab_da_corpo(a), _lab_da_corpo(b)
        if la and lb and la != lb:
            return [a, b]
    try:
        from core.distretto_da_master import (
            _ambito_display,
            hits_master_da_clausola,
        )
    except Exception:
        return [s]
    # Maschera parentetiche: «(riferita … polsi e ginocchia)» non deve creare hit.
    masked = re.sub(r"\([^)]{0,200}\)", lambda m: " " * len(m.group(0)), s)
    hits = hits_master_da_clausola(masked)
    by_amb: List[Tuple[int, str]] = []
    seen: Set[str] = set()
    for pos, _reg, disp in hits:
        amb = _ambito_display(disp)
        if not amb or amb in seen:
            continue
        seen.add(amb)
        by_amb.append((pos, disp))
    if len(by_amb) < 2:
        return [s]
    # Solo ; / . come confini generali (virgola / « e » creano falsi split:
    # «(scaleni) e fasciale» + ATM da «apertura bocca»). Il mashup «X (dx) e Y (sx)»
    # è già gestito da _RX_PAIR_LATERALITA_E; i mashup a virgola da _spezza_inline_multi_lab.
    for i in range(1, len(by_amb)):
        pos = by_amb[i][0]
        prev = by_amb[i - 1][0]
        mid = masked[prev:pos]
        if not re.search(r"[;.]", mid):
            return [s]
    cuts = [p for p, _ in by_amb]
    frags: List[str] = []
    for i, (pos, _disp) in enumerate(by_amb):
        end = cuts[i + 1] if i + 1 < len(cuts) else len(s)
        if i == 0:
            start = 0
        else:
            pre = masked[:pos]
            m2 = list(re.finditer(r"[;.]\s+", pre))
            if not m2 or m2[-1].end() <= pos - 56:
                return [s]
            start = m2[-1].end()
        frag = s[start:end].strip(" ,;.")
        if frag:
            frags.append(frag)
    return frags if len(frags) >= 2 else [s]


def _e_stub_locuzione_distretto(part: str) -> bool:
    """True se è solo un’ancora anatomica senza reperto (es. «Polso / alla mano»)."""
    p = _RX_BULLET.sub("", str(part or "").strip()).strip(" .;")
    if not p or len(p) < 4:
        return True
    if _RX_LOC_ONLY_CORPO.match(p):
        return True
    # «Polso / alla mano» / «Polso alla mano» senza reperto clinico
    if re.match(
        r"(?i)^(?:polso|mano|piede|spalla|ginocchio|anca|cervicale|lombare)"
        r"(?:\s*/\s*(?:alla\s+)?(?:mano|polso|piede))?"
        r"(?:\s+alla\s+(?:mano|polso|piede))?"
        r"(?:\s*,)?$",
        p,
    ):
        return True
    if re.match(
        r"(?i)^(?:alla|della|del|di)\s+\w+(?:\s*/\s*\w+)?$",
        p,
    ):
        return True
    return False


def _spezza_inline_multi_lab(corpo: str) -> List[str]:
    """Spezza su virgole/« e » quando le clausole hanno lab anatomici distinti."""
    inline = _split_clausole_inline_corpo(corpo)
    if len(inline) < 2:
        # Anche una sola virgola può separare distretti (cervicale, gonfiore addominale)
        comma_parts = [p.strip() for p in re.split(r",\s+", str(corpo or "")) if p.strip()]
        if len(comma_parts) >= 2:
            labs_c = [_lab_da_corpo(p) for p in comma_parts]
            if len({x for x in labs_c if x}) >= 2:
                inline = comma_parts
    if len(inline) < 2:
        return []
    # Drop ancore anatomiche nude: tiene il reperto clinico (es. gonfiore piede)
    inline = [p for p in inline if not _e_stub_locuzione_distretto(p)]
    if len(inline) < 1:
        return []
    labs = [_lab_da_corpo(p) for p in inline]
    distinct = {x for x in labs if x}
    if len(distinct) < 2 and len(inline) == 1:
        # Un solo reperto dopo drop stub → lascia spezza_riga gestire il titolo
        return inline
    if len(distinct) < 2:
        return []
    return inline


def spezza_riga_per_distretti(line: str) -> List[str]:
    """
    Spezza righe che mescolano più distretti (es. «Cervicale: … ginocchio … anca»)
    in righe «Distretto: reperto» separate prima del raggruppamento referto.
    """
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return []
    titolo_esplicito, corpo = _split_titolo_corpo(s)
    testo = corpo if corpo else s
    parts = _clausole_da_corpo(testo)
    if len(parts) <= 1 and "." in testo:
        parts = [p.strip().strip(".") for p in re.split(r"\.\s+", testo) if p.strip()]
    # Mashup multi-lab su virgole (piede + cervicale nella stessa riga)
    if len(parts) == 1:
        inline_labs = _spezza_inline_multi_lab(parts[0])
        if len(inline_labs) >= 2:
            parts = inline_labs
    # Clausola unica ma multi-ambito master (es. lombare e maxillo-mandibolare)
    if len(parts) == 1:
        multi = _spezza_corpo_multi_master(parts[0])
        if len(multi) >= 2:
            parts = multi
    if len(parts) <= 1:
        return [s]
    default_lab = _lab_da_titolo_esplicito(titolo_esplicito or "") if titolo_esplicito else None
    out: List[str] = []
    for p in parts:
        if riga_e_metadato_estrazione_tart(p):
            continue
        lab = _lab_da_corpo(p) or default_lab
        body = _normalizza_corpo_per_referto(p)
        if not body:
            continue
        if lab and lab != "altro":
            tit = _titolo_display_da_lab(lab, titolo_esplicito if lab == default_lab else None)
            out.append(f"{tit}: {body}.")
        else:
            try:
                from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                out.append(arricchisci_riga_esame_anatomia(body))
            except Exception:
                out.append(f"{body}.")
    return out if out else [s]


def _lab_da_display_master(display: str) -> Optional[str]:
    """Mappa etichetta display master → lab interno referto."""
    d = (display or "").strip().lower()
    if not d:
        return None
    if "trigemin" in d or d.startswith("atm"):
        return "atm_trigemino"
    if "cervical" in d or d == "collo":
        return "collo"
    if "addom" in d:
        return "addome"
    if "spall" in d:
        return "spalla"
    if "lombar" in d:
        return "lombare"
    if "dorsal" in d or "torac" in d:
        return "dorso"
    if "ginocchi" in d:
        return "ginocchio"
    if "cavigl" in d:
        return "caviglia"
    if "anc" == d or d.startswith("anca"):
        return "anca"
    if "sacr" in d:
        return "sacro"
    if "glute" in d or "trocanter" in d:
        return "gluteo"
    if "gomit" in d:
        return "gomito"
    if "pied" in d or "alluce" in d or "metatars" in d or "primo dito" in d:
        return "piede"
    if "polso" in d or "mano" in d:
        return "mano_polso"
    if "clavicol" in d or "scapol" in d:
        return "spalla"
    if "orecch" in d:
        return "orecchio"
    return _lab_da_titolo_esplicito(display)


# Clausole sintomatiche senza anatomia: non ereditano il titolo distretto genitore
# (evita dump S sotto «Orecchio: formicolio; rigidità mattutina; …»).
_RX_SINTOMO_ORFANO = re.compile(
    r"(?i)^(?:riferisce\s+)?"
    r"(?:"
    r"dolore\s+diffuso|"
    r"instabilit[aà]|"
    r"formicol\w*|"
    r"parestes\w*|"
    r"rigidit[aà]\s+mattutina|"
    r"ipersensibilit[aà](?:\s+sensoriale)?|"
    r"non\s+localizzato(?:\s+solo)?\s+a\s+(?:destra|sinistra)|"
    r"sensazione\s+di\b[\w\s'’]{0,48}"
    r")\.?$"
)
_RX_MARKER_ESAME_CLAUSOLA = re.compile(
    r"(?i)\b(?:"
    r"palpaz|tart\b|test\s+(?:di\s+)?|rom\b|mobilit|limitazion|"
    r"resistenza|isometric|rigidit|tension|trigger|muscol|"
    r"dolorab|iperton|osservat|misurat|in\s+seduta|evocabil|"
    r"vibrazion\w*\s+all['\u2019]?\s*orecch"
    r")\b"
)


def _clausola_puo_ereditare_lab(clausola: str, parent_lab: str) -> bool:
    """True se una clausola senza lab proprio può stare sotto il distretto genitore."""
    p = (clausola or "").strip()
    if not p or not parent_lab or parent_lab == "altro":
        return False
    if _RX_SINTOMO_ORFANO.match(p):
        return False
    # Sintomi sistemici / sensoriali: mai sotto un distretto anatomico per eredità
    if re.search(
        r"(?i)\b(?:formicol|parestes|mattutin|ipersensibil|"
        r"luci\s+forti|sensorial|non\s+localizzato|"
        r"dolore\s+diffuso)\b",
        p,
    ):
        return False
    if re.match(r"(?i)^riferisce\s+(?:dolore|fastidio|bruciore)\b", p):
        own = _lab_da_corpo(p)
        return bool(own and own == parent_lab)
    # Distretti sensoriali: solo se la clausola ancora il distretto (own_lab già gestito a monte)
    if parent_lab in ("orecchio", "occhio", "cranio"):
        return bool(_RX_MARKER_ESAME_CLAUSOLA.search(p) and _lab_da_corpo(p) == parent_lab)
    # MSK: eredità se marker d'esame / tessuto, o frase clinica breve senza anatomia altrui
    if _RX_MARKER_ESAME_CLAUSOLA.search(p):
        try:
            from core.distretto_da_master import risolvi_distretto_da_clausola, stesso_ambito_titolo

            hit = risolvi_distretto_da_clausola(p)
            parent_disp = _TITOLO_DA_LAB.get(parent_lab, parent_lab.replace("_", " ").title())
            if hit and parent_disp and not stesso_ambito_titolo(parent_disp, hit):
                return False
        except Exception:
            pass
        return True
    if parent_lab in _TITOLO_DA_LAB and len(p) <= 100:
        try:
            from core.distretto_da_master import risolvi_distretto_da_clausola, stesso_ambito_titolo

            hit = risolvi_distretto_da_clausola(p)
            parent_disp = _TITOLO_DA_LAB.get(parent_lab, "")
            if hit and parent_disp and not stesso_ambito_titolo(parent_disp, hit):
                return False
        except Exception:
            pass
        return True
    return False


def _lab_da_corpo(corpo: str) -> Optional[str]:
    body = (corpo or "").strip()
    if not body:
        return None
    # Ancoraggio master sulla clausola (prima delle keyword geo)
    try:
        from core.distretto_da_master import risolvi_distretto_da_clausola

        disp = risolvi_distretto_da_clausola(body)
        if disp:
            lab_m = _lab_da_display_master(disp)
            if lab_m:
                return lab_m
    except Exception:
        pass
    if _RX_SACRO.search(body):
        return "sacro"
    if re.search(r"(?i)\bpavimento\s+(?:della\s+)?bocca\b", body) or re.search(
        r"(?i)\bmuscol\w*\s+del\s+pavimento", body
    ):
        return "atm_trigemino"
    # Supinazione/pronazione → avambraccio (anche senza titolo distrettuale)
    if re.search(r"(?i)\b(?:supinazion\w*|pronazion\w*)\b", body):
        return "avambraccio"
    if re.search(r"(?i)\barto\s+superiore\b", body) or re.search(
        r"(?i)\b(?:bracci[oa]|omero)\b", body
    ):
        return "arto_superiore"
    if re.search(r"(?i)\bavambracci\w*\b", body):
        return "avambraccio"
    if re.search(r"(?i)\borecchi", body):
        return "orecchio"
    regs = region_labels_da_testo(body)
    if "atm_trigemino" in regs or "masticazione" in regs:
        return "atm_trigemino"
    for lab in _PRIORITA_LAB:
        if lab in regs:
            return lab
    if regs:
        return sorted(regs)[0]
    return None



def _titolo_display_da_lab(lab: str, titolo_esplicito: Optional[str] = None) -> str:
    if titolo_esplicito:
        te = titolo_esplicito.strip()
        tl = te.lower()
        if tl not in _PREFISSI_GENERICI:
            if lab == "atm_trigemino" and tl == "atm":
                return "ATM / trigemino"
            # Titolo Polso/mano non vale se il lab risolto è piede
            if lab == "piede" and re.search(r"(?i)\b(?:polso|mano)\b", tl):
                return _TITOLO_DA_LAB.get("piede", "Piede")
            return te
    return _TITOLO_DA_LAB.get(lab, lab.replace("_", " ").title() if lab else "Reperto")


# Prefissi locativi mano/polso in mash con reperto piede («Polso alla mano, … dito del piede»)
_RX_LOC_MANO_POLSO_PREFIX = re.compile(
    r"(?i)^(?:(?:polso|mano)(?:\s*/\s*(?:polso|mano|alla\s+mano))?|"
    r"polso\s+alla\s+mano|alla\s+mano|al\s+polso)"
    r"\s*[,:.\-–—]?\s+"
)


def _scrub_prefissi_mano_se_corpo_piede(corpo: str) -> str:
    """Toglie «alla mano / Polso…» residuali quando il reperto è del piede."""
    c = str(corpo or "").strip()
    if not c:
        return c
    if not re.search(
        r"(?i)\b(?:pied[ei]\b|alluce\w*|metatars\w*|mtp\b|"
        r"primo\s+dito|dito\s+del\s+piede|dita\s+del\s+piede)\b",
        c,
    ):
        return c
    scrubbed = _RX_LOC_MANO_POLSO_PREFIX.sub("", c).strip(" ,;:-")
    scrubbed = re.sub(
        r"(?i)^(?:polso\s*/\s*(?:mano|alla\s+mano))\s*:\s*",
        "",
        scrubbed,
    ).strip(" ,;:-")
    return scrubbed or c


def _normalizza_corpo_per_referto(corpo: str) -> str:
    c = _scrub_prefissi_mano_se_corpo_piede(" ".join(str(corpo or "").split()).strip())
    if not c:
        return ""
    # Anti-troncamento ASR («… Granc.») prima del bucket distretto
    cleaned = strip_coda_asr_troncata_o(c)
    if not cleaned:
        return ""
    # strip_coda può aver lasciato titolo: corpo — usa solo corpo qui
    if ":" in cleaned[:48]:
        _h, body = cleaned.split(":", 1)
        cleaned = body.strip() or cleaned
    c = cleaned.rstrip(".")
    if not c:
        return ""
    if c[0].islower():
        c = c[0].upper() + c[1:]
    return c


# ---------------------------------------------------------------------------
# Prosa leggibile per distretto (corpus-general)
# ---------------------------------------------------------------------------

# (1) Congiunzioni / avverbi orfani in testa a frammento ASR
_RX_CONG_ORFANA_TESTA = re.compile(
    r"(?i)^(?:ma|e|ed|per[oò]|tuttavia|inoltre|anzi|poi|quindi|dunque|"
    r"comunque|anche|invece|per[oò]\s+anche|"
    r"soprattutto|in\s+particolare|specialmente|principalmente)\s+"
)

# Solo lateralità (da attaccare al frammento precedente)
_RX_SOLO_LATERALITA = re.compile(
    r"(?i)^(?:(?:in\s+particolare|soprattutto|specialmente|anche|pi[uù])\s+)?"
    r"(?:a\s+|al\s+|alla\s+)?"
    r"(?P<lato>destra|sinistra|destro|sinistro|dx|sx)"
    r"(?:\s+(?:del\s+collo|della\s+(?:schiena|colonna)|del\s+piede|"
    r"della\s+spalla|del\s+ginocchio))?"
    r"\s*\.?$"
)

# (3) Label anatomica nuda / eco / coda orfana senza predicato clinico
_RX_ETICHETTA_ANATOMICA_NUDA = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:regione\s+)?"
    r"(?:"
    r"cervicale|lombare|dorsale|sacrale|sacro|spalla|ginocchio|anca|"
    r"caviglia|piede|piedi|collo|nuca|gomito|gluteo|addome|"
    r"atm(?:\s*/\s*trigemino)?|trigemino|"
    r"maxillo[\-\s]?mandibolare|temporomandibolare|mandibola|"
    r"rachide(?:\s+(?:cervicale|lombare|dorsale))?"
    r")"
    r"(?:\s+(?:destra|sinistra|destro|sinistro))?"
    r"(?:\s*\(\s*(?:destra|sinistra|destro|sinistro|dx|sx)\s*\))?"
    r"\s*\.?$"
)

_RX_CODA_ORFANA_ESAME = re.compile(
    r"(?i)^(?:[-•*]?\s*)?(?:"
    r"pi[uù]\s+(?:dell[aoe]|del|di)\s+\w+"
    r"|al\s+(?:piede|collo|ginocchio|anca|sacro)"
    r"|…|\.{2,3}|…"
    r")\s*\.?$"
)

# (5) Sede (+ lato) → frase minima completa
_RX_SEDE_LATO_SOLA = re.compile(
    r"(?i)^(?:regione\s+)?"
    r"(?P<sede>"
    r"maxillo[\-\s]?mandibolare|temporomandibolare|atm(?:\s*/\s*trigemino)?|"
    r"trigemino|cervicale|lombare|dorsale|sacrale|sacro|spalla|ginocchio|"
    r"anca|caviglia|piede|collo|gomito|gluteo|mandibola"
    r")"
    r"(?:\s+(?P<lato>destr[oa]|sinistr[oa]))?"
    r"(?:\s*\(\s*(?P<lato2>destr[oa]|sinistr[oa]|dx|sx)\s*\))?"
    r"\s*\.?$"
)

_RX_FAMIGLIA_PALPAZIONE = re.compile(
    r"(?i)\b(?:"
    r"palpaz\w*|dolorabilit\w*|"
    r"sensibil\w*\s+alla\s+palpaz|"
    r"dolore\s+alla\s+(?:pressione|palpaz)|"
    r"doloros\w*\s+alla\s+palpaz"
    r")\b"
)

# Eco corta «Dolorabilità lombare (sinistra)» già coperta da palpazione più ricca
_RX_DOLORAB_DISTRETTO_CORTA = re.compile(
    r"(?i)^dolorabilit[aà]\s+"
    r"(?:cervicale|lombare|dorsale|sacrale|spalla|ginocchio|anca|caviglia|"
    r"piede|collo|atm|maxillo[\-\s]?mandibolare|temporomandibolare)"
    r"(?:\s+(?:destr[oa]|sinistr[oa]))?"
    r"(?:\s*\(\s*(?:destr[oa]|sinistr[oa]|dx|sx)\s*\))?"
    r"\s*\.?$"
)

_RX_ELLISSI_PURA = re.compile(r"^[…\.]+$")


def _strip_cong_orfana_testa(text: str) -> str:
    """(1) Toglie congiunzioni/avverbi orfani in testa (ripetibile)."""
    s = str(text or "").strip()
    if not s:
        return ""
    prev = None
    while s and s != prev:
        prev = s
        s2 = _RX_CONG_ORFANA_TESTA.sub("", s).strip()
        if s2 == s:
            break
        s = s2
    return s


def _normalizza_lato_it(lato: str) -> str:
    t = (lato or "").strip().lower()
    if t in {"dx", "destr", "destro"}:
        return "destra"
    if t in {"sx", "sinistr", "sinistro"}:
        return "sinistra"
    if t in {"destra", "sinistra", "destro", "sinistro"}:
        if t == "destro":
            return "destra"
        if t == "sinistro":
            return "sinistra"
        return t
    return t


def _frase_minima_sede_lato(sede: str, lato: str = "", *, lab: str = "") -> str:
    """(5) Frase minima completa da sola sede (+ lato)."""
    sede_l = re.sub(r"\s+", " ", (sede or "").strip().lower())
    lato_n = _normalizza_lato_it(lato)
    lab_l = (lab or "").strip().lower()
    is_atm = (
        lab_l in {"atm_trigemino", "atm", "masticazione"}
        or bool(
            re.search(
                r"(?i)maxillo|temporomandibol|\batm\b|trigemin|mandibol",
                sede_l,
            )
        )
    )
    if is_atm:
        core = "regione maxillo-mandibolare"
        # Evitare «/» (scrub etichette slash lo spezza in spazi)
        if lato_n:
            return f"Tensione e dolorabilità {core} {lato_n}"
        return f"Tensione e dolorabilità {core}"
    # Altri distretti: predicato d'esame minimo, senza inventare reperti specifici
    nome = sede_l.replace("atm / trigemino", "ATM").replace("atm/trigemino", "ATM")
    if lato_n:
        return f"Reperto alla palpazione in regione {nome} {lato_n}"
    return f"Reperto alla palpazione in regione {nome}"


def _e_etichetta_o_coda_orfana(text: str) -> bool:
    """(3) Label nuda / eco / coda orfana senza predicato."""
    s = _strip_cong_orfana_testa(str(text or "").strip()).strip(" .;")
    if not s or _RX_ELLISSI_PURA.match(s):
        return True
    if _RX_LOC_ONLY_CORPO.match(s) or _RX_CODA_ORFANA_ESAME.match(s):
        return True
    if _RX_ETICHETTA_ANATOMICA_NUDA.match(s):
        return True
    return False


def _e_near_dup_palpazione(a: str, b: str) -> bool:
    """(4) Stessa famiglia palpazione/dolorabilità nello stesso distretto."""
    if not (_RX_FAMIGLIA_PALPAZIONE.search(a) and _RX_FAMIGLIA_PALPAZIONE.search(b)):
        return False
    # Eco corta «Dolorabilità <distretto> (lato)» vs palpazione già ricca
    if _RX_DOLORAB_DISTRETTO_CORTA.match(a.strip()) or _RX_DOLORAB_DISTRETTO_CORTA.match(
        b.strip()
    ):
        return True
    ta, tb = _token_fp_clinico(a), _token_fp_clinico(b)
    if not ta or not tb:
        return False
    # Token clinici «forti» oltre stopword già filtrate
    overlap = len(ta & tb) / max(len(ta | tb), 1)
    if overlap >= 0.40 and (ta & tb):
        return True
    # Entrambi solo famiglia palp + pochi token → near-dup
    if len(ta) <= 5 and len(tb) <= 5 and overlap >= 0.28:
        return True
    return False


def _attacca_lateralita(base: str, lato_raw: str) -> str:
    lato = _normalizza_lato_it(lato_raw)
    if not base or not lato:
        return base
    bl = base.lower()
    if re.search(rf"(?i)\b{re.escape(lato)}\b|\b(?:dx|sx)\b", bl):
        return base
    # Evita «… destra a sinistra» se già c'è un lato opposto: non sovrascrivere
    if re.search(r"(?i)\b(?:destra|sinistra|destro|sinistro)\b", bl):
        return base
    return f"{base.rstrip(' .,;')} {lato}"


def _pulisci_frammento_esame(raw: str) -> str:
    """Normalizza un frammento: strip congiunzione orfana + capitalizzazione."""
    s = _RX_PREFISSO_DISTRETTO_INNER.sub("", str(raw or "").strip()).strip()
    s = _strip_cong_orfana_testa(s)
    s = _strip_artifacti_riga(s)
    s = re.sub(r"\s+", " ", s).strip(" .;")
    if not s or _RX_ELLISSI_PURA.match(s):
        return ""
    return s


def _dedupe_frammenti_esame(parts: List[str]) -> List[str]:
    """(4)+(6) Near-dup / stesso stem nello stesso distretto (+ famiglia palpazione)."""
    out: List[str] = []
    seen: Set[str] = set()
    for p in parts:
        if not p:
            continue
        # Preferisci il più informativo se near-dup
        replaced = False
        for i, kept in enumerate(out):
            if _e_stesso_stem_clausola(p, kept) or _frase_simile_gia_presente(
                p, {kept, _fingerprint_clinico(kept), _stem_clausola_esame(kept)}
            ):
                if len(p) > len(kept) + 6:
                    out[i] = p
                replaced = True
                break
            if _e_near_dup_palpazione(p, kept):
                if len(p) >= len(kept):
                    out[i] = p
                replaced = True
                break
        if replaced:
            continue
        if _frase_simile_gia_presente(p, seen):
            continue
        fp = _fingerprint_clinico(p)
        st = _stem_clausola_esame(p)
        if fp:
            seen.add(fp)
        if st:
            seen.add(st)
        out.append(p)
    return out


def _unisci_chunk_prosa(chunk: List[str]) -> str:
    """Unisce 1–3 clausole in una frase italiana scorrevole (virgole / e)."""
    bits = [c.strip().rstrip(".") for c in chunk if c and c.strip()]
    if not bits:
        return ""
    if len(bits) == 1:
        sent = bits[0]
    elif len(bits) == 2:
        sent = f"{bits[0]} e {bits[1][0].lower() + bits[1][1:] if bits[1][0].isupper() and len(bits[1]) > 1 else bits[1]}"
    else:
        mid = ", ".join(
            (b[0].lower() + b[1:] if i and b[0].isupper() and len(b) > 1 else b)
            for i, b in enumerate(bits[:-1])
        )
        last = bits[-1]
        if last[0].isupper() and len(last) > 1:
            last = last[0].lower() + last[1:]
        sent = f"{mid} e {last}"
    sent = sent.strip()
    if sent and sent[0].islower():
        sent = sent[0].upper() + sent[1:]
    if sent and not sent.endswith((".", "!", "?")):
        sent += "."
    return sent


def fondi_frammenti_esame_in_prosa(
    corpi: Any,
    *,
    lab: str = "",
    titolo: str = "",
) -> str:
    """
    Collassa frammenti dello stesso distretto in prosa clinica leggibile (1–3 frasi).

    Regole tipizzate (vedi docstring del modulo). Deterministico, corpus-general.
    """
    if isinstance(corpi, str):
        seed = _clausole_da_corpo(corpi) or ([corpi] if corpi.strip() else [])
    elif isinstance(corpi, list):
        seed = []
        for c in corpi:
            parts_c = _clausole_da_corpo(str(c or ""))
            if parts_c:
                seed.extend(parts_c)
            elif str(c or "").strip():
                seed.append(str(c).strip())
    else:
        return ""

    # Regola 6: atomizza pezzi già fusi («X e X e Y») prima del dedupe/fuse
    raw_parts: List[str] = []
    for s in seed:
        atoms = _atomizza_clausole_prosa_esame(s)
        raw_parts.extend(atoms if atoms else ([s] if s else []))

    lab_l = (lab or "").strip().lower()
    if not lab_l and titolo:
        lab_l = (_lab_da_titolo_esplicito(titolo) or "").strip().lower()

    cleaned: List[str] = []
    for raw in raw_parts:
        p = _pulisci_frammento_esame(raw)
        if not p:
            continue
        # Lateralità orfana → attacca al precedente
        m_lat = _RX_SOLO_LATERALITA.match(p)
        if m_lat:
            if cleaned:
                cleaned[-1] = _attacca_lateralita(cleaned[-1], m_lat.group("lato"))
            continue
        # Dopo strip congiunzione, «A destra» puro
        m_lat2 = _RX_SOLO_LATERALITA.match(_strip_cong_orfana_testa(p))
        if m_lat2 and not _RX_FAMIGLIA_PALPAZIONE.search(p) and len(p.split()) <= 4:
            if cleaned:
                cleaned[-1] = _attacca_lateralita(cleaned[-1], m_lat2.group("lato"))
            continue
        if _e_etichetta_o_coda_orfana(p):
            # Conserva sede+lato solo se non abbiamo ancora nulla (frase minima dopo)
            if not cleaned:
                m_sede = _RX_SEDE_LATO_SOLA.match(p)
                if m_sede:
                    cleaned.append(p)  # placeholder; espanso sotto se resta solo
            continue
        cleaned.append(_normalizza_corpo_per_referto(p))

    cleaned = [c for c in cleaned if c]
    cleaned = _dedupe_frammenti_esame(cleaned)

    # Solo etichette nuda residue → frase minima
    if not cleaned:
        return ""
    if len(cleaned) == 1 and _RX_SEDE_LATO_SOLA.match(cleaned[0]):
        m = _RX_SEDE_LATO_SOLA.match(cleaned[0])
        assert m is not None
        lato = m.group("lato") or m.group("lato2") or ""
        return _frase_minima_sede_lato(m.group("sede"), lato, lab=lab_l)

    # Se mescolati: drop residuali etichette nude
    cleaned = [c for c in cleaned if not _e_etichetta_o_coda_orfana(c)]
    if not cleaned:
        return ""
    if len(cleaned) == 1 and _RX_SEDE_LATO_SOLA.match(cleaned[0]):
        m = _RX_SEDE_LATO_SOLA.match(cleaned[0])
        assert m is not None
        lato = m.group("lato") or m.group("lato2") or ""
        return _frase_minima_sede_lato(m.group("sede"), lato, lab=lab_l)

    # (2) 1–3 frasi: preferisci 2 clausole/frase (scorrevole, non elenco ;)
    sentences: List[str] = []
    i = 0
    max_sent = 3
    while i < len(cleaned) and len(sentences) < max_sent:
        remaining = len(cleaned) - i
        slots_left = max_sent - len(sentences)
        if slots_left == 1:
            take = min(remaining, 3)
        elif remaining == 1:
            take = 1
        else:
            take = 2
        chunk = cleaned[i : i + take]
        sent = _unisci_chunk_prosa(chunk)
        if sent:
            sentences.append(sent)
        i += take

    # Se avanzano frammenti oltre 3 frasi: appendi all'ultima con « e »
    if i < len(cleaned) and sentences:
        extra = _unisci_chunk_prosa(cleaned[i:]).rstrip(".")
        if extra:
            base = sentences[-1].rstrip(".")
            bit = (
                extra[0].lower() + extra[1:]
                if extra[0].isupper() and len(extra) > 1
                else extra
            )
            sentences[-1] = f"{base} e {bit}."
    elif i < len(cleaned):
        sent = _unisci_chunk_prosa(cleaned[i:])
        if sent:
            sentences.append(sent)

    prosa = " ".join(sentences).strip()
    # Sicurezza: niente `;` residui da pezzi interni
    prosa = re.sub(r"\s*;\s*", ", ", prosa)
    prosa = re.sub(r"\s{2,}", " ", prosa).strip()
    return prosa.rstrip(".")


_RX_PREFISSO_DISTRETTO_INNER = re.compile(
    r"(?i)^(?:atm(?:\s*/\s*trigemino)?|atm|trigemino|cervicale|lombare|"
    r"ginocchio(?:\s+sinistr[oa]?|\s+destr[oa]?)?|anca|sacro)\s*:\s*"
)


def _dedupe_corpi_distretto(corpi: List[str]) -> List[str]:
    """Elimina frasi ripetute o quasi-identiche nello stesso distretto (regola 6)."""
    out: List[str] = []
    seen: Set[str] = set()
    for c in corpi:
        seed = _clausole_da_corpo(str(c or "")) or ([str(c)] if str(c or "").strip() else [])
        atoms: List[str] = []
        for part in seed:
            atoms.extend(_atomizza_clausole_prosa_esame(part) or [part])
        for part in atoms:
            p = _RX_PREFISSO_DISTRETTO_INNER.sub("", part.strip()).strip()
            p = _strip_cong_orfana_testa(p)
            p = _normalizza_corpo_per_referto(p)
            if not p or _e_etichetta_o_coda_orfana(p):
                # Sede+lato sola: tieni (frase minima in fondi_*)
                if not (_RX_SEDE_LATO_SOLA.match(p or "") and not out):
                    continue
            if _frase_simile_gia_presente(p, seen) or any(
                _e_stesso_stem_clausola(p, k) for k in out
            ):
                # Preferisci il più informativo a parità di stem
                for i, k in enumerate(out):
                    if _e_stesso_stem_clausola(p, k) and len(p) > len(k):
                        out[i] = p
                        break
                continue
            if any(_e_near_dup_palpazione(p, k) for k in out):
                # Sostituisci col più lungo
                for i, k in enumerate(out):
                    if _e_near_dup_palpazione(p, k) and len(p) >= len(k):
                        out[i] = p
                        break
                continue
            fp = _fingerprint_clinico(p)
            st = _stem_clausola_esame(p)
            if fp:
                seen.add(fp)
            if st:
                seen.add(st)
            out.append(p)
    return out


def _righe_gia_formattate_per_distretto(lines: List[str]) -> bool:
    if len(lines) < 2:
        return False
    ok = 0
    for raw in lines:
        titolo, corpo = _split_titolo_corpo(raw)
        if not corpo:
            continue
        if titolo and _lab_da_titolo_esplicito(titolo):
            ok += 1
    return ok >= 2


def _rimuovi_reperti_clinici_ridondanti(lines: List[str]) -> List[str]:
    """Elimina righe «Reperto clinico» il cui testo è già in un distretto nominato."""
    if not lines:
        return lines
    dist_fps: Set[str] = set()
    for raw in lines:
        titolo, _corpo = _split_titolo_corpo(raw)
        if titolo and str(titolo).lower().startswith("reperto"):
            continue
        for part in re.split(r"\s*;\s*", _corpo or ""):
            fp = _fingerprint_clinico(part)
            if fp:
                dist_fps.add(fp)
    out: List[str] = []
    for raw in lines:
        titolo, corpo = _split_titolo_corpo(raw)
        if titolo and str(titolo).lower().startswith("reperto"):
            parts = [_normalizza_corpo_per_referto(p) for p in re.split(r"\s*;\s*", corpo or "") if p.strip()]
            parts = [p for p in parts if p and not _frase_simile_gia_presente(p, dist_fps)]
            if not parts:
                continue
            try:
                from core.soap_s_organizzazione import arricchisci_riga_esame_anatomia

                if len(parts) == 1:
                    out.append(arricchisci_riga_esame_anatomia(parts[0]))
                else:
                    out.append(
                        arricchisci_riga_esame_anatomia("; ".join(parts))
                    )
            except Exception:
                if len(parts) == 1:
                    out.append(f"{parts[0]}.")
                else:
                    out.append("; ".join(parts) + ".")
            continue
        out.append(raw)
    return out


def _raggruppa_e_formatta_righe_cliniche(lines: List[str]) -> List[str]:
    """Unisce righe sullo stesso distretto; titolo = distretto anatomico."""
    buckets: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    # Clausole funzionali già assegnate (evita isometrico su ATM se già su Spalla)
    global_clause_fps: Set[str] = set()

    espansi: List[str] = []
    for raw in lines:
        espansi.extend(spezza_riga_per_distretti(_strip_artifacti_riga(raw)))

    for raw in espansi:
        titolo_esplicito, corpo = _split_titolo_corpo(raw)
        if not corpo:
            continue
        lab_titolo = _lab_da_titolo_esplicito(titolo_esplicito or "") if titolo_esplicito else None
        lab_corpo = _lab_da_corpo(corpo)
        # Titolo esplicito solo se coerente col corpo (master); altrimenti corpo vince
        lab = lab_titolo
        if lab_corpo and lab_titolo and lab_corpo != lab_titolo and lab_titolo != "altro":
            try:
                from core.distretto_da_master import stesso_ambito_titolo

                tit_disp = (titolo_esplicito or "").strip()
                from core.distretto_da_master import risolvi_distretto_da_clausola

                corp_disp = risolvi_distretto_da_clausola(corpo) or ""
                if corp_disp and tit_disp and not stesso_ambito_titolo(tit_disp, corp_disp):
                    lab = lab_corpo
                    titolo_esplicito = None
            except Exception:
                lab = lab_corpo
                titolo_esplicito = None
        if not lab:
            lab = lab_corpo or "altro"
        # Clausole «;» / « e » tra reperti → bucket distretto corretto
        clause_seed: List[str] = []
        for part in _clausole_da_corpo(corpo):
            clause_seed.extend(_atomizza_clausole_prosa_esame(part) or [part])
        for part in clause_seed:
            p = _normalizza_corpo_per_referto(
                _compatta_corpo_inline(part) or part
            )
            if not p:
                continue
            # Ri-atomizza se compatta ha lasciato «X e Y» (anti-loop)
            for p in _atomizza_clausole_prosa_esame(p) or [p]:
                p = _normalizza_corpo_per_referto(p)
                if not p:
                    continue
                if _RX_LOC_ONLY_CORPO.match(p):
                    continue
                # Lateralità orfana: attacca subito al corpo precedente dello stesso
                # distretto (fp «a» colliderebbe destra/sinistra se tenute separate).
                m_lat_bucket = _RX_SOLO_LATERALITA.match(p)
                if m_lat_bucket and lab and lab != "altro" and lab in buckets:
                    b_lat = buckets[lab]
                    if b_lat.get("corpi"):
                        b_lat["corpi"][-1] = _attacca_lateralita(
                            b_lat["corpi"][-1], m_lat_bucket.group("lato")
                        )
                    continue
                own_lab = _lab_da_corpo(p)
                if own_lab:
                    plab = own_lab
                elif lab and lab != "altro" and _clausola_puo_ereditare_lab(p, lab):
                    plab = lab
                elif lab == "altro" and titolo_esplicito:
                    # Titolo operatore fuori catalogo: eredità solo se esame o anatomia del titolo
                    tit_lab = _lab_da_titolo_esplicito(titolo_esplicito) or "altro"
                    if tit_lab != "altro" and _clausola_puo_ereditare_lab(p, tit_lab):
                        plab = tit_lab
                    elif _clausola_puo_ereditare_lab(p, "altro"):
                        plab = "altro"
                    else:
                        # Sintomo orfano / incongruente col titolo → drop
                        continue
                else:
                    # Nessun lab proprio e nessuna eredità sicura → non attaccare al genitore
                    if lab and lab != "altro":
                        continue
                    plab = lab or "altro"
                # Non ereditare il distretto anatomico su clausole di sola anamnesi/comorbidità
                # (evita «Alluce: Endometriosi…»).
                if plab == "altro" and lab != "altro":
                    if re.search(
                        r"(?i)\b(?:endometr\w*|emicran\w*|ernia\s+inguinal|"
                        r"intervento\s+chirurgico|terapie\s+farmacologiche|"
                        r"ha\s+una\s+storia\s+di|soffre\s+di\s+(?:destr|sinistr))\b",
                        p,
                    ):
                        continue
                    if not _clausola_puo_ereditare_lab(p, lab):
                        continue
                    plab = lab
                # Lateralità orfana su bucket appena creato / stesso plab
                if m_lat_bucket:
                    key_lat = plab
                    if key_lat in buckets and buckets[key_lat].get("corpi"):
                        buckets[key_lat]["corpi"][-1] = _attacca_lateralita(
                            buckets[key_lat]["corpi"][-1], m_lat_bucket.group("lato")
                        )
                        continue
                fp = _fingerprint_clinico(p)
                st = _stem_clausola_esame(p)
                # Cross-distretto: stessa clausola funzionale già presa → skip
                if fp and _frase_simile_gia_presente(p, global_clause_fps):
                    # Eccezione: nucleo specifico del distretto corrente (apertura ATM vs generico)
                    is_atm_specific = plab == "atm_trigemino" and re.search(
                        r"(?i)apertura|mandibol|mastic|bocca", p
                    )
                    if not is_atm_specific:
                        continue
                key = plab
                if key not in buckets:
                    buckets[key] = {
                        "lab": plab,
                        "titolo": titolo_esplicito if plab == lab else None,
                        "corpi": [],
                    }
                    order.append(key)
                b = buckets[key]
                if titolo_esplicito and not b.get("titolo") and plab == lab:
                    b["titolo"] = titolo_esplicito
                fps = {_fingerprint_clinico(x) for x in b["corpi"]}
                stems = {_stem_clausola_esame(x) for x in b["corpi"]}
                # Non collidere su fp degeneri (es. solo «a» da lateralità)
                if fp and len(fp) >= 4 and fp in fps:
                    continue
                if st and len(st) >= 12 and st in stems:
                    continue
                if _frase_simile_gia_presente(p, fps | stems | {x for x in b["corpi"]}):
                    continue
                if any(_e_stesso_stem_clausola(p, x) for x in b["corpi"]):
                    continue
                b["corpi"].append(p)
                if fp and len(fp) >= 4:
                    global_clause_fps.add(fp)
                if st and len(st) >= 12:
                    global_clause_fps.add(st)

    out: List[str] = []
    for key in order:
        b = buckets[key]
        corpi = _dedupe_corpi_distretto(b.get("corpi") or [])
        if not corpi:
            continue
        lab = str(b.get("lab") or key)
        titolo_esplicito = str(b.get("titolo") or "").strip()
        if lab == "altro":
            # Non scartare titoli distrettuali scritti dall'operatore
            # (es. «Arto superiore: …») anche se fuori dal catalogo geo storico.
            if not titolo_esplicito or titolo_esplicito.lower() in _PREFISSI_GENERICI:
                continue
            titolo = titolo_esplicito
        else:
            titolo = _titolo_display_da_lab(lab, titolo_esplicito or None)
        prosa = fondi_frammenti_esame_in_prosa(corpi, lab=lab, titolo=titolo)
        if not prosa:
            continue
        out.append(f"{titolo}: {prosa.rstrip('.')}.")
    merged = _rimuovi_reperti_clinici_ridondanti(out)
    return [_ripulisci_riga_note_esame(x) for x in merged if x]


def filtra_metadati_righe_note_esame(lines: Any) -> List[str]:
    """Solo metadati TART + dedup (senza raggruppare per distretto — usato anche da estrazione DS)."""
    if not isinstance(lines, list):
        if isinstance(lines, str) and lines.strip():
            lines = [ln.strip() for ln in lines.splitlines() if ln.strip()]
        else:
            return []
    # Prima: dialogo ASR → bullet clinici o drop (così DS/PDF non vedono «cioè/diciamo»).
    lines = scrub_righe_esame_dialogo(lines)
    out: List[str] = []
    seen: Set[str] = set()
    for raw in lines:
        s = _strip_artifacti_riga(str(raw or "").strip())
        if not s:
            continue
        if riga_e_metadato_estrazione_tart(s):
            continue
        if riga_e_contesto_procedurale_esame(s):
            continue
        fp = _fingerprint_dedup_riga(s)
        if fp and fp in seen:
            continue
        if fp:
            seen.add(fp)
        out.append(s)
    return out


def formatta_righe_note_esame_referto(lines: Any) -> List[str]:
    """Presentazione referto: distretto al posto di «Reperto clinico», merge per area."""
    filtrate = filtra_metadati_righe_note_esame(lines)
    raggruppate = _raggruppa_e_formatta_righe_cliniche(filtrate)
    return _dedupe_righe_osservazioni_final(raggruppate)


def formatta_blob_segni_clinici_referto(blob: str) -> str:
    """
    Stesso pipeline delle note d'esame (clause-split → master → regroup)
    su ``segni_clinici`` (stringa PDF/UI), senza nuovi vincoli COMPITO.
    """
    raw = str(blob or "").strip()
    if not raw:
        return ""
    candidates: List[str] = []
    for line in re.split(r"\n+", raw):
        core = _RX_BULLET.sub("", (line or "").strip()).strip()
        if not core:
            continue
        for piece in spezza_riga_per_distretti(core):
            if piece:
                candidates.append(piece)
    if not candidates:
        return raw
    grouped = formatta_righe_note_esame_referto(candidates)
    if not grouped:
        return raw
    return "\n".join(grouped)


def pulisci_righe_note_esame_referto(lines: Any) -> List[str]:
    """Filtra metadati + formatta per distretto (UI / referto / persist)."""
    return formatta_righe_note_esame_referto(lines)


def _osservazioni_esame_as_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]
    return []


def pulisci_objective_osservazioni_esame_referto(objective: Dict[str, Any]) -> Dict[str, Any]:
    """Ripulisce ``osservazioni_esame`` in-place; restituisce ``objective``."""
    if not isinstance(objective, dict):
        return objective
    raw = objective.get("osservazioni_esame")
    if raw is None:
        return objective
    cleaned = pulisci_righe_note_esame_referto(_osservazioni_esame_as_list(raw))
    if cleaned:
        objective["osservazioni_esame"] = cleaned
    else:
        objective.pop("osservazioni_esame", None)
    return objective


def pulisci_soap_osservazioni_esame_referto(soap: Any) -> Any:
    """Ripulisce ``objective.osservazioni_esame`` nel SOAP (copia profonda)."""
    if not isinstance(soap, dict):
        return soap
    out = copy.deepcopy(soap)
    obj = out.get("objective") or out.get("obiettivo")
    if isinstance(obj, dict):
        pulisci_objective_osservazioni_esame_referto(obj)
        out["objective"] = obj
        if "obiettivo" in out:
            out["obiettivo"] = obj
    return out
