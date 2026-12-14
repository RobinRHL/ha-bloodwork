"""Einrichtung über die Oberfläche: eine Person pro Eintrag."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    FileSelector,
    FileSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.util import slugify

from .const import CONF_NAME, CONF_SEX, CONF_USERS, DOMAIN, SEX_NONE, SEXES
from .importer import ParseResult, parse_table, read_table
from .ingest import async_apply_import, format_errors


async def _user_options(hass) -> list[SelectOptionDict]:
    users = await hass.auth.async_get_users()
    return [
        SelectOptionDict(value=u.id, label=u.name or u.id)
        for u in sorted(users, key=lambda u: (u.name or "").lower())
        if u.is_active and not u.system_generated
    ]


def _sex_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=SEXES, translation_key="sex", mode=SelectSelectorMode.DROPDOWN
        )
    )


def _users_selector(options: list[SelectOptionDict]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN
        )
    )


class BlutwerteConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BlutwerteOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            uid = slugify(name)
            if not uid:
                errors["base"] = "invalid_name"
            else:
                await self.async_set_unique_id(uid)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_NAME: name,
                        CONF_SEX: user_input[CONF_SEX],
                        CONF_USERS: user_input.get(CONF_USERS, []),
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_SEX, default=SEX_NONE): _sex_selector(),
                vol.Optional(CONF_USERS, default=[]): _users_selector(
                    await _user_options(self.hass)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Geschlecht und Benutzer ändern (Name bleibt, da er in den Statistik-IDs steckt)."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(
                entry,
                data_updates={
                    CONF_SEX: user_input[CONF_SEX],
                    CONF_USERS: user_input.get(CONF_USERS, []),
                },
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_SEX, default=entry.data.get(CONF_SEX, SEX_NONE)): _sex_selector(),
                vol.Optional(CONF_USERS, default=entry.data.get(CONF_USERS, [])): _users_selector(
                    await _user_options(self.hass)
                ),
            }
        )
        return self.async_show_form(step_id="reconfigure", data_schema=schema)


# ----------------------------------------------------------------- Import-Dialog
# Erreichbar über Einstellungen → Geräte & Dienste → Blutwerte → Konfigurieren.
# Das Dateifeld (FileSelector) bringt Drag & Drop von Home Assistant selbst mit.

ACCEPT = ".csv,.txt,.xlsx,.xlsm"
_MARKER_NAMES_DE = {"labor": "Labor", "geraet": "Messgerät"}


def _upload_schema(skip_duplicates: bool = True) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("file"): FileSelector(FileSelectorConfig(accept=ACCEPT)),
            vol.Required("skip_duplicates", default=skip_duplicates): BooleanSelector(),
        }
    )


def _fmt(v: float | None) -> str:
    return "" if v is None else f"{v:g}".replace(".", ",")


def _preview_markdown(data, summary: dict, limit: int = 15) -> str:
    lines = [
        f"**{summary['would_import']}** neue Einträge"
        f" ({'Langformat' if summary['layout'] == 'lang' else 'Breitformat'},"
        f" {summary['rows_in_file']} Werte in der Datei,"
        f" {summary['skipped_duplicates']} schon vorhanden)."
    ]
    if summary["new_markers"]:
        names = ", ".join(f"{m['name']} ({m['unit']})" for m in summary["new_markers"].values())
        lines.append(f"\nNeue eigene Werte: {names}")
    rows = summary["preview"]
    if rows:
        lines += ["", "| Datum | Wert | Messwert | Quelle |", "|---|---|---|---|"]
        for r in rows[:limit]:
            info = data.marker_info(r["marker"]) or summary["new_markers"].get(r["marker"], {})
            d = r["date"]
            lines.append(
                f"| {d[8:10]}.{d[5:7]}.{d[0:4]} | {info.get('name', r['marker'])} "
                f"| {_fmt(r['value'])} {info.get('unit', '')} | {_MARKER_NAMES_DE.get(r['source'], r['source'])} |"
            )
        if len(rows) > limit:
            lines.append(f"\n… und {len(rows) - limit} weitere")
    return "\n".join(lines)


class BlutwerteOptionsFlow(OptionsFlow):
    """Datei per Drag & Drop hochladen, Vorschau ansehen, importieren."""

    def __init__(self) -> None:
        self._parsed: ParseResult | None = None
        self._skip_duplicates = True

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        details = ""
        if user_input is not None:
            self._skip_duplicates = user_input["skip_duplicates"]
            data = self.config_entry.runtime_data
            try:
                table = await self.hass.async_add_executor_job(
                    _read_upload, self.hass, user_input["file"]
                )
            except Exception as err:  # noqa: BLE001
                errors["base"] = "import_failed"
                details = f"Datei nicht lesbar: {err}"
            else:
                table, comments = table
                parsed = parse_table(table, data.marker_info, data.custom_markers, comments=comments)
                if parsed.errors:
                    errors["base"] = "import_failed"
                    details = format_errors(parsed.errors, limit=10, sep="\n- ")
                    details = "- " + details
                else:
                    self._parsed = parsed
                    return await self.async_step_confirm()
        return self.async_show_form(
            step_id="init",
            data_schema=_upload_schema(self._skip_duplicates),
            errors=errors,
            description_placeholders={"details": details},
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        data = self.config_entry.runtime_data
        assert self._parsed is not None
        if user_input is not None:
            summary = await async_apply_import(
                self.hass, data, self._parsed, self._skip_duplicates, dry_run=False
            )
            return self.async_abort(
                reason="imported",
                description_placeholders={"count": str(summary["imported"])},
            )
        summary = await async_apply_import(
            self.hass, data, self._parsed, self._skip_duplicates, dry_run=True
        )
        if summary["would_import"] == 0:
            return self.async_abort(
                reason="nothing_new",
                description_placeholders={"duplicates": str(summary["skipped_duplicates"])},
            )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"preview": _preview_markdown(data, summary)},
        )


def _read_upload(hass, file_id: str):
    """Im Executor: hochgeladene Datei lesen; HA löscht sie danach selbst."""
    with process_uploaded_file(hass, file_id) as path:
        return read_table(path)
