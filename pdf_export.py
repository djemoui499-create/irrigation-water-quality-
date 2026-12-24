#!/usr/bin/env python3
"""تصدير تقرير المنصة HTML إلى PDF قابل للتحميل.

ترتيب الكشف عن المحول (الأفضل لتنسيق HTML العربي RTL أولًا):
1. WeasyPrint كمكتبة Python (``python -m weasyprint``).
2. Chromium/Chrome headless (``--print-to-pdf``).
3. wkhtmltopdf.
4. LibreOffice (``soffice --convert-to pdf``).

يمكن فرض المسار بمتغير البيئة ``IQW_PDF_CONVERTER`` بقيم:
``auto`` (الافتراضي) أو ``weasyprint`` أو ``chromium`` أو
``wkhtmltopdf`` أو ``libreoffice`` أو ``none`` (تعطيل PDF عمدًا).
المهلة من ``IQW_PDF_TIMEOUT_SECONDS`` (الافتراضي 120 ثانية) وحد
حجم PDF من ``IQW_PDF_MAX_BYTES`` (الافتراضي 50 ميغابايت).

الأمان: لا shell أبدًا، وأسماء الملفات المؤقتة ثابتة من عندنا لا من
اسم ملف المستخدم، وكل محول يعمل في مجلد مؤقت خاص يُحذف بعده، وبحد
حجم لمدخل HTML ومخرج PDF. إن لم يتوفر أي محول يُرفع
``PdfUnavailable`` برسالة عربية، فتعرض المنصة بديل الطباعة من
المتصفح دون كسر بقية التنزيلات.

تنسيق الطباعة: يُحقن CSS طباعة A4 (هوامش، خط عربي Noto إن توفر،
فواصل صفحات قبل العناوين الكبيرة، جداول أصغر خطًا، إخفاء بطاقة
التنزيلات والأزرار، فتح عناصر ``details``، وترقيم صفحات في تذييل
``@page`` للمحولات التي تدعمه مثل WeasyPrint/Chromium؛ LibreOffice
يتجاهل بعضه فيبقى التقرير مقروءًا دون ترقيم).
"""

from __future__ import annotations

import base64
import html as _html
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from i18n import normalize_lang, translate_text

ENV_CONVERTER = "IQW_PDF_CONVERTER"
ENV_TIMEOUT = "IQW_PDF_TIMEOUT_SECONDS"
ENV_MAX_BYTES = "IQW_PDF_MAX_BYTES"

DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_HTML_BYTES = 20 * 1024 * 1024

_CHROMIUM_BINARIES = (
    "chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
    "chrome",
)
_LIBREOFFICE_BINARIES = ("libreoffice", "soffice")

# ترتيب التفضيل عند الوضع التلقائي.
CONVERTER_ORDER = ("weasyprint", "chromium", "wkhtmltopdf", "libreoffice")

PRINT_CSS = """
@page {
  size: A4;
  margin: 14mm 12mm 16mm 12mm;
  @bottom-center {
    content: "صفحة " counter(page) " من " counter(pages);
    font-family: "Noto Naskh Arabic", "Noto Sans Arabic", Tahoma, sans-serif;
    font-size: 9pt; color: #44524a;
  }
}
@media print {
  body { background: #fff !important;
    font-family: "Noto Naskh Arabic", "Noto Sans Arabic",
      "Segoe UI", Tahoma, Arial, sans-serif;
    font-size: 10.5pt; line-height: 1.6; }
  main { max-width: none; margin: 0; padding: 0; }
  h1 { font-size: 18pt; }
  h2 { font-size: 13pt; margin-top: 18pt;
    break-after: avoid; page-break-after: avoid; }
  h2.page-break { break-before: page; page-break-before: always;
    margin-top: 0; }
  h3 { break-after: avoid; page-break-after: avoid; }
  .card, .sample, .notice, .warnings {
    border: 1px solid #c9d4c9; border-radius: 0; }
  .chart, .map { border: 1px solid #c9d4c9; border-radius: 0;
    break-inside: avoid; page-break-inside: avoid; }
  table { font-size: 8.5pt; }
  th, td { padding: 3px 5px; }
  thead { display: table-header-group; }
  tr { break-inside: avoid; page-break-inside: avoid; }
  dl.meta dt { float: none; margin-left: 0; }
  dl.meta dd { margin: 0 0 3px; }
  .chart svg, .map svg { max-width: 100%; height: auto; direction: ltr; }
  .chart svg text, .map svg text { direction: ltr; unicode-bidi: normal;
    font-family: "Noto Sans Arabic", "Noto Naskh Arabic", sans-serif; }
  .downloads, .no-print, a.button, button { display: none !important; }
  a { color: inherit; text-decoration: none; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
""".strip()


