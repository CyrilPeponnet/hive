# Hive

> **In a hurry? [Hive, explained by Hive](docs/HIVE-BY-HIVE.md)**: one page, which is itself a hive.
>
> **New here? Start with [Learn Hive](docs/learn/1-start.md)**: four short pages, one story
> (moving house), with your assistant doing the legwork. Then [the guide](docs/GUIDE.md): one trip,
> planned with an assistant over three months, showing every feature with real output. Working
> with coding agents? [The developer guide](docs/DEVELOPERS.md) follows research, a feature and a
> bug fix across two repositories.

A notebook you share with your agents. It lives outside any one conversation, so an agent
with an empty context — or you, three weeks later — can see what is known about a subject,
what is left to do, and what was already done.

```bash
hive save https://example.com/sliding-window --about rate-limiting --note "read before the redesign"
hive note "Token bucket per tenant tested: fine up to 2k req/s" --about rate-limiting
hive todo "Benchmark sliding window as an alternative" --about rate-limiting
hive done benchmark sliding --result "20% slower at p99; staying with token bucket"

hive about rate-limiting      # the subject as a map: to do, links, notes, done
hive about                    # every subject
hive todo                     # everything open, and every link still unread
```

## What it is, in one breath

- A **notebook** for you and your agents: subjects, notes, to-dos and links, written as markdown.
- **Everything has a parent** — under a subject, or under the item it came from — so you can always see what was picked up.
- **It is a git repository of markdown files** (Open Knowledge Format), readable by any OKF tool; `git log` is the history of why things changed.
- **Change propagation**: record that a project relies on a piece of knowledge, and be told — with the diff — when it changes and needs review.
- **For agents**: the same verbs as MCP tools, plus `hive context` to put the map in front of an agent at the start of a session.

## Install

```bash
uv pip install -e ".[mcp]"     # or: pip install -e ".[mcp]"
hive init                      # creates ~/.hive (override with $HIVE_HOME or --hive)
```

**Everything has a parent.** An item sits under its subject, or under the item it came
from, with `--under`:

```bash
hive note "Needs two Redis keys per tenant per window" --under "sliding window"   # under the link
hive todo "Check Redis memory at 10k tenants" --under "needs two redis keys"      # under the finding
```

That is what makes it a map, and it answers "was this picked up?" with no extra flag: a
link is **unread** until something sits under it or it is marked done ("read; nothing new").
`hive move` puts an item somewhere else (an item under another stays under it unless told
`--under` or `--top`; `--branch` takes what sits under it along); `hive drop` removes it.

**An item can keep files of its own**, and be written in your editor:

```bash
hive note "Out on Sat 3 April" --about trip --attach booking-confirmation.pdf   # copied into the hive
hive edit dates                # in a terminal, with nothing else: change it in $EDITOR
hive note --about trip         # with no text: write it in $EDITOR
```

A kept file is versioned and shared with the item, counts as its source, and is listed by
`hive read` with where it is on disk (agents get the path too). Files go up to 10 MB
(`$HIVE_MAX_FILE_MB`); `hive edit <item> --detach <name>` lets one go.

Agents get the same five verbs as tools (`hive_about`, `hive_note`, `hive_save`,
`hive_todo`, `hive_done`) with one rule: look at `about` before starting, and record the
result when finishing.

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
hive about --since 7d
hive about engines --since 'weekly report'   # added, done, edited, corroborated, moved, dropped
```

Agents ask the same with `hive_about(subject, since="…")`. It reads git history, so it sees every
change, including edits made by hand.

A subject that grew can be brought back to what a reader needs:

```bash
hive summary heating "Going with GreenHeat: £6,400 after the grant, installed in May."   # where things stand
hive note "Quotes: GreenHeat £13,900, Comfort Energy £12,100, Ashby £15,800, before the grant" \
  --replaces 'quote from greenheat' --replaces 'quote from comfort' --replaces 'quote from ashby'
