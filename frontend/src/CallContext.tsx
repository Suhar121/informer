import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api, type Call, type Settings } from "./api";
import { connectEvents } from "./events";
import { startRingtone, stopRingtone } from "./ringtone";

interface Ctx {
  incoming: Call | null;
  settings: Settings | null;
  connected: boolean;
  toast: string;
  showToast: (t: string) => void;
  clearIncoming: () => void;
  refreshSettings: () => void;
}

const CallCtx = createContext<Ctx>(null as any);
export const useCalls = () => useContext(CallCtx);

const RING_MS = 45000;

export function CallProvider({ children }: { children: ReactNode }) {
  const [incoming, setIncoming] = useState<Call | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [connected, setConnected] = useState(false);
  const [toast, setToast] = useState("");
  const navigate = useNavigate();
  const location = useLocation();
  const path = useRef(location.pathname);
  path.current = location.pathname;
  const incomingId = useRef<number | null>(null);

  const refreshSettings = useCallback(() => {
    api.getSettings().then(setSettings).catch(() => {});
  }, []);

  const showToast = useCallback((t: string) => {
    setToast(t);
    window.setTimeout(() => setToast(""), 3500);
  }, []);

  const clearIncoming = useCallback(() => {
    incomingId.current = null;
    setIncoming(null);
    stopRingtone();
  }, []);

  const ring = useCallback((call: Call) => {
    if (path.current === `/call/${call.id}`) return; // the call screen handles it
    if (path.current.startsWith("/call/")) {
      // Busy on another call: don't ring into the microphone. It will be missed and retried in 5 minutes.
      showToast(`${call.task_title || "A call"} came in while you were on this call. It will ring again in 5 minutes.`);
      return;
    }
    incomingId.current = call.id;
    setIncoming(call);
    startRingtone();
    if (document.hidden) document.title = "Incoming call · Agent Call";
  }, [showToast]);

  useEffect(() => {
    // Tasks are scheduled in the saved timezone; adopt this device's zone until the user picks one.
    api.getSettings().then((s) => {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (s.timezone === "UTC" && tz && tz !== "UTC") return api.saveSettings({ timezone: tz });
      return s;
    }).then((s) => s && setSettings(s)).catch(() => {});
    // A call may already be ringing if the page was opened late.
    api.listCalls().then((calls) => {
      const c = calls.find((x) => x.status === "ringing" && Date.now() - Date.parse(x.created_at) < RING_MS);
      if (c) ring(c);
    }).catch(() => {});

    const off = connectEvents((e) => {
      if (e.type === "ring") {
        refreshSettings();
        ring(e.call);
      } else if (incomingId.current === e.call_id) {
        if (e.type === "missed") showToast("Missed call");
        clearIncoming();
      }
    }, setConnected);

    const onSw = (m: MessageEvent) => {
      if (m.data?.type === "open-call" && m.data.call_id) {
        clearIncoming();
        navigate(`/call/${m.data.call_id}`);
      }
    };
    navigator.serviceWorker?.addEventListener("message", onSw);
    const onVisible = () => !document.hidden && (document.title = "Agent Call");
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      off();
      navigator.serviceWorker?.removeEventListener("message", onSw);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [ring, clearIncoming, refreshSettings, showToast, navigate]);

  return (
    <CallCtx.Provider value={{ incoming, settings, connected, toast, showToast, clearIncoming, refreshSettings }}>
      {children}
    </CallCtx.Provider>
  );
}
