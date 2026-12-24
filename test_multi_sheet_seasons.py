#!/usr/bin/env python3
"""اختبارات بنية Djemi المؤكدة: كل موسم في ورقة Excel منفصلة.

البيزومتر عمق الماء من سطح الأرض بالمتر، والعناصر الكبرى شاملة
CO3 وHCO3 منفصلين بوحدة mg/L افتراضيًا، واسم العينة نفسه في
ورقتي موسمين هو البئر نفسه في موسمين لا تكرار مرفوض.
"""

from __future__ import annotations

import csv
import http.client
import io
import re
import threading
import unittest

from platform_app import make_server, process_upload
from sheet_seasons import is_auxiliary_sheet, parse_sheet_season
from xlsx_io import read_xlsx_dicts, write_xlsx_workbook

HEADERS = [
    "Échantillon", "Latitude", "Longitude",
    "Niveau piézométrique (m)", "TDS (mg/L)", "Oxygène dissous (mg/L)",
    "pH", "Conductivité électrique (µS/cm)",
    "Ca2+", "Mg2+", "Na+", "K+", "CO3--", "HCO3-", "Cl-", "SO4--",
    "Bore",
]


def _row(name: str, lat: str, lon: str, piezo: float,
         ec_us: float = 800) -> list:
    # عناصر كبرى mg/L بلا وحدة في الترويسة: الافتراضي المؤكد mg/L
    return [name, lat, lon, piezo, 512, 6.8, 7.4, ec_us,
            40.08, 12.15, 45.98, 3.91, 0, 122.04, 70.90, 52.83, 0.5]


def _workbook(summer_piezo=(12.5, 15.0, 11.0),
              winter_piezo=(10.0, 12.8, 9.5),
              summer_name="Été 2026", winter_name="Hiver 2026",
              bad_second_sheet=False) -> bytes:
    coords = [("36°45'30\"N", "3°10'15\"E"),
              ("36°44'10\"N", "3°12'40\"E"),
              ("36°46'00\"N", "3°09'00\"E")]
    names = ["Puits-A", "Puits-B", "Puits-C"]
    summer = [HEADERS] + [
        _row(n, lat, lon, piezo)
        for n, (lat, lon), piezo in zip(names, coords, summer_piezo)]
    winter = [HEADERS] + [
        _row(n, lat, lon, piezo, ec_us=700)
        for n, (lat, lon), piezo in zip(names, coords, winter_piezo)]
    if bad_second_sheet:
        winter[1][8] = -40.08  # Ca سالب في الورقة الثانية
    return write_xlsx_workbook([
        (summer_name, summer),
        (winter_name, winter),
        ("قاموس البيانات", [["column_name", "description_ar"],
                            ["piezometric_value", "عمق الماء من السطح"]]),
    ])


class SheetSeasonParsingTests(unittest.TestCase):
    def test_accepted_sheet_names(self) -> None:
        cases = {
            "صيف 2026": ("summer", 2026),
            "شتاء 2026": ("winter", 2026),
            "Été 2026": ("summer", 2026),
            "Hiver 2026": ("winter", 2026),
            "Hiver 2026-2027": ("winter", 2026),
            "Campagne été 2026": ("summer", 2026),
            "Campagne hiver 2026": ("winter", 2026),
            "Summer 2026": ("summer", 2026),
            "Winter 2026": ("winter", 2026),
            "صيفي 2027": ("summer", 2027),
            "شتوي 2027": ("winter", 2027),
        }
        for name, (season, year) in cases.items():
            parsed = parse_sheet_season(name)
            self.assertEqual(parsed["season"], season, name)
            self.assertEqual(parsed["year"], year, name)
            self.assertIsNone(parsed["error_ar"], name)

    def test_unknown_or_ambiguous_sheet_not_guessed(self) -> None:
        for name in ("العينات", "campagne 2026", "صيف وشتاء 2026",
                     "Sheet1"):
            parsed = parse_sheet_season(name)
            self.assertIsNone(parsed["season"], name)
            self.assertIn("لا يُخمَّن", parsed["error_ar"], name)
        # سنة غائبة: موسم معروف وسنة None تُسدّ صراحة عند الرفع فقط
        parsed = parse_sheet_season("Été")
        self.assertEqual(parsed["season"], "summer")
        self.assertIsNone(parsed["year"])

    def test_auxiliary_sheets(self) -> None:
        for name in ("قاموس البيانات", "Data dictionary", "Instructions",
                     "تعليمات", "Dictionnaire des données"):
            self.assertTrue(is_auxiliary_sheet(name), name)
        self.assertFalse(is_auxiliary_sheet("صيف 2026"))


class MultiSheetUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def _upload(self, filename: str, data: bytes,
                fields: dict[str, str] | None = None):
        boundary = "----iqw-multi-boundary"
        chunks = []
        for name, value in (fields or {}).items():
            chunks.append(
                f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8"))
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
            + data + b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(chunks)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", "/analyze", body=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        response = conn.getresponse()
        payload = response.read()
        conn.close()
        return response.status, payload.decode("utf-8")

    def test_two_season_sheets_report_comparison_and_depth(self) -> None:
        status, page = self._upload("djemi.xlsx", _workbook())
        self.assertEqual(status, 200, page[:2000])
        for needle in (
                "ملخص المواسم", "صيف 2026", "شتاء 2026",
                "Été 2026", "Hiver 2026", "Puits-A",
                "عمق الماء من سطح الأرض (بيزومتر)",
                "المقارنة الموسمية — كل آبار كل موسم (2026)",
                "المقارنة الرئيسية — متوسط كل آبار كل موسم",
                "تحقق إضافي: الآبار المشتركة بين الموسمين",
                "زاد عمق الماء من السطح، أي انخفض منسوب الماء",
                "خريطة الاستيفاء IDW — EC (صيف 2026)",
                "خريطة الاستيفاء IDW — EC (شتاء 2026)",
                "وحدة افتراضية مختارة: mg/L",
                "وعمق البيزومتر من سطح الأرض بالمتر"):
            self.assertIn(needle, page)
        # فرق عمق البيزومتر: متوسط صيف 12.833 − شتاء 10.767 = +2.067 م
        self.assertIn("2.067", page)
        # تنزيلات تحمل الموسم وورقة المصدر
        match = re.search(r'href="(/download/[^"]+)/results\.csv"', page)
        self.assertIsNotNone(match)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", match.group(1) + "/results.csv")
        response = conn.getresponse()
        csv_text = response.read().decode("utf-8-sig")
        conn.close()
        self.assertEqual(response.status, 200)
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["source_sheet"] for r in rows},
                         {"Été 2026", "Hiver 2026"})
        self.assertEqual({r["season_code"] for r in rows},
                         {"summer", "winter"})
        self.assertEqual(
            {r["sample_code"] for r in rows if r["sample_name"] == "Puits-A"},
            {"Puits-A__summer-2026", "Puits-A__winter-2026"})
        self.assertTrue(all(
            r["piezometric_reference"] == "عمق الماء من سطح الأرض"
            for r in rows))
        self.assertTrue(all(r["piezometric_unit"] == "m" for r in rows))

    def test_unknown_season_sheet_rejected_without_guessing(self) -> None:
        data = write_xlsx_workbook([
            ("صيف 2026", [HEADERS, _row("Puits-A", "36°45'30\"N",
                                         "3°10'15\"E", 12.5)]),
            ("بيانات أخرى", [HEADERS, _row("Puits-A", "36°45'30\"N",
                                           "3°10'15\"E", 10.0)]),
        ])
        status, page = self._upload(
            "unknown.xlsx", data, {"sheet_mode": "multi"})
        self.assertEqual(status, 422)
        self.assertIn("بيانات أخرى", page)
        self.assertIn("لا يُخمَّن", page)
        self.assertNotIn("/download/", page)

    def test_error_in_second_sheet_rejects_whole_workbook(self) -> None:
        status, page = self._upload(
            "bad.xlsx", _workbook(bad_second_sheet=True))
        self.assertEqual(status, 422)
        self.assertIn("Hiver 2026", page)
        self.assertIn("الصف 2", page)
        self.assertIn("لم يُدخل أي شيء", page)
        self.assertNotIn("/download/", page)

    def test_missing_year_needs_explicit_default(self) -> None:
        data = _workbook(summer_name="Été", winter_name="Hiver")
        status, page = self._upload("noyear.xlsx", data)
        self.assertEqual(status, 422)
        self.assertIn("سنة", page)
        status, page = self._upload(
            "noyear.xlsx", data, {"season_year_default": "2026"})
        self.assertEqual(status, 200, page[:2000])
        self.assertIn("صيف 2026", page)
        self.assertIn("شتاء 2026", page)

    def test_single_sheet_mode_still_works(self) -> None:
        payload = process_upload(
            _workbook(), "djemi.xlsx", sheet_mode="single",
            sheet_name="Été 2026")
        self.assertEqual(payload["samples"], 3)
        self.assertIn("صيف 2026", payload["report_html_template"])


if __name__ == "__main__":
    unittest.main()