class PdfUnavailable(RuntimeError):
    """لا محول PDF متاح في هذه البيئة (رسالة عربية للمستخدم)."""


class PdfError(RuntimeError):
    """فشل توليد PDF رغم توفر محول (رسالة عربية للمستخدم)."""


def _timeout_seconds() -> int:
    try:
        value = int(os.environ.get(ENV_TIMEOUT, DEFAULT_TIMEOUT_SECONDS))
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return max(5, min(value, 600))


def _max_pdf_bytes() -> int:
    try:
        value = int(os.environ.get(ENV_MAX_BYTES, DEFAULT_MAX_PDF_BYTES))
    except ValueError:
        return DEFAULT_MAX_PDF_BYTES
    return max(1024 * 1024, min(value, 200 * 1024 * 1024))


def _find_binary(names: tuple[str, ...]) -> Optional[str]:
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    return None


def _converter_command(name: str) -> Optional[list[str]]:
    """أمر المحول الأساسي إن توفر فعلًا في هذه البيئة، وإلا None."""
    if name == "weasyprint":
        if importlib.util.find_spec("weasyprint") is not None:
            return [sys.executable, "-m", "weasyprint"]
        path = shutil.which("weasyprint")
        return [path] if path else None
    if name == "chromium":
        path = _find_binary(_CHROMIUM_BINARIES)
        return [path] if path else None
    if name == "wkhtmltopdf":
        path = shutil.which("wkhtmltopdf")
        return [path] if path else None
    if name == "libreoffice":
        path = _find_binary(_LIBREOFFICE_BINARIES)
        return [path] if path else None
    return None


def detect_converter() -> Optional[tuple[str, list[str]]]:
    """المحول المختار (الاسم والأمر) أو None إن لم يتوفر أي محول.

    ``IQW_PDF_CONVERTER=none`` يعطّل PDF عمدًا، وقيمة باسم محول تفرضه
    وحده (فإن غاب فلا بديل صامت)، و``auto``/غياب المتغير يجرب
    الترتيب المعلن.
    """
    forced = (os.environ.get(ENV_CONVERTER) or "auto").strip().lower()
    if forced in ("none", "off", "disabled"):
        return None
    if forced in CONVERTER_ORDER:
        command = _converter_command(forced)
        return (forced, command) if command else None
    for name in CONVERTER_ORDER:
        command = _converter_command(name)
        if command:
            return name, command
    return None


def pdf_available() -> bool:
    return detect_converter() is not None


def prepare_print_html(html_text: str) -> str:
    """يجهز HTML التقرير للطباعة/PDF دون تغيير محتواه العلمي."""
    prepared = html_text
    if 'lang="en"' in prepared:
        prepared = prepared.replace(
            'content: "صفحة " counter(page) " من " counter(pages);',
            'content: "Page " counter(page) " of " counter(pages);')
    # فتح التفاصيل المطوية حتى لا يختفي محتواها من PDF.
    prepared = re.sub(r"<details(?=[\s>])", "<details open", prepared)
    prepared = prepared.replace("<details open open", "<details open")
    print_css = PRINT_CSS
    if 'lang="en"' in prepared:
        print_css = print_css.replace(
            'content: "صفحة " counter(page) " من " counter(pages);',
            'content: "Page " counter(page) " of " counter(pages);')
    style = f"<style>\n{print_css}\n</style>\n"
    if "</head>" in prepared:
        prepared = prepared.replace("</head>", style + "</head>", 1)
    else:
        prepared = style + prepared
    return prepared


