from __future__ import annotations

import json


def _descrizione_sintomi_testo(val, *, step1_parsed=None, transcript="", soap=None):
    """
    Normalizza descrizione_sintomi per UI/PDF: il modello può restituire str,
    dict (multi-distretto: chiave = zona, valore = testo) o list.
    Applica scrub qualità motivo S + levigatura prosa (anche su analisi già salvate).
    """

    if val is None:
        return ""
    if isinstance(val, str):
        out = val
    elif isinstance(val, dict):
        parts = []
        for k, v in val.items():
            ks = str(k).strip()
            if isinstance(v, str) and v.strip():
                parts.append(f"{ks}: {v.strip()}" if ks else v.strip())
            elif v is not None:
                parts.append(f"{ks}: {v}" if ks else str(v))
        out = " ".join(parts) if parts else ""
    elif isinstance(val, list):
        chunks = []
        for x in val:
            if x is None:
                continue
            chunks.append(x if isinstance(x, str) else _descrizione_sintomi_testo(x))
        out = "; ".join(chunks)
    else:
        out = str(val)

    out = str(out or "").strip()
    if not out:
        return ""
    # Anti-leak WHO/P2 in sintomi (coda «Da anamnesi…», nested `(AB32`, inserito da…)
    try:
        from core.storia_clinica_da_codici_apr import _strip_who_p2_leak_testo

        out = _strip_who_p2_leak_testo(out) or out
    except Exception:
        pass
    try:
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

        if skip_legacy_soap_rewriters(soap):
            return out
    except Exception:
        pass
    # Qualità motivo S (monca/grammatica/lateralità): anche con Pipeline B che salta finalizza.
    try:
        from core.soap_extract_quality import scrub_descrizione_sintomi_motivo

        _tr = str(transcript or "").strip()
        if not _tr and isinstance(step1_parsed, dict):
            _tr = str(
                step1_parsed.get("_testo_colloquio_grezzo")
                or step1_parsed.get("_testo_colloquio_per_tipo")
                or step1_parsed.get("testo_sorgente")
                or ""
            )
        out = scrub_descrizione_sintomi_motivo(
            out, transcript=_tr, step1_parsed=step1_parsed
        ) or out
    except Exception:
        try:
            from core.soap_extract_quality import ripara_prosa_motivo_s

            out = ripara_prosa_motivo_s(out, transcript=str(transcript or "")) or out
        except Exception:
            pass
    try:
        from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

        return finalizza_prosa_descrizione_sintomi(
            out,
            step1_parsed=step1_parsed,
            allow_ricompila_da_step1=False,
        )
    except Exception:
        try:
            from core.sintomi_riferiti_narrativa import depura_meta_incipit_sintomi

            return depura_meta_incipit_sintomi(out)
        except Exception:
            return out


def normalizza_soap_data(soap_data):
    """
    Normalizza ricorsivamente i dati SOAP, convertendo stringhe JSON in dizionari.
    Gestisce anche campi annidati come assessment, objective, plan, subjective.
    """

    try:
        if soap_data is None:
            return {}

        if isinstance(soap_data, str):
            try:
                soap_data = json.loads(soap_data)
            except (json.JSONDecodeError, TypeError):
                return {}

        if not isinstance(soap_data, dict):
            return {}

        for campo in ["subjective", "objective", "assessment", "plan"]:
            if campo in soap_data:
                valore = soap_data[campo]
                if isinstance(valore, str):
                    try:
                        soap_data[campo] = json.loads(valore)
                    except (json.JSONDecodeError, TypeError):
                        soap_data[campo] = {}
                elif not isinstance(soap_data[campo], dict):
                    soap_data[campo] = {}

        return soap_data
    except Exception:
        return {}

