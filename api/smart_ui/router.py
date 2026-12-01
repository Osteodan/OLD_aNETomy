"""Route HTML Smart — 4 schermi + Seduta."""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

logger = logging.getLogger(__name__)

from urllib.parse import quote, unquote, urlparse

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from api.deps import _auth_manager
from api.smart_ui.auth import (
    COOKIE_NAME,
    SmartUser,
    extract_token,
    get_smart_user_optional,
    login_redirect_response,
    logout_response,
    require_smart_user,
)
from application.entitlements import EntitlementsService
from application.smart import SmartClinicService, SmartError
from application.smart.quadro_operativo import build_quadro_operativo
from application.smart.soap_report_edit import (
    edit_form_from_soap,
    extract_smart_quick_metrics,
)
from application.smart.smart_report_fields import (
    RF_EDIT_SLOTS,
    RF_GRAV_OPTS,
    RF_STATO_OPTS,
    SMART_FIELD_KEYS,
    red_flags_edit_slots,
)
from application.smart.trascrizione_upload import resolve_testo_colloquio

# Campi compatti Step 4 (riassunto clinico) — non sono in SMART_FIELD_KEYS
SC_FIELD_KEYS = (
    "sc_quadro_clinico",
    "sc_interpretazione",
    "sc_piano",
)

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))
templates.env.auto_reload = True


def clarify_rf_azione(act: Any) -> str:
    """Jinja filter: riscrive stenografia RF legacy in frase italiana chiara."""
    raw = str(act or "").strip()
    if not raw:
        return raw
    # togli eventuale prefisso già presente
    low0 = raw.lower()
    if low0.startswith("azione:"):
        raw = raw.split(":", 1)[-1].strip()
    norm = raw.replace("→", "->").replace("—", "-").replace("–", "-")
    low = " ".join(norm.lower().split())
    legacy = {
        "annota · sequele in o · no manovre aggressive": (
            "Segna in Obiettivo eventuali sequele residue; evita manovre aggressive "
            "su distretti già traumatizzati."
        ),
        "se pattern non-msk -> approfondisci/invia, non solo locale": (
            "Se il dolore non sembra muscoloscheletrico, approfondisci o invia: "
            "non limitarti al trattamento locale."
        ),
        "se pattern non-msk approfondisci/invia, non solo locale": (
            "Se il dolore non sembra muscoloscheletrico, approfondisci o invia: "
            "non limitarti al trattamento locale."
        ),
        "screening frattura/neuro · se dubbio invio prima di trattare": (
            "Prima di trattare: escludi frattura o deficit neurologico; "
            "se resta dubbio, invia a valutazione medica."
        ),
        "ispeziona cute sul focus · stop se caldo/tumefatto/febbre": (
            "Ispeziona la cute sul focus doloroso; sospendi se calore, tumefazione o febbre."
        ),
        "ispeziona cute sul focus · stop se caldo/febbre": (
            "Ispeziona la cute sul focus doloroso; sospendi se calore, tumefazione o febbre."
        ),
        "1 domanda: remoto vs motivo attuale · poi annota o screening": (
            "Chiedi se l’evento è remoto o legato al motivo attuale; "
            "poi annota le sequele oppure fai screening di sicurezza."
        ),
    }
    if low in legacy:
        return legacy[low]
    for k, v in legacy.items():
        if k in low:
            return v
    # heuristic: stenografia tipica
    if "non-msk" in low or "sequele in o" in low or (
        low.count(" · ") >= 2 and len(low) < 80
    ):
        if "traumatic" in low or "sequele" in low or "manovre" in low:
            return legacy["annota · sequele in o · no manovre aggressive"]
        if "visceral" in low or "non-msk" in low or "locale" in low:
            return legacy["se pattern non-msk -> approfondisci/invia, non solo locale"]
    return raw


templates.env.filters["clarify_rf_azione"] = clarify_rf_azione

router = APIRouter(prefix="/smart", tags=["smart-ui"])


def _svc() -> SmartClinicService:
    return SmartClinicService()


def _flash_err(message: str) -> Dict[str, str]:
    return {"error": message}


_SOAP_FIELD_LABELS = {
    "descrizione_sintomi": "Sintomi",
    "sintomi_riferiti": "Sintomi riferiti",
    "motivo_consulto": "Motivo consulto",
    "storia_clinica": "Storia clinica",
    "fattori_aggravanti": "Fattori aggravanti",
    "fattori_allevianti": "Fattori allevianti",
    "red_flags": "Red flags",
    "osservazioni_esame": "Osservazioni esame",
    "segni_clinici": "Segni clinici",
    "disfunzioni_somatiche": "Disfunzioni somatiche",
    "trigger_points": "Trigger point",
    "range_of_motion": "ROM",
    "problemi": "Problemi",
    "diagnosi": "Diagnosi",
    "ipotesi_diagnostiche": "Ipotesi diagnostiche",
    "trattamento": "Trattamento",
    "piano_trattamento": "Piano trattamento",
    "educazione": "Educazione",
    "follow_up": "Follow-up",
    "prescrizione": "Prescrizione",
    "obiettivi": "Obiettivi",
}


def _soap_label(key: str) -> str:
    k = str(key or "").strip()
    if k in _SOAP_FIELD_LABELS:
        return _SOAP_FIELD_LABELS[k]
    return k.replace("_", " ").strip().capitalize()


def _soap_format_value(value: Any, *, depth: int = 0) -> str:
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if isinstance(value, (list, tuple)):
        parts: List[str] = []
        for i, item in enumerate(value, 1):
            if item is None or item == "" or item == {}:
                continue
            if isinstance(item, dict):
                bits = []
                for ik, iv in item.items():
                    if str(ik).startswith("_") or iv in (None, "", [], {}):
                        continue
                    bits.append(f"{_soap_label(str(ik))}: {_soap_format_value(iv, depth=depth + 1)}")
                if bits:
                    parts.append(f"• {' · '.join(bits)}")
            else:
                t = str(item).strip()
                if t:
                    parts.append(f"• {t}" if depth == 0 else t)
        return "\n".join(parts)
    if isinstance(value, dict):
        bits = []
        for ik, iv in value.items():
            if str(ik).startswith("_") or iv in (None, "", [], {}):
                continue
            bits.append(f"{_soap_label(str(ik))}: {_soap_format_value(iv, depth=depth + 1)}")
        return " · ".join(bits)
    return str(value).strip()


def _soap_sections(soap: Any) -> List[Dict[str, Any]]:
    """Appiattisce SOAP in blocchi leggibili S/O/A/P (salta metadati interni)."""
    if not isinstance(soap, dict):
        return []
    order = [
        ("subjective", "S — Subjective"),
        ("objective", "O — Objective"),
        ("assessment", "A — Assessment"),
        ("plan", "P — Plan"),
    ]
    aliases = {
        "S": "subjective",
        "O": "objective",
        "A": "assessment",
        "P": "plan",
        "soggettivo": "subjective",
        "obiettivo": "objective",
        "valutazione": "assessment",
        "piano": "plan",
    }
    normalized = dict(soap)
    for k, v in list(soap.items()):
        key = aliases.get(str(k).strip().lower())
        if key and key not in normalized:
            normalized[key] = v

    preferred = {
        "subjective": (
            "motivo_consulto",
            "descrizione_sintomi",
            "sintomi_riferiti",
            "storia_clinica",
            "fattori_aggravanti",
            "fattori_allevianti",
            *(() if (isinstance(soap, dict) and soap.get("red_flags")) else ("red_flags",)),
        ),
        "objective": (
            "osservazioni_esame",
            "segni_clinici",
            "disfunzioni_somatiche",
            "trigger_points",
            "range_of_motion",
        ),
        "assessment": ("problemi", "diagnosi", "ipotesi_diagnostiche"),
        "plan": (
            "trattamento",
            "piano_trattamento",
            "prescrizione",
            "educazione",
            "obiettivi",
            "follow_up",
        ),
    }

    out: List[Dict[str, Any]] = []
    # Flag top-level (canone Clinica) prima delle sezioni S/O/A/P
    if isinstance(soap, dict):
        from application.smart.smart_report_fields import format_red_flags_for_soap

        txt = format_red_flags_for_soap(soap, include_rifiutati=False)
        if txt:
            out.append(
                {
                    "title": "Red flags",
                    "fields": [
                        {
                            "label": "Dettaglio (fonte nel colloquio · Step 1/2)",
                            "text": txt,
                        }
                    ],
                    "lines": [],
                }
            )
        yf = soap.get("yellow_flags_anamnestici")
        if isinstance(yf, dict) and (yf.get("attivo") or yf.get("motivi")):
            txt = _soap_format_value(yf)
            if txt:
                out.append(
                    {
                        "title": "Yellow flags anamnestici",
                        "fields": [{"label": "Complessità", "text": txt}],
                        "lines": [],
                    }
                )

    for key, title in order:
        block = normalized.get(key)
        if block is None:
            continue
        fields: List[Dict[str, str]] = []
        if isinstance(block, dict):
            keys_seen = set()
            ordered_keys = list(preferred.get(key, ())) + [
                k for k in block.keys() if k not in preferred.get(key, ())
            ]
            for bk in ordered_keys:
                if bk in keys_seen or bk not in block:
                    continue
                keys_seen.add(bk)
                if str(bk).startswith("_"):
                    continue
                bv = block.get(bk)
                text = _soap_format_value(bv)
                if text:
                    fields.append({"label": _soap_label(str(bk)), "text": text})
        else:
            text = str(block).strip()
            if text:
                fields.append({"label": title, "text": text})
        if fields:
            # retrocompat template: lines = "Label: text"
            lines = [f"{f['label']}: {f['text']}" for f in fields]
            out.append({"key": key, "title": title, "fields": fields, "lines": lines})
    return out


def _clarify_scheda_rf_in_quadro(quadro: Any) -> Any:
    if not isinstance(quadro, dict):
        return quadro
    scheda = quadro.get("scheda")
    if not isinstance(scheda, dict):
        return quadro
    scheda = dict(scheda)
    items = scheda.get("red_flags_items")
    if isinstance(items, list):
        fixed = []
        for it in items:
            if not isinstance(it, dict):
                continue
            row = dict(it)
            row["azione"] = clarify_rf_azione(row.get("azione"))
            fixed.append(row)
        scheda["red_flags_items"] = fixed
    flags = scheda.get("red_flags")
    if isinstance(flags, list):
        new_flags = []
        for ln in flags:
            s = str(ln or "")
            if "—" in s:
                left, right = s.split("—", 1)
                right = clarify_rf_azione(right)
                s = f"{left.rstrip()} — Azione: {right}"
            new_flags.append(s)
        scheda["red_flags"] = new_flags
    out = dict(quadro)
    out["scheda"] = scheda
    return out


