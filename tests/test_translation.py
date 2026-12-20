"""Tests for Agent 2: Urdu Translation Agent."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from agents.translation_agent import UrduTranslationAgent
from services.groq_service import GroqService
from utils.helpers import format_urdu_bidi_html


class TestUrduTranslationAgent(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = UrduTranslationAgent(groq_service=GroqService(api_key=""))

    def test_deterministic_translation_preserves_exact_name_and_dosage(self) -> None:
        res = self.agent.translate_instruction(
            medicine_name="Metformin",
            dosage="500 mg",
            frequency="Twice daily",
            timing_notes="After meal",
        )
        self.assertTrue(res["ok"])
        self.assertIn("Metformin", res["instructions_ur"])
        self.assertIn("500 mg", res["instructions_ur"])
        self.assertIn("دن میں دو بار", res["instructions_ur"])
        self.assertIn("کھانے کے بعد", res["instructions_ur"])
        self.assertIn("Metformin", res["instructions_roman"])
        self.assertIn("500 mg", res["instructions_roman"])

    def test_reminder_message_includes_urdu_period_and_time(self) -> None:
        msgs = self.agent.generate_reminder_message(
            medicine_name="Amlodipine",
            dosage="5 mg",
            scheduled_time="08:00",
            dose_label="1 tablet",
            timing_notes="morning",
        )
        self.assertIn("صبح", msgs["reminder_message_ur"])
        self.assertIn("Amlodipine", msgs["reminder_message_ur"])
        self.assertIn("5 mg", msgs["reminder_message_ur"])
        self.assertIn("08:00", msgs["reminder_message_ur"])
        self.assertIn("Subah", msgs["reminder_message_roman"])

    def test_llm_translation_rejected_if_it_drops_dosage(self) -> None:
        mock_groq = MagicMock()
        mock_groq.is_available.return_value = True
        mock_groq.chat_json.return_value = {
            "ok": True,
            "data": {
                "instructions_ur": "گولی روزانہ لیں",  # Missing name & dosage!
                "instructions_roman": "Goli rozana lein",
            },
            "source": "mock_groq",
        }
        agent = UrduTranslationAgent(groq_service=mock_groq)
        res = agent.translate_instruction("Metformin", "500 mg", "Once daily")
        self.assertTrue(res["ok"])
        # Fell back to deterministic template preserving exact name & dosage
        self.assertEqual(res["source"], "deterministic_template")
        self.assertIn("Metformin", res["instructions_ur"])
        self.assertIn("500 mg", res["instructions_ur"])

    def test_format_urdu_bidi_html_escapes_and_isolates(self) -> None:
        raw = "براہِ کرم <script>alert(1)</script> Metformin 500 mg لیں\n• 08:00 - Amlodipine 5 mg"
        out = format_urdu_bidi_html(raw)
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;", out)
        self.assertIn('<bdi dir="ltr">Metformin 500 mg</bdi>', out)
        self.assertIn("<br/>", out)


if __name__ == "__main__":
    unittest.main()
