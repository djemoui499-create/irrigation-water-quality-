#!/usr/bin/env python3
"""منصة ويب نموذجية لوحدة تقييم جودة مياه الري.

المستخدم يرفع ملف Excel (.xlsx) أو CSV بأعمدة قالب الاستيراد، فتتحقق
المنصة من الملف كله وتستورده ذريًا في قاعدة SQLite مؤقتة خاصة بهذه
العملية فقط (منطق `import_samples.py` نفسه)، وتحسب المؤشرات الـ14
بالحاسبة المعتمدة من Djemi بتاريخ 2026-12-24، وتقدّم تقريرًا مفصلًا:
ملخص وجداول مؤشرات ومخططات USSL/Wilcox/Doneen ومقارنات موسمية وترتيب
آبار وخريطة IDW متى سمحت البيانات، مع تنزيل التقرير PDF وHTML ونتائج
Excel وCSV.

Python القياسية فقط (`http.server`) دون أي مكتبات خارجية أو موارد
خارجية في الصفحات، حتى تعمل على أي استضافة بسيطة. المنفذ من متغير
البيئة PORT (الافتراضي 8000) والمضيف من HOST (الافتراضي 0.0.0.0).

تقبل المنصة أعمدة القالب، وتقبل ملف Djemi كما هو بترويسات عربية/
فرنسية/إنجليزية وبنيته المؤكدة: كل موسم في ورقة Excel منفصلة
(يُشتق الموسم والسنة من اسم الورقة مثل «صيف 2026»/«Été 2026»)،
صفوف أسماء عينات، إحداثيات بئر DMS، بيزومتر هو عمق الماء من سطح
الأرض بالمتر، عوامل فيزيائية (TDS وأكسجين ذائب mg/L وpH وناقلية
µS/cm)، وكل العناصر الكبرى (éléments majeurs) شاملة CO3 وHCO3
منفصلين بوحدة mg/L، مع جدول مطابقة أعمدة لكل ورقة. البورون غير
مقاس في ملفه فيظهر «غير متاح — غير مقاس» ولا يُعامل كصفر، ولا عمود
منطقة عنده فكل الآبار مجموعة واحدة افتراضيًا. آبار الموسمين ليست
متطابقة وعدد العينات يختلف، فالمقارنة الموسمية الرئيسية بتوجيهه على
كل آبار كل موسم كما أُخذت عيناتها لوصف حالة المنطقة الواحدة، ويليها
تحقق تكميلي على الآبار المشتركة فقط لوصف تغيّر الآبار نفسها، مع
تنبيه أن اختلاف مجموعة الآبار قد يؤثر في متوسط كل الآبار. القياسات
الوصفية تُعرض ولا تدخل في مؤشرات الصلاحية الـ14.

حدود صريحة: لا مصادقة مستخدمين بعد، فلا تُعرَّض علنًا قبل إضافة
مصادقة وHTTPS وحدود معدل؛ ولا قاعدة دائمة لكل مستخدم — كل رفع عملية
مستقلة في قاعدة مؤقتة تُحذف بعدها، والنتائج القابلة للتنزيل تبقى في
ذاكرة الخادم مؤقتًا (30 دقيقة) فقط.
"""

from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, unquote, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from analysis import (  # noqa: E402
    available_seasons,
    compare_seasons,
    list_regions,
    map_points,
    rank_wells,
)
from charts import ChartPoint, doneen_chart, ussl_chart, wilcox_chart  # noqa: E402
from generate_analysis_report import (  # noqa: E402
    _legend_html,
    _map_svg,
    _ranking_table,
    _seasonal_comparison_html,
)
from generate_report import INDICATORS, _SEVERITY_CSS, format_value  # noqa: E402
from idw import IDWError, idw_grid  # noqa: E402
from header_aliases import map_headers  # noqa: E402
from i18n import normalize_lang, switcher_html, translate_html, translate_text  # noqa: E402
from sheet_seasons import is_auxiliary_sheet, parse_sheet_season  # noqa: E402
from import_samples import TEMPLATE_COLUMNS, import_file  # noqa: E402
import pdf_export  # noqa: E402
import supabase_client  # noqa: E402
from xlsx_io import (  # noqa: E402
    MAX_XLSX_BYTES,
    XlsxError,
    read_xlsx_dicts,
    sheet_names,
    write_xlsx,
    write_xlsx_workbook,
)

MAX_UPLOAD_BYTES = MAX_XLSX_BYTES            # حد ملف الرفع نفسه
MAX_BODY_BYTES = MAX_UPLOAD_BYTES + 1024 * 1024   # + هامش multipart
RESULT_TTL_SECONDS = 30 * 60
MAX_STORED_RESULTS = 50
TEMPLATE_CSV = SCRIPT_DIR / "sample_import_template.csv"
TEMPLATE_XLSX = SCRIPT_DIR / "sample_import_template.xlsx"
DATA_DICTIONARY_CSV = SCRIPT_DIR / "data-dictionary.csv"
TEMPLATE_CSV_EN = SCRIPT_DIR / "sample_import_template.en.csv"
TEMPLATE_XLSX_EN = SCRIPT_DIR / "sample_import_template.en.xlsx"

PERMEABILITY_AR = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية"}
SEASON_AR = {"summer": "صيفي", "winter": "شتوي"}

_CSS = """
body{font-family:system-ui,"Segoe UI",Tahoma,Arial,sans-serif;margin:0;
background:#f6f7f5;color:#1d2620;line-height:1.75}
main{max-width:980px;margin:0 auto;padding:24px 16px 56px}
h1{font-size:1.65rem;margin-bottom:6px}
h2{font-size:1.25rem;margin-top:36px;border-bottom:2px solid #cfe0d2;
padding-bottom:4px}
h3{font-size:1.05rem;margin-bottom:6px}
.card,.sample{background:#fff;border:1px solid #dfe5df;border-radius:10px;
padding:16px 18px;margin:16px 0}
.notice{background:#fff7e0;border:1px solid #e3cf8a;border-radius:10px;
padding:12px 16px;margin:16px 0}
.errors{background:#fde8e8;border:1px solid #e0a3a3;border-radius:10px;
padding:12px 16px;margin:16px 0}
.warnings{background:#fff3e0;border:1px solid #e8c48a;border-radius:10px;
padding:8px 16px;margin:12px 0}
.note{color:#44524a;font-size:.93rem}
table{width:100%;border-collapse:collapse;background:#fff;margin:12px 0;
font-size:.95rem}
th,td{border:1px solid #dfe5df;padding:6px 10px;text-align:right;
vertical-align:top}
thead th{background:#eef4ee}
td.num,th.num{text-align:left;direction:ltr;font-variant-numeric:tabular-nums}
tr.warn td,tr.warn th{background:#fdf3d7}
tr.bad td,tr.bad th{background:#fbd9d9}
tr.na td,tr.na th{background:#f0f0f0;color:#666}
tr.info td,tr.info th{background:#f4f8fc}
.chart,.map{background:#fff;border:1px solid #dfe5df;border-radius:10px;
padding:12px;margin:16px 0;text-align:center;overflow-x:auto}
.chips .chip{display:inline-block;background:#eef3f8;border-radius:999px;
padding:2px 12px;margin:2px}
.balance{border-radius:6px;padding:6px 12px}
.balance.ok{background:#e3f2e1}.balance.bad{background:#fbd9d9}
.balance.na{background:#eee;color:#555}
.legend{display:flex;flex-wrap:wrap;gap:8px 18px;margin:10px 0}
.legend span::before{content:"";display:inline-block;width:14px;height:14px;
margin-left:6px;border:1px solid #999;background:var(--swatch);
vertical-align:-2px}
a.button,button{display:inline-block;background:#1e6b3a;color:#fff;
border:0;border-radius:8px;padding:9px 20px;font-size:1rem;cursor:pointer;
text-decoration:none;margin:4px 2px}
a.button.secondary{background:#eef3f8;color:#1d2620;border:1px solid #c9d4c9}
label{display:block;margin:12px 0 4px;font-weight:600}
input[type=file],input[type=text],select{font-size:1rem;padding:7px;
max-width:100%}
fieldset{border:1px solid #dfe5df;border-radius:10px;margin:16px 0}
legend{font-weight:700;padding:0 8px}
.check{font-weight:400}
code{direction:ltr;unicode-bidi:embed;background:#eef3f8;padding:0 5px;
border-radius:4px}
dl.meta dt{font-weight:700;float:right;margin-left:8px}
dl.meta dd{margin:0 0 4px}
[dir="ltr"] th,[dir="ltr"] td{text-align:left}
[dir="ltr"] td.num,[dir="ltr"] th.num{text-align:right}
[dir="ltr"] .legend span::before{margin-left:0;margin-right:6px}
[dir="ltr"] dl.meta dt{float:left;margin-left:0;margin-right:8px}
.lang-switcher{margin:0 0 8px}
.lang-switcher a{color:#1e6b3a;text-decoration:none}
""".strip() + "\n" + pdf_export.PRINT_CSS


def _esc(text: Any) -> str:
    return html.escape("" if text is None else str(text), quote=True)


