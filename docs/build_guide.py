#!/usr/bin/env python3
"""Fill in the output shown in the guides from a fresh run of their examples, and check them.

    python3 docs/build_guide.py                  # every guide: rebuild its example, rewrite its output
    python3 docs/build_guide.py dev --check      # one guide, then type every command of it into an
                                                 # empty home and compare them with the example
    python3 docs/build_guide.py --screenshots    # also retake its pictures, each from its example as
                                                 # it was at one moment (`snap` in the example)

The guides, each with its example (see GUIDES): the beginner series in
docs/learn/ from examples/learn/, docs/GUIDE.md from examples/trip.sh, and
docs/DEVELOPERS.md from examples/dev.sh.

The commands in the guide are written by hand; what they print is not. A marker
right before a fenced block says what goes in it:

    <!-- out: LABEL[:head=N][:tail=N][:from=TEXT] ... -->   what those steps printed
    <!-- agent: LABEL ... -->       the assistant's calls, each with its answer
    <!-- typealong: LABEL ... -->   the same calls, as commands to type
    <!-- run: LABEL -->             (before a bash block) run it on the finished example,
                                    after everything else; its output becomes LABEL

Labels are the step names in the guide's example. With --check, the commands of
a bash block followed by an `out:` block must be, one for one, the steps it shows.
An agent's calls are typed in the folder the example made them in (`cd ~/acme/api`).
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "img"
# As long as "/Users/you", which the guide shows instead: lines then wrap where they will for a reader
WORK = Path(os.environ.get("HIVE_GUIDE_WORK", "/tmp/hvgde"))  # several builds at once: /tmp/hvgd1, /tmp/hvgd2…
assert len(str(WORK)) == len("/Users/you"), "HIVE_GUIDE_WORK must be as long as /Users/you, or lines wrap elsewhere"
SHOWN_HOME = "/Users/you"
SNAPS = WORK / "snaps"  # the example's hive at the moments its pictures show (examples/_capture.py snap)


@dataclass(frozen=True)
class Shot:
    """A picture in a guide: the page at one of its example's snaps, after a reader's steps.

    Steps: "click SELECTOR", "key KEY", "type WORDS", "hover SELECTOR", "scroll SELECTOR PIXELS", "wait MS".
    """
    name: str  # docs/img/<name>.png
    steps: tuple[str, ...] = ()
    snap: str = "final"  # which moment of the example: `snap <name>` in its script
    size: tuple[int, int] = (1440, 900)
    dark: bool = False
    framed: bool = False  # in a window, on a soft background: the README's


# What a reader clicks, by name
NAV = ".nav button[data-key={}]"
REVIEW, TODO, CLEANUP, PINNED, HOME = (NAV.format(k) for k in ("review", "open", "cleanup", "pinned", "home"))
TOPIC = "#topics .row:has-text('{}') >> nth=0"
GO_THROUGH, NO, LATER = ".lhead .btn", "#insp .ans.no >> nth=0", "#insp .ask .later >> nth=0"
TAG = "#tags .row:has-text('{}') >> nth=0"


def opened(words: str) -> tuple[str, ...]:
    """A note opened as a reader would: ⌘K, a few words of it, Enter."""
    return ("key Meta+k", f"type {words}", "wait 400", "key Enter")


@dataclass
class Guide:
    doc: str  # the guide, under docs/
    script: str  # its example, under examples/
    dest: str  # where the example is built: under WORK, and under your home for pictures
    hive: str  # the example's hive, inside dest ("" when dest is the hive)
    final: str  # what typing the whole guide must end up printing
    shots: tuple["Shot", ...] = ()  # its pictures
    after: str = ""  # the page before it in a series: typed first, into the same home


GUIDES = {
    "hive-by-hive": Guide("HIVE-BY-HIVE.md", "hive-by-hive.sh", "hive-by-hive", "", "based on it",
                          (Shot("hive-by-hive", (f"click {TOPIC.format('hive/')}",)),)),
    # The beginner series: four short pages, one story and one notebook
    "1-start": Guide("learn/1-start.md", "learn/move.sh", "hive-move", "", 'Ruled out "Borrow a van from a friend"',
                     (Shot("learn-welcome", snap="empty"),
                      Shot("learn-topic", (f"click {TOPIC.format('move/')}",), snap="written"),
                      Shot("learn-home", snap="closed"))),
    "2-assistant": Guide("learn/2-assistant.md", "learn/move.sh", "hive-move", "", "Swift Movers is cheapest",
                         (Shot("learn-agent", snap="quotes"),), after="1-start"),
    "3-based-on": Guide("learn/3-based-on.md", "learn/move.sh", "hive-move", "",
                        "Nothing waiting for review", (Shot("learn-to-review", (f"click {REVIEW}",), snap="changed"),
                                           Shot("learn-up-to-date", snap="reviewed")), after="2-assistant"),
    "4-clean-up": Guide("learn/4-clean-up.md", "learn/move.sh", "hive-move", "", "Pinned       Moving day: Saturday 21 March.",
                        (Shot("learn-pinned", (f"click {PINNED}",)),
                         Shot("learn-summary", (f"click {TOPIC.format('move/')}",))), after="3-based-on"),
    "trip": Guide("GUIDE.md", "trip.sh", "hive-trip", "", "source changed: hive-trip-mika: tokyo/haneda-late-arrival",
                  (Shot("hero", framed=True),  # the README's picture
                   Shot("guide-collect", (f"click {TOPIC.format('getting-around/')}",), snap="collected"),
                   Shot("guide-tag", (f"click {TAG.format('@ask-sam')}",), snap="tidied"),
                   Shot("guide-assistant", snap="assisted"),
                   Shot("guide-decision", opened("rail pass or single"), snap="assisted"),
                   Shot("guide-todo", (f"click {TODO}",), snap="decided"),
                   Shot("guide-flight", (f"click {REVIEW}",), snap="moved"),
                   Shot("guide-update", (f"click {REVIEW}", f"click {GO_THROUGH}", f"click {NO}"), snap="updated"),
                   Shot("guide-home"),
                   Shot("guide-to-review", (f"click {REVIEW}",)),
                   Shot("guide-review", (f"click {REVIEW}", f"click {GO_THROUGH}")),
                   Shot("guide-remind", (f"click {REVIEW}", f"click {GO_THROUGH}", "key j", f"click {LATER}")),
                   Shot("guide-topic", (f"click {TOPIC.format('trip/')}",)),
                   Shot("guide-map", ("click #mode-hive", "wait 1500")),
                   Shot("guide-goto", ("key Meta+k", "type ryokan")),
                   Shot("guide-add", ("key a", "type Book the onsen in Kyoto @todo")),
                   Shot("guide-middle", (*opened("rail pass or single"), "click .dockpick [data-d=float]", "wait 300")),
                   Shot("guide-tagpick", (*opened("rail pass or single"), "click #insp .ihead .addtag", "wait 300"), snap="assisted"),
                   Shot("guide-phone", size=(400, 860)),
                   Shot("guide-dark", (f"click {REVIEW}",), dark=True))),
    "dev": Guide("DEVELOPERS.md", "dev.sh", "acme", "hive", "Nothing waiting for review",
                 (Shot("dev-decision", opened("Session tokens"), snap="researched"),
                  Shot("dev-map", ("click #mode-hive", "wait 1500"), snap="built"),
                  Shot("dev-to-review", (f"click {REVIEW}",), snap="bugged"),
                  Shot("dev-home"),
                  Shot("dev-topic", (f"click {TOPIC.format('sign-in/')}",)))),
}

MARKER = re.compile(r"<!-- (out|agent|typealong|run): ([^>]*?) -->\n(```[a-z]*\n)(.*?)```", re.S)
BASH_BLOCK = re.compile(r"```bash\n(.*?)```", re.S)
FENCED = re.compile(r"```([a-z]*)\n(.*?)```", re.S)


# ── the example ──────────────────────────────────────────────────────────────

# Unsigned commits by a fixed author: the same example makes the same commits, so the
# guide shows the same versions, whoever builds it and however their git is set up.
GIT = {
    "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "commit.gpgsign", "GIT_CONFIG_VALUE_0": "false",
    "GIT_AUTHOR_NAME": "you", "GIT_AUTHOR_EMAIL": "you@example.com",
    "GIT_COMMITTER_NAME": "you", "GIT_COMMITTER_EMAIL": "you@example.com",
}


def build(guide: Guide) -> dict[str, dict]:
    """Run the guide's example with recording on; every step's record, by label."""
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir()
    env = {**os.environ, **GIT, "HIVE_CACHE": str(WORK / "cache"), "HIVE_CONFIG": str(WORK / "hives.yaml"), "HIVE_GUIDE_OUT": str(WORK / "steps.jsonl"), "HIVE_GUIDE_SNAPS": str(SNAPS)}
    env.pop("HIVE_HOME", None)
    subprocess.run([str(ROOT / "examples" / guide.script), str(WORK / guide.dest)], env=env, check=True,
                   stdout=subprocess.DEVNULL, cwd=WORK)
    records: dict[str, dict] = {}
    for line in (WORK / "steps.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        assert record["label"] not in records, f"two steps are called {record['label']!r}"
        records[record["label"]] = record
    return records


def run_block(guide: Guide, label: str, block: str) -> dict:
    """A bash block of the guide, run on the finished example as you, today."""
    hive = WORK / guide.dest / guide.hive
    env = {
        **os.environ,
        **GIT,
        "HIVE_HOME": str(hive), "HIVE_CACHE": str(WORK / "cache"), "HIVE_CONFIG": str(WORK / "hives.yaml"), "HIVE_TRIGGER": "human:you",
        "HIVE_NOW": "2026-11-20T10:00:00Z",
        "GIT_AUTHOR_DATE": "2026-11-20T10:00:00Z", "GIT_COMMITTER_DATE": "2026-11-20T10:00:00Z",
    }
    script = block.replace("~/.hive", str(hive))
    result = subprocess.run(["bash", "-c", script], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return {"label": label, "kind": "do", "args": [], "output": result.stdout.rstrip("\n")}


def tidy(text: str) -> str:
    """The example's paths as a reader's would be, and no trailing spaces."""
    text = text.replace(f"git+file://{WORK}", f"git+file://{SHOWN_HOME}")
    text = text.replace(f"/private{WORK}", "~").replace(str(WORK), "~")
    return "\n".join(line.rstrip() for line in text.splitlines())


# ── what goes in each block ──────────────────────────────────────────────────


def options(token: str) -> tuple[str, dict[str, str]]:
    label, *rest = token.split(":", 1)
    opts: dict[str, str] = {}
    if rest:
        for part in re.split(r":(?=[a-z]+=)", rest[0]):
            key, _, value = part.partition("=")
            opts[key] = value
    return label, opts


def shown_output(record: dict, opts: dict[str, str]) -> list[str]:
    lines = record["output"].splitlines()
    if "from" in opts:
        lines = lines[next(i for i, line in enumerate(lines) if line.startswith(opts["from"])):]
    head, tail = int(opts.get("head", 0)), int(opts.get("tail", 0))
    if (head or tail) and len(lines) > head + tail:
        lines = lines[:head] + ["…"] + (lines[-tail:] if tail else [])
    return lines


def out_text(records: dict[str, dict], spec: str) -> str:
    parts = [options(token) for token in spec.split()]
    shown = [(records[label], opts) for label, opts in parts if "hide" not in opts]
    joiner = "\n" if all(record["kind"] == "do" for record, _ in shown) else "\n\n"
    return tidy(joiner.join("\n".join(shown_output(record, opts)) for record, opts in shown))


def call_text(args: list[str]) -> str:
    """An agent's call as it would read in code: hive_note(under="…", text="…")."""
    tool, *pairs = args
    shown = []
    for pair in pairs:
        key, _, value = pair.partition("=")
        first = value.splitlines()[0] if value else ""
        if len(first) > 78:
            first = first[:77].rstrip() + "…"
        elif first != value:
            first += " …"
        shown.append(f"{key}={first}" if value in ("true", "false") else f'{key}="{first}"')  # a flag, as code writes it
    lines, indent = [f"{tool}("], " " * (len(tool) + 1)
    for i, arg in enumerate(shown):
        piece = arg + ("," if i < len(shown) - 1 else ")")
        if lines[-1].endswith("("):
            lines[-1] += piece
        elif len(lines[-1]) + 1 + len(piece) <= 100:
            lines[-1] += " " + piece
        else:
            lines.append(indent + piece)
    return "\n".join(lines) + ("" if shown else ")")


