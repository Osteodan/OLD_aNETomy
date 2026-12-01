from __future__ import annotations


def ymd_or_none(val) -> str | None:
    """Ritorna `YYYY-MM-DD` (primi 10 char) o None."""
    if not val:
        return None
    s = str(val)
    if not s:
        return None
    return s[:10] if len(s) >= 10 else s


def ymd_or_default(val, default: str) -> str:
    """Come `ymd_or_none`, ma con default esplicito."""
    out = ymd_or_none(val)
    return out if out else default


def ymd_to_ddmmyyyy(val, default: str = "—") -> str:
    """Converte `YYYY-MM-DD` → `DD/MM/YYYY` con fallback."""
    ymd = ymd_or_none(val)
    if not ymd:
        return default
    parts = str(ymd)[:10].split("-")
    if len(parts) == 3:
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return str(ymd)[:10]

