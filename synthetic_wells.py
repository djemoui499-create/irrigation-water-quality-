#!/usr/bin/env python3
"""بيانات آبار اصطناعية للتجربة فقط — ليست بيانات حقيقية إطلاقًا.

يبني قاعدة SQLite تجريبية بمنطقتين اصطناعيتين و12 بئرًا اصطناعيًا
وموسمين (صيف 2026 وشتاء 2026 الممتد إلى كانون الثاني 2027)، عبر
أداة الاستيراد نفسها (`import_samples.py`) حتى تمر البيانات بالتحقق
والحاسبة المعتمدة كما تمر البيانات الحقيقية. كل الرموز تبدأ بـ SYN-
والأسماء والملاحظات تنص على أنها اصطناعية، حتى لا تُخلط ببيانات
Djemi الحقيقية عند أي عرض أو مشاركة.

التراكيب مولّدة بقيم meq/L متوازنة أيونيًا تقريبًا ثم حُوّلت إلى
mg/L، مع تدرج ملوحة مكاني مقصود لاختبار الخرائط، وبئر بلا إحداثيات،
وعينة بلا بورون، وعينة بلا CO3، وبئرين بعينتين صيفيتين لاختبار
«أحدث عينة» مقابل «المتوسط» وعدد العينات.
"""

from __future__ import annotations

import argparse
import csv
import tempfile
from pathlib import Path
from typing import Any, Optional

from import_samples import TEMPLATE_COLUMNS, import_file
from irrigation_water_quality import EQUIVALENT_WEIGHT_MG_PER_MEQ

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_DB = SCRIPT_DIR / "synthetic_wells_demo.db"

# (رمز البئر، رمز المنطقة، خط العرض، خط الطول، كاتيونات الصيف meq/L
#  (Ca, Mg, Na, K)، HCO3، Cl، البورون mg/L، معامل شتاء/صيف للتراكيز)
# SO4 يُشتق لموازنة الأنيونات مع الكاتيونات، وEC ≈ مجموع الكاتيونات/10.
_WELLS: list[dict[str, Any]] = [
    # منطقة اصطناعية شمالية: ملوحة تزداد شرقًا
    {"code": "SYN-N01", "region": "SYN-NORTH", "lat": 36.78, "lon": 3.02,
     "cations": (2.0, 1.0, 1.6, 0.1), "hco3": 2.2, "cl": 1.5, "boron": 0.4,
     "winter_factor": 0.85},
    {"code": "SYN-N02", "region": "SYN-NORTH", "lat": 36.79, "lon": 3.09,
     "cations": (2.4, 1.3, 3.2, 0.1), "hco3": 2.4, "cl": 2.8, "boron": 0.6,
     "winter_factor": 0.9},
    {"code": "SYN-N03", "region": "SYN-NORTH", "lat": 36.77, "lon": 3.16,
     "cations": (3.0, 1.8, 7.0, 0.2), "hco3": 2.6, "cl": 6.0, "boron": 0.9,
     "winter_factor": 0.8},
    {"code": "SYN-N04", "region": "SYN-NORTH", "lat": 36.71, "lon": 3.03,
     "cations": (1.8, 0.9, 2.2, 0.1), "hco3": 2.0, "cl": 1.8, "boron": 0.5,
     "winter_factor": 1.05},
    {"code": "SYN-N05", "region": "SYN-NORTH", "lat": 36.70, "lon": 3.10,
     "cations": (2.6, 1.6, 5.0, 0.1), "hco3": 2.8, "cl": 4.2, "boron": 1.1,
     "winter_factor": 0.88},
    {"code": "SYN-N06", "region": "SYN-NORTH", "lat": 36.69, "lon": 3.17,
     "cations": (3.4, 2.2, 10.0, 0.2), "hco3": 3.0, "cl": 9.0, "boron": 1.6,
     "winter_factor": 0.82},
    # بئر بلا إحداثيات: يدخل الجداول ويُستبعد من الخريطة بسبب مُبلَّغ
    {"code": "SYN-N07", "region": "SYN-NORTH", "lat": None, "lon": None,
     "cations": (2.2, 1.1, 2.8, 0.1), "hco3": 2.3, "cl": 2.4, "boron": 0.7,
     "winter_factor": 0.92},
    # منطقة اصطناعية جنوبية: أملح عمومًا
    {"code": "SYN-S01", "region": "SYN-SOUTH", "lat": 35.98, "lon": 2.72,
     "cations": (2.8, 1.5, 4.5, 0.1), "hco3": 2.5, "cl": 4.0, "boron": 0.8,
     "winter_factor": 0.9},
    {"code": "SYN-S02", "region": "SYN-SOUTH", "lat": 35.97, "lon": 2.80,
     "cations": (3.2, 2.0, 8.0, 0.2), "hco3": 2.7, "cl": 7.5, "boron": 1.3,
     "winter_factor": 0.85},
    {"code": "SYN-S03", "region": "SYN-SOUTH", "lat": 35.95, "lon": 2.88,
     "cations": (3.8, 2.6, 14.0, 0.2), "hco3": 3.2, "cl": 13.0, "boron": 2.2,
     "winter_factor": 0.8},
    {"code": "SYN-S04", "region": "SYN-SOUTH", "lat": 35.90, "lon": 2.74,
     "cations": (2.4, 1.4, 3.6, 0.1), "hco3": 2.4, "cl": 3.2, "boron": 0.6,
     "winter_factor": 1.0},
    {"code": "SYN-S05", "region": "SYN-SOUTH", "lat": 35.89, "lon": 2.84,
     "cations": (3.0, 1.9, 6.4, 0.1), "hco3": 2.6, "cl": 5.8, "boron": 1.0,
     "winter_factor": 0.87},
]

