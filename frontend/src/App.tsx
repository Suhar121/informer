import { NavLink, Route, Routes } from "react-router-dom";
import EnableCalls from "./components/EnableCalls";
import { IconChat, IconHistory, IconSettings, IconTasks } from "./icons";
import Settings from "./pages/Settings";
import Tasks from "./pages/Tasks";

export default function App() {
  return (
    <div className="app">
      <EnableCalls />
      <Routes>
        <Route path="/" element={<Tasks />} />
        <Route path="/settings" element={<Settings />} />
      </Routes>
      <nav className="nav">
        <div className="nav-inner">
          <NavLink to="/" end><IconTasks />Tasks</NavLink>
          <NavLink to="/chat"><IconChat />Chat</NavLink>
          <NavLink to="/calls"><IconHistory />Calls</NavLink>
          <NavLink to="/settings"><IconSettings />Settings</NavLink>
        </div>
      </nav>
    </div>
  );
}
