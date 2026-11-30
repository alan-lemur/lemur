/*
  WHAT THIS FILE DOES:
  The Settings page. It lets you:
    - see whether Ollama (the local model runner) is working, and which models you have
    - pick the active model
    - paste in an optional Claude API key to use cloud models
    - log out, change your password, and turn network access on/off (Security card)
    - back up and restore your chats, canvases, settings, and model versions
    - turn Safe mode on/off (no commands, no internet, no plugins)
    - set the Assembly Line limits (max AI steps and minutes per run)
    - privacy: auto-delete old chats, and "Delete all data"
    - command safety: time/memory/CPU limits, Docker, and the network allowlist
    - Security check: look for known security holes in Lemur's libraries
*/
import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, KeyRound, RefreshCw, ShieldAlert, LogOut, Archive, RotateCcw, FolderOpen, ShieldCheck, Trash2 } from "lucide-react";
import ModelPicker from "../components/ModelPicker.jsx";
import {
  getSettings, listModels, updateSettings, getAuthStatus, logout, changePassword, setNetworkAccess,
  listBackups, createBackup, restoreBackup, revealBackups, getSafeMode, setSafeMode,
  getPrivacy, setAutoDelete, deleteAllData, showRecoveryKey, importRecoveryKey,
  getCommandSafety, setCommandSafety, getSecurityCheck, runSecurityCheck,
} from "../api.js";

