# Prestazioni e passaggi tra pagine (Streamlit)

## Perché a volte sembra “lento”

Streamlit **riesegue l’intero script** ad ogni interazione (click, cambio pagina, widget). Non è un bug: è il modello di esecuzione. Quindi “velocità” = meno lavoro per run + meno dati da ricalcolare.

## Cosa fare prima (senza riscrivere l’app)

1. **`@st.cache_resource`** per oggetti pesanti creati una volta (connessioni, modelli caricati in memoria). Già usato in punti come `UIComponents._load_logo_*` in `ui/components.py`.
2. **`@st.cache_data`** per risultati di query/letture ripetute con gli stessi parametri (DataFrame, liste da DB).
3. **Evitare query duplicate** nella stessa pagina: una sola lettura, riuso in vari widget.
4. **File watcher**: gli script `run_*.ps1` usano già `--server.fileWatcherType none` su Windows per ridurre carico e problemi OneDrive.
5. **Produzione**: `streamlit run ... --server.fileWatcherType none` e, se serve, limitare log verbosi.

## Miglioramenti strutturali (roadmap)

- **`st.fragment`** (Streamlit ≥ 1.33): isola una parte della pagina così solo quel blocco si aggiorna quando cambiano i suoi widget, non tutta la pagina. Utile per sezioni pesanti della dashboard (grafici, tabelle) dopo un refactor mirato.
- **Spezzare `ui/dashboard.py`**: file molto grandi aumentano tempo di parsing e complessità per run; la reingegnerizzazione V2 sta già estraendo logica in `reingegnerizzazione_v2/ui/`.
- **Lazy import**: import pesanti solo dentro la funzione che ne ha bisogno (riduce cold start del primo run).

## Cosa non aspettarsi

- Transizioni “istantanee” come SPA React: Streamlit non è un’SPA; migliorare significa **ridurre il lavoro per run**, non eliminare il rerun.

## Riferimenti

- [Streamlit caching](https://docs.streamlit.io/develop/concepts/architecture/caching)
- [Fragments](https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment)
