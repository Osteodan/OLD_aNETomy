import streamlit as st
import time
import hashlib
import html
import copy
import json
from datetime import date, datetime
from datetime import time as dt_time
from ui.page_state import (
    PAGINA_CERCA_PAZIENTE,
    PAGINA_DASHBOARD_PAZIENTE,
    PAGINA_HOME,
    PAGINA_NUOVO_COLLOQUIO,
    PAGINA_NUOVO_PAZIENTE,
    clear_nuovo_colloquio_form_state as _clear_nuovo_colloquio_form_state,
    mark_colloquio_form_loaded as _mark_colloquio_form_loaded,
    clear_session_keys as _clear_session_keys,
    naviga_dashboard_paziente as _naviga_dashboard_paziente,
    render_torna_storico_button as _render_torna_storico_button,
    resolve_paziente_id_from_session as _resolve_paziente_id_from_session,
    set_analisi_in_corso as _set_analisi_in_corso,
    torna_a_storico_colloqui as _torna_a_storico_colloqui,
    vai_a_pagina as _vai_a_pagina,
)
from core.session_transfer import append_session_query_param
from core.streamlit_compat import link_button_compat
from reingegnerizzazione_v2.ui.anagrafica_urls import anagrafica_app_base_url
from reingegnerizzazione_v2.ui.colloquio_analysis_adapter import (
    build_colloquio_analysis_service as _build_colloquio_analysis_service_v2,
)
from reingegnerizzazione_v2.ui.analysis_feedback import (
    finalizza_successo_analisi as _finalizza_successo_analisi_v2,
    mostra_errore_analisi as _mostra_errore_analisi_v2,
)
from reingegnerizzazione_v2.ui.analysis_orchestrator import (
    esegui_analisi_colloquio as _esegui_analisi_colloquio_v2,
)
from core.gemini_model_prefs import render_gemini_model_selectbox as _render_gemini_model_selectbox_v2
from reingegnerizzazione_v2.ui.analysis_params import (
    decidi_modalita_analisi_da_num_colloqui as _decidi_modalita_analisi_da_num_colloqui_v2,
    decidi_modalita_analisi_per_paziente as _decidi_modalita_analisi_per_paziente_v2,
    normalizza_tipo_rilevazione_anatomica as _normalizza_tipo_rilevazione_anatomica_v2,
)
from reingegnerizzazione_v2.ui.analysis_error_fallbacks import (
    mostra_errore_analisi_con_traceback as _mostra_errore_analisi_con_traceback_v2,
)
from ui.home_clinica import PaginaHome  # hub Clinica v7.5.3+
from ui.analysis_status import (
    begin_analysis_status,
    end_analysis_status,
    record_analysis_timing,
    set_analysis_status,
)
from reingegnerizzazione_v2.ui.analysis_messages import (
    MSG_ANALISI_OK_DASHBOARD,
    MSG_ANALISI_OK_GENERIC,
    MSG_ERR_ANALISI_COLLOQUIO,
    MSG_INFO_AGGIORNATO_SENZA_ANALISI,
    MSG_INFO_AGGIORNATO_SENZA_ANALISI_STORICO,
    MSG_INFO_SALVATO_SENZA_ANALISI,
    MSG_INFO_SALVATO_SENZA_ANALISI_STORICO,
    MSG_WARN_AGGIORNATO_ANALISI_NON_COMPLETATA,
    MSG_WARN_SALVATO_ANALISI_NON_COMPLETATA,
    MSG_WARN_VERIFICA_TESTO_E_API,
)
from reingegnerizzazione_v2.ui.session_keys import (
    KEY_ANALISI_ESTRAZIONE_DA_VALIDARE,
    KEY_ANALISI_IN_CORSO,
    KEY_COLLOQUIO_DA_CARICARE_ANALISI,
    KEY_COLLOQUIO_DA_VISUALIZZARE,
    KEY_MOSTRA_STORICO_COLLOQUI,
    KEY_PROFILO_ANALISI_PENDING,
    KEY_TEMPLATE_USED_FOR_COLLOQUIO,
)
from reingegnerizzazione_v2.ui.analysis_prechecks import (
    check_precondizioni_salva_e_analizza as _check_precondizioni_salva_e_analizza_v2,
)
from reingegnerizzazione_v2.ui.recent_colloquio_guard import (
    trova_colloquio_recente_duplicato as _trova_colloquio_recente_duplicato_v2,
)
from reingegnerizzazione_v2.ui.kpi_helpers import (
    _estrai_phs_da_soap,
    _estrai_priorita_da_soap,
    _render_phs_sparkline,
)

# Template suggerito per colloquio (usato in Nuovo Colloquio)
TEMPLATE_COLLOQUIO = """ANAMNESI (Soggettivo):
Anamnesi: [storia clinica, comorbidità, farmaci, antecedenti]
Sintomi riferiti: [motivo consulto, sintomi attuali, fattori aggravanti/allevianti]

OBIETTIVO (se eseguito):
Palpazione TART: [reperti palpatori, disfunzioni somatiche, trigger points]
Valutazione funzionale: [ROM, test clinici, limitazioni funzionali osservate]

VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:
[sintesi clinica, priorità, trend rispetto sedute precedenti se citato]

PLAN:
[pianificazione trattamento: esercizi, esami da prescrivere, monitoraggio]"""


def _plain_trascrizione_da_upload(nome_file: str, raw: bytes) -> str:
    """Delegato a Smart: stesse estensioni/MIME/limite 2 MB → grezzo senza ASR."""
    from application.smart.trascrizione_upload import plain_trascrizione_da_upload

    return plain_trascrizione_da_upload(nome_file, raw)

def _mostra_dettatura_browser_html() -> None:
    """Legacy Web Speech iframe — solo se ``ANETOMY_WEBSPEECH_LEGACY=1``.

    Path prodotto Smart: GCP STT opt-in. Clinica non espone microfono di default.
    """
    try:
        from core.gcp_stt import webspeech_legacy_enabled
    except Exception:
        webspeech_legacy_enabled = lambda: False  # type: ignore
    if not webspeech_legacy_enabled():
        st.caption(
            "Dettatura vocale: attiva l’opt-in **Dettatura cloud** dal profilo / "
            "Preferenze Smart (quota mensile APS). Qui digita o incolla il testo."
        )
        return
    try:
        import streamlit.components.v1 as components
    except Exception:
        return
    st.markdown("---")
    st.markdown("#### 🎤 Dettatura browser (Web Speech — legacy)")
    st.caption(
        "Percorso legacy (flag server). Preferisci **Smart → Colloquio** con dettatura cloud APS. "
        "**Privacy:** il browser può usare un servizio cloud (Google in Chrome). "
        "In Clinica il testo resta nell’iframe: **copia** nel grezzo sotto. "
        "Punteggiatura: di’ «punto», «virgola», «a capo»…"
    )
    components.html(
        """
<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"/>
<style>
  body{font-family:system-ui,sans-serif;margin:0;padding:2px 0;color:#222;font-size:13px}
  .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
  button{padding:6px 10px;cursor:pointer}
  #st{color:#555} #err{color:#b00020;margin:4px 0 0}
  #interim{color:#777;font-style:italic;min-height:1.1em;margin:4px 0 0}
  textarea{width:100%;box-sizing:border-box;margin-top:6px;min-height:64px}
  .hint{color:#666;font-size:11px;margin:4px 0 0}
</style></head><body>
<div class="row">
  <button type="button" id="go">🎤 Dettatura</button>
  <button type="button" id="stop" disabled>⏹ Stop</button>
  <button type="button" id="punct">✦ Punteggiatura</button>
  <span id="st">Pronto</span>
</div>
<div id="interim"></div>
<div id="err"></div>
<textarea id="buf" placeholder="Testo dettato — poi Copia / Incolla nel grezzo sotto"></textarea>
<p class="hint">Per la punteggiatura di’ “punto”, “virgola”, “a capo”… Firefox/Safari spesso non supportano SpeechRecognition → digita o usa Smart Colloquio.</p>
<script>
(function(){
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var go = document.getElementById("go");
  var stopBtn = document.getElementById("stop");
  var punctBtn = document.getElementById("punct");
  var stEl = document.getElementById("st");
  var err = document.getElementById("err");
  var interim = document.getElementById("interim");
  var buf = document.getElementById("buf");
  var rec = null, want = false, sessStart = 0;
  var CMDS = [
    [/punto\\s+e\\s+virgola/gi, ";"], [/punto\\s+interrogativo/gi, "?"],
    [/punto\\s+esclamativo/gi, "!"], [/due\\s+punti/gi, ":"],
    [/nuova\\s+riga/gi, "\\n"], [/a\\s+capo/gi, "\\n"],
    [/virgola/gi, ","], [/punto/gi, "."]
  ];
  var CUES = "poi|quindi|per[oò]|comunque|allora|inoltre|adesso|ok|okay|infatti|tuttavia";
  function wb(src, re, repl){
    var out="", last=0, m, r=new RegExp(re.source, re.flags.indexOf("g")>=0?re.flags:re.flags+"g");
    while((m=r.exec(src))!==null){
      var s=m.index, e=s+m[0].length;
      var b=s>0?src.charAt(s-1):"", a=e<src.length?src.charAt(e):"";
      if(/[\\wÀ-ÿ]/i.test(b)||/[\\wÀ-ÿ]/i.test(a)) continue;
      out+=src.slice(last,s)+repl; last=e;
    }
    return out+src.slice(last);
  }
  function spoken(t){
    if(!t) return t||"";
    var out=String(t);
    for(var i=0;i<CMDS.length;i++) out=wb(out, CMDS[i][0], CMDS[i][1]);
    out=out.replace(/\\s+([.,;:!?])/g,"$1").replace(/([.,;:!?])(?=[^\\s\\n.,;:!?])/g,"$1 ");
    return out.replace(/[^\\S\\n]+/g," ").replace(/ *\\n */g,"\\n");
  }
  function light(t, force){
    if(!t||!String(t).trim()) return t||"";
    t=spoken(String(t).replace(/\\r\\n/g,"\\n"));
    if(force||!/[.!?]/.test(t)){
      t=t.replace(new RegExp("([a-zàèéìòù])\\\\s+("+CUES+")\\\\b","gi"), function(_m,p,c){return p+". "+c;});
    }
    t=t.replace(/([.!?])([A-ZÀÈÉÌÒÙa-zàèéìòù])/g,"$1 $2").replace(/([,;:])([^\\s\\d\\n])/g,"$1 $2");
    t=t.replace(/[^\\S\\n]{2,}/g," ").replace(/ +([,.;:!?])/g,"$1").replace(/([.!?]){2,}/g,"$1");
    t=t.replace(/([.!?]\\s+)([a-zàèéìòù])/g,function(_m,a,b){return a+b.toUpperCase();});
    t=t.replace(/(^|\\n)([a-zàèéìòù])/g,function(_m,a,b){return a+b.toUpperCase();}).trim();
    if(t && /[a-zàèéìòù]/.test(t.charAt(0))) t=t.charAt(0).toUpperCase()+t.slice(1);
    return t;
  }
  function setSt(m){ stEl.textContent = m || ""; }
  function setErr(m){ err.textContent = m || ""; }
  function append(t){
    t = spoken(String(t||"")).replace(/^\\s+|\\s+$/g,""); if(!t) return;
    var cur = buf.value || "";
    buf.value = !cur ? t : (/\\s$/.test(cur) ? cur + t : cur + " " + t);
  }
  function punctSpan(){
    var cur=buf.value||"", start=Math.max(0,Math.min(sessStart,cur.length));
    var span=cur.slice(start); if(!span.trim()) return;
    buf.value=cur.slice(0,start)+light(span,false);
  }
  if(!SR){
    go.disabled = true;
    setSt("Non supportata — prova Chrome");
    setErr("SpeechRecognition assente in questo browser.");
    return;
  }
  function halt(){
    want = false;
    go.disabled = false; stopBtn.disabled = true;
    interim.textContent = "";
    punctSpan();
    setSt("Stop");
    if(rec){ try{ rec.onend=null; rec.stop(); }catch(e){} try{ rec.abort(); }catch(e2){} }
  }
  go.onclick = function(){
    setErr(""); interim.textContent = "";
    sessStart = (buf.value||"").length;
    if(!rec){
      rec = new SR();
      rec.lang = "it-IT"; rec.continuous = true; rec.interimResults = true;
      rec.onresult = function(ev){
        var im = "";
        for(var i=ev.resultIndex;i<ev.results.length;i++){
          var r=ev.results[i], p=(r[0]&&r[0].transcript)||"";
          if(r.isFinal) append(p); else im += p;
        }
        interim.textContent = im ? ("… "+im) : "";
        if(want) setSt("In ascolto…");
      };
      rec.onerror = function(ev){
        var c=(ev&&ev.error)||"";
        if(c==="aborted") return;
        if(c==="not-allowed") setErr("Permesso microfono negato.");
        else if(c==="network") setErr("Errore rete del servizio di riconoscimento.");
        else setErr("Errore: "+c);
        if(c==="not-allowed"||c==="network"||c==="audio-capture") halt();
      };
      rec.onend = function(){
        if(want){ try{ rec.start(); return; }catch(e){} }
        go.disabled=false; stopBtn.disabled=true; interim.textContent="";
        punctSpan(); setSt("Terminata");
      };
    }
    want = true;
    try{ rec.start(); }catch(e){ setErr(String(e&&e.message||e)); want=false; return; }
    go.disabled = true; stopBtn.disabled = false; setSt("In ascolto…");
  };
  stopBtn.onclick = halt;
  punctBtn.onclick = function(){ buf.value = light(buf.value||"", true); setSt("Punteggiatura applicata"); };
})();
</script>
</body></html>
        """,
        height=240,
    )


def _mostra_live_mic_whisper_verso_testo(
    *,
    testo_key: str,
    widget_key_suffix: str,
) -> bool:
    """Legacy no-op: Whisper live mic rimosso; path voce = GCP STT Smart opt-in."""
    return False


def _mostra_upload_audio_asr_verso_testo(
    *,
    testo_key: str,
    widget_key_suffix: str,
    caption_prefix: str = "",
    show_disabled_hint: bool = True,
) -> bool:
    """
    Clinica: digita/incolla; Web Speech solo se ANETOMY_WEBSPEECH_LEGACY=1.
    Smart voce = GCP STT opt-in (Preferenze).
    """
    _mostra_dettatura_browser_html()
    return False


class PaginaLogin:
    """Pagina di login"""
    
    def __init__(self, auth_manager):
        self.auth = auth_manager
    
    def mostra(self):
        from ui.login_gate_redirect import maybe_redirect_to_single_login_page

        if maybe_redirect_to_single_login_page():
            return
        # Marcatore per CSS: pulsante Accedi rosso solo in login
        st.markdown('<div class="login-page-active" style="display:none" aria-hidden="true"></div>', unsafe_allow_html=True)
        # Forza pulsante Accedi rosso come il logo (solo in questa pagina c'è un solo form)
        st.markdown("""
        <style>
        [data-testid="stForm"] [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="baseButton-primary"] button,
        [data-testid="stForm"] button[kind="primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type button,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button[type="submit"],
        div[class*="login_accedi_btn"],
        div[class*="login_accedi_btn"] button {
            background-color: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stForm"] [data-testid="baseButton-primary"]:hover,
        [data-testid="stForm"] button[kind="primary"]:hover,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button:hover {
            background-color: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        </style>
        """, unsafe_allow_html=True)
        # Logo + Header tutto insieme come nella home page - IDENTICO
        _, col, _ = st.columns([1, 2, 1])
        with col:
            # Usa cache per velocizzare il caricamento
            from ui.components import UIComponents
            logo_path = UIComponents._load_logo_anetomy()
            if logo_path:
                st.image(logo_path, width=550)
            else:
                st.error("Logo non trovato")

        with st.form("login_form"):
            st.subheader("🔐 Accesso al Sistema")
            
            # Fix autocomplete + campi login con tono leggermente più chiaro dello sfondo
            st.markdown("""
            <style>
            input[type="text"][data-testid*="textInput"]:first-of-type {
                autocomplete: username !important;
            }
            input[type="password"] {
                autocomplete: current-password !important;
            }
            [data-testid="stForm"] [data-testid="stTextInput"] input,
            [data-testid="stForm"] input[type="text"],
            [data-testid="stForm"] input[type="password"] {
                background-color: rgba(255, 255, 255, 0.1) !important;
                color: #f1f5f9 !important;
                -webkit-text-fill-color: #f1f5f9 !important;
                border: 1px solid rgba(248, 250, 252, 0.25) !important;
                border-radius: 6px !important;
                padding: 0.5rem 0.75rem !important;
                font-size: 1rem !important;
            }
            </style>
            """, unsafe_allow_html=True)
            
            username = st.text_input("Username", placeholder="Inserisci il tuo username", key="login_username")
            password = st.text_input("Password", type="password", placeholder="Inserisci la tua password", key="login_password")
            
            col1, col2 = st.columns([1, 1])
            with col1:
                login_button = st.form_submit_button("🚪 Accedi", type="primary", width='stretch', key="login_accedi_btn")
            with col2:
                reset_button = st.form_submit_button("🔄 Reset", type="secondary", width='stretch')
            
            if login_button:
                if username and password:
                    with st.spinner("Verifica credenziali..."):
                        user_data = self.auth.login_user(username, password, app_type="clinica")
                        
                        if user_data:
                            # Verifica che l'utente abbia accesso all'app clinica
                            app_access = user_data.get("app_access", "clinica")
                            if app_access not in ["clinica", "entrambe"]:
                                st.error("Accesso negato: questo utente non ha permessi per l'App Clinica. Contatta l'amministratore.")
                                try:
                                    tok = user_data.get("session_token")
                                except Exception:
                                    tok = None
                                if tok:
                                    url_anagrafica = append_session_query_param(anagrafica_app_base_url(), tok)
                                    link_button_compat(
                                        "↩️ Torna all'App Anagrafica",
                                        url=url_anagrafica,
                                        type="primary",
                                        open_in_new_tab=False,
                                    )
                            else:
                                st.session_state.user = user_data
                                st.session_state.logged_in = True
                                st.session_state.session_token = user_data['session_token']
                                from ui.page_state import (
                                    PAGINA_HOME,
                                    admin_hub_page,
                                )
                                if (user_data.get("ruolo") or "").strip().lower() == "admin":
                                    st.session_state.pagina_corrente = admin_hub_page()
                                    st.session_state.admin_inbox_tab_first = True
                                    st.session_state.user = {
                                        **user_data,
                                        "app_access": "clinica",
                                    }
                                else:
                                    st.session_state.pagina_corrente = PAGINA_HOME  # Imposta Home dopo login
                                
                                # IMPORTANTE: Carica SOLO l'API key dell'utente corrente, altrimenti resetta
                                if user_data.get('api_key_saved'):
                                    st.session_state.api_key = user_data['api_key_saved']
                                else:
                                    # Se l'utente non ha API key salvata, resetta quella nel session_state
                                    st.session_state.api_key = ""
                                
                                st.success(f"Benvenuto, {user_data['username']}!")
                                # Rimuovo sleep per velocizzare il login - rerun immediato
                                st.rerun()
                        else:
                            st.error("Credenziali non valide, utente disattivato o accesso negato all'App Clinica")
                else:
                    st.error("Inserisci username e password")
            
            if reset_button:
                st.info("Contatta l'amministratore per il reset della password")

        # Nota legale ridotta + Created by (centrata)
        st.markdown("""
        <div style="
            margin-top: 1rem;
            padding: 0.5rem 0.75rem;
            font-size: 0.75rem;
            color: #6D6E71;
            line-height: 1.4;
            border-top: 1px solid rgba(109,110,113,0.3);
            text-align: center;
        ">
            Strumento di supporto alla ricerca, uso esclusivo soci The Anatomical Network APS.<br/>
            <span style="opacity: 0.9;">Created by <strong>aNETomy</strong> | 2026</span>
        </div>
        """, unsafe_allow_html=True)

        # Stile pulsante Accedi rosso iniettato alla fine per massima priorità sul tema
        st.markdown("""
        <style>
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"] *,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button {
            background-color: #c41e3a !important;
            background: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"]:hover,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button:hover {
            background-color: #a01830 !important;
            background: #a01830 !important;
            border-color: #a01830 !important;
        }
        </style>
        """, unsafe_allow_html=True)


