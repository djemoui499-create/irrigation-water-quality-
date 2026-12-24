#!/usr/bin/env python3
"""اختبارات أداة استيراد العينات من CSV (import_samples.py)."""

from __future__ import annotations

import csv
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from import_samples import TEMPLATE_COLUMNS, import_file

HERE = Path(__file__).resolve().parent


def base_row(**overrides):
    """صف صالح كامل (قيم العينة المرجعية S02 تقريبًا)."""
    row = {column: "" for column in TEMPLATE_COLUMNS}
    row.update({
        "region_code": "EX-REGION", "region_name_ar": "منطقة مثال",
        "well_code": "EX-WELL-001", "well_name_ar": "بئر مثال",
        "latitude_wgs84": "36.75", "longitude_wgs84": "3.06",
        "coordinate_accuracy_m": "10", "soil_permeability": "low",
        "sample_code": "S-001", "sampled_at": "2026-07-15",
        "analyzed_at": "2026-07-20",
        "laboratory_code": "EX-LAB", "laboratory_name": "مختبر مثال",
        "lab_report_no": "REP-001", "source_type": "lab_report",
        "source_reference": "example-report.pdf",
        "ca_value": "40.08", "ca_unit": "mg/L",
        "mg_value": "12.15", "mg_unit": "mg/L",
        "na_value": "45.98", "na_unit": "mg/L",
        "k_value": "3.91", "k_unit": "mg/L",
        "co3_value": "0", "co3_unit": "mg/L",
        "hco3_value": "122.04", "hco3_unit": "mg/L",
        "cl_value": "70.90", "cl_unit": "mg/L",
        "so4_value": "52.83", "so4_unit": "mg/L",
        "ec_value": "0.8", "ec_unit": "dS/m",
        "boron_value": "0.5", "boron_unit": "mg/L",
        "notes_ar": "عينة اختبار اصطناعية",
    })
    row.update(overrides)
    return row


class ImportSamplesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "test.db"

    def tearDown(self):
        self.tmp.cleanup()

    def write_csv(self, rows, name="import.csv"):
        path = self.dir / name
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=TEMPLATE_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def query(self, sql, params=()):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(row) for row in conn.execute(sql, params)]
        finally:
            conn.close()

    def count(self, table):
        return self.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]

    # -- استيراد ناجح ------------------------------------------------------
    def test_successful_import_two_samples_same_well(self):
        rows = [
            base_row(),
            base_row(sample_code="S-002", sampled_at="2027-01-15",
                     analyzed_at="2027-01-20", lab_report_no="REP-002"),
        ]
        result = import_file(self.write_csv(rows), self.db)
        self.assertTrue(result.ok, result.report_ar())
        self.assertEqual(result.summary["samples"], 2)
        self.assertEqual(result.summary["methodology_version"],
                         "iqw-2026-12-24-v1")
        # البئر والمنطقة والمختبر أُنشئوا مرة واحدة رغم عينتين
        self.assertEqual(self.count("regions"), 1)
        self.assertEqual(self.count("wells"), 1)
        self.assertEqual(self.count("laboratories"), 1)
        self.assertEqual(self.count("samples"), 2)
        # 11 قياسًا و14 نتيجة مؤشر لكل عينة
        self.assertEqual(self.count("sample_measurements"), 28)  # 14 قياسًا × عينتين (11 + 3 وصفية)
        self.assertEqual(self.count("assessment_runs"), 2)
        self.assertEqual(self.count("indicator_results"), 28)
        # المواسم مشتقة: صيف 2026 وشتاء 2026 (كانون الثاني 2027)
        seasons = self.query(
            "SELECT sample_code, season_code, season_year FROM samples "
            "ORDER BY sample_code")
        self.assertEqual(
            [(s["season_code"], s["season_year"]) for s in seasons],
            [("summer", 2026), ("winter", 2026)])
        # SAR محسوب ومحفوظ ومرتبط بالمنهجية الحالية
        sar = self.query(
            "SELECT value FROM v_current_indicator_results "
            "WHERE sample_code='S-001' AND indicator_code='sar'")[0]["value"]
        self.assertAlmostEqual(sar, 1.633, places=3)
        # إعادة استيراد الملف نفسه مرفوضة ولا تضيف شيئًا
        again = import_file(self.dir / "import.csv", self.db)
        self.assertFalse(again.ok)
        self.assertIn("موجود أصلًا", again.report_ar())
        self.assertEqual(self.count("samples"), 2)

    def test_update_existing_well_attributes(self):
        self.assertTrue(import_file(self.write_csv([base_row()]), self.db).ok)
        rows = [base_row(sample_code="S-009", sampled_at="2026-08-15",
                         analyzed_at="2026-08-20", lab_report_no="REP-009",
                         well_name_ar="بئر مثال المعدّل",
                         soil_permeability="medium")]
        result = import_file(self.write_csv(rows, "second.csv"), self.db)
        self.assertTrue(result.ok, result.report_ar())
        self.assertEqual(result.summary["wells_updated"], 1)
        well = self.query("SELECT name_ar, soil_permeability FROM wells")[0]
        self.assertEqual(well["name_ar"], "بئر مثال المعدّل")
        self.assertEqual(well["soil_permeability"], "medium")
        # تشغيلة العينة الجديدة استخدمت النفاذية المحدّثة
        used = self.query(
            "SELECT soil_permeability_used FROM assessment_runs r "
            "JOIN samples s ON s.id = r.sample_id "
            "WHERE s.sample_code='S-009'")[0]["soil_permeability_used"]
        self.assertEqual(used, "medium")

    # -- رفض ذري -----------------------------------------------------------
    def test_atomic_rejection_one_bad_row(self):
        # قاعدة فيها عينة قائمة أصلًا، حتى تُثبت الذرية مقابل بيانات حقيقية
        self.assertTrue(import_file(self.write_csv([base_row()]), self.db).ok)
        rows = [
            base_row(sample_code="S-100", sampled_at="2026-08-15",
                     analyzed_at="2026-08-20", lab_report_no="REP-100",
                     well_code="EX-WELL-002", well_name_ar="بئر ثانٍ"),
            base_row(sample_code="S-BAD", sampled_at="2026-08-16",
                     analyzed_at="2026-08-20", lab_report_no="REP-BAD",
                     ca_value="-5"),
        ]
        result = import_file(self.write_csv(rows, "bad.csv"), self.db)
        self.assertFalse(result.ok)
        report = result.report_ar()
        self.assertIn("الصف 3", report)
        self.assertIn("ca_value", report)
        # الصف الصالح في الملف نفسه لم يُدخل، والبيانات القائمة لم تتغير
        self.assertEqual(self.count("samples"), 1)
        self.assertEqual(self.count("wells"), 1)
        self.assertEqual(self.count("regions"), 1)
        self.assertEqual(self.count("laboratories"), 1)
        self.assertEqual(self.count("assessment_runs"), 1)

    def test_validation_errors_collected_with_row_and_column(self):
        rows = [base_row(
            sampled_at="2026-13-40", latitude_wgs84="95",
            longitude_wgs84="", ca_unit="ppm", ec_value="800", ec_unit="ppm")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertFalse(result.ok)
        report = result.report_ar()
        for fragment in ("sampled_at", "latitude_wgs84", "ca_unit", "ec_unit"):
            self.assertIn(fragment, report)
        self.assertFalse(self.db.exists())  # التحقق يسبق إنشاء القاعدة

    # -- تحويل الوحدات -----------------------------------------------------
    def test_unit_conversion_meq_and_microsiemens(self):
        # القيم نفسها بـ meq/L وEC بـ µS/cm: يجب أن تعطي mg/L وdS/m نفسيهما
        rows = [base_row(
            ca_value="2", ca_unit="meq/L",
            mg_value="1", mg_unit="meq/L",
            na_value="2", na_unit="meq/L",
            k_value="0.1", k_unit="meq/L",
            co3_value="0", co3_unit="meq/L",
            hco3_value="2", hco3_unit="meq/L",
            cl_value="2", cl_unit="meq/L",
            so4_value="1.1", so4_unit="meq/L",
            ec_value="800", ec_unit="µS/cm",
        )]
        result = import_file(self.write_csv(rows), self.db)
        self.assertTrue(result.ok, result.report_ar())
        ca = self.query(
            "SELECT raw_value, raw_unit, value_mg_l, value_meq_l "
            "FROM sample_measurements WHERE analyte_code='ca'")[0]
        self.assertEqual((ca["raw_value"], ca["raw_unit"]), (2.0, "meq/L"))
        self.assertAlmostEqual(ca["value_mg_l"], 40.08)
        self.assertAlmostEqual(ca["value_meq_l"], 2.0)
        ec = self.query(
            "SELECT raw_value, raw_unit, value_ds_m FROM sample_measurements "
            "WHERE analyte_code='ec'")[0]
        self.assertEqual(ec["raw_unit"], "µS/cm")
        self.assertAlmostEqual(ec["value_ds_m"], 0.8)
        sar = self.query(
            "SELECT value FROM indicator_results WHERE indicator_code='sar'"
        )[0]["value"]
        self.assertAlmostEqual(sar, 1.6330, places=4)

    def test_ec_ms_per_cm_equals_ds_per_m(self):
        rows = [base_row(ec_value="0.8", ec_unit="mS/cm")]
        self.assertTrue(import_file(self.write_csv(rows), self.db).ok)
        ec = self.query(
            "SELECT value_ds_m FROM sample_measurements "
            "WHERE analyte_code='ec'")[0]["value_ds_m"]
        self.assertAlmostEqual(ec, 0.8)

    # -- غير مقاس مقابل صفر -------------------------------------------------
    def test_missing_co3_stays_unavailable_not_zero(self):
        rows = [base_row(co3_value="", co3_unit="",
                         boron_value="", boron_unit="")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertTrue(result.ok, result.report_ar())
        self.assertEqual(self.count("samples"), 1)  # لم يُمنع الإدخال
        co3 = self.query(
            "SELECT measurement_status, raw_value, value_mg_l "
            "FROM sample_measurements WHERE analyte_code='co3'")[0]
        self.assertEqual(co3["measurement_status"], "not_measured")
        self.assertIsNone(co3["raw_value"])
        self.assertIsNone(co3["value_mg_l"])
        rsc = self.query(
            "SELECT value, classification_code FROM indicator_results "
            "WHERE indicator_code='rsc'")[0]
        self.assertIsNone(rsc["value"])
        self.assertEqual(rsc["classification_code"], "unavailable")
        balance = self.query(
            "SELECT ionic_balance_status, co3_assumed_zero "
            "FROM assessment_runs")[0]
        self.assertEqual(balance["ionic_balance_status"], "incomplete")
        self.assertEqual(balance["co3_assumed_zero"], 0)
        self.assertIn("rsc", result.summary["unavailable_indicators"])
        self.assertIn("boron", result.summary["unavailable_indicators"])

    def test_zero_co3_is_measured_and_below_detection_boron(self):
        rows = [base_row(boron_value="<0.10")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertTrue(result.ok, result.report_ar())
        co3 = self.query(
            "SELECT measurement_status, value_mg_l FROM sample_measurements "
            "WHERE analyte_code='co3'")[0]
        self.assertEqual(co3["measurement_status"], "measured")
        self.assertEqual(co3["value_mg_l"], 0.0)
        boron = self.query(
            "SELECT measurement_status, detection_limit, value_mg_l "
            "FROM sample_measurements WHERE analyte_code='boron'")[0]
        self.assertEqual(boron["measurement_status"], "below_detection_limit")
        self.assertAlmostEqual(boron["detection_limit"], 0.10)
        self.assertIsNone(boron["value_mg_l"])
        rsc = self.query(
            "SELECT value FROM indicator_results WHERE indicator_code='rsc'"
        )[0]["value"]
        self.assertAlmostEqual(rsc, -1.0, places=3)

    # -- التكرار ------------------------------------------------------------
    def test_duplicate_sample_code_in_file_rejected(self):
        rows = [base_row(), base_row(lab_report_no="REP-OTHER")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertFalse(result.ok)
        self.assertIn("مكرر داخل الملف", result.report_ar())
        self.assertFalse(self.db.exists())

    def test_duplicate_report_in_file_rejected(self):
        rows = [base_row(), base_row(sample_code="S-002")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertFalse(result.ok)
        self.assertIn("تقرير مكرر", result.report_ar())

    # -- الاتزان الأيوني تحذير لا منع ---------------------------------------
    def test_ionic_balance_warning_does_not_block_import(self):
        # كلوريد مبالغ فيه يكسر الاتزان بشدة
        rows = [base_row(cl_value="709.0")]
        result = import_file(self.write_csv(rows), self.db)
        self.assertTrue(result.ok, result.report_ar())
        self.assertEqual(self.count("samples"), 1)
        self.assertEqual(len(result.summary["ionic_balance_warnings"]), 1)
        status = self.query(
            "SELECT ionic_balance_status FROM assessment_runs"
        )[0]["ionic_balance_status"]
        self.assertEqual(status, "warning")

    # -- dry-run وCLI --------------------------------------------------------
    def test_dry_run_validates_without_writing(self):
        path = self.write_csv([base_row()])
        result = import_file(path, self.db, dry_run=True)
        self.assertTrue(result.ok, result.report_ar())
        self.assertFalse(self.db.exists())
        # وبعد استيراد فعلي، dry-run للملف نفسه يكشف التكرار دون كتابة
        self.assertTrue(import_file(path, self.db).ok)
        again = import_file(path, self.db, dry_run=True)
        self.assertFalse(again.ok)
        self.assertEqual(self.count("samples"), 1)

    def test_cli_success_and_rejection_exit_codes(self):
        path = self.write_csv([base_row()])
        proc = subprocess.run(
            [sys.executable, str(HERE / "import_samples.py"), str(path),
             "--db", str(self.db), "--dry-run"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dry-run", proc.stdout)
        self.assertFalse(self.db.exists())

        bad = self.write_csv([base_row(na_value="-1")], "bad.csv")
        proc = subprocess.run(
            [sys.executable, str(HERE / "import_samples.py"), str(bad),
             "--db", str(self.db)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("na_value", proc.stderr)
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
