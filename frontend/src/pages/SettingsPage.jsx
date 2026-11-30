/*
  WHAT THIS FILE DOES:
  The Settings page. It lets you:
    - see whether Ollama (the local model runner) is working, and which models you have
    - pick the active model
    - paste in an optional Claude API key to use cloud models
    - log out, change your password, and turn network access on/off (Security card)
*/
import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, KeyRound, RefreshCw, ShieldAlert, LogOut } from "lucide-react";
import ModelPicker from "../components/ModelPicker.jsx";
import {
  getSettings, listModels, updateSettings, getAuthStatus, logout, changePassword, setNetworkAccess,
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
              text={settings?.has_anthropic_key ? "A key is saved." : "No key saved. Local models only."}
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
        </Card>

        <SecurityCard />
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
