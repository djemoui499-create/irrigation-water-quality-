#!/usr/bin/env python3
"""اختبارات آخر معلومات Djemi المؤكدة.

الناقلية µS/cm، الأكسجين الذائب mg/L، البورون غير مقاس، لا عمود
منطقة، وآبار الموسمين ليست متطابقة وعدد العينات يختلف: فالمقارنة
الموسمية الرئيسية بتوجيه Djemi على كل آبار كل موسم كما أُخذت
عيناتها بما أنها منطقة واحدة، ويليها تحقق تكميلي على الآبار
المشتركة فقط، وآبار الموسم الواحد داخلة في متوسط موسمها الرئيسي
وخارج متوسطات التحقق التكميلي.
"""

from __future__ import annotations

import http.client
import threading
import unittest

from platform_app import build_template_xlsx, make_server
from xlsx_io import read_xlsx_workbook_dicts

# بلا عمود بورون وبلا عمود منطقة، وبلا وحدات في الترويسات:
# الافتراضات المؤكدة هي عناصر كبرى mg/L وناقلية µS/cm وأكسجين mg/L
HEADERS = [
    "Échantillon", "Latitude", "Longitude",
    "Niveau piézométrique", "TDS", "Oxygène dissous", "pH",
    "Conductivité électrique",
    "Ca2+", "Mg2+", "Na+", "K+", "CO3--", "HCO3-", "Cl-", "SO4--",
]

COORDS = {
    "Commun-A": ("36°45'30\"N", "3°10'15\"E"),
    "Commun-B": ("36°44'10\"N", "3°12'40\"E"),
    "Hiver-Seul-1": ("36°46'00\"N", "3°09'00\"E"),
    "Hiver-Seul-2": ("36°43'00\"N", "3°14'00\"E"),
    "Été-Seul-1": ("36°47'00\"N", "3°08'00\"E"),
}


def _row(name: str, piezo_m: float, ec_us_cm: float,
         dissolved_oxygen_mg_l: float) -> list:
    lat, lon = COORDS[name]
    return [name, lat, lon, piezo_m, 512, dissolved_oxygen_mg_l, 7.4,
            ec_us_cm, 40.08, 12.15, 45.98, 3.91, 0, 122.04, 70.90,
            52.83]


def _workbook() -> bytes:
    from xlsx_io import write_xlsx_workbook

    # شتاء: بئران مشتركان + بئران خاصان = 4 عينات/آبار
    winter = [HEADERS,
              _row("Commun-A", 10.0, 800, 6.0),
              _row("Commun-B", 12.0, 1000, 8.0),
              _row("Hiver-Seul-1", 20.0, 3000, 4.0),
              _row("Hiver-Seul-2", 22.0, 3000, 4.0)]
    # صيف: البئران المشتركان + بئر خاص واحد = 3 عينات/آبار
    summer = [HEADERS,
              _row("Commun-A", 13.0, 1000, 7.0),
              _row("Commun-B", 12.0, 1200, 7.0),
              _row("Été-Seul-1", 5.0, 100, 9.0)]
    return write_xlsx_workbook([
        ("Hiver 2026", winter), ("Été 2026", summer)])


class UnpairedSeasonsUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def _upload(self, filename: str, data: bytes) -> tuple[int, str]:
        boundary = "----iqw-unpaired-boundary"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", "/analyze", body=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}"})
        response = conn.getresponse()
        page = response.read().decode("utf-8")
        conn.close()
        return response.status, page

    def test_all_wells_main_and_paired_supplementary(self) -> None:
        status, page = self._upload("djemi-unpaired.xlsx", _workbook())
        self.assertEqual(status, 200, page[:2000])

        # ملخص كل موسم بعدد عيناته وآباره كما أُخذت فعلًا
        self.assertIn("ملخص المواسم", page)
        self.assertIn("الآبار المشتركة بين الموسمين: 2", page)
        self.assertIn("آبار شتاء 2026 فقط: 2", page)
        self.assertIn("آبار صيف 2026 فقط: 1", page)

        # القسم الرئيسي أولًا: متوسطا EC على كل آبار كل موسم
        # شتاء (800+1000+3000+3000)/4 µS/cm = 1.95 dS/m
        # صيف (1000+1200+100)/3 µS/cm = 0.767 dS/m، الفرق −1.183
        main_heading = "المقارنة الرئيسية — متوسط كل آبار كل موسم"
        supplementary_heading = "تحقق إضافي: الآبار المشتركة بين الموسمين"
        self.assertIn(main_heading, page)
        self.assertIn(supplementary_heading, page)
        self.assertLess(page.index(main_heading),
                        page.index(supplementary_heading))
        self.assertIn("متوسط كل الآبار — شتوي 2026", page)
        self.assertIn("متوسط كل الآبار — صيفي 2026", page)
        self.assertIn(">1.95<", page)
        self.assertIn(">0.767<", page)
        self.assertIn("−1.183", page)
        self.assertIn("4 بئرًا في الأول", page)
        self.assertIn("3 بئرًا في الثاني", page)
        # فرق عمق البيزومتر الرئيسي: صيف (13+12+5)/3=10
        # − شتاء (10+12+20+22)/4=16 فيساوي −6 m
        self.assertIn("نقص متوسط عمق الماء من السطح على كل آبار الموسم",
                      page)

        # ثم التحقق التكميلي: متوسطا EC على المشتركين فقط
        # شتاء (800+1000)/2 µS/cm = 0.9 dS/m، صيف (1000+1200)/2 = 1.1
        self.assertIn("متوسط المشتركة — شتوي 2026", page)
        self.assertIn("متوسط المشتركة — صيفي 2026", page)
        self.assertIn(">0.9<", page)
        self.assertIn(">1.1<", page)
        self.assertIn("2 بئر مشترك", page)
        # فرق عمق البيزومتر التكميلي: (13+12)/2 − (10+12)/2 = +1.5 m
        self.assertIn("1.5", page)
        self.assertIn("زاد عمق الماء من السطح في الآبار المشتركة", page)
        # شرح الفرق بين السؤالين وتنبيه اختلاف المجموعة
        self.assertIn("حالة المنطقة كما عُيّنت", page)
        self.assertIn("تغيّر الآبار نفسها", page)
        self.assertIn("قد يؤثر في متوسط كل الآبار حتى داخل منطقة واحدة",
                      page)

        # آبار الموسم الواحد بأسمائها ونتائجها: داخلة في الرئيسي،
        # خارج التحقق التكميلي
        for needle in (
                "الآبار المشتركة بين الموسمين — فروق كل بئر",
                "Commun-A", "Commun-B",
                "آبار شتاء 2026 فقط (2) — نتائجها منفصلة",
                "Hiver-Seul-1", "Hiver-Seul-2",
                "آبار صيف 2026 فقط (1) — نتائجها منفصلة",
                "Été-Seul-1",
                "داخلة في متوسط كل آبار موسمها في المقارنة الرئيسية",
                "خارج متوسطات التحقق التكميلي"):
            self.assertIn(needle, page)

        # خرائط كل موسم بآباره وعددها وتنبيه اختلاف المجموعتين
        self.assertIn("آبار شتاء 2026 المستخدمة في هذه الخريطة: 4 بئرًا",
                      page)
        self.assertIn("آبار صيف 2026 المستخدمة في هذه الخريطة: 3 بئرًا",
                      page)
        self.assertIn("اختلاف مجموعة الآبار وعددها بين الموسمين", page)

    def test_confirmed_defaults_boron_absent_and_no_region(self) -> None:
        status, page = self._upload("djemi-unpaired.xlsx", _workbook())
        self.assertEqual(status, 200, page[:2000])
        for needle in (
                "الناقلية µS/cm",
                "الأكسجين الذائب mg/L",
                "غير متاح — غير مقاس",
                "البورون غير مقاس",
                "لا عمود منطقة في الملف — كل الآبار مجموعة واحدة",
                "وحدة افتراضية مختارة: µS/cm"):
            self.assertIn(needle, page)
        # البورون الغائب لا يمنع بقية الحسابات والتقرير
        self.assertIn("مؤشرات الصلاحية الـ14", page)
        self.assertIn("/download/", page)

    def test_template_has_no_boron_or_region_columns(self) -> None:
        sheets = read_xlsx_workbook_dicts(build_template_xlsx())
        data_sheets = {name: headers for name, headers, _rows in sheets
                       if name != "قاموس البيانات"}
        self.assertEqual(set(data_sheets), {"صيف 2026", "شتاء 2026"})
        for headers in data_sheets.values():
            joined = " ".join(headers).lower()
            self.assertNotIn("bore", joined)
            self.assertNotIn("boron", joined)
            self.assertNotIn("région", joined)
            self.assertNotIn("region", joined)
            self.assertIn("Conductivité électrique (µS/cm)", headers)
            self.assertIn("Oxygène dissous (mg/L)", headers)


if __name__ == "__main__":
    unittest.main()
