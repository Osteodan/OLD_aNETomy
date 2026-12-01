import networkx as nx
import pandas as pd
import numpy as np
from collections import defaultdict
import streamlit as st
import os
import re
import json

class AnatomicalNetwork:
    """Gestisce la rete anatomica aNETomy per le simulazioni PTF e MyotonPRO"""
    
    def __init__(self):
        self.G = None
        self.moduli_df = None
        self.name_mapping = {}
        self._myoton_term_map = None  # lazy: [(termine_lower, nodo_specifico), ...]
        self._load_real_network()
    
    def _load_real_network(self):
        """Carica la rete anatomica reale dai file Excel"""
        try:
            current_dir = os.getcwd()
            
            # 1. CARICA NETWORK.XLSX (connessioni)
            network_path = "network.xlsx"
            if not os.path.exists(network_path):
                st.error(f"❌ network.xlsx non trovato in: {network_path}")
                self._create_fallback_network()
                return
            
            network_df = pd.read_excel(network_path)
            
            # ✅ CORREZIONE: Usa le colonne corrette "NODO A" e "NODO B"
            source_col = None
            target_col = None
            
            # Cerca colonne possibili
            possible_source_cols = ['source', 'NODO A', 'nodo_a', 'from', 'From', 'Nodo_A']
            possible_target_cols = ['target', 'NODO B', 'nodo_b', 'to', 'To', 'Nodo_B']
            
            for col in possible_source_cols:
                if col in network_df.columns:
                    source_col = col
                    break
                    
            for col in possible_target_cols:
                if col in network_df.columns:
                    target_col = col
                    break
            
            if not source_col or not target_col:
                st.error("❌ Colonne 'NODO A' o 'NODO B' mancanti in network.xlsx")
                self._create_fallback_network()
                return
            
            # Pulisci i dati
            network_df[source_col] = network_df[source_col].astype(str).str.strip()
            network_df[target_col] = network_df[target_col].astype(str).str.strip()
            
            # Crea il grafo con le colonne corrette
            self.G = nx.from_pandas_edgelist(network_df, source=source_col, target=target_col)
            
            # 2. CARICA LISTA NODI CON MODULI.XLSX
            moduli_path = "Lista_nodi_con_moduli.xlsx"
            if not os.path.exists(moduli_path):
                # Crea moduli_df dai nodi del grafo
                if self.G:
                    nodes_list = list(self.G.nodes())
                    self.moduli_df = pd.DataFrame({
                        'ID_parte': nodes_list,
                        'nome': nodes_list
                    })
                else:
                    self.moduli_df = pd.DataFrame()
            else:
                self.moduli_df = pd.read_excel(moduli_path)
                
                # Verifica colonna ID_parte
                if 'ID_parte' not in self.moduli_df.columns:
                    if len(self.moduli_df.columns) > 0:
                        first_col = self.moduli_df.columns[0]
                        self.moduli_df['ID_parte'] = self.moduli_df[first_col]
                    else:
                        self.moduli_df['ID_parte'] = ""
            
            # Pulisci ID_parte
            if not self.moduli_df.empty and 'ID_parte' in self.moduli_df.columns:
                self.moduli_df["ID_parte"] = self.moduli_df["ID_parte"].astype(str).str.strip()
            
            # 3. CREA MAPPA DEI NOMI
            self._create_name_mapping()
            
            # ✅ Il messaggio viene mostrato nel banner del codice paziente, non qui
            # st.success(f"✅ Rete anatomica caricata: {len(self.G.nodes())} nodi, {len(self.G.edges())} connessioni")
            
        except Exception as e:
            st.error(f"❌ Errore nel caricamento rete reale: {e}")
            self._create_fallback_network()
    
    def _create_fallback_network(self):
        """Crea una rete di fallback se il caricamento fallisce"""
        self.G = nx.Graph()
        
        # Usa i nodi REALI dai tuoi dati TART
        real_nodes = [
            'Aponeurosi plantare SN', 'Fascia crurale SN', 'Capsula articolare del ginocchio SN',
            'Aponeurosi glutea SN', 'Fascia lata SN', 'Aponeurosi plantare DX', 
            'Fascia crurale DX', 'Capsula articolare del ginocchio DX', 'Aponeurosi glutea DX',
            'Fascia lata DX', 'Pube DX', 'Capsula articolare coxo-femorale DX', 'Fascia iliaca DX',
            'Pube SN', 'Capsula articolare coxo-femorale SN', 'Fascia iliaca SN', 'D12', 'L1', 'L3',
            'D10', 'D11', 'D8', 'D9', 'L2', 'Fascia endotoracica DX', 'Fascia endotoracica SN',
            'Fascia toracolombare SN', 'Fascia toracolombare DX', 'L4', 'L5', 'Sacro', 'D7', 'D6', 'D5',
            'Capsula articolare gleno-omerale DX', 'Aponeurosi palmare DX', 'Fascia brachiale DX',
            'Capsula articolare gleno-omerale SN', 'Aponeurosi palmare SN', 'Fascia brachiale SN',
            'Clavicola DX', 'Clavicola SN', 'Osso Sterno', 'Fascia cervicale superficiale DX',
            'Sfenoide', 'Fascia cervicale superficiale SN', 'Capsula articolare temporomandibolare DX',
            'Capsula articolare temporomandibolare SN', 'C1', 'C2', 'Dura madre craniale DX',
            'Dura madre craniale SN', 'Dura madre spinale', 'Fascia cervicale profunda', 'Occipite'
        ]
        
        for node in real_nodes:
            self.G.add_node(node)
        
        # Aggiungi alcune connessioni di esempio
        self.G.add_edge('Aponeurosi plantare SN', 'Fascia crurale SN')
        self.G.add_edge('Fascia crurale SN', 'Capsula articolare del ginocchio SN')
        self.G.add_edge('Capsula articolare del ginocchio SN', 'Aponeurosi glutea SN')
        self.G.add_edge('Aponeurosi glutea SN', 'Fascia lata SN')
        self.G.add_edge('Fascia lata SN', 'Pube SN')
        self.G.add_edge('Pube SN', 'Capsula articolare coxo-femorale SN')
        self.G.add_edge('Capsula articolare coxo-femorale SN', 'Fascia iliaca SN')
        self.G.add_edge('Fascia iliaca SN', 'L5')
        self.G.add_edge('L5', 'Sacro')
        self.G.add_edge('Sacro', 'L4')
        self.G.add_edge('L4', 'L3')
        self.G.add_edge('L3', 'L2')
        self.G.add_edge('L2', 'L1')
        self.G.add_edge('L1', 'D12')
        
        # Crea moduli di esempio
        self.moduli_df = pd.DataFrame({
            'ID_parte': real_nodes,
            'nome': real_nodes
        })
        
        self._create_name_mapping()
        st.warning("⚠️ Rete di fallback creata con nodi di esempio")
    
    def _create_name_mapping(self):
        """Crea una mappa per convertire i nomi dei nodi"""
        if self.moduli_df.empty:
            # Crea mappa dai nodi del grafo
            if self.G:
                for node in self.G.nodes():
                    self.name_mapping[str(node).lower()] = str(node)
            return
        
        # Prova diverse colonne possibili per i nomi
        possible_name_columns = ['name_italian', 'nome', 'name', 'nodo', 'Nodo', 'Nome', 'Descrizione', 'descrizione']
        
        name_column_used = None
        for col in possible_name_columns:
            if col in self.moduli_df.columns:
                name_column_used = col
                # Crea mappa nome -> ID_parte
                for idx, row in self.moduli_df.iterrows():
                    if pd.notna(row[col]) and pd.notna(row['ID_parte']):
                        nome = str(row[col]).strip()
                        id_parte = str(row['ID_parte']).strip()
                        self.name_mapping[nome.lower()] = id_parte
                break
        
        if not name_column_used:
            for idx, row in self.moduli_df.iterrows():
                if pd.notna(row['ID_parte']):
                    id_parte = str(row['ID_parte']).strip()
                    self.name_mapping[id_parte.lower()] = id_parte
        
        # Se la mappa è vuota, usa i nodi del grafo
        if not self.name_mapping and self.G:
            for node in self.G.nodes():
                self.name_mapping[str(node).lower()] = str(node)
    
    def _find_node_in_graph(self, node_name):
        """Trova un nodo nel grafo (case insensitive)"""
        if self.G is None:
            return None
            
        node_name_clean = str(node_name).strip().lower()
        
        # Cerca nella mappa
        if node_name_clean in self.name_mapping:
            mapped_id = self.name_mapping[node_name_clean]
            if mapped_id in self.G.nodes():
                return mapped_id
        
        # Cerca direttamente nel grafo
        for graph_node in self.G.nodes():
            if str(graph_node).strip().lower() == node_name_clean:
                return graph_node
        
        # Cerca parziale
        for graph_node in self.G.nodes():
            if node_name_clean in str(graph_node).strip().lower():
                return graph_node
        
        return None

    def _ensure_myoton_term_map(self):
        """Carica termini colloquiali → nodo_specifico da mappature_nodi_specifici.json (una tantum)."""
        if self._myoton_term_map is not None:
            return
        self._myoton_term_map = []
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            path = os.path.join(root, "mappature_nodi_specifici.json")
            if not os.path.isfile(path):
                return
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            block = data.get("mapping_nodi_specifici") or {}
            for _reg, nodes in block.items():
                if not isinstance(nodes, dict):
                    continue
                for _k, meta in nodes.items():
                    if not isinstance(meta, dict):
                        continue
                    nodo = meta.get("nodo_specifico")
                    if not nodo:
                        continue
                    terms = meta.get("termine_colloquio") or []
                    nome_c = meta.get("nome_completo")
                    if nome_c:
                        terms = list(terms) + [nome_c]
                    for t in terms:
                        if t and str(t).strip():
                            self._myoton_term_map.append((str(t).strip().lower(), str(nodo).strip()))
            self._myoton_term_map.sort(key=lambda x: len(x[0]), reverse=True)
        except Exception:
            self._myoton_term_map = []

    def _find_node_via_mappature_json(self, label):
        """Se l'etichetta Myoton contiene un termine noto (es. vertebra), mappa al nodo_specifico."""
        self._ensure_myoton_term_map()
        if not self._myoton_term_map or not label:
            return None
        lb = str(label).lower()
        for term, nodo_spec in self._myoton_term_map:
            if len(term) >= 2 and term in lb:
                nid = self._find_node_in_graph(nodo_spec)
                if nid:
                    return nid
        return None

    def _find_node_hint_muscle_fascia(self, label):
        """
        Euristica: export Myoton (muscoli EN/IT) vs nodi rete (spesso fascie/strutture).
        Associa una keyword nel testo al primo nodo del grafo il cui nome contiene un segmento atteso.
        """
        if not self.G or not label:
            return None
        lb = str(label).lower()
        # (keyword in label, substring che deve comparire nel nome nodo grafo)
        hints = [
            ("gastrocnemius", "crurale"),
            ("gastrocnemio", "crurale"),
            ("soleus", "crurale"),
            ("soleo", "crurale"),
            ("tibialis", "crurale"),
            ("peroneus", "crurale"),
            ("fibularis", "crurale"),
            ("quadricip", "ginocchio"),
            ("vastus", "ginocchio"),
            ("rectus femoris", "ginocchio"),
            ("femoris", "ginocchio"),
            ("semimembranosus", "ginocchio"),
            ("semitendinosus", "ginocchio"),
            ("biceps femoris", "ginocchio"),
            ("ischio", "ginocchio"),
            ("hamstring", "ginocchio"),
            ("erector", "toracolombare"),
            ("multifidus", "toracolombare"),
            ("lumbar", "toracolombare"),
            ("lombare", "toracolombare"),
            ("trapezius", "toracolombare"),
            ("trapezio", "toracolombare"),
            ("deltoid", "gleno-omerale"),
            ("supraspinatus", "gleno-omerale"),
            ("infraspinatus", "gleno-omerale"),
            ("pectoralis", "Sterno"),
            ("pettorale", "Sterno"),
            ("biceps brachii", "brachial"),
            ("brachioradialis", "brachial"),
            ("brachioradiale", "brachial"),
            ("sternocleidomastoid", "cervicale"),
            ("scm", "cervicale"),
            ("splenius", "cervicale"),
            ("masseter", "temporomandibolare"),
            ("massetere", "temporomandibolare"),
            ("temporalis", "temporomandibolare"),
            ("temporale", "temporomandibolare"),
            ("mandibola", "temporomandibolare"),
            ("mandible", "temporomandibolare"),
            ("frontale", "cervicale"),
            ("frontal", "cervicale"),
            ("plantar", "plantare"),
            ("plantare", "plantare"),
        ]
        for kw, needle in hints:
            if kw in lb:
                nl = needle.lower()
                for graph_node in self.G.nodes():
                    if nl in str(graph_node).lower():
                        return graph_node
        return None

    def _find_node_token_overlap(self, label, min_len=3):
        """Best match per parole comuni (len>=min_len) tra etichetta e nomi nodi."""
        if not self.G or not label:
            return None
        label_clean = re.sub(r"[^a-z0-9àèéùòì]+", " ", str(label).lower()).strip()
        stop = {
            "del", "la", "il", "lo", "dei", "degli", "the", "and", "muscle", "muscolo",
            "left", "right", "sin", "des", "dx", "sx", "sn",
        }
        tokens = {t for t in label_clean.split() if len(t) >= min_len and t not in stop}
        if not tokens:
            return None
        best_node = None
        best = 0
        for graph_node in self.G.nodes():
            gn = re.sub(r"[^a-z0-9àèéùòì]+", " ", str(graph_node).lower()).strip()
            g_tokens = {t for t in gn.split() if len(t) >= min_len}
            score = len(tokens & g_tokens)
            if score > best:
                best = score
                best_node = graph_node
        return best_node if best >= 1 else None

    def _find_node_substring_relaxed(self, label):
        """Match se il nome nodo è contenuto nell'etichetta o viceversa (stringhe sufficientemente lunghe)."""
        if not self.G or not label:
            return None
        lc = str(label).strip().lower()
        if len(lc) < 3:
            return None
        for graph_node in self.G.nodes():
            gn = str(graph_node).strip().lower()
            if len(gn) < 4:
                continue
            if gn in lc or (len(lc) >= 6 and lc in gn):
                return graph_node
        return None

    def resolve_myoton_muscle_to_graph_node(self, label):
        """
        Risolve l'etichetta Pattern/muscolo (Myoton) a un nodo della rete aNETomy.
        Ordine: mappa nomi → uguaglianza → parziale → JSON mappature → hint muscolo-fascia → token → substring.
        Prova anche senza prefisso «M.» (es. M.temporale DX → temporale DX).
        """
        if not label or not str(label).strip():
            return None
        raw = str(label).strip()
        variants = [raw]
        stripped = re.sub(r"^[Mm]\.\s*", "", raw).strip()
        if stripped and stripped != raw:
            variants.append(stripped)
        finders = (
            self._find_node_in_graph,
            self._find_node_via_mappature_json,
            self._find_node_hint_muscle_fascia,
            self._find_node_token_overlap,
            self._find_node_substring_relaxed,
        )
        for v in variants:
            for finder in finders:
                try:
                    nid = finder(v)
                    if nid:
                        return nid
                except Exception:
                    continue
        return None

    def _split_myoton_pair_label(self, label):
        """
        Se Pattern descrive un collegamento tra due entità (arco logico), restituisce (estremo_a, estremo_b).
        Separatori: export mesh/Myoton tipo "M.temporale DX (interacts with) Frontale",
        oppure ' - ', ' / ', ' | ', frecce, ecc.
        """
        if not label or not str(label).strip():
            return None
        s = str(label).strip()
        # Formato comune da tool di relazione muscolo-muscolo / mesh
        parts = re.split(
            r"\s*\(?\s*interacts\s+with\s*\)?\s*",
            s,
            maxsplit=1,
            flags=re.IGNORECASE,
        )
        if len(parts) == 2:
            a, b = parts[0].strip(), parts[1].strip()
            if len(a) >= 2 and len(b) >= 2:
                return (a, b)
        # Separatori con spazi (evita di spezzare parole tipo "pre-post")
        spaced_seps = (
            " / ",
            " | ",
            " - ",
            " – ",
            " — ",
            " <-> ",
            " ↔ ",
            " → ",
            " -> ",
        )
        for sep in spaced_seps:
            if sep in s:
                a, b = s.split(sep, 1)
                a, b = a.strip(), b.strip()
                if len(a) >= 2 and len(b) >= 2:
                    return (a, b)
        # Una sola occorrenza: "A/B" senza spazi
        m = re.match(r"^(.{3,}?)\s*([-–—/|])\s*(.{3,})$", s)
        if m:
            a, b = m.group(1).strip(), m.group(3).strip()
            if len(a) >= 2 and len(b) >= 2:
                return (a, b)
        return None

    def resolve_myoton_pair_to_graph_nodes(self, label):
        """
        Risolve un'etichetta tipo 'Nodo A - Nodo B' ai due nodi del grafo.
        Se esiste l'arco tra i due, restituisce comunque gli stessi estremi (coerente con network.xlsx).
        Se non esiste l'arco diretto, restituisce comunque i due nodi risolti (ancora utili per la diffusione).
        """
        pair = self._split_myoton_pair_label(label)
        if not pair:
            return None
        a, b = pair
        na = self.resolve_myoton_muscle_to_graph_node(a)
        nb = self.resolve_myoton_muscle_to_graph_node(b)
        if na and nb:
            return (na, nb)
        return None

    # ============================================================================
    # METODI MYOTONPRO - NUOVI
    # ============================================================================
    
    def calculate_tension_from_myoton(self, myoton_measurement):
        """
        Converte i parametri MyotonPRO in un indice di tensione 0-3 (compatibile con TART)
        Basato su: Stiffness (principale), Decrement, Relaxation time

        Nota: la versione precedente annullava la tensione per stiffness "normali" (≤300 N/m),
        per cui la diffusione non attivava mai nodi. Qui si aggiunge una componente di
        ampiezza da stiffness grezza così ogni misura valida produce tensione > 0.
        """
        try:
            stiffness = float(myoton_measurement.get("stiffness") or 0)
            decrement = float(myoton_measurement.get("decrement") or 0)
            relaxation = float(myoton_measurement.get("relaxation") or 0)

            stiffness_ref = 300.0
            decrement_ref = 1.0
            relaxation_ref = 10.0

            stiffness_dev = max(0.0, (stiffness - stiffness_ref) / max(stiffness_ref, 1e-6))
            decrement_dev = max(0.0, (decrement - decrement_ref) / max(decrement_ref, 1e-6))
            relaxation_dev = max(0.0, (relaxation - relaxation_ref) / max(relaxation_ref, 1e-6))

            combined_tension = (
                stiffness_dev * 0.6 + decrement_dev * 0.25 + relaxation_dev * 0.15
            )
            tension_from_deviation = min(3.0, combined_tension * 3.0)

            # Componente ampiezza: stiffness tipica ~150–500+ N/m → tensione di base sempre >0 se misurata
            if stiffness > 0:
                amplitude = 0.12 + min(2.4, (stiffness / 480.0) ** 1.05 * 1.15)
            else:
                amplitude = 0.0

            tension_index = max(tension_from_deviation, amplitude)
            tension_index = max(0.08, min(3.0, tension_index))
            return round(tension_index, 2)

        except Exception as e:
            print(f"Errore nel calcolo tensione Myoton: {e}")
            return 0.0
    
    def simulate_myoton_diffusion(self, myoton_data, alpha=0.2, max_iter=3):
        """
        Simula la diffusione con dati MyotonPRO usando lo STESSO algoritmo della PTF
        """
        if self.G is None or self.G.number_of_nodes() == 0:
            return {"error": "Rete anatomica non caricata correttamente"}
        
        if not myoton_data:
            return {"error": "Nessun dato MyotonPRO fornito"}
        
        try:
            # 1. INIZIALIZZAZIONE - tutti i nodi a 0
            state = {n: 0.0 for n in self.G.nodes()}
            original_values = {}
            
            # 2. CONVERTI MYOTON -> TENSION INDEX e applica valori iniziali
            nodes_with_data = 0
            initial_active_nodes = []
            nodi_non_trovati = []
            
            for measurement in myoton_data:
                if not isinstance(measurement, dict):
                    continue

                nodo_nome = str(measurement.get("muscolo", "")).strip()
                if not nodo_nome:
                    continue

                valore_finale = self.calculate_tension_from_myoton(measurement)
                if valore_finale <= 0 and float(measurement.get("stiffness") or 0) > 0:
                    valore_finale = 0.12

                if valore_finale <= 0:
                    continue

                pair_nodes = self.resolve_myoton_pair_to_graph_nodes(nodo_nome)
                if pair_nodes:
                    na, nb = pair_nodes
                    for nid in (na, nb):
                        state[nid] = valore_finale
                        original_values[nid] = valore_finale
                        initial_active_nodes.append(nid)
                    nodes_with_data += 1
                    continue

                nodo_id = self.resolve_myoton_muscle_to_graph_node(nodo_nome)

                if nodo_id:
                    state[nodo_id] = valore_finale
                    original_values[nodo_id] = valore_finale
                    initial_active_nodes.append(nodo_id)
                    nodes_with_data += 1
                else:
                    nodi_non_trovati.append(nodo_nome)

            if nodes_with_data == 0:
                uniq_nf = list(dict.fromkeys(nodi_non_trovati))[:25]
                msg = (
                    "Nessun dato MyotonPRO valido o nodi non trovati nella rete. "
                    "Il **Pattern** può essere un singolo nodo oppure **due estremi di un collegamento**, "
                    "separati da ` - `, ` / ` o ` | ` (es. `Fascia lata SN - Capsula articolare del ginocchio SN`), "
                    "come da `network.xlsx`. Altrimenti usa nomi riconducibili a un nodo o a una regione (C5, L4, …)."
                )
                return {
                    "error": msg,
                    "diffusion_stats": {
                        "nodes_not_found": uniq_nf,
                        "nodi_non_trovati_count": len(nodi_non_trovati),
                        "hint": (
                            "Suggerimento: per misure tra due strutture, scrivi entrambi i nomi separati da "
                            "` - ` o ` / `, allineati ai nodi della rete. Per un solo sito, un solo nome."
                        ),
                    },
                }
            
            # 3. DIFFUSIONE - STESSO ALGORITMO PTF
            for iteration in range(max_iter):
                new_state = state.copy()
                
                for node in self.G.nodes():
                    neighbors = list(self.G.neighbors(node))
                    
                    if not neighbors:
                        continue
                    
                    # Calcola media dei vicini
                    neighbor_values = [state[n] for n in neighbors]
                    mean_neighbors = np.mean(neighbor_values) if neighbor_values else 0
                    
                    # Formula di diffusione identica alla PTF
                    if state[node] > 0:  # Nodo attivo
                        diffusion_effect = alpha * (state[node] - mean_neighbors)
                        new_state[node] = state[node] - diffusion_effect
                        
                        # Riconvergenza verso valori originali
                        if node in original_values:
                            reconvergence = 0.1 * (original_values[node] - new_state[node])
                            new_state[node] += reconvergence
                    else:
                        # Attivazione nodi inattivi
                        if mean_neighbors > 0:
                            new_state[node] = mean_neighbors * alpha
                
                state = new_state
            
            return {
                'state': state,
                'active_nodes_initial': len(set(initial_active_nodes)),
                'active_nodes_final': len([v for v in state.values() if v > 0]),
                'calculation_mode': 'myoton_tension_index',
                'diffusion_stats': {
                    'iterations': max_iter,
                    'alpha': alpha,
                    'initial_coverage': nodes_with_data,
                    'final_coverage': len([v for v in state.values() if v > 0]),
                    'nodes_not_found': nodi_non_trovati
                }
            }
            
        except Exception as e:
            return {"error": f"Errore nella simulazione MyotonPRO: {str(e)}"}

    # ============================================================================
    # METODI PTF ESISTENTI - INTATTI
    # ============================================================================
    
    def simulate_ptf_diffusion(self, tart_data, alpha=0.2, max_iter=3, calculation_mode="sum"):
        """
        🔥 VERSIONE ALLINEATA CON tart2.py - INTATTA
        calculation_mode: "sum" o "mean_count"
        """
        if self.G is None or self.G.number_of_nodes() == 0:
            return {"error": "Rete anatomica non caricata correttamente"}
        
        if not tart_data:
            return {"error": "Nessun dato TART fornito"}
        
        try:
            # 1. INIZIALIZZAZIONE - tutti i nodi a 0
            state = {n: 0.0 for n in self.G.nodes()}
            original_values = {}  # Memorizza valori originali per riconvergenza
            
            # 2. APPLICA VALORI TART INIZIALI secondo modalità tart2.py
            nodes_with_data = 0
            initial_active_nodes = []
            nodi_non_trovati = []
            
            for row in tart_data:
                if not isinstance(row, dict):
                    continue
                    
                nodo_nome = str(row.get('nodo', '')).strip()
                if not nodo_nome:
                    continue
                
                # CALCOLO VALORE TART secondo modalità tart2.py
                tart_cols = [f"tart_{i}" for i in range(1, 6)]
                valori = []
                
                for col in tart_cols:
                    try:
                        valore = float(row.get(col, 0))
                        if 0 <= valore <= 3:  # Valori TART validi
                            valori.append(valore)
                        else:
                            valori.append(0)
                    except (ValueError, TypeError):
                        valori.append(0)
                
                # MODALITÀ DI CALCOLO (come in tart2.py)
                if calculation_mode == "sum":
                    # Modalità PTF - TART Sum (Standard)
                    valore_finale = sum(valori)
                else:
                    # Modalità PTF - TART Mean + Count
                    valori_non_zero = [v for v in valori if v > 0]
                    if valori_non_zero:
                        valore_finale = sum(valori_non_zero) / len(valori_non_zero)
                    else:
                        valore_finale = 0
                
                if valore_finale > 0:
                    nodo_id = self._find_node_in_graph(nodo_nome)
                    
                    if nodo_id:
                        state[nodo_id] = valore_finale
                        original_values[nodo_id] = valore_finale  # Memorizza valore originale
                        initial_active_nodes.append(nodo_id)
                        nodes_with_data += 1
                    else:
                        nodi_non_trovati.append(nodo_nome)
            
            if nodes_with_data == 0:
                n_input = len(
                    [r for r in tart_data if isinstance(r, dict) and (r.get("nodo") or "").strip()]
                )
                if n_input > 0:
                    return {
                        "state": {n: 0.0 for n in self.G.nodes()},
                        "active_nodes_initial": 0,
                        "active_nodes_final": 0,
                        "calculation_mode": calculation_mode,
                        "diffusion_stats": {
                            "iterations": max_iter,
                            "alpha": alpha,
                            "initial_coverage": n_input,
                            "final_coverage": 0,
                            "nodes_not_found": nodi_non_trovati,
                            "baseline_tutti_zero": True,
                        },
                    }
                return {"error": "Nessun dato TART valido o nodi non trovati nella rete"}
            
            # 3. DIFFUSIONE PTF ALLINEATA CON tart2.py
            for iteration in range(max_iter):
                new_state = state.copy()
                
                for node in self.G.nodes():
                    neighbors = list(self.G.neighbors(node))
                    
                    if not neighbors:
                        continue
                    
                    # Calcola media dei vicini (come in tart2.py)
                    neighbor_values = [state[n] for n in neighbors]
                    mean_neighbors = np.mean(neighbor_values) if neighbor_values else 0
                    
                    # Formula di diffusione allineata
                    if state[node] > 0:  # Nodo attivo
                        # Diffusione dai nodi attivi ai vicini
                        diffusion_effect = alpha * (state[node] - mean_neighbors)
                        new_state[node] = state[node] - diffusion_effect
                        
                        # Riconvergenza verso valori originali
                        if node in original_values:
                            reconvergence = 0.1 * (original_values[node] - new_state[node])
                            new_state[node] += reconvergence
                    else:
                        # Attivazione nodi inattivi dall'influenza dei vicini
                        if mean_neighbors > 0:
                            new_state[node] = mean_neighbors * alpha
                
                state = new_state
            
            return {
                'state': state,
                'active_nodes_initial': len(initial_active_nodes),
                'active_nodes_final': len([v for v in state.values() if v > 0]),
                'calculation_mode': calculation_mode,
                'diffusion_stats': {
                    'iterations': max_iter,
                    'alpha': alpha,
                    'initial_coverage': nodes_with_data,
                    'final_coverage': len([v for v in state.values() if v > 0]),
                    'nodes_not_found': nodi_non_trovati
                }
            }
            
        except Exception as e:
            return {"error": f"Errore nella simulazione PTF: {str(e)}"}
    
    def calculate_groups(self, diffused_state):
        """Calcola i gruppi G0, G1, G2, G3 con migliore gestione errori"""
        if isinstance(diffused_state, dict) and "error" in diffused_state:
            return diffused_state
        
        # Estrai lo stato se è un risultato completo
        if isinstance(diffused_state, dict) and 'state' in diffused_state:
            state = diffused_state['state']
        else:
            state = diffused_state
        
        if not state:
            return {
                'G0': 0, 'G1': 0, 'G2': 0, 'G3': 0,
                'total_active_nodes': 0,
                'total_nodes': len(self.G.nodes()) if self.G else 0,
                'error': "Stato diffusione vuoto"
            }
        
        try:
            thresholds = [0.3, 0.6, 1.2]
            
            # Calcola solo per nodi con valori > 0
            active_values = [v for v in state.values() if v > 0]
            
            g0 = sum(v < thresholds[0] for v in active_values)
            g1 = sum(thresholds[0] <= v < thresholds[1] for v in active_values)
            g2 = sum(thresholds[1] <= v < thresholds[2] for v in active_values)
            g3 = sum(v >= thresholds[2] for v in active_values)
            
            result = {
                'G0': g0,
                'G1': g1, 
                'G2': g2,
                'G3': g3,
                'total_active_nodes': len(active_values),
                'total_nodes': len(self.G.nodes()) if self.G else 0
            }
            
            # Aggiungi statistiche aggiuntive se disponibili
            if isinstance(diffused_state, dict):
                if 'active_nodes_initial' in diffused_state:
                    result['active_nodes_initial'] = diffused_state['active_nodes_initial']
                if 'active_nodes_final' in diffused_state:
                    result['active_nodes_final'] = diffused_state['active_nodes_final']
                if 'diffusion_stats' in diffused_state:
                    result['diffusion_stats'] = diffused_state['diffusion_stats']
            
            return result
            
        except Exception as e:
            return {"error": f"Errore nel calcolo gruppi: {str(e)}"}
    
    def get_diffusion_details(self, diffused_state):
        """Restituisce dettagli dettagliati sulla diffusione"""
        if isinstance(diffused_state, dict) and "error" in diffused_state:
            return diffused_state
        
        state = diffused_state.get('state', diffused_state) if isinstance(diffused_state, dict) else diffused_state
        
        if not state:
            return {}
        
        # Calcola statistiche dettagliate
        active_nodes = [node for node, value in state.items() if value > 0]
        inactive_nodes = [node for node, value in state.items() if value == 0]
        
        if active_nodes:
            values = [state[node] for node in active_nodes]
            stats = {
                'total_active': len(active_nodes),
                'total_inactive': len(inactive_nodes),
                'min_value': min(values),
                'max_value': max(values),
                'avg_value': np.mean(values),
                'median_value': np.median(values),
                'std_value': np.std(values)
            }
        else:
            stats = {
                'total_active': 0,
                'total_inactive': len(state),
                'min_value': 0,
                'max_value': 0,
                'avg_value': 0,
                'median_value': 0,
                'std_value': 0
            }
        
        return stats
    
    def get_node_values_sorted(self, diffused_state, limit=20):
        """Restituisce i nodi con valori più alti ordinati"""
        if isinstance(diffused_state, dict) and "error" in diffused_state:
            return []
        
        state = diffused_state.get('state', diffused_state) if isinstance(diffused_state, dict) else diffused_state
        
        if not state:
            return []
        
        # Filtra nodi con valori > 0 e ordina
        active_nodes = [(node, value) for node, value in state.items() if value > 0]
        sorted_nodes = sorted(active_nodes, key=lambda x: x[1], reverse=True)
        
        return sorted_nodes[:limit]
    
    def predictive_analysis(self, historical_groups, scc_data, corr_label="SCC"):
        """
        Analisi predittiva che correla l'evoluzione dei gruppi G con SCC o VAS.
        corr_label: "SCC" | "VAS" — usato nei testi di predizione/raccomandazioni.
        """
        if len(historical_groups) < 2 or len(scc_data) < 2:
            return {"error": "Dati insufficienti per l'analisi predittiva (minimo 2 sessioni)"}

        label = (corr_label or "SCC").strip().upper()
        if label not in ("SCC", "VAS"):
            label = "SCC"
        serie_desc = (
            "lo Score di Complessità Clinica (SCC)"
            if label == "SCC"
            else "il dolore/intensità (VAS)"
        )
        serie_breve = "complessità clinica" if label == "SCC" else "dolore/intensità (VAS)"
        
        try:
            # Calcola correlazioni
            correlations = {}
            group_keys = ['G0', 'G1', 'G2', 'G3']
            
            for key in group_keys:
                group_values = [session.get(key, 0) for session in historical_groups if isinstance(session, dict)]
                if len(group_values) == len(scc_data) and len(group_values) > 1:
                    try:
                        correlation = np.corrcoef(group_values, scc_data[:len(group_values)])[0, 1]
                        correlations[key] = correlation if not np.isnan(correlation) else 0
                    except Exception:
                        correlations[key] = 0
                else:
                    correlations[key] = 0
            
            # Calcola trend
            trends = {}
            if len(historical_groups) >= 2:
                first_session = historical_groups[0] if isinstance(historical_groups[0], dict) else {}
                last_session = historical_groups[-1] if isinstance(historical_groups[-1], dict) else {}
                
                trends['G3_change'] = last_session.get('G3', 0) - first_session.get('G3', 0)
                trends['SCC_change'] = scc_data[-1] - scc_data[0] if len(scc_data) > 1 else 0
                # Mantieni retrocompatibilità con CCC_change
                trends['CCC_change'] = trends['SCC_change']
                
                # Rapporto miglioramento (diminuzione G3 e SCC/VAS)
                g3_improvement = (first_session.get('G3', 1) - last_session.get('G3', 0)) / max(1, first_session.get('G3', 1))
                scc_improvement = (scc_data[0] - scc_data[-1]) / max(1, scc_data[0]) if len(scc_data) > 1 else 0
                trends['improvement_ratio'] = (g3_improvement + scc_improvement) / 2
            
            # Predizione outcome
            prediction = ""
            prediction_type = "info"
            
            improvement_ratio = trends.get('improvement_ratio', 0)
            if improvement_ratio > 0.2:
                prediction = f"Trend positivo: riduzione tensioni G3 e miglioramento di {serie_breve}"
                prediction_type = "success"
            elif improvement_ratio > -0.1:
                prediction = "Stabilità: mantenimento attuale del quadro clinico"
                prediction_type = "info"
            else:
                prediction = f"Attenzione: possibile peggioramento (tensioni G3 e/o {serie_breve})"
                prediction_type = "warning"
            
            # Prepara dati per grafico
            sessions_data = []
            for i, session in enumerate(historical_groups):
                if i < len(scc_data) and isinstance(session, dict):
                    sessions_data.append({
                        'session': f"S{i+1}",
                        'G0': session.get('G0', 0),
                        'G1': session.get('G1', 0),
                        'G2': session.get('G2', 0),
                        'G3': session.get('G3', 0),
                        'SCC': scc_data[i],
                        'CCC': scc_data[i],  # Retrocompatibilità
                        'session_date': session.get('session_date', ''),
                        'total_active_nodes': session.get('total_active_nodes', 0),
                    })
            
            # Raccomandazioni (testi differenziati SCC vs VAS)
            recommendations = []
            if correlations.get('G3', 0) > 0.6:
                recommendations.append(
                    f"Forte correlazione tra tensioni G3 e {serie_desc} — focus su riduzione delle zone congestionate"
                )
            if trends.get('G3_change', 0) > 0:
                recommendations.append("Aumento tensioni G3 rilevato — valutare interventi sui driver di diffusione")
            soglia_miglioramento = -1 if label == "SCC" else -0.5
            if trends.get('SCC_change', 0) < soglia_miglioramento:
                recommendations.append(
                    f"Significativo miglioramento di {serie_breve} — mantenere l'approccio attuale"
                )
            
            if not recommendations:
                recommendations.append("Continuare il monitoraggio regolare e valutare l'evoluzione")
            
            return {
                'correlations': correlations,
                'trends': trends,
                'prediction': prediction,
                'prediction_type': prediction_type,
                'sessions_data': sessions_data,
                'recommendations': recommendations,
                'sessions_analyzed': len(historical_groups),
                'scc_data_points': len(scc_data),
                'corr_label': label,
            }
            
        except Exception as e:
            return {"error": f"Errore nell'analisi predittiva: {str(e)}"}