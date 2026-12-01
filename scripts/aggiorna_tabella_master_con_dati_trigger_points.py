"""
Script per aggiungere colonne trigger points alla tabella master
e popolarle con dati basati sulle sezioni anatomiche
"""
import pandas as pd
import os
import sys

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Mappatura muscoli → dati trigger points (basata sulle immagini fornite)
TRIGGER_POINTS_DATA = {
    # Sezione 2: Dolore al capo e al collo
    "Trapezio": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Posteriore collo → tempia → spalla",
        "descrizione": "Dolore al collo posteriore, tempia, spalla e parte superiore della schiena"
    },
    "Sternocleidomastoideo": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Collo anteriore → fronte → orecchio",
        "descrizione": "Dolore al collo anteriore, fronte, intorno all'occhio, orecchio"
    },
    "Massetere": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Mascella → orecchio → denti inferiori",
        "descrizione": "Dolore alla mascella, orecchio, denti inferiori"
    },
    "Temporale": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Tempia → sopracciglio → denti superiori",
        "descrizione": "Dolore alla tempia, sopracciglio, denti superiori"
    },
    "Suboccipitali": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Base cranio → tempia → fronte → occhio",
        "descrizione": "Dolore alla base del cranio, tempia, fronte, intorno all'occhio"
    },
    "Splenio della testa": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Collo posteriore superiore → vertice → dietro occhio",
        "descrizione": "Dolore al collo posteriore superiore, vertice del cranio, dietro l'occhio"
    },
    "Splenio del collo": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Collo posteriore medio → scapola",
        "descrizione": "Dolore al collo posteriore medio e regione scapolare"
    },
    "Elevatore della scapola": {
        "sezione": "Sezione 2: Dolore al capo e al collo",
        "pattern": "Scapola superiore mediale → collo",
        "descrizione": "Dolore alla scapola superiore mediale e collo"
    },
    
    # Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore
    "Tricipite brachiale": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Braccio posteriore → gomito → avambraccio",
        "descrizione": "Dolore al braccio posteriore, gomito, avambraccio posteriore"
    },
    "Deltoide": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla anteriore/laterale/posteriore → braccio",
        "descrizione": "Dolore alla spalla (anteriore, laterale o posteriore) e braccio"
    },
    "Infraspinato": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla posteriore → braccio laterale",
        "descrizione": "Dolore alla spalla posteriore (fossa infraspinata) e braccio laterale"
    },
    "Sovraspinato": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla superiore → braccio laterale",
        "descrizione": "Dolore alla spalla superiore (fossa sovraspinata) e braccio laterale"
    },
    "Bicipite brachiale": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Braccio anteriore → gomito → avambraccio",
        "descrizione": "Dolore al braccio anteriore, gomito, avambraccio anteriore"
    },
    "Brachiale": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Braccio anteriore → gomito",
        "descrizione": "Dolore al braccio anteriore e gomito"
    },
    "Coracobrachiale": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Braccio mediale → spalla anteriore",
        "descrizione": "Dolore al braccio mediale e spalla anteriore"
    },
    "Romboide": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Scapola mediale → schiena superiore",
        "descrizione": "Dolore alla scapola mediale e schiena superiore"
    },
    "Sottoscapolare": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla anteriore → braccio → spalla posteriore",
        "descrizione": "Dolore alla spalla anteriore, braccio, estendendosi alla spalla posteriore"
    },
    "Grande rotondo": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla posteriore → braccio mediale (ascella)",
        "descrizione": "Dolore alla spalla posteriore e braccio mediale, vicino all'ascella"
    },
    "Grande dorsale": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Tronco laterale → ascella → braccio mediale",
        "descrizione": "Dolore al tronco laterale, dall'addome inferiore all'ascella e braccio mediale"
    },
    "Piccolo rotondo": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Spalla posteriore → braccio laterale",
        "descrizione": "Dolore alla spalla posteriore e braccio laterale"
    },
    "Scaleni": {
        "sezione": "Sezione 3: Dolore al rachide toracico alto, spalla e arto superiore",
        "pattern": "Collo laterale → torace anteriore → braccio mediale",
        "descrizione": "Dolore al collo laterale, torace anteriore, braccio mediale"
    },
    
    # Sezione 4: Dolore all'avambraccio, al polso e alla mano
    "Flessore radiale del carpo": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Polso anteriore → base del pollice",
        "descrizione": "Dolore al polso anteriore e base del pollice"
    },
    "Flessore ulnare del carpo": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Polso ulnare → mignolo",
        "descrizione": "Dolore al polso ulnare e mignolo"
    },
    "Estensore radiale del carpo": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Polso dorsale → pollice",
        "descrizione": "Dolore al polso dorsale e pollice"
    },
    "Estensore ulnare del carpo": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Polso ulnare → mano",
        "descrizione": "Dolore al polso ulnare e mano"
    },
    "Supinatore": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Gomito laterale → avambraccio posteriore",
        "descrizione": "Dolore al gomito laterale e avambraccio posteriore"
    },
    "Pronatore rotondo": {
        "sezione": "Sezione 4: Dolore all'avambraccio, al polso e alla mano",
        "pattern": "Avambraccio anteriore → gomito",
        "descrizione": "Dolore all'avambraccio anteriore estendendosi verso il gomito"
    },
    
    # Sezione 5: Dolore al tronco e al bacino
    "Ileopsoas": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Addome inferiore → coscia interna → lombare",
        "descrizione": "Dolore all'addome inferiore, coscia interna, regione lombare"
    },
    "Quadrato dei lombi": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Lombare → gluteo → coscia esterna → inguine",
        "descrizione": "Dolore alla regione lombare, gluteo, coscia esterna, inguine"
    },
    "Piriforme": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Gluteo → coscia posteriore → gamba (simula sciatica)",
        "descrizione": "Dolore al gluteo, coscia posteriore, a volte irradiato lungo la gamba (simula sciatica)"
    },
    "Retto addominale": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Addome superiore/inferiore",
        "descrizione": "Dolore lungo il muscolo retto addominale, particolarmente nelle regioni superiore e inferiore"
    },
    "Obliquo addominale": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Addome laterale → inguine → lombare",
        "descrizione": "Dolore all'addome laterale, inguine, estendendosi alla regione lombare"
    },
    "Erettore della colonna": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Colonna vertebrale → gluteo",
        "descrizione": "Dolore lungo la colonna vertebrale (toracica, lombare) e gluteo"
    },
    "Grande pettorale": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Torace → spalla anteriore → braccio",
        "descrizione": "Dolore al torace, spalla anteriore, estendendosi lungo il braccio"
    },
    "Piccolo pettorale": {
        "sezione": "Sezione 5: Dolore al tronco e al bacino",
        "pattern": "Spalla anteriore → torace → braccio fino alla mano",
        "descrizione": "Dolore alla spalla anteriore, torace, estendendosi lungo il braccio fino alla mano"
    },
    
    # Sezione 6: Dolore all'anca, coscia e ginocchio
    "Vasto laterale": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia laterale → ginocchio",
        "descrizione": "Dolore alla coscia laterale e intorno al ginocchio"
    },
    "Vasto mediale": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia mediale → ginocchio mediale",
        "descrizione": "Dolore alla coscia mediale e ginocchio mediale"
    },
    "Vasto intermedio": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia anteriore diffuso",
        "descrizione": "Dolore diffuso alla coscia anteriore"
    },
    "Retto femorale": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia anteriore → ginocchio",
        "descrizione": "Dolore alla coscia anteriore e intorno al ginocchio"
    },
    "Ischiocrurali": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia posteriore → dietro ginocchio → polpaccio",
        "descrizione": "Dolore alla coscia posteriore, dietro il ginocchio, polpaccio"
    },
    "Grande gluteo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Gluteo → coscia posteriore",
        "descrizione": "Dolore al gluteo e coscia posteriore"
    },
    "Medio gluteo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Anca laterale → gluteo → coscia laterale",
        "descrizione": "Dolore all'anca laterale, gluteo, a volte lungo la coscia laterale"
    },
    "Piccolo gluteo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Anca laterale → gluteo → coscia laterale → ginocchio/polpaccio",
        "descrizione": "Dolore all'anca laterale, gluteo, estendendosi lungo la coscia laterale fino al ginocchio e polpaccio"
    },
    "Tensore della fascia lata": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Anca laterale → coscia laterale superiore",
        "descrizione": "Dolore all'anca laterale e coscia laterale superiore"
    },
    "Pettineo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Inguine → coscia interna superiore",
        "descrizione": "Dolore all'inguine e coscia interna superiore"
    },
    "Gracile": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia interna → ginocchio",
        "descrizione": "Dolore lungo la coscia interna estendendosi verso il ginocchio"
    },
    "Grande adduttore": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia interna",
        "descrizione": "Dolore lungo la coscia interna"
    },
    "Adduttore breve e lungo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Inguine → coscia interna",
        "descrizione": "Dolore all'inguine e coscia interna"
    },
    "Popliteo": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Dietro ginocchio",
        "descrizione": "Dolore direttamente dietro il ginocchio"
    },
    "Sartorio": {
        "sezione": "Sezione 6: Dolore all'anca, coscia e ginocchio",
        "pattern": "Coscia anteriore/mediale → ginocchio",
        "descrizione": "Dolore lungo la coscia anteriore e mediale estendendosi verso il ginocchio"
    },
    
    # Sezione 7: Dolore a gamba, caviglia e piede
    "Gastrocnemio": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Polpaccio superiore → caviglia",
        "descrizione": "Dolore al polpaccio superiore e caviglia"
    },
    "Soleo": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Polpaccio inferiore → tallone",
        "descrizione": "Dolore al polpaccio inferiore e tallone"
    },
    "Tibiale anteriore": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Stinco anteriore → dorso del piede",
        "descrizione": "Dolore allo stinco anteriore e dorso del piede"
    },
    "Tibiale posteriore": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Polpaccio mediale-posteriore → arco plantare",
        "descrizione": "Dolore al polpaccio mediale-posteriore e arco plantare"
    },
    "Peronei": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Gamba laterale → caviglia laterale",
        "descrizione": "Dolore alla gamba laterale e caviglia laterale"
    },
    "Flessore lungo delle dita": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Stinco anteriore → dorso delle dita",
        "descrizione": "Dolore allo stinco anteriore e dorso delle dita"
    },
    "Flessore lungo dell'alluce": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Stinco anteriore → dorso dell'alluce",
        "descrizione": "Dolore allo stinco anteriore e dorso dell'alluce"
    },
    "Estensore lungo delle dita": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Stinco anteriore → dorso delle dita",
        "descrizione": "Dolore allo stinco anteriore e dorso delle dita"
    },
    "Estensore lungo dell'alluce": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Stinco anteriore → dorso dell'alluce",
        "descrizione": "Dolore allo stinco anteriore e dorso dell'alluce"
    },
    "Plantare": {
        "sezione": "Sezione 7: Dolore a gamba, caviglia e piede",
        "pattern": "Polpaccio posteriore superiore",
        "descrizione": "Dolore al polpaccio posteriore superiore"
    },
}

