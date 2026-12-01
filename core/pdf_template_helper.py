"""
Helper per generazione PDF legali con template Jinja2
"""
from jinja2 import Environment, FileSystemLoader, TemplateNotFound
from datetime import datetime
import os
from pathlib import Path

class PDFTemplateHelper:
    """Helper per caricare e renderizzare template PDF"""
    
    def __init__(self):
        # Trova la directory dei template (relativa a questo file)
        template_dir = Path(__file__).parent.parent / 'templates' / 'pdf_legali'
        self.env = Environment(
            loader=FileSystemLoader(str(template_dir)),
            autoescape=False  # Non serve autoescape per PDF
        )
    
    def render_template(self, template_name, context):
        """
        Renderizza un template con il contesto fornito
        
        Args:
            template_name: Nome del file template (es: 'informativa_paziente.html')
            context: Dizionario con i dati da inserire nel template
        
        Returns:
            Stringa HTML renderizzata
        """
        try:
            template = self.env.get_template(template_name)
            return template.render(**context)
        except TemplateNotFound:
            raise FileNotFoundError(f"Template '{template_name}' non trovato in templates/pdf_legali/")
        except Exception as e:
            raise Exception(f"Errore durante il rendering del template: {str(e)}")
    
    @staticmethod
    def prepare_titolare_context(user_data):
        """
        Prepara il contesto per il titolare del trattamento dai dati utente
        
        Args:
            user_data: Dizionario con i dati utente dal database
        
        Returns:
            Dizionario con i dati formattati per il template
        """
        nome_completo = f"{user_data.get('nome', '')} {user_data.get('cognome', '')}".strip()
        if not nome_completo:
            nome_completo = user_data.get('username', '')
        
        struttura = user_data.get('struttura', '')
        if struttura and nome_completo:
            nome_completo = f"{nome_completo} - {struttura}"
        elif struttura:
            nome_completo = struttura
        
        return {
            'nome_completo': nome_completo,
            'indirizzo': user_data.get('indirizzo_completo', ''),
            'partita_iva': user_data.get('partita_iva', ''),
            'codice_fiscale': user_data.get('codice_fiscale', ''),
            'telefono': user_data.get('telefono', ''),
            'email': user_data.get('email', ''),
            'pec': user_data.get('pec', ''),
            'codice_destinatario': user_data.get('codice_destinatario', ''),
        }
    
    @staticmethod
    def prepare_titolare_aps_context():
        """
        Prepara il contesto per il Titolare del Trattamento (APS) - Scenario B
        Usato per moduli consenso/informativa che devono indicare APS come Titolare
        
        Returns:
            Dizionario con i dati dell'APS come Titolare
        """
        from core.config import Config
        return Config.TITOLARE_TRATTAMENTO.copy()
    
    @staticmethod
    def prepare_responsabile_context():
        """
        Prepara il contesto per il responsabile del trattamento (dati hard-coded)
        NOTA: Usato solo per partner esterni (Università, FIFS) - Art. 28 GDPR
        
        Returns:
            Dizionario con i dati del responsabile
        """
        from core.config import Config
        return Config.RESPONSABILE_TRATTAMENTO.copy()
    
    @staticmethod
    def get_data_generazione():
        """Restituisce la data di generazione formattata"""
        return datetime.now().strftime('%d/%m/%Y')













