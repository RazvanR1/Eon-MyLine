"""Client asincron pentru API-ul E.ON Myline.

Clientul ține singur evidența tokenului: îl reîmprospătează când expiră și,
la nevoie, se autentifică din nou cu emailul și parola salvate.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import time
from typing import Any

import aiohttp

from .const import (
    API_BASE,
    API_PUBLIC_KEY,
    CLIENT_SOURCE,
    ERR_BAD_CAPTCHA,
    ERR_BAD_CREDENTIALS,
    ERR_SECOND_FACTOR,
    ERR_TOO_MANY_ATTEMPTS,
    SUBMIT_CHANNEL,
)

_LOG = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=45)
_EARLY_REFRESH_S = 600
_KEEP_ALIVE_WINDOW_S = 900
_MAX_PAGES = 8

USERS = "/users/v1"
PARTNERS = "/partners/v2"
CONTRACTS = f"{PARTNERS}/account-contracts"
INVOICES = "/invoices/v1"
READINGS = "/meterreadings/v1"


class MylineError(Exception):
    """Eroare generală de comunicare cu Myline."""

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class MylineAuthError(MylineError):
    """Datele de autentificare nu mai sunt valabile."""


class MylineSecondFactor(MylineError):
    """Contul cere un cod de verificare (autentificare în 2 pași)."""

    def __init__(self, uuid: str, recipient: str | None, channel: str | None) -> None:
        super().__init__("Este necesar codul de verificare")
        self.uuid = uuid
        self.recipient = recipient
        self.channel = channel


def full_contract(number: str | int) -> str:
    """Normalizează numărul contractului la forma cu prefixul 00."""
    digits = "".join(ch for ch in str(number) if ch.isdigit()).lstrip("0")
    return f"00{digits}"


@dataclass
class TokenSet:
    """Tokenul de acces și momentul în care expiră (epoch, secunde)."""

    access: str
    kind: str = "Bearer"
    refresh: str | None = None
    expires_at: float = 0.0
    cookies: dict[str, str] = field(default_factory=dict)
    needs_code: bool = False

    @classmethod
    def from_login(cls, data: dict[str, Any], previous: TokenSet | None = None) -> TokenSet:
        lifetime = data.get("expiresIn") or data.get("tokenExpireTimeInSeconds") or 3600
        return cls(
            access=str(data["accessToken"]),
            kind=str(data.get("tokenType") or "Bearer"),
            # Reîmprospătarea nu trimite mereu un refresh token nou: îl păstrăm pe cel vechi.
            refresh=data.get("refreshToken") or (previous.refresh if previous else None),
            expires_at=time.time() + float(lifetime),
        )

    @classmethod
    def from_store(cls, data: dict[str, Any] | None) -> TokenSet | None:
        if not data or not data.get("access"):
            return None
        return cls(
            access=data["access"],
            kind=data.get("kind", "Bearer"),
            refresh=data.get("refresh"),
            expires_at=float(data.get("expires_at", 0)),
            cookies=dict(data.get("cookies") or {}),
            needs_code=bool(data.get("needs_code")),
        )

    def as_store(self) -> dict[str, Any]:
        return {
            "access": self.access,
            "kind": self.kind,
            "refresh": self.refresh,
            "expires_at": self.expires_at,
            "cookies": dict(self.cookies),
            "needs_code": self.needs_code,
        }

    @property
    def bare(self) -> str:
        """Tokenul de acces fără prefixul „Bearer ”."""
        prefix = self.kind.lower() + " "
        if self.access.lower().startswith(prefix):
            return self.access[len(prefix):]
        return self.access

    @property
    def header(self) -> str:
        return f"{self.kind} {self.bare}"

    def expires_within(self, seconds: float) -> bool:
        return time.time() > self.expires_at - seconds

    @property
    def stale(self) -> bool:
        return self.expires_within(_EARLY_REFRESH_S)


@dataclass
class MylineClient:
    """Sesiunea unui utilizator Myline."""

    http: aiohttp.ClientSession
    email: str
    password: str
    tokens: TokenSet | None = None
    on_tokens: Any = None  # apelat cu TokenSet după fiecare token nou
    cookies: dict[str, str] = field(default_factory=dict)
    needs_code: bool = False
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def __post_init__(self) -> None:
        # Cookie-urile primite la verificarea în 2 pași țin minte dispozitivul;
        # fără ele, Myline cere iar codul la următoarea autentificare.
        if self.tokens is not None and not self.cookies:
            self.cookies = dict(self.tokens.cookies)
        if self.tokens is not None and self.tokens.needs_code:
            self.needs_code = True

    # ------------------------------------------------------------------ #
    # Autentificare
    # ------------------------------------------------------------------ #

    async def sign_in(self) -> TokenSet:
        """Autentificare cu email și parolă.

        Ridică MylineSecondFactor dacă e activă verificarea în 2 pași.
        """
        body = {"username": self.email, "password": self.password, "rememberMe": True}
        try:
            data = await self._raw("POST", f"{USERS}/userauth/login", json=body)
        except MylineError as err:
            try:
                self._classify_login_error(err)
            except MylineSecondFactor:
                self.needs_code = True
                raise
            raise
        return self._accept_tokens(data)

    def _code_required(self) -> MylineAuthError:
        # Cu verificarea în 2 pași, o autentificare automată ar trimite un
        # email/SMS cu cod la fiecare încercare. Lăsăm utilizatorul să o facă.
        return MylineAuthError("Sesiunea a expirat și contul cere din nou codul de verificare")

    async def confirm_code(self, uuid: str, code: str) -> TokenSet:
        """Trimite codul primit pe SMS/email pentru autentificarea în 2 pași."""
        data = await self._raw(
            "POST",
            f"{USERS}/second-factor-auth/login",
            json={"uuid": uuid, "code": code.strip()},
        )
        return self._accept_tokens(data)

    async def _refresh(self) -> bool:
        """Cere un token nou pe baza celui curent, la fel ca site-ul Myline."""
        if self.tokens is None:
            return False
        candidates = [self.tokens.bare]
        if self.tokens.refresh and self.tokens.refresh not in candidates:
            candidates.append(self.tokens.refresh)
        for token in candidates:
            try:
                data = await self._raw(
                    "POST",
                    f"{USERS}/userauth/refresh-token",
                    json={"token": token},
                    authed=True,
                )
                self._accept_tokens(data)
                return True
            except MylineError as err:
                _LOG.debug("Reîmprospătarea tokenului a eșuat: %s", err)
        return False

    async def keep_alive(self) -> None:
        """Ține sesiunea deschisă între actualizări, fără autentificare nouă.

        Tokenul Myline expiră mult mai repede decât intervalul de actualizare;
        dacă apucă să expire, singura cale e o autentificare nouă, care poate
        cere iar codul de verificare.
        """
        async with self._lock:
            if self.tokens is None or not self.tokens.expires_within(_KEEP_ALIVE_WINDOW_S):
                return
            if not await self._refresh():
                _LOG.info("Nu am putut prelungi sesiunea Myline; reîncerc la următoarea actualizare")

    async def _renew(self) -> None:
        """Reîmprospătează tokenul; dacă nu merge, se autentifică din nou."""
        if await self._refresh():
            return
        if self.needs_code:
            raise self._code_required()
        _LOG.debug("Tokenul nu a putut fi reîmprospătat, reautentificare")
        try:
            await self.sign_in()
        except MylineSecondFactor as err:
            raise MylineAuthError(
                "Sesiunea a expirat și contul cere din nou codul de verificare"
            ) from err

    def _accept_tokens(self, data: Any) -> TokenSet:
        if not isinstance(data, dict) or not data.get("accessToken"):
            raise MylineError("Răspuns de autentificare neașteptat")
        self.tokens = TokenSet.from_login(data, self.tokens)
        self.tokens.cookies = dict(self.cookies)
        self.tokens.needs_code = self.needs_code
        if self.on_tokens:
            self.on_tokens(self.tokens)
        return self.tokens

    @staticmethod
    def _classify_login_error(err: MylineError) -> None:
        if err.code == ERR_SECOND_FACTOR:
            extra = getattr(err, "extra", {}) or {}
            # Identificatorul sesiunii de verificare vine în câmpul "description".
            raise MylineSecondFactor(
                uuid=str(extra.get("uuid") or extra.get("description") or ""),
                recipient=extra.get("secondFactorRecipient"),
                channel=extra.get("secondFactorType"),
            ) from err
        if err.code == ERR_BAD_CAPTCHA:
            raise MylineAuthError(
                "E.ON a cerut verificare captcha. Intră o dată în Myline din browser și încearcă din nou.",
                err.code,
            ) from err
        if err.code in ERR_TOO_MANY_ATTEMPTS:
            raise MylineAuthError("Prea multe încercări de autentificare", err.code) from err
        if err.code in ERR_BAD_CREDENTIALS or isinstance(err, MylineAuthError):
            raise MylineAuthError("Email sau parolă greșite", err.code) from err

    # ------------------------------------------------------------------ #
    # Transport
    # ------------------------------------------------------------------ #

    def _headers(self, authed: bool) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Ocp-Apim-Subscription-Key": API_PUBLIC_KEY,
            "X-Client-Source": CLIENT_SOURCE,
        }
        if authed and self.tokens is not None:
            headers["Authorization"] = self.tokens.header
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        return headers

    async def _raw(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        authed: bool = False,
    ) -> Any:
        url = f"{API_BASE}{path}"
        try:
            async with self.http.request(
                method,
                url,
                json=json,
                params=params,
                headers=self._headers(authed),
                timeout=_TIMEOUT,
            ) as resp:
                status = resp.status
                self._keep_cookies(resp)
                try:
                    body = await resp.json(content_type=None)
                except (ValueError, aiohttp.ContentTypeError):
                    body = None
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise MylineError(f"Myline nu răspunde: {err}") from err

        return self._unwrap(status, body, path)

    def _keep_cookies(self, resp: aiohttp.ClientResponse) -> None:
        for name, morsel in resp.cookies.items():
            if morsel.value and morsel["max-age"] not in ("0", 0):
                self.cookies[name] = morsel.value
            else:
                self.cookies.pop(name, None)

    @staticmethod
    def _unwrap(status: int, body: Any, path: str) -> Any:
        """Scoate datele utile din plicul de răspuns al API-ului."""
        inner_status = status
        payload = body
        if isinstance(body, dict):
            if isinstance(body.get("httpCode"), int):
                inner_status = body["httpCode"]
            if "payload" in body:
                payload = body["payload"]

        if 200 <= inner_status < 300 and not (
            isinstance(payload, dict) and payload.get("error")
        ):
            return payload

        problem = payload.get("error") if isinstance(payload, dict) and payload.get("error") else payload
        code = None
        text = f"HTTP {inner_status}"
        if isinstance(problem, dict):
            code = str(problem.get("code")) if problem.get("code") is not None else None
            text = str(problem.get("description") or problem.get("message") or text)
        err_cls = MylineAuthError if inner_status in (401, 403) else MylineError
        err = err_cls(f"{path}: {text}", code)
        err.extra = problem if isinstance(problem, dict) else {}  # type: ignore[attr-defined]
        raise err

    async def call(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Cerere autentificată, cu reîmprospătare automată a tokenului."""
        async with self._lock:
            if self.tokens is None:
                if self.needs_code:
                    raise self._code_required()
                try:
                    await self.sign_in()
                except MylineSecondFactor as err:
                    raise MylineAuthError("Contul cere codul de verificare") from err
            elif self.tokens.stale:
                await self._renew()

        used = self.tokens
        try:
            return await self._raw(method, path, json=json, params=params, authed=True)
        except MylineAuthError:
            async with self._lock:
                # Cererile paralele pot primi toate 401; reînnoim o singură dată.
                if self.tokens is used:
                    await self._renew()
            return await self._raw(method, path, json=json, params=params, authed=True)

    async def _pages(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        """Citește un endpoint paginat și întoarce toate elementele."""
        found: list[dict[str, Any]] = []
        for page in range(1, _MAX_PAGES + 1):
            data = await self.call("GET", path, params={**params, "page": page})
            items = pick_list(data)
            found.extend(items)
            if not items or not _has_more(data, page):
                break
        return found

    # ------------------------------------------------------------------ #
    # Date
    # ------------------------------------------------------------------ #

    async def contracts(self) -> list[dict[str, Any]]:
        data = await self.call(
            "GET",
            f"{CONTRACTS}/list-with-subcontracts",
            params={"limit": 100, "accountType": "individual"},
        )
        found: list[dict[str, Any]] = []
        for item in pick_list(data):
            details = item.get("contractDetails") if isinstance(item.get("contractDetails"), dict) else item
            found.append(details)
            for sub in item.get("subContracts") or []:
                if isinstance(sub, dict):
                    found.append(sub)
        return found

    async def contract_details(self, contract: str) -> dict[str, Any]:
        data = await self.call(
            "GET",
            f"{CONTRACTS}/{full_contract(contract)}",
            params={"includeMeterReading": "true"},
        )
        return data if isinstance(data, dict) else {}

    async def balance(self, contract: str) -> dict[str, Any]:
        data = await self.call(
            "GET",
            f"{INVOICES}/invoices/invoice-balance",
            params={"accountContract": full_contract(contract), "includeSubcontracts": "false"},
        )
        if isinstance(data, list):
            data = data[0] if data else {}
        return data if isinstance(data, dict) else {}

    async def open_invoices(self, contract: str) -> list[dict[str, Any]]:
        data = await self.call(
            "GET",
            f"{INVOICES}/invoices/list",
            params={"accountContract": full_contract(contract), "includeSubcontracts": "false"},
        )
        return pick_list(data)

    async def paid_invoices(self, contract: str) -> list[dict[str, Any]]:
        return await self._pages(
            f"{INVOICES}/invoices/list-paid",
            {"accountContract": full_contract(contract), "includeSubcontracts": "false"},
        )

    async def payments(self, contract: str) -> list[dict[str, Any]]:
        return await self._pages(
            f"{INVOICES}/payments/payment-list",
            {"accountContract": full_contract(contract)},
        )

    async def monthly_usage(self, contract: str) -> list[dict[str, Any]]:
        data = await self.call(
            "GET", f"{INVOICES}/invoices/graphic-consumption/{full_contract(contract)}"
        )
        return pick_list(data)

    async def meter(self, contract: str) -> dict[str, Any]:
        data = await self.call(
            "GET", f"{READINGS}/meter-reading/{full_contract(contract)}/index"
        )
        return data if isinstance(data, dict) else {}

    async def meter_history(self, contract: str) -> list[dict[str, Any]]:
        data = await self.call(
            "GET", f"{READINGS}/meter-reading/{full_contract(contract)}/history"
        )
        if isinstance(data, dict):
            data = data.get("history", data)
        return pick_list(data)

    async def convention(self, contract: str) -> list[dict[str, Any]]:
        data = await self.call(
            "GET", f"{READINGS}/consumption-convention/{full_contract(contract)}"
        )
        return pick_list(data)

    async def send_reading(self, contract: str, register_id: str, value: float) -> Any:
        """Trimite autocitirea pentru un registru al contorului."""
        body = {
            "accountContract": full_contract(contract),
            "channel": SUBMIT_CHANNEL,
            "indexes": [{"ablbelnr": register_id, "indexValue": value}],
        }
        return await self.call("POST", f"{READINGS}/meter-reading/index", json=body)


def pick_list(data: Any) -> list[dict[str, Any]]:
    """Găsește lista de elemente într-un răspuns, oricum ar fi împachetată."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("list", "items", "content", "results", "data", "invoices", "payments", "history", "lines"):
            value = data.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
        for value in data.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return value
    return []


def _has_more(data: Any, page: int) -> bool:
    if not isinstance(data, dict):
        return False
    for key in ("hasNext", "hasMore", "hasNextPage", "nextPage"):
        if key in data:
            return bool(data[key])
    for key in ("totalPages", "pages", "pageCount", "numberOfPages"):
        if isinstance(data.get(key), int):
            return page < data[key]
    return False
