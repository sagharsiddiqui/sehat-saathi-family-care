"""Tests for Agent 1: Prescription Processing Agent & validation gates."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

from agents.prescription_agent import PrescriptionProcessingAgent
from database.db import DatabaseManager
from services.groq_service import GroqService
from utils.security import hash_password
from utils.validators import validate_date_iso, validate_uploaded_image


class TestPrescriptionAgent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.db = DatabaseManager(self.db_path)
        self.patient_id = self.db.create_user(
            "Test Patient", "p1@example.com", hash_password("TestPass123"), "patient"
        )
        self.img_path = Path(self._tmp.name) / "rx.png"
        # Minimal PNG header bytes
        self.img_path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

        self.mock_ocr = MagicMock()
        self.mock_ocr.extract_text.return_value = {
            "ok": True,
            "text": (
                "Dr. Demo Clinic\n"
                "1. Metformin 500 mg - Twice daily after meal\n"
                "2. Amoxicillin - take unclear\n"
            ),
            "confidence": 68.0,
            "low_confidence_words": ["Amoxicillin", "unclear"],
            "engine": "mock_ocr",
            "warning": "Low confidence test warning.",
            "error": None,
        }
        self.agent = PrescriptionProcessingAgent(
            db=self.db,
            ocr_service=self.mock_ocr,
            groq_service=GroqService(api_key=""),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_extract_candidates_flags_uncertain_fields(self) -> None:
        res = self.agent.process_prescription(
            patient_id=self.patient_id,
            image_filename="rx.png",
            image_path=self.img_path,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "pending_verification")
        self.assertGreaterEqual(len(res["candidates"]), 2)

        met = next(c for c in res["candidates"] if "Metformin" in c["name"])
        self.assertEqual(met["dosage"], "500 mg")
        self.assertEqual(met["frequency"], "Twice daily")

        amox = next(c for c in res["candidates"] if "Amoxicillin" in c["name"])
        # Must NOT invent dosage or frequency when missing!
        self.assertEqual(amox["dosage"], "")
        self.assertEqual(amox["frequency"], "")
        self.assertTrue(amox["needs_review"])
        self.assertIn("dosage", amox["uncertain_fields"])

    def test_prescription_verification_required_and_updates_status(self) -> None:
        res = self.agent.process_prescription(
            patient_id=self.patient_id,
            image_filename="rx.png",
            image_path=self.img_path,
        )
        rx_id = res["prescription_id"]
        meds = self.db.get_medicines_for_prescription(rx_id)
        self.assertTrue(all(m["is_verified"] == 0 for m in meds))

        # Validation fails if dosage missing
        bad = self.agent.verify_prescription(
            prescription_id=rx_id,
            patient_id=self.patient_id,
            verified_by_user_id=self.patient_id,
            edited_medicines=[{"name": "Metformin", "dosage": "", "frequency": "Twice daily"}],
        )
        self.assertFalse(bad["ok"])

        # Succeeds when verified fields complete
        good = self.agent.verify_prescription(
            prescription_id=rx_id,
            patient_id=self.patient_id,
            verified_by_user_id=self.patient_id,
            edited_medicines=[
                {
                    "id": meds[0]["id"],
                    "name": "Metformin",
                    "dosage": "500 mg",
                    "frequency": "Twice daily",
                    "timing_notes": "After meal",
                }
            ],
            verification_notes="Checked manually",
        )
        self.assertTrue(good["ok"])
        rx = self.db.get_prescription_by_id(rx_id, self.patient_id)
        self.assertEqual(rx["status"], "verified")

    def test_validate_uploaded_image_rejects_bad_files(self) -> None:
        ok, _ = validate_uploaded_image("evil.exe", b"MZ123456")
        self.assertFalse(ok)
        ok, _ = validate_uploaded_image("fake.png", b"not a png file")
        self.assertFalse(ok)
        ok, _ = validate_uploaded_image("valid.png", b"\x89PNG\r\n\x1a\n" + b"0" * 16)
        self.assertTrue(ok)

    def test_validate_date_iso(self) -> None:
        self.assertTrue(validate_date_iso("2026-12-19")[0])
        self.assertFalse(validate_date_iso("19-12-2026")[0])
        self.assertFalse(validate_date_iso("not-a-date")[0])

    def test_manual_text_without_image_extracts(self) -> None:
        res = self.agent.process_prescription(
            patient_id=self.patient_id,
            manual_raw_text="Metformin 500 mg - Twice daily after meal; Amlodipine 5 mg - Once daily morning",
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["ocr_engine"], "manual_text")
        self.assertEqual(res["status"], "pending_verification")
        names = [c["name"] for c in res["candidates"]]
        self.assertEqual(names, ["Metformin", "Amlodipine"])
        self.mock_ocr.extract_text.assert_not_called()

    def test_sample_prescription_text_extracts_three(self) -> None:
        sample = (
            "Demo sample prescription (not a real prescription)\n"
            "1. Metformin 500 mg - Twice daily after meal\n"
            "2. Amlodipine 5 mg - Once daily morning\n"
            "3. Cetirizine 10 mg - Once at night"
        )
        res = self.agent.process_prescription(patient_id=self.patient_id, manual_raw_text=sample)
        self.assertTrue(res["ok"])
        self.assertEqual([c["name"] for c in res["candidates"]],
                         ["Metformin", "Amlodipine", "Cetirizine"])

if __name__ == "__main__":
    unittest.main()