def _page(title: str, body: str, lang: str = "ar",
          protected: Optional[list[str]] = None) -> str:
    lang = normalize_lang(lang)
    if lang == "en":
        title = translate_text(title, "en")
        placeholders: dict[str, str] = {}
        for index, name in enumerate(
                sorted({n for n in (protected or []) if n},
                       key=len, reverse=True)):
            token = f"\ue000{index}\ue001"
            if name in body:
                placeholders[token] = name
                body = body.replace(name, token)
        body = translate_html(body, "en")
        for token, name in placeholders.items():
            body = body.replace(token, name)
    return f"""<!DOCTYPE html>
<html lang="{lang}" dir="{'ltr' if lang == 'en' else 'rtl'}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)}</title>
<style>
{_CSS if lang == "ar" else _CSS.replace(
    'content: "صفحة " counter(page) " من " counter(pages);',
    'content: "Page " counter(page) " of " counter(pages);')}
</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# قالب Excel
# ---------------------------------------------------------------------------

def _typed_template_value(text: str) -> Any:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    try:
        number = float(text)
    except ValueError:
        return text
    return int(number) if number.is_integer() else number


# ترويسات قريبة من بنية ملف Djemi المؤكدة
DJEMI_TEMPLATE_HEADERS = [
    "Échantillon", "Latitude", "Longitude",
    "Niveau piézométrique (m)", "TDS (mg/L)", "Oxygène dissous (mg/L)",
    "pH", "Conductivité électrique (µS/cm)",
    "Ca2+ (mg/L)", "Mg2+ (mg/L)", "Na+ (mg/L)", "K+ (mg/L)",
    "CO3-- (mg/L)", "HCO3- (mg/L)", "Cl- (mg/L)", "SO4-- (mg/L)",
    "Remarques",
]


def build_template_xlsx() -> bytes:
    """قالب Excel ببنية Djemi: ورقة لكل موسم + ورقة قاموس بيانات.

    ورقتا مثال «صيف 2026» و«شتاء 2026» بترويسات فرنسية قريبة من
    وصفه، وإحداثيات DMS، وبيزومتر عمقًا من سطح الأرض بالمتر،
    وعناصر كبرى mg/L شاملة CO3 وHCO3 منفصلين. أسماء العينات نفسها
    في الورقتين (البئر نفسه في موسمين). صفوف المثال موسومة صراحة
    أنها مثال لا بيانات حقيقية.
    """
    def example_rows(piezo_1: float, piezo_2: float) -> list[list[Any]]:
        note = "مثال توضيحي فقط — ليست بيانات حقيقية؛ احذف الصف أو استبدله"
        return [
            DJEMI_TEMPLATE_HEADERS,
            ["مثال-1", "36°45'30\"N", "3°10'15\"E", piezo_1, 512, 6.8,
             7.4, 800, 40.08, 12.15, 45.98, 3.91, 0, 122.04, 70.90,
             52.83, note],
            ["مثال-2", "36°44'10\"N", "3°12'40\"E", piezo_2, 640, 6.2,
             7.6, 1000, 60.12, 18.23, 68.97, 5.87, 0, 183.06, 106.35,
             72.05, note],
        ]

    sheets: list[tuple[str, list[list[Any]]]] = [
        ("صيف 2026", example_rows(12.5, 15.0)),
        ("شتاء 2026", example_rows(10.0, 12.8)),
    ]
    if DATA_DICTIONARY_CSV.is_file():
        with DATA_DICTIONARY_CSV.open(newline="", encoding="utf-8-sig") as handle:
            sheets.append(("قاموس البيانات", list(csv.reader(handle))))
    return write_xlsx_workbook(sheets)


# ---------------------------------------------------------------------------
# معالجة الرفع
# ---------------------------------------------------------------------------

class UploadError(ValueError):
    """أخطاء رفع/تحقق عربية، بلا أي إدخال جزئي."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("؛ ".join(errors))
        self.errors = errors


def _rows_from_csv(data: bytes) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadError([
            "ترميز ملف CSV ليس UTF-8؛ احفظه بترميز UTF-8 ثم أعد الرفع، "
            "أو ارفع ملف Excel (.xlsx) مباشرة."]) from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise UploadError(["ملف CSV فارغ أو بلا صف عناوين."])
    headers = [(name or "").strip() for name in reader.fieldnames]
    rows: list[tuple[int, dict[str, str]]] = []
    for row_number, raw in enumerate(reader, start=2):
        if raw is None:
            continue
        if None in raw and raw[None]:
            raise UploadError([
                f"الصف {row_number}: عدد القيم أكبر من عدد الأعمدة."])
        row = {(key.strip() if key else key): (value or "")
               for key, value in raw.items() if key is not None}
        if all(not value.strip() for value in row.values()):
            continue
        rows.append((row_number, row))
    if not rows:
        raise UploadError(["لا توجد صفوف بيانات في ملف CSV."])
    return headers, rows


def _rows_from_upload(
    data: bytes, filename: str, sheet_name: Optional[str],
) -> tuple[str, list[str], list[tuple[int, dict[str, str]]]]:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".xlsx":
        if not data.startswith(b"PK"):
            raise UploadError([
                "الملف المرفوع لا يبدو مصنّف Excel (.xlsx) صالحًا؛ "
                "تأكد من الصيغة ثم أعد الرفع."])
        try:
            sheet, headers, rows = read_xlsx_dicts(
                data, sheet_name=sheet_name or None)
        except XlsxError as exc:
            raise UploadError([str(exc)]) from exc
        return f"ورقة «{sheet}»", headers, rows
    if suffix == ".csv":
        headers, rows = _rows_from_csv(data)
        return "ملف CSV", headers, rows
    raise UploadError([
        "صيغة الملف غير مدعومة؛ ارفع ملف Excel بصيغة .xlsx أو ملف .csv "
        "بأعمدة قالب الاستيراد."])


def _write_temp_csv(path: Path, headers: list[str],
                    rows: list[tuple[int, dict[str, str]]]) -> None:
    """يكتب CSV مؤقتًا مع الحفاظ على أرقام الصفوف الأصلية لرسائل الأخطاء."""
    by_number = dict(rows)
    last = max(by_number) if by_number else 1
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers,
                                extrasaction="ignore")
        writer.writeheader()
        for row_number in range(2, last + 1):
            row = by_number.get(row_number)
            writer.writerow(row if row is not None
                            else {header: "" for header in headers})


# ---------------------------------------------------------------------------
# قراءة النتائج من قاعدة العملية المؤقتة وبناء التقرير
# ---------------------------------------------------------------------------

def _load_results(db_path: Path) -> list[dict[str, Any]]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        samples = [dict(row) for row in conn.execute(
            """
            SELECT s.sample_code, s.sample_name, s.sampled_at, s.analyzed_at,
                   s.source_sheet,
                   s.season_code, s.season_year, s.lab_report_no,
                   w.well_code, w.name_ar AS well_name_ar,
                   w.latitude_wgs84, w.longitude_wgs84,
                   w.latitude_text, w.longitude_text,
                   w.coordinate_x, w.coordinate_y, w.coordinate_system,
                   reg.region_code, reg.name_ar AS region_name_ar,
                   r.ussl_class, r.fao_infiltration_ar,
                   r.charge_balance_error_percent, r.ionic_balance_status,
                   r.cations_meq_l, r.anions_meq_l, r.warnings_json,
                   r.soil_permeability_used, r.co3_assumed_zero,
                   mv.version_code AS methodology_version
            FROM samples s
            JOIN wells w ON w.id = s.well_id
            LEFT JOIN regions reg ON reg.id = w.region_id
            JOIN assessment_runs r ON r.sample_id = s.id AND r.is_current = 1
            JOIN methodology_versions mv ON mv.id = r.methodology_version_id
            ORDER BY s.season_year, s.season_code, s.sample_name, s.sample_code
            """)]
        for sample in samples:
            sample["indicators"] = {
                row["indicator_code"]: dict(row)
                for row in conn.execute(
                    """
                    SELECT ir.indicator_code, ir.value, ir.unit,
                           ir.classification_code, ir.classification_ar,
                           ir.note_ar, ir.alternative_value,
                           ir.alternative_label_ar, ir.is_estimated
                    FROM indicator_results ir
                    JOIN assessment_runs r ON r.id = ir.run_id
                    JOIN samples s ON s.id = r.sample_id
                    WHERE s.sample_code = ? AND r.is_current = 1
                    """, (sample["sample_code"],))
            }
            sample["descriptive"] = {
                row["analyte_code"]: dict(row)
                for row in conn.execute(
                    """
                    SELECT m.analyte_code, m.measurement_status,
                           m.raw_value, m.raw_value_text, m.raw_unit,
                           m.value_canonical, m.value_mg_l, m.value_ds_m,
                           m.reference_text
                    FROM sample_measurements m
                    JOIN samples s ON s.id = m.sample_id
                    WHERE s.sample_code = ?
                      AND m.analyte_code IN
                          ('ph', 'dissolved_oxygen', 'piezometric_level',
                           'tds', 'ec')
                    """, (sample["sample_code"],))
            }
            sample["measurements_meq"] = {
                row["analyte_code"]: row["value_meq_l"]
                for row in conn.execute(
                    """
                    SELECT m.analyte_code, m.value_meq_l
                    FROM sample_measurements m
                    JOIN samples s ON s.id = m.sample_id
                    WHERE s.sample_code = ?
                    """, (sample["sample_code"],))
            }
            try:
                sample["warnings_ar"] = json.loads(
                    sample.pop("warnings_json") or "[]")
            except (TypeError, ValueError):
                sample["warnings_ar"] = []
        return samples
    finally:
        conn.close()


def _indicator_value(sample: dict[str, Any], code: str) -> Optional[float]:
    entry = sample["indicators"].get(code)
    return entry["value"] if entry else None


def _total_cations(sample: dict[str, Any]) -> Optional[float]:
    values = [sample["measurements_meq"].get(ion)
              for ion in ("ca", "mg", "na", "k")]
    if any(value is None for value in values):
        return None
    return sum(values)


