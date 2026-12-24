#!/usr/bin/env python3
"""قراءة وكتابة ملفات .xlsx بـ Python القياسية فقط (ZIP/XML).

القراءة تدعم: النصوص المشتركة (sharedStrings) والنص المضمّن (inlineStr)
والقيم الرقمية والنصية والمنطقية وتواريخ Excel التسلسلية (بتنسيقات
التاريخ المدمجة والمخصصة) والخلايا الفارغة والقيم المخزّنة للصيغ
(لا تُقيَّم الصيغ؛ إن غابت القيمة المخزّنة يُبلَّغ خطأ عربي واضح).

الكتابة تنتج مصنّفًا بسيطًا صحيحًا (نصوص مشتركة، أرقام، تواريخ،
قيم منطقية، فراغات) يصلح لتصدير النتائج ولقالب الاستيراد، ويفتح في
Excel وLibreOffice.

حماية من الملفات الضخمة وقنابل ZIP: حدود على حجم الملف المضغوط وعدد
المدخلات وحجم كل مدخل والحجم الكلي بعد فك الضغط وعدد الصفوف والأعمدة
والخلايا والنصوص المشتركة، تُفحص من بيانات ZIP الوصفية قبل قراءة أي
مدخل، ورسائلها عربية. لا يُستخرج أي ملف إلى القرص.
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Optional, Sequence
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape

# حدود الحماية الافتراضية (قابلة للتجاوز في الاختبارات فقط عبر الوسائط)
MAX_XLSX_BYTES = 10 * 1024 * 1024          # حجم الملف المضغوط
MAX_ZIP_ENTRIES = 200                      # عدد مدخلات ZIP
MAX_ENTRY_BYTES = 20 * 1024 * 1024         # حجم مدخل واحد بعد الفك
MAX_TOTAL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 200
MAX_CELLS = 200_000
MAX_SHARED_STRINGS = 100_000

_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"

# تنسيقات تاريخ/وقت مدمجة في Excel (معرّفات numFmt)
_BUILTIN_DATE_FORMATS = (
    set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48))
    | {50, 57}
)
_DATE_HINT = re.compile(r"(yyyy|yy|mm|dd|hh|ss)", re.IGNORECASE)
_CELL_REF = re.compile(r"^([A-Z]+)([0-9]+)$")
# أصل تواريخ Excel التسلسلية (نظام 1900 مع خطأ السنة الكبيسة التاريخي)
_EXCEL_EPOCH = datetime(1899, 12, 30)


class XlsxError(ValueError):
    """خطأ قراءة/كتابة Excel برسالة عربية صالحة للعرض على المستخدم."""


# ---------------------------------------------------------------------------
# أدوات أعمدة وتواريخ
# ---------------------------------------------------------------------------

def column_index(letters: str) -> int:
    """A -> 0, Z -> 25, AA -> 26."""
    index = 0
    for char in letters.upper():
        if not ("A" <= char <= "Z"):
            raise XlsxError(f"مرجع عمود غير صالح: {letters!r}")
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def column_letters(index: int) -> str:
    if index < 0:
        raise XlsxError("رقم عمود سالب.")
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def excel_serial_to_datetime(serial: float) -> datetime:
    return _EXCEL_EPOCH + timedelta(days=serial)


def datetime_to_excel_serial(value: datetime) -> float:
    return (value - _EXCEL_EPOCH).total_seconds() / 86400.0


def _serial_to_cell_value(serial: float) -> Any:
    moment = excel_serial_to_datetime(serial)
    if moment.time() == time(0, 0):
        return moment.date()
    return moment


# ---------------------------------------------------------------------------
# قراءة
# ---------------------------------------------------------------------------

def _parse_xml(data: bytes, part: str) -> ET.Element:
    if b"<!DOCTYPE" in data[:4096]:
        raise XlsxError(f"الجزء {part} في ملف Excel يحوي DOCTYPE مرفوضًا لأسباب أمنية.")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise XlsxError(f"تعذّرت قراءة الجزء {part} في ملف Excel: XML غير صالح ({exc}).") from exc


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local(child.tag) == name]


def _first(element: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    if element is None:
        return None
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _descendant_text(element: ET.Element, name: str = "t") -> str:
    parts = []
    for node in element.iter():
        if _local(node.tag) == name and node.text:
            parts.append(node.text)
    return "".join(parts)


class _WorkbookReader:
    def __init__(self, data: bytes, *, max_xlsx_bytes: int,
                 max_total_uncompressed_bytes: int) -> None:
        if len(data) > max_xlsx_bytes:
            raise XlsxError(
                f"حجم ملف Excel {len(data) / 1024 / 1024:.1f} ميغابايت يتجاوز "
                f"الحد المسموح {max_xlsx_bytes / 1024 / 1024:.0f} ميغابايت.")
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise XlsxError("الملف ليس مصنّف Excel بصيغة .xlsx صالحة (ليس أرشيف ZIP).")
        self._zip = zipfile.ZipFile(io.BytesIO(data))
        infos = self._zip.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise XlsxError(
                f"ملف Excel يحوي {len(infos)} جزءًا، فوق الحد {MAX_ZIP_ENTRIES}؛ "
                "قد يكون ملفًا تالفًا أو ضارًا.")
        total = 0
        self._infos: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            if info.file_size > MAX_ENTRY_BYTES:
                raise XlsxError(
                    f"جزء {info.filename} داخل Excel حجمه بعد فك الضغط "
                    f"{info.file_size / 1024 / 1024:.1f} ميغابايت، فوق الحد "
                    f"{MAX_ENTRY_BYTES / 1024 / 1024:.0f} ميغابايت.")
            total += info.file_size
            if total > max_total_uncompressed_bytes:
                raise XlsxError(
                    "الحجم الكلي لملف Excel بعد فك الضغط يتجاوز الحد المسموح "
                    f"{max_total_uncompressed_bytes / 1024 / 1024:.0f} ميغابايت؛ "
                    "قد يكون قنبلة ZIP أو ملفًا ضخمًا جدًا.")
            self._infos[info.filename] = info

    def read_part(self, name: str) -> Optional[bytes]:
        info = self._infos.get(name)
        if info is None:
            return None
        try:
            with self._zip.open(info) as handle:
                data = handle.read(MAX_ENTRY_BYTES + 1)
        except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
            raise XlsxError(f"تعذّرت قراءة الجزء {name} داخل ملف Excel: {exc}") from exc
        if len(data) > MAX_ENTRY_BYTES:
            raise XlsxError(f"الجزء {name} داخل Excel أكبر من الحد المسموح.")
        return data

    def required_part(self, name: str) -> bytes:
        data = self.read_part(name)
        if data is None:
            raise XlsxError(f"ملف Excel ناقص: لا يوجد الجزء {name}.")
        return data

    def sheets(self) -> list[tuple[str, str]]:
        """[(اسم الورقة, مسار جزئها داخل الأرشيف)] بترتيب المصنّف."""
        workbook = _parse_xml(self.required_part("xl/workbook.xml"),
                               "xl/workbook.xml")
        rels_data = self.read_part("xl/_rels/workbook.xml.rels")
        targets: dict[str, str] = {}
        if rels_data is not None:
            rels = _parse_xml(rels_data, "xl/_rels/workbook.xml.rels")
            for rel in rels:
                if _local(rel.tag) != "Relationship":
                    continue
                rel_id, target = rel.get("Id"), rel.get("Target")
                if rel_id and target:
                    targets[rel_id] = target
        sheets_element = _first(workbook, "sheets")
        if sheets_element is None:
            raise XlsxError("ملف Excel بلا أوراق عمل.")
        result: list[tuple[str, str]] = []
        for position, sheet in enumerate(_children(sheets_element, "sheet"), 1):
            name = sheet.get("name") or f"Sheet{position}"
            rel_id = sheet.get(f"{{{_NS_REL}}}id") or sheet.get("id")
            target = targets.get(rel_id or "")
            if target:
                if target.startswith("/"):
                    path = target.lstrip("/")
                elif target.startswith("xl/"):
                    path = target
                else:
                    path = "xl/" + target
            else:
                path = f"xl/worksheets/sheet{position}.xml"
            # تطبيع مسارات مثل xl/worksheets/../worksheets/sheet1.xml
            parts: list[str] = []
            for part in path.split("/"):
                if part in ("", "."):
                    continue
                if part == "..":
                    if parts:
                        parts.pop()
                else:
                    parts.append(part)
            result.append((name, "/".join(parts)))
        if not result:
            raise XlsxError("ملف Excel بلا أوراق عمل.")
        return result

    def shared_strings(self) -> list[str]:
        data = self.read_part("xl/sharedStrings.xml")
        if data is None:
            return []
        root = _parse_xml(data, "xl/sharedStrings.xml")
        strings = []
        for item in _children(root, "si"):
            if len(strings) >= MAX_SHARED_STRINGS:
                raise XlsxError(
                    f"عدد النصوص المشتركة في Excel يتجاوز الحد {MAX_SHARED_STRINGS}.")
            strings.append(_descendant_text(item, "t"))
        return strings

    def date_style_indexes(self) -> set[int]:
        """فهارس أنماط الخلايا (s) التي تنسيقها تاريخ/وقت."""
        data = self.read_part("xl/styles.xml")
        if data is None:
            return set()
        root = _parse_xml(data, "xl/styles.xml")
        custom: dict[int, str] = {}
        num_fmts = _first(root, "numFmts")
        if num_fmts is not None:
            for fmt in _children(num_fmts, "numFmt"):
                try:
                    custom[int(fmt.get("numFmtId", ""))] = fmt.get("formatCode", "")
                except ValueError:
                    continue
        date_indexes: set[int] = set()
        cell_xfs = _first(root, "cellXfs")
        if cell_xfs is not None:
            for index, xf in enumerate(_children(cell_xfs, "xf")):
                try:
                    fmt_id = int(xf.get("numFmtId", "0"))
                except ValueError:
                    continue
                if fmt_id in _BUILTIN_DATE_FORMATS:
                    date_indexes.add(index)
                elif fmt_id in custom and _DATE_HINT.search(
                        re.sub(r'"[^"]*"', "", custom[fmt_id])):
                    date_indexes.add(index)
        return date_indexes


def _cell_value(cell: ET.Element, shared: list[str],
                date_styles: set[int]) -> Any:
    cell_type = cell.get("t", "n")
    ref = cell.get("r", "?")
    formula = _first(cell, "f")
    value_element = _first(cell, "v")
    if cell_type == "inlineStr":
        inline = _first(cell, "is")
        return _descendant_text(inline, "t") if inline is not None else ""
    if value_element is None or value_element.text is None:
        if formula is not None:
            raise XlsxError(
                f"الخلية {ref} تحوي صيغة بلا قيمة مخزّنة، والمنصة لا تقيّم "
                "الصيغ؛ افتح الملف في Excel واحفظه لتُخزَّن القيم ثم أعد الرفع.")
        return None
    raw = value_element.text
    if cell_type == "s":
        try:
            index = int(raw)
        except ValueError as exc:
            raise XlsxError(f"مرجع نص مشترك غير صالح في الخلية {ref}.") from exc
        if not 0 <= index < len(shared):
            raise XlsxError(f"مرجع نص مشترك خارج النطاق في الخلية {ref}.")
        return shared[index]
    if cell_type in ("str",):
        return raw
    if cell_type == "b":
        return raw.strip() in ("1", "true", "TRUE")
    if cell_type == "e":
        raise XlsxError(
            f"الخلية {ref} تحوي خطأ Excel ({raw})؛ صحّحها ثم أعد الرفع.")
    # رقمي (n أو بلا نوع)، وقد يكون تاريخًا تسلسليًا بحسب النمط
    try:
        number = float(raw)
    except ValueError as exc:
        raise XlsxError(f"قيمة غير رقمية في خلية رقمية {ref}: {raw!r}") from exc
    if not math.isfinite(number):
        raise XlsxError(f"قيمة غير منتهية في الخلية {ref}.")
    style = cell.get("s")
    if style is not None:
        try:
            if int(style) in date_styles:
                return _serial_to_cell_value(number)
        except ValueError:
            pass
    return int(number) if number.is_integer() and abs(number) < 1e15 else number


def read_xlsx_rows(
    data: bytes | str,
    *,
    sheet_name: Optional[str] = None,
    max_xlsx_bytes: int = MAX_XLSX_BYTES,
    max_total_uncompressed_bytes: int = MAX_TOTAL_UNCOMPRESSED_BYTES,
) -> tuple[str, list[tuple[int, list[Any]]]]:
    """يقرأ ورقة ويعيد (اسمها، [(رقم الصف في Excel، [قيم الخلايا])]).

    الصفوف الفارغة تمامًا تُتخطى مع الحفاظ على أرقام الصفوف الأصلية
    لتقارير الأخطاء. القيم: str / int / float / bool / date / datetime / None.
    """
    reader = _open_workbook(data, max_xlsx_bytes=max_xlsx_bytes,
                            max_total_uncompressed_bytes=max_total_uncompressed_bytes)
    sheets = reader.sheets()
    if sheet_name:
        match = [item for item in sheets if item[0] == sheet_name]
        if not match:
            names = "، ".join(name for name, _ in sheets)
            raise XlsxError(
                f"لا ورقة باسم {sheet_name!r} في ملف Excel؛ الأوراق الموجودة: {names}.")
        chosen_name, path = match[0]
    else:
        chosen_name, path = sheets[0]
    return chosen_name, _read_sheet_rows(reader, chosen_name, path)


def _open_workbook(data, *, max_xlsx_bytes=MAX_XLSX_BYTES,
                   max_total_uncompressed_bytes=MAX_TOTAL_UNCOMPRESSED_BYTES):
    if isinstance(data, str):
        from pathlib import Path
        data = Path(data).read_bytes()
    return _WorkbookReader(
        data, max_xlsx_bytes=max_xlsx_bytes,
        max_total_uncompressed_bytes=max_total_uncompressed_bytes)


def _read_sheet_rows(reader, chosen_name, path):
    """صفوف ورقة واحدة بأرقامها الأصلية؛ الفارغة تمامًا تُتخطى."""
    shared = reader.shared_strings()
    date_styles = reader.date_style_indexes()
    root = _parse_xml(reader.required_part(path), path)
    sheet_data = _first(root, "sheetData")
    if sheet_data is None:
        return []
    rows: list[tuple[int, list[Any]]] = []
    cell_count = 0
    for row_element in _children(sheet_data, "row"):
        try:
            row_number = int(row_element.get("r", str(len(rows) + 1)))
        except ValueError:
            row_number = len(rows) + 1
        if row_number > MAX_ROWS:
            raise XlsxError(
                f"عدد صفوف الورقة يتجاوز الحد {MAX_ROWS} صفًا (الصف {row_number}).")
        values: dict[int, Any] = {}
        next_column = 0
        for cell in _children(row_element, "c"):
            cell_count += 1
            if cell_count > MAX_CELLS:
                raise XlsxError(f"عدد خلايا الورقة يتجاوز الحد {MAX_CELLS} خلية.")
            ref = cell.get("r", "")
            matched = _CELL_REF.match(ref.upper()) if ref else None
            column = column_index(matched.group(1)) if matched else next_column
            if column >= MAX_COLUMNS:
                raise XlsxError(
                    f"عدد أعمدة الورقة يتجاوز الحد {MAX_COLUMNS} عمودًا "
                    f"(الخلية {ref}).")
            next_column = column + 1
            value = _cell_value(cell, shared, date_styles)
            if value is not None and value != "":
                values[column] = value
            elif value == "":
                values[column] = ""
        if not values or all(v is None or v == "" for v in values.values()):
            continue
        width = max(values) + 1
        rows.append((row_number, [values.get(i) for i in range(width)]))
    return rows


def cell_to_text(value: Any) -> str:
    """قيمة خلية كما تُمرَّر لمنطق الاستيراد النصي الحالي."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return str(value).strip()


