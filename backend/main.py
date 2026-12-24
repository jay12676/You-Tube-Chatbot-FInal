"""
FastAPI backend for YoTube Smart Chatbot.
Handles video audio extraction, Deepgram transcription,
and RAG-based summarization & Q&A via Groq.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import asyncio
import io
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.parse
from contextlib import asynccontextmanager

# Fix Windows console encoding for Unicode (Hindi, emoji, etc.)
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if sys.stderr.encoding != 'utf-8':
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from backend.services.youtube_service import (
    extract_video_info, download_audio, download_video, extract_playlist_info, extract_video_id,
    get_frame_stream_url,
)
from backend.services.deepgram_service import transcribe_audio, DEEPGRAM_MODEL
from backend.services.caption_service import get_youtube_captions, CaptionsBlocked, correct_language
from backend.services.friendly_errors import friendly_error, is_limit
from backend.services.groq_service import (
    summarize_with_check, fact_check_for, chat_with_sources, generate_study_notes, check_answer_support,
)
from backend.services import storage, tracing
from backend.services.vision_service import analyze_video_visuals_detailed
from backend.services.notes_service import extract_frames, build_study_notes_pdf

# Load environment variables from backend/.env
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

def _safe(fn, *args, **kwargs):
    """Run a storage call; a database problem must never break the app itself."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        print(f"[Storage] {getattr(fn, '__name__', 'call')} failed ({type(e).__name__}: {e})")
        return None


def _audit(kind: str, **fields) -> int | None:
    """Add a row to the audit trail (best-effort). Returns its id, or None."""
    return _safe(storage.log_event, kind, **fields)


@asynccontextmanager
async def _lifespan(_app):
    _safe(storage.purge_old_events)      # drop audit rows past the retention window
    yield
    tracing.flush()                      # send any Langfuse traces still queued


app = FastAPI(
    title="YouTube Smart Chatbot API",
    description="Backend API for YouTube video transcription and RAG chatbot",
    version="1.0.0",
    lifespan=_lifespan,
)

# CORS — allow Streamlit frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Schemas ----------

class VideoRequest(BaseModel):
    url: str


class TranscribeRequest(VideoRequest):
    refresh: bool = False        # True = ignore the saved copy and transcribe again
    sid: str | None = None       # browser-session id, for the audit trail


class TranscriptSegment(BaseModel):
    text: str
    start: float
    end: float


class WordTimestamp(BaseModel):
    word: str
    start: float
    end: float


class VisualSegment(BaseModel):
    start: float
    end: float
    label: str
    description: str
    frame: float | None = None           # the second that best shows `description`


class TranscriptResponse(BaseModel):
    video_id: str
    title: str
    duration: int
    thumbnail: str
    segments: list[TranscriptSegment]
    words: list[WordTimestamp] = []
    visual_segments: list[VisualSegment] = []
    full_text: str
    detected_language: str
    from_cache: bool = False             # True when served from the saved copy
    cached_at: float | None = None       # when that copy was saved (unix seconds)
    notices: list[str] = []              # plain-language warnings (YouTube limit, etc.)


class SummarizeRequest(BaseModel):
    segments: list[dict]
    pause_time: float
    visual_segments: list[dict] = []
    fact_check: bool = True              # second AI pass that removes unsupported claims
    sid: str | None = None               # audit-trail context
    video_id: str | None = None
    video_title: str | None = None


class SummarizeResponse(BaseModel):
    summary: str
    pause_time: float
    segments_used: int
    fact_check: dict | None = None       # {status, checked, removed[], reason}
    event_id: int | None = None          # audit row; pass it to /api/fact_check
    trace_id: str | None = None          # Langfuse trace; pass it to /api/fact_check
    trace_span_id: str | None = None     # its 'summary' step, so the check nests under it


class FactCheckRequest(BaseModel):
    summary: str
    segments: list[dict]
    pause_time: float
    visual_segments: list[dict] = []
    event_id: int | None = None          # the summary's audit row, to add the check to
    trace_id: str | None = None          # the summary's Langfuse trace, to add the check to
    trace_span_id: str | None = None     # …and the step to nest it under


class FactCheckResponse(BaseModel):
    summary: str                         # the summary with unsupported statements removed
    fact_check: dict


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str
    segments: list[dict]
    pause_time: float
    chat_history: list[ChatMessage] = []
    visual_segments: list[dict] = []
    sid: str | None = None               # audit-trail context
    video_id: str | None = None
    video_title: str | None = None
    chat_id: str | None = None           # which saved conversation this question belongs to


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict] = []             # transcript lines the answer was based on
    event_id: int | None = None          # audit row; pass it to /api/chat/check
    trace_id: str | None = None          # Langfuse trace; pass it to /api/chat/check
    trace_span_id: str | None = None     # its 'chat' step, so the check nests under it


