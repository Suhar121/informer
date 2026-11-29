# Agent Call — Design

_Date: 2026-11-29_

## Intent

A web app where you schedule tasks for an AI agent, and at the scheduled time the
agent **calls you**: the app rings with an incoming-call screen, you pick up, and the
agent talks to you by voice (reminds you, tells you what to do, or just chats). You can
also open the app any time and talk or text with the agent normally. The agent can run
on **any LLM** the user configures.

Why: a reminder you have to go and look at is easy to ignore. A call that rings and
talks to you isn't.

## Goals

- Schedule tasks: title, time, repeat (once / daily / weekdays / weekly on chosen days),
  and an instruction for the agent ("Wake me up, go over my day, push me to go to the gym").
- At the scheduled time the app **rings**: full-screen incoming-call UI + ringtone when
  the tab is open; a web push notification when it isn't (tapping it opens the ringing call).
- Pick up → the agent speaks first, opening with the task's instruction, then a
  turn-based voice conversation. Decline / ignore → the call is logged as missed.
- Talk to the agent any time: a chat screen (text) and a "Call agent" button (voice).
- Plug in any LLM from a Settings page: OpenAI, Anthropic (Claude), Google Gemini, Groq,
  OpenRouter, local Ollama, or any OpenAI-compatible URL. Choose provider, model, API key.
- Call history with transcripts.

## Non-goals (this version)

- Native mobile app, real phone numbers / Twilio.
- Multiple users, sign-up, login. Single user, runs locally.
- Realtime voice where you can interrupt the agent mid-sentence.
- Premium voices (ElevenLabs, Whisper, etc.) — but the voice layer is built so they can
  be added later as a setting.
- The agent taking actions in other tools (email, calendar). It talks; it doesn't act.

## Anti-goals (a failure even if it "works")

- A scheduled call that silently doesn't ring.
- API keys exposed to the browser.
- Locking the agent to one LLM provider.

## Constraints

- Browser voice uses the Web Speech API: speech recognition works well in **Chrome and
  Edge** (desktop and Android); Firefox lacks it. Safari support is partial.
- Push notifications require HTTPS or `localhost`. V1 runs on `localhost`.
- A browser can't take over a locked screen like a native call; closed-tab calls arrive
  as a notification.
- Browsers block autoplay audio until the user has interacted with the page; the app
  asks for one click ("Enable calls") on first visit, which also requests notification
  and microphone permission.

## Approaches considered

1. **Browser voice + any LLM** — free speech-to-text/text-to-speech in the browser,
   Python backend for scheduling and LLM calls. Turn-based. _Chosen_: simplest, free
   apart from the LLM, and keeps "any LLM" intact.
2. **Realtime voice models** (OpenAI Realtime, Gemini Live) — most natural, but ties
   voice to one provider and costs more per minute. Rejected for v1.
3. **Approach 1 + premium voice add-ons** — better voice quality, more keys and cost.
   Deferred; the voice layer is an interface so this becomes a setting later.

## How it's built

**Backend — Python, FastAPI** (matches the user's existing stack)
- **SQLite** for tasks, calls (with transcripts), chat messages, settings.
- **APScheduler** runs due tasks. On trigger it creates a `call` record (status
  `ringing`), pushes a `ring` event to open tabs over a WebSocket, and sends a web push
  (`pywebpush`, VAPID keys generated on first run).
- If not answered in 45 seconds → status `missed`. One automatic retry 5 minutes later;
  if missed again, it stays missed.
- **LLM adapter** with two implementations: an OpenAI-compatible client (covers OpenAI,
  Gemini, Groq, OpenRouter, Ollama, custom URLs via base URL) and a native Anthropic
  client. Selected from Settings. Keys stored on the backend only.
- System prompt: a configurable agent persona + your name + current date/time + the
  task's instruction (for scheduled calls).

**Frontend — React + Vite + TypeScript**
- Screens: **Tasks** (list + create/edit), **Chat**, **Calls** (history + transcripts),
  **Settings** (LLM provider/model/key, agent name & persona, your name, voice choice
  & speed, test button).
- **Incoming call overlay**: caller name, task title, ringtone, Accept / Decline.
- **In-call screen**: agent speaking → listening indicator → your words shown live →
  agent reply spoken. Mute and Hang up buttons. Transcript visible.
- Service worker handles push notifications; clicking one opens `/call/<id>`.
- Voice layer behind a small interface (`listen()`, `speak()`) so other engines can be
  swapped in later.

**Rough flow of a scheduled call**

```
scheduler fires → call created (ringing)
  → WebSocket "ring" to open tabs  → overlay + ringtone
  → web push                        → notification → opens /call/<id>
accept → backend asks LLM for opening line → browser speaks it
       → listen → send text → LLM reply → speak → … → hang up → transcript saved
```

## Where it runs (user's decision)

V1 runs on the user's Windows PC (`localhost`). Calls only ring while the server and a
browser (Chrome/Edge) are running and the PC is awake — accepted for v1. Moving to a
cloud server (always-on scheduler, push to phone, needs HTTPS + login) is the planned
next step, so the backend should avoid anything that only works on localhost besides
the bind address.

## Decisions from review (designer's calls — check these)

- **Multiple tabs:** every open tab rings; the first Accept takes the call (server-side
  lock) and the backend broadcasts `taken` so other tabs stop ringing.
- **Missed calls:** the 45s timeout and the 5-minute retry run on the server, regardless
  of tabs. The retry is a new call record linked to the original, and it rings normally
  (overlay + push). A repeating task's next run fires on schedule regardless.
- **Time:** the browser's timezone is saved in Settings and the scheduler uses it
  (APScheduler cron triggers handle daylight saving time).
- **Server was off:** on startup, calls due within the last 15 minutes ring late; older
  ones are logged as `missed (app was off)` so nothing disappears silently.
- **Memory:** one shared agent memory. Each LLM request includes the last 30 chat/call
  messages plus the current conversation. No long-term summarising in v1.
- **Keys:** stored in SQLite on the user's machine, shown masked in Settings, never sent
  back to the browser. The backend binds to `127.0.0.1` only. The model is a free-text
  field with suggestions per provider. The test button sends one short message.
- **Streaming:** v1 waits for the full reply, then speaks it. The adapter is shaped so
  streaming can be added later.
- **No voice support / mic denied:** the call screen falls back to a text box; a banner
  recommends Chrome or Edge.
- **Running it:** Python 3.11+. Development uses Vite + uvicorn; one `start` script builds
  the frontend and serves it from FastAPI on one port. Backend tests cover the scheduler,
  missed-call logic and LLM adapter (mocked); the frontend is checked by hand in the browser.

## Left to the builder

- Ringtone (generate a simple tone with Web Audio rather than ship an audio file).
- Visual styling — clean, phone-call feel; dark by default.
- Exact database schema and API routes.
- Silence detection details for when to stop listening and send.
