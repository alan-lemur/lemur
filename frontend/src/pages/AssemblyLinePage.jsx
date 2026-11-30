/*
  WHAT THIS FILE DOES:
  The Assembly Line: an endless board ("canvas") where you place boxes and
  connect them into an automated chain.
    - Drag the background to move around ("pan"); scroll or pinch to zoom.
    - "+ New Context" adds a Chat or Code box. Click a box to open it full-size.
    - Drag from a box's RIGHT dot to another box's LEFT dot to connect them.
      That means: "when this box finishes, send its result into that box."
    - Give each box an instruction, then press Run. Boxes run in order; the one
      working glows, and each shows its output. A failure stops the run.
    - Everything saves automatically. The top-left menu switches canvases.

  The board itself is React Flow, a library made for node-and-line diagrams.
  The actual running happens on the server (backend/chain.py); this page starts
  it and checks on it a few times a second to update the boxes.
*/
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  Panel,
  addEdge,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Plus, Workflow, Trash2, FilePlus2, Check, Play, Square, Hand, XCircle, CheckCircle2, X, ScanSearch, PauseCircle } from "lucide-react";
import BoxNode, { CanvasContext } from "../components/canvas/BoxNode.jsx";
import FlowEdge from "../components/canvas/FlowEdge.jsx";
import NewBoxDialog from "../components/canvas/NewBoxDialog.jsx";
import BoxOverlay from "../components/canvas/BoxOverlay.jsx";
import {
  createCanvas,
  deleteCanvas,
  deleteConversation,
  getBoxSummaries,
  getCanvas,
  getRunStatus,
  listCanvases,
  runCanvas,
  saveCanvas,
  stopRun,
  decideGate,
  dryRunCanvas,
} from "../api.js";

// Tell React Flow how to draw our boxes and lines.
const nodeTypes = { box: BoxNode };
const edgeTypes = { flow: FlowEdge };

// Only these fields get saved. (React Flow adds extra ones like "selected" and "measured".)
function toSaved(nodes, edges) {
  return {
    nodes: nodes.map((n) => ({ id: n.id, type: "box", position: n.position, data: n.data })),
    edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, type: "flow", data: e.data || { send: "both" } })),
  };
}

const ACTIVE = ["running", "waiting"]; // run statuses that mean "still going"

export default function AssemblyLinePage() {
  // useReactFlow() only works inside a ReactFlowProvider, so we wrap the real page in one.
  return (
    <ReactFlowProvider>
      <AssemblyLine />
    </ReactFlowProvider>
  );
}

