-- مخطط نموذج بيانات الآبار والعينات والمواسم — وحدة تقييم جودة مياه الري
-- قابل للتنفيذ على SQLite للتجربة. الإحداثيات إما WGS84 بدرجات عشرية
-- (latitude/longitude) أو إسقاطية X/Y تُحفظ كما وردت مع نظامها النصي
-- ولا تُعامل كدرجات ولا تُرسم خريطة IDW دون معرفة نظام الإسقاط.
-- ملاحظة: PRAGMA foreign_keys إعداد على مستوى الاتصال، يجب تفعيله في كل اتصال.
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- المناطق (قد تكون هرمية: منطقة داخل منطقة)
-- ---------------------------------------------------------------------------
CREATE TABLE regions (
    id               INTEGER PRIMARY KEY,
    region_code      TEXT NOT NULL UNIQUE,          -- رمز ثابت من المنتج/الاستيراد
    name_ar          TEXT NOT NULL,
    name_other       TEXT,                          -- اسم بلغة أخرى إن وجد
    parent_region_id INTEGER REFERENCES regions(id) ON DELETE RESTRICT,
    notes_ar         TEXT,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (parent_region_id IS NULL OR parent_region_id <> id)
);

-- ---------------------------------------------------------------------------
-- المختبرات / مصادر التحليل
-- ---------------------------------------------------------------------------
CREATE TABLE laboratories (
    id         INTEGER PRIMARY KEY,
    lab_code   TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    notes_ar   TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------------
-- الآبار: البئر الواحد تُربط به عينات متكررة عبر الزمن والمواسم
-- ---------------------------------------------------------------------------
CREATE TABLE wells (
    id                    INTEGER PRIMARY KEY,
    well_code             TEXT NOT NULL UNIQUE,     -- رمز البئر الثابت في المنتج
    name_ar               TEXT,
    region_id             INTEGER REFERENCES regions(id) ON DELETE RESTRICT,
    latitude_wgs84        REAL,                     -- NULL = إحداثيات غير متاحة
    longitude_wgs84       REAL,
    latitude_text         TEXT,                     -- خط العرض كما ورد (DMS أو عشري)
    longitude_text        TEXT,                     -- خط الطول كما ورد (DMS أو عشري)
    coordinate_x          REAL,                     -- إحداثي إسقاطي X كما ورد
    coordinate_y          REAL,                     -- إحداثي إسقاطي Y كما ورد
    coordinate_system     TEXT,                     -- نظام الإسقاط كما ورد نصيًا
    coordinate_accuracy_m REAL,                     -- دقة الإحداثيات بالمتر إن عُرفت
    coordinate_source     TEXT,                     -- GPS / خريطة / سجل رسمي ...
    soil_permeability     TEXT CHECK (soil_permeability IN ('low','medium','high')),
    soil_permeability_source TEXT,
    depth_m               REAL CHECK (depth_m IS NULL OR depth_m >= 0),
    status                TEXT NOT NULL DEFAULT 'unknown'
                          CHECK (status IN ('active','inactive','unknown')),
    notes_ar              TEXT,
    created_at            TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at            TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (latitude_wgs84  IS NULL OR latitude_wgs84  BETWEEN -90  AND 90),
    CHECK (longitude_wgs84 IS NULL OR longitude_wgs84 BETWEEN -180 AND 180),
    -- الإحداثيان معًا أو غائبان معًا، لا واحد دون الآخر
    CHECK ((latitude_wgs84 IS NULL) = (longitude_wgs84 IS NULL)),
    CHECK ((coordinate_x IS NULL) = (coordinate_y IS NULL)),
    CHECK (coordinate_accuracy_m IS NULL OR coordinate_accuracy_m >= 0)
);
CREATE INDEX idx_wells_region ON wells(region_id);

-- ---------------------------------------------------------------------------
-- مرجع المواد المقاسة (analytes): 8 أيونات + EC + TDS + بورون +
-- قياسات وصفية (pH والأكسجين الذائب والمستوى البيزومتري) لا تدخل في
-- مؤشرات الصلاحية الـ14 ولا عتبات حكم لها في هذا النموذج
-- ---------------------------------------------------------------------------
CREATE TABLE analytes (
    analyte_code              TEXT PRIMARY KEY,
    name_ar                   TEXT NOT NULL,
    canonical_unit            TEXT NOT NULL,        -- mg/L أو dS/m
    equivalent_weight_mg_meq  REAL,                 -- للأيونات الثمانية فقط
    is_major_ion              INTEGER NOT NULL DEFAULT 0 CHECK (is_major_ion IN (0,1))
);

INSERT INTO analytes (analyte_code, name_ar, canonical_unit, equivalent_weight_mg_meq, is_major_ion) VALUES
    ('ca',    'الكالسيوم Ca²⁺',   'mg/L', 20.04, 1),
    ('mg',    'المغنيسيوم Mg²⁺',  'mg/L', 12.15, 1),
    ('na',    'الصوديوم Na⁺',     'mg/L', 22.99, 1),
    ('k',     'البوتاسيوم K⁺',    'mg/L', 39.10, 1),
    ('co3',   'الكربونات CO₃²⁻',  'mg/L', 30.00, 1),
    ('hco3',  'البيكربونات HCO₃⁻','mg/L', 61.02, 1),
    ('cl',    'الكلوريد Cl⁻',     'mg/L', 35.45, 1),
    ('so4',   'الكبريتات SO₄²⁻',  'mg/L', 48.03, 1),
    ('ec',    'التوصيلية الكهربائية EC', 'dS/m', NULL, 0),
    ('tds',   'المواد الذائبة الكلية TDS', 'mg/L', NULL, 0),
    ('boron', 'البورون',          'mg/L', NULL, 0),
    ('ph',    'الحموضة pH',       '—',    NULL, 0),
    ('dissolved_oxygen', 'الأكسجين الذائب', 'mg/L', NULL, 0),
    ('piezometric_level', 'عمق الماء من سطح الأرض (بيزومتر)', 'm', NULL, 0);

-- ---------------------------------------------------------------------------
-- إصدارات منهجية الحساب: كل نتيجة تقييم ترتبط بإصدار، فلا تتغير النتائج
-- التاريخية صامتًا عند تعديل المعادلات أو العتبات لاحقًا
-- ---------------------------------------------------------------------------
CREATE TABLE methodology_versions (
    id              INTEGER PRIMARY KEY,
    version_code    TEXT NOT NULL UNIQUE,           -- مثال: iqw-2026-12-24-v1
    description_ar  TEXT NOT NULL,
    source_document TEXT,                           -- equations-thresholds-sources.md
    approved_by     TEXT,
    approved_at     TEXT,                           -- تاريخ ISO
    is_current      INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0,1)),
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
-- إصدار حالي واحد فقط
CREATE UNIQUE INDEX idx_methodology_one_current
    ON methodology_versions(is_current) WHERE is_current = 1;

