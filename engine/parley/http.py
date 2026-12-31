"""Bounded HTTP/1.1 for the cloud engines and the WebSocket upgrade."""
import asyncio
import ipaddress
import json
import math
import os
import random
import re
import secrets
import ssl
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from .engines.base import EngineError


def endpoint(provider, path, *, websocket=False):
    """Only allow test overrides on numeric loopback addresses, without DNS."""
    host = {"openai": "api.openai.com", "google": "generativelanguage.googleapis.com"}[provider]
    secure = True
    override = os.getenv(f"PARLEY_{provider.upper()}_BASE")
    if override:
        try:
            url = urlsplit(override)
            address = "127.0.0.1" if url.hostname == "localhost" else url.hostname
            if (url.scheme not in ("http", "https", "ws", "wss") or url.username is not None
                    or url.query or url.fragment or url.path.rstrip("/") not in ("", "/v1")
                    or not address or "%" in address or not ipaddress.ip_address(address).is_loopback):
                raise ValueError
            host = f"[{address}]" if ":" in address else address
            if url.port is not None:
                host += f":{url.port}"
            secure = url.scheme in ("https", "wss")
        except ValueError:
            raise EngineError("engine-refused", "Invalid loopback API base", fatal=True) from None
    scheme = "ws" if websocket else "http"
    return f"{scheme}{'s' if secure else ''}://{host}{path}"


def credentials(config):
    key = (config.key or "").strip()
    if not key:
        raise EngineError("no-key", fatal=True)
    if not re.fullmatch(r"[!-~]+", key):
        raise EngineError("bad-key", fatal=True)
    return key


class AccessDenied(EngineError):
    """The provider identified a permissions problem with this operation."""


def api_error(status, body, *, phrase=False):
    """Classify locally. Never expose a provider's text, even in tracebacks."""
    if isinstance(body, dict) and isinstance(body.get("code"), int):
        status = body["code"]
    if isinstance(body, bytes):
        body = body.decode(errors="replace")
    message = str(body).lower()
    if status in (401, 403) and any(s in message for s in (
            "missing scopes", "insufficient_scope", "insufficient permissions")):
        return AccessDenied("engine-refused", fatal=True)
    if status == 401 or any(s in message for s in (
            "invalid_api_key", "api_key_invalid", "unauthenticated", "api key not valid",
            "invalid api key", "incorrect api key", "authentication_error")):
        return EngineError("bad-key", fatal=True)
    if "rate_limit" in message or (status == 429 and "per minute" in message):
        return EngineError("rate-limited")
    if status == 402 or any(s in message for s in (
            "insufficient_quota", "quota_exceeded", "billing_hard_limit", "billing not enabled",
            "exceeded your current quota", "payment_required", "credit balance", "out of credits")):
        return EngineError("no-credit", fatal=True)
    if status == 429 or any(s in message for s in (
            "rate limit", "resource_exhausted", "too many requests", "too_many_requests")):
        return EngineError("rate-limited")
    if "language" in message and any(s in message for s in ("invalid", "unsupported", "not supported")):
        return EngineError("unsupported-language", fatal=True)
    if status in (408, 409) or status >= 500 or any(s in message for s in (
            "server_error", "session_expired", "timeout", "aborted", "unavailable", "inactivity")):
        return EngineError("network")
    # A single corrupt or too-short recording should not stop later phrases.
    if phrase and status in (400, 413, 422) and "model_not_found" not in message:
        return EngineError("engine-refused", "Request rejected")
    return EngineError("engine-refused", fatal=True)


async def dial(url):
    secure = url.scheme in ("https", "wss")
    return await asyncio.open_connection(
        url.hostname, url.port or (443 if secure else 80),
        ssl=ssl.create_default_context() if secure else None,
        server_hostname=url.hostname if secure else None,
    )


def request(method, url, headers):
    target = (url.path or "/") + ("?" + url.query if url.query else "")
    lines = [f"{method} {target} HTTP/1.1", f"Host: {url.netloc}"]
    lines.extend(f"{k}: {v}" for k, v in headers.items())
    if any("\r" in line or "\n" in line for line in lines):
        raise ValueError("Invalid request")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


async def response(reader):
    # readuntil enforces the StreamReader limit (64 KiB) across all headers.
    raw = await reader.readuntil(b"\r\n\r\n")
    first, *lines = raw[:-4].decode("iso-8859-1").split("\r\n")
    if not re.match(r"HTTP/1\.1 [0-9]{3}(?: |$)", first):
        raise ValueError("Invalid status")
    headers = {}
    for line in lines:
        key, value = line.split(":", 1)
        key = key.lower()
        headers[key] = headers.get(key, "") + ("," if key in headers else "") + value.strip()
    return int(first[9:12]), headers


