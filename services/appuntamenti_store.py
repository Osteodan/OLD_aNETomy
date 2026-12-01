"""
Store appuntamenti (fonte unica clinica DB) per Agenda Smart e Portale paziente.

Privacy: solo codice_paziente + slot temporali/stato/note operative.
Nomi e CF restano in Anagrafica e si arricchiscono solo in UI Smart.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Mapping, Optional, Tuple

STATI_VALIDI = frozenset(
    {"confermato", "da_confermare", "annullato", "completato"}
)
STATI_ATTIVI = frozenset({"confermato", "da_confermare", "completato"})
STATI_VISIBILI_PORTALE = frozenset(
    {"confermato", "da_confermare", "completato", "annullato"}
)
# Risposta paziente (campo dedicato; non confondere con ``stato`` operatore)
RISPOSTE_PAZIENTE = frozenset(
    {"confermato", "annullato", "spostamento_richiesto"}
)
RISPOSTA_PAZIENTE_LABEL = {
    "confermato": "Confermato paziente",
    "annullato": "Annullato paziente",
    "spostamento_richiesto": "Spostamento richiesto",
}

# Fascia studio default (facile da cambiare / in futuro da config)
AGENDA_GIORNO_INIZIO = "08:00"
AGENDA_GIORNO_FINE = "20:00"
AGENDA_STEP_MINUTI = 5  # griglia oraria / snap inizio e durata
AGENDA_GAP_MIN_LIBERO = 5  # mostra gap solo se >= step
# UI «Mostra slot liberi»: orari di inizio tipici (non il gap intero come «uno slot»)
AGENDA_SLOT_INIZIO_STEP = 30
AGENDA_SLOT_DURATA_UI = 60  # durata visita proposta se manca trattamento default
AGENDA_SLOT_DURATA_UI_MAX = 90

# Palette touch-friendly (hex) — scelta in Impostazioni trattamenti
PALETTE_COLORI = (
    "#3b82f6",  # blu
    "#20c997",  # teal
    "#a855f7",  # viola
    "#f59e0b",  # ambra
    "#ef4444",  # rosso
    "#ec4899",  # rosa
    "#14b8a6",  # aqua
    "#84cc16",  # lime
)
COLORE_NEUTRO = "#94a3b8"

DEFAULT_TRATTAMENTI = (
    ("Prima visita", 60, "#3b82f6"),
    ("Controllo", 45, "#20c997"),
    ("Manutenzione", 30, "#a855f7"),
)


def normalizza_colore(value: Optional[str], *, default: str = COLORE_NEUTRO) -> str:
    raw = (value or "").strip().lower()
    if not raw:
        return default
    if not raw.startswith("#"):
        raw = "#" + raw
    if len(raw) == 4 and all(c in "0123456789abcdef#" for c in raw):
        raw = "#" + "".join(ch * 2 for ch in raw[1:])
    if len(raw) == 7 and all(c in "0123456789abcdef#" for c in raw):
        # accetta qualsiasi hex valido; preferisci palette se match
        for p in PALETTE_COLORI:
            if p.lower() == raw:
                return p
        return raw
    return default


class OverlapError(ValueError):
    """Appuntamento in conflitto con uno già presente."""

    def __init__(
        self,
        message: str,
        *,
        conflitto: Optional[Dict[str, Any]] = None,
        suggerimento_ora: Optional[str] = None,
        suggerimento_durata: Optional[int] = None,
        suggerimento_prima: Optional[str] = None,
    ):
        super().__init__(message)
        self.conflitto = conflitto
        self.confitto = conflitto  # alias legacy typo
        self.suggerimento_ora = (suggerimento_ora or "").strip()[:5] or None
        self.suggerimento_durata = (
            int(suggerimento_durata) if suggerimento_durata is not None else None
        )
        self.suggerimento_prima = (suggerimento_prima or "").strip()[:5] or None


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(cur: sqlite3.Cursor, table: str, column: str, decl: str) -> None:
    cur.execute(f"PRAGMA table_info({table})")
    cols = {str(r[1]) for r in cur.fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def ensure_appuntamenti_table(db_path: str) -> None:
    if not db_path:
        return
    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS appuntamenti (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codice_paziente TEXT NOT NULL,
                inizio TEXT NOT NULL,
                fine TEXT,
                durata_minuti INTEGER NOT NULL DEFAULT 60,
                stato TEXT NOT NULL DEFAULT 'confermato',
                note TEXT,
                sede TEXT,
                operatore_id INTEGER,
                creato_da INTEGER,
                creato_il TEXT DEFAULT CURRENT_TIMESTAMP,
                aggiornato_il TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_column(cur, "appuntamenti", "trattamento_id", "INTEGER")
        _ensure_column(cur, "appuntamenti", "trattamento_nome", "TEXT")
        _ensure_column(cur, "appuntamenti", "trattamento_colore", "TEXT")
        _ensure_column(cur, "appuntamenti", "risposta_paziente", "TEXT")
        _ensure_column(cur, "appuntamenti", "risposta_paziente_il", "TEXT")
        _ensure_column(cur, "appuntamenti", "nota_paziente", "TEXT")
        # Legacy: collega appuntamenti orfani al creatore
        try:
            cur.execute(
                """
                UPDATE appuntamenti
                SET operatore_id = creato_da
                WHERE operatore_id IS NULL AND creato_da IS NOT NULL
                """
            )
        except Exception:
            pass
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_appuntamenti_inizio "
            "ON appuntamenti(inizio)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_appuntamenti_paziente_inizio "
            "ON appuntamenti(codice_paziente, inizio)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_appuntamenti_operatore_inizio "
            "ON appuntamenti(operatore_id, inizio)"
        )
        conn.commit()
    finally:
        conn.close()
    ensure_trattamenti_table(db_path)
    ensure_agenda_settings_table(db_path)
    ensure_pause_table(db_path)


# ISO weekday: lun=0 … dom=6. Default lun–ven.
DEFAULT_GIORNI_LAVORATIVI = (0, 1, 2, 3, 4)
GIORNI_LABEL_IT = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
GIORNI_SETTIMANA_IT = (
    "Lunedì",
    "Martedì",
    "Mercoledì",
    "Giovedì",
    "Venerdì",
    "Sabato",
    "Domenica",
)
MESI_IT = (
    "",
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)


def format_giorno_umano(
    giorno: str,
    *,
    oggi: Optional[date] = None,
) -> str:
    """
    Etichetta leggibile: «Oggi · dom 11/10», «Domani · lun 12/10»,
    «Dopodomani · mar 13/10», altrimenti «Lunedì 12 ottobre».
    """
    raw = (giorno or "").strip()[:10]
    if len(raw) != 10:
        return raw or "—"
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return raw
    ref = oggi or date.today()
    wd = d.weekday()
    corto = GIORNI_LABEL_IT[wd]
    dm = f"{d.day:02d}/{d.month:02d}"
    delta = (d - ref).days
    if delta == 0:
        return f"Oggi · {corto} {dm}"
    if delta == 1:
        return f"Domani · {corto} {dm}"
    if delta == 2:
        return f"Dopodomani · {corto} {dm}"
    if delta == -1:
        return f"Ieri · {corto} {dm}"
    lungo = GIORNI_SETTIMANA_IT[wd]
    mese = MESI_IT[d.month]
    if d.year != ref.year:
        return f"{lungo} {d.day} {mese} {d.year}"
    return f"{lungo} {d.day} {mese}"


def _fmt_giorno_corto(giorno: str) -> str:
    """DD/MM da YYYY-MM-DD."""
    raw = (giorno or "").strip()[:10]
    if len(raw) != 10:
        return raw
    return f"{raw[8:10]}/{raw[5:7]}"


def _normalize_giorni_lavorativi(raw: Any) -> List[int]:
    """Parse '0,1,2,3,4' / list / bitmask → lista weekday ISO unici ordinati."""
    if raw is None or raw == "":
        return list(DEFAULT_GIORNI_LAVORATIVI)
    if isinstance(raw, (list, tuple, set, frozenset)):
        vals = []
        for x in raw:
            try:
                v = int(x)
            except (TypeError, ValueError):
                continue
            if 0 <= v <= 6:
                vals.append(v)
        out = sorted(set(vals))
        return out or list(DEFAULT_GIORNI_LAVORATIVI)
    s = str(raw).strip()
    if re.fullmatch(r"[01]{7}", s):
        return [i for i, ch in enumerate(s) if ch == "1"] or list(DEFAULT_GIORNI_LAVORATIVI)
    vals = []
    for part in re.split(r"[,;\s]+", s):
        if not part:
            continue
        try:
            v = int(part)
        except ValueError:
            continue
        if 0 <= v <= 6:
            vals.append(v)
    out = sorted(set(vals))
    return out or list(DEFAULT_GIORNI_LAVORATIVI)


def _giorni_to_storage(giorni: Any) -> str:
    return ",".join(str(i) for i in _normalize_giorni_lavorativi(giorni))


def ensure_agenda_settings_table(db_path: str) -> None:
    if not db_path:
        return
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS agenda_operatore_settings (
                operatore_id INTEGER PRIMARY KEY,
                giorno_inizio TEXT NOT NULL DEFAULT '08:00',
                giorno_fine TEXT NOT NULL DEFAULT '20:00',
                giorni_lavorativi TEXT NOT NULL DEFAULT '0,1,2,3,4',
                aggiornato_il TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_column(
            cur,
            "agenda_operatore_settings",
            "giorni_lavorativi",
            "TEXT NOT NULL DEFAULT '0,1,2,3,4'",
        )
        conn.commit()
    finally:
        conn.close()


def get_preferenze_operatore(db_path: str, operatore_id: int) -> Dict[str, Any]:
    """Orario + giorni lavorativi per operatore (default lun–ven 08–20)."""
    ensure_agenda_settings_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT giorno_inizio, giorno_fine, giorni_lavorativi
            FROM agenda_operatore_settings WHERE operatore_id = ?
            """,
            (int(operatore_id),),
        )
        row = cur.fetchone()
        if not row:
            giorni = list(DEFAULT_GIORNI_LAVORATIVI)
            return {
                "inizio": AGENDA_GIORNO_INIZIO,
                "fine": AGENDA_GIORNO_FINE,
                "giorni": giorni,
                "giorni_set": frozenset(giorni),
            }
        giorni = _normalize_giorni_lavorativi(row[2] if len(row) > 2 else None)
        return {
            "inizio": snap_ora_hhmm(str(row[0] or AGENDA_GIORNO_INIZIO)),
            "fine": snap_ora_hhmm(str(row[1] or AGENDA_GIORNO_FINE)),
            "giorni": giorni,
            "giorni_set": frozenset(giorni),
        }
    finally:
        conn.close()


