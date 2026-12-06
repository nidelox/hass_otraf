"""Tests for the Östgötatrafiken departure sensors."""

from __future__ import annotations

from http import HTTPStatus

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.otraf.const import (
    CONF_DEPARTURES,
    CONF_LINES,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DOMAIN,
)

from .conftest import API_KEY, DEPARTURES_URL, STOP_ID, STOP_NAME, utc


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
    hass: HomeAssistant, aioclient_mock, departures_response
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