def _user_profile_summary(user: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """Ruolo / piano / accesso — stessi campi del profilo Clinica."""
    if not isinstance(user, dict):
        return None
    from core.product_entitlements import commercial_label

    ruolo_raw = (user.get("ruolo") or "operatore").strip().lower()
    app_access = (user.get("app_access") or "clinica").strip().lower()
    if ruolo_raw == "segreteria" or (ruolo_raw == "operatore" and app_access == "anagrafica"):
        ruolo_label = "Segreteria"
    elif ruolo_raw == "supervisore":
        tipo = (user.get("tipo_supervisore") or "").strip()
        ruolo_label = f"Supervisore ({tipo})" if tipo else "Supervisore"
    elif ruolo_raw == "admin":
        ruolo_label = "Admin"
    elif ruolo_raw == "operatore":
        ruolo_label = "Operatore"
    else:
        ruolo_label = ruolo_raw.capitalize() if ruolo_raw else "—"

    uid = user.get("user_id")
    try:
        tier = EntitlementsService().effective_tier(user_id=uid, user_dict=user)
        piano = commercial_label(tier)
    except Exception:
        piano = commercial_label(user.get("piano_abbonamento") or user.get("product_tier"))

    accesso = {
        "clinica": "Solo Clinica",
        "anagrafica": "Solo Anagrafica",
        "entrambe": "Clinica + Anagrafica",
    }.get(app_access, app_access or "Solo Clinica")

    return {
        "username": str(user.get("username") or "").strip() or "—",
        "ruolo": ruolo_label,
        "piano": piano,
        "accesso": accesso,
        "app_label": "Accesso",
    }


templates.env.globals["smart_user_profile"] = _user_profile_summary


def _render(
    request: Request,
    name: str,
    *,
    user: Optional[Dict[str, Any]] = None,
    status_code: int = 200,
    **ctx: Any,
) -> HTMLResponse:
    from api.smart_ui.static_assets import partner_logo_path, partner_logo_side_path

    has_sides = bool(partner_logo_side_path("left") and partner_logo_side_path("right"))
    base = {
        "request": request,
        "user": user,
        "nav": name.split(".")[0],
        "error": None,
        "ok": None,
        "searched": False,
        "q": "",
        "items": [],
        # Mostra i partner solo se esistono i due PNG separati (mai la strip attaccata).
        "has_partner_logo": has_sides,
        "has_partner_logo_sides": has_sides,
        "user_profile": _user_profile_summary(user),
        "view": None,
        "can_clinica": True,
        "can_clinica_avanzate": False,
        "can_anagrafica": True,
        "can_anag_avanzate": False,
    }
    base.update(ctx)
    if "user_profile" not in ctx:
        base["user_profile"] = _user_profile_summary(base.get("user"))
    try:
        if "quadro" in base:
            base["quadro"] = _clarify_scheda_rf_in_quadro(base.get("quadro"))
        tl = base.get("timeline")
        if isinstance(tl, dict) and isinstance(tl.get("events"), list):
            events = []
            for ev in tl["events"]:
                if not isinstance(ev, dict):
                    events.append(ev)
                    continue
                row = dict(ev)
                if "quadro" in row:
                    row["quadro"] = _clarify_scheda_rf_in_quadro(row.get("quadro"))
                events.append(row)
            tl = dict(tl)
            tl["events"] = events
            base["timeline"] = tl
        if "selected" in base and isinstance(base.get("selected"), dict):
            sel = dict(base["selected"])
            if "quadro" in sel:
                sel["quadro"] = _clarify_scheda_rf_in_quadro(sel.get("quadro"))
            base["selected"] = sel
    except Exception:
        pass
    # Starlette recente: primo arg = Request (name-first è deprecato / su alcune versioni rompe)
    return templates.TemplateResponse(request, name, base, status_code=status_code)


# --- login / logout ---------------------------------------------------------


@router.get("/preferenze", response_class=HTMLResponse)
async def smart_preferenze(request: Request, user: SmartUser):
    from api.smart_ui.prefs import entry_pref_context
    from core.gcp_stt import resolve_stt_ui_mode

    ctx = entry_pref_context(request)
    auth = _auth_manager()
    uid = user.get("user_id") if isinstance(user, dict) else None
    opt_in = bool(auth.get_dettatura_cloud_opt_in(uid)) if uid else False
    mode = resolve_stt_ui_mode(opt_in=opt_in)
    usage = auth.get_dettatura_cloud_usage(uid) if uid else {}
    return _render(
        request,
        "preferenze.html",
        user=user,
        nav="preferenze",
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
        stt_mode=mode["stt_mode"],
        dettatura_cloud_opt_in=mode["dettatura_cloud_opt_in"],
        dettatura_cloud_service_ok=mode["dettatura_cloud_service_ok"],
        dettatura_cloud_service_reason=mode["dettatura_cloud_service_reason"],
        dettatura_adesione_pending_service=mode[
            "dettatura_adesione_pending_service"
        ],
        dettatura_cloud_usage=usage,
        **ctx,
    )


@router.post("/preferenze", response_class=HTMLResponse)
async def smart_preferenze_save(
    request: Request,
    user: SmartUser,
    entry_pref: str = Form("ask"),
    dettatura_cloud_opt_in: Optional[str] = Form(None),
):
    from api.smart_ui.prefs import ENTRY_LABELS, normalize_entry_pref, set_entry_pref_cookie

    pref = normalize_entry_pref(entry_pref)
    auth = _auth_manager()
    uid = user.get("user_id") if isinstance(user, dict) else None
    want_opt = (dettatura_cloud_opt_in or "").strip() in ("1", "on", "true", "yes")
    opt_ok = True
    if uid:
        opt_ok = bool(auth.set_dettatura_cloud_opt_in(uid, want_opt))
    if uid and not opt_ok:
        resp = RedirectResponse(
            f"/smart/preferenze?error={quote('Salvataggio dettatura cloud non riuscito. Riprova o contatta APS.')}",
            status_code=303,
        )
        set_entry_pref_cookie(resp, pref)
        return resp
    bits = [ENTRY_LABELS.get(pref, pref)]
    bits.append(
        "adesione dettatura cloud ON"
        if want_opt
        else "adesione dettatura cloud OFF (solo digita/incolla)"
    )
    resp = RedirectResponse(
        f"/smart/preferenze?ok={quote('Salvato: ' + ' · '.join(bits))}",
        status_code=303,
    )
    set_entry_pref_cookie(resp, pref)
    return resp


@router.get("/login", response_class=HTMLResponse)
async def smart_login_page(request: Request):
    user = await get_smart_user_optional(request)
    if user:
        return RedirectResponse("/smart/", status_code=303)
    return _render(request, "login.html", user=None)


@router.post("/login")
async def smart_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    user_data = _auth_manager().login_user(
        username.strip(), password, app_type="clinica"
    )
    if not user_data or not user_data.get("session_token"):
        return _render(
            request,
            "login.html",
            user=None,
            status_code=401,
            **_flash_err("Credenziali non valide o accesso Clinica negato."),
        )
    return login_redirect_response(user_data["session_token"], "/smart/")


@router.get("/logout")
async def smart_logout():
    return logout_response()


@router.get("/bootstrap")
async def smart_bootstrap(request: Request):
    """Accetta token in query (dal gate) e setta cookie."""
    token = extract_token(request)
    if not token:
        return RedirectResponse("/smart/login", status_code=303)
    user = _auth_manager().verify_session_for_http(token)
    if not user:
        return RedirectResponse("/smart/login", status_code=303)
    return login_redirect_response(token, "/smart/")


# --- home -------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
async def smart_home(request: Request, user: SmartUser):
    # Persist cookie se arrivati con query token
    token = request.query_params.get("anetomy_session_token")
    if token and token.strip():
        return login_redirect_response(token.strip(), "/smart/")

    ents = EntitlementsService()
    uid = user.get("user_id") if isinstance(user, dict) else None

    def _can(key: str) -> bool:
        return ents.can(key, user_id=uid, user_dict=user if isinstance(user, dict) else None)

    # Clinica e Anagrafica: sempre aperibili da Smart; le capability avanzate dipendono dal piano.
    can_clinica_avanzate = any(
        _can(k)
        for k in (
            "app.clinica.dashboard.blocco_strumentali",
            "app.clinica.dashboard.blocco_clinici_avanzati",
            "app.clinica.dashboard.hrv",
            "app.clinica.dashboard.stabilometria",
            "app.clinica.dashboard.ptf_rete",
            "app.clinica.dashboard.condivisione",
        )
    )
    can_anag_avanzate = any(
        _can(k)
        for k in (
            "app.anagrafica.fse",
            "app.anagrafica.billing",
            "app.anagrafica.ts",
            "app.anagrafica.admin",
            "app.anagrafica.portale_paziente",
        )
    )

    from api.smart_ui.prefs import entry_pref_context

    return _render(
        request,
        "home.html",
        user=user,
        can_clinica=True,
        can_clinica_avanzate=can_clinica_avanzate,
        can_anagrafica=True,
        can_anag_avanzate=can_anag_avanzate,
        error=request.query_params.get("error"),
        **entry_pref_context(request),
    )


# --- agenda -----------------------------------------------------------------


def _agenda_giorno_default() -> str:
    from core.date_utils import DateUtils

    return DateUtils.now_rome().strftime("%Y-%m-%d")


def _shift_day(giorno: str, delta: int) -> str:
    from datetime import timedelta

    try:
        d = datetime.strptime((giorno or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        d = datetime.strptime(_agenda_giorno_default(), "%Y-%m-%d").date()
    return (d + timedelta(days=int(delta))).isoformat()


def _form_str(val: Any, *, max_len: Optional[int] = None) -> str:
    """Normalizza valori form/query (anche default Form() se l'handler è chiamato fuori ASGI)."""
    if val is None:
        s = ""
    elif isinstance(val, (str, int, float)):
        s = str(val).strip()
    else:
        default = getattr(val, "default", None)
        if default is None or default is Ellipsis:
            s = ""
        elif isinstance(default, (str, int, float)):
            s = str(default).strip()
        else:
            s = ""
    if max_len is not None and s:
        return s[:max_len]
    return s


def _slot_sticky_from_params(params) -> Dict[str, Any]:
    """Estrae data/ora/durata/trattamento sticky da query o form."""
    get = params.get if hasattr(params, "get") else lambda k, d=None: d
    data = _form_str(get("data") or get("slot_data"), max_len=10)
    ora = _form_str(get("ora") or get("slot_ora"), max_len=5)
    dur_raw = _form_str(get("durata") or get("slot_durata") or get("durata_minuti"))
    tid_raw = _form_str(get("trattamento_id") or get("slot_trattamento_id"))
    tnome = _form_str(get("trattamento_nome") or get("slot_trattamento_nome"), max_len=80)
    try:
        durata = int(dur_raw or "0") or None
    except ValueError:
        durata = None
    tid = None
    if tid_raw.isdigit():
        tid = int(tid_raw)
    sticky = bool(data and ora)
    return {
        "data": data or None,
        "ora": ora or None,
        "durata": durata,
        "trattamento_id": tid,
        "trattamento_nome": tnome or None,
        "sticky": sticky,
    }


def _slot_sticky_qs(slot: Mapping[str, Any], *, include_data: bool = True) -> str:
    """Query string senza '?' iniziale per propagare lo slot."""
    parts: List[str] = []
    if include_data and slot.get("data"):
        parts.append(f"data={quote(str(slot['data'])[:10])}")
    if slot.get("ora"):
        parts.append(f"ora={quote(str(slot['ora'])[:5])}")
    if slot.get("durata"):
        parts.append(f"durata={quote(str(int(slot['durata'])))}")
    if slot.get("trattamento_id"):
        parts.append(f"trattamento_id={quote(str(int(slot['trattamento_id'])))}")
    if slot.get("trattamento_nome"):
        parts.append(f"trattamento_nome={quote(str(slot['trattamento_nome'])[:80])}")
    return "&".join(parts)


_AGENDA_FLOW_PATHS = frozenset(
    {
        "/smart/agenda/nuovo",
        "/smart/agenda/nuovo-paziente",
        "/smart/agenda/cerca-paziente",
        "/smart/agenda/cerca-slot",
    }
)


def _safe_smart_return_path(raw: Optional[str]) -> Optional[str]:
    """Solo path relativi /smart/... (anti open-redirect). Accetta anche URL assoluti same-path."""
    if not raw:
        return None
    s = unquote(str(raw).strip())
    if not s or "\n" in s or "\r" in s or "\\" in s:
        return None
    if "://" in s or s.startswith("//"):
        try:
            u = urlparse(s)
        except ValueError:
            return None
        s = (u.path or "") + (("?" + u.query) if u.query else "")
    if not s.startswith("/smart"):
        return None
    if len(s) > 500:
        return None
    return s


def _agenda_return_label(path: str) -> str:
    """Etichetta back-link contestuale da path /smart/..."""
    base = (path or "").split("?", 1)[0].rstrip("/") or "/smart"
    if re.match(r"^/smart/pazienti/[^/]+$", base):
        return "← Paziente"
    if base == "/smart/pazienti":
        return "← Pazienti"
    if base.startswith("/smart/sedute"):
        return "← Sedute"
    if base.startswith("/smart/agenda/paziente/"):
        return "← Appuntamenti"
    if base.startswith("/smart/agenda"):
        return "← Agenda"
    if base in ("/smart", "/smart/home"):
        return "← Home"
    return "← Indietro"


def _agenda_return_action_label(back_label: str) -> str:
    """Variante senza freccia per CTA secondarie (es. Torna all'agenda)."""
    core = (back_label or "").replace("← ", "").strip() or "Indietro"
    mapping = {
        "Agenda": "Torna all'agenda",
        "Paziente": "Torna al paziente",
        "Pazienti": "Torna ai pazienti",
        "Sedute": "Torna alle sedute",
        "Appuntamenti": "Torna agli appuntamenti",
        "Home": "Torna alla home",
    }
    return mapping.get(core, f"Torna a {core}")


def _is_agenda_flow_path(path: str) -> bool:
    base = (path or "").split("?", 1)[0].rstrip("/")
    if base in _AGENDA_FLOW_PATHS:
        return True
    if re.match(r"^/smart/agenda/\d+$", base or ""):
        return True
    return False


def _resolve_agenda_return(
    request: Request,
    *,
    default_href: Optional[str] = None,
    form_return_to: Optional[str] = None,
) -> Dict[str, str]:
    """Risolve origine navigazione: return_to / from → Referer → default Agenda."""
    qp = getattr(request, "query_params", None)
    headers = getattr(request, "headers", None) or {}
    get_qp = qp.get if hasattr(qp, "get") else (lambda *_a, **_k: None)
    get_h = headers.get if hasattr(headers, "get") else (lambda *_a, **_k: None)
    candidates: List[Optional[str]] = [
        form_return_to,
        get_qp("return_to"),
        get_qp("from"),
        (get_h("referer") or "").strip() or None,
    ]
    href: Optional[str] = None
    for cand in candidates:
        path = _safe_smart_return_path(cand)
        if not path or _is_agenda_flow_path(path):
            continue
        href = path
        break
    if not href:
        href = default_href or "/smart/agenda"
    label = _agenda_return_label(href)
    return {
        "return_to": href,
        "return_href": href,
        "return_label": label,
        "return_action_label": _agenda_return_action_label(label),
        "return_qs": f"return_to={quote(href, safe='')}",
    }


def _with_return_qs(url: str, return_to: Optional[str]) -> str:
    """Appende return_to sicuro a un URL di redirect/link."""
    path = _safe_smart_return_path(return_to)
    if not path:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}return_to={quote(path, safe='')}"


def _redirect_to_return(
    return_to: Optional[str],
    *,
    fallback: str,
    ok: Optional[str] = None,
    error: Optional[str] = None,
) -> RedirectResponse:
    """Redirect a return_to (se sicuro) altrimenti fallback; opz. flash ok/error."""
    dest = _safe_smart_return_path(return_to)
    if not dest or _is_agenda_flow_path(dest):
        dest = fallback
    if ok:
        dest = f"{dest}{'&' if '?' in dest else '?'}ok={quote(ok[:160])}"
    if error:
        dest = f"{dest}{'&' if '?' in dest else '?'}error={quote(error[:160])}"
    return RedirectResponse(dest, status_code=303)


@router.get("/agenda", response_class=HTMLResponse)
async def smart_agenda(
    request: Request,
    user: SmartUser,
    data: Optional[str] = Query(None),
    vista: Optional[str] = Query(None),
):
    svc = _svc()
    giorno = (data or "").strip()[:10] or _agenda_giorno_default()
    vista_n = (vista or "giorno").strip().lower()
    if vista_n not in ("giorno", "settimana", "mese"):
        vista_n = "giorno"

    slot_prop = None
    if request.query_params.get("slot_ora") and request.query_params.get("slot_data"):
        sticky = {
            "data": (request.query_params.get("slot_data") or "")[:10],
            "ora": (request.query_params.get("slot_ora") or "")[:5],
            "durata": int(request.query_params.get("slot_durata") or "60"),
            "trattamento_id": (
                int(request.query_params["slot_trattamento_id"])
                if (request.query_params.get("slot_trattamento_id") or "").isdigit()
                else None
            ),
            "trattamento_nome": (
                request.query_params.get("slot_trattamento_nome") or ""
            ).strip()[:80]
            or None,
            "sticky": True,
        }
        qs = _slot_sticky_qs(sticky)
        slot_prop = {
            "giorno": sticky["data"],
            "ora": sticky["ora"],
            "durata_minuti": sticky["durata"],
            "trattamento_id": sticky["trattamento_id"],
            "trattamento_nome": sticky["trattamento_nome"],
            "raw": request.query_params.get("slot_q") or "",
            "nuovo_url": f"/smart/agenda/nuovo?{qs}" if qs else "/smart/agenda/nuovo",
        }

    if vista_n == "settimana":
        try:
            pack = svc.list_agenda_settimana(user, giorno)
        except SmartError as e:
            return _render(
                request,
                "agenda.html",
                user=user,
                nav="agenda",
                view="settimana",
                vista="settimana",
                giorno=_agenda_giorno_default(),
                week_days=[],
                status_code=e.status_code if e.status_code < 500 else 400,
                **_flash_err(e.message),
            )
        return _render(
            request,
            "agenda.html",
            user=user,
            nav="agenda",
            view="settimana",
            vista="settimana",
            giorno=pack["giorno"],
            week_inizio=pack["inizio"],
            week_fine=pack["fine"],
            week_days=pack.get("days") or [],
            conflitti=int(pack.get("conflitti") or 0),
            prev_ref=pack["prev_ref"],
            next_ref=pack["next_ref"],
            oggi=pack["oggi"],
            slot_proposta=slot_prop,
            ok=request.query_params.get("ok"),
            error=request.query_params.get("error"),
        )

    if vista_n == "mese":
        try:
            pack = svc.list_agenda_mese(user, giorno)
        except SmartError as e:
            return _render(
                request,
                "agenda.html",
                user=user,
                nav="agenda",
                view="mese",
                vista="mese",
                giorno=_agenda_giorno_default(),
                month_cells=[],
                status_code=e.status_code if e.status_code < 500 else 400,
                **_flash_err(e.message),
            )
        return _render(
            request,
            "agenda.html",
            user=user,
            nav="agenda",
            view="mese",
            vista="mese",
            giorno=pack["giorno"],
            month_label=pack.get("label") or "",
            month_inizio=pack["inizio"],
            month_fine=pack["fine"],
            month_cells=pack.get("cells") or [],
            prev_ref=pack["prev_ref"],
            next_ref=pack["next_ref"],
            oggi=pack["oggi"],
            slot_proposta=slot_prop,
            ok=request.query_params.get("ok"),
            error=request.query_params.get("error"),
        )

    from services.appuntamenti_store import format_giorno_umano

    try:
        agenda = svc.list_agenda_giorno(user, giorno)
    except SmartError as e:
        g0 = _agenda_giorno_default()
        return _render(
            request,
            "agenda.html",
            user=user,
            nav="agenda",
            view="giorno",
            vista="giorno",
            giorno=g0,
            giorno_label=format_giorno_umano(g0),
            items=[],
            prev_day=_shift_day(g0, -1),
            next_day=_shift_day(g0, 1),
            status_code=e.status_code if e.status_code < 500 else 400,
            **_flash_err(e.message),
        )
    g = agenda["giorno"]
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="giorno",
        vista="giorno",
        giorno=g,
        giorno_label=format_giorno_umano(g),
        items=agenda.get("items") or [],
        timeline=agenda.get("timeline") or [],
        slot_inizi=agenda.get("slot_inizi") or [],
        finestre_libere=agenda.get("finestre_libere") or [],
        slot_durata_ui=int(agenda.get("slot_durata_ui") or 60),
        fascia=agenda.get("fascia") or {},
        lavorativo=bool(agenda.get("lavorativo", True)),
        conflitti=int(agenda.get("conflitti") or 0),
        prev_day=_shift_day(g, -1),
        next_day=_shift_day(g, 1),
        oggi=_agenda_giorno_default(),
        slot_proposta=slot_prop,
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
    )


@router.post("/agenda/cerca-slot", response_class=HTMLResponse)
async def smart_agenda_cerca_slot(
    request: Request,
    user: SmartUser,
    q: str = Form(...),
    data: Optional[str] = Form(None),
):
    """Parse voce/testo → propone slot (conferma manuale su Nuovo)."""
    svc = _svc()
    giorno = (data or "").strip()[:10] or _agenda_giorno_default()
    q_clean = (q or "").strip()
    if len(q_clean) < 2:
        return RedirectResponse(
            f"/smart/agenda?data={quote(giorno)}"
            f"&error={quote('Scrivi o detta (es. «mercoledì tra 1 mese primo pomeriggio»).')}",
            status_code=303,
        )
    try:
        prop = svc.cerca_slot_voce(user, q_clean)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda?data={quote(giorno)}"
            f"&error={quote(e.message[:320])}",
            status_code=303,
        )
    url = (
        f"/smart/agenda?data={quote(prop['giorno'])}"
        f"&slot_data={quote(prop['giorno'])}"
        f"&slot_ora={quote(prop['ora'])}"
        f"&slot_durata={quote(str(prop['durata_minuti']))}"
        f"&slot_q={quote((prop.get('raw') or q)[:120])}"
    )
    if prop.get("trattamento_id"):
        url += f"&slot_trattamento_id={quote(str(prop['trattamento_id']))}"
    if prop.get("trattamento_nome"):
        url += f"&slot_trattamento_nome={quote(str(prop['trattamento_nome'])[:80])}"
    ok_flash = (prop.get("ok_message") or "Slot pronto — scegli il paziente")[:280]
    url += f"&ok={quote(ok_flash)}"
    return RedirectResponse(url, status_code=303)


