"""
Generatore di dati sintetici per Fase 1 (Sandbox/Playground)
Crea dati completamente sintetici per permettere agli utenti di familiarizzare
con l'interfaccia senza toccare dati reali (zero rischio GDPR)
"""

import random
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import uuid

class SyntheticDataGenerator:
    """Genera dati sintetici per ambiente sandbox Fase 1"""
    
    # Nomi italiani comuni (sintetici)
    NOMI_MASCHILI = [
        "Marco", "Luca", "Andrea", "Matteo", "Giuseppe", "Francesco", "Alessandro",
        "Davide", "Stefano", "Antonio", "Roberto", "Paolo", "Simone", "Fabio"
    ]
    
    NOMI_FEMMINILI = [
        "Maria", "Anna", "Laura", "Giulia", "Francesca", "Chiara", "Sara",
        "Elena", "Valentina", "Martina", "Alessandra", "Silvia", "Elisa", "Federica"
    ]
    
    COGNOMI = [
        "Rossi", "Russo", "Ferrari", "Esposito", "Bianchi", "Romano", "Colombo",
        "Ricci", "Marino", "Greco", "Bruno", "Gallo", "Conti", "Costa", "Fontana"
    ]
    
    # Condizioni cliniche comuni (per casi di studio)
    CONDIZIONI_CLINICHE = [
        "Lombalgia cronica",
        "Cervicalgia post-traumatica",
        "Gonartrosi bilaterale",
        "Sindrome del tunnel carpale",
        "Tendinopatia rotulea",
        "Spondilolistesi L4-L5",
        "Sindrome da impingement spalla",
        "Fascite plantare",
        "Epicondilite laterale",
        "Scoliosi idiopatica"
    ]
    
    # Note cliniche sintetiche
    NOTE_CLINICHE_TEMPLATE = [
        "Paziente presenta {condizione}. Dolore {intensita} che limita le attività quotidiane.",
        "Storia di {condizione} da {durata}. Miglioramento con terapia conservativa.",
        "{condizione} diagnosticata. Trattamento riabilitativo in corso.",
        "Paziente riferisce {condizione} con esordio {esordio}. Valutazione funzionale in atto.",
        "{condizione} cronica. Follow-up regolare per monitoraggio evoluzione."
    ]
    
    INTENSITA_DOLORE = ["lieve", "moderato", "severo"]
    DURATA = ["3 mesi", "6 mesi", "1 anno", "2 anni", "5 anni"]
    ESORDIO = ["graduale", "acuto", "post-traumatico"]
    
    def __init__(self, db_manager):
        self.db = db_manager
    
    def genera_paziente_sintetico(self, user_id: Optional[int] = None) -> Dict:
        """
        Genera un paziente completamente sintetico
        
        Args:
            user_id: ID utente che crea il paziente (opzionale)
            
        Returns:
            Dict con dati paziente sintetico
        """
        sesso = random.choice(["M", "F"])
        nome = random.choice(self.NOMI_MASCHILI if sesso == "M" else self.NOMI_FEMMINILI)
        cognome = random.choice(self.COGNOMI)
        
        # Genera età realistica (18-80 anni)
        eta = random.randint(18, 80)
        
        # Genera data nascita basata su età
        data_nascita = datetime.now() - timedelta(days=eta*365 + random.randint(0, 364))
        
        # Genera altezza e peso realistici
        if sesso == "M":
            altezza = random.uniform(165, 190)  # cm
            peso = random.uniform(65, 95)  # kg
        else:
            altezza = random.uniform(155, 175)  # cm
            peso = random.uniform(50, 80)  # kg
        
        # Genera ID univoco (formato: SYN-XXXX)
        paziente_id = f"SYN-{random.randint(1000, 9999)}"
        
        # Genera condizione clinica
        condizione = random.choice(self.CONDIZIONI_CLINICHE)
        intensita = random.choice(self.INTENSITA_DOLORE)
        durata = random.choice(self.DURATA)
        esordio = random.choice(self.ESORDIO)
        
        note = random.choice(self.NOTE_CLINICHE_TEMPLATE).format(
            condizione=condizione,
            intensita=intensita,
            durata=durata,
            esordio=esordio
        )
        
        return {
            'id': paziente_id,
            'nome': nome,
            'cognome': cognome,
            'sesso': sesso,
            'eta': eta,
            'data_nascita': data_nascita.strftime('%Y-%m-%d'),
            'peso': round(peso, 1),
            'altezza': round(altezza, 1),
            'data_visita': datetime.now().strftime('%Y-%m-%d'),
            'note': note,
            'fase_progetto': 'Fase 1',
            'dati_sintetici': True,
            'consenso_informato': False,  # Non necessario per Fase 1
            'creato_da': user_id
        }
    
    def genera_colloquio_sintetico(self, paziente_id: str, condizione_clinica: str = None) -> Dict:
        """
        Genera un colloquio clinico sintetico (SOAP)
        
        Args:
            paziente_id: ID paziente
            condizione_clinica: Condizione clinica del paziente (opzionale)
            
        Returns:
            Dict con dati colloquio sintetico
        """
        if not condizione_clinica:
            condizione_clinica = random.choice(self.CONDIZIONI_CLINICHE)
        
        # Genera testo colloquio SOAP sintetico
        soggettivo = self._genera_soggettivo(condizione_clinica)
        oggettivo = self._genera_oggettivo(condizione_clinica)
        analisi = self._genera_analisi(condizione_clinica)
        piano = self._genera_piano(condizione_clinica)
        
        testo_colloquio = f"""SOGGETTIVO:
{soggettivo}

OGGETTIVO:
{oggettivo}

ANALISI:
{analisi}

PIANO:
{piano}"""
        
        return {
            'paziente_id': paziente_id,
            'testo_colloquio': testo_colloquio,
            'data_colloquio': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'note_operatore': 'Colloquio sintetico generato per Fase 1 (Sandbox)'
        }
    
    def _genera_soggettivo(self, condizione: str) -> str:
        """Genera sezione Soggettivo sintetica"""
        template_soggettivo = [
            f"Paziente riferisce dolore {random.choice(self.INTENSITA_DOLORE)} in regione {self._get_regione(condizione)}.",
            f"Esordio {random.choice(self.ESORDIO)} da {random.choice(self.DURATA)}.",
            f"Dolore peggiora con {random.choice(['movimento', 'carico', 'posizioni prolungate'])} e migliora con {random.choice(['riposo', 'calore', 'stretching'])}.",
            f"Limitazione funzionale nelle attività {random.choice(['quotidiane', 'lavorative', 'sportive'])}."
        ]
        return " ".join(random.sample(template_soggettivo, k=random.randint(2, 4)))
    
    def _genera_oggettivo(self, condizione: str) -> str:
        """Genera sezione Oggettivo sintetica"""
        template_oggettivo = [
            "Esame obiettivo:",
            f"Range di movimento {random.choice(['limitato', 'normale', 'doloroso'])}.",
            f"Test specifici: {random.choice(['positivi', 'negativi', 'dubbiosi'])} per {condizione}.",
            f"Palpazione: {random.choice(['dolorabilità', 'tensione muscolare', 'rigidità'])} in regione interessata.",
            f"Valutazione posturale: {random.choice(['normale', 'alterata', 'compensata'])}."
        ]
        return " ".join(random.sample(template_oggettivo, k=random.randint(3, 5)))
    
    def _genera_analisi(self, condizione: str) -> str:
        """Genera sezione Analisi sintetica"""
        template_analisi = [
            f"Diagnosi funzionale: {condizione}.",
            f"Meccanismo lesionale: {random.choice(['traumatico', 'degenerativo', 'posturale', 'overuse'])}.",
            f"Fattori contribuenti: {random.choice(['sedentarietà', 'attività lavorativa', 'sport', 'pregresse lesioni'])}.",
            f"Prognosi: {random.choice(['favorevole', 'riservata', 'buona con trattamento'])}."
        ]
        return " ".join(random.sample(template_analisi, k=random.randint(2, 4)))
    
    def _genera_piano(self, condizione: str) -> str:
        """Genera sezione Piano sintetica"""
        template_piano = [
            "Trattamento riabilitativo:",
            f"- {random.choice(['Esercizi terapeutici', 'Terapia manuale', 'Educazione posturale', 'Rinforzo muscolare'])}",
            f"- {random.choice(['Miglioramento mobilità', 'Riduzione dolore', 'Ottimizzazione funzionalità'])}",
            f"- Follow-up tra {random.randint(1, 4)} settimane",
            f"- Obiettivo: {random.choice(['ritorno attività', 'gestione sintomi', 'prevenzione recidive'])}."
        ]
        return "\n".join(random.sample(template_piano, k=random.randint(3, 5)))
    
    def _get_regione(self, condizione: str) -> str:
        """Estrae regione anatomica dalla condizione"""
        if "lombalgia" in condizione.lower() or "l4-l5" in condizione.lower():
            return "lombare"
        elif "cervicalgia" in condizione.lower():
            return "cervicale"
        elif "ginocchio" in condizione.lower() or "rotulea" in condizione.lower():
            return "ginocchio"
        elif "spalla" in condizione.lower():
            return "spalla"
        elif "gomito" in condizione.lower() or "epicondilite" in condizione.lower():
            return "gomito"
        elif "piede" in condizione.lower() or "plantare" in condizione.lower():
            return "piede"
        else:
            return "regione interessata"
    
    def popola_sandbox(self, num_pazienti: int = 10, user_id: Optional[int] = None) -> Dict:
        """
        Popola l'ambiente sandbox con dati sintetici
        
        Args:
            num_pazienti: Numero di pazienti sintetici da creare
            user_id: ID utente che popola (opzionale)
            
        Returns:
            Dict con statistiche creazione
        """
        pazienti_creati = []
        colloqui_creati = []
        
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                for i in range(num_pazienti):
                    # Genera paziente
                    paziente = self.genera_paziente_sintetico(user_id)
                    
                    # Inserisci paziente nel database
                    # Per i pazienti sintetici, impostiamo terapista_referente_id = None
                    # così sono visibili a tutti gli utenti in Fase 1 (dati condivisi per test)
                    cursor.execute('''
                        INSERT OR REPLACE INTO pazienti 
                        (id, data_visita, eta, sesso, peso, altezza, data_registrazione, 
                         note, creato_da, fase_progetto, dati_sintetici, consenso_informato,
                         terapista_referente_id, stato_trattamento, data_primo_incontro)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        paziente['id'],
                        paziente['data_visita'],
                        paziente['eta'],
                        paziente['sesso'],
                        paziente['peso'],
                        paziente['altezza'],
                        datetime.now().isoformat(),
                        paziente['note'],
                        paziente['creato_da'],
                        paziente['fase_progetto'],
                        1,  # dati_sintetici = True
                        0,  # consenso_informato = False (non necessario per Fase 1)
                        None,  # terapista_referente_id = None (visibili a tutti in Fase 1)
                        'attivo',  # stato_trattamento
                        paziente['data_visita']  # data_primo_incontro
                    ))
                    
                    pazienti_creati.append(paziente['id'])
                    
                    # Genera 1-3 colloqui per paziente
                    num_colloqui = random.randint(1, 3)
                    for j in range(num_colloqui):
                        colloquio = self.genera_colloquio_sintetico(
                            paziente['id'], 
                            paziente['note'].split('.')[0] if paziente['note'] else None
                        )
                        
                        cursor.execute('''
                            INSERT INTO colloqui 
                            (paziente_id, testo_colloquio, data_colloquio, note_operatore)
                            VALUES (?, ?, ?, ?)
                        ''', (
                            colloquio['paziente_id'],
                            colloquio['testo_colloquio'],
                            colloquio['data_colloquio'],
                            colloquio['note_operatore']
                        ))
                        
                        colloqui_creati.append(colloquio['paziente_id'])
                
                conn.commit()
                
                return {
                    'success': True,
                    'pazienti_creati': len(pazienti_creati),
                    'colloqui_creati': len(colloqui_creati),
                    'pazienti_ids': pazienti_creati
                }
                
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
                'pazienti_creati': len(pazienti_creati),
                'colloqui_creati': len(colloqui_creati)
            }
