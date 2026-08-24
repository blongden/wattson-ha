# Wattson Smart Energy for Home Assistant

Pulls device data, charge schedules, energy flows, and pricing from
[Wattson](https://app.askwattson.uk) into Home Assistant sensors. Lets you
view Wattson-optimised battery and EV data on your dashboards, and use its
price signals to trigger automations on other home devices.

## Installation

### HACS (recommended)

1. In Home Assistant, go to **HACS → Integrations → ⋮ → Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Install "Wattson Smart Energy", then restart Home Assistant.

### Manual

Copy `custom_components/wattson` into your Home Assistant `config/custom_components/`
directory and restart Home Assistant.

## Setup

1. In Home Assistant, go to **Settings → Devices & Services → Add Integration**
   and search for "Wattson".
2. Enter your Wattson API URL (`https://api.askwattson.uk`) and an API token,
   which you can generate in the Wattson app under **Settings → API Tokens**.

To update the URL or token later, open the integration's three-dot menu and
choose **Reconfigure**.

## Entities

For each linked device (EV, battery, charger, inverter), the integration
creates sensors for battery level, charging status, power, and (for
batteries) daily charged/discharged energy and trade-cycle profit. Household-level
sensors cover solar, grid, and house power, daily energy totals, and current/average
tariff pricing.

Data refreshes every minute (`cloud_polling`).

## Support

This is a personal project, provided as-is with no support guarantee. Issues
and PRs welcome at the repository's issue tracker.
