"""Tests for Agent 6: Family Alert Agent, Notifications & Privacy Permissions."""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from agents.family_alert_agent import FamilyAlertAgent
from agents.reminder_agent import MedicineReminderAgent
from database.db import DatabaseManager
from services.notification_service import NotificationService
from utils.security import hash_password


class TestFamilyNotifications(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db = DatabaseManager(Path(self._tmp.name) / "test.db")
        self.patient_id = self.db.create_user(
            "Patient One", "pat1@example.com", hash_password("TestPass123"), "patient"
        )
        self.family_id = self.db.create_user(
            "Authorized Caregiver", "fam1@example.com", hash_password("TestPass123"), "family"
        )
        self.stranger_id = self.db.create_user(
            "Unauthorized User", "stranger@example.com", hash_password("TestPass123"), "family"
        )
        self.notif = NotificationService()
        self.notif.send_email = MagicMock(
            return_value={"ok": True, "delivery_status": "logged_only", "error": None}
        )
        self.alert_agent = FamilyAlertAgent(db=self.db, notification_service=self.notif)
        self.rem_agent = MedicineReminderAgent(db=self.db)

        self.fm_link = self.alert_agent.authorize_family_member(
            patient_id=self.patient_id,
            family_name="Authorized Caregiver",
            family_email="fam1@example.com",
            relationship="Son",
            can_view_schedule=True,
            can_view_reports=True,
            receive_alerts=True,
        )["family_member_id"]

        med_id = self.db.create_medicine(
            patient_id=self.patient_id,
            name="Amlodipine",
            dosage="5 mg",
            frequency="Once daily",
            is_verified=True,
        )
        self.rem_agent.create_reminder(self.patient_id, med_id, "08:00", grace_period_minutes=30)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_overdue_unconfirmed_creates_alert_once_with_disclaimer(self) -> None:
        # 45 minutes past 08:00 (grace is 30 min)
        late_dt = datetime.now().replace(hour=8, minute=45, second=0, microsecond=0)
        res1 = self.alert_agent.check_and_send_overdue_alerts(patient_id=self.patient_id, now_dt=late_dt)
        self.assertEqual(res1["overdue_checked"], 1)
        self.assertEqual(res1["alerts_created"], 1)

        alerts = self.db.get_alerts_for_patient(self.patient_id)
        self.assertEqual(len(alerts), 1)
        self.assertIn("UNCONFIRMED", alerts[0]["title"])
        self.assertIn("does NOT prove", alerts[0]["message"])

        # Re-running does NOT duplicate alert
        res2 = self.alert_agent.check_and_send_overdue_alerts(patient_id=self.patient_id, now_dt=late_dt)
        self.assertEqual(res2["alerts_created"], 0)

    def test_privacy_blocks_unauthorized_and_revoked_family(self) -> None:
        ok_view = self.alert_agent.get_family_patient_overview(self.family_id, self.patient_id)
        self.assertTrue(ok_view["ok"])

        denied = self.alert_agent.get_family_patient_overview(self.stranger_id, self.patient_id)
        self.assertFalse(denied["ok"])
        self.assertIn("access denied", denied["error"].lower())

        # Revoke authorized caregiver and confirm access is blocked
        self.db.revoke_family_member(self.patient_id, self.fm_link)
        revoked_view = self.alert_agent.get_family_patient_overview(self.family_id, self.patient_id)
        self.assertFalse(revoked_view["ok"])

    def test_smtp_mock_send(self) -> None:
        real_notif = NotificationService()
        mock_smtp_ctx = MagicMock()
        mock_server = MagicMock()
        mock_smtp_ctx.return_value.__enter__.return_value = mock_server
        res = real_notif.send_email(
            "fam1@example.com", "Test Subject", "Test Body", smtp_client_factory=mock_smtp_ctx
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["delivery_status"], "sent")
        mock_server.sendmail.assert_called_once()

    def test_smtp_ssl_port_465(self) -> None:
        real_notif = NotificationService()
        real_notif.smtp_enabled = True
        real_notif.smtp_host = "smtp.gmail.com"
        real_notif.smtp_port = 465
        real_notif.smtp_use_tls = False
        real_notif.smtp_username = "sender@example.com"
        real_notif.smtp_password = "fakepassword1234"
        real_notif.from_email = "sender@example.com"

        mock_ssl_ctx = MagicMock()
        mock_server = MagicMock()
        mock_ssl_ctx.return_value.__enter__.return_value = mock_server
        with patch("services.notification_service.smtplib.SMTP_SSL", mock_ssl_ctx):
            res = real_notif.send_email("fam1@example.com", "SSL Test", "Body")
        self.assertTrue(res["ok"])
        self.assertEqual(res["delivery_status"], "sent")
        mock_ssl_ctx.assert_called_once_with("smtp.gmail.com", 465, timeout=10)
        mock_server.starttls.assert_not_called()
        mock_server.login.assert_called_once_with("sender@example.com", "fakepassword1234")
        mock_server.sendmail.assert_called_once()

    def test_hidden_schedule_returns_none_counts(self) -> None:
        self.alert_agent.authorize_family_member(
            patient_id=self.patient_id,
            family_name="Limited Caregiver",
            family_email="fam1@example.com",
            can_view_schedule=False,
            can_view_reports=True,
            receive_alerts=True,
        )
        view = self.alert_agent.get_family_patient_overview(self.family_id, self.patient_id)
        self.assertTrue(view["ok"])
        self.assertIsNone(view["today_counts"])
        self.assertEqual(view["today_schedule"], [])

    def test_in_app_and_email_disabled_suppresses_alerts(self) -> None:
        self.db.update_user_settings(
            user_id=self.patient_id,
            in_app_notifications=False,
            email_notifications=False,
        )
        late_dt = datetime.now().replace(hour=8, minute=45, second=0, microsecond=0)
        res = self.alert_agent.check_and_send_overdue_alerts(patient_id=self.patient_id, now_dt=late_dt)
        self.assertEqual(res["alerts_created"], 0)
        self.assertEqual(len(self.db.get_alerts_for_patient(self.patient_id)), 0)

    def test_revoke_then_delete_family_member(self) -> None:
        self.assertTrue(self.db.revoke_family_member(self.patient_id, self.fm_link))
        self.assertTrue(self.db.delete_family_member(self.patient_id, self.fm_link))
        members = self.db.get_family_members_for_patient(self.patient_id, active_only=False)
        self.assertEqual(len(members), 0)


if __name__ == "__main__":
    unittest.main()
