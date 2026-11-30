"""
WHAT THIS FILE DOES:
The NETWORK ALLOWLIST for Code Builder commands (yours and the AI's).

Commands run inside the macOS sandbox, which now BLOCKS every direct internet
connection. The only way out is through this small "gatekeeper" (a proxy) that
Lemur runs on your Mac (127.0.0.1, so only this computer can use it). Tools like
pip, npm, git, uv, and curl automatically send their traffic through it, because
Lemur sets the standard HTTPS_PROXY setting for every command.

For each connection the gatekeeper checks the website's name:
  - on your allowlist (Settings → Command safety)  -> let through
  - anything else                                     -> refused, and noted in the Activity log
Only secure HTTPS connections are allowed (plain http:// is refused).

A tool that ignores the proxy setting simply can't connect, because the sandbox
blocks direct connections. That makes the allowlist a real lock, not a request.

Network modes (Settings):
  allowlist  (default) only the sites on the list
  off        nothing at all (local only)
  open       no restrictions (the old behavior)
"""

import asyncio

import activity
import database

DEFAULT_ALLOWLIST = [
    "pypi.org", "files.pythonhosted.org",           # Python packages (pip, uv)
    "registry.npmjs.org", "registry.yarnpkg.com",   # JavaScript packages (npm, yarn)
    "github.com", "codeload.github.com", "objects.githubusercontent.com", "raw.githubusercontent.com",
]
MODES = ("allowlist", "off", "open")

STATE = {"port": None, "server": None}


def mode() -> str:
    m = database.get_setting("cmd_network_mode") or "allowlist"
    return m if m in MODES else "allowlist"


def allowlist() -> list[str]:
    raw = database.get_setting("cmd_network_allowlist")
    if raw is None:
        return list(DEFAULT_ALLOWLIST)
    return [h for h in (x.strip().lower() for x in raw.splitlines()) if h]


def allowed(host: str) -> bool:
    if mode() != "allowlist":
        return False
    host = host.lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in allowlist())  # sub-sites count too


async def _pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


async def _handle(client_r, client_w):
    try:
        head = await asyncio.wait_for(client_r.readuntil(b"\r\n\r\n"), 15)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError):
        client_w.close()
        return
    first = head.split(b"\r\n", 1)[0].decode("latin-1")
    parts = first.split()
    method, target = (parts + ["", ""])[:2]

    def refuse(code: str, why: str, host: str):
        activity.log("safety", "Blocked network request", f"{host}: {why}", "blocked")
        client_w.write(f"HTTP/1.1 {code}\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\nLemur blocked this: {why}\r\n".encode())
        client_w.close()

    if method.upper() != "CONNECT":
        # Plain http:// (not encrypted). Refused: only HTTPS is allowed.
        return refuse("403 Forbidden", "only secure https:// connections are allowed", target[:120])
    host, _, port = target.rpartition(":")
    host = host.strip("[]")
    if port not in ("443",):
        return refuse("403 Forbidden", f"port {port} isn't allowed (only 443, the HTTPS port)", target)
    if not allowed(host):
        reason = "network access is OFF for commands" if mode() == "off" else "not on your allowlist (Settings → Command safety)"
        return refuse("403 Forbidden", reason, host)
    try:
        up_r, up_w = await asyncio.wait_for(asyncio.open_connection(host, 443), 20)
    except (OSError, asyncio.TimeoutError) as e:
        client_w.write(f"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\nCouldn't reach {host}: {e}\r\n".encode())
        client_w.close()
        return
    client_w.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await client_w.drain()
    # From here the data is encrypted end-to-end between the tool and the website;
    # the gatekeeper only passes it along (it can't read it, and doesn't try to).
    await asyncio.gather(_pipe(client_r, up_w), _pipe(up_r, client_w))


async def start():
    """Start the gatekeeper on a free port of 127.0.0.1 (this Mac only)."""
    if STATE["server"]:
        return
    server = await asyncio.start_server(_handle, "127.0.0.1", 0)
    STATE["server"], STATE["port"] = server, server.sockets[0].getsockname()[1]


def env_for_commands() -> dict:
    """Settings handed to every command so its internet traffic goes through the gatekeeper."""
    if mode() == "open" or not STATE["port"]:
        return {}
    url = f"http://127.0.0.1:{STATE['port']}"
    env = {}
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
              "npm_config_https_proxy", "npm_config_proxy"):
        env[k] = url
    env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
    return env