@router.post("/agenda/cerca-paziente", response_class=HTMLResponse)
async def smart_agenda_cerca_paziente(
    request: Request,
    user: SmartUser,
    q: str = Form(...),
    intent: str = Form("richiamo"),
    data: Optional[str] = Form(None),
    ora: Optional[str] = Form(None),
    durata: Optional[str] = Form(None),
    trattamento_id: Optional[str] = Form(None),
    trattamento_nome: Optional[str] = Form(None),
    return_to: Optional[str] = Form(None),
):
    """Ricerca anagrafica (nome/cognome/CF/codice) per Nuovo o richiamo appuntamenti."""
    svc = _svc()
    query = _form_str(q)
    form_map = {
        "data": _form_str(data, max_len=10),
        "ora": _form_str(ora, max_len=5),
        "durata": _form_str(durata),
        "trattamento_id": _form_str(trattamento_id),
        "trattamento_nome": _form_str(trattamento_nome, max_len=80),
    }
    slot = _slot_sticky_from_params(form_map)
    giorno = slot.get("data") or form_map["data"] or _agenda_giorno_default()
    slot["data"] = giorno
    if slot.get("ora"):
        slot["sticky"] = True
    intent_n = (intent or "richiamo").strip().lower()
    if intent_n not in ("nuovo", "richiamo"):
        intent_n = "richiamo"
    ret = _resolve_agenda_return(
        request,
        default_href=f"/smart/agenda?data={quote(giorno)}",
        form_return_to=return_to,
    )
    try:
        items = (
            svc.search_pazienti(user, q=query, criterio="auto", limit=30) if query else []
        )
    except SmartError as e:
        return _render(
            request,
            "agenda.html",
            user=user,
            nav="agenda",
            view="cerca_paziente",
            intent=intent_n,
            giorno=giorno,
            q=query,
            items=[],
            slot_sticky=slot if slot.get("sticky") else None,
            slot_qs=_slot_sticky_qs(slot) if slot.get("sticky") else "",
            status_code=e.status_code if e.status_code < 500 else 400,
            **_flash_err(e.message),
            **ret,
        )
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="cerca_paziente",
        intent=intent_n,
        giorno=giorno,
        q=query,
        items=items,
        slot_sticky=slot if slot.get("sticky") else None,
        slot_qs=_slot_sticky_qs(slot) if slot.get("sticky") else "",
        **ret,
    )


@router.get("/agenda/paziente/{paziente_id}", response_class=HTMLResponse)
async def smart_agenda_paziente(
    request: Request,
    user: SmartUser,
    paziente_id: str,
):
    """Richiamo appuntamenti di un paziente (dopo ricerca anagrafica)."""
    svc = _svc()
    try:
        paziente = svc.get_paziente(user, paziente_id)
        futuri = svc.list_appuntamenti_paziente(
            user, paziente["id"], solo_futuri=True, limit=30
        )
        recenti = svc.list_appuntamenti_paziente(
            user, paziente["id"], solo_futuri=False, limit=20
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda?error={quote(e.message[:120])}",
            status_code=303,
        )
    seen = {a["id"] for a in futuri}
    passati = [a for a in recenti if a["id"] not in seen][:10]
    ret = _resolve_agenda_return(request, default_href="/smart/agenda")
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="paziente_appuntamenti",
        paziente=paziente,
        futuri=futuri,
        passati=passati,
        giorno=_agenda_giorno_default(),
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
        **ret,
    )


@router.get("/agenda/nuovo", response_class=HTMLResponse)
async def smart_agenda_nuovo(
    request: Request,
    user: SmartUser,
    data: Optional[str] = Query(None),
    paziente_id: Optional[str] = Query(None),
    ora: Optional[str] = Query(None),
    durata: Optional[str] = Query(None),
    trattamento_id: Optional[str] = Query(None),
    trattamento_nome: Optional[str] = Query(None),
):
    svc = _svc()
    slot = _slot_sticky_from_params(request.query_params)
    giorno = (slot.get("data") or (data or "").strip()[:10] or _agenda_giorno_default())
    slot["data"] = giorno
    if slot.get("ora"):
        slot["sticky"] = True
    pid = (paziente_id or "").strip() or None
    paziente = None
    if pid:
        try:
            paziente = svc.get_paziente(user, pid)
        except SmartError:
            paziente = None
            pid = None
    trattamenti = []
    try:
        trattamenti = svc.list_agenda_trattamenti(user, solo_attivi=True)
    except SmartError:
        trattamenti = []

    ora_explicit = bool(slot.get("ora"))
    ora_def = (slot.get("ora") or "09:00")[:5]
    durata_def = int(slot["durata"]) if slot.get("durata") else 60
    tid_sel = slot.get("trattamento_id")
    tnome = slot.get("trattamento_nome")
    if tid_sel is not None:
        for t in trattamenti:
            if int(t["id"]) == int(tid_sel):
                if not slot.get("durata"):
                    durata_def = int(t.get("durata_minuti") or 60)
                tnome = tnome or t.get("nome")
                break
    elif not ora_explicit and trattamenti:
        # Solo senza slot sticky: preselezione primo trattamento
        tid_sel = int(trattamenti[0]["id"])
        durata_def = int(trattamenti[0].get("durata_minuti") or 60)
        tnome = trattamenti[0].get("nome")

    slot_warn = None
    if slot.get("sticky") and slot.get("ora"):
        checked = svc.verifica_slot_sticky(
            user,
            data=giorno,
            ora=ora_def,
            durata_minuti=durata_def,
        )
        if checked.get("occupato"):
            slot_warn = checked.get("messaggio") or (
                "Lo slot scelto non è più libero: ne propongo un altro."
            )
            if checked.get("ora"):
                ora_def = checked["ora"]
                slot["ora"] = ora_def
            if checked.get("durata"):
                durata_def = int(checked["durata"])
                slot["durata"] = durata_def

    slot["durata"] = durata_def
    slot["trattamento_id"] = tid_sel
    slot["trattamento_nome"] = tnome
    slot_qs = _slot_sticky_qs(slot) if slot.get("sticky") else ""
    ret = _resolve_agenda_return(
        request,
        default_href=f"/smart/agenda?data={quote(giorno)}",
    )

    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="nuovo",
        giorno=giorno,
        paziente=paziente,
        paziente_id=pid,
        ora_default=ora_def,
        durata_default=durata_def,
        trattamenti=trattamenti,
        trattamento_id=tid_sel,
        slot_sticky=slot if slot.get("sticky") else None,
        slot_qs=slot_qs,
        slot_warn=slot_warn,
        error=request.query_params.get("error"),
        ok=request.query_params.get("ok"),
        suggerimento_ora=(request.query_params.get("suggerimento_ora") or "").strip()[:5]
        or None,
        **ret,
    )


