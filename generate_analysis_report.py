#!/usr/bin/env python3
"""يولّد صفحة مقارنات وخرائط عربية RTL مكتفية ذاتيًا من قاعدة SQLite.

الصفحة فيها: مقارنة موسمية للمؤشرات الـ14 (بئر أو منطقة)، وترتيب
آبار منطقة لمؤشر مختار مع عدد العينات، وخريطة SVG شبكية باستيفاء
IDW ومفتاح ألوان مطابق لعتبات تصنيف المؤشر المعتمدة من Djemi بتاريخ
2026-12-24، ونقاط الآبار فوقها، وتحذيرات قلة النقاط وحدود الاستيفاء.

هذا نموذج أولي غير مدمج في منتج Djemi، ودون أي موارد خارجية.
اختيار التجميع (أحدث عينة/متوسط) والإسقاط المتري المحلي وأسّ IDW
موثّقة في الصفحة نفسها، وقيم الخريطة تقديرات لا قياسات.
"""

from __future__ import annotations

import argparse
import html
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional

from analysis import (
    INDICATORS,
    PERMEABILITY_AR,
    SEASONS_AR,
    available_seasons,
    classify_band,
    compare_seasons,
    indicator_bands,
    list_regions,
    map_points,
    rank_wells,
)
from generate_report import format_value
from idw import IDWError, idw_grid
from i18n import normalize_lang, translate_html, translate_text

_CSS = """
body { font-family: system-ui, "Segoe UI", Tahoma, Arial, sans-serif;
       margin: 0; background: #f6f7f5; color: #1d2620; line-height: 1.7; }
main { max-width: 980px; margin: 0 auto; padding: 24px 16px 48px; }
h1 { font-size: 1.6rem; margin-bottom: 8px; }
h2 { font-size: 1.25rem; margin-top: 36px; border-bottom: 2px solid #cfe0d2;
     padding-bottom: 4px; }
.disclaimer, .synthetic-banner { background: #fff7e0; border: 1px solid #e3cf8a;
  border-radius: 10px; padding: 12px 16px; margin: 16px 0; }
.synthetic-banner { background: #fde8e8; border-color: #e0a3a3; font-size: 1.05rem; }
.meta { background: #fff; border: 1px solid #dfe5df; border-radius: 10px;
  padding: 12px 16px; }
.meta dt { font-weight: 700; float: right; margin-left: 8px; }
.meta dd { margin: 0 0 4px; }
table { width: 100%; border-collapse: collapse; background: #fff;
  margin: 12px 0; font-size: .95rem; }
th, td { border: 1px solid #dfe5df; padding: 6px 10px; text-align: right; }
thead th { background: #eef4ee; }
td.num, th.num { text-align: left; direction: ltr; font-variant-numeric: tabular-nums; }
tr.na td { color: #777; background: #f2f2f2; }
.map { background: #fff; border: 1px solid #dfe5df; border-radius: 10px;
  padding: 12px; overflow-x: auto; }
.legend { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 10px 0; }
.legend span::before { content: ""; display: inline-block; width: 14px;
  height: 14px; margin-left: 6px; border: 1px solid #999;
  background: var(--swatch); vertical-align: -2px; }
.warnings { background: #fff3e0; border: 1px solid #e8c48a;
  border-radius: 10px; padding: 8px 16px; margin: 12px 0; }
.note { color: #44524a; font-size: .92rem; }
"""


def _esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _signed(value: Optional[float]) -> str:
    if value is None:
        return "غير متاح"
    text = format_value(abs(value))
    if value > 0:
        return f"+{text}"
    if value < 0:
        return f"−{text}"
    return "0"


def _percent(value: Optional[float]) -> str:
    if value is None:
        return "غير متاح"
    return _signed(value) + "%"


def _unit_ar(unit: str) -> str:
    return "—" if unit == "dimensionless" else unit


