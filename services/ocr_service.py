"""Prescription OCR via Groq vision (qwen/qwen3.8-27b).

Replaces Tesseract, which is unavailable on Streamlit Community Cloud.
Returns a verbatim transcription; downstream PrescriptionAgent structures
medicines ONLY from that text and human verification stays mandatory.
"""
from __future__ import annotations
import base64, io, json, re, time
from pathlib import Path
from typing import Any, Dict, Optional
from PIL import Image, ImageOps
from utils.helpers import get_env
from utils.logger import get_logger
logger = get_logger("services.ocr")
try:
    import requests
except Exception:
    requests = None

class OCRService:
    """Groq-vision transcription with same interface as old Tesseract service."""
    def __init__(self, tesseract_cmd: Optional[str] = None) -> None:
        # tesseract_cmd kept only for backward-compatible construction.
        self.engine = "groq_vision"
        self.model = get_env("GROQ_VISION_MODEL", "qwen/qwen3.8-27b") or "qwen/qwen3.8-27b"
        self.min_confidence = float(get_env("OCR_MIN_CONFIDENCE", "60") or 60)
    @property
    def api_key(self) -> str:
        return get_env("GROQ_API_KEY")
    def is_available(self) -> bool:
        return bool(requests is not None and self.api_key)
    @staticmethod
    def preprocess_image(image_path):
        img = Image.open(image_path)
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA"); bg.paste(rgba, mask=rgba.split()[-1]); img = bg
        else:
            img = img.convert("RGB")
        if max(img.size) > 1400:
            img.thumbnail((1400, 1400))
        return img
    def _vision_call(self, b64: str) -> str:
        prompt = ("Transcribe this prescription image VERBATIM, line by line, exactly as written. "
                  "Copy every handwritten and printed word you can actually read, including Urdu script. "
                  "For any word you cannot read clearly write [unclear]. Do NOT guess medicine names. "
                  "Do NOT add anything not visible. Pakistani abbreviations (AC, DC, OD, BD, TD, QD, SOS, "
                  "1+1 patterns) must be copied exactly as written. "
                  'Return ONLY JSON: {"lines":[str],"patient_name_as_written":str}')
        last = None
        for attempt in range(3):
            r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "temperature": 0,
                      "messages": [{"role": "user", "content": [
                          {"type": "text", "text": prompt},
                          {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]},
                timeout=90)
            if r.status_code < 400:
                return r.json()["choices"][0]["message"]["content"]
            last = RuntimeError(f"Groq HTTP {r.status_code}: {r.text[:200]}")
            if r.status_code in (429, 503) and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            raise last
        raise last
    def extract_text(self, image_path) -> Dict[str, Any]:
        path = Path(image_path)
        base = {"ok": False, "text": "", "confidence": 0.0, "low_confidence_words": [],
                "engine": f"groq_vision:{self.model}", "warning": "", "error": None}
        if not path.exists():
            return {**base, "engine": "none", "error": f"Image file not found: {path.name}"}
        if not self.is_available():
            return {**base, "engine": "unavailable",
                    "warning": ("Groq vision OCR needs GROQ_API_KEY (Streamlit Secrets / environment). "
                                "Enter/paste the prescription text manually below instead."),
                    "error": "GROQ_API_KEY not configured"}
        try:
            img = self.preprocess_image(path)
            if min(img.size) < 200:
                return {**base, "warning": "Image is too small to read medicine names. Upload a larger, clear photo.",
                        "error": "Image too small"}
            buf = io.BytesIO(); img.save(buf, "JPEG", quality=90)
            content = self._vision_call(base64.b64encode(buf.getvalue()).decode())
            m = re.search(r"\{.*\}", content, re.S)
            data = json.loads(m.group(0)) if m else {"lines": [content]}
            lines = [str(x).strip() for x in data.get("lines", []) if str(x).strip()]
            text = "\n".join(lines).strip()
            unclear = text.lower().count("[unclear]")
            confidence = 0.0 if not text else (70.0 if unclear else 85.0)
            warning = ""
            if not text:
                warning = "Groq vision could not read clear text. Enter details manually and verify with a pharmacist/doctor."
            elif unclear:
                warning = f"{unclear} word(s) unclear in handwriting — careful manual verification required."
            return {**base, "ok": bool(text), "text": text, "confidence": confidence,
                    "low_confidence_words": ["[unclear]"] * min(unclear, 25),
                    "warning": warning, "error": None if text else "No readable text detected."}
        except Exception as exc:
            logger.exception("Groq vision OCR failed for %s", path.name)
            return {**base, "warning": "Groq vision OCR failed. You can enter the details manually.",
                    "error": str(exc)}