def is_giorno_lavorativo(
    prefs_or_giorni: Any,
    giorno: Any,
) -> bool:
    """True se ``giorno`` (date|str) è nei giorni lavorativi dell'operatore."""
    if isinstance(prefs_or_giorni, Mapping):
        gset = prefs_or_giorni.get("giorni_set")
        if gset is None:
            gset = frozenset(_normalize_giorni_lavorativi(prefs_or_giorni.get("giorni")))
    else:
        gset = frozenset(_normalize_giorni_lavorativi(prefs_or_giorni))
    if isinstance(giorno, date):
        d = giorno
    else:
        try:
            d = date.fromisoformat(str(giorno or "")[:10])
        except ValueError:
            return False
    return d.weekday() in gset


def prossimo_giorno_lavorativo(
    prefs_or_giorni: Any,
    giorno: Any,
    *,
    max_ahead: int = 60,
) -> Optional[date]:
    """Primo giorno lavorativo on/after ``giorno`` (incluso)."""
    if isinstance(giorno, date):
        d = giorno
    else:
        try:
            d = date.fromisoformat(str(giorno or "")[:10])
        except ValueError:
            return None
    for i in range(max(1, int(max_ahead) + 1)):
        cand = d + timedelta(days=i)
        if is_giorno_lavorativo(prefs_or_giorni, cand):
            return cand
    return None


def get_fascia_operatore(db_path: str, operatore_id: int) -> Dict[str, Any]:
    """Compat: inizio/fine + giorni lavorativi."""
    return get_preferenze_operatore(db_path, operatore_id)


def set_preferenze_operatore(
    db_path: str,
    operatore_id: int,
    *,
    giorno_inizio: Optional[str] = None,
    giorno_fine: Optional[str] = None,
    giorni: Optional[Any] = None,
) -> Dict[str, Any]:
    ensure_agenda_settings_table(db_path)
    cur_f = get_preferenze_operatore(db_path, int(operatore_id))
    ini = snap_ora_hhmm(giorno_inizio or cur_f["inizio"])
    fine = snap_ora_hhmm(giorno_fine or cur_f["fine"])
    if fine <= ini:
        raise ValueError("L'orario di fine deve essere dopo l'inizio.")
    g_list = (
        _normalize_giorni_lavorativi(giorni)
        if giorni is not None
        else list(cur_f["giorni"])
    )
    if not g_list:
        raise ValueError("Seleziona almeno un giorno lavorativo.")
    g_store = _giorni_to_storage(g_list)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO agenda_operatore_settings
                (operatore_id, giorno_inizio, giorno_fine, giorni_lavorativi, aggiornato_il)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(operatore_id) DO UPDATE SET
                giorno_inizio = excluded.giorno_inizio,
                giorno_fine = excluded.giorno_fine,
                giorni_lavorativi = excluded.giorni_lavorativi,
                aggiornato_il = excluded.aggiornato_il
            """,
            (int(operatore_id), ini, fine, g_store, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "inizio": ini,
        "fine": fine,
        "giorni": g_list,
        "giorni_set": frozenset(g_list),
    }


def set_fascia_operatore(
    db_path: str,
    operatore_id: int,
    *,
    giorno_inizio: Optional[str] = None,
    giorno_fine: Optional[str] = None,
    giorni: Optional[Any] = None,
) -> Dict[str, Any]:
    return set_preferenze_operatore(
        db_path,
        operatore_id,
        giorno_inizio=giorno_inizio,
        giorno_fine=giorno_fine,
        giorni=giorni,
    )


def ensure_pause_table(db_path: str) -> None:
    if not db_path:
        return
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS agenda_pause_operatore (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                operatore_id INTEGER NOT NULL,
                etichetta TEXT,
                ora_inizio TEXT NOT NULL,
                ora_fine TEXT NOT NULL,
                giorni TEXT,
                attivo INTEGER NOT NULL DEFAULT 1,
                creato_il TEXT DEFAULT CURRENT_TIMESTAMP,
                aggiornato_il TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_agenda_pause_operatore "
            "ON agenda_pause_operatore(operatore_id, attivo)"
        )
        conn.commit()
    finally:
        conn.close()


def _pausa_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    giorni_raw = d.get("giorni")
    # NULL/empty = tutti i giorni lavorativi dell'operatore (applicata a ogni weekday)
    if giorni_raw is None or str(giorni_raw).strip() == "":
        giorni = None
    else:
        giorni = _normalize_giorni_lavorativi(giorni_raw)
    return {
        "id": int(d["id"]),
        "operatore_id": int(d["operatore_id"]),
        "etichetta": (str(d.get("etichetta") or "").strip() or "Pausa"),
        "ora_inizio": snap_ora_hhmm(str(d.get("ora_inizio") or "13:00")),
        "ora_fine": snap_ora_hhmm(str(d.get("ora_fine") or "14:00")),
        "giorni": giorni,
        "attivo": bool(d.get("attivo", 1)),
    }


def list_pause_operatore(
    db_path: str,
    operatore_id: int,
    *,
    solo_attive: bool = True,
) -> List[Dict[str, Any]]:
    ensure_pause_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        if solo_attive:
            cur.execute(
                """
                SELECT * FROM agenda_pause_operatore
                WHERE operatore_id = ? AND attivo = 1
                ORDER BY ora_inizio ASC, id ASC
                """,
                (int(operatore_id),),
            )
        else:
            cur.execute(
                """
                SELECT * FROM agenda_pause_operatore
                WHERE operatore_id = ?
                ORDER BY attivo DESC, ora_inizio ASC, id ASC
                """,
                (int(operatore_id),),
            )
        return [_pausa_row(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_pausa(db_path: str, pausa_id: int) -> Optional[Dict[str, Any]]:
    ensure_pause_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM agenda_pause_operatore WHERE id = ?",
            (int(pausa_id),),
        )
        row = cur.fetchone()
        return _pausa_row(row) if row else None
    finally:
        conn.close()


def crea_pausa_operatore(
    db_path: str,
    operatore_id: int,
    *,
    ora_inizio: str,
    ora_fine: str,
    etichetta: Optional[str] = None,
    giorni: Optional[Any] = None,
) -> Dict[str, Any]:
    ensure_pause_table(db_path)
    ini = snap_ora_hhmm(ora_inizio)
    fine = snap_ora_hhmm(ora_fine)
    if fine <= ini:
        raise ValueError("La fine della pausa deve essere dopo l'inizio.")
    et = (etichetta or "").strip()[:80] or "Pausa"
    # None = tutti i giorni; lista vuota non ammessa → None
    if giorni is None:
        g_store = None
    else:
        g_list = _normalize_giorni_lavorativi(giorni)
        g_store = _giorni_to_storage(g_list) if g_list else None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO agenda_pause_operatore
                (operatore_id, etichetta, ora_inizio, ora_fine, giorni, attivo, creato_il, aggiornato_il)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (int(operatore_id), et, ini, fine, g_store, now, now),
        )
        pid = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    out = get_pausa(db_path, pid)
    if not out:
        raise RuntimeError("Pausa non leggibile dopo creazione")
    return out


def aggiorna_pausa_operatore(
    db_path: str,
    pausa_id: int,
    *,
    operatore_id: Optional[int] = None,
    ora_inizio: Optional[str] = None,
    ora_fine: Optional[str] = None,
    etichetta: Optional[str] = None,
    giorni: Optional[Any] = None,
    attivo: Optional[bool] = None,
) -> Dict[str, Any]:
    ensure_pause_table(db_path)
    cur_p = get_pausa(db_path, int(pausa_id))
    if not cur_p:
        raise ValueError("Pausa non trovata")
    if operatore_id is not None and int(cur_p["operatore_id"]) != int(operatore_id):
        raise ValueError("Pausa non dell'operatore")
    ini = snap_ora_hhmm(ora_inizio or cur_p["ora_inizio"])
    fine = snap_ora_hhmm(ora_fine or cur_p["ora_fine"])
    if fine <= ini:
        raise ValueError("La fine della pausa deve essere dopo l'inizio.")
    if etichetta is None:
        et = cur_p["etichetta"] or "Pausa"
    else:
        et = (etichetta or "").strip()[:80] or "Pausa"
    # giorni=None → lascia invariato; [] / "" → tutti i giorni; lista → solo quelli
    g_store: Optional[str]
    if giorni is None:
        g_cur = cur_p.get("giorni")
        g_store = _giorni_to_storage(g_cur) if g_cur is not None else None
    elif giorni == [] or giorni == "":
        g_store = None
    else:
        g_store = _giorni_to_storage(giorni)
    att = int(cur_p["attivo"] if attivo is None else bool(attivo))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE agenda_pause_operatore
            SET etichetta = ?, ora_inizio = ?, ora_fine = ?, giorni = ?,
                attivo = ?, aggiornato_il = ?
            WHERE id = ?
            """,
            (et, ini, fine, g_store, att, now, int(pausa_id)),
        )
        conn.commit()
    finally:
        conn.close()
    out = get_pausa(db_path, int(pausa_id))
    if not out:
        raise ValueError("Pausa non leggibile dopo aggiornamento")
    return out