def normalizza_nome_muscolo(nome_nodo):
    """Normalizza il nome del nodo per il matching con TRIGGER_POINTS_DATA"""
    nome_lower = nome_nodo.lower()
    
    # Rimuovi prefissi comuni e parentesi
    nome_clean = nome_lower.replace('m.', '').replace('muscolo', '').replace('muscolo ', '').strip()
    nome_clean = nome_clean.replace('(', '').replace(')', '').strip()
    nome_clean = nome_clean.replace('dx', '').replace('sn', '').replace('destro', '').replace('sinistro', '').strip()
    
    # Mapping specifici per matching
    mapping = {
        'trapezio': 'Trapezio',
        'sternocleidomastoideo': 'Sternocleidomastoideo',
        'massetere': 'Massetere',
        'temporale': 'Temporale',
        'suboccipitale': 'Suboccipitali',
        'suboccipitali': 'Suboccipitali',
        'tricipite': 'Tricipite brachiale',
        'tricipite brachiale': 'Tricipite brachiale',
        'deltoide': 'Deltoide',
        'infraspinato': 'Infraspinato',
        'sovraspinato': 'Sovraspinato',
        'bicipite': 'Bicipite brachiale',
        'bicipite brachiale': 'Bicipite brachiale',
        'brachiale': 'Brachiale',
        'coracobrachiale': 'Coracobrachiale',
        'romboide': 'Romboide',
        'sottoscapolare': 'Sottoscapolare',
        'grande rotondo': 'Grande rotondo',
        'grande dorsale': 'Grande dorsale',
        'piccolo rotondo': 'Piccolo rotondo',
        'scaleno': 'Scaleni',
        'scaleni': 'Scaleni',
        'flessore radiale del carpo': 'Flessore radiale del carpo',
        'flessore ulnare del carpo': 'Flessore ulnare del carpo',
        'estensore radiale del carpo': 'Estensore radiale del carpo',
        'estensore ulnare del carpo': 'Estensore ulnare del carpo',
        'supinatore': 'Supinatore',
        'pronatore rotondo': 'Pronatore rotondo',
        'ileopsoas': 'Ileopsoas',
        'psoas': 'Ileopsoas',
        'quadrato lombare': 'Quadrato dei lombi',
        'quadrato dei lombi': 'Quadrato dei lombi',
        'piriforme': 'Piriforme',
        'retto addominale': 'Retto addominale',
        'obliquo addominale': 'Obliquo addominale',
        'erettore spinale': 'Erettore della colonna',
        'erettore della colonna': 'Erettore della colonna',
        'grande pettorale': 'Grande pettorale',
        'piccolo pettorale': 'Piccolo pettorale',
        'vasto laterale': 'Vasto laterale',
        'vasto mediale': 'Vasto mediale',
        'vasto intermedio': 'Vasto intermedio',
        'retto femorale': 'Retto femorale',
        'ischiocrurali': 'Ischiocrurali',
        'grande gluteo': 'Grande gluteo',
        'medio gluteo': 'Medio gluteo',
        'piccolo gluteo': 'Piccolo gluteo',
        'tensore fascia lata': 'Tensore della fascia lata',
        'tensore della fascia lata': 'Tensore della fascia lata',
        'pettineo': 'Pettineo',
        'gracile': 'Gracile',
        'grande adduttore': 'Grande adduttore',
        'adduttore': 'Grande adduttore',
        'popliteo': 'Popliteo',
        'sartorio': 'Sartorio',
        'gastrocnemio': 'Gastrocnemio',
        'soleo': 'Soleo',
        'tibiale anteriore': 'Tibiale anteriore',
        'tibiale posteriore': 'Tibiale posteriore',
        'peroneo': 'Peronei',
        'peronei': 'Peronei',
        'flessore lungo delle dita': 'Flessore lungo delle dita',
        'flessore lungo dell\'alluce': 'Flessore lungo dell\'alluce',
        'estensore lungo delle dita': 'Estensore lungo delle dita',
        'estensore lungo dell\'alluce': 'Estensore lungo dell\'alluce',
        'plantare': 'Plantare',
    }
    
    # Cerca match esatto
    for key, value in mapping.items():
        if key in nome_clean:
            return value
    
    # Prova matching parziale
    for tp_name in TRIGGER_POINTS_DATA.keys():
        if tp_name.lower() in nome_clean or nome_clean in tp_name.lower():
            return tp_name
    
    return None

