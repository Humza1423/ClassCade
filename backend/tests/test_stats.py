"""Exercise both checked-in clients against Flask without starting external services."""

import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
PROJECT = {"assessment_type": "summative", "assignment_type": "project"}
QUIZ = {"assessment_type": "formative", "assignment_type": "quiz"}
EXPECTED = {"health": 12, "strength": 23, "speed": 14, "defense": 7}


class StatsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # These modules belong to other routes. Keep the real Flask request stack.
        dependencies = {
            name: ModuleType(name)
            for name in (
                "requests",
                "google",
                "google.generativeai",
                "flask_cors",
                "flask_sqlalchemy",
            )
        }
        dependencies["google"].generativeai = dependencies["google.generativeai"]
        dependencies["flask_cors"].CORS = Mock()
        dependencies["flask_sqlalchemy"].SQLAlchemy = Mock()
        cls.transport = dependencies["requests"]
        with patch.dict(sys.modules, dependencies):
            app = runpy.run_path(str(ROOT / "backend/main.py"))["app"]
            cls.game = runpy.run_path(str(ROOT / "game/stats.py"))
        app.testing = True
        cls.client = app.test_client()

    def test_actual_game_client(self):
        def send(url, json):
            response = self.client.post("/update_stats", json=json)
            return Mock(status_code=response.status_code, json=response.get_json)

        with patch.object(self.transport, "post", side_effect=send, create=True):
            self.assertEqual(self.game["get_updated_stats"](), EXPECTED)
            self.assertEqual(self.game["stats"](), [23, 25, 12, 17, 14, 18, 12, 17])

    def test_form_keeps_totals_without_printing_student_fields(self):
        rows = [dict(PROJECT, title="private-test-marker", mark=90), QUIZ]
        out = io.StringIO()
        with redirect_stdout(out):
            response = self.client.post(
                "/update_stats", data={"stats": json.dumps(rows)}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), EXPECTED)
        self.assertNotIn("private-test-marker", out.getvalue())

    def test_empty_list_is_valid(self):
        for params in ({"json": {"assessments": []}}, {"data": {"stats": "[]"}}):
            response = self.client.post("/update_stats", **params)
            self.assertEqual(response.get_json(), dict.fromkeys(EXPECTED, 0))

    def test_unknown_labels_keep_existing_behavior(self):
        rows = [dict(PROJECT, assignment_type="unknown"), PROJECT, QUIZ]
        response = self.client.post("/update_stats", json={"assessments": rows})
        self.assertEqual(response.get_json(), EXPECTED)

    def test_malformed_requests_have_json_errors(self):
        for params in (
            {"data": {"stats": "["}},
            {"data": {"stats": "null"}},
            {"data": {"stats": "[{}]"}},
            {"data": {"other": "[]"}},
            {"data": "{", "content_type": "application/json"},
            {"json": []},
            {"json": {}},
            {"json": {"assessments": None}},
            {"json": {"assessments": [PROJECT, 3]}},
            {"json": {"assessments": [dict(QUIZ, assignment_type=[])]}},
            {"json": {"assessments": [dict(QUIZ, assessment_type=None)]}},
        ):
            with self.subTest(params=params):
                response = self.client.post("/update_stats", **params)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())
