import { useEffect, useState } from "react";
import { api, errorText, type Provider, type Settings as S } from "../api";
import { registerPush } from "../components/EnableCalls";
import { useCalls } from "../CallContext";
import { browserVoice } from "../voice";

export default function Settings() {
  const [s, setS] = useState<S | null>(null);
  const [providers, setProviders] = useState<Record<string, Provider>>({});
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [dgVoices, setDgVoices] = useState<string[]>([]);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const { refreshSettings } = useCalls();

  useEffect(() => {
    api.getSettings().then(setS).catch((e) => setError(errorText(e)));
    api.getProviders().then(setProviders).catch(() => {});
    api.getTtsVoices().then((v) => setDgVoices(v.deepgram)).catch(() => {});
    const load = () => setVoices(window.speechSynthesis?.getVoices() ?? []);
    load();
    window.speechSynthesis?.addEventListener?.("voiceschanged", load);
    return () => window.speechSynthesis?.removeEventListener?.("voiceschanged", load);
  }, []);

  if (!s) return <div className="page">{error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}</div>;

  const set = <K extends keyof S>(k: K, v: S[K]) => {
    setS({ ...s, [k]: v });
    setSaved("");
  };
  const preset = providers[s.provider];

  const save = async () => {
    setError("");
    try {
      const next = await api.saveSettings(s);
      setS(next);
      refreshSettings(); // so calls pick up the new voice/engine right away
      setSaved("Saved");
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    }
  };

  const runTest = async () => {
    setTesting(true);
    setTest(null);
    if (await save()) {
      try {
        const r = await api.testLLM();
        setTest(r.ok ? { ok: true, text: `Connected. Reply: “${r.reply}”` } : { ok: false, text: r.error ?? "Failed" });
      } catch (e) {
        setTest({ ok: false, text: errorText(e) });
      }
    }
    setTesting(false);
  };

  const preview = async () => {
    if (s.voice_engine === "deepgram" && !(await save())) return; // the backend needs the saved key/voice
    browserVoice.speak(`Hi${s.user_name ? " " + s.user_name : ""}, this is ${s.agent_name}.`, {
      voiceName: s.voice_name || undefined, rate: s.voice_rate, engine: s.voice_engine,
    });
  };

  return (
    <div className="page">
      <div className="page-head">
        <h1>Settings</h1>
        <button className="btn primary" onClick={save}>Save</button>
      </div>
      {error && <p className="error">{error}</p>}
      {saved && <p className="ok">{saved}</p>}

      <h2>Model</h2>
      <div className="card">
        <label className="field">
          <span>Provider</span>
          <select value={s.provider} onChange={(e) => set("provider", e.target.value)}>
            {Object.entries(providers).map(([id, p]) => (
              <option key={id} value={id}>{p.label}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Model</span>
          <input type="text" list="model-suggestions" value={s.model} placeholder={preset?.suggested_models[0] ?? "model name"}
            onChange={(e) => set("model", e.target.value)} />
          <datalist id="model-suggestions">
            {preset?.suggested_models.map((m) => <option key={m} value={m} />)}
          </datalist>
        </label>
        <label className="field">
          <span>API key {s.provider === "ollama" && <em className="muted">(not needed for Ollama)</em>}</span>
          <input type="password" autoComplete="off" value={s.api_key} placeholder="Paste your key"
            onFocus={(e) => e.target.value.startsWith("••••") && set("api_key", "")}
            onChange={(e) => set("api_key", e.target.value)} />
        </label>
        <label className="field">
          <span>Base URL <em className="muted">(optional override)</em></span>
          <input type="text" value={s.base_url} placeholder={preset?.base_url || "https://…/v1"}
            onChange={(e) => set("base_url", e.target.value)} />
        </label>
        <div className="row">
          <button className="btn" onClick={runTest} disabled={testing}>{testing ? "Testing…" : "Test connection"}</button>
          {test && <span className={test.ok ? "ok" : "error"} style={{ margin: 0 }}>{test.text}</span>}
        </div>
      </div>

      <h2>Agent</h2>
      <div className="card">
        <div className="two">
          <label className="field">
            <span>Agent name</span>
            <input type="text" value={s.agent_name} onChange={(e) => set("agent_name", e.target.value)} />
          </label>
          <label className="field">
            <span>Your name</span>
            <input type="text" value={s.user_name} onChange={(e) => set("user_name", e.target.value)} />
          </label>
        </div>
        <label className="field">
          <span>Personality</span>
          <textarea value={s.persona} onChange={(e) => set("persona", e.target.value)} />
        </label>
      </div>

      <h2>Voice</h2>
      <div className="card">
        <label className="field">
          <span>Voice engine</span>
          <div className="chips">
            <button type="button" className={`chip ${s.voice_engine === "browser" ? "on" : ""}`} onClick={() => set("voice_engine", "browser")}>Browser (free)</button>
            <button type="button" className={`chip ${s.voice_engine === "deepgram" ? "on" : ""}`} onClick={() => set("voice_engine", "deepgram")}>Deepgram</button>
          </div>
        </label>
        {s.voice_engine === "deepgram" ? (
          <>
            <label className="field">
              <span>Deepgram API key</span>
              <input type="password" autoComplete="off" value={s.deepgram_api_key} placeholder="Paste your Deepgram key"
                onFocus={(e) => e.target.value.startsWith("••••") && set("deepgram_api_key", "")}
                onChange={(e) => set("deepgram_api_key", e.target.value)} />
            </label>
            <label className="field">
              <span>Deepgram voice</span>
              <select value={s.deepgram_voice} onChange={(e) => set("deepgram_voice", e.target.value)}>
                {dgVoices.map((v) => <option key={v} value={v}>{v.replace(/^aura-2-|-en$/g, "").replace(/^./, (c) => c.toUpperCase())}</option>)}
              </select>
            </label>
            <p className="muted small" style={{ marginTop: -6 }}>If Deepgram can't be reached, the agent falls back to the browser voice.</p>
          </>
        ) : (
          <label className="field">
            <span>Voice</span>
            <select value={s.voice_name} onChange={(e) => set("voice_name", e.target.value)}>
              <option value="">Browser default</option>
              {voices.map((v) => <option key={v.name} value={v.name}>{v.name} ({v.lang})</option>)}
            </select>
          </label>
        )}
        <label className="field">
          <span>Speed: {s.voice_rate.toFixed(2)}×</span>
          <input type="range" min={0.7} max={1.5} step={0.05} value={s.voice_rate}
            onChange={(e) => set("voice_rate", Number(e.target.value))} />
        </label>
        <button className="btn" onClick={preview}>Preview voice</button>
      </div>

      <h2>Calls</h2>
      <div className="card">
        <p className="muted small" style={{ marginTop: 0 }}>
          Timezone: {s.timezone}. Calls ring while this PC is awake and Chrome or Edge is running.
        </p>
        <div className="row">
          <button className="btn" onClick={async () => {
            try {
              const err = await registerPush();
              if (err) return setError(err);
              await api.testPush();
              setSaved("Test notification sent");
            } catch (e) {
              setError(errorText(e));
            }
          }}>Send test notification</button>
          <button className="btn ghost" onClick={async () => {
            const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
            setS(await api.saveSettings({ timezone: tz }));
          }}>Use this device's timezone</button>
        </div>
      </div>
    </div>
  );
}
