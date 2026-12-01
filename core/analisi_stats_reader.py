"""
Lettura automatica delle statistiche di risposta Gemini (analisi SOAP).
Il file data/analisi_response_stats.jsonl viene popolato da gemini_service._log_analisi_response_stats.
Usare load_analisi_stats() per caricare i record e get_summary() per percentili e riepilogo.
"""
import json
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


def get_stats_file_path() -> Path:
    """Restituisce il path del file JSONL delle statistiche (in data/)."""
    from core.config import Config
    return Path(Config.DB_PATH).parent / "analisi_response_stats.jsonl"


def load_analisi_stats(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Carica tutte le statistiche di analisi dal file JSONL.
    Ogni riga è un JSON con: ts, tipo, response_chars, json_chars, output_tokens, json_parse_ok, duration_ms, modello.
    Ritorna lista di dizionari; file assente o vuoto → lista vuota.
    """
    file_path = path or get_stats_file_path()
    records = []
    if not file_path.exists():
        return records
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except Exception as e:
        logger.warning("Lettura file stats analisi fallita: %s", e)
    return records


def _percentile(sorted_values: List[float], p: float) -> float:
    """Calcola il percentile p (0-100) su una lista già ordinata."""
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * (p / 100)
    f = int(k)
    c = f + 1 if f + 1 < len(sorted_values) else f
    return sorted_values[f] + (k - f) * (sorted_values[c] - sorted_values[f]) if f != c else sorted_values[f]


def get_summary(stats: Optional[List[Dict[str, Any]]] = None, path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Calcola riepilogo e percentili sulle statistiche di analisi.
    Se stats è None, carica i dati da path (o da get_stats_file_path()).
    Ritorna un dizionario con:
      - n: numero record
      - per response_chars, json_chars, output_tokens, duration_ms (esclusi -1/None dove applicabile): min, max, mean, p50, p95, p99
      - json_parse_ok: conteggi true/false/other
      - per tipo (principale/evolutiva): stessi campi numerici incluso duration_ms
    """
    if stats is None:
        stats = load_analisi_stats(path=path)
    if not stats:
        return {"n": 0, "message": "Nessun record disponibile"}

    def numeric_series(key: str):
        out = []
        for r in stats:
            v = r.get(key)
            if v is not None and (not isinstance(v, int) or v >= 0):
                try:
                    out.append(float(v))
                except (TypeError, ValueError):
                    pass
        return sorted(out)

    def describe(values: List[float]) -> Dict[str, float]:
        if not values:
            return {"min": 0, "max": 0, "mean": 0, "p50": 0, "p95": 0, "p99": 0}
        n = len(values)
        return {
            "min": values[0],
            "max": values[-1],
            "mean": round(sum(values) / n, 1),
            "p50": round(_percentile(values, 50), 1),
            "p95": round(_percentile(values, 95), 1),
            "p99": round(_percentile(values, 99), 1),
        }

    json_ok = {"true": 0, "false": 0, "other": 0}
    for r in stats:
        ok = r.get("json_parse_ok")
        if ok is True:
            json_ok["true"] += 1
        elif ok is False:
            json_ok["false"] += 1
        else:
            json_ok["other"] += 1

    by_tipo = {}
    for t in ("principale", "evolutiva"):
        subset = [r for r in stats if r.get("tipo") == t]
        if not subset:
            continue
        rc = sorted([float(r["response_chars"]) for r in subset if r.get("response_chars") is not None])
        jc = sorted([float(r["json_chars"]) for r in subset if r.get("json_chars") is not None])
        ot = sorted([float(r["output_tokens"]) for r in subset if r.get("output_tokens") is not None and r.get("output_tokens") >= 0])
        dm = sorted([float(r["duration_ms"]) for r in subset if r.get("duration_ms") is not None and float(r["duration_ms"]) >= 0])
        by_tipo[t] = {
            "n": len(subset),
            "response_chars": describe(rc),
            "json_chars": describe(jc),
            "output_tokens": describe(ot),
            "duration_ms": describe(dm),
        }

    return {
        "n": len(stats),
        "response_chars": describe(numeric_series("response_chars")),
        "json_chars": describe(numeric_series("json_chars")),
        "output_tokens": describe(numeric_series("output_tokens")),
        "duration_ms": describe(numeric_series("duration_ms")),
        "json_parse_ok": json_ok,
        "by_tipo": by_tipo,
    }


def print_summary(stats: Optional[List[Dict[str, Any]]] = None, path: Optional[Path] = None) -> None:
    """Stampa un riepilogo leggibile delle statistiche (per uso in script/console)."""
    summary = get_summary(stats=stats, path=path)
    if summary.get("n", 0) == 0:
        print(summary.get("message", "Nessun dato."))
        return
    print(f"Record totali: {summary['n']}")
    print("--- response_chars ---", summary["response_chars"])
    print("--- json_chars -------", summary["json_chars"])
    print("--- output_tokens ----", summary["output_tokens"])
    print("--- duration_ms ------", summary.get("duration_ms", {}))
    print("--- json_parse_ok ----", summary["json_parse_ok"])
    if summary.get("by_tipo"):
        print("--- per tipo ---------", summary["by_tipo"])


if __name__ == "__main__":
    """Esecuzione da riga di comando: python -m core.analisi_stats_reader"""
    print_summary()
