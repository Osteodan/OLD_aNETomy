"""
Servizio dominio Smart — framework-agnostic (niente Streamlit UI).

Espone il loop quotidiano: pazienti, colloquio, analisi, SOAP seduta.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Mapping, Optional, Tuple

from core.config import Config
from core.database import DatabaseManager
from models.analisi import AnalisiModel
from models.colloqui import ColloquioModel
from models.pazienti import PazienteModel
from reingegnerizzazione_v2.application.colloquio_analysis_service import (
    ColloquioAnalysisServiceV2,
)


class SmartError(Exception):
    """Errore di dominio Smart (mappabile a HTTP 4xx)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        suggerimento_ora: Optional[str] = None,
        code: Optional[str] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.suggerimento_ora = (suggerimento_ora or "").strip()[:5] or None
        self.code = (str(code).strip() if code else "") or None


def _norm_codice(codice: Any) -> str:
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        return norm_codice_paziente(codice) or str(codice or "").strip()
    except Exception:
        return str(codice or "").strip()


def _public_paziente(
    row: Mapping[str, Any],
    *,
    anag: Optional[Mapping[str, Any]] = None,
    in_clinica: bool = True,
) -> Dict[str, Any]:
    pid = row.get("id") or row.get("codice_paziente")
    nome = (anag or {}).get("nome") if anag else None
    cognome = (anag or {}).get("cognome") if anag else None
    label_parts = [p for p in (cognome, nome) if p]
    label = " ".join(label_parts) if label_parts else str(pid or "")
    out: Dict[str, Any] = {
        "id": pid,
        "label": label,
        "data_visita": row.get("data_visita"),
        "eta": row.get("eta"),
        "sesso": row.get("sesso"),
        "peso": row.get("peso"),
        "altezza": row.get("altezza"),
        "stato_trattamento": row.get("stato_trattamento"),
        "data_primo_incontro": row.get("data_primo_incontro"),
        "data_ultimo_incontro": row.get("data_ultimo_incontro"),
        "numero_incontri": row.get("numero_incontri"),
        "fase_progetto": row.get("fase_progetto"),
        "in_clinica": bool(in_clinica),
        "in_anagrafica": bool(anag),
        "anagrafica": None,
    }
    if anag:
        out["anagrafica"] = {
            "nome": anag.get("nome"),
            "cognome": anag.get("cognome"),
            "telefono": anag.get("telefono"),
            "email": anag.get("email"),
            "data_nascita": anag.get("data_nascita"),
            "citta_residenza": anag.get("citta_residenza"),
            "has_cf": bool(anag.get("codice_fiscale")),
        }
    return out


def _looks_like_codice(q: str) -> bool:
    import re

    return bool(re.match(r"^P-[A-Za-z0-9]{6}$", (q or "").strip(), re.I))


def _looks_like_cf(q: str) -> bool:
    import re

    return bool(re.match(r"^[A-Za-z]{6}[0-9]{2}[A-Za-z][0-9]{2}[A-Za-z][0-9]{3}[A-Za-z]$", (q or "").strip()))


def _public_seduta(
    colloquio: Mapping[str, Any],
    analisi: Optional[Mapping[str, Any]],
    *,
    profilo: Optional[Mapping[str, Any]] = None,
    modello_ai: Optional[str] = None,
) -> Dict[str, Any]:
    soap = None
    codici = None
    analisi_id = None
    modello = modello_ai
    if analisi:
        analisi_id = analisi.get("id")
        soap = analisi.get("analisi_soap") or analisi.get("soap_analysis")
        codici = analisi.get("codici_icd")
        if isinstance(codici, str) and codici.strip():
            try:
                import json as _json

                codici = _json.loads(codici)
            except Exception:
                codici = []
        if not isinstance(codici, list):
            codici = [] if analisi.get("codici_icd") is not None else None
        if not modello:
            modello = analisi.get("modello_ai") or analisi.get("versione_api")
    testo_ui = colloquio.get("testo_colloquio")
    try:
        from core.colloquio_archivio_testi import grezzo_per_pipeline_ai, trascrizione_per_ui

        testo_ui = trascrizione_per_ui(dict(colloquio)) or grezzo_per_pipeline_ai(
            dict(colloquio)
        ) or testo_ui
    except Exception:
        pass
    # Ambiguità facts da confermare (UI seduta) — da SOAP persistita
    verifica_ui: list = []
    if isinstance(soap, dict):
        raw_ui = soap.get("_verifica_ui")
        if isinstance(raw_ui, list) and raw_ui:
            verifica_ui = [x for x in raw_ui if isinstance(x, dict)]
        else:
            try:
                from core.soap_strangler.facts_pipeline import _verifica_for_ui

                verifica_ui = _verifica_for_ui(
                    soap.get("verifica")
                    or (soap.get("_soap_facts_shadow") or {}).get("verifica")
                    or [],
                    acknowledged=soap.get("_verifica_ack") or [],
                )
            except Exception:
                verifica_ui = []

    out: Dict[str, Any] = {
        "colloquio_id": colloquio.get("id"),
        "paziente_id": colloquio.get("paziente_id"),
        "data_colloquio": colloquio.get("data_colloquio"),
        "data_analisi": colloquio.get("data_analisi"),
        "tipo_colloquio": colloquio.get("tipo_colloquio"),
        "testo_colloquio": testo_ui,
        "note_operatore": colloquio.get("note_operatore"),
        "analisi_id": analisi_id,
        "analisi_soap": soap,
        # Esposto a Smart: SOAP spesso senza classificazione_icd (codici solo in colonna).
        "codici_icd": codici,
        "modello_ai": modello,
        "profilo": None,
        "verifica_da_confermare": verifica_ui,
    }
    if profilo:
        out["profilo"] = {
            "tipo": profilo.get("tipo"),
            "natura": profilo.get("natura") or profilo.get("natura_ui"),
            "etichetta_profilo": profilo.get("etichetta_profilo"),
            "etichetta_natura": profilo.get("etichetta_natura"),
        }
    elif colloquio.get("profilo_percorso_json"):
        try:
            from core.percorso_clinico_profilo import (
                deserializza_profilo_colloquio,
                etichetta_natura,
                etichetta_profilo,
            )
            from core.seduta_percorso_clinico import TipoSedutaPercorso

            payload = deserializza_profilo_colloquio(colloquio.get("profilo_percorso_json"))
            if payload and payload.get("tipo"):
                tipo = TipoSedutaPercorso(str(payload["tipo"]))
                nat_raw = payload.get("natura_ui") or payload.get("natura")
                out["profilo"] = {
                    "tipo": tipo.value,
                    "natura": nat_raw,
                    "etichetta_profilo": etichetta_profilo(tipo),
                    "etichetta_natura": etichetta_natura(nat_raw) if nat_raw else None,
                }
        except Exception:
            pass
    readiness: Dict[str, Any] = {}
    grezzo_diag: Dict[str, Any] = {}
    try:
        from core.colloquio_readiness import diagnostica_readiness_colloquio

        readiness = diagnostica_readiness_colloquio(dict(colloquio))
        grezzo_diag = readiness.get("grezzo") or {}
    except Exception:
        try:
            from core.colloquio_grezzo_diagnostica import diagnostica_grezzo_colloquio

            grezzo_diag = diagnostica_grezzo_colloquio(dict(colloquio))
        except Exception:
            grezzo_diag = {}
    out["readiness"] = readiness
    out["grezzo_diag"] = grezzo_diag
    if isinstance(readiness.get("step1"), dict):
        out["step1_diag"] = readiness["step1"]
    if isinstance(soap, dict):
        avviso = soap.get("_grezzo_avviso")
        # Soft soglia grezzo<2000: non in UI (legacy SOAP può ancora averlo).
        if (
            isinstance(avviso, dict)
            and avviso.get("messaggio")
            and avviso.get("codice") != "grezzo_corto"
        ):
            out["grezzo_avviso"] = avviso
        # step1_avviso: jargon pipeline — non esporre in Smart (resta su SOAP per log).
        try:
            from core.soap_pipeline_warnings import get_pipeline_warnings_for_ui

            pipe_ui = get_pipeline_warnings_for_ui(soap)
            if pipe_ui:
                out["pipeline_warnings"] = pipe_ui
        except Exception:
            pipe = soap.get("_pipeline_warnings")
            if isinstance(pipe, list) and pipe:
                out["pipeline_warnings"] = pipe
    return out


