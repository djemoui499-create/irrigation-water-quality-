#!/usr/bin/env python3
"""تحليل إحداثيات خطوط الطول والعرض: درجات عشرية أو DMS.

إحداثيات آبار Djemi في ملف Excel بالدرجات والدقائق والثواني (DMS)،
مثل ``36°45'30"N`` و``3°10'15"E``. تُحوَّل هنا إلى درجات عشرية
للخريطة والحساب، ويحفظ المستورد النص الأصلي كما ورد إلى جانبها.

الصيغ المقبولة: درجات عشرية (``36.75`` أو ``36,75`` أو ``-3.06``)،
وDMS برموز ° ′ ″ أو ' " أو فواصل أو مسافات، ودقائق عشرية
(``36°45.5'N``)، واتجاهات N/S/E/W والفرنسية O (Ouest) والعربية
(شمال/جنوب/شرق/غرب). الدقائق والثواني يجب أن تكون < 60، وخط العرض
ضمن ±90 وخط الطول ضمن ±180. الغامض أو المتناقض (إشارة مع اتجاه
مخالف، اتجاه لا يناسب المحور) يُرفض بخطأ عربي واضح بدل التخمين.
"""

from __future__ import annotations

import re
from typing import Optional

_DIRECTIONS = {
    "n": ("lat", 1), "nord": ("lat", 1), "شمال": ("lat", 1),
    "شمالا": ("lat", 1), "شمالاً": ("lat", 1),
    "s": ("lat", -1), "sud": ("lat", -1), "جنوب": ("lat", -1),
    "جنوبا": ("lat", -1), "جنوباً": ("lat", -1),
    "e": ("lon", 1), "est": ("lon", 1), "شرق": ("lon", 1),
    "شرقا": ("lon", 1), "شرقاً": ("lon", 1),
    "w": ("lon", -1), "o": ("lon", -1), "ouest": ("lon", -1),
    "west": ("lon", -1), "غرب": ("lon", -1), "غربا": ("lon", -1),
    "غرباً": ("lon", -1),
}
_DIRECTION_WORDS = sorted(_DIRECTIONS, key=len, reverse=True)
_NUMBER = r"\d+(?:[.,]\d+)?"


class CoordinateError(ValueError):
    """إحداثي غامض أو خارج الحدود — رسالة عربية للمستخدم."""


def _axis_label(axis: str) -> str:
    return "خط العرض" if axis == "lat" else "خط الطول"


def parse_coordinate(text: object, axis: str) -> float:
    """يحوّل إحداثيًا واحدًا (عشري أو DMS) إلى درجات عشرية موقّعة.

    ``axis`` هي ``"lat"`` أو ``"lon"`` للتحقق من الاتجاه والحدود.
    يرفع CoordinateError برسالة عربية عند الغموض أو تجاوز الحدود.
    """
    if axis not in ("lat", "lon"):
        raise ValueError("axis يجب أن تكون lat أو lon")
    raw = "" if text is None else str(text).strip()
    label = _axis_label(axis)
    limit = 90.0 if axis == "lat" else 180.0
    if not raw:
        raise CoordinateError(f"{label} فارغ.")

    work = raw.strip()
    # اتجاه في البداية أو النهاية (حرف أو كلمة عربية/فرنسية)
    direction: Optional[tuple[str, int]] = None
    lowered = work.lower()
    for word in _DIRECTION_WORDS:
        for position in ("suffix", "prefix"):
            if position == "suffix" and lowered.endswith(word):
                candidate = work[: len(work) - len(word)].strip(" ,;")
                # حرف مفرد ملتصق برقم/رمز مقبول، وكلمة تحتاج فاصلًا أو نهاية
                if len(word) > 1 and candidate and candidate[-1].isalnum() \
                        and not candidate[-1].isdigit():
                    continue
            elif position == "prefix" and lowered.startswith(word):
                candidate = work[len(word):].strip(" ,;:")
                if len(word) == 1 and candidate[:1].isalpha():
                    continue
            else:
                continue
            if direction is not None:
                raise CoordinateError(
                    f"{label} غامض: أكثر من اتجاه في {raw!r}.")
            direction = _DIRECTIONS[word]
            work = candidate
            lowered = work.lower()
            break
    if direction is not None and direction[0] != axis:
        raise CoordinateError(
            f"اتجاه {label} لا يناسب المحور في {raw!r}؛ "
            "الشمال/الجنوب لخط العرض والشرق/الغرب لخط الطول.")

    sign = 1
    explicit_sign = False
    if work.startswith(("+", "-")):
        explicit_sign = True
        sign = -1 if work[0] == "-" else 1
        work = work[1:].strip()
    if direction is not None:
        if explicit_sign and sign != direction[1]:
            raise CoordinateError(
                f"{label} متناقض: إشارة واتجاه مخالفان في {raw!r}؛ "
                "اذكر أحدهما فقط.")
        sign = direction[1]

    # توحيد رموز DMS والفواصل إلى مسافات، ثم قراءة 1–3 أعداد
    normalized = (work.replace("°", " ").replace("º", " ")
                  .replace("′", " ").replace("'", " ")
                  .replace("″", " ").replace('"', " ")
                  .replace(":", " ").replace(";", " "))
    parts = normalized.split()
    if not 1 <= len(parts) <= 3:
        raise CoordinateError(
            f"{label} لا يُقرأ درجات عشرية ولا DMS: {raw!r} "
            "(مثال: 36.75 أو 36°45'30\"N).")
    values: list[float] = []
    for part in parts:
        if not re.fullmatch(_NUMBER, part):
            raise CoordinateError(
                f"{label} لا يُقرأ درجات عشرية ولا DMS: {raw!r} "
                "(مثال: 36.75 أو 36°45'30\"N).")
        values.append(float(part.replace(",", ".")))
    degrees = values[0]
    minutes = values[1] if len(values) > 1 else 0.0
    seconds = values[2] if len(values) > 2 else 0.0
    if len(values) > 1 and degrees != int(degrees):
        raise CoordinateError(
            f"{label} غامض: درجات عشرية مع دقائق/ثوانٍ في {raw!r}.")
    if len(values) > 2 and minutes != int(minutes):
        raise CoordinateError(
            f"{label} غامض: دقائق عشرية مع ثوانٍ في {raw!r}.")
    if minutes >= 60:
        raise CoordinateError(
            f"دقائق {label} يجب أن تكون أقل من 60 في {raw!r}.")
    if seconds >= 60:
        raise CoordinateError(
            f"ثواني {label} يجب أن تكون أقل من 60 في {raw!r}.")
    decimal = sign * (degrees + minutes / 60.0 + seconds / 3600.0)
    if abs(decimal) > limit:
        raise CoordinateError(
            f"{label} خارج الحدود ±{limit:g} درجة: {raw!r}.")
    return decimal


