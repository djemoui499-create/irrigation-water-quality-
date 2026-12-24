#!/usr/bin/env python3
"""طبقة ترجمة ثنائية اللغة (عربي/English) للمنصة وملفاتها.

المنطق والحسابات والعتبات لا تتغير باللغة إطلاقًا؛ هذه الطبقة تترجم
النصوص التي يراها المستخدم فقط: الواجهة، رسائل الأخطاء والتحقق،
تصنيفات المؤشرات، عناوين المخططات والخرائط، المقارنة الموسمية،
والتقرير المفصل وPDF. العربية تبقى اللغة الافتراضية وRTL، والإنجليزية
LTR. قبول ترويسات Excel بالعربية والفرنسية والإنجليزية لا علاقة له
بلغة الواجهة ويبقى كما هو في اللغتين.

التصميم: قاموس عبارات عربية ← إنجليزية يُطبَّق على النصوص المولّدة
(الأطول أولًا) مع أنماط regex للأرقام المضمّنة، حتى تبقى وحدات
الحساب والاستيراد والتحليل واحدة دون نسخ منطقها لكل لغة. أسماء
العينات والآبار كما وردت في ملف المستخدم لا تُترجم (بيانات مستخدم).
"""

from __future__ import annotations

import re
from typing import Optional

LANGUAGES = ("ar", "en")


def normalize_lang(value: Optional[str]) -> str:
    """يحوّل أي قيمة لغة واردة إلى 'ar' أو 'en' (الافتراضي عربي)."""
    text = (value or "").strip().lower()
    if text.startswith("en"):
        return "en"
    return "ar"


def direction(lang: str) -> str:
    return "ltr" if normalize_lang(lang) == "en" else "rtl"


# نصوص واجهة قصيرة بمفاتيح ثابتة: (عربي، English)
STRINGS: dict[str, tuple[str, str]] = {
    "platform_title": ("منصة تقييم جودة مياه الري",
                       "Irrigation Water Quality Platform"),
    "report_title": ("تقرير تقييم جودة مياه الري",
                     "Irrigation Water Quality Report"),
    "language": ("اللغة", "Language"),
    "arabic": ("العربية", "Arabic"),
    "english": ("English", "English"),
    "download_pdf": ("تحميل التقرير PDF", "Download PDF report"),
    "download_html": ("التقرير HTML", "HTML report"),
    "download_xlsx": ("النتائج Excel", "Results (Excel)"),
    "download_csv": ("النتائج CSV", "Results (CSV)"),
    "upload_another": ("رفع ملف آخر", "Upload another file"),
    "back_to_upload": ("العودة إلى الرفع", "Back to upload"),
    "template_xlsx": ("قالب Excel (.xlsx)", "Excel template (.xlsx)"),
    "template_csv": ("قالب CSV", "CSV template"),
}


def t(key: str, lang: str) -> str:
    pair = STRINGS[key]
    return pair[1] if normalize_lang(lang) == "en" else pair[0]


# ---------------------------------------------------------------------------
# قاموس العبارات: عربي ← English. يُطبَّق الأطول أولًا حتى لا تكسر
# العبارات القصيرة العبارات الطويلة التي تحتويها.
# ---------------------------------------------------------------------------

