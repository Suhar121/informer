import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorText, type Call, type CallDetail as Detail } from "../api";
import { useCalls } from "../CallContext";
import { IconBack, IconPhoneIncoming, IconPhoneMissed, IconPhoneOutgoing } from "../icons";

const pad = (n: number) => String(n).padStart(2, "0");
const clock = (iso: string) => {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(new Date()) - start(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
}

/** "4:12" for answered calls, otherwise what happened. */
function outcome(c: Call): string {
  if (c.status === "missed") return c.missed_reason === "app_off" ? "Missed · app was off" : "Missed";
  if (c.status === "declined") return "Declined";
  if (c.status === "ringing") return "Ringing";
  if (c.status === "active") return "On call";
  if (!c.answered_at || !c.ended_at) return "Answered";
  const s = Math.max(0, Math.round((Date.parse(c.ended_at) - Date.parse(c.answered_at)) / 1000));
  return `${Math.floor(s / 60)}:${pad(s % 60)}`;
}

function CallIcon({ c }: { c: Call }) {
  if (c.status === "missed" || c.status === "declined") return <IconPhoneMissed size={16} />;
  return c.task_id ? <IconPhoneIncoming size={16} /> : <IconPhoneOutgoing size={16} />;
}

const title = (c: Call, agent: string) => c.task_title ? `${c.task_title}${c.retry_of ? " · retry" : ""}` : `You called ${agent}`;

export default function Calls() {
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [error, setError] = useState("");
  const { settings } = useCalls();
  const agent = settings?.agent_name || "your agent";
  useEffect(() => {
    api.listCalls().then(setCalls).catch((e) => setError(errorText(e)));
  }, []);

  const groups: [string, Call[]][] = [];
  for (const c of calls ?? []) {
    const label = dayLabel(c.created_at);
    const last = groups[groups.length - 1];
    if (last && last[0] === label) last[1].push(c);
    else groups.push([label, [c]]);
  }

  return (
    <div className="page">
      <div className="page-head"><h1>Recents</h1></div>
      {error && <p className="error">{error}</p>}
      {calls?.length === 0 && (
        <div className="empty">
          <p>No calls yet</p>
          <p className="small">Scheduled calls and calls you make show up here</p>
        </div>
      )}
      {groups.map(([label, items]) => (
        <section key={label}>
          <div className="day">{label}</div>
          <div className="card log-group">
            {items.map((c) => (
              <Link key={c.id} to={c.status === "active" ? `/call/${c.id}` : `/calls/${c.id}`}
                className={`log ${c.status === "missed" || c.status === "declined" ? "missed" : ""}`}>
                <span className="log-icon"><CallIcon c={c} /></span>
                <div className="grow">
                  <div className="ellipsis title">{title(c, agent)}</div>
                  <div className="small muted clock">{outcome(c)}</div>
                </div>
                <span className="log-meta clock">{clock(c.created_at)}</span>
              </Link>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export function CallDetail() {
  const id = Number(useParams().id);
  const [call, setCall] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const { settings } = useCalls();
  const agent = settings?.agent_name || "your agent";
  useEffect(() => {
    api.getCall(id).then(setCall).catch((e) => setError(errorText(e)));
  }, [id]);

  return (
    <div className="page">
      <div className="page-head" style={{ justifyContent: "flex-start", gap: 4 }}>
        <Link to="/calls" className="btn icon ghost" aria-label="Back to recents"><IconBack /></Link>
        <h1 className="ellipsis" style={{ fontSize: 22 }}>{call ? title(call, agent) : ""}</h1>
      </div>
      {error && <p className="error">{error}</p>}
      {call && (
        <>
          <p className="small muted" style={{ margin: "-8px 0 24px 44px" }}>
            {dayLabel(call.created_at)} · <span className="clock">{clock(call.created_at)}</span> · <span className="clock">{outcome(call)}</span>
          </p>
          {call.messages.length === 0 && <div className="empty">Nothing was said on this call</div>}
          <div className="chat">
            {call.messages.map((m) => <div key={m.id} className={`bubble ${m.role}`}>{m.content}</div>)}
          </div>
        </>
      )}
    </div>
  );
}
