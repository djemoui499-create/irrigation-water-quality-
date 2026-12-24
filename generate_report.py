#!/usr/bin/env python3
"""يولّد صفحة نتيجة نموذجية عربية RTL واحدة مكتفية ذاتيًا (HTML + SVG مضمّن).

يقرأ CSV بصيغة reference_samples.csv (أعمدة mg/L وec_ds_m)، ويحسب
المؤشرات الـ14 بالحاسبة المعتمدة من Djemi بتاريخ 2026-12-24، ويعرض
لكل عينة جدول مؤشراتها مع التصنيف وإبراز المتجاوز للحدود وغير المتاح،
وفئة USSL وقيد النفاذية FAO وتحذير الاتزان الأيوني، ثم المخططات
الثلاثة (USSL وWilcox وDoneen المبسّط المعتمد) من charts.py.

الصفحة نموذج بعينات اصطناعية غير مدمج في منتج Djemi، ودون أي موارد
خارجية: لا روابط ولا خطوط ولا سكربتات من الخارج، والتنسيق CSS مضمّن.
"""

from __future__ import annotations

import argparse
import csv
import html
import sys
from pathlib import Path
from typing import Any, Optional

from charts import ChartPoint, doneen_chart, ussl_chart, wilcox_chart
from i18n import normalize_lang, translate_html, translate_text
from irrigation_water_quality import assess_irrigation_water

# المؤشرات الـ14 بترتيب جدول الاعتماد: (رمز الحاسبة، الاسم العربي للعرض)
INDICATORS: tuple[tuple[str, str], ...] = (
    ("na", "Na⁺ الصوديوم"),
    ("sar", "SAR نسبة امتزاز الصوديوم"),
    ("na_percent_ssp", "Na% / SSP"),
    ("rsc", "RSC كربونات الصوديوم المتبقية"),
    ("kelly_ratio", "Kelly's Ratio"),
    ("pi", "PI مؤشر النفاذية"),
    ("mh", "MH خطر المغنيسيوم"),
    ("ps", "PS الملوحة الكامنة"),
    ("ec", "EC التوصيل الكهربائي"),
    ("tds", "TDS الأملاح الذائبة الكلية"),
    ("cl", "Cl⁻ الكلوريد"),
    ("hco3", "HCO₃⁻ البيكربونات"),
    ("so4", "SO₄²⁻ الكبريتات"),
    ("boron", "البورون"),
)

# رمز تصنيف الحاسبة ← فئة إبراز في الجدول.
# SO4 فوق النطاق المعتاد «تنبيه» لا «تجاوز»، إذ لا عتبة صلاحية له في FAO.
_SEVERITY_CSS = {
    "unavailable": "na",
    "none": "ok",
    "excellent": "ok",
    "good": "ok",
    "safe": "ok",
    "suitable": "ok",
    "class_i_suitable": "ok",
    "excellent_to_good": "ok",
    "within_usual_range": "info",
    "slight_to_moderate": "warn",
    "slight_to_moderate_or_severe": "warn",
    "permissible": "warn",
    "marginal": "warn",
    "borderline": "warn",
    "class_ii_good_to_marginal": "warn",
    "good_to_injurious": "warn",
    "above_usual_range": "warn",
    "severe": "bad",
    "doubtful": "bad",
    "unsuitable": "bad",
    "harmful": "bad",
    "class_iii_unsuitable": "bad",
    "injurious_to_unsatisfactory": "bad",
}


def format_value(value: Optional[float]) -> str:
    if value is None:
        return "غير متاح"
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def total_cations_meq_l(result: dict[str, Any]) -> Optional[float]:
    """التركيز الكلي للكاتيونات Ca+Mg+Na+K بـ meq/L، أو None إن نقص أحدها.

    يُستخدم محورًا أفقيًا للعرض في مخطط Doneen المبسّط فقط، ولا يدخل
    في حكم فئة PI المعتمد بعتبتي 25/75.
    """
    meq = result["inputs_meq_l"]
    values = [meq[ion] for ion in ("ca", "mg", "na", "k")]
    if any(value is None for value in values):
        return None
    return sum(values)


def _indicator_rows(result: dict[str, Any]) -> str:
    rows = []
    for code, name_ar in INDICATORS:
        entry = result["indicators"][code]
        css = _SEVERITY_CSS.get(entry["classification_code"], "info")
        value = format_value(entry["value"])
        if entry.get("estimated_from_ec"):
            value += " (مقدّر من EC)"
        unit = "—" if entry["unit"] == "dimensionless" else entry["unit"]
        rows.append(
            f'<tr class="{css}"><th scope="row">{_esc(name_ar)}</th>'
            f'<td class="num">{_esc(value)}</td><td>{_esc(unit)}</td>'
            f'<td>{_esc(entry["classification_ar"])}</td></tr>')
    return "\n".join(rows)


