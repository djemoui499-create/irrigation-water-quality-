#!/usr/bin/env python3
"""مخططات SVG نصية لجودة مياه الري: USSL وWilcox وDoneen (المبسّط المعتمد).

دون مكتبات خارجية؛ كل مخطط سلسلة SVG مكتفية ذاتيًا قابلة للتضمين في HTML.
التعريفات والعتبات هي المعتمدة من Djemi بتاريخ 2026-12-24 في
equations-thresholds-sources.md، ولا تُغيَّر هنا:

- USSL: فئات ملوحة C1–C4 بحدود EC ‏0.25/0.75/2.25 dS/m، وفئات صوديوم
  S1–S4 بحدود SAR ‏10/18/26. شمول الحدود يطابق irrigation_water_quality.py:
  EC=0.25 ← C2، وEC=0.75 ← C3، وEC=2.25 ← C3؛ وSAR=10 ← S2،
  وSAR=18 ← S3، وSAR=26 ← S3 (أي الحدّ يدخل الفئة الأعلى خطورة عدا
  الحدّين العلويين C3/S3 المغلقين من الأعلى).
- Wilcox: Na% = (Na+K)/(Ca+Mg+Na+K)×100 بفئات 20/40/60/80، والحدّ
  يدخل الفئة الأعلى خطورة (20 ← «جيد» لا «ممتاز»).
- Doneen: PI = (Na+√HCO3)/(Ca+Mg+Na)×100 دون K، بعتبتي 25/75
  المبسّطتين المعتمدتين: PI>75 فئة I، و25≤PI≤75 فئة II، وPI<25 فئة III.
  هذا **تبسيط معتمد**، لا مخطط Doneen الأصلي بمنحنياته مقابل التركيز
  الكلي؛ المحور الأفقي هنا هو التركيز الكلي للكاتيونات
  (Ca+Mg+Na+K بـ meq/L) للعرض فقط، ولا يدخل في حكم الفئة.

النقاط غير المتاحة (None) أو غير الصالحة (NaN/لانهاية/سالب، أو EC≤0
للمقياس اللوغاريتمي) أو خارج نطاق الرسم لا تُرسم ولا تُقرَّب إلى الحافة،
بل تُبلَّغ في `ChartResult.excluded` وفي حاشية داخل SVG نفسه.
النقاط المتطابقة الإحداثيات تُرسم علامة واحدة بوسم مجمّع (مثل S01/S09)
حتى لا تخفي إحداها الأخرى.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Sequence
from xml.sax.saxutils import escape

from i18n import normalize_lang, translate_text

# نطاقات الرسم الافتراضية (تشمل العينات المرجعية كلها بهامش)
EC_DOMAIN = (0.1, 10.0)        # dS/m، لوغاريتمي
SAR_DOMAIN = (0.0, 32.0)
NA_PERCENT_DOMAIN = (0.0, 100.0)
TOTAL_CATIONS_DOMAIN = (0.0, 20.0)   # meq/L
PI_DOMAIN = (0.0, 130.0)       # PI قد يتجاوز 100% في المياه القلوية

# حدود الفئات المعتمدة
USSL_EC_BOUNDS = (0.25, 0.75, 2.25)
USSL_SAR_BOUNDS = (10.0, 18.0, 26.0)
WILCOX_NA_PERCENT_BOUNDS = (20.0, 40.0, 60.0, 80.0)
DONEEN_PI_BOUNDS = (25.0, 75.0)


@dataclass(frozen=True)
class ChartPoint:
    """نقطة عينة واحدة: وسم وقيمتا المحورين (None = غير متاح)."""

    label: str
    x: Optional[float]
    y: Optional[float]


@dataclass(frozen=True)
class ExcludedPoint:
    label: str
    reason_ar: str

    @property
    def reason_en(self) -> str:
        return translate_text(self.reason_ar, "en")


@dataclass(frozen=True)
class ChartResult:
    svg: str
    plotted_labels: tuple[str, ...]
    excluded: tuple[ExcludedPoint, ...] = field(default_factory=tuple)


# ---------------------------------------------------------------------------
# تحويلات إحداثيات نقية قابلة للاختبار
# ---------------------------------------------------------------------------

def linear_scale(value: float, domain: tuple[float, float],
                 pixel_range: tuple[float, float]) -> float:
    """يحوّل قيمة إلى بكسل بمقياس خطي. لا يقصّ القيم خارج النطاق."""
    d0, d1 = domain
    p0, p1 = pixel_range
    if d1 == d0:
        raise ValueError("نطاق المجال صفري")
    return p0 + (value - d0) / (d1 - d0) * (p1 - p0)


def log_scale(value: float, domain: tuple[float, float],
              pixel_range: tuple[float, float]) -> float:
    """يحوّل قيمة موجبة إلى بكسل بمقياس لوغاريتمي (أساس 10).

    الوسط الهندسي للمجال يقع في منتصف البكسلات تمامًا.
    """
    d0, d1 = domain
    if value <= 0 or d0 <= 0 or d1 <= 0:
        raise ValueError("المقياس اللوغاريتمي يتطلب قيمًا موجبة")
    p0, p1 = pixel_range
    fraction = (math.log10(value) - math.log10(d0)) / (math.log10(d1) - math.log10(d0))
    return p0 + fraction * (p1 - p0)


def _scale(value: float, domain: tuple[float, float],
           pixel_range: tuple[float, float], log: bool) -> float:
    return log_scale(value, domain, pixel_range) if log else linear_scale(
        value, domain, pixel_range)


# ---------------------------------------------------------------------------
# تصنيف الفئات عند الحدود (يطابق الحاسبة المعتمدة)
# ---------------------------------------------------------------------------

def ussl_salinity_class(ec_ds_m: float) -> str:
    if ec_ds_m < 0.25:
        return "C1"
    if ec_ds_m < 0.75:
        return "C2"
    if ec_ds_m <= 2.25:
        return "C3"
    return "C4"


def ussl_sodium_class(sar: float) -> str:
    if sar < 10:
        return "S1"
    if sar < 18:
        return "S2"
    if sar <= 26:
        return "S3"
    return "S4"


def wilcox_na_percent_class(na_percent: float) -> str:
    """رمز فئة Wilcox: excellent/good/permissible/doubtful/unsuitable."""
    if na_percent < 20:
        return "excellent"
    if na_percent < 40:
        return "good"
    if na_percent < 60:
        return "permissible"
    if na_percent < 80:
        return "doubtful"
    return "unsuitable"


def doneen_pi_class(pi_percent: float) -> str:
    """فئة PI بالتبسيط المعتمد: I عند >75، وII عند 25–75، وIII عند <25."""
    if pi_percent > 75:
        return "I"
    if pi_percent >= 25:
        return "II"
    return "III"


# ---------------------------------------------------------------------------
# بناء SVG
# ---------------------------------------------------------------------------

_WIDTH = 720
_MARGIN_LEFT = 72
_MARGIN_RIGHT = 24
_MARGIN_TOP = 56
_PLOT_HEIGHT = 330
_MARGIN_BOTTOM = 58

# ألوان مناطق خفيفة من الأخضر إلى الأحمر بحسب الخطورة
_SEVERITY_FILLS = ("#e3f2e1", "#fdf3d7", "#fde8d2", "#fbd9d9", "#f5c6c6")


def _fmt(number: float) -> str:
    text = f"{number:.2f}".rstrip("0").rstrip(".")
    return text if text else "0"


def _exclusion_reason(point: ChartPoint, x_domain, y_domain, x_log: bool) -> Optional[str]:
    if point.x is None or point.y is None:
        return "قيمة غير متاحة"
    for value in (point.x, point.y):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "قيمة غير رقمية"
        if math.isnan(value) or math.isinf(value):
            return "قيمة غير صالحة"
        if value < 0:
            return "قيمة سالبة"
    if x_log and point.x <= 0:
        return "EC صفر لا يُرسم على مقياس لوغاريتمي"
    if not (x_domain[0] <= point.x <= x_domain[1]):
        return "خارج نطاق المحور الأفقي"
    if not (y_domain[0] <= point.y <= y_domain[1]):
        return "خارج نطاق المحور العمودي"
    return None


def _render_chart(
    *,
    chart_id: str,
    title_ar: str,
    subtitle_ar: str,
    x_label_ar: str,
    y_label_ar: str,
    x_domain: tuple[float, float],
    y_domain: tuple[float, float],
    x_log: bool,
    x_ticks: Sequence[float],
    y_ticks: Sequence[float],
    regions: Sequence[Mapping],
    points: Iterable[ChartPoint],
    lang: str = "ar",
) -> ChartResult:
    """يرسم مخططًا عامًا: مناطق فئات، شبكة، محاور، نقاط موسومة، حاشية استبعاد.

    regions: قواميس فيها x0,x1,y0,y1 (بقيم البيانات)، fill، وlabel اختياري
    يوضع في مركز المنطقة.
    """
    if normalize_lang(lang) == "en":
        title_ar = translate_text(title_ar, "en")
        subtitle_ar = translate_text(subtitle_ar, "en")
        x_label_ar = translate_text(x_label_ar, "en")
        y_label_ar = translate_text(y_label_ar, "en")
        regions = [{**region,
                    "label": translate_text(str(region["label"]), "en")
                    if region.get("label") else region.get("label")}
                   for region in regions]
    plot_left = _MARGIN_LEFT
    plot_right = _WIDTH - _MARGIN_RIGHT
    plot_top = _MARGIN_TOP
    plot_bottom = _MARGIN_TOP + _PLOT_HEIGHT

    def px(value: float) -> float:
        return _scale(value, x_domain, (plot_left, plot_right), x_log)

    def py(value: float) -> float:
        return linear_scale(value, y_domain, (plot_bottom, plot_top))

    plotted: list[ChartPoint] = []
    excluded: list[ExcludedPoint] = []
    for point in points:
        reason = _exclusion_reason(point, x_domain, y_domain, x_log)
        if reason is None:
            plotted.append(point)
        else:
            excluded.append(ExcludedPoint(point.label, reason))

    footnote_lines: list[str] = []
    if excluded:
        if normalize_lang(lang) == "en":
            footnote_lines.append(
                "Not plotted (reported, not clamped to the edge): "
                + "; ".join(f"{e.label} — {e.reason_en}" for e in excluded))
        else:
            footnote_lines.append(
                "لم تُرسم (تُبلَّغ ولا تُقرَّب إلى الحافة): "
                + "؛ ".join(f"{e.label} — {e.reason_ar}" for e in excluded))
    height = plot_bottom + _MARGIN_BOTTOM + 18 * len(footnote_lines)

    parts: list[str] = []
    parts.append(
        f'<svg data-chart="{escape(chart_id)}" '
        f'viewBox="0 0 {_WIDTH} {height}" width="100%" role="img" '
        f'aria-label="{escape(title_ar)}" '
        f'style="max-width:{_WIDTH}px;height:auto;background:#ffffff;'
        f'font-family:sans-serif">')
    parts.append(
        f'<text x="{_WIDTH / 2}" y="24" text-anchor="middle" font-size="17" '
        f'font-weight="bold" fill="#1a1a1a">{escape(title_ar)}</text>')
    if subtitle_ar:
        parts.append(
            f'<text x="{_WIDTH / 2}" y="43" text-anchor="middle" font-size="12" '
            f'fill="#555555">{escape(subtitle_ar)}</text>')

    # مناطق الفئات
    for region in regions:
        rx0, rx1 = px(region["x0"]), px(region["x1"])
        ry0, ry1 = py(region["y1"]), py(region["y0"])  # y1 أعلى
        parts.append(
            f'<rect x="{rx0:.1f}" y="{ry0:.1f}" width="{rx1 - rx0:.1f}" '
            f'height="{ry1 - ry0:.1f}" fill="{region["fill"]}" '
            f'stroke="#c9c9c9" stroke-width="0.7"/>')
        label = region.get("label")
        if label:
            parts.append(
                f'<text x="{(rx0 + rx1) / 2:.1f}" y="{(ry0 + ry1) / 2 + 4:.1f}" '
                f'text-anchor="middle" font-size="12" fill="#666666">'
                f'{escape(str(label))}</text>')

    # الشبكة وعلامات المحاور
    for tick in x_ticks:
        tx = px(tick)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{plot_top}" x2="{tx:.1f}" y2="{plot_bottom}" '
            f'stroke="#dddddd" stroke-width="0.6"/>')
        parts.append(
            f'<text x="{tx:.1f}" y="{plot_bottom + 17}" text-anchor="middle" '
            f'font-size="11" fill="#333333">{_fmt(tick)}</text>')
    for tick in y_ticks:
        ty = py(tick)
        parts.append(
            f'<line x1="{plot_left}" y1="{ty:.1f}" x2="{plot_right}" y2="{ty:.1f}" '
            f'stroke="#dddddd" stroke-width="0.6"/>')
        parts.append(
            f'<text x="{plot_left - 7}" y="{ty + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#333333">{_fmt(tick)}</text>')

    # إطار منطقة الرسم وعناوين المحاور
    parts.append(
        f'<rect x="{plot_left}" y="{plot_top}" width="{plot_right - plot_left}" '
        f'height="{_PLOT_HEIGHT}" fill="none" stroke="#888888" stroke-width="1"/>')
    parts.append(
        f'<text x="{(plot_left + plot_right) / 2}" y="{plot_bottom + 40}" '
        f'text-anchor="middle" font-size="13" fill="#1a1a1a">'
        f'{escape(x_label_ar)}</text>')
    parts.append(
        f'<text x="18" y="{(plot_top + plot_bottom) / 2}" text-anchor="middle" '
        f'font-size="13" fill="#1a1a1a" '
        f'transform="rotate(-90 18 {(plot_top + plot_bottom) / 2})">'
        f'{escape(y_label_ar)}</text>')

    # النقاط، مع تجميع المتطابقة الإحداثيات في علامة واحدة بوسم مجمّع
    groups: dict[tuple[int, int], list[ChartPoint]] = {}
    order: list[tuple[int, int]] = []
    for point in plotted:
        key = (round(px(point.x)), round(py(point.y)))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(point)
    for key in order:
        members = groups[key]
        cx, cy = px(members[0].x), py(members[0].y)
        label = "/".join(m.label for m in members)
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="#14406b" '
            f'stroke="#ffffff" stroke-width="1.4">'
            f'<title>{escape(label)}</title></circle>')
        # الوسم يمين النقطة، أو يسارها إن قربت من الحافة اليمنى
        if cx > plot_right - 70:
            tx, anchor = cx - 8, "end"
        else:
            tx, anchor = cx + 8, "start"
        parts.append(
            f'<text x="{tx:.1f}" y="{cy - 7:.1f}" text-anchor="{anchor}" '
            f'font-size="11.5" font-weight="bold" fill="#14406b">'
            f'{escape(label)}</text>')

    for index, line in enumerate(footnote_lines):
        parts.append(
            f'<text x="{plot_left}" y="{plot_bottom + _MARGIN_BOTTOM + 2 + 18 * index}" '
            f'font-size="11.5" fill="#8a4b00">{escape(line)}</text>')

    parts.append("</svg>")
    return ChartResult(
        svg="\n".join(parts),
        plotted_labels=tuple(p.label for p in plotted),
        excluded=tuple(excluded),
    )


def _bands_regions(bounds: Sequence[float], domain: tuple[float, float],
                   labels: Sequence[str]) -> list[dict]:
    """مناطق أفقية بين حدود متتالية، من الأسفل إلى الأعلى."""
    edges = [domain[0], *bounds, domain[1]]
    regions = []
    for index, label in enumerate(labels):
        regions.append({
            "x0": None, "x1": None,  # تُستبدل بنطاق المحور الأفقي عند الاستدعاء
            "y0": edges[index], "y1": edges[index + 1],
            "fill": _SEVERITY_FILLS[min(index, len(_SEVERITY_FILLS) - 1)],
            "label": label,
        })
    return regions


def ussl_chart(points: Iterable[ChartPoint], lang: str = "ar") -> ChartResult:
    """مخطط USSL: EC (لوغاريتمي) أفقيًا مقابل SAR عموديًا، مناطق C×S.

    كل نقطة x=EC بـ dS/m وy=SAR.
    """
    x_edges = [EC_DOMAIN[0], *USSL_EC_BOUNDS, EC_DOMAIN[1]]
    y_edges = [SAR_DOMAIN[0], *USSL_SAR_BOUNDS, SAR_DOMAIN[1]]
    regions = []
    for col in range(4):
        for row in range(4):
            severity = min(col + row, len(_SEVERITY_FILLS) - 1)
            regions.append({
                "x0": x_edges[col], "x1": x_edges[col + 1],
                "y0": y_edges[row], "y1": y_edges[row + 1],
                "fill": _SEVERITY_FILLS[severity],
                "label": f"C{col + 1}S{row + 1}",
            })
    return _render_chart(
        chart_id="ussl",
        title_ar="مخطط USSL — الملوحة والصوديوم",
        subtitle_ar="حدود EC ‏0.25/0.75/2.25 dS/m وSAR ‏10/18/26 (معتمدة 2026-12-24)",
        x_label_ar="EC (dS/m) — مقياس لوغاريتمي",
        y_label_ar="SAR",
        x_domain=EC_DOMAIN,
        y_domain=SAR_DOMAIN,
        x_log=True,
        x_ticks=(0.1, 0.25, 0.5, 0.75, 1, 2.25, 5, 10),
        y_ticks=(0, 10, 18, 26, 32),
        regions=regions,
        points=points,
        lang=lang,
    )


def wilcox_chart(points: Iterable[ChartPoint], lang: str = "ar") -> ChartResult:
    """مخطط Wilcox: EC (لوغاريتمي) أفقيًا مقابل Na% عموديًا بفئات 20/40/60/80.

    كل نقطة x=EC بـ dS/m وy=Na% بتعريف Wilcox ‏(Na+K) المعتمد.
    """
    labels = ("ممتاز <20", "جيد 20–40", "مقبول 40–60",
              "مشكوك فيه 60–80", "غير مناسب >80")
    regions = _bands_regions(WILCOX_NA_PERCENT_BOUNDS, NA_PERCENT_DOMAIN, labels)
    for region in regions:
        region["x0"], region["x1"] = EC_DOMAIN
    return _render_chart(
        chart_id="wilcox",
        title_ar="مخطط Wilcox — EC مقابل Na%",
        subtitle_ar="Na% = (Na+K)/(Ca+Mg+Na+K)×100 بفئات 20/40/60/80 (معتمدة 2026-12-24)",
        x_label_ar="EC (dS/m) — مقياس لوغاريتمي",
        y_label_ar="Na% (%)",
        x_domain=EC_DOMAIN,
        y_domain=NA_PERCENT_DOMAIN,
        x_log=True,
        x_ticks=(0.1, 0.25, 0.5, 0.75, 1, 2.25, 5, 10),
        y_ticks=(0, 20, 40, 60, 80, 100),
        regions=regions,
        points=points,
        lang=lang,
    )


def doneen_chart(points: Iterable[ChartPoint], lang: str = "ar") -> ChartResult:
    """مخطط Doneen بالتبسيط المعتمد: التركيز الكلي أفقيًا مقابل PI عموديًا.

    كل نقطة x=التركيز الكلي للكاتيونات (Ca+Mg+Na+K بـ meq/L، للعرض فقط)
    وy=PI %. الفئات بعتبتي 25/75 فقط؛ هذا ليس مخطط Doneen الأصلي
    بمنحنياته، والتركيز الكلي لا يدخل في حكم الفئة.
    """
    # من الأسفل: III ثم II ثم I؛ الألوان بعكس اتجاه الخطورة في _bands_regions
    regions = [
        {"x0": TOTAL_CATIONS_DOMAIN[0], "x1": TOTAL_CATIONS_DOMAIN[1],
         "y0": PI_DOMAIN[0], "y1": DONEEN_PI_BOUNDS[0],
         "fill": _SEVERITY_FILLS[3], "label": "الفئة III — غير مناسب (PI<25)"},
        {"x0": TOTAL_CATIONS_DOMAIN[0], "x1": TOTAL_CATIONS_DOMAIN[1],
         "y0": DONEEN_PI_BOUNDS[0], "y1": DONEEN_PI_BOUNDS[1],
         "fill": _SEVERITY_FILLS[1], "label": "الفئة II — جيد إلى هامشي (PI 25–75)"},
        {"x0": TOTAL_CATIONS_DOMAIN[0], "x1": TOTAL_CATIONS_DOMAIN[1],
         "y0": DONEEN_PI_BOUNDS[1], "y1": PI_DOMAIN[1],
         "fill": _SEVERITY_FILLS[0], "label": "الفئة I — مناسب (PI>75)"},
    ]
    return _render_chart(
        chart_id="doneen",
        title_ar="مخطط Doneen (تبسيط معتمد) — التركيز الكلي مقابل PI",
        subtitle_ar="عتبتا PI ‏25/75 فقط؛ ليس مخطط Doneen الأصلي بمنحنياته، "
                    "والتركيز الكلي للعرض لا للحكم",
        x_label_ar="التركيز الكلي للكاتيونات Ca+Mg+Na+K (meq/L)",
        y_label_ar="PI (%)",
        x_domain=TOTAL_CATIONS_DOMAIN,
        y_domain=PI_DOMAIN,
        x_log=False,
        x_ticks=(0, 5, 10, 15, 20),
        y_ticks=(0, 25, 50, 75, 100, 130),
        regions=regions,
        points=points,
        lang=lang,
    )
