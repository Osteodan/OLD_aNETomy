"""
Piani commerciali e mappa entitlements (contratto UI Streamlit + API FastAPI).

Piani marketing (flag attivabile per utente / env):
  - base      → anagrafica light + clinica quotidiana
  - studio    → Base + gestione amministrativa Anagrafica (Fatturazione / TS / FSE / portale)
  - completa  → Studio + moduli clinici avanzati / ricerca / strumenti admin avanzati

Alias legacy (DB / env / secrets): clinic→studio, clinic_plus|enterprise|premium→completa.

Risoluzione tier (primo match vince):
  1. ANETOMY_PRODUCT_TIER
  2. Streamlit secrets product.tier | product.default_tier
  3. user.product_tier (sessione / DB)
  4. Legacy: piano_abbonamento + FeatureFlags.has_premium_access

Le chiavi entitlement sono stabili per marketing e ``GET /api/v1/me/entitlements``.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

# Ordine crescente di completezza commerciale
TIER_ORDER: Tuple[str, ...] = ("base", "studio", "completa")

COMMERCIAL_LABELS: Dict[str, str] = {
    "base": "Base",
    "studio": "Studio",
    "completa": "Completa",
}

# Canoni indicativi €/mese (IVA esclusa) — riferimento listino interno, pagamento offline.
# Allineati a fascia competitor IT 2026 (gestionali fisio ~12–40€ entry/mid; studio/team ~80€).
TIER_MONTHLY_EUR: Dict[str, int] = {
    "base": 20,       # clinica quotidiana + anagrafica light
    "studio": 45,     # + Fatturazione / Sistema TS / FSE / portale
    "completa": 70,   # + moduli ricerca / strumentali / admin avanzati
}

# Nomi storici / marketing → piano canonico
TIER_ALIASES: Dict[str, str] = {
    "base": "base",
    "starter": "base",
    "basic": "base",
    "free": "base",
    "studio": "studio",
    "clinic": "studio",
    "professional": "studio",
    "pro": "studio",
    "standard": "studio",
    "completa": "completa",
    "clinic_plus": "completa",
    "clinic+": "completa",
    "premium_plus": "completa",
    "premium": "completa",
    "enterprise": "completa",
    "ent": "completa",
    "full": "completa",
}

# --- Catalogo add-on (marketing): 3 strumentali + 4 clinici ---
ADDON_STRUMENTALI: Tuple[str, ...] = (
    "addon.strumentale.postura",
    "addon.strumentale.hrv",
    "addon.strumentale.analisi_network",
)
ADDON_CLINICI: Tuple[str, ...] = (
    "addon.clinico.vitali",
    "addon.clinico.ematologici",
    "addon.clinico.radiologici",
    "addon.clinico.complessita_plus",
)
ADDON_MARKETING_KEYS: Tuple[str, ...] = ADDON_STRUMENTALI + ADDON_CLINICI

ANALISI_NETWORK_ENTITLEMENTS: Tuple[str, ...] = (
    "app.clinica.dashboard.ptf_rete",
    "app.clinica.dashboard.myoton",
    "app.clinica.dashboard.tart_ds_tp",
    "app.clinica.dashboard.acquisizione_nodi",
)

ADDON_TO_ENTITLEMENTS: Dict[str, Tuple[str, ...]] = {
    "addon.strumentale.postura": ("app.clinica.dashboard.stabilometria",),
    "addon.strumentale.hrv": ("app.clinica.dashboard.hrv",),
    "addon.strumentale.analisi_network": ANALISI_NETWORK_ENTITLEMENTS,
    "addon.clinico.vitali": ("app.clinica.dashboard.metriche_vitali",),
    "addon.clinico.ematologici": ("app.clinica.dashboard.laboratorio",),
    "addon.clinico.radiologici": ("app.clinica.dashboard.referti_media",),
    "addon.clinico.complessita_plus": ("app.clinica.dashboard.complessita_score",),
}

ADDON_SLOT_PACK_SIZES: Tuple[int, ...] = (2, 4, 6, 7)

_ENTITLEMENT_TO_ADDONS: Dict[str, Tuple[str, ...]] = {}
for _addon, _keys in ADDON_TO_ENTITLEMENTS.items():
    for _ek in _keys:
        prev = _ENTITLEMENT_TO_ADDONS.get(_ek, ())
        _ENTITLEMENT_TO_ADDONS[_ek] = prev + (_addon,)

# Minimum tier richiesto per ogni capability
ENTITLEMENT_MIN_TIER: Dict[str, str] = {
    # --- Clinica Base (quotidiana) ---
    "app.clinica.login": "base",
    "app.clinica.home": "base",
    "app.clinica.pazienti.search": "base",
    "app.clinica.pazienti.create": "base",
    "app.clinica.pazienti.mine": "base",
    "app.clinica.colloquio.unified": "base",
    "app.clinica.dashboard.core": "base",
    "app.clinica.dashboard.soap": "base",
    "app.clinica.dashboard.analisi_list": "base",
    "app.clinica.dashboard.timeline": "base",
    "app.clinica.dashboard.codici_osics": "base",
    "app.clinica.dashboard.scale_valutazione": "base",
    "app.clinica.dashboard.prescrizione": "base",
    "app.clinica.admin.users": "base",
    "app.clinica.admin.backup": "base",
    # --- Clinica Completa (ricerca / strumentali) ---
    "app.clinica.dashboard.hrv": "completa",
    "app.clinica.dashboard.myoton": "completa",
    "app.clinica.dashboard.ptf_rete": "completa",
    "app.clinica.dashboard.tart_ds_tp": "completa",
    "app.clinica.dashboard.acquisizione_nodi": "completa",
    "app.clinica.dashboard.stabilometria": "completa",
    "app.clinica.dashboard.referti_media": "completa",
    "app.clinica.dashboard.laboratorio": "completa",
    "app.clinica.dashboard.metriche_vitali": "completa",
    "app.clinica.dashboard.complessita_score": "completa",
    "app.clinica.dashboard.condivisione": "completa",
    "app.clinica.dashboard.blocco_strumentali": "completa",
    "app.clinica.dashboard.blocco_clinici_avanzati": "completa",
    "app.clinica.admin.learning": "completa",
    "app.clinica.admin.compliance": "completa",
    "app.clinica.admin.phases": "completa",
    "app.clinica.admin.statistics": "completa",
    # --- Anagrafica ---
    "app.anagrafica.core": "base",
    "app.anagrafica.admin": "studio",
    "app.anagrafica.fse": "studio",
    "app.anagrafica.billing": "studio",
    "app.anagrafica.ts": "studio",
    "app.anagrafica.portale_paziente": "studio",
    # --- Integrazioni ---
    "integration.gemini.audit_stats": "completa",
    "integration.ts_xml_advanced": "studio",
}

# Label menu → entitlement (Clinica sidebar / strumenti)
CLINICA_MENU_ENTITLEMENTS: Dict[str, str] = {
    "👥 I Miei Pazienti": "app.clinica.pazienti.mine",
    "🔍 Cerca Paziente": "app.clinica.pazienti.search",
    "👥 Gestione Utenti": "app.clinica.admin.users",
    "👤 Il Mio Profilo": "app.clinica.admin.users",
    "🛡️ Dashboard Compliance": "app.clinica.admin.compliance",
    "🔬 Gestione Fasi": "app.clinica.admin.phases",
    "Statistiche": "app.clinica.admin.statistics",
    "💾 Backup": "app.clinica.admin.backup",
    "📚 Gestione Apprendimenti": "app.clinica.admin.learning",
}

# Label menu → entitlement (Anagrafica sidebar)
ANAGRAFICA_MENU_ENTITLEMENTS: Dict[str, str] = {
    "🏠 Home": "app.anagrafica.core",
    "👤 Elenco pazienti": "app.anagrafica.core",
    "👥 Elenco pazienti": "app.anagrafica.core",
    "➕ Nuovo paziente": "app.anagrafica.core",
    "📅 Agenda": "app.anagrafica.core",
    "📤 Sistema FSE": "app.anagrafica.fse",
    "💶 Fatturazione": "app.anagrafica.billing",
    "📡 Sistema TS": "app.anagrafica.ts",
}

# Tile dashboard paziente → entitlement
DASHBOARD_TILE_ENTITLEMENTS: Dict[str, str] = {
    "timeline": "app.clinica.dashboard.timeline",
    "tutte_analisi": "app.clinica.dashboard.analisi_list",
    "codici_vas": "app.clinica.dashboard.codici_osics",
    "soap": "app.clinica.dashboard.soap",
    "condividi": "app.clinica.dashboard.condivisione",
    "hrv": "app.clinica.dashboard.hrv",
    "posturale": "app.clinica.dashboard.stabilometria",
    "nodi": "app.clinica.dashboard.acquisizione_nodi",
    "ptf": "app.clinica.dashboard.ptf_rete",
    "myoton": "app.clinica.dashboard.myoton",
    "metriche": "app.clinica.dashboard.metriche_vitali",
    "ematochimici": "app.clinica.dashboard.laboratorio",
    "scale": "app.clinica.dashboard.scale_valutazione",
    "referti": "app.clinica.dashboard.referti_media",
    "score": "app.clinica.dashboard.complessita_score",
}

_TIER_RANK: Dict[str, int] = {t: i for i, t in enumerate(TIER_ORDER)}


def tier_rank(tier: Optional[str]) -> int:
    return _TIER_RANK.get(normalize_tier(tier), 0)


def normalize_tier(tier: Optional[str]) -> str:
    if not tier:
        return "base"
    key = str(tier).lower().strip()
    return TIER_ALIASES.get(key, "base" if key not in _TIER_RANK else key)


def commercial_label(tier: Optional[str]) -> str:
    return COMMERCIAL_LABELS.get(normalize_tier(tier), "Base")


def commercial_price_eur(tier: Optional[str]) -> int:
    """Canone mensile listino (€, IVA esclusa) per piano."""
    return int(TIER_MONTHLY_EUR.get(normalize_tier(tier), TIER_MONTHLY_EUR["base"]))


def commercial_plan_option_label(tier: Optional[str]) -> str:
    """Etichetta selectbox: «Studio — 45 €/mese»."""
    t = normalize_tier(tier)
    return f"{COMMERCIAL_LABELS.get(t, t)} — {commercial_price_eur(t)} €/mese"


def unlock_bullets_between(from_tier: Optional[str], to_tier: Optional[str]) -> List[str]:
    """Cosa si sblocca passando da from_tier a to_tier (solo delta positivo)."""
    da, a = normalize_tier(from_tier), normalize_tier(to_tier)
    if tier_rank(a) <= tier_rank(da):
        return []
    bullets: List[str] = []
    if tier_rank(da) < tier_rank("studio") <= tier_rank(a):
        bullets.append("Fatturazione, Sistema TS, Sistema FSE, portale paziente")
    if tier_rank(da) < tier_rank("completa") <= tier_rank(a):
        bullets.append("Moduli ricerca / strumentali (HRV, postura, …) e strumenti AI avanzati")
    return bullets


def motivi_cambio_piano(from_tier: Optional[str], to_tier: Optional[str]) -> List[str]:
    """
    Motivi coerenti con il piano richiesto (solo ciò che il nuovo piano sblocca,
    o ciò che si rinuncia in caso di downgrade).
    """
    da, a = normalize_tier(from_tier), normalize_tier(to_tier)
    r_da, r_a = tier_rank(da), tier_rank(a)
    if r_a == r_da:
        return []
    if r_a > r_da:
        opts: List[str] = []
        # Solo se Studio (o superiore) sblocca admin anagrafica rispetto al piano attuale
        if r_da < tier_rank("studio") <= r_a:
            opts.append("Mi servono Fatturazione / TS / FSE")
            opts.append("Mi serve il portale paziente")
        # Solo se Completa sblocca ricerca rispetto al piano attuale
        if r_da < tier_rank("completa") <= r_a:
            opts.append("Mi servono moduli ricerca / strumentali")
            opts.append("Mi servono apprendimenti AI / strumenti ricerca")
        opts.append("Sto ampliando lo studio")
        opts.append("Altro")
        return opts
    # Downgrade: motivazioni legate a ciò che si lascia
    opts = [
        "Uso meno la piattaforma / meno pazienti",
        "Costo eccessivo rispetto all’utilizzo",
    ]
    if r_da >= tier_rank("completa") and r_a < tier_rank("completa"):
        opts.insert(0, "Non uso moduli ricerca / strumentali")
    if r_da >= tier_rank("studio") and r_a < tier_rank("studio"):
        opts.insert(0, "Non uso Fatturazione / TS / FSE")
    opts.append("Altro")
    return opts


def entitlement_min_rank(entitlement_key: str) -> int:
    min_tier = ENTITLEMENT_MIN_TIER.get(entitlement_key, "base")
    return tier_rank(min_tier)


def can_access_entitlement(effective_tier: str, entitlement_key: str) -> bool:
    """True se il tier effettivo copre il minimo richiesto per l'entitlement."""
    return tier_rank(effective_tier) >= entitlement_min_rank(entitlement_key)


