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
import os
import shutil
import sys
import tempfile
import time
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
from backend.services.deepgram_service import transcribe_audio
from backend.services.caption_service import get_youtube_captions
from backend.services.groq_service import (
    summarize_with_check, fact_check_for, chat_with_sources, generate_study_notes,
)
from backend.services import storage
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


class FactCheckRequest(BaseModel):
    summary: str
    segments: list[dict]
    pause_time: float
    visual_segments: list[dict] = []
    event_id: int | None = None          # the summary's audit row, to add the check to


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


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict] = []             # transcript lines the answer was based on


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
    transcript_result = await asyncio.to_thread(get_youtube_captions, video_info["id"])

    if transcript_result:
        print(f"[API] YouTube captions found: {len(transcript_result['segments'])} segments")
        return {**transcript_result, "source": "captions"}

    print("[API] No YouTube captions — falling back to Deepgram...")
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

    print(f"[API] Deepgram transcription: {len(transcript_result['segments'])} segments, "
          f"{len(transcript_result.get('words', []))} words")
    return {**transcript_result, "source": "deepgram"}


def _transcribe_usage(transcript_result: dict, vision: dict | None) -> list[dict]:
    """What the outside services used for one transcription (captions are free)."""
    usage = []
    if transcript_result.get("source") == "deepgram":
        usage.append({"provider": "deepgram", "model": os.getenv("DEEPGRAM_MODEL", "nova-2"),
                      "audio_seconds": transcript_result.get("audio_seconds") or 0.0})
    if vision and vision.get("usage"):
        usage.append(vision["usage"])
    return usage


