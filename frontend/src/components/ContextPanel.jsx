/*
  WHAT THIS FILE DOES:
  The collapsible "Context" panel on the right side of a chat. It lists every
  file in the conversation:
    - files you uploaded       (blue "uploaded" tag)
    - files the AI created     (green "created" tag)
    - files the AI rewrote     (amber "edited" tag)
    - files passed in from another box on the Assembly Line (pink "input" tag)

  For each file you can:
    - click its name   -> preview it
    - click the eye    -> hide it from / show it to the AI (hidden files stay listed, grayed out)
    - click the trash  -> remove it from the chat entirely

  Whatever has its eye "open" is sent to the AI with every message.

  If the chat is in a chat PROJECT, a second list shows the project's files
  (purple "project" tag). Every chat in the project can read those, so they're
  a good place for notes, instructions, or documents you use again and again.
*/
import { useRef } from "react";
import { Briefcase, Eye, EyeOff, FileText, FileImage, FileCode2, Trash2, Upload, PanelRightClose, Info, ScanLine } from "lucide-react";

const SOURCE_STYLES = {
  uploaded: "bg-sky-500/10 text-sky-700",
  created: "bg-emerald-500/10 text-emerald-700",
  edited: "bg-amber-500/10 text-amber-700",
  input: "bg-fuchsia-500/10 text-fuchsia-700",
  project: "bg-violet-500/10 text-violet-700",
};

