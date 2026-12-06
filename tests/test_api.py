"""Tests for the Trafiklab API client."""

from __future__ import annotations

from datetime import datetime, timezone
from http import HTTPStatus

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.otraf.api import (
    OtrafApiClient,
    OtrafAuthError,
    OtrafConnectionError,
    parse_departure,
    parse_time,
)

from .conftest import API_KEY, DEPARTURES_URL, SEARCH_URL, STOP_ID, STOP_NAME, utc


def test_parse_time() -> None:
    """Timestamps without offset are Swedish local time."""
    # Winter time (UTC+1) and summer time (UTC+2)
    assert parse_time("2026-12-06T17:30:00").utcoffset().total_seconds() == 3600
    assert parse_time("2026-06-06T17:30:00").utcoffset().total_seconds() == 7200
    assert parse_time(None) is None
    assert parse_time("garbage") is None


def test_parse_departure(departures_response) -> None:
    """A departure is parsed into the fields we expose."""
    raw = departures_response["departures"][1]
    departure = parse_departure(raw)
    assert departure is not None
    assert departure.line == "3"
    assert departure.direction == "Mjärdevi"
    assert departure.scheduled == utc(raw["scheduled"])
    assert departure.expected == utc(raw["realtime"])
    assert departure.delay == 120
    assert departure.platform == "A"
    assert departure.transport_mode == "BUS"
    assert departure.agency == "Östgötatrafiken"
    assert departure.is_realtime is True
    assert departure.canceled is False


def test_parse_departure_without_realtime() -> None:
    """Expected time falls back to the scheduled time."""
    departure = parse_departure(
        {"scheduled": "2026-12-06T17:30:00", "realtime": None, "route": {}}
    )
    assert departure is not None
    assert departure.expected == departure.scheduled
    assert departure.line == ""
    assert departure.platform is None
    assert parse_departure({"route": {}}) is None


async def test_search_stops(
    hass: HomeAssistant, aioclient_mock, search_response
) -> None:
    """Stops are searched by name."""
    aioclient_mock.get(SEARCH_URL, json=search_response)
    client = OtrafApiClient(async_get_clientsession(hass), API_KEY)
    stops = await client.async_search_stops(f" {STOP_NAME} ")
    assert [stop.id for stop in stops] == [STOP_ID, "740099999"]
    assert stops[0].name == STOP_NAME
    assert stops[0].transport_modes == ("BUS",)
    assert aioclient_mock.mock_calls[0][1].query["key"] == API_KEY
    assert await client.async_search_stops("  ") == []


async def test_get_departures_sorted(
    hass: HomeAssistant, aioclient_mock, departures_response
) -> None:
    """Departures are returned sorted by expected time."""
    aioclient_mock.get(DEPARTURES_URL, json=departures_response)
    client = OtrafApiClient(async_get_clientsession(hass), API_KEY)
    departures = await client.async_get_departures(STOP_ID)
    assert [d.line for d in departures] == ["3", "3", "13", "21"]
    assert departures[-1].canceled is True
    assert departures[-1].alerts == ("Inställd",)


async def test_get_departures_at_time(hass: HomeAssistant, aioclient_mock) -> None:
    """Future window times are formatted in Swedish local time."""
    aioclient_mock.get(f"{DEPARTURES_URL}/2026-12-06T19:00", json={"departures": []})
    client = OtrafApiClient(async_get_clientsession(hass), API_KEY)
    assert await client.async_get_departures(
        STOP_ID, datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
    ) == []


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": HTTPStatus.UNAUTHORIZED}, OtrafAuthError),
        ({"status": HTTPStatus.FORBIDDEN}, OtrafAuthError),
        ({"status": HTTPStatus.INTERNAL_SERVER_ERROR}, OtrafConnectionError),
        ({"text": "not json"}, OtrafConnectionError),
        ({"json": ["not", "a", "dict"]}, OtrafConnectionError),
    ],
)
async def test_errors(hass: HomeAssistant, aioclient_mock, kwargs, error) -> None:
    """HTTP errors are translated to client errors."""
    aioclient_mock.get(DEPARTURES_URL, **kwargs)
    client = OtrafApiClient(async_get_clientsession(hass), API_KEY)
    with pytest.raises(error):
        await client.async_get_departures(STOP_ID)
