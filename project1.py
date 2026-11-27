"""Personal Life Tracker - Streamlit edition.

Multi-user, per-user themes, task start/deadline alerts, proof photos.
Run with:  streamlit run project1.py
"""
import base64
import hashlib
import html
import json
import os
import re
import secrets
import uuid
from datetime import date, datetime, time as dtime, timedelta

import streamlit as st  # type: ignore[import-not-found]
import streamlit.components.v1 as components  # type: ignore[import-not-found]

try:
    from PIL import Image  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - Pillow is optional here; install it for proof-photo validation.
    Image = None

DATA_DIR, IMG_DIR, AUDIO_DIR = "data", "images", "audio"
USERS_FILE = os.path.join(DATA_DIR, "users.json")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(IMG_DIR, exist_ok=True)
os.makedirs(AUDIO_DIR, exist_ok=True)

PRESETS = {
    "Ocean": {"bg": "#F1F6FB", "card": "#FFFFFF", "text": "#0F2942", "primary": "#1E88E5"},
    "Forest": {"bg": "#F1F7F2", "card": "#FFFFFF", "text": "#163020", "primary": "#2E7D32"},
    "Sunset": {"bg": "#FFF6EE", "card": "#FFFFFF", "text": "#43230F", "primary": "#EF6C00"},
    "Rose": {"bg": "#FDF2F6", "card": "#FFFFFF", "text": "#451A2B", "primary": "#D81B60"},
    "Midnight": {"bg": "#0F121C", "card": "#181C2B", "text": "#E8ECF6", "primary": "#7C8CFF"},
    "Charcoal": {"bg": "#141618", "card": "#1F2225", "text": "#ECEFF1", "primary": "#26A69A"},
}
FONTS = {
    "Clean (Inter)": "Inter",
    "Friendly (Poppins)": "Poppins",
    "Elegant (Playfair Display)": "Playfair Display",
    "Code (JetBrains Mono)": "JetBrains Mono",
}
DEFAULT_SETTINGS = {
    **PRESETS["Ocean"],
    "preset": "Ocean",
    "font": "Inter",
    "sound": True,
    "notify": True,
    "radius": 12,
}
APPS = ["Instagram", "YouTube", "WhatsApp", "Chrome", "Other"]


# ---------------------------------------------------------------- storage
def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def data_path(user):
    return os.path.join(DATA_DIR, user, "tracker.json")


def load_data(user):
    d = read_json(data_path(user), {})
    for key in ("habits", "health", "skincare", "screen_time"):
        d.setdefault(key, [])
    d["settings"] = {**DEFAULT_SETTINGS, **d.get("settings", {})}
    return d


def save():
    write_json(data_path(st.session_state.user), st.session_state.data)


def upsert(d, key, record):
    """One record per day: replace today's record if it already exists."""
    d[key] = sorted(
        [r for r in d[key] if r["date"] != record["date"]] + [record],
        key=lambda r: r["date"],
    )
    save()


# ------------------------------------------------------------------- auth
def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 100_000).hex()


def register(user, password):
    users = read_json(USERS_FILE, {})
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", user):
        return "Username must be 3-20 letters, numbers or underscore."
    if user.lower() in {u.lower() for u in users}:
        return "That username is already taken."
    if len(password) < 4:
        return "Password must be at least 4 characters."
    salt = secrets.token_hex(16)
    users[user] = {"salt": salt, "hash": hash_pw(password, salt)}
    write_json(USERS_FILE, users)
    return None


def check_login(user, password):
    rec = read_json(USERS_FILE, {}).get(user)
    return bool(rec) and secrets.compare_digest(rec["hash"], hash_pw(password, rec["salt"]))


