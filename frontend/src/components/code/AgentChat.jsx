/*
  WHAT THIS FILE DOES:
  The AI chat on the right side of the Code Builder.

  The flow:
    1. You ask for something ("add a function that...").
    2. The AI replies. Its requested actions appear as cards inside the reply.
       File reads happen on their own; file writes and commands wait for you.
    3. You click Approve or Reject on each waiting card.
       (Approved commands run, and their output appears in the Terminal below.)
    4. Once nothing is waiting, the results go back to the AI automatically and it
       continues, until it says it's done.

  Props:
    project        - the open project ({id, name, ...})
    conversationId - which AI chat to show (a project can have several, e.g. one per canvas box)
    openFile       - the path showing in the editor (the AI gets to see it)
    onNewChat      - called when you click "New chat" (the parent creates the new chat)
    onFilesChanged - called after the AI changes files, so the tree/editor refresh
    terminal       - functions for writing to the Terminal panel
*/
import { useEffect, useRef, useState } from "react";
import { ArrowUp, Square, User, AlertTriangle, RotateCcw, CheckCheck, ChevronRight, Reply, Loader2 } from "lucide-react";
import Markdown from "../Markdown.jsx";
import ActionCard from "./ActionCard.jsx";
import WhereBadge from "../WhereBadge.jsx";
import LemurLogo from "../LemurLogo.jsx";
import { splitAgentMessage } from "./agentText.js";
import { continueCodeAgent, decideAction, getCodeSession, sendCodeMessage } from "../../api.js";

