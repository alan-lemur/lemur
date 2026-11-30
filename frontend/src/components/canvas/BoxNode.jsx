/*
  WHAT THIS FILE DOES:
  How one box ("node") looks on the Assembly Line canvas:
    - its type (Chat or Code), name, and a short summary of what's inside
    - an INSTRUCTION field: what this box should do with whatever flows into it
    - a dot on the LEFT (input) and one on the RIGHT (output). Drag from a right dot
      to another box's left dot to connect them.
    - while a run is going: a glow on the box that's working, live text, and
      afterwards its output (or the error, in red)
  Click the box to open it full-size. Drag it to move it.

  React Flow draws a box for every node and hands it `id` and `data` (what we
  save: kind, name, instruction, chat id, ...). Things that change while you work,
  like summaries and run status, come from CanvasContext so they aren't saved.
*/
import { createContext, useContext } from "react";
import { Handle, Position } from "@xyflow/react";
import {
  MessageSquare, Code2, Pencil, Trash2, Maximize2, FolderGit2, Loader2, CheckCircle2, XCircle, Hand, SkipForward, Clock, FileText, CircleStop,
} from "lucide-react";

// Shared by the canvas page and every box (React "context" = values available to all children).
export const CanvasContext = createContext({});

const KIND = {
  chat: { label: "Chat", icon: MessageSquare, chip: "bg-orange-500/15 text-orange-700", hover: "hover:border-orange-500/50" },
  code: { label: "Code", icon: Code2, chip: "bg-sky-500/15 text-sky-700", hover: "hover:border-sky-500/50" },
};

// Border/glow for each run status.
const RUN_STYLE = {
  running: "border-orange-500 shadow-[0_0_0_3px_rgba(249,115,22,0.35)] animate-[pulse_2s_ease-in-out_infinite]",
  waiting: "border-amber-600 shadow-[0_0_0_3px_rgba(245,158,11,0.35)]",
  gate: "border-amber-600 shadow-[0_0_0_3px_rgba(245,158,11,0.35)]",
  done: "border-emerald-500",
  error: "border-red-500 shadow-[0_0_0_3px_rgba(239,68,68,0.3)]",
  stopped: "border-zinc-400",
};

export default function BoxNode({ id, data, selected }) {
  const { summaries = {}, run, busy, renameBox, deleteBox, updateBoxData } = useContext(CanvasContext);
  const kind = KIND[data.kind] || KIND.chat;
  const Icon = kind.icon;
  const info = summaries[id];
  const rs = run?.nodes?.[id]; // this box's state in the current/last run (if any)

  const border = (rs && RUN_STYLE[rs.status]) || (selected ? "border-zinc-500" : `border-zinc-200 ${kind.hover}`);

  return (
    <div className={`group w-72 cursor-pointer rounded-xl border bg-[#FFFFFF] shadow-lg shadow-black/10 transition-colors ${border}`}>
      {/* Input dot (left) and output dot (right) */}
      <Handle type="target" position={Position.Left} className="box-handle" title="Input: drop a line here" />
      <Handle type="source" position={Position.Right} className="box-handle" title="Output: drag from here to another box" />

      {/* Header: type chip + run status + buttons */}
      <div className="flex items-center gap-2 px-3 pt-3">
        <span className={`flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${kind.chip}`}>
          <Icon size={11} /> {kind.label}
        </span>
        {rs && <RunBadge status={rs.status} />}
        <div className="flex-1" />
        {!busy && (
          <>
            {/* "nodrag" tells React Flow that pressing these shouldn't start dragging the box */}
            <button
              className="nodrag rounded p-1 text-zinc-400 opacity-0 hover:bg-zinc-200 hover:text-zinc-800 group-hover:opacity-100"
              title="Rename"
              onClick={(e) => {
                e.stopPropagation(); // don't also open the box
                renameBox?.(id);
              }}
            >
              <Pencil size={12} />
            </button>
            <button
              className="nodrag rounded p-1 text-zinc-400 opacity-0 hover:bg-zinc-200 hover:text-red-600 group-hover:opacity-100"
              title="Delete box"
              onClick={(e) => {
                e.stopPropagation();
                deleteBox?.(id);
              }}
            >
              <Trash2 size={12} />
            </button>
          </>
        )}
      </div>

      {/* Name + project */}
      <div className="px-3 pt-2">
        <div className="truncate text-[15px] font-semibold text-zinc-900">{data.name}</div>
        {data.kind === "code" && data.project_name && (
          <div className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-zinc-500">
            <FolderGit2 size={11} /> {data.project_name}
          </div>
        )}
      </div>

      {/* Instruction: what to do with the input. "nowheel" lets you scroll inside it without zooming the canvas. */}
      <div className="px-3 pt-2" onClick={(e) => e.stopPropagation()}>
        <textarea
          value={data.instruction || ""}
          onChange={(e) => updateBoxData?.(id, { instruction: e.target.value })}
          disabled={busy}
          rows={2}
          placeholder="Instruction: what should this box do with its input?"
          className="nodrag nowheel w-full resize-none rounded-md border border-zinc-200 bg-zinc-50/70 px-2 py-1.5 text-xs text-zinc-800 outline-none placeholder:text-zinc-400 focus:border-zinc-400 disabled:opacity-60"
        />
      </div>

      {/* "Pause before running": the run stops here and waits for you to press Continue */}
      <label className="nodrag mx-3 mt-1.5 flex w-fit cursor-pointer items-center gap-1.5 text-[11px] text-zinc-600" onClick={(e) => e.stopPropagation()}>
        <input
          type="checkbox"
          checked={!!data.pauseForApproval}
          disabled={busy}
          onChange={(e) => updateBoxData?.(id, { pauseForApproval: e.target.checked })}
          className="accent-amber-600"
        />
        <Hand size={11} className={data.pauseForApproval ? "text-amber-600" : "text-zinc-400"} />
        Pause before running
      </label>

      {/* Body: run output / live text / error, or the normal summary */}
      <div className="px-3 pb-3 pt-1.5">
        <RunBody rs={rs} info={info} />
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between border-t border-zinc-200/80 px-3 py-2 text-[11px] text-zinc-500">
        <span className="truncate">{info?.stats || " "}</span>
        <span className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
          <Maximize2 size={11} /> Open
        </span>
      </div>
    </div>
  );
}

