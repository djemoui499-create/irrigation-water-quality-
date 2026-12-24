# Data model for wells, samples, and seasons

Data design for the irrigation water quality assessment module, consistent
with the computational model (`irrigation_water_quality.py`) and the
definitions approved by Djemi on 2026-12-24 in
`equations-thresholds-sources.md` (English:
`equations-thresholds-sources.en.md`). The pilot implementation is in
`schema.sql` (SQLite), the import template in `sample_import_template.csv`
(English: `sample_import_template.en.csv`), and its column dictionary in
`data-dictionary.csv` (English: `data-dictionary.en.csv`).

> This is a design and a pilot schema, not an integration into Djemi's
> product, and it contains no real well data. Table and field names are in
> English, as is conventional in databases, and the explanation is in
> Arabic in the original (`data-model.md`); this file is its English
> translation.

## 1) Entities and relationships

```
regions ──< wells ──< samples ──< sample_measurements >── analytes
   │            │          │
   └── (parent) │          ├──< assessment_runs ──< indicator_results
laboratories ───┘          │          │
                           │          └── methodology_versions
```

| Entity | Table | Description |
|---|---|---|
| Region | `regions` | Geographic/administrative grouping of wells, possibly hierarchical (`parent_region_id`) |
| Well | `wells` | The water source, stable over time; repeated samples link to it |
| Laboratory | `laboratories` | The analysing body, to trace the source of each result |
| Sample | `samples` | One sampling event from a well on a date, with its source and dates |
| Measurement | `sample_measurements` | The value of one analyte in a sample (long format, see §4) |
| Analyte reference | `analytes` | The 14 analytes: 8 ions + EC + TDS + boron + 3 descriptive (pH, dissolved oxygen, piezometer) |
| Methodology version | `methodology_versions` | The version of the approved equations/thresholds and its approval date |
| Assessment run | `assessment_runs` | One computation on a sample with a methodology version and specific options |
| Indicator result | `indicator_results` | The value and classification of one of the 14 indicators in a run |

Core relationships:

- One region contains many wells, and a well belongs to at most one region
  (`region_id` may be NULL). **There is no region column in Djemi's file**,
  so all his wells are a single group by default in comparisons, rankings,
  and maps; region support remains optional for other files.
- **Repeated samples from the same well** are multiple rows in `samples`
  carrying the same `well_id` and different dates; a new well is not created
  for each sample. The well's stable identity is the unique `well_code`,
  and the sample's identity is the unique `sample_code`.
- One sample has up to 14 measurements (one row per analyte; the descriptive
  ones do not enter the suitability indicators) and multiple assessment runs
  over time/methodologies, but only **one current run**
  (`is_current = 1`, guaranteed by a partial unique index).
- Recomputation (after correcting a measurement or approving a new
  methodology) creates a new run that points to its predecessor
  (`supersedes_run_id`) and makes it non-current, **without deleting or
  modifying the historical results**.

## 2) Main fields

### Region `regions`

| Field | Type | Required | Note |
|---|---|---|---|
| `id` | INTEGER PK | Yes | Internal key |
| `region_code` | TEXT unique | Yes | Stable code from the product |
| `name_ar` / `name_other` | TEXT | Yes / No | The name in Arabic and in another language if any |
| `parent_region_id` | FK → regions | No | Region hierarchy, without self-reference |

Region boundaries/polygons are not stored in the pilot SQLite; if the product
needs them later, their place is a spatial database (e.g. PostGIS), and this
model remains valid by adding a geometry column.

### Well `wells`