def _is_synthetic_db(db_path: Path) -> bool:
    """بيانات اصطناعية إن كانت كل رموز الآبار تبدأ بـ SYN-."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        codes = [row[0] for row in conn.execute("SELECT well_code FROM wells")]
    finally:
        conn.close()
    return bool(codes) and all(code.startswith("SYN-") for code in codes)


def _well_region(db_path: Path, well_code: str) -> Optional[str]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        row = conn.execute(
            """
            SELECT reg.region_code FROM wells w
            LEFT JOIN regions reg ON reg.id = w.region_id
            WHERE w.well_code = ?
            """, (well_code,)).fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def _comparison_table(comparison: dict[str, Any], *,
                      paired: bool = False) -> str:
    """جدول متوسطات المؤشرات: كل الآبار (رئيسي) أو المشتركة (تكميلي)."""
    season_a = f"{comparison['season_a_ar']} {comparison['season_year']}"
    season_b = f"{comparison['season_b_ar']} {comparison['season_year']}"
    source = comparison["paired_rows"] if paired else comparison["rows"]
    mean_label = "متوسط المشتركة" if paired else "متوسط كل الآبار"
    basis_label = ("أساس التحقق التكميلي" if paired
                   else "أساس المقارنة الرئيسية")
    rows = []
    for row in source:
        css = ' class="na"' if row["difference"] is None else ""
        note = f'<div class="note">{_esc(row["note_ar"])}</div>' \
            if row["note_ar"] else ""
        if paired:
            basis = (f"{row.get('n_paired_wells', 0)} بئر مشترك"
                     f" ({row['n_samples_used_a']} عينة في الأول، "
                     f"{row['n_samples_used_b']} في الثاني)")
        else:
            basis = (f"{row['n_wells_used_a']} بئرًا في الأول "
                     f"({row['n_samples_used_a']} عينة مستخدمة من "
                     f"{row['n_samples_total_a']})، "
                     f"{row['n_wells_used_b']} بئرًا في الثاني "
                     f"({row['n_samples_used_b']} عينة مستخدمة من "
                     f"{row['n_samples_total_b']})")
        rows.append(
            f"<tr{css}><th scope=\"row\">{_esc(row['name_ar'])}{note}</th>"
            f"<td class=\"num\">{_esc(format_value(row['value_a']))}</td>"
            f"<td class=\"num\">{_esc(format_value(row['value_b']))}</td>"
            f"<td class=\"num\">{_esc(_signed(row['difference']))}</td>"
            f"<td class=\"num\">{_esc(_percent(row['percent_change']))}</td>"
            f"<td>{_esc(_unit_ar(row['unit']))}</td>"
            f"<td class=\"num\">{basis}</td></tr>")
    return f"""
<table>
<thead><tr><th>المؤشر</th><th class="num">{mean_label} — {_esc(season_a)}</th>
<th class="num">{mean_label} — {_esc(season_b)}</th>
<th class="num">الفرق (الثاني − الأول)</th>
<th class="num">نسبة التغير</th><th>الوحدة</th>
<th class="num">{basis_label}</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody></table>"""


def _descriptive_comparison_table(comparison: dict[str, Any], *,
                                  paired: bool = False) -> str:
    """جدول القياسات الوصفية وعمق البيزومتر، رئيسيًا أو تكميليًا."""
    rows_data = (comparison.get("paired_descriptive_rows") if paired
                 else comparison.get("descriptive_rows")) or []
    if not rows_data:
        return ""
    year = comparison.get("season_year")
    label_a = _season_label_ar(comparison["season_a"], year)
    label_b = _season_label_ar(comparison["season_b"], year)
    mean_label = "متوسط المشتركة" if paired else "متوسط كل الآبار"
    rows = []
    for row in rows_data:
        interpretation = row.get("interpretation_ar") or row.get("note_ar") or ""
        if paired:
            basis = f"{row.get('n_paired_wells', 0)} بئر مشترك"
        else:
            basis = (f"{row['n_wells_used_a']} بئرًا في الأول، "
                     f"{row['n_wells_used_b']} بئرًا في الثاني")
        rows.append(
            f"<tr><th scope=\"row\">{_esc(row['name_ar'])}</th>"
            f'<td class="num">{_esc(format_value(row["value_a"]))}</td>'
            f'<td class="num">{_esc(format_value(row["value_b"]))}</td>'
            f'<td class="num">{_esc(_signed(row["difference"]))}</td>'
            f'<td class="num">{_esc(_percent(row["percent_change"]))}</td>'
            f"<td>{_esc(_unit_ar(row['unit']))}</td>"
            f'<td class="num">{basis}</td>'
            f"<td>{_esc(interpretation)}</td></tr>")
    scope_ar = ("على الآبار المشتركة التي تتوفر قيمتها في الموسمين معًا فقط"
                if paired else
                "على جميع آبار كل موسم التي تتوفر قيمتها لها")
    return f"""<h4>القياسات الوصفية وعمق البيزومتر — {mean_label}</h4>
