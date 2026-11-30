/*
  WHAT THIS FILE DOES:
  The Train page: teach your own version of the AI with examples.

    LEFT:  Your examples. Each is a prompt (what you'd ask) and a response (the
           answer you want). Add them by hand, import a .jsonl file, or use the
           "Save as training example" button on Chat replies.
    RIGHT: Train a new version (pick a base model and how long to train), watch
           it work step by step, then pick which version (v1, v2, ...) to use.

  Fine-tuning = showing a model examples so it learns your style or task.
  LoRA = training a small add-on instead of the whole model, so it fits on a laptop.
*/
import { useEffect, useRef, useState } from "react";
import {
  GraduationCap, Plus, Upload, Download, Pencil, Trash2, Check, X, Loader2, Play, Square, CheckCircle2, Circle, XCircle,
  ChevronRight, Search, Cpu, AlertTriangle, ShieldCheck, FlaskConical, RefreshCw,
} from "lucide-react";
import {
  addExample, cancelTraining, deleteExample, deleteVersion, editExample, exportExamplesUrl, getTrainStatus, importExamples,
  listExamples, listVersions, startTraining, useVersion, flagExample, approveAllExamples, evaluateVersion,
} from "../api.js";

export default function TrainPage() {
  const [examples, setExamples] = useState([]);
  const [status, setStatus] = useState(null);
  const [versions, setVersions] = useState([]);
  const [error, setError] = useState(null);

  const loadExamples = () => listExamples().then(setExamples).catch((e) => setError(e.message));
  const loadVersions = () => listVersions().then(setVersions).catch(() => {});

  useEffect(() => {
    loadExamples();
    loadVersions();
    getTrainStatus().then(setStatus).catch((e) => setError(e.message));
  }, []);

  // While training runs, check on it every second.
  const running = status?.job?.status === "running";
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(async () => {
      const s = await getTrainStatus().catch(() => null);
      if (!s) return;
      setStatus(s);
      if (s.job?.status !== "running") loadVersions();
    }, 1000);
    return () => clearInterval(timer);
  }, [running]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-8 py-8">
        <header className="mb-6">
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-zinc-900">
            <GraduationCap size={24} className="text-orange-600" /> Train your own version
          </h1>
          <p className="mt-1 max-w-3xl text-sm leading-relaxed text-zinc-500">
            Give the AI examples of questions and the answers you want. Training (with <b className="text-zinc-700">LoRA</b>, a small add-on
            layer instead of retraining the whole model) teaches a copy of a model to answer more like your examples. Each training
            run makes a new version you can switch to.
          </p>
        </header>

        {error && <p className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p>}

        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]" /* minmax(0,...) lets the left column shrink instead of pushing the right one off-screen */>
          <ExamplesPanel examples={examples} reload={loadExamples} locked={running} />
          <div className="space-y-6">
            <TrainPanel
              status={status}
              exampleCount={examples.filter((e) => e.approved && e.role !== "test").length}
              nextVersion={(versions[0]?.number || 0) + 1}
              onStarted={(job) => setStatus((s) => ({ ...s, job }))}
              onError={setError}
            />
            <VersionsPanel versions={versions} reload={loadVersions} />
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Examples
// ---------------------------------------------------------------------------

