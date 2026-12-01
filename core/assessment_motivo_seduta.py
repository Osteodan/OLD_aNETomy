# -*- coding: utf-8 -*-
"""Motivo di consulto / focus seduta — allineamento A con colloquio e Step 1.

Distingue:
  - **motivo di consulto** = problema nuovo/acuto per cui il paziente viene oggi
  - **follow-up / andamento** = evoluzione di filoni già noti (miglioramento, risoluzione, …)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import _as_clean_list

_RX_PREF_MOTIVO = re.compile(
    r"(?i)^(?:riferisce\s+)?come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?"
)
_RX_PREF_NOVITA = re.compile(
    r"(?i)^(?:novit[aà]\s+di\s+questa\s+seduta\s*:\s*)+"
)
_RX_PREF_ANDAMENTO = re.compile(
    r"(?i)^rispetto\s+(?:alle\s+sedute\s+precedenti|alla\s+seduta\s+precedente),?\s*"
)
_RX_EVOLUTIVO = re.compile(
    r"(?i)\b("
    r"migliora(?:t\w*|ment\w*)|diminuit\w*|scompars\w*|attenuat\w*|"
    r"passato\s+da|quasi\s+(?:assente|scompars|a\s+zero)|"
    r"completamente\s+passat\w*|\bpassat[oa]\b|"
    r"pi[uù]\s+liber\w*|maggiore\s+(?:scioltezza|mobilit)|"
    r"rispetto\s+(?:alla\s+)?sedut[ae]\s+precedent\w*|"
    r"in\s+miglioramento|in\s+risoluzione|"
    r"era\s+(?:un\s+)?(?:problema|disturbo)\s+(?:persistente|cronico)|"
    r"prima\s+era|non\s+si\s+(?:addorment|present)\w*\s+pi[uù]|"
    r"meno\s+(?:intensa|presente|netta)|risoluzione\s+(?:del|di)|"
    r"vas\s+quasi|quasi\s+completamente|"
    # «ridotto/a» solo se confronto esplicito (mai «progressivamente ridotto» da solo)
    r"ridott\w*\s+(?:rispetto|dal|dalla|dopo)|"
    r"(?:si\s+[eè]\s+|hanno\s+)?ridott\w*\s+(?:molto|un\s+po['’]?|abbastanza)\s+rispetto"
    r")\b"
)
_RX_NOVITA_ACUTA = re.compile(
    r"(?i)\b("
    r"nuovo\s+(?:fastidio|dolore|sintomo)|insorto\s+(?:di\s+)?recente|"
    r"prima\s+segnalazione|emerso(?:\s+in\s+seduta)?|acut\w*\s+insort|"
    r"peggiorat\w*\s+con\s+il\s+movimento|difficile\s+alzarsi"
    r")\b"
)


def _norm_blob(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower())[:220]


def _cap_frase(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").strip())
    if not t:
        return ""
    if t[0].islower():
        t = t[0].upper() + t[1:]
    if t[-1] not in ".!?":
        t += "."
    return t


def _corpo_motivo_consulto_nudo(body: str) -> str:
    """Nucleo clinico senza prefissi/verbi meta, pronto per l'incipit espositivo."""
    b = re.sub(r"\s+", " ", str(body or "").strip()).rstrip(".!?")
    if not b:
        return ""
    for _ in range(4):
        nxt = _RX_PREF_MOTIVO.sub("", b).strip()
        nxt = re.sub(
            r"(?i)^(?:(?:il\s+|la\s+)?paziente\s+)?"
            r"(?:riferisce|descrive|lamenta|segnala|presenta|denuncia|accusa|"
            r"nota|racconta|indica|riporta)\s+",
            "",
            nxt,
        ).strip()
        if nxt == b:
            break
        b = nxt
    if not b:
        return ""
    # Evita minuscola su acronimi (ATM, ROM, VAS)
    if b[0].isupper() and not re.match(r"^[A-Z]{2,}\b", b):
        b = b[0].lower() + b[1:]
    return b


