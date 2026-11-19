"""Cocotte — the hen house, in Home Assistant."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from . import model
from .const import CONF_START, DOMAIN
from .manager import CocotteManager

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
type CocotteConfigEntry = ConfigEntry[CocotteManager]

WHEN = {vol.Optional("when"): cv.datetime}
EUR = vol.All(vol.Coerce(float), vol.Range(min=0))
SERVICES: dict[str, vol.Schema] = {
    "oeufs": vol.Schema({vol.Required("nombre"): vol.All(vol.Coerce(int), vol.Range(min=0, max=500)), **WHEN}),
    "nouveau_sac": vol.Schema({vol.Optional("kg"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=100)), vol.Optional("prix"): EUR, **WHEN}),
    "depense": vol.Schema(
        {vol.Required("categorie"): vol.In(model.CATEGORIES), vol.Required("montant"): EUR, vol.Required("libelle"): cv.string, **WHEN}
    ),
    "soin": vol.Schema(
        {vol.Required("type"): vol.In(model.CARE_TYPES), vol.Optional("produit"): cv.string, vol.Optional("prix"): EUR, **WHEN}
    ),
    "basse_cour": vol.Schema(
        {
            vol.Optional("poules"): vol.All(vol.Coerce(int), vol.Range(min=0, max=500)),
            vol.Optional("pondeuses"): vol.All(vol.Coerce(int), vol.Range(min=0, max=500)),
            vol.Optional("note"): cv.string,
            **WHEN,
        }
    ),
    "annuler": vol.Schema({}),
    "supprimer": vol.Schema({vol.Required("entry_id"): cv.string}),
    "journal": vol.Schema({vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=1000))}),
}
KINDS = {
    "oeufs": model.ENTRY_EGGS,
    "nouveau_sac": model.ENTRY_BAG,
    "depense": model.ENTRY_EXPENSE,
    "soin": model.ENTRY_CARE,
    "basse_cour": model.ENTRY_FLOCK,
}


def _manager(hass: HomeAssistant) -> CocotteManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Cocotte n'est pas chargée (les poules sont-elles couchées ?)")
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def handle(call: ServiceCall) -> ServiceResponse:
        mgr = _manager(hass)
        data = dict(call.data)
        when = data.pop("when", None)
        ts = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt_util.get_default_time_zone())
            ts = when.timestamp()
        name = call.service
        try:
            if name in KINDS:
                if name == "nouveau_sac":
                    data.setdefault("kg", mgr.params.bag_kg)
                    data.setdefault("prix", mgr.params.bag_price or None)
                entry = mgr.add_entry(KINDS[name], data, ts)
            elif name == "annuler":
                entry = mgr.undo_last()
            elif name == "supprimer":
                entry = mgr.delete_entry(data["entry_id"])
            else:
                return {"journal": mgr.journal(data["limit"])}
        except StopIteration as err:
            raise ServiceValidationError("Entrée introuvable") from err
        return {"entry": entry, "text": mgr.describe(entry) if entry else None}

    for name, schema in SERVICES.items():
        hass.services.async_register(DOMAIN, name, handle, schema, supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CocotteConfigEntry) -> bool:
    manager = CocotteManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    start = entry.data.get(CONF_START)
    if start and not manager.entries:
        _bootstrap(manager, start)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


def _bootstrap(manager: CocotteManager, start: dict) -> None:
    """Seed the journal from the setup wizard (runs once, on an empty journal)."""
    bag = start.get("dernier_sac")
    if bag:
        when = dt_util.parse_datetime(bag) or dt_util.parse_datetime(f"{bag} 12:00:00")
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt_util.get_default_time_zone())
            manager.add_entry(
                model.ENTRY_BAG, {"kg": manager.params.bag_kg, "prix": manager.params.bag_price or None},
                when.timestamp(), notify=False,
            )


async def _reload(hass: HomeAssistant, entry: CocotteConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: CocotteConfigEntry) -> bool:
    entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
