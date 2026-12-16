"""Senzori binari Myline: perioadă de citire și facturi întârziate."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MylineEntry
from .coordinator import ContractSnapshot, MylineCoordinator, to_float
from .entity import MylineEntity


@dataclass(frozen=True, kw_only=True)
class MylineFlagSpec(BinarySensorEntityDescription):
    read: Callable[[ContractSnapshot], bool | None]
    extra: Callable[[ContractSnapshot], dict[str, Any]] | None = None


def _window_open(s: ContractSnapshot) -> bool | None:
    window = s.reading_window
    if not window:
        return None
    return bool(window.get("allowedReading")) and window.get("inPeriod") is not False


SPECS: tuple[MylineFlagSpec, ...] = (
    MylineFlagSpec(
        key="reading_window",
        read=_window_open,
        extra=lambda s: {
            "de_la": s.reading_window.get("startDate"),
            "pana_la": s.reading_window.get("endDate"),
            "contor_inteligent": s.reading_window.get("smartDevice"),
        },
        icon="mdi:calendar-check",
    ),
    MylineFlagSpec(
        key="overdue",
        read=lambda s: bool(s.overdue),
        extra=lambda s: {
            "facturi_intarziate": len(s.overdue),
            "suma_intarziata": round(sum(to_float(i.get("balanceValue")) for i in s.overdue), 2),
        },
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MylineEntry,
    add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    add_entities(
        MylineFlag(coord, spec)
        for coord in entry.runtime_data.contracts.values()
        for spec in SPECS
    )


class MylineFlag(MylineEntity, BinarySensorEntity):
    entity_description: MylineFlagSpec

    def __init__(self, coordinator: MylineCoordinator, spec: MylineFlagSpec) -> None:
        super().__init__(coordinator, spec.key)
        self.entity_description = spec

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.read(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.coordinator.data is None or self.entity_description.extra is None:
            return None
        return self.entity_description.extra(self.coordinator.data)