function AssemblyLine() {
  const [canvases, setCanvases] = useState([]);
  const [canvas, setCanvas] = useState(null); // {id, name}
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [summaries, setSummaries] = useState({});
  const [openId, setOpenId] = useState(null);
  const [showNew, setShowNew] = useState(false);
  const [saveState, setSaveState] = useState("saved"); // "saved" | "saving" | "error"
  const [run, setRun] = useState(null); // the current/last run's state from the server
  const [banner, setBanner] = useState(null); // {tone, text} for messages like "can't connect"
  const viewportRef = useRef({ x: 0, y: 0, zoom: 1 });
  const loadedRef = useRef(false); // don't auto-save while a canvas is still loading
  const { screenToFlowPosition, setViewport } = useReactFlow();

  const busy = !!run && ACTIVE.includes(run.status); // a run is going: lock editing

  // ---- Loading ----------------------------------------------------------------
  const loadCanvas = useCallback(
    async (id) => {
      loadedRef.current = false;
      setOpenId(null);
      setBanner(null);
      const c = await getCanvas(id);
      setCanvas({ id: c.id, name: c.name });
      setNodes(c.data.nodes || []);
      setEdges(c.data.edges || []);
      viewportRef.current = c.data.viewport || { x: 0, y: 0, zoom: 1 };
      setViewport(viewportRef.current);
      localStorage.setItem("canvasId", c.id);
      refreshSummaries(c.data.nodes || []);
      setRun(await getRunStatus(c.id).catch(() => null)); // pick up a run that's still going
      setTimeout(() => (loadedRef.current = true), 0);
    },
    [setNodes, setEdges, setViewport]
  );

  // React (in development mode) runs startup effects twice on purpose to catch bugs.
  // This flag makes sure we only create the first canvas once.
  const startedRef = useRef(false);
  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    (async () => {
      let list = await listCanvases();
      if (list.length === 0) {
        await createCanvas("My first workflow");
        list = await listCanvases();
      }
      setCanvases(list);
      const remembered = list.find((c) => c.id === localStorage.getItem("canvasId"));
      loadCanvas((remembered || list[0]).id);
    })();
  }, [loadCanvas]);

  function refreshSummaries(list = nodes) {
    if (!list.length) return setSummaries({});
    getBoxSummaries(list.map((n) => ({ id: n.id, kind: n.data.kind, conversation_id: n.data.conversation_id })))
      .then(setSummaries)
      .catch(() => {});
  }

  // ---- Saving -----------------------------------------------------------------------
  const saveNow = useCallback(
    (nodeList, edgeList) => {
      if (!canvas || !loadedRef.current) return Promise.resolve();
      setSaveState("saving");
      return saveCanvas(canvas.id, { data: { ...toSaved(nodeList, edgeList), viewport: viewportRef.current } })
        .then(() => setSaveState("saved"))
        .catch(() => setSaveState("error"));
    },
    [canvas]
  );

  // Auto-save 0.6 seconds after the last change (not on every pixel of a drag).
  const savedShape = JSON.stringify(toSaved(nodes, edges));
  useEffect(() => {
    const t = setTimeout(() => saveNow(nodes, edges), 600);
    return () => clearTimeout(t);
  }, [savedShape]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- Boxes --------------------------------------------------------------------------
  function addBox(boxData) {
    setShowNew(false);
    // Start in the middle of what you're looking at. If another box is already there,
    // step to the right until there's a free spot. Boxes are about 288 x 220 pixels;
    // the extra space between them leaves room for a line and its label.
    const center = screenToFlowPosition({ x: window.innerWidth / 2 + 40, y: window.innerHeight / 2 });
    const pos = { x: center.x - 144, y: center.y - 110 };
    const overlaps = (p) => nodes.some((n) => Math.abs(n.position.x - p.x) < 400 && Math.abs(n.position.y - p.y) < 240);
    for (let tries = 0; tries < 30 && overlaps(pos); tries++) pos.x += 420;
    const node = { id: `box-${Date.now()}`, type: "box", position: pos, data: { instruction: "", ...boxData } };
    const next = [...nodes, node];
    setNodes(next);
    refreshSummaries(next);
  }

  const updateBoxData = useCallback(
    (id, changes) => setNodes((list) => list.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...changes } } : n))),
    [setNodes]
  );

  function renameBox(id) {
    const node = nodes.find((n) => n.id === id);
    const name = prompt("Rename box:", node?.data.name);
    if (name?.trim()) updateBoxData(id, { name: name.trim() });
  }

  async function deleteBox(id) {
    const node = nodes.find((n) => n.id === id);
    if (!node || !confirm(`Delete the box "${node.data.name}" and its chat?\n(Project folders on your Mac are NOT touched.)`)) return;
    if (node.data.conversation_id) await deleteConversation(node.data.conversation_id).catch(() => {});
    setNodes((list) => list.filter((n) => n.id !== id));
    setEdges((list) => list.filter((e) => e.source !== id && e.target !== id)); // its lines go too
  }

  function closeBox() {
    setOpenId(null);
    refreshSummaries(); // the summary may have changed while it was open
  }

  // ---- Lines (connections) ----------------------------------------------------------
  // Would a new line from `source` to `target` create a loop? (Can target already reach source?)
  const makesLoop = useCallback(
    (source, target) => {
      const seen = new Set();
      const stack = [target];
      while (stack.length) {
        const cur = stack.pop();
        if (cur === source) return true;
        if (seen.has(cur)) continue;
        seen.add(cur);
        edges.filter((e) => e.source === cur).forEach((e) => stack.push(e.target));
      }
      return false;
    },
    [edges]
  );

  const isValidConnection = useCallback(
    (c) => c.source !== c.target && !edges.some((e) => e.source === c.source && e.target === c.target) && !makesLoop(c.source, c.target),
    [edges, makesLoop]
  );

  const onConnect = useCallback(
    (c) => {
      if (makesLoop(c.source, c.target)) {
        setBanner({ tone: "red", text: "That line would make a loop (a box feeding back into itself), so it wasn't added." });
        return;
      }
      setEdges((list) => addEdge({ ...c, id: `line-${Date.now()}`, type: "flow", data: { send: "both" } }, list));
    },
    [makesLoop, setEdges]
  );

  const updateEdgeData = useCallback(
    (id, changes) => setEdges((list) => list.map((e) => (e.id === id ? { ...e, data: { ...e.data, ...changes } } : e))),
    [setEdges]
  );
  const deleteEdge = useCallback((id) => setEdges((list) => list.filter((e) => e.id !== id)), [setEdges]);

  // ---- Running ----------------------------------------------------------------------
  async function startRun() {
    setBanner(null);
    await saveNow(nodes, edges); // the server runs what's saved, so save first
    try {
      setRun(await runCanvas(canvas.id));
    } catch (e) {
      setBanner({ tone: "red", text: e.message });
    }
  }

  // While a run is going, ask the server how it's doing every 0.7 seconds.
  useEffect(() => {
    if (!canvas || !busy) return;
    const timer = setInterval(async () => {
      const r = await getRunStatus(canvas.id).catch(() => null);
      if (!r) return;
      setRun(r);
      if (!ACTIVE.includes(r.status)) refreshSummaries();
    }, 700);
    return () => clearInterval(timer);
  }, [canvas, busy]); // eslint-disable-line react-hooks/exhaustive-deps

  // Dry run: show what would happen, without running anything.
  const [dryRun, setDryRun] = useState(null);
  async function showDryRun() {
    setBanner(null);
    await saveNow(nodes, edges);
    try {
      setDryRun(await dryRunCanvas(canvas.id));
    } catch (e) {
      setBanner({ tone: "red", text: e.message });
    }
  }

  async function answerGate(approve) {
    try {
      await decideGate(canvas.id, run.gate_node, approve);
    } catch (e) {
      setBanner({ tone: "red", text: e.message });
    }
  }

  const waitingId = run?.status === "waiting" ? Object.keys(run.nodes).find((id) => run.nodes[id].status === "waiting") : null;

  // ---- Canvases (workflows) --------------------------------------------------------
  async function newCanvas() {
    const name = prompt("Name for the new canvas:", "Untitled workflow");
    if (name === null) return;
    const c = await createCanvas(name);
    setCanvases(await listCanvases());
    loadCanvas(c.id);
  }

  async function renameCanvas(name) {
    setCanvas((c) => ({ ...c, name }));
    setCanvases((list) => list.map((c) => (c.id === canvas.id ? { ...c, name } : c)));
    await saveCanvas(canvas.id, { name: name.trim() || "Untitled workflow" });
  }

  async function removeCanvas() {
    if (!confirm(`Delete the canvas "${canvas.name}" and all ${nodes.length} box(es) on it?\nThis can't be undone. (Project folders are NOT touched.)`))
      return;
    await deleteCanvas(canvas.id);
    let list = await listCanvases();
    if (list.length === 0) {
      await createCanvas("My first workflow");
      list = await listCanvases();
    }
    setCanvases(list);
    loadCanvas(list[0].id);
  }

  const openNode = nodes.find((n) => n.id === openId);
  const context = useMemo(
    () => ({ summaries, run, busy, renameBox, deleteBox, updateBoxData, updateEdgeData, deleteEdge }),
    [summaries, run, busy, nodes, edges] // eslint-disable-line react-hooks/exhaustive-deps
  );

  if (!canvas) return <div className="p-6 text-sm text-zinc-500">Loading canvas…</div>;

  return (
    <CanvasContext.Provider value={context}>
      <div className="relative h-full">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          isValidConnection={isValidConnection}
          nodesConnectable={!busy}
          onNodeClick={(_, node) => setOpenId(node.id)}
          onMoveEnd={(_, vp) => {
            viewportRef.current = vp;
            saveNow(nodes, edges);
          }}
          defaultViewport={viewportRef.current}
          minZoom={0.2}
          maxZoom={2}
          deleteKeyCode={null} /* deleting happens through the buttons, with a confirmation */
          className="bg-[#E9E9EB]"
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1.4} color="#B8B8BF" />
          <Controls showInteractive={false} position="bottom-left" />
          <MiniMap pannable zoomable position="bottom-right" nodeColor={(n) => (n.data.kind === "code" ? "#0EA5E9" : "#F97316")} maskColor="rgba(220,220,223,0.6)" />

          {/* Top-left: which canvas, rename, new, delete */}
          <Panel position="top-left">
            <div className="flex items-center gap-1 rounded-xl border border-zinc-200 bg-[#FFFFFF]/95 p-1.5 shadow-lg backdrop-blur">
              <Workflow size={15} className="ml-1 text-orange-600" />
              <input
                value={canvas.name}
                onChange={(e) => renameCanvas(e.target.value)}
                title="Click to rename this canvas"
                className="w-40 rounded-md bg-transparent px-1.5 py-1 text-sm font-medium text-zinc-900 outline-none hover:bg-zinc-200/60 focus:bg-zinc-200"
              />
              <select
                value={canvas.id}
                onChange={(e) => loadCanvas(e.target.value)}
                disabled={busy}
                title="Switch canvas"
                className="max-w-28 rounded-md bg-zinc-100 px-1.5 py-1 text-xs text-zinc-700 outline-none"
              >
                {canvases.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <button onClick={newCanvas} disabled={busy} title="New canvas" className="rounded-md p-1.5 text-zinc-600 hover:bg-zinc-200 hover:text-zinc-900 disabled:opacity-40">
                <FilePlus2 size={14} />
              </button>
              <button onClick={removeCanvas} disabled={busy} title="Delete this canvas" className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-200 hover:text-red-600 disabled:opacity-40">
                <Trash2 size={14} />
              </button>
              <span className="flex items-center gap-1 px-1.5 text-[11px] text-zinc-400">
                {saveState === "saving" ? "Saving…" : saveState === "error" ? "Save failed" : <><Check size={11} /> Saved</>}
              </span>
            </div>
          </Panel>

          {/* Top-right: Run / Stop and add a box */}
          <Panel position="top-right">
            <div className="flex gap-2">
              {busy ? (
                <button
                  onClick={() => stopRun(canvas.id)}
                  title="Stop this run now"
                  className="flex items-center gap-2 rounded-xl bg-red-600 px-6 py-3 text-base font-bold text-white shadow-lg shadow-red-900/30 ring-4 ring-red-600/25 hover:bg-red-500 active:scale-95"
                >
                  <Square size={16} fill="currentColor" /> STOP RUN
                </button>
              ) : (
                <button
                  onClick={startRun}
                  disabled={nodes.length === 0}
                  title="Run the boxes in order, following the lines"
                  className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white shadow-lg hover:bg-emerald-500 disabled:bg-zinc-200 disabled:text-zinc-400"
                >
                  <Play size={14} fill="currentColor" /> Run
                </button>
              )}
              {!busy && (
                <button
                  onClick={showDryRun}
                  disabled={nodes.length === 0}
                  title="Dry run: see the order, prompts, and pauses without running anything"
                  className="flex items-center gap-1.5 rounded-xl border border-zinc-300 bg-white px-3.5 py-2 text-sm font-medium text-zinc-800 shadow-lg hover:bg-zinc-100 disabled:opacity-40"
                >
                  <ScanSearch size={15} /> Dry run
                </button>
              )}
              <button
                onClick={() => setShowNew(true)}
                disabled={busy}
                className="flex items-center gap-1.5 rounded-xl bg-orange-500 px-3.5 py-2 text-sm font-medium text-white shadow-lg shadow-black/10 hover:bg-orange-600 disabled:opacity-40"
              >
                <Plus size={16} /> New Context
              </button>
            </div>
          </Panel>

          {/* Top-center: what the run is doing, or a problem */}
          <Panel position="top-center">
            <RunBanner
              run={run}
              banner={banner}
              onOpenWaiting={() => setOpenId(waitingId)}
              onGate={answerGate}
              onDismiss={() => {
                setBanner(null);
                if (run && !ACTIVE.includes(run.status)) setRun({ ...run, dismissed: true });
              }}
            />
          </Panel>
        </ReactFlow>

        {/* A friendly hint when the canvas is empty */}
        {nodes.length === 0 && (
          <div className="pointer-events-none absolute inset-0 grid place-items-center">
            <div className="text-center">
              <Workflow size={34} className="mx-auto mb-3 text-zinc-300" />
              <p className="text-zinc-700">This canvas is empty.</p>
              <p className="mt-1 text-sm text-zinc-400">Click "+ New Context" to add a Chat or Code box.</p>
            </div>
          </div>
        )}

        {openNode && (
          <BoxOverlay
            node={openNode}
            onClose={closeBox}
            onRename={() => renameBox(openNode.id)}
            onUpdateData={(changes) => updateBoxData(openNode.id, changes)}
          />
        )}
        {showNew && <NewBoxDialog onCreated={addBox} onClose={() => setShowNew(false)} />}
        {dryRun && <DryRunDialog plan={dryRun} onClose={() => setDryRun(null)} />}
      </div>
    </CanvasContext.Provider>
  );
}