PHRASES: dict[str, str] = {
    # عناوين عامة
    "منصة تقييم جودة مياه الري": "Irrigation Water Quality Platform",
    "تقرير تقييم جودة مياه الري": "Irrigation Water Quality Report",
    "تعذّرت معالجة الملف": "The file could not be processed",
    "أخطاء في الملف المرفوع": "Errors in the uploaded file",
    "تعذّر توليد PDF في هذه البيئة": "PDF generation is unavailable in this environment",
    "تعذّر توليد PDF": "PDF generation unavailable",
    "الصفحة غير موجودة": "Page not found",
    "رابط التنزيل غير صالح": "Invalid download link",
    "نوع التنزيل غير معروف": "Unknown download type",
    "خطأ في الخادم": "Server error",
    "طلب الرفع فارغ": "The upload request is empty",
    "رفع ملف آخر": "Upload another file",
    "العودة إلى الرفع": "Back to upload",
    "تنزيل قالب Excel": "Download the Excel template",
    "فتح التقرير HTML للطباعة": "Open the HTML report for printing",
    "النتائج Excel": "Results (Excel)",
    "النتائج CSV": "Results (CSV)",
    "التقرير HTML": "HTML report",
    "تحميل التقرير PDF": "Download PDF report",
    "تنزيل النتائج": "Download results",
    "حُفظ ملخص هذه العملية ونتائجها في Supabase.":
        "A summary of this run and its results was saved to Supabase.",
    "تعذر الحفظ في Supabase؛ التقرير نفسه اكتمل ولم يتأثر.":
        "Saving to Supabase failed; the report itself is complete and unaffected.",
    "إعداد Supabase ناقص أو غير صالح؛ لم يُحفظ شيء، والتقرير نفسه اكتمل ولم يتأثر.":
        "The Supabase configuration is incomplete or invalid; nothing was saved, and the report itself is complete and unaffected.",
    "قالب Excel (.xlsx)": "Excel template (.xlsx)",
    "قالب CSV": "CSV template",
    "احسب وقدّم التقرير": "Calculate and produce the report",
    # الصفحة الرئيسية
    "ارفع ملف Excel بالبيانات اللازمة، فتقوم المنصة بكل الحسابات وتقدّم تقريرًا مفصلًا: المؤشرات الـ14 وتصنيفاتها المعتمدة لكل عينة، وفئة USSL وقيد النفاذية FAO والاتزان الأيوني، ومخططات USSL وWilcox وDoneen، ومقارنات موسمية وترتيب آبار وخريطة IDW متى سمحت البيانات، مع تحميل التقرير PDF وتنزيل النتائج Excel وCSV.":
        "Upload an Excel file with the required data and the platform performs all calculations and produces a detailed report: the 14 indicators and their approved classifications for each sample, the USSL class, the FAO infiltration constraint and ionic balance, USSL, Wilcox and Doneen charts, seasonal comparisons, well ranking and an IDW map when the data allows, with the report downloadable as PDF and the results as Excel and CSV.",
    "1) نزّل القالب واملأه": "1) Download the template and fill it in",
    "2) ارفع الملف": "2) Upload the file",
    "قالب Excel بورقتي مثال «صيف 2026» و«شتاء 2026» بترويسات فرنسية قريبة من بنية ملفك، وصفوف مثال موسومة صراحة أنها مثال لا بيانات حقيقية؛ احذفها أو استبدلها ببياناتك، وسمِّ كل ورقة موسمًا وسنة. لا عمود بورون ولا عمود منطقة في القالب، إذ البورون غير مقاس ولا منطقة في ملفك (دعمهما اختياري لملفات أخرى). كل صف عينة واحدة، والقيمة الفارغة تعني «غير مقاس» لا صفرًا، و":
        "The Excel template has two example sheets, “Summer 2026” and “Winter 2026”, with headers close to your file structure and example rows clearly marked as examples, not real data; delete them or replace them with your data, and name each sheet with a season and year. There is no boron column and no region column in the template, since boron is not measured and your file has no region (both remain optionally supported for other files). Each row is one sample, an empty value means “not measured”, not zero, and ",
    "تعني دون حد الكشف.": "means below the detection limit.",
    "ملفك كما هو مقبول أيضًا": "Your file as-is is also accepted",
    "بترويسات عربية أو فرنسية أو إنجليزية دون إعادة تسمية: صفوف أسماء عينات":
        "with Arabic, French or English headers and no renaming: rows of sample names",
    "، إحداثيات بئر درجات عشرية أو DMS مثل": ", well coordinates in decimal degrees or DMS such as",
    "و": "and",
    "(تُحوَّل لعشري ويُحفظ النص الأصلي) أو X/Y إسقاطية مع تنبيه نظام الإسقاط، مستوى بيزومتر هو عمق الماء من سطح الأرض بالمتر":
        "(converted to decimal with the original text preserved) or projected X/Y with a coordinate-system warning, a piezometric level that is the depth to water from the ground surface in metres",
    "، عوامل فيزيائية": ", physical measurements",
    "، وعناصر كبرى": ", and major elements",
    "شاملة CO3 وHCO3 منفصلين بوحدة mg/L، والناقلية µS/cm والأكسجين الذائب mg/L افتراضيًا مؤكدًا. البورون غير مقاس فيظهر «غير متاح — غير مقاس»، ولا عمود منطقة فكل الآبار مجموعة واحدة.":
        "including CO3 and HCO3 separately in mg/L, with electrical conductivity in µS/cm and dissolved oxygen in mg/L as confirmed defaults. Boron is not measured, so it appears as “Unavailable — not measured”, and there is no region column, so all wells form one group.",
    "كل موسم في ورقة منفصلة": "Each season on a separate sheet",
    "مدعوم: يُشتق الموسم والسنة من اسم الورقة مثل «صيف 2026» أو «Été 2026» أو «Campagne été 2026»، واسم العينة نفسه في ورقتي موسمين يعني البئر نفسه في موسمين لا تكرارًا، وأوراق قاموس البيانات/التعليمات تُستبعد. آبار الموسمين ليست متطابقة وعدد العينات يختلف، فالمقارنة الموسمية الرئيسية على كل آبار كل موسم كما أُخذت عيناتها بما أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار المشتركة فقط، وخرائط كل موسم بآباره مع تنبيه اختلاف المجموعتين. يظهر في التقرير جدول مطابقة كل عمود بالحقل المعتمد والوحدة المفترضة لكل ورقة.":
        "is supported: the season and year are derived from the sheet name, such as “Summer 2026”, “Été 2026” or “Campagne été 2026”, the same sample name on two season sheets means the same well in two seasons rather than a duplicate, and data-dictionary/instruction sheets are excluded. The wells sampled differ between seasons and sample counts differ, so the main seasonal comparison uses all wells of each season as sampled, since it is one region, followed by a supplementary check on the common wells only, and each season's map uses its own wells with a warning that the sets differ. The report shows a table mapping every column to its approved field and assumed unit for each sheet.",
    "ملف Excel (.xlsx) أو CSV — حتى": "Excel (.xlsx) or CSV file — up to",
    "ميغابايت": "MB",
    "أوراق Excel والمواسم": "Excel sheets and seasons",
    "تلقائي: كل موسم في ورقة متى تعددت الأوراق أو سُمّيت بموسم":
        "Automatic: one season per sheet when there are several sheets or season-named sheets",
    "كل موسم في ورقة (فرضًا: الموسم والسنة من اسم كل ورقة)":
        "One season per sheet (forced: season and year from each sheet name)",
    "ورقة واحدة فقط": "A single sheet only",
    "سنة المواسم عند غيابها من اسم الورقة (اختياري)":
        "Season year when absent from the sheet name (optional)",
    "اسم الورقة في وضع الورقة الواحدة (اختياري؛ الافتراضي أول ورقة)":
        "Sheet name in single-sheet mode (optional; default is the first sheet)",
    "مثال: 2026": "e.g. 2026",
    "مثال: العينات": "e.g. Samples",
    "خيارات الحساب الصريحة": "Explicit calculation options",
    "معاملة CO₃ الناقص كصفر في الحساب (الافتراضي المعتمد: يبقى غير متاح)":
        "Treat missing CO₃ as zero in the calculation (approved default: it stays unavailable)",
    "وحدة العناصر الكبرى عند غياب أعمدة الوحدات":
        "Major-elements unit when unit columns are absent",
    "وحدة الناقلية عند غياب عمود الوحدة":
        "Electrical-conductivity unit when the unit column is absent",
    "نفاذية التربة لتصنيف PS": "Soil permeability for the PS classification",
    "حسب الملف لكل بئر (الافتراضي منخفضة عند غيابها)":
        "From the file, per well (default low when absent)",
    "منخفضة — تطبيق على كل عينات الرفع": "Low — apply to all uploaded samples",
    "متوسطة — تطبيق على كل عينات الرفع": "Medium — apply to all uploaded samples",
    "عالية — تطبيق على كل عينات الرفع": "High — apply to all uploaded samples",
    "التحقق ذري عبر الأوراق كلها: أي خطأ في أي ورقة أو صف يرفض الملف كله بتقرير أخطاء باسم الورقة ورقم الصف والعمود، دون إدخال جزئي. ورقة باسم بلا موسم معروف تُرفض ولا يُخمَّن موسمها؛ سمِّها مثل «صيف 2026» أو «Hiver 2026». الملف المرفوع لا يُحفظ دائمًا؛ يُعالج في قاعدة مؤقتة تُحذف بعد توليد التقرير، وروابط التنزيل تبقى في ذاكرة الخادم 30 دقيقة فقط.":
        "Validation is atomic across all sheets: any error in any sheet or row rejects the whole file with an error report naming the sheet, row and column, with no partial import. A sheet whose name has no recognisable season is rejected and its season is not guessed; name it like “Summer 2026” or “Hiver 2026”. The uploaded file is not stored permanently; it is processed in a temporary database deleted after the report is generated, and download links stay in server memory for 30 minutes only.",
    "حدود هذه المنصة النموذجية:": "Limits of this prototype platform:",
    "لا مصادقة مستخدمين بعد، فلا تُعرَّض علنًا قبل إضافة مصادقة وHTTPS وحدود معدل؛ ولا قاعدة دائمة لكل مستخدم، فكل رفع عملية مستقلة. التصنيفات وفق التعريفات المعتمدة من Djemi بتاريخ 2026-12-24، وهي قيود لكل مؤشر على حدة لا حكم إجمالي بالصلاحية.":
        "there is no user authentication yet, so do not expose it publicly before adding authentication, HTTPS and rate limits; and there is no permanent per-user database, so each upload is an independent operation. Classifications follow the definitions approved by Djemi on 2026-12-24 and are per-indicator use restrictions, not an overall suitability verdict.",
    "أعمدة القالب كلها": "All template columns",
    "عمودًا": "columns",
    "اللغة": "Language",
    # صفحة الأخطاء وPDF
    "رُفض الملف كله ولم يُدخل أي شيء": "The whole file was rejected and nothing was imported",
    "(التحقق ذري: الكل أو لا شيء). صحّح الأخطاء التالية ثم أعد الرفع:":
        "(atomic validation: all or nothing). Fix the following errors and upload again:",
    "بقية النتائج سليمة ولم يضع شيء من الحسابات. للحصول على PDF الآن: افتح التقرير HTML ثم اطبعه من المتصفح (Ctrl+P) واختر «حفظ بتنسيق PDF»؛ تنسيق الطباعة A4 مضمّن في التقرير نفسه.":
        "The other results are intact and nothing from the calculations is lost. To get a PDF now, open the HTML report and print it from the browser (Ctrl+P) choosing “Save as PDF”; A4 print layout is built into the report itself.",
    "انتهت صلاحية رابط التنزيل أو لا يوجد؛ أعد رفع الملف لإنشاء تقرير جديد.":
        "The download link has expired or does not exist; upload the file again to create a new report.",
    "حجم الطلب يتجاوز الحد المسموح": "The request size exceeds the allowed limit",
    "للملف.": "for the file.",
    "اختر ملف Excel أو CSV قبل الإرسال.": "Choose an Excel or CSV file before submitting.",
    "سنة المواسم الافتراضية يجب أن تكون سنة مثل 2026.":
        "The default season year must be a year such as 2026.",
    "حدث خطأ غير متوقع أثناء المعالجة ولم يُحفظ شيء":
        "An unexpected error occurred during processing and nothing was stored",
    # التقرير: ملخص
    "التصنيفات وفق التعريفات المعتمدة من Djemi بتاريخ 2026-12-24، وهي قيود على الاستخدام لكل مؤشر على حدة، لا حكم إجمالي بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة (الغسل والصرف وطريقة الري). الكبريتات بلا عتبة صلاحية في FAO فيُعرض نطاقها المعتاد فقط. مخطط Doneen بالتبسيط المعتمد (عتبتا PI ‏25/75) لا بالمخطط الأصلي بمنحنياته.":
        "Classifications follow the definitions approved by Djemi on 2026-12-24 and are per-indicator use restrictions, not an overall suitability verdict; actual suitability depends on the crop, soil and management (leaching, drainage and irrigation method). Sulfate has no FAO suitability threshold, so only its usual range is shown. The Doneen chart uses the approved simplification (PI thresholds 25/75), not the original chart with its curves.",
    "ملخص العملية": "Operation summary",
    "الملف:": "File:",
    "كل موسم في ورقة": "One season per sheet",
    "تاريخ إنشاء التقرير:": "Report creation date:",
    "العينات:": "Samples:",
    "المناطق:": "Regions:",
    "لا عمود منطقة في الملف — كل الآبار مجموعة واحدة":
        "No region column in the file — all wells form one group",
    "المواسم:": "Seasons:",
    "غير محددة (لا تاريخ/موسم في الملف)": "Not specified (no date/season in the file)",
    "الوحدات الافتراضية المؤكدة:": "Confirmed default units:",
    "العناصر الكبرى": "major elements",
    "الناقلية": "electrical conductivity",
    "الأكسجين الذائب": "dissolved oxygen",
    "عمق البيزومتر من سطح الأرض بالمتر (عند غياب أعمدة الوحدات فقط). البورون غير مقاس في ملف Djemi فيظهر «غير متاح — غير مقاس» ولا يُعامل كصفر ولا يمنع بقية الحسابات.":
        "piezometric depth from the ground surface in metres (only when unit columns are absent). Boron is not measured in Djemi's file, so it appears as “Unavailable — not measured”, is not treated as zero, and does not block the other calculations.",
    "إصدار المنهجية:": "Methodology version:",
    "CO₃ الناقص:": "Missing CO₃:",
    "عومل كصفر بخيار صريح": "Treated as zero by explicit option",
    "يبقى غير متاح (الافتراضي المعتمد)": "Stays unavailable (approved default)",
    "نفاذية التربة:": "Soil permeability:",
    "حسب ملف الرفع لكل بئر (الافتراضي منخفضة عند غيابها)":
        "From the uploaded file, per well (default low when absent)",
    "مطبّقة على كل عينات هذا الرفع": "applied to all samples in this upload",
    "يُولَّد PDF من هذا التقرير المفصل نفسه بعد إنهاء الحسابات. إن تعذّر توليده في بيئة الاستضافة ظهرت رسالة وبديل طباعة التقرير HTML من المتصفح (Ctrl+P ثم حفظ PDF). روابط التنزيل مؤقتة وتبقى في ذاكرة الخادم حتى":
        "The PDF is generated from this same detailed report after the calculations finish. If it cannot be generated in the hosting environment, a message and a browser-print alternative for the HTML report appear (Ctrl+P, then save as PDF). Download links are temporary and stay in server memory for up to",
    "دقيقة؛ نزّل ما تحتاجه الآن. الملف المرفوع نفسه لا يُحفظ دائمًا.":
        "minutes; download what you need now. The uploaded file itself is not stored permanently.",
    "ملخص المواسم": "Season summary",
    "الموسم": "Season",
    "ورقة المصدر": "Source sheet",
    "عدد العينات": "Sample count",
    "عدد الآبار": "Well count",
    "الآبار المأخوذة عيناتها في هذا الموسم": "Wells sampled in this season",
    "آبار الموسمين ليست متطابقة وعدد العينات يختلف. المقارنة الموسمية الرئيسية أدناه على كل آبار كل موسم كما أُخذت عيناتها بما أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار المشتركة فقط؛ واختلاف مجموعة الآبار قد يؤثر في متوسط كل الآبار حتى داخل منطقة واحدة. عمق البيزومتر من سطح الأرض بالمتر؛ زيادة العمق تعني انخفاض منسوب الماء.":
        "The wells sampled differ between the two seasons and sample counts differ. The main seasonal comparison below uses all wells of each season as sampled, since it is one region, followed by a supplementary check on the common wells only; the differing well set may affect the all-wells mean even within one region. Piezometric depth is from the ground surface in metres; a greater depth means a lower water level.",
    "مطابقة أعمدة الملف": "File column mapping",
    "عمود الملف ← الحقل المعتمد والوحدة المفترضة عند غياب عمود وحدة. الوحدات الافتراضية المختارة لهذا الرفع: العناصر الكبرى":
        "File column → approved field and assumed unit when a unit column is absent. Default units chosen for this upload: major elements",
    "، الناقلية": ", electrical conductivity",
    "، الأكسجين الذائب mg/L، وعمق البيزومتر من سطح الأرض بالمتر، وpH بلا وحدة. العناصر الكبرى شاملة CO3 وHCO3 منفصلين. البورون غير مقاس ولا عمود منطقة في ملف Djemi؛ دعمهما اختياري لملفات أخرى.":
        ", dissolved oxygen mg/L, piezometric depth from the ground surface in metres, and pH unitless. Major elements include CO3 and HCO3 separately. Boron is not measured and there is no region column in Djemi's file; both remain optionally supported for other files.",
    "الورقة": "Sheet",
    "عمود الملف": "File column",
    "الحقل المعتمد": "Approved field",
    "الوحدة المفترضة": "Assumed unit",
    "(بلا ترويسة)": "(no header)",
    "يُتجاهل": "ignored",
    "المخططات": "Charts",
    "كل العينات مرسومة في هذا المخطط.": "All samples are plotted in this chart.",
    "لم تُرسم في هذا المخطط": "Not plotted in this chart",
    "نتائج العينات — المؤشرات الـ14": "Sample results — the 14 indicators",
    "إبراز الصفوف: الأحمر متجاوز للحدود/غير مناسب، والأصفر قيد أو حدّي أو هامشي، والرمادي غير متاح.":
        "Row highlighting: red exceeds limits / unsuitable, yellow is a restriction, borderline or marginal, and grey is unavailable.",
    "عولج هذا الرفع في قاعدة مؤقتة خاصة بهذه العملية وحُذفت بعد توليد التقرير؛ لا تُحفظ الملفات المرفوعة دائمًا في هذه المنصة النموذجية.":
        "This upload was processed in a temporary database specific to this operation, deleted after the report was generated; uploaded files are not stored permanently in this prototype platform.",
    "ملف CSV": "CSV file",
    "ملف مرفوع": "Uploaded file",
    # العينات والقياسات
    "عينة": "Sample",
    "البئر:": "Well:",
    "المنطقة:": "Region:",
    "تاريخ الأخذ:": "Sampling date:",
    "غير مذكور في الملف": "not stated in the file",
    "ورقة المصدر:": "Source sheet:",
    "الموسم: غير محدد (لا تاريخ/موسم في الملف)":
        "Season: not specified (no date/season in the file)",
    "الموسم:": "Season:",
    "صيفي": "Summer",
    "شتوي": "Winter",
    "صيف": "Summer",
    "شتاء": "Winter",
    "فئة USSL:": "USSL class:",
    "غير متاحة": "unavailable",
    "قيد النفاذية FAO:": "FAO infiltration constraint:",
    "غير متاح": "Unavailable",
    "نفاذية التربة المستخدمة:": "Soil permeability used:",
    "منخفضة": "Low",
    "متوسطة": "Medium",
    "عالية": "High",
    "الإحداثيات:": "Coordinates:",
    "(درجات عشرية)؛ كما وردت:": "(decimal degrees); as supplied:",
    "(درجات عشرية)": "(decimal degrees)",
    "؛ كما وردت:": "; as supplied:",
    "إحداثيات إسقاطية X/Y:": "Projected X/Y coordinates:",
    "بنظام": "in system",
    "دون نظام إسقاط مذكور": "with no stated projection system",
    "— خريطة IDW تحتاج معرفة نظام الإسقاط لتحويلها":
        "— the IDW map needs the projection system to convert them",
    "عومل CO₃ الناقص كصفر بخيار صريح": "Missing CO₃ treated as zero by explicit option",
    "الاتزان الأيوني: غير محسوب — بيانات الأيونات الرئيسية ناقصة أو مجموعها صفر.":
        "Ionic balance: not calculated — major-ion data is missing or sums to zero.",
    "الاتزان الأيوني: خطأ": "Ionic balance: error",
    "كاتيونات": "cations",
    "وأنيونات": "and anions",
    "القياسات الفيزيائية وعمق البيزومتر (وصفية)":
        "Physical measurements and piezometric depth (descriptive)",
    "هذه القياسات تُعرض كما وردت ولا تدخل في مؤشرات الصلاحية الـ14، ولا عتبات حكم مخترعة لها.":
        "These measurements are shown as supplied, do not enter the 14 suitability indicators, and have no invented verdict thresholds.",
    "القياس": "Measurement",
    "القيمة كما وردت": "Value as supplied",
    "الوحدة": "Unit",
    "ملاحظة": "Note",
    "عمق الماء من سطح الأرض (بيزومتر)": "Depth to water from ground surface (piezometer)",
    "الحموضة pH": "Acidity pH",
    "المواد الذائبة TDS": "Dissolved solids TDS",
    "الناقلية الكهربائية EC": "Electrical conductivity EC",
    "دون حد الكشف:": "Below detection limit:",
    "غير مقاس": "Not measured",
    "قياس وصفي": "Descriptive measurement",
    "المرجع: عمق الماء من سطح الأرض؛ زيادة العمق تعني انخفاض المنسوب":
        "Reference: depth to water from the ground surface; a greater depth means a lower water level",
    "المرجع:": "Reference:",
    "زيادة العمق تعني انخفاض المنسوب": "a greater depth means a lower water level",
    "العمق موحّدًا:": "Standardised depth:",
    "خارج المدى المعتاد وصفيًا لمياه الري 6.5–8.4 (FAO Ayers & Westcot، نطاق معتاد لا حكم صلاحية)":
        "Outside the usual descriptive range for irrigation water, 6.5–8.4 (FAO Ayers & Westcot; a usual range, not a suitability verdict)",
    "ضمن المدى المعتاد وصفيًا 6.5–8.4 (FAO، لا حكم)":
        "Within the usual descriptive range 6.5–8.4 (FAO; not a verdict)",
    "موحّدًا:": "standardised:",
    "مؤشرات الصلاحية الـ14": "The 14 suitability indicators",
    "المؤشر": "Indicator",
    "القيمة": "Value",
    "التصنيف المعتمد": "Approved classification",
    "(مقدّر من EC)": "(estimated from EC)",
    "بديل": "Alternative",
    "غير متاح — غير مقاس": "Unavailable — not measured",
    # أسماء المؤشرات
    "Na⁺ الصوديوم": "Na⁺ Sodium",
    "SAR نسبة امتزاز الصوديوم": "SAR Sodium adsorption ratio",
    "Na% نسبة الصوديوم": "Na% Sodium percentage",
    "RSC كربونات الصوديوم المتبقية": "RSC Residual sodium carbonate",
    "Kelly's Ratio نسبة كيلي": "Kelly's Ratio",
    "PI مؤشر النفاذية": "PI Permeability index",
    "MH خطر المغنيسيوم": "MH Magnesium hazard",
    "PS الملوحة الكامنة": "PS Potential salinity",
    "EC التوصيل الكهربائي": "EC Electrical conductivity",
    "TDS الأملاح الذائبة الكلية": "TDS Total dissolved solids",
    "Cl⁻ الكلوريد": "Cl⁻ Chloride",
    "HCO₃⁻ البيكربونات": "HCO₃⁻ Bicarbonate",
    "SO₄²⁻ الكبريتات": "SO₄²⁻ Sulfate",
    "البورون": "Boron",
    "الصوديوم Na⁺": "Sodium Na⁺",
    "نسبة امتزاز الصوديوم SAR": "Sodium adsorption ratio SAR",
    "نسبة الصوديوم Na% (Wilcox)": "Sodium percentage Na% (Wilcox)",
    "كربونات الصوديوم المتبقية RSC": "Residual sodium carbonate RSC",
    "نسبة Kelly": "Kelly's ratio",
    "مؤشر النفاذية PI (Doneen)": "Permeability index PI (Doneen)",
    "خطر المغنيسيوم MH": "Magnesium hazard MH",
    "الملوحة الكامنة PS (Doneen)": "Potential salinity PS (Doneen)",
    "التوصيلية الكهربائية EC": "Electrical conductivity EC",
    "المواد الذائبة الكلية TDS": "Total dissolved solids TDS",
    "الكلوريد Cl⁻": "Chloride Cl⁻",
    "البيكربونات HCO₃⁻": "Bicarbonate HCO₃⁻",
    "الكبريتات SO₄²⁻": "Sulfate SO₄²⁻",
    # تصنيفات الحاسبة
    "لا قيد على الاستخدام (FAO)": "No restriction on use (FAO)",
    "قيد طفيف إلى متوسط (FAO)": "Slight to moderate restriction (FAO)",
    "قيد شديد (FAO)": "Severe restriction (FAO)",
    "لا قيد للري بالرش (FAO)": "No restriction for sprinkler irrigation (FAO)",
    "قيد للري بالرش عند تجاوز 3 meq/L (FAO)؛ للري السطحي انظر SAR":
        "Sprinkler-irrigation restriction above 3 meq/L (FAO); for surface irrigation see SAR",
    "سمية صوديوم، ري سطحي": "sodium toxicity, surface irrigation",
    "سمية كلوريد، ري سطحي (للرش: العتبة 3)":
        "chloride toxicity, surface irrigation (sprinkler threshold: 3)",
    "للرش العلوي فقط وفق FAO": "overhead sprinkler only, per FAO",
    "سمية بورون (تختلف بحسب المحصول)": "boron toxicity (varies by crop)",
    "ملوحة": "salinity",
    "ممتاز (Wilcox)": "Excellent (Wilcox)",
    "جيد (Wilcox)": "Good (Wilcox)",
    "مقبول (Wilcox)": "Permissible (Wilcox)",
    "مشكوك فيه (Wilcox)": "Doubtful (Wilcox)",
    "غير مناسب (Wilcox)": "Unsuitable (Wilcox)",
    "آمن (Eaton)": "Safe (Eaton)",
    "هامشي/مشكوك فيه (Eaton)": "Marginal/doubtful (Eaton)",
    "غير مناسب (Eaton)": "Unsuitable (Eaton)",
    "مناسب (Kelly)": "Suitable (Kelly)",
    "حدّي (=1)": "Borderline (=1)",
    "غير مناسب (Kelly)": "Unsuitable (Kelly)",
    "الفئة I — مناسب (Doneen، تبسيط)": "Class I — suitable (Doneen, simplification)",
    "الفئة II — جيد إلى هامشي (Doneen، تبسيط)":
        "Class II — good to marginal (Doneen, simplification)",
    "الفئة III — غير مناسب (Doneen، تبسيط)":
        "Class III — unsuitable (Doneen, simplification)",
    "مناسب (Szabolcs & Darab / Paliwal)": "Suitable (Szabolcs & Darab / Paliwal)",
    "حدّي (=50%)": "Borderline (=50%)",
    "ضار/غير مناسب (Szabolcs & Darab / Paliwal)":
        "Harmful/unsuitable (Szabolcs & Darab / Paliwal)",
    "ممتاز إلى جيد (Doneen)": "Excellent to good (Doneen)",
    "جيد إلى ضار (Doneen)": "Good to injurious (Doneen)",
    "ضار إلى غير مرضٍ (Doneen)": "Injurious to unsatisfactory (Doneen)",
    "ضمن النطاق المعتاد في مياه الري 0–20 meq/L (FAO جدول 2) — ليس حكم صلاحية":
        "Within the usual range in irrigation water, 0–20 meq/L (FAO Table 2) — not a suitability verdict",
    "فوق النطاق المعتاد في مياه الري 0–20 meq/L (FAO جدول 2) — ليس حكم صلاحية":
        "Above the usual range in irrigation water, 0–20 meq/L (FAO Table 2) — not a suitability verdict",
    "لا قيد نفاذية (FAO، SAR مع EC)": "No infiltration restriction (FAO, SAR with EC)",
    "قيد نفاذية طفيف إلى متوسط (FAO، SAR مع EC)":
        "Slight to moderate infiltration restriction (FAO, SAR with EC)",
    "قيد نفاذية شديد (FAO، SAR مع EC)": "Severe infiltration restriction (FAO, SAR with EC)",
    "قرار يحتاج اعتماد Djemi": "decision requiring Djemi's approval",
    "SSP بصيغة Eaton (Na فقط)": "SSP in Eaton's form (Na only)",
    "PI مع K": "PI with K",
    "مخطط Doneen الأصلي يقرأ PI مع التركيز الكلي، فالعتبات 25/75 تبسيط":
        "the original Doneen chart reads PI against total concentration, so the 25/75 thresholds are a simplification",
    "العتبات تعتمد نفاذية التربة: منخفضة 3/5، متوسطة 5/10، عالية 7/15":
        "thresholds depend on soil permeability: low 3/5, medium 5/10, high 7/15",
    "لا عتبة سمية/قيد للكبريتات في جدول FAO 1؛ قرار يحتاج اعتماد Djemi إن أراد عتبة محلية.":
        "There is no sulfate toxicity/restriction threshold in FAO Table 1; a local threshold would require Djemi's approval.",
    "البورون غير مقاس: مؤشر البورون غير متاح، وليس صفرًا.":
        "Boron is not measured: the boron indicator is unavailable, not zero.",
    "أيونات ناقصة (تُعامل كغير متاحة لا كصفر):":
        "Missing ions (treated as unavailable, not zero):",
    "غير مقاسة: مؤشرا EC وTDS المقدّر غير متاحين.":
        "not measured: the EC and estimated-TDS indicators are unavailable.",
    "يلزم": "requires",
    "المقام": "denominator",
    "يساوي صفرًا": "equals zero",
    "تصنيفات مقترحة بانتظار اعتماد Djemi، وليست حكمًا نهائيًا على الصلاحية.":
        "Proposed classifications pending Djemi's approval, not a final suitability verdict.",
    "معتمدة 2026-12-24": "approved 2026-12-24",
    # المخططات
    "مخطط USSL — الملوحة والصوديوم": "USSL chart — salinity and sodium",
    "حدود EC ‏0.25/0.75/2.25 dS/m وSAR ‏10/18/26 (معتمدة 2026-12-24)":
        "EC boundaries 0.25/0.75/2.25 dS/m and SAR 10/18/26 (approved 2026-12-24)",
    "مقياس لوغاريتمي": "logarithmic scale",
    "مخطط Wilcox — EC مقابل Na%": "Wilcox chart — EC against Na%",
    "بفئات 20/40/60/80 (معتمدة 2026-12-24)":
        "with classes 20/40/60/80 (approved 2026-12-24)",
    "ممتاز": "Excellent",
    "جيد": "Good",
    "مقبول": "Permissible",
    "مشكوك فيه": "Doubtful",
    "غير مناسب": "Unsuitable",
    "مخطط Doneen (تبسيط معتمد) — التركيز الكلي مقابل PI":
        "Doneen chart (approved simplification) — total concentration against PI",
    "عتبتا PI ‏25/75 فقط؛ ليس مخطط Doneen الأصلي بمنحنياته، والتركيز الكلي للعرض لا للحكم":
        "PI thresholds 25/75 only; this is not the original Doneen chart with its curves, and total concentration is for display, not for the verdict",
    "الفئة III — غير مناسب": "Class III — unsuitable",
    "الفئة II — جيد إلى هامشي": "Class II — good to marginal",
    "الفئة I — مناسب": "Class I — suitable",
    "التركيز الكلي للكاتيونات": "Total cation concentration",
    "قيمة غير متاحة": "value unavailable",
    "خارج نطاق الرسم": "outside the plotting range",
    "قيمة غير صالحة": "invalid value",
    # المقارنة والتحليل والخرائط
    "المقارنة الموسمية والخرائط": "Seasonal comparison and maps",
    "المقارنة الموسمية — كل آبار كل موسم": "Seasonal comparison — all wells of each season",
    "المقارنة الرئيسية على كل آبار كل موسم": "the main comparison over all wells of each season",
    "المقارنة الرئيسية": "the main comparison",
    "المقارنة الموسمية": "Seasonal comparison",
    "مقابل": "versus",
    "أحدث عينة متاحة القيمة لكل بئر في الموسم":
        "the latest sample with an available value for each well in the season",
    "متوسط عينات البئر المتاحة في الموسم": "the mean of the well's available samples in the season",
    "المقارنة الرئيسية على كل آبار كل موسم كما أُخذت عيناتها بما أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار المشتركة فقط. غير المتاح يبقى غير متاح ولا يُعامل كصفر، والبورون غير المقاس «غير متاح — غير مقاس». عمق البيزومتر من سطح الأرض بالمتر: زيادة العمق تعني انخفاض المنسوب.":
        "The main comparison uses all wells of each season as sampled, since it is one region, followed by a supplementary check on the common wells only. Unavailable stays unavailable and is not treated as zero, and unmeasured boron is “Unavailable — not measured”. Piezometric depth is from the ground surface in metres: a greater depth means a lower water level.",
    "غير متاحة: لا مواسم معروفة في البيانات (لا تاريخ أخذ ولا أوراق مواسم). في وضع «كل موسم في ورقة» سمِّ الأوراق مثل «صيف 2026» و«شتاء 2026».":
        "Unavailable: no known seasons in the data (no sampling date and no season sheets). In “one season per sheet” mode, name the sheets like “Summer 2026” and “Winter 2026”.",
    "غير متاحة في هذا الرفع: تحتاج عينات شتوية وصيفية من السنة الموسمية نفسها (شتاء السنة يمتد من تشرين الثاني إلى نيسان التالي).":
        "Unavailable in this upload: it needs winter and summer samples from the same season year (a season year's winter runs from November to the following April).",
    "ملخص كل موسم وأساس المقارنة": "Each season's summary and the comparison basis",
    "المقارنة الرئيسية على كل آبار كل موسم كما أُخذت عيناتها فعلًا، بما أنها منطقة واحدة: متوسط كل موسم على جميع آباره يصف حالة المنطقة كما عُيّنت في ذلك الموسم. والتحقق التكميلي على الآبار المشتركة فقط يصف تغيّر الآبار نفسها. تنبيه: اختلاف مجموعة الآبار وعدد العينات بين الموسمين قد يؤثر في متوسط كل الآبار حتى داخل منطقة واحدة، فلا يُقرأ فرقه وحده دليل تغيّر الآبار نفسها دون مراجعة التحقق التكميلي.":
        "The main comparison uses all wells of each season exactly as sampled, since it is one region: each season's mean over all its wells describes the region's state as sampled in that season. The supplementary check on the common wells only describes the change in the wells themselves. Note: the differing well set and sample counts between seasons may affect the all-wells mean even within one region, so its difference alone should not be read as evidence that the wells themselves changed without reviewing the supplementary check.",
    "الآبار المأخوذة عيناتها": "Wells sampled",
    "الآبار المشتركة بين الموسمين": "Wells common to both seasons",
    "المقارنة الرئيسية — متوسط كل آبار كل موسم: المؤشرات الـ14":
        "Main comparison — mean of all wells of each season: the 14 indicators",
    "متوسط كل موسم على جميع آبار ذلك الموسم التي تتوفر قيمة القياس لها، بقيمة واحدة لكل بئر بعد التجميع المعلن؛ آبار الموسم الواحد داخلة في متوسط موسمها.":
        "Each season's mean is over all wells of that season that have a value for the measurement, with one value per well after the stated aggregation; single-season wells are included in their season's mean.",
    "غير المتاح يبقى غير متاح ولا يُعامل كصفر، والبورون غير المقاس «غير متاح — غير مقاس». نسبة التغير = الفرق ÷ |متوسط كل آبار الموسم الأول| × 100.":
        "Unavailable stays unavailable and is not treated as zero, and unmeasured boron is “Unavailable — not measured”. Percent change = difference ÷ |first season's all-wells mean| × 100.",
    "متوسط كل الآبار": "All-wells mean",
    "الفرق (الثاني − الأول)": "Difference (second − first)",
    "نسبة التغير": "Percent change",
    "أساس المقارنة الرئيسية": "Main-comparison basis",
    "أساس المقارنة": "Comparison basis",
    "البورون غير مقاس: غير متاح — غير مقاس في كل آبار الموسمين، فلا متوسط ولا فرق، ولا يُعامل كصفر.":
        "Boron is not measured: unavailable — not measured in all wells of both seasons, so there is no mean and no difference, and it is not treated as zero.",
    "القياسات الوصفية وعمق البيزومتر — متوسط كل الآبار":
        "Descriptive measurements and piezometric depth — all-wells mean",
    "pH والأكسجين الذائب (mg/L) وعمق الماء من سطح الأرض (بيزومتر، بالمتر) قيم وصفية للمقارنة فقط، بلا عتبات حكم صلاحية، ومتوسطاتها هنا على جميع آبار كل موسم التي تتوفر قيمتها لها. فرق العمق = الثاني − الأول؛ الموجب يعني زاد العمق وانخفض المنسوب.":
        "pH, dissolved oxygen (mg/L) and depth to water from the ground surface (piezometer, in metres) are descriptive values for comparison only, with no suitability verdict thresholds, and their means here are over all wells of each season that have a value. Depth difference = second − first; positive means the depth increased and the water level fell.",
    "القياس الوصفي": "Descriptive measurement",
    "الفرق": "Difference",
    "معنى الفرق": "Meaning of the difference",
    "الحموضة pH (وصفي)": "Acidity pH (descriptive)",
    "الأكسجين الذائب (وصفي)": "Dissolved oxygen (descriptive)",
    "عمق الماء من سطح الأرض (بيزومتر، وصفي)":
        "Depth to water from ground surface (piezometer, descriptive)",
    "زاد متوسط عمق الماء من السطح على كل آبار الموسم، أي انخفض منسوب الماء":
        "The mean depth to water from the surface increased over all wells of the season, i.e. the water level fell",
    "نقص متوسط عمق الماء من السطح على كل آبار الموسم، أي ارتفع منسوب الماء":
        "The mean depth to water from the surface decreased over all wells of the season, i.e. the water level rose",
    "ثبت متوسط عمق الماء من السطح على كل آبار الموسم":
        "The mean depth to water from the surface was unchanged over all wells of the season",
    "نتائجها منفصلة": "their results separately",
    "هذه الآبار أُخذت عيناتها في هذا الموسم فقط، فتُعرض نتائجها كما هي؛ وهي داخلة في متوسط كل آبار موسمها في المقارنة الرئيسية أعلاه، وخارج متوسطات التحقق التكميلي على الآبار المشتركة وفروقه.":
        "These wells were sampled in this season only, so their results are shown as they are; they are included in their season's all-wells mean in the main comparison above, and excluded from the supplementary common-wells check means and differences.",
    "البئر": "Well",
    "العينات": "Samples",
    "عمق البيزومتر (m)": "Piezometric depth (m)",
    "الأكسجين الذائب (mg/L)": "Dissolved oxygen (mg/L)",
    "البورون (mg/L)": "Boron (mg/L)",
    "لا آبار في هذا الموسم وحده.": "No wells in this season alone.",
    "تحقق إضافي: الآبار المشتركة بين الموسمين":
        "Additional check: wells common to both seasons",
    "تحقق تكميلي مزدوج (paired) على الآبار المشتركة بين الموسمين فقط؛ متوسطا الموسمين والفرق لكل قياس على الآبار المشتركة التي تتوفر قيمته لها في الموسمين معًا. آبار الموسم الواحد خارج متوسطات هذا التحقق وفروقه، لكنها داخلة في متوسط موسمها في المقارنة الرئيسية على كل الآبار.":
        "A supplementary paired check on the wells common to both seasons only; both seasons' means and the difference for each measurement are over the common wells that have a value in both seasons. Single-season wells are excluded from this check's means and differences, but included in their season's mean in the main all-wells comparison.",
    "غير المتاح يبقى غير متاح ولا يُعامل كصفر. نسبة التغير = الفرق ÷ |متوسط المشتركة في الموسم الأول| × 100.":
        "Unavailable stays unavailable and is not treated as zero. Percent change = difference ÷ |common-wells mean in the first season| × 100.",
    "متوسطات المؤشرات على الآبار المشتركة": "Indicator means over the common wells",
    "متوسط المشتركة": "Common-wells mean",
    "أساس التحقق التكميلي": "Supplementary-check basis",
    "البورون غير مقاس: غير متاح — غير مقاس في الآبار المشتركة، فلا متوسط مزدوج ولا فرق، ولا يُعامل كصفر.":
        "Boron is not measured: unavailable — not measured in the common wells, so there is no paired mean and no difference, and it is not treated as zero.",
    "القياسات الوصفية وعمق البيزومتر — متوسط المشتركة":
        "Descriptive measurements and piezometric depth — common-wells mean",
    "pH والأكسجين الذائب (mg/L) وعمق الماء من سطح الأرض (بيزومتر، بالمتر) قيم وصفية للمقارنة فقط، بلا عتبات حكم صلاحية، ومتوسطاتها هنا على الآبار المشتركة التي تتوفر قيمتها في الموسمين معًا فقط. فرق العمق = الثاني − الأول؛ الموجب يعني زاد العمق وانخفض المنسوب.":
        "pH, dissolved oxygen (mg/L) and depth to water from the ground surface (piezometer, in metres) are descriptive values for comparison only, with no suitability verdict thresholds, and their means here are over the common wells that have a value in both seasons only. Depth difference = second − first; positive means the depth increased and the water level fell.",
    "زاد عمق الماء من السطح في الآبار المشتركة، أي انخفض منسوب الماء":
        "Depth to water from the surface increased in the common wells, i.e. the water level fell",
    "نقص عمق الماء من السطح في الآبار المشتركة، أي ارتفع منسوب الماء":
        "Depth to water from the surface decreased in the common wells, i.e. the water level rose",
    "الآبار المشتركة بين الموسمين — فروق كل بئر":
        "Wells common to both seasons — difference for each well",
    "وهي وحدها أساس متوسطات هذا التحقق التكميلي وفروقه. الفرق = الثاني − الأول؛ فرق عمق البيزومتر الموجب يعني زاد العمق وانخفض المنسوب. تفاصيل كل قياس لكل بئر في القوائم القابلة للطي أسفل الجدول.":
        "and they alone are the basis of this supplementary check's means and differences. Difference = second − first; a positive piezometric-depth difference means the depth increased and the water level fell. Details of every measurement for each well are in the collapsible lists below the table.",
    "عددها": "Their count is",
    "البئر المشترك": "Common well",
    "فرق EC (dS/m)": "EC difference (dS/m)",
    "فرق SAR": "SAR difference",
    "فرق Na% (%)": "Na% difference (%)",
    "فرق عمق البيزومتر (m)": "Piezometric-depth difference (m)",
    "فرق pH": "pH difference",
    "فرق الأكسجين الذائب (mg/L)": "Dissolved-oxygen difference (mg/L)",
    "كل قياسات": "All measurements of",
    "الموسم الأول": "First season",
    "الموسم الثاني": "Second season",
    "البورون غير مقاس في الموسمين: غير متاح — غير مقاس، ولا يُعامل كصفر.":
        "Boron is not measured in either season: unavailable — not measured, and not treated as zero.",
    "زاد عمق الماء من السطح، أي انخفض منسوب الماء":
        "Depth to water from the surface increased, i.e. the water level fell",
    "نقص عمق الماء من السطح، أي ارتفع منسوب الماء":
        "Depth to water from the surface decreased, i.e. the water level rose",
    "ثبت عمق الماء من السطح": "Depth to water from the surface was unchanged",
    "ترتيب الآبار": "Well ranking",
    "الترتيب عددي فقط (الأعلى أولًا) وليس حكم جودة؛ فالأعلى أسوأ في أغلب المؤشرات لكنه الأفضل في PI. عدد العينات = المستخدمة/الكلية في الموسم، والآبار بلا قيمة متاحة أخيرًا بسببها.":
        "The ranking is numeric only (highest first) and is not a quality verdict; highest is worst for most indicators but best for PI. Sample count = used/total in the season, and wells with no available value come last with their reason.",
    "الترتيب": "Rank",
    "تاريخ أحدث عينة مستخدمة": "Date of latest sample used",
    "التصنيف/الملاحظة": "Classification/note",
    "غير متاح:": "Unavailable:",
    "خريطة الاستيفاء IDW": "IDW interpolation map",
    "لا قيد ملوحة (FAO)": "no salinity restriction (FAO)",
    "قيد طفيف إلى متوسط (FAO)": "slight to moderate restriction (FAO)",
    "قيد شديد (FAO)": "severe restriction (FAO)",
    "لا خريطة:": "No map:",
    "امتداد الآبار": "Well extent",
    "أسّ IDW ‏2، إسقاط متري محلي تقريبي. الدوائر مواقع الآبار وقيمها، والألوان بينها تقديرات استيفاء لا قياسات.":
        "IDW power 2, approximate local metric projection. Circles are well locations and values; the colours between them are interpolation estimates, not measurements.",
    "آبار مستبعدة من الخريطة:": "Wells excluded from the map:",
    "تحذيرات الخريطة:": "Map warnings:",
    "المستخدمة في هذه الخريطة:": "used in this map:",
    "والمستبعدة": "and excluded",
    "بأسبابها أدناه": "with their reasons below",
    "كل خريطة تستخدم آبار موسمها كما أُخذت عيناتها؛ واختلاف مجموعة الآبار وعددها بين الموسمين يؤثر في مقارنة الخريطتين، فلا تُقرأ فروق السطح وحده دليل تغير زمني دون مراجعة التحقق التكميلي على الآبار المشتركة.":
        "Each map uses its season's wells as sampled; the differing well set and count between seasons affect comparison of the two maps, so surface differences alone should not be read as evidence of temporal change without reviewing the supplementary common-wells check.",
    "قيم IDW تقديرات بين الآبار لا قياسات، وتضعف خارج مضلّع الآبار ومع قلة عددها؛ راجع قيم الآبار نفسها قبل أي قرار.":
        "IDW values are estimates between wells, not measurements, and weaken outside the well polygon and with few wells; review the well values themselves before any decision.",
    "عُرضت خرائط أحدث أربعة مواسم فقط؛ بقية المواسم في جداول النتائج المنزلة.":
        "Maps for the four most recent seasons only are shown; the remaining seasons are in the downloaded results tables.",
    "تعذّر قسم المقارنات والخرائط:": "The comparisons and maps section could not be produced:",
    # مطابقة الترويسات وأسماء الحقول
    "اسم العينة كما في الصف": "Sample name as in the row",
    "رمز العينة": "Sample code",
    "اسم البئر": "Well name",
    "رمز البئر": "Well code",
    "رمز المنطقة": "Region code",
    "اسم المنطقة": "Region name",
    "خط العرض WGS84 (درجات عشرية)": "Latitude WGS84 (decimal degrees)",
    "خط الطول WGS84 (درجات عشرية)": "Longitude WGS84 (decimal degrees)",
    "إحداثيات البئر (زوج)": "Well coordinates (pair)",
    "إحداثي X الإسقاطي": "Projected X coordinate",
    "إحداثي Y الإسقاطي": "Projected Y coordinate",
    "نظام الإحداثيات الإسقاطي": "Projected coordinate system",
    "تاريخ أخذ العينة": "Sampling date",
    "تاريخ التحليل": "Analysis date",
    "الموسم (نص)": "Season (text)",
    "سنة الموسم": "Season year",
    "المختبر": "Laboratory",
    "رقم تقرير المختبر": "Laboratory report number",
    "ملاحظات": "Notes",
    "الوحدة من الترويسة نفسها:": "unit from the header itself:",
    "بلا وحدة": "unitless",
    "الوحدة الافتراضية المختارة عند الرفع": "default unit chosen at upload",
    "الكالسيوم Ca": "Calcium Ca",
    "المغنيسيوم Mg": "Magnesium Mg",
    "الصوديوم Na": "Sodium Na",
    "البوتاسيوم K": "Potassium K",
    "الكربونات CO3": "Carbonate CO3",
    "البيكربونات HCO3": "Bicarbonate HCO3",
    "الكلوريد Cl": "Chloride Cl",
    "الكبريتات SO4": "Sulfate SO4",
    "عمق الماء من سطح الأرض (بيزومتر)": "Depth to water from ground surface (piezometer)",
    # ملخص الاستيراد
    "نجح الاستيراد: أُدخلت": "Import succeeded: imported",
    "عينة وحُفظت تقييماتها ونتائج مؤشراتها الـ14.":
        "samples and stored their assessments and 14-indicator results.",
    "جديدة": "new",
    "محدّثة": "updated",
    "المختبرات:": "Laboratories:",
    "إصدار المنهجية المرتبط بالنتائج:": "Methodology version linked to the results:",
    "مؤشرات غير متاحة:": "Unavailable indicators:",
    "مطابقة أعمدة الملف:": "File column mapping:",
    "في": "in",
    # أخطاء الرفع والاستيراد الشائعة
    "صيغة الملف غير مدعومة؛ ارفع ملف Excel بصيغة .xlsx أو ملف .csv بأعمدة قالب الاستيراد.":
        "Unsupported file format; upload an Excel .xlsx file or a .csv file with the import-template columns.",
    "الملف المرفوع لا يبدو مصنّف Excel (.xlsx) صالحًا؛ تأكد من الصيغة ثم أعد الرفع.":
        "The uploaded file does not look like a valid Excel (.xlsx) workbook; check the format and upload again.",
    "ترميز ملف CSV ليس UTF-8؛ احفظه بترميز UTF-8 ثم أعد الرفع، أو ارفع ملف Excel (.xlsx) مباشرة.":
        "The CSV file encoding is not UTF-8; save it as UTF-8 and upload again, or upload an Excel (.xlsx) file directly.",
    "ملف CSV فارغ أو بلا صف عناوين.": "The CSV file is empty or has no header row.",
    "لا توجد صفوف بيانات في ملف CSV.": "There are no data rows in the CSV file.",
    "عدد القيم أكبر من عدد الأعمدة.": "the number of values exceeds the number of columns.",
    "خيار نفاذية تربة غير صالح.": "Invalid soil-permeability option.",
    "خيار وضع الأوراق غير صالح.": "Invalid sheet-mode option.",
    "وحدة العناصر الكبرى الافتراضية غير صالحة.":
        "Invalid default major-elements unit.",
    "وحدة الناقلية الافتراضية غير صالحة.":
        "Invalid default electrical-conductivity unit.",
    "سنة المواسم الافتراضية غير صالحة.": "Invalid default season year.",
    "وضع «كل موسم في ورقة» خاص بملفات Excel (.xlsx)؛ ملف CSV ورقة واحدة.":
        "“One season per sheet” mode is for Excel (.xlsx) files; a CSV file is a single sheet.",
    "لم تُنتج أي نتائج من الملف المرفوع.": "No results were produced from the uploaded file.",
    "طلب الرفع غير صالح: لا حدّ multipart في الطلب.":
        "Invalid upload request: no multipart boundary in the request.",
    "طلب الرفع غير صالح: حدّ multipart غير مقبول.":
        "Invalid upload request: unacceptable multipart boundary.",
    "طلب الرفع فارغ؛ اختر ملفًا ثم أعد المحاولة.":
        "The upload request is empty; choose a file and try again.",
    "حجم الملف": "File size",
    "يتجاوز الحد": "exceeds the limit of",
    "الصف": "Row",
    "العمود": "column",
    "الورقة «": "Sheet “",
    "قيمة غير رقمية": "non-numeric value",
    "قيمة سالبة غير مقبولة": "negative value not accepted",
    "حقل مطلوب فارغ": "required field is empty",
    "تاريخ غير صالح": "invalid date",
    "وحدة غير معروفة": "unknown unit",
    "تكرار": "duplicate",
    # PDF
    "لا محول PDF متاح في هذه البيئة": "No PDF converter is available in this environment",
    "تعذّر توليد PDF": "PDF generation failed",
    "عينة صالحة للاستيراد. لم يُدخل أي شيء.":
        "valid samples for import. Nothing was imported.",
    "التحقق ناجح": "Validation succeeded",
    "رُفض الاستيراد:": "Import rejected:",
    "لم يُدخل أي شيء (الاستيراد ذري: الكل أو لا شيء).":
        "Nothing was imported (the import is atomic: all or nothing).",
    "نجح الاستيراد: أُدخلت": "Import succeeded: imported",
    "عينة وحُفظت تقييماتها ونتائج مؤشراتها الـ14.":
        "samples and saved their assessments and 14 indicator results.",
    "إصدار المنهجية المرتبط بالنتائج:": "Methodology version linked to the results:",
    "الوحدة من عمود الوحدة في الملف": "Unit from the unit column in the file",
    "الوحدة من الترويسة نفسها:": "Unit from the header itself:",
    "وحدة افتراضية مختارة:": "Chosen default unit:",
    "وحدة افتراضية:": "Default unit:",
    "بلا وحدة": "No unit",
    "عمق الماء من سطح الأرض بالمتر (افتراضي مؤكد)":
        "Depth to water from the ground surface in metres (confirmed default)",
    "عمود غير معروف — يُتجاهل": "Unknown column — ignored",
    "عمود بلا ترويسة — يُتجاهل": "Column without a header — ignored",
    "اسم العينة كما في الصف": "Sample name as in the row",
    "اسم المنطقة": "Region name",
    "اسم البئر": "Well name",
    "رمز المنطقة": "Region code",
    "رمز البئر": "Well code",
    "رمز العينة": "Sample code",
    "خط العرض WGS84 (درجات عشرية)": "Latitude WGS84 (decimal degrees)",
    "خط الطول WGS84 (درجات عشرية)": "Longitude WGS84 (decimal degrees)",
    "الإحداثي X الإسقاطي (كما ورد)": "Projected X coordinate (as supplied)",
    "الإحداثي Y الإسقاطي (كما ورد)": "Projected Y coordinate (as supplied)",
    "الإحداثيات في عمود واحد": "Coordinates in a single column",
    "نظام الإحداثيات / الإسقاط": "Coordinate system / projection",
    "دقة الإحداثيات (m)": "Coordinate accuracy (m)",
    "تاريخ أخذ العينة": "Sampling date",
    "سنة الموسم": "Season year",
    "تاريخ التحليل": "Analysis date",
    "توليد PDF غير متاح في بيئة الاستضافة الحالية (لا محول PDF مثبّتًا). نزّل التقرير HTML وافتحه في المتصفح ثم اطبعه أو احفظه PDF من نافذة الطباعة (Ctrl+P).":
        "PDF generation is unavailable in the current hosting environment (no PDF converter installed). Download the HTML report, open it in the browser, then print it or save it as PDF from the print dialog (Ctrl+P).",
    "فشل محول PDF في توليد الملف": "The PDF converter failed to generate the file",
    "نزّل التقرير HTML واطبعه من المتصفح بديلًا.":
        "Download the HTML report and print it from the browser instead.",
    "نزّل التقرير HTML واطبعه من المتصفح.":
        "Download the HTML report and print it from the browser.",
    "ناتج محول PDF غير صالح؛": "The PDF converter output is invalid;",
    "تعذّر تشغيل محول PDF:": "Could not run the PDF converter:",
    "جرّب ملفًا أصغر أو أعد المحاولة.": "Try a smaller file or retry.",
    "التصنيفات وفق التعريفات المعتمدة من Djemi بتاريخ 2026-12-24، لكل مؤشر على حدة لا حكم إجمالي بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة. قيم الخريطة تقديرات استيفاء IDW بين الآبار، لا قياسات، وتضعف خارج مضلّع الآبار ومع قلة عددها.":
        "The classifications follow the definitions approved by Djemi on 2026-12-24, per indicator and not as an overall suitability verdict, because actual suitability depends on the crop, soil and management. Map values are IDW interpolation estimates between wells, not measurements, and weaken outside the well polygon and with few wells.",
    "موضوع المقارنة:": "Comparison subject:",
    "الموسمان:": "The two seasons:",
    "شتاء السنة يمتد من تشرين الثاني إلى نيسان التالي":
        "the winter of the year runs from November to the following April",
    "التجميع:": "Aggregation:",
    "مؤشر الترتيب والخريطة:": "Ranking and map indicator:",
    "الإسقاط:": "Projection:",
    "محلي متري تقريبي حول مركز الآبار (equirectangular)، لا مسافات بالدرجات؛ يصلح للامتدادات المحلية ويُرفض فوق 500 كم.":
        "Approximate local metric projection around the wells' centre (equirectangular), not distances in degrees; suitable for local extents and refused above 500 km.",
    "المقارنة الموسمية — كل آبار كل موسم":
        "Seasonal comparison — all wells of each season",
    "ترتيب آبار المنطقة —": "Ranking of the region's wells —",
    "خريطة الاستيفاء IDW —": "IDW interpolation map —",
    "آبار مستبعدة من الخريطة:": "Wells excluded from the map:",
    "تحذيرات الخريطة والاستيفاء:": "Map and interpolation warnings:",
    "لا خريطة:": "No map:",
    "لم تُرسم الخريطة:": "The map was not drawn:",
    "حدود يجب معرفتها قبل استخدام الخريطة ببيانات حقيقية":
        "Limits to know before using the map with real data",
    "IDW يفترض أن التشابه يتناقص مع المسافة فقط؛ يتجاهل الجيولوجيا والحواجز واتجاه الجريان وعمق الآبار واختلاف طبقات المياه.":
        "IDW assumes similarity decreases with distance only; it ignores geology, barriers, flow direction, well depth and differing water layers.",
    "لا تُرسم الخريطة بأقل من 3 آبار ذات إحداثيات وقيمة متاحة، وبأقل من 5 آبار يكون السطح تقريبيًا جدًا. الهامش حول الآبار استقراء.":
        "The map is not drawn with fewer than 3 wells with coordinates and an available value, and with fewer than 5 wells the surface is very approximate. The margin around the wells is extrapolation.",
    "دقة الإحداثيات وحداثة العينات وتجانس المختبرات والمواسم شروط ضمنية؛ عينة قديمة أو موقع غير دقيق يشوّهان السطح دون أن يظهر ذلك.":
        "Coordinate accuracy, sample recency and consistency of laboratories and seasons are implicit conditions; an old sample or inaccurate location distort the surface without showing it.",
    "قيمة البئر الواحدة في الخريطة بحسب التجميع المعلن أعلاه (أحدث عينة/متوسط)؛ تغيير التجميع يغيّر الخريطة.":
        "Each well's map value follows the aggregation declared above (latest sample/mean); changing the aggregation changes the map.",
    "ألوان الفئات حدود تصنيف المؤشر المعتمدة، لكن الخلية الملونة تقدير مستوفى قد يعبر حدًا بسبب بئر واحد متطرف؛ راجع قيم الآبار نفسها في جدول الترتيب قبل أي قرار.":
        "The class colours are the approved indicator classification limits, but a coloured cell is an interpolated estimate that may cross a limit because of one extreme well; check the wells' own values in the ranking table before any decision.",
    "منطقة اصطناعية شمالية (تجريبية)": "Synthetic northern region (experimental)",
    "منطقة اصطناعية جنوبية (تجريبية)": "Synthetic southern region (experimental)",
    "بئر اصطناعي": "Synthetic well",
    "↑ شمال": "↑ North",
    "قيم IDW تقديرات بين الآبار لا قياسات؛ والهامش حول الآبار وخارج مضلّعها استقراء أضعف. الاستيفاء يتجاهل الجيولوجيا والحواجز واتجاه الجريان وعمق الآبار.":
        "IDW values are estimates between wells, not measurements; the margin around the wells outside their polygon is weaker extrapolation. Interpolation ignores geology, barriers, flow direction and well depth.",
    "لا بئر مشترك تتوفر له قيمة هذا القياس في الموسمين معًا، فلا متوسط مزدوج ولا فرق.":
        "No common well has a value for this measurement in both seasons, so there is no paired mean and no difference.",
    "التصنيفات وفق التعريفات المعتمدة من Djemi بتاريخ 2026-12-24، وهي قيود على الاستخدام لكل مؤشر على حدة، لا حكم إجمالي بالصلاحية؛ فالصلاحية الفعلية تعتمد على المحصول والتربة والإدارة (الغسل والصرف وطريقة الري).":
        "The classifications follow the definitions approved by Djemi on 2026-12-24; they are per-indicator use restrictions, not an overall suitability verdict, because actual suitability depends on the crop, soil and management (leaching, drainage and irrigation method).",
    "مياه جيدة متوازنة": "Good, balanced water",
    "عينة التحقق اليدوي في README": "Manual-check sample in the README",
    "مياه مالحة": "Saline water",
    "مياه صودية قلوية RSC مرتفع": "Sodic alkaline water, high RSC",
    "CO3 غير مقاس وحدّا EC والبورون": "CO3 not measured; EC and boron boundaries",
    "حدّا الكلوريد وTDS": "Chloride and TDS boundaries",
    "مغنيسيوم مرتفع MH": "High magnesium, MH",
    "بورون مرتفع": "High boron",
    "كبريتات مرتفعة نسبيًا": "Relatively high sulfate",
    "صودية شديدة SAR مرتفع": "Severely sodic, high SAR",
    "مياه مخففة جدًا خطر نفاذية": "Very dilute water, infiltration hazard",
    "بالصيغة 100×(كاتيونات−أنيونات)/(كاتيونات+أنيونات).":
        "using 100×(cations−anions)/(cations+anions).",
    "الاتزان الأيوني: غير محسوب —": "Ionic balance: not calculated —",
    "لم تُرسم (تُبلَّغ ولا تُقرَّب إلى الحافة):":
        "Not plotted (reported, not clamped to the edge):",
    "قيمة غير رقمية": "non-numeric value",
    "قيمة سالبة": "negative value",
    "EC صفر لا يُرسم على مقياس لوغاريتمي":
        "EC of zero is not plotted on a logarithmic scale",
    "خارج نطاق المحور الأفقي": "outside the horizontal-axis range",
    "خارج نطاق المحور العمودي": "outside the vertical-axis range",
    "تقرير نموذجي — تقييم جودة مياه الري":
        "Prototype report — irrigation water quality assessment",
    "هذا نموذج أولي (prototype) بعينات اصطناعية، غير مدمج في منتج Djemi، ولا يحتوي بيانات آبار حقيقية.":
        "This is a prototype with synthetic samples, not integrated into Djemi's product, and contains no real well data.",
    "مخطط Doneen هنا بالتبسيط المعتمد (عتبتا PI ‏25/75)، لا بالمخطط الأصلي بمنحنياته؛ والتركيز الكلي للكاتيونات محور عرض فقط لا يدخل في الحكم. قيم PI فوق 100% ممكنة في المياه القلوية. النقاط غير المتاحة أو خارج نطاق الرسم لا تُرسم ولا تُقرَّب إلى الحافة، بل تُذكر تحت كل مخطط.":
        "The Doneen chart here uses the approved simplification (PI thresholds 25/75), not the original chart with its curves; total cation concentration is a display axis only and does not enter the verdict. PI values above 100% are possible in alkaline waters. Unavailable or out-of-range points are not plotted or clamped to the edge, but are listed under each chart.",
    "نتائج العينات": "Sample results",
    "إبراز الصفوف:": "Row highlighting:",
    "لا قيد/مناسب": "No restriction / suitable",
    "قيد أو حدّي أو هامشي": "Restriction, borderline or marginal",
    "متجاوز للحدود/غير مناسب": "Exceeds limits / unsuitable",
    "والكبريتات بلا عتبة صلاحية في FAO، فيُعرض نطاقها المعتاد فقط.":
        "and sulfate has no FAO suitability threshold, so only its usual range is shown.",
    "مقارنات وخرائط — جودة مياه الري": "Comparisons and maps — irrigation water quality",
    "تنبيه: هذه الصفحة نموذج ببيانات آبار اصطناعية مولّدة للتجربة، غير مدمج في منتج Djemi، ولا يحتوي أي قياسات حقيقية.":
        "Note: this page is a prototype with synthetic well data generated for testing, not integrated into Djemi's product, and contains no real measurements.",
    "نموذج أولي غير مدمج في منتج Djemi.": "A prototype not integrated into Djemi's product.",
    "أحد الموسمين غير متاح، فلا فرق ولا نسبة تغير.":
        "One of the seasons is unavailable, so there is no difference and no percent change.",
    "قيمة الموسم الأول صفر، فنسبة التغير غير معرّفة.":
        "The first season's value is zero, so percent change is undefined.",
    "قياس وصفي — لا عتبة حكم": "Descriptive measurement — no verdict threshold",
    "كل الآبار": "All wells",
    "لا عينات في هذا الموسم": "No samples in this season",
    "المؤشر غير متاح في عينات هذا الموسم":
        "The indicator is unavailable in this season's samples",
    "إحداثيات غير متاحة": "Coordinates unavailable",
    "إحداثيات إسقاطية X/Y فقط": "Projected X/Y coordinates only",
    "خريطة IDW تحتاج معرفة نظام الإسقاط لتحويلها إلى درجات، فلا تُرسم مضللة":
        "the IDW map needs the projection system to convert them to degrees, so it is not drawn misleadingly",
    "سطح الاستيفاء تقريبي جدًا ويجب قراءته بحذر شديد.":
        "the interpolation surface is very approximate and must be read with great caution.",
    "لم يتغير متوسط عمق الماء من السطح في الآبار المشتركة":
        "The mean depth to water from the surface did not change in the common wells",
    "عومل غياب CO3 كصفر بناءً على خيار صريح من المستخدم.":
        "Missing CO3 was treated as zero based on an explicit user option.",
    "تعذّر حساب": "could not calculate",
    "مقدّر تقريبيًا: TDS ≈ EC×640 عند EC<5، وEC×800 عند EC≥5.":
        "Approximate estimate: TDS ≈ EC×640 when EC<5, and EC×800 when EC≥5.",
    "لا يُحسب الاتزان مع أيونات رئيسية ناقصة:":
        "Balance is not calculated with missing major ions:",
    "SAR فوق 40: خارج جدول FAO للنفاذية":
        "SAR above 40: outside the FAO infiltration table",
    "غير مقاس.": "not measured.",
    "البورون غير مقاس؛ لا يُعامل كصفر.": "Boron is not measured; it is not treated as zero.",
    "لا يُعامل كصفر": "is not treated as zero",
    "غياب CO3 لا يُعامل كصفر إلا بخيار صريح":
        "missing CO3 is not treated as zero except by explicit option",
    "يجب أن تكون low أو medium أو high": "must be low, medium or high",
    "JSON يجب أن يكون كائن عينة أو قائمة كائنات.":
        "JSON must be a sample object or a list of objects.",
    "المدخل يجب أن يكون ملف .json أو .csv": "Input must be a .json or .csv file",
}

