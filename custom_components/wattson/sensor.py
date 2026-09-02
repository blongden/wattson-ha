"""Sensor entities for Wattson integration."""

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WattsonCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Wattson sensors from a config entry."""
    coordinator: WattsonCoordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    # Wait for first data fetch
    await coordinator.async_config_entry_first_refresh()

    entities: list[SensorEntity] = []
    data = coordinator.data or {}

    # Per-device sensors
    for device_key, device_data in data.get("devices", {}).items():
        device = device_data.get("device", {})
        name = device.get("display_name", device_key)
        # Inverters with storage report device_type "inverter" + has_battery,
        # not device_type "battery" — both need the battery energy sensors.
        is_battery = device.get("device_type") == "battery" or bool(device.get("has_battery"))

        entities.extend([
            WattsonDeviceSensor(coordinator, device_key, name, "battery_level",
                               "Battery", PERCENTAGE, SensorDeviceClass.BATTERY),
            WattsonDeviceSensor(coordinator, device_key, name, "charging_status",
                               "Status", None, None),
            WattsonDeviceSensor(coordinator, device_key, name, "charger_power_kw",
                               "Power", UnitOfPower.KILO_WATT, SensorDeviceClass.POWER),
        ])

        # Battery daily energy (batteries only)
        if is_battery:
            entities.extend([
                WattsonDeviceSensor(coordinator, device_key, name, "charged_today_kwh",
                                   "Charged Today", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY),
                WattsonDeviceSensor(coordinator, device_key, name, "discharged_today_kwh",
                                   "Discharged Today", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY),
            ])

        # Schedule sensors
        entities.append(WattsonScheduleSensor(coordinator, device_key, name))

        # Battery-specific sensors
        if is_battery:
            entities.append(WattsonTradeCycleSensor(coordinator, device_key, name))

    # Household energy sensors
    if data.get("energy"):
        entities.extend([
            WattsonEnergySensor(coordinator, "solar_power", "Solar Power",
                                UnitOfPower.WATT, SensorDeviceClass.POWER, "solar_w"),
            WattsonEnergySensor(coordinator, "grid_power", "Grid Power",
                                UnitOfPower.WATT, SensorDeviceClass.POWER, "grid_w"),
            WattsonEnergySensor(coordinator, "house_power", "House Power",
                                UnitOfPower.WATT, SensorDeviceClass.POWER, "house_power_w"),
        ])

        # Energy totals (kWh) — these integrate into HA's Energy dashboard
        entities.extend([
            WattsonTotalsSensor(coordinator, "solar_energy", "Solar Energy Today",
                                UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, "solar_kwh"),
            WattsonTotalsSensor(coordinator, "grid_import", "Grid Import Today",
                                UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, "imported_kwh"),
            WattsonTotalsSensor(coordinator, "grid_export", "Grid Export Today",
                                UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, "exported_kwh"),
            WattsonTotalsSensor(coordinator, "consumption", "Consumption Today",
                                UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, "consumed_kwh"),
        ])

        # Price sensors — great for HA automations based on energy cost
        entities.extend([
            WattsonPriceSensor(coordinator, "tariff_now", "Tariff Now", "current_p"),
            WattsonPriceSensor(coordinator, "tariff_average", "Tariff Average", "average_p"),
            WattsonPriceSensor(coordinator, "effective_rate", "Effective Rate Today", "effective_p_per_kwh"),
            WattsonPriceSensor(coordinator, "effective_rate_week", "Effective Rate 7d Avg", "week_avg_effective_p"),
        ])

    async_add_entities(entities)


class WattsonDeviceSensor(CoordinatorEntity, SensorEntity):
    """A sensor that reads a field from a Wattson device."""

    def __init__(self, coordinator, device_key, device_name, field, label, unit, device_class):
        super().__init__(coordinator)
        self._device_key = device_key
        self._field = field
        self._attr_name = f"Wattson {device_name} {label}"
        self._attr_unique_id = f"wattson_{device_key}_{field}".replace("/", "_")
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        if device_class == SensorDeviceClass.ENERGY:
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif device_class in (SensorDeviceClass.POWER, SensorDeviceClass.BATTERY):
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        device_data = data.get("devices", {}).get(self._device_key, {})
        device = device_data.get("device", {})
        charge_state = device.get("charge_state", {})
        val = charge_state.get(self._field)
        # Daily energy counters are omitted from the API payload while still
        # zero; a missing value on an ENERGY sensor would read as "unknown"
        # and leave gaps in the Energy dashboard. Treat absent as 0.
        if val is None and self._attr_device_class == SensorDeviceClass.ENERGY:
            return 0.0
        return val


class WattsonScheduleSensor(CoordinatorEntity, SensorEntity):
    """Shows the current schedule action and plan summary."""

    def __init__(self, coordinator, device_key, device_name):
        super().__init__(coordinator)
        self._device_key = device_key
        self._attr_name = f"Wattson {device_name} Schedule"
        self._attr_unique_id = f"wattson_{device_key}_schedule".replace("/", "_")

    @property
    def native_value(self):
        """Return the current slot action."""
        data = self.coordinator.data or {}
        device_data = data.get("devices", {}).get(self._device_key, {})
        schedule = device_data.get("schedule", {})
        slots = schedule.get("slots", [])

        # Find current slot
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        current_slot = now.replace(minute=(now.minute // 30) * 30, second=0, microsecond=0)
        slot_str = current_slot.strftime("%Y-%m-%dT%H:%M:%SZ")

        for slot in slots:
            if slot.get("slot_time") == slot_str:
                return slot.get("action", "idle")
        return "idle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose plan summary as attributes."""
        data = self.coordinator.data or {}
        device_data = data.get("devices", {}).get(self._device_key, {})
        schedule = device_data.get("schedule", {})
        summary = schedule.get("plan_summary")

        attrs: dict[str, Any] = {}
        if summary:
            attrs["trigger"] = summary.get("Trigger", "")
            attrs["charge_slots"] = summary.get("ChargeCount", 0)
            attrs["saving_p"] = summary.get("SavingP") or summary.get("ProfitP", 0)
            attrs["effective_target_soc"] = summary.get("EffectiveTargetSoC", 0)
            if summary.get("LLMReview"):
                attrs["llm_review"] = summary["LLMReview"]

        slots = schedule.get("slots", [])
        attrs["total_slots"] = len(slots)
        attrs["dispatched"] = sum(1 for s in slots if s.get("status") == "sent")

        return attrs


