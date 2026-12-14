# Blutwerte für Home Assistant

Eigene Seite **„Blutwerte“ in der Seitenleiste** – mit Übersicht aller Werte, Verlaufsdiagrammen, Eingabe, Import und Export. Laborwerte und Werte vom eigenen Messgerät (z. B. FORA 6) in Home Assistant eintragen und über Jahre im Verlauf sehen – **mit dem Datum der Blutabnahme**, nicht mit dem Zeitpunkt der Eingabe. Alles bleibt lokal in deiner HA-Instanz.

- **Seitenleisten-Seite** wie bei einem Add-on: Übersicht nach Gruppen mit Mini-Verlauf, Detailseite pro Wert mit Diagramm (Normbereich als Band, Labor und Messgerät getrennt), Tabelle, Löschen, Normbereich bearbeiten
- **Mehrere Personen** (z. B. du und deine Partnerin), umschaltbar oben rechts; pro Person festlegen, **welche HA-Benutzer sie sehen dürfen**
- Eintragen per Aktion `blutwerte.add_result` (Formular in den Entwicklerwerkzeugen, Skript oder Dashboard-Button)
- **Rückdatiert**: alte Befunde nachtragen, Diagramme stimmen trotzdem
- Ein Sensor pro Wert mit letztem Wert, Datum, Referenzbereich, Status (niedrig/normal/hoch) und Veränderung zum vorherigen Befund
- **Labor und Messgerät getrennt** – so siehst du, wie weit dein Gerät vom Labor abweicht
- **54 Werte im Katalog** (Blutbild, Eisen & Vitamine, Mikronährstoffe, Schilddrüse, Zucker & Blutfette inkl. Lp(a)/ApoB, Niere inkl. Cystatin C, Leber/Muskel/Pankreas, Elektrolyte, Hormone inkl. SHBG/E2/LH/FSH/freies Testosteron) + beliebige eigene Werte
- **Einheiten werden erkannt und umgerechnet** (z. B. Vitamin D nmol/l ↔ ng/ml, Testosteron nmol/l ↔ ng/ml, Hb mmol/l ↔ g/dl, Cholesterin mmol/l ↔ mg/dl). Gespeichert wird exakt, was auf dem Befund steht; die Anzeigeeinheit ist pro Wert umschaltbar
- **Zielbereich (Optimalwerte)** pro Wert zusätzlich zum Normbereich – eigenes Band im Diagramm, Kennzeichnung „◎ Ziel“, Filter „Außerhalb Ziel“
- **Import aus CSV oder Excel** (.xlsx) per **Drag & Drop** mit Vorschau – alte Befunde auf einen Schlag übernehmen, deutsches Datums- und Zahlenformat wird erkannt
- **Export als CSV** – Backup, Weitergabe an den Arzt, Weiterverarbeitung in Excel

> Die Standard-Referenzbereiche sind grobe Orientierungswerte für Erwachsene. Maßgeblich ist der Bereich auf deinem Befund – den kannst du beim Eintragen mitgeben (`ref_low`/`ref_high`) oder dauerhaft setzen (`blutwerte.set_reference_range`). Die Integration ersetzt keine ärztliche Beurteilung.

## Installation

**Home Assistant 2026.11 und neuer (eingebauter Marketplace):**
1. Einstellungen → Geräte & Dienste → **Marketplace** → ⋮ → **Neu konfigurieren** → GitHub verbinden (einmalig).
2. Einstellungen → **Marketplace** → **Add from link** → `RobinRHL/ha-blutwerte`, Typ **Integration** → Hinzufügen → Installieren.
3. Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → **Integration hinzufügen → Blutwerte** → Name, Geschlecht (nur für Standardbereiche), Zugriff für Benutzer.

**Ältere Versionen mit HACS:** HACS → ⋮ → Benutzerdefinierte Repositories → `https://github.com/RobinRHL/ha-blutwerte`, Typ Integration → herunterladen → neu starten.

Mindestversion: Home Assistant 2025.4.

## Die Seite „Blutwerte“

Nach der Einrichtung erscheint links in der Seitenleiste **Blutwerte**:

