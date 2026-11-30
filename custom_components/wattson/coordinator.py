"""Data update coordinator for Wattson."""

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .connection import WattsonAPI

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=1)


class WattsonCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetches data from Wattson API and provides it to sensors."""

    def __init__(self, hass: HomeAssistant, api: WattsonAPI, household_id: str):
        super().__init__(hass, _LOGGER, name="Wattson", update_interval=UPDATE_INTERVAL)
        self.api = api
        self.household_id = household_id

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch all data from Wattson."""
        summary = await self.api.get_summary(self.household_id)
        if not isinstance(summary, dict):
            # Older server: it returned the plain device list.
            return await self._fetch_separately(summary if isinstance(summary, list) else [])

        schedules = summary.get("schedules") or {}
        return {
            "devices": {
                key: {"device": device, "schedule": schedules.get(key) or {}}
                for key, device in _by_key(summary.get("devices") or [])
            },
            "energy": summary.get("energy"),
        }

    async def _fetch_separately(self, devices: list[dict]) -> dict[str, Any]:
        """Fetch each device's schedule and the household energy one by one."""
        result: dict[str, Any] = {"devices": {}, "energy": None}

        for key, device in _by_key(devices):
            try:
                schedule = await self.api.get_schedule(device["manufacturer"], device["device_id"])
            except Exception:
                schedule = {}
            result["devices"][key] = {"device": device, "schedule": schedule}

        # Fetch household energy (includes price cache)
        if self.household_id:
            try:
                result["energy"] = await self.api.get_household_energy(self.household_id)
            except Exception:
                pass

        return result


def _by_key(devices: list[dict]) -> list[tuple[str, dict]]:
    """Pair each device with its "manufacturer/device_id" key."""
    return [
        (f"{d['manufacturer']}/{d['device_id']}", d)
        for d in devices
        if d.get("manufacturer") and d.get("device_id")
    ]
