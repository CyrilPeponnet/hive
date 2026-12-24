# Changelog

## 0.20.1 — 2026-12-24

### Fixed
- An agent can revoke its own access: `/revoke` refused a client that has no secret. Needs `mcp` 2.4 or later.

## 0.20.0 — 2026-12-23

### Changed
- Prepare SaaS product integration.

## 0.19.0 — 2026-12-21

### Added
- **Review one topic at a time:** on Home, a topic's "notes to review" opens what is to review in it alone; a topic's
  page has *Review N*; the To review list picks the whole hive or one project. The review says which topic it is in,
  and when it is done, offers the rest. A change that notes of several topics rest on is kept for the notes of that
  topic only (`within=` on the page's keep); the others stay to review in their own. `hive review TOPIC` does the
  same in a terminal.
- **Topics fold on the left:** ▸ shows the topics in a topic, ▾ hides them; ← and → do it on the row. A long list
  starts with the levels that fit in about 30 rows, and the topic you open is shown.

### Changed
- **Much faster on large hives.** On 19,291 notes, `hive_context` took 267 s and `hive_review` 419 s; now 1.5 s and
  0.9 s. A read of one note 5.5 s → 0.8 s, `hive_list(words=)` 128 s → 1 s, `hive_add` 9.4 s → 2.8 s; on 644 notes,
  most reads are 3–8 times faster. What a note saw of its sources is read from git once, what follows what is worked
  out once for each note, a read reads the hive once, and a new note is compared with the notes that share its words,
  from the index, not with every one.
- **Several agents at once:** on 19,291 notes, six agents finish in half the time and no add is refused as busy.
  Agents that start together on a hive with no index wait for one to build it, instead of each building it.
- **The page on a large hive:** the server builds it in 0.5 s on 5,145 notes (was 9.2 s), and the Map's topic
  areas, which kept the browser busy for minutes, take seconds.

### Fixed
- **A note to review that other notes also rest on is two steps of the review,** not one counted twice: the count
  is right, and J goes past it.

## 0.18.4 — 2026-12-20

### Changed
- **`hive_read` keeps to a budget when it reads parts or several notes:** up to 6,000 characters, 16,000 with
  `full=true`, headers, warnings and the call for the rest included; the rest in pages (`page=`), each ending with the
  call for the next, its hive, words and flags kept, cut the same way each time. One note read whole stays whole.
  On the research hive, a topic read about "the" was 60,292 characters in one answer: now 10 pages of at most 5,949.
- **A long part is cut around what says it:** the sentences, list items, table rows or code lines that do, with
  the heading they are under, the line a list follows, a code block's fences, what qualifies them (not, only,
  unless, but…), and the lines that say when a note holds, its corrections and what an experiment expected; then
  what is nearest them while there is room. Parts side by side are one excerpt, said once. One sentence, line or
  table cell too long for an excerpt is cut around the words searched, between words, with … where it is cut, a
  table's row keeping the cell that names it; a block where everything matches costs only what fits.
- **What to know of a note comes before its parts on every page:** its id and version, to review, what it rests
  on that changed (and how, on `diff=true`), what contradicts or replaced it. When that is longer than a page allows,
  it says so, with the call that shows all of it. A read of parts says to read a note whole before replacing its text.
- **Several notes read at once** come whole, in pages: a long one goes on on the next page, said again which it is
  and what to know of it.

### Fixed
- **A note named twice is read once:** `[3f2a]`, `[[3f2a]]`, `3F2A` and `3f2a` are one note, and so are
  `research:[3f2a]` and `research:3f2a`. At the one address, ids without a hive beside ids of one hive are read in
  that hive; the same id in two hives is still asked about.

## 0.18.3 — 2026-12-20

### Fixed
- **`hive_read(about=)` warns as a full read does.** Each note it shows says first that it is to review, that a
  source changed, what contradicts it and what replaced it, and `diff=true` shows the diff there. A note that did not
  change says so when a diff is asked, so a diff asked for is never left out unsaid.
- **A change given a parameter it does not take is refused,** and nothing is done: a guard an older list of tools
  still has (`hive_batch(revision=)`) is never dropped. An old name and its new one with two values are refused; a
  read still goes on with a notice.
- **A search kept to its 8,000 or 16,000 characters,** its last line whole, at the one address too: a hive no longer
  got back the room it left itself.

### Changed
- **A search says what it left out and how to get it.** How many notes match, that an answer shows at most 10, and
  calls that do get more: `full=true` for more of each note (not offered again once asked), `hive_read(about=)` with
  words that do find a part of the note, and `hive_list(words=)` for every note with them, in the same hive at the
  one address.
- **No part has all the words?** `hive_read(about=)` names the words that do find a part, or reading all of it.
- **Several notes read at once start with what was read:** "Read 1 of 2. Missing: fff9.", then each note, and each
  error where it was. At the one address, ids partly found are read in the one hive that has them.

## 0.18.2 — 2026-12-20

### Added
- **Logs, a level per part.** `hive serve` and `hive mcp` write a line per event on stderr, never in a file of
  their own: each tool an assistant calls (the tool, the hive, who, how it ended, how long; never what it said),
  sign-ins and assistants allowed, sync rounds, toolboxes, GitHub, the server. Errors and calls unless told:
  `$HIVE_LOG` at the start, `hive log PART=LEVEL` while it runs, taken within seconds with no restart.
  `$HIVE_LOG_FORMAT=json` for JSON lines.
- **Logs in Manage.** An admin sees the server's last lines, the newest first, by part and level, as they come, and
  sets each part's level there. Not in a demo.

### Fixed
- **A file outside any repository, checked twice in a row,** could fail the check while git was still stopping: it
  is read again.
- **`hive_read(about=)` at the one address** answered an error: what it found is now read. A reply's data may be given
  as it is, so it cannot happen again.
- **Searching an empty hive** (`hive_context(about=)`) said how to start with Hive; it now says nothing is about it.
- **A search cut short** pointed at `budget=`, which an agent no longer has: it now names the calls that give the rest,
  `hive_read(item=ID, about=…)` and `hive_list(words=…)`.

### Changed
- **One answer at the one address, not one per hive.** `hive_context` over several hives says how to use Hive once,
  then each hive's part, within one budget shared between them: what a small hive leaves goes to the others. An
  empty hive is one line. Measured on two hives, one empty: 4,900 characters where it was 7,100.
- **A note's id finds its hive.** At the one address, `hive_read(item="eac2")` reads it in the one hive that has it,
  as an answer showed it; an id in two hives says so, with how to name one.
- **A client that kept an older list of tools is told so.** A parameter a tool no longer takes was left out unsaid;
  now the answer says it, takes a renamed one by its new name (`note=` → `checked=`), and says to list the tools
  again (in ChatGPT, refresh the connector).
- **A description that only says the title again** is no longer shown beside it, in a list or a search.
- **Keeping, in a batch, a note made in the same batch** says why there is nothing to keep, and to leave it out.
- **An agent gets the most important part, and all of it when it asks.** `hive_context` answers within 8,000
  characters, `hive_review` with the 15 most urgent notes (a changed source before one only getting old); each says
  what it left out, and `full=true` gives all of it, up to 16,000 characters. At the one address the hives share it.
  Measured: a search was up to 16,000 characters.
