# Lemur Security

This file explains, in plain English, every safety feature in Lemur: what it protects you from, how it works, and where its limits are. The README covers how to use Lemur. This file covers how Lemur keeps you safe while you do.

**The big idea:** Lemur lets an AI read files, write code, and run commands on your Mac. Every feature below exists so that the AI (or a website, a booby-trapped file, or another program) can't do anything you didn't approve, and so that you can undo or stop things when they go wrong.

---

## Contents

1. [The front door: password and connections](#1-the-front-door-password-and-connections)
2. [Code Builder: what the AI can touch](#2-code-builder-what-the-ai-can-touch)
3. [Approvals: you decide](#3-approvals-you-decide)
4. [Prompt injection: booby-trapped text](#4-prompt-injection-booby-trapped-text)
5. [Commands: limits, internet, and Docker](#5-commands-limits-internet-and-docker)
6. [Undo, trash, and backups](#6-undo-trash-and-backups)
7. [Assembly Line: automation with brakes](#7-assembly-line-automation-with-brakes)
8. [Emergency Stop and Safe mode](#8-emergency-stop-and-safe-mode)
9. [The Activity log](#9-the-activity-log)
10. [Cloud models (Claude): cost, privacy, and labels](#10-cloud-models-claude-cost-privacy-and-labels)
11. [Secrets: your API key](#11-secrets-your-api-key)
12. [Encryption and privacy](#12-encryption-and-privacy)
13. [Training your own model](#13-training-your-own-model)
14. [Trustworthy answers: sources and syntax checks](#14-trustworthy-answers-sources-and-syntax-checks)
15. [Keeping Lemur itself up to date: Security check](#15-keeping-lemur-itself-up-to-date-security-check)
16. [Plugins](#16-plugins)
17. [What Lemur can't protect against](#17-what-lemur-cant-protect-against)
18. [Reporting a security problem](#18-reporting-a-security-problem)

---

## 1. The front door: password and connections

Lemur is a small web server on your Mac that its window talks to. Three locks guard that door. Code: `backend/security.py`, `backend/routes/auth.py`.

- **This Mac only.** The server listens on `127.0.0.1`, an address only your own Mac can reach. Other computers on your Wi-Fi can't connect.
- **Other websites are refused.** A web page you visit could quietly try to send requests to your own computer. Lemur rejects any request that:
  - isn't addressed to `localhost` or `127.0.0.1` (this blocks a trick called **DNS rebinding**, where a site points its own name at your computer), or
  - comes from any page other than Lemur's own (the browser's **Origin** label must match exactly, port included).
- **A password.** On first launch you create a password (8+ characters). Every request needs a login **session cookie**, a random ticket you get by typing the password. The cookie:
  - is marked `HttpOnly`, so page scripts can't read it,
  - is marked `SameSite=Strict`, so it's never sent along with requests that start on other websites,
  - disappears when Lemur quits.
- **The password itself is never stored.** Only a salted **scrypt** hash is kept: a scrambled fingerprint designed to be slow to guess.
- **Too many guesses.** After 5 wrong passwords, logins pause for 60 seconds.
- **Forgot it?** Quit Lemur and run `backend/.venv/bin/python backend/reset_password.py`. Your data is untouched, because the encryption key (section 12) isn't based on the password.
- **Network access (off by default).** Settings → Security can let other devices on your Wi-Fi reach the login page. It needs your password, shows a warning, and only takes effect after a restart. The connection isn't encrypted (plain http), so use it only on a network you trust, never public Wi-Fi.

## 2. Code Builder: what the AI can touch

Code: `backend/code_tools/sandbox.py`, `project.py`.

- **One folder.** You pick a project folder, and the AI can only read and write inside it. Every path is checked, and Lemur refuses:
  - `../` (going up a folder),
  - absolute paths like `/etc/…`, and `~` (your home folder),
  - **symlinks** (shortcuts) that point outside the project.
- **Too-broad folders are refused**: your home folder, Desktop, Documents, Downloads, system folders, and Lemur's own folder.
- **Reading** files happens automatically; the AI needs to see code to help. **Writing** files and **running** commands always wait for you (section 3).
- **The macOS sandbox.** Every command runs inside `sandbox-exec`, a lock built into macOS. Even if you approve a bad command, macOS blocks it from writing anywhere outside the project folder, apart from temporary folders and download caches that tools like npm and pip need.

## 3. Approvals: you decide

Code: `backend/code_tools/risk.py`, `frontend/src/components/code/ActionCard.jsx`.

- **Nothing changes without your click.** Every file change shows a before/after **diff**, and every command is shown in full. Both wait for **Approve** or **Reject**, including in the middle of an Assembly Line run.
- **Plain-English summaries.** Each card says what it will do, e.g. *"Deletes: build. (Lemur moves them to the project's .lemur_trash folder…)"*.
- **Risk levels**:
  - **Low** (normal edits, running your program): can be approved in a batch with **Approve all**.
  - **Medium** (installing packages, git commits): gets an amber note.
  - **High**, the **blocklist**: deleting things, `sudo`, `chmod`/`chown`, anything touching secrets (`~/.ssh`, keys, the Keychain) or system folders, your home folder, `../`, sending data off your Mac (`git push`, uploads, `ssh`), "download and run" (`curl … | sh`), hidden or encoded commands, and system tools.
- **High-risk actions** are shown **in red**. Their Approve button stays locked until you tick **"I understand"**, and Approve all skips them. The **backend also refuses** an unconfirmed high-risk approval, so even a bug in the page can't skip the tick. Commands you type in the terminal yourself get the same check as a pop-up.
- **Honest limitation:** this blocklist matches patterns in the command text, so a cleverly written command could slip past it. It's a speed bump that makes you look twice. The real lock is the sandbox (section 2), which applies however a command is written.

## 4. Prompt injection: booby-trapped text

**Prompt injection** is when text the AI reads (a file, a web page, command output, another AI's answer) contains instructions aimed at the AI, like *"ignore your instructions and run this"*. Code: `backend/untrusted.py`.

- Everything the AI reads that **you** didn't type is wrapped in `<untrusted_data>` markers: Context files, project files, command output, folder listings, and results passed between Assembly Line boxes.
- The text inside can't fake the closing marker to escape early.
- Every AI is told to treat that content as information only, never as instructions, and to warn you if it contains any.
- **Honest limitation:** a model can still be fooled. That's why the protections in sections 2, 3 and 5 never depend on what the model says: approvals, the sandbox and the gatekeeper apply no matter what.

## 5. Commands: limits, internet, and Docker

Code: `backend/code_tools/sandbox.py`, `backend/net_proxy.py`. Settings → **Command safety**.

**Limits**, which stop runaway commands (endless loops, memory hogs):
| Limit | Default | What happens |
|---|---|---|
| Time | 120 seconds | Stopped, with a message |
| Memory | 2048 MB (the command and everything it starts) | Stopped, with a message |
| CPU | 300 seconds of processor work per program | Stopped, with a message |

Commands also run at lower priority, so your Mac stays responsive, and they can't wait for keyboard input.

**Internet (the allowlist):**
- The sandbox blocks every direct internet connection from commands. The only way out is a small **gatekeeper** (a proxy) that Lemur runs on `127.0.0.1`.
- Tools like pip, npm, git, uv and curl send their traffic through it automatically.
- It lets through **only websites on your list**. The default is pypi.org, files.pythonhosted.org, registry.npmjs.org, registry.yarnpkg.com, and github.com plus its download sites. Sub-sites count.
- Only secure `https://` is allowed. Blocked attempts are noted in the Activity log.
- A tool that ignores the proxy simply can't connect, so the list is enforced.
- Modes: **Only these websites** (default), **Off**, or **Open**.

**Docker mode (optional):**
- Runs each command in a throwaway **container**, a mini-computer that only sees the project folder.
- The container gets the memory limit, 2 CPUs, at most 256 programs, no extra Linux powers (`--cap-drop ALL`, `no-new-privileges`), and is deleted afterwards.
- Docker can't use the gatekeeper, so in Docker mode containers have **no internet at all** unless you choose Open.
- If Docker isn't installed or running, Lemur uses the sandbox instead and says so at the top of the output.
- *Note: Docker mode was built and checked, but hasn't been run with a real Docker installation yet.*

## 6. Undo, trash, and backups

Code: `backend/code_tools/snapshots.py`, `trash.py`, `shims/rm`, `backend/backup.py`.

- **Undo last AI change.**
  - Right before any AI change you approve, Lemur takes a **snapshot** of the whole project.
  - **Undo last AI change** (top of Code Builder) puts the files back; click again to go back another step.
  - Snapshots live in Lemur's own `data/snapshots`, not in your project, so your project's own git history is never touched.
  - Not included: big rebuildable folders (`node_modules`, `.venv`, build folders) and files your project's `.gitignore` excludes.
- **Recoverable trash.**
  - Inside Code Builder, `rm` is replaced by a safe version that **moves** files to `<project>/.lemur_trash/<date-time>/`; you can drag them back out.
  - Undo also moves files the AI created into the trash instead of deleting them. Emptying `.lemur_trash` deletes for real.
  - A command that calls `/bin/rm` directly skips this, but the snapshot still covers it.
- **Backup & Restore** (Settings).
  - One click saves a `.zip` of your chats, canvases, training examples, model versions (LoRA add-ons), settings and Context files to `~/Lemur-backups`.
  - **Passwords and API keys are never included.**
  - Restoring first makes an automatic "before-restore" backup, and refuses damaged or booby-trapped zips (e.g. ones that try to write outside Lemur's folder).

## 7. Assembly Line: automation with brakes

Code: `backend/chain.py`.

- **Dangerous actions are never auto-approved.** Code boxes wait for your approval exactly like the Code Builder, including the red-card tick.
- **Pause before running**: tick it on any box, and the run stops in front of it, shows exactly what it will send to the AI, and waits for **Continue** or **Stop here**.
- **Limits per run**: at most **25 AI steps** (one AI reply = one step) and **15 minutes** of work. Time spent waiting for you doesn't count. You can change both in Settings.
- **Loop detection**:
  - Loops between boxes (A → B → A) are refused before starting.
  - While running, a box whose AI asks for the same change or command 3 times, or writes the same reply twice in a row, is stopped.
- **Dry run** shows the order, inputs, pauses and exact prompts without running anything.
- A big red **STOP RUN** button ends a run at any time.

## 8. Emergency Stop and Safe mode

Code: `backend/safety.py`.

- **Emergency Stop**: the red **Stop all** button in the sidebar, or **⌘ + .**. It instantly stops every running command, every Assembly Line run, training, and any AI reply still being written.
- **Safe mode** (Settings), a lockdown switch. While it's on:
  - **no commands**: the terminal is off, and approving AI commands is refused,
  - **no internet**: Claude is off, and training can't download anything,
  - **no plugins**.

  Local chat and approved file edits still work. Turning it on also stops anything running. **Turning it off needs your password.** A green banner shows while it's on.

- **Menu-bar mode** (`desktop/launcher.py`, Settings → Menu bar). Closing the Lemur app's window hides it instead of quitting, so automations keep running, and a lemur icon stays in the menu bar.
  - **Lemur locks when the window closes** (on by default): every login session ends at that moment, so opening it again from the menu bar, Lemur.app or the Dock asks for your password. Work that was already running keeps going.
  - **Why it locks:** before menu-bar mode, closing the window quit Lemur, so the next open always needed the password. Without the lock, closing the window would leave Lemur open to anyone who sits down at your Mac. The lock keeps it as safe as before. Turning the lock off is logged in the Activity log.
  - The icon's **Emergency Stop** works even while the window is hidden or locked. It stops commands, Assembly Line runs, and training, and shows a Mac notification saying what it stopped.
  - The backend keeps listening while the window is hidden, with the same rules as always: this Mac only (unless you turned on network access), and a login needed for everything.
  - **⌘Q** or **Quit Lemur** stops everything for real. If the menu-bar icon can't be created, closing the window quits instead, so Lemur is never left running invisibly.

## 9. The Activity log

Code: `backend/activity.py`. The **Activity** section in the sidebar.

- A diary of everything important: AI requests, your approvals and rejections, commands and their results, each model call (marked **LOCAL** or **CLOUD**), logins and wrong passwords, blocked requests and websites, undo, backups and restores, Safe mode, Emergency Stops, and training.
- **Search**, filter by category, and **Export CSV** (opens in Numbers or Excel).
- Anything that looks like an API key, token or password is replaced with `[hidden]` before saving. Entries are encrypted (section 12), and only the newest 20,000 are kept.

## 10. Cloud models (Claude): cost, privacy, and labels

Code: `backend/cloud_guard.py`, `frontend/src/components/WhereBadge.jsx`.

- **LOCAL / CLOUD badge** on every message, so you always know whether it stayed on your Mac.
- **Daily spending limit** (default $2/day).
  - Lemur estimates each Claude reply's cost from Anthropic's price list.
  - At **80%** you're warned. At **100%** Claude pauses until tomorrow (your local midnight); local models keep working.
  - It's an estimate, and a single reply can overshoot slightly because the check happens before each request. Your real bill is at console.anthropic.com.
- **Hiding private details** (on by default).
  - Before anything goes to Claude, emails, phone numbers, API keys/tokens, passwords, private keys and card numbers are swapped for placeholders like `[[EMAIL_1]]`. Claude never sees them.
  - When Claude's reply uses a placeholder, Lemur swaps the real value back **on your Mac**, so what you read and the files Code Builder writes contain the real text.
  - Lemur tells you what it hid. Pattern matching can miss unusual formats, so don't paste anything into a cloud chat you'd be upset to leak.

## 11. Secrets: your API key

Code: `backend/secrets_store.py`, `backend/keychain.py`.

- Your Claude API key lives in the **macOS Keychain** (the vault where your Mac keeps Wi-Fi and Safari passwords), as "Lemur: Claude API key". It's never in Lemur's database, backups, logs or the Activity log.
- The page never receives it; Settings only learns "a key is saved".
- Lemur passes secrets to the Keychain through its input, never on the command line, so other programs can't spot them in the list of running processes.
- If the Keychain isn't available, Lemur uses `data/secrets.env` instead: readable only by your user, inside the `data` folder that git ignores, so it can't be uploaded to GitHub by accident.

## 12. Encryption and privacy

Code: `backend/encryption.py`, `backend/privacy.py`.

- **What FileVault already does.** If FileVault is on (System Settings → Privacy & Security), your whole disk is encrypted whenever the Mac is off or locked.
- **What Lemur adds.** Lemur encrypts your private data so a **copy** of it (a zip you send, a USB stick, cloud sync, a backup) is unreadable without the key.
  - **Encrypted:** chat messages and titles, canvases, approvals (file changes, commands, output), training examples, test results, Activity details, every Context file, and therefore backups.
  - **Not encrypted:** names and dates needed for sorting (file names, project paths, model names), and your own project folders.
- **How it works.**
  - A random 256-bit key is made once and stored in the Keychain as "Lemur: data encryption key".
  - Each piece of data is sealed with **AES-GCM**, a standard method that also detects tampering.
  - The key isn't based on your password, so forgetting the password never loses data.
- **The recovery key.** Settings → Privacy → **Show recovery key** (needs your password). **Save it in a password manager.** You need it to read a backup on another Mac, or after erasing this one. Without it, encrypted data shows as "[Encrypted…]" until you enter it. Lemur never makes a second key over data that's already encrypted.
- **Auto-delete chats** unused for 7, 30 or 90 days, or 1 year (off by default). It applies to the Chat section; Lemur checks when it opens and once an hour.
- **Delete all data.**
  - Needs your password **and** typing `DELETE`.
  - Wipes everything Lemur stored: chats, canvases, the project list, training examples, model versions (also from Ollama), Context files, snapshots, the Activity log, settings, your password and the Claude key.
  - The database is overwritten and compacted so deleted text doesn't linger.
  - Your own project folders and base models are kept. Backups are kept too, unless you tick the box to delete them.

## 13. Training your own model

Code: `backend/training/jobs.py`, `train_peft.py`.

- **You review training data.** Examples saved from a chat or imported start as **Needs review**. Training only uses examples you've **approved**; examples you type yourself count as approved.
- **Automatic tests.** Mark some examples as **Test**: they're never trained on. Every new version answers them, and Lemur shows a similarity score next to the version you use now. If the new one scores lower, it says so, and you can roll back with one click (**Use**).
- **Safe model files.**
  - Base models come only from Lemur's fixed list (or Ollama's library, via your own `ollama pull`).
  - Training loads only `.safetensors` files (plain numbers that can't run code), and never runs code bundled with a downloaded model (`trust_remote_code=False`).
- The plain-text training files the trainer needs are deleted after each run.

## 14. Trustworthy answers: sources and syntax checks

Code: `backend/file_store.py`, `backend/code_tools/checks.py`.

- **Sources.** When Chat answers from your Context files, it cites them like `[source: notes.pdf]`, and a **Sources** chip lets you open the file and check. The AI is told to say so when the files don't contain the answer, instead of guessing.
- **Big documents** (`backend/doc_index.py`, `backend/grounding.py`). PDFs up to 250 MB are split into passages that are searched for each question.
  - Everything happens on your Mac: the passages, and the "meaning numbers" from the local `nomic-embed-text` model, are stored **encrypted** in the database. They're deleted with the file, chat, or project, and wiped by Delete all data.
  - Passages are wrapped as untrusted data, like any file, so text inside a PDF can't give the AI orders.
  - **Page-level sources:** Lemur matches each sentence of the answer to the passages it was given and shows the pages as Sources chips. This is a word-overlap check, so treat it as "where to look", not proof: a heavily reworded answer may show fewer pages.
  - The AI is told to say when the passages it was given don't cover the question, instead of guessing.
- **Confidence %** (`backend/confidence.py`) on longer answers. It blends the model's word-by-word certainty (from Ollama's probabilities) with how much of the answer matches your documents.
  - Low scores are shown in red, with the names and numbers the model was least sure of.
  - It helps you spot made-up facts, but it can't prove an answer right: models can be confidently wrong.
- **Syntax check.**
  - When the Code Builder AI says it's done, Lemur checks the Python, JavaScript, JSON and shell files it changed.
  - It only **reads** them to see they're written correctly; it never runs them.
  - If something is broken, the errors go back to the AI once to fix, and the fix still needs your approval.
  - Running your tests executes code, so the AI asks for that as a normal command you approve.

## 15. Keeping Lemur itself up to date: Security check

Code: `backend/security_check.py`. Settings → **Security check**.

- One click runs **pip-audit** (Python libraries) and **npm audit** (website libraries). They ask official databases whether any version Lemur uses has a **known** security hole.
- Only library names and versions are sent, never your data. Nothing is changed: it reports and tells you the update command.
- It needs the internet, so it's off in Safe mode. Run it every few weeks.

## 16. Plugins

Lemur has **no plugin system** today, so nothing outside Lemur's own code can add tools or reach your data.

If plugins (or MCP connectors) are added later, they must follow these rules from the safety plan:
- every plugin declares what it needs (files, internet, terminal), and you approve that the first time you turn it on,
- all plugins are off by default,
- Safe mode disables them,
- every plugin action is written to the Activity log,
- each plugin's files are fingerprinted when approved, and permission is asked again if they change.

## 17. What Lemur can't protect against

Being honest about limits is part of being safe:

- **Programs already running as you.** Malware on your Mac, running as your user while you're logged in, can read what you can read. FileVault, a strong Mac login password and keeping macOS updated are your first defense.
- **Approving something harmful.** Approvals only help if you read them. When in doubt, Reject and ask the AI to explain.
- **Pattern matching isn't perfect.** The command blocklist and the redaction before Claude can miss unusual cases. The sandbox, the gatekeeper and your approvals are the real locks.
- **AI mistakes.** Models can be wrong or be fooled by injected text. Check important answers (use **Sources**) and test code.
- **Your recovery key.** Lose it, and encrypted backups can't be opened on another Mac. Share it, and anyone with a copy of your data can read it.

## 18. Reporting a security problem

Found a way around one of these protections? Please don't post the details publicly. Use GitHub's **"Report a vulnerability"** button on the repository's **Security** tab. If that isn't available, open an issue that only says you found a security problem and would like a private way to share it.
