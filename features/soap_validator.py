"""
Validatore SOAP Evolutiva
Garantisce che la SOAP evolutiva rispetti le norme necessarie:
1. Preservazione storia anamnestica
2. Evidenza motivo di consultazione primario
3. Rimozione problemi risolti dalla SOAP evolutiva
"""

import copy
import json
import re
from typing import Dict, List, Optional, Any
from datetime import datetime


STATI_EVOLUTIVI_PROBLEMA = frozenset({
    "non_valutabile",
    "risolto",
    "in_risoluzione",
    "stabile",
    "peggiorato",
    "in_peggioramento",
    "iniziale",
    "evoluto_stesso_filone",
})
FONTI_CODIFICA_ICD = frozenset({
    "sintomi_anamnesi",
    "funzionamento_o_a",
    "icf_paziente",
    "icf_terapista",
})


def assicura_classificazione_icd_voci(codici: Any) -> Any:
    """
    Ogni voce in classificazione_icd deve avere fonte_codifica coerente:
    ICD → sintomi_anamnesi; ICF paziente (S) → icf_paziente; ICF terapista (O) → icf_terapista;
    legacy funzionamento_o_a accettato.

    Le voci deprecate per etichette «mappa rete» non sono più usate: vengono omesse (vedi
    ``core.codici_classificazione_filtro``).
    """
    if not isinstance(codici, list):
        return codici
    from core.codici_classificazione_filtro import drop_legacy_mappa_rete_rows

    codici = drop_legacy_mappa_rete_rows(codici)
    for c in codici:
        if not isinstance(c, dict):
            continue
        su = c.get("sezione_ui")
        if not su or not str(su).strip():
            c["sezione_ui"] = "codici_soap"
        f = c.get("fonte_codifica")
        if f in FONTI_CODIFICA_ICD:
            continue
        # Non usare descrizione_codice/categoria WHO: contengono spesso «ICF» nel titolo
        # ufficiale e spingevano erroneamente tutto in funzionamento_o_a (blocco O in UI).
        parts = [c.get("motivazione"), c.get("condizione")]
        blob = " ".join(str(x) for x in parts if x).upper()
        blob_esame = blob
        if any(
            x in blob_esame
            for x in (
                "PALPAZ",
                "PALPATION",
                "ALL'ESAME",
                "LETTINO",
                "ROM ",
                "TEST ",
                "TERAPISTA",
                "SI RILEVA",
                "OBIETTIV",
            )
        ):
            c["fonte_codifica"] = "icf_terapista"
        elif "ICF" in blob or "FUNZION" in blob or "LIMITAZION" in blob or "ATTIVIT" in blob:
            c["fonte_codifica"] = "icf_paziente"
        else:
            c["fonte_codifica"] = "sintomi_anamnesi"
    return codici