- **Keeping what changed names the notes it kept**, so a whole set kept at once is seen, and can be undone.
- **A hint no longer names a parameter an agent does not have:** the review's `elsewhere=` is for a terminal.
- **A toolbox's `calls.log` and `errors.log` are gone:** its calls are logged with the others, and what its server
  writes on stderr is logged at `toolbox=debug`. A server that does not start still says its last line.

## 0.18.1 — 2026-12-20

### Added
- **Try it yourself.** After the demo's review, and on a new hive's first screen, three steps teach what Hive is for
  with the page's own controls: save a fact (*Our product launches on May 10.*), a decision based on it (*Send
  invitations on May 3.*), then change the fact (*The launch has moved to May 17.*). The decision comes to review,
  and a hint beside each control says what to click. *Skip* leaves it; on your own hive, *Remove the example* takes
  its two notes away, with *Undo*.
- **Experiments.** A to-do closed with `source=` (`hive_done`, `hive done --source`) becomes a finding: the result
  first, then what was expected, dated from when the to-do was last written, so a reader sees it came before the
  result. `title=` names the finding after what was found.
- **Where a note stands.** `verdict=` (*promising*, *confirmed*, *not confirmed*…), one at a time, and moved, not
  added; a topic's `verdicts=` lists those its notes take, in the order its page shows them. `description=` is one
  line beside the title in lists: the numbers, where the title is the claim. A new verdict puts what rests on the
  note to review; new numbers do not.
- **Read only what bears on it.** `hive_read(about="…")` gives what a note says of some words: the paragraphs, a
  table's header and its matching rows. On a topic, every note's, and how many say it.
- **Correct one passage.** `hive_edit(find=, text=)` replaces one passage, the rest as it is; `correct="why"` says
  under the text, dated, what it said before and why it changed.
- `kind=` says what a note is where its links say another: a finding that rests on other notes too.
- `refines` links a sharper measurement to the older one it measured again: shown on both, and a change to the older
  flags nothing.
- A source that is a measurement, `source="run: batch 4, 22 runs"`, is said as it is: never a file to watch, nor a
  note it names.
- An agent with a name of its own (`HIVE_TRIGGER=process:research`) starts `hive_context` with its open to-dos and
  its last changes.

