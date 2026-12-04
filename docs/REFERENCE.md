# Hive reference

Everything Hive does, command by command. For a first look, see [the README](../README.md); to learn
it, [Learn Hive](learn/1-start.md) and [the guide](GUIDE.md); on one page, [the cheat sheet](CHEATSHEET.md).

A notebook you share with your agents. It lives outside any one conversation, so an agent
with an empty context — or you, three weeks later — can see what is known about a topic,
what is left to do, and what was already done.

```bash
hive add https://example.com/sliding-window "Read before the redesign" @rate-limiting @unread
hive add "Token bucket per tenant tested: fine up to 2k req/s" @rate-limiting --evidence "load test, 12 May"
hive add "Benchmark sliding window as an alternative" @todo @rate-limiting
hive done "benchmark sliding" "20% slower at p99; staying with token bucket"

hive list @rate-limiting      # the topic as an outline: to do first, links, notes, done
hive list                     # every tag
hive list @todo               # everything open; @unread: every link still to read
```

## What it is, in one breath

- A **notebook** for you and your agents: notes, to-dos and links, written as markdown, each
  with `@tags` of your own. An item's first tag is its topic, where it lives; the others say
  what it is about.
- **Everything has a parent** — a tag, or the item it came from — so you can always see what was picked up.
- **It is a git repository of markdown files** (Open Knowledge Format), readable by any OKF tool; `git log` is the history of why things changed.
- **Change propagation**: record that a project relies on a piece of knowledge, and be told — with the diff — when it changes and needs review.
- **For agents**: the same verbs as MCP tools, plus `hive context` to put the map in front of an agent at the start of a session.

## Install

```bash
uv pip install -e ".[mcp]"     # or: pip install -e ".[mcp]"
hive init                      # creates ~/.hive (override with $HIVE_HOME or --hive)
```

**One verb writes.** `hive add` takes text, a URL and `@tags`, in any order. `@todo` makes it a
to-do; a URL makes it a link, named by its address. A link given text is read (the text says
what it found); with `@unread` it is kept to read later, and the text says why; a bare URL is
unread. Any other `@word` is yours, and the first one names the item's folder. With no tag, an
item goes to the topic you are on (see *Break an idea into parts*), the project's tag, or `@inbox`.

**Everything has a parent.** An item sits under its tag, or under the item it came from, with
`--under`:

```bash
hive add "Needs two Redis keys per tenant per window" --under example.com/sliding-window   # under the link
hive add "Check Redis memory at 10k tenants" @todo --under "two redis keys"   # under the finding
```

An item under another takes that parent's first tag, and only that one: a lead under a
`@feature` is in the same topic, but is not itself a feature.

That is what makes it a map, and it answers "was this picked up?" with no extra flag: an unread
link stays unread until something sits under it or it is marked done ("read; nothing new").
`hive edit <item> --under X` puts an item under another, `--top` takes it out from under it;
`hive tag <item> @x --remove @y` moves it to another topic; `hive drop` removes it, and
`hive drop @tag` removes the description of a tag nothing carries any more.

**An item can keep files of its own**, and be written in your editor:

```bash
hive add "Out Sat 3 April" @trip --attach booking-confirmation.pdf   # copied into the hive
hive edit dates                # in a terminal, with nothing else: change it in $EDITOR
hive add @trip                 # with no text: write it in $EDITOR
```

A kept file is versioned and shared with the item, counts as its source, and is listed by
`hive read` with where it is on disk (agents get the path too). Files go up to 10 MB
(`$HIVE_MAX_FILE_MB`); `hive edit <item> --detach <name>` lets one go.

Agents get the same verbs as tools (`hive_list`, `hive_add`, `hive_done`, and the rest, see
*Agents*) with one rule: look at `hive_list` before starting, and record the result when
finishing.

Nothing is written twice. A note that says what an existing note says, or a to-do that is
already on the list or already done, is refused, naming the one it repeats, so the next session
adds to that one instead (`hive edit`). `--new` writes it anyway (`new=true` for an agent). Two
items about different things are not mistaken for each other: different figures, or a short
to-do naming a different thing (*book the hotel in Kyoto*, *in Osaka*), are enough.

The same finding from another source is worth more than a second note: `--corroborate`
(`corroborate=true` for an agent) adds your evidence to the note it repeats, keeping the first, and
lists say how many sources an item has.

