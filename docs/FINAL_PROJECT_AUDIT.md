# Final Project Audit — Sehat Saathi AI

**Audit Date:** 2026-12-20  
**Project Path:** `C:\Users\dell\Downloads\sehat-saathi-ai`  
**Backup Verified:** `C:\Users\dell\Downloads\Sehat_Saathi_AI_Backup.zip` (`107,883` bytes, `52` entries, `zipfile.testzip()` = `None`)

---

## 1. Completed Features

### Core Architecture & Database
- **Main Coordinator** (`agents/coordinator.py`) routing all 7 independent agents with unified error handling and deterministic Python logic.
- **SQLite Database** (`database/schema.sql`, `database/db.py`, `database/seed_data.py`) with all **8 core tables**:
  `users`, `family_members`, `prescriptions`, `medicines`, `schedules`, `confirmations`, `alerts`, `reports`.
  - `PRAGMA foreign_key_check`: `[]` (no violations)
  - `PRAGMA integrity_check`: `[('ok',)]`
  - Synthetic demo data only (`patient@example.com`, `family@example.com`; password `DemoUser123`).

### Seven AI Agents
1. **Prescription Processing Agent** (`agents/prescription_agent.py`): Extracts candidate medicines from OCR/pasted text without inventing missing dosages/frequencies; flags uncertain fields; enforces `pending_verification` status.
2. **Urdu Translation Agent** (`agents/translation_agent.py`): Translates verified instructions into simple Urdu and Roman Urdu, enforcing verbatim preservation of exact medicine names and dosages (deterministic fallback if LLM drops either).
3. **Medicine Reminder Agent** (`agents/reminder_agent.py`): Enforces verification safety gate at both agent and DB layers; tracks `taken`, `skipped`, and `unconfirmed`; supports pause/resume/delete and APScheduler registration.
4. **Patient Voice Assistant Agent** (`agents/voice_assistant_agent.py`): Understands Urdu/Roman Urdu phrases (`Dawa le li`, `Abhi nahi li`, `Dawa ka time kya hai?`, `Meri agli dawa kab hai?`); refuses to auto-mark taken if confidence `< 0.60`; offers manual text fallback.
5. **Medicine Safety Agent** (`agents/medicine_safety_agent.py`): Local normalized duplicate detection + `openFDA` drug label lookup; never fabricates interactions and explicitly reports when information could not be verified.
6. **Family Alert Agent** (`agents/family_alert_agent.py`): Privacy-controlled caregiver access (`can_view_schedule`, `can_view_reports`, `receive_alerts`), respects `in_app_notifications` and `email_notifications`, deduplicates alerts, and always labels missing confirmations as **UNCONFIRMED** (not proof a dose was missed).
7. **Health Monitoring Agent** (`agents/health_monitoring_agent.py`): Daily and 7-day weekly adherence summaries, Plotly charts, saved DB snapshots, and UTF-8 CSV exports.

