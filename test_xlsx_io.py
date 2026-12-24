#!/usr/bin/env python3
"""اختبارات قراءة/كتابة .xlsx دون مكتبات خارجية."""

from __future__ import annotations

import io
import unittest
import zipfile
from datetime import date, datetime

from xlsx_io import (
    XlsxError,
    read_xlsx_dicts,
    read_xlsx_rows,
    sheet_names,
    write_xlsx,
    write_xlsx_workbook,
)


class RoundTripTests(unittest.TestCase):
    def test_arabic_numbers_dates_empty_and_below_detection(self) -> None:
        data = write_xlsx_workbook([
            ("العينات", [
                ["well_code", "sampled_at", "analyzed_at", "ca_value",
                 "boron_value", "notes_ar", "flag"],
                ["بئر-1", date(2026, 7, 15), datetime(2026, 7, 20, 9, 30),
                 40.08, "<0.10", "مثال توضيحي", True],
                ["W2", date(2027, 1, 10), None, 0, None, "", False],
            ]),
            ("قاموس البيانات", [["العمود", "الوصف"], ["ca_value", "كالسيوم"]]),
        ])
        self.assertEqual(sheet_names(data), ["العينات", "قاموس البيانات"])
        name, rows = read_xlsx_rows(data)
        self.assertEqual(name, "العينات")
        self.assertEqual(rows[1][1][0], "بئر-1")
        self.assertEqual(rows[1][1][1], date(2026, 7, 15))
        self.assertEqual(rows[1][1][2], datetime(2026, 7, 20, 9, 30))
        self.assertEqual(rows[1][1][3], 40.08)
        self.assertEqual(rows[1][1][4], "<0.10")
        self.assertEqual(rows[1][1][6], True)
        self.assertEqual(rows[2][1][3], 0)
        # الفراغات لا تتحول إلى صفر
        self.assertIsNone(rows[2][1][4])
        self.assertIsNone(rows[2][1][5])
        sheet, headers, dict_rows = read_xlsx_dicts(data)
        self.assertEqual(sheet, "العينات")
        self.assertEqual(headers[0], "well_code")
        self.assertEqual(dict_rows[0][1]["sampled_at"], "2026-07-15")
        self.assertEqual(dict_rows[0][1]["boron_value"], "<0.10")
        self.assertEqual(dict_rows[1][1]["boron_value"], "")
        _name, dictionary = read_xlsx_rows(data, sheet_name="قاموس البيانات")
        self.assertEqual(dictionary[1][1], ["ca_value", "كالسيوم"])

    def test_unknown_sheet_lists_available(self) -> None:
        data = write_xlsx([["a"], [1]], sheet_name="بيانات")
        with self.assertRaisesRegex(XlsxError, "بيانات"):
            read_xlsx_rows(data, sheet_name="غير موجودة")

    def test_duplicate_headers_rejected_in_arabic(self) -> None:
        data = write_xlsx([["well_code", "well_code"], ["W1", "W2"]])
        with self.assertRaisesRegex(XlsxError, "مكررة"):
            read_xlsx_dicts(data)


def _manual_workbook(sheet_xml: str) -> bytes:
    """مصنّف يدوي لاختبار inlineStr والصيغ المخزّنة كما تنتجها Excel."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.'
            'openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.'
            'openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.worksheet+xml"/></Types>')
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.'
            'openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.'
            'org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>')
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.'
            'openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships"><sheets>'
            '<sheet name="Sheet1" sheetId="1" r:id="rId1"/>'
            "</sheets></workbook>")
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.'
            'openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.'
            'org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


class ExcelProducedShapesTests(unittest.TestCase):
    def test_inline_str_and_cached_formula_values(self) -> None:
        sheet = (
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.'
            'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1">'
            '<c r="A1" t="inlineStr"><is><t>well_code</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>ca_value</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>notes</t></is></c></row>'
            '<row r="2">'
            '<c r="A2" t="inlineStr"><is><t>بئر مثال</t></is></c>'
            '<c r="B2"><f>20.04*2</f><v>40.08</v></c>'
            '<c r="C2" t="str"><f>CONCAT("أ","ب")</f><v>أب</v></c>'
            "</row></sheetData></worksheet>")
        _sheet, headers, rows = read_xlsx_dicts(_manual_workbook(sheet))
        self.assertEqual(headers, ["well_code", "ca_value", "notes"])
        self.assertEqual(rows[0][1]["well_code"], "بئر مثال")
        self.assertEqual(rows[0][1]["ca_value"], "40.08")
        self.assertEqual(rows[0][1]["notes"], "أب")

    def test_formula_without_cached_value_is_clear_error(self) -> None:
        sheet = (
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.'
            'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1"><f>1+1</f></c></row>'
            "</sheetData></worksheet>")
        with self.assertRaisesRegex(XlsxError, "بلا قيمة مخزّنة"):
            read_xlsx_rows(_manual_workbook(sheet))

    def test_not_a_zip_rejected(self) -> None:
        with self.assertRaisesRegex(XlsxError, "ليس مصنّف Excel"):
            read_xlsx_rows(b"well_code,sample_code\nW1,S1\n")

    def test_zip_bomb_limits(self) -> None:
        # نص شديد القابلية للضغط: صغير مضغوطًا، كبير بعد الفك
        data = write_xlsx([["x"], ["أ" * 200_000]])
        self.assertLess(len(data), 100_000)
        with self.assertRaisesRegex(XlsxError, "بعد فك الضغط|أكبر من الحد"):
            read_xlsx_rows(data, max_total_uncompressed_bytes=50_000)
        with self.assertRaisesRegex(XlsxError, "يتجاوز الحد المسموح"):
            read_xlsx_rows(data, max_xlsx_bytes=10)


if __name__ == "__main__":
    unittest.main()
