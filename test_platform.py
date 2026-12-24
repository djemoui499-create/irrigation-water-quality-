#!/usr/bin/env python3
"""اختبارات منصة الويب عبر HTTP فعلي إلى خادم مؤقت على منفذ حر."""

from __future__ import annotations

import http.client
import re
import threading
import unittest
from pathlib import Path

from platform_app import build_template_xlsx, make_server
from xlsx_io import read_xlsx_dicts, write_xlsx

SCRIPT_DIR = Path(__file__).resolve().parent


def _multipart(fields: dict[str, str], filename: str,
               data: bytes) -> tuple[bytes, str]:
    boundary = "----iqw-test-boundary-7d1a"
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


class PlatformHttpTests(unittest.TestCase):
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

    def _request(self, method: str, path: str, body: bytes = b"",
                 content_type: str = "") -> tuple[int, dict, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Content-Type": content_type} if content_type else {}
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        conn.close()
        return response.status, response_headers, data

    def _upload(self, filename: str, data: bytes,
                fields: dict[str, str] | None = None):
        body, content_type = _multipart(fields or {}, filename, data)
        return self._request("POST", "/analyze", body, content_type)

    def test_home_and_templates(self) -> None:
        status, _headers, body = self._request("GET", "/")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("منصة تقييم جودة مياه الري", page)
        self.assertIn("/template.xlsx", page)
        self.assertIn('enctype="multipart/form-data"', page)
        self.assertNotIn("http://", page.replace("http://www.w3.org", ""))
        self.assertNotIn("https://", page)

        status, headers, template = self._request("GET", "/template.xlsx")
        self.assertEqual(status, 200)
        self.assertIn("sample_import_template.xlsx",
                      headers.get("content-disposition", ""))
        sheet, headers_row, rows = read_xlsx_dicts(template)
        self.assertEqual(sheet, "صيف 2026")
        self.assertIn("Échantillon", headers_row)
        self.assertIn("Niveau piézométrique (m)", headers_row)
        self.assertEqual(rows[0][1]["Échantillon"], "مثال-1")
        self.assertIn("مثال", rows[0][1]["Remarques"])

        status, _headers, csv_template = self._request("GET", "/template.csv")
        self.assertEqual(status, 200)
        self.assertIn(b"well_code", csv_template)

    def test_upload_template_xlsx_gives_detailed_report_and_downloads(self) -> None:
        template_path = SCRIPT_DIR / "sample_import_template.xlsx"
        data = (template_path.read_bytes() if template_path.is_file()
                else build_template_xlsx())
        status, _headers, body = self._upload(
            "sample_import_template.xlsx", data)
        self.assertEqual(status, 200, body[:2000])
        page = body.decode("utf-8")
        for needle in ("تقرير تقييم جودة مياه الري", "المؤشرات الـ14",
                       "مثال-1", "فئة USSL", "قيد النفاذية FAO",
                       "الاتزان الأيوني", "المقارنة الموسمية",
                       "ملخص المواسم", "صيف 2026", "شتاء 2026",
                       "عمق الماء من سطح الأرض",
                       "خريطة الاستيفاء IDW", "تنزيل النتائج"):
            self.assertIn(needle, page)
        self.assertGreaterEqual(page.count("<svg"), 3)
        match = re.search(r'href="(/download/[^"]+)/results\.xlsx"', page)
        self.assertIsNotNone(match, page[-2000:])
        base = match.group(1)

        status, _h, results = self._request("GET", f"{base}/results.xlsx")
        self.assertEqual(status, 200)
        _sheet, headers, rows = read_xlsx_dicts(results)
        self.assertIn("sar_value", headers)
        self.assertIn("boron_classification_ar", headers)
        self.assertIn(rows[0][1]["sample_code"],
                      ("مثال-1__winter-2026", "مثال-1__summer-2026"))
        self.assertIn("source_sheet", headers)
        self.assertIn("season_code", headers)
        self.assertNotEqual(rows[0][1]["sar_value"], "")

        status, _h, report = self._request("GET", f"{base}/report.html")
        self.assertEqual(status, 200)
        self.assertIn("مثال-1", report.decode("utf-8"))

        status, _h, csv_results = self._request("GET", f"{base}/results.csv")
        self.assertEqual(status, 200)
        self.assertIn("مثال-1".encode("utf-8"), csv_results)
        self.assertIn(b"source_sheet", csv_results)

    def test_bad_file_rejected_atomically_without_downloads(self) -> None:
        bad = write_xlsx([
            ["well_code", "sample_code", "sampled_at", "ca_value", "ca_unit"],
            ["W1", "S-OK", "2026-07-15", 40.08, "mg/L"],
            ["W1", "S-BAD", "2026-07-16", -5, "mg/L"],
        ], sheet_name="العينات")
        status, _headers, body = self._upload("bad.xlsx", bad)
        self.assertEqual(status, 422)
        page = body.decode("utf-8")
        self.assertIn("لم يُدخل أي شيء", page)
        self.assertIn("الصف 3", page)
        self.assertIn("ca_value", page)
        self.assertNotIn("/download/", page)
        self.assertNotIn("S-OK", page.split("صحّح الأخطاء")[0])

    def test_csv_upload_with_explicit_options(self) -> None:
        csv_data = (
            "well_code,sample_code,sampled_at,ca_value,ca_unit,mg_value,"
            "mg_unit,na_value,na_unit,k_value,k_unit,hco3_value,hco3_unit,"
            "cl_value,cl_unit,so4_value,so4_unit,ec_value,ec_unit\n"
            "W1,S1,2026-07-15,40.08,mg/L,12.15,mg/L,45.98,mg/L,3.91,mg/L,"
            "122.04,mg/L,70.90,mg/L,52.83,mg/L,0.8,dS/m\n"
        ).encode("utf-8")
        status, _headers, body = self._upload(
            "samples.csv", csv_data,
            {"assume_co3_zero": "1", "soil_permeability": "medium"})
        self.assertEqual(status, 200, body[:2000])
        page = body.decode("utf-8")
        self.assertIn("عومل كصفر بخيار صريح", page)
        self.assertIn("متوسطة", page)
        self.assertIn("S1", page)

    def test_unsupported_extension_rejected(self) -> None:
        status, _headers, body = self._upload("samples.txt", b"hello")
        self.assertEqual(status, 422)
        self.assertIn(".xlsx", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