# أنماط بأرقام/أسماء مضمّنة: (regex عربي، قالب إنجليزي)
PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(\d+) عينة من (\d+) بئرًا"), r"\1 samples from \2 wells"),
    (re.compile(r"الورقة «(.+?)» \((.+?)\): (\d+) عينة\."),
     r"Sheet “\1” (\2): \3 samples."),
    (re.compile(r"مؤشرات غير متاحة: (\w+) في (\d+) عينة\."),
     r"Unavailable indicators: \1 in \2 samples."),
    (re.compile(r"المناطق: (\d+) جديدة، (\d+) محدّثة؛ الآبار: (\d+) جديدة، (\d+) محدّثة؛ المختبرات: (\d+) جديدة، (\d+) محدّثة\."),
     r"Regions: \1 new, \2 updated; wells: \3 new, \4 updated; laboratories: \5 new, \6 updated."),
    (re.compile(r"(\d+) بئرًا في الأول \((\d+) عينة مستخدمة من (\d+)\)، (\d+) بئرًا في الثاني \((\d+) عينة مستخدمة من (\d+)\)"),
     r"\1 wells in the first (\2 samples used of \3), \4 wells in the second (\5 samples used of \6)"),
    (re.compile(r"(\d+) بئرًا في الأول، (\d+) بئرًا في الثاني"),
     r"\1 wells in the first, \2 wells in the second"),
    (re.compile(r"(\d+) بئر مشترك \((\d+) عينة في الأول، (\d+) في الثاني\)"),
     r"\1 common wells (\2 samples in the first, \3 in the second)"),
    (re.compile(r"(\d+) بئر مشترك"), r"\1 common wells"),
    (re.compile(r"آبار ([^؛:]+?) فقط: (\d+)"), r"Wells in \1 only: \2"),
    (re.compile(r"آبار ([^؛:]+?) المستخدمة في هذه الخريطة: (\d+) بئرًا"),
     r"Wells of \1 used in this map: \2 wells"),
    (re.compile(r"والمستبعدة (\d+)"), r"and \1 excluded"),
    (re.compile(r"عدد آبار الخريطة (\d+) فقط؛ الاستيفاء المكاني يحتاج (\d+) آبار على الأقل ولا يُرسم دونها\."),
     r"Only \1 map wells; spatial interpolation needs at least \2 wells and is not drawn below that."),
    (re.compile(r"الاستيفاء يحتاج (\d+) آبار على الأقل، والمتاح (\d+)\."),
     r"Interpolation needs at least \1 wells; \2 available."),
    (re.compile(r"عددها (\d+) بئرًا"), r"their count is \1 wells"),
    (re.compile(r"عينات ([^؛:]+? \d{4})"), r"Samples of \1"),
    (re.compile(r"آبار ([^؛:]+? \d{4}) فقط \((\d+)\)"), r"Wells of \1 only (\2)"),
    (re.compile(r"حجم الملف ([\d.]+) ميغابايت يتجاوز الحد (\d+) ميغابايت\."),
     r"File size \1 MB exceeds the limit of \2 MB."),
    (re.compile(r"أعمدة القالب كلها \((\d+) عمودًا\)"), r"All template columns (\1 columns)"),
    (re.compile(r"امتداد الآبار ([\d.]+) × ([\d.]+) كم، شبكة (\d+)×(\d+)، أسّ IDW[^0-9]*([\d.]+)\. الدوائر البيضاء مواقع الآبار وقيمها المقاسة/المجمّعة، والألوان بينها تقديرات استيفاء لا قياسات\."),
     r"Well extent \1 × \2 km, grid \3×\4, IDW power \5. The white circles are the well locations and their measured/aggregated values; the colours between them are interpolation estimates, not measurements."),
    (re.compile(r"استُبعد (\d+) بئرًا من الخريطة \(انظر الأسباب\)؛ الخريطة لا تمثلها\."),
     r"\1 well(s) excluded from the map (see reasons); the map does not represent them."),
    (re.compile(r"حجم التقرير أكبر من حد توليد PDF \((\d+) ميغابايت\)؛"),
     r"The report is larger than the PDF generation limit (\1 MB);"),
    (re.compile(r"حجم PDF الناتج يتجاوز الحد المسموح \((\d+) ميغابايت\)؛"),
     r"The generated PDF exceeds the allowed limit (\1 MB);"),
    (re.compile(r"تجاوز توليد PDF المهلة \((\d+) ثانية\) فأُوقف؛"),
     r"PDF generation exceeded the timeout (\1 seconds) and was stopped;"),
    (re.compile(r"عدد آبار الخريطة (\d+) فقط؛ سطح الاستيفاء تقريبي جدًا ويجب قراءته بحذر شديد\."),
     r"Only \1 map wells; the interpolation surface is very approximate and must be read with great caution."),
]

