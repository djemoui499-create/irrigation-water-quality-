#!/usr/bin/env python3
"""اختبارات المخططات والتقرير النموذجي (charts.py وgenerate_report.py)."""

import math
import tempfile
import unittest
from pathlib import Path

from charts import (
    ChartPoint,
    doneen_chart,
    doneen_pi_class,
    linear_scale,
    log_scale,
    ussl_chart,
    ussl_salinity_class,
    ussl_sodium_class,
    wilcox_chart,
    wilcox_na_percent_class,
)
from generate_report import build_report_html, load_samples_csv

HERE = Path(__file__).parent


class ScaleTest(unittest.TestCase):
    def test_linear_scale_endpoints_and_midpoint(self):
        self.assertEqual(linear_scale(0, (0, 20), (72, 696)), 72)
        self.assertEqual(linear_scale(20, (0, 20), (72, 696)), 696)
        self.assertEqual(linear_scale(10, (0, 20), (72, 696)), 384)
        # محور عمودي مقلوب: القيمة الأعلى بكسل أصغر
        self.assertLess(linear_scale(32, (0, 32), (386, 56)),
                        linear_scale(0, (0, 32), (386, 56)))

    def test_log_scale_geometric_midpoint(self):
        # الوسط الهندسي لمجال 0.1–10 هو 1، ويقع في منتصف البكسلات
        self.assertAlmostEqual(log_scale(1, (0.1, 10), (0, 100)), 50)
        self.assertAlmostEqual(log_scale(0.1, (0.1, 10), (0, 100)), 0)
        self.assertAlmostEqual(log_scale(10, (0.1, 10), (0, 100)), 100)
        # مسافات متساوية لكل مضاعفة عشرية
        step1 = log_scale(1, (0.1, 10), (0, 100)) - log_scale(0.1, (0.1, 10), (0, 100))
        step2 = log_scale(10, (0.1, 10), (0, 100)) - log_scale(1, (0.1, 10), (0, 100))
        self.assertAlmostEqual(step1, step2)

    def test_log_scale_rejects_non_positive(self):
        with self.assertRaises(ValueError):
            log_scale(0, (0.1, 10), (0, 100))
        with self.assertRaises(ValueError):
            log_scale(-1, (0.1, 10), (0, 100))


class BoundaryClassTest(unittest.TestCase):
    """شمول الحدود يطابق الحاسبة المعتمدة من Djemi (2026-12-24)."""

    def test_ussl_ec_boundaries(self):
        self.assertEqual(ussl_salinity_class(0.24), "C1")
        self.assertEqual(ussl_salinity_class(0.25), "C2")
        self.assertEqual(ussl_salinity_class(0.75), "C3")
        self.assertEqual(ussl_salinity_class(2.25), "C3")
        self.assertEqual(ussl_salinity_class(2.26), "C4")

    def test_ussl_sar_boundaries(self):
        self.assertEqual(ussl_sodium_class(9.99), "S1")
        self.assertEqual(ussl_sodium_class(10), "S2")
        self.assertEqual(ussl_sodium_class(18), "S3")
        self.assertEqual(ussl_sodium_class(26), "S3")
        self.assertEqual(ussl_sodium_class(26.01), "S4")

    def test_wilcox_boundaries_enter_higher_risk_class(self):
        self.assertEqual(wilcox_na_percent_class(19.99), "excellent")
        self.assertEqual(wilcox_na_percent_class(20), "good")
        self.assertEqual(wilcox_na_percent_class(40), "permissible")
        self.assertEqual(wilcox_na_percent_class(60), "doubtful")
        self.assertEqual(wilcox_na_percent_class(80), "unsuitable")

    def test_doneen_pi_boundaries(self):
        self.assertEqual(doneen_pi_class(24.99), "III")
        self.assertEqual(doneen_pi_class(25), "II")
        self.assertEqual(doneen_pi_class(75), "II")
        self.assertEqual(doneen_pi_class(75.01), "I")
        self.assertEqual(doneen_pi_class(121.11), "I")  # PI فوق 100 ممكن