def _sample_section(sample_id: str, description: str,
                    result: dict[str, Any]) -> str:
    extra = result["extra_assessments"]
    balance = result["ionic_balance"]
    chips = []
    chips.append(
        f'<span class="chip">فئة USSL: <b>{_esc(extra.get("ussl_class", "غير متاحة"))}</b></span>')
    infiltration = extra.get("fao_infiltration")
    chips.append(
        '<span class="chip">قيد النفاذية FAO: <b>'
        + _esc(infiltration["classification_ar"] if infiltration else "غير متاح")
        + "</b></span>")
    error = balance["charge_balance_error_percent"]
    if error is None:
        balance_text = f'الاتزان الأيوني: غير محسوب — {_esc(balance["note_ar"])}'
        balance_css = "na"
    else:
        balance_text = (
            f'الاتزان الأيوني: خطأ {format_value(error)}% '
            f'({_esc(balance["status_code"])}) — {_esc(balance["note_ar"])}')
        balance_css = "bad" if balance["status_code"] == "warning" else "ok"
    warnings = result["warnings_ar"]
    warnings_html = ""
    if warnings:
        items = "".join(f"<li>{_esc(w)}</li>" for w in warnings)
        warnings_html = f'<ul class="warnings">{items}</ul>'
    title = _esc(sample_id)
    if description:
        title += f' — {_esc(description)}'
    return f"""<section class="sample">
<h3>{title}</h3>
<p class="chips">{''.join(chips)}</p>
<p class="balance {balance_css}">{balance_text}</p>
{warnings_html}
<table>
<thead><tr><th>المؤشر</th><th>القيمة</th><th>الوحدة</th><th>التصنيف المعتمد</th></tr></thead>
<tbody>
{_indicator_rows(result)}
</tbody>
</table>
</section>"""


def _excluded_note(chart) -> str:
    if not chart.excluded:
        return '<p class="note">كل العينات مرسومة في هذا المخطط.</p>'
    items = "؛ ".join(f"{e.label} — {e.reason_ar}" for e in chart.excluded)
    return f'<p class="note excluded">لم تُرسم في هذا المخطط: {_esc(items)}</p>'


_CSS = """
body{font-family:sans-serif;margin:0;background:#f6f7f5;color:#1a1a1a;line-height:1.7}
main{max-width:880px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:26px;margin-bottom:4px} h2{font-size:20px;margin-top:36px}
h3{font-size:17px;margin-bottom:6px}
.disclaimer{background:#fff7e0;border:1px solid #e3c878;border-radius:8px;padding:12px 16px}
.chart{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;margin:16px 0;text-align:center}
.note{color:#555;font-size:14px;text-align:right}
.note.excluded{color:#8a4b00}
.sample{background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px;margin:16px 0}
.chips .chip{display:inline-block;background:#eef3f8;border-radius:999px;padding:2px 12px;margin:2px}
.balance{border-radius:6px;padding:6px 12px}
.balance.ok{background:#e3f2e1}.balance.bad{background:#fbd9d9}.balance.na{background:#eee;color:#555}
.warnings{color:#8a4b00;margin:6px 0}
table{width:100%;border-collapse:collapse;font-size:14.5px}
th,td{border:1px solid #ddd;padding:5px 9px;text-align:right}
thead th{background:#eef3f8}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap}
tr.warn td,tr.warn th{background:#fdf3d7}
tr.bad td,tr.bad th{background:#fbd9d9}
tr.na td,tr.na th{background:#f0f0f0;color:#666}
tr.info td,tr.info th{background:#f4f8fc}
.legend span{display:inline-block;border-radius:4px;padding:0 10px;margin:2px;border:1px solid #ccc}
.legend .ok{background:#fff}.legend .warn{background:#fdf3d7}
.legend .bad{background:#fbd9d9}.legend .na{background:#f0f0f0}
""".strip()


INDICATORS_EN: tuple[tuple[str, str], ...] = tuple(
    (code, translate_text(name, "en")) for code, name in INDICATORS)


