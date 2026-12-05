# -*- coding: utf-8 -*-
"""Tests de la fachada de onboarding: key, smtp, cv, linkedin, queries."""
import json
import unittest
from unittest.mock import MagicMock, patch

import requests

from jobhunter.constants import DEFAULT_GEMINI_MODEL
from jobhunter.service import (
    extract_profile_from_cv,
    has_linkedin_session,
    linkedin_login,
    regenerate_queries,
    validate_gemini_key,
    verify_smtp,
)

CFG = {"gemini_api_key": "k", "gemini_model": "gemini-2.5-flash"}


def _http_response(status_code, message=""):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = {"error": {"code": status_code, "message": message}}
    return r


class TestValidateKey(unittest.TestCase):
    @patch("jobhunter.ai.gemini.requests.get")
    def test_valid_key(self, m_post):
        m_post.return_value = _http_response(200)
        res = validate_gemini_key("AQ.Ab test")
        self.assertTrue(res["ok"])
        self.assertEqual(m_post.call_args.kwargs["headers"]["x-goog-api-key"], "AQ.Abtest")  # espacios removidos
        self.assertNotIn("AQ.Abtest", m_post.call_args.args[0])
        self.assertIn(DEFAULT_GEMINI_MODEL, m_post.call_args.args[0])

    @patch("jobhunter.ai.gemini.requests.get")
    def test_validates_with_given_model(self, m_post):
        m_post.return_value = _http_response(200)
        validate_gemini_key("AQ.key", "gemini-3.5-flash-lite")
        self.assertIn("gemini-3.5-flash-lite", m_post.call_args.args[0])

    @patch("jobhunter.ai.gemini.requests.get")
    def test_invalid_key(self, m_post):
        m_post.return_value = _http_response(400, "API key not valid.")
        res = validate_gemini_key("bad-secret")
        self.assertFalse(res["ok"])
        self.assertIn("Clave invalida", res["error"])
        self.assertNotIn("bad-secret", res["error"])

    @patch("jobhunter.ai.gemini.requests.get")
    def test_model_not_available(self, m_post):
        m_post.return_value = _http_response(404, "models/x is not found")
        res = validate_gemini_key("AQ.secret", "gemini-3.6-flash")
        self.assertFalse(res["ok"])
        self.assertIn("gemini-3.6-flash", res["error"])
        self.assertNotIn("AQ.secret", res["error"])

    @patch("jobhunter.ai.gemini.requests.get",
           side_effect=requests.exceptions.ConnectionError("https://x?key=AQ.secret"))
    def test_network_error_hides_details(self, m_post):
        res = validate_gemini_key("AQ.secret")
        self.assertFalse(res["ok"])
        self.assertNotIn("AQ.secret", res["error"])
        self.assertIn("ConnectionError", res["error"])

    @patch("jobhunter.ai.gemini.requests.get")
    def test_overloaded_model_still_validates_key(self, m_post):
        m_post.return_value = _http_response(503, "This model is currently experiencing high demand.")
        res = validate_gemini_key("AQ.valid")
        self.assertTrue(res["ok"])

    @patch("jobhunter.ai.gemini.requests.get")
    def test_pasted_line_breaks_are_cleaned(self, m_post):
        m_post.return_value = _http_response(200)
        res = validate_gemini_key("\rAQ.pasted\r\n")
        self.assertTrue(res["ok"])
        self.assertEqual(m_post.call_args.kwargs["headers"]["x-goog-api-key"], "AQ.pasted")

    @patch("jobhunter.ai.gemini.requests.get",
           side_effect=requests.exceptions.InvalidHeader("bad header"))
    def test_invalid_header_reports_bad_characters(self, m_post):
        res = validate_gemini_key("AQ.raro")
        self.assertFalse(res["ok"])
        self.assertIn("caracteres no validos", res["error"])

    def test_empty_key(self):
        res = validate_gemini_key("")
        self.assertFalse(res["ok"])


class TestVerifySmtp(unittest.TestCase):
    def test_rejects_non_gmail(self):
        res = verify_smtp("yo@hotmail.com", "abcdefghijklmnop")
        self.assertFalse(res["ok"])

    def test_rejects_short_password(self):
        res = verify_smtp("yo@gmail.com", "corta")
        self.assertFalse(res["ok"])

    @patch("jobhunter.service.smtplib.SMTP")
    def test_valid_login(self, m_smtp):
        server = MagicMock()
        m_smtp.return_value.__enter__ = MagicMock(return_value=server)
        m_smtp.return_value.__exit__ = MagicMock(return_value=False)
        res = verify_smtp("yo@gmail.com", "abcd efgh ijkl mnop")
        self.assertTrue(res["ok"])
        server.login.assert_called_once_with("yo@gmail.com", "abcdefghijklmnop")

    @patch("jobhunter.service.smtplib.SMTP", side_effect=RuntimeError("auth fail"))
    def test_login_failure(self, m_smtp):
        res = verify_smtp("yo@gmail.com", "abcdefghijklmnop")
        self.assertFalse(res["ok"])
        self.assertIn("auth fail", res["error"])


class TestExtractCv(unittest.TestCase):
    @patch("jobhunter.service.call_gemini_vision")
    def test_happy(self, m_vision):
        m_vision.return_value = json.dumps({"name": "Jose", "title": "Dev"})
        res = extract_profile_from_cv(CFG, "cGRm")
        self.assertTrue(res["ok"])
        self.assertEqual(res["profile"]["name"], "Jose")

    @patch("jobhunter.service.call_gemini_vision")
    def test_no_name_is_invalid(self, m_vision):
        m_vision.return_value = json.dumps({"name": ""})
        res = extract_profile_from_cv(CFG, "cGRm")
        self.assertFalse(res["ok"])

    @patch("jobhunter.service.call_gemini_vision", side_effect=RuntimeError("api"))
    def test_api_error(self, m_vision):
        res = extract_profile_from_cv(CFG, "cGRm")
        self.assertFalse(res["ok"])
        self.assertIn("api", res["error"])


class TestLinkedin(unittest.TestCase):
    @patch("jobhunter.service.do_linkedin_login", return_value=True)
    def test_login_non_interactive(self, m_login):
        self.assertTrue(linkedin_login())
        m_login.assert_called_once_with(interactive=False)

    @patch("jobhunter.service.os.path.exists", return_value=True)
    def test_has_session(self, m_exists):
        self.assertTrue(has_linkedin_session())


class TestQueries(unittest.TestCase):
    @patch("jobhunter.service.save_config")
    @patch("jobhunter.service.generate_queries", return_value=(["q1", "q2"], True))
    def test_regenerate_saves(self, m_gen, m_save):
        cfg = {"profile": {"name": "J"}}
        res = regenerate_queries(cfg)
        self.assertEqual(res["queries"], ["q1", "q2"])
        self.assertTrue(res["from_ai"])
        self.assertEqual(cfg["search_queries"], ["q1", "q2"])
        m_save.assert_called_once_with(cfg)


if __name__ == "__main__":
    unittest.main()
