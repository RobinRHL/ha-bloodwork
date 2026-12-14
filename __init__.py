"""Blutwerte – Laborwerte in Home Assistant erfassen und im Verlauf anzeigen."""

from __future__ import annotations

import logging
import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DATE,
    ATTR_DRY_RUN,
    ATTR_KIND,
    ATTR_REF_MODE,
    ATTR_REPLACE,
    ATTR_FILENAME,
    ATTR_SKIP_DUPLICATES,
    ATTR_HIGH,
    ATTR_LOW,
    ATTR_MARKER,
    ATTR_MARKER_NAME,
    ATTR_NOTE,
    ATTR_REF_HIGH,
    ATTR_REF_LOW,
    ATTR_SOURCE,
    ATTR_TIME,
    ATTR_UNIT,
    ATTR_VALUE,
    DOMAIN,
    SERVICE_ADD_RESULT,
    SERVICE_DELETE_RESULT,
    SERVICE_EXPORT_FILE,
    SERVICE_IMPORT_FILE,
    SERVICE_LIST_RESULTS,
    SERVICE_REBUILD_STATISTICS,
    SERVICE_SET_REFERENCE_RANGE,
    SOURCE_LAB,
    SOURCES,
    signal_new_series,
    signal_update,
)
from .api import async_setup_api
from .data import BlutwerteData
from .panel import async_register_panel
from .ingest import IngestError, async_add_one, async_apply_import, format_errors
from .importer import (
    IMPORT_DIR,
    RowError,
    ensure_import_dir,
    parse_table,
    read_table,
    resolve_import_path,
    write_export,
)
from .statistics import async_rebuild_all, async_rebuild_series, statistic_id

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type BlutwerteConfigEntry = ConfigEntry[BlutwerteData]

_MARKER_RE = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")


def _marker_key(value) -> str:
    key = cv.string(value).strip().lower()
    if not _MARKER_RE.match(key):
        raise vol.Invalid(
            "Wert-Schlüssel nur aus Kleinbuchstaben, Ziffern und einzelnen _ (z. B. 'omega3_index')"
        )
    return key


_ENTRY = vol.Optional(ATTR_CONFIG_ENTRY_ID)

ADD_SCHEMA = vol.Schema(
    {
        _ENTRY: cv.string,
        vol.Required(ATTR_MARKER): _marker_key,
        vol.Required(ATTR_VALUE): vol.Coerce(float),
        vol.Optional(ATTR_DATE): cv.date,
        vol.Optional(ATTR_TIME): cv.time,
        vol.Optional(ATTR_SOURCE, default=SOURCE_LAB): vol.In(SOURCES),
        vol.Optional(ATTR_REF_LOW): vol.Coerce(float),
        vol.Optional(ATTR_REF_HIGH): vol.Coerce(float),
        vol.Optional(ATTR_NOTE): cv.string,
        vol.Optional(ATTR_MARKER_NAME): cv.string,
        vol.Optional(ATTR_UNIT): cv.string,
    }
)

DELETE_SCHEMA = vol.Schema(
    {
        _ENTRY: cv.string,
        vol.Required(ATTR_MARKER): _marker_key,
        vol.Required(ATTR_DATE): cv.date,
        vol.Optional(ATTR_SOURCE): vol.In(SOURCES),
    }
)

RANGE_SCHEMA = vol.Schema(
    {
        _ENTRY: cv.string,
        vol.Required(ATTR_MARKER): _marker_key,
        vol.Optional(ATTR_KIND, default="normal"): vol.In(["normal", "optimal"]),
        vol.Optional(ATTR_LOW): vol.Coerce(float),
        vol.Optional(ATTR_HIGH): vol.Coerce(float),
    }
)

LIST_SCHEMA = vol.Schema(
    {
        _ENTRY: cv.string,
        vol.Optional(ATTR_MARKER): _marker_key,
        vol.Optional(ATTR_SOURCE): vol.In(SOURCES),
    }
)

ENTRY_ONLY_SCHEMA = vol.Schema({_ENTRY: cv.string})

IMPORT_SCHEMA = vol.Schema(
    {
        _ENTRY: cv.string,
        vol.Required(ATTR_FILENAME): cv.string,
        vol.Optional(ATTR_DRY_RUN, default=False): cv.boolean,
        vol.Optional(ATTR_SKIP_DUPLICATES, default=True): cv.boolean,
        vol.Optional(ATTR_REF_MODE, default="labor"): vol.In(["labor", "optimal"]),
        vol.Optional(ATTR_REPLACE, default=False): cv.boolean,
    }
)

EXPORT_SCHEMA = vol.Schema({_ENTRY: cv.string, vol.Optional(ATTR_FILENAME): cv.string})


