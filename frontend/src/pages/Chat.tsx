import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText, type Message } from "../api";
import { useCalls } from "../CallContext";
import { IconPhone, IconSend } from "../icons";

export default function Chat() {
  const [msgs, setMsgs] = useState<Pick<Message, "role" | "content">[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [calling, setCalling] = useState(false);
  const { settings } = useCalls();
  const navigate = useNavigate();
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.getChat().then(setMsgs).catch((e) => setError(errorText(e)));
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" }); // returns a Promise in newer Chrome: never return it
  }, [msgs, busy]);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t || busy) return;
    setText("");
    setError("");
    setMsgs((m) => [...m, { role: "user", content: t }]);
    setBusy(true);
    try {
      const { reply } = await api.sendChat(t);
      setMsgs((m) => [...m, { role: "assistant", content: reply }]);
    } catch (err) {
      setError(errorText(err));
    }
    setBusy(false);
  };

  const call = async () => {
    setCalling(true);
    try {
      const answered = await api.startCall();
      navigate(`/call/${answered.call.id}`, { state: { answered } });
    } catch (err) {
      setError(errorText(err));
      setCalling(false);
    }
  };

  return (
    <div className="page" style={{ paddingBottom: 150 }}>
      <div className="page-head">
        <h1>{settings?.agent_name || "Chat"}</h1>
        <button className="btn primary row" style={{ gap: 6 }} onClick={call} disabled={calling}>
          <IconPhone className="" /> {calling ? "Calling…" : "Call"}
        </button>
      </div>
      {msgs.length === 0 && !error && <div className="empty">Say hi, or tap Call to talk by voice.</div>}
      <div className="chat">
        {msgs.map((m, i) => <div key={i} className={`bubble ${m.role}`}>{m.content}</div>)}
        {busy && <div className="bubble assistant muted">…</div>}
        <div ref={bottom} />
      </div>
      {error && <p className="error" style={{ marginTop: 12 }}>{error}</p>}
      <div className="composer">
        <form onSubmit={send}>
          <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="Message" />
          <button className="btn primary icon" aria-label="Send" disabled={busy}><IconSend /></button>
        </form>
      </div>
    </div>
  );
}
