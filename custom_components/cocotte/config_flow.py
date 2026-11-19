"""Setup wizard (3 steps) and options (settings, journal clean-up)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BAG_KG,
    CONF_BAG_PRICE,
    CONF_DEWORM_DAYS,
    CONF_G_PER_HEN,
    CONF_HENS,
    CONF_LAYERS,
    CONF_LOW_DAYS,
    CONF_SEASON_MONTH,
    CONF_START,
    DEFAULTS,
    DOMAIN,
)


def _num(min_v: float, max_v: float, step: float, unit: str | None = None) -> selector.NumberSelector:
    config = selector.NumberSelectorConfig(min=min_v, max=max_v, step=step, mode=selector.NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


def _flock_schema(cur: dict[str, Any]) -> dict[Any, Any]:
    return {
        vol.Required(CONF_HENS, default=cur[CONF_HENS]): _num(1, 500, 1, "poules"),
        vol.Required(CONF_LAYERS, default=cur[CONF_LAYERS]): _num(0, 500, 1, "poules"),
    }


def _feed_schema(cur: dict[str, Any]) -> dict[Any, Any]:
    return {
        vol.Required(CONF_BAG_KG, default=cur[CONF_BAG_KG]): _num(1, 100, 0.5, "kg"),
        vol.Required(CONF_BAG_PRICE, default=cur[CONF_BAG_PRICE]): _num(0, 500, 0.01, "€"),
        vol.Required(CONF_G_PER_HEN, default=cur[CONF_G_PER_HEN]): _num(20, 300, 5, "g"),
    }


def _settings_schema(cur: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            **_flock_schema(cur),
            **_feed_schema(cur),
            vol.Required(CONF_LOW_DAYS, default=cur[CONF_LOW_DAYS]): _num(0, 60, 1, "j"),
            vol.Required(CONF_DEWORM_DAYS, default=cur[CONF_DEWORM_DAYS]): _num(30, 730, 1, "j"),
            vol.Required(CONF_SEASON_MONTH, default=cur[CONF_SEASON_MONTH]): _num(1, 12, 1),
        }
    )


class CocotteConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """1/3 — the flock."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_feed()
        schema = vol.Schema({vol.Required("nom", default="Poulailler"): selector.TextSelector(), **_flock_schema(DEFAULTS)})
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_feed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """2/3 — the feed."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_start()
        return self.async_show_form(step_id="feed", data_schema=vol.Schema(_feed_schema(DEFAULTS)))

    async def async_step_start(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """3/3 — starting point."""
        if user_input is not None:
            data = dict(self._data)
            name = data.pop("nom", "Poulailler")
            return self.async_create_entry(title=name, data={CONF_START: user_input}, options=data)
        schema = vol.Schema({vol.Optional("dernier_sac"): selector.DateSelector()})
        return self.async_show_form(step_id="start", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        return CocotteOptionsFlow()


class CocotteOptionsFlow(OptionsFlow):
    def _current(self) -> dict[str, Any]:
        return {**DEFAULTS, **self.config_entry.options}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["settings", "journal"])

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        return self.async_show_form(step_id="settings", data_schema=_settings_schema(self._current()))

    async def async_step_journal(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        mgr = self.config_entry.runtime_data
        if user_input is not None:
            for entry_id in user_input.get("supprimer", []):
                mgr.delete_entry(entry_id)
            return self.async_create_entry(data=dict(self.config_entry.options))
        options = [{"value": e["id"], "label": e["text"]} for e in mgr.journal(100)]
        schema = vol.Schema(
            {vol.Optional("supprimer", default=[]): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options, multiple=True, mode=selector.SelectSelectorMode.LIST)
            )}
        )
        return self.async_show_form(step_id="journal", data_schema=schema)
