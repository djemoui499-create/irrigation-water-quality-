#!/usr/bin/env python3
"""حفظ اختياري لملخص التقييم ونتائجه في Supabase من جهة الخادم فقط.

Supabase يوفر PostgreSQL وAuth وStorage وRLS، لكنه لا يستضيف تطبيق
Python هذا؛ التطبيق يعمل على خدمة حاويات/VPS (بالDockerfile الجاهز)
ويتصل بSupabase عبر PostgREST هنا بمكتبة Python القياسية فقط.

الأمان: ``SUPABASE_SERVICE_ROLE_KEY`` مفتاح خادم يتجاوز RLS. لا يوضع
أبدًا في المتصفح أو في GitHub أو في أي ملف مرفوع؛ يُضبط فقط في متغيرات
بيئة مستضيف التطبيق. عند غياب المتغيرات لا يحدث أي اتصال وتعمل المنصة
محليًا كما قبل، وعند تعذر الحفظ يعود تحذير ولا يفشل التقرير أبدًا.

لأن service_role لا يحمل هوية مستخدم، يلزم ``SUPABASE_OWNER_ID``
(معرّف UUID لمستخدم في Supabase Auth) لربط الصفوف المحفوظة بمالكها
حتى تعمل سياسات RLS عند القراءة لاحقًا. هذا مناسب لنشر بمستخدم واحد/
مالك واحد؛ النشر متعدد المستخدمين يتطلب مصادقة داخل التطبيق نفسه
قبل التعريض العلني، وهي غير موجودة بعد.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

ENV_URL = "SUPABASE_URL"
ENV_SERVICE_ROLE_KEY = "SUPABASE_SERVICE_ROLE_KEY"
ENV_OWNER_ID = "SUPABASE_OWNER_ID"
ENV_TIMEOUT = "SUPABASE_TIMEOUT_SECONDS"
TABLE = "assessment_batches"


@dataclass(frozen=True)
class SupabaseConfig:
    url: str
    service_role_key: str
    owner_id: str
    timeout: float = 10.0


def _valid_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc:
        return True
    # http مسموح محليًا فقط (تطوير/اختبار)، لا لمشروع حقيقي.
    return (parsed.scheme == "http"
            and parsed.hostname in ("localhost", "127.0.0.1", "::1"))


def config_from_env(
        env: Optional[Mapping[str, str]] = None) -> Optional[SupabaseConfig]:
    """يقرأ الإعداد من البيئة؛ None إن لم يُضبط الحفظ الاختياري."""
    source = os.environ if env is None else env
    url = (source.get(ENV_URL) or "").strip().rstrip("/")
    key = (source.get(ENV_SERVICE_ROLE_KEY) or "").strip()
    owner = (source.get(ENV_OWNER_ID) or "").strip()
    if not url and not key and not owner:
        return None
    if not url or not key or not owner:
        raise ValueError(
            "إعداد Supabase ناقص: يلزم SUPABASE_URL و"
            "SUPABASE_SERVICE_ROLE_KEY وSUPABASE_OWNER_ID معًا، "
            "أو تركها كلها فارغة لتعطيل الحفظ.")
    if not _valid_url(url):
        raise ValueError(
            "SUPABASE_URL يجب أن يكون رابط https لمشروع Supabase "
            "(http مسموح على localhost فقط).")
    try:
        owner_id = str(uuid.UUID(owner))
    except ValueError as exc:
        raise ValueError(
            "SUPABASE_OWNER_ID يجب أن يكون UUID لمستخدم في Supabase Auth."
        ) from exc
    try:
        timeout = float(source.get(ENV_TIMEOUT) or 10.0)
    except ValueError:
        timeout = 10.0
    timeout = min(max(timeout, 1.0), 60.0)
    return SupabaseConfig(url=url, service_role_key=key,
                          owner_id=owner_id, timeout=timeout)


def is_configured(env: Optional[Mapping[str, str]] = None) -> bool:
    source = os.environ if env is None else env
    return bool((source.get(ENV_URL) or "").strip()
                or (source.get(ENV_SERVICE_ROLE_KEY) or "").strip()
                or (source.get(ENV_OWNER_ID) or "").strip())


def save_assessment_batch(
        *,
        filename: str,
        methodology_version: Optional[str],
        summary: Mapping[str, Any],
        results: list[Mapping[str, Any]],
        env: Optional[Mapping[str, str]] = None,
        opener: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    """يحفظ صفًا واحدًا في assessment_batches؛ لا يرفع استثناء أبدًا.

    يعيد {"status": "disabled"|"saved"|"warning", ...}. التقرير يبقى
    صالحًا في الحالات كلها؛ "warning" تعني أن الحفظ وحده تعذر.
    """
    try:
        config = config_from_env(env)
    except ValueError as exc:
        return {"status": "warning", "warning_ar": str(exc)}
    if config is None:
        return {"status": "disabled"}
    payload = {
        "owner_id": config.owner_id,
        "source_filename": filename,
        "methodology_version": methodology_version,
        "sample_count": len(results),
        "summary": dict(summary),
        "results": [dict(row) for row in results],
    }
    request = urllib.request.Request(
        f"{config.url}/rest/v1/{TABLE}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            # مفتاح الخادم هنا فقط، ولا يُسجَّل ولا يظهر في أي رد.
            "apikey": config.service_role_key,
            "Authorization": f"Bearer {config.service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        })
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=config.timeout) as response:
            body = response.read().decode("utf-8", "replace")
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        return {"status": "warning",
                "warning_ar": f"تعذر الحفظ في Supabase (HTTP {exc.code})؛ "
                              "التقرير نفسه اكتمل ولم يتأثر."}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"status": "warning",
                "warning_ar": "تعذر الاتصال بSupabase لحفظ النتائج؛ "
                              "التقرير نفسه اكتمل ولم يتأثر."}
    if status not in (200, 201):
        return {"status": "warning",
                "warning_ar": f"تعذر الحفظ في Supabase (HTTP {status})؛ "
                              "التقرير نفسه اكتمل ولم يتأثر."}
    batch_id = None
    try:
        rows = json.loads(body) if body.strip() else []
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            batch_id = rows[0].get("id")
    except ValueError:
        batch_id = None
    return {"status": "saved", "batch_id": batch_id}