def agent_text(records: dict[str, dict], spec: str) -> str:
    calls = []
    for token in spec.split():
        label, opts = options(token)
        record = records[label]
        answer = shown_output(record, opts)
        reply = "→ " + answer[0] + "".join("\n  " + line for line in answer[1:])
        calls.append(call_text(record["args"]) + "\n" + reply)
    return tidy("\n\n".join(calls))


def quote(value: str) -> str:
    if re.fullmatch(r"[\w@%+=:,./-]+", value):
        return value
    if not re.search(r'["$`\\!]', value):
        return f'"{value}"'
    if "'" not in value:
        return f"'{value}'"
    return shlex.quote(value)


def typed_text(records: dict[str, dict], spec: str) -> str:
    """The agent's calls as `hive mcp --call` commands, each line under 100 columns where it can be.

    A call the example made inside a folder of its own (a repository) is typed there.
    """
    commands, here = [], None
    for token in spec.split():
        record = records[options(token)[0]]
        cwd = record.get("cwd", "")
        # /tmp is /private/tmp on macOS, hence resolve(); the top folder is where every call starts
        inside = Path(cwd).resolve() if cwd else WORK.resolve()
        if inside != WORK.resolve() and inside.is_relative_to(WORK.resolve()) and cwd != here:
            commands.append(f"cd {cwd}")
            here = cwd
        tool, *pairs = record["args"]
        words = ["hive", "mcp", "--call", tool]
        for pair in pairs:
            key, _, value = pair.partition("=")
            words.append(f"{key}={quote(value)}")
        lines = [words[0]]
        for word in words[1:]:
            if len(lines[-1].rsplit("\n", 1)[-1]) + 1 + len(word.split("\n", 1)[0]) > 100:
                lines[-1] += " \\"
                lines.append("  " + word)
            else:
                lines[-1] += " " + word
        commands.append("\n".join(lines))
    return tidy("\n".join(commands))