To catch up, ask what changed since a date, a span or an item, such as the last report:

```bash
hive list --since 7d
hive list @engines --since 'weekly report'   # added, done, edited, corroborated, moved, dropped
```

Agents ask the same with `hive_list(tags="@engines", since="…")`. It reads git history, so it sees
every change, including edits made by hand.

A topic that grew can be brought back to what a reader needs:

```bash
hive edit @heating "Going with GreenHeat: £6,400 after the grant, installed in May."   # where things stand
hive add "Quotes: GreenHeat £13,900, Comfort Energy £12,100, Ashby £15,800, before the grant" @heating \
  --replaces 'quote from greenheat' --replaces 'quote from comfort' --replaces 'quote from ashby'
hive usage heating               # what was shown and read lately, and what nobody looks at
```

- A tag's **description** comes first wherever the tag is: on its page, in the list of tags, and
  in an agent's brief. Its page says when items were added since it was written.
- A note that **replaces** others folds them in: they leave every list and brief, and stay
  readable with their history. Whatever relied on them is flagged to review against the new note,
  and `hive review <item> '…'` moves it there.
- **Usage** is kept outside the hive, in Hive's cache, so looking at an item is never a commit. It
  is a signal, not a rule: nothing goes because nobody read it.
- `hive batch -m '<why>' < changes.txt` runs several commands (one per line) as one commit, or
  none if any of them fails, and says which line. A quote left open goes on over the next lines,
  as in a shell, so a note can have several paragraphs. What relies on what can be recorded in it too
  (`link … --type depends-on`, `add … --link X:depends-on`): a pin cannot name the commit it is part
  of, so one more commit, right after, pins those dependencies to the batch's. Programs get the same
  with `hive.store.batch`.

Underneath, the hive is a git repository of markdown files, one folder per tag:

```
~/.hive/
  trip/dates.md            a note
  trip/tell-the-bank.md    a to-do
  getting-around/rail.md   a link
  _subjects/  _projects/  _files/      Hive's own bookkeeping (_subjects: tag descriptions)
  index.md                 what the hive is, and its tags
```

A hive can also be a folder of a larger repository, next to the code or data it is about:
`hive init --in-repo` in an empty folder of a repository (then `HIVE_HOME` set to it) makes it
one. Hive then stages, commits, restores and reads only that folder, so work in progress
elsewhere in the repository is never swept into a note's commit or undone by a failed batch, and
a note's evidence pins files of the same repository. `HIVE_HOME` must name that folder, not the
repository: a repository that only holds a hive in a folder (`notebook/`) is refused, and Hive
says which folder to use (`set HIVE_HOME=…/notebook`).

Each file says what it is in its frontmatter, including its short id, which never changes, so
moving an item to another tag moves its file and everything that links to it follows. The
files follow the [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format)
(see *On disk*), so any tool that reads OKF can read a hive.

For knowledge that several projects depend on, there is a second, optional layer: record
that a project relies on a node, and be told when that node changes (see *Dependencies*).

## Break an idea into parts

Tags are yours, so a topic can be laid out the way you think about it. An idea, its features,
the leads to explore under each feature, and the competitors, each with what it offers:

```bash
hive edit @meeting-decisions "A decision log from meetings, linked to the Jira tickets it affects"
hive add "Extraction: find decisions in a transcript" @feature
hive add "Jira linking: decision ↔ ticket, both ways" @feature
hive add "Can a model detect decisions reliably?" @todo --under extraction    # a lead
hive add "Work from audio directly?" @todo --under extraction
hive add "Does Jira's API allow back-links?" @todo --under jira
hive add https://otter.ai "transcripts and summaries; action items, no decisions" @competitor \
  --link extraction:covers                                                    # a word of your own
hive add https://granola.ai @competitor                                       # to read
hive done "detect decisions" "yes, about 0.8 F1 in two papers"
hive done "audio directly" "every tool already exports text" --dead-end
```

