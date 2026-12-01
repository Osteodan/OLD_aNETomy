"""
Script per aggiornare tabella_master_nodi_DEFINITIVA.csv
Aggiunge colonna Tipi_Rilevazione_Supportati
"""
import pandas as pd
import os
import sys

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

def get_nodi_ptf():
    """Restituisce set di nodi PTF validi (55 nodi)"""
    nodi_ptf = set([
        # Modulo Podalico-Crurale
        'Aponeurosi plantare DX', 'Aponeurosi plantare SN',
        'Fascia crurale DX', 'Fascia crurale SN',
        'Capsula articolare del ginocchio DX', 'Capsula articolare del ginocchio SN',
        'Aponeurosi glutea DX', 'Aponeurosi glutea SN',
        'Fascia lata DX', 'Fascia lata SN',
        
        # Modulo Addomino-Pelvi-Crurale
        'Pube DX', 'Pube SN',
        'Capsula articolare coxo-femorale DX', 'Capsula articolare coxo-femorale SN',
        'Fascia iliaca DX', 'Fascia iliaca SN',
        
        # Modulo Costo-Toraco-Lombare
        'D12', 'L1', 'L3', 'D10', 'D11', 'D8', 'D9', 'L2',
        'Fascia endotoracica DX', 'Fascia endotoracica SN',
        'Fascia toracolombare (lamina posteriore o superficiale) SN',
        'Fascia toracolombare (lamina posteriore o superficiale) DX',
        'L4', 'L5', 'Sacro',
        
        # Modulo Toraco-Costale Medio
        'D7', 'D6', 'D5',
        
        # Modulo Scapolo-Palmare
        'Capsula articolare gleno-omerale DX', 'Capsula articolare gleno-omerale SN',
        'Aponeurosi palmare DX', 'Aponeurosi palmare SN',
        'Fascia brachiale DX', 'Fascia brachiale SN',
        
        # Modulo Sterno-Pettorale
        'Clavicola DX', 'Clavicola SN', 'Osso Sterno',
        
        # Modulo Cranio-Facciale
        'Fascia cervicale superficiale DX', 'Fascia cervicale superficiale SN',
        'Sfenoide',
        'Capsula articolare temporomandibolare DX', 'Capsula articolare temporomandibolare SN',
        
        # Modulo Occipito-Cervico-Toracico
        'C1', 'C2',
        'Dura madre craniale DX', 'Dura madre craniale SN',
        'Dura madre spinale',
        'Fascia cervicale profonda',
        'Occipite'
    ])
    return nodi_ptf

def get_trigger_points_comuni():
    """Restituisce set di nodi comuni per trigger points (muscoli principalmente)"""
    # Trigger points comuni sono principalmente muscoli
    # Aggiungiamo anche alcuni nodi fasciali comuni
    trigger_points_termini = [
        'trapezio', 'scaleno', 'sternocleidomastoideo', 'sottoccipitale',
        'sovraspinato', 'infraspinato', 'sottoscapolare', 'bicipite', 'deltoide',
        'pettorale', 'intercostale', 'quadrato lombare', 'erettore spinale',
        'psoas', 'piriforme', 'gluteo', 'tensore fascia lata',
        'vasto mediale', 'vasto laterale', 'gastrocnemio', 'soleo',
        'tibiale anteriore', 'peroneo'
    ]
    return trigger_points_termini

