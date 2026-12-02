"""Integration tests in a real (test) Home Assistant."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cocotte.const import DOMAIN


def _v(hass, eid):
    return hass.states.get(eid).state


async def _wizard(hass: HomeAssistant) -> None:
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"nom": "Poulailler", "poules": 7, "pondeuses": 6})
    assert r["step_id"] == "feed"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"sac_kg": 20, "prix_sac": 20, "grammes_par_poule": 100})
    assert r["step_id"] == "start"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_eggs_feed_and_cost(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _wizard(hass)
    await hass.services.async_call(DOMAIN, "nouveau_sac", {}, blocking=True)
    await hass.services.async_call(DOMAIN, "oeufs", {"nombre": 8}, blocking=True)
    freezer.tick(timedelta(days=4))
    await hass.services.async_call(DOMAIN, "oeufs", {"nombre": 10}, blocking=True)
    await hass.async_block_till_done()
    assert _v(hass, "sensor.poulailler_oeufs_au_total") == "18"
    assert float(_v(hass, "sensor.poulailler_ponte")) == 2.5
    assert abs(float(_v(hass, "sensor.poulailler_grain_restant")) - (20 - 4 * 0.7)) < 0.05
    assert float(_v(hass, "sensor.poulailler_cout_par_oeuf")) == round(0.7 * 4 * 1.0 / 10, 3)
    assert _v(hass, "binary_sensor.poulailler_grain_bas") == "off"

    await hass.services.async_call(DOMAIN, "annuler", {}, blocking=True)
    await hass.async_block_till_done()
    assert _v(hass, "sensor.poulailler_oeufs_au_total") == "8"


async def test_low_feed_fires_event(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _wizard(hass)
    events = []
    hass.bus.async_listen("cocotte_event", events.append)
    await hass.services.async_call(DOMAIN, "nouveau_sac", {}, blocking=True)
    freezer.tick(timedelta(days=26))
    await hass.services.async_call(DOMAIN, "oeufs", {"nombre": 1}, blocking=True)  # triggers a recompute
    await hass.async_block_till_done()
    assert _v(hass, "binary_sensor.poulailler_grain_bas") == "on"
    assert any(ev.data["type"] == "grain_low" for ev in events)


async def test_options_journal_delete(hass: HomeAssistant) -> None:
    await _wizard(hass)
    await hass.services.async_call(DOMAIN, "depense", {"categorie": "equipement", "montant": 42, "libelle": "Grillage"}, blocking=True)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    entry_id = entry.runtime_data.entries[0]["id"]
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "journal"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"supprimer": [entry_id]})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.entries == []


async def test_dashboard_entities_exist(hass: HomeAssistant) -> None:
    import pathlib
    import re

    await _wizard(hass)
    view = (pathlib.Path(__file__).parents[1] / "dashboard" / "cocotte_view.yaml").read_text()
    for eid in set(re.findall(r"\b(?:sensor|binary_sensor)\.poulailler_[a-z0-9_]+", view)):
        assert hass.states.get(eid) is not None, eid


async def test_eggs_per_day_includes_backdated(hass: HomeAssistant) -> None:
    from homeassistant.util import dt as dt_util

    await _wizard(hass)
    now = dt_util.now()
    two_days_ago = (now - timedelta(days=2)).replace(hour=17, minute=0, second=0, microsecond=0)
    await hass.services.async_call(DOMAIN, "oeufs", {"nombre": 4, "when": two_days_ago}, blocking=True)
    await hass.services.async_call(DOMAIN, "oeufs", {"nombre": 1}, blocking=True)
    await hass.async_block_till_done()
    days = hass.states.get("sensor.poulailler_oeufs_30_jours").attributes["par_jour"]
    assert len(days) == 30
    assert days[-1] == {"jour": now.date().isoformat(), "oeufs": 1}
    assert days[-3] == {"jour": two_days_ago.date().isoformat(), "oeufs": 4}
    assert days[-2]["oeufs"] == 0
