#!/usr/bin/env python3
"""اختبارات المقارنات والترتيب وخرائط IDW والصفحة المولّدة.

تستخدم قاعدة آبار اصطناعية مؤقتة من synthetic_wells.py، وقيم IDW
متوقعة محسوبة استقلالًا (نقطة بئر، ووسط بئرين متساويي البعد).
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from analysis import (
    aggregate_values,
    classify_band,
    compare_seasons,
    compare_values,
    filter_samples,
    map_points,
    rank_wells,
)
from generate_analysis_report import build_analysis_html
from idw import IDWError, idw_grid, idw_value, project_points, unproject
from synthetic_wells import build_synthetic_db


def _point(lat: float, lon: float, value: float, code: str = "W") -> dict:
    return {"well_code": code, "latitude_wgs84": lat,
            "longitude_wgs84": lon, "value": value}


class IDWTests(unittest.TestCase):
    def test_value_at_well_location_returns_well_value(self):
        xy = [(0.0, 0.0, 1.5), (1000.0, 0.0, 3.0), (0.0, 1000.0, 4.5)]
        self.assertEqual(idw_value(xy, 1000.0, 0.0), 3.0)

    def test_midpoint_of_two_equidistant_wells_is_mean(self):
        # بئران متساويا البعد عن الوسط: الوزنان متساويان مهما كان الأسّ
        xy = [(-1000.0, 0.0, 2.0), (1000.0, 0.0, 6.0)]
        for power in (1.0, 2.0, 3.0):
            self.assertAlmostEqual(
                idw_value(xy, 0.0, 0.0, power=power), 4.0, places=12)

    def test_closer_well_dominates_with_power_two(self):
        # مسافتان 1 و2: الوزنان 1 و1/4، فالقيمة (0×1 + 10×0.25)/1.25 = 2
        xy = [(0.0, 0.0, 0.0), (3.0, 0.0, 10.0)]
        self.assertAlmostEqual(idw_value(xy, 1.0, 0.0, power=2.0), 2.0)

    def test_fewer_than_three_points_refused(self):
        with self.assertRaises(IDWError):
            project_points([_point(36.7, 3.0, 1.0), _point(36.8, 3.1, 2.0)])
        with self.assertRaises(IDWError):
            idw_grid([_point(36.7, 3.0, 1.0)])

    def test_duplicate_locations_merged_and_may_refuse(self):
        points = [_point(36.7, 3.0, 1.0, "A"), _point(36.7, 3.0, 3.0, "B"),
                  _point(36.8, 3.1, 2.0, "C")]
        with self.assertRaises(IDWError):  # موقعان متميزان فقط بعد الدمج
            project_points(points)

    def test_wide_extent_refused(self):
        # امتداد يفوق 500 كم: الإسقاط المحلي التقريبي غير مناسب
        points = [_point(30.0, 0.0, 1.0, "A"), _point(30.0, 8.0, 2.0, "B"),
                  _point(36.0, 4.0, 3.0, "C")]
        with self.assertRaises(IDWError):
            project_points(points)

    def test_projection_is_metric_not_degrees(self):
        # درجة خط عرض ≈ 111.2 كم؛ ودرجة خط طول عند خط عرض 60 ≈ نصفها
        points = [_point(60.0, 0.0, 1.0, "A"), _point(61.0, 0.0, 2.0, "B"),
                  _point(60.0, 1.0, 3.0, "C")]
        projected = project_points(points)
        by_code = {p["well_code"]: p for p in projected["points"]}
        dy = abs(by_code["B"]["y_m"] - by_code["A"]["y_m"])
        dx = abs(by_code["C"]["x_m"] - by_code["A"]["x_m"])
        self.assertAlmostEqual(dy, 111_195, delta=50)
        self.assertAlmostEqual(dx / dy, 0.5, delta=0.01)

    def test_projection_round_trip(self):
        points = [_point(36.70, 3.00, 1.0, "A"), _point(36.80, 3.10, 2.0, "B"),
                  _point(36.75, 3.20, 3.0, "C")]
        projected = project_points(points)
        for point in projected["points"]:
            lat, lon = unproject(point["x_m"], point["y_m"],
                                 projected["origin_latitude"],
                                 projected["origin_longitude"])
            self.assertAlmostEqual(lat, point["latitude_wgs84"], places=9)
            self.assertAlmostEqual(lon, point["longitude_wgs84"], places=9)

    def test_grid_shape_and_value_range(self):
        points = [_point(36.70, 3.00, 0.5, "A"), _point(36.80, 3.10, 1.5, "B"),
                  _point(36.72, 3.18, 2.5, "C"), _point(36.66, 3.08, 1.0, "D")]
        grid = idw_grid(points, nx=10, ny=8, power=2.0)
        self.assertEqual(len(grid["rows"]), 8)
        self.assertTrue(all(len(row) == 10 for row in grid["rows"]))
        values = [cell["value"] for row in grid["rows"] for cell in row]
        # IDW لا يخرج عن مدى القيم المقاسة
        self.assertGreaterEqual(min(values), 0.5)
        self.assertLessEqual(max(values), 2.5)
        # الصف الأول شمالي: خط عرضه أعلى من الصف الأخير
        self.assertGreater(grid["rows"][0][0]["latitude_wgs84"],
                           grid["rows"][-1][0]["latitude_wgs84"])

    def test_invalid_power_refused(self):
        with self.assertRaises(IDWError):
            idw_value([(0.0, 0.0, 1.0)], 1.0, 1.0, power=0.0)


class AggregationTests(unittest.TestCase):
    def test_latest_uses_one_sample_mean_uses_all_available(self):
        dated = [("2026-07-15", 1.0), ("2026-08-20", 3.0),
                 ("2026-09-01", None)]
        latest = aggregate_values(dated, "latest")
        self.assertEqual((latest["value"], latest["n_used"],
                          latest["n_available"], latest["n_total"]),
                         (3.0, 1, 2, 3))
        mean = aggregate_values(dated, "mean")
        self.assertEqual((mean["value"], mean["n_used"]), (2.0, 2))

    def test_compare_with_unavailable_has_no_difference(self):
        result = compare_values(None, 2.0)
        self.assertIsNone(result["difference"])
        self.assertIsNone(result["percent_change"])
        self.assertIsNotNone(result["note_ar"])

    def test_compare_percent_change_and_zero_base(self):
        result = compare_values(2.0, 3.0)
        self.assertEqual((result["difference"], result["percent_change"]),
                         (1.0, 50.0))
        zero = compare_values(0.0, 1.0)
        self.assertEqual(zero["difference"], 1.0)
        self.assertIsNone(zero["percent_change"])
        # RSC سالب الأساس: النسبة بإشارة الفرق وبمقام |الأساس|
        negative = compare_values(-2.0, -1.0)
        self.assertEqual(negative["percent_change"], 50.0)

    def test_band_boundaries_match_approved_calculator(self):
        self.assertIn("طفيف", classify_band("ec", 0.7)["classification_ar"])
        self.assertIn("طفيف", classify_band("ec", 3.0)["classification_ar"])
        self.assertIn("شديد", classify_band("ec", 3.01)["classification_ar"])
        self.assertIn("جيد", classify_band("na_percent_ssp", 20)["classification_ar"])
        self.assertIn("II", classify_band("pi", 75)["classification_ar"])
        self.assertIn("I —", classify_band("pi", 75.01)["classification_ar"])
        self.assertIn("ضمن النطاق",
                      classify_band("so4", 20)["classification_ar"])
        self.assertIsNone(classify_band("ec", None))


class SyntheticDatabaseTests(unittest.TestCase):
    """قاعدة اصطناعية مؤقتة: منطقتان و12 بئرًا وموسمان."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.db = build_synthetic_db(Path(cls._tmp.name) / "synthetic.db")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_filter_by_region_well_and_season(self):
        north_summer = filter_samples(
            self.db, region_code="SYN-NORTH",
            season_code="summer", season_year=2026)
        self.assertEqual(len(north_summer), 8)  # 7 آبار + عينة إضافية
        well = filter_samples(self.db, well_code="SYN-N02")
        self.assertEqual(len(well), 3)  # صيفيتان وشتوية
        winter = filter_samples(self.db, season_code="winter",
                                season_year=2026)
        # شتاء 2026 عيناته في كانون الثاني 2027 بسنة بدء الموسم
        self.assertTrue(all(s["sampled_at"].startswith("2027-01")
                            for s in winter))

    def test_region_comparison_all_14_indicators_with_counts(self):
        comparison = compare_seasons(
            self.db, season_year=2026, region_code="SYN-NORTH")
        self.assertEqual(len(comparison["rows"]), 14)
        by_code = {row["indicator_code"]: row for row in comparison["rows"]}
        ec = by_code["ec"]
        self.assertGreater(ec["value_b"], ec["value_a"])  # الصيف أملح
        self.assertAlmostEqual(ec["difference"],
                               ec["value_b"] - ec["value_a"])
        self.assertEqual((ec["n_wells_used_a"], ec["n_wells_used_b"]), (7, 7))
        self.assertEqual((ec["n_samples_used_a"], ec["n_samples_total_b"]),
                         (7, 8))  # أحدث عينة: 7 مساهمة من 8 صيفية
        # البورون ناقص شتاءً في بئر، وRSC ناقص صيفًا في بئر (CO3 ناقص)
        self.assertEqual(by_code["boron"]["n_wells_used_a"], 6)
        self.assertEqual(by_code["rsc"]["n_wells_used_b"], 6)
        self.assertIn("أحدث عينة", comparison["aggregation_ar"])

    def test_well_comparison_unavailable_indicator(self):
        # SYN-N03 بلا بورون شتاءً: في الرئيسي على كل الآبار قيمة
        # الصيف وحدها ظاهرة بلا فرق، وفي التكميلي على المشتركة لا
        # متوسط ولا فرق ولا نسبة
        comparison = compare_seasons(
            self.db, season_year=2026, well_code="SYN-N03")
        boron = next(r for r in comparison["rows"]
                     if r["indicator_code"] == "boron")
        self.assertIsNone(boron["value_a"])
        self.assertIsNotNone(boron["value_b"])
        self.assertEqual(boron["n_wells_used_a"], 0)
        self.assertEqual(boron["n_wells_used_b"], 1)
        paired_boron = next(r for r in comparison["paired_rows"]
                            if r["indicator_code"] == "boron")
        self.assertIsNone(paired_boron["value_a"])
        self.assertIsNone(paired_boron["value_b"])
        self.assertEqual(paired_boron["n_paired_wells"], 0)
        common = comparison["common_wells"][0]["measures"]["boron"]
        self.assertIsNone(common["value_a"])
        self.assertIsNotNone(common["value_b"])
        self.assertIsNone(boron["difference"])
        self.assertIsNone(boron["percent_change"])

    def test_mean_aggregation_changes_value_and_counts(self):
        latest = rank_wells(
            self.db, region_code="SYN-NORTH", indicator="ec",
            season_code="summer", season_year=2026, aggregation="latest")
        mean = rank_wells(
            self.db, region_code="SYN-NORTH", indicator="ec",
            season_code="summer", season_year=2026, aggregation="mean")
        latest_n02 = next(r for r in latest["rows"]
                          if r["well_code"] == "SYN-N02")
        mean_n02 = next(r for r in mean["rows"]
                        if r["well_code"] == "SYN-N02")
        self.assertEqual((latest_n02["n_used"], latest_n02["n_total"]), (1, 2))
        self.assertEqual((mean_n02["n_used"], mean_n02["n_total"]), (2, 2))
        self.assertNotAlmostEqual(latest_n02["value"], mean_n02["value"])
        self.assertEqual(latest_n02["sampled_at"], "2026-08-20")

    def test_ranking_order_counts_and_unavailable_last(self):
        ranking = rank_wells(
            self.db, region_code="SYN-NORTH", indicator="boron",
            season_code="winter", season_year=2026)
        values = [r["value"] for r in ranking["rows"] if r["value"] is not None]
        self.assertEqual(values, sorted(values, reverse=True))
        last = ranking["rows"][-1]
        self.assertEqual(last["well_code"], "SYN-N03")  # بورون غير مقاس
        self.assertIsNone(last["value"])
        self.assertIsNone(last["rank"])
        self.assertIn("غير متاح", last["note_ar"])
        self.assertTrue(all(r["n_total"] >= 1 for r in ranking["rows"]))

    def test_map_points_exclude_well_without_coordinates(self):
        data = map_points(
            self.db, indicator="ec", season_code="summer",
            season_year=2026, region_code="SYN-NORTH")
        self.assertEqual(len(data["points"]), 6)
        self.assertEqual(data["excluded"],
                         [{"well_code": "SYN-N07",
                           "reason_ar": "إحداثيات غير متاحة",
                           "reason_en": "Coordinates unavailable"}])
        self.assertTrue(any("استُبعد" in w for w in data["warnings_ar"]))

    def test_html_has_map_tables_banner_and_no_external_resources(self):
        page = build_analysis_html(
            self.db, region_code="SYN-NORTH", indicator="ec",
            season_year=2026)
        self.assertIn('dir="rtl"', page)
        self.assertIn("بيانات آبار اصطناعية", page)
        self.assertIn("غير مدمج في منتج Djemi", page)
        self.assertIn("<svg", page)
        self.assertIn("SYN-N06", page)          # نقطة بئر على الخريطة
        self.assertIn("المقارنة الموسمية", page)
        self.assertIn("ترتيب آبار المنطقة", page)
        self.assertIn("خريطة الاستيفاء IDW", page)
        self.assertIn("لا قيد ملوحة (FAO)", page)  # مفتاح ألوان EC
        self.assertIn("أحدث عينة متاحة القيمة", page)  # التجميع معلن
        for forbidden in ("http://", "https://", "<script", "<link",
                          "url(", "src="):
            self.assertNotIn(forbidden, page)

    def test_html_map_refusal_still_shows_tables(self):
        # منطقة جنوبية بمؤشر وموسم لا عينات فيه: لا خريطة، والجداول تبقى
        page = build_analysis_html(
            self.db, region_code="SYN-SOUTH", indicator="ec",
            season_year=2030)
        self.assertIn("لا خريطة", page)
        self.assertIn("المقارنة الموسمية", page)
        self.assertNotIn("<svg", page)


if __name__ == "__main__":
    unittest.main()