hive usage heating               # what was shown and read lately, and what nobody looks at
```

- A subject's **summary** comes first wherever the subject is: on its page, in the list of
  subjects, and in an agent's brief. Its page says when items were added since it was written.
- A note that **replaces** others folds them in: they leave every list and brief, and stay
  readable with their history. Whatever relied on them is flagged to review against the new note,
  and `hive confirm` moves it there.
- **Usage** is kept outside the hive, in Hive's cache, so looking at an item is never a commit. It
  is a signal, not a rule: nothing goes because nobody read it.
- `hive batch -m '<why>' < changes.txt` runs several commands (one per line) as one commit, or
  none if any of them fails, and says which line. A quote left open goes on over the next lines,
  as in a shell, so a note can have several paragraphs. What relies on what can be recorded in it too
  (`hive use`, a `depends-on` link): a pin cannot name the commit it is part of, so one more commit,
  right after, pins those dependencies to the batch's. Programs get the same with `hive.store.batch`.

Underneath, the hive is a git repository of markdown files, one folder per subject:

```
~/.hive/
  trip/dates.md            a note
  trip/tell-the-bank.md    a to-do
  getting-around/rail.md   a link
  _subjects/  _projects/  _files/      Hive's own bookkeeping
  index.md                 what the hive is, and its subjects
```

A hive can also be a folder of a larger repository, next to the code or data it is about:
`hive init --in-repo` in an empty folder of a repository (then `HIVE_HOME` set to it) makes it
one. Hive then stages, commits, restores and reads only that folder, so work in progress
elsewhere in the repository is never swept into a note's commit or undone by a failed batch, and
a note's evidence pins files of the same repository.

Each file says what it is in its frontmatter, including its short id, which never changes, so
moving an item to another subject moves its file and everything that links to it follows. The
files follow the [Open Knowledge Format](https://github.com/open-knowledge-format/open-knowledge-format)
(see *On disk*), so any tool that reads OKF can read a hive.

For knowledge that several projects depend on, there is a second, optional layer: record
that a project relies on a node, and be told when that node changes (see *Dependencies*).

## Dependencies

When a piece of knowledge changes, whatever relies on it **needs review** until someone looks
at it against the new version and records that they did.

```bash
# 1. Write something down once
hive note "Retry 3 times, exponential backoff, no jitter." \
  --name retry-policy --title "Retry policy" \
  --description "How every client retries failed calls" --about api

# 2. In a project that relies on it
cd ~/Dev/billing-service
hive project init              # creates _projects/billing-service + .hive.yaml
hive use retry-policy          # prints the node and records the dependency, pinned to now

# 3. Later, anywhere: the knowledge changes
hive edit retry-policy --content "Retry 5 times, exponential backoff, full jitter." \
  --evidence "incident 2026-11: synchronized retries overloaded the gateway"
#   ✓ Updated Retry policy [6dae]
#   1 item relied on the previous version and now needs review
#     ✗ billing-service [3a1f]

# 4. Back in the project
hive status --diff             # exit code 1, shows exactly what changed since it was reviewed
#   ...bring the code in line...
hive confirm --evidence "client now uses 5 retries with jitter"   # who reviewed it, when, and why
```

What this can and cannot tell you:

- **Needs review** compares the target's *text* at the version last reviewed with its text now.
  Editing a description, adding a link, giving a source or confirming never flags anything.
- **Unchanged since reviewed** (✓) means nothing recorded changed since someone looked, and says
  who and when. It does not mean still true: Hive cannot see a dependency nobody recorded, or a
  change in the world nobody wrote down.
- **Basis needs review**: an item whose own dependencies are unchanged, but which rests on one that
  needs review.
- **No source**: a claim with nothing behind it — no `--evidence`, no item it came from, nothing
  it relies on — when something relies on it or an agent wrote it. `hive status` lists these;
  `hive edit <item> --evidence '…'` gives one without changing the text.
- **Evidence files**: a note whose evidence names files in a git repository
  (`--evidence "src/pricing.py:14"`) relies on them as they were when it was written. When one
  changes, the note needs review, and `hive read` shows the diff before the note; a deleted file
  counts as a change. `hive confirm` pins the files again. A repository that is not on this
  machine is not checked there, and reading the note says so. Evidence can name a part of a file,
  `docs/design.md#the-cost-law` (a heading and what sits under it) or `src/pricing.py:14-20`: only
  a change to that part counts, wherever in the file it has moved, so a long document cited by
  many notes does not flag them all on every edit. A single line (`pricing.py:14`) pins the whole file.

## Commands

Run `hive` on its own for where the hive stands and the everyday commands; `hive help` lists
them all, and `hive <command> --help` shows each one's options and examples. Wherever a command
takes an item, give its address, its name, or a few words of it; a change command also takes
`@label`, for every item that has it (see *Labels*).

