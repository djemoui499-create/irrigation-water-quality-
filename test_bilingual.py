#!/usr/bin/env python3
"""اختبارات ثنائية اللغة: المنصة والملفات بالإنجليزية مع بقاء العربية."""

from __future__ import annotations

import http.client
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from charts import ChartPoint, ussl_chart
from header_aliases import map_headers
from import_samples import import_file
from irrigation_water_quality import assess_irrigation_water
from platform_app import make_server, process_upload
from xlsx_io import read_xlsx_dicts

SCRIPT_DIR = Path(__file__).resolve().parent
ARABIC = re.compile(r"[\u0600-\u06FF]")


def _multipart(fields: dict[str, str], filename: str,
               data: bytes) -> tuple[bytes, str]:
    boundary = "----iqw-bilingual-boundary-3c9e"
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


class BilingualHttpTests(unittest.TestCase):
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
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        headers = {"Content-Type": content_type} if content_type else {}
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        conn.close()
        return response.status, response_headers, data

    def _upload(self, path: str, filename: str, data: bytes,
                fields: dict[str, str] | None = None):
        body, content_type = _multipart(fields or {}, filename, data)
        return self._request("POST", path, body, content_type)

    def test_english_home_ltr_with_switcher_and_arabic_home_rtl(self) -> None:
        status, _h, body = self._request("GET", "/?lang=en")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn('<html lang="en" dir="ltr">', page)
        self.assertIn("Irrigation Water Quality Platform", page)
        self.assertIn('href="/?lang=ar"', page)
        self.assertIn('href="/?lang=en"', page)
        self.assertIn('action="/analyze?lang=en"', page)
        self.assertIn('name="lang" value="en"', page)
        # العربية الوحيدة المقصودة: اسم اللغة في المبدّل
        visible = re.sub(r"<style.*?</style>", "", page, flags=re.S)
        self.assertEqual(set(ARABIC.findall(visible)), set("العربية"))

        status, _h, body = self._request("GET", "/?lang=ar")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn('<html lang="ar" dir="rtl">', page)
        self.assertIn("منصة تقييم جودة مياه الري", page)
        self.assertIn('action="/analyze?lang=ar"', page)

    def test_english_upload_report_charts_comparison_and_pdf(self) -> None:
        # قالب بترويسات عربية/فرنسية يُقبل في الواجهة الإنجليزية كما هو
        data = (SCRIPT_DIR / "sample_import_template.xlsx").read_bytes()
        status, _h, body = self._upload(
            "/analyze?lang=en", "sample_import_template.xlsx", data,
            {"lang": "en"})
        self.assertEqual(status, 200, body[:2000])
        page = body.decode("utf-8")
        self.assertIn('<html lang="en" dir="ltr">', page)
        for needle in ("Irrigation Water Quality Report",
                       "the 14 indicators", "USSL class",
                       "FAO infiltration constraint", "Ionic balance",
                       "Seasonal comparison", "Summer 2026", "Winter 2026",
                       "Depth to water from ground surface",
                       "IDW interpolation map", "Download results",
                       "USSL chart", "Wilcox chart", "Doneen chart",
                       "Unavailable — not measured"):
            self.assertTrue(needle in page, needle)
        self.assertGreaterEqual(page.count("<svg"), 3)
        # العربية الباقية: أسماء العينات/الآبار من بيانات الملف فقط
        visible = re.sub(r"<style.*?</style>", "", page, flags=re.S)
        leftovers = {t.strip() for t in re.findall(r">([^<]+)<", visible)
                     if ARABIC.search(t)}
        self.assertTrue(all("مثال" in t for t in leftovers), leftovers)

        match = re.search(r'href="(/download/[^"]+)/report\.pdf"', page)
        self.assertIsNotNone(match, page[-2000:])
        base = match.group(1)
        status, headers, pdf = self._request("GET", f"{base}/report.pdf")
        if status == 503:  # لا محول PDF في البيئة: صفحة بديل إنجليزية
            self.assertIn(b"PDF", pdf)
            self.skipTest("no PDF converter in this environment")
        self.assertEqual(status, 200, pdf[:500])
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 10_000)
        self.assertIn("irrigation-water-report-en.pdf",
                      headers.get("content-disposition", ""))
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            with tempfile.TemporaryDirectory() as tmp:
                pdf_path = Path(tmp) / "report.pdf"
                pdf_path.write_bytes(pdf)
                text = subprocess.run(
                    [pdftotext, str(pdf_path), "-"],
                    capture_output=True, timeout=60).stdout.decode(
                        "utf-8", "ignore")
            self.assertIn("Irrigation Water Quality", text)

        status, headers, results = self._request(
            "GET", f"{base}/results.xlsx")
        self.assertEqual(status, 200)
        self.assertIn("irrigation-water-results-en.xlsx",
                      headers.get("content-disposition", ""))
        sheet, headers_row, _rows = read_xlsx_dicts(results)
        self.assertEqual(sheet, "Results")
        self.assertIn("boron_classification_en", headers_row)

    def test_english_error_for_bad_file_and_arabic_still_works(self) -> None:
        status, _h, body = self._upload(
            "/analyze?lang=en", "bad.xlsx", b"not an excel file",
            {"lang": "en"})
        self.assertIn(status, (400, 422))
        page = body.decode("utf-8")
        self.assertIn('<html lang="en" dir="ltr">', page)
        self.assertTrue("Errors in the uploaded file" in page, page[:500])
        visible = re.sub(r"<style.*?</style>", "", page, flags=re.S)
        leftovers = {t.strip() for t in re.findall(r">([^<]+)<", visible)
                     if ARABIC.search(t)}
        self.assertEqual(leftovers, {"العربية"})

        data = (SCRIPT_DIR / "sample_import_template.xlsx").read_bytes()
        status, _h, body = self._upload(
            "/analyze?lang=ar", "sample_import_template.xlsx", data,
            {"lang": "ar"})
        self.assertEqual(status, 200, body[:2000])
        page = body.decode("utf-8")
        self.assertIn('<html lang="ar" dir="rtl">', page)
        self.assertIn("تقرير تقييم جودة مياه الري", page)
        self.assertIn("المقارنة الموسمية", page)

    def test_english_template_uploads_with_same_numbers(self) -> None:
        en = process_upload(
            (SCRIPT_DIR / "sample_import_template.en.xlsx").read_bytes(),
            "sample_import_template.en.xlsx", lang="en")
        ar = process_upload(
            (SCRIPT_DIR / "sample_import_template.xlsx").read_bytes(),
            "sample_import_template.xlsx", lang="ar")
        self.assertIn("Summer 2026", en["report_html_template"])
        self.assertIn('<html lang="en" dir="ltr">',
                      en["report_html_template"])
        # القيم العددية للمثالين المشتركين متطابقة بين القالبين
        def sar_values(payload: dict) -> list[str]:
            _s, _h, rows = read_xlsx_dicts(payload["results_xlsx"])
            return sorted(str(row[1]["sar_value"]) for row in rows
                          if str(row[1]["sample_code"]).startswith(
                              ("EXAMPLE-1", "EXAMPLE-2", "مثال-1", "مثال-2")))
        self.assertEqual(sar_values(en), sar_values(ar))
        self.assertEqual(len(sar_values(en)), 4)