| Field | Type | Required | Note |
|---|---|---|---|
| `well_code` | TEXT unique | Yes | The well's stable identity |
| `name_ar` | TEXT | No | |
| `region_id` | FK → regions | No | |
| `latitude_wgs84` / `longitude_wgs84` | REAL | No | WGS84 decimal degrees (DMS converted to them), §3 |
| `latitude_text` / `longitude_text` | TEXT | No | The coordinate as it appeared in the file (DMS or decimal) |
| `coordinate_x` / `coordinate_y` / `coordinate_system` | REAL/REAL/TEXT | No | Fallback projected coordinates as given, with their system; no map without knowing the system |
| `coordinate_accuracy_m` / `coordinate_source` | REAL / TEXT | No | Coordinate accuracy and its source |
| `soil_permeability` | low/medium/high | No | For PS classification; NULL means the "low" default is adopted at computation time, with what was actually used recorded in the run |
| `depth_m` / `status` | REAL / text | No | Well depth and status (active/inactive/unknown) |

### Sample `samples`

| Field | Type | Required | Note |
|---|---|---|---|
| `sample_code` | TEXT unique | Yes | Derived from the sample name if absent; in one-season-per-sheet mode it is derived compositely (name + season/year), so the name may repeat across seasons |
| `source_sheet` | TEXT | No | Source Excel sheet (one season per sheet) |
| `sample_name` | TEXT | No | Sample name as in the row of Djemi's file |
| `well_id` | FK → wells | Yes | Link of the sample to its well (its code is derived from the sample name if absent) |
| `sampled_at` | TEXT ISO 8601 | No | Sampling date; NULL if absent, and the season then comes from the sheet name if present |
| `analyzed_at` / `received_at` | TEXT ISO | No | Analysis and receipt dates |
| `laboratory_id` / `lab_report_no` | FK / TEXT | No | The laboratory and its report number |
| `source_type` | constrained text | Yes | lab_report / field_measurement / import / manual_entry / reference |
| `source_reference` / `source_row_ref` | TEXT | No | Reference of the original report/file and the sample's position in it |
| `import_fingerprint` | TEXT unique | No | Content fingerprint preventing importing the same sample twice |
| `season_override` / `season_year_override` | text / integer | No | Manual season override, §3 |
| `season_code` / `season_year` | generated | — | The actual season and its start year, computed automatically |

### Measurement `sample_measurements` (key: sample + analyte)

| Field | Type | Note |
|---|---|---|
| `measurement_status` | constrained text | measured / not_measured / below_detection_limit / not_reported |
| `raw_value` / `raw_value_text` / `raw_unit` | REAL/TEXT/TEXT | The value as it appeared in the report, its original text, and its original unit |
| `detection_limit` | REAL | Detection limit in `raw_unit` if known |
| `value_mg_l` | REAL | The normalised mg/L value for concentration analytes |
| `value_meq_l` | REAL | For the eight ions only, with the approved equivalent weight |
| `value_ds_m` | REAL | For EC only, at 25°C |
| `value_canonical` | REAL | For the descriptive ones: pH unitless, dissolved oxygen mg/L, piezometer depth m |
| `reference_text` | TEXT | Piezometer reference: by default "depth to water from ground surface" unless another is explicitly given |
| `measurement_temp_c` / `method_ar` | REAL/TEXT | EC measurement temperature and analysis method if stated |

The 11 computational analytes match the computational model's inputs: Ca, Mg,
Na, K, CO₃, HCO₃, Cl, SO₄, EC, TDS, boron. Added to them are 3 descriptive
measurements from the structure of Djemi's file: pH (0–14, with a warning
outside the usual descriptive range 6.5–8.4 per FAO, without a verdict),
dissolved oxygen (mg/L by default), and the piezometric level, which is
**depth to water from the ground surface in metres** (confirmed by Djemi; an
explicit reference/unit in the file overrides the default, and negative depth
is rejected). Greater depth means a lower water level. The descriptive
measurements are displayed, compared, and mapped by their values only and do
not enter the 14 suitability indicators. **Boron is not measured by Djemi**,
so its indicator always shows "unavailable — not measured", never zero and
never blocking the other calculations; and TDS is optional, its absence an
explicit state, not zero. Djemi's conductivity is in **µS/cm** and dissolved
oxygen in **mg/L**, confirmed. The view `v_sample_inputs_wide` reshapes the
measurements into columns `ca_mg_l … ec_ds_m … boron_mg_l` with the same
names the calculator accepts, so its row feeds directly into
`assess_irrigation_water`.

