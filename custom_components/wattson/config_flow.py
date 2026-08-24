"""Config flow for Wattson integration."""

import voluptuous as vol

from homeassistant import config_entries

from .const import DOMAIN, CONF_API_URL, CONF_API_TOKEN, CONF_HOUSEHOLD_ID, DEFAULT_API_URL
from .connection import WattsonAPI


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

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            api = WattsonAPI(
                base_url=user_input[CONF_API_URL],
                token=user_input[CONF_API_TOKEN],
            )
            try:
                household_id = await _detect_household_id(api)
                await api.close()

                return self.async_create_entry(
                    title="Wattson",
                    data={
                        **user_input,
                        CONF_HOUSEHOLD_ID: household_id,
                    },
                )
            except Exception:
                errors["base"] = "cannot_connect"
                await api.close()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_API_URL, default=DEFAULT_API_URL): str,
                vol.Required(CONF_API_TOKEN): str,
            }),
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
                    data={**user_input, CONF_HOUSEHOLD_ID: household_id},
                )
            except Exception:
                errors["base"] = "cannot_connect"
                await api.close()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_API_URL,
                    default=reconfigure_entry.data.get(CONF_API_URL, DEFAULT_API_URL),
                ): str,
                vol.Required(
                    CONF_API_TOKEN,
                    default=reconfigure_entry.data.get(CONF_API_TOKEN, ""),
                ): str,
            }),
            errors=errors,
        )