export default function SettingsPage() {
  const [settings, setSettings] = useState(null);
  const [models, setModels] = useState(null);
  const [keyInput, setKeyInput] = useState("");
  const [saved, setSaved] = useState("");
  // Changing this number forces the ModelPicker to reload its list.
  const [pickerKey, setPickerKey] = useState(0);

  function load() {
    getSettings().then(setSettings);
    listModels().then(setModels);
    setPickerKey((k) => k + 1);
  }

  useEffect(load, []);

  async function saveKey(value) {
    const updated = await updateSettings({ anthropic_api_key: value });
    setSettings(updated);
    setKeyInput("");
    setSaved(value ? "Key saved." : "Key removed.");
    setTimeout(() => setSaved(""), 2000);
    load();
  }

  const ollama = models?.ollama;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-2xl px-8 py-10">
        <div className="mb-8 flex items-center justify-between">
          <h1 className="text-2xl font-semibold text-zinc-900">Settings</h1>
          <button onClick={load} className="flex items-center gap-1.5 text-sm text-zinc-600 hover:text-zinc-900">
            <RefreshCw size={14} /> Refresh
          </button>
        </div>

        {/* Active model */}
        <Card title="Active model" subtitle="The AI 'brain' used by Chat, Code Builder, and Assembly Line.">
          <ModelPicker key={pickerKey} />
        </Card>
        <MemoryCard key={"mem" + pickerKey} />
        <AnswersCard />

        {/* Ollama status */}
        <Card title="Local models (Ollama)" subtitle="Free, private models that run on your Mac.">
          {!models ? (
            <p className="text-sm text-zinc-500">Checking…</p>
          ) : ollama.error ? (
            <div className="space-y-2 text-sm">
              <Status ok={false} text={ollama.error} />
              <p className="text-zinc-600">
                Not installed yet? Download it from{" "}
                <a href="https://ollama.com/download" target="_blank" rel="noreferrer" className="text-orange-600 underline">
                  ollama.com/download
                </a>
                . Already installed? Open it from Applications → Ollama, then click Refresh.
              </p>
            </div>
          ) : (
            <div className="space-y-2 text-sm">
              <Status ok text={`Ollama is running, with ${ollama.models.length} model(s) downloaded.`} />
              {ollama.models.length === 0 && (
                <p className="text-zinc-600">
                  Download the default model by running this in Terminal:{" "}
                  <code className="rounded bg-zinc-200 px-1.5 py-0.5">ollama pull qwen2.5-coder:7b</code>
                </p>
              )}
              <ul className="ml-1 space-y-0.5 text-zinc-600">
                {ollama.models.map((m) => (
                  <li key={m}>• {m}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        {/* Claude API key */}
        <Card
          title="Claude (optional, cloud)"
          subtitle="Paste an Anthropic API key to also use Claude models. Messages sent to Claude leave your computer and cost money per use."
        >
          <div className="mb-3">
            <Status
              ok={settings?.has_anthropic_key}
              text={
                settings?.has_anthropic_key
                  ? settings.key_storage === "keychain"
                    ? "A key is saved, locked in your Mac's Keychain (not in Lemur's files)."
                    : "A key is saved in data/secrets.env (only your user can read it)."
                  : "No key saved. Local models only."
              }
            />
          </div>
          <div className="flex gap-2">
            <div className="flex flex-1 items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-3">
              <KeyRound size={14} className="text-zinc-500" />
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder="sk-ant-…"
                className="flex-1 bg-transparent py-2 text-sm outline-none"
              />
            </div>
            <button
              onClick={() => saveKey(keyInput)}
              disabled={!keyInput.trim()}
              className="rounded-lg bg-orange-500 px-4 text-sm font-medium text-white hover:bg-orange-600 disabled:bg-zinc-200 disabled:text-zinc-400"
            >
              Save
            </button>
            {settings?.has_anthropic_key && (
              <button onClick={() => saveKey("")} className="rounded-lg border border-zinc-300 px-3 text-sm text-zinc-700 hover:bg-zinc-200">
                Remove
              </button>
            )}
          </div>
          {saved && <p className="mt-2 text-xs text-emerald-600">{saved}</p>}
          {settings?.cloud && <CloudGuards cloud={settings.cloud} onChanged={load} />}
        </Card>

        <SafeModeCard />
        <LimitsCard />
        <MenuBarCard />
        <CommandSafetyCard />
        <SecurityCheckCard />
        <SecurityCard />
        <BackupCard />
        <PrivacyCard />
      </div>
    </div>
  );
}

function Card({ title, subtitle, children }) {
  return (
    <section className="mb-5 rounded-xl border border-zinc-200 bg-white shadow-sm p-5">
      <h2 className="font-medium text-zinc-900">{title}</h2>
      <p className="mb-4 mt-0.5 text-sm text-zinc-500">{subtitle}</p>
      {children}
    </section>
  );
}

function Status({ ok, text }) {
  return (
    <div className={`flex items-start gap-2 text-sm ${ok ? "text-emerald-700" : "text-amber-700"}`}>
      {ok ? <CheckCircle2 size={16} className="mt-0.5 shrink-0" /> : <XCircle size={16} className="mt-0.5 shrink-0" />}
      <span>{text}</span>
    </div>
  );
}

// ---- Security: log out, change password, network access ------------------------
function SecurityCard() {
  const [auth, setAuth] = useState(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [netPassword, setNetPassword] = useState("");
  const [message, setMessage] = useState({ text: "", ok: true });

  const load = () => getAuthStatus().then(setAuth);
  useEffect(() => {
    load();
  }, []);

  function show(text, ok = true) {
    setMessage({ text, ok });
  }

  async function onChangePassword() {
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      show("Password changed.");
    } catch (e) {
      show(e.message, false);
    }
  }

  async function onNetwork(turnOn) {
    if (
      turnOn &&
      !window.confirm(
        "Turn on network access?\n\nOther computers and phones on the same Wi-Fi will be able to reach Lemur's login page. " +
          "Anyone who knows your password could then chat, edit files in your projects, and run commands. " +
          "The connection is not encrypted, so only do this on a network you trust (never public Wi-Fi)."
      )
    )
      return;
    try {
      const r = await setNetworkAccess(netPassword, turnOn);
      setNetPassword("");
      show(r.note);
      load();
    } catch (e) {
      show(e.message, false);
    }
  }

  if (!auth) return null;
  const input = "flex-1 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm outline-none";

  return (
    <Card title="Security" subtitle="Lemur asks for your password each time it opens. It only accepts connections from this Mac unless you turn on network access.">
      <div className="space-y-5">
        <button
          onClick={() => logout().then(() => window.dispatchEvent(new Event("lemur:logged-out")))}
          className="flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-1.5 text-sm text-zinc-700 hover:bg-zinc-200"
        >
          <LogOut size={14} /> Log out
        </button>

        <div>
          <p className="mb-2 text-sm font-medium text-zinc-800">Change password</p>
          <div className="flex gap-2">
            <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} placeholder="Current password" className={input} />
            <input type="password" value={next} onChange={(e) => setNext(e.target.value)} placeholder="New password" className={input} />
            <button
              onClick={onChangePassword}
              disabled={!current || !next}
              className="rounded-lg bg-orange-500 px-4 text-sm font-medium text-white hover:bg-orange-600 disabled:bg-zinc-200 disabled:text-zinc-400"
            >
              Change
            </button>
          </div>
        </div>

        <div>
          <p className="flex items-center gap-1.5 text-sm font-medium text-zinc-800">
            <ShieldAlert size={15} className={auth.network_access ? "text-red-600" : "text-zinc-500"} />
            Network access: {auth.network_access ? <span className="text-red-600">ON</span> : "off (recommended)"}
          </p>
          <p className="mb-2 mt-0.5 text-xs text-zinc-500">
            {auth.network_access !== auth.serving_network
              ? "Changed. Quit and reopen Lemur for this to take effect."
              : auth.network_access
                ? "Other devices on your network can reach Lemur's login page."
                : "Only this Mac can reach Lemur. Turning this on lets other devices on your Wi-Fi log in."}
          </p>
          <div className="flex gap-2">
            <input type="password" value={netPassword} onChange={(e) => setNetPassword(e.target.value)} placeholder="Your password" className={input} />
            <button
              onClick={() => onNetwork(!auth.network_access)}
              disabled={!netPassword}
              className={`rounded-lg px-4 text-sm font-medium disabled:bg-zinc-200 disabled:text-zinc-400 ${
                auth.network_access ? "bg-zinc-950 text-white hover:bg-zinc-800" : "border border-red-300 text-red-700 hover:bg-red-50"
              }`}
            >
              {auth.network_access ? "Turn off" : "Turn on…"}
            </button>
          </div>
        </div>

        {message.text && <p className={`text-xs ${message.ok ? "text-emerald-600" : "text-red-600"}`}>{message.text}</p>}
      </div>
    </Card>
  );
}

// ---- Backup & Restore ------------------------------------------------------------
function BackupCard() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ text: "", ok: true });

  const load = () => listBackups().then(setData).catch((e) => setMessage({ text: e.message, ok: false }));
  useEffect(() => {
    load();
  }, []);

  async function backUp() {
    setBusy(true);
    try {
      const b = await createBackup();
      setMessage({ text: `Backed up to ${b.name}.`, ok: true });
      load();
    } catch (e) {
      setMessage({ text: e.message, ok: false });
    }
    setBusy(false);
  }

  async function restore(b) {
    const when = new Date(b.created_at * 1000).toLocaleString();
    if (
      !window.confirm(
        `Restore the backup from ${when}?\n\nYour current chats, canvases, training examples, and settings will be REPLACED by the ones in this backup. ` +
          "Lemur makes a \"before-restore\" backup first, so you can switch back. Your password and Claude key stay as they are now."
      )
    )
      return;
    setBusy(true);
    try {
      await restoreBackup(b.name);
      window.alert("Restored. Lemur will now reload.");
      window.location.reload();
    } catch (e) {
      setMessage({ text: e.message, ok: false });
      setBusy(false);
    }
  }

  const size = (n) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
  const what = (c) => (c ? `${c.chats} chats, ${c.canvases} canvases, ${c.training_examples} training examples, ${c.model_versions} model versions` : "");

  return (
    <Card
      title="Backup & Restore"
      subtitle="Saves your chats, canvases, training examples, model versions (LoRA add-ons), settings, and Context files into one .zip. Passwords and API keys are never included."
    >
      <div className="mb-3 flex flex-wrap gap-2">
        <button
          onClick={backUp}
          disabled={busy}
          className="flex items-center gap-1.5 rounded-lg bg-orange-500 px-4 py-2 text-sm font-medium text-white hover:bg-orange-600 disabled:opacity-50"
        >
          <Archive size={14} /> {busy ? "Working…" : "Back up now"}
        </button>
        <button onClick={() => revealBackups()} className="flex items-center gap-1.5 rounded-lg border border-zinc-300 px-3 py-2 text-sm text-zinc-700 hover:bg-zinc-200">
          <FolderOpen size={14} /> Show in Finder
        </button>
      </div>
      {data && <p className="mb-2 text-xs text-zinc-500">Saved in {data.folder}</p>}
      {data?.backups.length === 0 && <p className="text-sm text-zinc-500">No backups yet.</p>}
      <ul className="divide-y divide-zinc-100">
        {data?.backups.slice(0, 10).map((b) => (
          <li key={b.name} className="flex items-center gap-3 py-2 text-sm">
            <div className="min-w-0 flex-1">
              <p className="text-zinc-800">
                {new Date(b.created_at * 1000).toLocaleString()}
                {b.kind === "before-restore" && <span className="ml-2 rounded bg-zinc-100 px-1.5 py-0.5 text-[11px] text-zinc-600">auto, before a restore</span>}
                {b.broken && <span className="ml-2 text-[11px] text-red-600">damaged</span>}
              </p>
              <p className="truncate text-xs text-zinc-500">
                {size(b.size)} · {what(b.counts)}
              </p>
            </div>
            {!b.broken && (
              <button
                onClick={() => restore(b)}
                disabled={busy}
                className="flex items-center gap-1 rounded-md border border-zinc-300 px-2.5 py-1 text-xs text-zinc-700 hover:bg-zinc-200 disabled:opacity-50"
              >
                <RotateCcw size={12} /> Restore
              </button>
            )}
          </li>
        ))}
      </ul>
      {message.text && <p className={`mt-2 text-xs ${message.ok ? "text-emerald-600" : "text-red-600"}`}>{message.text}</p>}
    </Card>
  );
}

