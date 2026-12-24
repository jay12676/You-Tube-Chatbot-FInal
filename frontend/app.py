"""
Streamlit Frontend — YouTube Smart Chatbot
Features: URL input → Video embed → Real-time synced transcript
          → Pause to get AI Summary → Ask doubts via RAG chatbot
"""

import os
import streamlit as st
import requests
import json
import re
import urllib.parse
import uuid
from html import escape as html_escape
from dotenv import load_dotenv
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # find view_helpers however it's launched
from view_helpers import (
    clock, moments_up_to, transcript_blocks, transcript_html, transcript_text,
    timeline_html, chat_label, history_from_saved, feedback_toast, saved_ago, sources_html, fact_check_note,
    support_note, prefer_ipv4,
)

# Load .env from the frontend/ directory (same folder as this file)
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# ---------- Page Config ----------
st.set_page_config(
    page_title="YouTube Smart Chatbot",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",   # the sidebar holds this video's chats
)

# 127.0.0.1, not "localhost": on Windows "localhost" tries IPv6 first and every request
# then stalls ~2 seconds before falling back (see view_helpers.prefer_ipv4).
BACKEND_URL = prefer_ipv4(os.getenv("BACKEND_URL", "http://localhost:8011"))

# ---------- Custom CSS ----------
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

    /* Global */
    .stApp {
        background: linear-gradient(160deg, #0a0a1a 0%, #111128 40%, #0d1b2a 100%);
        font-family: 'Inter', sans-serif;
    }

    /* Header area */
    .main-header {
        text-align: center;
        padding: 2rem 0 1rem;
    }
    .main-header h1 {
        font-size: 2.8rem;
        font-weight: 800;
        background: linear-gradient(135deg, #6366f1, #8b5cf6, #a78bfa);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.3rem;
        letter-spacing: -0.5px;
    }
    .main-header p {
        color: #94a3b8;
        font-size: 1.05rem;
        font-weight: 400;
    }

    /* URL Input container */
    .url-container {
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.5rem 2rem;
        margin: 1rem auto 2rem;
        max-width: 900px;
        backdrop-filter: blur(20px);
    }

    /* Streamlit input overrides */
    .stTextInput > div > div > input {
        background: rgba(255,255,255,0.06) !important;
        border: 1px solid rgba(99,102,241,0.3) !important;
        border-radius: 12px !important;
        color: #e2e8f0 !important;
        font-size: 1rem !important;
        padding: 0.8rem 1.2rem !important;
        font-family: 'Inter', sans-serif !important;
    }
    .stTextInput > div > div > input:focus {
        border-color: #6366f1 !important;
        box-shadow: 0 0 0 3px rgba(99,102,241,0.15) !important;
    }
    .stTextInput > div > div > input::placeholder {
        color: #64748b !important;
    }
    .stTextInput label {
        color: #cbd5e1 !important;
        font-weight: 500 !important;
        font-size: 0.95rem !important;
    }

    /* Button overrides */
    .stButton > button {
        background: linear-gradient(135deg, #6366f1, #7c3aed) !important;
        color: white !important;
        border: none !important;
        border-radius: 12px !important;
        padding: 0.7rem 2.5rem !important;
        font-size: 1rem !important;
        font-weight: 600 !important;
        font-family: 'Inter', sans-serif !important;
        letter-spacing: 0.3px;
        transition: all 0.3s ease !important;
        box-shadow: 0 4px 15px rgba(99,102,241,0.3) !important;
    }
    .stButton > button:hover {
        transform: translateY(-2px) !important;
        box-shadow: 0 6px 25px rgba(99,102,241,0.45) !important;
    }

    /* Sidebar chat list (like ChatGPT): plain rows, the open chat highlighted */
    .st-key-chat_new .stButton > button {
        padding: 0.5rem 1rem !important; font-size: 0.9rem !important;
    }
    .st-key-chat_new .stButton > button:disabled {
        opacity: 0.45 !important; transform: none !important; cursor: default !important;
    }
    .st-key-chat_list .stButton > button {
        background: transparent !important; box-shadow: none !important; transform: none !important;
        border-radius: 8px !important; padding: 0.4rem 0.7rem !important;
        color: #cbd5e1 !important; font-size: 0.85rem !important; font-weight: 500 !important;
        justify-content: flex-start !important; text-align: left !important;
    }
    .st-key-chat_list .stButton > button div,
    .st-key-chat_list .stButton > button p { justify-content: flex-start !important; text-align: left !important; }
    .st-key-chat_list .stButton > button:hover { background: rgba(255,255,255,0.06) !important; }
    .st-key-chat_list .stButton > button[kind="primary"] {
        background: rgba(99,102,241,0.22) !important; color: #f1f5f9 !important;
    }
    .st-key-chat_list [data-testid="stVerticalBlock"] { gap: 0.15rem !important; }

    /* Video info card */
    .video-info-card {
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.2rem 1.5rem;
        margin-bottom: 1.5rem;
        backdrop-filter: blur(20px);
    }
    .video-info-card h3 {
        color: #e2e8f0;
        margin: 0 0 0.4rem;
        font-size: 1.2rem;
        font-weight: 600;
    }
    .video-info-card .meta {
        color: #94a3b8;
        font-size: 0.85rem;
    }
    .video-info-card .meta span {
        margin-right: 1.2rem;
    }
    .lang-badge {
        display: inline-block;
        background: rgba(99,102,241,0.15);
        color: #a78bfa;
        padding: 2px 10px;
        border-radius: 20px;
        font-size: 0.8rem;
        font-weight: 500;
    }

    /* Spinner / status overrides */
    .stSpinner > div {
        border-top-color: #6366f1 !important;
    }

    /* Alerts and success */
    .stAlert {
        border-radius: 12px !important;
    }

    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}

    /* Divider */
    .custom-divider {
        height: 1px;
        background: linear-gradient(90deg, transparent, rgba(99,102,241,0.3), transparent);
        margin: 1.5rem 0;
    }

    /* ===== Summary Card ===== */
    .summary-card {
        background: linear-gradient(135deg, rgba(99,102,241,0.08), rgba(139,92,246,0.06));
        border: 1px solid rgba(99,102,241,0.2);
        border-radius: 16px;
        padding: 1.5rem 2rem;
        margin: 1rem 0;
        backdrop-filter: blur(20px);
        animation: fadeSlideIn 0.5s ease-out;
    }
    .summary-card h3 {
        color: #a78bfa;
        font-size: 1.1rem;
        font-weight: 600;
        margin-bottom: 0.8rem;
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .summary-card .summary-content {
        color: #cbd5e1;
        font-size: 0.95rem;
        line-height: 1.7;
    }
    .summary-card .summary-content ul {
        margin: 0.5rem 0;
        padding-left: 1.2rem;
    }
    .summary-card .summary-content li {
        margin-bottom: 0.3rem;
    }
    .summary-meta {
        margin-top: 0.8rem;
        padding-top: 0.6rem;
        border-top: 1px solid rgba(255,255,255,0.06);
        font-size: 0.8rem;
        color: #64748b;
        display: flex;
        gap: 1.5rem;
    }

    @keyframes fadeSlideIn {
        from { opacity: 0; transform: translateY(15px); }
        to { opacity: 1; transform: translateY(0); }
    }

    /* ===== Chat UI ===== */
    .chat-container {
        background: rgba(255,255,255,0.03);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.2rem 1.5rem;
        margin: 1rem 0;
        backdrop-filter: blur(20px);
    }
    .chat-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 1rem;
        padding-bottom: 0.8rem;
        border-bottom: 1px solid rgba(255,255,255,0.06);
    }
    .chat-header h3 {
        color: #e2e8f0;
        font-size: 1.05rem;
        font-weight: 600;
        margin: 0;
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .chat-header .hint {
        font-size: 0.8rem;
        color: #64748b;
    }

    /* Chat messages */
    .chat-messages {
        max-height: 400px;
        overflow-y: auto;
        padding: 0.5rem 0;
        margin-bottom: 1rem;
    }
    .chat-messages::-webkit-scrollbar {
        width: 5px;
    }
    .chat-messages::-webkit-scrollbar-track {
        background: rgba(255,255,255,0.02);
    }
    .chat-messages::-webkit-scrollbar-thumb {
        background: rgba(99,102,241,0.3);
        border-radius: 3px;
    }

    .chat-msg {
        margin-bottom: 1rem;
        animation: msgAppear 0.3s ease-out;
    }
    .chat-msg.user {
        text-align: right;
    }
    .chat-msg .msg-bubble {
        display: inline-block;
        max-width: 85%;
        padding: 0.8rem 1.2rem;
        border-radius: 14px;
        font-size: 0.93rem;
        line-height: 1.6;
        text-align: left;
    }
    .chat-msg.user .msg-bubble {
        background: linear-gradient(135deg, #6366f1, #7c3aed);
        color: white;
        border-bottom-right-radius: 4px;
    }
    .chat-msg.assistant .msg-bubble {
        background: rgba(255,255,255,0.06);
        border: 1px solid rgba(255,255,255,0.08);
        color: #cbd5e1;
        border-bottom-left-radius: 4px;
    }
    .chat-msg .msg-label {
        font-size: 0.72rem;
        color: #64748b;
        margin-bottom: 4px;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }

    @keyframes msgAppear {
        from { opacity: 0; transform: translateY(10px); }
        to { opacity: 1; transform: translateY(0); }
    }

    /* Number input overrides */
    .stNumberInput > div > div > input {
        background: rgba(255,255,255,0.06) !important;
        border: 1px solid rgba(99,102,241,0.3) !important;
        border-radius: 12px !important;
        color: #e2e8f0 !important;
        font-family: 'JetBrains Mono', monospace !important;
    }
    .stNumberInput label {
        color: #cbd5e1 !important;
        font-weight: 500 !important;
    }

    /* Chat input area */
    .stChatInput > div {
        background: rgba(255,255,255,0.06) !important;
        border: 1px solid rgba(99,102,241,0.3) !important;
        border-radius: 12px !important;
    }
    .stChatInput textarea {
        color: #e2e8f0 !important;
        font-family: 'Inter', sans-serif !important;
    }

    /* ===== Playlist Queue ===== */
    .playlist-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 0.8rem;
    }
    .playlist-header h3 { color: #e2e8f0; font-size: 1rem; font-weight: 600; margin: 0; }
    .playlist-header .pl-count { color: #64748b; font-size: 0.82rem; font-family: 'JetBrains Mono', monospace; }
    .playlist-queue {
        display: flex;
        gap: 12px;
        overflow-x: auto;
        padding: 4px 2px 10px;
    }
    .playlist-queue::-webkit-scrollbar { height: 4px; }
    .playlist-queue::-webkit-scrollbar-track { background: rgba(255,255,255,0.02); }
    .playlist-queue::-webkit-scrollbar-thumb { background: rgba(99,102,241,0.3); border-radius: 2px; }
    .pl-card {
        flex-shrink: 0;
        width: 155px;
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 10px;
        overflow: hidden;
        position: relative;
    }
    .pl-card.pl-current { border-color: #6366f1; box-shadow: 0 0 14px rgba(99,102,241,0.3); }
    .pl-card.pl-done { opacity: 0.4; }
    .pl-card img { width: 100%; aspect-ratio: 16/9; object-fit: cover; display: block; }
    .pl-card-body { padding: 6px 8px 8px; }
    .pl-card-title {
        font-size: 11px; color: #94a3b8; line-height: 1.4;
        display: -webkit-box; -webkit-line-clamp: 2;
        -webkit-box-orient: vertical; overflow: hidden;
    }
    .pl-card.pl-current .pl-card-title { color: #f1f5f9; }
    .pl-card-dur { font-size: 10px; color: #64748b; margin-top: 3px; font-family: 'JetBrains Mono', monospace; }
    .pl-badge {
        position: absolute; top: 4px; right: 4px;
        background: rgba(0,0,0,0.65); color: #f1f5f9;
        font-size: 10px; padding: 2px 5px; border-radius: 4px;
    }
    .pl-badge-playing { background: rgba(99,102,241,0.85) !important; }
    .st-key-pl_panel {
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 16px;
        padding: 1.2rem 1.5rem;
        margin-bottom: 1.5rem;
        gap: 0 !important;
    }
    .st-key-pl_queue {
        flex-wrap: nowrap !important;
        overflow-x: auto;
        overflow-y: hidden;
        padding: 4px 2px 10px;
    }
    .st-key-pl_queue::-webkit-scrollbar { height: 4px; }
    .st-key-pl_queue::-webkit-scrollbar-thumb { background: rgba(99,102,241,0.3); border-radius: 2px; }
    [class*="st-key-pl_card_"] { position: relative; flex-shrink: 0; }
    [class*="st-key-pl_card_"] .pl-card { width: 100%; transition: border-color .15s, transform .15s, opacity .15s; }
    /* The card's button: invisible, laid over the whole card, so the card is the button */
    [class*="st-key-pl_go_"] { position: absolute !important; inset: 0; z-index: 2; margin: 0 !important; }
    [class*="st-key-pl_go_"] .stButton,
    [class*="st-key-pl_go_"] .stButton > div,
    [class*="st-key-pl_go_"] button {
        width: 100% !important; height: 100% !important; min-height: 0 !important;
    }
    [class*="st-key-pl_go_"] button {
        opacity: 0 !important; cursor: pointer !important; padding: 0 !important;
    }
    [class*="st-key-pl_card_"]:has([class*="st-key-pl_go_"]:hover) .pl-card {
        border-color: rgba(99,102,241,0.7); transform: translateY(-2px); opacity: 1;
    }

    /* The Visual Timeline / Full Transcript panels quietly refresh themselves to
       follow the pause point. Streamlit dims anything that is mid-refresh, which
       showed up as the panels flickering between faded and sharp — so keep these
       two panels at full opacity while they refresh. */
    [class*="st-key-live_panel"],
    [class*="st-key-live_panel"] *,
    [data-stale="true"]:has([class*="st-key-live_panel"]) {
        opacity: 1 !important;
        transition: none !important;
    }
</style>
""", unsafe_allow_html=True)


# ---------- Helper Functions ----------

def extract_video_id(url: str) -> str | None:
    """Extract YouTube video ID from URL."""
    patterns = [
        r'(?:v=)([0-9A-Za-z_-]{11})',
        r'(?:youtu\.be/)([0-9A-Za-z_-]{11})',
        r'(?:embed/)([0-9A-Za-z_-]{11})',
        r'(?:shorts/)([0-9A-Za-z_-]{11})',
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def format_duration(seconds: int) -> str:
    """Format seconds to MM:SS or HH:MM:SS."""
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def rerun_fragment() -> None:
    """Re-run only the current fragment (so the video player isn't touched).

    st.rerun() defaults to scope="app" and re-runs the whole page. Fragment scope
    is only legal during a fragment rerun; if Streamlit says otherwise, fall back
    to a normal rerun rather than crashing.
    """
    try:
        st.rerun(scope="fragment")
    except st.errors.StreamlitAPIException:
        st.rerun()


def get_session_id() -> str:
    """Per-browser-session id, so the backend keeps one pause point per user."""
    if "sid" not in st.session_state:
        st.session_state.sid = uuid.uuid4().hex
    return st.session_state.sid


def backend_get_pause(timeout: float = 3) -> float | None:
    """Live pause time (seconds) the player last reported for THIS session."""
    try:
        r = requests.get(f"{BACKEND_URL}/api/get_pause",
                         params={"sid": get_session_id()}, timeout=timeout)
        return r.json().get("time") if r.status_code == 200 else None
    except Exception:
        return None


def backend_clear_pause(timeout: float = 3) -> None:
    """Forget this session's stored pause point (e.g. when a new video loads)."""
    try:
        requests.post(f"{BACKEND_URL}/api/set_pause",
                      json={"time": None, "sid": get_session_id()}, timeout=timeout)
    except Exception:
        pass


def fetch_chats(video_id: str | None) -> list[dict]:
    """Saved chats about this video, most recently used first ([] if none or unreachable)."""
    if not video_id:
        return []
    try:
        r = requests.get(f"{BACKEND_URL}/api/chats", params={"video_id": video_id}, timeout=5)
        return r.json().get("chats", []) if r.status_code == 200 else []
    except Exception:
        return []


def open_chat(video_id: str, chat: dict) -> None:
    """Load a saved chat into the chat box; new questions continue it."""
    try:
        r = requests.get(f"{BACKEND_URL}/api/chats/messages",
                         params={"video_id": video_id, "chat_id": chat["chat_id"]}, timeout=5)
        saved = r.json().get("messages", []) if r.status_code == 200 else []
    except Exception:
        saved = []
    history = history_from_saved(saved)
    for m in history:                     # show each answer's saved 👍/👎
        if m.get("mid") and m.get("feedback") is not None:
            st.session_state[f"fb_{m['mid']}"] = m["feedback"]
    st.session_state.chat_history = history
    st.session_state.chat_id = chat["chat_id"]
    st.session_state.chat_resumed_at = chat.get("last_at")


def start_new_chat() -> None:
    """An empty chat for the same video; earlier chats stay saved under Past chats."""
    st.session_state.chat_history = []
    st.session_state.chat_id = uuid.uuid4().hex
    st.session_state.chat_resumed_at = None


def open_latest_chat(video_id: str) -> None:
    """When a video loads, continue its most recent chat (or start a new one)."""
    chats = fetch_chats(video_id)
    if chats:
        open_chat(video_id, chats[0])
    else:
        start_new_chat()


def render_visual_timeline(visual_segments: list, query: str = "") -> None:
    """Render the searchable visual timeline; each ▶ time jumps the video there."""
    q = query.strip().lower()
    matches = [v for v in visual_segments
               if not q or q in f"{v.get('label', '')} {v.get('description', '')}".lower()]
    if matches:
        st.iframe(timeline_html(matches), height="content")
    else:
        st.caption("No visual moments match your search." if q else "No visual content detected for this video.")


def is_playlist_url(url: str) -> bool:
    """
    Return True if the URL points to a real YouTube playlist.

    Auto-generated "radio"/"mix" lists (IDs starting with RD, e.g. RDOikOgyDeOQw
    appended when you click a song) are NOT real playlists — yt-dlp can't
    enumerate them — so we treat those as a single video instead.
    """
    if not url or "list=" not in url:
        return False
    if not ("youtube.com" in url or "youtu.be" in url):
        return False
    match = re.search(r"list=([A-Za-z0-9_-]+)", url)
    if match and match.group(1).startswith("RD"):
        return False  # radio / auto-mix — handle as a single video
    return True


def _json_for_script(obj) -> str:
    """json.dumps that is safe to drop inside an inline <script> block
    (a transcript containing '</script>' or '<!--' must not end the script)."""
    return (json.dumps(obj)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


def build_player_html(video_id: str, segments: list, title: str, words: list = None,
                      backend_url: str = "http://localhost:8011", sid: str = "default") -> str:
    """
    Build a self-contained HTML page with side-by-side layout:
    - LEFT: YouTube video player + status bar
    - RIGHT: Live transcript that reveals each word as it is spoken
    Sends postMessage to Streamlit parent on pause with current timestamp.
    """
    segments_json = _json_for_script(segments)
    words_json = _json_for_script(words or [])
    sid_json = _json_for_script(sid)

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{
                font-family: 'Inter', sans-serif;
                background: transparent;
                color: #e2e8f0;
                overflow: hidden;
            }}

            /* ===== Side-by-side Layout ===== */
            .main-layout {{
                display: grid;
                grid-template-columns: 1fr 1fr;
                gap: 20px;
                height: 100vh;
                padding: 8px;
            }}

            /* Left Column: Video + Status */
            .left-column {{
                display: flex;
                flex-direction: column;
                gap: 12px;
                min-width: 0;
            }}

            /* Right Column: Transcript */
            .right-column {{
                display: flex;
                flex-direction: column;
                gap: 10px;
                min-width: 0;
                min-height: 0;
            }}

            /* Video Player */
            .player-section {{
                width: 100%;
                border-radius: 14px;
                overflow: hidden;
                box-shadow: 0 8px 32px rgba(0,0,0,0.4);
                background: #000;
                flex-shrink: 0;
            }}
            .player-section iframe {{
                width: 100%;
                aspect-ratio: 16/9;
                display: block;
            }}

            /* Status Bar */
            .status-bar {{
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 10px 16px;
                background: rgba(255,255,255,0.04);
                border: 1px solid rgba(255,255,255,0.06);
                border-radius: 10px;
                font-size: 12px;
                flex-shrink: 0;
            }}
            .status-indicator {{
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            .status-dot {{
                width: 8px;
                height: 8px;
                border-radius: 50%;
                background: #22c55e;
                animation: pulse-dot 2s ease-in-out infinite;
            }}
            .status-dot.paused {{
                background: #f59e0b;
                animation: none;
            }}
            @keyframes pulse-dot {{
                0%, 100% {{ opacity: 1; }}
                50% {{ opacity: 0.4; }}
            }}
            .current-time {{
                font-family: 'JetBrains Mono', monospace;
                color: #a78bfa;
                font-weight: 500;
                font-size: 13px;
            }}

            /* Transcript Panel */
            .transcript-panel {{
                background: rgba(255,255,255,0.03);
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 14px;
                display: flex;
                flex-direction: column;
                overflow: hidden;
                flex: 1;
                min-height: 0;
            }}

            .transcript-header {{
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 14px 18px 10px;
                flex-shrink: 0;
                border-bottom: 1px solid rgba(255,255,255,0.06);
            }}
            .transcript-header h3 {{
                font-size: 15px;
                font-weight: 600;
                color: #cbd5e1;
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            .segment-counter {{
                font-size: 11px;
                color: #64748b;
                font-family: 'JetBrains Mono', monospace;
            }}

            /* Waiting message */
            .waiting-msg {{
                text-align: center;
                padding: 50px 20px;
                color: #64748b;
                font-size: 14px;
                animation: waiting-pulse 2.5s ease-in-out infinite;
            }}
            .waiting-msg .icon {{
                font-size: 2.2rem;
                margin-bottom: 10px;
            }}
            @keyframes waiting-pulse {{
                0%, 100% {{ opacity: 0.5; }}
                50% {{ opacity: 1; }}
            }}

            .transcript-container {{
                padding: 6px 8px;
                overflow-y: auto;
                scroll-behavior: smooth;
                flex: 1;
                min-height: 0;
            }}
            /* Scrollbar styling */
            .transcript-container::-webkit-scrollbar {{
                width: 5px;
            }}
            .transcript-container::-webkit-scrollbar-track {{
                background: rgba(255,255,255,0.02);
                border-radius: 3px;
            }}
            .transcript-container::-webkit-scrollbar-thumb {{
                background: rgba(99,102,241,0.3);
                border-radius: 3px;
            }}
            .transcript-container::-webkit-scrollbar-thumb:hover {{
                background: rgba(99,102,241,0.5);
            }}

            /* Word-row — hidden until its first word is spoken */
            .word-row {{
                display: none;
                gap: 10px;
                padding: 7px 12px;
                border-radius: 8px;
                margin-bottom: 2px;
                border-left: 3px solid transparent;
                transition: background 0.3s ease, border-color 0.3s ease;
            }}
            .word-row.row-visible {{
                display: flex;
                align-items: baseline;
            }}
            .word-row.row-active {{
                background: rgba(99, 102, 241, 0.12);
                border-left-color: #6366f1;
                box-shadow: 0 0 20px rgba(99,102,241,0.08);
            }}
            .word-row.row-past {{
                opacity: 0.55;
                border-left-color: rgba(99,102,241,0.12);
            }}

            .timestamp {{
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                color: #6366f1;
                font-weight: 500;
                min-width: 46px;
                padding-top: 2px;
                flex-shrink: 0;
            }}
            .word-row.row-active .timestamp {{
                color: #a78bfa;
            }}

            .words-content {{
                font-size: 13px;
                line-height: 1.7;
                color: #94a3b8;
                flex: 1;
            }}
            .word-row.row-active .words-content {{
                color: #f1f5f9;
            }}

            /* Each word starts invisible; fades in when revealed */
            .w {{
                display: inline;
                opacity: 0;
                transition: opacity 0.18s ease;
            }}
            .w.w-shown {{
                opacity: 1;
            }}

            /* No transcript fallback */
            .no-transcript {{
                text-align: center;
                padding: 40px 20px;
                color: #64748b;
            }}

            /* Pause notification banner */
            .pause-banner {{
                display: none;
                align-items: center;
                justify-content: center;
                gap: 10px;
                padding: 10px 16px;
                background: linear-gradient(135deg, rgba(99,102,241,0.15), rgba(139,92,246,0.1));
                border: 1px solid rgba(99,102,241,0.3);
                border-radius: 10px;
                font-size: 13px;
                color: #a78bfa;
                animation: fadeSlideIn 0.4s ease-out;
                flex-shrink: 0;
            }}
            .pause-banner.visible {{
                display: flex;
            }}
            @keyframes fadeSlideIn {{
                from {{ opacity: 0; transform: translateY(-10px); }}
                to {{ opacity: 1; transform: translateY(0); }}
            }}
        </style>
    </head>
    <body>
        <div class="main-layout">
            <!-- LEFT: Video + Status -->
            <div class="left-column">
                <div class="player-section">
                    <div id="player"></div>
                </div>
                <div class="status-bar">
                    <div class="status-indicator">
                        <div class="status-dot paused" id="statusDot"></div>
                        <span id="statusText" style="color: #94a3b8;">Press play — transcript will appear live</span>
                    </div>
                    <div class="current-time" id="currentTime">00:00</div>
                </div>
                <div class="pause-banner" id="pauseBanner">
                    ⏸️ Video paused at <strong id="pauseTimeDisplay">00:00</strong> — Use the chatbot below to get a summary & ask questions!
                </div>
            </div>

            <!-- RIGHT: Transcript -->
            <div class="right-column">
                <div class="transcript-panel">
                    <div class="transcript-header">
                        <h3>📝 Live Transcript</h3>
                        <span class="segment-counter" id="segmentCounter">0 / {len(words or segments)} words</span>
                    </div>
                    <div class="transcript-container" id="transcriptContainer">
                        <div class="waiting-msg" id="waitingMsg">
                            <div class="icon">▶️</div>
                            <div>Play the video — transcript appears here live</div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- YouTube IFrame API -->
        <script>
            var tag = document.createElement('script');
            tag.src = "https://www.youtube.com/iframe_api";
            var firstScriptTag = document.getElementsByTagName('script')[0];
            firstScriptTag.parentNode.insertBefore(tag, firstScriptTag);

            var player;
            var segments = {segments_json};
            var words = {words_json};

            // Group words into display rows of 8 for layout; fall back to segment-based rows
            var ROW_SIZE = 8;
            var rows = [];          // {{words:[...], start, end, rowIndex}}
            var wordMeta = [];      // per-word: {{start, rowIndex, wordIndex}}

            (function buildRows() {{
                var source = words.length > 0 ? null : segments; // prefer words
                if (words.length > 0) {{
                    // Build rows from word-level data
                    for (var i = 0; i < words.length; i += ROW_SIZE) {{
                        var chunk = words.slice(i, i + ROW_SIZE);
                        rows.push({{
                            words: chunk,
                            start: chunk[0].start,
                            end: chunk[chunk.length - 1].end
                        }});
                    }}
                    words.forEach(function(w, i) {{
                        wordMeta.push({{start: w.start, rowIndex: Math.floor(i / ROW_SIZE), wordIndex: i}});
                    }});
                }} else {{
                    // Fall back: YouTube captions are PHRASE-level (one start time per
                    // line, no per-word timing). Faking even word-by-word timing makes
                    // words drift out of sync with speech, so instead we reveal the whole
                    // line together the instant its real caption start time arrives — like
                    // normal subtitles. This stays accurately synced at the line level.
                    // (True per-word sync only exists when the transcript came from
                    // Deepgram, which supplies real word timestamps — handled above.)
                    segments.forEach(function(seg, si) {{
                        var toks = seg.text.split(' ').filter(function(t){{ return t.length > 0; }});
                        var spreadEnd = (si < segments.length - 1)
                            ? segments[si + 1].start
                            : seg.end;
                        // All words in the line share the line's real start time → they
                        // appear together exactly when the line is spoken.
                        var fakeWords = toks.map(function(t) {{
                            return {{ word: t, start: seg.start, end: spreadEnd }};
                        }});
                        var globalOffset = wordMeta.length;
                        fakeWords.forEach(function(w, wi) {{
                            wordMeta.push({{start: w.start, rowIndex: si, wordIndex: globalOffset + wi}});
                        }});
                        rows.push({{words: fakeWords, start: seg.start, end: spreadEnd}});
                    }});
                }}
            }})();

            var wordEls = [];       // cached <span> per word (filled in buildRowElements)
            var rowEls = [];        // cached row <div> per row
            var lastActiveRow = -1;
            var userScrolling = false;
            var userScrollTimeout = null;
            var lastPauseTime = 0;

            function onYouTubeIframeAPIReady() {{
                player = new YT.Player('player', {{
                    videoId: '{video_id}',
                    playerVars: {{
                        'autoplay': 0,
                        'modestbranding': 1,
                        'rel': 0,
                        'fs': 1,
                        'cc_load_policy': 0,
                        'enablejsapi': 1,
                        'origin': window.location.ancestorOrigins
                            ? (window.location.ancestorOrigins[0] || window.location.origin)
                            : window.location.origin,
                    }},
                    events: {{
                        'onReady': onPlayerReady,
                        'onStateChange': onPlayerStateChange,
                    }}
                }});
            }}

            function onPlayerReady(event) {{
                buildRowElements();
                setupScrollDetection();
                startTracking();
            }}

            function setupScrollDetection() {{
                var container = document.getElementById('transcriptContainer');
                container.addEventListener('wheel', function() {{
                    userScrolling = true;
                    clearTimeout(userScrollTimeout);
                    userScrollTimeout = setTimeout(function() {{ userScrolling = false; }}, 4000);
                }});
                container.addEventListener('touchmove', function() {{
                    userScrolling = true;
                    clearTimeout(userScrollTimeout);
                    userScrollTimeout = setTimeout(function() {{ userScrolling = false; }}, 4000);
                }});
            }}

            function onPlayerStateChange(event) {{
                var dot = document.getElementById('statusDot');
                var text = document.getElementById('statusText');
                var banner = document.getElementById('pauseBanner');

                if (event.data === YT.PlayerState.PLAYING) {{
                    dot.className = 'status-dot';
                    text.textContent = 'Playing — transcript syncing live...';
                    text.style.color = '#22c55e';
                    banner.className = 'pause-banner';
                    var wm = document.getElementById('waitingMsg');
                    if (wm) wm.style.display = 'none';
                }} else if (event.data === YT.PlayerState.PAUSED) {{
                    var currentTime = player.getCurrentTime();
                    lastPauseTime = currentTime;
                    dot.className = 'status-dot paused';
                    text.textContent = 'Paused';
                    text.style.color = '#f59e0b';
                    document.getElementById('pauseTimeDisplay').textContent = formatTime(currentTime);
                    banner.className = 'pause-banner visible';
                    window.parent.postMessage({{ type: 'youtube_paused', time: currentTime }}, '*');
                    // Store pause time in backend so Streamlit can read it without postMessage
                    fetch('{backend_url}/api/set_pause', {{
                        method: 'POST',
                        headers: {{'Content-Type': 'application/json'}},
                        body: JSON.stringify({{time: currentTime, sid: {sid_json}}})
                    }}).catch(function() {{}});
                }} else if (event.data === YT.PlayerState.ENDED) {{
                    dot.className = 'status-dot paused';
                    text.textContent = 'Video ended';
                    text.style.color = '#94a3b8';
                    banner.className = 'pause-banner';
                    window.parent.postMessage({{ type: 'youtube_ended', time: player.getDuration() }}, '*');
                }}
            }}

            // The "Sources" links under chat answers ask the player to jump to a moment.
            window.addEventListener('message', function(e) {{
                var d = e.data;
                if (d && d.type === 'yt_seek' && typeof d.time === 'number' && player && player.seekTo) {{
                    player.seekTo(d.time, true);
                }}
            }});

            function buildRowElements() {{
                var container = document.getElementById('transcriptContainer');
                if (rows.length === 0) {{
                    container.innerHTML = '<div class="no-transcript">No transcript found.</div>';
                    return;
                }}
                rows.forEach(function(row, ri) {{
                    var rowDiv = document.createElement('div');
                    rowDiv.className = 'word-row';
                    rowDiv.id = 'row-' + ri;

                    var ts = document.createElement('span');
                    ts.className = 'timestamp';
                    ts.textContent = formatTime(row.start);
                    rowDiv.appendChild(ts);

                    var content = document.createElement('span');
                    content.className = 'words-content';

                    var globalBase = 0;
                    for (var r = 0; r < ri; r++) {{ globalBase += rows[r].words.length; }}

                    row.words.forEach(function(w, wi) {{
                        var wSpan = document.createElement('span');
                        wSpan.className = 'w';
                        wSpan.id = 'w-' + (globalBase + wi);
                        // Add space before every word except the first
                        wSpan.textContent = (wi === 0 ? '' : ' ') + w.word;
                        wordEls[globalBase + wi] = wSpan;
                        content.appendChild(wSpan);
                    }});

                    rowDiv.appendChild(content);

                    // Click → seek to this row's start time
                    rowDiv.addEventListener('click', (function(start) {{
                        return function() {{
                            if (player && player.seekTo) {{
                                player.seekTo(start, true);
                                player.playVideo();
                                userScrolling = false;
                                clearTimeout(userScrollTimeout);
                            }}
                        }};
                    }})(row.start));

                    rowEls[ri] = rowDiv;
                    container.appendChild(rowDiv);
                }});
            }}

            function startTracking() {{
                setInterval(function() {{
                    if (!player || !player.getCurrentTime) return;
                    var time = player.getCurrentTime();
                    updateTimeDisplay(time);
                    syncTranscript(time);
                }}, 100); // 100 ms for smooth word-by-word feel
            }}

            function syncTranscript(time) {{
                var activeRow = -1;
                var shownWords = 0;

                // Reveal words that have been spoken — and HIDE the ones that haven't
                // (so seeking backwards doesn't leave future text on screen).
                wordMeta.forEach(function(wm) {{
                    var el = wordEls[wm.wordIndex];
                    if (!el) return;
                    var spoken = time >= wm.start;
                    if (spoken !== el.classList.contains('w-shown')) {{
                        el.classList.toggle('w-shown', spoken);
                        if (spoken) {{
                            // Hide waiting message on first word reveal
                            var waiting = document.getElementById('waitingMsg');
                            if (waiting) waiting.style.display = 'none';
                        }}
                    }}
                    if (spoken) shownWords++;
                }});

                // Update row visibility and active/past state (both directions)
                rows.forEach(function(row, ri) {{
                    var rowEl = rowEls[ri];
                    if (!rowEl) return;
                    var cls;
                    if (time < row.start) {{
                        cls = 'word-row';                              // not spoken yet → hidden
                    }} else if (time <= row.end + 0.5) {{
                        cls = 'word-row row-visible row-active';
                        activeRow = ri;
                    }} else {{
                        cls = 'word-row row-visible row-past';
                    }}
                    if (rowEl.className !== cls) rowEl.className = cls;
                }});

                // Auto-scroll to active row when it changes
                if (activeRow >= 0 && activeRow !== lastActiveRow && !userScrolling) {{
                    lastActiveRow = activeRow;
                    var activeEl = document.getElementById('row-' + activeRow);
                    if (activeEl) {{
                        activeEl.scrollIntoView({{ behavior: 'smooth', block: 'nearest' }});
                    }}
                }} else if (activeRow >= 0) {{
                    lastActiveRow = activeRow;
                }}

                var counter = document.getElementById('segmentCounter');
                counter.textContent = shownWords + ' / ' + wordMeta.length + ' words';
            }}

            function updateTimeDisplay(time) {{
                document.getElementById('currentTime').textContent = formatTime(time);
            }}

            function formatTime(seconds) {{
                var h = Math.floor(seconds / 3600);
                var m = Math.floor((seconds % 3600) / 60);
                var s = Math.floor(seconds % 60);
                if (h > 0) return String(h) + ':' + String(m).padStart(2,'0') + ':' + String(s).padStart(2,'0');
                return String(m).padStart(2,'0') + ':' + String(s).padStart(2,'0');
            }}

            function escapeText(text) {{
                var d = document.createElement('div');
                d.textContent = text;
                return d.innerHTML;
            }}
        </script>
    </body>
    </html>
    """


def render_chat_messages(chat_history: list) -> str:
    """Render chat messages as HTML."""
    if not chat_history:
        return ""

    html_parts = []
    for msg in chat_history:
        role = msg["role"]
        content = msg["content"]
        # Escape HTML characters for safety
        content_escaped = content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        # Convert newlines and markdown-style bullets to HTML
        content_html = content_escaped.replace("\n", "<br>")

        if role == "user":
            label = "You"
            html_parts.append(f'''
                <div class="chat-msg user">
                    <div class="msg-label">{label}</div>
                    <div class="msg-bubble">{content_html}</div>
                </div>
            ''')
        else:
            label = "AI Tutor"
            html_parts.append(f'''
                <div class="chat-msg assistant">
                    <div class="msg-label">{label}</div>
                    <div class="msg-bubble">{content_html}</div>
                </div>
            ''')

    return "".join(html_parts)


# ---------- Session State Initialization ----------
if "transcript_data" not in st.session_state:
    st.session_state.transcript_data = None
if "video_id" not in st.session_state:
    st.session_state.video_id = None
if "video_title" not in st.session_state:
    st.session_state.video_title = None
if "video_duration" not in st.session_state:
    st.session_state.video_duration = 0
if "detected_language" not in st.session_state:
    st.session_state.detected_language = None
if "is_loading" not in st.session_state:
    st.session_state.is_loading = False
if "full_text" not in st.session_state:
    st.session_state.full_text = ""
if "words_data" not in st.session_state:
    st.session_state.words_data = []
if "visual_segments" not in st.session_state:
    st.session_state.visual_segments = []
if "notes_pdf" not in st.session_state:
    st.session_state.notes_pdf = None
if "from_cache" not in st.session_state:
    st.session_state.from_cache = False       # this video was loaded from the saved copy
if "cached_at" not in st.session_state:
    st.session_state.cached_at = None
if "load_notices" not in st.session_state:
    st.session_state.load_notices = []         # plain-language warnings from the last load
if "retranscribe" not in st.session_state:
    st.session_state.retranscribe = False     # the "Re-transcribe" button was pressed
if "force_refresh" not in st.session_state:
    st.session_state.force_refresh = False
if "summary_check" not in st.session_state:
    st.session_state.summary_check = None     # fact-check result for the current summary
if "check_pending" not in st.session_state:
    st.session_state.check_pending = False    # summary shown; its fact-check still to run
if "summary_event_id" not in st.session_state:
    st.session_state.summary_event_id = None  # audit row of the current summary

# RAG Chatbot state
if "pause_time" not in st.session_state:
    st.session_state.pause_time = None
if "summary" not in st.session_state:
    st.session_state.summary = None
    st.session_state.check_pending = False
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "chat_id" not in st.session_state:
    st.session_state.chat_id = uuid.uuid4().hex   # the saved conversation new questions go into
if "chat_resumed_at" not in st.session_state:
    st.session_state.chat_resumed_at = None       # when the reopened chat was last used
if "chatbot_active" not in st.session_state:
    st.session_state.chatbot_active = False
if "summary_loading" not in st.session_state:
    st.session_state.summary_loading = False

# Playlist state
if "playlist_videos" not in st.session_state:
    st.session_state.playlist_videos = []
if "playlist_index" not in st.session_state:
    st.session_state.playlist_index = 0
if "is_playlist" not in st.session_state:
    st.session_state.is_playlist = False
if "playlist_title" not in st.session_state:
    st.session_state.playlist_title = ""
if "pending_next" not in st.session_state:
    st.session_state.pending_next = False
if "load_error" not in st.session_state:
    st.session_state.load_error = None


# ---------- UI Layout ----------

# Header
st.markdown("""
<div class="main-header">
    <h1>🎬 YouTube Smart Chatbot</h1>
    <p>Paste a YouTube video or playlist URL • Real-time transcription • Pause for AI summary & ask doubts</p>
</div>
""", unsafe_allow_html=True)
st.page_link("pages/Audit_Trail.py", label="📜 Audit trail & saved videos")

# URL Input Section
col_input, col_btn = st.columns([4, 1])

with col_input:
    url_input = st.text_input(
        "🔗 YouTube URL",
        placeholder="https://www.youtube.com/watch?v=...  or  playlist?list=...",
        label_visibility="collapsed",
        key="url_input",
    )

with col_btn:
    _btn_label = "📋 Load Playlist" if is_playlist_url(url_input) else "🚀 Transcribe"
    load_clicked = st.button(_btn_label, use_container_width=True, key="load_btn")


# ---------- Handle Load & Transcribe ----------

# Determine the URL to transcribe this render cycle
_url_to_transcribe: str | None = None

if load_clicked and url_input:
    if is_playlist_url(url_input):
        # ── Playlist: fetch metadata, then transcribe first video ─────────────
        st.session_state.is_playlist = True
        st.session_state.transcript_data = None
        st.session_state.pause_time = None
        st.session_state.summary = None
        st.session_state.check_pending = False
        st.session_state.chat_history = []
        st.session_state.chatbot_active = False
        with st.spinner("📋 Fetching playlist…"):
            try:
                pl_resp = requests.post(
                    f"{BACKEND_URL}/api/playlist",
                    json={"url": url_input},
                    timeout=60,
                )
                if pl_resp.status_code == 200:
                    pl_data = pl_resp.json()
                    st.session_state.playlist_videos = pl_data["videos"]
                    st.session_state.playlist_title = pl_data["playlist_title"]
                    st.session_state.playlist_skipped = pl_data.get("skipped", 0)
                    st.session_state.playlist_index = 0
                    if pl_data["videos"]:
                        _url_to_transcribe = pl_data["videos"][0]["url"]
                    else:
                        st.error("❌ Playlist is empty or no videos could be loaded.")
                else:
                    _pl_detail = pl_resp.json().get('detail', 'Unknown')
                    if pl_resp.status_code == 429:
                        st.warning(f"⏳ {_pl_detail}")
                    else:
                        st.error(f"❌ Playlist error: {_pl_detail}")
            except requests.exceptions.ConnectionError:
                st.error(f"❌ Cannot connect to backend at {BACKEND_URL}. Make sure FastAPI is running.")
            except Exception as e:
                st.error(f"❌ Could not load playlist: {str(e)}")
    else:
        # ── Single video ──────────────────────────────────────────────────────
        st.session_state.is_playlist = False
        st.session_state.playlist_videos = []
        st.session_state.playlist_title = ""
        _url_to_transcribe = url_input

elif st.session_state.retranscribe and st.session_state.video_id:
    # ── "Re-transcribe" button: ignore the saved copy and do the work again ───
    st.session_state.retranscribe = False
    st.session_state.force_refresh = True
    _url_to_transcribe = f"https://www.youtube.com/watch?v={st.session_state.video_id}"

elif st.session_state.pending_next:
    # ── Playlist skip / next (triggered by the Next button) ──────────────────
    st.session_state.pending_next = False
    idx = st.session_state.playlist_index
    if 0 <= idx < len(st.session_state.playlist_videos):
        _url_to_transcribe = st.session_state.playlist_videos[idx]["url"]

# ── Common transcription block ────────────────────────────────────────────────
if _url_to_transcribe:
    video_id = extract_video_id(_url_to_transcribe)
    if not video_id:
        st.error("❌ Invalid YouTube URL. Please paste a valid YouTube video link.")
    else:
        st.session_state.is_loading = True
        st.session_state.load_error = None
        st.session_state.load_notices = []
        st.session_state.transcript_data = None
        st.session_state.visual_segments = []
        st.session_state.notes_pdf = None
        st.session_state.notes_notices = []
        st.session_state.pause_time = None
        st.session_state.summary = None
        st.session_state.check_pending = False
        st.session_state.chat_history = []
        st.session_state.chatbot_active = False
        backend_clear_pause(timeout=2)

        # The backend picks the fastest route per video (YouTube captions, or audio
        # download + Deepgram when there are none) and watches the video with Gemini
        # at the same time — so describe that honestly instead of fixed "steps".
        progress_container = st.empty()
        with progress_container.container():
            st.markdown("---")
            st.info(
                "⏳ **Loading video…** reading captions (or transcribing the audio if "
                "there are none) while the AI watches the video for on-screen visuals. "
                "This can take up to a minute for longer videos."
            )

        _refresh = bool(st.session_state.force_refresh)
        st.session_state.force_refresh = False
        try:
            with st.spinner(""):
                response = requests.post(
                    f"{BACKEND_URL}/api/transcribe",
                    json={"url": _url_to_transcribe, "refresh": _refresh, "sid": get_session_id()},
                    timeout=600,
                )

            if response.status_code == 200:
                data = response.json()
                backend_clear_pause()
                st.session_state.transcript_data = data["segments"]
                st.session_state.words_data = data.get("words", [])
                st.session_state.visual_segments = data.get("visual_segments", [])
                st.session_state.video_id = data["video_id"]
                st.session_state.video_title = data["title"]
                st.session_state.video_duration = data["duration"]
                st.session_state.detected_language = data["detected_language"]
                st.session_state.full_text = data["full_text"]
                st.session_state.from_cache = bool(data.get("from_cache"))
                st.session_state.cached_at = data.get("cached_at")
                st.session_state.load_notices = data.get("notices") or []
                open_latest_chat(data["video_id"])     # pick up where the viewer left off
                st.session_state.is_loading = False
                progress_container.empty()
                st.rerun()
            else:
                error_detail = response.json().get("detail", "Unknown error")
                progress_container.empty()
                # Persist the error (shown further down with a "skip" button for
                # playlists) so a failing video never strands the user. A usage limit
                # (429) is shown as a plain-words warning, not a "backend error".
                st.session_state.load_error = (f"⏳ {error_detail}" if response.status_code == 429
                                               else f"Backend error: {error_detail}")
                st.session_state.is_loading = False

        except requests.exceptions.ConnectionError:
            st.error(f"❌ Cannot connect to backend at {BACKEND_URL}. Make sure FastAPI is running.")
            st.session_state.is_loading = False
        except requests.exceptions.Timeout:
            st.error("❌ Request timed out. The video might be too long.")
            st.session_state.is_loading = False
        except Exception as e:
            st.error(f"❌ Unexpected error: {str(e)}")
            st.session_state.is_loading = False


# ---------- Playlist Queue Panel ----------
def go_to_playlist_video(i: int) -> None:
    """Open video number i of the playlist (Next, Skip, or a click on its card)."""
    st.session_state.playlist_index = i
    st.session_state.pending_next = True          # the next run loads it
    st.session_state.load_error = None
    st.session_state.transcript_data = None
    st.session_state.visual_segments = []
    st.session_state.pause_time = None
    st.session_state.summary = None
    st.session_state.check_pending = False
    st.session_state.chat_history = []
    st.session_state.chatbot_active = False


if st.session_state.is_playlist and st.session_state.playlist_videos:
    videos = st.session_state.playlist_videos
    idx = st.session_state.playlist_index
    total = len(videos)

    # Each card is its own small block with an invisible button laid over it (see the
    # .st-key-pl_card CSS), so clicking anywhere on a card opens that video.
    with st.container(key="pl_panel"):
        st.markdown(f"""
        <div class="playlist-header">
            <h3>📋 {html_escape(st.session_state.playlist_title or "")}</h3>
            <span class="pl-count">Video {idx + 1} / {total}</span>
        </div>""", unsafe_allow_html=True)
        with st.container(key="pl_queue", horizontal=True, gap="small"):
            for i, v in enumerate(videos):
                if i < idx:
                    status_class = "pl-card pl-done"
                    badge = '<span class="pl-badge">✓</span>'
                elif i == idx:
                    status_class = "pl-card pl-current"
                    badge = '<span class="pl-badge pl-badge-playing">▶ Now</span>'
                else:
                    status_class = "pl-card"
                    badge = f'<span class="pl-badge">{i + 1}</span>'

                dur_str = format_duration(v["duration"]) if v.get("duration") else "--:--"
                thumb = v.get("thumbnail") or f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg"
                with st.container(key=f"pl_card_{i}", width=155, gap=None):
                    st.markdown(f"""
                    <div class="{status_class}">
                        {badge}
                        <img src="{html_escape(thumb)}" alt="" loading="lazy">
                        <div class="pl-card-body">
                            <div class="pl-card-title">{html_escape(v["title"])}</div>
                            <div class="pl-card-dur">{dur_str}</div>
                        </div>
                    </div>""", unsafe_allow_html=True)
                    if i != idx and not st.session_state.is_loading:
                        st.button(f"Play {v['title']}", key=f"pl_go_{i}",
                                  on_click=go_to_playlist_video, args=(i,))
    _skipped_n = st.session_state.get("playlist_skipped", 0)
    if _skipped_n:
        st.caption(f"ℹ️ {_skipped_n} private, deleted or unavailable "
                   f"video{'s' if _skipped_n != 1 else ''} in this playlist "
                   f"{'were' if _skipped_n != 1 else 'was'} skipped.")


# ---------- Load error (+ skip to next video in a playlist) ----------
if st.session_state.load_error:
    if st.session_state.load_error.startswith("⏳"):
        st.warning(st.session_state.load_error)
    else:
        st.error(f"❌ {st.session_state.load_error}")
    _fail_idx = st.session_state.playlist_index + 1
    if st.session_state.is_playlist and _fail_idx < len(st.session_state.playlist_videos):
        _, _skip_col, _ = st.columns([1, 2, 1])
        with _skip_col:
            st.button("⏭️ Skip this video → next in playlist", use_container_width=True,
                      key="skip_failed_btn", on_click=go_to_playlist_video, args=(_fail_idx,))


# ---------- Display Video + Transcript ----------
# Render once a transcription has completed — transcript_data is a list (possibly
# empty for a no-speech video that only has visual segments), so check `is not None`
# rather than truthiness, otherwise visuals-only videos would show a blank page.
if st.session_state.transcript_data is not None and st.session_state.video_id:

    # Video info card
    duration_str = format_duration(st.session_state.video_duration)
    lang = st.session_state.detected_language or "auto"
    num_segments = len(st.session_state.transcript_data)

    st.markdown(f"""
    <div class="video-info-card">
        <h3>{html_escape(str(st.session_state.video_title or ""))}</h3>
        <div class="meta">
            <span>⏱️ {duration_str}</span>
            <span>📝 {num_segments} segments</span>
            <span class="lang-badge">🌐 {lang.upper()}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Why something is missing or may be wrong (YouTube limit, unsupported language,
    # daily AI limit), so a temporary problem doesn't look like a broken app.
    for _note in st.session_state.load_notices:
        (st.warning if _note.startswith("⚠️") else st.info)(_note)

    if st.session_state.from_cache or st.session_state.load_notices:
        _cc1, _cc2 = st.columns([5, 1])
        with _cc1:
            if st.session_state.from_cache:
                st.caption(
                    f"⚡ Loaded from your saved copy (saved {saved_ago(st.session_state.cached_at)}) — "
                    "instant, and no AI quota was used."
                )
        with _cc2:
            if st.button("🔄 Re-transcribe", key="retranscribe_btn", use_container_width=True,
                         help="Ignore the saved copy and transcribe this video again"):
                st.session_state.retranscribe = True
                st.rerun()

    # ── Playlist navigation bar ───────────────────────────────────────────────
    if st.session_state.is_playlist and st.session_state.playlist_videos:
        _pl_idx = st.session_state.playlist_index
        _pl_videos = st.session_state.playlist_videos
        _next_idx = _pl_idx + 1
        _, _nav_col, _ = st.columns([1, 2, 1])
        with _nav_col:
            if _next_idx < len(_pl_videos):
                _next_title = _pl_videos[_next_idx]["title"]
                if len(_next_title) > 38:
                    _next_title = _next_title[:38] + "…"
                st.button(f"⏭️ Next → {_next_title}", use_container_width=True, key="next_video_btn",
                          on_click=go_to_playlist_video, args=(_next_idx,))
            else:
                st.success("✅ Playlist complete — all videos watched!")

    # Build and render the player + transcript HTML
    html = build_player_html(
        video_id=st.session_state.video_id,
        segments=st.session_state.transcript_data,
        words=st.session_state.words_data,
        title=st.session_state.video_title,
        backend_url=BACKEND_URL,
        sid=get_session_id(),
    )

    # Side-by-side layout: height needs video (aspect 16:9 at ~half width) + status bar
    component_height = 550
    # st.iframe replaces the deprecated components.html (same sandboxed srcdoc iframe;
    # the page inside already sets overflow:hidden, so no scrollbars appear).
    st.iframe(html, height=component_height)

    # Divider
    st.markdown('<div class="custom-divider"></div>', unsafe_allow_html=True)

    # ==========================================
    # VISUAL TIMELINE SECTION
    # ==========================================
    if st.session_state.get("visual_segments"):
        # Auto-expand when the video has no spoken transcript, so a visuals-only
        # video surfaces its content instead of looking empty.
        _no_speech = not st.session_state.transcript_data

        # A fragment that re-checks the pause point every 5 seconds, so the
        # timeline follows the player without rerunning the page (or the video).
        # Moments after the pause point are hidden (no spoilers) unless the
        # viewer ticks the box; a visuals-only video starts with everything shown.
        @st.fragment(run_every="5s")
        def visual_timeline_panel():
            _all = st.session_state.visual_segments
            _pause = backend_get_pause()
            with st.container(key="live_panel_vt"), st.expander("📺 Visual Timeline", expanded=_no_speech):
                _show_all = st.checkbox(
                    "Show the whole video (may include spoilers)",
                    value=_no_speech,
                    key=f"vt_all_{st.session_state.video_id}",
                )
                _visible = moments_up_to(_all, _pause, _show_all)
                if _show_all:
                    st.caption(f"{len(_all)} moments in the whole video.")
                elif _pause and _pause > 0:
                    st.caption(
                        f"Showing {len(_visible)} of {len(_all)} moments, up to your pause "
                        f"point ({clock(_pause)}). Later moments are hidden."
                    )
                else:
                    st.caption(
                        f"{len(_all)} moments found. ⏸️ Pause the video to see what has "
                        "appeared on screen up to that point."
                    )
                if _visible:
                    vt_query = st.text_input(
                        "Search what's on screen",
                        key="visual_search",
                        placeholder="e.g. diagram, Newton, code...",
                        label_visibility="collapsed",
                    )
                    render_visual_timeline(_visible, vt_query)

        visual_timeline_panel()
        st.markdown('<div class="custom-divider"></div>', unsafe_allow_html=True)
    else:
        st.caption(
            "📺 No on-screen visuals were captured for this video (the vision AI may be "
            "busy, out of quota, or not configured, or nothing visual was detected). "
            "Transcript, summary and chat still work — reload the video to retry."
        )

    # ==========================================
    # EXPORT STUDY NOTES (PDF)
    # ==========================================
    st.markdown("#### 📄 Export Study Notes")
    st.caption("Download a PDF study pack — the slides/diagrams shown on screen, paired with notes. Something YouTube never gives you.")
    _scope_choice = st.radio(
        "Coverage",
        ["Whole video", "Up to pause point"],
        horizontal=True,
        key="notes_scope",
        label_visibility="collapsed",
    )
    if st.button("📄 Generate Study Notes PDF", key="gen_notes_btn"):
        _scope = "pause" if _scope_choice == "Up to pause point" else "full"
        # For "Up to pause point" use the LIVE pause time stored in the backend
        # (set by the player whenever the video is paused). Don't rely on
        # st.session_state.pause_time — that is only populated after the user
        # clicks "Get AI Summary", so paused-then-export would otherwise send 0
        # and the backend would fall back to the whole video.
        _pause_t = float(st.session_state.pause_time or 0)
        if _scope == "pause":
            _live_pause = backend_get_pause()
            if _live_pause and _live_pause > 0:
                _pause_t = float(_live_pause)
            if _pause_t <= 0:
                st.warning("⏸️ Pause the video first, then choose “Up to pause point.” "
                           "No pause detected — using the whole video instead.")
        with st.spinner("📝 Building your study pack (grabbing slides + writing notes)…"):
            try:
                _resp = requests.post(
                    f"{BACKEND_URL}/api/export_notes",
                    json={
                        "url": f"https://www.youtube.com/watch?v={st.session_state.video_id}",
                        "segments": st.session_state.transcript_data or [],
                        "visual_segments": st.session_state.get("visual_segments", []),
                        "scope": _scope,
                        "pause_time": _pause_t,
                    },
                    timeout=240,
                )
                st.session_state.notes_notices = []
                if _resp.status_code == 200:
                    st.session_state.notes_pdf = _resp.content
                    # Why the PDF is weaker than usual (e.g. a rate limit), if it is.
                    try:
                        st.session_state.notes_notices = json.loads(
                            urllib.parse.unquote(_resp.headers.get("X-Notices", "") or "[]"))
                    except ValueError:
                        st.session_state.notes_notices = []
                else:
                    st.session_state.notes_pdf = None
                    try:
                        _detail = _resp.json().get("detail", "Unknown error")
                    except Exception:
                        _detail = "Unknown error"
                    if _resp.status_code == 429:
                        st.warning(f"⏳ {_detail}")
                    else:
                        st.error(f"❌ Export failed: {_detail}")
            except Exception as e:
                st.session_state.notes_pdf = None
                st.error(f"❌ Could not connect to backend: {e}")

    for _note in st.session_state.get("notes_notices") or []:
        st.warning(_note)

    if st.session_state.get("notes_pdf"):
        # Name the file after the video title (not the raw video ID), so the
        # download is recognisable. Strip characters Windows/macOS disallow in
        # filenames and trim length.
        _raw_title = (st.session_state.get("video_title") or "study notes").strip()
        _safe_title = re.sub(r'[\\/:*?"<>|]+', "", _raw_title)   # drop illegal chars
        _safe_title = re.sub(r"\s+", " ", _safe_title).strip()[:80] or "study notes"
        _notes_filename = f"Study Notes - {_safe_title}.pdf"
        st.download_button(
            "⬇️ Download Study Notes PDF",
            data=st.session_state.notes_pdf,
            file_name=_notes_filename,
            mime="application/pdf",
            key="dl_notes_btn",
        )

    st.markdown('<div class="custom-divider"></div>', unsafe_allow_html=True)

    # ==========================================
    # RAG CHATBOT SECTION
    # ==========================================

    # --- Auto-detect pause time from backend, then offer summary ---
    detected_pause = backend_get_pause()

    if detected_pause and detected_pause > 0:
        pt_display = format_duration(int(detected_pause))
        st.markdown(f"""
        <div style="text-align:center; margin: 0.5rem 0 1rem;">
            <span style="color:#a78bfa; font-size:0.95rem;">
                ⏸️ Video paused at <strong style="color:#f1f5f9;">{pt_display}</strong>
            </span>
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div style="text-align:center; margin:0.5rem 0 1rem;">
            <span style="color:#64748b; font-size:0.9rem;">
                ⏸️ Pause the video — then click below to get an AI summary &amp; ask questions
            </span>
        </div>
        """, unsafe_allow_html=True)

    col_btn_center = st.columns([1, 2, 1])[1]
    with col_btn_center:
        summary_clicked = st.button(
            "🤖 Get AI Summary",
            use_container_width=True,
            key="summary_btn",
        )
        fact_check_on = st.checkbox(
            "Fact-check the summary (removes anything the video doesn't say; a few seconds slower)",
            value=True,
            key="fact_check_opt",
        )

    # On click, re-fetch pause time (catches pauses that happened before button render)
    if summary_clicked:
        detected_pause = backend_get_pause()

    input_pause_time = detected_pause or 0

    # Handle summary generation
    if summary_clicked and input_pause_time == 0:
        st.warning("⏸️ Please pause the video first, then click Get AI Summary.")

    if summary_clicked and input_pause_time > 0:
        st.session_state.pause_time = input_pause_time
        st.session_state.summary_loading = True
        st.session_state.chatbot_active = True
        st.session_state.summary = None
        st.session_state.check_pending = False

        try:
            with st.spinner("🤖 Generating AI summary..."):
                resp = requests.post(
                    f"{BACKEND_URL}/api/summarize",
                    json={
                        "segments": st.session_state.transcript_data,
                        "pause_time": float(input_pause_time),
                        "visual_segments": st.session_state.get("visual_segments", []),
                        # The check runs as a second step (below), so the summary shows
                        # at once even when Groq's per-minute limit makes the check wait.
                        "fact_check": False,
                        "sid": get_session_id(),
                        "video_id": st.session_state.video_id,
                        "video_title": st.session_state.video_title,
                    },
                    timeout=120,
                )

            if resp.status_code == 200:
                data = resp.json()
                st.session_state.summary = data["summary"]
                st.session_state.summary_check = None
                st.session_state.summary_event_id = data.get("event_id")
                st.session_state.summary_trace_id = data.get("trace_id")
                st.session_state.summary_trace_span_id = data.get("trace_span_id")
                st.session_state.check_pending = bool(fact_check_on)
                st.session_state.summary_loading = False
                st.rerun()
            else:
                error_detail = resp.json().get("detail", "Unknown error")
                if resp.status_code == 429:
                    st.warning(f"⏳ {error_detail}")
                else:
                    st.error(f"❌ Summary error: {error_detail}")
                st.session_state.summary_loading = False

        except requests.exceptions.ConnectionError:
            st.error("❌ Cannot connect to backend.")
            st.session_state.summary_loading = False
        except Exception as e:
            st.error(f"❌ Error: {str(e)}")
            st.session_state.summary_loading = False


    def _send_feedback(msg: dict) -> None:
        """Send a 👍/👎 (or its removal) for one answer, and say whether it was saved."""
        value = st.session_state.get(f"fb_{msg['mid']}")      # 1 = 👍, 0 = 👎, None = taken back
        try:
            r = requests.post(f"{BACKEND_URL}/api/chat/feedback",
                              json={"value": value, "event_id": msg.get("event_id"),
                                    "trace_id": msg.get("trace_id")}, timeout=10)
            ok = r.ok
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            msg["feedback"] = value
        # A short pop-up, so it's clear the click did something (the thumbs look
        # much the same selected and hovered).
        st.toast(feedback_toast(value, ok), duration="short")

    # --- Summary + Chat in a fragment so video player never rerenders ---
    @st.fragment
    def summary_and_chat():
        # Display summary
        if st.session_state.summary and st.session_state.pause_time:
            pt = st.session_state.pause_time
            pt_str = format_duration(int(pt))
            segments_used = len([s for s in st.session_state.transcript_data if s["start"] <= pt])
            # Render the LLM text as native Markdown (bold, bullets, nested lists)
            # and WITHOUT unsafe_allow_html, so model output can't inject HTML.
            with st.container(border=True):
                st.markdown(f"##### 📋 AI Summary — watched up to {pt_str}")
                st.markdown(st.session_state.summary)
                _fc = st.session_state.summary_check
                _note = fact_check_note(_fc)
                if _note:
                    st.caption(_note[1])
                    if _fc and (_fc.get("removed") or _fc.get("kept")):
                        _n = len(_fc.get("removed") or []) + len(_fc.get("kept") or [])
                        with st.expander(f"🔍 {_n} statement(s) the video does not support"):
                            for _r in _fc.get("removed") or []:
                                st.markdown(f"- ✂️ **removed:** {_r.get('claim', '')}"
                                            + (f" — _{_r['reason']}_" if _r.get("reason") else ""))
                            for _r in _fc.get("kept") or []:
                                st.markdown(f"- ⚠️ **still in the summary:** {_r.get('claim', '')}"
                                            + (f" — _{_r['reason']}_" if _r.get("reason") else ""))
                if st.session_state.check_pending:
                    st.caption("🔍 Fact-checking the summary against the transcript… "
                               "(on Groq's free tier this can take up to a minute)")
                st.caption(
                    f"📝 {segments_used} segments analyzed  ·  "
                    f"⏱️ Content: 0:00 → {pt_str}  ·  🤖 Powered by Groq"
                )

            # Second step: fact-check the summary that is already on screen. Nothing is
            # drawn between the request and saving its result, and the flag is cleared
            # first, so an interrupted check is never sent twice.
            if st.session_state.check_pending:
                st.session_state.check_pending = False
                try:
                    _r = requests.post(
                        f"{BACKEND_URL}/api/fact_check",
                        json={
                            "summary": st.session_state.summary,
                            "segments": st.session_state.transcript_data,
                            "pause_time": float(pt),
                            "visual_segments": st.session_state.get("visual_segments", []),
                            "event_id": st.session_state.summary_event_id,
                            "trace_id": st.session_state.get("summary_trace_id"),
                            "trace_span_id": st.session_state.get("summary_trace_span_id"),
                        },
                        timeout=300,
                    )
                    if _r.status_code == 200:
                        _d = _r.json()
                        st.session_state.summary = _d["summary"]
                        st.session_state.summary_check = _d["fact_check"]
                    else:
                        st.session_state.summary_check = {"status": "skipped",
                                                          "reason": f"error {_r.status_code}"}
                except Exception as _e:
                    st.session_state.summary_check = {"status": "skipped",
                                                      "reason": f"could not reach the backend ({type(_e).__name__})"}
                rerun_fragment()

        # Chat interface — after a summary, or straight away when this video has saved chats
        # (so yesterday's conversation can be continued without making a summary first).
        _vid = st.session_state.video_id
        _chats = fetch_chats(_vid)
        if (st.session_state.chatbot_active and st.session_state.summary) or _chats \
                or st.session_state.chat_history:
            st.markdown("#### 💬 Ask Doubts About This Video")

            # The chats themselves (New chat + earlier chats) are in the left sidebar.
            if st.session_state.chat_history and st.session_state.chat_resumed_at:
                st.caption(f"↩️ Continuing your earlier chat (last used "
                           f"{saved_ago(st.session_state.chat_resumed_at)}). The chatbot remembers "
                           "these questions. Your other chats and 🆕 New chat are in the left sidebar.")
            elif _chats:
                st.caption("💬 Your earlier chats about this video are in the left sidebar.")

            # Messages live in their own container, created BEFORE the input box, so
            # a new question can be drawn straight away (in the right place, above
            # the input) instead of only after the answer comes back.
            msgs = st.container()
            with msgs:
                for msg in st.session_state.chat_history:
                    with st.chat_message(msg["role"]):
                        st.write(msg["content"])
                        if msg.get("pause"):
                            st.caption(f"⏸️ Based on the video up to {format_duration(int(msg['pause']))}")
                        if msg.get("check_pending"):
                            st.caption("🔍 Checking this answer against the transcript lines it used…")
                        _sn = support_note(msg.get("support"))
                        if _sn:
                            st.caption(_sn)
                            _bad = (msg.get("support") or {}).get("unsupported") or []
                            if _bad:
                                with st.expander(f"🔍 {len(_bad)} part(s) the cited lines don't back"):
                                    for _q in _bad:
                                        st.markdown(f"- {_q}")
                        if msg.get("sources"):
                            st.iframe(sources_html(msg["sources"]), height="content")
                        # 👍/👎 on real answers (not on errors); saved in the audit trail
                        # and, with Langfuse, as the 'user_feedback' score.
                        if msg["role"] == "assistant" and msg.get("mid") and (
                                msg.get("event_id") or msg.get("trace_id")):
                            st.feedback("thumbs", key=f"fb_{msg['mid']}",
                                        on_change=_send_feedback, args=(msg,))

            # Input — only this fragment reruns on submit, video is untouched
            # With no pause point known yet (a new chat, no summary, video not paused) a
            # question can't be answered, so say so up front. Worded as an instruction, not
            # a status: this part doesn't re-draw when the video is paused, and asking always
            # reads the latest pause anyway.
            _known_pause = (st.session_state.pause_time
                            or any(m.get("pause") for m in st.session_state.chat_history)
                            or backend_get_pause())
            user_question = st.chat_input(
                "Type your question here..." if _known_pause
                else "⏸️ Pause the video where you are, then ask your question…",
                key="chat_question")   # fixed key: the text changing must not lose a question

            # Answer from the video up to where the viewer LAST paused — they may have
            # watched on since the summary was made. Falls back to the summary's pause
            # point, then (in a reopened chat) to where the last answer was asked.
            ask_pause = 0.0
            if user_question:
                _last = next((m.get("pause") for m in reversed(st.session_state.chat_history)
                              if m.get("pause")), None)
                ask_pause = float(backend_get_pause() or st.session_state.pause_time or _last or 0)
                if ask_pause <= 0:
                    st.warning("⏸️ Play the video and pause it where you are, then ask — the "
                               "chatbot answers from the part you have watched.")
                    user_question = None

            if user_question:
                st.session_state.chat_history.append({"role": "user", "content": user_question})

                # Show the question immediately, with a "thinking" bubble under it.
                with msgs:
                    with st.chat_message("user"):
                        st.write(user_question)
                    with st.chat_message("assistant"):
                        st.write("⏳ Thinking…")

                # Nothing that draws on screen sits between the slow request and
                # saving its answer, so the answer is never lost if the page is
                # asked to refresh while we wait.
                try:
                    resp = requests.post(
                        f"{BACKEND_URL}/api/chat",
                        json={
                            "question": user_question,
                            "segments": st.session_state.transcript_data,
                            "pause_time": ask_pause,
                            "chat_history": [
                                {"role": m["role"], "content": m["content"]}
                                for m in st.session_state.chat_history[:-1]
                            ],
                            "visual_segments": st.session_state.get("visual_segments", []),
                            "sid": get_session_id(),
                            "video_id": st.session_state.video_id,
                            "video_title": st.session_state.video_title,
                            "chat_id": st.session_state.chat_id,
                        },
                        timeout=60,
                    )
                    _ok, _data = resp.status_code == 200, {}
                    if _ok:
                        _data = resp.json()
                        answer, sources = _data["answer"], _data.get("sources", [])
                    else:
                        _detail = resp.json().get('detail', '')
                        answer = f"⏳ {_detail}" if resp.status_code == 429 else f"Error: {_detail}"
                        sources = []
                except Exception as e:
                    _ok, _data = False, {}
                    answer, sources = f"Could not connect to backend: {str(e)}", []

                st.session_state.chat_history.append(
                    {"role": "assistant", "content": answer, "sources": sources, "pause": ask_pause,
                     # the check runs as a second step (below), after the answer is on screen
                     "check_pending": _ok and bool(st.session_state.get("answer_check_opt", True)),
                     "question": user_question, "event_id": _data.get("event_id"),
                     "mid": uuid.uuid4().hex,
                     "trace_id": _data.get("trace_id"), "trace_span_id": _data.get("trace_span_id")}
                )
                # Rerun only this fragment — video player is untouched.
                # (A bare st.rerun() defaults to scope="app" and would re-run the
                # whole page on every chat message.) The one exception: the first
                # answer of a new chat re-runs the page once, so the chat appears in
                # the sidebar list (the player's frame is unchanged, so it isn't reloaded).
                if _ok and len(st.session_state.chat_history) == 2:
                    st.rerun()
                rerun_fragment()

            st.checkbox(
                "Check each answer against the transcript lines it used (one extra AI request per question)",
                value=True,
                key="answer_check_opt",
            )

            # Second step: check the newest answer that is already on screen. Its flag is
            # cleared before the request, so an interrupted check is never sent twice.
            _pending = next((m for m in reversed(st.session_state.chat_history)
                             if m.get("check_pending")), None)
            if _pending is not None:
                _pending["check_pending"] = False
                try:
                    _r = requests.post(
                        f"{BACKEND_URL}/api/chat/check",
                        json={
                            "question": _pending.get("question", ""),
                            "answer": _pending["content"],
                            "sources": _pending.get("sources", []),
                            "segments": st.session_state.transcript_data,
                            "pause_time": float(_pending.get("pause") or 0),
                            "visual_segments": st.session_state.get("visual_segments", []),
                            "event_id": _pending.get("event_id"),
                            "trace_id": _pending.get("trace_id"),
                            "trace_span_id": _pending.get("trace_span_id"),
                        },
                        timeout=120,
                    )
                    _pending["support"] = (_r.json()["support"] if _r.status_code == 200
                                           else {"status": "skipped", "reason": f"error {_r.status_code}"})
                except Exception as _e:
                    _pending["support"] = {"status": "skipped",
                                           "reason": f"could not reach the backend ({type(_e).__name__})"}
                rerun_fragment()

    # --- Chats for this video, in the sidebar (like ChatGPT) ---
    # Drawn by the page itself, not the chat fragment (a fragment may not write to the
    # sidebar). Clicking a chat re-runs the page once; the video player's frame is
    # unchanged, so the video is not reloaded.
    with st.sidebar:
        st.markdown("##### 💬 Chats for this video")
        with st.container(key="chat_new"):
            st.button("🆕 New chat", key="new_chat_btn", use_container_width=True,
                      on_click=start_new_chat, disabled=not st.session_state.chat_history,
                      help="Start an empty chat. Your earlier chats stay in the list below.")
        _side_chats = fetch_chats(st.session_state.video_id)
        if _side_chats:
            with st.container(key="chat_list"):
                for _c in _side_chats:
                    _current = _c["chat_id"] == st.session_state.chat_id
                    st.button(chat_label(_c), key=f"chat_{_c['chat_id']}", use_container_width=True,
                              type="primary" if _current else "secondary",
                              on_click=open_chat, args=(st.session_state.video_id, _c))
        else:
            st.caption("No saved chats yet — ask a question and it appears here.")

    summary_and_chat()

    # Full transcript expander — below the chatbot
    st.markdown('<div class="custom-divider"></div>', unsafe_allow_html=True)
    # Readable timestamped paragraphs + a download button, limited to what the
    # viewer has watched (up to the pause point) unless they opt in to the rest.
    @st.fragment(run_every="5s")
    def full_transcript_panel():
        with st.container(key="live_panel_tr"), st.expander("📄 Full Transcript Text", expanded=False):
            if not st.session_state.transcript_data:
                st.info(
                    "🎬 This video has no spoken audio — its content is visual. "
                    "See the **📺 Visual Timeline** above for what appears on screen."
                )
                return
            _pause = backend_get_pause()
            _show_all = st.checkbox(
                "Show the whole transcript (may include spoilers)",
                key=f"tr_all_{st.session_state.video_id}",
            )
            _blocks = transcript_blocks(
                st.session_state.transcript_data, _pause, _show_all
            )
            if not _blocks:
                st.caption("⏸️ Pause the video to read the transcript up to that point.")
                return
            if _show_all:
                st.caption("Whole transcript, in 30-second paragraphs.")
            else:
                st.caption(
                    f"Transcript up to your pause point ({clock(_pause)}), in "
                    "30-second paragraphs."
                )
            st.iframe(transcript_html(_blocks), height="content")
            _tname = re.sub(r'[\\/:*?"<>|]+', "", str(st.session_state.get("video_title") or "transcript"))
            _tname = re.sub(r"\s+", " ", _tname).strip()[:80] or "transcript"
            st.download_button(
                "⬇️ Download transcript (.txt)",
                data=transcript_text(_blocks),
                file_name=f"Transcript - {_tname}.txt",
                mime="text/plain",
                key="dl_transcript_btn",
                on_click="ignore",
            )

    full_transcript_panel()

elif not st.session_state.is_loading:
    # Empty state
    st.markdown("""
    <div style="text-align: center; padding: 4rem 2rem; color: #475569;">
        <div style="font-size: 4rem; margin-bottom: 1rem;">🎬</div>
        <h3 style="color: #64748b; font-weight: 500; margin-bottom: 0.5rem;">
            Paste a YouTube URL to get started
        </h3>
        <p style="color: #475569; font-size: 0.95rem;">
            Supports videos in any language • Powered by Deepgram Nova-3, Gemini & Groq AI
        </p>
    </div>
    """, unsafe_allow_html=True)
