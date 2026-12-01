# -*- coding: utf-8 -*-
"""
Memoria di apprendimento dal gate di conformità.

Flusso:
  violazione tipizzata → aggregazione per ``code`` (pattern)
  → stato Pending finché non supera soglia
  → Approved (promozione candidata a regola/test)

Persistenza:
  - file JSON staging in ``data/apprendimento_conformita/patterns.json``
  - opzionale riga in ``_apprendimento_ai`` se ``db_manager`` disponibile

Niente PII: solo codici violazione, hash evidenza, conteggi, messaggi tipizzati.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()

def _soglia_occorrenze() -> int:
    return int(os.getenv("ANETOMY_CONFORMITA_LEARN_MIN_HITS", "3") or "3")


def _soglia_hash_distinti() -> int:
    return int(os.getenv("ANETOMY_CONFORMITA_LEARN_MIN_HASH", "2") or "2")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _store_path() -> Path:
    override = os.getenv("ANETOMY_CONFORMITA_LEARN_PATH", "").strip()
    if override:
        return Path(override)
    return _repo_root() / "data" / "apprendimento_conformita" / "patterns.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _load_store() -> Dict[str, Any]:
    path = _store_path()
    if not path.is_file():
        return {"version": 1, "patterns": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"version": 1, "patterns": {}}
        data.setdefault("version", 1)
        data.setdefault("patterns", {})
        return data
    except Exception:
        return {"version": 1, "patterns": {}}


def _save_store(data: Dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _pattern_id(code: str) -> str:
    return f"CONF-{code}"


def registra_violazioni_apprendimento(
    violazioni: List[Dict[str, Any]],
    *,
    contesto: Optional[Dict[str, Any]] = None,
    db_manager: Any = None,
    user_id: Any = None,
) -> List[Dict[str, Any]]:
    """
    Aggiorna conteggi pattern. Ritorna lista pattern aggiornati (snapshot).
    """
    if not violazioni:
        return []
    updated: List[Dict[str, Any]] = []
    with _LOCK:
        store = _load_store()
        patterns: Dict[str, Any] = store.setdefault("patterns", {})
        for v in violazioni:
            if not isinstance(v, dict):
                continue
            code = str(v.get("code") or "").strip()
            if not code:
                continue
            pid = _pattern_id(code)
            entry = patterns.get(pid) or {
                "id": pid,
                "code": code,
                "hits": 0,
                "hashes": [],
                "severita_ultima": v.get("severita") or "soft",
                "messaggio_esempio": str(v.get("messaggio") or "")[:240],
                "stato": "Pending",
                "promosso": False,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
            entry["hits"] = int(entry.get("hits") or 0) + 1
            h = str(v.get("evidenza_hash") or "").strip()
            hashes = list(entry.get("hashes") or [])
            if h and h not in hashes:
                hashes.append(h)
                # cap memoria hash
                hashes = hashes[-40:]
            entry["hashes"] = hashes
            entry["severita_ultima"] = v.get("severita") or entry.get("severita_ultima")
            if v.get("messaggio"):
                entry["messaggio_esempio"] = str(v.get("messaggio"))[:240]
            entry["updated_at"] = _now_iso()
            if contesto:
                entry["ultimo_contesto"] = {
                    "esito": contesto.get("esito"),
                    "n_hard": contesto.get("n_hard"),
                    "n_soft": contesto.get("n_soft"),
                }
            # Auto-candidatura a Approved se soglia raggiunta (resta da validare in UI)
            n_hash = len(entry["hashes"])
            if (
                entry.get("stato") == "Pending"
                and int(entry["hits"]) >= _soglia_occorrenze()
                and n_hash >= _soglia_hash_distinti()
            ):
                entry["stato"] = "Candidate"
                entry["candidato_promozione_at"] = _now_iso()
            patterns[pid] = entry
            updated.append(dict(entry))
        store["patterns"] = patterns
        store["updated_at"] = _now_iso()
        _save_store(store)

    # Best-effort mirror in _apprendimento_ai
    if db_manager is not None and updated:
        for entry in updated:
            try:
                _mirror_db(db_manager, entry, user_id=user_id)
            except Exception:
                pass
    return updated


def _mirror_db(db_manager: Any, entry: Dict[str, Any], *, user_id: Any = None) -> None:
    """Inserisce/aggiorna una riga tipizzata in ``_apprendimento_ai`` (best-effort)."""
    conn_cm = getattr(db_manager, "get_connection", None)
    if not callable(conn_cm):
        return
    contenuto = json.dumps(
        {
            "pattern_id": entry.get("id"),
            "code": entry.get("code"),
            "hits": entry.get("hits"),
            "n_hashes": len(entry.get("hashes") or []),
            "stato": entry.get("stato"),
        },
        ensure_ascii=False,
    )
    correzione = (
        f"Regola candidata da gate conformità: {entry.get('code')}. "
        f"{entry.get('messaggio_esempio') or ''}"
    )[:500]
    tipo = f"conformita_gate:{entry.get('code')}"
    with conn_cm() as conn:
        cur = conn.cursor()
        # Evita duplicati: aggiorna se esiste stesso tipo_contenuto Pending/Candidate
        cur.execute(
            """
            SELECT id FROM _apprendimento_ai
            WHERE tipo_contenuto = ? AND stato_approvazione IN ('Pending', 'Candidate', 'Approved')
            ORDER BY id DESC LIMIT 1
            """,
            (tipo,),
        )
        row = cur.fetchone()
        if row:
            cur.execute(
                """
                UPDATE _apprendimento_ai
                SET contenuto = ?, correzione = ?, utilizzi_negativi = ?,
                    data_ultimo_utilizzo = CURRENT_TIMESTAMP,
                    stato_approvazione = ?
                WHERE id = ?
                """,
                (
                    contenuto,
                    correzione,
                    int(entry.get("hits") or 0),
                    str(entry.get("stato") or "Pending"),
                    row[0],
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO _apprendimento_ai
                (tipo_contenuto, contenuto, correzione, utilizzi_positivi, utilizzi_negativi,
                 user_id, contesto, stato_approvazione)
                VALUES (?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    tipo,
                    contenuto,
                    correzione,
                    int(entry.get("hits") or 0),
                    user_id,
                    "soap_conformita_gate",
                    str(entry.get("stato") or "Pending"),
                ),
            )
        conn.commit()


def lista_pattern(
    *,
    solo_candidati: bool = False,
    solo_approved: bool = False,
) -> List[Dict[str, Any]]:
    store = _load_store()
    items = list((store.get("patterns") or {}).values())
    if solo_candidati:
        items = [p for p in items if p.get("stato") == "Candidate"]
    if solo_approved:
        items = [p for p in items if p.get("stato") == "Approved"]
    items.sort(key=lambda p: (-int(p.get("hits") or 0), str(p.get("code") or "")))
    return items


def approva_pattern(pattern_id: str, *, note: str = "") -> Optional[Dict[str, Any]]:
    """Promuove un pattern a Approved (regola da raffinare nel catalogo/test)."""
    with _LOCK:
        store = _load_store()
        patterns = store.setdefault("patterns", {})
        entry = patterns.get(pattern_id)
        if not entry:
            return None
        entry["stato"] = "Approved"
        entry["promosso"] = True
        entry["approved_at"] = _now_iso()
        if note:
            entry["note_approvazione"] = note[:400]
        entry["updated_at"] = _now_iso()
        patterns[pattern_id] = entry
        store["patterns"] = patterns
        _save_store(store)
        return dict(entry)


def assicura_pattern_builtin(
    code: str,
    *,
    messaggio: str = "",
    severita: str = "hard",
) -> bool:
    """
    Semina (o aggiorna) un pattern catalogo come Approved.
    Ritorna True se ha scritto/aggiornato lo store.
    """
    code = (code or "").strip()
    if not code:
        return False
    pid = _pattern_id(code)
    with _LOCK:
        store = _load_store()
        patterns: Dict[str, Any] = store.setdefault("patterns", {})
        entry = patterns.get(pid)
        if entry and entry.get("stato") == "Approved" and entry.get("origine") == "builtin":
            return False
        now = _now_iso()
        if not entry:
            entry = {
                "id": pid,
                "code": code,
                "hits": 0,
                "hashes": [],
                "created_at": now,
            }
        entry["severita_ultima"] = severita
        if messaggio:
            entry["messaggio_esempio"] = messaggio[:240]
        entry["stato"] = "Approved"
        entry["promosso"] = True
        entry["origine"] = "builtin"
        entry["approved_at"] = entry.get("approved_at") or now
        entry["updated_at"] = now
        patterns[pid] = entry
        store["patterns"] = patterns
        store["updated_at"] = now
        _save_store(store)
    return True


def regole_hard_da_apprendimento() -> Dict[str, str]:
    """
    Mappa code → severità forzata per pattern Approved + catalogo builtin.
    """
    out: Dict[str, str] = {}
    try:
        from core.soap_conformita_regole import severita_builtin

        out.update(severita_builtin())
    except Exception:
        pass
    for p in lista_pattern(solo_approved=True):
        code = str(p.get("code") or "")
        if code:
            out[code] = "hard"
    return out


def reset_store_for_tests() -> None:
    """Solo test: svuota lo store file."""
    with _LOCK:
        path = _store_path()
        if path.is_file():
            path.unlink()
        parent = path.parent
        if parent.is_dir() and not any(parent.iterdir()):
            try:
                parent.rmdir()
            except Exception:
                pass
