"""Sensors showing upcoming departures from an Östgötatrafiken stop."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Departure
from .const import (
    ATTRIBUTION,
    CONF_DEPARTURES,
    CONF_STOP_NAME,
    DEFAULT_DEPARTURES,
    DOMAIN,
)
from .coordinator import OtrafConfigEntry, OtrafCoordinator

TRANSPORT_MODE_ICONS = {
    "BUS": "mdi:bus",
    "TRAIN": "mdi:train",
    "TRAM": "mdi:tram",
    "METRO": "mdi:subway-variant",
    "FERRY": "mdi:ferry",
    "BOAT": "mdi:ferry",
    "TAXI": "mdi:taxi",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OtrafConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up departure sensors for a config entry."""
    coordinator = entry.runtime_data
    count = int(entry.options.get(CONF_DEPARTURES, DEFAULT_DEPARTURES))

    # Remove sensors left over from a previously higher number of departures.
    wanted = {_unique_id(coordinator.stop_id, index) for index in range(count)}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == "sensor" and entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)

    async_add_entities(
        OtrafDepartureSensor(coordinator, index) for index in range(count)
    )


def _unique_id(stop_id: str, index: int) -> str:
    """Return the unique id of the n:th departure sensor."""
    return f"{stop_id}_departure_{index + 1}"


class OtrafDepartureSensor(CoordinatorEntity[OtrafCoordinator], SensorEntity):
    """The n:th upcoming departure from a stop."""

    _attr_attribution = ATTRIBUTION
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_has_entity_name = True
    _attr_translation_key = "departure"

    def __init__(self, coordinator: OtrafCoordinator, index: int) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._index = index
        stop_id = coordinator.stop_id
        self._attr_unique_id = _unique_id(stop_id, index)
        self._attr_translation_placeholders = {"number": str(index + 1)}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, stop_id)},
            name=coordinator.config_entry.data.get(CONF_STOP_NAME, stop_id),
            manufacturer="Östgötatrafiken",
            model="Bus stop",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://avgangar.ostgotatrafiken.se/",
        )

    @property
    def departure(self) -> Departure | None:
        """Return the departure shown by this sensor, if any."""
        departures = self.coordinator.data or []
        if self._index < len(departures):
            return departures[self._index]
        return None

    @property
    def native_value(self) -> datetime | None:
        """Return the expected departure time."""
        if (departure := self.departure) is None:
            return None
        return departure.expected

    @property
    def icon(self) -> str:
        """Return an icon matching the transport mode."""
        departure = self.departure
        if departure is None or departure.transport_mode is None:
            return "mdi:bus-clock"
        return TRANSPORT_MODE_ICONS.get(departure.transport_mode.upper(), "mdi:bus")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return details about the departure."""
        if (departure := self.departure) is None:
            return {}
        return {
            "line": departure.line,
            "direction": departure.direction,
            "scheduled": departure.scheduled.isoformat(),
            "expected": departure.expected.isoformat(),
            "delay_minutes": round(departure.delay / 60),
            "canceled": departure.canceled,
            "realtime": departure.is_realtime,
            "platform": departure.platform,
            "transport_mode": departure.transport_mode,
            "agency": departure.agency,
            "alerts": list(departure.alerts),
        }