**The topic you are on.** Describing a tag (`hive edit @x '…'`) or listing a topic
(`hive list @x`) makes it the topic you are on. From then on, `hive add` files under it: an
item with no tag goes there, and a tag that is not a topic of its own (`@feature`,
`@competitor`) becomes a section of it, so the features above are `@meeting-decisions @feature`.
Add says so the first time it meets a new tag. To file somewhere else, give a tag that is a
topic of its own (one that is described, or names a folder): `hive add 'Milk' @house` goes to
`@house` only. `--under` always takes its parent's tag. Which topic you are on is kept in Hive's
cache, one per hive, not in the hive itself. This is the command line only: agents always give
their tags.

A link is named by its address (`otter.ai`); its text is what was found there, or, with
`@unread`, why to read it. `--title` gives it another name.

**The rule for tags**: the first tag is where an item lives, the rest are what it is about.

```bash
hive add https://otter.ai "action items, no decisions" @sources @competitor
```

files the link in `sources/`, in its `@competitor` section. Every tag is one of three things:

| | What it is | Example |
|---|---|---|
| **Topic** | The first tag an item is added with: its folder | `@sources`, `@context` |
| **Section** | A tag whose items sit in one topic (at least 80% of them) | `@anthropic` within `@sources` |
| **Label** | A tag across topics or sections: on items in several topics, or on items that mostly carry another section | `@fix`, `@event` |

`hive list @sources` groups its items by section. The whole hive in `hive serve` hangs each
section from its topic (topic → section → item); a label has no place of its own, and the Tags
menu can draw it as an outline. Hive's own tags (`@todo`, `@pinned`, `@unread`, `@done`,
`@dead-end`) are states, never topics. A topic is fixed when an item is added:
`hive tag <item> @new --remove @old` moves it into the first tag given, and links to it follow.

**Where each thing goes.** Three ways to place an item, each for one question:

- `@tag`: which section it belongs to, as one of several of its kind (`@feature`, `@competitor`).
- `--under`: which one item it belongs to: a lead, a finding, or a source for that item.
- `--link`: how it relates to an item elsewhere (`--link extraction:covers`).

Ask whether it would still make sense if its parent were gone: if so, a tag; if not, `--under`.
A section is a tag, never a heading note. It can say what it is for with a description
(`hive edit @competitor 'What we compare them on: extraction, tickets, price'`), shown under its
heading in `hive list`. A heading note made before ("Competitors", with links under it) turns into
a section in one step: `hive tag competitors --as-section @competitor` gives everything under it
the tag, lifts it out, keeps the note's words as the description, and drops the note.

`hive list @meeting-decisions` shows it as an outline. Its sections are the items' other tags;
nobody declares them. Open to-dos come first under each item, then what was done and the dead
ends, with what came of them; links are shown both ways:

```
@meeting-decisions
A decision log from meetings, linked to the Jira tickets it affects
— 2026-12-01 by you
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
    → covers Extraction: find decisions in a transcr… [b040]
  ↗ granola.ai unread [85ff]

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

`--against` compares each item with the items that carry another tag, counting what each row
links to, and says which of those nothing links to. `--type` keeps one type of link:

```
$ hive list @meeting-decisions @competitor --against @feature --type covers
@meeting-decisions @competitor

┏━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                   ┃ Extraction: find decisi… ┃ Jira linking: decision… ┃
┡━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ otter.ai [7305]   │ ✓ covers                 │ –                       │
│ granola.ai [85ff] │ ?                        │ ?                       │
└───────────────────┴──────────────────────────┴─────────────────────────┘
→ Jira linking: decision ↔ ticket, both ways [6146]: nothing here links to it
? unread: not looked at yet
```

## Dependencies

When a piece of knowledge changes, whatever relies on it **needs review** until someone looks
at it against the new version and records that they did.

```bash
# 1. Write something down once
hive add "Retry 3 times, exponential backoff, no jitter." @api \
  --name retry-policy --title "Retry policy"

# 2. In a project that relies on it
cd ~/Dev/billing-service
hive project init              # creates _projects/billing-service + .hive.yaml
hive link billing-service retry-policy --type depends-on   # pinned to the policy as it is now

# 3. Later, anywhere: the knowledge changes
hive edit retry-policy --content "Retry 5 times, exponential backoff, full jitter." \
  --evidence "incident 2026-11: synchronized retries overloaded the gateway"
#   ✓ Updated Retry policy [2cda]
#   1 item relied on the previous version and now needs review
#     ✗ billing-service [b401]