def _run(command: list[str], *, timeout: int, lang: str = "ar",
         env: Optional[dict[str, str]] = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired as exc:
        raise PdfError(_msg(
            f"تجاوز توليد PDF المهلة ({timeout} ثانية) فأُوقف؛ "
            "جرّب ملفًا أصغر أو أعد المحاولة.", lang)) from exc
    except OSError as exc:
        raise PdfError(_msg(f"تعذّر تشغيل محول PDF: {exc}", lang)) from exc


def _rasterize_svgs(html_text: str, tmp_dir: Path, timeout: int,
                    env: dict[str, str]) -> str:
    """يحوّل SVG المضمّنة إلى PNG عبر LibreOffice إن توفر.

    LibreOffice يسقط رسوم SVG عند تحويل HTML، وWeasyPrint يعكس
    ترتيب النص العربي داخل SVG؛ الصورة المرسومة بـ LibreOffice بخط
    عربي تحفظ المخططات والخرائط في الحالتين. عند أي فشل يبقى SVG
    الأصلي ولا يفشل توليد PDF كله.
    """
    binary = _find_binary(_LIBREOFFICE_BINARIES)
    if not binary:
        return html_text
    svgs = re.findall(r"<svg\b.*?</svg>", html_text, flags=re.S)
    if not svgs or len(svgs) > 12:
        return html_text
    svg_dir = tmp_dir / "svg"
    svg_dir.mkdir()
    paths: list[Path] = []
    for index, svg in enumerate(svgs):
        if len(svg.encode("utf-8")) > 2 * 1024 * 1024:
            return html_text
        prepared = svg.replace(
            "font-family:sans-serif", "font-family:Noto Sans Arabic")
        prepared = prepared.replace('width="100%"', 'width="1520"', 1)
        if "xmlns=" not in prepared[:200]:
            prepared = prepared.replace(
                "<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
        path = svg_dir / f"chart-{index}.svg"
        path.write_text(prepared, encoding="utf-8")
        paths.append(path)
    profile = (tmp_dir / "lo-svg-profile").as_uri()
    try:
        _run([binary, "--headless", "--norestore",
              f"-env:UserInstallation={profile}",
              "--convert-to", "png", "--outdir", str(svg_dir),
              *[str(path) for path in paths]],
             timeout=min(timeout, 90), env=env)
    except PdfError:
        return html_text
    result = html_text
    for index, svg in enumerate(svgs):
        png = svg_dir / f"chart-{index}.png"
        if not png.is_file() or png.stat().st_size == 0:
            continue
        label_match = re.search(r'aria-label="([^"]*)"', svg)
        alt = _html.escape(label_match.group(1) if label_match else "مخطط",
                           quote=True)
        encoded = base64.b64encode(png.read_bytes()).decode("ascii")
        img = (f'<img alt="{alt}" style="max-width:100%;height:auto" '
               f'src="data:image/png;base64,{encoded}">')
        result = result.replace(svg, img, 1)
    return result


def _msg(text: str, lang: str) -> str:
    return translate_text(text, "en") if normalize_lang(lang) == "en" else text


def convert_html_to_pdf(html_text: str, lang: str = "ar") -> bytes:
    """يحوّل HTML التقرير إلى بايتات PDF، أو يرفع خطأ واضحًا بلغة lang."""
    html_bytes = html_text.encode("utf-8")
    if len(html_bytes) > MAX_HTML_BYTES:
        raise PdfError(_msg(
            "حجم التقرير أكبر من حد توليد PDF "
            f"({MAX_HTML_BYTES // 1024 // 1024} ميغابايت)؛ "
            "نزّل التقرير HTML واطبعه من المتصفح.", lang))
    detected = detect_converter()
    if detected is None:
        raise PdfUnavailable(_msg(
            "توليد PDF غير متاح في بيئة الاستضافة الحالية (لا محول "
            "PDF مثبّتًا). نزّل التقرير HTML وافتحه في المتصفح ثم "
            "اطبعه أو احفظه PDF من نافذة الطباعة (Ctrl+P).", lang))
    name, base_command = detected
    timeout = _timeout_seconds()
    max_bytes = _max_pdf_bytes()
    prepared = prepare_print_html(html_text)
    with tempfile.TemporaryDirectory(prefix="iqw-pdf-") as tmp:
        tmp_dir = Path(tmp)
        # أسماء ثابتة من عندنا؛ اسم ملف المستخدم لا يدخل أي أمر.
        html_path = tmp_dir / "report.html"
        pdf_path = tmp_dir / "report.pdf"
        html_path.write_text(prepared, encoding="utf-8")
        env = dict(os.environ)
        env["HOME"] = str(tmp_dir)
        if name in ("libreoffice", "weasyprint", "wkhtmltopdf"):
            prepared = _rasterize_svgs(prepared, tmp_dir, timeout, env)
            html_path.write_text(prepared, encoding="utf-8")
        if name == "weasyprint":
            command = base_command + [str(html_path), str(pdf_path)]
            result = _run(command, timeout=timeout, env=env, lang=lang)
        elif name == "chromium":
            command = base_command + [
                "--headless=new", "--disable-gpu", "--no-sandbox",
                "--disable-dev-shm-usage", "--no-pdf-header-footer",
                f"--user-data-dir={tmp_dir / 'chromium-profile'}",
                f"--print-to-pdf={pdf_path}",
                html_path.as_uri(),
            ]
            result = _run(command, timeout=timeout, env=env, lang=lang)
        elif name == "wkhtmltopdf":
            command = base_command + [
                "--quiet", "--encoding", "utf-8",
                "--enable-local-file-access", "--print-media-type",
                "--page-size", "A4",
                "--margin-top", "14mm", "--margin-bottom", "16mm",
                "--margin-left", "12mm", "--margin-right", "12mm",
                str(html_path), str(pdf_path),
            ]
            result = _run(command, timeout=timeout, env=env, lang=lang)
        else:  # libreoffice
            profile = (tmp_dir / "lo-profile").as_uri()
            command = base_command + [
                "--headless", "--norestore",
                f"-env:UserInstallation={profile}",
                "--convert-to", "pdf",
                "--outdir", str(tmp_dir), str(html_path),
            ]
            result = _run(command, timeout=timeout, env=env, lang=lang)
        if not pdf_path.is_file():
            detail = (result.stderr or result.stdout or b"") \
                .decode("utf-8", "ignore").strip()
            raise PdfError(_msg(
                "فشل محول PDF في توليد الملف"
                + (f": {detail[-300:]}" if detail else ".")
                + " نزّل التقرير HTML واطبعه من المتصفح بديلًا.", lang))
        data = pdf_path.read_bytes()
    if len(data) > max_bytes:
        raise PdfError(_msg(
            "حجم PDF الناتج يتجاوز الحد المسموح "
            f"({max_bytes // 1024 // 1024} ميغابايت)؛ "
            "نزّل التقرير HTML واطبعه من المتصفح.", lang))
    if not data.startswith(b"%PDF"):
        raise PdfError(_msg(
            "ناتج محول PDF غير صالح؛ نزّل التقرير HTML واطبعه من "
            "المتصفح بديلًا.", lang))
    return data
