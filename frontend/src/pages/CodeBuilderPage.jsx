/*
  WHAT THIS FILE DOES:
  The Code Builder section. If no project is open, it shows the project picker:
    - "Choose folder…" opens the normal macOS folder window
    - or paste a folder path
    - or click a recent project
  Once a project is open, it shows the full workspace (CodeWorkspace).
*/
import { useEffect, useState } from "react";
import { FolderOpen, FolderGit2, X, ShieldCheck, AlertTriangle } from "lucide-react";
import CodeWorkspace from "../components/code/CodeWorkspace.jsx";
import { forgetProject, listProjects, newCodeChat, openProject, pickFolder } from "../api.js";

export default function CodeBuilderPage() {
  const [project, setProject] = useState(null);
  const [projects, setProjects] = useState([]);
  const [pathInput, setPathInput] = useState("");
  const [error, setError] = useState(null);
  const [picking, setPicking] = useState(false);

  // On first load, reopen the project you last had open.
  useEffect(() => {
    listProjects().then((list) => {
      setProjects(list);
      const lastId = localStorage.getItem("codeProject");
      const last = list.find((p) => p.id === lastId);
      if (last) open(last.path);
    });
  }, []);

  async function open(path) {
    setError(null);
    try {
      const p = await openProject(path);
      setProject(p);
      localStorage.setItem("codeProject", p.id);
    } catch (e) {
      setError(e.message);
    }
  }

  async function choose() {
    setPicking(true);
    try {
      const { path } = await pickFolder();
      if (path) await open(path);
    } finally {
      setPicking(false);
    }
  }

  function close() {
    setProject(null);
    localStorage.removeItem("codeProject");
    listProjects().then(setProjects);
  }

  async function forget(p) {
    await forgetProject(p.id);
    setProjects((list) => list.filter((x) => x.id !== p.id));
  }

  if (project) {
    return (
      <CodeWorkspace
        key={project.id}
        project={project}
        conversationId={project.conversation_id}
        onNewChat={async () => setProject(await newCodeChat(project.id))}
        onSwitchProject={close}
      />
    );
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-xl px-8 py-16">
        <h1 className="text-2xl font-semibold text-zinc-900">Code Builder</h1>
        <p className="mt-1 text-sm text-zinc-500">Pick a project folder. The AI can only work inside that folder.</p>

        <button
          onClick={choose}
          disabled={picking}
          className="mt-8 flex w-full items-center justify-center gap-2 rounded-xl bg-orange-500 py-3 font-medium text-white hover:bg-orange-600 disabled:opacity-60"
        >
          <FolderOpen size={18} /> {picking ? "Waiting for the folder window…" : "Choose folder…"}
        </button>
        <p className="mt-2 text-center text-xs text-zinc-400">
          Tip: in the folder window, click "New Folder" to make a fresh project folder.
        </p>

        <div className="mt-6 flex gap-2">
          <input
            value={pathInput}
            onChange={(e) => setPathInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && pathInput.trim() && open(pathInput.trim())}
            placeholder="…or paste a folder path, e.g. /Users/you/Projects/my-app"
            className="flex-1 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm outline-none focus:border-zinc-400"
          />
          <button
            onClick={() => open(pathInput.trim())}
            disabled={!pathInput.trim()}
            className="rounded-lg border border-zinc-300 px-4 text-sm text-zinc-800 hover:bg-zinc-200 disabled:opacity-40"
          >
            Open
          </button>
        </div>

        {error && (
          <div className="mt-4 flex gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            <AlertTriangle size={16} className="mt-0.5 shrink-0" />
            {error}
          </div>
        )}

        {projects.length > 0 && (
          <div className="mt-10">
            <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Recent projects</h2>
            {projects.map((p) => (
              <div key={p.id} className="group flex items-center gap-3 rounded-lg px-3 py-2 hover:bg-zinc-100">
                <FolderGit2 size={16} className="shrink-0 text-orange-600" />
                <button onClick={() => open(p.path)} className="min-w-0 flex-1 text-left">
                  <div className="text-sm text-zinc-800">{p.name}</div>
                  <div className="truncate text-xs text-zinc-400">{p.path}</div>
                </button>
                <button
                  onClick={() => forget(p)}
                  title="Remove from this list (the folder is not deleted)"
                  className="rounded p-1 text-zinc-400 opacity-0 hover:text-zinc-700 group-hover:opacity-100"
                >
                  <X size={14} />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="mt-10 flex gap-3 rounded-xl border border-zinc-200 bg-white shadow-sm p-4 text-xs leading-relaxed text-zinc-600">
          <ShieldCheck size={18} className="shrink-0 text-emerald-600" />
          <div>
            <p className="mb-1 font-medium text-zinc-800">How you stay in control</p>
            Every file the AI wants to change is shown as a before/after diff, and every command is shown before it runs.
            Nothing happens until you click Approve. Commands run in a macOS sandbox that blocks writing anywhere outside
            the project folder.
          </div>
        </div>
      </div>
    </div>
  );
}
