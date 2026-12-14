"""Speicherung der Blutwerte pro Person (Config Entry)."""

from __future__ import annotations

from datetime import datetime
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import units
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

OPT_IN = "im_ziel"
OPT_OUT = "ausserhalb_ziel"


def _r(v: float | None) -> float | None:
    return None if v is None else round(v, 4)


def _sig(v: float | None, digits: int = 3) -> float | None:
    """Umgerechnete Bereichsgrenzen auf sinnvolle Stellen runden (8,669 -> 8,67)."""
    if v is None or v == 0:
        return v
    from math import floor, log10  # noqa: PLC0415

    return round(v, max(0, digits - 1 - floor(log10(abs(v)))))


class BlutwerteData:
    """Hält alle Befunde einer Person und speichert sie in .storage.

    Werte werden in der eingegebenen Einheit gespeichert (Feld "unit"; fehlt es,
    gilt die Grundeinheit). Bereiche auf Wert-Ebene (ranges/optimal) liegen in
    der Grundeinheit. Angezeigt wird in der Anzeigeeinheit (display_units).
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.results: list[dict] = []
        self.ranges: dict[str, dict] = {}
        self.optimal: dict[str, dict] = {}
        self.display_units: dict[str, str] = {}
        self.custom_markers: dict[str, dict] = {}

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.results = data.get("results", [])
        self.ranges = data.get("ranges", {})
        self.optimal = data.get("optimal", {})
        self.display_units = data.get("display_units", {})
        self.custom_markers = data.get("custom_markers", {})
        # Migration aus 0.4: Einträge ohne Einheit bekommen die Einheit des damaligen
        # eigenen Werts (sonst würde z. B. Lp(a) in g/l jetzt als mg/dl gelesen).
        for r in self.results:
            if not r.get("unit"):
                cm = self.custom_markers.get(r["marker"])
                r["unit"] = cm["unit"] if cm else (MARKERS.get(r["marker"]) or {}).get("unit")

    async def async_save(self) -> None:
        await self._store.async_save(
            {
                "results": self.results,
                "ranges": self.ranges,
                "optimal": self.optimal,
                "display_units": self.display_units,
                "custom_markers": self.custom_markers,
            }
        )

    async def async_remove_store(self) -> None:
        await self._store.async_remove()

    # ------------------------------------------------------------------ Marker

    def marker_info(self, marker: str) -> dict | None:
        if marker in MARKERS:
            return MARKERS[marker]
        return self.custom_markers.get(marker)

    def display_unit(self, marker: str) -> str:
        info = self.marker_info(marker) or {"unit": ""}
        pref = self.display_units.get(marker)
        if pref and units.factor(info, pref) is not None:
            return units.label(info, pref)
        return info["unit"]

    def to_display(self, marker: str, value: float | None, unit: str | None = None) -> float | None:
        """Wert aus `unit` (None = Grundeinheit) in die Anzeigeeinheit."""
        info = self.marker_info(marker)
        if info is None or value is None:
            return value
        return _r(units.convert(info, value, unit or info["unit"], self.display_unit(marker)))

    def to_base(self, marker: str, value: float | None, unit: str | None) -> float | None:
        info = self.marker_info(marker)
        if info is None or value is None:
            return value
        return units.convert(info, value, unit or info["unit"], info["unit"])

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
        """Normbereich in Grundeinheit: dauerhaft gesetzt, sonst Katalog."""
        if marker in self.ranges:
            r = self.ranges[marker]
            return (r.get("low"), r.get("high"))
        return self.default_range(marker)

    def optimal_range(self, marker: str) -> tuple[float | None, float | None]:
        r = self.optimal.get(marker) or {}
        return (r.get("low"), r.get("high"))

    def _bound_disp(self, marker: str, value: float | None, unit: str | None = None) -> float | None:
        info = self.marker_info(marker)
        out = self.to_display(marker, value, unit)
        if info is None or units.same_unit(unit or info["unit"], self.display_unit(marker)):
            return out
        return _sig(out)

    def range_disp(self, marker: str, kind: str = "normal") -> tuple[float | None, float | None]:
        lo, hi = self.optimal_range(marker) if kind == "optimal" else self.reference_range(marker)
        return (self._bound_disp(marker, lo), self._bound_disp(marker, hi))

    def result_range_disp(self, result: dict) -> tuple[float | None, float | None]:
        """Normbereich für einen Befund in Anzeigeeinheit (Befund-Bereich hat Vorrang)."""
        m = result["marker"]
        if result.get("ref_low") is not None or result.get("ref_high") is not None:
            u = result.get("unit")
            return (self._bound_disp(m, result.get("ref_low"), u), self._bound_disp(m, result.get("ref_high"), u))
        return self.range_disp(m)

    def value_disp(self, result: dict) -> float:
        return self.to_display(result["marker"], result["value"], result.get("unit"))

    @staticmethod
    def status(value: float, low: float | None, high: float | None) -> str:
        if low is None and high is None:
            return STATUS_UNKNOWN
        if low is not None and value < low:
            return STATUS_LOW
        if high is not None and value > high:
            return STATUS_HIGH
        return STATUS_NORMAL

    def optimal_status(self, result: dict) -> str | None:
        lo, hi = self.range_disp(result["marker"], "optimal")
        if lo is None and hi is None:
            return None
        v = self.value_disp(result)
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            return OPT_OUT
        return OPT_IN

    def result_status(self, result: dict) -> str:
        lo, hi = self.result_range_disp(result)
        return self.status(self.value_disp(result), lo, hi)

    # ---------------------------------------------------------------- Befunde

    @staticmethod
    def taken_at(result: dict) -> datetime:
        return dt_util.parse_datetime(result["taken_at"])  # type: ignore[return-value]

    def series(self) -> set[tuple[str, str]]:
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
        unit: str | None = None,
    ) -> dict:
        info = self.marker_info(marker) or {"unit": unit}
        result = {
            "id": uuid.uuid4().hex,
            "marker": marker,
            "value": value,
            "unit": units.label(info, unit) if unit else info.get("unit"),
            "taken_at": taken_at.isoformat(),
            "source": source,
            "ref_low": ref_low,
            "ref_high": ref_high,
            "note": note,
            "created": dt_util.utcnow().isoformat(),
        }
        self.results.append(result)
        # Erste Eingabe in einer anderen Einheit -> diese Einheit auch anzeigen
        if marker not in self.display_units and unit and info.get("unit") and not units.same_unit(unit, info["unit"]):
            self.display_units[marker] = result["unit"]
        return result

    def signature(self, marker: str, source: str, day, value: float, unit: str | None) -> tuple:
        """Zum Erkennen doppelter Einträge (Wert in Grundeinheit, gerundet)."""
        base = self.to_base(marker, value, unit)
        return (marker, source, day, round(base, 3) if base is not None else None)

    def delete_results(self, marker: str, day, source: str | None) -> list[dict]:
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
            olo, ohi = self.optimal_range(r["marker"])
            u = r.get("unit") or info.get("unit")
            rows.append(
                {
                    "datum": local.date().strftime("%d.%m.%Y"),
                    "uhrzeit": local.strftime("%H:%M"),
                    "marker": r["marker"],
                    "value": r["value"],
                    "unit": u,
                    "source": r["source"],
                    "ref_low": r.get("ref_low"),
                    "ref_high": r.get("ref_high"),
                    # Zielbereich in der Einheit dieser Zeile, damit der Re-Import stimmt
                    "opt_low": _r(units.convert(info, olo, info["unit"], u)) if info and olo is not None else None,
                    "opt_high": _r(units.convert(info, ohi, info["unit"], u)) if info and ohi is not None else None,
                    "note": r.get("note"),
                    "name": info.get("name"),
                }
            )
        return rows
