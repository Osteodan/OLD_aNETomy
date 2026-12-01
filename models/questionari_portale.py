"""
Questionari portale paziente (bacheca).
Template, domande, assegnazioni e risposte. DB clinica.
Integrazione con le Scale di Valutazione (Schede di valutazione).
"""
import json
from datetime import datetime
from typing import List, Dict, Optional, Any
from core.logger import get_logger


def _infer_scale_key_from_questionario_titolo(titolo: str) -> Optional[str]:
    """Allinea il titolo del template (es. nome completo da EvaluationScales) alla chiave breve."""
    t = (titolo or "").strip()
    if not t:
        return None
    from features.evaluation_scales import EvaluationScales, SCALE_KEYS
    for key in SCALE_KEYS:
        sd = EvaluationScales.get_scale_definition(key)
        nome = (sd.get("nome") or key).strip()
        if t == nome or t.startswith(key + " ") or t.startswith(key + "("):
            return key
    return None


def _parse_valore_per_calcolo_scale(raw: Any, tipo_portale: str, domanda_scale: Dict[str, Any]) -> Any:
    if raw is None:
        return None
    tipo = (tipo_portale or "").lower()
    if tipo == "slider":
        try:
            return float(str(raw).replace(",", "."))
        except (TypeError, ValueError):
            return 0.0
    if tipo == "si_no":
        return raw
    if tipo in ("scelta_singola", "scelta_multipla"):
        if isinstance(raw, str) and raw.strip().startswith("["):
            try:
                return json.loads(raw)
            except Exception:
                pass
        return raw
    try:
        return float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return raw


