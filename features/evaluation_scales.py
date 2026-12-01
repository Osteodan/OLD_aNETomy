"""
Definizioni Complete delle Scale di Valutazione Clinica
Con domande, opzioni di risposta e calcolo automatico punteggi
"""
from typing import Dict, List, Tuple, Any

# Ordine in portale e in Scale di valutazione. Check-in per primo: scheda breve self-report.
SCALE_KEYS = (
    "Check-in",
    "VAS",
    "PHQ-9",
    "GAD-7",
    "FSS",
    "HADS",
    "PSQI",
    "EQ-5D",
    "SF-36",
)

class EvaluationScales:
    """Gestore per le scale di valutazione clinica con domande complete"""
    
    @staticmethod
    def get_scale_definition(scale_name: str) -> Dict[str, Any]:
        """Restituisce la definizione completa di una scala"""
        scales = {
            "Check-in": EvaluationScales._get_checkin(),
            "VAS": EvaluationScales._get_vas(),
            "SF-36": EvaluationScales._get_sf36(),
            "EQ-5D": EvaluationScales._get_eq5d(),
            "PSQI": EvaluationScales._get_psqi(),
            "FSS": EvaluationScales._get_fss(),
            "HADS": EvaluationScales._get_hads(),
            "GAD-7": EvaluationScales._get_gad7(),
            "PHQ-9": EvaluationScales._get_phq9()
        }
        return scales.get(scale_name, {})
    
    @staticmethod
    def calculate_score(scale_name: str, answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola il punteggio totale e i sottopunteggi basato sulle risposte"""
        calculators = {
            "Check-in": EvaluationScales._calculate_checkin,
            "VAS": EvaluationScales._calculate_vas,
            "SF-36": EvaluationScales._calculate_sf36,
            "EQ-5D": EvaluationScales._calculate_eq5d,
            "PSQI": EvaluationScales._calculate_psqi,
            "FSS": EvaluationScales._calculate_fss,
            "HADS": EvaluationScales._calculate_hads,
            "GAD-7": EvaluationScales._calculate_gad7,
            "PHQ-9": EvaluationScales._calculate_phq9
        }
        
        calculator = calculators.get(scale_name)
        if calculator:
            return calculator(answers)
        return {"totale": 0.0}
    
    # ============================================================================
    # DEFINIZIONI SCALE
    # ============================================================================
    
    @staticmethod
    def _get_checkin() -> Dict[str, Any]:
        """Check-in breve: PHS, VAS del problema principale e tre proxy di carico."""
        likert_0_3 = ["Per niente (0)", "Un po' (1)", "Abbastanza (2)", "Molto (3)"]
        sonno_0_3 = ["Bene (0)", "Discreto (1)", "Male (2)", "Molto male (3)"]
        pgic = [
            "Molto meglio (1)",
            "Un po' meglio (2)",
            "Più o meno uguale (3)",
            "Un po' peggio (4)",
            "Molto peggio (5)",
        ]
        return {
            "nome": "Come sta oggi",
            "descrizione": (
                "Check-in breve: PHS, VAS sul problema principale e sugli altri sintomi "
                "già in cartella (max 3), campo libero per altri disturbi, più sonno/energia/tensione."
            ),
            "range": "PHS/VAS 0–10; carico 0–10",
            "unita": "/10",
            "domande": [
                {
                    "id": "checkin_phs",
                    "testo": "Come valuta la sua salute in generale, oggi? (0 = pessima, 10 = ottima)",
                    "tipo": "slider",
                    "opzioni": None,
                    "range_min": 0,
                    "range_max": 10,
                    "step": 1.0,
                    "valore_default": 5.0,
                    "componente": "PHS",
                },
                {
                    "id": "checkin_vas",
                    "testo": "Quanto è intenso, in questo momento, {problema_principale}? (0 = assente, 10 = massimo)",
                    "tipo": "slider",
                    "opzioni": None,
                    "range_min": 0,
                    "range_max": 10,
                    "step": 1.0,
                    "valore_default": 5.0,
                    "componente": "VAS",
                },
                {
                    "id": "checkin_altri_libero",
                    "testo": (
                        "Ci sono altri sintomi o disturbi che vuole segnalare oggi? "
                        "(facoltativo — es. formicolio, gonfiore, dolore in un’altra sede)"
                    ),
                    "tipo": "text_area",
                    "opzioni": None,
                    "placeholder": "Scriva qui eventuali altri sintomi…",
                    "componente": "Altri sintomi",
                },
                {
                    "id": "checkin_attivita",
                    "testo": "Nelle ultime 24 ore, quanto il problema ha limitato le sue attività quotidiane?",
                    "tipo": "selectbox",
                    "opzioni": likert_0_3,
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Attività",
                },
                {
                    "id": "checkin_sonno",
                    "testo": "Come ha dormito nelle ultime 24 ore?",
                    "tipo": "selectbox",
                    "opzioni": sonno_0_3,
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Sonno",
                },
                {
                    "id": "checkin_fatica",
                    "testo": "Quanto si sente stanco o senza energie?",
                    "tipo": "selectbox",
                    "opzioni": likert_0_3,
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Fatica",
                },
                {
                    "id": "checkin_tensione",
                    "testo": "Quanto si sente teso o sotto pressione?",
                    "tipo": "selectbox",
                    "opzioni": likert_0_3,
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Tensione",
                },
                {
                    "id": "checkin_pgic",
                    "testo": "Rispetto a qualche giorno fa, come sta in generale?",
                    "tipo": "selectbox",
                    "opzioni": pgic,
                    "punteggi": [1, 2, 3, 4, 5],
                    "componente": "Cambiamento",
                },
            ],
            "calcolo": "checkin",
        }

    @staticmethod
    def _get_vas() -> Dict[str, Any]:
        """VAS - Visual Analog Scale"""
        return {
            "nome": "VAS (Visual Analog Scale)",
            "descrizione": "Scala analogica visiva per valutazione dolore/intensità sintomo",
            "range": "0-10",
            "unita": "/10",
            "domande": [
                {
                    "id": "vas_valore",
                    "testo": "Indica il livello di dolore/intensità del sintomo su una scala da 0 a 10",
                    "tipo": "slider",
                    "opzioni": None,
                    "range_min": 0,
                    "range_max": 10,
                    "step": 0.1,
                    "valore_default": 5.0
                }
            ],
            "calcolo": "diretta"
        }
    
    @staticmethod
    def _get_phq9() -> Dict[str, Any]:
        """PHQ-9 - Patient Health Questionnaire (9 domande)"""
        return {
            "nome": "PHQ-9 (Patient Health Questionnaire)",
            "descrizione": "Questionario salute paziente per depressione - 9 domande",
            "range": "0-27",
            "unita": "punti",
            "domande": [
                {
                    "id": "phq9_1",
                    "testo": "1. Poco interesse o piacere nel fare le cose",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_2",
                    "testo": "2. Sentirsi giù, depresso, senza speranza",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_3",
                    "testo": "3. Difficoltà ad addormentarsi o a mantenere il sonno, oppure dormire troppo",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_4",
                    "testo": "4. Sensazione di stanchezza o di avere poca energia",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_5",
                    "testo": "5. Scarso appetito o mangiare troppo",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_6",
                    "testo": "6. Sentirsi male con sé stessi, sentirsi un fallimento, aver deluso la propria famiglia o se stessi",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_7",
                    "testo": "7. Difficoltà a concentrarsi su attività come leggere il giornale o guardare la televisione",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_8",
                    "testo": "8. Muoversi o parlare così lentamente che gli altri l'hanno notato, oppure il contrario: essere così irrequieti o agitati da muoversi molto più del solito",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "phq9_9",
                    "testo": "9. Pensieri di farsi del male o che sarebbe meglio essere morti",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                }
            ],
            "calcolo": "somma_semplice"
        }
    
    @staticmethod
    def _get_gad7() -> Dict[str, Any]:
        """GAD-7 - Generalized Anxiety Disorder Scale (7 domande)"""
        return {
            "nome": "GAD-7 (Generalized Anxiety Disorder)",
            "descrizione": "Scala per disturbo d'ansia generalizzato - 7 domande",
            "range": "0-21",
            "unita": "punti",
            "domande": [
                {
                    "id": "gad7_1",
                    "testo": "1. Sentirsi nervoso, ansioso o al limite",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_2",
                    "testo": "2. Non essere in grado di fermare o controllare la preoccupazione",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_3",
                    "testo": "3. Preoccuparsi troppo di cose diverse",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_4",
                    "testo": "4. Difficoltà a rilassarsi",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_5",
                    "testo": "5. Essere così irrequieti da avere difficoltà a stare seduti",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_6",
                    "testo": "6. Diventare facilmente turbati o irritabili",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                },
                {
                    "id": "gad7_7",
                    "testo": "7. Avere paura che possa accadere qualcosa di terribile",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Per diversi giorni (1)", "Più della metà dei giorni (2)", "Quasi ogni giorno (3)"],
                    "punteggi": [0, 1, 2, 3]
                }
            ],
            "calcolo": "somma_semplice"
        }
    
    @staticmethod
    def _get_fss() -> Dict[str, Any]:
        """FSS - Fatigue Severity Scale (9 domande)"""
        return {
            "nome": "FSS (Fatigue Severity Scale)",
            "descrizione": "Scala di gravità della fatica - 9 domande",
            "range": "0-63",
            "unita": "punti",
            "domande": [
                {
                    "id": "fss_1",
                    "testo": "1. La mia motivazione è più bassa quando sono affaticato",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_2",
                    "testo": "2. L'esercizio mi provoca affaticamento",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_3",
                    "testo": "3. Sono facilmente affaticato",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_4",
                    "testo": "4. L'affaticamento interferisce con le mie funzioni fisiche",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_5",
                    "testo": "5. L'affaticamento causa frequenti problemi per me",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_6",
                    "testo": "6. La mia affaticamento interferisce con il mio lavoro, la famiglia o la vita sociale",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_7",
                    "testo": "7. L'affaticamento è tra i miei tre sintomi più disabilitanti",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_8",
                    "testo": "8. L'affaticamento interferisce con il mio lavoro fisico",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                },
                {
                    "id": "fss_9",
                    "testo": "9. L'affaticamento interferisce con la mia capacità di portare a termine certi doveri che richiedono sforzo fisico",
                    "tipo": "selectbox",
                    "opzioni": ["Completamente in disaccordo (1)", "2", "3", "4", "5", "6", "Completamente d'accordo (7)"],
                    "punteggi": [1, 2, 3, 4, 5, 6, 7]
                }
            ],
            "calcolo": "somma_semplice"
        }
    
    @staticmethod
    def _get_hads() -> Dict[str, Any]:
        """HADS - Hospital Anxiety and Depression Scale (14 domande: 7 ansia + 7 depressione)"""
        return {
            "nome": "HADS (Hospital Anxiety and Depression Scale)",
            "descrizione": "Scala ansia e depressione - 14 domande (7 ansia + 7 depressione)",
            "range": "0-21 per sottoscala",
            "unita": "punti",
            "domande": [
                # ANSIA (dispari)
                {
                    "id": "hads_1",
                    "testo": "1. Mi sento teso o contratto",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_3",
                    "testo": "3. Ho la sensazione che stia per succedere qualcosa di terribile",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_5",
                    "testo": "5. Ho preoccupazioni che mi attraversano la mente",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_7",
                    "testo": "7. Posso stare seduto comodamente e sentirmi rilassato",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_9",
                    "testo": "9. Ho la sensazione di paura come se qualcosa dentro di me stesse per esplodere",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_11",
                    "testo": "11. Ho la sensazione di essere agitatissimo",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                {
                    "id": "hads_13",
                    "testo": "13. Improvvisamente mi sento in preda al panico",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Ansia"
                },
                # DEPRESSIONE (pari)
                {
                    "id": "hads_2",
                    "testo": "2. Provo ancora piacere per le cose che una volta mi piacevano",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_4",
                    "testo": "4. Riesco a ridere e a vedere il lato divertente delle cose",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_6",
                    "testo": "6. Mi sento allegro",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_8",
                    "testo": "8. Mi sento rallentato",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_10",
                    "testo": "10. Ho perso interesse per il mio aspetto",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Occasionalmente (1)", "Spesso (2)", "Quasi sempre (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_12",
                    "testo": "12. Guardo avanti con piacere alle cose",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                },
                {
                    "id": "hads_14",
                    "testo": "14. Riesco a divertirmi guardando un buon programma alla TV o leggendo o ascoltando la radio",
                    "tipo": "selectbox",
                    "opzioni": ["Quasi sempre (0)", "Spesso (1)", "Occasionalmente (2)", "Mai (3)"],  # Invertito
                    "punteggi": [0, 1, 2, 3],
                    "sottoscala": "Depressione"
                }
            ],
            "calcolo": "sottoscale",
            "sottoscale": {
                "Ansia": ["hads_1", "hads_3", "hads_5", "hads_7", "hads_9", "hads_11", "hads_13"],
                "Depressione": ["hads_2", "hads_4", "hads_6", "hads_8", "hads_10", "hads_12", "hads_14"]
            }
        }
    
    @staticmethod
    def _get_psqi() -> Dict[str, Any]:
        """PSQI - Pittsburgh Sleep Quality Index (19 domande, 7 componenti)"""
        return {
            "nome": "PSQI (Pittsburgh Sleep Quality Index)",
            "descrizione": "Indice di qualità del sonno - 19 domande (7 componenti)",
            "range": "0-21",
            "unita": "punti",
            "domande": [
                # Componente 1: Qualità Soggettiva del Sonno
                {
                    "id": "psqi_1",
                    "testo": "1. Durante il mese scorso, come valuti complessivamente la qualità del tuo sonno?",
                    "tipo": "selectbox",
                    "opzioni": ["Molto buona (0)", "Abbastanza buona (1)", "Abbastanza cattiva (2)", "Molto cattiva (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Qualità Soggettiva"
                },
                # Componente 2: Latency
                {
                    "id": "psqi_2",
                    "testo": "2. Durante il mese scorso, quanto tempo (in minuti) ti è servito per addormentarti?",
                    "tipo": "number_input",
                    "range_min": 0,
                    "range_max": 480,
                    "punteggio_formula": "lambda x: 0 if x <= 15 else (1 if x <= 30 else (2 if x <= 60 else 3))",
                    "componente": "Latency"
                },
                {
                    "id": "psqi_5a",
                    "testo": "3. Durante il mese scorso, quante volte hai avuto difficoltà ad addormentarti perché non riuscivi a dormire entro 30 minuti?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Latency"
                },
                # Componente 3: Durata
                {
                    "id": "psqi_4",
                    "testo": "4. Durante il mese scorso, quante ore dormivi effettivamente per notte?",
                    "tipo": "number_input",
                    "range_min": 0,
                    "range_max": 24,
                    "punteggio_formula": "lambda x: 0 if x >= 7 else (1 if x >= 6 else (2 if x >= 5 else 3))",
                    "componente": "Durata"
                },
                # Componente 4: Efficienza
                {
                    "id": "psqi_4_time",
                    "testo": "5. A che ora sei andato a letto? (es: 22:30)",
                    "tipo": "text_input",
                    "placeholder": "HH:MM",
                    "componente": "Efficienza"
                },
                {
                    "id": "psqi_4_wake",
                    "testo": "6. A che ora ti sei svegliato? (es: 07:00)",
                    "tipo": "text_input",
                    "placeholder": "HH:MM",
                    "componente": "Efficienza"
                },
                # Componente 5: Disturbi
                {
                    "id": "psqi_5b",
                    "testo": "7. Durante il mese scorso, quante volte ti sei svegliato nel mezzo della notte o nelle prime ore del mattino?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5c",
                    "testo": "8. Durante il mese scorso, quante volte hai avuto bisogno di andare in bagno durante la notte?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5d",
                    "testo": "9. Durante il mese scorso, quante volte hai avuto difficoltà a respirare durante la notte?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5e",
                    "testo": "10. Durante il mese scorso, quante volte hai tossito o russato forte durante la notte?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5f",
                    "testo": "11. Durante il mese scorso, quante volte hai avuto troppo freddo o troppo caldo durante la notte?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5g",
                    "testo": "12. Durante il mese scorso, quante volte hai avuto dolori durante la notte?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                {
                    "id": "psqi_5h",
                    "testo": "13. Durante il mese scorso, quante volte hai avuto altri motivi di disturbo durante il sonno?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disturbi"
                },
                # Componente 6: Uso Farmaci
                {
                    "id": "psqi_6",
                    "testo": "14. Durante il mese scorso, quante volte hai assunto farmaci per dormire (su prescrizione o da banco)?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Uso Farmaci"
                },
                # Componente 7: Disfunzione Diurna
                {
                    "id": "psqi_7",
                    "testo": "15. Durante il mese scorso, quante volte hai avuto difficoltà a restare sveglio durante la guida, i pasti o altre attività sociali?",
                    "tipo": "selectbox",
                    "opzioni": ["Mai (0)", "Meno di una volta a settimana (1)", "Una o due volte a settimana (2)", "Tre o più volte a settimana (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disfunzione Diurna"
                },
                {
                    "id": "psqi_8",
                    "testo": "16. Durante il mese scorso, quanto è stato difficile per te portare a termine le tue attività per mancanza di entusiasmo?",
                    "tipo": "selectbox",
                    "opzioni": ["Per niente (0)", "Un po' difficile (1)", "Abbastanza difficile (2)", "Molto difficile (3)"],
                    "punteggi": [0, 1, 2, 3],
                    "componente": "Disfunzione Diurna"
                }
            ],
            "calcolo": "componenti",
            "componenti": {
                "Qualità Soggettiva": ["psqi_1"],
                "Latency": ["psqi_2", "psqi_5a"],
                "Durata": ["psqi_4"],
                "Efficienza": ["psqi_4_time", "psqi_4_wake"],
                "Disturbi": ["psqi_5b", "psqi_5c", "psqi_5d", "psqi_5e", "psqi_5f", "psqi_5g", "psqi_5h"],
                "Uso Farmaci": ["psqi_6"],
                "Disfunzione Diurna": ["psqi_7", "psqi_8"]
            }
        }
    
    @staticmethod
    def _get_eq5d() -> Dict[str, Any]:
        """EQ-5D - EuroQol 5 Dimensions (5 domini + VAS)"""
        return {
            "nome": "EQ-5D",
            "descrizione": "Questionario sulla qualità della vita - 5 domini + VAS salute",
            "range": "Indice 0-1, VAS 0-100",
            "unita": "punti",
            "domande": [
                {
                    "id": "eq5d_mobilita",
                    "testo": "1. Mobilità: Non ho problemi a camminare / Ho qualche problema a camminare / Sono costretto a letto",
                    "tipo": "selectbox",
                    "opzioni": ["Nessun problema (1)", "Alcuni problemi (2)", "Impossibile (3)"],
                    "punteggi": [1, 2, 3],
                    "componente": "Mobilità"
                },
                {
                    "id": "eq5d_cura",
                    "testo": "2. Cura di sé: Non ho problemi con la cura personale / Ho qualche problema / Non sono in grado di lavarmi o vestirmi",
                    "tipo": "selectbox",
                    "opzioni": ["Nessun problema (1)", "Alcuni problemi (2)", "Impossibile (3)"],
                    "punteggi": [1, 2, 3],
                    "componente": "Cura di sé"
                },
                {
                    "id": "eq5d_attivita",
                    "testo": "3. Attività usuali (lavoro, studio, faccende domestiche, attività familiari o del tempo libero): Non ho problemi / Ho qualche problema / Non sono in grado di svolgerle",
                    "tipo": "selectbox",
                    "opzioni": ["Nessun problema (1)", "Alcuni problemi (2)", "Impossibile (3)"],
                    "punteggi": [1, 2, 3],
                    "componente": "Attività usuali"
                },
                {
                    "id": "eq5d_dolore",
                    "testo": "4. Dolore/Malessere: Non ho dolore o malessere / Ho dolore o malessere moderato / Ho dolore o malessere estremo",
                    "tipo": "selectbox",
                    "opzioni": ["Nessun problema (1)", "Moderato (2)", "Estremo (3)"],
                    "punteggi": [1, 2, 3],
                    "componente": "Dolore/Malessere"
                },
                {
                    "id": "eq5d_ansia",
                    "testo": "5. Ansia/Depressione: Non sono ansioso o depresso / Sono moderatamente ansioso o depresso / Sono estremamente ansioso o depresso",
                    "tipo": "selectbox",
                    "opzioni": ["Nessun problema (1)", "Moderato (2)", "Estremo (3)"],
                    "punteggi": [1, 2, 3],
                    "componente": "Ansia/Depressione"
                },
                {
                    "id": "eq5d_vas",
                    "testo": "6. Valutazione VAS Salute (0=peggiore immaginabile, 100=migliore immaginabile)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "VAS Salute"
                }
            ],
            "calcolo": "eq5d_index"
        }
    
    @staticmethod
    def _get_sf36() -> Dict[str, Any]:
        """SF-36 - Short Form 36 (36 domande, 8 domini)"""
        # Nota: SF-36 è molto complesso, implementerò una versione semplificata
        # con i domini principali
        return {
            "nome": "SF-36 (Short Form 36)",
            "descrizione": "Questionario sulla qualità della vita - 8 domini",
            "range": "0-100 per dominio",
            "unita": "punti",
            "domande": [
                # Funzione Fisica (PF) - Semplificato
                {
                    "id": "sf36_pf",
                    "testo": "Funzione Fisica (PF): Valutazione generale delle limitazioni fisiche (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "PF"
                },
                # Ruolo Fisico (RP)
                {
                    "id": "sf36_rp",
                    "testo": "Ruolo Fisico (RP): Limitazioni nelle attività quotidiane per problemi fisici (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "RP"
                },
                # Dolore Corporeo (BP)
                {
                    "id": "sf36_bp",
                    "testo": "Dolore Corporeo (BP): Intensità del dolore e suo impatto (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "BP"
                },
                # Salute Generale (GH)
                {
                    "id": "sf36_gh",
                    "testo": "Salute Generale (GH): Percezione della salute generale (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "GH"
                },
                # Vitalità (VT)
                {
                    "id": "sf36_vt",
                    "testo": "Vitalità (VT): Livello di energia e vitalità (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "VT"
                },
                # Funzione Sociale (SF)
                {
                    "id": "sf36_sf",
                    "testo": "Funzione Sociale (SF): Impatto dei problemi fisici/emotivi sulla vita sociale (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "SF"
                },
                # Ruolo Emotivo (RE)
                {
                    "id": "sf36_re",
                    "testo": "Ruolo Emotivo (RE): Limitazioni nelle attività per problemi emotivi (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "RE"
                },
                # Salute Mentale (MH)
                {
                    "id": "sf36_mh",
                    "testo": "Salute Mentale (MH): Benessere psicologico (ansia, depressione, controllo emotivo) (0-100)",
                    "tipo": "slider",
                    "range_min": 0,
                    "range_max": 100,
                    "step": 1,
                    "valore_default": 50,
                    "componente": "MH"
                }
            ],
            "calcolo": "domini_sf36"
        }
    
    # ============================================================================
    # CALCOLO PUNTEGGI
    # ============================================================================
    
    @staticmethod
    def _answer_number(answers: Dict[str, Any], domanda_id: str, default: float = 0.0) -> float:
        val = answers.get(domanda_id, default)
        if val is None or val == "":
            return float(default)
        if isinstance(val, (int, float)):
            return float(val)
        return float(EvaluationScales._extract_score_from_option(str(val)))

    @staticmethod
    def _calculate_checkin(answers: Dict[str, Any]) -> Dict[str, float]:
        """PHS (sale = meglio), VAS principale (+ eventuale media altri), proxy 0–3; carico 0–10."""
        phs = max(0.0, min(10.0, EvaluationScales._answer_number(answers, "checkin_phs", 5.0)))
        vas = max(0.0, min(10.0, EvaluationScales._answer_number(answers, "checkin_vas", 5.0)))
        vas_altri_vals = []
        for k, v in (answers or {}).items():
            ks = str(k or "")
            if ks.startswith("checkin_vas_") and ks != "checkin_vas":
                try:
                    vas_altri_vals.append(
                        max(0.0, min(10.0, float(EvaluationScales._answer_number(answers, ks, 0.0))))
                    )
                except Exception:
                    pass
        vas_altri = (
            round(sum(vas_altri_vals) / len(vas_altri_vals), 1) if vas_altri_vals else None
        )
        attivita = max(0.0, min(3.0, EvaluationScales._answer_number(answers, "checkin_attivita", 0.0)))
        sonno = max(0.0, min(3.0, EvaluationScales._answer_number(answers, "checkin_sonno", 0.0)))
        fatica = max(0.0, min(3.0, EvaluationScales._answer_number(answers, "checkin_fatica", 0.0)))
        tensione = max(0.0, min(3.0, EvaluationScales._answer_number(answers, "checkin_tensione", 0.0)))
        pgic = max(1.0, min(5.0, EvaluationScales._answer_number(answers, "checkin_pgic", 3.0)))
        proxy_0_10 = ((attivita + sonno + fatica + tensione) / 4.0) * (10.0 / 3.0)
        # Carico: VAS principale pesa di più; se ci sono altri sintomi, piccola media.
        vas_per_carico = vas
        if vas_altri is not None:
            vas_per_carico = (0.7 * vas) + (0.3 * float(vas_altri))
        carico = (0.40 * vas_per_carico) + (0.30 * (10.0 - phs)) + (0.30 * proxy_0_10)
        out = {
            "PHS": round(phs, 1),
            "VAS": round(vas, 1),
            "limitazione": round(attivita, 1),
            "sonno": round(sonno, 1),
            "fatica": round(fatica, 1),
            "tensione": round(tensione, 1),
            "cambiamento": round(pgic, 1),
            "carico": round(max(0.0, min(10.0, carico)), 1),
        }
        if vas_altri is not None:
            out["VAS_altri"] = vas_altri
        return out

    @staticmethod
    def _calculate_vas(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio VAS"""
        valore = answers.get("vas_valore", 0.0)
        return {"totale": float(valore)}
    
    @staticmethod
    def _extract_score_from_option(option_str: str, punteggi_list: List[int] = None) -> int:
        """Estrae il punteggio numerico da una stringa di opzione"""
        if isinstance(option_str, (int, float)):
            return int(option_str)
        if isinstance(option_str, str):
            # Cerca numero tra parentesi es: "Per niente (0)" -> 0
            import re
            match = re.search(r'\((\d+)\)', option_str)
            if match:
                return int(match.group(1))
            # Cerca numero all'inizio/fine
            match = re.search(r'\b(\d+)\b', option_str)
            if match:
                return int(match.group(1))
            # Se c'è una lista di punteggi, cerca l'indice
            if punteggi_list:
                # Tenta di trovare l'indice basato sulla posizione nella lista
                pass
        return 0
    
    @staticmethod
    def _calculate_phq9(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio PHQ-9"""
        totale = 0.0
        scale_def = EvaluationScales._get_phq9()
        domande = scale_def.get("domande", [])
        
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 0)
            punteggi = domanda.get("punteggi", [0, 1, 2, 3])
            
            if isinstance(val, str):
                # Trova l'indice dell'opzione selezionata
                opzioni = domanda.get("opzioni", [])
                try:
                    idx = opzioni.index(val)
                    score = punteggi[idx] if idx < len(punteggi) else 0
                except ValueError:
                    score = EvaluationScales._extract_score_from_option(val, punteggi)
            else:
                score = int(val) if isinstance(val, (int, float)) else 0
            
            totale += float(score)
        
        return {"totale": totale}
    
    @staticmethod
    def _calculate_gad7(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio GAD-7"""
        totale = 0.0
        scale_def = EvaluationScales._get_gad7()
        domande = scale_def.get("domande", [])
        
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 0)
            punteggi = domanda.get("punteggi", [0, 1, 2, 3])
            
            if isinstance(val, str):
                opzioni = domanda.get("opzioni", [])
                try:
                    idx = opzioni.index(val)
                    score = punteggi[idx] if idx < len(punteggi) else 0
                except ValueError:
                    score = EvaluationScales._extract_score_from_option(val, punteggi)
            else:
                score = int(val) if isinstance(val, (int, float)) else 0
            
            totale += float(score)
        
        return {"totale": totale}
    
    @staticmethod
    def _calculate_fss(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio FSS"""
        totale = 0.0
        scale_def = EvaluationScales._get_fss()
        domande = scale_def.get("domande", [])
        
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 1)
            punteggi = domanda.get("punteggi", [1, 2, 3, 4, 5, 6, 7])
            
            if isinstance(val, str):
                opzioni = domanda.get("opzioni", [])
                try:
                    idx = opzioni.index(val)
                    score = punteggi[idx] if idx < len(punteggi) else 1
                except ValueError:
                    score = EvaluationScales._extract_score_from_option(val, punteggi)
            else:
                score = int(val) if isinstance(val, (int, float)) else 1
            
            totale += float(score)
        
        return {"totale": totale, "media": totale / 9.0}
    
    @staticmethod
    def _calculate_hads(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio HADS (con sottoscale)"""
        scale_def = EvaluationScales._get_hads()
        domande = scale_def.get("domande", [])
        sottoscale = scale_def.get("sottoscale", {})
        
        ansia_totale = 0.0
        depressione_totale = 0.0
        
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 0)
            punteggi = domanda.get("punteggi", [0, 1, 2, 3])
            sottoscala = domanda.get("sottoscala", "")
            
            if isinstance(val, str):
                opzioni = domanda.get("opzioni", [])
                try:
                    idx = opzioni.index(val)
                    score = punteggi[idx] if idx < len(punteggi) else 0
                except ValueError:
                    score = EvaluationScales._extract_score_from_option(val, punteggi)
            else:
                score = int(val) if isinstance(val, (int, float)) else 0
            
            if sottoscala == "Ansia":
                ansia_totale += float(score)
            elif sottoscala == "Depressione":
                depressione_totale += float(score)
        
        return {
            "ansia": ansia_totale,
            "depressione": depressione_totale,
            "totale": ansia_totale + depressione_totale
        }
    
    @staticmethod
    def _calculate_psqi(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio PSQI (con 7 componenti)"""
        scale_def = EvaluationScales._get_psqi()
        domande = scale_def.get("domande", [])
        componenti = scale_def.get("componenti", {})
        
        # Mappa domanda -> punteggio
        punteggi_domande = {}
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 0)
            tipo_domanda = domanda.get("tipo", "")
            
            if tipo_domanda == "number_input":
                # Per latenza (psqi_2) e durata (psqi_4)
                punteggio_formula = domanda.get("punteggio_formula")
                if punteggio_formula and isinstance(val, (int, float)):
                    try:
                        # Esegui formula lambda
                        import re
                        # Estrai lambda dalla stringa
                        func = eval(punteggio_formula) if isinstance(punteggio_formula, str) else punteggio_formula
                        punteggio = func(val)
                        punteggi_domande[domanda_id] = punteggio
                    except:
                        punteggi_domande[domanda_id] = 0
                else:
                    punteggi_domande[domanda_id] = 0
            elif tipo_domanda == "selectbox":
                punteggi = domanda.get("punteggi", [0, 1, 2, 3])
                if isinstance(val, str):
                    opzioni = domanda.get("opzioni", [])
                    try:
                        idx = opzioni.index(val)
                        punteggio = punteggi[idx] if idx < len(punteggi) else 0
                    except ValueError:
                        punteggio = EvaluationScales._extract_score_from_option(val, punteggi)
                else:
                    punteggio = int(val) if isinstance(val, (int, float)) else 0
                punteggi_domande[domanda_id] = punteggio
            elif tipo_domanda == "text_input":
                # Per efficienza, calcola dalle ore (semplificato)
                punteggi_domande[domanda_id] = 0  # Da calcolare con componenti
        
        # Componente 1: Qualità Soggettiva
        comp1 = punteggi_domande.get("psqi_1", 0)
        
        # Componente 2: Latency (max tra psqi_2 e psqi_5a)
        latency_score = punteggi_domande.get("psqi_2", 0)
        latency_freq = punteggi_domande.get("psqi_5a", 0)
        comp2 = max(latency_score, latency_freq)
        
        # Componente 3: Durata
        comp3 = punteggi_domande.get("psqi_4", 0)
        
        # Componente 4: Efficienza (calcola da ore letto/sveglia se disponibili)
        comp4 = 0
        time_bed = answers.get("psqi_4_time", "")
        time_wake = answers.get("psqi_4_wake", "")
        if time_bed and time_wake:
            try:
                # Calcola efficienza semplificata
                comp4 = 0  # Placeholder, richiede calcolo preciso ore
            except:
                comp4 = 0
        
        # Componente 5: Disturbi (somma media dei 7 disturbi, max 3)
        disturbi_items = componenti.get("Disturbi", [])
        if disturbi_items:
            disturbo_sum = sum([punteggi_domande.get(item, 0) for item in disturbi_items])
            comp5 = min(3, int(disturbo_sum / len(disturbi_items) * 3))
        else:
            comp5 = 0
        
        # Componente 6: Uso Farmaci
        comp6 = punteggi_domande.get("psqi_6", 0)
        
        # Componente 7: Disfunzione Diurna (media dei due valori, max 3)
        diurna_items = componenti.get("Disfunzione Diurna", [])
        if diurna_items:
            diurna_sum = sum([punteggi_domande.get(item, 0) for item in diurna_items])
            comp7 = min(3, int(diurna_sum / len(diurna_items) * 3))
        else:
            comp7 = 0
        
        totale = comp1 + comp2 + comp3 + comp4 + comp5 + comp6 + comp7
        
        return {
            "componente_1_qualita": float(comp1),
            "componente_2_latency": float(comp2),
            "componente_3_durata": float(comp3),
            "componente_4_efficienza": float(comp4),
            "componente_5_disturbi": float(comp5),
            "componente_6_farmaci": float(comp6),
            "componente_7_diurna": float(comp7),
            "totale": float(totale)
        }
    
    @staticmethod
    def _calculate_eq5d(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio EQ-5D (indice + VAS)"""
        scale_def = EvaluationScales._get_eq5d()
        domande = scale_def.get("domande", [])
        
        # Estrai valori per ogni dominio
        valori_domini = {}
        for domanda in domande:
            domanda_id = domanda.get("id", "")
            val = answers.get(domanda_id, 1)
            punteggi = domanda.get("punteggi", [1, 2, 3])
            
            if domanda_id == "eq5d_vas":
                # VAS è uno slider
                if isinstance(val, (int, float)):
                    valori_domini["vas"] = float(val)
                else:
                    valori_domini["vas"] = 50.0
            else:
                # Domini sono selectbox
                if isinstance(val, str):
                    opzioni = domanda.get("opzioni", [])
                    try:
                        idx = opzioni.index(val)
                        valore = punteggi[idx] if idx < len(punteggi) else 1
                    except ValueError:
                        valore = EvaluationScales._extract_score_from_option(val, punteggi)
                else:
                    valore = int(val) if isinstance(val, (int, float)) else 1
                
                # Estrai nome dominio
                if "mobilita" in domanda_id:
                    valori_domini["mobilita"] = float(valore)
                elif "cura" in domanda_id:
                    valori_domini["cura"] = float(valore)
                elif "attivita" in domanda_id:
                    valori_domini["attivita"] = float(valore)
                elif "dolore" in domanda_id:
                    valori_domini["dolore"] = float(valore)
                elif "ansia" in domanda_id:
                    valori_domini["ansia"] = float(valore)
        
        mobilita = valori_domini.get("mobilita", 1.0)
        cura = valori_domini.get("cura", 1.0)
        attivita = valori_domini.get("attivita", 1.0)
        dolore = valori_domini.get("dolore", 1.0)
        ansia = valori_domini.get("ansia", 1.0)
        vas_salute = valori_domini.get("vas", 50.0)
        
        # Calcolo indice EQ-5D semplificato (in pratica si usa tabella di riferimento per paese)
        # Algoritmo semplificato: 1.0 = perfetta salute (1,1,1,1,1), -0.1 per ogni livello di problema
        indice = 1.0
        indice -= ((mobilita - 1.0) * 0.1)
        indice -= ((cura - 1.0) * 0.1)
        indice -= ((attivita - 1.0) * 0.1)
        indice -= ((dolore - 1.0) * 0.1)
        indice -= ((ansia - 1.0) * 0.1)
        indice = max(0.0, min(1.0, indice))  # Limitato tra 0 e 1
        
        return {
            "indice_eq5d": float(indice),
            "vas_salute": float(vas_salute),
            "mobilita": float(mobilita),
            "cura": float(cura),
            "attivita": float(attivita),
            "dolore": float(dolore),
            "ansia": float(ansia)
        }
    
    @staticmethod
    def _calculate_sf36(answers: Dict[str, Any]) -> Dict[str, float]:
        """Calcola punteggio SF-36 (8 domini)"""
        domini = ["pf", "rp", "bp", "gh", "vt", "sf", "re", "mh"]
        punteggi = {}
        totale = 0.0
        
        for dominio in domini:
            val = answers.get(f"sf36_{dominio}", 50.0)
            if isinstance(val, (int, float)):
                punteggi[dominio.upper()] = float(val)
                totale += float(val)
            else:
                punteggi[dominio.upper()] = 50.0
                totale += 50.0
        
        punteggi["totale"] = totale
        punteggi["media"] = totale / 8.0
        
        return punteggi
