#!/usr/bin/env python3
"""اختبارات تصدير PDF: رفع Excel عبر HTTP ثم تحميل التقرير PDF."""

from __future__ import annotations

import http.client
import os
import re
import shutil
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

import pdf_export
from platform_app import build_template_xlsx, make_server

SCRIPT_DIR = Path(__file__).resolve().parent


def _multipart(filename: str, data: bytes) -> tuple[bytes, str]:
    boundary = "----iqw-pdf-test-boundary"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="file"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
        + data + f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return body, f"multipart/form-data; boundary={boundary}"


class PdfExportUnitTests(unittest.TestCase):
    def test_none_converter_is_unavailable(self) -> None:
        with mock.patch.dict(os.environ, {"IQW_PDF_CONVERTER": "none"}):
            self.assertIsNone(pdf_export.detect_converter())
            self.assertFalse(pdf_export.pdf_available())
            with self.assertRaises(pdf_export.PdfUnavailable):
                pdf_export.convert_html_to_pdf("<html><body>تقرير</body></html>")

    def test_prepare_print_html(self) -> None:
        prepared = pdf_export.prepare_print_html(
            "<html><head><title>ت</title></head><body>"
            "<details><summary>تفاصيل</summary>محتوى</details>"
            "</body></html>")
        self.assertIn("<details open>", prepared)
        self.assertIn("@page", prepared)
        self.assertIn("size: A4", prepared)
        self.assertIn("counter(page)", prepared)
        self.assertIn(".downloads", prepared)


class PdfHttpTests(unittest.TestCase):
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
        conn = http.client.HTTPConnection("127.0.0.1", self.port,
                                          timeout=180)
        headers = {"Content-Type": content_type} if content_type else {}
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        response_headers = {k.lower(): v for k, v in response.getheaders()}
        conn.close()
        return response.status, response_headers, data

    def _upload_template(self) -> str:
        template_path = SCRIPT_DIR / "sample_import_template.xlsx"
        data = (template_path.read_bytes() if template_path.is_file()
                else build_template_xlsx())
        body, content_type = _multipart("sample_import_template.xlsx", data)
        status, _headers, page_bytes = self._request(
            "POST", "/analyze", body, content_type)
        self.assertEqual(status, 200, page_bytes[:2000])
        page = page_bytes.decode("utf-8")
        self.assertIn("تحميل التقرير PDF", page)
        match = re.search(r'href="(/download/[^"]+)/report\.pdf"', page)
        self.assertIsNotNone(match, page[-2000:])
        return match.group(1)

    def test_upload_then_download_pdf(self) -> None:
        base = self._upload_template()
        status, headers, pdf = self._request("GET", f"{base}/report.pdf")
        if pdf_export.detect_converter() is None:
            # بيئة بلا محول: رسالة وبديل طباعة، لا خطأ 500.
            self.assertEqual(status, 503)
            self.assertIn("Ctrl+P", pdf.decode("utf-8"))
            return
        self.assertEqual(status, 200, pdf[:500])
        self.assertEqual(headers.get("content-type"), "application/pdf")
        self.assertIn("irrigation-water-report.pdf",
                      headers.get("content-disposition", ""))
        self.assertTrue(pdf.startswith(b"%PDF"), pdf[:20])
        self.assertGreater(len(pdf), 10_000)
        # تحميل ثانٍ من الذاكرة المؤقتة يعطي الملف نفسه.
        status, _h, pdf_again = self._request("GET", f"{base}/report.pdf")
        self.assertEqual(status, 200)
        self.assertEqual(pdf_again, pdf)
        if shutil.which("pdfinfo"):
            info = subprocess.run(
                ["pdfinfo", "-"], input=pdf, stdout=subprocess.PIPE,
                check=False).stdout.decode("utf-8", "ignore")
            pages = re.search(r"Pages:\s+(\d+)", info)
            self.assertIsNotNone(pages, info)
            self.assertGreater(int(pages.group(1)), 0)
        if shutil.which("pdftotext"):
            text = subprocess.run(
                ["pdftotext", "-layout", "-", "-"], input=pdf,
                stdout=subprocess.PIPE, check=False).stdout.decode(
                    "utf-8", "ignore")
            self.assertIn("تقرير تقييم جودة مياه الري", text)
            self.assertIn("ملخص العملية", text)

    def test_missing_converter_falls_back_without_breaking_downloads(
            self) -> None:
        base = self._upload_template()
        with mock.patch.dict(os.environ, {"IQW_PDF_CONVERTER": "none"}):
            status, _headers, body = self._request(
                "GET", f"{base}/report.pdf")
        self.assertEqual(status, 503)
        page = body.decode("utf-8")
        self.assertIn("تعذّر توليد PDF", page)
        self.assertIn("Ctrl+P", page)
        self.assertIn(f"{base}/report.html", page)
        # بقية التنزيلات تعمل كما هي.
        for kind in ("report.html", "results.xlsx", "results.csv"):
            status, _h, data = self._request("GET", f"{base}/{kind}")
            self.assertEqual(status, 200, kind)
            self.assertGreater(len(data), 100, kind)


if __name__ == "__main__":
    unittest.main()
