/*
  WHAT THIS FILE DOES:
  A box opened "full-size". It covers the canvas and shows the real thing:
    - Chat box -> the same chat screen as the Chat section (with its Context panel)
    - Code box -> the same workspace as the Code Builder (tree, editor, AI, terminal)
  "Back to canvas" (or Esc when you're not typing) shrinks it back into its box.
*/
import { useEffect } from "react";
import { ArrowLeft, MessageSquare, Code2, Pencil } from "lucide-react";
import ChatSession from "../ChatSession.jsx";
import CodeWorkspace from "../code/CodeWorkspace.jsx";
import { extraCodeChat } from "../../api.js";

export default function BoxOverlay({ node, onClose, onRename, onUpdateData }) {
  const { data } = node;
  const isChat = data.kind === "chat";

  // Esc closes, unless you're typing in a text box or editor (then Esc belongs to that).
  useEffect(() => {
    function onKey(e) {
      const typing = e.target.closest?.("input, textarea, [contenteditable=true]");
      if (e.key === "Escape" && !typing && !document.querySelector(".fixed.inset-0")) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // "New chat" inside a Code box gives the BOX a fresh AI chat (the project's other chats are untouched).
  async function newCodeChatForBox() {
    if (!confirm("Start a new AI chat in this box? (Your files are not affected.)")) return;
    const { conversation_id } = await extraCodeChat(data.project_id);
    onUpdateData({ conversation_id });
  }

  return (
    <div className="box-open absolute inset-0 z-20 flex flex-col bg-[#E9E9EB]">
      <header className="flex h-11 shrink-0 items-center gap-3 border-b border-zinc-200/80 bg-[#F4F4F5] px-3">
        <button
          onClick={onClose}
          className="flex items-center gap-1.5 rounded-md border border-zinc-300 px-2.5 py-1 text-xs text-zinc-800 hover:bg-zinc-200"
        >
          <ArrowLeft size={13} /> Back to canvas
        </button>
        <span
          className={`flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
            isChat ? "bg-orange-500/15 text-orange-700" : "bg-sky-500/15 text-sky-700"
          }`}
        >
          {isChat ? <MessageSquare size={11} /> : <Code2 size={11} />} {isChat ? "Chat" : "Code"}
        </span>
        <button onClick={onRename} className="group flex items-center gap-1.5 text-sm font-medium text-zinc-900">
          {data.name}
          <Pencil size={12} className="text-zinc-400 group-hover:text-zinc-700" />
        </button>
      </header>

      <div className="min-h-0 flex-1">
        {isChat ? (
          <ChatSession key={data.conversation_id} conversationId={data.conversation_id} />
        ) : (
          <CodeWorkspace
            key={data.conversation_id}
            project={{ id: data.project_id, name: data.project_name, path: data.project_path }}
            conversationId={data.conversation_id}
            onNewChat={newCodeChatForBox}
          />
        )}
      </div>
    </div>
  );
}
