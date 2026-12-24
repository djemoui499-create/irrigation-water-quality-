# Approved table — equations, thresholds, and sources for irrigation water quality indicators

> **Status: approved by Djemi on 2026-12-24**, by approving the current
> default definitions in the accompanying computational model as documented
> in the "Approval record" section at the end of this file. The points where
> sources differ are still documented below with the phrase "decision
> requiring Djemi's approval" as a record of the alternatives that the
> approval settled, not as pending decisions.

The 14 indicators: Na⁺, SAR, Na%/SSP, RSC, Kelly's Ratio, PI, MH, PS,
EC, TDS, Cl⁻, HCO₃⁻, SO₄²⁻, boron.

The primary source for the salinity, permeability, and specific-ion-toxicity
thresholds is Ayers & Westcot (1985), *Water Quality for Agriculture*,
FAO Irrigation and Drainage Paper 29 Rev. 1, Table 1
(guidelines for interpretations of water quality for irrigation) and Table 2
(usual ranges):
<https://www.fao.org/4/T0234E/T0234E01.htm#tab1>

A methodological caution from FAO itself: the thresholds are "restrictions
on use" (none / slight to moderate / severe), not an absolute verdict on
suitability; actual suitability depends on the crop, soil, climate,
irrigation method, and management (leaching and drainage). The model
therefore issues no single overall verdict, but a classification for each
indicator separately.

## 1) Conversions and general conventions

### Converting mg/L to meq/L

`meq/L = mg/L ÷ equivalent weight (mg/meq)`, where the equivalent weight =
molar mass ÷ |charge|.
FAO defines meq/L with this same formula in Table 2 (link above).

| Ion | Molar mass (g/mol) | Charge | Equivalent weight (mg/meq) | Conversion factor (× mg/L) |
|---|---|---|---|---|
| Ca²⁺ | 40.08 | 2 | 20.04 | 0.04990 |
| Mg²⁺ | 24.31 | 2 | 12.15 | 0.08230 |
| Na⁺ | 22.99 | 1 | 22.99 | 0.04350 |
| K⁺ | 39.10 | 1 | 39.10 | 0.02558 |
| CO₃²⁻ | 60.01 | 2 | 30.00 | 0.03333 |
| HCO₃⁻ | 61.02 | 1 | 61.02 | 0.01639 |
| Cl⁻ | 35.45 | 1 | 35.45 | 0.02821 |
| SO₄²⁻ | 96.06 | 2 | 48.03 | 0.02082 |

Note: the exact equivalent weight of Mg is 12.1525; the model uses the
common 12.15, and the relative difference of about 0.02% has no practical
effect on classification.

### EC conversion

- EC is measured at 25°C and expressed in dS/m, numerically equal to mS/cm
  and mmho/cm, and 1 dS/m = 1000 µS/cm (FAO, Table 1, footnote 2).
- Estimating TDS from EC is approximate and depends on the salt composition:
  `TDS (mg/L) ≈ EC (dS/m) × 640` when EC < 5, and `× 800` at higher EC.
  Source: USDA NRCS, a summary of the Ayers & Westcot guidelines with a
  conversion appendix:
  <https://www.nrcs.usda.gov/plantmaterials/mtpmctn7580.pdf>
  The model flags estimated TDS with `estimated_from_ec` and does not
  present it as a measurement.

### Missing and boundary values

- **Unmeasured boron = unavailable, not zero.** The same applies to any
  missing major ion.
- **Unmeasured CO₃²⁻ = unavailable** in the model by default, so RSC and
  the ionic balance cannot be computed. Many laboratories do not report CO₃
  at low pH because it is close to zero, but treating it as zero must be an
  explicit decision (`--assume-co3-zero`). **Decision requiring Djemi's
  approval:** do the project's laboratories accept this assumption, or must
  CO₃ always be reported (even as "not detected")?
- **Zero denominators** (e.g. Ca+Mg=0): the indicator is undefined and is
  shown as "unavailable" with a warning, not as an infinite value.
