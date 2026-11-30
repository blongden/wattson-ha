"""Constants for the Wattson integration."""

DOMAIN = "wattson"

CONF_API_URL = "api_url"
CONF_API_TOKEN = "api_token"
CONF_HOUSEHOLD_ID = "household_id"

# Custom domains, not the raw execute-api hostnames — those change if the
# API Gateway resources are ever recreated, the custom domains don't.
DEFAULT_API_URL = "https://api.askwattson.uk"

# Push integration (data-out / command-in) — separate from the read-only
# REST polling above. Configured as its own optional config entry step
# because it requires a device-scoped token and entity mapping, not the
# household-scoped API token used for pull sensors.
CONF_PUSH_ENABLED = "push_enabled"
CONF_WS_URL = "ws_url"
CONF_DEVICE_ID = "device_id"
CONF_DEVICE_TOKEN = "device_token"
CONF_DEVICE_TYPE = "device_type"
CONF_ENTITY_BATTERY_LEVEL = "entity_battery_level"
CONF_ENTITY_SOLAR_POWER = "entity_solar_power"
CONF_ENTITY_GRID_POWER = "entity_grid_power"
CONF_ENTITY_HOUSE_POWER = "entity_house_power"
CONF_ENTITY_BATTERY_POWER = "entity_battery_power"
CONF_ENTITY_SOLAR_KWH_TODAY = "entity_solar_kwh_today"
CONF_ENTITY_IMPORT_KWH_TODAY = "entity_import_kwh_today"
CONF_ENTITY_EXPORT_KWH_TODAY = "entity_export_kwh_today"

DEVICE_TYPE_BATTERY = "battery"
DEVICE_TYPE_INVERTER = "inverter"
DEVICE_TYPE_EV = "ev"

DEFAULT_WS_URL = "wss://ws.askwattson.uk"
PUSH_INTERVAL_SECONDS = 60
