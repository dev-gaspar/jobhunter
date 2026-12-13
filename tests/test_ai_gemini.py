import json
import unittest
from unittest.mock import MagicMock, patch

from jobhunter.ai.gemini import (
    GeminiAPIError,
    GeminiProvider,
    GeminiQuotaExhaustedError,
    call_gemini,
    call_gemini_vision,
    clean_api_key,
)
from jobhunter.constants import DEFAULT_GEMINI_MODEL


def _mock_response(status_code=200, text="respuesta ok"):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": text}]}}]
    }
    return r


def _mock_error(status_code, message):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = {"error": {"code": status_code, "message": message}}
    return r


class GeminiProviderTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"gemini_api_key": "FAKEKEY", "gemini_model": "gemini-3.5-flash-lite"}

    def test_url_contains_model_but_not_key(self):
        url = GeminiProvider(self.cfg)._url()
        self.assertIn("gemini-3.5-flash-lite:generateContent", url)
        self.assertNotIn("FAKEKEY", url)
        self.assertNotIn("key=", url)

    @patch("jobhunter.ai.gemini.requests.post")
    def test_key_sent_in_header(self, mock_post):
        mock_post.return_value = _mock_response()
        GeminiProvider(self.cfg).generate("p")
        headers = mock_post.call_args.kwargs["headers"]
        self.assertEqual(headers["x-goog-api-key"], "FAKEKEY")

    def test_retired_model_falls_back_to_default(self):
        cfg = {"gemini_api_key": "K", "gemini_model": "gemini-2.5-flash"}
        self.assertEqual(GeminiProvider(cfg).model, DEFAULT_GEMINI_MODEL)

    def test_missing_model_uses_default(self):
        self.assertEqual(GeminiProvider({"gemini_api_key": "K"}).model, DEFAULT_GEMINI_MODEL)

    @patch("jobhunter.ai.gemini.time.sleep")
    @patch("jobhunter.ai.gemini.requests.post")
    def test_exhausted_retries_report_last_google_error(self, mock_post, mock_sleep):
        mock_post.return_value = _mock_error(503, "This model is currently experiencing high demand.")
        with self.assertRaises(GeminiAPIError) as ctx:
            GeminiProvider(self.cfg).generate("prompt")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIn("high demand", str(ctx.exception))
        self.assertEqual(mock_post.call_count, 3)

    @patch("jobhunter.ai.gemini.time.sleep")
    @patch("jobhunter.ai.gemini.requests.post")
    def test_client_error_raises_without_retry(self, mock_post, mock_sleep):
        mock_post.return_value = _mock_error(404, "models/x is not found")
        with self.assertRaises(GeminiAPIError) as ctx:
            GeminiProvider(self.cfg).generate("prompt")
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertIn("is not found", ctx.exception.message)
        self.assertEqual(mock_post.call_count, 1)

    @patch("jobhunter.ai.gemini.requests.post")
    @patch("jobhunter.ai.gemini.requests.get")
    def test_check_access_reads_model_metadata_without_generating(self, mock_get, mock_post):
        mock_get.return_value = _mock_response()
        GeminiProvider(self.cfg).check_access()
        mock_post.assert_not_called()
        url = mock_get.call_args.args[0]
        self.assertTrue(url.endswith("/models/gemini-3.5-flash-lite"))
        self.assertNotIn("FAKEKEY", url)
        self.assertEqual(mock_get.call_args.kwargs["headers"]["x-goog-api-key"], "FAKEKEY")
        self.assertEqual(mock_get.call_args.kwargs["timeout"], 10)

    @patch("jobhunter.ai.gemini.requests.get")
    def test_check_access_raises_without_retry(self, mock_get):
        mock_get.return_value = _mock_error(401, "API key not valid.")
        with self.assertRaises(GeminiAPIError):
            GeminiProvider(self.cfg).check_access()
        self.assertEqual(mock_get.call_count, 1)

    @patch("jobhunter.ai.gemini.requests.get")
    def test_check_access_accepts_overload_and_quota(self, mock_get):
        # 503/429 llegan con la clave ya autenticada: no son un rechazo.
        for status in (503, 429):
            mock_get.reset_mock()
            mock_get.return_value = _mock_error(status, "This model is currently experiencing high demand.")
            GeminiProvider(self.cfg).check_access()
            self.assertEqual(mock_get.call_count, 1)

    @patch("jobhunter.ai.gemini.requests.get")
    def test_error_without_json_body_uses_reason(self, mock_get):
        r = MagicMock()
        r.status_code = 403
        r.reason = "Forbidden"
        r.json.side_effect = ValueError("no json")
        mock_get.return_value = r
        with self.assertRaises(GeminiAPIError) as ctx:
            GeminiProvider(self.cfg).check_access()
        self.assertEqual(ctx.exception.message, "Forbidden")

    @patch("jobhunter.ai.gemini.requests.post")
    def test_generate_returns_text(self, mock_post):
        mock_post.return_value = _mock_response(text="hola")
        result = GeminiProvider(self.cfg).generate("prompt test")
        self.assertEqual(result, "hola")

    @patch("jobhunter.ai.gemini.requests.post")
    def test_generate_strips_markdown_fences(self, mock_post):
        mock_post.return_value = _mock_response(text='```json\n{"a":1}\n```')
        result = GeminiProvider(self.cfg).generate("prompt test")
        self.assertIn('"a":1', result)
        self.assertNotIn("```", result)

    @patch("jobhunter.ai.gemini.time.sleep")
    @patch("jobhunter.ai.gemini.requests.post")
    def test_retry_on_429(self, mock_post, mock_sleep):
        mock_post.side_effect = [_mock_response(429), _mock_response(429), _mock_response(text="ok")]
        result = GeminiProvider(self.cfg).generate("prompt")
        self.assertEqual(result, "ok")
        self.assertEqual(mock_post.call_count, 3)

    @patch("jobhunter.ai.gemini.time.sleep")
    @patch("jobhunter.ai.gemini.requests.post")
    def test_retry_on_5xx(self, mock_post, mock_sleep):
        mock_post.side_effect = [_mock_response(503), _mock_response(text="ok")]
        result = GeminiProvider(self.cfg).generate("prompt")
        self.assertEqual(result, "ok")

    @patch("jobhunter.ai.gemini.time.sleep")
    @patch("jobhunter.ai.gemini.requests.post")
    def test_max_retries_exceeded_raises(self, mock_post, mock_sleep):
        mock_post.return_value = _mock_response(429)
        with self.assertRaises(Exception):
            GeminiProvider(self.cfg).generate("prompt")

    @patch("jobhunter.ai.gemini.requests.post")
    def test_generate_vision_includes_inline_data(self, mock_post):
        mock_post.return_value = _mock_response(text="extracted")
        GeminiProvider(self.cfg).generate_vision("lee", "BASE64DATA", "application/pdf")
        payload = mock_post.call_args.kwargs["json"]
        parts = payload["contents"][0]["parts"]
        self.assertEqual(parts[0]["text"], "lee")
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "application/pdf")
        self.assertEqual(parts[1]["inline_data"]["data"], "BASE64DATA")


