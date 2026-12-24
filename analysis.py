#!/usr/bin/env python3
"""مقارنات وترتيب وبيانات خرائط لوحدة تقييم جودة مياه الري.

يعمل على قاعدة SQLite بالمخطط الحالي (`schema.sql`) ويقرأ النتائج
الحالية فقط (`v_current_indicator_results`)، فلا يعيد حساب المؤشرات ولا
يغيّر التعريفات المعتمدة من Djemi بتاريخ 2026-12-24.

اختيار التجميع صريح دائمًا في كل دالة (`aggregation`):

- ``"latest"`` (الافتراضي، كما في أمثلة `data-model.md`): أحدث عينة
  متاحة القيمة للبئر في الموسم.
- ``"mean"``: متوسط قيم عينات البئر المتاحة في الموسم.

والمقارنة الموسمية الرئيسية، بتوجيه Djemi الصريح، على كل آبار كل
موسم كما أُخذت عيناتها فعلًا بما أنها منطقة واحدة: متوسط كل موسم على
جميع آباره (قيمة واحدة لكل بئر بعد التجميع)، لوصف حالة المنطقة كما
عُيّنت في كل موسم. ويليها تحقق تكميلي مزدوج (paired) على الآبار
المشتركة بين الموسمين فقط، لتمييز تغيّر الآبار نفسها عن أثر اختلاف
مجموعة الآبار وعدد العينات بين الموسمين. آبار الموسم الواحد داخلة في
متوسط موسمها الرئيسي وتُعرض بنتائجها بأسمائها، وخارج متوسطات التحقق
التكميلي وفروقه. تُرافق كل قيمة أعداد الآبار والعينات المستخدمة
والكلية، والقيمة غير المتاحة تبقى ``None`` ولا تُعامل كصفر أبدًا
(البورون غير المقاس عند Djemi مثالها الدائم).
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from i18n import translate_text

# المؤشرات الـ14 بترتيب الحاسبة، مع الاسم العربي والوحدة
INDICATORS: dict[str, dict[str, str]] = {
    "na": {"name_ar": "الصوديوم Na⁺", "unit": "meq/L"},
    "sar": {"name_ar": "نسبة امتزاز الصوديوم SAR", "unit": "(meq/L)^0.5"},
    "na_percent_ssp": {"name_ar": "نسبة الصوديوم Na% (Wilcox)", "unit": "%"},
    "rsc": {"name_ar": "كربونات الصوديوم المتبقية RSC", "unit": "meq/L"},
    "kelly_ratio": {"name_ar": "نسبة Kelly", "unit": "dimensionless"},
    "pi": {"name_ar": "مؤشر النفاذية PI (Doneen)", "unit": "%"},
    "mh": {"name_ar": "خطر المغنيسيوم MH", "unit": "%"},
    "ps": {"name_ar": "الملوحة الكامنة PS (Doneen)", "unit": "meq/L"},
    "ec": {"name_ar": "التوصيلية الكهربائية EC", "unit": "dS/m"},
    "tds": {"name_ar": "المواد الذائبة الكلية TDS", "unit": "mg/L"},
    "cl": {"name_ar": "الكلوريد Cl⁻", "unit": "meq/L"},
    "hco3": {"name_ar": "البيكربونات HCO₃⁻", "unit": "meq/L"},
    "so4": {"name_ar": "الكبريتات SO₄²⁻", "unit": "meq/L"},
    "boron": {"name_ar": "البورون", "unit": "mg/L"},
}
INDICATOR_CODES = tuple(INDICATORS)

# قياسات وصفية (بنية ملف Djemi): تُقارن وتُرتَّب وتُرسَم بقيمها فقط،
# بلا عتبات حكم ولا ألوان صلاحية.
DESCRIPTIVE_MEASUREMENTS: dict[str, dict[str, str]] = {
    "ph": {"name_ar": "الحموضة pH (وصفي)", "unit": "—"},
    "dissolved_oxygen": {"name_ar": "الأكسجين الذائب (وصفي)",
                         "unit": "mg/L"},
    "piezometric_level": {
        "name_ar": "عمق الماء من سطح الأرض (بيزومتر، وصفي)",
        "unit": "m"},
}
DESCRIPTIVE_CODES = tuple(DESCRIPTIVE_MEASUREMENTS)
ALL_MEASURES = {**INDICATORS, **DESCRIPTIVE_MEASUREMENTS}

SEASONS_AR = {"summer": "صيفي", "winter": "شتوي"}
SEASONS_EN = {"summer": "Summer", "winter": "Winter"}
for _measure in ALL_MEASURES.values():
    _measure["name_en"] = translate_text(_measure["name_ar"], "en")
AGGREGATIONS_AR = {
    "latest": "أحدث عينة متاحة القيمة لكل بئر في الموسم",
    "mean": "متوسط قيم عينات البئر المتاحة في الموسم",
}
AGGREGATIONS_EN = {
    key: translate_text(value, "en") for key, value in AGGREGATIONS_AR.items()}


def _add_en(obj: Any) -> Any:
    """يضيف مرايا *_en لكل قيمة نصية *_ar في بنية النتيجة، دون تغيير الأصل."""
    if isinstance(obj, dict):
        for key, value in list(obj.items()):
            if key.endswith("_ar") and isinstance(value, str):
                obj.setdefault(key[:-3] + "_en", translate_text(value, "en"))
            elif key.endswith("_ar") and isinstance(value, list):
                obj.setdefault(key[:-3] + "_en",
                               [translate_text(v, "en") if isinstance(v, str)
                                else v for v in value])
            else:
                _add_en(value)
    elif isinstance(obj, list):
        for item in obj:
            _add_en(item)
    return obj

# ألوان فئات الخريطة من الأقل خطورة إلى الأعلى (كما في charts.py تقريبًا)
_GREEN = "#cfe8c9"
_YELLOW = "#f7e7ae"
_ORANGE = "#f8cf9f"
_RED = "#f2a9a9"
_DARK_RED = "#e07a7a"

# فئات تصنيف كل مؤشر لألوان الخريطة ومفتاحها، مطابقة لحدود الحاسبة
# المعتمدة حرفيًا (شمول الحدود كما في irrigation_water_quality.py).
# كل فئة: (الحد الأعلى أو None، هل الحد مشمول، وسم الفترة، وسم التصنيف، اللون)
# ملاحظتان: PS مشروطة بنفاذية التربة (انظر ps_bands)، وSO4 بلا عتبة
# صلاحية في FAO ففئتاه «ضمن/فوق النطاق المعتاد» فقط وليستا حكم صلاحية.
_Band = tuple[Optional[float], bool, str, str, str]
INDICATOR_BANDS: dict[str, tuple[_Band, ...]] = {
    "na": (
        (3.0, False, "< 3", "لا قيد للري بالرش (FAO)", _GREEN),
        (None, True, "≥ 3", "قيد للري بالرش (FAO)", _ORANGE),
    ),
    "sar": (
        (3.0, False, "< 3", "لا قيد (FAO)", _GREEN),
        (9.0, True, "3 – 9", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 9", "قيد شديد (FAO)", _RED),
    ),
    "na_percent_ssp": (
        (20.0, False, "< 20", "ممتاز (Wilcox)", _GREEN),
        (40.0, False, "20 – <40", "جيد (Wilcox)", "#e6efc0"),
        (60.0, False, "40 – <60", "مقبول (Wilcox)", _YELLOW),
        (80.0, False, "60 – <80", "مشكوك فيه (Wilcox)", _ORANGE),
        (None, True, "≥ 80", "غير مناسب (Wilcox)", _RED),
    ),
    "rsc": (
        (1.25, False, "< 1.25", "آمن (Eaton)", _GREEN),
        (2.5, True, "1.25 – 2.5", "هامشي/مشكوك فيه (Eaton)", _YELLOW),
        (None, True, "> 2.5", "غير مناسب (Eaton)", _RED),
    ),
    "kelly_ratio": (
        (1.0, False, "< 1", "مناسب (Kelly)", _GREEN),
        (1.0, True, "= 1", "حدّي (Kelly)", _YELLOW),
        (None, True, "> 1", "غير مناسب (Kelly)", _RED),
    ),
    "pi": (  # الأعلى أفضل هنا، عكس بقية المؤشرات
        (25.0, False, "< 25", "الفئة III — غير مناسب (Doneen)", _RED),
        (75.0, True, "25 – 75", "الفئة II — جيد إلى هامشي (Doneen)", _YELLOW),
        (None, True, "> 75", "الفئة I — مناسب (Doneen)", _GREEN),
    ),
    "mh": (
        (50.0, False, "< 50", "مناسب (Szabolcs & Darab)", _GREEN),
        (50.0, True, "= 50", "حدّي", _YELLOW),
        (None, True, "> 50", "ضار/غير مناسب (Szabolcs & Darab)", _RED),
    ),
    "ec": (
        (0.7, False, "< 0.7", "لا قيد ملوحة (FAO)", _GREEN),
        (3.0, True, "0.7 – 3.0", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 3.0", "قيد شديد (FAO)", _RED),
    ),
    "tds": (
        (450.0, False, "< 450", "لا قيد ملوحة (FAO)", _GREEN),
        (2000.0, True, "450 – 2000", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 2000", "قيد شديد (FAO)", _RED),
    ),
    "cl": (
        (4.0, False, "< 4", "لا قيد (FAO، ري سطحي)", _GREEN),
        (10.0, True, "4 – 10", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 10", "قيد شديد (FAO)", _RED),
    ),
    "hco3": (
        (1.5, False, "< 1.5", "لا قيد (FAO، رش علوي)", _GREEN),
        (8.5, True, "1.5 – 8.5", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 8.5", "قيد شديد (FAO)", _RED),
    ),
    "so4": (
        (20.0, True, "≤ 20", "ضمن النطاق المعتاد (FAO) — ليس حكم صلاحية", "#dcefe2"),
        (None, True, "> 20", "فوق النطاق المعتاد (FAO) — ليس حكم صلاحية", _ORANGE),
    ),
    "boron": (
        (0.7, False, "< 0.7", "لا قيد (FAO)", _GREEN),
        (3.0, True, "0.7 – 3.0", "قيد طفيف إلى متوسط (FAO)", _YELLOW),
        (None, True, "> 3.0", "قيد شديد (FAO)", _RED),
    ),
}

# عتبتا PS بحسب نفاذية التربة (Doneen، كما في الحاسبة المعتمدة)
PS_THRESHOLDS = {"low": (3.0, 5.0), "medium": (5.0, 10.0), "high": (7.0, 15.0)}
PERMEABILITY_AR = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية"}


def ps_bands(soil_permeability: str = "low") -> tuple[_Band, ...]:
    """فئات PS لنفاذية تربة معينة؛ الافتراضي «منخفضة» الأكثر تحفظًا."""
    if soil_permeability not in PS_THRESHOLDS:
        raise ValueError("soil_permeability يجب أن تكون low أو medium أو high")
    low_t, high_t = PS_THRESHOLDS[soil_permeability]
    return (
        (low_t, False, f"< {low_t:g}", "ممتاز إلى جيد (Doneen)", _GREEN),
        (high_t, True, f"{low_t:g} – {high_t:g}", "جيد إلى ضار (Doneen)", _YELLOW),
        (None, True, f"> {high_t:g}", "ضار إلى غير مرضٍ (Doneen)", _RED),
    )


def indicator_bands(indicator: str,
                    soil_permeability: str = "low") -> tuple[_Band, ...]:
    """فئات مؤشر لألوان الخريطة، بحدود الحاسبة المعتمدة نفسها."""
    if indicator in DESCRIPTIVE_MEASUREMENTS:
        # لون محايد واحد: قيمة وصفية بلا عتبة حكم مخترعة
        return ((None, True, "كل القيم",
                 "قياس وصفي — لا عتبة حكم", "#dbe7f3"),)
    if indicator == "ps":
        return ps_bands(soil_permeability)
    if indicator not in INDICATOR_BANDS:
        raise ValueError(f"مؤشر غير معروف: {indicator!r}")
    return INDICATOR_BANDS[indicator]


def classify_band(indicator: str, value: Optional[float],
                  soil_permeability: str = "low") -> Optional[dict[str, str]]:
    """فئة قيمة مؤشر (وسم الفترة والتصنيف واللون)، أو None إن غير متاحة."""
    if value is None or (isinstance(value, float)
                          and (math.isnan(value) or math.isinf(value))):
        return None
    for upper, inclusive, interval_ar, label_ar, color in indicator_bands(
            indicator, soil_permeability):
        if upper is None or value < upper or (inclusive and value == upper):
            return _add_en({"interval_ar": interval_ar,
                    "classification_ar": label_ar, "color": color})
    raise AssertionError("فئات المؤشر لا تغطي القيمة")  # لا يحدث: آخر فئة مفتوحة


# ---------------------------------------------------------------------------
# اتصال وقراءة أساسية
# ---------------------------------------------------------------------------

def _connect(db: str | Path | sqlite3.Connection) -> tuple[sqlite3.Connection, bool]:
    """يقبل مسار قاعدة أو اتصالًا قائمًا؛ يعيد (الاتصال، هل نملك إغلاقه)."""
    if isinstance(db, sqlite3.Connection):
        db.row_factory = sqlite3.Row
        return db, False
    path = Path(db)
    if not path.exists():
        raise FileNotFoundError(f"قاعدة البيانات غير موجودة: {path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn, True


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _well_coord_sql(conn: sqlite3.Connection, alias: str = "w") -> str:
    """أعمدة إحداثيات البئر، مع NULL لقاعدة أُنشئت بمخطط أقدم."""
    columns = _table_columns(conn, "wells")
    parts = []
    for column in ("latitude_wgs84", "longitude_wgs84",
                   "coordinate_x", "coordinate_y", "coordinate_system"):
        parts.append(f"{alias}.{column}" if column in columns
                     else f"NULL AS {column}")
    return ", ".join(parts)


def _check_aggregation(aggregation: str) -> None:
    if aggregation not in AGGREGATIONS_AR:
        raise ValueError(
            f"aggregation يجب أن تكون latest أو mean، لا {aggregation!r}")


def _check_season(season_code: str) -> None:
    if season_code not in SEASONS_AR:
        raise ValueError(f"season_code يجب أن تكون summer أو winter، لا {season_code!r}")


def _check_indicator(indicator: str) -> None:
    if indicator not in INDICATORS and indicator not in DESCRIPTIVE_MEASUREMENTS:
        raise ValueError(
            f"مؤشر غير معروف: {indicator!r}؛ المتاح: "
            f"{', '.join(INDICATOR_CODES + DESCRIPTIVE_CODES)}")


def filter_samples(
    db: str | Path | sqlite3.Connection,
    *,
    region_code: Optional[str] = None,
    well_code: Optional[str] = None,
    season_code: Optional[str] = None,
    season_year: Optional[int] = None,
) -> list[dict[str, Any]]:
    """عينات مصفّاة حسب المنطقة و/أو البئر و/أو الموسم، الأحدث أولًا."""
    if season_code is not None:
        _check_season(season_code)
    clauses, params = [], []
    if region_code is not None:
        clauses.append("reg.region_code = ?")
        params.append(region_code)
    if well_code is not None:
        clauses.append("w.well_code = ?")
        params.append(well_code)
    if season_code is not None:
        clauses.append("s.season_code = ?")
        params.append(season_code)
    if season_year is not None:
        clauses.append("s.season_year = ?")
        params.append(season_year)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    conn, own = _connect(db)
    try:
        rows = conn.execute(
            f"""
            SELECT s.id AS sample_id, s.sample_code, s.sampled_at,
                   s.season_code, s.season_year,
                   w.id AS well_id, w.well_code, w.name_ar AS well_name_ar,
                   {_well_coord_sql(conn)},
                   reg.region_code, reg.name_ar AS region_name_ar
            FROM samples s
            JOIN wells w ON w.id = s.well_id
            LEFT JOIN regions reg ON reg.id = w.region_id
            {where}
            ORDER BY s.sampled_at DESC, s.sample_code
            """, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def list_regions(db: str | Path | sqlite3.Connection) -> list[dict[str, Any]]:
    conn, own = _connect(db)
    try:
        rows = conn.execute(
            "SELECT region_code, name_ar FROM regions ORDER BY region_code"
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def available_seasons(db: str | Path | sqlite3.Connection) -> list[dict[str, Any]]:
    """المواسم الموجودة فعلًا في العينات، الأحدث أولًا."""
    conn, own = _connect(db)
    try:
        rows = conn.execute(
            """
            SELECT season_code, season_year, COUNT(*) AS n_samples
            FROM samples
            WHERE season_code IS NOT NULL AND season_year IS NOT NULL
            GROUP BY season_code, season_year
            ORDER BY season_year DESC, season_code
            """).fetchall()
        return [dict(row) for row in rows]
    finally:
        if own:
            conn.close()


# ---------------------------------------------------------------------------
# تجميع نقي قابل للاختبار
# ---------------------------------------------------------------------------

def aggregate_values(
    dated_values: Sequence[tuple[str, Optional[float]]],
    aggregation: str = "latest",
) -> dict[str, Any]:
    """يجمّع قيم مؤشر لبئر في موسم: أحدث متاحة أو متوسط المتاحة.

    المدخل أزواج (تاريخ الأخذ ISO، القيمة أو None لغير المتاحة).
    النتيجة: value (أو None)، وn_used عدد العينات المساهمة فعلًا في
    القيمة (1 مع «الأحدث»، وكل المتاحة مع «المتوسط»)، وn_available
    عدد المتاحة، وn_total الكلي، وsampled_at أحدث تاريخ مستخدم.
    """
    _check_aggregation(aggregation)
    available = [(date, value) for date, value in dated_values
                 if value is not None]
    result: dict[str, Any] = {
        "value": None, "n_used": 0, "n_available": len(available),
        "n_total": len(dated_values), "sampled_at": None,
    }
    if not available:
        return result
    if aggregation == "latest":
        date, value = max(available, key=lambda item: item[0] or "")
        result.update(value=value, sampled_at=date, n_used=1)
    else:
        result["value"] = sum(v for _, v in available) / len(available)
        result["sampled_at"] = max((date for date, _ in available),
                                   key=lambda d: d or "")
        result["n_used"] = len(available)
    return result


def compare_values(value_a: Optional[float],
                   value_b: Optional[float]) -> dict[str, Any]:
    """فرق (ب − أ) ونسبة تغيره؛ غير المتاح أو الأساس الصفري يبقى None."""
    if value_a is None or value_b is None:
        return {"difference": None, "percent_change": None,
                "note_ar": "أحد الموسمين غير متاح، فلا فرق ولا نسبة تغير."}
    difference = value_b - value_a
    if value_a == 0:
        return {"difference": difference, "percent_change": None,
                "note_ar": "قيمة الموسم الأول صفر، فنسبة التغير غير معرّفة."}
    return {"difference": difference,
            # |الأساس| لأن RSC قد يكون سالبًا؛ إشارة النسبة من الفرق نفسه
            "percent_change": difference / abs(value_a) * 100.0,
            "note_ar": None}


# ---------------------------------------------------------------------------
# قراءة نتائج المؤشرات الحالية مجمّعة على مستوى البئر
# ---------------------------------------------------------------------------

def _well_indicator_rows(
    conn: sqlite3.Connection,
    *,
    season_code: str,
    season_year: int,
    region_code: Optional[str] = None,
    well_code: Optional[str] = None,
    indicator: Optional[str] = None,
) -> list[dict[str, Any]]:
    """صفوف نتائج حالية خام (عينة × مؤشر) ضمن نطاق وموسم."""
    if indicator in DESCRIPTIVE_MEASUREMENTS:
        return _well_descriptive_rows(
            conn, season_code=season_code, season_year=season_year,
            region_code=region_code, well_code=well_code,
            analyte=indicator)
    clauses = ["season_code = ?", "season_year = ?"]
    params: list[Any] = [season_code, season_year]
    if region_code is not None:
        clauses.append("region_code = ?")
        params.append(region_code)
    if well_code is not None:
        clauses.append("well_code = ?")
        params.append(well_code)
    if indicator is not None:
        clauses.append("indicator_code = ?")
        params.append(indicator)
    rows = conn.execute(
        f"""
        SELECT well_id, well_code, well_name_ar, region_code, region_name_ar,
               latitude_wgs84, longitude_wgs84,
               sample_code, sampled_at, indicator_code, value, unit,
               classification_ar, is_estimated
        FROM v_current_indicator_results
        WHERE {' AND '.join(clauses)}
        ORDER BY well_code, sampled_at, sample_code
        """, params).fetchall()
    return [dict(row) for row in rows]


def _well_descriptive_rows(
    conn: sqlite3.Connection, *, season_code: str, season_year: int,
    region_code: Optional[str], well_code: Optional[str], analyte: str,
) -> list[dict[str, Any]]:
    """صفوف قياس وصفي واحد (pH/أكسجين/بيزومتر) بشكل صفوف المؤشرات."""
    if "value_canonical" not in _table_columns(conn, "sample_measurements"):
        return []
    clauses = ["s.season_code = ?", "s.season_year = ?",
               "m.analyte_code = ?"]
    params: list[Any] = [season_code, season_year, analyte]
    if region_code is not None:
        clauses.append("reg.region_code = ?"); params.append(region_code)
    if well_code is not None:
        clauses.append("w.well_code = ?"); params.append(well_code)
    rows = conn.execute(
        f"""
        SELECT w.id AS well_id, w.well_code, w.name_ar AS well_name_ar,
               reg.region_code, reg.name_ar AS region_name_ar,
               {_well_coord_sql(conn)},
               s.sample_code, s.sampled_at,
               m.analyte_code AS indicator_code,
               m.value_canonical AS value,
               '{DESCRIPTIVE_MEASUREMENTS[analyte]["unit"]}' AS unit,
               'قياس وصفي — لا عتبة حكم' AS classification_ar,
               0 AS is_estimated
        FROM samples s
        JOIN wells w ON w.id = s.well_id
        LEFT JOIN regions reg ON reg.id = w.region_id
        JOIN sample_measurements m ON m.sample_id = s.id
        WHERE {' AND '.join(clauses)}
        ORDER BY w.well_code, s.sampled_at, s.sample_code
        """, params).fetchall()
    return [dict(row) for row in rows]


def _aggregate_by_well(
    rows: Iterable[dict[str, Any]], aggregation: str,
) -> dict[tuple[str, str], dict[str, Any]]:
    """يجمّع صفوفًا خامًا إلى قيمة لكل (بئر، مؤشر) مع الأعداد والبيانات."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((row["well_code"], row["indicator_code"]),
                           []).append(row)
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for (well_code, indicator), items in grouped.items():
        agg = aggregate_values(
            [(item["sampled_at"], item["value"]) for item in items],
            aggregation)
        first = items[0]
        latest_item = max(items, key=lambda item: item["sampled_at"] or "")
        result[(well_code, indicator)] = {
            "well_code": well_code,
            "well_name_ar": first["well_name_ar"],
            "region_code": first["region_code"],
            "region_name_ar": first["region_name_ar"],
            "latitude_wgs84": first["latitude_wgs84"],
            "longitude_wgs84": first["longitude_wgs84"],
            "indicator_code": indicator,
            "unit": first["unit"],
            "value": agg["value"],
            "n_used": agg["n_used"],
            "n_available": agg["n_available"],
            "n_total": agg["n_total"],
            "sampled_at": agg["sampled_at"],
            # تصنيف أحدث عينة يصلح وصفًا لقيمة «الأحدث» فقط؛ مع المتوسط
            # يُترك None حتى لا يُنسب تصنيف عينة إلى متوسط
            "classification_ar": (
                latest_item["classification_ar"]
                if aggregation == "latest" and agg["value"] is not None
                else None),
            "is_estimated": bool(latest_item["is_estimated"])
            if aggregation == "latest" else None,
        }
    return result