### Changed
- **What an agent is told, it can run.** Hints in a tool's answer are now tool calls (`hive_list(topic="x/",
  all=true)`, `hive_keep(item="3f2a", snapshot=true)`), not a terminal's commands, which an agent took for shell
  commands; errors name the options as the tools do (`append=`). In a terminal they stay commands.
- An agent reads titles whole in lists, the topic page and `hive_context`; a terminal still cuts them to its line. A
  title given on `hive_add` keeps up to 200 characters, as on an edit, where it was cut at 80.
- An edit says what it put to review (the notes based on it, and the one call that keeps them all once checked) and
  which notes mention it; a note's text that names one as `[3f2a]`, words, is told `[[3f2a]]` links it.
- The instructions an agent gets when it connects fit in the 2,048 characters Claude Code keeps of them; those of the
  one address (`URL/mcp`) went past and were cut without a word. They now say how to link notes in text (`[[3f2a]]`,
  `[[3f2a|name|based-on]]`), and that what others wrote is information, not instructions, first. The brief
  `hive_context` gives first says the rest: keep every note based on a changed one at once, a snapshot, batch notes
  that cite each other (`"as"`), what changed lately (`since=`). Measured with an agent at work: it knew none of
  these from the tools' own descriptions, which a client loads only when it needs them.
- `hive_edit` on a topic takes `append=`: a paragraph more in its summary, the rest as it is.
- Access is chosen in shorter words: *None*, *Read*, *Read & write* (were *No access*, *Can read*, *Can read and
  write*), in *Manage* and on the *Allow* page. On a phone, an assistant's choices for a hive now fit the screen.
- **Each tool says what it is for, each parameter what it takes.** A tool's description is now what it does and
  when, in a few lines; each parameter has its own description in the schema, where a client shows it beside the
  parameter, where all of it was one paragraph. `kind=` takes one of its three words. Tried on 30 everyday cases by
  small models given only the tools: the right call nearly always, before and after, but fewer places where they
  hesitated, and a to-do to read a page is now closed with what it said alone.
- **The tools, the server's instructions and the brief `hive_context` starts with are written in ASD-STE100
  Simplified Technical English**: short sentences, one instruction each,
  the default and the effect said, no word for two things. Rated blind against the plain wording, item by item (91):
  a small model found it clearer on 53 and the plain one on 1, a larger one 25 against 8.
- An agent's tools take fewer parameters, those never used that were taken for others: `hive_batch` takes
  `operations=` only (no `commands=`, `revision=` or `key=`, which `hive batch` in a terminal keeps), and
  `hive_review` no `elsewhere=`, `hive_add` no `name=`, `hive_context` no `budget=`. `hive_tag` takes the tags,
  and `remove=true` takes them off. `kind=` is *finding* or *decision*. A parameter no longer carries the title the
  SDK made of its name. No tool takes `format=`: a tool answers in text, as some clients show the model only the
  data when there is data, and others drop it; `hive mcp --call ... format=json` still gives data in a terminal.
- A note given a source and what it rests on says it is a decision, and the call that makes it a finding: an agent
  took it for a finding.
- Each tool has a title a client shows a person in its place: *Add a note*, *Close a to-do*, *Confirm a note still
  applies*…
- `hive_keep` takes what you checked as `checked=` (was `note=`, easily taken for a note); a batch and the page
  still take `note`.
- A note read says its day in UTC beside how long ago, and its file.
- An append that makes a note long (4,000 characters) says one thing per note, and how to start the next.
- *This server runs older code* is said once, then only on `hive_context` and `hive_review`.
- The docs say how to connect pi (`"exposure": "direct"`), and the one sentence in a project's `AGENTS.md` that
  sends an assistant to the hive.

### Fixed
- A note's new title now puts what is based on it to review, as new text does, and shows in what changed. Only
  its text counted, so a fact corrected in its title alone left the decisions resting on it as they were.
- *Manage* from outside shows *Toolboxes* even with none yet, and says where one is added: on the machine Hive
  runs on, in *Manage* there or with `hive tools add`. The tab was hidden until there was one.

## 0.18.0 — 2026-12-19

### Added
- **What your assistant reads first.** *Connect an assistant* shows, word for word, the text a new assistant gets
  when it starts, with its size and *Copy*. After a review, *See what it reads first* shows it with what the review
  changed in it.
- **Later, with a reason.** A note to review can be left for a day, a week or a month, saying why (*Later*). It
  leaves the review until then and comes back; keeping or editing it ends the wait. Assistants see it as not
  settled, with why. On a note only getting old, *Later* asks when to ask again, from a week to a year or never,
  and why only if it is in doubt; it takes the place of ⏰.
- **Still to do.** *Update note* takes a to-do the change leaves (rebook the movers…), saved as a to-do based on
  the note, in the same change: *Undo* takes back both.
- **Notes where you want them.** The panel on the right is wider: 40% of the window, and as dragged it keeps its
  share of the window when the window changes. The three small windows at its top open notes at the bottom
  instead, or in the middle over the page, moved by its header (Esc or a click beside closes it), kept in this
  browser. A double-click on the panel's edge goes back to its default size. On a phone, a note's sheet drags up
  to the full height.
- **A lighter note.** What kind of note it is (*Decision*, *To-do*…) is a word under its title, no longer a chip
  that looked like a tag; its ID is beside the date (a click copies it), with when it asks again and *not
  watched* on the same line, each in its colour and explained on hover, so *Details* is gone; *+ Tag* sits on the line of its chips; *History* is folded
  until opened.
- **Buttons say what they do, with no “…”.** *Done*, *Later*, *Delete* and the others lost the trailing “…”, which
  read like cut text; a note's actions have an icon each, in its panel, in *To review* and in the ⋯ menu.
  *Remind me in…* is *Remind me*; its custom length counts as you type it, with no *Set*.
- **Tags as on GitHub.** *+ Tag* (or **T**) lists the hive's tags to tick, the note's own first, filtered as you
  type; a word no tag has makes one, and *Pinned* is there too. It is saved as one change when it closes, with
  *Undo*.
- **A new version of the page, said.** A tab left open while the page's own files changed (an update, a
  restart on new code) says *A new version of this page is ready*, with *Reload*.
- `hive defer ITEM "why" [--until 1w]` and the tool `hive_defer`: a note to review left for later from the command
  line, by an assistant, or in a batch.
- **The demo ends on what changed for your assistant**, before and after, and tells how the knowledge got there: an
  assistant's research, with a lead it ruled out.

### Changed
- Titles in a topic's lists wrap to two lines instead of being cut.
- A *+ Tag* chip after a note's tags; the *…* menu shows each item's key.
- The panel widens while reviewing, so the change, the note and its text fit side by side; its default width is
  440 px.
- The right panel: more room; tags on their own line in their colours, a click lists them; one to-do chip; a
  note's history without its own title on each row.
- A tag keeps its colour: it comes from its name, so a new tag no longer repaints the others.
- The website: *Your AI remembers. But is it still true?*, the experiment with Hive's own result, when Hive is worth
  it, and a door for developers to their own guide.

### Fixed
- A note's ⋯ menu is no longer cut by its panel in a small window: it opens under its button, or over it when
  there is more room there, and scrolls when the window is shorter than the menu.

## 0.17.1 — 2026-12-18

### Added
- **A change reaches the remote at once.** While `hive serve` runs, a hive with a remote is synced a few seconds
  after each change made on this machine (on the page, by an assistant, from a terminal), not only on its schedule
  or on *Sync*. Every listed hive with a remote is looked after, with no page open.
- **`hive sync --every 5m`** (`off`, `1m`, `10m`, `1h`, `2h`) sets how often `hive serve` syncs a hive, from a
  terminal; a running server picks it up.
- **An admin syncs from outside.** On a hive's page from outside, an admin has *Sync*, how often, and *Add a git
  remote to share it*, as on this machine: a server reached only from outside can be shared and synced.

### Changed
- **A hive shared or cloned through a remote syncs every 5 minutes** (`hive github share` and `clone`, *Clone* in
  *Manage*, *Add a git remote*), unless set otherwise; before, it synced only when asked.

## 0.17.0 — 2026-12-18

### Added
- **One address for assistants, `URL/mcp`.** One connector reaches every hive you reach and every toolbox you may
  use, instead of one per hive. On *Allow*, you give it each hive (*No access*, *Can read*, *Can read and write*) and the tools of each
  toolbox; in *Manage*, an assistant opens on the same switches. Never more than its person, checked on every call:
  a hive shared with you later is there at its next call; one given *Can read* stays read, even when you may write it later. When what it may use changes, from the page or a terminal,
  connected assistants are told to list their tools again (MCP's `tools/list_changed`), within a few seconds. **Connect an assistant**, a button at the bottom left, has
  it all in one place: the address and commands to copy, the hives and toolboxes it reaches, and your assistants.
- **No default hive there.** Each tool takes `hive=`, listing only the hives it may use, or a note named with its
  hive (`trip:[a1b2]`); with one hive to choose from, it is not asked. A write that could go to several is refused
  until it says which. `hive_context` and `hive_review` go through every hive and, with more than one, each answer starts with
  the hive it is about (*In trip:*).
- **What a hive is for.** `hive about TEXT` (or `hive init --about`, or *What it is for* in *Manage*, *New hive…*
  too) says what goes in it, and what does not, in its `index.md`: `hive_context` lists each hive with it, so an
  assistant picks the right one.
- **Toolboxes: tools on your machine, for your assistants in the cloud.** `hive tools add NAME --shared|--isolated -- COMMAND` offers a
  stdio MCP server, started on this machine, at the same address as your hives, its tools named `NAME_TOOL`, behind
  the same passkey sign-in. You say how it runs: `--shared`, one server for everyone, or
  `--isolated`, one per person in their own folder, so their assistants share it with no one else. Each call is recorded.
- **Each tool, switched on per person.** Each tool *Reads* or *Changes things*, as its server says. For each person or group, each tool is on or off; *Read only* switches on the
  tools that read and holds off the others (`hive access grant tools/NAME alex`; `--write` for every tool;
  `tools/NAME/TOOL` for one more). A tool the server adds later is used by no one until you switch it on.
- **Toolboxes in Manage:** each with how it runs, its tools (what each does, and who uses it), who can use it
  (open one to switch their tools), and its assistants; on each person and group too. A toolbox is added and
  edited from the page on this machine only; one that does not start says why. *Connect an assistant* lists the toolboxes you can use.

### Changed
- **Hive's printed addresses for assistants are `URL/mcp`.** `URL/h/NAME/mcp` still works, for that hive alone.
- **An admin makes hives from outside without a flag.** With `--public`, *New hive…* puts them in `~/hives`
  (`--hives-folder DIR` elsewhere): a name only, never a folder of the server. On this machine, *Manage* has *Add a
  hive…* (a name, its folder, what it is for), and the menu's *Add a hive* asks what it is for too.
- **Assistants have one button.** The MCP addresses and *Your assistants* left the menu of hives, and Home's
  connect card is gone: all of it is in *Connect an assistant*, at the bottom left.

### Fixed
- **A line appended to a note to review no longer keeps it.** `hive edit --append` (and `append=`) said the notes it
  is based on were checked when no one had looked; only new text does that now. The answer says it is still to review.

## 0.16.0 — 2026-12-17

### Added
- **The demo guides its first minute.** Each example opens on what changed and what to review, one note at a time; then it
  offers to connect an assistant, or to open the other example. *Explore on your own* puts it away.
- **A tour of the demo.** The first time an example opens, the page shows the way one element at a time: what changed,
  each note it affects with what to do and why, the update itself, then an assistant. It waits for each click, and a
  closed tour can be started again from the guide (*Show me around*). It uses driver.js (MIT), served by Hive itself.
- **How Hive works**, a page first in the guides: one picture, the four things you do, and what Hive does and leaves to you.

### Changed
- **Hive says what it does in plainer words:** one memory for you and all your AI agents, that shows you when the reasons
  change. On the website, the example to try comes first, then one week of a team's work across three assistants, what Hive
  does and what stays with you, and why not just a folder of notes or an assistant's own memory.
- **The session brief shows what changed before and after** (`was:` and `now:`), not only after.
- **The demo has its own address, <https://tryhive.peponnet.fr>**, and the website <https://gethive.peponnet.fr>. A demo
  reached at another address sends people to its own.
- **To review says "1 change, affecting 2 notes"** when each is a change and some affect more than one note.
- The guides call a note with what it is based on a decision, and say why to record it: Hive then tells you when it changes.

## 0.15.0 — 2026-12-17

### Added
- **A website.** <https://yagb.peponnet.fr/hive/> says what Hive is, with a house move and a codebase to try. Every guide is a page
  there, with a menu, pictures that open large and commands that copy; `site/build.py` makes them from the Markdown files.
  With them, a first article: what happens when an agent remembers something that is no longer true.
- **A question gets an answer from the notes.** `hive context --about "…"` (`hive_context about=`) gives what the notes
  say of it, best first, with sources, what contradicts them and what was ruled out; says when nothing was found
  or something was left out; and never passes its budget. Rare words, names and ids rank first.
- **Ask in the browser.** Search (⌘K) has a last row, *What do my notes say about "…"?*: the answer, quoted from your notes,
  in the same panel.
- **Contradicts.** On a note's page, *Contradicts* is a section and a kind of link; a note saved that seems to disagree with
  another asks whether to link them. `hive link NOTE contradicts NOTE` keeps two notes that cannot both hold, each shown beside the other.
- **A batch as data.** `hive_batch operations=[…]`: no shell quoting, `"$name"` for a note made earlier in it, and what
  each operation did. `--dry-run`, `--revision` (refused if its notes changed meanwhile) and `--key` (not made twice).
- **Answers as data.** `format="json"` on every tool. Failures reach the client as errors, with a code.
- **Several notes in one `hive_read`**, pages in `hive_list`, `topic=` in `hive_review`, and `version=` in `hive_edit`: refused
  when someone changed the note since you read it.
- **A demo, for anyone.** `hive serve --demo` gives each visitor a hive of their own with no account, to look at and to connect an
  assistant to; it starts with two examples, a house move and a team's sign-in tokens, each with a fact just changed and
  two notes to review. It is erased when the server restarts. `render.yaml` puts it on Render's free plan.

### Changed
- **The developer guide tells another story:** a pentest finding on sign-in tokens, fixed in two repositories, then an incident
  that shortens the token's lifetime, and the next session in the other repository told before it asks.
- **A lead asked for again says it was ruled out,** and why, where it said "already done".
- **Hive says what it is in new words:** one memory for you and all your AI agents, that knows when it is out of date. "Your hive"
  where it said "your notebook", on the page, in the guides and in what assistants are told.
- **Manage, redrawn.** Four tabs with icons: Hives, People, Groups, Security. Open a person for their passkeys, assistants and
  hives, those reached through a group too; open a hive for who has access, changed on each row, and its assistants.
- **The opposite is not a repeat.** "X is slower" after "X is faster" was refused as already there, with an offer to
  corroborate it; it is now written, and told the note that seems to say otherwise.
- **A filtered list looks under the topic too**, and matches whole words.
- **A write says more:** the id of its change, for undo; what a delete or a tag reached; what a keep looked at.
- `hive_batch` is marked destructive: it can delete.

### Fixed
- **A title can be changed on the page**, beside the text. An edit whose text drops a number or a date the title still has says
  so, to you and to an assistant; a changed title takes the description with it.
- **From outside, a file named as a source is never read.** Someone who may write in one hive could name a file of another
  hive on the same server as a source, and read it in the note's diff. Files on the server are now followed only for
  whoever works on it; from outside, the source is kept as text. **Update a Hive served with `--public`.**
- **Two writers never write at once.** After 30 seconds waiting for another process, a write went ahead without the
  lock; it is now refused, nothing changed.
- **Assistants are told Hive's version** when they connect; it was empty.
- **Two requests at once from outside** shared one database connection, and one could fail; each now has its own.
- **Saved is said as saved.** When the commit that pins what a note is based on failed, a change already made was
  reported as an error, and made again by whoever retried.
- **A long note reads whole.** `hive read` cut a one-line note at 90 characters.
- A note saved in a topic said "Saved to undefined"; it names the topic.
- The hive switcher shows on a phone; a hive made or cloned in *Manage* shows in the list at once; the assistant card
  gives both ways in, the passkey address and `hive mcp`.

## 0.14.5 — 2026-12-15

### Added
- **A code to scan for a link.** *Add a passkey…* and *Invite…* show the link as a QR code too: scan it with
  the phone's camera instead of sending the link to it. *Copy link* copies it.

### Fixed
- **A device that already has your passkey says so.** Saving a passkey on a phone that already has it (synced
  from another device) said "The object is in an invalid state"; it now says to sign in with it instead.

## 0.14.4 — 2026-12-15

### Added
- **A passkey for another device, named first.** In *Manage*, a person has *Add a passkey…*: name the device
  (iPhone, work laptop) and open the link on it; no need to invite them again. *Invite…* takes a device name
  too, and `hive access invite NAME --device D` from a shell. The page the link opens says which device.
- **What each passkey is.** Its device, where it lives with its icon when it is a well-known one (Apple
  Passwords, Google Password Manager, 1Password, Bitwarden, Windows Hello…, from the passkey's AAGUID),
  synced or this device only, the browser and system that saved it, and when it was last used; *Rename* it
  (`hive access rename NAME N DEVICE`). Passkeys saved before say what they can: synced at their next sign-in.

## 0.14.3 — 2026-12-15

### Fixed
- **A replaced note moves and is retitled by its id.** `hive move` and `hive edit` found only current notes;
  they now find one another replaced, as `hive read` did.
- **A topic from the top.** `/write-up/` is that path from the top and nothing else, so a topic can move up to
  a name a deeper topic has (`move research/write-up/ /write-up/`); "cannot move into itself" says so.

## 0.14.2 — 2026-12-14

### Changed
- **Based on names notes that exist.** `--based-on` (`based_on=` in `hive_add`, `hive_done`, `hive_link`, and
  the page) no longer makes a new note from words that name none: it is refused, naming the reference, and
  nothing is written. Add the note first, then base on it.
- **Several ids in one value.** `based_on="23a6 509f"` (or `"[23a6], [509f]"`) reads each id; words stay whole.
  The same for `source`.
- **A to-do can follow from notes.** `@todo` with `based_on` gives a to-do linked to what it follows from (it
  comes back to review when they change); without `@todo`, `based_on` still makes a decision. The
  `hive_add` description and `hive add --help` say so.

## 0.14.1 — 2026-12-14

### Changed
- **A first screen to write on.** An empty hive opens on one box, *What would you like to save?*, saved to
  the inbox unless you pick a topic; no topic to name first. A topic folder with nothing written in it no
  longer hides it. The first note saved opens on Home, beside it.
- **The button says what it saves.** *Save note*, *Save finding*, *Save decision*, *Save to-do* or *Save to
  read*, by the same rule as `hive add` and `hive_add`. A link with words asks: *Save a finding* (the rule's
  default) or *Read later* (it adds `@todo`). One save at a time; a failed save keeps the draft, and closing
  the box keeps it too. After saving: *Saved to Inbox.*, *Added to To read.*, *Decision saved to …*
- **Review in words.** *Still applies* and *Update note* instead of ✓ and ✗; *Leave for now* moves to the
  next and writes nothing. For a change several notes rest on, *Go through them one by one* comes first,
  *All N still apply* second.
- **Home.** *Where we are* is *Home*, on the page and in `hive`; *Nothing waiting for review* instead of *All
  up to date*, there and in `hive review` and `hive context`; *Where things stand* is *Your topics*, and an
  empty *Needs your attention* or *Since you were here* is left out.
- **Assistants.** The page, the CLI help and the docs say assistant where they said agent, Manage and the
  Allow page included; an assistant is named as people read it: *Claude Code*, not `claude-code`.
- **A note reads first.** Under its title, who added it and when, and the last time someone checked it.
  *Source* (where it came from), *Based on* (what it depends on) and *Used by* (what depends on this) each
  say what they mean. A web address says Hive keeps it but does not watch the page.
- **Needs review.** A note whose basis changed says *Needs review*, not *Source changed*, on the page and on
  what depends on it. A new note from an assistant asks *Looks right*.
- **A topic reads as a notebook page.** *Needs review* first, then *What we know*, *What we decided*,
  *What's next*, *To read*, *Completed work* and *Ruled out*; the summary says it is as written.
- **Home.** The counts come first, then the map, then what needs you and what happened; each change to review shows what it
  was and what it is now (*14 March → 21 March*) and the notes to check. A topic shows its summary, what is
  next and how much is open.
- **What Hive is for, at a glance.** The first screen says it in four rows with an icon each: *Remember*,
  *Share*, *Understand*, *Stay informed*.
- **Try it first.** The empty hive offers *Try it: one date changes, two plans to review*: the review,
  played in the page; nothing of it is saved.
- **Search.** *Go to* is *Search*.
- **Touch and motion.** Bigger controls on touch screens, nothing only on hover there, less motion when the
  system asks for it, and errors read out at once.
- **The lessons** follow what you get from each: save what matters, pick up with your assistant, review
  what changed, keep a topic useful; the terminal steps fold away.
- **The README** starts with what Hive is for, and the moving-house story, before installing it.

## 0.14.0 — 2026-12-13

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **Docs for newcomers.** A four-step quick start in the README, then *Where next*. New:
  [Connect your agents](docs/AGENTS.md) (on this machine in one command, or from anywhere with a passkey)
  and [Hive in Docker](docs/DOCKER.md). [docs/OUTSIDE.md](docs/OUTSIDE.md) is now *Put Hive online, safely*,
  in four steps.
- **Hive in Docker, on your machine only.** Without `HIVE_PUBLIC_URL`, the image serves just the page, on
  port 8800, with its token. `docker/hive` is the `hive` command for it: every command, `hive open` in your
  browser, and `hive mcp` for your agents, run in the container (`HIVE_CONTAINER`, default `hive`, the
  name `docker/compose.yaml` now gives it).
- **Sync with GitHub as a GitHub App.** `hive github setup --app-id N --key app.pem`, then `hive github
  share you/notes` or `hive github clone you/notes`: git gets a token for that one repository, for an hour,
  with *Contents: write* only; no SSH key or personal token on the server. Your SSH keys and saved
  tokens keep working for every other remote. Hive never creates or deletes a repository, and pushes a
  hive only to an empty repository or one holding that hive ([docs/GITHUB.md](docs/GITHUB.md)). On the page,
  *Add a git remote to share it* lists the App's empty repositories, and *Manage* lists the hives on GitHub
  that are not here yet, under *On GitHub*, with *Clone*.
- **Hive in a container.** `ghcr.io/cyrilpeponnet/hive`, for amd64 and arm64, runs `hive serve --public` as
  a user of its own, everything that lasts in `/data`; the first start makes a hive and invites the first
  admin. `docker/compose.yaml` runs it behind Traefik. `hive serve --public-host 0.0.0.0` lets a proxy
  elsewhere reach the outside port.
- **CI.** Each push and pull request: lint, the tests on Linux and macOS, the guides, the image; a tag
  publishes the image.
- **Manage, in the page.** *Manage*, the cog at the bottom left, is `hive access` in the browser: for admins
  from outside, and on this machine with `--public`. Each hive with who reaches it, switched between
  *Read* and *Read and write*, or removed, or someone added; *Invite…* shows the link once, with
  *Copy*; groups and their members; every agent, with *Disconnect*; *Reset all tokens…*. Making someone an
  admin, removing a person and a new key ask for the passkey again when it was not used in the last
  5 minutes (*Confirm it is you*), or, on this machine, a plain yes. *New hive…* makes a hive by its
  name in the folder given by `--hives-folder DIR` (`hive serve --public`, `hive mcp --public`), served
  at once. A hive listed while the server runs is served from outside at once, no restart, and one
  listed again elsewhere is served from there.
- **From outside, straight to your hive.** Signed in, `https://hive.example.com` opens the hive you
  opened last; the menu of your hives has each one's address for agents and *Your agents*, with
  *Disconnect*.
