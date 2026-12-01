"""
API REST per App Anagrafica
Espone endpoint per comunicazione con App Clinica
"""

from flask import Flask, request, jsonify
from functools import wraps
import os
from typing import Optional
from core.database import DatabaseManager
from models.anagrafica import AnagraficaModel
from core.logger import get_logger

# Inizializza Flask app
app = Flask(__name__)
app.config['JSON_SORT_KEYS'] = False

# Inizializza database e modelli
DB_PATH = os.getenv('ANAGRAFICA_DB_PATH', 'data/anetomy_anagrafica.db')
db_manager = DatabaseManager(DB_PATH)
anagrafica_model = AnagraficaModel(db_manager)
logger = get_logger('anetomy.anagrafica_api')

# API Key per autenticazione (in produzione usare sistema più sicuro)
API_KEY = os.getenv('ANAGRAFICA_API_KEY', 'your-secret-api-key-here')


def require_api_key(f):
    """Decorator per richiedere API key"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('X-API-Key') or request.args.get('api_key')
        if not api_key or api_key != API_KEY:
            return jsonify({'error': 'API key mancante o non valida'}), 401
        return f(*args, **kwargs)
    return decorated_function


@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'ok',
        'service': 'anagrafica_api',
        'database': 'connected' if os.path.exists(DB_PATH) else 'not_found'
    })


@app.route('/api/paziente/<codice_paziente>', methods=['GET'])
@require_api_key
def get_paziente(codice_paziente: str):
    """
    Ottiene dati anagrafici per un codice paziente
    
    GET /api/paziente/{codice_paziente}
    Headers: X-API-Key: {api_key}
    """
    try:
        paziente = anagrafica_model.get_paziente_by_codice(codice_paziente)
        
        if not paziente:
            return jsonify({
                'error': 'Paziente non trovato',
                'codice_paziente': codice_paziente
            }), 404
        
        # Rimuovi campi sensibili se necessario
        return jsonify(paziente), 200
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_get_paziente',
            context={'codice_paziente': codice_paziente}
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


@app.route('/api/paziente/<codice_paziente>/exists', methods=['GET'])
@require_api_key
def paziente_exists(codice_paziente: str):
    """
    Verifica se un codice paziente esiste
    
    GET /api/paziente/{codice_paziente}/exists
    Headers: X-API-Key: {api_key}
    """
    try:
        paziente = anagrafica_model.get_paziente_by_codice(codice_paziente)
        return jsonify({
            'exists': paziente is not None,
            'codice_paziente': codice_paziente
        }), 200
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_paziente_exists',
            context={'codice_paziente': codice_paziente}
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


@app.route('/api/paziente', methods=['POST'])
@require_api_key
def create_paziente():
    """
    Crea nuovo paziente anagrafico
    
    POST /api/paziente
    Headers: X-API-Key: {api_key}
    Body: {
        "codice_paziente": "P-XXXXXX",
        "nome": "Mario",
        "cognome": "Rossi",
        ...
    }
    """
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'Body richiesto'}), 400
        
        codice_paziente = data.get('codice_paziente')
        if not codice_paziente:
            return jsonify({'error': 'codice_paziente richiesto'}), 400
        
        # Verifica che non esista già
        if anagrafica_model.get_paziente_by_codice(codice_paziente):
            return jsonify({
                'error': 'Paziente già esistente',
                'codice_paziente': codice_paziente
            }), 409
        
        successo, err_msg = anagrafica_model.crea_paziente_anagrafico(
            codice_paziente=codice_paziente,
            dati_anagrafici=data,
            user_id=None  # API non ha user_id
        )

        if successo:
            return jsonify({
                'message': 'Paziente creato con successo',
                'codice_paziente': codice_paziente
            }), 201

        err = err_msg or 'Errore nella creazione paziente'
        if any(
            s in err
            for s in ('imprevisto', 'supporto', 'salvataggio su database')
        ):
            return jsonify({'error': err}), 500
        return jsonify({'error': err}), 400
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_create_paziente'
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


@app.route('/api/paziente/<codice_paziente>', methods=['PUT'])
@require_api_key
def update_paziente(codice_paziente: str):
    """
    Aggiorna dati anagrafici paziente
    
    PUT /api/paziente/{codice_paziente}
    Headers: X-API-Key: {api_key}
    Body: {
        "nome": "Mario",
        "cognome": "Rossi",
        ...
    }
    """
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'Body richiesto'}), 400
        
        successo = anagrafica_model.aggiorna_paziente_anagrafico(
            codice_paziente=codice_paziente,
            dati_aggiornati=data,
            user_id=None
        )
        
        if successo:
            return jsonify({
                'message': 'Paziente aggiornato con successo',
                'codice_paziente': codice_paziente
            }), 200
        else:
            return jsonify({
                'error': 'Paziente non trovato o errore nell\'aggiornamento',
                'codice_paziente': codice_paziente
            }), 404
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_update_paziente',
            context={'codice_paziente': codice_paziente}
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


@app.route('/api/pazienti/codici', methods=['GET'])
@require_api_key
def get_codici_pazienti():
    """
    Ottiene lista di tutti i codici paziente
    
    GET /api/pazienti/codici
    Headers: X-API-Key: {api_key}
    """
    try:
        # Implementazione semplificata - in produzione usare paginazione
        with db_manager.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT codice_paziente 
                FROM pazienti_anagrafica 
                WHERE data_eliminazione IS NULL
            ''')
            
            codici = [row[0] for row in cursor.fetchall()]
            
            return jsonify({
                'codici': codici,
                'totale': len(codici)
            }), 200
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_get_codici'
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


@app.route('/api/pazienti/cerca', methods=['POST'])
@require_api_key
def cerca_pazienti():
    """
    Cerca pazienti per criteri
    
    POST /api/pazienti/cerca
    Headers: X-API-Key: {api_key}
    Body: {
        "nome": "Mario",
        "cognome": "Rossi",
        "codice_fiscale": "RSSMRA...",
        "telefono": "1234567890",
        "email": "mario@example.com"
    }
    """
    try:
        data = request.get_json() or {}
        
        risultati = anagrafica_model.cerca_paziente(
            nome=data.get('nome'),
            cognome=data.get('cognome'),
            codice_fiscale=data.get('codice_fiscale'),
            telefono=data.get('telefono'),
            email=data.get('email'),
            limit=data.get('limit', 20)
        )
        
        return jsonify({
            'risultati': risultati,
            'totale': len(risultati)
        }), 200
        
    except Exception as e:
        logger.log_error(
            error=e,
            action='api_cerca_pazienti'
        )
        return jsonify({
            'error': 'Errore interno del server',
            'message': str(e)
        }), 500


if __name__ == '__main__':
    # Per sviluppo locale
    app.run(host='0.0.0.0', port=8502, debug=True)
