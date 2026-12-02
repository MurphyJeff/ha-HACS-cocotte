"""Cocotte sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
import time
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import model
from .const import DOMAIN, JOURNAL_ATTR_SIZE, SIGNAL_UPDATE
from .manager import CocotteManager

EGGS = "œufs"
DAY = model.DAY


@dataclass(frozen=True, kw_only=True)
class CocotteSensorDescription(SensorEntityDescription):
    value: Callable[[CocotteManager], Any]
    attrs: Callable[[CocotteManager], dict[str, Any]] | None = None


def _r(value: float | None, ndigits: int = 1) -> float | None:
    return None if value is None else round(value, ndigits)


def _st(m: CocotteManager) -> model.State:
    assert m.state is not None
    return m.state


def _midnight() -> float:
    return dt_util.start_of_local_day().timestamp()


def _ts(value: float | None) -> Any:
    return None if value is None else dt_util.utc_from_timestamp(value)


def _eggs(m: CocotteManager, t0: float) -> int:
    return _st(m).eggs_between(t0, time.time() + 1)


def _per_day(m: CocotteManager, days: int) -> list[dict[str, Any]]:
    """Eggs per local day, oldest first, from the journal (back-dated entries land on their day)."""
    today = dt_util.now().date()
    out = []
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        t0 = dt_util.start_of_local_day(day).timestamp()
        t1 = dt_util.start_of_local_day(day + timedelta(days=1)).timestamp()
        out.append({"jour": day.isoformat(), "oeufs": _st(m).eggs_between(t0, t1)})
    return out


SENSORS: tuple[CocotteSensorDescription, ...] = (
    CocotteSensorDescription(
        key="eggs_today", translation_key="eggs_today", native_unit_of_measurement=EGGS,
        value=lambda m: _eggs(m, _midnight()),
        attrs=lambda m: {"hier": _st(m).eggs_between(_midnight() - DAY, _midnight())},
    ),
    CocotteSensorDescription(
        key="eggs_week", translation_key="eggs_week", native_unit_of_measurement=EGGS,
        value=lambda m: _eggs(m, time.time() - 7 * DAY),
    ),
    CocotteSensorDescription(
        key="eggs_month", translation_key="eggs_month", native_unit_of_measurement=EGGS,
        value=lambda m: _eggs(m, time.time() - 30 * DAY),
        attrs=lambda m: {"par_jour": _per_day(m, 30)},
    ),
    CocotteSensorDescription(
        key="eggs_season", translation_key="eggs_season", native_unit_of_measurement=EGGS,
        value=lambda m: _eggs(m, m.season_start()),
    ),
    CocotteSensorDescription(
        key="eggs_total", translation_key="eggs_total", native_unit_of_measurement=EGGS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda m: _st(m).eggs_total,
    ),
    CocotteSensorDescription(
        key="laying_rate", translation_key="laying_rate", native_unit_of_measurement="œufs/j",
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
        value=lambda m: _r(_st(m).eggs_per_day, 2),
        attrs=lambda m: {
            "par_poule_et_par_jour": _r(_st(m).eggs_per_layer_day, 2),
            "taux_de_ponte_pct": None if _st(m).eggs_per_layer_day is None else round(100 * _st(m).eggs_per_layer_day, 0),
            "jours_suivis": _r(_st(m).tracked_days, 1),
            "pondeuses": _st(m).layers,
        },
    ),
    CocotteSensorDescription(
        key="feed_left", translation_key="feed_left", device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS, state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value=lambda m: _r(_st(m).feed_left_kg),
        attrs=lambda m: {
            "conso_kg_par_jour": _r(_st(m).feed_kg_day, 2),
            "grammes_par_poule": _r(_st(m).feed_g_per_hen_day, 0),
            "sacs_mesures": _st(m).feed_learned,
            "dernier_sac": None if _st(m).last_bag_ts is None else _ts(_st(m).last_bag_ts).isoformat(),
        },
    ),
    CocotteSensorDescription(
        key="feed_days", translation_key="feed_days", device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS, suggested_display_precision=0,
        value=lambda m: _r(_st(m).feed_days_left, 1),
    ),
    CocotteSensorDescription(
        key="feed_next_bag", translation_key="feed_next_bag", device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda m: None if _st(m).feed_days_left is None else _ts(time.time() + _st(m).feed_days_left * DAY),
    ),
    CocotteSensorDescription(
        key="cost_per_egg", translation_key="cost_per_egg", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="€", suggested_display_precision=2,
        value=lambda m: _r(_st(m).cost_per_egg, 3),
    ),
    CocotteSensorDescription(
        key="expenses_season", translation_key="expenses_season", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="€", suggested_display_precision=2,
        value=lambda m: _r(sum(_st(m).expenses_since(m.season_start()).values()), 2),
        attrs=lambda m: {
            **{k: round(v, 2) for k, v in _st(m).expenses_since(m.season_start()).items()},
            "depuis_le_debut": round(_st(m).expenses_total, 2),
        },
    ),
    CocotteSensorDescription(
        key="next_deworm", translation_key="next_deworm", device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda m: _ts(model.next_deworm(_st(m), m.params)),
        attrs=lambda m: {f"dernier_{k}": _ts(v).isoformat() for k, v in _st(m).last_care.items()},
    ),
    CocotteSensorDescription(
        key="hens", translation_key="hens", native_unit_of_measurement="poules",
        value=lambda m: _st(m).hens,
        attrs=lambda m: {
            "pondeuses": _st(m).layers,
            "notes": [f"{dt_util.as_local(_ts(ts)).strftime('%d/%m/%Y')} — {n}" for ts, n in _st(m).notes[-10:]],
        },
    ),
    CocotteSensorDescription(
        key="journal", translation_key="journal",
        value=lambda m: m.journal(1)[0]["text"] if m.entries else None,
        attrs=lambda m: {"entrees": [{"id": e["id"], "text": e["text"]} for e in m.journal(JOURNAL_ATTR_SIZE)]},
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: Any, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    manager: CocotteManager = entry.runtime_data
    async_add_entities(CocotteSensor(manager, desc) for desc in SENSORS)


def device_info(manager: CocotteManager) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, manager.entry.entry_id)},
        name=manager.entry.title,
        manufacturer="Cocotte",
        model="Poulailler",
    )


class CocotteEntity:
    _attr_has_entity_name = True
    _attr_should_poll = False

    def _setup(self, manager: CocotteManager, key: str) -> None:
        self._manager = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_device_info = device_info(manager)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(  # type: ignore[attr-defined]
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE.format(self._manager.entry.entry_id), self._update)  # type: ignore[attr-defined]
        )

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()  # type: ignore[attr-defined]


class CocotteSensor(CocotteEntity, SensorEntity):
    entity_description: CocotteSensorDescription

    def __init__(self, manager: CocotteManager, description: CocotteSensorDescription) -> None:
        self.entity_description = description
        self._setup(manager, description.key)

    @property
    def native_value(self) -> Any:
        if self._manager.state is None:
            return None
        return self.entity_description.value(self._manager)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._manager.state is None or self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(self._manager)
