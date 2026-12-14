"""Konstanten und Katalog der Blutwerte."""

from __future__ import annotations

DOMAIN = "blutwerte"
STORAGE_VERSION = 1

CONF_NAME = "name"
CONF_SEX = "sex"
CONF_USERS = "users"

SEX_MALE = "maennlich"
SEX_FEMALE = "weiblich"
SEX_NONE = "keine"
SEXES = [SEX_MALE, SEX_FEMALE, SEX_NONE]

SOURCE_LAB = "labor"
SOURCE_DEVICE = "geraet"
SOURCES = [SOURCE_LAB, SOURCE_DEVICE]

STATUS_LOW = "niedrig"
STATUS_NORMAL = "normal"
STATUS_HIGH = "hoch"
STATUS_UNKNOWN = "unbekannt"

SERVICE_ADD_RESULT = "add_result"
SERVICE_DELETE_RESULT = "delete_result"
SERVICE_SET_REFERENCE_RANGE = "set_reference_range"
SERVICE_LIST_RESULTS = "list_results"
SERVICE_REBUILD_STATISTICS = "rebuild_statistics"
SERVICE_IMPORT_FILE = "import_file"
SERVICE_EXPORT_FILE = "export_file"

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_MARKER = "marker"
ATTR_VALUE = "value"
ATTR_DATE = "date"
ATTR_TIME = "time"
ATTR_SOURCE = "source"
ATTR_REF_LOW = "ref_low"
ATTR_REF_HIGH = "ref_high"
ATTR_NOTE = "note"
ATTR_MARKER_NAME = "marker_name"
ATTR_UNIT = "unit"
ATTR_LOW = "low"
ATTR_HIGH = "high"
ATTR_FILENAME = "filename"
ATTR_DRY_RUN = "dry_run"
ATTR_SKIP_DUPLICATES = "skip_duplicates"

# Uhrzeit, die angenommen wird, wenn beim Eintragen keine angegeben ist
DEFAULT_TIME = "08:00:00"


def signal_new_series(entry_id: str) -> str:
    """Signal, wenn eine neue Kombination aus Wert und Quelle entsteht."""
    return f"{DOMAIN}_{entry_id}_new_series"


def signal_update(entry_id: str) -> str:
    """Signal, wenn sich Daten eines Eintrags geändert haben."""
    return f"{DOMAIN}_{entry_id}_update"