def _get_data(hass: HomeAssistant, call: ServiceCall) -> BlutwerteData:
    """Den passenden Eintrag (Person) finden."""
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id:
        for e in entries:
            if e.entry_id == entry_id:
                return e.runtime_data
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_found"
        )
    if len(entries) == 1:
        return entries[0].runtime_data
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_entries"
        )
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="entry_required"
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen einmalig registrieren."""

    async def add_result(call: ServiceCall) -> ServiceResponse:
        data = _get_data(hass, call)
        marker = call.data[ATTR_MARKER]
        source = call.data[ATTR_SOURCE]
        try:
            result = await async_add_one(
                hass,
                data,
                marker=marker,
                value=call.data[ATTR_VALUE],
                day=call.data.get(ATTR_DATE),
                at=call.data.get(ATTR_TIME),
                source=source,
                ref_low=call.data.get(ATTR_REF_LOW),
                ref_high=call.data.get(ATTR_REF_HIGH),
                note=call.data.get(ATTR_NOTE),
                marker_name=call.data.get(ATTR_MARKER_NAME),
                unit=call.data.get(ATTR_UNIT),
            )
        except IngestError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders,
            ) from err
        if call.return_response:
            return {"result": result, "statistic_id": statistic_id(data, marker, source)}
        return None

    async def delete_result(call: ServiceCall) -> ServiceResponse:
        data = _get_data(hass, call)
        marker = call.data[ATTR_MARKER]
        removed = data.delete_results(
            marker, call.data[ATTR_DATE], call.data.get(ATTR_SOURCE)
        )
        if not removed:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="nothing_deleted",
                translation_placeholders={
                    "marker": marker,
                    "date": call.data[ATTR_DATE].isoformat(),
                },
            )
        await data.async_save()
        for source in {r["source"] for r in removed}:
            await async_rebuild_series(hass, data, marker, source)
        async_dispatcher_send(hass, signal_update(data.entry.entry_id))
        if call.return_response:
            return {"deleted": removed}
        return None

    async def set_reference_range(call: ServiceCall) -> None:
        data = _get_data(hass, call)
        marker = call.data[ATTR_MARKER]
        if data.marker_info(marker) is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_marker",
                translation_placeholders={"marker": marker},
            )
        low = call.data.get(ATTR_LOW)
        high = call.data.get(ATTR_HIGH)
        store = data.optimal if call.data[ATTR_KIND] == "optimal" else data.ranges
        if low is None and high is None:
            store.pop(marker, None)  # zurück auf Standard / kein Ziel
        else:
            du = data.display_unit(marker)  # Angaben in der Anzeigeeinheit
            store[marker] = {"low": data.to_base(marker, low, du), "high": data.to_base(marker, high, du)}
        await data.async_save()
        async_dispatcher_send(hass, signal_update(data.entry.entry_id))

    async def list_results(call: ServiceCall) -> ServiceResponse:
        data = _get_data(hass, call)
        marker = call.data.get(ATTR_MARKER)
        source = call.data.get(ATTR_SOURCE)
        items = [
            r
            for r in sorted(data.results, key=data.taken_at)
            if (marker is None or r["marker"] == marker)
            and (source is None or r["source"] == source)
        ]
        out = []
        for r in items:
            info = data.marker_info(r["marker"]) or {}
            out.append(
                {
                    **r,
                    "unit": r.get("unit") or info.get("unit"),
                    "name": info.get("name"),
                    "status": data.result_status(r),
                    "optimal_status": data.optimal_status(r),
                }
            )
        return {"results": out}

    async def import_file(call: ServiceCall) -> ServiceResponse:
        data = _get_data(hass, call)
        filename = call.data[ATTR_FILENAME]
        try:
            path = resolve_import_path(hass.config.config_dir, filename)
            table, comments = await hass.async_add_executor_job(read_table, path)
        except RowError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="import_failed",
                translation_placeholders={"count": "1", "details": str(err)},
            ) from err
        except Exception as err:  # noqa: BLE001 - kaputte Datei o. Ä.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="import_failed",
                translation_placeholders={"count": "1", "details": f"Datei nicht lesbar: {err}"},
            ) from err

        parsed = parse_table(
            table, data.marker_info, data.custom_markers, call.data[ATTR_REF_MODE], comments
        )
        if parsed.errors:
            details = format_errors(parsed.errors)
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="import_failed",
                translation_placeholders={"count": str(len(parsed.errors)), "details": details},
            )

        summary = await async_apply_import(
            hass,
            data,
            parsed,
            skip_duplicates=call.data[ATTR_SKIP_DUPLICATES],
            dry_run=call.data[ATTR_DRY_RUN],
            replace=call.data[ATTR_REPLACE],
        )
        if not call.data[ATTR_DRY_RUN]:
            summary.pop("preview")
        return summary if call.return_response else None

    async def export_file(call: ServiceCall) -> ServiceResponse:
        data = _get_data(hass, call)
        filename = call.data.get(ATTR_FILENAME) or (
            f"export_{data.entry.unique_id}_{dt_util.now().date().isoformat()}.csv"
        )
        try:
            path = resolve_import_path(hass.config.config_dir, filename)
        except RowError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="import_failed",
                translation_placeholders={"count": "1", "details": str(err)},
            ) from err
        rows = data.export_rows()
        await hass.async_add_executor_job(write_export, path, rows)
        result = {"file": f"{IMPORT_DIR}/{path.name}", "rows": len(rows)}
        return result if call.return_response else None

    async def rebuild_statistics(call: ServiceCall) -> None:
        await async_rebuild_all(hass, _get_data(hass, call))

    async_setup_api(hass)
    await async_register_panel(hass)

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_RESULT,
        add_result,
        schema=ADD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_RESULT,
        delete_result,
        schema=DELETE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_REFERENCE_RANGE, set_reference_range, schema=RANGE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_RESULTS,
        list_results,
        schema=LIST_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_FILE,
        import_file,
        schema=IMPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_FILE,
        export_file,
        schema=EXPORT_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_REBUILD_STATISTICS, rebuild_statistics, schema=ENTRY_ONLY_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BlutwerteConfigEntry) -> bool:
    data = BlutwerteData(hass, entry)
    await data.async_load()
    entry.runtime_data = data
    await hass.async_add_executor_job(ensure_import_dir, hass.config.config_dir)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlutwerteConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: BlutwerteConfigEntry) -> None:
    """Beim Löschen der Person auch die gespeicherten Befunde löschen.

    Die Langzeitstatistik bleibt erhalten und kann unter
    Entwicklerwerkzeuge → Statistik entfernt werden.
    """
    data = BlutwerteData(hass, entry)
    await data.async_remove_store()