def determina_tipi_supportati(row, nodi_ptf, trigger_points_termini):
    """
    Determina quali tipi di rilevazione supporta un nodo
    
    Args:
        row: Riga del DataFrame
        nodi_ptf: Set di nodi PTF
        trigger_points_termini: Lista di termini comuni per trigger points
    
    Returns:
        Stringa con tipi supportati separati da virgola
    """
    tipi = []
    nome_nodo = str(row['Nome_Nodo']).strip()
    tipo_tessuto = str(row['Tipo_Tessuto']).strip().lower()
    tipo_nodo = str(row['Tipo_Nodo']).strip()
    
    # 1. PTF: Se nodo è nella lista PTF
    if nome_nodo in nodi_ptf:
        tipi.append('PTF')
    
    # 2. Disfunzione_Somatica: Se nodo è "Specifico"
    if tipo_nodo == 'Specifico':
        tipi.append('Disfunzione_Somatica')
    
    # 3. Trigger_Point: Se è un muscolo o contiene termini comuni
    nome_lower = nome_nodo.lower()
    
    # Verifica se è un muscolo
    if 'muscolo' in tipo_tessuto or 'm.' in nome_lower or 'muscolo' in nome_lower:
        tipi.append('Trigger_Point')
    # Verifica se contiene termini comuni per trigger points
    elif any(term in nome_lower for term in trigger_points_termini):
        tipi.append('Trigger_Point')
    # Verifica se è un nodo fasciale comune per trigger points
    elif 'fascia' in nome_lower and ('cervicale' in nome_lower or 'toracolombare' in nome_lower):
        tipi.append('Trigger_Point')
    
    # Se nessun tipo, default a PTF (per compatibilità)
    if not tipi:
        tipi.append('PTF')
    
    return ','.join(tipi)

def main():
    """Aggiorna la tabella master aggiungendo colonna Tipi_Rilevazione_Supportati"""
    
    # Path file
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    master_path = os.path.join(root_dir, 'tabella_master_nodi_DEFINITIVA.csv')
    
    if not os.path.exists(master_path):
        print(f"❌ File non trovato: {master_path}")
        return
    
    print(f"📖 Caricamento: {master_path}")
    df = pd.read_csv(master_path, encoding='utf-8')
    print(f"✅ Caricate {len(df)} righe")
    
    # Verifica se colonna esiste già
    if 'Tipi_Rilevazione_Supportati' in df.columns:
        print("⚠️ Colonna 'Tipi_Rilevazione_Supportati' già presente. Aggiornamento valori...")
    else:
        print("➕ Aggiunta colonna 'Tipi_Rilevazione_Supportati'")
    
    # Carica set di riferimento
    nodi_ptf = get_nodi_ptf()
    trigger_points_termini = get_trigger_points_comuni()
    
    print(f"📊 Nodi PTF: {len(nodi_ptf)}")
    print(f"📊 Termini Trigger Points: {len(trigger_points_termini)}")
    
    # Applica funzione a ogni riga
    print("🔄 Calcolo tipi supportati per ogni nodo...")
    df['Tipi_Rilevazione_Supportati'] = df.apply(
        lambda row: determina_tipi_supportati(row, nodi_ptf, trigger_points_termini),
        axis=1
    )
    
    # Statistiche
    print("\n📈 Statistiche:")
    for tipo in ['PTF', 'Disfunzione_Somatica', 'Trigger_Point']:
        count = df['Tipi_Rilevazione_Supportati'].str.contains(tipo).sum()
        print(f"  - {tipo}: {count} nodi")
    
    # Conta combinazioni
    print("\n📊 Combinazioni più comuni:")
    combinazioni = df['Tipi_Rilevazione_Supportati'].value_counts().head(10)
    for combo, count in combinazioni.items():
        print(f"  - {combo}: {count} nodi")
    
    # Salva backup
    backup_path = master_path.replace('.csv', '_backup.csv')
    print(f"\n💾 Creazione backup: {backup_path}")
    df_backup = pd.read_csv(master_path, encoding='utf-8')
    df_backup.to_csv(backup_path, index=False, encoding='utf-8')
    print("✅ Backup creato")
    
    # Salva file aggiornato
    print(f"\n💾 Salvataggio file aggiornato: {master_path}")
    df.to_csv(master_path, index=False, encoding='utf-8')
    print("✅ File aggiornato con successo!")
    
    # Mostra esempio
    print("\n📋 Esempio nodi aggiornati:")
    print(df[['Nome_Nodo', 'Tipo_Tessuto', 'Tipi_Rilevazione_Supportati']].head(10).to_string())

if __name__ == '__main__':
    main()
