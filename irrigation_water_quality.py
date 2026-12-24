#!/usr/bin/env python3
"""نموذج حسابي أولي لتقييم جودة مياه الري.

يحسب 14 مؤشرًا من تراكيز mg/L وEC بوحدة dS/m، دون مكتبات خارجية.
التصنيفات مقترحة ولم تُعتمد نهائيًا بعد؛ راجع
equations-thresholds-sources.md للمعادلات والمصادر والقرارات المعلّقة.

القيم الناقصة (None أو حقل فارغ) تبقى «غير متاحة» ولا تُعامل كصفر،
باستثناء CO3 عند تفعيل assume_missing_co3_zero صراحة.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Mapping, Optional

try:
    from i18n import translate_text
except ImportError:  # تشغيل من خارج مجلد المشروع
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from i18n import translate_text

# الوزن المكافئ mg/meq = الكتلة المولية / |الشحنة|
EQUIVALENT_WEIGHT_MG_PER_MEQ = {
    "ca": 20.04,    # 40.08 / 2
    "mg": 12.15,    # 24.31 / 2 (تقريب شائع؛ القيمة الدقيقة 12.1525)
    "na": 22.99,    # 22.99 / 1
    "k": 39.10,     # 39.10 / 1
    "co3": 30.00,   # 60.01 / 2
    "hco3": 61.02,  # 61.02 / 1
    "cl": 35.45,    # 35.45 / 1
    "so4": 48.03,   # 96.06 / 2
}

ION_FIELDS = tuple(EQUIVALENT_WEIGHT_MG_PER_MEQ)
CATION_FIELDS = ("ca", "mg", "na", "k")
ANION_FIELDS = ("co3", "hco3", "cl", "so4")

# أسماء بديلة مقبولة في JSON/CSV
FIELD_ALIASES = {
    "ca": ("ca", "ca_mg_l", "calcium", "ca2"),
    "mg": ("mg", "mg_mg_l", "magnesium", "mg2"),
    "na": ("na", "na_mg_l", "sodium", "na_plus"),
    "k": ("k", "k_mg_l", "potassium", "k_plus"),
    "co3": ("co3", "co3_mg_l", "carbonate"),
    "hco3": ("hco3", "hco3_mg_l", "bicarbonate"),
    "cl": ("cl", "cl_mg_l", "chloride"),
    "so4": ("so4", "so4_mg_l", "sulfate", "sulphate"),
    "ec": ("ec", "ec_ds_m", "ecw", "electrical_conductivity"),
    "tds": ("tds", "tds_mg_l"),
    "boron": ("boron", "boron_mg_l", "b", "b_mg_l"),
}


def _clean_number(value: Any, field: str) -> Optional[float]:
    """يحوّل القيمة إلى float أو None، ويرفض السالب وغير الرقمي."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if value == "" or value.lower() in {"na", "n/a", "null", "none", "-"}:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"قيمة غير رقمية للحقل {field}: {value!r}") from exc
    if math.isnan(number) or math.isinf(number):
        raise ValueError(f"قيمة غير صالحة للحقل {field}: {value!r}")
    if number < 0:
        raise ValueError(f"قيمة سالبة غير مقبولة للحقل {field}: {number}")
    return number


def _pick(sample: Mapping[str, Any], canonical: str) -> Any:
    lowered = {str(key).strip().lower(): val for key, val in sample.items()}
    for alias in FIELD_ALIASES[canonical]:
        if alias in lowered:
            return lowered[alias]
    return None


def mg_l_to_meq_l(ion: str, mg_l: Optional[float]) -> Optional[float]:
    if mg_l is None:
        return None
    return mg_l / EQUIVALENT_WEIGHT_MG_PER_MEQ[ion]


def _indicator(value, unit, code, label_ar, note=None):
    result = {
        "value": value,
        "unit": unit,
        "classification_code": code,
        "classification_ar": label_ar,
        "classification_en": translate_text(label_ar, "en"),
    }
    if note:
        result["note_ar"] = note
        result["note_en"] = translate_text(note, "en")
    return result


