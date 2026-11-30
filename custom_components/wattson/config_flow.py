"""Config flow for Wattson integration."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
)

from .const import (
    CONF_API_TOKEN,
    CONF_API_URL,
    CONF_DEVICE_ID,
    CONF_DEVICE_TOKEN,
    CONF_DEVICE_TYPE,
    CONF_ENTITY_BATTERY_LEVEL,
    CONF_ENTITY_BATTERY_POWER,
    CONF_ENTITY_EXPORT_KWH_TODAY,
    CONF_ENTITY_GRID_POWER,
    CONF_ENTITY_HOUSE_POWER,
    CONF_ENTITY_IMPORT_KWH_TODAY,
    CONF_ENTITY_SOLAR_KWH_TODAY,
    CONF_ENTITY_SOLAR_POWER,
    CONF_HOUSEHOLD_ID,
    CONF_PUSH_ENABLED,
    CONF_WS_URL,
    DEFAULT_API_URL,
    DEFAULT_WS_URL,
    DEVICE_TYPE_BATTERY,
    DEVICE_TYPE_INVERTER,
    DOMAIN,
)
from .connection import WattsonAPI

# EV push (charge/discharge control via a Home Assistant EVSE integration)
# reuses this same link flow but needs its own entity set — deferred to a
# follow-up so this step's schema only asks for what battery/inverter needs.
PUSH_DEVICE_TYPES = [DEVICE_TYPE_BATTERY, DEVICE_TYPE_INVERTER]


async def _detect_household_id(api: WattsonAPI, fallback: str = "") -> str:
    """Pick a household ID from the account's devices.

    Prefers a household with a real (non-simulator) device, falling back to
    the first device's household, then to whatever the caller already had.
    """
    devices = await api.get_devices()
    for d in devices:
        if d.get("manufacturer") != "simulator":
            return d.get("household_id", "") or fallback
    if devices:
        return devices[0].get("household_id", "") or fallback
    return fallback


class WattsonConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Wattson."""

    VERSION = 1

    def __init__(self) -> None:
        self._pending_data: dict = {}

    async def async_step_user(self, user_input=None):
        """Handle the initial step — read-only API connection, plus an
        optional switch into the push setup step."""
        errors = {}

        if user_input is not None:
            api = WattsonAPI(
                base_url=user_input[CONF_API_URL],
                token=user_input[CONF_API_TOKEN],
            )
            try:
                household_id = await _detect_household_id(api)
                await api.close()

                self._pending_data = {
                    CONF_API_URL: user_input[CONF_API_URL],
                    CONF_API_TOKEN: user_input[CONF_API_TOKEN],
                    CONF_HOUSEHOLD_ID: household_id,
                }

                if user_input.get(CONF_PUSH_ENABLED):
                    return await self.async_step_push()

                return self.async_create_entry(title="Wattson", data=self._pending_data)
            except Exception:
                errors["base"] = "cannot_connect"
                await api.close()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_URL, default=DEFAULT_API_URL): str,
                    vol.Required(CONF_API_TOKEN): str,
                    vol.Optional(CONF_PUSH_ENABLED, default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input=None):
        """Handle updating the URL/token on an existing entry."""
        errors = {}
        reconfigure_entry = self._get_reconfigure_entry()

        if user_input is not None:
            api = WattsonAPI(
                base_url=user_input[CONF_API_URL],
                token=user_input[CONF_API_TOKEN],
            )
            try:
                household_id = await _detect_household_id(
                    api, fallback=reconfigure_entry.data.get(CONF_HOUSEHOLD_ID, "")
                )
                await api.close()

                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    # Keep everything else, including the push settings.
                    data={
                        **reconfigure_entry.data,
                        **user_input,
                        CONF_HOUSEHOLD_ID: household_id,
                    },
                )
            except Exception:
                errors["base"] = "cannot_connect"
                await api.close()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_API_URL,
                        default=reconfigure_entry.data.get(CONF_API_URL, DEFAULT_API_URL),
                    ): str,
                    vol.Required(
                        CONF_API_TOKEN,
                        default=reconfigure_entry.data.get(CONF_API_TOKEN, ""),
                    ): str,
                }
            ),
            errors=errors,
        )

    async def async_step_push(self, user_input=None):
        """Configure the push connection — device id/token from the Wattson
        "Link Home Assistant" wizard step, plus the entity mapping for
        battery/inverter readings."""
        errors = {}

        if user_input is not None:
            self._pending_data.update(user_input)
            return self.async_create_entry(title="Wattson", data=self._pending_data)

        return self.async_show_form(
            step_id="push",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_WS_URL, default=DEFAULT_WS_URL): str,
                    vol.Required(CONF_DEVICE_ID): str,
                    vol.Required(CONF_DEVICE_TOKEN): str,
                    vol.Required(CONF_DEVICE_TYPE, default=DEVICE_TYPE_BATTERY): vol.In(PUSH_DEVICE_TYPES),
                    vol.Required(CONF_ENTITY_BATTERY_LEVEL): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="battery")
                    ),
                    vol.Required(CONF_ENTITY_BATTERY_POWER): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="power")
                    ),
                    vol.Optional("invert_battery_power", default=False): bool,
                    vol.Optional(CONF_ENTITY_SOLAR_POWER): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="power")
                    ),
                    vol.Optional(CONF_ENTITY_GRID_POWER): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="power")
                    ),
                    vol.Optional(CONF_ENTITY_HOUSE_POWER): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="power")
                    ),
                    vol.Optional(CONF_ENTITY_SOLAR_KWH_TODAY): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="energy")
                    ),
                    vol.Optional(CONF_ENTITY_IMPORT_KWH_TODAY): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="energy")
                    ),
                    vol.Optional(CONF_ENTITY_EXPORT_KWH_TODAY): EntitySelector(
                        EntitySelectorConfig(domain="sensor", device_class="energy")
                    ),
                }
            ),
            errors=errors,
        )
