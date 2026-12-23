"""
Vision service: analyze a video's on-screen visuals with Gemini.

Given a YouTube URL, returns a timestamped list of visual segments describing
what appears on screen. Purely additive: any failure (missing key, unsupported
video, API error) returns an empty list so the rest of the app is unaffected.
"""

import asyncio
import json
import os
import re
import time

from dotenv import load_dotenv

from backend.services import tracing

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-flash-latest")

_RETRY_DELAYS = (2, 5, 10)   # seconds between retries on a transient 503

# Without a limit Gemini's moments vary wildly run to run (8 or 32 for the same video),
# and a 3-minute "moment" gets one screenshot that rarely matches its description.
# So each moment is capped at a few dozen seconds: 30 s for videos up to 20 minutes,
# growing with length (at most 60 s) so long videos don't produce hundreds of rows.
_MIN_GAP_S, _MAX_GAP_S = 30, 60


def _moment_gap(duration) -> int:
    """Longest a single visual moment may last, in seconds, for a video this long."""
    try:
        d = float(duration or 0)
    except (TypeError, ValueError):
        d = 0.0
    return int(min(_MAX_GAP_S, max(_MIN_GAP_S, round(d / 40))))


def _clock(seconds: float, hours: bool) -> str:
    s = int(seconds)
    if hours:
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


def _prompt(duration=None) -> str:
    """
    The instructions for Gemini. When the length is known the video is cut into fixed
    windows and Gemini must return one row per window — merely asking it to keep moments
    short was ignored (it still returned 3-4 minute stretches).
    """
    try:
        d = float(duration or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d <= 0:
        return _PROMPT.replace("{coverage}", _OPEN_COVERAGE)
    gap = _moment_gap(d)
    hours = d >= 3600
    windows = []
    t = 0.0
    while t < d:
        windows.append(f"{_clock(t, hours)}-{_clock(min(t + gap, d), hours)}")
        t += gap
    coverage = (
        f"The video is {_clock(d, hours)} long. Describe it in these {len(windows)} "
        f"consecutive windows of {gap} seconds and return EXACTLY ONE element per window, "
        f"in order — no window skipped, none merged: {', '.join(windows)}. For each window, "
        '"timestamp" and "end" are the window\'s start and end, and the description is the '
        "most important thing visible during it (a slide, diagram, text, code, demo or scene)."
    )
    return _PROMPT.replace("{coverage}", coverage)


# Used when the video's length is unknown.
_OPEN_COVERAGE = (
    "Identify the meaningful visual moments: new slides, diagrams, charts, important "
    "on-screen text, code, and notable demonstrations or scenes. Start a new moment "
    "whenever the visible content meaningfully changes."
)

_PROMPT = (
    "You are analyzing a video to capture what is shown ON SCREEN (not spoken). "
    "{coverage}\n\n"
    "Return ONLY a JSON array (no prose, no markdown fences). Each element:\n"
    '{"timestamp": "MM:SS", "end": "MM:SS", "frame": "MM:SS", '
    '"label": "slide|diagram|chart|text|code|demo|scene", '
    '"description": "one concise sentence about what is shown"}\n'
    '"frame" is the single moment between "timestamp" and "end" where what you describe '
    "is most clearly visible — a screenshot is taken there, so it must match the "
    "description.\n"
    "Use HH:MM:SS only if the video is over an hour. If the video cannot be seen at all, "
    "return []."
)


def _normalize_youtube_url(url: str) -> str:
    """
    Reduce a YouTube URL to the clean canonical form Gemini accepts:
    https://www.youtube.com/watch?v=VIDEO_ID

    Extra params like &list=RD... or &start_radio=1 make Gemini fetch the page
    as HTML ("Unsupported MIME type: text/html") instead of recognizing it as a
    video, so we strip everything down to the 11-char video id.
    """
    patterns = [
        r"(?:v=)([0-9A-Za-z_-]{11})",
        r"(?:youtu\.be/)([0-9A-Za-z_-]{11})",
        r"(?:embed/)([0-9A-Za-z_-]{11})",
        r"(?:shorts/)([0-9A-Za-z_-]{11})",
    ]
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}"
    return url


def _ts_to_seconds(ts: str) -> float | None:
    """Convert 'MM:SS' or 'HH:MM:SS' to float seconds. None if unparseable."""
    if not isinstance(ts, str) or not ts.strip():
        return None
    parts = ts.strip().split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        m, s = nums
        return float(m * 60 + s)
    if len(nums) == 3:
        h, m, s = nums
        return float(h * 3600 + m * 60 + s)
    return None


