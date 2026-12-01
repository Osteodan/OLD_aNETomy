"""
Manager per gestione codici OSICS (Orchard Sports Injury Classification System)
Gestisce ricerca e validazione codici OSICS per infortuni sportivi
"""

import pandas as pd
import os
from typing import List, Dict, Optional
import re

class OSICSManager:
    """
    Manager per gestione codici OSICS
    Carica file Excel OSICS e fornisce funzioni di ricerca
    """
    
    def __init__(self, file_path: str = "1-s2.0-S277269672500033X-mmc1.xlsx"):
        self.file_path = file_path
        self.df_osics = None
        self._carica_dati()
    
    def _carica_dati(self):
        """Carica file OSICS"""
        try:
            if os.path.exists(self.file_path):
                # Prova a leggere il sheet principale
                excel_file = pd.ExcelFile(self.file_path)
                
                # Determina sheet principale (quello con più righe)
                main_sheet = None
                max_rows = 0
                for sheet_name in excel_file.sheet_names:
                    df_temp = pd.read_excel(self.file_path, sheet_name=sheet_name)
                    if len(df_temp) > max_rows:
                        max_rows = len(df_temp)
                        main_sheet = sheet_name
                
                if main_sheet:
                    self.df_osics = pd.read_excel(self.file_path, sheet_name=main_sheet)
                    # Normalizza nomi colonne
                    self.df_osics.columns = [col.lower().strip().replace(' ', '_') for col in self.df_osics.columns]
                    print(f"✅ OSICS: Caricati {len(self.df_osics)} codici da '{main_sheet}'")
                else:
                    print(f"⚠️ OSICS: Nessun sheet trovato in {self.file_path}")
            else:
                print(f"⚠️ OSICS: File non trovato: {self.file_path}")
        except Exception as e:
            print(f"❌ OSICS: Errore caricamento dati: {e}")
            self.df_osics = None
    
    def cerca_codice(self, query: str, body_part: str = None, injury_type: str = None, limit: int = 20) -> List[Dict]:
        """
        Cerca codici OSICS per query, regione anatomica e tipo infortunio
        
        Args:
            query: Testo da cercare nella diagnosi
            body_part: Regione anatomica (es. "Head", "Knee", "Shoulder")
            injury_type: Tipo infortunio (es. "Muscle injury", "Nerve injury")
            limit: Numero massimo risultati
        
        Returns:
            Lista di dizionari con codici OSICS trovati
        """
        if self.df_osics is None or len(self.df_osics) == 0:
            return []
        
        try:
            # Crea maschera iniziale (tutti True)
            mask = pd.Series([True] * len(self.df_osics))
            
            # Filtra per query (diagnosi)
            if query:
                query_lower = str(query).lower()
                # Cerca in diagnosis, code, e altre colonne rilevanti
                if 'diagnosis' in self.df_osics.columns:
                    mask = mask & self.df_osics['diagnosis'].astype(str).str.contains(query_lower, case=False, na=False)
                elif 'code' in self.df_osics.columns:
                    mask = mask & self.df_osics['code'].astype(str).str.contains(query_lower, case=False, na=False)
            
            # Filtra per body_part
            if body_part:
                body_part_lower = str(body_part).lower()
                if 'body_part' in self.df_osics.columns:
                    mask = mask & self.df_osics['body_part'].astype(str).str.contains(body_part_lower, case=False, na=False)
            
            # Filtra per injury_type
            if injury_type:
                injury_type_lower = str(injury_type).lower()
                if 'injury_type' in self.df_osics.columns:
                    mask = mask & self.df_osics['injury_type'].astype(str).str.contains(injury_type_lower, case=False, na=False)
            
            # Applica maschera e limita risultati
            risultati = self.df_osics[mask].head(limit)
            
            # Converti in lista di dizionari
            risultati_list = []
            for _, row in risultati.iterrows():
                risultato_dict = {
                    'code': str(row.get('code', '')),
                    'diagnosis': str(row.get('diagnosis', '')),
                    'body_part': str(row.get('body_part', '')),
                    'injury_type': str(row.get('injury_type', '')),
                    'pathology_type': str(row.get('pathology_type', '')),
                }
                # Aggiungi altre colonne se presenti
                for col in self.df_osics.columns:
                    if col not in risultato_dict:
                        risultato_dict[col] = str(row.get(col, ''))
                
                risultati_list.append(risultato_dict)
            
            return risultati_list
            
        except Exception as e:
            print(f"❌ OSICS: Errore ricerca: {e}")
            return []
    
    def get_codice_by_code(self, codice: str) -> Optional[Dict]:
        """
        Recupera codice OSICS per codice esatto
        
        Args:
            codice: Codice OSICS (es. "HMT", "HMY")
        
        Returns:
            Dizionario con dati codice OSICS o None
        """
        if self.df_osics is None or len(self.df_osics) == 0:
            return None
        
        try:
            if 'code' in self.df_osics.columns:
                risultato = self.df_osics[self.df_osics['code'].astype(str).str.upper() == str(codice).upper()]
                if len(risultato) > 0:
                    row = risultato.iloc[0]
                    return {
                        'code': str(row.get('code', '')),
                        'diagnosis': str(row.get('diagnosis', '')),
                        'body_part': str(row.get('body_part', '')),
                        'injury_type': str(row.get('injury_type', '')),
                        'pathology_type': str(row.get('pathology_type', '')),
                    }
        except Exception as e:
            print(f"❌ OSICS: Errore recupero codice {codice}: {e}")
        
        return None
    
    def get_regioni_disponibili(self) -> List[str]:
        """
        Restituisce lista regioni anatomiche disponibili in OSICS
        
        Returns:
            Lista di regioni anatomiche uniche
        """
        if self.df_osics is None or len(self.df_osics) == 0:
            return []
        
        try:
            if 'body_part' in self.df_osics.columns:
                regioni = self.df_osics['body_part'].dropna().unique().tolist()
                return sorted([str(r) for r in regioni if str(r).strip()])
        except Exception as e:
            print(f"❌ OSICS: Errore recupero regioni: {e}")
        
        return []
    
    def mappa_regione_osics_to_icd11(self, body_part_osics: str) -> List[str]:
        """
        Mappa regione OSICS a regioni ICD-11 corrispondenti
        
        Args:
            body_part_osics: Regione anatomica OSICS (es. "Head", "Knee")
        
        Returns:
            Lista di regioni ICD-11 corrispondenti
        """
        mappatura = {
            # Head/Neck
            "head": ["Regione della testa"],
            "neck": ["Regione cervicale", "Regione occipito-cervicale"],
            
            # Upper extremity
            "shoulder": ["Arto superiore", "Regione acromioclavicolare"],
            "upper arm": ["Arto superiore"],
            "elbow": ["Arto superiore"],
            "forearm": ["Arto superiore"],
            "wrist": ["Arto superiore"],
            "hand": ["Arto superiore"],
            
            # Trunk
            "chest": ["Regione toracica", "Gabbia toracica"],
            "thoracic spine": ["Regione toracica", "Regione cervico-toracica"],
            "lumbar spine": ["Regione lombare", "Regione toraco-lombare"],
            "abdomen": ["Addome"],
            
            # Lower extremity
            "groin/hip": ["Regione dell'anca", "Regione pelvica"],
            "thigh": ["Arto inferiore"],
            "knee": ["Arto inferiore"],
            "lower leg": ["Arto inferiore"],
            "ankle": ["Arto inferiore"],
            "foot": ["Arto inferiore"],
        }
        
        body_part_lower = str(body_part_osics).lower().strip()
        
        # Cerca corrispondenza esatta o parziale
        for key, regioni_icd11 in mappatura.items():
            if key in body_part_lower or body_part_lower in key:
                return regioni_icd11
        
        # Se non trovato, restituisci lista vuota
        return []
    
    def is_available(self) -> bool:
        """
        Verifica se OSICS è disponibile (file caricato correttamente)
        
        Returns:
            True se OSICS è disponibile, False altrimenti
        """
        return self.df_osics is not None and len(self.df_osics) > 0
