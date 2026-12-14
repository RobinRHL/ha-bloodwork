"""Websocket-API für das Seitenleisten-Panel."""

from __future__ import annotations

import re
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    CONF_SEX,
    DOMAIN,
    GROUP_CUSTOM,
    GROUPS,
    MARKER_GROUP,
    MARKERS,
    SOURCES,
    SOURCE_LAB,
)
from .data import BlutwerteData
from .importer import build_export_csv, parse_table, read_table
from .ingest import IngestError, async_add_one, async_apply_import, async_commit

_MARKER_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
_PENDING = f"{DOMAIN}_pending_imports"


def _marker(value: Any) -> str:
    key = cv.string(value).strip().lower()
    if not _MARKER_RE.match(key):
        raise vol.Invalid("ungültiger Wert-Schlüssel")
    return key


def _opt_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


@callback
def async_setup_api(hass: HomeAssistant) -> None:
    for cmd in (
        ws_people,
        ws_data,
        ws_add,
        ws_delete,
        ws_set_range,
        ws_import,
        ws_import_confirm,
        ws_export,
    ):
        websocket_api.async_register_command(hass, cmd)


def _accessible(hass: HomeAssistant, user) -> list[BlutwerteData]:
    out = []
    for e in hass.config_entries.async_entries(DOMAIN):
        if e.state is ConfigEntryState.LOADED and e.runtime_data.can_access(user):
            out.append(e.runtime_data)
    return sorted(out, key=lambda d: d.entry.title.lower())


def _get(hass: HomeAssistant, connection, msg) -> BlutwerteData | None:
    for d in _accessible(hass, connection.user):
        if d.entry.entry_id == msg["entry_id"]:
            return d
    connection.send_error(msg["id"], "not_found", "Person nicht gefunden oder kein Zugriff")
    return None


def _marker_payload(data: BlutwerteData, key: str) -> dict:
    info = data.marker_info(key) or {"name": key, "unit": ""}
    low, high = data.reference_range(key)
    default_low, default_high = data.default_range(key)
    return {
        "key": key,
        "name": info["name"],
        "unit": info.get("unit") or "",
        "group": MARKER_GROUP.get(key, GROUP_CUSTOM),
        "ref_low": low,
        "ref_high": high,
        "custom_range": key in data.ranges,
        "default_low": default_low,
        "default_high": default_high,
        "custom": key not in MARKERS,
    }


def _result_payload(data: BlutwerteData, r: dict) -> dict:
    local = dt_util.as_local(data.taken_at(r))
    low, high = data.range_for_result(r)
    return {
        "id": r["id"],
        "marker": r["marker"],
        "value": r["value"],
        "date": local.date().isoformat(),
        "time": local.strftime("%H:%M"),
        "source": r["source"],
        "ref_low": low,
        "ref_high": high,
        "own_range": r.get("ref_low") is not None or r.get("ref_high") is not None,
        "note": r.get("note"),
        "status": data.status(r["value"], low, high),
    }


