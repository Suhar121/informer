// Voice layer. Only this file knows which speech engine is used, so a premium
// engine (Whisper, ElevenLabs, …) can replace `browserVoice` later.

export interface VoiceEngine {
  canListen: boolean;
  canSpeak: boolean;
  /** Resolves with the final transcript ("" on silence). Rejects with Error("mic-denied"). */
  listen(onInterim: (text: string) => void): Promise<string>;
  speak(text: string, opts?: { voiceName?: string; rate?: number }): Promise<void>;
  stop(): void;
}

const SR: any = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

let recognition: any = null;
let speakToken = 0;

function chunks(text: string): string[] {
  // Chrome cuts off long utterances, so speak sentence by sentence.
  const parts = text.replace(/\s+/g, " ").match(/[^.!?]+[.!?]*\s*/g) ?? [text];
  return parts.map((p) => p.trim()).filter(Boolean);
}

function speakOne(text: string, voice: SpeechSynthesisVoice | undefined, rate: number): Promise<void> {
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(text);
    if (voice) u.voice = voice;
    u.rate = rate;
    // Safety net: Chrome sometimes never fires onend.
    const guard = window.setTimeout(resolve, 4000 + text.length * 90);
    const done = () => {
      window.clearTimeout(guard);
      resolve();
    };
    u.onend = done;
    u.onerror = done;
    speechSynthesis.speak(u);
  });
}

export const browserVoice: VoiceEngine = {
  canListen: !!SR,
  canSpeak: "speechSynthesis" in window,

  listen(onInterim) {
    return new Promise((resolve, reject) => {
      if (!SR) return reject(new Error("unsupported"));
      const r = new SR();
      recognition = r;
      r.lang = navigator.language || "en-US";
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

  async speak(text, opts = {}) {
    if (!("speechSynthesis" in window) || !text.trim()) return;
    const token = ++speakToken;
    speechSynthesis.cancel();
    const voice = speechSynthesis.getVoices().find((v) => v.name === opts.voiceName);
    for (const part of chunks(text)) {
      if (token !== speakToken) return; // stopped or superseded
      await speakOne(part, voice, opts.rate ?? 1);
    }
  },

  stop() {
    speakToken++;
    try {
      recognition?.abort();
    } catch {
      /* not running */
    }
    recognition = null;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  },
};
