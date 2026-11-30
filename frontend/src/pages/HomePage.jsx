/*
  WHAT THIS FILE DOES:
  The Home page: the first thing you see when Lemur opens.

    - "Good morning, <name>" (click the pencil to set or change your name)
    - A quick summary: chats, messages this week, projects, pinned
    - Pick up where you left off: your pinned and most recent chats
    - Usage: how many messages you sent each week for the last 12 weeks,
      split into LOCAL (on your Mac) and CLOUD (Claude). Hover a bar for numbers.
    - Automation: the latest Assembly Line runs and how they ended

  Everything comes from backend/routes/home.py, counted from Lemur's own data.
  No AI is used, so it opens instantly.
*/
import { useEffect, useRef, useState } from "react";
import { Briefcase, Check, Pencil, Star, Workflow, MessageSquare, Table2, BarChart3 } from "lucide-react";
import { getHome, setHomeName } from "../api.js";

// Chart colors (checked to be easy to tell apart, including for color-blind eyes).
const LOCAL_COLOR = "#eb6834";
const CLOUD_COLOR = "#2a78d6";

function greeting() {
  const h = new Date().getHours();
  if (h < 5) return "Good evening";
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} d ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

export default function HomePage({ onOpenChat, onNavigate }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  function load() {
    getHome().then(setData).catch((e) => setError(e.message));
  }
  useEffect(load, []);

  if (error) return <p className="p-8 text-sm text-red-600">{error}</p>;
  if (!data) return null;
  const s = data.summary;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-8 py-10">
        <Greeting name={data.name} onSaved={load} />
        <p className="mt-1 text-sm text-zinc-500">
          {new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
        </p>

        {/* Summary tiles */}
        <div className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Tile label="Chats" value={s.chats} note={s.new_chats_this_week ? `${s.new_chats_this_week} new in the last 7 days` : "none new in the last 7 days"} />
          <Tile label="Messages, last 7 days" value={s.messages_this_week} note="that you sent, in every section" />
          <Tile label="Projects" value={s.projects} note={`${s.pinned} pinned chat${s.pinned === 1 ? "" : "s"}`} />
          <Tile label="Builds & lines" value={s.code_projects + s.canvases} note={`${s.code_projects} Code Builder, ${s.canvases} Assembly Line`} />
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-5">
          {/* Recent chats */}
          <Panel title="Pick up where you left off" className="lg:col-span-2">
            {data.recent.length === 0 && (
              <Empty text="No chats yet." action="Start one" onClick={() => onNavigate("chat")} />
            )}
            {data.recent.map((c) => (
              <button
                key={c.id}
                onClick={() => onOpenChat(c.id)}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm hover:bg-zinc-100"
              >
                {c.pinned ? <Star size={13} className="shrink-0 fill-amber-400 text-amber-500" /> : <MessageSquare size={13} className="shrink-0 text-zinc-400" />}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-zinc-800">{c.title}</span>
                  {c.project && (
                    <span className="flex items-center gap-1 text-[11px] text-zinc-500">
                      <Briefcase size={10} className="text-orange-600" /> {c.project}
                    </span>
                  )}
                </span>
                <span className="shrink-0 text-[11px] text-zinc-400">{ago(c.updated_at)}</span>
              </button>
            ))}
          </Panel>

          {/* Usage chart */}
          <Panel title="Usage, last 12 weeks" className="lg:col-span-3">
            <UsageChart usage={data.usage} cloudToday={data.cloud_today} />
          </Panel>
        </div>

        {/* Automation */}
        <Panel title="Automation updates" className="mt-6">
          {data.automation.length === 0 && (
            <Empty text="No Assembly Line runs yet. Results of your runs will show up here." action="Open Assembly Line" onClick={() => onNavigate("canvas")} />
          )}
          {data.automation.map((a, i) => (
            <AutomationRow key={i} entry={a} />
          ))}
        </Panel>
      </div>
    </div>
  );
}

