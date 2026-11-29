import { useEffect, useState } from "react";
import { api, errorText, type Repeat, type Task, type TaskIn } from "../api";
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

export function scheduleSummary(t: TaskIn): string {
  switch (t.repeat) {
    case "once": {
      const d = t.date ? new Date(`${t.date}T00:00`) : null;
      return `${d ? d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) : ""} · ${t.time}`;
    }
    case "daily": return `Every day · ${t.time}`;
    case "weekdays": return `Weekdays · ${t.time}`;
    case "weekly": return `${t.days.split(",").filter(Boolean).map((d) => DAYS[+d]).join(", ")} · ${t.time}`;
  }
}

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
          <h1 style={{ fontSize: 20 }}>{initial ? "Edit task" : "New task"}</h1>
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
        </div>
        {error && <p className="error">{error}</p>}
        <label className="field">
          <span>Title</span>
          <input type="text" required value={t.title} placeholder="Morning check-in" onChange={(e) => set("title", e.target.value)} autoFocus />
        </label>
        <label className="field">
          <span>What should the agent do on the call?</span>
          <textarea value={t.instruction} placeholder="Wake me up, go over my day and push me to go to the gym."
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
            <input type="time" required value={t.time} onChange={(e) => set("time", e.target.value)} />
          </label>
        </div>
        <button className="btn primary" style={{ width: "100%", marginTop: 6 }} disabled={busy}>
          {busy ? "Saving…" : "Save task"}
        </button>
      </form>
    </div>
  );
}

export default function Tasks() {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [editing, setEditing] = useState<Task | "new" | null>(null);
  const [error, setError] = useState("");

  const load = () => api.listTasks().then(setTasks).catch((e) => setError(errorText(e)));
  useEffect(() => {
    load();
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

  return (
    <div className="page">
      <div className="page-head">
        <h1>Tasks</h1>
        <button className="btn primary row" style={{ gap: 6 }} onClick={() => setEditing("new")}>
          <IconPlus className="" /> New
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {tasks && tasks.length === 0 && (
        <div className="empty">
          <p>No tasks yet.</p>
          <p className="small">Schedule one and your agent will call you at that time.</p>
        </div>
      )}
      <div className="list">
        {tasks?.map((t) => (
          <div key={t.id} className="card row" style={{ opacity: t.enabled ? 1 : 0.55 }}>
            <div className="grow" style={{ cursor: "pointer" }} onClick={() => setEditing(t)}>
              <div className="ellipsis" style={{ fontWeight: 600 }}>{t.title}</div>
              <div className="muted small">{scheduleSummary(t)}</div>
            </div>
            <label className="toggle" title={t.enabled ? "On" : "Off"}>
              <input type="checkbox" checked={t.enabled} onChange={() => toggle(t)} />
              <span />
            </label>
            <button className="btn icon ghost danger" aria-label="Delete" onClick={() => remove(t)}>
              <IconTrash className="" />
            </button>
          </div>
        ))}
      </div>
      {editing && (
        <TaskForm initial={editing === "new" ? null : editing} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); load(); }} />
      )}
    </div>
  );
}
