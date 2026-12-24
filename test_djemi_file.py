#!/usr/bin/env python3
"""اختبارات بنية ملف Djemi: ترويسات فرنسية، DMS، X/Y، وحدات افتراضية."""

from __future__ import annotations

import http.client
import threading
import unittest

from coordinates import CoordinateError, parse_coordinate, parse_coordinate_pair
from platform_app import make_server, process_upload
from xlsx_io import write_xlsx


def _multipart(fields: dict[str, str], filename: str,
               data: bytes) -> tuple[bytes, str]:
    boundary = "----iqw-djemi-boundary-9c2e"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8"))
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="file"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
        + data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


MAJOR_MG = [40.08, 12.15, 45.98, 3.91, 0, 122.04, 70.90, 52.83]


class CoordinateTests(unittest.TestCase):
    def test_dms_known_values(self) -> None:
        self.assertAlmostEqual(
            parse_coordinate("36°45'30\"N", "lat"),
            36 + 45 / 60 + 30 / 3600, places=12)
        self.assertAlmostEqual(
            parse_coordinate("3°10'15\"E", "lon"),
            3 + 10 / 60 + 15 / 3600, places=12)
        self.assertAlmostEqual(
            parse_coordinate("36° 45′ 30″ شمال", "lat"),
            36.75833333333333, places=12)
        self.assertAlmostEqual(
            parse_coordinate("3 10 15 O", "lon"), -3.1708333333333334,
            places=12)
        self.assertAlmostEqual(
            parse_coordinate("36°45.5'N", "lat"), 36.75833333333333,
            places=12)
        self.assertAlmostEqual(parse_coordinate("-36°45'", "lat"), -36.75)
        self.assertAlmostEqual(parse_coordinate("36,75", "lat"), 36.75)
        self.assertAlmostEqual(parse_coordinate("36.75", "lat"), 36.75)

    def test_dms_rejects_ambiguous_and_out_of_range(self) -> None:
        for text, axis in (
                ("36°60'N", "lat"), ("36°45'60\"N", "lat"),
                ("91°N", "lat"), ("181°E", "lon"),
                ("-36°45'N", "lat"), ("36°45'E", "lat"),
                ("36.5 30", "lat"), ("abc", "lon")):
            with self.assertRaises(CoordinateError, msg=text):
                parse_coordinate(text, axis)

    def test_coordinate_pair_dms_and_projected(self) -> None:
        kind, lat, lon = parse_coordinate_pair(
            "36°45'30\"N, 3°10'15\"E")
        self.assertEqual(kind, "degrees")
        self.assertAlmostEqual(lat, 36.75833333333333, places=12)
        self.assertAlmostEqual(lon, 3.1708333333333334, places=12)
        self.assertEqual(parse_coordinate_pair("512000, 4065000"),
                         ("projected", 512000.0, 4065000.0))


