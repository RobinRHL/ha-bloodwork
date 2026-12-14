"""Ein Sensor pro Blutwert und Quelle: zeigt den letzten Befund."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SOURCE_DEVICE, signal_new_series, signal_update
from .data import BlutwerteData
from .statistics import statistic_id

# Bewusst KEINE state_class: sonst würde Home Assistant selbst Statistik
# mit dem Zeitpunkt der Eingabe anlegen. Die Verlaufsstatistik mit dem
# Datum der Blutabnahme schreibt die Integration selbst (statistics.py).


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    data: BlutwerteData = entry.runtime_data
    known: set[tuple[str, str]] = set()

    @callback
    def _add(series: set[tuple[str, str]]) -> None:
        new = [s for s in series if s not in known]
        if not new:
            return
        known.update(new)
        async_add_entities(BlutwertSensor(data, m, s) for m, s in sorted(new))

    _add(data.series())

    @callback
    def _on_new_series(marker: str, source: str) -> None:
        _add({(marker, source)})

    entry.async_on_unload(
        async_dispatcher_connect(hass, signal_new_series(entry.entry_id), _on_new_series)
    )


class BlutwertSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:water-outline"

    def __init__(self, data: BlutwerteData, marker: str, source: str) -> None:
        self._data = data
        self._marker = marker
        self._source = source
        entry = data.entry
        info = data.marker_info(marker) or {"name": marker, "unit": None}

        suffix = f"_{source}" if source == SOURCE_DEVICE else ""
        self._attr_unique_id = f"{entry.entry_id}_{marker}{suffix}"
        self._attr_name = info["name"] + (" (Messgerät)" if source == SOURCE_DEVICE else "")
        self._attr_native_unit_of_measurement = info.get("unit")
        if source == SOURCE_DEVICE:
            self._attr_icon = "mdi:needle"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"Blutwerte {entry.title}",
            manufacturer="Blutwerte",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, signal_update(self._data.entry.entry_id), self._handle_update
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    def _history(self) -> list[dict]:
        return self._data.results_for(self._marker, self._source)

    @property
    def native_value(self) -> float | None:
        history = self._history()
        return history[-1]["value"] if history else None

    @property
    def extra_state_attributes(self) -> dict:
        data = self._data
        history = self._history()
        attrs: dict = {
            "wert": self._marker,
            "quelle": self._source,
            "anzahl_befunde": len(history),
            "statistic_id": statistic_id(data, self._marker, self._source),
        }
        if not history:
            low, high = data.reference_range(self._marker)
            attrs.update(referenz_min=low, referenz_max=high)
            return attrs

        last = history[-1]
        low, high = data.range_for_result(last)
        attrs.update(
            datum=data.taken_at(last).date().isoformat(),
            referenz_min=low,
            referenz_max=high,
            status=data.status(last["value"], low, high),
            notiz=last.get("note"),
        )
        if len(history) > 1:
            prev = history[-2]
            attrs.update(
                vorheriger_wert=prev["value"],
                vorheriges_datum=data.taken_at(prev).date().isoformat(),
                veraenderung=round(last["value"] - prev["value"], 4),
            )
        return attrs