INSERT INTO methodology_versions
    (version_code, description_ar, source_document, approved_by, approved_at, is_current)
VALUES
    ('iqw-2026-12-24-v1',
     'التعريفات الافتراضية المعتمدة: Na% بصيغة Wilcox رئيسيًا وEaton بديلًا، PI دون K بعتبتي 25/75، MH<50% مناسب، PS بنفاذية مدخلة افتراضيها منخفضة، SO4 بالنطاق المعتاد فقط، CO3 الناقص غير متاح لا صفر، فئات EC بصيغة USSL.',
     'equations-thresholds-sources.md', 'Djemi', '2026-12-24', 1);

-- ---------------------------------------------------------------------------
-- العينات: صف لكل حدث أخذ عينة/تحليل، مربوط ببئر واحد
-- الموسم: اشتقاق افتراضي (صيفي أيار–تشرين الأول، شتوي تشرين الثاني–نيسان)
-- قابل للتجاوز يدويًا أو من اسم ورقة Excel (كل موسم في ورقة: «صيف 2026»/
-- «Été 2026»)؛ season_year سنة بدء الموسم (شتاء 2026 = تشرين الثاني
-- 2026 إلى نيسان 2027).
-- ---------------------------------------------------------------------------
CREATE TABLE samples (
    id                  INTEGER PRIMARY KEY,
    sample_code         TEXT NOT NULL UNIQUE,       -- رمز العينة الثابت
    sample_name         TEXT,                       -- اسم العينة كما في صف الملف
    well_id             INTEGER NOT NULL REFERENCES wells(id) ON DELETE RESTRICT,
    sampled_at          TEXT,                       -- ISO 8601؛ NULL = تاريخ غير مذكور في الملف
    analyzed_at         TEXT,                       -- تاريخ التحليل المخبري
    received_at         TEXT,                       -- تاريخ استلام العينة/التقرير
    laboratory_id       INTEGER REFERENCES laboratories(id) ON DELETE RESTRICT,
    lab_report_no       TEXT,                       -- رقم تقرير المختبر
    source_type         TEXT NOT NULL DEFAULT 'lab_report'
                        CHECK (source_type IN ('lab_report','field_measurement',
                                               'import','manual_entry','reference')),
    source_reference    TEXT,                       -- اسم ملف/مرجع التقرير الأصلي
    source_row_ref      TEXT,                       -- صف/موضع العينة في المصدر
    source_sheet        TEXT,                       -- ورقة Excel المصدر (كل موسم في ورقة)
    import_fingerprint  TEXT UNIQUE,                -- بصمة محتوى لمنع الاستيراد المكرر
    collected_by        TEXT,
    sampling_method_ar  TEXT,
    sample_depth_m      REAL CHECK (sample_depth_m IS NULL OR sample_depth_m >= 0),
    -- تجاوز يدوي للموسم (كلاهما معًا أو لا شيء)
    season_override     TEXT CHECK (season_override IN ('summer','winter')),
    season_year_override INTEGER,
    derived_season      TEXT GENERATED ALWAYS AS (
        CASE WHEN sampled_at IS NULL THEN NULL
             WHEN CAST(strftime('%m', sampled_at) AS INTEGER) BETWEEN 5 AND 10
             THEN 'summer' ELSE 'winter' END) STORED,
    derived_season_year INTEGER GENERATED ALWAYS AS (
        CASE WHEN sampled_at IS NULL THEN NULL
             WHEN CAST(strftime('%m', sampled_at) AS INTEGER) >= 11
             THEN CAST(strftime('%Y', sampled_at) AS INTEGER)
             WHEN CAST(strftime('%m', sampled_at) AS INTEGER) <= 4
             THEN CAST(strftime('%Y', sampled_at) AS INTEGER) - 1
             ELSE CAST(strftime('%Y', sampled_at) AS INTEGER) END) STORED,
    season_code         TEXT GENERATED ALWAYS AS (
        COALESCE(season_override,
                 CASE WHEN sampled_at IS NULL THEN NULL
                      WHEN CAST(strftime('%m', sampled_at) AS INTEGER) BETWEEN 5 AND 10
                      THEN 'summer' ELSE 'winter' END)) STORED,
    season_year         INTEGER GENERATED ALWAYS AS (
        COALESCE(season_year_override,
                 CASE WHEN sampled_at IS NULL THEN NULL
                      WHEN CAST(strftime('%m', sampled_at) AS INTEGER) >= 11
                      THEN CAST(strftime('%Y', sampled_at) AS INTEGER)
                      WHEN CAST(strftime('%m', sampled_at) AS INTEGER) <= 4
                      THEN CAST(strftime('%Y', sampled_at) AS INTEGER) - 1
                      ELSE CAST(strftime('%Y', sampled_at) AS INTEGER) END)) STORED,
    notes_ar            TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (sampled_at IS NULL OR date(sampled_at) IS NOT NULL),
    CHECK (analyzed_at IS NULL OR date(analyzed_at) IS NOT NULL),
    CHECK ((season_override IS NULL) = (season_year_override IS NULL))
);
CREATE INDEX idx_samples_well_time   ON samples(well_id, sampled_at);
CREATE INDEX idx_samples_season      ON samples(season_code, season_year);
-- منع تكرار التقرير نفسه للبئر نفسه في الوقت نفسه (عند توفر رقم التقرير)
CREATE UNIQUE INDEX idx_samples_no_duplicate_report
    ON samples(well_id, sampled_at, laboratory_id, lab_report_no)
    WHERE lab_report_no IS NOT NULL;