<p class="note">pH والأكسجين الذائب (mg/L) وعمق الماء من سطح الأرض
(بيزومتر، بالمتر) قيم وصفية للمقارنة فقط، بلا عتبات حكم صلاحية،
ومتوسطاتها هنا {scope_ar}. فرق العمق = الثاني − الأول؛ الموجب يعني
زاد العمق وانخفض المنسوب.</p>
<table>
<thead><tr><th>القياس الوصفي</th><th class="num">{mean_label} — {_esc(label_a)}</th>
<th class="num">{mean_label} — {_esc(label_b)}</th>
<th class="num">الفرق</th><th class="num">نسبة التغير</th><th>الوحدة</th>
<th class="num">أساس المقارنة</th><th>معنى الفرق</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table>"""


def _season_label_ar(season_code: str, season_year: Any) -> str:
    name = {"summer": "صيف", "winter": "شتاء"}.get(season_code, season_code)
    return f"{name} {season_year}"


def _well_label(well: dict[str, Any]) -> str:
    label = str(well.get("well_name_ar") or well["well_code"])
    if well.get("well_name_ar") and well["well_name_ar"] != well["well_code"]:
        label += f" ({well['well_code']})"
    return label


def _measure_summary_cells(measures: dict[str, Any]) -> str:
    """خلايا ملخص نتائج بئر: EC وSAR وNa% والبيزومتر وpH والأكسجين والبورون."""
    def value(code: str) -> str:
        entry = measures.get(code) or {}
        if entry.get("value") is None:
            return "غير متاح — غير مقاس" if code == "boron" else "غير متاح"
        return format_value(entry["value"])

    return "".join(
        f'<td class="num">{_esc(value(code))}</td>'
        for code in ("ec", "sar", "na_percent_ssp", "piezometric_level",
                     "ph", "dissolved_oxygen", "boron"))


def _well_measures_details(well: dict[str, Any], *, paired: bool) -> str:
    """تفاصيل كل القياسات لبئر مشترك (فروق) أو بئر موسم واحد (قيم)."""
    rows = []
    for code, entry in (well.get("measures") or {}).items():
        if paired:
            rows.append(
                f"<tr><th scope=\"row\">{_esc(entry['name_ar'])}</th>"
                f"<td class=\"num\">{_esc(format_value(entry['value_a']))}</td>"
                f"<td class=\"num\">{_esc(format_value(entry['value_b']))}</td>"
                f"<td class=\"num\">{_esc(_signed(entry['difference']))}</td>"
                f"<td class=\"num\">{_esc(_percent(entry['percent_change']))}</td>"
                f"<td>{_esc(_unit_ar(entry['unit']))}</td>"
                f"<td>{_esc(entry.get('interpretation_ar') or entry.get('note_ar') or '')}</td></tr>")
        else:
            detail = entry.get("classification_ar") or (
                "غير متاح — غير مقاس" if code == "boron"
                and entry.get("value") is None else "غير متاح")
            rows.append(
                f"<tr><th scope=\"row\">{_esc(entry['name_ar'])}</th>"
                f"<td class=\"num\">{_esc(format_value(entry['value']))}</td>"
                f"<td>{_esc(_unit_ar(entry['unit']))}</td>"
                f"<td>{_esc(detail)}</td></tr>")
    if paired:
        head = ("<tr><th>القياس</th><th class=\"num\">الموسم الأول</th>"
                "<th class=\"num\">الموسم الثاني</th>"
                "<th class=\"num\">الفرق</th><th class=\"num\">نسبة التغير</th>"
                "<th>الوحدة</th><th>ملاحظة</th></tr>")
    else:
        head = ("<tr><th>القياس</th><th class=\"num\">القيمة</th>"
                "<th>الوحدة</th><th>التصنيف/الملاحظة</th></tr>")
    return (f"<details><summary>كل قياسات {_esc(_well_label(well))}</summary>"
            f"<table><thead>{head}</thead><tbody>{''.join(rows)}</tbody>"
            "</table></details>")


def _seasonal_comparison_html(comparison: dict[str, Any]) -> str:
    """المقارنة الرئيسية على كل الآبار ثم التحقق التكميلي على المشتركة.

    الرئيسي بتوجيه Djemi: متوسط كل موسم على جميع آباره كما أُخذت
    عيناتها، لوصف حالة المنطقة الواحدة كما عُيّنت في كل موسم.
    والتكميلي على المشتركة فقط لوصف تغيّر الآبار نفسها، مع تنبيه أن
    اختلاف مجموعة الآبار قد يؤثر في متوسط كل الآبار.
    """
    summary = comparison.get("season_summary") or {}
    if not summary:
        return ""
    year = comparison["season_year"]
    label_a = _season_label_ar(comparison["season_a"], year)
    label_b = _season_label_ar(comparison["season_b"], year)
    a, b = summary["a"], summary["b"]
    common = comparison.get("common_wells") or []
    only_a = comparison.get("only_a_wells") or []
    only_b = comparison.get("only_b_wells") or []

    summary_rows = "".join(
        f"<tr><th scope=\"row\">{_esc(label)}</th>"
        f"<td class=\"num\">{item['n_samples']}</td>"
        f"<td class=\"num\">{item['n_wells']}</td>"
        f"<td>{_esc('، '.join(item['well_codes']) or 'لا آبار')}</td></tr>"
        for label, item in ((label_a, a), (label_b, b)))

    common_rows = []
    for well in common:
        measures = well["measures"]

        def diff(code: str) -> str:
            return _signed(measures[code]["difference"])

        common_rows.append(
            f"<tr><th scope=\"row\">{_esc(_well_label(well))}</th>"
            f"<td class=\"num\">{well['n_samples_a']}</td>"
            f"<td class=\"num\">{well['n_samples_b']}</td>"
            f"<td class=\"num\">{_esc(diff('ec'))}</td>"
            f"<td class=\"num\">{_esc(diff('sar'))}</td>"
            f"<td class=\"num\">{_esc(diff('na_percent_ssp'))}</td>"
            f"<td class=\"num\">{_esc(diff('piezometric_level'))}</td>"
            f"<td class=\"num\">{_esc(diff('ph'))}</td>"
            f"<td class=\"num\">{_esc(diff('dissolved_oxygen'))}</td></tr>")
    common_html = (
        "<h4>الآبار المشتركة بين الموسمين — فروق كل بئر</h4>"
        f"<p class=\"note\">عددها {len(common)} بئرًا، وهي وحدها أساس "
        "متوسطات هذا التحقق التكميلي وفروقه. الفرق = الثاني − الأول؛ "
        "فرق عمق البيزومتر الموجب يعني زاد العمق وانخفض المنسوب. "
        "تفاصيل كل قياس لكل بئر في القوائم القابلة للطي أسفل الجدول.</p>"
        "<table><thead><tr><th>البئر المشترك</th>"
        f"<th class=\"num\">عينات {_esc(label_a)}</th>"
        f"<th class=\"num\">عينات {_esc(label_b)}</th>"
        "<th class=\"num\">فرق EC (dS/m)</th>"
        "<th class=\"num\">فرق SAR</th><th class=\"num\">فرق Na% (%)</th>"
        "<th class=\"num\">فرق عمق البيزومتر (m)</th>"
        "<th class=\"num\">فرق pH</th>"
        "<th class=\"num\">فرق الأكسجين الذائب (mg/L)</th></tr></thead>"
        f"<tbody>{''.join(common_rows) or '<tr><td colspan=9>لا آبار مشتركة بين الموسمين؛ لا مقارنة مزدوجة ممكنة.</td></tr>'}</tbody></table>"
        + "".join(_well_measures_details(well, paired=True)
                  for well in common))

    def only_html(wells: list[dict[str, Any]], label: str) -> str:
        rows = "".join(
            f"<tr><th scope=\"row\">{_esc(_well_label(well))}</th>"
            f"<td class=\"num\">{well['n_samples']}</td>"
            + _measure_summary_cells(well["measures"]) + "</tr>"
            for well in wells)
        return (
            f"<h3>آبار {_esc(label)} فقط ({len(wells)}) — نتائجها منفصلة</h3>"
            "<p class=\"note\">هذه الآبار أُخذت عيناتها في هذا الموسم "
            "فقط، فتُعرض نتائجها كما هي؛ وهي داخلة في متوسط كل آبار "
            "موسمها في المقارنة الرئيسية أعلاه، وخارج متوسطات التحقق "
            "التكميلي على الآبار المشتركة وفروقه.</p>"
            "<table><thead><tr><th>البئر</th>"
            "<th class=\"num\">العينات</th><th class=\"num\">EC (dS/m)</th>"
            "<th class=\"num\">SAR</th><th class=\"num\">Na% (%)</th>"
            "<th class=\"num\">عمق البيزومتر (m)</th>"
            "<th class=\"num\">pH</th>"
            "<th class=\"num\">الأكسجين الذائب (mg/L)</th>"
            "<th class=\"num\">البورون (mg/L)</th></tr></thead>"
            f"<tbody>{rows or '<tr><td colspan=9>لا آبار في هذا الموسم وحده.</td></tr>'}</tbody></table>"
            + "".join(_well_measures_details(well, paired=False)
                      for well in wells))

    return f"""
