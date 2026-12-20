"""Tests for Agent 5: Medicine Safety Agent & non-fabrication guarantees."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

from agents.medicine_safety_agent import MedicineSafetyAgent
from database.db import DatabaseManager
from services.medicine_database_service import MedicineDatabaseService
from utils.security import hash_password


class TestMedicineSafetyAgent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.db = DatabaseManager(Path(self._tmp.name) / "test.db")
        self.patient_id = self.db.create_user(
            "Safety Patient", "safe@example.com", hash_password("TestPass123"), "patient"
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_duplicate_medicine_detection(self) -> None:
        svc = MedicineDatabaseService(enabled=False)
        agent = MedicineSafetyAgent(db=self.db, medicine_db_service=svc)
        res = agent.check_medicine_list(
            [
                {"name": "Metformin 500 mg"},
                {"name": "metformin 850 mg"},
                {"name": "Amlodipine"},
            ]
        )
        self.assertEqual(len(res["duplicates"]), 1)
        self.assertEqual(res["duplicates"][0]["normalized_name"], "metformin")
        # When source disabled, MUST clearly list unverified medicines (never fabricate!)
        self.assertIn("Metformin 500 mg", res["unverified_medicines"])
        self.assertEqual(res["potential_interactions"], [])

    def test_label_lookup_unavailable_does_not_fabricate(self) -> None:
        svc = MedicineDatabaseService(enabled=False)
        info = svc.lookup_drug_label("Warfarin")
        self.assertFalse(info["verified"])
        self.assertIn("could not be verified", info["note"].lower())
        self.assertEqual(info["drug_interactions_text"], "")

    def test_explicit_label_interaction_reported(self) -> None:
        real_svc = MedicineDatabaseService(enabled=False)
        mock_svc = MagicMock()
        mock_svc.normalize_name.side_effect = real_svc.normalize_name
        mock_svc.check_duplicate_names.side_effect = real_svc.check_duplicate_names
        mock_svc.lookup_drug_label.side_effect = lambda name: {
            "verified": True,
            "medicine_name": name,
            "drug_interactions_text": "Coadministration with aspirin may increase bleeding risk."
            if "warfarin" in name.lower()
            else "",
            "warnings_text": "",
            "source": "openFDA mock",
            "note": "Test label",
        }
        agent = MedicineSafetyAgent(db=self.db, medicine_db_service=mock_svc)
        res = agent.check_medicine_list([{"name": "Warfarin"}, {"name": "Aspirin"}])
        self.assertEqual(len(res["potential_interactions"]), 1)
        self.assertIn("Aspirin", res["potential_interactions"][0]["evidence_note"])


if __name__ == "__main__":
    unittest.main()
