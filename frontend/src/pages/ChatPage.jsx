/*
  WHAT THIS FILE DOES:
  The Chat section: a column listing your saved conversations (with a
  "New chat" button) on the left, and the open conversation on the right.
*/
import { useEffect, useState } from "react";
import { Plus, Trash2, Pencil } from "lucide-react";
import ChatSession from "../components/ChatSession.jsx";
import {
  deleteConversation,
  listConversations,
  renameConversation,
} from "../api.js";

export default function ChatPage() {
  const [conversations, setConversations] = useState([]);
  // null = the empty "new chat" screen (a chat is only saved once you send something)
  const [activeId, setActiveId] = useState(() => localStorage.getItem("activeChat"));

  function refresh() {
    return listConversations().then(setConversations).catch(() => {});
  }

  useEffect(() => {
    listConversations()
      .then((list) => {
        setConversations(list);
        // If the remembered chat no longer exists (e.g. it was deleted), start fresh.
        setActiveId((id) => (id && !list.some((c) => c.id === id) ? null : id));
      })
      .catch(() => {});
  }, []);

  // Remember the open chat across page reloads.
  useEffect(() => {
    if (activeId) localStorage.setItem("activeChat", activeId);
    else localStorage.removeItem("activeChat");
  }, [activeId]);

  // Called by ChatSession after it creates a chat (when you send the first message).
  function onConversationCreated(id) {
    setActiveId(id);
    refresh();
  }

  async function remove(id) {
    if (!confirm("Delete this chat? This can't be undone.")) return;
    await deleteConversation(id);
    if (id === activeId) setActiveId(null);
    refresh();
  }

  async function rename(conv) {
    const title = prompt("Rename chat:", conv.title);
    if (title === null) return;
    await renameConversation(conv.id, title);
    refresh();
  }

  return (
    <div className="flex h-full">
      {/* Conversation list */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-zinc-200/80 bg-[#F4F4F5]">
        <div className="p-3">
          <button
            onClick={() => setActiveId(null)}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-zinc-300 bg-zinc-100 px-3 py-2 text-sm font-medium text-zinc-900 hover:bg-zinc-200"
          >
            <Plus size={16} /> New chat
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-2 pb-3">
          {conversations.length === 0 && (
            <p className="px-2 pt-2 text-xs text-zinc-400">No chats yet. Say hello!</p>
          )}
          {conversations.map((c) => (
            <div
              key={c.id}
              onClick={() => setActiveId(c.id)}
              className={`group mb-0.5 flex cursor-pointer items-center gap-1 rounded-lg px-2.5 py-2 text-sm ${
                c.id === activeId ? "bg-zinc-200 text-zinc-950" : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-800"
              }`}
            >
              <span className="flex-1 truncate">{c.title}</span>
              {/* Rename / delete buttons appear on hover */}
              <button
                onClick={(e) => { e.stopPropagation(); rename(c); }}
                title="Rename"
                className="hidden rounded p-1 text-zinc-500 hover:text-zinc-800 group-hover:block"
              >
                <Pencil size={13} />
              </button>
              <button
                onClick={(e) => { e.stopPropagation(); remove(c.id); }}
                title="Delete"
                className="hidden rounded p-1 text-zinc-500 hover:text-red-600 group-hover:block"
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      </aside>

      {/* The open conversation */}
      <div className="min-w-0 flex-1">
        <ChatSession conversationId={activeId} onConversationCreated={onConversationCreated} onActivity={refresh} />
      </div>
    </div>
  );
}