def _physical_table(sample: dict[str, Any]) -> str:
    """جدول القياسات الفيزيائية والبيزومتر الوصفية لعينة واحدة."""
    descriptive = sample.get("descriptive") or {}
    specs = [
        ("piezometric_level", "عمق الماء من سطح الأرض (بيزومتر)"),
        ("ph", "الحموضة pH"),
        ("dissolved_oxygen", "الأكسجين الذائب"),
        ("tds", "المواد الذائبة TDS"),
        ("ec", "الناقلية الكهربائية EC"),
    ]
    rows = []
    for code, name_ar in specs:
        entry = descriptive.get(code) or {}
        status = entry.get("measurement_status")
        if status != "measured":
            value_text = ("دون حد الكشف: " + str(entry.get("raw_value_text"))
                          if status == "below_detection_limit"
                          else "غير مقاس")
            rows.append(
                f'<tr class="na"><th scope="row">{_esc(name_ar)}</th>'
                f'<td class="num">{_esc(value_text)}</td><td>—</td>'
                "<td>قياس وصفي</td></tr>")
            continue
        raw = format_value(entry.get("raw_value"))
        unit = entry.get("raw_unit") or "—"
        notes = []
        if code == "piezometric_level":
            notes.append(
                f"المرجع: {entry.get('reference_text') or 'عمق الماء من سطح الأرض'}"
                "؛ زيادة العمق تعني انخفاض المنسوب")
            if entry.get("value_canonical") is not None:
                notes.append(
                    f"العمق موحّدًا: {format_value(entry['value_canonical'])} m")
        elif code == "ph":
            value = entry.get("value_canonical")
            if value is not None and not 6.5 <= value <= 8.4:
                notes.append(
                    "خارج المدى المعتاد وصفيًا لمياه الري 6.5–8.4 "
                    "(FAO Ayers & Westcot، نطاق معتاد لا حكم صلاحية)")
            else:
                notes.append(
                    "ضمن المدى المعتاد وصفيًا 6.5–8.4 (FAO، لا حكم)")
        elif code == "dissolved_oxygen":
            if entry.get("value_canonical") is not None:
                notes.append(
                    f"موحّدًا: {format_value(entry['value_canonical'])} mg/L")
        elif code == "ec":
            if entry.get("value_ds_m") is not None:
                notes.append(
                    f"موحّدًا: {format_value(entry['value_ds_m'])} dS/m")
        rows.append(
            f'<tr class="info"><th scope="row">{_esc(name_ar)}</th>'
            f'<td class="num">{_esc(raw)}</td><td>{_esc(unit)}</td>'
            f"<td>{_esc('؛ '.join(notes) or 'قياس وصفي')}</td></tr>")
    return f"""<h4>القياسات الفيزيائية وعمق البيزومتر (وصفية)</h4>
<p class="note">هذه القياسات تُعرض كما وردت ولا تدخل في مؤشرات
الصلاحية الـ14، ولا عتبات حكم مخترعة لها.</p>
<table>
<thead><tr><th>القياس</th><th>القيمة كما وردت</th><th>الوحدة</th>
<th>ملاحظة</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody>
</table>"""


def _sample_section(sample: dict[str, Any]) -> str:
    rows = []
    for code, name_ar in INDICATORS:
        entry = sample["indicators"].get(code, {})
        css = _SEVERITY_CSS.get(entry.get("classification_code", ""), "info")
        value = format_value(entry.get("value"))
        if entry.get("is_estimated"):
            value += " (مقدّر من EC)"
        unit = entry.get("unit") or "—"
        if unit == "dimensionless":
            unit = "—"
        detail = entry.get("classification_ar") or "غير متاح"
        if code == "boron" and entry.get("value") is None:
            detail = "غير متاح — غير مقاس"
        notes = []
        if entry.get("note_ar") and not (
                code == "boron" and entry.get("value") is None):
            notes.append(entry["note_ar"])
        if entry.get("alternative_value") is not None:
            notes.append(
                f"{entry.get('alternative_label_ar') or 'بديل'}: "
                f"{format_value(entry['alternative_value'])}")
        if notes:
            detail += '<div class="note">' + _esc("؛ ".join(notes)) + "</div>"
        rows.append(
            f'<tr class="{css}"><th scope="row">{_esc(name_ar)}</th>'
            f'<td class="num">{_esc(value)}</td><td>{_esc(unit)}</td>'
            f"<td>{detail}</td></tr>")
    season = SEASON_AR.get(sample["season_code"], sample["season_code"])
    chips = [
        f"البئر: {sample['well_code']}"
        + (f" — {sample['well_name_ar']}" if sample["well_name_ar"] else ""),
        ("المنطقة: " + str(sample['region_name_ar'] or sample['region_code'])
         if sample['region_name_ar'] or sample['region_code']
         else "لا عمود منطقة في الملف — كل الآبار مجموعة واحدة"),
        f"تاريخ الأخذ: {sample['sampled_at'] or 'غير مذكور في الملف'}",
        *([f"ورقة المصدر: {sample['source_sheet']}"]
          if sample.get("source_sheet") else []),
        ("الموسم: غير محدد (لا تاريخ/موسم في الملف)"
         if not sample["season_code"]
         else f"الموسم: {season} {sample['season_year']}"),
        f"فئة USSL: {sample['ussl_class'] or 'غير متاحة'}",
        f"قيد النفاذية FAO: {sample['fao_infiltration_ar'] or 'غير متاح'}",
        "نفاذية التربة المستخدمة: "
        + PERMEABILITY_AR.get(sample["soil_permeability_used"],
                              sample["soil_permeability_used"]),
    ]
    if sample.get("latitude_wgs84") is not None:
        chips.append(
            "الإحداثيات: "
            f"{sample['latitude_wgs84']:.6f}, "
            f"{sample['longitude_wgs84']:.6f} (درجات عشرية)"
            + (f"؛ كما وردت: {sample['latitude_text']}، "
               f"{sample['longitude_text']}"
               if sample.get("latitude_text")
               and sample["latitude_text"] != sample.get("longitude_text")
               else (f"؛ كما وردت: {sample['latitude_text']}"
                     if sample.get("latitude_text") else "")))
    if sample.get("coordinate_x") is not None:
        chips.append(
            f"إحداثيات إسقاطية X/Y: {format_value(sample['coordinate_x'])}, "
            f"{format_value(sample['coordinate_y'])}"
            + (f" بنظام «{sample['coordinate_system']}»"
               if sample.get("coordinate_system")
               else " دون نظام إسقاط مذكور")
            + " — خريطة IDW تحتاج معرفة نظام الإسقاط لتحويلها")
    if sample["co3_assumed_zero"]:
        chips.append("عومل CO₃ الناقص كصفر بخيار صريح")
    chips_html = "".join(f'<span class="chip">{_esc(chip)}</span>'
                         for chip in chips)
    error = sample["charge_balance_error_percent"]
    status = sample["ionic_balance_status"]
    if error is None:
        balance_text = ("الاتزان الأيوني: غير محسوب — بيانات الأيونات "
                        "الرئيسية ناقصة أو مجموعها صفر.")
        balance_css = "na"
    else:
        balance_text = (
            f"الاتزان الأيوني: خطأ {format_value(error)}% "
            f"({status or '—'})؛ كاتيونات "
            f"{format_value(sample['cations_meq_l'])} وأنيونات "
            f"{format_value(sample['anions_meq_l'])} meq/L.")
        balance_css = "bad" if status == "warning" else "ok"
    warnings_html = ""
    if sample["warnings_ar"]:
        items = "".join(f"<li>{_esc(w)}</li>" for w in sample["warnings_ar"])
        warnings_html = f'<div class="warnings"><ul>{items}</ul></div>'
    return f"""<section class="sample">
<h3>عينة {_esc(sample.get('sample_name') or sample['sample_code'])}</h3>
<p class="chips">{chips_html}</p>
<p class="balance {balance_css}">{_esc(balance_text)}</p>
{warnings_html}
{_physical_table(sample)}
<h4>مؤشرات الصلاحية الـ14</h4>
<table>
<thead><tr><th>المؤشر</th><th>القيمة</th><th>الوحدة</th>
<th>التصنيف المعتمد</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
</section>"""


def _excluded_note(chart: Any) -> str:
    if not chart.excluded:
        return '<p class="note">كل العينات مرسومة في هذا المخطط.</p>'
    items = "؛ ".join(f"{e.label} — {e.reason_ar}" for e in chart.excluded)
    return f'<p class="note">لم تُرسم في هذا المخطط: {_esc(items)}</p>'


def _season_label(season_code: Optional[str], season_year: Any) -> str:
    name = {"summer": "صيف", "winter": "شتاء"}.get(
        season_code or "", season_code or "موسم غير محدد")
    return f"{name} {season_year}" if season_year else name


