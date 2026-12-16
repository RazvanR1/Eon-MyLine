"""Configurarea integrării Myline din interfața Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    MylineAuthError,
    MylineClient,
    MylineError,
    MylineSecondFactor,
    full_contract,
)
from .const import (
    CONF_CONTRACTS,
    CONF_REFRESH_HOURS,
    CONF_TOKENS,
    DEFAULT_REFRESH_HOURS,
    DOMAIN,
    MAX_REFRESH_HOURS,
    MIN_REFRESH_HOURS,
)

_LOG = logging.getLogger(__name__)

CONF_CODE = "code"
CONF_MANUAL = "manual_contract"

LOGIN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)
CODE_SCHEMA = vol.Schema({vol.Required(CONF_CODE): str})


def _describe(contract: dict[str, Any]) -> tuple[str, str] | None:
    number = contract.get("accountContract") or contract.get("contract")
    if not number:
        return None
    number = full_contract(number)
    kind = str(contract.get("utilityType") or contract.get("type") or "").strip()
    address = contract.get("consumptionPointAddress") or contract.get("address") or ""
    if isinstance(address, dict):
        address = ", ".join(
            str(address[k]) for k in ("street", "number", "locality", "city") if address.get(k)
        )
    bits = [b for b in (kind, str(address).strip()) if b]
    return number, f"{number} ({' · '.join(bits)})" if bits else number


class MylineConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pașii de adăugare a contului."""

    VERSION = 1

    def __init__(self) -> None:
        self._client: MylineClient | None = None
        self._email = ""
        self._password = ""
        self._challenge: MylineSecondFactor | None = None
        self._found: dict[str, str] = {}

    # --------------------------- adăugare ----------------------------- #

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip().lower()
            self._password = user_input[CONF_PASSWORD]
            await self.async_set_unique_id(self._email)
            self._abort_if_unique_id_configured()
            step = await self._try_login(errors)
            if step:
                return step
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(LOGIN_SCHEMA, {CONF_EMAIL: self._email}),
            errors=errors,
        )

    async def async_step_code(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._client and self._challenge:
            try:
                await self._client.confirm_code(self._challenge.uuid, user_input[CONF_CODE])
            except MylineError as err:
                _LOG.debug("Cod respins: %s", err)
                errors["base"] = "bad_code"
            else:
                return await self._after_login()
        return self.async_show_form(
            step_id="code",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={
                "where": (self._challenge.recipient if self._challenge else None) or "telefon/email",
            },
        )

    async def async_step_contracts(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen: dict[str, str] = {}
            for number in user_input.get(CONF_CONTRACTS, []):
                chosen[number] = self._found.get(number, number)
            manual = (user_input.get(CONF_MANUAL) or "").strip()
            if manual:
                number = full_contract(manual)
                if len(number) < 8:
                    errors[CONF_MANUAL] = "bad_contract"
                else:
                    chosen.setdefault(number, number)
            if not chosen and not errors:
                errors["base"] = "pick_one"
            if not errors:
                return self._finish(chosen)

        options = [SelectOptionDict(value=k, label=v) for k, v in self._found.items()]
        fields: dict[Any, Any] = {}
        if options:
            fields[vol.Optional(CONF_CONTRACTS, default=list(self._found))] = SelectSelector(
                SelectSelectorConfig(options=options, multiple=True)
            )
        fields[vol.Optional(CONF_MANUAL)] = str
        return self.async_show_form(
            step_id="contracts", data_schema=vol.Schema(fields), errors=errors
        )

    # --------------------------- reautentificare --------------------- #

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._email = entry_data[CONF_EMAIL]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._password = user_input[CONF_PASSWORD]
            step = await self._try_login(errors)
            if step:
                return step
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    )
                }
            ),
            description_placeholders={"email": self._email},
            errors=errors,
        )

    # --------------------------- comune ------------------------------- #

    async def _try_login(self, errors: dict[str, str]) -> ConfigFlowResult | None:
        self._client = MylineClient(
            http=async_create_clientsession(self.hass, cookie_jar=aiohttp.DummyCookieJar()),
            email=self._email,
            password=self._password,
        )
        try:
            await self._client.sign_in()
        except MylineSecondFactor as challenge:
            self._challenge = challenge
            return await self.async_step_code()
        except MylineAuthError as err:
            _LOG.debug("Autentificare respinsă: %s", err)
            errors["base"] = "captcha" if err.code == "6051" else "invalid_auth"
        except MylineError as err:
            _LOG.warning("Myline: %s", err)
            errors["base"] = "invalid_auth" if err.code else "cannot_connect"
        else:
            return await self._after_login()
        return None

    async def _after_login(self) -> ConfigFlowResult:
        assert self._client is not None
        if self.source == "reauth":
            entry = self._get_reauth_entry()
            return self.async_update_reload_and_abort(
                entry,
                data_updates={
                    CONF_PASSWORD: self._password,
                    CONF_TOKENS: self._client.tokens.as_store() if self._client.tokens else None,
                },
            )
        try:
            for contract in await self._client.contracts():
                described = _describe(contract)
                if described:
                    self._found[described[0]] = described[1]
        except MylineError as err:
            _LOG.warning("Nu am putut citi lista de contracte: %s", err)
        return await self.async_step_contracts()

    def _finish(self, chosen: dict[str, str]) -> ConfigFlowResult:
        assert self._client is not None
        return self.async_create_entry(
            title=f"Myline {self._email}",
            data={
                CONF_EMAIL: self._email,
                CONF_PASSWORD: self._password,
                CONF_CONTRACTS: chosen,
                CONF_TOKENS: self._client.tokens.as_store() if self._client.tokens else None,
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MylineOptionsFlow()


class MylineOptionsFlow(OptionsFlow):
    """Setări: cât de des se actualizează datele."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_REFRESH_HOURS: int(user_input[CONF_REFRESH_HOURS])}
            )
        current = self.config_entry.options.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_REFRESH_HOURS, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_REFRESH_HOURS,
                            max=MAX_REFRESH_HOURS,
                            step=1,
                            unit_of_measurement="h",
                            mode=NumberSelectorMode.BOX,
                        )
                    )
                }
            ),
        )