def addons_for_entitlement(entitlement_key: str) -> Tuple[str, ...]:
    return _ENTITLEMENT_TO_ADDONS.get(entitlement_key, ())


def entitlement_unlocked_by_addons(entitlement_key: str, licensed_addons: Optional[Set[str]]) -> bool:
    if not licensed_addons:
        return False
    for a in addons_for_entitlement(entitlement_key):
        if a in licensed_addons:
            return True
    return False


def can_access_entitlement_or_addon(
    effective_tier: str,
    entitlement_key: str,
    licensed_addons: Optional[Set[str]] = None,
) -> bool:
    if can_access_entitlement(effective_tier, entitlement_key):
        return True
    return entitlement_unlocked_by_addons(entitlement_key, licensed_addons)


def validate_addon_pack_selection(
    selected_addons: Iterable[str],
    pack_size: int,
) -> Tuple[bool, str]:
    sel = {str(x).strip() for x in selected_addons if str(x).strip()}
    if pack_size not in ADDON_SLOT_PACK_SIZES:
        return False, f"pack_size deve essere uno di {ADDON_SLOT_PACK_SIZES}"
    unknown = sel - set(ADDON_MARKETING_KEYS)
    if unknown:
        return False, f"add-on non nel catalogo: {sorted(unknown)}"
    if len(sel) != pack_size:
        return False, f"attesi esattamente {pack_size} add-on, selezionati {len(sel)}"
    return True, ""


