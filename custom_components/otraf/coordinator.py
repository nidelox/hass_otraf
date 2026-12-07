"""Data update coordinator for the Östgötatrafiken integration."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Departure, OtrafApiClient, OtrafAuthError, OtrafError
from .const import (
    CONF_DEPARTURES,
    CONF_LINES,
    CONF_STOP_ID,
    DEFAULT_DEPARTURES,
    DEPARTURE_LOOKAHEAD_HOURS,
    DOMAIN,
    SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type OtrafConfigEntry = ConfigEntry[OtrafCoordinator]


def parse_lines(value: str | None) -> set[str]:
    """Parse a comma separated list of line numbers."""
    if not value:
        return set()
    return {line.strip().casefold() for line in value.split(",") if line.strip()}


class OtrafCoordinator(DataUpdateCoordinator[list[Departure]]):
    """Fetch upcoming departures for a stop."""

    config_entry: OtrafConfigEntry

    def __init__(self, hass: HomeAssistant, entry: OtrafConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.data[CONF_STOP_ID]}",
            update_interval=SCAN_INTERVAL,
        )
        self.stop_id: str = entry.data[CONF_STOP_ID]
        self.client = OtrafApiClient(
            async_get_clientsession(hass), entry.data[CONF_API_KEY]
        )
        self._departure_windows: dict[datetime, list[Departure]] = {}

    async def _async_update_data(self) -> list[Departure]:
        """Fetch departures from the API."""
        lines = parse_lines(self.config_entry.options.get(CONF_LINES))
        count = int(self.config_entry.options.get(CONF_DEPARTURES, DEFAULT_DEPARTURES))
        now = dt_util.utcnow()
        first_window_start = now.replace(minute=0, second=0, microsecond=0)
        future_starts = {
            first_window_start + timedelta(hours=hour)
            for hour in range(1, DEPARTURE_LOOKAHEAD_HOURS)
        }
        self._departure_windows = {
            start: window
            for start, window in self._departure_windows.items()
            if start in future_starts
        }
        departures: list[Departure] = []
        seen: set[Departure | tuple[str, datetime, str | None, str | None]] = set()
        try:
            for hour in range(DEPARTURE_LOOKAHEAD_HOURS):
                window_end: datetime
                if hour == 0:
                    window = await self.client.async_get_departures(self.stop_id, None)
                    window_end = now + timedelta(hours=1)
                else:
                    window_start = first_window_start + timedelta(hours=hour)
                    window_end = window_start + timedelta(hours=1)
                    if window_start not in self._departure_windows:
                        self._departure_windows[window_start] = (
                            await self.client.async_get_departures(
                                self.stop_id, window_start
                            )
                        )
                    window = self._departure_windows[window_start]
                keys = {
                    departure: (
                        (
                            departure.trip_id,
                            departure.scheduled,
                            departure.stop_id,
                            departure.agency,
                        )
                        if departure.trip_id
                        else departure
                    )
                    for departure in window
                }
                departures.extend(
                    departure
                    for departure in window
                    if keys[departure] not in seen
                    and departure.expected >= now
                    and (hour == 0 or departure.expected >= now + timedelta(hours=1))
                    and (not lines or departure.line.casefold() in lines)
                )
                seen.update(keys.values())
                departures.sort(key=lambda departure: departure.expected)
                if (
                    len(departures) >= count
                    and departures[count - 1].expected
                    < window_end
                ):
                    break
        except OtrafAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except OtrafError as err:
            raise UpdateFailed(str(err)) from err
        return departures[:count]
