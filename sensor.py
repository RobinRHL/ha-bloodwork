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

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self._data.marker_info(self._marker) is None:
            return None
        return self._data.display_unit(self._marker)

    def _history(self) -> list[dict]:
        return self._data.results_for(self._marker, self._source)

    @property
    def native_value(self) -> float | None:
        history = self._history()
        return self._data.value_disp(history[-1]) if history else None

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
        olo, ohi = data.range_disp(self._marker, "optimal")
        if olo is not None or ohi is not None:
            attrs.update(ziel_min=olo, ziel_max=ohi)
        if not history:
            low, high = data.range_disp(self._marker)
            attrs.update(referenz_min=low, referenz_max=high)
            return attrs

        last = history[-1]
        low, high = data.result_range_disp(last)
        attrs.update(
            datum=data.taken_at(last).date().isoformat(),
            referenz_min=low,
            referenz_max=high,
            status=data.result_status(last),
            notiz=last.get("note"),
        )
        if (ost := data.optimal_status(last)) is not None:
            attrs["ziel_status"] = ost
        if len(history) > 1:
            prev = history[-2]
            pv = data.value_disp(prev)
            attrs.update(
                vorheriger_wert=pv,
                vorheriges_datum=data.taken_at(prev).date().isoformat(),
                veraenderung=round(data.value_disp(last) - pv, 4),
            )
        return attrs