function ExamplesPanel({ examples, reload, locked }) {
  const [adding, setAdding] = useState(false);
  const [query, setQuery] = useState("");
  const [note, setNote] = useState(null);
  const fileRef = useRef(null);

  const shown = examples.filter((e) => !query || (e.prompt + " " + e.response).toLowerCase().includes(query.toLowerCase()));

  async function onImport(file) {
    if (!file) return;
    try {
      const r = await importExamples(file);
      setNote(`Imported ${r.added} example${r.added === 1 ? "" : "s"}.` + (r.skipped ? ` Skipped ${r.skipped} line(s) that didn't look like a prompt/response pair (e.g. line ${r.skipped_lines.join(", ")}).` : ""));
      reload();
    } catch (e) {
      setNote(e.message);
    }
  }

  return (
    <section className="rounded-xl border border-zinc-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center gap-2 border-b border-zinc-200 p-4">
        <h2 className="mr-auto font-medium text-zinc-900">
          Your examples <span className="ml-1 text-sm font-normal text-zinc-500">({examples.length})</span>
        </h2>
        <input ref={fileRef} type="file" accept=".jsonl,.json,.txt" hidden onChange={(e) => { onImport(e.target.files[0]); e.target.value = ""; }} />
        <button onClick={() => fileRef.current.click()} disabled={locked} className="flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-1.5 text-xs text-zinc-700 hover:bg-zinc-200 disabled:opacity-40">
          <Upload size={13} /> Import .jsonl
        </button>
        <a href={exportExamplesUrl} className="flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-1.5 text-xs text-zinc-700 hover:bg-zinc-200">
          <Download size={13} /> Export
        </a>
        <button onClick={() => setAdding(true)} disabled={locked} className="flex items-center gap-1.5 rounded-lg bg-orange-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-orange-600 disabled:opacity-40">
          <Plus size={13} /> Add example
        </button>
      </div>

      <div className="space-y-3 p-4">
        <ReviewBar examples={examples} reload={reload} locked={locked} />
        {note && (
          <div className="flex items-start justify-between gap-2 rounded-lg bg-zinc-200/60 p-2.5 text-xs text-zinc-700">
            <span>{note}</span>
            <button onClick={() => setNote(null)}><X size={13} /></button>
          </div>
        )}
        {examples.length > 4 && (
          <div className="flex items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-3">
            <Search size={13} className="text-zinc-500" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search examples…" className="flex-1 bg-transparent py-1.5 text-sm outline-none" />
          </div>
        )}
        {adding && (
          <ExampleEditor
            onSave={async (p, r) => { await addExample(p, r); setAdding(false); reload(); }}
            onCancel={() => setAdding(false)}
          />
        )}
        {examples.length === 0 && !adding && (
          <div className="rounded-lg border border-dashed border-zinc-200 p-6 text-center text-sm text-zinc-500">
            <p className="mb-2 text-zinc-700">No examples yet.</p>
            <p>Click <b>Add example</b>, import a <code className="rounded bg-zinc-200 px-1">.jsonl</code> file, or hover any AI reply in Chat and click "Save as training example".</p>
            <p className="mt-3 text-xs">A .jsonl file has one example per line, like:</p>
            <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-zinc-50 p-2 text-left text-[11px] text-zinc-600">{'{"prompt": "What is a loop?", "response": "A loop repeats code..."}'}</pre>
          </div>
        )}
        {shown.map((e) => (
          <ExampleCard key={e.id} example={e} reload={reload} locked={locked} />
        ))}
      </div>
    </section>
  );
}

