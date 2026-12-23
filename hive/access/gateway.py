"""SaaS integration."""

import base64
import json
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.provider import AuthorizationCode

from hive.access import tokens
from hive.access.oauth import Code
from hive.access.store import Access
from hive.core.store import HiveError

HEADER = b"x-hive-gateway"
LIFE = 120  # seconds
ROOT: ContextVar[str] = ContextVar("hive_root", default="")  # the path the pages are under, while one is answered


def rooted(html: str) -> str:
    """Hive's own links, under the path served from: what a note or a name holds is escaped, so never matches."""
    root = ROOT.get()
    for attribute in ('href="/', 'src="/', 'action="/') if root else ():
        html = html.replace(attribute, attribute[:-1] + root + "/")
    return html


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Gateway:
    def __init__(self, folder: Path) -> None:
        folder = folder.expanduser()
        try:
            said = json.loads((folder / "workspace.json").read_text(encoding="utf-8"))
            key = load_pem_public_key((folder / "gateway.pub").read_bytes())
            self.workspace, self.url = str(said["workspace"]), str(said["url"]).rstrip("/")
        except (OSError, ValueError, KeyError) as error:
            raise HiveError(f"{folder} is not a set up folder ({error})") from None
        if not isinstance(key, Ed25519PublicKey) or not self.workspace.isalnum():
            raise HiveError(f"{folder}: not a set up folder")
        self.key, self.root = key, f"/w/{self.workspace}"

    def claims(self, scope: Any) -> dict[str, Any] | None:
        """The claims signed for this request, else None."""
        given = [value for name, value in scope.get("headers") or [] if name == HEADER]
        if len(given) != 1:
            return None
        body, _, signature = given[0].decode("latin-1").partition(".")
        try:
            self.key.verify(_unb64(signature), body.encode())
            claims = json.loads(_unb64(body))
            left = claims["exp"] - time.time()
            if (claims["aud"], claims["m"], claims["p"]) != (self.workspace, scope["method"], scope["path"]):
                return None
        except (InvalidSignature, ValueError, TypeError, KeyError):
            return None
        return claims if 0 < left <= LIFE else None


class Codes:
    """Provider.codes kept in the access store, by digest: a code allowed before a restart still works after it."""

    def __init__(self, access: Access) -> None:
        self.access = access

    def items(self) -> list[tuple[str, Code]]:
        """Nothing for the caller to drop: the expired ones go here."""
        self.access.con.execute("DELETE FROM code WHERE expires <= ?", (time.time(),))
        return []

    def __setitem__(self, code: str, held: Code) -> None:
        person = self.access.person(held.person)
        assert person is not None
        kept = [held.code.model_dump(mode="json", exclude={"code"}), held.person, held.hive, held.only, person.gen]
        self.access.con.execute("INSERT INTO code (id, expires, held) VALUES (?, ?, ?)",
                                (tokens.digest(code), held.code.expires_at, json.dumps(kept)))

    def get(self, code: str, default: Code | None = None) -> Code | None:
        return self._find("SELECT held FROM code WHERE id = ? AND expires > ?", code) or default

    def pop(self, code: str, default: Code | None = None) -> Code | None:
        return self._find("DELETE FROM code WHERE id = ? AND expires > ? RETURNING held", code) or default

    def _find(self, sql: str, code: str) -> Code | None:
        rows = self.access.con.execute(sql, (tokens.digest(code), time.time())).fetchall()
        if not rows:
            return None
        kept, name, hive, only, gen = json.loads(rows[0][0])
        person = self.access.person(name)
        if person is None or person.gen != gen:
            return None
        return Code(AuthorizationCode(code=code, **kept), name, hive, only)
