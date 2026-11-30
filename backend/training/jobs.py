"""
WHAT THIS FILE DOES:
Runs a fine-tuning job: it turns your examples into a new model version
(lemur:v1, lemur:v2, ...) that shows up in the model menu.

KEY IDEAS
- Fine-tuning = showing a model lots of examples so it learns your style or task.
- LoRA = instead of changing all of the model's billions of numbers (slow, needs a
  huge computer), we train a small "add-on" layer that sits on top of it. That's
  what makes training possible on a laptop.
- MLX = Apple's machine-learning library, made for Apple Silicon chips (like your M5).
  On other computers we fall back to Hugging Face PEFT (see train_peft.py).
- "Loss" = how far the model's answers are from your examples. It should go DOWN
  while training. (Very low on a tiny dataset can mean it just memorized them.)

THE STEPS (each one shows up in the Train page's log)
  1. Prepare: write your examples into the files the trainer reads (train/valid .jsonl)
  2. Free memory: tell Ollama to unload models, so training has room
  3. Train: download the base model (first time only), then train the LoRA add-on
  4. Merge: bake the add-on into a full copy of the model
  5. Import: hand that model to Ollama as "lemur:vN"
  6. Clean up: delete the big temporary merged copy (the small add-on is kept)
"""

import asyncio
import importlib.util
import json
import os
import platform
import random
import re
import shutil
import signal
import sys
import time
from collections import deque
from pathlib import Path

import httpx

import activity
import database

TRAIN_DIR = database.DATA_DIR / "training"
HF_HOME = database.DATA_DIR / "models" / "huggingface"  # base model downloads live here (easy to delete)
MODEL_FAMILY = "lemur"  # versions are named lemur:v1, lemur:v2, ...
MIN_EXAMPLES = 5

BASE_MODELS = [
    {"id": "qwen2.5-coder-0.5b", "label": "Qwen2.5-Coder 0.5B", "note": "Tiny and fast. Great for a first test run.",
     "mlx": "mlx-community/Qwen2.5-Coder-0.5B-Instruct-4bit", "hf": "Qwen/Qwen2.5-Coder-0.5B-Instruct", "download_gb": 0.3},
    {"id": "qwen2.5-coder-1.5b", "label": "Qwen2.5-Coder 1.5B", "note": "Quick to train, decent answers.",
     "mlx": "mlx-community/Qwen2.5-Coder-1.5B-Instruct-4bit", "hf": "Qwen/Qwen2.5-Coder-1.5B-Instruct", "download_gb": 0.9},
    {"id": "qwen2.5-coder-3b", "label": "Qwen2.5-Coder 3B", "note": "Recommended for Macs with 16 GB of memory.",
     "mlx": "mlx-community/Qwen2.5-Coder-3B-Instruct-4bit", "hf": "Qwen/Qwen2.5-Coder-3B-Instruct", "download_gb": 1.8},
    {"id": "qwen2.5-coder-7b", "label": "Qwen2.5-Coder 7B", "note": "Best answers, but slow and may run out of memory on 16 GB.",
     "mlx": "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit", "hf": "Qwen/Qwen2.5-Coder-7B-Instruct", "download_gb": 4.3},
]
PRESETS = {
    "quick": {"label": "Quick", "iters": 100, "note": "a few minutes"},
    "standard": {"label": "Standard", "iters": 300, "note": "about 3x longer"},
    "thorough": {"label": "Thorough", "iters": 600, "note": "about 6x longer"},
}
STEPS = [
    "Prepare your examples",
    "Free up memory",
    "Download base model (first time only) & train",
    "Merge the add-on into the model",
    "Add it to Ollama",
    "Clean up",
    "Test it on your test examples",
]


def training_examples() -> list[dict]:
    """Only examples YOU approved, and not the ones set aside for testing."""
    return [e for e in database.list_examples() if e.get("approved") and e.get("role", "train") == "train"]


def test_examples() -> list[dict]:
    return [e for e in database.list_examples() if e.get("approved") and e.get("role") == "test"]


# ---------------------------------------------------------------------------
# Automatic evaluation ("the test set")
# ---------------------------------------------------------------------------
# Examples you mark as TEST are never trained on. After each new version is made,
# Lemur asks it every test prompt and compares its answer with yours. The score is
# a rough "how similar are the words" percentage (0-100): useful for comparing
# versions with each other, not a grade. If a new version scores lower than the
# one you use now, keep the old one (one click on "Use").

