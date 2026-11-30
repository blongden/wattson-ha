"""Tests for changing settings and for what push sends and logs.

Run from the folder containing custom_components: python3 -m unittest discover tests
"""

import asyncio
import importlib
import sys
import types
import unittest

import test_coordinator  # noqa: F401 - sets up the shared stubs


def _stub(name, **attrs):
    module = sys.modules.get(name) or types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    return module


class _ConfigFlow:
    def __init_subclass__(cls, **kwargs):
        pass

    def _get_reconfigure_entry(self):
        return self.entry

    def async_update_reload_and_abort(self, entry, data):
        return {"type": "abort", "data": data}

    def async_create_entry(self, title, data):
        return {"type": "create_entry", "data": data}

    def async_show_form(self, step_id, data_schema, errors):
        return {"type": "form", "step_id": step_id, "errors": errors}


def _key(name, default=None):
    return name


_stub("voluptuous", Schema=dict, Required=_key, Optional=_key, In=list)
_entries = _stub("homeassistant.config_entries", ConfigFlow=_ConfigFlow)
_stub("homeassistant", config_entries=_entries)
_stub("homeassistant.helpers.selector", EntitySelector=lambda c: c, EntitySelectorConfig=dict)
_stub(
    "homeassistant.const",
    UnitOfEnergy=types.SimpleNamespace(KILO_WATT_HOUR="kWh"),
    UnitOfPower=types.SimpleNamespace(WATT="W"),
)
_stub("homeassistant.util")
_stub("homeassistant.util.unit_conversion", EnergyConverter=object, PowerConverter=object)
_stub("aiohttp", WSMsgType=object, ClientWebSocketResponse=object)

config_flow = importlib.import_module("wattson.config_flow")
push_client = importlib.import_module("wattson.push_client")


class FakeAPI:
    devices = []
    error = None

    def __init__(self, base_url, token):
        pass

    async def get_devices(self):
        if self.error:
            raise self.error
        return self.devices

    async def close(self):
        pass


class ConfigFlowTest(unittest.TestCase):
    def setUp(self):
        config_flow.WattsonAPI = FakeAPI
        FakeAPI.error = None
        FakeAPI.devices = [
            {"manufacturer": "simulator", "household_id": "sim"},
            {"manufacturer": "acme", "household_id": "home"},
        ]
        self.flow = config_flow.WattsonConfigFlow()
        self.flow.entry = types.SimpleNamespace(data={
            "api_url": "old", "api_token": "old", "household_id": "old",
            "device_id": "d1", "device_token": "secret", "entity_battery_level": "sensor.soc",
        })

    def reconfigure(self):
        return asyncio.run(self.flow.async_step_reconfigure({"api_url": "new", "api_token": "new"}))

    def test_reconfigure_keeps_push_settings(self):
        self.assertEqual(self.reconfigure()["data"], {
            "api_url": "new", "api_token": "new", "household_id": "home",
            "device_id": "d1", "device_token": "secret", "entity_battery_level": "sensor.soc",
        })

    def test_reconfigure_keeps_household_if_none_found(self):
        FakeAPI.devices = []
        self.assertEqual(self.reconfigure()["data"]["household_id"], "old")

    def test_reconfigure_changes_nothing_if_connection_fails(self):
        FakeAPI.error = RuntimeError("down")
        result = self.reconfigure()
        self.assertEqual((result["type"], result["errors"]), ("form", {"base": "cannot_connect"}))

    def setup_with(self, **extra):
        return asyncio.run(self.flow.async_step_user({"api_url": "u", "api_token": "t", **extra}))

    def test_push_is_off_by_default(self):
        self.assertEqual(self.setup_with(), {
            "type": "create_entry",
            "data": {"api_url": "u", "api_token": "t", "household_id": "home"},
        })

    def test_push_asks_for_its_own_settings(self):
        self.assertEqual(self.setup_with(push_enabled=True)["step_id"], "push")


class PushTest(unittest.TestCase):
    def client(self, states, loop=None):
        hass = types.SimpleNamespace(
            states={
                name: types.SimpleNamespace(state=value, attributes={"unit_of_measurement": unit})
                for name, (value, unit) in states.items()
            },
            loop=loop,
        )
        return push_client.WattsonPushClient(
            hass, "wss://example.invalid", "SECRET", "d1",
            {"entity_battery_level": "soc", "entity_battery_power": "power"},
        )

    def sent(self, states):
        messages = []

        class Socket:
            async def send_json(self, message):
                messages.append(message)

        asyncio.run(self.client(states)._send_status(Socket()))
        return messages

    def test_unavailable_battery_level_is_not_sent_as_zero(self):
        self.assertEqual(self.sent({"soc": ("unavailable", "%"), "power": ("500", "W")}), [])

    def test_real_zero_is_sent(self):
        messages = self.sent({"soc": ("0", "%"), "power": ("-500", "W")})
        self.assertEqual(messages[0]["charge_state"], {
            "battery_level": 0, "charging_status": "discharging", "charger_power_kw": 0.5,
        })

    def test_connection_errors_never_log_the_token(self):
        client = self.client({})

        class Session:
            def ws_connect(self, url, heartbeat):
                client._stopped = True  # one attempt only
                error = RuntimeError(f"403, url='{url}'")
                error.status = 403
                raise error

        client._session = Session()
        with self.assertLogs(push_client._LOGGER, "WARNING") as logs:
            asyncio.run(client._run())
        output = "\n".join(logs.output)
        self.assertIn("403", output)
        self.assertNotIn("SECRET", output)


if __name__ == "__main__":
    unittest.main()
