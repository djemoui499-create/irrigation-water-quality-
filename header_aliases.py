#!/usr/bin/env python3
"""مطابقة ترويسات ملفات العينات العربية والفرنسية والإنجليزية.

هدفها قبول ملف Djemi كما هو دون إعادة تسمية أعمدته: الصفوف أسماء
عينات، والأعمدة إحداثيات البئر والمستوى البيزومتري والعوامل الفيزيائية
(TDS والأكسجين الذائب وpH والناقلية) والعناصر الكبرى (éléments majeurs).

المطابقة تتجاهل اختلاف الحروف والمسافات واللكنات والرموز، وتستخرج
الوحدة إن وردت في الترويسة نفسها مثل ``Ca2+ (mg/L)`` أو
``Conductivité électrique (µS/cm)``. ترويستان تتنازعان الحقل المعتمد
نفسه خطأ واضح يرفض الملف، والأعمدة غير المعروفة تُتجاهل وتُبلَّغ في
جدول المطابقة ولا تُخمَّن.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

from i18n import translate_text

# الحقول المعتمدة (قالب الاستيراد + حقول بنية ملف Djemi) ووصفها العربي
CANONICAL_LABELS_AR: dict[str, str] = {
    "region_code": "رمز المنطقة",
    "region_name_ar": "اسم المنطقة",
    "well_code": "رمز البئر",
    "well_name_ar": "اسم البئر",
    "latitude_wgs84": "خط العرض WGS84 (درجات عشرية)",
    "longitude_wgs84": "خط الطول WGS84 (درجات عشرية)",
    "coordinate_x": "الإحداثي X الإسقاطي (كما ورد)",
    "coordinate_y": "الإحداثي Y الإسقاطي (كما ورد)",
    "coordinate_pair": "الإحداثيات في عمود واحد",
    "coordinate_system": "نظام الإحداثيات / الإسقاط",
    "coordinate_accuracy_m": "دقة الإحداثيات (m)",
    "soil_permeability": "نفاذية التربة",
    "sample_code": "رمز العينة",
    "sample_name": "اسم العينة كما في الصف",
    "sampled_at": "تاريخ أخذ العينة",
    "season_override": "الموسم",
    "season_year_override": "سنة الموسم",
    "analyzed_at": "تاريخ التحليل",
    "laboratory_code": "رمز المختبر",
    "laboratory_name": "اسم المختبر",
    "lab_report_no": "رقم تقرير المختبر",
    "source_type": "نوع المصدر",
    "source_reference": "مرجع المصدر",
    "piezometric_value": "عمق الماء من سطح الأرض (بيزومتر)",
    "piezometric_unit": "وحدة عمق الماء البيزومتري",
    "piezometric_reference": "مرجع قياس المستوى البيزومتري",
    "ph_value": "الحموضة pH",
    "ph_unit": "وحدة pH (بلا وحدة)",
    "dissolved_oxygen_value": "الأكسجين الذائب",
    "dissolved_oxygen_unit": "وحدة الأكسجين الذائب",
    "notes_ar": "ملاحظات",
}
for _ion, _label in (
    ("ca", "الكالسيوم Ca"), ("mg", "المغنيسيوم Mg"),
    ("na", "الصوديوم Na"), ("k", "البوتاسيوم K"),
    ("co3", "الكربونات CO3"), ("hco3", "البيكربونات HCO3"),
    ("cl", "الكلوريد Cl"), ("so4", "الكبريتات SO4"),
    ("ec", "الناقلية الكهربائية EC"), ("tds", "المواد الذائبة TDS"),
    ("boron", "البورون"),
):
    CANONICAL_LABELS_AR[f"{_ion}_value"] = _label
    CANONICAL_LABELS_AR[f"{_ion}_unit"] = f"وحدة {_label}"

CANONICAL_LABELS_EN: dict[str, str] = {
    code: translate_text(label, "en")
    for code, label in CANONICAL_LABELS_AR.items()
}

# أسماء بديلة لكل حقل معتمد (عربي/فرنسي/إنجليزي وصيغ رمزية شائعة).
# تُطبَّع كلها بـ normalize_header قبل المقارنة، فلا حاجة لتكرار اللكنات.
_ALIASES: dict[str, tuple[str, ...]] = {
    "region_code": ("code région", "code region", "region code", "رمز المنطقة"),
    "region_name_ar": (
        "région", "region", "zone", "secteur", "المنطقة", "اسم المنطقة",
        "nom de la région",
    ),
    "well_code": (
        "code puits", "code du puits", "well code", "code forage",
        "رمز البئر", "رقم البئر", "n° puits", "numéro du puits",
    ),
    "well_name_ar": (
        "puits", "forage", "nom du puits", "nom du forage", "well",
        "well name", "البئر", "اسم البئر",
    ),
    "latitude_wgs84": (
        "latitude", "lat", "latitude wgs84", "خط العرض", "عرض",
        "coordonnée latitude",
    ),
    "longitude_wgs84": (
        "longitude", "lon", "long", "longitude wgs84", "خط الطول", "طول",
        "coordonnée longitude",
    ),
    "coordinate_x": (
        "x", "coordonnée x", "coordonnee x", "abscisse", "x lambert",
        "x utm", "الإحداثي x", "احداثي x",
    ),
    "coordinate_y": (
        "y", "coordonnée y", "coordonnee y", "ordonnée", "y lambert",
        "y utm", "الإحداثي y", "احداثي y",
    ),
    "coordinate_pair": (
        "coordonnées", "coordonnees", "coordonnées gps",
        "coordonnées du puits", "coordinates", "gps", "الإحداثيات",
        "احداثيات البئر", "إحداثيات البئر", "موقع البئر",
        "localisation", "position",
    ),
    "coordinate_system": (
        "système de coordonnées", "systeme de coordonnees",
        "système de projection", "projection", "crs", "epsg",
        "coordinate system", "نظام الإحداثيات", "نظام الاحداثيات",
        "الإسقاط",
    ),
    "coordinate_accuracy_m": (
        "précision gps", "precision des coordonnées",
        "coordinate accuracy", "دقة الإحداثيات",
    ),
    "soil_permeability": (
        "perméabilité du sol", "permeabilite", "soil permeability",
        "نفاذية التربة",
    ),
    "sample_code": (
        "code échantillon", "code echantillon", "sample code",
        "sample id", "رمز العينة", "رقم العينة", "n° échantillon",
        "numéro échantillon",
    ),
    "sample_name": (
        "échantillon", "echantillon", "nom échantillon",
        "nom de l'échantillon", "sample", "sample name", "العينة",
        "اسم العينة", "أسماء العينات",
    ),
    "sampled_at": (
        "date", "date de prélèvement", "date prelevement",
        "date d'échantillonnage", "date échantillon", "sampling date",
        "sample date", "تاريخ أخذ العينة", "تاريخ العينة",
        "تاريخ الاقتطاع",
    ),
    "season_override": (
        "saison", "season", "الموسم", "campagne", "période", "periode",
    ),
    "season_year_override": (
        "année saison", "annee de la saison", "season year", "سنة الموسم",
    ),
    "analyzed_at": (
        "date d'analyse", "date analyse", "analysis date",
        "تاريخ التحليل",
    ),
    "laboratory_code": ("code laboratoire", "lab code", "رمز المختبر"),
    "laboratory_name": (
        "laboratoire", "labo", "laboratory", "المختبر", "اسم المختبر",
    ),
    "lab_report_no": (
        "n° rapport", "numéro de rapport", "rapport d'analyse",
        "lab report", "رقم التقرير", "رقم تقرير المختبر",
    ),
    "source_type": ("type de source", "source type", "نوع المصدر"),
    "source_reference": (
        "référence source", "reference", "source reference",
        "مرجع المصدر",
    ),
    "piezometric_value": (
        "niveau piézométrique", "niveau piezometrique",
        "niveau piézométrique de l'eau", "piézométrie", "piezometrie",
        "rabattement", "niveau d'eau", "niveau de l'eau",
        "profondeur du niveau d'eau", "profondeur de l'eau",
        "piezometric level", "water level", "drawdown",
        "المستوى البيزومتري", "البيزومتر", "منسوب الماء",
        "انخفاض منسوب الماء", "مستوى انخفاض منسوب الماء",
        "عمق منسوب الماء", "المنسوب البيزومتري", "عمق الماء من السطح",
        "عمق الماء", "عمق البيزومتر", "profondeur piézométrique",
        "profondeur du niveau piézométrique", "depth to water",
    ),
    "piezometric_unit": (
        "unité niveau piézométrique", "unité piézométrie",
        "وحدة البيزومتر", "وحدة منسوب الماء",
    ),
    "piezometric_reference": (
        "référence piézométrique", "reference piezometrique",
        "référence du niveau", "مرجع البيزومتر", "مرجع القياس",
        "مرجع منسوب الماء",
    ),
    "ph_value": (
        "ph", "acidité", "acidite", "الحموضة", "الأس الهيدروجيني",
        "الرقم الهيدروجيني", "درجة الحموضة",
    ),
    "ph_unit": ("unité ph", "وحدة الحموضة"),
    "dissolved_oxygen_value": (
        "oxygène dissous", "oxygene dissous", "od", "do",
        "dissolved oxygen", "o2 dissous", "الأكسجين الذائب",
        "الأكسجين المذاب", "الأوكسجين الذائب",
    ),
    "dissolved_oxygen_unit": (
        "unité oxygène dissous", "وحدة الأكسجين الذائب",
    ),
    "notes_ar": ("notes", "remarques", "observations", "ملاحظات"),
    "ca_value": ("ca", "ca2+", "ca++", "ca 2+", "calcium", "الكالسيوم"),
    "mg_value": ("mg", "mg2+", "mg++", "magnésium", "magnesium",
                 "المغنيسيوم"),
    "na_value": ("na", "na+", "sodium", "الصوديوم"),
    "k_value": ("k", "k+", "potassium", "البوتاسيوم"),
    "co3_value": ("co3", "co3--", "co3 2-", "carbonates", "carbonate",
                  "الكربونات"),
    "hco3_value": ("hco3", "hco3-", "bicarbonates", "bicarbonate",
                   "البيكربونات"),
    "cl_value": ("cl", "cl-", "chlorures", "chlorure", "chlorides",
                 "chloride", "الكلوريد", "الكلور"),
    "so4_value": ("so4", "so4--", "so4 2-", "sulfates", "sulfate",
                  "sulphates", "الكبريتات"),
    "ec_value": (
        "ec", "ce", "conductivité électrique", "conductivite electrique",
        "conductivité", "conductivite", "electrical conductivity",
        "الناقلية", "الناقلية الكهربائية", "التوصيلية الكهربائية",
        "الموصلية الكهربائية",
    ),
    "tds_value": (
        "tds", "résidu sec", "residu sec", "matières dissoutes totales",
        "matieres dissoutes", "total dissolved solids",
        "المواد الذائبة الكلية", "المواد الذائبة", "مجموع الأملاح الذائبة",
        "الأملاح الذائبة الكلية",
    ),
    "boron_value": ("bore", "boron", "b", "البورون"),
}
# أعمدة الوحدات بصيغ مثل «unité Ca» و«وحدة الكالسيوم»
for _ion in ("ca", "mg", "na", "k", "co3", "hco3", "cl", "so4",
             "ec", "tds", "boron"):
    _ALIASES.setdefault(f"{_ion}_unit", (
        f"unité {_ion}", f"unite {_ion}", f"{_ion} unit",
        f"وحدة {_ion}",
    ))

_ARABIC_MARKS = re.compile(r"[ً-ٰٟـ]")
_UNIT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"meq\s*/\s*l|méq\s*/\s*l|meq\.l-1", re.IGNORECASE), "meq/L"),
    (re.compile(r"mg\s*/\s*l|mg\.l-1", re.IGNORECASE), "mg/L"),
    (re.compile(r"g\s*/\s*l", re.IGNORECASE), "g/L"),
    (re.compile(r"(?:µ|μ|u)s\s*/\s*cm", re.IGNORECASE), "µS/cm"),
    (re.compile(r"ds\s*/\s*m", re.IGNORECASE), "dS/m"),
    (re.compile(r"ms\s*/\s*cm", re.IGNORECASE), "mS/cm"),
    (re.compile(r"µg\s*/\s*l|ug\s*/\s*l", re.IGNORECASE), "µg/L"),
    (re.compile(r"\(\s*(cm|mm|m)\s*\)", re.IGNORECASE), None),  # يُملأ أدناه
)


def normalize_header(header: Any) -> str:
    """تطبيع ترويسة للمقارنة: بلا لكنات/رموز/مسافات زائدة، وبحروف صغيرة."""
    text = "" if header is None else str(header)
    # إزالة وحدة بين قوسين/معقوفين من اسم الحقل (تُستخرج وحدها)
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _ARABIC_MARKS.sub("", text)
    text = (text.replace("ة", "ه").replace("ى", "ي")
            .replace("إ", "ا").replace("أ", "ا").replace("آ", "ا")
            .replace("ؤ", "و").replace("ئ", "ي")
            .replace("²", "2").replace("³", "3")
            .replace("⁺", "+").replace("⁻", "-"))
    text = text.lower()
    text = re.sub(r"[^0-9a-z\u0600-\u06ff]+", " ", text)
    return " ".join(text.split())


def extract_unit_hint(header: Any) -> Optional[str]:
    """الوحدة المذكورة في الترويسة نفسها إن وجدت، بصيغتها المعتمدة."""
    text = "" if header is None else str(header)
    for pattern, unit in _UNIT_PATTERNS:
        match = pattern.search(text)
        if match:
            return unit if unit is not None else match.group(1).lower()
    return None


def _build_alias_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for canonical in CANONICAL_LABELS_AR:
        index.setdefault(normalize_header(canonical), canonical)
        index.setdefault(normalize_header(canonical.replace("_", " ")),
                         canonical)
    for canonical, aliases in _ALIASES.items():
        for alias in aliases:
            key = normalize_header(alias)
            existing = index.get(key)
            if existing is not None and existing != canonical:
                raise RuntimeError(
                    f"اسم بديل متنازع في تعريف المطابقة: {alias!r} "
                    f"بين {existing} و{canonical}")
            index[key] = canonical
    return index


_ALIAS_INDEX = _build_alias_index()


def map_headers(
    headers: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """يطابق ترويسات ملف مع الحقول المعتمدة.

    يعيد (جدول المطابقة، أخطاء). كل عنصر في الجدول:
    ``source`` عمود الملف كما هو، ``canonical`` الحقل المعتمد أو None
    لعمود غير معروف يُتجاهل، ``label_ar`` وصفه، ``unit_hint`` وحدة
    مذكورة في الترويسة نفسها إن وجدت. تنازع عمودين على الحقل نفسه
    خطأ يرفض الملف كله.
    """
    mapping: list[dict[str, Any]] = []
    errors: list[str] = []
    claimed: dict[str, str] = {}
    for header in headers:
        source = "" if header is None else str(header).strip()
        if not source:
            mapping.append({
                "source": source, "canonical": None,
                "label_ar": "عمود بلا ترويسة — يُتجاهل",
                "label_en": "Column without a header — ignored",
                "unit_hint": None,
            })
            continue
        canonical = _ALIAS_INDEX.get(normalize_header(source))
        if canonical is not None:
            previous = claimed.get(canonical)
            if previous is not None:
                errors.append(
                    f"ترويستان متنازعتان على الحقل نفسه "
                    f"«{CANONICAL_LABELS_AR[canonical]}» ({canonical}): "
                    f"«{previous}» و«{source}» — احذف إحداهما أو "
                    "أعد تسميتها، فلا يمكن معرفة أيهما المعتمد.")
            else:
                claimed[canonical] = source
        mapping.append({
            "source": source,
            "canonical": canonical,
            "label_ar": (CANONICAL_LABELS_AR[canonical]
                         if canonical else "عمود غير معروف — يُتجاهل"),
            "label_en": (CANONICAL_LABELS_EN[canonical]
                         if canonical else "Unknown column — ignored"),
            "unit_hint": extract_unit_hint(source),
        })
    return mapping, errors