@websocket_api.websocket_command({vol.Required("type"): "blutwerte/people"})
@callback
def ws_people(hass: HomeAssistant, connection, msg) -> None:
    people = [
        {"entry_id": d.entry.entry_id, "name": d.entry.title, "sex": d.entry.data.get(CONF_SEX)}
        for d in _accessible(hass, connection.user)
    ]
    connection.send_result(
        msg["id"],
        {
            "people": people,
            "groups": [g for g, _ in GROUPS] + [GROUP_CUSTOM],
            "catalog": [
                {"key": k, "name": v["name"], "unit": v["unit"], "group": MARKER_GROUP[k]}
                for k, v in MARKERS.items()
            ],
            "sources": SOURCES,
            "is_admin": bool(connection.user and connection.user.is_admin),
        },
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "blutwerte/data", vol.Required("entry_id"): str}
)
@callback
def ws_data(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    keys = list(MARKERS) + list(data.custom_markers)
    connection.send_result(
        msg["id"],
        {
            "markers": {k: _marker_payload(data, k) for k in keys},
            "results": [
                _result_payload(data, r) for r in sorted(data.results, key=data.taken_at)
            ],
        },
    )


_ITEM = vol.Schema(
    {
        vol.Required("marker"): _marker,
        vol.Required("value"): vol.Coerce(float),
        vol.Optional("ref_low"): _opt_float,
        vol.Optional("ref_high"): _opt_float,
        vol.Optional("marker_name"): vol.Any(None, str),
        vol.Optional("unit"): vol.Any(None, str),
        vol.Optional("note"): vol.Any(None, str),
    }
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/add",
        vol.Required("entry_id"): str,
        vol.Required("date"): cv.date,
        vol.Optional("time"): vol.Any(None, "", cv.time),
        vol.Optional("source", default=SOURCE_LAB): vol.In(SOURCES),
        vol.Optional("note"): vol.Any(None, str),
        vol.Required("items"): vol.All([_ITEM], vol.Length(min=1)),
    }
)
@websocket_api.async_response
async def ws_add(hass: HomeAssistant, connection, msg) -> None:
    """Einen ganzen Befund (mehrere Werte, gleiches Datum) eintragen."""
    if (data := _get(hass, connection, msg)) is None:
        return
    # erst alles prüfen, dann speichern – alles oder nichts
    for item in msg["items"]:
        info = data.marker_info(item["marker"])
        if info is None and not (item.get("marker_name") and item.get("unit")):
            connection.send_error(
                msg["id"], "invalid", str(IngestError("unknown_marker", marker=item["marker"]))
            )
            return
        if info is not None and item.get("unit") and item["unit"].strip() != info["unit"]:
            connection.send_error(
                msg["id"],
                "invalid",
                str(IngestError("unit_mismatch", marker=info["name"], unit=item["unit"], expected=info["unit"])),
            )
            return
    before = data.series()
    added = []
    for item in msg["items"]:
        added.append(
            await async_add_one(
                hass,
                data,
                marker=item["marker"],
                value=item["value"],
                day=msg["date"],
                at=msg.get("time") or None,
                source=msg["source"],
                ref_low=item.get("ref_low"),
                ref_high=item.get("ref_high"),
                note=item.get("note") or msg.get("note"),
                marker_name=item.get("marker_name"),
                unit=item.get("unit"),
                save=False,
            )
        )
    touched = {(r["marker"], r["source"]) for r in added}
    await async_commit(hass, data, touched, touched - before)
    connection.send_result(msg["id"], {"added": len(added)})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/delete",
        vol.Required("entry_id"): str,
        vol.Required("result_id"): str,
    }
)
@websocket_api.async_response
async def ws_delete(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    removed = data.delete_by_id(msg["result_id"])
    if removed is None:
        connection.send_error(msg["id"], "not_found", "Eintrag nicht gefunden")
        return
    key = (removed["marker"], removed["source"])
    await async_commit(hass, data, {key}, set())
    connection.send_result(msg["id"], {"deleted": removed["id"]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/set_range",
        vol.Required("entry_id"): str,
        vol.Required("marker"): _marker,
        vol.Optional("low"): _opt_float,
        vol.Optional("high"): _opt_float,
    }
)
@websocket_api.async_response
async def ws_set_range(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    if data.marker_info(msg["marker"]) is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Wert")
        return
    low, high = msg.get("low"), msg.get("high")
    if low is None and high is None:
        data.ranges.pop(msg["marker"], None)
    else:
        data.ranges[msg["marker"]] = {"low": low, "high": high}
    await async_commit(hass, data, set(), set())
    connection.send_result(msg["id"], _marker_payload(data, msg["marker"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/import",
        vol.Required("entry_id"): str,
        vol.Required("file_id"): str,
        vol.Optional("skip_duplicates", default=True): bool,
    }
)
@websocket_api.async_response
async def ws_import(hass: HomeAssistant, connection, msg) -> None:
    """Hochgeladene Datei prüfen und Vorschau liefern (speichert noch nichts)."""
    if (data := _get(hass, connection, msg)) is None:
        return

    def _read() -> list[list]:
        with process_uploaded_file(hass, msg["file_id"]) as path:
            return read_table(path)

    try:
        table = await hass.async_add_executor_job(_read)
    except Exception as err:  # noqa: BLE001
        connection.send_result(msg["id"], {"errors": [f"Datei nicht lesbar: {err}"]})
        return
    parsed = parse_table(table, data.marker_info, data.custom_markers)
    if parsed.errors:
        connection.send_result(msg["id"], {"errors": parsed.errors})
        return
    summary = await async_apply_import(
        hass, data, parsed, msg["skip_duplicates"], dry_run=True
    )
    token = uuid.uuid4().hex
    hass.data.setdefault(_PENDING, {})[token] = (
        data.entry.entry_id,
        connection.user.id if connection.user else None,
        parsed,
        msg["skip_duplicates"],
    )
    names = {k: (data.marker_info(k) or parsed.new_markers.get(k) or {}) for k in {p["marker"] for p in summary["preview"]}}
    for p in summary["preview"]:
        p["name"] = names[p["marker"]].get("name", p["marker"])
        p["unit"] = names[p["marker"]].get("unit", "")
    connection.send_result(msg["id"], {"errors": [], "token": token, **summary})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/import_confirm",
        vol.Required("entry_id"): str,
        vol.Required("token"): str,
    }
)
@websocket_api.async_response
async def ws_import_confirm(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    pending = hass.data.get(_PENDING, {}).pop(msg["token"], None)
    user_id = connection.user.id if connection.user else None
    if pending is None or pending[0] != data.entry.entry_id or pending[1] != user_id:
        connection.send_error(msg["id"], "not_found", "Vorschau abgelaufen – bitte Datei erneut hochladen")
        return
    _, _, parsed, skip = pending
    summary = await async_apply_import(hass, data, parsed, skip, dry_run=False)
    connection.send_result(
        msg["id"], {"imported": summary["imported"], "skipped_duplicates": summary["skipped_duplicates"]}
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "blutwerte/export", vol.Required("entry_id"): str}
)
@callback
def ws_export(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    slug = data.entry.unique_id or "export"
    connection.send_result(
        msg["id"],
        {
            "filename": f"blutwerte_{slug}_{dt_util.now().date().isoformat()}.csv",
            "csv": build_export_csv(data.export_rows()),
        },
    )
