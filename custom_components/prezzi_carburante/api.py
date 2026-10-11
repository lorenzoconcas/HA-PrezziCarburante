"""Async client for the public Prezzi Carburante API."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from aiohttp import ClientError, ClientSession

_NOMINATIM_LOCK = asyncio.Lock()
_NOMINATIM_LAST_REQUEST = 0.0
_NOMINATIM_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_NOMINATIM_CACHE_TTL = 30 * 24 * 60 * 60


class PrezziCarburanteApiError(Exception):
    """Raised when the API returns an invalid response."""


class PrezziCarburanteApi:
    """Small API client; it does not poll on its own."""

    def __init__(self, session: ClientSession, base_url: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        try:
            async with self._session.get(
                f"{self._base_url}{path}", params=params, timeout=20
            ) as response:
                if response.status == 503:
                    retry_after = response.headers.get("Retry-After", "")
                    raise PrezziCarburanteApiError(
                        f"API non pronta (503). Riprova tra {retry_after or 'poco'}."
                    )
                if response.status >= 400:
                    detail = (await response.text())[:300]
                    raise PrezziCarburanteApiError(
                        f"API HTTP {response.status}: {detail or response.reason}"
                    )
                return await response.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise PrezziCarburanteApiError(str(err)) from err

    async def fuels(self) -> list[dict[str, Any]]:
        """Return available fuels."""
        result = await self._get("/api/carburanti", {})
        if not isinstance(result, list):
            raise PrezziCarburanteApiError("Risposta carburanti non valida")
        return result

    async def geocode_postal_code(self, postal_code: str) -> list[dict[str, Any]]:
        """Resolve an Italian postal code using the public Nominatim API."""
        global _NOMINATIM_LAST_REQUEST
        now = time.monotonic()
        cached = _NOMINATIM_CACHE.get(postal_code)
        if cached and now - cached[0] < _NOMINATIM_CACHE_TTL:
            return cached[1]

        async with _NOMINATIM_LOCK:
            now = time.monotonic()
            cached = _NOMINATIM_CACHE.get(postal_code)
            if cached and now - cached[0] < _NOMINATIM_CACHE_TTL:
                return cached[1]
            delay = 1.0 - (now - _NOMINATIM_LAST_REQUEST)
            if delay > 0:
                await asyncio.sleep(delay)
            _NOMINATIM_LAST_REQUEST = time.monotonic()
            try:
                async with self._session.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={
                        "format": "jsonv2",
                        "q": postal_code,
                        "limit": 5,
                        "countrycodes": "it",
                        "addressdetails": 1,
                        "accept-language": "it",
                    },
                    headers={
                        "User-Agent": "HomeAssistant-PrezziCarburante/1.0.13"
                    },
                    timeout=20,
                ) as response:
                    if response.status >= 400:
                        detail = (await response.text())[:300]
                        raise PrezziCarburanteApiError(
                            f"Nominatim HTTP {response.status}: {detail or response.reason}"
                        )
                    result = await response.json()
            except (ClientError, TimeoutError, ValueError) as err:
                raise PrezziCarburanteApiError(str(err)) from err
            if not isinstance(result, list):
                raise PrezziCarburanteApiError("Risposta Nominatim non valida")
            locations = [
                item for item in result
                if isinstance(item, dict) and item.get("lat") and item.get("lon")
            ]
            _NOMINATIM_CACHE[postal_code] = (time.monotonic(), locations)
            return locations

    async def search(self, latitude: float, longitude: float, fuel: str,
                     distance: float, results: int = 5) -> list[dict[str, Any]]:
        """Search stations for a point. Called only on explicit user request."""
        result = await self._get(
            "/api/distributori",
            {
                "latitude": latitude,
                "longitude": longitude,
                "fuel": fuel,
                "distance": distance,
                "results": results,
            },
        )
        if not isinstance(result, list):
            raise PrezziCarburanteApiError("Risposta distributori non valida")
        ordered = sorted(result, key=lambda item: float(item.get("distanza", 999999)))
        return ordered[:results]

    async def price(self, station_id: int, fuel: str) -> dict[str, Any]:
        """Fetch a selected station fuel price."""
        result = await self._get(
            "/api/prezzo", {"stationID": station_id, "fuel": fuel}
        )
        if not isinstance(result, dict):
            raise PrezziCarburanteApiError("Risposta prezzo non valida")
        return result