# Katalog: Schlüssel -> Name, Einheit, Standard-Referenzbereich.
# "range" gilt für alle; "male"/"female" überschreiben je nach Geschlecht.
# Bereiche sind (untere Grenze, obere Grenze); None = keine Grenze.
# Das sind grobe Orientierungswerte für Erwachsene. Maßgeblich ist der
# Bereich auf dem jeweiligen Laborbefund – der kann beim Eintragen
# mitgegeben oder mit blutwerte.set_reference_range dauerhaft gesetzt werden.
MARKERS: dict[str, dict] = {
    # Blutbild
    "haemoglobin": {
        "name": "Hämoglobin (Hb)",
        "unit": "g/dL",
        "male": (13.5, 17.5),
        "female": (12.0, 16.0),
    },
    "haematokrit": {
        "name": "Hämatokrit (Hkt)",
        "unit": "%",
        "male": (40.0, 52.0),
        "female": (35.0, 47.0),
    },
    "erythrozyten": {
        "name": "Erythrozyten",
        "unit": "Mio/µL",
        "male": (4.3, 5.9),
        "female": (3.9, 5.2),
    },
    "leukozyten": {"name": "Leukozyten", "unit": "Tsd/µL", "range": (4.0, 10.0)},
    "thrombozyten": {"name": "Thrombozyten", "unit": "Tsd/µL", "range": (150.0, 400.0)},
    "mcv": {"name": "MCV", "unit": "fL", "range": (80.0, 96.0)},
    "mch": {"name": "MCH", "unit": "pg", "range": (27.0, 33.0)},
    "mchc": {"name": "MCHC", "unit": "g/dL", "range": (32.0, 36.0)},
    # Eisen / Vitamine
    "ferritin": {
        "name": "Ferritin",
        "unit": "ng/mL",
        "male": (30.0, 400.0),
        "female": (15.0, 150.0),
    },
    "eisen": {
        "name": "Eisen",
        "unit": "µg/dL",
        "male": (60.0, 160.0),
        "female": (50.0, 150.0),
    },
    "transferrinsaettigung": {
        "name": "Transferrinsättigung",
        "unit": "%",
        "range": (16.0, 45.0),
    },
    "vitamin_d": {"name": "Vitamin D (25-OH)", "unit": "ng/mL", "range": (30.0, 100.0)},
    "vitamin_b12": {"name": "Vitamin B12", "unit": "pg/mL", "range": (200.0, 900.0)},
    "folsaeure": {"name": "Folsäure", "unit": "ng/mL", "range": (4.0, None)},
    # Schilddrüse
    "tsh": {"name": "TSH", "unit": "mU/L", "range": (0.4, 4.0)},
    "ft3": {"name": "fT3", "unit": "pg/mL", "range": (2.0, 4.4)},
    "ft4": {"name": "fT4", "unit": "ng/dL", "range": (0.93, 1.7)},
    # Zucker / Fette
    "glukose": {"name": "Glukose (nüchtern)", "unit": "mg/dL", "range": (70.0, 99.0)},
    "hba1c": {"name": "HbA1c", "unit": "%", "range": (None, 5.6)},
    "keton": {"name": "β-Keton", "unit": "mmol/L", "range": (None, 0.6)},
    "cholesterin": {"name": "Gesamtcholesterin", "unit": "mg/dL", "range": (None, 200.0)},
    "ldl": {"name": "LDL-Cholesterin", "unit": "mg/dL", "range": (None, 116.0)},
    "hdl": {
        "name": "HDL-Cholesterin",
        "unit": "mg/dL",
        "male": (40.0, None),
        "female": (50.0, None),
    },
    "triglyceride": {"name": "Triglyceride", "unit": "mg/dL", "range": (None, 150.0)},
    # Niere / Harnsäure
    "kreatinin": {
        "name": "Kreatinin",
        "unit": "mg/dL",
        "male": (0.7, 1.3),
        "female": (0.5, 1.0),
    },
    "egfr": {"name": "eGFR", "unit": "mL/min/1,73m²", "range": (60.0, None)},
    "harnsaeure": {
        "name": "Harnsäure",
        "unit": "mg/dL",
        "male": (3.4, 7.0),
        "female": (2.4, 5.7),
    },
    # Leber / Muskel
    "gpt": {"name": "GPT (ALT)", "unit": "U/L", "male": (None, 50.0), "female": (None, 35.0)},
    "got": {"name": "GOT (AST)", "unit": "U/L", "male": (None, 50.0), "female": (None, 35.0)},
    "ggt": {"name": "Gamma-GT", "unit": "U/L", "male": (None, 60.0), "female": (None, 40.0)},
    "ck": {"name": "CK", "unit": "U/L", "male": (None, 190.0), "female": (None, 170.0)},
    # Entzündung
    "crp": {"name": "CRP", "unit": "mg/L", "range": (None, 5.0)},
    # Elektrolyte
    "natrium": {"name": "Natrium", "unit": "mmol/L", "range": (135.0, 145.0)},
    "kalium": {"name": "Kalium", "unit": "mmol/L", "range": (3.5, 5.1)},
    "calcium": {"name": "Calcium", "unit": "mmol/L", "range": (2.15, 2.55)},
    "magnesium": {"name": "Magnesium", "unit": "mmol/L", "range": (0.7, 1.05)},
    # Hormone
    "testosteron": {
        "name": "Testosteron",
        "unit": "ng/mL",
        "male": (2.5, 8.4),
        "female": (0.06, 0.82),
    },
    "psa": {"name": "PSA", "unit": "ng/mL", "male": (None, 4.0)},
}


# Gruppen für die Übersicht im Panel
GROUPS: list[tuple[str, list[str]]] = [
    ("Blutbild", ["haemoglobin", "haematokrit", "erythrozyten", "leukozyten", "thrombozyten", "mcv", "mch", "mchc"]),
    ("Eisen & Vitamine", ["ferritin", "eisen", "transferrinsaettigung", "vitamin_d", "vitamin_b12", "folsaeure"]),
    ("Schilddrüse", ["tsh", "ft3", "ft4"]),
    ("Zucker & Fette", ["glukose", "hba1c", "keton", "cholesterin", "ldl", "hdl", "triglyceride"]),
    ("Niere", ["kreatinin", "egfr", "harnsaeure"]),
    ("Leber & Muskel", ["gpt", "got", "ggt", "ck"]),
    ("Entzündung", ["crp"]),
    ("Elektrolyte", ["natrium", "kalium", "calcium", "magnesium"]),
    ("Hormone", ["testosteron", "psa"]),
]
GROUP_CUSTOM = "Eigene Werte"
MARKER_GROUP = {m: g for g, ms in GROUPS for m in ms}
