"""Tier 2b INTERPRET (docs/design/RECORD-PROTOCOL.md): the model refines deterministic
captures into checkable findings; the same verify + write path then stores what passes.

The deterministic capture is the *floor* (a resolvable file reference — always
writable). INTERPRET is the *ceiling*: it reads those files and asks a small model to
state the exact values and claims. Harness-independent by design — a plain
`hive interpret` command, not a Pi feature. The model is called through an
OpenAI-compatible endpoint (configurable; defaults to the local llama-swap `flint`).

Bounded by construction: only the captures' evidence files are read, each capped at
``max_bytes`` and the count capped at ``max_files`` — the model never sees the whole
repo. ``call_model`` is injected so tests can stub the endpoint; the real one is
``openai_call_model`` (urllib, no dependencies).
"""
from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8080/v1"
DEFAULT_MODEL = "flint"

#: a ref with one of these extensions is a file; anything else is a hive address
_EXTS = (".py", ".md", ".yaml", ".yml", ".toml", ".json", ".txt", ".csv", ".ini", ".cfg")


def _file_part(ref: str) -> str | None:
    base = ref.split(":", 1)[0]
    return base if base.endswith(_EXTS) else None


def _sources(captures: list[dict[str, object]], root: Path, *, max_bytes: int, max_files: int) -> dict[str, str]:
    """The evidence files' text, bounded: only files, each capped, count capped."""
    out: dict[str, str] = {}
    for f in captures:
        evidence = f.get("evidence")
        if not isinstance(evidence, list):
            continue
        for ref in evidence:
            if not isinstance(ref, str):
                continue
            fp = _file_part(ref)
            if not fp or fp in out:
                continue
            if len(out) >= max_files:
                break
            p = Path(fp) if Path(fp).is_absolute() else root / fp
            if p.exists():
                out[fp] = p.read_text(errors="replace")[:max_bytes]
    return out


def build_prompt(captures: list[dict[str, object]], root: Path, *, max_bytes: int = 8000, max_files: int = 20) -> str:
    """The bounded prompt: the captures + their (capped) source files."""
    src = _sources(captures, root, max_bytes=max_bytes, max_files=max_files)
    files = "\n".join(f"=== {name} ===\n{text}" for name, text in src.items())
    return (
        "Extract checkable findings from the code files below.\n"
        "Return ONLY a JSON array (no prose, no markdown fences). For each capture, one finding:\n"
        '  {"key": <the capture key, unchanged>, "claim": <one factual sentence>, '
        '"description": <one line>, "evidence": <the capture evidence>, '
        '"values": [{"key": <short name>, "value": <exact substring>, "source": <file>}]}\n'
        "Rules: `value` MUST be an exact, verbatim substring of the file at `source` (copy it "
        "exactly, including punctuation and case). Extract 1-3 of the most important facts "
        "(config values, constants, thresholds, addresses, ports). If a fact is not literally "
        "present in the file, omit it. Keep `key` exactly as given.\n\n"
        f"Captures:\n{json.dumps(captures, indent=1)}\n\n"
        f"Source files:\n{files}\n"
    )


def parse_findings(raw: str) -> list[dict[str, object]]:
    """Parse the model's JSON array, tolerating an accidental code fence."""
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    start, end = raw.find("["), raw.rfind("]")
    if start == -1 or end == -1:
        return []
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return []
    return [f for f in data if isinstance(f, dict)]


def interpret(
    captures: list[dict[str, object]],
    root: Path,
    *,
    call_model: Callable[[str], str],
    max_bytes: int = 8000,
    max_files: int = 20,
) -> list[dict[str, object]]:
    """The model step: captures + bounded sources -> refined findings (unverified)."""
    prompt = build_prompt(captures, root, max_bytes=max_bytes, max_files=max_files)
    return parse_findings(call_model(prompt))


def openai_call_model(
    model_url: str = DEFAULT_URL, model_name: str = DEFAULT_MODEL, *, temperature: float = 0.0, timeout: float = 120.0
):
    """A `call_model(prompt) -> str` for an OpenAI-compatible /chat/completions endpoint."""
    url = model_url.rstrip("/") + "/chat/completions"

    def call(prompt: str) -> str:
        body = json.dumps(
            {"model": model_name, "temperature": temperature, "messages": [{"role": "user", "content": prompt}]}
        ).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]

    return call
