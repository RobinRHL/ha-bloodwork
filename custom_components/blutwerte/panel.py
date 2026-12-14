"""Seitenleisten-Eintrag „Blutwerte“."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

PANEL_URL = "blutwerte"
STATIC_URL = "/blutwerte_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"


async def async_register_panel(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return  # z. B. in Tests ohne Oberfläche
    from homeassistant.components import panel_custom  # noqa: PLC0415

    version = await hass.async_add_executor_job(
        lambda: json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
    )
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="blutwerte-panel",
        sidebar_title="Blutwerte",
        sidebar_icon="mdi:water-outline",
        module_url=f"{STATIC_URL}/blutwerte-panel.js?v={version}",
        require_admin=False,
        config={"domain": DOMAIN},
    )
