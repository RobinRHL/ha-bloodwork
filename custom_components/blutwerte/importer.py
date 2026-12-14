"""Import und Export von Befunden als CSV- oder Excel-Datei.

Zwei Tabellenformate werden erkannt:

Lang (eine Zeile pro Messwert):
    Datum;Parameter;Messwert;Einheit;Quelle;Referenz;Notiz
    02.12.2026;Ferritin;112;ng/mL;Labor;30 - 400;nüchtern

Breit (eine Zeile pro Befund, eine Spalte pro Wert):
    Datum;Hb;Hkt;Ferritin [ng/mL];Quelle
    02.12.2026;15,1;44,5;112;Labor
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time
import io
from pathlib import Path
import re

from .const import MARKERS, SOURCE_DEVICE, SOURCE_LAB

IMPORT_DIR = "blutwerte"

# ---------------------------------------------------------------- Normalisieren

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "β": "beta"})


def norm(text: str) -> str:
    """'Hämoglobin (Hb)' -> 'haemoglobinhb'"""
    return re.sub(r"[^a-z0-9]", "", str(text).strip().lower().translate(_UMLAUTE))


# Zusätzliche Schreibweisen, wie sie auf Befunden vorkommen
MARKER_ALIASES = {
    "hb": "haemoglobin", "hgb": "haemoglobin", "haemoglobin": "haemoglobin",
    "hk": "haematokrit", "hkt": "haematokrit", "hct": "haematokrit", "hematocrit": "haematokrit",
    "ery": "erythrozyten", "erys": "erythrozyten", "rbc": "erythrozyten",
    "leuko": "leukozyten", "leukos": "leukozyten", "wbc": "leukozyten",
    "thrombo": "thrombozyten", "thrombos": "thrombozyten", "plt": "thrombozyten",
    "vitd": "vitamin_d", "vitamind3": "vitamin_d", "25ohvitamind": "vitamin_d",
    "b12": "vitamin_b12", "vitb12": "vitamin_b12", "cobalamin": "vitamin_b12",
    "folat": "folsaeure",
    "blutzucker": "glukose", "glucose": "glukose", "bz": "glukose", "nuechternglukose": "glukose",
    "ketone": "keton", "betaketon": "keton", "bhb": "keton",
    "cholesterol": "cholesterin", "gesamtcholesterin": "cholesterin",
    "ldlc": "ldl", "hdlc": "hdl", "tg": "triglyceride",
    "creatinin": "kreatinin", "krea": "kreatinin", "creatinine": "kreatinin",
    "uricacid": "harnsaeure",
    "alt": "gpt", "alat": "gpt", "ast": "got", "asat": "got",
    "gammagt": "ggt", "ggt": "ggt",
    "na": "natrium", "k": "kalium", "ca": "calcium", "mg": "magnesium",
}

_COLUMNS = {
    "date": {"datum", "date", "tag", "abnahmedatum", "entnahmedatum"},
    "time": {"uhrzeit", "zeit", "time"},
    "marker": {"marker", "parameter", "blutwert", "laborwert", "analyt", "analyse",
               "test", "bezeichnung", "untersuchung"},
    "value": {"messwert", "ergebnis", "value", "resultat", "wert", "befund"},
    "unit": {"einheit", "unit"},
    "source": {"quelle", "source"},
    "ref_low": {"refmin", "referenzmin", "refunten", "untergrenze", "reflow", "min"},
    "ref_high": {"refmax", "referenzmax", "refoben", "obergrenze", "refhigh", "max"},
    "ref": {"referenz", "referenzbereich", "normbereich", "norm", "normwert", "referenzwert"},
    "note": {"notiz", "bemerkung", "kommentar", "note", "hinweis"},
    "name": {"name", "anzeigename"},
}

_SOURCE_ALIASES = {
    "": SOURCE_LAB, "labor": SOURCE_LAB, "lab": SOURCE_LAB, "l": SOURCE_LAB, "arzt": SOURCE_LAB,
    "geraet": SOURCE_DEVICE, "messgeraet": SOURCE_DEVICE, "device": SOURCE_DEVICE,
    "g": SOURCE_DEVICE, "fora": SOURCE_DEVICE, "fora6": SOURCE_DEVICE, "selbst": SOURCE_DEVICE,
}


def build_marker_lookup(custom: dict[str, dict]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for key, info in {**MARKERS, **custom}.items():
        name = info["name"]
        lookup[norm(key)] = key
        lookup[norm(name)] = key
        lookup[norm(re.sub(r"\(.*?\)", "", name))] = key  # ohne Klammerteil
        for inner in re.findall(r"\((.*?)\)", name):
            lookup.setdefault(norm(inner), key)  # z. B. 'Hb', 'ALT'
    for alias, key in MARKER_ALIASES.items():
        lookup.setdefault(alias, key)
    lookup.pop("", None)
    return lookup


def resolve_marker(text: str, lookup: dict[str, str]) -> str | None:
    """Spaltenkopf/Parameter -> Schlüssel. Einheiten in [] oder () werden ignoriert."""
    candidates = [
        text,
        re.sub(r"\[.*?\]", "", text),
        re.sub(r"\(.*?\)", "", re.sub(r"\[.*?\]", "", text)),
    ]
    for c in candidates:
        if (key := lookup.get(norm(c))) is not None:
            return key
    return None


def _unit_from_header(text: str) -> str | None:
    m = re.search(r"\[(.*?)\]", text)
    return m.group(1).strip() if m else None


# ------------------------------------------------------------------- Parser


class RowError(ValueError):
    pass


def parse_number(text) -> tuple[float, str | None]:
    """'13,5' -> 13.5; '<0,5' -> (0.5, 'Originalwert: <0,5')."""
    if isinstance(text, (int, float)):
        return float(text), None
    raw = str(text).strip().replace(" ", "").replace(" ", "")
    note = None
    if raw[:1] in "<>≤≥":
        note = f"Originalwert: {str(text).strip()}"
        raw = raw.lstrip("<>≤≥=")
    if "," in raw and "." in raw:
        raw = raw.replace(".", "")
    raw = raw.replace(",", ".")
    try:
        return float(raw), note
    except ValueError:
        raise RowError(f"'{text}' ist keine Zahl") from None


def parse_date(text) -> date:
    if isinstance(text, datetime):
        return text.date()
    if isinstance(text, date):
        return text
    s = str(text).strip()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{2}|\d{4})", s)
    if m:
        d, mth, y = (int(x) for x in m.groups())
        if y < 100:
            y += 2000
        try:
            return date(y, mth, d)
        except ValueError:
            pass
    raise RowError(f"'{text}' ist kein gültiges Datum (erwartet z. B. 02.12.2026 oder 2026-12-02)")


def parse_time(text) -> time | None:
    if text in (None, ""):
        return None
    if isinstance(text, time):
        return text
    if isinstance(text, datetime):
        return text.time()
    s = str(text).strip().replace(".", ":")
    try:
        return time.fromisoformat(s if s.count(":") else f"{s}:00")
    except ValueError:
        raise RowError(f"'{text}' ist keine gültige Uhrzeit") from None


def parse_range(text) -> tuple[float | None, float | None]:
    """'40 - 52', '40–52', '< 5', '> 30', '≤ 5,0'"""
    s = str(text).strip().replace(",", ".").replace(" ", "")
    if not s:
        return None, None
    if s[0] in "<≤":
        return None, float(s.lstrip("<≤="))
    if s[0] in ">≥":
        return float(s.lstrip(">≥=")), None
    m = re.fullmatch(r"(-?[\d.]+)[-–—](-?[\d.]+)", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    raise RowError(f"Referenzbereich '{text}' nicht lesbar (erwartet z. B. '40 - 52' oder '< 5')")


def parse_source(text) -> str:
    key = norm(text or "")
    if key in _SOURCE_ALIASES:
        return _SOURCE_ALIASES[key]
    raise RowError(f"Quelle '{text}' unbekannt (Labor oder Messgerät)")


@dataclass
class ParsedRow:
    line: int
    marker: str
    value: float
    day: date
    at: time | None
    source: str
    ref_low: float | None = None
    ref_high: float | None = None
    note: str | None = None


@dataclass
class ParseResult:
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    new_markers: dict[str, dict] = field(default_factory=dict)
    layout: str = ""


def _blank(v) -> bool:
    return v is None or str(v).strip() == ""


def parse_table(
    table: list[list], marker_info, custom_markers: dict[str, dict]
) -> ParseResult:
    """Tabelle (erste Zeile = Kopf) in Befunde umwandeln.

    marker_info(key) -> dict|None liefert Name/Einheit bekannter Werte.
    """
    res = ParseResult()
    table = [r for r in table if any(not _blank(c) for c in r)]
    if len(table) < 2:
        res.errors.append("Datei enthält keine Datenzeilen")
        return res

    header = [str(h or "").strip() for h in table[0]]
    cols: dict[str, int] = {}
    for idx, h in enumerate(header):
        n = norm(h)
        for role, names in _COLUMNS.items():
            if n in names and role not in cols:
                cols[role] = idx
                break
    if "date" not in cols:
        res.errors.append("Spalte 'Datum' fehlt")
        return res

    lookup = build_marker_lookup(custom_markers)

    def cell(row, role):
        i = cols.get(role)
        return row[i] if i is not None and i < len(row) else None

    def common(row) -> tuple[date, time | None, str, str | None]:
        return (
            parse_date(cell(row, "date")),
            parse_time(cell(row, "time")),
            parse_source(cell(row, "source")),
            None if _blank(cell(row, "note")) else str(cell(row, "note")).strip(),
        )

    def check_unit(key: str, unit: str | None, line: int) -> None:
        if unit:
            info = marker_info(key) or res.new_markers.get(key)
            if info and norm(info["unit"]) != norm(unit):
                raise RowError(
                    f"Einheit '{unit}' passt nicht zu {info['name']} (erwartet {info['unit']}) – bitte umrechnen"
                )

    if "marker" in cols and "value" in cols:
        res.layout = "lang"
        for line, row in enumerate(table[1:], start=2):
            try:
                raw_marker = cell(row, "marker")
                if _blank(raw_marker) and _blank(cell(row, "value")):
                    continue
                if _blank(raw_marker):
                    raise RowError("Parameter fehlt")
                if _blank(cell(row, "value")):
                    raise RowError(f"Messwert für '{raw_marker}' fehlt")
                key = resolve_marker(str(raw_marker), lookup)
                unit = None if _blank(cell(row, "unit")) else str(cell(row, "unit")).strip()
                if key is None:
                    key = norm(raw_marker)
                    name = cell(row, "name")
                    if not key or not re.match(r"^[a-z0-9]+$", key):
                        raise RowError(f"Parameter '{raw_marker}' unbekannt")
                    if key not in res.new_markers:
                        if not unit:
                            raise RowError(
                                f"Parameter '{raw_marker}' unbekannt – für eigene Werte bitte Spalte 'Einheit' füllen"
                            )
                        res.new_markers[key] = {
                            "name": str(name).strip() if not _blank(name) else str(raw_marker).strip(),
                            "unit": unit,
                        }
                        lookup[key] = key
                check_unit(key, unit, line)
                value, num_note = parse_number(cell(row, "value"))
                day, at, source, note = common(row)
                low = high = None
                if not _blank(cell(row, "ref")):
                    low, high = parse_range(cell(row, "ref"))
                if not _blank(cell(row, "ref_low")):
                    low = parse_number(cell(row, "ref_low"))[0]
                if not _blank(cell(row, "ref_high")):
                    high = parse_number(cell(row, "ref_high"))[0]
                note = "; ".join(n for n in (note, num_note) if n) or None
                res.rows.append(ParsedRow(line, key, value, day, at, source, low, high, note))
            except (RowError, ValueError) as err:
                res.errors.append(f"Zeile {line}: {err}")
        return res

    # Breites Format: alle übrigen Spalten sind Blutwerte
    res.layout = "breit"
    meta_cols = set(cols.values())
    marker_cols: dict[int, str] = {}
    for idx, h in enumerate(header):
        if idx in meta_cols or not h:
            continue
        key = resolve_marker(h, lookup)
        if key is None:
            res.errors.append(
                f"Spalte '{h}': unbekannter Wert – eigene Werte bitte im Langformat mit Einheit importieren"
            )
            continue
        unit = _unit_from_header(h)
        try:
            check_unit(key, unit, 1)
        except RowError as err:
            res.errors.append(f"Spalte '{h}': {err}")
            continue
        marker_cols[idx] = key
    if not marker_cols and not res.errors:
        res.errors.append("Keine Spalten mit Blutwerten erkannt")
    if res.errors:
        return res

    for line, row in enumerate(table[1:], start=2):
        try:
            day, at, source, note = common(row)
        except RowError as err:
            res.errors.append(f"Zeile {line}: {err}")
            continue
        for idx, key in marker_cols.items():
            v = row[idx] if idx < len(row) else None
            if _blank(v):
                continue
            try:
                value, num_note = parse_number(v)
            except RowError as err:
                res.errors.append(f"Zeile {line}, {header[idx]}: {err}")
                continue
            full_note = "; ".join(n for n in (note, num_note) if n) or None
            res.rows.append(ParsedRow(line, key, value, day, at, source, note=full_note))
    return res


# --------------------------------------------------------------- Dateizugriff


def resolve_import_path(config_dir: str, filename: str) -> Path:
    """Nur Dateien im Ordner <config>/blutwerte/ zulassen."""
    base = (Path(config_dir) / IMPORT_DIR).resolve()
    path = (base / filename).resolve()
    if base != path.parent and base not in path.parents:
        raise RowError("Dateiname darf den Ordner 'blutwerte' nicht verlassen")
    return path


def read_table(path: Path) -> list[list]:
    """Läuft im Executor (blockierendes I/O)."""
    if not path.is_file():
        raise RowError(f"Datei '{path.name}' nicht gefunden im Ordner '{IMPORT_DIR}'")
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook  # noqa: PLC0415

        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            return [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text.strip() else ""
    delim = max(";,\t", key=first.count) if first else ";"
    return list(csv.reader(io.StringIO(text), delimiter=delim))


def _fmt(v: float | None) -> str:
    if v is None:
        return ""
    return f"{v:g}".replace(".", ",")


def write_export(path: Path, rows: list[dict]) -> None:
    """CSV im Langformat (Semikolon, Dezimalkomma) – lässt sich wieder importieren."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_export_csv(rows), encoding="utf-8-sig")