class PaginaNuovoPaziente:
    """Pagina per la registrazione di nuovi partecipanti alla ricerca - VERSIONE FUNZIONANTE"""
    
    def __init__(self, paziente_model):
        self.paziente_model = paziente_model
    
    def mostra(self):
        user_role = st.session_state.user.get('ruolo')
        user_id = st.session_state.user.get('user_id')

        from core.auth import AuthManager

        auth_manager = AuthManager(self.paziente_model.db)
        user_fase = auth_manager.get_user_fase_progetto(user_id)
        fase_2_globale = auth_manager.get_fase_2_globale()

        # Onboarding documenti: in Fase 1 servono NDA+Contratto+Dichiarazione; in Fase 2 no (si usa stato legale sotto)
        if user_role != "admin":
            if user_fase == "Fase 1":
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                if not documenti_ok:
                    nome_pagina = (
                        "👤 Il Mio Profilo" if user_role in ["operatore", "supervisore"] else "👥 Gestione Utenti"
                    )
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 incompleta**")
                    st.warning(
                        f"""
                ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**

                {chr(10).join([f"❌ {doc}" for doc in documenti_mancanti])}

                **Cosa fare:**
                1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                2. Compila e firma i documenti mancanti
                3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                4. Attendi l'approvazione dell'amministratore

                Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                """
                    )
                    st.info(
                        f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione."
                    )
                    return

        # Blocco creazione pazienti reali se Fase 2 non abilitata (tranne admin)
        # Con documenti F2 incompleti o globale OFF: si possono solo schede inventate (esercitazione).
        solo_esercitazione_f2 = False
        if user_fase == 'Fase 2' and user_role != 'admin':
            if not fase_2_globale:
                solo_esercitazione_f2 = True
                st.warning(
                    "⚠️ **Fase 2 globale non abilitata:** puoi registrare solo **dati inventati** (esercitazione)."
                )
            user_status_legale = auth_manager.get_user_status_legale(user_id)
            if user_status_legale != 'Approved':
                solo_esercitazione_f2 = True
                st.warning(
                    "⚠️ **Documentazione Fase 2 incompleta:** puoi usare solo **dati inventati** "
                    "(esercitazione). Per partecipanti reali completa Contratto, NDA, Nomina e "
                    "Integrazione Art. 30 in **Il Mio Profilo → Documenti**."
                )

        _pref_cod = st.session_state.pop("nuovo_paziente_prefill_codice", None)
        if _pref_cod:
            st.session_state["nuovo_paz_codice_input"] = str(_pref_cod).strip().upper()
        
        # Contesto pagina (titolo: chrome sidebar); Fase 1 → guida demo; Fase 2 → avvisi consenso
        if user_fase == 'Fase 1':
            # Marcatore per CSS: pulsante "Apri App Anagrafica" rosso come login
            st.markdown('<div class="fase1-crea-demo-page" style="display:none" aria-hidden="true"></div>', unsafe_allow_html=True)
            with st.expander("🔒 Ambiente Demo (Fase 1) - Esercitazione per Fase 2", expanded=False):
                st.markdown("""
                **Obiettivo:** Familiarizzare con la procedura di creazione pazienti e colloqui prima di iniziare la Fase 2 (ricerca clinica reale).

                **Come procedere:**

                1. **Crea pazienti demo usando dati inventati:**
                   - Inventa nomi, date, età e condizioni cliniche fittizie
                   - Esempio: "Mario Rossi, 45 anni, dolore lombare da 2 settimane..."
                   - **Non usare MAI dati di pazienti reali!**

                2. **Crea colloqui per esercitarti:**
                   - Dopo aver creato il paziente, puoi creare colloqui normalmente
                   - Inserisci testi di colloqui inventati per testare l'analisi AI
                   - Questo ti permetterà di familiarizzare con tutto il flusso di lavoro

                3. **Preparati per la Fase 2:**
                   - Usa questa fase per capire come funziona la piattaforma
                   - Testa tutte le funzionalità con dati demo
                   - Quando passerai alla Fase 2, saprai esattamente come procedere

                **Identità centralizzata:** il codice (P-XXXXXX) si crea nell'**App Anagrafica** → Nuovo paziente → Genera nuovo codice. Poi cerca qui il paziente con quel codice.

                **Vantaggi della Fase 1:**
                - Zero rischio GDPR (solo dati inventati)
                - Nessun consenso informato richiesto
                - Familiarizzazione completa con l'interfaccia
                - Preparazione alla procedura della Fase 2
                - Test di tutte le funzionalità in sicurezza
                """)
        else:
            st.info("⚠️ **IMPORTANTE - Progetto di Ricerca:** Assicurati di aver ottenuto il consenso informato del partecipante prima della registrazione, conforme al protocollo di ricerca.")
            st.warning("""
            **🔒 Tutela APS (Fase 2):** Per un **partecipante reale** sei responsabile del consenso informato.
            Puoi anche registrare **dati inventati** (esercitazione): in quel caso il consenso non è richiesto
            e il caso non conta come partecipante allo studio.
            """)
            if _pref_cod:
                _cod_allinea = str(_pref_cod).strip().upper()
                st.success(
                    f"**Allineamento scheda clinica:** stai completando dati iniziali o consenso Fase 2 per **`{_cod_allinea}`**. "
                    "Colloqui e dati già salvati in Clinica **restano su questo codice**: non creare un **secondo** P- per la stessa persona."
                )
                st.info(
                    "Se in **App Anagrafica** la scheda con **questo stesso codice** non esiste ancora, va creata lì (coordinamento con segreteria / protocollo) **senza** generare un P- sostitutivo. "
                    "Se la scheda esiste già, aggiorna solo ciò che manca (consensi, contatti, ecc.) e torna qui con lo **stesso** codice nel modulo sotto."
                )
            st.markdown("""
            **📋 Identità centralizzata (Privacy by Design)** — due casi:

            1. **Partecipante già presente in Clinica** (hai un **P-XXXXXX** già usato, es. arrivi dalla dashboard o dall’etichetta): **non** serve «Genera nuovo codice» per lui. Completa qui sotto parametri clinici e consenso informato sul **codice esistente**. In Anagrafica verifica o crea la scheda **con quel P-** (mai un secondo codice per la stessa persona).

            2. **Partecipante mai registrato** (nessun P-): in **App Anagrafica** → **Nuovo paziente** → **Genera nuovo codice**, salva, poi incolla qui il nuovo **P-**.
            """)
        
        st.info(
            "Questa pagina **non è nel menu laterale**: si apre **automaticamente dalla dashboard** se mancano i dati clinici iniziali "
            "(o il consenso in Fase 2). Puoi arrivarci anche da **I Miei Pazienti** con *Registra nuovo paziente* se serve."
        )

        from urllib.parse import quote as _quote_anag_url

        _base_anag_url = (anagrafica_app_base_url() or "").strip().rstrip("/")
        _cod_in_modulo = (st.session_state.get("nuovo_paz_codice_input") or "").strip().upper()
        _anag_con_codice = bool(
            _cod_in_modulo.startswith("P-") and len(_cod_in_modulo) >= 4
        )
        if _anag_con_codice:
            url_anagrafica = f"{_base_anag_url}?codice={_quote_anag_url(_cod_in_modulo)}"
        else:
            url_anagrafica = _base_anag_url
        url_anagrafica = append_session_query_param(
            url_anagrafica, st.session_state.get("session_token")
        )
        st.markdown("---")
        st.subheader("🆔 App Anagrafica — identità (stesso codice o nuovo)")
        if _anag_con_codice:
            st.success(
                f"**Codice già in Clinica:** `{_cod_in_modulo}`. "
                "Usa il **pulsante rosso** qui sotto: si apre l’App Anagrafica sulla pagina **«Nuovo paziente»** "
                "con **questo stesso P-** già nel campo codice. Compila nome, cognome, contatti e premi **Salva** in Anagrafica. "
                "Poi torna qui e completa il modulo clinico sotto (stesso codice)."
            )
        if user_fase == "Fase 2":
            if _anag_con_codice:
                st.info(
                    "Se la scheda anagrafica esiste già, si aprirà il **dettaglio**; se manca, resterai su **Nuovo paziente** con il codice precompilato. "
                    "Non generare un altro P- per la stessa persona."
                )
            else:
                st.info("""
                - **Codice già noto (P-…):** inseriscilo nel campo sotto, poi usa il pulsante rosso: l’Anagrafica si apre **già con quel codice**.
                - **Serve un codice nuovo:** Anagrafica → **Nuovo paziente** → **Genera nuovo codice** → salva → torna qui e inserisci il P- nel modulo sotto (oppure **Cerca Paziente** in Clinica).
                """)
        else:
            if _anag_con_codice:
                st.info(
                    "Non serve **Genera nuovo codice** per questo partecipante: il P- è già quello di Clinica. "
                    "Solo il pulsante rosso → salva in Anagrafica → torna qui."
                )
            else:
                st.info("""
                1. Clicca il pulsante rosso per aprire l'**App Anagrafica**.  
                2. Vai in **Nuovo paziente** → **Genera nuovo codice** → compila nome, cognome, contatti e salva.  
                3. Torna qui in **App Clinica** → **Cerca Paziente** e inserisci il codice (o scansiona il QR stampato dall'Anagrafica).
                """)
        # Link stilizzato rosso (#c41e3a), testo bianco (classe per override CSS Streamlit)
        url_escaped = html.escape(url_anagrafica, quote=True)
        if _anag_con_codice:
            _btn_anag = f"📋 Apri Anagrafica — scheda per {_cod_in_modulo}"
        else:
            _btn_anag = (
                "📋 Apri App Anagrafica"
                if user_fase == "Fase 2"
                else "📋 Apri App Anagrafica (Nuovo paziente)"
            )
        st.markdown(
            f'<a href="{url_escaped}" target="_self" rel="noopener noreferrer" class="fase1-apri-anagrafica-link" '
            'style="display:inline-block;padding:0.5rem 1.25rem;background-color:#c41e3a;color:#ffffff;'
            'border:1px solid #c41e3a;border-radius:0.5rem;text-decoration:none;font-weight:500;'
            'margin-top:0.5rem;margin-bottom:0.5rem;box-shadow:0 1px 3px rgba(0,0,0,0.2);" '
            'onmouseover="this.style.backgroundColor=\'#a01830\';this.style.borderColor=\'#a01830\';" '
            'onmouseout="this.style.backgroundColor=\'#c41e3a\';this.style.borderColor=\'#c41e3a\';" '
            f'>{html.escape(_btn_anag)}</a>',
            unsafe_allow_html=True,
        )
        st.caption("L'identità e il QR identificativo si gestiscono solo in Anagrafica; la Clinica lavora solo con il codice (nessun nome/cognome).")

        st.markdown("---")
        st.subheader("🩺 Dati clinici (solo codice anonimo)")
        if user_fase == "Fase 2":
            st.markdown(
                "Inserisci il **codice P-** (quello già in uso se stai allineando la scheda, oppure quello appena creato in Anagrafica) e i **parametri antropometrici** "
                "(età, sesso, peso, altezza). **Nessun nome o dato identificativo** in questo modulo: restano in Anagrafica. "
                "L’anamnesi in SOAP → S arriva dal colloquio / analisi."
            )
        else:
            st.markdown(
                "Dopo aver creato l'identità in **App Anagrafica**, inserisci qui il **codice P-** e i **parametri antropometrici** "
                "(età, sesso, peso, altezza). **Nessun nome o dato identificativo**: restano solo in Anagrafica. "
                "L’anamnesi in SOAP → S arriva dal colloquio / analisi."
            )

        tipo_supervisore = st.session_state.user.get("tipo_supervisore")
        with st.form("form_dati_clinici_nuovo_paziente", clear_on_submit=False):
            st.text_input(
                "Codice paziente *",
                placeholder="P-XXXXXX",
                help="Stesso codice generato e salvato in App Anagrafica.",
                key="nuovo_paz_codice_input",
            )
            data_visita = st.date_input(
                "Data visita / primo contatto clinico *",
                value=date.today(),
            )
            c1, c2 = st.columns(2)
            with c1:
                eta_in = st.number_input(
                    "Età (anni)",
                    min_value=0,
                    max_value=150,
                    value=0,
                    step=1,
                    help="Lascia 0 per usare automaticamente la data di nascita salvata in Anagrafica.",
                )
            with c2:
                sesso_in = st.selectbox(
                    "Sesso",
                    options=["", "M", "F"],
                    format_func=lambda x: "—" if x == "" else x,
                )
            c3, c4 = st.columns(2)
            with c3:
                peso_in = st.number_input(
                    "Peso (kg)",
                    min_value=0.0,
                    max_value=500.0,
                    value=0.0,
                    step=0.1,
                    help="Lascia 0 se non noto.",
                )
            with c4:
                altezza_in = st.number_input(
                    "Altezza (cm)",
                    min_value=0.0,
                    max_value=300.0,
                    value=0.0,
                    step=0.5,
                    help="Lascia 0 se non nota.",
                )

            # Note cliniche nascoste: oltre antropometrici non si acquisiscono dal profilo.
            note_in = None

            consenso_checkbox = False
            dati_sintetici_save = True
            if user_fase == "Fase 2":
                _tipo_idx = 0
                _cod_hint = (
                    st.session_state.get("nuovo_paz_codice_input")
                    or st.session_state.get("nuovo_paziente_prefill_codice")
                    or ""
                ).strip().upper()
                if _cod_hint.startswith("P-"):
                    try:
                        _pz0 = self.paziente_model.get_paziente_by_id(_cod_hint)
                        if _pz0 and _pz0.get("dati_sintetici") in (1, "1", True):
                            _tipo_idx = 1
                    except Exception:
                        pass
                if solo_esercitazione_f2:
                    st.info(
                        "Con la documentazione Fase 2 incompleta (o Fase 2 globale OFF) "
                        "puoi salvare solo **dati inventati**."
                    )
                    dati_sintetici_save = True
                    st.caption(
                        "Caso di esercitazione: verrà marcato come dati sintetici e non entrerà "
                        "nelle statistiche dei partecipanti reali."
                    )
                else:
                    tipo_dato = st.radio(
                        "Tipo di scheda",
                        [
                            "Partecipante reale (studio — richiede consenso)",
                            "Dati inventati (esercitazione — senza consenso)",
                        ],
                        index=_tipo_idx,
                        key="nuovo_paz_tipo_dato_f2",
                        help="Se hai già scelto in Anagrafica, qui puoi confermare o correggere prima del salvataggio clinico.",
                    )
                    is_reale = tipo_dato.startswith("Partecipante reale")
                    dati_sintetici_save = not is_reale
                    if is_reale:
                        consenso_checkbox = st.checkbox(
                            "Confermo di aver ottenuto il consenso informato del partecipante, conforme al protocollo di ricerca.",
                            value=False,
                        )
                    else:
                        st.caption(
                            "Caso di esercitazione: verrà marcato come dati sintetici e non entrerà "
                            "nelle statistiche dei partecipanti reali."
                        )
            else:
                dati_sintetici_save = True

            submitted = st.form_submit_button("💾 Salva dati clinici", type="primary")

            if submitted:
                codice_clean = (st.session_state.get("nuovo_paz_codice_input") or "").strip().upper()
                if not codice_clean:
                    st.error("Inserisci il codice paziente (P-…).")
                else:
                    eta_val = None if eta_in == 0 else int(eta_in)
                    # Se età non inserita: prova da data di nascita Anagrafica
                    if eta_val is None:
                        try:
                            from core.config import Config
                            from services.anagrafica_bridge import AnagraficaBridge

                            eta_val = AnagraficaBridge(
                                db_clinica_path=Config.DB_PATH,
                                db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
                                api_url=None,
                            ).sync_eta_clinica_da_data_nascita(codice_clean)
                        except Exception:
                            eta_val = None
                    peso_val = None if peso_in == 0.0 else float(peso_in)
                    altezza_val = None if altezza_in == 0.0 else float(altezza_in)
                    note_val = None
                    if user_fase == "Fase 2" and not dati_sintetici_save:
                        consenso_save = bool(consenso_checkbox)
                    else:
                        consenso_save = False

                    if (
                        eta_val is None
                        and not (sesso_in or "").strip()
                        and peso_val is None
                        and altezza_val is None
                    ):
                        st.error(
                            "Compila almeno un dato antropometrico (età, sesso, peso o altezza) "
                            "prima di salvare: altrimenti la scheda resta incompleta. "
                            "Se in Anagrafica c’è la data di nascita, l’età viene compilata automaticamente."
                        )
                    else:
                        ok, msg = self.paziente_model.aggiorna_dati_clinici_per_codice(
                            codice_clean,
                            data_visita,
                            eta=eta_val,
                            sesso=sesso_in or None,
                            peso=peso_val,
                            altezza=altezza_val,
                            note=note_val,
                            user_id=user_id,
                            user_role=user_role,
                            tipo_supervisore=tipo_supervisore,
                            user_fase_progetto=user_fase,
                            consenso_informato=consenso_save,
                            dati_sintetici=dati_sintetici_save,
                        )
                        if ok:
                            # Evita st.rerun() dentro st.form (UI può restare ferma).
                            st.session_state["_post_save_redirect_dashboard"] = True
                            st.session_state["_post_save_redirect_paziente_id"] = msg
                            st.session_state["_bypass_intake_gate_once"] = msg
                            st.session_state.scheda_clinica_salvata_msg = (
                                f"Dati clinici salvati per **{msg}**. Dashboard aggiornata."
                            )
                        else:
                            st.error(msg)

        # Redirect post-submit (fuori dal form) verso la dashboard del paziente.
        if st.session_state.get("_post_save_redirect_dashboard"):
            pid = st.session_state.pop("_post_save_redirect_paziente_id", None)
            st.session_state.pop("_post_save_redirect_dashboard", None)
            if pid:
                st.session_state.paziente_corrente = pid
                st.session_state.pagina_corrente = PAGINA_DASHBOARD_PAZIENTE
                st.rerun()
                st.stop()

class PaginaRicercaPaziente:
    """Pagina per la ricerca di partecipanti alla ricerca esistenti - VERSIONE COMPLETA"""
    
    def __init__(self, paziente_model):
        self.paziente_model = paziente_model
    
    def mostra(self):
        # Titolo/guida: chrome in mostra_barra_nav_mobile_area_principale
        
        # 🔒 BLOCCO FASE 1: Verifica documenti necessari (solo per utenti non admin)
        user = st.session_state.get('user')
        if user and user.get('ruolo') != 'admin':
            user_id = user.get('user_id')
            if user_id:
                from core.auth import AuthManager
                auth_manager = AuthManager(self.paziente_model.db)
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                
                if not documenti_ok:
                    # Determina il nome corretto della pagina in base al ruolo
                    user_role_local = user.get('ruolo')
                    nome_pagina = "👤 Il Mio Profilo" if user_role_local in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**")
                    st.warning(f"""
                    ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                    
                    {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                    
                    **Cosa fare:**
                    1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                    2. Compila e firma i documenti mancanti
                    3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                    4. Attendi l'approvazione dell'amministratore
                    
                    Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                    """)
                    st.info(f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione.")
                    return

        # Riepilogo conteggi (cache 45s): stessi criteri di «I Miei Pazienti» (accessi + tipo_accesso)
        user_stats = st.session_state.get("user")
        if user_stats and user_stats.get("user_id"):
            _uid = user_stats["user_id"]
            # Come «I Miei Pazienti»: ruolo in minuscolo (coerenza con _get_pazienti_accessibili_ids)
            _role = ((user_stats.get("ruolo") or "").strip().lower() or None)
            _tipo_sup = user_stats.get("tipo_supervisore")
            if _tipo_sup is not None:
                _tipo_sup = str(_tipo_sup).strip() or None
            # Invalida cache Streamlit da versioni precedenti (solo chiave per user_id)
            st.session_state.pop(f"cache_stat_cerca_paziente_{_uid}", None)
            st.session_state.pop(f"cache_stat_cerca_paziente_{_uid}_time", None)
            _ck = f"cache_stat_cerca_paziente_{_uid}_{_role or ''}_{_tipo_sup or ''}"
            _ct = f"{_ck}_time"
            if _ck not in st.session_state or time.time() - st.session_state.get(_ct, 0) > 45:
                _stats = self.paziente_model.get_statistiche_ricerca_paziente(
                    _uid, user_role=_role or None, tipo_supervisore=_tipo_sup
                )
                st.session_state[_ck] = _stats
                st.session_state[_ct] = time.time()
            else:
                _stats = st.session_state[_ck]
            m1, m2, m3, m4, m5 = st.columns(5)
            with m1:
                st.metric(
                    "Totale sistema",
                    _stats.get("totale_db", 0),
                    help="Partecipanti non eliminati nel database (tutti gli utenti)",
                )
            with m2:
                st.metric(
                    "Miei pazienti",
                    _stats.get("miei_accessibili", 0),
                    help="Partecipanti a cui hai accesso (come nella lista «I Miei Pazienti»)",
                )
            with m3:
                st.metric(
                    "Come referente",
                    _stats.get("come_referente", 0),
                    help="Come colonna «Come Referente» in I Miei Pazienti (esclusi solo-sandbox Fase 1)",
                )
            with m4:
                st.metric(
                    "Come autorizzato",
                    _stats.get("come_autorizzato", 0),
                    help="Come colonna «Come Autorizzato» in I Miei Pazienti",
                )
            with m5:
                st.metric(
                    "Sandbox (Fase 1)",
                    _stats.get("sandbox", 0),
                    help="Tra i tuoi accessi: dati sintetici Fase 1 (stesso tipo_accesso «sandbox»)",
                )
            st.markdown("---")
        
        # Reset automatico quando si entra nella pagina
        if "risultati_ricerca" not in st.session_state:
            self._reset_ricerca()
        
        # Redirect a dashboard gestito in app.py (nessun render intermedio)
        
        # 1.5. SEZIONE SCAN QR CODE
        with st.expander("📱 Scan QR Code", expanded=False):

            # Funzione helper per decodificare QR code da immagine
            def decodifica_qr_da_immagine(immagine):
                """Decodifica QR code da un'immagine usando OpenCV (supporto nativo)"""
                try:
                    import cv2
                    import numpy as np
                    from PIL import Image
                    import io
                    
                    # Gestisci diversi tipi di input
                    if hasattr(immagine, 'read'):  # UploadedFile da Streamlit
                        immagine.seek(0)
                        img_pil = Image.open(io.BytesIO(immagine.read()))
                        img_array = np.array(img_pil)
                    elif isinstance(immagine, Image.Image):  # PIL Image
                        img_array = np.array(immagine)
                    elif isinstance(immagine, np.ndarray):  # NumPy array
                        img_array = immagine
                    else:
                        # Prova a convertire in array
                        img_array = np.array(immagine)
                    
                    # Assicurati che sia un array NumPy valido
                    if not isinstance(img_array, np.ndarray):
                        return None
                    
                    # Converti in formato BGR se necessario (OpenCV usa BGR)
                    if len(img_array.shape) == 3:
                        if img_array.shape[2] == 3:  # RGB
                            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                        elif img_array.shape[2] == 4:  # RGBA
                            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGBA2BGR)
                        else:
                            img_bgr = img_array
                    else:
                        # Immagine in scala di grigi
                        img_bgr = img_array
                    
                    # Assicurati che sia uint8
                    if img_bgr.dtype != np.uint8:
                        img_bgr = img_bgr.astype(np.uint8)
                    
                    # OpenCV QRCodeDetector (supporto nativo dalla v4.x)
                    qr_detector = cv2.QRCodeDetector()
                    
                    # Decodifica QR code (usa detectAndDecode per singolo QR)
                    retval, decoded_info, points, straight_qrcode = qr_detector.detectAndDecodeMulti(img_bgr)
                    
                    if retval and decoded_info:
                        # Prendi il primo QR code trovato
                        if isinstance(decoded_info, (list, tuple)) and len(decoded_info) > 0:
                            qr_data = decoded_info[0]
                        else:
                            qr_data = decoded_info
                        if qr_data and qr_data.strip():
                            return qr_data.strip()
                    
                    # Prova anche con detectAndDecode (singolo QR, più veloce)
                    retval, decoded_info, points, straight_qrcode = qr_detector.detectAndDecode(img_bgr)
                    if retval and decoded_info and decoded_info.strip():
                        return decoded_info.strip()
                    
                    return None
                except ImportError:
                    st.warning("⚠️ Funzione scansione non disponibile. Contatta l'amministratore.")
                    return None
                except Exception as e:
                    # Non mostrare errore per ogni frame, solo log
                    return None
            
            # Funzione helper per processare QR code trovato
            def processa_qr_trovato(qr_data):
                """Processa un QR code trovato e reindirizza se necessario"""
                if not qr_data:
                    return
                
                st.success(f"✅ QR Code scannerizzato: `{qr_data}`")
                
                # Identifica il paziente (con verifica accesso)
                user = st.session_state.get('user', {})
                user_id = user.get('user_id')
                user_role = user.get('ruolo')
                tipo_supervisore = user.get('tipo_supervisore')
                risultato = self.paziente_model.identifica_paziente_da_qr(qr_data, user_id=user_id, user_role=user_role, tipo_supervisore=tipo_supervisore)
                
                if risultato.get('trovato'):
                    paziente_id = risultato['paziente']['id']
                    st.success(f"✅ **Partecipante alla ricerca trovato:** `{paziente_id}`")
                    
                    if st.button("👀 Vai alla Dashboard", key="vai_dashboard_qr", type="primary"):
                        _naviga_dashboard_paziente(paziente_id, reset_callback=self._reset_ricerca)
                else:
                    st.error(f"❌ {risultato.get('errore', 'Partecipante alla ricerca non trovato')}")
            
            # Tab per diversi metodi di input
            tab_webcam, tab_upload, tab_manuale = st.tabs(["📷 Webcam", "📁 Carica Immagine", "⌨️ Input Manuale"])
            
            with tab_webcam:
                camera_image = st.camera_input(
                    "📷 Scansiona QR Code",
                    key="qr_scanner"
                )
                
                if camera_image:
                    # Mostra anteprima
                    st.image(camera_image, caption="📷 Immagine acquisita - Scansione in corso...", width=300)
                    
                    # Tenta decodifica automatica
                    with st.spinner("🔍 Scansione QR code..."):
                        qr_data = decodifica_qr_da_immagine(camera_image)
                    
                    if qr_data:
                        st.success(f"✅ QR Code rilevato: `{qr_data}`")
                        processa_qr_trovato(qr_data)
                    else:
                        st.warning("⚠️ Nessun QR code rilevato.")
            
            with tab_upload:
                uploaded_file = st.file_uploader(
                    "Carica immagine QR Code",
                    type=['png', 'jpg', 'jpeg'],
                    key="upload_qr_image"
                )
                
                if uploaded_file:
                    from PIL import Image
                    immagine = Image.open(uploaded_file)
                    st.image(immagine, caption="Immagine caricata", width=300)
                    
                    if st.button("🔍 Decodifica QR Code", key="decodifica_upload", type="primary"):
                        qr_data = decodifica_qr_da_immagine(immagine)
                        if qr_data:
                            processa_qr_trovato(qr_data)
                        else:
                            st.warning("⚠️ Nessun QR code rilevato nell'immagine. Assicurati che l'immagine contenga un QR code valido.")
            
            with tab_manuale:
                col_manual1, col_manual2 = st.columns([3, 1])
                
                with col_manual1:
                    codice_manuale = st.text_input(
                        "Codice Partecipante (dal QR Code)",
                        placeholder="es: P-AE71AC",
                        key="codice_manuale_qr"
                    )
                
                with col_manual2:
                    if st.button("🔍 Cerca", key="cerca_codice_manuale", type="primary", width='stretch'):
                        if codice_manuale:
                            user = st.session_state.get('user', {})
                            user_id = user.get('user_id')
                            user_role = user.get('ruolo')
                            tipo_supervisore = user.get('tipo_supervisore')
                            risultato = self.paziente_model.identifica_paziente_da_qr(codice_manuale.strip(), user_id=user_id, user_role=user_role, tipo_supervisore=tipo_supervisore)
                            
                            if risultato.get('trovato'):
                                paziente_id = risultato['paziente']['id']
                                st.success(f"✅ **Partecipante alla ricerca trovato:** `{paziente_id}`")
                                _naviga_dashboard_paziente(paziente_id, reset_callback=self._reset_ricerca)
                            else:
                                st.error(f"❌ {risultato.get('errore', 'Partecipante alla ricerca non trovato')}")
                        else:
                            st.error("❌ Inserisci un codice paziente")
        
        st.markdown("---")
        
        # 2. RICERCA AGGIORNATA con widget normali (non form) per permettere aggiornamento immediato
        col1, col2 = st.columns([2, 1])
        
        with col1:
            criterio_ricerca = st.selectbox(
                "Cerca per:", 
                ["codice", "data_registrazione", "data_incontri", "eta", "sesso", "stato"],
                format_func=lambda x: {
                    "codice": "Codice Paziente",
                    "data_registrazione": "Data Prima Registrazione", 
                    "data_incontri": "Data Incontri/Visite",
                    "eta": "Età",
                    "sesso": "Sesso", 
                    "stato": "Stato Trattamento"
                }[x],
                key="criterio_ricerca_select"
            )
        
        with col2:
            termine_ricerca = ""
            
            # Usa una key che include direttamente il criterio - quando cambia il criterio, la key cambia
            # e Streamlit crea automaticamente un nuovo widget
            widget_key = f"termine_ricerca_{criterio_ricerca}"
            
            if criterio_ricerca == "sesso":
                # Mostra selectbox con opzioni F, M, @
                termine_ricerca = st.selectbox(
                    "Sesso",
                    ["", "M", "F", "@"],
                    index=0,
                    key=widget_key,
                    help="Seleziona il sesso del paziente"
                )
            elif criterio_ricerca in ["data_registrazione", "data_incontri"]:
                st.info("Formati: YYYY, YYYY-MM, YYYY-MM-DD")
                termine_ricerca = st.text_input(
                    "Data", 
                    placeholder="es: 2024, 2024-03, 2024-03-15",
                    key=widget_key
                )
            else:
                termine_ricerca = st.text_input(
                    "Termine di ricerca", 
                    placeholder="Inserisci il termine...",
                    key=widget_key
                )
        
        col_btn1, col_btn2 = st.columns([1, 1])
        with col_btn1:
            cerca_button = st.button("🔍 Cerca", type="primary", width='stretch', key="btn_cerca_paziente")
        with col_btn2:
            reset_button = st.button("🔄 Reset Ricerca", type="secondary", width='stretch', key="btn_reset_ricerca")
        
        if reset_button:
            self._reset_ricerca()
            st.rerun()
        
        if cerca_button:
            if not termine_ricerca:
                st.error("❌ Inserisci un termine di ricerca")
            else:
                with st.spinner("Ricerca in corso..."):
                    # Ottieni informazioni utente per filtrare i risultati
                    user = st.session_state.get('user', {})
                    user_id = user.get('user_id')
                    user_role = user.get('ruolo')
                    tipo_supervisore = user.get("tipo_supervisore")
                    if tipo_supervisore is not None:
                        tipo_supervisore = str(tipo_supervisore).strip() or None

                    risultati = self.paziente_model.cerca_pazienti(
                        criterio_ricerca,
                        termine_ricerca,
                        user_id=user_id,
                        user_role=user_role,
                        tipo_supervisore=tipo_supervisore,
                    )
                    st.session_state.risultati_ricerca = risultati
                    st.session_state.criterio_ricerca = criterio_ricerca
                    st.session_state.termine_ricerca = termine_ricerca
                    st.rerun()
        
        # 3. MOSTRA RISULTATI CON INFO AGGIUNTIVE
        if "risultati_ricerca" in st.session_state:
            risultati = st.session_state.risultati_ricerca
            
            if risultati:
                st.success(f"✅ Trovati {len(risultati)} pazienti")
                
                # Info sul tipo di ricerca
                criterio = st.session_state.get('criterio_ricerca')
                termine = st.session_state.get('termine_ricerca')
                tipo_ricerca = {
                    'data_registrazione': '📅 Pazienti registrati in questa data',
                    'data_incontri': '🎙️ Pazienti con colloqui in questa data'
                }.get(criterio, f'Criterio: {criterio}')
                
                st.info(f"**{tipo_ricerca}**: '{termine}'")
                
                for i, paziente in enumerate(risultati):
                    col1, col2, col3 = st.columns([2, 2, 1])
                    
                    with col1:
                        st.write(f"**Codice:** `{paziente['id']}`")
                        st.caption(f"📅 Data registrazione: {paziente['data_registrazione'] or 'N/D'}")
                        if paziente['data_visita']:
                            st.caption(f"🩺 Data ultima visita: {paziente['data_visita']}")
                    
                    with col2:
                        st.write(f"**Sesso:** {paziente['sesso'] or 'N/D'}")
                        if paziente['eta']:
                            st.caption(f"🎂 Età: {paziente['eta']}")
                        st.caption(f"📊 Stato: {paziente.get('stato_trattamento', 'attivo')}")
                        # Mostra colloqui analizzati invece di incontri
                        # Calcola dinamicamente se non presente nel dizionario
                        if 'colloqui_analizzati' in paziente:
                            colloqui_analizzati = paziente.get('colloqui_analizzati', 0) or 0
                        else:
                            # Fallback: calcola dinamicamente
                            try:
                                from models.colloqui import ColloquioModel
                                from core.database import DatabaseManager
                                from core.config import Config
                                db = DatabaseManager(Config.DB_PATH)
                                cm = ColloquioModel(db)
                                colloqui_analizzati = len(cm.get_colloqui_analizzati(paziente['id']))
                            except Exception:
                                colloqui_analizzati = 0
                        st.caption(f"📊 Colloqui Analizzati: {colloqui_analizzati}")
                    
                    with col3:
                        if st.button("👀 Seleziona", key=f"sel_{i}", width='stretch', type="primary"):
                            st.session_state.paziente_selezionato = paziente['id']
                            _naviga_dashboard_paziente(
                                paziente['id'],
                                preloaded_paziente=paziente,
                                reset_callback=self._reset_ricerca,
                            )
                            return
                    
                    st.markdown("---")
                
                # Pulsante per reset risultati
                if st.button("🗑️ Cancella Risultati Ricerca", type="secondary"):
                    self._reset_ricerca()
                    st.rerun()
                    
            else:
                st.info("🔍 Nessun paziente trovato")
    
    def _reset_ricerca(self):
        """Resetta completamente lo stato della ricerca"""
        keys_to_reset = [
            'risultati_ricerca',
            'criterio_ricerca', 
            'termine_ricerca',
            'paziente_selezionato'
        ]
        
        for key in keys_to_reset:
            if key in st.session_state:
                del st.session_state[key]


