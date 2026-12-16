"""Integrarea Myline: contul E.ON România în Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .api import MylineClient, MylineError, TokenSet
from .const import (
    ATTR_READING,
    CONF_CONTRACTS,
    CONF_REFRESH_HOURS,
    CONF_TOKENS,
    DEFAULT_REFRESH_HOURS,
    DOMAIN,
    SERVICE_SEND_READING,
)
from .coordinator import MylineCoordinator

KEEP_ALIVE_EVERY = timedelta(minutes=5)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class MylineRuntime:
    """Ce păstrăm în memorie pentru o intrare configurată."""

    client: MylineClient
    contracts: dict[str, MylineCoordinator]


type MylineEntry = ConfigEntry[MylineRuntime]


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Înregistrează serviciul de trimitere a indexului."""

    async def _send(call: ServiceCall) -> None:
        value = float(call.data[ATTR_READING])
        registry = dr.async_get(hass)
        targets: list[MylineCoordinator] = []
        for device_id in call.data["device_id"]:
            device = registry.async_get(device_id)
            if device is None:
                continue
            for domain, ident in device.identifiers:
                if domain != DOMAIN:
                    continue
                for entry in hass.config_entries.async_loaded_entries(DOMAIN):
                    coord = entry.runtime_data.contracts.get(ident)
                    if coord:
                        targets.append(coord)
        if not targets:
            raise HomeAssistantError("Nu am găsit niciun contract Myline pentru dispozitivul ales")
        for coord in targets:
            try:
                await coord.async_send_reading(value)
            except MylineError as err:
                raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_READING,
        _send,
        schema=vol.Schema(
            {
                vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
                vol.Required(ATTR_READING): vol.Coerce(float),
            }
        ),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MylineEntry) -> bool:
    """Pornește integrarea pentru un cont."""

    def _save_tokens(tokens: TokenSet) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_TOKENS: tokens.as_store()}
        )

    client = MylineClient(
        http=async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()),
        email=entry.data[CONF_EMAIL],
        password=entry.data[CONF_PASSWORD],
        tokens=TokenSet.from_store(entry.data.get(CONF_TOKENS)),
        on_tokens=_save_tokens,
    )

    hours = entry.options.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS)
    contracts: dict[str, MylineCoordinator] = {}
    for number, label in entry.data[CONF_CONTRACTS].items():
        coord = MylineCoordinator(
            hass, entry, client, number, label, timedelta(hours=hours)
        )
        contracts[number] = coord

    for coord in contracts.values():
        await coord.async_config_entry_first_refresh()

    entry.runtime_data = MylineRuntime(client=client, contracts=contracts)

    async def _keep_alive(_now: Any) -> None:
        await client.keep_alive()

    entry.async_on_unload(
        async_track_time_interval(hass, _keep_alive, KEEP_ALIVE_EVERY, name="Myline keep-alive")
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    return True


async def _options_changed(hass: HomeAssistant, entry: MylineEntry) -> None:
    """Reîncarcă doar dacă s-au schimbat opțiunile, nu și la salvarea tokenului."""
    hours = entry.options.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS)
    runtime = getattr(entry, "runtime_data", None)
    if runtime is None:
        return
    current = next(iter(runtime.contracts.values()), None)
    if current is not None and current.update_interval == timedelta(hours=hours):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MylineEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

