# Project Workflow — Sehat Saathi AI

## 1. Prescription-to-Reminder Safety Workflow

```mermaid
flowchart LR
    A["Upload Image (PNG/JPG/WebP)"] --> B["Validate Magic Bytes & Size"]
    B --> C["Agent 1: OCR & Extraction"]
    C --> D["Save as pending_verification"]
    D --> E["Manual Review & Edit Uncertain Fields"]
    E --> F["Explicit Human Verification Checkbox"]
    F --> G["Agent 2: Urdu & Roman Urdu Translation"]
    G --> H["Agent 5: Duplicate & openFDA Safety Check"]
    H --> I["Agent 3: Activate Verified Reminder Schedule"]
```

## 2. Daily Voice & Reminder Confirmation Workflow

1. Scheduler/dashboard ensures today's `confirmations` rows exist as `unconfirmed`.
2. Patient receives simple Urdu reminder text (and optional gTTS audio playback).
3. Patient responds via microphone/WAV upload or manual text fallback (`Dawa le li`, `Abhi nahi li`, `Dawa ka time kya hai?`, `Meri agli dawa kab hai?`).
4. **Uncertainty Guard:** If STT fails or confidence `< 0.60`, Agent 4 refuses to auto-mark the dose as `taken` and prompts for explicit confirmation.
5. **Overdue Grace-Period Scan:** If a dose stays `unconfirmed` beyond its grace period, Agent 6 creates deduplicated alerts labelled **UNCONFIRMED** (never claiming proof the medicine was skipped) for authorized caregivers who have `receive_alerts = 1`.
6. **Adherence Reporting:** Agent 7 aggregates daily and 7-day trends, renders Plotly charts, saves snapshots, and provides CSV export.

## 3. Development Phases Completed

- **Phase 1:** Project structure, `.gitignore`, `.env.example`, `requirements.txt`, `uploads/.gitkeep`.
- **Phase 2:** SQLite schema (8 tables), parameterized CRUD (`database/db.py`), synthetic seed data (`database/seed_data.py`), security/validation/helper utilities.
- **Phase 3:** Full Streamlit frontend (`app.py`, `utils/ui.py`, and all 8 pages).
- **Phase 4:** All 7 modular AI agents (`agents/`).
- **Phase 5:** `MainCoordinator` (`agents/coordinator.py`) integrating all agents with unified error handling.
- **Phase 6:** Service integrations (Groq, Tesseract OCR, SpeechRecognition/Whisper, gTTS, APScheduler, SMTP/in-app notifications, openFDA).
- **Phase 7:** Automated unit & integration tests (`tests/`).
- **Phase 8:** Documentation (`README.md`, `docs/*.md`), deployment notes, and GitHub backup guide.
