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
ATTR_REF_MODE = "ref_mode"
ATTR_REPLACE = "replace"
ATTR_KIND = "kind"

# Uhrzeit, die angenommen wird, wenn beim Eintragen keine angegeben ist
DEFAULT_TIME = "08:00:00"


def signal_new_series(entry_id: str) -> str:
    """Signal, wenn eine neue Kombination aus Wert und Quelle entsteht."""
    return f"{DOMAIN}_{entry_id}_new_series"


def signal_update(entry_id: str) -> str:
    """Signal, wenn sich Daten eines Eintrags geändert haben."""
    return f"{DOMAIN}_{entry_id}_update"


# Katalog: Schlüssel -> Name, Grundeinheit, weitere Einheiten, Standard-Referenzbereich.
# "alt": {Einheit: Faktor}, Wert_in_Grundeinheit = Wert_in_Einheit * Faktor.
# "range" gilt für alle; "male"/"female" überschreiben je nach Geschlecht.
# Bereiche sind (untere, obere Grenze) in der Grundeinheit; None = keine Grenze.
# Grobe Orientierungswerte für Erwachsene. Maßgeblich ist der Bereich auf dem
# Befund – beim Eintragen mitgeben oder pro Wert dauerhaft setzen.
MARKERS: dict[str, dict] = {
    # Blutbild
    "haemoglobin": {"name": "Hämoglobin (Hb)", "unit": "g/dL", "alt": {"mmol/L": 1.611}, "male": (13.5, 17.5), "female": (12.0, 16.0)},
    "haematokrit": {"name": "Hämatokrit (Hkt)", "unit": "%", "alt": {"L/L": 100.0}, "male": (40.0, 52.0), "female": (35.0, 47.0)},
    "erythrozyten": {"name": "Erythrozyten", "unit": "Mio/µL", "male": (4.3, 5.9), "female": (3.9, 5.2)},
    "leukozyten": {"name": "Leukozyten", "unit": "Tsd/µL", "range": (4.0, 10.0)},
    "thrombozyten": {"name": "Thrombozyten", "unit": "Tsd/µL", "range": (150.0, 400.0)},
    "mcv": {"name": "MCV", "unit": "fL", "range": (80.0, 96.0)},
    "mch": {"name": "MCH", "unit": "pg", "range": (27.0, 33.0)},
    "mchc": {"name": "MCHC", "unit": "g/dL", "alt": {"g/L": 0.1}, "range": (32.0, 36.0)},
    # Eisen / Vitamine
    "ferritin": {"name": "Ferritin", "unit": "ng/mL", "male": (30.0, 400.0), "female": (15.0, 150.0)},
    "eisen": {"name": "Eisen", "unit": "µg/dL", "alt": {"µmol/L": 5.585}, "male": (60.0, 160.0), "female": (50.0, 150.0)},
    "transferrinsaettigung": {"name": "Transferrinsättigung", "unit": "%", "range": (16.0, 45.0)},
    "vitamin_d": {"name": "Vitamin D (25-OH)", "unit": "ng/mL", "alt": {"nmol/L": 0.4006}, "range": (30.0, 100.0)},
    "vitamin_b12": {"name": "Vitamin B12", "unit": "pg/mL", "alt": {"pmol/L": 1.355}, "range": (200.0, 900.0)},
    "folsaeure": {"name": "Folsäure (B9)", "unit": "ng/mL", "alt": {"nmol/L": 0.4413}, "range": (4.0, None)},
    # Mikronährstoffe
    "omega3_index": {"name": "Omega-3-Index", "unit": "%"},
    "magnesium_vollblut": {"name": "Magnesium (Vollblut)", "unit": "mg/L", "alt": {"mmol/L": 24.305}, "range": (30.0, 40.0)},
    "zink_vollblut": {"name": "Zink (Vollblut)", "unit": "mg/L", "alt": {"µmol/L": 0.06538}, "range": (4.0, 7.5)},
    "zink": {"name": "Zink (Serum)", "unit": "µg/dL", "alt": {"mg/L": 100.0, "µmol/L": 6.538}, "range": (70.0, 120.0)},
    # Schilddrüse
    "tsh": {"name": "TSH", "unit": "mU/L", "range": (0.4, 4.0)},
    "ft3": {"name": "fT3", "unit": "pg/mL", "alt": {"pmol/L": 0.651}, "range": (2.0, 4.4)},
    "ft4": {"name": "fT4", "unit": "ng/dL", "alt": {"pmol/L": 0.0777}, "range": (0.93, 1.7)},
    # Zucker / Fette
    "glukose": {"name": "Glukose (nüchtern)", "unit": "mg/dL", "alt": {"mmol/L": 18.016}, "range": (70.0, 99.0)},
    "hba1c": {"name": "HbA1c", "unit": "%", "range": (None, 5.6)},
    "keton": {"name": "β-Keton", "unit": "mmol/L", "range": (None, 0.6)},
    "cholesterin": {"name": "Gesamtcholesterin", "unit": "mg/dL", "alt": {"mmol/L": 38.67}, "range": (None, 200.0)},
    "ldl": {"name": "LDL-Cholesterin", "unit": "mg/dL", "alt": {"mmol/L": 38.67}, "range": (None, 116.0)},
    "hdl": {"name": "HDL-Cholesterin", "unit": "mg/dL", "alt": {"mmol/L": 38.67}, "male": (40.0, None), "female": (50.0, None)},
    "triglyceride": {"name": "Triglyceride", "unit": "mg/dL", "alt": {"mmol/L": 88.57}, "range": (None, 150.0)},
    "lpa": {"name": "Lp(a)", "unit": "mg/dL", "alt": {"g/L": 100.0}, "range": (None, 30.0)},
    "apob": {"name": "Apolipoprotein B", "unit": "mg/dL", "alt": {"g/L": 100.0}, "range": (None, 100.0)},
    # Niere / Harnsäure
    "kreatinin": {"name": "Kreatinin", "unit": "mg/dL", "alt": {"µmol/L": 0.01131}, "male": (0.7, 1.3), "female": (0.5, 1.0)},
    "egfr": {"name": "eGFR", "unit": "mL/min/1,73m²", "range": (60.0, None)},
    "cystatin_c": {"name": "Cystatin C", "unit": "mg/L", "range": (0.6, 1.0)},
    "harnsaeure": {"name": "Harnsäure", "unit": "mg/dL", "alt": {"µmol/L": 0.01681}, "male": (3.4, 7.0), "female": (2.4, 5.7)},
    # Leber / Muskel / Pankreas
    "gpt": {"name": "GPT (ALT)", "unit": "U/L", "alt": {"µkat/L": 60.0}, "male": (None, 50.0), "female": (None, 35.0)},
    "got": {"name": "GOT (AST)", "unit": "U/L", "alt": {"µkat/L": 60.0}, "male": (None, 50.0), "female": (None, 35.0)},
    "ggt": {"name": "Gamma-GT", "unit": "U/L", "alt": {"µkat/L": 60.0}, "male": (None, 60.0), "female": (None, 40.0)},
    "ap": {"name": "Alkalische Phosphatase (AP)", "unit": "U/L", "alt": {"µkat/L": 60.0}, "male": (40.0, 130.0), "female": (35.0, 105.0)},
    "bilirubin": {"name": "Bilirubin gesamt", "unit": "mg/dL", "alt": {"µmol/L": 0.05848}, "range": (None, 1.2)},
    "albumin": {"name": "Albumin", "unit": "g/L", "alt": {"g/dL": 10.0}, "range": (35.0, 52.0)},
    "ck": {"name": "CK", "unit": "U/L", "alt": {"µkat/L": 60.0}, "male": (None, 190.0), "female": (None, 170.0)},
    "lipase": {"name": "Lipase", "unit": "U/L", "alt": {"µkat/L": 60.0}, "range": (13.0, 60.0)},
    # Entzündung
    "crp": {"name": "CRP", "unit": "mg/L", "alt": {"mg/dL": 10.0}, "range": (None, 5.0)},
    # Elektrolyte
    "natrium": {"name": "Natrium", "unit": "mmol/L", "range": (135.0, 145.0)},
    "kalium": {"name": "Kalium", "unit": "mmol/L", "range": (3.5, 5.1)},
    "calcium": {"name": "Calcium", "unit": "mmol/L", "alt": {"mg/dL": 0.2495}, "range": (2.15, 2.55)},
    "magnesium": {"name": "Magnesium (Serum)", "unit": "mmol/L", "alt": {"mg/dL": 0.4114}, "range": (0.7, 1.05)},
    # Hormone
    "testosteron": {"name": "Testosteron gesamt", "unit": "ng/mL", "alt": {"nmol/L": 0.2884, "ng/dL": 0.01}, "male": (2.5, 8.4), "female": (0.06, 0.82)},
    "freies_testosteron": {"name": "Freies Testosteron", "unit": "pg/mL", "alt": {"pmol/L": 0.2884, "ng/dL": 10.0}},
    "shbg": {"name": "SHBG", "unit": "nmol/L", "male": (18.0, 54.0), "female": (32.0, 128.0)},
    "oestradiol": {"name": "Östradiol (E2)", "unit": "pg/mL", "alt": {"pmol/L": 0.2724}, "male": (11.0, 44.0)},
    "lh": {"name": "LH", "unit": "U/L", "male": (1.7, 8.6)},
    "fsh": {"name": "FSH", "unit": "U/L", "male": (1.5, 12.4)},
    "psa": {"name": "PSA", "unit": "ng/mL", "male": (None, 4.0)},
}

