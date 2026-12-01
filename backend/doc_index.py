"""
WHAT THIS FILE DOES:
Lets the AI use documents that are far too big for it to read at once (PDFs up
to 250 MB). This is called RAG, "retrieval-augmented generation":

  1. READ (once, in the background, right after you upload):
     pull the text out of every page, then cut it into overlapping pieces
     ("chunks") of about 1,500 characters, remembering each one's page number.
  2. UNDERSTAND (once): ask a small local "embedding" model (nomic-embed-text,
     through Ollama) to turn each chunk into a list of 768 numbers that captures
     its MEANING. Chunks about similar things get similar numbers.
  3. SEARCH (every message): score every chunk against your question two ways,
       - by meaning  (how close its numbers are to your question's numbers)
       - by keywords (BM25, the classic search-engine formula: rare words that
         appear in both count the most)
     and blend the two rankings. The best chunks, in page order, are what the AI
     reads, so it can answer and cite "[source: file.pdf, p. 12]".

If the embedding model isn't installed, search falls back to keywords only.

Everything stays on your Mac. Chunk text and their numbers are stored ENCRYPTED in
the database (tables doc_index and doc_chunks), like the rest of your data.
Photos and scanned PDFs (pictures of pages, no text layer) are read with the
Mac's Live Text engine first (ocr.py), then go through the same steps.
"""

import asyncio
import io
import math
import re
import time
from collections import Counter

import httpx
import numpy as np

import activity
import database
import encryption
import ocr

OLLAMA_URL = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"
CHUNK_CHARS = 1500       # about 375 tokens per piece
OVERLAP_CHARS = 200      # pieces overlap a little, so a sentence cut in half still appears whole once
EMBED_BATCH = 32         # chunks sent to the embedding model at a time
MAX_PDF_BYTES = 250 * 1024 * 1024
INDEX_TEXT_OVER_BYTES = 50_000  # plain-text files bigger than this get indexed too

_queue: asyncio.Queue | None = None
_cache: dict[str, dict] = {}  # file id -> chunks ready for searching (kept in memory while Lemur runs)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