class ChatCheckRequest(BaseModel):
    question: str
    answer: str
    sources: list[dict] = []
    segments: list[dict]
    pause_time: float
    visual_segments: list[dict] = []
    event_id: int | None = None
    trace_id: str | None = None
    trace_span_id: str | None = None


class ChatCheckResponse(BaseModel):
    support: dict                        # {status, score, unsupported[], reason}


class ChatFeedbackRequest(BaseModel):
    value: int | None                    # 1 = 👍, 0 = 👎, None = vote taken back
    event_id: int | None = None
    trace_id: str | None = None


class PlaylistVideoItem(BaseModel):
    id: str
    title: str
    duration: int
    thumbnail: str
    url: str


class PlaylistResponse(BaseModel):
    playlist_title: str
    videos: list[PlaylistVideoItem]
    total: int
    skipped: int = 0   # private / deleted / unavailable entries left out


class ExportNotesRequest(BaseModel):
    url: str
    segments: list[dict] = []
    visual_segments: list[dict] = []
    scope: str = "full"          # "full" | "pause"
    pause_time: float = 0.0


# In-memory pause store, keyed by a per-browser-session id so several people
# using the same server don't overwrite each other's pause point.
_DEFAULT_SID = "default"
_MAX_SESSIONS = 500
_pause_store: dict[str, float] = {}

# The study-notes PDF pairs ONE screenshot with ONE section. To keep that 1:1
# (and the Groq request inside its token limit) long visual timelines are thinned
# to at most this many moments before notes + frames are built. Groq's free tier
# allows 8,000 tokens a minute INCLUDING the 3,500 reserved for the answer; 40 moments
# of a Tamil film asked for 9,916 and failed, 20 fit (about one section a minute).
MAX_NOTE_MOMENTS = 20


def _thin_moments(visuals: list[dict], limit: int = MAX_NOTE_MOMENTS) -> list[dict]:
    """Sort by start, drop moments <1s after the previous kept one, evenly sample to `limit`."""
    kept: list[dict] = []
    last = None
    for v in sorted((v for v in visuals if "start" in v), key=lambda v: float(v["start"])):
        t = float(v["start"])
        if last is None or t - last >= 1.0:
            kept.append(v)
            last = t
    if len(kept) > limit:
        step = len(kept) / limit
        kept = [kept[int(i * step)] for i in range(limit)]
    return kept


def _http_error(e: Exception, prefix: str, status: int = 500) -> HTTPException:
    """
    An HTTP error for the UI. Usage limits (Groq/Gemini/Deepgram/YouTube) come back as
    429 with one plain sentence saying what happened and when it will work again;
    anything else keeps the technical message.
    """
    friendly = friendly_error(e)
    if friendly:
        return HTTPException(status_code=429 if is_limit(e) else status, detail=friendly)
    return HTTPException(status_code=status, detail=f"{prefix}: {e}")


# ---------- Routes ----------

@app.get("/")
def root():
    return {"status": "ok", "message": "YouTube Smart Chatbot API is running 🚀"}


async def _get_audio_transcript(url: str, video_info: dict) -> dict:
    """
    Existing audio pipeline, extracted so it can run concurrently with vision.
    Tries YouTube captions first; falls back to downloading audio + Deepgram.
    Blocking calls are off-loaded to threads so they run in parallel with vision.
    """
    print("[API] Trying YouTube captions first...")
    blocked = False
    with tracing.observe("youtube-captions", input={"video_id": video_info["id"]}) as step:
        try:
            transcript_result = await asyncio.to_thread(get_youtube_captions, video_info["id"])
        except CaptionsBlocked:
            blocked = True
            transcript_result = None
        step.update(output={"found": bool(transcript_result), "blocked_by_youtube": blocked,
                            "segments": len(transcript_result["segments"]) if transcript_result else 0,
                            "language": (transcript_result or {}).get("detected_language")},
                    level="WARNING" if blocked else None)

    if transcript_result:
        print(f"[API] YouTube captions found: {len(transcript_result['segments'])} segments")
        lang = correct_language(transcript_result["detected_language"], transcript_result["full_text"])
        return {**transcript_result, "detected_language": lang, "source": "captions",
                "captions_blocked": False}

    if blocked:
        print("[API] YouTube is limiting caption requests — falling back to Deepgram...")
    else:
        print("[API] No YouTube captions — falling back to Deepgram...")
    with tracing.observe("download-audio", input={"video_id": video_info["id"]}):
        audio_path = await asyncio.to_thread(download_audio, url, video_info["id"])
    print(f"[API] Audio saved: {audio_path}")

    try:
        transcript_result = await transcribe_audio(audio_path)
    finally:
        # Remove the downloaded audio even when transcription fails.
        try:
            if os.path.exists(audio_path):
                os.remove(audio_path)
                print(f"[API] Cleaned up audio file: {audio_path}")
        except Exception as cleanup_err:
            print(f"[API] Warning: Could not delete audio file: {cleanup_err}")

    n_words = len(transcript_result.get("words", []))
    print(f"[API] Deepgram transcription: {len(transcript_result['segments'])} segments, {n_words} words")
    seconds = float(transcript_result.get("audio_seconds") or video_info.get("duration") or 0)
    lang = correct_language(transcript_result["detected_language"], transcript_result["full_text"])
    return {**transcript_result, "detected_language": lang, "source": "deepgram",
            "captions_blocked": blocked, "n_words": n_words,
            "few_words": _too_few_words(n_words, seconds)}


