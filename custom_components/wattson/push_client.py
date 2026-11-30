"""Push client — sends device_status/household_energy to Wattson over its
device WebSocket, and runs the matching script when Wattson sends a command.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

import aiohttp

from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import EnergyConverter, PowerConverter

from .const import (
    CONF_ENTITY_BATTERY_LEVEL,
    CONF_ENTITY_BATTERY_POWER,
    CONF_ENTITY_EXPORT_KWH_TODAY,
    CONF_ENTITY_GRID_POWER,
    CONF_ENTITY_HOUSE_POWER,
    CONF_ENTITY_IMPORT_KWH_TODAY,
    CONF_ENTITY_SOLAR_KWH_TODAY,
    CONF_ENTITY_SOLAR_POWER,
    PUSH_INTERVAL_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

# The wire protocol's battery_w/charger_power_kw sign convention (positive =
# charging, negative = discharging) matches how the GivEnergy/Solis cloud
# pollers already derive it on the Wattson side. Not every Home Assistant
# battery integration reports power with the same sign, hence the
# invert_battery_power option surfaced in the config flow.
CHARGE_DEADBAND_W = 50

_ACTION_RE = re.compile(r"[^a-z0-9_]+")


def _script_entity_for_action(action: str) -> str:
    """Map a Wattson command action (e.g. "charge_start", "set_mode_grid")
    to the script entity the installer is expected to define, e.g.
    script.wattson_charge_start."""
    slug = _ACTION_RE.sub("_", action.lower()).strip("_")
    return f"script.wattson_{slug}"


def _read_state(hass: HomeAssistant, entity_id: str | None) -> tuple[float, str | None] | None:
    """Return (value, unit) for an entity, or None if unavailable."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (None, "unknown", "unavailable"):
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value, state.attributes.get("unit_of_measurement")


def _read_power_w(hass: HomeAssistant, entity_id: str | None, invert: bool = False) -> float | None:
    read = _read_state(hass, entity_id)
    if read is None:
        return None
    value, unit = read
    if unit and unit != UnitOfPower.WATT:
        try:
            value = PowerConverter.convert(value, unit, UnitOfPower.WATT)
        except Exception:  # noqa: BLE001 - unit we don't recognise, skip rather than crash the push loop
            _LOGGER.warning("could not convert %s (%s) to watts", entity_id, unit)
            return None
    return -value if invert else value


def _read_energy_kwh(hass: HomeAssistant, entity_id: str | None) -> float:
    read = _read_state(hass, entity_id)
    if read is None:
        return 0.0
    value, unit = read
    if unit and unit != UnitOfEnergy.KILO_WATT_HOUR:
        try:
            value = EnergyConverter.convert(value, unit, UnitOfEnergy.KILO_WATT_HOUR)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("could not convert %s (%s) to kWh", entity_id, unit)
            return 0.0
    return value


def _read_percent(hass: HomeAssistant, entity_id: str | None) -> int | None:
    read = _read_state(hass, entity_id)
    if read is None:
        return None
    return int(round(read[0]))


