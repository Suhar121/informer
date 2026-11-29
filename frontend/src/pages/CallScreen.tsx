import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError, api, type Answered, type Call } from "../api";
import { useCalls } from "../CallContext";
import { RingingView, conflictMessage } from "../components/IncomingCall";
import { IconKeyboard, IconMic, IconMicOff, IconPhone, IconSend } from "../icons";
import { startRingtone, stopRingtone } from "../ringtone";
import { speakOptsFor, browserVoice as voice } from "../voice";

type Phase = "connecting" | "speaking" | "listening" | "thinking" | "idle" | "typing";
interface Line { role: "user" | "assistant"; content: string }

const SORRY = "Sorry, I couldn't reach the model.";
const PHASE_TEXT: Record<Phase, string> = {
  connecting: "Connecting…",
  speaking: "Speaking…",
  listening: "Listening…",
  thinking: "Thinking…",
  idle: "Tap Talk when you're ready",
  typing: "Type your reply",
};

/** Live microphone level (0..1) while `active`, from a Web Audio analyser. Used only to show that you're being heard. */
function useMicLevel(active: boolean): number {
  const [level, setLevel] = useState(0);
  const stream = useRef<MediaStream | null>(null);
  useEffect(() => {
    if (!active) {
      setLevel(0);
      return;
    }
    let raf = 0;
    let ctx: AudioContext | null = null;
    let cancelled = false;
    (async () => {
      try {
        stream.current ??= await navigator.mediaDevices.getUserMedia({ audio: true });
        if (cancelled) return;
        ctx = new AudioContext();
        const an = ctx.createAnalyser();
        an.fftSize = 512;
        ctx.createMediaStreamSource(stream.current).connect(an);
        const buf = new Uint8Array(an.fftSize);
        let last = 0;
        const tick = (t: number) => {
          an.getByteTimeDomainData(buf);
          let sum = 0;
          for (const v of buf) sum += ((v - 128) / 128) ** 2;
          if (t - last > 60) {
            last = t;
            setLevel(Math.min(1, Math.sqrt(sum / buf.length) * 4));
          }
          raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      } catch {
        /* mic unavailable: no meter */
      }
    })();
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      ctx?.close();
    };
  }, [active]);
  useEffect(() => () => stream.current?.getTracks().forEach((t) => t.stop()), []);
  return level;
}

function Meter({ level }: { level: number }) {
  const shape = [0.5, 0.8, 1, 0.8, 0.5];
  return (
    <span className="meter" aria-hidden="true">
      {shape.map((k, i) => <i key={i} style={{ height: `${4 + Math.round(level * k * 12)}px` }} />)}
    </span>
  );
}

function formatTime(sec: number) {
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}

