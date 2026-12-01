"""URL base per l'app Anagrafica (istanza Streamlit separata dalla Clinica)."""


def anagrafica_app_base_url() -> str:
    """Restituisce l'URL base normalizzato (evita accidentalmente la porta clinica 8501)."""
    from core.config import Config

    base = (Config.ANAGRAFICA_APP_URL or "").strip().rstrip("/")
    if not base:
        base = "http://localhost:8502"
    if ":8501" in base:
        base = base.replace(":8501", ":8502").rstrip("/")
    return base