def _subject_wells(
    conn: sqlite3.Connection, *,
    well_code: Optional[str], region_code: Optional[str],
) -> list[dict[str, Any]]:
    """آبار نطاق المقارنة (بئر واحد أو آبار منطقة) ولو بلا عينات موسمية."""
    if well_code is not None:
        rows = conn.execute(
            f"""
            SELECT w.well_code, w.name_ar AS well_name_ar,
                   reg.region_code, reg.name_ar AS region_name_ar,
                   {_well_coord_sql(conn)}
            FROM wells w LEFT JOIN regions reg ON reg.id = w.region_id
            WHERE w.well_code = ?
            """, (well_code,)).fetchall()
    elif region_code is not None:
        rows = conn.execute(
            f"""
            SELECT w.well_code, w.name_ar AS well_name_ar,
                   reg.region_code, reg.name_ar AS region_name_ar,
                   {_well_coord_sql(conn)}
            FROM wells w JOIN regions reg ON reg.id = w.region_id
            WHERE reg.region_code = ?
            ORDER BY w.well_code
            """, (region_code,)).fetchall()
    else:
        # كل الآبار (ملف بلا عمود منطقة): مقارنة/ترتيب شاملان
        rows = conn.execute(
            f"""
            SELECT w.well_code, w.name_ar AS well_name_ar,
                   reg.region_code, reg.name_ar AS region_name_ar,
                   {_well_coord_sql(conn)}
            FROM wells w LEFT JOIN regions reg ON reg.id = w.region_id
            ORDER BY w.well_code
            """).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# مقارنة موسمية
