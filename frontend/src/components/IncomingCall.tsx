import { useNavigate } from "react-router-dom";
import { ApiError, api } from "../api";
import { useCalls } from "../CallContext";
import { IconPhone } from "../icons";

export function RingingView({ name, subtitle, onAccept, onDecline, busy }: {
  name: string; subtitle: string; onAccept: () => void; onDecline: () => void; busy?: boolean;
}) {
  return (
    <div className="call-screen" role="dialog" aria-label={`Incoming call from ${name}`}>
      <p className="call-sub">Incoming call</p>
      <div className="avatar ringing">{name.charAt(0).toUpperCase()}</div>
      <div className="caller">{name}</div>
      <p className="call-sub">{subtitle}</p>
      <div style={{ flex: 1 }} />
      <div className="call-actions ringing-actions">
        <div className="round">
          <button className="decline" aria-label="Decline" onClick={onDecline} disabled={busy}><IconPhone /></button>
          Decline
        </div>
        <div className="round">
          <button className="accept" aria-label="Accept" onClick={onAccept} disabled={busy}><IconPhone /></button>
          Accept
        </div>
      </div>
    </div>
  );
}

export function conflictMessage(e: unknown): string | null {
  if (e instanceof ApiError && e.status === 409) {
    const st = e.body?.status;
    return st === "missed" ? "Missed call" : st === "active" || st === "ended" ? "Answered elsewhere" : "This call is over";
  }
  return null;
}

/** Overlay shown on any page while a call rings. */
export default function IncomingCall() {
  const { incoming, settings, clearIncoming, showToast } = useCalls();
  const navigate = useNavigate();
  if (!incoming) return null;
  const id = incoming.id;

  const accept = async () => {
    clearIncoming();
    try {
      const answered = await api.acceptCall(id, true);
      navigate(`/call/${id}`, { state: { answered } });
    } catch (e) {
      showToast(conflictMessage(e) ?? "Couldn't answer the call");
    }
  };

  const decline = async () => {
    clearIncoming();
    try {
      await api.declineCall(id);
    } catch {
      /* already over */
    }
  };

  return (
    <RingingView name={settings?.agent_name || "Agent"} subtitle={incoming.task_title || "Incoming call"}
      onAccept={accept} onDecline={decline} />
  );
}