| Write | |
|---|---|
| `hive note <text> [--about S] [--under ITEM] [--evidence …] [--attach FILE]` | Write something down (no text, in a terminal: in your editor); `--attach` keeps a file with it. `--name` names its file in its subject's folder (with `--description`, `--depends-on`, `--link`, `--pin`; `--at` for an exact address; `--new` if it is refused as a repeat; `--replaces` to fold others into it; `--corroborate` to add your source to the note it repeats) |
| `hive todo [<text>] [--about S] [--under ITEM] [--name N] [--depends-on ITEM] [--new]` | Add a to-do; with no text, list what is open and unread. `--name` gives it an address a later command can use; `--depends-on` records what the step relies on |
| `hive save <url> [--about S] [--under ITEM] [--note …]` | Keep a link; a link already saved is not saved twice |
| `hive done <item> --result …` | Close a to-do or a link, saying what came of it; after an `[id]`, the words that follow are the result (`hive done 3f2a shipped in PR 214`), and several ids close each |
| `hive summary <subject> [<text>\|-]` | Say where things stand in a subject (`-` reads stdin; no text: in your editor, or print it when piped) |

| Look | |
|---|---|
| `hive about [<subject>\|@kind\|@label] [--since WHEN] [--all]` | A subject as a map; with no subject, the subjects and their counts; `@todo`, `@pinned`, `@urgent`…: every item of that kind or with that label. `--since` (a date, `7d`, an item such as the last report): only what changed since. For an agent, a long list is cut short; `--all` shows every item |
| `hive read <item>` | One item in full, with what relies on it, directly or through others; also a URL into another hive |
| `hive search <words> [--kind K]` | Items containing the words; `--kind` keeps only notes, to-dos, links, subjects or projects |
| `hive graph [--about S]` | Open the hive in the browser: a map you move around, one item at a time, and the whole hive, live or as mind maps |
| `hive serve [--port N] [--host H] [--about S] [--no-open]` | The same page served from this machine, following the hive live: each commit, whoever made it, redraws every view where it was (the map stays on its item, the live layout keeps every item where it is and starts a new one next to its parent), and what changed or what an agent reads lights up. Its Act panel does what the commands do, from the item selected, as you: note, to-do, save a link, done, edit, move, link, relies on, confirm, with completion on items and subjects; a change to an item an agent changed meanwhile is refused with what changed. Also the graph as data (`/api/graph`) and the hive's events (`/api/events`). Listens on 127.0.0.1 only (`--host 0.0.0.0` opens it to your network: the token still guards it, the traffic is not encrypted) and wants the token it prints; needs the `web` extra (the `mcp` extra brings it) |

| Rearrange | |
|---|---|
| `hive edit <item> --content …\|--append …\|--evidence …\|--attach FILE\|--detach NAME` | Change an item, give its source, keep a file with it; on its own, in a terminal: in your editor. Lists what now needs review |
| `hive move <item> [--about S] [--under ITEM\|--top] [--branch]` | Put it under another subject or parent; with only `--about` it stays under its parent, `--top` takes it out from under it, `--branch` moves what sits under it too |
| `hive tag <item> --add S --remove S` | Change an item's subjects and labels (`--add @urgent`, `--add @pinned`) |
| `hive link <item> <item> --rel <rel>` | A typed link (`related`, `part-of`, `uses`, `caused-by`, `contradicts`, `depends-on`); `evidence` makes the second a source of the first, `supersedes` replaces the second with the first. A link can also be written in an item's text: a Markdown link to the other item's file, `[the budget](../trip/budget.md)`, whose title gives its type (`[…](….md "depends-on")`); write `[[2293]]` or `[[2293\|label]]` and Hive turns it into one |
| `hive drop <item> [--force]` | Remove an item |
| `hive batch [-m …] < file` | Several commands, one per line (a quote may span lines), as one commit (none if one fails, naming its line) |

| Plans that rely on facts | |
|---|---|
| `hive use <item>… [--for ITEM]` | Record that a plan or project relies on it, as it is now; several `[id]`s or addresses are several items, plain words one |
| `hive status [--for ITEM] [--all] [--diff]` | What needs review, and what has no source; exits 1 if anything needs review |
| `hive confirm [<item>] [--for ITEM] --evidence …` | Record that you reviewed it against what changed, and why |

| Upkeep | |
|---|---|
| `hive map [--about S\|@kind\|@label] [--links]` | Every item as a tree by address, plus what needs tidying |
| `hive usage [<subject>] [--days N]` | What was shown and read lately, and what nobody has looked at |