def auth_screen():
    apply_theme(DEFAULT_SETTINGS)
    _, center, _ = st.columns([1, 1.35, 1])
    with center:
        st.markdown(
            """
            <div class="auth-hero">
                <div class="brand-badge">LT</div>
                <h1 class="auth-title">Personal Life Tracker</h1>
                <p class="auth-subtitle">
                    Organize your daily habits, wellness, skincare, and screen time
                    with personalized themes and smart reminders.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            tab_in, tab_up = st.tabs(["Sign In", "Create Account"])
            with tab_in:
                with st.form("login"):
                    user = st.text_input("Username", placeholder="Enter your username")
                    pw = st.text_input("Password", type="password", placeholder="Enter your password")
                    if st.form_submit_button("Sign In", use_container_width=True):
                        if check_login(user.strip(), pw):
                            st.session_state.user = user.strip()
                            st.session_state.data = load_data(user.strip())
                            st.rerun()
                        else:
                            st.error("Invalid username or password.")
            with tab_up:
                with st.form("register"):
                    user = st.text_input("Choose a username", placeholder="3-20 letters, numbers, or _")
                    pw = st.text_input("Choose a password", type="password", placeholder="Minimum 4 characters")
                    if st.form_submit_button("Create Account", use_container_width=True):
                        err = register(user.strip(), pw)
                        if err:
                            st.error(err)
                        else:
                            st.success("Account created! Switch to Sign In to continue.")
        st.markdown(
            """
            <div class="auth-features">
                <span>🔒 Private per-user data</span>
                <span>🎨 Custom themes</span>
                <span>🔔 Voice & browser alerts</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------ theme
def is_dark_color(hex_color):
    c = hex_color.lstrip("#")
    if len(c) != 6:
        return False
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255 < 0.5


def theme_tokens(s):
    dark = is_dark_color(s["bg"])
    return {
        "dark": dark,
        "border": "rgba(255,255,255,0.10)" if dark else "rgba(15,23,42,0.08)",
        "border_strong": "rgba(255,255,255,0.18)" if dark else "rgba(15,23,42,0.14)",
        "muted": f"{s['text']}A6",
        "surface_alt": "rgba(255,255,255,0.04)" if dark else "rgba(15,23,42,0.03)",
        "shadow": "0 8px 24px rgba(0,0,0,0.28)" if dark else "0 4px 20px rgba(15,23,42,0.06)",
    }


def apply_theme(s):
    font = s["font"]
    r = int(s["radius"])
    t = theme_tokens(s)
    st.markdown(
        f"""<style>
@import url('https://fonts.googleapis.com/css2?family={font.replace(' ', '+')}:wght@400;500;600;700&display=swap');

:root {{
    --bg: {s['bg']};
    --card: {s['card']};
    --text: {s['text']};
    --primary: {s['primary']};
    --muted: {t['muted']};
    --border: {t['border']};
    --border-strong: {t['border_strong']};
    --surface-alt: {t['surface_alt']};
    --shadow: {t['shadow']};
    --radius: {r}px;
}}

/* Global Canvas & Typography */
.stApp {{
    background: var(--bg);
    color: var(--text);
}}
html, body, .stApp, .stApp p, .stApp label, .stApp li, h1, h2, h3, h4, h5,
[data-testid="stMetricValue"], [data-testid="stMetricLabel"], [data-testid="stCaptionContainer"] {{
    color: var(--text);
    font-family: '{font}', -apple-system, BlinkMacSystemFont, sans-serif;
}}
#MainMenu, footer, [data-testid="stDeployButton"] {{
    visibility: hidden;
}}
[data-testid="stHeader"] {{
    background: transparent;
}}
.block-container {{
    padding-top: 2rem;
    padding-bottom: 3rem;
    max-width: 1200px;
}}

/* Sidebar Styling */
[data-testid="stSidebar"] {{
    background: var(--card);
    border-right: 1px solid var(--border);
}}
[data-testid="stSidebar"] [data-testid="stRadio"] > div {{
    gap: 4px;
}}
[data-testid="stSidebar"] [data-testid="stRadio"] label {{
    padding: 8px 12px;
    border-radius: calc(var(--radius) * 0.8);
    transition: background 0.15s ease;
    font-weight: 500;
}}
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {{
    background: var(--surface-alt);
}}

/* Containers & Forms */
[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--card);
    border: 1px solid var(--border) !important;
    border-radius: var(--radius) !important;
    box-shadow: var(--shadow);
}}
[data-testid="stForm"] {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.25rem;
    box-shadow: var(--shadow);
}}

/* Buttons */
.stButton > button, .stFormSubmitButton > button {{
    background: var(--primary);
    color: #FFFFFF !important;
    border: none;
    border-radius: calc(var(--radius) * 0.8);
    font-weight: 600;
    padding: 0.5rem 1.15rem;
    transition: transform 0.12s ease, opacity 0.15s ease, box-shadow 0.15s ease;
    box-shadow: 0 2px 8px {s['primary']}33;
}}
.stButton > button:hover, .stFormSubmitButton > button:hover {{
    opacity: 0.92;
    transform: translateY(-1px);
}}
.stButton > button p, .stFormSubmitButton > button p {{
    color: #FFFFFF !important;
}}

/* Inputs */
[data-baseweb="input"] input,
[data-baseweb="textarea"] textarea,
[data-baseweb="select"] > div {{
    background: var(--bg);
    color: var(--text);
    border-radius: calc(var(--radius) * 0.75) !important;
    border-color: var(--border-strong) !important;
}}
.stProgress > div > div > div > div {{
    background: var(--primary);
    border-radius: 999px;
}}
.stProgress > div > div {{
    background: var(--surface-alt);
    border-radius: 999px;
}}

/* Brand & Sidebar Profile */
.sidebar-brand {{
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 6px 4px 14px 4px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 14px;
}}
.brand-badge {{
    width: 38px;
    height: 38px;
    border-radius: calc(var(--radius) * 0.85);
    background: var(--primary);
    color: #FFFFFF;
    font-weight: 700;
    font-size: 0.95rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    letter-spacing: 0.5px;
    box-shadow: 0 4px 12px {s['primary']}44;
    flex-shrink: 0;
}}
.sidebar-brand-title {{
    font-weight: 700;
    font-size: 1.05rem;
    line-height: 1.2;
}}
.sidebar-brand-sub {{
    font-size: 0.76rem;
    color: var(--muted);
}}
.user-pill {{
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    border-radius: calc(var(--radius) * 0.85);
    background: var(--surface-alt);
    border: 1px solid var(--border);
    margin-bottom: 14px;
}}
.user-avatar {{
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: {s['primary']}22;
    color: var(--primary);
    font-weight: 700;
    font-size: 0.85rem;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}
.user-name {{
    font-weight: 600;
    font-size: 0.9rem;
    line-height: 1.2;
}}
.user-theme {{
    font-size: 0.74rem;
    color: var(--muted);
}}

/* Auth Hero */
.auth-hero {{
    text-align: center;
    margin-bottom: 1.25rem;
}}
.auth-hero .brand-badge {{
    width: 52px;
    height: 52px;
    font-size: 1.2rem;
    margin: 0 auto 0.75rem auto;
}}
.auth-title {{
    font-size: 1.75rem;
    font-weight: 700;
    margin: 0 0 0.35rem 0;
    letter-spacing: -0.02em;
}}
.auth-subtitle {{
    font-size: 0.92rem;
    color: var(--muted);
    margin: 0;
    line-height: 1.5;
}}
.auth-features {{
    display: flex;
    justify-content: center;
    gap: 18px;
    flex-wrap: wrap;
    margin-top: 1rem;
    font-size: 0.8rem;
    color: var(--muted);
}}

/* Page Header */
.page-header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    flex-wrap: wrap;
    gap: 12px;
    padding-bottom: 14px;
    margin-bottom: 20px;
    border-bottom: 1px solid var(--border);
}}
.page-title {{
    font-size: 1.75rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    margin: 0;
    line-height: 1.2;
}}
.page-sub {{
    font-size: 0.9rem;
    color: var(--muted);
    margin: 4px 0 0 0;
}}
.header-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    border-radius: 999px;
    background: {s['primary']}1A;
    color: var(--primary);
    font-size: 0.82rem;
    font-weight: 600;
}}

/* KPI Cards */
.kpi-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px 18px;
    box-shadow: var(--shadow);
    margin-bottom: 12px;
}}
.kpi-label {{
    font-size: 0.78rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-bottom: 6px;
}}
.kpi-value {{
    font-size: 1.65rem;
    font-weight: 700;
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
}}
.kpi-sub {{
    font-size: 0.8rem;
    color: var(--muted);
    margin-top: 6px;
}}

/* Section Header */
.section-title {{
    font-size: 1.05rem;
    font-weight: 700;
    margin: 8px 0 12px 0;
    letter-spacing: -0.01em;
}}

/* Task Cards & Status Badges */
.task-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-left: 4px solid var(--primary);
    border-radius: var(--radius);
    padding: 14px 18px;
    margin-bottom: 10px;
    box-shadow: var(--shadow);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
}}
.task-card.is-done {{
    border-left-color: #2E7D32;
    opacity: 0.88;
}}
.task-card.is-overdue {{
    border-left-color: #D93025;
}}
.task-name {{
    font-weight: 600;
    font-size: 1rem;
    margin-bottom: 4px;
}}
.task-meta {{
    font-size: 0.82rem;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    font-variant-numeric: tabular-nums;
}}
.status-badge {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    white-space: nowrap;
}}
.badge-done {{ background: rgba(46, 125, 50, 0.14); color: #2E7D32; }}
.badge-progress {{ background: {s['primary']}22; color: var(--primary); }}
.badge-upcoming {{ background: var(--surface-alt); color: var(--muted); border: 1px solid var(--border); }}
.badge-overdue {{ background: rgba(217, 48, 37, 0.14); color: #D93025; }}

/* Spotlight & Empty Cards */
.spotlight-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 18px;
    box-shadow: var(--shadow);
    margin-bottom: 14px;
}}
.empty-card {{
    background: var(--card);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    padding: 28px 20px;
    text-align: center;
    color: var(--muted);
    margin: 8px 0;
}}

/* Tables */
.table-wrap {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow-x: auto;
    box-shadow: var(--shadow);
    margin-top: 10px;
}}
.data-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.88rem;
}}
.data-table th {{
    background: var(--surface-alt);
    text-align: left;
    padding: 10px 14px;
    font-weight: 600;
    font-size: 0.78rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    border-bottom: 1px solid var(--border);
}}
.data-table td {{
    padding: 10px 14px;
    border-bottom: 1px solid var(--border);
    font-variant-numeric: tabular-nums;
}}
.data-table tr:last-child td {{
    border-bottom: none;
}}
.data-table tr:hover td {{
    background: var(--surface-alt);
}}

/* Charts */
.chart-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 16px 18px;
    box-shadow: var(--shadow);
    margin-bottom: 14px;
}}
.legend {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    font-size: 0.82rem;
    color: var(--muted);
    margin-bottom: 12px;
}}
.legend-item {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-weight: 500;
}}
.legend .dot {{
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
}}
.bar-row {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin: 8px 0;
}}
.bar-label {{
    width: 92px;
    font-size: 0.8rem;
    color: var(--muted);
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
}}
.bar-group {{
    flex: 1;
}}
.bar-track-bg {{
    flex: 1;
    background: var(--surface-alt);
    border-radius: 999px;
    height: 10px;
    overflow: hidden;
}}
.bar-track {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 3px 0;
}}
.bar {{
    height: 100%;
    border-radius: 999px;
    min-width: 3px;
}}
.bar-val {{
    font-size: 0.78rem;
    font-weight: 600;
    min-width: 34px;
    text-align: right;
    font-variant-numeric: tabular-nums;
}}

/* Theme Swatch Grid */
.swatch-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 10px;
    margin-bottom: 14px;
}}
.swatch-card {{
    border: 1px solid var(--border);
    border-radius: calc(var(--radius) * 0.8);
    padding: 10px;
    font-size: 0.8rem;
    font-weight: 600;
}}
.swatch-dots {{
    display: flex;
    gap: 5px;
    margin-top: 6px;
}}
.swatch-dot {{
    width: 16px;
    height: 16px;
    border-radius: 50%;
    border: 1px solid rgba(128, 128, 128, 0.25);
}}
</style>""",
        unsafe_allow_html=True,
    )


def page_header(title, subtitle="", pill=None):
    pill_html = f"<div class='header-pill'>{html.escape(pill)}</div>" if pill else ""
    st.markdown(
        f"""
        <div class="page-header">
            <div>
                <h1 class="page-title">{html.escape(title)}</h1>
                <p class="page-sub">{html.escape(subtitle)}</p>
            </div>
            {pill_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_card(label, value, sub=""):
    sub_html = f"<div class='kpi-sub'>{html.escape(sub)}</div>" if sub else ""
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{html.escape(label)}</div>
            <div class="kpi-value">{html.escape(str(value))}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------- task logic
def today_str():
    return date.today().isoformat()


def hhmm():
    return datetime.now().strftime("%H:%M")


def fmt_ampm(t_str):
    """Format a 24-hour 'HH:MM' or 'HH:MM:SS' string as 12-hour 'H:MM AM/PM'."""
    if not t_str:
        return ""
    for in_fmt, out_fmt in (("%H:%M:%S", "%I:%M:%S %p"), ("%H:%M", "%I:%M %p")):
        try:
            return datetime.strptime(t_str, in_fmt).strftime(out_fmt).lstrip("0")
        except ValueError:
            continue
    return t_str


def time_picker_ampm(label, default_hour=9, default_minute=0, default_period="AM", key_prefix="t"):
    """Render an Hour / Minute / AM-PM time selector and return a datetime.time."""
    st.caption(label)
    h_col, m_col, p_col = st.columns([1, 1, 1])
    hours = list(range(1, 13))
    minutes = list(range(0, 60))
    periods = ["AM", "PM"]
    hour_12 = h_col.selectbox(
        "Hour",
        hours,
        index=hours.index(default_hour),
        key=f"{key_prefix}_h",
        label_visibility="collapsed",
    )
    minute = m_col.selectbox(
        "Minute",
        minutes,
        index=minutes.index(default_minute),
        format_func=lambda m: f"{m:02d}",
        key=f"{key_prefix}_m",
        label_visibility="collapsed",
    )
    period = p_col.selectbox(
        "AM / PM",
        periods,
        index=periods.index(default_period),
        key=f"{key_prefix}_p",
        label_visibility="collapsed",
    )
    hour_24 = (hour_12 % 12) + (12 if period == "PM" else 0)
    return dtime(hour_24, minute)


def today_habits(d):
    return [h for h in d["habits"] if h["date"] == today_str()]


def habit_names(d):
    return sorted({h["name"] for h in d["habits"]})


def new_habit(d, name, start, end, repeat, alarm_audio=None):
    return {
        "id": max((h["id"] for h in d["habits"]), default=0) + 1,
        "name": name,
        "date": today_str(),
        "start": start,
        "end": end,
        "repeat": repeat,
        "alarm_audio": alarm_audio,
        "completed": False,
        "completed_time": None,
        "proof_image": None,
        "proof_size_kb": None,
    }


def add_repeating_habits(d):
    """Copy 'repeat every day' tasks into today if they are missing."""
    have = {h["name"].lower() for h in today_habits(d)}
    latest = {h["name"].lower(): h for h in d["habits"] if h.get("repeat")}
    added = False
    for key, h in latest.items():
        if key not in have and h["date"] < today_str():
            d["habits"].append(new_habit(d, h["name"], h["start"], h["end"], True, h.get("alarm_audio")))
            added = True
    return added


def task_state_info(h, now):
    if h["completed"]:
        return "Completed", "badge-done", "is-done"
    if now < h["start"]:
        return "Upcoming", "badge-upcoming", ""
    if now < h["end"]:
        return "In Progress", "badge-progress", ""
    return "Overdue", "badge-overdue", "is-overdue"


def task_card(h, now):
    label, badge_cls, card_cls = task_state_info(h, now)
    meta_parts = [f"🕒 {fmt_ampm(h['start'])} – {fmt_ampm(h['end'])}"]
    if h.get("repeat"):
        meta_parts.append("🔁 Daily")
    if h.get("alarm_audio"):
        meta_parts.append("🎙️ Voice alarm")
    if h["completed"] and h.get("completed_time"):
        meta_parts.append(f"✓ Done at {fmt_ampm(h['completed_time'])}")
    meta_html = "".join(f"<span>{html.escape(m)}</span>" for m in meta_parts)
    st.markdown(
        f"""
        <div class="task-card {card_cls}">
            <div>
                <div class="task-name">{html.escape(h['name'])}</div>
                <div class="task-meta">{meta_html}</div>
            </div>
            <span class="status-badge {badge_cls}">{label}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def save_file(user, upload, root, default_ext):
    """Save an uploaded file under <root>/<user>/ with a unique name; return the path (str)."""
    folder = os.path.join(root, user)
    os.makedirs(folder, exist_ok=True)
    ext = os.path.splitext(upload.name)[1].lower() or default_ext
    path = os.path.join(folder, f"{today_str()}_{uuid.uuid4().hex[:8]}{ext}")
    with open(path, "wb") as f:
        f.write(upload.getbuffer())
    return path


def streak(d, name):
    days = {h["date"] for h in d["habits"] if h["name"].lower() == name.lower() and h["completed"]}
    day = date.today()
    if day.isoformat() not in days:  # today not done yet -> streak still alive from yesterday
        day -= timedelta(days=1)
    count = 0
    while day.isoformat() in days:
        count += 1
        day -= timedelta(days=1)
    return count


# ------------------------------------------- tables and charts (no pandas)
def format_cell(val):
    if isinstance(val, bool):
        return "✓ Done" if val else "— Missed"
    return str(val)


def show_table(records):
    """Draw a list of dicts as a styled HTML table."""
    if not records:
        return
    cols = list(records[0].keys())
    head = "".join(f"<th>{html.escape(str(c).replace('_', ' '))}</th>" for c in cols)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{html.escape(format_cell(r.get(c, '')))}</td>" for c in cols)
        + "</tr>"
        for r in records
    )
    st.markdown(
        f"<div class='table-wrap'><table class='data-table'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>",
        unsafe_allow_html=True,
    )


def draw_chart(labels, series, title=None):
    """Horizontal bar chart inside a styled card."""
    peak = max((v for vals in series.values() for v in vals), default=0) or 1
    shades = ["var(--primary)", "#94A3B8"]
    legend = "".join(
        f"<span class='legend-item'><span class='dot' style='background:{shades[i % 2]}'></span>{html.escape(str(name).title())}</span>"
        for i, name in enumerate(series)
    )
    rows = ""
    for i, label in enumerate(labels):
        bars = ""
        for j, vals in enumerate(series.values()):
            pct = (vals[i] / peak * 100) if peak else 0
            bars += (
                f"<div class='bar-track'>"
                f"<div class='bar-track-bg'><div class='bar' style='width:{pct:.1f}%;background:{shades[j % 2]}'></div></div>"
                f"<span class='bar-val'>{vals[i]:g}</span>"
                f"</div>"
            )
        rows += f"<div class='bar-row'><span class='bar-label'>{html.escape(label)}</span><div class='bar-group'>{bars}</div></div>"
    title_html = f"<div class='section-title' style='margin-top:0'>{html.escape(title)}</div>" if title else ""
    st.markdown(
        f"<div class='chart-card'>{title_html}<div class='legend'>{legend}</div>{rows}</div>",
        unsafe_allow_html=True,
    )


def run_html(code, height):
    """Run a small HTML/JS snippet (used for alarm sound). Newer Streamlit uses st.iframe."""
    if hasattr(st, "iframe"):
        st.iframe(code, height=height)
    else:
        components.html(code, height=height)


# ----------------------------------------------------------------- alerts
AUDIO_MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".webm": "audio/webm",
}