-- ---------------------------------------------------------------------------
-- القياسات بصيغة طويلة: صف لكل مادة في العينة.
-- «غير مقاس» حالة صريحة بقيم NULL، والصفر قياس حقيقي بقيمة 0 — لا يُخلط بينهما.
-- تُحفظ القيمة الخام ووحدتها الأصلية إلى جانب الموحّدة mg/L وmeq/L (أو dS/m لـ EC).
-- ---------------------------------------------------------------------------
CREATE TABLE sample_measurements (
    sample_id        INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    analyte_code     TEXT NOT NULL REFERENCES analytes(analyte_code) ON DELETE RESTRICT,
    measurement_status TEXT NOT NULL DEFAULT 'measured'
                     CHECK (measurement_status IN ('measured','not_measured',
                                                   'below_detection_limit','not_reported')),
    raw_value        REAL,                          -- كما وردت في التقرير
    raw_value_text   TEXT,                          -- النص الأصلي: "<0.10" أو "ND" ...
    raw_unit         TEXT,                          -- mg/L أو meq/L أو µS/cm ...
    detection_limit  REAL,                          -- بوحدة raw_unit إن عُرف
    value_mg_l       REAL,                          -- موحّدة (للمواد التركيزية)
    value_meq_l      REAL,                          -- للأيونات الثمانية فقط
    value_ds_m       REAL,                          -- لـ EC فقط، عند 25°C
    value_canonical  REAL,                          -- قياسات وصفية: pH بلا وحدة، DO بـ mg/L، بيزومتر بـ m إن عُرفت وحدته
    reference_text   TEXT,                          -- مرجع البيزومتر: افتراضيًا «عمق الماء من سطح الأرض» ما لم يرد غيره صراحة
    measurement_temp_c REAL,                        -- حرارة قياس EC إن ذُكرت
    method_ar        TEXT,                          -- طريقة التحليل إن ذُكرت
    notes_ar         TEXT,
    PRIMARY KEY (sample_id, analyte_code),
    -- البيزومتر عمق الماء من سطح الأرض بالمتر افتراضيًا (لا سالب)؛ السالب
    -- يُقبل فقط بمرجع صريح آخر كمنسوب مطلق، ويُحفظ كما ورد
    CHECK (raw_value IS NULL OR analyte_code = 'piezometric_level'
           OR raw_value >= 0),
    CHECK (detection_limit IS NULL OR detection_limit >= 0),
    CHECK (value_mg_l      IS NULL OR value_mg_l >= 0),
    CHECK (value_meq_l     IS NULL OR value_meq_l >= 0),
    CHECK (value_ds_m      IS NULL OR value_ds_m >= 0),
    CHECK (value_canonical IS NULL OR analyte_code = 'piezometric_level'
           OR value_canonical >= 0),
    CHECK (analyte_code <> 'ph' OR value_canonical IS NULL
           OR value_canonical BETWEEN 0 AND 14),
    -- المقاس له قيمة خام ووحدة وقيمة موحّدة؛ غير المقاس/غير المبلّغ بلا قيم
    CHECK (measurement_status <> 'measured'
           OR (raw_value IS NOT NULL AND raw_unit IS NOT NULL
               AND (value_mg_l IS NOT NULL OR value_ds_m IS NOT NULL
                    OR value_canonical IS NOT NULL
                    OR analyte_code = 'piezometric_level'))),
    CHECK (measurement_status NOT IN ('not_measured','not_reported')
           OR (raw_value IS NULL AND value_mg_l IS NULL
               AND value_meq_l IS NULL AND value_ds_m IS NULL
               AND value_canonical IS NULL)),
    -- دون حد الكشف: لا قيمة موحّدة تُستخدم في الحساب
    CHECK (measurement_status <> 'below_detection_limit'
           OR (value_mg_l IS NULL AND value_meq_l IS NULL AND value_ds_m IS NULL
               AND value_canonical IS NULL)),
    -- EC وحدها بـ dS/m، وغيرها بلا value_ds_m
    CHECK ((analyte_code = 'ec') = (value_ds_m IS NOT NULL)
           OR measurement_status <> 'measured')
);
CREATE INDEX idx_measurements_analyte ON sample_measurements(analyte_code, value_mg_l);