export default function AgentChat({ project, conversationId, openFile, onNewChat, onFilesChanged, terminal }) {
  const [messages, setMessages] = useState([]);
  const [actions, setActions] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [deciding, setDeciding] = useState(null); // id of the action being applied right now
  const [error, setError] = useState(null);
  // True while an Assembly Line run is driving this chat. Then the RUN lets the AI
  // continue after your approvals, and this panel just refreshes to show progress.
  const [runActive, setRunActive] = useState(false);

  const abortRef = useRef(null);
  const scrollRef = useRef(null);
  const tempIdRef = useRef(null); // the id of the AI bubble currently being typed

  // Load the chat when the project (or its chat) changes.
  useEffect(() => {
    setError(null);
    let outdated = false; // ignore the answer if we switch chats before it arrives
    getCodeSession(project.id, conversationId)
      .then((s) => {
        if (outdated) return;
        setMessages(s.messages);
        setActions(s.actions);
        setRunActive(s.run_active);
      })
      .catch((e) => !outdated && setError(e.message));
    return () => {
      outdated = true;
    };
  }, [project.id, conversationId]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages, actions.length]);

  // While a run drives this chat, re-check the conversation every second.
  useEffect(() => {
    if (!runActive) return;
    const timer = setInterval(async () => {
      const s = await getCodeSession(project.id, conversationId).catch(() => null);
      if (!s) return;
      setMessages(s.messages);
      setActions((prev) => (deciding ? prev : s.actions));
      setRunActive(s.run_active);
      if (!s.run_active) onFilesChanged([]); // the run moved on: refresh the tree/editor
    }, 1000);
    return () => clearInterval(timer);
  }, [runActive, project.id, conversationId, deciding]); // eslint-disable-line react-hooks/exhaustive-deps

  const [notes, setNotes] = useState([]); // cloud notes: redactions, spending warnings
  const [checks, setChecks] = useState(null); // the latest automatic syntax check
  const pending = actions.filter((a) => a.status === "pending");
  const highRiskCount = pending.filter((a) => a.risk?.level === "high").length;

  // ---- Handling what streams back from the agent --------------------------------
  function handleAgentEvent(event) {
    if (event.type === "assistant_start") {
      const id = `tmp-ai-${Date.now()}-${Math.random()}`;
      tempIdRef.current = id;
      setMessages((prev) => [...prev, { id, role: "assistant", content: "", pending: true }]);
    } else if (event.type === "delta") {
      const id = tempIdRef.current;
      setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, content: m.content + event.text } : m)));
    } else if (event.type === "assistant_done") {
      const id = tempIdRef.current;
      const done = event.message;
      // Your message went to the same place as the reply: give it the same LOCAL/CLOUD tag.
      setMessages((prev) =>
        prev.map((m) => (m.id === id ? done : m.role === "user" && !m.provider ? { ...m, provider: done.provider, model: done.model } : m))
      );
      setActions((prev) => [...prev, ...event.actions]);
    } else if (event.type === "tool_message") {
      setMessages((prev) => [...prev, event.message]);
    } else if (event.type === "error") {
      setError(event.error);
    } else if (event.type === "check") {
      setChecks(event.results); // syntax check of the files the AI changed (backend/code_tools/checks.py)
    } else if (event.type === "warning") {
      setNotes((prev) => [...prev, event.warning]); // e.g. "Lemur hid 1 email before sending to Claude"
    } else if (event.type === "run_controlled") {
      setRunActive(true); // the Assembly Line run will continue the AI; we'll watch
    }
  }

  async function runAgent(starter) {
    setStreaming(true);
    setError(null);
    setNotes([]);
    setChecks(null);
    abortRef.current = new AbortController();
    try {
      await starter(handleAgentEvent, abortRef.current.signal);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      // Drop an AI bubble that stayed empty; mark any typing bubble as finished.
      setMessages((prev) =>
        prev.filter((m) => !(m.pending && !m.content)).map((m) => (m.pending ? { ...m, pending: false } : m))
      );
      setStreaming(false);
    }
  }

  // ---- You send a message --------------------------------------------------------
  async function send() {
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    // Anything still waiting gets skipped when you send something new (the server does the same).
    setActions((prev) => prev.map((a) => (a.status === "pending" ? { ...a, status: "rejected" } : a)));
    setMessages((prev) => [...prev, { id: `tmp-user-${Date.now()}`, role: "user", content: text }]);
    await runAgent((onEvent, signal) => sendCodeMessage(project.id, conversationId, text, openFile, onEvent, signal));
  }

  // ---- You approve or reject an action -------------------------------------------
  async function decide(action, approve, confirmHighRisk = false) {
    setDeciding(action.id);
    setError(null);
    let updated = null;
    try {
      await decideAction(
        action.id,
        approve,
        (event) => {
          if (event.type === "command_start") terminal.start(event.command, "AI");
          else if (event.type === "output") terminal.append(event.text);
          else if (event.type === "command_end") terminal.end(event.exit_code);
          else if (event.type === "action") updated = event.action;
        },
        confirmHighRisk
      );
    } catch (e) {
      setError(e.message);
    }
    setDeciding(null);
    if (!updated) return false;

    // Work out the new list right away (React state updates aren't instant).
    const next = actions.map((a) => (a.id === updated.id ? updated : a));
    setActions(next);
    if (updated.type === "write_file" && updated.status === "approved") onFilesChanged([updated.path]);
    if (updated.type === "run_command" && updated.status === "approved") onFilesChanged([]);

    // When nothing is waiting anymore, hand the results back to the AI so it can continue.
    // (During an Assembly Line run, the run does this instead.)
    if (!next.some((a) => a.status === "pending") && !runActive) {
      await runAgent((onEvent, signal) => continueCodeAgent(project.id, conversationId, openFile, onEvent, signal));
    }
    return true;
  }

  async function approveAll() {
    // Decide one at a time, in order. High-risk (red) actions are SKIPPED: they always
    // need their own "I understand" + Approve click.
    let list = actions;
    for (const a of list.filter((x) => x.status === "pending" && x.risk?.level !== "high")) {
      setDeciding(a.id);
      let updated = null;
      await decideAction(a.id, true, (event) => {
        if (event.type === "command_start") terminal.start(event.command, "AI");
        else if (event.type === "output") terminal.append(event.text);
        else if (event.type === "command_end") terminal.end(event.exit_code);
        else if (event.type === "action") updated = event.action;
      }).catch((e) => setError(e.message));
      if (updated) {
        list = list.map((x) => (x.id === updated.id ? updated : x));
        setActions(list);
        if (updated.type === "write_file" && updated.status === "approved") onFilesChanged([updated.path]);
      }
    }
    setDeciding(null);
    onFilesChanged([]);
    if (!list.some((a) => a.status === "pending") && !runActive) {
      await runAgent((onEvent, signal) => continueCodeAgent(project.id, conversationId, openFile, onEvent, signal));
    }
  }

  async function startNewChat() {
    if (messages.length && !confirm("Start a new AI chat for this project? (Your files are not affected.)")) return;
    onNewChat();
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-10 shrink-0 items-center justify-between border-b border-zinc-200/80 px-3">
        <span className="flex items-center gap-1.5 text-sm font-medium text-zinc-800">
          {/* on its orange tile: the logo's white rings would vanish on the white header */}
          <span className="grid h-5 w-5 place-items-center rounded-md bg-orange-500">
            <LemurLogo size={15} />
          </span>{" "}
          AI assistant
        </span>
        <button onClick={startNewChat} title="New AI chat" className="flex items-center gap-1 rounded px-2 py-1 text-xs text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900">
          <RotateCcw size={12} /> New chat
        </button>
      </header>

      <div ref={scrollRef} className="flex-1 overflow-y-auto px-3 py-4">
        {messages.length === 0 && (
          <div className="mt-10 px-4 text-center text-sm text-zinc-500">
            <p className="mb-2 text-zinc-700">Ask the AI to build or change something in this project.</p>
            <p className="text-xs">It will show you every file change and command first. Nothing happens until you approve.</p>
          </div>
        )}
        {messages.map((m) => (
          <AgentMessage key={m.id} message={m} actions={actions} onDecide={decide} deciding={deciding} />
        ))}
        {checks && <SyntaxCheck results={checks} />}
        {notes.map((n, i) => (
          <div key={i} className="mt-2 flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" />
            <span>{n}</span>
          </div>
        ))}
        {error && (
          <div className="mt-2 flex gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* "Approve all" bar when several things are waiting */}
      {pending.length > 1 && !streaming && (
        <div className="flex shrink-0 items-center justify-between border-t border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <span>
            {pending.length} changes waiting for you
            {highRiskCount > 0 && <span className="text-red-700"> ({highRiskCount} high-risk: approve those one by one)</span>}
          </span>
          {pending.length > highRiskCount && <button
            disabled={!!deciding}
            onClick={approveAll}
            className="flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <CheckCheck size={13} /> {highRiskCount > 0 ? "Approve the others" : "Approve all"}
          </button>}
        </div>
      )}

      {runActive && (
        <div className="shrink-0 border-t border-orange-200 bg-orange-50 px-3 py-2 text-xs text-orange-800">
          The Assembly Line is running this box. Approve or reject changes above. The run continues by itself afterwards.
        </div>
      )}

      <div className="shrink-0 p-3">
        <div className="flex items-end gap-2 rounded-xl border border-zinc-200 bg-zinc-100/70 p-1.5 focus-within:border-zinc-400">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            rows={1}
            disabled={runActive}
            placeholder={
              runActive ? "Paused while the Assembly Line runs this box…" : pending.length ? "Approve/reject above, or type to skip them…" : "Ask the AI to build something…"
            }
            className="max-h-48 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm outline-none placeholder:text-zinc-500 [field-sizing:content]"
          />
          {streaming ? (
            <button onClick={() => abortRef.current?.abort()} title="Stop" className="grid h-8 w-8 place-items-center rounded-lg bg-zinc-800 text-zinc-100">
              <Square size={12} fill="currentColor" />
            </button>
          ) : (
            <button
              onClick={send}
              disabled={!input.trim() || !!deciding || runActive}
              title="Send"
              className="grid h-8 w-8 place-items-center rounded-lg bg-orange-500 text-white hover:bg-orange-600 disabled:bg-zinc-200 disabled:text-zinc-400"
            >
              <ArrowUp size={16} />
            </button>
          )}
        </div>
        {openFile && <p className="mt-1.5 truncate px-1 text-[11px] text-zinc-400">The AI can see the open file: {openFile}</p>}
      </div>
    </div>
  );
}

function AgentMessage({ message, actions, onDecide, deciding }) {
  const [open, setOpen] = useState(false);

  if (message.role === "user") {
    return (
      <div className="mb-4 flex gap-2">
        <div className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-zinc-300 text-zinc-800">
          <User size={13} />
        </div>
        <div className="pt-0.5">
          <WhereBadge provider={message.provider} model={message.model} />
          <p className="whitespace-pre-wrap text-sm text-zinc-900">{message.content}</p>
        </div>
      </div>
    );
  }

  // "tool" messages are the results we sent back to the AI. Shown small and folded.
  if (message.role === "tool") {
    return (
      <div className="mb-3 ml-8">
        <button onClick={() => setOpen(!open)} className="flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-700">
          <ChevronRight size={11} className={`transition-transform ${open ? "rotate-90" : ""}`} />
          <Reply size={11} /> Sent results back to the AI
        </button>
        {open && (
          <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded-md border border-zinc-200 bg-zinc-50 p-2 text-[11px] text-zinc-600">
            {message.content}
          </pre>
        )}
      </div>
    );
  }

  // AI message: text pieces + action cards in the order the AI wrote them.
  const mine = actions.filter((a) => a.message_id === message.id).sort((a, b) => a.seq - b.seq);
  const parts = splitAgentMessage(message.content, message.pending);
  return (
    <div className="mb-4 flex gap-2">
      <div className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-zinc-950">
        <LemurLogo size={17} onDark />
      </div>
      <div className="min-w-0 flex-1 text-sm">
        <WhereBadge provider={message.provider} model={message.model} />
        {message.pending && !message.content && <span className="text-xs text-zinc-500">Thinking…</span>}
        {parts.map((p, i) =>
          p.type === "text" ? (
            <div key={i} className="[&_.prose]:text-sm">
              <Markdown text={p.text} />
            </div>
          ) : p.type === "partial" ? (
            <div key={i} className="my-2 flex items-center gap-2 text-xs text-zinc-600">
              <Loader2 size={13} className="animate-spin" />
              {p.kind === "write_file" ? `Writing ${p.path || "a file"}…` : p.kind === "run_command" ? "Preparing a command…" : "Looking at files…"}
            </div>
          ) : (
            <ActionCard
              key={i}
              action={mine.find((a) => a.seq === p.index)}
              onDecide={onDecide}
              busy={deciding === mine.find((a) => a.seq === p.index)?.id}
            />
          )
        )}
      </div>
    </div>
  );
}

// The automatic syntax check: did the files the AI changed parse correctly? (Nothing is run.)
function SyntaxCheck({ results }) {
  const bad = results.filter((r) => !r.ok);
  return (
    <div className={`mt-2 rounded-lg border p-2.5 text-xs ${bad.length ? "border-red-200 bg-red-50 text-red-900" : "border-emerald-200 bg-emerald-50 text-emerald-900"}`}>
      <p className="flex items-center gap-1.5 font-medium">
        {bad.length ? <AlertTriangle size={13} /> : <CheckCheck size={13} />}
        {bad.length
          ? `Syntax check: ${bad.length} file(s) have errors. The AI was asked to fix them (once).`
          : `Syntax check passed: ${results.map((r) => r.path).join(", ")}`}
      </p>
      {bad.map((r) => (
        <pre key={r.path} className="mt-1.5 whitespace-pre-wrap font-mono text-[11px]">
          {r.path} ({r.language}): {r.error}
        </pre>
      ))}
      <p className="mt-1 text-[11px] opacity-70">This only checks the code is written correctly. It doesn't run it or prove it does the right thing.</p>
    </div>
  );
}
