# Hive reference

Every command, option, tool, variable and file. For the ideas, read [the guide](GUIDE.md); for a
page to keep open, [the cheat sheet](CHEATSHEET.md).

- [Naming things](#naming-things)
- [What an item is](#what-an-item-is)
- [Commands](#commands): [Write](#write) · [Look](#look) · [Check](#check) · [Set up](#set-up)
- [The agent's tools (MCP)](#the-agents-tools-mcp)
- [Environment](#environment)
- [Files](#files)
- [Exit codes](#exit-codes)

## Naming things

| What | How it is named |
|---|---|
| A topic | `trip/kyoto/`: always with a trailing `/`. In full, by its last part (`kyoto/`), or by the start of each part (`t/k/`) when that names one topic. `hive use` and `hive edit topic/` take it in full or by its last part only. A near miss of an existing name is refused ("did you mean kyoto/?"). |
| An item | Its `[id]` (`4c1e`, with or without brackets), its address (`trip/kyoto/ryokan`), its name (`ryokan`), a few words of its title, or a phrase from its text. More than one match is refused with the matches listed. |
| A topic as an item | `trip/`: its page, for `read`, `link`, `check`. |
| An item in another hive | Its URL: `git+file:///path/to/hive#tokyo/note.md`, `git+ssh://…#…`, or a GitHub/GitLab blob URL. In a hive you listed (`hive hives`), `NAME:address`: `mika:tokyo/note`, `mika:tokyo/` for a topic's page; stored as its URL, shown by its name. |
| A tag | `@ask-sam`; written with or without `@` in a file, it is the same tag. |

What follows `--source` and `--reason` is read in this order: `@tag` (its items, now), another
hive's URL, a URL (`https://…`, a page: its address is kept), `topic/` (its page), a file (`config/limits.yaml`,
`~/notes/a.md`; one outside home and outside any repository is refused), an item, else words: a
text source, or, for `--reason`, a new note with those words.

## What an item is

Inferred from how it is written; never declared.

| Written | Kind | Listed under |
|---|---|---|
| Text | note | Notes |
| Text, `--source` | finding | Findings |
| Text, `--reason` (with or without a source) | decision | Decisions |
| `@todo` | to-do | To do, then Done |
| A to-do closed with `--reason` | decided (a decision) | Decisions |
| A to-do closed with `--ruled-out` | ruled out | Ruled out |
| A URL alone | a to-do "Read: …" with the address | To read; `hive done` with what it said makes it a finding, in place |
| A URL and text | a finding from that URL | Findings |
| A URL, text, `@todo` | a to-do with the address, saying why | To read, the same way |

A topic's page lists, in order: Needs you, Pinned, To do, To read, Decisions, Findings, Notes,
Done, Ruled out, Topics. A long group is cut (`--all` shows every line); Needs you and Ruled out
never are.

States are set by commands and filtered by, never typed: `@done`, `@ruled-out` and `@decided` by
`hive done`; `@unread` picks what is to read. `@todo` and `@pinned` are typed.

## Commands

`hive [--hive PATH|NAME] <command> …` · `hive --version` · `hive <command> --help`

`--hive PATH` names the hive, or its name in `hive hives` (else `$HIVE_HOME`, else `~/.hive`). With no command, `hive` shows
the home. A command that takes `-` reads it from stdin.

### Write

#### `hive add WORDS… [options]`

Words are read by what they are: a URL, a `topic/`, `@tags`, the rest is the text. Two topics are
refused. No topic: the folder's (`.hive.yaml`), else `inbox/`. `-` reads the text from stdin.

| Option | |
|---|---|
| `--source X` | where it came from (repeatable), shown as *from* |
| `--reason X` | why: what it rests on (repeatable), shown as *because*; `@tag` takes its items now |
| `--replaces ITEM` | the item of the same kind it replaces (repeatable); a to-do is never replaced |
| `--for 2h\|3d\|1w\|3m\|1y\|ever` | how long it holds; after that it is *to refresh* |
| `--title T` | its title (else the first line of the text) |
| `--name N` | its file name in its topic |
| `--new` | add it even if it looks like an existing item |
| `--corroborate` | add your source to the existing item that says it |

A repeat of an existing item is refused, naming it; a repeat of a done one says so, with its result.

#### `hive edit ITEM [TEXT…] [options]`

`hive edit topic/ "TEXT"` writes where things stand (a new topic is made).

| Option | |
|---|---|
| `--content TEXT` | the whole text; `-` reads stdin |
| `--append TEXT` | add a paragraph |
| `--source X` | why it changed (repeatable; sources add up) |
| `--title T`, `--description D` | |
| `--for 2h\|3d\|1w\|3m\|1y\|ever` | how long it holds, from now; its text stays, so nothing resting on it is to check |

#### `hive link ITEM source|reason ITEM… [--remove]`

Give an item, or a topic's page, a source or a reason afterwards; `--remove` takes them off.

#### `hive move ITEM topic/`

An item, or a topic with everything in it. Ids and links follow.

#### `hive tag ITEM @TAG… [--remove @TAG]`

`ITEM` may be `@tag`: every item carrying it. `@pinned` pins. Typing a state (`@done`…) says which
command sets it.

#### `hive done ITEM [RESULT…] [options]`

Close a to-do with what came of it. A to-do to read a URL, closed with what it said, becomes a
finding from that URL: the same item, with the same id.

| Option | |
|---|---|
| `--reason X` | what decides it: the to-do becomes *decided* (repeatable) |
| `--replaces ITEM` | the decision it supersedes (repeatable) |
| `--ruled-out` | it went nowhere; the result says why (required) |

#### `hive drop ITEM [--force]`

Delete an item or a topic, as a commit. Refused while something links to it; `--force` also
drops what a topic holds and the links to it.

### Look

#### `hive list [topic/] [@TAG…] [WORD…] [options]`

A topic as one page, starting with where it stands (your sentence, then the newest decision,
to-do, change and what is new, one line each); with tags or words, what they pick across topics;
with nothing, the home, *Where we are*: Needs you, Since you were here (against your last visit,
kept in `visits.json` beside `hives.yaml`), then each topic in a line or two, quiet ones folded.

| Option | |
|---|---|
| `--since WHEN` | `7d`, `12h`, `2w`, a date, or an item (since it changed) |
| `--all` | every line, where a group is cut |
| `--json` | one object per item: `id`, `address`, `title`, `kind`, `topic`, `group`, `tags` |

`@todo` picks open to-dos; `@done`, `@ruled-out` (ruled out), `@pinned`, `@unread` (to read) pick those states.

#### `hive read ITEM… [--diff] [--json]`

One item in full: its text, *From* and *Because* with whether each changed since it was checked
("checked by you, 3 Dec: why"), the files it cites, where it is *used in*, what replaced it or it
replaces, what mentions it, its tags. `topic/` reads a topic's page; a URL reads an item in another hive. `--diff` shows what changed;
`--json` prints the stored fields.

#### `hive context [topic/] [--about WORDS] [--budget CHARS]`

What an agent gets first: the instructions, what is pinned, what needs the person, the topic as
`list` shows it, the other lines of work. Cut from the bottom to the budget (default 16000, or
`context_budget` in `index.md`); the header, Needs you and Ruled out are never cut. No topic: the
folder's.

#### `hive serve [topic] [--port N] [--host H] [--no-open] [--install | --uninstall]`

The same pages in the browser, with links, a History for each topic, and the graph: *Focus*
(one item and what is around it) and the *Map* (every item). *To review* asks of each note whose
source changed, or that is getting old, *Still true?*: Keep it (`hive check`), or Update it (an
edit, then a check). It writes as you, with the same verbs, and follows changes live. Listens on
127.0.0.1, on any free port, with a token in the address; `--host` opens it to your network
(unencrypted). `#/p/trip!map` and `#/p/trip!history` open a tab, `#tab=changes` what is to review
and `#tab=tidy` what to clean up.

The token is made once and kept in `~/.config/hive/token` (next to `hives.yaml`, readable by you
only), so an address you bookmarked still opens after a restart.

`--install` keeps it running: a launchd agent on macOS (`~/Library/LaunchAgents`, logs in
`~/Library/Logs/hive.log`), a systemd user unit on Linux (`journalctl --user -u hive`), started at
login and again whenever it stops, on port 8800 (or `--port`) and 127.0.0.1 only. It serves the
hive given at install (`--hive`, `$HIVE_HOME`, else `~/.hive`) and every listed hive under
`/h/NAME/`. Once Hive's code changed under it, the page offers *Restart*. `--uninstall` takes it
away.

#### `hive open [topic]`

Opens the browser on the `hive serve` that runs (the installed one first), on this hive, or on a
listed hive under its name; says how to start one when none runs.

### Check

#### `hive check [--diff] [--elsewhere]`

**Needs you**: what is *to check* (something it rests on changed, was replaced or is
unreachable) and what is *to refresh*, each once. What *waits on* one to check (it rests on
something itself to check) is not listed again: "· Hotels waits on it" names it, one or two, else
"· 3 more wait on it"; they clear once that one is checked, and counts on the home and the topics
leave them out too. **One entry per cause**: when two items or more are to check because of
the same change (a file, whatever part of it they cite; an item; an item in another hive), it is
said once, "src/pricing.py changed · 2 items rest on it · 3 more wait", the items under it, the
diff once with `--diff`; an item goes under the cause most items share, and its others read
"· also …". The count and the exit code count entries. **A file git moved** is followed through the
repository's renames: the same lines there are unchanged and nothing is said; moved and changed reads
"hive/cli.py moved to hive/cli/main.py and changed", with the diff there; deleted reads "deleted in
a1b2c3d: *the commit's subject*". Items whose text has a date are pointed at `--record`, once.
**Changed elsewhere in the file**: a whole file cited that changed where no changed line, nor the
two around it, holds anything the item names that the file held (a name like `pin_of`, a quoted
value, a heading, a file) is not in *Needs you* and not counted: one line says how many, and
`hive check --elsewhere` lists them with what they name ("nothing it names changed: pin_of"). An
item naming nothing the file holds, or only numbers, still flags; so does a file git moved. A whole
file of more than 150 lines cited when an item is written gets a hint to name the lines or the
heading read (`agent.py:120-160`, `agent.py#a-heading`), so only a change there flags it.
**Tidy up**: claims with no source that something relies on or that an agent wrote,
"where things stand" with five or more changes since, groups too long to show, pins that no
longer fit the context. What is done or ruled out never needs you; a decided to-do does. In a
folder with `.hive.yaml`, its topic comes first.

#### `hive check ITEM WHY…`

Checked, recorded with why: every changed source and reason is pinned again (a file git moved, at
its new path; the source keeps the name it was cited by), a stale item is renewed for its `--for`,
and a person's check of an agent's item marks it checked. The commit says `check:`. Refused when
there is nothing to check.

`hive check CAUSE WHY…`, where CAUSE is a file (`pricing.py`, by its path or its end) or an item
that changed and is not itself to check: every item to check because of it is checked, in one
commit. A path that matches two files is refused with both.

`hive check ITEM --record WHY…`: the item says what was (a run's results, what was built, what a
meeting decided), so later changes to what it came from do not make it wrong. Its sources stay, read
"as it was, 30 Nov", and are not checked any more; `hive read` says it is a record, by whom and why.

### Set up

#### `hive init [--in-repo]`

Create the hive. `--in-repo`: a folder of the git repository it is in, next to the rest.

#### `hive use [topic/] [--remove]`

Write `.hive.yaml` in this folder: work started here goes to that topic (`add`, `context`,
`check`, and the agent's tools). No topic: show which one this folder uses. `--remove` deletes
the nearest `.hive.yaml`.

#### `hive hives [add NAME PATH | remove NAME]`

Your hives by name, in `~/.config/hive/hives.yaml` (`$HIVE_CONFIG`), not in any hive. No
argument: the names and their paths, `*` on the one in use. `add` checks there is a hive there;
`remove` takes the name off the list and leaves the hive as it is. A name is a letter, then
letters, digits, `-` and `_`. Then `--hive NAME`, `NAME:address` for an item there, and the
browser's list of hives (`/h/NAME/`, the same token).

#### `hive batch [-m MESSAGE] [--evidence TEXT] < commands`

Write commands, one per line as typed in a shell (without `hive`), in one commit or none. A quote
may span lines; a trailing `\` continues a line; `#` starts a comment. `--name` gives an item an
address a later line can use. Only writes: `add edit link move tag done drop check`.

#### `hive mcp [--http [--port N] [--host H]] [--call TOOL NAME=VALUE…]`

The tools for agents, over stdio. `--http` serves them at a URL with a bearer token (printed, with
the `claude mcp add` line). `--call` runs one tool from a shell; a name given twice is a list.

#### `hive reindex` · `hive completion [bash|zsh|fish]`

Rebuild the cache index from the files · print the shell completion setup: add
`eval "$(hive completion zsh)"` to `~/.zshrc` (or `bash` to `~/.bashrc`; `fish` to a file in
`~/.config/fish/completions/`). Commands, flags, topics, tags and item names complete, so do the
names of your hives after `--hive` and in `hive hives remove`, and `mika:` completes what is in
that hive.

## The agent's tools (MCP)

An agent writes as itself (its client's name, e.g. `claude-code/2.1`), never as a person: what it
writes shows "not checked by you yet" until a person checks it. A topic is required for `hive_add` unless
the folder's `.hive.yaml` names one, or the call corroborates an existing item. List parameters take a list, or the same name twice with
`--call`. An error is one line starting with `error:`, saying what to do instead.

| Tool | Parameters |
|---|---|
| `hive_context` | `topic`, `about`, `budget` |
| `hive_list` | `topic`, `tags`, `words`, `since`, `all`, `hive` |
| `hive_read` | `item` (required), `diff`, `hive` |
| `hive_add` | `text`, `topic`, `url`, `tags`, `source` (list), `reason` (list), `replaces` (list), `holds_for`, `title`, `name`, `corroborate`, `new` |
| `hive_edit` | `item` (required), `text`, `source` (list), `append`, `title`, `holds_for` |
| `hive_link` | `item`, `rel` (`source` or `reason`), `to` (list), `remove` |
| `hive_move` | `item`, `to` |
| `hive_tag` | `item`, `tags`, `remove` |
| `hive_done` | `item` (required), `result`, `reason` (list), `replaces` (list), `ruled_out` |
| `hive_drop` | `item`, `force` |
| `hive_check` | `item` (an item, or a file or an item that changed: all that rests on it), `why`, `diff`, `record`, `elsewhere` |
| `hive_batch` | `commands`, `message` |

`holds_for` is the CLI's `--for` (`for` is a Python keyword). `corroborate=true` adds the caller's
source to the item it repeats. `hive="mika"` reads one of the person's listed hives; `item="mika:tokyo/x"` too. Read tools are marked read-only, `hive_drop` destructive.

## Environment

| Variable | |
|---|---|
| `HIVE_HOME` | the hive (default `~/.hive`) |
| `HIVE_CONFIG` | your list of hives (default `~/.config/hive/hives.yaml`) |
| `HIVE_TRIGGER` | who is acting: `human:you`, `claude-code/2.1`. Else an agent's shell says so (`AI_AGENT`, `CLAUDECODE`), else the person. For the MCP tools, a person's name is ignored. |
| `HIVE_NOW` | the time to act at (ISO 8601), for examples and tests |
| `HIVE_CACHE` | the cache (default `~/.cache/hive`): the index, other hives fetched, repositories found |
| `HIVE_MCP_TOKEN` | the token `hive mcp --http` asks for (else a new one each start) |
| `HIVE_DEBUG` | show the traceback of an unexpected error |

## Files

### The hive

A folder under git, readable without Hive: an [Open Knowledge Format](https://github.com/open-knowledge-format)
bundle. Every change is a commit whose message says what changed, with `Trigger:` (who) and
`Evidence:` (why) lines.

```
~/.hive/
  index.md                 the bundle's root: okf_version, and settings
  inbox/                   items with no topic
  trip/
    README.md              the topic's page: where things stand (type: Topic)
    dates.md               an item
    kyoto/
      README.md
      ryokan.md
```

`index.md` settings, in its frontmatter: `context_budget` (characters, default 16000).

### An item

```markdown
---
type: Note                     # Note, To-do or Topic
title: Dates and flights
description: Dates and flights
tags: ['@pinned']              # @pinned, @done, @ruled-out, @decided, and your own
generated: {by: human:you, at: '2026-09-06T09:00:00Z'}
sources:
- resource: Sky Airways booking, 6 September      # a text source
- resource: /trip/itinerary.md                    # an item it rests on
  x-hive-relies: {seen: e7763d9438ba, reviewed: '2026-11-02T09:00:00Z', by: claude-code/2.1, evidence: …}
x-hive-handle: 2ea8
---
The text, in Markdown.
```

| Field | |
|---|---|
| `type` | `Note`, `To-do` (with `resource`: the URL to read) or `Topic` |
| `status` | `open` or `done` for a to-do; `deprecated` with `superseded_by` for a replaced item |
| `sources` | text sources; items it came from (`x-hive-source`, pinned) and rests on (`x-hive-relies`, pinned): `seen` is the commit it was read at, `reviewed`/`by`/`evidence` the last check |
| `x-hive-evidence-files` | files it cites: `path`, `repo`, `blob`, `at`, `by` |
| `verified` | `[{by, at}]`: checks |
| `stale_after`, `x-hive-for` | when it is to refresh, and the `--for` that set it |
| `x-hive-closed` | `{by, at}`: who closed it; the result is written under its text as **Result.** |
| `x-hive-handle` | the short id, kept across moves |

Keys Hive does not know are kept as they are.

### `.hive.yaml`

Written by `hive use` in a folder (a repository, usually); the nearest one up from the current
folder applies.

```yaml
topic: api/
id: b61b          # the topic's page id: the folder follows the topic when it moves
```

### `hives.yaml`

Your list of hives, written by `hive hives add`; a path may start with `~/`.

```yaml
hives:
  research: ~/Dev/hive-research/notebook
  mika: ~/hive-mika
```

## Exit codes

| Code | |
|---|---|
| 0 | done |
| 1 | `hive check`: something needs you |
| 2 | refused or failed: the message says why, and what to do instead |
| 130 | interrupted |
