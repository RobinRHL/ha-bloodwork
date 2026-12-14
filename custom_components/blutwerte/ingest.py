"""Gemeinsame Import-Logik für Aktion und Upload-Dialog."""

from __future__ import annotations

from datetime import date, datetime, time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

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


async def async_apply_import(
    hass: HomeAssistant,
    data: BlutwerteData,
    parsed: ParseResult,
    skip_duplicates: bool,
    dry_run: bool,
) -> dict:
    """Doppelte aussortieren und (wenn nicht dry_run) speichern."""
    existing = {
        (r["marker"], r["source"], data.taken_at(r).date(), float(r["value"]))
        for r in data.results
    }
    to_add, duplicates = [], 0
    for row in parsed.rows:
        sig = (row.marker, row.source, row.day, row.value)
        if skip_duplicates and sig in existing:
            duplicates += 1
            continue
        existing.add(sig)
        to_add.append(row)

    summary: dict = {
        "layout": parsed.layout,
        "rows_in_file": len(parsed.rows),
        "imported": 0 if dry_run else len(to_add),
        "would_import": len(to_add),
        "skipped_duplicates": duplicates,
        "new_markers": parsed.new_markers,
        "preview": [
            {
                "zeile": r.line,
                "marker": r.marker,
                "value": r.value,
                "date": r.day.isoformat(),
                "source": r.source,
                "ref_low": r.ref_low,
                "ref_high": r.ref_high,
                "note": r.note,
            }
            for r in to_add
        ],
    }
    if dry_run or not to_add:
        return summary

    data.custom_markers.update(parsed.new_markers)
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
        )
    touched = {(r.marker, r.source) for r in to_add}
    await async_commit(hass, data, touched, touched - before)
    return summary


class IngestError(Exception):
    """Fehler mit Übersetzungsschlüssel (für Aktionen und das Panel)."""

    MESSAGES = {
        "unknown_marker": "Unbekannter Wert '{marker}'. Für eigene Werte bitte Name und Einheit angeben.",
        "unit_mismatch": "Einheit '{unit}' passt nicht zu '{marker}' (erwartet: {expected}). Bitte den Wert umrechnen.",
    }

    def __init__(self, key: str, **placeholders: str) -> None:
        self.key = key
        self.placeholders = placeholders
        super().__init__(self.MESSAGES.get(key, key).format(**placeholders))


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
    elif unit and unit.strip() != info["unit"]:
        raise IngestError("unit_mismatch", marker=marker, unit=unit, expected=info["unit"])

    is_new = (marker, source) not in data.series()
    result = data.add_result(
        marker=marker,
        value=value,
        taken_at=taken_at(day, at),
        source=source,
        ref_low=ref_low,
        ref_high=ref_high,
        note=note or None,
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