def _parse_giorni_form(form: Any) -> Optional[List[int]]:
    """Checkbox giorni: assenti → None (tutti); presenti → lista weekday."""
    raw = form.getlist("giorni") if hasattr(form, "getlist") else []
    if not raw:
        return None
    giorni: List[int] = []
    for g in raw:
        try:
            v = int(str(g).strip())
        except ValueError:
            continue
        if 0 <= v <= 6:
            giorni.append(v)
    return giorni or None


@router.get("/agenda/trattamenti", response_class=HTMLResponse)
async def smart_agenda_trattamenti(request: Request, user: SmartUser):
    from services.appuntamenti_store import (
        GIORNI_LABEL_IT,
        PALETTE_COLORI,
        get_preferenze_operatore,
    )
    from core.config import Config

    svc = _svc()
    palette = list(PALETTE_COLORI)
    uid = user.get("user_id")
    fascia = (
        get_preferenze_operatore(Config.DB_PATH, int(uid))
        if uid is not None
        else {"inizio": "08:00", "fine": "20:00", "giorni": [0, 1, 2, 3, 4]}
    )
    giorni_ui = [
        {"i": i, "label": GIORNI_LABEL_IT[i], "on": i in set(fascia.get("giorni") or [])}
        for i in range(7)
    ]
    pause: List[Dict[str, Any]] = []
    try:
        items = svc.list_agenda_trattamenti(user, solo_attivi=False)
        pause = svc.list_agenda_pause(user)
    except SmartError as e:
        return _render(
            request,
            "agenda.html",
            user=user,
            nav="agenda",
            view="trattamenti",
            trattamenti=[],
            pause=[],
            palette=palette,
            fascia=fascia,
            giorni_ui=giorni_ui,
            status_code=e.status_code if e.status_code < 500 else 400,
            **_flash_err(e.message),
        )
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="trattamenti",
        trattamenti=items,
        pause=pause,
        palette=palette,
        fascia=fascia,
        giorni_ui=giorni_ui,
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
    )


