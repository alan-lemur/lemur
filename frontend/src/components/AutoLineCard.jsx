/*
  WHAT THIS FILE DOES:
  Two small pieces shown under an AI message in Chat, for questions about a
  WHOLE big document (see backend/auto_line.py):

  - <AutoLineCard>: live progress of the automatic Assembly Line that's reading
    the document ("Reading part 12 of 80"), with Stop and "Open in Assembly Line".
    When the run ends, it calls onFinished() so the chat shows the posted answer.
  - <WholeDocOffer>: the "Read the whole document (about 25 min)" button, shown
    under an answer that only used the most relevant passages.
*/
import { useEffect, useState } from "react";
import { BookOpenCheck, ExternalLink, Square, Workflow } from "lucide-react";
import { getRunStatus, stopRun } from "../api.js";

function openCanvas(id) {
  localStorage.setItem("canvasId", id); // the Assembly Line page opens this canvas
  window.dispatchEvent(new CustomEvent("lemur:navigate", { detail: "canvas" }));
}

export function AutoLineCard({ info, onFinished }) {
  const [run, setRun] = useState(null);

  useEffect(() => {
    let stop = false;
    let wasRunning = false;
    async function check() {
      try {
        // (No run at all = Lemur restarted since; the run's live state is gone.)
        const r = (await getRunStatus(info.canvas_id)) || { status: "gone", nodes: {} };
        if (stop) return;
        setRun(r);
        const running = r && ["running", "waiting"].includes(r.status);
        if (running) wasRunning = true;
        else if (wasRunning) onFinished?.(); // it just ended: the answer is posted into the chat
        if (running) setTimeout(check, 2000);
      } catch {
        /* the canvas may have been deleted; leave the card as it is */
      }
    }
    check();
    return () => {
      stop = true;
    };
  }, [info.canvas_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const nodes = run ? Object.values(run.nodes || {}) : [];
  const done = nodes.filter((n) => ["done", "skipped"].includes(n.status)).length;
  const total = nodes.length || info.boxes || 1;
  const running = run && ["running", "waiting"].includes(run.status);
  const minutes = run?.started_at ? Math.max(0, Math.round(((run.finished_at || Date.now() / 1000) - run.started_at) / 60)) : 0;
  const state = !run ? "Starting…" : running ? `Box ${Math.min(done + 1, total)} of ${total} · ${minutes} min so far` : run.status === "done" ? `Finished in ${minutes} min` : run.status === "gone" ? "No longer running (Lemur was restarted). Open it to run it again." : run.message || run.status;

  return (
    <div className="mt-3 rounded-xl border border-violet-200 bg-violet-50/60 p-3 text-sm">
      <div className="flex items-center gap-2 text-violet-900">
        <Workflow size={15} />
        <span className="font-medium">Automatic Assembly Line</span>
        <span className="text-xs text-violet-700">
          {info.readers} reader{info.readers === 1 ? "" : "s"} · {info.boxes} boxes
        </span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded bg-violet-100">
        <div className="h-full rounded bg-violet-500 transition-all" style={{ width: `${(done / total) * 100}%` }} />
      </div>
      <div className="mt-2 flex items-center gap-2 text-xs text-violet-800">
        <span className="flex-1">{state}</span>
        {running && (
          <button onClick={() => stopRun(info.canvas_id)} className="flex items-center gap-1 rounded-md border border-violet-300 px-2 py-0.5 hover:bg-violet-100">
            <Square size={10} /> Stop
          </button>
        )}
        <button onClick={() => openCanvas(info.canvas_id)} className="flex items-center gap-1 rounded-md border border-violet-300 px-2 py-0.5 hover:bg-violet-100">
          <ExternalLink size={11} /> Open in Assembly Line
        </button>
      </div>
    </div>
  );
}

export function WholeDocOffer({ offer, onRead }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-zinc-200 bg-zinc-50 p-3 text-xs text-zinc-600">
      <span className="flex-1">
        This answer used only the passages most relevant to your question. For a complete answer, Lemur can read all of{" "}
        <span className="font-medium text-zinc-800">{offer.name}</span>
        {offer.pages ? ` (${offer.pages} pages)` : ""} with an automatic Assembly Line: {offer.readers} readers, about {offer.minutes} min.
      </span>
      <button
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onRead(offer);
          } finally {
            setBusy(false);
          }
        }}
        className="flex items-center gap-1.5 rounded-lg bg-zinc-950 px-3 py-1.5 text-xs font-medium text-white hover:bg-zinc-800 disabled:opacity-50"
      >
        <BookOpenCheck size={13} /> {busy ? "Building…" : "Read the whole document"}
      </button>
    </div>
  );
}
