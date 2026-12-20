"""Page 3: Prescription Upload, OCR Extraction, and Mandatory Human Verification."""

from __future__ import annotations

import html

import streamlit as st

from utils.helpers import get_upload_dir
from utils.security import generate_safe_filename, is_safe_path
from utils.ui import (
    apply_theme,
    get_coordinator,
    render_disclaimer_footer,
    render_sidebar,
    render_urdu_block,
    require_login,
)
from utils.validators import (
    ALLOWED_IMAGE_EXTENSIONS,
    validate_date_iso,
    validate_uploaded_image,
)

st.set_page_config(page_title="Upload Prescription - Sehat Saathi AI", page_icon="📄", layout="wide")
apply_theme()
coordinator = get_coordinator()
render_sidebar()
user = require_login(allowed_roles=["patient"])
patient_id = user["id"]

st.markdown(
    """
    <div class="hero-card">
        <h2>📄 Prescription Upload &amp; Verification</h2>
        <p class="urdu-text" style="font-size:1.05rem;">نسخہ اپ لوڈ کریں، معلومات چیک کریں اور تصدیق کریں</p>
    </div>
    """,
    unsafe_allow_html=True,
)

st.info(
    "**Safety Policy:** Extracted medicine names, dosages, and frequencies are marked for review "
    "and will **never** activate reminders until you verify and confirm them (and consult a "
    "pharmacist or doctor whenever anything is unclear)."
)

if not coordinator.ocr.is_available():
    st.warning(
        "Groq vision OCR is not configured (add GROQ_API_KEY in Streamlit Secrets). You can still upload a prescription image "
        "and paste or type the prescription lines manually below to use structured extraction and verification."
    )

col_upload, col_text = st.columns([1, 1])
with col_upload:
    uploaded_file = st.file_uploader(
        "Upload Prescription Image (PNG, JPG, JPEG, WebP, BMP - max 10 MB)",
        type=["png", "jpg", "jpeg", "webp", "bmp"],
    )
    if uploaded_file is not None:
        st.image(uploaded_file, caption="Uploaded Prescription Preview", width="stretch")

with col_text:
    doctor_name = st.text_input("Doctor Name (optional)", placeholder="Dr. ...")
    rx_date = st.text_input("Prescription Date (optional, YYYY-MM-DD)", placeholder="2026-12-19")
    if st.button("🧪 Load Sample Prescription (Demo)", width="stretch"):
        st.session_state["manual_rx_text"] = (
            "Demo sample prescription (not a real prescription)\n"
            "1. Metformin 500 mg - Twice daily after meal\n"
            "2. Amlodipine 5 mg - Once daily morning\n"
            "3. Cetirizine 10 mg - Once at night"
        )
        st.rerun()
    manual_raw_text = st.text_area(
        "Optional: Paste/Type Prescription Text (fallback if OCR unavailable or unclear)",
        height=170,
        key="manual_rx_text",
        placeholder="Example:\n1. Metformin 500 mg - Twice daily after meal\n2. Amlodipine 5 mg - Once daily morning",
    )
    st.caption("No image? Typed/pasted text alone also works — just press Extract below.")