@router.post("/agenda/fascia", response_class=HTMLResponse)
async def smart_agenda_fascia(
    request: Request,
    user: SmartUser,
    giorno_inizio: str = Form(...),
    giorno_fine: str = Form(...),
):
    svc = _svc()
    form = await request.form()
    giorni = _parse_giorni_form(form) or []
    try:
        svc.set_fascia_agenda(
            user,
            giorno_inizio=giorno_inizio,
            giorno_fine=giorno_fine,
            giorni=giorni,
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda/trattamenti?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(
        f"/smart/agenda/trattamenti?ok={quote('Giorni e orari salvati')}",
        status_code=303,
    )


@router.post("/agenda/pause", response_class=HTMLResponse)
async def smart_agenda_pausa_crea(
    request: Request,
    user: SmartUser,
    ora_inizio: str = Form(...),
    ora_fine: str = Form(...),
    etichetta: Optional[str] = Form(None),
    solo_alcuni: Optional[str] = Form(None),
):
    svc = _svc()
    form = await request.form()
    giorni = _parse_giorni_form(form) if (solo_alcuni or "").strip() else None
    try:
        svc.crea_agenda_pausa(
            user,
            ora_inizio=ora_inizio,
            ora_fine=ora_fine,
            etichetta=etichetta,
            giorni=giorni,
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda/trattamenti?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(
        f"/smart/agenda/trattamenti?ok={quote('Pausa aggiunta')}",
        status_code=303,
    )


@router.post("/agenda/pause/{pausa_id}", response_class=HTMLResponse)
async def smart_agenda_pausa_aggiorna(
    request: Request,
    user: SmartUser,
    pausa_id: int,
    ora_inizio: Optional[str] = Form(None),
    ora_fine: Optional[str] = Form(None),
    etichetta: Optional[str] = Form(None),
    solo_alcuni: Optional[str] = Form(None),
    azione: Optional[str] = Form(None),
):
    svc = _svc()
    act = (azione or "").strip()
    try:
        if act == "elimina":
            svc.elimina_agenda_pausa(user, pausa_id)
            msg = "Pausa eliminata"
        else:
            form = await request.form()
            # giorni=[] = tutti i giorni (reset); lista = selezione
            if (solo_alcuni or "").strip():
                giorni: Any = _parse_giorni_form(form) or []
            else:
                giorni = []
            svc.aggiorna_agenda_pausa(
                user,
                pausa_id,
                ora_inizio=ora_inizio,
                ora_fine=ora_fine,
                etichetta=etichetta,
                giorni=giorni,
            )
            msg = "Pausa aggiornata"
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda/trattamenti?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(
        f"/smart/agenda/trattamenti?ok={quote(msg)}",
        status_code=303,
    )


@router.post("/agenda/trattamenti", response_class=HTMLResponse)
async def smart_agenda_trattamenti_crea(
    request: Request,
    user: SmartUser,
    nome: str = Form(...),
    durata_minuti: Optional[str] = Form(None),
    colore: Optional[str] = Form(None),
):
    svc = _svc()
    try:
        dur = int((durata_minuti or "60").strip() or "60")
    except ValueError:
        dur = 60
    try:
        svc.crea_agenda_trattamento(
            user, nome=nome, durata_minuti=dur, colore=colore
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda/trattamenti?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(
        f"/smart/agenda/trattamenti?ok={quote('Trattamento aggiunto')}",
        status_code=303,
    )


@router.post("/agenda/trattamenti/{trattamento_id}", response_class=HTMLResponse)
async def smart_agenda_trattamenti_aggiorna(
    request: Request,
    user: SmartUser,
    trattamento_id: int,
    nome: Optional[str] = Form(None),
    durata_minuti: Optional[str] = Form(None),
    colore: Optional[str] = Form(None),
    azione: Optional[str] = Form(None),
):
    svc = _svc()
    try:
        if (azione or "").strip() == "disattiva":
            svc.aggiorna_agenda_trattamento(user, trattamento_id, attivo=False)
            msg = "Trattamento disattivato"
        elif (azione or "").strip() == "attiva":
            svc.aggiorna_agenda_trattamento(user, trattamento_id, attivo=True)
            msg = "Trattamento riattivato"
        else:
            dur = None
            if durata_minuti is not None and str(durata_minuti).strip():
                try:
                    dur = int(str(durata_minuti).strip())
                except ValueError:
                    dur = None
            svc.aggiorna_agenda_trattamento(
                user,
                trattamento_id,
                nome=nome,
                durata_minuti=dur,
                colore=colore,
            )
            msg = "Trattamento aggiornato"
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda/trattamenti?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(
        f"/smart/agenda/trattamenti?ok={quote(msg)}",
        status_code=303,
    )


@router.get("/agenda/nuovo-paziente", response_class=HTMLResponse)
async def smart_agenda_nuovo_paziente_form(
    request: Request,
    user: SmartUser,
    data: Optional[str] = Query(None),
    ora: Optional[str] = Query(None),
    durata: Optional[str] = Query(None),
    trattamento_id: Optional[str] = Query(None),
    trattamento_nome: Optional[str] = Query(None),
):
    slot = _slot_sticky_from_params(request.query_params)
    giorno = (slot.get("data") or (data or "").strip()[:10] or _agenda_giorno_default())
    slot["data"] = giorno
    if slot.get("ora"):
        slot["sticky"] = True
    ret = _resolve_agenda_return(
        request,
        default_href=f"/smart/agenda?data={quote(giorno)}",
    )
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="nuovo_paziente",
        giorno=giorno,
        cognome=request.query_params.get("cognome") or "",
        nome=request.query_params.get("nome") or "",
        telefono=request.query_params.get("telefono") or "",
        slot_sticky=slot if slot.get("sticky") else None,
        slot_qs=_slot_sticky_qs(slot) if slot.get("sticky") else "",
        error=request.query_params.get("error"),
        **ret,
    )


@router.post("/agenda/nuovo-paziente", response_class=HTMLResponse)
async def smart_agenda_nuovo_paziente_crea(
    request: Request,
    user: SmartUser,
    cognome: str = Form(...),
    nome: str = Form(...),
    telefono: str = Form(...),
    data: Optional[str] = Form(None),
    ora: Optional[str] = Form(None),
    durata: Optional[str] = Form(None),
    trattamento_id: Optional[str] = Form(None),
    trattamento_nome: Optional[str] = Form(None),
    return_to: Optional[str] = Form(None),
):
    """Stub paziente (nome/cognome/telefono) da Agenda → poi form con slot sticky."""
    form_map = {
        "data": _form_str(data, max_len=10),
        "ora": _form_str(ora, max_len=5),
        "durata": _form_str(durata),
        "trattamento_id": _form_str(trattamento_id),
        "trattamento_nome": _form_str(trattamento_nome, max_len=80),
    }
    slot = _slot_sticky_from_params(form_map)
    giorno = slot.get("data") or form_map["data"] or _agenda_giorno_default()
    slot["data"] = giorno
    if slot.get("ora"):
        slot["sticky"] = True
    qs_slot = _slot_sticky_qs(slot) if slot.get("sticky") else f"data={quote(giorno)}"
    ret_path = _safe_smart_return_path(return_to)

    def _back_err(msg: str) -> RedirectResponse:
        base = f"/smart/agenda/nuovo-paziente?{qs_slot}" if qs_slot else "/smart/agenda/nuovo-paziente"
        base = _with_return_qs(base, ret_path)
        sep = "&" if "?" in base else "?"
        return RedirectResponse(
            f"{base}{sep}cognome={quote((cognome or '')[:80])}"
            f"&nome={quote((nome or '')[:80])}"
            f"&telefono={quote((telefono or '')[:40])}"
            f"&error={quote(msg[:120])}",
            status_code=303,
        )

    if not EntitlementsService().can(
        "app.clinica.pazienti.create",
        user_id=user.get("user_id"),
        user_dict=user,
    ):
        return _back_err("Creazione paziente non inclusa nel piano.")
    if not EntitlementsService().can(
        "app.anagrafica.core",
        user_id=user.get("user_id"),
        user_dict=user,
    ):
        return _back_err("Registrazione anagrafica non inclusa nel piano.")

    svc = _svc()
    try:
        paziente = svc.create_paziente_minimo_agenda(
            user,
            nome=nome,
            cognome=cognome,
            telefono=telefono,
        )
    except SmartError as e:
        return _back_err(e.message)

    pid = quote(str(paziente.get("id") or ""))
    return RedirectResponse(
        _with_return_qs(
            f"/smart/agenda/nuovo?{qs_slot}&paziente_id={pid}"
            f"&ok={quote('Paziente registrato — slot mantenuto')}",
            ret_path,
        ),
        status_code=303,
    )


@router.post("/agenda", response_class=HTMLResponse)
async def smart_agenda_crea(
    request: Request,
    user: SmartUser,
    paziente_id: str = Form(...),
    data: str = Form(...),
    ora: str = Form(...),
    durata_minuti: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    trattamento_id: Optional[str] = Form(None),
    return_to: Optional[str] = Form(None),
):
    svc = _svc()
    try:
        dur = int((durata_minuti or "60").strip() or "60")
    except ValueError:
        dur = 60
    tid = None
    if trattamento_id and str(trattamento_id).strip().isdigit():
        tid = int(trattamento_id)
    ret_path = _safe_smart_return_path(return_to)
    try:
        appt = svc.crea_appuntamento(
            user,
            paziente_id=paziente_id,
            data=data,
            ora=ora,
            durata_minuti=dur,
            note=note,
            trattamento_id=tid,
        )
    except SmartError as e:
        sug = getattr(e, "suggerimento_ora", None) or ""
        sticky = {
            "data": (data or "")[:10],
            "ora": (ora or "")[:5],
            "durata": dur,
            "trattamento_id": tid,
            "sticky": True,
        }
        qs = _slot_sticky_qs(sticky)
        url = (
            f"/smart/agenda/nuovo?{qs}"
            f"&paziente_id={quote(paziente_id or '')}"
            f"&error={quote(e.message[:280])}"
        )
        if sug:
            url += f"&suggerimento_ora={quote(sug[:5])}"
        return RedirectResponse(_with_return_qs(url, ret_path), status_code=303)
    g = (appt.get("data") or data or "")[:10]
    return _redirect_to_return(
        ret_path,
        fallback=f"/smart/agenda?data={quote(g)}",
        ok="Appuntamento salvato",
    )


@router.get("/agenda/{appuntamento_id}", response_class=HTMLResponse)
async def smart_agenda_dettaglio(
    request: Request,
    user: SmartUser,
    appuntamento_id: int,
):
    from services.appuntamenti_store import format_giorno_umano

    svc = _svc()
    try:
        appt = svc.get_appuntamento(user, appuntamento_id)
        trattamenti = svc.list_agenda_trattamenti(user, solo_attivi=True)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/agenda?error={quote(e.message[:120])}",
            status_code=303,
        )
    # Bozza post-errore overlap: mostra data/ora tentate, non quelle salvate
    appt = dict(appt)
    draft_data = (request.query_params.get("data") or "").strip()[:10]
    draft_ora = (request.query_params.get("ora") or "").strip()[:5]
    draft_dur = (request.query_params.get("durata") or "").strip()
    draft_tid = (request.query_params.get("trattamento_id") or "").strip()
    draft_note = request.query_params.get("note")
    draft_stato = (request.query_params.get("stato") or "").strip()
    if len(draft_data) == 10 and draft_data[4] == "-":
        appt["data"] = draft_data
    if draft_ora and len(draft_ora) >= 4:
        appt["ora"] = draft_ora[:5]
    if draft_dur.isdigit():
        appt["durata_minuti"] = int(draft_dur)
    if draft_tid.isdigit():
        appt["trattamento_id"] = int(draft_tid)
    if draft_note is not None:
        appt["note"] = draft_note
    if draft_stato:
        appt["stato"] = draft_stato
    giorno_form = appt.get("data") or _agenda_giorno_default()
    ret = _resolve_agenda_return(
        request,
        default_href=f"/smart/agenda?data={quote(giorno_form)}",
    )
    return _render(
        request,
        "agenda.html",
        user=user,
        nav="agenda",
        view="dettaglio",
        appt=appt,
        trattamenti=trattamenti,
        giorno=giorno_form,
        giorno_label=format_giorno_umano(giorno_form),
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
        suggerimento_ora=(request.query_params.get("suggerimento_ora") or "").strip()[:5]
        or None,
        **ret,
    )


@router.post("/agenda/{appuntamento_id}", response_class=HTMLResponse)
async def smart_agenda_aggiorna(
    request: Request,
    user: SmartUser,
    appuntamento_id: int,
    data: str = Form(...),
    ora: str = Form(...),
    durata_minuti: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    stato: Optional[str] = Form(None),
    trattamento_id: Optional[str] = Form(None),
    return_to: Optional[str] = Form(None),
):
    svc = _svc()
    try:
        dur = int((durata_minuti or "60").strip() or "60")
    except ValueError:
        dur = 60
    tid = None
    if trattamento_id is not None and str(trattamento_id).strip() != "":
        if str(trattamento_id).strip().isdigit():
            tid = int(trattamento_id)
        else:
            tid = 0
    data_s = (data or "").strip()[:10]
    ora_s = (ora or "").strip()[:5]
    ret_path = _safe_smart_return_path(return_to)
    try:
        appt = svc.aggiorna_appuntamento(
            user,
            appuntamento_id,
            data=data_s,
            ora=ora_s,
            durata_minuti=dur,
            note=note,
            stato=(stato or "").strip() or None,
            trattamento_id=tid,
        )
    except SmartError as e:
        sug = getattr(e, "suggerimento_ora", None) or ""
        # Mantieni i valori tentati nel form (altrimenti sembra falso overlap sul giorno vecchio)
        url = (
            f"/smart/agenda/{appuntamento_id}"
            f"?error={quote(e.message[:280])}"
            f"&data={quote(data_s)}"
            f"&ora={quote(ora_s)}"
            f"&durata={dur}"
        )
        if tid is not None:
            url += f"&trattamento_id={int(tid)}"
        if note:
            url += f"&note={quote((note or '')[:200])}"
        if (stato or "").strip():
            url += f"&stato={quote((stato or '').strip())}"
        if sug:
            url += f"&suggerimento_ora={quote(sug[:5])}"
        return RedirectResponse(_with_return_qs(url, ret_path), status_code=303)
    return RedirectResponse(
        _with_return_qs(
            f"/smart/agenda/{appuntamento_id}?ok={quote('Modifiche salvate')}",
            ret_path,
        ),
        status_code=303,
    )


@router.post("/agenda/{appuntamento_id}/annulla", response_class=HTMLResponse)
async def smart_agenda_annulla(
    request: Request,
    user: SmartUser,
    appuntamento_id: int,
    return_to: Optional[str] = Form(None),
):
    svc = _svc()
    ret_path = _safe_smart_return_path(return_to) or _safe_smart_return_path(
        request.query_params.get("return_to")
    )
    try:
        appt = svc.annulla_appuntamento(user, appuntamento_id)
    except SmartError as e:
        return RedirectResponse(
            _with_return_qs(
                f"/smart/agenda/{appuntamento_id}?error={quote(e.message[:120])}",
                ret_path,
            ),
            status_code=303,
        )
    g = (appt.get("data") or "")[:10] or _agenda_giorno_default()
    return _redirect_to_return(
        ret_path,
        fallback=f"/smart/agenda?data={quote(g)}",
        ok="Appuntamento annullato",
    )


@router.get("/apri/{dest}", response_class=HTMLResponse)
async def smart_apri_app(
    request: Request,
    user: SmartUser,
    dest: str,
    paziente_id: Optional[str] = Query(None),
    paziente: Optional[str] = Query(None),
    pagina: Optional[str] = Query(None),
):
    """Apre Clinica o Anagrafica con lo stesso token (+ paziente/pagina se indicati)."""
    from core.config import Config
    from core.session_transfer import build_streamlit_handoff_url

    d = (dest or "").strip().lower()
    pid = (paziente_id or paziente or "").strip() or None
    page = (pagina or "").strip() or None
    # Se non passato in query, prova dal referer Smart (/smart/pazienti/P-… o sedute)
    if not pid:
        ref = (request.headers.get("referer") or "").strip()
        m = re.search(r"/smart/pazienti/([^/?#]+)", ref)
        if m:
            cand = m.group(1).strip()
            if cand and cand.lower() not in ("cerca", "nuovo") and not cand.endswith("colloquio"):
                pid = cand

    if d in ("clinica", "clinic"):
        base = (Config.CLINICA_APP_URL or "").strip() or "http://127.0.0.1:8501"
        app_name = "clinica"
    elif d in ("anagrafica", "anag"):
        base = (Config.ANAGRAFICA_APP_URL or "").strip() or "http://127.0.0.1:8502"
        app_name = "anagrafica"
    else:
        return RedirectResponse("/smart/", status_code=303)

    token = extract_token(request)
    if not token:
        return RedirectResponse("/smart/login", status_code=303)

    if pid:
        try:
            _svc().assert_can_access_paziente(user, pid)
        except SmartError:
            pid = None

    # Alias: ?pagina=profilo oppure ?anetomy_pagina=profilo
    if not page:
        page = (request.query_params.get("anetomy_pagina") or "").strip() or None
    if page and page.lower() in ("mio_profilo", "il_mio_profilo", "gestione_utenti", "users"):
        page = "profilo"

    target = build_streamlit_handoff_url(
        base, session_token=token, app=app_name, paziente_id=pid, pagina=page
    )
    # Cintura: se la build non ha attaccato il deep-link, forzalo
    if page and "anetomy_pagina=" not in target:
        from core.session_transfer import ANETOMY_PAGINA_QUERY, append_query_params

        target = append_query_params(target, **{ANETOMY_PAGINA_QUERY: page})
    return RedirectResponse(target, status_code=303)


# --- pazienti ---------------------------------------------------------------


@router.get("/pazienti", response_class=HTMLResponse)
async def smart_pazienti(
    request: Request,
    user: SmartUser,
    q: Optional[str] = Query(None),
    view: Optional[str] = Query(None),
):
    svc = _svc()
    mode = (view or "").strip().lower()
    if mode == "nuovo":
        return _render(
            request,
            "pazienti.html",
            user=user,
            items=[],
            q="",
            searched=False,
            view="nuovo",
        )
    try:
        if q and q.strip():
            items = svc.search_pazienti(user, q=q.strip(), criterio="auto", limit=50)
            return _render(
                request,
                "pazienti.html",
                user=user,
                items=items,
                q=q.strip(),
                searched=True,
                view="cerca",
            )
    except SmartError as e:
        return _render(
            request,
            "pazienti.html",
            user=user,
            items=[],
            q=q or "",
            searched=True,
            view="cerca",
            **_flash_err(e.message),
        )
    # Apertura pagina: solo Cerca + Registra, nessuna lista.
    return _render(
        request,
        "pazienti.html",
        user=user,
        items=[],
        q="",
        searched=False,
        view="home",
    )


@router.post("/pazienti/cerca", response_class=HTMLResponse)
async def smart_pazienti_cerca(
    request: Request,
    user: SmartUser,
    q: str = Form(...),
):
    svc = _svc()
    query = (q or "").strip()
    try:
        items = svc.search_pazienti(user, q=query, criterio="auto", limit=50) if query else []
    except SmartError as e:
        return _render(
            request,
            "pazienti.html",
            user=user,
            items=[],
            q=query,
            searched=True,
            view="cerca",
            **_flash_err(e.message),
        )
    return _render(
        request,
        "pazienti.html",
        user=user,
        items=items,
        q=query,
        searched=True,
        view="cerca",
    )


@router.post("/pazienti", response_class=HTMLResponse)
async def smart_pazienti_create(
    request: Request,
    user: SmartUser,
    anonimo: Optional[str] = Form(None),
    data_visita: Optional[str] = Form(None),
    eta: Optional[str] = Form(None),
    sesso: Optional[str] = Form(None),
    peso: Optional[str] = Form(None),
    altezza: Optional[str] = Form(None),
    nome: Optional[str] = Form(None),
    cognome: Optional[str] = Form(None),
    nickname: Optional[str] = Form(None),
    codice_fiscale: Optional[str] = Form(None),
    telefono: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    data_nascita: Optional[str] = Form(None),
):
    def _err(msg: str):
        return _render(
            request,
            "pazienti.html",
            user=user,
            items=[],
            q="",
            searched=False,
            view="nuovo",
            **_flash_err(msg),
        )

    if not EntitlementsService().can(
        "app.clinica.pazienti.create",
        user_id=user.get("user_id"),
        user_dict=user,
    ):
        return _err("Creazione paziente non inclusa nel piano.")
    has_id = any(
        (x or "").strip()
        for x in (nome, cognome, codice_fiscale, telefono, email, data_nascita or "")
    )
    if has_id and not EntitlementsService().can(
        "app.anagrafica.core",
        user_id=user.get("user_id"),
        user_dict=user,
    ):
        return _err("Registrazione anagrafica non inclusa nel piano.")
    svc = _svc()

    def _num(v: Optional[str]):
        if v is None or not str(v).strip():
            return None
        try:
            return float(str(v).strip().replace(",", "."))
        except ValueError:
            return None

    try:
        eta_v = int(float(eta)) if eta and str(eta).strip() else None
    except ValueError:
        eta_v = None
    peso_v = _num(peso)
    altezza_v = _num(altezza)
    try:
        paziente = svc.create_paziente(
            user,
            data_visita=(data_visita or "").strip() or None,
            eta=eta_v,
            sesso=(sesso or "").strip() or None,
            peso=peso_v,
            altezza=altezza_v,
            anonimo=bool(anonimo),
            nome=nome,
            cognome=cognome,
            nickname=nickname,
            codice_fiscale=codice_fiscale,
            telefono=telefono,
            email=email,
            data_nascita=data_nascita,
        )
    except SmartError as e:
        return _err(e.message)
    return RedirectResponse(f"/smart/pazienti/{paziente['id']}", status_code=303)


@router.get("/pazienti/{paziente_id}", response_class=HTMLResponse)
async def smart_paziente_detail(request: Request, user: SmartUser, paziente_id: str):
    svc = _svc()
    try:
        paziente = svc.get_paziente(user, paziente_id)
    except SmartError as e:
        return _render(
            request,
            "pazienti.html",
            user=user,
            items=[],
            q="",
            status_code=e.status_code if e.status_code < 500 else 400,
            **_flash_err(e.message),
        )
    try:
        appuntamenti = svc.list_appuntamenti_paziente(
            user, paziente["id"], solo_futuri=True, limit=10
        )
    except SmartError:
        appuntamenti = []
    return _render(
        request,
        "paziente.html",
        user=user,
        paziente=paziente,
        timeline=svc.get_percorso_timeline(user, paziente["id"]),
        appuntamenti=appuntamenti,
    )


# --- colloquio --------------------------------------------------------------


def _default_data_ora() -> Dict[str, str]:
    """Data/ora correnti (Europe/Rome); ora arrotolata ai 15 min (come ``step=900``)."""
    from core.date_utils import DateUtils

    now = DateUtils.now_rome()
    total_min = now.hour * 60 + now.minute
    snapped = min(((total_min + 7) // 15) * 15, 23 * 60 + 45)
    hh, mm = divmod(snapped, 60)
    return {
        "data_colloquio": now.strftime("%Y-%m-%d"),
        "ora_colloquio": f"{hh:02d}:{mm:02d}",
    }


def _combine_data_ora_colloquio(
    data_colloquio: Optional[str],
    ora_colloquio: Optional[str],
) -> Optional[str]:
    """Allinea Clinica: ``YYYY-MM-DD HH:MM:SS`` per ``salva_colloquio``."""
    d = (data_colloquio or "").strip()
    o = (ora_colloquio or "").strip()
    if not d:
        return None
    if not o:
        o = "09:00"
    if len(o) == 5:
        o = f"{o}:00"
    try:
        datetime.strptime(f"{d} {o}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return f"{d} {o}"


@router.get("/pazienti/{paziente_id}/colloquio", response_class=HTMLResponse)
async def smart_colloquio_form(request: Request, user: SmartUser, paziente_id: str):
    svc = _svc()
    try:
        paziente = svc.get_paziente(user, paziente_id)
    except SmartError as e:
        return RedirectResponse("/smart/pazienti", status_code=303)
    return _render(
        request,
        "colloquio.html",
        user=user,
        paziente=paziente,
        **_default_data_ora(),
        **_dettatura_template_ctx(user),
    )


def _dettatura_template_ctx(user: Optional[Dict[str, Any]] = None) -> Dict[str, object]:
    """Contesto UI Colloquio: adesione profilo ≠ servizio GCP (fail-closed mic)."""
    from application.smart.trascrizione_upload import (
        FILE_TRASCRIZIONE_HELP_IT,
        FILE_TRASCRIZIONE_LABEL_IT,
        html_text_accept_attr,
    )
    from core.gcp_stt import default_chunk_ms, resolve_stt_ui_mode

    uid = None
    if isinstance(user, dict):
        uid = user.get("user_id")
    opt_in = False
    if uid is not None:
        try:
            opt_in = bool(_auth_manager().get_dettatura_cloud_opt_in(uid))
        except Exception:
            opt_in = False
    mode = resolve_stt_ui_mode(opt_in=opt_in)
    return {
        "asr_enabled": False,
        "asr_accept": "",
        "asr_privacy_notice": "",
        "asr_experimental_warning": "",
        "asr_warn_bytes": 0,
        "asr_max_bytes": 0,
        "asr_ffmpeg": False,
        "asr_live_chunk_sec": 60,
        "asr_whisper_ready": False,
        "text_upload_accept": html_text_accept_attr(),
        "text_upload_label": FILE_TRASCRIZIONE_LABEL_IT,
        "text_upload_help": FILE_TRASCRIZIONE_HELP_IT,
        "stt_mode": mode["stt_mode"],
        "dettatura_cloud_opt_in": mode["dettatura_cloud_opt_in"],
        "dettatura_cloud_service_ok": mode["dettatura_cloud_service_ok"],
        "dettatura_cloud_show": mode["dettatura_cloud_show"],
        "webspeech_legacy_show": mode["webspeech_legacy_show"],
        "dettatura_adesione_pending_service": mode[
            "dettatura_adesione_pending_service"
        ],
        "dettatura_cloud_service_reason": mode["dettatura_cloud_service_reason"],
        "dettatura_chunk_ms": default_chunk_ms(),
    }


def _asr_template_ctx() -> Dict[str, object]:
    """Compat: senza user → niente mic GCP."""
    return _dettatura_template_ctx(None)


@router.post("/pazienti/{paziente_id}/colloquio/stt/chunk")
async def smart_colloquio_gcp_stt_chunk(
    request: Request,
    user: SmartUser,
    paziente_id: str,
    file_audio: Optional[UploadFile] = File(None),
    chunk_index: Optional[int] = Form(None),
):
    """
    Chunk MediaRecorder → Google Cloud STT (APS). Solo utenti con opt-in.
    Nessuna persistenza audio; usage counter leggero sul profilo.
    """
    from core.gcp_stt import get_status, recognize_audio_bytes

    svc = _svc()
    try:
        svc.get_paziente(user, paziente_id)
    except SmartError as e:
        return JSONResponse({"ok": False, "error": e.message, "text": ""}, status_code=403)

    uid = user.get("user_id") if isinstance(user, dict) else None
    auth = _auth_manager()
    if not uid or not auth.get_dettatura_cloud_opt_in(uid):
        return JSONResponse(
            {
                "ok": False,
                "error": (
                    "Dettatura cloud non attiva sul profilo. "
                    "Attivala da Preferenze (quota mensile aggiuntiva) "
                    "oppure digita/incolla il testo."
                ),
                "text": "",
            },
            status_code=403,
        )

    stt = get_status()
    if not stt.configured:
        return JSONResponse(
            {
                "ok": False,
                "error": (
                    "Servizio dettatura cloud non configurato sul server. "
                    + (stt.reason or "")
                ).strip(),
                "text": "",
            },
            status_code=503,
        )

    if file_audio is None or not (file_audio.filename or "").strip():
        return JSONResponse(
            {"ok": False, "error": "Chunk audio mancante.", "text": ""},
            status_code=400,
        )

    try:
        raw = await file_audio.read()
        text = recognize_audio_bytes(
            raw,
            filename=file_audio.filename or "chunk.webm",
            content_type=getattr(file_audio, "content_type", None),
        )
    except ValueError as exc:
        return JSONResponse(
            {"ok": False, "error": str(exc), "text": ""}, status_code=400
        )
    except Exception as exc:
        logger.warning("GCP STT chunk failed user=%s: %s", uid, exc)
        return JSONResponse(
            {"ok": False, "error": str(exc), "text": ""}, status_code=400
        )

    try:
        auth.increment_dettatura_cloud_usage(
            uid, chunks=1, bytes_count=len(raw) if raw else 0
        )
    except Exception:
        pass

    return JSONResponse(
        {
            "ok": True,
            "text": text or "",
            "chars": len(text or ""),
            "bytes": len(raw) if raw else 0,
            "chunk_index": chunk_index,
            "engine": "gcp_stt",
            "language": stt.language,
        }
    )


@router.post("/pazienti/{paziente_id}/colloquio/asr/live")
async def smart_colloquio_asr_live_chunk(
    request: Request,
    user: SmartUser,
    paziente_id: str,
    file_audio: Optional[UploadFile] = File(None),
    chunk_index: Optional[int] = Form(None),
):
    """
    Dismesso: live Whisper mic non è più supportato.
    Path voce: ``/colloquio/stt/chunk`` (GCP STT opt-in) oppure digita/incolla.
    """
    return JSONResponse(
        {
            "ok": False,
            "error": (
                "Live Whisper dismesso. Usa Dettatura cloud (profilo → opt-in) "
                "oppure digita/incolla."
            ),
            "text": "",
            "engine": "none",
        },
        status_code=410,
    )


@router.post("/pazienti/{paziente_id}/colloquio/asr")
async def smart_colloquio_asr_preview(
    request: Request,
    user: SmartUser,
    paziente_id: str,
    file_audio: Optional[UploadFile] = File(None),
):
    """Trascrive audio → JSON ``{text}`` per riempire il textarea (nessun salvataggio audio)."""
    # Accesso paziente (stesso gate del form)
    svc = _svc()
    try:
        svc.get_paziente(user, paziente_id)
    except SmartError as e:
        return JSONResponse({"error": e.message}, status_code=403)

    try:
        from core.colloquio_asr import (
            asr_max_audio_bytes,
            asr_size_warning_it,
            colloquio_asr_enabled,
            estimate_asr_wall_minutes,
            format_bytes_it,
            transcribe_audio_bytes,
        )
    except Exception as exc:
        return JSONResponse({"error": f"Modulo ASR non disponibile: {exc}"}, status_code=503)

    if not colloquio_asr_enabled():
        return JSONResponse(
            {
                "error": (
                    "Import audio ASR disattivato "
                    "(ANETOMY_COLLOQUIO_ASR=1 e riavvio Gate/Smart)."
                )
            },
            status_code=403,
        )
    if file_audio is None or not (file_audio.filename or "").strip():
        return JSONResponse({"error": "Seleziona un file audio."}, status_code=400)
    # Stessa key delle analisi SOAP: profilo utente autenticato → secrets/env
    api_key = svc._resolve_api_key(user)
    user_id = user.get("user_id") if isinstance(user, dict) else None
    try:
        raw = await file_audio.read()
        hard = asr_max_audio_bytes()
        if len(raw) > hard:
            return JSONResponse(
                {
                    "error": (
                        f"Audio troppo grande ({format_bytes_it(len(raw))}; "
                        f"limite {format_bytes_it(hard)}). "
                        "Spezza la registrazione in parti più corte e riprova."
                    )
                },
                status_code=400,
            )
        warn = asr_size_warning_it(len(raw))
        stages: list = []

        def _progress(msg: str) -> None:
            stages.append(msg)

        plain = transcribe_audio_bytes(
            raw,
            file_audio.filename or "colloquio.m4a",
            api_key=api_key or None,
            user_id=user_id,
            progress_callback=_progress,
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if not (plain or "").strip():
        return JSONResponse({"error": "Trascrizione vuota."}, status_code=400)
    return JSONResponse(
        {
            "text": plain.strip(),
            "chars": len(plain.strip()),
            "bytes": len(raw),
            "bytes_label": format_bytes_it(len(raw)),
            "eta_minutes": estimate_asr_wall_minutes(len(raw)),
            "warning": warn,
            "stages": stages[-8:],
        }
    )


@router.post("/pazienti/{paziente_id}/colloquio", response_class=HTMLResponse)
async def smart_colloquio_save(
    request: Request,
    user: SmartUser,
    paziente_id: str,
    testo_colloquio: Optional[str] = Form(None),
    note_operatore: Optional[str] = Form(None),
    analizza_subito: Optional[str] = Form(None),
    data_colloquio: Optional[str] = Form(None),
    ora_colloquio: Optional[str] = Form(None),
    acquisizione_modo: Optional[str] = Form(None),
    acquisizione_segmenti_json: Optional[str] = Form(None),
    file_trascrizione: Optional[UploadFile] = File(None),
    file_audio: Optional[UploadFile] = File(None),
):
    svc = _svc()
    raw: Optional[bytes] = None
    fname: Optional[str] = None
    if file_trascrizione is not None and (file_trascrizione.filename or "").strip():
        fname = file_trascrizione.filename
        raw = await file_trascrizione.read()

    audio_raw: Optional[bytes] = None
    audio_nome: Optional[str] = None
    if file_audio is not None and (file_audio.filename or "").strip():
        audio_nome = file_audio.filename
        audio_raw = await file_audio.read()

    data_ora = _combine_data_ora_colloquio(data_colloquio, ora_colloquio)
    form_dt = {
        "data_colloquio": (data_colloquio or "").strip() or _default_data_ora()["data_colloquio"],
        "ora_colloquio": (ora_colloquio or "").strip() or _default_data_ora()["ora_colloquio"],
    }
    asr_ctx = _dettatura_template_ctx(user)

    def _err_render(msg: str, testo: str = ""):
        try:
            paziente = svc.get_paziente(user, paziente_id)
        except SmartError:
            paziente = {"id": paziente_id}
        return _render(
            request,
            "colloquio.html",
            user=user,
            paziente=paziente,
            testo=testo or testo_colloquio or "",
            note=note_operatore or "",
            **form_dt,
            **asr_ctx,
            **_flash_err(msg),
        )

    try:
        testo = resolve_testo_colloquio(
            testo_manuale=testo_colloquio,
            nome_file=fname,
            raw=raw,
            audio_nome=audio_nome,
            audio_raw=audio_raw,
            api_key=svc._resolve_api_key(user) or None,
            user_id=user.get("user_id") if isinstance(user, dict) else None,
        )
    except ValueError as e:
        return _err_render(str(e))
    except Exception as e:
        return _err_render(f"Trascrizione / import non riuscito: {e}")

    if data_colloquio and not data_ora:
        return _err_render("Data o ora colloquio non valide.")

    try:
        paziente = svc.get_paziente(user, paziente_id)
        created = svc.create_colloquio(
            user,
            paziente_id=paziente_id,
            testo_colloquio=testo,
            note_operatore=note_operatore,
            data_colloquio=data_ora,
            acquisizione_modo=acquisizione_modo,
            acquisizione_segmenti_json=acquisizione_segmenti_json,
        )
    except SmartError as e:
        return _err_render(e.message, testo=testo or testo_colloquio or "")

    cid = created["colloquio_id"]
    if analizza_subito:
        # Come Clinica: prima conferma profilo, poi AI
        return RedirectResponse(f"/smart/sedute/{cid}/profilo", status_code=303)
    return RedirectResponse(f"/smart/sedute/{cid}", status_code=303)


# --- profilo pre-analisi + seduta -------------------------------------------


# --- sedute -----------------------------------------------------------------


@router.get("/sedute", response_class=HTMLResponse)
async def smart_sedute_list(
    request: Request,
    user: SmartUser,
    paziente_id: Optional[str] = Query(None),
    paziente: Optional[str] = Query(None),
    seduta: Optional[int] = Query(None),
):
    """
    Timeline sedute del **paziente selezionato**.
    Senza paziente in query → pagina vuota (niente elenco globale).
    ``seduta`` = colloquio_id: apre il testo completo sotto la striscia.
    Senza ``seduta`` → solo elenco/bottoni, nessun testo.
    """
    svc = _svc()
    pid = (paziente_id or paziente or "").strip() or None
    paziente_ctx = None
    timeline = None
    selected = None
    quadro = None
    seduta_row = None
    if pid:
        try:
            paziente_ctx = svc.get_paziente(user, pid)
            timeline = svc.get_percorso_timeline(
                user,
                pid,
                current_colloquio_id=int(seduta) if seduta is not None else None,
            )
        except SmartError as e:
            return _render(
                request,
                "sedute.html",
                user=user,
                nav="sedute",
                paziente=None,
                timeline=None,
                selected=None,
                quadro=None,
                seduta=None,
                paziente_id=None,
                error=e.message,
            )
        events = (timeline or {}).get("events") or []
        want = None
        if seduta is not None:
            try:
                want = int(seduta)
            except (TypeError, ValueError):
                want = None
        # Hydrate O(1): only the opened seduta card. Path strip + chart stay
        # light; N× get_seduta / N× quadro HTML made strip navigation lag.
        from application.smart.sedute_list_hydrate import attach_sedute_list_panels

        analisi_by = {}
        if isinstance(timeline, dict):
            timeline = dict(timeline)
            raw_by = timeline.pop("_analisi_by", None)
            if isinstance(raw_by, dict):
                analisi_by = raw_by
        events = attach_sedute_list_panels(
            list(events),
            paziente_id=pid,
            selected_colloquio_id=want,
            analisi_by=analisi_by,
        )
        if isinstance(timeline, dict):
            timeline["events"] = events
        selected = (
            next((e for e in events if e.get("colloquio_id") == want), None)
            if want
            else None
        )
        quadro = (selected or {}).get("quadro") if selected else None
        seduta_row = None
    from application.smart.sedute_list_hydrate import paziente_ui_label

    return _render(
        request,
        "sedute.html",
        user=user,
        nav="sedute",
        paziente=paziente_ctx,
        timeline=timeline,
        selected=selected,
        quadro=quadro,
        seduta=seduta_row,
        paziente_id=(paziente_ctx or {}).get("id") if paziente_ctx else None,
        paziente_ui_label=paziente_ui_label(paziente_ctx),
        ok=request.query_params.get("ok"),
        error=request.query_params.get("error"),
    )


@router.get("/sedute/{colloquio_id}/profilo", response_class=HTMLResponse)
async def smart_profilo_gate(request: Request, user: SmartUser, colloquio_id: int):
    svc = _svc()
    try:
        gate = svc.get_profilo_gate(user, colloquio_id)
        paziente = svc.get_paziente(user, gate["paziente_id"])
    except SmartError as e:
        return RedirectResponse(
            f"/smart/pazienti?error={quote(e.message[:120])}",
            status_code=303,
        )
    if gate.get("ha_analisi"):
        return RedirectResponse(f"/smart/sedute/{colloquio_id}", status_code=303)
    err = request.query_params.get("error")
    riprendi_q = request.query_params.get("riprendi")
    token_fail_msgs = None
    try:
        from core.soap_token_fail_calm import smart_profilo_token_fail_ui

        token_fail_msgs = smart_profilo_token_fail_ui(
            error_text=err, riprendi_flag=riprendi_q
        )
    except Exception:
        token_fail_msgs = None
    # Calm stop: one warn banner in-page + matching CTA; no raw/err duplicate in base.
    return _render(
        request,
        "profilo.html",
        user=user,
        paziente=paziente,
        gate=gate,
        proposta=gate.get("proposta") or {},
        opzioni=gate.get("opzioni") or [],
        opzioni_sorgente=gate.get("opzioni_sorgente") or [],
        opzioni_profilo_resoconto=gate.get("opzioni_profilo_resoconto") or [],
        error=None if token_fail_msgs else err,
        token_fail_calm=bool(token_fail_msgs),
        token_fail_msgs=token_fail_msgs or {},
        **_dettatura_template_ctx(user),
    )


@router.post("/sedute/{colloquio_id}/profilo", response_class=HTMLResponse)
async def smart_profilo_conferma(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
    tipo: str = Form(...),
    solo_valutazione: Optional[str] = Form(None),
    sorgente_input: Optional[str] = Form(None),
    profilo_resoconto: Optional[str] = Form(None),
    note_operatore: Optional[str] = Form(""),
):
    svc = _svc()
    try:
        svc.conferma_profilo_e_analizza(
            user,
            colloquio_id,
            tipo=(tipo or "").strip(),
            solo_valutazione=bool(solo_valutazione),
            sorgente_input=(sorgente_input or "auto").strip(),
            profilo_resoconto=(profilo_resoconto or "auto").strip(),
            note_operatore=note_operatore if note_operatore is not None else "",
            force=False,
        )
        return RedirectResponse(f"/smart/sedute/{colloquio_id}?ok=1", status_code=303)
    except SmartError as e:
        from core.soap_token_fail_calm import (
            CODE_TOKEN_FAIL_CALM,
            QUERY_RIPRENDI,
            is_token_fail_calm_case,
        )

        if getattr(e, "code", None) == CODE_TOKEN_FAIL_CALM or is_token_fail_calm_case(
            e.message
        ):
            # Compact flag → gate shows calm banner + «Riprendi analisi» CTA.
            return RedirectResponse(
                f"/smart/sedute/{colloquio_id}/profilo?{QUERY_RIPRENDI}=1",
                status_code=303,
            )
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}/profilo?error={quote(e.message[:120])}",
            status_code=303,
        )


@router.get("/sedute/{colloquio_id}/pdf")
async def smart_seduta_pdf(request: Request, user: SmartUser, colloquio_id: int):
    from fastapi.responses import Response

    svc = _svc()
    try:
        pdf = svc.genera_pdf_soap(user, colloquio_id)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    filename = f"SOAP_seduta_{colloquio_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/sedute/{colloquio_id}/report.pdf")
async def smart_seduta_report_pdf(request: Request, user: SmartUser, colloquio_id: int):
    """PDF nota collega (handoff), non la SOAP completa."""
    from fastapi.responses import Response

    svc = _svc()
    try:
        pdf = svc.genera_pdf_report(user, colloquio_id)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    filename = f"Nota_collega_seduta_{colloquio_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/sedute/{colloquio_id}/relazione-clinica.pdf")
async def smart_seduta_relazione_clinica_pdf(
    request: Request, user: SmartUser, colloquio_id: int
):
    """PDF relazione clinica formale (assicurazioni, commissioni, usi ufficiali)."""
    from fastapi.responses import Response

    svc = _svc()
    try:
        pdf = svc.genera_pdf_relazione_clinica(user, colloquio_id)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    filename = f"Relazione_clinica_seduta_{colloquio_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/sedute/{colloquio_id}/medico-legale.pdf")