def entitlements_unlocked_by_addon_set(licensed_addons: Optional[Set[str]]) -> Set[str]:
    if not licensed_addons:
        return set()
    out: Set[str] = set()
    for a in licensed_addons:
        out.update(ADDON_TO_ENTITLEMENTS.get(a, ()))
    return out


def entitlements_for_tier(tier: str) -> Set[str]:
    t = normalize_tier(tier)
    r = tier_rank(t)
    return {k for k in ENTITLEMENT_MIN_TIER if r >= entitlement_min_rank(k)}


def tier_matrix_rows() -> List[Tuple[str, str]]:
    rows = [(k, ENTITLEMENT_MIN_TIER[k]) for k in sorted(ENTITLEMENT_MIN_TIER)]
    rows.sort(key=lambda x: (tier_rank(x[1]), x[0]))
    return rows


def plan_summary() -> List[Dict[str, Any]]:
    """Brochure / API: descrizione sintetica dei 3 piani."""
    return [
        {
            "tier": "base",
            "label": "Base",
            "anagrafica": "light",
            "clinica": "base",
            "includes": sorted(entitlements_for_tier("base")),
        },
        {
            "tier": "studio",
            "label": "Studio",
            "anagrafica": "admin",
            "clinica": "base",
            "includes": sorted(entitlements_for_tier("studio")),
        },
        {
            "tier": "completa",
            "label": "Completa",
            "anagrafica": "admin",
            "clinica": "full",
            "includes": sorted(entitlements_for_tier("completa")),
        },
    ]


