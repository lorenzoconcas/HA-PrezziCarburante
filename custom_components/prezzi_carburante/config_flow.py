"""Config flow for selected fuel stations."""

from __future__ import annotations

import logging
import unicodedata

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .api import PrezziCarburanteApi, PrezziCarburanteApiError
from .const import (
    CONF_API_URL,
    CONF_FUEL,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_POSTAL_CODE,
    CONF_RADIUS,
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DEFAULT_API_URL,
    DEFAULT_RADIUS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class PrezziCarburanteStationNotFound(Exception):
    """No returned station matches the user's search text."""


async def _find_station(hass: HomeAssistant, user_input: dict) -> list[dict]:
    api = PrezziCarburanteApi(
        async_get_clientsession(hass), user_input.get(CONF_API_URL, DEFAULT_API_URL)
    )
    fuels = await api.fuels()
    valid_fuels = {item.get("id") for item in fuels}
    if user_input[CONF_FUEL] not in valid_fuels:
        raise PrezziCarburanteApiError("Tipo di carburante non riconosciuto dall'API")
    def normalize(value: str) -> str:
        decomposed = "".join(
            char for char in unicodedata.normalize("NFKD", value.casefold())
            if not unicodedata.combining(char)
        )
        return " ".join(decomposed.split())

    wanted = normalize(user_input[CONF_STATION_NAME].strip())

    def find_match(items: list[dict]) -> list[dict]:
        candidates = [
            item
            for item in items
            if (haystack := normalize(" ".join(
                str(item.get(field, ""))
                for field in ("nome", "gestore", "indirizzo")
            ))) and (
                wanted in haystack
                or all(token in haystack for token in wanted.split())
            )
        ]
        return sorted(
            candidates, key=lambda item: float(item.get("distanza", 999999))
        )

    max_radius = float(user_input[CONF_RADIUS])
    station = find_match(
        await api.search(
            user_input[CONF_LATITUDE], user_input[CONF_LONGITUDE],
            user_input[CONF_FUEL], max_radius, 50,
        )
    )
    if station:
        return station

    # The API returns at most 50 cheapest stations per query. In dense areas a
    # requested station may be truncated, so retry with progressively smaller
    # radii (up to seven additional explicit requests, only during this search).
    radius = min(1.0, max_radius)
    while radius < max_radius:
        station = find_match(
            await api.search(
                user_input[CONF_LATITUDE], user_input[CONF_LONGITUDE],
                user_input[CONF_FUEL], radius, 50,
            )
        )
        if station:
            return station
        radius = min(max_radius, radius * 2)
    raise PrezziCarburanteStationNotFound


class PrezziCarburanteConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure the shared API integration."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return PrezziCarburanteOptionsFlow()

    async def async_step_user(self, user_input=None):
        """Create the shared integration entry."""
        if user_input is not None:
            return self.async_create_entry(
                title="Prezzi Carburante Italia",
                data={CONF_API_URL: user_input.get(CONF_API_URL, DEFAULT_API_URL)},
            )
        schema = vol.Schema(
            {vol.Optional(CONF_API_URL, default=DEFAULT_API_URL): TextSelector()}
        )
        return self.async_show_form(step_id="user", data_schema=schema)


class PrezziCarburanteOptionsFlow(config_entries.OptionsFlow):
    """Manage saved stations."""

    async def async_step_init(self, user_input=None):
        """Show the station management menu."""
        return self.async_show_menu(
            step_id="init", menu_options=["add_station", "remove_station"]
        )

    async def async_step_add_station(self, user_input=None):
        """Search for and add a station."""
        errors = {}
        if user_input is not None:
            search_input = dict(user_input)
            postal_code = str(search_input.get(CONF_POSTAL_CODE) or "").strip()
            if postal_code:
                if len(postal_code) != 5 or not postal_code.isdigit():
                    errors["base"] = "invalid_postal_code"
                else:
                    api = PrezziCarburanteApi(
                        async_get_clientsession(self.hass),
                        self.config_entry.data.get(CONF_API_URL, DEFAULT_API_URL),
                    )
                    try:
                        locations = await api.geocode_postal_code(postal_code)
                    except PrezziCarburanteApiError as err:
                        _LOGGER.warning("Geocodifica CAP fallita: %s", err)
                        errors["base"] = "cannot_connect"
                    else:
                        if not locations:
                            errors["base"] = "postal_code_not_found"
                        else:
                            self._search_input = search_input
                            self._postal_candidates = locations
                            if len(locations) > 1:
                                return self.async_show_form(
                                    step_id="choose_location",
                                    data_schema=self._location_choice_schema(locations),
                                )
                            return await self._search_at_location(
                                locations[0], search_input
                            )
            elif search_input.get(CONF_LATITUDE) is None or search_input.get(
                CONF_LONGITUDE
            ) is None:
                errors["base"] = "location_required"
            else:
                return await self._search_stations(search_input)
        return self.async_show_form(
            step_id="add_station", data_schema=self._station_search_schema(), errors=errors
        )

    async def async_step_remove_station(self, user_input=None):
        """Remove one configured station and its sensor entity."""
        stations = list(self.config_entry.options.get("stations", []))
        if not stations:
            return self.async_abort(reason="no_stations")

        if user_input is not None:
            station_id, fuel = user_input["station_to_remove"].split("|", 1)
            registry = er.async_get(self.hass)
            entity_id = registry.async_get_entity_id(
                "sensor", DOMAIN, f"{station_id}_{fuel}"
            )
            if entity_id:
                registry.async_remove(entity_id)
            remaining = [
                item for item in stations
                if not (
                    str(item[CONF_STATION_ID]) == station_id
                    and item[CONF_FUEL] == fuel
                )
            ]
            return self.async_create_entry(
                title="",
                data={**self.config_entry.options, "stations": remaining},
            )

        options = [
            {
                "value": f"{station[CONF_STATION_ID]}|{station[CONF_FUEL]}",
                "label": " — ".join(
                    str(value)
                    for value in (
                        station.get(CONF_STATION_NAME),
                        station.get(CONF_FUEL),
                        f"ID {station[CONF_STATION_ID]}",
                    )
                    if value
                ),
            }
            for station in stations
        ]
        schema = vol.Schema(
            {
                vol.Required("station_to_remove"): SelectSelector(
                    SelectSelectorConfig(
                        options=options, mode=SelectSelectorMode.DROPDOWN
                    )
                )
            }
        )
        return self.async_show_form(step_id="remove_station", data_schema=schema)

    @staticmethod
    def _location_choice_schema(locations: list[dict]) -> vol.Schema:
        """Build choices for the possible places returned for a postal code."""
        options = [
            {"value": str(index), "label": str(item.get("display_name", "Località"))}
            for index, item in enumerate(locations)
        ]
        return vol.Schema(
            {
                vol.Required("selected_location"): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )

    async def async_step_choose_location(self, user_input=None):
        """Use the selected Nominatim result as the search coordinates."""
        if user_input is not None:
            location = self._postal_candidates[int(user_input["selected_location"])]
            return await self._search_at_location(location, self._search_input)
        return self.async_show_form(
            step_id="choose_location",
            data_schema=self._location_choice_schema(self._postal_candidates),
        )

    async def _search_at_location(self, location: dict, search_input: dict):
        """Search fuel stations using coordinates resolved from Nominatim."""
        resolved_input = {
            **search_input,
            CONF_LATITUDE: float(location["lat"]),
            CONF_LONGITUDE: float(location["lon"]),
        }
        return await self._search_stations(resolved_input)

    async def _search_stations(self, search_input: dict):
        """Find stations and show a chooser when multiple results match."""
        try:
            stations = await _find_station(
                self.hass,
                {
                    **search_input,
                    CONF_API_URL: self.config_entry.data.get(CONF_API_URL, DEFAULT_API_URL),
                },
            )
        except PrezziCarburanteStationNotFound:
            errors = {"base": "station_not_found"}
        except PrezziCarburanteApiError as err:
            _LOGGER.warning("Ricerca distributore fallita: %s", err)
            errors = {"base": "cannot_connect"}
        else:
            self._search_input = search_input
            if len(stations) > 1:
                self._station_candidates = stations
                return self.async_show_form(
                    step_id="choose_station",
                    data_schema=self._station_choice_schema(stations),
                )
            return self._save_station(stations[0], search_input, "add_station")
        return self.async_show_form(
            step_id="add_station", data_schema=self._station_search_schema(), errors=errors
        )

    @staticmethod
    def _station_choice_schema(stations: list[dict]) -> vol.Schema:
        """Build an explicit choice list so nearby/duplicate stations are selectable."""
        options = []
        for station in stations:
            station_id = str(station["id"])
            label = " — ".join(
                str(value)
                for value in (
                    station.get("nome"),
                    station.get("gestore"),
                    station.get("indirizzo"),
                    f"{station.get('distanza', '?')} km",
                    f"ID {station_id}",
                )
                if value
            )
            options.append({"value": station_id, "label": label})
        return vol.Schema(
            {
                vol.Required("selected_station"): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )

    def _save_station(self, station: dict, search_input: dict, step_id: str):
        stations = list(self.config_entry.options.get("stations", []))
        station_config = {
            CONF_STATION_ID: station["id"],
            CONF_STATION_NAME: station.get("nome") or search_input[CONF_STATION_NAME],
            CONF_FUEL: search_input[CONF_FUEL],
            CONF_LATITUDE: station.get("latitudine", search_input.get(CONF_LATITUDE)),
            CONF_LONGITUDE: station.get("longitudine", search_input.get(CONF_LONGITUDE)),
        }
        if any(
            item[CONF_STATION_ID] == station_config[CONF_STATION_ID]
            and item[CONF_FUEL] == station_config[CONF_FUEL]
            for item in stations
        ):
            if step_id == "choose_station":
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=self._station_choice_schema(self._station_candidates),
                    errors={"base": "already_configured"},
                )
            return self.async_show_form(
                step_id="add_station", data_schema=self._station_search_schema(),
                errors={"base": "already_configured"},
            )
        stations.append(station_config)
        return self.async_create_entry(
            title="", data={**self.config_entry.options, "stations": stations}
        )

    async def async_step_choose_station(self, user_input=None):
        """Save the station explicitly selected from matching API results."""
        if user_input is not None:
            selected_id = user_input["selected_station"]
            station = next(
                item for item in self._station_candidates
                if str(item["id"]) == selected_id
            )
            return self._save_station(station, self._search_input, "choose_station")
        return self.async_show_form(
            step_id="choose_station",
            data_schema=self._station_choice_schema(self._station_candidates),
        )

    def _station_search_schema(self) -> vol.Schema:
        """Build the initial search form."""
        return vol.Schema(
            {
                vol.Required(CONF_STATION_NAME): TextSelector(),
                vol.Required(CONF_FUEL, default="benzina"): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            {"value": "benzina", "label": "Benzina"},
                            {"value": "gasolio", "label": "Gasolio"},
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_POSTAL_CODE): TextSelector(),
                vol.Optional(CONF_LATITUDE): NumberSelector(
                    NumberSelectorConfig(
                        min=-90, max=90, step=0.001, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Optional(CONF_LONGITUDE): NumberSelector(
                    NumberSelectorConfig(
                        min=-180, max=180, step=0.001, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Optional(CONF_RADIUS, default=DEFAULT_RADIUS): NumberSelector(
                    NumberSelectorConfig(min=1, max=50, step=1, mode=NumberSelectorMode.BOX)
                ),
            }
        )