def _mock_quota_error(quota_id, retry_delay=None):
    """429 con la estructura real de details que devuelve Google."""
    r = _mock_error(429, "You exceeded your current quota")
    details = [{"violations": [{"quotaId": quota_id, "quotaValue": "500"}]}]
    if retry_delay:
        details.append({"retryDelay": retry_delay})
    r.json.return_value["error"]["details"] = details
    return r


class DailyQuotaTests(unittest.TestCase):
    DAILY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"

    def setUp(self):
        self.cfg = {"gemini_api_key": "FAKEKEY", "gemini_model": "gemini-3.5-flash-lite"}

    def _generate_error(self, response):
        with patch("jobhunter.ai.gemini.time.sleep") as mock_sleep, \
             patch("jobhunter.ai.gemini.requests.post", return_value=response) as mock_post:
            with self.assertRaises(GeminiAPIError) as ctx:
                GeminiProvider(self.cfg).generate("p")
        return ctx.exception, mock_post, mock_sleep

    def test_daily_quota_fails_at_once_without_waiting(self):
        error, mock_post, mock_sleep = self._generate_error(_mock_quota_error(self.DAILY, "44883s"))
        self.assertIsInstance(error, GeminiQuotaExhaustedError)
        self.assertEqual(mock_post.call_count, 1)
        mock_sleep.assert_not_called()

    def test_daily_quota_message_is_ready_for_the_user(self):
        error, _, _ = self._generate_error(_mock_quota_error(self.DAILY, "44883s"))
        self.assertIn("cuota diaria", str(error))
        self.assertIn("gemini-3.5-flash-lite", str(error))
        self.assertIn("12 h 29 min", str(error))
        self.assertEqual(error.message, "You exceeded your current quota")

    def test_daily_quota_without_retry_delay(self):
        error, _, _ = self._generate_error(_mock_quota_error(self.DAILY))
        self.assertIsNone(error.retry_after)
        self.assertNotIn("reintentar", str(error))

    def test_per_minute_quota_is_still_retried(self):
        error, mock_post, _ = self._generate_error(_mock_quota_error(self.PER_MINUTE, "20s"))
        self.assertNotIsInstance(error, GeminiQuotaExhaustedError)
        self.assertEqual(mock_post.call_count, 3)


class CleanApiKeyTests(unittest.TestCase):
    def test_removes_whitespace_and_line_breaks(self):
        self.assertEqual(clean_api_key(" \rAQ.Ab-cd_9\n\t"), "AQ.Ab-cd_9")

    def test_removes_invisible_and_control_chars(self):
        self.assertEqual(clean_api_key("﻿AQ.​Ab\x00cd"), "AQ.Abcd")

    def test_removes_bracketed_paste_markers(self):
        self.assertEqual(clean_api_key("\x1b[200~AQ.Abcd\x1b[201~"), "AQ.Abcd")

    def test_none_is_empty(self):
        self.assertEqual(clean_api_key(None), "")

    @patch("jobhunter.ai.gemini.requests.post")
    def test_provider_sends_clean_key(self, mock_post):
        mock_post.return_value = _mock_response()
        GeminiProvider({"gemini_api_key": "AQ.key\r\n"}).generate("p")
        self.assertEqual(mock_post.call_args.kwargs["headers"]["x-goog-api-key"], "AQ.key")


class LegacyWrappersTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"gemini_api_key": "FAKEKEY", "gemini_model": DEFAULT_GEMINI_MODEL}

    @patch("jobhunter.ai.gemini.requests.post")
    def test_call_gemini_wrapper(self, mock_post):
        mock_post.return_value = _mock_response(text="wrapper")
        self.assertEqual(call_gemini(self.cfg, "p"), "wrapper")

    @patch("jobhunter.ai.gemini.requests.post")
    def test_call_gemini_vision_wrapper(self, mock_post):
        mock_post.return_value = _mock_response(text="vwrapper")
        self.assertEqual(call_gemini_vision(self.cfg, "p", "B64"), "vwrapper")


if __name__ == "__main__":
    unittest.main()