-- ---------------------------------------------------------------------------
-- تشغيلات التقييم: صف لكل حساب على عينة بإصدار منهجية وخيارات محددة.
-- إعادة الحساب تنشئ تشغيلة جديدة تحل محل السابقة (supersedes) دون حذفها.
-- ---------------------------------------------------------------------------
CREATE TABLE assessment_runs (
    id                    INTEGER PRIMARY KEY,
    sample_id             INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    methodology_version_id INTEGER NOT NULL
                          REFERENCES methodology_versions(id) ON DELETE RESTRICT,
    calculated_at         TEXT NOT NULL DEFAULT (datetime('now')),
    calculator_version    TEXT,                     -- إصدار كود النموذج الحسابي
    soil_permeability_used TEXT NOT NULL DEFAULT 'low'
                          CHECK (soil_permeability_used IN ('low','medium','high')),
    assume_co3_zero       INTEGER NOT NULL DEFAULT 0 CHECK (assume_co3_zero IN (0,1)),
    co3_assumed_zero      INTEGER NOT NULL DEFAULT 0 CHECK (co3_assumed_zero IN (0,1)),
    input_snapshot_json   TEXT,                     -- المدخلات كما أُدخلت للحاسبة
    input_snapshot_hash   TEXT,
    cations_meq_l         REAL,
    anions_meq_l          REAL,
    charge_balance_error_percent REAL,
    ionic_balance_status  TEXT CHECK (ionic_balance_status IN
                          ('acceptable','warning','incomplete','undefined')),
    ussl_class            TEXT,                     -- مثال C3S1
    fao_infiltration_code TEXT,
    fao_infiltration_ar   TEXT,
    warnings_json         TEXT,                     -- تحذيرات الحاسبة كما صدرت
    is_current            INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0,1)),
    supersedes_run_id     INTEGER REFERENCES assessment_runs(id) ON DELETE RESTRICT
);
CREATE INDEX idx_runs_sample ON assessment_runs(sample_id, is_current);
-- تشغيلة حالية واحدة لكل عينة
CREATE UNIQUE INDEX idx_runs_one_current
    ON assessment_runs(sample_id) WHERE is_current = 1;

