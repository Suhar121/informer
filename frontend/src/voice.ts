// Voice layer. Only this file knows which speech engines are used, so engines can be
// swapped without touching the call screen.

export interface SpeakOpts {
  voiceName?: string;
  rate?: number;
  /** "deepgram" fetches audio from the backend (key stays server-side); falls back to the browser voice on failure. */
  engine?: "browser" | "deepgram";
  /** BCP-47 language, e.g. "hi-IN": picks a matching browser voice. */
  lang?: string;
}

const base = (lang?: string) => (lang || "").split("-")[0].toLowerCase();

/** Speak options from saved settings. Deepgram is used only if the chosen Deepgram voice speaks the language. */
export function speakOptsFor(s: {
  voice_name?: string; voice_rate?: number; voice_engine?: string; deepgram_voice?: string; language?: string;
} | null | undefined): SpeakOpts {
  const lang = s?.language || navigator.language;
  const dgOk = s?.voice_engine === "deepgram" && !!s.deepgram_voice && s.deepgram_voice.toLowerCase().endsWith("-" + base(lang));
  return { voiceName: s?.voice_name || undefined, rate: s?.voice_rate ?? 1, engine: dgOk ? "deepgram" : "browser", lang };
}

/** Best browser voice: the named one if it speaks the language, else exact locale, else same base language. */
export function pickVoice(voiceName: string | undefined, lang: string | undefined): SpeechSynthesisVoice | undefined {
  if (!hasSynth) return undefined;
  const all = speechSynthesis.getVoices();
  const named = all.find((v) => v.name === voiceName);
  if (named && (!lang || base(named.lang) === base(lang))) return named;
  if (!lang) return named;
  return all.find((v) => v.lang.toLowerCase() === lang.toLowerCase()) ?? all.find((v) => base(v.lang) === base(lang));
}

/** Speaks a reply while it is still streaming in: each finished sentence is spoken right away. */
export interface Speaker {
  push(delta: string): void;
  /** No more text is coming; resolves when everything has been spoken (or the speaker was cancelled). */
  end(): Promise<void>;
  cancel(): void;
}

export interface VoiceEngine {
  canListen: boolean;
  canSpeak: boolean;
  /** Resolves with the final transcript ("" on silence). Rejects with Error("mic-denied"). */
  listen(onInterim: (text: string) => void, lang?: string): Promise<string>;
  speak(text: string, opts?: SpeakOpts): Promise<void>;
  createSpeaker(opts?: SpeakOpts): Speaker;
  stop(): void;
}

const hasSynth = "speechSynthesis" in window;
const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

let recognition: any = null;
let speakToken = 0; // bumping it cancels every speaker in flight
let audioEl: HTMLAudioElement | null = null;
const wakers = new Set<() => void>(); // lets stop() release speakers waiting for text

// A sentence ends at . ! ? … (plus closing quotes/brackets) followed by whitespace,
// at Hindi/Devanagari danda (। ॥) or CJK 。！？ (no space needed), or at a newline.
const SENTENCE = /^([\s\S]*?(?:[.!?…]+["'”’)\]]*(?=\s)|[।॥。！？]+))\s*/;
const LINE = /^([^\n]*)\n+/;

function speakOne(text: string, voice: SpeechSynthesisVoice | undefined, rate: number, lang?: string): Promise<void> {
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text);
    if (voice) u.voice = voice;
    if (lang) u.lang = lang;
    u.rate = rate;
    const guard = window.setTimeout(resolve, 4000 + text.length * 90); // Chrome sometimes never fires onend
    const done = () => {
      window.clearTimeout(guard);
      resolve();
    };
    u.onend = done;
    u.onerror = done;
    speechSynthesis.speak(u);
  });
}

async function fetchDeepgram(text: string): Promise<string> {
  const res = await fetch("/api/tts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error ?? `TTS failed (${res.status})`);
  return URL.createObjectURL(await res.blob());
}

function playUrl(url: string, rate: number): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const a = new Audio(url);
    audioEl = a;
    a.playbackRate = rate;
    a.onended = () => resolve();
    a.onpause = () => resolve(); // stop() pauses
    a.onerror = () => reject(new Error("audio playback failed"));
    a.play().catch(reject);
  }).finally(() => {
    audioEl = null;
    URL.revokeObjectURL(url);
  });
}