def fill(spec_guide: Guide, guide: str, records: dict[str, dict]) -> tuple[str, dict[int, list[str]]]:
    """The guide with every marked block filled in, and which bash block shows which steps."""
    shows: dict[int, list[str]] = {}  # index of a bash block → the labels shown after it

    def replace(match: re.Match[str]) -> str:
        kind, spec, fence, _ = match.groups()
        if kind == "run":
            return match.group(0)
        text = {"out": out_text, "agent": agent_text, "typealong": typed_text}[kind](records, spec)
        if kind == "out":
            before = guide[: match.start()]
            fences = list(FENCED.finditer(before))
            run_here = fences and re.search(r"<!-- run: [^>]*-->\s*$", before[: fences[-1].start()])
            if fences and fences[-1].group(1) == "bash" and not before[fences[-1].end():].strip() and not run_here:
                shows[len(BASH_BLOCK.findall(before)) - 1] = [options(t)[0] for t in spec.split()]
        return f"<!-- {kind}: {spec} -->\n{fence}{text}\n```"

    for match in MARKER.finditer(guide):
        if match.group(1) == "run":
            records[match.group(2).strip()] = run_block(spec_guide, match.group(2).strip(), match.group(4))
    return MARKER.sub(replace, guide), shows


# ── checking the guide ───────────────────────────────────────────────────────

