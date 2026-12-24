"""
Generator for "explanation of you tube chatbot.pdf".

A tutor-style, beginner-to-advanced walkthrough of the whole project: the
architecture, every service, the end-to-end flows, the latency/performance
story, how audio becomes text and visuals become a timeline, the tests, the run
commands, and an interview Q&A that doubles as the "challenges we solved" log.

Run:  venv\\Scripts\\python scripts/build_explanation_pdf.py
Output: ./explanation of you tube chatbot.pdf  (repo root)

Rendering notes:
- Uses the bundled Unicode font (assets/fonts/DejaVuSans.ttf) so bullets (•),
  arrows (→) and em-dashes (—) render correctly. Real bold isn't bundled, so
  headings use larger size + the brand purple for hierarchy.
- Code blocks use Courier (ASCII only) for a monospace feel.
"""

import os
from fpdf import FPDF
from fpdf.enums import XPos, YPos

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "assets", "fonts", "DejaVuSans.ttf")
OUT = os.path.join(ROOT, "explanation of you tube chatbot.pdf")

PURPLE = (124, 92, 246)
DARK = (30, 30, 40)
GREY = (90, 96, 110)
CODE_BG = (244, 244, 248)
QUESTION = (198, 40, 90)  # distinct rose/crimson so questions stand out from answers


