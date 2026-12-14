"""Einheiten erkennen und umrechnen.

Gespeichert wird immer der Wert in der Einheit, in der er eingegeben wurde
(so bleibt der Laborwert exakt). Umgerechnet wird nur für Anzeige,
Statusbewertung und Diagramme.
"""

from __future__ import annotations

import re

# gleichwertige Schreibweisen (Faktor 1), nach Normalisierung
_ALIASES = {
    "ug/l": "ng/ml",
    "ng/l": "pg/ml",
    "uiu/ml": "mu/l",
    "miu/l": "mu/l",
    "uu/ml": "mu/l",
    "iu/l": "u/l",
    "miu/ml": "u/l",
    "mu/ml": "u/l",
    "meq/l": "mmol/l",
    "/nl": "tsd/ul",
    "10^9/l": "tsd/ul",
    "10e9/l": "tsd/ul",
    "tsd/mm3": "tsd/ul",
    "/pl": "mio/ul",
    "t/l": "mio/ul",
    "10^12/l": "mio/ul",
    "10e12/l": "mio/ul",
    "mio/mm3": "mio/ul",
    "ml/min/1.73qm": "ml/min/1.73m2",
    "ml/min/1.73m^2": "ml/min/1.73m2",
    "ml/min": "ml/min/1.73m2",
}


def unit_key(unit: str | None) -> str:
    if unit is None:
        return ""
    s = str(unit).strip().lower().replace("µ", "u").replace("μ", "u")
    s = s.replace("²", "2").replace(",", ".").replace(" ", "")
    s = re.sub(r"\.$", "", s)
    return _ALIASES.get(s, s)


def same_unit(a: str | None, b: str | None) -> bool:
    return unit_key(a) == unit_key(b)


def factor(info: dict, unit: str | None) -> float | None:
    """Faktor von `unit` in die Grundeinheit des Werts; None = nicht umrechenbar."""
    if not unit or same_unit(unit, info["unit"]):
        return 1.0
    for alt, f in (info.get("alt") or {}).items():
        if same_unit(alt, unit):
            return f
    return None


def label(info: dict, unit: str | None) -> str:
    """Schöne Schreibweise aus dem Katalog für eine erkannte Einheit."""
    if not unit or same_unit(unit, info["unit"]):
        return info["unit"]
    for alt in info.get("alt") or {}:
        if same_unit(alt, unit):
            return alt
    return str(unit).strip()


def options(info: dict) -> list[str]:
    return [info["unit"], *(info.get("alt") or {})]


def convert(info: dict, value: float | None, from_unit: str | None, to_unit: str | None) -> float | None:
    if value is None:
        return None
    f_from = factor(info, from_unit)
    f_to = factor(info, to_unit)
    if f_from is None or f_to is None:
        raise ValueError(f"Einheit nicht umrechenbar: {from_unit} -> {to_unit}")
    if f_from == f_to:
        return value
    return round(value * f_from / f_to, 6)
