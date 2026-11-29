# Agent Call Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web app where scheduled tasks make an AI agent "call" you in the browser (ringing screen, voice conversation), plus on-demand chat and calls, on any LLM.

**Architecture:** FastAPI backend owns all state (SQLite), scheduling (APScheduler), the call state machine, LLM calls and web push; it broadcasts call events over one WebSocket. A React frontend renders the screens and does voice in the browser (Web Speech API). In production one FastAPI process serves the built frontend on one port.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, SQLModel (SQLite), APScheduler 3.10.x, httpx, pywebpush, pytest + respx · React 18 + Vite + TypeScript, React Router.

**Spec:** `docs/specs/2026-11-29-agent-call-app-design.md`

## Global Constraints

- Backend binds to `127.0.0.1` only. API keys never leave the backend; GET responses mask them.
- Ring timeout **45 s** → `missed`; **one** automatic retry **5 min** later as a new call with `retry_of` set; retries are never retried.
- Startup catch-up: due within the last **15 min** → ring now; older → call record `missed`, `missed_reason="app_off"`.
- Agent memory: last **30** messages (chat + call, by time) + current conversation.
- Scheduler timezone = `settings.timezone` (IANA name sent by the browser).
- Providers: `openai`, `anthropic`, `gemini`, `groq`, `openrouter`, `ollama`, `custom`. All but `anthropic` use the OpenAI-compatible client.
- No auth, single user. Chrome/Edge are the supported browsers; others fall back to text in calls.
- Run all commands from the project root in PowerShell. Python venv at `backend\.venv`.

## Review Focus

1. **LLM failure mid-call** (bad key, provider down, Ollama not running): call must not crash; endpoint returns 502 `{error}` and the call screen speaks/shows "Sorry, I couldn't reach the model." — test in Task 3.
2. **Accepting a call that already timed out or was taken in another tab**: 409, UI shows "Missed"/"Answered elsewhere" — test in Task 4.
3. **Editing or deleting a task**: its old job is removed and (on edit) rescheduled; deleted tasks never ring — test in Task 5.
4. **Invalid schedules**: `once` in the past, `weekly` with no days, bad `HH:MM` → 422 — test in Task 1.
5. **Settings saved with an empty api_key field** (the masked value round-trips): existing key is kept, not wiped — test in Task 1.

---

## File Structure

```
backend/
  requirements.txt
  app/
    main.py          FastAPI app, lifespan (db init, scheduler start, catch-up), static mount, routers
    db.py            engine, get_session, init_db
    models.py        Settings, Task, Call, Message, PushSubscription (SQLModel tables) + API schemas
    settings_repo.py get_settings(session), update_settings(session, patch), mask_key(key)
    llm.py           LLMError, LLMClient protocol, OpenAICompatClient, AnthropicClient, client_from_settings, PROVIDER_PRESETS
    agent.py         build_system_prompt, history_for, agent_reply, agent_opening
    hub.py           WebSocket hub: connect/disconnect/broadcast
    calls.py         call state machine (pure-ish, takes `now`)
    scheduler.py     APScheduler wiring, schedule/unschedule tasks, timeout & retry jobs, catch-up
    push.py          VAPID key load/generate, send_ring_push
    routes/
      settings.py  tasks.py  calls.py  chat.py  push.py  ws.py
  tests/
    conftest.py  test_settings.py  test_tasks.py  test_llm.py  test_agent.py
    test_calls.py  test_scheduler.py  test_push.py
frontend/
  (Vite React TS scaffold)
  public/sw.js
  src/
    api.ts  events.ts  voice.ts  ringtone.ts
    App.tsx  CallContext.tsx
    components/IncomingCall.tsx  components/EnableCalls.tsx
    pages/Tasks.tsx  pages/Chat.tsx  pages/Calls.tsx  pages/Settings.tsx  pages/CallScreen.tsx
start.ps1  dev.ps1  README.md  .gitignore
```