def elimina_pausa_operatore(
    db_path: str,
    pausa_id: int,
    *,
    operatore_id: Optional[int] = None,
) -> bool:
    ensure_pause_table(db_path)
    cur_p = get_pausa(db_path, int(pausa_id))
    if not cur_p:
        return False
    if operatore_id is not None and int(cur_p["operatore_id"]) != int(operatore_id):
        raise ValueError("Pausa non dell'operatore")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM agenda_pause_operatore WHERE id = ?",
            (int(pausa_id),),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def pause_per_giorno(
    db_path: str,
    operatore_id: int,
    giorno: str,
) -> List[Dict[str, Any]]:
    """
    Pause attive che valgono quel giorno (weekday).
    ``giorni`` NULL = tutti i weekday; altrimenti solo quelli elencati.
    (Il filtro «giorno lavorativo» resta a carico del caller.)
    """
    day = (giorno or "").strip()[:10]
    if len(day) != 10:
        return []
    try:
        wd = date.fromisoformat(day).weekday()
    except ValueError:
        return []
    out: List[Dict[str, Any]] = []
    for p in list_pause_operatore(db_path, int(operatore_id), solo_attive=True):
        g = p.get("giorni")
        if g is not None and wd not in g:
            continue
        ini = p["ora_inizio"]
        fine = p["ora_fine"]
        out.append(
            {
                **p,
                "inizio": f"{day} {ini}:00",
                "fine": f"{day} {fine}:00",
                "is_pausa": True,
            }
        )
    out.sort(key=lambda x: x["inizio"])
    return out


def ensure_trattamenti_table(db_path: str) -> None:
    if not db_path:
        return
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS agenda_trattamenti (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                durata_minuti INTEGER NOT NULL DEFAULT 60,
                colore TEXT NOT NULL DEFAULT '#94a3b8',
                attivo INTEGER NOT NULL DEFAULT 1,
                ordine INTEGER NOT NULL DEFAULT 0,
                operatore_id INTEGER,
                creato_il TEXT DEFAULT CURRENT_TIMESTAMP,
                aggiornato_il TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_column(cur, "agenda_trattamenti", "colore", "TEXT")
        _ensure_column(cur, "agenda_trattamenti", "operatore_id", "INTEGER")
        # Backfill colori mancanti su voci legacy
        cur.execute(
            "SELECT id, colore FROM agenda_trattamenti WHERE colore IS NULL OR TRIM(colore) = ''"
        )
        for rid, _ in cur.fetchall():
            col = PALETTE_COLORI[int(rid) % len(PALETTE_COLORI)]
            cur.execute(
                "UPDATE agenda_trattamenti SET colore = ? WHERE id = ?",
                (col, int(rid)),
            )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_agenda_trattamenti_operatore "
            "ON agenda_trattamenti(operatore_id)"
        )
        conn.commit()
    finally:
        conn.close()


def ensure_trattamenti_operatore(db_path: str, operatore_id: int) -> List[Dict[str, Any]]:
    """
    Trattamenti personali per operatore.
    Migrazione: orfani (operatore_id NULL) → assegnati al primo utente che apre l'agenda;
    utenti successivi ricevono un clone dei default.
    """
    ensure_trattamenti_table(db_path)
    oid = int(operatore_id)
    own = list_trattamenti(db_path, operatore_id=oid, solo_attivi=False, _ensure=False)
    if own:
        return [t for t in own if t.get("attivo")] or own

    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM agenda_trattamenti WHERE operatore_id IS NULL"
        )
        n_orphans = int(cur.fetchone()[0] or 0)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if n_orphans > 0:
            cur.execute(
                "UPDATE agenda_trattamenti SET operatore_id = ?, aggiornato_il = ? "
                "WHERE operatore_id IS NULL",
                (oid, now),
            )
            conn.commit()
        else:
            for i, (nome, dur, col) in enumerate(DEFAULT_TRATTAMENTI):
                cur.execute(
                    """
                    INSERT INTO agenda_trattamenti
                        (nome, durata_minuti, colore, attivo, ordine, operatore_id,
                         creato_il, aggiornato_il)
                    VALUES (?, ?, ?, 1, ?, ?, ?, ?)
                    """,
                    (
                        nome,
                        int(dur),
                        normalizza_colore(col),
                        i,
                        oid,
                        now,
                        now,
                    ),
                )
            conn.commit()
    finally:
        conn.close()
    return list_trattamenti(db_path, operatore_id=oid, solo_attivi=True, _ensure=False)


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    colore = normalizza_colore(d.get("trattamento_colore"), default=COLORE_NEUTRO)
    rip = (d.get("risposta_paziente") or "").strip().lower() or None
    if rip and rip not in RISPOSTE_PAZIENTE:
        rip = None
    inizio = str(d["inizio"] or "")
    return {
        "id": int(d["id"]),
        "codice_paziente": str(d["codice_paziente"] or "").strip(),
        "inizio": inizio,
        "fine": str(d["fine"] or "") if d.get("fine") else None,
        "data": inizio[:10] if len(inizio) >= 10 else "",
        "ora": inizio[11:16] if len(inizio) >= 16 else "",
        "durata_minuti": int(d["durata_minuti"] or 60),
        "stato": str(d["stato"] or "confermato"),
        "note": (d.get("note") or None),
        "sede": (d.get("sede") or None),
        "trattamento_id": d.get("trattamento_id"),
        "trattamento_nome": (d.get("trattamento_nome") or None),
        "trattamento_colore": colore,
        "risposta_paziente": rip,
        "risposta_paziente_il": (d.get("risposta_paziente_il") or None),
        "nota_paziente": (d.get("nota_paziente") or None),
        "risposta_paziente_label": RISPOSTA_PAZIENTE_LABEL.get(rip or "", None),
        "operatore_id": d.get("operatore_id"),
        "creato_da": d.get("creato_da"),
        "creato_il": d.get("creato_il"),
        "aggiornato_il": d.get("aggiornato_il"),
    }