// ---- Safe mode -------------------------------------------------------------------
function SafeModeCard() {
  const [on, setOn] = useState(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getSafeMode().then((r) => setOn(r.on));
  }, []);

  async function toggle() {
    setError("");
    try {
      const r = await setSafeMode(!on, password);
      setOn(r.on);
      setPassword("");
      window.dispatchEvent(new Event("lemur:safe-mode")); // tell the sidebar and banner
    } catch (e) {
      setError(e.message);
    }
  }

  if (on === null) return null;
  return (
    <Card
      title="Safe mode"
      subtitle="A lockdown switch. While it's on: no terminal commands (yours or the AI's), no internet (Claude and downloads are off), and no plugins. Local chat and approved file edits still work."
    >
      <div className="flex flex-wrap items-center gap-3">
        <span className={`flex items-center gap-1.5 text-sm font-medium ${on ? "text-emerald-700" : "text-zinc-600"}`}>
          <ShieldCheck size={16} /> Safe mode is {on ? "ON" : "off"}
        </span>
        {on && (
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password to turn off"
            className="flex-1 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm outline-none"
          />
        )}
        <button
          onClick={toggle}
          disabled={on && !password}
          className={`rounded-lg px-4 py-2 text-sm font-medium disabled:bg-zinc-200 disabled:text-zinc-400 ${
            on ? "border border-zinc-300 text-zinc-700 hover:bg-zinc-200" : "bg-emerald-700 text-white hover:bg-emerald-800"
          }`}
        >
          {on ? "Turn off" : "Turn on Safe mode"}
        </button>
      </div>
      {!on && <p className="mt-2 text-xs text-zinc-500">Turning it on also stops anything running right now. Turning it off needs your password.</p>}
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
    </Card>
  );
}

