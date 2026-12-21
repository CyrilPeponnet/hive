# Plan from the product review (December 2026)

The work agreed after an outside product review: what is left, what is done, and how each was done.
Sizes: **S** under half a day, **M** 1–2 days, **L** 3–5 days, **XL** over a week. Words shown on the page are
proposed in a table and approved before they ship.

Status: ☐ to do · ◐ in progress · ☑ done · ⏸ waits for a decision · ✕ dropped

## Decisions waiting

| Decision | For | State |
|---|---|---|
| Where the agent view lives (A: *Connect an assistant*; B: at the end of a review) | 2.x, 3.1 | A + B, agreed |
| Hero wording | 4.1 | A, agreed (C for the developer page) |
| Main audience | 4.5 | O1 + O3, agreed |
| Review layout (A: main column, B: focus mode, C: wider panel) | 5.2 | C built on "Do what's best"; a one-line revert if not |
| Waiting for a to-do | 5.8 | parked: no clear need yet, and it confuses *based on* |
| Words of 2.2–3.2 | 2.2–3.2 | "Do what's best": kept as proposed, open to change |

## Proposals out for a decision

- **4.1 hero**, A: *Your AI remembers. But is it still true?* B: *Your AI remembers. Hive tells you when it's no longer
  true.* C (for developers): *Stop your agents building on outdated decisions.*
- **4.2 research**: title *Remembering the wrong thing can be worse than forgetting*; add the run through Hive's own
  output (note with what changed 50/50; the short brief 36/50 right, none stale) beside the controlled 40/40.
- **4.3** *When is Hive worth it?*: worth it with several assistants or people, work that lasts, decisions resting on
  facts that change, files you own; not for one chat, a to-do list, throwaway work, or no one recording anything.
- **4.4**: four comparison lines softened from "nothing / no" to "rarely / on its own".
- **4.5 audience**: O1 one message, two doors (codebase, everything else); O2 developers first on the homepage;
  O3 a general homepage and a developer page of its own. Recommended: O1 + O3.

## Phase 1: quick fixes

| # | Task | Size | State |
|---|---|---|---|
| 1.1 | Review counter: "2 of 2", not "1 of 1" | S | ☑ |
| 1.2 | The tour starts by itself once per demo, not once per example | S | ☑ |

## Phase 2: what the agent sees

| # | Task | Size | State |
|---|---|---|---|
| 2.1 | Where it lives | S | ☑ A + B |
| 2.2 | The view: what a new assistant reads first; its size; Copy | M | ☑ (words to approve) |
| 2.3 | Before / after a review | M | ☑ (words to approve) |

## Phase 3: the demo's happy ending

| # | Task | Size | State |
|---|---|---|---|
| 3.1 | Last step: what your next agent knows, before and after | M | ☑ (words to approve) |
| 3.2 | How the knowledge got there: one step replayed from the example's history | M | ☑ (words to approve) |
| 3.3 | Render cold start | — | the user's |

## Phase 4: pitch

| # | Task | Size | State |
|---|---|---|---|
| 4.1 | Hero: *Your AI remembers. But is it still true?* | S | ☑ |
| 4.2 | The research beside the hero, the real result with the controlled one | S | ☑ |
| 4.3 | *When is Hive worth it?* | S | ☑ |
| 4.4 | Softer comparisons | S | ☑ |
| 4.5 | Audience: O1 + O3, a developer page of its own | M | ☑ |

## Phase 5: review