- **Übersicht** – alle erfassten Werte nach Gruppen (Blutbild, Eisen & Vitamine, Schilddrüse …), jeweils letzter Wert, Status, Veränderung und Mini-Verlauf. Filter „Auffällig“ zeigt nur Werte außerhalb des Normbereichs.
- **Detailseite** (Wert antippen) – großes Verlaufsdiagramm mit Normbereich, Zeitraum 1/3/5 Jahre oder alles, Labor und Messgerät als getrennte Linien inkl. durchschnittlicher Abweichung Gerät vs. Labor, Tabelle aller Einträge mit Löschen, Normbereich bearbeiten.
- **Befund eintragen** – Datum einmal, dann beliebig viele Werte; eigene neue Werte direkt anlegbar.
- **Datei importieren** – CSV/Excel hineinziehen, Vorschau, bestätigen.
- **Export** – lädt alle Einträge als CSV herunter.

### Mehrere Personen & Zugriff

Für jede Person die Integration einmal hinzufügen (**Integration hinzufügen → Blutwerte**). Bei **„Zugriff für Benutzer“** wählst du, welche Home-Assistant-Benutzer diese Person auf der Seite sehen und bearbeiten dürfen:

| Einstellung | Wer sieht die Person? |
|---|---|
| leer | alle Benutzer |
| z. B. nur „Lena“ | Lena + Administratoren |

Ändern: **Geräte & Dienste → Blutwerte → ⋮ → Neu konfigurieren**.

Grenzen, ehrlich gesagt: Administratoren sehen immer alles (sie haben ohnehin Zugriff auf alle Dateien und Backups). Die Sensoren der Personen sind – wie alle Entitäten in Home Assistant – für jeden angemeldeten Benutzer sichtbar. Wer das nicht möchte, kann die Sensoren einer Person unter Entitäten deaktivieren; die Seite funktioniert trotzdem.

## Werte eintragen per Aktion

### Über die Oberfläche
**Entwicklerwerkzeuge → Aktionen → „Blutwerte: Befund eintragen“** – dort gibt es ein Formular mit Auswahl des Werts, Datum, Quelle usw.

### Als YAML
```yaml
action: blutwerte.add_result
data:
  marker: haematokrit
  value: 44.5
  date: "2026-12-02"
  source: labor          # oder: geraet
  ref_low: 40            # optional, vom Befund
  ref_high: 52
  note: nüchtern, Hausarzt
```

Mehrere Werte eines Befunds auf einmal (z. B. als Skript):
```yaml
sequence:
  - action: blutwerte.add_result
    data: { marker: haemoglobin, value: 15.1, date: "2026-12-02" }
  - action: blutwerte.add_result
    data: { marker: haematokrit, value: 44.5, date: "2026-12-02" }
  - action: blutwerte.add_result
    data: { marker: ferritin, value: 112, date: "2026-12-02" }
```

### Eingabeformular fürs Dashboard
Dieses Skript (Einstellungen → Automationen & Szenen → Skripte → neues Skript → YAML) zeigt beim Antippen ein Formular:

```yaml
alias: Blutwert eintragen
icon: mdi:water-plus
fields:
  marker:
    name: Wert
    required: true
    selector:
      select:
        mode: dropdown
        custom_value: true
        options:
          - { value: haemoglobin, label: Hämoglobin (Hb) }
          - { value: haematokrit, label: Hämatokrit (Hkt) }
          - { value: ferritin, label: Ferritin }
          - { value: vitamin_d, label: Vitamin D }
          - { value: tsh, label: TSH }
          - { value: hba1c, label: HbA1c }
          - { value: ldl, label: LDL-Cholesterin }
  value:
    name: Messwert
    required: true
    selector: { number: { mode: box, step: any } }
  date:
    name: Datum der Blutabnahme
    selector: { date: {} }
  source:
    name: Quelle
    default: labor
    selector:
      select:
        options:
          - { value: labor, label: Labor }
          - { value: geraet, label: Messgerät }
sequence:
  - action: blutwerte.add_result
    data:
      marker: "{{ marker }}"
      value: "{{ value }}"
      source: "{{ source | default('labor') }}"
      date: "{{ date | default(now().date() | string, true) }}"
```

## Import per Drag & Drop (empfohlen)