AGENT_ENV = {"CLAUDECODE", "AI_AGENT"}

# Lines that set up the reader's machine rather than use Hive
SETUP = re.compile(r"^(uv tool install|claude mcp add|examples/\w+\.sh|export HIVE_HOME|eval )")

# Every `hive` the guide types goes through this, which notes what it was given
SHIM = r'''
hive() {
  local body="" args=("$@") a
  for a in "$@"; do [[ "$a" == "-" ]] && body=$(cat); done
  python3 -c 'import json, os, sys; print(json.dumps({"block": int(os.environ["BLOCK"]), "home": os.environ.get("HIVE_HOME", ""), "args": sys.argv[2:], "stdin": sys.argv[1]}))' "$body" "${args[@]}" >> "$HIVE_TYPED"
  if [[ -n "$body" ]]; then printf '%s\n' "$body" | command hive "${args[@]}"; else command hive "${args[@]}"; fi
}
'''


def check(spec_guide: Guide, guide: str, shows: dict[int, list[str]], records: dict[str, dict]) -> list[str]:
    """Type every bash block of the guide into an empty home; what went wrong."""
    home = Path(tempfile.mkdtemp(prefix="hive-guide-"))
    shutil.copytree(ROOT / "examples" / "files", home, dirs_exist_ok=True)   # what the guide attaches
    typed = home / "typed.jsonl"
    script = [SHIM]
    before: list[str] = []  # the pages before it, typed first and not compared
    name = spec_guide.after
    while name:
        before.insert(0, (ROOT / "docs" / GUIDES[name].doc).read_text(encoding="utf-8"))
        name = GUIDES[name].after
    for page in before:
        for block in BASH_BLOCK.findall(page):
            lines = [line for line in block.splitlines() if not SETUP.match(line)]
            body = "\n".join(lines)
            script.append("export BLOCK=-1\n" + body)
    for i, block in enumerate(BASH_BLOCK.findall(guide)):
        lines = [line for line in block.splitlines() if not SETUP.match(line)]
        body = "\n".join(lines)
        script.append(f'export BLOCK={i}; echo "@@{i}@@"; echo "@@{i}@@" >&2\n{body}')
    # A person types the guide (an agent's shell would take them for the agent); its tool calls are the agent's
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HIVE_", "GIT_")) and k not in AGENT_ENV}
    env.update(HOME=str(home), HIVE_TYPED=str(typed), HIVE_TRIGGER="human:you", **GIT)
    result = subprocess.run(["bash", "-c", "\n".join(script)], env=env, cwd=home, text=True, capture_output=True)
    problems = []
    # A refusal the guide shows on purpose (writing the same note twice) is not a problem
    shown = {r["output"][:40] for label in sum(shows.values(), []) for r in [records[label]]}
    for line in result.stderr.splitlines():
        if line.startswith("✗") and line[:40] in shown:
            continue
        if line.startswith("✗") or "Traceback" in line or "command not found" in line or "syntax error" in line:
            problems.append(f"error while typing the guide: {line}")
    refused = {records[label]["output"][:40] for label in records if records[label].get("refused")}
    problems += [f"an agent call failed: {line}" for line in result.stdout.splitlines()
                 if line.startswith("error:") and line[:40] not in refused]
    if spec_guide.final not in result.stdout:
        problems.append(f"typing the guide never reached {spec_guide.final!r}; the last output was:\n{result.stdout[-600:]}")

    # The commands a block shows output for are the example's steps, one for one
    def same(args: list[str], stdin: str | None, where: Path) -> tuple:
        text = json.dumps(args).replace(str(where), "<home>")
        return text, (stdin or "").rstrip("\n").replace(str(where), "<home>")

    by_block: dict[int, list[dict]] = {}
    for line in typed.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        by_block.setdefault(entry["block"], []).append(entry)
    for block, labels in shows.items():
        entries = by_block.get(block, [])
        steps = [records[label] for label in labels if records[label]["kind"] != "sh"]   # only `hive` is noted
        if len(entries) != len(steps):
            problems.append(f"bash block {block}: {len(entries)} commands, but output shown for {labels}")
            continue
        for entry, step in zip(entries, steps, strict=True):
            typed_args = entry["args"][2:] if entry["args"][:2] == ["mcp", "--call"] else entry["args"]
            if same(typed_args, entry["stdin"], home) != same(step["args"], step.get("stdin"), WORK):
                problems.append(f"bash block {block}: the guide types\n  hive {shlex.join(entry['args'])}\n"
                                f"but step {step['label']!r} of the example is\n  hive {shlex.join(step['args'])}")
    shutil.rmtree(home, ignore_errors=True)
    return problems


