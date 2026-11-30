"""API client for Wattson."""

import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)


class WattsonAPI:
    """Wattson REST API client."""

    def __init__(self, base_url: str, token: str):
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._session: aiohttp.ClientSession | None = None

    async def _ensure_session(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(headers=self._headers)

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        await self._ensure_session()
        url = f"{self._base_url}{path}"
        async with self._session.get(url, params=params) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def get_devices(self) -> list[dict]:
        """Get all devices for the authenticated user."""
        data = await self._get("/devices")
        return data if isinstance(data, list) else []

    async def get_summary(self, household_id: str) -> dict[str, Any] | list[dict]:
        """Get devices, schedules and household energy in one request.

        Servers that don't support the summary ignore the parameters and
        return the plain device list instead.
        """
        params = {"view": "summary"}
        if household_id:
            params["household_id"] = household_id
        return await self._get("/devices", params)

    async def get_device(self, manufacturer: str, device_id: str) -> dict:
        """Get a single device."""
        return await self._get(f"/devices/{manufacturer}/{device_id}")

    async def get_schedule(self, manufacturer: str, device_id: str) -> dict:
        """Get device schedule with plan summary."""
        return await self._get(f"/devices/{manufacturer}/{device_id}/schedule")

    async def get_household_energy(self, household_id: str) -> dict:
        """Get household energy data including price cache."""
        return await self._get(f"/households/{household_id}/energy")