# ---------------------------------------------------------------------------

def _season_sample_counts(
    conn: sqlite3.Connection, *, season_code: str, season_year: int,
    well_code: Optional[str], region_code: Optional[str],
) -> dict[str, int]:
    """عدد عينات كل بئر أُخذت فعلًا في موسم، ضمن نطاق المقارنة."""
    clauses = ["s.season_code = ?", "s.season_year = ?"]
    params: list[Any] = [season_code, season_year]
    if well_code is not None:
        clauses.append("w.well_code = ?"); params.append(well_code)
    if region_code is not None:
        clauses.append("reg.region_code = ?"); params.append(region_code)
    rows = conn.execute(
        f"""
        SELECT w.well_code, COUNT(*) AS n_samples
        FROM samples s
        JOIN wells w ON w.id = s.well_id
        LEFT JOIN regions reg ON reg.id = w.region_id
        WHERE {' AND '.join(clauses)}
        GROUP BY w.well_code
        """, params).fetchall()
    return {row["well_code"]: row["n_samples"] for row in rows}


def compare_seasons(
    db: str | Path | sqlite3.Connection,
    *,
    season_year: int,
    well_code: Optional[str] = None,
    region_code: Optional[str] = None,
    season_a: str = "winter",
    season_b: str = "summer",
    aggregation: str = "latest",
) -> dict[str, Any]:
    """مقارنة موسمية رئيسية على كل الآبار وتحقق تكميلي على المشتركة.

    بتوجيه Djemi الصريح، المقارنة الرئيسية على كل آبار كل موسم كما
    أُخذت عيناتها فعلًا بما أنها منطقة واحدة، رغم أن آبار الموسمين
    ليست متطابقة وعدد العينات يختلف. ويليها تحقق مزدوج (paired) على
    المشتركة فقط لتمييز تغيّر الآبار نفسها:

    - ``season_summary``: عدد عينات وآبار كل موسم كما أُخذت فعلًا.
    - ``rows``/``descriptive_rows`` (الرئيسية): متوسط كل موسم على
      جميع آبار ذلك الموسم التي تتوفر قيمة القياس لها (قيمة واحدة
      لكل بئر بعد التجميع)، والفرق ونسبة التغير بين المتوسطين، مع
      عدد الآبار والعينات المستخدمة والكلية لكل موسم وقياس.
    - ``paired_rows``/``paired_descriptive_rows`` (التكميلي):
      متوسطا الموسمين والفرق ونسبة التغير على الآبار المشتركة التي
      تتوفر قيمة القياس لها في الموسمين معًا فقط
      (``n_paired_wells`` لكل قياس).
    - ``common_wells``: فروق كل بئر مشترك لكل قياس.
    - ``only_a_wells``/``only_b_wells``: آبار موسم واحد فقط بأسمائها
      ونتائجها؛ داخلة في متوسط موسمها الرئيسي، وخارج متوسطات
      التحقق التكميلي وفروقه.

    الفرق = قيمة الموسم الثاني − الأول. تجميع البئر الواحد داخل
    الموسم بأحدث عينة متاحة أو بمتوسط عيناته بحسب ``aggregation``.
    """
    _check_aggregation(aggregation)
    _check_season(season_a)
    _check_season(season_b)
    if season_a == season_b:
        raise ValueError("الموسمان المقارنان يجب أن يختلفا")
    if well_code is not None and region_code is not None:
        raise ValueError("حدّد واحدًا فقط: well_code أو region_code، "
                         "أو لا شيء لكل الآبار")

    conn, own = _connect(db)
    try:
        wells = _subject_wells(conn, well_code=well_code,
                               region_code=region_code)
        if not wells:
            subject = well_code or region_code or "كل الآبار"
            raise ValueError(f"لا بئر/منطقة بهذا الرمز: {subject!r}")
        sample_counts = {
            season: _season_sample_counts(
                conn, season_code=season, season_year=season_year,
                well_code=well_code, region_code=region_code)
            for season in (season_a, season_b)
        }
        per_season: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        for season in (season_a, season_b):
            rows = _well_indicator_rows(
                conn, season_code=season, season_year=season_year,
                region_code=region_code, well_code=well_code)
            for analyte in DESCRIPTIVE_CODES:
                rows.extend(_well_descriptive_rows(
                    conn, season_code=season, season_year=season_year,
                    region_code=region_code, well_code=well_code,
                    analyte=analyte))
            per_season[season] = _aggregate_by_well(rows, aggregation)
    finally:
        if own:
            conn.close()

    wells_by_code = {well["well_code"]: well for well in wells}
    sampled_a = [code for code in wells_by_code
                 if sample_counts[season_a].get(code, 0) > 0]
    sampled_b = [code for code in wells_by_code
                 if sample_counts[season_b].get(code, 0) > 0]
    common_codes = [code for code in sampled_a if code in sampled_b]
    only_a_codes = [code for code in sampled_a if code not in sampled_b]
    only_b_codes = [code for code in sampled_b if code not in sampled_a]

    def season_summary(season: str, codes: list[str]) -> dict[str, Any]:
        return {
            "season_code": season,
            "season_ar": SEASONS_AR[season],
            "season_year": season_year,
            "n_samples": sum(sample_counts[season].get(code, 0)
                             for code in codes),
            "n_wells": len(codes),
            "well_codes": list(codes),
        }

    summaries = {
        "a": season_summary(season_a, sampled_a),
        "b": season_summary(season_b, sampled_b),
    }

    def aggregated(season: str, well_code_: str,
                   code: str) -> Optional[dict[str, Any]]:
        return per_season[season].get((well_code_, code))

    def measure_entry(code: str, item: Optional[dict[str, Any]]) -> dict[str, Any]:
        return {
            "indicator_code": code,
            "name_ar": ALL_MEASURES[code]["name_ar"],
            "unit": ALL_MEASURES[code]["unit"],
            "value": item["value"] if item else None,
            "classification_ar": item["classification_ar"] if item else None,
            "n_used": item["n_used"] if item else 0,
            "n_available": item["n_available"] if item else 0,
            "n_total": item["n_total"] if item else 0,
            "sampled_at": item["sampled_at"] if item else None,
        }

    def well_entry(code_well: str) -> dict[str, Any]:
        well = wells_by_code[code_well]
        return {
            "well_code": code_well,
            "well_name_ar": well["well_name_ar"],
            "region_code": well["region_code"],
            "region_name_ar": well["region_name_ar"],
            "latitude_wgs84": well["latitude_wgs84"],
            "longitude_wgs84": well["longitude_wgs84"],
            "n_samples_a": sample_counts[season_a].get(code_well, 0),
            "n_samples_b": sample_counts[season_b].get(code_well, 0),
        }

    all_codes = INDICATOR_CODES + DESCRIPTIVE_CODES
    common_wells = []
    for code_well in common_codes:
        entry = well_entry(code_well)
        measures = {}
        for code in all_codes:
            item_a = aggregated(season_a, code_well, code)
            item_b = aggregated(season_b, code_well, code)
            value_a = item_a["value"] if item_a else None
            value_b = item_b["value"] if item_b else None
            compared = compare_values(value_a, value_b)
            if code == "boron" and value_a is None and value_b is None:
                compared["note_ar"] = (
                    "البورون غير مقاس في الموسمين: غير متاح — غير مقاس، "
                    "ولا يُعامل كصفر.")
            if code == "piezometric_level" \
                    and compared["difference"] is not None:
                diff = compared["difference"]
                compared["interpretation_ar"] = (
                    "زاد عمق الماء من السطح، أي انخفض منسوب الماء"
                    if diff > 0 else
                    "نقص عمق الماء من السطح، أي ارتفع منسوب الماء"
                    if diff < 0 else "لم يتغير عمق الماء من السطح")
            measures[code] = {
                "indicator_code": code,
                "name_ar": ALL_MEASURES[code]["name_ar"],
                "unit": ALL_MEASURES[code]["unit"],
                "value_a": value_a, "value_b": value_b,
                **compared,
                "classification_a_ar": item_a["classification_ar"]
                if item_a else None,
                "classification_b_ar": item_b["classification_ar"]
                if item_b else None,
                "n_used_a": item_a["n_used"] if item_a else 0,
                "n_used_b": item_b["n_used"] if item_b else 0,
                "n_total_a": item_a["n_total"] if item_a else 0,
                "n_total_b": item_b["n_total"] if item_b else 0,
            }
        entry["measures"] = measures
        common_wells.append(entry)

    def only_wells(codes: list[str], season: str) -> list[dict[str, Any]]:
        result = []
        for code_well in codes:
            entry = well_entry(code_well)
            entry["season_code"] = season
            entry["season_ar"] = SEASONS_AR[season]
            entry["n_samples"] = sample_counts[season].get(code_well, 0)
            entry["measures"] = {
                code: measure_entry(
                    code, aggregated(season, code_well, code))
                for code in all_codes
            }
            result.append(entry)
        return result

    def all_wells_rows(codes: Sequence[str]) -> list[dict[str, Any]]:
        """المقارنة الرئيسية: متوسط كل موسم على جميع آبار ذلك الموسم."""
        rows = []
        for code in codes:
            used: dict[str, list[tuple[str, dict[str, Any]]]] = {}
            for season, sampled in ((season_a, sampled_a),
                                    (season_b, sampled_b)):
                entries = []
                for code_well in sampled:
                    item = aggregated(season, code_well, code)
                    if item and item["value"] is not None:
                        entries.append((code_well, item))
                used[season] = entries
            entries_a, entries_b = used[season_a], used[season_b]
            value_a = (sum(item["value"] for _w, item in entries_a)
                       / len(entries_a) if entries_a else None)
            value_b = (sum(item["value"] for _w, item in entries_b)
                       / len(entries_b) if entries_b else None)
            compared = compare_values(value_a, value_b)
            if code == "boron" and value_a is None and value_b is None:
                compared["note_ar"] = (
                    "البورون غير مقاس: غير متاح — غير مقاس في كل آبار "
                    "الموسمين، فلا متوسط ولا فرق، ولا يُعامل كصفر.")
            elif code == "piezometric_level" \
                    and compared["difference"] is not None:
                diff = compared["difference"]
                compared["interpretation_ar"] = (
                    "زاد متوسط عمق الماء من السطح على كل آبار الموسم، "
                    "أي انخفض منسوب الماء"
                    if diff > 0 else
                    "نقص متوسط عمق الماء من السطح على كل آبار الموسم، "
                    "أي ارتفع منسوب الماء"
                    if diff < 0 else
                    "لم يتغير متوسط عمق الماء من السطح على كل آبار الموسم")
            rows.append({
                "indicator_code": code,
                "name_ar": ALL_MEASURES[code]["name_ar"],
                "unit": ALL_MEASURES[code]["unit"],
                "value_a": value_a, "value_b": value_b,
                **compared,
                "basis": "all_wells",
                "well_codes_used_a": [w for w, _i in entries_a],
                "well_codes_used_b": [w for w, _i in entries_b],
                "n_wells_used_a": len(entries_a),
                "n_wells_used_b": len(entries_b),
                "n_wells_season_a": summaries["a"]["n_wells"],
                "n_wells_season_b": summaries["b"]["n_wells"],
                "n_samples_used_a": sum(i["n_used"] for _w, i in entries_a),
                "n_samples_used_b": sum(i["n_used"] for _w, i in entries_b),
                "n_samples_total_a": summaries["a"]["n_samples"],
                "n_samples_total_b": summaries["b"]["n_samples"],
                "n_paired_wells": sum(
                    1 for code_well in common_codes
                    if (aggregated(season_a, code_well, code) or {})
                    .get("value") is not None
                    and (aggregated(season_b, code_well, code) or {})
                    .get("value") is not None),
                "n_common_wells": len(common_codes),
            })
        return rows

    def paired_rows(codes: Sequence[str]) -> list[dict[str, Any]]:
        rows = []
        for code in codes:
            paired = []
            for code_well in common_codes:
                item_a = aggregated(season_a, code_well, code)
                item_b = aggregated(season_b, code_well, code)
                if item_a and item_b and item_a["value"] is not None \
                        and item_b["value"] is not None:
                    paired.append((code_well, item_a, item_b))
            value_a = (sum(item_a["value"] for _w, item_a, _b in paired)
                       / len(paired) if paired else None)
            value_b = (sum(item_b["value"] for _w, _a, item_b in paired)
                       / len(paired) if paired else None)
            compared = compare_values(value_a, value_b)
            if not paired:
                compared["note_ar"] = (
                    "البورون غير مقاس: غير متاح — غير مقاس في الآبار "
                    "المشتركة، فلا متوسط مزدوج ولا فرق، ولا يُعامل كصفر."
                    if code == "boron" else
                    "لا بئر مشترك تتوفر له قيمة هذا القياس في الموسمين "
                    "معًا، فلا متوسط مزدوج ولا فرق.")
            elif code == "piezometric_level" \
                    and compared["difference"] is not None:
                diff = compared["difference"]
                compared["interpretation_ar"] = (
                    "زاد عمق الماء من السطح في الآبار المشتركة، "
                    "أي انخفض منسوب الماء"
                    if diff > 0 else
                    "نقص عمق الماء من السطح في الآبار المشتركة، "
                    "أي ارتفع منسوب الماء"
                    if diff < 0 else
                    "لم يتغير متوسط عمق الماء من السطح في الآبار المشتركة")
            rows.append({
                "indicator_code": code,
                "name_ar": ALL_MEASURES[code]["name_ar"],
                "unit": ALL_MEASURES[code]["unit"],
                "value_a": value_a, "value_b": value_b,
                **compared,
                "basis": "paired_common_wells",
                "paired_well_codes": [w for w, _a, _b in paired],
                "n_paired_wells": len(paired),
                "n_common_wells": len(common_codes),
                # أسماء قديمة للتوافق: المستخدَمة الآن هي آبار المقارنة
                # المزدوجة نفسها في الموسمين، لا كل آبار كل موسم.
                "n_wells_used_a": len(paired),
                "n_wells_used_b": len(paired),
                "n_wells_total": len(common_codes),
                "n_wells_season_a": summaries["a"]["n_wells"],
                "n_wells_season_b": summaries["b"]["n_wells"],
                "n_samples_used_a": sum(i["n_used"] for _w, i, _b in paired),
                "n_samples_used_b": sum(i["n_used"] for _w, _a, i in paired),
                "n_samples_total_a": summaries["a"]["n_samples"],
                "n_samples_total_b": summaries["b"]["n_samples"],
            })
        return rows

    return _add_en({
        "subject": {
            "well_code": well_code, "region_code": region_code,
            "name_ar": (wells[0]["well_name_ar"] if well_code
                        else wells[0]["region_name_ar"] if region_code
                        else "كل الآبار"),
            "n_wells": len(wells),
        },
        "season_year": season_year,
        "season_a": season_a, "season_b": season_b,
        "season_a_ar": SEASONS_AR[season_a],
        "season_b_ar": SEASONS_AR[season_b],
        "aggregation": aggregation,
        "aggregation_ar": AGGREGATIONS_AR[aggregation],
        "basis_ar": (
            "المقارنة الرئيسية على كل آبار كل موسم كما أُخذت عيناتها "
            "فعلًا، بما أنها منطقة واحدة: متوسط كل موسم على جميع آباره "
            "يصف حالة المنطقة كما عُيّنت في ذلك الموسم. والتحقق "
            "التكميلي على الآبار المشتركة فقط يصف تغيّر الآبار نفسها. "
            "تنبيه: اختلاف مجموعة الآبار وعدد العينات بين الموسمين قد "
            "يؤثر في متوسط كل الآبار حتى داخل منطقة واحدة، فلا يُقرأ "
            "فرقه وحده دليل تغيّر الآبار نفسها دون مراجعة التحقق "
            "التكميلي."),
        "all_wells_basis_ar": (
            "متوسط كل موسم على جميع آبار ذلك الموسم التي تتوفر قيمة "
            "القياس لها، بقيمة واحدة لكل بئر بعد التجميع المعلن؛ آبار "
            "الموسم الواحد داخلة في متوسط موسمها."),
        "paired_basis_ar": (
            "تحقق تكميلي مزدوج (paired) على الآبار المشتركة بين "
            "الموسمين فقط؛ متوسطا الموسمين والفرق لكل قياس على الآبار "
            "المشتركة التي تتوفر قيمته لها في الموسمين معًا. آبار "
            "الموسم الواحد خارج متوسطات هذا التحقق وفروقه، لكنها "
            "داخلة في متوسط موسمها في المقارنة الرئيسية على كل "
            "الآبار."),
        "season_summary": summaries,
        "season_summaries": [summaries["a"], summaries["b"]],
        "common_well_codes": common_codes,
        "only_a_well_codes": only_a_codes,
        "only_b_well_codes": only_b_codes,
        "common_wells": common_wells,
        "only_a_wells": only_wells(only_a_codes, season_a),
        "only_b_wells": only_wells(only_b_codes, season_b),
        "rows": all_wells_rows(INDICATOR_CODES),
        "descriptive_rows": all_wells_rows(DESCRIPTIVE_CODES),
        "paired_rows": paired_rows(INDICATOR_CODES),
        "paired_descriptive_rows": paired_rows(DESCRIPTIVE_CODES),
    })