def ensure_tables():
    with database.get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS doc_index (
                file_id     TEXT PRIMARY KEY,   -- a chat file or a project file
                status      TEXT NOT NULL,      -- queued / reading / understanding / ready / scanned / failed
                progress    REAL NOT NULL DEFAULT 0,  -- 0..1
                pages       INTEGER,
                chunks      INTEGER,
                chars       INTEGER,            -- total text length
                semantic    INTEGER NOT NULL DEFAULT 0,  -- 1 = has meaning-numbers (embeddings)
                error       TEXT,
                updated_at  REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS doc_chunks (
                file_id    TEXT NOT NULL,
                seq        INTEGER NOT NULL,    -- 0, 1, 2 ... in document order
                page       INTEGER,             -- page number (PDFs), else NULL
                text       TEXT NOT NULL,       -- encrypted
                embedding  BLOB,                -- encrypted float16 numbers, or NULL
                PRIMARY KEY (file_id, seq)
            );
            """
        )
        # v0.4.2: remember which documents were read from pictures (photos, scanned PDFs).
        cols = {r[1] for r in conn.execute("PRAGMA table_info(doc_index)")}
        if "ocr" not in cols:
            conn.execute("ALTER TABLE doc_index ADD COLUMN ocr INTEGER NOT NULL DEFAULT 0")


def _set(file_id, **fields):
    fields["updated_at"] = time.time()
    with database.get_connection() as conn:
        exists = conn.execute("SELECT 1 FROM doc_index WHERE file_id = ?", (file_id,)).fetchone()
        if exists:
            conn.execute(f"UPDATE doc_index SET {', '.join(f'{k} = ?' for k in fields)} WHERE file_id = ?",
                         (*fields.values(), file_id))
        else:
            fields.setdefault("status", "queued")
            conn.execute(f"INSERT INTO doc_index (file_id, {', '.join(fields)}) VALUES (?, {', '.join('?' * len(fields))})",
                         (file_id, *fields.values()))


def status(file_id) -> dict | None:
    with database.get_connection() as conn:
        row = conn.execute("SELECT * FROM doc_index WHERE file_id = ?", (file_id,)).fetchone()
    return dict(row) if row else None


def attach(files: list[dict]) -> list[dict]:
    """Add each file's indexing status (or None) as file["index"], for the Context panel."""
    if not files:
        return files
    ids = [f["id"] for f in files]
    with database.get_connection() as conn:
        rows = conn.execute(f"SELECT * FROM doc_index WHERE file_id IN ({','.join('?' * len(ids))})", ids).fetchall()
    by_id = {r["file_id"]: dict(r) for r in rows}
    for f in files:
        idx = by_id.get(f["id"])
        f["index"] = idx and {k: idx.get(k) for k in ("status", "progress", "pages", "chunks", "chars", "semantic", "error", "ocr")}
    return files


def should_index(file: dict) -> bool:
    if file.get("source") == "input":
        return False  # passed in by an Assembly Line box: already sized to be read whole
    if ocr.is_image(file.get("mime")):
        return ocr.available()  # photos: their text is read with Live Text
    return file.get("mime") == "application/pdf" or (
        (file.get("mime") or "").startswith("text/") and file.get("size", 0) > INDEX_TEXT_OVER_BYTES
    )


def forget(file_id):
    _cache.pop(file_id, None)
    with database.get_connection() as conn:
        conn.execute("DELETE FROM doc_chunks WHERE file_id = ?", (file_id,))
        conn.execute("DELETE FROM doc_index WHERE file_id = ?", (file_id,))


def cleanup_orphans():
    """Remove indexes of files that no longer exist (e.g. their chat or project was deleted)."""
    with database.get_connection() as conn:
        alive = "SELECT id FROM files UNION SELECT id FROM project_files"
        gone = [r["file_id"] for r in conn.execute(f"SELECT file_id FROM doc_index WHERE file_id NOT IN ({alive})")]
        conn.execute(f"DELETE FROM doc_chunks WHERE file_id NOT IN ({alive})")
        conn.execute(f"DELETE FROM doc_index WHERE file_id NOT IN ({alive})")
    for fid in gone:
        _cache.pop(fid, None)


# ---------------------------------------------------------------------------
# The background worker: one document at a time
# ---------------------------------------------------------------------------

def enqueue(file: dict):
    """Ask for a file to be read and indexed in the background."""
    _set(file["id"], status="queued", progress=0, error=None)
    if _queue is not None:
        _queue.put_nowait(file)


async def worker():
    """Started with the server. Indexes queued files one by one, forever."""
    global _queue
    _queue = asyncio.Queue()
    ensure_tables()
    cleanup_orphans()
    # Anything left unfinished last time (Lemur quit mid-way), plus PDFs uploaded before
    # v0.4 that were never indexed, goes back in the queue.
    with database.get_connection() as conn:
        pending = {r["file_id"] for r in conn.execute("SELECT file_id FROM doc_index WHERE status NOT IN ('ready', 'scanned', 'failed')")}
        all_files = [dict(r) | {"_table": "files"} for r in conn.execute("SELECT * FROM files")] + \
                    [dict(r) | {"_table": "project_files"} for r in conn.execute("SELECT * FROM project_files")]
        known = {r["file_id"] for r in conn.execute("SELECT file_id FROM doc_index")}
    for f in all_files:
        if f["id"] in pending or (f["id"] not in known and should_index(f)):
            enqueue(f)
    while True:
        file = await _queue.get()
        try:
            await _index(file)
        except Exception as e:  # never let one bad file stop the worker
            _set(file["id"], status="failed", error=str(e)[:300])
            activity.log("data", "Document indexing failed", f"{file.get('name')}: {e}", "error")


async def _index(file: dict):
    import file_store  # (here to avoid a circular import)

    # The file may have been deleted while it waited in the queue.
    if not (database.get_file(file["id"]) or database.get_project_file(file["id"])):
        return
    started = time.time()
    _set(file["id"], status="reading", progress=0, error=None)
    data = file_store.read_bytes(file)

    # 1. READ: text per page (in a helper thread, so Lemur stays responsive).
    used_ocr = 0
    if ocr.is_image(file.get("mime")):
        # A photo or screenshot: read its text with Live Text.
        pages = [(1, await asyncio.to_thread(ocr.image_text, data))]
        used_ocr = 1
    elif file.get("mime") == "application/pdf":
        pages = await asyncio.to_thread(_pdf_pages, file["id"], data)
    else:
        pages = [(None, data.decode("utf-8", errors="replace"))]
    page_count = len(pages) if file.get("mime") == "application/pdf" else None
    chars = sum(len(t) for _, t in pages)
    if page_count and chars < 30 * page_count and ocr.available():
        # Almost no text inside: it's probably scanned pictures of pages. Read them with Live Text.
        _set(file["id"], status="reading", progress=0, pages=page_count, ocr=1)

        def progress(n, total):
            if n % 5 == 0 or n == total:
                _set(file["id"], progress=0.5 * n / total)

        pages = await asyncio.to_thread(ocr.pdf_pages_text, data, progress)
        used_ocr = 1
        chars = sum(len(t) for _, t in pages)
    del data
    if used_ocr and chars < 3:
        _set(file["id"], status="scanned", progress=1, pages=page_count, chunks=0, chars=chars, ocr=1,
             error="Lemur couldn't find any text in this picture." if not page_count
             else "Lemur couldn't find readable text on these pages, even with Live Text.")
        return
    if page_count and chars < 30 * page_count:
        _set(file["id"], status="scanned", progress=1, pages=page_count, chunks=0, chars=chars,
             error="This PDF has almost no text layer (it's probably scanned pictures of pages), so Lemur can't read it.")
        return

    chunks = _chunk(pages)
    _set(file["id"], status="understanding", progress=0.5, pages=page_count, chunks=len(chunks), chars=chars, ocr=used_ocr)

    # 2. UNDERSTAND: meaning-numbers for every chunk (skipped if the model isn't installed).
    vectors: list | None = []
    for i in range(0, len(chunks), EMBED_BATCH):
        batch = [f"search_document: {t}" for _, t in chunks[i:i + EMBED_BATCH]]
        got = await _embed(batch)
        if got is None:
            vectors = None
            break
        vectors.extend(got)
        _set(file["id"], progress=0.5 + 0.5 * min(1, (i + EMBED_BATCH) / len(chunks)))

    # 3. SAVE (encrypted), replacing any older index of this file.
    with database.get_connection() as conn:
        conn.execute("DELETE FROM doc_chunks WHERE file_id = ?", (file["id"],))
        conn.executemany(
            "INSERT INTO doc_chunks (file_id, seq, page, text, embedding) VALUES (?, ?, ?, ?, ?)",
            [(file["id"], seq, page, encryption.enc(text),
              encryption.enc_bytes(np.asarray(vectors[seq], dtype=np.float16).tobytes()) if vectors else None)
             for seq, (page, text) in enumerate(chunks)],
        )
    _cache.pop(file["id"], None)
    _set(file["id"], status="ready", progress=1, semantic=1 if vectors else 0)
    activity.log("data", "Document indexed", f"{file.get('name')}: {page_count or 1} page(s), {len(chunks)} pieces, "
                 f"{'meaning + keyword' if vectors else 'keyword-only'} search, {time.time() - started:.0f}s")


def _pdf_pages(file_id: str | None, data: bytes) -> list[tuple[int, str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    total = len(reader.pages)
    pages = []
    for n, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""  # one broken page shouldn't stop the rest
        pages.append((n, re.sub(r"[ \t]+", " ", text).strip()))
        if file_id and (n % 25 == 0 or n == total):
            _set(file_id, progress=0.5 * n / total, pages=total)
    return pages


def _chunk(pages: list[tuple[int | None, str]]) -> list[tuple[int | None, str]]:
    """Cut each page's text into ~1,500-character pieces that overlap by ~200,
    preferring to cut at a paragraph or sentence end. Each piece keeps its page number."""
    out = []
    for page, text in pages:
        start = 0
        while start < len(text):
            end = min(len(text), start + CHUNK_CHARS)
            if end < len(text):
                window = text[start + CHUNK_CHARS // 2:end]
                cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("\n"))
                if cut > 0:
                    end = start + CHUNK_CHARS // 2 + cut + 1
            piece = text[start:end].strip()
            if len(piece) > 40:
                out.append((page, piece))
            if end >= len(text):
                break
            start = max(end - OVERLAP_CHARS, start + 1)
    return out


async def _embed(texts: list[str]) -> list[list[float]] | None:
    """Meaning-numbers for some texts, or None if the embedding model isn't available."""
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(f"{OLLAMA_URL}/api/embed", json={"model": EMBED_MODEL, "input": texts})
        if r.status_code != 200:
            return None
        return r.json().get("embeddings")
    except httpx.HTTPError:
        return None


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

_WORD = re.compile(r"\w+")


def _load(file_id: str) -> dict | None:
    """Decrypt a file's chunks once and keep them ready in memory."""
    if file_id in _cache:
        return _cache[file_id]
    with database.get_connection() as conn:
        rows = conn.execute("SELECT seq, page, text, embedding FROM doc_chunks WHERE file_id = ? ORDER BY seq", (file_id,)).fetchall()
    if not rows:
        return None
    texts = [r["text"] for r in rows]
    vecs = None
    if all(r["embedding"] for r in rows):
        vecs = np.stack([np.frombuffer(encryption.dec_bytes(r["embedding"]), dtype=np.float16) for r in rows]).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    words = [Counter(w.lower() for w in _WORD.findall(t)) for t in texts]
    lens = [sum(c.values()) for c in words]
    entry = {"pages": [r["page"] for r in rows], "texts": texts, "vecs": vecs, "words": words,
             "lens": lens, "avg_len": max(1, sum(lens) / len(lens))}
    _cache[file_id] = entry
    return entry


def _bm25(entry: dict, query_words: list[str]) -> np.ndarray:
    """The classic keyword relevance score for every chunk (k1=1.5, b=0.75)."""
    n = len(entry["words"])
    scores = np.zeros(n)
    for w in set(query_words):
        df = sum(1 for c in entry["words"] if w in c)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for i, c in enumerate(entry["words"]):
            tf = c.get(w)
            if tf:
                scores[i] += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * entry["lens"][i] / entry["avg_len"]))
    return scores


async def search(file_id: str, query: str, max_chars: int) -> tuple[list[dict], str]:
    """The most relevant chunks of one file for a question, up to max_chars of text,
    returned in document order. Also returns how it searched ("meaning + keyword" or "keyword")."""
    entry = _load(file_id)
    if not entry:
        return [], "none"
    n = len(entry["texts"])
    keyword = _bm25(entry, [w.lower() for w in _WORD.findall(query)])
    ranks = [np.argsort(-keyword)]
    how = "keyword"
    if entry["vecs"] is not None:
        q = await _embed([f"search_query: {query}"])
        if q:
            qv = np.asarray(q[0], dtype=np.float32)
            qv /= np.linalg.norm(qv) + 1e-9
            ranks.append(np.argsort(-(entry["vecs"] @ qv)))
            how = "meaning + keyword"
    # Blend the rankings ("reciprocal rank fusion"): a chunk near the top of EITHER list scores well.
    fused = np.zeros(n)
    for order in ranks:
        fused[order] += 1 / (60 + np.arange(1, n + 1))
    picked, used = [], 0
    for i in np.argsort(-fused):
        text = entry["texts"][i]
        if used + len(text) > max_chars:
            if picked:
                break
            text = text[:max_chars]
        picked.append({"seq": int(i), "page": entry["pages"][i], "text": text})
        used += len(text)
    picked.sort(key=lambda c: c["seq"])
    return picked, how
