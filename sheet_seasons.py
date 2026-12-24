#!/usr/bin/env python3
"""اشتقاق الموسم والسنة من اسم ورقة Excel، وتمييز الأوراق المساعدة.

بنية ملف Djemi المؤكدة: كل موسم في ورقة منفصلة من المصنف. أسماء
الأوراق المقبولة بالعربية والفرنسية والإنجليزية، مثل «صيف 2026»
و«شتاء 2026» و«Été 2026» و«Hiver 2026» و«Campagne été 2026» و
«Summer 2026» و«Winter 2026-2027» (سنة الموسم هي سنة بدئه: 2026).
كلمة «campagne» وحدها لا تحدد موسمًا، واسم بلا كلمة موسم أو بكلمتي
الموسمين معًا غامض: لا يُخمَّن، بل يُرفض برسالة تطلب تسمية الورقة
بالموسم والسنة. سنة غائبة من الاسم يمكن سدّها بسنة افتراضية صريحة
يختارها المستخدم عند الرفع، ولا تُخترع.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from header_aliases import normalize_header

# أوراق مساعدة معروفة بالاسم تُستبعد من استيراد المواسم المتعددة
_AUXILIARY_EXACT = {
    normalize_header(name) for name in (
        "قاموس البيانات", "data dictionary", "dictionnaire des données",
        "dictionnaire", "instructions", "تعليمات", "mode d'emploi",
        "readme", "دليل الاستعمال", "كيفية الاستعمال", "à lire",
        "اقرأني", "lisez-moi", "aide", "مساعدة",
    )
}
_AUXILIARY_CONTAINS = (
    normalize_header("قاموس البيانات"),
    normalize_header("data dictionary"),
    normalize_header("dictionnaire"),
    normalize_header("instructions"),
    normalize_header("تعليمات"),
)

_SUMMER_LATIN = re.compile(r"\b(ete|summer|seche|dry)\b")
_WINTER_LATIN = re.compile(r"\b(hiver|winter|pluie|humide|rainy|wet)\b")
_SUMMER_ARABIC = ("صيف", "جاف")
_WINTER_ARABIC = ("شتاء", "شتو", "ممطر")
_YEAR = re.compile(r"(?:19|20)\d{2}")


def is_auxiliary_sheet(sheet_name: Any) -> bool:
    """هل الورقة مساعدة (قاموس بيانات/تعليمات) لا ورقة عينات؟"""
    normalized = normalize_header(sheet_name)
    if not normalized:
        return False
    if normalized in _AUXILIARY_EXACT:
        return True
    return any(fragment and fragment in normalized
               for fragment in _AUXILIARY_CONTAINS)


def parse_sheet_season(sheet_name: Any) -> dict[str, Any]:
    """يشتق (الموسم، السنة) من اسم ورقة، أو يشرح لماذا تعذّر.

    يعيد قاموسًا فيه ``season`` ‏(summer/winter/None)، و``year``
    (سنة بدء الموسم أو None)، و``error_ar`` رسالة عربية عند الغموض
    أو None. سنة غائبة ليست خطأ هنا: تُسدّ بسنة افتراضية صريحة عند
    الرفع أو تُرفض هناك، فلا تُخترع سنة.
    """
    name = "" if sheet_name is None else str(sheet_name).strip()
    normalized = normalize_header(name)
    summer = bool(_SUMMER_LATIN.search(normalized)) or any(
        word in normalized for word in _SUMMER_ARABIC)
    winter = bool(_WINTER_LATIN.search(normalized)) or any(
        word in normalized for word in _WINTER_ARABIC)
    if summer and winter:
        return {"season": None, "year": None, "error_ar": (
            f"اسم الورقة «{name}» يحوي كلمتي الصيف والشتاء معًا، "
            "فموسمها غامض ولا يُخمَّن؛ سمِّ كل ورقة موسمًا واحدًا "
            "مثل «صيف 2026» أو «شتاء 2026» أو «Été 2026» أو "
            "«Hiver 2026».")}
    if not summer and not winter:
        return {"season": None, "year": None, "error_ar": (
            f"لا كلمة موسم معروفة في اسم الورقة «{name}»، فلا يُخمَّن "
            "موسمها؛ سمِّ الورقة بالموسم والسنة مثل «صيف 2026» أو "
            "«شتاء 2026» أو «Été 2026» أو «Hiver 2026» أو "
            "«Campagne été 2026»، أو اختر وضع الورقة الواحدة عند الرفع.")}
    years = [int(match) for match in _YEAR.findall(name)]
    year: Optional[int] = None
    if years:
        year = years[0]
        # مدى مثل 2026-2027 لموسم شتوي: سنة البدء هي الأولى؛
        # سنوات أخرى متباعدة في الاسم نفسه غموض يُرفض.
        others = [y for y in years[1:] if y not in (year, year + 1)]
        if others:
            return {"season": None, "year": None, "error_ar": (
                f"اسم الورقة «{name}» يحوي سنوات متباعدة "
                f"({'، '.join(str(y) for y in years)})، فسنته غامضة؛ "
                "اترك سنة بدء الموسم واحدة مثل «شتاء 2026» أو "
                "«شتاء 2026-2027».")}
    return {"season": "summer" if summer else "winter",
            "year": year, "error_ar": None}
