import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorText, type Call, type CallDetail as Detail } from "../api";
import { IconBack } from "../icons";

function statusLabel(c: Call): { text: string; cls: string } {
  switch (c.status) {
    case "ended": return { text: "Answered", cls: "ended" };
    case "active": return { text: "In progress", cls: "ended" };
    case "ringing": return { text: "Ringing", cls: "" };
    case "declined": return { text: "Declined", cls: "" };
    case "missed": return { text: c.missed_reason === "app_off" ? "Missed (app was off)" : "Missed", cls: "missed" };
  }
}

function when(iso: string) {
  return new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export default function Calls() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.listCalls().then(setCalls).catch((e) => setError(errorText(e)));
  }, []);

  return (
    <div className="page">
      <div className="page-head"><h1>Calls</h1></div>
      {error && <p className="error">{error}</p>}
      {calls?.length === 0 && <div className="empty">No calls yet.</div>}
      <div className="list">
        {calls?.map((c) => {
          const s = statusLabel(c);
          return (
            <Link key={c.id} to={c.status === "active" ? `/call/${c.id}` : `/calls/${c.id}`} className="card row" style={{ color: "inherit", textDecoration: "none" }}>
              <div className="grow">
                <div className="ellipsis" style={{ fontWeight: 600 }}>
                  {c.task_title || "Call with agent"}{c.retry_of ? " (retry)" : ""}
                </div>
                <div className="muted small">{when(c.created_at)}</div>
              </div>
              <span className={`badge ${s.cls}`}>{s.text}</span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}

export function CallDetail() {
  const id = Number(useParams().id);
  const [call, setCall] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.getCall(id).then(setCall).catch((e) => setError(errorText(e)));
  }, [id]);

  return (
    <div className="page">
      <div className="page-head" style={{ justifyContent: "flex-start" }}>
        <Link to="/calls" className="btn icon ghost" aria-label="Back"><IconBack /></Link>
        <h1 className="ellipsis">{call?.task_title || "Call with agent"}</h1>
      </div>
      {error && <p className="error">{error}</p>}
      {call && (
        <>
          <p className="muted small">{when(call.created_at)} · <span className={`badge ${statusLabel(call).cls}`}>{statusLabel(call).text}</span></p>
          {call.messages.length === 0 && <div className="empty">No conversation on this call.</div>}
          <div className="chat">
            {call.messages.map((m) => <div key={m.id} className={`bubble ${m.role}`}>{m.content}</div>)}
          </div>
        </>
      )}
    </div>
  );
}