def resolve_effective_tier(
    *,
    user_id: Optional[int] = None,
    user_dict: Optional[Mapping[str, Any]] = None,
) -> str:
    """
    Determina il piano attivo.

    Priorità:
      1. ``product_tier`` persistito su DB per ``user_id`` (fonte di verità licenza)
      2. ``product_tier`` in user_dict (sessione), se DB non impostato
      3. ``ANETOMY_PRODUCT_TIER`` (default installazione / demo)
      4. Streamlit secrets ``product.tier``
      5. Legacy ``piano_abbonamento`` / grandfather Completa
    """
    db_tier = _read_product_tier_from_db(user_id)
    if db_tier:
        return normalize_tier(db_tier)

    if user_dict:
        explicit = (
            user_dict.get("product_tier")
            or user_dict.get("productTier")
            or ""
        )
        if str(explicit).strip():
            return normalize_tier(str(explicit))

    env = (os.getenv("ANETOMY_PRODUCT_TIER") or "").strip().lower()
    if env:
        return normalize_tier(env)

    secrets_tier = _read_tier_from_streamlit_secrets()
    if secrets_tier:
        return secrets_tier

    piano = None
    if user_dict:
        piano = user_dict.get("piano_abbonamento")

    has_premium = False
    if user_id is not None:
        try:
            from core.feature_flags import FeatureFlags

            has_premium = bool(FeatureFlags.has_premium_access(user_id))
        except Exception:
            has_premium = False

    return _tier_from_legacy_piano(piano, has_premium)