def _unavailable(unit, reason_ar):
    return _indicator(None, unit, "unavailable", "غير متاح", reason_ar)


def _fao_restriction(value, low, high):
    """FAO: <low لا قيد، low-high قيد طفيف إلى متوسط، >high قيد شديد."""
    if value < low:
        return "none", "لا قيد على الاستخدام (FAO)"
    if value <= high:
        return "slight_to_moderate", "قيد طفيف إلى متوسط (FAO)"
    return "severe", "قيد شديد (FAO)"


def assess_irrigation_water(
    sample: Mapping[str, Any],
    *,
    assume_missing_co3_zero: bool = False,
    soil_permeability: str = "low",
) -> dict[str, Any]:
    """يقيّم عينة واحدة.

    المدخلات mg/L: ca, mg, na, k, co3, hco3, cl, so4, boron, tds (اختياري)
    وec بوحدة dS/m عند 25°C. تُقبل أيضًا أسماء مثل ca_mg_l وec_ds_m.
    soil_permeability: low|medium|high وتؤثر في تصنيف PS فقط.
    """
    if soil_permeability not in {"low", "medium", "high"}:
        raise ValueError("soil_permeability يجب أن تكون low أو medium أو high")

    warnings: list[str] = []
    mg_l = {ion: _clean_number(_pick(sample, ion), ion) for ion in ION_FIELDS}
    ec = _clean_number(_pick(sample, "ec"), "ec")
    tds_input = _clean_number(_pick(sample, "tds"), "tds")
    boron = _clean_number(_pick(sample, "boron"), "boron")

    co3_assumed_zero = False
    if mg_l["co3"] is None and assume_missing_co3_zero:
        mg_l["co3"] = 0.0
        co3_assumed_zero = True
        warnings.append("عومل غياب CO3 كصفر بناءً على خيار صريح من المستخدم.")

    meq = {ion: mg_l_to_meq_l(ion, mg_l[ion]) for ion in ION_FIELDS}
    ca, mg, na, k = meq["ca"], meq["mg"], meq["na"], meq["k"]
    co3, hco3, cl, so4 = meq["co3"], meq["hco3"], meq["cl"], meq["so4"]

    missing = [ion for ion in ION_FIELDS if meq[ion] is None]
    if missing:
        warnings.append(
            "أيونات ناقصة (تُعامل كغير متاحة لا كصفر): " + ", ".join(missing)
        )
    if boron is None:
        warnings.append("البورون غير مقاس: مؤشر البورون غير متاح، وليس صفرًا.")
    if ec is None:
        warnings.append("EC غير مقاسة: مؤشرا EC وTDS المقدّر غير متاحين.")

    indicators: dict[str, Any] = {}

    # 1) Na+ بتركيزه meq/L (FAO: الري بالرش؛ للري السطحي يُستخدم SAR)
    if na is None:
        indicators["na"] = _unavailable("meq/L", "Na غير مقاس.")
    else:
        if na < 3:
            code, label = "none", "لا قيد للري بالرش (FAO)"
        else:
            code, label = (
                "slight_to_moderate_or_severe",
                "قيد للري بالرش عند تجاوز 3 meq/L (FAO)؛ للري السطحي انظر SAR",
            )
        indicators["na"] = _indicator(na, "meq/L", code, label)

    # 2) SAR
    sar = None
    if na is None or ca is None or mg is None:
        indicators["sar"] = _unavailable("(meq/L)^0.5", "يلزم Na وCa وMg.")
    elif ca + mg == 0:
        indicators["sar"] = _unavailable(
            "(meq/L)^0.5", "المقام Ca+Mg يساوي صفرًا؛ SAR غير معرّف."
        )
        warnings.append("Ca+Mg = 0: تعذّر حساب SAR وKelly وMH.")
    else:
        sar = na / math.sqrt((ca + mg) / 2.0)
        code, label = _fao_restriction(sar, 3.0, 9.0)
        indicators["sar"] = _indicator(
            sar, "(meq/L)^0.5", code, label + " — سمية صوديوم، ري سطحي"
        )

    # 3) Na% / SSP — تعريفان متداولان؛ الرئيسي Wilcox (Na+K)، والبديل Eaton (Na فقط)
    total_cations = None
    if None not in (ca, mg, na, k):
        total_cations = ca + mg + na + k
    if total_cations is None:
        indicators["na_percent_ssp"] = _unavailable(
            "%", "يلزم Ca وMg وNa وK لحساب Na% وفق Wilcox."
        )
    elif total_cations == 0:
        indicators["na_percent_ssp"] = _unavailable(
            "%", "مجموع الكاتيونات صفر؛ النسبة غير معرّفة."
        )
    else:
        na_percent = (na + k) / total_cations * 100.0
        if na_percent < 20:
            code, label = "excellent", "ممتاز (Wilcox)"
        elif na_percent < 40:
            code, label = "good", "جيد (Wilcox)"
        elif na_percent < 60:
            code, label = "permissible", "مقبول (Wilcox)"
        elif na_percent < 80:
            code, label = "doubtful", "مشكوك فيه (Wilcox)"
        else:
            code, label = "unsuitable", "غير مناسب (Wilcox)"
        entry = _indicator(na_percent, "%", code, label)
        entry["definition_ar"] = "Na% = (Na+K)/(Ca+Mg+Na+K)×100 — قرار يحتاج اعتماد Djemi"
        entry["alternative_ssp_eaton_percent"] = na / total_cations * 100.0
        entry["alternative_note_ar"] = (
            "بديل متداول: SSP = Na/(Ca+Mg+Na+K)×100، وآمن عند <60% وغير آمن عند >60% (Eaton)."
        )
        indicators["na_percent_ssp"] = entry

    # 4) RSC
    if None in (co3, hco3, ca, mg):
        indicators["rsc"] = _unavailable(
            "meq/L",
            "يلزم CO3 وHCO3 وCa وMg؛ غياب CO3 لا يُعامل كصفر إلا بخيار صريح.",
        )
    else:
        rsc = (co3 + hco3) - (ca + mg)
        if rsc < 1.25:
            code, label = "safe", "آمن (Eaton)"
        elif rsc <= 2.5:
            code, label = "marginal", "هامشي/مشكوك فيه (Eaton)"
        else:
            code, label = "unsuitable", "غير مناسب (Eaton)"
        indicators["rsc"] = _indicator(rsc, "meq/L", code, label)

    # 5) Kelly's Ratio
    if None in (na, ca, mg):
        indicators["kelly_ratio"] = _unavailable("dimensionless", "يلزم Na وCa وMg.")
    elif ca + mg == 0:
        indicators["kelly_ratio"] = _unavailable(
            "dimensionless", "المقام Ca+Mg يساوي صفرًا."
        )
    else:
        kr = na / (ca + mg)
        if kr < 1:
            code, label = "suitable", "مناسب (Kelly)"
        elif kr == 1:
            code, label = "borderline", "حدّي (=1)"
        else:
            code, label = "unsuitable", "غير مناسب (Kelly)"
        indicators["kelly_ratio"] = _indicator(kr, "dimensionless", code, label)

    # 6) PI — Doneen دون K في الصيغة الرئيسية
    if None in (na, hco3, ca, mg):
        indicators["pi"] = _unavailable("%", "يلزم Na وHCO3 وCa وMg.")
    elif ca + mg + na == 0:
        indicators["pi"] = _unavailable("%", "المقام Ca+Mg+Na يساوي صفرًا.")
    else:
        pi = (na + math.sqrt(hco3)) / (ca + mg + na) * 100.0
        if pi > 75:
            code, label = "class_i_suitable", "الفئة I — مناسب (Doneen، تبسيط)"
        elif pi >= 25:
            code, label = "class_ii_good_to_marginal", "الفئة II — جيد إلى هامشي (Doneen، تبسيط)"
        else:
            code, label = "class_iii_unsuitable", "الفئة III — غير مناسب (Doneen، تبسيط)"
        entry = _indicator(pi, "%", code, label)
        entry["definition_ar"] = (
            "PI = (Na+√HCO3)/(Ca+Mg+Na)×100؛ مخطط Doneen الأصلي يقرأ PI مع "
            "التركيز الكلي، فالعتبات 25/75 تبسيط — قرار يحتاج اعتماد Djemi"
        )
        if k is not None and ca + mg + na + k > 0:
            entry["alternative_pi_with_k_percent"] = (
                (na + k + math.sqrt(hco3)) / (ca + mg + na + k) * 100.0
            )
        indicators["pi"] = entry

    # 7) MH
    if None in (ca, mg):
        indicators["mh"] = _unavailable("%", "يلزم Ca وMg.")
    elif ca + mg == 0:
        indicators["mh"] = _unavailable("%", "المقام Ca+Mg يساوي صفرًا.")
    else:
        mh = mg / (ca + mg) * 100.0
        if mh < 50:
            code, label = "suitable", "مناسب (Szabolcs & Darab / Paliwal)"
        elif mh == 50:
            code, label = "borderline", "حدّي (=50%)"
        else:
            code, label = "harmful", "ضار/غير مناسب (Szabolcs & Darab / Paliwal)"
        indicators["mh"] = _indicator(mh, "%", code, label)

    # 8) PS — العتبات بحسب نفاذية التربة (Doneen)
    ps_thresholds = {
        "low": (3.0, 5.0),
        "medium": (5.0, 10.0),
        "high": (7.0, 15.0),
    }[soil_permeability]
    if None in (cl, so4):
        indicators["ps"] = _unavailable("meq/L", "يلزم Cl وSO4.")
    else:
        ps = cl + 0.5 * so4
        low_t, high_t = ps_thresholds
        if ps < low_t:
            code, label = "excellent_to_good", "ممتاز إلى جيد (Doneen)"
        elif ps <= high_t:
            code, label = "good_to_injurious", "جيد إلى ضار (Doneen)"
        else:
            code, label = "injurious_to_unsatisfactory", "ضار إلى غير مرضٍ (Doneen)"
        entry = _indicator(ps, "meq/L", code, label)
        entry["soil_permeability_assumed"] = soil_permeability
        entry["note_ar"] = (
            "العتبات تعتمد نفاذية التربة: منخفضة 3/5، متوسطة 5/10، عالية 7/15 — "
            "قرار يحتاج اعتماد Djemi"
        )
        indicators["ps"] = entry

    # 9) EC
    if ec is None:
        indicators["ec"] = _unavailable("dS/m", "EC غير مقاسة.")
    else:
        code, label = _fao_restriction(ec, 0.7, 3.0)
        indicators["ec"] = _indicator(ec, "dS/m", code, label + " — ملوحة")

    # 10) TDS مقاس أو مقدّر من EC
    tds_estimated = False
    tds = tds_input
    if tds is None and ec is not None:
        factor = 640.0 if ec < 5 else 800.0
        tds = ec * factor
        tds_estimated = True
    if tds is None:
        indicators["tds"] = _unavailable("mg/L", "لا TDS مقاس ولا EC للتقدير.")
    else:
        code, label = _fao_restriction(tds, 450.0, 2000.0)
        entry = _indicator(tds, "mg/L", code, label + " — ملوحة")
        entry["estimated_from_ec"] = tds_estimated
        if tds_estimated:
            entry["note_ar"] = "مقدّر تقريبيًا: TDS ≈ EC×640 عند EC<5، وEC×800 عند EC≥5."
        indicators["tds"] = entry

    # 11) Cl
    if cl is None:
        indicators["cl"] = _unavailable("meq/L", "Cl غير مقاس.")
    else:
        code, label = _fao_restriction(cl, 4.0, 10.0)
        indicators["cl"] = _indicator(
            cl, "meq/L", code, label + " — سمية كلوريد، ري سطحي (للرش: العتبة 3)"
        )

    # 12) HCO3
    if hco3 is None:
        indicators["hco3"] = _unavailable("meq/L", "HCO3 غير مقاس.")
    else:
        code, label = _fao_restriction(hco3, 1.5, 8.5)
        indicators["hco3"] = _indicator(
            hco3, "meq/L", code, label + " — للرش العلوي فقط وفق FAO"
        )

    # 13) SO4 — لا عتبة قيد في جدول FAO 1؛ النطاق المعتاد 0-20 meq/L فقط
    if so4 is None:
        indicators["so4"] = _unavailable("meq/L", "SO4 غير مقاس.")
    elif so4 <= 20:
        indicators["so4"] = _indicator(
            so4,
            "meq/L",
            "within_usual_range",
            "ضمن النطاق المعتاد في مياه الري 0–20 meq/L (FAO جدول 2) — ليس حكم صلاحية",
            "لا عتبة سمية/قيد للكبريتات في جدول FAO 1؛ قرار يحتاج اعتماد Djemi إن أراد عتبة محلية.",
        )
    else:
        indicators["so4"] = _indicator(
            so4,
            "meq/L",
            "above_usual_range",
            "فوق النطاق المعتاد 0–20 meq/L (FAO جدول 2) — ليس حكم صلاحية بذاته",
            "لا عتبة سمية/قيد للكبريتات في جدول FAO 1؛ قرار يحتاج اعتماد Djemi إن أراد عتبة محلية.",
        )

    # 14) البورون
    if boron is None:
        indicators["boron"] = _unavailable(
            "mg/L", "البورون غير مقاس؛ لا يُعامل كصفر."
        )
    else:
        code, label = _fao_restriction(boron, 0.7, 3.0)
        indicators["boron"] = _indicator(
            boron, "mg/L", code, label + " — سمية بورون (تختلف بحسب المحصول)"
        )

    # الاتزان الأيوني
    ionic_balance: dict[str, Any]
    if missing:
        ionic_balance = {
            "cations_meq_l": None,
            "anions_meq_l": None,
            "charge_balance_error_percent": None,
            "status_code": "incomplete",
            "note_ar": "لا يُحسب الاتزان مع أيونات رئيسية ناقصة: " + ", ".join(missing),
        }
    else:
        cations = sum(meq[f] for f in CATION_FIELDS)
        anions = sum(meq[f] for f in ANION_FIELDS)
        if cations + anions == 0:
            cbe = None
            status = "undefined"
            note = "مجموع الأيونات صفر؛ خطأ الاتزان غير معرّف."
        else:
            cbe = 100.0 * (cations - anions) / (cations + anions)
            if abs(cbe) <= 5:
                status = "acceptable"
                note = "ضمن ±5% بالصيغة 100×(كاتيونات−أنيونات)/(كاتيونات+أنيونات)."
            else:
                status = "warning"
                note = "يتجاوز ±5%؛ راجع التحليل أو أيونات غير مقاسة (مثل NO3)."
                warnings.append(
                    f"تحذير الاتزان الأيوني: الخطأ {cbe:.2f}% يتجاوز ±5%."
                )
        ionic_balance = {
            "cations_meq_l": cations,
            "anions_meq_l": anions,
            "charge_balance_error_percent": cbe,
            "status_code": status,
            "note_ar": note,
        }

    # تقييمات مركّبة إضافية: USSL والنفاذية FAO (SAR مع EC)
    extra: dict[str, Any] = {}
    if ec is not None:
        if ec < 0.25:
            c_class = "C1"
        elif ec < 0.75:
            c_class = "C2"
        elif ec <= 2.25:
            c_class = "C3"
        else:
            c_class = "C4"
        extra["ussl_salinity_class"] = c_class
    if sar is not None:
        if sar < 10:
            s_class = "S1"
        elif sar < 18:
            s_class = "S2"
        elif sar <= 26:
            s_class = "S3"
        else:
            s_class = "S4"
        extra["ussl_sodium_class"] = s_class
    if "ussl_salinity_class" in extra and "ussl_sodium_class" in extra:
        extra["ussl_class"] = extra["ussl_salinity_class"] + extra["ussl_sodium_class"]

    if sar is not None and ec is not None:
        # جدول FAO 1 للنفاذية: لكل شريحة SAR عتبتا EC
        infiltration_bands = [
            (3, 0.7, 0.2),
            (6, 1.2, 0.3),
            (12, 1.9, 0.5),
            (20, 2.9, 1.3),
            (40, 5.0, 2.9),
        ]
        band = next((b for b in infiltration_bands if sar <= b[0]), None)
        if band is None:
            extra["fao_infiltration"] = {
                "classification_code": "outside_table",
                "classification_ar": "SAR فوق 40: خارج جدول FAO للنفاذية",
            }
        else:
            _, none_above, severe_below = band
            if ec > none_above:
                code, label = "none", "لا قيد نفاذية (FAO، SAR مع EC)"
            elif ec >= severe_below:
                code, label = (
                    "slight_to_moderate",
                    "قيد نفاذية طفيف إلى متوسط (FAO، SAR مع EC)",
                )
            else:
                code, label = "severe", "قيد نفاذية شديد (FAO، SAR مع EC)"
            extra["fao_infiltration"] = {
                "classification_code": code,
                "classification_ar": label,
            }

    for _entry in indicators.values():
        for _key in ("alternative_note_ar", "alternative_label_ar"):
            if _entry.get(_key):
                _entry[_key.replace("_ar", "_en")] = translate_text(
                    _entry[_key], "en")
        if _entry.get("note_ar") and "note_en" not in _entry:
            _entry["note_en"] = translate_text(_entry["note_ar"], "en")
    if ionic_balance.get("note_ar"):
        ionic_balance["note_en"] = translate_text(
            ionic_balance["note_ar"], "en")
    _infiltration = extra.get("fao_infiltration")
    if _infiltration and _infiltration.get("classification_ar"):
        _infiltration["classification_en"] = translate_text(
            _infiltration["classification_ar"], "en")

    return {
        "inputs_mg_l": {**mg_l, "boron": boron, "tds": tds_input},
        "ec_ds_m": ec,
        "inputs_meq_l": meq,
        "co3_assumed_zero": co3_assumed_zero,
        "indicators": indicators,
        "ionic_balance": ionic_balance,
        "extra_assessments": extra,
        "warnings_ar": warnings,
        "warnings_en": [translate_text(w, "en") for w in warnings],
        "classification_status_ar": "تصنيفات مقترحة بانتظار اعتماد Djemi، وليست حكمًا نهائيًا على الصلاحية.",
        "classification_status_en": translate_text(
            "تصنيفات مقترحة بانتظار اعتماد Djemi، وليست حكمًا نهائيًا على الصلاحية.",
            "en"),
    }