<h3>ملخص كل موسم وأساس المقارنة</h3>
<p class="note">{_esc(comparison.get('basis_ar') or '')}</p>
<table>
<thead><tr><th>الموسم</th><th class="num">عدد العينات</th>
<th class="num">عدد الآبار</th><th>الآبار المأخوذة عيناتها</th></tr></thead>
<tbody>{summary_rows}</tbody>
</table>
<p class="note">الآبار المشتركة بين الموسمين: {len(common)}؛
آبار {_esc(label_a)} فقط: {len(only_a)}؛
آبار {_esc(label_b)} فقط: {len(only_b)}.</p>
<h3>المقارنة الرئيسية — متوسط كل آبار كل موسم: المؤشرات الـ14</h3>
<p class="note">{_esc(comparison.get('all_wells_basis_ar') or '')}
غير المتاح يبقى غير متاح ولا يُعامل كصفر، والبورون غير المقاس
«غير متاح — غير مقاس». نسبة التغير = الفرق ÷ |متوسط كل آبار الموسم
الأول| × 100.</p>
{_comparison_table(comparison)}
{_descriptive_comparison_table(comparison)}
{only_html(only_a, label_a)}
{only_html(only_b, label_b)}
<h3>تحقق إضافي: الآبار المشتركة بين الموسمين</h3>
<p class="note">{_esc(comparison.get('paired_basis_ar') or '')}
غير المتاح يبقى غير متاح ولا يُعامل كصفر. نسبة التغير = الفرق ÷
|متوسط المشتركة في الموسم الأول| × 100.</p>
<h4>متوسطات المؤشرات على الآبار المشتركة</h4>
{_comparison_table(comparison, paired=True)}
{_descriptive_comparison_table(comparison, paired=True)}
{common_html}
"""


# اسم قديم للتوافق؛ المحتوى الآن القسمان الرئيسي والتكميلي معًا
_paired_comparison_html = _seasonal_comparison_html


def _ranking_table(ranking: dict[str, Any]) -> str:
    rows = []
    for row in ranking["rows"]:
        css = ' class="na"' if row["value"] is None else ""
        rank = row["rank"] if row["rank"] is not None else "—"
        detail = row["classification_ar"] or row["note_ar"] or ""
        rows.append(
            f"<tr{css}><td class=\"num\">{rank}</td>"
            f"<th scope=\"row\">{_esc(row['well_code'])}"
            f"{' — ' + _esc(row['well_name_ar']) if row['well_name_ar'] else ''}</th>"
            f"<td class=\"num\">{_esc(format_value(row['value']))}</td>"
            f"<td>{_esc(_unit_ar(row['unit']))}</td>"
            f"<td class=\"num\">{row['n_used']}/{row['n_total']}</td>"
            f"<td>{_esc(row['sampled_at'] or '—')}</td>"
            f"<td>{_esc(detail)}</td></tr>")
    direction_ar = "الأعلى أولًا" if ranking["descending"] else "الأدنى أولًا"
    return f"""
