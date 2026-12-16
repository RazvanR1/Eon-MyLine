"""Senzori Myline: index, facturi, plăți, consum, contract."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import MylineEntry
from .coordinator import ContractSnapshot, MylineCoordinator, to_date, to_float
from .entity import MylineEntity

CURRENCY = "RON"


def _this_year() -> int:
    return dt_util.now().year


def _meter_value(s: ContractSnapshot) -> float | None:
    regs = s.registers
    if not regs:
        return None
    reg = regs[0]
    for key in ("currentValue", "oldValue", "oldSelfIndexValue"):
        if reg.get(key) not in (None, ""):
            return to_float(reg[key])
    return None


def _meter_attrs(s: ContractSnapshot) -> dict[str, Any]:
    regs = s.registers
    if not regs:
        return {}
    reg = regs[0]
    return {
        "serie_contor": reg.get("deviceNumber"),
        "index_anterior": reg.get("oldValue"),
        "data_index_anterior": reg.get("oldDate"),
        "tip_citire": reg.get("readingType") or reg.get("oldReadingType"),
        "data_citire": reg.get("readingDate"),
        "modificabil_pana_la": reg.get("canBeChangedTill"),
        "registre": len(regs),
    }


def _invoice_row(inv: dict[str, Any]) -> dict[str, Any]:
    return {
        "numar": inv.get("invoiceNumber"),
        "emisa": inv.get("emissionDate"),
        "scadenta": inv.get("maturityDate"),
        "valoare": to_float(inv.get("issuedValue")),
        "rest": to_float(inv.get("balanceValue")),
    }


def _to_pay(s: ContractSnapshot) -> float:
    # "balancePay" e un indicator (se poate plăti), suma e în "balance".
    value = s.balance.get("balance") if s.balance else None
    if isinstance(value, (int, float, str)) and not isinstance(value, bool) and value != "":
        return round(max(to_float(value), 0.0), 2)
    return round(sum(to_float(i.get("balanceValue")) for i in s.unpaid), 2)


def _address(value: Any) -> str | None:
    if not isinstance(value, dict):
        return value or None
    street = value.get("street") or {}
    kind = (street.get("streetType") or {}).get("label") or ""
    locality = value.get("locality") or {}
    parts = [
        " ".join(p for p in (kind, street.get("streetName")) if p),
        f"nr. {value['streetNumber']}" if value.get("streetNumber") else "",
        f"bl. {value['building']}" if value.get("building") else "",
        f"ap. {value['apartment']}" if value.get("apartment") else "",
        locality.get("localityName") or "",
        value.get("countyName") or locality.get("countyName") or "",
    ]
    return ", ".join(p for p in parts if p) or None


NOTHING_DUE = "Nicio factură de plată"


def _due_text(s: ContractSnapshot) -> str:
    due = s.next_due
    return due.strftime("%d.%m.%Y") if due else NOTHING_DUE


def _days_left(s: ContractSnapshot) -> int | None:
    due = s.next_due
    return (due - dt_util.now().date()).days if due else None


def _days_text(s: ContractSnapshot) -> str:
    days = _days_left(s)
    if days is None:
        return NOTHING_DUE
    if days == 0:
        return "Scadentă azi"
    if days == 1:
        return "Mâine"
    if days > 1:
        return f"{days} zile"
    return f"Întârziată cu {-days} {'zi' if days == -1 else 'zile'}"


def _due_attrs(s: ContractSnapshot) -> dict[str, Any]:
    due = s.next_due
    return {
        "data": due.isoformat() if due else None,
        "zile": _days_left(s),
        "suma": round(sum(to_float(i.get("balanceValue")) for i in s.unpaid), 2),
    }


def _latest_invoice_attrs(s: ContractSnapshot) -> dict[str, Any]:
    inv = s.latest_invoice
    return _invoice_row(inv) if inv else {}


def _latest_payment_attrs(s: ContractSnapshot) -> dict[str, Any]:
    pay = s.latest_payment
    if not pay:
        return {}
    return {
        "data": pay.get("paymentDate"),
        "canal": pay.get("paymentChannel"),
        "tip": pay.get("paymentType"),
        "document": pay.get("documentNumber"),
    }


def _payments_attrs(s: ContractSnapshot) -> dict[str, Any]:
    year = _this_year()
    rows = [
        {"data": p.get("paymentDate"), "valoare": to_float(p.get("value")), "canal": p.get("paymentChannel")}
        for p in s.payments
        if (d := to_date(p.get("paymentDate"))) and d.year == year
    ]
    return {"an": year, "numar_plati": len(rows), "plati": rows}


def _usage_last(s: ContractSnapshot) -> float | None:
    rows = s.usage_by_month
    return rows[-1][1] if rows else None


def _usage_attrs(s: ContractSnapshot) -> dict[str, Any]:
    rows = s.usage_by_month
    if not rows:
        return {}
    return {"luna": rows[-1][0], "ultimele_12_luni": dict(rows[-12:])}


def _usage_year_attrs(s: ContractSnapshot) -> dict[str, Any]:
    year = _this_year()
    return {
        "an": year,
        "an_anterior": s.usage_in_year(year - 1),
        "luni": {k: v for k, v in s.usage_by_month if k.startswith(f"{year}-")},
    }


def _history_last(s: ContractSnapshot) -> float | None:
    rows = s.readings_by_month
    return rows[-1][1] if rows else None


def _history_attrs(s: ContractSnapshot) -> dict[str, Any]:
    rows = s.readings_by_month
    if not rows:
        return {}
    return {
        "luna": rows[-1][0],
        "tip_citire": rows[-1][2],
        "indexuri": {k: v for k, v, _ in rows[-24:]},
    }


def _convention_now(s: ContractSnapshot) -> float | None:
    if not s.convention:
        return None
    month = dt_util.now().month
    for line in s.convention:
        values = line.get("conventionLine")
        if isinstance(values, dict):
            for key in (f"valueMonth{month}", f"month{month}", str(month)):
                if key in values:
                    return to_float(values[key])
        if isinstance(values, list) and len(values) >= month:
            item = values[month - 1]
            return to_float(item.get("value") if isinstance(item, dict) else item)
    return None


def _convention_attrs(s: ContractSnapshot) -> dict[str, Any]:
    if not s.convention:
        return {"exista": False}
    line = s.convention[0]
    return {
        "exista": True,
        "valabila_de_la": line.get("fromDate"),
        "valabila_pana_la": line.get("validUntil"),
        "poate_fi_modificata": line.get("canModify"),
        "in_procesare": line.get("inProcess"),
        "valori_lunare": line.get("conventionLine"),
    }


def _contract_attrs(s: ContractSnapshot) -> dict[str, Any]:
    d = s.details
    address = _address(d.get("consumptionPointAddress") or d.get("address"))
    return {
        "numar_contract": d.get("contract"),
        "produs": d.get("productName"),
        "tip": d.get("utilityType"),
        "cod_loc_consum": d.get("consumptionPointCode"),
        "pod": d.get("pod"),
        "adresa": address,
        "distribuitor": d.get("distributorName"),
        "pret": d.get("price"),
        "inceput_contract": d.get("contractStartDate"),
        "sfarsit_contract": d.get("contractEndDate"),
        "factura_electronica": d.get("electronicInvoice"),
        "consum_anual_estimat": d.get("annualConsumption"),
        "verificare_expira": d.get("verificationExpirationDate"),
        "revizie_expira": d.get("revisionExpirationDate"),
    }


@dataclass(frozen=True, kw_only=True)
class MylineSensorSpec(SensorEntityDescription):
    """Descrierea unui senzor: de unde vine valoarea și ce atribute are."""

    read: Callable[[ContractSnapshot], Any]
    extra: Callable[[ContractSnapshot], dict[str, Any]] | None = None
    unit_from_meter: bool = False
    meter_device_class: bool = False


SPECS: tuple[MylineSensorSpec, ...] = (
    MylineSensorSpec(
        key="meter_index",
        read=_meter_value,
        extra=_meter_attrs,
        unit_from_meter=True,
        meter_device_class=True,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
    ),
    MylineSensorSpec(
        key="amount_due",
        read=_to_pay,
        extra=lambda s: {
            "sold": s.balance.get("balance"),
            "se_poate_plati": s.balance.get("balancePay"),
            "la_data": s.balance.get("date"),
            "garantie_neachitata": s.balance.get("hasUnpaidGuarantee"),
            "rambursare_in_curs": s.balance.get("refundInProcess"),
        },
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
    ),
    MylineSensorSpec(
        key="open_invoices",
        read=lambda s: len(s.unpaid),
        extra=lambda s: {"facturi": [_invoice_row(i) for i in s.unpaid]},
        icon="mdi:file-document-alert-outline",
    ),
    MylineSensorSpec(
        key="due_date",
        read=_due_text,
        extra=_due_attrs,
        icon="mdi:calendar",
    ),
    MylineSensorSpec(
        key="days_to_due",
        read=_days_text,
        extra=_due_attrs,
        icon="mdi:calendar-clock",
    ),
    MylineSensorSpec(
        key="last_invoice",
        read=lambda s: to_float(s.latest_invoice.get("issuedValue")) if s.latest_invoice else None,
        extra=_latest_invoice_attrs,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
    ),
    MylineSensorSpec(
        key="invoice_archive",
        read=lambda s: len(s.paid_invoices),
        extra=lambda s: {"facturi": [_invoice_row(i) for i in s.paid_invoices[:24]]},
        icon="mdi:archive-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    MylineSensorSpec(
        key="last_payment",
        read=lambda s: to_float(s.latest_payment.get("value")) if s.latest_payment else None,
        extra=_latest_payment_attrs,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
    ),
    MylineSensorSpec(
        key="paid_this_year",
        read=lambda s: s.paid_in_year(_this_year()),
        extra=_payments_attrs,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=2,
    ),
    MylineSensorSpec(
        key="usage_last_month",
        read=_usage_last,
        extra=_usage_attrs,
        unit_from_meter=True,
        icon="mdi:fire",
    ),
    MylineSensorSpec(
        key="usage_this_year",
        read=lambda s: s.usage_in_year(_this_year()),
        extra=_usage_year_attrs,
        unit_from_meter=True,
        icon="mdi:chart-bar",
    ),
    MylineSensorSpec(
        key="reading_history",
        read=_history_last,
        extra=_history_attrs,
        unit_from_meter=True,
        icon="mdi:history",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    MylineSensorSpec(
        key="convention",
        read=_convention_now,
        extra=_convention_attrs,
        unit_from_meter=True,
        icon="mdi:handshake-outline",
    ),
    MylineSensorSpec(
        key="contract",
        read=lambda s: s.details.get("contractName") or s.details.get("productName") or s.details.get("pod"),
        extra=_contract_attrs,
        icon="mdi:file-sign",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MylineEntry,
    add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    add_entities(
        MylineSensor(coord, spec)
        for coord in entry.runtime_data.contracts.values()
        for spec in SPECS
    )


class MylineSensor(MylineEntity, SensorEntity):
    """Un senzor calculat din instantaneul contractului."""

    entity_description: MylineSensorSpec

    def __init__(self, coordinator: MylineCoordinator, spec: MylineSensorSpec) -> None:
        super().__init__(coordinator, spec.key)
        self.entity_description = spec

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.unit_from_meter and self.coordinator.data:
            return self.coordinator.data.unit
        return self.entity_description.native_unit_of_measurement

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.read(self.coordinator.data)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        if self.entity_description.meter_device_class and self.coordinator.data:
            if self.coordinator.data.unit == "kWh":
                return SensorDeviceClass.ENERGY
            return SensorDeviceClass.GAS
        return self.entity_description.device_class

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.coordinator.data is None or self.entity_description.extra is None:
            return None
        return self.entity_description.extra(self.coordinator.data)