def read_xlsx_dicts(
    data: bytes | str,
    *,
    sheet_name: Optional[str] = None,
    **limits: Any,
) -> tuple[str, list[str], list[tuple[int, dict[str, str]]]]:
    """يقرأ ورقة بصف عناوين أول، ويعيد (الورقة، العناوين، [(رقم الصف، قاموس نصي)]).

    القيم نصية بصيغة منطق الاستيراد (تواريخ ISO، أرقام بلا كسور زائدة،
    «<0.10» كما هي). العناوين المكررة أو الفارغة خطأ عربي واضح.
    """
    chosen_name, rows = read_xlsx_rows(data, sheet_name=sheet_name, **limits)
    return _dicts_from_rows(chosen_name, rows)


def _dicts_from_rows(chosen_name, rows):
    if not rows:
        raise XlsxError(f"الورقة {chosen_name!r} فارغة؛ لا صف عناوين ولا بيانات.")
    header_row, header_values = rows[0]
    headers = [cell_to_text(value) for value in header_values]
    while headers and headers[-1] == "":
        headers.pop()
    if not headers or any(not header for header in headers):
        raise XlsxError(
            f"الورقة «{chosen_name}»، صف العناوين (الصف {header_row}): "
            "يحوي عمودًا بلا اسم؛ سمِّ كل الأعمدة كما في القالب.")
    if len(set(headers)) != len(headers):
        duplicates = sorted({h for h in headers if headers.count(h) > 1})
        raise XlsxError(
            f"الورقة «{chosen_name}»: أسماء أعمدة مكررة في صف العناوين: "
            + "، ".join(duplicates) + ".")
    dict_rows: list[tuple[int, dict[str, str]]] = []
    for row_number, values in rows[1:]:
        if len(values) > len(headers):
            extra = [v for v in values[len(headers):] if v not in (None, "")]
            if extra:
                raise XlsxError(
                    f"الورقة «{chosen_name}»، الصف {row_number}: يحوي قيمًا "
                    f"بعد آخر عمود في العناوين ({headers[-1]})؛ "
                    "راجع محاذاة الأعمدة.")
        row = {
            header: cell_to_text(values[i]) if i < len(values) else ""
            for i, header in enumerate(headers)
        }
        dict_rows.append((row_number, row))
    if not dict_rows:
        raise XlsxError(
            f"الورقة «{chosen_name}» فيها عناوين فقط ولا صفوف بيانات.")
    return chosen_name, headers, dict_rows


