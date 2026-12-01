"""Registrazione automatica della scheda Lovelace inclusa nell'integrazione."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

FRONTEND_URL = f"/{DOMAIN}"
FRONTEND_MODULE = f"{FRONTEND_URL}/prezzi-carburante-card.js"
# Risorsa creata a mano nelle versioni precedenti (file copiato in www/).
LEGACY_RESOURCE = "/local/prezzi-carburante-card.js"
_FRONTEND_DIR = Path(__file__).parent / "frontend"


async def async_register_frontend(hass: HomeAssistant, version: str) -> None:
    """Serve la scheda dall'integrazione e la carica in tutte le dashboard."""
    if hass.data.get(f"{DOMAIN}_frontend_registered"):
        return
    hass.data[f"{DOMAIN}_frontend_registered"] = True
    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(FRONTEND_URL, str(_FRONTEND_DIR), False)]
        )
    except RuntimeError:
        _LOGGER.debug("Percorso frontend %s già registrato", FRONTEND_URL)
    add_extra_js_url(hass, f"{FRONTEND_MODULE}?v={version}")
    await _async_remove_legacy_resource(hass)


async def _async_remove_legacy_resource(hass: HomeAssistant) -> None:
    """Rimuove la vecchia risorsa /local/..., ora sostituita dall'integrazione."""
    lovelace = hass.data.get("lovelace")
    resources = (
        lovelace.get("resources")
        if isinstance(lovelace, dict)
        else getattr(lovelace, "resources", None)
    )
    if resources is None or not hasattr(resources, "async_delete_item"):
        return  # dashboard in modalità YAML: nulla da migrare
    try:
        if not getattr(resources, "loaded", True) and hasattr(resources, "async_load"):
            await resources.async_load()
        for item in list(resources.async_items()):
            if str(item.get("url", "")).split("?", 1)[0] == LEGACY_RESOURCE:
                await resources.async_delete_item(item["id"])
                _LOGGER.info("Rimossa la risorsa Lovelace legacy %s", LEGACY_RESOURCE)
    except Exception:  # noqa: BLE001 - la migrazione non deve bloccare il setup
        _LOGGER.debug("Migrazione della risorsa legacy non riuscita", exc_info=True)
