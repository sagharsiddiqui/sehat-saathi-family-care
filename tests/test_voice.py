"""Tests for Agent 4: Patient Voice Assistant Agent."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

from agents.reminder_agent import MedicineReminderAgent
from agents.voice_assistant_agent import PatientVoiceAssistantAgent
from database.db import DatabaseManager
from services.groq_service import GroqService
from utils.security import hash_password


class TestVoiceAssistantAgent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db = DatabaseManager(Path(self._tmp.name) / "test.db")
        self.patient_id = self.db.create_user(
            "Voice Patient", "voice@example.com", hash_password("TestPass123"), "patient"
        )
        self.reminder_agent = MedicineReminderAgent(db=self.db)
        med_id = self.db.create_medicine(
            patient_id=self.patient_id,
            name="Metformin",
            dosage="500 mg",
            frequency="Once daily",
            is_verified=True,
        )
        self.sched_id = self.reminder_agent.create_reminder(self.patient_id, med_id, "08:00")["schedule_id"]

        self.mock_speech = MagicMock()
        self.mock_tts = MagicMock()
        self.mock_tts.synthesize.return_value = {"ok": False, "audio_bytes": b""}
        self.agent = PatientVoiceAssistantAgent(
            reminder_agent=self.reminder_agent,
            speech_service=self.mock_speech,
            tts_service=self.mock_tts,
            groq_service=GroqService(api_key=""),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_roman_urdu_intents(self) -> None:
        self.assertEqual(self.agent.detect_intent("Dawa le li"), "confirm_taken")
        self.assertEqual(self.agent.detect_intent("Abhi nahi li"), "not_taken")
        self.assertEqual(self.agent.detect_intent("Dawa ka time kya hai?"), "ask_schedule")
        self.assertEqual(self.agent.detect_intent("Meri agli dawa kab hai?"), "ask_next_dose")
        self.assertEqual(self.agent.detect_intent("ابھی نہیں لی"), "not_taken")
        self.assertEqual(self.agent.detect_intent("دوا لے لی"), "confirm_taken")

    def test_low_confidence_voice_does_not_auto_mark_taken(self) -> None:
        self.mock_speech.transcribe_audio_bytes.return_value = {
            "ok": True,
            "text": "Dawa le li",
            "confidence": 0.42,  # Uncertain!
            "provider": "mock",
            "error": None,
            "needs_manual_fallback": False,
        }
        res = self.agent.handle_audio_input(self.patient_id, b"RIFFfakewav", generate_audio_reply=False)
        self.assertTrue(res["needs_confirmation"])
        self.assertEqual(res["action_taken"], "none")
        # Status MUST remain unconfirmed
        status = self.reminder_agent.get_today_reminders(self.patient_id)[0]["status"]
        self.assertEqual(status, "unconfirmed")

    def test_high_confidence_voice_marks_taken(self) -> None:
        self.mock_speech.transcribe_audio_bytes.return_value = {
            "ok": True,
            "text": "Dawa le li",
            "confidence": 0.91,
            "provider": "mock",
            "error": None,
            "needs_manual_fallback": False,
        }
        res = self.agent.handle_audio_input(self.patient_id, b"RIFFfakewav", generate_audio_reply=False)
        self.assertTrue(res["ok"])
        self.assertFalse(res["needs_confirmation"])
        self.assertEqual(
            self.reminder_agent.get_today_reminders(self.patient_id)[0]["status"], "taken"
        )

    def test_speech_recognition_failure_offers_manual_fallback(self) -> None:
        self.mock_speech.transcribe_audio_bytes.return_value = {
            "ok": False,
            "text": "",
            "confidence": 0.0,
            "provider": "mock",
            "error": "Could not understand audio",
            "needs_manual_fallback": True,
        }
        res = self.agent.handle_audio_input(self.patient_id, b"bad", generate_audio_reply=False)
        self.assertFalse(res["ok"])
        self.assertTrue(res["needs_manual_fallback"])
        self.assertEqual(res["intent"], "recognition_failed")


if __name__ == "__main__":
    unittest.main()
