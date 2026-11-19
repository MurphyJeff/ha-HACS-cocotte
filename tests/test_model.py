"""Unit tests of the pure flock model."""

import importlib.util
import pathlib
import sys

import pytest

_spec = importlib.util.spec_from_file_location(
    "cocotte_model", pathlib.Path(__file__).parents[1] / "custom_components" / "cocotte" / "model.py"
)
model = importlib.util.module_from_spec(_spec)
sys.modules["cocotte_model"] = model
_spec.loader.exec_module(model)

D = model.DAY


def e(day, kind, **data):
    return {"id": f"{kind}-{day}", "ts": day * D, "type": kind, "data": data}


def test_first_collection_is_a_baseline():
    st = model.replay([e(0, "oeufs", nombre=8), e(3, "oeufs", nombre=8), e(5, "oeufs", nombre=3)], model.Params(layers=5), now=5.5 * D)
    assert st.eggs_total == 19
    assert st.eggs_per_day == pytest.approx(11 / 5.5)
    assert st.eggs_per_layer_day == pytest.approx(11 / 5.5 / 5)


def test_feed_rate_is_learned_from_bag_intervals():
    p = model.Params(hens=7, bag_kg=20, initial_g_per_hen_day=90)
    entries = [e(0, "sac", kg=20, prix=16.30), e(28, "sac", kg=20, prix=16.95), e(67, "sac", kg=20, prix=16.95)]
    st = model.replay(entries, p, now=83 * D)
    first = 20 / 28  # first observation replaces the guess
    expected = first + 0.5 * (20 / 39 - first)
    assert st.feed_kg_day == pytest.approx(expected)
    assert st.feed_left_kg == pytest.approx(20 - 16 * expected)
    assert st.expenses["grain"] == pytest.approx(50.20)


def test_absurd_bag_interval_is_ignored():
    st = model.replay([e(0, "sac", kg=20), e(1, "sac", kg=20)], model.Params(hens=7, initial_g_per_hen_day=100), now=2 * D)
    assert st.feed_kg_day == pytest.approx(0.7)
    assert st.feed_learned == 0


def test_cost_per_egg_includes_amortised_expenses():
    p = model.Params(hens=7, bag_kg=20, bag_price=20, initial_g_per_hen_day=100)
    entries = [e(0, "oeufs", nombre=5), e(1, "soin", type="vermifuge", prix=36.5), e(10, "oeufs", nombre=20)]
    st = model.replay(entries, p, now=10 * D)
    feed = 0.7 * 10 * 1.0
    other = 36.5 * 10 / 365
    assert st.cost_per_egg == pytest.approx((feed + other) / 20)
    assert model.next_deworm(st, p) == pytest.approx(1 * D + 180 * D)


def test_flock_changes_and_expenses():
    entries = [e(0, "basse_cour", pondeuses=5, note="mue d'une Marans"), e(1, "depense", categorie="equipement", montant=42, libelle="grillage")]
    st = model.replay(entries, model.Params(hens=7, layers=6), now=2 * D)
    assert (st.hens, st.layers) == (7, 5)
    assert st.expenses["equipement"] == 42
    assert st.notes[0][1] == "mue d'une Marans"
