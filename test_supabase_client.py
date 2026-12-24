#!/usr/bin/env python3
"""اختبارات ربط Supabase الاختياري بمحاكاة HTTP، دون أي اتصال حقيقي."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error

import supabase_client

OWNER = "11111111-1111-4111-8111-111111111111"
ENV = {
    "SUPABASE_URL": "https://example.supabase.co",
    "SUPABASE_SERVICE_ROLE_KEY": "test-only-not-a-real-key",
    "SUPABASE_OWNER_ID": OWNER,
}


class FakeResponse(io.BytesIO):
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class SupabaseClientTests(unittest.TestCase):
    def test_disabled_without_env(self):
        def opener(*args, **kwargs):  # pragma: no cover - يجب ألا يُستدعى
            raise AssertionError("لا اتصال عند غياب الإعداد")
        result = supabase_client.save_assessment_batch(
            filename="a.xlsx", methodology_version="iqw-2026-12-24-v1",
            summary={}, results=[{"sample_code": "S1"}],
            env={}, opener=opener)
        self.assertEqual(result["status"], "disabled")

    def test_partial_config_is_warning_not_exception(self):
        result = supabase_client.save_assessment_batch(
            filename="a.xlsx", methodology_version=None, summary={},
            results=[], env={"SUPABASE_URL": "https://example.supabase.co"})
        self.assertEqual(result["status"], "warning")

    def test_save_posts_to_postgrest_with_owner(self):
        captured = {}

        def opener(request, timeout=None):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse(b'[{"id": "batch-1"}]')

        result = supabase_client.save_assessment_batch(
            filename="wells.xlsx",
            methodology_version="iqw-2026-12-24-v1",
            summary={"sheets": ["Summer 2026"]},
            results=[{"sample_code": "S1", "ussl_class": "C3S1"}],
            env=ENV, opener=opener)
        self.assertEqual(result, {"status": "saved", "batch_id": "batch-1"})
        self.assertEqual(
            captured["url"],
            "https://example.supabase.co/rest/v1/assessment_batches")
        self.assertEqual(captured["payload"]["owner_id"], OWNER)
        self.assertEqual(captured["payload"]["sample_count"], 1)
        self.assertEqual(
            captured["headers"]["Authorization"],
            "Bearer test-only-not-a-real-key")

    def test_http_error_is_warning(self):
        def opener(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, 401, "Unauthorized", {}, None)
        result = supabase_client.save_assessment_batch(
            filename="a.xlsx", methodology_version=None, summary={},
            results=[], env=ENV, opener=opener)
        self.assertEqual(result["status"], "warning")
        self.assertNotIn("test-only-not-a-real-key", result["warning_ar"])

    def test_network_error_is_warning(self):
        def opener(request, timeout=None):
            raise urllib.error.URLError("offline")
        result = supabase_client.save_assessment_batch(
            filename="a.xlsx", methodology_version=None, summary={},
            results=[], env=ENV, opener=opener)
        self.assertEqual(result["status"], "warning")

    def test_http_url_rejected_outside_localhost(self):
        env = dict(ENV, SUPABASE_URL="http://example.supabase.co")
        result = supabase_client.save_assessment_batch(
            filename="a.xlsx", methodology_version=None, summary={},
            results=[], env=env)
        self.assertEqual(result["status"], "warning")


if __name__ == "__main__":
    unittest.main()