# ── pictures ─────────────────────────────────────────────────────────────────


# A picture of the page as a reader sees it: Playwright's Chromium on `hive serve`, its clock at the
# example's moment, then the steps a reader takes (a click, a key, words typed), given time to settle
SHOOT = """
import asyncio, base64, datetime, json, sys
from playwright.async_api import async_playwright
FRAME = '''<body style="margin:0;background:linear-gradient(#fff6de,#ecf0fa)"><div id="w" style="display:inline-block;
padding:48px"><div style="border-radius:14px;overflow:hidden;background:#fff;box-shadow:0 18px 50px rgba(40,40,60,.28)">
<div style="height:28px;background:#f3f3f5;border-bottom:1px solid #e2e2e6;display:flex;gap:8px;align-items:center;
padding-left:16px"><i style="width:10px;height:10px;border-radius:50%;background:#ff5f57"></i><i style="width:10px;
height:10px;border-radius:50%;background:#febc2e"></i><i style="width:10px;height:10px;border-radius:50%;
background:#28c840"></i></div><img src="data:image/png;base64,SHOT" style="display:block;width:WIDTHpx"></div></div>'''
async def step(page, line):
    verb, _, arg = line.partition(" ")
    if verb == "click": await page.click(arg)
    elif verb == "key": await page.keyboard.press(arg)
    elif verb == "type": await page.keyboard.type(arg, delay=20)
    elif verb == "hover": await page.hover(arg)
    elif verb == "scroll": await page.evaluate("([s, y]) => { document.querySelector(s).scrollTop = +y; }", arg.rsplit(" ", 1))
    elif verb == "wait": await page.wait_for_timeout(int(arg))
    else: raise SystemExit(f"no such step: {line}")
    await page.wait_for_timeout(700)
async def main(job):
    now = datetime.datetime.fromisoformat(job["now"].replace("Z", "+00:00"))
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--use-mock-keychain", "--password-store=basic"])
        for shot in job["shots"]:
            width, height = shot["size"]
            page = await browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=2,
                                          color_scheme="dark" if shot["dark"] else "light")
            await page.clock.install(time=now)
            await page.goto(job["url"])
            await page.wait_for_timeout(3500)
            await page.mouse.move(2, height - 2)
            for line in shot["steps"]:
                await step(page, line)
            await page.wait_for_timeout(1200)
            if not shot["framed"]:
                await page.screenshot(path=shot["out"])
            else:  # the README's picture: in a window, on a soft background
                picture = base64.b64encode(await page.screenshot()).decode()
                await page.set_viewport_size({"width": width + 100, "height": height + 140})
                await page.set_content(FRAME.replace("SHOT", picture).replace("WIDTH", str(width)))
                await page.locator("#w").screenshot(path=shot["out"])
            await page.close()
        await browser.close()
asyncio.run(main(json.load(sys.stdin)))
"""