**Einstellungen → Geräte & Dienste → Blutwerte → ⚙ Konfigurieren**

1. CSV- oder Excel-Datei in das Feld ziehen (oder antippen und auswählen – geht auch am Handy).
2. **Absenden** → Vorschau mit den erkannten Einträgen. Bei Fehlern stehen die betroffenen Zeilen direkt im Dialog, gespeichert wird nichts.
3. Nochmal **Absenden** → importiert.

Die hochgeladene Datei wird danach von Home Assistant wieder gelöscht.

Schnellzugriff vom Dashboard:
```yaml
type: button
name: Blutwerte importieren
icon: mdi:file-upload
tap_action:
  action: navigate
  navigation_path: /config/integrations/integration/blutwerte
```

## Import aus Datei per Aktion

Alternative, z. B. für Automationen. Beim ersten Start legt die Integration den Ordner **`/config/blutwerte/`** mit einer `vorlage.csv` an. Dorthin legst du deine Datei, z. B. per **File editor**-, **Studio Code Server**- oder **Samba**-Add-on. Dann:

**Entwicklerwerkzeuge → Aktionen → „Blutwerte: Datei importieren“**, Dateiname eintragen, erst mit **Nur prüfen** testen, dann ohne.

```yaml
action: blutwerte.import_file
data:
  filename: befund_2026-12.csv
  dry_run: true          # erst prüfen, Vorschau in der Antwort
```

### Dateiformat (gilt für beide Wege)

Drei Tabellenformate werden automatisch erkannt (CSV mit `;`, `,` oder Tab, UTF-8 oder Excel-Windows-Kodierung, oder `.xlsx` – erstes Tabellenblatt):

**Langformat** – eine Zeile pro Messwert, so wie auf dem Befund:

| Datum | Parameter | Messwert | Einheit | Quelle | Referenz | Notiz |
|---|---|---|---|---|---|---|
| 02.12.2026 | Hämoglobin | 15,1 | g/dL | Labor | 13,5 - 17,5 | nüchtern |
| 02.12.2026 | Hkt | 44,5 | % | Labor | 40 - 52 | |
| 05.12.2026 | Hkt | 46 | % | FORA | | |
| 02.12.2026 | CRP | <0,5 | mg/L | Labor | < 5 | |

**Breitformat** – eine Zeile pro Befund, eine Spalte pro Wert (praktisch für eine Excel-Liste, die du schon führst):

| Datum | Hb | Hkt | Ferritin [ng/mL] | Vitamin D | Quelle |
|---|---|---|---|---|---|
| 10.03.2025 | 14,8 | 43,9 | 95 | 28 | Labor |
| 02.12.2026 | 15,1 | 44,5 | 112 | | Labor |

**Gedrehtes Format** – eine Zeile pro Wert, eine Spalte pro Datum (die typische Excel-Verlaufsliste):

| Parameter | Einheit | Ref. min | Ref. max | 14.03.2014 | 06.02.2019 | … |
|---|---|---|---|---|---|---|
| Hämatokrit | % | | | 50,1 | 47,3 | … |
| Gesamt Testosteron | nmol/l | 8 | 29 | | | … |

Titelzeilen, Gruppenüberschriften („NIERE“), Zusatzspalten („Letzter Wert“, „Kosten“) und Legenden werden ignoriert. **Zellkommentare** werden Notizen am jeweiligen Messwert, **Text über einer Datumsspalte** (z. B. „TRT Start“) wird Notiz für alle Werte dieses Tages.

Beim Import im Panel wählst du:
- **Ref.-Spalten sind … Laborreferenz** (Normbereich je Befund) **oder meine Optimal-/Zielwerte** (Zielbereich je Wert). Eigene Spalten `Opt_min`/`Opt_max` oder `Ziel` werden immer als Zielbereich gelesen.
- **Alles ersetzen:** vorhandene Einträge der Person vorher löschen – praktisch, wenn deine Excel-Liste die „Quelle der Wahrheit“ ist und du sie einfach immer wieder komplett hochlädst.