# Dopo «riferisce [SN]» un secondo verbo finito spezza il periodo (tipico post-process 2.1).
# Stile prosa clinica classica: participio («…, insorto…») come nella vecchia aNETomy.
_RX_E_PARTICIPIO_INSORGENZA = re.compile(
    r"(?i)(?<![,;:])\s+(?:è|sono|era|erano)\s+"
    r"(?P<part>insort\w*|compars\w*|emers\w*|iniziat\w*|presentat\w*|insorto|"
    r"comparso|emerso|iniziato|presentato)\b"
)
_RX_VERBO_FINITO_EVENTO = re.compile(
    r"(?i)(?<![,;:])\s+(?P<v>compare|compaiono|insorge|insorgono|sorge|sorgono|"
    r"appare|appaiono|risulta|risultano)\b"
)
# «riferisce la condizione alla coscia ha comportato X» → «riferisce X»
_RX_META_CONDIZIONE_HA_PP = re.compile(
    r"(?i)^(?:la\s+condizione|il\s+quadro|il\s+problema|la\s+sintomatologia|"
    r"la\s+situazione|il\s+disturbo)"
    r"(?:\s+(?:alla?|del|della|dello|di|in)\s+[\w'\u2019]+(?:\s+\w+){0,4})?\s+"
    r"(?:ha|hanno|aveva|avevano)\s+"
    r"(?:comportat\w*|causat\w*|provocat\w*|determinat\w*|generat\w*|portato\s+a)\s+"
)
# «riferisce la X ha/hanno Y-ato» senza «che» → inserisci «che»
_RX_SN_HA_PARTICIPIO = re.compile(
    r"(?i)^(?P<sn>(?:la|il|lo|l['\u2019]|una|un|le|i|gli)\s+"
    r"(?!(?:sensazione|parestesia|rigidit|dolore|fastidio|bruciore|limitazione|"
    r"comparsa|insorgenza)\b)[^.]{2,70}?)\s+"
    r"(?P<aux>ha|hanno|aveva|avevano)\s+"
    r"(?P<pp>\w+(?:ato|ati|ata|ate|uto|uti|uta|ute))\b"
)
_RX_REGIONE_TRONCA = re.compile(
    r"(?i),\s*in\s+particolare\s+nella\s+regione(?=\s+e\b|,|\.|$)"
)
_RX_VAS_APPICICATO = re.compile(
    r"(?i)(?:,\s*)?e\s+una\s+valutazione\s+del\s+dolore(?:\s+generale)?\s+"
    r"di\s+(\d+\s*[-–/]\s*\d+|\d+)\s*/\s*10"
)


def _ricuci_corpo_dopo_riferisce(body: str) -> str:
    """Ripara il corpo dopo «riferisce» / cornice motivo (un periodo)."""
    body2 = str(body or "").strip()
    if not body2:
        return ""
    # Meta «la condizione … ha comportato X» → tieni solo X
    body2, n_meta = _RX_META_CONDIZIONE_HA_PP.subn("", body2, count=1)
    body2 = body2.strip(" ,;")
    if n_meta == 0 and not re.match(r"(?i)^che\b", body2):
        m_sn = _RX_SN_HA_PARTICIPIO.match(body2)
        if m_sn:
            body2 = f"che {body2}"
    body2, n = _RX_E_PARTICIPIO_INSORGENZA.subn(
        lambda mm: f", {mm.group('part')}", body2, count=1
    )
    if n == 0:
        body2, n = _RX_VERBO_FINITO_EVENTO.subn(
            lambda mm: f", che {mm.group('v')}", body2, count=1
        )
    body2 = _RX_REGIONE_TRONCA.sub("", body2)
    body2 = _RX_VAS_APPICICATO.sub(r", con intensità riferita \1/10", body2)
    return re.sub(r"\s{2,}", " ", body2).strip(" ,;")


