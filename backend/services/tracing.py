"""
Optional Langfuse tracing: every AI request (Groq, Gemini, Deepgram) shows up in
Langfuse as a timeline with its prompt, answer, tokens, cost and time, and the answer
checks are saved there as scores.

Turned on by LANGFUSE_PUBLIC_KEY + LANGFUSE_SECRET_KEY in backend/.env (and
LANGFUSE_BASE_URL for the US region or a self-hosted server). Without them every
function here does nothing.

Tracing must never break the app: any error inside it is printed once and ignored, and
the Langfuse library sends its data in the background, so a slow or unreachable
Langfuse does not slow a request down.
"""

import os
from contextlib import contextmanager

_client = None          # the Langfuse client, or None when tracing is off
_ready = False          # True once we have decided whether tracing is on
_warned: set = set()


def _warn(where: str, e: Exception) -> None:
    key = (where, type(e).__name__)
    if key not in _warned:
        _warned.add(key)
        print(f"[Tracing] {where} failed ({type(e).__name__}: {e}) — carrying on without it")


def _get():
    """The Langfuse client, created on first use; None when tracing is off."""
    global _client, _ready
    if _ready:
        return _client
    _ready = True
    if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
        return None
    if os.getenv("LANGFUSE_TRACING", "on").strip().lower() in ("off", "0", "false", "no"):
        return None
    try:
        from langfuse import Langfuse
        _client = Langfuse()          # reads the keys and LANGFUSE_BASE_URL from the environment
        print("[Tracing] Langfuse tracing is on")
    except Exception as e:  # noqa: BLE001
        _warn("Langfuse setup", e)
        _client = None
    return _client


def enabled() -> bool:
    return _get() is not None


def use_client(client) -> None:
    """Use this client (tests pass a fake or an in-memory one; None turns tracing off)."""
    global _client, _ready
    _client, _ready = client, True


class Observation:
    """What a `with observe(...)` block gets: a safe handle on the Langfuse span (or nothing)."""

    def __init__(self, span=None):
        self._span = span

    @property
    def trace_id(self) -> str | None:
        return getattr(self._span, "trace_id", None) if self._span is not None else None

    @property
    def id(self) -> str | None:
        """This step's own id, so a later step can be nested under it."""
        return getattr(self._span, "id", None) if self._span is not None else None

    def update(self, **fields) -> None:
        """Add output, usage, cost, metadata… to the span. None values are left out."""
        if self._span is None:
            return
        try:
            self._span.update(**{k: v for k, v in fields.items() if v is not None})
        except Exception as e:  # noqa: BLE001
            _warn("update", e)


# A step joined to an earlier trace (the answer check runs in a second request, after the
# 'chat' step has finished) is flagged by the Langfuse library as a new top-level step,
# because it can't see the parent in this request. We know the parent, so clear the flags
# and Langfuse shows the check INSIDE its question instead of as a separate row.
_ROOT_FLAGS = ("langfuse.internal.as_root", "langfuse.internal.is_app_root")


def _not_a_root(handle: "Observation") -> None:
    otel_span = getattr(handle._span, "_otel_span", None)
    if otel_span is None:
        return
    try:
        for flag in _ROOT_FLAGS:
            otel_span.set_attribute(flag, False)
    except Exception as e:  # noqa: BLE001
        _warn("nesting", e)


def _short(value, limit: int = 200) -> str:
    # Trace-wide attributes must be short strings.
    return str(value)[:limit]


@contextmanager
def observe(name: str, *, as_type: str = "span", trace_id: str | None = None,
            parent_id: str | None = None, trace_name: str | None = None,
            session_id: str | None = None, video_id: str | None = None,
            tags: list[str] | None = None, new_trace: bool = False, **fields):
    """
    Record the block as one step in Langfuse.

    new_trace=True starts a trace named `name` (one per user action: a question, a
    summary, a video load) and tags it with the browser session and video, so Langfuse
    can group a person's questions. trace_id adds the step to an earlier trace instead,
    nested under the step parent_id (the answer check goes under its 'chat' step), and
    trace_name keeps that trace's name. Otherwise the step nests inside whatever step is
    running. `fields` go to Langfuse as they are (input, model, …).
    """
    lf = _get()
    opened = []                    # context managers to close, innermost last
    handle = Observation()
    if lf is not None:
        try:
            kw = {k: v for k, v in fields.items() if v is not None}
            if trace_id:
                kw["trace_context"] = ({"trace_id": trace_id, "parent_span_id": parent_id}
                                       if parent_id else {"trace_id": trace_id})
            cm = lf.start_as_current_observation(name=name, as_type=as_type, **kw)
            handle = Observation(cm.__enter__())
            opened.append(cm)
            if trace_id and parent_id:
                _not_a_root(handle)
            if new_trace or trace_id:
                from langfuse import propagate_attributes
                pa = propagate_attributes(
                    session_id=_short(session_id) if session_id else None,
                    metadata={"video_id": _short(video_id)} if video_id else None,
                    tags=tags or None,
                    trace_name=name if new_trace else trace_name,
                )
                pa.__enter__()
                opened.append(pa)
        except Exception as e:  # noqa: BLE001
            _warn(f"start '{name}'", e)
    try:
        yield handle
    except BaseException as e:
        handle.update(level="ERROR", status_message=f"{type(e).__name__}: {e}"[:1000])
        raise
    finally:
        for cm in reversed(opened):
            try:
                cm.__exit__(None, None, None)
            except Exception as e:  # noqa: BLE001
                _warn(f"end '{name}'", e)


def score(trace_id: str | None, name: str, value, *, comment: str | None = None,
          data_type: str | None = None, score_id: str | None = None) -> None:
    """Save a score (e.g. how well an answer is backed by the transcript) on a trace.
    Saving again with the same score_id replaces the earlier value (a changed 👍/👎)."""
    lf = _get()
    if lf is None or not trace_id:
        return
    try:
        kw = {"score_id": score_id} if score_id else {}
        lf.create_score(trace_id=trace_id, name=name, value=value,
                        comment=comment or None, data_type=data_type, **kw)
    except Exception as e:  # noqa: BLE001
        _warn("score", e)


def delete_score(score_id: str) -> None:
    """Remove a score saved with score_id (a 👍/👎 that was taken back)."""
    lf = _get()
    if lf is None or not score_id:
        return
    try:
        lf.api.scores.delete(score_id)
    except Exception as e:  # noqa: BLE001
        _warn("delete score", e)


def flush() -> None:
    """Send anything still queued (called when the backend shuts down)."""
    if _client is not None:
        try:
            _client.flush()
        except Exception as e:  # noqa: BLE001
            _warn("flush", e)