Regeln:
- **Pflicht:** `Datum` (02.12.2026, 02.12.26 oder 2026-12-02). Beim Langformat außerdem `Parameter` und `Messwert`.
- **Optional:** `Uhrzeit`, `Einheit`, `Quelle` (leer = Labor; `FORA`/`Messgerät`/`Gerät` = Messgerät), `Referenz` (`40 - 52`, `< 5`, `> 30`) oder `Ref_min`/`Ref_max`, `Notiz`, `Name`.
- **Parameter** dürfen so heißen wie auf dem Befund: `Hämoglobin`, `Hb`, `HGB`, `Hkt`, `GPT (ALT)`, `Gamma-GT`, `LDL-Cholesterin`, `Vitamin D` … Groß-/Kleinschreibung und Umlaute egal.
- **Zahlen** mit Komma oder Punkt. `<0,5` wird als 0,5 gespeichert, der Originalwert landet in der Notiz.
- **Einheit** wird geprüft: bekannte Alternativeinheiten werden umgerechnet (gespeichert wird der Originalwert), unbekannte oder unpassende Einheiten führen zu einer Fehlermeldung mit den möglichen Einheiten.
- **Eigene Werte** (nicht im Katalog) gehen im Langformat, wenn die Spalte `Einheit` gefüllt ist.
- **Alles oder nichts:** Enthält die Datei Fehler, wird nichts gespeichert und die Meldung nennt die betroffenen Zeilen.
- **Doppelte** (gleicher Wert, Datum, Quelle und Messwert) werden übersprungen – du kannst dieselbe Datei also gefahrlos erneut importieren.

## Export

```yaml
action: blutwerte.export_file
data:
  filename: export.csv   # optional
```

Schreibt alle Befunde nach `/config/blutwerte/` – Semikolon, Dezimalkomma, öffnet sich direkt korrekt in Excel und lässt sich wieder importieren.

## Weitere Aktionen

| Aktion | Zweck |
|---|---|
| `blutwerte.delete_result` | Alle Einträge eines Werts an einem Tag löschen (optional nur eine Quelle) |
| `blutwerte.set_reference_range` | Normbereich (`kind: normal`) oder Zielbereich (`kind: optimal`) dauerhaft setzen, Angaben in der Anzeigeeinheit; `low` und `high` leer = zurücksetzen |
| `blutwerte.list_results` | Alle Befunde als Antwort (gut zum Prüfen in den Entwicklerwerkzeugen) |
| `blutwerte.rebuild_statistics` | Verlaufsstatistik aus den gespeicherten Befunden neu schreiben |

**Eigene Werte**, die nicht im Katalog sind: einfach einen Schlüssel eintippen und beim ersten Mal Name und Einheit mitgeben:
```yaml
action: blutwerte.add_result
data:
  marker: omega3_index
  marker_name: Omega-3-Index
  unit: "%"
  value: 6.1
```

## Dashboard

Sensoren heißen z. B. `sensor.blutwerte_robin_hamatokrit_hkt` (Labor) und `sensor.blutwerte_robin_hamatokrit_hkt_messgerat` (Messgerät). Die rückdatierten Verläufe liegen als Langzeitstatistik vor; die ID steht im Attribut `statistic_id` des Sensors.

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: sensor.blutwerte_robin_hamatokrit_hkt
  - type: statistics-graph
    title: Hämatokrit – Labor vs. FORA
    entities:
      - entity: blutwerte:robin_haematokrit_labor
        name: Labor
      - entity: blutwerte:robin_haematokrit_geraet
        name: FORA
    stat_types: [mean]
    chart_type: line
    period: day
    days_to_show: 1095
```

Wichtig: **Die Verlaufskurve kommt aus der Statistik, nicht aus dem normalen Verlauf (History) des Sensors.** Der Sensor zeigt immer nur den neuesten Befund.

## Wo liegen die Daten?

- Befunde: `.storage/blutwerte.<entry_id>` in deinem HA-Konfigurationsordner
- Verläufe: Langzeitstatistik in der Recorder-Datenbank (wird nicht automatisch gelöscht)

Beides ist in den HA-Backups enthalten. Wenn du Backups außer Haus speicherst, sollten sie verschlüsselt sein.

Wird eine Person entfernt, werden ihre Befunde gelöscht. Die Statistik bleibt und kann unter **Entwicklerwerkzeuge → Statistik** entfernt werden.

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
```
