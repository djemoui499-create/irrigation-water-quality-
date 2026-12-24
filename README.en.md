# Irrigation Water Quality Assessment Module — first package

A pilot computational model that computes the 14 irrigation water quality
indicators (Na⁺, SAR, Na%/SSP, RSC, Kelly's Ratio, PI, MH, PS, EC, TDS,
Cl⁻, HCO₃⁻, SO₄²⁻, boron) and classifies each indicator separately, with an
ionic-balance check and two composite assessments (the USSL class and the
FAO permeability restriction from SAR with EC).

> The classifications were **approved by Djemi on 2026-12-24** by approving
> the model's current default definitions (see the "Approval record" in
> [`equations-thresholds-sources.en.md`](equations-thresholds-sources.en.md)),
> but they are not an absolute verdict on the suitability of any water, since
> actual suitability depends on the crop, soil, and management.
> The model issues no single overall verdict.

## Language / اللغة

The platform is **bilingual Arabic/English with a clear language switcher**
("العربية | English") at the top of the home page, the report, and error
pages. The choice is kept in the URL (`/?lang=ar` or `/?lang=en`) and in
the upload form, and applies to everything the user sees: the interface,
unit and season options, error and validation messages, the
header-mapping table, the full detailed report (the 14 indicators and
their classifications, physical and piezometric measurements, charts and
maps, both seasonal-comparison sections, and warnings), page direction
(RTL for Arabic, LTR for English), the PDF report, and download filenames
(an `-en` suffix for English). Excel files with Arabic, French, or English
headers are accepted as before in both languages, and sample/well names
from the user's file are shown as supplied, untranslated. The translation
layer is `i18n.py` (an ar/en text dictionary); no logic is duplicated and
no approved definition, calculation, or threshold changes. The command-line
tools accept `--lang en`: `import_samples.py`, `generate_report.py`, and
`generate_analysis_report.py`.

This README is the English counterpart of [`README.ar.md`](README.ar.md); the
English documents and templates sit alongside the Arabic ones (the Arabic
versions are kept with their names unchanged):

- [`equations-thresholds-sources.en.md`](equations-thresholds-sources.en.md) —
  equations, thresholds, sources, and the 2026-12-24 approval record
- [`data-model.en.md`](data-model.en.md) — wells/samples/seasons data model
- [`sample_import_template.en.csv`](sample_import_template.en.csv) and
  [`data-dictionary.en.csv`](data-dictionary.en.csv) — English import
  template and column dictionary (headers accepted by `header_aliases.py`)
- `sample_import_template.en.xlsx` — English Excel template with
  "Summer 2026" and "Winter 2026" sheets and a "Data Dictionary" sheet
- `report-prototype.en.html` and `analysis-prototype.en.html` — the
  generated English LTR prototype report and comparisons/maps page

## Files

