import streamlit as st
import os
from pathlib import Path

# Load project ``.env`` before class body reads ``os.getenv``.
# Launcher children often inherit a bare shell env (no FORCE_B/PIPELINE_B);
# without this, Config freezes defaults and Path A can skip Pipeline B as "rich".
try:
    from dotenv import load_dotenv

    _ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
    if _ENV_FILE.is_file():
        load_dotenv(_ENV_FILE, override=False)
except Exception:
    pass

class Config:
    # Versione applicazione
    APP_VERSION = "7.5.3"
    
    # 🔒 Privacy by Design - Versione informativa privacy GDPR
    VERSIONE_INFORMATIVA_PRIVACY = "1.0"
    
    # Dati Titolare del Trattamento (Scenario B: APS = Titolare Unico)
    # The Anatomical Network APS - Ente promotore e responsabile del progetto di ricerca
    TITOLARE_TRATTAMENTO = {
        'nome_completo': 'The Anatomical Network APS',
        'indirizzo': 'Via Fermo 2c • 00182 Roma',  # Sede legale dell'Associazione
        'partita_iva': '08832150588',  # P.IVA APS
        'codice_fiscale': '97944890587',  # Codice Fiscale dell'APS
        'telefono': '+39 0670307188',
        'pec': 'theanatomicalnetwork@pec.aruba.it',  # PEC APS
        'email': 'info@theanatomicalnetwork.it',  # Email APS (se disponibile)
        'ruolo': 'Titolare del Trattamento - Ente promotore progetto di ricerca',
        'responsabile_scientifico': 'Daniele Della Posta',
        # Opzionali: precompilazione PDF proforma / bonifico (App Anagrafica — fatturazione)
        'conto_intestatario': '',
        'iban': '',
        'bic_swift': '',
        'banca': '',
    }
    
    # Dati Responsabile del Trattamento (Art. 28 GDPR) - Solo per partner esterni
    # NOTA: L'APS NON è Responsabile di se stessa. Questo è usato solo per Università/FIFS
    RESPONSABILE_TRATTAMENTO = {
        'nome_completo': 'The Anatomical Network APS',
        'indirizzo': 'Via Fermo 2c • 00182 Roma',  # Sede legale dell'Associazione
        'partita_iva': '08832150588',  # P.IVA APS (se presente)
        'codice_fiscale': '97944890587',  # Codice Fiscale dell'APS
        'telefono': '+39 0670307188',
        'pec': 'theanatomicalnetwork@pec.aruba.it',  # PEC APS
        'ruolo': 'Gestore dell\'infrastruttura tecnologica e della VPS',
    }
    
    # Database path - Usa directory locale per evitare conflitti OneDrive
    # Crea directory 'data' locale (non sincronizzata) se non esiste
    _PROJECT_ROOT = Path(__file__).parent.parent
    _DATA_DIR = _PROJECT_ROOT / "data"
    _DATA_DIR.mkdir(exist_ok=True)
    
    # Verifica se esiste database nella root (vecchia posizione)
    _OLD_DB_PATH = _PROJECT_ROOT / "anetomy_database.db"
    _NEW_DB_PATH = _DATA_DIR / "anetomy_database.db"
    
    # SEMPRE usa il nuovo database in directory locale se esiste
    # Il vecchio database nella root viene ignorato per evitare conflitti
    if _NEW_DB_PATH.exists():
        DB_PATH = str(_NEW_DB_PATH)
    elif _OLD_DB_PATH.exists():
        # Fallback: usa il vecchio solo se quello nuovo non esiste
        DB_PATH = str(_OLD_DB_PATH)
    else:
        # Nessuno dei due esiste, usa quello nuovo come default
        DB_PATH = str(_NEW_DB_PATH)
    
    # App Anagrafica - database e URL app clinica (collegamento unidirezionale)
    ANAGRAFICA_DB_PATH = str(_DATA_DIR / "anetomy_anagrafica.db")
    # SQLite ICD-11 MMS (EN) da PDF print WHO — tools/build_icd11_mms_index.py
    ICD11_MMS_EN_SQLITE_PATH = os.getenv(
        "ANETOMY_ICD11_MMS_SQLITE",
        str(_DATA_DIR / "classifications" / "icd11_mms_en.sqlite"),
    )
    # CSV da tools/build_icd11_mms_en_index.py (PDF print WHO MMS en)
    ICD11_MMS_EN_LOOKUP_PATH = os.getenv(
        "ANETOMY_ICD11_MMS_EN_CSV",
        str(_DATA_DIR / "classifications" / "icd11_mms_en.csv"),
    )
    # CSV da tools/build_osiics_index.py — lookup OSIICS in modalità sportiva (offline)
    OSIICS_LOOKUP_PATH = os.getenv(
        "ANETOMY_OSIICS_CSV",
        str(_DATA_DIR / "classifications" / "osiics_codes.csv"),
    )
    # Default 127.0.0.1: su alcuni PC "localhost" risolve in IPv6 (::1) e Streamlit (IPv4) non risponde al redirect.
    CLINICA_APP_URL = os.getenv("CLINICA_APP_URL", "http://127.0.0.1:8501")
    ANAGRAFICA_APP_URL = os.getenv("ANAGRAFICA_APP_URL", "http://127.0.0.1:8502")
    # Gate FastAPI (api/main.py): porta di default per uvicorn; override con GATE_PORT o --port
    GATE_PORT = int(os.getenv("GATE_PORT", "8000"))
    # Default analisi colloquio: Flash-Lite (economia). Per più precisione nel referto SOAP: es. gemma-4-31b-it o
    # gemini-2.5-flash — override con GEMINI_MODEL_DEFAULT.
    # Analisi colloquio: se true (default), non si salvano codici ICD/ICF/OSIICS definitivi né si chiama WHO in batch;
    # solo voci-suggerimento da completare in Codici & VAS. Legacy: ANETOMY_DEFER_AI_ICD=0.
    _defer_icd = os.getenv("ANETOMY_DEFER_AI_ICD", "1").strip().lower()
    DEFER_AI_ICD_CODES_TO_DEDICATED_PAGE = _defer_icd not in ("0", "false", "no", "off")
    # Associazione OMS fedele al dato clinico (testo originale ≠ titolo WHO; validazione post-ricerca).
    # Staging: default ON. Disabilita: ANETOMY_OMS_ASSOCIAZIONE_STRICT=0. Non ricodifica i dati storici.
    _oms_strict = os.getenv("ANETOMY_OMS_ASSOCIAZIONE_STRICT", "1").strip().lower()
    OMS_ASSOCIAZIONE_STRICT = _oms_strict not in ("0", "false", "no", "off")
    # Micro-agente selezione codice OMS tra top-N candidati (ambiguità / lemma fail → defer).
    # Staging: default ON con short-circuit se 1 candidato lemma-ok. Disabilita: ANETOMY_OMS_SELECTION_AGENT=0.
    _oms_sel_agent = os.getenv("ANETOMY_OMS_SELECTION_AGENT", "1").strip().lower()
    OMS_SELECTION_AGENT = _oms_sel_agent not in ("0", "false", "no", "off")
    # Micro-agente ICD su gap P1/P2 (senza codice / ambigui). Default OFF.
    # ANETOMY_P1_ICD_AGENT=1 forza on; =auto on se GEMINI_API_KEY presente.
    _p1_icd_agent = os.getenv("ANETOMY_P1_ICD_AGENT", "").strip().lower()
    if _p1_icd_agent in ("auto",):
        P1_ICD_AGENT = bool(
            os.getenv("GEMINI_API_KEY")
            or os.getenv("ANETOMY_GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )
    else:
        P1_ICD_AGENT = _p1_icd_agent in ("1", "true", "yes", "on")
    # Gate conformità SOAP↔Codici + apprendimento pattern (staging: default ON).
    # Disabilita: ANETOMY_SOAP_CONFORMITA_GATE=0
    _conf_gate = os.getenv("ANETOMY_SOAP_CONFORMITA_GATE", "1").strip().lower()
    SOAP_CONFORMITA_GATE_ENABLED = _conf_gate not in ("0", "false", "no", "off")
    # Blocco export PDF se gate = blocco (≥2 hard dopo rimedi). Disabilita: ANETOMY_SOAP_CONFORMITA_BLOCK_EXPORT=0
    _conf_block = os.getenv("ANETOMY_SOAP_CONFORMITA_BLOCK_EXPORT", "1").strip().lower()
    SOAP_CONFORMITA_BLOCK_EXPORT = _conf_block not in ("0", "false", "no", "off")

    # Analisi evolutiva: ancora ICD/ICF dall’ultima analisi salvata (S/O + baseline) + merge post-AI.
    # Disabilita: ANETOMY_ICD_ANCHOR_EVOLUTIVO=0
    _icd_anchor_ev = os.getenv("ANETOMY_ICD_ANCHOR_EVOLUTIVO", "1").strip().lower()
    ICD_ANCHOR_EVOLUTIVE_ENABLED = _icd_anchor_ev not in ("0", "false", "no", "off")

    # Repository Core Anamnesis + iniezione in storia_clinica (disabilita: ANETOMY_CORE_ANAMNESI_MASTER=0)
    _cam = os.getenv("ANETOMY_CORE_ANAMNESI_MASTER", "1").strip().lower()
    CORE_ANAMNESI_MASTER_ENABLED = _cam not in ("0", "false", "no", "off")
    # Finestre ASR dal testo colloquio → master (default off: evita cumuli ASR nel repository)
    _cam_tr = os.getenv("ANETOMY_CORE_ANAMNESI_FROM_TRANSCRIPT", "0").strip().lower()
    CORE_ANAMNESI_FROM_TRANSCRIPT_ENABLED = _cam_tr not in ("0", "false", "no", "off")
    # Longitudinale APR in storia_clinica da Core atomi (SoT paziente).
    # Default ON: `storia_clinica` APR resa da core (+ nuovi atomi seduta), senza dump acuti.
    # Disabilita: ANETOMY_CORE_ANAMNESI_INJECT_STORIA=0
    _cam_inj = os.getenv("ANETOMY_CORE_ANAMNESI_INJECT_STORIA", "1").strip().lower()
    CORE_ANAMNESI_INJECT_STORIA_ENABLED = _cam_inj not in ("0", "false", "no", "off")
    # Dedup automatico narrativa vs bullet repository (default off: preserva estratto Step 1 in storia_clinica)
    _cam_strip = os.getenv("ANETOMY_CORE_ANAMNESI_STRIP_STORIA_VS_REPO", "0").strip().lower()
    CORE_ANAMNESI_STRIP_STORIA_VS_REPO_ENABLED = _cam_strip in ("1", "true", "yes", "on")
    # Cache codici ICD/ICF per chiave testuale per paziente (disabilita: ANETOMY_CODICI_CACHE_PAZIENTE=0)
    _ccp = os.getenv("ANETOMY_CODICI_CACHE_PAZIENTE", "1").strip().lower()
    CODICI_CACHE_PAZIENTE_ENABLED = _ccp not in ("0", "false", "no", "off")
    # Sync pagina Codici con SOAP S/O dopo import deterministico (disabilita: ANETOMY_CODICI_SYNC_SOAP_SO=0)
    _csso = os.getenv("ANETOMY_CODICI_SYNC_SOAP_SO", "1").strip().lower()
    CODICI_SYNC_SOAP_SO_ENABLED = _csso not in ("0", "false", "no", "off")
    # Pipeline EC: Extract→Compile O/A/P (+ body). Default OFF (v7.5.3-like first visit).
    # Riattivabile per O/A/P: ANETOMY_SOAP_PIPELINE_EC=1
    _spec = os.getenv("ANETOMY_SOAP_PIPELINE_EC", "0").strip().lower()
    SOAP_PIPELINE_EC_ENABLED = _spec not in ("0", "false", "no", "off")
    # Canone S (stile v7.5.3): extract fatti → compile prosa LLM (Pipeline B).
    # Default ON. Disattiva: ANETOMY_SOAP_PIPELINE_B=0
    _spb = os.getenv("ANETOMY_SOAP_PIPELINE_B", "1").strip().lower()
    SOAP_PIPELINE_B_ENABLED = _spb not in ("0", "false", "no", "off")
    # Alias: forza B ON se impostato (anche se ANETOMY_SOAP_PIPELINE_B=0).
    _s_from_b = os.getenv("ANETOMY_SOAP_S_FROM_B", "1").strip().lower()
    SOAP_S_FROM_PIPELINE_B = _s_from_b not in ("0", "false", "no", "off")
    if SOAP_S_FROM_PIPELINE_B:
        SOAP_PIPELINE_B_ENABLED = True
    SOAP_PIPELINE_B_MAX_RETRY = int(os.getenv("ANETOMY_SOAP_PIPELINE_B_MAX_RETRY", "2"))
    # Prompt Gemini: includi estratti SOAP da analisi precedenti (disabilita: ANETOMY_PROMPT_SOAP_HISTORY=0)
    _psh = os.getenv("ANETOMY_PROMPT_SOAP_HISTORY", "1").strip().lower()
    PROMPT_SOAP_HISTORY_ENABLED = _psh not in ("0", "false", "no", "off")
    # SOAP S/O/A/P da estratto Step 1 + codifica leggera (disabilita: ANETOMY_SOAP_BODY_FROM_STEP1=0).
    # Con ANETOMY_SOAP_BROWSER_PATH=1 (default) questo percorso light viene bypassato:
    # Gemini riceve il grezzo, non lo Step1 compresso.
    _s1soap = os.getenv("ANETOMY_SOAP_BODY_FROM_STEP1", "1").strip().lower()
    SOAP_BODY_FROM_STEP1_ENABLED = _s1soap not in ("0", "false", "no", "off")
    # Path produzione: grezzo anonimizzato → 1 chiamata Gemini SOAP (stile browser).
    # Default ON. Fallback Step1-codifica: ANETOMY_SOAP_BROWSER_PATH=0
    _sbp = os.getenv("ANETOMY_SOAP_BROWSER_PATH", "1").strip().lower()
    SOAP_BROWSER_PATH_ENABLED = _sbp not in ("0", "false", "no", "off")
    # SOAP phased S→O→ICD→A→P (multi-call) sul path browser_grezzo.
    # Default OFF (pre–Path A / monolite + Pipeline B). Opt-in: ANETOMY_SOAP_PHASED=1
    _sph = os.getenv("ANETOMY_SOAP_PHASED", "0").strip().lower()
    SOAP_PHASED_ENABLED = _sph not in ("0", "false", "no", "off")
    SOAP_BROWSER_CHAR_LIMIT = int(os.getenv("ANETOMY_SOAP_BROWSER_CHAR_LIMIT", "80000"))
    # Latenza browser: non bruciare Step1 LLM/deterministico PRIMA della SOAP.
    # Inventario può restare opzionale/dopo. Disattiva: ANETOMY_SOAP_BROWSER_SKIP_STEP1=0
    _sbp_s1 = os.getenv("ANETOMY_SOAP_BROWSER_SKIP_STEP1", "1").strip().lower()
    SOAP_BROWSER_SKIP_STEP1 = _sbp_s1 not in ("0", "false", "no", "off")
    # Pipeline B writer su browser: off (default) | on | stub.
    # on = prosa_da_grezzo dopo Gemini browser (writer, non gate). off = S solo COMPITO.
    # Abilita: ANETOMY_SOAP_BROWSER_PIPELINE_B=on
    _sbp_b = os.getenv("ANETOMY_SOAP_BROWSER_PIPELINE_B", "off").strip().lower()
    SOAP_BROWSER_PIPELINE_B_MODE = _sbp_b or "off"
    # Path A: force Pipeline B prosa_da_grezzo as Path-A-owned polish even when
    # phase-S DS looks long. Default OFF — richness detector decides.
    # CC-equivalent without Path A: ANETOMY_SOAP_PHASED=0 + PIPELINE_B=on.
    # Force-B keeps Path A + always attaches B: ANETOMY_SOAP_PATH_A_FORCE_B=1
    _pafb = os.getenv("ANETOMY_SOAP_PATH_A_FORCE_B", "0").strip().lower()
    SOAP_PATH_A_FORCE_B = _pafb in ("1", "true", "yes", "on")
    # Supplemento ICD Gemini separato su browser: default OFF (codici dalla SOAP principale).
    _sbp_icd = os.getenv("ANETOMY_SOAP_BROWSER_ICD_SUPPLEMENT", "0").strip().lower()
    SOAP_BROWSER_ICD_SUPPLEMENT = _sbp_icd in ("1", "true", "yes", "on")
    # Second-pass formalize Motivo/O/P after classic extract (no new facts).
    # Default ON. Opt-out: ANETOMY_SOAP_SECTION_POLISH=0
    _ssp = os.getenv("ANETOMY_SOAP_SECTION_POLISH", "1").strip().lower()
    SOAP_SECTION_POLISH_ENABLED = _ssp not in ("0", "false", "no", "off")
    # Hint inventario deterministico pre-AI su browser_grezzo (no LLM).
    # Iniettato nel system prompt prima di Gemini. Default ON.
    # Disattiva: ANETOMY_BROWSER_INVENTORY_HINT=0
    _bih = os.getenv("ANETOMY_BROWSER_INVENTORY_HINT", "1").strip().lower()
    SOAP_BROWSER_INVENTORY_HINT = _bih not in ("0", "false", "no", "off")
    # Prova Approccio A (locale): SOAP Gemini browser = v1 locked.
    # Congela anche storia_clinica / export depura / sync Step1→S.
    # Default ON su questa copia sperimentale. Su VPS tenere ANETOMY_SOAP_V1_LOCK=0
    # finché non validato.
    _sv1 = os.getenv("ANETOMY_SOAP_V1_LOCK", "1").strip().lower()
    SOAP_V1_LOCK_ENABLED = _sv1 not in ("0", "false", "no", "off")
    # S completeness agent (grezzo↔S gaps + deterministic patch). Default ON
    # su questa copia. Disattiva: ANETOMY_SOAP_S_AGENT=0. Rispetta V1/B lock
    # (report-only su prosa owned; apply solo se S non è locked).
    _ssa = os.getenv("ANETOMY_SOAP_S_AGENT", "1").strip().lower()
    SOAP_S_AGENT_ENABLED = _ssa not in ("0", "false", "no", "off")
    # Motore S-completezza post-finalize (thin S → rebuild inventario + anti-shrink).
    # Default ON. Disattiva: ANETOMY_S_COMPLETEZZA_MOTOR=0
    _scm = os.getenv("ANETOMY_S_COMPLETEZZA_MOTOR", "1").strip().lower()
    S_COMPLETEZZA_MOTOR_ENABLED = _scm not in ("0", "false", "no", "off")
    # Temperatura browser_grezzo (0.1–0.2). Default 0.15.
    try:
        SOAP_BROWSER_TEMPERATURE = float(
            os.getenv("ANETOMY_SOAP_BROWSER_TEMPERATURE", "0.15") or "0.15"
        )
    except Exception:
        SOAP_BROWSER_TEMPERATURE = 0.15
    # Cap output tokens browser (evita dump ~50k char / json-repair vuoto). Default 8192.
    SOAP_BROWSER_MAX_OUTPUT_TOKENS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_MAX_OUTPUT_TOKENS", "8192") or "8192"
    )
    # Ceiling retry/bump (grezzo lungo tipo 188 → 16384).
    SOAP_BROWSER_HARD_CAP_OUTPUT_TOKENS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_HARD_CAP_TOKENS", "12288") or "12288"
    )
    # Oltre questa soglia di caratteri grezzo: primo pass già a hard_cap.
    SOAP_BROWSER_LONG_INPUT_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_SOAP_BROWSER_LONG_INPUT_CHARS", "20000") or "20000"
    )
    # Fail-fast browser: max chiamate LLM (1a + 1 retry). No bump chain 4+.
    SOAP_BROWSER_MAX_LLM_CALLS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_MAX_LLM_CALLS", "2") or "2"
    )
    # Hard-cap descrizione_sintomi post-map (anti dump monolitico; lean S ≤1 schermata).
    SOAP_BROWSER_DS_HARD_CAP_CHARS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_DS_HARD_CAP_CHARS", "3500") or "3500"
    )
    # Default: Step 1-first se c'è grezzo utilizzabile (inventario S → SOAP).
    # Pipeline veloce grezzo→SOAP (1 chiamata): ANETOMY_LEGACY_DIRECT_SOAP=1
    #   (con grezzo Step 1 resta obbligatorio salvo ANETOMY_LEGACY_DIRECT_FORCE=1).
    _legacy_ds = os.getenv("ANETOMY_LEGACY_DIRECT_SOAP", "0").strip().lower()
    LEGACY_DIRECT_SOAP_ENABLED = _legacy_ds not in ("0", "false", "no", "off")
    _legacy_force = os.getenv("ANETOMY_LEGACY_DIRECT_FORCE", "0").strip().lower()
    LEGACY_DIRECT_FORCE_SKIP_STEP1 = _legacy_force not in ("0", "false", "no", "off")
    # Limite grezzo inviato in direct mode (alzato: 8k tagliava troppo i colloqui lunghi).
    LEGACY_DIRECT_SOAP_CHAR_LIMIT = int(
        os.getenv("ANETOMY_LEGACY_DIRECT_SOAP_CHAR_LIMIT", "16000")
    )
    # Con legacy direct: modalità analisi evolutiva come aNETomy online (disabilita: =0).
    _legacy_ev = os.getenv("ANETOMY_LEGACY_FORCE_EVOLUTIVA", "1").strip().lower()
    LEGACY_FORCE_EVOLUTIVA = _legacy_ev not in ("0", "false", "no", "off")
    # Estrazione unificata sperimentale (NON produzione). Default OFF.
    # Attiva solo per test: ANETOMY_SOAP_UNIFIED_EXTRACT=1 con LEGACY=0.
    _soap_unified = os.getenv("ANETOMY_SOAP_UNIFIED_EXTRACT", "0").strip().lower()
    SOAP_UNIFIED_EXTRACT_ENABLED = _soap_unified not in ("0", "false", "no", "off")
    SOAP_UNIFIED_EXTRACT_MAX_OUTPUT_TOKENS = int(
        os.getenv("ANETOMY_SOAP_UNIFIED_EXTRACT_MAX_TOKENS", "16384")
    )
    # Pipeline unificata costruzione SOAP (classify → enforce → validate → polish).
    _sbv2 = os.getenv("ANETOMY_SOAP_BUILD_V2", "1").strip().lower()
    SOAP_BUILD_V2_ENABLED = _sbv2 not in ("0", "false", "no", "off")
    # Seconda passata SOAP-BUILD subito dopo Gemini (duplica il lavoro al salvataggio). Default off.
    _sbv2pg = os.getenv("ANETOMY_SOAP_BUILD_POST_GEMINI", "0").strip().lower()
    SOAP_BUILD_POST_GEMINI_ENABLED = _sbv2pg not in ("0", "false", "no", "off")
    # TART/DS: salva dopo persistenza cartella (messaggio «completata» prima). Default on.
    _tart_def = os.getenv("ANETOMY_TART_SAVE_DEFER_TO_PERSIST", "1").strip().lower()
    TART_SAVE_DEFER_TO_PERSIST = _tart_def not in ("0", "false", "no", "off")
    # Stile ACTIVE: dopo Gemini non riscrivere S/O/A (sync pulito, gate, DS-da-note, assessment-da-codici).
    # Pipeline 2.1 pesante: ANETOMY_SOAP_POST_GEMINI_LIGHT=0
    _spgl = os.getenv("ANETOMY_SOAP_POST_GEMINI_LIGHT", "1").strip().lower()
    SOAP_POST_GEMINI_LIGHT = _spgl not in ("0", "false", "no", "off")
    # TART: con SOAP light salta scan master sul testo (usa O già compilato) → meno tempo e meno nodi spurii.
    _tart_fast = os.getenv("ANETOMY_TART_PREFER_SOAP_OBJECTIVE", "1").strip().lower()
    TART_PREFER_SOAP_OBJECTIVE = _tart_fast not in ("0", "false", "no", "off")
    _tart_skip = os.getenv("ANETOMY_TART_SKIP_MASTER_TEXT_SCAN", "1").strip().lower()
    TART_SKIP_MASTER_TEXT_SCAN = _tart_skip not in ("0", "false", "no", "off")
    # Regole SOAP sperimentali (filoni A, continuità, negazioni, salienza motivo S):
    # default ON. Disattiva: ANETOMY_SOAP_REGOLE_EVOLUTIVE=0
    _srev = os.getenv("ANETOMY_SOAP_REGOLE_EVOLUTIVE", "1").strip().lower()
    SOAP_REGOLE_EVOLUTIVE_ENABLED = _srev not in ("0", "false", "no", "off")
    # Prima visita: mantieni S da compila (bridge Copia) invece di reconciliation facts (default on).
    _pv_s = os.getenv("ANETOMY_PRIMA_VISITA_USE_COMPILA_SUBJECTIVE", "1").strip().lower()
    PRIMA_VISITA_USE_COMPILA_SUBJECTIVE = _pv_s not in ("0", "false", "no", "off")
    # Assessment da codici: default ON per tool/unit; in pipeline post-Gemini è saltato se LIGHT.
    # Disattiva ovunque: ANETOMY_ASSESSMENT_DA_CODICI=0
    _a_cod = os.getenv("ANETOMY_ASSESSMENT_DA_CODICI", "1").strip().lower()
    ASSESSMENT_DA_CODICI_ENABLED = _a_cod not in ("0", "false", "no", "off")
    _s1on = os.getenv("ANETOMY_STEP1_CLINICAL_EXTRACT", "1").strip().lower()
    STEP1_CLINICAL_EXTRACT_ENABLED = _s1on not in ("0", "false", "no", "off")

    # Limite caratteri testo colloquio inviato a Step 1 / SOAP (default 120k; prompt Step 1 supporta fino a 120k).
    CLINICAL_TEXT_AI_CHAR_LIMIT = int(os.getenv("ANETOMY_CLINICAL_TEXT_AI_LIMIT", "120000"))
    # Token Step 1 — soft-fail può ritentare; MAX_TOKENS → fail-fast (1 sola chiamata).
    STEP1_MAX_OUTPUT_TOKENS = int(os.getenv("ANETOMY_STEP1_MAX_OUTPUT_TOKENS", "8192"))
    STEP1_MAX_OUTPUT_TOKENS_RETRY = int(os.getenv("ANETOMY_STEP1_MAX_OUTPUT_TOKENS_RETRY", "12288"))
    # Max 2 solo per soft-fail non-troncamento; MAX_TOKENS → fail-fast (niente 2° monolith).
    STEP1_GUARD_MAX_ATTEMPTS = int(os.getenv("ANETOMY_STEP1_GUARD_MAX_ATTEMPTS", "2"))
    _s1ff = os.getenv("ANETOMY_STEP1_FAIL_FAST_ON_MAX_TOKENS", "1").strip().lower()
    STEP1_FAIL_FAST_ON_MAX_TOKENS = _s1ff not in ("0", "false", "no", "off")
    # Se tentativo 1 già usabile (narrativa + JSON), non lanciare il 2° (risparmio ~1–2 min).
    _s1skip2 = os.getenv("ANETOMY_STEP1_GUARD_SKIP_ATTEMPT2_IF_USABLE", "1").strip().lower()
    STEP1_GUARD_SKIP_ATTEMPT2_IF_USABLE = _s1skip2 not in ("0", "false", "no", "off")
    _s1skip3 = os.getenv("ANETOMY_STEP1_GUARD_SKIP_ATTEMPT3_IF_USABLE", "1").strip().lower()
    STEP1_GUARD_SKIP_ATTEMPT3_IF_USABLE = _s1skip3 not in ("0", "false", "no", "off")
    STEP1_FACTS_CAP = int(os.getenv("ANETOMY_STEP1_FACTS_CAP", "60"))
    _s1guard = os.getenv("ANETOMY_STEP1_USE_STABLE_GUARD", "0").strip().lower()
    STEP1_USE_STABLE_GUARD = _s1guard not in ("0", "false", "no", "off")
    _s1en = os.getenv("ANETOMY_STEP1_OFFLINE_ENRICH", "0").strip().lower()
    STEP1_OFFLINE_ENRICH_ENABLED = _s1en not in ("0", "false", "no", "off")
    _s1capv2 = os.getenv("ANETOMY_STEP1_CAP_V2", "0").strip().lower()
    STEP1_CAP_V2_ENABLED = _s1capv2 not in ("0", "false", "no", "off")
    # Input oltre questa soglia usa subito il cap retry (evita un primo tentativo MAX_TOKENS inutile).
    STEP1_LONG_INPUT_CHAR_THRESHOLD = int(os.getenv("ANETOMY_STEP1_LONG_INPUT_CHAR_THRESHOLD", "35000"))
    STEP1_RPC_TIMEOUT_SEC = float(os.getenv("ANETOMY_STEP1_RPC_TIMEOUT_SEC", "180"))
    # Prima visita EC: salta monolith Step1 (se pipeline EC attiva). Inventario lean; S = Pipeline B.
    _s1ec = os.getenv("ANETOMY_STEP1_PREFER_EC_SKIP_MONOLITH", "1").strip().lower()
    STEP1_PREFER_EC_SKIP_MONOLITH = _s1ec not in ("0", "false", "no", "off")
    # Step1 lean compact: one-shot inventario su grezzo lungo (meno token OUT). Non snella la prosa S.
    _s1lean = os.getenv("ANETOMY_STEP1_LEAN_COMPACT", "1").strip().lower()
    STEP1_LEAN_COMPACT_ENABLED = _s1lean not in ("0", "false", "no", "off")
    STEP1_LEAN_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_STEP1_LEAN_CHAR_THRESHOLD", "8000")
    )
    STEP1_LEAN_MAX_OUTPUT_TOKENS = int(
        os.getenv("ANETOMY_STEP1_LEAN_MAX_OUTPUT_TOKENS", "8192")
    )
    # Grezzo molto lungo: se inventario deterministico riempie slot critici, salta lean LLM.
    _s1skip_det = os.getenv("ANETOMY_STEP1_SKIP_LEAN_IF_DETERMINISTIC_OK", "1").strip().lower()
    STEP1_SKIP_LEAN_IF_DETERMINISTIC_OK = _s1skip_det not in ("0", "false", "no", "off")
    STEP1_SKIP_LEAN_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_STEP1_SKIP_LEAN_CHAR_THRESHOLD", "20000")
    )
    # Narrativa-only lungo: default OFF (lento + MAX_TOKENS). Preferire lean compact.
    _s1narr = os.getenv("ANETOMY_STEP1_NARRATIVA_ONLY_LONG", "0").strip().lower()
    STEP1_NARRATIVA_ONLY_LONG_ENABLED = _s1narr not in ("0", "false", "no", "off")
    STEP1_NARRATIVA_ONLY_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_STEP1_NARRATIVA_ONLY_CHAR_THRESHOLD", "25000")
    )
    STEP1_MAX_NARRATIVA_CHARS = int(os.getenv("ANETOMY_STEP1_MAX_NARRATIVA_CHARS", "12000"))
    STEP1_MIN_NARRATIVA_CHARS = int(os.getenv("ANETOMY_STEP1_MIN_NARRATIVA_CHARS", "500"))
    STEP1_MAX_SPECIALISTA_MENTIONS = int(os.getenv("ANETOMY_STEP1_MAX_SPECIALISTA_MENTIONS", "4"))
    _s1gate = os.getenv("ANETOMY_STEP1_OUTPUT_GATE", "1").strip().lower()
    STEP1_OUTPUT_GATE_ENABLED = _s1gate not in ("0", "false", "no", "off")
    _lat_ch = os.getenv("ANETOMY_LATERALITA_CHIARIMENTI", "1").strip().lower()
    LATERALITA_CHIARIMENTI_ENABLED = _lat_ch not in ("0", "false", "no", "off")
    # Griglia S/D/Bilaterale + propagazione da UI: default OFF (nota informativa + modifica sezione).
    # Riattiva con ANETOMY_LATERALITA_GRIGLIA_UI=1 solo se serve il flusso legacy.
    _lat_grid = os.getenv("ANETOMY_LATERALITA_GRIGLIA_UI", "0").strip().lower()
    LATERALITA_GRIGLIA_UI_ENABLED = _lat_grid in ("1", "true", "yes", "on")
    # S canone: Contesto/A non riscrivono descrizione_sintomi (default ON).
    # Legacy Contesto→S: ANETOMY_SOAP_S_DA_CONTESTO=1
    _s_canone = os.getenv("ANETOMY_SOAP_S_CANONE", "1").strip().lower()
    SOAP_S_CANONE_ENABLED = _s_canone not in ("0", "false", "no", "off")
    _s_da_ctx = os.getenv("ANETOMY_SOAP_S_DA_CONTESTO", "0").strip().lower()
    SOAP_S_DA_CONTESTO_ENABLED = (
        (not SOAP_S_CANONE_ENABLED)
        or _s_da_ctx in ("1", "true", "yes", "on")
    )
    _mot_ch = os.getenv("ANETOMY_INTERVENTI_MOTIVAZIONI_CHIARIMENTI", "1").strip().lower()
    INTERVENTI_MOTIVAZIONI_CHIARIMENTI_ENABLED = _mot_ch not in ("0", "false", "no", "off")

    # Step 2 (SOAP + classificazione) — tuning prestazioni/qualità
    # Default conservativi: qualità alta, ma evita output eccessivamente lungo.
    STEP2_MAX_OUTPUT_TOKENS = int(os.getenv("ANETOMY_STEP2_MAX_OUTPUT_TOKENS", "16384"))
    STEP2_MAX_OUTPUT_TOKENS_LIGHT = int(os.getenv("ANETOMY_STEP2_MAX_OUTPUT_TOKENS_LIGHT", "12288"))
    STEP2_RPC_TIMEOUT_SEC = float(os.getenv("ANETOMY_STEP2_RPC_TIMEOUT_SEC", "360"))
    STEP2_MAX_RETRIES = int(os.getenv("ANETOMY_STEP2_MAX_RETRIES", "2"))
    STEP2_LIGHT_MAX_RETRIES = int(os.getenv("ANETOMY_STEP2_LIGHT_MAX_RETRIES", "1"))
    _s2lite = os.getenv("ANETOMY_STEP2_LIGHT_USE_LITE_MODEL", "1").strip().lower()
    STEP2_LIGHT_USE_LITE_MODEL = _s2lite not in ("0", "false", "no", "off")
    STEP2_LIGHT_BODY_MAX_CHARS = int(os.getenv("ANETOMY_STEP2_LIGHT_BODY_MAX_CHARS", "18000"))
    STEP2_LIGHT_SUPPLEMENT_MAX_CHARS = int(
        os.getenv("ANETOMY_STEP2_LIGHT_SUPPLEMENT_MAX_CHARS", "8000")
    )
    _s2noapp = os.getenv("ANETOMY_STEP2_LIGHT_SKIP_APPRENDIMENTI", "1").strip().lower()
    STEP2_LIGHT_SKIP_APPRENDIMENTI = _s2noapp not in ("0", "false", "no", "off")

    _slt = os.getenv("ANETOMY_SOAP_STABLE_LOW_TEMPERATURE", "1").strip().lower()
    SOAP_STABLE_LOW_TEMPERATURE = _slt not in ("0", "false", "no", "off")
    _soap_det_body = os.getenv("ANETOMY_SOAP_DETERMINISTIC_BODY_FROM_STEP1", "1").strip().lower()
    SOAP_DETERMINISTIC_BODY_FROM_STEP1_ENABLED = _soap_det_body not in (
        "0",
        "false",
        "no",
        "off",
    )
    _stable_no_full = os.getenv("ANETOMY_SOAP_STABLE_NO_FULL_FALLBACK", "1").strip().lower()
    SOAP_STABLE_NO_FULL_FALLBACK = _stable_no_full not in ("0", "false", "no", "off")
    _reanal = os.getenv("ANETOMY_SOAP_REANALISI_NO_HISTORY", "1").strip().lower()
    SOAP_REANALISI_NO_HISTORY = _reanal not in ("0", "false", "no", "off")
    _aac = os.getenv("ANETOMY_ASSESSMENT_AFTER_CODICI", "1").strip().lower()
    ASSESSMENT_AFTER_CODICI = _aac not in ("0", "false", "no", "off")
    _sed_b = os.getenv("ANETOMY_SEDUTA_BUNDLE_FROZEN", "1").strip().lower()
    SEDUTA_BUNDLE_FROZEN_ON_REANALISI = _sed_b not in ("0", "false", "no", "off")
    # Preferito: flash-lite quando disponibile. Su 404 «no longer available to new users»
    # il codice ritenta con GEMINI_MODEL_UNAVAILABLE_FALLBACK (default 2.5-flash).
    GEMINI_MODEL_DEFAULT = os.getenv("GEMINI_MODEL_DEFAULT", "gemini-2.5-flash-lite").strip()
    # Path browser_grezzo: default economia (flash-lite). Override esplicito:
    # ANETOMY_SOAP_BROWSER_MODEL=gemini-2.5-flash (o scelta UI / argomento esplicito).
    GEMINI_MODEL_BROWSER = os.getenv(
        "ANETOMY_SOAP_BROWSER_MODEL",
        os.getenv("GEMINI_MODEL_BROWSER", "gemini-2.5-flash-lite"),
    ).strip() or "gemini-2.5-flash-lite"
    # Solo se il preferito (tipicamente flash-lite) è 404/unavailable — non per qualità.
    # Primario AC-148: gemini-2.5-flash. Se anche quello è «new users» 404, catena secondaria.
    GEMINI_MODEL_UNAVAILABLE_FALLBACK = (
        os.getenv(
            "ANETOMY_GEMINI_UNAVAILABLE_FALLBACK",
            os.getenv("GEMINI_MODEL_UNAVAILABLE_FALLBACK", "gemini-2.5-flash"),
        ).strip()
        or "gemini-2.5-flash"
    )
    GEMINI_MODEL_UNAVAILABLE_FALLBACK_CHAIN = (
        os.getenv(
            "ANETOMY_GEMINI_UNAVAILABLE_FALLBACK_CHAIN",
            os.getenv(
                "GEMINI_MODEL_UNAVAILABLE_FALLBACK_CHAIN",
                "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-latest",
            ),
        ).strip()
        or "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-latest"
    )
    # Primo modello tentato per traduzioni WHO e Vision dashboard (indipendente dalla SOAP). Default: economia.
    GEMINI_MODEL_NON_SOAP_FIRST = os.getenv("GEMINI_MODEL_NON_SOAP_FIRST", "gemini-2.5-flash-lite").strip()
    # Dettatura Smart: Google Cloud STT centralizzato APS (opt-in profilo).
    # Fail-closed se OFF o credenziali assenti. Credenziali solo server-side.
    _gcp_stt = os.getenv("ANETOMY_GCP_STT_ENABLED", "0").strip().lower()
    GCP_STT_ENABLED = _gcp_stt in ("1", "true", "yes", "on")
    GCP_STT_LANGUAGE = (os.getenv("ANETOMY_GCP_STT_LANGUAGE") or "it-IT").strip() or "it-IT"
    GCP_STT_PROJECT = (
        (os.getenv("ANETOMY_GCP_STT_PROJECT") or "").strip()
        or (os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
    )
    # Escape hatch: forza Web Speech anche con GCP on (default OFF).
    # Senza GCP, Smart Colloquio usa già Web Speech automaticamente.
    _ws_legacy = os.getenv("ANETOMY_WEBSPEECH_LEGACY", "0").strip().lower()
    WEBSPEECH_LEGACY = _ws_legacy in ("1", "true", "yes", "on")

    # ASR file-audio legacy (Gemini opt-in). Path voce Smart = GCP STT opt-in;
    # Whisper live/upload non è più esposto. Default OFF; =1 riattiva solo endpoint file ASR.
    # SOAP resta solo su testo anonimizzato (Approccio A / soap_v1_lock intatto).
    _colloquio_asr = os.getenv("ANETOMY_COLLOQUIO_ASR", "0").strip().lower()
    COLLOQUIO_ASR_ENABLED = _colloquio_asr in ("1", "true", "yes", "on")
    # Engine residuo upload: gemini (default) | whisper (legacy, non esposto in UI).
    # Override ANETOMY_COLLOQUIO_ASR_ENGINE. Live Whisper endpoint è dismesso (410).
    COLLOQUIO_ASR_ENGINE = (
        os.getenv("ANETOMY_COLLOQUIO_ASR_ENGINE", "gemini").strip().lower() or "gemini"
    )
    # Whisper locale (faster-whisper / openai-whisper). Opzionale: pip install faster-whisper
    # Default ``small``: ``base`` troppo debole su italiano clinico (garbling fonetico).
    # Override: ANETOMY_WHISPER_MODEL=tiny|base|small|medium (download una tantum).
    WHISPER_MODEL_SIZE = (
        os.getenv("ANETOMY_WHISPER_MODEL", "small").strip().lower() or "small"
    )
    # Sempre italiano di default; "auto"/"detect" sono rifiutati in whisper_asr
    # (normalize → it) per evitare drift multilingual sul live mic.
    WHISPER_LANGUAGE = (
        os.getenv("ANETOMY_WHISPER_LANGUAGE", "it").strip().lower() or "it"
    )
    WHISPER_DEVICE = (
        os.getenv("ANETOMY_WHISPER_DEVICE", "auto").strip().lower() or "auto"
    )
    # Prompt iniziale IT clinico (lessico MSK/ORL generico). Env vuoto → off.
    # Se la var non è settata, whisper_asr usa il default corpus-driven.
    WHISPER_INITIAL_PROMPT = os.getenv("ANETOMY_WHISPER_INITIAL_PROMPT", None)
    try:
        COLLOQUIO_LIVE_CHUNK_SEC = float(
            (os.getenv("ANETOMY_COLLOQUIO_LIVE_CHUNK_SEC") or "60").replace(",", ".")
        )
    except ValueError:
        COLLOQUIO_LIVE_CHUNK_SEC = 60.0
    try:
        COLLOQUIO_LIVE_MAX_CHUNK_BYTES = int(
            float(
                (os.getenv("ANETOMY_COLLOQUIO_LIVE_MAX_CHUNK_MB") or "8").replace(",", ".")
            )
            * 1024
            * 1024
        )
    except ValueError:
        COLLOQUIO_LIVE_MAX_CHUNK_BYTES = 8 * 1024 * 1024
    # ASR dedicato (audio): flash-lite è multimodale con audio e più veloce di flash/pro.
    # Override qualità: ANETOMY_COLLOQUIO_ASR_MODEL=gemini-2.5-flash
    COLLOQUIO_ASR_MODEL = os.getenv(
        "ANETOMY_COLLOQUIO_ASR_MODEL", "gemini-2.5-flash-lite"
    ).strip()
    try:
        _asr_max_mb = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_MAX_MB") or "40").replace(",", ".")
        )
    except ValueError:
        _asr_max_mb = 40.0
    COLLOQUIO_ASR_MAX_BYTES = int(max(1.0, _asr_max_mb) * 1024 * 1024)
    try:
        _asr_warn_mb = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_WARN_MB") or "8").replace(",", ".")
        )
    except ValueError:
        _asr_warn_mb = 8.0
    COLLOQUIO_ASR_WARN_BYTES = int(max(0.5, _asr_warn_mb) * 1024 * 1024)
    # Chunking temporale (ffmpeg): spezza sedute lunghe per evitare grezzo a metà durata.
    _asr_chunk = os.getenv("ANETOMY_COLLOQUIO_ASR_CHUNKING", "1").strip().lower()
    COLLOQUIO_ASR_CHUNKING = _asr_chunk in ("1", "true", "yes", "on")
    try:
        COLLOQUIO_ASR_CHUNK_SEC = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_CHUNK_SEC") or "480").replace(",", ".")
        )
    except ValueError:
        COLLOQUIO_ASR_CHUNK_SEC = 480.0
    try:
        COLLOQUIO_ASR_CHUNK_OVERLAP_SEC = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_CHUNK_OVERLAP_SEC") or "20").replace(",", ".")
        )
    except ValueError:
        COLLOQUIO_ASR_CHUNK_OVERLAP_SEC = 20.0
    try:
        COLLOQUIO_ASR_CHUNK_MIN_SEC = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_CHUNK_MIN_SEC") or "600").replace(",", ".")
        )
    except ValueError:
        COLLOQUIO_ASR_CHUNK_MIN_SEC = 600.0
    try:
        COLLOQUIO_ASR_COVERAGE_RATIO = float(
            (os.getenv("ANETOMY_COLLOQUIO_ASR_COVERAGE_RATIO") or "0.85").replace(",", ".")
        )
    except ValueError:
        COLLOQUIO_ASR_COVERAGE_RATIO = 0.85
    try:
        COLLOQUIO_ASR_MAX_OUTPUT_TOKENS = int(
            os.getenv("ANETOMY_COLLOQUIO_ASR_MAX_OUTPUT_TOKENS") or "8192"
        )
    except ValueError:
        COLLOQUIO_ASR_MAX_OUTPUT_TOKENS = 8192
    # Se impostato (es. http://127.0.0.1:8000/), Clinica e Anagrafica reindirizzano qui invece di mostrare il form login Streamlit
    GATE_LOGIN_URL = os.getenv("GATE_LOGIN_URL", "").strip().rstrip("/")
    # Default 0: nessun redirect al gate sull'Anagrafica (portale paziente su :8502/?portale=&token=).
    # Accesso unico resta sul gate per la Clinica se GATE_LOGIN_URL è impostato lì.
    # Impostare GATE_LOGIN_ANAGRAFICA=1 solo se vuoi anche l'Anagrafica dietro al gate.
    _gla = os.getenv("GATE_LOGIN_ANAGRAFICA", "0").strip().lower()
    GATE_LOGIN_ANAGRAFICA = _gla not in ("0", "false", "no", "off")
    # URL del server launcher (tools/serve_launcher.py): link in formato HTML puro per WhatsApp
    ANAGRAFICA_LAUNCHER_URL = os.getenv("ANAGRAFICA_LAUNCHER_URL", "").rstrip("/")
    
    PAGE_CONFIG = {
        'page_title': "aNETomy Clinica",
        'page_icon': "🔬",
        'layout': "wide",
        'initial_sidebar_state': "expanded"
    }
    
    # WHO API Credentials (default)
    WHO_CLIENT_ID = "8922661c-3a7e-4530-87fc-6ad32d93d9d5_c3515dfc-d325-439f-9f04-993312d10dfe"
    WHO_CLIENT_SECRET = "3tk4UQKDDoRfEy7d8zDKryp0p8bNYrvPubIW0/i1h08="

    @classmethod
    def contratti_firmati_user_dir(cls, user_id) -> Path:
        """Directory per PDF contratti firmati: `contratti_firmati/user_<id>/` (root progetto)."""
        return cls._PROJECT_ROOT / "contratti_firmati" / f"user_{user_id}"

    @classmethod
    def setup_page(cls):
        """Imposta titolo tab browser e layout. Va chiamato a ogni run, prima di altri comandi st.*."""
        try:
            st.set_page_config(**cls.PAGE_CONFIG)
        except Exception:
            # Già chiamato in questo run (es. doppio setup) — non bloccare l'app
            pass
    
    @classmethod
    def init_session_state(cls):
        """✅ INIZIALIZZAZIONE CORRETTA dello stato della sessione"""
        # ✅ STATO DI NAVIGAZIONE
        if 'pagina_corrente' not in st.session_state:
            st.session_state.pagina_corrente = "🏠 Home"
        
        # ✅ STATO AUTENTICAZIONE
        if 'logged_in' not in st.session_state:
            st.session_state.logged_in = False
        if 'user' not in st.session_state:
            st.session_state.user = None
            
        # ✅ STATO PAZIENTE
        if 'paziente_corrente' not in st.session_state:
            st.session_state.paziente_corrente = None
            
        # ✅ STATO API
        if 'api_key' not in st.session_state:
            st.session_state.api_key = ""
        if 'gemini_modello_analisi' not in st.session_state:
            _gm = getattr(cls, "GEMINI_MODEL_DEFAULT", "gemini-2.5-flash-lite")
            st.session_state.gemini_modello_analisi = _gm
        
        # ✅ VERSIONE APPLICAZIONE
        if 'app_version' not in st.session_state:
            st.session_state.app_version = cls.APP_VERSION
            
        # ✅ PULIZIA STATI TEMPORANEI (previene loop)
        stati_temporanei = [
            'redirect_to_dashboard', 'redirect_to_soap', 'paziente_selezionato',
            'paziente_registrato', 'colloquio_da_analizzare', 'analisi_da_visualizzare'
        ]
        
        for stato in stati_temporanei:
            if stato in st.session_state:
                del st.session_state[stato]
        