def audio_data_uri(path):
    """Read a voice-note file and return it as a data URI string the browser can play."""
    if not path or not os.path.isfile(path):
        return None
    mime = AUDIO_MIME.get(os.path.splitext(path)[1].lower(), "audio/wav")
    with open(path, "rb") as f:
        return f"data:{mime};base64,{base64.b64encode(f.read()).decode()}"


def alert_js(alerts, sound, notify):
    """alerts: list of (message, audio_data_uri_or_None) tuples."""
    items = [{"msg": m, "audio": a} for m, a in alerts]
    return f"""<script>
const items={json.dumps(items)}, sound={str(sound).lower()}, notify={str(notify).lower()};
function beep() {{
  try {{
    const c = new (window.AudioContext || window.webkitAudioContext)();
    [0, 0.25, 0.5].forEach(t => {{
      const o = c.createOscillator(), g = c.createGain();
      o.connect(g); g.connect(c.destination); o.frequency.value = 880; g.gain.value = 0.15;
      o.start(c.currentTime + t); o.stop(c.currentTime + t + 0.15); }});
  }} catch (e) {{}}
}}
items.forEach((it, i) => setTimeout(() => {{
  if (!sound) return;
  if (it.audio) {{ new Audio(it.audio).play().catch(beep); }} else {{ beep(); }}
}}, i * 4000));
try {{ if (notify) {{
  const N = window.parent.Notification || window.Notification;
  if (N.permission === 'granted') items.forEach(it => new N('Life Tracker', {{body: it.msg}}));
}} }} catch (e) {{}}
</script>"""