---

### Task 1: Backend skeleton, data model, settings & tasks API

**Files:**
- Create: `.gitignore`, `backend/requirements.txt`, `backend/app/{__init__,main,db,models,settings_repo}.py`, `backend/app/routes/{__init__,settings,tasks}.py`
- Test: `backend/tests/conftest.py`, `backend/tests/test_settings.py`, `backend/tests/test_tasks.py`

**Interfaces:**
- Produces:
  - `models.Settings` (single row id=1): `provider="openai", base_url="", model="", api_key="", agent_name="Nova", persona="You are a warm, upbeat personal assistant. Keep spoken replies short (1-3 sentences).", user_name="", timezone="UTC", voice_name="", voice_rate=1.0`
  - `models.Task`: `id, title, instruction, repeat: Literal["once","daily","weekdays","weekly"], time: str "HH:MM", date: str|None "YYYY-MM-DD" (once only), days: str (comma list of 0-6, Mon=0; weekly only), enabled: bool=True, last_fired_at: datetime|None, created_at`
  - `models.Call`: `id, task_id|None, retry_of|None, status: Literal["ringing","active","ended","missed","declined"], missed_reason: str|None ("no_answer"|"app_off"), created_at, answered_at|None, ended_at|None`
  - `models.Message`: `id, call_id|None (None = chat), role: Literal["user","assistant"], content, created_at`
  - `models.PushSubscription`: `id, endpoint (unique), p256dh, auth`
  - `settings_repo.get_settings(session) -> Settings`, `update_settings(session, patch: dict) -> Settings` (ignores `api_key` when empty or equal to the masked value), `mask_key(key: str) -> str` ("" → "", else `"••••" + last 4`)
  - `db.get_session()` FastAPI dependency; `db.init_db(url: str)`; tests use `sqlite://` in-memory with `StaticPool`.
  - Routes: `GET/PUT /api/settings` (key masked), `GET/POST /api/tasks`, `PUT/DELETE /api/tasks/{id}`
  - Hook for Task 5: tasks routes call `scheduler.on_task_saved(task)` / `scheduler.on_task_deleted(task_id)`; in this task create `scheduler.py` with those two as no-ops.

- [ ] **Step 1:** `git init` in the project root; add `.gitignore` (`.venv/`, `__pycache__/`, `*.db`, `node_modules/`, `frontend/dist/`, `backend/vapid*.pem`). Create venv and install requirements: `fastapi uvicorn[standard] sqlmodel apscheduler==3.10.4 httpx pywebpush tzdata pytest respx pytest-asyncio`.
- [ ] **Step 2: Write failing tests**
  - `test_settings.py::test_get_masks_key`: PUT `{"api_key":"sk-abcdef1234"}` → GET returns `api_key == "••••1234"`.
  - `test_settings.py::test_empty_or_masked_key_keeps_existing`: after setting a key, PUT `{"api_key":""}` and PUT `{"api_key":"••••1234","model":"x"}` → stored key still `sk-abcdef1234`, model `x`.
  - `test_tasks.py::test_create_daily`: POST `{"title":"Gym","instruction":"Push me","repeat":"daily","time":"18:00"}` → 201, GET lists it.
  - `test_tasks.py::test_invalid_schedules` (parametrized) → 422 for: `time="25:00"`; `repeat="weekly", days=""`; `repeat="once"` with date+time in the past (in settings.timezone); `repeat="once"` without date.
  - `test_tasks.py::test_update_and_delete` → PUT changes title, DELETE → 204 then 404 on PUT.
- [ ] **Step 3:** Run `backend\.venv\Scripts\pytest backend\tests -q` → FAIL (imports missing).
- [ ] **Step 4:** Implement the files above. Task validation lives in a Pydantic `TaskIn` schema with a `model_validator`. `main.py` creates the app via `create_app(db_url="sqlite:///agentcall.db")` so tests can pass an in-memory URL.
- [ ] **Step 5:** Run tests → PASS.
- [ ] **Step 6:** Commit `feat: backend skeleton, settings and tasks API`.

