# YouTube Smart Chatbot

An intelligent YouTube companion that shows a **live word-by-word transcript** synced with video playback, **understands what is shown on screen** (slides, diagrams, scenes), auto-generates an **AI summary** when you pause, lets you **ask questions** via a RAG chatbot, and **exports a downloadable PDF study pack** — in any language. Supports both single videos and full playlists.

---

## Features

- Live transcript that reveals each word exactly when it is spoken
- **Visual understanding** — a Gemini vision model analyzes the video and produces a timestamped, **searchable Visual Timeline** of what appears on screen (diagrams, slides, code, scenes)
- **📄 Study-notes PDF export** — turn any video into a downloadable study pack: screenshots of the on-screen slides/diagrams paired with notes that *teach the concept* and *explain what each image shows*. Choose **whole video** or **up to the pause point**. Films and other entertainment videos get plain **scene notes** (what happens, who says what, a *Main Events* list) instead of invented lessons
- **Multimodal summary & chat** — the AI summary and chatbot answers blend what was *said* with what was *shown*
- Works on **visuals-only videos** (no speech) — notes come from the visual content alone
- Supports any language — fetches YouTube captions in the **video's original spoken language**, falls back to Deepgram
- The language badge follows the **script the words are written in** — if YouTube or Deepgram labels a Tamil video "ko" (Korean), it shows TA. Scripts shared by several languages (Latin, Devanagari, Arabic, Cyrillic, Chinese characters) are never relabelled
- Paste a **playlist URL** to load all videos — plays sequentially with a scrollable queue
- Skip to the next playlist video any time with the **Next →** button, or **click any card** in the queue to jump straight to that video (forwards or back)
- Pause the video → AI summary generated automatically
- Ask doubts via chatbot — answers are grounded in the transcript and on-screen visuals
- **🔎 Sources under every answer** — each chat answer lists the transcript moments it came from; click a time (▶ 03:37) to jump the video there. The times in the Full Transcript Text and the Visual Timeline work the same way
- **✅ Fact-checked summaries** — a second AI pass looks for statements the video does not support and removes them, and shows you what was removed (can be switched off)
- **🔍 Checked chat answers** — after each answer appears, a second small AI request checks it against the transcript lines it cites and says under the answer: ✅ backed, 🟡 partly backed, ⚠️ not backed, or ℹ️ no lines cited (can be switched off; one extra Groq request per question)
- **📈 Langfuse tracing (optional)** — with Langfuse keys set, every AI request shows up in [Langfuse](https://langfuse.com) as a timeline with its prompt, answer, tokens, cost and time, and the answer checks are saved there as quality scores (`answer_supported`, `summary_supported`)
- **👍 / 👎 under every answer** — viewers rate answers; the vote is saved on the audit row and, with Langfuse on, as a `user_feedback` score on the answer's trace (clicking again takes the vote back); a short pop-up confirms each click ("Thanks, your vote is saved." / "Vote removed.")
- **🧪 Chatbot test set with a score** — 15 fixed questions about 3 saved videos, each with a known answer (including questions the video does *not* answer, where the right reply is "the video doesn't say"). `python -m evals.chat_eval` asks them all, grades every answer and prints the score; with Langfuse on, each run is saved as a Langfuse **experiment** so runs can be compared side by side
- **⚡ Saved transcripts** — a video is saved the first time it is transcribed; pasting the same link again loads it instantly and uses no AI quota (🔄 Re-transcribe forces a fresh copy)
- **📜 Audit trail page** — every question, summary and video load is logged: totals, answer speed, estimated AI cost, charts per day, search, filters, CSV download, and a list of saved videos you can delete
- **💬 Saved chats** — come back to a video later (even the next day) and its last chat opens again, and the chatbot remembers it, so you just keep asking. The chats for that video are listed in the **left sidebar**, like ChatGPT: one click opens any of them, and **🆕 New chat** starts a fresh one (old chats are kept)
- Resume video without losing chat history
- Parallel processing — transcript ∥ visual analysis, and notes ∥ frame extraction — for fast turnaround

---

**Showing the project to someone?** [docs/DEMO.md](docs/DEMO.md) is a 10-minute demo script: what to click and what to say.

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Frontend | Streamlit |
| Backend | FastAPI + Uvicorn |
| Audio / Video Download | yt-dlp |
| Speech-to-Text | Deepgram Nova-3 (multi-language) |
| Captions | youtube-transcript-api |
| LLM / Chat / Notes | Groq (gpt-oss-120b) |
| Visual understanding | Google Gemini (gemini-flash) |
| PDF export | fpdf2 |
| Frame extraction | ffmpeg |
| Saved transcripts & audit trail | SQLite (Python standard library) |
| AI tracing & quality scores (optional) | Langfuse |

---

## Requirements

- Python 3.10+
- **ffmpeg** (and `ffprobe`) on your PATH — used for Deepgram audio chunking and study-notes frame extraction → https://ffmpeg.org
- Deepgram API key → https://deepgram.com
- Groq API key → https://console.groq.com
- Gemini API key (free) → https://aistudio.google.com — for visual understanding; the app still works without it (audio-only)

---

## Setup

**1. Clone the repository**
```bash
git clone https://github.com/jay12676/YouTube_Chatbot.git
cd YouTube_Chatbot
```

**2. Create and activate virtual environment**
```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS / Linux
python -m venv venv
source venv/bin/activate
```

**3. Install dependencies**
```bash
pip install -r requirements.txt
```

**4. Create your `.env` file** in the project root (or `backend/.env`):
```
DEEPGRAM_API_KEY=your_deepgram_api_key_here
GROQ_API_KEY=your_groq_api_key_here
GEMINI_API_KEY=your_gemini_api_key_here     # optional — enables visual understanding
```

> **Fonts for the study-notes PDF.** The repo bundles DejaVu Sans (Latin, Greek, Cyrillic) and
> Noto Sans fonts for Hindi, Bengali, Punjabi, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam,
> Sinhala, Thai, Hebrew and Arabic/Urdu, so those work with no setup. Chinese/Japanese and Korean
> fonts are too big to bundle (about 8 MB and 4.6 MB): the **first** export that needs one
> downloads it once (needs internet, about 30–50 s) into `data/fonts/`, and later exports reuse it.
> If that download fails, the PDF is still made, but those characters are left blank.

---

## Running the Project

You need **two terminals** open at the same time.

**Terminal 1 — Start the Backend (FastAPI)**
```bash
# Windows
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8011

# macOS / Linux
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8011
```
`--host 127.0.0.1` means only this computer can reach the backend. That matters because its delete endpoints have no login. Use `--host 0.0.0.0` only if another device on your network really needs to reach it.

**Terminal 2 — Start the Frontend (Streamlit)**
```bash
# Windows
venv\Scripts\streamlit run frontend/app.py --server.port 8502

# macOS / Linux
venv/bin/streamlit run frontend/app.py --server.port 8502
```

**Open in browser:**
```
http://localhost:8502
```
(If 8502 is taken by another app on your machine, pick any free port.)

**Check backend health:**
```
http://localhost:8011/api/health
```
Should return: `{"status":"healthy","deepgram_configured":true,"groq_configured":true}`

**FastAPI interactive docs:**
```
http://localhost:8011/docs
```

**Run the tests:**
```bash
python -m pytest -q
```
(`pytest` is in `requirements.txt`; three optional PDF-text checks also need `pip install pymupdf`, and are skipped without it.)

> **Note (Windows):** Do not use `--reload` with uvicorn on Windows — it causes a multiprocessing crash on file changes. Restart the backend manually after code changes instead.

---

## Project Structure

```
project/
├── backend/
│   ├── main.py                  # FastAPI app, all API routes
│   └── services/
│       ├── youtube_service.py   # yt-dlp audio/video download, metadata, playlist fetch
│       ├── caption_service.py   # YouTube captions (original spoken language)
│       ├── deepgram_service.py  # Deepgram STT fallback (parallel chunked)
│       ├── vision_service.py    # Gemini visual analysis → timestamped on-screen moments
│       ├── groq_service.py      # summary + fact-check, chat with sources + answer check, study notes
│       ├── notes_service.py     # ffmpeg frame extraction + PDF study-pack builder
│       ├── friendly_errors.py   # rate limits / quota errors → one plain sentence for the UI
│       ├── tracing.py           # optional Langfuse tracing (does nothing without keys)
│       └── storage.py           # SQLite: saved transcripts + audit trail
├── frontend/
│   ├── app.py                   # Streamlit UI (player, visual timeline, export, chat)
│   ├── view_helpers.py          # small HTML/text helpers used by the UI
│   └── pages/Audit_Trail.py     # audit trail & saved-videos page
├── evals/
│   ├── chat_questions.json      # the chatbot test set: questions + words a right answer must contain
│   └── chat_eval.py             # runs the test set, grades it, saves a Langfuse experiment
├── docs/DEMO.md                 # step-by-step demo script (what to click, what to say)
├── tests/                       # pytest suite (no network: AI services are mocked)
├── assets/
│   └── fonts/                   # Unicode fonts bundled for multi-language PDFs
├── data/app.db                  # created on first run (gitignored — holds users' questions)
├── data/fonts/                  # Chinese/Japanese/Korean PDF fonts, downloaded once (gitignored)
├── downloads/                   # Temporary audio/video files (auto-deleted)
├── requirements.txt
├── .env                         # API keys (never commit this)
└── README.md
```

---

## How It Works

**Single video:**
1. Paste a YouTube URL and click **Transcribe**
2. The backend runs two things **in parallel**: (a) the transcript — YouTube captions in the video's original language, or Deepgram nova-3 (multi-language, so Tamil, Hindi and mixed Hinglish work) on downloaded audio if there are none; (b) **Gemini visual analysis** of the video → timestamped on-screen moments. The video is cut into fixed windows — 30 s for videos up to 20 minutes, growing to at most 60 s for longer ones — and Gemini describes each window, so the Visual Timeline has steady detail on every run (a 20-minute video gives 40 rows)
3. The video player and live transcript appear, plus a **📺 Visual Timeline** of what's shown on screen (searchable, auto-expanded for visuals-only videos). Every ▶ time in the Visual Timeline and the **📄 Full Transcript Text** jumps the video to that moment
4. Words appear one by one as the video plays
5. Pause the video → click **Get AI Summary** → a summary that blends what was *said* and *shown* up to that point. If fact-check is on, statements the video does not support are removed and listed under the summary. A heading left with nothing under it after that is removed too, and if most of the summary was removed (common for songs and clips with little speech) the note under it says so
6. Ask questions in the chatbot → answers are grounded in both the transcript and the on-screen visuals, with clickable source times underneath. Right after the answer appears, it is checked against the lines it cites (only those lines and their neighbours are sent, so the check is small and fast — under a second in testing) and the result is shown under the answer
7. Click **📄 Generate Study Notes PDF** (choose *whole video* or *up to pause*) → download a study pack of slide screenshots + teaching notes + key takeaways. Screenshots are taken straight from YouTube's chunked (HLS) stream, 4 at a time, so only a few seconds of video are fetched per picture instead of the whole file (a 20-minute video: about 25 s instead of about 3 min); the full download is only a fallback. The PDF has at most 20 sections (about one a minute for a 20-minute video) so the notes request fits Groq's free-tier limit of 8,000 tokens a minute. Each screenshot is taken at the second Gemini says best shows that moment, never past the pause point. Videos saved before this feature need one **🔄 Re-transcribe** to get those best seconds
8. Resume the video — transcript continues, chat history is preserved
9. Come back to the video later → its most recent chat continues (see **Saved chats** below)

**Saved chats:** every question is saved with the id of the chat it was asked in. When a video loads, its most recent chat opens again — questions, answers, sources, answer checks and your 👍/👎 — and the earlier messages are sent to the chatbot with each new question, so follow-ups like "why is that?" or "what did I ask first?" work. You don't need a new summary first: in a reopened chat a question uses the pause point of the chat's last answer, unless you pause the video again. In a new chat with no pause and no summary there is nothing the chatbot may answer from yet, so the question box says *"⏸️ Pause the video where you are, then ask your question…"* (a question sent anyway is not passed to the AI; you are asked to pause first). The **left sidebar** lists the chats for the loaded video under **💬 Chats for this video** — each shows its first question and when it was started, the open one is highlighted, and one click opens any of them (the video player is not reloaded). **🆕 New chat** at the top starts an empty one (it replaced *Clear Chat*; nothing is deleted, and it is faded when the chat is already empty). Questions asked before this feature are grouped by the browser visit they were asked in. There is no login, so everyone using the app on the same computer sees the same chats; they are kept for 90 days, like the audit trail.

**Saved copies:** the first transcription of a video is saved in `data/app.db`. Pasting the same link again (within 30 days) loads it in under a second, without calling YouTube, Deepgram, Gemini or Groq. If the visual analysis failed the first time (e.g. Gemini quota), it is retried at most once an hour. Click **🔄 Re-transcribe** to force a fresh copy.

**Audit trail:** open **📜 Audit trail & saved videos** under the page header. Each video load, saved-copy load, summary and question is logged with its time and what each AI service used — Groq tokens (summaries, chat), Gemini tokens (visual timeline) and Deepgram audio minutes (videos without captions) — plus an estimated cost at paid-plan list prices (an estimate, not a bill; free tiers cost nothing). A **Check** column shows each answer's check (✅ backed, 🟡 partly, ⚠️ not backed) and each summary's fact-check; the answer check's tokens are added to its question, but not its time, because it runs after the answer is shown. History older than 90 days is deleted automatically.

**Langfuse (optional):** add `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` to `backend/.env` (free Hobby plan at [cloud.langfuse.com](https://cloud.langfuse.com): create a project and copy its keys) and restart the backend. Each user action becomes one trace — `load-video`, `summary`, `chat`, `export-notes` — grouped by browser session and tagged with the video. Inside it are the steps: `video-info`, `youtube-captions`, `download-audio`, `deepgram` (one per chunk), `gemini-visuals`, and each Groq request (`summary`, `fact-check`, `chat-answer`, `support-check`, `study-notes`) with its prompt, answer, tokens and estimated cost. The answer check and the summary fact-check run in a second request after the answer or summary is on screen, but still appear **inside** their trace (`chat` → `chat-answer` + `support-check`, `summary` → `fact-check`), so each question or summary is one row in Langfuse; they are also saved as scores, so Langfuse can chart answer quality over time. The audit page shows each event's trace id. Without the keys the app works exactly the same; if Langfuse is unreachable, requests are not slowed or broken (data is sent in the background); tests never send to Langfuse. Note that traces contain the questions and transcripts.

**Viewer feedback:** under each answer there is a 👍 / 👎. A click calls `/api/chat/feedback`, which writes `feedback: up/down` on the question's audit row (the audit page has a **Feedback** column and it is in the CSV) and, with Langfuse on, saves a `user_feedback` score (1 = 👍, 0 = 👎) on the answer's trace. Changing the vote replaces the score; clicking the same thumb again removes it. A short pop-up in the top-right corner says what happened: *"👍 Thanks, your vote is saved."*, *"↩️ Vote removed."*, or *"⚠️ Couldn't save your vote…"* if the backend could not be reached. This matters because the thumbs look almost the same when selected and when hovered.

**Chatbot test set:** `evals/chat_questions.json` holds 15 questions about three videos (a Shark Tank pitch for Pizza Galleria, one for The House Party, and a Tamil Short), each with the words a right answer must contain — e.g. the launch year, the amount asked for and the stake — plus three questions the videos never answer (the right reply is to say so, citing no lines). The videos must be saved once (load each in the app); then run:

```bash
python -m evals.chat_eval                         # all 15 questions; Langfuse experiment if keys are set
python -m evals.chat_eval --limit 3 --local       # quick try, nothing sent to Langfuse
python -m evals.chat_eval --run-name "new prompt" # name the run to compare it later
```

Each question gets the real chatbot answer and the answer check, then two scores: `answer_correct` (1/0) and `answer_supported` (1 / 0.5 / 0). The run also gets `accuracy` and `avg_support`. The script prints a report, saves it to `data/evals/` (gitignored), and with Langfuse on creates the dataset `youtube-chatbot-questions` and adds the run to the experiment `chatbot-answers`, where runs sit side by side (open **Datasets → youtube-chatbot-questions → Runs**). A run is about 30 Groq requests and takes about 5 minutes, because it waits out Groq's per-minute limit. The first run scored 12 of 15; all three misses were fixed (two were the grader not matching the narrow space the model writes in "5 %", one was a real bug: for an off-topic question the model sometimes wrote only `SOURCES: none`, which the app now turns into "The video doesn't mention this…"). The second run, after the fixes, scored **15 of 15**, with every checked answer backed by its cited lines (average support 1.0). Answers can vary between runs, so treat one run as a sample, not a guarantee.

> **Limits:** the fact-check and the answer check are second opinions, not guarantees — it catches some unsupported statements but not all, and results can vary between runs. The audit and cache `DELETE` endpoints have no authentication; that is fine while the backend runs only on your own computer, but add auth before exposing it.

**Playlist:**
1. Paste a YouTube playlist URL (or a video URL that contains `list=`) and click **Load Playlist**
2. All video metadata is fetched instantly — no downloading yet
3. A scrollable queue panel shows all videos (done / now playing / upcoming)
4. The first video is transcribed and loaded automatically
5. Click **Next →** at any time to skip to the next video in the playlist
6. Or click **any card** in the queue to open that video directly. Earlier cards fade as watched, the card lights up when you hover over it, and the "Now" card isn't clickable. Each video keeps its own chats in the sidebar.

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/transcribe` | Load video, get transcript + word timestamps + visual segments (served from the saved copy when there is one; `refresh: true` forces a fresh run) |
| POST | `/api/playlist` | Fetch all video metadata from a playlist URL |
| POST | `/api/summarize` | Generate AI summary (spoken + visual) up to pause point, fact-checked unless `fact_check: false` |
| POST | `/api/fact_check` | Fact-check a summary that is already shown (the app shows the summary first, then checks it here); waits out Groq's per-minute limit, and adds the result to the summary's audit row |
| POST | `/api/chat` | Ask a question via RAG chatbot (spoken + visual context; send `chat_id` to save it in that chat); returns the answer, its `sources`, its audit `event_id`, and its Langfuse `trace_id` and `trace_span_id` |
| POST | `/api/chat/check` | Check an answer that is already shown against the lines it cites → `supported` / `partly` / `unsupported` / `no_sources` / `skipped`; adds the result to the answer's audit row and, given `trace_id` + `trace_span_id`, nests the check inside the answer's Langfuse trace |
| POST | `/api/chat/feedback` | Save a viewer's 👍 (`value: 1`) or 👎 (`0`) on an answer, or take it back (`null`); given `event_id` and `trace_id`, writes it on the audit row and as the Langfuse score `user_feedback` |
| GET | `/api/chats?video_id=` | Saved chats about one video, most recently used first (id, first question, number of questions, times) |
| GET | `/api/chats/messages?video_id=&chat_id=` | The questions and answers of one saved chat, oldest first, with sources, answer check and vote |
| GET | `/api/audit` | List logged events (`q`, `kind`, `video_id`, `limit`, `offset`) |
| GET | `/api/audit/stats` | Totals, average answer time, tokens, estimated cost, events per day |
| DELETE | `/api/audit` | Delete the whole audit history |
| GET | `/api/cache` | List saved videos |
| DELETE | `/api/cache/{video_id}` | Delete one saved video |
| POST | `/api/export_notes` | Build & download a PDF study pack (screenshots + notes) |
| POST | `/api/set_pause` | Store current pause timestamp |
| GET | `/api/get_pause` | Get stored pause timestamp |
| GET | `/api/health` | Check API keys are configured |

---

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `DEEPGRAM_API_KEY` | yes | Deepgram API key for speech-to-text (fallback when no captions) |
| `GROQ_API_KEY` | yes | Groq API key for summarization, chat, and study notes |
| `GEMINI_API_KEY` | optional | Google Gemini key for visual understanding; if missing, the app runs audio-only |
| `GROQ_MODEL` | optional | Groq chat model (default `openai/gpt-oss-120b`) |
| `GEMINI_VISION_MODEL` | optional | Gemini vision model (default `gemini-flash-latest`) |
| `DEEPGRAM_MODEL` | optional | Deepgram model (default `nova-3`; `nova-2` guessed the wrong language for Tamil and Hindi) |
| `DEEPGRAM_LANGUAGE` | optional | nova-3 only: `multi` (default — each word in its own language, so Hinglish works) or a fixed code such as `ta`, `hi`, `en` |
| `DEEPGRAM_CHUNK_DURATION_SEC` | optional | Audio chunk size for parallel STT (default `300`) |
| `APP_DB_PATH` | optional | Where the SQLite database lives (default `data/app.db`) |
| `CACHE_TTL_DAYS` | optional | How long a saved transcript is reused (default `30`) |
| `AUDIT_RETENTION_DAYS` | optional | How long audit history is kept (default `90`) |
| `FONT_CACHE_DIR` | optional | Where downloaded Chinese/Japanese/Korean PDF fonts are kept (default `data/fonts`) |
| `FACT_CHECK_EFFORT` | optional | Reasoning effort for the summary fact-check and the chat answer check: `low`, `medium` or `high` (default `low`) |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | optional | Turn on Langfuse tracing; without them nothing is traced |
| `LANGFUSE_BASE_URL` | optional | Langfuse server (default `https://cloud.langfuse.com`; US region `https://us.cloud.langfuse.com`) |
| `LANGFUSE_TRACING` | optional | `off` stops tracing while keeping the keys (default `on`) |
| `GROQ_PRICE_IN_PER_M` / `GROQ_PRICE_OUT_PER_M` | optional | USD per million input/output tokens, used only for the cost estimate (defaults `0.15` / `0.75`) |
| `GEMINI_PRICE_IN_PER_M` / `GEMINI_PRICE_OUT_PER_M` | optional | Gemini Flash prices for the cost estimate (defaults `0.30` / `2.50`) |
| `GEMINI_LITE_PRICE_IN_PER_M` / `GEMINI_LITE_PRICE_OUT_PER_M` | optional | Used instead when the vision model name contains `lite` (defaults `0.10` / `0.40`) |
| `DEEPGRAM_PRICE_PER_MIN` | optional | Deepgram price per audio minute for the cost estimate (default `0.0052` for nova-3 multi-language; `0.0043` when the model is nova-2) — Deepgram bills by audio time, not tokens |

> **Free-tier note:** Gemini's free tier allows ~20 vision requests/day **per model**. If you hit the limit, switch `GEMINI_VISION_MODEL` (e.g. `gemini-flash-lite-latest`) for a fresh quota, or the app falls back to audio-only. Groq's free tier caps tokens/minute; study-notes requests are sized to stay within it.

> **When a limit is hit, the app says so.** Rate limits and quota errors from Groq (per-minute or daily), Gemini (daily), Deepgram (busy or out of credit) and YouTube ("too many requests") are shown as a yellow ⏳ warning with one plain sentence — what happened and when it will work again — instead of a raw error. This covers loading a video, playlists, the AI summary and its fact-check, chat and its answer check, and the study-notes PDF (which says why it has plain notes or no screenshots). When YouTube blocks captions and speech-to-text returns almost nothing, a good saved transcript is kept instead of being overwritten, and the near-empty result is not saved.
