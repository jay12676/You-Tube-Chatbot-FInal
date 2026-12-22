"""Deepgram nova-3 in multi mode: the right request settings and the video's language."""
from backend.services import deepgram_service as dg


def test_nova3_uses_multi_language_not_auto_detect():
    assert dg._language_params("nova-3") == {"language": dg.DEEPGRAM_LANGUAGE}
    assert dg._language_params("nova-2") == {"detect_language": "true"}
    if dg.DEEPGRAM_MODEL.startswith("nova-3"):
        assert "detect_language" not in dg._DEEPGRAM_PARAMS


def _resp(words, languages=None, detected=None):
    ch = {"alternatives": [{"transcript": " ".join(w["word"] for w in words), "words": words,
                            **({"languages": languages} if languages else {})}]}
    if detected:
        ch["detected_language"] = detected
    return {"results": {"channels": [ch]}, "metadata": {"duration": 120.0}}


def test_language_is_the_one_most_words_are_in():
    words = ([{"word": "w", "start": i, "end": i + .5, "language": "hi"} for i in range(30)]
             + [{"word": "e", "start": 40 + i, "end": 40.5 + i, "language": "en"} for i in range(10)])
    assert dg._parse_deepgram_result(_resp(words, ["hi", "en"]))["detected_language"] == "hi"


def test_language_list_used_when_words_have_no_tag():
    words = [{"word": "w", "start": 0, "end": 1}]
    assert dg._parse_deepgram_result(_resp(words, ["ta", "bn"]))["detected_language"] == "ta"


def test_nova2_detected_language_still_read():
    words = [{"word": "w", "start": 0, "end": 1}]
    assert dg._parse_deepgram_result(_resp(words, detected="de"))["detected_language"] == "de"


def _chunk(tmp_path):
    p = tmp_path / "c.m4a"
    p.write_bytes(b"audio")
    return str(p)


def _client_returning(statuses, calls):
    import httpx

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **k):
            code = statuses[min(len(calls), len(statuses) - 1)]
            calls.append(code)
            req = httpx.Request("POST", url)
            body = _resp([{"word": "w", "start": 0, "end": 1}], ["ta"]) if code == 200 else {}
            return httpx.Response(code, request=req, json=body)
    return Client


def test_a_temporary_deepgram_error_is_retried(monkeypatch, tmp_path):
    import asyncio
    calls = []
    monkeypatch.setattr(dg.httpx, "AsyncClient", _client_returning([408, 200], calls))
    monkeypatch.setattr(dg, "_RETRY_DELAYS_S", (0, 0))
    out = asyncio.run(dg._transcribe_single_file(_chunk(tmp_path), "key"))
    assert calls == [408, 200] and out["detected_language"] == "ta"


def test_a_real_deepgram_error_is_not_retried(monkeypatch, tmp_path):
    import asyncio
    import httpx
    import pytest
    calls = []
    monkeypatch.setattr(dg.httpx, "AsyncClient", _client_returning([402], calls))
    monkeypatch.setattr(dg, "_RETRY_DELAYS_S", (0, 0))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(dg._transcribe_single_file(_chunk(tmp_path), "key"))
    assert calls == [402]           # out of credit: retrying won't help
