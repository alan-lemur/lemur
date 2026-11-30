/*
  WHAT THIS FILE DOES:
  The overall layout of the app: the navigation bar on the far left, and
  whichever section you've picked filling the rest of the screen.

  A "component" in React is a reusable piece of the page, written as a
  function that returns what to draw. <Sidebar /> and <ChatPage /> are components.
  "State" (useState) is data a component remembers. When it changes,
  React redraws that part of the page automatically.
*/
import { useEffect, useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatPage from "./pages/ChatPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";
import CodeBuilderPage from "./pages/CodeBuilderPage.jsx";
import AssemblyLinePage from "./pages/AssemblyLinePage.jsx";
import TrainPage from "./pages/TrainPage.jsx";
import ActivityPage from "./pages/ActivityPage.jsx";
import HomePage from "./pages/HomePage.jsx";
import LoginScreen from "./components/LoginScreen.jsx";
import { getAuthStatus, emergencyStop, getSafeMode, abortPageRequests } from "./api.js";

export default function App() {
  // Login state from the backend: null = still checking.
  const [auth, setAuth] = useState(null);
  const refreshAuth = () => getAuthStatus().then(setAuth).catch(() => setAuth({ has_password: true, logged_in: false }));

  useEffect(() => {
    refreshAuth();
    // api.js fires this whenever the server answers "please log in".
    window.addEventListener("lemur:logged-out", refreshAuth);
    return () => window.removeEventListener("lemur:logged-out", refreshAuth);
  }, []);
  // Safe mode on/off (backend/safety.py). Settings fires "lemur:safe-mode" when it changes.
  const [safeMode, setSafeMode] = useState(false);
  const refreshSafeMode = () => getSafeMode().then((r) => setSafeMode(r.on)).catch(() => {});
  useEffect(() => {
    window.addEventListener("lemur:safe-mode", refreshSafeMode);
    return () => window.removeEventListener("lemur:safe-mode", refreshSafeMode);
  }, []);
  useEffect(() => {
    if (auth?.logged_in) refreshSafeMode();
  }, [auth?.logged_in]);

  // EMERGENCY STOP: the sidebar button, or ⌘ + . (Command + period, the classic Mac "stop" keys).
  const [toast, setToast] = useState(null);
  async function stopEverything() {
    try {
      const { stopped } = await emergencyStop();
      const parts = [];
      if (stopped.commands) parts.push(`${stopped.commands} command(s)`);
      if (stopped.runs) parts.push(`${stopped.runs} Assembly Line run(s)`);
      if (stopped.training) parts.push("training");
      setToast(`Emergency Stop: stopped ${parts.length ? parts.join(", ") : "everything"} and any AI replies in progress.`);
    } catch (e) {
      setToast(`Emergency Stop: ${e.message}`);
    }
    setTimeout(() => setToast(null), 5000);
  }
  useEffect(() => {
    function onKey(e) {
      if (e.metaKey && e.key === ".") {
        e.preventDefault();
        stopEverything();
      }
    }
    window.addEventListener("keydown", onKey);
    // The menu-bar icon's Emergency Stop (desktop/launcher.py) stops the backend itself,
    // then sends this so the page cancels its own requests too.
    window.addEventListener("lemur:abort-requests", abortPageRequests);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("lemur:abort-requests", abortPageRequests);
    };
  }, []);

  // Lemur opens on Home. While it's open, the current section survives a page refresh
  // (sessionStorage is forgotten when the window closes; localStorage would not be).
  const [section, setSection] = useState(() => sessionStorage.getItem("section") || "home");

  function changeSection(next) {
    setSection(next);
    sessionStorage.setItem("section", next);
  }

  // Other parts of the app can switch sections (e.g. Chat's "Open in Assembly Line").
  useEffect(() => {
    const go = (e) => changeSection(e.detail);
    window.addEventListener("lemur:navigate", go);
    return () => window.removeEventListener("lemur:navigate", go);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Home's "pick up where you left off": open that chat in the Chat section.
  function openChat(id) {
    localStorage.setItem("activeChat", id); // ChatPage reads this when it opens
    changeSection("chat");
  }

  if (!auth) return null; // a split second while we ask the backend
  if (!auth.logged_in) return <LoginScreen status={auth} onDone={refreshAuth} />;

  return (
    <div className="flex h-full">
      <Sidebar current={section} onChange={changeSection} safeMode={safeMode} onEmergencyStop={stopEverything} />
      <main className="flex min-w-0 flex-1 flex-col">
        {safeMode && (
          <div className="shrink-0 bg-emerald-700 px-4 py-1 text-center text-xs font-medium text-white">
            Safe mode is ON: no commands, no internet (cloud models off), no plugins. Turn it off in Settings.
          </div>
        )}
        {toast && (
          <div className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-lg bg-zinc-950 px-4 py-2.5 text-sm text-white shadow-lg">{toast}</div>
        )}
        <div className="min-h-0 flex-1">
          {section === "home" && <HomePage onOpenChat={openChat} onNavigate={changeSection} />}
          {section === "chat" && <ChatPage />}
          {section === "code" && <CodeBuilderPage />}
          {section === "canvas" && <AssemblyLinePage />}
          {section === "train" && <TrainPage />}
          {section === "activity" && <ActivityPage />}
          {section === "settings" && <SettingsPage />}
        </div>
      </main>
    </div>
  );
}
