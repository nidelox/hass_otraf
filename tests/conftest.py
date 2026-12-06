"""Fixtures for the Östgötatrafiken tests."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.util import dt as dt_util

from custom_components.otraf.api import API_BASE_URL, TIMEZONE

API_KEY = "test-key"
STOP_ID = "740012345"
STOP_NAME = "Byttsätter"

SEARCH_URL = f"{API_BASE_URL}/stops/name/Byttsätter"
DEPARTURES_URL = f"{API_BASE_URL}/departures/{STOP_ID}"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations in all tests."""
    return


@pytest.fixture
def empty_future_departures(aioclient_mock):
    """Return no departures for future one-hour windows."""
    aioclient_mock.get(
        re.compile(rf"{re.escape(DEPARTURES_URL)}/\d{{4}}-\d\d-\d\dT\d\d:\d\d"),
        json={"departures": []},
    )


def _local(minutes: int) -> str:
    """Return a naive Stockholm timestamp `minutes` from now, like the API does."""
    moment = dt_util.now().astimezone(TIMEZONE) + timedelta(minutes=minutes)
    return moment.replace(tzinfo=None, microsecond=0).isoformat()


def make_departure(
    line: str, direction: str, minutes: int, delay: int = 0, **extra: Any
) -> dict[str, Any]:
    """Build a departure object as returned by the Trafiklab API."""
    departure = {
        "scheduled": _local(minutes),
        "realtime": _local(minutes + delay),
        "delay": delay * 60,
        "canceled": False,
        "route": {
            "name": f"Linje {line}",
            "designation": line,
            "transport_mode_code": 700,
            "transport_mode": "BUS",
            "direction": direction,
            "origin": {"id": "1", "name": "Origin"},
            "destination": {"id": "2", "name": direction},
        },
        "trip": {"trip_id": f"trip-{line}-{minutes}", "start_date": "2026-12-06"},
        "agency": {"id": "1", "name": "Östgötatrafiken", "operator": "Nobina"},
        "stop": {"id": "1", "name": STOP_NAME, "lat": 58.4, "lon": 15.6},
        "scheduled_platform": {"id": "1", "designation": "A"},
        "realtime_platform": None,
        "alerts": [],
        "is_realtime": delay != 0,
    }
    departure.update(extra)
    return departure


@pytest.fixture
def departures_response() -> dict[str, Any]:
    """Return a departures response."""
    return {
        "timestamp": _local(0),
        "query": {"queryTime": _local(0), "query": STOP_ID},
        "stops": [{"id": "1", "name": STOP_NAME}],
        "departures": [
            make_departure("13", "Lambohov", 12),
            make_departure("3", "Mjärdevi", 5, delay=2),
            make_departure("3", "Gottfridsberg", -5),
            make_departure(
                "21",
                "Ryd",
                20,
                canceled=True,
                alerts=[{"type": "OTHER_CAUSE", "title": "Inställd", "text": "x"}],
            ),
        ],
    }


@pytest.fixture
def search_response() -> dict[str, Any]:
    """Return a stop lookup response."""
    return {
        "timestamp": "2026-12-06T17:00:00",
        "query": {"queryTime": "2026-12-06T17:00:00", "query": STOP_NAME},
        "stop_groups": [
            {
                "id": STOP_ID,
                "name": STOP_NAME,
                "area_type": "RIKSHALLPLATS",
                "average_daily_stop_times": 120.5,
                "transport_modes": ["BUS"],
                "stops": [{"id": "1", "name": STOP_NAME, "lat": 58.4, "lon": 15.6}],
            },
            {
                "id": "740099999",
                "name": "Byttsätter Norra",
                "area_type": "RIKSHALLPLATS",
                "transport_modes": ["BUS"],
                "stops": [],
            },
        ],
    }


def utc(value: str) -> datetime:
    """Parse a naive Stockholm timestamp to UTC."""
    return (
        datetime.fromisoformat(value).replace(tzinfo=TIMEZONE).astimezone(dt_util.UTC)
    )