// "Good morning, Alan" with a pencil to change the name.
function Greeting({ name, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(name);
  const inputRef = useRef(null);
  useEffect(() => setValue(name), [name]);
  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  async function save(e) {
    e.preventDefault();
    await setHomeName(value);
    setEditing(false);
    onSaved();
  }

  if (editing)
    return (
      <form onSubmit={save} className="flex items-center gap-2">
        <span className="text-3xl font-semibold text-zinc-900">{greeting()},</span>
        <input
          ref={inputRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          placeholder="your name"
          maxLength={40}
          className="w-56 rounded-lg border border-zinc-300 bg-white px-2 py-1 text-2xl outline-none focus:border-orange-500"
        />
        <button type="submit" title="Save" className="rounded-lg bg-zinc-950 p-2 text-white hover:bg-zinc-800">
          <Check size={16} />
        </button>
      </form>
    );

  return (
    <h1 className="group flex items-center gap-2 text-3xl font-semibold text-zinc-900">
      {greeting()}
      {name ? `, ${name}` : ""}
      <button
        onClick={() => setEditing(true)}
        title={name ? "Change your name" : "Add your name"}
        className={`rounded p-1 text-zinc-400 hover:bg-zinc-200 hover:text-zinc-700 ${name ? "opacity-0 group-hover:opacity-100" : ""}`}
      >
        {name ? <Pencil size={16} /> : <span className="text-sm font-normal text-orange-600">+ add your name</span>}
      </button>
    </h1>
  );
}

function Tile({ label, value, note }) {
  return (
    <div className="rounded-xl border border-zinc-200 bg-white px-4 py-3">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-0.5 text-2xl font-semibold text-zinc-900">{value}</p>
      <p className="text-[11px] text-zinc-400">{note}</p>
    </div>
  );
}

function Panel({ title, className = "", children }) {
  return (
    <section className={`rounded-xl border border-zinc-200 bg-white p-4 ${className}`}>
      <h2 className="mb-2 text-sm font-semibold text-zinc-900">{title}</h2>
      {children}
    </section>
  );
}

function Empty({ text, action, onClick }) {
  return (
    <div className="py-4 text-sm text-zinc-500">
      {text}{" "}
      <button onClick={onClick} className="font-medium text-orange-600 hover:underline">
        {action}
      </button>
    </div>
  );
}

const RUN_STYLE = [
  [/run ended/i, (d) => (/^(done|finished|complete)/i.test(d) ? "bg-emerald-100 text-emerald-800" : /^(error|failed)/i.test(d) ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-800")],
  [/started/i, () => "bg-sky-100 text-sky-800"],
  [/stopped|declined/i, () => "bg-amber-100 text-amber-800"],
];

function AutomationRow({ entry }) {
  const rule = RUN_STYLE.find(([re]) => re.test(entry.action));
  const pill = rule ? rule[1](entry.detail || "") : "bg-zinc-100 text-zinc-700";
  // "Assembly Line run ended" + detail "done: ... (3 AI steps)" -> a short status word
  const word = /run ended/i.test(entry.action) ? (entry.detail || "").split(":")[0] || "ended" : entry.action.replace("Assembly Line run ", "");
  return (
    <div className="flex items-start gap-3 border-b border-zinc-100 py-2 text-sm last:border-0">
      <Workflow size={14} className="mt-0.5 shrink-0 text-violet-600" />
      <div className="min-w-0 flex-1">
        <p className="text-zinc-800">{entry.action}</p>
        {entry.detail && <p className="truncate text-xs text-zinc-500">{entry.detail}</p>}
      </div>
      <span className={`shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium ${pill}`}>{word}</span>
      <span className="w-20 shrink-0 text-right text-[11px] text-zinc-400">{ago(entry.ts)}</span>
    </div>
  );
}

// Stacked bars: one per week, LOCAL on the bottom, CLOUD on top. Hover for numbers.
function UsageChart({ usage, cloudToday }) {
  const [hover, setHover] = useState(null);
  const [asTable, setAsTable] = useState(false);
  const total = usage.reduce((n, w) => n + w.local + w.cloud, 0);
  const max = Math.max(1, ...usage.map((w) => w.local + w.cloud));
  const W = 520, H = 170, pad = { l: 28, r: 4, t: 8, b: 22 };
  const plotH = H - pad.t - pad.b;
  const slot = (W - pad.l - pad.r) / usage.length;
  const barW = Math.min(26, slot * 0.6);
  const y = (v) => pad.t + plotH - (v / max) * plotH;
  const label = (w) => new Date(w.week + "T00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const ticks = [0, Math.round(max / 2), max].filter((v, i, a) => a.indexOf(v) === i);

  return (
    <div>
      <div className="mb-2 flex items-center gap-4 text-xs text-zinc-600">
        <Legend color={LOCAL_COLOR} text="Local (your Mac)" />
        <Legend color={CLOUD_COLOR} text="Cloud (Claude)" />
        <span className="ml-auto text-zinc-400">{total} messages sent</span>
        <button onClick={() => setAsTable((t) => !t)} title={asTable ? "Show chart" : "Show as table"} className="rounded p-1 text-zinc-500 hover:bg-zinc-100">
          {asTable ? <BarChart3 size={14} /> : <Table2 size={14} />}
        </button>
      </div>

      {asTable ? (
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-zinc-500">
              <th className="py-1 font-medium">Week of</th>
              <th className="py-1 text-right font-medium">Local</th>
              <th className="py-1 text-right font-medium">Cloud</th>
              <th className="py-1 text-right font-medium">Cloud cost</th>
            </tr>
          </thead>
          <tbody>
            {[...usage].reverse().map((w) => (
              <tr key={w.week} className="border-t border-zinc-100 text-zinc-700">
                <td className="py-1">{label(w)}</td>
                <td className="py-1 text-right">{w.local}</td>
                <td className="py-1 text-right">{w.cloud}</td>
                <td className="py-1 text-right">${w.cloud_cost.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Messages sent per week, local and cloud">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#e4e4e7" strokeWidth="1" />
                <text x={pad.l - 6} y={y(t) + 3} textAnchor="end" fontSize="10" fill="#a1a1aa">{t}</text>
              </g>
            ))}
            {usage.map((w, i) => {
              const x = pad.l + i * slot + (slot - barW) / 2;
              const localTop = y(w.local);
              const cloudTop = y(w.local + w.cloud);
              const gap = w.local && w.cloud ? 2 : 0; // a thin gap between the two parts
              return (
                <g key={w.week} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                  {/* invisible full-height hover target, bigger than the bar */}
                  <rect x={pad.l + i * slot} y={pad.t} width={slot} height={plotH} fill={hover === i ? "#f4f4f5" : "transparent"} />
                  {w.local > 0 && <Bar x={x} y={localTop} w={barW} h={y(0) - localTop} color={LOCAL_COLOR} roundTop={!w.cloud} />}
                  {w.cloud > 0 && <Bar x={x} y={cloudTop} w={barW} h={localTop - cloudTop - gap} color={CLOUD_COLOR} roundTop />}
                  {(i % 2 === 1 || usage.length <= 6) && (
                    <text x={x + barW / 2} y={H - 6} textAnchor="middle" fontSize="10" fill="#a1a1aa">{label(w)}</text>
                  )}
                </g>
              );
            })}
          </svg>
          {hover !== null && (
            <div
              className="pointer-events-none absolute top-0 rounded-lg bg-zinc-950 px-2.5 py-1.5 text-xs text-white shadow-lg"
              style={{ left: `${((pad.l + hover * slot + slot / 2) / W) * 100}%`, transform: "translateX(-50%)" }}
            >
              <p className="font-medium">Week of {label(usage[hover])}</p>
              <p><span style={{ color: LOCAL_COLOR }}>■</span> Local: {usage[hover].local}</p>
              <p><span style={{ color: CLOUD_COLOR }}>■</span> Cloud: {usage[hover].cloud}{usage[hover].cloud_cost ? ` ($${usage[hover].cloud_cost.toFixed(2)})` : ""}</p>
            </div>
          )}
        </div>
      )}
      {cloudToday?.spent > 0 && (
        <p className="mt-2 text-xs text-zinc-500">
          Claude today: ${cloudToday.spent.toFixed(2)} of your ${cloudToday.cap.toFixed(2)} daily limit.
        </p>
      )}
    </div>
  );
}

// A bar with 4px rounded corners on the top only (the bottom sits flat on the axis).
function Bar({ x, y, w, h, color, roundTop }) {
  if (h <= 0) return null;
  const r = roundTop ? Math.min(4, h, w / 2) : 0;
  const d = `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
  return <path d={d} fill={color} />;
}

function Legend({ color, text }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: color }} />
      {text}
    </span>
  );
}