async def smart_seduta_medico_legale_pdf_redirect(colloquio_id: int):
    """Redirect retrocompatibile → relazione-clinica.pdf (bookmark vecchi)."""
    return RedirectResponse(
        f"/smart/sedute/{colloquio_id}/relazione-clinica.pdf",
        status_code=307,
    )


@router.get("/sedute/{colloquio_id}/report.txt")
async def smart_seduta_report_txt(request: Request, user: SmartUser, colloquio_id: int):
    """Testo breve da copiare/inviare a un collega."""
    from fastapi.responses import PlainTextResponse

    svc = _svc()
    try:
        text = svc.genera_nota_collega_testo(user, colloquio_id)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    return PlainTextResponse(
        text,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="Nota_collega_seduta_{colloquio_id}.txt"'
        },
    )


@router.get("/sedute/{colloquio_id}/relazione-clinica.txt")
async def smart_seduta_relazione_clinica_txt(
    request: Request, user: SmartUser, colloquio_id: int
):
    """Testo relazione clinica formale (assicurazioni, commissioni, usi ufficiali)."""
    from fastapi.responses import PlainTextResponse

    svc = _svc()
    try:
        text = svc.genera_nota_relazione_clinica_testo(user, colloquio_id)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    return PlainTextResponse(
        text,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'inline; filename="Relazione_clinica_seduta_{colloquio_id}.txt"'
            )
        },
    )


