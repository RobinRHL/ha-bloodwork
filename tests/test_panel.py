"""Test: Seitenleisten-Eintrag wird registriert und die JS-Datei ausgeliefert."""

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.blutwerte.const import DOMAIN


async def test_panel_registered(
    hass: HomeAssistant, recorder_mock, hass_client, tmp_path
) -> None:
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "frontend", {})
    e = MockConfigEntry(domain=DOMAIN, title="Robin", unique_id="robin",
                        data={"name": "Robin", "sex": "keine"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

    panels = hass.data["frontend_panels"]
    assert "blutwerte" in panels
    panel = panels["blutwerte"]
    assert panel.sidebar_title == "Blutwerte"
    module_url = panel.config["_panel_custom"]["module_url"]

    client = await hass_client()
    resp = await client.get(module_url)
    assert resp.status == 200
    assert "customElements.define(\"blutwerte-panel\"" in await resp.text()
