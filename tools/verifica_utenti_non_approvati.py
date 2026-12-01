"""
Script per verificare utenti con contratti approvati ma user_status_legale non 'Approved'
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import Config
from core.database import DatabaseManager

print("=" * 70)
print("VERIFICA UTENTI CON CONTRATTI APPROVATI MA NON APPROVATI")
print("=" * 70)
print()

db = DatabaseManager(Config.DB_PATH)

with db.get_connection() as conn:
    cursor = conn.cursor()
    
    # Trova utenti con contratti approvati ma user_status_legale non 'Approved'
    print("1. Utenti con contratti approvati ma user_status_legale != 'Approved':")
    cursor.execute('''
        SELECT DISTINCT u.id, u.username, u.user_status_legale, u.fase_progetto
        FROM utenti u
        INNER JOIN contratti c ON u.id = c.user_id
        WHERE c.stato = 'Approvato'
        AND (u.user_status_legale IS NULL OR u.user_status_legale != 'Approved')
        ORDER BY u.id
    ''')
    problematic_users = cursor.fetchall()
    
    if problematic_users:
        print(f"   Trovati {len(problematic_users)} utenti:")
        for user_id, username, status, fase in problematic_users:
            print(f"     ID {user_id} ({username}): user_status_legale = {repr(status)}, fase = {fase}")
            
            # Verifica quali contratti sono approvati
            cursor.execute('''
                SELECT tipo_documento, stato, data_approvazione
                FROM contratti
                WHERE user_id = ? AND stato = 'Approvato'
            ''', (user_id,))
            contratti = cursor.fetchall()
            print(f"       Contratti approvati: {len(contratti)}")
            for tipo, stato, data in contratti:
                print(f"         - {tipo}: {stato} (data: {data})")
    else:
        print("   Nessun utente trovato")
    print()
    
    # Verifica Fase 1: NDA + Contratto
    print("2. Verifica utenti Fase 1 con NDA + Contratto approvati:")
    cursor.execute('''
        SELECT u.id, u.username, u.user_status_legale,
               COUNT(CASE WHEN c.tipo_documento IN ('nda', 'contratto_co_sviluppo') AND c.stato = 'Approvato' THEN 1 END) as contratti_approvati
        FROM utenti u
        LEFT JOIN contratti c ON u.id = c.user_id
        WHERE u.fase_progetto = 'Fase 1' OR u.fase_progetto IS NULL
        GROUP BY u.id, u.username, u.user_status_legale
        HAVING contratti_approvati >= 2 AND (u.user_status_legale IS NULL OR u.user_status_legale != 'Approved')
    ''')
    fase1_problematic = cursor.fetchall()
    
    if fase1_problematic:
        print(f"   Trovati {len(fase1_problematic)} utenti Fase 1:")
        for user_id, username, status, count in fase1_problematic:
            print(f"     ID {user_id} ({username}): {count} contratti approvati, user_status_legale = {repr(status)}")
    else:
        print("   Nessun utente Fase 1 trovato")
    print()
    
    # Verifica Fase 2: quattro tipi distinti approvati (Contratto, NDA, Nomina, Integrazione registro)
    print("3. Verifica utenti Fase 2 con tutti i contratti approvati:")
    cursor.execute('''
        SELECT u.id, u.username, u.user_status_legale,
               COUNT(DISTINCT CASE WHEN c.tipo_documento IN (
                   'contratto_co_sviluppo', 'nda', 'nomina_responsabile', 'integrazione_registro'
               ) AND c.stato = 'Approvato' THEN c.tipo_documento END) as tipi_approvati
        FROM utenti u
        LEFT JOIN contratti c ON u.id = c.user_id
        WHERE u.fase_progetto = 'Fase 2'
        GROUP BY u.id, u.username, u.user_status_legale
        HAVING tipi_approvati >= 4 AND (u.user_status_legale IS NULL OR u.user_status_legale != 'Approved')
    ''')
    fase2_problematic = cursor.fetchall()
    
    if fase2_problematic:
        print(f"   Trovati {len(fase2_problematic)} utenti Fase 2:")
        for user_id, username, status, tipi_approvati in fase2_problematic:
            print(
                f"     ID {user_id} ({username}): {tipi_approvati} tipi documento approvati (su 4), "
                f"user_status_legale = {repr(status)}"
            )
    else:
        print("   Nessun utente Fase 2 trovato")
    print()

print("=" * 70)
print("RACCOMANDAZIONE")
print("=" * 70)
if problematic_users:
    print("⚠️  Trovati utenti con contratti approvati ma user_status_legale non 'Approved'")
    print("   Esegui lo script di correzione per aggiornare user_status_legale")
else:
    print("✅ Tutti gli utenti con contratti approvati hanno user_status_legale = 'Approved'")