EVAL_TIMEOUT = 180  # seconds per test question


def similarity(answer: str, expected: str) -> float:
    import difflib
    # Compare words and numbers only (punctuation and spacing don't count).
    a, b = re.findall(r"\w+", answer.lower()), re.findall(r"\w+", expected.lower())
    if not a or not b:
        return 0.0
    return round(100 * difflib.SequenceMatcher(None, a, b).ratio(), 1)


async def evaluate_version(version: dict, log=None) -> dict:
    """Ask the version every test prompt, score the answers, and save the result."""
    from providers.ollama import OllamaProvider

    tests = test_examples()
    if not tests:
        database.update_version(version["id"], eval_status="skipped")
        return {"status": "skipped"}
    database.update_version(version["id"], eval_status="running")
    provider, results = OllamaProvider(), []
    try:
        for i, t in enumerate(tests, start=1):
            if log is not None:
                log.append(f"Testing {version['name']}: question {i} of {len(tests)}…")

            async def ask():
                out = ""
                async for piece in provider.stream_chat(version["name"], [{"role": "user", "content": t["prompt"]}]):
                    out += piece
                return out

            answer = await asyncio.wait_for(ask(), EVAL_TIMEOUT)
            results.append({"prompt": t["prompt"], "expected": t["response"], "answer": answer,
                            "score": similarity(answer, t["response"])})
    except Exception as e:  # e.g. Ollama not running, or a question took too long
        database.update_version(version["id"], eval_status="failed", eval_details=json.dumps({"error": str(e), "results": results}))
        return {"status": "failed", "error": str(e)}
    score = round(sum(r["score"] for r in results) / len(results), 1)
    database.update_version(version["id"], eval_status="done", eval_score=score, eval_details=json.dumps({"results": results}))
    activity.log("training", "Version tested", f"{version['name']}: {score}% similar on {len(results)} test example(s)")
    return {"status": "done", "score": score}

# The chat format Qwen models expect. Ollama needs this to know how to lay out a conversation.
QWEN_TEMPLATE = '''{{- if .System }}<|im_start|>system
{{ .System }}<|im_end|>
{{ end }}{{- range .Messages }}<|im_start|>{{ .Role }}
{{ .Content }}<|im_end|>
{{ end }}<|im_start|>assistant
'''

JOB: dict | None = None  # the current (or last) training job. Only one at a time.


class JobError(Exception):
    pass


# ---------------------------------------------------------------------------
# What this computer can do
# ---------------------------------------------------------------------------

def trainer_kind() -> str:
    """'mlx' on Apple Silicon Macs, otherwise 'peft' (Hugging Face)."""
    return "mlx" if sys.platform == "darwin" and platform.machine() == "arm64" else "peft"


def trainer_installed() -> bool:
    if trainer_kind() == "mlx":
        return importlib.util.find_spec("mlx_lm") is not None
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers", "peft"))


