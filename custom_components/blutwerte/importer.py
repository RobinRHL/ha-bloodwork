"""Import und Export von Befunden als CSV- oder Excel-Datei.

Drei Tabellenformate werden erkannt:

Lang (eine Zeile pro Messwert):
    Datum;Parameter;Messwert;Einheit;Quelle;Referenz;Notiz
    02.12.2026;Ferritin;112;ng/mL;Labor;30 - 400;nüchtern

Breit (eine Zeile pro Befund, eine Spalte pro Wert):
    Datum;Hb;Hkt;Ferritin [ng/mL];Quelle
    02.12.2026;15,1;44,5;112;Labor

Gedreht (eine Zeile pro Wert, eine Spalte pro Datum – typische Excel-Verlaufsliste):
    Parameter;Einheit;Ref. min;Ref. max;14.03.2014;06.02.2019;…
    Hämatokrit;%;40;52;50,1;47,3;…
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time
import io
from pathlib import Path
import re

from . import units
from .const import MARKERS, SOURCE_DEVICE, SOURCE_LAB

IMPORT_DIR = "blutwerte"
REF_LAB = "labor"
REF_OPTIMAL = "optimal"

# ---------------------------------------------------------------- Normalisieren

_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "β": "beta"})


def norm(text) -> str:
    """'Hämoglobin (Hb)' -> 'haemoglobinhb'"""
    return re.sub(r"[^a-z0-9]", "", str(text).strip().lower().translate(_UMLAUTE))


# Zusätzliche Schreibweisen, wie sie auf Befunden vorkommen
MARKER_ALIASES = {
    "hb": "haemoglobin", "hgb": "haemoglobin",
    "hk": "haematokrit", "hkt": "haematokrit", "hct": "haematokrit", "hematocrit": "haematokrit",
    "ery": "erythrozyten", "erys": "erythrozyten", "rbc": "erythrozyten",
    "leuko": "leukozyten", "leukos": "leukozyten", "wbc": "leukozyten",
    "thrombo": "thrombozyten", "thrombos": "thrombozyten", "plt": "thrombozyten",
    "vitd": "vitamin_d", "vitamind3": "vitamin_d", "25ohvitamind": "vitamin_d", "vitamind325oh": "vitamin_d",
    "25ohd": "vitamin_d", "25ohd3": "vitamin_d", "calcidiol": "vitamin_d",
    "b12": "vitamin_b12", "vitb12": "vitamin_b12", "cobalamin": "vitamin_b12", "holotc": "vitamin_b12",
    "ferritinimvollblut": "ferritin", "ferritinimserum": "ferritin", "ferritinvollblut": "ferritin",
    "folat": "folsaeure", "vitaminb9": "folsaeure", "b9": "folsaeure", "folsaeure": "folsaeure",
    "omega3": "omega3_index", "omega3index": "omega3_index",
    "magnesiumimvollblut": "magnesium_vollblut", "magnesiumvollblut": "magnesium_vollblut",
    "zinkimvollblut": "zink_vollblut", "zinkvollblut": "zink_vollblut", "zinkimserum": "zink",
    "freiest3": "ft3", "t3frei": "ft3", "freiest4": "ft4", "t4frei": "ft4",
    "blutzucker": "glukose", "glucose": "glukose", "bz": "glukose", "nuechternglukose": "glukose",
    "ketone": "keton", "betaketon": "keton", "bhb": "keton",
    "cholesterol": "cholesterin", "gesamtcholesterin": "cholesterin",
    "ldlc": "ldl", "hdlc": "hdl", "tg": "triglyceride",
    "lipoproteina": "lpa", "apolipoproteinb": "apob", "apob100": "apob",
    "creatinin": "kreatinin", "krea": "kreatinin", "creatinine": "kreatinin",
    "cystatin": "cystatin_c", "cystatinc": "cystatin_c",
    "uricacid": "harnsaeure",
    "alt": "gpt", "alat": "gpt", "ast": "got", "asat": "got", "gotasp": "got",
    "gammagt": "ggt", "ggt": "ggt", "gammagtggt": "ggt",
    "alkalischephosphatase": "ap", "ap": "ap", "alp": "ap",
    "bilirubin": "bilirubin", "gesamtbilirubin": "bilirubin",
    "creatinkinase": "ck", "ckcreatinkinase": "ck", "kreatinkinase": "ck",
    "na": "natrium", "k": "kalium", "ca": "calcium",
    "gesamttestosteron": "testosteron", "testosterongesamt": "testosteron", "testosteron": "testosteron",
    "freiestestosteron": "freies_testosteron", "testosteronfrei": "freies_testosteron",
    "e2": "oestradiol", "estradiol": "oestradiol", "oestradiole2": "oestradiol", "e2oestradiol": "oestradiol",
}

_COLUMNS = {
    "date": {"datum", "date", "tag", "abnahmedatum", "entnahmedatum"},
    "time": {"uhrzeit", "zeit", "time"},
    "marker": {"marker", "parameter", "blutwert", "laborwert", "analyt", "analyse",
               "test", "bezeichnung", "untersuchung"},
    "value": {"messwert", "ergebnis", "value", "resultat", "wert", "befund"},
    "unit": {"einheit", "unit"},
    "source": {"quelle", "source"},
    "ref_low": {"refmin", "referenzmin", "refunten", "untergrenze", "reflow", "min", "normmin"},
    "ref_high": {"refmax", "referenzmax", "refoben", "obergrenze", "refhigh", "max", "normmax"},
    "ref": {"referenz", "referenzbereich", "normbereich", "norm", "normwert", "referenzwert", "ref"},
    "opt_low": {"optmin", "optimalmin", "optimummin", "zielmin", "zielwertmin"},
    "opt_high": {"optmax", "optimalmax", "optimummax", "zielmax", "zielwertmax"},
    "opt": {"optimal", "optimalbereich", "optimalwert", "optimum", "zielbereich", "ziel", "zielwert"},
    "note": {"notiz", "bemerkung", "kommentar", "note", "hinweis"},
    "name": {"name", "anzeigename"},
}

_SOURCE_ALIASES = {
    "": SOURCE_LAB, "labor": SOURCE_LAB, "lab": SOURCE_LAB, "l": SOURCE_LAB, "arzt": SOURCE_LAB,
    "geraet": SOURCE_DEVICE, "messgeraet": SOURCE_DEVICE, "device": SOURCE_DEVICE,
    "g": SOURCE_DEVICE, "fora": SOURCE_DEVICE, "fora6": SOURCE_DEVICE, "selbst": SOURCE_DEVICE,
}

_EMPTY = {"", "-", "–", "—", "n.b.", "nb", "x"}


def build_marker_lookup(custom: dict[str, dict]) -> dict[str, str]:
    """Name -> Schlüssel. Reihenfolge: eigene Werte, dann Aliase, dann Katalog –
    der Katalog gewinnt immer, damit alte eigene Werte keine Katalogwerte überdecken."""
    lookup: dict[str, str] = {}

    def add(key: str, info: dict) -> None:
        name = info["name"]
        lookup[norm(key)] = key
        lookup[norm(name)] = key
        lookup[norm(re.sub(r"\(.*?\)", "", name))] = key
        for inner in re.findall(r"\((.*?)\)", name):
            lookup.setdefault(norm(inner), key)

    for key, info in custom.items():
        if key not in MARKERS:
            add(key, info)
    lookup.update(MARKER_ALIASES)
    for key, info in MARKERS.items():
        add(key, info)
    lookup.update({a: k for a, k in MARKER_ALIASES.items() if a not in {norm(m) for m in MARKERS}})
    lookup.pop("", None)
    return lookup


def resolve_marker(text: str, lookup: dict[str, str]) -> str | None:
    """Spaltenkopf/Parameter -> Schlüssel. Einheiten in [] oder () werden ignoriert."""
    t = str(text)
    candidates = [
        t,
        re.sub(r"\[.*?\]", "", t),
        re.sub(r"\(.*?\)", "", re.sub(r"\[.*?\]", "", t)),
        re.sub(r"\b(im|in)\s+(serum|plasma)\b", "", t, flags=re.I),
    ]
    candidates += re.findall(r"\((.*?)\)", t)
    for c in candidates:
        if (key := lookup.get(norm(c))) is not None:
            return key
    return None


def _unit_from_header(text: str) -> str | None:
    m = re.search(r"\[(.*?)\]", text)
    return m.group(1).strip() if m else None


def clean_comment(text: str | None) -> str | None:
    if not text:
        return None
    t = text.replace("\r", "")
    t = re.sub(r"=+\s*\n?\s*ID#\S+\s*\n?.*?\(\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?\)\s*", "", t)
    t = re.sub(r"\n\s*-\w[\w .-]*$", "", t)  # "  -Autor" von Excel
    t = " ".join(t.split())
    return t or None


# ------------------------------------------------------------------- Parser


class RowError(ValueError):
    pass


def _blank(v) -> bool:
    return v is None or str(v).strip().lower() in _EMPTY


def parse_number(text) -> tuple[float, str | None]:
    """'13,5' -> 13.5; '<0,5' -> (0.5, 'Originalwert: <0,5')."""
    if isinstance(text, bool):
        raise RowError(f"'{text}' ist keine Zahl")
    if isinstance(text, (int, float)):
        return float(text), None
    raw = str(text).strip().replace("\u00a0", "").replace(" ", "")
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


def _date_or_none(text) -> date | None:
    if isinstance(text, datetime):
        return text.date()
    if isinstance(text, date):
        return text
    if text is None or isinstance(text, (int, float)):
        return None
    s = str(text).strip()
    if re.fullmatch(r"\d{4}-\d\d-\d\d([ T].*)?", s):
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{2}|\d{4})", s)
    if m:
        d, mth, y = (int(x) for x in m.groups())
        if y < 100:
            y += 2000
        try:
            return date(y, mth, d)
        except ValueError:
            return None
    return None


def parse_date(text) -> date:
    d = _date_or_none(text)
    if d is None:
        raise RowError(f"'{text}' ist kein gültiges Datum (erwartet z. B. 02.12.2026 oder 2026-12-02)")
    return d


def parse_time(text) -> time | None:
    if _blank(text):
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
    try:
        if s[0] in "<≤":
            return None, float(s.lstrip("<≤="))
        if s[0] in ">≥":
            return float(s.lstrip(">≥=")), None
    except ValueError:
        pass
    m = re.fullmatch(r"(-?[\d.]+)[-–—](-?[\d.]+)", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    raise RowError(f"Bereich '{text}' nicht lesbar (erwartet z. B. '40 - 52' oder '< 5')")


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
    unit: str | None = None


@dataclass
class ParseResult:
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    new_markers: dict[str, dict] = field(default_factory=dict)
    # Zielbereich pro Wert: (low, high, unit)
    optimal: dict[str, tuple[float | None, float | None, str | None]] = field(default_factory=dict)
    skipped_without_values: list[str] = field(default_factory=list)
    layout: str = ""


def _join(*parts) -> str | None:
    out = [p for p in parts if p]
    return " | ".join(out) or None


class _Ctx:
    """Gemeinsame Logik: Wert auflösen, Einheit prüfen, eigene Werte anlegen."""

    def __init__(self, res: ParseResult, marker_info, custom_markers) -> None:
        self.res = res
        self.marker_info = marker_info
        self.lookup = build_marker_lookup(custom_markers)

    def info(self, key: str) -> dict | None:
        return self.marker_info(key) or self.res.new_markers.get(key)

    def resolve(self, raw, unit: str | None, display_name=None) -> str:
        key = resolve_marker(str(raw), self.lookup)
        if key is not None:
            self.check_unit(key, unit)
            return key
        key = norm(raw)
        if not key:
            raise RowError(f"Parameter '{raw}' unbekannt")
        if not unit:
            raise RowError(f"Parameter '{raw}' unbekannt – für eigene Werte bitte eine Einheit angeben")
        self.res.new_markers[key] = {
            "name": str(display_name).strip() if not _blank(display_name) else str(raw).strip(),
            "unit": unit,
        }
        self.lookup[key] = key
        return key

    def check_unit(self, key: str, unit: str | None) -> None:
        if not unit:
            return
        info = self.info(key)
        if info and units.factor(info, unit) is None:
            ok = ", ".join(units.options(info))
            raise RowError(f"Einheit '{unit}' passt nicht zu {info['name']} (möglich: {ok})")

    def unit_label(self, key: str, unit: str | None) -> str | None:
        info = self.info(key)
        return units.label(info, unit) if info and unit else unit

    def set_optimal(self, key: str, lo, hi, unit: str | None) -> None:
        if lo is None and hi is None:
            return
        self.res.optimal[key] = (lo, hi, unit)


def parse_table(
    table: list[list],
    marker_info,
    custom_markers: dict[str, dict],
    ref_mode: str = REF_LAB,
    comments: dict[tuple[int, int], str] | None = None,
) -> ParseResult:
    """Tabelle in Befunde umwandeln. Zeilennummern in Meldungen = Zeilen der Datei."""
    res = ParseResult()
    comments = comments or {}
    numbered = [(i, r) for i, r in enumerate(table) if any(not _blank(c) for c in r)]
    if not numbered:
        res.errors.append("Datei enthält keine Daten")
        return res
    ctx = _Ctx(res, marker_info, custom_markers)

    # Gedrehtes Format erkennen: eine Kopfzeile mit mindestens zwei Datumsangaben
    first_head = {norm(c) for c in numbered[0][1] if c is not None}
    if not (first_head & _COLUMNS["date"]):
        for idx, (i, row) in enumerate(numbered[:15]):
            date_cols = [j for j, c in enumerate(row) if j > 0 and _date_or_none(c)]
            if len(date_cols) >= 2:
                return _parse_transposed(numbered, idx, date_cols, ctx, ref_mode, comments)

    header_i, header_row = numbered[0]
    header = [str(h or "").strip() for h in header_row]
    cols = _roles(header)
    if "date" not in cols:
        res.errors.append("Spalte 'Datum' fehlt (oder Kopfzeile mit Datumsangaben für das gedrehte Format)")
        return res

    def cell(row, role):
        i = cols.get(role)
        return row[i] if i is not None and i < len(row) else None

    def common(row):
        return (
            parse_date(cell(row, "date")),
            parse_time(cell(row, "time")),
            parse_source(cell(row, "source")),
            None if _blank(cell(row, "note")) else str(cell(row, "note")).strip(),
        )

    def refs(row):
        lo = hi = olo = ohi = None
        if not _blank(cell(row, "ref")):
            lo, hi = parse_range(cell(row, "ref"))
        if not _blank(cell(row, "ref_low")):
            lo = parse_number(cell(row, "ref_low"))[0]
        if not _blank(cell(row, "ref_high")):
            hi = parse_number(cell(row, "ref_high"))[0]
        if not _blank(cell(row, "opt")):
            olo, ohi = parse_range(cell(row, "opt"))
        if not _blank(cell(row, "opt_low")):
            olo = parse_number(cell(row, "opt_low"))[0]
        if not _blank(cell(row, "opt_high")):
            ohi = parse_number(cell(row, "opt_high"))[0]
        if ref_mode == REF_OPTIMAL:
            if olo is None and ohi is None:
                olo, ohi = lo, hi
            lo = hi = None
        return lo, hi, olo, ohi

    if "marker" in cols and "value" in cols:
        res.layout = "lang"
        for i, row in numbered[1:]:
            line = i + 1
            try:
                raw_marker = cell(row, "marker")
                if _blank(raw_marker) and _blank(cell(row, "value")):
                    continue
                if _blank(raw_marker):
                    raise RowError("Parameter fehlt")
                if _blank(cell(row, "value")):
                    raise RowError(f"Messwert für '{raw_marker}' fehlt")
                unit = None if _blank(cell(row, "unit")) else str(cell(row, "unit")).strip()
                key = ctx.resolve(raw_marker, unit, cell(row, "name"))
                value, num_note = parse_number(cell(row, "value"))
                day, at, source, note = common(row)
                lo, hi, olo, ohi = refs(row)
                ctx.set_optimal(key, olo, ohi, unit)
                com = clean_comment(comments.get((i, cols["value"])))
                res.rows.append(ParsedRow(line, key, value, day, at, source, lo, hi,
                                          _join(note, num_note, com), ctx.unit_label(key, unit)))
            except (RowError, ValueError) as err:
                res.errors.append(f"Zeile {line}: {err}")
        return res

    # Breites Format: alle übrigen Spalten sind Blutwerte
    res.layout = "breit"
    meta_cols = set(cols.values())
    marker_cols: dict[int, tuple[str, str | None]] = {}
    for idx, h in enumerate(header):
        if idx in meta_cols or not h:
            continue
        key = resolve_marker(h, ctx.lookup)
        unit = _unit_from_header(h)
        try:
            if key is None:
                if not unit:
                    raise RowError("unbekannter Wert – eigene Werte bitte mit Einheit in [] angeben, z. B. 'Omega-3 [%]'")
                key = ctx.resolve(re.sub(r"\[.*?\]", "", h).strip(), unit)
            ctx.check_unit(key, unit)
        except RowError as err:
            res.errors.append(f"Spalte '{h}': {err}")
            continue
        marker_cols[idx] = (key, ctx.unit_label(key, unit))
    if not marker_cols and not res.errors:
        res.errors.append("Keine Spalten mit Blutwerten erkannt")
    if res.errors:
        return res

    for i, row in numbered[1:]:
        line = i + 1
        try:
            day, at, source, note = common(row)
        except RowError as err:
            res.errors.append(f"Zeile {line}: {err}")
            continue
        for idx, (key, unit) in marker_cols.items():
            v = row[idx] if idx < len(row) else None
            if _blank(v):
                continue
            try:
                value, num_note = parse_number(v)
            except RowError as err:
                res.errors.append(f"Zeile {line}, {header[idx]}: {err}")
                continue
            com = clean_comment(comments.get((i, idx)))
            res.rows.append(ParsedRow(line, key, value, day, at, source,
                                      note=_join(note, num_note, com), unit=unit))
    return res


def _roles(header: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for idx, h in enumerate(header):
        n = norm(h)
        for role, names in _COLUMNS.items():
            if n in names and role not in cols:
                cols[role] = idx
                break
    return cols


def _parse_transposed(numbered, head_idx, date_cols, ctx: _Ctx, ref_mode, comments) -> ParseResult:
    res = ctx.res
    res.layout = "gedreht"
    head_i, head_row = numbered[head_idx]
    header = [h if isinstance(h, str) else "" for h in head_row]
    cols = {k: v for k, v in _roles(header).items() if v not in date_cols}
    mcol = cols.get("marker", 0)
    ucol = cols.get("unit")
    days = {j: _date_or_none(head_row[j]) for j in date_cols}

    # Text über einer Datumsspalte (z. B. "TRT Start") als Notiz für diesen Tag
    annotations: dict[int, list[str]] = {}
    for i, row in numbered[:head_idx]:
        for j in date_cols:
            c = row[j] if j < len(row) else None
            if isinstance(c, str) and c.strip():
                annotations.setdefault(j, []).append(c.strip())

    def get(row, role):
        i = cols.get(role)
        return row[i] if i is not None and i < len(row) else None

    for i, row in numbered[head_idx + 1:]:
        line = i + 1
        name = row[mcol] if mcol < len(row) else None
        if _blank(name) or not isinstance(name, str):
            continue
        values = [(j, row[j]) for j in date_cols if j < len(row) and not _blank(row[j])]
        unit = None if ucol is None or _blank(get(row, "unit")) else str(get(row, "unit")).strip()
        if not values:
            if unit and not name.strip().isdigit():  # Zeile mit Einheit, aber ohne Messwerte
                res.skipped_without_values.append(name.strip())
            continue  # sonst Gruppenüberschrift o. Ä.
        try:
            key = ctx.resolve(name, unit)
            lo = hi = olo = ohi = None
            if not _blank(get(row, "ref")):
                lo, hi = parse_range(get(row, "ref"))
            if not _blank(get(row, "ref_low")):
                lo = parse_number(get(row, "ref_low"))[0]
            if not _blank(get(row, "ref_high")):
                hi = parse_number(get(row, "ref_high"))[0]
            if not _blank(get(row, "opt")):
                olo, ohi = parse_range(get(row, "opt"))
            if not _blank(get(row, "opt_low")):
                olo = parse_number(get(row, "opt_low"))[0]
            if not _blank(get(row, "opt_high")):
                ohi = parse_number(get(row, "opt_high"))[0]
            if ref_mode == REF_OPTIMAL:
                if olo is None and ohi is None:
                    olo, ohi = lo, hi
                lo = hi = None
            ctx.set_optimal(key, olo, ohi, unit)
        except (RowError, ValueError) as err:
            res.errors.append(f"Zeile {line} ({name.strip()}): {err}")
            continue
        ulabel = ctx.unit_label(key, unit)
        for j, v in values:
            try:
                value, num_note = parse_number(v)
            except RowError as err:
                res.errors.append(f"Zeile {line} ({name.strip()}), {days[j].strftime('%d.%m.%Y')}: {err}")
                continue
            note = _join(*annotations.get(j, []), num_note, clean_comment(comments.get((i, j))))
            res.rows.append(ParsedRow(line, key, value, days[j], None, SOURCE_LAB, lo, hi, note, ulabel))
    if not res.rows and not res.errors:
        res.errors.append("Keine Messwerte gefunden")
    return res


# --------------------------------------------------------------- Dateizugriff


def resolve_import_path(config_dir: str, filename: str) -> Path:
    """Nur Dateien im Ordner <config>/blutwerte/ zulassen."""
    base = (Path(config_dir) / IMPORT_DIR).resolve()
    path = (base / filename).resolve()
    if base != path.parent and base not in path.parents:
        raise RowError("Dateiname darf den Ordner 'blutwerte' nicht verlassen")
    return path


def read_table(path: Path) -> tuple[list[list], dict[tuple[int, int], str]]:
    """Läuft im Executor. Liefert Tabelle und Zellkommentare {(zeile, spalte): text}."""
    if not path.is_file():
        raise RowError(f"Datei '{path.name}' nicht gefunden im Ordner '{IMPORT_DIR}'")
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook  # noqa: PLC0415

        wb = load_workbook(path, data_only=True)
        try:
            ws = wb.worksheets[0]
            table, comments = [], {}
            for i, row in enumerate(ws.iter_rows()):
                table.append([c.value for c in row])
                for j, c in enumerate(row):
                    if c.comment is not None and c.comment.text:
                        comments[(i, j)] = c.comment.text
            return table, comments
        finally:
            wb.close()
    raw = path.read_bytes()
    text = ""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text.strip() else ""
    delim = max(";,\t", key=first.count) if first else ";"
    return list(csv.reader(io.StringIO(text), delimiter=delim)), {}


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
                "Ref_min", "Ref_max", "Opt_min", "Opt_max", "Notiz", "Name"])
    for r in rows:
        w.writerow([r["datum"], r["uhrzeit"], r["marker"], _fmt(r["value"]), r["unit"] or "",
                    "Messgerät" if r["source"] == SOURCE_DEVICE else "Labor",
                    _fmt(r["ref_low"]), _fmt(r["ref_high"]), _fmt(r.get("opt_low")), _fmt(r.get("opt_high")),
                    r["note"] or "", r["name"] or ""])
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
