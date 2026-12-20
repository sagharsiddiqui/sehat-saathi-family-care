"""Tests for Agent 3: Medicine Reminder Agent."""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from agents.reminder_agent import MedicineReminderAgent
from database.db import DatabaseManager
from utils.security import hash_password


class TestMedicineReminderAgent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db = DatabaseManager(Path(self._tmp.name) / "test.db")
        self.patient_id = self.db.create_user(
            "Reminder Patient", "rem@example.com", hash_password("TestPass123"), "patient"
        )
        self.agent = MedicineReminderAgent(db=self.db)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cannot_schedule_unverified_medicine(self) -> None:
        med_id = self.db.create_medicine(
            patient_id=self.patient_id,
            name="Metformin",
            dosage="500 mg",
            frequency="Twice daily",
            is_verified=False,
        )
        res = self.agent.create_reminder(self.patient_id, med_id, "08:00")
        self.assertFalse(res["ok"])
        self.assertIn("verified", res["error"].lower())

        # Database layer also enforces safety gate
        with self.assertRaises(ValueError):
            self.db.create_schedule(self.patient_id, med_id, "08:00")

    def test_create_schedule_and_update_statuses(self) -> None:
        med_id = self.db.create_medicine(
            patient_id=self.patient_id,
            name="Amlodipine",
            dosage="5 mg",
            frequency="Once daily",
            is_verified=True,
        )
        created = self.agent.create_reminder(self.patient_id, med_id, "09:00", dose_label="1 tablet")
        self.assertTrue(created["ok"])
        sched_id = created["schedule_id"]

        today_items = self.agent.get_today_reminders(self.patient_id)
        self.assertEqual(len(today_items), 1)
        self.assertEqual(today_items[0]["status"], "unconfirmed")

        # Upcoming check before 09:00
        before_dt = datetime.now().replace(hour=7, minute=30)
        upcoming = self.agent.get_upcoming_reminders(self.patient_id, now_dt=before_dt)
        self.assertEqual(len(upcoming), 1)

        # Mark taken
        upd = self.agent.confirm_dose(self.patient_id, sched_id, "taken", method="manual")
        self.assertTrue(upd["ok"])
        after_items = self.agent.get_today_reminders(self.patient_id)
        self.assertEqual(after_items[0]["status"], "taken")

        # Mark skipped
        self.agent.confirm_dose(self.patient_id, sched_id, "skipped", method="manual", notes="fasting")
        self.assertEqual(self.agent.get_today_reminders(self.patient_id)[0]["status"], "skipped")

    def test_rejects_invalid_time_format(self) -> None:
        med_id = self.db.create_medicine(
            patient_id=self.patient_id, name="TestMed", dosage="10 mg", frequency="Once daily", is_verified=True
        )
        res = self.agent.create_reminder(self.patient_id, med_id, "25:99")
        self.assertFalse(res["ok"])

    def test_pause_and_resume_schedule(self) -> None:
        med_id = self.db.create_medicine(
            patient_id=self.patient_id, name="PauseMed", dosage="10 mg", frequency="Once daily", is_verified=True
        )
        sched_id = self.agent.create_reminder(self.patient_id, med_id, "10:00")["schedule_id"]
        self.assertTrue(self.db.update_schedule(sched_id, self.patient_id, is_active=False))
        self.assertEqual(len(self.db.get_schedules_for_patient(self.patient_id, active_only=True)), 0)
        self.assertEqual(len(self.db.get_schedules_for_patient(self.patient_id, active_only=False)), 1)
        self.assertTrue(self.db.update_schedule(sched_id, self.patient_id, is_active=True))
        self.assertEqual(len(self.db.get_schedules_for_patient(self.patient_id, active_only=True)), 1)


if __name__ == "__main__":
    unittest.main()
