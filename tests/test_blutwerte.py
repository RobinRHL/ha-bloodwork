"""Tests: Einrichtung, Eintragen, Rückdatierung, Löschen, Referenzbereiche."""

from datetime import datetime, timedelta

import pytest

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.blutwerte.const import DOMAIN

STAT_HKT = "blutwerte:robin_haematokrit_labor"


@pytest.fixture
async def entry(hass: HomeAssistant, recorder_mock, tmp_path):
    hass.config.config_dir = str(tmp_path)
    e = MockConfigEntry(
        domain=DOMAIN,
        title="Robin",
        unique_id="robin",
        data={"name": "Robin", "sex": "maennlich"},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def _stats(hass, stat_id):
    start = dt_util.utcnow() - timedelta(days=3650)
    return await hass.async_add_executor_job(
        statistics_during_period, hass, start, None, {stat_id}, "hour", None, {"mean"}
    )


async def test_config_flow(hass: HomeAssistant, recorder_mock) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Robin", "sex": "maennlich"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Robin"
    # zweites Mal gleicher Name -> abbrechen
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Robin", "sex": "keine"}
    )
    assert result["type"] is FlowResultType.ABORT


async def test_add_backdated_and_sensor(hass: HomeAssistant, entry) -> None:
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "haematokrit", "value": 44.5, "date": "2025-03-10"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "haematokrit", "value": 53.0, "date": "2026-11-02", "time": "07:30:00",
         "note": "nach Urlaub"},
        blocking=True,
    )
    await hass.async_block_till_done()

    state = hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt")
    assert state is not None, [s.entity_id for s in hass.states.async_all()]
    assert float(state.state) == 53.0
    assert state.attributes["unit_of_measurement"] == "%"
    assert state.attributes["datum"] == "2026-11-02"
    assert state.attributes["status"] == "hoch"  # Männer: 40–52
    assert state.attributes["vorheriger_wert"] == 44.5
    assert state.attributes["veraenderung"] == 8.5
    assert "state_class" not in state.attributes

    await async_wait_recording_done(hass)
    stats = await _stats(hass, STAT_HKT)
    points = stats[STAT_HKT]
    assert [p["mean"] for p in points] == [44.5, 53.0]
    first = dt_util.as_local(dt_util.utc_from_timestamp(points[0]["start"]))
    assert first.date().isoformat() == "2025-03-10"
    assert first.hour == 8


async def test_device_source_separate(hass: HomeAssistant, entry) -> None:
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "haematokrit", "value": 46.0, "date": "2026-12-01", "source": "geraet"},
        blocking=True,
    )
    await hass.async_block_till_done()
    state = hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt_messgerat")
    assert state is not None, [s.entity_id for s in hass.states.async_all()]
    assert float(state.state) == 46.0
    assert state.attributes["statistic_id"] == "blutwerte:robin_haematokrit_geraet"


async def test_reference_ranges(hass: HomeAssistant, entry) -> None:
    # Bereich vom Befund hat Vorrang
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "ferritin", "value": 25, "date": "2026-10-01", "ref_low": 20, "ref_high": 300},
        blocking=True,
    )
    await hass.async_block_till_done()
    s = hass.states.get("sensor.blutwerte_robin_ferritin")
    assert s.attributes["status"] == "normal"
    assert s.attributes["referenz_min"] == 20

    # dauerhafter Bereich greift, wenn der Befund keinen hat
    await hass.services.async_call(
        DOMAIN, "set_reference_range", {"marker": "vitamin_d", "low": 20, "high": 60},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "add_result", {"marker": "vitamin_d", "value": 25, "date": "2026-10-01"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.blutwerte_robin_vitamin_d_25_oh").attributes["status"] == "normal"

    # zurücksetzen -> Standard 30–100 -> niedrig
    await hass.services.async_call(
        DOMAIN, "set_reference_range", {"marker": "vitamin_d"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.blutwerte_robin_vitamin_d_25_oh").attributes["status"] == "niedrig"


async def test_delete_and_rebuild(hass: HomeAssistant, entry) -> None:
    for d, v in (("2026-01-10", 45.0), ("2026-06-10", 47.0)):
        await hass.services.async_call(
            DOMAIN, "add_result", {"marker": "haematokrit", "value": v, "date": d}, blocking=True
        )
    await hass.services.async_call(
        DOMAIN, "delete_result", {"marker": "haematokrit", "date": "2026-06-10"}, blocking=True
    )
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt").state) == 45.0
    await async_wait_recording_done(hass)
    stats = await _stats(hass, STAT_HKT)
    assert [p["mean"] for p in stats[STAT_HKT]] == [45.0]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "delete_result", {"marker": "haematokrit", "date": "2020-01-01"}, blocking=True
        )


async def test_custom_marker_and_errors(hass: HomeAssistant, entry) -> None:
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "add_result", {"marker": "omega3_index", "value": 6.1}, blocking=True
        )
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "omega3_index", "value": 6.1, "marker_name": "Omega-3-Index", "unit": "%"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.blutwerte_robin_omega_3_index") is not None

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "add_result",
            {"marker": "haemoglobin", "value": 9.0, "unit": "mmol/L"}, blocking=True,
        )

    resp = await hass.services.async_call(
        DOMAIN, "list_results", {}, blocking=True, return_response=True
    )
    assert len(resp["results"]) == 1
    assert resp["results"][0]["name"] == "Omega-3-Index"


async def test_persists_after_reload(hass: HomeAssistant, entry) -> None:
    await hass.services.async_call(
        DOMAIN, "add_result", {"marker": "tsh", "value": 1.8, "date": "2026-05-05"}, blocking=True
    )
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.blutwerte_robin_tsh").state) == 1.8