class WattsonPushClient:
    """Maintains a WebSocket connection to Wattson and periodically pushes
    device_status and household_energy readings built from mapped HA
    entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        ws_url: str,
        device_token: str,
        device_id: str,
        entities: dict[str, str],
        invert_battery_power: bool = False,
    ) -> None:
        self._hass = hass
        self._ws_url = f"{ws_url}?device_token={device_token}"
        self._device_id = device_id
        self._entities = entities
        self._invert_battery_power = invert_battery_power
        self._session: aiohttp.ClientSession | None = None
        self._task: asyncio.Task | None = None
        self._stopped = False

    async def async_start(self) -> None:
        self._stopped = False
        self._session = aiohttp.ClientSession()
        self._task = self._hass.loop.create_task(self._run())

    async def async_stop(self) -> None:
        self._stopped = True
        if self._task:
            self._task.cancel()
        if self._session and not self._session.closed:
            await self._session.close()

    async def _run(self) -> None:
        backoff = 5
        while not self._stopped:
            try:
                async with self._session.ws_connect(self._ws_url, heartbeat=30) as ws:
                    _LOGGER.info("connected to Wattson push endpoint")
                    backoff = 5
                    send_task = asyncio.create_task(self._send_loop(ws))
                    try:
                        async for msg in ws:
                            if msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                                break
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                await self._handle_message(msg.data)
                    finally:
                        send_task.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - any connection failure should trigger reconnect, not crash HA
                # Never log the error's text: it can include the URL, which
                # contains the device token.
                _LOGGER.warning(
                    "Wattson push connection error: %s (status %s)",
                    type(err).__name__,
                    getattr(err, "status", "unknown"),
                )

            if self._stopped:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    async def _handle_message(self, raw: str) -> None:
        """Handle a command pushed from Wattson by running the matching
        script (e.g. script.wattson_charge_start). The installer defines
        these scripts themselves, mapping to whatever services their own
        inverter/EVSE integration exposes — this component only ever
        triggers a script, never calls a device service directly, so it
        works with any vendor's Home Assistant integration."""
        try:
            data = json.loads(raw)
        except ValueError:
            return
        if data.get("type") != "command":
            return
        # Commands are broadcast to every device connection owned by the
        # user, not just this one — ignore anything not addressed to us.
        vehicle_id = data.get("vehicle_id")
        if vehicle_id and vehicle_id != self._device_id:
            return
        action = data.get("action")
        if not action:
            return

        script_entity = _script_entity_for_action(action)
        if self._hass.states.get(script_entity) is None:
            _LOGGER.info(
                "received Wattson command '%s' but %s is not defined — skipping", action, script_entity
            )
            return

        _LOGGER.info("running %s for Wattson command '%s'", script_entity, action)
        await self._hass.services.async_call(
            "script", "turn_on", {"entity_id": script_entity}, blocking=False
        )

    async def _send_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while True:
            try:
                await self._send_status(ws)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("failed to push status to Wattson: %s", err)
            await asyncio.sleep(PUSH_INTERVAL_SECONDS)

    async def _send_status(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        hass = self._hass
        entities = self._entities
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        battery_level = _read_percent(hass, entities.get(CONF_ENTITY_BATTERY_LEVEL))
        battery_power_w = _read_power_w(
            hass, entities.get(CONF_ENTITY_BATTERY_POWER), self._invert_battery_power
        )

        # Without a battery level, send nothing: a missing level isn't 0%, and
        # Wattson would plan as if the battery were empty.
        if battery_level is not None:
            status = "stopped"
            power_kw = 0.0
            if battery_power_w is not None:
                power_kw = abs(battery_power_w) / 1000.0
                if battery_power_w > CHARGE_DEADBAND_W:
                    status = "charging"
                elif battery_power_w < -CHARGE_DEADBAND_W:
                    status = "discharging"
            await ws.send_json(
                {
                    "action": "device_status",
                    "vehicle_id": self._device_id,
                    "manufacturer": "home_assistant",
                    "timestamp": now,
                    "charge_state": {
                        "battery_level": battery_level,
                        "charging_status": status,
                        "charger_power_kw": round(power_kw, 3),
                    },
                }
            )

        has_energy_entities = any(
            entities.get(k)
            for k in (CONF_ENTITY_SOLAR_POWER, CONF_ENTITY_GRID_POWER, CONF_ENTITY_HOUSE_POWER)
        )
        if has_energy_entities:
            payload: dict[str, Any] = {
                "action": "household_energy",
                "solar_w": _read_power_w(hass, entities.get(CONF_ENTITY_SOLAR_POWER)) or 0.0,
                "grid_w": _read_power_w(hass, entities.get(CONF_ENTITY_GRID_POWER)) or 0.0,
                "house_power_w": _read_power_w(hass, entities.get(CONF_ENTITY_HOUSE_POWER)) or 0.0,
                "battery_w": battery_power_w or 0.0,
                "timestamp": now,
            }
            solar_kwh = _read_energy_kwh(hass, entities.get(CONF_ENTITY_SOLAR_KWH_TODAY))
            if solar_kwh:
                payload["solar_kwh_today"] = solar_kwh
            imported_kwh = _read_energy_kwh(hass, entities.get(CONF_ENTITY_IMPORT_KWH_TODAY))
            if imported_kwh:
                payload["imported_kwh_today"] = imported_kwh
            exported_kwh = _read_energy_kwh(hass, entities.get(CONF_ENTITY_EXPORT_KWH_TODAY))
            if exported_kwh:
                payload["exported_kwh_today"] = exported_kwh
            await ws.send_json(payload)