def read_xlsx_workbook_dicts(
    data: bytes | str, **limits: Any,
) -> list[tuple[str, list[str], list[tuple[int, dict[str, str]]]]]:
    """يقرأ كل أوراق المصنف: [(الورقة، العناوين، [(رقم الصف، قاموس)])].

    الورقة الفارغة تمامًا تعود بعناوين وصفوف فارغة ليقرر المستدعي
    (استيراد المواسم يرفضها إن لم تكن ورقة مساعدة معروفة بالاسم).
    أخطاء الترويسات/المحاذاة تحمل اسم الورقة والصف.
    """
    reader = _open_workbook(data, **limits)
    result = []
    for name, path in reader.sheets():
        rows = _read_sheet_rows(reader, name, path)
        if not rows:
            result.append((name, [], []))
            continue
        result.append(_dicts_from_rows(name, rows))
    return result


def sheet_names(data: bytes) -> list[str]:
    reader = _WorkbookReader(
        data, max_xlsx_bytes=MAX_XLSX_BYTES,
        max_total_uncompressed_bytes=MAX_TOTAL_UNCOMPRESSED_BYTES)
    return [name for name, _ in reader.sheets()]


# ---------------------------------------------------------------------------
# كتابة
# ---------------------------------------------------------------------------

def _sheet_xml(rows: Sequence[Sequence[Any]], shared_index: dict[str, int],
               *, freeze_header: bool) -> str:
    row_xml = []
    for row_number, row in enumerate(rows, start=1):
        cells = []
        for column, value in enumerate(row):
            if value is None or value == "":
                continue
            ref = f"{column_letters(column)}{row_number}"
            if isinstance(value, bool):
                cells.append(f'<c r="{ref}" t="b"><v>{1 if value else 0}</v></c>')
            elif isinstance(value, datetime):
                serial = datetime_to_excel_serial(value)
                cells.append(f'<c r="{ref}" s="2"><v>{serial!r}</v></c>')
            elif isinstance(value, date):
                serial = datetime_to_excel_serial(
                    datetime(value.year, value.month, value.day))
                cells.append(f'<c r="{ref}" s="1"><v>{serial!r}</v></c>')
            elif isinstance(value, (int, float)):
                if isinstance(value, float) and not math.isfinite(value):
                    raise XlsxError("لا يمكن كتابة قيمة غير منتهية في Excel.")
                cells.append(f'<c r="{ref}"><v>{value!r}</v></c>')
            else:
                text = str(value)
                cells.append(
                    f'<c r="{ref}" t="s"><v>{shared_index[text]}</v></c>')
        row_xml.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    widths = []
    if rows:
        for column in range(max(len(row) for row in rows)):
            longest = max(
                (len(cell_to_text(row[column])) if column < len(row) else 0)
                for row in rows[:200])
            width = min(42, max(11, longest + 2))
            widths.append(
                f'<col min="{column + 1}" max="{column + 1}" '
                f'width="{width}" customWidth="1"/>')
    pane = ('<sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
            'state="frozen"/><selection pane="bottomLeft" '
            'activeCell="A2" sqref="A2"/></sheetView></sheetViews>'
            if freeze_header and len(rows) > 1 else
            '<sheetViews><sheetView workbookViewId="0"/></sheetViews>')
    dimension = ""
    if rows:
        last_col = column_letters(max(len(row) for row in rows) - 1)
        dimension = f'<dimension ref="A1:{last_col}{len(rows)}"/>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<worksheet xmlns="{_NS_MAIN}" xmlns:r="{_NS_REL}">'
        f"{dimension}{pane}"
        f'<cols>{"".join(widths)}</cols>'
        f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>')