| # | Task | Size | State |
|---|---|---|---|
| 5.1 | Mockups of the three layouts | M | ☑ |
| 5.2 | The chosen layout: C, built as recommended | S | ☑ (open to change) |
| 5.3 | *Follow-up*: a to-do linked to the change | M | ☑ |
| 5.4 | *Defer*, with a reason | M | ☑ |
| 5.5 | The notes of one change, reviewed together | — | ☑ already there |
| 5.6 | The right panel: tags, room, history | S | ☑ |
| 5.7 | The gaps left by 5.3, 5.4 and 5.6 | S | ☑ |
| 5.8 | Waiting for a to-do ([WAITING.md](WAITING.md)) | M | ✕ parked |
| 5.9 | Where notes open: right, bottom or middle | M | ☑ |
| 5.10 | Your pass on 5.9: narrow windows, the middle moved, a lighter note | S | ☑ |
| 5.11 | Buttons without “…”, with icons | S | ☑ |
| 5.12 | ⏰ folded into *Later* | S | ☑ |
| 5.13 | *Details* on the top line; the ⋯ menu never cut | S | ☑ |
| 5.14 | *+ Tag* as GitHub's labels | S | ☑ |
| 5.15 | A tab says when the page changed | S | ☑ |
| 5.16 | A tag keeps its colour | S | ☑ |
| 5.17 | *Toolboxes* from outside, with none yet | S | ☑ |
| 5.18 | A new title puts what rests on it to review | S | ☑ |
| 5.19 | *Try it yourself*: a dependency made by hand | M | ☑ |
| 5.20 | Access words that fit a phone: *None*, *Read*, *Read & write* | S | ☑ |
| 5.21 | Agent feedback 1: what an agent is told, it can run (FB-08, 09, 10, 18, 07, 05) | M | ☑ |
| 5.22 | Agent feedback 2: experiments, `hive_done(source=)` keeps *Expected*; `kind=` (FB-01, 19, 06) | M | ☑ |
| 5.23 | Agent feedback 3: `hive_edit(find=)`, `hive_read(about=)` on a topic, `description=` as headline, group by tag (FB-12, 02, 03, 04) | M | ☑ |
| 5.24 | Agent feedback 4: your work in `hive_context`, notice once, test guard, `refines`, pi guidance (FB-21, 11, 25, 20, 17) | S | ☑ |
| 5.25 | The agent's tools described: each tool what it is for, each parameter what it takes; measured | M | ☑ |
| 5.26 | Simplified Technical English, fewer parameters (no `format=`), the plain `[id]` in the research hive made links | M | ☑ |
| 5.27 | Logs: stderr only, never a file; core at `error` by default, MCP calls at `info` (one line each, no arguments); a level per part | M | ☑ |
| 5.28 | Agent feedback 5 (0.18.1 from ChatGPT): `about=` at the one address, one answer for several hives, an id finds its hive, an older tool list told | M | ☑ |
| 5.29 | Manage shows the last log lines, by part and level, and sets each part's level | S | ☑ |
| 5.30 | Agent feedback 6 (0.18.2 from ChatGPT): warnings in `about=` reads, unknown write parameters refused, budgets kept, hints that find, several reads | M | ☑ |
| 5.31 | Agent feedback 7 (0.18.3, P1): `hive_read` within a budget, excerpts around what says it, pages that go on | M | ☑ |
| 5.32 | Agent feedback 7 (P2): ids deduplicated before the hive is found; a retrieval check without a model, reads against whole notes and searches | S | ☑ |
| 5.33 | Agent feedback 7 (P2, later): batch `key=`/`revision=` once the logs show retries, an agent benchmark, shorter instructions only measured | M | ☐ |
| 5.34 | Speed on large hives and with several agents: work that grew faster than the hive, measured before and after | L | ☑ |
| 5.35 | Topics fold on the left; the page and the Map on a large hive | M | ☑ (words to approve) |
| 5.36 | Review one topic: from Home, from a topic's page, or picked in the list | M | ☑ |

## Not now

| Area | Why |
|---|---|
| Home | Dropped: the graph stays on Home |
| `hive setup`, `hive doctor` | Deferred |
| Upkeep at scale, proof on coding tasks | A separate evaluation, planned on its own |
| Waiting for a to-do, to-dos after others | Parked until real use shows the need: [WAITING.md](WAITING.md) |
| A refining note flagged when what it refines changes | Left: a hint says it; a flag would be noise |
| A prompt (slash command) to go through the review | Skipped: an agent does not run one, a person has the page |
| `@todo` as a kind, three topic views, `remind=` against `hive_defer` | The descriptions say it: enough until an agent trips again |
| Sign-in through an outside provider (OIDC) | A future axis, generic OIDC once: [SSO.md](SSO.md) |
| Hive hosted for others | A future axis, one Hive per customer: [HOSTING.md](HOSTING.md) |
| One public address for every customer | A future axis, a front door that routes each call to its Hive: [GATEWAY.md](GATEWAY.md) |
| The Map of a large hive by topic first, texts sent when a note opens, seen versions kept in the index | Next for size: [SCALING.md](SCALING.md) |

## Done

### 1.1 Review counter — rating 9/10

The count was the position in what is left to review, so a note reviewed left the list and "2 of 2" read "1 of 1".
The review now keeps every step of the run it is in, and counts those done: "1 of 2", then "2 of 2". A change gone
through one note at a time counts its notes, not itself. Checked by driving the demo's tour: 1 of 2, then 2 of 2.

### 1.2 Tour once per demo — rating 9/10

Each example kept its own "tour seen" mark, so opening the second example started the tour again. Now the first
tour marks the whole demo (its examples, so a new demo tours again), and the second example opens with *Show me
around* instead. Checked: the house move tours, the coding example does not, and *Show me around* starts it.

### 4.1 Hero — rating 8/10

The headline is now *Your AI remembers. But is it still true?*, with a line under it that says what Hive keeps and
what it shows when something changes; the page title and the link previews say the same. It leads with the problem
rather than with "a memory". The comb animation and the buttons are unchanged. Not tested on readers yet, hence 8.

### 4.2 Research beside the hero — rating 8/10

The block is titled *Remembering the wrong thing can be worse than forgetting* and now shows a fourth row: Hive's own
session brief, 36 of 50 right and none stale, beside the controlled 40 of 40. The text says the rest mostly went to
look the value up, and the button reads *Read the experiment and its limits*. Figures taken from the article, not
from the review's summary (which missed the one wrong answer).

### 4.3 When is Hive worth it? — rating 8/10

