"""Butonul care trimite indexul pregătit către E.ON."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MylineEntry
from .api import MylineError
from .const import DOMAIN
from .coordinator import MylineCoordinator
from .entity import MylineEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MylineEntry,
    add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    add_entities(MylineSendButton(c) for c in entry.runtime_data.contracts.values())


class MylineSendButton(MylineEntity, ButtonEntity):
    """Trimite valoarea din câmpul „Index de trimis”."""

    _attr_icon = "mdi:send-check"

    def __init__(self, coordinator: MylineCoordinator) -> None:
        super().__init__(coordinator, "send_reading")

    async def async_press(self) -> None:
        registry = er.async_get(self.hass)
        input_id = registry.async_get_entity_id(
            "number", DOMAIN, f"{self.coordinator.contract}_reading_to_send"
        )
        state = self.hass.states.get(input_id) if input_id else None
        try:
            value = float(state.state) if state else None
        except ValueError:
            value = None
        if not value:
            raise HomeAssistantError("Completează mai întâi câmpul „Index de trimis”")
        try:
            await self.coordinator.async_send_reading(value)
        except MylineError as err:
            raise HomeAssistantError(str(err)) from err