_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    f'<styleSheet xmlns="{_NS_MAIN}">'
    '<numFmts count="2">'
    '<numFmt numFmtId="164" formatCode="yyyy-mm-dd"/>'
    '<numFmt numFmtId="165" formatCode="yyyy-mm-dd hh:mm:ss"/>'
    "</numFmts>"
    '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border/></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" '
    'borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" '
    'applyNumberFormat="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" '
    'applyNumberFormat="1"/>'
    "</cellXfs></styleSheet>")


def _valid_sheet_name(name: str, used: set[str]) -> str:
    cleaned = re.sub(r"[\[\]:*?/\\]", "-", str(name)).strip()[:31] or "Sheet"
    base, suffix = cleaned, 2
    while cleaned in used:
        tail = f" ({suffix})"
        cleaned = base[:31 - len(tail)] + tail
        suffix += 1
    used.add(cleaned)
    return cleaned


def write_xlsx_workbook(
    sheets: Sequence[tuple[str, Sequence[Sequence[Any]]]],
    *,
    freeze_header: bool = True,
) -> bytes:
    """يكتب مصنّف .xlsx من [(اسم الورقة، صفوف)] ويعيد بايتاته."""
    if not sheets:
        raise XlsxError("لا أوراق لكتابتها في ملف Excel.")
    used_names: set[str] = set()
    named = [(_valid_sheet_name(name, used_names), [list(row) for row in rows])
             for name, rows in sheets]
    shared_index: dict[str, int] = {}
    shared_total = 0
    for _name, rows in named:
        for row in rows:
            for value in row:
                if value is None or value == "" or isinstance(
                        value, (bool, int, float, date, datetime)):
                    continue
                text = str(value)
                shared_total += 1
                if text not in shared_index:
                    shared_index[text] = len(shared_index)
    shared_items = "".join(
        f'<si><t xml:space="preserve">{_xml_escape(text)}</t></si>'
        for text in shared_index)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<sst xmlns="{_NS_MAIN}" count="{shared_total}" '
        f'uniqueCount="{len(shared_index)}">{shared_items}</sst>')

    sheet_entries = "".join(
        f'<sheet name="{_xml_escape(name, {chr(34): "&quot;"})}" '
        f'sheetId="{i}" r:id="rId{i}"/>'
        for i, (name, _rows) in enumerate(named, start=1))
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<workbook xmlns="{_NS_MAIN}" xmlns:r="{_NS_REL}">'
        f"<sheets>{sheet_entries}</sheets></workbook>")
    rel_entries = "".join(
        f'<Relationship Id="rId{i}" Type="{_NS_REL}/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(named) + 1))
    rel_entries += (
        f'<Relationship Id="rId{len(named) + 1}" Type="{_NS_REL}/styles" '
        'Target="styles.xml"/>'
        f'<Relationship Id="rId{len(named) + 2}" '
        f'Type="{_NS_REL}/sharedStrings" Target="sharedStrings.xml"/>')
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{_NS_PKG_REL}">{rel_entries}</Relationships>')
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(named) + 1))
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Types xmlns="{_NS_CT}">'
        '<Default Extension="rels" ContentType="application/vnd.'
        'openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f"{overrides}"
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.'
        'openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
        'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        "</Types>")
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{_NS_PKG_REL}">'
        f'<Relationship Id="rId1" Type="{_NS_REL}/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>')

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/styles.xml", _STYLES_XML)
        archive.writestr("xl/sharedStrings.xml", shared_xml)
        for i, (_name, rows) in enumerate(named, start=1):
            archive.writestr(
                f"xl/worksheets/sheet{i}.xml",
                _sheet_xml(rows, shared_index, freeze_header=freeze_header))
    return buffer.getvalue()


def write_xlsx(rows: Sequence[Sequence[Any]], *,
               sheet_name: str = "Sheet1",
               freeze_header: bool = True) -> bytes:
    """يكتب ورقة واحدة .xlsx ويعيد بايتاتها."""
    return write_xlsx_workbook([(sheet_name, rows)],
                               freeze_header=freeze_header)


def write_xlsx_dicts(rows: Iterable[dict[str, Any]], headers: Sequence[str],
                     *, sheet_name: str = "Sheet1") -> bytes:
    table = [list(headers)] + [[row.get(header) for header in headers]
                               for row in rows]
    return write_xlsx(table, sheet_name=sheet_name)
