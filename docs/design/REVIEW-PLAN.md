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
| Review layout (A: main column, B: focus mode, C: wider panel) | 5.2 | mockups to make |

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
| 2.2 | The view: current, in doubt, ruled out, open; its size; Copy | M | ☐ |
| 2.3 | Before / after a change | M | ☐ |

## Phase 3: the demo's happy ending

| # | Task | Size | State |
|---|---|---|---|
| 3.1 | Last step: what your next agent knows, before and after | M | ☐ |
| 3.2 | How the knowledge got there: one step replayed from the example's history | M | ☐ |
| 3.3 | Render cold start | — | the user's |

## Phase 4: pitch

| # | Task | Size | State |
|---|---|---|---|
| 4.1 | Hero: *Your AI remembers. But is it still true?* | S | ☑ |
| 4.2 | The research beside the hero, the real result with the controlled one | S | ☑ |
| 4.3 | *When is Hive worth it?* | S | ☑ |
| 4.4 | Softer comparisons | S | ☑ |
| 4.5 | Audience: O1 + O3, a developer page of its own | M | ☐ |

## Phase 5: review

| # | Task | Size | State |
|---|---|---|---|
| 5.1 | Mockups of the three layouts | M | ☐ |
| 5.2 | The chosen layout | L | ⏸ |
| 5.3 | *Follow-up*: a to-do linked to the change | M | ☐ |
| 5.4 | *Defer*, with a reason | M | ☐ |
| 5.5 | The notes of one change, reviewed together | M | ☐ |

## Not now

| Area | Why |
|---|---|
| Home | Dropped: the graph stays on Home |
| `hive setup`, `hive doctor` | Deferred |
| Upkeep at scale, proof on coding tasks | A separate evaluation, planned on its own |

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
