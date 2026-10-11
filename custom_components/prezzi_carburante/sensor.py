"""Sensors for selected station prices."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    CoordinatorEntity,
    UpdateFailed,
)

from .api import PrezziCarburanteApi, PrezziCarburanteApiError
from .const import (
    CONF_API_URL,
    CONF_FUEL,
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DEFAULT_API_URL,
    DOMAIN,
    CONF_REFRESH_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up selected-station price sensor."""
    api = PrezziCarburanteApi(
        async_get_clientsession(hass), entry.data.get(CONF_API_URL, DEFAULT_API_URL)
    )
    entities = []
    for station in entry.options.get("stations", []):
        coordinator = _station_coordinator(hass, entry, station, api)
        await coordinator.async_config_entry_first_refresh()
        entities.append(FuelPriceSensor(coordinator, station))
    if entities:
        async_add_entities(entities)


def _station_coordinator(hass, entry: ConfigEntry, station: dict, api):
    """Create a price coordinator for a saved station."""

    async def async_update_data():
        try:
            return await api.price(int(station[CONF_STATION_ID]), station[CONF_FUEL])
        except (PrezziCarburanteApiError, KeyError, ValueError) as err:
            raise UpdateFailed(f"Errore nel recupero prezzo: {err}") from err

    return DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=f"{DOMAIN}_{station[CONF_STATION_ID]}_{station[CONF_FUEL]}",
        update_method=async_update_data,
        update_interval=timedelta(minutes=int(entry.options.get(CONF_REFRESH_INTERVAL, 60))),
    )


class FuelPriceSensor(CoordinatorEntity, SensorEntity):
    """Price and station metadata for one station/fuel pair."""

    _attr_native_unit_of_measurement = "€/L"
    _attr_icon = "mdi:gas-station"

    def __init__(self, coordinator: DataUpdateCoordinator, station: dict) -> None:
        super().__init__(coordinator)
        self._station = station
        self._attr_unique_id = f"{station[CONF_STATION_ID]}_{station[CONF_FUEL]}"
        self._attr_name = f"{station[CONF_STATION_NAME]} {station[CONF_FUEL]}"

    @property
    def native_value(self):
        return self.coordinator.data.get("prezzo")

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {
            "station_id": self._station[CONF_STATION_ID],
            "gestore": data.get("gestore"),
            "indirizzo": data.get("indirizzo"),
            "self": data.get("self"),
            "data_comunicazione": data.get("data"),
            "carburante": self._station[CONF_FUEL],
            "latitude": self._station.get("latitude"),
            "longitude": self._station.get("longitude"),
        }