class ChartExclusionTest(unittest.TestCase):
    def test_unavailable_and_out_of_range_excluded_and_reported(self):
        result = ussl_chart([
            ChartPoint("OK", 0.8, 1.63),
            ChartPoint("MISSING", None, 1.0),
            ChartPoint("MISSING_Y", 0.8, None),
            ChartPoint("TOO_SALTY", 25.0, 1.0),     # EC فوق نطاق الرسم
            ChartPoint("TOO_SODIC", 0.8, 40.0),     # SAR فوق نطاق الرسم
            ChartPoint("ZERO_EC", 0.0, 1.0),        # لا يُرسم لوغاريتميًا
            ChartPoint("NAN", math.nan, 1.0),
        ])
        self.assertEqual(result.plotted_labels, ("OK",))
        excluded = {e.label: e.reason_ar for e in result.excluded}
        self.assertEqual(
            set(excluded),
            {"MISSING", "MISSING_Y", "TOO_SALTY", "TOO_SODIC", "ZERO_EC", "NAN"})
        self.assertIn("غير متاحة", excluded["MISSING"])
        self.assertIn("خارج نطاق", excluded["TOO_SALTY"])
        # علامة واحدة فقط في SVG، والمستبعدة مذكورة في الحاشية لا مرسومة
        self.assertEqual(result.svg.count("<circle"), 1)
        self.assertIn("لم تُرسم", result.svg)
        self.assertIn("TOO_SALTY", result.svg)

    def test_boundary_points_are_plotted(self):
        # قيم على حدود النطاق والفئات تُرسم، لا تُستبعد
        result = wilcox_chart([
            ChartPoint("EDGE_LOW", 0.1, 0),
            ChartPoint("EDGE_HIGH", 10, 100),
            ChartPoint("EDGE_CLASS", 0.25, 20),
        ])
        self.assertEqual(len(result.plotted_labels), 3)
        self.assertEqual(result.excluded, ())

    def test_duplicate_coordinates_grouped_in_one_marker(self):
        result = ussl_chart([
            ChartPoint("S01", 0.45, 0.816),
            ChartPoint("S09", 0.45, 0.816),
            ChartPoint("S02", 0.8, 1.633),
        ])
        self.assertEqual(result.plotted_labels, ("S01", "S09", "S02"))
        self.assertEqual(result.svg.count("<circle"), 2)
        self.assertIn("S01/S09", result.svg)

    def test_doneen_states_approved_simplification(self):
        result = doneen_chart([ChartPoint("S02", 5.1, 68.28)])
        self.assertIn("تبسيط معتمد", result.svg)
        self.assertIn("ليس مخطط Doneen الأصلي", result.svg)
        self.assertIn('data-chart="doneen"', result.svg)


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = load_samples_csv(HERE / "reference_samples.csv")
        cls.html = build_report_html(cls.samples)

    def test_report_is_rtl_arabic_with_three_charts(self):
        self.assertIn('<html lang="ar" dir="rtl">', self.html)
        for chart_id in ("ussl", "wilcox", "doneen"):
            self.assertIn(f'data-chart="{chart_id}"', self.html)
        self.assertEqual(self.html.count("<svg"), 3)

    def test_report_has_indicator_tables_and_assessments(self):
        # جدول لكل عينة من العينات الـ12، بالمؤشرات الـ14
        self.assertEqual(self.html.count("<table>"), 12)
        for name in ("SAR", "Na% / SSP", "PI مؤشر النفاذية", "البورون"):
            self.assertIn(name, self.html)
        self.assertIn("فئة USSL", self.html)
        self.assertIn("C3S4", self.html)          # S11 صودية شديدة
        self.assertIn("قيد النفاذية FAO", self.html)
        self.assertIn("الاتزان الأيوني", self.html)

    def test_report_shows_unavailable_not_zero(self):
        # S05 بورون غير مقاس وS06 بلا CO3 فيتعذر RSC والاتزان
        self.assertIn("غير متاح", self.html)
        self.assertIn('class="na"', self.html)

    def test_report_disclaims_prototype_and_suitability(self):
        self.assertIn("عينات اصطناعية", self.html)
        self.assertIn("غير مدمج في منتج Djemi", self.html)
        self.assertIn("تعتمد على المحصول والتربة والإدارة", self.html)
        self.assertIn("تبسيط معتمد", self.html)

    def test_report_has_no_external_resources(self):
        lowered = self.html.lower()
        for marker in ("http://", "https://", "<link", "<script", "src=",
                       "url(", "@import"):
            self.assertNotIn(marker, lowered)

    def test_generate_report_cli_writes_file(self):
        import generate_report
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "report.html"
            code = generate_report.main(
                [str(HERE / "reference_samples.csv"), "-o", str(output)])
            self.assertEqual(code, 0)
            written = output.read_text(encoding="utf-8")
            self.assertEqual(written.count("<svg"), 3)


if __name__ == "__main__":
    unittest.main()