---

### Task 2: LLM adapters (any provider)

**Files:**
- Create: `backend/app/llm.py`, route addition in `backend/app/routes/settings.py`
- Test: `backend/tests/test_llm.py`

**Interfaces:**
- Consumes: `Settings`.
- Produces:
  - `class LLMError(Exception)`
  - `class LLMClient(Protocol): async def complete(self, system: str, messages: list[dict[str, str]]) -> str` (messages are `{"role","content"}`)
  - `OpenAICompatClient(base_url: str, api_key: str, model: str)` → `POST {base_url}/chat/completions`, system message prepended, returns `choices[0].message.content`.
  - `AnthropicClient(api_key: str, model: str, base_url="https://api.anthropic.com")` → `POST /v1/messages`, headers `x-api-key`, `anthropic-version: 2023-06-01`, `max_tokens=1024`, `system` top-level; returns concatenated text blocks.
  - `PROVIDER_PRESETS: dict[str, dict]` with `base_url` per provider: openai `https://api.openai.com/v1`, gemini `https://generativelanguage.googleapis.com/v1beta/openai`, groq `https://api.groq.com/openai/v1`, openrouter `https://openrouter.ai/api/v1`, ollama `http://localhost:11434/v1`, anthropic `https://api.anthropic.com`, custom `""`. Plus `suggested_models: list[str]` (free text in UI).
  - `client_from_settings(s: Settings) -> LLMClient` — uses `s.base_url` if set else preset; raises `LLMError("No model configured")` if `model` empty; API key optional (Ollama).
  - Route `POST /api/settings/test` → `{"ok": true, "reply": str}` or `{"ok": false, "error": str}` (sends one user message "Say hi in five words.").
  - `GET /api/providers` → presets.
- Timeouts: httpx 60 s. Non-2xx, timeouts and connection errors → `LLMError` with a short message including status code.

- [ ] **Step 1: Write failing tests** (respx):
  - `test_openai_compat_request_shape`: asserts URL, `Authorization: Bearer k`, body `messages[0]=={"role":"system",...}`, returns parsed content.
  - `test_anthropic_request_shape`: asserts headers, top-level `system`, returns text.
  - `test_http_error_raises_llmerror`: 401 → `LLMError` containing `"401"`.
  - `test_connection_error_raises_llmerror`.
  - `test_client_from_settings_picks_preset`: provider `groq` with blank base_url → groq URL; `anthropic` → `AnthropicClient`; empty model → `LLMError`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: provider-agnostic LLM adapters`.

---

### Task 3: Agent brain and chat API

**Files:**
- Create: `backend/app/agent.py`, `backend/app/routes/chat.py`
- Test: `backend/tests/test_agent.py`

**Interfaces:**
- Consumes: `client_from_settings`, `LLMError`, `Message`, `Settings`, `Task`.
- Produces:
  - `build_system_prompt(s: Settings, now: datetime, task: Task | None) -> str` — includes agent name, persona, user name (if set), current local date/time/weekday in `s.timezone`, and for task calls: `"You are calling the user for the scheduled task '{title}'. Instruction: {instruction}"`. Always ends with "Your replies are spoken aloud: no markdown, no lists, no emojis."
  - `history_for(session, call_id: int | None) -> list[dict]` — last 30 messages overall excluding the current call, then all messages of the current call (or nothing extra for chat), chronological.
  - `async agent_reply(session, user_text: str, call_id: int | None, client: LLMClient | None = None) -> str` — stores user message, calls LLM, stores assistant message, returns reply. On `LLMError`: user message stays, nothing stored for assistant, error re-raised.
  - `async agent_opening(session, call: Call, client=None) -> str` — sends hidden nudge as the last user turn (not stored): task call `"(The call just connected. Open the conversation according to your task.)"`, user-initiated `"(The user just called you. Greet them briefly.)"`; stores and returns assistant opening.
  - Routes: `GET /api/chat` (chat messages, `call_id IS NULL`, last 100), `POST /api/chat {"text"}` → `{"reply"}`; `LLMError` → 502 `{"error": str}`.
- Tests inject a `FakeClient` recording `(system, messages)` and returning a fixed string.

- [ ] **Step 1: Write failing tests:**
  - `test_system_prompt_has_task_and_time`: contains title, instruction, agent name, and the weekday for a fixed `now` in `Asia/Karachi`.
  - `test_history_limit_30`: 40 stored messages → `history_for(None)` returns 30, newest last.
  - `test_reply_stores_both_messages`.
  - `test_opening_nudge_not_stored`: after `agent_opening`, only one assistant message stored for that call; fake received the nudge.
  - `test_chat_route_llm_error_returns_502` (fake raises `LLMError("boom")`) → 502 `{"error":"boom"}` and user message persisted.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (route gets client via a dependency `get_llm_client` so tests override it). **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: agent prompt, memory and chat API`.

