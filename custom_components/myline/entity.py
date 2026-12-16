"""Baza comună pentru entitățile Myline."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MylineCoordinator


class MylineEntity(CoordinatorEntity[MylineCoordinator]):
    """O entitate legată de un contract (un dispozitiv per contract)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MylineCoordinator, key: str) -> None:
        super().__init__(coordinator)
        contract = coordinator.contract
        self._attr_unique_id = f"{contract}_{key}"
        self._attr_translation_key = key
        details = coordinator.data.details if coordinator.data else {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, contract)},
            name=f"Myline {contract[-4:]}",
            manufacturer="E.ON România",
            model=str(details.get("productName") or details.get("utilityType") or "Contract"),
            serial_number=contract,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://www.eon.ro/myline",
        )
