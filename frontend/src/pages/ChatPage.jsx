/*
  WHAT THIS FILE DOES:
  The Chat section: the list of your chats on the left, the open chat on the right.

  The list is organized like this (top to bottom):
    ★ Pinned    - chats you starred, wherever they live
    Projects    - groups of related chats. A project can hold FOLDERS and chats.
    Folders     - folders that aren't inside any project
    Chats       - everything else (pinned ones are only shown under Pinned)

  Hover a chat for its buttons: star (pin), move, rename, delete.
  You can also DRAG a chat onto a project or folder to move it there,
  or onto "Chats" to take it out again.
  Deleting a project or folder never deletes chats: they move up a level.
  A project's shared files show in the Context panel of every chat inside it.
*/
import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Folder,
  FolderPlus,
  FolderInput,
  Briefcase,
  Pencil,
  Plus,
  Star,
  Trash2,
} from "lucide-react";
import ChatSession from "../components/ChatSession.jsx";
import {
  createChatFolder,
  createChatProject,
  deleteChatFolder,
  deleteChatProject,
  deleteConversation,
  getChatOrg,
  listConversations,
  moveConversation,
  pinConversation,
  renameChatFolder,
  renameChatProject,
  renameConversation,
} from "../api.js";

// Which projects/folders are folded shut, remembered across launches.
function loadCollapsed() {
  try {
    return JSON.parse(localStorage.getItem("chatCollapsed") || "{}");
  } catch {
    return {};
  }
}

