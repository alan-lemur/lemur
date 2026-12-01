/*
  WHAT THIS FILE DOES:
  The "Scan pages" window. Pick photos of pages (for example AirDropped from your
  iPhone), put them in order, and Lemur turns them into one PDF:
  each photo is straightened and cropped to the page, then the text is read with
  the Mac's Live Text so the AI can search it and cite page numbers.
  (The work happens in backend/scanner.py and backend/ocr.py.)
*/
import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ImagePlus, Loader2, ScanLine, X } from "lucide-react";

export default function ScanDialog({ project, onScan, onClose }) {
  const [photos, setPhotos] = useState([]); // [{ file, url }]
  const [name, setName] = useState("");
  const [straighten, setStraighten] = useState(true);
  const [target, setTarget] = useState("chat");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const pickRef = useRef(null);

  // Free the photo previews when the window closes.
  useEffect(() => () => photos.forEach((p) => URL.revokeObjectURL(p.url)), [photos]);

  function add(fileList) {
    const chosen = Array.from(fileList || []).filter((f) => f.type.startsWith("image/") || /\.(heic|heif)$/i.test(f.name));
    // Photos from a phone are named in the order they were taken, so sort new ones by name.
    chosen.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    setPhotos((old) => [...old, ...chosen.map((file) => ({ file, url: URL.createObjectURL(file) }))]);
  }

  function move(i, by) {
    setPhotos((old) => {
      const next = [...old];
      const [item] = next.splice(i, 1);
      next.splice(i + by, 0, item);
      return next;
    });
  }

  function remove(i) {
    setPhotos((old) => {
      URL.revokeObjectURL(old[i].url);
      return old.filter((_, n) => n !== i);
    });
  }

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await onScan(photos.map((p) => p.file), name.trim(), straighten, target);
      onClose();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-6" onClick={busy ? undefined : onClose}>
      <div
        className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-2xl bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          add(e.dataTransfer.files);
        }}
      >
        <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-3">
          <div className="flex items-center gap-2 font-medium text-zinc-900">
            <ScanLine size={18} className="text-orange-600" /> Scan pages
          </div>
          <button onClick={onClose} disabled={busy} className="rounded p-1 text-zinc-500 hover:bg-zinc-100">
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          <p className="mb-3 text-sm leading-relaxed text-zinc-600">
            Add photos of pages, one photo per page. Lemur straightens each one, makes a single PDF, and reads its text with
            Live Text, so the AI can search it and cite pages. Tip: AirDrop photos from your iPhone, or drag them here.
          </p>

          {photos.length === 0 ? (
            <button
              onClick={() => pickRef.current.click()}
              className="flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed border-zinc-300 py-10 text-sm text-zinc-600 hover:bg-zinc-50"
            >
              <ImagePlus size={24} className="text-zinc-400" />
              Choose photos, or drop them here
            </button>
          ) : (
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-4">
              {photos.map((p, i) => (
                <div key={p.url} className="group relative overflow-hidden rounded-lg border border-zinc-200 bg-zinc-50">
                  <img src={p.url} alt={`Page ${i + 1}`} className="aspect-[3/4] w-full object-cover" />
                  <div className="absolute left-1 top-1 rounded bg-black/60 px-1.5 text-[11px] font-medium text-white">{i + 1}</div>
                  <div className="absolute inset-x-0 bottom-0 flex justify-center gap-1 bg-black/50 py-1 opacity-0 transition group-hover:opacity-100">
                    <IconButton title="Move earlier" disabled={i === 0} onClick={() => move(i, -1)}>
                      <ArrowUp size={13} />
                    </IconButton>
                    <IconButton title="Move later" disabled={i === photos.length - 1} onClick={() => move(i, 1)}>
                      <ArrowDown size={13} />
                    </IconButton>
                    <IconButton title="Remove" onClick={() => remove(i)}>
                      <X size={13} />
                    </IconButton>
                  </div>
                </div>
              ))}
              <button
                onClick={() => pickRef.current.click()}
                className="flex aspect-[3/4] flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed border-zinc-300 text-xs text-zinc-500 hover:bg-zinc-50"
              >
                <ImagePlus size={18} /> Add more
              </button>
            </div>
          )}
          <input
            ref={pickRef}
            type="file"
            accept="image/*,.heic,.heif"
            multiple
            hidden
            onChange={(e) => {
              add(e.target.files);
              e.target.value = "";
            }}
          />

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <label className="text-xs text-zinc-600">
              PDF name
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Scan (today's date)"
                className="mt-1 w-full rounded-lg border border-zinc-300 px-2.5 py-1.5 text-sm text-zinc-900 outline-none focus:border-orange-400"
              />
            </label>
            {project && (
              <label className="text-xs text-zinc-600">
                Save to
                <select
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-zinc-300 px-2 py-1.5 text-sm text-zinc-900 outline-none"
                >
                  <option value="chat">This chat</option>
                  <option value="project">Project: {project.name}</option>
                </select>
              </label>
            )}
          </div>
          <label className="mt-3 flex items-center gap-2 text-sm text-zinc-700">
            <input type="checkbox" checked={straighten} onChange={(e) => setStraighten(e.target.checked)} className="accent-orange-600" />
            Straighten and crop to the page
          </label>
          {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        </div>

        <div className="flex items-center justify-between border-t border-zinc-200 px-5 py-3">
          <span className="text-xs text-zinc-500">
            {photos.length ? `${photos.length} page${photos.length === 1 ? "" : "s"}` : "Everything stays on your Mac."}
          </span>
          <button
            onClick={create}
            disabled={!photos.length || busy}
            className="flex items-center gap-2 rounded-lg bg-orange-600 px-4 py-2 text-sm font-medium text-white hover:bg-orange-700 disabled:opacity-40"
          >
            {busy ? <Loader2 size={14} className="animate-spin" /> : <ScanLine size={14} />}
            {busy ? "Making the PDF…" : "Make PDF"}
          </button>
        </div>
      </div>
    </div>
  );
}

function IconButton({ children, ...props }) {
  return (
    <button {...props} className="rounded p-1 text-white hover:bg-white/20 disabled:opacity-30">
      {children}
    </button>
  );
}
