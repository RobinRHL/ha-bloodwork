"""Gemeinsame Import-/Eingabe-Logik für Aktionen, Upload-Dialog und Panel."""

from __future__ import annotations

from datetime import date, datetime, time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from . import units
from .const import DEFAULT_TIME, signal_new_series, signal_update
from .data import BlutwerteData
from .importer import ParseResult
from .statistics import async_rebuild_series


def taken_at(day: date | None, at: time | None) -> datetime:
    day = day or dt_util.now().date()
    at = at or time.fromisoformat(DEFAULT_TIME)
    return datetime.combine(day, at, tzinfo=dt_util.get_default_time_zone())


def format_errors(errors: list[str], limit: int = 8, sep: str = " | ") -> str:
    shown = errors[:limit]
    more = len(errors) - len(shown)
    return sep.join(shown) + (f"{sep}… und {more} weitere" if more > 0 else "")


class IngestError(Exception):
    """Fehler mit Übersetzungsschlüssel (für Aktionen und das Panel)."""

    MESSAGES = {
        "unknown_marker": "Unbekannter Wert '{marker}'. Für eigene Werte bitte Name und Einheit angeben.",
        "unit_mismatch": "Einheit '{unit}' passt nicht zu '{marker}' (möglich: {expected}).",
    }

    def __init__(self, key: str, **placeholders: str) -> None:
        self.key = key
        self.placeholders = placeholders
        super().__init__(self.MESSAGES.get(key, key).format(**placeholders))


def check_unit(data: BlutwerteData, marker: str, unit: str | None) -> None:
    info = data.marker_info(marker)
    if info is not None and unit and units.factor(info, unit) is None:
        raise IngestError(
            "unit_mismatch", marker=info["name"], unit=unit, expected=", ".join(units.options(info))
        )


async def async_apply_import(
    hass: HomeAssistant,
    data: BlutwerteData,
    parsed: ParseResult,
    skip_duplicates: bool,
    dry_run: bool,
    replace: bool = False,
) -> dict:
    """Doppelte aussortieren und (wenn nicht dry_run) speichern.

    replace=True: vorhandene Einträge der Person werden vorher gelöscht.
    """
    existing = set() if replace else {
        data.signature(r["marker"], r["source"], data.taken_at(r).date(), r["value"], r.get("unit"))
        for r in data.results
    }
    to_add, duplicates = [], 0
    for row in parsed.rows:
        sig = data.signature(row.marker, row.source, row.day, row.value, row.unit)
        if skip_duplicates and sig in existing:
            duplicates += 1
            continue
        existing.add(sig)
        to_add.append(row)

    def _name(k):
        return (data.marker_info(k) or parsed.new_markers.get(k) or {}).get("name", k)

    summary: dict = {
        "layout": parsed.layout,
        "rows_in_file": len(parsed.rows),
        "imported": 0 if dry_run else len(to_add),
        "would_import": len(to_add),
        "skipped_duplicates": duplicates,
        "new_markers": parsed.new_markers,
        "replace": replace,
        "existing": len(data.results),
        "skipped_without_values": parsed.skipped_without_values,
        "optimal": {
            k: {"name": _name(k), "low": lo, "high": hi, "unit": u or (data.marker_info(k) or parsed.new_markers.get(k) or {}).get("unit")}
            for k, (lo, hi, u) in parsed.optimal.items()
        },
        "preview": [
            {
                "zeile": r.line,
                "marker": r.marker,
                "value": r.value,
                "unit": r.unit,
                "date": r.day.isoformat(),
                "source": r.source,
                "ref_low": r.ref_low,
                "ref_high": r.ref_high,
                "note": r.note,
            }
            for r in to_add
        ],
    }
    if dry_run or (not to_add and not replace and not parsed.optimal):
        return summary

    old_series = data.series() if replace else set()
    if replace:
        data.results = []
        used = {r.marker for r in parsed.rows}
        data.custom_markers = {k: v for k, v in data.custom_markers.items() if k in used}
    data.custom_markers.update(parsed.new_markers)
    for k, (lo, hi, u) in parsed.optimal.items():
        data.optimal[k] = {"low": data.to_base(k, lo, u), "high": data.to_base(k, hi, u)}

    before = data.series()
    for r in to_add:
        data.add_result(
            marker=r.marker,
            value=r.value,
            taken_at=taken_at(r.day, r.at),
            source=r.source,
            ref_low=r.ref_low,
            ref_high=r.ref_high,
            note=r.note,
            unit=r.unit,
        )
    touched = {(r.marker, r.source) for r in to_add}
    await async_commit(hass, data, touched | old_series, touched - before)
    return summary


async def async_add_one(
    hass: HomeAssistant,
    data: BlutwerteData,
    *,
    marker: str,
    value: float,
    day: date | None = None,
    at: time | None = None,
    source: str,
    ref_low: float | None = None,
    ref_high: float | None = None,
    note: str | None = None,
    marker_name: str | None = None,
    unit: str | None = None,
    save: bool = True,
) -> dict:
    """Einen Befund prüfen und speichern, Statistik und Sensoren aktualisieren."""
    info = data.marker_info(marker)
    if info is None:
        if not marker_name or not unit:
            raise IngestError("unknown_marker", marker=marker)
        data.custom_markers[marker] = {"name": marker_name.strip(), "unit": unit.strip()}
    else:
        check_unit(data, marker, unit)

    is_new = (marker, source) not in data.series()
    result = data.add_result(
        marker=marker,
        value=value,
        taken_at=taken_at(day, at),
        source=source,
        ref_low=ref_low,
        ref_high=ref_high,
        note=note or None,
        unit=unit,
    )
    if save:
        await async_commit(hass, data, {(marker, source)}, {(marker, source)} if is_new else set())
    return result


async def async_commit(
    hass: HomeAssistant,
    data: BlutwerteData,
    touched: set[tuple[str, str]],
    new_series: set[tuple[str, str]],
) -> None:
    await data.async_save()
    for marker, source in touched:
        await async_rebuild_series(hass, data, marker, source)
    entry_id = data.entry.entry_id
    for marker, source in new_series:
        async_dispatcher_send(hass, signal_new_series(entry_id), marker, source)
    async_dispatcher_send(hass, signal_update(entry_id))