---

### Task 4: Call state machine, WebSocket hub, calls API

**Files:**
- Create: `backend/app/calls.py`, `backend/app/hub.py`, `backend/app/routes/calls.py`, `backend/app/routes/ws.py`
- Test: `backend/tests/test_calls.py`

**Interfaces:**
- Consumes: `agent_opening`, `agent_reply`, `Call`, `Message`.
- Produces:
  - `hub.Hub` with `async connect(ws)`, `disconnect(ws)`, `async broadcast(event: dict)`; module singleton `hub`. Events: `{"type":"ring","call":CallOut}`, `{"type":"taken","call_id"}`, `{"type":"missed","call_id"}`, `{"type":"ended","call_id"}`.
  - `class CallConflict(Exception)`
  - `calls.start_ringing(session, task_id: int | None, retry_of: int | None, now) -> Call`
  - `calls.accept(session, call_id, now) -> Call` — only from `ringing`; atomic `UPDATE ... WHERE status='ringing'`; else `CallConflict`.
  - `calls.decline(session, call_id, now) -> Call` (ringing → declined; no retry).
  - `calls.timeout(session, call_id, now) -> Call | None` — if still ringing → `missed`, `missed_reason="no_answer"`, returns call; else None.
  - `calls.hang_up(session, call_id, now) -> Call` (active → ended).
  - `calls.start_user_call(session, now) -> Call` (created directly `active`, no task).
  - Routes: `POST /api/calls` (user-initiated: start + opening → `{"call","opening"}`), `POST /api/calls/{id}/accept` → `{"call","opening"}` and broadcasts `taken`; 409 `{"error":"not_ringing","status":...}` on conflict; `POST /api/calls/{id}/decline`, `POST /api/calls/{id}/message {"text"}` → `{"reply"}` (409 if not active, 502 on LLMError), `POST /api/calls/{id}/hangup`, `GET /api/calls` (newest first, with task title), `GET /api/calls/{id}` (with messages). `WS /ws` keeps a connection registered in the hub.
  - Hook for Task 5: after `start_ringing`, `scheduler.schedule_timeout(call_id)` (no-op stub added here).

