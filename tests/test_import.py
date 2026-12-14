"""Tests für Datei-Import und -Export."""

from datetime import timedelta
from pathlib import Path

from openpyxl import Workbook
import pytest

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.blutwerte.const import DOMAIN

from .test_blutwerte import entry  # noqa: F401


def _dir(hass) -> Path:
    return Path(hass.config.config_dir) / "blutwerte"


async def _import(hass, filename, **kw):
    return await hass.services.async_call(
        DOMAIN, "import_file", {"filename": filename, **kw}, blocking=True, return_response=True
    )


async def test_folder_and_template_created(hass: HomeAssistant, entry) -> None:  # noqa: F811
    assert (_dir(hass) / "vorlage.csv").is_file()
    # Vorlage selbst muss importierbar sein
    resp = await _import(hass, "vorlage.csv", dry_run=True)
    assert resp["would_import"] == 3


async def test_long_format_german_excel_csv(hass: HomeAssistant, entry) -> None:  # noqa: F811
    text = (
        "Datum;Parameter;Messwert;Einheit;Quelle;Referenzbereich;Bemerkung\n"
        "02.12.2026;Hämoglobin (Hb);15,1;g/dL;Labor;13,5 - 17,5;nüchtern\n"
        "02.12.2026;Hkt;44,5;%;;40–52;\n"
        "05.12.26;Hämatokrit;46;%;FORA;;\n"
        "02.12.2026;CRP;<0,5;mg/L;Labor;< 5;\n"
        "02.12.2026;GPT (ALT);23;U/L;Labor;;\n"
    )
    (_dir(hass) / "befund.csv").write_bytes(text.encode("cp1252"))
    resp = await _import(hass, "befund.csv")
    await hass.async_block_till_done()
    assert resp["layout"] == "lang"
    assert resp["imported"] == 5

    hb = hass.states.get("sensor.blutwerte_robin_hamoglobin_hb")
    assert float(hb.state) == 15.1 and hb.attributes["referenz_min"] == 13.5
    assert hb.attributes["notiz"] == "nüchtern"
    hkt = hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt")
    assert float(hkt.state) == 44.5 and hkt.attributes["referenz_max"] == 52
    fora = hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt_messgerat")
    assert float(fora.state) == 46.0 and fora.attributes["datum"] == "2026-12-05"
    crp = hass.states.get("sensor.blutwerte_robin_crp")
    assert float(crp.state) == 0.5 and "Originalwert" in crp.attributes["notiz"]
    assert crp.attributes["referenz_max"] == 5
    assert hass.states.get("sensor.blutwerte_robin_gpt_alt") is not None

    # erneuter Import -> alles doppelt -> übersprungen
    resp = await _import(hass, "befund.csv")
    assert resp["imported"] == 0 and resp["skipped_duplicates"] == 5

    await async_wait_recording_done(hass)
    start = dt_util.utcnow() - timedelta(days=3650)
    stats = await hass.async_add_executor_job(
        statistics_during_period, hass, start, None,
        {"blutwerte:robin_haematokrit_geraet"}, "hour", None, {"mean"},
    )
    assert [p["mean"] for p in stats["blutwerte:robin_haematokrit_geraet"]] == [46.0]


async def test_wide_format_comma_csv(hass: HomeAssistant, entry) -> None:  # noqa: F811
    text = (
        "Datum,Hb,Hkt,Ferritin [ng/mL],Vitamin D,Quelle\n"
        "2025-03-10,14.8,43.9,95,28,Labor\n"
        "2026-12-02,15.1,44.5,112,,Labor\n"
    )
    (_dir(hass) / "verlauf.csv").write_text(text, encoding="utf-8")
    resp = await _import(hass, "verlauf.csv")
    await hass.async_block_till_done()
    assert resp["layout"] == "breit"
    assert resp["imported"] == 7  # leere Zelle übersprungen
    fer = hass.states.get("sensor.blutwerte_robin_ferritin")
    assert float(fer.state) == 112 and fer.attributes["vorheriger_wert"] == 95


async def test_xlsx(hass: HomeAssistant, entry) -> None:  # noqa: F811
    from datetime import date

    wb = Workbook()
    ws = wb.active
    ws.append(["Datum", "Parameter", "Messwert", "Einheit"])
    ws.append([date(2026, 11, 1), "TSH", 1.9, "mU/L"])
    ws.append(["01.11.2026", "Omega-3-Index", 6.4, "%"])
    wb.save(_dir(hass) / "labor.xlsx")
    resp = await _import(hass, "labor.xlsx")
    await hass.async_block_till_done()
    assert resp["imported"] == 2
    assert "omega3index" in resp["new_markers"]
    assert float(hass.states.get("sensor.blutwerte_robin_tsh").state) == 1.9
    assert hass.states.get("sensor.blutwerte_robin_omega_3_index") is not None


async def test_errors_are_atomic(hass: HomeAssistant, entry) -> None:  # noqa: F811
    text = (
        "Datum;Parameter;Messwert;Einheit\n"
        "02.12.2026;Ferritin;112;ng/mL\n"
        "31.02.2026;Ferritin;100;ng/mL\n"
        "02.12.2026;Hb;9,3;mmol/L\n"
        "02.12.2026;Fantasiewert;5;\n"
    )
    (_dir(hass) / "kaputt.csv").write_text(text, encoding="utf-8")
    with pytest.raises(ServiceValidationError) as err:
        await _import(hass, "kaputt.csv")
    msg = str(err.value.translation_placeholders)
    assert "Zeile 3" in msg and "Zeile 4" in msg and "Zeile 5" in msg
    assert hass.states.get("sensor.blutwerte_robin_ferritin") is None  # nichts gespeichert


async def test_dry_run_and_paths(hass: HomeAssistant, entry) -> None:  # noqa: F811
    (_dir(hass) / "a.csv").write_text("Datum;Hkt\n01.01.2026;45\n", encoding="utf-8")
    resp = await _import(hass, "a.csv", dry_run=True)
    assert resp["imported"] == 0 and resp["would_import"] == 1
    assert resp["preview"][0]["marker"] == "haematokrit"
    assert hass.states.get("sensor.blutwerte_robin_hamatokrit_hkt") is None

    with pytest.raises(ServiceValidationError):
        await _import(hass, "../configuration.yaml")
    with pytest.raises(ServiceValidationError):
        await _import(hass, "gibtsnicht.csv")


async def test_export_roundtrip(hass: HomeAssistant, entry) -> None:  # noqa: F811
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "ferritin", "value": 112.5, "date": "2026-12-02", "ref_low": 30, "note": "x"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "add_result",
        {"marker": "omega3_index", "value": 6.1, "marker_name": "Omega-3-Index", "unit": "%",
         "source": "geraet"},
        blocking=True,
    )
    resp = await hass.services.async_call(
        DOMAIN, "export_file", {"filename": "backup.csv"}, blocking=True, return_response=True
    )
    assert resp["rows"] == 2
    content = (_dir(hass) / "backup.csv").read_text(encoding="utf-8-sig")
    assert "112,5" in content and "Messgerät" in content

    resp = await _import(hass, "backup.csv", dry_run=True)
    assert resp["would_import"] == 0 and resp["skipped_duplicates"] == 2