class BilingualUnitTests(unittest.TestCase):
    def test_calculator_english_classifications_and_warnings(self) -> None:
        result = assess_irrigation_water({
            "ca_mg_l": 80, "mg_mg_l": 24, "na_mg_l": 46, "k_mg_l": 4,
            "hco3_mg_l": 122, "cl_mg_l": 71, "so4_mg_l": 96,
            "ec_ds_m": 0.8})
        for indicator in result["indicators"].values():
            self.assertFalse(ARABIC.search(indicator["classification_en"]),
                             indicator)
        self.assertFalse(ARABIC.search(
            result["extra_assessments"]["fao_infiltration"]["classification_en"]))
        for warning in result["warnings_en"]:
            self.assertFalse(ARABIC.search(warning), warning)
        self.assertIn("not measured",
                      result["indicators"]["boron"].get("note_en", ""))

    def test_charts_and_header_mapping_english(self) -> None:
        chart = ussl_chart([ChartPoint("S1", 0.8, 2.0),
                            ChartPoint("S2", None, 1.0)], lang="en")
        self.assertIn("USSL chart", chart.svg)
        self.assertIn("Not plotted", chart.svg)
        self.assertEqual(chart.excluded[0].reason_en, "value unavailable")
        mapping, errors = map_headers(["Sample name", "Calcium (mg/L)"])
        self.assertEqual(errors, [])
        self.assertEqual(mapping[0]["label_en"],
                         "Sample name as in the row")
        self.assertFalse(ARABIC.search(mapping[1]["label_en"]))

    def test_import_report_english(self) -> None:
        result = import_file(
            SCRIPT_DIR / "sample_import_template.en.xlsx", "/tmp/iqw-en.db",
            dry_run=True, multi_sheet_seasons=True)
        self.assertTrue(result.ok, result.report_ar())
        self.assertIn("Validation succeeded", result.report_en())
        self.assertFalse(ARABIC.search(result.report_en()))

    def test_english_files_exist_alongside_arabic(self) -> None:
        for name in ("README.en.md", "equations-thresholds-sources.en.md",
                     "data-model.en.md", "sample_import_template.en.xlsx",
                     "sample_import_template.en.csv", "data-dictionary.en.csv",
                     "report-prototype.en.html",
                     "analysis-prototype.en.html",
                     "README.md", "equations-thresholds-sources.md",
                     "data-model.md", "sample_import_template.xlsx",
                     "sample_import_template.csv", "data-dictionary.csv",
                     "report-prototype.html", "analysis-prototype.html"):
            self.assertTrue((SCRIPT_DIR / name).is_file(), name)
        prototype = (SCRIPT_DIR / "report-prototype.en.html").read_text(
            encoding="utf-8")
        self.assertIn('<html lang="en" dir="ltr">', prototype)
        self.assertFalse(ARABIC.search(prototype))
        analysis = (SCRIPT_DIR / "analysis-prototype.en.html").read_text(
            encoding="utf-8")
        self.assertIn('<html lang="en" dir="ltr">', analysis)
        self.assertFalse(ARABIC.search(analysis))


if __name__ == "__main__":
    unittest.main()
