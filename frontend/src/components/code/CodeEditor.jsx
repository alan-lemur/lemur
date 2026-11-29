/*
  WHAT THIS FILE DOES:
  The code editor in the middle of the Code Builder, built on CodeMirror
  (the same editor many websites use). It colors code based on the file type,
  shows line numbers, and saves with ⌘S or the Save button.

  Your own edits here don't need approval: approval is only for changes the AI makes.
*/
import CodeMirror from "@uiw/react-codemirror";
import { javascript } from "@codemirror/lang-javascript";
import { python } from "@codemirror/lang-python";
import { html } from "@codemirror/lang-html";
import { css } from "@codemirror/lang-css";
import { json } from "@codemirror/lang-json";
import { markdown } from "@codemirror/lang-markdown";
import { java } from "@codemirror/lang-java";
import { Save, FileCode2 } from "lucide-react";

// Pick syntax coloring from the file extension.
function languageFor(path) {
  const ext = path.split(".").pop().toLowerCase();
  if (["js", "jsx", "mjs", "cjs"].includes(ext)) return [javascript({ jsx: true })];
  if (["ts", "tsx"].includes(ext)) return [javascript({ jsx: true, typescript: true })];
  if (ext === "py") return [python()];
  if (["html", "htm"].includes(ext)) return [html()];
  if (ext === "css") return [css()];
  if (ext === "json") return [json()];
  if (["md", "markdown"].includes(ext)) return [markdown()];
  if (ext === "java") return [java()];
  return [];
}

export default function CodeEditor({ path, value, dirty, error, onChange, onSave }) {
  if (!path) {
    return (
      <div className="grid h-full place-items-center text-center text-sm text-zinc-400">
        <div>
          <FileCode2 size={30} className="mx-auto mb-2" />
          Pick a file on the left to view or edit it.
        </div>
      </div>
    );
  }

  // ⌘S (or Ctrl+S) saves instead of opening the browser's "save page" window.
  function onKeyDown(e) {
    if ((e.metaKey || e.ctrlKey) && e.key === "s") {
      e.preventDefault();
      onSave();
    }
  }

  return (
    <div className="flex h-full flex-col" onKeyDown={onKeyDown}>
      <div className="flex h-10 shrink-0 items-center gap-2 border-b border-zinc-200/80 px-3">
        <span className="flex-1 truncate text-sm text-zinc-800">
          {path}
          {dirty && <span className="ml-2 text-xs text-amber-600">● unsaved</span>}
        </span>
        <button
          onClick={onSave}
          disabled={!dirty}
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-zinc-700 hover:bg-zinc-200 disabled:text-zinc-400 disabled:hover:bg-transparent"
        >
          <Save size={13} /> Save
        </button>
      </div>
      {error ? (
        <p className="p-4 text-sm text-amber-700">{error}</p>
      ) : (
        <div className="min-h-0 flex-1 overflow-hidden text-[13px]">
          <CodeMirror
            value={value}
            height="100%"
            theme="light"
            extensions={languageFor(path)}
            onChange={onChange}
            className="h-full"
          />
        </div>
      )}
    </div>
  );
}
