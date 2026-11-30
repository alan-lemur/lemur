/*
  WHAT THIS FILE DOES:
  A dropdown menu showing every model you can use (local Ollama models, plus
  Claude models if you've added an API key). Picking one makes it the active
  "brain" for the whole app.
*/
import { useEffect, useState } from "react";
import { Cpu } from "lucide-react";
import { getSettings, listModels, updateSettings } from "../api.js";

export default function ModelPicker() {
  const [settings, setSettings] = useState(null);
  const [models, setModels] = useState(null);

  // useEffect with [] runs once, when the component first appears.
  useEffect(() => {
    getSettings().then(setSettings).catch(() => {});
    listModels().then(setModels).catch(() => {});
  }, []);

  // Ollama can still be starting when Lemur opens, so the first list may come back empty.
  // Until local models show up, ask again every few seconds (and whenever you come back to the window).
  const hasLocal = (models?.ollama?.models || []).length > 0;
  useEffect(() => {
    if (hasLocal) return;
    const refresh = () => listModels().then(setModels).catch(() => {});
    const timer = setInterval(refresh, 4000);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [hasLocal]);

  if (!settings) return null;

  // The dropdown's value combines provider and model, e.g. "ollama|qwen2.5-coder:7b".
  const value = `${settings.active_provider}|${settings.active_model}`;
  const ollamaModels = models?.ollama?.models || [];
  const claudeModels = models?.anthropic?.models || [];
  // Make sure the currently selected model always appears, even if it isn't downloaded yet.
  const known = [...ollamaModels.map((m) => `ollama|${m}`), ...claudeModels.map((m) => `anthropic|${m}`)];

  async function choose(e) {
    const [provider, ...rest] = e.target.value.split("|");
    const updated = await updateSettings({ active_provider: provider, active_model: rest.join("|") });
    setSettings(updated);
  }

  return (
    <label className="flex items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-100/60 px-2.5 py-1.5 text-xs text-zinc-700">
      <Cpu size={14} className="text-orange-600" />
      <select value={value} onChange={choose} className="bg-transparent outline-none">
        {!known.includes(value) && (
          <option value={value}>
            {settings.active_model} (not available)
          </option>
        )}
        {ollamaModels.length > 0 && (
          <optgroup label="Local (Ollama)">
            {ollamaModels.map((m) => (
              <option key={m} value={`ollama|${m}`}>
                {m}
              </option>
            ))}
          </optgroup>
        )}
        {claudeModels.length > 0 && (
          <optgroup label="Cloud (Claude)">
            {claudeModels.map((m) => (
              <option key={m} value={`anthropic|${m}`}>
                {m}
              </option>
            ))}
          </optgroup>
        )}
      </select>
    </label>
  );
}