- **Negative values** are rejected as input errors.
- **Rounding:** unrounded values are kept internally and used for
  classification; rounding is for display only. Class boundaries in the
  model: the lower bound falls in the more severe class when equal to an
  FAO threshold (e.g. EC=0.7 is slight to moderate, and EC=3.0 is still
  slight to moderate, with severe being >3.0), matching the table's wording
  "<0.7 / 0.7–3.0 / >3.0".

### Ionic balance (analysis quality check)

`Balance error % = 100 × (Σcations − Σanions) ÷ (Σcations + Σanions)`
in meq/L, where the cations are Ca+Mg+Na+K and the anions are
CO₃+HCO₃+Cl+SO₄.
A warning is issued when it exceeds ±5%. Explanation and a worked example:
<https://books.gw-project.org/basic-hydrogeology-an-introduction-to-the-fundamentals-of-groundwater-science/chapter/solution-exercise-22/>

Cautions: an alternative formula exists with a denominator equal to half the
one above, which doubles the percentage; the model uses the formula stated
here and documents it. Also, the absence of unmeasured ions (e.g. NO₃⁻) may
explain an apparent imbalance, so the warning is an invitation to review,
not an automatic rejection.

## 2) Table of the 14 indicators

All concentrations in the equations are in **meq/L** unless stated otherwise.

| # | Indicator | Equation | Unit | Proposed classification thresholds/classes | Source |
|---|---|---|---|---|---|
| 1 | Na⁺ | Concentration converted from mg/L | meq/L | Sprinkler irrigation: <3 no restriction, >3 restriction (FAO does not distinguish slight from severe here). For surface irrigation, sodium is assessed by SAR, not by its concentration alone | FAO Table 1 |
| 2 | SAR | `Na ÷ √((Ca+Mg)/2)` | (meq/L)^0.5 | Sodium toxicity (surface irrigation, FAO): <3 none, 3–9 slight to moderate, >9 severe. Additional USSL classification: S1 <10, S2 10–18, S3 18–26, S4 >26 | FAO Table 1; USSL/Richards (1954) via a compiled table: <https://pmc.ncbi.nlm.nih.gov/articles/PMC9838399/table/Tab1/> |
| 3 | Na% / SSP | Proposed primary: `(Na+K) ÷ (Ca+Mg+Na+K) × 100` | % | Wilcox: <20 excellent, 20–40 good, 40–60 permissible, 60–80 doubtful, >80 unsuitable | Wilcox (1955) via the compiled table above |
| 4 | RSC | `(CO₃+HCO₃) − (Ca+Mg)` | meq/L | <1.25 safe, 1.25–2.5 marginal/doubtful, >2.5 unsuitable | Eaton (1950), as circulated in the compiled tables above |
| 5 | Kelly's Ratio (KR) | `Na ÷ (Ca+Mg)` | dimensionless | <1 suitable, =1 borderline, >1 unsuitable | Kelly/Kelley (1940; sometimes attributed to 1963) via: <https://link.springer.com/article/10.1007/s44274-026-00597-4/tables/7> |
| 6 | PI | `(Na + √HCO₃) ÷ (Ca+Mg+Na) × 100` | % | Common simplification: >75 Class I suitable, 25–75 Class II good to marginal, <25 Class III unsuitable | Doneen (1964); equation and classes via: <https://link.springer.com/article/10.1007/s11356-023-30488-7> |
| 7 | MH | `Mg ÷ (Ca+Mg) × 100` | % | <50 suitable, =50 borderline, >50 harmful/unsuitable | Szabolcs & Darab (1964) / Paliwal (1972) via the Springer table above |
| 8 | PS | `Cl + ½·SO₄` | meq/L | By soil permeability — low: <3 excellent to good, 3–5 good to injurious, >5 injurious to unsatisfactory; medium: 5/10; high: 7/15 with the same boundaries | Doneen (1961) via: <https://ijeab.com/upload_document/issue_files/22%20IJEAB-JAN-2017-4-Geochemical%20Processes%20and%20Assessment%20of%20Water%20Quality%20for.pdf> |
| 9 | EC | Direct measurement at 25°C | dS/m | Salinity (FAO): <0.7 none, 0.7–3.0 slight to moderate, >3.0 severe. Additional USSL: C1 <0.25, C2 0.25–0.75, C3 0.75–2.25, C4 >2.25 | FAO Table 1; USSL via the compiled table |
| 10 | TDS | Measurement, or estimate from EC as in §1 | mg/L | Salinity (FAO): <450 none, 450–2000 slight to moderate, >2000 severe | FAO Table 1 |
| 11 | Cl⁻ | Converted concentration | meq/L | Chloride toxicity, surface irrigation (FAO): <4 none, 4–10 slight to moderate, >10 severe. Sprinkler irrigation: the threshold is 3 | FAO Table 1 |
| 12 | HCO₃⁻ | Converted concentration | meq/L | Overhead sprinkler only (FAO): <1.5 none, 1.5–8.5 slight to moderate, >8.5 severe. Not a general threshold for surface irrigation | FAO Table 1 |
| 13 | SO₄²⁻ | Converted concentration | meq/L | **No restriction/toxicity threshold in FAO Table 1.** The usual range in irrigation water is 0–20 meq/L (Table 2); the model shows only "within/above the usual range" with no suitability verdict | FAO Table 2 |
| 14 | Boron | Direct measurement | mg/L | Boron toxicity (FAO): <0.7 none, 0.7–3.0 slight to moderate, >3.0 severe; tolerance varies greatly by crop | FAO Table 1 |