| File | Description |
|---|---|
| `equations-thresholds-sources.md` | The proposed approval table: equations, thresholds, and sources with their links, and the discrepancies and pending decisions |
| `equations-thresholds-sources.en.md` | English translation of the above, with the same equations, thresholds, sources, and approval record |
| `irrigation_water_quality.py` | The computational model (Python, no external libraries): the `assess_irrigation_water` function and a command-line interface reading JSON/CSV |
| `reference_samples.csv` | 12 synthetic reference samples: good, saline, sodic, missing boron/CO₃, boundary values, high MH, boron, and sulfate, dilute water |
| `test_irrigation_water_quality.py` | 15 tests (`unittest`), including verification of the manual calculation below |
| `data-model.md` | Data model for wells, samples, and seasons: entities, relationships, validation rules, and example queries |
| `data-model.en.md` | English translation of the data model, with no design decision changed |
| `schema.sql` | Executable pilot SQLite schema with constraints, indexes, and helper views |
| `sample_import_template.csv` | Sample import template (one example row) with raw values and original units |
| `sample_import_template.en.csv` | English import template: same columns in the same order, with English headers accepted by `header_aliases.py`, DMS coordinates, and one marked example row |
| `data-dictionary.csv` | Dictionary of the import template's columns: description, unit, requiredness, and validation rule |
| `data-dictionary.en.csv` | English column dictionary matching the Arabic one structurally |
| `import_samples.py` | CSV and Excel import tool (one sheet, or "one season per sheet" `--multi-sheet-seasons`) into SQLite: full validation before any writing, atomic insertion, and storing the assessments and the 14 indicator results |
| `test_import_samples.py` | 13 tests for the import tool: success, atomic rejection, unit conversion, missing values, duplication, dry-run |
| `charts.py` | Text SVG charts with no external libraries: USSL, Wilcox, and Doneen in the approved simplification, with pure coordinate-transform functions |
| `generate_report.py` | Generates a self-contained Arabic RTL result page from a CSV in the reference-samples format |
| `report-prototype.html` | The prototype report actually generated from the 12 reference samples |
| `test_charts.py` | 17 tests for the charts and report: logarithmic transforms, class boundaries, excluding the unavailable, and the HTML being free of external resources |
| `analysis.py` | Primary seasonal comparison over all wells of each season and a paired supplementary check on the common wells only, well ranking, and map data from the SQLite database, with explicit aggregation (latest sample/mean) and colour classes matching the calculator's approved thresholds |
| `idw.py` | Pure IDW interpolation with a documented approximate local metric projection, and rejection/warning when points are few, clustered, or widely spread |
| `synthetic_wells.py` | Builds a synthetic well database for experimentation only (two regions, 12 wells, two seasons) through the import tool itself |
| `synthetic_wells_demo.db` | The synthetic database actually generated; all its codes are SYN- and it is not real data |
| `generate_analysis_report.py` | Generates a self-contained Arabic RTL page of comparisons, ranking, and an IDW map from a database the user supplies |
| `analysis-prototype.html` | The prototype page actually generated from the synthetic data, with a prominent notice that it is synthetic |
| `test_analysis.py` | 22 tests for comparisons, ranking, IDW, projection, the page, and its freedom from external resources |
| `xlsx_io.py` | Reading/writing .xlsx with standard Python only (ZIP/XML): shared and inline strings, numbers, serial dates, and stored formula values, with protection limits against huge files and ZIP bombs |
| `sample_import_template.xlsx` | Excel template in Djemi's structure: two example sheets "صيف 2026" [Summer 2026] and "شتاء 2026" [Winter 2026] with French headers, DMS coordinates, piezometer as depth in metres, and elements in mg/L, and a "قاموس البيانات" [Data Dictionary] sheet; the rows are illustrative, not real data |
| `sample_import_template.en.xlsx` | English Excel template: "Summer 2026" and "Winter 2026" sheets with English headers, DMS coordinates, piezometer as depth to water in metres, major elements in mg/L, and a "Data Dictionary" sheet; example rows are marked illustrative, not real data |
| `platform_app.py` | The pilot web platform: Excel/CSV upload, atomic validation in a temporary database, a detailed report, PDF download, and HTML/Excel/CSV downloads, using the standard `http.server`; bilingual Arabic/English with a language switcher |
| `pdf_export.py` | Converting the HTML report to a downloadable PDF: converter detection in the order WeasyPrint, then Chromium, then wkhtmltopdf, then LibreOffice, A4 print layout and page numbering, timeout and size limit, and a print-from-browser fallback when no converter is present |
| `test_pdf_export.py` | 4 tests: uploading Excel over HTTP, then actually downloading a PDF and verifying `%PDF`, the pages, and the Arabic text where the tools are available, and a simulated missing converter giving the print fallback without breaking the other downloads |
| `test_xlsx_io.py` | 7 tests for reading/writing Excel: Arabic, numbers, dates, blanks, below-detection-limit, formulas, and ZIP limits |
| `test_platform.py` | 5 actual HTTP tests: the page and templates, Excel upload, report and downloads, atomic rejection, and explicit options |
| `header_aliases.py` | Matching Arabic/French/English headers for Djemi's file structure, with extraction of the header's unit and rejection of conflicts |
| `coordinates.py` | Parsing decimal-degree and DMS coordinates (36°45'30"N) and converting them to decimal, rejecting the ambiguous |
| `test_djemi_file.py` | 8 tests: converting a known-value DMS, a French upload with X/Y, piezometer, pH, and oxygen, a DMS map, header conflict, default units |
| `sheet_seasons.py` | Deriving the season and year from an Excel sheet name in Arabic/French/English, and recognising data-dictionary/instructions sheets, without guessing |
| `test_multi_sheet_seasons.py` | 8 tests: a summer/winter workbook with French headers over HTTP, repeated names across the two seasons, DMS, a correctly signed piezometer depth difference, an unknown season name, an atomic second-sheet error, a missing year |
| `i18n.py` | The ar/en translation layer: text/phrase/pattern dictionary, the language switcher, and HTML/SVG translation without touching tags or user data |
| `report-prototype.en.html` | The generated English LTR prototype report from the reference samples |
| `analysis-prototype.en.html` | The generated English LTR comparisons/maps page from the synthetic data |
| `test_bilingual.py` | 8 bilingual HTTP tests: English LTR interface and report with classifications, charts, comparison and a downloadable English PDF, an English error for a bad file, Arabic as before, and the English template with the same numeric results |
| `test_unpaired_seasons.py` | 3 HTTP tests: common and season-specific wells with different counts, primary means over all wells then a supplementary check on the common ones with expected values, absent boron "unavailable — not measured", the µS/cm and mg/L defaults, a template without boron/region |

## Data model

`data-model.md` (English: [`data-model.en.md`](data-model.en.md)) designs the
region, well, sample, measurement, assessment-run, and indicator-result
entities, with repeated samples linked to the same well, season derivation
(summer/winter) from the sampling date with a manual override, WGS84
coordinates, a strict distinction between "not measured" and zero, storing
the raw values in their original units alongside the normalised mg/L and
meq/L, and linking every result to a methodology version
(`iqw-2026-12-24-v1` currently) so historical results do not change silently.
The schema in `schema.sql` is a pilot on SQLite and is not yet integrated
into the product; its creation, the insertion of two reference samples, their
computation, storing their results, and the comparison, ranking, and IDW
queries have been tested.

## Importing samples from CSV

`import_samples.py` is a pilot command-line tool (Python, no external
libraries) that reads a file in the `sample_import_template.csv` format
(UTF-8 encoding) and inserts it into a SQLite database from `schema.sql`.
**This tool is not yet integrated into Djemi's product**; it is a pilot
proving the import and validation logic, and the manual-entry screen inside
the product comes at integration time.

```bash
cd irrigation-water-quality-github

# Validate the file only, inserting nothing (and no database is created)
python3 import_samples.py samples.csv --db irrigation.db --dry-run

# The actual import; the database is created from schema.sql if absent
python3 import_samples.py samples.csv --db irrigation.db
```

How it works:

- **Full validation before any writing:** required and unknown columns, the
  mandatory `well_code`, `sample_code`, and `sampled_at`, valid ISO dates,
  WGS84 coordinates within their bounds and together or absent together,
  rejection of negative and non-numeric values, accepted units only (no
  guessing), and inconsistency of well/region/laboratory attributes within
  the file.
- **Atomic insertion:** any error in any row rejects the whole file with an
  Arabic report stating the row number, column, and reason for rejection,
  and neither is the neighbouring valid row inserted nor do existing data
  change. Exit code 0 on success and 2 on rejection.
- **Units actually supported:** the eight ions in mg/L, meq/L, or g/L
  (converted with the approved equivalent weights, with raw and normalised
  stored together), EC in dS/m or mS/cm (numerically equal) or µS/cm
  (divided by 1000), TDS in mg/L or g/L, and boron in mg/L only. When unit
  columns are absent, explicitly chosen default units are used (major
  elements mg/L or meq/L, conductivity µS/cm, dS/m, or mS/cm; the CLI with
  the `--default-ion-unit` and `--default-ec-unit` options) and appear in the
  mapping table.
- **Djemi's file headers as they are:** Arabic/French/English without
  renaming (see the "Structure of Djemi's file" section below); unknown
  columns are ignored and reported, and ones conflicting over a single field
  reject the file.
- **Not measured ≠ zero:** an empty value means not measured, and the
  indicators depending on it remain "unavailable" (missing CO₃, for example,
  prevents RSC and the balance, per the approval), `0` is a real
  measurement, and `<number` is below the detection limit, so its limit is
  stored and no normalised value is used. Only the explicit
  `--assume-co3-zero` option treats missing CO₃ as zero in the computation,
  and it is recorded in the assessment run.
- **Duplication:** a `sample_code` duplicated within the file or present in
  the database, a duplicate report (well + date + laboratory + report
  number), or a content fingerprint previously imported are all rejected. A
  second sample for the well on the same date without a report number is
  reported as a warning only, as it may be an intentional duplicate for
  quality control.
- **On success:** the region, well, and laboratory are created/updated
  (fields stated in the file update the existing ones), the sample and its
  14 measurements (11 computational + descriptive pH, dissolved oxygen, and
  piezometer) are stored in long format, then the approved calculator runs
  with the well's soil permeability (default low) and the assessment run and
  the 14 indicator results are stored linked to the current methodology
  version (`iqw-2026-12-24-v1`).
- **The Arabic summary** after import states the number of samples, the
  entities created/updated, ionic-balance warnings (which neither prevent
  insertion nor delete the sample), and the unavailable indicators with the
  number of samples affected by them.

Tool limits: no manual-entry screen and no editing of an existing sample
(correcting an imported sample needs a path at product integration), the
command-line tool itself is CSV only (direct Excel upload is in the "Web
platform" section below), and updating an existing well's attributes from the
file changes the current attribute without a historical record of it.

## Charts and the prototype result page

`charts.py` generates three embeddable text SVG charts, with the definitions
approved by Djemi on 2026-12-24 unchanged:

- **USSL:** EC on a logarithmic scale (0.1–10 dS/m) against SAR (0–32), with
  lightly coloured C1–C4 × S1–S4 zones and EC boundaries 0.25/0.75/2.25 and
  SAR 10/18/26. Boundary inclusion matches the calculator: EC=0.25 → C2,
  EC=0.75 → C3, and EC=2.25 → C3; and SAR=10 → S2, SAR=18 → S3, and
  SAR=26 → S3.
- **Wilcox:** logarithmic EC against Na% (0–100) in the approved (Na+K)
  definition with classes 20/40/60/80, the boundary entering the more severe
  class (20 → "good").
- **Doneen in the approved simplification:** total cation concentration
  (Ca+Mg+Na+K in meq/L, 0–20) horizontally against PI (0–130) vertically,
  with the 25/75 threshold classes only (PI>75 Class I, 25–75 Class II, and
  <25 Class III). **This is not Doneen's original chart with its curves**;
  total concentration is a display axis only and does not enter the class
  verdict, and PI above 100% is possible in alkaline waters (samples S04 and
  S11 in the references), so the axis extends to 130 to show it.

Each chart has axes, Arabic titles, a grid, and points labelled with the
sample code. Unavailable or invalid points (negative/NaN, or zero EC on the
logarithmic scale) or points outside the plotting range **are not drawn and
are not clamped to the edge**, but are reported with their reason in the
chart footnote and under the chart in the report. Points with identical
coordinates are drawn as one mark with a combined label (S01/S09 in the
references) so neither hides the other.

`generate_report.py` reads `reference_samples.csv` (or a CSV in the same
format via an argument) and generates `report-prototype.html`: a single
self-contained Arabic RTL page with no external resources (no links, fonts,
or scripts), containing the three charts embedded as SVG, and for each sample
a table of the 14 indicators with the classification and highlighting of
threshold exceedances (red), borderline/marginal (yellow), and unavailable
(grey), the USSL class, the FAO permeability restriction, and the
ionic-balance warning. Sulfate above its usual range is highlighted as a
notice, not an exceedance, since it has no suitability threshold in FAO.

```bash
cd irrigation-water-quality-github
python3 generate_report.py reference_samples.csv -o report-prototype.html
# Explicit options when needed: --assume-co3-zero and --soil-permeability medium
```

Chart and report limits: a pilot with synthetic samples **not integrated into
Djemi's product**, static non-interactive charts, and fixed plotting ranges
that may exclude extreme real values, which are then reported instead of
drawn, and labels of nearby points may overlap when samples are many. Actual
suitability depends on the crop, soil, and management, as the page itself
states. Filtering and comparisons by well/region/season are in the
"Comparisons and maps" section below.

## Prototype comparisons and maps

`analysis.py` reads the current results from the SQLite database with the
current schema (`v_current_indicator_results`) and does not recompute the
indicators or change the approved definitions. It provides filtering samples
by region, well, and season, a primary comparison over all wells of each
season between two seasons of a season year for the 14 indicators, followed by
a paired supplementary check on the common wells only, the descriptive
measurements and piezometer depth, ranking a region's wells for an indicator
in a season with the sample count per well, and map data with one value per
well together with its coordinates and the excluded wells with their reasons.

**The aggregation choice is always explicit** (`aggregation`, and shown on the
page): `latest`, the latest sample with an available value for each well in
the season (the default, as in the `data-model.md` examples), or `mean`, the
mean of the well's available sample values. **Djemi's two seasons' wells are
not identical and the sample counts differ** (wells sampled in one season and
not in the other and vice versa), but Djemi directed explicitly that the
comparison be built on all wells since it is a single region. So the
**primary** comparison is over all wells of each season as actually sampled:
a summary of each season with its sample and well counts and their names,
each season's mean over all its wells that have a value for the measurement
(one value per well after aggregation) and the difference and percentage
change between the two means, with the numbers of wells and samples used and
total for each season and measurement, to describe the state of the region as
sampled in each season. Followed by a **paired supplementary check** on the
common wells only: the two seasons' means, difference, and percentage change
for each measurement over the common wells that have its value in both
seasons together (`n_paired_wells`) and the differences of each common well,
to describe the change of the same wells. Single-season wells are included in
their season's primary mean and shown with their names and results, and are
outside the supplementary check's means and differences. A notice shown in the
report: the differing well set and sample counts may affect the all-wells
mean even within a single region, so its difference alone is not read as
evidence of change in the same wells without reviewing the supplementary
check. "Number of samples used" is those actually contributing to the well's
value (1 per well with latest), and the unavailable remains unavailable: if
an indicator is absent in one of the two seasons there is no difference or
percentage change for it, and percentage change on a zero base is undefined.
Boron is not measured by Djemi, so it always shows "unavailable — not
measured" and does not block the other calculations. Ranking is numeric only
(highest first by default) and is not a quality verdict, since highest is
best in PI alone, roughly, and wells without a value come last with their
reason.

`idw.py` is pure IDW interpolation with an adjustable exponent (default 2) and
an adjustable grid. Distances **are not computed in degrees**: WGS84
coordinates are first projected to an approximate local metric projection
(equirectangular around the wells' centre: `x = R·cos(φ₀)·Δλ` and
`y = R·Δφ` in radians). This suits local extents, with a warning above a
100 km diameter and **rejection above 500 km** or near the poles or across
the date line, where a real cartographic projection (UTM) is needed.
Interpolation is also rejected with fewer than 3 distinct locations, identical
locations are merged by the mean of their values with a warning, and a
warning is given with fewer than 5 locations, wells aligned on a line, or
half of them clustered in a small spot. At a well's location its own value is
returned, and IDW does not go outside the range of the measured values.

`generate_analysis_report.py` generates from a database the user supplies a
single self-contained Arabic RTL page with no external resources: a summary
of each season, a primary comparison over all wells then a supplementary
check on the common wells with their differences and the single-season wells
with their results, a well ranking, and a gridded IDW SVG map with a colour
key matching the chosen indicator's classification thresholds in the approved
calculator (the same boundary inclusion; PS classes for the chosen soil
permeability, defaulting to "low", and sulfate by its usual range only, with
no suitability verdict), the well points and their values over the map, and
the warnings and excluded wells. If interpolation is rejected, the tables
remain and the reason for rejection is shown instead of the map.

For experimentation only, `synthetic_wells.py` builds an explicitly labelled
synthetic database (two regions SYN-NORTH/SYN-SOUTH, 12 SYN- wells, summer/
winter 2026 seasons, a well without coordinates, a sample without boron, and
a sample without CO3) through the import tool itself, from which
`analysis-prototype.html` was generated with a prominent notice that it is a
pilot with synthetic data not integrated into Djemi's product:

```bash
cd irrigation-water-quality-github
python3 synthetic_wells.py --overwrite
python3 generate_analysis_report.py synthetic_wells_demo.db \
    --region SYN-NORTH --indicator ec -o analysis-prototype.html
# For a real database later: python3 generate_analysis_report.py irrigation.db \
#     --region REGION-CODE --indicator sar --aggregation mean
```

**Map limits before using them with real data:** IDW values are estimates
between wells, not measurements, and the margin around the wells and outside
their polygon is weaker extrapolation; interpolation assumes only that
similarity decreases with distance and ignores geology, barriers, flow
direction, well depth, and differing aquifers. Coordinate accuracy, sample
recency, and consistency of laboratories and seasons are implicit conditions
whose failure does not show in the surface. A coloured cell may cross a
classification boundary because of one extreme well, so review the well
values in the ranking table before any decision. The map is static and
non-interactive, well labels may overlap when wells are many, and no region
boundaries/polygons are drawn (not stored in the current schema).

## Web platform: upload Excel and get the report

`platform_app.py` is a pilot web platform in Arabic RTL with standard Python
only (`http.server`, no libraries or external resources) that meets Djemi's
confirmed goal: the user uploads an Excel file with the required data and the
platform performs all the calculations and presents a detailed report. The
platform reuses the current atomic import logic, calculator, charts, and
comparisons as they are, without changing any definition approved on
2026-12-24. The platform is **bilingual Arabic/English with a language
switcher**, so the upload page, the detailed report, and the downloads can be
used in either language.

```bash
cd irrigation-water-quality-github
python3 platform_app.py            # http://0.0.0.0:8000/
PORT=9000 python3 platform_app.py  # another port; HOST changes the host
```

How it works:

- **The home page** explains the platform and downloads the Excel template
  (`sample_import_template.xlsx`: two example sheets "صيف 2026" [Summer 2026]
  and "شتاء 2026" [Winter 2026] with French headers close to Djemi's
  structure, DMS coordinates, and marked example rows, and a "قاموس
  البيانات" [Data Dictionary] sheet; the English
  `sample_import_template.en.xlsx` has "Summer 2026" and "Winter 2026" sheets
  with English headers and a "Data Dictionary" sheet) and the CSV template
  (`sample_import_template.csv`, English `sample_import_template.en.csv`),
  and contains an upload form for `.xlsx` or `.csv` up to 10 MB, with
  explicit options: sheet mode (automatic/one season per sheet/one sheet), a
  default season year when absent from the sheet name, the sheet name in
  one-sheet mode, optionally treating missing CO₃ as zero (the approved
  default: it remains unavailable), soil permeability, and the default units
  when unit columns are absent (major elements mg/L or meq/L, conductivity
  µS/cm, dS/m, or mS/cm).
- **Reading Excel** in `xlsx_io.py` (standard ZIP/XML): shared strings
  (sharedStrings) and inline strings (inlineStr), numbers, text, booleans,
  Excel serial dates with their formats, empty cells, and stored formula
  values (formulas are not evaluated; a formula without a stored value is a
  clear Arabic error). Protection against huge files and ZIP bombs with
  limits on the compressed size, number of entries, size after unpacking, and
  numbers of rows, columns, and cells, checked before reading any part, and
  nothing is extracted to disk.
- **One season per sheet:** in automatic mode all the workbook's sheets are
  read whenever there are multiple data sheets or a sheet is named with a
  season, except the helper sheets known by name (data dictionary/
  instructions), and the season and year are derived from each sheet's name
  in Arabic, French, and English ("صيف 2026", "Été 2026", "Campagne été
  2026", "Hiver 2026-2027" by start year; "Summer 2026" and "Winter 2026"
  likewise). A sheet with no season word or with both season words is
  rejected and its season is not guessed, and a missing year is filled only
  by an explicit year in the upload form. The same sample name on two season
  sheets is the same well in two seasons (composite identity name +
  season/year), not a rejected duplicate.
- **Safe, atomic processing:** a size-limited multipart upload, and the
  `import_samples.py` logic itself in a temporary SQLite database private to
  this operation (and the import itself accepts multi-sheet Excel with
  `--multi-sheet-seasons`). Any error in any sheet rejects the whole file
  with an Arabic error report naming the sheet, row number, and column,
  without partial insertion. The uploaded file is not stored permanently and
  the temporaries are deleted.
- **The detailed report** on success: an operation summary and a summary for
  each season, a column-mapping table for each sheet with the canonical field
  and the assumed unit, and for each sample, labelled with its season and
  source sheet, a table of descriptive physical measurements and piezometer
  depth, a table of the 14 indicators and their classifications with the USSL
  class, the FAO permeability restriction, and balance warnings, the three
  charts, and an automatic seasonal comparison between winter and summer:
  primary over all wells of each season, then a supplementary check on the
  common wells only (for the indicators, the descriptive measurements, and
  the piezometer depth difference with its meaning: greater depth = lower
  water level), with a summary of each season's sample and well counts and
  the two single-season well lists with their results, included in their
  season's primary mean and outside the supplementary check, a well ranking,
  and an IDW map for each season with that season's wells and their count and
  a notice that the differing well set affects comparing the two maps,
  whenever the data allow — and if they do not, the reason it cannot be done
  is shown explicitly. The downloaded Excel/CSV results contain season and
  source-sheet columns. Download links remain in server memory for 30 minutes
  only.

### Hosting

Any server or container with Python 3.10+ suffices for the platform itself;
to generate PDF, install at least one converter and an Arabic font (Noto Sans
Arabic or Noto Naskh Arabic). Recommended for quality: WeasyPrint in a
virtual environment (`pip install weasyprint`, needing the Pango/Cairo/
HarfBuzz and fontconfig system libraries, such as the `libpango-1.0-0`,
`libpangocairo-1.0-0`, and `fonts-noto` packages on Debian/Ubuntu) or
headless Chromium. LibreOffice alone also works (`libreoffice` + an Arabic
font) but its table layout is weaker, its pages more numerous, and it has no
page numbering, so it is a fallback path, not the preferred one. Without any
converter the platform and downloads keep working and the print-from-browser
fallback appears when PDF is requested:

```bash
# On the server/container, from the project folder:
HOST=0.0.0.0 PORT=8000 python3 platform_app.py
```

Put it behind a reverse proxy (e.g. nginx/Caddy) that terminates HTTPS and
forwards to the port, and run it as a system service (systemd) or a container
that restarts it on failure. The files needed alongside `platform_app.py` are
the rest of this folder's files (the calculator, import, charts, comparisons,
`schema.sql`, and the templates).

**Explicit limits before any public exposure:** no user authentication yet, so
the platform must not be exposed publicly before adding authentication, HTTPS,
and rate limiting; and no permanent per-user database yet, as each upload is
an independent operation and its results are temporary in memory.

## Expected structure of Djemi's file and header matching

Djemi described his file himself: **the rows are sample names**, and the
columns are the coordinates of the well the sample was taken from, the level
of water-level drop in the well (piezometer), the physical-factor measurements
(TDS, dissolved oxygen, acidity, and conductivity), in addition to the major
chemical elements measured in the laboratory (éléments majeurs). The well
coordinates are **longitudes and latitudes in degrees, minutes, and seconds
(DMS)**. He later confirmed: the piezometer is **depth to water from the
ground surface in metres**, all the major elements are present and include CO3
and HCO3 separately in **mg/L**, **each season is on a separate Excel
sheet**, conductivity is **µS/cm** and dissolved oxygen **mg/L**, **boron is
not measured**, there is **no region column** (all wells are a single group by
default), and **the two seasons' wells are not identical and the sample counts
differ**.

The platform and import accept this file **as it is, without renaming**, with
Arabic, French, or English headers (`header_aliases.py`): matching ignores
case, spaces, accents, and symbols, extracts the unit from the header itself
if present, rejects two headers conflicting over the same field, and ignores
unknown columns while reporting them. An example of accepted French headers:

```
Échantillon | Latitude | Longitude | Niveau piézométrique (m) | pH |
Oxygène dissous (mg/L) | TDS (mg/L) |
Conductivité électrique (µS/cm) | Ca2+ | Mg2+ | Na+ | K+ |
CO3-- | HCO3- | Cl- | SO4--
```

(No boron column and no region column in this example, as neither is expected
in Djemi's file; their support is optional for other files. The English
equivalent, as in `sample_import_template.en.xlsx`, is:
`Sample | Latitude | Longitude | Depth to water (m) | pH | Dissolved oxygen
(mg/L) | TDS (mg/L) | Electrical conductivity (µS/cm) | Ca2+ (mg/L) |
Mg2+ (mg/L) | Na+ (mg/L) | K+ (mg/L) | CO3-- (mg/L) | HCO3- (mg/L) |
Cl- (mg/L) | SO4-- (mg/L) | Notes`.)

- **The sample name** in the row suffices as identity: the well code is
  derived from it if absent, and in one-season-per-sheet mode its composite
  identity is name + season/year, so it may repeat across seasons. The
  sampling date is optional if absent from the file because the season comes
  from the sheet name. French dates `15/07/2026` are accepted and normalised
  to ISO, and the decimal comma is accepted in numbers.
- **DMS coordinates** such as `36°45'30"N` and `3°10'15"E`, with spaces or
  the symbols ′ ″ or separators, decimal minutes, directions N/S/E/W and the
  French O and شمال/جنوب/شرق/غرب [north/south/east/west], and a negative
  sign when there is no direction: converted to decimal degrees for mapping
  and computation (`coordinates.py`), with the **original text stored as
  given** and shown in the report. Minutes and seconds <60 and the latitude/
  longitude bounds are checked, and the ambiguous or contradictory is rejected
  with a clear report. Decimal degrees are also accepted in the same two
  columns. Projected X/Y support remains as a fallback: stored as they are
  with their textual system and a notice that an IDW map needs the projection
  system known, so they are not treated as degrees, no misleading map is
  drawn, and UTM or Lambert is not assumed.
- **The descriptive measurements** (the piezometer as **depth to water from
  the ground surface in metres** by confirmed default, with an explicit
  reference/unit in the file overriding the default and stored as given, and
  negative depth rejected — and pH unitless, checked 0–14 with a warning
  outside the usual descriptive range 6.5–8.4 per FAO Ayers & Westcot without
  rejection, and dissolved oxygen in mg/L confirmed with an explicit unit
  accepted, alongside TDS and conductivity in µS/cm confirmed) are stored and
  shown in a physical-measurements table for each sample and in comparisons,
  ranking, and maps by their values only, and **do not enter the 14
  suitability indicators and no verdict thresholds are invented for them**.
- **The confirmed default units** when unit columns are absent appear in the
  report and the mapping table: major elements mg/L, conductivity µS/cm,
  dissolved oxygen mg/L, piezometer m as depth from the surface. The upload
  options allow changing the element and conductivity units for other files.
  A unit in the header itself takes precedence over the default, and a unit
  column in the file takes precedence over both.
- **Boron not measured and region absent:** the boron indicator is
  "unavailable — not measured" always in Djemi's files, never zero and never
  blocking the other calculations, and all wells are a single group by
  default; support for the boron and region columns remains optional for
  other files and the template does not suggest expecting them.
- **Unmatched wells between the two seasons:** the primary comparison is over
  all wells of each season per Djemi's direction, since it is a single region,
  followed by a supplementary check on the common wells only as in the
  comparisons section, and each season's maps use its wells and their count
  with a notice about the differing sets.
- Full backward compatibility with the import template and previous CSV/Excel
  files.

What actually remains unknown after Djemi's answers: the wells' soil
permeability (the "low" default remains for PS classification unless known),
the literal headers in his actual file to verify the mapping against them
directly, and the hosting destination and authentication before any public
exposure.

## Running

The inputs are concentrations in mg/L for the ions Ca, Mg, Na, K, CO₃, HCO₃,
Cl, SO₄, boron, and TDS (optional), and EC in dS/m at 25°C.
Field names such as `ca_mg_l` and `ec_ds_m` or the abbreviated `ca` and `ec`
are accepted. An empty field means "not measured" and remains unavailable,
not zero.

```bash
cd irrigation-water-quality-github

# All the reference samples (outputs JSON)
python3 irrigation_water_quality.py reference_samples.csv

# One JSON sample, explicitly treating missing CO3 as zero, with medium soil permeability for PS
python3 irrigation_water_quality.py sample.json --assume-co3-zero --soil-permeability medium
```

Example `sample.json`:

```json
{"ca_mg_l": 40.08, "mg_mg_l": 12.15, "na_mg_l": 45.98, "k_mg_l": 3.91,
 "co3_mg_l": 0, "hco3_mg_l": 122.04, "cl_mg_l": 70.90, "so4_mg_l": 52.833,
 "ec_ds_m": 0.8, "boron_mg_l": 0.5}
```

And from Python:

```python
from irrigation_water_quality import assess_irrigation_water
result = assess_irrigation_water({"ca_mg_l": 40.08, "ec_ds_m": 0.8, ...})
result["indicators"]["sar"]   # the value, unit, Arabic classification, and its code
result["ionic_balance"]       # the ionic balance and its status
result["warnings_ar"]         # warnings: missing values, balance imbalance, zero denominators
```

## Testing

```bash
python3 -m unittest discover -p 'test_*.py'
```

The result at delivery: **110 tests, all passing** (15 for the calculator, 13
for the import tool, 17 for the charts and report, 22 for comparisons,
ranking, IDW, and the page, 7 for reading/writing Excel, 5 for the web
platform over actual HTTP, 8 for Djemi's file structure and DMS, 8 for
"one season per sheet" import and piezometer depth, 3 for the two seasons'
unmatched wells, the primary comparison over all wells, and the supplementary
check, 4 for PDF export, and 8 for bilingual operation over HTTP including a downloadable English PDF), the CSV interface processed all 12 samples,
`--dry-run` on the import template itself succeeds without creating a
database, `report-prototype.html` was actually generated from the reference
samples with the three charts and 12 indicator tables, and
`analysis-prototype.html` was actually generated from the synthetic well
database with a seasonal comparison, ranking, and IDW map, both without any
external resource. `sample_import_template.xlsx` was also actually uploaded
to the platform over HTTP and produced a report with the indicators, charts,
and PDF download and HTML, Excel, and CSV download links, and a faulty file
was rejected atomically without any partial results.

## Independent manual verification (sample S02)

The sample was designed with round meq/L values and then converted to mg/L,
so the expected results could be computed by hand before writing the model:

Inputs in meq/L: Ca=2, Mg=1, Na=2, K=0.1, CO₃=0, HCO₃=2, Cl=2,
SO₄=1.1; EC=0.8 dS/m; boron 0.5 mg/L.
(In mg/L: Ca 40.08, Mg 12.15, Na 45.98, K 3.91, HCO₃ 122.04,
Cl 70.90, SO₄ 52.833.)

| Indicator | Manual calculation | Expected |
|---|---|---|
| SAR | 2 ÷ √((2+1)/2) = 2 ÷ √1.5 | 1.6330 |
| Na% (Wilcox) | (2+0.1) ÷ 5.1 × 100 | 41.176% |
| SSP (Eaton, alternative) | 2 ÷ 5.1 × 100 | 39.216% |
| RSC | (0+2) − (2+1) | −1.0 meq/L |
| Kelly | 2 ÷ 3 | 0.6667 |
| PI | (2+√2) ÷ 5 × 100 | 68.284% |
| MH | 1 ÷ 3 × 100 | 33.333% |
| PS | 2 + 0.5×1.1 | 2.55 meq/L |
| Estimated TDS | 0.8 × 640 | 512 mg/L |
| Balance | cations 5.1 = anions 5.1 | error 0% |
| USSL | EC 0.8 → C3, SAR 1.63 → S1 | C3S1 |

The tests assert these values literally, not values generated by the
implementation code. Note: the CSV values are rounded to two decimal places,
so S02's results from the file may differ in the fourth decimal place from
the exact manual calculation.

## Model limits

- A classification for each indicator separately; no overall verdict, and no
  account of crop, soil, climate, leaching fraction, drainage, and irrigation
  method except through the threshold notes.
- No adjusted SAR (pHc) and no ESP. The USSL/Wilcox/simplified-Doneen charts
  and the prototype result page are ready in `charts.py` and
  `generate_report.py` (see the "Charts and the prototype result page"
  section and its limits there).
- TDS estimated from EC is approximate (×640 / ×800) and is flagged as an
  estimate.
- The ionic balance assumes the eight ions are the major ones; NO₃⁻ and
  others are not included, so an imbalance caused by an unmeasured ion may
  appear.
- SO₄²⁻ has no suitability threshold in FAO; the model shows the usual range
  only.
- The reference samples are synthetic, for testing, not real well data.
- The comparisons, ranking, and IDW maps are prototypes on the pilot SQLite
  database and synthetic data, not integrated into the product; the
  interpolation and projection limits are in the "Prototype comparisons and
  maps" section.

## Approved decisions — 2026-12-24

Djemi approved the model's current default definitions. The detail, sources,
and approval record are in `equations-thresholds-sources.md` §3 and the
"Approval record" section (English:
[`equations-thresholds-sources.en.md`](equations-thresholds-sources.en.md)).
The alternatives that were settled are:

1. **Na%/SSP:** which definition carries the indicator's name — Wilcox (Na+K)
   with classes 20/40/60/80, or Eaton (Na only) with a 60% boundary? And is
   the alternative shown?
2. **PI:** accept the simplified 25/75 thresholds, or implement Doneen's chart
   against total concentration? And the formula without K or with it?
3. **MH:** confirm the direction <50% suitable (some papers publish the
   opposite in error), and is a middle class added?
4. **PS:** soil permeability as an input for each well/region, or one fixed
   class? (The model assumes "low" conservatively.)
5. **SO₄²⁻:** settle for the usual range 0–20 meq/L, or adopt a local
   threshold from a source Djemi names? (We could not verify a toxicity
   threshold in FAO.)
6. **Missing CO₃:** treated as zero when absent from laboratory reports, or
   remains "unavailable" so RSC and the balance cannot be computed?
7. **Irrigation method and crop:** do they enter as inputs that switch the
   Na/Cl/HCO₃ and boron thresholds, or remain text notes?
8. **EC classes for display:** USSL (0.25/0.75/2.25) or Wilcox?