function ExampleCard({ example, reload, locked }) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <ExampleEditor
        initial={example}
        onSave={async (p, r) => { await editExample(example.id, p, r); setEditing(false); reload(); }}
        onCancel={() => setEditing(false)}
      />
    );
  }
  const flag = async (flags) => {
    await flagExample(example.id, flags);
    reload();
  };
  return (
    <div className={`group rounded-lg border bg-[#FFFFFF] p-3 ${example.approved ? "border-zinc-200" : "border-amber-300"}`}>
      {/* Review status + which set it belongs to */}
      <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px]">
        {example.approved ? (
          <button
            onClick={() => !locked && flag({ approved: false })}
            title="Approved for training. Click to un-approve."
            className="flex items-center gap-1 rounded bg-emerald-500/15 px-1.5 py-0.5 font-medium text-emerald-700"
          >
            <ShieldCheck size={11} /> Approved
          </button>
        ) : (
          <>
            <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-medium text-amber-800">Needs review</span>
            {!locked && (
              <button onClick={() => flag({ approved: true })} className="rounded bg-emerald-600 px-2 py-0.5 font-medium text-white hover:bg-emerald-500">
                Approve
              </button>
            )}
          </>
        )}
        <select
          value={example.role || "train"}
          disabled={locked}
          onChange={(e) => flag({ role: e.target.value })}
          title="Training examples teach the model. Test examples are kept aside to check each new version."
          className="rounded border border-zinc-200 bg-zinc-50 px-1 py-0.5 text-[11px] text-zinc-700"
        >
          <option value="train">Training</option>
          <option value="test">Test (not trained on)</option>
        </select>
      </div>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1 space-y-2">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wide text-sky-600/80">Prompt</div>
            <p className="line-clamp-3 whitespace-pre-wrap text-sm text-zinc-800">{example.prompt}</p>
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wide text-emerald-600/80">Response</div>
            <p className="line-clamp-4 whitespace-pre-wrap text-sm text-zinc-600">{example.response}</p>
          </div>
        </div>
        {!locked && (
          <div className="flex gap-0.5 opacity-0 group-hover:opacity-100">
            <button onClick={() => setEditing(true)} title="Edit" className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
              <Pencil size={13} />
            </button>
            <button
              onClick={async () => { if (confirm("Delete this example?")) { await deleteExample(example.id); reload(); } }}
              title="Delete"
              className="rounded p-1 text-zinc-500 hover:bg-zinc-200 hover:text-red-600"
            >
              <Trash2 size={13} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function ExampleEditor({ initial, onSave, onCancel }) {
  const [prompt, setPrompt] = useState(initial?.prompt || "");
  const [response, setResponse] = useState(initial?.response || "");
  const [saving, setSaving] = useState(false);
  return (
    <div className="space-y-2 rounded-lg border border-orange-200 bg-orange-50 p-3">
      <label className="block text-[10px] font-semibold uppercase tracking-wide text-sky-600/80">Prompt (what someone asks)</label>
      <textarea autoFocus value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={3}
        className="w-full resize-y rounded-md border border-zinc-200 bg-zinc-50 px-2.5 py-2 text-sm outline-none focus:border-zinc-400" />
      <label className="block text-[10px] font-semibold uppercase tracking-wide text-emerald-600/80">Response (the answer you want)</label>
      <textarea value={response} onChange={(e) => setResponse(e.target.value)} rows={5}
        className="w-full resize-y rounded-md border border-zinc-200 bg-zinc-50 px-2.5 py-2 text-sm outline-none focus:border-zinc-400" />
      <div className="flex justify-end gap-2">
        <button onClick={onCancel} className="rounded-md px-3 py-1.5 text-xs text-zinc-600 hover:bg-zinc-200">Cancel</button>
        <button
          disabled={!prompt.trim() || !response.trim() || saving}
          onClick={async () => { setSaving(true); await onSave(prompt, response); setSaving(false); }}
          className="flex items-center gap-1 rounded-md bg-orange-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-orange-600 disabled:opacity-40"
        >
          <Check size={13} /> Save
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Training
// ---------------------------------------------------------------------------

function TrainPanel({ status, exampleCount, nextVersion, onStarted, onError }) {
  const [base, setBase] = useState("qwen2.5-coder-3b");
  const [preset, setPreset] = useState("quick");
  const [showLog, setShowLog] = useState(false);
  const logRef = useRef(null);
  const job = status?.job;

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [job?.log?.length, showLog]);

  if (!status) return <section className="rounded-xl border border-zinc-200 p-4 text-sm text-zinc-500">Loading…</section>;

  // Why the Train button might be disabled.
  const blocker = !status.installed
    ? status.install_hint
    : !status.ollama_cli
    ? "Install the Ollama app first (ollama.com/download). Training hands the finished model to Ollama."
    : exampleCount < status.min_examples
    ? `Training needs at least ${status.min_examples} APPROVED training examples (you have ${exampleCount}). Review and approve them on the left. 50+ works much better.`
    : null;

  async function start() {
    onError(null);
    try {
      onStarted(await startTraining(base, preset));
      setShowLog(true);
    } catch (e) {
      onError(e.message);
    }
  }

  const running = job?.status === "running";
  return (
    <section className="rounded-xl border border-zinc-200 bg-white shadow-sm p-4">
      <h2 className="mb-1 font-medium text-zinc-900">Train a new version</h2>
      <p className="mb-4 text-xs text-zinc-500">
        Uses {status.trainer === "mlx" ? "MLX (Apple Silicon)" : "Hugging Face PEFT"}. Your Mac stays usable, but chatting will be slow until it finishes.
      </p>

      {!running && (
        <>
          <label className="mb-1.5 block text-xs font-medium text-zinc-600">Start from</label>
          <div className="mb-4 space-y-1.5">
            {status.base_models.map((b) => (
              <button
                key={b.id}
                onClick={() => setBase(b.id)}
                className={`flex w-full items-start gap-2 rounded-lg border px-3 py-2 text-left ${base === b.id ? "border-orange-400/70 bg-orange-500/10" : "border-zinc-200 hover:border-zinc-300"}`}
              >
                <Cpu size={14} className={`mt-0.5 shrink-0 ${base === b.id ? "text-orange-700" : "text-zinc-400"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-zinc-900">{b.label}</span>
                  <span className="block text-[11px] text-zinc-500">{b.note} · {b.download_gb} GB download (once)</span>
                </span>
              </button>
            ))}
          </div>

          <label className="mb-1.5 block text-xs font-medium text-zinc-600">How long to train</label>
          <div className="mb-4 grid grid-cols-3 gap-1.5">
            {Object.entries(status.presets).map(([id, p]) => (
              <button
                key={id}
                onClick={() => setPreset(id)}
                className={`rounded-lg border px-2 py-2 text-center ${preset === id ? "border-orange-400/70 bg-orange-500/10" : "border-zinc-200 hover:border-zinc-300"}`}
              >
                <span className="block text-sm text-zinc-900">{p.label}</span>
                <span className="block text-[10px] text-zinc-500">{p.iters} steps · {p.note}</span>
              </button>
            ))}
          </div>

          {blocker && (
            <p className="mb-3 flex gap-2 rounded-lg bg-amber-50 p-2.5 text-xs text-amber-800">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {blocker}
            </p>
          )}
          <button
            onClick={start}
            disabled={!!blocker}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 py-2.5 text-sm font-medium text-white hover:bg-emerald-500 disabled:bg-zinc-200 disabled:text-zinc-400"
          >
            <Play size={14} fill="currentColor" /> Train v{nextVersion}
          </button>
        </>
      )}

      {job && <JobProgress job={job} steps={status.steps} />}

      {running && (
        <button onClick={() => cancelTraining()} className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg border border-red-200 py-2 text-sm text-red-700 hover:bg-red-50">
          <Square size={12} fill="currentColor" /> Cancel training
        </button>
      )}

      {job && (
        <div className="mt-3">
          <button onClick={() => setShowLog(!showLog)} className="flex items-center gap-1 text-xs text-zinc-500 hover:text-zinc-700">
            <ChevronRight size={12} className={`transition-transform ${showLog ? "rotate-90" : ""}`} /> {showLog ? "Hide" : "Show"} details (log)
          </button>
          {showLog && (
            <pre ref={logRef} className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg border border-zinc-800 bg-zinc-950 p-2 font-mono text-[10.5px] leading-relaxed text-zinc-300">
              {job.log.join("\n")}
            </pre>
          )}
        </div>
      )}
    </section>
  );
}

function JobProgress({ job, steps }) {
  const running = job.status === "running";
  const pct = Math.min(100, Math.round(((job.iter || 0) / job.iters) * 100));
  const firstLoss = job.loss_history?.[0]?.[1];
  return (
    <div className={`mt-4 rounded-lg border p-3 ${job.status === "failed" ? "border-red-200" : "border-zinc-200"} bg-[#FFFFFF]`}>
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm font-medium text-zinc-900">{job.name}</span>
        <span className={`text-xs ${{ running: "text-orange-700", done: "text-emerald-600", failed: "text-red-600", cancelled: "text-zinc-500" }[job.status]}`}>
          {{ running: "Training…", done: "Finished", failed: "Failed", cancelled: "Cancelled" }[job.status]}
        </span>
      </div>
      <ol className="space-y-1">
        {steps.map((label, i) => {
          const state = job.status === "done" || i < job.step ? "done" : i === job.step ? (running ? "now" : job.status === "failed" ? "failed" : "stopped") : "todo";
          return (
            <li key={label} className={`flex items-center gap-2 text-xs ${state === "todo" ? "text-zinc-400" : "text-zinc-700"}`}>
              {state === "done" ? <CheckCircle2 size={13} className="text-emerald-600" /> : state === "now" ? <Loader2 size={13} className="animate-spin text-orange-700" /> : state === "failed" ? <XCircle size={13} className="text-red-600" /> : <Circle size={13} />}
              {label}
            </li>
          );
        })}
      </ol>
      {(job.step === 2 || job.iter > 0) && (
        <div className="mt-3">
          <div className="mb-1 flex justify-between text-[11px] text-zinc-500">
            <span>Step {job.iter || 0} of {job.iters}</span>
            <span>{pct}%</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-zinc-200">
            <div className="h-full rounded-full bg-orange-500 transition-all" style={{ width: `${pct}%` }} />
          </div>
          {job.train_loss != null && (
            <p className="mt-2 text-[11px] text-zinc-500">
              Loss: <b className="text-zinc-800">{job.train_loss.toFixed(3)}</b>
              {firstLoss != null && firstLoss !== job.train_loss && <> (started at {firstLoss.toFixed(3)})</>}
              {job.val_loss != null && <> · on held-back examples: <b className="text-zinc-800">{job.val_loss.toFixed(3)}</b></>}
              <span className="block text-zinc-400">Lower = closer to your examples.</span>
            </p>
          )}
        </div>
      )}
      {job.error && <p className="mt-2 text-xs text-red-700">{job.error}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Versions
// ---------------------------------------------------------------------------

function VersionsPanel({ versions, reload }) {
  return (
    <section className="rounded-xl border border-zinc-200 bg-white shadow-sm p-4">
      <h2 className="mb-1 font-medium text-zinc-900">Your versions</h2>
      <p className="mb-3 text-xs text-zinc-500">Pick which one the app uses. They also appear in the model menu at the top of Chat.</p>
      {versions.length === 0 && <p className="text-sm text-zinc-400">None yet. Train one to see it here.</p>}
      <div className="space-y-2">
        {versions.map((v) => (
          <div key={v.id} className={`rounded-lg border p-3 ${v.active ? "border-emerald-300/70 bg-emerald-50" : "border-zinc-200 bg-[#FFFFFF]"}`}>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm text-zinc-900">{v.name}</span>
              <VersionBadge v={v} />
              <div className="flex-1" />
              {v.status === "ready" && !v.active && (
                <button onClick={async () => { await useVersion(v.id); reload(); }} className="rounded-md bg-orange-500 px-2.5 py-1 text-xs font-medium text-white hover:bg-orange-600">
                  Use
                </button>
              )}
              {v.status !== "training" && (
                <button
                  onClick={async () => { if (confirm(`Delete ${v.name}? This also removes it from Ollama.`)) { await deleteVersion(v.id); reload(); } }}
                  title="Delete version"
                  className="rounded p-1 text-zinc-400 hover:bg-zinc-200 hover:text-red-600"
                >
                  <Trash2 size={13} />
                </button>
              )}
            </div>
            <p className="mt-1 text-[11px] text-zinc-500">
              From {v.base_model} · {v.examples} examples · {v.iters} steps
              {v.train_loss != null && ` · loss ${v.train_loss.toFixed(2)}`} · {new Date(v.created_at * 1000).toLocaleString()}
            </p>
            {v.error && <p className="mt-1 text-[11px] text-red-700">{v.error}</p>}
            {v.status === "ready" && <EvalResult v={v} versions={versions} reload={reload} />}
          </div>
        ))}
      </div>
    </section>
  );
}

function VersionBadge({ v }) {
  if (v.active) return <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">In use</span>;
  const map = {
    ready: ["Ready", "bg-zinc-200 text-zinc-700"],
    training: ["Training…", "bg-orange-500/20 text-orange-800"],
    failed: ["Failed", "bg-red-500/15 text-red-700"],
    cancelled: ["Cancelled", "bg-zinc-200 text-zinc-500"],
  };
  const [t, cls] = map[v.status] || [v.status, ""];
  return <span className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${cls}`}>{t}</span>;
}

// "N examples need review" + Approve all. Training only uses examples you approved.
function ReviewBar({ examples, reload, locked }) {
  const waiting = examples.filter((e) => !e.approved).length;
  const tests = examples.filter((e) => e.role === "test").length;
  if (!examples.length) return null;
  return (
    <div className={`flex flex-wrap items-center gap-2 rounded-lg p-2.5 text-xs ${waiting ? "bg-amber-50 text-amber-900" : "bg-emerald-50 text-emerald-900"}`}>
      <ShieldCheck size={14} />
      <span className="flex-1">
        {waiting
          ? `${waiting} example(s) need your review. Read each one, fix anything wrong, then approve it. Only approved examples are used for training.`
          : "Every example is reviewed."}{" "}
        {tests > 0 ? `${tests} set aside as Test.` : "Tip: set a few aside as Test to score each new version."}
      </span>
      {waiting > 1 && !locked && (
        <button
          onClick={async () => {
            if (confirm(`Approve all ${waiting} examples? Only do this if you've read them.`)) {
              await approveAllExamples();
              reload();
            }
          }}
          className="rounded-md border border-amber-300 bg-white px-2 py-1 font-medium hover:bg-amber-100"
        >
          Approve all {waiting}
        </button>
      )}
    </div>
  );
}

// The automatic test result for one version, compared with the version in use.
function EvalResult({ v, versions, reload }) {
  const [open, setOpen] = useState(false);
  const active = versions.find((x) => x.active && x.id !== v.id && x.eval_score != null);
  let details = null;
  try {
    details = v.eval_details ? JSON.parse(v.eval_details) : null;
  } catch {
    details = null;
  }
  return (
    <div className="mt-1.5 text-[11px]">
      <div className="flex flex-wrap items-center gap-2">
        <FlaskConical size={12} className="text-zinc-500" />
        {v.eval_status === "running" ? (
          <span className="text-zinc-600">Testing on your test examples…</span>
        ) : v.eval_status === "done" ? (
          <span className="text-zinc-700">
            Test score: <b>{v.eval_score}%</b> similar to your answers
            {active && v.eval_score < active.eval_score && (
              <span className="ml-1 font-medium text-red-700">(lower than {active.name}'s {active.eval_score}%: consider keeping that one)</span>
            )}
          </span>
        ) : v.eval_status === "failed" ? (
          <span className="text-red-700">The test didn't finish{details?.error ? `: ${details.error}` : ""}.</span>
        ) : (
          <span className="text-zinc-500">Not tested. Mark some examples as Test, then press Test.</span>
        )}
        <button onClick={async () => { await evaluateVersion(v.id); setTimeout(reload, 800); }} className="flex items-center gap-1 rounded px-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
          <RefreshCw size={11} /> Test
        </button>
        {details?.results?.length > 0 && (
          <button onClick={() => setOpen(!open)} className="rounded px-1 text-zinc-500 hover:bg-zinc-200 hover:text-zinc-800">
            {open ? "Hide answers" : "See answers"}
          </button>
        )}
      </div>
      {open && (
        <div className="mt-2 space-y-2">
          {details.results.map((r, i) => (
            <div key={i} className="rounded-md border border-zinc-200 bg-zinc-50 p-2">
              <p className="font-medium text-zinc-800">Q: {r.prompt}</p>
              <p className="mt-0.5 text-zinc-600"><b>Yours:</b> {r.expected}</p>
              <p className="mt-0.5 text-zinc-600"><b>{v.name}:</b> {r.answer}</p>
              <p className="mt-0.5 text-zinc-500">{r.score}% similar</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
