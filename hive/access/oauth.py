"""Hive as the OAuth server of its own hives, for the mcp library's routes (/authorize, /token, /register).

Registering, the code's checks (PKCE, the return address) and the token answers are the library's. Hive
adds: return addresses on the allowed list only, what the `resource` asked for names (every hive at URL/mcp, or one
at URL/h/NAME/mcp), the person's sign-in and Allow (the pages send them there), and tokens tied to it and to one
connected agent.
"""

import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from hive.access import tokens
from hive.access.store import HUB, Access, Agent
from hive.core import log

ACCESS_TTL = tokens.HOUR
CODE_TTL = 60
PENDING_TTL = 10 * tokens.MINUTE


@dataclass
class Code:
    code: AuthorizationCode
    person: str
    hive: str
    only: str = ""  # what the person limited the agent to, on the Allow page


def host_of(uri: object) -> str:
    return (urlsplit(str(uri)).hostname or "").lower()


class Provider:
    def __init__(self, access: Access, url: str) -> None:
        self.access, self.url = access, url.rstrip("/")
        self.codes: Any = {}
        self.vetted = False

    def resource(self, hive: str) -> str:
        """The one address for agents (URL/mcp), or a hive's alone (URL/h/NAME/mcp)."""
        return f"{self.url}/mcp" if hive == HUB else f"{self.url}/h/{hive}/mcp"

    def hive_of(self, resource: str | None) -> str:
        """What a resource names: every hive (`URL/mcp`: HUB), one (`URL/h/NAME/mcp`), or ''."""
        rest = (resource or "").rstrip("/")
        name, _, tail = rest.removeprefix(f"{self.url}/h/").partition("/")
        return HUB if rest == f"{self.url}/mcp" else name if rest.startswith(f"{self.url}/h/") and tail == "mcp" and name else ""

    def allowed(self, uri: object) -> bool:
        """https to a host allowed (by name; `*.name`: under it); http to this machine only."""
        scheme, host = urlsplit(str(uri)).scheme.lower(), host_of(uri)
        local = host in ("localhost", "127.0.0.1")
        if scheme != "https" and not (scheme == "http" and local):
            return False
        return self.vetted or any(host == h or (h.startswith("*.") and host.endswith(h[1:])) for h in self.access.redirects())

    def _named(self, client_id: str) -> str:
        """A client by the name it gave, for the log."""
        info = self.access.client(client_id)
        return str(json.loads(info).get("client_name") or "") if info else ""

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        info = self.access.client(client_id)
        return OAuthClientInformationFull.model_validate_json(info) if info else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        refused = [str(uri) for uri in client_info.redirect_uris or [] if not self.allowed(uri)]
        if refused or not client_info.redirect_uris:
            log.warning("access", "assistant not registered", client=client_info.client_name, back=",".join(host_of(u) for u in refused))
            raise RegistrationError("invalid_redirect_uri", "this hive does not send people back to "
                                    + (", ".join(host_of(u) for u in refused) or "nowhere") + ": an admin can allow it")
        assert client_info.client_id is not None
        self.access.add_client(client_info.client_id, client_info.model_dump_json())

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        hive = self.hive_of(params.resource)
        if not hive:
            raise AuthorizeError("invalid_request", f"say where: resource={self.resource(HUB)}")
        if not self.allowed(params.redirect_uri):
            raise AuthorizeError("unauthorized_client", "this return address is not allowed")
        pending = tokens.sign(self.access.secret, "pending", PENDING_TTL, c=client.client_id, h=hive,
                              r=str(params.redirect_uri), e=params.redirect_uri_provided_explicitly,
                              x=params.code_challenge, s=params.state, sc=params.scopes or [])
        return f"{self.url}/allow?{urlencode({'p': pending})}"

    def allow(self, request: dict[str, Any], person: str, only: str = "") -> str:
        """The code for a request the person allowed, limited to `only`, sent back where the agent asked."""
        now = time.time()
        for old in [c for c, held in self.codes.items() if held.code.expires_at < now]:
            del self.codes[old]
        code = secrets.token_urlsafe(32)
        self.codes[code] = Code(AuthorizationCode(
            code=code, scopes=request["sc"], expires_at=now + CODE_TTL, client_id=request["c"],
            code_challenge=request["x"], redirect_uri=request["r"], redirect_uri_provided_explicitly=request["e"],
            resource=self.resource(request["h"]), subject=person), person, request["h"], only)
        log.info("access", "assistant allowed", person=person, hive=request["h"], client=self._named(request["c"]))
        return construct_redirect_uri(request["r"], code=code, state=request["s"])

    def deny(self, request: dict[str, Any], person: str = "") -> str:
        log.info("access", "assistant denied", person=person, hive=request["h"], client=self._named(request["c"]))
        return construct_redirect_uri(request["r"], error="access_denied", state=request["s"])

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> AuthorizationCode | None:
        held = self.codes.get(authorization_code)
        return held.code if held else None

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        held = self.codes.pop(authorization_code.code, None)
        if held is None:
            raise TokenError("invalid_grant", "this code was used already")
        refresh = self.access.connect(held.person, held.hive, client.client_id or "", client.client_name or "an assistant", held.only)
        agent = self.access.agent(refresh.partition(".")[0])
        assert agent is not None
        return self._tokens(agent, refresh, authorization_code.scopes)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        agent = self.access.holder(refresh_token, client.client_id or "")
        if agent is None:
            return None
        return RefreshToken(token=refresh_token, client_id=agent.client, scopes=(client.scope or "").split(),
                            resource=self.resource(agent.hive), subject=agent.person)

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        refreshed = self.access.refresh(refresh_token.token, client.client_id or "")
        if refreshed is None:
            raise TokenError("invalid_grant", "this refresh token is not valid")
        return self._tokens(*refreshed, scopes)

    def _tokens(self, agent: Agent, refresh: str, scopes: list[str]) -> OAuthToken:
        person = self.access.person(agent.person)
        if person is None:
            raise TokenError("invalid_grant", "this agent is no longer connected")
        access = tokens.sign(self.access.secret, "access", ACCESS_TTL, p=person.name, g=person.gen, a=agent.id, h=agent.hive)
        return OAuthToken(access_token=access, token_type="Bearer", expires_in=ACCESS_TTL, refresh_token=refresh,
                          scope=" ".join(scopes) or None)

    async def load_access_token(self, token: str) -> AccessToken | None:
        claims = tokens.check(self.access.secret, token, "access")
        agent = self.access.agent(claims["a"]) if claims else None
        if claims is None or agent is None:
            return None
        return AccessToken(token=token, client_id=agent.client, scopes=[], expires_at=claims["exp"],
                           resource=self.resource(agent.hive), subject=agent.person)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        agent_id = token.token.partition(".")[0] if isinstance(token, RefreshToken) else \
            (tokens.check(self.access.secret, token.token, "access") or {}).get("a", "")
        if agent_id:
            self.access.disconnect_agent(agent_id)