if st.button("Extract Candidate Medicines", type="primary", width="stretch"):
    if uploaded_file is None and not manual_raw_text.strip():
        st.error("Please upload a prescription image, paste/type the prescription text, or load the sample prescription first.")
    else:
        ok_date, date_or_err = (True, "") if not rx_date.strip() else validate_date_iso(rx_date)
        safe_name, save_path, file_err = "manual_text_entry", "", ""
        if uploaded_file is not None:
            content = uploaded_file.getvalue()
            ok_file, file_err = validate_uploaded_image(uploaded_file.name, content)
            if ok_file:
                upload_dir = get_upload_dir()
                safe_name = generate_safe_filename(uploaded_file.name, ALLOWED_IMAGE_EXTENSIONS)
                save_path = upload_dir / safe_name
                if not is_safe_path(upload_dir, save_path):
                    st.error("Invalid upload path detected.")
                    st.stop()
                save_path.write_bytes(content)
            elif manual_raw_text.strip():
                # Bad image but typed text exists: fall back to text, warn only.
                st.warning(f"Image ignored ({file_err}). Using typed prescription text instead.")
                safe_name, save_path, file_err = "manual_text_entry", "", ""
        if file_err:
            st.error(file_err)
        elif not ok_date:
            st.error(date_or_err)
        else:

            with st.spinner("Processing prescription with Agent 1..."):
                result = coordinator.handle_request(
                    "process_prescription",
                    {
                        "patient_id": patient_id,
                        "image_filename": safe_name,
                        "image_path": str(save_path),
                        "manual_raw_text": manual_raw_text,
                        "doctor_name": doctor_name,
                        "prescription_date": date_or_err,
                    },
                )

            if result["ok"]:
                st.session_state["pending_rx_id"] = result["prescription_id"]
                st.success(
                    f"Saved prescription **#{result['prescription_id']}** as `pending_verification` "
                    f"(OCR engine: `{result['ocr_engine']}`, confidence: `{result['ocr_confidence']}%`)."
                )
                for w in result.get("warnings", []):
                    st.warning(w)
            else:
                st.error(result.get("error", "Prescription processing failed."))

st.divider()
st.subheader("Pending Prescriptions — Manual Review & Verification")

prescriptions = coordinator.db.get_prescriptions_for_patient(patient_id)
pending_list = [rx for rx in prescriptions if rx["status"] == "pending_verification"]

if not pending_list:
    st.info("No prescriptions currently awaiting verification.")
