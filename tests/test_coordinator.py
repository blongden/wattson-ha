"""Tests for how the coordinator fetches data.

Run from the folder containing custom_components: python3 -m unittest discover tests

Home Assistant and aiohttp aren't needed: both are replaced with minimal stubs.
"""

import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path

COMPONENT = Path(__file__).parent.parent / "custom_components" / "wattson"


def _stub(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module


class _Coordinator:
    def __class_getitem__(cls, _):
        return cls

    def __init__(self, *args, **kwargs):
        pass


_stub("aiohttp", ClientSession=object)
_stub("homeassistant")
_stub("homeassistant.core", HomeAssistant=object)
_stub("homeassistant.helpers")
_stub("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=_Coordinator)
# Register the package without running its __init__, which needs the real thing.
_stub("wattson", __path__=[str(COMPONENT)])

WattsonAPI = importlib.import_module("wattson.connection").WattsonAPI
WattsonCoordinator = importlib.import_module("wattson.coordinator").WattsonCoordinator

BATTERY = {"manufacturer": "acme", "device_id": "bat", "device_type": "battery"}
CAR = {"manufacturer": "acme", "device_id": "car"}


class FakeAPI(WattsonAPI):
    """Replaces HTTP requests with canned responses."""

    def __init__(self, responses):
        super().__init__("https://example.invalid", "token")
        self.responses = responses
        self.calls = []

    async def _get(self, path, params=None):
        self.calls.append((path, params))
        response = self.responses[path]
        if isinstance(response, Exception):
            raise response
        return response


def fetch(api, household_id="h1"):
    coordinator = WattsonCoordinator(None, api, household_id)
    return asyncio.run(coordinator._async_update_data())


class CoordinatorTest(unittest.TestCase):
    def test_summary_needs_one_request(self):
        energy = {"current": {"solar_w": 5}, "totals": {}, "price": {"current_p": 12}}
        schedule = {"slots": [{"action": "charge"}]}
        api = FakeAPI({"/devices": {
            "devices": [BATTERY, CAR, {"device_id": "no-manufacturer"}],
            "schedules": {"acme/bat": schedule},
            "energy": energy,
        }})

        data = fetch(api)

        self.assertEqual(api.calls, [("/devices", {"view": "summary", "household_id": "h1"})])
        self.assertEqual(data, {
            "devices": {
                "acme/bat": {"device": BATTERY, "schedule": schedule},
                # No schedule was returned, so its sensors fall back to idle.
                "acme/car": {"device": CAR, "schedule": {}},
            },
            "energy": energy,
        })

    def test_summary_without_household_or_energy(self):
        api = FakeAPI({"/devices": {"devices": [CAR], "schedules": {}}})

        data = fetch(api, household_id="")

        self.assertEqual(api.calls, [("/devices", {"view": "summary"})])
        self.assertIsNone(data["energy"])

    def test_older_server_falls_back_without_refetching_devices(self):
        api = FakeAPI({
            "/devices": [BATTERY, CAR],
            "/devices/acme/bat/schedule": {"slots": []},
            "/devices/acme/car/schedule": RuntimeError("unavailable"),
            "/households/h1/energy": {"current": {"solar_w": 5}},
        })

        data = fetch(api)

        self.assertEqual([path for path, _ in api.calls], [
            "/devices",
            "/devices/acme/bat/schedule",
            "/devices/acme/car/schedule",
            "/households/h1/energy",
        ])
        self.assertEqual(data["devices"]["acme/bat"], {"device": BATTERY, "schedule": {"slots": []}})
        self.assertEqual(data["devices"]["acme/car"], {"device": CAR, "schedule": {}})
        self.assertEqual(data["energy"], {"current": {"solar_w": 5}})

    def test_failed_request_is_reported(self):
        # Home Assistant marks the sensors unavailable, as it did before.
        with self.assertRaises(RuntimeError):
            fetch(FakeAPI({"/devices": RuntimeError("down")}))


if __name__ == "__main__":
    unittest.main()