// The message strip at the top-center of the canvas.
function RunBanner({ run, banner, onOpenWaiting, onGate, onDismiss }) {
  let tone, icon, text, action;
  if (banner) {
    tone = banner.tone;
    icon = <XCircle size={15} />;
    text = banner.text;
  } else if (run && !run.dismissed) {
    if (run.status === "running") {
      const done = Object.values(run.nodes).filter((n) => ["done", "skipped"].includes(n.status)).length;
      tone = "violet";
      icon = <span className="h-2 w-2 animate-pulse rounded-full bg-orange-700" />;
      text = `Running… ${done} of ${run.order.length} boxes finished`;
    } else if (run.status === "waiting" && run.gate_node) {
      // A box marked "Pause before running" is waiting for you.
      tone = "amber";
      icon = <PauseCircle size={15} />;
      text = run.message;
      action = (
        <span className="flex shrink-0 gap-1.5">
          <button onClick={() => onGate(true)} className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-500">
            Continue
          </button>
          <button onClick={() => onGate(false)} className="rounded-md bg-red-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-500">
            Stop here
          </button>
        </span>
      );
    } else if (run.status === "waiting") {
      tone = "amber";
      icon = <Hand size={15} />;
      text = run.message;
      action = (
        <button onClick={onOpenWaiting} className="rounded-md bg-amber-500 px-2 py-0.5 text-xs font-semibold text-black hover:bg-amber-400">
          Open box
        </button>
      );
    } else if (run.status === "done") {
      tone = "green";
      icon = <CheckCircle2 size={15} />;
      text = "Run finished. Each box shows its output.";
    } else {
      tone = run.status === "stopped" ? "zinc" : "red";
      icon = <XCircle size={15} />;
      text = run.message;
    }
  }
  if (!text) return null;

  const styles = {
    violet: "border-orange-300/60 bg-orange-50 text-orange-900",
    amber: "border-amber-400/60 bg-amber-50 text-amber-900",
    green: "border-emerald-300/60 bg-emerald-50 text-emerald-900",
    red: "border-red-300/60 bg-red-50 text-red-900",
    zinc: "border-zinc-300 bg-zinc-100/90 text-zinc-800",
  };
  const finished = banner || (run && !["running", "waiting"].includes(run.status));
  return (
    // mt-14: sits BELOW the toolbars at the top, so it never covers the Stop button.
    <div className={`mt-14 flex max-w-xl items-center gap-2 rounded-xl border px-3 py-2 text-sm shadow-lg backdrop-blur ${styles[tone]}`}>
      {icon}
      <span>{text}</span>
      {action}
      {finished && (
        <button onClick={onDismiss} title="Dismiss" className="ml-1 opacity-60 hover:opacity-100">
          <X size={14} />
        </button>
      )}
    </div>
  );
}

