# Hive

**A notebook you share with your AI agents.** Notes, to-dos and links in plain markdown, kept in
git, outside any one conversation. So an agent with an empty context, or you three weeks
later, can see what is known about a topic, what is left to do, and what was already tried.

![The whole hive in the browser: each topic a coloured area, its sections hung from it, its items from them](docs/img/hero.png)

## Why

Agents forget everything between sessions, and so do we, more slowly. The same question gets
researched twice, a lead that went nowhere gets tried again, and a decision outlives the fact it
was built on. Hive gives you and your agents one place to write it down, and keeps track of what
rests on what:

- **One verb writes.** `hive add` takes text, a URL and `@tags`, in any order. `@todo` makes a
  to-do; a URL makes a link. The first tag is the topic; the rest are tags of your own.
- **Everything has a parent.** A finding sits under the link it came from, a lead under the
  feature it explores. Nothing floats, so "was this picked up?" has an answer.
- **Dead ends are kept.** `hive done <todo> "why" --dead-end` closes a lead with the reason, so
  nobody tries it again.
- **Change propagation.** Record that a plan, or a project, relies on a note. When the note
  changes, whatever relies on it *needs review*, with the diff, until someone checks it and says so.
- **Plain files, in git.** One markdown file per item, in the
  [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format).
  `git log` is the history of why things changed; share a hive with `git push`.
- **For agents.** The same verbs as MCP tools, signed with the agent's name, and `hive context`
  to give an agent the map at the start of a session.

## A topic in thirty seconds

```bash
hive add https://example.com/sliding-window "Read before the redesign" @rate-limiting @unread
hive add "Token bucket per tenant tested: fine up to 2k req/s" @rate-limiting --evidence "load test, 12 May"
hive add "Benchmark sliding window as an alternative" @todo @rate-limiting
hive done "benchmark sliding" "20% slower at p99; staying with token bucket"

hive list @rate-limiting    # the topic as an outline: to do first, links, notes, done
hive list @todo             # everything open, across topics
hive serve                  # the hive in the browser, live
```

A topic laid out with features, leads and competitors, as `hive list` shows it:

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

## Install

Hive needs Python 3.12 or later and git.

```bash
uv tool install "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"   # or pipx, or pip
hive init                      # creates ~/.hive (or $HIVE_HOME, or --hive PATH)
```

Then give your agents the tools. With Claude Code (any MCP client works):

```bash
claude mcp add --scope user hive -- hive mcp
```

Run `hive` on its own to see where the hive stands and the everyday commands.

## In the browser

`hive serve` opens the hive in your browser: a map you move around one item at a time, and the
whole hive at once. It follows the hive live, so what an agent writes shows up as it commits, and
it can add, close, edit and link items itself. Here, a friend's note the trip relies on has
changed, so the plan built on it needs review:

![Needs review: what changed, with the diff, and what relies on it](docs/img/needs-review.png)

## Learn more

| | |
|---|---|
| [Hive, explained by Hive](docs/HIVE-BY-HIVE.md) | One page, which is itself a hive |
| [Learn Hive](docs/learn/1-start.md) | Four short pages, one story (moving house), with your assistant doing the legwork |
| [The guide](docs/GUIDE.md) | A trip planned with an assistant over three months, every feature with real output |
| [The developer guide](docs/DEVELOPERS.md) | Research, a feature and a bug fix across two repositories, with coding agents |
| [Cheat sheet](docs/CHEATSHEET.md) | Every command on one page |
| [Reference](docs/REFERENCE.md) | Everything, in detail: commands, tags, dependencies, agents, the files on disk |

## Status

Hive is young (0.6) and used daily by its author. The file format is stable (OKF); commands may
still change before 1.0.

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

MIT. The libraries the browser view uses are listed, with their licences, in
[hive/static/LICENSES.md](hive/static/LICENSES.md).
