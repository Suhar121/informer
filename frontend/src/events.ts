import type { Call } from "./api";

export type CallEvent =
  | { type: "ring"; call: Call }
  | { type: "taken"; call_id: number }
  | { type: "missed"; call_id: number }
  | { type: "ended"; call_id: number };

/** Live call events from the backend. Reconnects automatically. Returns a disconnect fn. */
export function connectEvents(onEvent: (e: CallEvent) => void, onStatus?: (connected: boolean) => void): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let retry: number | undefined;
  let ping: number | undefined;

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => {
      onStatus?.(true);
      ping = window.setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 25000);
    };
    ws.onmessage = (m) => {
      try {
        onEvent(JSON.parse(m.data));
      } catch {
        /* ignore malformed */
      }
    };
    ws.onclose = () => {
      onStatus?.(false);
      window.clearInterval(ping);
      if (!closed) retry = window.setTimeout(open, 2000);
    };
  };
  open();

  return () => {
    closed = true;
    window.clearTimeout(retry);
    window.clearInterval(ping);
    ws?.close();
  };
}