def _map_section(db_path: Path, season: dict[str, Any],
                 soil_permeability: str) -> str:
    """خريطة IDW لموسم واحد، أو سبب تعذرها صراحة."""
    label = _season_label(season["season_code"], season["season_year"])
    title = f"<h2>خريطة الاستيفاء IDW — EC ({label})</h2>"
    try:
        points_data = map_points(
            db_path, indicator="ec", season_code=season["season_code"],
            season_year=season["season_year"], region_code=None,
            aggregation="latest")
    except ValueError as exc:
        return title + f'<div class="warnings"><p>غير متاحة: {_esc(exc)}</p></div>'
    warnings = list(points_data["warnings_ar"])
    try:
        grid = idw_grid(points_data["points"], nx=48, ny=36, power=2.0)
    except IDWError as exc:
        map_html = (f'<div class="warnings"><p><b>لا خريطة:</b> '
                    f"{_esc(exc)}</p></div>")
    else:
        warnings.extend(w for w in grid["warnings_ar"] if w not in warnings)
        map_html = (
            f'<div class="map">{_map_svg(grid, "ec", soil_permeability)}</div>'
            f"<p class=\"note\">امتداد الآبار "
            f"{grid['extent_width_m'] / 1000:.1f} × "
            f"{grid['extent_height_m'] / 1000:.1f} كم، أسّ IDW ‏2، إسقاط "
            "متري محلي تقريبي. الدوائر مواقع الآبار وقيمها، والألوان بينها "
            "تقديرات استيفاء لا قياسات.</p>")
    excluded_html = ""
    if points_data["excluded"]:
        items = "".join(
            f"<li>{_esc(item['well_code'])}: {_esc(item['reason_ar'])}</li>"
            for item in points_data["excluded"])
        excluded_html = f"<p>آبار مستبعدة من الخريطة:</p><ul>{items}</ul>"
    warnings_html = ""
    if warnings:
        items = "".join(f"<li>{_esc(w)}</li>" for w in warnings)
        warnings_html = (f'<div class="warnings"><p><b>تحذيرات الخريطة:'
                         f"</b></p><ul>{items}</ul></div>")
    season_wells_note = (
        f'<p class="note">آبار {label} المستخدمة في هذه الخريطة: '
        f"{len(points_data['points'])} بئرًا"
        + (f"، والمستبعدة {len(points_data['excluded'])} بأسبابها أدناه"
           if points_data["excluded"] else "")
        + ". كل خريطة تستخدم آبار موسمها كما أُخذت عيناتها؛ واختلاف "
          "مجموعة الآبار وعددها بين الموسمين يؤثر في مقارنة "
          "الخريطتين، فلا تُقرأ فروق السطح وحده دليل تغير زمني دون "
          "مراجعة التحقق التكميلي على الآبار المشتركة.</p>")
    return (title + _legend_html("ec", soil_permeability) + map_html
            + season_wells_note + warnings_html + excluded_html
            + '<p class="note">قيم IDW تقديرات بين الآبار لا قياسات، '
              "وتضعف خارج مضلّع الآبار ومع قلة عددها؛ راجع قيم الآبار "
              "نفسها قبل أي قرار.</p>")


def _analysis_sections(db_path: Path, soil_permeability: str) -> str:
    """مقارنة موسمية تلقائية وترتيب وخرائط لكل موسم، أو أسباب التعذر.

    المقارنة على كل الآبار (ملف Djemi قد لا يحوي عمود منطقة)، بين
    شتاء وصيف أحدث سنة موسمية فيهما الموسمان معًا.
    """
    sections: list[str] = []
    try:
        seasons = available_seasons(db_path)
    except Exception as exc:  # قاعدة مؤقتة من إنشائنا؛ لا نكسر التقرير
        return (f'<div class="warnings"><p>تعذّر قسم المقارنات والخرائط: '
                f"{_esc(exc)}</p></div>")
    if not seasons:
        return ('<h2 class="page-break">المقارنة الموسمية والخرائط</h2>'
                '<div class="warnings"><p>غير متاحة: لا مواسم معروفة '
                "في البيانات (لا تاريخ أخذ ولا أوراق مواسم). في وضع "
                "«كل موسم في ورقة» سمِّ الأوراق مثل «صيف 2026» و"
                "«شتاء 2026».</p></div>")

    # مقارنة موسمية تلقائية: أحدث سنة فيها الموسمان، على كل الآبار
    season_keys = {(s["season_code"], s["season_year"]) for s in seasons}
    comparison_html = None
    for year in sorted({y for _c, y in season_keys}, reverse=True):
        if ("winter", year) not in season_keys or \
                ("summer", year) not in season_keys:
            continue
        try:
            comparison = compare_seasons(
                db_path, season_year=year, region_code=None,
                season_a="winter", season_b="summer",
                aggregation="latest")
        except ValueError:
            continue
        if any(row["difference"] is not None
               for row in comparison["rows"]):
            comparison_html = (
                f"<h2>المقارنة الموسمية — كل آبار كل موسم ({year})</h2>"
                f"<p class=\"note\">شتاء {year} مقابل صيف {year}؛ "
                f"{_esc(comparison['aggregation_ar'])}. المقارنة "
                "الرئيسية على كل آبار كل موسم كما أُخذت عيناتها بما "
                "أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار "
                "المشتركة فقط. غير المتاح يبقى غير متاح ولا يُعامل "
                "كصفر، والبورون غير المقاس «غير متاح — غير مقاس». "
                "عمق البيزومتر من سطح الأرض بالمتر: زيادة العمق تعني "
                "انخفاض المنسوب.</p>"
                + _seasonal_comparison_html(comparison))
            break
    sections.append(comparison_html or (
        "<h2>المقارنة الموسمية</h2>"
        '<div class="warnings"><p>غير متاحة في هذا الرفع: تحتاج عينات '
        "شتوية وصيفية من السنة الموسمية نفسها (شتاء السنة يمتد من "
        "تشرين الثاني إلى نيسان التالي).</p></div>"))

    # ترتيب آبار أحدث موسم، مؤشر EC، على كل الآبار
    latest = seasons[0]
    label = _season_label(latest["season_code"], latest["season_year"])
    try:
        ranking = rank_wells(
            db_path, region_code=None, indicator="ec",
            season_code=latest["season_code"],
            season_year=latest["season_year"], aggregation="latest")
        sections.append(
            f"<h2>ترتيب الآبار — EC ({label})</h2>"
            + _ranking_table(ranking))
    except ValueError as exc:
        sections.append(
            "<h2>ترتيب الآبار</h2>"
            f'<div class="warnings"><p>غير متاح: {_esc(exc)}</p></div>')

    # خريطة لكل موسم متاح (بحد أقصى أربعة مواسم في التقرير الواحد)
    for season in seasons[:4]:
        sections.append(_map_section(db_path, season, soil_permeability))
    if len(seasons) > 4:
        sections.append(
            '<p class="note">عُرضت خرائط أحدث أربعة مواسم فقط؛ '
            "بقية المواسم في جداول النتائج المنزلة.</p>")
    return "\n".join(sections)



def _results_table(samples: list[dict[str, Any]], lang: str = "ar") -> tuple[list[str], list[dict[str, Any]]]:
    headers = [
        "sample_code", "sample_name", "well_code", "well_name_ar",
        "region_code", "region_name_ar", "sampled_at", "season_code",
        "season_year", "source_sheet", "latitude_wgs84", "longitude_wgs84",
        "latitude_text", "longitude_text", "coordinate_x",
        "coordinate_y", "coordinate_system",
        "piezometric_value", "piezometric_unit", "piezometric_reference",
        "piezometric_m", "piezometric_depth_m", "ph",
        "dissolved_oxygen_mg_l",
        "ussl_class", "fao_infiltration_ar", "ionic_balance_status",
        "charge_balance_error_percent", "soil_permeability_used",
        "methodology_version",
    ]
    suffix = "en" if normalize_lang(lang) == "en" else "ar"
    if suffix == "en":
        headers = [h.replace("fao_infiltration_ar", "fao_infiltration_en")
                   for h in headers]
    for code, _name in INDICATORS:
        headers += [f"{code}_value", f"{code}_unit",
                    f"{code}_classification_{suffix}"]
    rows = []
    for sample in samples:
        row: dict[str, Any] = {
            key: sample.get(key) for key in headers
            if not key.endswith(("_value", "_unit", "_classification_ar",
                                   "_classification_en"))
            or key in ("piezometric_value", "piezometric_unit")
        }
        descriptive = sample.get("descriptive") or {}
        piezo = descriptive.get("piezometric_level") or {}
        row["piezometric_value"] = piezo.get("raw_value")
        row["piezometric_unit"] = piezo.get("raw_unit")
        row["piezometric_reference"] = (
            translate_text(piezo.get("reference_text"), "en")
            if suffix == "en" else piezo.get("reference_text"))
        row["piezometric_m"] = piezo.get("value_canonical")
        row["piezometric_depth_m"] = piezo.get("value_canonical")
        row["ph"] = (descriptive.get("ph") or {}).get("value_canonical")
        row["dissolved_oxygen_mg_l"] = (
            descriptive.get("dissolved_oxygen") or {}).get("value_canonical")
        for code, _name in INDICATORS:
            entry = sample["indicators"].get(code, {})
            row[f"{code}_value"] = entry.get("value")
            row[f"{code}_unit"] = entry.get("unit")
            row[f"{code}_classification_{suffix}"] = (
                translate_text(entry.get("classification_ar"), "en")
                if suffix == "en" else entry.get("classification_ar"))
        if suffix == "en":
            row["fao_infiltration_en"] = translate_text(
                sample.get("fao_infiltration_ar"), "en")
        rows.append(row)
    return headers, rows


def _results_csv(samples: list[dict[str, Any]], lang: str = "ar") -> bytes:
    headers, rows = _results_table(samples, lang)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def _results_xlsx(samples: list[dict[str, Any]], lang: str = "ar") -> bytes:
    headers, rows = _results_table(samples, lang)
    table = [headers] + [[row.get(header) for header in headers]
                          for row in rows]
    return write_xlsx(
        table, sheet_name="Results" if normalize_lang(lang) == "en" else "النتائج")


