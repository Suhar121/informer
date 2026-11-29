import { useEffect, useState } from "react";
import { api, errorText, type Repeat, type Task, type TaskIn } from "../api";
import { useCalls } from "../CallContext";
import { IconPlus, IconTrash } from "../icons";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function inMinutes(n: number): string {
  const d = new Date(Date.now() + n * 60000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** How often, without the time (the time is shown on its own as a clock reading). */
export function repeatSummary(t: TaskIn): string {
  switch (t.repeat) {
    case "once": {
      const d = t.date ? new Date(`${t.date}T00:00`) : null;
      return d ? `Once · ${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}` : "Once";
    }
    case "daily": return "Every day";
    case "weekdays": return "Weekdays";
    case "weekly": return t.days.split(",").filter(Boolean).map((d) => DAYS[+d]).join(", ");
  }
}

/** "in 2 h 14 min", "in 6 min", "tomorrow at 07:00"-style countdown. */
function countdown(iso: string, now: number): string {
  const mins = Math.max(0, Math.round((Date.parse(iso) - now) / 60000));
  if (mins < 1) return "any moment now";
  if (mins < 60) return `in ${mins} min`;
  const h = Math.floor(mins / 60), m = mins % 60;
  if (h < 24) return m ? `in ${h} h ${m} min` : `in ${h} h`;
  const d = new Date(iso);
  return `on ${d.toLocaleDateString(undefined, { weekday: "long" })}`;
}

const localTime = (iso: string) => {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

const blank = (): TaskIn => ({ title: "", instruction: "", repeat: "once", time: inMinutes(2), date: today(), days: "", enabled: true });

function TaskForm({ initial, onClose, onSaved }: { initial: Task | null; onClose: () => void; onSaved: () => void }) {
  const [t, setT] = useState<TaskIn>(initial ? { ...initial, date: initial.date ?? today() } : blank());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof TaskIn>(k: K, v: TaskIn[K]) => setT({ ...t, [k]: v });
  const days = new Set(t.days.split(",").filter(Boolean));

  const toggleDay = (i: number) => {
    const next = new Set(days);
    next.has(String(i)) ? next.delete(String(i)) : next.add(String(i));
    set("days", [...next].sort().join(","));
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { ...t, date: t.repeat === "once" ? t.date : null };
      initial ? await api.updateTask(initial.id, body) : await api.createTask(body);
      onSaved();
    } catch (err) {
      setError(errorText(err));
    }
    setBusy(false);
  };

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <form className="sheet" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="page-head">
          <h1 style={{ fontSize: 22 }}>{initial ? "Edit call" : "Schedule a call"}</h1>
          <button type="button" className="btn ghost sm" onClick={onClose}>Cancel</button>
        </div>
        {error && <p className="error">{error}</p>}
        <label className="field">
          <span>Title</span>
          <input type="text" required value={t.title} placeholder="Morning check-in" onChange={(e) => set("title", e.target.value)} autoFocus />
        </label>
        <label className="field">
          <span>What should the agent say or do</span>
          <textarea value={t.instruction} placeholder="Wake me up, go over my day and push me to go to the gym"
            onChange={(e) => set("instruction", e.target.value)} />
        </label>
        <label className="field">
          <span>Repeat</span>
          <div className="chips">
            {(["once", "daily", "weekdays", "weekly"] as Repeat[]).map((r) => (
              <button type="button" key={r} className={`chip ${t.repeat === r ? "on" : ""}`} onClick={() => set("repeat", r)}>
                {r === "once" ? "Once" : r === "daily" ? "Every day" : r === "weekdays" ? "Weekdays" : "Weekly"}
              </button>
            ))}
          </div>
        </label>
        {t.repeat === "weekly" && (
          <label className="field">
            <span>On</span>
            <div className="chips">
              {DAYS.map((d, i) => (
                <button type="button" key={d} className={`chip ${days.has(String(i)) ? "on" : ""}`} onClick={() => toggleDay(i)}>{d}</button>
              ))}
            </div>
          </label>
        )}
        <div className="two">
          {t.repeat === "once" && (
            <label className="field">
              <span>Date</span>
              <input type="date" required value={t.date ?? ""} onChange={(e) => set("date", e.target.value)} />
            </label>
          )}
          <label className="field">
            <span>Time</span>
            <input type="time" required className="clock" value={t.time} onChange={(e) => set("time", e.target.value)} />
          </label>
        </div>
        <button className="btn primary" style={{ width: "100%", marginTop: 8, height: 44 }} disabled={busy}>
          {busy ? "Saving…" : initial ? "Save" : "Schedule"}
        </button>
      </form>
    </div>
  );
}

function NextCall({ task, now, agent }: { task: Task; now: number; agent: string }) {
  return (
    <section className="next" aria-label="Next call">
      <div className="next-label"><span className="dot" aria-hidden="true" />Next call from {agent}</div>
      <div className="next-time clock">{localTime(task.next_run_at!)}</div>
      <div className="next-when">{task.title} · {countdown(task.next_run_at!, now)}</div>
      {task.instruction && <p className="next-quote"><b>{agent} will</b> {task.instruction.charAt(0).toLowerCase() + task.instruction.slice(1)}</p>}
    </section>
  );
}

export default function Tasks() {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [editing, setEditing] = useState<Task | "new" | null>(null);
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now());
  const { settings } = useCalls();

  const load = () => api.listTasks().then(setTasks).catch((e) => setError(errorText(e)));
  useEffect(() => {
    load();
    const t = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(t);
  }, []);

  const toggle = async (t: Task) => {
    try {
      await api.updateTask(t.id, { ...t, enabled: !t.enabled });
      load();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const remove = async (t: Task) => {
    if (!confirm(`Delete “${t.title}”?`)) return;
    await api.deleteTask(t.id);
    load();
  };

  const upcoming = (tasks ?? []).filter((t) => t.next_run_at).sort((a, b) => Date.parse(a.next_run_at!) - Date.parse(b.next_run_at!));
  // Soonest first, then everything that won't ring again
  const ordered = [...upcoming, ...(tasks ?? []).filter((t) => !t.next_run_at)];

  return (
    <div className="page">
      <div className="page-head">
        <h1>Schedule</h1>
        <button className="btn primary sm" onClick={() => setEditing("new")}><IconPlus size={16} />New</button>
      </div>
      {error && <p className="error">{error}</p>}
      {upcoming[0] && <NextCall task={upcoming[0]} now={now} agent={settings?.agent_name || "Your agent"} />}
      {tasks && tasks.length === 0 && (
        <div className="empty">
          <p>Nothing scheduled</p>
          <p className="small">Pick a time and your agent will call you then</p>
        </div>
      )}
      {ordered.length > 0 && (
        <div className="card log-group">
          {ordered.map((t) => (
            <div key={t.id} className={`task log ${t.next_run_at ? "" : "off"}`}>
              <div className="task-time clock">{t.time}</div>
              <button className="grow" style={{ all: "unset", flex: 1, minWidth: 0, cursor: "pointer" }} onClick={() => setEditing(t)}>
                <div className="ellipsis title">{t.title}</div>
                <div className="small muted ellipsis">
                  {repeatSummary(t)}{!t.enabled ? " · off" : !t.next_run_at ? " · done" : ""}
                </div>
              </button>
              <label className="toggle" title={t.enabled ? "On" : "Off"}>
                <input type="checkbox" checked={t.enabled} onChange={() => toggle(t)} aria-label={`${t.title} on`} />
                <span />
              </label>
              <button className="btn icon ghost danger-text" aria-label={`Delete ${t.title}`} onClick={() => remove(t)}>
                <IconTrash size={16} />
              </button>
            </div>
          ))}
        </div>
      )}
      {editing && (
        <TaskForm initial={editing === "new" ? null : editing} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); load(); }} />
      )}
    </div>
  );
}