class SOAPValidator:
    """Validatore e correttore per SOAP evolutiva"""
    
    def __init__(self, db_manager):
        self.db = db_manager

    @staticmethod
    def _append_quality_warning(soap: Dict, msg: str) -> None:
        """
        Accumula avvisi non bloccanti sulla qualità/struttura della cartella.
        La dashboard li mostra in un pannello dedicato.
        """
        if not isinstance(soap, dict) or not msg:
            return
        key = "quality_warnings"
        cur = soap.get(key)
        if not isinstance(cur, list):
            soap[key] = []
            cur = soap[key]
        if msg not in cur:
            cur.append(msg)
    
    def _assicura_assessment_e_problemi_clinici(self, soap: Dict) -> Dict:
        """Garantisce assessment dict e problemi_clinici sempre lista (mai None: il parser JSON lascia null)."""
        if not isinstance(soap, dict):
            return soap
        ass = soap.get('assessment')
        if not isinstance(ass, dict):
            soap['assessment'] = {}
            ass = soap['assessment']
        pc = ass.get('problemi_clinici')
        if pc is None:
            ass['problemi_clinici'] = []
        elif isinstance(pc, dict):
            ass['problemi_clinici'] = [pc]
        elif not isinstance(pc, list):
            ass['problemi_clinici'] = []
        else:
            # Lista con elementi non-dict: filtra
            ass['problemi_clinici'] = [p for p in pc if isinstance(p, dict)]
        for p in ass.get("problemi_clinici", []):
            if not isinstance(p, dict):
                continue
            se = p.get("stato_evolutivo")
            if se not in STATI_EVOLUTIVI_PROBLEMA:
                p["stato_evolutivo"] = "non_valutabile"
        return soap
    
    def _compila_problemi_da_ipotesi_se_vuoto(self, soap: Dict) -> Dict:
        """Se il modello non ha riempito problemi_clinici ma ha ipotesi, sintetizza voci per coerenza Assessment–Codici."""
        ass = soap.get('assessment')
        if not isinstance(ass, dict):
            return soap
        pc = ass.get('problemi_clinici')
        if not isinstance(pc, list) or len(pc) > 0:
            return soap
        ipotesi = ass.get('ipotesi_diagnostiche')
        if not isinstance(ipotesi, list) or not ipotesi:
            # Fallback: S ha sintomi ma A/ipotesi vuoti (SOAP incompleta / codici assenti)
            try:
                from core.step1_soap_sync import _seed_problemi_da_step1_se_vuoto

                _seed_problemi_da_step1_se_vuoto(ass, {}, soap=soap)
                if ass.get("problemi_clinici"):
                    soap["assessment"] = ass
                    return soap
            except Exception:
                pass
            return soap
        evidence = ""
        try:
            from core.assessment_problemi_evidence import (
                gate_promote_ipotesi_to_problema,
            )

            evidence = " ".join(
                [
                    str(
                        (soap.get("subjective") or {}).get("descrizione_sintomi") or ""
                    ),
                    str(soap.get("_trascrizione_riferimento") or ""),
                ]
            )
        except Exception:
            gate_promote_ipotesi_to_problema = None  # type: ignore
        nuovi = []
        for i, hypo in enumerate(ipotesi, 1):
            if isinstance(hypo, str) and hypo.strip():
                desc = hypo.strip()
                if gate_promote_ipotesi_to_problema is not None:
                    ok, desc = gate_promote_ipotesi_to_problema(
                        desc, evidence=evidence
                    )
                    if not ok:
                        continue
                nuovi.append({
                    'problema_n': i,
                    'descrizione': desc,
                    'tipo': 'attuale',
                    'stato_evolutivo': 'non_valutabile',
                    'nota': 'Ricostruito da ipotesi diagnostiche (lista problemi assente o vuota nel modello)',
                })
        if nuovi:
            ass['problemi_clinici'] = nuovi
            soap['assessment'] = ass
        return soap

    def _scrub_assessment_problemi_evidence(self, soap: Dict) -> Dict:
        """Assessment-only: drop invented CTS / resolve nested (lato?). No S rewrite."""
        try:
            from core.assessment_problemi_evidence import (
                scrub_assessment_problemi_evidence,
            )

            scrub_assessment_problemi_evidence(soap)
        except Exception:
            pass
        return soap
    
    def _dedup_problema_n(self, soap: Dict) -> Dict:
        """Evita due voci con lo stesso problema_n: la seconda (e successive) ottiene un numero incrementale."""
        ass = soap.get('assessment')
        if not isinstance(ass, dict):
            return soap
        pc = ass.get('problemi_clinici')
        if not isinstance(pc, list) or len(pc) < 2:
            return soap
        seen = set()
        max_n = 0
        had_dup = False
        for p in pc:
            if not isinstance(p, dict):
                continue
            n = p.get('problema_n')
            if n is None:
                continue
            try:
                n_int = int(n)
            except (TypeError, ValueError):
                continue
            p['problema_n'] = n_int
            if n_int in seen:
                had_dup = True
                max_n = max(max_n, max(seen) if seen else 0)
                max_n += 1
                p['problema_n'] = max_n
                seen.add(max_n)
            else:
                seen.add(n_int)
                max_n = max(max_n, n_int)
        if had_dup:
            self._append_quality_warning(
                soap,
                "Sono stati trovati **problema_n duplicati**: la numerazione è stata corretta automaticamente (verifica che i filoni clinici siano quelli attesi).",
            )
        return soap
    
    def ripara_struttura_assessment_minima(self, soap: Dict) -> Dict:
        """
        Solo normalizzazione lista problemi, sintesi da ipotesi se vuota, dedup problema_n.
        Sicuro su analisi già salvate (non dipende dall'ordine delle analisi nel DB).
        """
        if not isinstance(soap, dict):
            return soap
        soap = copy.deepcopy(soap)
        soap = self._assicura_assessment_e_problemi_clinici(soap)
        soap = self._compila_problemi_da_ipotesi_se_vuoto(soap)
        soap = self._scrub_assessment_problemi_evidence(soap)
        soap = self._dedup_problema_n(soap)
        soap = self._assicura_plan_struttura_minima(soap)
        try:
            from core.soap_subjective_lint import strip_therapist_voice_from_subjective_dict
            soap = strip_therapist_voice_from_subjective_dict(soap)
        except Exception:
            pass
        return soap

    def _assicura_plan_struttura_minima(self, soap: Dict) -> Dict:
        """Garantisce plan dict e array suggerimenti_terapeutici (solo normalizzazione, senza logica clinica)."""
        if not isinstance(soap, dict):
            return soap
        plan = soap.get("plan")
        if not isinstance(plan, dict):
            soap["plan"] = {}
            plan = soap["plan"]
        sug = plan.get("suggerimenti_terapeutici")
        if sug is None:
            plan["suggerimenti_terapeutici"] = []
        elif isinstance(sug, str) and sug.strip():
            plan["suggerimenti_terapeutici"] = [sug.strip()]
        elif not isinstance(sug, list):
            plan["suggerimenti_terapeutici"] = []
        try:
            from core.plan_trattamento import normalizza_plan_trattamento as normalizza_plan_esami

            normalizza_plan_esami(plan)
        except Exception:
            pass
        return soap
    
    def valida_e_corregge_soap_evolutiva(
        self, 
        soap_generata: Dict, 
        paziente_id: str, 
        storia_precedente: Optional[Dict] = None
    ) -> Dict:
        """
        Valida e corregge la SOAP evolutiva per garantire conformità alle regole.
        
        Garantisce:
        1. Anamnesi cumulativa obbligatoria (condizioni pregressi non rimosse a meno che risolte)
        2. Iter di indagine continuo (condizioni motivo consultazione sempre tracciate)
        3. Rimozione automatica codici risolti
        4. Calcolo percentuale miglioramento PHS
        
        Args:
            soap_generata: SOAP generata dall'AI
            paziente_id: ID del paziente
            storia_precedente: Storia clinica precedente (opzionale)
            
        Returns:
            SOAP corretta e validata
        """
        if not isinstance(soap_generata, dict):
            return soap_generata
        
        # 0. Normalizza assessment e problemi_clinici (None dal JSON rompe il validatore e fa fallback su SOAP grezza)
        soap_generata = self._assicura_assessment_e_problemi_clinici(soap_generata)
        soap_generata = self._assicura_plan_struttura_minima(soap_generata)
        soap_generata = self._compila_problemi_da_ipotesi_se_vuoto(soap_generata)
        soap_generata = self._scrub_assessment_problemi_evidence(soap_generata)
        
        # 1. Verifica e aggiungi storia anamnestica cumulativa obbligatoria
        soap_generata = self._verifica_storia_anamnestica_cumulativa(soap_generata, paziente_id, storia_precedente)
        
        # 2. Verifica e aggiungi motivo di consultazione primario (iter continuo)
        soap_generata = self._verifica_motivo_consultazione_primario(soap_generata, paziente_id)
        
        # 3. Traccia condizioni motivo consultazione anche se non discusse (come "in valutazione" o "stabile")
        soap_generata = self._traccia_condizioni_motivo_consultazione(soap_generata, paziente_id)
        
        # 4. Rimuovi problemi risolti dalla SOAP evolutiva (rimozione automatica codici)
        soap_generata = self._rimuovi_problemi_risolti(soap_generata, storia_precedente)
        
        # 5. Calcola e aggiungi percentuale miglioramento PHS
        soap_generata = self._calcola_percentuale_miglioramento_vah(soap_generata, paziente_id)
        
        # 6. Verifica criteri rigorosi per cambiamenti (≥2 punti VAS)
        soap_generata = self._verifica_criteri_cambiamento_rigorosi(soap_generata, paziente_id)
        
        # 7. Evita frasi "risolto" per sintomi non specificati (da verificare con terapista)
        soap_generata = self._sanitizza_risolto_non_specificato(soap_generata)
        
        # 7b. "Nuova anamnesi" per rene/calcoli già in storia; prefisso trauma già noto in descrizione_sintomi
        soap_generata = self._correggi_nuova_anamnesi_duplicata(soap_generata, paziente_id)
        soap_generata = self._prefissa_contesto_trauma_gia_noto(soap_generata, paziente_id)
        # 7c. Rimuove frasi in voce terapista/clinico da descrizione_sintomi (restano in O/A se il modello le ha messe in S)
        soap_generata = self._depura_voce_terapista_subjective(soap_generata)
        
        # 8. Riduce sovrapposizioni tra anamnesi iniziale e motivi attuali
        soap_generata = self._riduci_sovrapposizioni_anamnesi_vs_attuale(soap_generata)
        
        # 8b. Unifica definizioni di sintomi/problemi attuali quasi identiche (riduce sovrapposizioni percepite)
        soap_generata = self._merge_problemi_attuali_simili(soap_generata)
        
        # 9. Evidenzia i nuovi motivi di consultazione emersi nel colloquio corrente
        soap_generata = self._evidenzia_nuovi_motivi_consultazione(soap_generata, paziente_id)
        
        # 9b. Rimuove ipotesi e motivi nuovi che duplicano problemi o altre voci nella stessa SOAP
        soap_generata = self._riduci_ipotesi_e_nuovi_motivi_ridondanti(soap_generata)
        
        # 10. Deduplica problema_n duplicati (es. due voci P8) senza alterare l'ordine delle voci
        soap_generata = self._dedup_problema_n(soap_generata)

        # 10c. Allinea categorizzazione_sintomi all'evoluzione dei problemi_clinici (non secondo S)
        try:
            from core.soap_evolution_assessment import harmonize_assessment_evolution

            soap_generata = harmonize_assessment_evolution(soap_generata)
        except Exception:
            pass
        
        return soap_generata
    
    def _verifica_storia_anamnestica_cumulativa(
        self, 
        soap: Dict, 
        paziente_id: str, 
        storia_precedente: Optional[Dict] = None
    ) -> Dict:
        """
        Integra solo voci anamnestiche **mancanti** (bullet sintetici), senza incollare
        intere `storia_clinica` delle sedute precedenti — evita duplicati e testo instabile.
        Condizioni pregresse rilevanti non devono sparire se già nel referto AI.
        """
        # Inizializza sezioni se mancanti
        if 'subjective' not in soap:
            soap['subjective'] = {}
        
        storia_clinica = soap['subjective'].get('storia_clinica', '')
        
        condizioni_pregressi = self._estrai_condizioni_pregressi_complete(paziente_id)
        if not condizioni_pregressi:
            return soap

        try:
            from core.config import Config
            from core.anamnesi_master_core import carica_master_dict

            if (
                getattr(Config, "CORE_ANAMNESI_MASTER_ENABLED", True)
                and getattr(Config, "CORE_ANAMNESI_INJECT_STORIA_ENABLED", True)
                and self.db
            ):
                master = carica_master_dict(self.db, paziente_id)
                voci = master.get("voci") if isinstance(master.get("voci"), list) else []
                if len(voci) >= 1:
                    # Il blocco «Anamnesi remota» copre il longitudinale: evita un secondo elenco
                    # «integrazione automatica» che duplica gli stessi fatti in storia_clinica.
                    return soap
        except Exception:
            pass

        condizioni_mancanti = []
        for condizione in condizioni_pregressi:
            if not self._condizione_presente_in_storia(storia_clinica, condizione):
                condizioni_mancanti.append(condizione)
        
        if not condizioni_mancanti:
            return soap
        
        storia_aggiuntiva = "\n\nAnamnesi pregressa (integrazione automatica — non rimuovere):\n"
        for condizione in condizioni_mancanti:
            storia_aggiuntiva += f"- {condizione.get('descrizione', 'N/D')} ({condizione.get('tipo', 'pregresso')})\n"
        
        if storia_clinica:
            soap['subjective']['storia_clinica'] = f"{storia_clinica.rstrip()}{storia_aggiuntiva}"
        else:
            soap['subjective']['storia_clinica'] = storia_aggiuntiva.strip()
        
        return soap
    
    def _estrai_storia_anamnestica_completa(
        self, 
        paziente_id: str, 
        storia_precedente: Optional[Dict] = None
    ) -> str:
        """
        Non più usato per append automatico in `storia_clinica` (causava duplicati e
        blocchi «--- Colloquio … ---»). Mantenuto per compatibilità API: restituisce stringa vuota.
        """
        return ""
    
    @staticmethod
    def _e_profilo_riapertura_soap(soap: Optional[Dict]) -> bool:
        """True per nuova_valutazione / riattivazione (nuovo motivo con storia)."""
        if not isinstance(soap, dict):
            return False
        try:
            from core.s_riapertura_segregation import (
                e_profilo_riapertura,
                tipo_seduta_da_soap_o_step1,
            )

            return e_profilo_riapertura(tipo_seduta_da_soap_o_step1(soap))
        except Exception:
            for k in ("_profilo_percorso_operatore", "_tipo_seduta_percorso"):
                t = str(soap.get(k) or "").strip().lower()
                if t in ("nuova_valutazione", "riattivazione_da_manutenzione"):
                    return True
            return False

    def _verifica_motivo_consultazione_primario(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Verifica che il motivo di consultazione primario sia presente in Priorità 1.
        Se mancante, lo estrae dal primo colloquio e lo aggiunge.
        """
        # Inizializza sezioni se mancanti
        if 'assessment' not in soap:
            soap['assessment'] = {}
        
        if 'problemi_clinici' not in soap['assessment']:
            soap['assessment']['problemi_clinici'] = []
        
        problemi_clinici = soap['assessment']['problemi_clinici']
        riapertura = self._e_profilo_riapertura_soap(soap)
        
        # Verifica se ci sono problemi Priorità 1 (problema_n: 1, 2, 3)
        problemi_priorita_1 = [
            p for p in problemi_clinici 
            if p.get('problema_n', 0) <= 3 and p.get('tipo') == 'attuale'
        ]
        
        # Riapertura / nuovo motivo: non reiniettare problemi N-1 come "attuale" Priorità 1.
        # Follow-up stesso motivo: continuità Assessment invariata.
        if not problemi_priorita_1 and not riapertura:
            motivo_primario = self._estrai_motivo_consultazione_primario(paziente_id)
            
            if motivo_primario:
                # Aggiungi i problemi del motivo primario in Priorità 1
                for idx, problema in enumerate(motivo_primario, 1):
                    problema_aggiunto = {
                        'problema_n': idx,
                        'descrizione': problema.get('descrizione', ''),
                        'tipo': 'attuale',
                        'nota': 'Condizione motivo di consultazione originale - aggiunta automaticamente per continuità iter'
                    }
                    # Inserisci all'inizio (Priorità 1)
                    problemi_clinici.insert(idx - 1, problema_aggiunto)
                
                # Rinumera i problemi successivi
                for i in range(len(motivo_primario), len(problemi_clinici)):
                    if problemi_clinici[i].get('problema_n', 0) > 0:
                        problemi_clinici[i]['problema_n'] = problemi_clinici[i].get('problema_n', 0) + len(motivo_primario)
        
        # S-EVOL-03: mai reiniettare template «Riguardo alle condizioni… iter di indagine» in S.
        # Continuità filone primario → Assessment (_traccia_condizioni…), non descrizione_sintomi.
        if 'subjective' not in soap:
            soap['subjective'] = {}
        
        return soap
    
    def _estrai_motivo_consultazione_primario(self, paziente_id: str) -> List[Dict]:
        """
        Estrae il motivo di consultazione primario dal primo colloquio.
        """
        try:
            from models.analisi import AnalisiModel
            from models.colloqui import ColloquioModel
            
            analisi_model = AnalisiModel(self.db)
            colloquio_model = ColloquioModel(self.db)
            
            # Recupera tutti i colloqui
            colloqui = colloquio_model.get_colloqui_paziente(paziente_id)
            
            if not colloqui:
                return []
            
            # Prendi il primo colloquio (il più vecchio)
            primo_colloquio = colloqui[-1]
            
            # Recupera l'analisi del primo colloquio
            analisi_list = analisi_model.get_analisi_paziente(paziente_id)
            
            if not analisi_list:
                return []
            
            # Trova l'analisi corrispondente al primo colloquio
            analisi_primo = None
            for analisi in analisi_list:
                if analisi.get('colloquio_id') == primo_colloquio.get('id'):
                    analisi_primo = analisi
                    break
            
            if not analisi_primo or not analisi_primo.get('analisi_soap'):
                return []
            
            soap = analisi_primo['analisi_soap']
            
            # Estrai problemi Priorità 1 (problema_n: 1, 2, 3) tipo "attuale"
            problemi = soap.get('assessment', {}).get('problemi_clinici', [])
            motivo_primario = [
                p for p in problemi 
                if p.get('problema_n', 0) <= 3 and p.get('tipo') == 'attuale'
            ]
            
            return motivo_primario
            
        except Exception as e:
            print(f"⚠️ Errore nell'estrazione motivo consultazione primario: {e}")
            return []
    
    def _motivo_presente_in_descrizione(self, descrizione: str, motivo_primario: List[Dict]) -> bool:
        """
        Verifica se il motivo di consultazione primario è presente nella descrizione sintomi.
        """
        if not descrizione or not motivo_primario:
            return False
        
        descrizione_lower = descrizione.lower()
        
        for problema in motivo_primario:
            descrizione_problema = problema.get('descrizione', '').lower()
            # Verifica se almeno una parola chiave del problema è presente
            parole_chiave = descrizione_problema.split()[:3]  # Prime 3 parole
            if any(parola in descrizione_lower for parola in parole_chiave if len(parola) > 4):
                return True
        
        return False
    
    def _rimuovi_problemi_risolti(self, soap: Dict, storia_precedente: Optional[Dict] = None) -> Dict:
        """
        Rimuove problemi risolti dalla SOAP evolutiva e li sposta in storia_clinica.
        """
        if not isinstance(soap, dict):
            return soap
        
        # Identifica problemi risolti
        problemi_risolti = self._identifica_problemi_risolti(soap, storia_precedente)
        
        if not problemi_risolti:
            return soap
        
        # 1. Rimuovi da classificazione_icd tipo "attuale"
        if 'classificazione_icd' in soap:
            codici_icd = soap['classificazione_icd']
            codici_da_rimuovere = []
            
            for codice in codici_icd:
                if codice.get('tipo') == 'attuale':
                    # Verifica se il codice è relativo a un problema risolto
                    problema_n = codice.get('problema_n')
                    if problema_n and any(
                        p.get('problema_n') == problema_n for p in problemi_risolti
                    ):
                        codici_da_rimuovere.append(codice)
            
            # Rimuovi codici risolti
            soap['classificazione_icd'] = [
                c for c in codici_icd if c not in codici_da_rimuovere
            ]
        
        # 2. Rimuovi da problemi_clinici tipo "attuale"
        if 'assessment' in soap and 'problemi_clinici' in soap['assessment']:
            problemi_clinici = soap['assessment']['problemi_clinici']
            problemi_da_rimuovere = []
            
            for problema in problemi_clinici:
                if problema.get('tipo') == 'attuale' and problema in problemi_risolti:
                    problemi_da_rimuovere.append(problema)
            
            # Rimuovi problemi risolti
            soap['assessment']['problemi_clinici'] = [
                p for p in problemi_clinici if p not in problemi_da_rimuovere
            ]
            
            # 3. Aggiungi a storia_clinica come "pregresso - risolto"
            if 'subjective' not in soap:
                soap['subjective'] = {}
            
            storia_clinica = soap['subjective'].get('storia_clinica', '')
            if problemi_da_rimuovere:
                storia_risolti = "\n\nCondizioni risolte:\n"
                for problema in problemi_da_rimuovere:
                    storia_risolti += f"- {problema.get('descrizione', 'N/D')} (risolto)\n"
                
                if storia_clinica:
                    soap['subjective']['storia_clinica'] = storia_clinica + storia_risolti
                else:
                    soap['subjective']['storia_clinica'] = storia_risolti.strip()
            
            # 4. Aggiorna categorizzazione_sintomi
            if 'assessment' not in soap:
                soap['assessment'] = {}
            
            categorizzazione = soap['assessment'].get('categorizzazione_sintomi', {})
            if not isinstance(categorizzazione, dict):
                categorizzazione = {}
            
            risolti = categorizzazione.get('risolti', [])
            if not isinstance(risolti, list):
                risolti = []
            
            # Aggiungi problemi risolti
            for problema in problemi_da_rimuovere:
                descrizione = problema.get('descrizione', '')
                if descrizione and descrizione not in risolti:
                    risolti.append(descrizione)
            
            categorizzazione['risolti'] = risolti
            soap['assessment']['categorizzazione_sintomi'] = categorizzazione
        
        return soap
    
    def _identifica_problemi_risolti(
        self, 
        soap: Dict, 
        storia_precedente: Optional[Dict] = None
    ) -> List[Dict]:
        """
        Identifica problemi risolti nella SOAP basandosi su:
        1. Parole chiave esplicite ("risolto", "guarito", "scomparso")
        2. VAS = 0 o molto basso (<2)
        3. Confronto con storia precedente
        """
        problemi_risolti = []
        
        if 'assessment' not in soap or 'problemi_clinici' not in soap['assessment']:
            return problemi_risolti
        
        problemi_clinici = soap['assessment']['problemi_clinici']
        parole_chiave_risolto = [
            'risolto', 'guarito', 'scomparso', 'passato', 
            'non più presente', 'non mi dà più fastidio',
            'completamente scomparso', 'non c\'è più'
        ]
        
        for problema in problemi_clinici:
            if problema.get('tipo') != 'attuale':
                continue
            
            descrizione = problema.get('descrizione', '').lower()
            
            # Verifica parole chiave
            if any(parola in descrizione for parola in parole_chiave_risolto):
                problemi_risolti.append(problema)
                continue
            
            # Verifica VAS (se presente nei codici ICD)
            problema_n = problema.get('problema_n')
            if problema_n and 'classificazione_icd' in soap:
                for codice in soap['classificazione_icd']:
                    if codice.get('problema_n') == problema_n:
                        vas = codice.get('vas')
                        if vas is not None and (vas == 0 or (isinstance(vas, (int, float)) and vas < 2)):
                            # Verifica anche che non ci siano indicazioni di persistenza
                            if not any(parola in descrizione for parola in ['persistente', 'ancora', 'sempre']):
                                problemi_risolti.append(problema)
                                break
        
        return problemi_risolti
    
    def _estrai_condizioni_pregressi_complete(self, paziente_id: str) -> List[Dict]:
        """
        Estrae tutte le condizioni pregressi identificate nei colloqui precedenti.
        Include condizioni permanenti/croniche che NON devono essere rimosse.
        """
        try:
            from models.analisi import AnalisiModel
            
            analisi_model = AnalisiModel(self.db)
            analisi_list = analisi_model.get_analisi_paziente(paziente_id)
            
            if len(analisi_list) <= 1:
                return []  # Primo colloquio
            
            condizioni_pregressi = []
            condizioni_viste = set()  # Per evitare duplicati
            
            # Prendi tutte le analisi precedenti (escludi la più recente)
            for analisi in analisi_list[1:]:
                if not analisi.get('analisi_soap'):
                    continue
                
                soap = analisi['analisi_soap']
                
                # Estrai problemi pregressi
                if 'assessment' in soap and 'problemi_clinici' in soap['assessment']:
                    problemi = soap['assessment']['problemi_clinici']
                    for problema in problemi:
                        # Include problemi pregressi e condizioni permanenti/croniche
                        if problema.get('tipo') == 'pregresso' or problema.get('problema_n', 0) > 3:
                            descrizione = problema.get('descrizione', '')
                            if descrizione:
                                # Evita duplicati
                                key = descrizione.lower().strip()
                                if key not in condizioni_viste:
                                    condizioni_viste.add(key)
                                    condizioni_pregressi.append({
                                        'descrizione': descrizione,
                                        'tipo': problema.get('tipo', 'pregresso'),
                                        'problema_n': problema.get('problema_n')
                                    })
                
                # Estrai anche da storia_clinica
                storia_analisi = soap.get('subjective', {}).get('storia_clinica', '')
                if storia_analisi:
                    # Cerca condizioni permanenti/croniche nella storia
                    condizioni_permanenti = [
                        'emiparesi', 'emiplegia', 'leucemia', 'paralisi', 
                        'disabilità permanente', 'condizione cronica'
                    ]
                    for condizione_permanente in condizioni_permanenti:
                        if condizione_permanente.lower() in storia_analisi.lower():
                            key = condizione_permanente.lower()
                            if key not in condizioni_viste:
                                condizioni_viste.add(key)
                                condizioni_pregressi.append({
                                    'descrizione': condizione_permanente,
                                    'tipo': 'pregresso',
                                    'permanente': True
                                })
            
            return condizioni_pregressi
            
        except Exception as e:
            print(f"⚠️ Errore nell'estrazione condizioni pregressi: {e}")
            return []
    
    def _condizione_presente_in_storia(self, storia_clinica: str, condizione: Dict) -> bool:
        """
        Verifica se una condizione pregressa è presente nella storia clinica.
        """
        if not storia_clinica or not condizione:
            return False
        
        descrizione = condizione.get('descrizione', '').lower()
        storia_lower = storia_clinica.lower()
        
        # Verifica presenza di parole chiave della condizione
        parole_chiave = descrizione.split()[:3]  # Prime 3 parole
        return any(parola in storia_lower for parola in parole_chiave if len(parola) > 4)
    
    def _traccia_condizioni_motivo_consultazione(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Traccia condizioni motivo di consultazione anche se non discusse nel colloquio corrente.
        Se non discusse, le marca come "in valutazione" o "stabile".
        """
        # Nuova valutazione / rientro: Assessment centrato sul motivo odierno;
        # non dumpare N-1 come "attuale / iter di indagine".
        if self._e_profilo_riapertura_soap(soap):
            return soap

        motivo_primario = self._estrai_motivo_consultazione_primario(paziente_id)
        
        if not motivo_primario:
            return soap  # Primo colloquio, nessun motivo primario
        
        # Inizializza sezioni
        if 'assessment' not in soap:
            soap['assessment'] = {}
        if 'problemi_clinici' not in soap['assessment']:
            soap['assessment']['problemi_clinici'] = []
        
        problemi_clinici = soap['assessment']['problemi_clinici']
        
        # Verifica se ogni condizione motivo consultazione è presente
        for motivo in motivo_primario:
            descrizione_motivo = motivo.get('descrizione', '').lower()
            
            # Verifica se è presente nei problemi clinici (match robusto, non solo uguaglianza esatta)
            presente = False
            for problema in problemi_clinici:
                if self._descrizioni_simili(problema.get('descrizione', ''), descrizione_motivo):
                    presente = True
                    break
            
            # Se non presente, aggiungi come "in valutazione" o "stabile"
            if not presente:
                # Verifica se è menzionata nella descrizione sintomi
                descrizione_sintomi = soap.get('subjective', {}).get('descrizione_sintomi', '').lower()
                menzionata = descrizione_motivo in descrizione_sintomi
                
                # Recupera stato precedente per determinare se "stabile" o "in valutazione"
                stato_precedente = self._recupera_stato_precedente_condizione(paziente_id, motivo)
                
                # Determina stato
                if stato_precedente:
                    stato = "stabile" if stato_precedente.get('stabile', False) else "in valutazione"
                else:
                    stato = "in valutazione"
                
                # Aggiungi problema con nota
                problema_n = len([p for p in problemi_clinici if p.get('tipo') == 'attuale']) + 1
                problema_tracciato = {
                    'problema_n': problema_n,
                    'descrizione': motivo.get('descrizione', ''),
                    'tipo': 'attuale',
                    'nota': f"Condizione motivo di consultazione originale - {stato} (non discussa nel colloquio corrente ma parte dell'iter di indagine)"
                }
                
                # Inserisci in Priorità 1 (all'inizio)
                problemi_clinici.insert(0, problema_tracciato)
                
                # Rinumera problemi successivi
                for i in range(1, len(problemi_clinici)):
                    if problemi_clinici[i].get('problema_n', 0) > 0:
                        problemi_clinici[i]['problema_n'] = problemi_clinici[i].get('problema_n', 0) + 1
        
        return soap
    
    def _tokenizza(self, testo: str) -> set:
        if not isinstance(testo, str):
            return set()
        stop = {
            "dolore", "sintomo", "disturbo", "problema", "condizione", "cronico",
            "acuto", "lieve", "moderato", "severo", "persistente", "attuale",
            "pregresso", "sinistra", "sinistro", "destra", "destro", "dx", "sx"
        }
        tokens = re.findall(r"[a-z0-9àèéìòù]+", testo.lower())
        return {t for t in tokens if len(t) > 3 and t not in stop}
    
    # Distretti anatomici (italiano): ordine per match preferendo stringhe più lunghe
    _REGIONI_CANON = (
        "lombo-sacrale", "lombo sacrale", "sacro-iliaca", "sacro iliaca", "cervico-toracica",
        "cervico toracica", "toraco-lombare", "toraco lombare", "arto inferiore", "arto superiore",
        "cuffia dei rotatori", "rotula", "ginocchio", "caviglia", "tallone", "piede", "pollice",
        "indice", "medio", "anulare", "mignolo", "anca", "spalla", "gomito", "polso",
        "mano", "coscia", "gamba", "tibia", "perone", "clavicola", "scapola", "sterno",
        "cervicale", "lombare", "toracica", "toracico", "dorso", "schiena", "collo", "nuca",
        "occipite", "mandibola", "atm", "cranio", "bacino", "pelvi", "addome", "coccige",
    )

    def _lato_testo(self, testo: str) -> str:
        """'sx' | 'dx' | '' se non deducibile."""
        if not isinstance(testo, str):
            return ""
        t = testo.lower()
        sx = bool(
            re.search(r"\b(sinistr[oa]|sx\.?|lato\s+sinistr|l\.?\s*sx)\b", t)
        )
        dx = bool(
            re.search(r"\b(destr[oa]|dx\.?|lato\s+destr|l\.?\s*dx)\b", t)
        )
        if sx and not dx:
            return "sx"
        if dx and not sx:
            return "dx"
        return ""

    def _regione_anatomica_principale(self, descrizione: str) -> Optional[str]:
        """Prima regione anatomica riconosciuta nel testo, o None."""
        if not isinstance(descrizione, str) or not descrizione.strip():
            return None
        t = descrizione.lower()
        for reg in self._REGIONI_CANON:
            if reg in t:
                return reg.replace(" ", "-")
        return None

    def _stesso_distretto_anatomico(self, descrizione_a: str, descrizione_b: str) -> bool:
        """
        True se due descrizioni si riferiscono allo stesso distretto e lato compatibile.
        Usato per unire evoluzioni sintomatiche (es. dolore → prurito/gonfiore) sullo stesso ginocchio.
        """
        ra = self._regione_anatomica_principale(descrizione_a)
        rb = self._regione_anatomica_principale(descrizione_b)
        if not ra or not rb or ra != rb:
            return False
        la = self._lato_testo(descrizione_a)
        lb = self._lato_testo(descrizione_b)
        if la and lb and la != lb:
            return False
        return True

    def _unifica_descrizioni_stesso_distretto(self, da: str, db: str) -> str:
        """Combina due descrizioni dello stesso distretto senza duplicare paragrafi identici."""
        a, b = (da or "").strip(), (db or "").strip()
        if not a:
            return b
        if not b:
            return a
        if a.lower() in b.lower() or b.lower() in a.lower():
            return a if len(a) >= len(b) else b
        if self._descrizioni_simili_soglia(a, b, 0.55):
            return a if len(a) >= len(b) else b
        return f"{a}; evoluzione / focus attuale: {b}"

    def _descrizioni_simili(self, a: str, b: str) -> bool:
        return self._descrizioni_simili_soglia(a, b, 0.6)
    
    def _descrizioni_simili_soglia(self, a: str, b: str, soglia: float) -> bool:
        """Overlap lessicale su token (stesso schema di _descrizioni_simili) con soglia regolabile."""
        ta = self._tokenizza(a)
        tb = self._tokenizza(b)
        if not ta or not tb:
            return (a or "").strip().lower() == (b or "").strip().lower()
        inter = len(ta & tb)
        den = min(len(ta), len(tb))
        return den > 0 and (inter / den) >= soglia
    
    def _merge_problemi_attuali_simili(self, soap: Dict) -> Dict:
        """
        Unifica due problemi attuali con descrizioni quasi identiche (soglia alta).
        Mantiene la descrizione più informativa; salva remap problema_n per aggiornare
        codici_icd in gemini_service (chiave temporanea _remap_codici_problema_n).
        """
        assessment = soap.get('assessment', {})
        problemi = assessment.get('problemi_clinici', [])
        if not isinstance(problemi, list) or len(problemi) < 2:
            return soap
        SOGLIA_MERGE = 0.78
        remap: Dict[Any, Any] = {}
        max_passes = 12
        for _ in range(max_passes):
            problemi = assessment.get('problemi_clinici', [])
            if not isinstance(problemi, list) or len(problemi) < 2:
                break
            merged = False
            n = len(problemi)
            for i in range(n):
                pi = problemi[i]
                if not isinstance(pi, dict) or pi.get('tipo') != 'attuale':
                    continue
                for j in range(i + 1, n):
                    pj = problemi[j]
                    if not isinstance(pj, dict) or pj.get('tipo') != 'attuale':
                        continue
                    da, db = pi.get('descrizione', ''), pj.get('descrizione', '')
                    merge_lex = self._descrizioni_simili_soglia(da, db, SOGLIA_MERGE)
                    merge_distretto = (
                        not merge_lex and self._stesso_distretto_anatomico(da, db)
                    )
                    if not merge_lex and not merge_distretto:
                        continue
                    if merge_distretto:
                        pi['descrizione'] = self._unifica_descrizioni_stesso_distretto(da, db)
                        nota_merge = (
                            "Unificato automaticamente: stesso distretto anatomico (evoluzione sintomatica)."
                        )
                    else:
                        if len((db or '').strip()) > len((da or '').strip()) * 1.05:
                            pi['descrizione'] = db.strip()
                        nota_merge = "Unificato automaticamente con altra voce sintetica sovrapponibile."
                    si = (pi.get("stato_evolutivo") or "").strip()
                    sj = (pj.get("stato_evolutivo") or "").strip()
                    si = si if si in STATI_EVOLUTIVI_PROBLEMA else "non_valutabile"
                    sj = sj if sj in STATI_EVOLUTIVI_PROBLEMA else "non_valutabile"
                    if si == "non_valutabile":
                        pi["stato_evolutivo"] = sj
                    elif sj == "non_valutabile":
                        pi["stato_evolutivo"] = si
                    else:
                        pi["stato_evolutivo"] = si
                    pi['nota'] = (pi.get('nota') or '').strip()
                    pi['nota'] = (pi['nota'] + " " + nota_merge).strip() if pi['nota'] else nota_merge
                    ni, nj = pi.get('problema_n'), pj.get('problema_n')
                    if ni is not None and nj is not None and nj != ni:
                        remap[nj] = ni
                    nuova = problemi[:j] + problemi[j + 1 :]
                    assessment['problemi_clinici'] = nuova
                    soap['assessment'] = assessment
                    merged = True
                    break
                if merged:
                    break
            if not merged:
                break
        if remap:
            changed = True
            while changed:
                changed = False
                for k, v in list(remap.items()):
                    if v in remap and remap[v] != v:
                        remap[k] = remap[v]
                        changed = True
            assessment = soap.get('assessment', {})
            assessment['_remap_codici_problema_n'] = remap
            soap['assessment'] = assessment
        return soap
    
    def _riduci_ipotesi_e_nuovi_motivi_ridondanti(self, soap: Dict) -> Dict:
        """Toglie ipotesi e nuovi_motivi che ripetono già problemi_clinici o altre voci della stessa lista."""
        assessment = soap.get('assessment', {})
        if not isinstance(assessment, dict):
            return soap
        problemi = assessment.get('problemi_clinici', [])
        desc_problemi = []
        if isinstance(problemi, list):
            for p in problemi:
                if isinstance(p, dict) and p.get('descrizione'):
                    desc_problemi.append(p['descrizione'])
        SOGLIA = 0.72
        ipotesi = assessment.get('ipotesi_diagnostiche')
        if isinstance(ipotesi, list) and ipotesi:
            tenute = []
            for h in ipotesi:
                if not isinstance(h, str) or not h.strip():
                    continue
                if any(self._descrizioni_simili_soglia(h, d, SOGLIA) for d in desc_problemi):
                    continue
                if any(self._descrizioni_simili_soglia(h, t, SOGLIA) for t in tenute):
                    continue
                tenute.append(h.strip())
            assessment['ipotesi_diagnostiche'] = tenute
        nuovi = assessment.get('nuovi_motivi_consultazione')
        if isinstance(nuovi, list) and nuovi:
            tenute_n = []
            for m in nuovi:
                if not isinstance(m, str) or not m.strip():
                    continue
                if any(self._descrizioni_simili_soglia(m, d, SOGLIA) for d in desc_problemi):
                    continue
                if any(self._descrizioni_simili_soglia(m, t, SOGLIA) for t in tenute_n):
                    continue
                tenute_n.append(m.strip())
            assessment['nuovi_motivi_consultazione'] = tenute_n
        soap['assessment'] = assessment
        return soap
    
    def _testo_analisi_precedenti_cumulativo(self, paziente_id: str) -> str:
        """Testo soggettivo delle analisi già salvate (esclude la generazione corrente, non ancora in DB)."""
        if not self.db or not paziente_id:
            return ""
        try:
            from models.analisi import AnalisiModel
            am = AnalisiModel(self.db)
            al = am.get_analisi_paziente(paziente_id)
        except Exception:
            return ""
        parts: List[str] = []
        for analisi in al[:8]:
            soap_p = analisi.get('analisi_soap')
            if not isinstance(soap_p, dict):
                continue
            sub = soap_p.get('subjective') or {}
            for key in ('storia_clinica', 'descrizione_sintomi'):
                t = sub.get(key)
                if isinstance(t, str) and len(t) > 15:
                    parts.append(t)
                elif isinstance(t, dict):
                    parts.extend(str(v) for v in t.values() if isinstance(v, str) and len(v) > 15)
        return ' '.join(parts).lower()
    
    def _strip_repeated_trauma_recount_from_descrizione(self, desc: str, cumul: str) -> str:
        """
        Rimuove frasi che ripetono il racconto del trauma (incidente/moto/caduta) quando
        è già presente nelle analisi precedenti, evitando prefisso + paragrafo ridondante.
        """
        if not isinstance(desc, str) or not desc.strip():
            return desc
        trauma_keys = ('incidente', 'moto', 'caduta', 'trauma', 'ginocchio')
        if sum(1 for k in trauma_keys if k in cumul.lower()) < 2:
            return desc
        import re
        parts = re.split(r"(?<=[.!?])\s+", desc.strip())
        kept: List[str] = []
        for sent in parts:
            s = sent.strip()
            if not s:
                continue
            sl = s.lower()
            trauma_hits = sum(1 for k in trauma_keys if k in sl)
            # Racconto anamnestico del meccanismo (non sintomo attuale)
            is_mechanism_recount = bool(
                re.search(
                    r"(?i)\b(?:riferisce|ha riferito|si riferisce|avvenuto|legato a|a seguito di)\b",
                    sl,
                )
                and re.search(r"(?i)\b(?:incidente|caduta|moto|trauma)\b", sl)
                and trauma_hits >= 2
            )
            if is_mechanism_recount:
                continue
            kept.append(s)
        out = " ".join(kept).strip()
        # Resta solo sintomatologia attuale (anche breve): va bene; non ripristinare il racconto del trauma
        if not out:
            return desc
        return out
    
    def _correggi_nuova_anamnesi_duplicata(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Evita 'Nuova anamnesi:' per fatti renali/urologici già presenti nelle sedute precedenti.
        """
        cumul = self._testo_analisi_precedenti_cumulativo(paziente_id)
        if len(cumul) < 40:
            return soap
        renal_keys = (
            'calcolo', 'uretere', 'rene', 'renali', 'renal', 'litotr', 'nefro',
            'idronefros', 'problema renale', 'calcolosi', 'urolitia',
        )
        subjective = soap.get('subjective') or {}
        st = subjective.get('storia_clinica') or ''
        if not isinstance(st, str) or not st.strip():
            return soap
        st_lower = st.lower()
        if 'nuova anamnesi' not in st_lower and 'nuova informazione' not in st_lower:
            return soap
        renal_in_cumul = any(k in cumul for k in renal_keys)
        
        def repl_body(body: str, label: str) -> Optional[str]:
            bl = body.lower()
            renal_in_body = any(k in bl for k in renal_keys)
            if renal_in_cumul and renal_in_body:
                return f"{label} (già documentato in precedenza): {body.strip()}"
            return None
        
        import re
        st_new = st
        for pattern, label in (
            (r'(?i)\bnuova\s+informazione\s*:\s*([^\n]+)', 'Richiamo anamnestico'),
            (r'(?i)\bnuova\s+anamnesi\s*:\s*([^\n]+)', 'Richiamo anamnestico'),
        ):
            m = re.search(pattern, st_new)
            if not m:
                continue
            rep = repl_body(m.group(1), label)
            if rep is not None:
                st_new = st_new[: m.start()] + rep + st_new[m.end() :]
                break
        if st_new != st:
            subjective['storia_clinica'] = st_new.strip()
            soap['subjective'] = subjective
        return soap
    
    def _prefissa_contesto_trauma_gia_noto(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Se descrizione_sintomi ripresenta un trauma già presente nelle analisi precedenti,
        antepone una riga che chiarisce che il contesto non è nuovo (solo sintomi attuali).
        """
        cumul = self._testo_analisi_precedenti_cumulativo(paziente_id)
        if len(cumul) < 50:
            return soap
        subjective = soap.get('subjective') or {}
        desc = subjective.get('descrizione_sintomi')
        if isinstance(desc, dict):
            return soap
        if not isinstance(desc, str) or len(desc) < 80:
            return soap
        dl = desc.lower()
        if any(x in dl for x in ('già in anamnesi', 'già documentato', 'già noto', 'già presente in anamnesi')):
            return soap
        kw_desc = sum(1 for k in ('incidente', 'moto', 'caduta', 'trauma', 'ginocchio') if k in dl)
        kw_cumul = sum(1 for k in ('incidente', 'moto', 'caduta', 'trauma', 'ginocchio') if k in cumul)
        if kw_desc < 2 or kw_cumul < 2:
            return soap
        desc = self._strip_repeated_trauma_recount_from_descrizione(desc, cumul)
        dl = desc.lower()
        kw_desc = sum(1 for k in ('incidente', 'moto', 'caduta', 'trauma', 'ginocchio') if k in dl)
        if len(desc.strip()) < 40 and kw_desc < 2:
            subjective['descrizione_sintomi'] = desc.strip()
            soap['subjective'] = subjective
            return soap
        prefix = "(Contesto traumatico già presente in anamnesi; di seguito i sintomi riferiti in questa seduta.) "
        subjective['descrizione_sintomi'] = prefix + desc.strip()
        soap['subjective'] = subjective
        return soap
    
    def _depura_voce_terapista_subjective(self, soap: Dict) -> Dict:
        try:
            from core.soap_subjective_lint import strip_therapist_voice_from_subjective_dict
            return strip_therapist_voice_from_subjective_dict(soap)
        except Exception:
            return soap
    
    def _riduci_sovrapposizioni_anamnesi_vs_attuale(self, soap: Dict) -> Dict:
        """Evita duplicazioni: stessa condizione presente come pregresso e attuale nella stessa SOAP."""
        assessment = soap.get('assessment', {})
        problemi = assessment.get('problemi_clinici', [])
        if not isinstance(problemi, list) or not problemi:
            return soap
        
        pregressi = [p for p in problemi if isinstance(p, dict) and p.get('tipo') == 'pregresso']
        attuali = [p for p in problemi if isinstance(p, dict) and p.get('tipo') == 'attuale']
        if not pregressi or not attuali:
            return soap
        
        da_declassare = []
        for p_att in attuali:
            desc_att = p_att.get('descrizione', '')
            if any(self._descrizioni_simili(desc_att, p_pre.get('descrizione', '')) for p_pre in pregressi):
                # se è praticamente la stessa condizione storica, non tenerla come "attuale"
                da_declassare.append(p_att)
        
        if not da_declassare:
            return soap
        
        for p in da_declassare:
            p['tipo'] = 'pregresso'
            p['nota'] = (p.get('nota', '') + " Riclassificato automaticamente: condizione già presente in anamnesi pregressa.").strip()
        
        assessment['problemi_clinici'] = problemi
        soap['assessment'] = assessment
        return soap
    
    def _evidenzia_nuovi_motivi_consultazione(self, soap: Dict, paziente_id: str) -> Dict:
        """Segnala i motivi nuovi rispetto al motivo di consultazione iniziale."""
        assessment = soap.get('assessment', {})
        problemi = assessment.get('problemi_clinici', [])
        if not isinstance(problemi, list):
            return soap
        
        motivi_iniziali = self._estrai_motivo_consultazione_primario(paziente_id) or []
        iniziali_desc = [m.get('descrizione', '') for m in motivi_iniziali if isinstance(m, dict)]
        
        nuovi = []
        for p in problemi:
            if not isinstance(p, dict) or p.get('tipo') != 'attuale':
                continue
            nota = (p.get('nota') or '').lower()
            if 'motivo di consultazione originale' in nota:
                # placeholder di continuità, non è un nuovo motivo
                continue
            desc = p.get('descrizione', '')
            if not desc:
                continue
            if not any(self._descrizioni_simili(desc, base) for base in iniziali_desc):
                if desc not in nuovi:
                    nuovi.append(desc)
        
        if nuovi:
            assessment['nuovi_motivi_consultazione'] = nuovi
            soap['assessment'] = assessment
        
        return soap
    
    def _recupera_stato_precedente_condizione(self, paziente_id: str, condizione: Dict) -> Optional[Dict]:
        """
        Recupera lo stato precedente di una condizione per determinare se è "stabile" o "in valutazione".
        """
        try:
            from models.analisi import AnalisiModel
            
            analisi_model = AnalisiModel(self.db)
            analisi_list = analisi_model.get_analisi_paziente(paziente_id)
            
            if len(analisi_list) < 2:
                return None
            
            # Prendi l'ultima analisi precedente
            analisi_precedente = analisi_list[1]
            if not analisi_precedente.get('analisi_soap'):
                return None
            
            soap = analisi_precedente['analisi_soap']
            descrizione_condizione = condizione.get('descrizione', '').lower()
            
            # Cerca la condizione nei problemi clinici precedenti
            if 'assessment' in soap and 'problemi_clinici' in soap['assessment']:
                for problema in soap['assessment']['problemi_clinici']:
                    if problema.get('descrizione', '').lower() == descrizione_condizione:
                        # Verifica se era stabile (VAS invariato o descrizione simile)
                        return {
                            'stabile': True,
                            'vas': problema.get('vas'),
                            'descrizione': problema.get('descrizione')
                        }
            
            return None
            
        except Exception as e:
            print(f"⚠️ Errore nel recupero stato precedente: {e}")
            return None
    
    def _calcola_percentuale_miglioramento_vah(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Calcola e aggiunge la percentuale di miglioramento PHS rispetto al colloquio precedente.
        Formula: ((PHS_attuale - PHS_precedente) / PHS_precedente) * 100
        Esempio: da 7 a 8 = +14.3% salute
        """
        if 'assessment' not in soap:
            soap['assessment'] = {}
        
        vah_attuale = soap['assessment'].get('phs') or soap['assessment'].get('vah') or soap['assessment'].get('vas_medio')
        
        if vah_attuale is None:
            return soap  # PHS non disponibile
        
        try:
            from models.analisi import AnalisiModel
            
            analisi_model = AnalisiModel(self.db)
            analisi_list = analisi_model.get_analisi_paziente(paziente_id)
            
            if len(analisi_list) < 2:
                return soap  # Primo colloquio, nessun confronto possibile
            
            # Prendi l'ultima analisi precedente
            analisi_precedente = analisi_list[1]
            if not analisi_precedente.get('analisi_soap'):
                return soap
            
            soap_precedente = analisi_precedente['analisi_soap']
            assessment_precedente = soap_precedente.get('assessment', {})
            vah_precedente = assessment_precedente.get('phs') or assessment_precedente.get('vah') or assessment_precedente.get('vas_medio')
            
            if vah_precedente is None or vah_precedente == 0:
                return soap  # PHS precedente non disponibile o zero
            
            # Calcola percentuale miglioramento
            percentuale_miglioramento = ((vah_attuale - vah_precedente) / vah_precedente) * 100
            
            # Aggiungi al trend_evolutivo o crea campo dedicato
            if 'trend_evolutivo' not in soap['assessment']:
                soap['assessment']['trend_evolutivo'] = ''
            
            trend_esistente = soap['assessment'].get('trend_evolutivo', '')
            if trend_esistente:
                trend_esistente += f"\n"
            
            if percentuale_miglioramento > 0:
                trend_esistente += f"PHS: {vah_precedente} → {vah_attuale} (+{percentuale_miglioramento:.1f}% salute)"
            elif percentuale_miglioramento < 0:
                trend_esistente += f"PHS: {vah_precedente} → {vah_attuale} ({percentuale_miglioramento:.1f}% salute)"
            else:
                trend_esistente += f"PHS: {vah_precedente} → {vah_attuale} (stabile)"
            
            soap['assessment']['trend_evolutivo'] = trend_esistente
            
            # Aggiungi anche campo dedicato per percentuale
            soap['assessment']['vah_percentuale_miglioramento'] = round(percentuale_miglioramento, 1)
            
        except Exception as e:
            print(f"⚠️ Errore nel calcolo percentuale miglioramento PHS: {e}")
        
        return soap
    
    def _verifica_criteri_cambiamento_rigorosi(self, soap: Dict, paziente_id: str) -> Dict:
        """
        Verifica che i cambiamenti siano classificati solo con evidenze concrete:
        - Variazione VAS ≥2 punti
        - Descrizioni esplicite ("migliorato", "peggiorato", "risolto")
        """
        if 'analisi_evolutiva' not in soap:
            return soap
        
        analisi_evolutiva = soap.get('analisi_evolutiva', {})
        if not isinstance(analisi_evolutiva, dict):
            return soap
        
        confronto_sintomi = analisi_evolutiva.get('confronto_sintomi', {})
        if not isinstance(confronto_sintomi, dict):
            return soap
        
        # Verifica ogni sintomo nel confronto
        sintomi_migliorati = confronto_sintomi.get('migliorati', [])
        sintomi_peggiorati = confronto_sintomi.get('peggiorati', [])
        
        # Filtra solo sintomi con evidenze concrete
        sintomi_migliorati_validi = []
        sintomi_peggiorati_validi = []
        
        try:
            from models.analisi import AnalisiModel
            
            analisi_model = AnalisiModel(self.db)
            analisi_list = analisi_model.get_analisi_paziente(paziente_id)
            
            if len(analisi_list) < 2:
                return soap  # Primo colloquio
            
            # Prendi analisi precedente per confronto VAS
            analisi_precedente = analisi_list[1]
            if not analisi_precedente.get('analisi_soap'):
                return soap
            
            codici_precedenti = analisi_precedente.get('codici_icd', [])
            codici_attuali = soap.get('classificazione_icd', [])
            
            # Verifica sintomi migliorati
            for sintomo in sintomi_migliorati:
                if isinstance(sintomo, dict):
                    descrizione = sintomo.get('descrizione', '') or sintomo.get('sintomo', '')
                else:
                    descrizione = str(sintomo)
                
                # Verifica evidenze concrete
                evidenze_valide = False
                
                # 1. Verifica descrizione esplicita
                descrizione_lower = descrizione.lower()
                parole_miglioramento = ['migliorato', 'diminuito', 'ridotto', 'meno intenso', 'risolto', 'passato', 'scomparso']
                if any(parola in descrizione_lower for parola in parole_miglioramento):
                    evidenze_valide = True
                
                # 2. Verifica variazione VAS ≥2 punti
                if not evidenze_valide:
                    # Cerca codice ICD corrispondente
                    for codice_prec in codici_precedenti:
                        condizione_prec = codice_prec.get('condizione', '').lower()
                        # Match approssimativo
                        if any(parola in condizione_prec for parola in descrizione_lower.split()[:2] if len(parola) > 4):
                            vas_precedente = codice_prec.get('vas_condizione')
                            # Cerca VAS attuale
                            for codice_att in codici_attuali:
                                condizione_att = codice_att.get('condizione', '').lower()
                                if condizione_att == condizione_prec or any(parola in condizione_att for parola in descrizione_lower.split()[:2] if len(parola) > 4):
                                    vas_attuale = codice_att.get('vas_condizione')
                                    if vas_precedente is not None and vas_attuale is not None:
                                        variazione = vas_precedente - vas_attuale
                                        if variazione >= 2:  # VAS diminuito di almeno 2 punti
                                            evidenze_valide = True
                                            break
                            if evidenze_valide:
                                break
                
                if evidenze_valide:
                    sintomi_migliorati_validi.append(sintomo)
            
            # Verifica sintomi peggiorati
            for sintomo in sintomi_peggiorati:
                if isinstance(sintomo, dict):
                    descrizione = sintomo.get('descrizione', '') or sintomo.get('sintomo', '')
                else:
                    descrizione = str(sintomo)
                
                # Verifica evidenze concrete
                evidenze_valide = False
                
                # 1. Verifica descrizione esplicita
                descrizione_lower = descrizione.lower()
                parole_peggioramento = ['peggiorato', 'aumentato', 'più intenso', 'più frequente']
                if any(parola in descrizione_lower for parola in parole_peggioramento):
                    evidenze_valide = True
                
                # 2. Verifica variazione VAS ≥2 punti
                if not evidenze_valide:
                    # Cerca codice ICD corrispondente
                    for codice_prec in codici_precedenti:
                        condizione_prec = codice_prec.get('condizione', '').lower()
                        # Match approssimativo
                        if any(parola in condizione_prec for parola in descrizione_lower.split()[:2] if len(parola) > 4):
                            vas_precedente = codice_prec.get('vas_condizione')
                            # Cerca VAS attuale
                            for codice_att in codici_attuali:
                                condizione_att = codice_att.get('condizione', '').lower()
                                if condizione_att == condizione_prec or any(parola in condizione_att for parola in descrizione_lower.split()[:2] if len(parola) > 4):
                                    vas_attuale = codice_att.get('vas_condizione')
                                    if vas_precedente is not None and vas_attuale is not None:
                                        variazione = vas_attuale - vas_precedente
                                        if variazione >= 2:  # VAS aumentato di almeno 2 punti
                                            evidenze_valide = True
                                            break
                            if evidenze_valide:
                                break
                
                if evidenze_valide:
                    sintomi_peggiorati_validi.append(sintomo)
            
            # Aggiorna confronto_sintomi con solo sintomi validati
            confronto_sintomi['migliorati'] = sintomi_migliorati_validi
            confronto_sintomi['peggiorati'] = sintomi_peggiorati_validi
            
            # Sposta sintomi senza evidenze in "invariati"
            sintomi_invariati = confronto_sintomi.get('invariati', [])
            if not isinstance(sintomi_invariati, list):
                sintomi_invariati = []
            
            # Aggiungi sintomi senza evidenze a invariati
            sintomi_senza_evidenze = []
            for sintomo in sintomi_migliorati:
                if sintomo not in sintomi_migliorati_validi:
                    sintomi_senza_evidenze.append(sintomo)
            for sintomo in sintomi_peggiorati:
                if sintomo not in sintomi_peggiorati_validi:
                    sintomi_senza_evidenze.append(sintomo)
            
            sintomi_invariati.extend(sintomi_senza_evidenze)
            confronto_sintomi['invariati'] = sintomi_invariati
            
            analisi_evolutiva['confronto_sintomi'] = confronto_sintomi
            soap['analisi_evolutiva'] = analisi_evolutiva
            
        except Exception as e:
            print(f"⚠️ Errore nella verifica criteri cambiamento: {e}")
        
        return soap

    def _sanitizza_risolto_non_specificato(self, soap: Dict) -> Dict:
        """
        Evita frasi del tipo "il dolore precedente (non specificato) è risolto".
        Se un sintomo non è identificato chiaramente, non deve essere dichiarato "risolto";
        si sostituisce con una frase neutra da verificare con il terapista.
        """
        if not isinstance(soap, dict) or 'subjective' not in soap:
            return soap
        import re
        subjective = soap['subjective']
        frasi_risoluzione = ['risolto', 'risolta', 'risolti', 'scomparso', 'scomparsa', 'guarito', 'guarita']
        indici_non_specificato = ['non specificat', 'non meglio specificat', 'non identificat', 'non precisat']
        frase_neutra = "Il paziente riferisce miglioramento rispetto a un disturbo pregresso non meglio specificato nel colloquio; da verificare con il terapista se necessario."
        for key in ('descrizione_sintomi', 'storia_clinica'):
            testo = subjective.get(key) or ''
            if not isinstance(testo, str) or not testo.strip():
                continue
            testo_lower = testo.lower()
            if not any(ns in testo_lower for ns in indici_non_specificato):
                continue
            if not any(r in testo_lower for r in frasi_risoluzione):
                continue
            # Spezza in frasi (punto, newline, punto e virgola)
            frasi = re.split(r'(?<=[.\n;])\s+', testo)
            nuove_frasi = []
            gia_aggiunta_neutra = False
            for frase in frasi:
                f_lower = frase.lower()
                if any(ns in f_lower for ns in indici_non_specificato) and any(r in f_lower for r in frasi_risoluzione):
                    if not gia_aggiunta_neutra:
                        nuove_frasi.append(frase_neutra)
                        gia_aggiunta_neutra = True
                    # ometti la frase problematica (non dichiarare "risolto" per non specificato)
                else:
                    nuove_frasi.append(frase)
            subjective[key] = ' '.join(nuove_frasi).strip()
        return soap
