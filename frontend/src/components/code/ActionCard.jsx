/*
  WHAT THIS FILE DOES:
  Draws one thing the AI asked to do, inside its chat message:
    - Read a file / look at a folder  -> a small line (these happen automatically)
    - Write a file                    -> a card with the before/after diff + Approve / Reject
    - Run a command                   -> a card with the command + Run / Reject, then its output
  Nothing in a write/command card happens until you click Approve.
*/
import { useState } from "react";
import { BookOpen, FolderOpen, FilePlus2, FilePen, TerminalSquare, Check, X, AlertTriangle, ChevronRight, Loader2 } from "lucide-react";
import DiffView, { diffStats } from "./DiffView.jsx";
import { stripAnsi } from "./agentText.js";

export default function ActionCard({ action, onDecide, busy }) {
  if (!action) return null;
  if (action.type === "read_file" || action.type === "list_files") return <ReadLine action={action} />;
  if (action.type === "write_file") return <WriteCard action={action} onDecide={onDecide} busy={busy} />;
  if (action.type === "run_command") return <CommandCard action={action} onDecide={onDecide} busy={busy} />;
  return null;
}

// A small line for automatic, read-only actions. Click to see what the AI saw.
function ReadLine({ action }) {
  const [open, setOpen] = useState(false);
  const Icon = action.type === "read_file" ? BookOpen : FolderOpen;
  const label = action.type === "read_file" ? `Read ${action.path}` : `Looked in ${action.path === "." ? "the project folder" : action.path}`;
  const failed = action.status === "error";
  return (
    <div className="my-1.5">
      <button
        onClick={() => setOpen(!open)}
        className={`flex items-center gap-1.5 rounded-md px-2 py-1 text-xs ${failed ? "text-red-700" : "text-zinc-600"} hover:bg-zinc-200/70`}
      >
        <ChevronRight size={12} className={`transition-transform ${open ? "rotate-90" : ""}`} />
        <Icon size={13} />
        {label}
        {failed && <span>(failed)</span>}
      </button>
      {open && (
        <pre className="ml-6 mt-1 max-h-60 overflow-auto rounded-md border border-zinc-200 bg-zinc-50 p-2 text-[11px] text-zinc-600">
          {action.output}
        </pre>
      )}
    </div>
  );
}

function StatusBadge({ action }) {
  const map = {
    pending: ["Waiting for you", "bg-amber-500/15 text-amber-700"],
    approved: [action.type === "run_command" ? "Ran" : "Applied", "bg-emerald-500/15 text-emerald-700"],
    rejected: ["Rejected", "bg-zinc-300/50 text-zinc-600"],
    error: ["Error", "bg-red-500/15 text-red-700"],
  };
  const [text, cls] = map[action.status] || [action.status, ""];
  return <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${cls}`}>{text}</span>;
}

function DecisionButtons({ action, onDecide, busy, approveLabel }) {
  if (action.status !== "pending") return null;
  return (
    <div className="flex gap-2 border-t border-zinc-200 px-3 py-2">
      <button
        disabled={busy}
        onClick={() => onDecide(action, true)}
        className="flex items-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
      >
        {busy ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} {approveLabel}
      </button>
      <button
        disabled={busy}
        onClick={() => onDecide(action, false)}
        className="flex items-center gap-1.5 rounded-md border border-zinc-300 px-3 py-1.5 text-xs text-zinc-700 hover:bg-zinc-200 disabled:opacity-50"
      >
        <X size={13} /> Reject
      </button>
    </div>
  );
}

function WriteCard({ action, onDecide, busy }) {
  const isNew = action.old_content == null;
  const [open, setOpen] = useState(action.status === "pending");
  const { added, removed } = diffStats(action.old_content, action.new_content);
  const Icon = isNew ? FilePlus2 : FilePen;
  return (
    <div className={`my-2 overflow-hidden rounded-lg border ${action.status === "pending" ? "border-amber-300/60" : "border-zinc-200"} bg-[#FFFFFF]`}>
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-zinc-100">
        <ChevronRight size={13} className={`text-zinc-500 transition-transform ${open ? "rotate-90" : ""}`} />
        <Icon size={14} className="text-orange-700" />
        <span className="flex-1 truncate text-xs">
          <span className="text-zinc-600">{isNew ? "Create " : "Edit "}</span>
          <span className="font-medium text-zinc-900">{action.path}</span>
        </span>
        {added + removed === 0 && !isNew ? (
          <span className="text-[11px] text-zinc-500">no changes</span>
        ) : (
          <>
            <span className="text-[11px] text-emerald-600">+{added}</span>
            <span className="text-[11px] text-red-600">-{removed}</span>
          </>
        )}
        <StatusBadge action={action} />
      </button>
      {open && (
        <div className="border-t border-zinc-200">
          <DiffView before={action.old_content} after={action.new_content} />
        </div>
      )}
      {action.status === "error" && <p className="border-t border-zinc-200 px-3 py-2 text-xs text-red-700">{action.output}</p>}
      <DecisionButtons action={action} onDecide={onDecide} busy={busy} approveLabel={isNew ? "Approve & create" : "Approve & save"} />
    </div>
  );
}

function CommandCard({ action, onDecide, busy }) {
  const [showOutput, setShowOutput] = useState(false);
  const ran = action.status === "approved";
  const failed = ran && action.exit_code !== 0;
  return (
    <div className={`my-2 overflow-hidden rounded-lg border ${action.status === "pending" ? "border-amber-300/60" : "border-zinc-200"} bg-[#FFFFFF]`}>
      <div className="flex items-center gap-2 px-3 py-2">
        <TerminalSquare size={14} className="text-orange-700" />
        <span className="flex-1 text-xs text-zinc-600">Run a command</span>
        {ran && (
          <span className={`text-[11px] ${failed ? "text-red-600" : "text-emerald-600"}`}>
            {failed ? `failed (exit ${action.exit_code})` : "succeeded"}
          </span>
        )}
        <StatusBadge action={action} />
      </div>
      <pre className="mx-3 mb-2 overflow-x-auto rounded-md bg-zinc-950 px-3 py-2 font-mono text-[12px] text-zinc-100">
        <span className="select-none text-zinc-500">$ </span>
        {action.command}
      </pre>
      {action.warnings?.length > 0 && action.status === "pending" && (
        <div className="mx-3 mb-2 flex gap-2 rounded-md border border-red-200 bg-red-50 p-2 text-[11px] text-red-800">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" />
          <span>Careful: this command {action.warnings.join(", and ")}.</span>
        </div>
      )}
      {(ran || action.status === "error") && action.output != null && (
        <div className="border-t border-zinc-200">
          <button onClick={() => setShowOutput(!showOutput)} className="flex w-full items-center gap-1.5 px-3 py-1.5 text-[11px] text-zinc-500 hover:text-zinc-700">
            <ChevronRight size={12} className={`transition-transform ${showOutput ? "rotate-90" : ""}`} /> Output
          </button>
          {showOutput && (
            <pre className="max-h-60 overflow-auto px-3 pb-2 font-mono text-[11px] text-zinc-700">{stripAnsi(action.output) || "(no output)"}</pre>
          )}
        </div>
      )}
      <DecisionButtons action={action} onDecide={onDecide} busy={busy} approveLabel="Run it" />
    </div>
  );
}