A section after the comparisons, two cards: worth it (several assistants or people, lasting work, decisions on facts
that change, files you own) and not worth it (one chat, a to-do list, throwaway work, no one recording). It reuses the
page's card style in the light band. Checked on a phone width: nothing overflows.

### 4.4 Softer comparisons — rating 9/10

Four "nothing / no" lines now say "rarely", "seldom", "on its own" or "few", where a reader could name an exception.
The last row (old conversations) stays: it holds as written. The closing line is unchanged.

### 2.2 What your assistant reads first — rating 7/10

The page now shows, word for word, the text a new assistant gets first (`hive_context`), from a new
`/api/context`, with its size in tokens and Copy. It sits at the end of *Connect an assistant*, the text folded behind *Show the text*
(A; after feedback: shown first, the text was a large block of little value), and when a review is finished the panel says *All reviewed* with *See what it reads first* (B). A test checks
the page gets exactly what `hive context` prints. 7/10: it is honest and simple, but the text opens with the
instructions to the assistant, so what is in doubt or open is below the fold; a split into parts (2.3, 3.1)
would read better for a person.

Words to approve:

| Where | Proposed |
|---|---|
| Section title in *Connect an assistant* | What your assistant reads first |
| Under it | The same text a new assistant gets when it starts: what to review and what changed, what is pinned, each topic and what is next. |
| Under it | About N tokens · Show the text · Copy (the text folded until asked) |
| Review finished, title | All reviewed |
| Review finished, line | Your next assistant starts from what you just checked. |
| Review finished, button | See what it reads first |

### 2.3 Before and after a review — rating 7/10

When a review starts, the page keeps what a new assistant read then; at the end, *See what it reads first* opens
with *What changed for your assistant with this review*: the lines that went (Was) and came (Now), the rest
folded, as a source's change is shown. It is a small line diff on the page, no new server work, so it is exact
for what the assistant reads. 7/10: it covers a review run only, not "the hive a week ago"; that needs the hive
rebuilt at an earlier commit, which would mark file sources as unreachable, so it was left out on purpose.

| Where | Proposed |
|---|---|
| Above the text, after a review | What changed for your assistant with this review |

### 3.1 The demo's happy ending — rating 8/10

The first time an example's Home is shown, the page keeps what a new assistant would read; once both are
reviewed, the green card leads with *See what your assistant now knows*, which opens the before and after (the
"to review" block gone, the movers' line fixed), then *Connect an assistant* and *Install Hive*. The tour's last
step points at it. It reuses 2.2 and 2.3, so the demo shows exactly what an assistant gets. 8/10: the payoff is
now visible, but five buttons on the card is the most it should hold.

| Where | Was | Proposed |
|---|---|---|
| Demo card, done, text | … Your assistants see the same hive: connect one and ask “…” | … A new assistant now starts from what you checked, not from the old plan. See what it reads, or connect one and ask “…” |
| Demo card, done, first button | Connect an assistant | See what your assistant now knows |
| Demo card, done, then | — | Connect an assistant · Install Hive |
| Tour, last step | … Connect one, and ask it what changed. | … See what a new one now reads first, or connect one and ask it what changed. |

### 3.2 How the knowledge got there — rating 7/10

Each example is now built in steps, each its own change in the history, and one is an assistant's (`claude-code`):
it saves the quote (or the security guidance) with its source and rules out a lead, saying why (Budget Vans: no
packing, no Saturday slot; day-long tokens). Before the review, the card says so in one line with *See what it
ruled out*, which opens that real note: added by the assistant, its source, why it was ruled out. A demo test
checks each example has the assistant's ruled-out lead. 7/10: the story is real and short, but it is told, not
played step by step; an animated replay of the history would show it better, at a cost the demo does not need yet.

| Where | Proposed |
|---|---|
| Demo card, before the review (house move) | Before that, an assistant compared three movers: it saved Swift Movers’ quote with its source, and ruled out Budget Vans, saying why. |
| Demo card, before the review (coding) | Before that, an assistant looked into how long tokens should last: it saved what the security guidance says, with its source, and ruled out day-long tokens, saying why. |
| Its link | See what it ruled out |

### 4.5 Two doors, a developer page — rating 7/10

The homepage keeps one message for everyone (O1) and adds a second door under the hero: *Building software with
agents? Hive for coding agents →*. The developer page is the existing coding-agent guide (O3), now opening on
hero C, *Stop your agents building on outdated decisions*, with its old title as the line under it. No new page
to keep up: the guide was already the best developer pitch, real outputs included. 7/10: it is a guide, not a
landing page; if developers become the main audience, a short page of its own (problem, 30-second setup, the
guide) would convert better.

### 5.1 Three review layouts, on a real case — rating 8/10

The demo's hardest note (the movers, booked for the old date) was shot in the real page at 1440×900, reading it
and with *Update note* open: today's layout, A (the note in the main column, the list narrowed to the left), B
(focus: the note alone, centred), C (the panel at 680 px, the list beside it). Today, at 400 px, the review bar
cuts off its own count and arrows, and the diff and the text box are tight. 8/10: real data, real page, both
states; the layouts were made by restyling the page, so details (sticky bar, spacing) would be refined in 5.2.

What they show:

| | Reads well | Costs |
|---|---|---|
| A, main column | Wide note; the list stays in sight | The list squeezed to 340 px wraps every title and repeats the diff |
| B, focus | The calmest; nothing else to look at | The list and the topics are gone: a mode to enter and leave |
| C, wider panel | Wide enough for the bar, the diff and the text box; the list still readable | Less room for the list while reviewing |

Recommended: **C**, the panel widening to about 680 px while reviewing and back after (a width the person set by
dragging is kept). It is the smallest change, keeps the list in sight, and fixes the clipped bar. B can come later
as a key, if long reviews ask for it.

### 5.2 The wider panel while reviewing — rating 8/10

While a review is open the panel widens to 680 px (at most half the window) and goes back after; a width the
person dragged wider is kept, and below 1200 px wide nothing changes. The review bar shows its count and arrows
again, and the change, the note and its text box sit side by side, as in mockup C. It is two CSS rules and one
line of script, so it was built on "Do what's best" and is easy to take back. 8/10: it fixes what was cramped
without a new mode; a focus mode (B) stays possible later.

### 5.5 One change's notes together — already there

The review already makes one step of a change several notes rest on: the change with its diff, its notes listed,
*All N still apply* at once or *Go through them one by one* (the mockups show it). Nothing to build; the outside
review saw the one-by-one view of the tour.

### 5.6 The right panel — rating 7/10

Tags now sit on their own line, each in its colour from the sidebar, and a click lists the notes that have it; they
no longer look like the kind and state chips. A to-do no longer says "To-do" and "To do". The panel has more room
(padding 20 px, sections 24 px apart, rows 32 px, a calmer history), its default width is 440 px instead of 400 (a
width the person dragged is kept), and a note's history no longer repeats the note's own title on each row. 7/10:
it reads clearly better, but long lists in a topic still cut titles beside their state; a two-line row would fix it (done in 5.7).

Then two buttons for what only had a key: a dashed *+ Tag* chip at the end of a note's tags (or alone when it has
none) opens the tag box, and the *…* menu shows each item's key beside it (M, T, L, D). 8/10: small, and it makes
the keys learnable without a help page; the other key-only actions (full page, Focus, Map) already have buttons.