class SmartClinicService:
    """Facade applicazione per API Smart."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager(Config.DB_PATH)
        self.paziente_model = PazienteModel(self.db)
        self.colloquio_model = ColloquioModel(self.db)
        self.analisi_model = AnalisiModel(self.db)
        self._v2 = ColloquioAnalysisServiceV2(
            colloquio_model=self.colloquio_model,
            analisi_model=self.analisi_model,
        )
        self._anag_db: Optional[DatabaseManager] = None
        self._anag_model = None
        self._bridge = None

    def _get_anag_model(self):
        if self._anag_model is None:
            from models.anagrafica import AnagraficaModel

            path = getattr(Config, "ANAGRAFICA_DB_PATH", None)
            if not path:
                raise SmartError("Database anagrafica non configurato.", status_code=503)
            self._anag_db = DatabaseManager(path)
            self._anag_model = AnagraficaModel(self._anag_db)
        return self._anag_model

    def _get_bridge(self):
        if self._bridge is None:
            from services.anagrafica_bridge import AnagraficaBridge

            self._bridge = AnagraficaBridge(
                db_clinica_path=Config.DB_PATH,
                db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
                api_url=None,
            )
        return self._bridge

    def _anag_by_codice(self, codice: str) -> Optional[Dict[str, Any]]:
        try:
            return self._get_anag_model().get_paziente_by_codice(_norm_codice(codice))
        except Exception:
            return None

    def _enrich(self, row: Mapping[str, Any], *, in_clinica: bool = True) -> Dict[str, Any]:
        pid = row.get("id") or row.get("codice_paziente")
        return _public_paziente(row, anag=self._anag_by_codice(str(pid or "")), in_clinica=in_clinica)

    def _accessible_ids(self, user: Mapping[str, Any]) -> set:
        uid, role, tipo = self._role_ctx(user)
        ids = self.paziente_model._get_pazienti_accessibili_ids(uid, role, tipo) or []
        return {_norm_codice(x) for x in ids if x}

    def ensure_clinica_stub(self, user: Mapping[str, Any], codice: str) -> str:
        """Se il codice esiste in Anagrafica ma non in Clinica, crea il record minimo."""
        pid = _norm_codice(codice)
        if self._fetch_paziente(pid):
            return pid
        anag = self._anag_by_codice(pid)
        if not anag:
            raise SmartError("Paziente non trovato in Clinica né in Anagrafica.", status_code=404)
        uid = user.get("user_id")
        creato_da = anag.get("creato_da")
        role = (user.get("ruolo") or "").strip().lower()
        if creato_da is not None and uid is not None and int(creato_da) != int(uid) and role not in (
            "admin",
            "supervisore",
        ):
            # consentito solo se già accessibile in clinica (caso raro)
            if pid not in self._accessible_ids(user):
                raise SmartError("Paziente anagrafico non accessibile.", status_code=403)
        ok, msg = self._get_bridge().crea_solo_codice_in_clinica(pid, user_id=uid)
        if not ok and "già presente" not in (msg or "").lower():
            raise SmartError(msg or "Attivazione clinica fallita.", status_code=400)
        return pid

    # --- access -------------------------------------------------------------

    def _role_ctx(self, user: Mapping[str, Any]) -> Tuple[Any, Optional[str], Optional[str]]:
        uid = user.get("user_id")
        role = (user.get("ruolo") or "").strip() or None
        tipo = user.get("tipo_supervisore")
        if tipo is not None:
            tipo = str(tipo).strip() or None
        return uid, role, tipo

    def assert_can_access_paziente(self, user: Mapping[str, Any], paziente_id: str) -> str:
        pid = _norm_codice(paziente_id)
        if not pid:
            raise SmartError("Codice paziente mancante.", status_code=400)
        uid, role, tipo = self._role_ctx(user)
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        ids = self.paziente_model._get_pazienti_accessibili_ids(uid, role, tipo) or []
        ids_norm = {_norm_codice(x) for x in ids}
        if pid not in ids_norm:
            raise SmartError("Paziente non accessibile.", status_code=403)
        return pid

    def _fetch_paziente(self, paziente_id: str) -> Optional[Dict[str, Any]]:
        """Lettura paziente senza cache Streamlit."""
        pid = _norm_codice(paziente_id)
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT id, data_visita, eta, sesso, peso, altezza,
                       data_registrazione, note, creato_da, data_primo_incontro,
                       stato_trattamento, terapista_referente_id, data_ultimo_incontro,
                       numero_incontri, fase_progetto, dati_sintetici, consenso_informato
                FROM pazienti
                WHERE id = ? AND data_eliminazione IS NULL
                """,
                (pid,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [
                "id",
                "data_visita",
                "eta",
                "sesso",
                "peso",
                "altezza",
                "data_registrazione",
                "note",
                "creato_da",
                "data_primo_incontro",
                "stato_trattamento",
                "terapista_referente_id",
                "data_ultimo_incontro",
                "numero_incontri",
                "fase_progetto",
                "dati_sintetici",
                "consenso_informato",
            ]
            return dict(zip(cols, row))

    # --- pazienti -----------------------------------------------------------

    def list_pazienti(self, user: Mapping[str, Any], *, limit: int = 50) -> List[Dict[str, Any]]:
        uid, role, tipo = self._role_ctx(user)
        rows = self.paziente_model.get_pazienti_operatore(uid, role, tipo) or []
        lim = max(1, min(int(limit or 50), 200))
        return [self._enrich(r, in_clinica=True) for r in rows[:lim]]

    def search_pazienti(
        self,
        user: Mapping[str, Any],
        *,
        q: str,
        criterio: str = "auto",
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Cerca in Clinica (codice, anche parziale) e Anagrafica (nome, cognome, CF, telefono).
        """
        raw = (q or "").strip()
        if not raw:
            return []
        lim = max(1, min(int(limit or 50), 200))
        uid, role, tipo = self._role_ctx(user)
        accessible = self._accessible_ids(user)
        out: List[Dict[str, Any]] = []
        seen: set = set()

        def _add(row: Mapping[str, Any], *, in_clinica: bool) -> None:
            pid = _norm_codice(row.get("id") or row.get("codice_paziente"))
            if not pid or pid in seen:
                return
            seen.add(pid)
            base = dict(row)
            if "id" not in base:
                base["id"] = pid
            out.append(self._enrich(base, in_clinica=in_clinica))

        # --- Clinica: codice (completo o frammento) ---
        code_q = _norm_codice(raw)
        if not code_q.upper().startswith("P-") and len(code_q) >= 3:
            # "AB12CD" / "ab12" → prova anche come frammento codice
            code_frag = code_q.upper()
        else:
            code_frag = code_q

        try:
            clin_rows = (
                self.paziente_model.cerca_pazienti(
                    "codice",
                    code_frag,
                    user_id=uid,
                    user_role=role,
                    tipo_supervisore=tipo,
                )
                or []
            )
        except Exception:
            clin_rows = []
        for r in clin_rows:
            _add(r, in_clinica=True)

        if _looks_like_codice(raw) and not out:
            anag = self._anag_by_codice(raw)
            if anag and self._anag_visible(user, anag, accessible):
                _add(anag, in_clinica=False)

        # --- Anagrafica: nome / cognome / CF / telefono ---
        # (sempre, anche se c'è già un hit clinico: arricchisce risultati diversi)
        if not _looks_like_codice(raw) or not out:
            nome = cognome = cf = telefono = None
            if _looks_like_cf(raw):
                cf = raw.upper()
            else:
                parts = [p for p in raw.replace(",", " ").split() if p]
                if len(parts) >= 2:
                    cognome, nome = parts[0], " ".join(parts[1:])
                elif len(parts) == 1:
                    token = parts[0]
                    if token.isdigit() or token.startswith("+"):
                        telefono = token
                    else:
                        cognome = token
            try:
                hits: List[Dict[str, Any]] = []
                model = self._get_anag_model()
                if cf or telefono or cognome or nome:
                    hits = (
                        model.cerca_paziente(
                            nome=nome if (nome and cognome) else None,
                            cognome=cognome,
                            codice_fiscale=cf,
                            telefono=telefono,
                            limit=lim,
                        )
                        or []
                    )
                # un solo token testuale: cerca anche come nome
                if cognome and not nome and not cf and not telefono:
                    extra = model.cerca_paziente(nome=cognome, limit=lim) or []
                    hits = hits + extra
                # due token: prova anche invertiti (Nome Cognome)
                if nome and cognome:
                    swapped = (
                        model.cerca_paziente(nome=cognome, cognome=nome, limit=lim) or []
                    )
                    hits = hits + swapped
            except SmartError:
                raise
            except Exception as e:
                # Se anagrafica non disponibile ma clinica ha già risultati, non bloccare
                if out:
                    return out[:lim]
                raise SmartError(
                    f"Ricerca anagrafica non disponibile: {e}", status_code=503
                ) from e

            for hit in hits:
                if not self._anag_visible(user, hit, accessible):
                    continue
                pid = _norm_codice(hit.get("codice_paziente"))
                clin = self._fetch_paziente(pid) if pid else None
                if clin:
                    _add(clin, in_clinica=True)
                else:
                    _add(hit, in_clinica=False)
                if len(out) >= lim:
                    break

        return out[:lim]

    def _anag_visible(
        self,
        user: Mapping[str, Any],
        anag: Mapping[str, Any],
        accessible: set,
    ) -> bool:
        pid = _norm_codice(anag.get("codice_paziente"))
        if pid and pid in accessible:
            return True
        uid = user.get("user_id")
        creato = anag.get("creato_da")
        if uid is not None and creato is not None:
            try:
                if int(creato) == int(uid):
                    return True
            except (TypeError, ValueError):
                pass
        # Record legacy senza creato_da: visibili nello stesso studio (installazione)
        if creato is None or creato == "":
            return True
        role = (user.get("ruolo") or "").strip().lower()
        return role in ("admin", "supervisore")

    def get_paziente(self, user: Mapping[str, Any], paziente_id: str) -> Dict[str, Any]:
        pid = _norm_codice(paziente_id)
        row = self._fetch_paziente(pid)
        if not row:
            # scheda solo anagrafica → attiva stub clinica se consentito
            self.ensure_clinica_stub(user, pid)
            row = self._fetch_paziente(pid)
        if not row:
            raise SmartError("Paziente non trovato.", status_code=404)
        self.assert_can_access_paziente(user, pid)
        return self._enrich(row, in_clinica=True)

    def get_percorso_timeline(
        self,
        user: Mapping[str, Any],
        paziente_id: str,
        *,
        current_colloquio_id: Optional[int] = None,
        limit: int = 12,
    ) -> Dict[str, Any]:
        """Timeline sedute + CTA per evolvere il percorso (nuovo colloquio)."""
        pid = self.assert_can_access_paziente(user, paziente_id)
        from application.smart.percorso_timeline import load_percorso_timeline_from_db

        return load_percorso_timeline_from_db(
            self.db,
            pid,
            current_colloquio_id=current_colloquio_id,
            limit=limit,
        )

    def _collect_prior_sedute_for_step4(
        self,
        paziente_id: str,
        current_colloquio_id: int,
        *,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Sedute analizzate strettamente PRECEDENTI alla corrente (data/id),
        più recenti prima. Se la corrente è inquadramento → nessuno storico
        (prima seduta del percorso: niente filo rosso multi-visita).
        """
        import json

        from application.smart.percorso_timeline import _profilo_label, _profilo_meta
        from application.smart.step4_scheda import PRIOR_SEDUTE_STEP4_MAX

        pid = str(paziente_id or "").strip()
        if not pid:
            return []
        max_n = max(1, min(int(limit), int(PRIOR_SEDUTE_STEP4_MAX)))
        try:
            cur_id = int(current_colloquio_id)
        except (TypeError, ValueError):
            return []

        cur_data = ""
        cur_profilo_raw = None
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    SELECT data_colloquio, profilo_percorso_json
                    FROM colloqui WHERE id = ? AND paziente_id = ?
                    """,
                    (cur_id, pid),
                )
                row = cur.fetchone()
                if row:
                    cur_data = str(row[0] or "")[:10]
                    cur_profilo_raw = row[1]
            except Exception:
                pass

        # Prima seduta di percorso (inquadramento): niente filo rosso da altre sedute
        try:
            meta = _profilo_meta(cur_profilo_raw)
            if (meta.get("tipo") or "") == "inquadramento" or (meta.get("kind") or "") == "start":
                return []
        except Exception:
            pass

        def _before_current(data_c: Any, cid: int) -> bool:
            """True se la seduta è cronologicamente prima della corrente."""
            ds = str(data_c or "")[:10]
            if cur_data and len(cur_data) >= 10 and len(ds) >= 10:
                if ds < cur_data:
                    return True
                if ds > cur_data:
                    return False
                return cid < cur_id
            return cid < cur_id

        out: List[Dict[str, Any]] = []
        with self.db.get_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    SELECT c.id, c.data_colloquio, c.profilo_percorso_json,
                           a.analisi_soap
                    FROM colloqui c
                    JOIN analisi a ON a.colloquio_id = c.id
                    WHERE c.paziente_id = ? AND c.id != ?
                    ORDER BY
                        CASE WHEN c.data_colloquio IS NULL THEN 0 ELSE 1 END DESC,
                        c.data_colloquio DESC,
                        c.id DESC,
                        a.data_analisi DESC,
                        a.id DESC
                    """,
                    (pid, cur_id),
                )
            except Exception:
                return []
            seen: set = set()
            cols = [d[0] for d in (cur.description or [])]
            for row in cur.fetchall():
                d = dict(zip(cols, row)) if cols else {}
                try:
                    cid = int(d.get("id"))
                except (TypeError, ValueError):
                    continue
                if cid in seen:
                    continue
                seen.add(cid)
                if not _before_current(d.get("data_colloquio"), cid):
                    continue
                soap = d.get("analisi_soap")
                if isinstance(soap, str) and soap.strip():
                    try:
                        soap = json.loads(soap)
                    except Exception:
                        continue
                if not isinstance(soap, dict) or not soap:
                    continue
                out.append(
                    {
                        "colloquio_id": cid,
                        "data_colloquio": d.get("data_colloquio"),
                        "profilo": _profilo_label(d.get("profilo_percorso_json")),
                        "soap": soap,
                    }
                )
                if len(out) >= max_n:
                    break
        return out

    def create_paziente_minimo_agenda(
        self,
        user: Mapping[str, Any],
        *,
        nome: str,
        cognome: str,
        telefono: str,
    ) -> Dict[str, Any]:
        """Stub anagrafico per Agenda: solo nome, cognome, telefono (no CF)."""
        n = (nome or "").strip()
        c = (cognome or "").strip()
        t = (telefono or "").strip()
        if not n or not c or not t:
            raise SmartError(
                "Inserisci cognome, nome e telefono.",
                status_code=400,
            )
        # create_paziente già scrive Clinica+Anagrafica senza loggare PII nel bridge
        return self.create_paziente(
            user,
            nome=n,
            cognome=c,
            telefono=t,
            anonimo=False,
        )

    def create_paziente(
        self,
        user: Mapping[str, Any],
        *,
        data_visita: Optional[str] = None,
        eta: Any = None,
        sesso: Optional[str] = None,
        peso: Any = None,
        altezza: Any = None,
        note: Optional[str] = None,
        anonimo: bool = False,
        nome: Optional[str] = None,
        cognome: Optional[str] = None,
        nickname: Optional[str] = None,
        codice_fiscale: Optional[str] = None,
        telefono: Optional[str] = None,
        email: Optional[str] = None,
        data_nascita: Optional[str] = None,
    ) -> Dict[str, Any]:
        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)

        has_identity = any(
            (x or "").strip()
            for x in (nome, cognome, codice_fiscale, telefono, email, data_nascita or "")
        )

        if anonimo and has_identity:
            raise SmartError(
                "Non puoi creare un paziente anonimo e compilare l’anagrafica insieme.",
                status_code=400,
            )

        # --- percorso con Anagrafica (identità) ---
        if has_identity and not anonimo:
            from core.utils import GeneratoreCodiciPaziente

            gen = GeneratoreCodiciPaziente()
            codice = None
            for _ in range(8):
                candidate = gen.genera_codice_semplice()
                if self._fetch_paziente(candidate):
                    continue
                if self._anag_by_codice(candidate):
                    continue
                codice = candidate
                break
            if not codice:
                raise SmartError("Impossibile generare un codice paziente univoco.", status_code=500)

            ok, msg = self._get_bridge().crea_solo_codice_in_clinica(
                codice, user_id=uid, fase_progetto="Fase 1", dati_sintetici=True
            )
            if not ok:
                raise SmartError(msg or "Creazione codice in Clinica fallita.", status_code=400)

            if any(
                v is not None and v != ""
                for v in (eta, sesso, peso, altezza, note, data_visita)
            ):
                try:
                    dv = (data_visita or date.today().isoformat()).strip()
                    with self.db.get_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            """
                            UPDATE pazienti
                            SET data_visita = ?,
                                eta = COALESCE(?, eta),
                                sesso = COALESCE(?, sesso),
                                peso = COALESCE(?, peso),
                                altezza = COALESCE(?, altezza),
                                note = COALESCE(?, note)
                            WHERE id = ?
                            """,
                            (dv, eta, sesso, peso, altezza, note, codice),
                        )
                        conn.commit()
                except Exception:
                    pass

            dati_anag = {
                "nome": (nome or "").strip() or None,
                "cognome": (cognome or "").strip() or None,
                "nickname": (nickname or "").strip() or None,
                "codice_fiscale": (codice_fiscale or "").strip().upper() or None,
                "telefono": (telefono or "").strip() or None,
                "email": (email or "").strip() or None,
                "data_nascita": (data_nascita or "").strip() or None,
            }
            ok_a, msg_a = self._get_anag_model().crea_paziente_anagrafico(
                codice, dati_anag, user_id=uid
            )
            if not ok_a:
                raise SmartError(msg_a or "Creazione anagrafica fallita.", status_code=400)

            row = self._fetch_paziente(codice)
            if not row:
                raise SmartError("Paziente creato ma non leggibile.", status_code=500)
            return self._enrich(row, in_clinica=True)

        # --- solo Clinica (anonimo o senza PII) ---
        if anonimo:
            res = self.paziente_model.crea_nuovo_paziente_anonimo(terapista_referente_id=uid)
            if not res or not res.get("successo"):
                raise SmartError(
                    (res or {}).get("errore") or "Creazione paziente anonimo fallita.",
                    status_code=400,
                )
            pid = res["codice_paziente"]
        else:
            dati = {
                "data_visita": (data_visita or date.today().isoformat()).strip(),
                "eta": eta,
                "sesso": sesso,
                "peso": peso,
                "altezza": altezza,
                "note": note,
            }
            dati = {k: v for k, v in dati.items() if v is not None and v != ""}
            if "data_visita" not in dati:
                dati["data_visita"] = date.today().isoformat()
            pid = self.paziente_model.crea_nuovo_paziente(dati, user_id=uid)
            if not pid:
                raise SmartError(
                    "Creazione paziente fallita (controlla data_visita e campi).",
                    status_code=400,
                )

        row = self._fetch_paziente(pid)
        if not row:
            raise SmartError("Paziente creato ma non leggibile.", status_code=500)
        return self._enrich(row, in_clinica=True)

    # --- colloqui -----------------------------------------------------------

    def create_colloquio(
        self,
        user: Mapping[str, Any],
        *,
        paziente_id: str,
        testo_colloquio: str,
        note_operatore: Optional[str] = None,
        data_colloquio: Optional[str] = None,
        acquisizione_modo: Optional[str] = None,
        acquisizione_segmenti_json: Optional[str] = None,
    ) -> Dict[str, Any]:
        pid = self.assert_can_access_paziente(user, paziente_id)
        testo = (testo_colloquio or "").strip()
        if len(testo) < 10:
            raise SmartError("Testo colloquio troppo corto.", status_code=400)

        try:
            from core.acquisizione_sessione import normalize_modo

            acq_modo = normalize_modo(acquisizione_modo)
        except Exception:
            acq_modo = "colloquio"

        cid, n_anon = self.colloquio_model.salva_colloquio(
            paziente_id=pid,
            testo_colloquio=testo,
            tipo_colloquio="Colloquio Anamnestico",
            note_operatore=note_operatore,
            data_colloquio=data_colloquio,
            modalita_classificazione="standard",
            acquisizione_modo=acq_modo,
            acquisizione_segmenti_json=acquisizione_segmenti_json,
        )
        if not cid:
            raise SmartError("Salvataggio colloquio fallito.", status_code=400)
        if note_operatore and str(note_operatore).strip():
            self._v2.aggiorna_note_operatore(
                colloquio_id=int(cid),
                note_aggiuntive=str(note_operatore).strip(),
            )

        colloquio = self.colloquio_model.get_colloquio_by_id(cid)
        if not colloquio:
            raise SmartError("Colloquio salvato ma non leggibile.", status_code=500)
        return {
            "colloquio_id": cid,
            "paziente_id": pid,
            "anonimizzazioni": int(n_anon or 0),
            "data_colloquio": colloquio.get("data_colloquio"),
            "testo_colloquio": colloquio.get("testo_colloquio"),
            "acquisizione_modo": colloquio.get("acquisizione_modo") or acq_modo,
        }

    # --- analisi / seduta ---------------------------------------------------

    def _resolve_api_key(self, user: Mapping[str, Any]) -> str:
        """Allineato a APIKeyManager: profilo Osteodan → secrets/session → env."""
        from core.api_key_manager import APIKeyManager

        uid = user.get("user_id") if user else None
        # Preferisci profilo utente (come analisi SOAP in Smart autenticato)
        if uid is not None:
            try:
                from core.auth import AuthManager

                key = AuthManager(self.db).get_api_key_utente(uid)
                if key:
                    return str(key).strip()
            except Exception:
                pass
        return APIKeyManager.get_gemini_api_key(user_id=uid) or ""

    def analizza_colloquio(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        force: bool = False,
        modello_gemini: Optional[str] = None,
    ) -> Dict[str, Any]:
        from application.smart.analysis_runtime import (
            compose_testo_analisi_from_colloquio,
            ensure_profilo_pre_analisi,
            resolve_smart_modello,
            seed_analysis_runtime,
        )

        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        pid = self.assert_can_access_paziente(user, colloquio.get("paziente_id"))

        esistenti = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id) or []
        if esistenti and not force:
            row = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
            return {
                "successo": True,
                "già_presente": True,
                "seduta": _public_seduta(colloquio, row),
            }

        _facts_cutover_early = False
        try:
            from core.soap_strangler.facts_pipeline import facts_cutover_enabled as _fce

            _facts_cutover_early = bool(_fce())
        except Exception:
            _facts_cutover_early = False

        api_key = self._resolve_api_key(user)
        if not api_key and not _facts_cutover_early:
            raise SmartError(
                "API key Gemini non configurata (profilo utente o GEMINI_API_KEY).",
                status_code=503,
            )

        from models.tart import TartModel
        from reingegnerizzazione_v2.ui.analysis_params import (
            decidi_modalita_analisi_per_paziente,
        )
        from services.analysis_service import AnalysisService
        from services.gemini_service import GeminiService
        from services.who_service import WHOService

        testo = compose_testo_analisi_from_colloquio(colloquio)
        from core.colloquio_grezzo_diagnostica import messaggio_errore_analisi_grezzo
        from core.colloquio_readiness import diagnostica_readiness_colloquio

        readiness = diagnostica_readiness_colloquio(colloquio)
        grezzo_diag = readiness.get("grezzo") or {}
        if readiness.get("blocca_analisi") or grezzo_diag.get("blocca_analisi"):
            raise SmartError(messaggio_errore_analisi_grezzo(grezzo_diag), status_code=400)
        if not (testo or "").strip():
            raise SmartError(messaggio_errore_analisi_grezzo(grezzo_diag), status_code=400)

        modello = resolve_smart_modello(modello_gemini)
        seed_analysis_runtime(user, modello=modello)
        raw_profilo, proposta_profilo = ensure_profilo_pre_analisi(
            self.colloquio_model, colloquio, testo
        )
        if not raw_profilo and not colloquio.get("profilo_percorso_json"):
            raise SmartError(
                "Conferma il profilo della seduta prima dell'analisi.",
                status_code=409,
            )
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) or colloquio
        if not proposta_profilo.get("già_impostato"):
            from application.smart.analysis_runtime import proponi_profilo_smart

            proposta_profilo = proponi_profilo_smart(
                self.colloquio_model, colloquio, testo
            )

        _profilo_json = colloquio.get("profilo_percorso_json")
        modalita = decidi_modalita_analisi_per_paziente(
            self.db,
            pid,
            colloquio_id,
            profilo_percorso_json=_profilo_json,
        )
        mc = colloquio.get("modalita_classificazione") or "standard"
        modalita_class = mc.strip().lower() if isinstance(mc, str) and mc.strip() else "standard"
        tipo_rilev = (
            colloquio.get("tipo_rilevazione_anatomica")
            or "PTF,Disfunzione_Somatica,Trigger_Point"
        )
        tipo_coll = colloquio.get("tipo_colloquio") or "Colloquio Anamnestico"
        solo_val = bool((proposta_profilo or {}).get("solo_valutazione"))

        # Cutover facts (opt-in): SOAP body da compiler; Gemini SOAP saltato (ICD vuoto).
        # Default OFF — vedi ANETOMY_SOAP_FACTS_CUTOVER in docs/SOAP_FACTS_PIPELINE.md
        _facts_cutover = bool(_facts_cutover_early)

        analysis = None
        if _facts_cutover:
            from application.smart.analysis_runtime import attach_notes_to_soap
            from core.soap_strangler.facts_pipeline import (
                draft_to_production_soap,
                run_facts_pipeline,
            )

            notes_op = str(colloquio.get("note_operatore") or "").strip()
            fp = run_facts_pipeline(
                testo,
                grezzo_ref=str(colloquio_id),
                note_cliniche=notes_op,
            )
            soap_cut = draft_to_production_soap(
                fp.get("draft") or {},
                verifica=list(fp.get("verifica") or []),
            )
            attach_notes_to_soap(soap_cut, colloquio, testo_analisi=testo)
            soap_cut["_soap_facts_cutover"] = True
            soap_cut["_soap_facts_shadow"] = {
                "ok": bool(fp.get("ok")),
                "n_facts": (fp.get("metrics") or {}).get("n_facts"),
                "n_verifica": (fp.get("metrics") or {}).get("n_verifica"),
                "cutover": True,
                "verifica": list(fp.get("verifica") or [])[:24],
            }
            try:
                from core.soap_strangler.facts_pipeline import _verifica_for_ui

                soap_cut["_verifica_ui"] = _verifica_for_ui(
                    soap_cut.get("verifica") or []
                )
            except Exception:
                soap_cut["_verifica_ui"] = []
            risultato = {
                "successo": True,
                "analisi_soap": soap_cut,
                "codici_icd": [],
                "red_flags": [],
                "errori": [],
                "tempo_impiegato": 0,
                "_facts_cutover": True,
            }
        else:
            gemini = GeminiService(
                colloquio_model=self.colloquio_model,
                analisi_model=self.analisi_model,
            )
            analysis = AnalysisService(
                gemini, WHOService(db_manager=self.db), tart_model=TartModel(self.db)
            )
            risultato = analysis.analizza_colloquio_completo(
                testo,
                pid,
                api_key,
                modalita=modalita,
                colloquio_id=colloquio_id,
                tipo_colloquio=tipo_coll,
                modalita_classificazione=modalita_class,
                tipo_rilevazione_anatomica=tipo_rilev,
                modello_gemini=modello,
                solo_valutazione=solo_val,
                profilo_percorso_json=_profilo_json,
            )
        if not risultato.get("successo"):
            errs = risultato.get("errori") or []
            msg = (
                "; ".join(str(e) for e in errs) if errs else "Analisi non completata."
            )
            err_code = None
            try:
                from core.soap_token_fail_calm import (
                    CODE_TOKEN_FAIL_CALM,
                    format_calm_errori_list,
                    is_token_fail_calm_case,
                )

                soap_fail = risultato.get("analisi_soap")
                if is_token_fail_calm_case(msg, soap=soap_fail, errori=errs):
                    msg = format_calm_errori_list()
                    err_code = CODE_TOKEN_FAIL_CALM
            except Exception:
                err_code = None
            raise SmartError(msg, status_code=502, code=err_code)
        if not risultato.get("analisi_soap"):
            raise SmartError("Analisi completata senza SOAP valida.", status_code=502)

        # Note → SOAP + facts shadow/enrich (anche se motori corpus non hanno girato)
        # Con cutover già applicato: shadow/enrich restano disponibili (idempotenti).
        try:
            from application.smart.analysis_runtime import attach_notes_to_soap
            from core.soap_corpus_gate import applica_motori_soap_corpus

            soap_wire = risultato.get("analisi_soap")
            if isinstance(soap_wire, dict):
                attach_notes_to_soap(soap_wire, colloquio, testo_analisi=testo)
                # Motori + facts shadow (default ON) + enrich O/A/P additivo da note
                # (cutover ON → replace body da compiler in maybe_run_facts_shadow)
                soap_wire = applica_motori_soap_corpus(
                    soap_wire,
                    grezzo=testo,
                    o_mode="canonizza",
                    s_finalize=False,
                )
                risultato["analisi_soap"] = soap_wire
        except Exception:
            pass

        # Step 4 — scheda Smart LLM (dopo SOAP + Step 3 codici, prima del salvataggio)
        try:
            from application.smart.step4_scheda import attach_smart_scheda
            from core.lateralita_chiarimenti_anamnesi import (
                finalizza_lateralita_incerta_da_colloquio,
            )

            soap_out = risultato.get("analisi_soap")
            if isinstance(soap_out, dict):
                prior = self._collect_prior_sedute_for_step4(pid, colloquio_id)
                attach_smart_scheda(
                    soap_out,
                    data_colloquio=colloquio.get("data_colloquio"),
                    api_key=api_key,
                    modello=modello,
                    use_llm=True,
                    prior_sedute=prior,
                    paziente_id=pid,
                    professionista=self._professionista_refs(user),
                )
                soap_out, codici_out = finalizza_lateralita_incerta_da_colloquio(
                    soap_out,
                    colloquio,
                    codici=risultato.get("codici_icd"),
                )
                risultato["analisi_soap"] = soap_out
                if codici_out is not None:
                    risultato["codici_icd"] = codici_out
        except Exception:
            pass

        # Completeness Codici: se S ha domini senza P1 (anche cutover ICD vuoto),
        # integra deterministico prima del salvataggio — senza banner seed ICF.
        try:
            from application.smart.codes_grid_edit import ensure_p1_da_subjective

            soap_fill = risultato.get("analisi_soap")
            codes_fill = risultato.get("codici_icd")
            soap_fill, codes_fill, changed = ensure_p1_da_subjective(
                soap_fill, codes_fill
            )
            if changed:
                risultato["analisi_soap"] = soap_fill
                risultato["codici_icd"] = codes_fill
        except Exception:
            pass

        # Quarantena: P2→storia soft OFF — APR grezzo restano in Anamnesi patologica
        # anche se già in Codici/Lettura (es. intervento piede/vite 248).
        try:
            from core.soap_phased_pipeline import ensure_apr_grezzo_in_storia_soap

            soap_apr = risultato.get("analisi_soap")
            if isinstance(soap_apr, dict):
                soap_apr = ensure_apr_grezzo_in_storia_soap(soap_apr, testo or "")
                risultato["analisi_soap"] = soap_apr
        except Exception:
            pass

        self._v2.salva_analisi_colloquio(
            colloquio_id=colloquio_id,
            paziente_id=pid,
            risultati=risultato,
        )
        self._v2.marca_data_analisi_colloquio(colloquio_id)

        # Come ui/pages._persisti: TART/DS → tart_rilevazioni (PTF / Valutazione DS).
        # Senza questo il path Smart lascia Dati strumentali vuoti pur con DS in SOAP.
        try:
            soap_db = None
            row_pre = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
            if isinstance(row_pre, dict):
                soap_db = row_pre.get("analisi_soap")
                if isinstance(soap_db, str) and soap_db.strip():
                    import json as _json_tart_smart

                    soap_db = _json_tart_smart.loads(soap_db)
                if isinstance(soap_db, dict):
                    risultato["analisi_soap"] = soap_db
            _asvc = analysis
            if _asvc is None:
                _asvc = AnalysisService(
                    GeminiService(
                        colloquio_model=self.colloquio_model,
                        analisi_model=self.analisi_model,
                    ),
                    WHOService(db_manager=self.db),
                    tart_model=TartModel(self.db),
                )
            _asvc.salva_tart_dopo_persist(
                paziente_id=pid,
                colloquio_id=colloquio_id,
                risultati=risultato,
                tipo_rilevazione_anatomica=tipo_rilev or "",
                api_key=api_key,
                testo_colloquio=testo or "",
                soap_override=soap_db if isinstance(soap_db, dict) else None,
            )
        except Exception:
            pass

        colloquio2 = self.colloquio_model.get_colloquio_by_id(colloquio_id) or colloquio
        row = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
        return {
            "successo": True,
            "già_presente": False,
            "tempo_impiegato": risultato.get("tempo_impiegato"),
            "modello_ai": modello,
            "seduta": _public_seduta(
                colloquio2,
                row,
                profilo=proposta_profilo,
                modello_ai=modello,
            ),
        }

    def get_seduta(self, user: Mapping[str, Any], colloquio_id: int) -> Dict[str, Any]:
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        self.assert_can_access_paziente(user, colloquio.get("paziente_id"))
        row = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
        out = _public_seduta(colloquio, row)
        lista = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id) or []
        out["analisi_count"] = len(lista)
        return out

    def ack_verifica_items(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        item_ids: Optional[List[str]] = None,
        ack_all: bool = False,
    ) -> Dict[str, Any]:
        """
        Persiste acknowledgement punti verifica[] (ambiguità da confermare).
        Gli id sono quelli di ``_verifica_ui`` / ``verifica_da_confermare``.
        """
        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not isinstance(soap, dict):
            raise SmartError("Nessuna SOAP da aggiornare.", status_code=404)
        soap = dict(soap)
        ack = list(soap.get("_verifica_ack") or [])
        ack_set = {str(x.get("id") if isinstance(x, dict) else x) for x in ack}
        pending = list(seduta.get("verifica_da_confermare") or soap.get("_verifica_ui") or [])
        chosen: List[str] = []
        if ack_all:
            chosen = [str(p.get("id") or "") for p in pending if isinstance(p, dict)]
        else:
            chosen = [str(x).strip() for x in (item_ids or []) if str(x).strip()]
        for cid in chosen:
            if not cid or cid in ack_set:
                continue
            ack.append({"id": cid})
            ack_set.add(cid)
        soap["_verifica_ack"] = ack
        try:
            from core.soap_strangler.facts_pipeline import _verifica_for_ui

            soap["_verifica_ui"] = _verifica_for_ui(
                soap.get("verifica")
                or (soap.get("_soap_facts_shadow") or {}).get("verifica")
                or [],
                acknowledged=ack,
            )
        except Exception:
            soap["_verifica_ui"] = [
                p
                for p in pending
                if isinstance(p, dict) and str(p.get("id") or "") not in ack_set
            ]
        self.patch_soap(
            user,
            colloquio_id,
            analisi_soap=soap,
            rebuild_scheda=False,
            skip_ricalcola_assessment=True,
        )
        return {
            "ok": True,
            "acked": chosen,
            "remaining": soap.get("_verifica_ui") or [],
        }

    def elimina_analisi_seduta(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        analisi_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Elimina un'analisi della seduta riusando ``AnalisiModel.elimina_analisi``
        (reset Step 1, TART/termini, repository — stesso comportamento di Clinica).
        """
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        pid = self.assert_can_access_paziente(user, colloquio.get("paziente_id"))

        lista = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id) or []
        if not lista:
            raise SmartError("Nessuna analisi da eliminare per questa seduta.", status_code=404)

        ids_colloquio = {int(a["id"]) for a in lista if a.get("id") is not None}
        target_id = analisi_id
        if target_id is None:
            ultima = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
            target_id = (ultima or {}).get("id")
        else:
            try:
                target_id = int(target_id)
            except (TypeError, ValueError) as e:
                raise SmartError("Identificativo analisi non valido.", status_code=400) from e
            if target_id not in ids_colloquio:
                raise SmartError(
                    "L'analisi indicata non appartiene a questa seduta.",
                    status_code=400,
                )

        if not target_id:
            raise SmartError("Analisi non trovata.", status_code=404)

        ok = self.analisi_model.elimina_analisi(target_id)
        if not ok:
            raise SmartError("Eliminazione analisi fallita.", status_code=500)

        rimanenti = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id) or []
        return {
            "eliminated_id": target_id,
            "colloquio_id": colloquio_id,
            "paziente_id": pid,
            "remaining_count": len(rimanenti),
            "had_multiple": len(lista) > 1,
        }

    def patch_soap(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        analisi_soap: Optional[Dict[str, Any]] = None,
        codici_icd: Optional[List[Any]] = None,
        rebuild_scheda: bool = True,
        skip_ricalcola_assessment: bool = False,
        preserva_codici_operatore: bool = False,
    ) -> Dict[str, Any]:
        if analisi_soap is None and codici_icd is None:
            raise SmartError("Nessun campo da aggiornare.", status_code=400)

        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        self.assert_can_access_paziente(user, colloquio.get("paziente_id"))

        row = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
        if not row or not row.get("id"):
            raise SmartError("Nessuna analisi SOAP per questo colloquio.", status_code=404)

        if isinstance(analisi_soap, dict):
            # Non perdere la scheda Step 4 nel polish (copia superficiale + eventuali strip).
            scheda_keep = None
            try:
                from application.smart.step4_scheda import SMART_SCHEDA_KEY

                raw_sc = analisi_soap.get(SMART_SCHEDA_KEY)
                if isinstance(raw_sc, dict):
                    scheda_keep = dict(raw_sc)
            except Exception:
                scheda_keep = None
            try:
                from core.soap_pipeline_b.polish_referto import polish_soap_after_pipeline_b

                analisi_soap = polish_soap_after_pipeline_b(dict(analisi_soap))
            except Exception:
                pass
            if scheda_keep is not None:
                try:
                    from application.smart.step4_scheda import SMART_SCHEDA_KEY

                    analisi_soap[SMART_SCHEDA_KEY] = scheda_keep
                except Exception:
                    pass
            if rebuild_scheda:
                try:
                    from application.smart.step4_scheda import attach_smart_scheda
                    from core.lateralita_chiarimenti_anamnesi import (
                        finalizza_lateralita_incerta_da_colloquio,
                    )

                    attach_smart_scheda(
                        analisi_soap,
                        data_colloquio=colloquio.get("data_colloquio"),
                        use_llm=False,
                        paziente_id=colloquio.get("paziente_id"),
                    )
                    analisi_soap, codici_icd = finalizza_lateralita_incerta_da_colloquio(
                        analisi_soap,
                        colloquio,
                        codici=codici_icd,
                    )
                except Exception:
                    pass

        # Griglia/quick codici: non legare skip_allinea a skip_ricalcola —
        # preserva sempre la lista operatore se richiesta esplicitamente.
        _skip_allinea = bool(
            skip_ricalcola_assessment
            or preserva_codici_operatore
            or (
                isinstance(analisi_soap, dict)
                and analisi_soap.get("_smart_report_edited")
            )
        )
        ok = self.analisi_model.update_analisi(
            row["id"],
            analisi_soap=analisi_soap,
            codici_icd=codici_icd,
            skip_ricalcola_assessment=skip_ricalcola_assessment,
            skip_allinea_codici_subjective=_skip_allinea,
            preserva_codici_operatore=preserva_codici_operatore,
        )
        if not ok:
            raise SmartError("Aggiornamento SOAP fallito.", status_code=500)

        row2 = self.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id)
        return _public_seduta(colloquio, row2)

    def update_smart_report(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        form: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Modifica report Smart (S/A/O/P + flags) e persiste sulla SOAP dell'analisi."""
        from application.smart.soap_report_edit import (
            apply_report_edit_to_soap,
            learn_from_smart_report_edit,
        )

        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not soap:
            raise SmartError("Nessuna SOAP da aggiornare.", status_code=404)
        new_soap = apply_report_edit_to_soap(soap, form)
        try:
            learn_from_smart_report_edit(
                db=self.analisi_model.db,
                user=user,
                old_soap=soap,
                new_soap=new_soap,
            )
        except Exception:
            pass
        # apply_report_edit ha già aggiornato _smart_scheda (testo Step 4 incluso).
        # Non ricostruire A dai codici ICD: altrimenti sintesi/sintomi tornano come prima.
        return self.patch_soap(
            user,
            colloquio_id,
            analisi_soap=new_soap,
            rebuild_scheda=False,
            skip_ricalcola_assessment=True,
        )

    def update_smart_quick(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        form: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch rapido VAS / PHS / codici VAS / RF senza aprire il form pesante.

        Scrive ``vas_condizione`` su SOAP e sulla colonna ``codici_icd`` (stesso
        store della pagina Codici in Clinica).
        """
        from application.smart.soap_report_edit import apply_quick_edit_to_soap

        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not soap:
            raise SmartError("Nessuna SOAP da aggiornare.", status_code=404)
        codici_col = seduta.get("codici_icd")
        new_soap = apply_quick_edit_to_soap(
            soap, form, codes_fallback=codici_col
        )
        # Sync colonna Clinica quando il quick ha toccato VAS per codice
        codici_out = None
        patched = new_soap.pop("_quick_codici_icd", None) if isinstance(new_soap, dict) else None
        if isinstance(patched, list):
            codici_out = patched
        elif isinstance(codici_col, list) and any(
            str(k).startswith("qe_cod_vas_") or str(k).startswith("qe_traj_vas_")
            for k in (form or {}).keys()
        ):
            # Fallback: riusa classificazione_icd se presente
            cl = (new_soap or {}).get("classificazione_icd")
            if isinstance(cl, list):
                codici_out = cl
        return self.patch_soap(
            user,
            colloquio_id,
            analisi_soap=new_soap,
            codici_icd=codici_out,
            rebuild_scheda=False,
            skip_ricalcola_assessment=True,
            preserva_codici_operatore=bool(codici_out),
        )

    def search_who_codes_smart(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        query: str,
        *,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """Ricerca ICD/ICF WHO (stesso backend Clinica ``cerca_codici_griglia_standard``)."""
        # Gate seduta: stesso accesso della griglia.
        self.get_seduta(user, colloquio_id)
        q = str(query or "").strip()
        if len(q) < 2:
            return {"ok": True, "query": q, "results": [], "messages": ["Digita almeno 2 caratteri."]}
        api_key = ""
        try:
            api_key = self._resolve_api_key(user) or ""
        except Exception:
            api_key = ""
        if not api_key:
            try:
                from core.api_key_manager import APIKeyManager

                api_key = APIKeyManager.get_gemini_api_key() or ""
            except Exception:
                api_key = ""
        db = getattr(self, "db", None) or getattr(getattr(self, "analisi_model", None), "db", None)
        from core.classification_card_search import (
            cerca_codici_griglia_standard,
            format_riga_risultato_ricerca_griglia,
        )

        try:
            raw = cerca_codici_griglia_standard(
                q, api_key or None, db_manager=db, limit=max(5, min(int(limit or 20), 40))
            )
        except Exception as exc:
            raise SmartError(f"Ricerca WHO non riuscita: {exc}", status_code=502) from exc
        results = []
        for r in raw or []:
            if not isinstance(r, dict):
                continue
            results.append(
                {
                    "codice": str(r.get("codice") or "").strip(),
                    "descrizione": str(r.get("descrizione") or "").strip(),
                    "fonte": str(r.get("fonte") or "").strip(),
                    "asse": str(r.get("asse") or "").strip(),
                    "label": format_riga_risultato_ricerca_griglia(r),
                }
            )
        return {"ok": True, "query": q, "results": results, "messages": []}

    def update_smart_codes_grid(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        rows: Any,
        *,
        integra_da_s: bool = False,
    ) -> Dict[str, Any]:
        """Salva griglia Codici Smart (batch): SOAP + colonna ``codici_icd``.

        ``rows``: lista dict o form con campi ``cg_*`` / JSON ``rows``.
        """
        from application.smart.codes_grid_edit import (
            apply_grid_edit_to_soap,
            codici_a_righe_smart_edit,
            ensure_p1_da_subjective,
            rows_from_form,
        )

        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not soap:
            raise SmartError("Nessuna SOAP da aggiornare.", status_code=404)
        codici_col = seduta.get("codici_icd")

        if integra_da_s and not rows:
            soap2, codes2, changed = ensure_p1_da_subjective(soap, codici_col)
            if not changed:
                return {
                    "seduta": seduta,
                    "rows": codici_a_righe_smart_edit(codici_col or []),
                    "codes_count": len(codici_col or [])
                    if isinstance(codici_col, list)
                    else 0,
                    "changed": False,
                }
            out = self.patch_soap(
                user,
                colloquio_id,
                analisi_soap=soap2,
                codici_icd=codes2,
                rebuild_scheda=False,
                skip_ricalcola_assessment=True,
                preserva_codici_operatore=True,
            )
            saved = out.get("codici_icd") if isinstance(out, dict) else None
            codes_ret = saved if isinstance(saved, list) else codes2
            return {
                "seduta": out,
                "rows": codici_a_righe_smart_edit(codes_ret),
                "codes_count": len(codes_ret),
                "changed": True,
            }

        if isinstance(rows, Mapping) and not isinstance(rows, list):
            row_list = rows_from_form(rows)
        elif isinstance(rows, list):
            row_list = rows
        else:
            row_list = rows_from_form({"rows": rows})

        new_soap, merged = apply_grid_edit_to_soap(
            soap, row_list, codes_fallback=codici_col
        )
        if isinstance(new_soap, dict):
            new_soap.pop("_quick_codici_icd", None)
        out = self.patch_soap(
            user,
            colloquio_id,
            analisi_soap=new_soap,
            codici_icd=merged,
            rebuild_scheda=False,
            skip_ricalcola_assessment=True,
            preserva_codici_operatore=True,
        )
        # Righe da ciò che è davvero in DB (non dallo snapshot pre-persist).
        saved = out.get("codici_icd") if isinstance(out, dict) else None
        codes_ret = saved if isinstance(saved, list) else merged
        return {
            "seduta": out,
            "rows": codici_a_righe_smart_edit(codes_ret),
            "codes_count": len(codes_ret),
            "changed": True,
        }

    def rigenera_scheda_smart(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        use_llm: bool = True,
    ) -> Dict[str, Any]:
        """Step 4 on-demand: ricostruisce `_smart_scheda` dalla SOAP e salva."""
        from application.smart.analysis_runtime import resolve_smart_modello
        from application.smart.step4_scheda import attach_smart_scheda

        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not isinstance(soap, dict) or not soap:
            raise SmartError("Nessuna SOAP da cui generare la scheda.", status_code=404)

        api_key = self._resolve_api_key(user) if use_llm else ""
        if use_llm and not api_key:
            raise SmartError(
                "API key Gemini non configurata: impossibile rigenerare la scheda con AI.",
                status_code=503,
            )
        modello = resolve_smart_modello(None)
        prior = self._collect_prior_sedute_for_step4(
            seduta.get("paziente_id") or "", colloquio_id
        )
        attach_smart_scheda(
            soap,
            data_colloquio=seduta.get("data_colloquio"),
            api_key=api_key or None,
            modello=modello,
            use_llm=bool(use_llm and api_key),
            prior_sedute=prior,
            paziente_id=seduta.get("paziente_id"),
            professionista=self._professionista_refs(user),
        )
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                finalizza_lateralita_incerta_da_colloquio,
            )

            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) or seduta
            soap, _ = finalizza_lateralita_incerta_da_colloquio(soap, colloquio)
        except Exception:
            pass
        # Non ricostruire in patch_soap: altrimenti use_llm=False sovrascrive lo Step 4 LLM.
        return self.patch_soap(
            user, colloquio_id, analisi_soap=soap, rebuild_scheda=False
        )

    def proponi_correzione_vocale(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        correzione: str,
        *,
        use_gemini: bool = True,
    ) -> Dict[str, Any]:
        """Da testo dettato/trascritto → anteprima patch report (non salva ancora)."""
        from application.smart.voce_correzione import build_patch_preview

        seduta = self.get_seduta(user, colloquio_id)
        soap = seduta.get("analisi_soap")
        if not soap:
            raise SmartError("Nessuna SOAP da correggere.", status_code=404)
        try:
            preview = build_patch_preview(soap, correzione, use_gemini=use_gemini)
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e
        preview["seduta"] = seduta
        return preview

    def get_profilo_gate(self, user: Mapping[str, Any], colloquio_id: int) -> Dict[str, Any]:
        """Dati per conferma profilo pre-analisi (come Clinica)."""
        from application.smart.analysis_runtime import (
            compose_testo_analisi_from_colloquio,
            proponi_profilo_smart,
        )
        from core.colloquio_readiness import diagnostica_readiness_colloquio
        from core.percorso_clinico_profilo import etichetta_profilo, help_profilo
        from core.resoconto_clinico import (
            PROFILO_RESOCONTO_AUTO,
            SORGENTE_AUTO,
            SORGENTE_COLLOQUIO,
            SORGENTE_RESOCONTO,
            etichetta_profilo_resoconto_ui,
            etichetta_sorgente_input,
        )
        from core.seduta_percorso_clinico import TipoSedutaPercorso

        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        pid = self.assert_can_access_paziente(user, colloquio.get("paziente_id"))
        testo = compose_testo_analisi_from_colloquio(colloquio)
        proposta = proponi_profilo_smart(self.colloquio_model, colloquio, testo)
        opzioni = [
            {
                "value": e.value,
                "label": etichetta_profilo(e),
                "help": help_profilo(e),
            }
            for e in TipoSedutaPercorso
        ]
        opzioni_sorgente = [
            {"value": v, "label": etichetta_sorgente_input(v)}
            for v in (SORGENTE_AUTO, SORGENTE_RESOCONTO, SORGENTE_COLLOQUIO)
        ]
        opzioni_profilo_resoconto = [
            {"value": v, "label": etichetta_profilo_resoconto_ui(v)}
            for v in (PROFILO_RESOCONTO_AUTO, "singola_seduta", "ciclo_percorso")
        ]
        readiness = diagnostica_readiness_colloquio(colloquio)
        return {
            "colloquio_id": colloquio_id,
            "paziente_id": pid,
            "proposta": proposta,
            "opzioni": opzioni,
            "opzioni_sorgente": opzioni_sorgente,
            "opzioni_profilo_resoconto": opzioni_profilo_resoconto,
            "ha_analisi": bool(
                self.analisi_model.get_analisi_by_colloquio_id(colloquio_id)
            ),
            "readiness": readiness,
            "grezzo_diag": readiness.get("grezzo") or {},
            "note_operatore": (colloquio.get("note_operatore") or "") or "",
        }

    def conferma_profilo_e_analizza(
        self,
        user: Mapping[str, Any],
        colloquio_id: int,
        *,
        tipo: str,
        solo_valutazione: bool = False,
        sorgente_input: str = "auto",
        profilo_resoconto: str = "auto",
        note_operatore: Optional[str] = None,
        force: bool = False,
        modello_gemini: Optional[str] = None,
    ) -> Dict[str, Any]:
        from application.smart.analysis_runtime import salva_profilo_scelta

        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
        if not colloquio:
            raise SmartError("Colloquio non trovato.", status_code=404)
        self.assert_can_access_paziente(user, colloquio.get("paziente_id"))
        try:
            salva_profilo_scelta(
                self.colloquio_model,
                colloquio,
                tipo=tipo,
                solo_valutazione=solo_valutazione,
                sorgente_input=sorgente_input,
                profilo_resoconto=profilo_resoconto,
            )
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e
        # Form profilo: persisti note prima dell'analisi (anche vuote se inviate).
        if note_operatore is not None:
            self._v2.aggiorna_note_operatore(
                colloquio_id=int(colloquio_id),
                note_aggiuntive=str(note_operatore),
                allow_empty=True,
            )
        return self.analizza_colloquio(
            user,
            colloquio_id,
            force=force,
            modello_gemini=modello_gemini,
        )

    def genera_pdf_soap(self, user: Mapping[str, Any], colloquio_id: int) -> bytes:
        seduta = self.get_seduta(user, colloquio_id)
        if not seduta.get("analisi_soap"):
            raise SmartError("Nessuna SOAP da esportare.", status_code=404)
        label = None
        try:
            pz = self.get_paziente(user, seduta["paziente_id"])
            label = pz.get("label")
        except Exception:
            pass
        from application.smart.soap_pdf import genera_pdf_soap_smart

        return genera_pdf_soap_smart(
            seduta=seduta,
            paziente_label=label,
            operatore=(user.get("username") if isinstance(user, Mapping) else None),
            professionista=self._professionista_refs(user),
        )

    def _professionista_refs(self, user: Mapping[str, Any]) -> Dict[str, Any]:
        """Campi disponibili sul profilo utente (senza inventare)."""
        refs: Dict[str, Any] = {}
        if isinstance(user, Mapping):
            for k in (
                "username",
                "nome",
                "cognome",
                "email",
                "struttura",
                "logo_personalizzato",
            ):
                v = user.get(k)
                if v not in (None, ""):
                    refs[k] = str(v).strip()
        uid = user.get("user_id") if isinstance(user, Mapping) else None
        if not uid:
            return refs
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT nome, cognome, username, email, telefono, pec,
                           struttura, nome_studio, footer_report, logo_personalizzato
                    FROM utenti WHERE id = ?
                    """,
                    (int(uid),),
                )
                row = cur.fetchone()
            if not row:
                return refs
            # sqlite Row o tuple
            keys = (
                "nome",
                "cognome",
                "username",
                "email",
                "telefono",
                "pec",
                "struttura",
                "nome_studio",
                "footer_report",
                "logo_personalizzato",
            )
            if hasattr(row, "keys"):
                for k in keys:
                    try:
                        v = row[k]
                    except Exception:
                        v = None
                    if v not in (None, ""):
                        refs[k] = str(v).strip()
            else:
                for k, v in zip(keys, row):
                    if v not in (None, ""):
                        refs[k] = str(v).strip()
        except Exception:
            # Colonne assenti su DB vecchi: resta username
            pass
        try:
            from core.auth import AuthManager

            footer = AuthManager(self.db).get_footer_report_utente(int(uid))
            if footer and str(footer).strip():
                refs["footer_report"] = str(footer).strip()
        except Exception:
            pass
        return refs

    @staticmethod
    def _trascrizione_export_da_seduta(seduta: Mapping[str, Any]) -> str:
        """Grezzo + note operatore per arricchire P in export (evidence-gated).

        Le note digitate dal terapista vanno nel corpus: altrimenti export PDF /
        relazione non vede zampa d'oca / onde d'urto / laser digitati in Smart.
        """
        base = ""
        for key in (
            "testo_colloquio_grezzo",
            "testo_colloquio",
            "testo_colloquio_pulito",
        ):
            t = str(seduta.get(key) or "").strip()
            if len(t) >= 80:
                base = t
                break
        if not base:
            soap = seduta.get("analisi_soap")
            if isinstance(soap, dict):
                for key in ("_trascrizione_riferimento", "_testo_colloquio_grezzo"):
                    t = str(soap.get(key) or "").strip()
                    if len(t) >= 80:
                        base = t
                        break
        note_op = ""
        try:
            from application.smart.note_operatore_export import resolve_note_operatore_export

            note_op = resolve_note_operatore_export(seduta)
        except Exception:
            note_op = str(seduta.get("note_operatore") or "").strip()
        if note_op:
            marker = "NOTE AGGIUNTIVE DELL'OPERATORE"
            if marker not in (base or "").upper():
                block = f"\n\n{marker}:\n{note_op}"
                return (base + block).strip() if base else f"{marker}:\n{note_op}"
        return base

    def genera_pdf_report(self, user: Mapping[str, Any], colloquio_id: int) -> bytes:
        """PDF nota collega (handoff), distinto dalla SOAP e dalla relazione clinica."""
        seduta = self.get_seduta(user, colloquio_id)
        if not seduta.get("analisi_soap"):
            raise SmartError("Nessun report Smart da esportare.", status_code=404)
        from application.smart.quadro_operativo import build_quadro_operativo
        from application.smart.soap_pdf import genera_pdf_report_smart

        quadro = build_quadro_operativo(
            seduta.get("analisi_soap"),
            profilo=seduta.get("profilo") if isinstance(seduta.get("profilo"), dict) else None,
            data_colloquio=seduta.get("data_colloquio"),
            trascrizione=self._trascrizione_export_da_seduta(seduta),
        )
        prof = self._professionista_refs(user)
        label = None
        try:
            pz = self.get_paziente(user, seduta["paziente_id"])
            label = pz.get("label")
        except Exception:
            pass
        return genera_pdf_report_smart(
            seduta=seduta,
            quadro=quadro if isinstance(quadro, dict) else {},
            paziente_label=label,
            operatore=(user.get("username") if isinstance(user, Mapping) else None),
            professionista=prof,
        )

    def genera_pdf_relazione_clinica(self, user: Mapping[str, Any], colloquio_id: int) -> bytes:
        """PDF relazione clinica formale (assicurazioni, commissioni, usi ufficiali)."""
        seduta = self.get_seduta(user, colloquio_id)
        if not seduta.get("analisi_soap"):
            raise SmartError("Nessuna scheda Smart da esportare.", status_code=404)
        from application.smart.quadro_operativo import build_quadro_operativo
        from application.smart.soap_pdf import genera_pdf_relazione_clinica_smart

        quadro = build_quadro_operativo(
            seduta.get("analisi_soap"),
            profilo=seduta.get("profilo") if isinstance(seduta.get("profilo"), dict) else None,
            data_colloquio=seduta.get("data_colloquio"),
            trascrizione=self._trascrizione_export_da_seduta(seduta),
        )
        label = None
        try:
            pz = self.get_paziente(user, seduta["paziente_id"])
            label = pz.get("label")
        except Exception:
            pass
        return genera_pdf_relazione_clinica_smart(
            seduta=seduta,
            quadro=quadro if isinstance(quadro, dict) else {},
            paziente_label=label,
            operatore=(user.get("username") if isinstance(user, Mapping) else None),
            professionista=self._professionista_refs(user),
        )

    # Alias retrocompatibile
    genera_pdf_medico_legale = genera_pdf_relazione_clinica

    def genera_nota_collega_testo(
        self, user: Mapping[str, Any], colloquio_id: int
    ) -> str:
        """Testo breve da incollare (chat/mail) per un collega."""
        seduta = self.get_seduta(user, colloquio_id)
        if not seduta.get("analisi_soap"):
            raise SmartError("Nessuna nota Smart da esportare.", status_code=404)
        from application.smart.quadro_operativo import build_quadro_operativo
        from application.smart.soap_pdf import build_handoff_report

        quadro = build_quadro_operativo(
            seduta.get("analisi_soap"),
            profilo=seduta.get("profilo") if isinstance(seduta.get("profilo"), dict) else None,
            data_colloquio=seduta.get("data_colloquio"),
            trascrizione=self._trascrizione_export_da_seduta(seduta),
        )
        label = None
        try:
            pz = self.get_paziente(user, seduta["paziente_id"])
            label = pz.get("label")
        except Exception:
            pass
        handoff = build_handoff_report(
            quadro if isinstance(quadro, dict) else {},
            seduta=seduta,
            paziente_label=label,
            operatore=(user.get("username") if isinstance(user, Mapping) else None),
            professionista=self._professionista_refs(user),
        )
        return str(handoff.get("plain_text") or "").strip() + "\n"

    def genera_nota_relazione_clinica_testo(
        self, user: Mapping[str, Any], colloquio_id: int
    ) -> str:
        """Testo relazione clinica formale (assicurazioni, commissioni, usi ufficiali)."""
        seduta = self.get_seduta(user, colloquio_id)
        if not seduta.get("analisi_soap"):
            raise SmartError("Nessuna scheda Smart da esportare.", status_code=404)
        from application.smart.quadro_operativo import build_quadro_operativo
        from application.smart.soap_pdf import build_relazione_clinica_report

        quadro = build_quadro_operativo(
            seduta.get("analisi_soap"),
            profilo=seduta.get("profilo") if isinstance(seduta.get("profilo"), dict) else None,
            data_colloquio=seduta.get("data_colloquio"),
            trascrizione=self._trascrizione_export_da_seduta(seduta),
        )
        label = None
        try:
            pz = self.get_paziente(user, seduta["paziente_id"])
            label = pz.get("label")
        except Exception:
            pass
        report = build_relazione_clinica_report(
            quadro if isinstance(quadro, dict) else {},
            seduta=seduta,
            paziente_label=label,
            operatore=(user.get("username") if isinstance(user, Mapping) else None),
            professionista=self._professionista_refs(user),
        )
        return str(report.get("plain_text") or "").strip() + "\n"

    # Alias retrocompatibile
    genera_nota_medico_legale_testo = genera_nota_relazione_clinica_testo

    # --- agenda / appuntamenti ---------------------------------------------

    def _enrich_appuntamento(self, row: Mapping[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        pid = _norm_codice(row.get("codice_paziente"))
        out["codice_paziente"] = pid
        anag = self._anag_by_codice(pid) if pid else None
        nome = (anag or {}).get("nome")
        cognome = (anag or {}).get("cognome")
        parts = [p for p in (cognome, nome) if p]
        out["paziente_label"] = " ".join(parts) if parts else pid
        inizio = str(row.get("inizio") or "")
        out["data"] = inizio[:10] if len(inizio) >= 10 else ""
        out["ora"] = inizio[11:16] if len(inizio) >= 16 else ""
        return out

    def list_agenda_giorno(
        self,
        user: Mapping[str, Any],
        giorno: Optional[str] = None,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Vista giorno Agenda Smart: default = agenda personale dell'utente."""
        from services.appuntamenti_store import (
            AGENDA_SLOT_DURATA_UI,
            calcola_timeline_giorno,
            espandi_liberi_in_inizi,
            finestre_libere_label,
            flag_overlapping_appointments,
            get_preferenze_operatore,
            is_giorno_lavorativo,
            list_trattamenti,
            pause_per_giorno,
        )

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        day = (giorno or "").strip()[:10]
        if not day:
            day = date.today().isoformat()
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError as e:
            raise SmartError("Data non valida (usa YYYY-MM-DD).", status_code=400) from e
        # Smart: sempre la propria agenda (operatore_id = utente)
        oid = int(operatore_id) if operatore_id is not None else int(uid)
        bridge = self._get_bridge()
        raw = bridge.list_appuntamenti_giorno(
            day, includi_annullati=includi_annullati, operatore_id=oid
        )
        accessible = self._accessible_ids(user)
        role = (user.get("ruolo") or "").strip().lower()
        items: List[Dict[str, Any]] = []
        for row in raw:
            pid = _norm_codice(row.get("codice_paziente"))
            if not pid:
                continue
            if pid in accessible or role in ("admin", "supervisore"):
                items.append(self._enrich_appuntamento(row))
        items, n_conflict = flag_overlapping_appointments(items)
        fascia = get_preferenze_operatore(Config.DB_PATH, oid)
        lavorativo = is_giorno_lavorativo(fascia, day)
        pause_day = pause_per_giorno(Config.DB_PATH, oid, day) if lavorativo else []
        if lavorativo:
            timeline = calcola_timeline_giorno(
                items,
                day,
                giorno_inizio=fascia["inizio"],
                giorno_fine=fascia["fine"],
                pause=pause_day,
            )
        else:
            # giorno chiuso: solo eventuali busy già presenti, senza slot liberi
            timeline = []
            for it in items:
                timeline.append(
                    {
                        "kind": "busy",
                        "ora": it.get("ora"),
                        "ora_fine": None,
                        "durata_minuti": it.get("durata_minuti") or 60,
                        "appt": it,
                        "sovrapposto": bool(it.get("sovrapposto")),
                    }
                )
        for block in timeline:
            if block.get("kind") == "busy" and isinstance(block.get("appt"), dict):
                aid = block["appt"].get("id")
                for it in items:
                    if it.get("id") == aid:
                        block["appt"] = it
                        block["sovrapposto"] = bool(it.get("sovrapposto"))
                        break
        free = [b for b in timeline if b.get("kind") == "free"]
        dur_ui = AGENDA_SLOT_DURATA_UI
        try:
            tratt = list_trattamenti(
                Config.DB_PATH, solo_attivi=True, operatore_id=oid
            )
            if tratt:
                dur_ui = int(tratt[0].get("durata_minuti") or dur_ui)
        except Exception:
            pass
        return {
            "giorno": day,
            "items": items,
            "timeline": timeline,
            "slot_inizi": espandi_liberi_in_inizi(free, durata_minuti=dur_ui),
            "finestre_libere": finestre_libere_label(free),
            "slot_durata_ui": dur_ui,
            "conflitti": n_conflict,
            "fascia": fascia,
            "lavorativo": lavorativo,
            "operatore_id": oid,
        }

    def _filter_enrich_appuntamenti(
        self, user: Mapping[str, Any], raw: List[Mapping[str, Any]]
    ) -> List[Dict[str, Any]]:
        accessible = self._accessible_ids(user)
        role = (user.get("ruolo") or "").strip().lower()
        items: List[Dict[str, Any]] = []
        for row in raw:
            pid = _norm_codice(row.get("codice_paziente"))
            if not pid:
                continue
            if pid in accessible or role in ("admin", "supervisore"):
                items.append(self._enrich_appuntamento(row))
        return items

    def list_agenda_settimana(
        self,
        user: Mapping[str, Any],
        giorno: Optional[str] = None,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Vista settimana lun–dom: una query range, celle griglia (stile mese)."""
        from services.appuntamenti_store import (
            COLORE_NEUTRO,
            flag_overlapping_appointments,
            get_preferenze_operatore,
            group_appuntamenti_by_day,
            is_giorno_lavorativo,
            parse_iso_day,
            shift_settimana,
            settimana_lun_dom,
        )

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        ref = parse_iso_day(giorno)
        start, end = settimana_lun_dom(ref)
        oid = int(operatore_id) if operatore_id is not None else int(uid)
        prefs = get_preferenze_operatore(Config.DB_PATH, oid)
        bridge = self._get_bridge()
        raw = bridge.list_appuntamenti_range(
            start.isoformat(),
            end.isoformat(),
            includi_annullati=includi_annullati,
            operatore_id=oid,
        )
        items = self._filter_enrich_appuntamenti(user, raw)
        items, n_conflict = flag_overlapping_appointments(items)
        by_day = group_appuntamenti_by_day(items)
        wd_it = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
        days: List[Dict[str, Any]] = []
        d = start
        while d <= end:
            key = d.isoformat()
            day_items = by_day.get(key) or []
            colors: List[str] = []
            seen_c = set()
            for it in day_items:
                c = (it.get("trattamento_colore") or COLORE_NEUTRO).strip()
                if c and c not in seen_c:
                    seen_c.add(c)
                    colors.append(c)
                if len(colors) >= 3:
                    break
            days.append(
                {
                    "data": key,
                    "label": f"{wd_it[d.weekday()]} {d.day:02d}/{d.month:02d}",
                    "wd": wd_it[d.weekday()],
                    "giorno_num": d.day,
                    "weekday": d.weekday(),
                    "is_today": key == date.today().isoformat(),
                    "is_selected": key == ref.isoformat(),
                    "is_lavorativo": is_giorno_lavorativo(prefs, d),
                    "count": len(day_items),
                    "colori": colors,
                    # non usare chiave "items": in Jinja day.items → dict.items
                    "appuntamenti": day_items,
                }
            )
            d += timedelta(days=1)
        return {
            "vista": "settimana",
            "giorno": ref.isoformat(),
            "inizio": start.isoformat(),
            "fine": end.isoformat(),
            "days": days,
            "items": items,
            "conflitti": n_conflict,
            "fascia": prefs,
            "operatore_id": oid,
            "prev_ref": shift_settimana(ref, -1).isoformat(),
            "next_ref": shift_settimana(ref, 1).isoformat(),
            "oggi": date.today().isoformat(),
        }

    def list_agenda_mese(
        self,
        user: Mapping[str, Any],
        giorno: Optional[str] = None,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Vista mese: una query range + griglia con conteggi/colori."""
        from services.appuntamenti_store import (
            get_preferenze_operatore,
            is_giorno_lavorativo,
            mese_griglia_celle,
            mese_range,
            parse_iso_day,
            riepilogo_giorni_range,
            shift_mese,
        )

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        ref = parse_iso_day(giorno)
        start, end = mese_range(ref)
        oid = int(operatore_id) if operatore_id is not None else int(uid)
        prefs = get_preferenze_operatore(Config.DB_PATH, oid)
        bridge = self._get_bridge()
        raw = bridge.list_appuntamenti_range(
            start.isoformat(),
            end.isoformat(),
            includi_annullati=includi_annullati,
            operatore_id=oid,
        )
        items = self._filter_enrich_appuntamenti(user, raw)
        riepilogo = riepilogo_giorni_range(
            items, data_da=start.isoformat(), data_a=end.isoformat()
        )
        by_key = {r["data"]: r for r in riepilogo}
        cells: List[Dict[str, Any]] = []
        for cell_day in mese_griglia_celle(ref):
            if cell_day is None:
                cells.append({"is_pad": True})
                continue
            key = cell_day.isoformat()
            info = by_key.get(key) or {"count": 0, "colori": [], "appuntamenti": []}
            cells.append(
                {
                    # evitare chiavi che collidono con metodi dict in Jinja (.items/.keys/…)
                    "is_pad": False,
                    "data": key,
                    "giorno_num": cell_day.day,
                    "count": int(info.get("count") or 0),
                    "colori": list(info.get("colori") or [])[:3],
                    "is_today": key == date.today().isoformat(),
                    "is_selected": key == ref.isoformat(),
                    "is_lavorativo": is_giorno_lavorativo(prefs, cell_day),
                }
            )
        mesi = (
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
        return {
            "vista": "mese",
            "giorno": ref.isoformat(),
            "inizio": start.isoformat(),
            "fine": end.isoformat(),
            "label": f"{mesi[start.month]} {start.year}",
            "cells": cells,
            "riepilogo": riepilogo,
            "items": items,
            "fascia": prefs,
            "operatore_id": oid,
            "prev_ref": shift_mese(ref, -1).isoformat(),
            "next_ref": shift_mese(ref, 1).isoformat(),
            "oggi": date.today().isoformat(),
        }

    def cerca_slot_voce(
        self, user: Mapping[str, Any], testo: str
    ) -> Dict[str, Any]:
        """Parse testo/voce → propone slot libero (senza salvare)."""
        from urllib.parse import quote

        from services.agenda_slot_voice import propone_slot_da_testo

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        q = (testo or "").strip()
        if len(q) < 2:
            raise SmartError(
                "Scrivi o detta (es. «mercoledì tra 1 mese primo pomeriggio»).",
                status_code=400,
            )
        trattamenti = self.list_agenda_trattamenti(user, solo_attivi=True)
        out = propone_slot_da_testo(
            Config.DB_PATH,
            q,
            operatore_id=int(uid),
            trattamenti=trattamenti,
        )
        if not out.get("ok"):
            err = (out.get("error") or "").strip()
            if err:
                raise SmartError(err, status_code=400)
            giorno_p = (out.get("parsed") or {}).get("giorno") or "?"
            raise SmartError(
                f"Nessuno spazio libero il {giorno_p} nella tua fascia. "
                "Prova «12 ottobre intorno alle 12 di 45 minuti» o un altro giorno.",
                status_code=400,
            )
        parsed = out["parsed"]
        slot = out["slot"]
        dur = int(slot.get("durata_minuti") or parsed["durata_minuti"] or 60)
        # Double-check: non proporre mai uno slot già occupato per questo operatore
        checked = self.verifica_slot_sticky(
            user,
            data=parsed["giorno"],
            ora=slot["ora"],
            durata_minuti=dur,
        )
        ora_ok = checked.get("ora") or slot["ora"]
        parts = [
            f"data={quote(parsed['giorno'])}",
            f"ora={quote(ora_ok)}",
            f"durata={quote(str(dur))}",
        ]
        if parsed.get("trattamento_id"):
            parts.append(f"trattamento_id={quote(str(parsed['trattamento_id']))}")
        if parsed.get("trattamento_nome"):
            parts.append(
                f"trattamento_nome={quote(str(parsed['trattamento_nome'])[:80])}"
            )
        ok_msg = (out.get("ok_message") or "").strip()
        if not ok_msg:
            from services.agenda_slot_voice import _fmt_giorno_it

            ok_msg = (
                f"{_fmt_giorno_it(parsed['giorno'])} · {ora_ok} · {dur} min"
            )
        return {
            "giorno": parsed["giorno"],
            "ora": ora_ok,
            "durata_minuti": dur,
            "trattamento_id": parsed.get("trattamento_id"),
            "trattamento_nome": parsed.get("trattamento_nome"),
            "preferred_ora": parsed.get("preferred_ora"),
            "raw": parsed.get("raw"),
            "ok_message": ok_msg,
            "nuovo_url": "/smart/agenda/nuovo?" + "&".join(parts),
        }

    def verifica_slot_sticky(
        self,
        user: Mapping[str, Any],
        *,
        data: str,
        ora: str,
        durata_minuti: int = 60,
    ) -> Dict[str, Any]:
        """
        Se lo slot sticky è libero per l'operatore → lo conferma.
        Se occupato → ricalcola prossimo libero e segnala.
        """
        from services.appuntamenti_store import (
            _fine_from_inizio,
            _parse_inizio,
            find_overlap,
            get_fascia_operatore,
            trova_prossimo_slot_libero,
        )

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        oid = int(uid)
        day = (data or "").strip()[:10]
        hhmm = (ora or "").strip()[:5] or "09:00"
        dur = max(5, min(int(durata_minuti or 60), 480))
        try:
            inizio = _parse_inizio(day, hhmm)
            fine = _fine_from_inizio(inizio, dur)
        except Exception:
            return {
                "occupato": True,
                "ora": None,
                "durata": dur,
                "messaggio": "Slot non valido: scegli data e ora di nuovo.",
            }
        conflict = find_overlap(
            Config.DB_PATH, inizio, fine, operatore_id=oid
        )
        if not conflict:
            return {
                "occupato": False,
                "ora": hhmm,
                "durata": dur,
                "messaggio": None,
            }
        fascia = get_fascia_operatore(Config.DB_PATH, oid)
        sug = trova_prossimo_slot_libero(
            Config.DB_PATH,
            day,
            preferred_ora=hhmm,
            durata_minuti=dur,
            operatore_id=oid,
            giorno_inizio=fascia["inizio"],
            giorno_fine=fascia["fine"],
        )
        if not sug or not sug.get("ora"):
            return {
                "occupato": True,
                "ora": None,
                "durata": dur,
                "messaggio": (
                    f"Lo slot {hhmm} non è più libero e non ci sono alternative "
                    f"il {day} nella tua fascia."
                ),
            }
        return {
            "occupato": True,
            "ora": sug["ora"],
            "durata": int(sug.get("durata_minuti") or dur),
            "messaggio": (
                f"Lo slot {hhmm} non è più libero. Nuovo slot proposto: {sug['ora']}."
            ),
        }

    def list_appuntamenti_paziente(
        self,
        user: Mapping[str, Any],
        paziente_id: str,
        *,
        solo_futuri: bool = True,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        from services.appuntamenti_store import flag_overlapping_appointments

        pid = self.assert_can_access_paziente(user, paziente_id)
        bridge = self._get_bridge()
        rows = bridge.list_appuntamenti_paziente(
            pid, solo_futuri=solo_futuri, limit=limit
        )
        enriched = [self._enrich_appuntamento(r) for r in rows]
        # Confronta con tutti gli appuntamenti dei giorni coinvolti (studio)
        days = sorted(
            {
                str(r.get("inizio") or "")[:10]
                for r in enriched
                if len(str(r.get("inizio") or "")) >= 10
            }
        )
        against: List[Dict[str, Any]] = []
        seen_ids = set()
        for d in days:
            for row in bridge.list_appuntamenti_giorno(d, includi_annullati=False):
                rid = row.get("id")
                if rid is None or rid in seen_ids:
                    continue
                seen_ids.add(rid)
                against.append(row)
        flagged, _ = flag_overlapping_appointments(enriched, against=against)
        return flagged

    def list_agenda_trattamenti(
        self, user: Mapping[str, Any], *, solo_attivi: bool = True
    ) -> List[Dict[str, Any]]:
        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        return self._get_bridge().list_agenda_trattamenti(
            solo_attivi=solo_attivi, operatore_id=int(uid)
        )

    def crea_agenda_trattamento(
        self,
        user: Mapping[str, Any],
        *,
        nome: str,
        durata_minuti: int = 60,
        colore: Optional[str] = None,
    ) -> Dict[str, Any]:
        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        row = self._get_bridge().crea_agenda_trattamento(
            nome=nome,
            durata_minuti=durata_minuti,
            colore=colore,
            operatore_id=int(uid),
        )
        if not row:
            raise SmartError("Impossibile salvare il trattamento.", status_code=400)
        return row

    def aggiorna_agenda_trattamento(
        self,
        user: Mapping[str, Any],
        trattamento_id: int,
        *,
        nome: Optional[str] = None,
        durata_minuti: Optional[int] = None,
        colore: Optional[str] = None,
        attivo: Optional[bool] = None,
    ) -> Dict[str, Any]:
        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        row = self._get_bridge().aggiorna_agenda_trattamento(
            int(trattamento_id),
            nome=nome,
            durata_minuti=durata_minuti,
            colore=colore,
            attivo=attivo,
            operatore_id=int(uid),
        )
        if not row:
            raise SmartError("Trattamento non trovato.", status_code=404)
        return row

    def set_fascia_agenda(
        self,
        user: Mapping[str, Any],
        *,
        giorno_inizio: str,
        giorno_fine: str,
        giorni: Optional[Any] = None,
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import set_preferenze_operatore

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        try:
            return set_preferenze_operatore(
                Config.DB_PATH,
                int(uid),
                giorno_inizio=giorno_inizio,
                giorno_fine=giorno_fine,
                giorni=giorni,
            )
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e

    def list_agenda_pause(self, user: Mapping[str, Any]) -> List[Dict[str, Any]]:
        from services.appuntamenti_store import list_pause_operatore

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        return list_pause_operatore(Config.DB_PATH, int(uid), solo_attive=False)

    def crea_agenda_pausa(
        self,
        user: Mapping[str, Any],
        *,
        ora_inizio: str,
        ora_fine: str,
        etichetta: Optional[str] = None,
        giorni: Optional[Any] = None,
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import crea_pausa_operatore

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        try:
            return crea_pausa_operatore(
                Config.DB_PATH,
                int(uid),
                ora_inizio=ora_inizio,
                ora_fine=ora_fine,
                etichetta=etichetta,
                giorni=giorni,
            )
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e

    def aggiorna_agenda_pausa(
        self,
        user: Mapping[str, Any],
        pausa_id: int,
        *,
        ora_inizio: Optional[str] = None,
        ora_fine: Optional[str] = None,
        etichetta: Optional[str] = None,
        giorni: Optional[Any] = None,
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import aggiorna_pausa_operatore

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        try:
            return aggiorna_pausa_operatore(
                Config.DB_PATH,
                int(pausa_id),
                operatore_id=int(uid),
                ora_inizio=ora_inizio,
                ora_fine=ora_fine,
                etichetta=etichetta,
                giorni=giorni,
            )
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e

    def elimina_agenda_pausa(self, user: Mapping[str, Any], pausa_id: int) -> None:
        from services.appuntamenti_store import elimina_pausa_operatore

        uid = user.get("user_id")
        if uid is None:
            raise SmartError("Utente non autenticato.", status_code=401)
        try:
            ok = elimina_pausa_operatore(
                Config.DB_PATH, int(pausa_id), operatore_id=int(uid)
            )
        except ValueError as e:
            raise SmartError(str(e), status_code=400) from e
        if not ok:
            raise SmartError("Pausa non trovata.", status_code=404)

    def crea_appuntamento(
        self,
        user: Mapping[str, Any],
        *,
        paziente_id: str,
        data: str,
        ora: str,
        durata_minuti: int = 60,
        note: Optional[str] = None,
        sede: Optional[str] = None,
        stato: str = "confermato",
        trattamento_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import OverlapError

        pid = self.assert_can_access_paziente(user, paziente_id)
        # Assicura stub clinica se esiste solo in anagrafica
        try:
            self.ensure_clinica_stub(user, pid)
        except SmartError:
            pass
        uid = user.get("user_id")
        try:
            row = self._get_bridge().crea_appuntamento(
                codice_paziente=pid,
                data=data,
                ora=ora,
                durata_minuti=durata_minuti,
                stato=stato,
                note=note,
                sede=sede,
                trattamento_id=trattamento_id,
                operatore_id=int(uid) if uid is not None else None,
                creato_da=int(uid) if uid is not None else None,
                abilita_portale=True,
            )
        except OverlapError as e:
            raise SmartError(
                str(e),
                status_code=409,
                suggerimento_ora=getattr(e, "suggerimento_ora", None),
            ) from e
        if not row:
            raise SmartError("Impossibile creare l'appuntamento.", status_code=400)
        return self._enrich_appuntamento(row)

    def get_appuntamento(
        self, user: Mapping[str, Any], appuntamento_id: int
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import get_appuntamento

        existing = get_appuntamento(Config.DB_PATH, int(appuntamento_id))
        if not existing:
            raise SmartError("Appuntamento non trovato.", status_code=404)
        self.assert_can_access_paziente(user, existing.get("codice_paziente") or "")
        return self._enrich_appuntamento(existing)

    def aggiorna_appuntamento(
        self,
        user: Mapping[str, Any],
        appuntamento_id: int,
        *,
        data: Optional[str] = None,
        ora: Optional[str] = None,
        durata_minuti: Optional[int] = None,
        note: Optional[str] = None,
        stato: Optional[str] = None,
        trattamento_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        from services.appuntamenti_store import OverlapError

        self.get_appuntamento(user, appuntamento_id)  # ACL + esistenza
        try:
            row = self._get_bridge().aggiorna_appuntamento(
                int(appuntamento_id),
                data=data,
                ora=ora,
                durata_minuti=durata_minuti,
                note=note,
                stato=stato,
                trattamento_id=trattamento_id,
            )
        except OverlapError as e:
            raise SmartError(
                str(e),
                status_code=409,
                suggerimento_ora=getattr(e, "suggerimento_ora", None),
            ) from e
        if not row:
            raise SmartError("Impossibile aggiornare l'appuntamento.", status_code=400)
        return self._enrich_appuntamento(row)

    def annulla_appuntamento(
        self, user: Mapping[str, Any], appuntamento_id: int
    ) -> Dict[str, Any]:
        return self.aggiorna_appuntamento(user, appuntamento_id, stato="annullato")
