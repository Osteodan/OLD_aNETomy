import re

class RedFlagDetector:
    """
    Sistema di rilevazione automatica delle red flag cliniche (validazione deterministica).
    Dopo lo **Step 1 Medical Scribe**, `integrate_semantic_red_flags` arricchisce con voci
    già disambiguate dal modello (`red_flags_analysis`); solo keyword riconosciute nelle liste
    entrano nel merge. `valuta_gravita_red_flags` può mantenere gravità **alta** su singolo segnale
    se il layer semantico marca `gravita_clinica` critica (coppia in `force_alta_pairs`).

    Le categorie (es. neurologico, oncologico) sono definite per ambito clinico:
    - neurologico: vescica/intestino e simili sono inclusi perché in ambito MSK/riabilitativo
      i disturbi sfinterici (vescicali, intestinali) sono red flag per sospetto di coinvolgimento
      neurologico (es. sindrome cauda equina, compressione midollare). Non indica che il paziente
      ha una diagnosi neurologica, ma che il termine rilevato richiede attenzione clinica.
    """

    def __init__(self):
        self.negazioni = {
            "non", "nessun", "nessuna", "assenza", "nega", "negato", "negata", "senza"
        }
        # Marcatori di anamnesi remota/non attuale: non devono alzare alert automatici da soli.
        self.marcatori_storici = {
            "da bambino", "anni fa", "20-30 anni fa", "40-50 anni fa",
            "episodio isolato", "in passato", "pregresso", "storico",
            "adolescenza", "minorenne", "a 17 anni", "a 60 anni",
            "circa 60", "incidente in moto", "automobilistico",
            "commozione cerebrale", "anamnesi patologica", "antecedent",
        }
        self.marcatori_terapista = (
            "ti spiego", "ti mando", "devi ", "proviamo", "obiettivo:",
            "in seduta le", "manovra", "palpazione", "differenziale",
            "escludiamo", "ipotizz", "clinicamente parlando", "noi dobbiamo",
            "vedrai che", "terapista", "osteopat", "fisioterap",
        )
        # Keyword che in spiegazione clinica generano falsi positivi
        self.keywords_solo_paziente_attuale = frozenset({
            "rossore", "ulcere", "pus", "virale", "vescica", "intestino",
        })
        # Cue clinici che rendono il termine plausibilmente attuale/rilevante.
        self.cue_attuali = {
            "riferisce", "lamenta", "presenta", "ha", "ho", "dolore", "febbre",
            "peggiora", "peggiorato", "acuto", "improvviso", "nuovo", "persistente",
            "incontinenza", "debolezza", "formicolio", "brividi", "gonfiore", "calore"
        }
        # Termini troppo generici/rumorosi in ASR: servono cue clinici nel contesto vicino.
        self.keywords_deboli = {"vescica", "intestino", "virale", "pus", "calore"}
        # Perdita/calo di peso: non è red flag «da screening oncologico» se nel contesto è gestito / non allarmistico.
        self.attenuanti_calo_ponderale = (
            "sotto controllo", "controllato", "controllata", "controllo da", "controllo presso",
            "specialist", "specialistic", "ambulatorio", "dal medico", "dalla medic",
            "dieta", "dietolog", "nutrizion", "endocrin",
            "follow-up", "follow up", "in follow",
            "monitorato", "monitorata", "monitoraggio", "stabile", "stabili",
            "seguito da", "seguita da", "seguito presso", "in cura presso", "in cura da",
            "programmato", "programmata", "voluto", "voluta",
            "non significativo", "non significativa", "non importante", "non allarm",
            "modesto", "modesta", "lieve", "graduale", "lenta", "lento",
            "referenziat", "prescritto", "prescritta", "consigliato dal",
            "in carico", "carico del", "equipe", "visita di controllo",
        )
        self._oncologico_peso_keywords = frozenset({"perdita di peso", "calo ponderale"})
        # «freddo» in contesto MSK (piegarsi/rigidità/miglioramento) ≠ red flag vascolare
        self.attenuanti_freddo_msk = (
            "mi piego", "mi pieg", "piegato", "piegandomi", "piegarsi",
            "quando mi pieg", "rigidit", "elasticit", "muscolo", "sto meglio",
            "riesco", "un po' freddo però", "un po freddo però", "un po freddo pero",
            "lombare", "schiena", "piegavo",
        )
        self.red_flags_keywords = {
            'neurologico': [  # Red flag per sospetto coinvolgimento neurologico (es. cauda equina)
                'intorpidimento', 'formicolio', 'debolezza', 'perdita di forza',
                'incontinenza', 'perdita controllo', 'vescica', 'intestino',
                'instabilità', 'cadute', 'camminare instabile', 'parestesie',
                'ipotrofia', 'riflessi assenti', 'deficit sensitivo'
            ],
            'oncologico': [
                'dolore notturno', 'sveglia di notte', 'perdita di peso', 
                'tumore', 'cancro', 'massa', 'nodulo', 'linfonodo',
                'stanchezza estrema', 'sudorazione notturna', 'anoressia',
                'astenia', 'calo ponderale'
            ],
            'traumatico': [
                'trauma acuto', 'incidente recente', 'caduta recente', 'frattura acuta',
                'non sopporta il carico', 'deformità', 'lussazione',
                'trauma maggiore', 'incidente stradale recente', 'caduta dall alto'
            ],
            'infettivo': [
                'febbre', 'brividi', 'infezione', 'pus', 'rossore',
                'calore', 'tumefazione', 'antibiotici', 'sepsi',
                'piressia', 'leucocitosi', 'batterica', 'virale'
            ],
            'vascolare': [
                'pallore', 'freddo', 'polso assente', 'gonfiore improvviso',
                'dolore a riposo', 'ulcere', 'colorazione bluastra',
                'ischemia', 'trombosi', 'embolia', 'claudicatio'
            ],
            'sistemico': [
                'malessere generale', 'artralgie diffuse', 'mialgie diffuse',
                'rash cutaneo', 'rigidità mattuntina', 'febbre ricorrente'
            ]
        }
    
    def check_red_flags_automatico(self, testo_colloquio):
        """Controllo automatico delle red flag nel testo del colloquio"""
        red_flags_trovati = []
        testo_lower = testo_colloquio.lower()
        
        for categoria, keywords in self.red_flags_keywords.items():
            for keyword in keywords:
                if self._match_keyword_attuale(testo_lower, keyword, categoria):
                    kw_out = self._canonical_oncologico_peso_keyword(categoria, keyword)
                    red_flags_trovati.append({
                        'categoria': categoria,
                        'keyword': kw_out,
                        'trovato': True
                    })
        
        # Dedup semplice (stessa categoria + keyword canonica per peso)
        visti = set()
        unici = []
        for rf in red_flags_trovati:
            cat = rf.get('categoria', '')
            kw = rf.get('keyword', '')
            key = (cat, self._canonical_oncologico_peso_keyword(cat, kw))
            if key in visti:
                continue
            visti.add(key)
            row = dict(rf)
            row["keyword"] = key[1]
            unici.append(row)
        return unici
    
    def valuta_gravita_red_flags(self, red_flags_trovati, force_alta_pairs=None):
        """
        Valuta la gravità delle red flag trovate.

        force_alta_pairs: insieme di (categoria_lower, keyword_lower) per cui NON applicare
        il declassamento da «alta» a «media» quando c'è un solo segnale in categoria (es. Step 1 semantico: critica).
        """
        if not red_flags_trovati:
            return []

        force_alta_pairs = force_alta_pairs or set()

        red_flags_con_gravita = []
        conteggio_per_categoria = {}
        for rf in red_flags_trovati:
            cat = rf.get('categoria', 'altro')
            conteggio_per_categoria[cat] = conteggio_per_categoria.get(cat, 0) + 1

        for rf in red_flags_trovati:
            categoria = rf['categoria']

            # Assegna gravità in base alla categoria
            gravita_map = {
                'neurologico': 'alta',
                'oncologico': 'alta',
                'vascolare': 'alta',
                'infettivo': 'media',
                'traumatico': 'media',
                'sistemico': 'media'
            }

            gravita_base = gravita_map.get(categoria, 'media')
            kw_low = str(rf.get('keyword', '')).strip().lower()
            cat_low = str(categoria or '').strip().lower()
            pair_fa = (cat_low, kw_low) in force_alta_pairs
            # Riduce allarmi "alta" su keyword isolate; salvo force_alta (semantico Step 1) o >=2 segnali stessa categoria
            if gravita_base == 'alta' and conteggio_per_categoria.get(categoria, 0) < 2 and not pair_fa:
                gravita = 'media'
                azione = 'Valutazione clinica prioritaria'
            else:
                gravita = gravita_base
                azione = 'Valutazione medica urgente' if gravita == 'alta' else 'Valutazione medica'
            
            keyword = str(rf.get('keyword', '')).lower()
            tipo_segnale = 'segnale_da_verificare' if keyword in self.keywords_deboli else 'alert_clinico'
            desc = f"Trovato termine: '{rf['keyword']}' - Categoria: {categoria}"
            ns = rf.get("note_semantiche")
            if isinstance(ns, str) and ns.strip():
                desc = f"{desc}. {ns.strip()}"[:900]
            red_flags_con_gravita.append({
                **rf,
                'gravita': gravita,
                'descrizione': desc,
                'azione_raccomandata': azione,
                'tipo_segnale': tipo_segnale
            })
        
        return red_flags_con_gravita

    def _keyword_negata(self, testo_lower: str, keyword: str) -> bool:
        """
        Evita falsi positivi quando il colloquio nega esplicitamente il sintomo.
        Esempio: 'non riferisce febbre' non deve generare red flag infettiva.
        """
        idx = testo_lower.find(keyword.lower())
        if idx < 0:
            return False
        start = max(0, idx - 40)
        window = testo_lower[start:idx]
        return any(n in window.split()[-4:] for n in self.negazioni)
    
    def _calo_ponderale_attenuato_da_contesto(self, window_lower: str) -> bool:
        """True se il calo/perdita di peso è descritto come gestito, lieve o in carico specialistica."""
        return any(marker in window_lower for marker in self.attenuanti_calo_ponderale)

    @staticmethod
    def _is_apr_context(window: str) -> bool:
        return bool(
            re.search(
                r"(?i)\b("
                r"anamnesi\s+patolog|antecedent|storia\s+clinica|in\s+adolescenz|"
                r"età\s+minorenne|a\s+17\s+anni|pregress[oa]|commozione\s+cerebr|"
                r"frattura/spaccatura|distacco\s+epifis|intervento/protesi|"
                r"lesione\s+polso|scafoide|incidente\s+(?:in\s+moto|automobil)|"
                r"trauma\s+cranio|coxartros"
                r")\b",
                str(window or ""),
            )
        )

    @staticmethod
    def _canonical_oncologico_peso_keyword(categoria: str, keyword: str) -> str:
        """Unifica sinonimi per dedup (stesso segnale clinico)."""
        if (categoria or "").strip().lower() != "oncologico":
            return str(keyword or "").strip()
        kl = str(keyword or "").strip().lower()
        if kl in ("calo ponderale", "perdita di peso", "dimagrimento"):
            return "perdita di peso / calo ponderale"
        return str(keyword or "").strip()

    def _match_keyword_attuale(self, testo_lower: str, keyword: str, categoria: str = "") -> bool:
        """
        True solo se la keyword appare in contesto plausibilmente attuale/rilevante:
        - non negata
        - non solo storica
        - per keyword deboli: presenza di cue clinici nel contesto vicino
        - per calo/perdita peso: escluso se nel contesto è chiaramente gestito o non allarmistico
        """
        kw = (keyword or "").strip().lower()
        if not kw:
            return False
        
        # Match robusto con boundary per singola parola
        if " " in kw:
            matches = list(re.finditer(re.escape(kw), testo_lower))
        else:
            matches = list(re.finditer(rf"\b{re.escape(kw)}\b", testo_lower))
        
        for m in matches:
            s, e = m.start(), m.end()
            cat_l = (categoria or "").strip().lower()
            radius = (
                180
                if cat_l == "oncologico" and kw in self._oncologico_peso_keywords
                else 80
            )
            left = max(0, s - radius)
            right = min(len(testo_lower), e + radius)
            window = testo_lower[left:right]
            before = testo_lower[max(0, s - 40):s]
            
            # Negazione locale
            if any(n in before.split()[-4:] for n in self.negazioni):
                continue
            # Contesto storico remoto / APR
            if any(marker in window for marker in self.marcatori_storici):
                continue
            if self._is_apr_context(window):
                continue
            # Spiegazione terapista / differenziale (rossore, ulcere, …)
            if any(m in window for m in self.marcatori_terapista):
                continue
            if kw in self.keywords_solo_paziente_attuale:
                if not any(c in window for c in self.cue_attuali):
                    continue
                if any(m in window for m in self.marcatori_terapista):
                    continue
            # Keyword debole: richiede cue clinici vicino
            if kw in self.keywords_deboli and not any(c in window for c in self.cue_attuali):
                continue
            if cat_l == "oncologico" and kw in self._oncologico_peso_keywords:
                if self._calo_ponderale_attenuato_da_contesto(window):
                    continue
            if kw == "freddo" and any(m in window for m in self.attenuanti_freddo_msk):
                continue
            return True
        
        return False

    def _canonical_keyword_for_category(self, categoria: str, phrase: str):
        """
        Mappa testo LLM (keyword_canonica o frase) a una keyword delle liste note.
        Ritorna (categoria_eff, keyword_canonica) o (None, None).
        """
        cat_in = (categoria or "").strip().lower()
        p = (phrase or "").strip().lower()
        if not p:
            return None, None
        if cat_in in self.red_flags_keywords:
            for kw in self.red_flags_keywords[cat_in]:
                kl = kw.lower()
                if p == kl or p in kl or kl in p:
                    return cat_in, kw
        for cat, kws in self.red_flags_keywords.items():
            for kw in kws:
                kl = kw.lower()
                if p == kl or (len(p) >= 4 and (p in kl or kl in p)):
                    return cat, kw
        return None, None

    def integrate_semantic_red_flags(self, rf_analysis):
        """
        Elabora `red_flags_analysis` dallo Step 1 (Medical Scribe).
        Ritorna (lista_extra per merge, set force_alta_pairs {(cat_low, kw_low), ...}).
        """
        extra = []
        force_alta = set()
        if not isinstance(rf_analysis, list):
            return extra, force_alta
        for item in rf_analysis:
            if not isinstance(item, dict):
                continue
            temporale = (item.get("temporale") or item.get("temporalita") or "incerta")
            temporale = str(temporale).strip().lower()
            if any(
                x in temporale
                for x in ("remot", "pregress", "storic", "passat", "anni fa", "da bambin", "isolato in passato")
            ):
                continue
            cat_llm = item.get("categoria") or item.get("tipo") or ""
            phrase = (
                item.get("keyword_canonica")
                or item.get("keyword")
                or item.get("termine")
                or ""
            )
            cat, kw = self._canonical_keyword_for_category(cat_llm, phrase)
            if not kw:
                continue
            g = (item.get("gravita_clinica") or item.get("gravita_llm") or "").strip().lower()
            motivo = (item.get("motivo_breve") or item.get("motivazione") or "").strip()
            ev = (item.get("citazione_evidenza") or item.get("evidence") or "").strip()
            p_low = phrase.strip().lower()
            peso_semantico = (
                kw in self._oncologico_peso_keywords
                or ("calo" in p_low and "ponder" in p_low)
                or ("perdita" in p_low and "peso" in p_low)
            )
            if str(cat or "").strip().lower() == "oncologico" and peso_semantico:
                ev_m = f"{motivo} {ev} {phrase}".lower()
                if any(mk in ev_m for mk in self.attenuanti_calo_ponderale):
                    continue
            kw_canon = self._canonical_oncologico_peso_keyword(str(cat or ""), kw)
            desc_parts = ["Pre-triage semantico (Step 1 Medical Scribe)"]
            if motivo:
                desc_parts.append(motivo[:400])
            if ev:
                desc_parts.append(f"Evidenza: «{ev[:280]}»")
            extra.append(
                {
                    "categoria": cat,
                    "keyword": kw_canon,
                    "trovato": True,
                    "provenienza": "semantic_step1",
                    "note_semantiche": " | ".join(desc_parts)[:700],
                }
            )
            if g in ("critica", "critico", "alta", "grave", "urgente", "severa", "severo"):
                force_alta.add((str(cat).lower(), kw_canon.lower()))
        return extra, force_alta

    @staticmethod
    def merge_geometric_and_semantic(geometric_list, semantic_extras):
        """Deduplica per (categoria, keyword lower). Preferisce voci già presenti dal match geometrico."""
        seen = set()
        out = []

        def _row_norm(rf: dict) -> dict:
            row = dict(rf)
            cat = str(row.get("categoria", "")).strip()
            kw = str(row.get("keyword", "")).strip()
            row["keyword"] = RedFlagDetector._canonical_oncologico_peso_keyword(cat, kw)
            return row

        for rf in geometric_list or []:
            if not isinstance(rf, dict):
                continue
            row = _row_norm(rf)
            k = (
                str(row.get("categoria", "")).lower(),
                str(row.get("keyword", "")).strip().lower(),
            )
            if k in seen or not k[1]:
                continue
            seen.add(k)
            out.append(row)
        for rf in semantic_extras or []:
            if not isinstance(rf, dict):
                continue
            row = _row_norm(rf)
            k = (
                str(row.get("categoria", "")).lower(),
                str(row.get("keyword", "")).strip().lower(),
            )
            if k in seen or not k[1]:
                continue
            seen.add(k)
            out.append(row)
        return out

    def mostra_alert_red_flags(self, red_flags_con_gravita):
        """Mostra alert per le red flag trovate"""
        if red_flags_con_gravita:
            import streamlit as st
            
            st.error(f"🚨 **RED FLAG RILEVATI AUTOMATICAMENTE: {len(red_flags_con_gravita)}**")
            for rf in red_flags_con_gravita[:3]:  # Mostra prime 3
                gravita_icon = {
                    'alta': '🔴',
                    'media': '🟡', 
                    'bassa': '🟢'
                }.get(rf['gravita'], '⚪')
                
                st.warning(f"{gravita_icon} **{rf['categoria'].upper()}**: {rf['keyword']} - Gravità: {rf['gravita']}")