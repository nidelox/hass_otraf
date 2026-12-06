"""Config flow for the Östgötatrafiken integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_API_KEY
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import OtrafApiClient, OtrafAuthError, OtrafError, StopGroup
from .const import (
    CONF_DEPARTURES,
    CONF_LINES,
    CONF_SEARCH,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DEFAULT_DEPARTURES,
    DOMAIN,
    MAX_DEPARTURES,
)

_LOGGER = logging.getLogger(__name__)

API_KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _stop_label(stop: StopGroup) -> str:
    """Return a human readable label for a stop."""
    if stop.transport_modes:
        modes = ", ".join(mode.lower() for mode in stop.transport_modes)
        return f"{stop.name} ({modes})"
    return stop.name


class OtrafConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Östgötatrafiken."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow."""
        self._api_key: str | None = None
        self._stops: dict[str, StopGroup] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the API key and the name of the stop."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = OtrafApiClient(
                async_get_clientsession(self.hass), user_input[CONF_API_KEY]
            )
            try:
                stops = await client.async_search_stops(user_input[CONF_SEARCH])
            except OtrafAuthError:
                errors["base"] = "invalid_auth"
            except OtrafError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                if not stops:
                    errors[CONF_SEARCH] = "no_stops"
                else:
                    self._api_key = user_input[CONF_API_KEY]
                    self._stops = {stop.id: stop for stop in stops}
                    return await self.async_step_stop()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_API_KEY): API_KEY_SELECTOR,
                        vol.Required(CONF_SEARCH): str,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_stop(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick one of the matching stops."""
        if user_input is not None:
            stop = self._stops[user_input[CONF_STOP_ID]]
            await self.async_set_unique_id(stop.id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=stop.name,
                data={
                    CONF_API_KEY: self._api_key,
                    CONF_STOP_ID: stop.id,
                    CONF_STOP_NAME: stop.name,
                },
                options={CONF_DEPARTURES: DEFAULT_DEPARTURES, CONF_LINES: ""},
            )

        options = [
            SelectOptionDict(value=stop.id, label=_stop_label(stop))
            for stop in self._stops.values()
        ]
        return self.async_show_form(
            step_id="stop",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_STOP_ID, default=options[0]["value"]
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=options, mode=SelectSelectorMode.LIST
                        )
                    )
                }
            ),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a rejected API key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new API key."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            client = OtrafApiClient(
                async_get_clientsession(self.hass), user_input[CONF_API_KEY]
            )
            try:
                await client.async_get_departures(entry.data[CONF_STOP_ID])
            except OtrafAuthError:
                errors["base"] = "invalid_auth"
            except OtrafError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): API_KEY_SELECTOR}),
            description_placeholders={"stop": entry.title},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return OtrafOptionsFlow()


class OtrafOptionsFlow(OptionsFlow):
    """Handle options for Östgötatrafiken."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_DEPARTURES: int(user_input[CONF_DEPARTURES]),
                    CONF_LINES: user_input.get(CONF_LINES, "").strip(),
                }
            )

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_DEPARTURES,
                        default=options.get(CONF_DEPARTURES, DEFAULT_DEPARTURES),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=1,
                            max=MAX_DEPARTURES,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(
                        CONF_LINES,
                        description={"suggested_value": options.get(CONF_LINES, "")},
                    ): str,
                }
            ),
        )