# Normal speech is 100-150 words a minute. Under this many over a video of at least two
# minutes, speech-to-text almost certainly did not understand the language (a Tamil film
# came back as 11 "Indonesian" words in 20 minutes) — or the video has very little speech.
FEW_WORDS_PER_MIN = 10


def _too_few_words(n_words: int, seconds: float) -> bool:
    return seconds >= 120 and n_words < FEW_WORDS_PER_MIN * seconds / 60


_LANG_NAMES = {
    "en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu", "id": "Indonesian",
    "ms": "Malay", "es": "Spanish", "fr": "French", "de": "German", "pt": "Portuguese",
    "ru": "Russian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "ar": "Arabic",
    "it": "Italian", "nl": "Dutch", "tr": "Turkish", "bn": "Bengali", "ur": "Urdu",
}


def _lang_name(code: str) -> str:
    code = (code or "").split("-")[0].lower()
    return _LANG_NAMES.get(code, code.upper() or "unknown")


def _fmt_clock(seconds: float) -> str:
    s = int(seconds or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _saved_on(ts: float | None) -> str:
    return time.strftime("%d %b", time.localtime(ts)) if ts else "earlier"


def _transcript_notices(result: dict, duration: float, kept_saved_on: str | None) -> list[str]:
    """Plain-language warnings about the transcript for the UI (empty when all went well)."""
    notes = []
    blocked = result.get("captions_blocked")
    few = result.get("few_words")
    n_words = result.get("n_words", len(result.get("words", [])))   # the NEW result's count
    if kept_saved_on:
        why = []
        if blocked:
            why.append("YouTube is temporarily blocking caption requests from this computer "
                       "(too many requests)")
        if few:
            why.append(f"speech-to-text found almost no words ({n_words} in {_fmt_clock(duration)})")
        reason = " and ".join(why) or "the new transcript was much shorter than before"
        notes.append(f"⚠️ {reason[0].upper() + reason[1:]}, so your saved transcript from "
                     f"{kept_saved_on} was kept. Try 🔄 Re-transcribe again in a few hours.")
        return notes
    if blocked:
        notes.append("⚠️ YouTube is temporarily blocking caption requests from this computer "
                     "(too many requests), so this transcript comes from speech-to-text instead "
                     "and may be less accurate. Try 🔄 Re-transcribe in a few hours to get "
                     "YouTube's captions.")
    if few:
        notes.append(f"⚠️ Speech-to-text found almost no words ({n_words} in "
                     f"{_fmt_clock(duration)}). Either the video has very little speech, or its "
                     f"language isn't supported (it guessed: "
                     f"{_lang_name(result.get('detected_language', ''))}). The transcript is "
                     "probably empty or wrong.")
    return notes


def _visual_notice(problem: str | None, kept_saved_on: str | None) -> list[str]:
    if problem not in ("quota", "failed"):
        return []
    why = ("the daily Gemini limit is reached" if problem == "quota"
           else "Gemini could not analyse the video this time")
    if kept_saved_on:
        return [f"ℹ️ No new visual timeline ({why}), so the saved one from {kept_saved_on} was kept."]
    return [f"ℹ️ The visual timeline isn't available right now: {why}. "
            + ("It works again tomorrow." if problem == "quota" else "Try 🔄 Re-transcribe later.")]


def _transcribe_usage(transcript_result: dict, vision: dict | None) -> list[dict]:
    """What the outside services used for one transcription (captions are free)."""
    usage = []
    if transcript_result.get("source") == "deepgram":
        usage.append({"provider": "deepgram", "model": DEEPGRAM_MODEL,
                      "audio_seconds": transcript_result.get("audio_seconds") or 0.0})
    if vision and vision.get("usage"):
        usage.append(vision["usage"])
    return usage


async def _serve_cached(request: TranscribeRequest, cached: dict,
                        trace_id: str | None = None) -> TranscriptResponse:
    """Build the response from a saved copy, retrying Gemini only if it had found nothing."""
    started = time.perf_counter()
    visuals = cached["visuals"]
    vision = None
    if not visuals and time.time() - cached["visuals_tried_at"] > storage.VISUAL_RETRY_SECONDS:
        try:
            vision = await analyze_video_visuals_detailed(request.url, cached["duration"])
            visuals = vision["segments"]
        except Exception as e:  # noqa: BLE001 - visuals are best-effort
            print(f"[API] Visual retry failed ({type(e).__name__}: {e})")
            visuals = []
        _safe(storage.update_visuals, cached["video_id"], visuals)   # also records the attempt time

    _audit("cache_hit", sid=request.sid, video_id=cached["video_id"], video_title=cached["title"],
           latency_ms=int((time.perf_counter() - started) * 1000),
           usage=[vision["usage"]] if vision and vision.get("usage") else None,
           extra={"segments": len(cached["segments"]), "visuals": len(visuals),
                  "visual_retry": vision is not None, "trace_id": trace_id})
    print(f"[API] Served '{cached['title']}' from the saved copy ({len(cached['segments'])} segments)")
    return TranscriptResponse(
        video_id=cached["video_id"],
        title=cached["title"],
        duration=cached["duration"],
        thumbnail=cached["thumbnail"],
        segments=[TranscriptSegment(**seg) for seg in cached["segments"]],
        words=[WordTimestamp(**w) for w in cached["words"]],
        visual_segments=[VisualSegment(**v) for v in visuals],
        full_text=cached["full_text"],
        # copies saved before the script check get their label corrected on the way out
        detected_language=correct_language(cached["language"], cached["full_text"]),
        from_cache=True,
        cached_at=cached["updated_at"],
    )


@app.post("/api/transcribe", response_model=TranscriptResponse)
async def transcribe_video(request: TranscribeRequest):
    """
    Takes a YouTube URL, runs the audio transcript and Gemini visual analysis
    concurrently, and returns timestamped transcript + visual segments.

    A video that was transcribed before is served from the saved copy (instant, no AI
    quota used) unless `refresh` is set or the copy is older than CACHE_TTL_DAYS.
    """
    with tracing.observe("load-video", new_trace=True, session_id=request.sid,
                         video_id=extract_video_id(request.url),
                         input={"url": request.url, "refresh": request.refresh}) as trace:
        res = await _transcribe(request, trace.trace_id)
        trace.update(output={"title": res.title, "segments": len(res.segments),
                             "visual_moments": len(res.visual_segments),
                             "language": res.detected_language, "from_saved_copy": res.from_cache,
                             "notices": res.notices})
        return res


async def _transcribe(request: TranscribeRequest, trace_id: str | None) -> TranscriptResponse:
    try:
        wanted_id = extract_video_id(request.url)
        if wanted_id and not request.refresh:
            cached = await asyncio.to_thread(_safe, storage.get_video, wanted_id)
            if cached and (cached["segments"] or cached["visuals"]):
                return await _serve_cached(request, cached, trace_id)

        # Step 1: Metadata first — the visual analysis needs the video's length to cut
        # it into fixed windows (without it Gemini picks a few long, uneven moments).
        print(f"[API] Loading video: {request.url}")
        started = time.perf_counter()
        with tracing.observe("video-info", input={"url": request.url}) as step:
            video_info = await asyncio.to_thread(extract_video_info, request.url)
            step.update(output={"title": video_info["title"], "duration_s": video_info["duration"]})
        print(f"[API] Video: {video_info['title']} (duration: {video_info['duration']}s)", flush=True)

        # Step 2: Visual analysis and the audio transcript run at the same time.
        vision_task = asyncio.create_task(
            analyze_video_visuals_detailed(request.url, video_info["duration"])
        )
        try:
            transcript_result = await _get_audio_transcript(request.url, video_info)
        except BaseException:
            vision_task.cancel()  # don't leave the Gemini call running orphaned
            raise

        # Step 3: Collect the visual analysis (already running in parallel).
        vision = await vision_task
        visual_segments = vision["segments"]

        # Step 4: Never replace a good saved copy with a much worse one (e.g. YouTube
        # blocked the captions and speech-to-text returned a few junk words).
        old = await asyncio.to_thread(_safe, storage.get_video, video_info["id"], 0)
        kept_transcript_on = kept_visuals_on = None
        if old and old["full_text"] and (
            len(transcript_result["full_text"]) < 0.5 * len(old["full_text"])
        ):
            print(f"[API] New transcript is much shorter than the saved one "
                  f"({len(transcript_result['full_text'])} vs {len(old['full_text'])} chars) — keeping the saved one")
            kept_transcript_on = _saved_on(old["updated_at"])
            transcript_result = {**transcript_result, "segments": old["segments"],
                                 "words": old["words"], "full_text": old["full_text"],
                                 "detected_language": old["language"]}
        if old and old["visuals"] and not visual_segments:
            kept_visuals_on = _saved_on(old["updated_at"])
            visual_segments = old["visuals"]

        notices = (_transcript_notices(transcript_result, video_info["duration"], kept_transcript_on)
                   + _visual_notice(vision.get("problem"), kept_visuals_on))

        # Save a copy so the next visit is instant — except a near-empty transcript made
        # while YouTube was blocking us: that limit is temporary, so the next visit should
        # try the captions again instead of reusing junk for 30 days.
        temporary_junk = (not kept_transcript_on and transcript_result.get("captions_blocked")
                          and transcript_result.get("few_words"))
        if (transcript_result["segments"] or visual_segments) and not temporary_junk:
            await asyncio.to_thread(
                _safe, storage.save_video, video_info["id"],
                title=video_info["title"], duration=video_info["duration"],
                thumbnail=video_info["thumbnail"], language=transcript_result["detected_language"],
                full_text=transcript_result["full_text"], segments=transcript_result["segments"],
                words=transcript_result.get("words", []), visuals=visual_segments,
            )
        _audit("transcribe", sid=request.sid, video_id=video_info["id"], video_title=video_info["title"],
               latency_ms=int((time.perf_counter() - started) * 1000),
               usage=_transcribe_usage(transcript_result, vision),
               extra={"segments": len(transcript_result["segments"]), "visuals": len(visual_segments),
                      "language": transcript_result["detected_language"], "refresh": request.refresh,
                      "transcript_source": transcript_result.get("source"),
                      "captions_blocked": bool(transcript_result.get("captions_blocked")),
                      "kept_saved_transcript": bool(kept_transcript_on),
                      "vision_problem": vision.get("problem"), "trace_id": trace_id})

        # Step 5: Return combined response
        return TranscriptResponse(
            video_id=video_info["id"],
            title=video_info["title"],
            duration=video_info["duration"],
            thumbnail=video_info["thumbnail"],
            segments=[
                TranscriptSegment(**seg) for seg in transcript_result["segments"]
            ],
            words=[
                WordTimestamp(**w) for w in transcript_result.get("words", [])
            ],
            visual_segments=[
                VisualSegment(**v) for v in visual_segments
            ],
            full_text=transcript_result["full_text"],
            detected_language=transcript_result["detected_language"],
            notices=notices,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail=f"Audio processing error: {str(e)}")
    except Exception as e:
        print(f"[API] Error: {type(e).__name__}: {e}")
        raise _http_error(e, "Transcription failed")


def _score_fact_check(trace_id: str | None, fc: dict | None) -> None:
    """Save the summary's fact-check in Langfuse as 'summary_supported': the share of its
    claims the transcript backs (1.0 = all). A skipped check gets no score."""
    if not fc or fc.get("status") not in ("clean", "revised", "flagged"):
        return
    checked = int(fc.get("checked") or 0)
    bad = len(fc.get("removed") or []) + len(fc.get("kept") or [])
    value = 1.0 if not bad else (max(0.0, 1 - bad / checked) if checked else 0.0)
    tracing.score(trace_id, "summary_supported", round(value, 3), data_type="NUMERIC",
                  comment=f"{fc['status']}: {checked} claims checked, {bad} unsupported")


@app.post("/api/summarize", response_model=SummarizeResponse)
def summarize_video(request: SummarizeRequest):
    """
    Summarize transcript content up to the pause point using Groq LLM, then (unless
    turned off) fact-check the summary against the transcript.
    """
    try:
        print(f"[API] Summarizing transcript up to {request.pause_time:.1f}s "
              f"({len(request.segments)} total segments, fact_check={request.fact_check})")

        with tracing.observe("summary", new_trace=True, session_id=request.sid, video_id=request.video_id,
                             input={"video": request.video_title, "pause_time": request.pause_time},
                             metadata={"fact_check_in_same_request": request.fact_check}) as trace:
            res = summarize_with_check(
                request.segments, request.pause_time, request.visual_segments, request.fact_check
            )
            trace.update(output=res["summary"])
        if res.get("fact_check"):
            _score_fact_check(trace.trace_id, res["fact_check"])
        segments_used = len([s for s in request.segments if s["start"] <= request.pause_time])

        print(f"[API] Summary generated ({segments_used} segments used)")

        event_id = None
        if not res.get("empty"):
            event_id = _audit("summary", sid=request.sid, video_id=request.video_id, video_title=request.video_title,
                   answer=res["summary"], model=res.get("model"), latency_ms=res.get("latency_ms"),
                   prompt_tokens=res.get("prompt_tokens"), completion_tokens=res.get("completion_tokens"),
                   requests=res.get("requests"),
                   extra={"pause_time": request.pause_time, "fact_check": res.get("fact_check"),
                          "trace_id": trace.trace_id})

        return SummarizeResponse(
            summary=res["summary"],
            pause_time=request.pause_time,
            segments_used=segments_used,
            fact_check=res.get("fact_check"),
            event_id=event_id,
            trace_id=trace.trace_id,
            trace_span_id=trace.id,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[API] Summarize error: {type(e).__name__}: {e}")
        raise _http_error(e, "Summarization failed")


@app.post("/api/fact_check", response_model=FactCheckResponse)
def fact_check_endpoint(request: FactCheckRequest):
    """
    Fact-check a summary that is already on screen (the app shows the summary first and
    checks it here, because on Groq's free tier the check often has to wait for the
    per-minute limit). Never fails: a check that can't run comes back as "skipped".
    """
    with tracing.observe("fact-check", as_type="evaluator", trace_id=request.trace_id,
                         parent_id=request.trace_span_id, trace_name="summary",
                         input={"summary": request.summary}) as step:
        fc = fact_check_for(request.summary, request.segments, request.pause_time, request.visual_segments)
        step.update(output={k: fc.get(k) for k in ("status", "checked", "removed", "kept", "reason")})
    _score_fact_check(request.trace_id, fc)
    usage = {k: fc.pop(k, None) for k in ("prompt_tokens", "completion_tokens", "latency_ms", "model", "requests")}
    summary = fc.pop("summary")
    print(f"[API] Fact-check: {fc.get('status')} ({usage.get('requests')} requests, {usage.get('latency_ms')} ms)")
    if request.event_id:
        _safe(storage.add_to_event, request.event_id,
              usage=[{"provider": "groq", "model": usage.get("model"), "requests": usage.get("requests"),
                      "input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")}],
              answer=summary, extra={"fact_check": fc}, latency_ms=usage.get("latency_ms"))
    return FactCheckResponse(summary=summary, fact_check=fc)


@app.post("/api/chat", response_model=ChatResponse)
def chat_about_video(request: ChatRequest):
    """
    Answer a user's question about the video using RAG with transcript context,
    and report which transcript lines the answer was based on.
    """
    try:
        print(f"[API] Chat question: '{request.question[:80]}...' "
              f"(pause_time={request.pause_time:.1f}s, history={len(request.chat_history)} msgs)")

        history = [{"role": m.role, "content": m.content} for m in request.chat_history]

        with tracing.observe("chat", new_trace=True, session_id=request.sid, video_id=request.video_id,
                             input={"question": request.question, "video": request.video_title,
                                    "pause_time": request.pause_time,
                                    "earlier_messages": len(history),
                                    "chat_id": request.chat_id}) as trace:
            res = chat_with_sources(
                question=request.question,
                segments=request.segments,
                pause_time=request.pause_time,
                chat_history=history,
                visual_segments=request.visual_segments,
            )
            trace.update(output={"answer": res["answer"], "sources": res["sources"]})

        print(f"[API] Chat answer generated ({len(res['answer'])} chars, {len(res['sources'])} sources)")

        event_id = _audit("chat", sid=request.sid, video_id=request.video_id, video_title=request.video_title,
               question=request.question, answer=res["answer"], sources=res["sources"],
               model=res.get("model"), latency_ms=res.get("latency_ms"),
               prompt_tokens=res.get("prompt_tokens"), completion_tokens=res.get("completion_tokens"),
               requests=res.get("requests"), chat_id=request.chat_id,
               extra={"pause_time": request.pause_time, "trace_id": trace.trace_id})

        return ChatResponse(answer=res["answer"], sources=res["sources"],
                            event_id=event_id, trace_id=trace.trace_id, trace_span_id=trace.id)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[API] Chat error: {type(e).__name__}: {e}")
        raise _http_error(e, "Chat failed")


@app.post("/api/chat/check", response_model=ChatCheckResponse)
def chat_check(request: ChatCheckRequest):
    """
    Check a chat answer that is already on screen against the transcript lines it cites
    (a second, small AI request). The result is shown under the answer, added to the
    answer's audit row and saved in Langfuse as the 'answer_supported' score.
    Never fails: a check that can't run comes back as "skipped".
    """
    with tracing.observe("support-check", as_type="evaluator", trace_id=request.trace_id,
                         parent_id=request.trace_span_id, trace_name="chat",
                         input={"question": request.question, "answer": request.answer,
                                "sources": request.sources}) as step:
        res = check_answer_support(request.question, request.answer, request.sources,
                                   request.segments, request.pause_time, request.visual_segments)
        support = {k: res[k] for k in ("status", "score", "unsupported", "reason")}
        step.update(output=support)
    print(f"[API] Answer check: {support['status']} ({res.get('requests')} requests, {res.get('latency_ms')} ms)")

    if support["score"] is not None:
        tracing.score(request.trace_id, "answer_supported", support["score"], data_type="NUMERIC",
                      comment=f"{support['status']}: {support['reason']}".strip(": "))
    if request.event_id:
        # The check runs after the answer is on screen, so its time is not added to the
        # answer's time; its tokens and cost are.
        usage = ([{"provider": "groq", "model": res.get("model"), "requests": res.get("requests"),
                   "input_tokens": res.get("prompt_tokens"), "output_tokens": res.get("completion_tokens")}]
                 if res.get("requests") else None)
        _safe(storage.add_to_event, request.event_id, usage=usage, extra={"support": support})
    return ChatCheckResponse(support=support)


@app.post("/api/chat/feedback")
def chat_feedback(request: ChatFeedbackRequest):
    """
    The viewer's 👍/👎 on an answer: saved on the answer's audit row and, with Langfuse,
    as the 'user_feedback' score (1 or 0) next to the automatic 'answer_supported', so
    people's opinion and the checker's can be compared. Changing the vote replaces it;
    taking it back removes it.
    """
    if request.value not in (0, 1, None):
        raise HTTPException(status_code=400, detail="value must be 1 (👍), 0 (👎) or null")
    label = {1: "up", 0: "down"}.get(request.value)
    if request.trace_id:
        score_id = f"{request.trace_id}-user_feedback"
        if label:
            tracing.score(request.trace_id, "user_feedback", float(request.value), data_type="NUMERIC",
                          comment="👍 helpful" if request.value else "👎 not helpful", score_id=score_id)
        else:
            tracing.delete_score(score_id)
    if request.event_id:
        _safe(storage.add_to_event, request.event_id, extra={"feedback": label})
    print(f"[API] Answer feedback: {label or 'removed'}")
    return {"ok": True, "feedback": label}


@app.post("/api/playlist", response_model=PlaylistResponse)
def get_playlist(request: VideoRequest):
    """Return metadata for all videos in a YouTube playlist URL."""
    try:
        result = extract_playlist_info(request.url)
        return PlaylistResponse(
            playlist_title=result["playlist_title"],
            videos=[PlaylistVideoItem(**v) for v in result["videos"]],
            total=result["total"],
            skipped=result.get("skipped", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[API] Playlist error: {type(e).__name__}: {e}")
        raise _http_error(e, "Failed to load playlist")


@app.post("/api/export_notes")
async def export_notes(request: ExportNotesRequest):
    """
    Build a downloadable PDF study pack: on-screen slides/diagrams (screenshots)
    paired with distilled notes, scoped to the whole video or up to the pause point.
    Screenshots are best-effort — if video download/ffmpeg fails, the PDF is text-only.

    The Groq notes call and the video-download + frame-extraction are independent,
    so they run concurrently to cut wall-clock time.
    """
    with tracing.observe("export-notes", new_trace=True, video_id=extract_video_id(request.url),
                         input={"url": request.url, "scope": request.scope,
                                "pause_time": request.pause_time}) as trace:
        return await _export_notes(request, trace)


async def _export_notes(request: ExportNotesRequest, trace: tracing.Observation):
    try:
        video_info = await asyncio.to_thread(extract_video_info, request.url)
    except Exception as e:
        raise _http_error(e, "Could not load video", status=400)

    # Determine scope
    pause = request.pause_time if (request.scope == "pause" and request.pause_time and request.pause_time > 0) else None
    if pause is None:
        scope_label = "Whole video"
    else:
        scope_label = f"Up to {int(pause // 60)}:{int(pause % 60):02d}"

    # Visual moments in scope, thinned so every section gets its own screenshot.
    scoped_visuals = request.visual_segments
    if pause is not None:
        scoped_visuals = [v for v in scoped_visuals if v.get("start", 0) <= pause]
    scoped_visuals = _thin_moments(scoped_visuals)
    timestamps = [float(v["start"]) for v in scoped_visuals]

    tmp_dir = tempfile.mkdtemp(prefix="notes_frames_")
    state: dict = {"video_path": None, "frames_problem": None}

    # Photograph each moment at the second that best shows its description, when the
    # visual analysis gave one; never past the pause point (that would be a spoiler).
    seek_at: dict[float, float] = {}
    for v in scoped_visuals:
        f = v.get("frame")
        if isinstance(f, (int, float)) and (pause is None or f <= pause):
            seek_at[float(v["start"])] = float(f)

    async def _build_frames() -> dict:
        if not timestamps:
            return {}
        try:
            # Fast path: grab only the stream chunks around each screenshot.
            stream = await asyncio.to_thread(get_frame_stream_url, video_info["id"])
            if stream:
                frames = await asyncio.to_thread(
                    extract_frames, stream, timestamps, tmp_dir, seek_at=seek_at
                )
                if len(frames) * 2 >= len(timestamps):
                    return frames
                print(f"[API] Only {len(frames)}/{len(timestamps)} screenshots from the stream "
                      "— downloading the video instead")
            # Slow path: download the whole (≤480p) video, then grab frames from it.
            vp = await asyncio.to_thread(download_video, request.url, video_info["id"])
            state["video_path"] = vp
            return await asyncio.to_thread(
                extract_frames, vp, timestamps, os.path.join(tmp_dir, "file"), seek_at=seek_at
            )
        except Exception as e:  # noqa: BLE001 - screenshots are best-effort
            print(f"[API] Study-notes screenshots unavailable ({type(e).__name__}: {e}) — text-only")
            state["frames_problem"] = friendly_error(e) or f"the video could not be fetched ({type(e).__name__})"
            return {}

    async def _build_notes() -> dict:
        return await asyncio.to_thread(
            generate_study_notes, request.segments, scoped_visuals, pause,
            video_title=video_info.get("title") or "",
        )

    async def _build_frames_traced() -> dict:
        with tracing.observe("screenshots", input={"moments": len(timestamps)}) as step:
            frames = await _build_frames()
            step.update(output={"taken": len(frames), "problem": state["frames_problem"]})
            return frames

    try:
        # Screenshots (download + ffmpeg) and the Groq notes call run in parallel.
        frames, notes = await asyncio.gather(_build_frames_traced(), _build_notes())
        pdf_bytes = await asyncio.to_thread(
            build_study_notes_pdf, notes, frames, video_info, scope_label
        )
    except Exception as e:
        print(f"[API] Export notes error: {type(e).__name__}: {e}")
        raise _http_error(e, "Failed to build study notes")
    finally:
        try:
            if state["video_path"] and os.path.exists(state["video_path"]):
                os.remove(state["video_path"])
        except Exception:
            pass
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Tell the user when the PDF is weaker than usual, and why (rate limits above all).
    notices = []
    if notes.get("problem"):
        notices.append(f"⚠️ These are plain notes from the transcript, not AI-written: {notes['problem']}")
    if timestamps and not frames:
        why = state["frames_problem"] or "the screenshots could not be taken"
        notices.append(f"⚠️ The PDF has no screenshots: {why}")

    trace.update(output={"kind": notes.get("kind"), "sections": len(notes.get("sections") or []),
                         "screenshots": len(frames), "pdf_kb": round(len(pdf_bytes) / 1024),
                         "notices": notices})

    filename = f"study-notes-{video_info['id']}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if notices:
        # HTTP headers must be plain ASCII, so the list travels URL-encoded JSON.
        headers["X-Notices"] = urllib.parse.quote(json.dumps(notices, ensure_ascii=False))
    return StreamingResponse(io.BytesIO(pdf_bytes), media_type="application/pdf", headers=headers)


@app.post("/api/set_pause")
def set_pause(data: dict):
    """Called by the player JS when the video is paused."""
    sid = str(data.get("sid") or _DEFAULT_SID)[:64]
    t = data.get("time")
    if t is None:
        _pause_store.pop(sid, None)
    else:
        _pause_store.pop(sid, None)          # re-insert → newest last
        _pause_store[sid] = float(t)
        while len(_pause_store) > _MAX_SESSIONS:
            _pause_store.pop(next(iter(_pause_store)))   # evict oldest
    return {"ok": True}


@app.get("/api/get_pause")
def get_pause(sid: str = _DEFAULT_SID):
    """Returns the most recently stored pause time for this browser session."""
    return {"time": _pause_store.get(sid[:64])}


@app.get("/api/audit")
def audit_list(q: str | None = None, kind: str | None = None, video_id: str | None = None,
               limit: int = 200, offset: int = 0):
    """Audit-trail rows (newest first), filtered by text, kind or video."""
    return {"events": _safe(storage.query_events, q, kind, video_id, limit, offset) or []}


@app.get("/api/chats")
def chats_list(video_id: str):
    """Saved chats about one video, most recently used first (to continue one, or pick an older one)."""
    return {"chats": _safe(storage.list_chats, video_id) or []}


@app.get("/api/chats/messages")
def chat_open(video_id: str, chat_id: str):
    """The questions and answers of one saved chat, oldest first."""
    return {"messages": _safe(storage.chat_messages, video_id, chat_id) or []}


@app.get("/api/audit/stats")
def audit_stats(days: int = 30):
    """Totals and per-day numbers for the audit page."""
    return _safe(storage.event_stats, days) or {}


@app.delete("/api/audit")
def audit_clear():
    """Delete the whole audit history."""
    return {"deleted": _safe(storage.clear_events) or 0}


@app.get("/api/cache")
def cache_list():
    """Videos that have a saved copy."""
    return {"videos": _safe(storage.list_videos) or [], "ttl_days": storage.CACHE_TTL_DAYS}


@app.delete("/api/cache/{video_id}")
def cache_delete(video_id: str):
    """Forget the saved copy of one video."""
    return {"deleted": bool(_safe(storage.delete_video, video_id))}


@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    deepgram_key = os.getenv("DEEPGRAM_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    return {
        "status": "healthy",
        "deepgram_configured": bool(deepgram_key),
        "groq_configured": bool(groq_key),
    }