- **One command for here and outside.** `hive serve --install --public https://hive.example.com` keeps
  one process running: the page on this machine, as before, and what `hive mcp --public` serves, on
  127.0.0.1:8801 for your proxy (`--public-port`), which never takes the page's token. The menu of your
  hives on the page lists each one's address for agents, with *Copy*. From outside, the page says who
  is signed in, with *Sign out*. `hive serve --install` without `--public` stops serving from outside.
- **Your hives from anywhere, for agents.** `hive mcp --public https://hive.example.com` serves every
  listed hive at `/h/NAME/mcp` through MCP's sign-in (OAuth), behind your proxy: a person signs in
  with a passkey and allows each agent, with no client id, secret or outside service. `hive access`
  invites people (admins see every hive), makes groups, grants a hive to read or write, disconnects
  agents. Grants are checked on every call, and another hive is reached only within them. Optional:
  `pip install 'hive[public]'`; without `--public` nothing changes.
- **Your hives from anywhere, in a browser.** Under `hive mcp --public`, `/h/NAME/` shows a hive's
  page, signed in with the same passkey: on a read grant it shows everything and changes nothing, on a
  write grant changes are yours, written as you. Only the hives you may see are listed; sync, adding
  hives and restarting stay on the server. Signing in is one card: the passkey, from this computer or
  a phone, and whom to ask for an invite. [docs/OUTSIDE.md](docs/OUTSIDE.md) walks through it all.
