"""Câmpul în care scrii indexul înainte de a-l trimite."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MylineEntry
from .coordinator import MylineCoordinator
from .entity import MylineEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MylineEntry,
    add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    add_entities(MylineReadingInput(c) for c in entry.runtime_data.contracts.values())


class MylineReadingInput(MylineEntity, RestoreNumber):
    """Index pregătit pentru trimitere (se păstrează după repornire)."""

    _attr_native_min_value = 0
    _attr_native_max_value = 9_999_999
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:numeric"

    def __init__(self, coordinator: MylineCoordinator) -> None:
        super().__init__(coordinator, "reading_to_send")
        self._value: float | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._value = last.native_value

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self.coordinator.data.unit if self.coordinator.data else None

    @property
    def native_value(self) -> float | None:
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        self._value = value
        self.async_write_ha_state()
