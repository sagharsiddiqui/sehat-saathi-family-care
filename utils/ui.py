"""Shared Streamlit UI styling, session management, and coordinator singleton."""

from __future__ import annotations

import html
from typing import Any, Dict, Optional

import streamlit as st

from agents.coordinator import MainCoordinator
from database.db import DatabaseManager
from database.seed_data import seed_demo_data
from utils.helpers import (
    MEDICAL_DISCLAIMER,
    MEDICAL_DISCLAIMER_UR,
    STATUS_LABELS,
    format_urdu_bidi_html,
)

_CUSTOM_CSS = """
<style>
    .main .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1180px;
    }
    .hero-card {
        background: linear-gradient(135deg, #0f766e 0%, #0369a1 100%);
        color: #ffffff;
        padding: 1.6rem 1.8rem;
        border-radius: 14px;
        margin-bottom: 1.25rem;
        box-shadow: 0 6px 20px rgba(15, 118, 110, 0.16);
    }
    .hero-card h1, .hero-card h2, .hero-card p {
        color: #ffffff !important;
        margin: 0;
    }
    .urdu-text {
        direction: rtl;
        text-align: right;
        unicode-bidi: plaintext;
        font-family: "Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Segoe UI", Tahoma, sans-serif;
        font-size: 1.12rem;
        line-height: 2.05;
    }
    @media (max-width: 768px) {
        .hero-card { padding: 1.1rem 1.2rem; }
        .stat-value { font-size: 1.35rem; }
        .urdu-text { font-size: 1.02rem; }
    }
    .stat-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-left: 5px solid #0f766e;
        border-radius: 10px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.7rem;
        min-height: 118px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }
    .stat-label {
        font-size: 0.85rem;
        color: #475569;
        margin-bottom: 0.15rem;
    }
    .stat-value {
        font-size: 1.6rem;
        font-weight: 700;
        color: #0f172a;
    }
    .med-card {
        background: #f8fafc;
        border: 1px solid #cbd5e1;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin-bottom: 0.75rem;
    }
    .status-pill {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .disclaimer-box {
        background: #fefce8;
        border: 1px solid #fde047;
        border-radius: 8px;
        padding: 0.75rem 1rem;
        font-size: 0.85rem;
        color: #713f12;
        margin-top: 1.2rem;
    }
</style>
"""


@st.cache_resource
def get_coordinator() -> MainCoordinator:
    """Return a singleton MainCoordinator with seeded demo DB and scheduler."""
    db = DatabaseManager()
    seed_demo_data(db)
    coordinator = MainCoordinator(db=db)
    coordinator.start_background_scheduler()
    return coordinator


def apply_theme() -> None:
    """Inject consistent healthcare-friendly CSS styling."""
    st.markdown(_CUSTOM_CSS, unsafe_allow_html=True)


def get_current_user() -> Optional[Dict[str, Any]]:
    """Return the authenticated user dict from session_state, if logged in."""
    return st.session_state.get("user")


def set_current_user(user: Dict[str, Any]) -> None:
    """Store authenticated user dict (without password hash) in session_state."""
    safe_user = {k: v for k, v in user.items() if k != "password_hash"}
    st.session_state["user"] = safe_user


def logout_user() -> None:
    """Clear authenticated session state."""
    for key in ["user", "voice_history", "pending_rx_id"]:
        st.session_state.pop(key, None)


def render_sidebar() -> Optional[Dict[str, Any]]:
    """Render sidebar user status, quick role badge, and logout button."""
    user = get_current_user()
    with st.sidebar:
        st.markdown("### Sehat Saathi AI")
        st.markdown(
            "<div class='urdu-text' style='font-size:1rem;color:#0f766e;'>صحت ساتھی اے آئی</div>",
            unsafe_allow_html=True,
        )
        st.divider()
        if user:
            role_label = "Patient" if user["role"] == "patient" else "Family / Caregiver"
            st.success(f"**{user['full_name']}**\n\nRole: `{role_label}`")
            st.caption(f"Language: `{user.get('preferred_language', 'ur').upper()}`")
            if st.button("Sign Out", width="stretch", key="sidebar_logout"):
                logout_user()
                st.rerun()
        else:
            st.info("Not signed in yet. Open **1 Login** to sign in or register.")
        st.divider()
        st.caption(
            "Assistance & monitoring only — NOT a doctor replacement. "
            "Always verify prescriptions with a healthcare professional."
        )
    return user


def require_login(allowed_roles: Optional[list[str]] = None) -> Dict[str, Any]:
    """Stop page execution with a friendly message if user is unauthenticated or unauthorized."""
    user = get_current_user()
    if not user:
        st.warning("Please sign in from the **1 Login** page to access this feature.")
        st.page_link("pages/1_Login.py", label="Go to Login / Registration", icon="🔐")
        st.stop()
    if allowed_roles and user.get("role") not in allowed_roles:
        st.error(
            f"Access restricted: this page is available to {', '.join(allowed_roles)} accounts only."
        )
        if user.get("role") == "patient":
            st.page_link("pages/2_Patient_Dashboard.py", label="Return to Patient Dashboard", icon="🏠")
        else:
            st.page_link("pages/6_Family_Dashboard.py", label="Return to Family Dashboard", icon="👨‍👩‍👧")
        st.stop()
    return user


def render_urdu_block(text: str, font_size: str = "1.05rem", color: str = "") -> None:
    """Safely render RTL Urdu text with HTML escaping and LTR isolation for medicine names."""
    style = f"font-size:{font_size};"
    if color:
        style += f"color:{color};"
    st.markdown(
        f"<div class='urdu-text' style='{style}'>{format_urdu_bidi_html(text)}</div>",
        unsafe_allow_html=True,
    )


def render_status_pill(status: str) -> str:
    """Return HTML pill badge for taken/skipped/unconfirmed status."""
    meta = STATUS_LABELS.get(status, STATUS_LABELS["unconfirmed"])
    return (
        f"<span class='status-pill' style='background:{meta['bg']};color:{meta['color']};'>"
        f"{meta['en']} · {meta['ur']}</span>"
    )


def render_stat_card(label: str, value: Any, border_color: str = "#0f766e") -> None:
    safe_label = html.escape(str(label))
    safe_value = html.escape(str(value))
    st.markdown(
        f"""
        <div class='stat-card' style='border-left-color:{border_color};'>
            <div class='stat-label'>{safe_label}</div>
            <div class='stat-value'>{safe_value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_disclaimer_footer() -> None:
    """Display mandatory bilingual medical safety disclaimer."""
    st.markdown(
        f"""
        <div class='disclaimer-box'>
            <strong>Medical Safety Notice:</strong> {MEDICAL_DISCLAIMER}<br/>
            <span class='urdu-text' style='font-size:0.95rem;'>{MEDICAL_DISCLAIMER_UR}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
