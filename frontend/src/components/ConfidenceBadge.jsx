/*
  WHAT THIS FILE DOES:
  The "Confidence 82%" pill under longer AI answers (backend/confidence.py).
  Click it for what the number is made of:
    - Certainty: how sure the model was of the words it wrote
    - Support: how much of the answer matches your documents (when documents were used)
    - The names/numbers it was least sure about, worth double-checking
  Green = high (80%+), amber = medium (60-79%), red = low: check before relying on it.
*/
import { useState } from "react";
import { Gauge } from "lucide-react";

function level(score) {
  if (score >= 80) return { label: "High", cls: "border-emerald-200 bg-emerald-50 text-emerald-800" };
  if (score >= 60) return { label: "Medium", cls: "border-amber-200 bg-amber-50 text-amber-800" };
  return { label: "Low: double-check this", cls: "border-red-200 bg-red-50 text-red-800" };
}

export default function ConfidenceBadge({ confidence }) {
  const [open, setOpen] = useState(false);
  if (!confidence) return null;
  const { label, cls } = level(confidence.score);
  return (
    <div className="mt-2 text-[11px]">
      <button
        onClick={() => setOpen((o) => !o)}
        title="How confident this answer is. Click for details."
        className={`flex items-center gap-1 rounded-md border px-2 py-0.5 font-medium ${cls}`}
      >
        <Gauge size={11} /> Confidence {confidence.score}% · {label}
      </button>
      {open && (
        <div className="mt-1.5 max-w-md space-y-1 rounded-lg border border-zinc-200 bg-white p-2.5 leading-relaxed text-zinc-600 shadow-sm">
          {confidence.certainty != null && (
            <p>
              <span className="font-medium text-zinc-800">Certainty {confidence.certainty}%</span>: how sure the model was of the
              words it wrote. Made-up facts usually come with more hesitation.
            </p>
          )}
          {confidence.support != null && (
            <p>
              <span className="font-medium text-zinc-800">Support {confidence.support}%</span>: how much of the answer matches
              {confidence.notes_based ? " the readers' notes on your document" : " the passages from your documents"}.
            </p>
          )}
          {confidence.least_sure?.length > 0 && (
            <p>
              <span className="font-medium text-zinc-800">Least sure about</span>: {confidence.least_sure.join(", ")}. Worth
              checking.
            </p>
          )}
          <p className="text-zinc-400">An estimate, not a guarantee: a model can be confidently wrong, and freely worded correct answers can score lower.</p>
        </div>
      )}
    </div>
  );
}
