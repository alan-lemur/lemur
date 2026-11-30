"""
WHAT THIS FILE DOES:
The FALLBACK trainer, used only on computers that are NOT Apple Silicon Macs
(on your M5 Mac the app uses MLX instead, see jobs.py).

It does the same two jobs as MLX, using Hugging Face's libraries:
    python train_peft.py train --model Qwen/... --data DIR --adapter-path DIR --iters 300 --batch-size 2
    python train_peft.py fuse  --model Qwen/... --adapter-path DIR --save-path DIR

"PEFT" = Parameter-Efficient Fine-Tuning, Hugging Face's library for LoRA.
Needs:  pip install torch transformers peft
It prints "Iter N: Train loss X" lines so the Train page can show progress.

NOTE: this path was written for completeness but couldn't be tested on the Mac it was
built on (that Mac uses MLX). Expect to need small fixes on another machine.
"""

import argparse
import json
import random
from pathlib import Path


def load_rows(path: Path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def encode(tokenizer, row, max_len=2048):
    """Turn one chat example into token ids. Labels are -100 (ignored) for the prompt,
    so the model only learns to produce the response."""
    msgs = row["messages"]
    prompt_ids = tokenizer.apply_chat_template(msgs[:-1], add_generation_prompt=True, tokenize=True)
    full_ids = tokenizer.apply_chat_template(msgs, tokenize=True)
    labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]
    return full_ids[:max_len], labels[:max_len]


def train(args):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading {args.model} on {device}…", flush=True)
    # SAFETY: only load weights in the .safetensors format (plain numbers, can't run code),
    # and never run Python code that comes with a downloaded model (trust_remote_code=False).
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, torch_dtype=torch.bfloat16 if device == "cuda" else torch.float32,
        trust_remote_code=False, use_safetensors=True,
    )
    model.to(device)
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0.05, task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    ))
    model.print_trainable_parameters()

    rows = load_rows(Path(args.data) / "train.jsonl")
    data = [encode(tokenizer, r) for r in rows]
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-5)
    pad = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    rng = random.Random(42)
    model.train()

    for it in range(1, args.iters + 1):
        batch = rng.sample(data, min(args.batch_size, len(data)))
        width = max(len(ids) for ids, _ in batch)
        ids = torch.tensor([x + [pad] * (width - len(x)) for x, _ in batch], device=device)
        labels = torch.tensor([y + [-100] * (width - len(y)) for _, y in batch], device=device)
        mask = torch.tensor([[1] * len(x) + [0] * (width - len(x)) for x, _ in batch], device=device)
        loss = model(input_ids=ids, attention_mask=mask, labels=labels).loss
        loss.backward()
        optimizer.step()
        optimizer.zero_grad()
        if it % max(1, args.iters // 20) == 0 or it == 1:
            print(f"Iter {it}: Train loss {loss.item():.3f}", flush=True)

    Path(args.adapter_path).mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.adapter_path)
    print(f"Saved the LoRA add-on to {args.adapter_path}", flush=True)


def fuse(args):
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    print("Merging the LoRA add-on into the base model…", flush=True)
    base = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=torch.float16, trust_remote_code=False, use_safetensors=True)
    merged = PeftModel.from_pretrained(base, args.adapter_path).merge_and_unload()
    merged.save_pretrained(args.save_path, safe_serialization=True)
    AutoTokenizer.from_pretrained(args.model, trust_remote_code=False).save_pretrained(args.save_path)
    print(f"Saved the merged model to {args.save_path}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LoRA fine-tuning with Hugging Face PEFT")
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("train")
    t.add_argument("--model", required=True)
    t.add_argument("--data", required=True)
    t.add_argument("--adapter-path", required=True)
    t.add_argument("--iters", type=int, default=300)
    t.add_argument("--batch-size", type=int, default=2)
    f = sub.add_parser("fuse")
    f.add_argument("--model", required=True)
    f.add_argument("--adapter-path", required=True)
    f.add_argument("--save-path", required=True)
    a = parser.parse_args()
    train(a) if a.command == "train" else fuse(a)