class WattsonTradeCycleSensor(CoordinatorEntity, SensorEntity):
    """Shows today's trade cycle profit."""

    def __init__(self, coordinator, device_key, device_name):
        super().__init__(coordinator)
        self._device_key = device_key
        self._attr_name = f"Wattson {device_name} Trade Profit"
        self._attr_unique_id = f"wattson_{device_key}_trade_profit".replace("/", "_")
        self._attr_native_unit_of_measurement = "p"
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        device_data = data.get("devices", {}).get(self._device_key, {})
        cycles = device_data.get("trade_cycles", [])
        if cycles:
            return cycles[0].get("profit_p", 0)
        return 0


class WattsonEnergySensor(CoordinatorEntity, SensorEntity):
    """A sensor from household energy data (solar, grid, house power)."""

    def __init__(self, coordinator, sensor_id, label, unit, device_class, data_key):
        super().__init__(coordinator)
        self._data_key = data_key
        self._attr_name = f"Wattson {label}"
        self._attr_unique_id = f"wattson_energy_{sensor_id}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        energy = data.get("energy", {})
        current = energy.get("current", {}) if energy else {}
        return current.get(self._data_key)


class WattsonTotalsSensor(CoordinatorEntity, SensorEntity):
    """Energy totals from household data (solar, import, export, consumption kWh)."""

    def __init__(self, coordinator, sensor_id, label, unit, device_class, data_key):
        super().__init__(coordinator)
        self._data_key = data_key
        self._attr_name = f"Wattson {label}"
        self._attr_unique_id = f"wattson_totals_{sensor_id}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = SensorStateClass.TOTAL_INCREASING

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        energy = data.get("energy", {})
        totals = energy.get("totals", {}) if energy else {}
        val = totals.get(self._data_key)
        if val is not None:
            return round(val, 2)
        return None


class WattsonPriceSensor(CoordinatorEntity, SensorEntity):
    """Exposes tariff and effective pricing from the household price cache."""

    def __init__(self, coordinator, sensor_id, label, price_key):
        super().__init__(coordinator)
        self._price_key = price_key
        self._attr_name = f"Wattson {label}"
        self._attr_unique_id = f"wattson_price_{sensor_id}"
        self._attr_native_unit_of_measurement = "p/kWh"
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        energy = data.get("energy", {})
        price = energy.get("price", {}) if energy else {}
        val = price.get(self._price_key)
        if val is not None:
            return round(val, 1)
        return None