@router.get("/sedute/{colloquio_id}/medico-legale.txt")
async def smart_seduta_medico_legale_txt_redirect(colloquio_id: int):
    """Redirect retrocompatibile → relazione-clinica.txt (bookmark vecchi)."""
    return RedirectResponse(
        f"/smart/sedute/{colloquio_id}/relazione-clinica.txt",
        status_code=307,
    )


@router.post("/sedute/{colloquio_id}/verifica/ack", response_class=HTMLResponse)
async def smart_seduta_verifica_ack(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
    item_id: Optional[str] = Form(None),
    ack_all: Optional[str] = Form(None),
):
    """Conferma (ack) uno o tutti i punti verifica[] mostrati in seduta."""
    svc = _svc()
    try:
        svc.ack_verifica_items(
            user,
            colloquio_id,
            item_ids=[item_id] if (item_id or "").strip() else None,
            ack_all=str(ack_all or "").strip() in ("1", "true", "yes", "on"),
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(f"/smart/sedute/{colloquio_id}?ok=1", status_code=303)


@router.get("/sedute/{colloquio_id}/voce", response_class=HTMLResponse)
async def smart_voce_form(request: Request, user: SmartUser, colloquio_id: int):
    svc = _svc()
    try:
        seduta = svc.get_seduta(user, colloquio_id)
    except SmartError:
        return RedirectResponse("/smart/", status_code=303)
    if not seduta.get("analisi_soap"):
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote('Serve una SOAP prima di correggere.')}",
            status_code=303,
        )
    err = request.query_params.get("error")
    return _render(
        request,
        "voce_correzione.html",
        user=user,
        colloquio_id=colloquio_id,
        seduta=seduta,
        preview=None,
        correzione="",
        error=err,
    )


@router.post("/sedute/{colloquio_id}/voce", response_class=HTMLResponse)
async def smart_voce_propose(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
    correzione: str = Form(""),
):
    svc = _svc()
    try:
        preview = svc.proponi_correzione_vocale(user, colloquio_id, correzione)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}/voce?error={quote(e.message[:160])}",
            status_code=303,
        )
    return _render(
        request,
        "voce_correzione.html",
        user=user,
        colloquio_id=colloquio_id,
        seduta=svc.get_seduta(user, colloquio_id),
        preview=preview,
        correzione=correzione,
    )