- [ ] **Step 1: Write failing tests:**
  - `test_accept_once_only`: second accept raises `CallConflict`.
  - `test_accept_after_timeout_conflicts`: timeout then accept → `CallConflict`; route returns 409 with `status:"missed"`.
  - `test_timeout_ignores_answered_call`: accept then timeout → returns None, status stays `active`.
  - `test_message_requires_active`: message on ended call → 409.
  - `test_accept_broadcasts_taken`: hub replaced with a recorder; accept route → `{"type":"taken","call_id":id}` emitted.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: call state machine, websocket hub and calls API`.

---

### Task 5: Scheduler — recurrence, ringing, timeout, retry, catch-up

**Files:**
- Modify: `backend/app/scheduler.py` (replace stubs), `backend/app/main.py` (lifespan start/stop)
- Test: `backend/tests/test_scheduler.py`

**Interfaces:**
- Consumes: `calls.start_ringing`, `calls.timeout`, `hub.broadcast`, `push.send_ring_push` (Task 6; call through a module attribute so it can be stubbed; until Task 6 exists, a no-op).
- Produces:
  - `trigger_for(task: Task, tz: str) -> BaseTrigger` — once → `DateTrigger`; daily → `CronTrigger(hour, minute)`; weekdays → `day_of_week="mon-fri"`; weekly → `day_of_week` from `days`. All with `timezone=tz`.
  - `next_due_after(task, tz, after: datetime) -> datetime | None` via `trigger.get_next_fire_time(None, after)`.
  - `async fire_task(task_id: int, retry_of: int | None = None)` — skips disabled/deleted tasks; sets `last_fired_at`; `start_ringing`; broadcast `ring`; send push; schedule timeout job (+45 s, id `timeout-{call_id}`).
  - `async on_timeout(call_id)` — `calls.timeout`; if missed: broadcast `missed`; if `retry_of is None` and the call has a task, schedule `fire_task(task_id, retry_of=call_id)` at +5 min (id `retry-{call_id}`).
  - `on_task_saved(task)` — replace job `task-{id}` (remove if disabled or once-in-past); `on_task_deleted(task_id)` — remove `task-{id}` and any `retry-*` for it.
  - `async catch_up(now)` — for each enabled task: `due = next_due_after(task, tz, last_fired_at or created_at)`; while `due <= now` keep the latest such `due`; if latest exists: within 15 min → `fire_task`; else create a `missed` call with `missed_reason="app_off"` and set `last_fired_at=due`.
  - `reschedule_all()` — called at startup and when `settings.timezone` changes (settings route calls it).
  - The scheduler is an `AsyncIOScheduler` created in lifespan; tests use a scheduler that is not started and inspect `get_jobs()`, calling `fire_task`/`on_timeout` directly.

- [ ] **Step 1: Write failing tests:**
  - `test_weekly_trigger_days`: weekly `days="0,2"` 09:00 in `Asia/Karachi` → next fire after a given Tuesday is Wednesday 09:00 local.
  - `test_fire_creates_ringing_call_and_timeout_job`.
  - `test_timeout_schedules_single_retry`: on_timeout of original → `retry-{id}` job; firing retry then on_timeout of the retry → no further retry job.
  - `test_deleted_task_never_rings`: on_task_deleted then `fire_task` → no call created; job gone.
  - `test_edit_reschedules`: save with 08:00 then 09:30 → job `task-{id}` next run 09:30.
  - `test_catch_up_rings_recent_and_logs_old`: one task due 10 min ago → ringing call; another due 2 h ago → missed call with `missed_reason=="app_off"`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: scheduler with retries and startup catch-up`.

---

### Task 6: Web push

**Files:**
- Create: `backend/app/push.py`, `backend/app/routes/push.py`
- Test: `backend/tests/test_push.py`

**Interfaces:**
- Produces:
  - `load_or_create_vapid(dir: Path) -> tuple[private_pem_path, public_key_b64url]` — generates once into `backend/vapid_private.pem` (+ public key file).
  - `send_ring_push(session, call: Call, task_title: str | None)` — payload JSON `{"call_id", "title": f"{agent_name} is calling", "body": task_title or "Incoming call"}`, `ttl=60`; on `WebPushException` with 404/410 delete that subscription; other errors are logged, never raised.
  - Routes: `GET /api/push/key` → `{"key"}`, `POST /api/push/subscribe` (upsert by endpoint), `POST /api/push/test`.
