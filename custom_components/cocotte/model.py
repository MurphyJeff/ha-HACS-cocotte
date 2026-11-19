"""Pure flock model: the journal is replayed to compute every value (no HA imports).

Entries are dicts ``{"id", "ts", "type", "data"}``:

* ``oeufs``      eggs collected: ``nombre``. The first collection is a *baseline*: its eggs
  were laid before tracking started, so they count in the total but not in the laying rate.
* ``sac``        a new feed bag is opened: ``kg``, ``prix``. Also a feed expense.
* ``depense``    any expense: ``categorie`` (grain/soins/equipement/autre), ``montant``, ``libelle``.
* ``soin``       a treatment: ``type`` (vermifuge/antiparasitaire/vaccin/autre), ``produit``, ``prix``.
* ``basse_cour`` flock change: ``poules`` (total), ``pondeuses`` (laying hens), ``note``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DAY = 86400.0

ENTRY_EGGS = "oeufs"
ENTRY_BAG = "sac"
ENTRY_EXPENSE = "depense"
ENTRY_CARE = "soin"
ENTRY_FLOCK = "basse_cour"
ENTRY_TYPES = (ENTRY_EGGS, ENTRY_BAG, ENTRY_EXPENSE, ENTRY_CARE, ENTRY_FLOCK)

CATEGORIES = ("grain", "soins", "equipement", "autre")
CARE_TYPES = ("vermifuge", "antiparasitaire", "vaccin", "autre")

MIN_BAG_DAYS = 5  # shorter intervals are typos, not consumption
MAX_BAG_DAYS = 180


@dataclass
class Params:
    hens: int = 7
    layers: int = 6
    bag_kg: float = 20.0
    bag_price: float = 0.0
    initial_g_per_hen_day: float = 90.0
    learning_gain: float = 0.5
    deworm_interval_days: int = 180
    season_start_month: int = 9


@dataclass
class State:
    now: float
    hens: int
    layers: int
    eggs_total: int = 0
    baseline_ts: float | None = None
    eggs_after_baseline: int = 0
    collections: list[tuple[float, int]] = field(default_factory=list)
    feed_kg_day: float = 0.0
    feed_learned: int = 0
    last_bag_ts: float | None = None
    last_bag_kg: float | None = None
    last_bag_price_kg: float | None = None
    expenses: dict[str, float] = field(default_factory=lambda: dict.fromkeys(CATEGORIES, 0.0))
    expense_log: list[tuple[float, str, float]] = field(default_factory=list)
    last_care: dict[str, float] = field(default_factory=dict)
    notes: list[tuple[float, str]] = field(default_factory=list)

    # ---------------------------------------------------------------- laying
    @property
    def tracked_days(self) -> float | None:
        if self.baseline_ts is None:
            return None
        return max((self.now - self.baseline_ts) / DAY, 0.0)

    @property
    def eggs_per_day(self) -> float | None:
        days = self.tracked_days
        if days is None or days < 1:
            return None
        return self.eggs_after_baseline / days

    @property
    def eggs_per_layer_day(self) -> float | None:
        rate = self.eggs_per_day
        return None if rate is None or not self.layers else rate / self.layers

    def eggs_between(self, t0: float, t1: float) -> int:
        return sum(n for ts, n in self.collections if t0 <= ts < t1)

    # ------------------------------------------------------------------ feed
    @property
    def feed_left_kg(self) -> float | None:
        if self.last_bag_ts is None or self.last_bag_kg is None:
            return None
        used = (self.now - self.last_bag_ts) / DAY * self.feed_kg_day
        return max(self.last_bag_kg - used, 0.0)

    @property
    def feed_days_left(self) -> float | None:
        left = self.feed_left_kg
        return None if left is None or not self.feed_kg_day else left / self.feed_kg_day

    @property
    def feed_g_per_hen_day(self) -> float | None:
        return self.feed_kg_day * 1000 / self.hens if self.hens else None

    # ----------------------------------------------------------------- money
    @property
    def expenses_total(self) -> float:
        return sum(self.expenses.values())

    def expenses_since(self, t0: float) -> dict[str, float]:
        out = dict.fromkeys(CATEGORIES, 0.0)
        for ts, cat, amount in self.expense_log:
            if ts >= t0:
                out[cat] = out.get(cat, 0.0) + amount
        return out

    @property
    def cost_per_egg(self) -> float | None:
        """Feed eaten since the baseline + other expenses spread over a year, per egg laid."""
        days = self.tracked_days
        if days is None or days < 3 or not self.eggs_after_baseline:
            return None
        price_kg = self.last_bag_price_kg or 0.0
        feed = self.feed_kg_day * days * price_kg
        other = sum(v for k, v in self.expenses.items() if k != "grain") * days / 365
        return (feed + other) / self.eggs_after_baseline


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def replay(entries: list[dict[str, Any]], params: Params, now: float) -> State:
    st = State(now=now, hens=params.hens, layers=params.layers)
    st.feed_kg_day = params.initial_g_per_hen_day * params.hens / 1000
    if params.bag_price and params.bag_kg:
        st.last_bag_price_kg = params.bag_price / params.bag_kg
    for entry in sorted((e for e in entries if e["ts"] <= now), key=lambda e: e["ts"]):
        ts, kind, d = float(entry["ts"]), entry["type"], entry.get("data", {})
        if kind == ENTRY_EGGS:
            n = int(_num(d.get("nombre")))
            st.eggs_total += n
            st.collections.append((ts, n))
            if st.baseline_ts is None:
                st.baseline_ts = ts
            else:
                st.eggs_after_baseline += n
        elif kind == ENTRY_BAG:
            kg = _num(d.get("kg"), params.bag_kg) or params.bag_kg
            price = _num(d.get("prix"), params.bag_price)
            if st.last_bag_ts is not None and st.last_bag_kg:
                days = (ts - st.last_bag_ts) / DAY
                if MIN_BAG_DAYS <= days <= MAX_BAG_DAYS:
                    observed = st.last_bag_kg / days
                    gain = 1.0 if st.feed_learned == 0 else params.learning_gain
                    st.feed_kg_day += gain * (observed - st.feed_kg_day)
                    st.feed_learned += 1
            st.last_bag_ts, st.last_bag_kg = ts, kg
            if price:
                st.last_bag_price_kg = price / kg
                st.expenses["grain"] += price
                st.expense_log.append((ts, "grain", price))
        elif kind == ENTRY_EXPENSE:
            cat = d.get("categorie", "autre")
            cat = cat if cat in CATEGORIES else "autre"
            amount = _num(d.get("montant"))
            st.expenses[cat] += amount
            st.expense_log.append((ts, cat, amount))
        elif kind == ENTRY_CARE:
            st.last_care[str(d.get("type", "autre"))] = ts
            price = _num(d.get("prix"))
            if price:
                st.expenses["soins"] += price
                st.expense_log.append((ts, "soins", price))
        elif kind == ENTRY_FLOCK:
            if d.get("poules") is not None:
                st.hens = int(_num(d["poules"], st.hens))
            if d.get("pondeuses") is not None:
                st.layers = int(_num(d["pondeuses"], st.layers))
            if d.get("note"):
                st.notes.append((ts, str(d["note"])))
    return st


def next_deworm(state: State, params: Params) -> float | None:
    last = state.last_care.get("vermifuge")
    return None if last is None else last + params.deworm_interval_days * DAY