# ---------------------------------------------------------------------------
# ترتيب آبار منطقة
# ---------------------------------------------------------------------------

def rank_wells(
    db: str | Path | sqlite3.Connection,
    *,
    region_code: Optional[str] = None,
    indicator: str = "ec",
    season_code: str,
    season_year: int,
    aggregation: str = "latest",
    descending: bool = True,
) -> dict[str, Any]:
    """ترتيب آبار منطقة لمؤشر في موسم، مع عدد العينات لكل بئر.

    الترتيب عددي فقط (الأعلى أولًا افتراضيًا) وليس حكم جودة؛ فالأعلى
    أسوأ في أغلب المؤشرات لكنه الأفضل في PI. الآبار بلا قيمة متاحة في
    الموسم تظهر أخيرًا بقيمة None وسببها، ولا تُحذف صامتًا.
    """
    _check_aggregation(aggregation)
    _check_season(season_code)
    _check_indicator(indicator)
    conn, own = _connect(db)
    try:
        wells = _subject_wells(conn, well_code=None, region_code=region_code)
        if not wells:
            raise ValueError(
                f"لا منطقة بهذا الرمز أو لا آبار فيها: {region_code!r}"
                if region_code else "لا آبار في قاعدة البيانات")
        rows = _well_indicator_rows(
            conn, season_code=season_code, season_year=season_year,
            region_code=region_code, indicator=indicator)
        aggregated = _aggregate_by_well(rows, aggregation)
    finally:
        if own:
            conn.close()

    ranked, unavailable = [], []
    for well in wells:
        item = aggregated.get((well["well_code"], indicator))
        entry = {
            "well_code": well["well_code"],
            "well_name_ar": well["well_name_ar"],
            "latitude_wgs84": well["latitude_wgs84"],
            "longitude_wgs84": well["longitude_wgs84"],
            "value": item["value"] if item else None,
            "unit": ALL_MEASURES[indicator]["unit"],
            "n_used": item["n_used"] if item else 0,
            "n_available": item["n_available"] if item else 0,
            "n_total": item["n_total"] if item else 0,
            "sampled_at": item["sampled_at"] if item else None,
            "classification_ar": item["classification_ar"] if item else None,
            "note_ar": None,
        }
        if entry["value"] is None:
            entry["note_ar"] = (
                "لا عينات في هذا الموسم" if entry["n_total"] == 0
                else "المؤشر غير متاح في عينات هذا الموسم")
            unavailable.append(entry)
        else:
            ranked.append(entry)
    ranked.sort(key=lambda e: e["value"], reverse=descending)
    for position, entry in enumerate(ranked, start=1):
        entry["rank"] = position
    for entry in unavailable:
        entry["rank"] = None

    return _add_en({
        "region_code": region_code,
        "region_name_ar": (wells[0]["region_name_ar"] if region_code
                           else "كل الآبار"),
        "indicator_code": indicator,
        "indicator_name_ar": ALL_MEASURES[indicator]["name_ar"],
        "unit": ALL_MEASURES[indicator]["unit"],
        "season_code": season_code, "season_ar": SEASONS_AR[season_code],
        "season_year": season_year,
        "aggregation": aggregation,
        "aggregation_ar": AGGREGATIONS_AR[aggregation],
        "descending": descending,
        "rows": ranked + unavailable,
    })


