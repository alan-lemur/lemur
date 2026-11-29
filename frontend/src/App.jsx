/*
  WHAT THIS FILE DOES:
  The overall layout of the app: the navigation bar on the far left, and
  whichever section you've picked filling the rest of the screen.

  A "component" in React is a reusable piece of the page, written as a
  function that returns what to draw. <Sidebar /> and <ChatPage /> are components.
  "State" (useState) is data a component remembers. When it changes,
  React redraws that part of the page automatically.
*/
import { useState } from "react";
import Sidebar from "./components/Sidebar.jsx";
import ChatPage from "./pages/ChatPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";
import CodeBuilderPage from "./pages/CodeBuilderPage.jsx";
import AssemblyLinePage from "./pages/AssemblyLinePage.jsx";
import TrainPage from "./pages/TrainPage.jsx";

export default function App() {
  // Remember which section is open, even after a page refresh.
  const [section, setSection] = useState(() => localStorage.getItem("section") || "chat");

  function changeSection(next) {
    setSection(next);
    localStorage.setItem("section", next);
  }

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
