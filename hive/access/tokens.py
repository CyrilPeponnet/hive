"""Tokens Hive signs and checks itself: what each is, for whom, until when; nothing of them is stored.

The key is $HIVE_ACCESS_KEY, else a file beside the store, readable by its owner only.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from hive.core.store import HiveError

KINDS = {"invite", "session", "access", "pending"}
MINUTE, HOUR, DAY = 60, 3600, 86400


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def key_file(folder: Path) -> Path:
    return folder / "key"


def key(folder: Path) -> bytes:
    given = os.environ.get("HIVE_ACCESS_KEY", "").strip()
    if given:
        if len(given) < 32:
            raise HiveError("HIVE_ACCESS_KEY is too short: 32 characters or more")
        return given.encode()
    file = key_file(folder)
    if not file.exists():
        _write_key(file)
    if file.stat().st_mode & 0o077:
        raise HiveError(f"{file} can be read by others: chmod 600 {file}")
    found = file.read_bytes().strip()
    if len(found) < 32:  # an empty key would sign for anyone
        raise HiveError(f"{file} is too short to sign with: hive access rotate")
    return found


def _write_key(file: Path) -> None:
    """Written beside it, then put in its place: a server reading it never sees it half written."""
    new = file.with_name(f".{file.name}.{secrets.token_hex(4)}")
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(secrets.token_urlsafe(48))
        out.flush()
        os.fsync(out.fileno())
    new.replace(file)


def rotate(folder: Path) -> None:
    if os.environ.get("HIVE_ACCESS_KEY", "").strip():
        raise HiveError("the key is HIVE_ACCESS_KEY: set a new one there")
    _write_key(key_file(folder))


def sign(secret: bytes, kind: str, ttl: int, **claims: Any) -> str:
    assert kind in KINDS
    body = _b64(json.dumps({"k": kind, "exp": int(time.time()) + ttl, **claims}, separators=(",", ":")).encode())
    return body + "." + _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())


def check(secret: bytes, token: str, kind: str) -> dict[str, Any] | None:
    """What a token of this kind says, if Hive signed it and it has not expired; else None."""
    body, _, mac = token.partition(".")
    try:
        good = hmac.compare_digest(_unb64(mac), hmac.new(secret, body.encode(), hashlib.sha256).digest())
        claims = json.loads(_unb64(body)) if good else None
    except (ValueError, TypeError):
        return None
    if not isinstance(claims, dict) or claims.get("k") != kind or not isinstance(claims.get("exp"), int):
        return None
    return claims if claims["exp"] > time.time() else None


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()