class QuestionariPortaleModel:
    def __init__(self, db_manager):
        self.db = db_manager
        self.logger = get_logger("anetomy.questionari_portale")

    def create_questionario(
        self,
        titolo: str,
        descrizione: str,
        domande: List[Dict[str, Any]],
        creato_da: Optional[int] = None,
    ) -> Optional[int]:
        """
        Crea un questionario (template) con le sue domande.
        domande: lista di {testo_domanda, tipo_risposta, opzioni?}
        tipo_risposta: testo_libero, si_no, scala_1_5, scelta_singola, scelta_multipla
        opzioni: per scelta_singola/multipla, lista stringhe o stringa separata da virgola/newline
        Restituisce questionario_id o None.
        """
        if not titolo or not titolo.strip():
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO portale_questionari (titolo, descrizione, creato_da) VALUES (?, ?, ?)",
                    (titolo.strip(), (descrizione or "").strip() or None, creato_da),
                )
                qid = cursor.lastrowid
                for i, d in enumerate(domande):
                    testo = (d.get("testo_domanda") or "").strip()
                    if not testo:
                        continue
                    tipo = (d.get("tipo_risposta") or "testo_libero").strip()
                    opzioni_raw = d.get("opzioni")
                    opzioni_json = None
                    if opzioni_raw is not None:
                        if tipo in ("scelta_singola", "scelta_multipla"):
                            if isinstance(opzioni_raw, list):
                                opzioni_json = json.dumps([str(x).strip() for x in opzioni_raw if str(x).strip()])
                            else:
                                parts = [p.strip() for p in str(opzioni_raw).replace("\n", ",").split(",") if p.strip()]
                                opzioni_json = json.dumps(parts) if parts else None
                        elif tipo == "slider" and isinstance(opzioni_raw, (list, tuple)) and len(opzioni_raw) >= 2:
                            # [min, max] o [min, max, step]
                            opzioni_json = json.dumps([float(opzioni_raw[0]), float(opzioni_raw[1]), float(opzioni_raw[2]) if len(opzioni_raw) > 2 else 1.0])
                    cursor.execute(
                        """INSERT INTO portale_questionari_domande (questionario_id, ordine, testo_domanda, tipo_risposta, opzioni)
                           VALUES (?, ?, ?, ?, ?)""",
                        (qid, i + 1, testo, tipo, opzioni_json),
                    )
                conn.commit()
                return qid
        except Exception as e:
            self.logger.log_error(error=e, action="create_questionario")
            return None

    def get_questionari_attivi(self) -> List[Dict]:
        """Elenco questionari attivi (per dropdown assegnazione)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, titolo, descrizione FROM portale_questionari WHERE attivo = 1 ORDER BY titolo"
                )
                return [{"id": r[0], "titolo": r[1], "descrizione": r[2] or ""} for r in cursor.fetchall()]
        except Exception as e:
            self.logger.log_error(error=e, action="get_questionari_attivi")
            return []

    def get_or_create_questionario_from_scale(self, scale_name: str, creato_da: Optional[int] = None) -> Optional[int]:
        """
        Restituisce l'id del questionario corrispondente alla scheda di valutazione (Scale di Valutazione).
        Se non esiste ancora, crea il template a partire dalla definizione in features.evaluation_scales.
        scale_name: chiave in SCALE_KEYS (Check-in, VAS, PHQ-9, …).
        """
        try:
            from features.evaluation_scales import EvaluationScales
            scale_def = EvaluationScales.get_scale_definition(scale_name)
            if not scale_def or not scale_def.get("domande"):
                return None
            titolo = (scale_def.get("nome") or scale_name).strip()
            descrizione = (scale_def.get("descrizione") or "").strip()
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM portale_questionari WHERE titolo = ? AND attivo = 1 LIMIT 1", (titolo,))
                row = cursor.fetchone()
                if row:
                    qid = row[0]
                    if scale_name == "Check-in":
                        cursor.execute(
                            "SELECT testo_domanda FROM portale_questionari_domande WHERE questionario_id = ?",
                            (qid,),
                        )
                        testi = " ".join((r[0] or "") for r in cursor.fetchall())
                        from core.checkin_problema_principale import is_domanda_problema_libera
                        n_attese = len([d for d in scale_def["domande"] if (d.get("testo") or "").strip()])
                        cursor.execute(
                            "SELECT COUNT(*) FROM portale_questionari_domande WHERE questionario_id = ?",
                            (qid,),
                        )
                        n_db = int(cursor.fetchone()[0] or 0)
                        if is_domanda_problema_libera(testi) or n_db != n_attese:
                            cursor.execute(
                                "UPDATE portale_questionari SET attivo = 0 WHERE id = ?",
                                (qid,),
                            )
                            conn.commit()
                        else:
                            return qid
                    else:
                        return qid
            domande_portale = []
            for d in scale_def["domande"]:
                testo = (d.get("testo") or "").strip()
                if not testo:
                    continue
                tipo_scale = (d.get("tipo") or "text_input").strip().lower()
                if tipo_scale == "slider":
                    rmin = d.get("range_min", 0)
                    rmax = d.get("range_max", 10)
                    step = d.get("step", 1.0)
                    domande_portale.append({
                        "testo_domanda": testo,
                        "tipo_risposta": "slider",
                        "opzioni": [float(rmin), float(rmax), float(step)],
                    })
                elif tipo_scale == "selectbox":
                    opzioni = d.get("opzioni") or []
                    domande_portale.append({
                        "testo_domanda": testo,
                        "tipo_risposta": "scelta_singola",
                        "opzioni": opzioni if isinstance(opzioni, list) else [str(opzioni)],
                    })
                elif tipo_scale == "number_input":
                    domande_portale.append({
                        "testo_domanda": testo,
                        "tipo_risposta": "testo_libero",
                        "opzioni": None,
                    })
                else:
                    domande_portale.append({
                        "testo_domanda": testo,
                        "tipo_risposta": "testo_libero",
                        "opzioni": None,
                    })
            if not domande_portale:
                return None
            return self.create_questionario(titolo, descrizione, domande_portale, creato_da=creato_da)
        except Exception as e:
            self.logger.log_error(error=e, action="get_or_create_questionario_from_scale")
            return None

    def assegna_questionario(
        self,
        questionario_id: int,
        codice_paziente: str,
        assegnato_da: Optional[int] = None,
        scadenza: Optional[str] = None,
    ) -> Optional[int]:
        """Assegna un questionario a un paziente. Restituisce assegnazione_id o None."""
        if not questionario_id or not codice_paziente or not codice_paziente.strip():
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """INSERT INTO portale_questionari_assegnati (questionario_id, codice_paziente, assegnato_da, scadenza, stato)
                       VALUES (?, ?, ?, ?, 'da_compilare')""",
                    (questionario_id, codice_paziente.strip(), assegnato_da, scadenza),
                )
                aid = cursor.lastrowid
                conn.commit()
                return aid
        except Exception as e:
            self.logger.log_error(error=e, action="assegna_questionario")
            return None

    def get_assegnazioni_paziente(self, codice_paziente: str) -> List[Dict]:
        """Elenco assegnazioni per un paziente (per dashboard operatore)."""
        if not codice_paziente or not codice_paziente.strip():
            return []
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """SELECT a.id, a.questionario_id, q.titolo, a.data_assegnazione, a.scadenza, a.stato, a.data_compilazione
                       FROM portale_questionari_assegnati a
                       JOIN portale_questionari q ON q.id = a.questionario_id
                       WHERE a.codice_paziente = ?
                       ORDER BY a.data_assegnazione DESC""",
                    (codice_paziente.strip(),),
                )
                rows = cursor.fetchall()
                return [
                    {
                        "id": r[0],
                        "questionario_id": r[1],
                        "titolo": r[2],
                        "data_assegnazione": r[3],
                        "scadenza": r[4],
                        "stato": r[5],
                        "data_compilazione": r[6],
                    }
                    for r in rows
                ]
        except Exception as e:
            self.logger.log_error(error=e, action="get_assegnazioni_paziente")
            return []

    def get_domande_questionario(self, questionario_id: int) -> List[Dict]:
        """Domande di un questionario (per compilazione)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """SELECT id, ordine, testo_domanda, tipo_risposta, opzioni
                       FROM portale_questionari_domande WHERE questionario_id = ? ORDER BY ordine""",
                    (questionario_id,),
                )
                out = []
                for r in cursor.fetchall():
                    opzioni = None
                    if r[4]:
                        try:
                            opzioni = json.loads(r[4])
                        except Exception:
                            pass
                    out.append(
                        {
                            "id": r[0],
                            "ordine": r[1],
                            "testo_domanda": r[2],
                            "tipo_risposta": r[3],
                            "opzioni": opzioni,
                        }
                    )
                return out
        except Exception as e:
            self.logger.log_error(error=e, action="get_domande_questionario")
            return []

    def get_assegnazione(self, assegnazione_id: int, codice_paziente: Optional[str] = None) -> Optional[Dict]:
        """Dettaglio assegnazione; se codice_paziente è passato, verifica che sia del paziente."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """SELECT a.id, a.questionario_id, a.codice_paziente, a.stato, a.data_assegnazione, a.scadenza,
                              a.data_compilazione, q.titolo, q.descrizione
                       FROM portale_questionari_assegnati a
                       JOIN portale_questionari q ON q.id = a.questionario_id
                       WHERE a.id = ?""",
                    (assegnazione_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return None
                if codice_paziente and row[2] != codice_paziente.strip():
                    return None
                return {
                    "id": row[0],
                    "questionario_id": row[1],
                    "codice_paziente": row[2],
                    "stato": row[3],
                    "data_assegnazione": row[4],
                    "scadenza": row[5],
                    "data_compilazione": row[6],
                    "titolo": row[7],
                    "descrizione": row[8] or "",
                }
        except Exception as e:
            self.logger.log_error(error=e, action="get_assegnazione")
            return None

    def salva_risposte(
        self,
        assegnazione_id: int,
        codice_paziente: str,
        risposte: Dict[int, Any],
    ) -> bool:
        """
        Salva le risposte (domanda_id -> valore) e marca l'assegnazione come compilata.
        valore: stringa o numero; per scelta_multipla può essere JSON array.
        """
        ass = self.get_assegnazione(assegnazione_id, codice_paziente=codice_paziente)
        if not ass or ass.get("stato") != "da_compilare":
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                for domanda_id, valore in risposte.items():
                    if valore is None:
                        continue
                    if isinstance(valore, (list, dict)):
                        valore = json.dumps(valore)
                    else:
                        valore = str(valore).strip()
                    if not valore:
                        continue
                    cursor.execute(
                        "INSERT INTO portale_questionari_risposte (assegnazione_id, domanda_id, valore) VALUES (?, ?, ?)",
                        (assegnazione_id, domanda_id, valore[:10000]),
                    )
                cursor.execute(
                    "UPDATE portale_questionari_assegnati SET stato = 'compilato', data_compilazione = ? WHERE id = ?",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), assegnazione_id),
                )
                conn.commit()
            try:
                self.sync_compilazione_portale_a_metriche_storico(assegnazione_id, codice_paziente)
            except Exception as sync_e:
                self.logger.log_error(error=sync_e, action="sync_compilazione_portale_a_metriche_storico", paziente_id=codice_paziente)
            return True
        except Exception as e:
            self.logger.log_error(error=e, action="salva_risposte")
            return False

    def sync_compilazione_portale_a_metriche_storico(self, assegnazione_id: int, codice_paziente: str) -> bool:
        """
        Copia i punteggi della scheda compilata dal portale in `metriche_monitoraggio`,
        stesso formato della dashboard (Scale di valutazione → Salva), così compaiono in
        **Storico Valutazioni** nell'App Clinica.
        """
        from features.evaluation_scales import EvaluationScales
        from models.followup import FollowupModel

        ass = self.get_assegnazione(assegnazione_id, codice_paziente=codice_paziente)
        if not ass or ass.get("stato") != "compilato":
            return False
        titolo = ass.get("titolo") or ""
        scale_key = _infer_scale_key_from_questionario_titolo(titolo)
        if not scale_key:
            return False
        scale_def = EvaluationScales.get_scale_definition(scale_key)
        if not scale_def or not scale_def.get("domande"):
            return False

        risposte_rows = self.get_risposte_assegnazione(assegnazione_id)
        if not risposte_rows:
            return False
        risposte_map = {r["domanda_id"]: r["valore"] for r in risposte_rows}

        db_domande = self.get_domande_questionario(ass["questionario_id"])
        scale_domande = scale_def["domande"]
        answers: Dict[str, Any] = {}
        for i, sd in enumerate(scale_domande):
            if i >= len(db_domande):
                break
            did = db_domande[i]["id"]
            raw = risposte_map.get(did)
            if raw is None:
                continue
            val = _parse_valore_per_calcolo_scale(raw, db_domande[i].get("tipo_risposta") or "", sd)
            dom_id = sd.get("id")
            if dom_id:
                answers[dom_id] = val

        try:
            punteggi = EvaluationScales.calculate_score(scale_key, answers)
        except Exception as e:
            self.logger.log_error(error=e, action="calculate_score_portale_sync", paziente_id=codice_paziente)
            return False
        if not punteggi:
            return False

        scala_nome = scale_def.get("nome", scale_key)
        unita = scale_def.get("unita", "punti")

        dc = ass.get("data_compilazione")
        data_rilevazione = None
        if dc:
            try:
                s = str(dc)[:10]
                data_rilevazione = datetime.strptime(s, "%Y-%m-%d").date()
            except Exception:
                data_rilevazione = None
        if data_rilevazione is None:
            data_rilevazione = datetime.now().date()

        fm = FollowupModel(self.db)
        note = f"Compilazione portale paziente (assegnazione #{assegnazione_id})"
        for chiave, valore in punteggi.items():
            try:
                tipo_metrica = f"{scala_nome} - {str(chiave).replace('_', ' ').title()}"
                v = float(valore)
                res = fm.registra_metrica_monitoraggio(
                    paziente_id=codice_paziente.strip(),
                    tipo_metrica=tipo_metrica,
                    valore=v,
                    unita_misura=unita,
                    note=note,
                    data_rilevazione=data_rilevazione,
                    operatore_id=None,
                )
                if res.has_errors():
                    self.logger.log_warning(
                        message=f"sync metrica portale: {res.errors}",
                        action="sync_compilazione_portale_a_metriche_storico",
                        paziente_id=codice_paziente,
                    )
            except Exception as ex:
                self.logger.log_error(error=ex, action="sync_compilazione_portale_a_metriche_storico", paziente_id=codice_paziente)
        return True

    def get_risposte_assegnazione(self, assegnazione_id: int) -> List[Dict]:
        """Risposte inviate per un'assegnazione (per operatore)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """SELECT r.domanda_id, d.testo_domanda, d.tipo_risposta, r.valore, r.data_invio
                       FROM portale_questionari_risposte r
                       JOIN portale_questionari_domande d ON d.id = r.domanda_id
                       WHERE r.assegnazione_id = ? ORDER BY d.ordine""",
                    (assegnazione_id,),
                )
                return [
                    {
                        "domanda_id": r[0],
                        "testo_domanda": r[1],
                        "tipo_risposta": r[2],
                        "valore": r[3],
                        "data_invio": r[4],
                    }
                    for r in cursor.fetchall()
                ]
        except Exception as e:
            self.logger.log_error(error=e, action="get_risposte_assegnazione")
            return []
