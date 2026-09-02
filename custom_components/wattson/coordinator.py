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
        devices = await self.api.get_devices()

        result: dict[str, Any] = {
            "devices": {},
            "energy": None,
        }

        # Fetch per-device data
        for device in devices:
            manufacturer = device.get("manufacturer", "")
            device_id = device.get("device_id", "")
            if not manufacturer or not device_id:
                continue

            key = f"{manufacturer}/{device_id}"
            device_data: dict[str, Any] = {"device": device}

            try:
                schedule = await self.api.get_schedule(manufacturer, device_id)
                device_data["schedule"] = schedule
            except Exception:
                device_data["schedule"] = {}

            try:
                sessions = await self.api.get_sessions(manufacturer, device_id)
                device_data["sessions"] = sessions
            except Exception:
                device_data["sessions"] = []

            if device.get("device_type") == "battery" or device.get("has_battery"):
                try:
                    cycles = await self.api.get_trade_cycles(manufacturer, device_id)
                    device_data["trade_cycles"] = cycles
                except Exception:
                    device_data["trade_cycles"] = []

            result["devices"][key] = device_data

        # Fetch household energy (includes price cache)
        if self.household_id:
            try:
                result["energy"] = await self.api.get_household_energy(self.household_id)
            except Exception:
                pass

        return result
