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

from .const import (
    CONF_API_TOKEN,
    CONF_API_URL,
    CONF_DEVICE_ID,
    CONF_DEVICE_TOKEN,
    CONF_ENTITY_BATTERY_LEVEL,
    CONF_ENTITY_BATTERY_POWER,
    CONF_ENTITY_EXPORT_KWH_TODAY,
    CONF_ENTITY_GRID_POWER,
    CONF_ENTITY_HOUSE_POWER,
    CONF_ENTITY_IMPORT_KWH_TODAY,
    CONF_ENTITY_SOLAR_KWH_TODAY,
    CONF_ENTITY_SOLAR_POWER,
    CONF_HOUSEHOLD_ID,
    CONF_WS_URL,
    DEFAULT_WS_URL,
    DOMAIN,
)
from .connection import WattsonAPI
from .coordinator import WattsonCoordinator
from .push_client import WattsonPushClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]

# Entity-mapping keys forwarded to WattsonPushClient, keyed as the client expects.
_PUSH_ENTITY_KEYS = (
    CONF_ENTITY_BATTERY_LEVEL,
    CONF_ENTITY_BATTERY_POWER,
    CONF_ENTITY_SOLAR_POWER,
    CONF_ENTITY_GRID_POWER,
    CONF_ENTITY_HOUSE_POWER,
    CONF_ENTITY_SOLAR_KWH_TODAY,
    CONF_ENTITY_IMPORT_KWH_TODAY,
    CONF_ENTITY_EXPORT_KWH_TODAY,
)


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

    push_client = None
    if entry.data.get(CONF_DEVICE_ID) and entry.data.get(CONF_DEVICE_TOKEN):
        entities = {key: entry.data[key] for key in _PUSH_ENTITY_KEYS if entry.data.get(key)}
        push_client = WattsonPushClient(
            hass=hass,
            ws_url=entry.data.get(CONF_WS_URL, DEFAULT_WS_URL),
            device_token=entry.data[CONF_DEVICE_TOKEN],
            device_id=entry.data[CONF_DEVICE_ID],
            entities=entities,
            invert_battery_power=entry.data.get("invert_battery_power", False),
        )
        await push_client.async_start()

    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
        "push_client": push_client,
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
        push_client = data.get("push_client")
        if push_client:
            await push_client.async_stop()
    return unload_ok
