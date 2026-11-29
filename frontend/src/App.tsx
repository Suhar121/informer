import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { CallProvider, useCalls } from "./CallContext";
import EnableCalls from "./components/EnableCalls";
import IncomingCall from "./components/IncomingCall";
import { IconChat, IconHistory, IconSettings, IconTasks } from "./icons";
import CallScreen from "./pages/CallScreen";
import Calls, { CallDetail } from "./pages/Calls";
import Chat from "./pages/Chat";
import Settings from "./pages/Settings";
import Tasks from "./pages/Tasks";

function Shell() {
  const { toast, connected } = useCalls();
  const onCall = useLocation().pathname.startsWith("/call/");
  return (
    <div className="app">
      {!onCall && <EnableCalls />}
      {!connected && !onCall && (
        <p className="muted small" style={{ margin: "10px 16px 0" }}>
          <span className="status-dot" /> Reconnecting to the app server…
        </p>
      )}
      <Routes>
        <Route path="/" element={<Tasks />} />
        <Route path="/chat" element={<Chat />} />
        <Route path="/calls" element={<Calls />} />
        <Route path="/calls/:id" element={<CallDetail />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/call/:id" element={<CallScreen />} />
      </Routes>
      {!onCall && <IncomingCall />}
      {toast && <div className="toast" role="status">{toast}</div>}
      {!onCall && (
        <nav className="nav">
          <div className="nav-inner">
            <NavLink to="/" end><IconTasks />Schedule</NavLink>
            <NavLink to="/chat"><IconChat />Chat</NavLink>
            <NavLink to="/calls"><IconHistory />Recents</NavLink>
            <NavLink to="/settings"><IconSettings />Settings</NavLink>
          </div>
        </nav>
      )}
    </div>
  );
}

export default function App() {
  return (
    <CallProvider>
      <Shell />
    </CallProvider>
  );
}