async def read_body(reader, headers, limit):
    if "transfer-encoding" in headers:
        if headers["transfer-encoding"].lower() != "chunked" or "content-length" in headers:
            raise ValueError("Invalid transfer encoding")
        body = bytearray()
        while True:
            size = int((await reader.readuntil(b"\r\n")).split(b";")[0], 16)
            if not 0 <= size <= limit - len(body):
                raise ValueError("Invalid chunk length")
            if not size:
                # Each request uses its own connection. Ignore trailers.
                return bytes(body)
            body.extend(await reader.readexactly(size))
            if await reader.readexactly(2) != b"\r\n":
                raise ValueError("Invalid chunk")
    if "content-length" in headers:
        size = int(headers["content-length"])
        if not 0 <= size <= limit:
            raise ValueError("Invalid response length")
        return await reader.readexactly(size)
    body = bytearray()
    while part := await reader.read(65536):
        body.extend(part)
        if len(body) > limit:
            raise ValueError("Response too large")
    return bytes(body)


def multipart(fields, wav):
    boundary = secrets.token_hex(24)
    parts = []
    for name, value in fields.items():
        if not re.fullmatch(r"[a-z_]+(?:\[\])?", name):
            raise ValueError("Invalid field name")
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}'.encode())
    parts.append(b'Content-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
                 b'Content-Type: audio/wav\r\n\r\n' + wav)
    marker = b"--" + boundary.encode()
    body = b"".join(marker + b"\r\n" + part + b"\r\n" for part in parts) + marker + b"--\r\n"
    return f"multipart/form-data; boundary={boundary}", body


def retry_delay(headers):
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1)):
        value = headers.get(name, "")
        try:
            delay = float(value) * scale
            if math.isfinite(delay) and delay >= 0:
                return delay
        except ValueError:
            pass
    try:
        return max(0, parsedate_to_datetime(headers["retry-after"]).timestamp() - time.time())
    except (KeyError, ValueError, TypeError, OverflowError):
        return random.uniform(0.25, 0.5)


async def get(url, headers):
    url = urlsplit(url)
    return await _json(url, request("GET", url, {**headers, "Connection": "close"}), 6, 65536)


async def post(url, headers, data, *, wav=None, timeout=10, limit=1024 * 1024, on_upload=None):
    """Retry once before sending or on explicit temporary refusal. Never replay
    an upload of unknown outcome, e.g. if the connection drops after writing.
    """
    url = urlsplit(url)
    if wav is None:
        mime, body = "application/json", json.dumps(data).encode()
    else:
        mime, body = multipart(data, wav)
    if len(body) > 8 * 1024 * 1024:
        raise EngineError("engine-refused", "Upload too large")
    headers = {**headers, "Connection": "close", "Content-Type": mime, "Content-Length": len(body)}
    return await _json(url, request("POST", url, headers) + body, timeout, limit,
                       phrase=True, on_upload=on_upload)


async def _json(url, request_bytes, timeout, limit, *, phrase=False, on_upload=None):
    try:
        async with asyncio.timeout(timeout) as deadline:
            for attempt in range(2):
                try:
                    reader, writer = await dial(url)
                except ssl.SSLError:
                    raise
                except OSError:
                    if not phrase or attempt:
                        raise
                    await asyncio.sleep(0.2)
                    continue
                try:
                    writer.write(request_bytes)
                    await writer.drain()
                    if on_upload:
                        on_upload()
                    status, fields = await response(reader)
                    try:
                        raw = await read_body(reader, fields, limit)
                    except (ValueError, EOFError, asyncio.LimitOverrunError):
                        if not 200 <= status < 300:
                            raise api_error(status, b"", phrase=phrase) from None
                        raise
                finally:
                    writer.transport.abort()
                if 200 <= status < 300:
                    result = json.loads(raw)
                    if not isinstance(result, dict):
                        raise ValueError
                    return result
                error = api_error(status, raw, phrase=phrase)
                if (not phrase or attempt or error.fatal or status not in (408, 409, 429, 500, 503)
                        or fields.get("x-should-retry", "").lower() == "false"):
                    raise error
                delay = retry_delay(fields)
                if asyncio.get_running_loop().time() + delay >= deadline.when():
                    raise error
                await asyncio.sleep(delay)
    except (OSError, EOFError, asyncio.LimitOverrunError):
        raise EngineError("network") from None
    except (ValueError, RecursionError):
        raise EngineError("engine-refused", "Invalid HTTP response") from None
