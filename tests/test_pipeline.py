# -*- coding: utf-8 -*-
"""Tests del pipeline. Dada la complejidad de cmd_run (3 fases, interactivo,
Playwright), cubrimos el guard de configuracion y de sesion. La orquestacion
real se valida via smoke tests e2e."""
import os
import tempfile
import unittest
from unittest.mock import patch

from jobhunter.pipeline import _no_offers_message, _print_analysis_gaps, cmd_run


class CmdRunGuardsTests(unittest.TestCase):
    @patch("jobhunter.pipeline.console")
    @patch("jobhunter.pipeline.is_configured", return_value=False)
    def test_aborts_when_not_configured(self, _cfg, mock_console):
        cmd_run()
        printed = " ".join(str(c.args[0]) if c.args else "" for c in mock_console.print.call_args_list)
        self.assertIn("Falta configuracion", printed)

    @patch("jobhunter.pipeline.console")
    @patch("jobhunter.pipeline.os.path.exists", return_value=False)
    @patch("jobhunter.pipeline.is_configured", return_value=True)
    @patch("jobhunter.pipeline.load_config", return_value={"profile": {"name": "x"}})
    @patch("jobhunter.pipeline.load_kb", return_value={"runs": [], "applications": []})
    def test_aborts_without_session(self, _kb, _cfg, _ic, _exists, mock_console):
        cmd_run()
        printed = " ".join(str(c.args[0]) if c.args else "" for c in mock_console.print.call_args_list)
        self.assertIn("Sin sesion", printed)


class AnalysisGapTests(unittest.TestCase):
    def _printed(self, stats):
        with patch("jobhunter.pipeline.console") as mock_console:
            _print_analysis_gaps(stats)
        return " ".join(str(c.args[0]) for c in mock_console.print.call_args_list)

    def test_reports_quota_and_missing_posts(self):
        printed = self._printed({"posts_with_emails": 38, "posts_not_analyzed": 30,
                                 "quota_error": "Se agoto la cuota diaria"})
        self.assertIn("Se agoto la cuota diaria", printed)
        self.assertIn("30 de 38", printed)

    def test_silent_when_analysis_is_complete(self):
        self.assertEqual(self._printed({"posts_with_emails": 3, "posts_not_analyzed": 0,
                                        "quota_error": None}), "")

    def test_partial_analysis_never_claims_everything_was_sent(self):
        message = _no_offers_message({"already_applied": 1, "posts_not_analyzed": 30})
        self.assertNotIn("Todas", message)

    def test_complete_analysis_keeps_previous_messages(self):
        self.assertIn("ya fueron enviadas", _no_offers_message({"already_contacted": 1}))
        self.assertIn("No se encontraron", _no_offers_message({}))


if __name__ == "__main__":
    unittest.main()