### Two additional composite assessments in the model

- **USSL class** (e.g. C3S1) from EC and SAR together using the table
  boundaries above. Note: some secondary sources extend C3 to 2.5 dS/m or
  use different EC classes (Wilcox: excellent <0.25, good 0.25–0.75,
  permissible 0.75–2.0, doubtful 2.0–3.0, unsuitable >3.0). The model uses
  the USSL boundaries 0.25/0.75/2.25. **Decision requiring Djemi's
  approval** if he wants the Wilcox classes for display.
- **FAO permeability restriction** from SAR and EC together (FAO Table 1):
  SAR bands 0–3, 3–6, 6–12, 12–20, 20–40 correspond to the EC thresholds
  at which slight and severe restriction begin: (0.7, 0.2), (1.2, 0.3),
  (1.9, 0.5), (2.9, 1.3), (5.0, 2.9) dS/m. This matters more than SAR alone
  for assessing permeability, since very dilute water can harm permeability
  despite a low SAR.

## 3) Discrepancies and pending decisions

### 3.1 Na% versus SSP — decision requiring Djemi's approval

The literature sometimes uses the two names with interchangeable definitions:

- **Na% (Wilcox):** `(Na+K)/(Ca+Mg+Na+K)×100` with classes 20/40/60/80.
- **SSP (Eaton):** `Na/(Ca+Mg+Na+K)×100` (without K in the numerator),
  safe <60% and unsafe >60%.
- Other sources call the (Na+K) formula itself SSP, or drop K from the
  denominator as well.

The model computes both: the primary is Na% in the Wilcox form with its
classes, and the alternative is `alternative_ssp_eaton_percent`.
**Approval required:** which definition carries the indicator's name in the
product, and is the alternative shown to the user or kept internal?
An example of the discrepancy in a single source combining both definitions:
<https://journalijecc.com/index.php/IJECC/article/download/5148/11005>
and the (Na+K) formula named SSP in:
<https://jwld.pl/files/2023-03-JWLD-21.pdf>

### 3.2 PI — decision requiring Djemi's approval

- Doneen's primary formula is without K; some sources add K to the numerator
  and denominator: `(Na+K+√HCO₃)/(Ca+Mg+Na+K)×100`, e.g.:
  <https://www.srcest.org.ly/journal/index.php/ljest/article/download/134/257/503>
  The model computes it as an alternative value when K is available.
