"""Saved chats: continue a video's last conversation, start a new one, reopen an older one."""
import os
import sys

from fastapi.testclient import TestClient

import backend.main as main
from backend.services import storage

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend"))
from view_helpers import chat_label, history_from_saved  # noqa: E402

client = TestClient(main.app)
VID = "dQw4w9WgXcQ"
SEG = [{"text": "a", "start": 0.0, "end": 1.0}]


def _fake_chat(monkeypatch, seen: list):
    def fake(**kw):
        seen.append(kw["chat_history"])
        return {"answer": f"A to {kw['question']}", "sources": [{"start": 0.0, "time": "00:00", "text": "a"}],
                "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 100, "model": "m"}
    monkeypatch.setattr(main, "chat_with_sources", fake)


def _ask(q, chat_id, history=()):
    return client.post("/api/chat", json={"question": q, "segments": SEG, "pause_time": 42.0,
                                          "chat_history": list(history), "sid": "s1",
                                          "video_id": VID, "video_title": "T", "chat_id": chat_id}).json()


def test_questions_are_grouped_into_chats_newest_first(monkeypatch):
    _fake_chat(monkeypatch, [])
    _ask("Q1", "chat-a")
    _ask("Q2", "chat-a")
    _ask("New topic", "chat-b")
    chats = client.get("/api/chats", params={"video_id": VID}).json()["chats"]
    assert [c["chat_id"] for c in chats] == ["chat-b", "chat-a"]          # most recently used first
    assert chats[1]["questions"] == 2 and chats[1]["first_question"] == "Q1"
    assert client.get("/api/chats", params={"video_id": "other"}).json()["chats"] == []


def test_a_reopened_chat_has_its_answers_sources_check_and_vote(monkeypatch):
    _fake_chat(monkeypatch, [])
    r = _ask("Q1", "chat-a")
    client.post("/api/chat/feedback", json={"value": 0, "event_id": r["event_id"]})
    storage.add_to_event(r["event_id"], extra={"support": {"status": "supported", "score": 1.0}})
    msgs = client.get("/api/chats/messages", params={"video_id": VID, "chat_id": "chat-a"}).json()["messages"]
    assert len(msgs) == 1
    m = msgs[0]
    assert m["question"] == "Q1" and m["answer"] == "A to Q1" and m["sources"][0]["time"] == "00:00"
    assert m["pause_time"] == 42.0 and m["feedback"] == "down" and m["support"]["status"] == "supported"

    hist = history_from_saved(msgs)
    assert [h["role"] for h in hist] == ["user", "assistant"]
    assert hist[1]["feedback"] == 0 and hist[1]["mid"] == f"e{r['event_id']}" and hist[1]["pause"] == 42.0
    assert hist[1]["check_pending"] is False


def test_continuing_a_chat_sends_its_earlier_messages(monkeypatch):
    seen = []
    _fake_chat(monkeypatch, seen)
    _ask("Q1", "chat-a")
    msgs = client.get("/api/chats/messages", params={"video_id": VID, "chat_id": "chat-a"}).json()["messages"]
    history = [{"role": h["role"], "content": h["content"]} for h in history_from_saved(msgs)]
    _ask("Why?", "chat-a", history)
    assert seen[-1] == [{"role": "user", "content": "Q1"}, {"role": "assistant", "content": "A to Q1"}]
    assert client.get("/api/chats", params={"video_id": VID}).json()["chats"][0]["questions"] == 2


def test_questions_saved_before_chat_ids_are_grouped_by_browser_session():
    storage.log_event("chat", sid="old1", video_id=VID, question="Old A", answer="a")
    storage.log_event("chat", sid="old1", video_id=VID, question="Old B", answer="b")
    storage.log_event("chat", sid="old2", video_id=VID, question="Other session", answer="c")
    storage.log_event("summary", sid="old1", video_id=VID, answer="not a chat")
    chats = {c["chat_id"]: c for c in storage.list_chats(VID)}
    assert set(chats) == {"s-old1", "s-old2"} and chats["s-old1"]["questions"] == 2
    assert [m["question"] for m in storage.chat_messages(VID, "s-old1")] == ["Old A", "Old B"]


def test_chat_label_is_short_and_shows_when_the_chat_started():
    import time
    label = chat_label({"started_at": 0, "first_question": "What   is " + "x" * 80, "questions": 1})
    first, second = label.split("  \n")
    assert first.startswith("What is x") and first.endswith("…") and len(first) <= 34
    assert second == f":gray[{time.strftime('%d %b, %H:%M', time.localtime(0))}]"
    assert chat_label({"started_at": 0, "first_question": "", "questions": 0}).startswith("(no question)")