def _extract_json_array(raw: str) -> str:
    """Strip markdown fences / surrounding prose and return the JSON array text."""
    text = raw.strip()
    # Remove ```json ... ``` or ``` ... ``` fences
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _parse_visual_response(raw: str) -> list[dict]:
    """
    Parse Gemini's raw text into clean visual segments.

    Returns [{"start": float, "end": float, "label": str, "description": str}],
    sorted by start. Drops malformed rows. Returns [] if nothing parses.
    """
    try:
        data = json.loads(_extract_json_array(raw))
    except (json.JSONDecodeError, ValueError):
        return []
    if not isinstance(data, list):
        return []

    segments: list[dict] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        start = _ts_to_seconds(row.get("timestamp", ""))
        if start is None:
            continue
        end = _ts_to_seconds(row.get("end", "")) or start
        if end < start:
            end = start
        seg = {
            "start": start,
            "end": end,
            "label": str(row.get("label", "scene")).strip() or "scene",
            "description": str(row.get("description", "")).strip(),
        }
        # The best moment to photograph; ignored unless it lies inside the moment.
        frame = _ts_to_seconds(str(row.get("frame", "")))
        if frame is not None and start <= frame <= end:
            seg["frame"] = frame
        segments.append(seg)
    segments.sort(key=lambda s: s["start"])
    return segments


def _gemini_usage(response) -> dict:
    """Token counts Gemini reports for one call. Thinking tokens are billed as output."""
    um = getattr(response, "usage_metadata", None)
    return {
        "provider": "gemini",
        "model": VISION_MODEL,
        "input_tokens": int(getattr(um, "prompt_token_count", None) or 0),
        "output_tokens": int((getattr(um, "candidates_token_count", None) or 0)
                             + (getattr(um, "thoughts_token_count", None) or 0)),
    }


def _call_gemini(youtube_url: str, prompt: str = "") -> tuple[str, dict]:
    """
    Synchronous Gemini call. Sends the YouTube URL + prompt, returns (raw text, usage).
    Isolated so tests can monkeypatch it (a fake may return just the text).
    Raises on any API failure.
    """
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model=VISION_MODEL,
        contents=types.Content(
            parts=[
                types.Part(file_data=types.FileData(file_uri=youtube_url)),
                types.Part(text=prompt or _prompt()),
            ]
        ),
        # LOW media resolution = far fewer tokens per frame → faster and well
        # inside the free-tier limits, at a small cost to fine detail.
        config=types.GenerateContentConfig(
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
        ),
    )
    return response.text or "", _gemini_usage(response)


async def analyze_video_visuals(youtube_url: str, duration: int) -> list[dict]:
    """
    Analyze a video's on-screen visuals with Gemini.

    Returns [{"start": float, "end": float, "label": str, "description": str}].
    Returns [] on any failure (missing key, unsupported video, API error) so the
    audio pipeline is never affected.
    """
    return (await analyze_video_visuals_detailed(youtube_url, duration))["segments"]


async def analyze_video_visuals_detailed(youtube_url: str, duration: int) -> dict:
    """
    Like analyze_video_visuals, plus what it cost:
    {"segments": [...], "usage": {provider, model, input_tokens, output_tokens} | None,
     "latency_ms": int, "problem": None | "no_key" | "quota" | "failed"}.
    usage is None when Gemini was never reached (no key, quota error); "problem" says
    why there are no segments, so the UI can tell the user.
    """
    started = time.perf_counter()

    def done(segments, usage=None, problem=None):
        return {"segments": segments, "usage": usage, "problem": problem,
                "latency_ms": int((time.perf_counter() - started) * 1000)}

    if not os.getenv("GEMINI_API_KEY"):
        print("[Vision] GEMINI_API_KEY not set — skipping visual analysis")
        return done([], problem="no_key")
    clean_url = _normalize_youtube_url(youtube_url)
    # Gemini regularly answers 503 "high demand" for a few seconds. Retry those
    # (only those — quota/429 and other errors fail fast) with a short backoff.
    delays = _RETRY_DELAYS
    prompt = _prompt(duration)
    for attempt in range(len(delays) + 1):
        try:
            with tracing.observe("gemini-visuals", as_type="generation", model=VISION_MODEL,
                                 input={"video": clean_url, "prompt": prompt},
                                 metadata={"attempt": attempt + 1, "duration_s": duration}) as gen:
                res = await asyncio.to_thread(_call_gemini, clean_url, prompt)
                raw, usage = res if isinstance(res, tuple) else (res, None)
                segments = _parse_visual_response(raw)
                if usage:
                    from backend.services.storage import usage_cost
                    gen.update(usage_details={"input": usage["input_tokens"], "output": usage["output_tokens"]},
                               cost_details={"total": usage_cost("gemini", usage["input_tokens"],
                                                                 usage["output_tokens"], model=VISION_MODEL)})
                gen.update(output={"moments": len(segments), "segments": segments})
            used = f" ({usage['input_tokens']:,} tokens in / {usage['output_tokens']:,} out)" if usage else ""
            print(f"[Vision] Got {len(segments)} visual segments{used}")
            return done(segments, usage)
        except Exception as e:  # noqa: BLE001 - vision must never break transcribe
            msg = str(e)
            transient = "503" in msg or "UNAVAILABLE" in msg
            if transient and attempt < len(delays):
                print(f"[Vision] Gemini busy (attempt {attempt + 1}); retrying in {delays[attempt]}s")
                await asyncio.sleep(delays[attempt])
                continue
            print(f"[Vision] Analysis failed ({type(e).__name__}: {e}) — continuing audio-only")
            quota = "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower()
            return done([], problem="quota" if quota else "failed")
    return done([], problem="failed")
