# Waiting for a to-do (parked)

## Parked, and why (December 2026)

Not built, and not to build until using Hive shows the need. Three versions were weighed:

- **A note to review waits for a to-do, and comes back with its answer** (the proposal below). It brings a task
  tracker's words (waiting, unblocks, back, stuck) for things Hive already shows: *Used by* puts a closed to-do's
  answer on the note, and *Later…* already comes back on a date. And it would be a second kind of "rests on", next to
  *based on*.
- **A to-do waits after another, folded until it is done** (a backlog with blockers). Done through *based on*, closing
  the first to-do changes it, so every to-do after it would be flagged for review: finishing work would make review
  chores. Done through a link of its own, it is a second relation to learn. Folding also hides: an idea under a
  forgotten blocker is lost. And Hive's value is whether what it holds is still true, not the order work is done in.
- **A closed to-do opens again, and what waited on it with it** (chains): hard to predict, and against a reason in
  sight for every flag.

Meanwhile: say it in the to-do's words ("after the keys"); people and assistants both read it. Use *Later…* and
*Still to do* (5.3, 5.4) on real hives, and note each time a to-do should have been folded under another. If that comes
up often: the smallest version, an *after* link that only changes how lists show (the to-do stays in sight as "3 after
it" under the first), never the review. About a day.

What came out of it, built: a note left for later reads as not settled in `hive_read` and in answers about it.

The proposal as it was:

---

Nothing here is built. *Later…* (5.4) leaves a note to review until a date. This lets it wait for a to-do instead, and
come back with the to-do's answer. Words shown on the page are proposed in tables, to approve.

## The pitch

What it solves: an assistant meets a fact it cannot check (behind a login, in a phone call, in someone's head). Today it
guesses, nags, or leaves the note flagged for days. With this it asks once, parks what depends on it, and picks up when
the answer comes.

| | Line |
|---|---|
| A (recommended) | **When your assistant can't check something, it asks you, and waits for your answer.** |
| B | Nothing settled on a guess: what can't be checked yet waits for the answer, and comes back with it. |
| C | One answer from you unblocks everything that waited for it. |

A for the site, C as the line under it in the demo.

In three frames (the site, the demo's tour):

1. **Your hive changes.** Moving day moves to the 21st; two plans rested on the 14th.
2. **Your assistant can't call the movers.** It leaves you one to-do, and the two plans wait for it, marked not settled.
3. **You answer once.** "Free on the 21st, 9am": both plans come back with your answer beside them, and your assistant
   finishes.

For developers: the vendor's docs changed and three notes rest on its rate limit, but the real number is behind the
vendor's dashboard. Claude Code leaves you *Check the rate limit on the vendor dashboard*, the three notes wait, and it
moves on. You answer "60 a minute". The next session opens with the three notes back and the answer beside them.

## The example in the demo

The house move fits: a phone call is what an assistant plainly cannot do. A fifth stage, by the assistant, after the
moving day changes:

- a to-do *Ask Swift Movers for a slot on Saturday 21st*, in move/;
- *Swift Movers booked…* and *Parking permit…* wait for it. Why: "Only Swift Movers can say if the 21st is free, and the
  permit's hours depend on their slot."

The tour then reads: two plans wait → the to-do says *Unblocks 2* → *Done…*, with the answer (suggested: "Free on the
21st, 9am") → both are back to review with *Back: … was done: Free on the 21st, 9am* → update them → *See what your
assistant now knows*. One step longer than today, and the review it shows carries the answer it needs.

The coding example stays as it is: its change is one an assistant can follow in code by itself.

## How it works

1. A note waits for one to-do; a to-do can hold many notes (one change, several notes, one action).
2. It always has a date too: back then even if the to-do is still open. Two weeks by default; an assistant's at most two
   weeks.
3. It comes back when the to-do is done (with what came of it), ruled out (with why), deleted, or when the date passes
   (*still waiting*, the sign it is stuck). A to-do replaced by a new version: it waits for the new one.
4. A to-do others wait for cannot be closed without what came of it: that answer is the point.
5. While it waits, the note reads as not settled wherever it is read (`hive_read`, answers, the page).
6. What it rests on changes again while it waits: it keeps waiting, and comes back with every change since.
7. Kept or edited meanwhile: the wait ends, the to-do stays, and the reply says it is still open.
8. Worked out each time, not written: closing the to-do makes no extra change, and undoing the close makes the notes
   wait again.
9. A to-do never waits behind the note it unblocks (a test).
10. Within one hive.

On the note: the "later" record gains the to-do's handle, which survives a move.

## The tools

No new tool: `defer` takes a to-do, and the tools around it say what waits.

### Command line

```
hive defer ITEM [WHY…] --todo "Ask Swift Movers for a slot on the 21st"   # makes the to-do, based on the note
hive defer ITEM [WHY…] --waits-for 7c2e                                   # an open to-do
hive defer ITEM "why" [--until 1w]                                        # a date, as today
```

ITEM may be a cause (a file, a note that changed), as `hive keep` takes one: every note to review because of it waits.
WHY is optional with a to-do (the to-do says it), required with a date only. `--until` is the latest it comes back.

### Assistants

| Tool | What changes |
|---|---|
| `hive_defer` | `todo=` makes the to-do (with @tags, as `hive_add` takes them: `@sam` says who); `waits_for=` an open one; `until=` the latest; `item=` may be a cause. Reply: "2 notes wait for [7c2e] Ask Swift Movers…, back by Jan 2 at the latest" |
| `hive_done` | `result=` required on a to-do others wait for. Reply: "Back to review, with this answer: [a1] Swift Movers booked…, [b2] Parking permit…" |
| `hive_review` | after what is to review, *Waiting · N*: what each waits for, until when. A note back says why: done with its answer, or still waiting |
| `hive_context` | to-dos that unblock notes first, "· unblocks 2"; *Left for later* names the to-do |
| `hive_read`, `hive_list` | on a to-do: "Waiting for this: …"; on a note: "Not settled: waiting for [7c2e] …" |
| `hive_keep`, `hive_edit` | end the wait; the reply says "[7c2e] is still open: close it if it is not needed" |

One line in what assistants are told: *Something you cannot check (a login, a call, a person): hive_defer(item,
todo="what must happen first @who"); the notes wait, not settled, and come back with the answer.*

### The page

| Where | Proposed |
|---|---|
| Button on a note to review | Later… (as now) |
| Panel title | Not now |
| First choice (default) | Until a to-do is done |
| Its field | What must happen first — *For instance: ask the movers for a slot on the 21st* |
| Or | Pick an open to-do |
| Second choice | Until a date: A day · A week · A month |
| Under the choices | If it isn't done by Jan 2, it comes back anyway. |
| Chip on the note | Waiting: Ask Swift Movers… |
| Section on the note | *Waiting for*: the to-do, "Back when it is done, or on Jan 2. Left by claude-code." |
| Chip on the to-do | Unblocks 2 |
| Section on the to-do | *Waiting for this*: the notes |
| *Done…* on such a to-do | What came of it (needed): 2 notes come back with your answer |
| Toast | Done. 2 notes are back to review, with your answer. |
| A note back, in the review | Back: *Ask Swift Movers…* was done: Free on the 21st, 9am. |
| Stuck | Back: still waiting for *Ask Swift Movers…*, open 2 weeks. |
| Review header | To review 3 · Waiting 2 |
| *Update note* on a note back | Based on the answer (ticked) |

## Limits

- It hides: a waiting note is still wrong. The counts (header, *Unblocks N*), the not-settled marking and the two-week
  date are what keep it honest; without them it is a way to empty the review.
- "Done" is only as good as what was written; rule 4 makes it said, not useful.
- A new change while waiting has no perfect rule; rule 6 picks calm over bouncing.
- One hive: another team's to-do cannot be waited for, though that is where it would help most.

## Size

M: about a day and a half (the rules and tests, the three tools' replies, the page). The demo's fifth stage and tour:
half a day more.

## Decisions waiting

| Decision | Recommended |
|---|---|
| Pitch line | A on the site, C in the demo |
| The demo | the house move's fifth stage, as above |
| Answer needed to close a to-do others wait for | yes |
| WHY optional with a to-do | yes |
| Dates | two weeks by default; an assistant's at most two weeks |
| The page's words | as in the table |