-- ---------------------------------------------------------------------------
-- نتائج المؤشرات الـ14 لكل تشغيلة (قيمة NULL + unavailable = غير متاح)
-- ---------------------------------------------------------------------------
CREATE TABLE indicator_results (
    run_id              INTEGER NOT NULL REFERENCES assessment_runs(id) ON DELETE CASCADE,
    indicator_code      TEXT NOT NULL CHECK (indicator_code IN
                        ('na','sar','na_percent_ssp','rsc','kelly_ratio','pi','mh','ps',
                         'ec','tds','cl','hco3','so4','boron')),
    value               REAL,                       -- غير مقرّبة؛ التقريب للعرض
    unit                TEXT NOT NULL,
    classification_code TEXT NOT NULL,
    classification_ar   TEXT NOT NULL,
    note_ar             TEXT,
    alternative_value   REAL,                       -- SSP Eaton أو PI مع K
    alternative_label_ar TEXT,
    is_estimated        INTEGER NOT NULL DEFAULT 0 CHECK (is_estimated IN (0,1)),
    PRIMARY KEY (run_id, indicator_code),
    CHECK ((classification_code = 'unavailable') = (value IS NULL)),
    -- RSC وحده قد يكون سالبًا
    CHECK (value IS NULL OR indicator_code = 'rsc' OR value >= 0)
);
CREATE INDEX idx_indicator_value ON indicator_results(indicator_code, value);

