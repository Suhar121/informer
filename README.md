# Agent Call

Schedule tasks for an AI agent, and at the scheduled time it **calls you** in the
browser: the app rings, you pick up and talk by voice. You can also chat or call the
agent any time. Works with any LLM: OpenAI, Claude, Gemini, Groq, OpenRouter, local
Ollama, or any OpenAI-compatible endpoint.

## Requirements

- Windows with Python 3.11+ and Node.js 20+
- Chrome or Edge (voice input uses the browser's built-in speech recognition)

## Run it

```powershell
.\start.ps1
```

The first run installs everything and builds the app, then opens http://localhost:8000.

1. Open **Settings**, pick a provider, a model and paste your API key (Ollama needs no
   key). Press **Test connection**.
   - **NVIDIA:** pick *NVIDIA NIM*, paste your `nvapi-…` key, model e.g. `meta/llama-3.3-70b-instruct`.
   - **Better voice (optional):** under *Voice*, choose **Deepgram**, paste your Deepgram key, pick a
     voice and press **Preview voice**. If Deepgram fails mid-call the agent falls back to the browser voice.
   - **Language:** under *Language*, pick one of 29 languages (Hindi, Urdu, Tamil, Spanish, Arabic,
     Japanese…). The agent listens, replies and speaks in it. Deepgram has voices for English, Spanish,
     German, French and Japanese; for other languages the browser's voice is used automatically.
2. Click **Enable calls** on the banner and allow notifications and the microphone.
3. On **Tasks**, add a task a couple of minutes ahead, and wait for the call.

## How calls behave

- The call rings in every open tab. The first tab to answer takes the call.
- If you don't answer within 45 seconds, it's marked missed and rings once more 5 minutes later.
- If the app was off when a call was due: calls from the last 15 minutes ring when it
  starts; older ones show up in **Calls** as "Missed (app was off)".
- With the tab closed you get a notification; clicking it opens the ringing call.
- Without a microphone (or in Firefox) the call switches to typing.

**Limits (v1):** calls only come through while this PC is awake and Chrome/Edge is running.

**Network access:** the server listens on `0.0.0.0:8000`, so other devices on your network can open
`http://<this-PC's-IP>:8000`. There is **no login**: anyone on the same network can read your tasks
and transcripts and chat using your LLM key. Use it only on a network you trust (not public Wi-Fi).
Browsers only allow the microphone, notifications and the service worker on `localhost` or HTTPS,
so on other devices you get chat and tasks but not voice calls until HTTPS is set up.

## Development

```powershell
.\dev.ps1          # backend with reload on :8000, Vite on :5173
cd backend; .\.venv\Scripts\python -m pytest
```

Set `AGENTCALL_VENV` to use a Python environment outside the project (useful when the
project path is very long, since Windows path limits can break compiled packages).

Design: `docs/specs/2026-11-29-agent-call-app-design.md` · Plan: `docs/plans/2026-11-29-agent-call-app.md`
