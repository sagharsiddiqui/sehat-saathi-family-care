# Database Design — Sehat Saathi AI

Engine: **SQLite** with `PRAGMA foreign_keys = ON;`, parameterized SQL queries, and explicit indexes (`database/schema.sql`).

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ family_members : "authorizes (patient_id)"
    users ||--o{ prescriptions : "uploads"
    users ||--o{ medicines : "owns"
    prescriptions ||--o{ medicines : "contains"
    medicines ||--o{ schedules : "scheduled_as"
    schedules ||--o{ confirmations : "tracked_by"
    users ||--o{ alerts : "receives/owns"
    family_members ||--o{ alerts : "notified_via"
    users ||--o{ reports : "generates"
```

## Core Tables (8)

1. **`users`** — Patient and family caregiver accounts, bcrypt/PBKDF2 password hashes, role (`patient` | `family`), language (`ur` | `roman` | `en`), default grace period (5–240 min), notification toggles.
2. **`family_members`** — Explicit patient-to-caregiver links with granular permissions (`can_view_schedule`, `can_view_reports`, `receive_alerts`) and `authorization_status` (`active` | `revoked` | `pending`).
3. **`prescriptions`** — Uploaded prescription image metadata, raw OCR text, OCR engine/confidence, and mandatory verification gate (`pending_verification` | `verified` | `rejected`).
4. **`medicines`** — Extracted or manually added medicines with dosage, frequency, timing notes, English/Urdu/Roman Urdu instructions, confidence score, `needs_review`, and `is_verified` flags.
5. **`schedules`** — Recurring reminder times (`HH:MM`, `days_of_week`), localized Urdu/Roman Urdu reminder messages, and grace period. Enforces verification gate before creation.
6. **`confirmations`** — Daily per-schedule status snapshots (`taken` | `skipped` | `unconfirmed`), confirmation method (`manual` | `voice` | `family_note` | `system`), voice transcript, and timestamps. Unique on `(schedule_id, scheduled_date)`.
7. **`alerts`** — Unconfirmed dose alerts, safety warnings, delivery channels (`in_app` | `email` | `both`), delivery status (`pending` | `sent` | `failed` | `logged_only`), and read flag.
8. **`reports`** — Saved daily and weekly adherence snapshots (`total_doses`, `taken_count`, `skipped_count`, `unconfirmed_count`, `adherence_rate`, `summary_text`).