@st.fragment(run_every=15)
def alert_center():
    """Checks the clock every 15 seconds while the page is open."""
    d = st.session_state.data
    s = d["settings"]
    now = hhmm()
    fired = st.session_state.setdefault("fired", set())
    new_alerts = []
    for h in today_habits(d):
        if h["completed"]:
            continue
        if h["start"] <= now < h["end"]:
            st.info(f"▶️ Time to start: **{h['name']}** ({fmt_ampm(h['start'])} – {fmt_ampm(h['end'])})")
            phase, text = "start", f"Start now: {h['name']}"
        elif now >= h["end"]:
            st.warning(f"⏰ Deadline reached — mark as complete: **{h['name']}** (due {fmt_ampm(h['end'])})")
            phase, text = "end", f"Complete your task: {h['name']}"
        else:
            continue
        if h.get("alarm_audio") and os.path.isfile(h["alarm_audio"]):
            st.audio(h["alarm_audio"])
        key = f"{h['id']}|{h['date']}|{phase}"
        if key not in fired:
            fired.add(key)
            new_alerts.append((text, audio_data_uri(h.get("alarm_audio"))))
    for text, _ in new_alerts:
        st.toast(text, icon="🔔")
    if new_alerts and (s["sound"] or s["notify"]):
        run_html(alert_js(new_alerts, s["sound"], s["notify"]), 1)


