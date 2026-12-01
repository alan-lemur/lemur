/*
  WHAT THIS FILE DOES:
  Every way the frontend talks to the backend lives here, in one place.

  An "API call" is the browser sending a request to the Python server and
  getting data back (usually JSON, a text format for data that looks like
  JavaScript objects). Components call these functions instead of using
  fetch() directly, so if an address ever changes we fix it here only.
*/

// If the server says "please log in" (status 401: your session ended, e.g. Lemur
// restarted), tell the app so it can show the login screen. App.jsx listens for this.
function noticeLoggedOut(res) {
  if (res.status === 401) window.dispatchEvent(new Event("lemur:logged-out"));
}

// Small helper: send a request, turn errors into readable messages, return JSON.
async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  noticeLoggedOut(res);
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
    } catch {
      /* not JSON; keep the plain text */
    }
    // Show the server's friendly message. Only add the status number if there's no message.
    if (typeof detail !== "string") detail = JSON.stringify(detail);
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

// ---- Conversations -------------------------------------------------------
export const listConversations = () => request("GET", "/api/conversations");
// place (optional): { chat_project_id, folder_id } to start the chat inside a project/folder.
export const createConversation = (place) => request("POST", "/api/conversations", place || undefined);
export const getConversation = (id) => request("GET", `/api/conversations/${id}`);
export const renameConversation = (id, title) =>
  request("PATCH", `/api/conversations/${id}`, { title });
export const deleteConversation = (id) => request("DELETE", `/api/conversations/${id}`);
// Build and run an automatic Assembly Line that reads a whole big document (backend/auto_line.py).
export const readWholeDocument = (convId, fileId, question) =>
  request("POST", `/api/conversations/${convId}/read-whole`, { file_id: fileId, question });
export const pinConversation = (id, pinned) => request("PATCH", `/api/conversations/${id}`, { pinned });
// Move a chat: projectId/folderId null = back to the plain chat list.
export const moveConversation = (id, projectId, folderId) =>
  request("PATCH", `/api/conversations/${id}`, { move: true, chat_project_id: projectId, folder_id: folderId });

// ---- Chat projects and folders (organizing the Chat section) ---------------
export const getChatOrg = () => request("GET", "/api/chat-org");
export const createChatProject = (name) => request("POST", "/api/chat-org/projects", { name });
export const renameChatProject = (id, name) => request("PATCH", `/api/chat-org/projects/${id}`, { name });
export const deleteChatProject = (id) => request("DELETE", `/api/chat-org/projects/${id}`);
export const createChatFolder = (name, projectId) => request("POST", "/api/chat-org/folders", { name, project_id: projectId || null });
export const renameChatFolder = (id, name) => request("PATCH", `/api/chat-org/folders/${id}`, { name });
export const deleteChatFolder = (id) => request("DELETE", `/api/chat-org/folders/${id}`);

// ---- Files (Context panel) -----------------------------------------------
export const listFiles = (convId) => request("GET", `/api/conversations/${convId}/files`);
export const setFileInContext = (fileId, inContext) =>
  request("PATCH", `/api/files/${fileId}`, { in_context: inContext });
export const deleteFile = (fileId) => request("DELETE", `/api/files/${fileId}`);
export const getFileText = (fileId) => request("GET", `/api/files/${fileId}/text`);
// Web addresses for showing or downloading a file directly.
export const fileRawUrl = (fileId) => `/api/files/${fileId}/raw`;
export const fileDownloadUrl = (fileId) => `/api/files/${fileId}/raw?download=true`;

// Uploads use "FormData", the browser's standard way of sending files.
export const uploadFiles = (convId, fileList) => uploadTo(`/api/conversations/${convId}/files`, fileList);
// A chat project's own files, shared by every chat in it (turn on/off and delete with the calls above).
export const listProjectFiles = (projectId) => request("GET", `/api/chat-org/projects/${projectId}/files`);
export const uploadProjectFiles = (projectId, fileList) => uploadTo(`/api/chat-org/projects/${projectId}/files`, fileList);