@router.get("/sedute/{colloquio_id}", response_class=HTMLResponse)
async def smart_seduta(request: Request, user: SmartUser, colloquio_id: int):
    svc = _svc()
    try:
        seduta = svc.get_seduta(user, colloquio_id)
    except SmartError as e:
        return _render(
            request,
            "home.html",
            user=user,
            status_code=404,
            **_flash_err(e.message),
        )
    err = request.query_params.get("error")
    ok = request.query_params.get("ok")
    edit_mode = request.query_params.get("edit") in ("1", "true", "yes")
    soap = seduta.get("analisi_soap")
    timeline = svc.get_percorso_timeline(
        user,
        seduta.get("paziente_id"),
        current_colloquio_id=seduta.get("colloquio_id"),
    )
    # Prev/next con ?edit=1 se siamo in modifica report
    seduta_nav = None
    if isinstance(timeline, dict):
        try:
            from application.smart.percorso_timeline import build_seduta_neighbors

            seduta_nav = build_seduta_neighbors(
                timeline.get("events") or [],
                current_colloquio_id=seduta.get("colloquio_id"),
                edit_mode=edit_mode,
            )
            timeline = dict(timeline)
            timeline["seduta_nav"] = seduta_nav
        except Exception:
            seduta_nav = timeline.get("seduta_nav")
    paziente_label = None
    paziente_chrome_label = "Paziente"
    try:
        from application.smart.sedute_list_hydrate import paziente_ui_label as _paziente_ui_label

        pz = svc.get_paziente(user, seduta.get("paziente_id"))
        # Keep label out of Smart chrome; helper returns P-code only.
        paziente_label = None
        paziente_chrome_label = _paziente_ui_label(pz)
    except Exception:
        paziente_label = None
        paziente_chrome_label = "Paziente"
    ok_msg = None
    # ok=saved: niente banner sticky (chrome/debug). Il feedback resta inline
    # nella griglia codici / form; su mobile evita la barra full-width.
    if ok == "saved":
        ok_msg = None
    elif ok == "scheda":
        ok_msg = "Scheda aggiornata."
    elif ok and ok not in ("saved", "1"):
        ok_msg = ok
    elif ok:
        try:
            from core.colloquio_readiness import messaggio_ok_analisi_con_avvisi

            ok_msg = messaggio_ok_analisi_con_avvisi(seduta)
        except Exception:
            ok_msg = "Analisi completata. Quadro clinico e azioni sotto."
    empty_form = {k: "" for k in SMART_FIELD_KEYS}
    empty_form["yf_attivo"] = "0"
    empty_form["yf_livello"] = "nessuno"
    edit_form = None
    edit_red_flags = []
    soap_red_flags_detail = ""
    soap_red_flags_cards = []
    _codici_seduta = seduta.get("codici_icd") if isinstance(seduta, dict) else None
    if soap or _codici_seduta:
        quick_metrics = extract_smart_quick_metrics(
            soap or {},
            codici_icd=_codici_seduta,
        )
    else:
        quick_metrics = {
            "vas": None,
            "phs": None,
            "vas_label": "—",
            "phs_label": "—",
            "codes": [],
            "codes_count": 0,
            "rf_count": 0,
            "trajectory": [],
            "trajectory_has": False,
            "trajectory_n_p1": 0,
            "trajectory_n_p2": 0,
            "trajectory_n_ricorrenti": 0,
        }
    codes_edit = None
    try:
        from application.smart.codes_trajectory import attach_trajectory_to_quick_metrics

        if isinstance(soap, dict):
            codes_edit = soap.get("classificazione_icd")
            if not isinstance(codes_edit, list) or not codes_edit:
                ass = soap.get("assessment")
                if isinstance(ass, dict):
                    codes_edit = ass.get("codici")
        if not isinstance(codes_edit, list) or not codes_edit:
            codes_edit = _codici_seduta
        quick_metrics = attach_trajectory_to_quick_metrics(
            quick_metrics,
            (timeline or {}).get("codes_trajectory"),
            codes_for_edit=codes_edit if isinstance(codes_edit, list) else None,
        )
    except Exception:
        pass
    try:
        from application.smart.codes_grid_edit import (
            codici_a_righe_smart_edit,
            resolve_codes_for_smart,
        )

        _grid_src = resolve_codes_for_smart(
            soap or {}, codes_fallback=_codici_seduta
        )
        quick_metrics["grid_rows"] = codici_a_righe_smart_edit(_grid_src)
        quick_metrics["grid_count"] = len(quick_metrics["grid_rows"])
    except Exception:
        quick_metrics.setdefault("grid_rows", [])
        quick_metrics.setdefault("grid_count", 0)
    if soap:
        try:
            from core.red_flags_soap_text import (
                format_red_flags_for_soap,
                iter_red_flags_soap_cards,
            )

            soap_red_flags_cards = iter_red_flags_soap_cards(
                soap, include_rifiutati=False
            )
            soap_red_flags_detail = format_red_flags_for_soap(
                soap, include_rifiutati=False
            )
        except Exception:
            try:
                from application.smart.smart_report_fields import format_red_flags_for_soap

                soap_red_flags_detail = format_red_flags_for_soap(
                    soap, include_rifiutati=False
                )
            except Exception:
                soap_red_flags_detail = ""
            soap_red_flags_cards = []
    if edit_mode:
        if soap:
            edit_form = edit_form_from_soap(
                soap, data_colloquio=seduta.get("data_colloquio")
            )
            edit_red_flags = red_flags_edit_slots(soap)
            try:
                from application.smart.step4_scheda import get_smart_scheda

                scheda = get_smart_scheda(
                    soap, data_colloquio=seduta.get("data_colloquio")
                )
                edit_form["sc_quadro_clinico"] = str(scheda.get("quadro_clinico") or "")
                edit_form["sc_interpretazione"] = str(scheda.get("interpretazione") or "")
                edit_form["sc_piano"] = str(scheda.get("piano") or "")
            except Exception:
                edit_form.setdefault("sc_quadro_clinico", "")
                edit_form.setdefault("sc_interpretazione", "")
                edit_form.setdefault("sc_piano", "")
        else:
            edit_form = empty_form
            edit_form["sc_quadro_clinico"] = ""
            edit_form["sc_interpretazione"] = ""
            edit_form["sc_piano"] = ""
            edit_red_flags = red_flags_edit_slots({})
    return _render(
        request,
        "seduta.html",
        user=user,
        seduta=seduta,
        paziente_label=paziente_label,
        paziente_ui_label=paziente_chrome_label,
        quadro=build_quadro_operativo(
            soap,
            profilo=seduta.get("profilo"),
            data_colloquio=seduta.get("data_colloquio"),
        ),
        soap_sections=_soap_sections(soap),
        soap_red_flags_detail=soap_red_flags_detail,
        soap_red_flags_cards=soap_red_flags_cards,
        timeline=timeline,
        seduta_nav=seduta_nav,
        edit_mode=edit_mode,
        edit_form=edit_form,
        edit_red_flags=edit_red_flags,
        rf_stato_opts=RF_STATO_OPTS,
        rf_grav_opts=RF_GRAV_OPTS,
        quick_metrics=quick_metrics,
        error=err,
        ok=ok_msg,
    )


@router.post("/sedute/{colloquio_id}/analisi/elimina", response_class=HTMLResponse)
async def smart_seduta_elimina_analisi(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
    analisi_id: Optional[int] = Form(None),
    next: Optional[str] = Form(None),
):
    """Elimina l'analisi SOAP della seduta (stesso backend di Clinica)."""
    svc = _svc()
    try:
        info = svc.elimina_analisi_seduta(
            user,
            colloquio_id,
            analisi_id=analisi_id,
        )
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:160])}",
            status_code=303,
        )
    pid = quote(str(info.get("paziente_id") or ""))
    if info.get("remaining_count", 0) > 0:
        ok_msg = quote("Analisi eliminata. Resta visibile l'analisi precedente della seduta.")
    else:
        ok_msg = quote(
            "Analisi eliminata. La seduta è di nuovo in attesa: apri «Conferma profilo e analizza» "
            "(o Riprendi) per aggiungere note operatore e rianalizzare."
        )
    dest = (next or "").strip()
    # Solo redirect interni Smart (anti open-redirect).
    if dest.startswith("/smart/") and "://" not in dest and "\n" not in dest and "\r" not in dest:
        sep = "&" if "?" in dest else "?"
        return RedirectResponse(f"{dest}{sep}ok={ok_msg}", status_code=303)
    return RedirectResponse(
        f"/smart/sedute/{colloquio_id}?ok={ok_msg}&paziente_id={pid}",
        status_code=303,
    )


@router.post("/sedute/{colloquio_id}/scheda/rigenera", response_class=HTMLResponse)
async def smart_seduta_scheda_rigenera(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
):
    """Step 4 on-demand: reinterpretazione SOAP → scheda Smart."""
    svc = _svc()
    try:
        svc.rigenera_scheda_smart(user, colloquio_id, use_llm=True)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    return RedirectResponse(f"/smart/sedute/{colloquio_id}?ok=scheda", status_code=303)


@router.post("/sedute/{colloquio_id}/quick", response_class=HTMLResponse)
async def smart_seduta_quick_edit(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
):
    """Uso rapido: aggiorna solo VAS / PHS / VAS codici / red flags."""
    svc = _svc()
    form_data = await request.form()
    form: Dict[str, Any] = {"quick_edit": str(form_data.get("quick_edit") or "metrics")}
    for k in ("qe_vas", "qe_phs"):
        if k in form_data:
            form[k] = str(form_data.get(k) or "")
    for key in form_data.keys():
        sk = str(key)
        if (
            sk.startswith("qe_cod_vas_")
            or sk.startswith("qe_traj_vas_")
            or sk.startswith("rf_")
        ):
            form[sk] = str(form_data.get(key) or "")
    next_q = str(form_data.get("next") or "").strip()
    try:
        svc.update_smart_quick(user, colloquio_id, form)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:120])}",
            status_code=303,
        )
    if next_q.startswith("/smart/") and "://" not in next_q:
        return RedirectResponse(next_q, status_code=303)
    dest = f"/smart/sedute/{colloquio_id}"
    if form.get("quick_edit") == "rf":
        dest += "?edit=1#rf-section"
    return RedirectResponse(dest, status_code=303)


@router.get("/sedute/{colloquio_id}/codici/who-search")
async def smart_seduta_codici_who_search(
    user: SmartUser,
    colloquio_id: int,
    q: str = Query("", min_length=0, max_length=200),
    limit: int = Query(20, ge=1, le=40),
):
    """Ricerca WHO ICD/ICF per popover griglia Smart (stesso backend Clinica)."""
    svc = _svc()
    try:
        data = svc.search_who_codes_smart(user, colloquio_id, q, limit=limit)
    except SmartError as e:
        return JSONResponse(
            {"ok": False, "error": e.message, "results": []},
            status_code=int(getattr(e, "status_code", None) or 400),
        )
    return JSONResponse(data)


@router.post("/sedute/{colloquio_id}/codici/griglia")
async def smart_seduta_codici_griglia(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
):
    """Batch save griglia Codici Smart (JSON fetch o form). Ancora #smart-codes."""
    svc = _svc()
    wants_json = False
    integra = False
    rows: Any = []
    try:
        ctype = (request.headers.get("content-type") or "").lower()
        accept = (request.headers.get("accept") or "").lower()
        wants_json = "application/json" in ctype or "application/json" in accept
        if "application/json" in ctype:
            body = await request.json()
            if not isinstance(body, dict):
                body = {}
            rows = body.get("rows") or []
            integra = bool(body.get("integra_da_s") or body.get("integra"))
            wants_json = True
        else:
            form_data = await request.form()
            form: Dict[str, Any] = {}
            for key in form_data.keys():
                form[str(key)] = str(form_data.get(key) or "")
            integra = str(form.get("integra_da_s") or "").strip().lower() in (
                "1",
                "true",
                "on",
                "yes",
            )
            rows = form
    except Exception as e:
        if wants_json:
            return JSONResponse(
                {"ok": False, "error": f"Payload non valido: {e}"},
                status_code=400,
            )
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote('Payload griglia non valido')}",
            status_code=303,
        )

    try:
        result = svc.update_smart_codes_grid(
            user,
            colloquio_id,
            [] if integra else rows,
            integra_da_s=integra,
        )
    except SmartError as e:
        if wants_json:
            return JSONResponse(
                {"ok": False, "error": e.message},
                status_code=int(getattr(e, "status_code", None) or 400),
            )
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?error={quote(e.message[:160])}#smart-codes",
            status_code=303,
        )

    if wants_json:
        n_codes = int(result.get("codes_count") or 0)
        return JSONResponse(
            {
                "ok": True,
                "changed": bool(result.get("changed")),
                "codes_count": n_codes,
                "grid_count": n_codes,
                "rows": result.get("rows") or [],
            }
        )
    return RedirectResponse(
        f"/smart/sedute/{colloquio_id}#smart-codes",
        status_code=303,
    )


@router.post("/sedute/{colloquio_id}/report", response_class=HTMLResponse)
async def smart_seduta_report_save(
    request: Request,
    user: SmartUser,
    colloquio_id: int,
):
    svc = _svc()
    form_data = await request.form()
    form: Dict[str, Any] = {}
    for k in SMART_FIELD_KEYS:
        form[k] = str(form_data.get(k) or "")
    for k in SC_FIELD_KEYS:
        form[k] = str(form_data.get(k) or "")
    for i in range(RF_EDIT_SLOTS + 4):
        for prefix in ("rf_stato_", "rf_cat_", "rf_kw_", "rf_grav_"):
            key = f"{prefix}{i}"
            if key in form_data:
                form[key] = str(form_data.get(key) or "")
    try:
        svc.update_smart_report(user, colloquio_id, form)
    except SmartError as e:
        return RedirectResponse(
            f"/smart/sedute/{colloquio_id}?edit=1&error={quote(e.message[:120])}",
            status_code=303,
        )
    # Nessun ?ok=saved: evita banner sticky «Report aggiornato… (anche Clinica)».
    return RedirectResponse(f"/smart/sedute/{colloquio_id}", status_code=303)


@router.post("/prosa/ripara")
async def smart_prosa_ripara(request: Request, user: SmartUser):
    """Autocorrezione punteggiatura/refusi dopo dettatura (sintesi e prosa libera)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    testo = str((body or {}).get("testo") or "")
    if len(testo.strip()) < 8:
        return JSONResponse({"ok": False, "error": "Testo troppo corto.", "testo": testo})
    from application.smart.ripara_dettatura import ripara_prosa_dettatura_con_diff

    out, changed = ripara_prosa_dettatura_con_diff(testo)
    return JSONResponse({"ok": True, "testo": out, "changed": changed})


@router.post("/sedute/{colloquio_id}/analizza", response_class=HTMLResponse)
async def smart_seduta_analizza(request: Request, user: SmartUser, colloquio_id: int):
    # Sempre via conferma profilo (allineato a Clinica)
    return RedirectResponse(f"/smart/sedute/{colloquio_id}/profilo", status_code=303)


# silence unused
_ = require_smart_user
_ = COOKIE_NAME
