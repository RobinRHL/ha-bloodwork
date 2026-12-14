"""Tests für die Websocket-API des Panels inkl. Zugriffsrechte."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.blutwerte.const import DOMAIN

from .test_blutwerte import entry  # noqa: F401


async def _ws(client, **msg):
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_people_add_data_delete(hass: HomeAssistant, entry, hass_ws_client) -> None:  # noqa: F811
    client = await hass_ws_client(hass)
    res = await _ws(client, type="blutwerte/people")
    assert res["success"]
    assert [p["name"] for p in res["result"]["people"]] == ["Robin"]
    assert len(res["result"]["catalog"]) == 38

    eid = entry.entry_id
    res = await _ws(
        client, type="blutwerte/add", entry_id=eid, date="2026-12-02", source="labor",
        items=[
            {"marker": "haemoglobin", "value": 15.1},
            {"marker": "haematokrit", "value": 44.5, "ref_low": 40, "ref_high": 52},
            {"marker": "omega3_index", "value": 6.1, "marker_name": "Omega-3-Index", "unit": "%"},
        ],
    )
    assert res["success"], res
    assert res["result"]["added"] == 3
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.blutwerte_robin_hamoglobin_hb").state) == 15.1

    res = await _ws(client, type="blutwerte/data", entry_id=eid)
    data = res["result"]
    assert len(data["results"]) == 3
    hkt = next(r for r in data["results"] if r["marker"] == "haematokrit")
    assert hkt["date"] == "2026-12-02" and hkt["status"] == "normal" and hkt["own_range"]
    assert data["markers"]["omega3_index"]["group"] == "Eigene Werte"
    assert data["markers"]["haemoglobin"]["ref_low"] == 13.5

    res = await _ws(client, type="blutwerte/delete", entry_id=eid, result_id=hkt["id"])
    assert res["success"]
    res = await _ws(client, type="blutwerte/data", entry_id=eid)
    assert len(res["result"]["results"]) == 2


async def test_add_is_atomic(hass: HomeAssistant, entry, hass_ws_client) -> None:  # noqa: F811
    client = await hass_ws_client(hass)
    res = await _ws(
        client, type="blutwerte/add", entry_id=entry.entry_id, date="2026-12-02",
        items=[{"marker": "ferritin", "value": 100}, {"marker": "haemoglobin", "value": 9, "unit": "mmol/L"}],
    )
    assert not res["success"] and "umrechnen" in res["error"]["message"]
    res = await _ws(client, type="blutwerte/data", entry_id=entry.entry_id)
    assert res["result"]["results"] == []


async def test_set_range(hass: HomeAssistant, entry, hass_ws_client) -> None:  # noqa: F811
    client = await hass_ws_client(hass)
    res = await _ws(client, type="blutwerte/set_range", entry_id=entry.entry_id,
                    marker="vitamin_d", low=20, high=60)
    assert res["result"]["ref_low"] == 20 and res["result"]["custom_range"]
    res = await _ws(client, type="blutwerte/set_range", entry_id=entry.entry_id, marker="vitamin_d")
    assert res["result"]["ref_low"] == 30 and not res["result"]["custom_range"]


async def test_import_preview_confirm_and_export(
    hass: HomeAssistant, entry, hass_ws_client, tmp_path  # noqa: F811
) -> None:
    f = tmp_path / "x.csv"
    f.write_text("Datum;Hb;Hkt;Quelle\n02.12.2026;15,1;44,5;Labor\n05.12.2026;;46;FORA\n", encoding="utf-8")

    @contextmanager
    def fake(hass, file_id):
        yield f

    client = await hass_ws_client(hass)
    with patch("custom_components.blutwerte.api.process_uploaded_file", fake):
        res = await _ws(client, type="blutwerte/import", entry_id=entry.entry_id, file_id="x")
    r = res["result"]
    assert r["errors"] == [] and r["would_import"] == 3 and r["imported"] == 0
    assert r["preview"][0]["name"] == "Hämoglobin (Hb)"

    res = await _ws(client, type="blutwerte/import_confirm", entry_id=entry.entry_id, token=r["token"])
    assert res["result"]["imported"] == 3
    # Token ist nur einmal gültig
    res = await _ws(client, type="blutwerte/import_confirm", entry_id=entry.entry_id, token=r["token"])
    assert not res["success"]

    res = await _ws(client, type="blutwerte/export", entry_id=entry.entry_id)
    assert res["result"]["filename"].startswith("blutwerte_robin_")
    assert "44,5" in res["result"]["csv"] and "Messgerät" in res["result"]["csv"]

    f.write_text("Datum;Parameter;Messwert\n99.99.2026;Hb;1\n", encoding="utf-8")
    with patch("custom_components.blutwerte.api.process_uploaded_file", fake):
        res = await _ws(client, type="blutwerte/import", entry_id=entry.entry_id, file_id="x")
    assert res["result"]["errors"] and "Zeile 2" in res["result"]["errors"][0]


async def test_access_control(
    hass: HomeAssistant, recorder_mock, hass_ws_client, hass_admin_user,
    hass_read_only_user, hass_read_only_access_token, tmp_path,
) -> None:
    hass.config.config_dir = str(tmp_path)
    # Robin: nur für den Admin; Lena: für den (Nicht-Admin-)Benutzer
    robin = MockConfigEntry(domain=DOMAIN, title="Robin", unique_id="robin",
                            data={"name": "Robin", "sex": "maennlich", "users": [hass_admin_user.id]})
    lena = MockConfigEntry(domain=DOMAIN, title="Lena", unique_id="lena",
                           data={"name": "Lena", "sex": "weiblich", "users": [hass_read_only_user.id]})
    offen = MockConfigEntry(domain=DOMAIN, title="Gast", unique_id="gast",
                            data={"name": "Gast", "sex": "keine"})
    for e in (robin, lena, offen):
        e.add_to_hass(hass)
        assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    user_client = await hass_ws_client(hass, hass_read_only_access_token)
    res = await _ws(user_client, type="blutwerte/people")
    assert [p["name"] for p in res["result"]["people"]] == ["Gast", "Lena"]
    res = await _ws(user_client, type="blutwerte/data", entry_id=robin.entry_id)
    assert not res["success"] and res["error"]["code"] == "not_found"
    res = await _ws(user_client, type="blutwerte/add", entry_id=robin.entry_id,
                    date="2026-12-02", items=[{"marker": "tsh", "value": 2}])
    assert not res["success"]

    admin_client = await hass_ws_client(hass)
    res = await _ws(admin_client, type="blutwerte/people")
    assert [p["name"] for p in res["result"]["people"]] == ["Gast", "Lena", "Robin"]
