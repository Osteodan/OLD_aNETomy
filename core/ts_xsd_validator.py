from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import List, Optional


@dataclass(frozen=True)
class XsdValidationResult:
    ok: bool
    errors: List[str]


@lru_cache(maxsize=4)
def _load_schema(xsd_path: str):
    import xmlschema  # type: ignore

    return xmlschema.XMLSchema(xsd_path)


def validate_xml_against_xsd(xml_bytes: bytes, xsd_path: str) -> XsdValidationResult:
    """
    Valida un XML contro XSD usando `xmlschema`.
    Ritorna errori "leggibili" per UI.
    """
    p = Path(xsd_path)
    if not p.exists():
        return XsdValidationResult(ok=False, errors=[f"XSD non trovato: {xsd_path}"])
    try:
        schema = _load_schema(str(p))
    except Exception as e:
        return XsdValidationResult(ok=False, errors=[f"Impossibile caricare XSD: {e}"])

    try:
        schema.validate(xml_bytes)
        return XsdValidationResult(ok=True, errors=[])
    except Exception as e:
        # xmlschema può generare errori multipli; `validate` alza al primo errore.
        return XsdValidationResult(ok=False, errors=[str(e)])