# 4. Back in the project
hive review --diff             # exit code 1, shows exactly what changed since it was reviewed
#   ...bring the code in line...
hive review billing-service "client now uses 5 retries with jitter"   # who reviewed it, when, and why
```

What this can and cannot tell you:

- **Needs review** compares the target's *text* at the version last reviewed with its text now.
  Editing a description, adding a link, giving a source or recording a review never flags anything.
- **Unchanged since reviewed** (✓) means nothing recorded changed since someone looked, and says
  who and when. It does not mean still true: Hive cannot see a dependency nobody recorded, or a
  change in the world nobody wrote down.
- **Basis needs review**: an item whose own dependencies are unchanged, but which rests on one that
  needs review.
- **No source**: a claim with nothing behind it — no `--evidence`, no item it came from, nothing
  it relies on — when something relies on it or an agent wrote it. `hive review` lists these;
  `hive edit <item> --evidence '…'` gives one without changing the text.
- **Evidence files**: a note whose evidence names files in a git repository
  (`--evidence "src/pricing.py:14"`) relies on them as they were when it was written. When one
  changes, the note needs review, and `hive read` shows the diff before the note; a deleted file
  counts as a change. `hive review <item> '…'` pins the files again. A repository that is not on this
  machine is not checked there, and reading the note says so. Evidence can name a part of a file,
  `docs/design.md#the-cost-law` (a heading and what sits under it) or `src/pricing.py:14-20`: only
  a change to that part counts, wherever in the file it has moved, so a long document cited by
  many notes does not flag them all on every edit. A single line (`pricing.py:14`) pins the whole file.

## Commands

On one page: [the cheat sheet](CHEATSHEET.md).

Run `hive` on its own for where the hive stands and the everyday commands; `hive help` lists
them all, and `hive <command> --help` shows each one's options and examples. Wherever a command
takes an item, give its `[id]`, its address, its name, or a few words of it; a change command also
takes `@tag`, for every item that has it (see *Tags*).

| Write | |
|---|---|
| `hive add [text] [URL] [@tag…] [--under ITEM] [--link ITEM[:type]] [--evidence …] [--attach FILE]` | Add an item: a note; with `@todo` a to-do; with a URL a link, named by its address (read when you give text: the text says what it found; `@unread` keeps it to read later, the text says why). `@pinned` pins it; any other `@word` is yours, the first names its folder. No tag: the topic you are on (set by `edit @x` and `list @x`), where a tag that is not a topic of its own is a section. No text, in a terminal: your editor. `--name` names its file so later commands can use it, `--title` what lists call it; `--new` if it is refused as a repeat; `--replaces` to fold others into it; `--corroborate` to add your source to the note it repeats. A link already saved is not saved twice |
| `hive done <item> '<result>' [--dead-end]` | Close a to-do or a link, saying what came of it; `--dead-end`: a lead that went nowhere, with why, so nobody tries it again. After an `[id]`, the words that follow are the result (`hive done 3f2a shipped in PR 214`), and several ids close each |
| `hive edit <item> --content …\|--append …\|--evidence …\|--attach FILE\|--detach NAME` | Change an item, give its source, keep a file with it; `hive edit 3f2a new text…` replaces its text; on its own, in a terminal: in your editor. Lists what now needs review |
| `hive edit @tag '<text>'` | Say where things stand in a topic: the tag's description (made if the tag is new) |
| `hive edit <item> --under ITEM\|--top` | Put it under another item, or take it out from under its parent |
| `hive tag <item> @a @b [--remove @c]` | Give an item tags, or take them off; `@pinned` too. An item that loses the tag its folder is named after moves into the first tag given (or its next one); links to it follow. `hive tag @x @y`: every item with `@x` gets `@y` |
| `hive link <item> <item> [--type WORD]` | A typed link, any word you like (`covers`, `cites`, `contradicts`; default `related`). `depends-on` pins the second as it is now and flags the first when it changes; `evidence` makes the second a source of the first; `supersedes` replaces the second with the first. A link can also be written in an item's text: a Markdown link to the other item's file, `[the budget](../trip/budget.md)`, whose title gives its type (`[…](….md "depends-on")`); write `[[2293]]` or `[[2293\|label]]` and Hive turns it into one |
| `hive drop <item> [--force]` | Remove an item |
| `hive drop @tag [--force]` | Remove a tag's description once nothing carries it; refused while items do, naming them; `--force` drops those items |
| `hive batch [-m …] < file` | Several commands, one per line (a quote may span lines), as one commit (none if one fails, naming its line) |