### Assessment run and its results

`assessment_runs` stores with each computation: the methodology version, the
computation date, the calculator code version, the soil permeability actually
used, whether the CO₃-as-zero assumption was enabled (`assume_co3_zero`) and
whether it was actually applied (`co3_assumed_zero`), a snapshot of the
inputs (`input_snapshot_json` and its fingerprint), the ionic balance
results, the USSL class, the FAO permeability restriction, and the warnings
as issued. Any historical result thus remains interpretable and reproducible
even after the thresholds change.

`indicator_results` is one row per each of the 14 indicators (`na, sar,
na_percent_ssp, rsc, kelly_ratio, pi, mh, ps, ec, tds, cl, hco3, so4,
boron`) with its **unrounded** value (rounding is for display only), its
unit, its classification code and Arabic text, its note, an alternative value
where one exists (SSP in the Eaton form, PI with K), and the `is_estimated`
flag (for TDS estimated from EC). An unavailable indicator has a NULL value
and classification `unavailable`, guaranteed by a CHECK constraint.

The current methodology version seeded in the schema is `iqw-2026-12-24-v1`
(Djemi's approval of the default definitions). Any future change to a
definition or threshold creates a new version and does not touch previous
versions or their results.

## 3) Season and coordinates

**Season.** In Djemi's file **each season is on a separate Excel sheet**, so
the season and year are derived from the sheet name in Arabic, French, and
English (`sheet_seasons.py`: "صيف 2026" [Summer 2026], "شتاء 2026" [Winter
2026], "Été 2026", "Hiver 2026-2027" by start year, "Campagne été 2026",
"Summer/Winter 2026") and stored in `season_override`/`season_year_override`
together with `source_sheet`. Known data-dictionary/instructions sheets are
excluded by name, a sheet with no season word or with both season words is
rejected and its season is not guessed, and a missing year is filled only by
an explicit default year at upload. The same sample name on two season sheets
is the same well in two seasons, its composite identity being name +
season/year. And the rule for deriving from the sampling month when there is
no season sheet:

- **Summer** (`summer`): May to October, and `season_year` is the sample's
  year.
- **Winter** (`winter`): November to April, and `season_year` is the winter's
  start year; so a January 2027 sample belongs to winter 2026, not 2027.

The month rule is a practical assumption for files without season sheets (the
actual sampling-campaign months may differ). A manual override is possible
for each sample with `season_override` together with `season_year_override`,
in which case it takes precedence over the derivation, and the derived values
remain stored in `derived_season`/`derived_season_year` for auditing. The
actual fields `season_code`/`season_year` are generated columns, so they
cannot contradict the date or the override.

**Coordinates.** Djemi's well coordinates are longitudes and latitudes **in
degrees, minutes, and seconds (DMS)** such as `36°45'30"N` and `3°10'15"E`:
they are parsed (`coordinates.py`, the symbols ′ ″, spaces, separators,
decimal minutes, directions N/S/E/W and O, and شمال/جنوب/شرق/غرب
[north/south/east/west], and a negative sign) and converted to WGS84 decimal
degrees for mapping and computation, and the **original text** is stored in
`latitude_text`/`longitude_text`. Minutes and seconds <60 and the latitude
±90 and longitude ±180 bounds are checked, and the ambiguous/contradictory
is rejected. Decimal degrees are accepted in the same two columns. Projected
X/Y is fallback support: stored as given with the textual
`coordinate_system`, not treated as degrees, and no IDW map is drawn without
knowing the projection system (UTM/Lambert is not assumed). An explicit NULL
absence means "unavailable" and excludes the well from maps without excluding
it from calculations. IDW distances are computed after projecting the degrees
to a local metric system, not in degrees directly.

## 4) "Not measured" versus zero, and raw and normalised values

A strict distinction between three states that are never conflated:

| State | Representation | Effect on computation |
|---|---|---|
| Measured and zero | `measured` with value 0 (e.g. CO₃ = 0) | Enters the computation as zero |
| Not measured / not reported | `not_measured` / `not_reported` with NULL values | Indicators depending on it are "unavailable" |
| Below the detection limit | `below_detection_limit` with `raw_value_text` such as `<0.10` and the detection limit if known | No normalised value is used; treated as unavailable until another decision is approved |

CHECK constraints in the schema enforce this distinction: a measured value
has a raw value, a unit, and a normalised value, and an unmeasured one has no
values at all. At import, an explicit measurement row is preferably created
for each of the 11 analytes even if `not_measured`, so that "was not
measured" is distinguished from "was forgotten in the import". The complete
absence of an analyte row is also interpreted as not measured.

**Raw and normalised together:** the value as given (`raw_value` + `raw_unit`
+ the original text) is stored alongside the normalised one (`value_mg_l` and
`value_meq_l` for ions, `value_ds_m` for EC). The conversions: mg/L ÷
equivalent weight = meq/L with the approved weights in the equations table,
and EC from µS/cm divided by 1000 to reach dS/m. If a value arrives in meq/L
in the first place, it is stored raw as is and mg/L is derived by multiplying
by the equivalent weight. TDS estimated from EC is never written as a
measurement; its place is the indicator result with `is_estimated = 1`.

## 5) Input validation rules

Enforced in the database where possible (CHECK/FK/unique indexes), and in the
import/application layer where logic is needed:

1. **Negatives are rejected** in concentrations and values (CHECK
   constraints), except the piezometric level, which may be negative for an
   absolute level and is stored as given, and pH is constrained to 0–14.
2. **Zero denominators** (e.g. Ca+Mg = 0) do not prevent storing the sample;
   the indicators depending on them are issued as "unavailable" with a
   warning, as in the calculator.
3. **Ionic balance is a warning, not a deletion:** an error exceeding ±5% is
   stored in the run with status `warning` together with the warning, and the
   sample and its results remain; review is a human decision, and an
   unmeasured ion such as NO₃⁻ may explain it.
4. **Possible duplication:** `sample_code` is unique, the import fingerprint
   is unique, and a unique index prevents repeating the same (well + sampling
   date + laboratory + report number). Duplication without a report number
   (the same well and date) is flagged by an alert query at import and is not
   rejected automatically, as it may be an intentional duplicate sample for
   quality control.
5. **Dates** in valid ISO format (CHECK), and a warning is given if the
   analysis date precedes the sampling date.
6. **Units** from a restricted list for each analyte (the data dictionary);
   an unknown unit stops the import and is not guessed. When unit columns are
   absent, explicitly chosen defaults are used (major elements mg/L or meq/L,
   conductivity µS/cm or dS/m or mS/cm) and appear in the Arabic/French/
   English header-mapping table, and conflicting headers reject the file.
7. **Missing CO₃** remains unavailable by default per the approval; treating
   it as zero is an explicit option for each run, recorded in it, and does
   not change the stored measurement.

## 6) Example queries

These use the ready-made views in the schema. The examples are on SQLite.

### Comparing a well between two seasons (latest sample in each season of a season year)

```sql
WITH latest AS (
  SELECT *, ROW_NUMBER() OVER (
           PARTITION BY well_id, season_code
           ORDER BY sampled_at DESC) AS rn
  FROM v_current_indicator_results
  WHERE well_code = 'EX-WELL-001' AND season_year = 2026
)
SELECT indicator_code, unit,
       MAX(CASE WHEN season_code='winter' THEN value END) AS winter_value,
       MAX(CASE WHEN season_code='summer' THEN value END) AS summer_value
FROM latest WHERE rn = 1
GROUP BY indicator_code, unit;
```

Note: choosing the "latest sample" is an analytical decision; its alternative
is the mean of the season's samples, and the choice must be named in any
report. Note also that winter 2026 extends to April 2027 by the
season-start-year definition.

### Ranking a region's wells for an indicator in a season

```sql
WITH latest_per_well AS (
  SELECT *, ROW_NUMBER() OVER (
           PARTITION BY well_id ORDER BY sampled_at DESC) AS rn
  FROM v_current_indicator_results
  WHERE region_code = 'EX-REGION'
    AND indicator_code = 'sar'
    AND season_code = 'summer' AND season_year = 2026
    AND value IS NOT NULL
)
SELECT well_code, well_name_ar, sampled_at, value, unit, classification_ar
FROM latest_per_well WHERE rn = 1
ORDER BY value DESC;
```

### IDW map data for an indicator and a season

```sql
WITH latest_per_well AS (
  SELECT *, ROW_NUMBER() OVER (
           PARTITION BY well_id ORDER BY sampled_at DESC) AS rn
  FROM v_current_indicator_results
  WHERE indicator_code = 'ec'
    AND season_code = 'summer' AND season_year = 2026
    AND value IS NOT NULL
    AND latitude_wgs84 IS NOT NULL AND longitude_wgs84 IS NOT NULL
)
SELECT well_code, latitude_wgs84, longitude_wgs84, value, unit, sampled_at
FROM latest_per_well WHERE rn = 1;
```

One value per well (the latest here) so that the same point is not repeated in
the interpolation. Before IDW: project the coordinates to a metric system,
check the number of points and their distribution, and warn the user when
they are few or clustered, as the mapping task in the plan states.

## 6.1) Seasonal comparison with unmatched wells

Djemi confirmed that the two seasons' wells are not identical: wells sampled
in the first season and not in the second and vice versa, with different
sample counts, and directed explicitly that the comparison be built on all
wells since it is a single region. The comparison in
`analysis.compare_seasons` is therefore **primary over all wells of each
season** (`rows`/`descriptive_rows`): a summary of each season with its
sample and well counts and their names, each season's mean over all its wells
that have a value for the measurement (one value per well after explicit
aggregation), and the difference and percentage change for each indicator,
descriptive measurement, and piezometer depth, with the numbers of wells and
samples used and total for each season and measurement, to describe the state
of the region as sampled in each season. Followed by a **paired supplementary
check** (`paired_rows`/`paired_descriptive_rows`) on the common wells that
have its value in both seasons together (`n_paired_wells`) and the
differences of each common well (`common_wells`), to describe the change of
the same wells. The two single-season well lists
(`only_a_wells`/`only_b_wells`) with their names and results: included in
their season's primary mean and outside the supplementary check's means and
differences. A notice is shown that the differing well set may affect the
all-wells mean even within a single region. Each season's maps use that
season's wells as they are, with their count, and a notice that the differing
well set affects comparing the two maps.

## 7) What Djemi confirmed and what remains unknown

Confirmed by him: the rows are sample names, and the columns are the well
coordinates (DMS), the piezometer, the physical factors, and the major
elements, and all the data are available; the piezometer is **depth to water
from the ground surface in metres**; all the major elements are present and
include CO3 and HCO3 separately in **mg/L**; **each season is on a separate
Excel sheet**; conductivity is **µS/cm** and dissolved oxygen **mg/L**;
**boron is not measured**; there is **no region column**; and **the two
seasons' wells are not identical and the sample counts differ**, and he
directed that the comparison be built on all wells since it is a single
region, with a supplementary check on the common ones (§6.1). What remains,
precisely:

1. Is soil permeability known for each well, or does the "low" default remain
   for PS classification?
2. The literal headers in his actual file, to verify the mapping against them
   directly when he uploads it.
