# Lemur 0.4.2


<img src="desktop/icon/lemur-1024.png" alt="Lemur icon" width="96" align="right" />

**Lemur** is a personal AI app that runs **on your Mac**, in its own window. It uses a free AI model that runs locally, so nothing you type leaves your computer unless you choose to add a cloud model.

It has four sections, all sharing the same AI "brain":

| Section | What it's for |
|---|---|
| 🏠 **Home** | Where Lemur opens: a greeting, a summary of your chats, your usage over the last 12 weeks (local vs. cloud), and the latest Assembly Line results. |
| 💬 **Chat** | A normal AI chat, like Claude.ai. A **Context** panel on the right holds files the AI can read. |
| 🧑‍💻 **Code Builder** | Point it at a project folder. The AI reads, writes and runs code there, but **only after you approve every change and command**. |
| 🔗 **Assembly Line** | A canvas of Chat and Code boxes. Connect them with lines, press **Run**, and each box's result flows into the next. |
| 🎓 **Train** | Teach your own version of the AI with example questions and answers (fine-tuning with LoRA). |

---

## Contents

1. [What you need](#1-what-you-need)
2. [First-time setup](#2-first-time-setup)
3. [Starting and stopping the app](#3-starting-and-stopping-the-app)
4. [How to use each section](#4-how-to-use-each-section)
5. [How you stay in control (safety)](#5-how-you-stay-in-control-safety)
6. [Where your stuff is saved](#6-where-your-stuff-is-saved)
7. [Troubleshooting](#7-troubleshooting)
8. [Words you'll see (glossary)](#8-words-youll-see-glossary)
9. [How the code is organized](#9-how-the-code-is-organized)
10. [Known limitations](#10-known-limitations)

---

## 1. What you need

- **A Mac with Apple Silicon** (M1 or newer). It was developed on an M5 with 16 GB of memory.
  - 16 GB of memory runs the default 7B model comfortably. With 8 GB, use the smaller `qwen2.5-coder:3b` model instead.
- **About 10 GB of free disk space**: about 5 GB for the AI model, plus room for training if you use it.
- **An internet connection for setup.** After that, everything except the optional Claude models works offline.

You'll type a few commands into **Terminal**, the Mac's text-command app. To open it, press **⌘ Command + Space**, type `Terminal`, and press **Enter**.

> **How to run a command:** copy the line from a grey box, click into the Terminal window, paste with **⌘V**, and press **Enter**. Wait until you see the prompt (the line ending in `%`) again before running the next one.

---

## 2. First-time setup

You only do this once.

### Step 1: Install Node.js (if you don't have it)

Node.js runs the website part of the app. Check whether you have it:

```bash
node --version
```

If that prints a version like `v24.x.x`, skip to Step 2. If it says `command not found`, download the **LTS** installer from **https://nodejs.org**, open it, and click through the installer.

### Step 2: Install Ollama (the program that runs AI models)

1. Go to **https://ollama.com/download** and download the Mac version.
2. Open the downloaded file and drag **Ollama** into your **Applications** folder.
3. Open **Ollama** from Applications. A small llama icon appears in your menu bar at the top of the screen, which means it's running.

### Step 3: Download the AI model

This downloads about 4.7 GB, so it can take several minutes:

```bash
ollama pull qwen2.5-coder:7b
```

> Lower on memory? Also download the smaller model (about 1.9 GB) and pick it later in **Settings**:
> ```bash
> ollama pull qwen2.5-coder:3b
> ```

### Step 4: Go to Lemur's folder in Terminal

`cd` means "change directory" (go into a folder). The easiest way, wherever the folder is:

1. In Terminal, type `cd` followed by **one space**. Don't press Enter yet.
2. Open **Finder** and find the Lemur folder (the one that contains this README). If you got Lemur as a zip, double-click the zip first to unpack it.
3. **Drag that folder into the Terminal window.** Its full path appears after `cd `.
4. Press **Enter**.

To check you're in the right place, run `ls`. You should see `start.sh`, `README.md`, `backend` and `frontend`.

### Step 5: Create the Lemur app

```bash
./desktop/make_app.sh
```

The **first** time takes a few minutes. It installs a tool called `uv`, a private copy of Python 3.12, and all the libraries Lemur needs (including the training tools), then builds the window's contents and the lemur icon. Last, it creates **Lemur.app** in your **Applications** folder.

### Step 6: Open Lemur

Press **⌘ Command + Space**, type `Lemur`, and press **Enter**. Lemur opens in its own window.

The first time, Lemur asks you to **create a password** (at least 8 characters). After that it asks for it each time Lemur opens. It keeps other programs and websites on your Mac out of Lemur.

To keep it in your Dock: while Lemur is open, right-click its lemur icon in the Dock, then choose **Options → Keep in Dock**.

---

## 3. Starting and stopping the app

**Open:** click Lemur in the Dock, or press **⌘ Space**, type `Lemur`, and press **Enter**. It starts Ollama for you if it isn't running. The first open after you've changed Lemur's code takes a couple of seconds longer, while it rebuilds.

**Close vs. quit:**
- **Closing the window** (red button) keeps Lemur running in the **menu bar**: a lemur icon at the top right of your screen. Assembly Line runs, commands, and training keep going while the window is closed. Lemur also locks, so it asks for your password when you open it again.
- **The menu-bar icon** has **Open Lemur**, **Emergency Stop**, and **Quit Lemur**. Opening Lemur.app again also brings the window back. Hold **⌘** and drag the icon to move it; it stays where you put it.
- No icon? `./desktop/make_app.sh` needs Apple's command-line tools to build Lemur.app's launcher (`xcode-select --install`). Without them, macOS hides the icon, and the red button quits Lemur instead.
- **⌘Q** (or **Quit Lemur**) really quits. This also stops any command or training that was still running.
- Prefer closing to mean quitting? Turn off **Settings → Menu bar → Keep running in the menu bar**. You can also turn off the password-on-reopen there.

### Developer mode (optional)

When you're changing Lemur's code, run it in your browser instead, with instant reloading. In Terminal, go to Lemur's folder ([Step 4](#step-4-go-to-lemurs-folder-in-terminal)), then:

```bash
./start.sh
```

It opens **http://localhost:5173** ("localhost" means "this computer"). Keep that Terminal window open while you use it, and press **Ctrl + C** in it to stop (the Control key, not Command). Developer mode and the Lemur app share the same chats and data, and can even run at the same time.

---

## 4. How to use each section

The bar on the far left switches sections. **Settings** (the ⚙ gear at the bottom) is where you pick the AI model.

### ⚙ Settings: choosing the AI model

- **Active model**: the brain used by every section. Your local Ollama models are listed, and so are your own trained versions (`lemur:v1`, `lemur:v2`, …).
- **Local models (Ollama)**: shows whether Ollama is running and which models you have.
- **Claude (optional, cloud)**: paste an Anthropic API key (from **https://console.anthropic.com**) to also use Claude models. Messages sent to Claude **leave your computer and cost money**. The key is locked in your **Mac's Keychain** (look for "Lemur: Claude API key" in the Keychain Access app), never in Lemur's files, backups, or logs. Below the key you can set a **daily spending limit** (default $2; warning at 80%, Claude pauses at 100%) and choose whether to **hide private details** (on by default).

The same model menu also sits at the top-right of every chat.

### 🏠 Home

Lemur opens here.
- **Greeting**: click **+ add your name** (or the ✏️ next to it later) so it says "Good morning, *you*".
- **Summary tiles**: chats, messages in the last 7 days, projects and pinned chats, Code Builder projects and Assembly Line canvases.
- **Pick up where you left off**: your pinned chats, then your most recent ones. Click one to open it.
- **Usage, last 12 weeks**: messages you sent each week, orange for local and blue for Claude. Hover a bar for the numbers (and the Claude cost), or use the table button to see them as a table.
- **Automation updates**: the latest Assembly Line runs and how they ended (done, stopped, or error).

Everything on Home is counted from Lemur's own data on your Mac. No AI is used, so it opens instantly.

### 💬 Chat

- Type and press **Enter** to send. **Shift + Enter** makes a new line. **■** stops a reply.
- **New chat** starts fresh. Hover a chat in the list to rename ✏️ or delete 🗑 it. Chats are saved automatically.
- **Organize your chats.** Hover a chat for ⭐ **Pin** (pinned chats sit at the top), **Move** (into a project or folder), rename, and delete. You can also drag a chat onto a project or folder.
  - **Projects** (💼 button next to New chat) group related chats. A project can hold **folders**, and its **+** starts a new chat inside it.
  - **Project files**: open any chat in a project and use **Add files to the project** in the Context panel. Every chat in that project can read them (purple "project" tag), which is handy for notes or documents you use again and again. The 👁 eye turns one off for the whole project. If the AI rewrites a project file, its new version is saved to that chat only, so the shared copy stays as you left it.
  - **Folders** (📁 button) can sit inside a project or on their own.
  - Deleting a project or folder never deletes chats: they move up a level. Pinned chats are never auto-deleted.
- **Context panel** (right side, toggle with ⇥):
  - **Add files**: use the 📎 paperclip, the **Add files** button, or drag files onto the chat. Text, code, Markdown, PDFs and images all work.
  - **Big PDFs (up to 250 MB).** After you add one, Lemur reads it in the background (a progress bar shows under the file), then marks it **searchable**. For every message, the AI reads only the passages most relevant to your question, found by meaning and by keywords, so even a 2,000-page PDF works. A note above the reply says how many passages it read.
    - Answers show **Sources** chips with page numbers (like `book.pdf · p. 807`). Click one to open the PDF at that page. Lemur finds those pages itself by matching the answer to the passages, so they appear even when the AI forgets to cite.
    - Meaning search uses a small local model, `nomic-embed-text` (install it with `ollama pull nomic-embed-text`). Without it, Lemur searches by keywords only.
    - Scanned PDFs (pictures of pages, with no text inside) are read with your Mac's **Live Text** engine instead, page by page. The file then shows "text read · searchable".
    - Other files can be up to 20 MB.
  - **Photos and screenshots**: Lemur reads the text in them with Live Text (built into macOS: nothing to download, nothing leaves your Mac), so the AI can use it. The AI can't see what's in the picture itself, only its text.
  - **Scan pages** (the **Scan** button next to Add files): turn photos of pages into one PDF.
    - Add photos, one per page (AirDrop them from your iPhone, or drag them in). They're put in order by file name; hover a photo to move or remove it.
    - Lemur finds each page's edges, straightens and crops it, whitens the paper, and makes one small PDF. It then reads the text, so the AI can search it and cite page numbers.
    - In a project chat, choose whether the PDF goes to this chat or to the whole project.
  - **Questions about a whole big document** ("summarize this book", "list every deadline") can't be answered from a few passages, so Lemur builds an **automatic Assembly Line**:
    - **Reader** boxes each read one part of the document (as much as fits the AI's memory) and take notes with page numbers.
    - **Combine** boxes merge the notes when there are many, and an **Answer** box writes the final answer, citing pages.
    - Every box reads only what fits, so nothing gets cut off. A small model just takes more steps.
    - Jobs Lemur estimates at 5 minutes or less start by themselves, with a progress card in the chat (**Stop**, **Open in Assembly Line**), and the answer appears in the chat when they finish.
    - Longer jobs are offered under a normal answer: **Read the whole document** (with the number of readers and a time estimate).
    - The canvas stays in Assembly Line, where you can watch it, see every box's notes, or run it again.
- **Quick answers.** Simple questions ("Is 17 prime?", "Who wrote Hamlet?", "thanks!") get a direct answer in a sentence or two, with no code, headings or lists. They're also much faster, about half a second instead of several.
  - Anything that asks for code, steps, an explanation, a comparison, or a summary gets a full answer as usual.
  - Quick answers have a ⚡ **Quick answer** tag and a **More detail** button for when you want the long version.
  - Turn it off in **Settings → Answers**.
- **Confidence score.** Longer answers get a **Confidence %** pill: green (80%+), amber (60–79%), or red ("double-check this"). Click it to see what it's made of:
  - **Certainty:** how sure the model was of the words it wrote. Ollama reports this for every word, and made-up facts come with more hesitation.
  - **Support:** when your documents were used, how much of the answer matches them.
  - **Least sure about:** the names, numbers, and dates it hesitated on. Those are the ones to check.
  - It's an estimate, not a guarantee. Claude doesn't report word probabilities, so Claude answers only get a score when documents were used.
  - Sources chips prefer pages Lemur verified itself: if the AI cites a wrong page, the chip shows the right one.
- **AI memory (context window)**, in Settings: how much the local AI reads at once. **Standard (8k)**, **Large (16k, the default)**, or **Maximum** (the model's limit: 32k for qwen2.5-coder). Bigger fits more files and gives automatic Assembly Lines fewer, bigger parts, but replies start slower and use more memory.
  - **Files the AI writes**: when the AI writes a complete file in a labeled code block (for example ```` ```python hello.py ````), it's saved here automatically.
  - Click a file to **preview** it. The 👁 eye switches whether the AI can see it, and 🗑 removes it.
  - The panel estimates how many **tokens** your files use. If it's more than the model can read, long files get cut short and you'll see a warning.
- Hover any AI reply and click **Save as training example** to collect it for the Train page.

### 🧑‍💻 Code Builder

1. Click **Choose folder…** and pick (or create, with **New Folder**) a folder **just for this project**. You can also paste a folder path or click a recent project.
2. The screen splits into four parts:
   - **Files** (left): click to open, ＋ for a new file, ⟳ to refresh.
   - **Editor** (middle): edit and save with **⌘S**. Your own edits don't need approval.
   - **AI assistant** (right): ask for something, e.g. "Create a Python script that prints the times table for 7, then run it."
   - **Terminal** (bottom): output of commands. You can type your own commands there too.
3. The AI's requests appear as **cards**:
   - 📖 *Read file*: happens automatically, because reading can't change anything.
   - ✏️ *Create / Edit file*: shows a **diff** (green = added lines, red = removed lines). Click **Approve & save** or **Reject**.
   - ▶ *Run a command*: shows the exact command. Risky ones get a red warning. Click **Run it** or **Reject**.
4. After you've decided on everything, the AI automatically sees the results and continues, until it says it's done.

Tips: ask for **one small step at a time**, and **always read the diff** before approving.

### 🔗 Assembly Line

1. Click **+ New Context**, name the box, and choose **Chat** or **Code** (Code boxes need a project folder).
2. Type an **instruction** into each box (what it should do).
3. **Connect boxes**: drag from a box's **right dot** to another box's **left dot**. Click the label on a line to choose what passes along it: **message + files**, **message**, or **files**.
4. Press **▶ Run**:
   - Boxes run in order, and the one working **glows**.
   - Each box ends by showing its **Output**.
   - If a box fails, the run stops and the **error appears on that box** in red.
   - **■ Stop** ends a run early.
5. **Code boxes pause the run** when they want to change files or run commands. Click **Open box** in the banner, approve or reject, and the run continues by itself.
6. **Click a box** to open it full-size as a real Chat or Code Builder. **← Back to canvas** (or Esc) shrinks it back to a summary.

Everything saves automatically. The menu at the top-left renames, switches, creates and deletes canvases. Deleting boxes or canvases never touches your project folders.

### 🎓 Train (fine-tuning)

1. **Collect examples** (aim for 50+; the minimum is 5):
   - **Add example**: type a prompt and the response you want.
   - **Import .jsonl**: one example per line, for example:
     ```json
     {"prompt": "What is a loop?", "response": "A loop repeats code. For example..."}
     ```
     The `instruction/output`, `question/answer`, `prompt/completion` and chat `messages` formats also work.
   - **Save as training example** on Chat replies.
2. **Pick a base model.** Start with **0.5B + Quick** for a fast first test, then use **3B** for real results.
3. Press **Train vN** and watch the steps. **Loss** going down means the model is getting closer to your examples. Training can take minutes to an hour depending on the model and length, and chatting will be slow meanwhile.
4. When it's done, click **Use** on the new version, or pick it in the model menu. Older versions stay available, so you can switch back anytime.

---

## 5. How you stay in control (safety)

The short version is below. **[SECURITY.md](SECURITY.md)** explains every safety feature in plain English, including its limits.

- **A password and a locked front door.** Lemur only accepts connections from this Mac (127.0.0.1), refuses requests sent by other websites you visit, and needs your password before anything works. Network access for other devices is off unless you turn it on in **Settings → Security**, and doing that shows a warning first.
- **Local by default.** The AI runs on your Mac, and your chats and files stay in `data/`. Only Claude models (if you add a key) send messages out.
- **The Code Builder can't touch anything outside the project folder:**
  1. Every file path is checked, so `../`, absolute paths like `/etc/…`, `~`, and shortcuts (symlinks) pointing outside are refused.
  2. Every command runs inside a **macOS sandbox** that blocks writing anywhere outside the project folder. The only exceptions are temporary folders and the npm/pip download caches. This applies even if you approve a bad command.
  3. Commands have **time, memory, and CPU limits** (Settings → Command safety; default 2 minutes, 2 GB, 300 CPU-seconds) and can't wait for keyboard input.
  4. Commands can only reach the internet through Lemur's **allowlist gatekeeper**: package sites (pypi.org, registry.npmjs.org, github.com…) by default. The sandbox blocks any direct connection, so tools can't sneak around it. You can switch internet for commands off, or open it, in Settings.
  5. Optional **Docker mode** runs commands in a throwaway container that only sees the project folder (if Docker isn't running, Lemur falls back to the sandbox and says so).
- **Risky actions are shown in red.** Each approval card says in plain English what it will do. Deleting files, `sudo`, `chmod`, touching secrets (like `~/.ssh`) or system folders, sending data off your Mac, and "download and run" commands are high-risk: their **Approve** button stays locked until you tick **"I understand"**, and **Approve all** skips them. Commands you type in the terminal yourself get the same check.
- **Outside content is labeled "untrusted."** Files, command output, and other AI steps are wrapped in `<untrusted_data>` markers, and the AI is told never to follow instructions found inside them. (A model can still be fooled, which is why your approvals stay in charge.)
- **You can undo the AI.** Lemur snapshots a project right before every AI change you approve. **Undo last AI change** (top of the Code Builder) puts the files back; click again to go further back. Files deleted with `rm` (by the AI or you) go to the project's `.lemur_trash` folder instead of disappearing.
- **Emergency Stop.** The red **Stop all** button in the sidebar (or **⌘ + .**) instantly stops every running command, Assembly Line run, training, and AI reply.
- **Safe mode** (Settings): a lockdown switch. While on, there are no terminal commands, no internet (Claude and downloads are off), and no plugins. Turning it off needs your password.
- **Activity log.** The **Activity** section lists everything that happened: AI requests, approvals, commands, model calls (marked LOCAL or CLOUD), logins, blocked requests, backups. Search it, filter it, and export it as CSV. Secrets are hidden before anything is logged.
- **Assembly Line guard rails.** Tick **Pause before running** on any box and the run stops in front of it, shows exactly what it will send to the AI, and waits for **Continue** or **Stop here**. Every run has limits on AI steps and minutes of work (time waiting for you doesn't count; change them in Settings). A box whose AI keeps asking for the same thing is stopped as a loop. **Dry run** shows the order, prompts, and pauses without running anything. The big red **STOP RUN** button ends a run at any time.
- **Cloud guard rails.** Every message shows a **LOCAL** or **CLOUD** tag. Before anything goes to Claude, emails, phone numbers, API keys, passwords, private keys, and card numbers are swapped for placeholders (Claude never sees them; Lemur puts the real values back on your Mac). A daily spending limit pauses Claude when reached.
- **Privacy controls** (Settings → Privacy): auto-delete chats unused for 7/30/90/365 days, and **Delete all data**, which needs your password and typing DELETE, wipes everything Lemur stored (overwriting the database so nothing lingers), and keeps your own project folders.
- **Encrypted data.** Chats, canvases, approvals, training examples, Activity details, Context files, and backups are encrypted with a random key kept in your Mac's Keychain ("Lemur: data encryption key"). A copy of the data folder or a backup zip is unreadable without it. **Save your recovery key** (Settings → Privacy → Show recovery key): you need it to restore a backup on another Mac.
- **Reviewed training data.** Examples saved from a chat or imported start as **Needs review**; training only uses examples you've approved. Mark a few as **Test** and every new version is automatically quizzed on them, with a similarity score you can compare against the version you use now (switch back with **Use**). Training only loads `.safetensors` model files and never runs code that comes with a downloaded model.
- **Checkable answers.** When Chat answers from your Context files it cites them like `[source: notes.pdf]`, and a **Sources** chip lets you open the file to check. When the Code Builder AI says it's done, Lemur syntax-checks the Python, JavaScript, JSON, and shell files it changed (without running them); if one is broken, the AI is asked to fix it, and the fix still needs your approval.
- **Security check** (Settings): one click runs `pip-audit` and `npm audit` to look for known security holes in the libraries Lemur is built from, and tells you how to update them.
- **Nothing changes without your click.** Every file change shows a before/after diff and every command is shown in full, and both wait for **Approve**. This also applies in the middle of an Assembly Line run.
- **Folders that are too broad are refused**: your whole home folder, Desktop, Documents, Downloads, and any folder that contains this app itself.

---

## 6. Where your stuff is saved

Everything lives in the **`data`** folder inside Lemur's folder:

| What | Where |
|---|---|
| Chats, canvases, settings, training examples, version list | `data/workspace.db` (an SQLite database file) |
| Files in Chat Context panels | `data/files/` |
| Training data and LoRA add-ons per version | `data/training/v1/`, `v2/`, … |
| Downloaded base models for training | `data/models/` |
| Lemur app's log (useful when something goes wrong) | `data/logs/lemur.log` |
| The window's remembered state (last open chat, panel layout) | `data/webview/` |
| Undo snapshots of your Code Builder projects | `data/snapshots/` (separate from your project's own git) |
| Backups made in Settings → Backup & Restore | `~/Lemur-backups/` (in your home folder, outside Lemur's folder) |
| Your trained models themselves | inside Ollama (see them with `ollama list`) |

Code Builder projects stay in **their own folders**, wherever you chose them. Files deleted there go to the project's **`.lemur_trash`** folder, where you can drag them back out.

**Back up**: in **Settings → Backup & Restore**, click **Back up now**. Restoring a backup first makes an automatic "before-restore" backup, so you can switch back. Backups never include your password or Claude key.

**Start completely fresh** (moves your data to the Trash, so you can still get it back). Quit Lemur, go to Lemur's folder in Terminal ([Step 4](#step-4-go-to-lemurs-folder-in-terminal)), then:

```bash
mv data "$HOME/.Trash/lemur-data-$(date +%s)"
```

---

## 7. Troubleshooting

Inside Lemur, problems appear in red boxes with an explanation. For anything else, look at Lemur's log, `data/logs/lemur.log` in Lemur's folder (in developer mode, the Terminal window running `./start.sh` shows the same messages).

| Problem | What it means | Fix |
|---|---|---|
| Lemur's icon bounces in the Dock, then disappears | Lemur hit a problem while starting. | Open `data/logs/lemur.log` (in Lemur's folder) and read the last lines. Usually it shows a pop-up explaining what's wrong. |
| "Lemur is already open" | You opened it twice. | Look for its window, or click its Dock icon. |
| Forgot your password | Lemur stores only a scrambled fingerprint of it, so it can't be recovered. | Quit Lemur. In Terminal, go to Lemur's folder and run `backend/.venv/bin/python backend/reset_password.py`. Open Lemur and create a new password. Your chats and other data stay. |
| Chats show "[Encrypted. Enter your recovery key…]" | This Mac doesn't have the key for your encrypted data (e.g. you restored a backup on a new Mac). | Settings → Privacy → paste your recovery key → **Unlock**. |
| A command says "CONNECT tunnel failed, response 403" or can't connect | The website isn't on the command allowlist. | Settings → Command safety → add the site (e.g. `pypi.org`) to the list, or switch internet for commands to Open. |
| "Stopped: it used more than … MB" / "… seconds" | A command hit a safety limit. | Raise the limit in Settings → Command safety if the command really needs more. |
| "Too many wrong passwords" | After 5 wrong tries, logins pause for a minute. | Wait 60 seconds and try again. |
| "Another program is using port 47800" | Something else took the port Lemur uses. | Quit that program, or restart your Mac. |
| Lemur stopped opening after you moved or renamed Lemur's folder | Lemur.app remembers where the folder was. | Run `./desktop/make_app.sh` again from the folder's new place. |
| "Lemur needs Node.js…" | Node.js isn't installed (it's needed to build the window's contents). | Install it from **https://nodejs.org** ([Step 1](#step-1-install-nodejs-if-you-dont-have-it)). |
| `zsh: permission denied: ./start.sh` (or `make_app.sh`) | The script isn't marked as runnable. | Run `chmod +x start.sh desktop/make_app.sh`, then try again. |
| `zsh: no such file or directory: ./start.sh` | You're not in the app's folder. | Run the `cd` command from [Step 4](#step-4-go-to-lemurs-folder-in-terminal) first. |
| "Can't reach Ollama. Is the Ollama app running?" | The Ollama app isn't open. | Open **Ollama** from Applications (look for the llama in the menu bar), then retry. |
| "Ollama doesn't have the model …" | That model isn't downloaded. | Run `ollama pull qwen2.5-coder:7b` (or whichever model it names). |
| Model menu shows "(not available)" | The selected model isn't downloaded, or Ollama is off. | Open Ollama, or pick another model in **Settings**. |
| "Port 8000 (or 5173) is already in use" | The app is already running in another Terminal window. | Close that window (or press Ctrl+C in it), then start again. To see what's using the port: `lsof -i :8000` |
| The first reply is very slow | The model is loading into memory (10–30 s). | Normal. Later replies are faster. |
| Everything is slow or the Mac is sluggish | The model plus other apps are filling your memory. | Close other apps, or switch to `qwen2.5-coder:3b` in Settings. |
| The AI forgets what's in a long file | It's past the model's **context window**. | Hide files you don't need (👁), or use smaller files. |
| A Chat file wasn't saved to the Context panel | The model didn't label its code block with a file name. | Ask: "Save that as `name.py`". |
| Code Builder card shows "outside the project folder" | The AI tried to reach outside your folder, so the safety lock blocked it. | Expected. Ask it to use paths inside the project. |
| "The file changed after the AI proposed this edit" | You edited the file after the AI wrote its change, so it wasn't applied (to protect your edit). | Ask the AI to try again. |
| A command says `[stopped]` | It ran longer than 2 minutes, or you pressed Stop. | Commands that never end (like web servers) should be run in your own Terminal instead. |
| Assembly Line: "Your connections form a loop" | Some box eventually feeds back into itself. | Delete one line in the loop (hover its label, click ×). |
| Assembly Line run stuck on "needs your approval" | A Code box is waiting for you. | Click **Open box** in the banner and approve or reject. |
| Train: "Your Mac ran out of memory" | The model is too big for the memory that's free. | Use a smaller base model or **Quick**, and quit other apps (especially browsers). |
| Train: "Couldn't download the base model" | No internet, or Hugging Face is unreachable. | Check your connection and try again. |
| Train fails at "Add it to Ollama" | Ollama couldn't import the trained model. | Make sure Ollama is open and updated (download the latest from ollama.com). The log (Show details) has the exact message. |
| A version says "The app was closed while this was training" | The app stopped mid-training. | Train again. Unfinished versions can be deleted. |
| The window (or page) is blank or looks broken | The website part didn't build or start cleanly. | Quit Lemur, delete the `frontend/node_modules` folder, and run `./desktop/make_app.sh` again (it reinstalls and rebuilds). |
| Something's badly broken and you want a clean slate | — | See "Start completely fresh" in [section 6](#6-where-your-stuff-is-saved). Your project folders aren't affected. |

**Useful Ollama commands:**

```bash
ollama list
```

shows downloaded models (including your trained `lemur:vN` versions)

```bash
ollama ps
```

shows which model is loaded in memory right now

---

## 8. Words you'll see (glossary)

- **Frontend**: the part you see and click in the browser (React, in `frontend/`).
- **Backend**: the program behind the scenes that talks to the AI and saves your data (Python, in `backend/`).
- **API**: the list of requests the frontend can send the backend, like "send this chat message" or "list my files".
- **localhost / port**: "localhost" is your own computer. A port is a numbered door programs use to talk: the website is on 5173, the backend on 8000, Ollama on 11434.
- **Model**: the AI itself, a big file of learned numbers. **7B** means about 7 billion of those numbers; bigger is usually smarter but slower and hungrier.
- **Ollama**: the free app that runs models on your Mac.
- **Token**: the chunk size models read text in, about 4 characters.
- **Context window**: how much text a model can read at once (instructions, files, chat and reply together). This app sets 16,384 tokens for local models.
- **Streaming**: showing the reply piece by piece as it's written, instead of all at the end.
- **Markdown**: simple text formatting like `**bold**` and ```` ``` ```` code blocks, which the app turns into nice-looking text.
- **Agent**: an AI that works in a loop. It asks to do things, sees the results, and continues.
- **Diff**: a before/after comparison of a file. Green lines were added, red lines removed.
- **Sandbox**: an operating-system lock that limits what a program can touch.
- **Node / box**: one item on the Assembly Line canvas. **Edge / line**: a connection between two boxes.
- **Fine-tuning**: teaching an existing model with your own examples.
- **LoRA**: fine-tuning a small add-on layer instead of the whole model, which is what makes it possible on a laptop.
- **MLX**: Apple's machine-learning library for Apple Silicon chips. **PEFT**: Hugging Face's library for the same job on other computers.
- **Loss**: during training, how far the model's answers are from your examples. Lower is closer. Very low on a few examples usually means it just memorized them.
- **JSONL**: a text file with one JSON object (a `{"key": "value"}` record) per line.
- **SQLite**: a small database that lives in one file (`data/workspace.db`).
- **pywebview**: the library that shows Lemur in a native Mac window (using WebKit, the engine inside Safari) instead of a browser tab.

---

## 9. How the code is organized

Every file starts with a **"WHAT THIS FILE DOES"** note.

```
Lemur/   (the folder that contains this README)
├── start.sh                  ← developer mode: Lemur in your browser, with instant reloading
├── README.md                 ← this file
├── desktop/                  ← the Lemur desktop app
│   ├── launcher.py           ← what Lemur.app runs: starts the backend + opens the window
│   ├── make_app.sh           ← creates Lemur.app in your Applications folder
│   ├── make_icon.py          ← turns the lemur drawing into the app icon
│   └── icon/                 ← lemur-icon.svg (the drawing), Lemur.icns, lemur-1024.png
├── data/                     ← your chats, files, canvases, training (created on first run)
├── backend/                  ← Python + FastAPI
│   ├── main.py               ← starts the server, plugs in every section
│   ├── database.py           ← all saving/loading (SQLite)
│   ├── providers/            ← the AI "brain" switchboard: ollama.py, anthropic_provider.py
│   ├── routes/               ← the API, one file per section:
│   │                            chat.py, files.py, settings.py, code.py, canvas.py, train.py
│   ├── file_store.py         ← Context-panel files on disk + what the AI gets to see
│   ├── doc_index.py          ← big documents: read, cut into passages, search (RAG)
│   ├── ocr.py                ← reads text in photos and scanned PDFs (macOS Live Text)
│   ├── scanner.py            ← photos of pages → one straightened PDF (the Scan button)
│   ├── ai_files.py           ← spots files the AI wrote in a chat reply
│   ├── code_tools/
│   │   ├── sandbox.py        ← the folder lock + sandboxed command runner
│   │   ├── project.py        ← reads/writes project files (through the lock)
│   │   └── agent.py          ← the Code Builder AI loop (actions, approvals, results)
│   ├── chain.py              ← runs Assembly Line canvases (order, prompts, pauses)
│   └── training/
│       ├── jobs.py           ← a training run, step by step (MLX → merge → Ollama)
│       └── train_peft.py     ← fallback trainer for non-Apple computers
└── frontend/                 ← React + Vite + Tailwind
    └── src/
        ├── index.css         ← the Lemur look: light grey, black + orange, light-grey small icons
        ├── App.jsx           ← the overall layout (left bar + current section)
        ├── api.js            ← every call from the browser to the backend
        ├── pages/            ← one per section: Chat, CodeBuilder, AssemblyLine, Train, Settings
        └── components/       ← reusable pieces:
            ├── ChatSession.jsx, ContextPanel.jsx, FilePreview.jsx, Markdown.jsx, ModelPicker.jsx
            ├── code/         ← file tree, editor, AI panel, action cards, diff, terminal
            └── canvas/       ← boxes, lines, the "new box" dialog, full-size box view
```

**Ideas for learning by tinkering** (the Code Builder can help with these, inside a *copy* of the project):
- Change the AI's personality: edit `SYSTEM_PROMPT` in `backend/routes/chat.py`.
- Change the accent color: search for `orange` in `frontend/src/` (Tailwind color names), or redraw the logo in `frontend/src/components/LemurLogo.jsx`.
- Add a training preset: edit `PRESETS` in `backend/training/jobs.py`.

> In **developer mode** (`./start.sh`), saved changes to backend files restart the backend automatically, and frontend changes appear in the browser instantly. The **Lemur app** picks up your changes the next time you open it. Avoid editing backend files **during a training run or an Assembly Line run**, because the restart would interrupt them.

---

## 10. Known limitations

- **Small local models make mistakes.** The 7B model sometimes forgets file-name labels or action tags, or rewrites more than needed. Read diffs before approving, and give it one small step at a time.
- **Not tested for real yet:** these parts were tested with stand-in tools, but not with a real model download and Ollama import:
  - The very first **real** training run, especially the "Add it to Ollama" step.
  - The **Hugging Face PEFT** trainer for non-Apple computers. It couldn't be tested on an Apple Silicon Mac and may need small fixes on another machine.
- **One at a time:** one training run, and one run per canvas, at a time.
- **Restarting the app stops runs:** an Assembly Line run or a training run doesn't survive a restart. Everything it finished is saved, and you start it again.
- **Context panel images:** Lemur reads the text in images (Live Text), but the default coding models can't "see" what's in the picture itself. Handwriting is read only when it's fairly neat.
- **Mac only:** the Lemur app, `start.sh`, the folder picker and the command sandbox all rely on macOS.
- **Lemur.app lives with its folder:** it runs the code in Lemur's folder, so keep that folder where it is (or rerun `make_app.sh` after moving it).

---

## License

Lemur is open source under the [MIT License](LICENSE). You're free to use, change and share it, as long as you keep the copyright notice.

Lemur doesn't include any AI models. You download them yourself through Ollama or the Train page, and each model has its own license (see its page on ollama.com or huggingface.co).