class Doc(FPDF):
    def header(self):
        # No running header on the cover page.
        if self.page_no() == 1:
            return
        self.set_font("Deja", "", 8)
        self.set_text_color(*GREY)
        self.cell(0, 6, f"Explanation of YouTube Chatbot", align="L")
        self.cell(0, 6, f"Page {self.page_no()}", align="R",
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(220, 220, 228)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(4)


def new_doc() -> Doc:
    pdf = Doc(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 16, 18)
    pdf.add_font("Deja", "", FONT)
    pdf.add_font("Deja", "B", FONT)  # no bold TTF bundled → reuse regular
    return pdf


def h1(pdf, text):
    pdf.ln(2)
    pdf.set_font("Deja", "B", 16)
    pdf.set_text_color(*PURPLE)
    pdf.multi_cell(0, 8, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*DARK)
    pdf.ln(1)


def h2(pdf, text):
    pdf.ln(1)
    pdf.set_font("Deja", "B", 11.5)
    pdf.set_text_color(*PURPLE)
    pdf.multi_cell(0, 6.5, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*DARK)


def body(pdf, text):
    pdf.set_font("Deja", "", 10.3)
    pdf.set_text_color(*DARK)
    pdf.multi_cell(0, 5.4, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(0.8)


def bullets(pdf, items):
    pdf.set_font("Deja", "", 10.3)
    pdf.set_text_color(*DARK)
    for it in items:
        x = pdf.get_x()
        pdf.cell(5, 5.4, "•")
        pdf.multi_cell(0, 5.4, it, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(0.8)


def code(pdf, text):
    pdf.ln(0.5)
    pdf.set_font("Courier", "", 8.6)
    pdf.set_fill_color(*CODE_BG)
    pdf.set_text_color(40, 40, 60)
    for line in text.split("\n"):
        pdf.cell(0, 4.8, "  " + line, fill=True,
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*DARK)
    pdf.ln(1.5)


def qa(pdf, q, a):
    pdf.set_font("Deja", "B", 10.3)
    pdf.set_text_color(*QUESTION)
    pdf.multi_cell(0, 5.4, "Q.  " + q, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Deja", "", 10.3)
    pdf.set_text_color(50, 50, 60)
    pdf.multi_cell(0, 5.4, "A.  " + a, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*DARK)
    pdf.ln(1.6)


def box(pdf, x, y, w, h, title, sub, fill):
    pdf.set_xy(x, y)
    pdf.set_fill_color(*fill)
    pdf.set_draw_color(*PURPLE)
    pdf.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=2)
    pdf.set_xy(x, y + 2.5)
    pdf.set_font("Deja", "B", 9.5)
    pdf.set_text_color(20, 20, 30)
    pdf.cell(w, 5, title, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(x)
    pdf.set_font("Deja", "", 7.6)
    pdf.set_text_color(70, 70, 85)
    pdf.multi_cell(w, 3.6, sub, align="C")
    pdf.set_text_color(*DARK)


def arrow(pdf, x, y1, y2):
    pdf.set_draw_color(*GREY)
    pdf.line(x, y1, x, y2)
    pdf.line(x - 1.5, y2 - 2, x, y2)
    pdf.line(x + 1.5, y2 - 2, x, y2)


def build():
    pdf = new_doc()

    # ---------------- Cover ----------------
    pdf.add_page()
    pdf.ln(40)
    pdf.set_font("Deja", "B", 26)
    pdf.set_text_color(*PURPLE)
    pdf.multi_cell(0, 12, "Explanation of\nYouTube Chatbot", align="C",
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)
    pdf.set_font("Deja", "", 12)
    pdf.set_text_color(*GREY)
    pdf.multi_cell(0, 6,
                   "A complete, beginner-to-advanced walkthrough\n"
                   "of the architecture, the code, and how it all runs.",
                   align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(8)
    pdf.set_font("Deja", "", 10.5)
    pdf.set_text_color(*DARK)
    pdf.multi_cell(0, 5.6,
                   "Read this top to bottom. Each PHASE builds on the previous one, the way you "
                   "would actually learn the project. By the end you will understand every moving "
                   "part, know the exact commands to run it, and be ready for interview questions.",
                   align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # ---------------- Contents ----------------
    pdf.add_page()
    h1(pdf, "Contents")
    bullets(pdf, [
        "Phase 1  — The Big Picture: what this app is and why it is different",
        "Phase 2  — Architecture at 30,000 feet (frontend + backend)",
        "Phase 3  — The Tech Stack, and why each piece was chosen",
        "Phase 4  — Project layout & configuration (.env)",
        "Phase 5  — The backend entry point: main.py (FastAPI)",
        "Phase 6  — Service deep-dives (the brains of the app)",
        "Phase 7  — The frontend: the Streamlit app (app.py)",
        "Phase 8  — End-to-end flows: what happens, step by step",
        "Phase 9  — Cross-cutting concepts (the 'aha' lessons)",
        "Phase 10 — Performance & latency: how we made it fast",
        "Phase 11 — Testing",
        "Phase 12 — How to run the project (all commands)",
        "Phase 13 — Glossary for beginners",
        "Phase 14 — Interview questions & answers (with the challenges we solved)",
    ])

    # ---------------- Phase 1 ----------------
    pdf.add_page()
    h1(pdf, "Phase 1 — The Big Picture")
    h2(pdf, "What is this app?")
    body(pdf, "YouTube Smart Chatbot is a learning companion for YouTube videos. You paste a video "
              "(or playlist) URL and it does four things:")
    bullets(pdf, [
        "Shows a LIVE transcript that reveals each line exactly as it is spoken, synced to the video.",
        "WATCHES the video with an AI vision model and lists what appears on screen (slides, "
        "diagrams, scenes) on a searchable timeline.",
        "When you pause, it writes an AI SUMMARY of everything watched so far, and answers your "
        "questions via a chatbot.",
        "Exports a downloadable PDF STUDY PACK: screenshots of the on-screen slides paired with "
        "notes that teach the concept.",
    ])
    body(pdf, "On top of those four, a trust-and-memory layer:")
    bullets(pdf, [
        "SOURCES: every chat answer lists the transcript moments it came from; clicking a time "
        "jumps the video there, so you can check the answer yourself. The times in the Full "
        "Transcript and the Visual Timeline jump the video the same way.",
        "FACT-CHECK: a second AI pass removes summary statements the video does not support, and "
        "shows you what it removed.",
        "SAVED COPIES: a video is saved the first time; the same link loads instantly afterwards "
        "with no AI quota spent.",
        "SAVED CHATS: come back to a video later and its last chat continues where you left it; "
        "the left sidebar lists the video's chats, like ChatGPT, and New chat starts fresh.",
        "AUDIT TRAIL: a page that logs every question, summary and video load — with answer "
        "speed, what each AI service used (Groq and Gemini tokens, Deepgram audio minutes) and "
        "an estimated cost.",
        "ANSWER CHECK + FEEDBACK: each chat answer is checked against the lines it cites, and "
        "viewers can rate it thumbs up / down.",
        "LANGFUSE (optional): every AI request is traced with its prompt, tokens, cost and "
        "scores, and a 15-question test set measures how often the chatbot is right.",
    ])
    h2(pdf, "Why is it different from YouTube's own AI?")
    body(pdf, "YouTube now has AI summaries and a chat tool, so we deliberately built things YouTube "
              "does NOT do:")
    bullets(pdf, [
        "It UNDERSTANDS THE VISUALS, not just the audio — so it works even on videos with "
        "diagrams or no speech at all.",
        "It gives you a TAKEAWAY ARTIFACT — a PDF you keep — instead of an answer that "
        "disappears in a chat box.",
        "Its summaries are PROGRESSIVE (only up to where you paused) — no spoilers.",
    ])
    body(pdf, "Keep these four capabilities in mind; every part of the code exists to serve one of them.")

    # ---------------- Phase 2 ----------------
    pdf.add_page()
    h1(pdf, "Phase 2 — Architecture at 30,000 Feet")
    body(pdf, "The app is TWO separate programs that run at the same time and talk over HTTP:")
    h2(pdf, "1) The Frontend (Streamlit) — what you see in the browser")
    body(pdf, "A Python web UI. It draws the page, embeds the YouTube player, shows the transcript, "
              "buttons, chat, and the PDF download. It holds NO real intelligence — it just collects "
              "your input and calls the backend.")
    h2(pdf, "2) The Backend (FastAPI) — the brain")
    body(pdf, "A web API server exposing 'endpoints' (URLs like /api/transcribe). Each endpoint does "
              "the heavy work — downloading, transcribing, calling AI models, building PDFs — and "
              "returns JSON.")

    h2(pdf, "The system at a glance")
    # ---- drawn architecture diagram ----
    top = pdf.get_y() + 2
    cx = pdf.w / 2
    W = 70
    x = cx - W / 2
    box(pdf, x, top, W, 12, "Browser (you)", "paste a URL, watch, pause, ask, download", (236, 233, 254))
    arrow(pdf, cx, top + 12, top + 18)
    box(pdf, x, top + 18, W, 13, "Streamlit Frontend", "the UI  •  port 8502", (236, 233, 254))
    pdf.set_xy(x + W + 3, top + 22)
    pdf.set_font("Deja", "", 7.5); pdf.set_text_color(*GREY)
    pdf.cell(40, 4, "HTTP + JSON")
    arrow(pdf, cx, top + 31, top + 37)
    box(pdf, x, top + 37, W, 13, "FastAPI Backend", "the brain  •  port 8011", (236, 233, 254))
    # fan-out to four services
    sy = top + 56
    sw = 40
    gap = 4
    total = sw * 4 + gap * 3
    sx0 = cx - total / 2
    labels = [
        ("Captions", "YouTube's own\ncaptions (fast)", (224, 247, 235)),
        ("Deepgram", "speech→text\nfallback", (224, 247, 235)),
        ("Gemini vision", "watches video,\ndescribes screen", (255, 244, 224)),
        ("Groq LLM", "summary, chat,\nstudy notes", (255, 244, 224)),
    ]
    for i, (t, s, f) in enumerate(labels):
        bx = sx0 + i * (sw + gap)
        arrow(pdf, bx + sw / 2, top + 50, sy)
        box(pdf, bx, sy, sw, 14, t, s, f)
    pdf.set_xy(pdf.l_margin, sy + 18)
    pdf.set_text_color(*DARK)
    body(pdf, "Data only flows one way at a time: the browser asks the frontend, the frontend asks the "
              "backend over HTTP+JSON, and the backend fans out to whichever services it needs, then "
              "returns JSON back up. The backend also keeps a small SQLite database file "
              "(data/app.db) for saved transcripts and the audit trail.")
    h2(pdf, "The 'services' pattern")
    body(pdf, "Inside the backend, the real work is split into focused SERVICE files under "
              "backend/services/. Each service does ONE job and knows nothing about the web layer. "
              "main.py is the thin 'controller' that wires requests to services. This separation is "
              "the single most important design idea in the project.")

    # ---------------- Phase 3 ----------------
    pdf.add_page()
    h1(pdf, "Phase 3 — The Tech Stack (and why)")
    pairs = [
        ("Streamlit", "Frontend UI in pure Python — fast to build, no JS/HTML framework needed."),
        ("FastAPI + Uvicorn", "The backend web framework + the server that runs it. Async, fast, auto-docs at /docs."),
        ("yt-dlp (+ a JS runtime)", "Downloads audio/video and reads video metadata from YouTube. Needs yt-dlp[default] (its challenge solver) plus node or deno installed, or YouTube answers HTTP 403."),
        ("youtube-transcript-api", "Fetches YouTube's own captions (fast, free, accurate)."),
        ("Deepgram (Nova-3, multi-language)", "Speech-to-text FALLBACK when a video has no captions."),
        ("Groq (gpt-oss-120b)", "The LLM: writes summaries, answers chat, generates study notes. Very fast. The model is configurable (GROQ_MODEL) because Groq retires models over time."),
        ("Google Gemini (Flash / Flash-Lite)", "The VISION model: 'watches' the video and describes what's on screen. "
         "The code's default is gemini-flash-latest; this project's own .env sets "
         "GEMINI_VISION_MODEL=gemini-flash-lite-latest, so Flash-Lite is the model actually in use "
         "(cheaper, with its own free quota)."),
        ("fpdf2", "Builds the PDF study pack in pure Python."),
        ("uharfbuzz", "Text shaping: joins Hindi/Devanagari letters and vowel signs correctly in the PDF."),
        ("ffmpeg", "Splits audio into chunks (Deepgram) and grabs frame screenshots (notes)."),
        ("SQLite (sqlite3)", "A database in a single file, built into Python. Stores saved transcripts and the audit trail — no server to install."),
        ("Langfuse (optional)", "AI tracing: every AI request shows up on Langfuse's website as a timeline with its prompt, answer, tokens, cost and time, and the answer checks are saved there as quality scores. Free 'Hobby' plan; off unless its keys are set."),
        ("pytest", "Runs the automated tests."),
    ]
    for name, desc in pairs:
        pdf.set_font("Deja", "B", 10.3); pdf.set_text_color(*DARK)
        pdf.multi_cell(0, 5.2, name, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Deja", "", 10.0); pdf.set_text_color(50, 50, 60)
        pdf.multi_cell(0, 5.0, "   " + desc, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(0.6)
    pdf.set_text_color(*DARK)
    body(pdf, "Key idea: external AI/work is reached through small, swappable services. Swap Gemini "
              "for another vision model and only one file changes.")

    # ---------------- Phase 4 ----------------
    pdf.add_page()
    h1(pdf, "Phase 4 — Project Layout & Configuration")
    h2(pdf, "Folder structure")
    code(pdf,
         "backend/\n"
         "  main.py                 FastAPI app + all routes (the controller)\n"
         "  services/\n"
         "    caption_service.py    YouTube captions (original spoken language)\n"
         "    deepgram_service.py   Speech-to-text fallback (parallel chunks)\n"
         "    youtube_service.py    yt-dlp: metadata, audio/video download, playlist\n"
         "    vision_service.py     Gemini: on-screen visual moments\n"
         "    groq_service.py       summary + fact-check, chat + sources + check, notes\n"
         "    notes_service.py      ffmpeg frames + PDF study-pack builder\n"
         "    storage.py            SQLite: saved transcripts + audit trail\n"
         "    friendly_errors.py    rate limits/quota errors -> one plain sentence\n"
         "    tracing.py            optional Langfuse tracing (does nothing without keys)\n"
         "frontend/\n"
         "  app.py                  Streamlit UI (player, timeline, chat, export)\n"
         "  view_helpers.py         small pure helpers (HTML, text), unit-tested\n"
         "  pages/Audit_Trail.py    audit trail & saved-videos page\n"
         "evals/\n"
         "  chat_questions.json     the chatbot test set (15 questions + expected words)\n"
         "  chat_eval.py            runs it, grades it, saves a Langfuse experiment\n"
         "docs/DEMO.md              10-minute demo script: what to click, what to say\n"
         "tests/                    pytest suite (AI services mocked, no network)\n"
         "scripts/build_explanation_pdf.py   builds this PDF\n"
         "data/app.db               the database (created on first run, gitignored)\n"
         "data/evals/               saved test-set reports (gitignored)\n"
         "assets/fonts/DejaVuSans.ttf   Unicode font bundled for PDFs (Latin etc.)\n"
         "assets/fonts/NotoSansDevanagari-*   Hindi fallback font + its OFL license\n"
         "assets/fonts/NotoSans<Script>-*     Tamil, Arabic, Thai... fallback fonts\n"
         "data/fonts/               Chinese/Japanese/Korean fonts, downloaded once\n"
         "downloads/                Temp audio/video (auto-deleted)\n"
         "backend/.env              API keys + settings (never committed)\n"
         "frontend/.env             optional: BACKEND_URL (never committed)\n"
         ".env.example              every setting, with comments (copy to backend/.env)\n"
         "requirements.txt          everything (backend + frontend + pytest)\n"
         "backend/requirements.txt, frontend/requirements.txt   per-part lists (the\n"
         "                          backend one adds bgutil-ytdlp-pot-provider, a yt-dlp\n"
         "                          plugin that helps on servers YouTube treats as bots)\n"
         "README.md                 setup, features, API, settings")
    h2(pdf, "Configuration: the .env file")
    body(pdf, "Secrets/settings live in .env files (loaded by 'python-dotenv'): the backend reads "
              "backend/.env, the frontend reads frontend/.env (only BACKEND_URL). The code reads "
              "them with os.getenv(...).")
    bullets(pdf, [
        "DEEPGRAM_API_KEY, GROQ_API_KEY — required.",
        "GEMINI_API_KEY — optional; without it the app runs audio-only (no visuals).",
        "GROQ_MODEL, GEMINI_VISION_MODEL, DEEPGRAM_MODEL — optional model overrides "
        "(default Groq model: openai/gpt-oss-120b; default Gemini model: gemini-flash-latest; "
        "default Deepgram model: nova-3). This project's backend/.env keeps the Groq and "
        "Deepgram defaults but sets GEMINI_VISION_MODEL=gemini-flash-lite-latest.",
        "DEEPGRAM_LANGUAGE — optional, nova-3 only: 'multi' (default) or a fixed code like ta/hi/en.",
        "DEEPGRAM_CHUNK_DURATION_SEC (300) — optional; audio chunk length for parallel "
        "speech-to-text.",
        "FONT_CACHE_DIR (data/fonts) — optional; where the downloaded Chinese/Japanese/Korean "
        "PDF fonts are kept.",
        "BACKEND_URL (http://localhost:8011) — optional, read by the FRONTEND; where it finds "
        "the backend (localhost is rewritten to 127.0.0.1, see Phase 10).",
        "YTDLP_COOKIES_B64, YTDLP_PROXY — optional; help yt-dlp on servers YouTube treats as bots.",
        "APP_DB_PATH, CACHE_TTL_DAYS (30), AUDIT_RETENTION_DAYS (90) — optional; where the "
        "database lives, how long saved copies are reused, how long history is kept.",
        "FACT_CHECK_EFFORT (low) — optional; how hard the model thinks during the fact-check "
        "and the chat answer check.",
        "LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY — optional; turn on Langfuse tracing. "
        "LANGFUSE_BASE_URL picks the server (default EU cloud; US: https://us.cloud.langfuse.com); "
        "LANGFUSE_TRACING=off (or 0 / false / no) pauses it while keeping the keys.",
        "GROQ_PRICE_*, GEMINI_PRICE_*, GEMINI_LITE_PRICE_*, DEEPGRAM_PRICE_PER_MIN — optional; "
        "paid-plan list prices used only for the audit page's cost estimate.",
    ])
    body(pdf, "Why .env? So secrets stay out of the code and out of GitHub. .gitignore excludes it. "
              "A model name pinned in .env overrides the code default, so when a provider retires a "
              "model (Groq returned 404 'model_not_found' for llama-3.3-70b-versatile) update it "
              "in .env on EVERY machine, including the server.")

    # ---------------- Phase 5 ----------------
    pdf.add_page()
    h1(pdf, "Phase 5 — The Backend Entry Point: main.py")
    h2(pdf, "Creating the app")
    body(pdf, "main.py creates the FastAPI application and enables CORS (so the browser frontend may "
              "call it). It then imports the service functions it will orchestrate.")
    code(pdf, "app = FastAPI(title='YouTube Smart Chatbot API')\n"
              "app.add_middleware(CORSMiddleware, allow_origins=['*'], ...)")
    h2(pdf, "Schemas (Pydantic models)")
    body(pdf, "Python classes describing exactly what JSON a request/response must contain. FastAPI "
              "validates input automatically and builds the /docs page from them.")
    code(pdf, "class VisualSegment(BaseModel):\n"
              "    start: float\n"
              "    end: float\n"
              "    label: str\n"
              "    description: str\n"
              "    frame: float | None = None   # the second that best shows it")
    h2(pdf, "The routes (endpoints)")
    bullets(pdf, [
        "/api/transcribe    — load a video: transcript + visual moments (from the saved copy "
        "when there is one; refresh=true forces a fresh run)",
        "/api/summarize     — AI summary up to the pause point (the app asks for it without "
        "the check, and gets back the audit row's id)",
        "/api/fact_check    — fact-check a summary that is already on screen; waits out Groq's "
        "per-minute limit and adds the result to the summary's audit row",
        "/api/chat          — answer a question (RAG) plus the sources it used, its audit row "
        "id and its Langfuse trace id",
        "/api/chat/check    — check an answer that is already on screen against the lines it "
        "cites; adds the result to the answer's audit row and Langfuse trace",
        "/api/chat/feedback — a viewer's thumbs up (1) or down (0) on an answer, or null to "
        "take it back; written on the audit row and as the Langfuse score user_feedback",
        "/api/chats, /api/chats/messages — the saved chats about one video (newest first) and "
        "the questions and answers of one of them, so a chat can be continued later",
        "/api/audit,/api/audit/stats — the logged events and their totals; DELETE /api/audit "
        "clears the history",
        "/api/cache, DELETE /api/cache/{video_id} — list or delete saved videos",
        "/api/export_notes  — build & return the PDF study pack",
        "/api/playlist      — list all videos in a playlist",
        "/api/set_pause, /api/get_pause — remember where you paused (stored per browser "
        "session id, so several users don't overwrite each other)",
        "/api/health        — reports whether the Groq and Deepgram keys are set (it does not "
        "check Gemini or Langfuse)",
    ])
    body(pdf, "A route reads the validated request, calls the right service(s), wraps the result, and "
              "handles errors via HTTPException. The intelligence lives in the services.")
    body(pdf, "Each video load (transcribe or cache_hit), summary and question writes an audit "
              "event; the checks and feedback are added to that same event. Storage calls are "
              "wrapped so that a broken or locked database is logged and ignored — the database can "
              "never break transcribe, summary or chat. A lifespan hook deletes audit history older "
              "than AUDIT_RETENTION_DAYS (90) on start-up, and sends any Langfuse traces still "
              "queued on shut-down.")

    # ---------------- Phase 6 ----------------
    pdf.add_page()
    h1(pdf, "Phase 6 — Service Deep-Dives")
    body(pdf, "This is the heart of the project. We go through each service in the order data flows.")
    h2(pdf, "6.1  caption_service.py")
    body(pdf, "Tries YouTube's OWN captions, and guarantees the transcript is in the video's ORIGINAL "
              "spoken language — English video → English, German → German, Hindi → Hindi. Two subtleties "
              "make this hard:")
    bullets(pdf, [
        "Popular videos carry dozens of community-translated MANUAL tracks, so the 'first' track is "
        "often a random translation. The AUTO-GENERATED track is YouTube's speech-recognition of the "
        "actual audio, so its code IS the spoken language — we read that and fetch it first.",
        "A track's LABEL can lie: some videos file English subtitles under the 'hi' code, so asking "
        "for 'hi' returns English. We VALIDATE each track's script against its code (real Hindi is "
        "Devanagari, not ASCII) and skip any track that's mislabelled, falling through to the genuine "
        "original-language track.",
    ])
    code(pdf, "original_lang = generated_codes[0]      # auto-track = spoken language\n"
              "fetch_order   = [original_lang] + this_videos_tracks + global_fallback\n"
              "# for each candidate: prefer manual, but SKIP if script != language code")
    body(pdf, "The global priority list is now only a last resort, so it can never override the real "
              "language. Returns {segments, words, full_text, detected_language}, or None (no captions) "
              "→ fall back to Deepgram.")
    body(pdf, "correct_language(code, text): the language badge is checked against the script the "
              "words are written in. A Tamil Short's auto-captions came labelled 'ko' (Korean), so "
              "the badge said KO. Now, if at least half the letters are in a script that belongs to "
              "one language (Tamil, Telugu, Kannada, Malayalam, Bengali, Gujarati, Punjabi, Thai, "
              "Korean, Japanese kana, Greek, Hebrew and others) and the label disagrees, the label "
              "becomes that language. It runs on captions, on Deepgram results and on saved copies, "
              "so old wrong labels are fixed without a re-transcribe. Scripts shared by several "
              "languages (Latin, Devanagari, Arabic, Cyrillic, Chinese characters) are never "
              "relabelled, because the script alone can't tell Hindi from Marathi or Arabic from Urdu.")
    h2(pdf, "6.2  deepgram_service.py")
    body(pdf, "Used when captions are missing. ffprobe reads duration; ffmpeg splits into 5-min "
              "chunks; all chunks go to Deepgram at once (asyncio.gather); results merge with each "
              "chunk's timestamps shifted by its offset. Same dict shape as captions — and, unlike "
              "captions, it includes real per-WORD timestamps.")
    body(pdf, "Model: nova-3 with language=multi, which labels every word with its language; for "
              "each chunk, the language is the one most words are in (Hinglish → hi). For a long "
              "video (several 5-minute chunks) the video's label is the LAST chunk whose language "
              "isn't English, so a mostly-English talk with one Hindi chunk at the end is labelled "
              "Hindi. The older nova-2 "
              "guessed the language for the whole file and got it badly wrong: on 2-minute clips a "
              "Tamil film came back as 13 'Indonesian' junk words (nova-3: 149 Tamil words) and a "
              "Hindi show came back in English (nova-3: 378 Hindi/Hinglish words); English was the "
              "same. A temporary Deepgram error on one chunk (a real run got 408 on 1 of 4) used "
              "to fail the whole video, so each chunk retries twice (after 2 s, then 5 s) on HTTP "
              "408, 429, 500, 502, 503 or 504 or a network error; other errors (such as 402 'out "
              "of credit') fail at once. "
              "Cost estimate: about $0.0052 per audio minute for nova-3 multi, $0.0043 for nova-2.")
    h2(pdf, "6.3  youtube_service.py")
    body(pdf, "Metadata + audio download + low-res video download + playlist expansion via yt-dlp. "
              "Always uses a CLEAN url + noplaylist so a radio-mix URL can't pull a different video.")
    body(pdf, "get_frame_stream_url: for study-notes screenshots it asks yt-dlp for the video's HLS "
              "stream (480p or lower), which YouTube serves in chunks of a few seconds. ffmpeg can then "
              "fetch only the chunk around each screenshot instead of the whole file. If there is no "
              "such stream (or the lookup fails) it returns None and the caller downloads the video.")
    code(pdf, "clean_url = f'https://www.youtube.com/watch?v={video_id}'\n"
              "ydl_opts = { ..., 'noplaylist': True,\n"
              "  'extractor_args': {'youtube': {'player_client': ['android_music', 'mediaconnect']}} }\n"
              "for runtime in ('deno', 'node', 'bun'):   # first one installed wins\n"
              "    ydl_opts['js_runtimes'] = {runtime: {}}")
    body(pdf, "Playlists: extract_playlist_info lists every entry without downloading. Private, "
              "deleted or unavailable videos come back with NO title and NO duration (or a "
              "'[Private video]' placeholder), so they are skipped and counted — the response "
              "carries a 'skipped' number and the UI says how many were left out. Failures give an "
              "accurate message: the 'auto-mix/radio' text is only used for real RD lists; any other "
              "unloadable list says to check the link and that the playlist is public; and a list "
              "with nothing playable says so.")
    body(pdf, "Metadata and captions work without any special setup, but downloading the actual "
              "video/audio stream needs yt-dlp to solve YouTube's signature challenge. That takes an "
              "up-to-date yt-dlp[default] (which ships the solver) AND a JavaScript runtime. The "
              "service auto-detects deno / node / bun and enables the first one found. Cookies and "
              "a proxy (YTDLP_COOKIES_B64 / YTDLP_PROXY) apply to playlists too.")
    h2(pdf, "6.4  vision_service.py (Gemini)")
    body(pdf, "Model: set by GEMINI_VISION_MODEL. The code's default is gemini-flash-latest "
              "(Google's current Gemini Flash); this project's .env uses gemini-flash-lite-latest "
              "(Flash-Lite: cheaper, with its own separate free quota). There is NO automatic switch "
              "between them: when the quota runs out, the call fails, the app keeps working "
              "AUDIO-ONLY and says why. To get a fresh quota you change GEMINI_VISION_MODEL in .env "
              "by hand and restart the backend. The video is sent at LOW media resolution, which "
              "cuts the tokens a whole video costs; it is enough to read slides and on-screen text.")
    body(pdf, "Sends the video URL to Gemini, gets JSON moments {timestamp, end, frame, label, "
              "description}. 'frame' is the second inside the moment where the description is most "
              "clearly visible; the study-notes screenshot is taken there, and it is ignored if it "
              "falls outside its own moment. The video is cut into fixed windows (30 s for videos up to "
              "20 minutes, growing to at most 60 s) and the prompt lists every window, asking for "
              "exactly one row each — so the timeline has the same steady detail on every run. "
              "Robustness: URL normalisation, strict JSON parsing (MM:SS→seconds, drop "
              "bad rows, sort), retry on a transient Gemini 503 'high demand' (2s/5s/10s backoff — "
              "never on quota errors), and graceful empty [] on any other failure so it never "
              "breaks transcribe. When no visuals come back, the UI says so.")
    h2(pdf, "6.5  groq_service.py (LLM)")
    body(pdf, "summarize_transcript uses _build_context, which interleaves spoken lines and "
              "[VISUAL ...] lines chronologically up to the pause; chat (chat_with_sources) uses "
              "_build_indexed_context, the same lines but numbered so answers can cite them. "
              "generate_study_notes builds 'units' (one per visual moment, or transcript chunks if "
              "none), attaches the narration spoken during each, and asks Groq (JSON mode) to enrich "
              "each unit BY INDEX with a teaching note. The model first decides the video's KIND (it also "
              "gets the title): a 'lesson' gets study notes; a 'story' (film, drama, comedy, vlog, "
              "music) gets plain scene notes — what happens and who says what, never invented "
              "lessons — and the PDF says 'Scene notes' and lists 'Main Events' instead of 'Key "
              "Takeaways'.")
    body(pdf, "CHAT SOURCES: for chat, every context line is numbered, e.g. '[L12 03:27] ...'. The model "
              "must end its answer with 'SOURCES: 12, 15'. Code then splits that marker off, looks the "
              "numbers up, and returns each source's real time and text (max 5). The parser is "
              "deliberately forgiving: real answers put the marker inline at the end of a sentence or in "
              "bold, so it searches from the end and only accepts a tail that is nothing but numbers. "
              "If nothing is left once the marker is removed (the model sometimes writes ONLY "
              "'SOURCES: none' for an off-topic question), the answer becomes 'The video doesn't "
              "mention this, so I can't answer it from the video.' instead of a blank or the marker. "
              "If it cited lines but wrote no text, the answer becomes 'Here is the part of the "
              "video that covers this; see the sources below.' Each source's text is cut to 220 "
              "characters.")
    body(pdf, "SMALL SAFETY LIMITS: the fact-check ignores quotes shorter than 12 characters "
              "(too ambiguous to delete safely), and the answer check lists at most 5 unsupported "
              "parts. Token limits per request (max_tokens): summary 2,048, fact-check 4,000, chat "
              "answer 1,024, answer check 1,500, study notes 3,500. gpt-oss-120b is a reasoning "
              "model, so its hidden thinking counts against these limits too.")
    body(pdf, "FACT-CHECK: after the summary is written, a second call gets the same context and the "
              "summary, and returns JSON listing the EXACT QUOTES of statements the context does not "
              "support. The model never rewrites the summary — plain code deletes those quotes (a "
              "whole bullet if the quote is most of it, otherwise just the phrase). Then any heading "
              "whose lines were ALL removed is dropped too ('Lyrics', 'Key takeaways' left empty), but "
              "only a heading that had lines under it before the check, so a bold line that never had "
              "sub-points is never touched; if nothing at all is left, a sentence says nothing could be "
              "backed. When most of a summary is removed, the note under it adds that this is common "
              "for songs and clips with little speech. Matching ignores "
              "case, markdown marks and curly quotes/dashes. Result statuses: clean, revised, flagged "
              "(problems found but not locatable — summary kept as is) or skipped (any error — the "
              "summary is never lost). It uses low reasoning effort and retries once if Groq returns "
              "invalid JSON.")
    body(pdf, "RATE LIMITS: Groq's free tier allows about 8,000 tokens per MINUTE for this model, and one "
              "fact-checked summary of a few minutes of video needs about 10,000 — so the check is often "
              "told '429, try again in 16s'. The check turns off the Groq library's own quiet retries "
              "and handles this itself: it reads how long Groq asks it to wait (the retry-after header "
              "or the 'try again in Xs' text), sleeps that long plus a second, and tries again — at "
              "most 3 times, never more than ~65 s at once. A DAILY limit (requests or tokens per day) "
              "is not waited for, because it resets hours later; the check is skipped with a plain "
              "reason instead. A refused request is not counted as a request (Groq never processed "
              "it), but the waiting time is counted as time taken.")
    body(pdf, "ANSWER CHECK (check_answer_support): after a chat answer is on screen, a second small "
              "request asks: are the transcript lines this answer cites enough to back it? The "
              "checker sees only the cited lines plus the line before and after each (cited ones "
              "marked *), not the whole transcript, so it is cheap (about 3,000 tokens for a real "
              "answer, under a second) and stays inside Groq's per-minute limit. It answers JSON: "
              "verdict 'supported' (score 1), 'partly' (0.5) or 'unsupported' (0), the parts that are "
              "not backed, and one reason. An answer that cites no lines ('the video doesn't say') is "
              "'no_sources' and no request is made. Like the fact-check it never raises: unreadable "
              "JSON is retried once, one per-minute rate limit is waited out, a daily limit or any "
              "other error gives 'skipped' with a plain reason.")
    h2(pdf, "6.6  notes_service.py")
    body(pdf, "extract_frames: ffmpeg grabs one screenshot per visual moment, 4 at a time, from "
              "either the HLS stream (fast path) or a downloaded file (fallback). Each moment is "
              "photographed at its 'frame' second when Gemini gave one (never past the pause point), "
              "else at its start; a stalled stream chunk times out after 45 s. main.py downloads the "
              "whole video only when the stream gives fewer than half the screenshots. "
              "build_study_notes_pdf: fpdf2 lays out the title, key takeaways, and one "
              "section per moment — heading, the matching screenshot, and the teaching note — using "
              "the bundled Unicode font. Text in other scripts (DejaVu has no such glyphs) falls back to "
              "Noto Sans fonts: Devanagari (Hindi), Bengali, Gurmukhi, Gujarati, Odia, Tamil, Telugu, "
              "Kannada, Malayalam, Sinhala, Thai, Hebrew and Arabic are bundled (about 1.4 MB). "
              "Chinese/Japanese and Korean fonts are big (about 8 MB and 4.6 MB), so they are "
              "downloaded the first time they are needed and saved in data/fonts. The PDF only adds "
              "the fonts its text actually uses, and text shaping (uharfbuzz) joins letters and lays "
              "out right-to-left text. If a font or the download is missing, the PDF still builds.")
    body(pdf, "Two layout/quality details: (1) before drawing each section it measures the heading, "
              "the screenshot (from the image's real aspect ratio) and the first lines of the note, "
              "and starts a NEW PAGE if they won't fit together — otherwise a heading is stranded at "
              "the bottom of one page with its screenshot on the next. (2) extract_frames checks each "
              "grabbed frame; a solid black/white frame (a fade-in at 0:00, a cut) is re-grabbed 1, 2 "
              "and 3 seconds later, and if every try is blank the first frame is kept so the section "
              "still has an image.")
    body(pdf, "Before notes and frames are built, main.py THINS the visual moments (drop any <1s "
              "after the previous one, then sample evenly down to at most 20). The same thinned list "
              "feeds both the Groq notes and the screenshots, so every section has exactly its own "
              "frame, and the Groq request stays inside the free-tier token limit however long the "
              "video is. If Groq still answers 'request too large' (some scripts, like Tamil, use "
              "many tokens per letter), the notes are asked for once more with shorter transcript "
              "extracts (200 instead of 500 characters per moment).")
    h2(pdf, "6.7  storage.py (SQLite)")
    body(pdf, "Two tables. 'videos' holds one saved copy per video id: title, duration, thumbnail, "
              "language, the transcript (segments + words) and the visual moments, plus when it was "
              "saved and when visuals were last attempted. 'events' is the audit trail: kind "
              "(transcribe, cache_hit, summary, chat), session id, video, question, answer, sources, "
              "model, latency, token counts, an estimated cost and, for questions, a chat_id "
              "saying which conversation they belong to. A third table, 'usage', keeps one "
              "row per outside service an event used: provider (groq, gemini, deepgram), model, "
              "tokens in/out, audio seconds, the number of REQUESTS actually sent, and that "
              "service's estimated cost. The event's own token and cost columns are the totals.")
    bullets(pdf, [
        "A new connection per call (safe with FastAPI's threads); the schema is created on first use.",
        "Prices: Groq and Gemini per million tokens, Deepgram per audio MINUTE (it doesn't use "
        "tokens). Gemini models with 'lite' in the name get the cheaper Flash-Lite price. All "
        "prices are paid-plan estimates you can change in .env; free tiers cost nothing.",
        "Upgrading an old database: when the usage table is first created, older events that "
        "have tokens are copied into it as Groq (they could only have been Groq), and a re-run "
        "never copies them twice. Rows from before requests were counted get 2 for a summary "
        "that has a fact-check result (even a 'skipped' one — a check is only skipped after its "
        "request was sent, e.g. rate-limited) and 1 otherwise; a retried check (3) can't be "
        "known afterwards, so old numbers are a minimum.",
        "Requests vs uses: one summary is one USE of Groq but 2 REQUESTS (summary + check), or 3 "
        "if the check is retried; a check that fails is still counted, because it was sent. The "
        "page shows e.g. '7 requests (1 question + 3 summaries)'.",
        "get_video ignores copies older than CACHE_TTL_DAYS (30).",
        "If a saved copy has NO visuals (e.g. Gemini quota was out), Gemini is retried — but at most "
        "once an hour, so a quota-less key isn't hammered on every load.",
        "Search uses SQL LIKE with % and _ escaped, so typing '50%' searches for '50%'.",
        "The database holds people's questions, so data/ is gitignored and history auto-expires.",
    ])
    h2(pdf, "6.8  tracing.py (Langfuse, optional)")
    body(pdf, "Langfuse is a tool made for AI apps: it records each AI request as a timeline (prompt, "
              "answer, tokens, cost, time) and stores quality scores. Our own audit trail already "
              "records WHAT happened and what it cost; Langfuse adds the exact prompt the AI was "
              "given, every step inside one action, the scores, and charts over time.")
    bullets(pdf, [
        "One TRACE per user action: load-video, summary, chat, export-notes. It carries the "
        "browser session id (so one person's questions group together) and the video id. "
        "export-notes also has a 'screenshots' step showing how the frames were taken.",
        "Steps inside it: video-info, youtube-captions, download-audio, deepgram (one per chunk, "
        "with audio seconds and cost), gemini-visuals (tokens, cost, how many moments), and each "
        "Groq request — summary, fact-check, chat-answer, support-check, study-notes — with its "
        "messages, settings, answer, tokens and estimated cost.",
        "The answer check and the summary fact-check JOIN the original trace and nest INSIDE "
        "its first step: the backend returns the trace id AND that step's id (trace_span_id), "
        "the app sends both back with the check, and the check is attached under that step. "
        "They are also saved as SCORES: answer_supported (1 / 0.5 / 0) and "
        "summary_supported (the share of the summary's claims that the fact-check found backed).",
        "observe() is one small context manager used everywhere. Without keys it does nothing. "
        "Any error inside tracing is printed once and ignored, a failed step is marked ERROR but "
        "the app's own error still reaches the caller, and the library sends data in the "
        "background, so an unreachable Langfuse never slows or breaks a request.",
        "Nesting gotcha: the check runs in a SECOND request, after the 'chat' step has already "
        "ended, so the Langfuse library flags it as a new top-level step (two internal 'root' "
        "flags: one for steps joined by trace id, one for steps whose parent it can't see) and "
        "it showed up as its own row. We know the real parent, so those two flags are cleared "
        "on the check; verified against Langfuse Cloud that support-check is now a child of "
        "chat and not a root.",
        "Uses Langfuse's Python SDK v5 (built on OpenTelemetry). Parallel work (Gemini next to "
        "the transcript, Deepgram chunks) still nests correctly, because asyncio tasks and "
        "to_thread copy the current trace context.",
        "Privacy: traces contain questions and transcripts, so they live on Langfuse's servers "
        "(or your own, if self-hosted). Tests switch tracing off, so test data is never sent.",
        "Viewer feedback: the thumbs under an answer become the score user_feedback (1 or 0) on "
        "that answer's trace. The score has a fixed id (trace id + '-user_feedback'), so changing "
        "the vote REPLACES it instead of adding a second one, and taking the vote back deletes it.",
    ])
    h2(pdf, "6.9  evals/ (the chatbot test set)")
    body(pdf, "The checks above say whether an answer matches the lines it cites. They can't say "
              "whether the answer is RIGHT. For that you need questions whose answers you already "
              "know: a test set (also called an eval). It turns 'the chatbot seems good' into a "
              "number you can compare before and after a change.")
    bullets(pdf, [
        "chat_questions.json: 15 questions about three saved videos (two Shark Tank pitches and "
        "a Tamil Short). Each lists the words a right answer must contain, as groups: the answer "
        "needs one word from EVERY group (e.g. 'crore' or 'cr', AND '5%' or '5 per'). Three "
        "questions are about things the videos never say; the right reply there is to say so "
        "and cite no lines.",
        "chat_eval.py asks the REAL chatbot each question (same code as the app), runs the answer "
        "check, and grades it: answer_correct (1/0) and answer_supported (1/0.5/0). The whole run "
        "gets accuracy and avg_support. It waits out Groq's per-minute limit, so a run takes "
        "about 5 minutes and about 30 requests.",
        "With Langfuse keys, the questions are uploaded once as the dataset "
        "'youtube-chatbot-questions' (by id, so re-running never makes duplicates) and each run "
        "is a Langfuse EXPERIMENT: every answer is a trace with its scores, and runs can be "
        "compared side by side. --local runs without Langfuse; --limit N asks only N questions; "
        "--run-name gives the run a name (default: date and time). Every run also saves a JSON "
        "report in data/evals/ (gitignored).",
        "The first run scored 12 of 15. Reading the misses found two GRADER bugs and one real "
        "app bug. The model writes '5 %' and '2 percent' with a narrow no-break space (U+202F), "
        "so the grader now treats odd spaces as normal ones. The real bug: for an off-topic "
        "question the model sometimes wrote ONLY 'SOURCES: none', and the app showed that "
        "marker as the answer. Now an empty answer becomes 'The video doesn't mention this, so "
        "I can't answer it from the video.'",
        "The second run, after the fixes, scored 15 of 15, with average support 1.0 over the 12 "
        "checked answers, in 277 seconds. Answers vary between runs, so one run is a sample, "
        "not a guarantee; that is why each run is kept in Langfuse to compare.",
    ])

    # ---------------- Phase 7 ----------------
    pdf.add_page()
    h1(pdf, "Phase 7 — The Frontend (app.py)")
    body(pdf, "Streamlit re-runs the whole script on every interaction; st.session_state is the "
              "memory that survives.")
    h2(pdf, "Session state")
    body(pdf, "transcript_data, visual_segments, video_id, pause_time, summary, chat_history, "
              "chat_id (the saved conversation new questions go into), notes_pdf persist across re-runs and reset on a new video. A random per-session id "
              "(sid) is also kept; it is sent with every set/get of the pause point so the backend "
              "stores one pause per browser session instead of one global value.")
    h2(pdf, "The video player + live transcript sync")
    body(pdf, "build_player_html returns a self-contained HTML+JS block (rendered with st.iframe). It loads "
              "the YouTube IFrame API; a JS loop polls the real playback time every 100 ms and "
              "reveals transcript lines as their timestamps arrive, and posts the pause time to "
              "/api/set_pause.")
    body(pdf, "Sync subtlety: YouTube captions are PHRASE-level — one start time per line, no "
              "per-word timing. Faking even word-by-word timing made words drift out of sync with "
              "the speech, so each caption LINE is now revealed at its real start time, like "
              "subtitles. When the transcript comes from Deepgram instead, it carries real per-word "
              "timestamps, so each individual word lights up exactly when spoken.")
    body(pdf, "The sync works in BOTH directions: every 100 ms each word/row is shown if its time has "
              "passed and hidden if not, so seeking backwards hides lines that haven't been spoken "
              "yet (no spoilers). Elements are cached once instead of looked up by id on every tick, "
              "and the transcript JSON is escaped before going into the inline <script>, so a "
              "caption containing '</script>' can't break the page.")
    body(pdf, "Clicking any line of the live transcript jumps the video to that line's time and "
              "plays from there.")
    h2(pdf, "Visual Timeline, summary, chat, export")
    bullets(pdf, [
        "Visual Timeline: separate searchable panel, auto-expanded for visuals-only videos. If "
        "Gemini returned nothing, a note says so instead of silently hiding the panel. It is "
        "SPOILER-SAFE: it only lists moments up to the pause point (a checkbox reveals the rest; "
        "videos with no speech start with everything shown). It lives in its own fragment that "
        "re-reads the pause point every 5 seconds, so it follows the player without rerunning "
        "the page or touching the video. A small CSS rule keeps the self-refreshing panels at full "
        "opacity while Streamlit refreshes them (otherwise they flickered faded). Each moment's "
        "time is a '▶ 1:30' button that jumps the video there (same mechanism as the chat sources, "
        "below).",
        "Full Transcript panel: timestamped 30-second paragraphs (tiny caption pieces merged so it "
        "reads as sentences) in a scroll box, read-only, with a Download .txt button. Each "
        "paragraph's time is a '▶ 0:32' button that jumps the video there. It follows "
        "the same pause-point rule as the timeline. The pure logic lives in frontend/view_helpers.py "
        "so it can be unit-tested without Streamlit.",
        "Summary + chat live in an st.fragment so only that part re-runs. NOTE: a bare st.rerun() "
        "defaults to scope='app' and re-runs the WHOLE page; the chat uses "
        "st.rerun(scope='fragment') (with a safe fallback) so the player isn't touched.",
        "Chat draws your question and a 'thinking' bubble BEFORE the slow backend call, so the "
        "question never disappears while the answer is being written.",
        "Under each answer, a small sources box (its own st.iframe) lists '▶ 03:37' buttons. A click "
        "posts a 'yt_seek' message to the sibling frames; the player's script listens for it and "
        "calls player.seekTo(time). A picture icon marks a source that came from the screen, not speech. "
        "The Visual Timeline and Full Transcript use the same small frame and buttons "
        "(view_helpers._clickable_frame); the frame also reports its real height so no empty gap "
        "is left under it.",
        "Summary in two steps: the summary is shown as soon as it is written, with "
        "'Fact-checking the summary…' under it; then the same fragment calls /api/fact_check "
        "and the result replaces that line — a one-line result such as 'Fact-checked: 17 claims "
        "checked, 2 unsupported statements removed from the summary.' (or '…all supported.' when "
        "nothing was removed), and an expander listing what was removed (and "
        "anything flagged but kept). A checkbox (on by default) turns the check off. The 'pending' "
        "flag is cleared BEFORE the request, so an interrupted check is never sent twice.",
        "Answer check in two steps, like the summary: the answer appears first with 'Checking this "
        "answer against the transcript lines it used…' under it; then the fragment calls "
        "/api/chat/check and a one-line result replaces it — 'Checked: this answer is backed by "
        "the transcript lines below.' (green tick), 'Partly backed: some of this answer isn't in "
        "the transcript lines below.' (yellow), 'Not backed: the transcript lines below don't say "
        "this — treat this answer with care.' (warning) or 'This answer cites no transcript lines, "
        "so there was nothing to check.' (info) — with an expander listing the parts that aren't backed. The check runs "
        "AFTER the input box is drawn, so you can type the next question while it runs. A "
        "checkbox (on by default) turns it off.",
        "Thumbs up / thumbs down (st.feedback) under each answer. Each answer has its own random "
        "id, so the buttons keep their state when the chat re-runs; a click posts to "
        "/api/chat/feedback with the answer's audit id and trace id. A short pop-up (st.toast) "
        "then says 'Thanks, your vote is saved.', 'Vote removed.' or, if the backend could not be "
        "reached, 'Couldn't save your vote', because the thumbs look almost the same selected and hovered.",
        "Chat follows the LATEST pause: each question reads the live pause point from the "
        "backend (falling back to the summary's), so after watching on and pausing again you can "
        "ask about the new part without pressing 'Get AI Summary'. Each answer shows "
        "'Based on the video up to 5:00' so you know what it used.",
        "When a video comes from its saved copy, a note says '⚡ Loaded from your saved copy (saved "
        "X ago)' next to a 'Re-transcribe' button that forces a fresh run.",
        "A link under the header opens pages/Audit_Trail.py: count boxes that add up to the "
        "total (Questions + Summaries + Transcribed + Saved copy used), average answer time "
        "(chat and summaries only), estimated cost, a 'What each AI service used' row (Groq "
        "tokens, Gemini tokens, Deepgram minutes), charts per day, search/type/video filters, a "
        "table with 'Check', 'Feedback', 'AI used' and 'Audio (min)' columns and CSV download, one-event detail "
        "(sources, fact-check, answer check, per-service usage, Langfuse trace id), a 'delete history' button behind a confirm "
        "box, and a Saved videos tab with delete buttons. Empty cells show '—', not 'None'; with "
        "only one day of data the answer-time chart shows bars, since a line needs two points.",
        "The AI summary is rendered with native st.markdown (bold, nested bullets) and never as raw "
        "HTML, so model output can't inject markup. The video title is HTML-escaped too.",
        "If a playlist video fails to load, the error stays visible with a 'Skip → next in "
        "playlist' button, so one bad video never strands the user. A playlist panel also notes "
        "how many private/deleted videos were skipped when it loaded. A '⏭️ Next → <title>' "
        "button moves to the next playlist video at any time. Every card in the queue is clickable "
        "too: each card is a small Streamlit block with an invisible button laid over it (CSS), so "
        "a click anywhere on the card opens that video, forwards or back. Next, Skip and the cards "
        "all call one helper, go_to_playlist_video(i).",
        "SAVED CHATS: every question is saved with a chat_id. When a video loads, its most recent "
        "chat opens again (questions, answers, sources, answer checks and the viewer's thumbs up/down), "
        "and the chatbot is sent those earlier messages, so the conversation simply continues — "
        "even the next day, without making a summary first. The LEFT SIDEBAR lists the chats for "
        "the loaded video (first question + when it started; the open one highlighted), like "
        "ChatGPT; one click opens any of them. It is drawn by the page, not the chat fragment "
        "(a fragment may not write to the sidebar), so a click re-runs the page once; the "
        "player's frame is unchanged, so the video is not reloaded (checked in headless Chrome). "
        "The first answer of a new chat also re-runs the page once so the chat appears in the "
        "list. A 'New chat' button at the top starts an empty one (it replaced "
        "'Clear Chat'; nothing is deleted). Questions saved before chats had ids are grouped by "
        "the browser session they were asked in. In a reopened chat with no pause, a question "
        "uses the pause point of the chat's last answer; with no pause at all it asks the viewer "
        "to pause first, and the question box already says 'Pause the video where you are, then "
        "ask your question...' (worded as an instruction, because the chat area doesn't re-draw "
        "the moment the video is paused). The box has a fixed key, so a question typed while that "
        "text shows is not lost when it changes back (checked in headless Chrome). The chatbot may answer questions about the conversation itself ('what "
        "did I ask first?') from the earlier messages; facts about the video still come only from "
        "the transcript.",
        "Waiting limits on the frontend (how long it waits for the backend before giving up): "
        "chat 60 s, answer check 120 s, summary 120 s, fact-check 300 s (it may wait out Groq's "
        "per-minute limit), study-notes export 240 s, loading a video 600 s.",
        "Export posts the data to /api/export_notes and offers the PDF via st.download_button. "
        "'Up to pause point' reads the LIVE pause time from the backend, and the file is named "
        "after the video title.",
    ])

    # ---------------- Phase 8 ----------------
    pdf.add_page()
    h1(pdf, "Phase 8 — End-to-End Flows")
    h2(pdf, "Flow A — Transcribe")
    bullets(pdf, [
        "Frontend POSTs the URL to /api/transcribe.",
        "Backend looks up the video id in the database. A fresh saved copy is returned straight "
        "away (logged as cache_hit) — the steps below are skipped.",
        "Otherwise it reads metadata, then runs IN PARALLEL: (a) transcript (captions or "
        "Deepgram), (b) Gemini visual analysis.",
        "Merges into one response: segments + words + visual_segments, saves it, logs 'transcribe'.",
        "Frontend renders player, live transcript, and Visual Timeline.",
    ])
    h2(pdf, "Flow B — Summary  /  Flow C — Chat")
    body(pdf, "On pause/question, the frontend sends segments + visuals (+ pause/history). "
              "groq_service builds the chronological spoken+visual context and asks Groq. Chat is "
              "grounded ONLY in that context (RAG). The summary is shown first, then fact-checked in "
              "a second request whose result is added to the same audit row; the chat answer comes "
              "back with its sources and uses the latest pause point, then is checked against the "
              "lines it cites in a second request (its tokens are added to the same audit row, its "
              "time is not). Both are logged to the audit trail with timing, requests and token "
              "counts, and, with Langfuse keys, traced with the checks saved as scores.")
    h2(pdf, "Flow D — Export Study Notes (PDF)")
    bullets(pdf, [
        "Pick scope, click Generate. 'Up to pause point' uses the live backend pause time.",
        "Backend thins the visual moments (max 20), then runs IN PARALLEL: (a) Groq writes notes "
        "JSON; (b) ffmpeg screenshots from the chunked stream (full download only as fallback). Same list for both → one screenshot per section.",
        "fpdf2 assembles the PDF; bytes streamed back as a download named after the video title.",
    ])

    # ---------------- Phase 9 ----------------
    pdf.add_page()
    h1(pdf, "Phase 9 — Cross-Cutting Concepts")
    h2(pdf, "Async & parallelism")
    body(pdf, "Overlap independent slow calls with asyncio.gather; wrap blocking functions in "
              "asyncio.to_thread. Used in transcribe (audio || vision) and export (notes || frames).")
    h2(pdf, "Graceful degradation")
    body(pdf, "Every optional capability fails SOFT: no Gemini → []; no captions → Deepgram; "
              "screenshot fails → text-only PDF; LLM JSON fails → raw content. The app always "
              "produces something useful.")
    h2(pdf, "Saying WHY something failed")
    body(pdf, "Failing soft is not enough if the user can't tell a temporary limit from a broken "
              "app. friendly_errors.py recognises each service's errors by the library they come "
              "from (groq, google, yt_dlp, youtube_transcript_api, or a Deepgram URL) and turns "
              "limits into one sentence that says what happened and when it will work again — "
              "Groq per-minute vs daily limit, request too large, Gemini daily limit, Deepgram out "
              "of credit or busy, YouTube 'too many requests' / 'not a bot'. USAGE LIMITS (rate "
              "limits, quotas, out of credit, request too large) come back as HTTP 429 and the UI "
              "shows them as a yellow warning with an hourglass icon. Other recognised problems "
              "also get a plain sentence but keep their normal error code, so they show as a red "
              "error: a wrong or missing Groq or Deepgram key (the sentence names GROQ_API_KEY or "
              "DEEPGRAM_API_KEY; there is no such sentence for Gemini, which just goes audio-only) "
              "and Groq being down (5xx). Unknown errors keep their technical message.")
    bullets(pdf, [
        "Loading a video: /api/transcribe returns 'notices' — YouTube blocking captions (so "
        "speech-to-text was used), speech-to-text finding almost no words (under 10 a minute "
        "over 2+ minutes, naming the language it guessed), a saved copy that was kept, or no "
        "visual timeline because of Gemini's daily limit. They show under the video title.",
        "Study-notes PDF: the response carries an X-Notices header (URL-encoded JSON) when the "
        "notes fell back to plain transcript text or the PDF has no screenshots, with the reason.",
        "Summary, chat and playlist: the plain sentence replaces 'Summarization failed: "
        "RateLimitError…'. In chat it appears as the bot's reply.",
    ])
    h2(pdf, "Never replacing a good saved copy")
    body(pdf, "A Re-transcribe that comes back much worse (under half the text of the saved copy) "
              "keeps the saved transcript and says so; an empty new visual timeline keeps the "
              "saved one. A near-empty transcript made while YouTube was blocking us is not saved "
              "at all, so the next load tries the captions again instead of reusing junk for 30 "
              "days.")
    h2(pdf, "Respecting free-tier limits")
    bullets(pdf, [
        "Gemini: ~20 vision requests/day per model. Swap GEMINI_VISION_MODEL (e.g. from "
        "gemini-flash-latest to gemini-flash-lite-latest) for a fresh quota. "
        "Transient 503 'high demand' errors are retried; quota errors are not.",
        "Groq (gpt-oss-120b, free tier): about 8,000 tokens per minute and 100 requests per day "
        "(read from Groq's own x-ratelimit headers). Notes are capped at 20 moments so the request "
        "fits (40 asked for 9,916 tokens and failed); the fact-check waits out the per-minute limit instead of failing. Two summaries "
        "within about a minute will still be slow, because the first used up that minute.",
    ])
    h2(pdf, "Cleanup on failure")
    body(pdf, "Temporary files are removed in finally-blocks: downloaded audio, Deepgram chunk "
              "folders and the downloaded video are deleted even when a step fails, and the Gemini "
              "task is cancelled if the transcript fails — so errors don't leak disk or API calls.")

    # ---------------- Phase 10 (NEW: dedicated performance/latency) ----------------
    pdf.add_page()
    h1(pdf, "Phase 10 — Performance & Latency")
    body(pdf, "Latency was a first-class concern. Six techniques keep the app feeling instant even "
              "though it orchestrates several slow AI services.")
    h2(pdf, "1) Captions-first fast path")
    body(pdf, "Most videos have YouTube captions, which are free and return instantly. We only "
              "download audio and run Deepgram when there are NO captions — so the common case skips "
              "the two slowest steps (download + speech-to-text) entirely.")
    h2(pdf, "2) Parallel chunked speech-to-text")
    body(pdf, "When Deepgram is needed, ffmpeg splits the audio into 5-minute chunks and ALL chunks "
              "are sent concurrently with asyncio.gather. A 30-minute video becomes ~6 parallel "
              "requests, so wall-clock time is roughly one chunk instead of the whole file — a "
              "near-linear speedup. Each chunk's timestamps are shifted by its offset, then merged.")
    h2(pdf, "3) Transcript ∥ vision overlap")
    body(pdf, "Transcribe kicks off Gemini visual analysis and the audio transcript at the same "
              "time (asyncio.gather). The two longest operations run together instead of back-to-back, "
              "so total time is the slower of the two, not their sum. Gemini is also asked to "
              "watch at LOW media resolution, which cuts the tokens (and time) a whole video costs "
              "while still reading slides and on-screen text.")
    h2(pdf, "4) Notes ∥ frame-extraction overlap")
    body(pdf, "Exporting a study pack runs the Groq note-writing and the ffmpeg screenshot grabbing "
              "in parallel, then assembles the PDF once both finish. Screenshots come from the chunked "
              "stream, 4 at a time, instead of downloading the whole video first: on a 20-minute "
              "video the export went from about 3 minutes to about 25 seconds. Blocking calls are pushed off "
              "the event loop with asyncio.to_thread so they truly overlap.")
    body(pdf, "Net effect: the user waits for the single slowest stage of each operation, not the "
              "sum of every stage.")
    h2(pdf, "5) Saved copies (cache)")
    body(pdf, "The fastest call is the one you don't make. A repeat video is read from SQLite: on the "
              "test Hindi video a fresh load took ~15 s, the saved copy ~16 ms at the backend and "
              "about half a second end to end in the browser — with no YouTube, Deepgram, Gemini or "
              "Groq calls.")
    h2(pdf, "6) The hidden 2-second 'localhost' tax")
    body(pdf, "Timing the saved copy showed ~2.1 s through http://localhost but 16 ms through "
              "http://127.0.0.1. On Windows, 'localhost' is tried as IPv6 first; the backend listens "
              "on IPv4, so every request waited for that attempt to fail. The frontend now rewrites "
              "localhost to 127.0.0.1 (prefer_ipv4), which speeds up EVERY call — pause updates, "
              "summary and chat included.")

    # ---------------- Phase 11 (Testing) ----------------
    pdf.add_page()
    h1(pdf, "Phase 11 — Testing")
    body(pdf, "pytest, test-first. AI calls are mocked so the suite is fast, free, deterministic.")
    bullets(pdf, [
        "test_vision_service.py — parsing, URL normalisation, graceful-empty.",
        "test_groq_visual.py / test_groq_notes.py — context blending and note anchoring.",
        "test_notes_service.py — frame de-dup/cap, PDF builder returns valid bytes, blank-frame "
        "retry, 'heading stays on the same page as its screenshot', screenshots taken at the "
        "best second, a stalled stream keeping the frame it already has, and every script "
        "surviving into the PDF (that last one skips if PyMuPDF is not installed).",
        "test_transcribe_api.py / test_export_notes_api.py — endpoints with services mocked; the "
        "export uses the stream, downloads only as a fallback, and never shoots past the pause.",
        "test_youtube_video.py — clean-URL + noplaylist behaviour, and playlist handling "
        "(skip unavailable entries, accurate error messages).",
        "test_caption_service.py — original-language selection, mislabelled-track skipping, "
        "stripping of [Music]/[♪♪♪] tags, YouTube blocking reported as its own error, and a "
        "wrong language label corrected from the text's script (shared scripts never changed).",
        "test_transcribe_notices.py — the messages after a blocked/near-empty transcript or a "
        "Gemini daily limit, a good saved copy kept, junk not saved, Gemini given the length, "
        "and mislabelled captions and old saved copies shown with the right language.",
        "test_support_check.py — the cited lines plus neighbours, no request without sources, "
        "verdict → score, unreadable/unclear answers skipped, one rate limit waited out, daily "
        "limits and crashes never raise, and the audit row gets the check's tokens but not its time.",
        "test_tracing.py — off without keys or with LANGFUSE_TRACING=off, app errors still raised, "
        "a broken Langfuse never breaks a request, and (with the real library writing to memory) "
        "a question and its check form ONE trace with session, video, tokens, cost and the "
        "answer_supported score, with the check nested inside 'chat' and not flagged as a "
        "root; the summary's fact-check nests inside 'summary'; summary_supported is the share "
        "of backed claims.",
        "test_friendly_errors.py — Groq/Gemini/Deepgram/YouTube limits → one sentence and 429, "
        "unknown errors unchanged, and the export's X-Notices header.",
        "test_robustness_fixes.py — per-session pause store, moment thinning (1:1 screenshots), "
        "Gemini 503 retry (and no retry on quota), JS-runtime detection, Deepgram temp cleanup.",
        "test_view_helpers.py — spoiler limits for the timeline and transcript, paragraph merging, "
        "HTML escaping, timestamped .txt output, the sources box, fact-check notes, the thumbs "
        "pop-up text (a failed save never says 'saved'), 'saved X ago', "
        "and the localhost→127.0.0.1 rewrite.",
        "test_storage.py — save/load, expiry, upsert, search escaping, stats, purge, per-service "
        "usage totals, Flash-Lite pricing, request counts, and upgrading an old database "
        "(Groq backfill, request counts for old summaries, safe to run twice).",
        "test_groq_sources_factcheck.py — the SOURCES marker in every format seen from the real "
        "model (own line, inline, bold), and the fact-check: removal, partial removal, flagged, "
        "retry on bad JSON, never raising, and the Groq request count (chat 1, summary 2, "
        "retried check 3, failed check still counted), and rate limits: reading Groq's 'try again "
        "in Xs' hint, waiting then succeeding, giving up after 3 waits, never waiting for a daily "
        "limit, and rebuilding the summary's context for a later check.",
        "test_cache_audit_api.py — cache hit, refresh, expiry, the 1-hour visual retry, a broken "
        "database not breaking transcribe, the audit/cache endpoints, Gemini tokens logged on "
        "transcribe, captions and saved copies logged as free, Deepgram minutes when there "
        "are no captions, and a separate fact-check adding to the summary's audit row.",
        "test_vision_service.py — also Gemini's reported token counts (thinking tokens count "
        "as output), Deepgram's reported audio length, and the window list in the prompt "
        "(30-60 s by video length, HH:MM:SS over an hour).",
        "test_groq_notes.py — also the 'too large' retry with shorter narration, no retry on other "
        "errors, 'Scene N -' prefixes removed from headings, and story vs lesson notes.",
        "test_deepgram_languages.py — nova-3 multi settings, the language most words are in, and "
        "retrying a temporary Deepgram error but not 'out of credit'.",
        "test_eval_and_feedback.py — the questions file is well formed, grading (word groups, "
        "odd spaces, 'not in the video' questions), run totals, the Langfuse evaluators, a whole "
        "run with Groq mocked, a missing transcript, rate-limit waits, the dataset created once, "
        "an answer that is only 'SOURCES: none' turned into a sentence, and feedback: saved, "
        "replaced, taken back, bad values refused, working without Langfuse.",
        "test_saved_chats.py — questions grouped into chats (newest first, per video), a reopened "
        "chat keeps its answers, sources, check and vote, continuing sends the earlier messages, "
        "old rows grouped by browser session, and the sidebar label (first question, start time).",
        "test_factcheck_headings.py — headings emptied by the fact-check are dropped (built from a "
        "real dance Short's summary), a heading with a point left stays, a bold line that never had "
        "points is untouched, '##' and 'Title:' headings, nothing left -> a sentence, and the "
        "'mostly removed' note.",
    ])
    body(pdf, "tests/conftest.py points the database at a temporary file for every test, so tests "
              "never touch the real data/app.db.")
    body(pdf, "211 tests pass (plus 3 optional PDF-text checks that skip without PyMuPDF). Real-network "
              "behaviour (YouTube, Gemini, Groq) is checked by hand against a running backend, and the "
              "new features were also driven end to end in headless Chrome over several runs (19 of 19, "
              "22 of 22 and, latest, 27 of 27 checks passed — including: summary shown while its check "
              "is still running, the check result replacing it, a chat answer using a later pause at "
              "5:00, and the answer check and audit Check column).")
    body(pdf, "Beyond the unit tests, answer QUALITY is measured by the chatbot test set "
              "(evals/, section 6.9): 15 real questions to the real chatbot, graded against known "
              "answers — 12 of 15 on the first run, 15 of 15 after the fixes it led to. It is run "
              "by hand (python -m evals.chat_eval), not with pytest, because it spends real Groq "
              "requests.")

    # ---------------- Phase 12 (Run) ----------------
    pdf.add_page()
    h1(pdf, "Phase 12 — How to Run the Project")
    h2(pdf, "One-time setup")
    code(pdf, "python -m venv venv\n"
              "venv\\Scripts\\activate\n"
              "pip install -r requirements.txt     # includes pytest for the tests\n"
              "pip install pymupdf                 # optional: 3 extra PDF-text tests\n"
              "# Install ffmpeg; ensure 'ffmpeg' & 'ffprobe' on PATH\n"
              "# Install Node.js (or deno) - yt-dlp needs a JS runtime for downloads\n"
              "# Create backend/.env: DEEPGRAM_API_KEY, GROQ_API_KEY, GEMINI_API_KEY\n"
              "# (optional) LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY for tracing\n"
              "\n"
              "# Later, keep the downloader current (old yt-dlp => HTTP 403):\n"
              "pip install -U \"yt-dlp[default]\"")
    h2(pdf, "Run it (two terminals)")
    code(pdf, "# Terminal 1 (backend)\n"
              "python -m uvicorn backend.main:app --host 127.0.0.1 --port 8011\n"
              "\n"
              "# Terminal 2 (frontend)\n"
              "venv\\Scripts\\streamlit run frontend/app.py --server.port 8502")
    body(pdf, "Open  http://localhost:8502  (8501 may already belong to another app on your "
              "machine; if the page isn't this project, use a free port.)")
    body(pdf, "Note: --host 127.0.0.1 means only this computer can reach the backend. That "
              "matters because its DELETE endpoints have no login. Use --host 0.0.0.0 only if "
              "another device on your network really needs to reach it.")
    h2(pdf, "Useful checks")
    code(pdf, "http://localhost:8011/api/health     # backend health\n"
              "http://localhost:8011/docs           # interactive API docs\n"
              "python -m pytest tests/ -v           # run the tests\n"
              "python -m evals.chat_eval            # chatbot test set (~5 min, ~30 Groq requests)\n"
              "python -m evals.chat_eval --limit 3 --local   # quick try, nothing sent to Langfuse\n"
              "python scripts/build_explanation_pdf.py       # rebuild this PDF")
    body(pdf, "Windows: do NOT use uvicorn --reload; restart manually after edits. "
              "Tip: if uvicorn says '10048 / only one usage of each socket address', the backend is "
              "already running — check /api/health before starting another.")

    # ---------------- Phase 13 (Glossary) ----------------
    pdf.add_page()
    h1(pdf, "Phase 13 — Glossary for Beginners")
    gloss = [
        ("API / Endpoint", "URLs one program calls to ask another to do work (e.g. /api/transcribe)."),
        ("Backend / Frontend", "Backend = server doing the work; Frontend = the UI you see."),
        ("JSON", "Text format (key: value) used to send data between frontend and backend."),
        ("Pydantic model", "A class that defines and validates the shape of JSON data."),
        ("LLM", "Large Language Model (on Groq, default gpt-oss-120b) — writes summaries and answers."),
        ("JS runtime", "Node.js / deno / bun — lets yt-dlp run YouTube's signature challenge so downloads aren't refused with 403."),
        ("RAG", "Answering using ONLY provided context, so the AI can't invent facts."),
        ("STT", "Speech-To-Text — turning spoken audio into written words (Deepgram)."),
        ("Vision model", "An AI that can 'see' video/images (Gemini) and describe them."),
        ("Async / to_thread", "Running slow waiting tasks together / off the main thread, without freezing."),
        ("Graceful degradation", "When an optional feature fails, the app keeps working with less."),
        ("Session state", "Streamlit's memory that survives the script re-running on each click."),
        ("Cache", "A saved copy of a slow result, reused so the slow work isn't repeated."),
        ("SQLite", "A complete database stored in one file; Python can use it with no extra install."),
        ("Audit trail", "A log of who asked what, when, and what came back — for review and cost tracking."),
        ("Fact-check", "A second AI pass that checks the summary against the transcript and removes unsupported claims."),
        ("Answer check", "A second, small AI pass that says whether a chat answer is backed by the transcript lines it cites."),
        ("Tracing / trace", "A recorded timeline of one action and every step inside it (here: in Langfuse)."),
        ("Score / evaluator", "A number saved on a trace that says how good the result was (e.g. answer_supported = 1)."),
        ("Test set / eval", "Fixed questions with known answers, asked again after every change so quality is measured, not guessed."),
        ("Dataset / experiment", "In Langfuse: the stored test questions, and one recorded run over them with its scores."),
    ]
    for term, desc in gloss:
        pdf.set_font("Deja", "B", 10.3); pdf.set_text_color(*DARK)
        pdf.multi_cell(0, 5.2, term, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Deja", "", 10.0); pdf.set_text_color(50, 50, 60)
        pdf.multi_cell(0, 5.0, "   " + desc, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(0.5)

    # ---------------- Phase 14 (Interview) ----------------
    pdf.add_page()
    h1(pdf, "Phase 14 — Interview Questions & Answers")
    body(pdf, "Tricky questions an interviewer might ask about THIS project — with strong answers. "
              "These cover the speech-to-text pipeline, the visual timeline, the live-sync and export "
              "fixes, the real challenges faced, and how each was solved.")

    h2(pdf, "A. Speech-to-Text (audio → text)")
    qa(pdf, "How do you turn the video's audio into text?",
       "Two-tier. First I try YouTube's own captions via youtube-transcript-api — free, instant, "
       "accurate. Only if a video has no captions do I download the audio with yt-dlp and send it to "
       "Deepgram (Nova-3, multi-language mode) for speech-to-text. Captions-first keeps it fast and cheap.")
    qa(pdf, "Deepgram is slow on long audio. How did you speed it up?",
       "I split the audio into 5-minute chunks with ffmpeg and send ALL chunks to Deepgram "
       "concurrently with asyncio.gather. A 30-minute video becomes ~6 parallel requests, so "
       "wall-clock time is roughly one chunk instead of the whole file — a near-linear speedup.")
    qa(pdf, "If you transcribe chunks separately, how do the timestamps stay correct?",
       "Each chunk's transcript starts at 0. I remember each chunk's OFFSET (chunk index × 300s) and "
       "add it to every word/segment timestamp before merging, then sort by start time. So a word at "
       "0:12 in chunk 3 becomes 10:12 globally.")
    qa(pdf, "Captions came back in the WRONG language (Arabic on an English video). Why, and how did "
            "you fix it?",
       "Popular videos carry community-translated MANUAL caption tracks in dozens of languages, and "
       "my code took the first one listed — which happened to be Arabic. Fix: the AUTO-GENERATED "
       "track is always in the language actually spoken, so I read its language code, treat it as the "
       "'original language', and fetch that first. English video → English, Hindi video → Hindi.")
    qa(pdf, "Even after that, a Hindi video's transcript showed up in ENGLISH. The badge said 'HI' but "
            "the text was English. What was going on?",
       "The video had TWO tracks both labelled 'hi': the genuine auto-generated Hindi one, AND a "
       "MANUAL track whose text was actually English (the creator filed English subtitles under the "
       "Hindi code). The library prefers manual over auto for the same code, so it returned the "
       "English text while still reporting the code as 'hi' — hence English words with a HI badge. A "
       "label alone can't be trusted.")
    qa(pdf, "So how did you make it robust for ANY language?",
       "I VALIDATE a track's text against its language code by SCRIPT: genuine Hindi/Tamil/Arabic/… "
       "is mostly non-ASCII letters, so a 'hi' track that's all ASCII is a mislabelled translation and "
       "gets skipped — the code then falls through to the real Hindi track. I also demoted the global "
       "language list to a last resort, so the video's OWN original-language track always wins. Result: "
       "the live transcript is always in the spoken language — English→English, German→German, "
       "Hindi→Hindi — and it's covered by unit tests for each case.")

    pdf.add_page()
    h2(pdf, "B. Visual understanding (video → timeline)")
    qa(pdf, "How does the app 'see' what's in the video?",
       "I pass the YouTube URL directly to Google Gemini (a multimodal model) with a prompt asking "
       "it to return JSON moments — a timestamp, a short label, and a description of what's on "
       "screen. I parse that into a searchable Visual Timeline and also feed it into the summary and "
       "chat so answers reflect what was SHOWN, not just said.")
    qa(pdf, "What happens when the Gemini free-tier quota runs out?",
       "The quota is about 20 requests/day per model. When it's hit, analyze_video_visuals returns "
       "an empty list and the app continues audio-only, and the user is told why. The vision model "
       "is set in .env (GEMINI_VISION_MODEL): the code defaults to gemini-flash-latest, and I run "
       "gemini-flash-lite-latest, which is cheaper and has its own quota. Switching is a manual "
       ".env change plus a backend restart, not automatic.")

    h2(pdf, "C. Live transcript sync")
    qa(pdf, "The live transcript drifted out of sync with the speech on caption videos. Why, and how "
            "did you fix it?",
       "YouTube captions are PHRASE-level: one start time per line, with no per-word timing. The UI "
       "was faking word-by-word timing by spreading each line's words evenly across the gap to the "
       "next line — so words appeared at invented times that didn't match the audio (and "
       "auto-generated caption timing already lags slightly). Fix: reveal each caption LINE at its "
       "real start time, like subtitles, which stays accurate at the line level. For exact per-word "
       "sync, the transcript can come from Deepgram, which provides real word timestamps.")

    h2(pdf, "D. Study-notes PDF generation")
    qa(pdf, "Your notes had only 4 sections and no images, even though the video had 38 visual "
            "moments. Why?",
       "I had asked the LLM to 'make one section per visual moment and reuse its timestamp', but it "
       "collapsed them into ~4 thematic sections with INVENTED round timestamps (2:40, 5:00). Since "
       "the PDF matches screenshots to sections by timestamp, those fake timestamps matched no real "
       "frame → no images.")
    qa(pdf, "How did you fix the sparse-notes-and-missing-images problem?",
       "I stopped trusting the LLM for structure. I build the sections DETERMINISTICALLY from the "
       "real visual moments (exact timestamps), and only ask the LLM to ENRICH each one BY INDEX "
       "with a heading and a teaching note. Now there's one section per real moment and the "
       "timestamps are exact. (A later refinement — see the cap question below — made sure every "
       "section really gets its own screenshot.)")
    qa(pdf, "With 53 visual moments, some sections still had no screenshot and others showed a "
            "neighbouring slide. Why?",
       "Frame extraction was capped at 40 and sampled evenly, but the notes still had one section per "
       "moment. So 7 of 53 sections had no frame within tolerance and 6 borrowed the nearest "
       "(wrong) one. Fix: thin the moments ONCE in the backend (drop <1s duplicates, sample evenly to "
       "40) and feed that same list to both the Groq notes and the frame extractor. Sections and "
       "screenshots are now 1:1 — I verified 40 sections with 40 embedded images. It also shrinks "
       "the Groq request. (The cap was later lowered from 40 to 20, because 40 moments no longer "
       "fit gpt-oss-120b's 8,000 tokens a minute — see 'only 4 sections' below.)")
    qa(pdf, "The PDF came out text-only — screenshots silently never appeared. What was wrong?",
       "Every video download got HTTP 403, though metadata and captions worked (which hid the "
       "problem). The export is deliberately best-effort, so it swallowed the error and produced a "
       "text-only PDF. Root cause: YouTube stream URLs need a signature challenge solved by a JS "
       "runtime plus yt-dlp's solver script. The machine had an OLD yt-dlp whose bundled solver "
       "crashed under Node 24 (addOnDisposeCallback is not a function) — even though the project's "
       "requirements already asked for a newer one. Fix: upgrade to yt-dlp[default] (pinned in both "
       "requirements files) and auto-detect deno/node/bun in code. Lesson: my first fix (just "
       "enabling the runtime) did NOT work — I only found the real cause by reading yt-dlp's "
       "verbose output and testing each hypothesis.")
    qa(pdf, "Half the section headings in the PDF sat at the bottom of a page, away from their "
            "screenshot. How did you find that and fix it?",
       "The checks all passed — 40 sections, 40 screenshots — so the bug was invisible to counting. "
       "I rendered the pages to images and LOOKED at them, then measured it: 20 of 40 headings were "
       "stranded. fpdf2 breaks pages automatically wherever the text runs out, with no idea that a "
       "heading and its image belong together. Fix: measure each section first (heading + the image's "
       "real height from its aspect ratio + about three lines of note) and call add_page() when it "
       "won't fit. Result: 0 of 40 stranded, and a regression test records which page each heading "
       "and image lands on — I confirmed it FAILS on the old code, so it really guards the bug. The "
       "trade-off is some white space at page bottoms.")
    qa(pdf, "The first screenshot in the PDF was a black rectangle. Why, and what about other blank "
            "frames?",
       "The first moment is at 0:00 and many videos fade in from black, so ffmpeg grabbed a solid "
       "black frame. Fix: after each grab, check whether the image is one flat colour (tiny "
       "grayscale copy, very low spread, nearly black or nearly white). If so, try again 1, 2 and 3 "
       "seconds later; if every try is blank, keep the first so the section still has an image. That "
       "also handles black cuts mid-video. Note the frame stays keyed to the moment's own timestamp, "
       "so it still matches its section.")
    qa(pdf, "One bad playlist entry made the whole playlist fail to load. What happened?",
       "In a real playlist, 5 of 19 entries were private/deleted videos that yt-dlp returns with "
       "title None and duration None. Pydantic requires a string title, so one such entry failed "
       "validation for the whole response — and the user saw a pydantic message, or the misleading "
       "'it may be a radio mix' text. Fix: skip entries that are placeholders or have neither title "
       "nor duration, keep entries that merely lack a title as 'Untitled video', return a 'skipped' "
       "count that the UI displays, and raise a specific error when nothing is playable. The "
       "'radio mix' message is now only for real RD lists. Verified on that real playlist: 14 loaded, "
       "5 skipped; a 47-video playlist still loads fully.")

    qa(pdf, "The Full Transcript box and Visual Timeline were hard to use and gave away the ending. Fix?",
       "Testing a 19-minute Hindi video showed two problems. The Full Transcript was one editable "
       "300px text box holding ~3,500 words with no timestamps, no copy or download, and it ignored "
       "the pause point — so it revealed the whole video while the summary, chat and PDF respected "
       "'watched so far'. The Visual Timeline had the same leak (it listed a late scene at 18:27 "
       "while paused at 2:40). Fix: both now show only what is up to the pause point, with an "
       "opt-in checkbox for the rest; the transcript becomes read-only 30-second timestamped "
       "paragraphs with a .txt download. Because the page only learns of a new pause when it "
       "reruns, each panel is an st.fragment(run_every=3s, later 5s) that re-reads the pause point — the "
       "video iframe sits outside it and isn't touched. Verified headlessly (no pause: nothing "
       "shown; paused at 1:00: 20 of 52 moments and 2 paragraphs; checkboxes reveal all). The "
       "refresh was later slowed to 5 seconds to stop the panels flickering (see section F).")
    qa(pdf, "The fact-check left empty headings in a summary. Why, and what did you change?",
       "Testing an 18-second Hindi dance Short: the check removed 6 of 7 statements (each quoted a "
       "lyric, which IS in the transcript, plus the model's own interpretation, which is not), and "
       "'Lyrics (first few lines)' and 'Key takeaways' were left as headings with nothing under "
       "them. The removal deleted lines but never looked at the structure. Fix: after removing, "
       "drop a heading only if it had lines under it before and has none now (worked out from "
       "indents and heading marks, bottom up so nested empties go too); a summary with nothing left "
       "shows a sentence instead of going blank, and the note says when most was removed (common "
       "for songs). 6 tests, built from that real summary; the user re-ran the Short and the "
       "summary showed no empty headings.")
    qa(pdf, "If I come back tomorrow to the same video, can I continue my chat?",
       "At first no: the chat lived only in the browser session, so a refresh or a new day "
       "started empty, although every question was already in the audit table. Now each question "
       "is saved with a chat_id; loading a video reopens its latest chat and sends the earlier "
       "messages to the model; the chats are listed in the left sidebar like ChatGPT (first put in a dropdown above the chat, which a tester found confusing) and 'New chat' starts fresh. "
       "Old rows without a chat_id are grouped by browser session, so earlier conversations "
       "appear too. Tested with 5 new tests and in the real app in headless Chrome: the latest "
       "chat continued on load, an older chat opened with its saved votes, and asked 'which "
       "question did I ask first in this chat?' the bot named it. That last one first failed "
       "('not in the transcript') because the prompt allowed only transcript facts; one sentence "
       "now lets it answer questions about the conversation itself. Limits: there is no login, "
       "so everyone on the same computer shares the saved chats, and they are kept for 90 days "
       "like the rest of the audit trail.")
    qa(pdf, "Can you click a time in the Full Transcript or Visual Timeline to jump the video?",
       "At first no: only the live transcript and the chat sources were clickable; the other two "
       "panels showed their times as plain text, which a tester noticed. Fix: both panels are now "
       "drawn in the same small frame as the chat sources, with '▶ M:SS' buttons that post the "
       "same 'yt_seek' message to the player. The risk was that these panels refresh every 5 "
       "seconds, so a frame might reload and flicker each time; checked in headless Chrome: after 7 "
       "seconds the frames were the same, not reloaded, and clicking ▶ 1:30 and ▶ 1:03 sent 90 and "
       "63 seconds to a stand-in player. Text stays HTML-escaped (tests cover it), and the user "
       "confirmed the video jumps in the real app.")
    qa(pdf, "Hindi words vanished from the exported PDF. Why, and how did you fix it?",
       "I loaded a Hindi Shark Tank video and exported its notes: the cover's 'Video:' line (the "
       "YouTube title) lost every Hindi word and Hindi in notes came out blank, with no error. Cause: "
       "the bundled DejaVu Sans font contains 0 of the 128 Devanagari glyphs, and fpdf2 silently "
       "skips characters a font lacks — so the claim that the bundled font handles non-Latin "
       "transcripts was wrong for Indic scripts. Fix: bundle Noto Sans Devanagari (SIL Open Font "
       "License; license file included) as a FALLBACK font, so Latin stays in DejaVu and only Hindi "
       "characters use Noto, and turn on text shaping (uharfbuzz) because Devanagari letters and "
       "vowel signs must be joined, not drawn side by side. It is best-effort: if the font file or "
       "library is missing the PDF still builds. Verified on a rendered test page and on a real "
       "export of that video (the Hindi title now appears intact); a regression test fails when the "
       "fix is switched off.")
    qa(pdf, "Any known limitations left?",
       "Honest list: (1) the PDF covers Latin, Indian scripts, Sinhala, Thai, Arabic, Hebrew and "
       "Chinese/Japanese/Korean; rarer scripts (Ethiopic, Khmer, Tibetan...) still drop out, "
       "Arabic/Hebrew paragraphs are left-aligned, and Japanese uses Chinese-style glyphs. (2) Gemini's "
       "'best second' is its own estimate, so now and then a screenshot can still miss what the "
       "note describes; videos saved before this change need one Re-transcribe to get it. "
       "(3) The no-caption path (audio + Deepgram) was not exercised end to end locally. "
       "(4) I verified the player swap to st.iframe headlessly (same sandboxed srcdoc iframe), but "
       "play/pause/seek in a real browser is for the user to confirm. (5) The fact-check is a "
       "second opinion, not a guarantee: it catches some unsupported statements but not all, and "
       "results vary between runs. (6) Clicking a source was verified to CALL player.seekTo with "
       "the right time; headless Chrome can't play video, so watching it move is for a real "
       "browser. (7) The audit/cache DELETE endpoints have no login — fine on a backend bound to "
       "this computer, not if it were put online. (8) The cost on the audit page is an estimate "
       "from list prices; the Deepgram minutes path is covered by tests but was not run on a real "
       "caption-less video (that would spend Deepgram credit). (9) There is no live site right "
       "now: it runs on this computer. (10) The test set is small (15 questions, 3 videos), so "
       "15 of 15 is a good sign, not proof. Fixed since an earlier version of this list: music tags and the "
       "deprecated components.html (see next answer).")
    qa(pdf, "What small polish items did you fix at the end?",
       "Three. (1) Captions contain non-speech tags like [♪♪♪], [Music] or the Hindi-language equivalent that "
       "cluttered the transcript and the LLM context; a small clean_caption_text strips bracketed "
       "tags and music notes and drops lines that were only a tag (Rick Astley 61 -> 60 lines, no "
       "tags left; the 548-line Hindi video unchanged in count). (2) The exported PDF used fpdf2's "
       "default justified alignment, which stretched short lines like the title into big word gaps; "
       "all PDF text is now left-aligned. (3) Streamlit said components.html would be removed after "
       "2026-06-01 (already past), so the player now uses st.iframe: both enqueue the same iframe "
       "element with srcdoc and the same sandbox, and the player page already hides its own "
       "scrollbars. Backend restarted and a real export re-run to confirm; all tests passed "
       "(64 at that time).")

    pdf.add_page()
    qa(pdf, "The notes just described the screen ('an image appears'). How did you make them teach?",
       "For each visual moment I gather the NARRATION spoken during its time window and pass that to "
       "the LLM, instructing it to explain the CONCEPT from the narration and interpret what the "
       "diagram INDICATES — not describe pixels. The result reads like real revision notes.")
    qa(pdf, "A long video's notes request hit Groq's tokens-per-minute limit (HTTP 413). Fix? "
            "(This was on the older llama model, 12,000 a minute; gpt-oss-120b allows 8,000.)",
       "I trimmed the per-moment narration sent to the model and lowered max_tokens so the whole "
       "request stays under the free-tier limit; if it still fails, it falls back to using the raw "
       "narration as the note. Trimming alone didn't scale with the NUMBER of moments, so the backend "
       "now also caps the moments before the request is built (40 then, 20 now).")
    qa(pdf, "Summary, chat and notes suddenly all failed with a 404 'model_not_found'. Why?",
       "Groq retired llama-3.3-70b-versatile for this key. The model name was also pinned in "
       ".env, which overrides the code default — so changing only the default would not have helped "
       "locally. Fix: new default openai/gpt-oss-120b in code, README and .env.example, and the pinned "
       "value updated in .env. I found the replacement by listing the models the key can actually "
       "use. Lesson: model names are configuration with an expiry date, and the server's .env needs "
       "the same change.")
    qa(pdf, "The AI summary showed raw '**' and '- ' characters. Why, and is there a security angle?",
       "The summary was glued into an HTML string with unsafe_allow_html, and Markdown isn't parsed "
       "inside a raw HTML block — so the model's bold and bullets showed literally. It was also "
       "unescaped model output inside HTML. Fix: render it with native st.markdown (no "
       "unsafe_allow_html) inside a bordered container; the video title is HTML-escaped. Streamlit "
       "strips <script>, but unescaped model/title text could still inject layout or links.")
    qa(pdf, "When the app was online (on an earlier server, now shut down), two people used it at "
            "once. What could go wrong?",
       "The 'where did you pause' value was ONE global variable on the server, so user B's pause "
       "overwrote user A's — A's summary or 'Up to pause point' export would silently use B's time. "
       "Fix: the browser session gets a random id; the player and the UI send it with every "
       "set/get, and the backend stores a dict of session → time, bounded to 500 entries with the "
       "oldest evicted.")
    qa(pdf, "You seek backwards in the video — what happened to the live transcript?",
       "It kept showing lines that hadn't been spoken yet, because the JS only ever added "
       "'visible' classes and never removed them. Fix: every tick sets each word/row to the state "
       "for the current time in both directions, using cached elements instead of 1000s of "
       "getElementById calls. I validated it by running the generated script in Node with a fake "
       "DOM: t=5 → rows 1,1,0; t=8 → 1,1,1; seek back to t=2 → 1,0,0; t=0.5 → none.")
    qa(pdf, "The code comment said chat only re-runs a fragment, but the whole page was re-running. "
            "How?",
       "st.rerun() defaults to scope='app' — even when called from inside an st.fragment. The fix is "
       "st.rerun(scope='fragment'), but that raises if the fragment is running as part of a "
       "full-app rerun, so it is wrapped in a helper that falls back to a normal rerun. My own test "
       "run caught that exception before it could reach users.")
    qa(pdf, "The 'Up to pause point' export returned the WHOLE video even though you'd paused. Why?",
       "The export button read st.session_state.pause_time, which is only populated AFTER clicking "
       "'Get AI Summary'. Paused-then-exported sent 0, and the backend treats 0 as 'no pause → whole "
       "video'. Fix: the export now reads the LIVE pause time from the backend (/api/get_pause) — the "
       "same place the player stores it on every pause — so the scope matches where you actually "
       "stopped. (The download is also named after the video title now, not the raw video ID.)")

    h2(pdf, "E. Architecture, performance & curveballs")
    qa(pdf, "Why split into a separate frontend and backend instead of one Streamlit app?",
       "Separation of concerns and reuse. The backend is a clean JSON API with no UI assumptions, "
       "so it can be tested independently, scaled separately, and reused by another client (mobile, "
       "CLI) without touching the UI.")
    qa(pdf, "How do you keep the chatbot from hallucinating?",
       "It's RAG: the system prompt instructs the model to answer ONLY from the provided transcript "
       "+ visual context, and to say so honestly if the answer isn't there. The context is also "
       "scoped up to the pause point, which doubles as a no-spoiler feature. On top of that, each "
       "answer now shows its SOURCES, so the user can click and check it against the video; a "
       "second request checks the answer against those lines; summaries are fact-checked; and a "
       "15-question test set measures how often the answers are right (15 of 15 on the last run).")

    pdf.add_page()
    h2(pdf, "F. UI polish, trust & memory features")
    qa(pdf, "Your typed chat question disappeared until the answer arrived. Why?",
       "The question was only added to the chat history after the backend replied, and Streamlit "
       "draws nothing new until the script reaches that point — so for the 3–15 s of the Groq call "
       "the user saw their question vanish. Fix: draw the question and a 'thinking' bubble FIRST, "
       "then make the call, then save both question and answer without redrawing in between.")
    qa(pdf, "The transcript and timeline panels kept flickering faded. Why?",
       "Each is a fragment that reruns on a timer. While a fragment reruns, Streamlit marks its "
       "content as 'stale' and fades it — and with a slow backend reply it spent much of its time "
       "faded. Fix: a CSS rule keeps those two panels at full opacity, and the timer went from 3 s "
       "to 5 s. Measured in headless Chrome with a deliberately slow backend: before, 327 of 369 "
       "samples were faded; after, 0.")
    qa(pdf, "Why cache transcripts, and what are the traps?",
       "Pasting the same link redid all the work — downloads, Gemini quota, Groq tokens — and "
       "took 10–15 s. Now the first result is saved in SQLite by video id and reused for 30 days. "
       "Traps handled: (1) if Gemini failed the first time, a saved copy would have NO visuals "
       "forever — so it retries, but at most once an hour; (2) a stale or wrong copy — so there is "
       "a Re-transcribe button and an expiry; (3) the database failing — every storage call is "
       "wrapped, so the app works (uncached) even if the file is broken; (4) privacy — the file "
       "holds users' questions, so it is gitignored and history expires after 90 days.")
    qa(pdf, "How do the chat sources work, and what went wrong at first?",
       "Context lines are numbered ([L12 03:27]); the model ends with 'SOURCES: 12, 15', which code "
       "turns into real times and text. My first parser only accepted the marker on its own last "
       "line. With the real model, 4 of 5 answers wrote it inline ('...in Gohana. SOURCES: 70, 72') "
       "— so the marker leaked into the answer AND the sources were lost. Unit tests with my "
       "idealised format all passed; only testing against the real model showed it. Fix: search "
       "from the end, accept inline or bold markers, but only when the rest of the line is nothing "
       "but numbers — so a sentence like 'Sources: industry reports say...' is left alone.")
    qa(pdf, "Why doesn't the fact-check just ask the model to rewrite the summary correctly?",
       "I tried that first. Two problems: the rewrite could silently drop or change GOOD content "
       "(one run came back much shorter, which I couldn't trust), and asking a reasoning model for "
       "a long JSON rewrite sometimes ran out of tokens before writing anything (Groq 400 "
       "json_validate_failed, empty output). The final design asks only for exact QUOTES of "
       "unsupported statements and lets plain code delete them — the model can point at problems "
       "but can't rewrite anything. Low reasoning effort plus one retry made it reliable at ~4 s "
       "(v1 took ~31 s). Honest limit: it catches some, not all — on one summary it removed "
       "'Recognized a gap: no pizza outlet in their hometown' but missed 'crowded market'.")
    qa(pdf, "On long videos the fact-check kept saying 'skipped (RateLimitError)'. Why, and what did you do?",
       "I read Groq's rate-limit headers: this model's free tier allows 8,000 tokens per minute and "
       "100 requests per day. On 7 minutes of video, a summary plus its check took about 10,000 "
       "tokens (about 8,000 sent, 2,000 written) — more than a minute's allowance — so the check "
       "right after the summary was refused with 429. The Groq library quietly retried a "
       "couple of times — which is why some summaries took 56–73 s — and then gave up. Two "
       "changes: (1) the summary is now shown first and checked in a second request, so the user "
       "reads it in ~3 s instead of waiting for both; (2) the check waits as long as Groq asks "
       "(e.g. 16 s) and tries again, up to 3 times, but never waits for a daily limit. Verified "
       "on the real API: the summary appeared after 3.7 s, the check waited 16 s, then removed 3 "
       "unsupported statements — the same check had been skipped before. Honest limit: a second "
       "summary within the same minute is itself slow; only a paid plan removes that.")
    qa(pdf, "The chatbot answered about 3:52 even though I had watched on to 5:00. Why?",
       "Chat used the pause point saved when 'Get AI Summary' was last pressed, not the live one. "
       "Now each question reads the latest pause from the backend (the same value the player "
       "stores on every pause), and each answer says 'Based on the video up to 5:00'. Tested in "
       "the browser: summary at 3:52, pause again at 5:00, ask — the answer's note said 5:00.")
    qa(pdf, "Summaries were sometimes cut off mid-sentence. Why?",
       "gpt-oss-120b is a reasoning model: its hidden 'thinking' tokens count against max_tokens. "
       "At 1024 the thinking plus the summary didn't fit, so one ended at '- **Pitch'. Raising the "
       "summary limit to 2048 fixed it (the next summary used 959 tokens and ended properly).")
    qa(pdf, "How did you test features that need a real browser?",
       "Headless Chrome driven over its DevTools protocol from a Python script: load the page, "
       "type a URL, press buttons, read the DOM, take screenshots. Two workarounds: headless can't "
       "play YouTube, so I sent the exact pause request the player would send; and to verify the "
       "source click I wrapped player.seekTo to record its calls (clicked 158, 217.27, 219.11 → "
       "seekTo received the same). 19 of 19 checks passed. I also looked at the screenshots, "
       "because passing checks don't prove the page looks right.")
    qa(pdf, "The audit page only counted Groq tokens. Didn't transcribing use AI too?",
       "Yes, and the page hid it. Groq (summaries, chat) was counted, but Gemini (the visual "
       "timeline) and Deepgram (speech-to-text for videos without captions) weren't. Gemini "
       "reports its token use on every response, so I now record it — thinking tokens count as "
       "output. Deepgram has no tokens: it bills by minutes of audio, and its response says how "
       "long the audio was, so I record minutes. Each event stores one usage row per service, and "
       "the page shows a per-service breakdown. One real re-transcription of the Hindi test video: "
       "Gemini used 105,903 tokens in and 1,550 out — more than all of that day's Groq use (about "
       "55k in), because the video itself is the input. That first run also exposed a pricing "
       "bug: the .env uses a Flash-Lite model, about 3× cheaper than Flash, so the estimate was "
       "3× too high; prices now follow the model name. A last correction: the Groq box said "
       "'17 calls', but each fact-checked summary is 2 requests to Groq, so it under-counted. "
       "Requests are now counted where they are made (a failed, rate-limited check included), "
       "and the top row got a 'Transcribed' box so the four count boxes add up to the total.")
    qa(pdf, "Hindi worked in the PDF. What about Tamil, Arabic or Chinese?",
       "They came out blank, for the same reason Hindi once did: no font had those letters. "
       "Fix: one Noto Sans font per script — 12 small ones bundled (Tamil, Telugu, Kannada, "
       "Malayalam, Bengali, Gujarati, Punjabi, Odia, Sinhala, Thai, Hebrew, Arabic) next to the "
       "Hindi one. The Chinese/Japanese and Korean fonts are too big to bundle, so the app "
       "downloads them once into data/fonts (first such export takes about 30-50 s, later ones "
       "under 1 s); if the download fails the PDF is still made. The PDF only embeds fonts its "
       "text uses, so English-only notes are unchanged (about 9 KB). Verified by rendering a "
       "PDF in 17 languages — Arabic/Urdu letters joined and read right to left — plus tests "
       "that every bundled font covers its script and that the download happens only once.")
    qa(pdf, "Exporting notes took about 3 minutes, and some screenshots didn't match the text. Why?",
       "Two separate causes. SLOW: to take about 10 screenshots the app downloaded the whole video "
       "(57 MB for a 20-minute Tamil film) and YouTube sent it at about 370 KB/s — 2.5 minutes "
       "for the download alone. A plain ffmpeg seek into the normal video link timed out, but "
       "YouTube also offers an HLS version split into chunks of a few seconds, and ffmpeg can "
       "fetch just the chunk it needs. Now the screenshots come from that stream, 4 at a time "
       "(about 25 s in total), with the full download kept as a fallback. MISMATCH: Gemini's "
       "moments were 1-3 minute stretches, but the screenshot was taken at the first second, "
       "while the description fitted one shot somewhere inside — in a film the camera cuts every "
       "few seconds. Gemini now also returns the second that best shows its description, and "
       "the screenshot is taken there (never past the pause). Re-checked on the same video: "
       "the chips, phone call and train scenes now match their notes.")
    qa(pdf, "After a Re-transcribe the same video gave only 4 sections for 7 minutes. Why?",
       "Gemini decides how to split a video, and it was not consistent: the same film came back "
       "as 32 moments once and 8 the next time, each 2-3 minutes long, so the notes had few "
       "sections and a long stretch's one screenshot often missed. First I asked it to keep "
       "moments under 30 seconds — it ignored that (12, then 9 moments). What worked: the prompt "
       "now lists every window (00:00-00:30, 00:30-01:00, ...) and asks for one row each; the "
       "same video then gave exactly 40 moments of 30 s, and up to 7:06 the notes had 15 "
       "sections instead of 4, most pictures matching. That exposed a second limit: 40 moments "
       "made the whole-video notes request 9,916 tokens, over Groq's 8,000 a minute, and the "
       "notes silently fell back to plain 'Scene' headings. So notes now use at most 20 moments "
       "(about one a minute), retry once with shorter extracts if still too large, and lose the "
       "'Scene 0 -' prefix the model sometimes added. Whole video re-checked: 20 sections, 20 "
       "screenshots, real notes, about 45 s.")
    qa(pdf, "A Re-transcribe left the Tamil video with an 11-word transcript. What happened?",
       "Three failures in a row, all silent. (1) YouTube blocked our caption requests ('too many "
       "requests from your IP' — a day of testing had hit it often); the app treated that like "
       "'no captions'. (2) It fell back to Deepgram, which did not recognise Tamil, guessed "
       "Indonesian and returned 11 junk words for 20 minutes. (3) That result was saved OVER the "
       "good 538-line Tamil captions. Fixes: YouTube blocking is now its own error and is told "
       "to the user; a near-empty speech-to-text result is flagged with the language it guessed; "
       "a much worse result never replaces a saved copy; and junk made while blocked is not "
       "saved. Reading the code also showed my earlier window fix never reached Gemini in the "
       "real app: it was started before the video length was known and got 0. It now starts "
       "after the metadata (about 5 s later), and a real reload returned all 40 windows. Then "
       "the same idea went app-wide: every rate limit (Groq, Gemini, Deepgram, YouTube) is now "
       "one plain sentence with when it will work again, instead of a raw error.")
    qa(pdf, "Why did speech-to-text fail on Tamil, and why not just use Gemini?",
       "Deepgram's nova-2 GUESSED one language for the whole file and guessed wrong (Indonesian "
       "for Tamil, English for a Hindi show). I tested the same 2-minute clips four ways: nova-2 "
       "auto-detect, nova-3 auto-detect (still Indonesian), nova-3 language=multi and nova-3 "
       "language=ta. multi gave proper Tamil (149 words), real Hindi/Hinglish (378 words, vs 61 "
       "English words before) and unchanged English, and on the whole 20-minute film 1,770 Tamil "
       "words in 12 s. Gemini was not needed: Deepgram also returns per-word timings, which the "
       "live word-by-word transcript depends on. The first full run also hit a one-off 408 on "
       "one chunk, which is why chunks now retry temporary errors.")
    qa(pdf, "Study notes for a film invented lessons. How did you fix that?",
       "The notes prompt assumed every video is a lesson, so a Tamil film became 'Long-Term "
       "Family Planning'. Now the model first labels the video lesson or story (with the title "
       "as a hint) and, for a story, writes what happens and who says what, with headings like "
       "'Woman eats chips on the train' and a 'Main Events' list; the PDF says 'Scene notes'. "
       "Checked on both kinds: the film came out as scene notes, an English neural-network "
       "lecture stayed study notes.")
    qa(pdf, "A Tamil Short showed a KO (Korean) badge. Why?",
       "YouTube's own auto-captions were labelled 'ko' even though the words are Tamil script, "
       "and the app trusted the label. Now the label is checked against the script of the text: "
       "Tamil letters mean Tamil, whatever the label says. Saved copies are corrected when "
       "loaded, so the Short showed TA straight away with no re-transcribe and no AI quota. "
       "Hindi/Marathi, Arabic/Urdu, Chinese and Latin-script languages are left alone, since "
       "their script is shared.")
    qa(pdf, "How do you know your chatbot's answers are any good?",
       "Every answer cites the transcript lines it used, and a second small AI request checks "
       "whether those lines really back it: backed (1), partly (0.5) or not backed (0). The "
       "result is shown under the answer, kept in the audit trail, and saved in Langfuse as the "
       "answer_supported score, next to summary_supported for summaries. Langfuse then charts "
       "those scores over time, so a prompt change that makes answers worse shows up. In a real "
       "test, an answer naming 'The House Party by Savar' was checked against its 5 cited lines "
       "and scored 1 in under a second; a browser run passed 27 of 27 checks. Limits: the check "
       "judges only the lines the answer cites (an answer drawing on other lines may be marked "
       "'partly'), and it is a second opinion, not proof. That check can't tell whether an "
       "answer is RIGHT, so there is also a test set of 15 questions with known answers "
       "(evals/), run as a Langfuse experiment, plus thumbs up/down from viewers.")
    qa(pdf, "Tell me about your eval. What did it find?",
       "15 questions about three videos, each with the words a right answer must contain, and "
       "three questions the videos never answer, where the right reply is to say so. The script "
       "asks the real chatbot, grades each answer (answer_correct) and its check "
       "(answer_supported), and saves the run as a Langfuse experiment so runs can be compared. "
       "The first run scored 12 of 15. Reading the three misses mattered more than the score: "
       "two were the grader's fault (the model writes '5 %' with a narrow no-break space), and "
       "one was a real bug users would have seen: for 'What is the capital of Australia?' the "
       "model wrote only 'SOURCES: none', and the app showed that marker as the answer. Both "
       "fixed, then re-run: 15 of 15. Lesson: always read the failures before trusting the number.")
    qa(pdf, "You already had an audit trail. Why add Langfuse?",
       "The audit trail says WHAT happened and what it cost. Langfuse shows HOW: the exact "
       "prompt sent to the AI, every step inside one action (captions, Deepgram chunks, Gemini, "
       "each Groq request) on a timeline, and quality scores with charts. So when an answer is "
       "wrong I can see whether the AI got the wrong lines or misread the right ones. It is "
       "optional (off without keys), on the free plan (50,000 units a month, far more than the "
       "Groq free tier can use), and built so it can never break or slow the app. One thing I "
       "had to fix after seeing real traces: the check ran in a second request, so Langfuse "
       "showed it as a separate row; passing back the step id and clearing the library's "
       "'root' flags put it inside its question, one row per question.")

    pdf.add_page()
    qa(pdf, "What was the trickiest non-obvious bug?",
       "Several tie: (1) the wrong-language captions (fixed via the auto-generated track); (2) the "
       "radio-mix URL silently downloading a DIFFERENT video (fixed with a clean URL + noplaylist); "
       "(3) the LLM inventing timestamps that broke image embedding (fixed by anchoring sections to "
       "real moments); (4) the live transcript drifting (fixed with phrase-level reveal); and (5) "
       "'Up to pause point' ignoring the pause (fixed by reading the live backend pause time); (6) "
       "the silent text-only PDF — an outdated yt-dlp solver giving 403 on every download, hidden "
       "by best-effort error handling; (7) a retired Groq model pinned in .env; (8) one private "
       "playlist entry breaking the whole playlist; (9) PDF headings stranded from their "
       "screenshots — found only by rendering and viewing the pages; and (10) the chat SOURCES "
       "marker leaking into answers — invisible to unit tests, found only with the real model. "
       "Almost all were "
       "'it runs but produces subtly wrong output' bugs — the hardest kind. The common cure: "
       "reproduce against the real service, read the verbose logs, test one hypothesis at a time, "
       "and don't trust a fix until it's verified end to end.")
    body(pdf, "That's the whole project — the why, the architecture, every service, the frontend, the "
              "flows, the performance story, the concepts, the tests, the run commands, and the "
              "interview story. Re-read any phase as needed.")
    body(pdf, "Happy learning, and good luck in the interview!")

    pdf.output(OUT)
    print(f"Wrote {OUT} ({pdf.page_no()} pages)")


if __name__ == "__main__":
    build()
