/*
  WHAT THIS FILE DOES:
  The Activity page: Lemur's diary (backend/activity.py). Every AI request,
  approval, command, model call (LOCAL or CLOUD), login, backup, Safe mode
  change, and Emergency Stop is listed here, newest first.

  - Search box: finds words in any entry (e.g. "rm", "Claude", a file name)
  - Category menu: show just one kind (code, security, ...)
  - Export CSV: downloads what you're looking at, to open in Numbers or Excel
  Secrets (API keys, passwords) are hidden before entries are saved.
*/
import { useEffect, useState } from "react";
import { Download, RefreshCw, Search } from "lucide-react";
import { activityExportUrl, listActivity } from "../api.js";

const CATEGORY_STYLE = {
  security: "bg-sky-100 text-sky-800",
  safety: "bg-red-100 text-red-800",
  code: "bg-orange-100 text-orange-800",
  chat: "bg-zinc-200 text-zinc-700",
  canvas: "bg-violet-100 text-violet-800",
  training: "bg-emerald-100 text-emerald-800",
  data: "bg-amber-100 text-amber-800",
};

export default function ActivityPage() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [data, setData] = useState({ categories: [], entries: [] });
  const [more, setMore] = useState(true);
  const [error, setError] = useState(null);

  function load() {
    listActivity({ q, category })
      .then((d) => {
        setData(d);
        setMore(d.entries.length === 200);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }

  // Search as you type, but wait 300 ms after the last key so we don't ask on every letter.
  useEffect(() => {
    const t = setTimeout(load, 300);
    return () => clearTimeout(t);
  }, [q, category]); // eslint-disable-line react-hooks/exhaustive-deps

  async function loadMore() {
    const last = data.entries[data.entries.length - 1];
    const d = await listActivity({ q, category, beforeId: last.id });
    setData((prev) => ({ ...prev, entries: [...prev.entries, ...d.entries] }));
    setMore(d.entries.length === 200);
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 flex-wrap items-center gap-3 border-b border-zinc-300/70 px-6 py-4">
        <h1 className="mr-2 text-xl font-semibold text-zinc-900">Activity</h1>
        <label className="flex min-w-[240px] flex-1 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-3">
          <Search size={14} className="text-zinc-400" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search (e.g. rm, Claude, hi.py)"
            className="flex-1 bg-transparent py-2 text-sm outline-none"
          />
        </label>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-lg border border-zinc-200 bg-white px-3 py-2 text-sm"
        >
          <option value="">All categories</option>
          {data.categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <button onClick={load} className="flex items-center gap-1.5 rounded-lg px-2 py-2 text-sm text-zinc-600 hover:bg-zinc-200">
          <RefreshCw size={14} /> Refresh
        </button>
        <a
          href={activityExportUrl(q, category)}
          download
          className="flex items-center gap-1.5 rounded-lg bg-zinc-950 px-3 py-2 text-sm font-medium text-white hover:bg-zinc-800"
        >
          <Download size={14} /> Export CSV
        </a>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-4">
        {error && <p className="mb-3 text-sm text-red-600">{error}</p>}
        {data.entries.length === 0 && !error && <p className="text-sm text-zinc-500">Nothing logged yet{q || category ? " that matches" : ""}.</p>}
        <table className="w-full table-fixed text-sm">
          <tbody>
            {data.entries.map((e) => (
              <tr key={e.id} className="border-b border-zinc-200/80 align-top">
                <td className="w-40 py-2 pr-3 text-xs text-zinc-500">{new Date(e.ts * 1000).toLocaleString()}</td>
                <td className="w-24 py-2 pr-3">
                  <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${CATEGORY_STYLE[e.category] || "bg-zinc-200"}`}>{e.category}</span>
                </td>
                <td className="py-2 pr-3">
                  <p className="font-medium text-zinc-900">{e.action}</p>
                  {e.detail && <p className="break-words font-mono text-xs text-zinc-600">{e.detail}</p>}
                </td>
                <td
                  className={`w-36 py-2 text-xs ${
                    /blocked|failed|error|high/.test(e.status || "") ? "font-medium text-red-700" : "text-zinc-500"
                  }`}
                >
                  {e.status}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {more && data.entries.length > 0 && (
          <button onClick={loadMore} className="mt-3 rounded-lg border border-zinc-300 px-3 py-1.5 text-sm text-zinc-700 hover:bg-zinc-200">
            Load older entries
          </button>
        )}
      </div>
    </div>
  );
}
