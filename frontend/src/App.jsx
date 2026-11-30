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
import LoginScreen from "./components/LoginScreen.jsx";
import { getAuthStatus } from "./api.js";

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
  // Remember which section is open, even after a page refresh.
  const [section, setSection] = useState(() => localStorage.getItem("section") || "chat");

  function changeSection(next) {
    setSection(next);
    localStorage.setItem("section", next);
  }

  if (!auth) return null; // a split second while we ask the backend
  if (!auth.logged_in) return <LoginScreen status={auth} onDone={refreshAuth} />;

  return (
    <div className="flex h-full">
      <Sidebar current={section} onChange={changeSection} />
      <main className="flex-1 min-w-0">
        {section === "chat" && <ChatPage />}
        {section === "code" && <CodeBuilderPage />}
        {section === "canvas" && <AssemblyLinePage />}
        {section === "train" && <TrainPage />}
        {section === "settings" && <SettingsPage />}
      </main>
    </div>
  );
}
