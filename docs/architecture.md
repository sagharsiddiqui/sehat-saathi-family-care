# System Architecture — Sehat Saathi AI

```mermaid
flowchart TD
    User["Patient / Authorized Family Member"] --> UI["Streamlit Frontend (app.py + 8 pages)"]
    UI --> Coord["Main Coordinator (agents/coordinator.py)"]

    Coord --> A1["1. Prescription Processing Agent"]
    Coord --> A2["2. Urdu Translation Agent"]
    Coord --> A3["3. Medicine Reminder Agent"]
    Coord --> A4["4. Patient Voice Assistant Agent"]
    Coord --> A5["5. Medicine Safety Agent"]
    Coord --> A6["6. Family Alert Agent"]
    Coord --> A7["7. Health Monitoring Agent"]

    A1 --> OCR["OCR Service (Tesseract)"]
    A1 --> Groq["Groq API Service (optional)"]
    A2 --> Groq
    A4 --> STT["Speech Service (SpeechRecognition / Whisper)"]
    A4 --> TTS["TTS Service (gTTS)"]
    A4 --> Groq
    A3 --> Sched["Scheduler Service (APScheduler)"]
    A5 --> MedDB["Medicine Info Service (openFDA)"]
    A6 --> Notif["Notification Service (In-App + SMTP)"]

    A1 & A3 & A5 & A6 & A7 --> DB["SQLite Database (database/db.py)"]
```

## Design Principles

1. **Deterministic Core:** Database CRUD, password hashing, validation, scheduling, duplicate checks, alert deduplication, and adherence math use ordinary Python logic rather than LLM calls.
2. **Graceful Degradation:** Every optional external service (`Groq`, `Tesseract`, `gTTS`, `SpeechRecognition`, `APScheduler`, `openFDA`, `SMTP`) checks availability and falls back cleanly without crashing.
3. **Human-in-the-Loop Safety Gates:**
   - Prescriptions stay `pending_verification` until reviewed and confirmed by a human.
   - Database constraints and agent checks both block scheduling unverified medicines.
   - Voice confirmations below confidence threshold `0.60` require explicit button confirmation.
   - Missing dose confirmations remain `UNCONFIRMED` and are never asserted as definitively missed.
   - Safety checks never fabricate interactions; unreachable/absent drug records explicitly report "could not be verified".
4. **Role-Based Privacy:** `family` accounts can only inspect patients who explicitly authorized their email, scoped by `can_view_schedule`, `can_view_reports`, and `receive_alerts`.