function silenceAll() {
  audioEl?.pause();
  if (hasSynth) speechSynthesis.cancel();
}

function createSpeaker(opts: SpeakOpts = {}): Speaker {
  const token = ++speakToken;
  silenceAll();
  wakers.forEach((w) => w()); // release a previous speaker so its end() resolves
  const rate = opts.rate ?? 1;
  const live = () => token === speakToken;
  const queue: { text: string; audio?: Promise<string | null> }[] = [];
  let buf = "";
  let ended = false;
  let wake: (() => void) | null = null;

  const enqueue = (raw: string) => {
    const text = raw.trim();
    if (!text) return;
    // Deepgram: start fetching now so the next sentence is ready when the current one finishes.
    const audio = opts.engine === "deepgram"
      ? fetchDeepgram(text).catch((e) => {
          console.warn("Deepgram voice failed, using the browser voice:", e);
          return null;
        })
      : undefined;
    queue.push({ text, audio });
    wake?.();
  };

  const loop = (async () => {
    const voice = pickVoice(opts.voiceName, opts.lang);
    while (live()) {
      const item = queue.shift();
      if (!item) {
        if (ended) break;
        await new Promise<void>((r) => {
          wake = r;
          wakers.add(r);
        });
        if (wake) wakers.delete(wake);
        wake = null;
        continue;
      }
      if (item.audio) {
        const url = await item.audio;
        if (!live()) {
          if (url) URL.revokeObjectURL(url);
          break;
        }
        if (url) {
          try {
            await playUrl(url, rate);
            continue;
          } catch (e) {
            console.warn("Deepgram audio failed to play, using the browser voice:", e);
          }
        }
      }
      if (hasSynth && live()) await speakOne(item.text, voice, rate, opts.lang);
    }
    // drop any prefetched audio we won't play
    queue.forEach((q) => q.audio?.then((u) => u && URL.revokeObjectURL(u)));
  })();

  return {
    push(delta) {
      buf += delta;
      let m: RegExpMatchArray | null;
      while ((m = buf.match(SENTENCE)) || (m = buf.match(LINE))) {
        enqueue(m[1]);
        buf = buf.slice(m[0].length);
      }
    },
    end() {
      enqueue(buf);
      buf = "";
      ended = true;
      wake?.();
      return loop;
    },
    cancel() {
      if (live()) speakToken++;
      silenceAll();
      wake?.();
    },
  };
}

export const browserVoice: VoiceEngine = {
  canListen: !!SR,
  canSpeak: hasSynth,

  listen(onInterim, lang) {
    return new Promise((resolve, reject) => {
      if (!SR) return reject(new Error("unsupported"));
      const r = new SR();
      recognition = r;
      r.lang = lang || navigator.language || "en-US";
      r.interimResults = true;
      r.continuous = false;
      r.maxAlternatives = 1;
      let finalText = "";
      let interim = "";
      let failed: Error | null = null;
      r.onresult = (e: any) => {
        interim = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) finalText += t;
          else interim += t;
        }
        onInterim((finalText + " " + interim).trim());
      };
      r.onerror = (e: any) => {
        if (e.error === "not-allowed" || e.error === "service-not-allowed") failed = new Error("mic-denied");
      };
      r.onend = () => {
        if (recognition === r) recognition = null;
        if (failed) reject(failed);
        else resolve((finalText || interim).trim());
      };
      try {
        r.start();
      } catch (err) {
        reject(err);
      }
    });
  },

  speak(text, opts = {}) {
    const s = createSpeaker(opts);
    s.push(text);
    return s.end();
  },

  createSpeaker,

  stop() {
    speakToken++;
    try {
      recognition?.abort();
    } catch {
      /* not running */
    }
    recognition = null;
    silenceAll();
    wakers.forEach((w) => w());
  },
};