| Set up | |
|---|---|
| `hive init [--in-repo]` | Create the hive (`~/.hive`, or `$HIVE_HOME`, or `--hive PATH`); `--in-repo` makes it a folder of the repository it is in |
| `hive project init [name]` | Tie this directory to an item, so `use` and `status` know which project they are for |
| `hive context [--goal …] [--budget CHARS]` | The text an agent is given at the start of a session, most important first, under 4,000 characters |
| `hive mcp` | The MCP server agents connect to |
| `hive completion [bash\|zsh\|fish]` | Shell completion, including addresses and subjects |
| `hive help [<command>]` | Every command, by what it is for; or one command's help |

Output is coloured in a terminal and plain when piped. `--json` (on `about`, `todo`, `search`,
`read`, `map`, `status`) and `--raw` (on `map`, `read`) are for scripts. Exit codes:
0 done, 1 something needs attention (`status`), 2 error — always one line saying what to do.

An item's address is its path without the extension (`trip/dates`); a bare name works
wherever it is unique, and so does its short id.

What an item is follows from what it holds, and you never choose it: a link has a URL, a to-do
a status, anything else is a note. Its file says so in `type`. Folders carry nothing more than
the subject: any markdown file with a `type` in its frontmatter is an item, wherever it sits;
`hive map` names those without one.

### Labels

A tag that starts with `@` is a label, not a subject. Hive acts on two: `@pinned` shows an item
in full at the start of every agent session (`--pin`; at most 5 items, and a sixth pin is
refused until one is unpinned, so no pin is ever dropped without anyone noticing), and `@done`
is a to-do or a link that was closed (`hive done`). Any other is yours: `--about @urgent` on
`note`, `todo` or `save`, or `hive tag <item> --add @urgent`. An agent labels an item with
`hive_edit(item, label="@urgent")` and takes it off with `unlabel`.

A label also stands for every item that has it, in the commands that change things:
`hive move @models --under inference` puts them all under one note, and so do
`hive link @models benchmarks`, `hive tag @models --add ml`, `hive done @this-week --result …`,
`hive edit @models --evidence …` (or `--pin`) and `hive drop @old`. Each lists what it changed and
is one commit, or none if one of them cannot change. `use` takes a label on either side:
`hive use @models --for plan` (the plan relies on each of them) or `hive use dates --for @bookings`
(each relies on the dates); dependencies, like `depends-on` links, are one commit each, since each
is pinned to its own. An agent does the same with `hive_move(item="@models", under=…)` and
`hive_use(item="@models", for_item=…)`.

`@` works wherever a subject does, for a kind as well as a label, across all subjects:
`hive about @todo` (every to-do, open and done), `hive about @pinned`, `hive map --about @project`,
`hive about @urgent --since 7d`.

You can also edit the files directly in any editor. Uncommitted edits are seen by
`hive status` and committed by the next write.

## Subjects and scopes

A subject is a label on an item (`--about api` when writing, `hive tag <item> --add api` later).
Scoping by a subject gives three groups:

- the **tagged** nodes;
- what they **link to**, transitively — the knowledge they rely on and the parents they are
  part of — so the sub-graph stays connected even where the connecting nodes are not tagged;
- what **depends on** them, transitively — what has to follow when something in the scope
  changes. A dependent's other dependencies are not pulled in.

```bash
hive map --about inference     # tagged, "(linked)" and "(depends on scope)" items
hive graph --about inference   # or pick the subject in the graph
```

Four example hives:

- `examples/trip.sh ~/hive-trip` — planning two weeks in Japan with an assistant, and a friend's
  hive to rely on. The one [the guide](docs/GUIDE.md) walks through.
- `examples/house.sh ~/hive-house` — a household renovating an old house over twenty months,
  with two people and a research agent. Nothing to do with software.
- `examples/dev.sh ~/acme` — a team's API gets rate limiting: an agent researches it, builds it in
  two repositories, then fixes a bug that changes the decision. The one [the developer
  guide](docs/DEVELOPERS.md) walks through.
- `examples/demo.sh ~/hive-demo` — an invoicing product with four repositories, after three
  agent tasks changed shared knowledge.

Open any of them with `hive --hive <dir>`, `hive --hive <dir> about` or `hive --hive <dir> graph` (for `dev.sh`, the hive is `~/acme/hive`).

## An item in another hive

A hive is a git repository, so an item in someone else's hive has a URL: the one you would
copy from GitHub or GitLab, or `git+<repository>#<path>` for any other git remote. Link to it
like to any item:

```bash
hive read https://github.com/someone/heat-hive/blob/main/heating/sizing.md
hive link "heating plan" https://github.com/someone/heat-hive/blob/main/heating/sizing.md --rel depends-on
hive use  https://github.com/someone/heat-hive/blob/main/heating/sizing.md   # from a project
hive status --diff    # needs review when it changes over there, with the difference
hive confirm --for "heating plan"
```

Only that one file is fetched (a shallow, blob-less fetch into `~/.cache/hive`, or
`$HIVE_CACHE`), and the link is pinned to the commit it was read at. Nothing is merged and
nothing is written back: to change their item, open a pull request on their repository.
What comes from another hive is shown as such and never loaded into an agent's context on
its own. If the other hive cannot be reached, `status` says *unreachable* instead of failing.

## Agents

Register the MCP server once (Claude Code shown; any MCP client works):

```bash
claude mcp add --scope user hive -- hive mcp
```

Thirteen tools, in the order an agent needs them:

| Tool | |
|---|---|
| `hive_about(subject, since, all)` | Start here: its summary, to do, unread links, notes, done. Empty: the subjects. `since`: only what changed since; `all`: every item, where a long list is cut short |
| `hive_search(query)` · `hive_read(item)` | Find, and read one item in full (also a URL into another hive) |
| `hive_note(text, under, about, evidence, relies_on, attach, new, replaces, corroborate, pin)` | A finding, a decision, a dead end; `about` takes labels too (`@urgent`); `attach` keeps files with it; `replaces` folds others into it; `corroborate` adds its source to the note it repeats; `pin` shows it to every session |
| `hive_save(url, note, under, about, title)` | A source worth keeping |
| `hive_todo(text, under, about, new, relies_on)` | Something left to do; empty text lists what is open; `relies_on`: what the step rests on |
| `hive_done(item, result)` | Close a to-do or a link, with what came of it |
| `hive_edit(item, content, append, evidence, attach, pin, label, unlabel)` · `hive_move(item, under, about, top, branch)` | Fix the text or the source, pin it, label it (`label="@urgent"`) or take a label off, fix the place; `item="#subject"` writes its summary |
| `hive_use(item, for_item)` · `hive_status(for_item)` · `hive_confirm(for_item, item)` | What relies on what |
| `hive_batch(commands, message)` | Several changes as one commit, or none: hive commands one per line, as in `hive batch`. It answers with what was made, by `[id]` |

Everything an agent reads is kept short. Each item is shown with a handle such as `[a3f2]`,
four characters derived from its address, which every tool and command accepts in place of
the address (or its name, or a few words of it). Lists give one line per item, cut at 160
characters, and each section is capped with a count of what was left out; the full text is
one `hive_read` away. Every tool returns plain text; a failure is a line starting `error:`
that says what to do instead.

An agent using the CLI instead gets the same compact text: when the output is not a terminal,
`about`, `todo`, `search`, `read` and `status` print what the MCP tools would return
(`HIVE_PLAIN=1` or `0` forces it either way). Reading tools are marked read-only,
so clients can allow them without asking. The server's instructions tell the agent the
rules: look before starting, put everything under a parent, close with a result. "This
project" is the directory the server is started in, as for the CLI.

To put the map in front of an agent at the start of every session, run `hive context` from
a session-start hook, or paste its output into the project's instructions. Every session pays
for it, so it is short on purpose: what is out of date in this project, what is pinned
(`@pinned`), this project's subject, then the list of subjects, cut at 4,000 characters
(`--budget`), with whatever did not fit named along with the command that shows it. A runner
that knows the task can pass `--goal "<the task>"`: the items most about it, whatever their
subject, come first.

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
- '@done'
- '@urgent'
generated:
  by: human:you
  at: '2026-11-02T09:00:00Z'
sources:
- resource: /trip/dates.md
  x-hive-relies:
    seen: f30e366f060d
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
  a type of its own (`Decision`) is read as a note and keeps its type.
- `tags`: its subjects, then its labels, which start with `@` (see *Labels*). `resource`: a
  link's URL.
- `generated`: who wrote what it says, and when. Changing its text renews it.
- `sources`: its evidence first, then each source that corroborates it (with
  `x-hive-added-by` and `x-hive-added-at`), then what it relies on (`x-hive-relies`: the
  version it was last reviewed against, when, by whom and why).
- `verified`: each review recorded with `hive confirm`.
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
  links when Hive writes the item. `hive read` lists what links to an item; `hive map` lists a
  link to an item that does not exist.
- `index.md` at the top says what the bundle is (`okf_version: "0.3"`) and lists the subjects.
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