// ---- Assembly Line limits -------------------------------------------------------------
// ---- Answers: quick answers for simple questions (backend/quick.py) ----------------
function AnswersCard() {
  const [on, setOn] = useState(null);
  useEffect(() => {
    getSettings().then((s) => setOn(s.quick_answers)).catch(() => {});
  }, []);
  if (on === null) return null;
  return (
    <Card title="Answers" subtitle="How Chat answers.">
      <label className="flex items-start gap-2 text-sm text-zinc-800">
        <input
          type="checkbox"
          checked={on}
          onChange={async (e) => setOn((await updateSettings({ quick_answers: e.target.checked })).quick_answers)}
          className="mt-1 accent-orange-500"
        />
        <span>
          <span className="font-medium">Short answers to simple questions</span>
          <span className="block text-xs text-zinc-500">
            Questions like "Is 17 prime?" or "Who wrote Hamlet?" get a direct answer in a sentence or two, with no code. Anything that
            asks for code, steps, or an explanation gets a full answer as usual. Quick answers have a "More detail" button.
          </span>
        </span>
      </label>
    </Card>
  );
}

// ---- AI memory: the context window (backend/providers/ollama.py) --------------------
function MemoryCard() {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    getSettings().then((s) => setInfo(s.context_window)).catch(() => {});
  }, []);
  if (!info) return null;

  async function choose(choice) {
    const s = await updateSettings({ context_window: choice });
    setInfo(s.context_window);
  }
  const k = (n) => `${Math.round(n / 1024)}k`;
  const options = [
    { id: "8192", title: "Standard (8k tokens)", note: "Fastest replies and least memory. Fine for normal chats." },
    { id: "16384", title: "Large (16k tokens)", note: "The default. About 1 GB of extra memory with a 7B model." },
    {
      id: "max",
      title: `Maximum${info.model_max ? ` (${k(info.model_max)} tokens for ${info.model})` : ""}`,
      note: "Reads the most files and chat at once, which helps with big documents. Replies start slower, and it uses about 2 GB more memory than Standard.",
    },
  ];

  return (
    <Card
      title="AI memory (context window)"
      subtitle="How much the local AI can read at once: your files, the chat so far, and its reply. A token is about 4 characters (¾ of a word)."
    >
      <div className="space-y-2">
        {options.map((o) => (
          <label key={o.id} className="flex cursor-pointer items-start gap-2 text-sm text-zinc-800">
            <input type="radio" name="ctx" checked={info.choice === o.id} onChange={() => choose(o.id)} className="mt-1 accent-orange-500" />
            <span>
              <span className="font-medium">{o.title}</span>
              <span className="block text-xs text-zinc-500">{o.note}</span>
            </span>
          </label>
        ))}
      </div>
      {info.local ? (
        <p className="mt-3 text-xs text-zinc-500">
          Right now: {k(info.tokens)} tokens, so about {info.file_chars.toLocaleString()} characters of files fit (roughly{" "}
          {Math.round(info.file_chars / 3000)} pages). Bigger documents are searched, or read whole by an automatic Assembly Line.
        </p>
      ) : (
        <p className="mt-3 text-xs text-zinc-500">Applies to local (Ollama) models. Claude models read up to ~400,000 characters already.</p>
      )}
    </Card>
  );
}

