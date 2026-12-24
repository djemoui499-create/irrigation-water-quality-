#!/usr/bin/env python3
"""أداة نموذجية لاستيراد عينات مياه الري من CSV/Excel إلى SQLite.

بنية Djemi المؤكدة: كل موسم في ورقة منفصلة من ملف Excel (يُشتق
الموسم والسنة من اسم الورقة)، والبيزومتر عمق الماء من سطح الأرض
بالمتر، وكل العناصر الكبرى موجودة وتشمل CO3 وHCO3 منفصلين بوحدة
mg/L افتراضيًا (غياب أحدهما «غير مقاس» لا صفر).

تقبل أعمدة القالب المعتمدة، وتقبل أيضًا ملف Djemi كما هو بترويسات
عربية/فرنسية/إنجليزية (أسماء عينات في الصفوف، إحداثيات بئر، مستوى
بيزومتري، عوامل فيزيائية TDS/أكسجين ذائب/pH/ناقلية، وعناصر كبرى)
عبر طبقة مطابقة `header_aliases.py`، مع جدول مطابقة في النتيجة.
القياسات الوصفية (pH والأكسجين الذائب mg/L والبيزومتر) تُحفظ وتُعرض ولا
تدخل في مؤشرات الصلاحية الـ14. الناقلية عند Djemi بـ µS/cm، والبورون
غير مقاس فيظهر «غير متاح — غير مقاس»، ولا عمود منطقة عنده فكل الآبار
مجموعة واحدة افتراضيًا (دعم البورون والمنطقة اختياري لملفات أخرى).

تتحقق من كل الصفوف قبل أي كتابة؛ فإذا وُجد خطأ واحد لا يُدخل شيء
(معاملة ذرية واحدة). عند النجاح تُنشأ/تُحدَّث المنطقة والبئر والمختبر،
وتُحفظ العينة وقياساتها الـ11، ثم تُشغَّل الحاسبة المعتمدة
(`irrigation_water_quality.assess_irrigation_water`) وتُحفظ تشغيلة
التقييم ونتائج المؤشرات الـ14 مرتبطة بإصدار المنهجية الحالي في قاعدة
البيانات.

هذه أداة نموذجية غير مدمجة في منتج Djemi بعد؛ شاشة الإدخال اليدوي
داخل المنتج تأتي عند الدمج. التعريفات المعتمدة من Djemi بتاريخ
2026-12-24 لا تُغيَّر هنا: CO3 غير المقاس يبقى غير متاح (لا صفر) ما لم
يُفعَّل `--assume-co3-zero` صراحة، وتحذير الاتزان الأيوني لا يمنع
الإدخال ولا يحذف العينة.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from coordinates import CoordinateError, parse_coordinate, parse_coordinate_pair
from i18n import normalize_lang, translate_text
from header_aliases import map_headers
from sheet_seasons import is_auxiliary_sheet, parse_sheet_season
from xlsx_io import XlsxError, read_xlsx_dicts, read_xlsx_workbook_dicts
from irrigation_water_quality import (
    EQUIVALENT_WEIGHT_MG_PER_MEQ,
    assess_irrigation_water,
)

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_SCHEMA = SCRIPT_DIR / "schema.sql"

# أعمدة قالب الاستيراد (sample_import_template.csv) بالترتيب
TEMPLATE_COLUMNS = [
    "region_code", "region_name_ar", "well_code", "well_name_ar",
    "latitude_wgs84", "longitude_wgs84", "coordinate_x", "coordinate_y",
    "coordinate_system", "coordinate_accuracy_m",
    "soil_permeability", "sample_code", "sample_name", "sampled_at",
    "season_override",
    "season_year_override", "analyzed_at", "laboratory_code",
    "laboratory_name", "lab_report_no", "source_type", "source_reference",
    "ca_value", "ca_unit", "mg_value", "mg_unit", "na_value", "na_unit",
    "k_value", "k_unit", "co3_value", "co3_unit", "hco3_value", "hco3_unit",
    "cl_value", "cl_unit", "so4_value", "so4_unit", "ec_value", "ec_unit",
    "tds_value", "tds_unit", "boron_value", "boron_unit",
    "piezometric_value", "piezometric_unit", "piezometric_reference",
    "ph_value", "ph_unit", "dissolved_oxygen_value",
    "dissolved_oxygen_unit", "notes_ar",
]
# لا عمود ترويسة إلزاميًا بذاته: يكفي اسم/رمز عينة في كل صف، ويُشتق
# رمز البئر منه إن غاب، وتاريخ الأخذ اختياري إن لم يوجد في الملف.
REQUIRED_COLUMNS: tuple[str, ...] = ()

IONS = ("ca", "mg", "na", "k", "co3", "hco3", "cl", "so4")
ANALYTES = IONS + ("ec", "tds", "boron")
# قياسات وصفية: تُحفظ وتُعرض في التقرير والمقارنات، ولا تدخل في
# مؤشرات الصلاحية الـ14 ولا تُخترع لها عتبات حكم.
DESCRIPTIVE_ANALYTES = ("ph", "dissolved_oxygen", "piezometric_level")
ALL_ANALYTES = ANALYTES + DESCRIPTIVE_ANALYTES
# مدى pH المعتاد لمياه الري وصفيًا (FAO Ayers & Westcot، الجدول 2:
# النطاق المعتاد 6.5–8.4) — تحذير خارج المدى، لا حكم صلاحية ولا رفض.
PH_USUAL_RANGE = (6.5, 8.4)
# مرجع البيزومتر المؤكد من Djemi: عمق الماء من سطح الأرض بالمتر،
# ما لم يرد مرجع/وحدة صريحان في الملف فيُحفظان كما وردا.
PIEZOMETRIC_DEFAULT_REFERENCE = "عمق الماء من سطح الأرض"
ANALYTE_NAMES_AR = {
    "ca": "الكالسيوم Ca", "mg": "المغنيسيوم Mg", "na": "الصوديوم Na",
    "k": "البوتاسيوم K", "co3": "الكربونات CO3", "hco3": "البيكربونات HCO3",
    "cl": "الكلوريد Cl", "so4": "الكبريتات SO4", "ec": "التوصيلية EC",
    "tds": "المواد الذائبة TDS", "boron": "البورون",
    "ph": "الحموضة pH", "dissolved_oxygen": "الأكسجين الذائب",
    "piezometric_level": "عمق الماء من سطح الأرض (بيزومتر)",
}

# الوحدات الأصلية المقبولة لكل مادة (قاموس البيانات) مع أسماء بديلة آمنة
ION_UNITS = {"mg/l": "mg/L", "meq/l": "meq/L"}
EC_UNITS = {
    "ds/m": "dS/m", "ms/cm": "mS/cm",
    "µs/cm": "µS/cm", "μs/cm": "µS/cm", "us/cm": "µS/cm",
}
MG_ONLY_UNITS = {"mg/l": "mg/L"}
DO_UNITS = {
    "mg/l": "mg/L", "g/m3": "g/m3", "µg/l": "µg/L", "ug/l": "µg/L",
    "μg/l": "µg/L",
}
PH_UNITS = {"": "—", "—": "—", "-": "—", "ph": "—",
            "unitéph": "—", "sansunité": "—"}
# وحدات طول البيزومتر المعروفة التحويل إلى m؛ غيرها تُحفظ كما وردت
PIEZOMETRIC_LENGTH_UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001}
ACCEPTED_UNITS = {
    **{ion: {**ION_UNITS, "g/l": "g/L"} for ion in IONS},
    "ec": EC_UNITS,
    "tds": {**MG_ONLY_UNITS, "g/l": "g/L"},
    "boron": MG_ONLY_UNITS,
    "ph": PH_UNITS,
    "dissolved_oxygen": DO_UNITS,
    "piezometric_level": {},  # أي وحدة نصية تُحفظ كما وردت
}
ACCEPTED_UNITS_AR = {
    **{ion: "mg/L أو meq/L أو g/L" for ion in IONS},
    "ec": "dS/m أو mS/cm أو µS/cm",
    "tds": "mg/L أو g/L",
    "boron": "mg/L فقط",
    "ph": "بلا وحدة",
    "dissolved_oxygen": "mg/L أو g/m3 أو µg/L",
    "piezometric_level": "عمق من سطح الأرض بالمتر افتراضيًا (cm/mm تُحوَّل إلى m، وغيرها كما وردت)",
}

SOIL_PERMEABILITIES = ("low", "medium", "high")
SOURCE_TYPES = (
    "lab_report", "field_measurement", "import", "manual_entry", "reference",
)
SEASONS = ("summer", "winter")

INDICATOR_CODES = (
    "na", "sar", "na_percent_ssp", "rsc", "kelly_ratio", "pi", "mh", "ps",
    "ec", "tds", "cl", "hco3", "so4", "boron",
)


@dataclass
class ImportError_:
    row: Optional[int]      # رقم صف البيانات في الملف (العنوان = 1) أو None لخطأ عام
    column: Optional[str]
    reason_ar: str
    sheet: Optional[str] = None   # ورقة Excel المصدر إن وجدت

    def __str__(self) -> str:
        where = f"الصف {self.row}" if self.row else "الملف"
        if self.sheet:
            where = f"الورقة «{self.sheet}»، {where}"
        if self.column:
            where += f"، العمود {self.column}"
        return f"{where}: {self.reason_ar}"

    @property
    def reason_en(self) -> str:
        return translate_text(self.reason_ar, "en")

    def str_en(self) -> str:
        where = f"row {self.row}" if self.row else "file"
        if self.sheet:
            where = f"sheet “{self.sheet}”, {where}"
        if self.column:
            where += f", column {self.column}"
        return f"{where}: {self.reason_en}"


@dataclass
class ImportResult:
    ok: bool
    dry_run: bool
    errors: list[ImportError_] = field(default_factory=list)
    warnings_ar: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    header_mapping: list[dict[str, Any]] = field(default_factory=list)

    def report_ar(self) -> str:
        lines: list[str] = []
        if self.errors:
            lines.append(
                f"رُفض الاستيراد: {len(self.errors)} خطأ. لم يُدخل أي شيء "
                "(الاستيراد ذري: الكل أو لا شيء)."
            )
            lines.extend(f"- {error}" for error in self.errors)
            return "\n".join(lines)
        s = self.summary
        if self.dry_run:
            lines.append(
                f"التحقق ناجح (--dry-run): {s.get('samples', 0)} عينة صالحة "
                "للاستيراد. لم يُدخل أي شيء."
            )
        else:
            lines.append(
                f"نجح الاستيراد: أُدخلت {s.get('samples', 0)} عينة وحُفظت "
                "تقييماتها ونتائج مؤشراتها الـ14."
            )
            lines.append(
                "المناطق: "
                f"{s.get('regions_created', 0)} جديدة، "
                f"{s.get('regions_updated', 0)} محدّثة؛ الآبار: "
                f"{s.get('wells_created', 0)} جديدة، "
                f"{s.get('wells_updated', 0)} محدّثة؛ المختبرات: "
                f"{s.get('labs_created', 0)} جديدة، "
                f"{s.get('labs_updated', 0)} محدّثة."
            )
            if s.get("methodology_version"):
                lines.append(
                    f"إصدار المنهجية المرتبط بالنتائج: {s['methodology_version']}"
                )
        for sheet_info in s.get("sheets", []):
            season_ar = {"summer": "صيف", "winter": "شتاء"}.get(
                sheet_info.get("season"), sheet_info.get("season"))
            lines.append(
                f"الورقة «{sheet_info.get('sheet')}»"
                + (f" ({season_ar} {sheet_info.get('season_year')})"
                   if season_ar else "")
                + f": {sheet_info.get('samples', 0)} عينة.")
        ionic = s.get("ionic_balance_warnings", [])
        if ionic:
            lines.append(
                f"تحذيرات الاتزان الأيوني ({len(ionic)}): "
                + "؛ ".join(ionic)
                + " — العينات محفوظة، والتحذير لا يمنع الإدخال."
            )
        unavailable = s.get("unavailable_indicators", {})
        if unavailable:
            details = "، ".join(
                f"{code} في {count} عينة"
                for code, count in sorted(unavailable.items())
            )
            lines.append(f"مؤشرات غير متاحة: {details}.")
        for warning in self.warnings_ar:
            lines.append(f"تنبيه: {warning}")
        if self.header_mapping:
            lines.append("مطابقة أعمدة الملف:")
            for entry in self.header_mapping:
                target = entry.get("canonical") or "يُتجاهل"
                unit = entry.get("assumed_unit_ar") or ""
                lines.append(
                    (f"- الورقة «{entry['sheet']}»: "
                     if entry.get("sheet") else "- ")
                    + f"{entry.get('source') or '(بلا ترويسة)'} ← "
                    f"{entry.get('label_ar')} ({target})"
                    + (f"؛ {unit}" if unit else ""))
        return "\n".join(lines)

    @property
    def warnings_en(self) -> list[str]:
        return [translate_text(w, "en") for w in self.warnings_ar]

    def report_en(self) -> str:
        return translate_text(self.report_ar(), "en")

    def report(self, lang: str = "ar") -> str:
        return self.report_en() if normalize_lang(lang) == "en" else self.report_ar()


# ---------------------------------------------------------------------------
# أدوات تحقق صغيرة
# ---------------------------------------------------------------------------

def _text(row: dict[str, Any], column: str) -> str:
    value = row.get(column)
    return "" if value is None else str(value).strip()


def _parse_number(
    raw: str, row_no: int, column: str, errors: list[ImportError_],
    *, label_ar: str, minimum: Optional[float] = None,
    maximum: Optional[float] = None,
) -> Optional[float]:
    text = str(raw).strip().replace("\u00a0", "").replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")  # فاصلة عشرية فرنسية
    elif "," in text and "." in text:
        text = text.replace(",", "")
    try:
        number = float(text)
    except ValueError:
        errors.append(ImportError_(
            row_no, column, f"{label_ar} ليست عددًا صالحًا: {raw!r}"))
        return None
    if math.isnan(number) or math.isinf(number):
        errors.append(ImportError_(
            row_no, column, f"{label_ar} قيمة غير صالحة: {raw!r}"))
        return None
    if minimum is not None and number < minimum:
        errors.append(ImportError_(
            row_no, column,
            f"{label_ar} سالبة أو دون الحد المسموح ({minimum}): {raw}"))
        return None
    if maximum is not None and number > maximum:
        errors.append(ImportError_(
            row_no, column,
            f"{label_ar} فوق الحد المسموح ({maximum}): {raw}"))
        return None
    return number


def _parse_iso_datetime(raw: str) -> Optional[datetime]:
    text = raw.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    try:
        parsed_date = date.fromisoformat(text)
        return datetime(parsed_date.year, parsed_date.month, parsed_date.day)
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _normalize_unit(raw: str) -> str:
    return raw.strip().lower().replace(" ", "")


# ---------------------------------------------------------------------------
# قراءة الملف والتحقق من الصفوف (دون أي كتابة)
# ---------------------------------------------------------------------------

def _canonicalize_rows(
    headers: list[str], raw_rows: list[tuple[int, dict]],
    errors: list[ImportError_], *, sheet: Optional[str] = None,
    sheet_season: Optional[str] = None,
    sheet_season_year: Optional[int] = None,
) -> tuple[list[tuple[int, dict]], list[dict[str, Any]]]:
    """يطابق ترويسات ورقة/ملف ويعيد صفوفًا بالحقول المعتمدة + المطابقة.

    الأعمدة غير المعروفة تُتجاهل وتُبلَّغ، والمتنازعة على حقل واحد
    خطأ يرفض الملف كله. وحدة في الترويسة نفسها تُحقن عمود وحدة إن
    غاب. في وضع كل موسم في ورقة يُحقن موسم الورقة وسنتها في كل صف،
    وموسم صريح في الصف يخالف موسم الورقة خطأ واضح لا يُخمَّن.
    """
    mapping, mapping_errors = map_headers(headers)
    for entry in mapping:
        entry["sheet"] = sheet
    for message in mapping_errors:
        errors.append(ImportError_(1, None, message, sheet=sheet))
    if mapping_errors:
        return [], mapping
    canonical_of = {entry["source"]: entry["canonical"] for entry in mapping}
    unit_hints = {
        entry["canonical"]: entry["unit_hint"]
        for entry in mapping
        if entry["canonical"] and entry.get("unit_hint")
    }
    rows: list[tuple[int, dict]] = []
    for index, raw_row in raw_rows:
        row: dict[str, Any] = {}
        for key, value in raw_row.items():
            if key is None:
                continue
            canonical = canonical_of.get(str(key).strip())
            if canonical:
                row[canonical] = value
        if all(not _text(row, col) for col in row):
            continue  # صف فارغ تمامًا يُتخطى
        for canonical, hint in unit_hints.items():
            if canonical.endswith("_value"):
                unit_column = canonical[:-len("_value")] + "_unit"
                if not _text(row, unit_column):
                    row[unit_column] = hint
        row["_sheet_name"] = sheet
        row["_sheet_season"] = sheet_season
        row["_sheet_season_year"] = sheet_season_year
        if sheet_season:
            explicit = _text(row, "season_override").lower()
            explicit_season = explicit
            if any(w in explicit for w in ("été", "ete", "summer", "صيف")):
                explicit_season = "summer"
            elif any(w in explicit for w in ("hiver", "winter", "شتاء")):
                explicit_season = "winter"
            if explicit_season and explicit_season != sheet_season:
                errors.append(ImportError_(
                    index, "season_override",
                    f"موسم الصف الصريح ({explicit!r}) يخالف موسم الورقة "
                    f"المشتق من اسمها ({sheet_season} {sheet_season_year})؛ "
                    "صحّح أحدهما فلا يُخمَّن الموسم.", sheet=sheet))
            row["season_override"] = sheet_season
            row["season_year_override"] = str(sheet_season_year)
        rows.append((index, row))
    return rows, mapping


def _read_csv(
    path: Path, errors: list[ImportError_],
) -> tuple[list[tuple[int, dict]], list[dict[str, Any]]]:
    """يقرأ CSV ويطابق ترويساته (قالب أو عربي/فرنسي/إنجليزي)."""
    if not path.is_file():
        errors.append(ImportError_(None, None, f"الملف غير موجود: {path}"))
        return [], []
    mapping: list[dict[str, Any]] = []
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            first = handle.readline()
            if not first:
                errors.append(ImportError_(
                    None, None, "الملف فارغ أو بلا صف عناوين."))
                return [], []
            delimiter = ";" if first.count(";") > first.count(",") else ","
            handle.seek(0)
            reader = csv.DictReader(handle, delimiter=delimiter)
            header = reader.fieldnames
            if not header:
                errors.append(ImportError_(
                    None, None, "الملف فارغ أو بلا صف عناوين."))
                return [], []
            header = [name.strip() if name else "" for name in header]
            raw_rows = []
            for index, raw_row in enumerate(reader, start=2):
                if raw_row is None:
                    continue
                if None in raw_row and raw_row[None]:
                    errors.append(ImportError_(
                        index, None,
                        "عدد القيم في الصف أكبر من عدد الأعمدة."))
                    continue
                raw_rows.append((index, {
                    (key.strip() if key else key): value
                    for key, value in raw_row.items() if key is not None
                }))
            rows, mapping = _canonicalize_rows(header, raw_rows, errors)
    except UnicodeDecodeError:
        errors.append(ImportError_(
            None, None, "ترميز الملف ليس UTF-8؛ احفظه بترميز UTF-8 ثم أعد المحاولة."))
        return [], mapping
    if not rows and not errors:
        errors.append(ImportError_(None, None, "لا توجد صفوف بيانات في الملف."))
    return rows, mapping


def _read_xlsx(
    path: Path, errors: list[ImportError_], *,
    multi_sheet_seasons: bool = False,
    sheet_name: Optional[str] = None,
    season_year_default: Optional[int] = None,
) -> tuple[list[tuple[int, dict]], list[dict[str, Any]]]:
    """يقرأ مصنف Excel: ورقة واحدة، أو كل موسم في ورقة ذريًا.

    في وضع المواسم المتعددة تُقرأ كل الأوراق عدا المساعدة المعروفة
    بالاسم (قاموس البيانات/التعليمات)، ويُشتق الموسم والسنة من اسم
    كل ورقة (سنة غائبة تُسدّ بـ season_year_default الصريحة فقط)،
    وخطأ أي ورقة يرفض المصنف كله باسم الورقة والصف والعمود.
    """
    if not path.is_file():
        errors.append(ImportError_(None, None, f"الملف غير موجود: {path}"))
        return [], []
    data = path.read_bytes()
    if not multi_sheet_seasons:
        try:
            sheet, headers, raw_rows = read_xlsx_dicts(
                data, sheet_name=sheet_name or None)
        except XlsxError as exc:
            errors.append(ImportError_(None, None, str(exc)))
            return [], []
        rows, mapping = _canonicalize_rows(
            headers, raw_rows, errors, sheet=sheet)
        if not rows and not errors:
            errors.append(ImportError_(
                None, None, "لا توجد صفوف بيانات في الورقة.", sheet=sheet))
        return rows, mapping
    try:
        workbook = read_xlsx_workbook_dicts(data)
    except XlsxError as exc:
        errors.append(ImportError_(None, None, str(exc)))
        return [], []
    all_rows: list[tuple[int, dict]] = []
    all_mapping: list[dict[str, Any]] = []
    data_sheets = 0
    for sheet, headers, raw_rows in workbook:
        if is_auxiliary_sheet(sheet):
            continue
        data_sheets += 1
        parsed = parse_sheet_season(sheet)
        if parsed["error_ar"]:
            errors.append(ImportError_(
                None, None, parsed["error_ar"], sheet=sheet))
            continue
        year = parsed["year"] or season_year_default
        if not year:
            errors.append(ImportError_(
                None, None,
                f"موسم الورقة معروف ({parsed['season']}) لكن لا سنة في "
                "اسمها ولا سنة افتراضية صريحة عند الرفع؛ سمِّها مثل "
                "«صيف 2026» أو حدّد سنة المواسم في نموذج الرفع، "
                "فلا تُخترع سنة.", sheet=sheet))
            continue
        if not headers or not raw_rows:
            errors.append(ImportError_(
                None, None,
                "ورقة موسم فارغة أو بلا صفوف بيانات؛ احذفها أو املأها، "
                "فالاستيراد ذري ولا يتجاهل ورقة موسم صامتًا.",
                sheet=sheet))
            continue
        rows, mapping = _canonicalize_rows(
            headers, raw_rows, errors, sheet=sheet,
            sheet_season=parsed["season"], sheet_season_year=year)
        all_rows.extend(rows)
        all_mapping.extend(mapping)
    if data_sheets == 0 and not errors:
        errors.append(ImportError_(
            None, None,
            "لا أوراق بيانات في المصنف (كلها أوراق مساعدة معروفة "
            "بالاسم)؛ أضف ورقة موسم مثل «صيف 2026»."))
    if not all_rows and not errors:
        errors.append(ImportError_(
            None, None, "لا توجد صفوف بيانات في أوراق المواسم."))
    return all_rows, all_mapping


# عمود القيمة/الوحدة في القالب لكل مادة (الوصفية بأسماء صريحة)
MEASUREMENT_COLUMNS = {
    **{a: (f"{a}_value", f"{a}_unit") for a in ANALYTES},
    "ph": ("ph_value", "ph_unit"),
    "dissolved_oxygen": ("dissolved_oxygen_value",
                         "dissolved_oxygen_unit"),
    "piezometric_level": ("piezometric_value", "piezometric_unit"),
}


def _validate_measurement(
    row: dict, row_no: int, analyte: str, errors: list[ImportError_],
    warnings_ar: Optional[list[str]] = None, *,
    default_ion_unit: str = "mg/L", default_ec_unit: str = "µS/cm",
) -> dict[str, Any]:
    """يتحقق من قيمة/وحدة مادة واحدة ويعيد قياسًا جاهزًا للحفظ.

    فارغ = غير مقاس (NULL لا صفر)، و0 = مقاس وصفر، و<رقم = دون حد
    الكشف. عند غياب عمود الوحدة/قيمتها تُستخدم الوحدة الافتراضية
    المختارة صراحة (عناصر كبرى mg/L أو meq/L، ناقلية µS/cm أو
    dS/m أو mS/cm) وتُسجَّل في القياس نفسه. القياسات الوصفية
    (pH/أكسجين ذائب/بيزومتر) لا تدخل في مؤشرات الصلاحية.
    """
    value_column, unit_column = MEASUREMENT_COLUMNS[analyte]
    value_raw = _text(row, value_column)
    unit_raw = _text(row, unit_column)
    name_ar = ANALYTE_NAMES_AR[analyte]
    measurement: dict[str, Any] = {
        "analyte_code": analyte,
        "measurement_status": "not_measured",
        "raw_value": None, "raw_value_text": None, "raw_unit": None,
        "detection_limit": None, "value_mg_l": None,
        "value_meq_l": None, "value_ds_m": None,
        "value_canonical": None, "reference_text": None,
        "unit_assumed": False,
    }
    if analyte == "piezometric_level":
        # مرجع مؤكد من Djemi: عمق الماء من سطح الأرض، ما لم يرد
        # مرجع صريح آخر في الملف فيُحفظ كما ورد.
        measurement["reference_text"] = (
            _text(row, "piezometric_reference")
            or PIEZOMETRIC_DEFAULT_REFERENCE)
    if value_raw == "":
        if unit_raw and analyte != "ph":
            errors.append(ImportError_(
                row_no, unit_column,
                f"وحدة {name_ar} مذكورة بلا قيمة؛ اتركهما فارغين معًا إن لم تُقس."))
        return measurement

    default_unit = None
    if analyte in IONS:
        default_unit = default_ion_unit
    elif analyte == "ec":
        default_unit = default_ec_unit
    elif analyte in ("tds", "boron", "dissolved_oxygen"):
        default_unit = "mg/L"
    elif analyte == "piezometric_level":
        default_unit = "m"
    elif analyte == "ph":
        default_unit = "—"
    if not unit_raw:
        unit_raw = default_unit or ""
        measurement["unit_assumed"] = True
    if analyte == "piezometric_level":
        # أي وحدة نصية تُحفظ كما وردت؛ التحويل إلى m للمعروفة فقط
        unit = unit_raw.strip()
        measurement["raw_unit"] = unit
    else:
        unit = ACCEPTED_UNITS[analyte].get(_normalize_unit(unit_raw))
        if unit is None:
            errors.append(ImportError_(
                row_no, unit_column,
                f"وحدة {name_ar} غير مقبولة: {unit_raw!r} "
                f"(المقبولة: {ACCEPTED_UNITS_AR[analyte]}). لا تُخمَّن الوحدات."))
            return measurement
        measurement["raw_unit"] = unit
    measurement["raw_value_text"] = value_raw

    if value_raw.startswith("<"):
        limit = _parse_number(
            value_raw[1:].strip(), row_no, value_column, errors,
            label_ar=f"حد كشف {name_ar}", minimum=0)
        if limit is None:
            return measurement
        measurement["measurement_status"] = "below_detection_limit"
        measurement["detection_limit"] = limit
        return measurement

    if analyte == "ph":
        value = _parse_number(
            value_raw, row_no, value_column, errors,
            label_ar=f"قيمة {name_ar}", minimum=0, maximum=14)
    elif analyte == "piezometric_level":
        value = _parse_number(
            value_raw, row_no, value_column, errors,
            label_ar=f"قيمة {name_ar}")
    else:
        value = _parse_number(
            value_raw, row_no, value_column, errors,
            label_ar=f"قيمة {name_ar}", minimum=0)
    if value is None:
        return measurement
    if analyte == "piezometric_level" and value < 0 and (
            measurement["reference_text"] == PIEZOMETRIC_DEFAULT_REFERENCE
            or "عمق" in (measurement["reference_text"] or "")):
        errors.append(ImportError_(
            row_no, value_column,
            f"عمق الماء من سطح الأرض لا يكون سالبًا: {value_raw}؛ "
            "راجع القيمة أو اذكر مرجع قياس آخر صراحة إن كان منسوبًا "
            "مطلقًا."))
        return measurement
    measurement["measurement_status"] = "measured"
    measurement["raw_value"] = value

    if analyte in IONS:
        weight = EQUIVALENT_WEIGHT_MG_PER_MEQ[analyte]
        if unit == "mg/L":
            measurement["value_mg_l"] = value
            measurement["value_meq_l"] = value / weight
        elif unit == "g/L":
            measurement["value_mg_l"] = value * 1000.0
            measurement["value_meq_l"] = value * 1000.0 / weight
        else:  # meq/L
            measurement["value_meq_l"] = value
            measurement["value_mg_l"] = value * weight
    elif analyte == "ec":
        measurement["value_ds_m"] = value / 1000.0 if unit == "µS/cm" else value
    elif analyte == "ph":
        measurement["value_canonical"] = value
        low, high = PH_USUAL_RANGE
        if warnings_ar is not None and not low <= value <= high:
            warnings_ar.append(
                f"الصف {row_no}: pH ‏{value:g} خارج المدى المعتاد "
                f"لوصفيًا لمياه الري {low:g}–{high:g} "
                "(FAO Ayers & Westcot، نطاق معتاد وصفي لا حكم "
                "صلاحية)؛ حُفظ كما ورد ولم يُرفض.")
    elif analyte == "dissolved_oxygen":
        factor = {"mg/L": 1.0, "g/m3": 1.0, "µg/L": 0.001}[unit]
        measurement["value_canonical"] = value * factor
        measurement["value_mg_l"] = value * factor
    elif analyte == "piezometric_level":
        factor = PIEZOMETRIC_LENGTH_UNITS.get(unit.lower())
        if factor is not None:
            measurement["value_canonical"] = value * factor
        elif warnings_ar is not None:
            warnings_ar.append(
                f"الصف {row_no}: وحدة المستوى البيزومتري {unit!r} "
                "غير معروفة التحويل؛ حُفظت القيمة والوحدة كما وردتا "
                "دون قيمة موحّدة بالمتر.")
    else:  # tds / boron
        measurement["value_mg_l"] = value * 1000.0 if unit == "g/L" else value
    return measurement


def _validate_rows(
    rows: list[tuple[int, dict]], errors: list[ImportError_],
    warnings_ar: list[str], *,
    default_ion_unit: str = "mg/L", default_ec_unit: str = "µS/cm",
    soil_permeability_override: Optional[str] = None,
) -> list[dict[str, Any]]:
    """يتحقق من كل صف ويعيد عينات منظمة جاهزة للإدخال."""
    samples: list[dict[str, Any]] = []
    seen_sample_codes: dict[str, int] = {}
    seen_report_keys: dict[tuple, int] = {}
    seen_well_dates: dict[tuple, int] = {}
    region_names: dict[str, tuple[str, int]] = {}
    lab_names: dict[str, tuple[str, int]] = {}
    well_attrs: dict[str, dict[str, tuple[Any, int]]] = {}

    for row_no, row in rows:
        _errors_before = len(errors)
        _warnings_before = len(warnings_ar)
        sample: dict[str, Any] = {
            "row_no": row_no,
            "sheet_name": row.get("_sheet_name"),
            "source_sheet": row.get("_sheet_name"),
            "sheet_season": row.get("_sheet_season"),
            "sheet_season_year": row.get("_sheet_season_year"),
        }

        # الهويات: ملف Djemi صفوفه أسماء عينات، فقد يغيب رمز البئر/
        # العينة وتاريخ الأخذ؛ يُشتق الرمزان من اسم العينة ولا يُخترع
        # تاريخ (يبقى الموسم غير محدد).
        sample["sample_name"] = _text(row, "sample_name")
        _explicit_code = _text(row, "sample_code")
        sample["sample_code"] = _explicit_code or sample["sample_name"]
        sample["sample_code_base"] = sample["sample_code"]
        if sample["sheet_season"] and not _explicit_code \
                and sample["sample_code"]:
            # اسم العينة نفسه في ورقتي موسمين = البئر نفسه في موسمين،
            # لا تكرار: الهوية المركبة الاسم + الموسم/السنة.
            sample["sample_code"] = (
                f"{sample['sample_code']}__{sample['sheet_season']}-"
                f"{sample['sheet_season_year']}")
        sample["well_code"] = (
            _text(row, "well_code") or _text(row, "well_name_ar")
            or sample["sample_name"] or sample["sample_code"])
        sample["sampled_at"] = _text(row, "sampled_at")
        if not sample["sample_code"]:
            errors.append(ImportError_(
                row_no, "sample_code/sample_name",
                "اسم العينة أو رمزها إلزامي في كل صف."))
        if not sample["sampled_at"] and not sample["sheet_season"]:
            warnings_ar.append(
                f"الصف {row_no}: لا تاريخ أخذ عينة في الملف؛ "
                "حُفظت العينة بلا تاريخ ويبقى موسمها غير محدد، "
                "فلا مقارنة موسمية لها حتى يُعرف التاريخ/الموسم.")

        sample_code = sample["sample_code"]
        if sample_code:
            if sample_code in seen_sample_codes:
                errors.append(ImportError_(
                    row_no, "sample_code",
                    f"رمز العينة مكرر داخل الملف (ظهر أولًا في الصف "
                    f"{seen_sample_codes[sample_code]}): {sample_code}"))
            else:
                seen_sample_codes[sample_code] = row_no

        # المنطقة والمختبر: الرمز والاسم معًا عند الإنشاء (يُحسم وجودهما لاحقًا)
        sample["region_name_ar"] = _text(row, "region_name_ar")
        sample["region_code"] = (
            _text(row, "region_code") or sample["region_name_ar"])
        if sample["region_code"] and sample["region_name_ar"]:
            previous = region_names.get(sample["region_code"])
            if previous and previous[0] != sample["region_name_ar"]:
                errors.append(ImportError_(
                    row_no, "region_name_ar",
                    f"اسم المنطقة {sample['region_code']} متناقض مع الصف "
                    f"{previous[1]}."))
            region_names.setdefault(
                sample["region_code"], (sample["region_name_ar"], row_no))

        sample["laboratory_name"] = _text(row, "laboratory_name")
        sample["laboratory_code"] = (
            _text(row, "laboratory_code") or sample["laboratory_name"])
        if sample["laboratory_code"] and sample["laboratory_name"]:
            previous = lab_names.get(sample["laboratory_code"])
            if previous and previous[0] != sample["laboratory_name"]:
                errors.append(ImportError_(
                    row_no, "laboratory_name",
                    f"اسم المختبر {sample['laboratory_code']} متناقض مع الصف "
                    f"{previous[1]}."))
            lab_names.setdefault(
                sample["laboratory_code"], (sample["laboratory_name"], row_no))

        # البئر وإحداثياته
        sample["well_name_ar"] = _text(row, "well_name_ar")
        lat_raw, lon_raw = _text(row, "latitude_wgs84"), _text(row, "longitude_wgs84")
        sample["latitude_wgs84"] = sample["longitude_wgs84"] = None
        sample["latitude_text"] = lat_raw or None
        sample["longitude_text"] = lon_raw or None
        if bool(lat_raw) != bool(lon_raw):
            errors.append(ImportError_(
                row_no, "latitude_wgs84/longitude_wgs84",
                "الإحداثيان يُذكران معًا أو يُتركان فارغين معًا."))
        elif lat_raw:
            # درجات عشرية أو DMS (36°45'30"N)؛ النص الأصلي محفوظ
            for raw, axis, column in (
                    (lat_raw, "lat", "latitude_wgs84"),
                    (lon_raw, "lon", "longitude_wgs84")):
                try:
                    sample[column] = parse_coordinate(raw, axis)
                except CoordinateError as exc:
                    errors.append(ImportError_(row_no, column, str(exc)))
        # إحداثيات إسقاطية X/Y: تُحفظ كما وردت مع نظامها، ولا تُعامل
        # كدرجات ولا تُرسم خريطة IDW دون معرفة نظام الإسقاط.
        sample["coordinate_system"] = _text(row, "coordinate_system")
        x_raw, y_raw = _text(row, "coordinate_x"), _text(row, "coordinate_y")
        sample["coordinate_x"] = sample["coordinate_y"] = None
        pair_raw = _text(row, "coordinate_pair")
        if pair_raw and not (x_raw or y_raw or lat_raw or lon_raw):
            try:
                kind, first, second = parse_coordinate_pair(pair_raw)
            except CoordinateError as exc:
                errors.append(ImportError_(
                    row_no, "coordinate_pair", str(exc)))
            else:
                if kind == "degrees":
                    sample["latitude_wgs84"] = first
                    sample["longitude_wgs84"] = second
                    sample["latitude_text"] = pair_raw
                    sample["longitude_text"] = pair_raw
                else:
                    sample["coordinate_x"] = first
                    sample["coordinate_y"] = second
                    warnings_ar.append(
                        f"الصف {row_no}: إحداثيات إسقاطية X/Y حُفظت كما "
                        "وردت؛ خريطة IDW تحتاج معرفة نظام الإسقاط "
                        "لتحويلها، فلا تُرسم خريطة مضللة.")
        if bool(x_raw) != bool(y_raw):
            errors.append(ImportError_(
                row_no, "coordinate_x/coordinate_y",
                "الإحداثيان الإسقاطيان X وY يُذكران معًا أو يُتركان معًا."))
        elif x_raw:
            sample["coordinate_x"] = _parse_number(
                x_raw, row_no, "coordinate_x", errors,
                label_ar="الإحداثي X الإسقاطي")
            sample["coordinate_y"] = _parse_number(
                y_raw, row_no, "coordinate_y", errors,
                label_ar="الإحداثي Y الإسقاطي")
            if (sample["coordinate_x"] is not None
                    and sample["latitude_wgs84"] is None):
                warnings_ar.append(
                    f"الصف {row_no}: إحداثيات إسقاطية X/Y حُفظت كما "
                    "وردت"
                    + (f" بنظام «{sample['coordinate_system']}»"
                       if sample["coordinate_system"] else
                       " دون نظام إسقاط مذكور")
                    + "؛ خريطة IDW تحتاج معرفة نظام الإسقاط "
                      "لتحويلها إلى درجات، فلا تُرسم خريطة مضللة.")
        accuracy_raw = _text(row, "coordinate_accuracy_m")
        sample["coordinate_accuracy_m"] = (
            _parse_number(accuracy_raw, row_no, "coordinate_accuracy_m", errors,
                          label_ar="دقة الإحداثيات", minimum=0)
            if accuracy_raw else None
        )
        permeability = _text(row, "soil_permeability").lower()
        permeability = {
            "faible": "low", "basse": "low", "منخفضة": "low",
            "moyenne": "medium", "متوسطة": "medium",
            "élevée": "high", "elevee": "high", "forte": "high",
            "عالية": "high",
        }.get(permeability, permeability)
        if permeability and permeability not in SOIL_PERMEABILITIES:
            errors.append(ImportError_(
                row_no, "soil_permeability",
                f"نفاذية التربة غير مقبولة: {permeability!r} "
                "(المقبولة: low أو medium أو high، أو فارغة للافتراضي low)."))
            permeability = ""
        sample["soil_permeability"] = (
            soil_permeability_override or permeability or None)

        # تناقض صفات البئر نفسه داخل الملف
        if sample["well_code"]:
            attrs = well_attrs.setdefault(sample["well_code"], {})
            for attr in ("region_code", "well_name_ar", "latitude_wgs84",
                         "longitude_wgs84", "coordinate_x", "coordinate_y",
                         "coordinate_system", "soil_permeability"):
                value = sample.get(attr)
                if value in (None, ""):
                    continue
                previous = attrs.get(attr)
                if previous and previous[0] != value:
                    errors.append(ImportError_(
                        row_no, attr,
                        f"قيمة {attr} للبئر {sample['well_code']} متناقضة مع "
                        f"الصف {previous[1]} داخل الملف نفسه."))
                attrs.setdefault(attr, (value, row_no))

        # التواريخ والموسم
        sampled_dt = (
            _parse_iso_datetime(sample["sampled_at"])
            if sample["sampled_at"] else None
        )
        if sample["sampled_at"] and sampled_dt is None:
            errors.append(ImportError_(
                row_no, "sampled_at",
                f"تاريخ أخذ العينة غير صالح: {sample['sampled_at']!r} "
                "(مثال: 2026-07-15 أو 15/07/2026)."))
        elif sampled_dt is not None:
            # تطبيع التاريخ الفرنسي/المحلي إلى ISO للحفظ والموسم
            sample["sampled_at"] = sampled_dt.date().isoformat()
        sample["analyzed_at"] = _text(row, "analyzed_at")
        if sample["analyzed_at"]:
            analyzed_dt = _parse_iso_datetime(sample["analyzed_at"])
            if analyzed_dt is None:
                errors.append(ImportError_(
                    row_no, "analyzed_at",
                    f"تاريخ التحليل غير صالح: {sample['analyzed_at']!r}."))
            else:
                sample["analyzed_at"] = analyzed_dt.date().isoformat()
            if analyzed_dt is not None and sampled_dt is not None:
                try:
                    if analyzed_dt.replace(tzinfo=None) < sampled_dt.replace(tzinfo=None):
                        warnings_ar.append(
                            f"الصف {row_no}: تاريخ التحليل يسبق تاريخ أخذ العينة؛ "
                            "راجع التاريخين (لم يمنع الاستيراد).")
                except TypeError:
                    pass
        season_raw = _text(row, "season_override").lower()
        season = season_raw
        if any(word in season_raw for word in
               ("été", "ete", "summer", "صيف", "sèche", "seche")):
            season = "summer"
        elif any(word in season_raw for word in
                 ("hiver", "winter", "شتاء", "pluie", "humide")):
            season = "winter"
        season_year_raw = _text(row, "season_year_override")
        # سنة داخل نص الموسم نفسه مثل «été 2026»
        if season in SEASONS and not season_year_raw:
            year_match = __import__("re").search(r"(19|20)\d{2}", season_raw)
            if year_match:
                season_year_raw = year_match.group(0)
        sample["season_override"] = None
        sample["season_year_override"] = None
        if season and not season_year_raw and sampled_dt is not None:
            # اشتقاق سنة بدء الموسم من تاريخ الأخذ
            year = sampled_dt.year
            if season == "winter" and sampled_dt.month <= 4:
                year -= 1
            season_year_raw = str(year)
        if bool(season) != bool(season_year_raw):
            warnings_ar.append(
                f"الصف {row_no}: موسم مذكور بلا سنة ولا تاريخ أخذ؛ "
                "تُرك الموسم غير محدد حتى تُعرف سنته.")
            season = ""
        elif season:
            if season not in SEASONS:
                errors.append(ImportError_(
                    row_no, "season_override",
                    f"الموسم غير مقبول: {season!r} (summer أو winter)."))
            else:
                sample["season_override"] = season
            try:
                year = int(season_year_raw)
                if not 1900 <= year <= 2100:
                    raise ValueError
                sample["season_year_override"] = year
            except ValueError:
                errors.append(ImportError_(
                    row_no, "season_year_override",
                    f"سنة الموسم ليست سنة صحيحة: {season_year_raw!r}."))

        source_type = _text(row, "source_type").lower() or "lab_report"
        if source_type not in SOURCE_TYPES:
            errors.append(ImportError_(
                row_no, "source_type",
                f"نوع المصدر غير مقبول: {source_type!r} "
                f"(المقبولة: {', '.join(SOURCE_TYPES)})."))
            source_type = "lab_report"
        sample["source_type"] = source_type
        sample["lab_report_no"] = _text(row, "lab_report_no")
        sample["source_reference"] = _text(row, "source_reference")
        sample["notes_ar"] = _text(row, "notes_ar")

        # تكرار التقرير نفسه، وتكرار محتمل بلا رقم تقرير
        if sample["well_code"] and sample["sampled_at"]:
            if sample["lab_report_no"]:
                key = (sample["well_code"], sample["sampled_at"],
                       sample["laboratory_code"], sample["lab_report_no"])
                if key in seen_report_keys:
                    errors.append(ImportError_(
                        row_no, "lab_report_no",
                        "تقرير مكرر داخل الملف للبئر والتاريخ والمختبر أنفسهم "
                        f"(ظهر أولًا في الصف {seen_report_keys[key]})."))
                else:
                    seen_report_keys[key] = row_no
            well_date = (sample["well_code"], sample["sampled_at"])
            if well_date in seen_well_dates and not sample["lab_report_no"]:
                warnings_ar.append(
                    f"الصف {row_no}: عينة أخرى للبئر نفسه في التاريخ نفسه بلا "
                    "رقم تقرير؛ قد تكون مكررة مقصودة لضبط الجودة، فراجعها "
                    "(لم تُرفض).")
            seen_well_dates.setdefault(well_date, row_no)

        sample["measurements"] = [
            _validate_measurement(
                row, row_no, analyte, errors, warnings_ar,
                default_ion_unit=default_ion_unit,
                default_ec_unit=default_ec_unit)
            for analyte in ALL_ANALYTES
        ]
        if sample["sheet_name"]:
            for error in errors[_errors_before:]:
                if error.sheet is None:
                    error.sheet = sample["sheet_name"]
            for i in range(_warnings_before, len(warnings_ar)):
                if not warnings_ar[i].startswith("الورقة «"):
                    warnings_ar[i] = (
                        f"الورقة «{sample['sheet_name']}»: "
                        f"{warnings_ar[i]}")
        samples.append(sample)
    return samples


def _fingerprint(sample: dict[str, Any]) -> str:
    canonical = {
        key: sample.get(key)
        for key in ("well_code", "sample_code", "sample_name", "sampled_at",
                    "analyzed_at", "laboratory_code", "lab_report_no",
                    "source_type", "source_reference",
                    "latitude_wgs84", "longitude_wgs84",
                    "coordinate_x", "coordinate_y", "coordinate_system",
                    "latitude_text", "longitude_text", "sheet_name",
                    "season_override", "season_year_override")
    }
    canonical["measurements"] = [
        {key: m[key] for key in ("analyte_code", "measurement_status",
                                  "raw_value_text", "raw_unit")}
        for m in sample["measurements"]
    ]
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# قاعدة البيانات: فحص الحالة القائمة ثم إدخال ذري
# ---------------------------------------------------------------------------

def _open_existing_readonly(db_path: Path) -> Optional[sqlite3.Connection]:
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _check_against_db(
    samples: list[dict[str, Any]], db_path: Path,
    errors: list[ImportError_],
) -> dict[str, Any]:
    """يفحص التكرار والحاجة إلى أسماء المناطق/المختبرات الجديدة.

    يعيد لقطة بالكيانات القائمة (لاستخدامها في التحديث ونفاذية التربة).
    """
    state: dict[str, Any] = {
        "regions": {}, "labs": {}, "wells": {}, "methodology": None,
    }
    conn = _open_existing_readonly(db_path)
    if conn is None:
        # قاعدة جديدة: كل منطقة/مختبر مذكور يحتاج اسمه، والمنهجية ستأتي من المخطط
        for sample in samples:
            if sample["region_code"] and not sample["region_name_ar"]:
                errors.append(ImportError_(
                    sample["row_no"], "region_name_ar",
                    f"المنطقة {sample['region_code']} جديدة واسمها العربي إلزامي "
                    "عند إنشائها."))
            if sample["laboratory_code"] and not sample["laboratory_name"]:
                errors.append(ImportError_(
                    sample["row_no"], "laboratory_name",
                    f"المختبر {sample['laboratory_code']} جديد واسمه إلزامي "
                    "عند إنشائه."))
        return state
    try:
        tables = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")
        }
        required = {"regions", "laboratories", "wells", "samples",
                    "sample_measurements", "methodology_versions",
                    "assessment_runs", "indicator_results", "analytes"}
        if not required.issubset(tables):
            errors.append(ImportError_(
                None, None,
                "ملف قاعدة البيانات موجود لكنه لا يحتوي مخطط الوحدة كاملًا؛ "
                "استخدم ملفًا جديدًا أو قاعدة أُنشئت من schema.sql."))
            return state
        state["regions"] = {
            row["region_code"]: dict(row)
            for row in conn.execute("SELECT * FROM regions")
        }
        state["labs"] = {
            row["lab_code"]: dict(row)
            for row in conn.execute("SELECT * FROM laboratories")
        }
        state["wells"] = {
            row["well_code"]: dict(row)
            for row in conn.execute("SELECT * FROM wells")
        }
        methodology = conn.execute(
            "SELECT * FROM methodology_versions WHERE is_current = 1").fetchone()
        if methodology is None:
            errors.append(ImportError_(
                None, None,
                "لا يوجد إصدار منهجية حالي في قاعدة البيانات؛ لا يمكن ربط "
                "النتائج بإصدار."))
        else:
            state["methodology"] = dict(methodology)

        existing_sample_codes = {
            row[0] for row in conn.execute("SELECT sample_code FROM samples")
        }
        existing_fingerprints = {
            row[0] for row in conn.execute(
                "SELECT import_fingerprint FROM samples "
                "WHERE import_fingerprint IS NOT NULL")
        }
        existing_reports = {
            (row["well_code"], row["sampled_at"], row["lab_code"],
             row["lab_report_no"])
            for row in conn.execute(
                "SELECT w.well_code, s.sampled_at, l.lab_code, s.lab_report_no "
                "FROM samples s JOIN wells w ON w.id = s.well_id "
                "LEFT JOIN laboratories l ON l.id = s.laboratory_id "
                "WHERE s.lab_report_no IS NOT NULL")
        }
        for sample in samples:
            row_no = sample["row_no"]
            _err_before = len(errors)
            if sample["sample_code"] in existing_sample_codes:
                errors.append(ImportError_(
                    row_no, "sample_code",
                    f"رمز العينة موجود أصلًا في قاعدة البيانات: "
                    f"{sample['sample_code']} — الاستيراد المكرر مرفوض."))
            if _fingerprint(sample) in existing_fingerprints:
                errors.append(ImportError_(
                    row_no, "sample_code",
                    "بصمة محتوى العينة موجودة أصلًا؛ يبدو أنها استُوردت من قبل."))
            if sample["lab_report_no"]:
                key = (sample["well_code"], sample["sampled_at"],
                       sample["laboratory_code"] or None, sample["lab_report_no"])
                # المختبر في القاعدة قد يكون NULL إن لم يُذكر رمزه في الملف
                if key in existing_reports or (
                    sample["well_code"], sample["sampled_at"], None,
                    sample["lab_report_no"]) in existing_reports:
                    errors.append(ImportError_(
                        row_no, "lab_report_no",
                        "تقرير بالبئر والتاريخ ورقم التقرير أنفسهم موجود أصلًا "
                        "في قاعدة البيانات."))
            if (sample["region_code"]
                    and sample["region_code"] not in state["regions"]
                    and not sample["region_name_ar"]):
                errors.append(ImportError_(
                    row_no, "region_name_ar",
                    f"المنطقة {sample['region_code']} جديدة واسمها العربي "
                    "إلزامي عند إنشائها."))
            if (sample["laboratory_code"]
                    and sample["laboratory_code"] not in state["labs"]
                    and not sample["laboratory_name"]):
                errors.append(ImportError_(
                    row_no, "laboratory_name",
                    f"المختبر {sample['laboratory_code']} جديد واسمه إلزامي "
                    "عند إنشائه."))
            if sample.get("sheet_name"):
                for error in errors[_err_before:]:
                    if error.sheet is None:
                        error.sheet = sample["sheet_name"]
    finally:
        conn.close()
    return state


def _assess_sample(
    sample: dict[str, Any], state: dict[str, Any], assume_co3_zero: bool,
) -> dict[str, Any]:
    inputs: dict[str, Optional[float]] = {}
    for measurement in sample["measurements"]:
        analyte = measurement["analyte_code"]
        if analyte in DESCRIPTIVE_ANALYTES:
            continue  # وصفية: لا تدخل في حساب مؤشرات الصلاحية
        if analyte == "ec":
            inputs["ec_ds_m"] = measurement["value_ds_m"]
        else:
            inputs[f"{analyte}_mg_l"] = measurement["value_mg_l"]
    existing_well = state["wells"].get(sample["well_code"], {})
    permeability = (
        sample["soil_permeability"]
        or existing_well.get("soil_permeability")
        or "low"
    )
    result = assess_irrigation_water(
        inputs, assume_missing_co3_zero=assume_co3_zero,
        soil_permeability=permeability)
    result["_inputs"] = inputs
    result["_soil_permeability_used"] = permeability
    return result


def _summarize_assessments(
    samples: list[dict[str, Any]], assessments: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    ionic_warnings: list[str] = []
    unavailable: dict[str, int] = {}
    for sample, result in zip(samples, assessments):
        balance = result["ionic_balance"]
        if balance["status_code"] == "warning":
            ionic_warnings.append(
                f"{sample['sample_code']} (خطأ الاتزان "
                f"{balance['charge_balance_error_percent']:.2f}%)")
        for code in INDICATOR_CODES:
            if result["indicators"][code]["classification_code"] == "unavailable":
                unavailable[code] = unavailable.get(code, 0) + 1
    summary["ionic_balance_warnings"] = ionic_warnings
    summary["unavailable_indicators"] = unavailable


def _migrate_existing_db(conn: sqlite3.Connection) -> None:
    """يضيف أعمدة بنية ملف Djemi إلى قاعدة أُنشئت بمخطط أقدم."""
    additions = {
        "wells": {"coordinate_x": "REAL", "coordinate_y": "REAL",
                  "coordinate_system": "TEXT", "latitude_text": "TEXT",
                  "longitude_text": "TEXT"},
        "samples": {"sample_name": "TEXT", "source_sheet": "TEXT"},
        "sample_measurements": {"value_canonical": "REAL",
                                "reference_text": "TEXT"},
    }
    for table, columns in additions.items():
        existing = {row[1] for row in conn.execute(
            f"PRAGMA table_info({table})")}
        for column, kind in columns.items():
            if column not in existing:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    conn.executemany(
        "INSERT OR IGNORE INTO analytes "
        "(analyte_code, name_ar, canonical_unit, "
        "equivalent_weight_mg_meq, is_major_ion) VALUES (?, ?, ?, NULL, 0)",
        [("ph", "الحموضة pH", "—"),
         ("dissolved_oxygen", "الأكسجين الذائب", "mg/L"),
         ("piezometric_level",
          "عمق الماء من سطح الأرض (بيزومتر)", "m")])
    conn.execute(
        "UPDATE analytes SET name_ar = ? WHERE analyte_code = ?",
        ("عمق الماء من سطح الأرض (بيزومتر)", "piezometric_level"))


def _insert_all(
    samples: list[dict[str, Any]], assessments: list[dict[str, Any]],
    state: dict[str, Any], db_path: Path, schema_path: Path,
    source_name: str, assume_co3_zero: bool,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "samples": len(samples), "regions_created": 0, "regions_updated": 0,
        "wells_created": 0, "wells_updated": 0,
        "labs_created": 0, "labs_updated": 0,
    }
    is_new = not db_path.is_file() or db_path.stat().st_size == 0
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if is_new:
            conn.executescript(schema_path.read_text(encoding="utf-8"))
            conn.commit()
        else:
            _migrate_existing_db(conn)
            conn.commit()
        methodology = conn.execute(
            "SELECT * FROM methodology_versions WHERE is_current = 1").fetchone()
        if methodology is None:
            raise RuntimeError("لا يوجد إصدار منهجية حالي في قاعدة البيانات.")
        summary["methodology_version"] = methodology["version_code"]

        conn.execute("BEGIN IMMEDIATE")
        region_ids: dict[str, int] = {}
        lab_ids: dict[str, int] = {}
        well_ids: dict[str, int] = {}
        counted_regions: set[str] = set()
        counted_labs: set[str] = set()
        counted_wells: set[str] = set()

        def ensure_region(sample: dict) -> Optional[int]:
            code = sample["region_code"]
            if not code:
                return None
            if code in region_ids:
                return region_ids[code]
            row = conn.execute(
                "SELECT id, name_ar FROM regions WHERE region_code = ?",
                (code,)).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO regions (region_code, name_ar) VALUES (?, ?)",
                    (code, sample["region_name_ar"]))
                region_ids[code] = cursor.lastrowid
                if code not in counted_regions:
                    summary["regions_created"] += 1
            else:
                region_ids[code] = row["id"]
                if (sample["region_name_ar"]
                        and sample["region_name_ar"] != row["name_ar"]):
                    conn.execute(
                        "UPDATE regions SET name_ar = ?, "
                        "updated_at = datetime('now') WHERE id = ?",
                        (sample["region_name_ar"], row["id"]))
                    if code not in counted_regions:
                        summary["regions_updated"] += 1
            counted_regions.add(code)
            return region_ids[code]

        def ensure_lab(sample: dict) -> Optional[int]:
            code = sample["laboratory_code"]
            if not code:
                return None
            if code in lab_ids:
                return lab_ids[code]
            row = conn.execute(
                "SELECT id, name FROM laboratories WHERE lab_code = ?",
                (code,)).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO laboratories (lab_code, name) VALUES (?, ?)",
                    (code, sample["laboratory_name"]))
                lab_ids[code] = cursor.lastrowid
                if code not in counted_labs:
                    summary["labs_created"] += 1
            else:
                lab_ids[code] = row["id"]
                if (sample["laboratory_name"]
                        and sample["laboratory_name"] != row["name"]):
                    conn.execute(
                        "UPDATE laboratories SET name = ? WHERE id = ?",
                        (sample["laboratory_name"], row["id"]))
                    if code not in counted_labs:
                        summary["labs_updated"] += 1
            counted_labs.add(code)
            return lab_ids[code]

        def ensure_well(sample: dict, region_id: Optional[int]) -> int:
            code = sample["well_code"]
            if code in well_ids:
                return well_ids[code]
            row = conn.execute(
                "SELECT * FROM wells WHERE well_code = ?", (code,)).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO wells (well_code, name_ar, region_id, "
                    "latitude_wgs84, longitude_wgs84, latitude_text, "
                    "longitude_text, coordinate_x, coordinate_y, "
                    "coordinate_system, coordinate_accuracy_m, "
                    "coordinate_source, soil_permeability) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (code, sample["well_name_ar"] or None, region_id,
                     sample["latitude_wgs84"], sample["longitude_wgs84"],
                     sample.get("latitude_text"),
                     sample.get("longitude_text"),
                     sample["coordinate_x"], sample["coordinate_y"],
                     sample["coordinate_system"] or None,
                     sample["coordinate_accuracy_m"],
                     "استيراد ملف" if (sample["latitude_wgs84"] is not None
                                       or sample["coordinate_x"] is not None)
                     else None,
                     sample["soil_permeability"]))
                well_ids[code] = cursor.lastrowid
                if code not in counted_wells:
                    summary["wells_created"] += 1
            else:
                well_ids[code] = row["id"]
                updates: dict[str, Any] = {}
                if sample["well_name_ar"]:
                    updates["name_ar"] = sample["well_name_ar"]
                if region_id is not None:
                    updates["region_id"] = region_id
                if sample["latitude_wgs84"] is not None:
                    updates["latitude_wgs84"] = sample["latitude_wgs84"]
                    updates["longitude_wgs84"] = sample["longitude_wgs84"]
                    updates["latitude_text"] = sample.get("latitude_text")
                    updates["longitude_text"] = sample.get("longitude_text")
                    updates["coordinate_source"] = "استيراد ملف"
                if sample["coordinate_x"] is not None:
                    updates["coordinate_x"] = sample["coordinate_x"]
                    updates["coordinate_y"] = sample["coordinate_y"]
                    updates["coordinate_source"] = "استيراد ملف"
                if sample["coordinate_system"]:
                    updates["coordinate_system"] = sample["coordinate_system"]
                if sample["coordinate_accuracy_m"] is not None:
                    updates["coordinate_accuracy_m"] = sample["coordinate_accuracy_m"]
                if sample["soil_permeability"]:
                    updates["soil_permeability"] = sample["soil_permeability"]
                changed = {
                    key: value for key, value in updates.items()
                    if row[key] != value
                }
                if changed:
                    assignments = ", ".join(f"{key} = ?" for key in changed)
                    conn.execute(
                        f"UPDATE wells SET {assignments}, "
                        "updated_at = datetime('now') WHERE id = ?",
                        (*changed.values(), row["id"]))
                    if code not in counted_wells:
                        summary["wells_updated"] += 1
            counted_wells.add(code)
            return well_ids[code]

        for sample, result in zip(samples, assessments):
            region_id = ensure_region(sample)
            lab_id = ensure_lab(sample)
            well_id = ensure_well(sample, region_id)
            cursor = conn.execute(
                "INSERT INTO samples (sample_code, sample_name, well_id, "
                "sampled_at, analyzed_at, laboratory_id, lab_report_no, "
                "source_type, source_reference, source_row_ref, "
                "source_sheet, import_fingerprint, season_override, "
                "season_year_override, notes_ar) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sample["sample_code"], sample["sample_name"] or None,
                 well_id, sample["sampled_at"] or None,
                 sample["analyzed_at"] or None, lab_id,
                 sample["lab_report_no"] or None, sample["source_type"],
                 sample["source_reference"] or None,
                 (f"{source_name}:{sample['sheet_name']}:{sample['row_no']}"
                  if sample.get("sheet_name")
                  else f"{source_name}:{sample['row_no']}"),
                 sample.get("sheet_name"),
                 _fingerprint(sample),
                 sample["season_override"], sample["season_year_override"],
                 sample["notes_ar"] or None))
            sample_id = cursor.lastrowid

            for measurement in sample["measurements"]:
                conn.execute(
                    "INSERT INTO sample_measurements (sample_id, analyte_code, "
                    "measurement_status, raw_value, raw_value_text, raw_unit, "
                    "detection_limit, value_mg_l, value_meq_l, value_ds_m, "
                    "value_canonical, reference_text) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (sample_id, measurement["analyte_code"],
                     measurement["measurement_status"], measurement["raw_value"],
                     measurement["raw_value_text"], measurement["raw_unit"],
                     measurement["detection_limit"], measurement["value_mg_l"],
                     measurement["value_meq_l"], measurement["value_ds_m"],
                     measurement.get("value_canonical"),
                     measurement.get("reference_text")))

            balance = result["ionic_balance"]
            extra = result["extra_assessments"]
            infiltration = extra.get("fao_infiltration", {})
            snapshot = {
                "inputs": result["_inputs"],
                "soil_permeability": result["_soil_permeability_used"],
                "assume_co3_zero": assume_co3_zero,
            }
            snapshot_json = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
            cursor = conn.execute(
                "INSERT INTO assessment_runs (sample_id, "
                "methodology_version_id, calculator_version, "
                "soil_permeability_used, assume_co3_zero, co3_assumed_zero, "
                "input_snapshot_json, input_snapshot_hash, cations_meq_l, "
                "anions_meq_l, charge_balance_error_percent, "
                "ionic_balance_status, ussl_class, fao_infiltration_code, "
                "fao_infiltration_ar, warnings_json, is_current) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (sample_id, methodology["id"],
                 "irrigation_water_quality.py",
                 result["_soil_permeability_used"],
                 1 if assume_co3_zero else 0,
                 1 if result["co3_assumed_zero"] else 0,
                 snapshot_json,
                 hashlib.sha256(snapshot_json.encode("utf-8")).hexdigest(),
                 balance["cations_meq_l"], balance["anions_meq_l"],
                 balance["charge_balance_error_percent"],
                 balance["status_code"], extra.get("ussl_class"),
                 infiltration.get("classification_code"),
                 infiltration.get("classification_ar"),
                 json.dumps(result["warnings_ar"], ensure_ascii=False)))
            run_id = cursor.lastrowid

            for code in INDICATOR_CODES:
                indicator = result["indicators"][code]
                alternative_value = None
                alternative_label = None
                if code == "na_percent_ssp":
                    alternative_value = indicator.get(
                        "alternative_ssp_eaton_percent")
                    if alternative_value is not None:
                        alternative_label = "SSP بصيغة Eaton (Na فقط)"
                elif code == "pi":
                    alternative_value = indicator.get(
                        "alternative_pi_with_k_percent")
                    if alternative_value is not None:
                        alternative_label = "PI مع K"
                note = indicator.get("note_ar") or indicator.get("definition_ar")
                conn.execute(
                    "INSERT INTO indicator_results (run_id, indicator_code, "
                    "value, unit, classification_code, classification_ar, "
                    "note_ar, alternative_value, alternative_label_ar, "
                    "is_estimated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (run_id, code, indicator["value"], indicator["unit"],
                     indicator["classification_code"],
                     indicator["classification_ar"], note,
                     alternative_value, alternative_label,
                     1 if indicator.get("estimated_from_ec") else 0))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return summary


# ---------------------------------------------------------------------------
# الواجهة العامة وسطر الأوامر
# ---------------------------------------------------------------------------

def import_file(
    csv_path: str | Path, db_path: str | Path, *, dry_run: bool = False,
    schema_path: str | Path = DEFAULT_SCHEMA, assume_co3_zero: bool = False,
    default_ion_unit: str = "mg/L", default_ec_unit: str = "µS/cm",
    multi_sheet_seasons: bool = False,
    sheet_name: Optional[str] = None,
    season_year_default: Optional[int] = None,
    soil_permeability_override: Optional[str] = None,
) -> ImportResult:
    """يتحقق من ملف CSV/Excel كاملًا ثم يستورده ذريًا (أو dry_run).

    الترويسات عربية/فرنسية/إنجليزية أو أعمدة القالب؛ وعند غياب أعمدة
    الوحدات تُستخدم الوحدتان الافتراضيتان المختارتان صراحة وتُظهران
    في جدول المطابقة. مع ``multi_sheet_seasons`` تُقرأ كل أوراق
    المصنف عدا المساعدة، ويُشتق موسم كل ورقة وسنتها من اسمها،
    والعملية ذرية عبر الأوراق كلها.
    """
    if default_ion_unit not in ("mg/L", "meq/L"):
        return ImportResult(ok=False, dry_run=dry_run, errors=[ImportError_(
            None, None,
            f"وحدة العناصر الكبرى الافتراضية غير صالحة: {default_ion_unit!r}")])
    if default_ec_unit not in ("µS/cm", "dS/m", "mS/cm"):
        return ImportResult(ok=False, dry_run=dry_run, errors=[ImportError_(
            None, None,
            f"وحدة الناقلية الافتراضية غير صالحة: {default_ec_unit!r}")])
    csv_path, db_path, schema_path = Path(csv_path), Path(db_path), Path(schema_path)
    errors: list[ImportError_] = []
    warnings_ar: list[str] = []
    if soil_permeability_override not in (None, "low", "medium", "high"):
        return ImportResult(ok=False, dry_run=dry_run, errors=[ImportError_(
            None, None,
            f"نفاذية التربة المفروضة غير صالحة: "
            f"{soil_permeability_override!r}")])
    if season_year_default is not None and not (
            1900 <= season_year_default <= 2100):
        return ImportResult(ok=False, dry_run=dry_run, errors=[ImportError_(
            None, None,
            f"سنة المواسم الافتراضية غير صالحة: {season_year_default!r}")])
    suffix = csv_path.suffix.lower()
    if suffix == ".xlsx":
        rows, header_mapping = _read_xlsx(
            csv_path, errors, multi_sheet_seasons=multi_sheet_seasons,
            sheet_name=sheet_name,
            season_year_default=season_year_default)
    elif suffix == ".csv":
        if multi_sheet_seasons:
            errors.append(ImportError_(
                None, None,
                "وضع «كل موسم في ورقة» خاص بملفات Excel (.xlsx)؛ "
                "ملف CSV ورقة واحدة بموسم من التاريخ/عمود الموسم."))
            rows, header_mapping = [], []
        else:
            rows, header_mapping = _read_csv(csv_path, errors)
    else:
        errors.append(ImportError_(
            None, None,
            "صيغة الملف غير مدعومة؛ الاستيراد يقبل .xlsx أو .csv."))
        rows, header_mapping = [], []
    # CO3/HCO3 متوقعان منفصلين في ملف Djemi (mg/L): غياب عمود أحدهما
    # تنبيه صريح ويبقى غير مقاس، لا صفرًا ولا يُفترض.
    _sheets_present: dict[Optional[str], set] = {}
    for entry in header_mapping:
        if entry["canonical"]:
            _sheets_present.setdefault(entry.get("sheet"), set()).add(
                entry["canonical"])
    for _sheet, _present in _sheets_present.items():
        for _analyte, _label in (("co3", "CO3"), ("hco3", "HCO3")):
            if f"{_analyte}_value" not in _present:
                warnings_ar.append(
                    (f"الورقة «{_sheet}»: " if _sheet else "")
                    + f"لا عمود {_label} في الملف؛ يبقى غير مقاس "
                      "(لا صفر) حتى يرد عموده، فتتعذر المؤشرات "
                      "المعتمدة عليه.")
    present = {entry["canonical"] for entry in header_mapping
               if entry["canonical"]}
    for entry in header_mapping:
        canonical = entry["canonical"] or ""
        if not canonical.endswith("_value"):
            entry["assumed_unit_ar"] = ""
            entry["assumed_unit_en"] = ""
            continue
        analyte = canonical[:-len("_value")]
        unit_column = f"{analyte}_unit"
        if unit_column in present:
            entry["assumed_unit_ar"] = "الوحدة من عمود الوحدة في الملف"
        elif entry.get("unit_hint"):
            entry["assumed_unit_ar"] = (
                f"الوحدة من الترويسة نفسها: {entry['unit_hint']}")
        elif analyte in IONS:
            entry["assumed_unit_ar"] = (
                f"وحدة افتراضية مختارة: {default_ion_unit}")
        elif analyte == "ec":
            entry["assumed_unit_ar"] = (
                f"وحدة افتراضية مختارة: {default_ec_unit}")
        elif analyte == "ph":
            entry["assumed_unit_ar"] = "بلا وحدة"
        elif analyte == "piezometric_level":
            entry["assumed_unit_ar"] = (
                "عمق الماء من سطح الأرض بالمتر (افتراضي مؤكد)")
        else:
            entry["assumed_unit_ar"] = "وحدة افتراضية: mg/L"
        entry["assumed_unit_en"] = translate_text(
            entry["assumed_unit_ar"], "en")
    samples = (
        _validate_rows(rows, errors, warnings_ar,
                       default_ion_unit=default_ion_unit,
                       default_ec_unit=default_ec_unit,
                       soil_permeability_override=soil_permeability_override)
        if rows else [])
    state = (
        _check_against_db(samples, db_path, errors) if samples
        else {"regions": {}, "labs": {}, "wells": {}, "methodology": None}
    )
    if errors:
        return ImportResult(ok=False, dry_run=dry_run, errors=errors,
                            warnings_ar=warnings_ar,
                            header_mapping=header_mapping)

    assessments = [
        _assess_sample(sample, state, assume_co3_zero) for sample in samples
    ]
    summary: dict[str, Any] = {"samples": len(samples)}
    _sheet_groups: dict[tuple, dict[str, Any]] = {}
    for _sample in samples:
        if _sample.get("sheet_name"):
            _key = (_sample["sheet_name"], _sample.get("season_override"),
                    _sample.get("season_year_override"))
            _group = _sheet_groups.setdefault(_key, {
                "sheet": _sample["sheet_name"],
                "season": _sample.get("season_override"),
                "season_year": _sample.get("season_year_override"),
                "samples": 0})
            _group["samples"] += 1
    if _sheet_groups:
        summary["sheets"] = list(_sheet_groups.values())
    _summarize_assessments(samples, assessments, summary)
    if dry_run:
        return ImportResult(ok=True, dry_run=True, warnings_ar=warnings_ar,
                            summary=summary, header_mapping=header_mapping)
    try:
        insert_summary = _insert_all(
            samples, assessments, state, db_path, schema_path,
            csv_path.name, assume_co3_zero)
    except (sqlite3.Error, RuntimeError, OSError) as exc:
        return ImportResult(
            ok=False, dry_run=False, warnings_ar=warnings_ar,
            errors=[ImportError_(
                None, None,
                f"فشل الإدخال وتُراجع عن المعاملة كاملة، فلم يُحفظ شيء: {exc}")],
            header_mapping=header_mapping)
    summary.update(insert_summary)
    return ImportResult(ok=True, dry_run=False, warnings_ar=warnings_ar,
                        summary=summary, header_mapping=header_mapping)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "استيراد عينات مياه الري من Excel/CSV إلى SQLite مع تحقق "
            "كامل وإدخال ذري وحفظ التقييمات."))
    parser.add_argument(
        "input_file",
        help="ملف .xlsx أو .csv (قالب الاستيراد أو ملف Djemi كما هو)")
    parser.add_argument(
        "--multi-sheet-seasons", action="store_true",
        help="كل موسم في ورقة Excel: تُقرأ كل الأوراق عدا المساعدة "
             "(قاموس البيانات/التعليمات) ويُشتق الموسم والسنة من "
             "اسم كل ورقة مثل «صيف 2026» أو «Été 2026»")
    parser.add_argument(
        "--sheet-name", default=None,
        help="اسم ورقة واحدة داخل Excel (الافتراضي أول ورقة)")
    parser.add_argument(
        "--season-year", type=int, default=None,
        help="سنة المواسم الافتراضية عند غياب السنة من اسم الورقة")
    parser.add_argument(
        "--db", required=True,
        help="مسار قاعدة SQLite؛ تُنشأ من schema.sql إن لم توجد")
    parser.add_argument(
        "--schema", default=str(DEFAULT_SCHEMA),
        help="مسار schema.sql لإنشاء قاعدة جديدة (الافتراضي بجانب الأداة)")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="التحقق من الملف فقط دون إدخال أي شيء")
    parser.add_argument(
        "--default-ion-unit", choices=("mg/L", "meq/L"), default="mg/L",
        help="وحدة العناصر الكبرى عند غياب أعمدة الوحدات (الافتراضي mg/L)")
    parser.add_argument(
        "--default-ec-unit", choices=("µS/cm", "dS/m", "mS/cm"),
        default="µS/cm",
        help="وحدة الناقلية عند غياب عمود الوحدة (الافتراضي µS/cm)")
    parser.add_argument(
        "--assume-co3-zero", action="store_true",
        help="معاملة CO3 غير المقاس كصفر في الحساب فقط صراحة "
             "(الافتراضي المعتمد: يبقى غير متاح)")
    parser.add_argument(
        "--lang", choices=("ar", "en"), default="ar",
        help="لغة تقرير الاستيراد ورسائل الأخطاء: ar (الافتراضي) أو en")
    args = parser.parse_args(argv)

    result = import_file(
        args.input_file, args.db, dry_run=args.dry_run,
        schema_path=args.schema, assume_co3_zero=args.assume_co3_zero,
        default_ion_unit=args.default_ion_unit,
        default_ec_unit=args.default_ec_unit,
        multi_sheet_seasons=args.multi_sheet_seasons,
        sheet_name=args.sheet_name,
        season_year_default=args.season_year)
    print(result.report(args.lang),
          file=sys.stdout if result.ok else sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
