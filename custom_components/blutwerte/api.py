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
from . import units
from .importer import REF_LAB, REF_OPTIMAL, build_export_csv, parse_table, read_table
from .ingest import IngestError, async_add_one, async_apply_import, async_commit, check_unit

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
        ws_set_display_unit,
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
    low, high = data.range_disp(key)
    olo, ohi = data.range_disp(key, "optimal")
    dlo, dhi = data.default_range(key)
    return {
        "key": key,
        "name": info["name"],
        "unit": data.display_unit(key),
        "base_unit": info.get("unit") or "",
        "units": units.options(info) if info.get("unit") else [],
        "group": MARKER_GROUP.get(key, GROUP_CUSTOM),
        "ref_low": low,
        "ref_high": high,
        "custom_range": key in data.ranges,
        "default_low": data.to_display(key, dlo),
        "default_high": data.to_display(key, dhi),
        "opt_low": olo,
        "opt_high": ohi,
        "custom": key not in MARKERS,
    }


def _result_payload(data: BlutwerteData, r: dict) -> dict:
    local = dt_util.as_local(data.taken_at(r))
    low, high = data.result_range_disp(r)
    return {
        "id": r["id"],
        "marker": r["marker"],
        "value": data.value_disp(r),
        "raw_value": r["value"],
        "raw_unit": r.get("unit"),
        "date": local.date().isoformat(),
        "time": local.strftime("%H:%M"),
        "source": r["source"],
        "ref_low": low,
        "ref_high": high,
        "own_range": r.get("ref_low") is not None or r.get("ref_high") is not None,
        "note": r.get("note"),
        "status": data.result_status(r),
        "optimal_status": data.optimal_status(r),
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
                {"key": k, "name": v["name"], "unit": v["unit"], "units": units.options(v), "group": MARKER_GROUP[k]}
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
        try:
            if data.marker_info(item["marker"]) is None:
                if not (item.get("marker_name") and item.get("unit")):
                    raise IngestError("unknown_marker", marker=item["marker"])
            else:
                check_unit(data, item["marker"], item.get("unit"))
        except IngestError as err:
            connection.send_error(msg["id"], "invalid", str(err))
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
        vol.Optional("kind", default="normal"): vol.In(["normal", "optimal"]),
        vol.Optional("low"): _opt_float,
        vol.Optional("high"): _opt_float,
    }
)
@websocket_api.async_response
async def ws_set_range(hass: HomeAssistant, connection, msg) -> None:
    """Norm- oder Zielbereich setzen; Werte in der Anzeigeeinheit. Beide leer = zurücksetzen."""
    if (data := _get(hass, connection, msg)) is None:
        return
    key = msg["marker"]
    if data.marker_info(key) is None:
        connection.send_error(msg["id"], "not_found", "Unbekannter Wert")
        return
    store = data.optimal if msg["kind"] == "optimal" else data.ranges
    low, high = msg.get("low"), msg.get("high")
    if low is None and high is None:
        store.pop(key, None)
    else:
        du = data.display_unit(key)
        store[key] = {"low": data.to_base(key, low, du), "high": data.to_base(key, high, du)}
    await async_commit(hass, data, set(), set())
    connection.send_result(msg["id"], _marker_payload(data, key))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/set_display_unit",
        vol.Required("entry_id"): str,
        vol.Required("marker"): _marker,
        vol.Required("unit"): str,
    }
)
@websocket_api.async_response
async def ws_set_display_unit(hass: HomeAssistant, connection, msg) -> None:
    if (data := _get(hass, connection, msg)) is None:
        return
    key = msg["marker"]
    info = data.marker_info(key)
    if info is None or units.factor(info, msg["unit"]) is None:
        connection.send_error(msg["id"], "invalid", "Einheit für diesen Wert nicht möglich")
        return
    data.display_units[key] = units.label(info, msg["unit"])
    touched = {(m, s) for m, s in data.series() if m == key}
    await async_commit(hass, data, touched, set())
    connection.send_result(msg["id"], _marker_payload(data, key))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "blutwerte/import",
        vol.Required("entry_id"): str,
        vol.Required("file_id"): str,
        vol.Optional("skip_duplicates", default=True): bool,
        vol.Optional("ref_mode", default=REF_LAB): vol.In([REF_LAB, REF_OPTIMAL]),
        vol.Optional("replace", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_import(hass: HomeAssistant, connection, msg) -> None:
    """Hochgeladene Datei prüfen und Vorschau liefern (speichert noch nichts)."""
    if (data := _get(hass, connection, msg)) is None:
        return

    def _read():
        with process_uploaded_file(hass, msg["file_id"]) as path:
            return read_table(path)

    try:
        table, comments = await hass.async_add_executor_job(_read)
    except Exception as err:  # noqa: BLE001
        connection.send_result(msg["id"], {"errors": [f"Datei nicht lesbar: {err}"]})
        return
    parsed = parse_table(table, data.marker_info, data.custom_markers, msg["ref_mode"], comments)
    if parsed.errors:
        connection.send_result(msg["id"], {"errors": parsed.errors})
        return
    summary = await async_apply_import(
        hass, data, parsed, msg["skip_duplicates"], dry_run=True, replace=msg["replace"]
    )
    token = uuid.uuid4().hex
    hass.data.setdefault(_PENDING, {})[token] = (
        data.entry.entry_id,
        connection.user.id if connection.user else None,
        parsed,
        msg["skip_duplicates"],
        msg["replace"],
    )
    names = {k: (data.marker_info(k) or parsed.new_markers.get(k) or {}) for k in {p["marker"] for p in summary["preview"]}}
    for p in summary["preview"]:
        p["name"] = names[p["marker"]].get("name", p["marker"])
        p["unit"] = p.get("unit") or names[p["marker"]].get("unit", "")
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
    _, _, parsed, skip, replace = pending
    summary = await async_apply_import(hass, data, parsed, skip, dry_run=False, replace=replace)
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
