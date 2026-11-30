/*
  WHAT THIS FILE DOES:
  The screen you see before Lemur opens: either "Create a password" (first time
  only) or "Enter your password." Nothing else in Lemur works until you're in,
  because the backend refuses every request without a login (backend/security.py).

  Forgot it? Quit Lemur, then run this in Terminal from Lemur's folder:
      backend/.venv/bin/python backend/reset_password.py
*/
import { useState } from "react";
import { Lock } from "lucide-react";
import LemurLogo from "./LemurLogo.jsx";
import { login, setupPassword } from "../api.js";

export default function LoginScreen({ status, onDone }) {
  const firstTime = !status.has_password;
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault(); // stop the browser from reloading the page on form submit
    setError("");
    if (firstTime && password !== confirm) {
      setError("The two passwords don't match.");
      return;
    }
    setBusy(true);
    try {
      await (firstTime ? setupPassword(password) : login(password));
      onDone();
    } catch (err) {
      setError(err.message);
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex h-full items-center justify-center">
      <form onSubmit={submit} className="w-[360px] rounded-2xl border border-zinc-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex flex-col items-center gap-3">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-orange-500">
            <LemurLogo size={36} />
          </div>
          <h1 className="text-xl font-semibold text-zinc-900">{firstTime ? "Create a password" : "Welcome back"}</h1>
          <p className="text-center text-sm text-zinc-500">
            {firstTime
              ? `This keeps other programs and websites out of Lemur. Use at least ${status.min_length} characters.`
              : "Enter your Lemur password."}
          </p>
        </div>

        <label className="mb-3 flex items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-3">
          <Lock size={14} className="text-zinc-500" />
          <input
            type="password"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            autoComplete={firstTime ? "new-password" : "current-password"}
            className="flex-1 bg-transparent py-2.5 text-sm outline-none"
          />
        </label>
        {firstTime && (
          <label className="mb-3 flex items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-3">
            <Lock size={14} className="text-zinc-500" />
            <input
              type="password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              placeholder="Type it again"
              autoComplete="new-password"
              className="flex-1 bg-transparent py-2.5 text-sm outline-none"
            />
          </label>
        )}

        {error && <p className="mb-3 text-sm text-red-600">{error}</p>}

        <button
          type="submit"
          disabled={busy || !password}
          className="w-full rounded-lg bg-zinc-950 py-2.5 text-sm font-medium text-white hover:bg-zinc-800 disabled:bg-zinc-200 disabled:text-zinc-400"
        >
          {busy ? "Checking…" : firstTime ? "Create password" : "Log in"}
        </button>

        {!firstTime && (
          <p className="mt-4 text-center text-xs text-zinc-400">
            Forgot it? See "Forgot your password" in Lemur's README.
          </p>
        )}
        {status.serving_network && (
          <p className="mt-4 rounded-lg bg-amber-50 p-2 text-center text-xs text-amber-800">
            Network access is ON: other devices on your network can reach this page.
          </p>
        )}
      </form>
    </div>
  );
}
