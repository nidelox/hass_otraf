"""Tests for the Östgötatrafiken departure sensors."""

from __future__ import annotations

from http import HTTPStatus
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.otraf.api import OtrafConnectionError, parse_departure
from custom_components.otraf.const import (
    CONF_DEPARTURES,
    CONF_LINES,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DOMAIN,
)

from .conftest import API_KEY, DEPARTURES_URL, STOP_ID, STOP_NAME, make_departure, utc


def _entry(**options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=STOP_NAME,
        unique_id=STOP_ID,
        data={CONF_API_KEY: API_KEY, CONF_STOP_ID: STOP_ID, CONF_STOP_NAME: STOP_NAME},
        options={CONF_DEPARTURES: 3, CONF_LINES: "", **options},
    )


async def test_departure_sensors(
    hass: HomeAssistant, aioclient_mock, departures_response
) -> None:
    """The next departures are shown, already departed ones are skipped."""
    aioclient_mock.get(DEPARTURES_URL, json=departures_response)
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    raw = departures_response["departures"]
    first = hass.states.get("sensor.byttsatter_departure_1")
    assert first is not None
    assert first.state == utc(raw[1]["realtime"]).isoformat()
    assert first.attributes["line"] == "3"
    assert first.attributes["direction"] == "Mjärdevi"
    assert first.attributes["delay_minutes"] == 2
    assert first.attributes["platform"] == "A"
    assert first.attributes["device_class"] == "timestamp"
    assert first.attributes["icon"] == "mdi:bus"
    assert first.attributes["attribution"] == "Data from Trafiklab.se"

    second = hass.states.get("sensor.byttsatter_departure_2")
    assert second.attributes["line"] == "13"
    assert second.attributes["direction"] == "Lambohov"

    third = hass.states.get("sensor.byttsatter_departure_3")
    assert third.attributes["line"] == "21"
    assert third.attributes["canceled"] is True
    assert third.attributes["alerts"] == ["Inställd"]

    assert hass.states.get("sensor.byttsatter_departure_4") is None


async def test_line_filter(
    hass: HomeAssistant, aioclient_mock, departures_response, empty_future_departures
) -> None:
    """Only the configured lines are shown."""
    aioclient_mock.get(DEPARTURES_URL, json=departures_response)
    entry = _entry(**{CONF_LINES: "13, 21"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.byttsatter_departure_1").attributes["line"] == "13"
    assert hass.states.get("sensor.byttsatter_departure_2").attributes["line"] == "21"
    third = hass.states.get("sensor.byttsatter_departure_3")
    assert third.state == STATE_UNKNOWN
    assert "line" not in third.attributes


async def test_searches_later_windows_for_matching_departures(
    hass: HomeAssistant,
) -> None:
    """Later windows fill sensors, excluding duplicates and filtered lines."""
    first_raw = make_departure("13", "A", 10)
    first = parse_departure(first_raw)
    repeated = parse_departure({**first_raw, "delay": 60})
    later = parse_departure(make_departure("13", "B", 80))
    last = parse_departure(make_departure("13", "C", 190))
    ignored = parse_departure(make_departure("3", "D", 120))
    entry = _entry(**{CONF_LINES: "13"})
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        side_effect=[[first], [repeated, later], [ignored], [last]],
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert fetch.call_count == 4
    assert fetch.call_args_list[0].args == (STOP_ID, None)
    starts = [call.args[1] for call in fetch.call_args_list[1:]]
    assert (starts[1] - starts[0]).total_seconds() == 3600
    assert (starts[2] - starts[1]).total_seconds() == 3600
    for index, direction in enumerate(("A", "B", "C"), 1):
        state = hass.states.get(f"sensor.byttsatter_departure_{index}")
        assert state.attributes["direction"] == direction


async def test_stops_search_after_enough_departures(hass: HomeAssistant) -> None:
    """No later windows are requested when enough departures are available."""
    departures = [
        parse_departure(make_departure(str(index), "A", index * 5))
        for index in range(1, 4)
    ]
    entry = _entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        return_value=departures,
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert fetch.call_count == 1


async def test_delayed_departure_does_not_hide_earlier_later_window(
    hass: HomeAssistant,
) -> None:
    """A later window can contain departures earlier than a delayed one."""
    delayed = parse_departure(make_departure("1", "A", 50, delay=30))
    earlier = parse_departure(make_departure("2", "B", 65))
    entry = _entry(**{CONF_DEPARTURES: 1})
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        side_effect=[[delayed], [earlier]],
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert fetch.call_count == 2
    assert hass.states.get("sensor.byttsatter_departure_1").attributes["line"] == "2"


async def test_refresh_reuses_cached_later_departure_sensors(
    hass: HomeAssistant,
) -> None:
    """Only the nearest-hour window is queried again on refresh."""
    first = parse_departure(make_departure("1", "A", 10))
    later = parse_departure(make_departure("2", "B", 70))
    entry = _entry(**{CONF_DEPARTURES: 2})
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        side_effect=[[first], [later], [first]],
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get("sensor.byttsatter_departure_2").attributes["line"] == "2"
        assert fetch.call_count == 2
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
    assert fetch.call_count == 3
    assert fetch.call_args_list[-1].args == (STOP_ID, None)
    assert hass.states.get("sensor.byttsatter_departure_2").attributes["line"] == "2"


async def test_no_departures_stops_after_four_hours(hass: HomeAssistant) -> None:
    """A sparse timetable does not cause unbounded requests."""
    entry = _entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        return_value=[],
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert fetch.call_count == 4
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
    assert fetch.call_count == 5
    assert hass.states.get("sensor.byttsatter_departure_1").state == STATE_UNKNOWN


async def test_later_window_error_retries_setup(hass: HomeAssistant) -> None:
    """A later window failing does not silently return a partial board."""
    entry = _entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.otraf.api.OtrafApiClient.async_get_departures",
        side_effect=[[], OtrafConnectionError("failed")],
    ):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_retry_on_error(hass: HomeAssistant, aioclient_mock) -> None:
    """Setup is retried when the API can't be reached."""
    aioclient_mock.get(DEPARTURES_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_error(hass: HomeAssistant, aioclient_mock) -> None:
    """A rejected API key starts a reauth flow."""
    aioclient_mock.get(DEPARTURES_URL, status=HTTPStatus.UNAUTHORIZED)
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_unload(hass: HomeAssistant, aioclient_mock, departures_response) -> None:
    """The entry can be unloaded."""
    aioclient_mock.get(DEPARTURES_URL, json=departures_response)
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_fewer_departures_removes_sensors(
    hass: HomeAssistant, aioclient_mock, departures_response
) -> None:
    """Lowering the number of departures removes the extra sensors."""
    aioclient_mock.get(DEPARTURES_URL, json=departures_response)
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.byttsatter_departure_3") is not None

    hass.config_entries.async_update_entry(
        entry, options={CONF_DEPARTURES: 1, CONF_LINES: ""}
    )
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get("sensor.byttsatter_departure_1") is not None
    assert registry.async_get("sensor.byttsatter_departure_2") is None
    assert registry.async_get("sensor.byttsatter_departure_3") is None