class AppuntamentoPazienteError(ValueError):
    """Azione portale paziente non consentita (ACL, passato, stato)."""


def risposta_paziente_appuntamento(
    db_path: str,
    appuntamento_id: int,
    *,
    codice_paziente: str,
    azione: str,
    nota: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Azioni paziente su appuntamento futuro proprio.

    ``azione``: ``confermato`` | ``annullato`` | ``spostamento_richiesto``.
    Aggiorna ``risposta_paziente`` (+ timestamp/nota) e sincronizza ``stato`` dove serve.
    """
    ensure_appuntamenti_table(db_path)
    pid = (codice_paziente or "").strip()
    act = (azione or "").strip().lower()
    if not pid:
        raise AppuntamentoPazienteError("codice_paziente mancante")
    if act not in RISPOSTE_PAZIENTE:
        raise AppuntamentoPazienteError("azione non valida")
    existing = get_appuntamento(db_path, int(appuntamento_id))
    if not existing:
        raise AppuntamentoPazienteError("Appuntamento non trovato")
    if (existing.get("codice_paziente") or "").strip() != pid:
        raise AppuntamentoPazienteError("Appuntamento non appartenente al paziente")
    if (existing.get("stato") or "") == "annullato":
        raise AppuntamentoPazienteError("Appuntamento già annullato")
    inizio = str(existing.get("inizio") or "")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if len(inizio) >= 16 and inizio[:19] < now:
        raise AppuntamentoPazienteError("Non puoi modificare un appuntamento passato")

    nota_eff = (nota or "").strip()[:200] or None
    if act == "confermato":
        st_new = "confermato"
        nota_save = existing.get("nota_paziente")
    elif act == "annullato":
        st_new = "annullato"
        nota_save = nota_eff or existing.get("nota_paziente")
    else:  # spostamento_richiesto
        st_new = "da_confermare"
        nota_save = nota_eff

    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE appuntamenti
            SET stato = ?,
                risposta_paziente = ?,
                risposta_paziente_il = ?,
                nota_paziente = ?,
                aggiornato_il = ?
            WHERE id = ? AND codice_paziente = ?
            """,
            (st_new, act, now, nota_save, now, int(appuntamento_id), pid),
        )
        if cur.rowcount <= 0:
            conn.commit()
            raise AppuntamentoPazienteError("Aggiornamento non riuscito")
        conn.commit()
    finally:
        conn.close()
    out = get_appuntamento(db_path, int(appuntamento_id))
    if not out:
        raise AppuntamentoPazienteError("Appuntamento non leggibile dopo aggiornamento")
    return out


def _trattamento_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    oid = d.get("operatore_id")
    return {
        "id": int(d["id"]),
        "nome": str(d["nome"] or "").strip(),
        "durata_minuti": int(d["durata_minuti"] or 60),
        "colore": normalizza_colore(d.get("colore"), default=COLORE_NEUTRO),
        "attivo": bool(d.get("attivo")),
        "ordine": int(d.get("ordine") or 0),
        "operatore_id": int(oid) if oid is not None else None,
    }


def snap_minuti(value: int, *, step: int = AGENDA_STEP_MINUTI) -> int:
    """Arrotonda i minuti al multiplo di ``step`` più vicino (min 1×step)."""
    st = max(1, int(step or AGENDA_STEP_MINUTI))
    try:
        v = int(value)
    except (TypeError, ValueError):
        v = st
    if v <= 0:
        return st
    return max(st, int(round(v / st) * st))


def snap_ora_hhmm(ora: str, *, step: int = AGENDA_STEP_MINUTI) -> str:
    """Snap HH:MM (o HH:MM:SS) a multipli di ``step`` minuti."""
    o = (ora or "").strip() or "09:00"
    if len(o) >= 8:
        o = o[:5]
    try:
        hh, mm = o.split(":")[:2]
        total = int(hh) * 60 + int(mm)
    except (ValueError, TypeError):
        total = 9 * 60
    snapped = snap_minuti(total, step=step)
    # evita 24:00
    snapped = min(snapped, 23 * 60 + (60 - max(1, int(step or 5))))
    return f"{snapped // 60:02d}:{snapped % 60:02d}"


def _parse_inizio(data: str, ora: str) -> str:
    d = (data or "").strip()
    o = snap_ora_hhmm(ora or "09:00")
    o = f"{o}:00"
    dt = datetime.strptime(f"{d} {o}", "%Y-%m-%d %H:%M:%S")
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _fine_from_inizio(inizio: str, durata_minuti: int) -> str:
    dt = datetime.strptime(inizio[:19], "%Y-%m-%d %H:%M:%S")
    dur = snap_minuti(int(durata_minuti or 60))
    return (dt + timedelta(minutes=dur)).strftime("%Y-%m-%d %H:%M:%S")


def _interval_end(row: Dict[str, Any]) -> str:
    fine = row.get("fine")
    if fine:
        return str(fine)[:19]
    return _fine_from_inizio(
        str(row.get("inizio") or "")[:19], int(row.get("durata_minuti") or 60)
    )


def intervals_overlap(a0: str, a1: str, b0: str, b1: str) -> bool:
    """True se [a0, a1) e [b0, b1) si sovrappongono (stringhe YYYY-MM-DD HH:MM:SS)."""
    return (a0[:19] < b1[:19]) and (b0[:19] < a1[:19])


def _same_operatore(a: Any, b: Any) -> bool:
    """Overlap solo nello stesso operatore (None non collide con un operatore distinto)."""
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return int(a) == int(b)
    except (TypeError, ValueError):
        return False


