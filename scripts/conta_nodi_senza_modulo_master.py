#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Conta quanti nodi nella tabella master NON hanno Modulo_Biomeccanico valorizzato.
Esegui dalla root: python scripts/conta_nodi_senza_modulo_master.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

def main():
    import pandas as pd
    paths = [
        os.path.join(ROOT, 'tabella_master_nodi_DEFINITIVA.csv'),
        os.path.join(ROOT, 'tabella_master_nodi_DEFINITIVA_backup.csv'),
        os.path.join(os.path.dirname(ROOT), 'tabella_master_nodi_DEFINITIVA.csv'),
    ]
    path = None
    for p in paths:
        if os.path.exists(p):
            path = p
            break
    if not path:
        print("Nessun file tabella_master trovato.")
        return
    df = pd.read_csv(path, encoding='utf-8')
    col = 'Modulo_Biomeccanico'
    if col not in df.columns:
        print(f"Colonna '{col}' non presente. Colonne: {list(df.columns)}")
        return
    # Considera "senza modulo" se: NaN, stringa vuota o solo spazi
    senza = df[col].isna() | (df[col].astype(str).str.strip() == '')
    n_tot = len(df)
    n_senza = senza.sum()
    n_con = n_tot - n_senza
    print(f"File: {path}")
    print(f"Nodi totali: {n_tot}")
    print(f"Nodi CON modulo valorizzato: {n_con}")
    print(f"Nodi SENZA modulo (vuoto/null): {n_senza}")
    if n_senza > 0:
        print("\nEsempi di nodi senza modulo:")
        esempi = df.loc[senza, 'Nome_Nodo'].head(15).tolist()
        for e in esempi:
            print(f"  - {e}")

if __name__ == "__main__":
    main()
