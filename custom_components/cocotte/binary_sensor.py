"""Cocotte binary sensors."""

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

from . import model
from .const import CONF_LOW_DAYS
from .manager import CocotteManager
from .sensor import CocotteEntity


@dataclass(frozen=True, kw_only=True)
class CocotteBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[CocotteManager], bool | None]


def _feed_low(m: CocotteManager) -> bool | None:
    days = m.state.feed_days_left if m.state else None
    return None if days is None else days <= float(m.conf(CONF_LOW_DAYS))


def _deworm_due(m: CocotteManager) -> bool | None:
    if m.state is None:
        return None
    nxt = model.next_deworm(m.state, m.params)
    return None if nxt is None else nxt <= m.state.now


BINARY = (
    CocotteBinaryDescription(key="feed_low", translation_key="feed_low", device_class=BinarySensorDeviceClass.PROBLEM, value=_feed_low),
    CocotteBinaryDescription(key="deworm_due", translation_key="deworm_due", device_class=BinarySensorDeviceClass.PROBLEM, value=_deworm_due),
)


async def async_setup_entry(hass: HomeAssistant, entry: Any, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    manager: CocotteManager = entry.runtime_data
    async_add_entities(CocotteBinary(manager, d) for d in BINARY)


class CocotteBinary(CocotteEntity, BinarySensorEntity):
    entity_description: CocotteBinaryDescription

    def __init__(self, manager: CocotteManager, description: CocotteBinaryDescription) -> None:
        self.entity_description = description
        self._setup(manager, description.key)

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self._manager)