def _load_samples(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return [data]
        if isinstance(data, list) and all(isinstance(x, dict) for x in data):
            return data
        raise ValueError("JSON يجب أن يكون كائن عينة أو قائمة كائنات.")
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle))
    raise ValueError("المدخل يجب أن يكون ملف .json أو .csv")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="حساب مؤشرات جودة مياه الري الـ14 من JSON أو CSV (mg/L وEC بـ dS/m)."
    )
    parser.add_argument("input", help="ملف .json أو .csv")
    parser.add_argument(
        "--assume-co3-zero",
        action="store_true",
        help="معاملة CO3 الناقص كصفر صراحة (الافتراضي: غير متاح)",
    )
    parser.add_argument(
        "--soil-permeability",
        choices=("low", "medium", "high"),
        default="low",
        help="نفاذية التربة لتصنيف PS (الافتراضي low، الأكثر تحفظًا)",
    )
    args = parser.parse_args(argv)

    samples = _load_samples(Path(args.input))
    results = []
    for sample in samples:
        result = assess_irrigation_water(
            sample,
            assume_missing_co3_zero=args.assume_co3_zero,
            soil_permeability=args.soil_permeability,
        )
        sample_id = sample.get("sample_id") or sample.get("id")
        if sample_id is not None:
            result = {"sample_id": sample_id, **result}
        results.append(result)
    json.dump(results if len(results) != 1 else results[0], sys.stdout,
              ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
