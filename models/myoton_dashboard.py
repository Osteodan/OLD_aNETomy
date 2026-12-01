# myoton_dashboard.py
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime


def _norm_data_sessione(val) -> str:
    """Chiave sessione stabile (YYYY-MM-DD) per confronti tra SQLite/date/str."""
    if val is None:
        return ""
    s = str(val).strip()
    if len(s) >= 10:
        return s[:10]
    return s


class MyotonDashboard:
    """Dashboard per l'analisi MyotonPRO - Versione Semplificata"""
    
    def __init__(self, db_manager, anatomical_network):
        self.db = db_manager
        self.anatomical_network = anatomical_network
        self.myoton_model = self._initialize_myoton_model(db_manager)
    
    def _initialize_myoton_model(self, db_manager):
        """Inizializza MyotonModel"""
        try:
            from models.myoton_model import MyotonModel
            return MyotonModel(db_manager)
        except ImportError as e:
            print(f"❌ MyotonModel non disponibile: {e}")
            return None
        except Exception as e:
            print(f"❌ Errore inizializzazione MyotonModel: {e}")
            return None
    
    def show_dashboard(self, paziente_id, paziente_nome, misurazioni=None, compact=False):
        """Mostra la dashboard MyotonPRO semplificata.

        Se `misurazioni` è fornito (es. dalla tab Analisi), viene riusato così com'è
        evitando un secondo caricamento con limite diverso o modello separato.
        `compact=True`: niente titolo principale (da usare dentro altre tab Streamlit).
        """
        pk = str(paziente_id)

        try:
            if compact:
                st.subheader("🧠 Diffusione sulla rete e andamento temporale")
            else:
                st.header(f"📊 MyotonPRO Analysis - {paziente_nome}")

            if misurazioni is not None:
                misurazioni = list(misurazioni)
            elif self.myoton_model and hasattr(self.myoton_model, "get_misurazioni_paziente"):
                misurazioni = self.myoton_model.get_misurazioni_paziente(
                    paziente_id, limit=5000
                )
            else:
                misurazioni = []

            # Solo 2 tab utili
            tab1, tab2 = st.tabs(
                [
                    "📈 Analisi Diffusione",
                    "📊 Analisi Temporale",
                ]
            )
            
            with tab1:
                self._show_diffusion_analysis(pk, misurazioni)

            with tab2:
                self._show_temporal_analysis(pk, misurazioni)
                
        except Exception as e:
            st.error(f"❌ Errore in MyotonDashboard: {str(e)}")
    
    def _show_diffusion_analysis(self, paziente_key, misurazioni):
        """Analisi diffusione MyotonPRO"""

        if not misurazioni:
            st.info("📭 Nessun dato Myoton disponibile")
            st.info(
                "💡 Importa i dati nella tab **📤 Importa Dati**; la tab **📊 Analisi Dati** "
                "legge automaticamente gli stessi record dal database per questo paziente."
            )
            return

        st.subheader("📈 Analisi Diffusione MyotonPRO")

        with st.expander("ℹ️ Nota sul modello di diffusione", expanded=False):
            st.markdown(
                """
**Rete**  
La rete anatomica è rappresentata come un **grafo**: ogni **nodo** corrisponde a una struttura presente in `network.xlsx` (es. fascie, capsule, segmenti); gli **archi** indicano adiacenza/continuità usata per la propagazione.

**Da Myoton alla tensione iniziale**  
Per ogni misura della sessione scelta, i parametri myotonometrici (in particolare rigidità, decremento, rilassamento) vengono convertiti in un **indice di tensione** (scala 0–3, analogo alla logica usata per la PTF). Il campo *Pattern/muscolo* può indicare:  
- **un singolo nodo** della rete (nome o sinonimo riconosciuto), oppure  
- **due estremi di un collegamento** (come un arco tra nodi): oltre a ` - `, ` / ` o ` | `, è riconosciuto anche il testo **`A (interacts with) B`** tipico di export relazionali (es. `M.temporale DX (interacts with) Frontale`). La stessa tensione viene ancorata **a entrambi** i nodi risolti; la propagazione segue gli **archi** del grafo. I nodi senza misura partono da tensione nulla.

**Passi di diffusione (α, iterazioni)**  
Ad ogni iterazione, per ogni nodo si considerano i **vicini** sul grafo.  
- Sui nodi che hanno già una tensione (misurata o già propagata) si applica una **relaxation** verso la media dei vicini, modulata dal coefficiente **α** (quanto “fluide” le differenze tra nodo e intorno).  
- I nodi con misura diretta subiscono anche una **riconvergenza** leggera verso il valore iniziale misurato, per non perdere del tutto l’ancoraggio ai dati.  
- I nodi ancora a tensione nulla possono **attivarsi** in proporzione alla tensione media dei vicini e ad α, simulando una propagazione locale lungo la rete.

**Interpretazione**  
Il risultato è un **modello esplorativo** sulla rete definita in aNETomy: utile per visualizzare come segnali di rigidità/tensione possano **diffondersi** tra strutture collegate. **Non** costituisce una diagnosi clinica né sostituisce il giudizio professionale.

**Parametri**  
- **α**: intensità dello scambio con i vicini (valori più alti → propagazione più marcata).  
- **Iterazioni**: quante volte viene ripetuto il passo di aggiornamento sul grafo.
                """
            )

        chiavi_sessione = sorted(
            {
                _norm_data_sessione(m.get("data_rilevazione"))
                for m in misurazioni
                if _norm_data_sessione(m.get("data_rilevazione"))
            },
            reverse=True,
        )
        if not chiavi_sessione:
            st.warning("Nessuna data di rilevazione valida nelle misurazioni.")
            return

        sessione_selezionata = st.selectbox(
            "Seleziona Sessione (data)",
            chiavi_sessione,
            key=f"myoton_{paziente_key}_diffusion_session",
        )

        dati_sessione = [
            m
            for m in misurazioni
            if _norm_data_sessione(m.get("data_rilevazione")) == sessione_selezionata
        ]

        st.info(f"📊 {sessione_selezionata}: {len(dati_sessione)} misurazioni")

        # Parametri
        col1, col2 = st.columns(2)
        with col1:
            alpha = st.slider(
                "Fattore Diffusione (α)",
                0.1,
                0.5,
                0.2,
                0.05,
                key=f"myoton_{paziente_key}_alpha_slider",
            )
        with col2:
            max_iter = st.slider(
                "Iterazioni",
                1,
                10,
                3,
                key=f"myoton_{paziente_key}_iter_slider",
            )

        if st.button(
            "🎯 Calcola Diffusione",
            type="primary",
            key=f"myoton_{paziente_key}_calc_diffusion",
        ):
            with st.spinner("Calcolo in corso..."):
                try:
                    if hasattr(self.anatomical_network, 'simulate_myoton_diffusion'):
                        risultato = self.anatomical_network.simulate_myoton_diffusion(
                            dati_sessione, alpha=alpha, max_iter=max_iter
                        )
                        
                        if 'error' not in risultato:
                            self._display_diffusion_results(risultato)
                        else:
                            st.error(f"❌ {risultato['error']}")
                            ds = risultato.get("diffusion_stats") or {}
                            nf = ds.get("nodes_not_found") or []
                            if nf:
                                st.warning(
                                    "**Pattern/muscolo non collegati a un nodo della rete:** "
                                    + ", ".join(str(x) for x in nf[:20])
                                    + (" …" if len(nf) > 20 else "")
                                )
                            if ds.get("hint"):
                                st.caption(ds["hint"])
                    else:
                        st.error("❌ Metodo di diffusione non disponibile")
                        
                except Exception as e:
                    st.error(f"❌ Errore durante diffusione: {e}")
    
    def _display_diffusion_results(self, risultato):
        """Visualizza risultati diffusione"""
        st.subheader("📊 Risultati Diffusione")
        
        # Statistiche
        stats = risultato.get('diffusion_stats', {})
        groups = self.anatomical_network.calculate_groups(risultato) if hasattr(self.anatomical_network, 'calculate_groups') else {}
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Nodi Iniziali", stats.get('initial_coverage', 0))
        with col2:
            st.metric("Nodi Finali", stats.get('final_coverage', 0))
        with col3:
            st.metric("Diffusione", stats.get('final_coverage', 0) - stats.get('initial_coverage', 0))
        with col4:
            st.metric("G3 Critici", groups.get('G3', 0))
        
        # Grafico distribuzione
        if groups:
            self._plot_groups_distribution(groups)
    
    def _plot_groups_distribution(self, groups):
        """Plot distribuzione gruppi G"""
        labels = ['G0 (Basso)', 'G1 (Medio)', 'G2 (Alto)', 'G3 (Critico)']
        values = [groups.get('G0', 0), groups.get('G1', 0), groups.get('G2', 0), groups.get('G3', 0)]
        
        fig = go.Figure(data=[go.Pie(labels=labels, values=values, hole=0.4)])
        fig.update_layout(title="Distribuzione Gruppi di Tensione")
        st.plotly_chart(fig, width='stretch')
    
    def _show_temporal_analysis(self, paziente_key, misurazioni):
        """Analisi temporale"""

        if not misurazioni:
            st.info("📭 Nessun dato Myoton disponibile")
            return

        st.subheader("📊 Analisi Temporale")

        # Raggruppa per data normalizzata
        misurazioni_per_data = {}
        for m in misurazioni:
            data = _norm_data_sessione(m.get("data_rilevazione"))
            if not data:
                continue
            misurazioni_per_data.setdefault(data, []).append(m)

        if not misurazioni_per_data:
            st.warning("Nessuna data di rilevazione valida per il grafico temporale.")
            return

        n_sessioni = len(misurazioni_per_data)
        if n_sessioni < 2:
            st.info(
                "È presente **una sola sessione** (stessa data): mostriamo comunque i valori medi "
                "di quella sessione. Con almeno due date diverse comparirà l’andamento nel tempo."
            )

        # Calcola metriche per ogni sessione
        session_data = []
        for data, misurazioni_sessione in sorted(misurazioni_per_data.items()):
            avg_frequency = np.mean([m.get('frequency', 0) for m in misurazioni_sessione])
            avg_stiffness = np.mean([m.get('stiffness', 0) for m in misurazioni_sessione])
            avg_health = np.mean([m.get('tissue_health_score', 0) for m in misurazioni_sessione])
            
            session_data.append({
                'data': data,
                'misurazioni': len(misurazioni_sessione),
                'avg_frequency': avg_frequency,
                'avg_stiffness': avg_stiffness,
                'avg_health': avg_health
            })
        
        # Crea dataframe
        df = pd.DataFrame(session_data)
        
        # Plot evoluzione
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=df['data'], y=df['avg_frequency'], 
                               name='Frequency Media', line=dict(color='blue')))
        fig.add_trace(go.Scatter(x=df['data'], y=df['avg_stiffness'], 
                               name='Stiffness Media', line=dict(color='red')))
        fig.add_trace(go.Scatter(x=df['data'], y=df['avg_health'], 
                               name='Health Score', line=dict(color='green'), yaxis='y2'))
        
        fig.update_layout(
            title="Evoluzione Parametri MyotonPRO",
            xaxis_title="Data",
            yaxis_title="Frequency/Stiffness",
            yaxis2=dict(title="Health Score", overlaying='y', side='right'),
            height=400
        )
        st.plotly_chart(fig, width='stretch')
        
        # Dati tabellari
        st.subheader("📋 Dati Sessioni")
        st.dataframe(df, width='stretch')