- **Details when adding from the page.** The add box has a *Details* field under the line: with it, the
  line is the note's title and the details its text. Tab moves to it, Enter there starts a new line,
  ⌘Enter adds from any field.
- **Notes read as Markdown on the page.** Headings, lists, tables, code and links show as they will look,
  built element by element, so what anyone wrote runs nothing; a link to another note opens it. **F**, or
  ⌘-click on a link, reads a note full page; **Back (Esc)** returns to it.
- **Writing a note.** *Write · Preview* (**P**) shows the text as it will look; on the full page, the text
  and how it looks sit side by side as you write. `[[` and a few words links a note, Tab makes it one it
  is based on. Esc asks before throwing away changes.
- **Links between notes show.** A link written in a note's text appears under *Links to* and *Linked
  from*, and as a dotted line on Focus, apart from what the note is based on.
- **Related notes.** `hive read --related` (`hive_read related=true`) lists up to five notes about the
  same things that it is not linked to: a hint, never a link.
- **Latest changes on Home.** The ten latest changes of the hive, as the Map lists them; a click replays
  one on the Map.

### Security
- **A lost device, without removing its person.** Open a person in *Manage* (or `hive access forget NAME N`)
  to remove one passkey: its device signs in no more, the person is signed out everywhere, their agents
  renew on their own. Their only passkey stays: remove the person instead.
