"""Data update coordinator for the Östgötatrafiken integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Departure, OtrafApiClient, OtrafAuthError, OtrafError
from .const import CONF_LINES, CONF_STOP_ID, DOMAIN, SCAN_INTERVAL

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

    async def _async_update_data(self) -> list[Departure]:
        """Fetch departures from the API."""
        try:
            departures = await self.client.async_get_departures(self.stop_id)
        except OtrafAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except OtrafError as err:
            raise UpdateFailed(str(err)) from err

        lines = parse_lines(self.config_entry.options.get(CONF_LINES))
        now = dt_util.now()
        return [
            departure
            for departure in departures
            if departure.expected >= now
            and (not lines or departure.line.casefold() in lines)
        ]
