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
| A place | `trip/kyoto/`: always with a trailing `/`. In full, by its last part (`kyoto/`), or by the start of each part (`t/k/`) when that names one place. `hive use` and `hive edit place/` take it in full or by its last part only. A near miss of an existing name is refused ("did you mean kyoto/?"). |
| An item | Its `[id]` (`4c1e`, with or without brackets), its address (`trip/kyoto/ryokan`), its name (`ryokan`), a few words of its title, or a phrase from its text. More than one match is refused with the matches listed. |
| A place as an item | `trip/`: its page, for `read`, `link`, `review`. |
| An item in another hive | Its URL: `git+file:///path/to/hive#tokyo/note.md`, `git+ssh://…#…`, or a GitHub/GitLab blob URL. |
| A tag | `@ask-sam`; written with or without `@` in a file, it is the same tag. |

What follows `--source` and `--reason` is read in this order: `@tag` (its items, now), another
hive's URL, a URL (`https://…`, a page), `place/` (its page), a file (`config/limits.yaml`,
`~/notes/a.md`; one outside home and outside any repository is refused), an item, else words: a
text source, or, for `--reason`, a new note with those words.

## What an item is

Inferred from how it is written; never declared.

| Written | Kind | Listed under |
|---|---|---|
| Text | note | Notes |
| Text, `--source` | finding | Found |
| Text, `--reason` (with or without a source) | decision | Decided |
| `@todo` | to-do | Open, then Done |
| A to-do closed with `--reason` | decided (a decision) | Decided |
| A to-do closed with `--dead-end` | ruled out | Ruled out |
| A URL alone | source | To read, then Done |
| A URL and text | a source, and a finding from it | Found |
| A URL, text, `@todo` | a source, and a to-do to read it | Open; closing it with a result writes the finding |

A place's page lists, in order: Needs you, Pinned, Open, Done, Decided, Found, Notes, To read,
Ruled out, Parts. A long group is cut (`--all` shows every line); Needs you and Ruled out never are.

States are set by commands and filtered by, never typed: `@done`, `@dead-end` and `@decided` by
`hive done`, `@unread` by saving a URL alone. `@todo` and `@pinned` are typed.

## Commands

`hive [--hive PATH] <command> …` · `hive --version` · `hive <command> --help`

`--hive PATH` names the hive (else `$HIVE_HOME`, else `~/.hive`). With no command, `hive` shows
the home. A command that takes `-` reads it from stdin.

### Write

#### `hive add WORDS… [options]`

Words are read by what they are: a URL, a `place/`, `@tags`, the rest is the text. Two places are
refused. No place: the folder's (`.hive.yaml`), else `inbox/`. `-` reads the text from stdin.

| Option | |
|---|---|
| `--source X` | where it came from (repeatable) |
| `--reason X` | what it rests on (repeatable); `@tag` takes its items now |
| `--replaces ITEM` | the item of the same kind it replaces (repeatable); a to-do is never replaced |
| `--for 2h\|3d\|1w\|3m\|1y\|ever` | how long it holds; after that it is *to refresh* |
| `--title T` | its title (else the first line of the text) |
| `--name N` | its file name in its place |
| `--new` | add it even if it looks like an existing item |
| `--corroborate` | add your source to the existing item that says it |

A repeat of an existing item is refused, naming it; a repeat of a done one says so, with its result.

#### `hive edit ITEM [TEXT…] [options]`

`hive edit place/ "TEXT"` writes where things stand (a new place is made).

| Option | |
|---|---|
| `--content TEXT` | the whole text; `-` reads stdin |
| `--append TEXT` | add a paragraph |
| `--source X` | why it changed (repeatable; sources add up) |
| `--title T`, `--description D` | |

#### `hive link ITEM source|reason ITEM… [--remove]`

Give an item, or a place's page, a source or a reason afterwards; `--remove` takes them off.

#### `hive move ITEM place/`

An item, or a place with everything in it. Ids and links follow.

#### `hive tag ITEM @TAG… [--remove @TAG]`

`ITEM` may be `@tag`: every item carrying it. `@pinned` pins. Typing a state (`@done`…) says which
command sets it.

#### `hive done ITEM [RESULT…] [options]`

Close a to-do or a source with what came of it.

| Option | |
|---|---|
| `--reason X` | what decides it: the to-do becomes *decided* (repeatable) |
| `--replaces ITEM` | the decision it supersedes (repeatable) |
| `--dead-end` | it went nowhere; the result says why (required) |

#### `hive drop ITEM [--force]`

Delete an item or a place, as a commit. Refused while something links to it; `--force` also
drops what a place holds and the links to it.

### Look

#### `hive list [place/] [@TAG…] [WORD…] [options]`

A place as one page; with tags or words, what they pick across places; with nothing, the home
(Needs you, Continue, Recent).

| Option | |
|---|---|
| `--since WHEN` | `7d`, `12h`, `2w`, a date, or an item (since it changed) |
| `--all` | every line, where a group is cut |
| `--json` | one object per item: `id`, `address`, `title`, `kind`, `place`, `group`, `tags` |

`@todo` picks open to-dos; `@done`, `@dead-end`, `@pinned`, `@unread` pick those states.

#### `hive read ITEM… [--diff] [--json]`

One item in full: its text, sources and reasons with whether each changed since it was reviewed,
the files it cites, what rests on it, what replaced it or it replaces, what mentions it, its tags.
`place/` reads a place's page; a URL reads an item in another hive. `--diff` shows what changed;
`--json` prints the stored fields.

#### `hive context [place/] [--about WORDS] [--budget CHARS]`

What an agent gets first: the instructions, what is pinned, what needs the person, the place as
`list` shows it, the other lines of work. Cut from the bottom to the budget (default 16000, or
`context_budget` in `index.md`); the header, Needs you and Ruled out are never cut. No place: the
folder's.