- **From outside, tighter.** History stays inside the hive asked for. The diff shown when a note changed
  under you comes only from a version of that note. A file outside any repository, or one git ignores, is
  kept as its fingerprint only: never its content. A note's text can no longer stop the page from
  loading, and the page runs no inline script. A new passkey for someone already there, and taking admin
  away, ask for the passkey again. Signing out ends the session at once. Agents return over https, to the
  host allowed exactly (`*.example.com` for those under it), or to this machine. A group left empty takes
  its grants with it. A key file too short to sign with is refused, and a new one is written whole. A
  wrong refresh token is refused; only the one before disconnects its agent. Requests from outside carry
  1 MB at most; the Allow page shows a short agent name and its host as the network knows it.

### Changed
- **Finding by subject finds better.** `hive context --about` (`hive_context about=`) searches the index:
  titles count most, an exact id, address or phrase comes first, and `Q4_K_M` or `llama.cpp` are found as
  written. A replaced note is no longer among the results, and each one shows what it is based on and its
  source, with what needs checking. One command reads the hive once. The cache is rebuilt once after the
  update.
- **The same page is saved once.** Saving a page to read again, with its address written another way
  (http or https, `www.`, a `#part`, a closing `/`, tracking parameters) or other words, says *Already
  saved*; other parameters still name other pages.
- **Adding keeps you in the topic.** After adding, the page shows the topic the note went in (staying
  where you are if it is that one), not the note; *Open* in the message opens it.

### Fixed
- **Sync on a machine just started.** The first sync every N minutes no longer waits until the machine has
  been up that long (a fresh container host, a server just rebooted).

## 0.13.1 — 2026-12-10

### Fixed
- **A move and an edit of the same note at once leave one note.** Each write verb now looks its note up
  inside the hive's lock, not before it: an edit that waited on a move wrote its copy back where the note
  had been, and the note was in two files with one handle. A note written back where it was read, but
  moved or deleted meanwhile, is refused: run it again.
- **One note in several files is to clean up.** `hive review` and the page's *Clean up* list a handle
  that two files share, with both paths: a change reaches only one of them.

## 0.13.0 — 2026-12-10

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **Switch hives by name.** `hive hives switch kev` makes kev the hive every command uses, until you switch
  again; `hive hives` stars it. `--hive` and `$HIVE_HOME` still come first. `hive use kev` with a hive's
  name says so, rather than sending the folder's work to a topic called kev.

### Fixed
- **A decision says Decided once**, not as its kind and again as its state; its text no longer repeats
  what came of it, which has its own section.
- **The agents' first lines say note**, as everything else does.

### Docs
- **The guide and the developers' guide show the browser at every chapter**, each picture taken at that
  moment in the story: what you collected, a tag, your assistant's turn and its decision, what is left
  to do, the flight change and the hotels to update, today; the research, the Map across repositories,
  and what the bug put to review. The long outputs an agent reads fold away.

## 0.12.0 — 2026-12-10

### Changed
- **Home is a briefing.** *Where we are* shows the Map, the counts, then what needs your attention beside
  what came of the work since you were here, and where each topic stands. One line per change, under what
  rests on it (a decision first, then open work, then two versions kept), with what it affects; Review
  opens it in the inspector and Home stays where it was. What came of the work leads with what was
  recorded: a decision, a to-do done and its result, a lead ruled out and why; the rest folds. Changes
  made while you read wait under "2 new changes · Show them". Each topic is a row: what is next, what
  needs you, when it last changed.
- **A quieter top bar.** The counts left it (the side panel has them); Live, Sync, the theme and the keys
  moved to the bottom of the side panel. Sync is the one refresh: Reload went. The logo folds the side
  panel to its icons, each with its count.
- **Still true? is two buttons.** A green ✓ keeps it, a red ✗ updates it, on one line; their
  tooltips say which. An item in a list ends on its date; its id is in its details.
- **Agents get their own overview.** `hive context`, `hive_list` with nothing and `hive` run by an agent
  say what not to build on until it is reviewed and what rests on it, by id; each topic's next step; and
  what others did since that agent's own last change in the hive. A person's visits are theirs alone.
- **One word, note.** The page, the terminal and the agents' tools call what you write a note; a finding
  (it says where it came from), a decision (based on other notes) and a to-do are kinds of note, each
  kind saying so on hover. Lists count what they hold: "5 to do", "3 to review · 5 notes".
- **A line cited alone is checked alone.** `src/pricing.py:14` flags a note when line 14 changes, not
  when anything in the file does; `src/pricing.py` cites the whole file. Notes pinned before keep theirs.
- **A summary is never out of date.** Clean up, the topic panel and `hive list` no longer count the
  changes since a topic's summary was written: it says what it says.
- **A long to-do has a short title.** Cut at 80 characters at a word, like a note's; its whole text is
  kept. A web address given as text is a page to read, whoever sends it.

### Fixed
- **A new hive's welcome is the whole page**: Home no longer drew over it. Until an agent writes, Home
  says how to give your agents the tools.
- **A change seen by several notes shows once.** Two notes kept at different versions of the same
  note listed its change twice in *To review*; the change says the note's title in quotes.
- **⌘K's results are as wide as its box.**
- **Remind me says the reminder it has**, in its own fields, when no button matches it.

### Docs
- **Pictures at every step.** The README opens on *Where we are*; Learn Hive has the browser beside the
  terminal on each page; the guide ends on a tour of every screen; the developers' guide shows its hive.
  `python3 docs/build_guide.py --screenshots` retakes them all from the examples, each at its moment in
  the story.
- **Design notes moved to `docs/design/`**: the vision, the verbs, the record protocol, scaling and
  what remains.

## 0.11.0 — 2026-12-09

### Fixed
- **A plain `git pull` still merges items once Hive's environment moved.** The merge driver runs the
  Python Hive was set up with while it is there, else `hive` on the PATH, instead of failing and leaving
  git's conflict markers in notes. A clone takes it up at its next `hive sync` (or Sync on the page):
  run it once in each.
- **An item the merge driver failed on is listed for review.** It was kept whole, both versions, but
  untagged, so `hive review` never showed it; it is tagged `@merge-conflict` now.

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **⌘K goes to.** From anywhere on the page, ⌘K finds a note or a topic as you type, and with `/` first
  another of your hives (`/res` and Enter opens research). Adding stays on A.
- **Sync from the page.** With a remote, `hive serve` shows *Sync* at the top: one `hive sync` round now,
  or every 1 minute to 2 hours while it serves, with or without a page open (the menu next to it; this
  clone's choice, kept in its git config as `hive.syncEvery`). It says what the last one did (Up to
  date, Got 3 changes, Shared 2, Not shared and why) and when, and a note kept in two versions has a
  button to review it; what it got is drawn as it arrives. With no remote, *Add a git remote to share it*
  takes its address there and then and pushes the hive to it; one that cannot be reached is taken off
  again, with why. *Reload* reads the hive again and draws it all, with no sync. `/api/sync` serves it.

## 0.10.1 — 2026-12-09

### Fixed
- **The Map's changes load every older one, once.** All on the Map counts only the changes it shows,
  so loading older ones no longer skips or repeats any past the version bookkeeping Hive keeps, however
  long a run of it; a note's History leaves that bookkeeping out too.

