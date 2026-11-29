/*
  WHAT THIS FILE DOES:
  How a connection line between two boxes looks. In the middle of each line is a
  small label saying WHAT gets passed along when the run reaches it:
      "message + files"  ->  the box's final reply AND any files it made
      "message"          ->  only the final reply
      "files"            ->  only the files
  Click the label to switch between these. Click the × to delete the line.
  While the next box is working, the line animates.
*/
import { useContext } from "react";
import { BaseEdge, EdgeLabelRenderer, getBezierPath } from "@xyflow/react";
import { X } from "lucide-react";
import { CanvasContext } from "./BoxNode.jsx";

const MODES = ["both", "message", "files"];
const LABEL = { both: "message + files", message: "message", files: "files" };

export default function FlowEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, target, selected }) {
  const { updateEdgeData, deleteEdge, run, busy } = useContext(CanvasContext);
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  const send = data?.send || "both";
  const targetStatus = run?.nodes?.[target]?.status;
  const active = targetStatus === "running" || targetStatus === "waiting";

  const color = active ? "#F97316" : selected ? "#3F3F46" : "#A1A1AA";

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        style={{ stroke: color, strokeWidth: active ? 2.5 : 2, strokeDasharray: active ? "6 4" : undefined }}
        className={active ? "edge-flowing" : ""}
      />
      <EdgeLabelRenderer>
        {/* Labels are regular HTML placed over the canvas. "nodrag nopan" lets you click them. */}
        <div
          className="nodrag nopan group absolute flex items-center gap-0.5"
          style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`, pointerEvents: "all" }}
        >
          <button
            disabled={busy}
            onClick={() => updateEdgeData(id, { send: MODES[(MODES.indexOf(send) + 1) % MODES.length] })}
            title="What gets passed along this line. Click to change."
            className="rounded-full border border-zinc-300 bg-[#FFFFFF] px-2 py-0.5 text-[10px] text-zinc-700 hover:border-zinc-500 hover:text-zinc-950 disabled:cursor-default"
          >
            {LABEL[send]}
          </button>
          {!busy && (
            <button
              onClick={() => deleteEdge(id)}
              title="Delete this line"
              className="grid h-4 w-4 place-items-center rounded-full bg-zinc-200 text-zinc-600 opacity-0 hover:bg-red-100 hover:text-zinc-950 group-hover:opacity-100"
            >
              <X size={10} />
            </button>
          )}
        </div>
      </EdgeLabelRenderer>
    </>
  );
}
