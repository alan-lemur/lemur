/*
  WHAT THIS FILE DOES:
  The little LOCAL / CLOUD tag on each message, so you always know where it went:
    LOCAL -> handled by a model on your Mac (Ollama). Nothing left your computer.
    CLOUD -> sent to Claude on Anthropic's servers (costs money; see Settings).
  Hover it to see which model. Messages from before this feature have no tag.
*/
import { Cloud, Laptop } from "lucide-react";

export default function WhereBadge({ provider, model }) {
  if (!provider) return null;
  const cloud = provider === "anthropic";
  return (
    <span
      title={cloud ? `Sent to Claude (${model}) on Anthropic's servers` : `Stayed on your Mac (${model})`}
      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold tracking-wide ${
        cloud ? "bg-sky-100 text-sky-800" : "bg-zinc-200 text-zinc-600"
      }`}
    >
      {cloud ? <Cloud size={10} /> : <Laptop size={10} />}
      {cloud ? "CLOUD" : "LOCAL"}
    </span>
  );
}
