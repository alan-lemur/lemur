/*
  WHAT THIS FILE DOES:
  Shows the BEFORE/AFTER of a file change, line by line:
    red lines with "-"   = removed (only in the BEFORE version)
    green lines with "+" = added   (only in the AFTER version)
    gray lines           = unchanged
  Long runs of unchanged lines are folded into "⋯ 12 unchanged lines" so the
  actual changes are easy to spot. The two number columns are the line numbers
  in the old file and the new file.
*/
import { diffLines } from "diff";

const CONTEXT = 3; // unchanged lines to keep around each change

export function diffStats(before, after) {
  let added = 0;
  let removed = 0;
  for (const part of diffLines(before ?? "", after ?? "")) {
    const n = splitLines(part.value).length;
    if (part.added) added += n;
    else if (part.removed) removed += n;
  }
  return { added, removed };
}

function splitLines(text) {
  const lines = text.split("\n");
  if (lines[lines.length - 1] === "") lines.pop(); // ignore the empty piece after a final newline
  return lines;
}

export default function DiffView({ before, after }) {
  // 1. Build a flat list of rows: {kind: "add"|"del"|"same", text, oldNo, newNo}
  const rows = [];
  let oldNo = 1;
  let newNo = 1;
  for (const part of diffLines(before ?? "", after ?? "")) {
    for (const text of splitLines(part.value)) {
      if (part.added) rows.push({ kind: "add", text, newNo: newNo++ });
      else if (part.removed) rows.push({ kind: "del", text, oldNo: oldNo++ });
      else rows.push({ kind: "same", text, oldNo: oldNo++, newNo: newNo++ });
    }
  }

  // 2. Fold long unchanged stretches, keeping CONTEXT lines next to each change.
  const keep = rows.map((r, i) =>
    r.kind !== "same" ||
    rows.slice(Math.max(0, i - CONTEXT), i + CONTEXT + 1).some((x) => x.kind !== "same")
  );
  const shown = [];
  for (let i = 0; i < rows.length; i++) {
    if (keep[i]) {
      shown.push(rows[i]);
    } else {
      let j = i;
      while (j < rows.length && !keep[j]) j++;
      shown.push({ kind: "fold", count: j - i });
      i = j - 1;
    }
  }

  if (rows.length === 0) return <div className="p-3 text-xs text-zinc-500">(empty file)</div>;

  return (
    <div className="max-h-96 overflow-auto font-mono text-[12px] leading-[1.6]">
      <table className="w-full border-collapse">
        <tbody>
          {shown.map((r, i) =>
            r.kind === "fold" ? (
              <tr key={i} className="bg-zinc-100/60 text-zinc-500">
                <td colSpan={4} className="px-3 py-0.5 text-center">⋯ {r.count} unchanged line{r.count > 1 ? "s" : ""}</td>
              </tr>
            ) : (
              <tr
                key={i}
                className={r.kind === "add" ? "bg-emerald-500/10" : r.kind === "del" ? "bg-red-500/10" : ""}
              >
                <td className="w-8 select-none pr-1 text-right text-zinc-400">{r.oldNo ?? ""}</td>
                <td className="w-8 select-none pr-2 text-right text-zinc-400">{r.newNo ?? ""}</td>
                <td className={`w-4 select-none ${r.kind === "add" ? "text-emerald-600" : r.kind === "del" ? "text-red-600" : "text-zinc-300"}`}>
                  {r.kind === "add" ? "+" : r.kind === "del" ? "-" : " "}
                </td>
                <td className={`whitespace-pre pr-3 ${r.kind === "add" ? "text-emerald-900" : r.kind === "del" ? "text-red-800" : "text-zinc-600"}`}>
                  {r.text || " "}
                </td>
              </tr>
            )
          )}
        </tbody>
      </table>
    </div>
  );
}
