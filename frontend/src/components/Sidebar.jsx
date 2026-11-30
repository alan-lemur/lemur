/*
  WHAT THIS FILE DOES:
  The navigation bar on the far left: the Lemur logo, then one big icon per
  section. Clicking an icon tells App.jsx to switch sections (via the onChange "prop").

  Lemur's look: big icons are BLACK; the section you're in becomes a black
  pill with an ORANGE icon.

  "Props" are the inputs a component receives from its parent, like
  arguments to a function. Here: current (which section is open) and
  onChange (what to call when you click a different one).

  At the bottom: a red EMERGENCY STOP button (same as pressing ⌘ + .), which
  stops everything running, and a shield that shows when Safe mode is on.
*/
import { House, MessageSquare, Code2, Workflow, GraduationCap, Settings, ScrollText, OctagonX, ShieldCheck } from "lucide-react";
import LemurLogo from "./LemurLogo.jsx";

const SECTIONS = [
  { id: "home", label: "Home", icon: House },
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "code", label: "Code Builder", icon: Code2 },
  { id: "canvas", label: "Assembly Line", icon: Workflow },
  { id: "train", label: "Train", icon: GraduationCap },
  { id: "activity", label: "Activity", icon: ScrollText },
];

export default function Sidebar({ current, onChange, safeMode, onEmergencyStop }) {
  return (
    <nav className="flex w-[76px] shrink-0 flex-col items-center gap-1.5 border-r border-zinc-300/70 bg-[#DCDCDF] py-3">
      {/* App logo: the lemur on an orange tile */}
      <div title="Lemur" className="mb-3 grid h-11 w-11 place-items-center rounded-xl bg-orange-500 shadow-md shadow-orange-900/20">
        <LemurLogo size={32} />
      </div>

      {SECTIONS.map((s) => (
        <NavButton key={s.id} section={s} active={current === s.id} onClick={() => onChange(s.id)} />
      ))}

      {/* Push the rest to the bottom */}
      <div className="flex-1" />
      {safeMode && (
        <button
          onClick={() => onChange("settings")}
          title="Safe mode is ON: no commands, no internet, no plugins. Click to change it in Settings."
          className="mb-1 flex w-[66px] flex-col items-center gap-0.5 rounded-xl bg-emerald-100 py-1.5 text-[10px] font-semibold text-emerald-800"
        >
          <ShieldCheck size={18} /> Safe mode
        </button>
      )}
      <button
        onClick={onEmergencyStop}
        title="Emergency Stop (⌘ + .): stop every command, Assembly Line run, training, and AI reply right now"
        className="mb-1 flex w-[66px] flex-col items-center gap-0.5 rounded-xl bg-red-600 py-1.5 text-[10px] font-semibold text-white shadow-md shadow-red-900/20 hover:bg-red-700 active:scale-95"
      >
        <OctagonX size={20} /> Stop all
      </button>
      <NavButton
        section={{ id: "settings", label: "Settings", icon: Settings }}
        active={current === "settings"}
        onClick={() => onChange("settings")}
      />
    </nav>
  );
}

function NavButton({ section, active, onClick }) {
  const Icon = section.icon;
  return (
    <button
      onClick={onClick}
      title={section.label}
      className={`flex w-[66px] flex-col items-center gap-1 rounded-xl py-2 text-[10px] font-medium transition-colors ${
        active ? "bg-zinc-950 text-white shadow-md shadow-black/20" : "text-zinc-950 hover:bg-zinc-950/10"
      }`}
    >
      <Icon size={22} strokeWidth={2.2} className={active ? "text-orange-500" : "text-zinc-950"} />
      <span className="text-center leading-tight">{section.label}</span>
    </button>
  );
}
