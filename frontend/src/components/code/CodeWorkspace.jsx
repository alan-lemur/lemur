/*
  WHAT THIS FILE DOES:
  One open Code Builder project, laid out like a mini code editor app:

     ┌──────────┬──────────────────────┬──────────────┐
     │ File     │  Code editor         │  AI chat     │
     │ tree     ├──────────────────────┤              │
     │          │  Terminal            │              │
     └──────────┴──────────────────────┴──────────────┘

  It keeps track of which file is open and passes things between the pieces
  (e.g. when the AI's approved change edits the open file, the editor reloads).
  It's its own component so the Assembly Line canvas reuses it for Code boxes.

  Props:
    project         - the project ({id, name, path, ...})
    conversationId  - which AI chat to show in the right panel
    onNewChat       - called when "New chat" is clicked in the AI panel
    onSwitchProject - (optional) shows a "Switch project" button

  The "Undo last AI change" button in the project bar puts the folder back the way it
  was right before the most recent AI change you approved (see backend/code_tools/snapshots.py).
*/
import { useCallback, useEffect, useState } from "react";
import { FolderGit2, ArrowLeftRight, Undo2 } from "lucide-react";
import FileTree from "./FileTree.jsx";
import CodeEditor from "./CodeEditor.jsx";
import AgentChat from "./AgentChat.jsx";
import TerminalPanel, { useTerminal } from "./TerminalPanel.jsx";
import { getProjectTree, readProjectFile, saveProjectFile, getUndoInfo, undoLastAiChange } from "../../api.js";

export default function CodeWorkspace({ project, conversationId, onNewChat, onSwitchProject }) {
  const [tree, setTree] = useState([]);
  const [openPath, setOpenPath] = useState(() => localStorage.getItem(`openFile:${project.id}`));
  const [content, setContent] = useState(""); // what's in the editor now
  const [saved, setSaved] = useState(""); // what's on disk (to know if there are unsaved edits)
  const [fileError, setFileError] = useState(null);
  const [notice, setNotice] = useState(null);
  const terminal = useTerminal();

  const dirty = content !== saved;

  const refreshTree = useCallback(() => {
    getProjectTree(project.id).then(setTree).catch((e) => setNotice(e.message));
  }, [project.id]);

  useEffect(refreshTree, [refreshTree]);

  async function openFile(path) {
    if (dirty && !confirm(`You have unsaved changes in ${openPath}. Discard them?`)) return;
    setOpenPath(path);
    localStorage.setItem(`openFile:${project.id}`, path);
    try {
      const r = await readProjectFile(project.id, path);
      setContent(r.content);
      setSaved(r.content);
      setFileError(null);
    } catch (e) {
      setFileError(e.message);
    }
  }

  // Re-open the last file you had open in this project.
  useEffect(() => {
    if (openPath) openFile(openPath);
  }, [project.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function save() {
    if (!openPath || !dirty) return;
    try {
      await saveProjectFile(project.id, openPath, content);
      setSaved(content);
      refreshTree();
    } catch (e) {
      setNotice(`Couldn't save: ${e.message}`);
    }
  }

  async function newFile() {
    const name = prompt("New file name (e.g. main.py or src/utils.js):");
    if (!name?.trim()) return;
    try {
      await saveProjectFile(project.id, name.trim(), "");
      refreshTree();
      setSaved(content); // so openFile doesn't ask about unsaved changes for this switch
      openFile(name.trim());
    } catch (e) {
      setNotice(e.message);
    }
  }

  // What "Undo last AI change" would undo (null = nothing to undo).
  const [undoNext, setUndoNext] = useState(null);
  const refreshUndo = useCallback(() => {
    getUndoInfo(project.id).then((r) => setUndoNext(r.next)).catch(() => {});
  }, [project.id]);
  useEffect(refreshUndo, [refreshUndo]);

  async function undo() {
    if (!undoNext) return;
    const warning = dirty ? "\n\nYou have unsaved edits in the editor. They'll be kept in the editor, not saved." : "";
    if (!window.confirm(`Undo the last AI change?\n\n"${undoNext.label}"\n\nFiles go back to how they were just before it. Files it created are moved to .lemur_trash, not deleted.${warning}`)) return;
    try {
      const r = await undoLastAiChange(project.id);
      const bits = [];
      if (r.restored.length) bits.push(`restored ${r.restored.join(", ")}`);
      if (r.trashed.length) bits.push(`moved ${r.trashed.join(", ")} to .lemur_trash`);
      setNotice(`Undid "${r.label}": ${bits.join("; ") || "no files had changed"}.`);
      setUndoNext(r.next);
      onFilesChanged([]);
    } catch (e) {
      setNotice(e.message);
    }
  }

  // Called after approved AI changes or commands.
  async function onFilesChanged(paths) {
    refreshTree();
    refreshUndo();
    if (openPath && (paths.length === 0 || paths.includes(openPath))) {
      try {
        const r = await readProjectFile(project.id, openPath);
        if (r.content === saved) return;
        if (dirty) {
          setNotice(`${openPath} was changed on disk, but you have unsaved edits, so the editor wasn't reloaded.`);
        } else {
          setContent(r.content);
          setSaved(r.content);
        }
      } catch {
        /* the file may have been deleted by a command */
      }
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* Project bar */}
      <header className="flex h-11 shrink-0 items-center gap-3 border-b border-zinc-200/80 px-4">
        <FolderGit2 size={16} className="text-orange-600" />
        <span className="font-medium text-zinc-900">{project.name}</span>
        <span className="truncate text-xs text-zinc-400">{project.path}</span>
        <div className="flex-1" />
        <button
          onClick={undo}
          disabled={!undoNext}
          title={undoNext ? `Undo: ${undoNext.label}` : "Nothing to undo yet"}
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900 disabled:opacity-40 disabled:hover:bg-transparent"
        >
          <Undo2 size={13} /> Undo last AI change
        </button>
        {onSwitchProject && (
          <button onClick={onSwitchProject} className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900">
            <ArrowLeftRight size={13} /> Switch project
          </button>
        )}
      </header>

      {notice && (
        <div className="flex shrink-0 items-center justify-between bg-amber-50 px-4 py-1.5 text-xs text-amber-800">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} className="text-amber-600 hover:text-amber-800">dismiss</button>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        <aside className="w-56 shrink-0 border-r border-zinc-200/80 bg-[#F4F4F5]">
          <FileTree tree={tree} openPath={openPath} onOpen={openFile} onRefresh={refreshTree} onNewFile={newFile} />
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1">
            <CodeEditor path={openPath} value={content} dirty={dirty} error={fileError} onChange={setContent} onSave={save} />
          </div>
          <TerminalPanel projectId={project.id} terminal={terminal} onCommandDone={() => onFilesChanged([])} />
        </section>

        <aside className="w-[400px] shrink-0 border-l border-zinc-200/80 bg-[#F4F4F5]">
          <AgentChat
            project={project}
            conversationId={conversationId}
            openFile={fileError ? null : openPath}
            onNewChat={onNewChat}
            onFilesChanged={onFilesChanged}
            terminal={terminal}
          />
        </aside>
      </div>
    </div>
  );
}