def main():
    """Aggiunge colonne trigger points alla tabella master"""
    
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    master_path = os.path.join(root_dir, 'tabella_master_nodi_DEFINITIVA.csv')
    
    if not os.path.exists(master_path):
        print(f"❌ File non trovato: {master_path}")
        return
    
    print(f"📖 Caricamento: {master_path}")
    df = pd.read_csv(master_path, encoding='utf-8')
    print(f"✅ Caricate {len(df)} righe")
    
    # Aggiungi colonne se non esistono
    nuove_colonne = {
        'Sezione_Anatomica_TP': '',
        'Pattern_Dolore_Riferito': '',
        'Descrizione_Dolore_Riferito': ''
    }
    
    for col in nuove_colonne.keys():
        if col not in df.columns:
            df[col] = nuove_colonne[col]
            print(f"➕ Aggiunta colonna: {col}")
        else:
            print(f"⚠️ Colonna {col} già presente")
    
    # Popola colonne per nodi che supportano Trigger_Point
    print("\n🔄 Popolamento dati trigger points...")
    count_popolati = 0
    
    for idx, row in df.iterrows():
        # Verifica se supporta Trigger_Point
        tipi_supportati = str(row.get('Tipi_Rilevazione_Supportati', '')).strip()
        if 'Trigger_Point' not in tipi_supportati:
            continue
        
        nome_nodo = str(row['Nome_Nodo']).strip()
        tipo_tessuto = str(row.get('Tipo_Tessuto', '')).strip().lower()
        
        # Verifica se è un muscolo o tessuto rilevante
        if 'muscolo' not in tipo_tessuto and 'm.' not in nome_nodo.lower():
            # Alcuni trigger points possono essere in tessuti fasciali
            if 'fascia' not in tipo_tessuto.lower():
                continue
        
        # Cerca match nel dizionario
        muscolo_match = normalizza_nome_muscolo(nome_nodo)
        
        if muscolo_match and muscolo_match in TRIGGER_POINTS_DATA:
            tp_data = TRIGGER_POINTS_DATA[muscolo_match]
            df.at[idx, 'Sezione_Anatomica_TP'] = tp_data['sezione']
            df.at[idx, 'Pattern_Dolore_Riferito'] = tp_data['pattern']
            df.at[idx, 'Descrizione_Dolore_Riferito'] = tp_data['descrizione']
            count_popolati += 1
            print(f"  ✓ {nome_nodo} → {muscolo_match}")
    
    print(f"\n✅ Popolati {count_popolati} nodi con dati trigger points")
    
    # Statistiche per sezione
    print("\n📊 Statistiche per sezione:")
    sezioni = df['Sezione_Anatomica_TP'].value_counts()
    for sezione, count in sezioni.items():
        if sezione:
            print(f"  - {sezione}: {count} nodi")
    
    # Backup
    backup_path = master_path.replace('.csv', '_backup.csv')
    print(f"\n💾 Creazione backup: {backup_path}")
    if os.path.exists(backup_path):
        os.remove(backup_path)
    df_backup = pd.read_csv(master_path, encoding='utf-8')
    df_backup.to_csv(backup_path, index=False, encoding='utf-8')
    print("✅ Backup creato")
    
    # Salva file aggiornato
    print(f"\n💾 Salvataggio file aggiornato: {master_path}")
    df.to_csv(master_path, index=False, encoding='utf-8')
    print("✅ File aggiornato con successo!")

if __name__ == '__main__':
    main()
