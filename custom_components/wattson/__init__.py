"""Wattson Smart Energy integration for Home Assistant.

Pulls device data, schedules, energy flows, and pricing from Wattson
into Home Assistant sensors. Enables HA users to view Wattson-optimised
battery and EV data in their dashboards, and use price signals to
trigger automations on other home devices.
"""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN, CONF_API_URL, CONF_API_TOKEN, CONF_HOUSEHOLD_ID
from .connection import WattsonAPI
from .coordinator import WattsonCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Wattson from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    api = WattsonAPI(
        base_url=entry.data[CONF_API_URL],
        token=entry.data[CONF_API_TOKEN],
    )

    coordinator = WattsonCoordinator(
        hass=hass,
        api=api,
        household_id=entry.data.get(CONF_HOUSEHOLD_ID, ""),
    )

    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Wattson config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id, {})
        api = data.get("api")
        if api:
            await api.close()
    return unload_ok