// ---- Menu bar: keep Lemur running after you close its window (desktop/launcher.py) ----
function MenuBarCard() {
  const [s, setS] = useState(null);
  useEffect(() => {
    getSettings().then(setS).catch(() => {});
  }, []);
  if (!s) return null;

  async function change(key, value) {
    setS(await updateSettings({ [key]: value }));
  }

  return (
    <Card
      title="Menu bar"
      subtitle="For the Lemur app (not ./start.sh in the browser). Changes apply the next time you close the window."
    >
      <label className="mb-3 flex items-start gap-2 text-sm text-zinc-800">
        <input type="checkbox" checked={s.menu_bar_mode} onChange={(e) => change("menu_bar_mode", e.target.checked)} className="mt-1 accent-orange-500" />
        <span>
          <span className="font-medium">Keep running in the menu bar when I close the window</span>
          <span className="block text-xs text-zinc-500">
            Closing the window hides it; the lemur icon stays at the top right of your screen, and Assembly Line runs,
            commands, and training keep going. Click the icon to open Lemur again, stop everything, or quit. ⌘Q always quits.
          </span>
        </span>
      </label>
      <label className={`flex items-start gap-2 text-sm text-zinc-800 ${s.menu_bar_mode ? "" : "opacity-40"}`}>
        <input
          type="checkbox"
          checked={s.lock_on_close}
          disabled={!s.menu_bar_mode}
          onChange={(e) => change("lock_on_close", e.target.checked)}
          className="mt-1 accent-orange-500"
        />
        <span>
          <span className="font-medium">Ask for my password when I open it again</span> (recommended)
          <span className="block text-xs text-zinc-500">
            Locks Lemur as soon as the window closes, so someone else at your Mac can't open it from the menu bar.
            Work that's already running keeps going.
          </span>
        </span>
      </label>
    </Card>
  );
}

function LimitsCard() {
  const [steps, setSteps] = useState("");
  const [minutes, setMinutes] = useState("");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    getSettings().then((s) => {
      setSteps(String(s.max_steps));
      setMinutes(String(s.max_minutes));
    });
  }, []);

  async function save() {
    const s = await updateSettings({ chain_max_steps: Number(steps) || 1, chain_max_minutes: Number(minutes) || 1 });
    setSteps(String(s.max_steps));
    setMinutes(String(s.max_minutes));
    setSaved("Saved.");
    setTimeout(() => setSaved(""), 2000);
  }

  const input = "w-20 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm outline-none";
  return (
    <Card
      title="Assembly Line limits"
      subtitle="A run stops automatically when it goes over either limit, so a stuck or looping chain can't run forever. Time spent waiting for your approval doesn't count."
    >
      <div className="flex flex-wrap items-center gap-3 text-sm text-zinc-700">
        <label className="flex items-center gap-2">
          Max AI steps per run
          <input type="number" min={1} max={500} value={steps} onChange={(e) => setSteps(e.target.value)} className={input} />
        </label>
        <label className="flex items-center gap-2">
          Max minutes per run
          <input type="number" min={1} max={240} value={minutes} onChange={(e) => setMinutes(e.target.value)} className={input} />
        </label>
        <button onClick={save} className="rounded-lg bg-orange-500 px-4 py-2 text-sm font-medium text-white hover:bg-orange-600">
          Save
        </button>
        {saved && <span className="text-xs text-emerald-600">{saved}</span>}
      </div>
      <p className="mt-2 text-xs text-zinc-500">One AI step = one reply from the AI. A Chat box uses 1; a Code box uses one per reply while it works.</p>
    </Card>
  );
}

// ---- Cloud guard rails: daily spending cap + redaction (backend/cloud_guard.py) --------
function CloudGuards({ cloud, onChanged }) {
  const [cap, setCap] = useState(String(cloud.cap));
  const pct = Math.min(100, Math.round(cloud.fraction * 100));

  async function saveCap() {
    await updateSettings({ cloud_daily_cap: Number(cap) || 0.01 });
    onChanged();
  }

  return (
    <div className="mt-5 space-y-4 border-t border-zinc-200 pt-4">
      <div>
        <p className="mb-1 text-sm font-medium text-zinc-800">Daily spending limit</p>
        <div className="mb-1.5 h-2 overflow-hidden rounded-full bg-zinc-200">
          <div className={`h-full ${pct >= 100 ? "bg-red-600" : pct >= 80 ? "bg-amber-500" : "bg-emerald-500"}`} style={{ width: `${pct}%` }} />
        </div>
        <p className="mb-2 text-xs text-zinc-500">
          Today: about ${cloud.spent.toFixed(2)} of ${cloud.cap.toFixed(2)} ({cloud.input_tokens.toLocaleString()} tokens in,{" "}
          {cloud.output_tokens.toLocaleString()} out). You're warned at 80%; at 100% Claude pauses until tomorrow. Estimated from Anthropic's
          price list; your real bill is at console.anthropic.com.
        </p>
        <div className="flex items-center gap-2 text-sm">
          $
          <input
            type="number"
            min="0.01"
            step="0.5"
            value={cap}
            onChange={(e) => setCap(e.target.value)}
            className="w-24 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5 outline-none"
          />
          per day
          <button onClick={saveCap} className="rounded-lg border border-zinc-300 px-3 py-1.5 text-zinc-700 hover:bg-zinc-200">
            Save
          </button>
        </div>
      </div>
      <label className="flex items-start gap-2 text-sm text-zinc-800">
        <input
          type="checkbox"
          checked={cloud.redaction}
          onChange={async (e) => {
            await updateSettings({ cloud_redaction: e.target.checked });
            onChanged();
          }}
          className="mt-1 accent-orange-500"
        />
        <span>
          <span className="font-medium">Hide private details before sending to Claude</span> (recommended)
          <span className="block text-xs text-zinc-500">
            Emails, phone numbers, API keys, passwords, private keys, and card numbers are swapped for placeholders like [[EMAIL_1]].
            Claude never sees them; Lemur puts the real values back on your Mac.
          </span>
        </span>
      </label>
    </div>
  );
}