def parse_coordinate_pair(text: object) -> tuple[str, float, float]:
    """يقرأ عمود إحداثيات واحدًا ويعيد (النوع، القيمة1، القيمة2).

    النوع ``"degrees"`` لقيمتين ضمن حدود خط العرض/الطول (تُفسَّران
    عرضًا ثم طولًا، ويدعم DMS باتجاهاتهما)، أو ``"projected"`` لقيم
    كبيرة X/Y تُحفظ كما هي. الغامض يُرفض.
    """
    raw = "" if text is None else str(text).strip()
    if not raw:
        raise CoordinateError("عمود الإحداثيات فارغ.")
    # فصل بفاصلة منقوطة/خط عمودي أولًا، ثم بفاصلة ليست عشرية
    chunks = [chunk.strip() for chunk in re.split(r"[;|]", raw)
              if chunk.strip()]
    if len(chunks) == 1:
        chunks = [chunk.strip() for chunk in
                  re.split(r",(?!\d)", raw) if chunk.strip()]
    if len(chunks) != 2:
        # زوج DMS بلا فاصل واضح: افصل بعد أول اتجاه
        match = re.match(
            r"^(.*?[NSEWO])\s+(.*)$", raw, flags=re.IGNORECASE)
        if match:
            chunks = [match.group(1), match.group(2)]
    if len(chunks) != 2:
        raise CoordinateError(
            f"عمود الإحداثيات لا يُقرأ زوجًا: {raw!r} "
            "(مثال: 36°45'30\"N, 3°10'15\"E أو 36.75, 3.06).")
    first, second = chunks
    # محاولة درجات: الأول عرض والثاني طول (باتجاهاتهما إن وجدت)
    try:
        latitude = parse_coordinate(first, "lat")
        longitude = parse_coordinate(second, "lon")
        return "degrees", latitude, longitude
    except CoordinateError:
        pass
    # قيم إسقاطية كبيرة X/Y كما هي
    try:
        x = float(first.replace(" ", "").replace(",", "."))
        y = float(second.replace(" ", "").replace(",", "."))
    except ValueError:
        raise CoordinateError(
            f"عمود الإحداثيات لا يُقرأ زوج درجات ولا X/Y: {raw!r}.") from None
    if abs(x) <= 180 and abs(y) <= 90:
        raise CoordinateError(
            f"عمود الإحداثيات غامض الترتيب: {raw!r}؛ "
            "استخدم عمودي خط عرض وخط طول منفصلين أو أضف الاتجاهات.")
    return "projected", x, y