### 5.3 Still to do — rating 7/10

*Update note* has a *Still to do* line: what the change leaves undone (in the demo, "Tell the movers the new address
for the 21st"). Saved, the note is updated and a to-do based on it is added in its topic; the toast says "and a
to-do". It uses the actions that exist, so nothing new on the server. 7/10: the to-do is based on the updated note
rather than on the change itself, and *Undo* in the toast takes back the update, not the to-do (both, since 5.7).

| Where | Proposed |
|---|---|
| *Update note*, new field | Still to do (optional): a to-do, based on this note |
| Its example | For instance: rebook the movers for the new date |

### 5.4 Later, with a reason — rating 8/10

Beside *Still applies* and *Update note*, *Later…* asks why it waits and for how long (a day, a week, a month).
The note leaves the review until then, says *Later: Dec 26* with the reason and who left it, and comes back by
itself; keeping or editing it ends the wait, and *Undo* takes it back. A new verb (`defer`) records it on the note;
the review leaves it out until the date; what an assistant reads first lists it under *Left for later*, "to
review, not settled", with why. Four tests. 8/10: complete on the page and for assistants reading; there is no
`hive defer` command or MCP tool yet for an assistant to defer one itself (added in 5.7).

| Where | Proposed |
|---|---|
| Button | Later… |
| Panel title | Leave it for later |
| Field | Why it waits |
| Choice | Back to review in: A day · A week · A month |
| Under it | It leaves the review until then. Your assistants see it as not settled, with why. |
| On the note | Later: Dec 26 · section *Left for later*: the reason, "Back to review on Dec 26, left by you." |
| For assistants | Left for later · N: to review, not settled |

### 5.7 The gaps — rating 8/10

Three of the four gaps noted above are closed. `hive defer ITEM "why" [--until 1w]` and the assistants' `hive_defer(item,
why, until)` leave a note for later as the page does, also in a batch, and the assistants' instructions name it.
*Update note* with *Still to do* is now one change on the server, so *Undo* takes back the update and the to-do
together. Titles in a topic's lists wrap to two lines instead of being cut. Two tests, and checked in the browser.
8/10: the fourth, testing the new headline on readers, cannot be done in code.

Found while thinking through 5.8: a note left for later read as settled in `hive_read` and in answers about it, since
both looked only at what is to review. Both now say "not settled, left for later until …: why". A test.

### 5.9 Where notes open — rating 8/10

The panel on the right is wider by default, 40% of the window (440 to 680 px), unless you dragged it; a
double-click on its edge goes back to that. Three small windows at its top open notes at the bottom instead,
in columns under the page, or in the middle over a dimmed page, where Esc or a click beside closes it and
the rest waits behind; the choice is kept in this browser, and nothing switches by itself. On a phone, the
sheet's top drags up to the full height. Checked in the browser at four widths, on a phone, in a review and on
the Map. 8/10: the bottom's header still takes a good part of a short window.

### 5.10 Your pass on 5.9 — rating 8/10

In a narrow window the switcher fell off the right edge: a width dragged once was kept in pixels. The panel's
width (and the bottom's height) is now a share of the window, as dragged, so it follows the window, and the
switcher is always drawn, hidden only on a phone. The middle is centred both ways and moves by its header,
never so far that its top leaves the window. A note's kind is a word under its title instead of a chip like
a tag; *+ Tag* sits on the line of its chips; *Details* and *History* are folded, and stay open once opened.
Checked in the browser from 1440 down to a phone. 8/10: a dragged width from before is dropped, once.

### 5.11 Buttons without “…”, with icons — rating 8/10

A button that opened a form first ended with “…”, which read like cut text. Mocked up three ways (today, without,
without and with icons); the last was chosen. Every button and menu item lost it, kept only where it means in
progress or a hint (*Saving…*, *Search…*); *Remind me in…* became *Remind me*. A note's actions have an icon
each, in its panel, in *To review* and in the ⋯ menu, with four new ones in the page's style: tag, folder, bin,
and a calendar for *Later*. 8/10: ⏰ (remind me) and *Later* still sat side by side in Getting old (5.12).

### 5.12 ⏰ folded into *Later* — rating 9/10

On a note getting old, ⏰ and *Later* both meant “not now”. ⏰ is gone: there, *Later* opens with when to ask
again first (a week to a year, never, or as long as you type) and *Why it waits* optional. Without a why it only
moves the reminder, as ⏰ did; with one it is left for later (`hive defer`) and assistants see it as not settled.
The custom length now counts as you type it, so the date shown is the one saved, and its *Set* button is gone.
Checked in the browser: each way, *Never* with a why refused, Esc closes it. 9/10: the CLI keeps both verbs.

### 5.13 *Details* on the top line; the ⋯ menu never cut — rating 9/10

*Details* held the ID and the topic, and at times the reminder and *not watched*. The topic is already in the
path above the title, so it went; the ID sits beside the date and copies with a click; the reminder (*asks
again Mar 19*) and *not watched since…* sit on the same line, so *Details* is gone. Small grey icons were hard
to see: with *checked it*, each is in its colour (green, blue, amber), explained at once on hover or a tap.
The ⋯ menu was cut by the panel in a small window, worst in the middle: open, it now sits on the page itself,
out of the panel (fixed to the window inside it was still cut in some browsers), opens over its button when
there is more room there, scrolls when taller than the window, and closes on a scroll.
Checked in the three places and on a phone. 9/10: a menu taller than the window still has to scroll.

### 5.14 *+ Tag* as GitHub's labels — rating 8/10

*+ Tag* opened a form with one line of @tags separated by spaces, and you had to know the tags. It now opens a
list under it, as GitHub's labels: the hive's tags with their colour and how many notes have each, the note's
own ticked and first, then the most used; typing filters it, a word no tag has offers *New tag*, and *Pinned* is
the last row. Arrows and Enter pick, a click ticks; Esc, a click beside or *+ Tag* again close it and save what
changed as one change, with *Undo*; nothing changed, nothing is written. T opens it too, the middle included.
8/10: a tag's colour comes from its place among the tags, so a new tag can shift the colours of others.

### 5.15 A tab says when the page changed — rating 8/10

The server sends the page's files from disk, so after an update or an edit a tab left open ran the old page: the
fixes seemed not to work until it was reloaded. The page now knows the version of its files it loaded; when the
server tells it of another (on reconnecting, or when the tab comes back to the front), it says *A new version of
this page is ready*, with *Reload*. A server running older code still says so first, with *Restart*. Tested on
the server's side; 8/10: a tab that stays in front and connected learns of it only on its next reconnect.

### 5.16 A tag keeps its colour — rating 9/10

A tag's colour came from its place in the sorted list of tags, so a new tag shifted the colours of those after
it. It now comes from the tag's name, so a tag has the same colour on every page and in every hive, and *New
tag* shows the colour it will keep. 9/10: two tags can share a colour, as before, with twelve to go round.

### 5.17 *Toolboxes* from outside, with none yet — rating 8/10

From outside, *Manage* hid *Toolboxes* until a toolbox existed, and one can only be added on the machine Hive runs
on: an admin on a server saw no sign of the feature. The tab now shows for an admin from outside too, and with none
yet it says where one is added: *Manage* on the page there, or `hive tools add`. Checked in the browser on both
sides. 8/10: from a container, "the machine Hive runs on" still means `docker exec` or its page on port 8800.

### 5.18 A new title puts what rests on it to review — rating 9/10

Hive compared only a note's text to tell whether it changed, never its frontmatter, where the title lives: a fact
corrected in its title alone (*The launch is on May 17*) left the decisions based on it untouched. The title now
counts with the text, in the review's before and after, in a change's diff and in the "changed since you opened
it" check; the rest of the frontmatter still does not, so keeping a note does not flag what rests on it. A test
fails on the old code. 9/10: a title changed in the past is caught now too, so an update can bring a few notes
to review at once.

### 5.19 *Try it yourself*: a dependency made by hand — rating 8/10

The demo showed a hive that already had its dependencies; nothing had the person make one. After the demo's
review, and on a new hive's first screen, a card now walks through it in three steps with the page's own
controls: *Save fact* opens Add with the fact written in, *Link and save* opens it with the decision and *Based on*
set, *Change launch date* opens the fact's Edit with the new date; the person saves each time, with a hint beside
the control (driver.js, the page left usable). The steps tick from the hive itself, and once the decision comes to
review a hint points at it: *You created your first dependency*, with *Review it*. *Skip* leaves it; on a real hive
*Remove the example* deletes its topic, with *Undo*. Checked in the browser, the demo and a new hive, each way
through. 8/10: where you are is kept in this browser, so another browser does not show the card mid-way.

### 5.20 Access words that fit a phone — rating 9/10

On a phone, an assistant's choices for a hive in *Manage* (*No access*, *Can read*, *Can read and write*) ran past
the card and wrapped into each other. The choices now take their own line under the hive's name, each word on one
line, and the words are shorter everywhere access is chosen: *None*, *Read*, *Read & write* (an assistant's hives,
a person's or a group's share, the *Allow* page, the docs). Checked at 390 px wide: 338 of 338 px, where it was 352;
the desktop is as it was; the pictures of *Manage* and *Allow* retaken. 9/10: the closed assistant's row on a phone
no longer says its limits, only once opened.

### 5.21 Agent feedback 1: what an agent is told, it can run — rating 8/10

An agent that ran two days of research through the tools sent 25 items; asked back, it had missed what already
existed because it was said only in the tools' descriptions, which its client loads when it needs one, and it read
hints such as "+13 more: hive list x/ --all" as shell commands. Hints in an answer to an agent are now tool calls,
from one helper that writes a command for its reader (a terminal keeps its commands); titles are whole for an
agent; an edit says which notes it put to review, the one call that keeps them all, and which notes mention it; a
plain `[3f2a]` in a note's text is told `[[3f2a]]` links it; a topic summary takes `append=`; the instructions say
in six short lines what was missed. 8/10: the 236 plain mentions already written in the research hive stay words
until someone converts them, which waits for the person's say.

### 5.22 Agent feedback 2: experiments and what a note is — rating 8/10

A to-do closed with `source=` becomes a finding: the result first, then the to-do's text as what was expected,
dated from history so a reader sees it came first; `title=` names it after what was found, and a to-do to read a
page, named as its own source, stays a plain finding from it. `kind="finding"` keeps a note with a source a
finding when it also rests on others, where `based_on=` alone made it a decision. 8/10: a *lead*, an idea nobody
has committed to, was asked for too; left out, as an open to-do or a rule-out says it. How a result stands to what
was expected (as expected, better, worse) is a tag, so Hive stays general.

### 5.23 Agent feedback 3: reading and correcting one part — rating 8/10

`hive_read(about=)` gives what a note, or every note of a topic, says of some words, with how many say it;
`hive_edit(find=, text=)` changes one passage and `correct=` says under the text, dated, what it said and why;
`verdict=` says where a note stands, one at a time, in the order its topic's `verdicts=` gives, and
`description=` is the line of numbers beside the title. A new verdict flags what rests on the note; new numbers do
not. 8/10: a table's cell is changed by its text, so a number that is in the table twice needs more of the row.

### 5.24 Agent feedback 4: your work, refines, measurements, pi — rating 8/10

An agent the person named (`HIVE_TRIGGER=process:research`) starts `hive_context` with its open to-dos and last
changes; `refines` links a sharper measurement to the older one, shown on both and never flagged; `source="run:
…"` is a measurement, never a file to watch; an append that makes a note long says one thing per note; the older
code notice is said once; a test's helper can no longer change the person's list of hives. The docs say how to
connect pi (`"exposure": "direct"`) and the sentence that sends an assistant to the hive (48 of 48 runs opened it,
against 23). 8/10: pi still never shows the instructions, so the sentence has to be in the project's files.