// The scanner (backend/routes/scan.py): photos of pages -> one straightened, searchable PDF.
export const scanIntoChat = (convId, photos, name, straighten) =>
  sendScan(`/api/conversations/${convId}/scan`, photos, name, straighten);
export const scanIntoProject = (projectId, photos, name, straighten) =>
  sendScan(`/api/chat-org/projects/${projectId}/scan`, photos, name, straighten);

async function sendScan(url, photos, name, straighten) {
  const form = new FormData();
  for (const f of photos) form.append("files", f);
  form.append("name", name || "");
  form.append("straighten", straighten ? "true" : "false");
  const res = await fetch(url, { method: "POST", body: form });
  noticeLoggedOut(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Scan failed (${res.status})`);
  }
  return res.json();
}

async function uploadTo(url, fileList) {
  const form = new FormData();
  for (const f of fileList) form.append("files", f);
  const res = await fetch(url, { method: "POST", body: form });
  noticeLoggedOut(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    throw new Error(`Upload failed (${res.status}): ${detail || "unknown error"}`);
  }
  return res.json();
}

// ---- Login (see backend/security.py) ------------------------------------
export const getAuthStatus = () => request("GET", "/api/auth/status");
export const setupPassword = (password) => request("POST", "/api/auth/setup", { password });
export const login = (password) => request("POST", "/api/auth/login", { password });
export const logout = () => request("POST", "/api/auth/logout");
export const changePassword = (currentPassword, newPassword) =>
  request("POST", "/api/auth/password", { current_password: currentPassword, new_password: newPassword });
export const setNetworkAccess = (password, on) => request("POST", "/api/auth/network", { password, on });

// ---- Backup & Restore (backend/backup.py) --------------------------------
export const listBackups = () => request("GET", "/api/backups");
export const createBackup = () => request("POST", "/api/backups");
export const restoreBackup = (name) => request("POST", "/api/backups/restore", { name });
export const revealBackups = () => request("POST", "/api/backups/reveal");

// ---- Activity log & Safe mode (backend/activity.py, backend/safety.py) ------
export function listActivity({ q = "", category = "", beforeId } = {}) {
  const params = new URLSearchParams({ q, category, limit: "200" });
  if (beforeId) params.set("before_id", beforeId);
  return request("GET", `/api/activity?${params}`);
}
export const activityExportUrl = (q = "", category = "") => `/api/activity/export?${new URLSearchParams({ q, category })}`;
export const getSafeMode = () => request("GET", "/api/safe-mode");
export const setSafeMode = (on, password = "") => request("POST", "/api/safe-mode", { on, password });

// ---- Privacy (backend/privacy.py) -------------------------------------------
export const getPrivacy = () => request("GET", "/api/privacy");
export const setAutoDelete = (days) => request("PUT", "/api/privacy", { auto_delete_days: days });
export const showRecoveryKey = (password) => request("POST", "/api/encryption/recovery-key", { password });
export const importRecoveryKey = (key) => request("POST", "/api/encryption/import", { recovery_key: key });
export const deleteAllData = (password, confirm, alsoBackups) =>
  request("POST", "/api/delete-all", { password, confirm, also_backups: alsoBackups });

// ---- Command safety + Security check (backend/code_tools/sandbox.py, net_proxy.py, security_check.py)
export const getCommandSafety = () => request("GET", "/api/command-safety");
export const setCommandSafety = (changes) => request("PUT", "/api/command-safety", changes);
export const getSecurityCheck = () => request("GET", "/api/security-check");
export const runSecurityCheck = () => request("POST", "/api/security-check");

// ---- Home page --------------------------------------------------------------
export const getHome = () => request("GET", "/api/home");
export const setHomeName = (name) => request("PUT", "/api/home/name", { name });

// ---- Settings & models ---------------------------------------------------
export const getSettings = () => request("GET", "/api/settings");
export const updateSettings = (changes) => request("PUT", "/api/settings", changes);
export const listModels = () => request("GET", "/api/models");

/*
  Send a chat message and receive the reply as a stream.

  The server sends back one JSON object per line as the AI "types":
     {"type":"delta","text":"Hel"}   <- a new piece of the reply
     {"type":"done","message":{...}} <- finished; here's the saved message
     {"type":"error","error":"..."}  <- something went wrong
  For each line we call onEvent(theObject) so the page can update live.

  `signal` lets the Stop button cancel the request partway through.
*/
export function streamMessage(conversationId, content, onEvent, signal) {
  return streamNdjson(`/api/conversations/${conversationId}/messages`, { content }, onEvent, signal);
}

// EMERGENCY STOP: every streaming request (AI replies, commands) also listens to this
// "abort signal". emergencyStop() fires it, which cancels them all at once, then
// tells the backend to stop commands, Assembly Line runs, and training.
let emergencyController = new AbortController();

export async function emergencyStop() {
  try {
    // Backend first (so it can count what it stopped), then cancel the page's own requests.
    return await request("POST", "/api/emergency-stop");
  } finally {
    abortPageRequests();
  }
}

// Cancel every AI reply / command stream this page is waiting on. Also used by the
// menu-bar icon's Emergency Stop (the app stops the backend side itself).
export function abortPageRequests() {
  emergencyController.abort();
  emergencyController = new AbortController(); // fresh one for whatever you do next
}

// The general version: POST some JSON, then call onEvent() for each line that streams back.
export async function streamNdjson(url, body, onEvent, signal) {
  const emergency = emergencyController.signal;
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
    // Stop if EITHER the component's own Stop button OR Emergency Stop fires.
    signal: signal ? AbortSignal.any([signal, emergency]) : emergency,
  });
  noticeLoggedOut(res);
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
    } catch {
      /* plain text */
    }
    // Some errors carry extra info (e.g. "needs confirmation" + reasons). Keep it on err.detail.
    const err = new Error(typeof detail === "string" ? detail : detail?.summary || JSON.stringify(detail));
    err.status = res.status;
    err.detail = detail;
    throw err;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = ""; // holds a half-received line until the rest arrives

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop(); // the last piece may be incomplete; keep it for later
    for (const line of lines) {
      if (line.trim()) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

// ---- Code Builder ----------------------------------------------------------
export const pickFolder = () => request("POST", "/api/code/pick-folder");
export const listProjects = () => request("GET", "/api/code/projects");
export const openProject = (path) => request("POST", "/api/code/projects", { path });
export const forgetProject = (id) => request("DELETE", `/api/code/projects/${id}`);
export const getProjectTree = (id) => request("GET", `/api/code/projects/${id}/tree`);
export const readProjectFile = (id, path) =>
  request("GET", `/api/code/projects/${id}/file?path=${encodeURIComponent(path)}`);
export const saveProjectFile = (id, path, content) =>
  request("PUT", `/api/code/projects/${id}/file`, { path, content });
export const getCodeSession = (id, conversationId) =>
  request("GET", `/api/code/projects/${id}/session` + (conversationId ? `?conversation_id=${conversationId}` : ""));
export const extraCodeChat = (id) => request("POST", `/api/code/projects/${id}/extra-chat`);
export const newCodeChat = (id) => request("POST", `/api/code/projects/${id}/new-chat`);
export const stopCommand = (id) => request("POST", `/api/code/projects/${id}/stop`);

// These stream their results back line by line (see streamNdjson above).
export const sendCodeMessage = (id, conversationId, content, openFile, onEvent, signal) =>
  streamNdjson(
    `/api/code/projects/${id}/messages`,
    { content, open_file: openFile, conversation_id: conversationId },
    onEvent,
    signal
  );
export const continueCodeAgent = (id, conversationId, openFile, onEvent, signal) =>
  streamNdjson(`/api/code/projects/${id}/continue`, { open_file: openFile, conversation_id: conversationId }, onEvent, signal);
// confirmHighRisk: true only after you ticked "I understand" on a red (high-risk) card.
export const decideAction = (actionId, approve, onEvent, confirmHighRisk = false) =>
  streamNdjson(`/api/code/actions/${actionId}/decide`, { approve, confirm_high_risk: confirmHighRisk }, onEvent);
// Undo last AI change (backend/code_tools/snapshots.py)
export const getUndoInfo = (id) => request("GET", `/api/code/projects/${id}/undo`);
export const undoLastAiChange = (id) => request("POST", `/api/code/projects/${id}/undo`);
export const runTerminalCommand = (id, command, onEvent, confirmHighRisk = false) =>
  streamNdjson(`/api/code/projects/${id}/terminal`, { command, confirm_high_risk: confirmHighRisk }, onEvent);

// ---- Assembly Line (canvases) ------------------------------------------------
export const listCanvases = () => request("GET", "/api/canvases");
export const createCanvas = (name) => request("POST", "/api/canvases", { name });
export const getCanvas = (id) => request("GET", `/api/canvases/${id}`);
export const saveCanvas = (id, changes) => request("PUT", `/api/canvases/${id}`, changes);
export const deleteCanvas = (id) => request("DELETE", `/api/canvases/${id}`);
export const createBox = (kind, name, projectPath) =>
  request("POST", "/api/canvases/boxes", { kind, name, project_path: projectPath });
export const getBoxSummaries = (boxes) => request("POST", "/api/canvases/summaries", { boxes });

// Running a canvas (Phase 5)
export const runCanvas = (id) => request("POST", `/api/canvases/${id}/run`);
export const getRunStatus = (id) => request("GET", `/api/canvases/${id}/run`);
export const stopRun = (id) => request("POST", `/api/canvases/${id}/run/stop`);
// A box marked "Pause before running": Continue (approve=true) or stop the run there.
export const decideGate = (id, nodeId, approve) => request("POST", `/api/canvases/${id}/run/gate`, { node_id: nodeId, approve });
// What a run WOULD do, without running anything.
export const dryRunCanvas = (id) => request("GET", `/api/canvases/${id}/dry-run`);

// ---- Train (Phase 6) ----------------------------------------------------------
export const listExamples = () => request("GET", "/api/train/examples");
// source "chat" = saved from a chat reply: it starts as "needs review".
export const addExample = (prompt, response, source = "manual") => request("POST", "/api/train/examples", { prompt, response, source });
export const flagExample = (id, flags) => request("PATCH", `/api/train/examples/${id}`, flags); // {approved} and/or {role: "train"|"test"}
export const approveAllExamples = () => request("POST", "/api/train/examples/approve-all");
export const evaluateVersion = (id) => request("POST", `/api/train/versions/${id}/evaluate`);
export const editExample = (id, prompt, response) => request("PUT", `/api/train/examples/${id}`, { prompt, response });
export const deleteExample = (id) => request("DELETE", `/api/train/examples/${id}`);
export const exportExamplesUrl = "/api/train/examples/export";
export async function importExamples(file) {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/train/examples/import", { method: "POST", body: form });
  noticeLoggedOut(res);
  if (!res.ok) throw new Error(`Import failed (${res.status})`);
  return res.json();
}
export const getTrainStatus = () => request("GET", "/api/train/status");
export const startTraining = (baseModel, preset) => request("POST", "/api/train/start", { base_model: baseModel, preset });
export const cancelTraining = () => request("POST", "/api/train/cancel");
export const listVersions = () => request("GET", "/api/train/versions");
export const useVersion = (id) => request("POST", `/api/train/versions/${id}/use`);
export const deleteVersion = (id) => request("DELETE", `/api/train/versions/${id}`);
