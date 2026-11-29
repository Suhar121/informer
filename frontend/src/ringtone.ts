// Classic two-tone ring (440 + 480 Hz), 2 s on / 4 s off, generated with Web Audio.
let ctx: AudioContext | null = null;
let timer: number | undefined;
let active: { osc: OscillatorNode[]; gain: GainNode } | null = null;

function audio(): AudioContext {
  if (!ctx) ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
  return ctx;
}

/** Call from a user gesture so later rings are allowed to play. */
export function unlockAudio(): void {
  try {
    const a = audio();
    if (a.state === "suspended") a.resume();
    const buf = a.createBuffer(1, 1, 22050);
    const src = a.createBufferSource();
    src.buffer = buf;
    src.connect(a.destination);
    src.start(0);
  } catch {
    /* no audio support */
  }
}

function burst(): void {
  const a = audio();
  const gain = a.createGain();
  gain.gain.setValueAtTime(0, a.currentTime);
  gain.gain.linearRampToValueAtTime(0.18, a.currentTime + 0.05);
  gain.gain.setValueAtTime(0.18, a.currentTime + 1.95);
  gain.gain.linearRampToValueAtTime(0, a.currentTime + 2);
  gain.connect(a.destination);
  const osc = [440, 480].map((f) => {
    const o = a.createOscillator();
    o.frequency.value = f;
    o.connect(gain);
    o.start();
    o.stop(a.currentTime + 2);
    return o;
  });
  active = { osc, gain };
}

export function startRingtone(): void {
  stopRingtone();
  try {
    if (audio().state === "suspended") audio().resume();
    burst();
    timer = window.setInterval(burst, 6000);
  } catch {
    /* audio blocked */
  }
}

export function stopRingtone(): void {
  window.clearInterval(timer);
  timer = undefined;
  if (active) {
    active.osc.forEach((o) => {
      try {
        o.stop();
      } catch {
        /* already stopped */
      }
    });
    active.gain.disconnect();
    active = null;
  }
}