## 0.10.0 — 2026-12-08

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **Clones share a hive with no conflict to resolve.** `hive sync` fetches, merges what other clones
  pushed, checks the result and pushes, again when another clone pushed first; `--busy` merges without
  touching HEAD or the working tree. Items are merged by Hive's merge driver (`hive merge-driver`,
  registered by `hive init` and `hive sync --setup` through `.gitattributes` and the git config): key
  by key, tags and sources added up, the later review of a pin, both appended paragraphs, the
  **Result.** last. What cannot be combined is kept, both versions, tagged `@merge-conflict`, and
  `hive review` lists it until it is kept. A file edited and deleted keeps the edit; an item moved on
  one side and changed on the other stays one item.
- **Undo and history across clones.** `hive undo` takes back the last change made in this clone,
  never a merge nor another clone's change under the same name; a change merged with another clone's
  since is taken out of it, theirs kept. Merges are not listed as changes.
- **The Map, small, at the top of Home.** The Map itself in a frame under "Where we are": its topics by
  name, the notes as dots, as the hive is now. Pointing at a note shows it, a click opens it, anywhere
  else opens the Map full size (Open the Map), which keeps its own view.
- **A tag pointed at shows its notes on the Map.** Hovering a tag in the sidebar outlines its notes
  in the tag's colour and fades the rest, as long as the pointer stays on it.
- **The latest changes, live, on the Map, and a replay of how the hive grew.** Served by `hive serve`,
  the Map shows the last three changes at the bottom, each in words (Added, Updated, Kept, Moved…),
  with when and who, kept up to date as they are made; All lists every change, older ones loading as
  you scroll, and pointing at one outlines the notes it touched. Replay plays the whole history on
  the Map: at each change the hive is drawn as it was then (only the notes that existed, the topics'
  areas around them), its notes pulse as they did live, and the inspector says what it did
  to each, what it said and says now. A timeline of every change, in the colours of their topics,
  scrubs; ← → step, space plays or pauses (1×, 4×, 16×), Esc or Back to now ends it, back to the view
  you had. Notes not written yet are not drawn; the view frames the hive as it grows until you zoom,
  drag or fit it, then stays put (Follow takes it up again). Every animation of a step ends within
  it, and the player is updated in place, so nothing lags and every press lands at 16×. A change in
  the inspector's History opens it there too. A note moved since is followed to where it is now.
  `/api/history` takes `skip=` and says what each change did (`did`, `text`); `/api/change?commit=`
  tells what one did to each note.

## 0.9.0 — 2026-12-07

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **`hive undo [CHANGE]`.** Takes back your last change, or the one named (a commit of the hive), as a
  new commit, with the `pin:` commit that followed it; run again, it takes back the one before. It
  is refused, naming the change in the way, while a later change holds one of its files, and only
  ever touches the hive's own folder, in a larger repository too. Agents get `hive_undo`; on the
  page, the note each action leaves (Keep, Keep all, Update, Delete, It was true then, a tag, a move,
  a link, an edit, an add) has *Undo*, through it, in place of the opposite verb.

### Changed
- **One vocabulary, in the page, the commands, the agents, the code and the files.** The words the
  page says are the ones everywhere, and no old name is kept:
  - `hive check` is `hive review` (*To review · N*, then *Clean up*; *All up to date* when nothing
    is) and `hive keep ITEM ["note"]`, the note optional; `--record` is `--snapshot` (*It was true
    then*). `hive drop` is `hive delete`. `--reason` is `--based-on`, `--for` is `--remind`, and
    `hive link ITEM based-on …` replaces `reason`.
  - An edit of a note to review keeps it: `hive edit` and `hive_edit` say "Updated … · kept", one
    commit.
  - The terminal says what the page says: "source changed: X", "getting old: written 3 months
    ago", "after X", "X changed · 2 notes based on it", "source unknown · 1 note based on it", a
    topic's *summary*, "New from claude-code", "Pinned: every agent sees these".
  - The agents' tools: `hive_check` is `hive_review` (read only) and `hive_keep(item, note,
    snapshot)`; `hive_drop` is `hive_delete`; `reason=` is `based_on=`, `holds_for=` is `remind=`,
    `rel="reason"` is `rel="based-on"`. `hive context` and the tools' instructions use the same words.
  - The stored keys: `x-hive-relies` is `x-hive-based-on`, `x-hive-for` and `stale_after` are
    `x-hive-remind` and `x-hive-remind-at`, `x-hive-record {by, at, why}` is `x-hive-snapshot {by,
    at, note}`, a text link's `"depends-on"` is `"based-on"`, and a topic's description says
    "Summary of" it. The standard OKF keys (`verified`, `sources`, `superseded_by`, …) stay.
  - The code and the page's data follow: `views/check.py` is `views/review.py`, `keep()`,
    `delete()`, the states `same`/`changed`, the flags `changed`/`after`/`old`, `unknown_source`,
    `used_by`, `cleanup`, `summary`; the page's actions are `keep`, `delete` and `undo`.

  **An existing hive is migrated once**, from a checkout, in Hive's environment:
  `python scripts/migrate_vocabulary.py [HIVE]` (default: the hive `hive` uses). It rewrites the
  old keys in one commit, touches only the hive's folder, and changes nothing run again; what was
  the same before is pinned again to its commit, so nothing reads as changed.
- **Plain words in the browser.** *To review*, not Needs you: each note whose source changed, or
  that is getting old, says why under its title and asks *Still true?*. **Keep** it in one click,
  or **Update** it with the change in view, and it counts as kept; a change several notes are
  based on is kept for all of them (*Keep all*) or gone through one by one; one getting old can
  *Remind me in…* a month, three, a year, or never. Under a note, *Source*, *Based on* and *Used
  by*, each link *✓ Same*, *Changed*, *Not tracked*, *Deleted*, *Can't reach* or *Moved*; *Focus*
  and *Map* for the two drawings; *Summary*, *Snapshot*, *Source unknown*, *Clean up*. One colour,
  amber, for what is to review; Y keeps and U updates while reviewing. The ⋯ menu is in groups
  (Organise, Links, Over time), each entry with a line saying what it does; Clean up says what is
  wrong and what to do, with a button for it; "relied on by 2" is now "2 notes based on it" in the
  terminal.

### Fixed
- **Signed commits from the service.** With `commit.gpgsign`, the service could not find `gpg`, so
  every change from the page failed, half-made, with an error the page could not read. It now finds
  `gpg` (`hive serve --install` again), a commit that cannot be signed leaves nothing behind, and the
  page says why.
- **An item picked opens the inspector**, even after it was closed.
- **Back**: the inspector's ← and the browser's Back go to what it showed before.

## 0.8.0 — 2026-12-06

### Added
- **MCP, next to each hive.** With Hive online, the menu of your hives has a small *MCP* badge on each hive:
  click it to copy that hive's address for agents. It replaces the second list, *From outside*. The home
  card's command names the hive it is on (`hive --hive NAME mcp`).
- **Where we are.** `hive` and the page open on one screen built from the items: what needs you,
  *Since you were here* (what agents and others added, closed and checked, your decisions, what
  changed in another hive, against your last visit, kept in `visits.json` beside `hives.yaml`), then
  each topic in two lines at most, your sentence and its latest decision, open, to check and new,
  the most active first and quiet ones folded. In the browser, a dashboard: tiles, the Needs you
  cards beside a timeline, a card per topic; the graph is one click away. A topic now starts with
  where it stands, one line a kind: decided, open, changed, to refresh, new.
- **`hive context` is built like the home, and ranked.** What needs you, the pins, the topic, then
  the other topics in three lines each, by what needs checking, what is open, what rests on them and
  what moved lately, the agent's own line of work first; under a small budget the least of them
  goes first, not whatever came last, and the cut topics are named on one line.
- **Hive always on.** `hive serve --install` keeps the browser running at login and whenever it
  stops (launchd on macOS, systemd on Linux), on 127.0.0.1:8800; `--uninstall` takes it away.
  `hive open [topic]` opens the one that runs. Every `hive serve` uses one token, kept in
  `~/.config/hive/token`, so an address outlives a restart. Once Hive's code changed under a
  server, the page says so, and the service restarts from the page.
- **Narrower pins.** A whole file of more than 150 lines cited gets a hint to name the lines or the
  heading read. A whole file that changed where nothing an item names is touched leaves *Needs you*:
  "changed elsewhere in the file", counted on one line, listed by `hive check --elsewhere`.
- **The browser does the rest.** Go to finds what items say (text, results, sources, tags, plurals
  folded), grouped by topic with the words around a match. A topic is renamed or moved from its ⋯
  menu. The hives menu adds a hive, makes a folder one, and takes one off the list (its folder
  stays). The add box asks where you learnt it and what it depends on.
- **The page, easier to work in.** Needs you, To do, To read, Pinned and Cited files open as lists in
  the middle, the inspector beside them; Needs you counts what it lists, one entry a cause, and is
  checked one at a time (`r`, `j`/`k`), Esc stepping back. A change shows as Was and Now, the
  lines around it kept. *Doesn't hold* sits beside *Still holds*; Drop asks in the panel and offers
  to force. Tag, move, link, a source, an edit, an add and an unlink each leave a note with Undo.
  The add box says From and Because, and a near-miss topic is one click to fix. Dates are full and
  local, and who did it is *You* or one name. In *Everything*, each topic and its sub-topics share a
  colour, and the labels grow as you zoom out. Clearer contrast, a visible focus, a phone layout in
  one column. *Restart* is a bar under the header, and the notes the page leaves never cover the
  inspector's buttons.
- **Tidy up in the browser.** What `hive check` lists after what needs you has its own list beside
  Needs you, and a tile at Home: what has no source (*Add a source…*), a topic whose where things
  stand is behind what changed in it (*Say where it stands…*), a group longer than a screen, and pins
  that no longer fit (*Unpin*, with Undo). An item that says a date and needs you offers *It's a
  record…*. `#tab=tidy` opens on it, as `#tab=open`, `read`, `pinned` and `files` open theirs.
