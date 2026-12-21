# Hive reference

Every command, option, tool, variable and file. For the ideas, read [the guide](GUIDE.md); for a
page to keep open, [the cheat sheet](CHEATSHEET.md).

- [Naming things](#naming-things)
- [What an item is](#what-an-item-is)
- [Commands](#commands): [Write](#write) · [Look](#look) · [Review](#review) · [Set up](#set-up)
- [The assistant's tools (MCP)](#the-assistants-tools-mcp)
- [Environment](#environment)
- [Files](#files)
- [Exit codes](#exit-codes)

## Naming things

| What | How it is named |
|---|---|
| A topic | `trip/kyoto/`: always with a trailing `/`. In full, by its last part (`kyoto/`), or by the start of each part (`t/k/`) when that names one topic; with a leading `/` (`/kyoto/`), that path from the top and nothing else. `hive use` and `hive edit topic/` take it in full or by its last part only. A near miss of an existing name is refused ("did you mean kyoto/?"). |
| An item | Its `[id]` (`4c1e`, with or without brackets), its address (`trip/kyoto/ryokan`), its name (`ryokan`), a few words of its title, or a phrase from its text. More than one match is refused with the matches listed. |
| A topic as an item | `trip/`: its page, its summary, for `read`, `link`, `keep`. |
| An item in another hive | Its URL: `git+file:///path/to/hive#tokyo/note.md`, `git+ssh://…#…`, or a GitHub/GitLab blob URL. In a hive you listed (`hive hives`), `NAME:address`: `mika:tokyo/note`, `mika:tokyo/` for a topic's page; stored as its URL, shown by its name. |
| A tag | `@ask-sam`; written with or without `@` in a file, it is the same tag. |

What follows `--source` and `--based-on` is read in this order: `@tag` (its items, now), another
hive's URL, a URL (`https://…`, a page: its address is kept), `topic/` (its page), a file (`config/limits.yaml`,
`~/notes/a.md`; one outside home and outside any repository is refused), an item, else words: a
text source; for `--based-on`, words that name no note are refused, and nothing is written. Several ids in one
value (`"23a6 509f"`, `"[23a6], [509f]"`) are each read; words stay whole. A note with `@todo` and `--based-on`
stays a to-do that follows from them. A file outside any repository, or one
git ignores (`.env`), is kept as its fingerprint only: a change puts what is based on it to review,
without the diff.

## What an item is

Inferred from how it is written; never declared.

| Written | Kind | Listed under |
|---|---|---|
| Text | note | Notes |
| Text, `--source` | finding | Findings |
| Text, `--based-on` (with or without a source) | decision | Decisions |
| `@todo` | to-do | To do, then Done |
| A to-do closed with `--based-on` | decided (a decision) | Decisions |
| A to-do closed with `--ruled-out` | ruled out | Ruled out |
| A URL alone | a to-do "Read: …" with the address | To read; `hive done` with what it said makes it a finding, in place |
| A URL and text | a finding from that URL | Findings |
| A URL, text, `@todo` | a to-do with the address, saying why | To read, the same way |

A topic's page lists, in order: To review, Pinned, To do, To read, Decisions, Findings, Notes,
Done, Ruled out, Topics. A long group is cut (`--all` shows every line); To review and Ruled out
never are. In the browser, a topic reads as a page with the same groups in words: *Needs review*,
*Pinned*, *What we know* (findings and notes), *What we decided*, *What's next* (to-dos), *To read*,
*Completed work* and *Ruled out*.

States are set by commands and filtered by, never typed: `@done`, `@ruled-out` and `@decided` by
`hive done`; `@unread` picks what is to read. `@todo` and `@pinned` are typed.

## Commands

`hive [--hive PATH|NAME] <command> …` · `hive --version` · `hive <command> --help`

`--hive PATH` names the hive, or its name in `hive hives` (else `$HIVE_HOME`, else the one `hive hives switch` chose, else `~/.hive`). With no command, `hive` shows
the home. A command that takes `-` reads it from stdin.

### Write

#### `hive add WORDS… [options]`

Words are read by what they are: a URL, a `topic/`, `@tags`, the rest is the text. Two topics are
refused. No topic: the folder's (`.hive.yaml`), else `inbox/`. `-` reads the text from stdin.

| Option | |
|---|---|
| `--source X` | where it came from (repeatable), shown as *Source*; `run: …` is a measurement, said and never watched |
| `--based-on X` | what it follows from (repeatable), shown as *Based on*; `@tag` takes its items now |
| `--replaces ITEM` | the item of the same kind it replaces (repeatable); a to-do is never replaced |
| `--remind 30min\|2h\|3d\|1w\|3m\|1y\|ever` | remind me in: after that it is *getting old*, to review |
| `--title T` | its title (else the first line of the text) |
| `--name N` | its file name in its topic |
| `--new` | add it even if it looks like an existing item |
| `--corroborate` | add your source to the existing item that says it |
| `--kind finding\|decision\|note` | what it is, where its links say another: a finding with a source that also rests on other notes |
| `--description D` | one line beside the title in lists: the numbers, where the title is the claim |
| `--verdict V` | where it stands (*promising*, *confirmed*…), one at a time; a topic may list those it takes |

A repeat of an existing item is refused, naming it; a repeat of a done one says so, with its result.

#### `hive edit ITEM [TEXT…] [options]`

`hive edit topic/ "TEXT"` writes the topic's summary (a new topic is made). An edit of the text of a
note to review keeps it too: it says "Updated … · kept", one commit.

| Option | |
|---|---|
| `--content TEXT` | the whole text; `-` reads stdin |
| `--append TEXT` | add a paragraph |
| `--source X` | why it changed (repeatable; sources add up) |
| `--title T`, `--description D` | |
| `--find PASSAGE` | the one passage the text replaces, the rest as it is |
| `--correct WHY` | a correction: *Corrected DAY: "old" → "new" (why)* is said under the text |
| `--kind`, `--verdict V` | as on `add`; `--verdict none` takes it off |
| `--verdicts A,B,…` | on a topic: the verdicts its notes take, in the order its page lists them |
| `--remind 30min\|2h\|3d\|1w\|3m\|1y\|ever` | remind me in, from now; its text stays, so nothing based on it is to review |

#### `hive link ITEM source|based-on|contradicts|refines ITEM… [--remove]`

Give an item, or a topic's page, a source or what it is based on afterwards; `--remove` takes them off.
`contradicts` links two notes that can't both be true: neither is lost, and each is shown with the other, when read
and when a question finds it. A note added that says the opposite of another, in much the same words, names it.
`refines` links a sharper measurement to the older one it measured again: shown on both, and a change to the older
flags nothing.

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
| `--based-on X` | what decides it: the to-do becomes *decided* (repeatable) |
| `--replaces ITEM` | the decision it supersedes (repeatable) |
| `--ruled-out` | it went nowhere; the result says why (required) |
| `--source X` | where the result came from: the to-do becomes a finding, the result first and what was expected below, dated |
| `--title T`, `--description D`, `--verdict V` | the finding's title (else the result's first line), as on `add` |

#### `hive delete ITEM [--force]`

Delete an item or a topic, as a commit (`delete:`). Refused while something links to it; `--force`
also deletes what a topic holds and the links to it. `hive undo` brings it back.

#### `hive undo [CHANGE]`

Take a change back, as a new commit (`undo:`, its evidence `undoes <sha>`): your last change that is
not taken back already, or the one CHANGE names (a commit of the hive). The `pin:` commit that
followed it goes with it. Refused, naming the change in the way, while a later change holds one of
its files ("trip/dates.md has changed since: 3f2a1c9 "edit: …" by claude-code/2.1; undo that first"),
and for the commit that made the hive. Only the hive's own files are touched, in a larger repository
too. Run again, it takes back the change before.

### Look

#### `hive list [topic/] [@TAG…] [WORD…] [options]`

A topic as one page, starting with its summary (your sentence, then the newest decision,
to-do, change and what is new, one line each); with tags or words, what they pick across topics;
with nothing, *Home*: To review (one entry per change, what rests on a decision first, then
open work), Since you were here (against your last visit, kept in `visits.json` beside `hives.yaml`; what came of
the work first: decisions, to-dos done and their results, leads ruled out), then each topic, the ones that need you
first, quiet ones folded. Run by an assistant, `hive` and `hive list` with nothing give its overview, as `hive context`.

| Option | |
|---|---|
| `--since WHEN` | `7d`, `12h`, `2w`, a date, or an item (since it changed) |
| `--all` | every line, where a group is cut |
| `--json` | one object per item: `id`, `address`, `title`, `kind`, `topic`, `group`, `tags` |

With an `@tag`, a word or `--since`, a topic gives the notes that match in it and in every topic under it, each
with where it is. A word matches whole, in the singular or the plural (`3` is not found in `130`), in the text,
the title, the URL or the [id]; several words: all of them.

`@todo` picks open to-dos; `@done`, `@ruled-out` (ruled out), `@pinned`, `@unread` (to read) pick those states.

#### `hive read ITEM… [--diff] [--related] [--about WORDS] [--json]`

One item in full, its header saying its day in UTC beside how long ago, and its file: its text, *Source* and *Based on* with whether each changed since it was last checked
("kept by you, 3 Dec: what you checked"), the files it cites, what it is *used by*, *Remind* (when it
asks again), what replaced it or it replaces, what mentions it, its tags. `topic/` reads a topic's page; a URL reads an item in another hive. `--diff` shows what changed;
`--related` adds up to five current notes about the same things that it is not linked to (a search, not
evidence; nothing is written); `--about WORDS` gives only what it says of them (every word; `"a phrase"` as written):
the paragraphs that say it, with the next when one ends in a label, and of a table its header and the rows that match.
On a topic, every note's, and how many of its notes say it. `--json` prints the stored fields.

#### `hive context [topic/] [--about WORDS] [--budget CHARS]`

What an assistant gets first: the instructions, what is pinned ("Pinned: every assistant sees these"),
what is to review (not to build on until kept, each with what changed and what rests on it, by id), the topic as
`list` shows it, the other lines of work with what is next in each, and what others did since this assistant's own
last change here (from git; assistants have no visits). Cut from the bottom to the
budget (default 16000, or `context_budget` in `index.md`); the header, To review and Ruled out are
never cut. No topic: the
folder's.

`--about WORDS` (a question, words, names as written such as `llama.cpp` or `Q4_K_M`, an [id]) answers with what the
notes say of it instead, the best match first: rare words and names count more than common ones. Each note
comes with the sentences nearest the question, its sources, what it is based on and whether that changed since it
was last checked, what *contradicts* it, and what was ruled out. It quotes the notes, with no model to sum them
up. It says when nothing was found, and how many notes it left out or cut. The budget is never passed; at
least 200 characters.

#### `hive serve [topic] [--port N] [--host H] [--no-open] [--public URL [--public-port N] [--public-host H] [--hives-folder DIR] [--demo]] [--install | --uninstall]`

The same pages in the browser, with links, a History for each topic, and the graph: *Focus*
(one item and what is around it) and the *Map* (every item). *To review* asks of each note whose
source changed, or that is getting old, if it still applies: *Still applies* keeps it (`hive keep`), *Update note* edits it
(which keeps it; *Still to do* adds a to-do based on it, in the same change), *Later* leaves it until a date, saying why
(`hive defer`; on a note only getting old, why is optional, and without one it asks again then: `--remind`), *Leave for now* moves on and writes nothing; for a change several notes are based on, *Go through them one
by one* or *All N still apply*; *Stop watching* (beside them) makes
it a snapshot (`--snapshot`), *Remind me* sets `--remind`. Each action's note has *Undo*
(`hive undo` of that change). It writes as you, with the same verbs, and follows changes live. ⌘K (Search) finds a
note or a topic as you type, and with `/` first to another of your hives; its last row asks your notes what you typed, and quotes what they say. A adds. An
empty hive offers *Try it yourself*: a fact, a decision based on it, then the fact changed, in a topic `example/`,
with the page's own controls, until the decision comes to review; *Skip* leaves it, *Remove the example* deletes the
topic. Listens on
127.0.0.1, on any free port, with a token in the address; `--host` opens it to your network
(unencrypted). `#/p/trip!map` and `#/p/trip!history` open a tab, `#tab=review` what is to review
and `#tab=cleanup` what to clean up.

The token is made once and kept in `~/.config/hive/token` (next to `hives.yaml`, readable by you
only), so an address you bookmarked still opens after a restart.

`--install` keeps it running: a launchd agent on macOS (`~/Library/LaunchAgents`, its log in
`~/Library/Logs/hive.log`), a systemd user unit on Linux (`journalctl --user -u hive`; what it logs:
[`hive log`](#hive-log-partlevel---reset)), started at
login and again whenever it stops, on port 8800 (or `--port`) and 127.0.0.1 only. It serves the
hive given at install (`--hive`, `$HIVE_HOME`, else `~/.hive`) and every listed hive under
`/h/NAME/`. Once Hive's code changed under it, the page offers *Restart*; a tab opened before the page's own
files changed offers *Reload* (*A new version of this page is ready*). `--uninstall` takes it away.

`--demo`, with `--public URL` and `--hives-folder DIR`, serves Hive to try, with no account, on that address alone: see
[A demo, for anyone](DOCKER.md#a-demo-for-anyone).

`--public URL` also serves every listed hive from outside, as [`hive mcp --public`](#from-outside-hive-mcp---public)
does, in the same process: a second listener on 127.0.0.1:8801 (`--public-port`) for your proxy, which
never takes the token and serves nothing that acts on the server itself (sync, the list of hives, restarting it). `--host` is for the page on this
machine only; `--public-host` is the outside listener's (`0.0.0.0` in a container, never with
`--install`). With `--install --public URL` the service serves both; `hive serve --install` again
without `--public` stops serving from outside. The page here then has, at the bottom left, the assistant
button (*Connect an assistant*: the address for assistants and what it reaches), and the cog opens
[*Manage*](#manage): who reaches which hive from outside. `--hives-folder DIR`: where hives made from
the page go (*New hive* on *Manage*; `~/hives` when not given); kept in the service too.

With a remote, *Sync* at the bottom of the side panel runs `hive sync` now, or every 1 minute to 2 hours while it
serves (the menu next to it, or `hive sync --every`), with or without a page open; how often is this clone's choice, kept in its
git config (`hive.syncEvery`, in seconds), not in the hive. A hive shared or cloned through a remote starts at every 5
minutes. While it serves, a change made here (on the page, by an assistant, from a terminal) is synced a few seconds
later, so it reaches the remote without waiting; every listed hive with a remote is synced so, whichever page is open. It says what the last one did, and a note kept
in two versions by a merge has a button to review it. With no remote, *Add a git remote to share it* adds
one as `origin` and pushes the hive to it; one that cannot be reached, or holds something else, is taken off again. With a GitHub App (`hive github`), it lists the App's empty repositories to pick from. After a sync the
page reads the hive again; without one it follows each change as it is made (*Live*). The logo folds the
side panel to its icons and their counts.

A note opens in the panel on the right, 40% of the window wide. The three small windows at its top open
notes at the bottom instead, or in the middle over the page (its header moves it; Esc or a click beside
closes it); the page keeps the choice in this browser. Drag the panel's edge to size it: it keeps that
share of the window as the window changes, and a double-click on the edge goes back to the default. Under
a note's title, what kind of note it is (*Decision*, *To-do*…), who added it and when, and its ID (a click
copies it); on the same line, each in its colour and explained on hover, who checked it last, when it asks
again if a reminder is set, and *not watched* once Hive stopped watching what it is based on. *History* opens with a click. The ⋯ menu opens under its button, or over it
when there is more room there, and is never cut by the panel. *+ Tag* (or **T**) lists the hive's tags to tick,
the note's own first and then the most used, filtered as you type; a word no tag has makes one (*New tag*), and
*Pinned* shows the note to every assistant. It is saved as one change when it closes (Esc, a click beside it). On a phone, a note is a sheet from the bottom: drag its top up for the full
height.

#### `hive open [topic]`

Opens the browser on the `hive serve` that runs (the installed one first), on this hive, or on a
listed hive under its name; says how to start one when none runs.

### Review

#### `hive review [--diff] [--elsewhere]`

**To review · N**: each note whose *source changed* (something it is based on changed, was
replaced or is unreachable), and each *getting old* (past its `--remind`), once. What comes *after*
one to review (it is based on something itself to review) is not listed again: "· Hotels after it"
names it, one or two, else "· 3 more after it"; they clear once that one is kept, and counts on the
home and the topics leave them out too. **One entry per cause**: when two notes or more are to
review because of the same change (a file, whatever part of it they cite; an item; an item in
another hive), it is said once, "! src/pricing.py changed · 2 notes based on it · 3 more after it",
the notes under it, the diff once with `--diff`; a note goes under the cause most notes share, and
its others read "· also …". The count and the exit code count entries. **A file git moved** is
followed through the repository's renames: the same lines there are unchanged and nothing is said;
moved and changed reads "hive/cli.py moved to hive/cli/main.py and changed", with the diff there;
deleted reads "deleted in a1b2c3d: *the commit's subject*". Notes whose text says a date are
pointed at `--snapshot`, once. **Changed elsewhere in the file**: a whole file cited that changed
where no changed line, nor the two around it, holds anything the note names that the file held (a
name like `pin_of`, a quoted value, a heading, a file) is not to review and not counted: one line
says how many, and `hive review --elsewhere` lists them with what they name ("nothing it names
changed: pin_of"). A note naming nothing the file holds, or only numbers, still flags; so does a
file git moved. A whole file of more than 150 lines cited when a note is written gets a hint to name
the lines or the heading read (`agent.py:120-160`, `agent.py#a-heading`), so only a change there
flags it. Nothing to review says **Nothing waiting for review**.

**Clean up**: notes whose *source unknown* that something is based on or that an assistant wrote
("source unknown · 1 note based on it"), groups
too long to show, pins that no longer fit the context. What is done or ruled out is never to review;
a decided to-do is. In a folder with `.hive.yaml`, its topic comes first.

#### `hive keep ITEM [NOTE…] [--snapshot]`

Still true: kept, with what you checked (the note is optional). Everything it is based on that
changed is pinned again (a file git moved, at its new path; the source keeps the name it was cited
by), one getting old is reminded again for its `--remind`, and a person keeping an assistant's note
(*New from* it) adds it to `verified`. The commit says `keep:`. Refused when there is nothing to
review on it. An edit of a note to review keeps it too.

`hive keep CAUSE [NOTE…]`, where CAUSE is a file (`pricing.py`, by its path or its end) or an item
that changed and is not itself to review: every note to review because of it is kept (✓ on its card in the browser),
in one commit. A path that matches two files is refused with both.

`hive keep ITEM --snapshot [NOTE…]`: it was true then (a run's results, what was built, what a
meeting decided), so later changes to what it is based on do not make it wrong. Its sources stay,
read "as it was, 30 Nov", and are not checked any more; `hive read` says it is a snapshot, by whom,
when and the note. The page calls it *Stop watching*, beside ✓ and ✗.

#### `hive defer ITEM WHY… [--until 1w]`

To review, but not now: it waits for something (an answer, a date). It leaves the review until `--until` (a day, a
week, a month: `1d`, `1w`, `1m`; default `1w`), and comes back then. The reason is required, and the note, `hive read` and
what an assistant reads first (*Left for later*) say it is not settled, with the date and who left it. Keeping or editing it ends the wait
sooner. The commit says `defer:`. The page calls it *Later*.

### Set up

#### `hive init [--in-repo] [--about TEXT]`

Create the hive. `--in-repo`: a folder of the git repository it is in, next to the rest. `--about`: what it is
for, as `hive about` says it.

#### `hive about [TEXT]`

What the hive is for, in one or two sentences (300 characters at most): what goes in it, and what does not. It
is the `description` of its `index.md`, committed, so it travels with the hive. Assistants that reach several
hives at one address read it to pick the one to write to. No text: what it says now.

#### `hive use [topic/] [--remove]`

Write `.hive.yaml` in this folder: work started here goes to that topic (`add`, `context`,
`review`, and the assistant's tools). No topic: show which one this folder uses. `--remove` deletes
the nearest `.hive.yaml`.

#### `hive hives [add NAME PATH | switch NAME | remove NAME]`

Your hives by name, in `~/.config/hive/hives.yaml` (`$HIVE_CONFIG`), not in any hive. No
argument: the names and their paths, `*` on the one in use. `add` checks there is a hive there;
`switch` makes it the one every command uses, without `--hive` or `$HIVE_HOME` (assistants already running keep
theirs); `remove` takes the name off the list and leaves the hive as it is. A name is a letter, then
letters, digits, `-` and `_`. Then `--hive NAME`, `NAME:address` for an item there, and the
browser's list of hives (`/h/NAME/`, the same token).

#### `hive sync [--busy] [--remote NAME] [--setup] [--check] [--every off|1m|5m|10m|1h|2h]`

Share the hive through its git remote, with no conflict for anyone to resolve: fetch, merge what other
clones pushed, check the result, push; again when another clone pushed first. Items are merged by
Hive's merge driver (below); a file edited on one side and deleted on the other keeps the edit; an item
moved on one side and changed on the other is one item again where it was moved to. `--busy` leaves
HEAD and the working tree alone (an assistant mid-work): the merge is made in git's objects and pushed, and
the clone catches up at its next idle sync. `--setup` only sets this clone up (`hive init` does it for a
new hive); `--check` only checks: every file reads, no key twice, no conflict marker, no handle on two
items; `--every` only sets how often `hive serve` syncs this clone (`off`: after each change made here, and on
*Sync*, no schedule). Exit 2 when the merge does not check (nothing is pushed) or git fails.

What a merge could not combine is kept, both versions, and the item tagged `@merge-conflict`: `hive
review` lists it as *two versions kept by a merge* until someone reads it and keeps it (`hive keep
ITEM`, or `hive tag ITEM --remove @merge-conflict`).

#### `hive github [setup --app-id N --key FILE | repos | share OWNER/REPO | clone OWNER/REPO [PATH] [--name NAME]]`

Sync with GitHub as a GitHub App ([guide](GITHUB.md)): no SSH key or personal token, and a token per
repository that lasts an hour, with *Contents: write* only. `setup` checks the App's id and key with GitHub
and keeps them in `github/` beside `hives.yaml` (`HIVE_GITHUB_APP_ID` and `HIVE_GITHUB_APP_KEY`, a key
file, instead). Without a word: the App and where it is installed. `repos`: every repository it reaches,
private or empty. `share`: this hive through `https://github.com/OWNER/REPO.git`, an empty repository or
one holding this hive. `clone`: the hive in it (at its top or in one of its folders), at PATH (default: the repository's name), listed as
`--name` (default: the repository's). A hive whose remote the App reaches asks it, and only it, for
github.com (its own git config); every other remote uses this machine's SSH key or saved token. Hive
never creates or deletes a repository. Needs the `github` extra.

#### `hive batch [-m MESSAGE] [--evidence TEXT] [--dry-run] [--revision COMMIT] [--key NAME] < commands`

Write commands, one per line as typed in a shell (without `hive`), in one commit or none. A quote
may span lines; a trailing `\` continues a line; `#` starts a comment. `--name` gives an item an
address a later line can use. Only writes: `add edit link move tag done delete keep`; 200 at most.

`--dry-run` says what it would do and keeps nothing, with the commit the hive is at; `--revision` that commit, on the
real one, refuses it if a note it changes or links to was changed since. `--key NAME` names the change: run again with
the same key, it is not made twice.

#### `hive mcp [--http [--port N] [--host H]] [--public URL [--hives-folder DIR]] [--call TOOL NAME=VALUE…]`

The tools for assistants, over stdio. `--http` serves them at a URL with a bearer token (printed, with
the `claude mcp add` line). `--public URL` serves every listed hive to assistants anywhere, signed in by
passkey: see [From outside](#from-outside-hive-mcp---public). `--call` runs one tool from a shell; a
name given twice is a list.

#### `hive access [invite | remove | group | grant | revoke | disconnect | forget | rename | allow-redirect | rotate]`

Who may reach which hive through `hive mcp --public`. Alone, it lists people (admin or not, their
passkeys, their assistants), groups, grants and the return addresses assistants may use.

| | |
|---|---|
| `invite NAME [--admin] [--device D] [--url URL]` | prints a link that saves one passkey, once, within 15 minutes; the URL is remembered. Inviting someone again lets them save another passkey (a new or lost device). `--device` names it (iPhone, work laptop). An admin reaches every hive. |
| `remove NAME` | the person, their passkeys, their grants and their assistants |
| `group NAME [MEMBER…]` | the group's members, replaced; none: the group and its grants are gone |
| `grant HIVE NAME\|--group G [--write]` | read, or read and write, one hive; `tools/NAME`: that toolbox's tools that read, read only, or every one it has now (`--write`); `tools/NAME/TOOL`: that tool too |
| `revoke HIVE NAME\|--group G` | |
| `disconnect NAME [AGENT]` | the person's assistants, or the one with that name |
| `forget NAME [N]` | alone, the person's passkeys, numbered: the device named, where it lives (Apple Passwords, Google Password Manager, 1Password… when it says), synced or this device only, the browser that saved it, when last used; with N, that one removed (a lost device): they are signed out everywhere, their assistants renew on their own. Not their only one: remove the person instead. |
| `rename NAME N DEVICE` | passkey N's device, renamed; empty: no name |
| `allow-redirect HOST [--remove]` | a host assistants may send people back to, over https, besides claude.ai, chatgpt.com and this machine (http there); that host only, `*.example.com` for any under it |
| `rotate` | a new key: every assistant connects again, every invite and sign-in is void; passkeys stay |

#### `hive tools [add NAME --shared|--isolated -- COMMAND… | remove NAME]`

Toolboxes: stdio MCP servers, started on this machine by their command, offered from outside at
`URL/mcp`, their tools named `NAME_TOOL`, to the people granted `tools/NAME` (`hive access grant tools/NAME PERSON [--write]`).
Alone, it lists them. `add` starts it once and lists its tools; with a name already there, it changes it.
How it runs is required: `--shared`, one process for everyone; `--isolated`, one per person, each in a folder of
their own with `HIVE_PERSON` set (all of one person's assistants share theirs). Each tool reads or changes things as its server says (one that says nothing changes
things): *Read only* leaves the tools that read. Each person's tools are switched on by name; a new tool is used by no one until then. See
[OUTSIDE.md](OUTSIDE.md#toolboxes).

#### `hive log [PART=LEVEL…] [--reset]`

What `hive serve` and `hive mcp` log: a line per event on stderr, never in a file of Hive's own. The service
manager or Docker keeps it (`~/Library/Logs/hive.log`, `journalctl --user -u hive`, `docker compose logs hive`).
Each part has its own level: `debug`, `info`, `warning`, `error` or `off`.

| Part | What it logs |
|---|---|
| `calls` | each tool an assistant calls: the tool, the hive, the client and its person, how it ended, how long it took. Never what it was given or what it answered |
| `access` | sign-ins, passkeys saved, assistants allowed or denied, each change made on Manage |
| `sync` | each sync round: what came in, what went out, what was refused |
| `toolbox` | toolbox servers started, stopped or failing; at `debug`, each line they write on stderr |
| `github` | what went wrong with the GitHub App |
| `server` | started, and what went wrong |

At the start, `$HIVE_LOG` sets them: `error,calls=info` when it is not set (`hive mcp` over stdio: `error`). A level
alone sets every part, `PART=LEVEL` one part, and the later one wins: `HIVE_LOG=warning,access=info`. While a server
runs, `hive log sync=debug` changes one part: it takes it within seconds, with no restart. What `hive log` sets is
kept in `log.yaml`, beside `hives.yaml`, on top of `$HIVE_LOG`. Alone, it shows each part's level; `--reset` goes back
to `$HIVE_LOG`. `$HIVE_LOG_FORMAT=json` writes a JSON object per line. With `--public`, *Manage* shows the last
2,000 lines and sets the levels too ([MANAGE.md](MANAGE.md#logs)).

```text
2026-12-20T21:04:05Z INFO calls tool=hive_add hive=trip by=claude-ai/1.0@alex result=ok ms=12
2026-12-20T21:04:09Z INFO access assistant allowed person=alex hive=* client="Claude"
```

#### `hive reindex` · `hive completion [bash|zsh|fish]`

Rebuild the cache index from the files · print the shell completion setup: add
`eval "$(hive completion zsh)"` to `~/.zshrc` (or `bash` to `~/.bashrc`; `fish` to a file in
`~/.config/fish/completions/`). Commands, flags, topics, tags and item names complete, so do the
names of your hives after `--hive` and in `hive hives remove`, and `mika:` completes what is in
that hive.

## The assistant's tools (MCP)

An assistant writes as itself (its client's name, e.g. `claude-code/2.1`), never as a person: what it
writes shows "New from" it until a person keeps it. A topic is required for `hive_add` unless
the folder's `.hive.yaml` names one, or the call corroborates an existing item. List parameters take a list, or the same name twice with
`--call`. An error is one line starting with `error:`, saying what to do instead, and an error to the client (`isError`).
A tool answers in text only, as a model reads it: a client may show the model the data alone when there is
data. From a terminal, `hive mcp --call TOOL ... format=json` gives the answer as data; an error is then
`{"error": {"code", "message"}}`, its code one of `refused`, `not-found`, `repeat`, `needs-force`, `changed`, `busy`,
`read-only`, `which-hive` (at the one address, the hive is not said and more than one fits), `denied`, `unexpected`. Every write ends with the id of its change, for `hive_undo`.

| Tool | Parameters |
|---|---|
| `hive_context` | `topic`, `about`, `full` (all of it, up to 16,000 characters; else the most important part, up to 8,000, and how to get the rest) |
| `hive_list` | `topic`, `tags`, `words`, `since`, `all`, `page` (100 notes each, with `all`), `hive` |
| `hive_read` | `item` (required; a list reads several, 20 at most), `diff`, `related`, `about` (only what it says of these words; on a topic, every note, with how many say it), `hive`, `full`, `page`: one note without `about` is always whole; `about` and several notes give up to 6,000 characters (16,000 with `full`), a long part cut around what says it (1,600 characters, 4,000 with `full`), and the rest in pages, each ending with the call for the next; what to know of a note (to review, changed, contradicted, replaced) comes before its parts on every page |
| `hive_add` | `text`, `topic`, `url`, `tags`, `source` (list), `based_on` (list), `replaces` (list), `remind`, `title`, `corroborate`, `new`, `kind` (`finding` or `decision`), `description`, `verdict` |
| `hive_edit` | `item` (required), `text`, `source` (list), `append`, `find`, `correct`, `title`, `description`, `kind`, `verdict`, `verdicts` (a topic), `remind`, `version` (as `hive_read` gave it: refused if the note changed since); a note to review, given new `text`, is kept; an `append` alone leaves it to review |
| `hive_link` | `item`, `rel` (`source`, `based-on`, `contradicts` or `refines`), `to` (list), `remove` |
| `hive_move` | `item`, `to` |
| `hive_tag` | `item`, `tags` (required), `remove` (true: takes them off) |
| `hive_done` | `item` (required), `result`, `based_on` (list), `replaces` (list), `ruled_out`, `source` (list), `title`, `description`, `verdict` |
| `hive_delete` | `item`, `force` |
| `hive_undo` | `change` (default: the caller's last change) |
| `hive_review` | `diff`, `topic` (only there), `full` (all of them; else the 15 most urgent and how many more) |
| `hive_keep` | `item` (required: an item, or a file or an item that changed: all that is based on it), `checked` (what you checked), `snapshot` |
| `hive_defer` | `item`, `why` (both required), `until` (`1d`, `1w`, `1m`; default `1w`) |
| `hive_batch` | `operations` (list, required), `message`, `dry_run` |

`hive_batch` takes the other tools as data, so no text needs quoting: `op` is a tool's name without `hive_`, `args` its
parameters, and `as` names what it makes for the operations after it. The answer says what each did.

```json
[{"op": "add", "as": "rail", "args": {"text": "The pass costs 80,000 yen", "topic": "trip/", "source": "smartex"}},
 {"op": "done", "args": {"item": "Which pass?", "result": "The 14-day one", "based_on": ["$rail"]}}]
```

`corroborate=true` adds the caller's source to the item it repeats. `hive="mika"` reads one of the
person's listed hives; `item="mika:tokyo/x"` too. At the one address from outside (`URL/mcp`), every tool takes
`hive=`: see below. Read tools (`hive_review` among them) are marked
read-only, `hive_delete` and `hive_batch` destructive. `hive_undo` takes back the assistant's own last change, as
`hive undo` does a person's.

## From outside: `hive mcp --public`

Assistants and chatbots that run elsewhere (claude.ai, ChatGPT, Claude Code on another machine) reach
your hives through MCP's sign-in (OAuth), with no client id, no secret and no outside service: a
person signs in with a passkey and allows each assistant once. Optional: without it, nothing changes.
Step by step, with passkeys and what to do when something fails: [OUTSIDE.md](OUTSIDE.md). The design and its reasons: [design/ACCESS.md](design/ACCESS.md).

1. `pip install 'hive[public]'` (or `uv tool install --with webauthn …`).
2. `hive access invite you --admin --url https://hive.example.com`
3. `hive serve --install --public https://hive.example.com` keeps one process running at login:
   the page on this machine (127.0.0.1:8800, its token) and, for your proxy, everything from outside
   on 127.0.0.1:8801 (`--public-port`). Point the proxy (Traefik, below) at 8801. Open the invite
   link: your device saves the passkey. `hive mcp --public https://hive.example.com` serves the
   outside part alone (`--port`, `--host`), without the page here; run one or the other, not both.
4. `https://hive.example.com`, signed in, opens the hive you opened last. At the bottom left,
   the assistant button opens *Connect an assistant*: the address and commands, each with *Copy*, the hives
   and toolboxes it reaches, and *Your assistants*, with *Disconnect*. In an assistant, add it as an MCP server, `https://hive.example.com/mcp`:
   it opens a sign-in page, then *Allow*. Claude Code:
   `claude mcp add --transport http --scope user hive https://hive.example.com/mcp`. On this machine, the page
   has the same button.

`URL/mcp` is every hive the person reaches and every toolbox they may use, less what *Allow* or *Manage* took
from the assistant: per hive, none, read only (kept, should the person write later), or as its person; per toolbox, its tools. What an assistant may do
is checked on every call: a hive without a grant is not there for it, a read grant refuses the tools that write.
There is no default hive:

- Each tool takes `hive=`, listing only the hives it may use there; a note named with its hive (`trip:[a1b2]`,
  `trip:plans/`) says it too. With one hive to choose from, `hive=` is not asked; with several and none named, the
  call is refused: "which hive? hive= one of: …".
- `hive_context` and `hive_review` with no hive go through every hive it reaches; `hive_context` starts with
  "Hives you reach:", each with can read and write or can read, and what it is for (`hive about`).
- With more than one hive, each answer starts with the hive it is about: "In trip:".
- A toolbox's tools are there too, named `BOX_TOOL` (`files_write_file`), their description starting `[BOX]`.
- When what decides its tools changes (a grant, a group, its limits, a toolbox and its tools, the hives served),
  from *Manage* or from `hive access` and `hive tools` in a terminal, a connected assistant is told within a few
  seconds to list its tools again: `notifications/tools/list_changed`, on `subscriptions/listen` for MCP 2026-07-28.
  An app that ignores it lists them again at its next start.

`URL/h/NAME/mcp` is that hive alone: its token works there only, other hives (`hive="…"`) are those
its person may read, and no toolbox is there. A change is
written as the assistant, for its person (`claude-ai/1.0@alex`). A hive listed while it runs is served at
once, here and on the page on this machine; one listed again under the same name with another folder
is served from the new folder at the next call.

In a browser, `https://hive.example.com/h/NAME/` shows the hive's page, as `hive serve` does, signed
in with the passkey: on a read grant it changes nothing, on a write grant a change is written as the
person (`human:alex`). Its list of hives holds those they may see; bottom left, *NAME · Sign out*.
Someone with no hive shared sees "No hive is shared with you yet: ask an admin." An admin has the hive's
*Sync* there too, and *Add a git remote to share it*, when `hive serve --public` serves it; adding or removing hives
from the list and restarting the server are not served there, admins included.

#### Manage

*Manage*, the cog at the bottom left of the page, is `hive access` in the browser: from outside for admins
only, and on this machine (with `--public`) for whoever has the page's token.
It has four tabs, five with toolboxes. Under the tabs, a line says what the tab holds, with its button to add one
(*New hive*, *Invite*, *New group*, *Add a toolbox*).

- *Hives*: each with who it is shared with, or "Only admins". Open one for *What it is for* (`hive about`;
  *New hive* asks it too) and *Who has access*: pick a person or group and *Share*; each row is *Read* or
  *Read & write*, with **×** to remove access. Below, the assistants that reach it: open one to limit it,
  **×** to disconnect it. An assistant at `URL/mcp` opens on each hive its person reaches (*None*, *Read*,
  or *Read & write* where its person may) and each toolbox (its tools); one at `URL/h/NAME/mcp` on *Read only*.
- *People*: *Invite* (their name; whether they are an admin) shows the link once, with *Copy*: send it, it works
  once, for 15 minutes; this browser tab keeps it, so the person has *Copy link* until it expires. Open a person
  for their passkeys (remove one for a lost device, not their only one: they are signed out everywhere, their
  assistants stay connected), their assistants (opened, the same; **×** disconnects), and the hives they reach, on their own or
  through a group; *Admin: can manage everything*; *Remove NAME*.
- *Groups*: *New group*; open one to change its members and what it may do in each hive.
- *Toolboxes*: each toolbox, how it runs, its tools with what each does and who may use it; open one to switch its
  tools on per person, group or assistant; on this machine, *Add a toolbox*, *Edit*, *Remove NAME*. From outside,
  with none yet, it says where one is added.
- *Security*: *Reset all tokens* (type "reset"): every assistant is disconnected and everyone signed out; invites
  not used yet stop working; people, passkeys and grants stay.

*New hive* asks only a
name: the hive is made (as `hive init` does) in `~/hives` (or `--hives-folder DIR`), listed, and
served at once. On this machine, *Add a hive* takes a name, its folder and what it is for, as the menu of hives does. Removing a hive from the list stays on the
server. *On GitHub*, with a GitHub App (`hive github`): the hives on GitHub that are not here
yet (the App's repositories with something in them that no listed hive syncs with), each with *Clone*: a
name, and the hive is cloned in that folder, listed and served at once.

From outside, anyone but an admin gets "Not Found" from its data (`/api/access`). Making someone an
admin, removing a person and a new key want the passkey used in the last 5 minutes: else *Confirm it
is you* asks for it again. On this machine there is no passkey: the page asks a plain yes first
("Remove sam? …"). No one removes themselves, nor the last admin, nor takes admin away from the last
admin.

Behind Traefik (it passes the host on, as Hive requires):

```yaml
http:
  routers:
    hive:
      rule: Host(`hive.example.com`)
      entryPoints: [websecure]
      tls: {certResolver: letsencrypt}
      middlewares: [hive-limit]
      service: hive
  middlewares:
    hive-limit:
      rateLimit: {average: 20, burst: 40}
  services:
    hive:
      loadBalancer:
        servers: [{url: "http://127.0.0.1:8801"}]
```

In a container, `--public-host 0.0.0.0` (`hive serve`; `--host` for `hive mcp --public`) on a network only the
proxy reaches; the image `ghcr.io/cyrilpeponnet/hive` does it for you ([DOCKER.md](DOCKER.md#put-it-online)).
Passkeys belong to the host
they were saved on: on `http://localhost:8801` (it works without a certificate there) for a try,
then again, with a new invite, on the real one.

## Environment

| Variable | |
|---|---|
| `HIVE_HOME` | the hive (default `~/.hive`) |
| `HIVE_CONFIG` | your list of hives (default `~/.config/hive/hives.yaml`) |
| `HIVE_TRIGGER` | who is acting: `human:you`, `claude-code/2.1`, `process:research` (an agent's name of its own: `hive_context` starts with its open to-dos and last changes). Else an agent's shell says so (`AI_AGENT`, `CLAUDECODE`), else the person. For the MCP tools, a person's name is ignored. |
| `HIVE_NOW` | the time to act at (ISO 8601), for examples and tests |
| `HIVE_CACHE` | the cache (default `~/.cache/hive`): the index, other hives fetched, repositories found |
| `HIVE_MCP_TOKEN` | the token `hive mcp --http` asks for (else a new one each start) |
| `HIVE_ACCESS_KEY` | the key `--public` signs with (the service does not get it), 32 characters or more (else `access/key`, beside `hives.yaml`) |
| `HIVE_LOG` | what a server logs, by part: `error,calls=info` unless set ([`hive log`](#hive-log-partlevel---reset)) |
| `HIVE_LOG_FORMAT` | `json`: a JSON object per line, else text |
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
    README.md              the topic's page: its summary (type: Topic)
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
- resource: /trip/itinerary.md                    # an item it is based on
  x-hive-based-on: {seen: e7763d9438ba, reviewed: '2026-11-02T09:00:00Z', by: claude-code/2.1, evidence: …}
x-hive-handle: 2ea8
---
The text, in Markdown.
```

| Field | |
|---|---|
| `type` | `Note`, `To-do` (with `resource`: the URL to read) or `Topic` |
| `status` | `open` or `done` for a to-do; `deprecated` with `superseded_by` for a replaced item |
| `sources` | text sources; items it came from (`x-hive-source`, pinned) and is based on (`x-hive-based-on`, pinned): `seen` is the commit it was read at, `reviewed`/`by`/`evidence` the last keep |
| `x-hive-evidence-files` | files it cites: `path`, `repo`, `blob`, `at`, `by` |
| `verified` | `[{by, at}]`: who kept it |
| `x-hive-remind`, `x-hive-remind-at` | the `--remind` it was given (`3m`), and when it is getting old |
| `x-hive-snapshot` | `{by, at, note}`: a snapshot, true then; what it is based on is not checked any more |
| `x-hive-closed` | `{by, at}`: who closed it; the result is written under its text as **Result.** |
| `x-hive-handle` | the short id, kept across moves |

Keys Hive does not know are kept as they are. A link written in the text is `[label](to.md "based-on")`,
or `[[to|label|based-on]]` before Hive expands it.

A hive written before the one vocabulary (`x-hive-relies`, `x-hive-for`, `stale_after`,
`x-hive-record`, `"depends-on"` links, "Where things stand in") is migrated once, in one commit:
`python scripts/migrate_vocabulary.py [HIVE]`, from a checkout, in Hive's environment. Run again, it
changes nothing.

### Merging

A hive's `.gitattributes` says `*.md merge=hive`, and each clone's git config names the driver
(`merge.hive.driver`, set by `hive init` and `hive sync --setup`; without it git merges as it always
does). It runs the Python Hive was set up with, or `hive` on the PATH once that one is gone; `hive sync`
points it at the current one again. An item the driver itself fails on is kept whole, both versions, and
tagged `@merge-conflict` like any other. The driver, `hive merge-driver %O %A %B %P`, merges an item three ways, key by key; a key only
one side changed takes that side's value. When both changed it:

| What | Merged |
|---|---|
| `tags` | what either side added is in, what either side removed is out; `@pinned`, `@done`, then the rest sorted |
| `sources`, `x-hive-links`, `x-hive-evidence-files`, `x-hive-under`, `verified`, other lists | entries added on either side kept, removed on either side gone unless the other side changed them; a source is known by its `resource`, a link by `to` and `rel`, a cited file by `repo`, `path` and `section` |
| a pin (`x-hive-based-on`, `x-hive-source`, a link's `seen`…) | the later `reviewed` |
| `generated`, `x-hive-closed`, `x-hive-snapshot`, a cited file's version | the later `at` |
| `x-hive-added-by`/`-at` | the earlier: who added that source first |
| `x-hive-remind`, `x-hive-remind-at` | the earlier `remind-at` (it asks again the sooner); a date beats `ever` |
| `x-hive-handle` · `okf_version` · any other timestamp | the smaller · the higher · the later |
| removed on one side, changed on the other | the change |
| any other value (`title`, `description`, `type`, keys Hive does not know) | ours, theirs recorded under `x-hive-merged`, tagged `@merge-conflict` |
| the text | one side's change; both appended: both, upstream's first; one appended: the other's text and the paragraphs added; else `git merge-file`, and when that conflicts, both, under **Other version, kept by a merge:**, tagged; **Result.** stays last |

A file without frontmatter is merged as text; a side whose frontmatter does not read is kept whole,
fenced, under **Other version**. The driver always exits 0. The rules, and why, are in
`hive/core/merge.py`.

### `.hive.yaml`

Written by `hive use` in a folder (a repository, usually); the nearest one up from the current
folder applies.

```yaml
topic: api/
id: b61b          # the topic's page id: the folder follows the topic when it moves
```

### `hives.yaml`

Your list of hives, written by `hive hives add`; a path may start with `~/`. `current`, written by
`hive hives switch`, is the one in use.

```yaml
hives:
  research: ~/Dev/hive-research/notebook
  mika: ~/hive-mika
current: research
```

### `toolboxes.yaml`

Beside `hives.yaml`, written by `hive tools add`: each toolbox, the command that starts
it, how it runs (`run: shared` or `isolated`), and what each of its tools does (`reads` or `changes`). Who may use which tool
is in the access database. Their folders are in `access/toolboxes/NAME/`; each call is logged (`calls`).

```yaml
files:
  command: [npx, -y, '@modelcontextprotocol/server-filesystem', .]
  run: isolated
  tools: {list_directory: reads, read_text_file: reads, write_file: changes}
```

### `log.yaml`

Beside `hives.yaml`, written by `hive log`: the levels set while servers run, on top of `$HIVE_LOG`. `hive log --reset`
removes it.

```yaml
levels: sync=debug,calls=off
```

### `access/`

Beside `hives.yaml`, for `hive mcp --public`: `access.sqlite` (people, passkeys' public keys, groups,
grants, assistants with their refresh token's hash) and `key`, the one secret. The folder is `0700`, the
files `0600`, and Hive refuses them when others can read them. Losing it means inviting people again;
nothing in a hive is lost.

## Exit codes

| Code | |
|---|---|
| 0 | done |
| 1 | `hive review`: something is to review |
| 2 | refused or failed: the message says why, and what to do instead (`hive sync`: nothing pushed) |
| 130 | interrupted |