// The Dry run window: the run plan, box by box. Nothing has been sent to the AI.
function DryRunDialog({ plan, onClose }) {
  return (
    <div className="absolute inset-0 z-30 grid place-items-center bg-black/30 p-6" onClick={onClose}>
      <div className="flex max-h-full w-[640px] flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-zinc-200 px-5 py-3">
          <ScanSearch size={17} className="text-orange-600" />
          <h2 className="flex-1 font-semibold text-zinc-900">Dry run: what would happen</h2>
          <button onClick={onClose} className="rounded p-1 text-zinc-500 hover:bg-zinc-200">
            <X size={16} />
          </button>
        </div>
        <p className="border-b border-zinc-100 px-5 py-2 text-xs text-zinc-500">
          Nothing was sent to the AI and nothing was changed. Limits for a real run: at most {plan.limits.max_steps} AI steps and{" "}
          {plan.limits.max_minutes} minutes of work (time waiting for you doesn't count).
        </p>
        <ol className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {plan.steps.map((st, i) => (
            <li key={st.id} className={`rounded-xl border p-3 ${st.skip ? "border-zinc-200 bg-zinc-50 opacity-70" : "border-zinc-200"}`}>
              <p className="text-sm font-semibold text-zinc-900">
                {i + 1}. {st.name}{" "}
                <span className="ml-1 rounded bg-zinc-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-zinc-600">{st.kind}</span>
                {st.project && <span className="ml-2 text-xs font-normal text-zinc-500">in {st.project}</span>}
              </p>
              {st.inputs.length > 0 && <p className="mt-0.5 text-xs text-zinc-500">Gets input from: {st.inputs.join(", ")}</p>}
              {st.notes.map((n) => (
                <p key={n} className="mt-1 text-xs text-amber-800">• {n}</p>
              ))}
              {st.prompt && (
                <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-zinc-50 p-2 font-mono text-[11px] text-zinc-700">{st.prompt}</pre>
              )}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