# كلمات مفردة احتياطية لما تبقى من نصوص مولّدة
WORDS: dict[str, str] = {
    "عينة": "sample", "الموسمين": "the two seasons", "ليست": "are not", "ليس": "is not", "عينات": "samples", "بئر": "well", "بئرًا": "wells",
    "آبار": "wells", "الآبار": "the wells", "موسم": "season",
    "الموسم": "the season", "مواسم": "seasons", "المواسم": "the seasons",
    "موسمية": "seasonal", "الموسمية": "seasonal", "منطقة": "region",
    "المنطقة": "the region", "مناطق": "regions", "ورقة": "sheet",
    "أوراق": "sheets", "ملف": "file", "الملف": "the file",
    "قيمة": "value", "القيمة": "the value", "قيم": "values",
    "متوسط": "mean", "المتوسط": "the mean", "فرق": "difference",
    "الفرق": "the difference", "عدد": "count", "غير": "not",
    "متاح": "available", "متاحة": "available", "مقاس": "measured",
    "ماء": "water", "الماء": "water", "مياه": "water",
    "جودة": "quality", "ري": "irrigation", "الري": "irrigation",
    "مؤشر": "indicator", "مؤشرات": "indicators", "تصنيف": "classification",
    "خريطة": "map", "خرائط": "maps", "مخطط": "chart",
    "مخططات": "charts", "تقرير": "report", "التقرير": "the report",
    "نتائج": "results", "النتائج": "the results", "تحذير": "warning",
    "تحذيرات": "warnings", "ملاحظة": "note", "أول": "first",
    "ثاني": "second", "الأول": "the first", "الثاني": "the second",
    "كل": "all", "في": "in", "من": "from", "إلى": "to",
    "على": "on", "عن": "about", "مع": "with", "دون": "without",
    "بعد": "after", "قبل": "before", "عند": "when", "لدى": "at",
    "هي": "is", "هو": "is", "لا": "no", "لم": "not", "لن": "will not",
    "قد": "may", "يجب": "must", "يمكن": "can", "أي": "any",
    "هذا": "this", "هذه": "this", "ذلك": "that", "بين": "between",
    "داخل": "inside", "خارج": "outside", "أعلى": "highest",
    "أقل": "least", "أكثر": "more", "نفس": "same", "نفسه": "itself",
    "واحدة": "one", "واحد": "one", "جديدة": "new", "قديمة": "old",
    "صالح": "valid", "غير صالح": "invalid", "مطلوب": "required",
    "فارغ": "empty", "فارغة": "empty", "مكرر": "duplicate",
    "خطأ": "error", "أخطاء": "errors", "سبب": "reason",
    "أسباب": "reasons", "وحدة": "unit", "وحدات": "units",
    "تاريخ": "date", "اسم": "name", "أسماء": "names",
    "عمود": "column", "أعمدة": "columns", "صف": "row",
    "صفوف": "rows", "جدول": "table", "قائمة": "list",
    "قوائم": "lists", "ملخص": "summary", "تفاصيل": "details",
    "مفصل": "detailed", "كامل": "complete", "جزئي": "partial",
    "حساب": "calculation", "حسابات": "calculations",
    "منهجية": "methodology", "معتمد": "approved", "معتمدة": "approved",
    "افتراضي": "default", "افتراضية": "default", "مختار": "chosen",
    "مستخدمة": "used", "مستخدم": "used", "متوفرة": "available",
    "مشتركة": "common", "المشتركة": "the common", "خاصة": "specific",
    "رئيسية": "main", "تكميلي": "supplementary", "إضافي": "additional",
    "وصفية": "descriptive", "وصفي": "descriptive", "فيزيائية": "physical",
    "كيميائية": "chemical", "عناصر": "elements", "كبرى": "major",
    "تربة": "soil", "نفاذية": "permeability", "ملوحة": "salinity",
    "صوديوم": "sodium", "مغنيسيوم": "magnesium", "كالسيوم": "calcium",
    "بوتاسيوم": "potassium", "كلوريد": "chloride", "كبريتات": "sulfate",
    "بيكربونات": "bicarbonate", "كربونات": "carbonate", "بورون": "boron",
    "أكسجين": "oxygen", "ذائب": "dissolved", "حموضة": "acidity",
    "ناقلية": "conductivity", "كهربائية": "electrical",
    "عمق": "depth", "منسوب": "level", "سطح": "surface",
    "أرض": "ground", "بيزومتر": "piezometer", "متر": "metre",
    "بالمتر": "in metres", "إحداثيات": "coordinates",
    "خط": "line", "طول": "longitude", "عرض": "latitude",
    "درجات": "degrees", "عشرية": "decimal", "نظام": "system",
    "إسقاط": "projection", "استيفاء": "interpolation",
    "تقديرات": "estimates", "قياسات": "measurements",
    "مختبر": "laboratory", "مختبرات": "laboratories",
    "رفع": "upload", "تنزيل": "download", "تحميل": "download",
    "قالب": "template", "استيراد": "import", "تصدير": "export",
    "صفحة": "page", "رابط": "link", "روابط": "links",
    "خادم": "server", "استضافة": "hosting", "بيئة": "environment",
    "مستخدم": "user", "مستخدمين": "users", "مصادقة": "authentication",
    "حدود": "limits", "حد": "limit", "حجم": "size",
    "وقت": "time", "دقيقة": "minutes", "يوم": "day", "سنة": "year",
    "أحدث": "latest", "أقدم": "oldest", "حالي": "current",
    "سابق": "previous", "تالي": "next", "أخير": "last",
    "أخيرًا": "last", "أولًا": "first", "ثم": "then", "أو": "or",
    "و": "and", "لكن": "but", "إذ": "since", "لأن": "because",
    "حتى": "until", "متى": "when", "إن": "if", "إذا": "if",
    "كما": "as", "كذلك": "also", "أيضًا": "also", "فقط": "only",
    "حسب": "according to", "وفق": "according to", "عبر": "via",
    "ضد": "against", "نحو": "towards", "لدى": "at",
    "يظهر": "appears", "تظهر": "appears", "يعرض": "shows",
    "تُعرض": "are shown", "يُعرض": "is shown", "يحوي": "contains",
    "تحوي": "contains", "يشمل": "includes", "تشمل": "includes",
    "يُحفظ": "is stored", "تُحفظ": "are stored", "يحفظ": "stores",
    "يُستخدم": "is used", "تُستخدم": "is used", "يستخدم": "uses",
    "يُعامل": "is treated", "تُعامل": "is treated",
    "يُرفض": "is rejected", "تُرفض": "is rejected",
    "يُقبل": "is accepted", "تُقبل": "is accepted",
    "يُشتق": "is derived", "يُخمَّن": "is guessed",
    "يُدخل": "is imported", "يُنتج": "produces", "تُنتج": "produces",
    "يُولَّد": "is generated", "تُولَّد": "is generated",
    "تعذّر": "could not be done", "تعذّرت": "could not be done",
    "نجح": "succeeded", "اكتمل": "completed", "بدأ": "started",
    "زيادة": "increase", "انخفاض": "decrease", "ارتفاع": "rise",
    "زاد": "increased", "نقص": "decreased", "ثبت": "was unchanged",
    "يعني": "means", "تعني": "means", "أي": "i.e.",
    "مثال": "example", "توضيحي": "illustrative", "حقيقية": "real",
    "بيانات": "data", "البيانات": "the data", "قاموس": "dictionary",
    "تعليمات": "instructions", "مطابقة": "mapping", "حقل": "field",
    "حقول": "fields", "ترويسة": "header", "ترويسات": "headers",
    "رمز": "code", "رقم": "number", "أرقام": "numbers",
    "نسبة": "ratio", "نسب": "ratios", "مجموع": "sum",
    "مجموعة": "group", "مجموعات": "groups", "فئة": "class",
    "فئات": "classes", "عتبة": "threshold", "عتبات": "thresholds",
    "قيد": "restriction", "قيود": "restrictions", "حكم": "verdict",
    "صلاحية": "suitability", "استخدام": "use", "محصول": "crop",
    "إدارة": "management", "غسل": "leaching", "صرف": "drainage",
    "طريقة": "method", "سطحي": "surface", "رش": "sprinkler",
    "سمية": "toxicity", "خطر": "hazard", "مناسب": "suitable",
    "غير مناسب": "unsuitable", "جيد": "good", "ممتاز": "excellent",
    "مقبول": "permissible", "مشكوك": "doubtful", "هامشي": "marginal",
    "حدّي": "borderline", "آمن": "safe", "ضار": "harmful",
    "شديد": "severe", "طفيف": "slight", "متوسط": "moderate",
    "معتاد": "usual", "معتادة": "usual", "نطاق": "range",
    "ضمن": "within", "فوق": "above", "تحت": "below",
    "أمام": "before", "خلف": "behind", "حول": "around",
    "عندها": "then", "لذلك": "therefore", "بهذا": "thus",
    "هنا": "here", "هناك": "there", "الآن": "now",
    "دائمًا": "always", "أبدًا": "never", "غالبًا": "often",
    "صراحة": "explicitly", "صريح": "explicit", "واضح": "clear",
    "واضحة": "clear", "دقيق": "accurate", "صحيح": "correct",
    "خاطئ": "wrong", "مختلف": "different", "مختلفة": "different",
    "اختلاف": "difference", "متطابقة": "identical",
    "مكررة": "duplicate", "فريدة": "unique", "متميزة": "distinct",
    "قريبة": "close", "بعيدة": "far", "واسع": "wide",
    "ضيق": "narrow", "كبير": "large", "صغير": "small",
    "طويل": "long", "قصير": "short", "عالي": "high",
    "منخفض": "low", "متوسط": "medium", "ثابت": "fixed",
    "متغير": "variable", "مؤقت": "temporary", "مؤقتة": "temporary",
    "دائم": "permanent", "دائمة": "permanent", "عام": "general",
    "خاص": "specific", "اختياري": "optional", "إلزامي": "required",
    "مطلوب": "required", "متاح": "available", "ممكن": "possible",
    "مستحيل": "impossible", "لازم": "necessary", "ضروري": "necessary",
}

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_PHRASES_SORTED = sorted(PHRASES.items(), key=lambda kv: -len(kv[0]))
_WORDS_SORTED = sorted(WORDS.items(), key=lambda kv: -len(kv[0]))


