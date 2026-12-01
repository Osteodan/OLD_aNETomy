import streamlit as st
import base64
from datetime import datetime
import json
import time
import logging
import sys
import threading
from urllib.parse import quote
from core.config import Config
from core.database import DatabaseManager
from core.auth import AuthManager
from core.utils import BackupManager
from core.streamlit_compat import link_button_compat
from core.session_transfer import ANETOMY_SESSION_QUERY_PARAM, append_session_query_param, query_param_first

# Models
from models.pazienti import PazienteModel
from models.questionari_portale import QuestionariPortaleModel
from models.colloqui import ColloquioModel
from models.analisi import AnalisiModel
from models.followup import FollowupModel
# ✅ RIATTIVATO: Modulo TART per disfunzione somatica
from models.tart import TartModel
# ✅ RIATTIVATO: Modulo HRV per analisi neurovegetativa
from models.hrv_model import HRVModel
# ✅ Modulo Myoton per dati myotonometrici (MyotonPRO)
from models.myoton_model import MyotonModel
# ✅ Modulo Stabilometria per analisi posturale/equilibrio
from models.stabilometria_model import StabilometriaModel

# Services Gemini/WHO/Analysis: lazy in AnetomyApp (evitano ~5–10s all'handoff Anagrafica→Clinica)

# UI Pages
from ui.pages import (
    PaginaLogin,
    PaginaHome,
    PaginaNuovoPaziente,
    PaginaRicercaPaziente,
    PaginaNuovoColloquioUnificato,
)
# Import esplicito per evitare problemi di cache Streamlit
from ui.pages import PaginaMieiPazienti
# PaginaDashboardPaziente + pages_management: lazy (file pesanti)
from ui.components import UIComponents
from ui.page_state import SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG


class _LazyServiceProxy:
    """Proxy che istanzia il servizio solo al primo accesso attributo/metodo."""

    __slots__ = ("_factory", "_obj")

    def __init__(self, factory):
        object.__setattr__(self, "_factory", factory)
        object.__setattr__(self, "_obj", None)

    def _resolve(self):
        obj = object.__getattribute__(self, "_obj")
        if obj is None:
            obj = object.__getattribute__(self, "_factory")()
            object.__setattr__(self, "_obj", obj)
        return obj

    def __getattr__(self, name):
        return getattr(self._resolve(), name)

    def __bool__(self):
        return True