- VAPID claim `sub`: `"mailto:admin@localhost"`.

- [ ] **Step 1: Failing tests** (monkeypatch `pywebpush.webpush`): `test_sends_to_all_subscriptions`, `test_gone_subscription_removed` (410), `test_other_errors_swallowed`, `test_vapid_generated_once` (tmp dir, two calls → same public key).
- [ ] **Step 2:** FAIL. **Step 3:** Implement; wire into `scheduler.fire_task`. **Step 4:** PASS (whole suite).
- [ ] **Step 5:** Commit `feat: web push for incoming calls`.

---

### Task 7: Frontend shell — API client, events, Settings & Tasks pages

**Files:**
- Create: `frontend/` via `npm create vite@latest frontend -- --template react-ts`; `src/api.ts`, `src/events.ts`, `src/App.tsx`, `src/pages/Settings.tsx`, `src/pages/Tasks.tsx`, `src/components/EnableCalls.tsx`, `public/sw.js`
- Modify: `frontend/vite.config.ts` (proxy `/api` and `/ws` → `http://127.0.0.1:8000`)

**Interfaces:**
- Produces:
  - `api.ts`: typed wrappers for every route in Tasks 1–6 (`getSettings, saveSettings, testLLM, getProviders, listTasks, createTask, updateTask, deleteTask, listCalls, getCall, startCall, acceptCall, declineCall, sendCallMessage, hangUp, getChat, sendChat, getPushKey, subscribePush`). Non-2xx throws `ApiError {status, body}`.
  - `events.ts`: `connectEvents(onEvent: (e: CallEvent) => void): () => void` — WebSocket to `/ws`, auto-reconnect with 2 s backoff.
  - `EnableCalls`: one-time banner/button that (1) requests notification + mic permission, (2) registers `sw.js` and subscribes with the VAPID key, (3) unlocks audio (plays a silent sound), (4) saves `Intl.DateTimeFormat().resolvedOptions().timeZone` to settings. Remembers completion in `localStorage` (try/catch).
  - `sw.js`: `push` → `showNotification(title, {body, tag:"call-"+call_id, requireInteraction:true, data:{call_id}})`; `notificationclick` → focus an existing client and `postMessage({type:"open-call", call_id})`, else `clients.openWindow("/call/"+call_id)`.
  - Router: `/` Tasks, `/chat`, `/calls`, `/calls/:id`, `/settings`, `/call/:id`. Bottom nav (phone-like), dark theme by default.
  - Settings page: provider select (fills base URL placeholder + model suggestions from `/api/providers`), base URL, model, API key (password field showing masked value), agent name, persona, your name, voice (from `speechSynthesis.getVoices()`), speed slider 0.7–1.5, "Test connection" button showing reply or error.
  - Tasks page: list (title, schedule summary like "Weekdays 07:00", enabled toggle), create/edit form (repeat selector; date for once; day chips for weekly), delete with confirm. Shows backend 422 messages inline.

- [ ] **Step 1:** Scaffold, add `react-router-dom`, configure proxy.
- [ ] **Step 2:** Implement files.
- [ ] **Step 3:** Verify: `npm run build` exits 0; run backend + `npm run dev`, open in the browser pane: save settings (key shows masked after reload), Test connection shows an error with a bogus key, create/edit/delete a daily and a weekly task, invalid weekly-with-no-days shows the error.
- [ ] **Step 4:** Commit `feat: frontend shell, settings and tasks`.

---

### Task 8: Voice, incoming call, call screen, chat, call history

**Files:**
- Create: `src/voice.ts`, `src/ringtone.ts`, `src/CallContext.tsx`, `src/components/IncomingCall.tsx`, `src/pages/CallScreen.tsx`, `src/pages/Chat.tsx`, `src/pages/Calls.tsx`