def build_report(
    db_path: Path,
    samples: list[dict[str, Any]],
    *,
    filename: str,
    source_label: str,
    import_summary_ar: str,
    assume_co3_zero: bool,
    permeability_option: str,
    download_base: Optional[str] = None,
    header_mapping: Optional[list[dict[str, Any]]] = None,
    default_ion_unit: str = "mg/L",
    default_ec_unit: str = "µS/cm",
    lang: str = "ar",
    supabase_note_ar: str = "",
) -> str:
    wells = sorted({s["well_code"] for s in samples})
    regions = sorted({s["region_code"] for s in samples if s["region_code"]})
    seasons = sorted({
        _season_label(s["season_code"], s["season_year"])
        for s in samples if s["season_code"]})
    mapping_html = ""
    if header_mapping:
        mapping_rows = "".join(
            f"<tr><td>{_esc(entry.get('sheet') or '—')}</td>"
            f"<td>{_esc(entry.get('source') or '(بلا ترويسة)')}</td>"
            f"<td>{_esc(entry.get('label_ar'))} "
            f"(<code>{_esc(entry.get('canonical') or 'يُتجاهل')}</code>)</td>"
            f"<td>{_esc(entry.get('assumed_unit_ar') or '—')}</td></tr>"
            for entry in header_mapping)
        mapping_html = f"""<div class="card">
<h2 style="margin-top:0">مطابقة أعمدة الملف</h2>
<p class="note">عمود الملف ← الحقل المعتمد والوحدة المفترضة عند
غياب عمود وحدة. الوحدات الافتراضية المختارة لهذا الرفع: العناصر
الكبرى {_esc(default_ion_unit)}، الناقلية {_esc(default_ec_unit)}،
الأكسجين الذائب mg/L، وعمق البيزومتر من سطح الأرض بالمتر، وpH
بلا وحدة. العناصر الكبرى شاملة CO3 وHCO3 منفصلين. البورون غير
مقاس ولا عمود منطقة في ملف Djemi؛ دعمهما اختياري لملفات أخرى.</p>
<table>
<thead><tr><th>الورقة</th><th>عمود الملف</th><th>الحقل المعتمد</th>
<th>الوحدة المفترضة</th></tr></thead>
<tbody>{mapping_rows}</tbody>
</table>
</div>"""
    methodology = samples[0]["methodology_version"] if samples else "—"
    permeability_ar = (
        "حسب ملف الرفع لكل بئر (الافتراضي منخفضة عند غيابها)"
        if permeability_option == "file"
        else f"{PERMEABILITY_AR[permeability_option]} "
             f"({permeability_option}) مطبّقة على كل عينات هذا الرفع")
    downloads = ""
    if download_base:
        downloads = f"""<div class="card downloads"><h2 style="margin-top:0">تنزيل النتائج</h2>
<p>
<a class="button" href="{_esc(download_base)}/report.pdf">تحميل التقرير PDF</a>
<a class="button" href="{_esc(download_base)}/report.html">التقرير HTML</a>
<a class="button" href="{_esc(download_base)}/results.xlsx">النتائج Excel</a>
<a class="button" href="{_esc(download_base)}/results.csv">النتائج CSV</a>
</p>
<p class="note">يُولَّد PDF من هذا التقرير المفصل نفسه بعد إنهاء
الحسابات. إن تعذّر توليده في بيئة الاستضافة ظهرت رسالة وبديل طباعة
التقرير HTML من المتصفح (Ctrl+P ثم حفظ PDF). روابط التنزيل مؤقتة
وتبقى في ذاكرة الخادم حتى
{RESULT_TTL_SECONDS // 60} دقيقة؛ نزّل ما تحتاجه الآن. الملف المرفوع
نفسه لا يُحفظ دائمًا.</p></div>"""

    # ملخص لكل موسم/ورقة
    _season_groups: dict[tuple, list[dict[str, Any]]] = {}
    for _sample in samples:
        _key = (_sample.get("season_code"), _sample.get("season_year"),
                _sample.get("source_sheet"))
        _season_groups.setdefault(_key, []).append(_sample)
    _season_rows = []
    for (_code, _year, _sheet), _group in sorted(
            _season_groups.items(),
            key=lambda item: (item[0][1] or 0, item[0][0] or "")):
        _well_names = sorted({
            str(g.get("sample_name") or g["well_code"]) for g in _group})
        _season_rows.append(
            f"<tr><td>{_esc(_season_label(_code, _year))}</td>"
            f"<td>{_esc(_sheet or '—')}</td>"
            f'<td class="num">{len(_group)}</td>'
            f'<td class="num">{len({g["well_code"] for g in _group})}</td>'
            f"<td>{_esc('، '.join(_well_names))}</td></tr>")
    season_summary_html = f"""<div class="card">
<h2 style="margin-top:0">ملخص المواسم</h2>
<table>
<thead><tr><th>الموسم</th><th>ورقة المصدر</th><th>عدد العينات</th>
<th>عدد الآبار</th><th>الآبار المأخوذة عيناتها في هذا الموسم</th></tr></thead>
<tbody>{''.join(_season_rows)}</tbody>
</table>
<p class="note">آبار الموسمين ليست متطابقة وعدد العينات يختلف.
المقارنة الموسمية الرئيسية أدناه على كل آبار كل موسم كما أُخذت
عيناتها بما أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار
المشتركة فقط؛ واختلاف مجموعة الآبار قد يؤثر في متوسط كل الآبار
حتى داخل منطقة واحدة. عمق البيزومتر من سطح الأرض بالمتر؛ زيادة
العمق تعني انخفاض منسوب الماء.</p>
</div>"""
    ussl = ussl_chart(
        ChartPoint(s["sample_code"], _indicator_value(s, "ec"),
                   _indicator_value(s, "sar")) for s in samples)
    wilcox = wilcox_chart(
        ChartPoint(s["sample_code"], _indicator_value(s, "ec"),
                   _indicator_value(s, "na_percent_ssp")) for s in samples)
    doneen = doneen_chart(
        ChartPoint(s["sample_code"], _total_cations(s),
                   _indicator_value(s, "pi")) for s in samples)
    sample_sections = "\n".join(_sample_section(s) for s in samples)
    map_permeability = (permeability_option
                        if permeability_option in PERMEABILITY_AR else "low")
    analysis_html = _analysis_sections(db_path, map_permeability)

    body = f"""
<h1>تقرير تقييم جودة مياه الري</h1>
<div class="notice"><p>التصنيفات وفق التعريفات المعتمدة من Djemi بتاريخ
2026-12-24، وهي قيود على الاستخدام لكل مؤشر على حدة، لا حكم إجمالي
بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة
(الغسل والصرف وطريقة الري). الكبريتات بلا عتبة صلاحية في FAO فيُعرض
نطاقها المعتاد فقط. مخطط Doneen بالتبسيط المعتمد (عتبتا PI ‏25/75)
لا بالمخطط الأصلي بمنحنياته.</p></div>

<div class="card">
<h2 style="margin-top:0">ملخص العملية</h2>
<dl class="meta">
<dt>الملف:</dt><dd>{_esc(filename)} ({_esc(source_label)})</dd>
<dt>تاريخ إنشاء التقرير:</dt><dd>{_esc(datetime.now().strftime("%Y-%m-%d %H:%M"))}</dd>
<dt>العينات:</dt><dd>{len(samples)} عينة من {len(wells)} بئرًا
({ _esc('، '.join(wells)) })</dd>
<dt>المناطق:</dt><dd>{_esc('، '.join(regions) if regions else 'لا عمود منطقة في الملف — كل الآبار مجموعة واحدة')}</dd>
<dt>المواسم:</dt><dd>{_esc('، '.join(seasons) if seasons else 'غير محددة (لا تاريخ/موسم في الملف)')}</dd>
<dt>الوحدات الافتراضية المؤكدة:</dt><dd>العناصر الكبرى {_esc(default_ion_unit)}،
الناقلية {_esc(default_ec_unit)}، الأكسجين الذائب mg/L، عمق
البيزومتر من سطح الأرض بالمتر (عند غياب أعمدة الوحدات فقط).
البورون غير مقاس في ملف Djemi فيظهر «غير متاح — غير مقاس» ولا
يُعامل كصفر ولا يمنع بقية الحسابات.</dd>
<dt>إصدار المنهجية:</dt><dd>{_esc(methodology)}</dd>
<dt>CO₃ الناقص:</dt><dd>{'عومل كصفر بخيار صريح' if assume_co3_zero else 'يبقى غير متاح (الافتراضي المعتمد)'}</dd>
<dt>نفاذية التربة:</dt><dd>{_esc(permeability_ar)}</dd>
</dl>
<p>{_esc(import_summary_ar)}</p>
{f'<p class="note">{_esc(supabase_note_ar)}</p>' if supabase_note_ar else ''}
</div>
{downloads}
{season_summary_html}
{mapping_html}

<h2 class="page-break">المخططات</h2>
<div class="chart">{ussl.svg}{_excluded_note(ussl)}</div>
<div class="chart">{wilcox.svg}{_excluded_note(wilcox)}</div>
<div class="chart">{doneen.svg}{_excluded_note(doneen)}</div>

<h2 class="page-break">نتائج العينات — المؤشرات الـ14</h2>
<p class="note">إبراز الصفوف: الأحمر متجاوز للحدود/غير مناسب، والأصفر
قيد أو حدّي أو هامشي، والرمادي غير متاح.</p>
{sample_sections}

{analysis_html}

<div class="card"><p class="note">عولج هذا الرفع في قاعدة مؤقتة خاصة
بهذه العملية وحُذفت بعد توليد التقرير؛ لا تُحفظ الملفات المرفوعة
دائمًا في هذه المنصة النموذجية.</p>
<p class="no-print"><a class="button secondary" href="/?lang={normalize_lang(lang)}">رفع ملف آخر</a></p></div>
"""
    return _page(
        "تقرير تقييم جودة مياه الري", body, lang,
        protected=[str(value) for sample in samples for value in (
            sample.get("sample_name"), sample.get("well_code"),
            sample.get("well_name_ar"), sample.get("region_name_ar"))
            if value])


