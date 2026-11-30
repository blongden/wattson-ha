# Wattson for Home Assistant

Two independent things this integration does — use either or both:

1. **Pull** — read-only sensors for your Wattson devices, schedules, prices
   and household energy flows, polled from the Wattson API every minute.
2. **Push** — if you already have a battery/inverter linked in Home
   Assistant (via its own vendor integration), push its readings *to*
   Wattson and let Wattson's optimizer control it, without needing a
   dedicated Wattson integration for that inverter.

Push is for households whose inverter isn't one of Wattson's own supported
manufacturers (Tesla, Hypervolt, GivEnergy, SolisCloud, Ohme, Growatt,
FoxESS) but *is* already working in Home Assistant. It doesn't replace or
change how those directly-supported manufacturers work.

## Installation

### HACS (recommended)

1. In Home Assistant, go to **HACS → Integrations → ⋮ → Custom repositories**.
2. Add `https://github.com/blongden/wattson-ha` with category **Integration**.
3. Install "Wattson Smart Energy", then restart Home Assistant.

Install updates through HACS too. Don't copy files over a HACS install: HACS
won't know about the change and may overwrite it. Your existing configuration
and sensors are kept when you update.

### Manual

Copy `custom_components/wattson` into your Home Assistant `config/custom_components/`
directory and restart Home Assistant. Update it the same way.

Then go to **Settings → Devices & Services → Add Integration → Wattson**.

## Pull setup (read-only sensors)

Enter your Wattson API URL (defaults to the production API) and an API
token, generated from the Wattson app under **Settings → Device Tokens**.
That's it — sensors for your devices, schedule, and household energy appear
immediately. They update every minute, using one API request.

To change the URL or token later, open the integration's three-dot menu and
choose **Reconfigure**. Your push settings are kept.

## Push setup (experimental: control a Home Assistant-linked battery/inverter)

> **Experimental.** Push is off by default and hasn't been proven with a real
> battery. Test each script yourself and keep your inverter's own safeguards
> on. Don't rely on it to stop a battery discharging into an EV. If the battery
> level is unavailable, Wattson keeps the last status and may miss a change.

### 1. Link the device in the Wattson app

In the Wattson app, go to **Add a Device → Home Assistant**, choose
**Battery / Inverter storage** (or **Inverter (no storage)**), give it a
name, and create the link. Copy the **Device ID** and **Device Token** shown
— the token is only displayed once.

### 2. Enable push in the Home Assistant config flow

When first connecting the integration, tick **"Push data from this Home
Assistant to Wattson"**. Push is off unless you tick this. Reconfigure can't
turn it on yet, so an existing setup has to be removed and added again.
You'll be asked for:

| Field | What it is |
|---|---|
| WebSocket URL | Leave as default unless told otherwise |
| Device ID / Device Token | From step 1 |
| Device type | Battery / Inverter |
| Battery level entity | A `sensor` with `device_class: battery` (%) |
| Battery power entity | A `sensor` with `device_class: power` (W). **Sign convention: positive = charging, negative = discharging** — tick **"Invert battery power sign"** if your integration reports it the other way round |
| Solar / grid / house power entities | Optional — enables Wattson's household energy dashboard and solar-aware charging decisions |
| Solar / import / export energy-today entities | Optional — daily kWh counters, used in place of accumulating from power readings when available |

Unit conversion is handled automatically — Home Assistant already knows
each entity's native unit, so the integration converts to watts/kWh/percent
before sending, whatever unit your inverter integration reports in.

Once enabled, the integration pushes a status update roughly every 60
seconds, whether or not anything changed (a heartbeat). If the battery level
is unavailable, it doesn't send the battery's status until it's back.

### 3. Let Wattson control the device

Wattson sends five possible commands to a battery/inverter device:
`charge_start`, `charge_stop`, `hold_start`, `discharge_start`,
`discharge_stop`. For each one you want to support, define a Home Assistant
script named `script.wattson_<action>` (e.g. `script.wattson_hold_start`)
that calls whatever service your inverter's own integration provides.

See [`examples/scripts.yaml`](examples/scripts.yaml) for a template and
notes. You don't have to define all five — anything without a matching
script is logged and skipped, so a partial setup (e.g. just `hold_start`,
as a pure safety backstop) is safe. `hold_start` is the one worth defining
even if you don't want Wattson actively arbitraging: it's what the
household-wide safety net sends to force a battery to stop discharging
whenever an EV is physically charging elsewhere in the house.

Wattson never calls a Home Assistant device service directly — it only
ever triggers a script you've defined. That indirection is deliberate: it
keeps this integration working the same way regardless of which vendor
integration your inverter actually uses underneath, and means a command
Wattson sends can never surprise you with an effect you didn't explicitly
write into the script yourself.

## Coming later

- **EV charging control** via the same push mechanism (a Home Assistant
  EVSE integration acting as the device Wattson schedules) — the linking
  flow and wire protocol already support it; only the entity-mapping step
  and example scripts for EV actions (`charge_start`/`charge_stop`) are
  still to come.
- Passing a charge/discharge power or amperage target alongside a command
  (currently `charge_start`/`discharge_start` carry no numeric value — your
  script's own default rate is what's used).

## Support

This is a personal project, provided as-is with no support guarantee. Issues
and PRs are welcome on [GitHub](https://github.com/blongden/wattson-ha/issues).