- More importantly: Doneen's original classification is a **chart** that
  reads PI against the total ion concentration, and its classes mean a
  percentage of maximum permeability; reducing it to the 25/75 thresholds
  alone is a common simplification but loses the total-concentration
  dimension, and can give PI above 100% in dilute alkaline waters.
  **Approval required:** accept the simplification for now, or implement
  Doneen's full chart at the charting stage?

### 3.3 MH — decision requiring Djemi's approval (documenting a circulating error)

The prevailing direction: MH <50% suitable and >50% harmful. But some papers
publish the opposite (>50 suitable), which appears to be a repeated copying
error, e.g.:
<https://link.springer.com/article/10.1007/s13201-022-01760-x>
versus the prevailing formulation in:
<https://www.frontiersin.org/journals/ecology-and-evolution/articles/10.3389/fevo.2023.1201748/full>
The model applies the prevailing direction. **Approval required:** confirm
this direction, and decide whether a middle class is added (e.g. 50–60
marginal) or a single boundary remains.

### 3.4 PS — decision requiring Djemi's approval

Doneen's original thresholds are conditional on soil permeability (low 3/5,
medium 5/10, high 7/15), but many studies apply 3/5 to everyone without
mentioning the soil, and some use 5/10. The model takes permeability as an
input and assumes "low" conservatively. **Approval required:** is soil
permeability asked for each well/region in the product, or is a single class
fixed?

### 3.5 SO₄²⁻ — a threshold we could not verify

We found no restriction threshold for sulfate in FAO 29; only a usual range
of 0–20 meq/L exists, confirmed by the USDA summary of the FAO guidelines in
its table of usual measurements:
<https://irrigationtoolbox.com/NEH/Part652_NationalIrrigationGuide/ch13.pdf>
The effect of sulfate already enters through EC/TDS and PS. **Decision
requiring Djemi's approval:** settle for showing "within/above the usual
range", or adopt a local/crop threshold from another source that he names.

### 3.6 Smaller decisions

- **Na⁺ and Cl⁻ for sprinkler versus surface:** the model shows the surface
  thresholds as the basis and mentions the sprinkler threshold (3 meq/L) in
  the note. Does the product need an "irrigation method" input that switches
  the thresholds?
- **HCO₃⁻:** the FAO threshold is for overhead sprinkler only; showing it
  for surface-irrigation samples may be misunderstood. Should it be hidden
  or labelled more clearly in the interface?
- **Boron:** the FAO thresholds are general; crop tolerance tables (FAO
  Table 16) are more precise. Should they be linked to the crop later?
- **Negative RSC:** shown as is (excess Ca+Mg) and classified as safe; it is
  not set to zero.

## 4) Limits of this table

- No overall suitability verdict, and no account yet of crop, soil, climate,
  leaching fraction, and drainage; that is a later interpretation layer.
- No adjusted SAR (adjusted SAR / pHc) and no estimated ESP in this package.
- The classical thresholds (Wilcox/Eaton/Kelly/Doneen) are old and
  simplified; they are shown as screening indicators, and FAO is the
  stronger reference where available.

## Approval record — 2026-12-24

Djemi approved the current default definitions in the computational model,
namely:

1. **Na%/SSP:** the Wilcox (Na+K) definition with classes 20/40/60/80 is the
   primary, and the Eaton definition (Na only, 60% boundary) is shown as an
   alternative.
2. **PI:** Doneen's formula without K, with the simplified 25/75 thresholds,
   and the formula with K is shown as an alternative.
3. **MH:** <50% suitable, =50% borderline, >50% unsuitable.
4. **PS:** soil permeability is a changeable input, with "low" as the
   conservative default.
5. **SO₄²⁻:** settle for the usual range 0–20 meq/L with no suitability
   verdict, because no documented toxicity threshold exists in FAO.
6. **Missing CO₃:** remains "unavailable" and is not treated as zero except
   by an explicit option (`--assume-co3-zero`).
7. **Irrigation method and crop:** text notes at this stage, not inputs that
   switch the thresholds.
8. **EC classes for display:** the USSL classes (0.25/0.75/2.25 dS/m).

Any later change to these choices is documented here with its date and reason.