<p class="note">الترتيب عددي فقط ({direction_ar}) وليس حكم جودة؛ فالأعلى
أسوأ في أغلب المؤشرات لكنه الأفضل في PI. عدد العينات = المستخدمة/الكلية
في الموسم، والآبار بلا قيمة متاحة أخيرًا بسببها.</p>
<table>
<thead><tr><th class="num">الترتيب</th><th>البئر</th>
<th class="num">{_esc(ranking['indicator_name_ar'])}</th><th>الوحدة</th>
<th class="num">عدد العينات</th><th>تاريخ أحدث عينة مستخدمة</th>
<th>التصنيف/الملاحظة</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody></table>"""


def _map_svg(grid: dict[str, Any], indicator: str,
             soil_permeability: str) -> str:
    width = 760
    extent_w = grid["max_x_m"] - grid["min_x_m"]
    extent_h = grid["max_y_m"] - grid["min_y_m"]
    height = max(300, min(620, round(width * extent_h / extent_w)))
    margin = 46
    plot_w = width - 2 * margin
    plot_h = height - 2 * margin
    cell_w = plot_w / grid["nx"]
    cell_h = plot_h / grid["ny"]

    def to_px(x_m: float, y_m: float) -> tuple[float, float]:
        px = margin + (x_m - grid["min_x_m"]) / extent_w * plot_w
        py = margin + (grid["max_y_m"] - y_m) / extent_h * plot_h
        return px, py

    cells = []
    for row_index, row in enumerate(grid["rows"]):
        for col_index, cell in enumerate(row):
            band = classify_band(indicator, cell["value"], soil_permeability)
            color = band["color"] if band else "#eeeeee"
            x = margin + col_index * cell_w
            y = margin + row_index * cell_h
            cells.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w + 0.6:.1f}" '
                f'height="{cell_h + 0.6:.1f}" fill="{color}">'
                f"<title>{format_value(cell['value'])}</title></rect>")

    well_marks = []
    for point in grid["points"]:
        px, py = to_px(point["x_m"], point["y_m"])
        label = f"{point['well_code']} ({format_value(point['value'])})"
        well_marks.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="#ffffff" '
            f'stroke="#1d2620" stroke-width="1.6">'
            f"<title>{_esc(label)}</title></circle>"
            f'<text x="{px + 8:.1f}" y="{py - 7:.1f}" font-size="11" '
            f'fill="#1d2620" stroke="#ffffff" stroke-width="0.4">'
            f"{_esc(label)}</text>")

    # حدود الإحداثيات عند الأركان (تقريبية من عكس الإسقاط)
    from idw import unproject
    lat_north, _ = unproject(grid["min_x_m"], grid["max_y_m"],
                             grid["origin_latitude"], grid["origin_longitude"])
    lat_south, _ = unproject(grid["min_x_m"], grid["min_y_m"],
                             grid["origin_latitude"], grid["origin_longitude"])
    _, lon_west = unproject(grid["min_x_m"], grid["min_y_m"],
                            grid["origin_latitude"], grid["origin_longitude"])
    _, lon_east = unproject(grid["max_x_m"], grid["min_y_m"],
                            grid["origin_latitude"], grid["origin_longitude"])

    return f"""<svg viewBox="0 0 {width} {height}" width="100%" role="img"