function RunBadge({ status }) {
  const map = {
    queued: [Clock, "Queued", "text-zinc-600 bg-zinc-200"],
    running: [Loader2, "Running", "text-orange-800 bg-orange-500/25"],
    waiting: [Hand, "Needs approval", "text-amber-800 bg-amber-500/20"],
    gate: [Hand, "Paused for you", "text-amber-800 bg-amber-500/20"],
    done: [CheckCircle2, "Done", "text-emerald-700 bg-emerald-500/15"],
    error: [XCircle, "Failed", "text-red-700 bg-red-500/15"],
    skipped: [SkipForward, "Skipped", "text-zinc-500 bg-zinc-200"],
    stopped: [CircleStop, "Stopped", "text-zinc-600 bg-zinc-200"],
    not_run: [SkipForward, "Not run", "text-zinc-500 bg-zinc-200"],
  };
  const [Icon, label, cls] = map[status] || map.queued;
  return (
    <span className={`flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-medium ${cls}`}>
      <Icon size={11} className={status === "running" ? "animate-spin" : ""} /> {label}
    </span>
  );
}

function RunBody({ rs, info }) {
  if (rs?.status === "error") {
    return <p className="rounded-md bg-red-50 p-2 text-xs leading-relaxed text-red-800">{rs.error}</p>;
  }
  if (rs?.status === "gate") {
    return (
      <div className="rounded-md bg-amber-50 p-2 text-xs text-amber-900">
        <p className="mb-1 font-medium">Paused. It will send this to the AI (press Continue or Stop here at the top):</p>
        <pre className="nowheel max-h-32 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-zinc-700">{rs.gate_prompt}</pre>
      </div>
    );
  }
  if (rs?.status === "waiting") {
    return (
      <p className="rounded-md bg-amber-50 p-2 text-xs leading-relaxed text-amber-800">
        The AI wants to change files or run a command. Click this box to review and approve.
      </p>
    );
  }
  if (rs?.status === "running") {
    return (
      <p className="line-clamp-4 whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-orange-800/80">
        {rs.live ? rs.live.slice(-220) : "Starting…"}
      </p>
    );
  }
  if (rs?.status === "done") {
    return (
      <div>
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-emerald-600/80">Output</div>
        <p className="line-clamp-4 whitespace-pre-wrap break-words text-xs leading-relaxed text-zinc-700">{rs.output || "(no text)"}</p>
        {rs.files?.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1">
            {rs.files.map((f) => (
              <span key={f} className="flex items-center gap-1 rounded bg-zinc-200 px-1.5 py-0.5 text-[10px] text-zinc-700">
                <FileText size={10} /> {f}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }
  if (rs?.status === "skipped") {
    return <p className="text-xs italic text-zinc-400">{rs.error}</p>;
  }
  return (
    <p className={`line-clamp-3 text-xs leading-relaxed ${info?.empty ? "italic text-zinc-400" : "text-zinc-600"}`}>
      {info ? info.summary : "…"}
    </p>
  );
}