_REGIONS_AR = {
    "SYN-NORTH": "منطقة اصطناعية شمالية (تجريبية)",
    "SYN-SOUTH": "منطقة اصطناعية جنوبية (تجريبية)",
}


def _sample_row(well: dict[str, Any], *, sample_code: str, sampled_at: str,
                factor: float, boron_mg_l: Optional[float],
                include_co3: bool = True) -> dict[str, str]:
    ca, mg, na, k = (value * factor for value in well["cations"])
    hco3 = well["hco3"] * factor
    cl = well["cl"] * factor
    cations_total = ca + mg + na + k
    so4 = cations_total - hco3 - cl  # CO3 = 0، فتتوازن الأنيونات
    assert so4 > 0, f"تركيب غير متوازن للبئر {well['code']}"
    meq = {"ca": ca, "mg": mg, "na": na, "k": k, "co3": 0.0,
           "hco3": hco3, "cl": cl, "so4": so4}
    row: dict[str, str] = {column: "" for column in TEMPLATE_COLUMNS}
    row.update({
        "region_code": well["region"],
        "region_name_ar": _REGIONS_AR[well["region"]],
        "well_code": well["code"],
        "well_name_ar": f"بئر اصطناعي {well['code']}",
        "latitude_wgs84": "" if well["lat"] is None else str(well["lat"]),
        "longitude_wgs84": "" if well["lon"] is None else str(well["lon"]),
        "coordinate_accuracy_m": "" if well["lat"] is None else "10",
        "soil_permeability": "low",
        "sample_code": sample_code,
        "sampled_at": sampled_at,
        "laboratory_code": "SYN-LAB",
        "laboratory_name": "مختبر اصطناعي (تجريبي)",
        "lab_report_no": f"SYN-REP-{sample_code}",
        "source_type": "reference",
        "source_reference": "synthetic_wells.py — بيانات اصطناعية للتجربة",
        "notes_ar": "عينة اصطناعية مولّدة للتجربة، ليست قياسًا حقيقيًا",
        "ec_value": f"{cations_total / 10.0:.3f}",
        "ec_unit": "dS/m",
    })
    for ion, value_meq in meq.items():
        if ion == "co3" and not include_co3:
            continue  # CO3 غير مقاس: يبقى RSC غير متاح وفق الاعتماد
        row[f"{ion}_value"] = (
            f"{value_meq * EQUIVALENT_WEIGHT_MG_PER_MEQ[ion]:.2f}")
        row[f"{ion}_unit"] = "mg/L"
    if boron_mg_l is not None:
        row["boron_value"] = f"{boron_mg_l:.2f}"
        row["boron_unit"] = "mg/L"
    return row


def synthetic_rows() -> list[dict[str, str]]:
    """صفوف قالب الاستيراد للبيانات الاصطناعية (موسمان لكل بئر)."""
    rows: list[dict[str, str]] = []
    for well in _WELLS:
        # صيف 2026
        rows.append(_sample_row(
            well, sample_code=f"{well['code']}-2026-SUM",
            sampled_at="2026-07-15", factor=1.0,
            boron_mg_l=well["boron"],
            include_co3=well["code"] != "SYN-N05"))  # CO3 ناقص قصدًا
        # شتاء 2026 (كانون الثاني 2027 بسنة بدء الموسم)
        rows.append(_sample_row(
            well, sample_code=f"{well['code']}-2026-WIN",
            sampled_at="2027-01-15", factor=well["winter_factor"],
            boron_mg_l=None if well["code"] == "SYN-N03"
            else round(well["boron"] * 0.9, 2)))  # بورون ناقص قصدًا
    # عينتان صيفيتان إضافيتان أحدث لبئرين: لاختبار latest مقابل mean
    for code, factor in (("SYN-N02", 1.12), ("SYN-S02", 0.94)):
        well = next(w for w in _WELLS if w["code"] == code)
        rows.append(_sample_row(
            well, sample_code=f"{code}-2026-SUM2",
            sampled_at="2026-08-20", factor=factor,
            boron_mg_l=well["boron"]))
    return rows


def build_synthetic_db(db_path: str | Path = DEFAULT_DB, *,
                       overwrite: bool = False) -> Path:
    """يبني قاعدة البيانات الاصطناعية عبر أداة الاستيراد نفسها."""
    db_path = Path(db_path)
    if db_path.exists():
        if not overwrite:
            raise FileExistsError(
                f"القاعدة موجودة: {db_path}؛ مرّر overwrite=True لاستبدالها.")
        db_path.unlink()
    rows = synthetic_rows()
    with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", encoding="utf-8", newline="",
            delete=False) as handle:
        writer = csv.DictWriter(handle, fieldnames=TEMPLATE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        csv_path = Path(handle.name)
    try:
        result = import_file(csv_path, db_path)
    finally:
        csv_path.unlink(missing_ok=True)
    if not result.ok:
        raise RuntimeError("فشل بناء البيانات الاصطناعية:\n"
                           + result.report_ar())
    return db_path


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="بناء قاعدة آبار اصطناعية للتجربة فقط (ليست بيانات حقيقية).")
    parser.add_argument("db", nargs="?", default=str(DEFAULT_DB),
                        help="مسار قاعدة SQLite الاصطناعية")
    parser.add_argument("--overwrite", action="store_true",
                        help="استبدال القاعدة إن وجدت")
    args = parser.parse_args(argv)
    path = build_synthetic_db(args.db, overwrite=args.overwrite)
    print(f"بُنيت قاعدة اصطناعية للتجربة فقط: {path}")
    print("تنبيه: كل الآبار والعينات فيها مولّدة اصطناعيًا وليست قياسات حقيقية.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