def process_upload(
    data: bytes,
    filename: str,
    *,
    assume_co3_zero: bool = False,
    permeability_option: str = "file",
    sheet_name: Optional[str] = None,
    sheet_mode: str = "auto",
    season_year_default: Optional[int] = None,
    default_ion_unit: str = "mg/L",
    default_ec_unit: str = "µS/cm",
    lang: str = "ar",
) -> dict[str, Any]:
    """يعالج رفعًا كاملًا ويعيد التقرير والتصديرات، أو يرفع UploadError.

    ``sheet_mode``: ‏"auto" (الافتراضي) يفعّل «كل موسم في ورقة» متى
    كان في المصنف أكثر من ورقة بيانات أو ورقة باسم موسم معروف،
    وإلا ورقة واحدة؛ و"multi" يفرض تعدد الأوراق؛ و"single" ورقة
    واحدة (المسماة أو الأولى). لا إدخال جزئي أبدًا: التحقق الذري في
    import_samples عبر الأوراق كلها، والقاعدة مؤقتة تُحذف دائمًا.
    """
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError([
            f"حجم الملف {len(data) / 1024 / 1024:.1f} ميغابايت يتجاوز الحد "
            f"{MAX_UPLOAD_BYTES // 1024 // 1024} ميغابايت."])
    if permeability_option not in ("file", "low", "medium", "high"):
        raise UploadError(["خيار نفاذية تربة غير صالح."])
    if sheet_mode not in ("auto", "multi", "single"):
        raise UploadError(["خيار وضع الأوراق غير صالح."])
    if default_ion_unit not in ("mg/L", "meq/L"):
        raise UploadError(["وحدة العناصر الكبرى الافتراضية غير صالحة."])
    if default_ec_unit not in ("µS/cm", "dS/m", "mS/cm"):
        raise UploadError(["وحدة الناقلية الافتراضية غير صالحة."])
    if season_year_default is not None and not (
            1900 <= season_year_default <= 2100):
        raise UploadError(["سنة المواسم الافتراضية غير صالحة."])
    suffix = Path(filename or "").suffix.lower()
    if suffix not in (".xlsx", ".csv"):
        raise UploadError([
            "صيغة الملف غير مدعومة؛ ارفع ملف Excel بصيغة .xlsx أو ملف "
            ".csv بأعمدة قالب الاستيراد."])
    if suffix == ".xlsx" and not data.startswith(b"PK"):
        raise UploadError([
            "الملف المرفوع لا يبدو مصنّف Excel (.xlsx) صالحًا؛ "
            "تأكد من الصيغة ثم أعد الرفع."])
    multi = False
    source_label = "ملف CSV"
    if suffix == ".xlsx":
        try:
            names = sheet_names(data)
        except XlsxError as exc:
            raise UploadError([str(exc)]) from exc
        data_sheets = [n for n in names if not is_auxiliary_sheet(n)]
        if sheet_mode == "multi":
            multi = True
        elif sheet_mode == "auto":
            multi = len(data_sheets) > 1 or any(
                parse_sheet_season(n)["season"] for n in data_sheets)
        source_label = (
            "كل موسم في ورقة: " + "، ".join(data_sheets) if multi
            else f"ورقة «{sheet_name or (names[0] if names else '')}»")
    elif sheet_mode == "multi":
        raise UploadError([
            "وضع «كل موسم في ورقة» خاص بملفات Excel (.xlsx)؛ "
            "ملف CSV ورقة واحدة."])
    with tempfile.TemporaryDirectory(prefix="iqw-platform-") as tmp:
        tmp_dir = Path(tmp)
        upload_path = tmp_dir / f"upload{suffix}"
        db_path = tmp_dir / "process.db"
        upload_path.write_bytes(data)
        result = import_file(
            upload_path, db_path, assume_co3_zero=assume_co3_zero,
            default_ion_unit=default_ion_unit,
            default_ec_unit=default_ec_unit,
            multi_sheet_seasons=multi,
            sheet_name=None if multi else sheet_name,
            season_year_default=season_year_default,
            soil_permeability_override=(
                None if permeability_option == "file"
                else permeability_option))
        if not result.ok:
            raise UploadError([str(error) for error in result.errors])
        samples = _load_results(db_path)
        if not samples:
            raise UploadError(["لم تُنتج أي نتائج من الملف المرفوع."])
        # حفظ اختياري في Supabase من الخادم فقط عند ضبط متغيرات البيئة؛
        # غيابها لا يغيّر شيئًا، وتعذر الحفظ تحذير لا يُفشل التقرير.
        supabase_result = supabase_client.save_assessment_batch(
            filename=filename or "ملف مرفوع",
            methodology_version=samples[0].get("methodology_version"),
            summary={
                "source_label": source_label,
                "import_summary_ar": result.report_ar(),
                "sheets": result.summary.get("sheets", []),
                "assume_co3_zero": assume_co3_zero,
                "permeability_option": permeability_option,
                "default_ion_unit": default_ion_unit,
                "default_ec_unit": default_ec_unit,
            },
            results=[{
                "sample_code": s.get("sample_code"),
                "sample_name": s.get("sample_name"),
                "well_code": s.get("well_code"),
                "season_code": s.get("season_code"),
                "season_year": s.get("season_year"),
                "source_sheet": s.get("source_sheet"),
                "ussl_class": s.get("ussl_class"),
                "ionic_balance_status": s.get("ionic_balance_status"),
                "charge_balance_error_percent":
                    s.get("charge_balance_error_percent"),
                "indicators": s.get("indicators", {}),
                "warnings_ar": s.get("warnings_ar", []),
            } for s in samples])
        if supabase_result["status"] == "saved":
            supabase_note_ar = "حُفظ ملخص هذه العملية ونتائجها في Supabase."
        elif supabase_result["status"] == "warning":
            supabase_note_ar = (
                "تعذر الحفظ في Supabase؛ التقرير نفسه اكتمل ولم يتأثر.")
        else:
            supabase_note_ar = ""
        report_html = build_report(
            db_path, samples, filename=filename or "ملف مرفوع",
            source_label=source_label,
            import_summary_ar=result.report_ar(),
            assume_co3_zero=assume_co3_zero,
            permeability_option=permeability_option,
            download_base="__DOWNLOAD_BASE__",
            header_mapping=result.header_mapping,
            default_ion_unit=default_ion_unit,
            default_ec_unit=default_ec_unit, lang=lang,
            supabase_note_ar=supabase_note_ar)
        return {
            "report_html_template": report_html,
            "results_xlsx": _results_xlsx(samples, lang),
            "results_csv": _results_csv(samples, lang),
            "samples": len(samples),
            "lang": normalize_lang(lang),
            "summary_ar": result.report_ar(),
            "summary_en": translate_text(result.report_ar(), "en"),
            "header_mapping": result.header_mapping,
            "sheets": result.summary.get("sheets", []),
            "supabase_status": supabase_result["status"],
            "supabase_batch_id": supabase_result.get("batch_id"),
        }


# ---------------------------------------------------------------------------
# مخزن نتائج مؤقت في الذاكرة لروابط التنزيل
# ---------------------------------------------------------------------------

