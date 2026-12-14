"""Tests für den Import-Dialog mit Datei-Upload (Options Flow)."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .test_blutwerte import entry  # noqa: F401


def _fake_upload(path: Path):
    @contextmanager
    def _cm(hass, file_id):
        yield path

    return patch("custom_components.blutwerte.config_flow.process_uploaded_file", _cm)


async def _upload(hass, entry, path: Path):  # noqa: F811
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    with _fake_upload(path):
        return await hass.config_entries.options.async_configure(
            result["flow_id"], {"file": str(uuid.uuid4()), "skip_duplicates": True}
        )


async def test_upload_preview_and_import(hass: HomeAssistant, entry, tmp_path) -> None:  # noqa: F811
    f = tmp_path / "befund.csv"
    f.write_text(
        "Datum;Parameter;Messwert;Einheit\n02.12.2026;Ferritin;112;ng/mL\n02.12.2026;Hkt;44,5;%\n",
        encoding="utf-8",
    )
    result = await _upload(hass, entry, f)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "confirm"
    preview = result["description_placeholders"]["preview"]
    assert "**2** neue Einträge" in preview and "| 02.12.2026 | Ferritin | 112 ng/mL | Labor |" in preview
    assert hass.states.get("sensor.blutwerte_robin_ferritin") is None  # noch nichts gespeichert

    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "imported"
    assert float(hass.states.get("sensor.blutwerte_robin_ferritin").state) == 112
    # Einstellungen des Eintrags unverändert, kein Neuladen nötig
    assert entry.data["sex"] == "maennlich"

    # gleiche Datei nochmal -> nichts Neues
    result = await _upload(hass, entry, f)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "nothing_new"


async def test_upload_with_errors_shows_details(hass: HomeAssistant, entry, tmp_path) -> None:  # noqa: F811
    f = tmp_path / "kaputt.csv"
    f.write_text("Datum;Parameter;Messwert\n31.02.2026;Ferritin;112\n", encoding="utf-8")
    result = await _upload(hass, entry, f)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    assert result["errors"] == {"base": "import_failed"}
    assert "Zeile 2" in result["description_placeholders"]["details"]


async def test_upload_xlsx(hass: HomeAssistant, entry, tmp_path) -> None:  # noqa: F811
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Datum", "Hb", "Hkt"])
    wb.active.append(["02.12.2026", 15.1, 44.5])
    f = tmp_path / "verlauf.xlsx"
    wb.save(f)
    result = await _upload(hass, entry, f)
    assert result["step_id"] == "confirm"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["reason"] == "imported"
    assert float(hass.states.get("sensor.blutwerte_robin_hamoglobin_hb").state) == 15.1
