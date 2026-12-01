/*
  WHAT THIS FILE DOES:
  One chat conversation: the messages, the box where you type, and the
  collapsible Context panel on the right listing the chat's files.
  It's a separate component (not baked into ChatPage) so the Assembly Line
  canvas can reuse it later when you open a "Chat box" full-size.

  Props:
    conversationId        - which chat to show (or null for a brand-new, empty one)
    onConversationCreated - called with the new id when a new chat gets saved
    newChatPlace          - optional { chat_project_id, folder_id } for a new chat started inside a project
    project               - optional { id, name }: the chat project this chat is in (its files show in the Context panel)
                            (when you send its first message or upload its first file)
    onActivity            - called after messages change, so the chat list can refresh
*/
import { useEffect, useRef, useState } from "react";
import { ArrowUp, Square, AlertTriangle, User, Paperclip, PanelRightOpen, FileCheck2, Upload, GraduationCap, Check, BookOpen, Zap } from "lucide-react";
import Markdown from "./Markdown.jsx";
import ModelPicker from "./ModelPicker.jsx";
import ContextPanel from "./ContextPanel.jsx";
import ScanDialog from "./ScanDialog.jsx";
import LemurLogo from "./LemurLogo.jsx";
import WhereBadge from "./WhereBadge.jsx";
import FilePreview from "./FilePreview.jsx";
import { AutoLineCard, WholeDocOffer } from "./AutoLineCard.jsx";
import ConfidenceBadge from "./ConfidenceBadge.jsx";
import {
  addExample,
  createConversation,
  deleteFile,
  getConversation,
  listFiles,
  readWholeDocument,
  listProjectFiles,
  setFileInContext,
  streamMessage,
  uploadFiles,
  uploadProjectFiles,
  scanIntoChat,
  scanIntoProject,
} from "../api.js";

