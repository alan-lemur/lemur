/*
  WHAT THIS FILE DOES:
  The Terminal panel at the bottom of the Code Builder. It shows:
    - commands the AI ran (after you approved them), labeled "AI"
    - commands you type yourself in the box at the bottom, labeled "you"
  Everything runs inside your project folder, inside the same sandbox, so even
  your own commands here can't write outside the folder.

  It also exports useTerminal(), a small "hook" (a reusable bundle of state +
  functions in React) that other components use to write into the log.
*/
import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Square, Trash2, TerminalSquare } from "lucide-react";
import { runTerminalCommand, stopCommand } from "../../api.js";
import { stripAnsi } from "./agentText.js";

export function useTerminal() {
  const [entries, setEntries] = useState([]); // [{id, command, source, output, exitCode, running}]
  const [open, setOpen] = useState(true);

  const update = (fn) => setEntries((prev) => (prev.length ? [...prev.slice(0, -1), fn(prev[prev.length - 1])] : prev));

  return {
    entries,
    open,
    setOpen,
    running: entries.some((e) => e.running),
    start(command, source) {
      setOpen(true);
      setEntries((prev) => [...prev, { id: Date.now() + Math.random(), command, source, output: "", exitCode: null, running: true }]);
    },
    append(text) {
      update((e) => ({ ...e, output: e.output + stripAnsi(text) }));
    },
    end(exitCode) {
      update((e) => ({ ...e, exitCode, running: false }));
    },
    clear() {
      setEntries((prev) => prev.filter((e) => e.running));
    },
  };
}

export default function TerminalPanel({ projectId, terminal, onCommandDone }) {
  const [input, setInput] = useState("");
  const scrollRef = useRef(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [terminal.entries]);

  async function run() {
    const command = input.trim();
    if (!command || terminal.running) return;
    setInput("");
    const onEvent = (event) => {
      if (event.type === "command_start") terminal.start(event.command, "you");
      else if (event.type === "output") terminal.append(event.text);
      else if (event.type === "command_end") terminal.end(event.exit_code);
    };
    try {
      try {
        await runTerminalCommand(projectId, command, onEvent);
      } catch (e) {
        // Blocklisted command (backend/code_tools/risk.py): ask before running it.
        if (!e.detail?.needs_confirmation) throw e;
        const ok = window.confirm(
          `⚠️ High-risk command:\n\n${command}\n\nWhat it does: ${e.detail.summary}\n` +
            `Why it's flagged: it ${e.detail.reasons.join(", and ")}.\n\nRun it anyway?`
        );
        if (!ok) return;
        await runTerminalCommand(projectId, command, onEvent, true);
      }
    } catch (e) {
      terminal.start(command, "you");
      terminal.append(`Error: ${e.message}\n`);
      terminal.end(-1);
    }
    onCommandDone?.();
  }

  return (
    <div className={`flex shrink-0 flex-col border-t border-zinc-800/80 bg-[#08080b] ${terminal.open ? "h-56" : "h-9"}`}>
      <div className="flex h-9 shrink-0 items-center gap-2 px-3">
        <button onClick={() => terminal.setOpen(!terminal.open)} className="flex flex-1 items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-zinc-500 hover:text-zinc-300">
          <TerminalSquare size={13} /> Terminal
          {terminal.running && <span className="ml-1 h-2 w-2 animate-pulse rounded-full bg-emerald-400" />}
          {terminal.open ? <ChevronDown size={13} /> : <ChevronUp size={13} />}
        </button>
        {terminal.running && (
          <button onClick={() => stopCommand(projectId)} className="flex items-center gap-1 rounded px-2 py-0.5 text-xs text-red-300 hover:bg-red-950/50">
            <Square size={10} fill="currentColor" /> Stop
          </button>
        )}
        <button onClick={terminal.clear} title="Clear" className="rounded p-1 text-zinc-600 hover:bg-zinc-800 hover:text-zinc-300">
          <Trash2 size={12} />
        </button>
      </div>

      {terminal.open && (
        <>
          <div ref={scrollRef} className="flex-1 overflow-auto px-3 pb-2 font-mono text-[12px] leading-relaxed">
            {terminal.entries.length === 0 && (
              <p className="text-zinc-600">Command output shows up here. You can also type your own commands below.</p>
            )}
            {terminal.entries.map((e) => (
              <div key={e.id} className="mb-2">
                <div className="text-zinc-300">
                  <span className={`mr-2 rounded px-1 text-[10px] ${e.source === "AI" ? "bg-violet-500/20 text-violet-300" : "bg-zinc-700 text-zinc-300"}`}>
                    {e.source}
                  </span>
                  <span className="text-emerald-400">$</span> {e.command}
                </div>
                <pre className="whitespace-pre-wrap text-zinc-400">{e.output}</pre>
                {/* -9 means the process was force-stopped (Stop button or the 2-minute limit) */}
                {e.exitCode === -9 ? (
                  <div className="text-amber-400">[stopped]</div>
                ) : (
                  e.exitCode != null && e.exitCode !== 0 && <div className="text-red-400">[exit code {e.exitCode}]</div>
                )}
              </div>
            ))}
          </div>
          <div className="flex shrink-0 items-center gap-2 border-t border-zinc-800/60 px-3 py-1.5 font-mono text-[12px]">
            <span className="text-emerald-400">$</span>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && run()}
              disabled={terminal.running}
              placeholder={terminal.running ? "A command is running…" : "Type a command and press Enter (runs in the project folder)"}
              className="flex-1 bg-transparent text-zinc-200 outline-none placeholder:text-zinc-600"
            />
          </div>
        </>
      )}
    </div>
  );
}
