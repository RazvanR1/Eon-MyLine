"""Coordonatorul care aduce periodic datele pentru un contract."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import MylineAuthError, MylineClient, MylineError
from .const import DOMAIN, HEAVY_DATA_EVERY

_LOG = logging.getLogger(__name__)


@dataclass
class ContractSnapshot:
    """Tot ce știm despre un contract la ultima actualizare."""

    details: dict[str, Any] = field(default_factory=dict)
    balance: dict[str, Any] = field(default_factory=dict)
    open_invoices: list[dict[str, Any]] = field(default_factory=list)
    meter: dict[str, Any] = field(default_factory=dict)
    convention: list[dict[str, Any]] = field(default_factory=list)
    usage: list[dict[str, Any]] = field(default_factory=list)
    paid_invoices: list[dict[str, Any]] = field(default_factory=list)
    payments: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    # --------------------------- contor ------------------------------- #

    @property
    def registers(self) -> list[dict[str, Any]]:
        """Registrele contorului (de obicei unul singur la gaz)."""
        found: list[dict[str, Any]] = []
        details = self.meter.get("indexDetails") or {}
        for device in details.get("devices") or []:
            for reg in device.get("indexes") or []:
                found.append({**reg, "deviceNumber": device.get("deviceNumber")})
        return found

    @property
    def reading_window(self) -> dict[str, Any]:
        return self.meter.get("readingPeriod") or {}

    @property
    def unit(self) -> str:
        """Unitatea de măsură: m³ la gaz, kWh la energie electrică."""
        kind = str(self.details.get("utilityType") or "").strip().lower()
        if kind in ("01", "1") or kind.startswith(("el", "energ", "power", "curent")):
            return "kWh"
        return "m³"

    # --------------------------- facturi ------------------------------ #

    @property
    def unpaid(self) -> list[dict[str, Any]]:
        return [
            inv
            for inv in self.open_invoices
            if to_float(inv.get("balanceValue", inv.get("issuedValue"))) > 0
        ]

    @property
    def next_due(self) -> date | None:
        dates = [d for inv in self.unpaid if (d := to_date(inv.get("maturityDate")))]
        return min(dates) if dates else None

    @property
    def overdue(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        return [
            inv
            for inv in self.unpaid
            if (d := to_date(inv.get("maturityDate"))) is not None and d < today
        ]

    @property
    def latest_invoice(self) -> dict[str, Any] | None:
        pool = self.open_invoices + self.paid_invoices
        dated = [(to_date(i.get("emissionDate")) or date.min, i) for i in pool]
        if not dated:
            return None
        return max(dated, key=lambda pair: pair[0])[1]

    @property
    def latest_payment(self) -> dict[str, Any] | None:
        dated = [(to_date(p.get("paymentDate")) or date.min, p) for p in self.payments]
        if not dated:
            return None
        return max(dated, key=lambda pair: pair[0])[1]

    def paid_in_year(self, year: int) -> float:
        return round(
            sum(
                to_float(p.get("value"))
                for p in self.payments
                if (d := to_date(p.get("paymentDate"))) and d.year == year
            ),
            2,
        )

    # --------------------------- consum ------------------------------- #

    @property
    def usage_by_month(self) -> list[tuple[str, float]]:
        rows: list[tuple[str, float]] = []
        for row in self.usage:
            key = month_key(row)
            if key:
                rows.append((key, to_float(row.get("consumptionValue"))))
        rows.sort()
        return rows

    def usage_in_year(self, year: int) -> float:
        prefix = f"{year:04d}-"
        return round(sum(v for k, v in self.usage_by_month if k.startswith(prefix)), 3)

    @property
    def readings_by_month(self) -> list[tuple[str, float, str | None]]:
        """Indexurile din istoric: (an-lună, valoare, tip citire)."""
        found: dict[str, tuple[str, float, str | None]] = {}
        for year_block in self.history:
            year = year_block.get("year")
            meters = year_block.get("meters") or year_block.get("devices") or [year_block]
            for meter in meters:
                for reg in meter.get("indexes") or meter.get("registers") or [meter]:
                    for reading in reg.get("readings") or []:
                        month = reading.get("month")
                        if year is None or month is None:
                            continue
                        key = f"{int(year):04d}-{int(month):02d}"
                        found[key] = (key, to_float(reading.get("value")), reading.get("readingType"))
        return [found[k] for k in sorted(found)]


class MylineCoordinator(DataUpdateCoordinator[ContractSnapshot]):
    """Aduce datele pentru un singur contract."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MylineClient,
        contract: str,
        label: str,
        every: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOG,
            config_entry=entry,
            name=f"{DOMAIN} {contract}",
            update_interval=every,
        )
        self.client = client
        self.contract = contract
        self.label = label
        self._heavy_at: datetime | None = None

    async def _async_update_data(self) -> ContractSnapshot:
        previous = self.data or ContractSnapshot()
        snap = ContractSnapshot(
            paid_invoices=previous.paid_invoices,
            payments=previous.payments,
            history=previous.history,
            usage=previous.usage,
        )
        c = self.contract
        light = {
            "details": self.client.contract_details(c),
            "balance": self.client.balance(c),
            "open_invoices": self.client.open_invoices(c),
            "meter": self.client.meter(c),
            "convention": self.client.convention(c),
        }
        now = dt_util.utcnow()
        heavy_due = self._heavy_at is None or now - self._heavy_at >= HEAVY_DATA_EVERY
        jobs = dict(light)
        if heavy_due:
            jobs.update(
                {
                    "usage": self.client.monthly_usage(c),
                    "paid_invoices": self.client.paid_invoices(c),
                    "payments": self.client.payments(c),
                    "history": self.client.meter_history(c),
                }
            )

        results = await asyncio.gather(*jobs.values(), return_exceptions=True)
        for name, result in zip(jobs, results):
            if isinstance(result, MylineAuthError):
                raise ConfigEntryAuthFailed(str(result)) from result
            if isinstance(result, Exception):
                _LOG.debug("Contract %s: %s a eșuat: %s", c, name, result)
                snap.failed.append(name)
                if name in light:
                    setattr(snap, name, getattr(previous, name))
                continue
            setattr(snap, name, result)

        if len([n for n in snap.failed if n in light]) == len(light):
            raise UpdateFailed(f"Myline nu a răspuns pentru contractul {c}")
        if heavy_due and not any(n in snap.failed for n in ("paid_invoices", "payments")):
            self._heavy_at = now
        return snap

    async def async_send_reading(self, value: float) -> None:
        """Trimite indexul pentru primul registru al contorului."""
        snap = self.data
        if snap is None or not snap.registers:
            raise MylineError("Nu am găsit contorul pentru acest contract")
        window = snap.reading_window
        if window and window.get("allowedReading") is False:
            raise MylineError("Perioada de transmitere a indexului nu este deschisă acum")
        register = snap.registers[0]
        current = to_float(register.get("oldValue") or register.get("currentValue"))
        if current and value < current:
            raise MylineError(
                f"Indexul {value} este mai mic decât ultimul index cunoscut ({current})"
            )
        await self.client.send_reading(self.contract, str(register.get("ablbelnr")), value)
        await self.async_request_refresh()


# ------------------------------------------------------------------ #
# Utilitare de conversie
# ------------------------------------------------------------------ #


def to_float(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def to_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y.%m.%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    parsed = dt_util.parse_datetime(text)
    return parsed.date() if parsed else None


def month_key(row: dict[str, Any]) -> str | None:
    ym = row.get("yearMonth")
    if ym:
        digits = "".join(ch for ch in str(ym) if ch.isdigit())
        if len(digits) >= 6:
            return f"{digits[:4]}-{digits[4:6]}"
    year, month = row.get("year"), row.get("month")
    try:
        return f"{int(year):04d}-{int(month):02d}"
    except (TypeError, ValueError):
        return None