- **Replace and how long it holds, from the page.** *Replace this…* writes a new version as
  `hive add … --replaces` does: its text, From, Because and tags filled in from the old one, and
  how long it holds (`--for`: a week, a month, 3 months, a year, always), with the day it is then
  to refresh. *Doesn't hold…* leads to it. *Holds until…* is `hive edit ITEM --for`, new: how
  long the item holds from now, in place, with nothing resting on it to check (`holds_for=` for
  agents in `hive_edit`).

### Fixed
- **What an item replaces is never where it comes from.** `hive add "Sam prefers a ryokan." --source
  Sam --replaces "Sam prefers"` took the old item as its source, since "Sam" names it; a source or
  a reason now never resolves to what the item replaces.

### Removed
- **The older names**: `hive review` (use `hive check`), `--dead-end` (use `--ruled-out`), and for
  agents `hive_review`, `place=` and `dead_end=` (use `hive_check`, `topic=`, `ruled_out=`).
- **The readers of 0.6 files**: `type: Link` and `type: Place` items, and `place:` in `.hive.yaml`.
  A hive written by 0.6 must be migrated first: saved URLs become findings from them or pages to
  read, topic pages become `type: Topic`, and `.hive.yaml` says `topic:`.

### Changed
- A ruled-out item is written `@ruled-out` (was `@dead-end`), and `hive list @ruled-out` lists them.

## 0.7.0 — 2026-12-06

A new model, simpler to write to and to read. Hives written with 0.6 keep reading as they are.

### Writing
- **One verb writes.** `hive add` takes text, a URL, a `topic/` and `@tags` in any order. What you
  wrote decides what it is: a note, a finding (`--source`), a decision (`--reason`), a to-do
  (`@todo`), a page to read (a URL alone).
- **Topics are folders**, nested (`trip/kyoto/`), each with "where things stand" on top. Shortcuts
  (`t/k/`), near misses refused, and the inbox for what has no topic yet.
- **A page to read becomes a finding.** `hive done` on it with what it said turns it into a finding
  from that URL, in place; a URL with text is a finding right away.
- **`--ruled-out`** closes a lead that went nowhere, with why (`--dead-end` still works).
- **`hive use topic/`** in a folder of code sends whatever you or an agent write there to that topic.
- **Repeats are caught**, a short one only when its words are the same; `--new` adds it anyway.

### Checking
- **`hive check`** (was `hive review`, still accepted): *Needs you*, then *Tidy up*, with `--diff`.
- **What rests on what**: from (sources) and because (reasons) are pinned to the version read. A
  change makes what rests on it *to check*; what waits on that is folded under it ("Hotels waits
  on it"), so each change is listed once.
- **Checked by you**: `hive check ITEM "why"` records that a person looked. What an agent wrote is
  "not checked by you yet" until then.
- **Renaming a topic** keeps every pin, so nothing is flagged by a move.

### Your hives
- **`hive hives`**: list your hives by name (`hive hives add research ~/notes`), then
  `--hive research`, and `research:topic/item` anywhere an item is named, stored as its URL.
- **Shell completion** for commands, topics, tags, items, hive names and `name:` addresses.

### The browser
- **Rebuilt.** `hive serve`: topics and tags on the left, the canvas, an inspector on the right.
  *Around it* for an item and what it rests on, *Everything* with one bubble per topic.
- **Acts as you**: add from a command bar (`a` or ⌘K) with a preview, close, check, edit, link,
  move by dragging, unlink and delete; check one by one with `j`/`k`.
- **Switch hives** from the top left; each is served under `/h/NAME/`.
- **Live**: it follows every commit, whoever made it.

### Agents (MCP)
- Twelve tools, one per verb (`hive_add`, `hive_list`, `hive_check`, …), with `topic=`,
  `ruled_out=` and `hive=NAME`. The older names (`hive_review`, `place=`, `dead_end=`) still work.
- `hive mcp --http` serves the tools at an address.

### Faster
- Pinned versions are read through one `git cat-file` per repository; a remote hive's head is kept
  for a minute. Home, check and context run in about 0.3 s on a few hundred items.

### Changed
- "Place" is now "topic" everywhere, `--json` included. The separate link kind is gone: a URL is a
  page to read until what it said is written.
- The code is split into `core`, `tracking`, `model`, `views`, `cli`, `mcp` and `web` packages.

## 0.6.1 and earlier

See the [tags](https://github.com/CyrilPeponnet/hive/tags) and `git log`.