def ollama_cli() -> str | None:
    """Find the `ollama` command-line program (installed alongside the Ollama app)."""
    for candidate in (shutil.which("ollama"), "/usr/local/bin/ollama", "/opt/homebrew/bin/ollama",
                      "/Applications/Ollama.app/Contents/Resources/ollama"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def status() -> dict:
    return {
        "trainer": trainer_kind(),
        "installed": trainer_installed(),
        "install_hint": None if trainer_installed() else (
            "Restart the app with ./start.sh to install the training tools."
            if trainer_kind() == "mlx" else
            "This computer isn't an Apple Silicon Mac, so training uses Hugging Face PEFT. Install it with:  "
            "backend/.venv/bin/pip install torch transformers peft"
        ),
        "ollama_cli": ollama_cli(),
        "base_models": BASE_MODELS,
        "presets": PRESETS,
        "steps": STEPS,
        "min_examples": MIN_EXAMPLES,
        "approved_count": len(training_examples()),
        "test_count": len(test_examples()),
        "job": public(JOB),
    }


def public(job: dict | None) -> dict | None:
    if not job:
        return None
    out = {k: v for k, v in job.items() if k not in ("task", "proc", "log")}
    out["log"] = list(job["log"])[-200:]
    return out


# ---------------------------------------------------------------------------
# Commands (kept as small functions so they're easy to read and to swap out in tests)
# ---------------------------------------------------------------------------

def lora_command(base: dict, data_dir: Path, adapter_dir: Path, iters: int, batch: int) -> list[str]:
    if trainer_kind() == "mlx":
        return [
            sys.executable, "-m", "mlx_lm.lora",
            "--model", base["mlx"],
            "--train",
            "--data", str(data_dir),
            "--adapter-path", str(adapter_dir),
            "--iters", str(iters),
            "--batch-size", str(batch),
            "--num-layers", "8",               # how many of the model's layers get a LoRA add-on
            "--learning-rate", "1e-5",         # how big each learning step is (small = gentle)
            "--steps-per-report", str(max(1, iters // 20)),
            "--steps-per-eval", str(max(10, iters // 2)),
            "--val-batches", "10",
            "--save-every", str(iters),
            "--max-seq-length", "2048",
            "--grad-checkpoint",               # saves memory at the cost of some speed
            "--mask-prompt",                   # learn from YOUR responses, not from the prompts
            "--seed", "42",
        ]
    return [sys.executable, str(Path(__file__).parent / "train_peft.py"), "train",
            "--model", base["hf"], "--data", str(data_dir), "--adapter-path", str(adapter_dir),
            "--iters", str(iters), "--batch-size", str(batch)]


def fuse_command(base: dict, adapter_dir: Path, fused_dir: Path) -> list[str]:
    if trainer_kind() == "mlx":
        return [sys.executable, "-m", "mlx_lm.fuse", "--model", base["mlx"], "--adapter-path", str(adapter_dir),
                "--save-path", str(fused_dir), "--dequantize"]
    return [sys.executable, str(Path(__file__).parent / "train_peft.py"), "fuse",
            "--model", base["hf"], "--adapter-path", str(adapter_dir), "--save-path", str(fused_dir)]


def ollama_create_command(name: str, modelfile: Path, quantize: bool) -> list[str]:
    cmd = [ollama_cli() or "ollama", "create", name, "-f", str(modelfile)]
    if quantize:
        cmd += ["--quantize", "q4_K_M"]  # shrink it to 4-bit so it's small and fast, like the other models
    return cmd


# ---------------------------------------------------------------------------
# Running a job
# ---------------------------------------------------------------------------

TRAIN_LINE = re.compile(r"^\s*(\d+)\s+([\d.]+)\s*[▼▲]")          # new MLX table:  "  10    1.234 ▼   ..."
VAL_LINE = re.compile(r"^\s*(\d+)\s+val\s+([\d.]+)")              # new MLX table:  "  50    val 1.100 ..."
OLD_TRAIN = re.compile(r"Iter (\d+): Train loss ([\d.]+)")        # older MLX:      "Iter 10: Train loss 1.234"
OLD_VAL = re.compile(r"Iter (\d+): Val loss ([\d.]+)")


def _log(job, text):
    for line in text.splitlines():
        line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).rstrip()
        if line:
            job["log"].append(line)
            _parse_progress(job, line)


def _parse_progress(job, line):
    m = TRAIN_LINE.match(line) or OLD_TRAIN.search(line)
    if m:
        job["iter"] = int(m.group(1))
        job["train_loss"] = float(m.group(2))
        job["loss_history"].append([job["iter"], job["train_loss"]])
        return
    m = VAL_LINE.match(line) or OLD_VAL.search(line)
    if m:
        job["val_loss"] = float(m.group(2))


async def _run(job, cmd, cwd: Path):
    """Run one command, streaming its output into the job log. Raises JobError if it fails."""
    env = dict(os.environ)
    env.update({"HF_HOME": str(HF_HOME), "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "120"})
    if database.get_setting("safe_mode") == "on":
        # Safe mode: no internet. Only base models already downloaded can be used.
        env.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    job["log"].append(f"$ {' '.join(cmd)}")
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=str(cwd), env=env, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, start_new_session=True,
    )
    job["proc"] = proc
    buffer = ""
    try:
        while True:
            chunk = await proc.stdout.read(2048)
            if not chunk:
                break
            # Progress bars redraw with "\r"; treat that like a new line.
            buffer += chunk.decode("utf-8", errors="replace").replace("\r", "\n")
            *lines, buffer = buffer.split("\n")
            _log(job, "\n".join(lines))
        _log(job, buffer)
        code = await proc.wait()
    finally:
        if proc.returncode is None:
            _kill(proc)
        job["proc"] = None
    if code != 0:
        raise JobError(_friendly_failure(job, code))


# Common problems, spotted in the last lines of the log, explained in plain English.
HINTS = [
    (("hf_hub_offline", "offline mode", "localentrynotfounderror", "outgoing traffic has been disabled"),
     "Safe mode is on, so Lemur can't download this base model. Turn Safe mode off once to download it, or pick a base model you've used before."),
    (("malloc", "out of memory", "outofmemory", "insufficient memory", "metal::"),
     "Your Mac ran out of memory. Try a smaller base model, the Quick length, or quit other apps (especially browsers) and try again."),
    (("connectionerror", "max retries", "name resolution", "failed to resolve", "couldn't connect", "timed out"),
     "Couldn't download the base model. Check your internet connection and try again."),
    (("could not connect to ollama", "is ollama running", "connection refused"),
     "Ollama isn't running. Open the Ollama app, then train again."),
    (("no space left",), "Your disk is full. Free up some space and try again."),
]


def _friendly_failure(job, code) -> str:
    recent = " ".join(list(job["log"])[-40:]).lower()
    for needles, hint in HINTS:
        if any(n in recent for n in needles):
            return hint
    return f"This step failed (exit code {code}). Open 'Show details (log)' to see what went wrong."


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


async def _unload_ollama(job):
    """Ask Ollama to unload every model it's holding in memory."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            loaded = (await client.get("http://localhost:11434/api/ps")).json().get("models", [])
            for m in loaded:
                await client.post("http://localhost:11434/api/generate", json={"model": m["name"], "keep_alive": 0})
                job["log"].append(f"Unloaded {m['name']} from memory.")
            if not loaded:
                job["log"].append("No models were loaded. Memory is free.")
    except httpx.HTTPError:
        job["log"].append("Ollama isn't running, so there's nothing to unload.")


def prepare_data(examples: list[dict], data_dir: Path) -> int:
    """Write train.jsonl and valid.jsonl in the chat format the trainer understands. Returns the batch size."""
    data_dir.mkdir(parents=True, exist_ok=True)
    rows = [{"messages": [{"role": "user", "content": e["prompt"]}, {"role": "assistant", "content": e["response"]}]}
            for e in examples]
    random.Random(42).shuffle(rows)
    batch = 2 if len(rows) >= 4 else 1
    # Hold back about 10% to check the model on examples it didn't train on ("validation").
    n_valid = max(batch, round(len(rows) * 0.1))
    if len(rows) - n_valid < batch * 2:
        # Too few examples to hold some back: validate on a few training examples instead.
        train, valid = rows, rows[:n_valid]
    else:
        train, valid = rows[n_valid:], rows[:n_valid]
    for name, part in (("train.jsonl", train), ("valid.jsonl", valid)):
        with open(data_dir / name, "w") as f:
            for r in part:
                f.write(json.dumps(r) + "\n")
    return batch


async def run_job(job: dict):
    version_id = job["version_id"]
    base = next(b for b in BASE_MODELS if b["id"] == job["base_model"])
    work = TRAIN_DIR / f"v{job['number']}"
    data_dir, adapter_dir, fused_dir = work / "data", work / "adapters", work / "fused"
    try:
        # 1. Prepare
        job["step"] = 0
        batch = prepare_data(training_examples(), data_dir)  # approved, non-test examples only
        job["log"].append(f"Wrote {job['examples']} examples to {data_dir}")

        # 2. Free memory
        job["step"] = 1
        await _unload_ollama(job)

        # 3. Train
        job["step"] = 2
        HF_HOME.mkdir(parents=True, exist_ok=True)
        job["log"].append(f"Base model: {base['mlx'] if trainer_kind() == 'mlx' else base['hf']} (~{base['download_gb']} GB download the first time)")
        await _run(job, lora_command(base, data_dir, adapter_dir, job["iters"], batch), work)

        # 4. Merge
        job["step"] = 3
        await _run(job, fuse_command(base, adapter_dir, fused_dir), work)

        # 5. Import into Ollama
        job["step"] = 4
        modelfile = work / "Modelfile"
        # "./fused" (relative) instead of the full path: your folder names contain spaces,
        # which the Modelfile format can misread. The import runs from inside `work`, so it finds it.
        modelfile.write_text(
            "FROM ./fused\n"
            f'TEMPLATE """{QWEN_TEMPLATE}"""\n'
            'PARAMETER stop "<|im_end|>"\n'
            'PARAMETER stop "<|im_start|>"\n'
        )
        try:
            await _run(job, ollama_create_command(job["name"], modelfile, quantize=True), work)
        except JobError:
            job["log"].append("Shrinking (quantizing) didn't work for this model. Trying again at full size…")
            await _run(job, ollama_create_command(job["name"], modelfile, quantize=False), work)

        # 6. Clean up
        job["step"] = 5
        shutil.rmtree(fused_dir, ignore_errors=True)
        job["log"].append("Deleted the temporary merged copy. Kept the small LoRA add-on in " + str(adapter_dir))

        database.update_version(version_id, status="ready", train_loss=job.get("train_loss"),
                                val_loss=job.get("val_loss"), finished_at=time.time())

        # 7. Test it on your test examples (if you marked any), so you can compare versions.
        job["step"] = 6
        result = await evaluate_version(database.get_version(version_id), job["log"])
        if result["status"] == "done":
            job["log"].append(f"Test score: {result['score']}% similar to your test answers (compare it with your other versions).")
        elif result["status"] == "skipped":
            job["log"].append("No test examples, so no automatic test. Mark a few examples as Test to get a score next time.")
        else:
            job["log"].append(f"The automatic test didn't finish: {result.get('error')}")
        job["status"] = "done"
        job["log"].append(f"Done! Pick {job['name']} in the model menu (or click Use) to try it.")
    except asyncio.CancelledError:
        if job.get("proc"):
            _kill(job["proc"])
        shutil.rmtree(fused_dir, ignore_errors=True)
        database.update_version(version_id, status="cancelled", finished_at=time.time())
        job["status"] = "cancelled"
        job["log"].append("Training was cancelled.")
    except Exception as e:  # JobError, or anything unexpected
        shutil.rmtree(fused_dir, ignore_errors=True)
        msg = str(e) if isinstance(e, JobError) else f"Unexpected error: {e}"
        database.update_version(version_id, status="failed", error=msg, finished_at=time.time())
        job["status"] = "failed"
        job["error"] = msg
        job["log"].append(msg)
    finally:
        # The trainer needs your examples as plain-text files while it runs. Remove them
        # afterwards, so the only lasting copy is the encrypted one in the database.
        shutil.rmtree(data_dir, ignore_errors=True)
        job["finished_at"] = time.time()
        job.pop("task", None)


def start(base_model: str, preset: str) -> dict:
    global JOB
    if JOB and JOB["status"] == "running":
        raise JobError("A training run is already going.")
    if not trainer_installed():
        raise JobError(status()["install_hint"])
    if not ollama_cli():
        raise JobError("Training needs the Ollama app installed (it turns the result into a model you can chat with). Install it from ollama.com/download.")
    if base_model not in {b["id"] for b in BASE_MODELS}:
        raise JobError("Unknown base model.")
    if preset not in PRESETS:
        raise JobError("Unknown training length.")
    examples = training_examples()
    waiting = sum(1 for e in database.list_examples() if not e.get("approved"))
    if len(examples) < MIN_EXAMPLES:
        raise JobError(
            f"Training needs at least {MIN_EXAMPLES} approved training examples (you have {len(examples)})."
            + (f" {waiting} example(s) still need your review: approve them on the left." if waiting else " 50 or more works much better.")
        )

    number = database.next_version_number()
    name = f"{MODEL_FAMILY}:v{number}"
    iters = PRESETS[preset]["iters"]
    version = database.add_version(number, name, base_model, len(examples), iters)
    job = {
        "version_id": version["id"], "number": number, "name": name, "base_model": base_model,
        "examples": len(examples), "iters": iters, "status": "running", "step": 0, "iter": 0,
        "train_loss": None, "val_loss": None, "loss_history": [], "error": None,
        "started_at": time.time(), "finished_at": None, "log": deque(maxlen=2000), "proc": None,
    }
    job["task"] = asyncio.create_task(run_job(job))
    JOB = job  # only remember it once it has really started
    return public(JOB)


def cancel():
    if JOB and JOB.get("task"):
        if JOB.get("proc"):
            _kill(JOB["proc"])
        JOB["task"].cancel()


async def remove_from_ollama(name: str) -> str:
    cli = ollama_cli()
    if not cli:
        return "Ollama isn't installed, so there was nothing to remove there."
    proc = await asyncio.create_subprocess_exec(cli, "rm", name, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await proc.communicate()
    return out.decode(errors="replace").strip()