export default function CallScreen() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const location = useLocation();
  const { settings, showToast, clearIncoming } = useCalls();

  const [call, setCall] = useState<Call | null>(null);
  const [phase, setPhase] = useState<Phase>("connecting");
  const [lines, setLines] = useState<Line[]>([]);
  const [interim, setInterim] = useState("");
  const [muted, setMuted] = useState(false);
  const [typed, setTyped] = useState("");
  const [banner, setBanner] = useState(voice.canListen ? "" : "Voice input needs Chrome or Edge. You can type instead.");
  const [elapsed, setElapsed] = useState(0);

  const alive = useRef(true);
  const inProgress = useRef(false); // answered and not yet hung up
  const mutedRef = useRef(false);
  const typingRef = useRef(!voice.canListen);
  const empties = useRef(0);
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  const bottom = useRef<HTMLDivElement>(null);

  const add = (l: Line) => setLines((prev) => [...prev, l]);

  // ---------- conversation loop ----------
  const say = async (text: string) => {
    if (!alive.current) return;
    setPhase("speaking");
    const s = settingsRef.current;
    await voice.speak(text, speakOptsFor(s));
    if (alive.current) listenTurn();
  };

  const listenTurn = async () => {
    if (!alive.current) return;
    if (typingRef.current) return setPhase("typing");
    if (mutedRef.current) return setPhase("idle");
    setPhase("listening");
    setInterim("");
    let text = "";
    try {
      text = await voice.listen(setInterim, settingsRef.current?.language);
    } catch (e) {
      if ((e as Error).message === "mic-denied") {
        setBanner("Microphone is blocked. Allow it in the address bar, or type instead.");
      }
      typingRef.current = true;
      return alive.current && setPhase("typing");
    }
    setInterim("");
    if (!alive.current || mutedRef.current || typingRef.current) return listenTurn();
    if (text) {
      empties.current = 0;
      return handleUser(text);
    }
    empties.current += 1;
    if (empties.current >= 2) setPhase("idle");
    else listenTurn();
  };

  /** Streams one agent turn: text appears as it arrives and each finished sentence is spoken immediately. */
  const streamTurn = async (run: (onDelta: (d: string) => void) => Promise<string>) => {
    setPhase("thinking");
    const s = settingsRef.current;
    const speaker = voice.createSpeaker(speakOptsFor(s));
    let started = false;
    const onDelta = (d: string) => {
      if (!alive.current) return;
      if (!started) {
        started = true;
        setPhase("speaking");
        setLines((p) => [...p, { role: "assistant", content: d }]);
      } else {
        setLines((p) => {
          const n = [...p];
          n[n.length - 1] = { ...n[n.length - 1], content: n[n.length - 1].content + d };
          return n;
        });
      }
      speaker.push(d);
    };
    try {
      await run(onDelta);
    } catch (e) {
      if (!alive.current) return speaker.cancel(); // user already hung up
      if (e instanceof ApiError && e.status === 409) {
        speaker.cancel();
        showToast("The call has ended");
        return finish(false);
      }
      if (!started) {
        speaker.cancel();
        add({ role: "assistant", content: SORRY });
        return say(SORRY);
      }
      // cut off midway: finish speaking what already arrived
    }
    await speaker.end();
    if (alive.current) listenTurn();
  };

  const handleUser = (text: string) => {
    add({ role: "user", content: text });
    return streamTurn((onDelta) => api.streamCallMessage(id, text, onDelta));
  };

  const begin = (answered: Answered) => {
    inProgress.current = true;
    setCall(answered.call);
    if (answered.opening) {
      add({ role: "assistant", content: answered.opening });
      say(answered.opening);
    } else if (answered.error) {
      add({ role: "assistant", content: SORRY });
      say(SORRY);
    } else {
      streamTurn((onDelta) => api.streamOpening(id, onDelta)); // deferred opening: stream it
    }
  };

  const finish = async (hangUp = true) => {
    inProgress.current = false;
    alive.current = false;
    voice.stop();
    stopRingtone();
    if (hangUp) await api.hangUp(id).catch(() => {});
    navigate(`/calls/${id}`, { replace: true });
  };

  // ---------- startup ----------
  const startup = () => {
    clearIncoming();
    const answered = (location.state as { answered?: Answered } | null)?.answered;
    if (answered) {
      window.history.replaceState({}, ""); // don't replay the opening on reload
      begin(answered);
      return;
    }
    api.getCall(id).then((c) => {
      if (!alive.current) return;
      setCall(c);
      if (c.status === "ringing") {
        startRingtone();
      } else if (c.status === "active") {
        inProgress.current = true;
        setLines(c.messages.map((m) => ({ role: m.role, content: m.content })));
        listenTurn();
      } else {
        navigate(`/calls/${id}`, { replace: true });
      }
    }).catch(() => navigate("/calls", { replace: true }));
  };

  // Started from a timer so React StrictMode's mount/unmount/mount runs it exactly once.
  useEffect(() => {
    alive.current = true;
    const t = window.setTimeout(startup, 0);
    // Closing the tab mid-call still hangs up.
    const onHide = () => {
      if (inProgress.current) navigator.sendBeacon(`/api/calls/${id}/hangup`);
    };
    window.addEventListener("pagehide", onHide);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("pagehide", onHide);
      alive.current = false;
      voice.stop();
      stopRingtone();
      // Navigating away in the app hangs up too. Deferred so StrictMode's fake unmount/remount doesn't.
      window.setTimeout(() => {
        if (!alive.current && inProgress.current) {
          inProgress.current = false;
          api.hangUp(id).catch(() => {});
        }
      }, 0);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (call?.status !== "active") return;
    const t = window.setInterval(() => setElapsed((x) => x + 1), 1000);
    return () => window.clearInterval(t);
  }, [call?.status]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" }); // returns a Promise in newer Chrome: never return it
  }, [lines, interim]);

  // ---------- controls ----------
  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    mutedRef.current = next;
    if (typingRef.current) return; // mute only affects listening; typing stays available
    if (next) {
      if (phase === "listening") voice.stop();
      setPhase("idle");
    } else if (phase === "idle") {
      empties.current = 0;
      listenTurn();
    }
  };

  const tapToTalk = () => {
    if (phase !== "idle") return;
    mutedRef.current = false;
    setMuted(false);
    empties.current = 0;
    listenTurn();
  };

  const toggleTyping = () => {
    const next = !typingRef.current;
    if (!next && !voice.canListen) return;
    typingRef.current = next;
    if (next) {
      if (phase === "listening") voice.stop();
      if (phase === "listening" || phase === "idle") setPhase("typing");
      // while speaking/thinking, the flag alone makes the next turn a typed one
    } else if (phase === "typing" || phase === "idle") {
      empties.current = 0;
      listenTurn();
    }
    // while speaking/thinking, say() starts listening when the agent finishes
  };

  const submitTyped = (e: React.FormEvent) => {
    e.preventDefault();
    const text = typed.trim();
    if (!text || phase === "thinking" || phase === "speaking") return;
    setTyped("");
    handleUser(text);
  };

  // ---------- render ----------
  const name = settings?.agent_name || "Agent";
  const micLevel = useMicLevel(phase === "listening");

  if (call?.status === "ringing") {
    const accept = async () => {
      stopRingtone();
      try {
        begin(await api.acceptCall(id, true));
      } catch (e) {
        showToast(conflictMessage(e) ?? "Couldn't answer the call");
        navigate(`/calls/${id}`, { replace: true });
      }
    };
    const decline = async () => {
      stopRingtone();
      await api.declineCall(id).catch(() => {});
      navigate("/", { replace: true });
    };
    return <RingingView name={name} subtitle={call.task_title || "Incoming call"} onAccept={accept} onDecline={decline} />;
  }

  return (
    <div className="call-screen">
      <div className={`avatar ${phase === "speaking" ? "speaking" : ""}`} style={{ width: 80, height: 80, borderRadius: 40, fontSize: 30 }}>
        {name.charAt(0).toUpperCase()}
      </div>
      <div className="caller" style={{ fontSize: 22, margin: "16px 0 4px" }}>{name}</div>
      <p className="call-sub">{call?.task_title ? `${call.task_title} · ` : ""}<span className="clock">{formatTime(elapsed)}</span></p>
      <div className="call-state" aria-live="polite">
        {phase === "listening" ? <Meter level={micLevel} /> : phase === "speaking" ? <span className="dot" aria-hidden="true" /> : null}
        {PHASE_TEXT[phase]}
      </div>
      {banner && <div className="banner">{banner}</div>}

      <div className="transcript">
        {lines.map((l, i) => <div key={i} className={`bubble ${l.role}`}>{l.content}</div>)}
        {interim && <div className="interim">{interim}</div>}
        <div ref={bottom} />
      </div>

      {phase === "typing" && (
        <form className="type-box" onSubmit={submitTyped}>
          <input type="text" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Type a reply…" autoFocus />
          <button className="btn primary icon" aria-label="Send"><IconSend /></button>
        </form>
      )}

      <div className="call-actions">
        <div className="round">
          <button className={`neutral ${muted ? "on" : ""}`} aria-label={muted ? "Unmute" : "Mute"}
            onClick={phase === "idle" && !muted ? tapToTalk : toggleMute}>
            {muted ? <IconMicOff /> : <IconMic />}
          </button>
          {muted ? "Unmute" : phase === "idle" ? "Talk" : "Mute"}
        </div>
        <div className="round">
          <button className="decline" aria-label="Hang up" onClick={() => finish(true)}><IconPhone /></button>
          Hang up
        </div>
        <div className="round">
          <button className={`neutral ${phase === "typing" ? "on" : ""}`} aria-label="Keyboard" onClick={toggleTyping}>
            <IconKeyboard />
          </button>
          Type
        </div>
      </div>
    </div>
  );
}
