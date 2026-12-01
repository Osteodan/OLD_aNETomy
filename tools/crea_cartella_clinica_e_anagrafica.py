#!/usr/bin/env python3
"""
Crea nella root del progetto la cartella **aNETomy_Clinica_e_Anagrafica** con:
- codice per app Clinica e app Anagrafica
- asset in root (network.xlsx, loghi, mappature se presenti)
- struttura data/backups/logs e cartelle consensi/contratti

Script unico per generare la cartella di deploy Clinica + Anagrafica (vedi docstring in cima al file).
con PROFILE=doppia_app (default nello script principale).

Esegui dalla root: python tools/crea_cartella_clinica_e_anagrafica.py
"""
from __future__ import print_function

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import prepara_cartella_AI_Clinic as prep

if __name__ == "__main__":
    prep.PROFILE = "doppia_app"
    prep.main()