# Gruppen für die Übersicht im Panel
GROUPS: list[tuple[str, list[str]]] = [
    ("Blutbild", ["haemoglobin", "haematokrit", "erythrozyten", "leukozyten", "thrombozyten", "mcv", "mch", "mchc"]),
    ("Eisen & Vitamine", ["ferritin", "eisen", "transferrinsaettigung", "vitamin_d", "vitamin_b12", "folsaeure"]),
    ("Mikronährstoffe", ["omega3_index", "magnesium_vollblut", "zink_vollblut", "zink"]),
    ("Schilddrüse", ["tsh", "ft3", "ft4"]),
    ("Zucker & Blutfette", ["glukose", "hba1c", "keton", "cholesterin", "ldl", "hdl", "triglyceride", "lpa", "apob"]),
    ("Niere", ["kreatinin", "egfr", "cystatin_c", "harnsaeure"]),
    ("Leber, Muskel & Pankreas", ["gpt", "got", "ggt", "ap", "bilirubin", "albumin", "ck", "lipase"]),
    ("Entzündung", ["crp"]),
    ("Elektrolyte", ["natrium", "kalium", "calcium", "magnesium"]),
    ("Hormone", ["testosteron", "freies_testosteron", "shbg", "oestradiol", "lh", "fsh", "psa"]),
]
GROUP_CUSTOM = "Eigene Werte"
MARKER_GROUP = {m: g for g, ms in GROUPS for m in ms}