export default function ChatPage() {
  const [conversations, setConversations] = useState([]);
  const [org, setOrg] = useState({ projects: [], folders: [] });
  // null = the empty "new chat" screen (a chat is only saved once you send something)
  const [activeId, setActiveId] = useState(() => localStorage.getItem("activeChat"));
  // Where the next new chat will be saved: null = plain list, or { chat_project_id, folder_id }.
  const [newChatPlace, setNewChatPlace] = useState(null);
  const [collapsed, setCollapsed] = useState(loadCollapsed);
  const [error, setError] = useState(null);

  function refresh() {
    return Promise.all([listConversations(), getChatOrg()])
      .then(([list, o]) => {
        setConversations(list);
        setOrg(o);
        return list;
      })
      .catch(() => []);
  }

  useEffect(() => {
    refresh().then((list) => {
      // If the remembered chat no longer exists (e.g. it was deleted), start fresh.
      setActiveId((id) => (id && !list.some((c) => c.id === id) ? null : id));
    });
  }, []);

  // Remember the open chat across page reloads.
  useEffect(() => {
    if (activeId) localStorage.setItem("activeChat", activeId);
    else localStorage.removeItem("activeChat");
  }, [activeId]);

  function toggle(key) {
    setCollapsed((c) => {
      const next = { ...c, [key]: !c[key] };
      localStorage.setItem("chatCollapsed", JSON.stringify(next));
      return next;
    });
  }

  // Run an action, show its error (if any), then reload the list.
  async function act(fn) {
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    }
    refresh();
  }

  function startNewChat(place = null) {
    setNewChatPlace(place);
    setActiveId(null);
  }

  // Called by ChatSession after it creates a chat (when you send the first message).
  function onConversationCreated(id) {
    setActiveId(id);
    setNewChatPlace(null);
    refresh();
  }

  // ---- chat actions ----
  const chatActions = {
    open: (c) => setActiveId(c.id),
    pin: (c) => act(() => pinConversation(c.id, !c.pinned)),
    move: (c, projectId, folderId) => act(() => moveConversation(c.id, projectId, folderId)),
    rename: (c) => {
      const title = prompt("Rename chat:", c.title);
      if (title !== null) act(() => renameConversation(c.id, title));
    },
    remove: (c) => {
      if (!confirm(`Delete "${c.title}"? This can't be undone.`)) return;
      act(async () => {
        await deleteConversation(c.id);
        if (c.id === activeId) setActiveId(null);
      });
    },
  };

  // ---- project / folder actions ----
  function newProject() {
    const name = prompt("Name for the new project (e.g. Thesis, Trip to Japan):");
    if (name?.trim()) act(() => createChatProject(name));
  }
  function newFolder(projectId = null) {
    const name = prompt(projectId ? "Name for the new folder in this project:" : "Name for the new folder:");
    if (name?.trim()) act(() => createChatFolder(name, projectId));
  }
  function renameProject(p) {
    const name = prompt("Rename project:", p.name);
    if (name?.trim()) act(() => renameChatProject(p.id, name));
  }
  function removeProject(p) {
    if (confirm(`Delete the project "${p.name}" and its folders?\n\nIts chats are NOT deleted. They move back to the Chats list.`))
      act(() => deleteChatProject(p.id));
  }
  function renameFolder(f) {
    const name = prompt("Rename folder:", f.name);
    if (name?.trim()) act(() => renameChatFolder(f.id, name));
  }
  function removeFolder(f) {
    if (confirm(`Delete the folder "${f.name}"?\n\nIts chats are NOT deleted. They move up a level.`))
      act(() => deleteChatFolder(f.id));
  }

  // ---- drag and drop: drop a chat onto a project, folder, or the Chats heading ----
  function dropHandlers(projectId, folderId) {
    return {
      onDragOver: (e) => {
        if (e.dataTransfer.types.includes("lemur/chat")) {
          e.preventDefault();
          e.currentTarget.classList.add("ring-2", "ring-orange-400");
        }
      },
      onDragLeave: (e) => e.currentTarget.classList.remove("ring-2", "ring-orange-400"),
      onDrop: (e) => {
        e.currentTarget.classList.remove("ring-2", "ring-orange-400");
        const id = e.dataTransfer.getData("lemur/chat");
        const chat = conversations.find((c) => c.id === id);
        if (chat) chatActions.move(chat, projectId, folderId);
      },
    };
  }

  // ---- sort the chats into their places ----
  const pinned = conversations.filter((c) => c.pinned);
  const loose = conversations.filter((c) => !c.pinned && !c.chat_project_id && !c.folder_id);
  const inFolder = (fid) => conversations.filter((c) => c.folder_id === fid);
  const inProjectOnly = (pid) => conversations.filter((c) => c.chat_project_id === pid && !c.folder_id);
  const topFolders = org.folders.filter((f) => !f.project_id);
  const projectName = (id) => org.projects.find((p) => p.id === id)?.name;
  const folderName = (id) => org.folders.find((f) => f.id === id)?.name;

  const rowProps = { activeId, org, actions: chatActions };

  // A line above the chat saying where it lives (or where a new one will be saved).
  const activeChat = conversations.find((c) => c.id === activeId);
  const place = activeChat
    ? { pid: activeChat.chat_project_id, fid: activeChat.folder_id }
    : newChatPlace && { pid: newChatPlace.chat_project_id, fid: newChatPlace.folder_id };
  const placeText = place?.pid || place?.fid ? [projectName(place.pid), folderName(place.fid)].filter(Boolean).join(" › ") : null;

  return (
    <div className="flex h-full">
      {/* Chat list */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-zinc-200/80 bg-[#F4F4F5]">
        <div className="flex gap-1.5 p-3">
          <button
            onClick={() => startNewChat()}
            className="flex flex-1 items-center justify-center gap-2 rounded-lg border border-zinc-300 bg-zinc-100 px-3 py-2 text-sm font-medium text-zinc-900 hover:bg-zinc-200"
          >
            <Plus size={16} /> New chat
          </button>
          <button onClick={newProject} title="New project" className="rounded-lg border border-zinc-300 bg-zinc-100 px-2 text-zinc-700 hover:bg-zinc-200">
            <Briefcase size={16} />
          </button>
          <button onClick={() => newFolder()} title="New folder" className="rounded-lg border border-zinc-300 bg-zinc-100 px-2 text-zinc-700 hover:bg-zinc-200">
            <FolderPlus size={16} />
          </button>
        </div>
        {error && <p className="mx-3 mb-2 rounded bg-red-50 px-2 py-1 text-xs text-red-700">{error}</p>}

        <div className="flex-1 overflow-y-auto px-2 pb-3">
          {conversations.length === 0 && org.projects.length === 0 && org.folders.length === 0 && (
            <p className="px-2 pt-2 text-xs text-zinc-400">No chats yet. Say hello!</p>
          )}

          {pinned.length > 0 && (
            <Section title="Pinned" icon={<Star size={11} className="fill-amber-400 text-amber-500" />}>
              {pinned.map((c) => (
                <ChatRow key={c.id} chat={c} {...rowProps} />
              ))}
            </Section>
          )}

          {org.projects.length > 0 && (
            <Section title="Projects">
              {org.projects.map((p) => {
                const key = "p:" + p.id;
                const folders = org.folders.filter((f) => f.project_id === p.id);
                const chats = inProjectOnly(p.id);
                const count = conversations.filter((c) => c.chat_project_id === p.id).length;
                return (
                  <div key={p.id}>
                    <GroupRow
                      icon={<Briefcase size={14} className="text-orange-600" />}
                      name={p.name}
                      count={count}
                      open={!collapsed[key]}
                      onToggle={() => toggle(key)}
                      drop={dropHandlers(p.id, null)}
                      buttons={[
                        { icon: Plus, title: "New chat in this project", onClick: () => startNewChat({ chat_project_id: p.id, folder_id: null }) },
                        { icon: FolderPlus, title: "New folder in this project", onClick: () => newFolder(p.id) },
                        { icon: Pencil, title: "Rename project", onClick: () => renameProject(p) },
                        { icon: Trash2, title: "Delete project (chats are kept)", onClick: () => removeProject(p), danger: true },
                      ]}
                    />
                    {!collapsed[key] && (
                      <div className="ml-3 border-l border-zinc-300/70 pl-1">
                        {folders.map((f) => (
                          <FolderBlock key={f.id} folder={f} chats={inFolder(f.id)} collapsed={collapsed} toggle={toggle}
                            startNewChat={startNewChat} renameFolder={renameFolder} removeFolder={removeFolder}
                            drop={dropHandlers(p.id, f.id)} rowProps={rowProps} />
                        ))}
                        {chats.map((c) => (
                          <ChatRow key={c.id} chat={c} {...rowProps} />
                        ))}
                        {folders.length === 0 && chats.length === 0 && (
                          <p className="px-2 py-1 text-[11px] text-zinc-400">Empty. Use + to start a chat here, or drag one in.</p>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </Section>
          )}

          {topFolders.length > 0 && (
            <Section title="Folders">
              {topFolders.map((f) => (
                <FolderBlock key={f.id} folder={f} chats={inFolder(f.id)} collapsed={collapsed} toggle={toggle}
                  startNewChat={startNewChat} renameFolder={renameFolder} removeFolder={removeFolder}
                  drop={dropHandlers(null, f.id)} rowProps={rowProps} />
              ))}
            </Section>
          )}

          {(loose.length > 0 || pinned.length > 0 || org.projects.length > 0 || org.folders.length > 0) && (
            <Section title="Chats" drop={dropHandlers(null, null)}>
              {loose.map((c) => (
                <ChatRow key={c.id} chat={c} {...rowProps} />
              ))}
              {loose.length === 0 && <p className="px-2 py-1 text-[11px] text-zinc-400">Drag a chat here to take it out of a project or folder.</p>}
            </Section>
          )}
        </div>
      </aside>

      {/* The open conversation */}
      <div className="flex min-w-0 flex-1 flex-col">
        {placeText && (
          <div className="flex shrink-0 items-center gap-1.5 border-b border-zinc-200/80 px-4 py-1.5 text-xs text-zinc-500">
            <Briefcase size={12} className="text-orange-600" />
            {activeChat ? "In" : "New chat in"} <span className="font-medium text-zinc-700">{placeText}</span>
          </div>
        )}
        <div className="min-h-0 flex-1">
          <ChatSession
            conversationId={activeId}
            onConversationCreated={onConversationCreated}
            onActivity={refresh}
            newChatPlace={newChatPlace}
            project={place?.pid ? { id: place.pid, name: projectName(place.pid) } : null}
          />
        </div>
      </div>
    </div>
  );
}

// A heading like "PINNED" or "PROJECTS" with its contents underneath.
function Section({ title, icon, drop, children }) {
  return (
    <div className="mb-2 rounded-lg" {...(drop || {})}>
      <div className="flex items-center gap-1 px-2 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
        {icon}
        {title}
      </div>
      {children}
    </div>
  );
}

// The clickable header of a project or folder: arrow, icon, name, count, and hover buttons.
function GroupRow({ icon, name, count, open, onToggle, drop, buttons }) {
  return (
    <div
      onClick={onToggle}
      {...drop}
      className="group mb-0.5 flex cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-1.5 text-sm text-zinc-700 hover:bg-zinc-100"
    >
      {open ? <ChevronDown size={13} className="text-zinc-400" /> : <ChevronRight size={13} className="text-zinc-400" />}
      {icon}
      <span className="flex-1 truncate font-medium">{name}</span>
      <span className="text-[11px] text-zinc-400 group-hover:hidden">{count}</span>
      {buttons.map((b) => (
        <button
          key={b.title}
          onClick={(e) => {
            e.stopPropagation();
            b.onClick();
          }}
          title={b.title}
          className={`hidden rounded p-0.5 text-zinc-500 group-hover:block ${b.danger ? "hover:text-red-600" : "hover:text-zinc-900"}`}
        >
          <b.icon size={13} />
        </button>
      ))}
    </div>
  );
}

function FolderBlock({ folder, chats, collapsed, toggle, startNewChat, renameFolder, removeFolder, drop, rowProps }) {
  const key = "f:" + folder.id;
  return (
    <div>
      <GroupRow
        icon={<Folder size={14} className="text-zinc-500" />}
        name={folder.name}
        count={chats.length}
        open={!collapsed[key]}
        onToggle={() => toggle(key)}
        drop={drop}
        buttons={[
          { icon: Plus, title: "New chat in this folder", onClick: () => startNewChat({ chat_project_id: folder.project_id, folder_id: folder.id }) },
          { icon: Pencil, title: "Rename folder", onClick: () => renameFolder(folder) },
          { icon: Trash2, title: "Delete folder (chats are kept)", onClick: () => removeFolder(folder), danger: true },
        ]}
      />
      {!collapsed[key] && (
        <div className="ml-3 border-l border-zinc-300/70 pl-1">
          {chats.map((c) => (
            <ChatRow key={c.id} chat={c} {...rowProps} />
          ))}
          {chats.length === 0 && <p className="px-2 py-1 text-[11px] text-zinc-400">Empty</p>}
        </div>
      )}
    </div>
  );
}

// One chat in the list. Drag it to move it; hover for star / move / rename / delete.
function ChatRow({ chat, activeId, org, actions }) {
  const [menu, setMenu] = useState(false);
  const menuRef = useRef(null);

  // Close the "Move to" menu when you click anywhere else.
  useEffect(() => {
    if (!menu) return;
    const close = (e) => menuRef.current && !menuRef.current.contains(e.target) && setMenu(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menu]);

  const here = (pid, fid) => (chat.chat_project_id || null) === pid && (chat.folder_id || null) === fid;

  return (
    <div className="relative">
      <div
        draggable
        onDragStart={(e) => e.dataTransfer.setData("lemur/chat", chat.id)}
        onClick={() => actions.open(chat)}
        className={`group mb-0.5 flex cursor-pointer items-center gap-1 rounded-lg px-2.5 py-1.5 text-sm ${
          chat.id === activeId ? "bg-zinc-200 text-zinc-950" : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-800"
        }`}
      >
        <span className="flex-1 truncate">{chat.title}</span>
        {/* The star stays visible on pinned chats; the other buttons appear on hover */}
        <IconBtn
          onClick={() => actions.pin(chat)}
          title={chat.pinned ? "Unpin" : "Pin to the top"}
          className={chat.pinned ? "block text-amber-500" : "hidden text-zinc-500 hover:text-amber-500 group-hover:block"}
        >
          <Star size={13} className={chat.pinned ? "fill-amber-400" : ""} />
        </IconBtn>
        <IconBtn onClick={() => setMenu((m) => !m)} title="Move to a project or folder" className="hidden text-zinc-500 hover:text-zinc-800 group-hover:block">
          <FolderInput size={13} />
        </IconBtn>
        <IconBtn onClick={() => actions.rename(chat)} title="Rename" className="hidden text-zinc-500 hover:text-zinc-800 group-hover:block">
          <Pencil size={13} />
        </IconBtn>
        <IconBtn onClick={() => actions.remove(chat)} title="Delete" className="hidden text-zinc-500 hover:text-red-600 group-hover:block">
          <Trash2 size={13} />
        </IconBtn>
      </div>

      {menu && (
        <div ref={menuRef} className="absolute right-1 top-8 z-20 max-h-72 w-52 overflow-y-auto rounded-lg border border-zinc-200 bg-white py-1 text-sm shadow-lg">
          <p className="px-3 py-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-400">Move to</p>
          <MenuItem current={here(null, null)} onClick={() => { setMenu(false); actions.move(chat, null, null); }}>
            Chats (no project)
          </MenuItem>
          {org.projects.map((p) => (
            <div key={p.id}>
              <MenuItem current={here(p.id, null)} onClick={() => { setMenu(false); actions.move(chat, p.id, null); }}>
                <Briefcase size={12} className="text-orange-600" /> {p.name}
              </MenuItem>
              {org.folders.filter((f) => f.project_id === p.id).map((f) => (
                <MenuItem key={f.id} indent current={here(p.id, f.id)} onClick={() => { setMenu(false); actions.move(chat, p.id, f.id); }}>
                  <Folder size={12} className="text-zinc-500" /> {f.name}
                </MenuItem>
              ))}
            </div>
          ))}
          {org.folders.filter((f) => !f.project_id).map((f) => (
            <MenuItem key={f.id} current={here(null, f.id)} onClick={() => { setMenu(false); actions.move(chat, null, f.id); }}>
              <Folder size={12} className="text-zinc-500" /> {f.name}
            </MenuItem>
          ))}
          {org.projects.length === 0 && org.folders.length === 0 && (
            <p className="px-3 py-1.5 text-xs text-zinc-400">No projects or folders yet. Make one with the buttons next to New chat.</p>
          )}
        </div>
      )}
    </div>
  );
}

function IconBtn({ onClick, title, className, children }) {
  return (
    <button
      onClick={(e) => {
        e.stopPropagation(); // don't also open the chat
        onClick();
      }}
      title={title}
      className={`rounded p-1 ${className}`}
    >
      {children}
    </button>
  );
}

function MenuItem({ onClick, current, indent, children }) {
  return (
    <button
      onClick={onClick}
      disabled={current}
      className={`flex w-full items-center gap-1.5 truncate px-3 py-1.5 text-left hover:bg-zinc-100 disabled:cursor-default disabled:text-zinc-400 disabled:hover:bg-transparent ${
        indent ? "pl-7" : ""
      }`}
    >
      {children}
      {current && <span className="ml-auto text-[10px]">(here)</span>}
    </button>
  );
}
