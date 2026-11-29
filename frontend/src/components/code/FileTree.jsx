/*
  WHAT THIS FILE DOES:
  The file tree on the left side of the Code Builder: every file and folder in
  your project (big auto-generated folders like node_modules are hidden).
  Click a folder to open/close it, click a file to open it in the editor.
*/
import { useState } from "react";
import { ChevronRight, Folder, FolderOpen, FileText, RefreshCw, FilePlus } from "lucide-react";

export default function FileTree({ tree, openPath, onOpen, onRefresh, onNewFile }) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-10 shrink-0 items-center justify-between border-b border-zinc-200/80 px-3">
        <span className="text-xs font-medium uppercase tracking-wide text-zinc-500">Files</span>
        <div className="flex gap-0.5">
          <button onClick={onNewFile} title="New file" className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
            <FilePlus size={14} />
          </button>
          <button onClick={onRefresh} title="Refresh" className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
            <RefreshCw size={13} />
          </button>
        </div>
      </div>
      <div className="flex-1 overflow-auto py-1 text-[13px]">
        {tree.length === 0 ? (
          <p className="px-3 py-2 text-xs text-zinc-400">This folder is empty. Ask the AI to create something!</p>
        ) : (
          tree.map((item) => <Node key={item.path} item={item} depth={0} openPath={openPath} onOpen={onOpen} />)
        )}
      </div>
    </div>
  );
}

function Node({ item, depth, openPath, onOpen }) {
  // Folders start open if the open file is inside them.
  const [expanded, setExpanded] = useState(() => openPath?.startsWith(item.path + "/") ?? false);
  const pad = { paddingLeft: 8 + depth * 12 };

  if (item.type === "dir") {
    return (
      <div>
        <button onClick={() => setExpanded(!expanded)} style={pad} className="flex w-full items-center gap-1 py-[3px] pr-2 text-left text-zinc-700 hover:bg-zinc-200/60">
          <ChevronRight size={12} className={`shrink-0 text-zinc-500 transition-transform ${expanded ? "rotate-90" : ""}`} />
          {expanded ? <FolderOpen size={14} className="shrink-0 text-sky-600/80" /> : <Folder size={14} className="shrink-0 text-sky-600/80" />}
          <span className="truncate">{item.name}</span>
        </button>
        {expanded && item.children.map((c) => <Node key={c.path} item={c} depth={depth + 1} openPath={openPath} onOpen={onOpen} />)}
      </div>
    );
  }
  const active = item.path === openPath;
  return (
    <button
      onClick={() => onOpen(item.path)}
      style={{ paddingLeft: 8 + depth * 12 + 16 }}
      className={`flex w-full items-center gap-1.5 py-[3px] pr-2 text-left ${active ? "bg-orange-500/15 text-zinc-950" : "text-zinc-600 hover:bg-zinc-200/60 hover:text-zinc-800"}`}
    >
      <FileText size={13} className="shrink-0 text-zinc-500" />
      <span className="truncate">{item.name}</span>
    </button>
  );
}