class PaginaMieiPazienti:
    """Cockpit di Triage: lista privacy-first (solo ID), KPI evolutivo (PHS, Δ%, SCC, HRV, sparkline), vista card/tabella."""
    
    def __init__(self, paziente_model, analisi_model=None, hrv_model=None):
        self.paziente_model = paziente_model
        self.hrv_model = hrv_model
        self.analisi_model = analisi_model
    
    def _get_kpi_paziente(self, paziente_id):
        """Ritorna dict con phs_attuale, delta_phs_pct (vs ultimo controllo), scc, hrv_rmssd, phs_ultimi_5 (per sparkline)."""
        out = {'phs_attuale': None, 'delta_phs_pct': None, 'scc': None, 'hrv_rmssd': None, 'phs_ultimi_5': [], 'priorita': 5}
        if not self.analisi_model or not paziente_id:
            return out
        try:
            analisi_list = self.analisi_model.get_analisi_paziente(paziente_id)
            if not analisi_list or not isinstance(analisi_list, list):
                return out
            # Ultime 5 per sparkline (ordine cronologico: vecchio → nuovo)
            rev = list(reversed(analisi_list[:5]))
            for a in rev:
                soap = a.get('analisi_soap') or a.get('soap_analysis')
                phs = _estrai_phs_da_soap(soap) if soap else None
                if phs is not None:
                    out['phs_ultimi_5'].append(float(phs))
            # PHS attuale (ultima analisi)
            prima = analisi_list[0]
            soap = prima.get('analisi_soap') or prima.get('soap_analysis')
            out['phs_attuale'] = _estrai_phs_da_soap(soap) if soap else None
            out['priorita'] = _estrai_priorita_da_soap(soap) if soap else 5
            # SCC
            scc = prima.get('score_complessita')
            if scc is not None:
                try:
                    out['scc'] = float(scc)
                except (TypeError, ValueError):
                    pass
            # Δ PHS % vs precedente (ultimo controllo)
            if len(analisi_list) >= 2:
                prev_soap = analisi_list[1].get('analisi_soap') or analisi_list[1].get('soap_analysis')
                phs_prev = _estrai_phs_da_soap(prev_soap) if prev_soap else None
                if out['phs_attuale'] is not None and phs_prev is not None and float(phs_prev) != 0:
                    out['delta_phs_pct'] = round(((float(out['phs_attuale']) - float(phs_prev)) / float(phs_prev)) * 100, 1)
        except Exception:
            pass
        
        # Recupera HRV (RMSSD) se disponibile
        if self.hrv_model and paziente_id:
            try:
                dati_hrv = self.hrv_model.get_hrv_paziente(paziente_id, limit=1)
                if dati_hrv and len(dati_hrv) > 0:
                    ultima_hrv = dati_hrv[0]
                    rmssd = ultima_hrv.get('rmssd')
                    if rmssd is not None:
                        try:
                            out['hrv_rmssd'] = float(rmssd)
                        except (TypeError, ValueError):
                            pass
            except Exception:
                pass
        
        return out
    
    def mostra(self):
        # Titolo/guida: chrome in mostra_barra_nav_mobile_area_principale
        
        # Pulisci eventuali residui dell'app anagrafica che potrebbero interferire
        _clear_session_keys('dettaglio_codice_paziente', 'anagrafica_search_term')
        
        # 🔒 BLOCCO FASE 1: Verifica documenti necessari (solo per utenti non admin) - con cache 60s
        user = st.session_state.get('user')
        if user and user.get('ruolo') != 'admin':
            user_id = user.get('user_id')
            if user_id:
                cache_key_doc = f'documenti_fase1_miei_{user_id}'
                if cache_key_doc not in st.session_state or time.time() - st.session_state.get(f'{cache_key_doc}_time', 0) > 60:
                    from core.auth import AuthManager
                    auth_manager = AuthManager(self.paziente_model.db)
                    documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                    st.session_state[cache_key_doc] = (documenti_ok, documenti_mancanti)
                    st.session_state[f'{cache_key_doc}_time'] = time.time()
                else:
                    documenti_ok, documenti_mancanti = st.session_state[cache_key_doc]
                if not documenti_ok:
                    # Determina il nome corretto della pagina in base al ruolo
                    user_role_local = user.get('ruolo')
                    nome_pagina = "👤 Il Mio Profilo" if user_role_local in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**")
                    st.warning(f"""
                    ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                    
                    {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                    
                    **Cosa fare:**
                    1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                    2. Compila e firma i documenti mancanti
                    3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                    4. Attendi l'approvazione dell'amministratore
                    
                    Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                    """)
                    st.info(f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
        
        user = st.session_state.get('user')
        if not user:
            st.error("❌ **ERRORE:** Non sei autenticato. Effettua il login.")
            return
        
        user_id = user.get('user_id')
        user_role = user.get('ruolo', '').lower() if user.get('ruolo') else None
        tipo_supervisore = user.get('tipo_supervisore')
        if not user_id:
            st.error("❌ **ERRORE:** Informazioni utente incomplete.")
            return
        
        # Cache lista pazienti 45s per transizioni veloci
        cache_key_lista = f'cache_pazienti_miei_{user_id}'
        cache_time_key = f'{cache_key_lista}_time'
        if cache_key_lista not in st.session_state or time.time() - st.session_state.get(cache_time_key, 0) > 45:
            with st.spinner("Caricamento partecipanti alla ricerca..."):
                pazienti = self.paziente_model.get_pazienti_operatore(user_id, user_role, tipo_supervisore)
            st.session_state[cache_key_lista] = pazienti
            st.session_state[cache_time_key] = time.time()
        else:
            pazienti = st.session_state[cache_key_lista]
        
        # Cerca rapida per codice (la pagina «Cerca» resta per QR / filtri avanzati)
        from ui.page_state import naviga_dashboard_paziente as _nav_dash_miei

        if not pazienti:
            # Invalida cache quando lista vuota (nuovo utente o nessun paziente)
            if cache_key_lista in st.session_state:
                _clear_session_keys(cache_key_lista, cache_time_key)
            st.info("📭 **Nessun paziente trovato**")
            st.markdown("""
            Non hai ancora pazienti assegnati come terapista referente o autorizzato.
            
            Puoi:
            - **Registrare un nuovo paziente** (sarai automaticamente il terapista referente)
            - **Cercare un paziente esistente** e richiedere l'accesso al terapista referente
            """)
            
            col1, col2 = st.columns(2)
            with col1:
                if st.button("👤 Registra Nuovo Paziente", type="primary", width='stretch'):
                    _vai_a_pagina(PAGINA_NUOVO_PAZIENTE)
            with col2:
                if st.button("🔍 Cerca Paziente", type="secondary", width='stretch'):
                    _vai_a_pagina(PAGINA_CERCA_PAZIENTE)
            return
        
        # Statistiche sull'attività dell'account (rapporto sul totale DB).
        _ck_stat = f"cache_stat_attivita_utente_v2_{user_id}"
        _ct_stat = f"{_ck_stat}_time"
        if _ck_stat not in st.session_state or time.time() - st.session_state.get(_ct_stat, 0) > 45:
            _stats_miei = self.paziente_model.get_statistiche_attivita_utente(user_id)
            st.session_state[_ck_stat] = _stats_miei
            st.session_state[_ct_stat] = time.time()
        else:
            _stats_miei = st.session_state[_ck_stat]

        _tot_db = int(_stats_miei.get("totale_db", 0) or 0)

        def _stat_card(ico, label, value_html, accent, bg, hint=""):
            hint_html = (
                f"<div style='font-size:0.68rem;color:rgba(186,198,214,0.9);"
                f"margin-top:0.22rem;line-height:1.25;'>{html.escape(hint)}</div>"
                if hint
                else ""
            )
            return (
                f"<div style='background:{bg};border:1px solid {accent}55;"
                f"border-top:3px solid {accent};border-radius:12px;"
                f"padding:0.65rem 0.75rem;min-height:4.4rem;box-sizing:border-box;'>"
                f"<div style='display:flex;align-items:center;gap:0.35rem;"
                f"font-size:0.72rem;font-weight:650;letter-spacing:0.02em;"
                f"color:{accent};margin-bottom:0.2rem;'>"
                f"<span style='font-size:0.95rem;line-height:1;'>{ico}</span>"
                f"<span>{html.escape(label)}</span></div>"
                f"<div style='font-size:1.45rem;font-weight:750;line-height:1.1;"
                f"color:#f8fafc;'>{value_html}</div>"
                f"{hint_html}</div>"
            )

        def _value_ratio(n):
            n = int(n or 0)
            return (
                f"{n}<span style='font-size:0.85rem;font-weight:600;"
                f"color:rgba(186,198,214,0.95);'>/{_tot_db}</span>"
            )

        s1, s2, s3 = st.columns(3, gap="small")
        with s1:
            st.markdown(
                _stat_card(
                    "👑",
                    "Referente",
                    _value_ratio(_stats_miei.get("come_referente", 0)),
                    "#a78bfa",
                    "rgba(167,139,250,0.14)",
                    "totale · anche se inseriti da segreteria",
                ),
                unsafe_allow_html=True,
            )
        with s2:
            st.markdown(
                _stat_card(
                    "✅",
                    "Autorizzato",
                    _value_ratio(_stats_miei.get("accesso_ricevuto", 0)),
                    "#fbbf24",
                    "rgba(251,191,36,0.14)",
                    "accesso da altri referenti",
                ),
                unsafe_allow_html=True,
            )
        with s3:
            st.markdown(
                _stat_card(
                    "🔗",
                    "Condivisi",
                    _value_ratio(_stats_miei.get("autorizzati_da_lui", 0)),
                    "#34d399",
                    "rgba(52,211,153,0.14)",
                    "tuoi pazienti condivisi",
                ),
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:0.7rem'></div>", unsafe_allow_html=True)

        # Ricerca + filtri (una sola sezione compatta)
        _r1, _r2, _r3 = st.columns([2.4, 0.75, 1.05], gap="small")
        with _r1:
            ricerca_id = st.text_input(
                "Cerca codice",
                value="",
                placeholder="P-XXXXXX — filtra o Apri",
                key="miei_cerca_codice",
                label_visibility="collapsed",
            ).strip().upper()
        with _r2:
            _mq_go = st.button("Apri", key="miei_cerca_go", type="primary", width="stretch")
        with _r3:
            if st.button("QR / avanzata", key="miei_cerca_adv", width="stretch", help="Webcam QR e filtri"):
                _vai_a_pagina(PAGINA_CERCA_PAZIENTE)

        if _mq_go:
            _cod = (str(ricerca_id or "").strip().upper().replace(" ", ""))
            if not _cod:
                st.warning("Inserisci un codice paziente (es. P-68436E).")
            else:
                if not _cod.startswith("P-"):
                    _cod = (
                        f"P-{_cod.lstrip('P-')}"
                        if _cod.upper().startswith("P")
                        else f"P-{_cod}"
                    )
                _paz = self.paziente_model.get_paziente_by_id(_cod)
                if not _paz:
                    st.error(f"Nessun paziente trovato per `{_cod}`.")
                elif not self.paziente_model.verifica_accesso_paziente(
                    _cod, user_id, user_role, tipo_supervisore
                ):
                    st.error("Non hai accesso a questo paziente.")
                else:
                    _nav_dash_miei(_cod, preloaded_paziente=_paz)

        col_f1, col_f2, col_f3 = st.columns(3, gap="small")
        with col_f1:
            filtro_tipo = st.selectbox(
                "Accesso",
                ["Tutti", "Come Referente", "Come Autorizzato"],
                key="filtro_tipo_pazienti",
            )
        with col_f2:
            filtro_stato = st.selectbox(
                "Stato",
                ["Tutti", "Attivi", "Non attivi"],
                key="filtro_stato_pazienti",
            )
        with col_f3:
            ordina_per = st.selectbox(
                "Ordina",
                [
                    "Ultimo incontro (default)",
                    "Codice paziente (A-Z)",
                    "Priorità AI (Urgente → Bassa)",
                    "Complessità SCC (alta → bassa)",
                    "Alert PHS (peggioramento %)",
                ],
                key="ordina_pazienti",
            )
        
        # Filtri allineati alle card (tipo_accesso mutuamente esclusivo)
        pazienti_filtrati = pazienti.copy()
        if filtro_tipo == "Come Referente":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get("tipo_accesso") == "referente"]
        elif filtro_tipo == "Come Autorizzato":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get("tipo_accesso") == "autorizzato"]
        if filtro_stato == "Attivi":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get("stato_trattamento") == "attivo"]
        elif filtro_stato == "Non attivi":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get("stato_trattamento") != "attivo"]
        
        if ricerca_id:
            pazienti_filtrati = [p for p in pazienti_filtrati if (p.get('id') or '').upper().find(ricerca_id) >= 0]
        
        # Ordina (KPI solo dopo la paginazione, salvo ordinamenti che li richiedono)
        need_kpi_sort = ordina_per in (
            "Priorità AI (Urgente → Bassa)",
            "Complessità SCC (alta → bassa)",
            "Alert PHS (peggioramento %)",
        )
        if need_kpi_sort:
            for p in pazienti_filtrati:
                p['_kpi'] = self._get_kpi_paziente(p.get('id')) if self.analisi_model else {}
        
        if ordina_per == "Ultimo incontro (default)":
            pazienti_filtrati.sort(key=lambda x: x.get('data_ultimo_incontro') or '', reverse=True)
        elif ordina_per == "Codice paziente (A-Z)":
            pazienti_filtrati.sort(key=lambda x: x.get('id', ''))
        elif ordina_per == "Priorità AI (Urgente → Bassa)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('priorita', 5))
        elif ordina_per == "Complessità SCC (alta → bassa)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('scc') or 0, reverse=True)
        elif ordina_per == "Alert PHS (peggioramento %)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('delta_phs_pct') or 0)
        
        n_tot = len(pazienti_filtrati)
        page_size = 12
        n_pages = max(1, (n_tot + page_size - 1) // page_size) if n_tot else 1
        page_key = "miei_pazienti_page"
        if page_key in st.session_state:
            try:
                if int(st.session_state[page_key]) > n_pages:
                    st.session_state[page_key] = n_pages
            except (TypeError, ValueError):
                st.session_state[page_key] = 1

        with st.expander(
            f"📋 Elenco pazienti · {n_tot} codici",
            expanded=False,
        ):
            st.caption("privacy-first · niente nomi")
            if n_tot > page_size:
                page = st.selectbox(
                    "Pagina",
                    options=list(range(1, n_pages + 1)),
                    format_func=lambda i: f"{i} / {n_pages}",
                    key=page_key,
                )
            else:
                page = 1

            start = (int(page) - 1) * page_size
            pazienti_page = pazienti_filtrati[start:start + page_size]

            # KPI solo per la pagina visibile (evita volume e lentezza)
            if not need_kpi_sort:
                for p in pazienti_page:
                    p['_kpi'] = self._get_kpi_paziente(p.get('id')) if self.analisi_model else {}

            if not pazienti_page:
                st.info("Nessun paziente corrisponde ai filtri o alla ricerca.")
                return

            # Vista compatta di default (tabella), card opzionale
            vista_modo = st.radio(
                "Vista",
                ["Compatta", "Dettagliata"],
                horizontal=True,
                key="vista_miei_pazienti_v2",
                label_visibility="collapsed",
            )
            vista_card = vista_modo == "Dettagliata"

            if not vista_card:
                h1, h2, h3, h4, h5, h6, h7, h8 = st.columns([1.2, 0.6, 0.5, 0.5, 0.5, 0.5, 1, 0.6])
                with h1:
                    st.markdown("**Codice**")
                with h2:
                    st.markdown("**PHS**")
                with h3:
                    st.markdown("**Δ%**")
                with h4:
                    st.markdown("**SCC**")
                with h5:
                    st.markdown("**Colloqui**")
                with h6:
                    st.markdown("**HRV**")
                with h7:
                    st.markdown("**Trend**")
                with h8:
                    st.markdown("**Apri**")

            for paziente in pazienti_page:
                pid = paziente.get('id', '')
                kpi = paziente.get('_kpi') or {}
                phs = kpi.get('phs_attuale')
                delta = kpi.get('delta_phs_pct')
                scc = kpi.get('scc')
                hrv_rmssd = kpi.get('hrv_rmssd')
                phs_5 = kpi.get('phs_ultimi_5') or []
                n_colloqui = paziente.get('colloqui_analizzati')
                if n_colloqui is None:
                    n_colloqui = 0
                try:
                    n_colloqui = int(n_colloqui)
                except (TypeError, ValueError):
                    n_colloqui = 0

                if phs is not None:
                    if phs >= 7:
                        phs_label = "🟢"
                    elif phs >= 4:
                        phs_label = "🟠"
                    else:
                        phs_label = "🔴"
                    phs_display = f"{phs_label} {phs}/10"
                else:
                    phs_display = "N/D"

                tipo_accesso = paziente.get('tipo_accesso', '')
                if tipo_accesso == 'referente':
                    tipo_badge, tipo_colore = "👑 Referente", "#2E86AB"
                elif tipo_accesso == 'autorizzato':
                    tipo_badge, tipo_colore = "✅ Autorizzato", "#f59e0b"
                else:
                    tipo_badge, tipo_colore = "—", "#6b7280"

                if vista_card:
                    with st.container():
                        c1, c2, c3, c4, c5, c6, c7, c8 = st.columns([1.2, 0.8, 0.8, 0.9, 0.6, 0.7, 1.2, 0.8])
                        with c1:
                            st.markdown(f"**`{pid}`**")
                            st.markdown(
                                f"""<span style="background:{tipo_colore};color:white;padding:2px 6px;border-radius:3px;font-size:0.7rem;">{tipo_badge}</span>""",
                                unsafe_allow_html=True,
                            )
                            if paziente.get('data_ultimo_incontro'):
                                st.caption(f"🩺 {paziente['data_ultimo_incontro'][:10]}")
                        with c2:
                            st.metric("PHS", phs_display, help="Salute percepita 0-10")
                        with c3:
                            delta_str = f"{delta:+.1f}%" if delta is not None else "N/D"
                            st.metric("Δ PHS %", delta_str, help="Vs ultimo controllo")
                        with c4:
                            scc_str = f"{scc:.0f}" if scc is not None else "N/D"
                            st.metric("SCC", scc_str, help="Complessità 0-100")
                        with c5:
                            st.metric("Colloqui", n_colloqui, help="Numero colloqui analizzati")
                        with c6:
                            hrv_str = f"{hrv_rmssd:.1f}" if hrv_rmssd is not None else "N/D"
                            st.metric("HRV", hrv_str, help="RMSSD (ms)")
                        with c7:
                            _render_phs_sparkline(phs_5, height=36, width=100)
                        with c8:
                            if st.button("👀 Apri", key=f"apri_{pid}", type="primary", width='stretch'):
                                _naviga_dashboard_paziente(pid, preloaded_paziente=paziente)
                else:
                    r1, r2, r3, r4, r5, r6, r7, r8 = st.columns([1.2, 0.6, 0.5, 0.5, 0.5, 0.5, 1, 0.6])
                    with r1:
                        st.markdown(f"`{pid}`")
                    with r2:
                        st.caption(phs_display)
                    with r3:
                        st.caption(f"{delta:+.1f}%" if delta is not None else "—")
                    with r4:
                        st.caption(f"{scc:.0f}" if scc is not None else "—")
                    with r5:
                        st.caption(str(n_colloqui))
                    with r6:
                        st.caption(f"{hrv_rmssd:.1f}" if hrv_rmssd is not None else "—")
                    with r7:
                        _render_phs_sparkline(phs_5, height=28, width=80)
                    with r8:
                        if st.button("Apri", key=f"apri_t_{pid}", type="primary", width='stretch'):
                            _naviga_dashboard_paziente(pid, preloaded_paziente=paziente)

class PaginaNuovoColloquioUnificato:
    """Pagina per il colloquio unificato - VERSIONE DEFINITIVA CON ANALYSIS SERVICE"""
    
    def __init__(self, colloquio_model, analysis_service, analisi_model=None):
        self.colloquio_model = colloquio_model
        self.analysis_service = analysis_service  # Questo è l'AnalysisService
        self.analisi_model = analisi_model
        self._colloquio_analysis_v2 = _build_colloquio_analysis_service_v2(
            colloquio_model=colloquio_model,
            analisi_model=analisi_model,
        )

    def _salva_analisi_colloquio(self, colloquio_id, paziente_id, risultati):
        """Salva analisi SOAP e metadati se il model analisi è disponibile."""
        self._colloquio_analysis_v2.salva_analisi_colloquio(
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            risultati=risultati,
        )

    def _marca_data_analisi_colloquio(self, colloquio_id):
        """Aggiorna la data di analisi sul colloquio."""
        self._colloquio_analysis_v2.marca_data_analisi_colloquio(colloquio_id)

    def _aggiorna_note_operatore(self, colloquio_id, note_aggiuntive):
        """Aggiorna note operatore se presenti."""
        self._colloquio_analysis_v2.aggiorna_note_operatore(
            colloquio_id=colloquio_id,
            note_aggiuntive=note_aggiuntive,
        )

    def _anonimizza_testo_colloquio(self, testo, paziente_id, data_riferimento, *, log_context="salvataggio"):
        """Anonimizza testo colloquio; ritorna (testo, numero sostituzioni privacy)."""
        return self._colloquio_analysis_v2.anonimizza_testo_colloquio(
            testo=testo,
            paziente_id=paziente_id,
            data_riferimento=data_riferimento,
            log_context=log_context,
        )

    def _compose_testo_per_analisi(self, testo_colloquio, note_aggiuntive):
        """Compone il testo da inviare all'analisi includendo eventuali note operatore."""
        return self._colloquio_analysis_v2.compose_testo_per_analisi(
            testo_colloquio,
            note_aggiuntive,
        )

    def _testo_colloquio_per_form(self, colloquio: dict) -> str:
        """Testo grezzo per modifica form (anonimizzato, non il referto pulito)."""
        from core.colloquio_archivio_testi import grezzo_per_pipeline_ai, testo_grezzo

        if not colloquio:
            return ""
        g = testo_grezzo(colloquio)
        return g or grezzo_per_pipeline_ai(colloquio)

    def _reimport_grezzo_e_svuota_bozza(self, cid, plain: str) -> tuple:
        """Salva grezzo da testo e azzera bozza Step 1 (stesso effetto post-reimport)."""
        ok, n_anon = self.colloquio_model.ripristina_grezzo_da_asr_testo(cid, plain)
        if not ok:
            return False, n_anon
        st.session_state.pop(f"step1_bozza_{cid}", None)
        st.session_state[f"step1_bozza_svuita_{cid}"] = True
        rev_key = f"step1_pulito_widget_rev_{cid}"
        st.session_state[rev_key] = int(st.session_state.get(rev_key, 0)) + 1
        for _k in list(st.session_state.keys()):
            if str(_k).startswith(f"colloquio_pulito_edit_{cid}_"):
                st.session_state.pop(_k, None)
        return True, n_anon

    def _mostra_pannello_reimport_asr(self, colloquio: dict, paziente_id: str) -> None:
        """Consente di reimportare il file ASR grezzo sul colloquio esistente (stesso ID)."""
        if not colloquio or not self.colloquio_model:
            return
        from application.smart.trascrizione_upload import (
            FILE_TRASCRIZIONE_HELP_IT,
            FILE_TRASCRIZIONE_LABEL_IT,
            is_text_transcript_filename,
            streamlit_text_upload_types,
        )

        cid = colloquio.get("id")
        st.markdown("---")
        st.subheader("📎 Reimporta trascrizione / ASR")
        st.info(
            "Due percorsi distinti: **(1) file testo** (.txt Google Recorder, .md, .srt, .vtt) "
            "→ grezzo subito; **(2) audio** (se ASR abilitato) → trascrizione poi grezzo. "
            "Il testo viene anonimizzato **una sola volta** e salvato su **questo colloquio** "
            "(stesso ID), così puoi ripetere **Salva e Analizza con AI**."
        )

        st.markdown("##### 1. File trascrizione testo")
        uploaded = st.file_uploader(
            FILE_TRASCRIZIONE_LABEL_IT,
            type=streamlit_text_upload_types(),
            key=f"reimport_asr_upload_{cid}",
            help=(
                f"{FILE_TRASCRIZIONE_HELP_IT} "
                "Importa il grezzo senza passare da «Trascrivi e reimporta»."
            ),
        )
        if st.button(
            "📥 Reimporta testo su questo colloquio",
            type="primary",
            key=f"reimport_asr_btn_{cid}",
            width="stretch",
        ):
            if uploaded is None:
                st.error("Seleziona prima un file trascrizione testo (.txt / .md / .srt / .vtt).")
                return
            try:
                plain = _plain_trascrizione_da_upload(
                    uploaded.name or "",
                    uploaded.getvalue(),
                )
            except Exception as exc:
                st.error(f"Impossibile leggere il file: {exc}")
                return
            if not plain.strip():
                st.error("Il file è vuoto.")
                return
            ok, n_anon = self._reimport_grezzo_e_svuota_bozza(cid, plain)
            if ok:
                st.success(
                    f"Testo reimportato ({len(plain)} caratteri, {n_anon} anonimizzazioni). "
                    "Bozza Step 1 lasciata vuota: avvia una nuova analisi AI."
                )
                st.rerun()
            else:
                st.error("Reimport non riuscito.")

        # Audio → ASR → stesso ripristino grezzo (ANETOMY_COLLOQUIO_ASR)
        try:
            from core.colloquio_asr import (
                asr_disabled_hint_it,
                asr_experimental_warning_it,
                colloquio_asr_enabled,
                privacy_notice_it,
                streamlit_audio_upload_types,
                transcribe_audio_bytes,
            )
        except Exception:
            colloquio_asr_enabled = lambda: False  # type: ignore
            asr_disabled_hint_it = lambda: "ASR non disponibile."  # type: ignore
            asr_experimental_warning_it = None  # type: ignore
            privacy_notice_it = None  # type: ignore
            streamlit_audio_upload_types = None  # type: ignore
            transcribe_audio_bytes = None  # type: ignore
        if colloquio_asr_enabled() and streamlit_audio_upload_types and transcribe_audio_bytes:
            st.markdown("##### 2. Oppure da audio (ASR)")
            st.caption(
                "Per un **.txt** usa la sezione **1** sopra (non serve «Trascrivi»). "
                "Qui solo audio; se rilasci un .txt per errore, viene comunque importato come testo."
            )
            if asr_experimental_warning_it:
                st.warning(asr_experimental_warning_it())
            st.caption(privacy_notice_it() if privacy_notice_it else "")
            # Accetta anche tipi testo: evita «text/plain files are not allowed»
            # se l'utente rilascia un .txt sul drop-zone audio (UX tipica Google Recorder).
            _au_types = list(
                dict.fromkeys(
                    [*streamlit_audio_upload_types(), *streamlit_text_upload_types()]
                )
            )
            uploaded_au = st.file_uploader(
                "File audio seduta (m4a / mp3 / wav / …) — anche .txt se rilasciato qui",
                type=_au_types,
                key=f"reimport_audio_upload_{cid}",
                help=(
                    "Audio: MIME inclusivi audio/x-m4a, audio/mp4; trascritto una volta. "
                    "Se il file è .txt/.md/.srt/.vtt → import testo diretto (no ASR)."
                ),
            )
            warn_au = None
            size_au = 0
            _au_is_text = bool(
                uploaded_au is not None
                and is_text_transcript_filename(getattr(uploaded_au, "name", "") or "")
            )
            if uploaded_au is not None and not _au_is_text:
                try:
                    from core.colloquio_asr import (
                        asr_size_warning_it,
                        estimate_asr_wall_minutes,
                        format_bytes_it,
                    )

                    size_au = int(getattr(uploaded_au, "size", 0) or 0) or len(
                        uploaded_au.getvalue()
                    )
                    warn_au = asr_size_warning_it(size_au)
                    if warn_au:
                        if "troppo grande" in warn_au.lower():
                            st.error(warn_au)
                        else:
                            st.warning(warn_au)
                except Exception:
                    warn_au = None
            elif _au_is_text:
                st.info(
                    f"File testo rilevato (**{uploaded_au.name}**): "
                    "verrà importato come grezzo senza trascrizione audio."
                )
            _btn_label = (
                "📥 Reimporta testo su questo colloquio"
                if _au_is_text
                else "🎧 Trascrivi e reimporta su questo colloquio"
            )
            if st.button(
                _btn_label,
                key=f"reimport_audio_btn_{cid}",
                width="stretch",
                disabled=bool(
                    (not _au_is_text)
                    and warn_au
                    and "troppo grande" in (warn_au or "").lower()
                ),
            ):
                if uploaded_au is None:
                    st.error("Seleziona prima un file audio (o .txt).")
                    return
                try:
                    if is_text_transcript_filename(uploaded_au.name or ""):
                        plain = _plain_trascrizione_da_upload(
                            uploaded_au.name or "",
                            uploaded_au.getvalue(),
                        )
                    else:
                        wall = 1.0
                        try:
                            from core.colloquio_asr import (
                                estimate_asr_wall_minutes,
                                format_bytes_it,
                            )

                            wall = estimate_asr_wall_minutes(size_au) if size_au else 1.0
                            spin = (
                                f"Trascrizione in corso (~{format_bytes_it(size_au)}, "
                                f"~{wall:.0f} min tipici)…"
                            )
                        except Exception:
                            spin = "Trascrizione in corso…"
                        status = st.empty()

                        def _progress(msg: str) -> None:
                            status.info(f"⏳ {msg}")

                        with st.spinner(spin):
                            plain = transcribe_audio_bytes(
                                uploaded_au.getvalue(),
                                uploaded_au.name or "colloquio.m4a",
                                progress_callback=_progress,
                            )
                except Exception as exc:
                    st.error(f"Import / trascrizione non riuscita: {exc}")
                    return
                if not (plain or "").strip():
                    st.error("Testo vuoto.")
                    return
                ok, n_anon = self._reimport_grezzo_e_svuota_bozza(cid, plain)
                if ok:
                    _via = (
                        "Testo"
                        if is_text_transcript_filename(uploaded_au.name or "")
                        else "Audio trascritto e"
                    )
                    st.success(
                        f"{_via} reimportato ({len(plain)} caratteri, "
                        f"{n_anon} anonimizzazioni). Bozza Step 1 vuota: nuova analisi AI."
                    )
                    st.rerun()
                else:
                    st.error("Reimport non riuscito.")
        else:
            st.caption(asr_disabled_hint_it())

    def _mostra_pannello_verifica_pulizia_colloquio(self, colloquio: dict, paziente_id: str) -> None:
        """Trascrizione organizzata + grezzo in attesa; conferma rimuove il grezzo."""
        from core.colloquio_archivio_testi import (
            ha_trascrizione_organizzata,
            pulizia_verificata,
            trascrizione_organizzata_valida,
            testo_grezzo,
            testo_pulito,
        )

        if not colloquio or not self.colloquio_model:
            return
        cid = colloquio.get("id")
        if pulizia_verificata(colloquio):
            st.success("Trascrizione clinica organizzata archiviata (colloquio grezzo rimosso dopo verifica).")
            st.text_area(
                "Trascrizione organizzata",
                value=testo_pulito(colloquio),
                height=200,
                disabled=True,
                key=f"colloquio_referto_finale_{cid}",
                label_visibility="collapsed",
            )
            self._mostra_pannello_reimport_asr(colloquio, paziente_id)
            return

        g = testo_grezzo(colloquio)
        _step1_bozza_key = f"step1_bozza_{cid}"
        _step1_svuita_key = f"step1_bozza_svuita_{cid}"
        _step1_rev_key = f"step1_pulito_widget_rev_{cid}"
        _widget_rev = int(st.session_state.get(_step1_rev_key, 0))
        pulito_key = f"colloquio_pulito_edit_{cid}_{_widget_rev}"

        pulito_in_db = (testo_pulito(colloquio) or "").strip()
        # Bozza svuotata esplicitamente: ignora residui in DB finché l'utente non rianalizza.
        if st.session_state.get(_step1_svuita_key):
            pulito_in_db = ""
        elif pulito_in_db:
            st.session_state.pop(_step1_svuita_key, None)
            st.session_state[_step1_bozza_key] = pulito_in_db
            _widget_rev = int(st.session_state.get(_step1_rev_key, 0)) + 1
            st.session_state[_step1_rev_key] = _widget_rev
            pulito_key = f"colloquio_pulito_edit_{cid}_{_widget_rev}"
            for _k in list(st.session_state.keys()):
                if str(_k).startswith(f"colloquio_pulito_edit_{cid}_"):
                    st.session_state.pop(_k, None)

        if st.session_state.get(_step1_svuita_key) and not pulito_in_db:
            pulito_db = ""
        else:
            pulito_db = pulito_in_db or (
                st.session_state.get(_step1_bozza_key) or ""
            ).strip()
        # Non ripopolare la bozza dall'ultima analisi SOAP: dopo «Svuota bozza» /
        # reimport ASR la vecchia analisi resta in archivio e altrimenti
        # «fantasma» la bozza (e la riscrive sul DB). Policy:
        # ``non_ripopolare_bozza_step1_da_analisi_archiviata``.
        if not g and not pulito_db:
            self._mostra_pannello_reimport_asr(colloquio, paziente_id)
            return

        st.markdown("---")
        st.subheader("📄 Archivio testo colloquio")
        st.info(
            "La **trascrizione grezza** (ASR anonimizzato) resta in archivio finché non confermi la bozza Step 1 "
            "o finché non usi **Svuota bozza Step 1**. "
            "Dopo **Salva e Analizza con AI** compare la **trascrizione clinica organizzata** "
            "(ANAMNESI, OBIETTIVO, ASSESSMENT, PLAN)."
        )

        col_g, col_p = st.columns(2)
        with col_g:
            st.caption("Trascrizione grezza (anonimizzata) — sola lettura")
            st.text_area(
                "Grezzo",
                value=g or "—",
                height=260,
                disabled=True,
                key=f"colloquio_grezzo_view_{cid}",
                label_visibility="collapsed",
            )
        with col_p:
            st.caption("Trascrizione clinica organizzata (Step 1) — modificabile prima della verifica")
            if not pulito_db:
                st.caption(
                    "Nessuna bozza ancora. Esegui **Salva e Analizza con AI** o **Rianalizza** su questo colloquio."
                )
            elif not ha_trascrizione_organizzata(colloquio):
                st.warning("Bozza presente ma da rivedere.")
            pulito_edit = st.text_area(
                "Pulito",
                value=pulito_db,
                height=260,
                key=pulito_key,
                label_visibility="collapsed",
                placeholder="Dopo l'analisi AI: ANAMNESI / OBIETTIVO / ASSESSMENT / PLAN.",
            )

        c1, c2 = st.columns(2)
        with c1:
            if st.button(
                "✅ Conferma trascrizione e rimuovi colloquio grezzo",
                type="primary",
                key=f"verifica_pulizia_{cid}",
                width="stretch",
                disabled=not ha_trascrizione_organizzata(colloquio) and not (
                    pulito_edit.strip()
                    and pulito_edit.strip().upper().startswith("ANAMNESI")
                ),
            ):
                ok = self.colloquio_model.verifica_pulizia_colloquio(cid, pulito_edit)
                if ok:
                    st.success("Trascrizione confermata. Colloquio grezzo eliminato dall'archivio.")
                    st.rerun()
                else:
                    _, err = trascrizione_organizzata_valida(g, pulito_edit)
                    st.error(err or "Verifica non riuscita: trascrizione non valida o uguale al grezzo.")
        with c2:
            if st.button(
                "💾 Salva modifiche alla bozza (grezzo resta)",
                key=f"salva_bozza_pulito_{cid}",
                width="stretch",
            ):
                if self.colloquio_model.aggiorna_testo_colloquio_pulito(cid, pulito_edit):
                    st.session_state.pop(_step1_svuita_key, None)
                    st.session_state[_step1_bozza_key] = pulito_edit
                    st.success("Bozza salvata (in attesa verifica).")
                    st.rerun()
                else:
                    _, err = trascrizione_organizzata_valida(g, pulito_edit)
                    st.error(err or "Salvataggio non riuscito: serve trascrizione organizzata Step 1.")

        # Svuotamento esplicito della bozza Step 1 (utile se l'analisi è già stata
        # cancellata: in quel caso non c'è un'analisi da eliminare che la ripulisca).
        if pulito_db:
            if st.button(
                "🧹 Svuota bozza Step 1",
                key=f"svuota_bozza_step1_{cid}",
                width="stretch",
                help=(
                    "Rimuove bozza Step 1, snapshot e copia anonimizzata del grezzo ASR. "
                    "Reimporta poi il file ASR originale per rianalizzare."
                ),
            ):
                if self.colloquio_model.svuota_bozza_step1(cid):
                    for _k in list(st.session_state.keys()):
                        if str(_k).startswith(f"colloquio_pulito_edit_{cid}"):
                            st.session_state.pop(_k, None)
                    st.session_state.pop(_step1_bozza_key, None)
                    st.session_state[_step1_svuita_key] = True
                    st.session_state[_step1_rev_key] = _widget_rev + 1
                    st.success(
                        "Bozza Step 1 e grezzo anonimizzato rimossi. "
                        "Reimporta l'ASR originale per ripetere l'analisi."
                    )
                    st.rerun()
                else:
                    st.error("Svuotamento non riuscito.")

    def _get_paziente_id_da_colloquio(self, colloquio_id):
        """Recupera il paziente_id dato un colloquio, o None se non trovato."""
        return self._colloquio_analysis_v2.get_paziente_id_da_colloquio(colloquio_id)

    def _finalizza_successo_analisi(
        self,
        *,
        messaggio,
        paziente_id=None,
        colloquio_id=None,
        reset_analisi_flag=False,
        clear_form_state=False,
        clear_colloquio_caricato=False,
        vai_dashboard=False,
        torna_storico=False,
        balloons=False,
    ):
        """Gestione uniforme del post-successo analisi."""
        _finalizza_successo_analisi_v2(
            messaggio=messaggio,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            reset_analisi_flag=reset_analisi_flag,
            clear_form_state=clear_form_state,
            clear_colloquio_caricato=clear_colloquio_caricato,
            vai_dashboard=vai_dashboard,
            torna_storico=torna_storico,
            balloons=balloons,
            set_analisi_in_corso=_set_analisi_in_corso,
            clear_nuovo_colloquio_form_state=_clear_nuovo_colloquio_form_state,
            clear_session_keys=_clear_session_keys,
            naviga_dashboard_paziente=_naviga_dashboard_paziente,
            torna_a_storico_colloqui=_torna_a_storico_colloqui,
        )

    def _mostra_errore_analisi(
        self,
        risultati,
        *,
        warning_text=None,
        reset_analisi_flag=False,
        on_token_fail_riprendi=None,
        token_fail_cta_key=None,
    ):
        """Messaggio errore analisi; token/truncation → calm Riprendi CTA."""
        _mostra_errore_analisi_v2(
            risultati,
            warning_text=warning_text,
            reset_analisi_flag=reset_analisi_flag,
            set_analisi_in_corso=_set_analisi_in_corso,
            on_token_fail_riprendi=on_token_fail_riprendi,
            token_fail_cta_key=token_fail_cta_key,
        )

    def _store_and_bind_token_fail_retry(self, pending: dict, *, risultati=None, err=None):
        """Persist retry payload after calm token-fail so Riprendi can re-run."""
        from core.soap_token_fail_calm import (
            build_retry_payload,
            classify_token_fail_reason,
        )
        from ui.soap_token_fail_calm import store_token_fail_retry

        soap = None
        errori = None
        if isinstance(risultati, dict):
            soap = risultati.get("analisi_soap")
            errori = risultati.get("errori")
        detail = ""
        if err is not None:
            detail = str(err)
        elif errori:
            detail = (
                "\n".join(str(x) for x in errori)
                if isinstance(errori, list)
                else str(errori)
            )
        reason = classify_token_fail_reason(
            detail, soap=soap if isinstance(soap, dict) else None, errori=errori
        ) or "max_tokens_so_incomplete"
        store_token_fail_retry(
            build_retry_payload(
                paziente_id=pending.get("paziente_id"),
                colloquio_id=pending.get("colloquio_id"),
                testo_per_analisi=pending.get("testo_per_analisi") or "",
                modalita=pending.get("modalita") or "intelligente",
                modalita_classificazione=pending.get("modalita_classificazione")
                or "standard",
                tipo_rilevazione_anatomica=pending.get("tipo_rilevazione_anatomica")
                or "PTF,Disfunzione_Somatica,Trigger_Point",
                tipo_colloquio=pending.get("tipo_colloquio"),
                finalizza_kwargs=pending.get("finalizza_kwargs") or {},
                extra_clear_keys=pending.get("extra_clear_keys") or (),
                analisi_entry=pending.get("analisi_entry") or "salva_e_analizza",
                solo_valutazione=bool(pending.get("solo_valutazione")),
                reason=reason,
                dettaglio_tecnico=detail,
            )
        )

    def _riprendi_analisi_da_token_fail(self) -> None:
        """Operator CTA: re-run Smart/Clinica analyze from stored retry payload."""
        from ui.soap_token_fail_calm import clear_token_fail_retry, get_token_fail_retry

        payload = get_token_fail_retry()
        clear_token_fail_retry()
        if not isinstance(payload, dict) or not payload.get("colloquio_id"):
            st.warning(
                "Nessuna analisi da riprendere. Usa **Rianalizza** dallo storico colloqui."
            )
            return
        pending = {
            "paziente_id": payload.get("paziente_id"),
            "colloquio_id": payload.get("colloquio_id"),
            "testo_per_analisi": payload.get("testo_per_analisi") or "",
            "modalita": payload.get("modalita") or "intelligente",
            "modalita_classificazione": payload.get("modalita_classificazione")
            or "standard",
            "tipo_rilevazione_anatomica": payload.get("tipo_rilevazione_anatomica")
            or "PTF,Disfunzione_Somatica,Trigger_Point",
            "tipo_colloquio": payload.get("tipo_colloquio"),
            "finalizza_kwargs": dict(payload.get("finalizza_kwargs") or {}),
            "extra_clear_keys": list(payload.get("extra_clear_keys") or ()),
            "analisi_entry": payload.get("analisi_entry") or "salva_e_analizza",
            "solo_valutazione": bool(payload.get("solo_valutazione")),
        }
        self._esegui_analisi_da_pending_profilo(pending)

    def _refresh_step1_session_after_analisi(self, colloquio_id) -> None:
        """Allinea sessione UI Step 1 al DB dopo analisi AI (es. dopo «Svuota bozza»)."""
        if not self.colloquio_model or not colloquio_id:
            return
        from core.colloquio_archivio_testi import testo_pulito

        coll = self.colloquio_model.get_colloquio_by_id(colloquio_id) or {}
        t = (testo_pulito(coll) or "").strip()
        if not t:
            return
        st.session_state.pop(f"step1_bozza_svuita_{colloquio_id}", None)
        st.session_state[f"step1_bozza_{colloquio_id}"] = t
        rev_key = f"step1_pulito_widget_rev_{colloquio_id}"
        st.session_state[rev_key] = int(st.session_state.get(rev_key, 0)) + 1
        for _k in list(st.session_state.keys()):
            if str(_k).startswith(f"colloquio_pulito_edit_{colloquio_id}_"):
                st.session_state.pop(_k, None)

    def _sincronizza_bozza_trascrizione_da_risultati(self, colloquio_id, risultati) -> None:
        """Salva bozza Step 1 in DB se mancante (fallback da clinical_source o SOAP)."""
        if not self.colloquio_model or not colloquio_id or not isinstance(risultati, dict):
            return
        from core.colloquio_archivio_testi import (
            estrai_trascrizione_organizzata_da_risultati_analisi,
            testo_pulito,
        )

        coll = self.colloquio_model.get_colloquio_by_id(colloquio_id) or {}
        if testo_pulito(coll):
            self._refresh_step1_session_after_analisi(colloquio_id)
            return
        to_save = estrai_trascrizione_organizzata_da_risultati_analisi(risultati)
        if not to_save:
            return
        try:
            if self.colloquio_model.aggiorna_testo_colloquio_pulito(
                colloquio_id, to_save, origine="ai"
            ):
                st.session_state.pop(f"step1_bozza_svuita_{colloquio_id}", None)
                st.session_state[f"step1_bozza_{colloquio_id}"] = to_save
        except Exception:
            pass

    def _persisti_analisi_post_ai_e_finalizza(
        self,
        *,
        colloquio_id,
        paziente_id,
        risultati,
        finalizza_kwargs,
        extra_clear_keys=(),
    ):
        """
        Persistenza immediata dell'analisi SOAP/codici dopo l'ETL (opzione A).
        La revisione clinica e SOP-003 avvengono dalla dashboard (SOAP / ICD / validazione cartella).
        """
        set_analysis_status("Salvataggio cartella clinica…", level="info")
        t0 = time.perf_counter()
        try:
            self._salva_analisi_colloquio(colloquio_id, paziente_id, risultati)
            _persist_s = time.perf_counter() - t0
            record_analysis_timing("persist", _persist_s)
            try:
                import logging as _log_persist

                _log_persist.getLogger(__name__).info(
                    "PHASE_TIMING path=browser_grezzo fase=persist duration_ms=%s",
                    int(_persist_s * 1000),
                )
            except Exception:
                pass

            try:
                from core.api_key_manager import APIKeyManager

                api_key = APIKeyManager.get_gemini_api_key()
            except Exception:
                api_key = None
            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) if self.colloquio_model else None
            tipo_rilev = ""
            testo_tart = ""
            if isinstance(colloquio, dict):
                tipo_rilev = colloquio.get("tipo_rilevazione_anatomica") or ""
                try:
                    from core.colloquio_archivio_testi import grezzo_per_pipeline_ai

                    testo_tart = grezzo_per_pipeline_ai(colloquio) or ""
                except Exception:
                    testo_tart = colloquio.get("testo_colloquio") or ""
            set_analysis_status("Allineamento disfunzioni somatiche…", level="caption")
            t1 = time.perf_counter()
            # SOAP post-persist (DB) include sync note→DS (deepcopy): usala per TART,
            # non la copia pre-sync in risultati (altrimenti PTF/Valutazione DS restano vuoti).
            soap_db = None
            try:
                if self.analisi_model and colloquio_id is not None:
                    _row_a = self.analisi_model.get_ultima_analisi_per_colloquio(
                        colloquio_id
                    )
                    if isinstance(_row_a, dict):
                        _soap_a = _row_a.get("analisi_soap")
                        if isinstance(_soap_a, str) and _soap_a.strip():
                            import json as _json_tart

                            _soap_a = _json_tart.loads(_soap_a)
                        if isinstance(_soap_a, dict):
                            soap_db = _soap_a
                            if isinstance(risultati, dict):
                                risultati["analisi_soap"] = soap_db
            except Exception:
                soap_db = None
            try:
                self.analysis_service.salva_tart_dopo_persist(
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                    risultati=risultati,
                    tipo_rilevazione_anatomica=tipo_rilev,
                    api_key=api_key,
                    testo_colloquio=testo_tart,
                    soap_override=soap_db,
                )
            except Exception:
                pass
            record_analysis_timing("tart", time.perf_counter() - t1)

            self._sincronizza_bozza_trascrizione_da_risultati(colloquio_id, risultati)
            self._refresh_step1_session_after_analisi(colloquio_id)
            self._marca_data_analisi_colloquio(colloquio_id)
            chk = f"validazione_ai_{colloquio_id}"
            _clear_session_keys(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE, chk, *tuple(extra_clear_keys))
            _set_analisi_in_corso(False)
            fk = dict(finalizza_kwargs or {})
            soap_out = (risultati or {}).get("analisi_soap") if isinstance(risultati, dict) else None
            if isinstance(soap_out, dict) and (
                soap_out.get("_step1_avviso")
                or soap_out.get("_grezzo_avviso")
                or soap_out.get("_pipeline_warnings")
            ):
                try:
                    from core.colloquio_readiness import messaggio_ok_analisi_con_avvisi

                    fk["messaggio"] = messaggio_ok_analisi_con_avvisi(
                        {
                            "step1_avviso": soap_out.get("_step1_avviso"),
                            "grezzo_avviso": soap_out.get("_grezzo_avviso"),
                            "pipeline_warnings": soap_out.get("_pipeline_warnings"),
                        },
                        base=str(fk.get("messaggio") or ""),
                    )
                except Exception:
                    pass
                try:
                    from core.soap_pipeline_warnings import emit_pipeline_warnings_to_streamlit

                    emit_pipeline_warnings_to_streamlit(soap_out)
                except Exception:
                    pass
            self._finalizza_successo_analisi(**fk)
        except Exception:
            _set_analisi_in_corso(False)
            raise

    def _notifica_e_reset_form_salvataggio_anonimizzato(
        self,
        paziente_id,
        *,
        colloquio_id=None,
        aggiornamento=False,
        num_sostituzioni_anonimizzazione=None,
    ):
        """
        Dopo «Salva senza analisi»: conferma salvataggio anonimizzato, notifica (flash)
        e reset completo del modulo / stato colloquio caricato.
        """
        if num_sostituzioni_anonimizzazione is not None:
            frase_anon = (
                f" Azioni di anonimizzazione applicate al testo: {int(num_sostituzioni_anonimizzazione)}."
            )
        else:
            frase_anon = ""
        if aggiornamento:
            if colloquio_id is not None:
                msg = (
                    f"✅ Colloquio aggiornato e salvato in forma anonimizzata (nessuna analisi AI). "
                    f"Riferimento: ID {colloquio_id}.{frase_anon} "
                    f"Il modulo è stato ripristinato per un nuovo inserimento."
                )
            else:
                msg = (
                    "✅ Colloquio aggiornato e salvato in forma anonimizzata (nessuna analisi AI)."
                    f"{frase_anon} "
                    "Il modulo è stato ripristinato per un nuovo inserimento."
                )
        else:
            if colloquio_id is not None:
                msg = (
                    f"✅ Salvataggio anonimizzato completato (nessuna analisi AI). "
                    f"Riferimento colloquio: ID {colloquio_id}.{frase_anon} "
                    f"Il modulo è stato ripristinato per un nuovo inserimento."
                )
            else:
                msg = (
                    "✅ Salvataggio anonimizzato completato (nessuna analisi AI)."
                    f"{frase_anon} "
                    "Il modulo è stato ripristinato per un nuovo inserimento."
                )
        st.session_state["_nuovo_colloquio_flash"] = {"type": "success", "text": msg}
        old_form_key = st.session_state.get("_nuovo_colloquio_form_key")
        if isinstance(old_form_key, str) and old_form_key:
            _clear_session_keys(
                f"data_{old_form_key}",
                f"ora_{old_form_key}",
                f"testo_{old_form_key}",
                f"note_{old_form_key}",
                f"modalita_{old_form_key}",
                f"tipo_ptf_{old_form_key}",
                f"tipo_disfunzione_{old_form_key}",
                f"tipo_trigger_{old_form_key}",
                f"trascrizione_upload_{old_form_key}",
                f"_trascrizione_upload_applied_{old_form_key}",
                f"audio_upload_{old_form_key}",
                f"_audio_asr_applied_{old_form_key}",
            )
        st.session_state["_nuovo_colloquio_form_rev"] = int(
            st.session_state.get("_nuovo_colloquio_form_rev", 0)
        ) + 1
        _clear_nuovo_colloquio_form_state()
        _clear_session_keys(
            "_nuovo_colloquio_form_key",
            KEY_COLLOQUIO_DA_CARICARE_ANALISI,
        )
        ck = f"colloqui_{paziente_id}"
        if ck in st.session_state:
            del st.session_state[ck]
        if f"{ck}_time" in st.session_state:
            del st.session_state[f"{ck}_time"]
        st.rerun()
    
    def mostra(self, paziente_id=None):
        # Controlli documenti: allineati a dashboard (F2 + inventato = esercitazione OK)
        user = st.session_state.get('user')
        if not paziente_id:
            paziente_id = _resolve_paziente_id_from_session()

        if user and user.get('ruolo') != 'admin':
            try:
                user_id = user.get('user_id')
                if user_id:
                    from core.auth import AuthManager
                    from core.clinical_intake_gate import (
                        paziente_dati_sintetici,
                        puo_operare_su_paziente_senza_docs_completi,
                    )
                    from models.pazienti import PazienteModel

                    auth_manager = AuthManager(self.colloquio_model.db)
                    user_fase = auth_manager.get_user_fase_progetto(user_id) or "Fase 1"
                    user_status = auth_manager.get_user_status_legale(user_id)
                    _pz = None
                    if paziente_id:
                        try:
                            _pz = PazienteModel(self.colloquio_model.db).get_paziente_by_id(
                                paziente_id
                            )
                        except Exception:
                            _pz = None

                    user_role_local = user.get('ruolo')
                    nome_pagina = (
                        "👤 Il Mio Profilo"
                        if user_role_local in ['operatore', 'supervisore']
                        else "👥 Gestione Utenti"
                    )

                    if user_fase == "Fase 2":
                        if not puo_operare_su_paziente_senza_docs_completi(
                            user_fase_progetto=user_fase,
                            user_status_legale=user_status,
                            paziente=_pz,
                        ):
                            st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 2 incompleta**")
                            st.warning(
                                "Per acquisire colloqui su **partecipanti reali** completa e fai "
                                "approvare Contratto, NDA, Nomina e Integrazione Art. 30.\n\n"
                                "I pazienti **dati inventati** restano utilizzabili per esercitazione."
                            )
                            st.info(
                                f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR**."
                            )
                            return
                        if paziente_dati_sintetici(_pz) and (user_status or "").strip() != "Approved":
                            st.info(
                                "Esercitazione su paziente **inventato**: acquisizione colloquio "
                                "consentita anche con documentazione Fase 2 incompleta."
                            )
                    else:
                        documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(
                            user_id
                        )
                        if not documenti_ok:
                            st.error(
                                "🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**"
                            )
                            st.warning(f"""
                        ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                        
                        {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                        
                        **Cosa fare:**
                        1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                        2. Compila e firma i documenti mancanti
                        3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                        4. Attendi l'approvazione dell'amministratore
                        
                        Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                        """)
                            st.info(
                                f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** "
                                "per completare la documentazione."
                            )
                            return
            except Exception as e:
                import logging
                logging.getLogger(__name__).exception("Errore controllo documenti: %s", e)
                st.error("❌ Errore nel controllo documenti. Riprova tra poco.")
                return
        
        # ✅ SEMPLIFICATO: Solo visualizzazione, no modifica
        # Controlla se siamo in modalità visualizzazione
        if KEY_COLLOQUIO_DA_VISUALIZZARE in st.session_state:
            colloquio_id = st.session_state[KEY_COLLOQUIO_DA_VISUALIZZARE]
            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            
            if colloquio:
                self._mostra_dettaglio_colloquio(colloquio)
                return
            else:
                st.error("❌ Colloquio non trovato")
                _clear_session_keys(KEY_COLLOQUIO_DA_VISUALIZZARE)
        
        # Modalità normale: nuovo colloquio o storico
        if not paziente_id:
            paziente_id = _resolve_paziente_id_from_session()

        if st.session_state.get(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE):
            _clear_session_keys(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE)

        if self._gestisci_conferma_profilo_pre_analisi():
            return

        if not paziente_id:
            st.warning("Nessun paziente selezionato. Scegli un paziente da **I Miei Pazienti** o **Cerca Paziente**.")
            if st.button("🔍 Cerca Paziente", key="cerca_paziente_da_colloquio"):
                _vai_a_pagina(PAGINA_CERCA_PAZIENTE)
            return

        if paziente_id:
            with st.expander("📋 Template e privacy", expanded=False):
                st.caption("🔒 Evita nomi o dati identificativi; il sistema anonimizza i riferimenti residui.")
                st.code(TEMPLATE_COLLOQUIO, language=None)
                if st.button("Usa template", key="template_btn_top"):
                    st.session_state[KEY_TEMPLATE_USED_FOR_COLLOQUIO] = True
                    st.rerun()
        
        # ✅ Se c'è un colloquio da caricare, mostra direttamente il form (senza tab)
        if KEY_COLLOQUIO_DA_CARICARE_ANALISI in st.session_state:
            _render_torna_storico_button(key=f"torna_storico_carica_{paziente_id}", width='stretch')
            # Mostra direttamente il form senza tab per evitare problemi di navigazione
            self._mostra_form_nuovo_colloquio(paziente_id)
        else:
            # ✅ CORREZIONE: Se c'è un flag per mostrare lo storico, mostra direttamente quello
            mostra_storico = st.session_state.get(KEY_MOSTRA_STORICO_COLLOQUI, False)
            
            if mostra_storico:
                # Mostra direttamente lo storico senza tab
                if st.button("← Torna al Nuovo Colloquio", type="secondary"):
                    _clear_session_keys(KEY_MOSTRA_STORICO_COLLOQUI)
                    st.rerun()
                self._mostra_storico_semplificato(paziente_id)
            else:
                tab1, tab2 = st.tabs(["➕ Nuovo Colloquio", "📋 Storico"])
                
                with tab1:
                    self._mostra_form_nuovo_colloquio(paziente_id)
                
                with tab2:
                    self._mostra_storico_semplificato(paziente_id)
    
    def _mostra_form_nuovo_colloquio(self, paziente_id):
        """Form per nuovo colloquio o caricamento colloquio esistente per analisi"""
        # Flash message post-save (evita che `st.rerun()` nasconda il successo)
        flash = st.session_state.get("_nuovo_colloquio_flash")
        if isinstance(flash, dict) and flash.get("type") and flash.get("text"):
            msg_type = flash.get("type")
            text = flash.get("text")
            if msg_type == "success":
                st.success(text)
            elif msg_type == "warning":
                st.warning(text)
            else:
                st.info(text)
            _clear_session_keys("_nuovo_colloquio_flash")

        # Controllo analisi bloccata — compatto
        if st.session_state.get(KEY_ANALISI_IN_CORSO, False):
            c1, c2 = st.columns([4, 1])
            with c1:
                st.caption("⚠️ Risulta un'analisi in corso. Se non è in corso, resetta.")
            with c2:
                if st.button("🔄 Reset", key="reset_analisi_form", type="secondary"):
                    _set_analisi_in_corso(False)
                    st.rerun()
            st.markdown("---")
        
        colloquio_da_caricare = None
        if KEY_COLLOQUIO_DA_CARICARE_ANALISI in st.session_state:
            colloquio_id = st.session_state[KEY_COLLOQUIO_DA_CARICARE_ANALISI]
            colloquio_da_caricare = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            if colloquio_da_caricare:
                if self._is_colloquio_analizzato(colloquio_da_caricare):
                    st.warning("Questo colloquio è già stato analizzato.")
                    _clear_session_keys(KEY_COLLOQUIO_DA_CARICARE_ANALISI)
                    colloquio_da_caricare = None
                else:
                    _mark_colloquio_form_loaded(colloquio_id)
        
        # Chiave form con revisione: dopo «Salva senza analisi» o nuovo caricamento la revisione
        # aumenta così Streamlit crea widget nuovi (altrimenti il testo del form può restare bloccato).
        _form_rev = int(st.session_state.get("_nuovo_colloquio_form_rev", 0))
        if colloquio_da_caricare:
            form_key = f"nuovo_colloquio_form_{paziente_id}_carica_{colloquio_da_caricare['id']}_{_form_rev}"
        else:
            form_key = f"nuovo_colloquio_form_{paziente_id}_nuovo_{_form_rev}"

        # Cache form_key per eventuale pulizia widget post-save
        st.session_state["_nuovo_colloquio_form_key"] = form_key
        testo_key = f"testo_{form_key}"

        # Voce: solo Web Speech Dettatura (Whisper / upload audio ASR rimossi)
        _mostra_upload_audio_asr_verso_testo(
            testo_key=testo_key,
            widget_key_suffix=form_key,
        )

        # Upload trascrizione TESTO fuori dal form — stessa impostazione di Smart Colloquio
        from application.smart.trascrizione_upload import (
            FILE_TRASCRIZIONE_HELP_IT,
            FILE_TRASCRIZIONE_LABEL_IT,
            streamlit_text_upload_types,
        )

        uploaded_tr = st.file_uploader(
            FILE_TRASCRIZIONE_LABEL_IT,
            type=streamlit_text_upload_types(),
            key=f"trascrizione_upload_{form_key}",
            help=(
                f"{FILE_TRASCRIZIONE_HELP_IT} "
                "Solo il testo va nel campo sotto (es. Google Recorder .txt). "
                "Per voce usa Dettatura sopra o Smart → Colloquio."
            ),
        )
        if uploaded_tr is not None:
            sig = f"{uploaded_tr.name}_{uploaded_tr.size}"
            applied_key = f"_trascrizione_upload_applied_{form_key}"
            if st.session_state.get(applied_key) != sig:
                try:
                    plain = _plain_trascrizione_da_upload(
                        uploaded_tr.name or "",
                        uploaded_tr.getvalue(),
                    )
                    st.session_state[testo_key] = plain
                    st.session_state[applied_key] = sig
                    st.success(f"✅ Testo importato da **{uploaded_tr.name}** ({len(plain)} caratteri).")
                except Exception as exc:
                    st.error(f"Impossibile leggere il file: {exc}")

        # ✅ Prepara i valori di default PRIMA di creare il form
        # Prefill «adesso» sempre Europe/Rome (anche se il server è UTC).
        from core.date_utils import DateUtils
        _now_rome = DateUtils.now_rome()
        if colloquio_da_caricare:
            # Estrai data e ora dal colloquio esistente (wall-clock salvato: non convertire)
            data_colloquio_db = colloquio_da_caricare.get('data_colloquio')
            if data_colloquio_db:
                if isinstance(data_colloquio_db, str):
                    data_colloquio_obj = DateUtils.parse_date(data_colloquio_db)
                    if not data_colloquio_obj:
                        data_colloquio_obj = _now_rome
                elif isinstance(data_colloquio_db, datetime):
                    data_colloquio_obj = data_colloquio_db
                else:
                    data_colloquio_obj = _now_rome
            else:
                data_colloquio_obj = _now_rome
            
            testo_default = self._testo_colloquio_per_form(colloquio_da_caricare)
            note_default = colloquio_da_caricare.get('note_operatore', '')
            modalita_default = colloquio_da_caricare.get('modalita_classificazione', 'standard')
            
            # Allinea session_state al DB (Streamlit ignora value= se la key esiste già).
            st.session_state[testo_key] = testo_default
            st.session_state[f"note_{form_key}"] = note_default or ""
            data_key = f"data_{form_key}"
            ora_key = f"ora_{form_key}"
            note_key = f"note_{form_key}"
        else:
            data_colloquio_obj = _now_rome
            testo_default = ''
            note_default = ''
            modalita_default = 'standard'
        if st.session_state.get(KEY_TEMPLATE_USED_FOR_COLLOQUIO):
            testo_default = TEMPLATE_COLLOQUIO
            _clear_session_keys(KEY_TEMPLATE_USED_FOR_COLLOQUIO)
        
        with st.form(form_key):
            col1, col2 = st.columns(2)
            with col1:
                data_colloquio = st.date_input(
                    "📅 Data",
                    value=data_colloquio_obj.date() if isinstance(data_colloquio_obj, datetime) else _now_rome.date(),
                    key=f"data_{form_key}"
                )
            with col2:
                ora_colloquio = st.time_input(
                    "⏰ Ora",
                    value=data_colloquio_obj.time() if isinstance(data_colloquio_obj, datetime) else dt_time(9, 0),
                    step=900,
                    key=f"ora_{form_key}"
                )
            data_ora_colloquio = datetime.combine(data_colloquio, ora_colloquio)
            
            # Classificazione e rilevazioni: al posto del vecchio template, chiuso per lasciare area colloquio pulita
            with st.expander("⚙️ Classificazione e rilevazioni", expanded=False):
                st.caption(
                    "**Non è obbligatorio aprire questo blocco:** per i colloqui clinici usuali resta **Standard (ICD‑11 / ICF)**. "
                    "Scegli **Sportiva (OSIICS)** solo se vuoi che **questa seduta** sia analizzata con la pipeline infortunistica/OSIICS."
                )
                if colloquio_da_caricare:
                    modalita_salvata = colloquio_da_caricare.get('modalita_classificazione', 'standard')
                    index_iniziale = 1 if modalita_salvata == "sportiva" else 0
                else:
                    index_iniziale = 0
                modalita_classificazione = st.radio(
                    "Modalità",
                    ["🏥 Standard (ICD-11 / ICF)", "🏃 Sportiva (OSIICS)"],
                    index=index_iniziale,
                    key=f"modalita_{form_key}",
                    help="Standard: ICD-11 e ICF nella stessa analisi. Sportiva: OSIICS per contesto infortunistico/sportivo.",
                    horizontal=True
                )
                modalita_value = "sportiva" if "Sportiva" in modalita_classificazione else "standard"
                
                if colloquio_da_caricare:
                    _def_tipi = "PTF,Disfunzione_Somatica,Trigger_Point"
                    tipo_rilevazione_salvato = colloquio_da_caricare.get('tipo_rilevazione_anatomica') or _def_tipi
                    if isinstance(tipo_rilevazione_salvato, str):
                        tipo_rilevazione_salvato = tipo_rilevazione_salvato.strip() or _def_tipi
                        tipi_salvati = [t.strip() for t in tipo_rilevazione_salvato.split(',') if t.strip()] if ',' in tipo_rilevazione_salvato else [tipo_rilevazione_salvato]
                        if not tipi_salvati:
                            tipi_salvati = _def_tipi.split(',')
                    else:
                        tipi_salvati = (
                            tipo_rilevazione_salvato
                            if isinstance(tipo_rilevazione_salvato, list) and tipo_rilevazione_salvato
                            else _def_tipi.split(',')
                        )
                    ptf_selected, disfunzione_selected, trigger_selected = 'PTF' in tipi_salvati, 'Disfunzione_Somatica' in tipi_salvati, 'Trigger_Point' in tipi_salvati
                else:
                    ptf_selected = disfunzione_selected = trigger_selected = True
                
                st.caption("Tipi di rilevazione da salvare (almeno uno). **Predefinito: PTF, Disfunzione somatica e Trigger point tutti attivi.**")
                col_t1, col_t2, col_t3 = st.columns(3)
                with col_t1:
                    ptf_checkbox = st.checkbox("📊 PTF", value=ptf_selected, key=f"tipo_ptf_{form_key}", help="Tensioni progressive")
                with col_t2:
                    disfunzione_checkbox = st.checkbox("🔬 Disfunzione Somatica", value=disfunzione_selected, key=f"tipo_disfunzione_{form_key}", help="Alterazioni tissutali")
                with col_t3:
                    trigger_checkbox = st.checkbox("📍 Trigger Point", value=trigger_selected, key=f"tipo_trigger_{form_key}", help="Punti trigger")
                
                tipi_selezionati = []
                if ptf_checkbox:
                    tipi_selezionati.append("PTF")
                if disfunzione_checkbox:
                    tipi_selezionati.append("Disfunzione_Somatica")
                if trigger_checkbox:
                    tipi_selezionati.append("Trigger_Point")
                tipo_rilevazione_value = ",".join(tipi_selezionati) if tipi_selezionati else "PTF,Disfunzione_Somatica,Trigger_Point"
                if not tipi_selezionati:
                    st.caption("⚠️ Seleziona almeno un tipo (default: tutte e tre attive).")
            
            st.markdown("---")
            
            # 🆕 Tipo colloquio sempre "Colloquio Clinico Completo" (unificato)
            tipo_colloquio = "Colloquio Clinico Completo"
            
            # testo_key definito sopra (upload + text_area condividono la stessa chiave)
            testo_colloquio = st.text_area(
                "📝 Trascrizione della seduta *",
                value=testo_default,
                placeholder="ANAMNESI (Soggettivo): Anamnesi / Sintomi riferiti\n\nOBIETTIVO: Palpazione TART / Valutazione funzionale\n\nPLAN: [...]",
                height=380,
                key=testo_key,
                help="Usa ANAMNESI (Soggettivo) e OBIETTIVO (palpatoria + valutazione funzionale); il sistema le riconosce automaticamente."
            )
            st.caption(
                "Privacy: al salvataggio il testo viene de-identificato. "
                "Dopo un'analisi AI completata con successo, in archivio resta l'estratto clinico denso "
                "al posto della trascrizione anonima lunga; se l'estrazione non è disponibile, resta la versione anonimizzata integra."
            )
            note_key = f"note_{form_key}"
            note_aggiuntive = st.text_area(
                "📋 Note aggiuntive (opzionale)",
                value=note_default,
                placeholder="Es. compliance, lavoro/sport, richiami… (incluse nell'analisi AI)",
                height=80,
                key=note_key,
                help="Osservazioni dell'operatore o contesto non clinico. I sintomi vanno nel colloquio sopra."
            )
            
            # Dopo l'estrazione: persistenza analisi; validazione SOP-003 sulla dashboard (SOAP / ICD / cartella)
            testo_word_count = len((testo_colloquio or "").strip().split())
            testo_valido_minimo = testo_word_count >= 5
            if testo_colloquio and not testo_valido_minimo:
                st.caption(f"Parole rilevate nel colloquio: {testo_word_count}/5")
                st.warning("Per salvare, inserisci almeno 5 parole nel testo del colloquio.")

            with st.expander("🤖 Modello AI (Gemini / Gemma)", expanded=False):
                _render_gemini_model_selectbox_v2()

            col_salva1, col_salva2 = st.columns(2)
            
            with col_salva1:
                salva_senza_analisi = st.form_submit_button(
                    "💾 Salva Senza Analisi", 
                    type="secondary", 
                    width='stretch'
                )
            
            with col_salva2:
                salva_con_analisi = st.form_submit_button(
                    "🤖 Salva e Analizza con AI", 
                    type="primary", 
                    width='stretch'
                )
            
            # ✅ CORREZIONE: Non verificare colloqui recenti qui - la logica è gestita in _salva_e_analizza
            # Questo evita conflitti e duplicati
            if (salva_senza_analisi or salva_con_analisi) and not testo_valido_minimo:
                st.error("❌ Il testo del colloquio deve contenere almeno 5 parole.")
                st.info(f"Parole rilevate: {testo_word_count}/5")
                return
            
            if salva_senza_analisi and testo_colloquio.strip():
                # Se c'è un colloquio da caricare, aggiorna quello esistente
                if colloquio_da_caricare:
                    colloquio_id = colloquio_da_caricare['id']
                    self._aggiorna_colloquio_senza_analisi(colloquio_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
                else:
                    self._salva_senza_analisi(paziente_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
            
            if salva_con_analisi and testo_colloquio.strip():
                # Salva testo e avvia ETL; persistenza analisi a fine ETL; SOP-003 e revisione in dashboard
                if colloquio_da_caricare:
                    colloquio_id = colloquio_da_caricare['id']
                    self._aggiorna_e_analizza_colloquio(colloquio_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
                    _clear_session_keys(KEY_COLLOQUIO_DA_CARICARE_ANALISI)
                else:
                    tipi_selezionati = []
                    if st.session_state.get(f"tipo_ptf_{form_key}", False):
                        tipi_selezionati.append("PTF")
                    if st.session_state.get(f"tipo_disfunzione_{form_key}", False):
                        tipi_selezionati.append("Disfunzione_Somatica")
                    if st.session_state.get(f"tipo_trigger_{form_key}", False):
                        tipi_selezionati.append("Trigger_Point")
                    if not tipi_selezionati:
                        tipi_selezionati = ["PTF", "Disfunzione_Somatica", "Trigger_Point"]
                    tipo_rilevazione_value = ",".join(tipi_selezionati)
                    self._salva_e_analizza(paziente_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value, tipo_rilevazione_value)
            
            if (salva_senza_analisi or salva_con_analisi) and not testo_colloquio.strip():
                st.error("❌ Il testo del colloquio è obbligatorio")
    
    def _mostra_storico_semplificato(self, paziente_id):
        """Storico semplificato solo per navigazione"""
        st.subheader("📋 Storico Colloqui")
        
        # ✅ Forza sincronizzazione: resetta data_analisi per colloqui senza analisi (solo se necessario)
        # Esegui solo se non è stato fatto di recente (cache di 60 secondi)
        sync_key = f'sync_colloqui_{paziente_id}'
        if sync_key not in st.session_state or time.time() - st.session_state.get(f'{sync_key}_time', 0) > 60:
            try:
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    # Trova colloqui con data_analisi ma senza analisi effettive
                    cursor.execute('''
                        UPDATE colloqui 
                        SET data_analisi = NULL 
                        WHERE paziente_id = ? 
                        AND data_analisi IS NOT NULL 
                        AND id NOT IN (
                            SELECT DISTINCT colloquio_id 
                            FROM analisi 
                            WHERE colloquio_id IS NOT NULL
                        )
                    ''', (paziente_id,))
                    rows_sync = cursor.rowcount
                    if rows_sync > 0:
                        conn.commit()
                        self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)
                        print(f"🔄 Sincronizzato data_analisi per {rows_sync} colloqui (rimossi riferimenti a analisi inesistenti)")
                st.session_state[sync_key] = True
                st.session_state[f'{sync_key}_time'] = time.time()
            except Exception as e:
                print(f"⚠️ Errore sincronizzazione data_analisi: {e}")
        
        # Cache per i colloqui (30 secondi) per evitare query ripetute
        cache_key = f'colloqui_{paziente_id}'
        if cache_key not in st.session_state or time.time() - st.session_state.get(f'{cache_key}_time', 0) > 30:
            with st.spinner("Caricamento colloqui..."):
                colloqui = self.colloquio_model.get_colloqui_paziente(paziente_id)
                st.session_state[cache_key] = colloqui
                st.session_state[f'{cache_key}_time'] = time.time()
        else:
            colloqui = st.session_state[cache_key]
        
        if not colloqui:
            st.info("📭 Nessun colloquio registrato")
            return
        
        st.success(f"✅ Trovati {len(colloqui)} colloqui")
        
        # Filtro semplice
        filtro = st.radio(
            "Mostra:", 
            ["Tutti", "Solo non analizzati", "Solo analizzati"],
            horizontal=True,
            key=f"filtro_storico_{paziente_id}"
        )
        
        for i, colloquio in enumerate(colloqui):
            colloquio_id = colloquio.get('id', 'N/A')
            is_analizzato = self._is_colloquio_analizzato(colloquio)
            
            # Applica filtro
            if filtro == "Solo non analizzati" and is_analizzato:
                continue
            if filtro == "Solo analizzati" and not is_analizzato:
                continue
            
            with st.container():
                col1, col2 = st.columns([3, 1])
                
                with col1:
                    stato_icona = "✅" if is_analizzato else "⏳"
                    data_display = self._get_data_display(colloquio)
                    st.write(
                        f"**{stato_icona} ID colloquio {colloquio_id} · {data_display}** - "
                        f"{colloquio.get('tipo_colloquio', 'Generico')}"
                    )
                    # Badge profilo percorso (per seduta)
                    try:
                        from core.percorso_clinico_profilo import (
                            snapshot_da_payload_colloquio,
                            deserializza_profilo_colloquio,
                            snapshot_profilo_da_analisi_row,
                        )

                        _snap_p = snapshot_da_payload_colloquio(
                            deserializza_profilo_colloquio(
                                colloquio.get("profilo_percorso_json")
                            )
                        )
                        if not _snap_p and is_analizzato and self.analisi_model:
                            _an_map = st.session_state.get(
                                f"_profilo_analisi_by_cid_{paziente_id}"
                            )
                            if not isinstance(_an_map, dict):
                                _an_map = {}
                                for _a in self.analisi_model.get_analisi_paziente(paziente_id) or []:
                                    if isinstance(_a, dict) and _a.get("colloquio_id") is not None:
                                        _an_map.setdefault(_a.get("colloquio_id"), _a)
                                st.session_state[f"_profilo_analisi_by_cid_{paziente_id}"] = _an_map
                            _snap_p = snapshot_profilo_da_analisi_row(
                                _an_map.get(colloquio_id),
                                profilo_colloquio_json=colloquio.get("profilo_percorso_json"),
                            )
                        if _snap_p and _snap_p.get("etichetta_corta"):
                            st.caption(f"Profilo: **{_snap_p['etichetta_corta']}**")
                        else:
                            st.caption("Profilo: — (da definire)")
                    except Exception:
                        pass
                    
                    # Anteprima testo
                    from core.colloquio_archivio_testi import (
                        ha_grezzo_in_attesa_verifica,
                        referto_per_ui,
                    )

                    testo = referto_per_ui(colloquio)
                    if testo:
                        anteprima = testo[:100] + "..." if len(testo) > 100 else testo
                        if ha_grezzo_in_attesa_verifica(colloquio):
                            anteprima = "⏳ Referto AI da verificare · " + anteprima
                        elif not testo:
                            anteprima = "⏳ Eseguire analisi AI per referto clinico"
                        st.caption(f"*{anteprima}*")
                
                with col2:
                    stato_text = "✅ Analizzato" if is_analizzato else "⏳ Da analizzare"
                    st.write(f"**Stato:** {stato_text}")
                    
                    # Pulsanti: Visualizza sempre disponibile, Carica per analisi solo se non analizzato
                    def _apri_visualizza_colloquio(_cid=colloquio_id) -> None:
                        """on_click: evita ghost storico+dettaglio (FINISHED_EARLY mid-list)."""
                        st.session_state[KEY_COLLOQUIO_DA_VISUALIZZARE] = _cid

                    def _carica_per_analisi(_cid=colloquio_id) -> None:
                        st.session_state[KEY_COLLOQUIO_DA_CARICARE_ANALISI] = _cid
                        st.session_state.pagina_corrente = PAGINA_NUOVO_COLLOQUIO

                    def _apri_soap_storico(_pid=paziente_id, _cid=colloquio_id) -> None:
                        """State-only (on_click): no nested st.rerun()."""
                        from reingegnerizzazione_v2.ui.dashboard_navigation import (
                            vai_a_soap_da_colloquio,
                        )
                        from reingegnerizzazione_v2.ui.dashboard_state import (
                            KEY_ANALISI_SELEZIONATA as _K_AID,
                            KEY_COLLOQUIO_DA_VISUALIZZARE_SOAP as _K_CID,
                        )

                        st.session_state.paziente_corrente = _pid
                        st.session_state["ultimo_paziente_clinica"] = _pid
                        st.session_state.pagina_corrente = PAGINA_DASHBOARD_PAZIENTE
                        vai_a_soap_da_colloquio(
                            paziente_id=_pid,
                            colloquio_id=_cid,
                            key_colloquio_da_visualizzare_soap=_K_CID,
                            key_analisi_selezionata=_K_AID,
                        )

                    if not is_analizzato:
                        # Due colonne: Visualizza e Carica per Analisi
                        col_btn1, col_btn2 = st.columns([1, 1])
                        
                        with col_btn1:
                            st.button(
                                "👁️ Visualizza",
                                key=f"visualizza_{paziente_id}_{colloquio_id}_{i}",
                                width="stretch",
                                help="Visualizza i dettagli completi del colloquio",
                                on_click=_apri_visualizza_colloquio,
                            )
                        
                        with col_btn2:
                            st.button(
                                "📝 Carica per Analisi",
                                key=f"carica_analisi_{paziente_id}_{colloquio_id}_{i}",
                                width="stretch",
                                type="primary",
                                help="Carica questo colloquio nella sezione Nuovo Colloquio per analizzarlo",
                                on_click=_carica_per_analisi,
                            )
                    else:
                        col_btn1, col_btn2 = st.columns([1, 1])
                        with col_btn1:
                            st.button(
                                "👁️ Visualizza",
                                key=f"visualizza_{paziente_id}_{colloquio_id}_{i}",
                                width="stretch",
                                help="Visualizza i dettagli completi del colloquio",
                                on_click=_apri_visualizza_colloquio,
                            )
                        with col_btn2:
                            st.button(
                                "🔬 SOAP",
                                key=f"soap_stor_{paziente_id}_{colloquio_id}_{i}",
                                width="stretch",
                                type="primary",
                                help="Apri l'analisi SOAP di questa seduta in dashboard",
                                on_click=_apri_soap_storico,
                            )
                
                if st.session_state.get("colloquio_da_eliminare") == colloquio_id:
                    st.warning("⚠️ Eliminare definitivamente questo colloquio e le analisi collegate?")
                    es1, es2 = st.columns(2)
                    with es1:
                        if st.button(
                            "✅ Conferma",
                            key=f"conf_del_stor_{paziente_id}_{colloquio_id}_{i}",
                            width="stretch",
                            type="primary",
                        ):
                            self._elimina_colloquio(colloquio_id, paziente_id)
                    with es2:
                        if st.button(
                            "❌ Annulla",
                            key=f"ann_del_stor_{paziente_id}_{colloquio_id}_{i}",
                            width="stretch",
                        ):
                            _clear_session_keys("colloquio_da_eliminare")
                            st.rerun()
                else:
                    if st.button(
                        "🗑️ Elimina colloquio",
                        key=f"del_stor_{paziente_id}_{colloquio_id}_{i}",
                        width="stretch",
                        help="Rimuove il colloquio e tutte le analisi SOAP associate",
                    ):
                        st.session_state.colloquio_da_eliminare = colloquio_id
                        st.rerun()
                
                st.markdown("---")
    
    def _mostra_box_colloquio_compatto(self, colloquio, paziente_id, index):
        """Mostra un box compatto per ogni colloquio nello storico - VERSIONE ULTIMA CORRETTA"""
        
        # Usa i dati gia forniti dalla lista colloqui (evita query DB N+1 per ogni riga).
        colloquio_completo = colloquio
        if not colloquio_completo:
            st.error(f"❌ Colloquio {colloquio['id']} non trovato")
            return
        
        # Formattazione data
        data_formattata = "Data N/D"
        ora_formattata = ""
        
        try:
            data_colloquio = colloquio_completo.get('data_colloquio')
            if data_colloquio and isinstance(data_colloquio, str) and data_colloquio.strip():
                try:
                    data_obj = datetime.strptime(data_colloquio, '%Y-%m-%d %H:%M:%S')
                    data_formattata = data_obj.strftime('%d/%m/%Y')
                    ora_formattata = data_obj.strftime('%H:%M')
                except ValueError:
                    try:
                        data_obj = datetime.strptime(data_colloquio, '%Y-%m-%d')
                        data_formattata = data_obj.strftime('%d/%m/%Y')
                    except ValueError:
                        data_formattata = data_colloquio[:10]
        except Exception:
            pass
        
        # Stato analisi; data mostrata = sempre data colloquio (data incontro) per cronologia corretta
        is_analizzato = False
        data_analisi_info = ""
        data_colloquio_display = (colloquio_completo.get('data_colloquio') or '')[:10] if colloquio_completo.get('data_colloquio') else ''
        
        data_analisi = colloquio_completo.get('data_analisi')
        if data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None':
            is_analizzato = True
            data_analisi_info = data_colloquio_display or data_analisi[:10]
        
        from core.colloquio_archivio_testi import referto_per_ui

        testo_originale = referto_per_ui(colloquio_completo)
        anteprima_testo = "📝 [Testo colloquio]"
        
        if testo_originale and isinstance(testo_originale, str) and len(testo_originale.strip()) > 30:
            testo_pulito = testo_originale.strip()
            if len(testo_pulito) > 100:
                anteprima_testo = testo_pulito[:97] + "..."
            else:
                anteprima_testo = testo_pulito
        
        # Visualizzazione
        with st.container():
            st.markdown("---")
            
            # Header
            col1, col2, col3 = st.columns([3, 2, 1])
            
            with col1:
                st.markdown(f"**📅 {data_formattata}**")
                if ora_formattata:
                    st.caption(f"⏰ {ora_formattata}")
            
            with col2:
                if is_analizzato:
                    st.success(f"✅ Analizzato")
                    if data_analisi_info:
                        st.caption(f"{data_analisi_info}")
                else:
                    st.warning("⏳ Da analizzare")
            
            with col3:
                st.markdown(f"`{colloquio_completo['id']}`")
            
            # Anteprima
            st.markdown("**Anteprima:**")
            st.info(anteprima_testo)
            
            # 🆕 CORREZIONE CRITICA: text_area con chiave UNICA
            with st.expander("🔍 Mostra testo completo", expanded=False):
                # Chiave UNICA per ogni text_area
                text_area_key = f"testo_completo_{colloquio_completo['id']}_{index}"
                st.text_area("Testo completo", 
                            value=testo_originale if testo_originale else "Nessun testo", 
                            height=150, 
                            disabled=True,
                            key=text_area_key)  # 🆕 CHIAVE UNICA AGGIUNTA
            
            # Pulsanti azione con chiavi UNICHE
            col_btn1, col_btn2, col_btn3, col_btn4 = st.columns(4)
            
            with col_btn1:
                btn_key = f"analizza_{colloquio_completo['id']}_{index}"
                if not is_analizzato:
                    if st.button("🤖 Analizza", 
                            key=btn_key,
                            help="Analizza con AI", 
                            width='stretch',
                            type="primary"):
                        self._analizza_colloquio_esistente(colloquio_completo['id'], colloquio_completo)
                else:
                    if st.button("🔄 Rianalizza", 
                            key=f"rian_{btn_key}",
                            help="Rianalizza con AI", 
                            width='stretch',
                            type="secondary"):
                        self._rianalizza_colloquio(colloquio_completo['id'], paziente_id)
            
            with col_btn2:
                if st.button("📋 Dettagli", 
                        key=f"dettagli_{colloquio_completo['id']}_{index}",
                        help="Vedi dettagli completi", 
                        width='stretch'):
                    self._mostra_dettagli_colloquio_completi(colloquio_completo, paziente_id)
            
            with col_btn3:
                if st.button("✏️ Modifica", 
                        key=f"modifica_{colloquio_completo['id']}_{index}",
                        help="Modifica colloquio", 
                        width='stretch'):
                    st.session_state.colloquio_da_modificare = colloquio_completo['id']
                    st.rerun()
            
            with col_btn4:
                if st.button("🗑️ Elimina", 
                        key=f"elimina_{colloquio_completo['id']}_{index}",
                        help="Elimina colloquio", 
                        width='stretch',
                        type="secondary"):
                    st.session_state.colloquio_da_eliminare = colloquio_completo['id']
                    st.rerun()
            
            # Gestione eliminazione
            if st.session_state.get('colloquio_da_eliminare') == colloquio_completo['id']:
                st.warning(f"⚠️ Eliminare il colloquio del {data_formattata}?")
                col_conf1, col_conf2 = st.columns(2)
                with col_conf1:
                    if st.button("✅ Conferma", 
                            key=f"conferma_{colloquio_completo['id']}_{index}",
                            width='stretch',
                            type="primary"):
                        self._elimina_colloquio(colloquio_completo['id'], paziente_id)
                with col_conf2:
                    if st.button("❌ Annulla", 
                            key=f"annulla_{colloquio_completo['id']}_{index}",
                            width='stretch'):
                        _clear_session_keys('colloquio_da_eliminare')
                        st.rerun()
    
    def _mostra_dettagli_colloquio_completi(self, colloquio, paziente_id):
        """Mostra i dettagli completi del colloquio"""
        st.markdown("---")
        st.subheader("📋 Dettagli Completi Colloquio")
        
        # Pulsante torna
        _render_torna_storico_button(width='stretch', type="secondary", key=f"torna_{colloquio['id']}")
        
        # Info
        col_info1, col_info2 = st.columns(2)
        
        with col_info1:
            st.write(f"**ID:** `{colloquio.get('id', 'N/D')}`")
            st.write(f"**Data:** {colloquio.get('data_colloquio', 'N/D')}")
            if colloquio.get('durata_minuti'):
                st.write(f"**Durata:** {colloquio['durata_minuti']} minuti")
        
        with col_info2:
            data_analisi = colloquio.get('data_analisi')
            if data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None':
                # Data mostrata = data colloquio (data incontro) per cronologia corretta
                data_mostrata = (colloquio.get('data_colloquio') or '')[:10] if colloquio.get('data_colloquio') else data_analisi[:10]
                st.success(f"**✅ Analisi completata:** {data_mostrata}")
            else:
                st.warning("**⏳ Stato:** In attesa di analisi")
            
            if colloquio.get('note_operatore'):
                st.write(f"**Note:** {colloquio['note_operatore']}")
        
        colloquio_fresco = self.colloquio_model.get_colloquio_by_id(colloquio['id']) or colloquio
        self._mostra_pannello_verifica_pulizia_colloquio(colloquio_fresco, paziente_id)
        
        # Pulsanti
        st.markdown("### Azioni")
        col_azione1, col_azione2, col_azione3 = st.columns(3)
        
        with col_azione1:
            data_analisi = colloquio.get('data_analisi')
            is_analizzato = data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None'
            
            if not is_analizzato:
                if st.button("🚀 Analizza Ora", 
                        key=f"analizza_dett_{colloquio['id']}",
                        width='stretch', 
                        type="primary"):
                    self._analizza_colloquio_esistente(colloquio['id'], colloquio)
            else:
                if st.button("🔄 Rianalizza", 
                        key=f"rianalizza_dett_{colloquio['id']}",
                        width='stretch', 
                        type="secondary"):
                    self._rianalizza_colloquio(colloquio['id'], paziente_id)
        
        with col_azione2:
            if st.button("✏️ Modifica", 
                    key=f"modifica_dett_{colloquio['id']}",
                    width='stretch', 
                    type="secondary"):
                st.session_state.colloquio_da_modificare = colloquio['id']
                st.rerun()
        
        with col_azione3:
            if st.button("← Torna", 
                    key=f"torna_fine_{colloquio['id']}",
                    width='stretch'):
                st.rerun()
    
    def _mostra_form_modifica_colloquio(self, colloquio):
        """Mostra il form per modificare un colloquio esistente"""
        st.subheader("✏️ Modifica Colloquio")
        
        if st.button("← Torna allo Storico", type="secondary", width='stretch', key="torna_storico_modifica"):
            _clear_session_keys('colloquio_da_modificare')
            _torna_a_storico_colloqui()
        
        with st.form(f"modifica_colloquio_{colloquio['id']}"):
            # Data colloquio
            data_esistente = datetime.now()
            try:
                data_colloquio = colloquio.get('data_colloquio')
                if data_colloquio and isinstance(data_colloquio, str) and data_colloquio.strip():
                    try:
                        data_esistente = datetime.strptime(data_colloquio, '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        try:
                            data_esistente = datetime.strptime(data_colloquio, '%Y-%m-%d')
                        except ValueError:
                            pass
            except Exception:
                pass
            
            nuova_data = st.date_input("📅 Data colloquio", value=data_esistente)
            nuova_ora = st.time_input("⏰ Ora colloquio", value=data_esistente.time())
            nuova_data_ora = datetime.combine(nuova_data, nuova_ora)
            
            # Testo
            testo_default = self._testo_colloquio_per_form(colloquio)
            nuovo_testo = st.text_area(
                "📝 Testo colloquio *",
                value=testo_default,
                height=300,
                key=f"modifica_testo_{colloquio['id']}"
            )
            
            # Note
            note_default = colloquio.get('note_operatore', '')
            nuove_note = st.text_area(
                "📋 Note aggiuntive",
                value=note_default,
                placeholder="Osservazioni, contesto, note organizzative…",
                height=120,
                key=f"modifica_note_{colloquio['id']}",
            )
            
            col_salva, col_annulla, col_dashboard = st.columns(3)
            with col_salva:
                if st.form_submit_button("💾 Salva Modifiche", type="primary", width='stretch'):
                    if nuovo_testo.strip():
                        self._salva_modifiche_colloquio(colloquio['id'], nuovo_testo, nuove_note, nuova_data_ora)
                    else:
                        st.error("❌ Il testo del colloquio è obbligatorio")
            
            with col_annulla:
                if st.form_submit_button("❌ Annulla Modifiche", type="secondary", width='stretch'):
                    _clear_session_keys('colloquio_da_modificare')
                    st.rerun()
            
            with col_dashboard:
                if st.form_submit_button("🏠 Torna alla Dashboard", type="secondary", width='stretch'):
                    _clear_session_keys('colloquio_da_modificare')
                    _vai_a_pagina(PAGINA_DASHBOARD_PAZIENTE)
    
    def _salva_modifiche_colloquio(self, colloquio_id, nuovo_testo, nuove_note, nuova_data):
        """Salva le modifiche a un colloquio esistente"""
        try:
            # Recupera il colloquio per ottenere paziente_id
            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            if not colloquio:
                st.error("❌ Colloquio non trovato")
                return
            
            testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                nuovo_testo,
                colloquio['paziente_id'],
                nuova_data,
                log_context="modifica",
            )
            
            self.colloquio_model.aggiorna_testo_colloquio_grezzo(colloquio_id, testo_da_salvare)
            with self.colloquio_model.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE colloqui
                    SET note_operatore = ?, data_colloquio = ?
                    WHERE id = ?
                    """,
                    (
                        nuove_note.strip() if nuove_note else None,
                        nuova_data.strftime('%Y-%m-%d %H:%M:%S'),
                        colloquio_id,
                    ),
                )
                conn.commit()

            self.colloquio_model.invalidate_colloqui_list_cache(colloquio["paziente_id"])
            
            st.success("✅ Colloquio modificato con successo!")
            _clear_session_keys('colloquio_da_modificare')
            st.rerun()
            
        except Exception as e:
            st.error(f"❌ Errore durante la modifica: {str(e)}")
    
    def _elimina_colloquio(self, colloquio_id, paziente_id):
        """Elimina un colloquio, analisi collegate e record correlati."""
        try:
            ok, err = self.colloquio_model.elimina_colloquio_e_contenuti(colloquio_id, paziente_id=paziente_id)
            if not ok:
                st.error(f"❌ {err or 'Eliminazione non riuscita'}")
                return
            if self.analisi_model:
                self.analisi_model.invalidate_cache_paziente(paziente_id)
            ck = f"colloqui_{paziente_id}"
            if ck in st.session_state:
                del st.session_state[ck]
            if f"{ck}_time" in st.session_state:
                del st.session_state[f"{ck}_time"]
            _clear_session_keys(
                "colloquio_da_eliminare",
                KEY_COLLOQUIO_DA_VISUALIZZARE,
                KEY_COLLOQUIO_DA_CARICARE_ANALISI,
            )
            st.session_state[KEY_MOSTRA_STORICO_COLLOQUI] = True
            st.success("✅ Colloquio e analisi collegate eliminati.")
            st.rerun()
        except Exception as e:
            st.error(f"❌ Errore durante l'eliminazione: {str(e)}")
    
    def _salva_senza_analisi(self, paziente_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard"):
        """Salva il colloquio senza analisi immediata"""
        try:
            from core.validators import InputValidator
            errori_validazione = InputValidator.validate_colloquio_data(
                paziente_id,
                testo_colloquio,
                data_colloquio,
            )
            if errori_validazione:
                st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                st.info("Dettagli: " + "; ".join(errori_validazione))
                return

            data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')

            with st.spinner("Salvataggio colloquio in corso..."):
                colloquio_id, n_anon = self.colloquio_model.salva_colloquio_semplificato(
                    paziente_id,
                    testo_colloquio,
                    data_colloquio_str,
                    tipo_colloquio=tipo_colloquio,
                    modalita_classificazione=modalita_classificazione,
                )

            if colloquio_id:
                self._aggiorna_note_operatore(colloquio_id, note_aggiuntive)
                self._notifica_e_reset_form_salvataggio_anonimizzato(
                    paziente_id,
                    colloquio_id=colloquio_id,
                    aggiornamento=False,
                    num_sostituzioni_anonimizzazione=n_anon,
                )
            else:
                # Fallback esplicativo: il model può rifiutare il salvataggio restituendo None.
                dettagli = InputValidator.validate_colloquio_data(paziente_id, testo_colloquio, data_colloquio)
                if dettagli:
                    st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                    st.info("Dettagli: " + "; ".join(dettagli))
                else:
                    st.error("❌ Errore nel salvataggio del colloquio")
                    st.info("Verifica che il testo contenga almeno 5 parole e riprova.")

        except Exception as e:
            st.error(f"❌ Errore nel salvataggio: {str(e)}")
    
    def _gestisci_token_fail_calm_retry(self) -> bool:
        """UI gate: calm stop after token/truncation fail + Riprendi CTA."""
        from ui.soap_token_fail_calm import (
            clear_token_fail_retry,
            get_token_fail_retry,
            render_calm_token_fail_with_retry,
        )

        payload = get_token_fail_retry()
        if not isinstance(payload, dict) or not payload.get("colloquio_id"):
            return False

        st.markdown("### 🎙️ Analisi interrotta")
        cid = payload.get("colloquio_id")

        def _on_riprendi():
            self._riprendi_analisi_da_token_fail()

        clicked = render_calm_token_fail_with_retry(
            reason=payload.get("reason"),
            dettaglio_tecnico=str(payload.get("dettaglio_tecnico") or ""),
            cta_key=f"soap_token_fail_riprendi_gate_{cid}",
            on_riprendi=_on_riprendi,
        )
        if not clicked:
            if st.button(
                "Chiudi",
                key=f"soap_token_fail_chiudi_{cid}",
                type="secondary",
            ):
                clear_token_fail_retry()
                st.rerun()
        return True

    def _gestisci_conferma_profilo_pre_analisi(self) -> bool:
        """UI gate: True se sta gestendo la conferma (la pagina non deve mostrare il form)."""
        # Prefer showing calm retry over profilo gate if a token-fail is pending.
        if self._gestisci_token_fail_calm_retry():
            return True

        from ui.profilo_conferma_analisi import (
            KEY_PROFILO_ANALISI_PENDING as _KEY_P,
            applica_scelta_a_pending,
            render_gate_conferma_profilo,
        )

        pending = st.session_state.get(KEY_PROFILO_ANALISI_PENDING) or st.session_state.get(_KEY_P)
        if not isinstance(pending, dict) or not pending.get("colloquio_id"):
            return False

        st.markdown("### 🎙️ Nuovo Colloquio — conferma profilo")
        coll = None
        cid_gate = pending.get("colloquio_id")
        if cid_gate and self.colloquio_model:
            try:
                coll = self.colloquio_model.get_colloquio_by_id(cid_gate)
            except Exception:
                coll = pending.get("colloquio")
        else:
            coll = pending.get("colloquio")
        azione = render_gate_conferma_profilo(pending, key_suffix="nc", colloquio=coll)
        if azione == "annulla":
            _clear_session_keys(KEY_PROFILO_ANALISI_PENDING, _KEY_P)
            st.info(
                "Analisi annullata. Il colloquio resta salvato: puoi riprovare da **Storico** "
                "o da **Salva e Analizza**."
            )
            return True
        if azione == "conferma":
            scelta = pending.get("_scelta_operatore") or (pending.get("proposta") or {}).get("tipo")
            pending = applica_scelta_a_pending(
                pending,
                str(scelta),
                solo_valutazione=bool(pending.get("_solo_valutazione")),
            )
            cid = pending.get("colloquio_id")
            raw = pending.get("profilo_json")
            if cid and raw and self.colloquio_model:
                self.colloquio_model.set_profilo_percorso_colloquio(cid, raw)
            st.session_state[KEY_PROFILO_ANALISI_PENDING] = pending
            self._esegui_analisi_da_pending_profilo(pending)
            return True
        return True

    def _accoda_conferma_profilo_pre_analisi(
        self,
        *,
        paziente_id,
        colloquio_id,
        testo_per_analisi,
        modalita,
        modalita_classificazione,
        tipo_rilevazione_anatomica,
        tipo_colloquio=None,
        finalizza_kwargs=None,
        extra_clear_keys=(),
        analisi_entry="salva_e_analizza",
    ):
        """Salva pending e chiede conferma profilo prima dell'AI completa."""
        from ui.profilo_conferma_analisi import proponi_profilo_pre_analisi

        coll = self.colloquio_model.get_colloquio_by_id(colloquio_id) if self.colloquio_model else None
        ha_prec = False
        try:
            n = len(self.colloquio_model.get_colloqui_paziente(paziente_id) or [])
            ha_prec = n > 1
        except Exception:
            ha_prec = bool(modalita == "evolutiva")

        proposta = proponi_profilo_pre_analisi(
            testo_per_analisi or "",
            ha_sedute_precedenti=ha_prec,
            profilo_colloquio_json=(coll or {}).get("profilo_percorso_json") if coll else None,
        )
        st.session_state[KEY_PROFILO_ANALISI_PENDING] = {
            "paziente_id": paziente_id,
            "colloquio_id": colloquio_id,
            "colloquio": coll,
            "testo_per_analisi": testo_per_analisi,
            "modalita": modalita,
            "modalita_classificazione": modalita_classificazione,
            "tipo_rilevazione_anatomica": tipo_rilevazione_anatomica,
            "tipo_colloquio": tipo_colloquio,
            "finalizza_kwargs": finalizza_kwargs or {},
            "extra_clear_keys": list(extra_clear_keys or ()),
            "analisi_entry": analisi_entry,
            "proposta": proposta,
            "solo_valutazione": bool(proposta.get("solo_valutazione")),
        }
        try:
            _set_analisi_in_corso(False)
        except Exception:
            pass
        st.rerun()

    def _esegui_analisi_da_pending_profilo(self, pending: dict):
        """Dopo conferma profilo: lancia analisi AI e finalizza."""
        paziente_id = pending.get("paziente_id")
        colloquio_id = pending.get("colloquio_id")
        testo_per_analisi = pending.get("testo_per_analisi") or ""
        modalita = pending.get("modalita") or "intelligente"
        modalita_classificazione = pending.get("modalita_classificazione") or "standard"
        tipo_rilevazione_anatomica = pending.get("tipo_rilevazione_anatomica") or (
            "PTF,Disfunzione_Somatica,Trigger_Point"
        )
        tipo_colloquio = pending.get("tipo_colloquio")
        finalizza_kwargs = dict(pending.get("finalizza_kwargs") or {})
        extra_clear = tuple(pending.get("extra_clear_keys") or ())
        entry = pending.get("analisi_entry") or "salva_e_analizza"

        _clear_session_keys(KEY_PROFILO_ANALISI_PENDING)
        begin_analysis_status("🤖 Avvio analisi AI (profilo confermato)…")
        _set_analisi_in_corso(True)
        try:
            set_analysis_status("🤖 Analisi AI in corso…", level="info")
            kwargs = dict(
                analysis_service=self.analysis_service,
                testo_colloquio=testo_per_analisi,
                paziente_id=paziente_id,
                modalita=modalita,
                colloquio_id=colloquio_id,
                modalita_classificazione=modalita_classificazione,
                tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                solo_valutazione=bool(pending.get("solo_valutazione")),
            )
            if tipo_colloquio is not None:
                kwargs["tipo_colloquio"] = tipo_colloquio
            risultati, errore_ui = _esegui_analisi_colloquio_v2(**kwargs)
            if errore_ui:
                st.error(errore_ui)
                if entry == "esistente":
                    _render_torna_storico_button(key=f"torna_storico_no_api_prof_{colloquio_id}")
                else:
                    st.info(MSG_INFO_SALVATO_SENZA_ANALISI)
                _set_analisi_in_corso(False)
                return
            if risultati and risultati.get("successo") and risultati.get("analisi_soap"):
                try:
                    from ui.soap_token_fail_calm import clear_token_fail_retry

                    clear_token_fail_retry()
                except Exception:
                    pass
                if not finalizza_kwargs:
                    finalizza_kwargs = {
                        "messaggio": MSG_ANALISI_OK_DASHBOARD,
                        "paziente_id": paziente_id,
                        "colloquio_id": colloquio_id,
                        "reset_analisi_flag": True,
                        "clear_form_state": True,
                        "vai_dashboard": True,
                    }
                self._persisti_analisi_post_ai_e_finalizza(
                    colloquio_id=colloquio_id,
                    paziente_id=paziente_id,
                    risultati=risultati,
                    finalizza_kwargs=finalizza_kwargs,
                    extra_clear_keys=extra_clear,
                )
            else:
                # Token/truncation HARD FAIL → calm stop + Riprendi (no scary dump).
                try:
                    from core.soap_token_fail_calm import is_token_fail_calm_case

                    _soap_f = (risultati or {}).get("analisi_soap")
                    _err_f = (risultati or {}).get("errori")
                    _is_calm = is_token_fail_calm_case(soap=_soap_f, errori=_err_f)
                except Exception:
                    _is_calm = False
                if _is_calm:
                    self._store_and_bind_token_fail_retry(
                        pending, risultati=risultati or {}
                    )
                    _set_analisi_in_corso(False)
                    # Rerun → gate shows single calm stop + Riprendi CTA.
                    st.rerun()
                elif entry == "esistente":
                    st.error(MSG_ERR_ANALISI_COLLOQUIO)
                    st.info(MSG_WARN_VERIFICA_TESTO_E_API)
                    _render_torna_storico_button(key=f"torna_storico_errore_prof_{colloquio_id}")
                else:
                    self._mostra_errore_analisi(
                        risultati or {},
                        warning_text=MSG_WARN_SALVATO_ANALISI_NON_COMPLETATA,
                        reset_analisi_flag=True,
                    )
        except Exception as analisi_error:
            try:
                from core.soap_token_fail_calm import is_token_fail_calm_case

                _exc_calm = is_token_fail_calm_case(str(analisi_error))
            except Exception:
                _exc_calm = False
            if _exc_calm:
                self._store_and_bind_token_fail_retry(
                    pending, err=analisi_error
                )
                _set_analisi_in_corso(False)
                st.rerun()
            else:
                _mostra_errore_analisi_con_traceback_v2(analisi_error)
                if entry == "esistente":
                    _render_torna_storico_button(
                        key=f"torna_storico_eccezione_prof_{colloquio_id}"
                    )
                _set_analisi_in_corso(False)
        finally:
            end_analysis_status()

    def _salva_e_analizza(self, paziente_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point"):
        """
        Salva/aggiorna colloquio e analizza
        ✅ CORREZIONE: Evita salvataggi duplicati e assicura che l'analisi venga eseguita subito
        
        Args:
            tipo_colloquio: "Colloquio Clinico Completo" (unificato - gestisce anamnesi + valutazione palpatoria)
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
            tipo_rilevazione_anatomica: "PTF", "Disfunzione_Somatica", o "Trigger_Point"
        """
        
        # 🔒 BLOCCO ACCESSO AI: Verifica stato legale (eccezione per admin)
        user_id = st.session_state.user.get('user_id')
        user_role = st.session_state.user.get('ruolo')
        
        # Gli admin bypassano il controllo documentazione legale
        if user_role == 'admin':
            # Admin può sempre usare l'AI senza restrizioni
            pass
        elif user_id:
            from core.auth import AuthManager
            auth_manager = AuthManager(self.colloquio_model.db)
            auth_manager.allinea_stato_legale_se_segretaria(user_id)
            
            # 🔒 Verifica Fase 2 abilitata globalmente
            fase_2_globale = auth_manager.get_fase_2_globale()
            user_fase = auth_manager.get_user_fase_progetto(user_id)
            
            # Se utente è in Fase 2 ma Fase 2 non è abilitata globalmente:
            # consentito solo su pazienti sintetici (esercitazione).
            from core.clinical_intake_gate import paziente_dati_sintetici
            from models.pazienti import PazienteModel

            _pz_ai = None
            try:
                _pz_ai = PazienteModel(self.colloquio_model.db).get_paziente_by_id(paziente_id)
            except Exception:
                _pz_ai = None
            _is_sintetico = paziente_dati_sintetici(_pz_ai)

            if user_fase == 'Fase 2' and not fase_2_globale and not _is_sintetico:
                st.error("❌ **Fase 2 non ancora abilitata**")
                st.warning("""
                ⚠️ **Fase 2 (Studio di Validazione Clinica) non è ancora stata abilitata dall'amministratore**
                
                Puoi esercitarti solo su pazienti marcati come **dati inventati**.
                """)
                return
            
            # ✅ FASE 1 vs FASE 2: Logica diversa per documentazione
            # Fase 1: NDA + Contratto + dichiarazione collaborazione (dati sintetici, no GDPR)
            # Fase 2: NDA + Contratto + Nomina + Integrazione registro (dati reali, serve GDPR)
            
            if user_fase == 'Fase 1':
                # ✅ FASE 1: NDA + Contratto + dichiarazione collaborazione (firma)
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                
                if not documenti_ok:
                    st.error("❌ **Accesso all'AI bloccato**")
                    st.warning(f"""
                    ⚠️ **Documentazione Fase 1 incompleta**
                    
                    Per utilizzare le funzionalità di analisi AI in **Fase 1 (Sandbox)** con dati sintetici, è necessario completare e far approvare:
                    1. **Contratto Co-Sviluppo** (sezione "Contratto e GDPR")
                    2. **NDA** (Accordo di Riservatezza)
                    3. **Dichiarazione di collaborazione al progetto** (checkbox + firma nome e cognome, stessa sezione)
                    
                    **Documenti mancanti:**
                    - {chr(10).join([f"• {doc}" for doc in documenti_mancanti])}
                    
                    Una volta caricati e approvati dall'amministratore, l'accesso all'AI sarà automaticamente abilitato.
                    
                    **Nota:** In Fase 1 non è richiesta la Nomina a Responsabile del Trattamento (serve solo per Fase 2 con dati reali).
                    """)
                    # Determina il nome corretto della pagina in base al ruolo
                    nome_pagina = "👤 Il Mio Profilo" if user_role in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    st.info(f"📍 Vai alla sezione **{nome_pagina}** → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
                else:
                    # ✅ FASE 1: Documenti approvati - aggiorna automaticamente user_status_legale se non è già Approved
                    user_status_legale = auth_manager.get_user_status_legale(user_id)
                    if user_status_legale != 'Approved':
                        # Aggiorna automaticamente lo stato legale per Fase 1
                        auth_manager._aggiorna_user_status_legale_fase1(user_id)
                        # Rileggi lo stato dopo l'aggiornamento
                        user_status_legale = auth_manager.get_user_status_legale(user_id)
                    
                    # ✅ FASE 1: Ricarica API key nel session_state se è configurata nel database
                    # Questo assicura che l'API key sia disponibile immediatamente dopo l'approvazione documenti
                    if st.session_state.get('user'):
                        api_key_salvata = auth_manager.get_api_key_utente(user_id)
                        if api_key_salvata:
                            st.session_state.api_key = api_key_salvata
                            st.session_state.user['api_key_saved'] = api_key_salvata
                            # ✅ Invalida cache API key nella sidebar per forzare refresh
                            _clear_session_keys('api_key_configured_cache')
            
            elif user_fase == 'Fase 2':
                user_status_legale = auth_manager.get_user_status_legale(user_id)
                
                if user_status_legale != 'Approved' and not _is_sintetico:
                    st.error("❌ **Accesso all'AI bloccato**")
                    st.warning("""
                    ⚠️ **Documentazione Fase 2 incompleta**
                    
                    Per l'AI su **partecipanti reali** completa e fai approvare Contratto, NDA, Nomina e Integrazione Art. 30.
                    I casi **dati inventati** restano utilizzabili per esercitazione.
                    """)
                    nome_pagina = "👤 Il Mio Profilo" if user_role in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    st.info(f"📍 Vai alla sezione **{nome_pagina}** → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
            
            if not _check_precondizioni_salva_e_analizza_v2(
                user_role=user_role,
                user_fase=user_fase,
                paziente_id=paziente_id,
                db=self.colloquio_model.db,
            ):
                return
        """
        Salva/aggiorna colloquio e analizza
        ✅ CORREZIONE: Evita salvataggi duplicati e assicura che l'analisi venga eseguita subito
        """
        from core.validators import InputValidator
        errori_validazione = InputValidator.validate_colloquio_data(
            paziente_id,
            testo_colloquio,
            data_colloquio,
        )
        if errori_validazione:
            st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
            st.info("Dettagli: " + "; ".join(errori_validazione))
            return

        # ✅ Imposta flag per evitare esecuzioni duplicate
        _set_analisi_in_corso(True)
        
        try:
            with st.spinner("Salvataggio e analisi in corso..."):
                begin_analysis_status("Salvataggio colloquio…")
                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                # ✅ Verifica se esiste già un colloquio recente con lo stesso testo per evitare duplicati
                colloqui_recenti = self.colloquio_model.get_colloqui_paziente(paziente_id)
                colloquio_esistente_recente = _trova_colloquio_recente_duplicato_v2(
                    colloqui_recenti=colloqui_recenti,
                    testo_colloquio=testo_colloquio,
                )
                
                # ✅ Se esiste già un colloquio recente, usa quello invece di crearne uno nuovo
                if colloquio_esistente_recente:
                    colloquio_id_attuale = colloquio_esistente_recente['id']
                    # Usa la data del colloquio come riferimento
                    try:
                        data_riferimento = datetime.strptime(data_colloquio_str, '%Y-%m-%d %H:%M:%S')
                    except Exception:
                        data_riferimento = datetime.now()
                    testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                        testo_colloquio,
                        paziente_id,
                        data_riferimento,
                        log_context="aggiornamento",
                    )
                    
                    self.colloquio_model.aggiorna_testo_colloquio_grezzo(
                        colloquio_id_attuale, testo_da_salvare
                    )
                    with self.colloquio_model.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            """
                            UPDATE colloqui
                            SET data_colloquio = ?, note_operatore = ?, tipo_colloquio = ?,
                                modalita_classificazione = ?, tipo_rilevazione_anatomica = ?
                            WHERE id = ?
                            """,
                            (
                                data_colloquio_str,
                                note_aggiuntive.strip() if note_aggiuntive else None,
                                tipo_colloquio,
                                modalita_classificazione,
                                tipo_rilevazione_anatomica,
                                colloquio_id_attuale,
                            ),
                        )
                        conn.commit()
                    self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)
                    set_analysis_status(
                        f"📝 Colloquio esistente aggiornato (ID {colloquio_id_attuale})",
                        level="info",
                    )
                    
                    # Recupera modalità dal colloquio esistente (potrebbe essere diversa)
                    colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id_attuale)
                    modalita_classificazione = colloquio_aggiornato.get('modalita_classificazione', 'standard') if colloquio_aggiornato else modalita_classificazione
                else:
                    # Crea un nuovo colloquio
                    colloquio_id_attuale, _ = self.colloquio_model.salva_colloquio_semplificato(
                        paziente_id, 
                        testo_colloquio,
                        data_colloquio_str,
                        tipo_colloquio=tipo_colloquio,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica  # 🆕 Salva tipo rilevazione anatomica
                    )
                    
                    if not colloquio_id_attuale:
                        dettagli = InputValidator.validate_colloquio_data(paziente_id, testo_colloquio, data_colloquio)
                        if dettagli:
                            st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                            st.info("Dettagli: " + "; ".join(dettagli))
                        else:
                            st.error("❌ Errore nel salvataggio del colloquio")
                            st.info("Verifica che il testo contenga almeno 5 parole e riprova.")
                        _set_analisi_in_corso(False)
                        return

                    self._aggiorna_note_operatore(colloquio_id_attuale, note_aggiuntive)
                    
                    set_analysis_status(
                        f"✅ Colloquio salvato (ID {colloquio_id_attuale})",
                        level="success",
                    )

                set_analysis_status("🤖 Avvio analisi AI…", level="info")
                
                try:
                    # ✅ Determina la modalità: "intelligente" per primo colloquio, "evolutiva" per successivi
                    # Riusa la lista già caricata sopra, evitando una query ridondante.
                    num_colloqui = len(colloqui_recenti)
                    # Se abbiamo appena creato un nuovo colloquio, adegua il conteggio.
                    if not colloquio_esistente_recente:
                        num_colloqui += 1
                    modalita = _decidi_modalita_analisi_da_num_colloqui_v2(num_colloqui)
                    
                    # 🔒 Stesso testo persistito (anonimizzato) verso Gemini — non il testo grezzo del form
                    colloquio_per_analisi = self.colloquio_model.get_colloquio_by_id(colloquio_id_attuale)
                    if not colloquio_per_analisi:
                        st.error("❌ Impossibile recuperare il colloquio per l'analisi AI.")
                        _set_analisi_in_corso(False)
                        return
                    from core.colloquio_archivio_testi import grezzo_per_pipeline_ai

                    testo_db = grezzo_per_pipeline_ai(colloquio_per_analisi)
                    if not testo_db:
                        st.error("❌ Il colloquio non contiene testo da analizzare.")
                        _set_analisi_in_corso(False)
                        return
                    testo_per_analisi = self._compose_testo_per_analisi(testo_db, note_aggiuntive)
                    
                    self._accoda_conferma_profilo_pre_analisi(
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id_attuale,
                        testo_per_analisi=testo_per_analisi,
                        modalita=modalita,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                        tipo_colloquio=tipo_colloquio,
                        finalizza_kwargs={
                            "messaggio": MSG_ANALISI_OK_DASHBOARD,
                            "paziente_id": paziente_id,
                            "colloquio_id": colloquio_id_attuale,
                            "reset_analisi_flag": True,
                            "clear_form_state": True,
                            "vai_dashboard": True,
                        },
                        analisi_entry="salva_e_analizza",
                    )
                    return
                        
                except Exception as analisi_error:
                    _mostra_errore_analisi_con_traceback_v2(
                        analisi_error,
                        info_message=MSG_INFO_SALVATO_SENZA_ANALISI_STORICO,
                        reset_analisi_flag=True,
                        set_analisi_in_corso=_set_analisi_in_corso,
                    )
                
        except Exception as e:
            st.error(f"❌ Errore nel salvataggio: {str(e)}")
            _set_analisi_in_corso(False)
        finally:
            end_analysis_status()

    def _mostra_risultati_immediati(self, risultati):
        """Mostra risultati immediati dell'analisi"""
        if risultati['red_flags']:
            st.warning(f"🚨 Trovate {len(risultati['red_flags'])} red flags")
        
        if risultati['codici_icd']:
            st.info(f"🏷️ Identificati {len(risultati['codici_icd'])} codici ICD/ICF")
        
        if risultati['score_complessita']:
            score = risultati['score_complessita'].get('score_totale', 0)
            st.metric("📊 Score Complessità Clinica", f"{score}/100")
    
    def _analizza_colloquio_esistente(self, colloquio_id, colloquio):
        """
        Analizza un colloquio già esistente (non ancora analizzato)
        """
        from core.colloquio_archivio_testi import grezzo_per_pipeline_ai

        paziente_id = colloquio['paziente_id']
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) or colloquio
        testo_colloquio = grezzo_per_pipeline_ai(colloquio)
        
        if not testo_colloquio or not testo_colloquio.strip():
            st.error("❌ Il colloquio non ha testo da analizzare")
            _clear_session_keys('colloquio_da_analizzare')
            st.rerun()
            return
        
        st.caption("🤖 **Analisi Colloquio**")
        st.info(f"**Paziente ID:** {paziente_id} | **Data colloquio:** {self._get_data_display(colloquio)}")
        _render_gemini_model_selectbox_v2()

        with st.spinner("Analisi AI in corso... Questo potrebbe richiedere alcuni secondi..."):
            begin_analysis_status("🤖 Avvio analisi AI…")
            try:
                # Recupera modalità classificazione e tipo rilevazione dal colloquio (per modalità Sportiva OSIICS)
                modalita_classificazione = colloquio.get('modalita_classificazione', 'standard')
                tipo_colloquio = colloquio.get('tipo_colloquio', 'Colloquio Clinico Completo')
                tipo_rilevazione_anatomica = _normalizza_tipo_rilevazione_anatomica_v2(
                    colloquio.get('tipo_rilevazione_anatomica')
                )
                testo_per_analisi = self._compose_testo_per_analisi(
                    testo_colloquio,
                    colloquio.get("note_operatore"),
                )

                modalita = _decidi_modalita_analisi_per_paziente_v2(
                    self.colloquio_model.db if self.colloquio_model else None,
                    paziente_id,
                    colloquio_id,
                )

                self._accoda_conferma_profilo_pre_analisi(
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                    testo_per_analisi=testo_per_analisi,
                    modalita=modalita,
                    modalita_classificazione=modalita_classificazione,
                    tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    tipo_colloquio=tipo_colloquio,
                    finalizza_kwargs={
                        "messaggio": MSG_ANALISI_OK_DASHBOARD,
                        "paziente_id": paziente_id,
                        "colloquio_id": colloquio_id,
                        "reset_analisi_flag": True,
                        "vai_dashboard": True,
                    },
                    analisi_entry="esistente",
                )
                return
                    
            except Exception as analisi_error:
                _mostra_errore_analisi_con_traceback_v2(analisi_error)
                _render_torna_storico_button(key=f"torna_storico_eccezione_{colloquio_id}")
            finally:
                end_analysis_status()

    def _rianalizza_colloquio(self, colloquio_id, paziente_id):
        """Rianalizza un colloquio già analizzato (ricarica dati e rilancia analisi con modalità corretta)."""
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) if self.colloquio_model else None
        if not colloquio:
            st.error("❌ Colloquio non trovato")
            return
        self._analizza_colloquio_esistente(colloquio_id, colloquio)
    
    def _aggiorna_colloquio_senza_analisi(self, colloquio_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica=None):
        """Aggiorna un colloquio esistente senza analisi"""
        try:
            data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')

            with st.spinner("Aggiornamento colloquio in corso..."):
                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                testo_da_salvare, n_anon = self._anonimizza_testo_colloquio(
                    testo_colloquio,
                    paziente_id,
                    data_colloquio,
                    log_context="aggiornamento",
                )

                # Recupera tipo_rilevazione_anatomica dal colloquio esistente o usa quello passato
                colloquio_esistente = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                tipo_rilevazione_anatomica_finale = tipo_rilevazione_anatomica if tipo_rilevazione_anatomica else (colloquio_esistente.get('tipo_rilevazione_anatomica', 'PTF,Disfunzione_Somatica,Trigger_Point') if colloquio_esistente else 'PTF,Disfunzione_Somatica,Trigger_Point')

                self.colloquio_model.aggiorna_testo_colloquio_grezzo(colloquio_id, testo_da_salvare)
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        UPDATE colloqui
                        SET data_colloquio = ?, note_operatore = ?,
                            modalita_classificazione = ?, tipo_rilevazione_anatomica = ?
                        WHERE id = ?
                        """,
                        (
                            data_colloquio_str,
                            note_aggiuntive.strip() if note_aggiuntive else None,
                            modalita_classificazione,
                            tipo_rilevazione_anatomica_finale,
                            colloquio_id,
                        ),
                    )
                    conn.commit()

                if paziente_id:
                    self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)

            self._notifica_e_reset_form_salvataggio_anonimizzato(
                paziente_id,
                colloquio_id=colloquio_id,
                aggiornamento=True,
                num_sostituzioni_anonimizzazione=n_anon,
            )

        except Exception as e:
            st.error(f"❌ Errore nell'aggiornamento: {str(e)}")
    
    def _aggiorna_e_analizza_colloquio(self, colloquio_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point"):
        """Aggiorna un colloquio esistente e lo analizza"""
        with st.spinner("Aggiornamento e analisi in corso..."):
            begin_analysis_status("Aggiornamento colloquio…")
            try:
                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                    testo_colloquio,
                    paziente_id,
                    data_colloquio,
                    log_context="aggiornamento",
                )
                
                self.colloquio_model.aggiorna_testo_colloquio_grezzo(colloquio_id, testo_da_salvare)
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        UPDATE colloqui
                        SET data_colloquio = ?, note_operatore = ?, modalita_classificazione = ?
                        WHERE id = ?
                        """,
                        (
                            data_colloquio_str,
                            note_aggiuntive.strip() if note_aggiuntive else None,
                            modalita_classificazione,
                            colloquio_id,
                        ),
                    )
                    conn.commit()

                if paziente_id:
                    self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)
                
                set_analysis_status(
                    f"✅ Colloquio aggiornato",
                    level="success",
                )

                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                if not paziente_id:
                    st.error("❌ Impossibile recuperare il paziente associato al colloquio.")
                    end_analysis_status()
                    return

                set_analysis_status("🤖 Avvio analisi AI…", level="info")
                
                try:
                    # 🔒 Stesso testo appena salvato (anonimizzato) verso Gemini — non il testo grezzo del form
                    testo_per_analisi = self._compose_testo_per_analisi(testo_da_salvare, note_aggiuntive)
                    
                    # Recupera modalità classificazione e tipo rilevazione anatomica dal colloquio
                    colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                    modalita_classificazione = colloquio_aggiornato.get('modalita_classificazione', 'standard') if colloquio_aggiornato else 'standard'
                    tipo_rilevazione_anatomica = _normalizza_tipo_rilevazione_anatomica_v2(
                        colloquio_aggiornato.get('tipo_rilevazione_anatomica') if colloquio_aggiornato else None
                    )

                    modalita = _decidi_modalita_analisi_per_paziente_v2(
                        self.colloquio_model.db if self.colloquio_model else None,
                        paziente_id,
                        colloquio_id,
                    )
                    
                    self._accoda_conferma_profilo_pre_analisi(
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id,
                        testo_per_analisi=testo_per_analisi,
                        modalita=modalita,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                        finalizza_kwargs={
                            "messaggio": MSG_ANALISI_OK_GENERIC,
                            "paziente_id": paziente_id,
                            "colloquio_id": colloquio_id,
                            "reset_analisi_flag": True,
                            "clear_form_state": True,
                            "clear_colloquio_caricato": True,
                            "vai_dashboard": True,
                            "balloons": True,
                        },
                        extra_clear_keys=(KEY_COLLOQUIO_DA_CARICARE_ANALISI,),
                        analisi_entry="aggiorna_e_analizza",
                    )
                    return
                        
                except Exception as analisi_error:
                    _mostra_errore_analisi_con_traceback_v2(
                        analisi_error,
                        info_message=MSG_INFO_AGGIORNATO_SENZA_ANALISI_STORICO,
                    )
                    # ✅ Non fare rerun qui, lascia che l'utente veda l'errore
                    
            except Exception as e:
                st.error(f"❌ Errore nell'aggiornamento: {str(e)}")
            finally:
                end_analysis_status()

    def _mostra_dettaglio_colloquio(self, colloquio):
        """Visualizza i dettagli completi di un colloquio (sola lettura)"""
        colloquio_id = colloquio['id']
        paziente_id = colloquio['paziente_id']
        
        st.caption("👁️ **Dettaglio Colloquio**")
        
        # Pulsante per tornare indietro
        _render_torna_storico_button(key=f"torna_{colloquio_id}")
        
        st.subheader(f"ID colloquio {colloquio_id}")
        
        # Informazioni sul colloquio
        col_info1, col_info2, col_info3 = st.columns(3)
        
        with col_info1:
            st.info(f"**Paziente:** {paziente_id}")
            st.info(f"**Tipo colloquio:** {colloquio.get('tipo_colloquio', 'Generico')}")
            st.info(f"**ID colloquio:** {colloquio_id}")
        
        with col_info2:
            is_analizzato = self._is_colloquio_analizzato(colloquio)
            stato_text = "✅ **Analizzato**" if is_analizzato else "⏳ **Da analizzare**"
            st.info(stato_text)
            
            # Data colloquio
            data_display = self._get_data_display(colloquio)
            st.info(f"**Data:** {data_display}")
        
        with col_info3:
            if is_analizzato and colloquio.get('data_analisi'):
                try:
                    data_analisi = self.colloquio_model.formatta_data_per_visualizzazione(colloquio['data_analisi'])
                    st.info(f"**Analizzato il:** {data_analisi}")
                except Exception:
                    st.info(f"**Analizzato il:** {colloquio.get('data_analisi', 'N/A')}")
        
        st.markdown("---")
        
        colloquio_fresco = self.colloquio_model.get_colloquio_by_id(colloquio_id) or colloquio
        self._mostra_pannello_verifica_pulizia_colloquio(colloquio_fresco, paziente_id)
        
        # Note aggiuntive
        note = colloquio.get('note_operatore', '')
        if note:
            st.subheader("📋 Note Aggiuntive")
            st.text_area(
                "Note:",
                value=note,
                height=100,
                disabled=True,
                key=f"note_readonly_{colloquio_id}",
                label_visibility="collapsed"
            )
        
        # ✅ SEMPLIFICATO: Pulsante per vedere analisi SOAP nella dashboard
        if is_analizzato:
            st.markdown("---")
            if st.button(
                "🔬 Vedi Analisi SOAP nella Dashboard",
                type="primary",
                width='stretch',
                key=f"vedi_soap_{colloquio_id}",
                help="Apri la dashboard del paziente per vedere l'analisi SOAP completa di questo colloquio"
            ):
                # ✅ CORREZIONE: Imposta il paziente corrente e salva il colloquio_id specifico
                _naviga_dashboard_paziente(
                    paziente_id,
                    colloquio_soap_id=colloquio_id,
                )
        
        st.markdown("---")
        st.subheader("🗑️ Elimina colloquio")
        st.caption(
            "Rimuove definitivamente questo colloquio e tutte le analisi SOAP collegate. Operazione irreversibile."
        )
        if st.session_state.get("colloquio_da_eliminare") == colloquio_id:
            st.error("⚠️ Confermare eliminazione definitiva di questo colloquio e delle analisi associate?")
            ed1, ed2 = st.columns(2)
            with ed1:
                if st.button(
                    "✅ Conferma eliminazione",
                    type="primary",
                    key=f"conf_del_det_{colloquio_id}",
                    width="stretch",
                ):
                    self._elimina_colloquio(colloquio_id, paziente_id)
            with ed2:
                if st.button(
                    "❌ Annulla",
                    key=f"ann_del_det_{colloquio_id}",
                    width="stretch",
                ):
                    _clear_session_keys("colloquio_da_eliminare")
                    st.rerun()
        else:
            if st.button(
                "🗑️ Elimina questo colloquio",
                type="secondary",
                key=f"btn_del_det_{colloquio_id}",
                width="stretch",
            ):
                st.session_state.colloquio_da_eliminare = colloquio_id
                st.rerun()
    
    def _is_colloquio_analizzato(self, colloquio):
        """Determina se un colloquio è stato analizzato"""
        colloquio_id = colloquio.get('id')
        
        # ✅ CONTROLLO PRINCIPALE: data_analisi (più affidabile)
        data_analisi = colloquio.get('data_analisi')
        if data_analisi is not None:
            if isinstance(data_analisi, str):
                trimmed = data_analisi.strip()
                # Se è una stringa vuota, NULL, o 'null', consideralo non analizzato
                if trimmed and trimmed.lower() not in ['null', 'none', '']:
                    return True
            elif data_analisi:  # Se è un valore non-None e non-stringa (es. datetime)
                return True
        
        # ✅ CONTROLLO SECONDARIO: tabella analisi (solo se data_analisi è NULL/vuoto)
        # Questo serve come fallback per colloqui vecchi che potrebbero non avere data_analisi
        # MA: se data_analisi è NULL, significa che l'analisi è stata cancellata, quindi non è analizzato
        if colloquio_id and self.analisi_model:
            try:
                # ✅ Ricarica il colloquio dal DB per avere dati aggiornati
                colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                if colloquio_aggiornato:
                    data_analisi_aggiornata = colloquio_aggiornato.get('data_analisi')
                    if data_analisi_aggiornata is not None:
                        if isinstance(data_analisi_aggiornata, str):
                            trimmed = data_analisi_aggiornata.strip()
                            if trimmed and trimmed.lower() not in ['null', 'none', '']:
                                return True
                        elif data_analisi_aggiornata:
                            return True
                
                # Se data_analisi è NULL anche nel DB, controlla se ci sono analisi (per compatibilità con dati vecchi)
                analisi_esistente = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id)
                # ✅ Se restituisce una lista, controlla se è vuota
                if isinstance(analisi_esistente, list):
                    if len(analisi_esistente) > 0:
                        # ⚠️ Se ci sono analisi ma data_analisi è NULL, c'è un'inconsistenza
                        # In questo caso, resettiamo data_analisi per sincronizzare
                        print(f"⚠️ Inconsistenza rilevata: colloquio {colloquio_id} ha analisi ma data_analisi è NULL")
                        return True
                elif analisi_esistente:  # Se è un dict o altro valore truthy
                    print(f"⚠️ Inconsistenza rilevata: colloquio {colloquio_id} ha analisi ma data_analisi è NULL")
                    return True
            except Exception as e:
                print(f"⚠️ Errore nel controllo analisi per colloquio {colloquio_id}: {e}")
                pass
        
        return False
    
    def _get_data_display(self, colloquio):
        """Ottiene la data da visualizzare per un colloquio"""
        try:
            data_colloquio = colloquio.get('data_colloquio')
            if data_colloquio:
                if isinstance(data_colloquio, str) and len(data_colloquio) == 10:
                    data_colloquio = f"{data_colloquio} 00:00:00"
                return self.colloquio_model.formatta_data_per_visualizzazione(data_colloquio)
            
            data_creazione = colloquio.get('data_creazione')
            if data_creazione:
                return f"📅 {self.colloquio_model.formatta_data_per_visualizzazione(data_creazione)}"
            
            return "Data non disponibile"
            
        except Exception as e:
            print(f"⚠️ Errore formattazione data: {e}")
            return "Data N/D"

# AGGIUNGI QUESTA CLASSE PER COMPATIBILITÀ
class PaginaColloquiVecchia:
    """Vecchia pagina colloqui - mantenuta per compatibilità"""
    
    def __init__(self, colloquio_model):
        self.colloquio_model = colloquio_model
    
    def mostra(self, paziente_id):
        """Reindirizza al flusso unificato (storico in Nuovo Colloquio)."""
        st.info("🔄 I colloqui si gestiscono da **🎙️ Nuovo Colloquio** (storico e modifiche). Reindirizzamento…")
        _vai_a_pagina(PAGINA_NUOVO_COLLOQUIO)