aria-label="خريطة استيفاء IDW">
{''.join(cells)}
<rect x="{margin}" y="{margin}" width="{plot_w}" height="{plot_h}"
 fill="none" stroke="#8aa391" stroke-width="1"/>
{''.join(well_marks)}
<text x="{width - margin}" y="24" font-size="13" text-anchor="end">↑ شمال</text>
<text x="{margin}" y="24" font-size="11">خط عرض {lat_north:.4f}°</text>
<text x="{margin}" y="{height - 14}" font-size="11">خط عرض {lat_south:.4f}°</text>
<text x="{margin}" y="{height - 28}" font-size="11">خط طول {lon_west:.4f}°</text>
<text x="{width - margin}" y="{height - 14}" font-size="11"
 text-anchor="end">خط طول {lon_east:.4f}°</text>
</svg>"""


def _legend_html(indicator: str, soil_permeability: str) -> str:
    unit = _unit_ar(INDICATORS[indicator]["unit"])
    items = []
    for _upper, _inclusive, interval_ar, label_ar, color in indicator_bands(
            indicator, soil_permeability):
        items.append(
            f'<span style="--swatch:{color}">'
            f"{_esc(interval_ar)} {_esc(unit)} — {_esc(label_ar)}</span>")
    extra = ""
    if indicator == "ps":
        extra = (f'<p class="note">فئات PS لنفاذية تربة '
                 f"{_esc(PERMEABILITY_AR[soil_permeability])}؛ غيّرها بخيار "
                 "--soil-permeability إن عُرفت نفاذية آبار المنطقة.</p>")
    if indicator == "so4":
        extra = ('<p class="note">الكبريتات بلا عتبة صلاحية في FAO؛ '
                 "الألوان للنطاق المعتاد فقط وليست حكم صلاحية.</p>")
    return f'<div class="legend">{"".join(items)}</div>{extra}'


def build_analysis_html(
    db_path: str | Path,
    *,
    region_code: Optional[str] = None,
    well_code: Optional[str] = None,
    season_year: Optional[int] = None,
    season_a: str = "winter",
    season_b: str = "summer",
    indicator: str = "ec",
    aggregation: str = "latest",
    power: float = 2.0,
    grid_nx: int = 48,
    grid_ny: int = 36,
    soil_permeability: str = "low",
    synthetic: Optional[bool] = None,
    lang: str = "ar",
) -> str:
    """يبني صفحة المقارنات والخريطة من قاعدة SQLite بالمخطط الحالي.

    الافتراضات عند عدم التحديد: أول منطقة، وأحدث سنة موسمية فيها
    الموسم الثاني، ومؤشر EC، وتجميع «أحدث عينة». الخريطة والترتيب
    لمنطقة المقارنة (أو منطقة البئر) وفي الموسم الثاني.
    """
    db_path = Path(db_path)
    if indicator not in INDICATORS:
        raise ValueError(f"مؤشر غير معروف: {indicator!r}")
    if synthetic is None:
        synthetic = _is_synthetic_db(db_path)

    if season_year is None:
        seasons = [s for s in available_seasons(db_path)
                   if s["season_code"] == season_b]
        if not seasons:
            raise ValueError(f"لا عينات في موسم {SEASONS_AR[season_b]} بالقاعدة.")
        season_year = seasons[0]["season_year"]
    if well_code is None and region_code is None:
        regions = list_regions(db_path)
        if not regions:
            raise ValueError("لا مناطق في القاعدة؛ حدّد --well أو أضف مناطق.")
        region_code = regions[0]["region_code"]
    ranking_region = region_code or _well_region(db_path, well_code or "")
    if ranking_region is None:
        raise ValueError("البئر بلا منطقة؛ الترتيب والخريطة يحتاجان منطقة.")

    comparison = compare_seasons(
        db_path, season_year=season_year, well_code=well_code,
        region_code=region_code, season_a=season_a, season_b=season_b,
        aggregation=aggregation)
    ranking = rank_wells(
        db_path, region_code=ranking_region, indicator=indicator,
        season_code=season_b, season_year=season_year,
        aggregation=aggregation)
    points_data = map_points(
        db_path, indicator=indicator, season_code=season_b,
        season_year=season_year, region_code=ranking_region,
        aggregation=aggregation)

    warnings_ar = list(points_data["warnings_ar"])
    map_html = ""
    try:
        grid = idw_grid(points_data["points"], nx=grid_nx, ny=grid_ny,
                        power=power)
    except IDWError as exc:
        warnings_ar.append(f"لم تُرسم الخريطة: {exc}")
        map_html = ('<div class="warnings"><p><b>لا خريطة:</b> '
                    f"{_esc(exc)}</p></div>")
    else:
        warnings_ar.extend(
            w for w in grid["warnings_ar"] if w not in warnings_ar)
        map_html = (
            f'<div class="map">{_map_svg(grid, indicator, soil_permeability)}'
            "</div>"
            f"<p class=\"note\">امتداد الآبار "
            f"{grid['extent_width_m'] / 1000:.1f} × "
            f"{grid['extent_height_m'] / 1000:.1f} كم، شبكة "
            f"{grid_nx}×{grid_ny}، أسّ IDW ‏{power:g}. الدوائر البيضاء "
            "مواقع الآبار وقيمها المقاسة/المجمّعة، والألوان بينها تقديرات "
            "استيفاء لا قياسات.</p>")

    excluded_html = ""
    if points_data["excluded"]:
        items = "".join(
            f"<li>{_esc(item['well_code'])}: {_esc(item['reason_ar'])}</li>"
            for item in points_data["excluded"])
        excluded_html = f"<p>آبار مستبعدة من الخريطة:</p><ul>{items}</ul>"

    warnings_html = ""
    if warnings_ar:
        items = "".join(f"<li>{_esc(w)}</li>" for w in warnings_ar)
        warnings_html = (f'<div class="warnings"><p><b>تحذيرات الخريطة '
                         f"والاستيفاء:</b></p><ul>{items}</ul></div>")

    subject_ar = (
        f"البئر {well_code}" if well_code
        else f"منطقة {comparison['subject']['name_ar']} ({region_code})")
    synthetic_banner = (
        '<div class="synthetic-banner"><p><b>تنبيه: هذه الصفحة نموذج '
        "ببيانات آبار اصطناعية مولّدة للتجربة، غير مدمج في منتج Djemi، "
        "ولا يحتوي أي قياسات حقيقية.</b></p></div>" if synthetic else "")

    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>مقارنات وخرائط — جودة مياه الري</title>
<style>
{_CSS}
</style>
</head>
<body>
<main>
<h1>مقارنات وخرائط — جودة مياه الري</h1>
{synthetic_banner}
<div class="disclaimer">
<p><b>نموذج أولي غير مدمج في منتج Djemi.</b> التصنيفات وفق التعريفات
المعتمدة من Djemi بتاريخ 2026-12-24، لكل مؤشر على حدة لا حكم إجمالي
بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة.
قيم الخريطة تقديرات استيفاء IDW بين الآبار، لا قياسات، وتضعف خارج
مضلّع الآبار ومع قلة عددها.</p>
</div>

<dl class="meta">
<dt>موضوع المقارنة:</dt><dd>{_esc(subject_ar)}</dd>
<dt>الموسمان:</dt><dd>{_esc(comparison['season_a_ar'])} {season_year}
مقابل {_esc(comparison['season_b_ar'])} {season_year}
(شتاء السنة يمتد من تشرين الثاني إلى نيسان التالي)</dd>
<dt>التجميع:</dt><dd>{_esc(comparison['aggregation_ar'])}</dd>
<dt>مؤشر الترتيب والخريطة:</dt>
<dd>{_esc(INDICATORS[indicator]['name_ar'])}
({_esc(_unit_ar(INDICATORS[indicator]['unit']))}) في
{_esc(SEASONS_AR[season_b])} {season_year}، منطقة {_esc(ranking_region)}</dd>
<dt>الإسقاط:</dt><dd>محلي متري تقريبي حول مركز الآبار
(equirectangular)، لا مسافات بالدرجات؛ يصلح للامتدادات المحلية
ويُرفض فوق 500 كم.</dd>
</dl>

<h2>المقارنة الموسمية — كل آبار كل موسم</h2>
{_seasonal_comparison_html(comparison)}

<h2>ترتيب آبار المنطقة — {_esc(INDICATORS[indicator]['name_ar'])}</h2>
{_ranking_table(ranking)}

<h2>خريطة الاستيفاء IDW — {_esc(INDICATORS[indicator]['name_ar'])}</h2>
{_legend_html(indicator, soil_permeability)}
{map_html}
{warnings_html}
{excluded_html}

<h2>حدود يجب معرفتها قبل استخدام الخريطة ببيانات حقيقية</h2>
<ul>
<li>IDW يفترض أن التشابه يتناقص مع المسافة فقط؛ يتجاهل الجيولوجيا
والحواجز واتجاه الجريان وعمق الآبار واختلاف طبقات المياه.</li>
<li>لا تُرسم الخريطة بأقل من 3 آبار ذات إحداثيات وقيمة متاحة، وبأقل
من 5 آبار يكون السطح تقريبيًا جدًا. الهامش حول الآبار استقراء.</li>
<li>دقة الإحداثيات وحداثة العينات وتجانس المختبرات والمواسم شروط
ضمنية؛ عينة قديمة أو موقع غير دقيق يشوّهان السطح دون أن يظهر ذلك.</li>
<li>قيمة البئر الواحدة في الخريطة بحسب التجميع المعلن أعلاه
(أحدث عينة/متوسط)؛ تغيير التجميع يغيّر الخريطة.</li>
<li>ألوان الفئات حدود تصنيف المؤشر المعتمدة، لكن الخلية الملونة
تقدير مستوفى قد يعبر حدًا بسبب بئر واحد متطرف؛ راجع قيم الآبار نفسها
في جدول الترتيب قبل أي قرار.</li>
</ul>
</main>
</body>
</html>
"""
    if normalize_lang(lang) == "en":
        page = translate_html(page, "en").replace(
            '<html lang="ar" dir="rtl">', '<html lang="en" dir="ltr">')
    return page


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="توليد صفحة مقارنات وخرائط عربية RTL من قاعدة SQLite "
                    "بمخطط وحدة جودة مياه الري.")
    parser.add_argument("db", help="مسار قاعدة SQLite")
    parser.add_argument("-o", "--output", default="analysis-prototype.html",
                        help="ملف HTML المخرج")
    parser.add_argument("--region", help="رمز المنطقة للمقارنة والترتيب والخريطة")
    parser.add_argument("--well", help="رمز بئر للمقارنة (الترتيب والخريطة لمنطقته)")
    parser.add_argument("--season-year", type=int,
                        help="السنة الموسمية (الافتراضي: أحدث سنة فيها الموسم الثاني)")
    parser.add_argument("--season-a", choices=("winter", "summer"),
                        default="winter", help="الموسم الأول (الافتراضي winter)")
    parser.add_argument("--season-b", choices=("winter", "summer"),
                        default="summer", help="الموسم الثاني (الافتراضي summer)")
    parser.add_argument("--indicator", default="ec",
                        choices=tuple(INDICATORS),
                        help="مؤشر الترتيب والخريطة (الافتراضي ec)")
    parser.add_argument("--aggregation", choices=("latest", "mean"),
                        default="latest",
                        help="تجميع قيمة البئر: أحدث عينة أو متوسط (الافتراضي latest)")
    parser.add_argument("--power", type=float, default=2.0,
                        help="أسّ IDW (الافتراضي 2)")
    parser.add_argument("--grid", default="48x36",
                        help="أبعاد شبكة الخريطة مثل 48x36")
    parser.add_argument("--soil-permeability",
                        choices=("low", "medium", "high"), default="low",
                        help="نفاذية التربة لفئات PS في الخريطة (الافتراضي low)")
    parser.add_argument("--lang", choices=("ar", "en"), default="ar",
                        help="لغة الصفحة: ar (الافتراضي) أو en")
    parser.add_argument("--synthetic", action="store_true",
                        help="إظهار تنبيه البيانات الاصطناعية صراحة "
                             "(يُكتشف تلقائيًا أيضًا من رموز SYN-)")
    args = parser.parse_args(argv)

    try:
        grid_nx, grid_ny = (int(part) for part in args.grid.lower().split("x"))
    except ValueError:
        print("صيغة --grid يجب أن تكون مثل 48x36.", file=sys.stderr)
        return 2
    try:
        page = build_analysis_html(
            args.db, region_code=args.region, well_code=args.well,
            season_year=args.season_year, season_a=args.season_a,
            season_b=args.season_b, indicator=args.indicator,
            aggregation=args.aggregation, power=args.power,
            grid_nx=grid_nx, grid_ny=grid_ny,
            soil_permeability=args.soil_permeability,
            synthetic=True if args.synthetic else None, lang=args.lang)
    except (ValueError, FileNotFoundError) as exc:
        print((f"تعذّر توليد الصفحة: {exc}" if args.lang == "ar"
               else f"Could not generate the page: {translate_text(str(exc), 'en')}"),
              file=sys.stderr)
        return 2
    output_path = Path(args.output)
    output_path.write_text(page, encoding="utf-8")
    print(f"وُلّد {output_path} من قاعدة {args.db}." if args.lang == "ar"
          else f"Generated {output_path} from database {args.db}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