def flag_overlapping_appointments(
    items: List[Dict[str, Any]],
    *,
    against: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Marca ``sovrapposto=True`` sugli appuntamenti attivi in conflitto
    (solo stesso ``operatore_id``).
    """
    peers = against if against is not None else items
    active_peers: List[Tuple[Any, Any, str, str]] = []
    for r in peers or []:
        if (r.get("stato") or "") == "annullato":
            continue
        inizio = str(r.get("inizio") or "")[:19]
        if len(inizio) < 16:
            continue
        rid = r.get("id")
        if rid is None:
            continue
        active_peers.append((rid, r.get("operatore_id"), inizio, _interval_end(r)))

    out: List[Dict[str, Any]] = []
    n_conflict = 0
    for r in items or []:
        row = dict(r)
        sovr = False
        if (row.get("stato") or "") != "annullato":
            rid = row.get("id")
            a0 = str(row.get("inizio") or "")[:19]
            a_op = row.get("operatore_id")
            if rid is not None and len(a0) >= 16:
                a1 = _interval_end(row)
                for pid, p_op, b0, b1 in active_peers:
                    if int(pid) == int(rid):
                        continue
                    if not _same_operatore(a_op, p_op):
                        continue
                    if intervals_overlap(a0, a1, b0, b1):
                        sovr = True
                        break
        row["sovrapposto"] = sovr
        if sovr:
            n_conflict += 1
        out.append(row)
    return out, n_conflict


def find_overlap(
    db_path: str,
    inizio: str,
    fine: str,
    *,
    exclude_id: Optional[int] = None,
    operatore_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Overlap con appuntamenti o pause dello stesso ``operatore_id``.

    Usa sempre il giorno di ``inizio`` (data richiesta), mai solo l'ora.
    ``exclude_id`` esclude l'appuntamento in modifica.
    """
    ensure_appuntamenti_table(db_path)
    day = (inizio or "")[:10]
    if len(day) != 10:
        return None
    rows = list_appuntamenti_giorno(
        db_path, day, includi_annullati=False, operatore_id=operatore_id
    )
    a0 = inizio[:19]
    a1 = fine[:19]
    for r in rows:
        if r.get("stato") == "annullato":
            continue
        if exclude_id is not None and int(r["id"]) == int(exclude_id):
            continue
        if not _same_operatore(operatore_id, r.get("operatore_id")):
            continue
        b0 = str(r.get("inizio") or "")[:19]
        # Difesa: ignora righe fuori dal giorno richiesto (solo ora non basta)
        if b0[:10] != day:
            continue
        b1 = _interval_end(r)
        if a0 < b1 and b0 < a1:
            return r
    if operatore_id is not None:
        for p in pause_per_giorno(db_path, int(operatore_id), day):
            b0 = str(p.get("inizio") or "")[:19]
            b1 = str(p.get("fine") or "")[:19]
            if b0[:10] != day:
                continue
            if a0 < b1 and b0 < a1:
                return {
                    "id": None,
                    "is_pausa": True,
                    "etichetta": p.get("etichetta") or "Pausa",
                    "inizio": b0,
                    "fine": b1,
                    "codice_paziente": p.get("etichetta") or "Pausa",
                    "operatore_id": int(operatore_id),
                }
    return None


def _busy_intervals_giorno(
    db_path: str,
    giorno: str,
    *,
    exclude_id: Optional[int] = None,
    operatore_id: Optional[int] = None,
) -> List[Tuple[str, str]]:
    """Intervalli [inizio, fine) attivi del giorno: appuntamenti + pause."""
    rows = list_appuntamenti_giorno(
        db_path, giorno, includi_annullati=False, operatore_id=operatore_id
    )
    out: List[Tuple[str, str]] = []
    for r in rows:
        if (r.get("stato") or "") == "annullato":
            continue
        if exclude_id is not None and int(r["id"]) == int(exclude_id):
            continue
        if operatore_id is not None and not _same_operatore(
            operatore_id, r.get("operatore_id")
        ):
            continue
        b0 = str(r.get("inizio") or "")[:19]
        if len(b0) < 16:
            continue
        out.append((b0, _interval_end(r)))
    if operatore_id is not None:
        for p in pause_per_giorno(db_path, int(operatore_id), giorno):
            b0 = str(p.get("inizio") or "")[:19]
            b1 = str(p.get("fine") or "")[:19]
            if len(b0) >= 16 and len(b1) >= 16:
                out.append((b0, b1))
    return out


def _slot_fits_busy(
    cand: datetime,
    durata_minuti: int,
    busy: List[Tuple[str, str]],
    day_end: datetime,
) -> bool:
    fine = cand + timedelta(minutes=int(durata_minuti))
    if fine > day_end:
        return False
    a0 = cand.strftime("%Y-%m-%d %H:%M:%S")
    a1 = fine.strftime("%Y-%m-%d %H:%M:%S")
    for b0, b1 in busy:
        if intervals_overlap(a0, a1, b0, b1):
            return False
    return True


def trova_prossimo_slot_libero(
    db_path: str,
    giorno: str,
    *,
    preferred_ora: str,
    durata_minuti: int,
    exclude_id: Optional[int] = None,
    operatore_id: Optional[int] = None,
    giorno_inizio: str = AGENDA_GIORNO_INIZIO,
    giorno_fine: str = AGENDA_GIORNO_FINE,
    step: int = AGENDA_STEP_MINUTI,
) -> Optional[Dict[str, Any]]:
    """
    Slot libero di ``durata_minuti`` (griglia ``step``, fascia operatore).

    Se ``preferred_ora`` è valorizzata, sceglie il libero **più vicino** a H
    (prima o dopo). Occupazione filtrata per ``operatore_id``.
    """
    day = (giorno or "").strip()[:10]
    if len(day) != 10:
        return None
    dur = max(AGENDA_STEP_MINUTI, min(snap_minuti(int(durata_minuti or 60), step=step), 480))
    st = max(1, int(step or AGENDA_STEP_MINUTI))
    day_start = _hhmm_to_dt(day, snap_ora_hhmm(giorno_inizio, step=st))
    day_end = _hhmm_to_dt(day, snap_ora_hhmm(giorno_fine, step=st))
    if day_end <= day_start:
        return None
    pref = snap_ora_hhmm(preferred_ora or giorno_inizio, step=st)
    preferred = _hhmm_to_dt(day, pref)
    if preferred < day_start:
        preferred = day_start
    if preferred >= day_end:
        preferred = day_end - timedelta(minutes=st)

    busy = _busy_intervals_giorno(
        db_path, day, exclude_id=exclude_id, operatore_id=operatore_id
    )

    def _scan_forward(from_dt: datetime) -> Optional[str]:
        t = from_dt
        while t + timedelta(minutes=dur) <= day_end:
            if _slot_fits_busy(t, dur, busy, day_end):
                return t.strftime("%H:%M")
            t += timedelta(minutes=st)
        return None

    def _scan_backward(from_dt: datetime) -> Optional[str]:
        t = from_dt - timedelta(minutes=st)
        while t >= day_start:
            if _slot_fits_busy(t, dur, busy, day_end):
                return t.strftime("%H:%M")
            t -= timedelta(minutes=st)
        return None

    # Exact preferred if free
    if _slot_fits_busy(preferred, dur, busy, day_end):
        return {
            "ora": preferred.strftime("%H:%M"),
            "durata_minuti": dur,
            "direzione": "esatto",
            "ora_prima": None,
        }

    ora_dopo = _scan_forward(preferred + timedelta(minutes=st))
    ora_prima = _scan_backward(preferred)
    if ora_dopo and ora_prima:
        dt_dopo = _hhmm_to_dt(day, ora_dopo)
        dt_prima = _hhmm_to_dt(day, ora_prima)
        # Vicinanza a H; a parità preferisci dopo (più naturale per «intorno alle»)
        if abs((dt_prima - preferred).total_seconds()) < abs(
            (dt_dopo - preferred).total_seconds()
        ):
            return {
                "ora": ora_prima,
                "durata_minuti": dur,
                "direzione": "prima",
                "ora_prima": None,
                "ora_alternativa": ora_dopo,
            }
        return {
            "ora": ora_dopo,
            "durata_minuti": dur,
            "direzione": "dopo",
            "ora_prima": ora_prima,
        }
    if ora_dopo:
        return {
            "ora": ora_dopo,
            "durata_minuti": dur,
            "direzione": "dopo",
            "ora_prima": None,
        }
    if ora_prima:
        return {
            "ora": ora_prima,
            "durata_minuti": dur,
            "direzione": "prima",
            "ora_prima": None,
        }
    return None


def _messaggio_overlap(
    conflict: Dict[str, Any],
    *,
    suggerimento: Optional[Dict[str, Any]],
    durata_minuti: int,
    giorno: Optional[str] = None,
) -> str:
    c_inizio = str(conflict.get("inizio") or "")
    c_ora = c_inizio[11:16] if len(c_inizio) >= 16 else "—"
    c_day = c_inizio[:10] if len(c_inizio) >= 10 else (giorno or "")[:10]
    day_lab = _fmt_giorno_corto(c_day) if c_day else ""
    when = f"il {day_lab} alle {c_ora}" if day_lab else f"alle {c_ora}"
    if conflict.get("is_pausa"):
        et = conflict.get("etichetta") or "Pausa"
        c_fine = str(conflict.get("fine") or "")[11:16]
        fascia = f"{c_ora}–{c_fine}" if c_fine else c_ora
        day_bit = f" il {day_lab}" if day_lab else ""
        msg = f"Orario occupato: pausa «{et}»{day_bit} ({fascia})."
    else:
        cod = conflict.get("codice_paziente") or "?"
        msg = f"Orario occupato: {when} c’è già un appuntamento ({cod})."
    sug_day = (giorno or c_day or "")[:10]
    sug_day_lab = _fmt_giorno_corto(sug_day) if sug_day else ""
    if suggerimento and suggerimento.get("ora"):
        dur = int(suggerimento.get("durata_minuti") or durata_minuti)
        ora_s = suggerimento["ora"]
        libero = f"{sug_day_lab} alle {ora_s}" if sug_day_lab else ora_s
        msg += f" Prossimo libero: {libero} ({dur} min)"
        prima = suggerimento.get("ora_prima")
        if prima and prima != ora_s:
            msg += f" · Prima: {prima}"
        msg += "."
    else:
        msg += " Nessuno slot libero nella fascia studio."
    return msg


def _raise_overlap(
    db_path: str,
    conflict: Dict[str, Any],
    *,
    giorno: str,
    preferred_ora: str,
    durata_minuti: int,
    exclude_id: Optional[int] = None,
    operatore_id: Optional[int] = None,
) -> None:
    fascia = (
        get_fascia_operatore(db_path, int(operatore_id))
        if operatore_id is not None
        else {"inizio": AGENDA_GIORNO_INIZIO, "fine": AGENDA_GIORNO_FINE}
    )
    day = (giorno or "")[:10]
    sug = trova_prossimo_slot_libero(
        db_path,
        day,
        preferred_ora=preferred_ora,
        durata_minuti=durata_minuti,
        exclude_id=exclude_id,
        operatore_id=operatore_id,
        giorno_inizio=fascia["inizio"],
        giorno_fine=fascia["fine"],
    )
    raise OverlapError(
        _messaggio_overlap(
            conflict, suggerimento=sug, durata_minuti=durata_minuti, giorno=day
        ),
        conflitto=conflict,
        suggerimento_ora=(sug or {}).get("ora"),
        suggerimento_durata=(sug or {}).get("durata_minuti"),
        suggerimento_prima=(sug or {}).get("ora_prima"),
    )


def parse_iso_day(value: Optional[str], *, default: Optional[date] = None) -> date:
    """YYYY-MM-DD → date; fallback ``default`` o oggi."""
    raw = (value or "").strip()[:10]
    if len(raw) == 10:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return default or date.today()


def settimana_lun_dom(ref: date) -> Tuple[date, date]:
    """Lunedì–domenica (ISO) che contiene ``ref``."""
    start = ref - timedelta(days=ref.weekday())
    return start, start + timedelta(days=6)


def shift_settimana(ref: date, delta_weeks: int) -> date:
    return ref + timedelta(days=7 * int(delta_weeks))


def mese_range(ref: date) -> Tuple[date, date]:
    """Primo e ultimo giorno del mese di ``ref``."""
    start = ref.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1) - timedelta(days=1)
    else:
        end = date(start.year, start.month + 1, 1) - timedelta(days=1)
    return start, end


