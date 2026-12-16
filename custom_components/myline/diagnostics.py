"""Diagnosticare: structura datelor primite, fără date personale."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import MylineEntry


def _shape(value: Any, depth: int = 0) -> Any:
    """Descrie forma datelor (chei și tipuri), nu și valorile lor."""
    if depth > 5:
        return "…"
    if isinstance(value, dict):
        return {k: _shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [len(value), _shape(value[0], depth + 1)] if value else []
    return type(value).__name__


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MylineEntry
) -> dict[str, Any]:
    out: dict[str, Any] = {"contracte": {}}
    for number, coord in entry.runtime_data.contracts.items():
        snap = coord.data
        out["contracte"][f"…{number[-4:]}"] = {
            "ultima_actualizare_reusita": coord.last_update_success,
            "esuate": snap.failed if snap else None,
            "unitate": snap.unit if snap else None,
            "forma": {
                name: _shape(getattr(snap, name))
                for name in (
                    "details", "balance", "open_invoices", "meter", "convention",
                    "usage", "paid_invoices", "payments", "history",
                )
            }
            if snap
            else None,
        }
    return out
