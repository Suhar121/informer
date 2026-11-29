import { useEffect, useState } from "react";
import { api, errorText, type Language, type Provider, type Settings as S } from "../api";
import { registerPush } from "../components/EnableCalls";
import { useCalls } from "../CallContext";
import { browserVoice, speakOptsFor } from "../voice";

// Sample lines for "Preview voice" (no model call, nothing saved to chat).
const GREETINGS: Record<string, (n: string) => string> = {
  en: (n) => `Hi, this is ${n}. How can I help you today?`,
  hi: (n) => `नमस्ते, मैं ${n} हूँ। आज मैं आपकी क्या मदद कर सकती हूँ?`,
  ur: (n) => `السلام علیکم، میں ${n} ہوں۔ میں آپ کی کیا مدد کر سکتی ہوں؟`,
  bn: (n) => `নমস্কার, আমি ${n}। আমি কীভাবে সাহায্য করতে পারি?`,
  pa: (n) => `ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਮੈਂ ${n} ਹਾਂ।`,
  mr: (n) => `नमस्कार, मी ${n} आहे.`,
  gu: (n) => `નમસ્તે, હું ${n} છું.`,
  ta: (n) => `வணக்கம், நான் ${n}.`,
  te: (n) => `నమస్కారం, నేను ${n}.`,
  kn: (n) => `ನಮಸ್ಕಾರ, ನಾನು ${n}.`,
  ml: (n) => `നമസ്കാരം, ഞാൻ ${n} ആണ്.`,
  ar: (n) => `مرحباً، أنا ${n}. كيف يمكنني مساعدتك؟`,
  es: (n) => `Hola, soy ${n}. ¿En qué puedo ayudarte hoy?`,
  fr: (n) => `Bonjour, je suis ${n}. Comment puis-je vous aider ?`,
  de: (n) => `Hallo, ich bin ${n}. Wie kann ich helfen?`,
  it: (n) => `Ciao, sono ${n}. Come posso aiutarti?`,
  pt: (n) => `Olá, eu sou ${n}. Como posso ajudar?`,
  nl: (n) => `Hallo, ik ben ${n}. Waarmee kan ik helpen?`,
  ru: (n) => `Привет, я ${n}. Чем могу помочь?`,
  tr: (n) => `Merhaba, ben ${n}. Size nasıl yardımcı olabilirim?`,
  pl: (n) => `Cześć, jestem ${n}. Jak mogę pomóc?`,
  id: (n) => `Halo, saya ${n}. Ada yang bisa saya bantu?`,
  ja: (n) => `こんにちは、${n}です。何かお手伝いできますか？`,
  ko: (n) => `안녕하세요, ${n}입니다. 무엇을 도와드릴까요?`,
  zh: (n) => `你好，我是${n}。有什么可以帮你的吗？`,
};

function voiceLabel(v: string): string {
  const m = v.match(/^aura(?:-2)?-(.+)-([a-z]{2})$/);
  return m ? m[1].charAt(0).toUpperCase() + m[1].slice(1) : v;
}

export default function Settings() {
  const [s, setS] = useState<S | null>(null);
  const [providers, setProviders] = useState<Record<string, Provider>>({});
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [dgVoices, setDgVoices] = useState<string[] | null>(null);
  const [languages, setLanguages] = useState<Language[]>([]);
  const lang = s?.language;

  // Deepgram voices depend on the language.
  useEffect(() => {
    if (!lang) return;
    setDgVoices(null);
    api.getTtsVoices(lang).then((v) => setDgVoices(v.deepgram)).catch(() => setDgVoices([]));
  }, [lang]);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const { refreshSettings } = useCalls();

  useEffect(() => {
    api.getSettings().then(setS).catch((e) => setError(errorText(e)));
    api.getProviders().then(setProviders).catch(() => {});
    api.getLanguages().then(setLanguages).catch(() => {});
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
  const langBase = s.language.split("-")[0].toLowerCase();
  const langVoices = voices.filter((v) => v.lang.toLowerCase().split(/[-_]/)[0] === langBase);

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
    const greet = GREETINGS[s.language.split("-")[0]] ?? GREETINGS.en;
    browserVoice.speak(greet(s.agent_name), speakOptsFor(s));
  };

  return (
    <div className="page">
      <div className="page-head">
        <h1>Settings</h1>
        <button className="btn primary sm" onClick={save}>Save</button>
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
          <span>API key {s.provider === "ollama" && <span className="hint">· not needed for Ollama</span>}</span>
          <input type="password" autoComplete="off" value={s.api_key} placeholder="Paste your key"
            onFocus={(e) => e.target.value.startsWith("••••") && set("api_key", "")}
            onChange={(e) => set("api_key", e.target.value)} />
        </label>
        <label className="field">
          <span>Base URL <span className="hint">· optional</span></span>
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

      <h2>Language</h2>
      <div className="card">
        <label className="field" style={{ marginBottom: 6 }}>
          <span>Conversation language</span>
          <select value={s.language} onChange={(e) => { setS({ ...s, language: e.target.value, voice_name: "" }); setSaved(""); }}>
            {languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
        </label>
        <p className="muted small" style={{ margin: 0 }}>The agent listens, replies and speaks in this language.</p>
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
                {!dgVoices?.includes(s.deepgram_voice) && <option value={s.deepgram_voice}>{s.deepgram_voice}</option>}
                {dgVoices?.map((v) => <option key={v} value={v}>{voiceLabel(v)}</option>)}
              </select>
            </label>
            {dgVoices && dgVoices.length === 0 ? (
              <p className="warn" style={{ marginTop: -6 }}>Deepgram has no voices for this language yet, so the browser voice will be used.</p>
            ) : (
              <p className="muted small" style={{ marginTop: -6 }}>If Deepgram can't be reached, the agent falls back to the browser voice.</p>
            )}
          </>
        ) : (
          <label className="field">
            <span>Voice</span>
            <select value={s.voice_name} onChange={(e) => set("voice_name", e.target.value)}>
              <option value="">Browser default</option>
              {langVoices.map((v) => <option key={v.name} value={v.name}>{v.name} ({v.lang})</option>)}
            </select>
            {langVoices.length === 0 && <span className="warn">This browser has no {languages.find((l) => l.code === s.language)?.name} voice installed; it will use its default voice.</span>}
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
