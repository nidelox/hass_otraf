"""Client for the Trafiklab realtime API used to read Östgötatrafiken departures."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import aiohttp

API_BASE_URL = "https://realtime-api.trafiklab.se/v1"
REQUEST_TIMEOUT = 15

# All timestamps returned by the API are local Swedish time without offset.
TIMEZONE = ZoneInfo("Europe/Stockholm")


class OtrafError(Exception):
    """Base error for the Östgötatrafiken API client."""


class OtrafConnectionError(OtrafError):
    """Error raised when the API can't be reached or returns garbage."""


class OtrafAuthError(OtrafError):
    """Error raised when the API key is rejected."""


@dataclass(frozen=True)
class StopGroup:
    """A stop (rikshållplats or meta-stop) that departures can be read for."""

    id: str
    name: str
    area_type: str | None = None
    transport_modes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Departure:
    """A single departure from a stop."""

    line: str
    direction: str
    scheduled: datetime
    expected: datetime
    delay: int = 0
    canceled: bool = False
    is_realtime: bool = False
    platform: str | None = None
    transport_mode: str | None = None
    agency: str | None = None
    stop_name: str | None = None
    stop_id: str | None = None
    trip_id: str | None = None
    alerts: tuple[str, ...] = field(default_factory=tuple)


def parse_time(value: str | None) -> datetime | None:
    """Parse a timestamp from the API into an aware datetime."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TIMEZONE)
    return parsed


def parse_stop_group(data: dict[str, Any]) -> StopGroup:
    """Parse a stop group from the stop lookup API."""
    return StopGroup(
        id=str(data["id"]),
        name=str(data.get("name") or data["id"]),
        area_type=data.get("area_type"),
        transport_modes=tuple(data.get("transport_modes") or ()),
    )


def parse_departure(data: dict[str, Any]) -> Departure | None:
    """Parse a departure from the timetables API, or None if it is unusable."""
    scheduled = parse_time(data.get("scheduled"))
    if scheduled is None:
        return None
    expected = parse_time(data.get("realtime")) or scheduled

    route = data.get("route") or {}
    platform = (data.get("realtime_platform") or {}).get("designation") or (
        data.get("scheduled_platform") or {}
    ).get("designation")
    alerts = tuple(
        text
        for alert in data.get("alerts") or ()
        if (text := alert.get("title") or alert.get("text"))
    )

    return Departure(
        line=str(route.get("designation") or route.get("name") or ""),
        direction=str(
            route.get("direction") or (route.get("destination") or {}).get("name") or ""
        ),
        scheduled=scheduled,
        expected=expected,
        delay=int(data.get("delay") or 0),
        canceled=bool(data.get("canceled")),
        is_realtime=bool(data.get("is_realtime")),
        platform=platform,
        transport_mode=route.get("transport_mode"),
        agency=(data.get("agency") or {}).get("name"),
        stop_name=(data.get("stop") or {}).get("name"),
        stop_id=(data.get("stop") or {}).get("id"),
        trip_id=(data.get("trip") or {}).get("trip_id"),
        alerts=alerts,
    )


class OtrafApiClient:
    """Small async client for the Trafiklab realtime API."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        """Initialize the client."""
        self._session = session
        self._api_key = api_key

    async def _request(self, path: str) -> dict[str, Any]:
        """Perform a GET request and return the decoded JSON body."""
        url = f"{API_BASE_URL}/{path}"
        try:
            async with self._session.get(
                url,
                params={"key": self._api_key},
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
            ) as response:
                if response.status in (401, 403):
                    raise OtrafAuthError("Invalid API key")
                if response.status == 404:
                    return {}
                response.raise_for_status()
                data = await response.json(content_type=None)
        except OtrafError:
            raise
        except (TimeoutError, aiohttp.ClientError, ValueError) as err:
            raise OtrafConnectionError(f"Error communicating with API: {err}") from err

        if not isinstance(data, dict):
            raise OtrafConnectionError("Unexpected response from API")
        return data

    async def async_search_stops(self, query: str) -> list[StopGroup]:
        """Search for stops by name."""
        query = query.strip()
        if not query:
            return []
        data = await self._request(f"stops/name/{quote(query, safe='')}")
        return [
            parse_stop_group(item)
            for item in data.get("stop_groups") or ()
            if item.get("id") is not None
        ]

    async def async_get_departures(
        self, stop_id: str, start: datetime | None = None
    ) -> list[Departure]:
        """Return departures from a stop in a one-hour window."""
        path = f"departures/{quote(str(stop_id), safe='')}"
        if start is not None:
            path += f"/{start.astimezone(TIMEZONE):%Y-%m-%dT%H:%M}"
        data = await self._request(path)
        departures = [
            departure
            for item in data.get("departures") or ()
            if (departure := parse_departure(item)) is not None
        ]
        departures.sort(key=lambda departure: departure.expected)
        return departures
