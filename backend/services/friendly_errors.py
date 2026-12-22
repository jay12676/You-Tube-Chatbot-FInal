"""
Turn errors from the outside services (Groq, Gemini, Deepgram, YouTube) into one plain
sentence a user understands — above all rate limits, which are temporary and should not
look like a broken app. Returns None for errors it doesn't recognise; the caller then
shows its usual message.
"""


def _status(e: Exception) -> int | None:
    code = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    try:
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def _service(e: Exception) -> str | None:
    mod = type(e).__module__ or ""
    name = type(e).__name__
    if mod.startswith("groq"):
        return "groq"
    if mod.startswith("google"):
        return "gemini"
    if mod.startswith(("yt_dlp", "youtube_transcript_api")) or name == "CaptionsBlocked":
        return "youtube"
    url = str(getattr(getattr(e, "request", None), "url", "") or "")
    if "deepgram" in url:
        return "deepgram"
    return None


def is_limit(e: Exception) -> bool:
    """True when the error is a usage limit (rate limit, quota, out of credit) we recognise."""
    if friendly_error(e) is None:
        return False
    low = str(e).lower()
    return (_status(e) in (429, 413, 402) or type(e).__name__ in ("RateLimitError", "CaptionsBlocked")
            or any(k in low for k in ("too many requests", "not a bot", "resource_exhausted",
                                      "quota", "blocking requests from your ip")))


def friendly_error(e: Exception) -> str | None:
    msg = str(e)
    low = msg.lower()
    status = _status(e)
    service = _service(e)

    if service == "groq":
        if status == 429 or type(e).__name__ == "RateLimitError":
            if any(k in msg for k in ("per day", "(RPD)", "(TPD)")):
                return ("Groq's free daily limit is used up (about 100 requests a day). "
                        "It resets within 24 hours.")
            return ("Groq's free per-minute limit is busy (8,000 tokens a minute). "
                    "Wait about a minute and try again.")
        if status == 413 or "too large" in low:
            return ("This request is too big for Groq's free per-minute limit. Try a shorter "
                    "part of the video (pause earlier) or wait a minute.")
        if status == 401:
            return "The Groq API key is missing or wrong — check GROQ_API_KEY in .env."
        if status and status >= 500:
            return "Groq is having problems right now. Try again in a few minutes."

    if service == "gemini":
        if status == 429 or "resource_exhausted" in low or "quota" in low:
            return "The daily Gemini limit is reached. It works again tomorrow."
        if status == 503 or "unavailable" in low:
            return "Gemini is overloaded right now. Try again in a few minutes."

    if service == "deepgram":
        if status == 402:
            return "Deepgram (speech-to-text) has run out of credit. Add credit to the Deepgram account."
        if status == 429:
            return "Deepgram (speech-to-text) is limiting requests. Wait a minute and try again."
        if status == 401:
            return "The Deepgram API key is missing or wrong — check DEEPGRAM_API_KEY in .env."

    if service == "youtube" or "youtube" in low:
        if ("too many requests" in low or "429" in msg or "not a bot" in low
                or "blocking requests from your ip" in low or type(e).__name__ == "CaptionsBlocked"):
            return ("YouTube is temporarily limiting requests from this computer (too many "
                    "requests). Try again in a few hours.")
    return None