export default function ChatSession({ conversationId, onConversationCreated, onActivity, newChatPlace, project }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState(null);
  const [warnings, setWarnings] = useState([]);

  // Context panel state
  const [files, setFiles] = useState([]);
  const [projectFiles, setProjectFiles] = useState([]); // the chat project's shared files
  const [panelOpen, setPanelOpen] = useState(() => localStorage.getItem("contextPanel") !== "closed");
  const [previewFile, setPreviewFile] = useState(null);
  const [highlightIds, setHighlightIds] = useState([]); // briefly glow files that just changed
  const [dragging, setDragging] = useState(false);

  const abortRef = useRef(null); // lets the Stop button cancel the reply
  const scrollRef = useRef(null); // the scrolling message area
  const skipLoadRef = useRef(null); // see the comment in ensureConversationId()
  const fileInputRef = useRef(null); // the hidden file picker behind the paperclip button

  // Load the conversation's messages and files whenever we switch to a different chat.
  useEffect(() => {
    setError(null);
    setWarnings([]);
    if (!conversationId) {
      setMessages([]);
      setFiles([]);
      return;
    }
    if (skipLoadRef.current === conversationId) {
      skipLoadRef.current = null; // we just created this chat ourselves; keep what's on screen
      return;
    }
    // If we switch chats before these requests finish, ignore their (now outdated) answers.
    let outdated = false;
    getConversation(conversationId)
      .then((c) => !outdated && setMessages(c.messages))
      .catch((e) => !outdated && setError(e.message));
    listFiles(conversationId)
      .then((f) => !outdated && setFiles(f))
      .catch(() => {});
    return () => {
      outdated = true; // React runs this "cleanup" when conversationId changes
    };
  }, [conversationId]);

  // Load the project's shared files whenever the chat's project changes.
  useEffect(() => {
    setProjectFiles([]);
    if (project?.id) listProjectFiles(project.id).then(setProjectFiles).catch(() => {});
  }, [project?.id]);

  // While a big document is being read, check its progress every 2 seconds.
  const reading = [...files, ...projectFiles].some((f) => ["queued", "reading", "understanding"].includes(f.index?.status));
  useEffect(() => {
    if (!reading) return;
    const t = setInterval(() => refreshFiles().catch(() => {}), 2000);
    return () => clearInterval(t);
  }, [reading, conversationId, project?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the newest message in view.
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [messages]);

  // Remember whether the panel is open or closed.
  useEffect(() => {
    localStorage.setItem("contextPanel", panelOpen ? "open" : "closed");
  }, [panelOpen]);

  // If this is a brand-new chat, create it on the server first and return its id.
  // We note the id BEFORE telling the parent about it, so the "load" effect above
  // doesn't fetch the (still empty) chat and wipe what's on screen.
  async function ensureConversationId() {
    if (conversationId) return conversationId;
    const id = (await createConversation(newChatPlace)).id; // newChatPlace: start inside a project/folder
    skipLoadRef.current = id;
    onConversationCreated?.(id);
    return id;
  }

  // Reload the messages (an automatic Assembly Line posts its answer when it finishes).
  async function reloadMessages() {
    if (conversationId) setMessages((await getConversation(conversationId)).messages);
  }

  // The "Read the whole document" button: builds and starts an automatic Assembly Line.
  async function readWhole(offer) {
    setError(null);
    try {
      const msg = await readWholeDocument(conversationId, offer.file_id, offer.question);
      setMessages((list) => [...list, msg]);
    } catch (e) {
      setError(e.message);
    }
  }

  async function refreshFiles(id = conversationId) {
    if (id) setFiles(await listFiles(id));
    if (project?.id) setProjectFiles(await listProjectFiles(project.id));
  }

  // Make some files glow for a few seconds so you notice them.
  function flash(ids) {
    setHighlightIds(ids);
    setTimeout(() => setHighlightIds([]), 3000);
  }

  // ---- Files ---------------------------------------------------------------

  async function handleUpload(fileList) {
    // Copy the files into a normal array RIGHT AWAY. The browser's file list is
    // "live": when the file picker gets reset, it empties, and we'd upload nothing.
    const chosen = Array.from(fileList || []);
    if (!chosen.length) return;
    setError(null);
    try {
      const id = await ensureConversationId();
      const added = await uploadFiles(id, chosen);
      await refreshFiles(id);
      setPanelOpen(true);
      flash(added.map((f) => f.id));
    } catch (e) {
      setError(e.message);
    }
  }

  // The scanner: photos of pages -> one searchable PDF, in this chat or its project.
  const [scanOpen, setScanOpen] = useState(false);
  async function handleScan(photos, name, straighten, target) {
    let result;
    let id;
    if (target === "project" && project?.id) {
      result = await scanIntoProject(project.id, photos, name, straighten);
    } else {
      id = await ensureConversationId(); // a brand-new chat gets its id here
      result = await scanIntoChat(id, photos, name, straighten);
    }
    await refreshFiles(id);
    setPanelOpen(true);
    flash([result.file.id]);
  }

  // Upload into the PROJECT (every chat in it will see the files), not just this chat.
  async function handleProjectUpload(fileList) {
    const chosen = Array.from(fileList || []);
    if (!chosen.length || !project?.id) return;
    setError(null);
    try {
      const added = await uploadProjectFiles(project.id, chosen);
      await refreshFiles();
      flash(added.map((f) => f.id));
    } catch (e) {
      setError(e.message);
    }
  }

  async function toggleFile(f) {
    await setFileInContext(f.id, !f.in_context);
    refreshFiles();
  }

  async function removeFile(f) {
    const question = f.project_id
      ? `Remove "${f.name}" from the project "${project?.name}"? No chat in the project will see it anymore.`
      : `Remove "${f.name}" from this chat?`;
    if (!confirm(question)) return;
    await deleteFile(f.id);
    refreshFiles();
  }

  // Drag-and-drop: dropping files anywhere on the chat uploads them.
  function onDragOver(e) {
    if (e.dataTransfer.types.includes("Files")) {
      e.preventDefault(); // tells the browser "yes, you can drop here"
      setDragging(true);
    }
  }
  function onDrop(e) {
    e.preventDefault();
    setDragging(false);
    handleUpload(e.dataTransfer.files);
  }

  // ---- Sending messages ------------------------------------------------------

  // send() sends what's in the input box; send("text") sends that text instead
  // (used by the "More detail" button under quick answers).
  async function send(override) {
    const typed = typeof override !== "string";
    const text = (typed ? input : override).trim();
    if (!text || streaming) return;
    if (typed) setInput("");
    setError(null);
    setWarnings([]);

    let id;
    try {
      id = await ensureConversationId();
    } catch (e) {
      return setError(e.message);
    }

    // Show your message and an empty AI bubble immediately, then fill the bubble as text streams in.
    // React needs every message on screen to have a unique "key", so each send
    // gets its own temporary ids (the AI's one is swapped for the real saved id when done).
    const stamp = Date.now();
    const userId = `tmp-user-${stamp}`;
    const aiId = `tmp-ai-${stamp}`;
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", content: text },
      { id: aiId, role: "assistant", content: "", pending: true },
    ]);
    setStreaming(true);
    abortRef.current = new AbortController();

    try {
      await streamMessage(
        id,
        text,
        (event) => {
          if (event.type === "delta") {
            // Add the new piece of text to the end of the AI's bubble.
            setMessages((prev) =>
              prev.map((m) => (m.id === aiId ? { ...m, content: m.content + event.text } : m))
            );
          } else if (event.type === "done") {
            // Swap in the saved message, and remember which files this reply saved.
            const saved = { ...event.message, files: event.files };
            // Your message went to the same place as the reply: give it the same LOCAL/CLOUD tag.
            setMessages((prev) =>
              prev.map((m) =>
                m.id === aiId ? saved : m.role === "user" && !m.provider ? { ...m, provider: saved.provider, model: saved.model } : m
              )
            );
            if (event.files?.length) {
              refreshFiles(id);
              setPanelOpen(true);
              flash(event.files.map((f) => f.id));
            }
          } else if (event.type === "warning") {
            setWarnings((w) => [...w, event.warning]);
          } else if (event.type === "error") {
            setError(event.error);
          }
        },
        abortRef.current.signal
      );
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      // Clean up: drop the AI bubble if it stayed empty, and mark streaming as finished.
      setMessages((prev) =>
        prev
          .filter((m) => !(m.id === aiId && !m.content))
          .map((m) => (m.pending ? { ...m, pending: false } : m))
      );
      setStreaming(false);
      onActivity?.();
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  // Enter sends; Shift+Enter makes a new line.
  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  }

  const inContextCount = files.filter((f) => f.in_context).length;

  return (
    <div className="flex h-full min-w-0">
      {/* ---------------- Main chat column ---------------- */}
      <div
        className="relative flex min-w-0 flex-1 flex-col"
        onDragOver={onDragOver}
        onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget) && setDragging(false)}
        onDrop={onDrop}
      >
        {/* Top bar: model picker + Context panel toggle */}
        <header className="flex h-12 shrink-0 items-center justify-end gap-2 border-b border-zinc-200/80 px-4">
          <ModelPicker />
          {!panelOpen && (
            <button
              onClick={() => setPanelOpen(true)}
              title="Show Context panel"
              className="flex items-center gap-1.5 rounded-lg border border-zinc-200 bg-zinc-100/60 px-2.5 py-1.5 text-xs text-zinc-700 hover:bg-zinc-200"
            >
              <PanelRightOpen size={14} />
              Context{files.length > 0 && ` (${inContextCount})`}
            </button>
          )}
        </header>

        {/* Messages */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl px-6 py-6">
            {messages.length === 0 && !error && <EmptyState />}
            {messages.map((m, i) => (
              <MessageRow
                key={m.id}
                message={m}
                // The question this reply answered (used by "Save as training example")
                prompt={m.role === "assistant" ? messages[i - 1]?.content : null}
                onOpenFile={setPreviewFile}
                contextFiles={[...files, ...projectFiles]}
                onReadWhole={readWhole}
                onMoreDetail={i === messages.length - 1 ? () => send("Please give me more detail on that.") : null}
                onAutoLineFinished={reloadMessages}
              />
            ))}
            {warnings.map((w) => (
              <Notice key={w} tone="amber" text={w} />
            ))}
            {error && <Notice tone="red" text={error} />}
          </div>
        </div>

        {/* Input box */}
        <div className="shrink-0 px-6 pb-5">
          <div className="mx-auto flex max-w-3xl items-end gap-1 rounded-2xl border border-zinc-200 bg-zinc-100/70 p-2 focus-within:border-zinc-400">
            <input
              ref={fileInputRef}
              type="file"
              multiple
              hidden
              onChange={(e) => {
                handleUpload(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              onClick={() => fileInputRef.current.click()}
              title="Attach files"
              className="grid h-9 w-9 place-items-center rounded-xl text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900"
            >
              <Paperclip size={17} />
            </button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              placeholder="Message your AI…  (Enter to send, Shift+Enter for a new line)"
              className="max-h-60 flex-1 resize-none bg-transparent px-2 py-2 text-[15px] outline-none placeholder:text-zinc-500 [field-sizing:content]"
            />
            {streaming ? (
              <button onClick={stop} title="Stop" className="grid h-9 w-9 place-items-center rounded-xl bg-zinc-800 text-zinc-100 hover:bg-white">
                <Square size={14} fill="currentColor" />
              </button>
            ) : (
              <button
                onClick={send}
                disabled={!input.trim()}
                title="Send"
                className="grid h-9 w-9 place-items-center rounded-xl bg-orange-500 text-white hover:bg-orange-600 disabled:bg-zinc-200 disabled:text-zinc-400"
              >
                <ArrowUp size={18} />
              </button>
            )}
          </div>
        </div>

        {/* Overlay shown while you drag files over the chat */}
        {dragging && (
          <div className="pointer-events-none absolute inset-3 grid place-items-center rounded-2xl border-2 border-dashed border-orange-500/70 bg-orange-50">
            <div className="flex items-center gap-2 text-orange-800">
              <Upload size={18} /> Drop files to add them to this chat's context
            </div>
          </div>
        )}
      </div>

      {/* ---------------- Context panel (right side) ---------------- */}
      {panelOpen && (
        <ContextPanel
          files={files}
          project={project}
          projectFiles={projectFiles}
          onUploadProject={handleProjectUpload}
          highlightIds={highlightIds}
          onUpload={handleUpload}
          onScan={() => setScanOpen(true)}
          onToggle={toggleFile}
          onDelete={removeFile}
          onPreview={setPreviewFile}
          onClose={() => setPanelOpen(false)}
        />
      )}

      {previewFile && <FilePreview file={previewFile} onClose={() => setPreviewFile(null)} />}
      {scanOpen && <ScanDialog project={project} onScan={handleScan} onClose={() => setScanOpen(false)} />}
    </div>
  );
}

// Which Context files an AI reply used, shown as "Sources" chips you can click to open:
//  - the ones it cited as [source: name] or [source: name, p. 12] (several can be listed), and
//  - the document pages Lemur itself matched to the answer (message.meta.sources, see
//    backend/grounding.py), so sources still show up when the AI forgets to cite.
// Each chip is { file, page }. Clicking opens the file (at that page, for PDFs).
function citedFiles(message, files) {
  const text = message.content;
  if (!text || !files?.length) return [];
  const byName = (n) => files.find((f) => f.name.toLowerCase() === n.trim().toLowerCase());
  const chips = [];
  const add = (file, page) => {
    if (file && !chips.some((c) => c.file.id === file.id && c.page === page)) chips.push({ file, page });
  };
  for (const m of text.matchAll(/\[source:\s*([^\]]+)\]/gi)) {
    // "a.pdf, p. 12, b.txt" -> a.pdf at page 12, and b.txt
    const parts = m[1].split(",").map((x) => x.trim());
    parts.forEach((part, i) => {
      const page = /^p(?:age|\.)?\s*(\d+)$/i.exec(part);
      if (page) return;
      const next = /^p(?:age|\.)?\s*(\d+)$/i.exec(parts[i + 1] || "");
      add(byName(part), next ? Number(next[1]) : null);
    });
  }
  for (const src of message.meta?.sources || []) {
    add(files.find((f) => f.id === src.file_id), src.page ?? null);
  }
  // Pages Lemur matched itself are checked against the actual passages; a page the AI
  // wrote can be wrong. So for a file with matched pages, show only those.
  const verified = (fileId) => (message.meta?.sources || []).some((src) => src.file_id === fileId && src.page != null);
  const checked = chips.filter(
    (c) => !(c.page != null && verified(c.file.id) && !(message.meta?.sources || []).some((src) => src.file_id === c.file.id && src.page === c.page))
  );
  // If a file has a page-specific chip, drop its page-less one.
  return checked.filter((c) => c.page != null || !checked.some((o) => o.file.id === c.file.id && o.page != null));
}

function MessageRow({ message, prompt, onOpenFile, contextFiles, onReadWhole, onAutoLineFinished, onMoreDetail }) {
  const isUser = message.role === "user";
  const [savedAsExample, setSavedAsExample] = useState(false);

  // Save this question + answer to the Train page, to teach a future model version.
  async function saveExample() {
    await addExample(prompt, message.content, "chat"); // needs your review on the Train page before training
    setSavedAsExample(true);
  }
  return (
    <div className="group/msg mb-6 flex gap-3">
      <div
        className={`mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg ${
          isUser ? "bg-zinc-300 text-zinc-700" : "bg-zinc-950"
        }`}
      >
        {isUser ? <User size={15} /> : <LemurLogo size={20} onDark />}
      </div>
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="mb-0.5">
          <WhereBadge provider={message.provider} model={message.model} />
        </div>
        {isUser ? (
          <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-zinc-900">{message.content}</p>
        ) : message.pending && !message.content ? (
          <ThinkingDots />
        ) : (
          <Markdown text={message.content} />
        )}
        {!isUser && !message.pending && <ConfidenceBadge confidence={message.meta?.confidence} />}
        {/* Simple questions get short answers (backend/quick.py). "More detail" asks for the full version. */}
        {!isUser && !message.pending && message.meta?.quick && (
          <div className="mt-1.5 flex items-center gap-2 text-[11px] text-zinc-400">
            <span className="flex items-center gap-1 rounded-md bg-zinc-100 px-1.5 py-0.5 text-zinc-500" title="This looked like a simple question, so the answer was kept short and without code. Turn this off in Settings → Answers.">
              <Zap size={11} /> Quick answer
            </span>
            {onMoreDetail && (
              <button onClick={onMoreDetail} className="rounded-md px-1.5 py-0.5 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
                More detail
              </button>
            )}
          </div>
        )}
        {/* Whole-document questions (backend/auto_line.py) */}
        {message.meta?.auto_line?.status === "running" && <AutoLineCard info={message.meta.auto_line} onFinished={onAutoLineFinished} />}
        {message.meta?.whole_doc_offer && <WholeDocOffer offer={message.meta.whole_doc_offer} onRead={onReadWhole} />}
        {/* Hover a finished AI reply to save it as a training example */}
        {!isUser && !message.pending && prompt && (
          <button
            onClick={saveExample}
            disabled={savedAsExample}
            title="Add this question and answer to your training examples (Train page)"
            className={`mt-1 flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] ${
              savedAsExample ? "text-emerald-600" : "text-zinc-400 opacity-0 hover:bg-zinc-200 hover:text-zinc-700 group-hover/msg:opacity-100"
            }`}
          >
            {savedAsExample ? <Check size={12} /> : <GraduationCap size={12} />}
            {savedAsExample ? "Saved as a training example" : "Save as training example"}
          </button>
        )}
        {/* Sources: the Context files this answer says it used */}
        {!isUser && !message.pending && citedFiles(message, contextFiles).length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
            <span className="font-semibold uppercase tracking-wide">Sources</span>
            {citedFiles(message, contextFiles).map(({ file, page }) => (
              <button
                key={file.id + ":" + page}
                onClick={() => onOpenFile(page ? { ...file, page } : file)}
                title={page ? `Open ${file.name} at page ${page} to check the answer` : "Open this file to check the answer"}
                className="flex items-center gap-1 rounded-md border border-sky-200 bg-sky-50 px-2 py-0.5 text-sky-800 hover:bg-sky-100"
              >
                <BookOpen size={11} /> {file.name}
                {page ? ` · p. ${page}` : ""}
              </button>
            ))}
          </div>
        )}
        {/* Little chips for files this reply saved (click to preview) */}
        {message.files?.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {message.files.map((f) => (
              <button
                key={f.id}
                onClick={() => onOpenFile(f)}
                className="flex items-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-xs text-emerald-800 hover:bg-emerald-100"
              >
                <FileCheck2 size={13} />
                {f.source === "edited" ? "Updated" : "Saved"} {f.name}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Notice({ tone, text }) {
  const styles =
    tone === "red"
      ? "border-red-200 bg-red-50 text-red-800"
      : "border-amber-200 bg-amber-50 text-amber-800";
  return (
    <div className={`mt-3 flex gap-2 rounded-lg border p-3 text-sm ${styles}`}>
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <span>{text}</span>
    </div>
  );
}

function ThinkingDots() {
  return (
    <div className="flex gap-1 pt-2">
      {[0, 150, 300].map((d) => (
        <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-zinc-500" style={{ animationDelay: `${d}ms` }} />
      ))}
    </div>
  );
}

function EmptyState() {
  return (
    <div className="mt-24 text-center">
      <div className="mx-auto mb-4 grid h-16 w-16 place-items-center rounded-2xl bg-zinc-950 shadow-lg shadow-black/10">
        <LemurLogo size={44} onDark />
      </div>
      <h2 className="text-xl font-semibold text-zinc-900">What are we building today?</h2>
      <p className="mt-1 text-sm text-zinc-500">Running locally on your Mac. Nothing leaves your computer.</p>
      <p className="mt-4 text-xs text-zinc-400">Tip: drag files onto this window to let the AI read them.</p>
    </div>
  );
}