#### `hive serve [place] [--port N] [--host H] [--no-open]`

The same pages in the browser, with links, and a History and a Map for each place. Read only;
it follows changes live. Listens on 127.0.0.1 with a token in the address; `--host` opens it to
your network (unencrypted). `#/p/trip!map` and `#/p/trip!history` open a tab.

### Check

#### `hive review [--diff]`

**Needs you**: what *may be affected* (something it rests on changed, was replaced or is
unreachable) and what is *to refresh*, each once. What is *further down* (it rests on something
that may be affected) is not listed again: "· 3 more wait on it" says how many clear once that
one is checked, and counts on the home and the places leave them out too. **Tidy up**: claims with no source that something relies on or that an agent wrote,
"where things stand" with five or more changes since, groups too long to show, pins that no
longer fit the context. What is done or ruled out never needs you; a decided to-do does. In a
folder with `.hive.yaml`, its place comes first.

#### `hive review ITEM WHY…`

It still holds, recorded with why: every changed source and reason is pinned again, a stale item
is renewed for its `--for`, and a person's review of an agent's item marks it reviewed. Refused
when there is nothing to review.

### Set up

#### `hive init [--in-repo]`

Create the hive. `--in-repo`: a folder of the git repository it is in, next to the rest.

#### `hive use [place/] [--remove]`

Write `.hive.yaml` in this folder: work started here goes to that place (`add`, `context`,
`review`, and the agent's tools). No place: show which one this folder uses. `--remove` deletes
the nearest `.hive.yaml`.

#### `hive batch [-m MESSAGE] [--evidence TEXT] < commands`

Write commands, one per line as typed in a shell (without `hive`), in one commit or none. A quote
may span lines; a trailing `\` continues a line; `#` starts a comment. `--name` gives an item an
address a later line can use. Only writes: `add edit link move tag done drop review`.

#### `hive mcp [--http [--port N] [--host H]] [--call TOOL NAME=VALUE…]`

The tools for agents, over stdio. `--http` serves them at a URL with a bearer token (printed, with
the `claude mcp add` line). `--call` runs one tool from a shell; a name given twice is a list.

#### `hive reindex` · `hive completion [bash|zsh|fish]`

Rebuild the cache index from the files · print the shell completion setup (places, tags and names
complete).

## The agent's tools (MCP)

An agent writes as itself (its client's name, e.g. `claude-code/2.1`), never as a person: what it
writes shows "not reviewed" until a person reviews it. A place is required for `hive_add` unless
the folder's `.hive.yaml` names one, or the call corroborates an existing item. List parameters take a list, or the same name twice with
`--call`. An error is one line starting with `error:`, saying what to do instead.

| Tool | Parameters |
|---|---|
| `hive_context` | `place`, `about`, `budget` |
| `hive_list` | `place`, `tags`, `words`, `since`, `all` |
| `hive_read` | `item` (required), `diff` |
| `hive_add` | `text`, `place`, `url`, `tags`, `source` (list), `reason` (list), `replaces` (list), `holds_for`, `title`, `name`, `corroborate`, `new` |
| `hive_edit` | `item` (required), `text`, `source` (list), `append`, `title` |
| `hive_link` | `item`, `rel` (`source` or `reason`), `to` (list), `remove` |
| `hive_move` | `item`, `to` |
| `hive_tag` | `item`, `tags`, `remove` |
| `hive_done` | `item` (required), `result`, `reason` (list), `replaces` (list), `dead_end` |
| `hive_drop` | `item`, `force` |
| `hive_review` | `item`, `why`, `diff` |
| `hive_batch` | `commands`, `message` |

`holds_for` is the CLI's `--for` (`for` is a Python keyword). `corroborate=true` adds the caller's
source to the item it repeats. Read tools are marked read-only, `hive_drop` destructive.

## Environment

| Variable | |
|---|---|
| `HIVE_HOME` | the hive (default `~/.hive`) |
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
  inbox/                   items with no place
  trip/
    README.md              the place's page: where things stand (type: Place)
    dates.md               an item
    kyoto/
      README.md
      ryokan.md
```

`index.md` settings, in its frontmatter: `context_budget` (characters, default 16000).

### An item

```markdown
---
type: Note                     # Note, To-do, Link or Place
title: Dates and flights
description: Dates and flights
tags: ['@pinned']              # @pinned, @done, @dead-end, @decided, @unread, and your own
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
| `type` | `Note`, `To-do`, `Link` (with `resource`, its URL) or `Place` |
| `status` | `open` or `done` for a to-do; `deprecated` with `superseded_by` for a replaced item |
| `sources` | text sources; items it came from (`x-hive-source`, pinned) and rests on (`x-hive-relies`, pinned): `seen` is the commit it was read at, `reviewed`/`by`/`evidence` the last review |
| `x-hive-evidence-files` | files it cites: `path`, `repo`, `blob`, `at`, `by` |
| `verified` | `[{by, at}]`: reviews |
| `stale_after`, `x-hive-for` | when it is to refresh, and the `--for` that set it |
| `x-hive-closed` | `{by, at}`: who closed it; the result is written under its text as **Result.** |
| `x-hive-handle` | the short id, kept across moves |

Keys Hive does not know are kept as they are.

### `.hive.yaml`

Written by `hive use` in a folder (a repository, usually); the nearest one up from the current
folder applies.

```yaml
place: api/
id: b61b          # the place's page id: the folder follows the place when it moves
```

## Exit codes

| Code | |
|---|---|
| 0 | done |
| 1 | `hive review`: something needs you |
| 2 | refused or failed: the message says why, and what to do instead |
| 130 | interrupted |
