"""Speicherung der Blutwerte pro Person (Config Entry)."""

from __future__ import annotations

from datetime import datetime
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_SEX,
    CONF_USERS,
    DOMAIN,
    MARKERS,
    SEX_FEMALE,
    SEX_MALE,
    STATUS_HIGH,
    STATUS_LOW,
    STATUS_NORMAL,
    STATUS_UNKNOWN,
    STORAGE_VERSION,
)


class BlutwerteData:
    """Hält alle Befunde einer Person und speichert sie in .storage."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.results: list[dict] = []
        self.ranges: dict[str, dict] = {}
        self.custom_markers: dict[str, dict] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.results = data.get("results", [])
        self.ranges = data.get("ranges", {})
        self.custom_markers = data.get("custom_markers", {})

    async def async_save(self) -> None:
        await self._store.async_save(
            {
                "results": self.results,
                "ranges": self.ranges,
                "custom_markers": self.custom_markers,
            }
        )

    async def async_remove_store(self) -> None:
        await self._store.async_remove()

    # ------------------------------------------------------------------ Marker

    def marker_info(self, marker: str) -> dict | None:
        """Name und Einheit eines Werts (Katalog oder selbst angelegt)."""
        if marker in MARKERS:
            return MARKERS[marker]
        return self.custom_markers.get(marker)

    def default_range(self, marker: str) -> tuple[float | None, float | None]:
        info = self.marker_info(marker) or {}
        sex = self.entry.data.get(CONF_SEX)
        if sex == SEX_MALE and "male" in info:
            return tuple(info["male"])  # type: ignore[return-value]
        if sex == SEX_FEMALE and "female" in info:
            return tuple(info["female"])  # type: ignore[return-value]
        if "range" in info:
            return tuple(info["range"])  # type: ignore[return-value]
        return (None, None)

    def reference_range(self, marker: str) -> tuple[float | None, float | None]:
        """Dauerhaft gesetzter Bereich, sonst Standardbereich aus dem Katalog."""
        if marker in self.ranges:
            r = self.ranges[marker]
            return (r.get("low"), r.get("high"))
        return self.default_range(marker)

    def range_for_result(self, result: dict) -> tuple[float | None, float | None]:
        """Bereich vom Befund selbst, sonst der allgemeine Bereich."""
        if result.get("ref_low") is not None or result.get("ref_high") is not None:
            return (result.get("ref_low"), result.get("ref_high"))
        return self.reference_range(result["marker"])

    @staticmethod
    def status(value: float, low: float | None, high: float | None) -> str:
        if low is None and high is None:
            return STATUS_UNKNOWN
        if low is not None and value < low:
            return STATUS_LOW
        if high is not None and value > high:
            return STATUS_HIGH
        return STATUS_NORMAL

    # ---------------------------------------------------------------- Befunde

    @staticmethod
    def taken_at(result: dict) -> datetime:
        return dt_util.parse_datetime(result["taken_at"])  # type: ignore[return-value]

    def series(self) -> set[tuple[str, str]]:
        """Alle vorhandenen Kombinationen aus Wert und Quelle."""
        return {(r["marker"], r["source"]) for r in self.results}

    def results_for(self, marker: str, source: str) -> list[dict]:
        items = [r for r in self.results if r["marker"] == marker and r["source"] == source]
        return sorted(items, key=self.taken_at)

    def add_result(
        self,
        marker: str,
        value: float,
        taken_at: datetime,
        source: str,
        ref_low: float | None = None,
        ref_high: float | None = None,
        note: str | None = None,
    ) -> dict:
        result = {
            "id": uuid.uuid4().hex,
            "marker": marker,
            "value": value,
            "taken_at": taken_at.isoformat(),
            "source": source,
            "ref_low": ref_low,
            "ref_high": ref_high,
            "note": note,
            "created": dt_util.utcnow().isoformat(),
        }
        self.results.append(result)
        return result

    def delete_results(
        self, marker: str, day, source: str | None
    ) -> list[dict]:
        """Löscht alle Befunde eines Werts an einem Tag (optional nur eine Quelle)."""
        removed = [
            r
            for r in self.results
            if r["marker"] == marker
            and dt_util.as_local(self.taken_at(r)).date() == day
            and (source is None or r["source"] == source)
        ]
        ids = {r["id"] for r in removed}
        self.results = [r for r in self.results if r["id"] not in ids]
        return removed

    def delete_by_id(self, result_id: str) -> dict | None:
        for r in self.results:
            if r["id"] == result_id:
                self.results.remove(r)
                return r
        return None

    def can_access(self, user) -> bool:
        """Zugeordnete HA-Benutzer (leer = alle). Admins sehen immer alles."""
        allowed = self.entry.data.get(CONF_USERS) or []
        if not allowed or user is None:
            return True
        return user.is_admin or user.id in allowed

    def export_rows(self) -> list[dict]:
        rows = []
        for r in sorted(self.results, key=self.taken_at):
            local = dt_util.as_local(self.taken_at(r))
            info = self.marker_info(r["marker"]) or {}
            rows.append(
                {
                    "datum": local.date().strftime("%d.%m.%Y"),
                    "uhrzeit": local.strftime("%H:%M"),
                    "marker": r["marker"],
                    "value": r["value"],
                    "unit": info.get("unit"),
                    "source": r["source"],
                    "ref_low": r.get("ref_low"),
                    "ref_high": r.get("ref_high"),
                    "note": r.get("note"),
                    "name": info.get("name"),
                }
            )
        return rows