### 5.25 The agent's tools described — rating 7/10

Each tool's description is now what it does and when (100 to 330 characters), and each parameter has its own
description in the schema, written under `Args:` in the tool's docstring; the instructions (1,504 characters, 1,845
at the one address, under the 2,048 a client keeps) and the brief use the same words. Measured with 30 everyday
cases given to small models that saw only the tools: they chose the right call about 29 times in 30 before and
after, so the gain is in what they hesitated over (`kind=`, a page's to-do, `about=` against `words=`), and a
first rewrite that dropped two examples lost two cases until they were put back. 7/10: the tools are 20,000
characters where they were 15,000. A larger model's review asked for one rename, done since: `hive_keep` takes
`checked=`, where `note=` read as a note.

### 5.26 Simplified Technical English, fewer parameters, links in the research hive — rating 8/10

The tools, the server's instructions and the brief `hive_context` starts with are in ASD-STE100: short sentences,
one instruction each; rated blind item by item, a small model found it clearer on 53 of 91 and the plain wording on
1. Parameters no agent used and that were taken for others are gone (`commands=`, `revision=`, `key=`, `elsewhere=`,
`name=`, `budget=`, and `format=`, as some clients show the model only the data when there is data); a terminal
keeps them. In the research hive, 218 of the 241 plain `[id]` mentions became links, in 23 notes, with nothing put
to review or marked reviewed; the 23 left sit in notes to review or that others rest on, where an edit would change
what review shows. 8/10: the tools are about 21,000 characters, and no quiz measured the brief itself.

### 5.27 Logs — rating 8/10

Decided by the person on 2026-12-20: everything to stderr, no log file of Hive's own; Docker, systemd or launchd keeps
it. Built: six parts (calls, access, sync, toolbox, github, server), each with its own level, `error,calls=info` unless
`$HIVE_LOG` says otherwise (stdio `hive mcp`: `error`). `hive log PART=LEVEL` writes `log.yaml` beside `hives.yaml`,
and a running server reads it again within two seconds; tested by turning `calls=off` and back on against a running
`hive mcp --http`. A call is one line: tool, hive (at the one address, the hive it went to), client@person, result,
milliseconds, never the arguments or the answer. A toolbox's `calls.log` and `errors.log` are gone: its stderr goes
through a pipe to `toolbox=debug`, and the last line still says why it did not start. In Docker, stderr only: the
compose file sets no log options, as the person asked. 8/10: on macOS the service's `~/Library/Logs/hive.log` is launchd's and is never rotated (about 100
bytes a call), and the access lines do not give the address a request came from.

### 5.29 Logs in Manage — rating 8/10

The words were approved as proposed, except *Server: Started, errors*: the server cannot log that it stopped (uvicorn
ends the process with the signal it caught). A Logs tab, not in a demo: the server's last lines, the newest first, in
the page's monospace, a warning or an error coloured; one part, or only warnings and errors. It asks every 5 seconds,
while the tab is open and the window seen, for the lines after the last one it has, so an open tab costs almost
nothing. *What is logged* sets each part's level as `hive log` does, the change itself a line in Access; *Reset*
is on only when something is set. Checked in a browser, light and dark, on a server with real calls. 8/10: the lines
are this process's only, and there is no search in them.

### 5.36 Review one topic — rating 8/10

To review was the whole hive: 196 entries on the review hive, with no way to go through mobile-app/ alone. Now one
scope drives the list, its count and the review: Home's "31 notes to review" on a topic opens that topic's review, a
topic's page has *Review N*, and the list has the whole hive and each project to pick. The review's bar says
*Review · mobile-app/*; done, it says *mobile-app/ is reviewed* and offers *Review the rest (N)*. A change some notes of
another topic also rest on is kept for this topic's notes only; the count on the left stays the whole hive's.
`hive review TOPIC` matches `hive_review(topic=)`. Driven in a browser on the review hive: scope picked from Home, the
list, the topic page and back to All, counts agreeing at each step. Found on the way: a note to review that others
rest on too was one key for two steps, so the count lost one and J could not go past it; now two. 8/10: the scope is
not kept across a reload, and the list picks only first-level topics (a deeper one is reached from its page).

| Where | Words | Keep / Update |
|---|---|---|
| Topic row chip on Home | 31 notes to review · *Review only mobile-app/* | Keep (approved) |
| Scope in To review | All · mobile-app/ 31 | Keep (approved) |
| Button on a topic's page | Review 31 | Keep (approved) |
| Review bar while scoped | Review · mobile-app/ · 3 of 31 | Keep (approved) |
| A topic done | mobile-app/ is reviewed · *Review the rest (165)* | Keep (approved) |

### 5.35 Topics fold; the page on a large hive — rating 7/10

A topic that holds others has ▸ before its dot: it shows them, ▾ hides them, and ← → do the same on the row. What
you fold is kept; at first, as many levels are open as fit in about 30 rows, and a topic you open is shown. On 5,145
notes the page was still busy after ten minutes: each of the Map's 432 topic areas was kept off every other note.
Now an area is kept off the notes near it, on a grid of bounded size, and a hive of many topics shows the areas of
its first levels: the page is ready in about 9 s, a return visit's areas in 2.7 s; the server builds the page in
0.5 s (was 9.2 s). 7/10: the Map still lays out every note on a first visit (31 s on 19,291) and the page carries
every text (59 MB); the words of the ▸ ▾ tooltips are to approve.

| Where | Words | Keep / Update |
|---|---|---|
| ▸ tooltip | Show the topics in it | |
| ▾ tooltip | Hide the topics in it | |

### 5.34 Speed on large hives and several agents — rating 8/10

Measured on copies of the research hive at 644, 5,145 and 19,291 notes, before and after
([SCALING.md](SCALING.md)). On 19,291 notes `hive_context` went from 267 s to 1.5 s, `hive_review` from 419 s to
0.9 s, a read of one note from 5.5 s to 0.8 s, an add from 9.4 s to 2.8 s; six agents at once finish in half the
time, and no add is refused. The causes were work repeated for each dependency, each pair of notes, each check of
the files and each note compared with a new one; each is now done once or on the few notes that matter, and the
answers are the same (the review, the page's data and the repeats compared old against new). `tests/test_scale.py`
counts that work so it cannot grow back. 8/10: a new agent process still reads what notes saw from git once (2.3 s
on 19,291), and agents in one process share one Python.

### 5.32 Agent feedback 7 (P2): ids once, retrieval checked — rating 7/10

A note named twice in one read (`[3f2a]`, `[[3f2a]]`, `3F2A`, `research:3f2a`) was read and counted twice; ids are
now made one form, in the order given, before the hive is found, and a bare id beside ids of one hive goes to that
hive; the same id in two hives is still asked about. `tests/test_retrieval.py` checks, with no model, eleven cases
where the answer is a table value, a qualifier, a condition, a correction, a contradiction, a stale source with its
diff, a replaced note, a value in code, a list item, one note deep in a 30-note topic, and a qualifier far from the
match. For each it counts calls and characters to find what answers it with `about=` (pages followed), with
`full=true`, by reading the notes whole, and with a search. Reads found all of them but the far qualifier, which
`full=true` finds; the deep case took 4 calls and 20,815 characters, against 30 calls and 28,728 read whole (2 and
25,277 with `full=true`). A search found the facts but not the contradiction, the stale source or the replacement,
which only a read says. 7/10: the cases are written to the rules, so the check guards them rather than proves them;
an agent benchmark is still to do.

### 5.31 Agent feedback 7 (P1): hive_read within a budget — rating 8/10

`hive_read` with `about=` or several notes answered with all of it: on the research hive, a topic read about
"memory" was 13,837 characters and about "the" 60,292. Now one budget holds all of an answer (6,000 characters,
16,000 with `full=true`), headers, warnings and the call for the next page included, and the rest is in pages cut the
same way each time; one note read whole is still whole. A long part is cut around what says it, by its kind: prose
by sentence, a list by item under its lead and parent, a table by row under its head, code by line within its
fences, with what qualifies it and when the note holds kept first; parts side by side are one. What to know of a
note comes before its parts on every page, and says so with a working call when it cannot fit. Measured on a copy:
"staleness" 9,170 → 5,922 (2 pages), "memory" 13,837 → 5,572 (3), "the" 60,292 → 4,531 (10 pages, the largest
5,949), several notes 7,509 → 5,662 (2); with `full=true` all within 16,000. Then, from a review before approval: a
unit too long for an excerpt kept its start and could lose the match ("alpha " × 900 + the word: lost at 1,600 and
4,000); it is now cut around the match, with a qualifier near it where there is room, and a table row keeps its first
cell. Context grew by every distance for every match before it was cut: 3,000 matching sentences took 41.5 s and
415 MB; now the candidates are made as asked for and the size kept as it grows, 0.05 s and 1.5 MB, the same answer.
Of 42 answers on the research copy, only the 3 cut that way changed. 8/10: a page holds whole excerpts, so one may
end a third short of its budget; the excerpt rules are by kind, not by meaning.

### 5.30 Agent feedback 6: what a ChatGPT agent found in 0.18.2 — rating 8/10

A read of the parts about some words (`about=`) showed none of what a full read warns of: it now says first that a
note is to review, that its source changed, what contradicts and replaced it, and `diff=true` gives the diff there, or
says nothing changed. A write given a parameter it does not take is refused before anything is done (`revision=` on
a batch, from an older list of tools), and an old name with a new one of another value too; a read goes on with a
notice. A search keeps to 8,000 and 16,000 characters with its last line whole (on a copy of the research hive, 8,141
was 7,935): a hive at the one address got back the room it left itself. It says how many match, that 10 is the most
shown, never offers `full=true` again, and names words that do find a part of the note (the rarest of the question,
not "know"), in the same hive. A read of several notes starts with "Read 1 of 2. Missing: …". 8/10: a question with a
word no note has, as "know" here, still finds nothing where all notes share the rest; ranking was not in scope.

### 5.28 Agent feedback 5: what a ChatGPT agent found in 0.18.1 — rating 8/10

`hive_read(about=)` failed at the one address: its data was given as a dict where a function was taken, and only
the one address made it; a reply now takes either. Over several hives, `hive_context` says how to use Hive once and
shares one budget (4,900 characters where it was 7,100 on two hives, one empty), an empty hive is one line, an id
alone finds the one hive that has it, and a parameter from an older list of tools is said, a renamed one taken. A
search cut short no longer points at `budget=`, and a description that is the title again is not shown. Then, as
agreed: no `budget=`, but `full=true` on `hive_context` and `hive_review`, the most important part by default (8,000
characters, the 15 most urgent notes to review) and all of it when asked (16,000); on the research hive a search went
from 15,300 to 7,900 characters, the review from 5,900 to 4,500. Keeping what changed names the notes it kept. 8/10:
what the agent saw first was ChatGPT's old list of tools, which only refreshing the connector changes.