class DjemiFileHttpTests(unittest.TestCase):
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
        body, content_type = _multipart(fields or {}, filename, data)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", "/analyze", body=body,
                     headers={"Content-Type": content_type})
        response = conn.getresponse()
        page = response.read().decode("utf-8")
        conn.close()
        return response.status, page

    def test_french_headers_projected_xy_physical_report(self) -> None:
        headers = [
            "Échantillon", "X", "Y", "Niveau piézométrique (m)",
            "Référence piézométrique", "pH", "Oxygène dissous (mg/L)",
            "TDS (mg/L)", "Conductivité électrique (µS/cm)",
            "Ca2+ (mg/L)", "Mg2+", "Na+", "K+", "CO3--", "HCO3-",
            "Cl-", "SO4--", "Bore",
        ]
        rows = [headers]
        for index, (x, y, piezo, ph) in enumerate((
                (512000, 4065000, 12.5, 7.4),
                (513000, 4066000, 14.0, 9.1),
                (514000, 4064000, 11.2, 7.8)), start=1):
            rows.append([
                f"Échantillon {index}", x, y, piezo,
                "profondeur depuis la surface", ph, 6.8, 512, 800,
                *MAJOR_MG, 0.5,
            ])
        status, page = self._upload(
            "djemi.xlsx", write_xlsx(rows, sheet_name="Analyses"))
        self.assertEqual(status, 200, page[:3000])
        for needle in (
                "مطابقة أعمدة الملف", "Échantillon", "اسم العينة كما في الصف",
                "Niveau piézométrique (m)", "عمق الماء من سطح الأرض (بيزومتر)",
                "القياسات الفيزيائية وعمق البيزومتر", "الأكسجين الذائب",
                "الحموضة pH", "خارج المدى المعتاد",
                "إحداثيات إسقاطية X/Y", "نظام الإسقاط",
                "مؤشرات الصلاحية الـ14", "فئة USSL",
                "الوحدة من الترويسة نفسها: µS/cm",
                "وحدة افتراضية مختارة: mg/L"):
            self.assertIn(needle, page)
        self.assertGreaterEqual(page.count("<svg"), 3)  # المخططات الثلاثة
        self.assertNotIn("خريطة الاستيفاء IDW — EC (", page)

    def test_dms_coordinates_give_map_and_decimal_report(self) -> None:
        headers = [
            "Échantillon", "Région", "Date de prélèvement", "Latitude",
            "Longitude", "Niveau piézométrique (m)", "pH",
            "Oxygène dissous", "Conductivité électrique (µS/cm)",
            "Ca2+", "Mg2+", "Na+", "K+", "CO3--", "HCO3-", "Cl-",
            "SO4--",
        ]
        coords = [
            ("36°45'30\"N", "3°10'15\"E"),
            ("36°46'00\"N", "3°11'00\"E"),
            ("36°44'30\"N", "3°09'30\"E"),
            ("36°45'00\"N", "3°12'00\"E"),
        ]
        rows = [headers]
        for index, (lat, lon) in enumerate(coords, start=1):
            rows.append([
                f"Puits {index}", "Nord", "15/07/2026", lat, lon,
                10 + index, 7.5, 6.5, 800 + index * 100, *MAJOR_MG,
            ])
        status, page = self._upload(
            "dms.xlsx", write_xlsx(rows, sheet_name="Analyses"))
        self.assertEqual(status, 200, page[:3000])
        self.assertIn("36.7583", page)          # DMS محوّلة لعشري
        self.assertIn("36°45", page)            # النص الأصلي محفوظ
        self.assertIn("خريطة الاستيفاء IDW", page)
        self.assertGreaterEqual(page.count("<svg"), 4)  # 3 مخططات + خريطة

    def test_conflicting_headers_rejected_atomically(self) -> None:
        data = write_xlsx([
            ["Échantillon", "Ca2+", "Calcium", "Conductivité (µS/cm)"],
            ["S1", 40.08, 41.0, 800],
        ], sheet_name="Analyses")
        status, page = self._upload("conflict.xlsx", data)
        self.assertEqual(status, 422)
        self.assertIn("متنازعتان", page)
        self.assertIn("Ca2+", page)
        self.assertIn("Calcium", page)
        self.assertNotIn("/download/", page)

    def test_default_units_meq_and_microsiemens(self) -> None:
        data = write_xlsx([
            ["Échantillon", "Conductivité électrique", "Ca2+", "Mg2+",
             "Na+", "K+", "CO3--", "HCO3-", "Cl-", "SO4--"],
            ["S1", 800, 2, 1, 2, 0.1, 0, 2, 2, 1.1],
        ], sheet_name="Analyses")
        status, page = self._upload(
            "meq.xlsx", data,
            {"default_ion_unit": "meq/L", "default_ec_unit": "µS/cm"})
        self.assertEqual(status, 200, page[:3000])
        self.assertIn("وحدة افتراضية مختارة: meq/L", page)
        self.assertIn("وحدة افتراضية مختارة: µS/cm", page)
        self.assertIn("C3S1", page)

    def test_decimal_degrees_still_work(self) -> None:
        csv_data = (
            "Échantillon,Latitude,Longitude,Conductivité électrique,"
            "Ca2+,Mg2+,Na+,K+,CO3--,HCO3-,Cl-,SO4--\n"
            "S1,36.75,3.06,800,40.08,12.15,45.98,3.91,0,122.04,"
            "70.90,52.83\n"
        ).encode("utf-8")
        payload = process_upload(csv_data, "degres.csv")
        page = payload["report_html_template"]
        self.assertIn("36.75", page)
        self.assertIn("C3S1", page)
        self.assertEqual(payload["samples"], 1)


if __name__ == "__main__":
    unittest.main()
