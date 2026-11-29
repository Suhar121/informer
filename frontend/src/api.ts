export type Repeat = "once" | "daily" | "weekdays" | "weekly";
export type CallStatus = "ringing" | "active" | "ended" | "missed" | "declined";

export interface Settings {
  provider: string;
  base_url: string;
  model: string;
  api_key: string; // masked on read
  agent_name: string;
  persona: string;
  user_name: string;
  timezone: string;
  voice_name: string;
  voice_rate: number;
  voice_engine: "browser" | "deepgram";
  deepgram_api_key: string; // masked on read
  deepgram_voice: string;
}

export interface Provider {
  label: string;
  base_url: string;
  suggested_models: string[];
}

export interface TaskIn {
  title: string;
  instruction: string;
  repeat: Repeat;
  time: string;
  date?: string | null;
  days: string;
  enabled: boolean;
}

export interface Task extends TaskIn {
  id: number;
  last_fired_at: string | null;
  created_at: string;
}

export interface Call {
  id: number;
  task_id: number | null;
  retry_of: number | null;
  status: CallStatus;
  missed_reason: string | null;
  created_at: string;
  answered_at: string | null;
  ended_at: string | null;
  task_title: string | null;
}

export interface Message {
  id: number;
  call_id: number | null;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface CallDetail extends Call {
  messages: Message[];
}

export interface Answered {
  call: Call;
  opening: string | null;
  error?: string;
}

export class ApiError extends Error {
  constructor(public status: number, public body: any) {
    super(typeof body?.error === "string" ? body.error : `Request failed (${status})`);
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

/** Turns a FastAPI 422 body into one readable line. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError && Array.isArray(e.body?.detail)) {
    return e.body.detail
      .map((d: any) => {
        const m = String(d.msg).replace(/^Value error, /, "");
        return m.charAt(0).toUpperCase() + m.slice(1);
      })
      .join(". ");
  }
  if (e instanceof ApiError && typeof e.body?.detail === "string") return e.body.detail;
  return e instanceof Error ? e.message : String(e);
}

export const api = {
  getSettings: () => req<Settings>("GET", "/api/settings"),
  saveSettings: (patch: Partial<Settings>) => req<Settings>("PUT", "/api/settings", patch),
  testLLM: () => req<{ ok: boolean; reply?: string; error?: string }>("POST", "/api/settings/test"),
  getTtsVoices: () => req<{ deepgram: string[] }>("GET", "/api/tts/voices"),
  getProviders: () => req<Record<string, Provider>>("GET", "/api/providers"),

  listTasks: () => req<Task[]>("GET", "/api/tasks"),
  createTask: (t: TaskIn) => req<Task>("POST", "/api/tasks", t),
  updateTask: (id: number, t: TaskIn) => req<Task>("PUT", `/api/tasks/${id}`, t),
  deleteTask: (id: number) => req<null>("DELETE", `/api/tasks/${id}`),

  listCalls: () => req<Call[]>("GET", "/api/calls"),
  getCall: (id: number) => req<CallDetail>("GET", `/api/calls/${id}`),
  startCall: () => req<Answered>("POST", "/api/calls"),
  acceptCall: (id: number) => req<Answered>("POST", `/api/calls/${id}/accept`),
  declineCall: (id: number) => req<Call>("POST", `/api/calls/${id}/decline`),
  sendCallMessage: (id: number, text: string) => req<{ reply: string }>("POST", `/api/calls/${id}/message`, { text }),
  hangUp: (id: number) => req<Call>("POST", `/api/calls/${id}/hangup`),

  getChat: () => req<Message[]>("GET", "/api/chat"),
  sendChat: (text: string) => req<{ reply: string }>("POST", "/api/chat", { text }),

  getPushKey: () => req<{ key: string }>("GET", "/api/push/key"),
  subscribePush: (sub: PushSubscriptionJSON) => req<{ ok: boolean }>("POST", "/api/push/subscribe", sub),
  testPush: () => req<{ ok: boolean }>("POST", "/api/push/test"),
};
