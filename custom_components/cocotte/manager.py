"""Cocotte runtime: persistent journal, replay, alerts."""

from __future__ import annotations

from datetime import timedelta
import time
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import model
from .const import (
    CONF_BAG_KG,
    CONF_BAG_PRICE,
    CONF_DEWORM_DAYS,
    CONF_G_PER_HEN,
    CONF_HENS,
    CONF_LAYERS,
    CONF_LOW_DAYS,
    CONF_SEASON_MONTH,
    DEFAULTS,
    DOMAIN,
    EVENT,
    SIGNAL_UPDATE,
    STORAGE_VERSION,
)


def fmt(value: float, ndigits: int = 2) -> str:
    text = f"{value:.{ndigits}f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


class CocotteManager:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.entries: list[dict[str, Any]] = []
        self.state: model.State | None = None
        self._flags: dict[str, bool] = {}
        self._unsub = None

    # ------------------------------------------------------------- config
    def conf(self, key: str) -> Any:
        return {**DEFAULTS, **self.entry.data, **self.entry.options}.get(key)

    @property
    def params(self) -> model.Params:
        return model.Params(
            hens=int(self.conf(CONF_HENS)),
            layers=int(self.conf(CONF_LAYERS)),
            bag_kg=float(self.conf(CONF_BAG_KG)),
            bag_price=float(self.conf(CONF_BAG_PRICE)),
            initial_g_per_hen_day=float(self.conf(CONF_G_PER_HEN)),
            deworm_interval_days=int(self.conf(CONF_DEWORM_DAYS)),
            season_start_month=int(self.conf(CONF_SEASON_MONTH)),
        )

    # ---------------------------------------------------------- lifecycle
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.entries = data.get("entries", [])
        self._flags = data.get("flags", {})
        self._recompute(fire=False)

    def async_start(self) -> None:
        self._unsub = async_track_time_interval(self.hass, self._tick, timedelta(minutes=15))

    def async_stop(self) -> None:
        if self._unsub:
            self._unsub()

    @callback
    def _tick(self, _now: Any) -> None:
        self._recompute()

    def _save(self) -> None:
        self._store.async_delay_save(lambda: {"entries": self.entries, "flags": self._flags}, 1)

    # ------------------------------------------------------------ journal
    def add_entry(self, kind: str, data: dict[str, Any], ts: float | None = None, notify: bool = True) -> dict[str, Any]:
        if kind not in model.ENTRY_TYPES:
            raise ValueError(f"unknown entry type {kind}")
        entry = {
            "id": uuid.uuid4().hex[:8],
            "ts": float(ts if ts is not None else time.time()),
            "type": kind,
            "data": {k: v for k, v in data.items() if v is not None},
        }
        self.entries.append(entry)
        if kind == model.ENTRY_BAG:
            self._flags["grain_low"] = False
        if kind == model.ENTRY_CARE:
            self._flags["deworm_due"] = False
        self._save()
        self._recompute()
        if notify:
            self._fire("entry_added", entry_id=entry["id"], summary=self.describe(entry))
        return entry

    def delete_entry(self, entry_id: str) -> dict[str, Any]:
        entry = next(e for e in self.entries if e["id"] == entry_id)
        self.entries.remove(entry)
        self._save()
        self._recompute()
        return entry

    def undo_last(self) -> dict[str, Any] | None:
        if not self.entries:
            return None
        return self.delete_entry(self.entries[-1]["id"])

    def journal(self, limit: int = 50) -> list[dict[str, Any]]:
        recent = sorted(self.entries, key=lambda e: e["ts"], reverse=True)[:limit]
        return [{**e, "text": self.describe(e)} for e in recent]

    def describe(self, entry: dict[str, Any]) -> str:
        when = dt_util.as_local(dt_util.utc_from_timestamp(entry["ts"])).strftime("%d/%m %H:%M")
        d, kind = entry["data"], entry["type"]
        if kind == model.ENTRY_EGGS:
            n = int(d.get("nombre", 0))
            txt = f"{n} œuf{'s' if n > 1 else ''} ramassé{'s' if n > 1 else ''} 🥚"
        elif kind == model.ENTRY_BAG:
            txt = f"sac de {fmt(d.get('kg', 0))} kg ouvert"
            if d.get("prix"):
                txt += f" ({fmt(d['prix'])} €)"
        elif kind == model.ENTRY_EXPENSE:
            txt = f"{d.get('libelle', d.get('categorie', 'dépense'))} : {fmt(d.get('montant', 0))} €"
        elif kind == model.ENTRY_CARE:
            txt = f"{d.get('type', 'soin')}" + (f" ({d['produit']})" if d.get("produit") else "")
            if d.get("prix"):
                txt += f" : {fmt(d['prix'])} €"
        else:
            parts = []
            if d.get("poules") is not None:
                parts.append(f"{d['poules']} poules")
            if d.get("pondeuses") is not None:
                parts.append(f"{d['pondeuses']} pondeuses")
            txt = "basse-cour : " + ", ".join(parts) + (f" — {d['note']}" if d.get("note") else "")
        return f"{when} — {txt}"

    # ------------------------------------------------------------- compute
    def season_start(self, now: float | None = None) -> float:
        local = dt_util.as_local(dt_util.utc_from_timestamp(now or time.time()))
        month = int(self.conf(CONF_SEASON_MONTH))
        year = local.year if local.month >= month else local.year - 1
        return local.replace(year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()

    def _recompute(self, fire: bool = True) -> None:
        now = time.time()
        params = self.params
        self.state = model.replay(self.entries, params, now)
        if fire:
            self._check_alerts(params)
        async_dispatcher_send(self.hass, SIGNAL_UPDATE.format(self.entry.entry_id))

    def _check_alerts(self, params: model.Params) -> None:
        st = self.state
        assert st is not None
        days = st.feed_days_left
        low = days is not None and days <= float(self.conf(CONF_LOW_DAYS))
        if low and not self._flags.get("grain_low"):
            self._flags["grain_low"] = True
            self._fire("grain_low", days_left=round(days, 1), kg_left=round(st.feed_left_kg or 0, 1),
                       message=f"Plus que ~{fmt(st.feed_left_kg or 0, 1)} kg de grain ({fmt(days, 0)} jours).")
        nxt = model.next_deworm(st, params)
        due = nxt is not None and nxt <= st.now
        if due and not self._flags.get("deworm_due"):
            self._flags["deworm_due"] = True
            self._fire("deworm_due", message="C'est l'heure du vermifuge 🪱")
        self._save()

    def _fire(self, kind: str, **data: Any) -> None:
        self.hass.bus.async_fire(EVENT, {"type": kind, **data})
