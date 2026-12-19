<div align="center">

<img src="docs/img/banner.png" alt="Hive: one memory for you and all your AI agents" width="800">

**One memory for you and all your AI agents. It shows you when the reasons change.**<br>
You, your team, and Claude Code, ChatGPT or Codex all read and write the same hive.<br>
Free and open source, and it runs on your machine.

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#project-status)
[![MCP server](https://img.shields.io/badge/MCP-server-8A2BE2.svg)](docs/REFERENCE.md)

**[Website](https://gethive.peponnet.fr/)** · **[Try the demo](https://tryhive.peponnet.fr)** · [How Hive works](docs/learn/how-it-works.md) · [Learn Hive](docs/learn/1-start.md) · [For developers](docs/DEVELOPERS.md) · [Guide](docs/GUIDE.md) · [Cheat sheet](docs/CHEATSHEET.md) · [Reference](docs/REFERENCE.md)

<br>

<img src="docs/img/hero.png" alt="Hive in the browser, on Home: the hive as one bubble per topic, what is to review, to do and to read, and what needs your attention: a decision whose source, a friend's note, changed">

</div>

## Why Hive

Claude and ChatGPT each remember on their own, and neither notices when what it remembers stops
being true. Hive is one memory for all of them and for you, in Markdown files you control. What
you find, decide and learn stays there across conversations, assistants and people.

- **One memory, every assistant.** Claude Code on your laptop, ChatGPT on your phone, Codex in
  your terminal: they all read and write the same hive, and so do the people you share it with.
- **What, why, and by whom.** Each note says where it came from and who wrote it: you, a teammate
  or an agent. Decisions keep their reasons, and what was tried and ruled out stays.
- **It shows what changed.** When something a decision is based on changes, Hive shows what it
  was, what it is now, and which decisions rest on it: to you, and to the next agent that reads
  them. Why that matters:
  [agents given an out-of-date note were wrong 40 times out of 40](docs/articles/stale-memory.md).

### One date changes. Two plans to review.

You're moving house. You save the moving day, then two plans based on it: the movers' booking and
the parking permit for their van. Later, the moving day changes.

Hive shows you both plans, because they're based on the date you changed. You review each one,
update what needs updating, and carry on. The next assistant you talk to reads the new date, the
decisions and what's left to do from the same hive: nothing to explain again.

**Working in a codebase?** It is the same with a decision instead of a date: after an incident, access tokens go from 60 minutes to 15,
and Hive shows the next agent that opens the web repository that its renewal timer was based on the old lifetime.
[Hive for coding agents](docs/DEVELOPERS.md) follows that fix across two repositories, with every output real.

### Start with anything worth keeping

Save an idea, a useful link or something to do. Add where it came from when that matters. Base a
decision on what it depends on when you want to know if that changes. There is no required
workflow: a single note is a good start. [Learn Hive](docs/learn/1-start.md) walks through the move
in four short pages.

## Quick start

**Just looking?** [Try the demo](https://tryhive.peponnet.fr): a hive of your own in the browser, with no account, that you
can connect to ChatGPT or Claude. It starts with two examples, a house move and a team's sign-in tokens. The first visit can take a minute or two to start. Nothing in it is kept, so put nothing
private there.

**1. Install it**, your way. Either one keeps Hive running, and comes back after a restart.

<table>
<tr>
<th width="50%">On your machine</th>
<th width="50%">In Docker</th>
</tr>
<tr>
<td valign="top">

You need [uv](https://docs.astral.sh/uv/) and git, on macOS or Linux.

```bash
uv tool install \
  "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"
hive init
hive serve --install
```

A service (launchd on macOS, systemd on Linux), started at login. Your hive is in `~/.hive`. `hive` not
found? `uv tool update-shell`, then open a new terminal.

</td>
<td valign="top">

You need Docker.

```bash
docker run -d --name hive --restart unless-stopped \
  -p 127.0.0.1:8800:8800 -v hive-data:/data \
  ghcr.io/cyrilpeponnet/hive
curl -fsSL https://raw.githubusercontent.com/CyrilPeponnet/hive/main/docker/hive \
  --create-dirs -o ~/.local/bin/hive && chmod +x ~/.local/bin/hive
```

The `curl` line gives you the `hive` command, which runs in the container (one or the other: both are
`hive`). Your hive is in the volume `hive-data`. [More](docs/DOCKER.md)

</td>
</tr>
</table>

From here on, everything is the same.

**2. Open it**

```bash
hive open
```

**3. Give your assistant the tools**

```bash
claude mcp add --scope user hive -- hive mcp
```

Claude Desktop, Cursor, claude.ai, ChatGPT: see [Connect your assistants](docs/AGENTS.md).

**4. Ask your assistant**: *"Plan a weekend in Kyoto and keep what you find in my hive."* Watch the page fill in.

### Where next

| I want to… | Read |
|---|---|
| Learn Hive in ten minutes | [Learn Hive](docs/learn/1-start.md) |
| Use it with a coding agent, across repositories | [Hive for coding agents](docs/DEVELOPERS.md) |
| Connect Claude Desktop, Cursor, claude.ai or ChatGPT | [Connect your assistants](docs/AGENTS.md) |
| Run it in Docker | [Hive in Docker](docs/DOCKER.md) |
| Use my hives from claude.ai or ChatGPT, and share them | [Put Hive online, safely](docs/OUTSIDE.md) |
| Decide who reaches which hive and which tools, and what each assistant may do | [Manage: who can use what](docs/MANAGE.md) |
| Keep my hives on GitHub | [Sync with GitHub](docs/GITHUB.md) |
| See every command | [Cheat sheet](docs/CHEATSHEET.md) |

## A taste

Everything your assistant does, you can do from a terminal:

```bash
hive add https://smart-ex.jp/en/ trip/getting-around/            # a page to read
hive add "Rail pass or single tickets?" @todo getting-around/      # a to-do; topics take shortcuts
hive add "Single tickets cost ¥51,000 each" getting-around/ --source smart-ex
hive done "rail pass" "Single tickets" --based-on "single tickets cost"   # decided, with why

hive                               # Home: what is to review, since you were here, each topic
hive list trip/getting-around/     # the topic: to review, to do, to read, decisions, findings
hive review                        # what is to review after a change, then what to clean up
hive keep a176 "still the bus"     # it is still true: kept, with what you checked
hive undo                          # take back your last change, as a new commit
```

Tab completes commands and topics: `eval "$(hive completion zsh)"` in your `~/.zshrc`.

A topic, as `hive list` shows it, after an assistant read the pages and settled the rail pass:

```
trip/getting-around/ — No rail pass: single tickets on smartEX, about ¥51,000 each against ¥80,000.…
To do        ○ Book the four shinkansen legs on smartEX, each one month before [7a79] ← Rail pass o…
Decisions    Rail pass or single tickets, for Tokyo → Kyoto → Hiroshima → Osaka → Tokyo? [e089] ← S…
Findings     A 14-day Japan Rail Pass costs ¥80,000 per adult, a 7-day one ¥50,000 (prices s… [404f…
             Single tickets for our route cost about ¥51,000 each; the pass we would need co… [b804…
             smartEX sells Tokaido and Sanyo shinkansen seats online in English, from one mo… [2c26…
Done         ✓ Read: japan-guide.com [2a3e] → found: A 14-day Japan Rail Pass costs ¥80,000 per adu…
             ✓ Read: Japan Rail Pass (official) [10b2] → found: A 14-day Japan Rail Pass costs ¥80,…
             ✓ Read: smartEX: shinkansen tickets online [8bd6] → found: smartEX sells Tokaido and S…
```

And weeks later, when a friend's note the arrival plan is based on changes in her own hive:

```
$ hive review --diff
To review · 2
  ! Getting to the hotel on arrival [a176] source changed: hive-trip-mika: tokyo/haneda-late-arrival
      -- The limousine bus to Shinjuku runs until 23:30 and drops you at the big hotels.
      +- Since November the last limousine bus to Shinjuku leaves at **22:45**.
  ⏱ Sam prefers a ryokan to a hotel for the Kyoto nights [22a6] getting old: written 3 months ago
```

[Learn Hive](docs/learn/1-start.md) starts from an empty hive, in four short pages.

## In the browser

`hive serve` shows the same hive, live as you and your assistants write. It opens on *Home*: what
needs your attention (one entry per change, with what it affects), what came of the work since you were
here (decisions, finished to-dos and their results, leads ruled out), and where each topic stands. *To review*
lists each note whose source changed or that is getting old, with why under it: *Still applies*
records that you checked it, *Update note* edits it with the change in view, *Later* sets it aside until a
date, saying why (on a note only getting old, why is optional), *Leave for now* moves on and writes nothing. Each topic has its
summary and its history; *Focus* shows one item with its source, what it is based on and what uses
it; the *Map*, the whole hive, one bubble per topic. Add, close, link and delete from the page, and
undo any of it from the note it leaves; with `hive hives`, switch between your hives from its top
left. A note opens on the right, at the bottom or in the middle, as you choose.

<img src="docs/img/guide-to-review.png" alt="To review in the browser: a decision whose source changed, a finding getting old, each with Still applies and Update note">

The [guide](docs/GUIDE.md#see-it-in-the-browser) shows every screen.

## How it works

<img src="docs/img/how-it-works.svg" alt="How Hive works: you in a terminal, your assistants over MCP and you in the browser all write to one hive, a git repository of markdown files with notes, findings, decisions, to-dos and pages to read. Hive watches each source; when a file, a line of code or a note in another hive changes, or a note gets old, every note based on it is to review with the diff, until someone keeps it or updates it." width="800">

<table>
<tr>
<td width="50%" valign="top">

**One verb writes.** `hive add` takes text, a URL, a `topic/` and `@tags`, in any order.
What you wrote decides what it is: a note, a finding, a decision, a to-do, a page to read.

</td>
<td width="50%" valign="top">

**It knows what is based on what.** A finding names its source, a decision what it is based on, a
note about code the file it read. When one of them changes, whatever is based on it is *to review*,
with the diff.

</td>
</tr>
<tr>
<td valign="top">

**Built for assistants.** Your assistants get the same verbs over MCP. Every write is signed with
who made it, and shows "New from" the assistant until you keep it.

</td>
<td valign="top">

**Plain files in git.** One markdown file per item, in the [Open Knowledge Format][okf], folders for topics. Edit them in any
editor; `git log` is the history of why things changed.

</td>
</tr>
</table>

What you write decides what it is:

| You write | It is | Closed by |
| --------- | ----- | --------- |
| Text | A **note** | Edited or replaced, never closed |
| Text and `--source` | A **finding** | Edited or replaced |
| Text and `--based-on` | A **decision** | Replaced by a new decision, based on what it is based on |
| `@todo` | A **to-do** | `hive done`, with what came of it; `--based-on` makes it a decision; `--ruled-out` rules it out |
| A URL alone | A **to-do to read it** | `hive done` with what it said: it becomes a finding from that URL |
| A URL and text | A **finding** from that URL | Edited or replaced |

## Features

| Feature | What it gives you |
| ------- | ----------------- |
| Topics | Folders with a summary; shortcuts (`t/k/`), near misses refused, the inbox for the rest |
| Inferred kinds | Note, finding, decision, to-do: from what you wrote, never declared |
| Source and based on | Pinned to the version read; a change puts what is based on it to review, and what comes after that is folded under it |
| Files as sources | A note citing `src/pricing.py:14` is to review when that line changes; `src/pricing.py` alone, when the file does |
| Review | `hive review`: *To review*, then *Clean up*; `hive keep ITEM "note"` keeps it, `--snapshot` makes it true then; exit 1 while something is to review |
| Undo | `hive undo` takes back your last change, or the one named, as a new commit; refused while a later change holds its files |
| Assistants over MCP | Fourteen tools, the same verbs; every write signed with the assistant's name, "New from" it until a person keeps it |
| Session context | `hive context`: what is pinned, what is to review and the topic, within a budget, cut from the bottom |
| `hive use` | A folder of code sends its work to a topic (`.hive.yaml`), for you and for assistants there |
| The browser | `hive serve`: the same pages, linked, with each topic's History, Focus and the Map, live as assistants commit; To review asks if each still applies, or updates it; ⌘K goes to a note, a topic or another hive |
| Sharing | `hive sync`: clones of a hive merge item by item, with nothing to resolve by hand; in the browser, Sync now or every few minutes, and a git remote added there; with GitHub through your SSH key or a GitHub App ([guide](docs/GITHUB.md)) |
| Other hives | Base a note on an item in someone else's hive by its URL, or `mika:tokyo/x` once listed in `hive hives`; told when it changes over there; the browser switches between your hives |
| From outside | `hive serve --public URL`: assistants anywhere sign in with OAuth, people with a passkey; one address, `URL/mcp`, for every hive each may reach, shared to read or write, and toolboxes (MCP servers on your machine) tool by tool, from *Manage* in the page ([guide](docs/OUTSIDE.md)) |
| Docker | `ghcr.io/cyrilpeponnet/hive`, with a `hive` command that runs in it, assistants included ([guide](docs/DOCKER.md)) |
| Plain files | OKF markdown, one file per item; edit them in any editor, and the next write commits your edits |

## Project status

Hive is **alpha** (0.13, see the [changelog](CHANGELOG.md)). Topics, inferred kinds, change tracking, review, undo, the MCP server and the
browser view are built and tested. The file format is OKF and stable; the commands may still
change before 1.0.

## Documentation

| Document | Read it for |
| -------- | ----------- |
| [Hive, explained by Hive](docs/HIVE-BY-HIVE.md) | One page, which is itself a hive |
| [Learn Hive](docs/learn/1-start.md) | Four short pages, one story (moving house), with your assistant doing the legwork |
| [docs/GUIDE.md](docs/GUIDE.md) | A trip planned with an assistant over three months, every feature with real output |
| [docs/DEVELOPERS.md](docs/DEVELOPERS.md) | A security fix across two repositories, with coding agents: research, the build, an incident, the next session |
| [docs/AGENTS.md](docs/AGENTS.md) | Connect your assistants: on this machine in one command, or from anywhere with a passkey |
| [docs/DOCKER.md](docs/DOCKER.md) | Hive in Docker: the `hive` command, your assistants, your data, online |
| [docs/OUTSIDE.md](docs/OUTSIDE.md) | Put Hive online, safely: assistants anywhere, people by passkey, behind a proxy |
| [docs/MANAGE.md](docs/MANAGE.md) | Manage: people, groups, hives, toolboxes and assistants, with the same from a terminal |
| [docs/GITHUB.md](docs/GITHUB.md) | Sync with GitHub as a GitHub App: no SSH key or personal token on a server |
| [docs/CHEATSHEET.md](docs/CHEATSHEET.md) | Every command on one page |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Everything in detail: commands, tools, files, settings |

## Development

```bash
uv pip install -e ".[dev,mcp]"
pytest
ruff check .
python3 docs/build_guide.py --check   # every guide's output regenerated from its example, then checked
uv run --with playwright python docs/outside_shots.py   # the pictures of docs/OUTSIDE.md, docs/MANAGE.md and docs/GITHUB.md, from made-up hives
docker build -t hive .                # the image: Dockerfile, docker/
```

CI runs all of it on each push to main and each pull request (lint, the tests on Linux and macOS with
Python 3.12 and 3.13, the guides, the image started once). A tag `vX.Y.Z`, the version in `pyproject.toml`,
publishes the image to `ghcr.io/cyrilpeponnet/hive` for amd64 and arm64.

The commands in the guides are written by hand; everything they print is generated from the
examples in `examples/`, so the guides cannot drift from what Hive does. `--screenshots` retakes
their pictures from the same examples. Design notes, the history of how Hive came to be as it is,
are in [docs/design/](docs/design/).

## License

[MIT](LICENSE). The libraries the browser view draws maps with are listed, with their licences, in
[hive/web/static/LICENSES.md](hive/web/static/LICENSES.md).

[okf]: https://github.com/open-knowledge-format/open-knowledge-format