def has_arabic(text: str) -> bool:
    return bool(_ARABIC_RE.search(text or ""))


def translate_text(text: Optional[str], lang: str = "en") -> str:
    """يترجم نصًا عربيًا مولّدًا إلى الإنجليزية؛ العربية تعيد النص كما هو."""
    if text is None:
        return ""
    if normalize_lang(lang) != "en":
        return str(text)
    out = re.sub(r"\s+", " ", str(text)).strip()
    if not has_arabic(out):
        return out
    for pattern, replacement in PATTERNS:
        out = pattern.sub(replacement, out)
    for arabic, english in _PHRASES_SORTED:
        if arabic not in out:
            continue
        if len(arabic) < 25:
            out = re.sub(
                r"(?<![\u0621-\u064A\u066E-\u06D3])" + re.escape(arabic)
                + r"(?![\u0621-\u064A\u066E-\u06D3])",
                lambda _m, e=english: e, out)
        else:
            out = out.replace(arabic, english)
    # أسماء المواسم داخل أسماء الأوراق/العينات المولّدة
    for _ar, _en in (("صيفي", "Summer"), ("شتوي", "Winter"),
                     ("صيف", "Summer"), ("شتاء", "Winter")):
        out = re.sub(r"(?<![\u0621-\u064A\u066E-\u06D3])(و?)" + _ar
                     + r"(?![\u0621-\u064A\u066E-\u06D3])",
                     lambda m, e=_en: ("and " if m.group(1) else "") + e, out)
    if has_arabic(out):
        def _word(match: re.Match) -> str:
            token = match.group(0)
            if token in WORDS:
                return WORDS[token]
            for prefix in ("وال", "بال", "لل", "ال", "و", "ب", "ل"):
                if token.startswith(prefix) and token[len(prefix):] in WORDS:
                    return WORDS[token[len(prefix):]]
            return token
        out = re.sub(r"[\u0600-\u06FF]+", _word, out)
    out = out.replace("،", ",").replace("؛", ";").replace("«", "“").replace("»", "”")
    out = re.sub(r"\s+([,.;:!?%)])", r"\1", out)
    out = re.sub(r"([(])\s+", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out


def translate_html(html_text: str, lang: str = "en") -> str:
    """يترجم عقد النص في HTML/SVG دون لمس الوسوم أو السمات أو CSS."""
    if normalize_lang(lang) != "en":
        return html_text
    parts = re.split(r"(<style.*?</style>|<[^>]+>)", html_text, flags=re.S)
    translated = []
    for part in parts:
        if part.startswith("<"):
            # سمات title/placeholder/aria-label فقط
            def _attr(match: re.Match) -> str:
                return (match.group(1) + translate_text(match.group(2), "en")
                        + match.group(3))
            part = re.sub(
                r'((?:title|placeholder|aria-label)=")([^"]*)(")',
                _attr, part)
            translated.append(part)
        else:
            translated.append(translate_text(part, "en") if part.strip() else part)
    return "".join(translated)


def switcher_html(lang: str, base_path: str = "/") -> str:
    """مبدّل لغة واضح: العربية | English مع إبراز الحالية."""
    current = normalize_lang(lang)
    ar_style = ' aria-current="true" style="font-weight:700"' if current == "ar" else ""
    en_style = ' aria-current="true" style="font-weight:700"' if current == "en" else ""
    separator = "؟" if "?" in base_path else "?"
    return (
        '<p class="lang-switcher" style="text-align:end">'
        f'<a href="{base_path}{separator}lang=ar"{ar_style}>العربية</a>'
        " | "
        f'<a href="{base_path}{separator}lang=en"{en_style}>English</a></p>'
    )
