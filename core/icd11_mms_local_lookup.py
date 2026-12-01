"""
Lookup locale su CSV generato da tools/build_icd11_mms_en_index.py (ICD-11 MMS, inglese).

Non sostituisce l'API WHO per link/verifica aggiornata; serve per ricerca veloce offline.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List, Optional

import pandas as pd

from core.config import Config

_singleton: Optional["ICD11MMSLocalLookup"] = None


def get_icd11_mms_local_lookup() -> "ICD11MMSLocalLookup":
    global _singleton
    if _singleton is None:
        _singleton = ICD11MMSLocalLookup()
    return _singleton


class ICD11MMSLocalLookup:
    def __init__(self):
        self._df: Optional[pd.DataFrame] = None
        self._error: Optional[str] = None

    def _ensure(self) -> None:
        if self._df is not None or self._error is not None:
            return
        p = Path(Config.ICD11_MMS_EN_LOOKUP_PATH)
        if not p.is_file():
            self._error = "missing"
            self._df = None
            return
        try:
            df = pd.read_csv(p, dtype=str, encoding="utf-8", on_bad_lines="skip")
            if "codice" not in df.columns or "descrizione" not in df.columns:
                self._error = "bad_columns"
                self._df = None
                return
            df["codice"] = df["codice"].astype(str).str.strip()
            df["descrizione"] = df["descrizione"].astype(str).str.strip()
            df = df[df["codice"].str.len() > 0]
            # Righe spurie da PDF (licenza, riferimenti incrociati)
            df = df[~df["codice"].str.match(r"^\d+(\.\d+)?$", na=False)]
            lowd = df["descrizione"].str.lower()
            df = df[~lowd.str.contains("creativecommons", na=False)]
            df = df[~lowd.str.contains("igo license", na=False)]
            self._df = df.drop_duplicates(subset=["codice"], keep="first")
            self._error = None
        except Exception as ex:
            self._error = str(ex)
            self._df = None

    def is_available(self) -> bool:
        self._ensure()
        return self._df is not None and not self._df.empty

    def load_error(self) -> Optional[str]:
        self._ensure()
        if self._error and self._error != "missing":
            return self._error
        return None

    def search(self, query: str, limit: int = 30) -> List[dict[str, Any]]:
        self._ensure()
        if self._df is None or self._df.empty:
            return []
        q = (query or "").strip()
        if len(q) < 2:
            return []
        # Slash tipo radius/ulna → spazio (la frase intera raramente è nel titolo MMS)
        q = re.sub(r"[\/|]+", " ", q)
        q = re.sub(r"\s+", " ", q).strip()
        qn = q.lower()
        qc = re.sub(r"[^a-zA-Z0-9.]", "", q).lower()
        c = self._df["codice"].str.lower()
        d = self._df["descrizione"].str.lower()
        mask_code = c.str.contains(re.escape(qn), na=False)
        if qc and qc != qn:
            mask_code = mask_code | c.str.contains(re.escape(qc), na=False)
        mask_desc = d.str.contains(re.escape(qn), na=False)
        mask = mask_code | mask_desc
        # Fallback: tutti i token ≥3 char devono comparire (ankle sprain → Strain or sprain of ankle)
        if not mask.any():
            tokens = [t for t in re.findall(r"[a-z0-9]{3,}", qn) if t not in {"the", "and", "for", "with", "from"}]
            if len(tokens) >= 2:
                mask_tok = d.str.contains(re.escape(tokens[0]), na=False)
                for tok in tokens[1:]:
                    mask_tok = mask_tok & d.str.contains(re.escape(tok), na=False)
                mask = mask_code | mask_tok
        sub = self._df.loc[mask].head(limit)
        return sub.to_dict("records")

    def get_exact(self, code: str) -> Optional[dict[str, Any]]:
        self._ensure()
        if self._df is None or self._df.empty:
            return None
        key = (code or "").strip().upper().replace(" ", "")
        if not key:
            return None
        hit = self._df[self._df["codice"].str.upper().str.replace(" ", "", regex=False) == key]
        if hit.empty:
            cnorm = self._df["codice"].str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
            kn = re.sub(r"[^A-Z0-9]", "", key)
            hit = self._df[cnorm == kn]
        if hit.empty:
            return None
        return hit.iloc[0].to_dict()
