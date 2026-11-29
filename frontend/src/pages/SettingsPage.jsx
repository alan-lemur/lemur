/*
  WHAT THIS FILE DOES:
  The Settings page. It lets you:
    - see whether Ollama (the local model runner) is working, and which models you have
    - pick the active model
    - paste in an optional Claude API key to use cloud models
*/
import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, KeyRound, RefreshCw } from "lucide-react";
import ModelPicker from "../components/ModelPicker.jsx";
import { getSettings, listModels, updateSettings } from "../api.js";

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
