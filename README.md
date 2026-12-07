# hass_otraf
Home Assistant timetable integration for Östgötatrafiken 

Shows the next departures (bus, tram, train) from a stop in Östgötatrafiken's network, similar
to the departure boards at `https://avgangar.ostgotatrafiken.se/<stop>` (for example
[Byttsätter](https://avgangar.ostgotatrafiken.se/byttsatter)).

## Data source

The departures come from the [Trafiklab realtime APIs](https://www.trafiklab.se/api/our-apis/trafiklab-realtime-apis/).
These are the official open-data APIs for Swedish public transport, including Östgötatrafiken (`otraf`).
They return both scheduled and real-time departure times. The integration uses:

* `GET https://realtime-api.trafiklab.se/v1/stops/name/{name}?key=…` to find the stop
* `GET https://realtime-api.trafiklab.se/v1/departures/{stop id}[/{time}]?key=…` for one-hour departure windows

The API is free, but you need an API key:

1. Create an account at [trafiklab.se](https://www.trafiklab.se/).
2. Create a project and add the **Trafiklab Realtime APIs** to it.
3. Copy the API key.

The Trafiklab API caches departure boards for 60 seconds, so the integration polls once a minute.
The integration refreshes the nearest-hour board each minute and searches up to four hours ahead,
stopping when it has enough matching departures. Further-ahead windows are cached and reused because
their timetable data is treated as static until it enters the nearest hour. For one stop this is
approximately 45,000 requests per month, plus occasional requests for uncached future windows. Check
that this fits the quota of your Trafiklab key if you add many stops.

## Installation

### HACS

Add this repository as a custom repository (type *Integration*) in HACS, install **Östgötatrafiken** and
restart Home Assistant.

### Manual

Copy `custom_components/otraf` to the `custom_components` folder in your Home Assistant configuration
directory and restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration** and search for **Östgötatrafiken**.
2. Enter your Trafiklab API key and the name of the stop, for example `Byttsätter`.
3. Pick the correct stop from the list of matches.

Add the integration once for each stop you want to follow. Each stop becomes a device.

### Options

Click **Configure** on the integration to change:

* **Number of departures to show**: how many departure sensors to create (1–20, default 5).
* **Only show these lines**: a comma separated list of line numbers, for example `3, 13`. Leave it empty to
  show all lines.

## Entities

Each stop gets the sensors `Departure 1` … `Departure N`. Each sensor is a timestamp sensor holding the
expected departure time, which is the real-time estimate when there is one and the scheduled time otherwise.
Home Assistant shows it as, for example, "in 4 minutes". Departures that have already left are skipped.
If fewer than the configured number of departures are found within four hours, the remaining sensors are unknown.

Attributes:

| Attribute        | Description                                       |
|------------------|---------------------------------------------------|
| `line`           | Line number, e.g. `3`                             |
| `direction`      | Where the vehicle is heading                      |
| `scheduled`      | Scheduled departure time                          |
| `expected`       | Expected (real-time) departure time               |
| `delay_minutes`  | Delay in minutes (negative if early)              |
| `canceled`       | `true` if the departure is cancelled              |
| `realtime`       | `true` if the time is based on real-time data     |
| `platform`       | Stop position / platform, e.g. `A`                |
| `transport_mode` | `BUS`, `TRAM`, `TRAIN`, …                         |
| `agency`         | Traffic authority, e.g. `Östgötatrafiken`         |
| `alerts`         | Traffic alerts for the departure                  |

### Example dashboard card

```yaml
type: markdown
title: Byttsätter
content: >
  {% for i in range(1, 6) %}
  {% set s = 'sensor.byttsatter_departure_' ~ i %}
  {% if states(s) not in ['unknown', 'unavailable'] %}
  **{{ state_attr(s, 'line') }}** {{ state_attr(s, 'direction') }} –
  {{ as_timestamp(states(s)) | timestamp_custom('%H:%M') }}
  {% if state_attr(s, 'canceled') %}(inställd){% elif state_attr(s, 'delay_minutes') %}(+{{ state_attr(s, 'delay_minutes') }} min){% endif %}
  {% endif %}
  {% endfor %}
```

## Development

```bash
pip install -r requirements_test.txt
pytest
```

Data from Trafiklab.se (CC-BY).
