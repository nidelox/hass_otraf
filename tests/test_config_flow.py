"""Tests for the Östgötatrafiken config flow."""

from __future__ import annotations

from http import HTTPStatus

from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.otraf.const import (
    CONF_DEPARTURES,
    CONF_LINES,
    CONF_SEARCH,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DOMAIN,
)

from .conftest import API_KEY, DEPARTURES_URL, SEARCH_URL, STOP_ID, STOP_NAME


async def test_user_flow(hass: HomeAssistant, aioclient_mock, search_response) -> None:
    """The user searches for a stop and picks one of the results."""
    aioclient_mock.get(SEARCH_URL, json=search_response)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, CONF_SEARCH: STOP_NAME}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "stop"

    aioclient_mock.get(DEPARTURES_URL, json={"departures": []})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_STOP_ID: STOP_ID}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == STOP_NAME
    assert result["data"] == {
        CONF_API_KEY: API_KEY,
        CONF_STOP_ID: STOP_ID,
        CONF_STOP_NAME: STOP_NAME,
    }
    assert result["options"] == {CONF_DEPARTURES: 5, CONF_LINES: ""}
    assert result["result"].unique_id == STOP_ID


async def test_user_flow_errors(
    hass: HomeAssistant, aioclient_mock, search_response
) -> None:
    """Errors are shown in the form and the user can retry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    aioclient_mock.get(SEARCH_URL, status=HTTPStatus.UNAUTHORIZED)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "bad", CONF_SEARCH: STOP_NAME}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(SEARCH_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, CONF_SEARCH: STOP_NAME}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(SEARCH_URL, json={"stop_groups": []})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, CONF_SEARCH: STOP_NAME}
    )
    assert result["errors"] == {CONF_SEARCH: "no_stops"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(SEARCH_URL, json=search_response)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, CONF_SEARCH: STOP_NAME}
    )
    assert result["step_id"] == "stop"


async def test_already_configured(
    hass: HomeAssistant, aioclient_mock, search_response
) -> None:
    """The same stop can't be added twice."""
    MockConfigEntry(domain=DOMAIN, unique_id=STOP_ID, data={}).add_to_hass(hass)
    aioclient_mock.get(SEARCH_URL, json=search_response)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: API_KEY, CONF_SEARCH: STOP_NAME}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_STOP_ID: STOP_ID}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow(
    hass: HomeAssistant, aioclient_mock, empty_future_departures
) -> None:
    """The number of departures and line filter can be changed."""
    aioclient_mock.get(DEPARTURES_URL, json={"departures": []})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=STOP_ID,
        data={CONF_API_KEY: API_KEY, CONF_STOP_ID: STOP_ID, CONF_STOP_NAME: STOP_NAME},
        options={CONF_DEPARTURES: 5, CONF_LINES: ""},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DEPARTURES: 3, CONF_LINES: " 3, 13 "}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_DEPARTURES: 3, CONF_LINES: "3, 13"}


async def test_reauth_flow(hass: HomeAssistant, aioclient_mock) -> None:
    """A rejected API key can be replaced."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=STOP_ID,
        data={CONF_API_KEY: "old", CONF_STOP_ID: STOP_ID, CONF_STOP_NAME: STOP_NAME},
    )
    entry.add_to_hass(hass)
    aioclient_mock.get(DEPARTURES_URL, json={"departures": []})

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_KEY: "new"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "new"