# ============================================================================
# CLASSE AnetomyApp
# ============================================================================
class AnetomyApp:
    """Applicazione principale aNETomy Clinic AI - Versione Dialogue-Based"""
    
    def __init__(self):
        # set_page_config è in main (prima di get_app): non va in cache_resource
        Config.init_session_state()

        # Su Windows, stdout/stderr possono usare encoding "charmap" (cp1252) e fallire con emoji/simboli.
        # Reconfigura in UTF-8 per evitare crash durante debug/log/print.
        self._setup_console_encoding()
        
        # Filtro per sopprimere errori MediaFileStorageError e Watchdog di Streamlit
        self._setup_streamlit_error_filter()
        
        # Sopprimi errori watchdog nei thread (Windows/OneDrive issue)
        self._setup_watchdog_error_suppression()
        
        # Inizializzazione database
        self.db = DatabaseManager(Config.DB_PATH)
        self.db.init_all_databases()
                      
        # Manager
        self.auth = AuthManager(self.db)
        self.backup_manager = BackupManager(self.db)
        
        # Models - Solo moduli core
        self.paziente_model = PazienteModel(self.db)
        self.questionari_portale_model = QuestionariPortaleModel(self.db)
        self.colloquio_model = ColloquioModel(self.db)
        self.analisi_model = AnalisiModel(self.db)
        self.followup_model = FollowupModel(self.db)
        # ✅ RIATTIVATO: TART model per disfunzione somatica
        self.tart_model = TartModel(self.db)
        # ✅ RIATTIVATO: HRV model per analisi neurovegetativa
        self.hrv_model = HRVModel(self.db)
        # ✅ Myoton model per dati myotonometrici (import CSV MyotonPRO)
        self.myoton_model = MyotonModel(self.db)
        # ✅ Stabilometria model per analisi posturale/equilibrio
        self.stabilometria_model = StabilometriaModel(self.db)

        # Services pesanti: creati al primo uso (dashboard handoff non deve caricare Gemini/SpaCy)
        self._gemini_service = None
        self._who_service = None
        self._analysis_service = None
        self._dialogue_manager = None
        self._context_builder = None
        self.analysis_service = _LazyServiceProxy(self._ensure_analysis_service)
        
        # UI Components
        self.ui_components = UIComponents()
        
        # INIZIALIZZAZIONE PAGINE
        self._init_pagine()

    def _ensure_gemini_service(self):
        if self._gemini_service is None:
            from services.gemini_service import GeminiService
            self._gemini_service = GeminiService(
                colloquio_model=self.colloquio_model, analisi_model=self.analisi_model
            )
        return self._gemini_service

    def _ensure_who_service(self):
        if self._who_service is None:
            from services.who_service import WHOService
            self._who_service = WHOService(db_manager=self.db)
        return self._who_service

    def _ensure_analysis_service(self):
        if self._analysis_service is None:
            from services.analysis_service import AnalysisService
            self._analysis_service = AnalysisService(
                self._ensure_gemini_service(),
                self._ensure_who_service(),
                hrv_model=self.hrv_model,
                tart_model=self.tart_model,
            )
        return self._analysis_service

    @property
    def gemini_service(self):
        return self._ensure_gemini_service()

    @property
    def who_service(self):
        return self._ensure_who_service()

    @property
    def dialogue_manager(self):
        if self._dialogue_manager is None:
            from clinical_dialogue_core.dialogue_manager import ClinicalDialogueManager
            self._dialogue_manager = ClinicalDialogueManager(
                self.db, self.paziente_model, self.colloquio_model
            )
        return self._dialogue_manager

    @property
    def context_builder(self):
        if self._context_builder is None:
            from clinical_dialogue_core.clinical_context_builder import ClinicalContextBuilder
            self._context_builder = ClinicalContextBuilder(
                self.db, self.paziente_model, self.colloquio_model, self.analisi_model
            )
        return self._context_builder

    def _setup_console_encoding(self):
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
            if hasattr(sys.stderr, "reconfigure"):
                sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            # Non bloccare mai l'avvio dell'app per un problema di encoding della console
            pass
    
    def _init_pagine(self):
        """Inizializza le pagine core; admin/compliance e Nuovo Colloquio in lazy."""
        self.pagine = {
            '🏠 Home': PaginaHome(),
            '👥 I Miei Pazienti': PaginaMieiPazienti(self.paziente_model, self.analisi_model, self.hrv_model),
            '👤 Nuovo Paziente': PaginaNuovoPaziente(self.paziente_model),
            '🔍 Cerca Paziente': PaginaRicercaPaziente(self.paziente_model),
        }
        # Factory: evita import pages_management + Gemini all'avvio / handoff dashboard
        self._pagine_lazy_factories = {
            '🎙️ Nuovo Colloquio': lambda: PaginaNuovoColloquioUnificato(
                self.colloquio_model,
                self.analysis_service,
                self.analisi_model,
            ),
            '👥 Gestione Utenti': self._factory_gestione_utenti,
            '💾 Backup': self._factory_backup,
            '📚 Gestione Apprendimenti': self._factory_apprendimenti,
            '🛡️ Dashboard Compliance': self._factory_compliance,
            '🔬 Gestione Fasi': self._factory_fasi,
            'Statistiche': self._factory_statistiche,
        }

    def _factory_gestione_utenti(self):
        from ui.pages_management import PaginaGestioneUtenti
        return PaginaGestioneUtenti(self.auth)

    def _factory_backup(self):
        from ui.pages_management import PaginaBackup
        return PaginaBackup(self.backup_manager, self.auth, self.paziente_model)

    def _factory_apprendimenti(self):
        from ui.pages_management import PaginaGestioneApprendimenti
        return PaginaGestioneApprendimenti(self.db, self.auth)

    def _factory_compliance(self):
        from ui.pages_management import PaginaDashboardCompliance
        return PaginaDashboardCompliance(self.auth, self.db)

    def _factory_fasi(self):
        from ui.pages_management import PaginaGestioneFasi
        return PaginaGestioneFasi(self.auth, self.db)

    def _factory_statistiche(self):
        from ui.pages_management import PaginaStatisticheAnalisi
        return PaginaStatisticheAnalisi(self.auth, self.db)

    def _resolve_pagina(self, pagina_corrente):
        """Restituisce la pagina; crea al volo quelle lazy (management / colloquio)."""
        if pagina_corrente in self.pagine:
            return self.pagine[pagina_corrente]
        factory = getattr(self, "_pagine_lazy_factories", {}).get(pagina_corrente)
        if factory is None:
            return None
        pagina = factory()
        self.pagine[pagina_corrente] = pagina
        return pagina

    def _setup_streamlit_error_filter(self):
        """Configura un filtro per sopprimere errori MediaFileStorageError e Watchdog di Streamlit"""
        class StreamlitErrorFilter(logging.Filter):
            """Filtro per sopprimere errori comuni di Streamlit su Windows/OneDrive"""
            def filter(self, record):
                # Sopprimi errori relativi a file temporanei non più disponibili nella cache di Streamlit
                if hasattr(record, 'msg'):
                    msg = str(record.msg)
                    if ('MediaFileStorageError' in msg or 
                        'Bad filename' in msg or 
                        'Missing file' in msg or
                        'No media file with id' in msg or
                        'OSError' in msg and ('Invalid argument' in msg or '[Errno 22]' in msg) or
                        'watchdog' in msg.lower() and 'OSError' in msg):
                        return False
                # Sopprimi anche errori watchdog nel traceback
                if hasattr(record, 'exc_info') and record.exc_info:
                    exc_type, exc_value, exc_traceback = record.exc_info
                    if exc_type == OSError and exc_value and ('Invalid argument' in str(exc_value) or '[Errno 22]' in str(exc_value)):
                        # Verifica se è un errore watchdog
                        if exc_traceback:
                            import traceback
                            tb_str = ''.join(traceback.format_tb(exc_traceback))
                            if 'watchdog' in tb_str.lower() or 'streamlit.watcher' in tb_str:
                                return False
                return True
        
        # Applica il filtro ai logger di Streamlit
        streamlit_loggers = [
            'streamlit.runtime.media_file_storage',
            'streamlit.web.server.media_file_handler',
            'streamlit.runtime.memory_media_file_storage',
            'streamlit.watcher',
            'streamlit.watcher.event_based_path_watcher',
            'streamlit.watcher.util'
        ]
        
        for logger_name in streamlit_loggers:
            logger = logging.getLogger(logger_name)
            logger.addFilter(StreamlitErrorFilter())
            logger.setLevel(logging.ERROR)  # Mostra solo errori critici
    
    def _setup_watchdog_error_suppression(self):
        """Sopprime errori watchdog OSError su Windows/OneDrive"""
        # Intercetta le eccezioni non gestite nei thread (Python 3.8+)
        try:
            original_excepthook = threading.excepthook
            
            def custom_excepthook(args):
                """Intercetta eccezioni nei thread per sopprimere errori watchdog"""
                try:
                    # Se è un OSError [Errno 22] Invalid argument in watchdog, sopprimilo
                    if isinstance(args.exc_type, type) and issubclass(args.exc_type, OSError):
                        if args.exc_value and ('Invalid argument' in str(args.exc_value) or '[Errno 22]' in str(args.exc_value)):
                            # Verifica se proviene da watchdog/streamlit watcher
                            if hasattr(args, 'thread') and args.thread and hasattr(args.thread, 'name'):
                                if 'watchdog' in args.thread.name.lower() or 'Thread-' in args.thread.name:
                                    # Verifica anche nel traceback per sicurezza
                                    if hasattr(args, 'exc_traceback') and args.exc_traceback:
                                        import traceback
                                        tb_str = ''.join(traceback.format_tb(args.exc_traceback))
                                        if 'watchdog' in tb_str.lower() or 'streamlit.watcher' in tb_str:
                                            return  # Sopprimi l'errore
                            
                            # Verifica anche nel traceback
                            if hasattr(args, 'exc_traceback') and args.exc_traceback:
                                import traceback
                                tb_str = ''.join(traceback.format_tb(args.exc_traceback))
                                if 'watchdog' in tb_str.lower() or 'streamlit.watcher' in tb_str:
                                    return  # Sopprimi l'errore
                except (AttributeError, TypeError):
                    # Se ci sono problemi con gli attributi, passa all'handler originale
                    pass
                
                # Altrimenti usa il comportamento originale
                original_excepthook(args)
            
            threading.excepthook = custom_excepthook
        except AttributeError:
            # threading.excepthook non disponibile (Python < 3.8), ignora
            pass

    def run(self):
        """Esegue l'applicazione principale"""
        # Tema elegante: sidebar scura con sfumatura, area principale con sfumatura leggera, ombre sui blocchi
        st.markdown("""
        <style>
        /* ─── Sidebar: #002B49 molto schiarito in alto, gradiente al contrario (alto chiaro → basso scuro) ─── */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #004a6b 0%, #003555 50%, #002B49 100%) !important;
            color: #b8e6f0 !important;
            border-right: 1px solid rgba(255,255,255,0.08) !important;
        }
        [data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] .stMarkdown,
        [data-testid="stSidebar"] span, [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
            color: #b8e6f0 !important;
        }
        [data-testid="stSidebar"] a { color: #7dd3fc !important; }
        /* Pulsanti sidebar: pagina attiva = #AF9335 */
        section[data-testid="stSidebar"] button[kind="primary"],
        [data-testid="stSidebar"] [data-testid="baseButton-primary"],
        [data-testid="stSidebar"] [data-testid="baseButton-primary"] button,
        [data-testid="stSidebar"] button[kind="primary"] {
            background-color: #AF9335 !important;
            border-color: #AF9335 !important;
            color: #ffffff !important;
        }
        [data-testid="stSidebar"] button[kind="primary"]:hover,
        [data-testid="stSidebar"] [data-testid="baseButton-primary"]:hover {
            background-color: #bda044 !important;
            border-color: #bda044 !important;
            color: #ffffff !important;
        }
        /* Pulsanti secondari in sidebar */
        [data-testid="stSidebar"] button[kind="secondary"] {
            background-color: rgba(255,255,255,0.1) !important;
            border-color: rgba(255,255,255,0.2) !important;
            color: #b8e6f0 !important;
        }
        [data-testid="stSidebar"] button[kind="secondary"]:hover {
            background-color: rgba(255,255,255,0.15) !important;
        }
        /* Nuovo Colloquio in sidebar: solo questo resta rosso #c41e3a (è type="secondary" nel codice) */
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + div button,
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + section button,
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + * button,
        [data-testid="stSidebar"] [class*="nuovo_colloquio_rosso"] button,
        [data-testid="stSidebar"] [class*="sidebar_nuovo_colloquio_rosso"] button {
            background-color: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + div button:hover,
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + section button:hover,
        [data-testid="stSidebar"] .sidebar-nuovo-colloquio-marker + * button:hover,
        [data-testid="stSidebar"] [class*="sidebar_nuovo_colloquio_rosso"] button:hover {
            background-color: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        /* ─── Area principale e login: #002B49, gradiente dall'alto (scuro) al basso (più chiaro) ─── */
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(180deg, #001f33 0%, #002B49 35%, #003555 70%, #004670 100%) !important;
        }
        section.main {
            background: transparent !important;
        }
        /* Contenuto: blocco centrale #002B49 (pagina e login), testo bianco */
        .main .block-container {
            background: linear-gradient(180deg, #002B49 0%, #003555 100%) !important;
            color: #f8fafc !important;
            max-width: 100% !important;
            padding: 1.25rem 1.5rem !important;
            margin: 0.75rem;
            border-radius: 10px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.3);
        }
        /* Testo principale: bianco su sfondo scuro */
        .main .stMarkdown, .main p, .main label, .main span, .main div[data-testid="stMarkdown"],
        .main [data-testid="stMarkdown"] p, .main li, .main td, .main th {
            color: #f8fafc !important;
        }
        .main h1, .main h2, .main h3, .main h4, .main h5, .main h6,
        .main .stMarkdown h1, .main .stMarkdown h2, .main .stMarkdown h3,
        .main [data-testid="stMarkdown"] h1, .main [data-testid="stMarkdown"] h2, .main [data-testid="stMarkdown"] h3 {
            color: #ffffff !important;
            font-weight: 600 !important;
        }
        /* Caption: grigio chiaro su scuro */
        .main .stCaption, .main [data-testid="stCaptionContainer"], .main small {
            color: #cbd5e1 !important;
        }
        /* Link: azzurro chiaro visibile su scuro */
        .main a {
            color: #93c5fd !important;
            font-weight: 500 !important;
        }
        /* Input, textarea, number, date, select: tono leggermente più chiaro in tutte le pagine */
        .main input, .main textarea, .main select,
        .main [data-testid="stTextInput"] input, .main [data-testid="stTextArea"] textarea,
        .main [data-testid="stNumberInput"] input, .main [data-testid="stDateInput"] input,
        .main [data-testid="stSelectbox"] span, .main [data-testid="stMultiSelect"] input,
        [data-testid="stAppViewContainer"] .main input,
        [data-testid="stAppViewContainer"] .main textarea,
        section.main input, section.main textarea {
            color: #f1f5f9 !important;
            -webkit-text-fill-color: #f1f5f9 !important;
            background-color: rgba(255, 255, 255, 0.08) !important;
            border: 1px solid rgba(248, 250, 252, 0.2) !important;
            border-radius: 6px !important;
            padding: 0.45rem 0.65rem !important;
            font-size: 1rem !important;
        }
        /* Label campi inserimento: ben visibili (bianco, grassetto) in tutte le pagine e in login */
        .main label, .main [data-testid="stTextInput"] label, .main [data-testid="stTextArea"] label,
        .main [data-testid="stNumberInput"] label, .main [data-testid="stSelectbox"] label,
        .main [data-testid="stDateInput"] label, .main [data-testid="stTimeInput"] label,
        .main [data-testid="stMultiSelect"] label,
        [data-testid="stAppViewContainer"] .main label,
        [data-testid="stAppViewContainer"]:has(.login-page-active) label,
        .block-container:has(.login-page-active) label {
            color: #ffffff !important;
            font-weight: 600 !important;
            font-size: 1rem !important;
        }
        /* Login: campi con tono leggermente più chiaro dello sfondo */
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stTextInput"] input,
        [data-testid="stAppViewContainer"]:has(.login-page-active) input[type="text"],
        [data-testid="stAppViewContainer"]:has(.login-page-active) input[type="password"],
        .block-container:has(.login-page-active) [data-testid="stTextInput"] input,
        .block-container:has(.login-page-active) input[type="text"],
        .block-container:has(.login-page-active) input[type="password"],
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] input,
        .block-container:has(.login-page-active) [data-testid="stForm"] input {
            background-color: rgba(255, 255, 255, 0.1) !important;
            color: #f1f5f9 !important;
            -webkit-text-fill-color: #f1f5f9 !important;
            border: 1px solid rgba(248, 250, 252, 0.25) !important;
            border-radius: 6px !important;
            padding: 0.5rem 0.75rem !important;
            font-size: 1rem !important;
        }
        .block-container:has(.login-page-active) [data-testid="stTextInput"] > div,
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stTextInput"] > div {
            background-color: transparent !important;
        }
        /* Alert: testo chiaro nei box */
        .main [data-testid="stAlert"] .stMarkdown, .main [data-testid="stAlert"] p {
            color: #0f172a !important;
        }
        .main [data-testid="stAlert"] > div {
            background-color: #f8fafc !important;
        }
        /* Metriche, tabelle, dataframe: testo bianco/chiaro */
        .main [data-testid="stMetric"] label, .main [data-testid="stMetric"] [data-testid="stMetricValue"],
        .main [data-testid="stMetric"] [data-testid="stMetricDelta"] {
            color: #f8fafc !important;
        }
        .main [data-testid="stMetric"] label p {
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: unset !important;
            word-break: break-word !important;
            line-height: 1.25 !important;
        }
        .main [data-testid="stMetric"] [data-testid="stMetricValue"] {
            overflow: visible !important;
            text-overflow: unset !important;
        }
        .main .stDataFrame, .main [data-testid="stDataFrame"] {
            color: #f8fafc !important;
        }
        /* Radio, checkbox, select: label chiare */
        .main [data-testid="stRadio"] label, .main [data-testid="stCheckbox"] label,
        .main [data-testid="stSelectbox"] label, .main [data-testid="stMultiSelect"] label {
            color: #f8fafc !important;
        }
        /* Expander e form: testo bianco (pulsanti esclusi, vedi sotto) */
        .main [data-testid="stExpander"] .stMarkdown, .main [data-testid="stExpander"] p, .main [data-testid="stExpander"] label,
        .main [data-testid="stForm"] .stMarkdown, .main [data-testid="stForm"] p, .main [data-testid="stForm"] label {
            color: #f8fafc !important;
        }
        .main [data-testid="stExpander"] h1, .main [data-testid="stExpander"] h2, .main [data-testid="stExpander"] h3,
        .main [data-testid="stForm"] h1, .main [data-testid="stForm"] h2 {
            color: #ffffff !important;
        }
        /* HTML iniettato (SOAP) su fondo chiaro: batte .main li, .stMarkdown e -webkit-text-fill su WebKit */
        .main .block-container .anetomy-light-inline-html,
        .main .block-container .anetomy-light-inline-html p,
        .main .block-container .anetomy-light-inline-html span,
        .main .block-container .anetomy-light-inline-html li,
        .main .block-container .anetomy-light-inline-html ul,
        .main .block-container .anetomy-light-inline-html ol,
        .main .block-container .anetomy-light-inline-html strong,
        .main .block-container .anetomy-light-inline-html div,
        .main .block-container .anetomy-light-inline-html summary,
        .main .block-container .anetomy-light-inline-html details,
        .main .block-container .anetomy-light-inline-html code,
        .main .block-container [data-testid="stExpander"] .anetomy-light-inline-html,
        .main .block-container [data-testid="stExpander"] .anetomy-light-inline-html *,
        .main [data-testid="stMarkdownContainer"] .anetomy-light-inline-html,
        .main [data-testid="stMarkdownContainer"] .anetomy-light-inline-html * {
            color: #0f172a !important;
            -webkit-text-fill-color: #0f172a !important;
        }
        .main .block-container .anetomy-light-inline-html a,
        .main .block-container [data-testid="stExpander"] .anetomy-light-inline-html a,
        .main [data-testid="stMarkdownContainer"] .anetomy-light-inline-html a {
            color: #1d4ed8 !important;
            -webkit-text-fill-color: #1d4ed8 !important;
        }
        /* Pulsanti primary area principale e Nuovo Colloquio: colore Accedi #c41e3a */
        .main button[kind="primary"], .main [data-testid="baseButton-primary"],
        .main [data-testid="baseButton-primary"] button,
        section.main button[kind="primary"], section.main [data-testid="baseButton-primary"],
        section.main [data-testid="baseButton-primary"] button,
        .block-container button[kind="primary"], .block-container [data-testid="baseButton-primary"],
        .block-container [data-testid="baseButton-primary"] button,
        [data-testid="stAppViewContainer"] .block-container [data-testid="baseButton-primary"],
        [data-testid="stAppViewContainer"] .block-container button[kind="primary"] {
            background-color: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        .main button[kind="primary"]:hover, .main [data-testid="baseButton-primary"]:hover,
        section.main button[kind="primary"]:hover, .block-container [data-testid="baseButton-primary"]:hover,
        [data-testid="stAppViewContainer"] .block-container [data-testid="baseButton-primary"]:hover {
            background-color: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        /* Login: pulsante Accedi #c41e3a (rosso logo) */
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="baseButton-primary"],
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="baseButton-primary"] *,
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"],
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="column"]:first-of-type button,
        .block-container:has(.login-page-active) [data-testid="stForm"] [data-testid="baseButton-primary"],
        .block-container:has(.login-page-active) [data-testid="stForm"] [data-testid="column"]:first-of-type button {
            background-color: #c41e3a !important;
            background: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="baseButton-primary"]:hover,
        [data-testid="stAppViewContainer"]:has(.login-page-active) [data-testid="stForm"] [data-testid="column"]:first-of-type button:hover,
        .block-container:has(.login-page-active) [data-testid="stForm"] button[kind="primary"]:hover {
            background-color: #a01830 !important;
            background: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        /* Fase 1 Crea Paziente Demo: pulsante Apri App Anagrafica (Nuovo paziente) = rosso #c41e3a */
        [data-testid="stAppViewContainer"]:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"],
        [data-testid="stAppViewContainer"]:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"] *,
        [data-testid="stAppViewContainer"]:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"] a,
        .block-container:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"],
        .block-container:has(.fase1-crea-demo-page) a[data-testid="stLinkButton"],
        .block-container:has(.fase1-apri-anagrafica-marker) a[data-testid="stLinkButton"],
        .fase1-apri-anagrafica-marker + div a,
        .fase1-apri-anagrafica-marker ~ div a[href],
        .main:has(.fase1-apri-anagrafica-marker) [data-testid="stVerticalBlock"] a[href] {
            background-color: #c41e3a !important;
            background: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stAppViewContainer"]:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"]:hover,
        .block-container:has(.fase1-crea-demo-page) [data-testid="baseButton-primary"]:hover,
        .block-container:has(.fase1-crea-demo-page) a[data-testid="stLinkButton"]:hover,
        .block-container:has(.fase1-apri-anagrafica-marker) a[data-testid="stLinkButton"]:hover,
        .fase1-apri-anagrafica-marker + div a:hover,
        .fase1-apri-anagrafica-marker ~ div a[href]:hover,
        .main:has(.fase1-apri-anagrafica-marker) [data-testid="stVerticalBlock"] a[href]:hover {
            background-color: #a01830 !important;
            background: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        /* Fase 1: link Apri App Anagrafica – testo sempre bianco */
        a.fase1-apri-anagrafica-link,
        a.fase1-apri-anagrafica-link:hover,
        .stMarkdown a.fase1-apri-anagrafica-link {
            color: #ffffff !important;
        }
        .main button[kind="secondary"], .main [data-testid="baseButton-secondary"] button {
            background-color: rgba(248,250,252,0.15) !important;
            border-color: rgba(248,250,252,0.3) !important;
            color: #f8fafc !important;
        }
        .main button[kind="secondary"]:hover {
            background-color: rgba(248,250,252,0.25) !important;
            color: #ffffff !important;
        }
        /* Expander: sfondo più chiaro. NON impostare color sul root né su * — rompe l'HTML custom (card bianche SOAP). */
        .main .stExpander, .main [data-testid="stExpander"] {
            background: #003555 !important;
            box-shadow: 0 2px 12px rgba(0,0,0,0.25);
            border-radius: 8px;
            overflow: hidden;
        }
        .main [data-testid="stExpander"] details > summary,
        .main [data-testid="stExpander"] summary {
            color: #f8fafc !important;
            -webkit-text-fill-color: #f8fafc !important;
        }
        .main [data-testid="stExpander"] input, .main [data-testid="stExpander"] textarea,
        .main [data-testid="stExpander"] [data-testid="stNumberInput"] input,
        .main [data-testid="stExpander"] [data-testid="stDateInput"] input {
            color: #f1f5f9 !important;
            -webkit-text-fill-color: #f1f5f9 !important;
            background: rgba(255, 255, 255, 0.08) !important;
            border: 1px solid rgba(248, 250, 252, 0.2) !important;
        }
        .main [data-testid="stExpander"] button[kind="primary"] {
            color: #ffffff !important;
        }
        div[data-testid="stVerticalBlock"] > div[style*="background"] {
            box-shadow: 0 2px 12px rgba(0,0,0,0.2);
            border-radius: 8px;
        }
        /* Tab evidenziata/attiva: colore arancio (Statistiche Dettagliate, ecc.) */
        .stTabs [data-baseweb="tab"],
        [data-testid="stTabs"] [role="tab"] {
            color: #94a3b8 !important;
        }
        .stTabs [data-baseweb="tab"][aria-selected="true"],
        .stTabs [aria-selected="true"],
        [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
            background-color: rgba(196, 30, 58, 0.2) !important;
            border-bottom: 2px solid #c41e3a !important;
            color: #e8556c !important;
        }
        .stTabs [data-baseweb="tab"]:hover,
        [data-testid="stTabs"] [role="tab"]:hover {
            color: #f8fafc !important;
        }
        /* Mini-grafici sparkline (PHS/trend): contenitore curato */
        .main [data-testid="stArrowVegaLiteChart"] {
            border-radius: 8px;
            overflow: hidden;
            border: 1px solid rgba(100,116,139,0.4);
            box-shadow: 0 1px 4px rgba(0,0,0,0.2);
        }
        [data-testid="stAppViewContainer"] > section.main { max-width: 100% !important; }
        </style>
        """, unsafe_allow_html=True)
        # Tema modalità sportiva (OSICS): accenti arancione sportivo quando attivo
        if st.session_state.get('modalita_sportiva_attiva'):
            st.markdown("""
            <style>
            [data-testid="stHeader"] { background-color: rgba(196, 30, 58, 0.12) !important; }
            .stMarkdown h1, .stMarkdown h2, .stMarkdown h3 { border-left: 4px solid #c41e3a !important; padding-left: 8px !important; }
            div[data-testid="column"] button[kind="primary"] { border-top: 3px solid #c41e3a !important; }
            </style>
            """, unsafe_allow_html=True)
        # Gestione autenticazione - Verifica sessione persistente
        if not st.session_state.get('logged_in'):
            # Gate FastAPI: stesso token della tabella sessioni (nessun bypass rispetto a verify_session).
            # Non cancellare il query param né fare st.rerun(): entrambi forzano un secondo run
            # completo e rendono lento il passaggio Anagrafica → Clinica. verify_session sotto
            # ripristina la sessione nello stesso run; il deep-link ?paziente= segue subito dopo.
            try:
                qp_gate = getattr(st, "query_params", None)
                tok_gate = query_param_first(qp_gate, ANETOMY_SESSION_QUERY_PARAM)
                if tok_gate:
                    st.session_state.session_token = tok_gate
            except Exception:
                pass
            # Prova a ripristinare la sessione dal token salvato
            session_token = st.session_state.get('session_token')
            if session_token:
                user_data = self.auth.verify_session(session_token)
                if user_data:
                    # Verifica che l'utente abbia accesso all'app clinica
                    app_access = user_data.get("app_access", "clinica")
                    if app_access not in ["clinica", "entrambe"]:
                        st.error("Accesso negato: questo utente non ha permessi per l'App Clinica.")
                        st.caption("Puoi tornare all'App Anagrafica oppure fare logout per accedere con un altro utente.")
                        base_anagrafica = (Config.ANAGRAFICA_APP_URL or "").strip().rstrip("/") or "http://127.0.0.1:8502"
                        if ":8501" in base_anagrafica:
                            base_anagrafica = base_anagrafica.replace(":8501", ":8502").rstrip("/")
                        url_anagrafica = append_session_query_param(base_anagrafica, session_token)
                        c_back, c_logout = st.columns([1, 1])
                        with c_back:
                            link_button_compat(
                                "↩️ Torna all'App Anagrafica",
                                url=url_anagrafica,
                                type="primary",
                                open_in_new_tab=False,
                            )
                        with c_logout:
                            if st.button("🚪 Logout", type="secondary", use_container_width=True, key="logout_access_denied_clinica"):
                                try:
                                    self.auth.logout_user(session_token)
                                except Exception:
                                    pass
                                st.session_state.pop("session_token", None)
                                st.session_state.pop("user", None)
                                st.session_state.logged_in = False
                                st.rerun()
                        return
                    # Sessione valida, ripristina lo stato
                    st.session_state.logged_in = True
                    st.session_state.user = {
                        'user_id': user_data['user_id'],
                        'username': user_data['username'],
                        'ruolo': user_data['ruolo'],
                        'session_token': session_token,
                        'api_key_saved': user_data.get('api_key_saved'),  # API key salvata
                        'tipo_supervisore': user_data.get('tipo_supervisore'),  # Tipo supervisore
                        'app_access': app_access,  # Accesso app
                        'product_tier': user_data.get('product_tier'),
                        'piano_abbonamento': user_data.get('piano_abbonamento'),
                    }
                    # Deep-link profilo da Smart: applica subito al ripristino sessione
                    try:
                        from core.session_transfer import query_param_first as _qpf
                        from ui.page_state import PAGINA_GESTIONE_UTENTI as _PGU

                        try:
                            from core.session_transfer import ANETOMY_PAGINA_QUERY as _PQ
                        except ImportError:
                            _PQ = "anetomy_pagina"
                        _page = (_qpf(qp_gate, _PQ) or "").strip().lower()
                        if _page in (
                            "profilo",
                            "mio_profilo",
                            "il_mio_profilo",
                            "gestione_utenti",
                            "users",
                        ):
                            st.session_state.pagina_corrente = _PGU
                            st.session_state["_anetomy_open_mio_profilo"] = True
                    except Exception:
                        pass
                    # IMPORTANTE: Carica SOLO l'API key dell'utente corrente, altrimenti resetta
                    if user_data.get('api_key_saved'):
                        st.session_state.api_key = user_data['api_key_saved']
                    else:
                        # Se l'utente non ha API key salvata, resetta quella nel session_state
                        st.session_state.api_key = ""
                else:
                    # Sessione scaduta o non valida, rimuovi token
                    if 'session_token' in st.session_state:
                        del st.session_state.session_token
            
            # Se ancora non loggato, mostra login
            if not st.session_state.get('logged_in'):
                PaginaLogin(self.auth).mostra()
                return

        # Admin: niente home clinica / pazienti — solo hub utenti
        try:
            from ui.page_state import enforce_admin_navigation
            if enforce_admin_navigation():
                return
        except Exception:
            pass
        
        # Deep-link da App Anagrafica (?paziente=&vista=): una sola volta per firma URL, altrimenti «Torna alla Home»
        # verrebbe annullato al rerun successivo (pagina tornava subito alla dashboard).
        # Admin: ignora deep-link clinici (non gestisce pazienti).
        try:
            from ui.page_state import session_user_is_admin as _is_adm_dl
            _skip_deep_link = _is_adm_dl()
        except Exception:
            _skip_deep_link = False
        try:
            qp = getattr(st, 'query_params', None)
            if qp is not None and st.session_state.get('logged_in') and not _skip_deep_link:
                codice_url = qp.get('paziente')
                if isinstance(codice_url, list):
                    codice_url = codice_url[0] if codice_url else None
                vista_url = qp.get('vista')
                if isinstance(vista_url, list):
                    vista_url = vista_url[0] if vista_url else None
                pagina_corrente_now = st.session_state.get('pagina_corrente', '🏠 Home')
                if codice_url and codice_url.strip() and pagina_corrente_now == '🏠 Home':
                    vista_norm = str(vista_url or '').strip().lower()
                    sig = (codice_url.strip(), vista_norm)
                    if st.session_state.get(SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG) == sig:
                        pass
                    else:
                        st.session_state.paziente_corrente = codice_url.strip()
                        st.session_state["ultimo_paziente_clinica"] = codice_url.strip()
                        if vista_url and str(vista_url).strip().lower() == 'nuovo_colloquio':
                            st.session_state.pagina_corrente = '🎙️ Nuovo Colloquio'
                        else:
                            st.session_state.pagina_corrente = '📊 Dashboard Paziente'
                        st.session_state[SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG] = sig
        except Exception:
            pass

        # Deep-link pagina da Smart (?anetomy_pagina=profilo → Il mio profilo / Gestione utenti)
        try:
            from core.session_transfer import query_param_first as _qp_first
            from ui.page_state import PAGINA_GESTIONE_UTENTI

            try:
                from core.session_transfer import ANETOMY_PAGINA_QUERY as _PAGE_Q
            except ImportError:
                _PAGE_Q = "anetomy_pagina"

            qp_page = getattr(st, "query_params", None)
            page_raw = (
                _qp_first(qp_page, _PAGE_Q) if st.session_state.get("logged_in") else None
            )
            page_key = (page_raw or "").strip().lower()
            open_flag = bool(st.session_state.pop("_anetomy_open_mio_profilo", False))
            if open_flag or page_key in (
                "profilo",
                "mio_profilo",
                "il_mio_profilo",
                "gestione_utenti",
                "users",
            ):
                st.session_state.pagina_corrente = PAGINA_GESTIONE_UTENTI
                if page_key:
                    try:
                        del st.query_params[_PAGE_Q]
                    except Exception:
                        pass
        except Exception:
            pass
        
        # Mostra header e sidebar
        self.ui_components.mostra_header_app()
        self.ui_components.mostra_sidebar_navigazione(self.auth)
        # Stessi comandi «indietro» della sidebar in area principale (comodo su cellulare con menu chiuso)
        self.ui_components.mostra_barra_nav_mobile_area_principale()

        # Navigazione principale
        pagina_corrente = st.session_state.get('pagina_corrente', '🏠 Home')
        # Pagina Gestione Colloqui rimossa: sessioni salvate con vecchia etichetta → Nuovo Colloquio
        if pagina_corrente == '🎙️ Gestione Colloqui':
            st.session_state.pagina_corrente = '🎙️ Nuovo Colloquio'
            st.rerun()
        
        # Pulisci stati dell'app anagrafica quando si entra nell'app clinica
        # Questo previene interferenze quando si passa tra le due app
        anagrafica_keys_to_clean = [
            'dettaglio_codice_paziente',
            'anagrafica_search_term',
            'codice_from_url',
            'portale_paziente',
            'portale_codice_paziente',
            'portale_token',
            'portale_vista',
            'portale_pin_verificato',
            'anagrafica_accesso_negato_codice'
        ]
        for key in anagrafica_keys_to_clean:
            if key in st.session_state:
                del st.session_state[key]
        
        # Pulisci stati di modifica utente se si cambia pagina (solo se non siamo in Gestione Utenti)
        # ✅ Ottimizzazione: pulizia solo se necessario (evita operazioni inutili)
        if pagina_corrente != "👥 Gestione Utenti":
            # Pulisci solo se esistono (evita KeyError)
            keys_to_clean = [
                'modifica_user_id',
                'modifica_user_data',
                'modifica_password_user',
                'modifica_password_username',
                'admin_gdpr_tab_first',
            ]
            for key in keys_to_clean:
                if key in st.session_state:
                    del st.session_state[key]
        
        # Se si naviga verso "I Miei Pazienti", assicurati che paziente_corrente non interferisca
        if pagina_corrente == "👥 I Miei Pazienti":
            # Non rimuovere paziente_corrente completamente, ma assicurati che non ci siano conflitti
            # Se c'è un paziente_corrente ma non è stato selezionato esplicitamente in questa sessione,
            # potrebbe essere un residuo dell'app anagrafica
            pass  # La pagina gestirà correttamente il caso
        
        _lazy = getattr(self, "_pagine_lazy_factories", {}) or {}
        if pagina_corrente in self.pagine or pagina_corrente in _lazy:
            self._mostra_pagina_semplificata(pagina_corrente)
        else:
            self._mostra_pagina_legacy(pagina_corrente)
    
    def _mostra_pagina_semplificata(self, pagina_corrente):
        """Mostra le pagine del nuovo sistema semplificato"""
        pagina = self._resolve_pagina(pagina_corrente)
        if pagina is None:
            st.error(f"❌ Pagina '{pagina_corrente}' non trovata")
            if st.button("👥 Vai ai Miei Pazienti", key="torna_pazienti_errore"):
                st.session_state.pagina_corrente = "👥 I Miei Pazienti"
                st.rerun()
            return

        if pagina_corrente in ['🎙️ Nuovo Colloquio']:
            # Chiama sempre pagina.mostra() - la pagina gestisce internamente il controllo del paziente
            try:
                # Prova prima con paziente_corrente (app clinica)
                paziente_id = st.session_state.get('paziente_corrente')
                # Se non c'è, prova con dettaglio_codice_paziente (app anagrafica)
                if not paziente_id:
                    paziente_id = st.session_state.get('dettaglio_codice_paziente')
                    # Se trovato da app anagrafica, sincronizza con paziente_corrente
                    if paziente_id:
                        st.session_state.paziente_corrente = paziente_id
                # Chiama sempre con il paziente_id (può essere None)
                pagina.mostra(paziente_id)
            except Exception as e:
                st.error("❌ Errore nell'apertura della pagina colloquio.")
                import logging
                logging.getLogger(__name__).exception(
                    "Errore apertura pagina colloquio: %s", e
                )
                st.info(
                    "💡 Se il problema persiste, prova a selezionare un paziente "
                    "da «I Miei Pazienti» e poi apri di nuovo la pagina colloquio."
                )
        else:
            pagina.mostra()

    def _mostra_pagina_legacy(self, pagina_corrente):
        """Mostra le pagine del sistema legacy"""
        if pagina_corrente == '📊 Dashboard Paziente':
            self._mostra_dashboard_paziente()
        elif pagina_corrente == '💬 Sessione Dialogo':
            self._mostra_pagina_sessione_dialogo()
        else:
            st.error(f"Pagina non trovata: {pagina_corrente}")
            if st.button("👥 Vai ai Miei Pazienti", 
                        key=f"torna_pazienti_{pagina_corrente}"):
                st.session_state.pagina_corrente = "👥 I Miei Pazienti"
                st.rerun()

    def _mostra_dashboard_paziente(self):
        """Mostra la dashboard del paziente"""
        from ui.dashboard import PaginaDashboardPaziente

        paziente_id = st.session_state.get('paziente_corrente')
        
        if paziente_id:
            # Preload: se abbiamo il paziente da lista/ricerca, mettiamolo in cache per evitare get_paziente_by_id
            preloaded = st.session_state.get('paziente_corrente_preloaded')
            if preloaded and preloaded.get('id') == paziente_id:
                if 'note_sistema' not in preloaded and 'note' in preloaded:
                    preloaded = {**preloaded, 'note_sistema': preloaded['note']}
                cache_key = f'paziente_{paziente_id}'
                st.session_state[cache_key] = preloaded
                st.session_state[f'{cache_key}_time'] = time.time()
                del st.session_state['paziente_corrente_preloaded']
            try:
                dashboard = PaginaDashboardPaziente(
                    self.paziente_model,
                    self.colloquio_model, 
                    self.analisi_model,
                    self.followup_model,
                    self.analysis_service,
                    self.tart_model,
                    hrv_model=self.hrv_model,
                    myoton_model=self.myoton_model,
                    stabilometria_model=self.stabilometria_model
                )
                dashboard.mostra(paziente_id)

                # Su mattonella SOAP: salta Anagrafica/Bacheca (DB messaggi/questionari a ogni click).
                _blocco = st.session_state.get(f"analisi_clinica_blocco_{paziente_id}")
                _sub = st.session_state.get(f"dashboard_subpage_generali_{paziente_id}")
                _tile = "menu"
                _aid = st.session_state.get("analisi_selezionata")
                if _aid:
                    _tile = st.session_state.get(f"soap_tile_sezione_{_aid}", "menu")
                else:
                    for _k, _v in st.session_state.items():
                        if isinstance(_k, str) and _k.startswith("soap_tile_sezione_"):
                            _tile = _v or "menu"
                            break
                _soap_mattonella = (
                    _blocco == "generali"
                    and _sub == "soap"
                    and _tile not in (None, "menu")
                )
                if not _soap_mattonella:
                    st.markdown("---")
                    self._mostra_sezione_anagrafica_e_bacheca(paziente_id)
            except Exception as e:
                import logging
                import traceback

                logging.getLogger(__name__).exception(
                    "Errore dashboard paziente %s: %s", paziente_id, e
                )
                st.error("❌ Errore nel caricamento della dashboard. Riprova o seleziona di nuovo il paziente.")
                # Superficie l'eccezione reale (prima mascherata): utile per Codici/data_editor/focus.
                with st.expander("Dettaglio tecnico errore", expanded=False):
                    st.code(f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}")
        else:
            st.warning("❌ Nessun paziente selezionato")
            if st.button("🔍 Cerca Paziente", 
                        key="cerca_da_dashboard"):
                st.session_state.pagina_corrente = "🔍 Cerca Paziente"
                st.rerun()

    def _mostra_sezione_anagrafica_e_bacheca(self, paziente_id, expanded=False):
        """Sezione link Anagrafica e Bacheca paziente. Di default la box resta chiusa."""
        with st.expander("📋 Anagrafica e Bacheca paziente", expanded=expanded):
            base_anagrafica = (Config.ANAGRAFICA_APP_URL or "").strip().rstrip("/")
            if not base_anagrafica:
                base_anagrafica = "http://localhost:8502"
            if ":8501" in base_anagrafica:
                base_anagrafica = base_anagrafica.replace(":8501", ":8502").rstrip("/")
            _url_anagrafica = f"{base_anagrafica}?codice={paziente_id}"
            _url_anagrafica = append_session_query_param(
                _url_anagrafica, st.session_state.get("session_token")
            )
            c_anag, c_bach = st.columns([1, 2])
            with c_anag:
                link_button_compat(
                    "📋 Vai all'App Anagrafica",
                    url=_url_anagrafica,
                    type="primary",
                    open_in_new_tab=False,
                )
            with c_bach:
                st.markdown("""
                <div style="margin:0.15rem 0 0.4rem 0; padding:0.4rem 0.6rem; background:linear-gradient(135deg,#f0f7ff 0%,#e8f4fd 100%); border-radius:8px; border-left:3px solid #1e88e5;">
                    <p style="margin:0; font-size:0.95rem; font-weight:600; color:#1565c0;">📬 Bacheca paziente</p>
                    <p style="margin:0.15rem 0 0 0; font-size:0.8rem; color:#546e7a;">Messaggi e questionari nel portale (cellulare o browser).</p>
                </div>
                """, unsafe_allow_html=True)

            col_messaggi, col_questionari = st.columns([1, 1])

            with col_messaggi:
                st.markdown("#### 📨 Messaggi")
                with st.expander("✏️ Scrivi un messaggio", expanded=False):
                    titolo_bacheca = st.text_input("Titolo", key=f"bacheca_titolo_{paziente_id}", placeholder="Es. Prossima visita, Ricordati di portare...")
                    testo_bacheca = st.text_area("Testo", key=f"bacheca_testo_{paziente_id}", placeholder="Scrivi qui il messaggio per il paziente...", height=100, label_visibility="visible")
                    if st.button("📤 Invia in bacheca", key=f"bacheca_invia_{paziente_id}", type="primary"):
                        if titolo_bacheca and titolo_bacheca.strip():
                            user_id = st.session_state.get("user", {}).get("user_id")
                            if self.paziente_model.aggiungi_messaggio_bacheca(paziente_id, titolo_bacheca.strip(), testo_bacheca or "", creato_da=user_id):
                                st.success("Messaggio inviato. Il paziente lo vedrà nella Bacheca del portale.")
                                for _k in (f"bacheca_titolo_{paziente_id}", f"bacheca_testo_{paziente_id}"):
                                    st.session_state.pop(_k, None)
                                st.rerun()
                            else:
                                st.error("Impossibile salvare il messaggio.")
                        else:
                            st.warning("Inserisci almeno un titolo.")

                messaggi = self.paziente_model.get_messaggi_bacheca_paziente(paziente_id)
                if messaggi:
                    st.markdown("**Messaggi inviati**")
                    for m in messaggi[:15]:
                        data_creazione = (m.get("data_creazione") or "")[:10] if m.get("data_creazione") else ""
                        titolo_msg = (m.get("titolo") or "Senza titolo").strip()
                        testo_msg = (m.get("testo") or "").strip()
                        label_expander = f"📅 {data_creazione} — {titolo_msg}"
                        with st.expander(label_expander, expanded=False):
                            if testo_msg:
                                st.markdown(testo_msg)
                            else:
                                st.caption("_Nessun testo_")
                else:
                    st.info("Nessun messaggio. Usa **Scrivi un messaggio** per inviare il primo.")

            with col_questionari:
                st.markdown("#### 📋 Questionari (schede di valutazione)")
                qm = self.questionari_portale_model
                from features.evaluation_scales import EvaluationScales, SCALE_KEYS
                scale_names = list(SCALE_KEYS)
                sel_scheda = st.selectbox(
                    "Scheda da assegnare",
                    options=scale_names,
                    format_func=lambda k: (EvaluationScales.get_scale_definition(k).get("nome") or k),
                    key=f"sel_scheda_{paziente_id}",
                    help="Check-in breve (Come sta oggi) per PHS e VAS detti dal paziente; le altre sono le scale complete.",
                )
                if st.button("Assegna al paziente", key=f"assegna_scheda_{paziente_id}", type="primary"):
                    if sel_scheda:
                        user_id = st.session_state.get("user", {}).get("user_id")
                        nome_scheda = (EvaluationScales.get_scale_definition(sel_scheda).get("nome") or sel_scheda)
                        qid = qm.get_or_create_questionario_from_scale(sel_scheda, creato_da=user_id)
                        if qid and qm.assegna_questionario(qid, paziente_id, assegnato_da=user_id):
                            st.success(f"«{nome_scheda}» assegnata. Il paziente la vedrà in Bacheca.")
                            st.session_state.pop(f"sel_scheda_{paziente_id}", None)
                            st.rerun()
                        elif qid:
                            st.error("Errore nell'assegnazione.")
                        else:
                            st.error("Impossibile creare il questionario dalla scheda.")
                    else:
                        st.warning("Seleziona una scheda.")

                assegnazioni = qm.get_assegnazioni_paziente(paziente_id)
                if assegnazioni:
                    st.markdown("**Assegnati a questo paziente**")
                    for a in assegnazioni:
                        data_as = (a.get("data_assegnazione") or "")[:10]
                        stato = a.get("stato") or ""
                        compilato = (a.get("data_compilazione") or "")[:10]
                        badge = "✅ Compilato" if stato == "compilato" else "⏳ Da compilare"
                        with st.container():
                            st.markdown(f"**{a.get('titolo', '')}** — {data_as} — {badge}")
                            if stato == "compilato":
                                if st.button("Vedi risposte", key=f"vedi_risp_{a['id']}_{paziente_id}"):
                                    st.session_state[f"vedi_risposte_assegnazione_{paziente_id}"] = a["id"]
                                    st.rerun()
                    if st.session_state.get(f"vedi_risposte_assegnazione_{paziente_id}"):
                        aid = st.session_state[f"vedi_risposte_assegnazione_{paziente_id}"]
                        risposte = qm.get_risposte_assegnazione(aid)
                        if risposte:
                            st.markdown("---")
                            st.markdown("**Risposte**")
                            for r in risposte:
                                st.markdown(f"**{r.get('testo_domanda', '')}**")
                                st.write(r.get("valore", ""))
                        if st.button("Chiudi risposte", key=f"chiudi_risp_{paziente_id}"):
                            del st.session_state[f"vedi_risposte_assegnazione_{paziente_id}"]
                            st.rerun()
                else:
                    st.info("Nessun questionario assegnato. Scegli una scheda sopra e clicca **Assegna al paziente**.")

    def _mostra_pagina_sessione_dialogo(self):
        """PAGINA PER SESSIONE DIALOGO IN TEMPO REALE"""
        # Titolo: chrome sidebar
        
        self._mostra_spiegazione_sessioni()
        
        paziente_id = st.session_state.get('paziente_corrente')
        if not paziente_id:
            st.error("❌ Nessun paziente selezionato")
            if st.button("🔍 Cerca Paziente", key="cerca_da_dialogo"):
                st.session_state.pagina_corrente = "🔍 Cerca Paziente"
                st.rerun()
            return
        
        paziente = self.paziente_model.get_paziente_by_id(paziente_id)
        if not paziente:
            st.error("❌ Paziente non trovato")
            return
        
        st.info(f"**Paziente:** {paziente_id} | **Stato trattamento:** {paziente.get('stato_trattamento', 'attivo')}")
        
        sessione_attiva = self.dialogue_manager.get_sessione_attiva_paziente(paziente_id)
        
        if not sessione_attiva:
            col1, col2 = st.columns([3, 1])
            with col1:
                st.subheader("🆕 Avvia Nuova Sessione")
                contesto_iniziale = st.text_area(
                    "Contesto clinico iniziale (opzionale):",
                    placeholder="Descrivi il contesto per questa sessione...",
                    height=100,
                    key="contesto_iniziale"
                )
            
            with col2:
                st.write("")
                st.write("")
                if st.button("🚀 Avvia Sessione", type="primary", width='stretch', key="avvia_sessione"):
                    terapista_id = st.session_state.get('user', {}).get('id', 1)
                    sessione_id = self.dialogue_manager.avvia_sessione_dialogo(
                        paziente_id, terapista_id, contesto_iniziale
                    )
                    if sessione_id:
                        st.session_state.sessione_corrente = sessione_id
                        st.success("✅ Sessione avviata!")
                        st.rerun()
                    else:
                        st.error("❌ Errore nell'avvio della sessione")
        else:
            sessione_id = sessione_attiva['id']
            st.session_state.sessione_corrente = sessione_id
            
            st.success(f"**Sessione attiva** — Scambi: {sessione_attiva['numero_scambi']}")
            
            self._mostra_interfaccia_dialogo(sessione_id, paziente_id)
    
    def _mostra_spiegazione_sessioni(self):
        """🆕 Spiegazione chiara delle sessioni dialogo"""
        with st.expander("💡 COSA SONO LE SESSIONI DIALOGO?", expanded=True, key="spiegazione_sessioni"):
            st.markdown("""
            **🎯 SCOPO:** Tracciare il dialogo strutturato paziente-terapista
            
            **🔄 COME FUNZIONA:**
            1. **Avvia sessione** - Inizia dialogo clinico
            2. **Aggiungi scambi** - Paziente e terapista parlano
            3. **Traccia evoluzione** - Sistema analizza progressi
            4. **Genera sintesi** - Report automatico incontro
            
            **📊 BENEFICI:**
            - Dialogo più strutturato
            - Tracciamento evolutivo preciso
            - Sintesi automatica
            - Analisi pattern nel tempo
            
            **👥 CHI USA:**
            - **Terapista**: Guida la conversazione
            - **Paziente**: Descrive sintomi e progressi
            - **Sistema**: Analizza e traccia l'evoluzione
            """)

    def _mostra_interfaccia_dialogo(self, sessione_id, paziente_id):
        """Mostra l'interfaccia per il dialogo in tempo reale"""
        
        st.subheader("📝 Cronologia Dialogo")
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT colloquio_id FROM sessioni_dialogo_attive WHERE id = ?
            ''', (sessione_id,))
            risultato = cursor.fetchone()
            
            if risultato:
                colloquio_id = risultato[0]
                scambi = self.colloquio_model.get_scambi_colloquio(colloquio_id)
                
                for scambio in scambi:
                    if scambio['tipo_attore'] == 'paziente':
                        with st.chat_message("user"):
                            st.write(f"**Paziente:** {scambio['contenuto']}")
                            st.caption(f"{scambio['timestamp']}")
                    else:
                        with st.chat_message("assistant"):
                            st.write(f"**Terapista:** {scambio['contenuto']}")
                            st.caption(f"{scambio['timestamp']}")
        
        st.subheader("💭 Nuovo Scambio")
        
        col1, col2 = st.columns([4, 1])
        with col1:
            tipo_attore = st.selectbox("Chi parla?", ["terapista", "paziente"], key="tipo_attore")
            contenuto = st.text_area("Contenuto:", placeholder="Inserisci il testo dello scambio...", height=100, key="contenuto_scambio")
        
        with col2:
            st.write("")
            st.write("")
            tipo_contenuto = st.selectbox("Tipo:", ["testo", "domanda", "risposta", "osservazione"], key="tipo_contenuto")
            importanza = st.slider("Importanza", 1, 5, 1, key="importanza")
        
        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
            if st.button("💾 Aggiungi Scambio", type="primary", width='stretch', key="aggiungi_scambio"):
                if contenuto.strip():
                    successo = self.dialogue_manager.aggiungi_scambio_dialogo(
                        sessione_id, tipo_attore, contenuto, tipo_contenuto, None, importanza
                    )
                    if successo:
                        st.success("✅ Scambio aggiunto!")
                        st.rerun()
                    else:
                        st.error("❌ Errore nell'aggiunta dello scambio")
                else:
                    st.warning("⚠️ Inserisci un contenuto")
        
        with col2:
            if st.button("📊 Analisi Evolutiva", type="secondary", width='stretch', key="analisi_evolutiva"):
                self._mostra_analisi_evolutiva(paziente_id)
        
        with col3:
            if st.button("✅ Completa Sessione", type="secondary", width='stretch', key="completa_sessione"):
                self._completa_sessione_dialogo(sessione_id, paziente_id)
    
    def _mostra_analisi_evolutiva(self, paziente_id):
        """Mostra l'analisi evolutiva del paziente"""
        with st.spinner("🔄 Analisi evolutiva in corso..."):
            try:
                contesto = self.context_builder.build_complete_context(paziente_id)
                
                st.subheader("📈 Analisi Evolutiva")
                
                if contesto.get('contesto_evolutivo', {}).get('primo_incontro'):
                    st.info("👋 **Primo incontro** - Nessun dato storico disponibile")
                    return
                
                st.write("**📅 Timeline Incontri:**")
                timeline = self.dialogue_manager.get_timeline_completa_paziente(paziente_id)
                
                for i, evento in enumerate(timeline[:3]):
                    with st.expander(f"🎙️ {evento['data']} - {evento['dettagli'].get('tipo_colloquio', 'Generico')}", expanded=False, key=f"timeline_ev_{i}"):
                        if evento['dettagli'].get('sintesi_automatica'):
                            st.write(evento['dettagli']['sintesi_automatica'])
                        
                        if evento['evoluzioni_associate']:
                            st.write("**🔄 Evoluzioni:**")
                            for evol in evento['evoluzioni_associate']:
                                st.write(f"- {evol['descrizione']} ({evol['evoluzione']})")
                
                trend = contesto['contesto_evolutivo'].get('trend_complessivo', 'sconosciuto')
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    if trend == 'miglioramento':
                        st.metric("Trend Complessivo", "📈 Miglioramento", delta="positivo")
                    elif trend == 'peggioramento':
                        st.metric("Trend Complessivo", "📉 Peggioramento", delta="negativo")
                    else:
                        st.metric("Trend Complessivo", "➡️ Stabile", delta="0")
                
                with col2:
                    num_incontri = len(timeline)
                    st.metric("Incontri Totali", num_incontri)
                
                with col3:
                    andamento_sintomi = contesto['contesto_evolutivo'].get('andamento_sintomi', [])
                    st.metric("Sintomi Tracciati", len(andamento_sintomi))
                
                if contesto.get('pattern_clinici'):
                    st.write("**🎯 Pattern Identificati:**")
                    for pattern in contesto['pattern_clinici']:
                        st.write(f"- {pattern['descrizione']}")
                
            except Exception as e:
                st.error(f"❌ Errore nell'analisi evolutiva: {e}")
    
    def _completa_sessione_dialogo(self, sessione_id, paziente_id):
        """Completa una sessione di dialogo e genera sintesi"""
        with st.spinner("🔄 Completamento sessione in corso..."):
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        SELECT colloquio_id FROM sessioni_dialogo_attive WHERE id = ?
                    ''', (sessione_id,))
                    colloquio_id = cursor.fetchone()[0]
                
                sintesi = self.colloquio_model.genera_sintesi_automatica_incontro(colloquio_id)
                
                successo = self.dialogue_manager.completa_sessione_dialogo(sessione_id, sintesi)
                
                if successo:
                    st.success("✅ Sessione completata con successo!")
                    st.info("💡 La sessione è stata archiviata e pronta per l'analisi SOAP")
                    
                    if st.button("🤖 Esegui Analisi SOAP con Contesto Evolutivo", type="primary", key="analisi_soap"):
                        st.session_state.colloquio_da_analizzare = colloquio_id
                        st.session_state.pagina_corrente = "🎙️ Nuovo Colloquio"
                        st.rerun()
                else:
                    st.error("❌ Errore nel completamento della sessione")
                    
            except Exception as e:
                st.error(f"❌ Errore nel completamento sessione: {e}")

# Esegui l'applicazione
@st.cache_resource
def get_app():
    """Crea e cachea l'istanza dell'app per evitare reinizializzazioni"""
    return AnetomyApp()

if __name__ == "__main__":
    # Deve essere il primo comando Streamlit di ogni run (non dentro cache_resource)
    Config.setup_page()
    app = get_app()
    app.run()