def _read_product_tier_from_db(user_id: Optional[int]) -> Optional[str]:
    if user_id is None:
        return None
    try:
        from core.config import Config
        from core.database import DatabaseManager

        db = DatabaseManager(Config.DB_PATH)
        with db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT product_tier FROM utenti WHERE id = ?", (int(user_id),))
            except Exception:
                return None
            row = cursor.fetchone()
            if not row:
                return None
            raw = row["product_tier"] if hasattr(row, "keys") else row[0]
            if raw is None:
                return None
            s = str(raw).strip()
            return s or None
    except Exception:
        return None


def entitlements_payload_for_user(
    *,
    user_id: Optional[int] = None,
    user_dict: Optional[Mapping[str, Any]] = None,
    licensed_addons: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Payload JSON-ready per sessione Streamlit e ``GET /api/v1/me/entitlements``."""
    tier = resolve_effective_tier(user_id=user_id, user_dict=user_dict)
    addons = {str(a).strip() for a in (licensed_addons or []) if str(a).strip()}
    unlocked = set(entitlements_for_tier(tier))
    unlocked |= entitlements_unlocked_by_addon_set(addons)
    return {
        "product_tier": tier,
        "product_tier_label": commercial_label(tier),
        "tiers": list(TIER_ORDER),
        "licensed_addons": sorted(addons),
        "entitlements": sorted(unlocked),
        "plans": [
            {"tier": p["tier"], "label": p["label"], "anagrafica": p["anagrafica"], "clinica": p["clinica"]}
            for p in plan_summary()
        ],
    }


def _read_tier_from_streamlit_secrets() -> Optional[str]:
    try:
        import streamlit as st

        if not hasattr(st, "secrets") or st.secrets is None:
            return None
        prod = st.secrets.get("product")
        if isinstance(prod, dict):
            raw = (prod.get("tier") or prod.get("default_tier") or "").strip().lower()
            if raw:
                return normalize_tier(raw)
    except (AttributeError, KeyError, FileNotFoundError, RuntimeError, TypeError):
        pass
    return None


def _tier_from_legacy_piano(piano: Optional[str], has_premium: bool) -> str:
    """
    Fallback se ``product_tier`` non è impostato.
    ``free``/vuoto → Completa (grandfathering installazioni esistenti).
    """
    p = (str(piano) if piano is not None else "").lower().strip()
    if not p or p in ("free", "basic", "starter"):
        return "completa"
    if has_premium and p == "premium":
        return "completa"
    return normalize_tier(p)


def filter_menu_labels(
    effective_tier: str,
    items: Iterable[Tuple[str, str]],
    label_to_entitlement: Mapping[str, str],
    licensed_addons: Optional[Set[str]] = None,
) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for label, page_id in items:
        key = label_to_entitlement.get(label)
        if key is None:
            out.append((label, page_id))
            continue
        if can_access_entitlement_or_addon(effective_tier, key, licensed_addons):
            out.append((label, page_id))
    return out