**Interfaces:**
- Consumes: `api.ts`, `events.ts`.
- Produces:
  - `voice.ts`:
    ```ts
    export interface VoiceEngine {
      canListen: boolean; canSpeak: boolean;
      listen(onInterim: (text: string) => void): Promise<string>; // resolves final text ("" on silence/no-speech)
      speak(text: string, opts?: { voiceName?: string; rate?: number }): Promise<void>;
      stop(): void;
    }
    export const browserVoice: VoiceEngine;
    ```
    `listen` uses `SpeechRecognition`/`webkitSpeechRecognition`, `interimResults=true`, `continuous=false`, `lang=navigator.language`; rejects with `"mic-denied"` on `not-allowed`.
  - `ringtone.ts`: `startRingtone(): void`, `stopRingtone(): void` — Web Audio two-tone ring (440+480 Hz, 2 s on / 4 s off), loops until stopped.
  - `CallContext`: holds `incoming: Call | null`; on `ring` event sets it and starts ringtone; on `taken`/`missed` for that id clears it and stops ringtone; listens for service-worker `open-call` messages and navigates to `/call/:id`.
  - `IncomingCall` overlay: agent name, task title, pulsing avatar, Accept (green) / Decline (red). Accept → `acceptCall` → navigate `/call/:id` passing `opening`; 409 → toast "Missed" or "Answered elsewhere".
  - `CallScreen` (`/call/:id`): if call is `ringing` (opened from notification) shows Accept/Decline first. Loop: speak opening → listen (show interim text) → if text non-empty `sendCallMessage` → speak reply → repeat. Empty result → listen again (after 2 empty in a row, show "Tap to talk" button instead of auto-listening). Controls: Mute (pause listening), Hang up (`hangUp`, stop voice, go to `/calls/:id`). Transcript list below. On 502 → speak + show "Sorry, I couldn't reach the model." and keep the call open. If `!canListen` or mic denied → text input box in place of listening, plus banner "Voice needs Chrome or Edge / mic permission".
  - `Chat` page: message list + input; "Call agent" button → `startCall` → `/call/:id`.
  - `Calls` page: list with status icon (answered / missed / missed (app was off) / declined), task title, time; `/calls/:id` shows the transcript.

- [ ] **Step 1:** Implement.
- [ ] **Step 2:** Verify in the browser pane with a real LLM key from the user (or Ollama): create a `once` task 1–2 min ahead → overlay rings in the open tab → Accept → agent speaks opening → reply by voice → hang up → transcript in Calls. Let another one ring out → marked missed, retry rings 5 min later. Close the tab, let a task fire → notification appears → clicking opens the ringing call. Chat page replies; "Call agent" works. `npm run build` exits 0.
- [ ] **Step 3:** Commit `feat: voice calls, incoming call UI, chat and history`.

---

### Task 9: Run scripts and README

**Files:**
- Create: `start.ps1`, `dev.ps1`, `README.md`
- Modify: `backend/app/main.py` (serve `frontend/dist` at `/` with SPA fallback to `index.html` when it exists)

- [ ] **Step 1:** `start.ps1`: create venv + install if missing, `npm ci` + `npm run build` in `frontend` if `dist` missing or older than `src`, then `uvicorn app.main:app --host 127.0.0.1 --port 8000` from `backend`, and open `http://localhost:8000`. `dev.ps1`: runs uvicorn `--reload` and `npm run dev` in two windows.
- [ ] **Step 2:** README: what it is, requirements (Python 3.11+, Node 20+, Chrome/Edge), `.\start.ps1`, first-run steps (Settings → provider/key → Enable calls), limits (PC awake + browser running), per-provider notes (Ollama needs no key).
- [ ] **Step 3:** Verify: from a fresh clone state run `.\start.ps1`; app loads at `http://localhost:8000`, deep link `/calls` reloads without 404, full backend suite passes.
- [ ] **Step 4:** Commit `chore: start scripts and README`.
