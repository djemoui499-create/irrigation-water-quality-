# Irrigation Water Quality Assessment Platform

**English** | [العربية](README.ar.md) | [Detailed English documentation](README.en.md)

A bilingual (Arabic/English) web platform that assesses irrigation water
quality from an uploaded Excel or CSV file. Upload a workbook — one season
per sheet — and the platform validates the data, computes 14 irrigation
water quality indicators, classifies each one, and produces a detailed
report with charts, seasonal comparisons, IDW maps, and downloadable
PDF, HTML, Excel, and CSV results.

The core runs on the **Python standard library only** (Python 3.10+).
PDF export optionally uses WeasyPrint (recommended), Chromium,
wkhtmltopdf, or LibreOffice when available.

> **Status: prototype.** There is no user authentication yet, so do not
> expose the platform publicly before adding authentication and HTTPS.
> All bundled example data is synthetic and clearly labelled; it is not
> real well data.

## Features

- **Excel/CSV upload** (`.xlsx` read/written with the standard library),
  with Arabic, French, or English headers matched automatically and a
  header-mapping table shown in the report.
- **One season per sheet**: season and year are derived from sheet names
  in Arabic, French, or English (e.g. `Summer 2026`, `Été 2026`,
  `صيف 2026`). The same sample name on two season sheets is the same
  well in two seasons.
- **Atomic validation**: any error rejects the whole file with a
  sheet/row/column error report; nothing is partially imported.
- **14 indicators**: Na⁺, SAR, Na%/SSP, RSC, Kelly's Ratio, PI, MH, PS,
  EC, TDS, Cl⁻, HCO₃⁻, SO₄²⁻, and boron — each classified separately,
  plus the USSL class, the FAO permeability restriction, and an
  ionic-balance check. Equations, thresholds, and sources are documented
  in [`equations-thresholds-sources.en.md`](equations-thresholds-sources.en.md).
- **Physical measurements**: depth to water from the ground surface
  (piezometer, metres), pH, dissolved oxygen, TDS, and electrical
  conductivity, reported descriptively alongside the indicators.
- **Coordinates** as decimal degrees or degrees/minutes/seconds (DMS,
  e.g. `36°45'30"N`), converted for mapping with the original text kept.
- **Charts and maps**: USSL, Wilcox, and Doneen (approved simplification)
  SVG charts, well ranking, and per-season IDW spatial maps with explicit
  warnings when points are few, clustered, or widely spread.
- **Seasonal comparison** primarily over all wells of each season, with a
  supplementary paired check on the wells common to both seasons, so a
  change in the sampled well set is not confused with a change in the
  wells themselves.
- **Bilingual interface and reports** (Arabic RTL / English LTR) with a
  language switcher; calculations and thresholds are identical in both.
- **Downloads**: detailed report as PDF, HTML, Excel, and CSV.

## Quick start

```bash
git clone <your-repository-url>
cd irrigation-water-quality-github
python3 platform_app.py
# Open http://localhost:8000/  (Arabic) or http://localhost:8000/?lang=en
```

Use another port/host with environment variables:

```bash
HOST=0.0.0.0 PORT=9000 python3 platform_app.py
```

Download an import template from the home page, or use the bundled
[`sample_import_template.en.xlsx`](sample_import_template.en.xlsx) /
[`sample_import_template.xlsx`](sample_import_template.xlsx): example
Summer/Winter sheets with illustrative rows, DMS coordinates, depth to
water in metres, and major elements in mg/L.

## PDF export

PDF generation needs one external converter plus an Arabic font. The
recommended setup is WeasyPrint:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-pdf.txt
python3 platform_app.py
```

On Debian/Ubuntu, WeasyPrint also needs system libraries
(`libpango-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz0b`,
`libfontconfig1`, `libcairo2`) and an Arabic font such as
`fonts-noto-core`. Without any converter, the platform still works and
offers print-from-browser as a fallback. Force a converter with
`IQW_PDF_CONVERTER=weasyprint|chromium|wkhtmltopdf|libreoffice`.

## Docker

```bash
docker build -t irrigation-water-quality .
docker run --rm -p 8000:8000 irrigation-water-quality
# Open http://localhost:8000/
```

The image includes WeasyPrint and Arabic fonts for PDF export.

## Tests

```bash
python3 -m unittest discover -p 'test_*.py'
```

116 tests cover the calculator, import validation, Excel I/O, charts,
analysis and IDW, multi-sheet seasons, unpaired seasonal wells, the web
platform over HTTP, PDF export, the bilingual interface, and the optional
Supabase connector (HTTP-mocked). GitHub
Actions runs them on every push and pull request
([`.github/workflows/tests.yml`](.github/workflows/tests.yml)).

## Documentation

- [`README.en.md`](README.en.md) — full English documentation
- [`README.ar.md`](README.ar.md) — full Arabic documentation
- [`equations-thresholds-sources.en.md`](equations-thresholds-sources.en.md) —
  equations, thresholds, sources, and the approval record
- [`data-model.en.md`](data-model.en.md) — wells/samples/seasons data model
- `sample_import_template.en.xlsx` / `.csv` and `data-dictionary.en.csv` —
  English import template and column dictionary (Arabic counterparts
  alongside)
- `report-prototype.en.html` and `analysis-prototype.en.html` — generated
  example reports from synthetic data

## Supabase (optional persistence)

Supabase provides PostgreSQL, Auth, Storage, and RLS; it does not host
this Python application, which runs on a container host/VPS from the
Dockerfile and connects server-side. The [`supabase/`](supabase/) folder
holds CLI migrations converting the schema to PostgreSQL with per-user
RLS, private `uploads`/`reports` Storage buckets, and a reference-only
seed. Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (server only —
never in a browser or this repository), and `SUPABASE_OWNER_ID` in the
application host's environment (see [`.env.example`](.env.example)) and
each successful upload also saves its summary and results to
`assessment_batches`. Without them the platform works locally as before,
and a saving failure warns in the report without failing it.

## Limitations, stated plainly

- **No in-app authentication yet.** Each upload is an independent,
  temporary operation; optional Supabase saving is single-owner via the
  server key. Add authentication, HTTPS, and rate limits before any
  public deployment, and never upload sensitive real data to a public
  repository or an unauthenticated deployment.
- Classifications are restrictions on use, not an absolute suitability
  verdict: actual suitability depends on crop, soil, climate, and
  irrigation management. The platform issues no single overall verdict.
- Boron is not measured in the owner's current data and is reported as
  unavailable, never as zero. Sulfate has no FAO toxicity threshold and
  is shown against its usual range only.
- IDW map values between wells are estimates, not measurements, and
  ignore geology, flow direction, and well depth.
- Soil permeability for PS classification defaults to "low" unless known.

## Licence

No licence has been chosen yet. The repository owner should choose and
add a licence before public release; until then, all rights are reserved
by default.
