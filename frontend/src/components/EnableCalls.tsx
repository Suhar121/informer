import { useEffect, useState } from "react";
import { api } from "../api";
import { unlockAudio } from "../ringtone";

const KEY = "agentcall.enabled";

function remembered(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

function urlB64ToUint8(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

export async function registerPush(): Promise<string | null> {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return "This browser can't receive push notifications.";
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const { key } = await api.getPushKey();
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64ToUint8(key) });
  }
  await api.subscribePush(sub.toJSON());
  return null;
}

/** One click that unlocks everything a call needs: notifications, mic, audio, timezone. */
export default function EnableCalls() {
  const [done, setDone] = useState(remembered());
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);

  // Every visit: keep audio unlocked on first interaction and re-register the push subscription quietly.
  useEffect(() => {
    if (!done) return;
    const unlock = () => unlockAudio();
    window.addEventListener("pointerdown", unlock, { once: true });
    if (Notification.permission === "granted") registerPush().catch(() => {});
    return () => window.removeEventListener("pointerdown", unlock);
  }, [done]);

  if (done) return null;

  const enable = async () => {
    setBusy(true);
    const issues: string[] = [];
    unlockAudio();
    try {
      await api.saveSettings({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
    } catch {
      issues.push("Couldn't save your timezone.");
    }
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") issues.push("Notifications are blocked, so calls only ring while this tab is open.");
      else {
        const err = await registerPush();
        if (err) issues.push(err);
      }
    } catch {
      issues.push("Couldn't set up notifications.");
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.getTracks().forEach((t) => t.stop());
    } catch {
      issues.push("Microphone is blocked, so you'll type instead of talk during calls.");
    }
    try {
      localStorage.setItem(KEY, "1");
    } catch {
      /* private mode */
    }
    setProblems(issues);
    setBusy(false);
    if (issues.length === 0) setDone(true);
  };

  return (
    <div className="enable">
      <div>
        <strong>Let your agent call you</strong>
        <p>Allow notifications and the microphone so calls can ring and you can talk.</p>
        {problems.map((p) => (
          <p key={p} className="warn">{p}</p>
        ))}
      </div>
      <div className="enable-actions">
        <button className="btn primary" onClick={enable} disabled={busy}>
          {busy ? "Setting up…" : problems.length ? "Try again" : "Enable calls"}
        </button>
        {problems.length > 0 && (
          <button className="btn ghost" onClick={() => setDone(true)}>Dismiss</button>
        )}
      </div>
    </div>
  );
}
