"""Lettura stato ultimo controllo repository offsite (file JSON scritto dal cron sulla VPS)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from core.config import Config

logger = logging.getLogger(__name__)

STATUS_FILENAME = "offsite_repo_check_status.json"


def status_file_path() -> Path:
    """
    Path del file di stato. Se è impostata la variabile d'ambiente OFFSITE_CHECK_STATUS_JSON
    (stesso nome usato dallo script bash sul cron), ha priorità — così cron e app leggono lo stesso file
    anche con deploy in directory non standard.
    """
    override = (os.environ.get("OFFSITE_CHECK_STATUS_JSON") or "").strip()
    if override:
        return Path(override)
    return Path(Config.DB_PATH).parent / STATUS_FILENAME


def read_offsite_repo_check_status() -> dict[str, Any] | None:
    """
    Ritorna il dict salvato dallo script VPS o None se assente/non leggibile.
    Chiavi attese: timestamp, ok, exit_code, repo_dir, bad_files, error.
    """
    p = status_file_path()
    if not p.is_file():
        return None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        return data
    except (OSError, json.JSONDecodeError) as e:
        logger.debug("offsite check status non leggibile: %s", e)
        return None


def is_offsite_check_failing(status: dict[str, Any] | None) -> bool:
    if not status:
        return False
    return status.get("ok") is False