class ResultStore:
    def __init__(self, ttl: int = RESULT_TTL_SECONDS,
                 max_entries: int = MAX_STORED_RESULTS) -> None:
        self._ttl = ttl
        self._max = max_entries
        self._items: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def put(self, payload: dict[str, Any]) -> str:
        token = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            while len(self._items) >= self._max:
                oldest = min(self._items, key=lambda key: self._items[key][0])
                del self._items[oldest]
            self._items[token] = (now, payload)
        return token

    def get(self, token: str) -> Optional[dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            item = self._items.get(token)
            return item[1] if item else None

    def _purge(self, now: float) -> None:
        expired = [key for key, (created, _payload) in self._items.items()
                   if now - created > self._ttl]
        for key in expired:
            del self._items[key]


RESULTS = ResultStore()
_PDF_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# صفحات وخادم HTTP
# ---------------------------------------------------------------------------

def home_page(lang: str = "ar") -> str:
    lang = normalize_lang(lang)
    columns = "، ".join(f"<code>{_esc(column)}</code>"
                         for column in TEMPLATE_COLUMNS)
    body = switcher_html(lang, "/") + f"""
<h1>منصة تقييم جودة مياه الري</h1>
<p>ارفع ملف Excel بالبيانات اللازمة، فتقوم المنصة بكل الحسابات وتقدّم
تقريرًا مفصلًا: المؤشرات الـ14 وتصنيفاتها المعتمدة لكل عينة، وفئة
USSL وقيد النفاذية FAO والاتزان الأيوني، ومخططات USSL وWilcox
وDoneen، ومقارنات موسمية وترتيب آبار وخريطة IDW متى سمحت البيانات،
مع تحميل التقرير PDF وتنزيل النتائج Excel وCSV.</p>

<div class="card">
<h2 style="margin-top:0">1) نزّل القالب واملأه</h2>
<p>
<a class="button" href="/template.xlsx?lang={lang}">قالب Excel (.xlsx)</a>
<a class="button secondary" href="/template.csv?lang={lang}">قالب CSV</a>
</p>
<p class="note">قالب Excel بورقتي مثال «صيف 2026» و«شتاء 2026»
بترويسات فرنسية قريبة من بنية ملفك، وصفوف مثال موسومة صراحة أنها
مثال لا بيانات حقيقية؛ احذفها أو استبدلها ببياناتك، وسمِّ كل ورقة
موسمًا وسنة. لا عمود بورون ولا عمود منطقة في القالب، إذ البورون غير
مقاس ولا منطقة في ملفك (دعمهما اختياري لملفات أخرى). كل صف عينة
واحدة، والقيمة الفارغة تعني «غير مقاس» لا صفرًا،
و<code>&lt;0.10</code> تعني دون حد الكشف.</p>
<p class="note"><b>ملفك كما هو مقبول أيضًا</b> بترويسات عربية أو
فرنسية أو إنجليزية دون إعادة تسمية: صفوف أسماء عينات
(<code>Échantillon</code>)، إحداثيات بئر درجات عشرية أو DMS مثل
<code>36°45'30"N</code> و<code>3°10'15"E</code> (تُحوَّل لعشري
ويُحفظ النص الأصلي) أو X/Y إسقاطية مع تنبيه نظام الإسقاط، مستوى
بيزومتر هو عمق الماء من سطح الأرض بالمتر
(<code>Niveau piézométrique (m)</code>)، عوامل فيزيائية
(<code>TDS</code>، <code>Oxygène dissous</code>، <code>pH</code>،
<code>Conductivité électrique</code>)، وعناصر كبرى
(<code>Ca2+</code>، <code>Mg2+</code>، <code>Na+</code>،
<code>K+</code>، <code>CO3--</code>، <code>HCO3-</code>،
<code>Cl-</code>، <code>SO4--</code>) شاملة CO3 وHCO3 منفصلين
بوحدة mg/L، والناقلية µS/cm والأكسجين الذائب mg/L افتراضيًا
مؤكدًا. البورون غير مقاس فيظهر «غير متاح — غير مقاس»، ولا عمود
منطقة فكل الآبار مجموعة واحدة. <b>كل موسم في ورقة منفصلة</b>
مدعوم: يُشتق
الموسم والسنة من اسم الورقة مثل «صيف 2026» أو «Été 2026» أو
«Campagne été 2026»، واسم العينة نفسه في ورقتي موسمين يعني البئر
نفسه في موسمين لا تكرارًا، وأوراق قاموس البيانات/التعليمات
تُستبعد. آبار الموسمين ليست متطابقة وعدد العينات يختلف، فالمقارنة
الموسمية الرئيسية على كل آبار كل موسم كما أُخذت عيناتها بما أنها
منطقة واحدة، ويليها تحقق تكميلي على الآبار المشتركة فقط، وخرائط
كل موسم بآباره مع تنبيه اختلاف المجموعتين. يظهر في التقرير جدول
مطابقة كل عمود بالحقل المعتمد
والوحدة المفترضة لكل ورقة.</p>
</div>

<div class="card">
<h2 style="margin-top:0">2) ارفع الملف</h2>
<form method="post" action="/analyze?lang={lang}" enctype="multipart/form-data">
<input type="hidden" name="lang" value="{lang}">
<label for="file">ملف Excel (.xlsx) أو CSV — حتى
{MAX_UPLOAD_BYTES // 1024 // 1024} ميغابايت</label>
<input id="file" type="file" name="file" accept=".xlsx,.csv" required>
<label for="sheet_mode">أوراق Excel والمواسم</label>
<select id="sheet_mode" name="sheet_mode">
<option value="auto" selected>تلقائي: كل موسم في ورقة متى تعددت الأوراق أو سُمّيت بموسم</option>
<option value="multi">كل موسم في ورقة (فرضًا: الموسم والسنة من اسم كل ورقة)</option>
<option value="single">ورقة واحدة فقط</option>
</select>
<label for="season_year_default">سنة المواسم عند غيابها من اسم الورقة (اختياري)</label>
<input id="season_year_default" type="text" name="season_year_default"
inputmode="numeric" maxlength="4" placeholder="مثال: 2026">
<label for="sheet_name">اسم الورقة في وضع الورقة الواحدة (اختياري؛ الافتراضي أول ورقة)</label>
<input id="sheet_name" type="text" name="sheet_name" maxlength="60"
placeholder="مثال: العينات">
<fieldset>
<legend>خيارات الحساب الصريحة</legend>
<label class="check"><input type="checkbox" name="assume_co3_zero"
value="1"> معاملة CO₃ الناقص كصفر في الحساب
(الافتراضي المعتمد: يبقى غير متاح)</label>
<label for="default_ion_unit">وحدة العناصر الكبرى عند غياب أعمدة الوحدات</label>
<select id="default_ion_unit" name="default_ion_unit">
<option value="mg/L" selected>mg/L</option>
<option value="meq/L">meq/L</option>
</select>
<label for="default_ec_unit">وحدة الناقلية عند غياب عمود الوحدة</label>
<select id="default_ec_unit" name="default_ec_unit">
<option value="µS/cm" selected>µS/cm</option>
<option value="dS/m">dS/m</option>
<option value="mS/cm">mS/cm</option>
</select>
<label for="soil_permeability">نفاذية التربة لتصنيف PS</label>
<select id="soil_permeability" name="soil_permeability">
<option value="file" selected>حسب الملف لكل بئر (الافتراضي منخفضة عند غيابها)</option>
<option value="low">منخفضة — تطبيق على كل عينات الرفع</option>
<option value="medium">متوسطة — تطبيق على كل عينات الرفع</option>
<option value="high">عالية — تطبيق على كل عينات الرفع</option>
</select>
</fieldset>
<button type="submit">احسب وقدّم التقرير</button>
</form>
<p class="note">التحقق ذري عبر الأوراق كلها: أي خطأ في أي ورقة أو
صف يرفض الملف كله بتقرير أخطاء باسم الورقة ورقم الصف والعمود، دون
إدخال جزئي. ورقة باسم بلا موسم معروف تُرفض ولا يُخمَّن موسمها؛
سمِّها مثل «صيف 2026» أو «Hiver 2026». الملف المرفوع لا يُحفظ
دائمًا؛ يُعالج في قاعدة مؤقتة تُحذف بعد توليد التقرير، وروابط
التنزيل تبقى في ذاكرة الخادم {RESULT_TTL_SECONDS // 60} دقيقة فقط.</p>
</div>

<div class="notice"><p><b>حدود هذه المنصة النموذجية:</b> لا مصادقة
مستخدمين بعد، فلا تُعرَّض علنًا قبل إضافة مصادقة وHTTPS وحدود معدل؛
ولا قاعدة دائمة لكل مستخدم، فكل رفع عملية مستقلة. التصنيفات وفق
التعريفات المعتمدة من Djemi بتاريخ 2026-12-24، وهي قيود لكل مؤشر على
حدة لا حكم إجمالي بالصلاحية.</p></div>

<details class="card"><summary>أعمدة القالب كلها ({len(TEMPLATE_COLUMNS)} عمودًا)</summary>
<p>{columns}</p></details>
"""
    return _page("منصة تقييم جودة مياه الري", body, lang)


def error_page(errors: list[str], status_note: str = "", lang: str = "ar") -> str:
    lang = normalize_lang(lang)
    items = "".join(f"<li>{_esc(error)}</li>" for error in errors)
    body = switcher_html(lang, "/") + f"""
<h1>تعذّرت معالجة الملف</h1>
<div class="errors">
<p><b>رُفض الملف كله ولم يُدخل أي شيء</b> (التحقق ذري: الكل أو لا
شيء). صحّح الأخطاء التالية ثم أعد الرفع:</p>
<ul>{items}</ul>
{status_note}
</div>
<p><a class="button" href="/?lang={lang}">العودة إلى الرفع</a>
<a class="button secondary" href="/template.xlsx?lang={lang}">تنزيل قالب Excel</a></p>
"""
    return _page("أخطاء في الملف المرفوع", body, lang)


def pdf_unavailable_page(message: str, token: str, lang: str = "ar") -> str:
    lang = normalize_lang(lang)
    """بديل واضح عند تعذر PDF: طباعة التقرير HTML من المتصفح."""
    body = f"""
<h1>تعذّر توليد PDF في هذه البيئة</h1>
<div class="notice"><p>{_esc(message)}</p>
<p>بقية النتائج سليمة ولم يضع شيء من الحسابات. للحصول على PDF الآن:
افتح التقرير HTML ثم اطبعه من المتصفح (Ctrl+P) واختر «حفظ بتنسيق
PDF»؛ تنسيق الطباعة A4 مضمّن في التقرير نفسه.</p></div>
<p><a class="button" href="/download/{_esc(token)}/report.html">فتح التقرير HTML للطباعة</a>
<a class="button secondary" href="/download/{_esc(token)}/results.xlsx">النتائج Excel</a>
<a class="button secondary" href="/download/{_esc(token)}/results.csv">النتائج CSV</a>
<a class="button secondary" href="/?lang={lang}">رفع ملف آخر</a></p>
"""
    return _page("تعذّر توليد PDF", body, lang)


def parse_multipart(body: bytes, content_type: str) -> dict[str, dict[str, Any]]:
    """تحليل multipart/form-data آمن بحدود واضحة، دون مكتبات خارجية."""
    match = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not match:
        raise UploadError(["طلب الرفع غير صالح: لا حدّ multipart في الطلب."])
    boundary = match.group(1).strip().encode("utf-8", "ignore")
    if not boundary or len(boundary) > 200:
        raise UploadError(["طلب الرفع غير صالح: حدّ multipart غير مقبول."])
    delimiter = b"--" + boundary
    fields: dict[str, dict[str, Any]] = {}
    for part in body.split(delimiter):
        if part in (b"", b"--", b"--\r\n", b"\r\n"):
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        if part.endswith(b"--"):
            part = part[:-2].rstrip(b"\r\n")
        header_blob, separator, content = part.partition(b"\r\n\r\n")
        if not separator:
            continue
        headers: dict[str, str] = {}
        for line in header_blob.split(b"\r\n"):
            name, colon, value = line.partition(b":")
            if colon:
                headers[name.decode("utf-8", "ignore").strip().lower()] = \
                    value.decode("utf-8", "ignore").strip()
        disposition = headers.get("content-disposition", "")
        name_match = re.search(r'name="([^"]+)"', disposition)
        if not name_match:
            continue
        filename_match = re.search(r'filename="([^"]*)"', disposition)
        fields[name_match.group(1)] = {
            "filename": filename_match.group(1) if filename_match else None,
            "content_type": headers.get("content-type", ""),
            "data": content,
        }
    if not fields:
        raise UploadError(["طلب الرفع فارغ؛ اختر ملفًا ثم أعد المحاولة."])
    return fields


class PlatformHandler(BaseHTTPRequestHandler):
    server_version = "IrrigationQualityPlatform/1.0"
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        sys.stderr.write("%s - %s\n" % (self.address_string(),
                                        format % args))

    # -- أدوات رد ------------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str,
              *, filename: Optional[str] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; "
            "img-src data:; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{filename}"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_html(self, status: int, page: str) -> None:
        self._send(status, page.encode("utf-8"),
                   "text/html; charset=utf-8")

    # -- GET ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        lang = normalize_lang(
            (parse_qs(parsed.query).get("lang") or ["ar"])[0])
        try:
            if path in ("/", "/index.html"):
                self._send_html(200, home_page(lang))
            elif path == "/health":
                self._send(200, b'{"ok": true}', "application/json")
            elif path == "/template.xlsx":
                template = (TEMPLATE_XLSX_EN if lang == "en"
                            and TEMPLATE_XLSX_EN.is_file() else TEMPLATE_XLSX)
                data = (template.read_bytes()
                        if template.is_file() else build_template_xlsx())
                self._send(
                    200, data,
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet",
                    filename=("sample_import_template.en.xlsx"
                              if lang == "en"
                              else "sample_import_template.xlsx"))
            elif path == "/template.csv":
                template = (TEMPLATE_CSV_EN if lang == "en"
                            and TEMPLATE_CSV_EN.is_file() else TEMPLATE_CSV)
                self._send(200, template.read_bytes(),
                           "text/csv; charset=utf-8",
                           filename=("sample_import_template.en.csv"
                                     if lang == "en"
                                     else "sample_import_template.csv"))
            elif path.startswith("/download/"):
                self._download(path, lang)
            else:
                self._send_html(404, error_page(["الصفحة غير موجودة."], lang=lang))
        except (OSError, XlsxError) as exc:
            self._send_html(500, error_page([f"خطأ في الخادم: {exc}"], lang=lang))

    do_HEAD = do_GET

    def _download(self, path: str, query_lang: str = "ar") -> None:
        parts = path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "download":
            self._send_html(404, error_page(["رابط التنزيل غير صالح."],
                                        lang=query_lang))
            return
        _download, token, kind = parts
        payload = RESULTS.get(token)
        if payload is None:
            self._send_html(410, error_page([
                "انتهت صلاحية رابط التنزيل أو لا يوجد؛ أعد رفع الملف "
                "لإنشاء تقرير جديد."], lang=query_lang))
            return
        lang = normalize_lang(payload.get("lang", "ar"))
        suffix = "-en" if lang == "en" else ""
        if kind == "report.pdf":
            cached = payload.get("report_pdf")
            if cached is None:
                page = payload["report_html_template"].replace(
                    "__DOWNLOAD_BASE__", f"/download/{token}")
                try:
                    with _PDF_LOCK:
                        cached = payload.get("report_pdf")
                        if cached is None:
                            cached = pdf_export.convert_html_to_pdf(page, lang=lang)
                            payload["report_pdf"] = cached
                except pdf_export.PdfUnavailable as exc:
                    self._send_html(503, pdf_unavailable_page(str(exc), token, lang))
                    return
                except pdf_export.PdfError as exc:
                    self._send_html(502, pdf_unavailable_page(str(exc), token, lang))
                    return
            self._send(200, cached, "application/pdf",
                       filename=f"irrigation-water-report{suffix}.pdf")
        elif kind == "report.html":
            page = payload["report_html_template"].replace(
                "__DOWNLOAD_BASE__", f"/download/{token}")
            self._send(200, page.encode("utf-8"),
                       "text/html; charset=utf-8",
                       filename=f"irrigation-water-report{suffix}.html")
        elif kind == "results.xlsx":
            self._send(
                200, payload["results_xlsx"],
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet",
                filename=f"irrigation-water-results{suffix}.xlsx")
        elif kind == "results.csv":
            self._send(200, payload["results_csv"],
                       "text/csv; charset=utf-8",
                       filename=f"irrigation-water-results{suffix}.csv")
        else:
            self._send_html(404, error_page(["نوع التنزيل غير معروف."], lang=lang))

    # -- POST -----------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        lang = normalize_lang(
            (parse_qs(parsed.query).get("lang") or ["ar"])[0])
        if path != "/analyze":
            self._send_html(404, error_page(["الصفحة غير موجودة."], lang=lang))
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._send_html(400, error_page(["طلب الرفع فارغ."], lang=lang))
            return
        if length > MAX_BODY_BYTES:
            self._send_html(413, error_page([
                f"حجم الطلب يتجاوز الحد المسموح "
                f"{MAX_UPLOAD_BYTES // 1024 // 1024} ميغابايت للملف."],
                lang=lang))
            return
        body = self.rfile.read(length)
        try:
            fields = parse_multipart(
                body, self.headers.get("Content-Type", ""))
            _lang_field = (fields.get("lang", {}).get("data") or b"") \
                .decode("utf-8", "ignore").strip()
            if _lang_field:
                lang = normalize_lang(_lang_field)
            file_field = fields.get("file") or {}
            filename = file_field.get("filename") or ""
            data = file_field.get("data") or b""
            if not filename or not data:
                raise UploadError(["اختر ملف Excel أو CSV قبل الإرسال."])
            sheet_name = (fields.get("sheet_name", {}).get("data") or b"") \
                .decode("utf-8", "ignore").strip() or None
            sheet_mode = (fields.get("sheet_mode", {}).get("data")
                          or b"auto").decode(
                              "utf-8", "ignore").strip() or "auto"
            _year_raw = (fields.get("season_year_default", {})
                         .get("data") or b"").decode(
                             "utf-8", "ignore").strip()
            try:
                season_year_default = int(_year_raw) if _year_raw else None
            except ValueError:
                raise UploadError([
                    "سنة المواسم الافتراضية يجب أن تكون سنة مثل 2026."])
            permeability = (fields.get("soil_permeability", {})
                            .get("data") or b"file") \
                .decode("utf-8", "ignore").strip() or "file"
            assume_co3_zero = bool(
                (fields.get("assume_co3_zero", {}).get("data") or b"")
                .decode("utf-8", "ignore").strip())
            default_ion_unit = (fields.get("default_ion_unit", {})
                                .get("data") or b"mg/L") \
                .decode("utf-8", "ignore").strip() or "mg/L"
            default_ec_unit = (fields.get("default_ec_unit", {})
                               .get("data") or "µS/cm".encode()) \
                .decode("utf-8", "ignore").strip() or "µS/cm"
            payload = process_upload(
                data, filename, assume_co3_zero=assume_co3_zero,
                permeability_option=permeability, sheet_name=sheet_name,
                sheet_mode=sheet_mode,
                season_year_default=season_year_default,
                default_ion_unit=default_ion_unit,
                default_ec_unit=default_ec_unit, lang=lang)
        except UploadError as exc:
            self._send_html(422, error_page(exc.errors, lang=lang))
            return
        except Exception as exc:  # لا نسرّب تتبعًا
            self._send_html(500, error_page([
                f"حدث خطأ غير متوقع أثناء المعالجة ولم يُحفظ شيء: {exc}"],
                lang=lang))
            return
        token = RESULTS.put(payload)
        page = payload["report_html_template"].replace(
            "__DOWNLOAD_BASE__", f"/download/{token}")
        self._send_html(200, page)


def make_server(host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), PlatformHandler)
    server.daemon_threads = True
    return server


def main() -> int:
    host = os.environ.get("HOST", "0.0.0.0")
    try:
        port = int(os.environ.get("PORT", "8000"))
    except ValueError:
        print("متغير PORT يجب أن يكون رقم منفذ صالحًا.", file=sys.stderr)
        return 2
    server = make_server(host, port)
    print(f"منصة تقييم جودة مياه الري تعمل على http://{host}:{port}/ "
          "(Ctrl+C للإيقاف). لا مصادقة بعد: لا تعرّضها علنًا قبل "
          "إضافة مصادقة وHTTPS وحدود معدل.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nأُوقفت المنصة.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