def build_report_html(samples: list[dict[str, Any]], *,
                      assume_missing_co3_zero: bool = False,
                      soil_permeability: str = "low",
                      lang: str = "ar") -> str:
    """يبني HTML التقرير من صفوف عينات (قواميس بصيغة CSV المرجعية)."""
    assessed: list[tuple[str, str, dict[str, Any]]] = []
    for index, sample in enumerate(samples, start=1):
        sample_id = str(sample.get("sample_id") or sample.get("id") or f"S{index}")
        description = str(sample.get("description") or "")
        result = assess_irrigation_water(
            sample,
            assume_missing_co3_zero=assume_missing_co3_zero,
            soil_permeability=soil_permeability,
        )
        assessed.append((sample_id, description, result))

    def indicator_value(result, code):
        return result["indicators"][code]["value"]

    ussl = ussl_chart((
        ChartPoint(label, result["ec_ds_m"], indicator_value(result, "sar"))
        for label, _, result in assessed), lang=lang)
    wilcox = wilcox_chart((
        ChartPoint(label, result["ec_ds_m"],
                   indicator_value(result, "na_percent_ssp"))
        for label, _, result in assessed), lang=lang)
    doneen = doneen_chart((
        ChartPoint(label, total_cations_meq_l(result),
                   indicator_value(result, "pi"))
        for label, _, result in assessed), lang=lang)

    sample_sections = "\n".join(
        _sample_section(label, description, result)
        for label, description, result in assessed)

    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>تقرير نموذجي — تقييم جودة مياه الري</title>
<style>
{_CSS}
</style>
</head>
<body>
<main>
<h1>تقرير نموذجي — تقييم جودة مياه الري</h1>
<div class="disclaimer">
<p><b>هذا نموذج أولي (prototype) بعينات اصطناعية، غير مدمج في منتج Djemi،
ولا يحتوي بيانات آبار حقيقية.</b> التصنيفات وفق التعريفات المعتمدة من Djemi
بتاريخ 2026-12-24، وهي قيود على الاستخدام لكل مؤشر على حدة، لا حكم إجمالي
بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة
(الغسل والصرف وطريقة الري).</p>
<p>مخطط Doneen هنا بالتبسيط المعتمد (عتبتا PI ‏25/75)، لا بالمخطط الأصلي
بمنحنياته؛ والتركيز الكلي للكاتيونات محور عرض فقط لا يدخل في الحكم.
قيم PI فوق 100% ممكنة في المياه القلوية. النقاط غير المتاحة أو خارج نطاق
الرسم لا تُرسم ولا تُقرَّب إلى الحافة، بل تُذكر تحت كل مخطط.</p>
</div>

<h2>المخططات</h2>
<div class="chart">{ussl.svg}{_excluded_note(ussl)}</div>
<div class="chart">{wilcox.svg}{_excluded_note(wilcox)}</div>
<div class="chart">{doneen.svg}{_excluded_note(doneen)}</div>

<h2>نتائج العينات</h2>
<p class="legend">إبراز الصفوف:
<span class="ok">لا قيد/مناسب</span>
<span class="warn">قيد أو حدّي أو هامشي</span>
<span class="bad">متجاوز للحدود/غير مناسب</span>
<span class="na">غير متاح</span>
— والكبريتات بلا عتبة صلاحية في FAO، فيُعرض نطاقها المعتاد فقط.</p>
{sample_sections}
</main>
</body>
</html>
"""
    if normalize_lang(lang) == "en":
        page = translate_html(page, "en").replace(
            '<html lang="ar" dir="rtl">', '<html lang="en" dir="ltr">')
    return page


def load_samples_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="توليد تقرير HTML نموذجي عربي RTL من CSV عينات "
                    "(الصيغة نفسها لـ reference_samples.csv).")
    parser.add_argument("input", nargs="?", default="reference_samples.csv",
                        help="ملف CSV المدخل (الافتراضي reference_samples.csv)")
    parser.add_argument("-o", "--output", default="report-prototype.html",
                        help="ملف HTML المخرج (الافتراضي report-prototype.html)")
    parser.add_argument("--assume-co3-zero", action="store_true",
                        help="معاملة CO3 الناقص كصفر صراحة (الافتراضي المعتمد: غير متاح)")
    parser.add_argument("--soil-permeability", choices=("low", "medium", "high"),
                        default="low",
                        help="نفاذية التربة لتصنيف PS (الافتراضي المعتمد low)")
    parser.add_argument("--lang", choices=("ar", "en"), default="ar",
                        help="لغة التقرير: ar (الافتراضي) أو en")
    args = parser.parse_args(argv)

    samples = load_samples_csv(Path(args.input))
    if not samples:
        print("لا عينات في ملف الإدخال.", file=sys.stderr)
        return 2
    report = build_report_html(
        samples,
        assume_missing_co3_zero=args.assume_co3_zero,
        soil_permeability=args.soil_permeability,
        lang=args.lang,
    )
    output_path = Path(args.output)
    output_path.write_text(report, encoding="utf-8")
    print(f"وُلّد {output_path} من {len(samples)} عينة." if args.lang == "ar"
          else f"Generated {output_path} from {len(samples)} samples.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
