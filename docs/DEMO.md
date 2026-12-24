# Demo guide: YouTube Smart Chatbot

A 12-minute walkthrough for showing the project to someone, such as an interviewer. Each step says what to click and what to say. Do the "Before the demo" part first, so nothing waits on a download or a quota while someone is watching.

---

## Before the demo (10 minutes, the day before or that morning)

1. **Start both parts.** Run each in its own terminal, from the project folder:
   ```bash
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8011
   python -m streamlit run frontend/app.py --server.port 8502
   ```
   Open http://localhost:8502. If Streamlit starts on 8501 on your machine, use that port.
2. **Load the demo videos once,** so they are saved. Later loads take under a second and use no AI quota:
   - Pizza Galleria (Shark Tank pitch): `https://www.youtube.com/watch?v=LA8As1dKjTw`
   - The House Party (Shark Tank pitch): `https://www.youtube.com/watch?v=ojMtCdTDeyo`
   - A Tamil YouTube Short: `https://www.youtube.com/shorts/nsvYkHDueA4`
3. **Open Langfuse** (https://cloud.langfuse.com) in a second browser tab and log in. Leave it on **Tracing → Traces**.
4. **Run the test set once** if you haven't today: `python -m evals.chat_eval --run-name "demo day"`. It takes about 5 minutes, so the score is ready before you start.
5. **Mind the free-tier quotas.** Groq and Gemini have daily limits (Gemini: about 20 video analyses a day). A demo uses about 10 Groq requests and a test-set run about 30. Don't re-transcribe during a demo.
6. **Have one earlier chat ready.** On Pizza Galleria, ask one question the day before (for example *What is Pizza Galleria?*). When you load the video in the demo, that chat opens and is listed in the left sidebar, so you can show saved chats in step 5.

---

## The demo

### 1. The problem (30 seconds, no clicking)

> "When you watch a long video to learn something, you can't ask it questions. This app turns any YouTube video into something you can talk to. It shows a live transcript, summarises what you've watched so far, answers questions with the exact moments it used, and exports study notes. It works in any language, and every answer is checked and traced."

### 2. Load a video (1 minute)

- Paste the Pizza Galleria link and click **Transcribe**. It loads at once, because it's saved.
- Press play. The words appear one by one as they're spoken.
- Open **📺 Visual Timeline**, then click a **▶ time** in it. The video jumps to that moment. The times in **Full Transcript Text** work the same way.

> "Two things run in parallel when a video is first loaded: the transcript (YouTube captions, or Deepgram speech-to-text when there are none) and a Gemini vision model that describes what's on screen every 30 seconds. The second load came from SQLite, so it used no AI calls. The timeline only shows what I've already watched, so it doesn't spoil the rest."

### 3. Summary up to the pause point (1 minute)

- Pause at about 8:00 and click **🤖 Get AI Summary**.
- The summary shows first. A moment later, the fact-check note appears under it.

> "The summary only covers what I've watched, so it doesn't spoil the rest. A second AI pass then checks each statement against the transcript and removes anything the video doesn't say. It shows me what was removed. The check runs after the summary is on screen, so it doesn't slow the answer down."

### 4. Ask questions (2 minutes)

- Click **🆕 New chat** in the left sidebar, so the questions start in a fresh chat. The question box now says *⏸️ Pause the video where you are, then ask your question…*, because a new chat needs to know how far you've watched.

Ask these three questions one at a time:

| Ask | What to point at |
|-----|------------------|
| *When was Pizza Galleria launched?* | The answer (December 2015), then the **▶ time** buttons under it: click one and the video jumps to that moment |
| *How much money are the founders asking for, and for how much equity?* | The check line under the answer: ✅ backed / 🟡 partly / ⚠️ not backed |
| *Who won the 2011 Cricket World Cup?* | It says the video doesn't cover this, cites no lines, and the check says ℹ️ no lines cited |

> "This is retrieval-augmented generation. Every transcript line is numbered, and the model has to end its answer with the line numbers it used. Those become the clickable sources. Then a small second request checks the answer against only those lines (not the whole transcript), so it's cheap and fast. For questions the video doesn't answer, it's told to say so instead of guessing."

- Click 👍 under one answer.

> "Viewers can rate answers. The vote goes on the audit row and into Langfuse as a score, next to the automatic check."

### 5. Saved chats (1 minute)

- Ask *Which question did I ask first?* It answers from the conversation, not the transcript.
- Point at the left sidebar: **💬 Chats for this video** now lists two chats, the one from yesterday and this one. Each row shows its first question and when it started.
- Click yesterday's chat. It opens with its answers, sources and votes. Click today's chat to come back. The video keeps playing while you switch.

> "Like ChatGPT, every chat is saved per video. Each question carries a chat id, so the audit table can group the questions into chats. If you come back tomorrow and paste the same link, your last chat opens and you carry on, or you start a new one. The model gets the earlier messages too, so follow-up questions work. Facts about the video still come only from the transcript."

### 6. Another language (1 minute)

- Load the Tamil Short. The badge says **TA**.

> "YouTube labelled this video as Korean. The app reads the script the words are written in, so the badge says Tamil. Deepgram's nova-3 multi model handles mixed languages, like Hindi and English in one sentence."

### 7. Study notes PDF (1 minute, optional)

- Back on Pizza Galleria, click **📄 Generate Study Notes PDF** and choose **up to pause**.

> "It takes screenshots straight from YouTube's HLS stream, a few seconds per picture, four at a time, instead of downloading the whole video. The notes are sized to fit Groq's free-tier limit of 8,000 tokens a minute. For a film it writes scene notes instead of a made-up lesson."

### 8. Audit trail (1 minute)

- Click **📜 Audit trail & saved videos**.
- Point at the totals, the cost estimate, the per-day chart, and the **Check** and **Feedback** columns.

> "Every video load, summary and question is logged with what each AI service used: Groq and Gemini tokens, and Deepgram audio minutes. There's an estimated cost at paid prices. This is the in-app view. Langfuse is the developer view."

### 9. Langfuse: tracing (2 minutes)

Switch to the Langfuse tab and open **Tracing → Traces**.

- Open the latest **chat** trace. Inside it you'll find **chat-answer** and **support-check**, each with its prompt, answer, tokens, cost and time.
- Open a **load-video** trace. It shows video-info, youtube-captions or download-audio plus the deepgram chunks, and gemini-visuals.
- Open **Scores**. You'll see `answer_supported`, `summary_supported` and `user_feedback`.

> "Each user action is one trace, grouped by browser session and tagged with the video. The check runs in a separate request after the answer is shown. It still nests inside the same trace: I pass the trace and span ids back to the backend. So one question is one row, with its quality score attached. If Langfuse is down or the keys are missing, the app works exactly the same."

### 10. Langfuse: the test set (1 minute)

- Open **Datasets → youtube-chatbot-questions → Runs**. Open a run, or select two runs to compare them.

> "I wrote 15 questions about three videos, each with the words a right answer must contain. Three of them are questions the video never answers, where the right reply is 'the video doesn't say'. The script asks the real chatbot every question and grades every answer. Each run is saved as a Langfuse experiment. The first run scored 12 of 15. Looking at the misses showed two grader bugs (the model writes '5 %' with a narrow no-break space) and one real bug: for an off-topic question the model sometimes wrote only 'SOURCES: none', and the app showed that as the answer. I fixed both and re-ran: 15 of 15, every checked answer backed by its lines. That's the point of a test set: changes are measured, not guessed."

---

## Questions you may get

| Question | Short answer |
|----------|--------------|
| Why Groq? | Very fast, and it has a free tier. The model is gpt-oss-120b. Everything is sized for its 8,000-tokens-a-minute limit, and the app waits out per-minute limits instead of failing. |
| How do you stop hallucinations? | Answers use only the watched transcript, must cite line numbers, and are checked against those lines by a second request. Summaries are fact-checked and unsupported lines removed. Both checks are second opinions, not guarantees. |
| Why not a vector database? | One video's transcript up to the pause point fits in the prompt, so every line can be numbered and cited exactly. A vector store would matter for searching many videos at once. |
| Does the chatbot remember the conversation? | Yes. Each chat's earlier messages are sent with the next question, and every chat is saved in SQLite per video, so you can reopen it later from the sidebar. |
| What if a video has no captions? | The audio is downloaded and sent to Deepgram (nova-3, multi-language) in parallel chunks. The audio file is deleted afterwards. |
| What happens when a quota runs out? | Each service's rate-limit error becomes one plain sentence in the app: what happened and when it will work again. Saved copies keep working. |
| How is it tested? | A pytest suite (about 210 tests, no network: the AI services are mocked), a browser test of the UI, and the 15-question test set against the real chatbot. |
| What does it cost? | On free tiers, nothing. The audit page estimates the cost at paid prices. A question is about 3,000 tokens, roughly $0.0005. |
| What would you do next? | Run the test set automatically on every change, add login before putting it online, and support searching across all saved videos. |

---

## If something goes wrong live

| Problem | What to do |
|---------|------------|
| ⏳ yellow rate-limit message | Say "that's the free tier's per-minute limit, and the app tells the user instead of crashing". Wait a minute, or move on to the audit page. |
| A video loads slowly | It isn't saved yet. Use one of the three demo videos. |
| Langfuse shows nothing new | Traces arrive within a few seconds. Refresh, or check the time filter in the top right. |