else:
    rx_options = {
        rx["id"]: f"Rx #{rx['id']} — {rx['image_filename']} (Conf: {rx['ocr_confidence']}%)"
        for rx in pending_list
    }
    default_rx = st.session_state.get("pending_rx_id")
    default_index = list(rx_options.keys()).index(default_rx) if default_rx in rx_options else 0
    selected_rx_id = st.selectbox(
        "Select Prescription to Verify",
        options=list(rx_options.keys()),
        index=default_index,
        format_func=lambda k: rx_options[k],
    )
    selected_rx = coordinator.db.get_prescription_by_id(selected_rx_id, patient_id=patient_id)
    if selected_rx:
        with st.expander("View Raw OCR / Input Text"):
            st.text(selected_rx.get("raw_ocr_text") or "(No text extracted)")

        meds = coordinator.db.get_medicines_for_prescription(selected_rx_id)
        num_extra = st.number_input("Add blank medicine rows manually", min_value=0, max_value=5, value=1 if not meds else 0)

        st.caption("Edit every field carefully. Highlighted warnings indicate uncertain or missing values.")
        edited_rows = []
        with st.form(f"verify_rx_form_{selected_rx_id}"):
            total_items = len(meds) + int(num_extra)
            for idx in range(total_items):
                existing = meds[idx] if idx < len(meds) else None
                header = f"Medicine #{idx + 1}"
                if existing and existing.get("needs_review"):
                    missing_fields = [
                        lbl
                        for lbl, val in [
                            ("dosage", existing.get("dosage")),
                            ("frequency", existing.get("frequency")),
                            ("timing", existing.get("timing_notes")),
                        ]
                        if not str(val or "").strip()
                    ]
                    if missing_fields:
                        header += f" ⚠️ NEEDS REVIEW (missing: {', '.join(missing_fields)})"
                    else:
                        header += " ⚠️ NEEDS REVIEW (low OCR confidence)"
                with st.container(border=True):
                    st.markdown(f"**{header}**" + (f" (Confidence: {existing['confidence']}%)" if existing else " (Manual Entry)"))
                    c1, c2, c3, c4 = st.columns([2, 1.5, 1.5, 2])
                    name_val = c1.text_input("Medicine Name *", value=(existing["name"] if existing else ""), key=f"rx_{selected_rx_id}_name_{idx}")
                    dosage_val = c2.text_input("Dosage / Strength *", value=(existing["dosage"] if existing else ""), placeholder="e.g. 500 mg", key=f"rx_{selected_rx_id}_dose_{idx}")
                    freq_val = c3.text_input("Frequency *", value=(existing["frequency"] if existing else ""), placeholder="e.g. Twice daily", key=f"rx_{selected_rx_id}_freq_{idx}")
                    timing_val = c4.text_input("Timing Notes", value=(existing["timing_notes"] if existing else ""), placeholder="e.g. After meal", key=f"rx_{selected_rx_id}_time_{idx}")
                    if name_val.strip():
                        edited_rows.append(
                            {
                                "id": existing["id"] if existing else None,
                                "name": name_val.strip(),
                                "dosage": dosage_val.strip(),
                                "frequency": freq_val.strip(),
                                "timing_notes": timing_val.strip(),
                            }
                        )

            verification_notes = st.text_input("Verification Notes (optional)", placeholder="Checked against printed prescription")
            human_confirmed = st.checkbox(
                "I have carefully checked these medicine names, dosages, and instructions against my prescription "
                "(and consulted a pharmacist/doctor if any field was unclear)."
            )
            submit_verify = st.form_submit_button("Verify, Translate to Urdu & Run Safety Check", type="primary", width="stretch")

            if submit_verify:
                if not human_confirmed:
                    st.error("Please tick the verification confirmation checkbox before proceeding.")
                elif not edited_rows:
                    st.error("Please enter at least one medicine to verify.")
                else:
                    with st.spinner("Verifying, translating to Urdu, and checking drug safety..."):
                        wf_res = coordinator.handle_request(
                            "verify_and_translate_prescription",
                            {
                                "prescription_id": selected_rx_id,
                                "patient_id": patient_id,
                                "verified_by_user_id": user["id"],
                                "edited_medicines": edited_rows,
                                "verification_notes": verification_notes,
                            },
                        )
                    if wf_res["ok"]:
                        st.session_state.pop("pending_rx_id", None)
                        st.success("Prescription verified! Urdu translations generated and safety check completed.")
                        for tr in wf_res.get("translations", []):
                            if tr.get("ok"):
                                st.markdown(
                                    f"<div class='med-card'><strong>{html.escape(tr['medicine_name'])} "
                                    f"{html.escape(tr['dosage'])}</strong>"
                                    f"<div style='color:#475569;font-size:0.9rem;'>{html.escape(tr['instructions_roman'])}</div></div>",
                                    unsafe_allow_html=True,
                                )
                                render_urdu_block(tr["instructions_ur"], font_size="1.05rem")
                        safety = wf_res.get("safety", {})
                        for dup in safety.get("duplicates", []):
                            st.warning(dup["warning"])
                        for inter in safety.get("potential_interactions", []):
                            st.error(inter["evidence_note"])
                        if safety.get("unverified_medicines"):
                            st.info(
                                "Safety information could not be automatically verified for: "
                                + ", ".join(safety["unverified_medicines"])
                                + ". Please check with a pharmacist or doctor."
                            )
                        st.page_link("pages/4_Medicine_Schedule.py", label="Create Reminder Schedules", icon="⏰")
                    else:
                        st.error(wf_res.get("error", "Verification failed."))
                        for d in wf_res.get("details", []):
                            st.error(d)

        if st.button("Reject / Dismiss This Pending Prescription", key=f"reject_rx_{selected_rx_id}"):
            coordinator.db.update_prescription_status(
                prescription_id=selected_rx_id,
                patient_id=patient_id,
                status="rejected",
                verified_by_user_id=user["id"],
                verification_notes="Rejected manually by patient during review.",
            )
            st.session_state.pop("pending_rx_id", None)
            st.warning(f"Prescription #{selected_rx_id} marked as rejected.")
            st.rerun()

with st.expander("Prescription History"):
    if prescriptions:
        for rx in prescriptions:
            st.write(f"• **Rx #{rx['id']}** — `{rx['status']}` | {rx['image_filename']} | Confidence: `{rx['ocr_confidence']}%`")
    else:
        st.caption("No prescriptions uploaded yet.")

render_disclaimer_footer()
