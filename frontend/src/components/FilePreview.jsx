/*
  WHAT THIS FILE DOES:
  A pop-up window that shows a file from the Context panel:
    - code files   -> syntax-highlighted
    - .md files    -> formatted Markdown
    - images       -> the picture
    - PDFs         -> the PDF itself (your browser's built-in viewer)
    - other text   -> plain text
  Press Esc or click outside the window to close it.
*/
import { useEffect, useState } from "react";
import hljs from "highlight.js";
import { X, Download } from "lucide-react";
import Markdown from "./Markdown.jsx";
import { formatSize } from "./ContextPanel.jsx";
import { fileDownloadUrl, fileRawUrl, getFileText } from "../api.js";

export default function FilePreview({ file, onClose }) {
  const [text, setText] = useState(null);
  const [loading, setLoading] = useState(true);

  const isImage = file.mime?.startsWith("image/");
  const isPdf = file.mime === "application/pdf";
  const isMarkdown = /\.(md|markdown)$/i.test(file.name);

  // Load the file's text (unless it's an image or PDF, which the browser shows directly).
  useEffect(() => {
    if (isImage || isPdf) return setLoading(false);
    getFileText(file.id)
      .then((r) => setText(r.text))
      .finally(() => setLoading(false));
  }, [file.id, file.updated_at]);

  // Close when Esc is pressed.
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div onClick={onClose} className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-8 backdrop-blur-sm">
      <div
        onClick={(e) => e.stopPropagation()} // clicks inside the window shouldn't close it
        className="flex h-full max-h-[85vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-zinc-200 bg-[#FFFFFF] shadow-2xl"
      >
        <header className="flex shrink-0 items-center gap-3 border-b border-zinc-200 px-4 py-2.5">
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium text-zinc-900">{file.name}</div>
            <div className="text-xs text-zinc-500">
              {file.source} · {formatSize(file.size)}
            </div>
          </div>
          <a href={fileDownloadUrl(file.id)} title="Download" className="rounded p-1.5 text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900">
            <Download size={16} />
          </a>
          <button onClick={onClose} title="Close (Esc)" className="rounded p-1.5 text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900">
            <X size={16} />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-auto">
          {loading ? (
            <p className="p-6 text-sm text-zinc-500">Loading…</p>
          ) : isImage ? (
            <img src={fileRawUrl(file.id)} alt={file.name} className="mx-auto max-h-full p-4" />
          ) : isPdf ? (
            // "#page=12" opens the PDF at that page (used by the Sources chips).
            <iframe src={fileRawUrl(file.id) + (file.page ? `#page=${file.page}` : "")} title={file.name} className="h-full w-full bg-white" />
          ) : text == null ? (
            <p className="p-6 text-sm text-zinc-500">This kind of file can't be previewed. Use the download button.</p>
          ) : isMarkdown ? (
            <div className="p-6">
              <Markdown text={text} />
            </div>
          ) : (
            <CodeView text={text} name={file.name} />
          )}
        </div>
      </div>
    </div>
  );
}

// Shows text with line numbers and syntax colors (the language is guessed from the file extension).
function CodeView({ text, name }) {
  text = text.replace(/\n$/, ""); // don't show an empty last line for the file's final newline
  const ext = name.split(".").pop().toLowerCase();
  const lang = hljs.getLanguage(ext) ? ext : null;
  const html = lang ? hljs.highlight(text, { language: lang }).value : escapeHtml(text);
  const lineCount = text.split("\n").length;

  return (
    <div className="flex font-mono text-[13px] leading-relaxed">
      <pre className="select-none border-r border-zinc-200 px-3 py-4 text-right text-zinc-400">
        {Array.from({ length: lineCount }, (_, i) => i + 1).join("\n")}
      </pre>
      <pre className="hljs flex-1 overflow-x-auto bg-transparent! px-4 py-4">
        <code dangerouslySetInnerHTML={{ __html: html }} />
      </pre>
    </div>
  );
}

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
