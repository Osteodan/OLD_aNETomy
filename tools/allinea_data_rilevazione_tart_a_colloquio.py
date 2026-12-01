"""
Script una tantum: allinea data_rilevazione in tart_rilevazioni alla data del colloquio.

Per ogni riga in tart_rilevazioni con colloquio_id non nullo, imposta
data_rilevazione = colloqui.data_colloquio (data della seduta/visita).

Così lo storico e l'analisi predittiva usano la data visita invece della data di analisi.
"""
import sys
import os

if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def main():
    try:
        from core.database import DatabaseManager
        from core.config import Config
        db_path = getattr(Config, 'DB_PATH', None) or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'anetomy_database.db'
        )
    except Exception as e:
        db_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'anetomy_database.db')
        from core.database import DatabaseManager

    if not os.path.exists(db_path):
        print(f"❌ Database non trovato: {db_path}")
        return 1

    db = DatabaseManager(db_path)
    with db.get_connection() as conn:
        cursor = conn.cursor()
        # Conta quante righe hanno colloquio_id non nullo
        cursor.execute(
            'SELECT COUNT(*) FROM tart_rilevazioni WHERE colloquio_id IS NOT NULL'
        )
        total = cursor.fetchone()[0]
        if total == 0:
            print("ℹ️ Nessuna rilevazione TART con colloquio_id da aggiornare.")
            return 0

        # Aggiorna data_rilevazione con data_colloquio del colloquio collegato
        cursor.execute('''
            UPDATE tart_rilevazioni
            SET data_rilevazione = (
                SELECT c.data_colloquio
                FROM colloqui c
                WHERE c.id = tart_rilevazioni.colloquio_id
                LIMIT 1
            )
            WHERE tart_rilevazioni.colloquio_id IS NOT NULL
              AND EXISTS (
                  SELECT 1 FROM colloqui c WHERE c.id = tart_rilevazioni.colloquio_id
              )
        ''')
        updated = cursor.rowcount
        conn.commit()
        print(f"✅ Aggiornate {updated} rilevazioni TART: data_rilevazione = data_colloquio (data seduta).")
        return 0

if __name__ == '__main__':
    sys.exit(main())
