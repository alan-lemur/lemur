/*
  WHAT THIS FILE DOES:
  Splits the Code Builder AI's reply into pieces so we can show them nicely:
     "I'll create a file." <write_file path="a.py">...</write_file> "Done!"
  becomes
     [ {type:"text", text:"I'll create a file."}, {type:"action", index:0}, {type:"text", text:"Done!"} ]
  Each action piece is then drawn as a card (diff, command, etc.) instead of raw tags.

  The pattern below must match the one in backend/code_tools/agent.py, so
  action number N here is the same action number N the backend stored.
*/

const PATH = String.raw`path\s*=\s*["']([^"']*)["']`;
const TAG_RE = new RegExp(
  [
    String.raw`<write_file\s+${PATH}\s*>[\s\S]*?<\/write_file>`,
    String.raw`<read_file\s+${PATH}\s*\/?>(?:\s*<\/read_file>)?`,
    String.raw`<read_file>\s*[^<]+?\s*<\/read_file>`,
    String.raw`<list_files(?:\s+${PATH})?\s*\/?>(?:\s*<\/list_files>)?`,
    String.raw`<run_command>[\s\S]*?<\/run_command>`,
  ].join("|"),
  "g"
);

export function splitAgentMessage(content, streaming = false) {
  const parts = [];
  let last = 0;
  let index = 0;
  for (const m of content.matchAll(TAG_RE)) {
    if (m.index > last) parts.push({ type: "text", text: content.slice(last, m.index) });
    parts.push({ type: "action", index: index++ });
    last = m.index + m[0].length;
  }
  let rest = content.slice(last);

  // While the AI is still typing, hide a half-written tag and show "working on it" instead.
  if (streaming) {
    const open = rest.search(/<(write_file|run_command|read_file|list_files)\b/);
    if (open !== -1) {
      const tail = rest.slice(open);
      const path = tail.match(/path\s*=\s*["']([^"']*)/)?.[1];
      const kind = tail.match(/^<(\w+)/)[1];
      if (rest.slice(0, open).trim()) parts.push({ type: "text", text: rest.slice(0, open) });
      parts.push({ type: "partial", kind, path });
      return parts;
    }
    rest = rest.replace(/<[a-z_]*$/, ""); // e.g. "<wri" at the very end
  }
  if (rest.trim()) parts.push({ type: "text", text: rest });
  return parts;
}

// Removes terminal color codes (like "\x1b[32m") that some programs print.
export function stripAnsi(text) {
  return text.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "");
}