async def _serve_cached(request: TranscribeRequest, cached: dict) -> TranscriptResponse:
    """Build the response from a saved copy, retrying Gemini only if it had found nothing."""
    started = time.perf_counter()
    visuals = cached["visuals"]
    vision = None
    if not visuals and time.time() - cached["visuals_tried_at"] > storage.VISUAL_RETRY_SECONDS:
        try:
            vision = await analyze_video_visuals_detailed(request.url, 0)
            visuals = vision["segments"]
        except Exception as e:  # noqa: BLE001 - visuals are best-effort
            print(f"[API] Visual retry failed ({type(e).__name__}: {e})")
            visuals = []
        _safe(storage.update_visuals, cached["video_id"], visuals)   # also records the attempt time

    _audit("cache_hit", sid=request.sid, video_id=cached["video_id"], video_title=cached["title"],
           latency_ms=int((time.perf_counter() - started) * 1000),
           usage=[vision["usage"]] if vision and vision.get("usage") else None,
           extra={"segments": len(cached["segments"]), "visuals": len(visuals),
                  "visual_retry": vision is not None})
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
        detected_language=cached["language"],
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
    try:
        wanted_id = extract_video_id(request.url)
        if wanted_id and not request.refresh:
            cached = await asyncio.to_thread(_safe, storage.get_video, wanted_id)
            if cached and (cached["segments"] or cached["visuals"]):
                return await _serve_cached(request, cached)

        # Step 1: Kick off visual analysis immediately — it only needs the URL,
        # not the metadata, so it overlaps the (blocking) metadata + audio work.
        print(f"[API] Loading video: {request.url}")
        started = time.perf_counter()
        vision_task = asyncio.create_task(analyze_video_visuals_detailed(request.url, 0))

        # Step 2: Extract metadata + run the audio transcript pipeline.
        try:
            video_info = await asyncio.to_thread(extract_video_info, request.url)
            print(f"[API] Video: {video_info['title']} (duration: {video_info['duration']}s)", flush=True)
            transcript_result = await _get_audio_transcript(request.url, video_info)
        except BaseException:
            vision_task.cancel()  # don't leave the Gemini call running orphaned
            raise

        # Step 3: Collect the visual analysis (already running in parallel).
        vision = await vision_task
        visual_segments = vision["segments"]

        # Step 4: Save a copy so the next visit to this video is instant.
        if transcript_result["segments"] or visual_segments:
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
                      "transcript_source": transcript_result.get("source")})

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
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail=f"Audio processing error: {str(e)}")
    except Exception as e:
        print(f"[API] Error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"Transcription failed: {str(e)}")


@app.post("/api/summarize", response_model=SummarizeResponse)
def summarize_video(request: SummarizeRequest):
    """
    Summarize transcript content up to the pause point using Groq LLM, then (unless
    turned off) fact-check the summary against the transcript.
    """
    try:
        print(f"[API] Summarizing transcript up to {request.pause_time:.1f}s "
              f"({len(request.segments)} total segments, fact_check={request.fact_check})")

        res = summarize_with_check(
            request.segments, request.pause_time, request.visual_segments, request.fact_check
        )
        segments_used = len([s for s in request.segments if s["start"] <= request.pause_time])

        print(f"[API] Summary generated ({segments_used} segments used)")

        event_id = None
        if not res.get("empty"):
            event_id = _audit("summary", sid=request.sid, video_id=request.video_id, video_title=request.video_title,
                   answer=res["summary"], model=res.get("model"), latency_ms=res.get("latency_ms"),
                   prompt_tokens=res.get("prompt_tokens"), completion_tokens=res.get("completion_tokens"),
                   requests=res.get("requests"),
                   extra={"pause_time": request.pause_time, "fact_check": res.get("fact_check")})

        return SummarizeResponse(
            summary=res["summary"],
            pause_time=request.pause_time,
            segments_used=segments_used,
            fact_check=res.get("fact_check"),
            event_id=event_id,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[API] Summarize error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"Summarization failed: {str(e)}")


@app.post("/api/fact_check", response_model=FactCheckResponse)
def fact_check_endpoint(request: FactCheckRequest):
    """
    Fact-check a summary that is already on screen (the app shows the summary first and
    checks it here, because on Groq's free tier the check often has to wait for the
    per-minute limit). Never fails: a check that can't run comes back as "skipped".
    """
    fc = fact_check_for(request.summary, request.segments, request.pause_time, request.visual_segments)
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

        res = chat_with_sources(
            question=request.question,
            segments=request.segments,
            pause_time=request.pause_time,
            chat_history=history,
            visual_segments=request.visual_segments,
        )

        print(f"[API] Chat answer generated ({len(res['answer'])} chars, {len(res['sources'])} sources)")

        _audit("chat", sid=request.sid, video_id=request.video_id, video_title=request.video_title,
               question=request.question, answer=res["answer"], sources=res["sources"],
               model=res.get("model"), latency_ms=res.get("latency_ms"),
               prompt_tokens=res.get("prompt_tokens"), completion_tokens=res.get("completion_tokens"),
               requests=res.get("requests"),
               extra={"pause_time": request.pause_time})

        return ChatResponse(answer=res["answer"], sources=res["sources"])

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"[API] Chat error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"Chat failed: {str(e)}")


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
        raise HTTPException(status_code=500, detail=f"Failed to load playlist: {str(e)}")


@app.post("/api/export_notes")
async def export_notes(request: ExportNotesRequest):
    """
    Build a downloadable PDF study pack: on-screen slides/diagrams (screenshots)
    paired with distilled notes, scoped to the whole video or up to the pause point.
    Screenshots are best-effort — if video download/ffmpeg fails, the PDF is text-only.

    The Groq notes call and the video-download + frame-extraction are independent,
    so they run concurrently to cut wall-clock time.
    """
    try:
        video_info = await asyncio.to_thread(extract_video_info, request.url)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not load video: {str(e)}")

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
    state: dict = {"video_path": None}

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
            return {}

    async def _build_notes() -> dict:
        return await asyncio.to_thread(
            generate_study_notes, request.segments, scoped_visuals, pause
        )

    try:
        # Screenshots (download + ffmpeg) and the Groq notes call run in parallel.
        frames, notes = await asyncio.gather(_build_frames(), _build_notes())
        pdf_bytes = await asyncio.to_thread(
            build_study_notes_pdf, notes, frames, video_info, scope_label
        )
    except Exception as e:
        print(f"[API] Export notes error: {type(e).__name__}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to build study notes: {str(e)}")
    finally:
        try:
            if state["video_path"] and os.path.exists(state["video_path"]):
                os.remove(state["video_path"])
        except Exception:
            pass
        shutil.rmtree(tmp_dir, ignore_errors=True)

    filename = f"study-notes-{video_info['id']}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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
