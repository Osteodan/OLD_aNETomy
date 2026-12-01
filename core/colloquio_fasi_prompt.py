# -*- coding: utf-8 -*-
"""Canovaccio seduta tipica aNETomy → routing SOAP (regole semplici, ogni colloquio).

I colloqui ASR della pratica seguono quasi sempre lo stesso arco temporale.
Il modello deve **riconoscere la fase**, non inseguire checklist anatomiche.
"""

from __future__ import annotations

# Blocco corto da iniettare in Step 1 e (in forma compatibile) in SOAP Gemini.
COLLOQUIO_FASI_ROUTING = """
══════════════════════════════════════════════════════════════════
CANOVACCIO SEDUTA (riconosci la fase → smista; non inventare)
══════════════════════════════════════════════════════════════════
I colloqui di questa pratica seguono di solito questo arco:

1. Warm-up / update («come va?», contesto)
2. Motivo attuale («qual è il problema?», come sto ora)
3. Storia + terapie già fatte (iter chiuso)
4. Lettura referti (eco / RM / RX / TAC a voce o portati)
5. Passaggio al lettino (scarpe, «mettiti…», positioning)
6. Esame + teaching (palpazione, «spingi/distendi/lascia», «questo si chiama…»)
7. Piano (esercizi, sedute, follow-up, esami da fare)

Varianti: prima visita = fasi 1–4 più lunghe; follow-up = salto rapido al lettino;
a volte solo triage (1–4 + 7) senza esame.

ROUTING (una fase → un cassetto; non mischiare):
- Fase 2 → sintomi attuali / P1 (voce paziente: dolore, limiti, andamento recente)
- Fase 3 → anamnesi prossima / iter (fatti nel tempo, terapie già terminate)
- Remota (interventi, patologie, farmaci cronici, anche diagnosi incerte se dette così)
  → anamnesi remota / comorbidità — **una riga = un fatto**, prosa clinica autonoma
- Fase 4 → esami/referti citati — **mai** in obiettivo
- Fasi 5–6 → obiettivo / reperti (solo ciò che il terapista vede/tocca/valuta OGGI;
  teaching e manovre sul lettino restano qui, anche se ASR etichetta `[Paziente]`)
- Fase 7 → piano (solo indicazioni **esplicite** del terapista; non inventare)

META (sempre):
- Guarda il **contenuto**, non i tag speaker ASR (spesso sbagliati).
- Italiano clinico corretto; parafrasa, non incollare dialogo grezzo.
- Se un fatto manca → omettilo; non completare con ipotesi.
- Non usare etichette SOAP («S -», «O -») nel testo narrativo.
""".strip()


COLLOQUIO_FASI_ROUTING_COMPATTO = """
**Canovaccio seduta → SOAP:** (2) motivo/come sto ora → P1/S; (3) terapie già fatte / fatti nel tempo → anamnesi prossima; remota/comorbidità → una riga per fatto; (4) eco/RM/RX → S esami (mai O); (5–6) lettino/teaching/spingi → O; (7) esercizi/follow-up espliciti → P. Ignora tag ASR `[Paziente]`; prosa clinica autonoma; non inventare.
""".strip()
