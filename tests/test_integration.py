"""End-to-end integration tests for MainCoordinator, Reports, and Security."""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

from agents.coordinator import MainCoordinator
from database.db import DatabaseManager
from services.groq_service import GroqService
from services.medicine_database_service import MedicineDatabaseService
from utils.security import hash_password, verify_password


class TestMainCoordinatorIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db = DatabaseManager(Path(self._tmp.name) / "integration.db")
        self.img_path = Path(self._tmp.name) / "sample.png"
        self.img_path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

        mock_ocr = MagicMock()
        mock_ocr.is_available.return_value = True
        mock_ocr.extract_text.return_value = {
            "ok": True,
            "text": "1. Metformin 500 mg - Twice daily after meal",
            "confidence": 88.0,
            "low_confidence_words": [],
            "engine": "mock_ocr",
            "warning": "",
            "error": None,
        }

        self.coord = MainCoordinator(
            db=self.db,
            groq_service=GroqService(api_key=""),
            ocr_service=mock_ocr,
            medicine_db_service=MedicineDatabaseService(enabled=False),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_password_hashing_roundtrip(self) -> None:
        hashed = hash_password("SecurePass2026")
        self.assertNotIn("SecurePass2026", hashed)
        self.assertTrue(verify_password("SecurePass2026", hashed))
        self.assertFalse(verify_password("WrongPass2026", hashed))

    def test_full_end_to_end_patient_and_family_workflow(self) -> None:
        # 1. Register patient and family caregiver
        pid = self.db.create_user(
            "E2E Patient", "e2e_p@example.com", hash_password("Pass12345"), "patient"
        )
        fid = self.db.create_user(
            "E2E Family", "e2e_f@example.com", hash_password("Pass12345"), "family"
        )
        self.coord.family_alert_agent.authorize_family_member(
            pid, "E2E Family", "e2e_f@example.com", relationship="Daughter"
        )

        # 2. Process prescription (pending_verification)
        proc = self.coord.handle_request(
            "process_prescription",
            {
                "patient_id": pid,
                "image_filename": "sample.png",
                "image_path": str(self.img_path),
            },
        )
        self.assertTrue(proc["ok"])
        rx_id = proc["prescription_id"]
        med_id = proc["candidates"][0]["id"]

        # 3. Verify schedule creation is blocked BEFORE verification
        blocked = self.coord.handle_request(
            "create_reminder",
            {"patient_id": pid, "medicine_id": med_id, "scheduled_time": "08:00"},
        )
        self.assertFalse(blocked["ok"])

        # 4. Coordinated workflow: verify -> Urdu translate -> safety check
        wf = self.coord.handle_request(
            "verify_and_translate_prescription",
            {
                "prescription_id": rx_id,
                "patient_id": pid,
                "verified_by_user_id": pid,
                "edited_medicines": [
                    {
                        "id": med_id,
                        "name": "Metformin",
                        "dosage": "500 mg",
                        "frequency": "Twice daily",
                        "timing_notes": "After meal",
                    }
                ],
            },
        )
        self.assertTrue(wf["ok"])
        self.assertIn("Metformin", wf["translations"][0]["instructions_ur"])
        self.assertIn("500 mg", wf["translations"][0]["instructions_ur"])

        # 5. Create two verified reminders (08:00 and 20:00)
        s1 = self.coord.handle_request(
            "create_reminder",
            {"patient_id": pid, "medicine_id": med_id, "scheduled_time": "08:00"},
        )
        s2 = self.coord.handle_request(
            "create_reminder",
            {"patient_id": pid, "medicine_id": med_id, "scheduled_time": "20:00"},
        )
        self.assertTrue(s1["ok"] and s2["ok"])

        # 6. Voice text confirmation marks 08:00 taken
        v_res = self.coord.handle_request(
            "voice_text",
            {
                "patient_id": pid,
                "text": "Dawa le li",
                "target_schedule_id": s1["schedule_id"],
            },
        )
        self.assertTrue(v_res["ok"])
        self.assertEqual(v_res["intent"], "confirm_taken")

        # 7. Overdue alert triggers for unconfirmed 20:00 dose
        late_dt = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)
        al_res = self.coord.handle_request(
            "check_overdue_alerts", {"patient_id": pid, "now_dt": late_dt}
        )
        self.assertTrue(al_res["ok"])
        self.assertEqual(al_res["alerts_created"], 1)

        # 8. Authorized family dashboard sees accurate counts
        fam_view = self.coord.handle_request(
            "family_overview", {"family_user_id": fid, "patient_id": pid}
        )
        self.assertTrue(fam_view["ok"])
        self.assertEqual(fam_view["today_counts"]["taken"], 1)
        self.assertEqual(fam_view["today_counts"]["unconfirmed"], 1)

        # 9. Daily & Weekly reports + CSV export
        daily = self.coord.handle_request("daily_report", {"patient_id": pid})
        self.assertTrue(daily["ok"])
        self.assertEqual(daily["total_doses"], 2)
        self.assertEqual(daily["taken_count"], 1)
        self.assertEqual(daily["adherence_rate"], 50.0)

        weekly = self.coord.handle_request("weekly_report", {"patient_id": pid})
        self.assertTrue(weekly["ok"])
        self.assertEqual(len(weekly["daily_trend"]), 7)

        csv_out = self.coord.monitoring_agent.export_history_csv(
            pid, weekly["period_start"], weekly["period_end"]
        )
        self.assertIn("Metformin", csv_out)

        # 10. System status reports all 8 tables cleanly
        status = self.coord.get_system_status()
        self.assertEqual(len(status["database_tables"]), 8)


if __name__ == "__main__":
    unittest.main()