def build_export_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerow(["Datum", "Uhrzeit", "Parameter", "Messwert", "Einheit", "Quelle",
                "Ref_min", "Ref_max", "Notiz", "Name"])
    for r in rows:
        w.writerow([r["datum"], r["uhrzeit"], r["marker"], _fmt(r["value"]), r["unit"] or "",
                    "Messgerät" if r["source"] == SOURCE_DEVICE else "Labor",
                    _fmt(r["ref_low"]), _fmt(r["ref_high"]), r["note"] or "", r["name"] or ""])
    return buf.getvalue()


TEMPLATE = (
    "Datum;Parameter;Messwert;Einheit;Quelle;Referenz;Notiz\n"
    "02.12.2026;Hämoglobin;15,1;g/dL;Labor;13,5 - 17,5;Beispielzeile – löschen\n"
    "02.12.2026;Hkt;44,5;%;Labor;40 - 52;Beispielzeile – löschen\n"
    "05.12.2026;Hkt;46;%;FORA;;Beispielzeile – löschen\n"
)


def ensure_import_dir(config_dir: str) -> None:
    base = Path(config_dir) / IMPORT_DIR
    if not base.exists():
        base.mkdir(parents=True, exist_ok=True)
        (base / "vorlage.csv").write_text(TEMPLATE, encoding="utf-8-sig")
