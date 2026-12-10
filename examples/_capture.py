#!/usr/bin/env python3
"""Run one step of an example, and record what it printed when building the guide.

    _capture.py <kind> <label> <hive arguments...>

Kinds:
    do      a write by a person: always runs; recorded as a person sees it
    show    a read by a person: runs only when recording
    seen    a read by an agent through the CLI: runs only when recording
    agent   an agent tool call (`<tool> name=value...`): always runs; fails on "error:"
    sh      a shell command a person types (one argument): runs only when recording
    snap    a copy of the hive as it is now, for the guide's pictures: only with $HIVE_GUIDE_SNAPS,
            into <it>/<label>/<the hive's folder name>, with the time it is then in <it>/<label>/now

A kind ending in "!" (do!, agent!) is a step Hive should refuse: it fails unless refused, and is
recorded with "refused": true.

Recording is on when $HIVE_GUIDE_OUT names a file: one JSON object per line,
{"label", "kind", "args", "output", "cwd"}, plus "stdin" when a body was read. The
body is read from stdin only when "-" is one of the arguments, as `hive add -`
expects. An agent's tool takes a list as the same name given twice (source=a source=b).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    kind, label, *args = sys.argv[1:]
    refused = kind.endswith("!")
    kind = kind.rstrip("!")
    if kind == "snap":
        if snaps := os.environ.get("HIVE_GUIDE_SNAPS"):
            hive = Path(os.environ["HIVE_HOME"])
            shutil.copytree(hive, Path(snaps) / label / hive.name, symlinks=True)
            (Path(snaps) / label / "now").write_text(os.environ.get("HIVE_NOW", ""), encoding="utf-8")
        return 0
    out_file = os.environ.get("HIVE_GUIDE_OUT")
    if kind in ("show", "seen", "sh") and not out_file:
        return 0
    env = dict(os.environ)
    command = (["hive", "mcp", "--call", *args] if kind == "agent" else ["bash", "-c", args[0]] if kind == "sh"
               else ["hive", *args])
    body = sys.stdin.read() if "-" in args else None
    result = subprocess.run(command, input=body, capture_output=True, text=True, env=env)
    output = (result.stdout + result.stderr).rstrip("\n")
    failed = result.returncode not in (0, 1) or (kind == "agent" and output.startswith("error:"))
    if failed != refused and kind in ("do", "agent"):
        print(f"step {label!r} {'was not refused' if refused else 'failed'}: {' '.join(command)}\n{output}",
              file=sys.stderr)
        return 1
    if out_file:
        with Path(out_file).open("a", encoding="utf-8") as handle:
            record = {"label": label, "kind": kind, "args": args, "output": output, "cwd": str(Path.cwd())}
            if body is not None:
                record["stdin"] = body
            if refused:
                record["refused"] = True
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