| Look | |
|---|---|
| `hive list [@tag…] [words…] [--since WHEN] [--against @tag [--type WORD]] [--flat] [--all]` | A topic as an outline: grouped by its items' other tags, open to-dos first, a tally on each item with to-dos under it (`1 open · 1 done · 1 dead end`), links both ways. Several tags: what carries all of them; `@todo`, `@unread`, `@done`, `@dead-end`, `@pinned`: by state, across every topic. Words search, within the tags if given. `--since` (a date, `7d`, an item such as the last report): only what changed since. `--against @tag`: each item against the items with that tag, by what it links to, and which of those nothing links to; `--type` keeps one type of link. On one topic of your own, it becomes the topic you are on. `--flat`: one item per line. For an agent, a long list is cut short; `--all` shows every item. Nothing: the tags and their counts |
| `hive read <item>` | One item in full, with what relies on it, directly or through others; also a URL into another hive |
| `hive serve [--port N] [--host H] [--about S] [--no-open]` | The hive in the browser: a map you move around, one item at a time, and the whole hive. The whole hive is laid out live (each topic's tree spread out, its sections hung from it, its items from them) or as mind maps (each topic a tree, left to right). Each topic has its colour and an area drawn around the items that carry it; links across the tree (relies on, cites, related) are faint until you point at or select an item. Hover lights an item and what it connects to; drag one and the rest make room. Where each item sits is kept in the browser, and **Re-layout** lays it out again. A **Tags** menu chooses what it shows: each topic with its sections under it, then the labels across topics, each with a count and a box; **Outline** draws a label as a dashed line around its items. Served from this machine, it follows the hive live: each commit, whoever made it, redraws every view where it was (the map stays on its item, the live layout keeps every item where it is and places a new one next to its parent), a commit's items pulse, and what an agent reads glows. Its Act panel does what the commands do, from the item selected, as you: note, to-do, save a link, done, edit, move, link, relies on, confirm, with completion on items and subjects; a change to an item an agent changed meanwhile is refused with what changed. Also the graph as data (`/api/graph`) and the hive's events (`/api/events`). Listens on 127.0.0.1 only (`--host 0.0.0.0` opens it to your network: the token still guards it, the traffic is not encrypted) and wants the token it prints; needs the `web` extra (the `mcp` extra brings it). The whole hive is drawn with Cytoscape.js, served with the page from Hive itself (`hive/static/`, licences in `LICENSES.md`; no CDN) |

| Check | |
|---|---|
| `hive review [--all] [--diff]` | What needs review, and what has no source; exits 1 if anything needs review; `--all`: the whole hive, even inside a project. Also what is worth tidying: dead links, items with no description, crowded folders (counting only items that carry no section) |
| `hive review <item> '<what you checked>' [--on ITEM]` | Record that you reviewed it against what changed, and why; `--on`: only its dependency on that item |

| Upkeep | |
|---|---|
| `hive usage [<tag>] [--days N]` | What was shown and read lately, and what nobody has looked at |
| `hive reindex` | Rebuild the cache index from the files (it is rebuilt on its own when stale) |

| Set up | |
|---|---|
| `hive init [--in-repo]` | Create the hive (`~/.hive`, or `$HIVE_HOME`, or `--hive PATH`); `--in-repo` makes it a folder of the repository it is in |
| `hive project init [name]` | Tie this directory to an item, so `review` and new items know which project they are for |
| `hive context [--goal …] [--budget CHARS]` | The text an agent is given at the start of a session, most important first, under 4,000 characters |
| `hive mcp [--http]` | The MCP server agents connect to; `--http` serves it at `/mcp` for a harness that connects by address, with a token |
| `hive completion [bash\|zsh\|fish]` | Shell completion, including addresses and tags |
| `hive help [<command>]` | Every command, by what it is for; or one command's help |

Output is coloured in a terminal and plain when piped. `--json` (on `list`, `read`, `review`,
`usage`) and `--raw` (on `read`) are for scripts. Exit codes:
0 done, 1 something needs attention (`review`), 2 error — always one line saying what to do.

An item's address is its path without the extension (`trip/dates`); a bare name works
wherever it is unique, and so does its short id.

What an item is follows from what it holds: a link has a URL, a to-do has `@todo` (and a status),
anything else is a note. Its file says so in `type`. Folders carry nothing more than the first
tag: any markdown file with a `type` in its frontmatter is an item, wherever it sits.

### Tags

A tag is any `@word`, written with `@` everywhere. Most are yours and carry no rule: `@feature`,
`@competitor`, `@urgent`. The first tag of an item names its folder: its topic. The others are
sections of a topic, or labels across topics (see *Break an idea into parts*). An item under
another takes its parent's first tag. A few are Hive's, and act (`@todo`, `@done`, `@dead-end`,
`@unread`, `@pinned` are states, never topics):

| Tag | |
|---|---|
| `@todo` | A to-do: listed first, closed only by `done`, with a result |
| `@done` | Set by `done` alone, so a result always comes with it |
| `@dead-end` | `done --dead-end`: closed, shown as ✗, so nobody explores it again |
| `@unread` | A link nobody has written anything about yet. Cleared by `done`, or by an item placed under it |
| `@inbox` | Given when an item has no other tag; dropped once it gets one |
| `@pinned` | Shown in full at the start of every agent session; at most 5 items, and a sixth pin is refused until one is unpinned, so no pin is ever dropped without anyone noticing |
| `@project` | A directory tied to the hive by `project init` |

An agent tags an item with `hive_tag(item, tags="@urgent")` and takes one off with `remove`.

A tag also stands for every item that has it, in the commands that change things:
`hive tag @models @ml` gives them all `@ml`, and so do `hive link @models benchmarks`,
`hive done @this-week '…'` and `hive drop @old --force`. Each lists what it changed and is one
commit, or none if one of them cannot change. `link` takes a tag on the left:
`hive link @models plan --type depends-on` (each of them relies on the plan); dependencies are one
commit each, since each is pinned to its own. An agent does the same with
`hive_link(item="@models", to=…)`.

`hive list` takes several tags and keeps what carries all of them: `hive list @todo` (every open
to-do), `hive list @pinned`, `hive list @heating @todo`, `hive list @urgent --since 7d`.

You can also edit the files directly in any editor. Uncommitted edits are seen by
`hive review` and committed by the next write.

## Tags and scopes

A topic is the first tag an item is added with (`@api`; `hive tag <item> @api --remove @old` moves it later).
In the browser, scoping by a tag gives three groups:

- the **tagged** nodes;
- what they **link to**, transitively — the knowledge they rely on and the parents they are
  part of — so the sub-graph stays connected even where the connecting nodes are not tagged;
- what **depends on** them, transitively — what has to follow when something in the scope
  changes. A dependent's other dependencies are not pulled in.

```bash
hive serve --about inference   # or pick the tag in the page
```

Four example hives:

- `examples/trip.sh ~/hive-trip` — planning two weeks in Japan with an assistant, and a friend's
  hive to rely on. The one [the guide](GUIDE.md) walks through.
- `examples/house.sh ~/hive-house` — a household renovating an old house over twenty months,
  with two people and a research agent. Nothing to do with software.
- `examples/dev.sh ~/acme` — a team's API gets rate limiting: an agent researches it, builds it in
  two repositories, then fixes a bug that changes the decision. The one [the developer
  guide](DEVELOPERS.md) walks through.
- `examples/demo.sh ~/hive-demo` — an invoicing product with four repositories, after three
  agent tasks changed shared knowledge.

Open any of them with `hive --hive <dir>`, `hive --hive <dir> list` or `hive --hive <dir> serve` (for `dev.sh`, the hive is `~/acme/hive`).

## An item in another hive

A hive is a git repository, so an item in someone else's hive has a URL: the one you would
copy from GitHub or GitLab, or `git+<repository>#<path>` for any other git remote. Link to it
like to any item:

```bash
hive read https://github.com/someone/heat-hive/blob/main/heating/sizing.md
hive link "heating plan" https://github.com/someone/heat-hive/blob/main/heating/sizing.md --type depends-on
hive review --diff    # needs review when it changes over there, with the difference
hive review "heating plan" "radiators resized to their new figures"
```

Only that one file is fetched (a shallow, blob-less fetch into `~/.cache/hive`, or
`$HIVE_CACHE`), and the link is pinned to the commit it was read at. Nothing is merged and
nothing is written back: to change their item, open a pull request on their repository.
What comes from another hive is shown as such and never loaded into an agent's context on
its own. If the other hive cannot be reached, `review` says *unreachable* instead of failing.

## Agents

Register the MCP server once (Claude Code shown; any MCP client works):

```bash
claude mcp add --scope user hive -- hive mcp
```

Eleven tools, in the order an agent needs them:

| Tool | |
|---|---|
| `hive_list(tags, words, since, against, all)` | Start here: `tags="@topic"` gives the topic as an outline, its description first, then what is to do, what was found, dead ends. Several tags: what carries all; `@todo`, `@unread`, `@done`, `@dead-end`, `@pinned` by state. `words`: search. `since`: only what changed since; `against="@tag"`: each item against those with that tag; `all`: every item, where a long list is cut short. Nothing: every tag |
| `hive_read(item)` | One item in full (a `@tag`: its description; also a URL into another hive) |
| `hive_add(text, url, tags, under, relies_on, links, evidence, attach, name, title, new, replaces, corroborate)` | A finding, a decision, a plan; a to-do with `tags="@todo"`; a link with `url=` and what it says (`@unread` to read later). `tags`: your own words and `@pinned`; `under`: the item it came from, whose first tag it takes; `relies_on`: what a plan is built on; `links`: `item:type` pairs; `attach` keeps files with it; `replaces` folds others into it; `corroborate` adds its source to the note it repeats |
| `hive_note(text, under, tags, evidence, relies_on, attach, new, replaces, corroborate)` · `hive_todo(text, under, tags, relies_on, new)` | Shortcuts for `hive_add`: a note, and a to-do (empty text lists what is open and unread) |
| `hive_done(item, result, dead_end)` | Close a to-do or a link, with what came of it; `dead_end=true`: a lead that went nowhere |
| `hive_tag(item, tags, remove)` · `hive_link(item, to, type)` | Give tags or take them off; link two items with any type, `depends-on` pinned and flagged when the target changes (`item` empty: this project) |
| `hive_edit(item, content, append, evidence, attach, under, top)` | Fix the text or the source, fix the place; `item="@tag"` writes the tag's description |
| `hive_review(item, why, on)` | What needs review, with the changed lines, and what has no source; with `why`, the record that you reviewed it |
| `hive_batch(commands, message)` | Several changes as one commit, or none: hive commands one per line, as in `hive batch`. It answers with what was made, by `[id]` |

Everything an agent reads is kept short. Each item is shown with a handle such as `[a3f2]`,
four characters derived from its address, which every tool and command accepts in place of
the address (or its name, or a few words of it). Lists give one line per item, cut at 160
characters, and each section is capped with a count of what was left out; the full text is
one `hive_read` away. Every tool returns plain text; a failure is a line starting `error:`
that says what to do instead.

An agent using the CLI instead gets the same compact text: when the output is not a terminal,
`list`, `read` and `review` print what the MCP tools would return
(`HIVE_PLAIN=1` or `0` forces it either way). Reading tools are marked read-only,
so clients can allow them without asking. The server's instructions tell the agent the
rules: look before starting, put everything under a parent, close with a result. "This
project" is the directory the server is started in, as for the CLI.

To put the map in front of an agent at the start of every session, run `hive context` from
a session-start hook, or paste its output into the project's instructions. Every session pays
for it, so it is short on purpose: what is out of date in this project, what is pinned
(`@pinned`), this project's tag, then the list of tags, cut at 4,000 characters
(`--budget`), with whatever did not fit named along with the command that shows it. A runner
that knows the task can pass `--goal "<the task>"`: the items most about it, whatever their
tag, come first.

Every write is one commit with `Trigger:` (who caused it, named as in the file) and
`Evidence:` (why it is believed), so `git log --grep` over the hive is the history of why
things changed.

What an agent writes is signed with its client's name and version, as the client gives them
when it connects: `claude-code/2.1`. Lists mark it `(agent)`. To name one differently, set
`HIVE_TRIGGER` in the server's environment (`process:nightly-scout`); a person's name there is
ignored, since a shell that signs your own commands passes it on to the agents it starts.
An agent that uses the command line instead is signed the same way when its shell says
which agent it is (`AI_AGENT=claude-code_2-1-332_agent`, or Claude Code's `CLAUDECODE`), so
what it writes is not taken for yours; `--trigger operator` says a command is yours.

A hive server runs the code it started with, for as long as its client keeps it. Once Hive's
code changes under it (an upgrade, an edit), every answer ends by saying so: reconnect it.

## On disk

A hive is an [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format)
v0.3 bundle. Each item is an OKF concept; this one is a to-do an agent closed:

```markdown
---
type: To-do
title: Book the four shinkansen legs on smartEX
description: Book the four shinkansen legs on smartEX
tags:
- getting-around
- urgent
- '@done'
generated:
  by: human:you
  at: '2026-11-02T09:00:00Z'
sources:
- resource: /trip/dates.md
  x-hive-relies:
    seen: ee782eb25498
    reviewed: '2026-11-02T09:00:00Z'
    by: human:you
x-hive-handle: c31c
x-hive-closed:
  by: claude-code/2.1
  at: '2026-11-05T10:12:00Z'
x-hive-under:
- /getting-around/smartex-shinkansen-tickets-online.md
---
Book the four shinkansen legs on smartEX

**Result.** Booked all four; confirmations in the email
```

- `type`: `Note`, `To-do`, `Link`, `Subject` or `Project`. A concept another tool wrote with
  a type of its own (`Decision`) is read as a note and keeps its type. `@todo` is how the
  commands spell `type: To-do`; a tag's description is a `Subject` in `_subjects/`.
- `tags`: its tags, the one its folder is named after first. Your own are stored without the `@`;
  Hive's (`@done`, `@dead-end`, `@pinned`…) with it (see *Tags*). `resource`: a link's URL.
- `generated`: who wrote what it says, and when. Changing its text renews it.
- `sources`: its evidence first, then each source that corroborates it (with
  `x-hive-added-by` and `x-hive-added-at`), then what it relies on (`x-hive-relies`: the
  version it was last reviewed against, when, by whom and why).
- `verified`: each review recorded with `hive review <item> '…'`.
- `status: deprecated` and `superseded_by`: an item another one replaced (`--replaces`).
- Who: `human:<name>` for a person (git's `user.name`, or `HIVE_TRIGGER`),
  `<client>/<version>` for an agent. Times are UTC.
- Hive's own fields are `x-hive-` keys: the short id (`x-hive-handle`), who closed a to-do or
  a link and when (`x-hive-closed`; what came of it is written under its text), the items it
  sits under (`x-hive-under`), other typed links (`x-hive-links`) and attached files
  (`x-hive-files`). A plain note has only its short id. Whatever else a file holds, Hive keeps
  as it is.
- Links in the text: a Markdown link to another item's file, relative to this one
  (`[the budget](../trip/budget.md)`), is a typed link, `related` unless its title names
  another type (`[the rule](reset.md "depends-on")`). Hive reads it with the text, so one added
  or removed in an editor counts at once, and does not copy it into the frontmatter; only a
  `depends-on` gets a pin there (`sources`), the version it was written against. A link to a
  URL, an anchor, an image, or inside code is not a link. `[[ref]]`, `[[ref|label]]` and
  `[[ref|label|type]]`, with a short id, an address or a name, are rewritten into Markdown
  links when Hive writes the item. `hive read` lists what links to an item.
- `index.md` at the top says what the bundle is (`okf_version: "0.3"`) and lists the tags.
  It is never an item, and neither is `log.md`.

## Sharing with a team

The hive is a plain git repository: add a remote, and `git pull --rebase` / `git push`.
Nothing in a node or a pointer file is machine-specific. Pins are commit hashes, so they
survive as long as history is not rewritten.

## Development

```bash
uv pip install -e ".[dev,mcp]"
pytest
ruff check .
python3 docs/build_guide.py --check   # rewrite each guide's output from its example, then type
                                      # every command of it into an empty home to check it
```

The commands in the guides (`docs/learn/`, `docs/GUIDE.md`, `docs/DEVELOPERS.md`) are written by
hand; everything they print is generated from their examples (`examples/learn/`,
`examples/trip.sh`, `examples/dev.sh`). Change a story
and its guide together, and `--check` tells you if they disagree.
