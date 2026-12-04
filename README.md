<div align="center">

<img src="docs/img/banner.png" alt="Hive: a notebook you share with your agents" width="800">

A notebook you share with your AI agents: notes, to-dos and links in plain markdown, kept in git,
outside any one conversation.

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)](#project-status)
[![MCP server](https://img.shields.io/badge/MCP-server-8A2BE2.svg)](docs/REFERENCE.md#agents)

[Learn Hive](docs/learn/1-start.md) · [Guide](docs/GUIDE.md) · [Cheat sheet](docs/CHEATSHEET.md) · [Reference](docs/REFERENCE.md)

</div>

---

## What it is

Agents forget everything between sessions, and so do we, more slowly. The same question gets
researched twice, a lead that went nowhere gets tried again, and a decision outlives the fact it
was built on.

Hive is one place where you and your agents write it down. An agent with an empty context, or you
three weeks later, can see what is known about a topic, what is left to do, and what was
already tried, with why. It also keeps track of what rests on what:

- **One verb writes.** `hive add` takes text, a URL and `@tags`, in any order. `@todo` makes a
  to-do; a URL makes a link. The first tag is the topic; the rest are tags of your own.
- **Everything has a parent.** A finding sits under the link it came from, a lead under the
  feature it explores. Nothing floats, so "was this picked up?" has an answer.
- **Dead ends are kept.** A lead that went nowhere is closed with the reason, so nobody tries it again.
- **Change propagation.** Record that a plan, or a project, relies on a note. When the note
  changes, whatever relies on it *needs review*, with the diff, until someone checks it and says so.
- **Plain files in git.** One markdown file per item, in the
  [Open Knowledge Format][okf]. `git log` is the history of why things changed.

<img src="docs/img/hero.png" alt="The whole hive in the browser: each topic a coloured area, its sections hung from it, its items from them">

## How it works

```
   you, in a terminal          your agents, over MCP         you, in the browser
   hive add · list · done      hive_add · hive_list · …      hive serve (live)
            │                           │                            │
            └───────────────────────────┼────────────────────────────┘
                                        ▼
┌───────────────────────────────────────────────────────────────────────────┐
│ THE HIVE: a git repository of markdown files, one folder per topic        │
│ notes · to-dos · links · tags · typed links · who wrote what, and why     │
└──────────────────────────────────────┬────────────────────────────────────┘
                                       │ a note something relies on changes
                                       ▼
                     hive review: what needs review, with the diff,
                     until someone checks it and records that they did
```

| Item | What it is | Closed by |
| ---- | ---------- | --------- |
| **Note** | A finding, a decision, a fact, with where it came from | Replaced or edited, never closed |
| **To-do** | Something left to do (`@todo`) | `hive done`, with what came of it, or `--dead-end`, with why |
| **Link** | A page to read (`@unread`) or one already read, saying what it found | `hive done`, or a note placed under it |

Every write is one commit that says who made it and why it is believed, so a person and an agent
can work on the same hive, and `git push` shares it with a team.

## Quick start

**Requirements:** Python 3.12+ and git.

```bash
uv tool install "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"   # or pipx, or pip
hive init                                  # creates ~/.hive (or $HIVE_HOME, or --hive PATH)
claude mcp add --scope user hive -- hive mcp   # give your agents the tools (any MCP client works)
```

Then, from a terminal:

```bash
hive add https://example.com/sliding-window "Read before the redesign" @rate-limiting @unread
hive add "Token bucket per tenant tested: fine up to 2k req/s" @rate-limiting --evidence "load test, 12 May"
hive add "Benchmark sliding window as an alternative" @todo @rate-limiting
hive done "benchmark sliding" "20% slower at p99; staying with token bucket"

hive list @rate-limiting    # the topic as an outline: to do first, links, notes, done
hive list @todo             # everything open, across topics
hive serve                  # the hive in the browser, live
```

A topic broken into features, leads and competitors, as `hive list` shows it:

```
@meeting-decisions
A decision log from meetings, linked to the Jira tickets it affects
Open: 1 to do · 1 unread

@feature 2
  · Extraction: find decisions in a transcript [b040] · 1 done · 1 dead end
    ← covers: otter.ai [7305]
    ✓ Can a model detect decisions reliably? [b3b7]
      → yes, about 0.8 F1 in two papers
    ✗ Work from audio directly? [2175]
      → every tool already exports text
  · Jira linking: decision ↔ ticket, both ways [6146] · 1 open
    ○ Does Jira's API allow back-links? [cf3c]

@competitor 2
  ↗ otter.ai — transcripts and summaries; action items, no decisions [7305]
  ↗ granola.ai unread [85ff]
```

[Learn Hive](docs/learn/1-start.md) starts from an empty notebook, in four short pages.

## Features

| Feature | What it gives you |
| ------- | ----------------- |
| [Topics, sections, labels](docs/REFERENCE.md#break-an-idea-into-parts) | The first tag is the topic; a tag within one topic is a section of it; one across topics is a label |
| [An outline per topic](docs/REFERENCE.md#commands) | `hive list @topic`: to-dos first, then links, notes and what was done, with what came of it |
| [Change propagation](docs/REFERENCE.md#dependencies) | `depends-on` pins what something relies on; a change flags it for review, with the diff |
| [Evidence files](docs/REFERENCE.md#dependencies) | A note citing `src/pricing.py:14-20` needs review when those lines change |
| [Agents over MCP](docs/REFERENCE.md#agents) | The same verbs as tools, compact output, each write signed with the agent's name |
| [Session context](docs/REFERENCE.md#agents) | `hive context`: what is out of date, what is pinned, and the map, under 4,000 characters |
| [The browser view](docs/REFERENCE.md#commands) | `hive serve`: a map one item at a time, the whole hive live, an Act panel that writes |
| [Other hives](docs/REFERENCE.md#an-item-in-another-hive) | Link to an item in someone else's hive by URL; told when it changes over there |
| [Hive in a repository](docs/REFERENCE.md#install) | `hive init --in-repo`: a hive in a folder, next to the code it is about |
| [Plain files](docs/REFERENCE.md#on-disk) | OKF markdown, one file per item; edit them in any editor, and the next write commits your edits |

## In the browser

`hive serve` follows the hive live: what an agent writes shows up as it commits, and the page can
add, close, edit and link items itself. Here a friend's note that the trip relies on has changed,
so the plan built on it needs review:

![Needs review: what changed, with the diff, and what relies on it](docs/img/needs-review.png)

## Project status

Hive is **alpha** (0.6). The notebook, tags, change propagation, the MCP server and the browser
view are built and tested. The file format is OKF and stable; the commands may still change before 1.0.

## Documentation

| Document | Read it for |
| -------- | ----------- |
| [Hive, explained by Hive](docs/HIVE-BY-HIVE.md) | One page, which is itself a hive |
| [Learn Hive](docs/learn/1-start.md) | Four short pages, one story (moving house), with your assistant doing the legwork |
| [docs/GUIDE.md](docs/GUIDE.md) | A trip planned with an assistant over three months, every feature with real output |
| [docs/DEVELOPERS.md](docs/DEVELOPERS.md) | Research, a feature and a bug fix across two repositories, with coding agents |
| [docs/CHEATSHEET.md](docs/CHEATSHEET.md) | Every command on one page |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Everything in detail: commands, tags, dependencies, agents, the files on disk |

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

[MIT](LICENSE). The libraries the browser view uses are listed, with their licences, in
[hive/static/LICENSES.md](hive/static/LICENSES.md).

[okf]: https://github.com/open-knowledge-format/open-knowledge-format
