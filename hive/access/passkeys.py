"""Passkeys: saving one from an invite, signing in with one. Each challenge is kept in memory, answered once.

A passkey works only on the public host, and asks for Touch ID, a PIN or the like (user verification);
the store keeps its public key.
"""

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from hive.access import providers
from hive.access.store import Access, Person
from hive.core.store import HiveError

TTL = 120
MOST = 500


@dataclass
class _Challenge:
    value: bytes
    until: float
    purpose: str
    invite: str = ""


class Passkeys:
    def __init__(self, access: Access, url: str) -> None:
        import webauthn  # noqa: F401  # the public extra: refused early when missing

        self.access, self.origin = access, url.rstrip("/")
        self.rp_id = urlsplit(url).hostname or ""
        self.pending: dict[str, _Challenge] = {}

    def _keep(self, challenge: _Challenge) -> str:
        now = time.time()
        for ticket in [t for t, c in self.pending.items() if c.until < now]:
            del self.pending[ticket]
        while len(self.pending) >= MOST:
            del self.pending[next(iter(self.pending))]
        ticket = secrets.token_urlsafe(16)
        self.pending[ticket] = challenge
        return ticket

    def _take(self, ticket: str, purpose: str) -> _Challenge:
        challenge = self.pending.pop(ticket, None)
        if challenge is None or challenge.purpose != purpose or challenge.until < time.time():
            raise HiveError("this took too long: start again")
        return challenge

    def save_options(self, invite: str) -> tuple[dict, str]:
        """What the browser needs to make a passkey for the person invited, and the ticket to answer with."""
        from webauthn import generate_registration_options, options_to_json
        from webauthn.helpers.structs import (
            AuthenticatorSelectionCriteria,
            PublicKeyCredentialDescriptor,
            ResidentKeyRequirement,
            UserVerificationRequirement,
        )

        person = self._invited(invite)
        known = [PublicKeyCredentialDescriptor(id=_unb64(c)) for c in self.access.passkey_ids(person.name)]
        options = generate_registration_options(
            rp_id=self.rp_id, rp_name="Hive", user_name=person.name, user_id=_user_id(person),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=known)
        ticket = self._keep(_Challenge(options.challenge, time.time() + TTL, "save", invite))
        return json.loads(options_to_json(options)), ticket

    def save(self, ticket: str, credential: dict, user_agent: str = "") -> Person:
        """The passkey made, checked and kept, with who keeps it and the browser it came from; the invite is used up."""
        from webauthn import verify_registration_response

        challenge = self._take(ticket, "save")
        try:
            made = verify_registration_response(credential=credential, expected_challenge=challenge.value,
                                                 expected_rp_id=self.rp_id, expected_origin=self.origin,
                                                 require_user_verification=True)
        except Exception as error:  # noqa: BLE001  # the library's errors are many; each is a refusal
            raise HiveError(f"this passkey was not accepted: {error}") from None
        return self.access.save_passkey(challenge.invite, _b64(made.credential_id), made.credential_public_key, made.sign_count,
                                        provider=str(made.aaguid or ""), synced=made.credential_backed_up,
                                        saved_from=providers.saved_from(user_agent))

    def sign_in_options(self, person: str = "") -> tuple[dict, str]:
        """What the browser needs to sign in; with `person`, to confirm it is them, with one of their passkeys."""
        from webauthn import generate_authentication_options, options_to_json
        from webauthn.helpers.structs import (
            PublicKeyCredentialDescriptor,
            UserVerificationRequirement,
        )

        theirs = [PublicKeyCredentialDescriptor(id=_unb64(c)) for c in self.access.passkey_ids(person)] if person else None
        options = generate_authentication_options(rp_id=self.rp_id, allow_credentials=theirs,
                                                  user_verification=UserVerificationRequirement.REQUIRED)
        return json.loads(options_to_json(options)), self._keep(_Challenge(options.challenge, time.time() + TTL, "sign-in"))

    def sign_in(self, ticket: str, credential: dict, user_agent: str = "") -> Person:
        from webauthn import verify_authentication_response

        challenge = self._take(ticket, "sign-in")
        found = self.access.passkey(str(credential.get("id", "")))
        if found is None:
            raise HiveError("this passkey is not known here: ask for an invite")
        name, public_key, count = found
        try:
            checked = verify_authentication_response(credential=credential, expected_challenge=challenge.value,
                                                     expected_rp_id=self.rp_id, expected_origin=self.origin,
                                                     credential_public_key=public_key, credential_current_sign_count=count,
                                                     require_user_verification=True)
        except Exception as error:  # noqa: BLE001
            raise HiveError(f"this passkey was not accepted: {error}") from None
        self.access.passkey_used(str(credential["id"]), checked.new_sign_count, synced=checked.credential_backed_up)
        person = self.access.person(name)
        assert person is not None
        return person

    def _invited(self, invite: str) -> Person:
        person = self.access.check_invite(invite)
        if person is None:
            raise HiveError("this invite is not valid, or was used: ask for a new one")
        return person


def _user_id(person: Person) -> bytes:
    return hashlib.sha256(f"{person.name}:{person.gen}".encode()).digest()[:16]


def _b64(data: bytes) -> str:
    from webauthn.helpers import bytes_to_base64url

    return bytes_to_base64url(data)


def _unb64(text: str) -> bytes:
    from webauthn.helpers import base64url_to_bytes

    return base64url_to_bytes(text)
