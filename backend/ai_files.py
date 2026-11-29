"""
WHAT THIS FILE DOES:
Finds files the AI wrote in its reply, so they can be saved to the Context panel.

We ask the AI (in its instructions) to label code blocks with a file name, like:

    ```python hello.py
    print("hi")
    ```

But small local models don't always follow instructions exactly, so we also
accept a few other common ways of naming a file:

    ```python:hello.py                    (colon form)
    ```python path=hello.py               (key=value form)
    **hello.py**  (or `hello.py`, ### hello.py, File: hello.py) on the line just above the block
    # file: hello.py                      (a comment on the first line inside the block)

Code blocks with no file name are just examples and are NOT saved.
"""

import re

# Matches a whole fenced code block: ```info\n body ```
CODE_BLOCK = re.compile(r"^```([^\n`]*)\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)

# Something that looks like a file name: letters/digits/._-/ plus an extension, e.g. "src/app.py"
FILENAME = r"[\w][\w.\-/]*\.[A-Za-z0-9]{1,8}"

# A line ABOVE the block that's just a file name, possibly decorated: **app.py**, `app.py`:, ### app.py, File: app.py
NAME_LINE = re.compile(rf"^[\s#>*_`]*(?:file(?:name)?\s*:\s*)?[*_`]*({FILENAME})[*_`]*\s*:?\s*$", re.IGNORECASE)

# A comment on the FIRST line inside the block: "# file: app.py", "// filename: app.js", "<!-- file: a.html -->"
NAME_COMMENT = re.compile(rf"^\s*(?:#|//|--|<!--|/\*)\s*(?:file|filename|path)\s*:\s*({FILENAME})\s*(?:-->|\*/)?\s*$", re.IGNORECASE)


def _name_from_info(info: str) -> str | None:
    """Look for a file name in the text right after the opening ``` (the "info string")."""
    for token in info.split():
        token = token.strip()
        # key=value form: path=hello.py / file=hello.py / filename=hello.py / title="hello.py"
        m = re.match(r'^(?:path|file|filename|title)=["\']?(.+?)["\']?$', token, re.IGNORECASE)
        if m and re.fullmatch(FILENAME, m.group(1)):
            return m.group(1)
        # colon form: python:hello.py
        if ":" in token:
            token = token.split(":", 1)[1]
        if re.fullmatch(FILENAME, token):
            return token
    return None


def extract_files(reply: str) -> list[tuple[str, str]]:
    """Return a list of (file name, file content) pairs found in the AI's reply."""
    found = {}
    for m in CODE_BLOCK.finditer(reply):
        info, body = m.group(1), m.group(2)
        name = _name_from_info(info)

        # Try the first line inside the block (and remove it, since it's just a label).
        if not name:
            first, _, rest = body.partition("\n")
            c = NAME_COMMENT.match(first)
            if c:
                name, body = c.group(1), rest

        # Try the last non-empty line above the block.
        if not name:
            before = reply[: m.start()].rstrip("\n").split("\n")
            prev = before[-1] if before else ""
            n = NAME_LINE.match(prev)
            if n:
                name = n.group(1)

        if name:
            # If the same file appears twice, the later (newer) version wins.
            found[name.lstrip("./")] = body.rstrip("\n") + "\n"
    return list(found.items())