def ricuci_periodo_dopo_riferisce(text: str) -> str:
    """
    Mantiene l'organizzazione SOAP (cornice motivo) ma ripara la sintassi del periodo.

    Tipico errore da incollaggio: «riferisce l'episodio … è insorto …»
    → «riferisce l'episodio …, insorto …» (prosa clinica continua, stile v1).
    Anche: «riferisce la condizione … ha comportato X» → «riferisce X».
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""

    def _solo_dopo_cornice_motivo(s: str) -> str:
        m = re.match(
            r"(?i)^(?P<pre>come\s+motivo\s+di\s+consulto\s+riferisce\s+)(?P<body>.+)$",
            s,
        )
        if not m:
            m2 = re.match(r"(?i)^(?P<pre>riferisce\s+)(?P<body>.+)$", s)
            if m2:
                pre, body = m2.group("pre"), m2.group("body")
            else:
                body, pre = s, ""
        else:
            pre, body = m.group("pre"), m.group("body")

        body2 = _ricuci_corpo_dopo_riferisce(body)
        return f"{pre}{body2}" if pre else body2

    # Applica alla prima frase (o all'intero blocco se un solo periodo)
    parti = re.split(r"(?<=[.!?])\s+", t)
    if not parti:
        return t
    parti[0] = _solo_dopo_cornice_motivo(parti[0])
    # Anche frasi successive che aprono con «riferisce/segnala»
    for i in range(1, len(parti)):
        if re.match(r"(?i)^(?:riferisce|segnala(?:\s+inoltre)?|nota(?:\s+anche)?)\s+", parti[i]):
            m = re.match(
                r"(?i)^(?P<pre>(?:riferisce|segnala(?:\s+inoltre)?|nota(?:\s+anche)?)\s+)"
                r"(?P<body>.+)$",
                parti[i],
            )
            if m:
                parti[i] = f"{m.group('pre')}{_ricuci_corpo_dopo_riferisce(m.group('body'))}"
    out = " ".join(p for p in parti if p).strip()
    out = re.sub(r"\s+,", ",", out)
    out = re.sub(r",\s*,+", ", ", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def formatta_frase_motivo_consulto(body: str, *, forza_motivo: bool = True) -> str:
    """
    Forma espositiva del motivo di consulto (prima visita / novità acuta).

    Cornice: «Come motivo di consulto riferisce …».
    Con ``forza_motivo=False`` restituisce solo il corpo capitalizzato (follow-up).
    """
    b = _corpo_motivo_consulto_nudo(body)
    if not b:
        return ""
    b = _ricuci_corpo_dopo_riferisce(b)
    b = re.sub(r"\s{2,}", " ", b).strip(" ,;")
    if not forza_motivo:
        return ricuci_periodo_dopo_riferisce(_cap_frase(b))
    frase = _cap_frase(f"Come motivo di consulto riferisce {b}")
    return ricuci_periodo_dopo_riferisce(frase)


def _tokeni_clinici(text: str) -> set:
    stop = {
        "il", "lo", "la", "i", "gli", "le", "un", "una", "di", "da", "a", "al",
        "del", "della", "con", "per", "su", "e", "o", "che", "in", "nel", "non",
        "si", "come", "riferisce", "dolore", "sensazione", "sintomatologia",
        "tipo", "durante", "anche", "senza", "dopo", "circa",
    }
    return {
        w
        for w in re.findall(r"[a-zàèéìòù]{4,}", str(text or "").lower())
        if w not in stop
    }


def _overlap_token(a: str, b: str) -> float:
    ta, tb = _tokeni_clinici(a), _tokeni_clinici(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def apertura_prosa_sintomi(sintomi_txt: str) -> str:
    """Prima unità clinica di ``descrizione_sintomi`` (frase o primo pezzo elenco)."""
    s = str(sintomi_txt or "").strip()
    if not s:
        return ""
    # Elenco telegrafico: «A, B, C»
    if "\n" not in s and s.count(",") >= 2 and not re.search(r"[.!?]", s):
        return s.split(",")[0].strip()
    # Elenco bullet
    if re.match(r"^[-*•]\s+", s):
        prima = s.splitlines()[0]
        return re.sub(r"^[-*•]\s*", "", prima).strip()
    parti = re.split(r"(?<=[.!?])\s+", s)
    return (parti[0] if parti else s).strip()


def motivo_primario_da_prosa_s(sintomi_txt: str) -> str:
    """Motivo primario = apertura di S / Sintomi riferiti Step 1."""
    ap = apertura_prosa_sintomi(sintomi_txt)
    if len(ap) < 8:
        return ""
    return ap.rstrip(".;:")


def motivo_coerente_con_apertura_s(motivo: str, sintomi_txt: str) -> str:
    """
    Se ``motivo`` contraddice l'apertura di S (es. motivo=coccige, S apre col piriforme),
    scarta il motivo: SoT = ordine Step 1 / descrizione_sintomi.
    """
    m = str(motivo or "").strip()
    s = str(sintomi_txt or "").strip()
    if not m:
        return ""
    if not s:
        return m
    ap = apertura_prosa_sintomi(s)
    ov_ap = _overlap_token(m, ap)
    ov_full = _overlap_token(m, s)
    # Già nell'apertura → non anteporre di nuovo
    if ov_ap >= 0.35 or (ap and ap.lower() in m.lower()) or (m.lower() in ap.lower() and len(m) >= 12):
        return ""
    # Motivo punta a pezzo secondario di S (presente nel testo ma non in apertura)
    if ov_ap < 0.25 and ov_full >= 0.2:
        return ""
    # Motivo del tutto estraneo a S ma S sostanziale → preferisci S
    if ov_full < 0.15 and len(s) >= 40:
        return ""
    return m



def risistema_esposizione_motivo_consulto(text: str) -> str:
    """Riscrive gli incipit malformati già presenti nella prosa."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    # «Riferisce come motivo di consulto X» → «Come motivo di consulto riferisce X»
    t = re.sub(
        r"(?i)^(?:(?:il\s+|la\s+)?paziente\s+)?"
        r"riferisce\s+come\s+motivo\s+di\s+consulto\s+",
        "Come motivo di consulto riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)(?<=[.!?])\s+(?:(?:il\s+|la\s+)?paziente\s+)?"
        r"riferisce\s+come\s+motivo\s+di\s+consulto\s+",
        " Come motivo di consulto riferisce ",
        t,
    )
    # «Come motivo di consulto X» senza verbo → aggiungi «riferisce»
    t = re.sub(
        r"(?i)^come\s+motivo\s+di\s+consulto\s+(?!riferisce\b)",
        "Come motivo di consulto riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)(?<=[.!?])\s+come\s+motivo\s+di\s+consulto\s+(?!riferisce\b)",
        " Come motivo di consulto riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)(come\s+motivo\s+di\s+consulto\s+riferisce)\s+"
        r"(?:riferisce|descrive|lamenta|segnala|presenta|denuncia|accusa|nota|racconta)\s+",
        r"\1 ",
        t,
    )
    t = ricuci_periodo_dopo_riferisce(t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _nuda_frase_focus(frase: str) -> str:
    """Toglie prefissi ripetuti (motivo / novità / andamento / riferisce / verbi meta)."""
    t = str(frase or "").strip()
    # Itera: possono essere impilati
    for _ in range(6):
        nxt = _RX_PREF_MOTIVO.sub("", t).strip()
        nxt = _RX_PREF_NOVITA.sub("", nxt).strip()
        nxt = _RX_PREF_ANDAMENTO.sub("", nxt).strip()
        nxt = re.sub(r"(?i)^riferisce\s+", "", nxt).strip()
        nxt = re.sub(r"(?i)^anche\s+", "", nxt).strip()
        nxt = re.sub(r"(?i)^nota\s+", "", nxt).strip()
        # «descrive/lamenta/… limitazioni» residui dopo strip motivo
        nxt = re.sub(
            r"(?i)^(?:(?:il\s+|la\s+)?paziente\s+)?"
            r"(?:riferisce|descrive|lamenta|segnala|presenta|denuncia|accusa|"
            r"nota|racconta|indica|riporta)\s+",
            "",
            nxt,
        ).strip()
        if nxt == t:
            break
        t = nxt
    return t


def frase_e_andamento_followup(frase: str) -> bool:
    """True se la frase descrive evoluzione di un quadro già noto, non un nuovo motivo."""
    f = str(frase or "").strip()
    if not f:
        return False
    naked = _nuda_frase_focus(f)
    if _RX_NOVITA_ACUTA.search(naked) and not _RX_EVOLUTIVO.search(naked):
        return False
    if _RX_EVOLUTIVO.search(naked):
        if _RX_NOVITA_ACUTA.search(naked) and re.search(
            r"(?i)\b(?:nuovo|insorto|emerso)\b", naked
        ):
            return False
        return True
    return False


def frase_e_novita_o_motivo_acuto(frase: str) -> bool:
    f = str(frase or "").strip()
    if not f:
        return False
    naked = _nuda_frase_focus(f)
    # Evoluzione prevale sulla novità (es. lombare quasi passato ≠ novità)
    if _RX_EVOLUTIVO.search(naked) and not re.search(
        r"(?i)\bnuovo\s+(?:fastidio|dolore|sintomo)\b", naked
    ):
        return False
    if _RX_NOVITA_ACUTA.search(naked):
        return True
    try:
        from core.step1_longitudinale import _motivo_e_acuto_o_recente, _RX_MOTIVO_INTENSO

        return bool(_motivo_e_acuto_o_recente(naked) or _RX_MOTIVO_INTENSO.search(naked))
    except Exception:
        return False


def e_prosa_prevalentemente_followup(text: str) -> bool:
    frasi = [x.strip() for x in re.split(r"(?<=[.!?])\s+", str(text or "")) if x.strip()]
    if not frasi:
        return False
    n_evo = sum(1 for f in frasi if frase_e_andamento_followup(f))
    n_acu = sum(1 for f in frasi if frase_e_novita_o_motivo_acuto(f))
    if n_evo == 0:
        return False
    return n_evo >= n_acu


def _unisci_frasi_italiane(frasi: List[str]) -> str:
    """Unisce frasi già capitalizzate in un paragrafo fluido."""
    xs = [f.rstrip(".!?").strip() for f in frasi if f and f.strip()]
    if not xs:
        return ""
    if len(xs) == 1:
        return _cap_frase(xs[0])
    if len(xs) == 2:
        a, b = xs[0], xs[1]
        if not re.match(r"(?i)^(anche|inoltre|mentre|per[oò]|tuttavia)\b", b):
            b = "inoltre " + b[0].lower() + b[1:]
        return _cap_frase(f"{a}; {b}")
    head = "; ".join(xs[:-1])
    last = xs[-1]
    if not re.match(r"(?i)^(anche|inoltre)\b", last):
        last = "inoltre " + last[0].lower() + last[1:]
    return _cap_frase(f"{head}; {last}")


def ripulisci_abuso_motivo_consulto(text: str) -> str:
    """
    Toglie «(Riferisce) come motivo di consulto» ripetuto su frasi di andamento.

    In follow-up non si etichetta ogni miglioramento come nuovo motivo di consulto.
    """
    raw = re.sub(r"\s+", " ", str(text or "").strip())
    if not raw:
        return ""
    # Spezza anche su «Novità di questa seduta:» se manca il punto
    raw = re.sub(
        r"(?i)(?<=[a-zàèéìòù0-9])\s+(?=novit[aà]\s+di\s+questa\s+seduta\s*:)",
        ". ",
        raw,
    )
    frasi = [x.strip() for x in re.split(r"(?<=[.!?])\s+", raw) if x.strip()]
    andamento: List[str] = []
    novita: List[str] = []
    altro: List[str] = []
    for f in frasi:
        naked = _nuda_frase_focus(f)
        if not naked or len(naked) < 8:
            continue
        if frase_e_andamento_followup(f) or frase_e_andamento_followup(naked):
            andamento.append(_cap_frase(naked))
        elif frase_e_novita_o_motivo_acuto(f) or frase_e_novita_o_motivo_acuto(naked):
            novita.append(_cap_frase(naked))
        else:
            altro.append(_cap_frase(naked))

    parti: List[str] = []
    if andamento:
        corpo = _unisci_frasi_italiane(andamento)
        if not re.match(r"(?i)^rispetto\s+(?:alle\s+sedute|alla\s+seduta)", corpo):
            corpo = "Rispetto alle sedute precedenti, " + corpo[0].lower() + corpo[1:]
        parti.append(_cap_frase(corpo.rstrip(".")))
    if novita:
        pezzi = [_nuda_frase_focus(n) for n in novita]
        pezzi = [p for p in pezzi if p]
        if andamento:
            # Follow-up con elementi nuovi
            if len(pezzi) == 1:
                body = pezzi[0]
                if body[0].isupper():
                    body = body[0].lower() + body[1:]
                parti.append(_cap_frase(f"Novità di questa seduta: {body.rstrip('.')}"))
            else:
                corpo_n = _unisci_frasi_italiane(pezzi)
                body = corpo_n[0].lower() + corpo_n[1:] if corpo_n else ""
                parti.append(_cap_frase(f"Novità di questa seduta: {body.rstrip('.')}"))
        else:
            # Solo acuto/nuovo senza andamento = motivo di consulto (non «novità»)
            primo = pezzi[0]
            resto = pezzi[1:]
            body = primo
            if body[0].isupper():
                body = body[0].lower() + body[1:]
            parti.append(formatta_frase_motivo_consulto(body.rstrip(".")))
            if resto:
                parti.append(_unisci_frasi_italiane(resto))
    if altro and not andamento and not novita:
        primo = altro[0]
        resto = altro[1:]
        if frase_e_novita_o_motivo_acuto(primo) or not e_prosa_prevalentemente_followup(raw):
            body = _nuda_frase_focus(primo)
            if body and body[0].isupper():
                body = body[0].lower() + body[1:]
            parti.append(formatta_frase_motivo_consulto(body.rstrip(".")))
            for a in resto:
                body_a = _nuda_frase_focus(a).rstrip(".!?")
                if body_a and body_a[0].isupper():
                    body_a = body_a[0].lower() + body_a[1:]
                if body_a and not re.match(r"(?i)^(anche|inoltre)\b", body_a):
                    body_a = f"anche {body_a}"
                if body_a:
                    parti.append(_cap_frase(f"Segnala {body_a}"))
        else:
            parti.extend(altro)
    elif altro:
        if andamento:
            # Residui neutri dopo andamento: senza etichetta «motivo»
            parti.append(_unisci_frasi_italiane(altro))
        elif novita:
            # Sintomi correlati dopo il motivo: varia attribuzione (no litania «Riferisce»)
            for i, a in enumerate(altro):
                body_a = _nuda_frase_focus(a).rstrip(".!?")
                if body_a and body_a[0].isupper():
                    body_a = body_a[0].lower() + body_a[1:]
                if not body_a:
                    continue
                if i == 0:
                    if not re.match(r"(?i)^(anche|inoltre)\b", body_a):
                        body_a = f"inoltre {body_a}"
                    parti.append(_cap_frase(f"Segnala {body_a}"))
                else:
                    if not re.match(r"(?i)^(anche|inoltre)\b", body_a):
                        body_a = f"anche {body_a}"
                    parti.append(_cap_frase(f"Nota {body_a}"))
        else:
            parti.extend(altro)

    out = " ".join(p for p in parti if p).strip()
    try:
        from core.sintomi_riferiti_narrativa import riduci_ripetizione_attribuzione_voce

        out = riduci_ripetizione_attribuzione_voce(out)
    except Exception:
        pass
    out = re.sub(r"(?i)(novit[aà]\s+di\s+questa\s+seduta\s*:\s*){2,}", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\.\s*\.", ".", out)
    return out


def _ha_abuso_motivo_su_followup(text: str) -> bool:
    """True solo se c’è confusione reale motivo↔follow-up (non ogni testo con «motivo»)."""
    s = str(text or "").strip()
    if not s:
        return False
    low = s.lower()
    frasi = [x.strip() for x in re.split(r"(?<=[.!?])\s+", s) if x.strip()]
    n_motivo = low.count("come motivo di consulto") + low.count(
        "motivo di consulto di questa seduta"
    )
    if n_motivo > 1:
        return True
    if any(
        ("motivo di consulto" in f.lower() or _RX_PREF_MOTIVO.search(f))
        and frase_e_andamento_followup(f)
        for f in frasi
    ):
        return True
    if e_prosa_prevalentemente_followup(s) and "motivo di consulto" in low:
        return True
    # «Novità» già presente ma stampata anche come motivo (o viceversa)
    if re.search(r"(?i)novit[aà]\s+di\s+questa\s+seduta", s) and "motivo di consulto" in low:
        return True
    return False


def normalizza_prosa_s_motivo_vs_followup(text: str) -> str:
    """
    API unica: corregge in tutta la pipeline S/A l'abuso di «motivo di consulto»
    su frasi di follow-up / andamento. Lascia intatti i motivi acuti già ben formati.
    """
    s = str(text or "").strip()
    if not s:
        return ""
    if _ha_abuso_motivo_su_followup(s):
        return ripulisci_abuso_motivo_consulto(s) or s
    return s


def formatta_focus_seduta(motivo_raw: str, *, step1_parsed: Any = None) -> Tuple[str, str]:
    """
    Ritorna ``(etichetta, prosa)`` per la card Focus seduta.
    """
    raw = str(motivo_raw or "").strip()
    if not raw:
        return "", ""
    try:
        from core.sintassi_clinica_italiana import normalizza_sintassi_campo_soap

        raw = normalizza_sintassi_campo_soap(
            "A",
            "focus_seduta",
            raw,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        ) or raw
    except Exception:
        try:
            from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

            raw = depura_meta_incipit_sintomi(raw) or raw
        except Exception:
            pass
    prosa = ripulisci_abuso_motivo_consulto(raw)
    if not prosa:
        prosa = raw
    # Non riapplicare la cornice «Come motivo di consulto» su prosa di follow-up.
    if not (
        e_prosa_prevalentemente_followup(raw) or e_prosa_prevalentemente_followup(prosa)
    ):
        try:
            prosa = risistema_esposizione_motivo_consulto(prosa)
        except Exception:
            pass
    # Dopo ripulitura: etichetta coerente col contenuto reale
    if e_prosa_prevalentemente_followup(raw) or e_prosa_prevalentemente_followup(prosa):
        if re.search(r"(?i)novit[aà]\s+di\s+questa\s+seduta", prosa):
            return "Focus della seduta (follow-up)", prosa
        return "Andamento in follow-up", prosa
    if re.search(r"(?i)^come\s+motivo\s+di\s+consulto\s+riferisce\b", prosa) or re.search(
        r"(?i)^riferisce\s+come\s+motivo\s+di\s+consulto\b", prosa
    ):
        return "Motivo di questa seduta", prosa
    if frase_e_novita_o_motivo_acuto(raw):
        return "Motivo di questa seduta", prosa
    return "Focus della seduta", prosa


def _token_overlap(a: str, b: str) -> float:
    ta = {w for w in re.findall(r"\w{3,}", _norm_blob(a))}
    tb = {w for w in re.findall(r"\w{3,}", _norm_blob(b))}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def motivo_coperto_da_problemi(
    motivo: str,
    problemi: List[Dict[str, Any]],
    *,
    soglia: float = 0.55,
) -> bool:
    """True se il motivo è già rappresentato nei problemi attuali."""
    m = str(motivo or "").strip()
    if len(m) < 12:
        return True
    descs = [
        str(p.get("descrizione") or "").split("| O:")[0].strip()
        for p in (problemi or [])
        if isinstance(p, dict)
    ]
    descs = [d for d in descs if d]
    if not descs:
        return False
    combined = " ".join(descs)
    if _token_overlap(m, combined) >= soglia:
        return True
    return False


def motivo_richiede_evidenza_in_a(motivo: str, problemi: List[Dict[str, Any]]) -> bool:
    """
    True se il motivo Step 1 va mostrato esplicitamente in A (non coperto dai soli P1).
    """
    m = str(motivo or "").strip()
    if len(m) < 12:
        return False
    if not problemi:
        return True
    if not motivo_coperto_da_problemi(m, problemi, soglia=0.72):
        return True
    descs = [
        str(p.get("descrizione") or "").split("| O:")[0].strip()
        for p in problemi
        if isinstance(p, dict)
    ]
    combined = " ".join(d for d in descs if d)
    if len(m) > max(len(combined) * 1.25, len(combined) + 40):
        return True
    try:
        from core.assessment_filoni import _concetti

        concetti_m = _concetti(m)
        concetti_p = _concetti(combined)
        # Regioni/sintomi salienti nel motivo assenti nei problemi codificati
        if concetti_m - concetti_p - {"dolore"}:
            return True
    except Exception:
        pass
    return False


def _motivo_da_subjective(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    desc = str(sub.get("descrizione_sintomi") or "").strip()
    if not desc:
        return ""
    # Follow-up / abuso motivo↔andamento: ripulisci. Motivo acuto già ben formato: lascia.
    if e_prosa_prevalentemente_followup(desc) or _ha_abuso_motivo_su_followup(desc):
        return ripulisci_abuso_motivo_consulto(desc)[:720] or desc[:720]
    if "come motivo di consulto" in desc.lower():
        return normalizza_prosa_s_motivo_vs_followup(desc)[:720] or desc[:720]
    try:
        from core.step1_subjective_smistamento import strip_motivo_consulto_header

        lines = [strip_motivo_consulto_header(ln.strip()) for ln in desc.replace("\r\n", "\n").split("\n")]
        lines = [ln for ln in lines if ln and len(ln) >= 8]
        if lines:
            from core.clinical_narrative_flow import compose_motivo_lines_to_prose

            prosa = compose_motivo_lines_to_prose(lines[:6])
            if prosa.strip():
                return normalizza_prosa_s_motivo_vs_followup(prosa.strip())[:720] or prosa.strip()[:720]
            return lines[0][:720]
    except Exception:
        pass
    chunk = re.split(r"(?<=[.!?])\s+", desc.replace("\n", " "))[0].strip()
    return chunk[:720] if chunk else desc[:720]


def _motivo_da_step1(step1_parsed: Optional[Dict[str, Any]]) -> str:
    """Sintomi/estratti Step 1 — **senza** CMR (evita lateralità obsoleta in A)."""
    if not isinstance(step1_parsed, dict):
        return ""
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        sintomi = _as_clean_list(estr.get("sintomi_attuali"))
        if sintomi:
            try:
                from core.clinical_narrative_flow import compose_motivo_lines_to_prose

                prosa = compose_motivo_lines_to_prose(sintomi[:8])
                if prosa.strip():
                    return prosa.strip()[:720]
            except Exception:
                pass
            return str(sintomi[0]).strip()[:720]
    narr = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    if narr:
        m = re.search(
            r"(?is)###\s+Motivo\s+del\s+consulto[^\n]*\n(.*?)(?=###|\Z)",
            narr,
        )
        if m:
            body = re.sub(r"^[-*•]\s*", "", m.group(1).strip(), flags=re.MULTILINE)
            body = re.sub(r"\s+", " ", body.split("\n")[0]).strip()
            if len(body) >= 12:
                return body[:720]
    return ""


def _applica_lateralita_a_motivo(
    motivo: str,
    step1_parsed: Optional[Dict[str, Any]],
    *,
    master: Optional[Dict[str, Any]] = None,
) -> str:
    if not (motivo or "").strip() or not isinstance(step1_parsed, dict):
        return motivo or ""
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            _patch_prosa_con_mappa_lateralita,
            mappa_lateralita_solo_confermata,
        )

        mappa = mappa_lateralita_solo_confermata(step1_parsed, master=master)
        if mappa:
            return _patch_prosa_con_mappa_lateralita(str(motivo), mappa)
    except Exception:
        pass
    return motivo


def _ha_lateralita_confermata(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    master: Optional[Dict[str, Any]] = None,
) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    try:
        from core.lateralita_chiarimenti_anamnesi import mappa_lateralita_solo_confermata

        return bool(mappa_lateralita_solo_confermata(step1_parsed, master=master))
    except Exception:
        return False


def estrai_motivo_seduta_principale(
    soap: Optional[Dict[str, Any]] = None,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    cmr: Optional[Dict[str, Any]] = None,
    master: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Motivo/focus seduta: **S** → sintomi Step 1 → CMR (ultimo fallback).
    Lateralità sempre da mappa confermata (chiarimenti + master).
    """
    m_sub = _motivo_da_subjective(soap) if isinstance(soap, dict) else ""
    m_step = _motivo_da_step1(step1_parsed)
    rapp = ""
    if isinstance(cmr, dict):
        rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()

    for candidate in (m_sub, m_step, rapp):
        if candidate and len(candidate.strip()) >= 12:
            return _applica_lateralita_a_motivo(
                candidate, step1_parsed, master=master
            )[:720]
    return ""


def ordina_problemi_per_motivo(
    problemi: List[Dict[str, Any]],
    motivo: str,
) -> List[Dict[str, Any]]:
    """Mette per primo il problema più coerente col motivo di consulto."""
    m = str(motivo or "").strip()
    if not m or not problemi:
        return list(problemi or [])

    def _score(p: Dict[str, Any]) -> float:
        desc = str(p.get("descrizione") or "").split("| O:")[0].strip()
        ov = _token_overlap(m, desc)
        pr = str(p.get("priorita") or p.get("priorita_clinica") or "").strip().lower()
        bonus = 0.15 if pr in ("1", "p1", "alta", "alta_priorita") else 0.0
        try:
            pn = int(p.get("problema_n") or 99)
            bonus += max(0, 0.08 - pn * 0.01)
        except (TypeError, ValueError):
            pass
        return ov + bonus

    return sorted(problemi, key=_score, reverse=True)