def shift_mese(ref: date, delta_months: int) -> date:
    """Sposta di N mesi restando sul giorno 1 (ancora navigazione)."""
    y = ref.year + (ref.month - 1 + int(delta_months)) // 12
    m = (ref.month - 1 + int(delta_months)) % 12 + 1
    return date(y, m, 1)


def mese_griglia_celle(ref: date) -> List[Optional[date]]:
    """Celle calendario lun–dom (None = padding fuori mese)."""
    first, last = mese_range(ref)
    grid_start = first - timedelta(days=first.weekday())
    grid_end = last + timedelta(days=(6 - last.weekday()))
    cells: List[Optional[date]] = []
    d = grid_start
    while d <= grid_end:
        cells.append(d if first <= d <= last else None)
        d += timedelta(days=1)
    return cells


def group_appuntamenti_by_day(
    rows: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Raggruppa per ``data`` (YYYY-MM-DD), ordine conservato."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows or []:
        day = (r.get("data") or str(r.get("inizio") or "")[:10])[:10]
        if len(day) != 10:
            continue
        out.setdefault(day, []).append(r)
    return out


def list_appuntamenti_range(
    db_path: str,
    data_da: str,
    data_a: str,
    *,
    includi_annullati: bool = False,
    operatore_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Appuntamenti con ``inizio`` in [data_da 00:00, data_a 23:59] — una query.
    Se ``operatore_id`` è valorizzato, solo quella agenda.
    """
    ensure_appuntamenti_table(db_path)
    da = (data_da or "").strip()[:10]
    a = (data_a or "").strip()[:10]
    if len(da) != 10 or len(a) != 10:
        return []
    if a < da:
        da, a = a, da
    start = f"{da} 00:00:00"
    end = f"{a} 23:59:59"
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        if operatore_id is not None:
            oid = int(operatore_id)
            if includi_annullati:
                cur.execute(
                    """
                    SELECT * FROM appuntamenti
                    WHERE inizio >= ? AND inizio <= ?
                      AND operatore_id = ?
                    ORDER BY inizio ASC, id ASC
                    """,
                    (start, end, oid),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM appuntamenti
                    WHERE inizio >= ? AND inizio <= ?
                      AND stato != 'annullato'
                      AND operatore_id = ?
                    ORDER BY inizio ASC, id ASC
                    """,
                    (start, end, oid),
                )
        elif includi_annullati:
            cur.execute(
                """
                SELECT * FROM appuntamenti
                WHERE inizio >= ? AND inizio <= ?
                ORDER BY inizio ASC, id ASC
                """,
                (start, end),
            )
        else:
            cur.execute(
                """
                SELECT * FROM appuntamenti
                WHERE inizio >= ? AND inizio <= ?
                  AND stato != 'annullato'
                ORDER BY inizio ASC, id ASC
                """,
                (start, end),
            )
        return [_row_to_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def list_appuntamenti_giorno(
    db_path: str,
    giorno: str,
    *,
    includi_annullati: bool = False,
    operatore_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """giorno = YYYY-MM-DD. Se ``operatore_id`` è valorizzato, solo quella agenda."""
    day = (giorno or "").strip()[:10]
    if len(day) != 10:
        return []
    return list_appuntamenti_range(
        db_path,
        day,
        day,
        includi_annullati=includi_annullati,
        operatore_id=operatore_id,
    )


def riepilogo_giorni_range(
    rows: List[Dict[str, Any]],
    *,
    data_da: str,
    data_a: str,
) -> List[Dict[str, Any]]:
    """
    Una riga per giorno nel range: conteggio + colori trattamenti presenti.
    """
    by_day = group_appuntamenti_by_day(rows)
    da = parse_iso_day(data_da)
    a = parse_iso_day(data_a)
    out: List[Dict[str, Any]] = []
    d = da
    while d <= a:
        key = d.isoformat()
        items = by_day.get(key) or []
        colors: List[str] = []
        seen_c = set()
        for it in items:
            c = (it.get("trattamento_colore") or COLORE_NEUTRO).strip()
            if c and c not in seen_c:
                seen_c.add(c)
                colors.append(c)
            if len(colors) >= 4:
                break
        out.append(
            {
                "data": key,
                "count": len(items),
                "colori": colors,
                # non "items": collisiona con dict.items in Jinja
                "appuntamenti": items,
            }
        )
        d += timedelta(days=1)
    return out


def list_appuntamenti_paziente(
    db_path: str,
    codice_paziente: str,
    *,
    solo_futuri: bool = False,
    limit: int = 50,
    per_portale: bool = False,
) -> List[Dict[str, Any]]:
    ensure_appuntamenti_table(db_path)
    pid = (codice_paziente or "").strip()
    if not pid:
        return []
    lim = max(1, min(int(limit or 50), 200))
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if solo_futuri:
            cur.execute(
                """
                SELECT * FROM appuntamenti
                WHERE codice_paziente = ?
                  AND inizio >= ?
                  AND stato != 'annullato'
                ORDER BY inizio ASC
                LIMIT ?
                """,
                (pid, now, lim),
            )
        else:
            cur.execute(
                """
                SELECT * FROM appuntamenti
                WHERE codice_paziente = ?
                ORDER BY inizio DESC
                LIMIT ?
                """,
                (pid, lim),
            )
        rows = [_row_to_dict(r) for r in cur.fetchall()]
        if per_portale:
            rows = [r for r in rows if r["stato"] in STATI_VISIBILI_PORTALE]
        return rows
    finally:
        conn.close()


def get_appuntamento(db_path: str, appuntamento_id: int) -> Optional[Dict[str, Any]]:
    ensure_appuntamenti_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM appuntamenti WHERE id = ?", (int(appuntamento_id),))
        row = cur.fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def list_trattamenti(
    db_path: str,
    *,
    solo_attivi: bool = True,
    operatore_id: Optional[int] = None,
    _ensure: bool = True,
) -> List[Dict[str, Any]]:
    ensure_trattamenti_table(db_path)
    if operatore_id is not None and _ensure:
        ensure_trattamenti_operatore(db_path, int(operatore_id))
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        if operatore_id is not None:
            oid = int(operatore_id)
            if solo_attivi:
                cur.execute(
                    """
                    SELECT * FROM agenda_trattamenti
                    WHERE attivo = 1 AND operatore_id = ?
                    ORDER BY ordine ASC, id ASC
                    """,
                    (oid,),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM agenda_trattamenti
                    WHERE operatore_id = ?
                    ORDER BY attivo DESC, ordine ASC, id ASC
                    """,
                    (oid,),
                )
        elif solo_attivi:
            cur.execute(
                """
                SELECT * FROM agenda_trattamenti
                WHERE attivo = 1
                ORDER BY ordine ASC, id ASC
                """
            )
        else:
            cur.execute(
                """
                SELECT * FROM agenda_trattamenti
                ORDER BY attivo DESC, ordine ASC, id ASC
                """
            )
        return [_trattamento_row(r) for r in cur.fetchall()]
    finally:
        conn.close()


def get_trattamento(
    db_path: str,
    trattamento_id: int,
    *,
    operatore_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    ensure_trattamenti_table(db_path)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM agenda_trattamenti WHERE id = ?", (int(trattamento_id),)
        )
        row = cur.fetchone()
        out = _trattamento_row(row) if row else None
        if out and operatore_id is not None:
            if out.get("operatore_id") is not None and int(out["operatore_id"]) != int(
                operatore_id
            ):
                return None
        return out
    finally:
        conn.close()


def crea_trattamento(
    db_path: str,
    *,
    nome: str,
    durata_minuti: int = 60,
    colore: Optional[str] = None,
    operatore_id: Optional[int] = None,
) -> Dict[str, Any]:
    ensure_trattamenti_table(db_path)
    n = (nome or "").strip()
    if not n:
        raise ValueError("nome trattamento mancante")
    if operatore_id is None:
        raise ValueError("operatore_id obbligatorio per trattamento personale")
    dur = max(AGENDA_STEP_MINUTI, min(snap_minuti(int(durata_minuti or 60)), 480))
    col = normalizza_colore(colore, default=PALETTE_COLORI[0])
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    oid = int(operatore_id)
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT COALESCE(MAX(ordine), -1) + 1 FROM agenda_trattamenti WHERE operatore_id = ?",
            (oid,),
        )
        ordine = int(cur.fetchone()[0] or 0)
        cur.execute(
            """
            INSERT INTO agenda_trattamenti
                (nome, durata_minuti, colore, attivo, ordine, operatore_id,
                 creato_il, aggiornato_il)
            VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            """,
            (n, dur, col, ordine, oid, now, now),
        )
        tid = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    out = get_trattamento(db_path, tid)
    if not out:
        raise RuntimeError("trattamento creato ma non leggibile")
    return out


def aggiorna_trattamento(
    db_path: str,
    trattamento_id: int,
    *,
    nome: Optional[str] = None,
    durata_minuti: Optional[int] = None,
    colore: Optional[str] = None,
    attivo: Optional[bool] = None,
    operatore_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    ensure_trattamenti_table(db_path)
    existing = get_trattamento(
        db_path, int(trattamento_id), operatore_id=operatore_id
    )
    if not existing:
        return None
    n = (nome.strip() if nome is not None else existing["nome"]) or existing["nome"]
    if durata_minuti is None:
        dur = int(existing["durata_minuti"])
    else:
        dur = max(AGENDA_STEP_MINUTI, min(snap_minuti(int(durata_minuti)), 480))
    col = (
        normalizza_colore(colore, default=existing["colore"])
        if colore is not None
        else existing["colore"]
    )
    act = existing["attivo"] if attivo is None else bool(attivo)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE agenda_trattamenti
            SET nome = ?, durata_minuti = ?, colore = ?, attivo = ?, aggiornato_il = ?
            WHERE id = ?
            """,
            (n, dur, col, 1 if act else 0, now, int(trattamento_id)),
        )
        conn.commit()
    finally:
        conn.close()
    return get_trattamento(db_path, int(trattamento_id))


def _hhmm_to_dt(day: str, hhmm: str) -> datetime:
    h, m = (hhmm or "08:00").split(":")[:2]
    return datetime.strptime(f"{day} {int(h):02d}:{int(m):02d}:00", "%Y-%m-%d %H:%M:%S")


def calcola_timeline_giorno(
    appuntamenti: List[Dict[str, Any]],
    giorno: str,
    *,
    giorno_inizio: str = AGENDA_GIORNO_INIZIO,
    giorno_fine: str = AGENDA_GIORNO_FINE,
    gap_minimo: int = AGENDA_GAP_MIN_LIBERO,
    pause: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Lista mista temporale: ``busy`` (appuntamento), ``pausa``, ``free``.
    """
    day = (giorno or "").strip()[:10]
    if len(day) != 10:
        return []
    start = _hhmm_to_dt(day, giorno_inizio)
    end = _hhmm_to_dt(day, giorno_fine)
    if end <= start:
        end = start + timedelta(hours=12)

    # (b0, b1, kind, payload)
    blocks: List[Tuple[datetime, datetime, str, Dict[str, Any]]] = []
    for a in appuntamenti or []:
        if (a.get("stato") or "") == "annullato":
            continue
        try:
            b0 = datetime.strptime(str(a.get("inizio") or "")[:19], "%Y-%m-%d %H:%M:%S")
            b1 = datetime.strptime(_interval_end(a), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if b1 <= start or b0 >= end:
            continue
        blocks.append((max(b0, start), min(b1, end), "busy", a))
    for p in pause or []:
        try:
            b0 = datetime.strptime(str(p.get("inizio") or "")[:19], "%Y-%m-%d %H:%M:%S")
            b1 = datetime.strptime(str(p.get("fine") or "")[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if b1 <= start or b0 >= end:
            continue
        blocks.append((max(b0, start), min(b1, end), "pausa", p))
    blocks.sort(key=lambda x: (x[0], x[1]))

    timeline: List[Dict[str, Any]] = []
    cursor = start
    for b0, b1, kind, payload in blocks:
        if b0 > cursor:
            gap_min = int((b0 - cursor).total_seconds() // 60)
            if gap_min >= gap_minimo:
                timeline.append(
                    {
                        "kind": "free",
                        "inizio": cursor.strftime("%Y-%m-%d %H:%M:%S"),
                        "fine": b0.strftime("%Y-%m-%d %H:%M:%S"),
                        "ora": cursor.strftime("%H:%M"),
                        "ora_fine": b0.strftime("%H:%M"),
                        "durata_minuti": gap_min,
                        "data": day,
                    }
                )
        entry: Dict[str, Any] = {
            "kind": kind,
            "inizio": b0.strftime("%Y-%m-%d %H:%M:%S"),
            "fine": b1.strftime("%Y-%m-%d %H:%M:%S"),
            "ora": b0.strftime("%H:%M"),
            "ora_fine": b1.strftime("%H:%M"),
            "durata_minuti": int((b1 - b0).total_seconds() // 60),
            "data": day,
        }
        if kind == "busy":
            entry["appt"] = payload
        else:
            entry["pausa"] = payload
            entry["etichetta"] = payload.get("etichetta") or "Pausa"
        timeline.append(entry)
        if b1 > cursor:
            cursor = b1
    if end > cursor:
        gap_min = int((end - cursor).total_seconds() // 60)
        if gap_min >= gap_minimo:
            timeline.append(
                {
                    "kind": "free",
                    "inizio": cursor.strftime("%Y-%m-%d %H:%M:%S"),
                    "fine": end.strftime("%Y-%m-%d %H:%M:%S"),
                    "ora": cursor.strftime("%H:%M"),
                    "ora_fine": end.strftime("%H:%M"),
                    "durata_minuti": gap_min,
                    "data": day,
                }
            )
    return timeline


def espandi_liberi_in_inizi(
    free_blocks: List[Dict[str, Any]],
    *,
    durata_minuti: int = AGENDA_SLOT_DURATA_UI,
    step_inizio: int = AGENDA_SLOT_INIZIO_STEP,
) -> List[Dict[str, Any]]:
    """
    Gap continui (kind=free) → orari di **inizio** prenotabili.

    Non espone la lunghezza del gap come durata visita (es. evita «720 min»).
    Ogni chip è un possibile start; la durata è quella tipica della visita.
    """
    dur = max(
        AGENDA_STEP_MINUTI,
        min(int(durata_minuti or AGENDA_SLOT_DURATA_UI), AGENDA_SLOT_DURATA_UI_MAX),
    )
    step = max(AGENDA_STEP_MINUTI, int(step_inizio or AGENDA_SLOT_INIZIO_STEP))
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for block in free_blocks or []:
        day = (block.get("data") or "")[:10]
        ora0 = (block.get("ora") or "").strip()[:5]
        ora1 = (block.get("ora_fine") or "").strip()[:5]
        if len(day) != 10 or len(ora0) != 5 or len(ora1) != 5:
            inizio_s = str(block.get("inizio") or "")[:19]
            fine_s = str(block.get("fine") or "")[:19]
            if len(inizio_s) >= 16 and len(fine_s) >= 16:
                day = inizio_s[:10]
                ora0 = inizio_s[11:16]
                ora1 = fine_s[11:16]
            else:
                continue
        try:
            t0 = _hhmm_to_dt(day, snap_ora_hhmm(ora0, step=AGENDA_STEP_MINUTI))
            t1 = _hhmm_to_dt(day, snap_ora_hhmm(ora1, step=AGENDA_STEP_MINUTI))
        except Exception:
            continue
        # allinea al passo UI (es. 08:05 → 08:30 se step 30)
        mins = t0.hour * 60 + t0.minute
        rem = mins % step
        if rem:
            t0 = t0 + timedelta(minutes=step - rem)
        while t0 + timedelta(minutes=dur) <= t1:
            key = t0.strftime("%H:%M")
            if key not in seen:
                seen.add(key)
                fine_visita = t0 + timedelta(minutes=dur)
                out.append(
                    {
                        "kind": "slot_inizio",
                        "ora": key,
                        "ora_fine": fine_visita.strftime("%H:%M"),
                        "durata_minuti": dur,
                        "data": day,
                        "finestra_fine": t1.strftime("%H:%M"),
                    }
                )
            t0 = t0 + timedelta(minutes=step)
    return out


def finestre_libere_label(free_blocks: List[Dict[str, Any]]) -> List[str]:
    """Etichette tipo «08:00–20:00» per i gap continui (info, non durata visita)."""
    labels: List[str] = []
    for block in free_blocks or []:
        a = (block.get("ora") or "").strip()[:5]
        b = (block.get("ora_fine") or "").strip()[:5]
        if len(a) == 5 and len(b) == 5:
            labels.append(f"{a}–{b}")
    return labels


def crea_appuntamento(
    db_path: str,
    *,
    codice_paziente: str,
    data: str,
    ora: str,
    durata_minuti: int = 60,
    stato: str = "confermato",
    note: Optional[str] = None,
    sede: Optional[str] = None,
    trattamento_id: Optional[int] = None,
    trattamento_nome: Optional[str] = None,
    operatore_id: Optional[int] = None,
    creato_da: Optional[int] = None,
) -> Dict[str, Any]:
    ensure_appuntamenti_table(db_path)
    pid = (codice_paziente or "").strip()
    if not pid:
        raise ValueError("codice_paziente mancante")
    st = (stato or "confermato").strip().lower()
    if st not in STATI_VALIDI:
        raise ValueError(f"stato non valido: {stato}")
    inizio = _parse_inizio(data, ora)
    dur = max(AGENDA_STEP_MINUTI, min(snap_minuti(int(durata_minuti or 60)), 480))
    fine = _fine_from_inizio(inizio, dur)

    oid = int(operatore_id) if operatore_id is not None else None
    tid = None
    tnome = (trattamento_nome or "").strip() or None
    tcol = COLORE_NEUTRO
    if trattamento_id is not None:
        tr = get_trattamento(db_path, int(trattamento_id), operatore_id=oid)
        if tr:
            tid = int(tr["id"])
            tnome = tnome or tr["nome"]
            tcol = normalizza_colore(tr.get("colore"), default=COLORE_NEUTRO)
            if durata_minuti is None:
                dur = int(tr["durata_minuti"])
                fine = _fine_from_inizio(inizio, dur)

    if st != "annullato":
        conflict = find_overlap(db_path, inizio, fine, operatore_id=oid)
        if conflict:
            _raise_overlap(
                db_path,
                conflict,
                giorno=inizio[:10],
                preferred_ora=inizio[11:16],
                durata_minuti=dur,
                operatore_id=oid,
            )

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO appuntamenti (
                codice_paziente, inizio, fine, durata_minuti, stato,
                note, sede, trattamento_id, trattamento_nome, trattamento_colore,
                operatore_id, creato_da, creato_il, aggiornato_il
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                inizio,
                fine,
                dur,
                st,
                (note or "").strip() or None,
                (sede or "").strip() or None,
                tid,
                tnome,
                tcol,
                oid,
                creato_da if creato_da is not None else oid,
                now,
                now,
            ),
        )
        aid = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    out = get_appuntamento(db_path, aid)
    if not out:
        raise RuntimeError("appuntamento creato ma non leggibile")
    return out


def aggiorna_appuntamento(
    db_path: str,
    appuntamento_id: int,
    *,
    data: Optional[str] = None,
    ora: Optional[str] = None,
    durata_minuti: Optional[int] = None,
    note: Optional[str] = None,
    stato: Optional[str] = None,
    sede: Optional[str] = None,
    trattamento_id: Optional[int] = None,
    trattamento_nome: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Aggiorna campi operativi; paziente resta invariato."""
    ensure_appuntamenti_table(db_path)
    existing = get_appuntamento(db_path, int(appuntamento_id))
    if not existing:
        return None

    inizio_cur = str(existing.get("inizio") or "")
    data_eff = (data or "").strip()[:10] or inizio_cur[:10]
    ora_eff = (ora or "").strip() or (inizio_cur[11:16] if len(inizio_cur) >= 16 else "09:00")
    inizio = _parse_inizio(data_eff, ora_eff)

    if durata_minuti is None:
        dur = snap_minuti(int(existing.get("durata_minuti") or 60))
    else:
        dur = max(AGENDA_STEP_MINUTI, min(snap_minuti(int(durata_minuti)), 480))
    fine = _fine_from_inizio(inizio, dur)

    if stato is None:
        st = str(existing.get("stato") or "confermato")
    else:
        st = (stato or "").strip().lower()
        if st not in STATI_VALIDI:
            raise ValueError(f"stato non valido: {stato}")

    if note is None:
        note_eff = existing.get("note")
    else:
        note_eff = (note or "").strip() or None

    if sede is None:
        sede_eff = existing.get("sede")
    else:
        sede_eff = (sede or "").strip() or None

    oid = existing.get("operatore_id")
    try:
        oid = int(oid) if oid is not None else None
    except (TypeError, ValueError):
        oid = None

    tid = existing.get("trattamento_id")
    tnome = existing.get("trattamento_nome")
    tcol = normalizza_colore(
        existing.get("trattamento_colore"), default=COLORE_NEUTRO
    )
    if trattamento_id is not None:
        if int(trattamento_id or 0) <= 0:
            tid = None
            tnome = None
            tcol = COLORE_NEUTRO
        else:
            tr = get_trattamento(db_path, int(trattamento_id), operatore_id=oid)
            if tr:
                tid = int(tr["id"])
                tnome = tr["nome"]
                tcol = normalizza_colore(tr.get("colore"), default=COLORE_NEUTRO)
    if trattamento_nome is not None and trattamento_id is None:
        tnome = (trattamento_nome or "").strip() or None

    if st != "annullato":
        conflict = find_overlap(
            db_path,
            inizio,
            fine,
            exclude_id=int(appuntamento_id),
            operatore_id=oid,
        )
        if conflict:
            _raise_overlap(
                db_path,
                conflict,
                giorno=inizio[:10],
                preferred_ora=inizio[11:16],
                durata_minuti=dur,
                exclude_id=int(appuntamento_id),
                operatore_id=oid,
            )

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE appuntamenti
            SET inizio = ?, fine = ?, durata_minuti = ?, stato = ?,
                note = ?, sede = ?, trattamento_id = ?, trattamento_nome = ?,
                trattamento_colore = ?, aggiornato_il = ?
            WHERE id = ?
            """,
            (
                inizio,
                fine,
                dur,
                st,
                note_eff,
                sede_eff,
                tid,
                tnome,
                tcol,
                now,
                int(appuntamento_id),
            ),
        )
        if cur.rowcount <= 0:
            conn.commit()
            return None
        conn.commit()
    finally:
        conn.close()
    return get_appuntamento(db_path, int(appuntamento_id))


def aggiorna_stato_appuntamento(
    db_path: str,
    appuntamento_id: int,
    stato: str,
) -> Optional[Dict[str, Any]]:
    return aggiorna_appuntamento(db_path, int(appuntamento_id), stato=stato)