# ---------------------------------------------------------------------------
# بيانات خريطة
# ---------------------------------------------------------------------------

def map_points(
    db: str | Path | sqlite3.Connection,
    *,
    indicator: str,
    season_code: str,
    season_year: int,
    region_code: Optional[str] = None,
    aggregation: str = "latest",
) -> dict[str, Any]:
    """قيمة واحدة لكل بئر مع إحداثياته، لخريطة مؤشر في موسم.

    الآبار المستبعدة (بلا إحداثيات أو بلا قيمة متاحة) تُبلَّغ بأسبابها
    في ``excluded`` ولا تختفي صامتًا. الإحداثيات WGS84 كما هي محفوظة؛
    الإسقاط المتري مسؤولية `idw.py` قبل أي حساب مسافات.
    """
    _check_aggregation(aggregation)
    _check_season(season_code)
    _check_indicator(indicator)
    conn, own = _connect(db)
    try:
        if region_code is not None:
            wells = _subject_wells(conn, well_code=None,
                                   region_code=region_code)
            if not wells:
                raise ValueError(
                    f"لا منطقة بهذا الرمز أو لا آبار فيها: {region_code!r}")
        else:
            rows_wells = conn.execute(
                f"""
                SELECT w.well_code, w.name_ar AS well_name_ar,
                       reg.region_code, reg.name_ar AS region_name_ar,
                       {_well_coord_sql(conn)}
                FROM wells w LEFT JOIN regions reg ON reg.id = w.region_id
                ORDER BY w.well_code
                """).fetchall()
            wells = [dict(row) for row in rows_wells]
        rows = _well_indicator_rows(
            conn, season_code=season_code, season_year=season_year,
            region_code=region_code, indicator=indicator)
        aggregated = _aggregate_by_well(rows, aggregation)
    finally:
        if own:
            conn.close()

    points, excluded = [], []
    for well in wells:
        item = aggregated.get((well["well_code"], indicator))
        if item is None or item["value"] is None:
            excluded.append({
                "well_code": well["well_code"],
                "reason_ar": ("لا عينات في هذا الموسم" if item is None
                              else "المؤشر غير متاح في عينات هذا الموسم"),
            })
            continue
        if well["latitude_wgs84"] is None or well["longitude_wgs84"] is None:
            if well.get("coordinate_x") is not None:
                reason = (
                    "إحداثيات إسقاطية X/Y فقط"
                    + (f" بنظام «{well['coordinate_system']}»"
                       if well.get("coordinate_system") else
                       " دون نظام إسقاط مذكور")
                    + "؛ خريطة IDW تحتاج معرفة نظام الإسقاط لتحويلها "
                      "إلى درجات، فلا تُرسم مضللة")
            else:
                reason = "إحداثيات غير متاحة"
            excluded.append({"well_code": well["well_code"],
                             "reason_ar": reason})
            continue
        points.append({
            "well_code": well["well_code"],
            "well_name_ar": well["well_name_ar"],
            "region_code": well["region_code"],
            "latitude_wgs84": well["latitude_wgs84"],
            "longitude_wgs84": well["longitude_wgs84"],
            "value": item["value"],
            "unit": ALL_MEASURES[indicator]["unit"],
            "n_used": item["n_used"], "n_available": item["n_available"],
            "n_total": item["n_total"],
            "sampled_at": item["sampled_at"],
            "classification_ar": item["classification_ar"],
        })

    warnings_ar = []
    if len(points) < 3:
        warnings_ar.append(
            f"عدد آبار الخريطة {len(points)} فقط؛ الاستيفاء المكاني يحتاج "
            "3 آبار على الأقل ولا يُرسم دونها.")
    elif len(points) < 5:
        warnings_ar.append(
            f"عدد آبار الخريطة {len(points)} فقط؛ سطح الاستيفاء تقريبي جدًا "
            "ويجب قراءته بحذر شديد.")
    if excluded:
        warnings_ar.append(
            f"استُبعد {len(excluded)} بئرًا من الخريطة (انظر الأسباب)؛ "
            "الخريطة لا تمثلها.")

    return _add_en({
        "indicator_code": indicator,
        "indicator_name_ar": ALL_MEASURES[indicator]["name_ar"],
        "unit": ALL_MEASURES[indicator]["unit"],
        "season_code": season_code, "season_ar": SEASONS_AR[season_code],
        "season_year": season_year,
        "region_code": region_code,
        "aggregation": aggregation,
        "aggregation_ar": AGGREGATIONS_AR[aggregation],
        "points": points,
        "excluded": excluded,
        "warnings_ar": warnings_ar,
    })