-- ---------------------------------------------------------------------------
-- عروض مساعدة
-- ---------------------------------------------------------------------------
-- مدخلات العينة بصيغة عريضة مطابقة لأسماء حقول النموذج الحسابي
CREATE VIEW v_sample_inputs_wide AS
SELECT
    s.id AS sample_id, s.sample_code, s.sample_name, s.well_id, s.sampled_at,
    s.season_code, s.season_year,
    w.latitude_wgs84, w.longitude_wgs84, w.latitude_text, w.longitude_text,
    w.coordinate_x, w.coordinate_y, w.coordinate_system,
    MAX(CASE WHEN m.analyte_code='ca'    THEN m.value_mg_l END) AS ca_mg_l,
    MAX(CASE WHEN m.analyte_code='mg'    THEN m.value_mg_l END) AS mg_mg_l,
    MAX(CASE WHEN m.analyte_code='na'    THEN m.value_mg_l END) AS na_mg_l,
    MAX(CASE WHEN m.analyte_code='k'     THEN m.value_mg_l END) AS k_mg_l,
    MAX(CASE WHEN m.analyte_code='co3'   THEN m.value_mg_l END) AS co3_mg_l,
    MAX(CASE WHEN m.analyte_code='hco3'  THEN m.value_mg_l END) AS hco3_mg_l,
    MAX(CASE WHEN m.analyte_code='cl'    THEN m.value_mg_l END) AS cl_mg_l,
    MAX(CASE WHEN m.analyte_code='so4'   THEN m.value_mg_l END) AS so4_mg_l,
    MAX(CASE WHEN m.analyte_code='ec'    THEN m.value_ds_m END) AS ec_ds_m,
    MAX(CASE WHEN m.analyte_code='tds'   THEN m.value_mg_l END) AS tds_mg_l,
    MAX(CASE WHEN m.analyte_code='boron' THEN m.value_mg_l END) AS boron_mg_l,
    MAX(CASE WHEN m.analyte_code='ph' THEN m.value_canonical END) AS ph,
    MAX(CASE WHEN m.analyte_code='dissolved_oxygen'
             THEN m.value_canonical END) AS dissolved_oxygen_mg_l,
    MAX(CASE WHEN m.analyte_code='piezometric_level'
             THEN m.raw_value END) AS piezometric_value,
    MAX(CASE WHEN m.analyte_code='piezometric_level'
             THEN m.raw_unit END) AS piezometric_unit,
    MAX(CASE WHEN m.analyte_code='piezometric_level'
             THEN m.reference_text END) AS piezometric_reference,
    MAX(CASE WHEN m.analyte_code='piezometric_level'
             THEN m.value_canonical END) AS piezometric_m
FROM samples s
JOIN wells w ON w.id = s.well_id
LEFT JOIN sample_measurements m ON m.sample_id = s.id
GROUP BY s.id;

-- نتائج المؤشرات الحالية مع البئر والمنطقة والموسم والإحداثيات
CREATE VIEW v_current_indicator_results AS
SELECT
    r.id AS run_id, mv.version_code AS methodology_version,
    s.id AS sample_id, s.sample_code, s.sample_name, s.sampled_at,
    s.season_code, s.season_year,
    w.id AS well_id, w.well_code, w.name_ar AS well_name_ar,
    w.latitude_wgs84, w.longitude_wgs84, w.latitude_text, w.longitude_text,
    w.coordinate_x, w.coordinate_y, w.coordinate_system,
    reg.id AS region_id, reg.region_code, reg.name_ar AS region_name_ar,
    ir.indicator_code, ir.value, ir.unit,
    ir.classification_code, ir.classification_ar, ir.is_estimated,
    r.ussl_class, r.ionic_balance_status, r.charge_balance_error_percent
FROM assessment_runs r
JOIN methodology_versions mv ON mv.id = r.methodology_version_id
JOIN samples s   ON s.id = r.sample_id
JOIN wells w     ON w.id = s.well_id
LEFT JOIN regions reg ON reg.id = w.region_id
JOIN indicator_results ir ON ir.run_id = r.id
WHERE r.is_current = 1;
