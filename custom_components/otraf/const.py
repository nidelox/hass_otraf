"""Constants for the Östgötatrafiken integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "otraf"

CONF_STOP_ID: Final = "stop_id"
CONF_STOP_NAME: Final = "stop_name"
CONF_SEARCH: Final = "search"
CONF_DEPARTURES: Final = "departures"
CONF_LINES: Final = "lines"

DEFAULT_DEPARTURES: Final = 5
MAX_DEPARTURES: Final = 20
DEPARTURE_LOOKAHEAD_HOURS: Final = 4

# The Trafiklab Timetables API caches departure boards for 60 seconds, so
# polling more often would not give fresher data.
SCAN_INTERVAL: Final = timedelta(seconds=60)

ATTRIBUTION: Final = "Data from Trafiklab.se"
