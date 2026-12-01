"""Prezzi Carburante integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .frontend import async_register_frontend
from .api import PrezziCarburanteApi, PrezziCarburanteApiError
from .const import (
    CONF_API_URL,
    CONF_FUEL,
    CONF_LOCATION_ENTITY,
    CONF_RADIUS,
    CONF_RESULTS,
    CONF_REFRESH_INTERVAL,
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DEFAULT_API_URL,
    DEFAULT_RADIUS,
    DEFAULT_RESULTS,
    DOMAIN,
    PLATFORMS,
    SERVICE_SEARCH_NEARBY,
    VERSION,
)

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up services when the first entry is loaded."""
    hass.data.setdefault(DOMAIN, {})

    async def search_nearby(call: ServiceCall) -> dict:
        entry = next(iter(hass.config_entries.async_entries(DOMAIN)), None)
        if entry is None:
            raise HomeAssistantError("Integrazione Prezzi Carburante non configurata")
        options = entry.options
        entity_id = call.data.get(CONF_LOCATION_ENTITY, options.get(CONF_LOCATION_ENTITY))
        state = hass.states.get(entity_id) if entity_id else None
        if state is None:
            raise HomeAssistantError("Entità di posizione non disponibile")
        try:
            latitude = float(state.attributes["latitude"])
            longitude = float(state.attributes["longitude"])
        except (KeyError, TypeError, ValueError) as err:
            raise HomeAssistantError(
                "L'entità scelta non espone latitude e longitude"
            ) from err

        fuel = call.data.get(CONF_FUEL, options.get(CONF_FUEL, "benzina"))
        radius = float(call.data.get(CONF_RADIUS, options.get(CONF_RADIUS, DEFAULT_RADIUS)))
        count = int(call.data.get(CONF_RESULTS, options.get(CONF_RESULTS, DEFAULT_RESULTS)))
        client = PrezziCarburanteApi(
            async_get_clientsession(hass), entry.data.get(CONF_API_URL, DEFAULT_API_URL)
        )
        try:
            stations = await client.search(latitude, longitude, fuel, radius, count)
        except PrezziCarburanteApiError as err:
            raise HomeAssistantError(str(err)) from err
        result = {"stations": stations, "fuel": fuel, "latitude": latitude,
                  "longitude": longitude}
        hass.bus.async_fire(f"{DOMAIN}_nearby_updated", result)
        return result

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEARCH_NEARBY,
        search_nearby,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a selected fuel station."""
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = entry.data
    await async_register_frontend(hass, VERSION)
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def _async_entry_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entities when options or station subentries change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a station entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