# ------------------------------------------------------------------ pages
def page_dashboard():
    d = st.session_state.data
    habits, now = today_habits(d), hhmm()
    done = sum(h["completed"] for h in habits)
    pct = done / len(habits) if habits else 0.0
    best_streak = max((streak(d, n) for n in habit_names(d)), default=0)

    page_header(
        f"Welcome back, {st.session_state.user}",
        datetime.now().strftime("%A, %d %B %Y"),
        pill=f"{done}/{len(habits)} tasks completed" if habits else "Ready to plan",
    )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card("Tasks Done", f"{done}/{len(habits)}", "Scheduled for today")
    with c2:
        kpi_card("Completion Rate", f"{pct * 100:.0f}%", "Daily goal progress")
    with c3:
        kpi_card("Best Streak", f"{best_streak}d", "Consecutive days")
    with c4:
        today_st = next((r for r in d["screen_time"] if r["date"] == today_str()), None)
        if today_st:
            kpi_card("Screen Time", f"{today_st['total']:.0f}m", f"Limit {today_st['limit']:.0f}m")
        else:
            today_hp = next((r for r in d["health"] if r["date"] == today_str()), None)
            if today_hp:
                kpi_card("Water Today", f"{today_hp['water']:g} gl", f"Sleep: {today_hp['sleep']:g}h")
            else:
                kpi_card("Wellness", "Not logged", "Log health or screen time")

    st.progress(pct)
    st.write("")

    left, right = st.columns([1.75, 1])
    with left:
        st.markdown("<div class='section-title'>Today's Schedule</div>", unsafe_allow_html=True)
        if not habits:
            st.markdown(
                "<div class='empty-card'>No tasks scheduled for today yet.<br>"
                "Head to <b>Tasks</b> in the sidebar to add your first habit.</div>",
                unsafe_allow_html=True,
            )
        for h in sorted(habits, key=lambda h: h["start"]):
            task_card(h, now)

    with right:
        st.markdown("<div class='section-title'>Focus & Insights</div>", unsafe_allow_html=True)
        upcoming = sorted(
            (h for h in habits if not h["completed"] and h["start"] > now),
            key=lambda h: h["start"],
        )
        in_prog = [h for h in habits if not h["completed"] and h["start"] <= now < h["end"]]
        if in_prog:
            cur = in_prog[0]
            st.markdown(
                f"""
                <div class="spotlight-card">
                    <div class="kpi-label">Active Now</div>
                    <div style="font-size:1.15rem;font-weight:700;margin-bottom:4px">{html.escape(cur['name'])}</div>
                    <div style="font-size:0.85rem;color:var(--muted)">Ends at {fmt_ampm(cur['end'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        elif upcoming:
            nxt = upcoming[0]
            st.markdown(
                f"""
                <div class="spotlight-card">
                    <div class="kpi-label">Up Next</div>
                    <div style="font-size:1.15rem;font-weight:700;margin-bottom:4px">{html.escape(nxt['name'])}</div>
                    <div style="font-size:0.85rem;color:var(--muted)">Starts at {fmt_ampm(nxt['start'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        elif habits and done == len(habits):
            st.markdown(
                """
                <div class="spotlight-card">
                    <div class="kpi-label">All Caught Up</div>
                    <div style="font-size:1.05rem;font-weight:700;margin-bottom:4px">All today's tasks complete!</div>
                    <div style="font-size:0.85rem;color:var(--muted)">Great consistency today.</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        today_skin = next((r for r in d["skincare"] if r["date"] == today_str()), None)
        skin_status = (
            f"AM: {'✓' if today_skin['morning'] else '—'} · PM: {'✓' if today_skin['night'] else '—'}"
            if today_skin
            else "Not logged today"
        )
        today_hp = next((r for r in d["health"] if r["date"] == today_str()), None)
        hp_status = (
            f"{today_hp['water']:g} glasses · {today_hp['sleep']:g}h sleep"
            if today_hp
            else "Not logged today"
        )
        st.markdown(
            f"""
            <div class="spotlight-card">
                <div class="kpi-label">Daily Check-ins</div>
                <div style="font-size:0.88rem;margin-bottom:8px"><b>Health:</b> <span style="color:var(--muted)">{html.escape(hp_status)}</span></div>
                <div style="font-size:0.88rem"><b>Skincare:</b> <span style="color:var(--muted)">{html.escape(skin_status)}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def page_tasks():
    d, user = st.session_state.data, st.session_state.user
    habits = today_habits(d)
    done_cnt = sum(h["completed"] for h in habits)
    page_header(
        "Today's Tasks",
        "Create habits, set start & deadline alerts, and upload completion proof.",
        pill=f"{done_cnt}/{len(habits)} completed",
    )

    with st.expander("➕ Create New Task / Habit", expanded=not habits):
        with st.form("add_task", clear_on_submit=True):
            c_name, c_rep = st.columns([2.5, 1])
            name = c_name.text_input("Task or habit name", placeholder="e.g., Morning Run, Read 20 pages")
            c_rep.write("")
            repeat = c_rep.checkbox("Repeat every day")
            c1, c2 = st.columns(2)
            with c1:
                start = time_picker_ampm("Start time (Hour / Min / AM-PM)", 9, 0, "AM", "task_start")
            with c2:
                end = time_picker_ampm("Deadline / finish time (Hour / Min / AM-PM)", 10, 0, "AM", "task_end")
            st.caption("Optional alarm voice note (plays at start & deadline; defaults to a beep).")
            v1, v2 = st.columns(2)
            recorded = v1.audio_input("Record voice note")
            uploaded = v2.file_uploader("Or upload audio file", type=[e[1:] for e in AUDIO_MIME])
            if st.form_submit_button("Add Task", use_container_width=True):
                if not name.strip():
                    st.error("Task name cannot be empty.")
                elif end <= start:
                    st.error("Deadline must be after the start time.")
                else:
                    voice = recorded if recorded is not None else uploaded
                    audio_path = save_file(user, voice, AUDIO_DIR, ".wav") if voice is not None else None
                    d["habits"].append(
                        new_habit(
                            d,
                            name.strip(),
                            start.strftime("%H:%M"),
                            end.strftime("%H:%M"),
                            repeat,
                            audio_path,
                        )
                    )
                    save()
                    st.success("Task added! Alerts are scheduled for start and deadline.")
                    st.rerun()

    if not habits:
        st.markdown(
            "<div class='empty-card'>Your task list is empty. Use the form above to add your first task.</div>",
            unsafe_allow_html=True,
        )
        return

    filt = st.radio("Filter", ["All", "Pending", "Completed"], horizontal=True, label_visibility="collapsed")
    now = hhmm()
    filtered = sorted(habits, key=lambda h: h["start"])
    if filt == "Pending":
        filtered = [h for h in filtered if not h["completed"]]
    elif filt == "Completed":
        filtered = [h for h in filtered if h["completed"]]

    if not filtered:
        st.info(f"No {filt.lower()} tasks.")
        return

    for h in filtered:
        task_card(h, now)
        if not h["completed"]:
            with st.expander(f"Manage: {h['name']}"):
                up = st.file_uploader(
                    "Proof photo (optional)",
                    type=["png", "jpg", "jpeg", "webp"],
                    key=f"up{h['id']}",
                )
                a, b = st.columns(2)
                if a.button("✅ Mark as Done", key=f"done{h['id']}", use_container_width=True):
                    valid = True
                    if up is not None:
                        try:
                            if Image is not None:
                                Image.open(up).verify()
                                up.seek(0)
                        except Exception:
                            st.error("That file is not a valid image.")
                            valid = False
                    if valid:
                        if up is not None:
                            h["proof_image"] = save_file(user, up, IMG_DIR, ".png")
                            h["proof_size_kb"] = round(up.size / 1024, 1)
                        h["completed"] = True
                        h["completed_time"] = datetime.now().strftime("%H:%M:%S")
                        save()
                        st.rerun()
                if b.button("🗑️ Delete Task", key=f"del{h['id']}", use_container_width=True):
                    for x in d["habits"]:
                        if x["name"].lower() == h["name"].lower():
                            x["repeat"] = False
                    d["habits"].remove(h)
                    save()
                    st.rerun()
        elif h.get("proof_image") and os.path.isfile(h["proof_image"]):
            with st.expander(f"📷 View Proof ({h['proof_size_kb']} KB)"):
                st.image(h["proof_image"], width=260, caption=f"{h['name']} · {fmt_ampm(h['completed_time'])}")


def show_history(records, columns, chart_title="14-Day Trend"):
    """records: list of dicts (one per day). Shows last 14 days chart and all days table."""
    if not records:
        st.markdown(
            "<div class='empty-card'>No records logged yet. Submit today's entry above to start tracking.</div>",
            unsafe_allow_html=True,
        )
        return
    recent = records[-14:]
    draw_chart([r["date"] for r in recent], {c: [r[c] for r in recent] for c in columns}, title=chart_title)
    st.markdown("<div class='section-title'>History Log</div>", unsafe_allow_html=True)
    show_table(records[::-1])


def page_health():
    d = st.session_state.data
    page_header("Health Tracker", "Monitor daily hydration, sleep quality, and exercise consistency.")

    if d["health"]:
        recent = d["health"][-7:]
        c1, c2, c3 = st.columns(3)
        with c1:
            kpi_card("7-Day Avg Water", f"{sum(r['water'] for r in recent) / len(recent):.1f} gl", "Glasses per day")
        with c2:
            kpi_card("7-Day Avg Sleep", f"{sum(r['sleep'] for r in recent) / len(recent):.1f} hrs", "Hours per night")
        with c3:
            ex_days = sum(1 for r in recent if r.get("exercise") == "Yes")
            kpi_card("Exercise Days", f"{ex_days}/{len(recent)}", "In last 7 entries")

    with st.form("health"):
        st.markdown("<div class='section-title' style='margin-top:0'>Log Today's Health</div>", unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        water = c1.number_input("Water (glasses)", 0.0, 30.0, 8.0, 0.5)
        sleep = c2.number_input("Sleep (hours)", 0.0, 24.0, 7.0, 0.5)
        exercise = c3.selectbox("Exercise done?", ["Yes", "No"])
        notes = st.text_area("Notes", placeholder="How are you feeling today?")
        if st.form_submit_button("Save Today's Record", use_container_width=True):
            upsert(
                d,
                "health",
                {"date": today_str(), "water": water, "sleep": sleep, "exercise": exercise, "notes": notes},
            )
            st.success("Health record saved.")
            st.rerun()

    show_history(d["health"], ["water", "sleep"], chart_title="Water & Sleep (Last 14 Days)")


def skincare_percent(records):
    return sum(r["morning"] + r["night"] for r in records) / (2 * len(records)) * 100


def page_skincare():
    d = st.session_state.data
    page_header("Skincare Tracker", "Stay consistent with your morning and evening routines.")

    if d["skincare"]:
        recs = d["skincare"]
        am_rate = sum(1 for r in recs if r["morning"]) / len(recs) * 100
        pm_rate = sum(1 for r in recs if r["night"]) / len(recs) * 100
        c1, c2, c3 = st.columns(3)
        with c1:
            kpi_card("Overall Completion", f"{skincare_percent(recs):.0f}%", f"{len(recs)} day(s) tracked")
        with c2:
            kpi_card("Morning Routine", f"{am_rate:.0f}%", "AM consistency")
        with c3:
            kpi_card("Night Routine", f"{pm_rate:.0f}%", "PM consistency")

    with st.form("skin"):
        st.markdown("<div class='section-title' style='margin-top:0'>Today's Routine</div>", unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        morning = c1.checkbox("☀️ Morning routine completed")
        night = c2.checkbox("🌙 Night routine completed")
        if st.form_submit_button("Save Today's Routine", use_container_width=True):
            upsert(d, "skincare", {"date": today_str(), "morning": morning, "night": night})
            st.success("Skincare record saved.")
            st.rerun()

    if d["skincare"]:
        st.markdown("<div class='section-title'>Routine History</div>", unsafe_allow_html=True)
        show_table(d["skincare"][::-1])
    else:
        st.markdown(
            "<div class='empty-card'>No skincare records yet. Log today's routine above.</div>",
            unsafe_allow_html=True,
        )


def page_screen():
    d = st.session_state.data
    last_limit = d["screen_time"][-1]["limit"] if d["screen_time"] else 180.0
    page_header("Screen Time", "Track daily app usage and stay within your digital wellbeing budget.")

    if d["screen_time"]:
        last = d["screen_time"][-1]
        avg_total = sum(r["total"] for r in d["screen_time"][-7:]) / len(d["screen_time"][-7:])
        diff = last["limit"] - last["total"]
        c1, c2, c3 = st.columns(3)
        with c1:
            kpi_card("Latest Total", f"{last['total']:.0f} min", f"Limit: {last['limit']:.0f} min")
        with c2:
            kpi_card(
                "Budget Status",
                f"{abs(diff):.0f}m {'left' if diff >= 0 else 'over'}",
                "Within limit" if diff >= 0 else "Limit exceeded",
            )
        with c3:
            kpi_card("7-Day Average", f"{avg_total:.0f} min", "Daily screen time")

    with st.form("screen"):
        st.markdown("<div class='section-title' style='margin-top:0'>Log App Usage (minutes)</div>", unsafe_allow_html=True)
        cols = st.columns(len(APPS))
        mins = {
            a.lower(): c.number_input(f"{a}", 0.0, 1440.0, 0.0, 5.0)
            for a, c in zip(APPS, cols)
        }
        limit = st.number_input("Daily limit (minutes)", 0.0, 1440.0, float(last_limit), 10.0)
        if st.form_submit_button("Save Today's Screen Time", use_container_width=True):
            total = sum(mins.values())
            upsert(d, "screen_time", {"date": today_str(), **mins, "total": total, "limit": limit})
            if total <= limit:
                st.success(f"{total:.0f} min used — within your {limit:.0f} min limit.")
            else:
                st.error(f"Limit exceeded by {total - limit:.0f} minutes.")
            st.rerun()

    show_history(d["screen_time"], ["total", "limit"], chart_title="Total Usage vs Daily Limit (Last 14 Days)")


def page_report():
    d = st.session_state.data
    page_header("Streaks & Analytics", "Review your habit streaks, 7-day execution, and overall wellness.")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        if d["health"]:
            recent = d["health"][-7:]
            kpi_card("Avg Water (7d)", f"{sum(r['water'] for r in recent) / len(recent):.1f} gl")
        else:
            kpi_card("Avg Water (7d)", "—", "No health logs")
    with c2:
        if d["health"]:
            recent = d["health"][-7:]
            kpi_card("Avg Sleep (7d)", f"{sum(r['sleep'] for r in recent) / len(recent):.1f} hrs")
        else:
            kpi_card("Avg Sleep (7d)", "—", "No health logs")
    with c3:
        if d["skincare"]:
            kpi_card("Skincare Rate", f"{skincare_percent(d['skincare']):.0f}%")
        else:
            kpi_card("Skincare Rate", "—", "No skincare logs")
    with c4:
        if d["screen_time"]:
            last = d["screen_time"][-1]
            kpi_card(
                "Latest Screen Time",
                f"{last['total']:.0f} min",
                "Within limit" if last["total"] <= last["limit"] else "Limit exceeded",
            )
        else:
            kpi_card("Latest Screen Time", "—", "No screen logs")

    st.markdown("<div class='section-title'>Habit Streaks</div>", unsafe_allow_html=True)
    names = habit_names(d)
    if not names:
        st.markdown("<div class='empty-card'>No habits tracked yet.</div>", unsafe_allow_html=True)
    else:
        cols = st.columns(min(3, len(names)))
        for idx, n in enumerate(names):
            with cols[idx % len(cols)]:
                s_val = streak(d, n)
                kpi_card(n, f"🔥 {s_val} day{'s' if s_val != 1 else ''}", "Current streak")

    st.markdown("<div class='section-title'>Last 7 Days Execution</div>", unsafe_allow_html=True)
    rows = []
    for i in range(6, -1, -1):
        day = (date.today() - timedelta(days=i)).isoformat()
        hs = [h for h in d["habits"] if h["date"] == day]
        rows.append({"date": day, "completed": sum(h["completed"] for h in hs), "planned": len(hs)})
    draw_chart(
        [r["date"] for r in rows],
        {"completed": [r["completed"] for r in rows], "planned": [r["planned"] for r in rows]},
        title="Completed vs Planned Tasks",
    )


def page_settings():
    d = st.session_state.data
    s = d["settings"]
    page_header("Settings & Appearance", "Customize your workspace theme, typography, and alert preferences.")

    st.markdown("<div class='section-title'>Available Theme Presets</div>", unsafe_allow_html=True)
    swatches = "".join(
        f"<div class='swatch-card' style='background:{v['bg']};color:{v['text']}'>"
        f"{html.escape(k)}"
        f"<div class='swatch-dots'>"
        f"<span class='swatch-dot' style='background:{v['bg']}'></span>"
        f"<span class='swatch-dot' style='background:{v['card']}'></span>"
        f"<span class='swatch-dot' style='background:{v['primary']}'></span>"
        f"</div></div>"
        for k, v in PRESETS.items()
    )
    st.markdown(f"<div class='swatch-grid'>{swatches}</div>", unsafe_allow_html=True)

    with st.form("settings"):
        st.markdown("<div class='section-title' style='margin-top:0'>Theme & Typography</div>", unsafe_allow_html=True)
        options = list(PRESETS) + ["Custom"]
        preset = st.selectbox(
            "Theme preset",
            options,
            index=options.index(s["preset"]) if s["preset"] in options else len(options) - 1,
        )
        c1, c2, c3, c4 = st.columns(4)
        bg = c1.color_picker("Background", s["bg"])
        card = c2.color_picker("Cards / Sidebar", s["card"])
        text = c3.color_picker("Text", s["text"])
        primary = c4.color_picker("Accent / Buttons", s["primary"])

        f1, f2 = st.columns(2)
        fonts = list(FONTS)
        font_label = f1.selectbox(
            "Font family",
            fonts,
            index=list(FONTS.values()).index(s["font"]) if s["font"] in FONTS.values() else 0,
        )
        radius = f2.slider("Corner roundness (px)", 0, 24, int(s["radius"]))

        st.markdown("<div class='section-title'>Alert Preferences</div>", unsafe_allow_html=True)
        sound = st.checkbox("Play alarm (voice note or beep) when a task starts or reaches deadline", s["sound"])
        notify = st.checkbox("Show browser desktop notifications", s["notify"])

        if st.form_submit_button("Save Preferences", use_container_width=True):
            picked = {"bg": bg, "card": card, "text": text, "primary": primary}
            colors = dict(PRESETS[preset]) if preset in PRESETS and preset != s["preset"] else picked
            colors = {k: v.upper() for k, v in colors.items()}
            name = next((p for p, v in PRESETS.items() if v == colors), "Custom")
            s.update(colors, preset=name, font=FONTS[font_label], sound=sound, notify=notify, radius=radius)
            save()
            st.rerun()

    with st.container(border=True):
        st.markdown("<div class='section-title' style='margin-top:0'>Browser Notification Permission</div>", unsafe_allow_html=True)
        st.caption("Click once and choose 'Allow' so task alerts can appear even when this tab is in the background.")
        run_html(
            f"""<button style="background:{s['primary']};color:#fff;font-family:sans-serif;font-weight:600;
            padding:9px 16px;border-radius:{int(s['radius'])}px;border:0;cursor:pointer"
            onclick="(window.parent.Notification||Notification).requestPermission().then(p=>this.innerText='Permission: '+p)">
            Enable Browser Notifications</button>""",
            54,
        )


PAGES = {
    "🏠  Dashboard": page_dashboard,
    "📝  Tasks": page_tasks,
    "💧  Health": page_health,
    "🧴  Skincare": page_skincare,
    "📱  Screen Time": page_screen,
    "📊  Analytics": page_report,
    "🎨  Settings": page_settings,
}


def main():
    st.set_page_config(
        page_title="Life Tracker",
        page_icon="✅",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    if "user" not in st.session_state:
        auth_screen()
        return

    d = st.session_state.data
    if add_repeating_habits(d):
        save()
    s = d["settings"]
    apply_theme(s)

    user = st.session_state.user
    with st.sidebar:
        st.markdown(
            """
            <div class="sidebar-brand">
                <div class="brand-badge">LT</div>
                <div>
                    <div class="sidebar-brand-title">Life Tracker</div>
                    <div class="sidebar-brand-sub">Personal Workspace</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
            <div class="user-pill">
                <div class="user-avatar">{html.escape(user[:2].upper())}</div>
                <div>
                    <div class="user-name">{html.escape(user)}</div>
                    <div class="user-theme">Theme: {html.escape(s.get('preset', 'Custom'))}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        page = st.radio("Navigation", list(PAGES), label_visibility="collapsed")
        st.divider()
        if st.button("Sign Out", use_container_width=True):
            st.session_state.clear()
            st.rerun()

    alert_center()
    PAGES[page]()


main()
