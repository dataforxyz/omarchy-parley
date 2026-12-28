"""No key material in argv, exceptions, configuration or status results."""
import asyncio
import re

_TIMEOUT = 4


async def _run(action: str, provider: str, secret: bytes = b"") -> tuple[str, str | None]:
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", provider):
        raise ValueError("invalid provider")
    command = ["secret-tool", action]
    if action == "store":
        command += ["--label", f"Parley ({provider})"]
    command += ["service", "parley", "account", provider]
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        try:
            async with asyncio.timeout(_TIMEOUT):
                out, err = await process.communicate(secret)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            if process.returncode == 1 and not err and action in ("lookup", "clear"):
                return "missing", None
            return "unavailable", None
        if action == "lookup":
            key = out.decode("utf-8").strip()
            return ("set", key) if key else ("missing", None)
        return ("set" if action == "store" else "missing"), None
    except (OSError, TimeoutError, UnicodeError):
        return "unavailable", None


async def lookup(provider: str):
    return await _run("lookup", provider)


async def change(provider: str, secret: bytes | None):
    if secret is not None and not secret.strip():
        raise ValueError("empty key")
    action = "clear" if secret is None else "store"
    status, _ = await _run(action, provider, (secret or b"").strip())
    return status
