"""Rückdatierte Langzeitstatistik für die Verlaufsdiagramme."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import logging

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util, slugify

from .const import DOMAIN, SOURCE_DEVICE
from .data import BlutwerteData

_LOGGER = logging.getLogger(__name__)

try:  # ab HA 2025.4
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - ältere Versionen
    StatisticMeanType = None  # type: ignore[assignment,misc]

_META_KEYS = set(getattr(StatisticMetaData, "__annotations__", {}))


def statistic_id(data: BlutwerteData, marker: str, source: str) -> str:
    """z. B. blutwerte:robin_haematokrit_labor"""
    person = data.entry.unique_id or data.entry.entry_id
    return f"{DOMAIN}:{slugify(f'{person}_{marker}_{source}')}"


def _metadata(data: BlutwerteData, marker: str, source: str) -> StatisticMetaData:
    info = data.marker_info(marker) or {"name": marker, "unit": None}
    name = f"{data.entry.title} {info['name']}"
    unit = data.display_unit(marker) if data.marker_info(marker) else info.get("unit")
    if source == SOURCE_DEVICE:
        name += " (Messgerät)"
    meta: dict = {
        "has_sum": False,
        "name": name,
        "source": DOMAIN,
        "statistic_id": statistic_id(data, marker, source),
        "unit_of_measurement": unit,
    }
    # Die Felder von StatisticMetaData haben sich über die HA-Versionen
    # geändert – nur setzen, was die laufende Version kennt.
    if "mean_type" in _META_KEYS and StatisticMeanType is not None:
        meta["mean_type"] = StatisticMeanType.ARITHMETIC
    else:
        meta["has_mean"] = True
    if "unit_class" in _META_KEYS:
        meta["unit_class"] = None
    return meta  # type: ignore[return-value]


def _hour(ts: datetime) -> datetime:
    return dt_util.as_utc(ts).replace(minute=0, second=0, microsecond=0)


async def async_rebuild_series(
    hass: HomeAssistant, data: BlutwerteData, marker: str, source: str
) -> None:
    """Statistik einer Reihe löschen und aus den gespeicherten Befunden neu aufbauen."""
    stat_id = statistic_id(data, marker, source)
    recorder = get_instance(hass)
    recorder.async_clear_statistics([stat_id])

    results = data.results_for(marker, source)
    if not results:
        return

    buckets: dict[datetime, list[float]] = defaultdict(list)
    for r in results:
        buckets[_hour(data.taken_at(r))].append(float(data.value_disp(r)))

    stats = [
        StatisticData(start=start, mean=sum(v) / len(v), min=min(v), max=max(v))
        for start, v in sorted(buckets.items())
    ]
    async_add_external_statistics(hass, _metadata(data, marker, source), stats)
    _LOGGER.debug("Statistik %s mit %d Punkten geschrieben", stat_id, len(stats))


async def async_rebuild_all(hass: HomeAssistant, data: BlutwerteData) -> None:
    for marker, source in data.series():
        await async_rebuild_series(hass, data, marker, source)
