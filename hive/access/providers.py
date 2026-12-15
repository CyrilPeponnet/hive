"""Where a passkey lives and what it was saved from, said in words.

The provider comes from the AAGUID a passkey gives when it is saved: providers.json names the well-known ones,
with their icons, as the community list at github.com/passkeydeveloper/passkey-authenticator-aaguids has them.
The browser comes from the User-Agent of the page that saved it.
"""

import functools
import json
import re
from pathlib import Path

_FILE = Path(__file__).with_name("providers.json")
UNKNOWN = "00000000-0000-0000-0000-000000000000"
_SYSTEMS = [("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("CrOS", "ChromeOS"),
            ("Windows", "Windows"), ("Macintosh", "macOS"), ("Linux", "Linux")]
_BROWSERS = [("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"),
             ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("EdgiOS", "Edge"), ("Chrome", "Chrome"), ("Safari", "Safari")]


@functools.cache
def _known() -> dict[str, dict[str, str]]:
    return json.loads(_FILE.read_text())


def provider(aaguid: str) -> dict[str, str]:
    """The provider's name and icons (light, dark: data URIs), or nothing when it is not a well-known one."""
    return _known().get(aaguid.lower(), {}) if aaguid and aaguid != UNKNOWN else {}


def saved_from(user_agent: str) -> str:
    """'Safari on iPhone', 'Chrome on macOS': the browser and the system a User-Agent names, what of it is known."""
    ua = user_agent or ""
    system = next((said for word, said in _SYSTEMS if word in ua), "")
    browser = next((said for word, said in _BROWSERS if re.search(rf"\b{word}/", ua)), "")
    return f"{browser} on {system}" if browser and system else browser or system


def said(key: dict) -> str:
    """A passkey in one line: 'iPhone · Apple Passwords · synced · saved 2026-12-15 from Safari on iPhone · last used 2026-12-15'."""
    known = provider(key.get("provider", "")).get("name", "")
    synced = {True: "synced", False: "this device only"}.get(key.get("synced"), "")
    saved = f"saved {key['created'][:10]}" + (f" from {key['savedFrom']}" if key.get("savedFrom") else "")
    used = f"last used {key['used'][:10]}" if key.get("used") else "not used yet"
    return " · ".join(part for part in (key.get("device") or (known or "Passkey"), known if key.get("device") else "",
                                        synced, saved, used) if part)
