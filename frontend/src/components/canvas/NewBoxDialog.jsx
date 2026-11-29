/*
  WHAT THIS FILE DOES:
  The pop-up window behind the "+ New Context" button. You pick:
    - a name for the box
    - its type: Chat (a normal AI chat) or Code (a Code Builder session)
    - for Code boxes: which project folder it works in
  Then it asks the backend to set up the box's chat and hands the result back
  to the canvas, which places the box on the board.
*/
import { useEffect, useState } from "react";
import { MessageSquare, Code2, FolderOpen, FolderGit2, X, Loader2 } from "lucide-react";
import { createBox, listProjects, pickFolder } from "../../api.js";

export default function NewBoxDialog({ onCreated, onClose }) {
  const [kind, setKind] = useState("chat");
  const [name, setName] = useState("");
  const [projects, setProjects] = useState([]);
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    listProjects().then(setProjects).catch(() => {});
  }, []);

  // Close with the Esc key.
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function choose() {
    const r = await pickFolder();
    if (r.path) setPath(r.path);
  }

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const fallback = kind === "chat" ? "New chat" : path.split("/").pop() || "Code";
      const box = await createBox(kind, name.trim() || fallback, kind === "code" ? path : null);
      onCreated(box);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  const canCreate = !busy && (kind === "chat" || path.trim());

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-6 backdrop-blur-sm">
      <div onClick={(e) => e.stopPropagation()} className="w-full max-w-md rounded-2xl border border-zinc-200 bg-[#FFFFFF] p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-zinc-900">New context box</h2>
          <button onClick={onClose} className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
            <X size={16} />
          </button>
        </div>

        <label className="mb-1 block text-xs font-medium text-zinc-600">Name</label>
        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && canCreate && create()}
          placeholder={kind === "chat" ? "e.g. Research ideas" : "e.g. Build the website"}
          className="mb-4 w-full rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm outline-none focus:border-zinc-400"
        />

        <label className="mb-1 block text-xs font-medium text-zinc-600">Type</label>
        <div className="mb-4 grid grid-cols-2 gap-2">
          <TypeCard
            active={kind === "chat"}
            onClick={() => setKind("chat")}
            icon={MessageSquare}
            title="Chat"
            text="A normal AI chat with its own files."
            color="orange"
          />
          <TypeCard
            active={kind === "code"}
            onClick={() => setKind("code")}
            icon={Code2}
            title="Code"
            text="A Code Builder session on a project folder."
            color="sky"
          />
        </div>

        {kind === "code" && (
          <div className="mb-4">
            <label className="mb-1 block text-xs font-medium text-zinc-600">Project folder</label>
            <div className="flex gap-2">
              <input
                value={path}
                onChange={(e) => setPath(e.target.value)}
                placeholder="/Users/you/Projects/my-app"
                className="min-w-0 flex-1 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs outline-none focus:border-zinc-400"
              />
              <button onClick={choose} className="flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 text-xs text-zinc-800 hover:bg-zinc-200">
                <FolderOpen size={13} /> Choose…
              </button>
            </div>
            {projects.length > 0 && (
              <div className="mt-2 max-h-32 overflow-y-auto">
                {projects.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => setPath(p.path)}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs ${
                      path === p.path ? "bg-sky-500/15 text-sky-800" : "text-zinc-600 hover:bg-zinc-100"
                    }`}
                  >
                    <FolderGit2 size={12} className="shrink-0" />
                    <span className="font-medium">{p.name}</span>
                    <span className="truncate text-zinc-400">{p.path}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {error && <p className="mb-3 rounded-lg bg-red-50 p-2.5 text-xs text-red-800">{error}</p>}

        <button
          onClick={create}
          disabled={!canCreate}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-orange-500 py-2.5 text-sm font-medium text-white hover:bg-orange-600 disabled:bg-zinc-200 disabled:text-zinc-400"
        >
          {busy && <Loader2 size={14} className="animate-spin" />} Create box
        </button>
      </div>
    </div>
  );
}

function TypeCard({ active, onClick, icon: Icon, title, text, color }) {
  const on = color === "orange" ? "border-orange-500/70 bg-orange-500/10" : "border-sky-500/70 bg-sky-500/10";
  const iconColor = color === "orange" ? "text-orange-600" : "text-sky-700";
  return (
    <button
      onClick={onClick}
      className={`rounded-xl border p-3 text-left transition-colors ${active ? on : "border-zinc-200 hover:border-zinc-300"}`}
    >
      <Icon size={18} className={iconColor} />
      <div className="mt-1.5 text-sm font-medium text-zinc-900">{title}</div>
      <div className="mt-0.5 text-[11px] leading-snug text-zinc-500">{text}</div>
    </button>
  );
}
