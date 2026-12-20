"""Agent 1: Prescription Processing Agent.

Safety Rules:
- NEVER invents a medicine name, dosage, frequency, or prescription instruction.
- Marks unclear/missing fields for manual verification.
- Prescriptions cannot activate reminders until explicitly verified.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from database.db import DatabaseManager
from services.groq_service import GroqService
from services.ocr_service import OCRService
from utils.logger import get_logger
from utils.validators import validate_medicine_entry

logger = get_logger("agents.prescription")

_STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%))\b", re.IGNORECASE)
_FREQ_PATTERNS = [
    (re.compile(r"\b(once\s+(?:a\s+)?daily|od|1\s*-\s*0\s*-\s*0|0\s*-\s*0\s*-\s*1|q\.?d\.?)\b", re.I), "Once daily"),
    (re.compile(r"\b(twice\s+(?:a\s+)?daily|bd|bid|1\s*-\s*0\s*-\s*1|two\s+times)\b", re.I), "Twice daily"),
    (re.compile(r"\b(thrice\s+(?:a\s+)?daily|three\s+times|tds|tid|1\s*-\s*1\s*-\s*1)\b", re.I), "Three times daily"),
    (re.compile(r"\b(four\s+times|qid)\b", re.I), "Four times daily"),
    (re.compile(r"\b(as\s+needed|prn|when\s+needed)\b", re.I), "As needed"),
    (re.compile(r"\b(at\s+night|bedtime|hs)\b", re.I), "Once at night"),
]
_TIMING_PATTERNS = [
    (re.compile(r"\b(after\s+(?:a\s+)?meal[s]?|after\s+food|pc)\b", re.I), "After meal"),
    (re.compile(r"\b(before\s+(?:a\s+)?meal[s]?|before\s+food|empty\s+stomach|ac)\b", re.I), "Before meal"),
    (re.compile(r"\b(morning|subah)\b", re.I), "Morning"),
    (re.compile(r"\b(evening|shaam)\b", re.I), "Evening"),
    (re.compile(r"\b(night|bedtime|raat)\b", re.I), "Night"),
]


class PrescriptionProcessingAgent:
    """Extracts candidate medicine records from prescription images/text with review flags."""

    def __init__(
        self,
        db: DatabaseManager,
        ocr_service: Optional[OCRService] = None,
        groq_service: Optional[GroqService] = None,
    ) -> None:
        self.db = db
        self.ocr_service = ocr_service or OCRService()
        self.groq_service = groq_service or GroqService()

    def process_prescription(
        self,
        patient_id: int,
        image_filename: str = "",
        image_path: str | Path = "",
        manual_raw_text: str = "",
        doctor_name: str = "",
        prescription_date: str = "",
    ) -> Dict[str, Any]:
        """Run OCR (or use pasted raw text), extract candidate medicines, save as pending."""
        manual_text = (manual_raw_text or "").strip()
        has_image = bool(str(image_path or "").strip()) and Path(image_path).exists()
        if manual_text or not has_image:
            # Manual/sample text fallback works with NO image and no OCR call.
            ocr_result = {"text": "", "confidence": 0.0, "engine": "none",
                          "low_confidence_words": [], "warning": ""}
        else:
            ocr_result = self.ocr_service.extract_text(image_path)
        combined_text = manual_text or ocr_result.get("text", "").strip()
        engine_used = "manual_text" if manual_text else ocr_result.get("engine", "none")
        base_confidence = 80.0 if manual_text else float(ocr_result.get("confidence", 0.0))

        candidates = self.extract_candidates_from_text(
            raw_text=combined_text,
            base_confidence=base_confidence,
            low_conf_words=ocr_result.get("low_confidence_words", []),
        )

        # Always save prescription as pending_verification (NEVER auto-verified)
        rx_id = self.db.create_prescription(
            patient_id=patient_id,
            image_filename=image_filename or "manual_text_entry",
            image_path=str(image_path),
            raw_ocr_text=combined_text,
            ocr_engine=engine_used,
            ocr_confidence=base_confidence,
            doctor_name=doctor_name,
            prescription_date=prescription_date,
            status="pending_verification",
        )

        saved_medicines: List[Dict[str, Any]] = []
        for cand in candidates:
            med_id = self.db.create_medicine(
                patient_id=patient_id,
                prescription_id=rx_id,
                name=cand["name"],
                dosage=cand["dosage"],
                frequency=cand["frequency"],
                timing_notes=cand["timing_notes"],
                instructions_en=cand["raw_line"],
                confidence=cand["confidence"],
                needs_review=cand["needs_review"],
                is_verified=False,
                is_active=True,
            )
            cand["id"] = med_id
            saved_medicines.append(cand)

        warnings: List[str] = []
        if ocr_result.get("warning") and not manual_text:
            warnings.append(ocr_result["warning"])
        if not saved_medicines:
            warnings.append(
                "No candidate medicines could be extracted automatically. "
                "Please add medicines manually below and verify before activating reminders."
            )
        warnings.append(
            "Verification required: extracted prescription details will NOT activate reminders "
            "until reviewed and confirmed by the patient/caregiver (and a healthcare professional where needed)."
        )

        return {
            "ok": True,
            "prescription_id": rx_id,
            "status": "pending_verification",
            "raw_ocr_text": combined_text,
            "ocr_engine": engine_used,
            "ocr_confidence": base_confidence,
            "candidates": saved_medicines,
            "warnings": warnings,
        }

    def extract_candidates_from_text(
        self,
        raw_text: str,
        base_confidence: float = 0.0,
        low_conf_words: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Extract candidate medicine entries without inventing missing information."""
        cleaned_text = (raw_text or "").strip()
        if not cleaned_text:
            return []

        # Attempt LLM structuring only if Groq is configured, then validate strictly
        if self.groq_service.is_available():
            llm_candidates = self._extract_with_groq(cleaned_text, base_confidence)
            if llm_candidates:
                return llm_candidates

        return self._extract_with_rules(cleaned_text, base_confidence, low_conf_words or [])

    def _extract_with_groq(self, raw_text: str, base_confidence: float) -> List[Dict[str, Any]]:
        system_prompt = (
            "You are a careful prescription text parser. Extract ONLY information explicitly "
            "present in the OCR text. NEVER invent, guess, or complete a medicine name, dosage, "
            "frequency, or timing. If a field is unclear or missing, return an empty string \"\" "
            "and list the field name in \"uncertain_fields\". "
            "Return JSON object with key \"medicines\" containing a list of objects with keys: "
            "name, dosage, frequency, timing_notes, raw_line, uncertain_fields."
        )
        res = self.groq_service.chat_json(system_prompt=system_prompt, user_prompt=raw_text)
        if not res["ok"] or not isinstance(res.get("data"), dict):
            return []

        items = res["data"].get("medicines")
        if not isinstance(items, list):
            return []

        results: List[Dict[str, Any]] = []
        raw_lower = raw_text.lower()
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            # Guard against hallucinated medicine names not present in raw text
            if not name or name.lower().split()[0] not in raw_lower:
                continue
            dosage = str(item.get("dosage", "")).strip()
            frequency = str(item.get("frequency", "")).strip()
            timing_notes = str(item.get("timing_notes", "")).strip()
            uncertain = list(item.get("uncertain_fields") or [])

            for field_name, val in [("dosage", dosage), ("frequency", frequency), ("timing_notes", timing_notes)]:
                if not val and field_name not in uncertain:
                    uncertain.append(field_name)

            needs_review = bool(uncertain) or base_confidence < 75.0
            conf = round(max(10.0, min(95.0, base_confidence - 10.0 * len(uncertain))), 1)
            results.append(
                {
                    "name": name,
                    "dosage": dosage,
                    "frequency": frequency,
                    "timing_notes": timing_notes,
                    "raw_line": str(item.get("raw_line", "")).strip() or name,
                    "confidence": conf,
                    "uncertain_fields": uncertain,
                    "needs_review": needs_review,
                }
            )
        return results

    def _extract_with_rules(
        self,
        raw_text: str,
        base_confidence: float,
        low_conf_words: List[str],
    ) -> List[Dict[str, Any]]:
        """Deterministic line-by-line parser; leaves missing fields blank and flags them."""
        low_set = {w.lower().strip(".,;:") for w in low_conf_words}
        ignore_prefixes = (
            "dr.", "dr ", "doctor", "patient", "name:", "age:", "date:", "clinic",
            "hospital", "rx", "address", "phone", "demo sample", "signature", "follow",
        )
        candidates: List[Dict[str, Any]] = []

        for raw_line in raw_text.replace(";", "\n").splitlines():
            line = raw_line.strip()
            if len(line) < 3:
                continue
            lower = line.lower()
            if any(lower.startswith(pref) for pref in ignore_prefixes):
                continue

            # Strip leading numbering (e.g., "1. ", "2) ")
            stripped = re.sub(r"^\d+[\.\)\-]\s*", "", line).strip()
            if not stripped:
                continue

            strength_match = _STRENGTH_RE.search(stripped)
            dosage = strength_match.group(1).strip() if strength_match else ""

            frequency = ""
            for pattern, label in _FREQ_PATTERNS:
                if pattern.search(stripped):
                    frequency = label
                    break

            timings: List[str] = []
            for pattern, label in _TIMING_PATTERNS:
                if pattern.search(stripped) and label not in timings:
                    timings.append(label)
            timing_notes = ", ".join(timings)

            # Determine candidate medicine name strictly from text before strength/dash
            name_part = stripped
            if strength_match:
                name_part = stripped[: strength_match.start()].strip()
            elif "-" in stripped:
                name_part = stripped.split("-", 1)[0].strip()
            name_part = re.sub(r"^(?:tab|tablet|cap|capsule|syp|syrup|inj|injection)\.?\s+", "", name_part, flags=re.I)
            name_part = name_part.strip(" ,;:-")

            # Only accept lines that look like a real medicine entry (name + dosage OR freq OR bullet)
            looks_like_med = bool(name_part) and (
                bool(dosage)
                or bool(frequency)
                or re.match(r"^(?:\d+[\.\)]|\-|\*)\s*", line)
                or re.match(r"^(?:tab|tablet|cap|capsule|syp|syrup)\b", stripped, re.I)
            )
            if not looks_like_med:
                continue

            uncertain_fields: List[str] = []
            if not dosage:
                uncertain_fields.append("dosage")
            if not frequency:
                uncertain_fields.append("frequency")
            if not timing_notes:
                uncertain_fields.append("timing_notes")

            line_tokens = {t.lower().strip(".,;:") for t in stripped.split()}
            has_low_conf_word = bool(line_tokens.intersection(low_set))
            if has_low_conf_word:
                uncertain_fields.append("ocr_readability")

            missing_penalty = 12.0 * len([f for f in uncertain_fields if f != "ocr_readability"])
            conf = round(max(15.0, min(95.0, (base_confidence or 70.0) - missing_penalty - (15.0 if has_low_conf_word else 0.0))), 1)

            candidates.append(
                {
                    "name": name_part[:80],
                    "dosage": dosage,
                    "frequency": frequency,
                    "timing_notes": timing_notes,
                    "raw_line": line,
                    "confidence": conf,
                    "uncertain_fields": uncertain_fields,
                    "needs_review": True if uncertain_fields or conf < 75.0 else False,
                }
            )

        return candidates

    def verify_prescription(
        self,
        prescription_id: int,
        patient_id: int,
        verified_by_user_id: int,
        edited_medicines: List[Dict[str, Any]],
        verification_notes: str = "",
    ) -> Dict[str, Any]:
        """Validate human-reviewed medicines and mark prescription as verified."""
        rx = self.db.get_prescription_by_id(prescription_id, patient_id=patient_id)
        if not rx:
            return {"ok": False, "error": "Prescription not found."}

        if not edited_medicines:
            return {
                "ok": False,
                "error": "At least one verified medicine is required to verify a prescription.",
            }

        all_errors: List[str] = []
        for idx, med in enumerate(edited_medicines, start=1):
            valid, errs = validate_medicine_entry(med)
            if not valid:
                all_errors.extend([f"Medicine #{idx}: {e}" for e in errs])
        if all_errors:
            return {"ok": False, "error": "Validation failed.", "details": all_errors}

        verified_ids: List[int] = []
        for med in edited_medicines:
            med_id = med.get("id")
            instructions_en = (
                med.get("instructions_en")
                or f"Take {med['name']} {med['dosage']}, {med['frequency']}"
                + (f" ({med.get('timing_notes', '').strip()})" if med.get("timing_notes", "").strip() else "")
                + "."
            )
            if med_id and self.db.get_medicine_by_id(int(med_id), patient_id=patient_id):
                self.db.update_medicine(
                    int(med_id),
                    patient_id=patient_id,
                    name=med["name"],
                    dosage=med["dosage"],
                    frequency=med["frequency"],
                    timing_notes=med.get("timing_notes", ""),
                    instructions_en=instructions_en,
                    needs_review=False,
                    is_verified=True,
                    is_active=True,
                )
                verified_ids.append(int(med_id))
            else:
                new_id = self.db.create_medicine(
                    patient_id=patient_id,
                    prescription_id=prescription_id,
                    name=med["name"],
                    dosage=med["dosage"],
                    frequency=med["frequency"],
                    timing_notes=med.get("timing_notes", ""),
                    instructions_en=instructions_en,
                    confidence=100.0,
                    needs_review=False,
                    is_verified=True,
                    is_active=True,
                )
                verified_ids.append(new_id)

        self.db.update_prescription_status(
            prescription_id=prescription_id,
            patient_id=patient_id,
            status="verified",
            verified_by_user_id=verified_by_user_id,
            verification_notes=verification_notes,
        )
        logger.info("Prescription #%s verified for patient #%s", prescription_id, patient_id)
        return {
            "ok": True,
            "prescription_id": prescription_id,
            "status": "verified",
            "verified_medicine_ids": verified_ids,
        }
