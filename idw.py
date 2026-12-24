#!/usr/bin/env python3
"""استيفاء IDW نقي لخرائط مؤشرات جودة مياه الري، دون مكتبات خارجية.

الإحداثيات المحفوظة WGS84 بدرجات عشرية، لكن المسافات **لا تُحسب
بالدرجات**: تُسقَط النقاط أولًا إلى إسقاط متري محلي تقريبي
(equirectangular حول مركز النقاط):

    x = R · cos(φ₀) · (λ − λ₀)      y = R · (φ − φ₀)     (بالراديان)

حيث R نصف قطر أرضي متوسط و(φ₀, λ₀) متوسط خطي العرض والطول. هذا
الإسقاط دقيق بما يكفي لامتدادات محلية (عشرات الكيلومترات) ويتشوه
تدريجيًا مع الاتساع، لذا: تحذير عند قطر امتداد فوق 100 كم، ورفض فوق
500 كم أو قرب القطبين، حيث يلزم إسقاط خرائطي حقيقي (UTM مثلًا).

IDW نفسه تقدير لا قياس: يفترض أن التشابه يتناقص مع المسافة فقط،
ويتجاهل الجيولوجيا والحواجز واتجاه الجريان وعمق البئر. قيمه خارج
مضلّع الآبار (استقراء) أضعف من قيمه بينها، ولا ينتج قيمًا خارج مدى
القيم المقاسة. لا يُرسم بأقل من 3 مواقع متميزة.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Sequence

EARTH_RADIUS_M = 6_371_008.8  # نصف قطر أرضي متوسط (IUGG)
MIN_POINTS = 3
WARN_EXTENT_M = 100_000.0     # فوقه يبدأ تشوه الإسقاط المحلي بالظهور
MAX_EXTENT_M = 500_000.0      # فوقه يُرفض الإسقاط التقريبي
MAX_ABS_ORIGIN_LAT = 85.0     # قرب القطبين ينهار عامل cos(φ₀)
EXACT_MATCH_M = 1e-6          # مسافة تُعد مطابقة لموقع بئر


class IDWError(ValueError):
    """رفض واضح للاستيفاء: نقاط قليلة أو امتداد لا يناسبه الإسقاط."""


def _validate_lat_lon(latitude: float, longitude: float) -> None:
    for name, value, bound in (("خط العرض", latitude, 90.0),
                               ("خط الطول", longitude, 180.0)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise IDWError(f"{name} غير رقمي: {value!r}")
        if math.isnan(value) or math.isinf(value) or abs(value) > bound:
            raise IDWError(f"{name} خارج حدود WGS84: {value!r}")


def project_points(
    points: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """يسقط نقاطًا {latitude_wgs84, longitude_wgs84, value, ...} إلى أمتار.

    يعيد النقاط مع x_m/y_m، وأصل الإسقاط، وامتداد النقاط بالمتر،
    وتحذيرات عربية. يرفض (IDWError) عند أقل من 3 مواقع متميزة، أو
    امتداد فوق 500 كم، أو عبور خط التاريخ، أو قرب القطبين.
    المواقع المتطابقة الإحداثيات تُدمج بمتوسط قيمها مع تحذير، حتى لا
    تتكرر النقطة نفسها في الاستيفاء.
    """
    if len(points) < MIN_POINTS:
        raise IDWError(
            f"الاستيفاء يحتاج {MIN_POINTS} آبار على الأقل، والمتاح {len(points)}.")
    for point in points:
        _validate_lat_lon(point["latitude_wgs84"], point["longitude_wgs84"])
        value = point["value"]
        if value is None or (isinstance(value, float)
                             and (math.isnan(value) or math.isinf(value))):
            raise IDWError("قيمة غير متاحة/غير صالحة في نقاط الخريطة؛ "
                           "استبعدها قبل الاستيفاء.")

    warnings_ar: list[str] = []

    # دمج المواقع المتطابقة بمتوسط القيم
    merged: dict[tuple[float, float], dict[str, Any]] = {}
    for point in points:
        key = (point["latitude_wgs84"], point["longitude_wgs84"])
        if key in merged:
            entry = merged[key]
            entry["_values"].append(point["value"])
            entry.setdefault("merged_well_codes", [entry.get("well_code")])
            entry["merged_well_codes"].append(point.get("well_code"))
        else:
            merged[key] = {**point, "_values": [point["value"]]}
    unique = []
    for entry in merged.values():
        values = entry.pop("_values")
        if len(values) > 1:
            warnings_ar.append(
                "آبار متطابقة الإحداثيات دُمجت بمتوسط قيمها في نقطة واحدة: "
                + "، ".join(str(c) for c in entry.get("merged_well_codes", [])))
            entry["value"] = sum(values) / len(values)
        unique.append(entry)
    if len(unique) < MIN_POINTS:
        raise IDWError(
            f"المواقع المتميزة {len(unique)} فقط بعد دمج المتطابقة؛ "
            f"الاستيفاء يحتاج {MIN_POINTS} على الأقل.")

    latitudes = [p["latitude_wgs84"] for p in unique]
    longitudes = [p["longitude_wgs84"] for p in unique]
    if max(longitudes) - min(longitudes) > 180.0:
        raise IDWError("النقاط تعبر خط التاريخ أو تمتد أكثر من نصف الكرة؛ "
                       "الإسقاط المحلي التقريبي غير مناسب.")
    origin_lat = sum(latitudes) / len(latitudes)
    origin_lon = sum(longitudes) / len(longitudes)
    if abs(origin_lat) > MAX_ABS_ORIGIN_LAT:
        raise IDWError("النقاط قرب قطب؛ الإسقاط المحلي التقريبي غير مناسب، "
                       "يلزم إسقاط قطبي حقيقي.")

    cos_origin = math.cos(math.radians(origin_lat))
    for point in unique:
        point["x_m"] = (EARTH_RADIUS_M * cos_origin
                        * math.radians(point["longitude_wgs84"] - origin_lon))
        point["y_m"] = (EARTH_RADIUS_M
                        * math.radians(point["latitude_wgs84"] - origin_lat))

    xs = [p["x_m"] for p in unique]
    ys = [p["y_m"] for p in unique]
    width_m = max(xs) - min(xs)
    height_m = max(ys) - min(ys)
    diagonal_m = math.hypot(width_m, height_m)
    if diagonal_m > MAX_EXTENT_M:
        raise IDWError(
            f"امتداد النقاط {diagonal_m / 1000:.0f} كم يتجاوز حد الإسقاط "
            f"المحلي التقريبي ({MAX_EXTENT_M / 1000:.0f} كم)؛ قسّم المنطقة "
            "أو استخدم إسقاطًا خرائطيًا حقيقيًا (UTM).")
    if diagonal_m > WARN_EXTENT_M:
        warnings_ar.append(
            f"امتداد النقاط {diagonal_m / 1000:.0f} كم؛ تشوه الإسقاط المحلي "
            "التقريبي يزداد مع الاتساع، فالمسافات والمساحات تقريبية.")
    if len(unique) < 5:
        warnings_ar.append(
            f"عدد مواقع الاستيفاء {len(unique)} فقط؛ السطح تقريبي جدًا "
            "ولا يصلح وحده لقرار.")
    if diagonal_m > 0 and min(width_m, height_m) < 0.01 * diagonal_m:
        warnings_ar.append(
            "الآبار شبه مصطفّة على خط واحد؛ الاستيفاء بعيدًا عن هذا الخط "
            "استقراء ضعيف الأساس.")
    # تركّز: نصف النقاط على الأقل داخل دائرة نصف قطرها 5% من القطر
    if diagonal_m > 0 and len(unique) >= 6:
        centroid_x = sum(xs) / len(xs)
        centroid_y = sum(ys) / len(ys)
        near = sum(1 for p in unique
                   if math.hypot(p["x_m"] - centroid_x,
                                 p["y_m"] - centroid_y) <= 0.05 * diagonal_m)
        if near >= len(unique) / 2:
            warnings_ar.append(
                "نصف الآبار على الأقل متركّز في بقعة صغيرة من الامتداد؛ "
                "بقية الخريطة تعتمد على آبار قليلة متباعدة.")

    return {
        "points": unique,
        "origin_latitude": origin_lat,
        "origin_longitude": origin_lon,
        "width_m": width_m, "height_m": height_m, "diagonal_m": diagonal_m,
        "warnings_ar": warnings_ar,
    }


def unproject(x_m: float, y_m: float,
              origin_latitude: float, origin_longitude: float) -> tuple[float, float]:
    """يعكس الإسقاط المحلي: أمتار إلى (خط عرض، خط طول) WGS84."""
    latitude = origin_latitude + math.degrees(y_m / EARTH_RADIUS_M)
    longitude = origin_longitude + math.degrees(
        x_m / (EARTH_RADIUS_M * math.cos(math.radians(origin_latitude))))
    return latitude, longitude


def idw_value(
    xy_values: Sequence[tuple[float, float, float]],
    target_x_m: float,
    target_y_m: float,
    *,
    power: float = 2.0,
) -> float:
    """قيمة IDW عند نقطة مترية من نقاط (x_m, y_m, value).

    عند مطابقة موقع بئر تعود قيمة البئر نفسها (متوسط القيم إن تطابقت
    مواقع عدة). الأسّ الأعلى يجعل السطح أشد محلية حول كل بئر.
    """
    if power <= 0 or math.isnan(power) or math.isinf(power):
        raise IDWError(f"أسّ IDW يجب أن يكون موجبًا، لا {power!r}")
    if not xy_values:
        raise IDWError("لا نقاط للاستيفاء منها.")
    exact = [value for x, y, value in xy_values
             if math.hypot(x - target_x_m, y - target_y_m) <= EXACT_MATCH_M]
    if exact:
        return sum(exact) / len(exact)
    weighted_sum = 0.0
    weight_total = 0.0
    for x, y, value in xy_values:
        distance = math.hypot(x - target_x_m, y - target_y_m)
        weight = 1.0 / distance ** power
        weighted_sum += weight * value
        weight_total += weight
    return weighted_sum / weight_total


def idw_grid(
    points: Sequence[dict[str, Any]],
    *,
    nx: int = 48,
    ny: int = 36,
    power: float = 2.0,
    padding_fraction: float = 0.08,
) -> dict[str, Any]:
    """شبكة IDW فوق امتداد الآبار بهامش، صفوفها من الشمال إلى الجنوب.

    كل خلية: مركزها بالمتر وبـ WGS84 وقيمتها المستوفاة. الهامش حول
    الآبار منطقة استقراء خارج مضلّعها، وقيمها أضعف؛ يُبلَّغ ذلك في
    التحذيرات ويُفضَّل تظليله/تمييزه عند العرض.
    """
    if not (2 <= nx <= 200 and 2 <= ny <= 200):
        raise IDWError("أبعاد الشبكة يجب أن تكون بين 2 و200 في كل اتجاه.")
    if not (0.0 <= padding_fraction <= 0.5):
        raise IDWError("هامش الشبكة يجب أن يكون بين 0 و0.5 من الامتداد.")
    projected = project_points(points)
    pts = projected["points"]
    xs = [p["x_m"] for p in pts]
    ys = [p["y_m"] for p in pts]
    width_m, height_m = projected["width_m"], projected["height_m"]
    # امتداد صفري في اتجاه (آبار على خط) يُوسَّع حتى لا تنهار الشبكة
    if width_m == 0:
        width_m = max(height_m * 0.1, 100.0)
    if height_m == 0:
        height_m = max(width_m * 0.1, 100.0)
    pad_x = width_m * padding_fraction
    pad_y = height_m * padding_fraction
    min_x, max_x = min(xs) - pad_x, max(xs) + pad_x
    min_y, max_y = min(ys) - pad_y, max(ys) + pad_y
    if max_x == min_x:
        min_x -= 50.0
        max_x += 50.0
    if max_y == min_y:
        min_y -= 50.0
        max_y += 50.0

    xy_values = [(p["x_m"], p["y_m"], p["value"]) for p in pts]
    cell_w = (max_x - min_x) / nx
    cell_h = (max_y - min_y) / ny
    rows: list[list[dict[str, Any]]] = []
    for row_index in range(ny):  # الشمال أولًا
        center_y = max_y - (row_index + 0.5) * cell_h
        row = []
        for col_index in range(nx):
            center_x = min_x + (col_index + 0.5) * cell_w
            latitude, longitude = unproject(
                center_x, center_y,
                projected["origin_latitude"], projected["origin_longitude"])
            row.append({
                "x_m": center_x, "y_m": center_y,
                "latitude_wgs84": latitude, "longitude_wgs84": longitude,
                "value": idw_value(xy_values, center_x, center_y, power=power),
            })
        rows.append(row)

    warnings_ar = list(projected["warnings_ar"])
    warnings_ar.append(
        "قيم IDW تقديرات بين الآبار لا قياسات؛ والهامش حول الآبار وخارج "
        "مضلّعها استقراء أضعف. الاستيفاء يتجاهل الجيولوجيا والحواجز "
        "واتجاه الجريان وعمق الآبار.")

    return {
        "points": pts,
        "rows": rows, "nx": nx, "ny": ny, "power": power,
        "min_x_m": min_x, "max_x_m": max_x,
        "min_y_m": min_y, "max_y_m": max_y,
        "cell_width_m": cell_w, "cell_height_m": cell_h,
        "origin_latitude": projected["origin_latitude"],
        "origin_longitude": projected["origin_longitude"],
        "extent_width_m": projected["width_m"],
        "extent_height_m": projected["height_m"],
        "extent_diagonal_m": projected["diagonal_m"],
        "warnings_ar": warnings_ar,
    }