export default function ContextPanel({
  files, project, projectFiles = [], onUploadProject, highlightIds, onUpload, onScan, onToggle, onDelete, onPreview, onClose,
}) {
  const inputRef = useRef(null);
  const projectInputRef = useRef(null);
  const rowProps = { highlightIds, onToggle, onDelete, onPreview };

  // A rough estimate of how much the AI has to read: ~4 characters per "token".
  const allFiles = [...files, ...projectFiles];
  const inContext = allFiles.filter((f) => f.in_context);
  // (Big indexed documents are searched, not sent whole, so they count as their search budget at most.)
  // Images and other non-text files aren't sent to the AI at all, so they count as 0.
  const isMedia = (f) => /^(image|audio|video)\//.test(f.mime || "");
  const sentSize = (f) =>
    f.index?.status === "ready" ? Math.min(f.index.chars || 0, 20000) : f.mime === "application/pdf" || isMedia(f) ? 0 : f.size;
  // Photos whose text Lemur read (Live Text) are fine; only pictures without text are invisible to the AI.
  const hasImages = inContext.some((f) => f.mime?.startsWith("image/") && f.index?.status !== "ready");
  const approxTokens = Math.round(inContext.reduce((sum, f) => sum + sentSize(f), 0) / 4);
  const tooBig = approxTokens > 10000; // the local model's file budget (see backend/providers/ollama.py)

  return (
    <aside className="flex w-72 shrink-0 flex-col border-l border-zinc-200/80 bg-[#F4F4F5]">
      {/* Header */}
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-zinc-200/80 px-3">
        <div className="flex items-baseline gap-2">
          <h2 className="text-sm font-medium text-zinc-900">Context</h2>
          <span className="text-xs text-zinc-500">
            {inContext.length}/{allFiles.length} in use
          </span>
        </div>
        <button onClick={onClose} title="Hide panel" className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
          <PanelRightClose size={16} />
        </button>
      </div>

      {/* File list */}
      <div className="flex-1 overflow-y-auto p-2">
        {files.length === 0 ? (
          <div className={`${project ? "mt-2" : "mt-6"} px-3 text-center text-xs leading-relaxed text-zinc-500`}>
            {project
              ? "No files in this chat yet. Files added here are for this chat only."
              : "No files yet. Upload files (or drag them onto the chat) and the AI will be able to read them. Files the AI writes will show up here too."}
          </div>
        ) : (
          files.map((f) => <FileRow key={f.id} f={f} {...rowProps} />)
        )}

        {project && (
          <div className="mt-4 border-t border-zinc-200/80 pt-3">
            <div className="mb-1 flex items-center gap-1.5 px-2 text-xs font-medium text-zinc-700">
              <Briefcase size={12} className="text-orange-600" />
              <span className="truncate">Project: {project.name}</span>
            </div>
            <p className="mb-2 px-2 text-[11px] leading-snug text-zinc-500">Every chat in this project can read these.</p>
            {projectFiles.map((f) => (
              <FileRow key={f.id} f={f} {...rowProps} deleteTitle="Remove from the project" />
            ))}
            <input
              ref={projectInputRef}
              type="file"
              multiple
              hidden
              onChange={(e) => {
                onUploadProject(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              onClick={() => projectInputRef.current.click()}
              className="mt-1 flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-zinc-300 py-1.5 text-xs text-zinc-600 hover:bg-zinc-100"
            >
              <Upload size={12} /> Add files to the project
            </button>
          </div>
        )}
      </div>

      {/* Footer: size estimate + upload button */}
      <div className="shrink-0 space-y-2 border-t border-zinc-200/80 p-3">
        {inContext.length > 0 && (
          <div className={`flex items-start gap-1.5 text-[11px] ${tooBig ? "text-amber-700" : "text-zinc-500"}`}>
            <Info size={12} className="mt-0.5 shrink-0" />
            <span>
              About {approxTokens.toLocaleString()} tokens of files in use.
              {tooBig && " That's more than the local model can read at once, so long files will be cut short."}
              {inContext.some((f) => f.index?.status === "ready" && (f.index.chars || 0) > 20000) && " Big documents are searched: each message reads only the most relevant passages."}
              {hasImages && " The AI reads the text in photos, but can't see what's in the picture itself."}
            </span>
          </div>
        )}
        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            onUpload(e.target.files);
            e.target.value = ""; // reset so choosing the same file again still works
          }}
        />
        <div className="flex gap-2">
          <button
            onClick={() => inputRef.current.click()}
            className="flex flex-1 items-center justify-center gap-2 rounded-lg border border-zinc-300 bg-zinc-100 py-2 text-sm text-zinc-800 hover:bg-zinc-200"
          >
            <Upload size={14} /> Add files
          </button>
          <button
            onClick={onScan}
            title="Turn photos of pages into one searchable PDF"
            className="flex items-center justify-center gap-1.5 rounded-lg border border-zinc-300 bg-zinc-100 px-3 py-2 text-sm text-zinc-800 hover:bg-zinc-200"
          >
            <ScanLine size={14} /> Scan
          </button>
        </div>
        <p className="text-center text-[10px] text-zinc-400">PDFs up to 250 MB, other files up to 20 MB</p>
      </div>
    </aside>
  );
}

// One file in either list: icon, name (click to preview), size, eye (AI can see it), trash.
function FileRow({ f, highlightIds, onToggle, onDelete, onPreview, deleteTitle = "Remove from chat" }) {
  return (
    <div
      className={`group mb-1 flex items-center gap-2 rounded-lg px-2 py-1.5 transition-colors ${
        highlightIds.includes(f.id) ? "bg-orange-500/15 ring-1 ring-orange-500/40" : "hover:bg-zinc-100"
      }`}
    >
      <FileIcon file={f} />
      <button
        onClick={() => onPreview(f)}
        title={`Preview ${f.name}`}
        className={`min-w-0 flex-1 text-left ${f.in_context ? "" : "opacity-40"}`}
      >
        <div className="truncate text-sm text-zinc-800">{f.name}</div>
        <div className="flex items-center gap-1.5 text-[11px] text-zinc-500">
          <span className={`rounded px-1.5 ${SOURCE_STYLES[f.source] || ""}`}>{f.source}</span>
          <span>{formatSize(f.size)}</span>
        </div>
        <IndexStatus index={f.index} />
      </button>
      <button
        onClick={() => onToggle(f)}
        title={f.in_context ? "AI can see this. Click to hide it from the AI" : "Hidden from AI. Click to include it"}
        className={`rounded p-1 ${f.in_context ? "text-orange-700 hover:bg-zinc-200" : "text-zinc-400 hover:bg-zinc-200 hover:text-zinc-700"}`}
      >
        {f.in_context ? <Eye size={15} /> : <EyeOff size={15} />}
      </button>
      <button
        onClick={() => onDelete(f)}
        title={deleteTitle}
        className="rounded p-1 text-zinc-400 opacity-0 hover:bg-zinc-200 hover:text-red-600 group-hover:opacity-100"
      >
        <Trash2 size={14} />
      </button>
    </div>
  );
}

// Big documents are read and indexed in the background (backend/doc_index.py).
// This line shows how far along that is, or that the document is ready to search.
function IndexStatus({ index }) {
  if (!index) return null;
  if (["queued", "reading", "understanding"].includes(index.status)) {
    const label =
      index.status === "queued" ? "Waiting to read…" : index.status === "reading" ? (index.ocr ? "Reading text (Live Text)…" : "Reading pages…") : "Understanding…";
    return (
      <div className="mt-1">
        <div className="flex justify-between text-[10px] text-orange-700">
          <span>{label}</span>
          <span>{Math.round(index.progress * 100)}%</span>
        </div>
        <div className="mt-0.5 h-1 overflow-hidden rounded bg-zinc-200">
          <div className="h-full rounded bg-orange-500 transition-all" style={{ width: `${Math.max(3, index.progress * 100)}%` }} />
        </div>
      </div>
    );
  }
  if (index.status === "ready")
    return (
      <div
        className="mt-0.5 text-[10px] text-emerald-700"
        title={`Split into ${index.chunks} passages. For each message, the AI reads the most relevant ones (${
          index.semantic ? "searched by meaning and keywords" : "searched by keywords"
        }).`}
      >
        {index.pages ? `${index.pages} pages · ` : ""}
        {index.ocr ? "text read · " : ""}searchable{index.semantic ? "" : " (keywords)"}
      </div>
    );
  return (
    <div className="mt-0.5 text-[10px] leading-snug text-amber-700" title={index.error || ""}>
      {index.status === "scanned" ? (index.ocr ? "No text found in this picture" : "No text found: probably a scanned PDF") : "Couldn't read this document"}
    </div>
  );
}

function FileIcon({ file }) {
  const cls = "shrink-0 text-zinc-500";
  if (file.mime?.startsWith("image/")) return <FileImage size={16} className={cls} />;
  if (/\.(py|js|jsx|ts|tsx|java|c|cpp|h|rs|go|rb|html|css|json|sh|sql)$/i.test(file.name))
    return <FileCode2 size={16} className={cls} />;
  return <FileText size={16} className={cls} />;
}

export function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