// ---- Privacy: auto-delete old chats + Delete all data --------------------------------
function PrivacyCard() {
  const [privacy, setPrivacy] = useState(null);
  const [note, setNote] = useState("");
  const [showDelete, setShowDelete] = useState(false);
  const [password, setPassword] = useState("");
  const [typed, setTyped] = useState("");
  const [alsoBackups, setAlsoBackups] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getPrivacy().then(setPrivacy);
  }, []);

  async function changeDays(days) {
    if (days && !window.confirm(`Chats unused for more than ${days} days will be deleted for good, now and from now on. Continue?`)) return;
    const r = await setAutoDelete(days);
    setPrivacy((p) => ({ ...p, auto_delete_days: r.auto_delete_days }));
    setNote(r.deleted_now ? `Deleted ${r.deleted_now} old chat(s).` : "Saved.");
    setTimeout(() => setNote(""), 3000);
  }

  async function wipe() {
    setError("");
    setBusy(true);
    try {
      await deleteAllData(password, typed, alsoBackups);
      window.alert("All of Lemur's data was deleted. Lemur will now restart its setup.");
      window.location.reload();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  if (!privacy) return null;
  const label = (d) => (d === 0 ? "Never (keep all chats)" : d === 365 ? "After 1 year" : `After ${d} days`);
  return (
    <Card title="Privacy" subtitle="Your disk is already protected by your Mac's FileVault encryption (if it's on). These tools control how long Lemur keeps things.">
      <div className="mb-5 flex flex-wrap items-center gap-3 text-sm text-zinc-800">
        <span className="font-medium">Auto-delete chats unused for</span>
        <select
          value={privacy.auto_delete_days}
          onChange={(e) => changeDays(Number(e.target.value))}
          className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5"
        >
          {privacy.choices.map((d) => (
            <option key={d} value={d}>
              {label(d)}
            </option>
          ))}
        </select>
        {note && <span className="text-xs text-emerald-600">{note}</span>}
        <p className="w-full text-xs text-zinc-500">Applies to the Chat section. Lemur checks when it opens and once an hour. Deleted chats can't be recovered (except from a backup).</p>
      </div>

      <EncryptionSection privacy={privacy} onChanged={() => getPrivacy().then(setPrivacy)} />

      {!showDelete ? (
        <button
          onClick={() => setShowDelete(true)}
          className="flex items-center gap-1.5 rounded-lg border border-red-300 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
        >
          <Trash2 size={14} /> Delete all data…
        </button>
      ) : (
        <div className="space-y-3 rounded-xl border border-red-300 bg-red-50 p-4 text-sm text-red-900">
          <p className="font-semibold">Delete everything Lemur has stored? This can't be undone.</p>
          <p className="text-xs">
            Deletes: all chats and messages, canvases, the project list, training examples, trained model versions (also from Ollama),
            Context files, undo snapshots, the Activity log, settings, your password, and the Claude key. Lemur then starts fresh.
            <br />
            Kept: your own project folders and their files, and base models like qwen2.5-coder.
          </p>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={alsoBackups} onChange={(e) => setAlsoBackups(e.target.checked)} className="accent-red-600" />
            Also delete my Lemur backups in ~/Lemur-backups
          </label>
          <div className="flex flex-wrap gap-2">
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" className="flex-1 rounded-lg border border-red-200 bg-white px-3 py-2 outline-none" />
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Type DELETE" className="w-36 rounded-lg border border-red-200 bg-white px-3 py-2 outline-none" />
          </div>
          {error && <p className="text-xs font-medium text-red-700">{error}</p>}
          <div className="flex gap-2">
            <button
              onClick={wipe}
              disabled={busy || !password || typed !== "DELETE"}
              className="rounded-lg bg-red-600 px-4 py-2 font-semibold text-white hover:bg-red-500 disabled:opacity-40"
            >
              {busy ? "Deleting…" : "Delete all data"}
            </button>
            <button onClick={() => setShowDelete(false)} className="rounded-lg border border-red-200 bg-white px-4 py-2 text-red-800 hover:bg-red-100">
              Cancel
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}

// ---- Encryption: show / enter the recovery key (backend/encryption.py) ----------------
function EncryptionSection({ privacy, onChanged }) {
  const [password, setPassword] = useState("");
  const [key, setKey] = useState("");
  const [entered, setEntered] = useState("");
  const [error, setError] = useState("");

  async function reveal() {
    setError("");
    try {
      setKey((await showRecoveryKey(password)).recovery_key);
      setPassword("");
    } catch (e) {
      setError(e.message);
    }
  }

  async function submitKey() {
    setError("");
    try {
      await importRecoveryKey(entered);
      window.alert("Recovery key accepted. Lemur will reload.");
      window.location.reload();
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="mb-5 border-b border-zinc-200 pb-5 text-sm text-zinc-800">
      <p className="flex items-center gap-1.5 font-medium">
        <ShieldCheck size={15} className="text-emerald-600" /> Encryption: {privacy.encryption ? "ON" : "starting…"}
      </p>
      <p className="mb-3 mt-0.5 text-xs text-zinc-500">
        Your chats, canvases, approvals, training examples, Activity details, Context files, and backups are encrypted with a key kept in your
        Mac's Keychain. A copy of Lemur's data (or a backup zip) can't be read without it.
      </p>

      {privacy.needs_recovery_key ? (
        <div className="space-y-2 rounded-xl border border-red-300 bg-red-50 p-3">
          <p className="font-semibold text-red-900">This Mac doesn't have the key for your encrypted data.</p>
          <p className="text-xs text-red-800">Paste the recovery key you saved earlier. Until then, your old chats show as "Encrypted".</p>
          <div className="flex gap-2">
            <input value={entered} onChange={(e) => setEntered(e.target.value)} placeholder="Recovery key (44 characters)" className="flex-1 rounded-lg border border-red-200 bg-white px-3 py-2 font-mono text-xs outline-none" />
            <button onClick={submitKey} disabled={!entered.trim()} className="rounded-lg bg-red-600 px-3 py-2 text-white disabled:opacity-40">
              Unlock
            </button>
          </div>
        </div>
      ) : key ? (
        <div className="space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-3">
          <p className="text-xs font-medium text-amber-900">
            Your recovery key. Save it in a password manager or write it down. Anyone with it AND a copy of your data can read it, so keep it private.
          </p>
          <code className="block select-all break-all rounded bg-white p-2 font-mono text-xs text-zinc-900">{key}</code>
          <div className="flex gap-2">
            <button onClick={() => navigator.clipboard?.writeText(key)} className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs hover:bg-amber-100">
              Copy
            </button>
            <button onClick={() => setKey("")} className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs hover:bg-amber-100">
              Hide
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" className="flex-1 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 outline-none" />
          <button onClick={reveal} disabled={!password} className="rounded-lg border border-zinc-300 px-3 py-2 hover:bg-zinc-200 disabled:opacity-40">
            Show recovery key
          </button>
          <p className="w-full text-xs text-zinc-500">You'll need it to restore a backup on another Mac (or after erasing this one).</p>
        </div>
      )}
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
    </div>
  );
}

// ---- Command safety: limits, isolation, network allowlist -------------------------------
function CommandSafetyCard() {
  const [cs, setCs] = useState(null);
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState({ text: "", ok: true });

  const load = () =>
    getCommandSafety().then((c) => {
      setCs(c);
      setForm({ ...c, allowlistText: c.allowlist.join("\n") });
    });
  useEffect(() => {
    load();
  }, []);

  async function save() {
    try {
      const c = await setCommandSafety({
        cmd_timeout: Number(form.cmd_timeout),
        cmd_max_memory_mb: Number(form.cmd_max_memory_mb),
        cmd_max_cpu_seconds: Number(form.cmd_max_cpu_seconds),
        isolation: form.isolation,
        docker_image: form.docker_image,
        network_mode: form.network_mode,
        allowlist: form.allowlistText.split(/\s+/).filter(Boolean),
      });
      setCs(c);
      setForm({ ...c, allowlistText: c.allowlist.join("\n") });
      setMsg({ text: "Saved. Applies to the next command.", ok: true });
    } catch (e) {
      setMsg({ text: e.message, ok: false });
    }
  }

  if (!form) return null;
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const num = "w-24 rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1.5 outline-none";
  return (
    <Card title="Command safety" subtitle="Rules for every terminal command in Code Builder, whether you or the AI runs it.">
      <div className="space-y-4 text-sm text-zinc-800">
        <div className="flex flex-wrap gap-4">
          <label className="flex items-center gap-2">Max time <input type="number" value={form.cmd_timeout} onChange={set("cmd_timeout")} className={num} /> sec</label>
          <label className="flex items-center gap-2">Max memory <input type="number" value={form.cmd_max_memory_mb} onChange={set("cmd_max_memory_mb")} className={num} /> MB</label>
          <label className="flex items-center gap-2">Max CPU <input type="number" value={form.cmd_max_cpu_seconds} onChange={set("cmd_max_cpu_seconds")} className={num} /> sec</label>
        </div>

        <div>
          <p className="mb-1 font-medium">Where commands run</p>
          <label className="flex items-start gap-2">
            <input type="radio" checked={form.isolation === "sandbox"} onChange={() => setForm({ ...form, isolation: "sandbox" })} className="mt-1 accent-orange-500" />
            <span>Folder sandbox (default): macOS blocks writing anywhere outside the project folder.</span>
          </label>
          <label className="flex items-start gap-2">
            <input type="radio" checked={form.isolation === "docker"} onChange={() => setForm({ ...form, isolation: "docker" })} className="mt-1 accent-orange-500" />
            <span>
              Docker container: a throwaway mini-computer that only sees the project folder.
              <span className={`block text-xs ${cs.docker.ready ? "text-emerald-700" : "text-amber-700"}`}>
                {cs.docker.ready
                  ? "Docker is running."
                  : cs.docker.installed
                    ? "Docker is installed but not running. Until it runs, commands use the folder sandbox (with a warning)."
                    : "Docker isn't installed (docker.com). Until it is, commands use the folder sandbox (with a warning)."}
              </span>
            </span>
          </label>
          {form.isolation === "docker" && (
            <label className="ml-6 mt-1 flex items-center gap-2 text-xs">
              Image <input value={form.docker_image} onChange={set("docker_image")} className="w-56 rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1 font-mono outline-none" />
              <span className="text-zinc-500">(the software inside the container)</span>
            </label>
          )}
        </div>

        <div>
          <p className="mb-1 font-medium">Internet for commands</p>
          <select value={form.network_mode} onChange={set("network_mode")} className="rounded-lg border border-zinc-200 bg-zinc-50 px-2 py-1.5">
            <option value="allowlist">Only these websites (recommended)</option>
            <option value="off">Off (nothing online)</option>
            <option value="open">Open (any website)</option>
          </select>
          {form.network_mode === "allowlist" && (
            <>
              <textarea
                value={form.allowlistText}
                onChange={set("allowlistText")}
                rows={5}
                className="mt-2 w-full rounded-lg border border-zinc-200 bg-zinc-50 p-2 font-mono text-xs outline-none"
              />
              <p className="text-xs text-zinc-500">One website per line. Sub-sites count (github.com also allows api.github.com). Only secure https:// connections are allowed.</p>
            </>
          )}
          {form.isolation === "docker" && form.network_mode !== "open" && (
            <p className="mt-1 text-xs text-amber-700">In Docker mode the allowlist can't be applied, so containers get no internet at all unless you choose Open.</p>
          )}
        </div>

        <div className="flex items-center gap-3">
          <button onClick={save} className="rounded-lg bg-orange-500 px-4 py-2 font-medium text-white hover:bg-orange-600">
            Save
          </button>
          {msg.text && <span className={`text-xs ${msg.ok ? "text-emerald-600" : "text-red-600"}`}>{msg.text}</span>}
        </div>
      </div>
    </Card>
  );
}

// ---- Security check: known security holes in Lemur's own libraries ----------------------------
function SecurityCheckCard() {
  const [last, setLast] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getSecurityCheck().then((r) => setLast(r.last));
  }, []);

  async function run() {
    setBusy(true);
    setError("");
    try {
      setLast(await runSecurityCheck());
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  }

  const part = (title, r) =>
    r && (
      <div className="mt-3">
        <p className="text-sm font-medium text-zinc-800">
          {title}:{" "}
          {!r.ok ? (
            <span className="text-amber-700">couldn't check ({r.error})</span>
          ) : r.issues.length ? (
            <span className="text-red-700">{r.issues.length} known issue(s)</span>
          ) : (
            <span className="text-emerald-700">no known issues ({r.checked} libraries checked)</span>
          )}
        </p>
        {r.issues.map((i, n) => (
          <div key={n} className="mt-1 rounded-md bg-zinc-50 p-2 text-xs text-zinc-700">
            <b>{i.package}</b> {i.version} {i.severity && <span className="rounded bg-amber-100 px-1 text-amber-800">{i.severity}</span>} · fix: {i.fix}
            {i.summary && <span className="block text-zinc-500">{i.summary}</span>}
          </div>
        ))}
        {r.issues.length > 0 && (
          <p className="mt-1 text-xs text-zinc-500">
            To update, run in Terminal from Lemur's folder: <code className="rounded bg-zinc-200 px-1">{r.how_to_fix}</code>
          </p>
        )}
      </div>
    );

  return (
    <Card
      title="Security check"
      subtitle="Asks official databases whether any library Lemur is built from has a known security hole. Sends only library names and versions, never your data. Changes nothing."
    >
      <div className="flex items-center gap-3">
        <button onClick={run} disabled={busy} className="flex items-center gap-1.5 rounded-lg bg-zinc-950 px-4 py-2 text-sm font-medium text-white hover:bg-zinc-800 disabled:opacity-50">
          <ShieldCheck size={14} /> {busy ? "Checking… (up to a minute)" : "Run security check"}
        </button>
        {last && <span className="text-xs text-zinc-500">Last run {new Date(last.ran_at * 1000).toLocaleString()}</span>}
      </div>
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
      {part("Python libraries (pip-audit)", last?.python)}
      {part("Website libraries (npm audit)", last?.javascript)}
    </Card>
  );
}
