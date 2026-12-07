<div align="center">

<img src="docs/img/banner.png" alt="Hive: a notebook you share with your agents" width="800">

**A notebook you share with your AI agents.**<br>
Notes, findings, decisions and to-dos in plain markdown, kept in git, outside any one conversation,
and told when what they rest on changes.

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#project-status)
[![MCP server](https://img.shields.io/badge/MCP-server-8A2BE2.svg)](docs/REFERENCE.md)

[Learn Hive](docs/learn/1-start.md) · [Guide](docs/GUIDE.md) · [Cheat sheet](docs/CHEATSHEET.md) · [Reference](docs/REFERENCE.md)

<br>

<img src="docs/img/hero.png" alt="Hive in the browser: every topic as a bubble, and a decision to review because a friend's note it is based on changed">

</div>

## Why Hive

Agents forget everything between sessions, and so do we, more slowly. The same thing gets
researched twice, a lead that went nowhere gets tried again, and a decision outlives the fact it
was built on.

Hive is one place where you and your agents write it down, and it keeps track of what rests on
what. An agent with an empty context, or you three weeks later, sees where things stand, what is
left to do and what was already tried, with why.

<table>
<tr>
<td width="50%" valign="top">

**One verb writes.** `hive add` takes text, a URL, a `topic/` and `@tags`, in any order.
What you wrote decides what it is: a note, a finding, a decision, a to-do, a page to read.

</td>
<td width="50%" valign="top">

**It knows what rests on what.** A finding names its source, a decision its reasons, a
note about code the file it read. When one of them changes, whatever rests on it is *to check*,
with the diff.

</td>
</tr>
<tr>
<td valign="top">

**Built for agents.** Your agents get the same verbs over MCP. Every write is signed with
who made it, and stays "not checked by you yet" until you look.

</td>
<td valign="top">

**Plain files in git.** One markdown file per item, in the [Open Knowledge Format][okf], folders for topics. Edit them in any
editor; `git log` is the history of why things changed.

</td>
</tr>
</table>

## Quick start

**Requirements:** Python 3.12+ and git. Try it first, without installing anything:

```bash
uvx --from "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive" hive --help
```

Then install it:

```bash
uv tool install "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"   # or pipx, or pip
hive init                                  # creates ~/.hive (or $HIVE_HOME, or --hive PATH)
claude mcp add --scope user hive -- hive mcp   # give your agents the tools (any MCP client works)
eval "$(hive completion zsh)"              # optional, in ~/.zshrc: Tab completes commands and topics
```

Then, from a terminal:

```bash
hive add https://smart-ex.jp/en/ trip/getting-around/            # a page to read
hive add "Rail pass or single tickets?" @todo getting-around/      # a to-do; topics take shortcuts
hive add "Single tickets cost ¥51,000 each" getting-around/ --source smart-ex
hive done "rail pass" "Single tickets" --reason "single tickets cost"   # decided, with why

hive                               # where we are: what needs you, since you were here, each topic
hive list trip/getting-around/     # the topic: what needs you, to do, to read, decisions, findings
hive check                         # what is to check after a change, then what to tidy up
hive serve                         # the same, in the browser, live
```

To keep the browser one click away, run it as a service, at login and whenever it stops
(launchd on macOS, systemd on Linux), at an address that stays the same:

```bash
hive serve --install               # then hive open, or bookmark the address it prints
```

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

And weeks later, when a friend's note the arrival plan rests on changes in her own hive:

```
$ hive check --diff
Needs you
  ! Getting to the hotel on arrival [a176] to check: hive-trip-mika: tokyo/haneda-late-arrival changed
      -- The limousine bus to Shinjuku runs until 23:30 and drops you at the big hotels.
      +- Since November the last limousine bus to Shinjuku leaves at **22:45**.
  ⏱ Sam prefers a ryokan to a hotel for the Kyoto nights [22a6] is to refresh
```

[Learn Hive](docs/learn/1-start.md) starts from an empty notebook, in four short pages.

## In the browser

`hive serve` shows the same hive, live as you and your agents write. It opens on *Where we are*: a
dashboard of what is to review, what changed since you were here, and a card per topic. *To review*
lists each note whose source changed or that is getting old, with why under it, and asks *Still
true?*: **Keep** it in one click, or **Update** it, with the change in view. Each topic has its
summary and its history; *Focus* shows one item with its source, what it is based on and what uses
it; the *Map*, the whole hive, one bubble per topic. Add, close, link and delete from the page, and
undo most of it from the note it leaves; with `hive hives`, switch between your hives from its top
left.

<img src="docs/img/needs-review.png" alt="To review in the browser: a decision whose source changed, a finding getting old, each asking Still true?">

## How it works

```
   you, in a terminal          your agents, over MCP         you, in the browser
   hive add · list · done      hive_add · hive_list · …      hive serve (live)
            │                           │                            │
            └───────────────────────────┼────────────────────────────┘
                                        ▼
┌───────────────────────────────────────────────────────────────────────────┐
│ THE HIVE: a git repository of markdown files, one folder per topic        │
│ notes · findings · decisions · to-dos · who wrote what, and why           │
└──────────────────────────────────────┬────────────────────────────────────┘
                                       │ something an item rests on changes
                                       ▼
                     hive check: what needs you, with the diff,  
                     until someone checks it and records why it holds
```

| You write | It is | Closed by |
| --------- | ----- | --------- |
| Text | A **note** | Edited or replaced, never closed |
| Text and `--source` | A **finding** | Edited or replaced |
| Text and `--reason` | A **decision** | Replaced by a new decision, with its own reasons |
| `@todo` | A **to-do** | `hive done`, with what came of it; `--reason` makes it a decision; `--ruled-out` rules it out |
| A URL alone | A **to-do to read it** | `hive done` with what it said: it becomes a finding from that URL |
| A URL and text | A **finding** from that URL | Edited or replaced |

## Features

| Feature | What it gives you |
| ------- | ----------------- |
| Topics | Folders with "where things stand"; shortcuts (`t/k/`), near misses refused, the inbox for the rest |
| Inferred kinds | Note, finding, decision, to-do: from what you wrote, never declared |
| From and because | Pinned to the version read; a change flags what rests on it, and what waits on that is folded under it |
| Files as sources | A note citing `src/pricing.py:14` is to check when that file changes |
| Check | `hive check`: *Needs you*, then *Tidy up*; `hive check ITEM "why"` records that you checked; exit 1 while something needs you |
| Agents over MCP | Twelve tools, the same verbs; every write signed with the agent's name, "not checked by you yet" until a person checks it |
| Session context | `hive context`: what is pinned, what needs you and the topic, within a budget, cut from the bottom |
| `hive use` | A folder of code sends its work to a topic (`.hive.yaml`), for you and for agents there |
| The browser | `hive serve`: the same pages, linked, with each topic's History, Focus and the Map, live as agents commit; To review asks Still true?, Keep or Update |
| Other hives | Rest on an item in someone else's hive by its URL, or `mika:tokyo/x` once listed in `hive hives`; told when it changes over there; the browser switches between your hives |
| Plain files | OKF markdown, one file per item; edit them in any editor, and the next write commits your edits |

## Project status

Hive is **alpha** (0.8, see the [changelog](CHANGELOG.md)). Topics, inferred kinds, change tracking, checks, the MCP server and the
browser view are built and tested. The file format is OKF and stable; the commands may still
change before 1.0.

## Documentation

| Document | Read it for |
| -------- | ----------- |
| [Hive, explained by Hive](docs/HIVE-BY-HIVE.md) | One page, which is itself a hive |
| [Learn Hive](docs/learn/1-start.md) | Four short pages, one story (moving house), with your assistant doing the legwork |
| [docs/GUIDE.md](docs/GUIDE.md) | A trip planned with an assistant over three months, every feature with real output |
| [docs/DEVELOPERS.md](docs/DEVELOPERS.md) | Research, a feature and a bug fix across two repositories, with coding agents |
| [docs/CHEATSHEET.md](docs/CHEATSHEET.md) | Every command on one page |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Everything in detail: commands, tools, files, settings |

## Development

```bash
uv pip install -e ".[dev,mcp]"
pytest
ruff check .
python3 docs/build_guide.py --check   # every guide's output regenerated from its example, then checked
```

The commands in the guides are written by hand; everything they print is generated from the
examples in `examples/`, so the guides cannot drift from what Hive does.

## License

[MIT](LICENSE). The libraries the browser view draws maps with are listed, with their licences, in
[hive/web/static/LICENSES.md](hive/web/static/LICENSES.md).

[okf]: https://github.com/open-knowledge-format/open-knowledge-format