PLAYWRIGHT = "playwright==1.58.0"  # draws with Chromium 1208: `playwright install chromium` fetches it once


def screenshots(guide: Guide) -> None:
    """The guide's pictures, each from its example as it was at one moment, as a reader would see it."""
    for snap in dict.fromkeys(shot.snap for shot in guide.shots):
        moment = SNAPS / snap
        hive = moment / Path(guide.dest, guide.hive).name
        if not hive.is_dir():
            raise SystemExit(f"no picture from {snap!r}: examples/{guide.script} takes no such snap")
        at = (moment / "now").read_text(encoding="utf-8").strip() or "2026-01-01T09:00:00Z"
        later = (datetime.fromisoformat(at.replace("Z", "+00:00")) + timedelta(hours=1)).isoformat()
        env = {**os.environ, **GIT, "HIVE_CACHE": str(moment / "cache"), "HIVE_CONFIG": str(WORK / "hives.yaml"),
               "HIVE_NOW": later.replace("+00:00", "Z"), "HIVE_TRIGGER": "human:you"}
        env.pop("HIVE_HOME", None)
        serving = subprocess.Popen(["hive", "--hive", str(hive), "serve", "--port", "0", "--no-open"], cwd=moment, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            address = ""
            while not address and (line := serving.stdout.readline() if serving.stdout else ""):
                address = (re.findall(r"http://127\.0\.0\.1:\d+/\S+", line) or [""])[0]
            if not address:
                raise SystemExit("hive serve did not say where it listens")
            shots = [shot for shot in guide.shots if shot.snap == snap]
            job = {"url": address, "now": later, "shots": [
                {"out": str(IMAGES / f"{shot.name}.png"), "steps": shot.steps, "framed": shot.framed,
                 "size": shot.size, "dark": shot.dark} for shot in shots]}
            done = subprocess.run(["uv", "run", "--quiet", "--with", PLAYWRIGHT, "python", "-c", SHOOT],
                                  input=json.dumps(job), capture_output=True, text=True, timeout=600)
            if done.returncode:
                raise SystemExit(f"no pictures from {snap!r}:\n{done.stderr.strip()[-2000:]}")
            for shot in shots:
                print(f"retook {IMAGES / (shot.name + '.png')}")
        finally:
            serving.terminate()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("guides", nargs="*", choices=[*GUIDES, []], help="which guides (default: all)")
    parser.add_argument("--check", action="store_true", help="type the guide's commands and compare")
    parser.add_argument("--screenshots", action="store_true", help="retake the pictures, from the example just built")
    args = parser.parse_args()

    failed = False
    for name in args.guides or list(GUIDES):
        guide = GUIDES[name]
        path = ROOT / "docs" / guide.doc
        records = build(guide)
        text, shows = fill(guide, path.read_text(encoding="utf-8"), records)
        path.write_text(text, encoding="utf-8")
        print(f"wrote docs/{guide.doc}: {len(MARKER.findall(text))} blocks from {len(records)} steps")
        # pages that share an example show its steps between them
        pages = [text] + [(ROOT / "docs" / other.doc).read_text(encoding="utf-8")
                          for other in GUIDES.values() if other.script == guide.script and other is not guide]
        shown = {options(token)[0] for page in pages for _, spec, _, _ in MARKER.findall(page) for token in spec.split()}
        unused = [label for label, record in records.items() if record["kind"] in ("do", "agent") and label not in shown]
        if unused:
            print(f"  steps the guide does not show: {', '.join(unused)}")
        if args.screenshots:
            screenshots(guide)
        if args.check:
            problems = check(guide, text, shows, records)
            for problem in problems:
                print(problem, file=sys.stderr)
            failed = failed or bool(problems)
            if not problems:
                start = f"after the pages before it ({guide.after} and earlier)" if guide.after else "from an empty home"
                print(f"  checked: its commands run {start}, match the example, and reach {guide.final!r}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
