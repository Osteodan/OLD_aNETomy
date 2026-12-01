import pandas as pd
import numpy as np
from datetime import datetime
import logging
from typing import Dict, List, Optional, Any, Tuple
from io import BytesIO

# Norme di riferimento per condizione (postura normale = baseline). Letteratura: adulti sani, valori in mm/mm²/mm/s.
# Per ogni condizione: (normale_max, moderato_max, elevato_min) o range (min, max) per normale.
NORMATIVE_PER_CONDIZIONE = {
    'Stabilometria': {
        'area_ellisse': {'normale': (0, 120), 'moderato': (120, 300), 'elevato': (300, float('inf'))},
        'sway_area': {'normale': (0, 150), 'moderato': (150, 350), 'elevato': (350, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 900), 'moderato': (900, 1800), 'elevato': (1800, float('inf'))},
        'velocita': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
        'velocita_ap': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'velocita_ll': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'x_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'y_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'x_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
        'y_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
    },
    'Romberg - Esame OA': {
        'area_ellisse': {'normale': (0, 120), 'moderato': (120, 300), 'elevato': (300, float('inf'))},
        'sway_area': {'normale': (0, 150), 'moderato': (150, 350), 'elevato': (350, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 900), 'moderato': (900, 1800), 'elevato': (1800, float('inf'))},
        'velocita': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
        'velocita_ap': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'velocita_ll': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'x_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'y_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'x_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
        'y_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
    },
    'Romberg - Esame OC': {
        'area_ellisse': {'normale': (0, 250), 'moderato': (250, 450), 'elevato': (450, float('inf'))},
        'sway_area': {'normale': (0, 250), 'moderato': (250, 450), 'elevato': (450, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 1200), 'moderato': (1200, 2200), 'elevato': (2200, float('inf'))},
        'velocita': {'normale': (0, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'velocita_ap': {'normale': (0, 7), 'moderato': (7, 14), 'elevato': (14, float('inf'))},
        'velocita_ll': {'normale': (0, 7), 'moderato': (7, 14), 'elevato': (14, float('inf'))},
        'x_medio': {'normale': (-10, 10), 'moderato': (10, 18), 'elevato': (18, float('inf'))},
        'y_medio': {'normale': (-10, 10), 'moderato': (10, 18), 'elevato': (18, float('inf'))},
        'x_dev_standard': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
        'y_dev_standard': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
    },
    'RP': {
        'area_ellisse': {'normale': (0, 120), 'moderato': (120, 300), 'elevato': (300, float('inf'))},
        'sway_area': {'normale': (0, 150), 'moderato': (150, 350), 'elevato': (350, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 900), 'moderato': (900, 1800), 'elevato': (1800, float('inf'))},
        'velocita': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
        'velocita_ap': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'velocita_ll': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'x_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'y_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'x_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
        'y_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
    },
    'OCA': {
        'area_ellisse': {'normale': (0, 120), 'moderato': (120, 300), 'elevato': (300, float('inf'))},
        'sway_area': {'normale': (0, 150), 'moderato': (150, 350), 'elevato': (350, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 900), 'moderato': (900, 1800), 'elevato': (1800, float('inf'))},
        'velocita': {'normale': (0, 6), 'moderato': (6, 12), 'elevato': (12, float('inf'))},
        'velocita_ap': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'velocita_ll': {'normale': (0, 5), 'moderato': (5, 12), 'elevato': (12, float('inf'))},
        'x_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'y_medio': {'normale': (-8, 8), 'moderato': (8, 15), 'elevato': (15, float('inf'))},
        'x_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
        'y_dev_standard': {'normale': (0, 5), 'moderato': (5, 10), 'elevato': (10, float('inf'))},
    },
    'Monopodalica': {
        'area_ellisse': {'normale': (0, 400), 'moderato': (400, 800), 'elevato': (800, float('inf'))},
        'sway_area': {'normale': (0, 450), 'moderato': (450, 900), 'elevato': (900, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 2500), 'moderato': (2500, 5000), 'elevato': (5000, float('inf'))},
        'velocita': {'normale': (0, 15), 'moderato': (15, 28), 'elevato': (28, float('inf'))},
        'velocita_ap': {'normale': (0, 12), 'moderato': (12, 24), 'elevato': (24, float('inf'))},
        'velocita_ll': {'normale': (0, 12), 'moderato': (12, 24), 'elevato': (24, float('inf'))},
        'x_medio': {'normale': (-25, 25), 'moderato': (25, 50), 'elevato': (50, float('inf'))},
        'y_medio': {'normale': (-25, 25), 'moderato': (25, 50), 'elevato': (50, float('inf'))},
        'x_dev_standard': {'normale': (0, 12), 'moderato': (12, 25), 'elevato': (25, float('inf'))},
        'y_dev_standard': {'normale': (0, 12), 'moderato': (12, 25), 'elevato': (25, float('inf'))},
    },
    'Tandem': {
        'area_ellisse': {'normale': (0, 200), 'moderato': (200, 450), 'elevato': (450, float('inf'))},
        'sway_area': {'normale': (0, 220), 'moderato': (220, 500), 'elevato': (500, float('inf'))},
        'lunghezza_gomitolo': {'normale': (0, 1500), 'moderato': (1500, 3000), 'elevato': (3000, float('inf'))},
        'velocita': {'normale': (0, 10), 'moderato': (10, 20), 'elevato': (20, float('inf'))},
        'velocita_ap': {'normale': (0, 8), 'moderato': (8, 16), 'elevato': (16, float('inf'))},
        'velocita_ll': {'normale': (0, 8), 'moderato': (8, 16), 'elevato': (16, float('inf'))},
        'x_medio': {'normale': (-12, 12), 'moderato': (12, 22), 'elevato': (22, float('inf'))},
        'y_medio': {'normale': (-12, 12), 'moderato': (12, 22), 'elevato': (22, float('inf'))},
        'x_dev_standard': {'normale': (0, 7), 'moderato': (7, 14), 'elevato': (14, float('inf'))},
        'y_dev_standard': {'normale': (0, 7), 'moderato': (7, 14), 'elevato': (14, float('inf'))},
    },
}

# Variazione attesa RP → OCA in soggetti sani (BMC Occup Med 2021): sway riduzione, pressione avampiede aumento
VARIAZIONE_ATTESA_RP_OCA = {
    'sway_frontale_mm': -0.67,
    'sway_sagittale_mm': -0.33,
    'pressione_avampiede_sx_perc': 0.33,
    'pressione_avampiede_totale_perc': 0.67,
}

# Set di test (protocolli) da somministrare al paziente
PROTOCOLLI_STABILOMETRIA = [
    {
        'id': 'abituale_visivo_occlusale',
        'nome': 'Protocollo abituale (visivo + occlusale)',
        'descrizione': 'Valuta funzione visiva (Romberg OA/OC) e componente occlusale (RP, OCA).',
        'condizioni': ['Romberg - Esame OA', 'Romberg - Esame OC', 'RP', 'OCA'],
    },
    {
        'id': 'solo_romberg',
        'nome': 'Solo Romberg (funzione visiva)',
        'descrizione': 'Solo test Romberg: occhi aperti e occhi chiusi.',
        'condizioni': ['Romberg - Esame OA', 'Romberg - Esame OC'],
    },
    {
        'id': 'solo_occlusale',
        'nome': 'Solo occlusale (RP / OCA)',
        'descrizione': 'Rest position e occlusione centrica abituale.',
        'condizioni': ['RP', 'OCA'],
    },
    {
        'id': 'estensivo',
        'nome': 'Protocollo estensivo',
        'descrizione': 'Romberg, occlusale e monopodalica.',
        'condizioni': ['Romberg - Esame OA', 'Romberg - Esame OC', 'RP', 'OCA', 'Monopodalica'],
    },
]

class StabilometriaModel:
    def __init__(self, db):
        self.db = db
        self.logger = logging.getLogger(__name__)

    def _debug_print(self, message: str) -> None:
        """No-op: lascia eventuali call site senza stampare in console."""
        return
    
    def carica_da_csv(self, file_path, paziente_id: str, operatore: str = None) -> Dict:
        """
        Carica e salva i dati stabilometrici da file CSV nel database
        VERSIONE SEMPLIFICATA E ROBUSTA
        """
        try:
            self._debug_print(f"DEBUG carica_da_csv: Inizio - Paziente: {paziente_id}")
            
            # PRIMA PULISCI IL FILE
            file_pulito = self._pulisci_file_stabilometria(file_path)
            
            if file_pulito is None:
                return {"errore": "Impossibile pulire il file"}
            
            # LEGGI IL FILE PULITO
            file_pulito.seek(0)
            
            # Leggi come testo per debug
            raw_content = file_pulito.read()
            file_pulito.seek(0)
            
            try:
                content_decoded = raw_content.decode('latin-1')
            except:
                content_decoded = raw_content.decode('utf-8', errors='replace')
            
            self._debug_print("DEBUG: Contenuto file pulito (prime 1000 caratteri):")
            self._debug_print(content_decoded[:1000])
            
            # Leggi il CSV
            df = pd.read_csv(
                file_pulito, 
                delimiter=';',
                decimal=',',
                encoding='latin-1',
                engine='python',
                na_values=['-1,#IND00', '#DIV/0!', '#VALORE!', 'NaN', 'NULL', 'NA', '']
            )
            
            self._debug_print(f"DEBUG: DataFrame letto - Shape: {df.shape}")
            self._debug_print(f"DEBUG: Colonne: {list(df.columns)}")
            
            if df.empty:
                return {"errore": "File vuoto dopo la pulizia"}
            
            # APPLICA PULIZIA AVANZATA DEL DATAFRAME
            df_pulito = self._pulisci_dataframe_stabilometria(df)
            
            # VERIFICA COLONNE ESSENZIALI
            colonne_trovate = list(df_pulito.columns)
            self._debug_print(f"DEBUG: Colonne dopo pulizia: {colonne_trovate}")
            
            # Cerca colonne essenziali
            has_data = any('data' in col.lower() for col in colonne_trovate)
            has_x = any('x_medio' in col.lower() for col in colonne_trovate)
            has_y = any('y_medio' in col.lower() for col in colonne_trovate)
            
            self._debug_print(f"DEBUG: Data: {has_data}, X: {has_x}, Y: {has_y}")
            
            if not has_data or not has_x or not has_y:
                return {"errore": f"Colonne stabilometriche essenziali mancanti. Colonne disponibili: {colonne_trovate}"}
            
            # Salva nel database
            nome_file = file_path.name if hasattr(file_path, 'name') else "file_stabilometria.csv"
            risultato_salvataggio = self._salva_sessione_completa(paziente_id, df_pulito, operatore, nome_file)
            
            if 'errore' in risultato_salvataggio:
                return risultato_salvataggio
            
            out = {
                "successo": True,
                "sessione_id": risultato_salvataggio["sessione_id"],
                "dataframe": df_pulito,
                "n_righe": len(df_pulito),
                "n_parametri": len(df_pulito.columns),
                "parametri_disponibili": list(df_pulito.columns)
            }
            if risultato_salvataggio.get("sessioni_creati"):
                out["sessioni_creati"] = risultato_salvataggio["sessioni_creati"]
            return out
            
        except Exception as e:
            error_msg = f"Errore caricamento CSV: {str(e)}"
            self.logger.error(error_msg)
            self._debug_print(f"DEBUG: {error_msg}")
            return {"errore": error_msg}
    
    def carica_da_dataframe(self, df, paziente_id: str, operatore: str = None, nome_file: str = "dataframe") -> Dict:
        """
        Carica e salva i dati stabilometrici direttamente da DataFrame
        """
        try:
            self._debug_print(f"DEBUG carica_da_dataframe: Inizio - Shape: {df.shape}")
            
            if df.empty:
                return {"errore": "DataFrame vuoto"}
            
            # APPLICA PULIZIA AL DATAFRAME
            df_pulito = self._pulisci_dataframe_stabilometria(df)
            self._debug_print(f"DEBUG: Dati puliti - Shape: {df_pulito.shape}")
            
            # Salva nel database
            risultato_salvataggio = self._salva_sessione_completa(paziente_id, df_pulito, operatore, nome_file)
            
            if 'errore' in risultato_salvataggio:
                return risultato_salvataggio
            
            return {
                "successo": True,
                "sessione_id": risultato_salvataggio["sessione_id"],
                "dataframe": df_pulito,
                "n_righe": len(df_pulito),
                "n_parametri": len(df_pulito.columns)
            }
            
        except Exception as e:
            error_msg = f"Errore nel salvataggio: {str(e)}"
            self._debug_print(f"DEBUG: {error_msg}")
            return {"errore": error_msg}
    
    def _pulisci_file_stabilometria(self, uploaded_file):
        """Pulisce il file CSV prima della lettura - rimuove righe problematiche"""
        try:
            uploaded_file.seek(0)
            raw_content = uploaded_file.read()
            
            # Decodifica
            try:
                content_decoded = raw_content.decode('latin-1')
            except:
                content_decoded = raw_content.decode('utf-8', errors='replace')
            
            # Dividi in righe
            lines = content_decoded.split('\n')
            
            self._debug_print(f"Pulizia file: {len(lines)} righe trovate")
            
            # FILTRA RIGHE VALIDE
            righe_pulite = []
            intestazione_trovata = False
            
            for i, line in enumerate(lines):
                line = line.strip()
                
                # Salta righe vuote
                if not line:
                    continue
                    
                # Salta righe di metadati
                if any(meta in line for meta in [
                    'Esportazione esami strumentali', 
                    'Esportazione esami',
                    'File esportato il',
                    'Generated on'
                ]):
                    self._debug_print(f"Saltata riga metadati: {line[:50]}...")
                    continue
                
                # Cerca la riga di intestazione
                if 'Data;' in line and 'Tipo analisi;' in line and 'Paziente;' in line:
                    self._debug_print(f"Trovata intestazione alla riga {i+1}")
                    intestazione_trovata = True
                    righe_pulite.append(line)
                    continue
                
                # Se non abbiamo ancora trovato l'intestazione, salta tutte le righe
                if not intestazione_trovata:
                    continue
                
                # Dopo l'intestazione, mantieni solo righe con dati (almeno 3 colonne)
                if line.count(';') >= 3:
                    righe_pulite.append(line)
            
            if not intestazione_trovata:
                self._debug_print("Intestazione non trovata nel file")
                return uploaded_file  # Ritorna file originale come fallback
            
            self._debug_print(f"File pulito: {len(righe_pulite)} righe valide")
            
            # Ricrea il contenuto pulito
            contenuto_pulito = '\n'.join(righe_pulite)
            
            # Crea un nuovo file in memoria con i dati puliti
            file_pulito = BytesIO(contenuto_pulito.encode('latin-1'))
            file_pulito.name = uploaded_file.name
            
            return file_pulito
            
        except Exception as e:
            self._debug_print(f"Errore nella pulizia del file: {str(e)}")
            return uploaded_file
    
    def _pulisci_dataframe_stabilometria(self, df):
        """Pulizia avanzata del dataframe di stabilometria"""
        
        df_clean = df.copy()
        
        # 1. RINOMINA COLONNE PER CONSISTENZA
        colonne_standard = {
            'Data': 'data',
            'Tipo analisi': 'tipo_analisi', 
            'Paziente': 'paziente',
            'Durata esame': 'durata_esame_secondi',
            'X medio': 'x_medio',
            'X medio Sx': 'x_medio_sx',
            'X medio Dx': 'x_medio_dx',
            'Y medio': 'y_medio',
            'Y medio Sx': 'y_medio_sx', 
            'Y medio Dx': 'y_medio_dx',
            'X Dev. Standard': 'x_dev_standard',
            'X Dev. Standard Sx': 'x_dev_standard_sx',
            'X Dev. Standard Dx': 'x_dev_standard_dx',
            'Y Dev. Standard': 'y_dev_standard',
            'Y Dev. Standard Sx': 'y_dev_standard_sx',
            'Y Dev. Standard Dx': 'y_dev_standard_dx',
            'Lunghezza gomitolo': 'lunghezza_gomitolo',
            'Lunghezza gomitolo Sx': 'lunghezza_gomitolo_sx',
            'Lunghezza gomitolo Dx': 'lunghezza_gomitolo_dx',
            'Area ellisse': 'area_ellisse',
            'Area ellisse Sx': 'area_ellisse_sx',
            'Area ellisse Dx': 'area_ellisse_dx',
            'Velocità': 'velocita',
            'Velocità Sx': 'velocita_sx',
            'Velocità Dx': 'velocita_dx',
            'Velocità LL': 'velocita_ll',
            'Velocità AP': 'velocita_ap',
            'Carico percentuale Sx': 'carico_percentuale_sx',
            'Carico percentuale Dx': 'carico_percentuale_dx',
            'Sway area': 'sway_area'
        }
        
        # Rinomina le colonne che esistono nel dataframe
        colonne_esistenti = {}
        for vecchio, nuovo in colonne_standard.items():
            if vecchio in df_clean.columns:
                colonne_esistenti[vecchio] = nuovo
        
        df_clean = df_clean.rename(columns=colonne_esistenti)
        
        # 2. CONVERSIONE DATA
        if 'data' in df_clean.columns:
            try:
                df_clean['data'] = pd.to_datetime(df_clean['data'], format='%d/%m/%Y', errors='coerce')
            except Exception as e:
                self._debug_print(f"Errore conversione date: {e}")
        
        # 3. GESTIONE VALORI PROBLEMATICI (NON convertire in numerico le colonne testuali tipo_analisi/paziente)
        valori_problematici = ['-1,#IND00', '#DIV/0!', '#VALORE!', 'NaN', 'NULL', 'NA', '']
        colonne_testuali = {'tipo_analisi', 'paziente'}  # valori come "Romberg - Esame OA", "Monopodalica" vanno preservati
        
        for col in df_clean.columns:
            if col in colonne_testuali:
                # Solo sostituzione valori problematici, nessuna conversione numerica
                if df_clean[col].dtype == 'object':
                    df_clean[col] = df_clean[col].astype(str).str.strip().replace('', np.nan)
                    df_clean[col] = df_clean[col].replace(valori_problematici, np.nan)
                continue
            if df_clean[col].dtype == 'object':
                # Sostituisci valori problematici con NaN
                df_clean[col] = df_clean[col].replace(valori_problematici, np.nan)
                # Prova a convertire in numerico
                try:
                    df_clean[col] = pd.to_numeric(df_clean[col], errors='coerce')
                except Exception:
                    try:
                        df_clean[col] = df_clean[col].astype(str).str.replace(',', '.').replace('', np.nan)
                        df_clean[col] = pd.to_numeric(df_clean[col], errors='coerce')
                    except Exception:
                        pass
        
        # 4. RIMUOVI RIGHE VUOTE
        df_clean = df_clean.dropna(how='all')
        
        # 5. RIEMPI VALORI MANCANTI CON 0 PER COLONNE NUMERICHE
        colonne_numeriche = df_clean.select_dtypes(include=[np.number]).columns
        df_clean[colonne_numeriche] = df_clean[colonne_numeriche].fillna(0)
        
        self._debug_print(f"Pulizia completata: {len(df_clean)} righe valide, {len(df_clean.columns)} colonne")
        
        return df_clean
    
    def _salva_sessione_completa(self, paziente_id: str, df: pd.DataFrame, operatore: str, file_origine: str) -> Dict:
        """Salva una o più sessioni nel database. Se il CSV ha colonna 'tipo_analisi', crea una sessione per ogni condizione posturale (Romberg, Monopodalica, Tandem, ecc.)."""
        try:
            self._debug_print("DEBUG _salva_sessione_completa: INIZIO")
            self._debug_print(f"DEBUG: Paziente ID: {paziente_id}, Shape: {df.shape}")
            
            # Data acquisizione (dalla colonna 'data' o oggi)
            data_acquisizione = None
            if 'data' in df.columns:
                date_valide = df['data'].dropna()
                if len(date_valide) > 0:
                    data_acquisizione = date_valide.iloc[0]
                    if hasattr(data_acquisizione, 'date'):
                        data_acquisizione = data_acquisizione.date()
                    elif isinstance(data_acquisizione, str):
                        try:
                            data_acquisizione = datetime.strptime(data_acquisizione, '%Y-%m-%d').date()
                        except Exception:
                            try:
                                data_acquisizione = datetime.strptime(data_acquisizione, '%d/%m/%Y').date()
                            except Exception:
                                pass
            if data_acquisizione is None or pd.isna(data_acquisizione):
                data_acquisizione = datetime.now().date()
            if hasattr(data_acquisizione, 'date'):
                data_acquisizione = data_acquisizione.date()
            
            import time
            timestamp = int(time.time() * 1000)
            file_origine_univoco = f"{file_origine}_{timestamp}"
            
            # Suddivisione per tipo di analisi (condizione posturale): una sessione per tipo
            sessioni_da_salvare = []  # [(df_tipo, tipo_analisi_str), ...]
            if 'tipo_analisi' in df.columns:
                # Normalizza: stringa, strip, valori unici
                tipi = df['tipo_analisi'].astype(str).str.strip().replace('', np.nan).dropna().unique()
                tipi = [str(t).strip() for t in tipi if str(t).strip()]
                if not tipi:
                    tipi = ['Stabilometria']
                for tipo in tipi:
                    mask = df['tipo_analisi'].astype(str).str.strip() == tipo
                    df_tipo = df.loc[mask].drop(columns=['tipo_analisi'], errors='ignore').copy()
                    if not df_tipo.empty:
                        sessioni_da_salvare.append((df_tipo, tipo))
                if not sessioni_da_salvare:
                    sessioni_da_salvare = [(df.drop(columns=['tipo_analisi'], errors='ignore'), 'Stabilometria')]
            else:
                sessioni_da_salvare = [(df, 'Stabilometria')]
            
            primo_sessione_id = None
            sessioni_creati = []
            parametri_salvati_tot = 0
            
            for df_tipo, tipo_analisi in sessioni_da_salvare:
                file_orig_tipo = f"{file_origine_univoco}_{tipo_analisi}" if len(sessioni_da_salvare) > 1 else file_origine_univoco
                sessione_id = self.db.salva_sessione_stabilometria(
                    paziente_id=paziente_id,
                    data_acquisizione=data_acquisizione,
                    data_sessione=data_acquisizione,
                    operatore=operatore,
                    file_origine=file_orig_tipo,
                    n_parametri=len(df_tipo.columns),
                    n_campioni=len(df_tipo),
                    tipo_analisi=tipo_analisi
                )
                if not sessione_id:
                    return {"errore": f"Impossibile salvare la sessione per tipo '{tipo_analisi}'"}
                if primo_sessione_id is None:
                    primo_sessione_id = sessione_id
                sessioni_creati.append((sessione_id, tipo_analisi))
                
                parametri_da_salvare = self._prepara_parametri_per_salvataggio(df_tipo)
                if parametri_da_salvare:
                    n = self.db.salva_parametri_stabilometria(sessione_id, parametri_da_salvare)
                    parametri_salvati_tot += n
                
                analisi_completa = self.analisi_completa(df_tipo, tipo_analisi=tipo_analisi)
                if 'errore' not in analisi_completa:
                    analisi_completa['tipo_analisi'] = tipo_analisi
                    stat = analisi_completa.get('analisi_statistica') or {}
                    area_media = (stat.get('area_ellisse') or stat.get('Area ellisse') or {}).get('media')
                    vel_media = (stat.get('velocita') or stat.get('Velocità') or {}).get('media')
                    lg_media = (stat.get('lunghezza_gomitolo') or stat.get('Lunghezza gomitolo') or {}).get('media')
                    analisi_id = self.db.salva_analisi_stabilometria(
                        sessione_id=sessione_id,
                        profilo_clinico=analisi_completa['classificazione_clinica']['profilo'],
                        livello_stabilita=analisi_completa['analisi_stabilita']['livello'],
                        bilanciamento=analisi_completa['analisi_simmetria']['bilanciamento'],
                        punteggio_stabilita=analisi_completa['analisi_stabilita']['punteggio'],
                        differenza_carico_percentuale=analisi_completa['analisi_simmetria']['differenza_percentuale'],
                        area_oscillazione_media=area_media,
                        velocita_oscillazione_media=vel_media,
                        lunghezza_gomitolo_media=lg_media
                    )
                    if analisi_id:
                        racc = self._prepara_raccomandazioni_per_salvataggio(analisi_completa['raccomandazioni_cliniche'])
                        self.db.salva_raccomandazioni_stabilometria(analisi_id, racc)
                    import json
                    self.db.update_risultato_completo_analisi_stabilometria(sessione_id, json.dumps(analisi_completa, default=str))
            
            return {
                "successo": True,
                "sessione_id": primo_sessione_id,
                "sessioni_creati": sessioni_creati,
                "parametri_salvati": parametri_salvati_tot,
                "data_acquisizione": data_acquisizione.isoformat() if hasattr(data_acquisizione, 'isoformat') else str(data_acquisizione)
            }
            
        except Exception as e:
            self.logger.error(f"Errore salvataggio sessione: {e}")
            import traceback
            self._debug_print(f"DEBUG: {traceback.format_exc()}")
            return {"errore": str(e)}
    
    def _prepara_parametri_per_salvataggio(self, df: pd.DataFrame) -> List[Dict]:
        """Prepara i parametri per il salvataggio"""
        parametri = []
        
        # MAPPA COLONNE -> TIPI PARAMETRO
        mappa_tipi = {
            'medio': ['x_medio', 'y_medio', 'x_medio_sx', 'x_medio_dx', 'y_medio_sx', 'y_medio_dx'],
            'deviazione': ['x_dev_standard', 'y_dev_standard', 'x_dev_standard_sx', 'x_dev_standard_dx'],
            'area': ['area_ellisse', 'area_ellisse_sx', 'area_ellisse_dx', 'sway_area'],
            'velocita': ['velocita', 'velocita_sx', 'velocita_dx', 'velocita_ll', 'velocita_ap'],
            'carico': ['carico_percentuale_sx', 'carico_percentuale_dx'],
            'lunghezza': ['lunghezza_gomitolo', 'lunghezza_gomitolo_sx', 'lunghezza_gomitolo_dx']
        }
        
        colonne_numeriche = df.select_dtypes(include=[np.number]).columns
        
        for colonna in colonne_numeriche:
            try:
                valori = df[colonna].dropna()
                if len(valori) > 0:
                    # Calcola valore medio
                    valore_medio = valori.mean()
                    
                    # Determina il tipo
                    tipo_parametro = 'base'
                    for tipo, parametri_lista in mappa_tipi.items():
                        if colonna in parametri_lista:
                            tipo_parametro = tipo
                            break
                    
                    # Determina unità
                    unita = self._determina_unita_parametro(colonna)
                    
                    parametri.append({
                        'nome': colonna,
                        'valore': float(valore_medio),
                        'unita': unita,
                        'tipo': tipo_parametro
                    })
                    
            except Exception as e:
                self._debug_print(f"Errore elaborazione colonna '{colonna}': {e}")
        
        return parametri
    
    def _determina_unita_parametro(self, nome_parametro: str) -> str:
        """Determina l'unità di misura del parametro"""
        nome_lower = nome_parametro.lower()
        
        if any(term in nome_lower for term in ['medio', 'dev_standard', 'lunghezza', 'sway']):
            return 'mm'
        elif 'area' in nome_lower:
            return 'mm²'
        elif any(term in nome_lower for term in ['velocita', 'accelerazione']):
            return 'mm/s'
        elif 'carico_percentuale' in nome_lower:
            return '%'
        elif 'pressione' in nome_lower:
            return 'N/cm²'
        elif 'durata' in nome_lower:
            return 'secondi'
        else:
            return 'unità'
    
    def _prepara_raccomandazioni_per_salvataggio(self, raccomandazioni: List[str]) -> List[Dict]:
        """Prepara le raccomandazioni per il salvataggio"""
        raccomandazioni_preparate = []
        
        for raccomandazione in raccomandazioni:
            # Determina tipo e priorità
            tipo, priorita = self._classifica_raccomandazione(raccomandazione)
            
            raccomandazioni_preparate.append({
                'testo': raccomandazione,
                'tipo': tipo,
                'priorita': priorita
            })
        
        return raccomandazioni_preparate
    
    def _classifica_raccomandazione(self, raccomandazione: str) -> tuple:
        """Classifica il tipo e la priorità di una raccomandazione"""
        if raccomandazione.startswith("🔴"):
            return ('valutazione', 1)
        elif raccomandazione.startswith("🟡"):
            return ('esercizio', 2)
        elif raccomandazione.startswith("✅"):
            return ('monitoraggio', 3)
        else:
            return ('generale', 2)
    
    # METODI DI ANALISI CLINICA (mantieni quelli esistenti)
    def analisi_completa(self, df, tipo_analisi: Optional[str] = None):
        """Esegue l'analisi completa dei dati stabilometrici. tipo_analisi opzionale per norme per condizione."""
        try:
            # Analisi statistica
            statistica = self._calcola_statistiche_descrittive(df)
            
            # Analisi stabilità (usa statistica e norme per condizione se tipo_analisi fornito)
            stabilita = self._analizza_stabilita_posturale(df, statistica=statistica, tipo_analisi=tipo_analisi)
            
            # Analisi simmetria
            simmetria = self._analizza_simmetria_carico(df)
            
            # Classificazione clinica
            classificazione = self._classifica_profilo_clinico(statistica, stabilita, simmetria)
            
            # Raccomandazioni
            raccomandazioni = self._genera_raccomandazioni_cliniche(classificazione, statistica, simmetria)
            
            return {
                "analisi_statistica": statistica,
                "analisi_stabilita": stabilita,
                "analisi_simmetria": simmetria,
                "classificazione_clinica": classificazione,
                "raccomandazioni_cliniche": raccomandazioni,
                "parametri_analizzati": list(statistica.keys()),
                "n_sessioni_analizzate": len(df)
            }
            
        except Exception as e:
            self.logger.error(f"Errore analisi completa: {e}")
            return {"errore": f"Errore nell'analisi: {str(e)}"}
    
    def _calcola_statistiche_descrittive(self, df):
        """Calcola statistiche descrittive per tutti i parametri numerici"""
        statistica = {}
        colonne_numeriche = df.select_dtypes(include=[np.number]).columns
        
        parametri_interesse = [
            'x_medio', 'y_medio', 'x_dev_standard', 'y_dev_standard',
            'lunghezza_gomitolo', 'area_ellisse', 'velocita',
            'carico_percentuale_sx', 'carico_percentuale_dx',
            'sway_area', 'velocita_ap', 'velocita_ll'
        ]
        
        for parametro in parametri_interesse:
            if parametro in colonne_numeriche:
                # ✅ CORREZIONE: Filtra valori anomali
                valori = df[parametro].dropna()
                
                # Rimuovi outlier estremi (valori negativi o troppo grandi)
                valori = valori[(valori >= 0) & (valori <= 10000)]  # Adjust range as needed
                
                if len(valori) > 0:
                    statistica[parametro] = {
                        'media': float(valori.mean()),
                        'deviazione_standard': float(valori.std()),
                        'minimo': float(valori.min()),
                        'massimo': float(valori.max()),
                        'mediana': float(valori.median()),
                        'n_campioni': int(len(valori))
                    }
        
        return statistica
    
    def _analizza_stabilita_posturale(self, df, statistica=None, tipo_analisi: Optional[str] = None):
        """Analizza la stabilità posturale. Usa norme per condizione se tipo_analisi fornito."""
        stabilita = {
            'livello': 'Normale',
            'punteggio': 0,
            'indicatori': []
        }
        valori_riferimento = self.get_norme_condizione(tipo_analisi or 'Stabilometria')
        punteggio_totale = 0
        indicatori = []
        # Preferisci statistica (stessi dati del radar) così classificazione e grafico sono coerenti
        if statistica:
            for parametro, range_valori in valori_riferimento.items():
                if parametro not in statistica:
                    continue
                valore_medio = statistica[parametro].get('media')
                if valore_medio is None:
                    continue
                valore_medio = float(valore_medio)
                if parametro in ('x_medio', 'y_medio'):
                    abs_val = abs(valore_medio)
                    if abs_val <= range_valori['normale'][1]:
                        punteggio, livello = 0, 'Normale'
                    elif abs_val <= range_valori['moderato'][1]:
                        punteggio, livello = 1, 'Moderato'
                    else:
                        punteggio, livello = 2, 'Elevato'
                else:
                    if valore_medio <= range_valori['normale'][1]:
                        punteggio, livello = 0, 'Normale'
                    elif valore_medio <= range_valori['moderato'][1]:
                        punteggio, livello = 1, 'Moderato'
                    else:
                        punteggio, livello = 2, 'Elevato'
                punteggio_totale += punteggio
                indicatori.append({'parametro': parametro, 'valore': valore_medio, 'livello': livello, 'punteggio': punteggio})
        else:
            for parametro, range_valori in valori_riferimento.items():
                if parametro not in df.columns:
                    continue
                valore_medio = float(df[parametro].mean())
                if parametro in ('x_medio', 'y_medio'):
                    abs_val = abs(valore_medio)
                    if abs_val <= range_valori['normale'][1]:
                        punteggio, livello = 0, 'Normale'
                    elif abs_val <= range_valori['moderato'][1]:
                        punteggio, livello = 1, 'Moderato'
                    else:
                        punteggio, livello = 2, 'Elevato'
                else:
                    if valore_medio <= range_valori['normale'][1]:
                        punteggio, livello = 0, 'Normale'
                    elif valore_medio <= range_valori['moderato'][1]:
                        punteggio, livello = 1, 'Moderato'
                    else:
                        punteggio, livello = 2, 'Elevato'
                punteggio_totale += punteggio
                indicatori.append({'parametro': parametro, 'valore': valore_medio, 'livello': livello, 'punteggio': punteggio})
        # Soglie: pochi parametri fuori norma = buona; diversi = moderata; molti = compromessa
        if punteggio_totale <= 3:
            livello_complessivo = 'Buona stabilità'
        elif punteggio_totale <= 7:
            livello_complessivo = 'Stabilità moderata'
        else:
            livello_complessivo = 'Stabilità compromessa'
        stabilita['livello'] = livello_complessivo
        stabilita['punteggio'] = punteggio_totale
        stabilita['indicatori'] = indicatori
        return stabilita
    
    def _analizza_simmetria_carico(self, df):
        """Analizza la simmetria del carico tra lato sinistro e destro"""
        simmetria = {
            'bilanciamento': 'Simmetrico',
            'differenza_percentuale': 0,
            'carico_sx_medio': 0,
            'carico_dx_medio': 0
        }
        
        if 'carico_percentuale_sx' in df.columns and 'carico_percentuale_dx' in df.columns:
            carico_sx = df['carico_percentuale_sx'].mean()
            carico_dx = df['carico_percentuale_dx'].mean()
            
            differenza = abs(carico_sx - carico_dx)
            differenza_percentuale = (differenza / ((carico_sx + carico_dx) / 2)) * 100
            
            simmetria['carico_sx_medio'] = float(carico_sx)
            simmetria['carico_dx_medio'] = float(carico_dx)
            simmetria['differenza_percentuale'] = float(differenza_percentuale)
            
            if differenza_percentuale < 5:
                simmetria['bilanciamento'] = 'Altamente simmetrico'
            elif differenza_percentuale < 10:
                simmetria['bilanciamento'] = 'Simmetrico'
            elif differenza_percentuale < 15:
                simmetria['bilanciamento'] = 'Lieve asimmetria'
            else:
                simmetria['bilanciamento'] = 'Asimmetria significativa'
        
        return simmetria
    
    def _classifica_profilo_clinico(self, statistica, stabilita, simmetria):
        """Classifica il profilo clinico (allineata alle soglie del grafico di riferimento)."""
        classificazione = {
            'profilo': 'Normale',
            'fattori_rischio': [],
            'note_cliniche': []
        }
        livello = stabilita.get('livello', 'Buona stabilità')
        punteggio = stabilita.get('punteggio', 0)
        
        if livello == 'Stabilità compromessa':
            classificazione['profilo'] = 'Alterato'
            classificazione['fattori_rischio'].append('Instabilità posturale significativa')
            classificazione['note_cliniche'].append('Elevata oscillazione posturale che richiede valutazione specialistica')
        elif livello == 'Stabilità moderata':
            classificazione['profilo'] = 'Lieve alterazione'
            classificazione['fattori_rischio'].append('Parametri stabilometrici sopra la norma')
            classificazione['note_cliniche'].append(f"Punteggio stabilità: {punteggio} - alcuni parametri oltre i riferimenti")
        
        if simmetria['bilanciamento'] in ['Lieve asimmetria', 'Asimmetria significativa']:
            if classificazione['profilo'] == 'Normale':
                classificazione['profilo'] = 'Lieve alterazione'
            classificazione['fattori_rischio'].append('Asimmetria del carico')
            classificazione['note_cliniche'].append(f"Differenza di carico: {simmetria['differenza_percentuale']:.1f}%")
        
        if 'area_ellisse' in statistica and statistica['area_ellisse']['media'] > 300:
            classificazione['note_cliniche'].append('Area di oscillazione elevata - possibile deficit di controllo posturale')
        if 'velocita' in statistica and statistica['velocita']['media'] > 10:
            classificazione['note_cliniche'].append('Elevata velocità di oscillazione - possibile affaticamento muscolare')
        
        return classificazione
    
    def _genera_raccomandazioni_cliniche(self, classificazione, statistica, simmetria):
        """Genera raccomandazioni cliniche basate sull'analisi"""
        raccomandazioni = []
        
        profilo = classificazione['profilo']
        
        if profilo == 'Normale':
            raccomandazioni.append("✅ Profilo stabilometrico nella norma - mantenere attività fisica regolare")
            raccomandazioni.append("✅ Consigliato controllo annuale per monitoraggio")
        
        elif profilo == 'Lieve alterazione':
            raccomandazioni.append("🟡 Alterazioni minori rilevate - consigliato potenziamento muscolare")
            raccomandazioni.append("🟡 Esercizi propriocettivi e di equilibrio")
            
            if simmetria['differenza_percentuale'] > 10:
                raccomandazioni.append("🟡 Lavoro specifico sul bilanciamento del carico")
        
        elif profilo == 'Alterato':
            raccomandazioni.append("🔴 Valutazione specialistica consigliata")
            raccomandazioni.append("🔴 Programma riabilitativo personalizzato")
            raccomandazioni.append("🔴 Valutazione neurologica e ortopedica")
            
            if 'area_ellisse' in statistica and statistica['area_ellisse']['media'] > 300:
                raccomandazioni.append("🔴 Focus su esercizi di stabilizzazione")
        
        return raccomandazioni
    
    
    def get_tipi_analisi_disponibili(self, paziente_id):
        """Recupera i tipi di analisi disponibili per un paziente"""
        try:
            return self.db.get_tipi_analisi_stabilometria_paziente(paziente_id)
        except Exception as e:
            self._debug_print(f"Errore recupero tipi analisi: {e}")
            return []

    def get_storico_completo_paziente(self, paziente_id, limit=20, tipo_analisi=None):
        """Recupera lo storico completo con filtri per tipo di analisi"""
        try:
            self._debug_print(f"DEBUG get_storico_completo_paziente: Paziente {paziente_id}, Tipo: {tipo_analisi}")
            
            # Recupera sessioni con filtro tipo se specificato
            if tipo_analisi and tipo_analisi != "Tutti":
                sessioni_complete = self.db.get_sessioni_stabilometria_per_tipo(paziente_id, tipo_analisi, limit)
            else:
                sessioni_complete = self.db.get_sessioni_stabilometria_complete(paziente_id, limit)
            
            if not sessioni_complete:
                return {"sessioni": [], "analisi_comparativa": {}, "tipo_analisi": tipo_analisi}
            
            self._debug_print(f"DEBUG: Trovate {len(sessioni_complete)} sessioni")
            
            # Ordina per data (più recente prima)
            sessioni_ordinate = sorted(sessioni_complete, 
                                    key=lambda x: x['data_sessione'], 
                                    reverse=True)
            
            # Aggiungi analisi comparativa per ogni sessione
            storico_arricchito = []
            for i, sessione in enumerate(sessioni_ordinate):
                sessione_arricchita = sessione.copy()
                
                # Analisi comparativa
                if i > 0:  # Confronta con sessione precedente
                    sessione_precedente = sessioni_ordinate[i-1]
                    analisi_comparativa = self._analisi_comparativa_sessione(
                        sessione_arricchita, sessione_precedente
                    )
                    sessione_arricchita['analisi_comparativa'] = analisi_comparativa
                else:
                    sessione_arricchita['analisi_comparativa'] = {
                        'prima_sessione': True,
                        'messaggio': 'Prima sessione registrata'
                    }
                
                storico_arricchito.append(sessione_arricchita)
            
            # Analisi globale
            analisi_globale = self._analisi_globale_storico(storico_arricchito)
            analisi_globale['tipo_analisi_filtrato'] = tipo_analisi
            
            return {
                "sessioni": storico_arricchito,
                "analisi_comparativa": analisi_globale,
                "n_sessioni": len(storico_arricchito),
                "tipo_analisi": tipo_analisi
            }
            
        except Exception as e:
            error_msg = f"Errore recupero storico: {str(e)}"
            self._debug_print(f"DEBUG: {error_msg}")
            return {"errore": error_msg}

    def _get_descrizione_tipo_analisi(self, tipo_analisi):
        """Restituisce una descrizione human-readable del tipo di analisi (condizione posturale)."""
        if not tipo_analisi or (isinstance(tipo_analisi, str) and not tipo_analisi.strip()):
            return 'Analisi posturale'
        t = str(tipo_analisi).strip()
        descrizioni = {
            'Stabilometria': 'Analisi posturale standard in posizione eretta',
            'Romberg': 'Test Romberg - stabilità ad occhi aperti/chiusi',
            'Romberg OA': 'Romberg occhi aperti',
            'Romberg OC': 'Romberg occhi chiusi (controllo vestibolare)',
            # Formato esatto da export CSV strumentale
            'Romberg - Esame OA': 'Romberg occhi aperti (esame standard)',
            'Romberg - Esame OC': 'Romberg occhi chiusi (controllo vestibolare)',
            'RP': 'Rest position (posizione di riposo mandibolare)',
            'OCA': 'Occlusione centrica abituale',
            'Monopodalica': 'Test in appoggio monopodalico (un piede)',
            'Monopodalica DX': 'Appoggio monopodalico destro',
            'Monopodalica SN': 'Appoggio monopodalico sinistro',
            'Tandem': 'Test in posizione tandem (piedi in linea)',
            'Dinamica': 'Analisi posturale dinamica',
            'Perturbazioni': 'Test con perturbazioni esterne',
            'OC': 'Occhi chiusi',
            'OA': 'Occhi aperti',
        }
        return descrizioni.get(t, t)

    def get_norme_condizione(self, tipo_analisi: str) -> Dict:
        """Restituisce le norme di riferimento per la condizione (postura normale per quel tipo). Fallback: Stabilometria."""
        t = (tipo_analisi or '').strip() or 'Stabilometria'
        return NORMATIVE_PER_CONDIZIONE.get(t, NORMATIVE_PER_CONDIZIONE['Stabilometria']).copy()

    def get_protocolli(self) -> List[Dict]:
        """Restituisce l'elenco dei protocolli (set di test) disponibili."""
        return list(PROTOCOLLI_STABILOMETRIA)

    def get_variazione_attesa_rp_oca(self) -> Dict:
        """Restituisce la variazione attesa in soggetti sani passando da RP a OCA (riferimento per statistica)."""
        return dict(VARIAZIONE_ATTESA_RP_OCA)

    def confronta_con_norma(self, analisi_completa: Dict) -> List[Dict]:
        """
        Confronta i parametri dell'analisi con le norme della stessa condizione.
        analisi_completa: dict con analisi_statistica e tipo_analisi (da get_risultato_completo_sessione).
        Ritorna lista di {parametro, valore_paziente, limite_normale_max, livello, dentro_norma}.
        """
        if not analisi_completa or analisi_completa.get('errore'):
            return []
        stat = analisi_completa.get('analisi_statistica') or {}
        tipo = (analisi_completa.get('tipo_analisi') or 'Stabilometria').strip()
        norme = self.get_norme_condizione(tipo)
        risultati = []
        for param, ranges in norme.items():
            if param not in stat:
                continue
            media = stat[param].get('media')
            if media is None:
                continue
            try:
                val = float(media)
            except (TypeError, ValueError):
                continue
            if param in ('x_medio', 'y_medio'):
                val_eff = abs(val)
            else:
                val_eff = val
            normale_max = ranges['normale'][1] if isinstance(ranges['normale'], (tuple, list)) else ranges['normale']
            moderato_max = ranges['moderato'][1] if isinstance(ranges['moderato'], (tuple, list)) else ranges['moderato']
            if val_eff <= normale_max:
                livello, dentro = 'Normale', True
            elif val_eff <= moderato_max:
                livello, dentro = 'Moderato', False
            else:
                livello, dentro = 'Elevato', False
            risultati.append({
                'parametro': param,
                'valore_paziente': round(val, 4),
                'limite_normale_max': normale_max if normale_max != float('inf') else None,
                'livello': livello,
                'dentro_norma': dentro,
            })
        return risultati

    def get_confronto_protocollo_con_norma(self, paziente_id: str, protocollo_id: str) -> Dict:
        """
        Per ogni condizione del protocollo, recupera l'ultima analisi disponibile e confronta con la norma.
        Ritorna {protocollo_id, nome, condizioni: [{tipo_analisi, descrizione, sessioni_count, confronto: lista confronta_con_norma}]}.
        """
        protocollo = next((p for p in PROTOCOLLI_STABILOMETRIA if p['id'] == protocollo_id), None)
        if not protocollo:
            return {'errore': f'Protocollo {protocollo_id} non trovato'}
        out = {
            'protocollo_id': protocollo['id'],
            'nome': protocollo['nome'],
            'descrizione': protocollo['descrizione'],
            'condizioni': [],
        }
        for tipo_analisi in protocollo['condizioni']:
            sessioni = self.db.get_sessioni_stabilometria_per_tipo(paziente_id, tipo_analisi, limit=1)
            confronto_list = []
            sessione_usa = None
            if sessioni:
                sessione_usa = sessioni[0]
                analisi = self.get_risultato_completo_sessione(sessione_usa.get('id'))
                if analisi and not analisi.get('errore'):
                    analisi['tipo_analisi'] = tipo_analisi
                    confronto_list = self.confronta_con_norma(analisi)
            out['condizioni'].append({
                'tipo_analisi': tipo_analisi,
                'descrizione': self._get_descrizione_tipo_analisi(tipo_analisi),
                'sessioni_count': len(sessioni) if sessioni else 0,
                'ultima_sessione': sessione_usa,
                'confronto': confronto_list,
            })
        return out

    def calcola_quoziente_romberg(self, paziente_id: str) -> Optional[Dict]:
        """
        Calcola il quoziente di Romberg (OC/OA) per i parametri stabilometrici.
        Indica la componente perturbativa/stabilizzante visiva: RQ = valore_occhi_chiusi / valore_occhi_aperti.
        In soggetti sani tipicamente 1.5–2.5 (occhi chiusi peggiora lo sway). Richiede ultima sessione OA e OC.
        """
        try:
            sessioni_oa = self.db.get_sessioni_stabilometria_per_tipo(paziente_id, 'Romberg - Esame OA', limit=1)
            sessioni_oc = self.db.get_sessioni_stabilometria_per_tipo(paziente_id, 'Romberg - Esame OC', limit=1)
            if not sessioni_oa or not sessioni_oc:
                return None
            analisi_oa = self.get_risultato_completo_sessione(sessioni_oa[0].get('id'))
            analisi_oc = self.get_risultato_completo_sessione(sessioni_oc[0].get('id'))
            if not analisi_oa or not analisi_oc or analisi_oa.get('errore') or analisi_oc.get('errore'):
                return None
            stat_oa = analisi_oa.get('analisi_statistica') or {}
            stat_oc = analisi_oc.get('analisi_statistica') or {}
            parametri_comuni = ['area_ellisse', 'sway_area', 'lunghezza_gomitolo', 'velocita', 'velocita_ap', 'velocita_ll']
            quozienti = {}
            for p in parametri_comuni:
                media_oa = (stat_oa.get(p) or {}).get('media')
                media_oc = (stat_oc.get(p) or {}).get('media')
                if media_oa is not None and media_oc is not None:
                    try:
                        voa, voc = float(media_oa), float(media_oc)
                        if voa != 0 and voa == voa and voc == voc:
                            quozienti[p] = round(voc / voa, 4)
                    except (TypeError, ValueError, ZeroDivisionError):
                        pass
            if not quozienti:
                return None
            data_oa = sessioni_oa[0].get('data_sessione') or sessioni_oa[0].get('data_acquisizione')
            data_oc = sessioni_oc[0].get('data_sessione') or sessioni_oc[0].get('data_acquisizione')
            if isinstance(data_oa, str) and len(data_oa) > 10:
                data_oa = data_oa[:10]
            if isinstance(data_oc, str) and len(data_oc) > 10:
                data_oc = data_oc[:10]
            return {
                'quozienti': quozienti,
                'data_oa': data_oa,
                'data_oc': data_oc,
                'interpretazione': self._interpreta_quoziente_romberg(quozienti),
            }
        except Exception as e:
            self.logger.error(f"Errore calcolo quoziente Romberg: {e}")
            return None

    def _interpreta_quoziente_romberg(self, quozienti: Dict[str, float]) -> str:
        """Interpretazione sintetica del quoziente di Romberg (riferimento letteratura: RQ ~1.5-2.5 in sani)."""
        if not quozienti:
            return ''
        media_rq = sum(quozienti.values()) / len(quozienti)
        if media_rq < 0.8:
            return 'Quoziente basso: ridotta dipendenza dalla visione o miglioramento con occhi chiusi (raro).'
        if 1.2 <= media_rq <= 2.8:
            return 'Quoziente in range di riferimento (sani: tipicamente 1.5–2.5): componente visiva nella norma.'
        if media_rq > 3.0:
            return 'Quoziente elevato: marcata perturbazione con occhi chiusi; possibile deficit compensatorio visivo.'
        return 'Quoziente nei limiti; interpretare insieme al quadro clinico.'

    def _analisi_comparativa_sessione(self, sessione_corrente, sessione_precedente):
        """Analisi comparativa con sessione precedente"""
        try:
            comparativa = {
                'variazione_stabilita': 0,
                'variazione_simmetria': 0,
                'trend_profilo': 'stabile',
                'parametri_migliorati': [],
                'parametri_peggiorati': [],
                'variazioni_significative': []
            }
            
            # Confronta punteggio stabilità
            punteggio_corrente = sessione_corrente.get('punteggio_stabilita', 0)
            punteggio_precedente = sessione_precedente.get('punteggio_stabilita', 0)
            comparativa['variazione_stabilita'] = punteggio_precedente - punteggio_corrente
            
            # Confronta differenza carico
            diff_carico_corrente = sessione_corrente.get('differenza_carico_percentuale', 0)
            diff_carico_precedente = sessione_precedente.get('differenza_carico_percentuale', 0)
            comparativa['variazione_simmetria'] = diff_carico_precedente - diff_carico_corrente
            
            # Determina trend profilo
            profilo_corrente = sessione_corrente.get('profilo_clinico', 'Normale')
            profilo_precedente = sessione_precedente.get('profilo_clinico', 'Normale')
            
            profili_ordine = ['Alterato', 'Lieve alterazione', 'Normale']
            idx_corrente = profili_ordine.index(profilo_corrente) if profilo_corrente in profili_ordine else 1
            idx_precedente = profili_ordine.index(profilo_precedente) if profilo_precedente in profili_ordine else 1
            
            if idx_corrente < idx_precedente:
                comparativa['trend_profilo'] = 'miglioramento'
            elif idx_corrente > idx_precedente:
                comparativa['trend_profilo'] = 'peggioramento'
            else:
                comparativa['trend_profilo'] = 'stabile'
            
            # Confronta parametri principali
            parametri_confronto = ['area_oscillazione_media', 'velocita_oscillazione_media', 
                                'lunghezza_gomitolo_media']
            
            for param in parametri_confronto:
                val_corrente = sessione_corrente.get(param, 0)
                val_precedente = sessione_precedente.get(param, 0)
                
                if val_corrente and val_precedente:
                    variazione_percentuale = ((val_precedente - val_corrente) / val_precedente) * 100
                    
                    if abs(variazione_percentuale) > 10:  # > 10% = significativo
                        if variazione_percentuale > 0:
                            comparativa['parametri_migliorati'].append({
                                'parametro': param,
                                'variazione_percentuale': round(variazione_percentuale, 1)
                            })
                    else:
                            comparativa['parametri_peggiorati'].append({
                                'parametro': param,
                                'variazione_percentuale': round(abs(variazione_percentuale), 1)
                            })    
            
            # Variazioni significative
            if abs(comparativa['variazione_stabilita']) >= 2:
                comparativa['variazioni_significative'].append(
                    f"Variazione punteggio stabilità: {comparativa['variazione_stabilita']:+d}"
                )
            
            if abs(comparativa['variazione_simmetria']) >= 5:
                comparativa['variazioni_significative'].append(
                    f"Variazione simmetria: {comparativa['variazione_simmetria']:+.1f}%"
                )
            
            return comparativa
            
        except Exception as e:
            self._debug_print(f"Errore analisi comparativa: {e}")
            return {"errore": str(e)}    

    def _analisi_globale_storico(self, sessioni):
        """Analisi globale dello storico"""
        if len(sessioni) < 2:
            return {"messaggio": "Dati insufficienti per analisi trend"}
        
        try:
            analisi_globale = {
                'trend_generale': 'stabile',
                'sessioni_totali': len(sessioni),
                'periodo_analisi': f"{sessioni[-1]['data_sessione']} - {sessioni[0]['data_sessione']}",
                'miglioramenti_consistenza': 0,
                'peggioramenti_consistenza': 0,
                'raccomandazioni_globali': []
            }
            
            # Analizza trend generale
            miglioramenti = 0
            peggioramenti = 0
            
            for i in range(1, len(sessioni)):
                comparativa = sessioni[i].get('analisi_comparativa', {})
                trend = comparativa.get('trend_profilo', 'stabile')
                
                if trend == 'miglioramento':
                    miglioramenti += 1
                elif trend == 'peggioramento':
                    peggioramenti += 1
            
            if miglioramenti > peggioramenti:
                analisi_globale['trend_generale'] = 'miglioramento'
            elif peggioramenti > miglioramenti:
                analisi_globale['trend_generale'] = 'peggioramento'
            
            analisi_globale['miglioramenti_consistenza'] = miglioramenti
            analisi_globale['peggioramenti_consistenza'] = peggioramenti
            
            # Genera raccomandazioni globali
            ultima_sessione = sessioni[0]
            profilo_attuale = ultima_sessione.get('profilo_clinico', 'Normale')
            
            if analisi_globale['trend_generale'] == 'miglioramento':
                analisi_globale['raccomandazioni_globali'].append(
                    "✅ Trend positivo - mantenere il protocollo attuale"
                )
            elif analisi_globale['trend_generale'] == 'peggioramento':
                analisi_globale['raccomandazioni_globali'].append(
                    "🔴 Trend negativo - valutare modifiche al trattamento"
                )
            
            # Raccomandazioni basate sul profilo attuale
            if profilo_attuale == 'Alterato':
                analisi_globale['raccomandazioni_globali'].append(
                    "🎯 Profilo alterato - intensificare il monitoraggio"
                )
            elif profilo_attuale == 'Lieve alterazione':
                analisi_globale['raccomandazioni_globali'].append(
                    "🟡 Alterazioni minori - continuare con esercizi specifici"
                )
            
            return analisi_globale
            
        except Exception as e:
            self._debug_print(f"Errore analisi globale: {e}")
            return {"errore": str(e)}

    def calcola_prossimo_controllo_automatico(self, paziente_id):
        """Calcola automaticamente la data del prossimo controllo"""
        try:
            storico = self.get_storico_completo_paziente(paziente_id, limit=5)
            
            if not storico or 'sessioni' not in storico or len(storico['sessioni']) == 0:
                return {
                    "raccomandazione": "Prima sessione - controllo tra 4 settimane",
                    "giorni_raccomandati": 28,
                    "priorita": "media"
                }
            
            ultima_sessione = storico['sessioni'][0]
            profilo_attuale = ultima_sessione.get('profilo_clinico', 'Normale')
            trend_globale = storico.get('analisi_comparativa', {}).get('trend_generale', 'stabile')
            
            # Calcola frequenza basata su profilo e trend
            if profilo_attuale == 'Alterato':
                if trend_globale == 'peggioramento':
                    giorni = 14  # 2 settimane
                    priorita = "alta"
                    raccomandazione = "🔴 Controllo urgente tra 2 settimane"
                else:
                    giorni = 21  # 3 settimane
                    priorita = "media-alta"
                    raccomandazione = "🟡 Controllo tra 3 settimane"
                    
            elif profilo_attuale == 'Lieve alterazione':
                if trend_globale == 'miglioramento':
                    giorni = 35  # 5 settimane
                    priorita = "media-bassa"
                    raccomandazione = "🟢 Controllo tra 5 settimane"
                else:
                    giorni = 28  # 4 settimane
                    priorita = "media"
                    raccomandazione = "🟡 Controllo tra 4 settimane"
                    
            else:  # Normale
                giorni = 56  # 8 settimane
                priorita = "bassa"
                raccomandazione = "✅ Controllo di routine tra 8 settimane"
            
            from datetime import datetime, timedelta
            data_ultima_sessione = ultima_sessione['data_sessione']
            if isinstance(data_ultima_sessione, str):
                data_ultima_sessione = datetime.strptime(data_ultima_sessione, '%Y-%m-%d').date()
            
            prossimo_controllo = data_ultima_sessione + timedelta(days=giorni)
            data_ultimo_esame = ultima_sessione.get('data_sessione')
            if data_ultimo_esame is not None and hasattr(data_ultimo_esame, 'isoformat'):
                data_ultimo_esame = data_ultimo_esame.isoformat()[:10]
            elif isinstance(data_ultimo_esame, str):
                data_ultimo_esame = data_ultimo_esame[:10] if len(data_ultimo_esame) >= 10 else data_ultimo_esame
            
            return {
                "raccomandazione": raccomandazione,
                "giorni_raccomandati": giorni,
                "prossimo_controllo": prossimo_controllo.isoformat(),
                "priorita": priorita,
                "profilo_attuale": profilo_attuale,
                "trend_globale": trend_globale,
                "data_ultimo_esame": data_ultimo_esame
            }
            
        except Exception as e:
            self._debug_print(f"Errore calcolo prossimo controllo: {e}")
            return {
                "raccomandazione": "Controllo tra 4 settimane",
                "giorni_raccomandati": 28,
                "priorita": "media",
                "errore": str(e)
            }
    
    # METODI DI QUERY PER RECUPERARE DATI (mantieni quelli esistenti)
    def get_sessioni_paziente(self, paziente_id: str, limit: int = 10) -> List[Dict]:
        """Recupera le sessioni di un paziente"""
        try:
            return self.db.get_sessioni_stabilometria_paziente(paziente_id, limit)
        except Exception as e:
            self.logger.error(f"Errore recupero sessioni: {e}")
            return []
    
    def get_parametri_sessione(self, sessione_id: int) -> List[Dict]:
        """Recupera i parametri di una sessione"""
        try:
            return self.db.get_parametri_sessione_stabilometria(sessione_id)
        except Exception as e:
            self.logger.error(f"Errore recupero parametri: {e}")
            return []
    
    def get_analisi_completa_sessione(self, sessione_id: int) -> Optional[Dict]:
        """Recupera l'analisi completa di una sessione"""
        try:
            return self.db.get_analisi_completa_stabilometria(sessione_id)
        except Exception as e:
            self.logger.error(f"Errore recupero analisi: {e}")
            return None

    def salva_risultato_completo_analisi(self, sessione_id: int, analisi: Dict) -> bool:
        """Salva il risultato completo dell'analisi (per riproporre radar/risultati alla riapertura)."""
        try:
            import json
            self.db.update_risultato_completo_analisi_stabilometria(sessione_id, json.dumps(analisi, default=str))
            return True
        except Exception as e:
            self.logger.error(f"Errore salvataggio risultato completo: {e}")
            return False

    def get_ultima_analisi_completa_paziente(self, paziente_id: str) -> Optional[Dict]:
        """Restituisce l'ultima analisi completa (con dati per radar) per il paziente, da DB."""
        try:
            return self.db.get_ultima_analisi_completa_stabilometria(paziente_id)
        except Exception as e:
            self.logger.error(f"Errore recupero ultima analisi completa: {e}")
            return None

    def get_risultato_completo_sessione(self, sessione_id: int) -> Optional[Dict]:
        """Restituisce il risultato completo (report con radar) per una sessione, da DB."""
        try:
            analisi_row = self.db.get_analisi_completa_stabilometria(sessione_id)
            if not analisi_row or not analisi_row.get('risultato_completo_json'):
                return None
            import json
            return json.loads(analisi_row['risultato_completo_json'])
        except Exception as e:
            self.logger.error(f"Errore recupero risultato completo sessione: {e}")
            return None

    def get_sintesi_stabilometria_per_soap(self, paziente_id: str) -> Optional[Dict]:
        """Restituisce una sintesi dell'ultima stabilometria per integrazione in SOAP (objective + correlazioni)."""
        try:
            analisi = self.get_ultima_analisi_completa_paziente(paziente_id)
            if not analisi or analisi.get('errore'):
                return None
            sessioni = self.get_sessioni_paziente(paziente_id, 1)
            data_ultimo = sessioni[0].get('data_sessione') if sessioni else None
            classif = analisi.get('classificazione_clinica') or {}
            stabilita = analisi.get('analisi_stabilita') or {}
            racc = analisi.get('raccomandazioni_cliniche') or []
            if not isinstance(racc, list):
                racc = [racc] if racc else []
            return {
                'presente': True,
                'profilo': classif.get('profilo', 'Normale'),
                'livello_stabilita': stabilita.get('livello', ''),
                'raccomandazioni': racc,
                'data_ultimo_esame': str(data_ultimo) if data_ultimo else None,
                'note_cliniche': classif.get('note_cliniche', []),
                'fattori_rischio': classif.get('fattori_rischio', []),
            }
        except Exception as e:
            self.logger.error(f"Errore sintesi stabilometria per SOAP: {e}")
            return None

    def _recupera_dati_soap_paziente(self, paziente_id: str) -> Optional[Dict]:
        """Recupera i dati SOAP più recenti del paziente per analisi di correlazione (come in HRV)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT a.analisi_soap
                    FROM analisi a
                    JOIN colloqui c ON a.colloquio_id = c.id
                    WHERE c.paziente_id = ?
                    AND a.analisi_soap IS NOT NULL AND a.analisi_soap != ''
                    ORDER BY c.data_colloquio DESC
                    LIMIT 1
                ''', (paziente_id,))
                row = cursor.fetchone()
                if row and row[0]:
                    import json
                    soap = row[0]
                    if isinstance(soap, str):
                        return json.loads(soap)
                    return soap if isinstance(soap, dict) else None
        except Exception as e:
            self.logger.error(f"Errore recupero SOAP per correlazione: {e}")
        return None

    def analizza_correlazione_stabilometria_soap(self, analisi_stabilometria: Dict, soap_data: Optional[Dict]) -> List[Dict]:
        """
        Analizza correlazioni tra dati stabilometrici e sintomi/descrizioni nella SOAP.
        Restituisce una lista di correlazioni cliniche (stesso formato HRV: titolo, messaggio, severita, tipo, parametri).
        """
        correlazioni = []
        if not analisi_stabilometria or analisi_stabilometria.get('errore'):
            return correlazioni

        classif = analisi_stabilometria.get('classificazione_clinica') or {}
        stabilita = analisi_stabilometria.get('analisi_stabilita') or {}
        simmetria = analisi_stabilometria.get('analisi_simmetria') or {}
        statistica = analisi_stabilometria.get('analisi_statistica') or {}

        profilo = classif.get('profilo', 'Normale')
        livello_stabilita = stabilita.get('livello', '')
        bilanciamento = simmetria.get('bilanciamento', 'Simmetrico')
        diff_carico = simmetria.get('differenza_percentuale', 0) or 0
        tipo_analisi = analisi_stabilometria.get('tipo_analisi') or 'Stabilometria'
        descrizione_tipo = self._get_descrizione_tipo_analisi(tipo_analisi)

        # Testo SOAP per ricerca parole chiave (come in HRV)
        testo_completo = ''
        if soap_data and isinstance(soap_data, dict):
            subjective = soap_data.get('subjective', {})
            assessment = soap_data.get('assessment', {})
            if isinstance(subjective, dict):
                testo_completo += (subjective.get('descrizione_sintomi') or '') + ' ' + (subjective.get('storia_clinica') or '')
            if isinstance(assessment, dict):
                testo_completo += ' ' + (assessment.get('osservazioni_chiave') or '')
                for obs in (assessment.get('osservazioni_specifiche') or []):
                    testo_completo += ' ' + str(obs)
                for ip in (assessment.get('ipotesi_diagnostiche') or []):
                    testo_completo += ' ' + str(ip)
            testo_completo = testo_completo.lower()

        # 1) Profilo alterato/lieve + sintomi equilibrio/vertigini in SOAP
        termini_equilibrio = ['vertigini', 'vertigine', 'capogiri', 'capogiro', 'instabilità', 'instabile', 'equilibrio', 'cadute', 'caduta', 'rischio cadute', 'barcollamento', 'oscillazioni', 'disequilibrio']
        ha_sintomi_equilibrio = any(t in testo_completo for t in termini_equilibrio) if testo_completo else False

        if profilo in ('Alterato', 'Lieve alterazione') and ha_sintomi_equilibrio:
            correlazioni.append({
                'tipo': 'correlazione_clinica',
                'severita': 'alta' if profilo == 'Alterato' else 'media',
                'titolo': f'Correlazione {tipo_analisi} – Sintomi di equilibrio',
                'messaggio': f"La condizione **{tipo_analisi}** ({descrizione_tipo}) risulta {profilo}: coerente con i sintomi riferiti (vertigini/instabilità/equilibrio). "
                             f"Si consiglia integrare esercizi propriocettivi e rivalutazione nel tempo.",
                'parametri': {'profilo': profilo, 'livello_stabilita': livello_stabilita, 'tipo_analisi': tipo_analisi}
            })
        elif profilo in ('Alterato', 'Lieve alterazione') and not ha_sintomi_equilibrio:
            correlazioni.append({
                'tipo': 'interpretazione_clinica',
                'severita': 'bassa',
                'titolo': f'Profilo {tipo_analisi} fuori norma – nessun sintomo equilibrio in anamnesi',
                'messaggio': f"Condizione **{tipo_analisi}**: profilo {profilo} (stabilità: {livello_stabilita}) in assenza di sintomi riferiti di vertigini/instabilità. "
                             f"Utile indagare eventuali disturbi dell'equilibrio non ancora espressi o rivalutare a distanza.",
                'parametri': {'profilo': profilo, 'tipo_analisi': tipo_analisi}
            })

        # 2) Asimmetria carico + sintomi schiena/lombalgia/unilaterale
        asimmetria_rilevante = bilanciamento in ('Lieve asimmetria', 'Asimmetria significativa') or diff_carico > 10
        termini_schiena = ['lombalgia', 'mal di schiena', 'dorsalgia', 'scoliosi', 'asimmetria', 'carico', 'unilaterale', 'un lato', 'sbilanciato']
        ha_sintomi_schiena = any(t in testo_completo for t in termini_schiena) if testo_completo else False

        if asimmetria_rilevante and ha_sintomi_schiena:
            correlazioni.append({
                'tipo': 'correlazione_clinica',
                'severita': 'media',
                'titolo': f'Correlazione {tipo_analisi} – Asimmetria carico e rachide',
                'messaggio': f"Nella condizione **{tipo_analisi}** l'asimmetria del carico (bilanciamento: {bilanciamento}, diff. {diff_carico:.1f}%) "
                             f"correla con i riferimenti a schiena/carico nella valutazione. Valutare lavoro sul bilanciamento e simmetria.",
                'parametri': {'bilanciamento': bilanciamento, 'differenza_percentuale': diff_carico, 'tipo_analisi': tipo_analisi}
            })

        # 3) Stabilità compromessa + affaticamento/tensione in SOAP
        stabilita_compromessa = livello_stabilita == 'Stabilità compromessa'
        termini_affaticamento = ['affaticamento', 'stanchezza', 'fatica', 'tensione', 'rigidità', 'controllo posturale']
        ha_affaticamento = any(t in testo_completo for t in termini_affaticamento) if testo_completo else False

        if stabilita_compromessa and ha_affaticamento:
            correlazioni.append({
                'tipo': 'correlazione_clinica',
                'severita': 'alta',
                'titolo': f'Correlazione {tipo_analisi} – Instabilità e Affaticamento',
                'messaggio': f"Nella condizione **{tipo_analisi}** la stabilità risulta compromessa; i dati SOAP riportano affaticamento/tensione. "
                             "Possibile sinergia tra scarso controllo posturale e carico muscolare. Consigliato potenziamento e esercizi di stabilizzazione.",
                'parametri': {'livello_stabilita': livello_stabilita, 'tipo_analisi': tipo_analisi}
            })

        # 4) Profilo nella norma + sintomi equilibrio presenti (discordanza)
        if profilo == 'Normale' and ha_sintomi_equilibrio:
            correlazioni.append({
                'tipo': 'interpretazione_clinica',
                'severita': 'media',
                'titolo': f'{tipo_analisi} nella norma con sintomi di equilibrio riferiti',
                'messaggio': f"La condizione **{tipo_analisi}** risulta nella norma mentre il paziente riferisce sintomi di vertigini/equilibrio. "
                             "Considerare cause vestibolari o contesto temporale diverso dall'esame; rivalutare in fase sintomatica se possibile.",
                'parametri': {'profilo': profilo, 'tipo_analisi': tipo_analisi}
            })

        return correlazioni

    def elimina_dati_paziente(self, paziente_id: str) -> bool:
        """Elimina tutti i dati stabilometria di un paziente"""
        try:
            return self.db.elimina_sessione_stabilometria_paziente(paziente_id)
        except Exception as e:
            self._debug_print(f"DEBUG: Errore eliminazione dati stabilometria: {e}")
            return False