### Streamlit Frontend (8 Pages + Home)
- `app.py` (Home, navigation, 7 agent cards, live system status)
- `pages/1_Login.py` (Patient & Family login/registration, bcrypt hashing, role-based redirects)
- `pages/2_Patient_Dashboard.py` (Metrics, upcoming dose, today's schedule, Taken/Skip/Listen, alerts)
- `pages/3_Upload_Prescription.py` (Upload validation, preview, manual text fallback, editing, mandatory verification checkbox, reject pending Rx)
- `pages/4_Medicine_Schedule.py` (Today's doses, pause/resume/remove recurring schedules, verified medicines expander, create reminder, add verified medicine, Agent 5 safety check)
- `pages/5_Voice_Assistant.py` (Mic/WAV input, quick phrases, text fallback, Urdu/Roman Urdu responses, live gTTS MP3 audio player, confirmation guard buttons, clear history)
- `pages/6_Family_Dashboard.py` (Authorized patient selector, privacy-gated schedule & counts, UNCONFIRMED notice, alert history, mark read, link to reports)
- `pages/7_Health_Reports.py` (Weekly & daily metrics, Plotly stacked bar & line charts, date-range validation, history table, CSV download, saved snapshots)
- `pages/8_Settings.py` (Preferences, grace period, notification toggles, family access grant/revoke/delete, password change, diagnostics)

---

## 2. Bugs Found & Fixed During Audit

1. **Voice Assistant schedule target bug** (`agents/voice_assistant_agent.py`): Fixed missing `'schedule_id'` key mapping when `_resolve_target_schedule()` returned a row from `DatabaseManager.get_schedule_by_id()`.
2. **Urdu bidi & XSS safety** (`utils/helpers.py`, `utils/ui.py`, pages): Implemented `format_urdu_bidi_html()` and `render_urdu_block()` to HTML-escape dynamic text, isolate LTR medicine names/dosages (`<bdi dir="ltr">`) inside RTL Urdu sentences, and preserve newlines as `<br/>`.
3. **HTML escaping on dashboards** (`utils/ui.py`, `pages/2_Patient_Dashboard.py`, `pages/3_Upload_Prescription.py`): Escaped user-supplied strings rendered via HTML containers (`render_stat_card`, welcome header, verification cards).
4. **Notification preference enforcement & privacy leak guard** (`agents/family_alert_agent.py`):
   - `check_and_send_overdue_alerts()` now honors both `in_app_notifications` and `email_notifications` user preferences.
   - `get_family_patient_overview()` returns `today_counts = None` (hidden in UI) when `can_view_schedule` is disabled.
5. **SMTP SSL port 465 support** (`services/notification_service.py`): Added automatic `smtplib.SMTP_SSL` handling when `SMTP_PORT=465` and `SMTP_USE_TLS=false` alongside standard STARTTLS on port `587`.
6. **Upload path & date validation** (`pages/3_Upload_Prescription.py`): Added `is_safe_path()` check and `validate_date_iso()` validation plus ability to reject a pending prescription and see exact missing fields.
7. **Schedule management completeness** (`pages/4_Medicine_Schedule.py`): Added Pause/Resume toggle, Verified Medicines Urdu instruction expander, Listen button, and duplicate check after adding a medicine manually.
8. **Voice Assistant UX** (`pages/5_Voice_Assistant.py`): Added `st.rerun()` after confirming taken, Skip/Keep-Unconfirmed buttons, Clear History button, and preserved newlines for Roman Urdu bullet lists.
9. **Health Reports validation** (`pages/7_Health_Reports.py`): Added `From Date <= To Date` validation and `.fillna("—")` for clean tables.
10. **Family Access deletion & diagnostics** (`pages/8_Settings.py`): Added Delete button for revoked family links and live service metrics in System Diagnostics.
11. **Streamlit 1.54 deprecation cleanup** (`utils/ui.py`, `pages/1_Login.py`–`pages/8_Settings.py`): Replaced all `use_container_width=True` calls with `width="stretch"` and removed unused `get_current_user` import in `pages/1_Login.py`.
12. **UI wrapping & card alignment** (`utils/ui.py`, `pages/2_Patient_Dashboard.py`, `pages/4_Medicine_Schedule.py`): Moved dose action buttons (`Taken`, `Skip`, `Reset`, `Listen`) to full-width horizontal rows to eliminate mid-word/vertical button wrapping, and increased `.stat-card` `min-height` to `118px` for equal heights across wrapped 2-line Urdu labels.
13. **pytest configuration** (`pytest.ini`): Added `pythonpath = .` and `testpaths = tests` so `pytest -v` runs directly from the repo root.

---

## 3. Automated Test Results

### Dependencies Installed / Verified
- `pytest 9.2.0`
- `APScheduler 3.11.3`
- `gTTS 2.5.4`
- `SpeechRecognition 3.18.0` (with `standard-aifc 3.13.0`, `audioop-lts 0.3.1`)
- Already present: `streamlit 1.54.0`, `pandas`, `plotly`, `Pillow`, `bcrypt`, `requests`, `groq`, `pytesseract`, `python-dotenv`

### Test Run (`pytest -v`)
- **Result:** `28 passed, 1 warning in 44.81s` (exit code `0`)
- **Warning:** Upstream `SpeechRecognition` `DeprecationWarning` about `aifc` on Python 3.13 (mitigated by `standard-aifc`).
- **Suites covered:**
  - `tests/test_integration.py` (2 tests): E2E patient-to-family coordinator flow, password hashing roundtrip
  - `tests/test_notifications.py` (7 tests): overdue UNCONFIRMED alert deduplication, privacy/revocation blocking, hidden schedule `None` counts, disabled notification suppression, revoke+delete, mocked SMTP TLS, mocked `SMTP_SSL` port 465
  - `tests/test_prescription.py` (4 tests): uncertain field flagging, mandatory verification gate, invalid upload rejection, ISO date validation
  - `tests/test_reminders.py` (4 tests): unverified schedule blocking, create/confirm statuses, pause/resume, invalid time rejection
  - `tests/test_safety.py` (3 tests): duplicate detection, unavailable source non-fabrication, explicit label interaction reporting
  - `tests/test_translation.py` (4 tests): deterministic name/dosage preservation, HTML escape + bidi `<bdi>` + newline `<br/>`, LLM drop-dosage rejection, Urdu reminder wording
  - `tests/test_voice.py` (4 tests): high/low-confidence voice guards, Roman Urdu/Urdu intents, STT failure manual fallback

---

## 4. Browser Testing Results (`http://localhost:8501`)

Tested live against the running Streamlit app (`streamlit run app.py --server.headless true --server.port 8501`) using the browser subagent at desktop viewport (`1280x900`). **No demo records were mutated.**

| Page / Flow | Result | Notes |
|---|---|---|
| Home (`app.py`) | **PASS** | Hero card, Urdu RTL subtitle, 8 links, 7 agent cards, Scheduler=`Apscheduler`, zero tracebacks |
| `1_Login.py` (Patient) | **PASS** | Signed in as `patient@example.com` and redirected cleanly to `/Patient_Dashboard` |
| `2_Patient_Dashboard.py` | **PASS** | Welcome, stats, Urdu/Roman Urdu bidi order intact, `Taken`/`Skip`/`Listen` on single horizontal line (`104x40px`) after layout fix; zero tracebacks |
| `3_Upload_Prescription.py` | **PASS** | Upload preview, doctor/date/text fallback, Tesseract warning, pending review section, history |
| `4_Medicine_Schedule.py` | **PASS** | All 4 tabs loaded cleanly; `Taken`/`Skip`/`Reset`/`Listen` on single horizontal row (`~86.6x40px`) after layout fix |
| `5_Voice_Assistant.py` | **PASS** | Quick phrase `"Dawa ka time kya hai?"` returned separate Urdu RTL bullet lines + live 18-second `gTTS` MP3 player; zero tracebacks |
| `7_Health_Reports.py` (Patient) | **PASS** | Weekly metrics (`66.67%`), both Plotly charts, Daily Report, History & CSV Export loaded cleanly |
| `8_Settings.py` | **PASS** | All 4 tabs rendered cleanly |
| Sidebar Sign Out | **PASS** | Cleared session and gated protected pages |
| `1_Login.py` (Family) & `6_Family_Dashboard.py` | **PASS** | Authorized patient displayed, UNCONFIRMED notice, stats, schedule status, alerts, zero tracebacks |
| `7_Health_Reports.py` (Family) | **PASS** | Loaded authorized patient's adherence report cleanly |

**Post-browser micro-tweaks (not re-opened in browser after edit):**
- Increased `.stat-card` `min-height` from `96px` to `118px` in `utils/ui.py` so single-line Urdu labels match wrapped two-line labels in height.
- Added `white-space: pre-line;` HTML-escaped rendering for `response_roman` in `pages/5_Voice_Assistant.py` so Roman Urdu bullet lists render on separate lines.

**Minor non-blocking observations:**
- Narrow viewport (`653x579`): Streamlit's default expanded sidebar overlaps content until collapsed.
- One benign `net::ERR_ABORTED` media fetch when navigating away while the gTTS `<audio>` element is active.
- Transient hydration skeleton briefly visible right after client-side page navigation to `/Login`.
- Standard Streamlit subpage `/Login/_stcore/health` 404 in browser devtools (harmless).

---

## 5. External Services Requiring User Setup / Credentials

| Service | Current Local Status | What Is Needed |
|---|---|---|
| **Tesseract OCR** | Not installed (`ocr_available: False`) | Install UB Mannheim Tesseract OCR on Windows and set `TESSERACT_CMD` in `.env` (fallback: manual text paste) |
| **Groq API (LLM & Whisper)** | Not configured (`groq_configured: False`) | Create free-tier key at `https://console.groq.com`, copy `.env.example` → `.env`, set `GROQ_API_KEY` |
| **Gmail SMTP Email** | Not configured (`smtp_enabled: False`) | Enable 2FA, create 16-char App Password, set `SMTP_*` in `.env` (full guide added to `README.md`) |
| **openFDA API** | Enabled (`openfda_enabled: True`) | Works online without key (240 req/min, 1,000 req/day); optional free key for 120,000 req/day |
| **gTTS (Urdu TTS)** | Installed & **verified live** in browser | Requires internet access at playback time |
| **SpeechRecognition** | Installed (`google_free` mode) | Requires internet access and clear WAV audio; unofficial free endpoint not guaranteed for production |
| **APScheduler** | Installed & **running** in Streamlit process | Runs while server stays alive; stops if app sleeps/exits |

---

## 6. Incomplete / Deferred Items (Known Limitations)

- **Shared `alerts.is_read` flag:** Read status is stored per alert record rather than per individual caregiver account.
- **No live real-world SMTP or Groq API calls executed:** Intentionally skipped because no `.env` / real credentials exist in the workspace (verified safely with mocks).
- **No real microphone capture or live Tesseract OCR image test:** Browser automation tested the quick-phrase + gTTS playback flow; Tesseract binary is not installed locally.
- **Virtual environment conflict warning:** Installing `gTTS 2.5.4` downgraded global `click` to `8.1.8`, which emits a resolver note against globally installed `huggingface-hub 1.26.0`. Using a dedicated `.venv` isolates all dependencies cleanly.

---

## 7. Production Deployment Requirements

Streamlit Community Cloud is suitable **only for demos/testing** (apps sleep when idle and reset ephemeral storage). For real-life medication reminders, production requires:
1. An **always-on backend worker** (Docker/VM/systemd) running persistent scheduling (APScheduler with a persistent jobstore or Celery + Redis).
2. A managed persistent database (**PostgreSQL** with automated encrypted backups and migrations).
3. Transactional email/SMS gateway (e.g., Amazon SES, Resend, Brevo, or Twilio) with SPF/DKIM/DMARC.
4. HTTPS/TLS termination, CSRF/rate-limiting, audit logging, uptime monitoring/alerting, and formal healthcare privacy/compliance review before storing any real patient data.
