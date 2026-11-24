# 4. Keep it tidy

Two weeks before the move, the subject is full. Four small habits keep it easy to read, for you
and your assistant.

---

## Pin what always matters

Your assistant should never have to look up the moving day. **Pin** it, and every session sees it
from the start:

```bash
hive edit moving-day --pin
```
<!-- out: t-pin -->
```
✓ Updated Moving day: Saturday 21 March. [8703], pinned: every agent session sees it in full
```

Up to five things can be pinned; `--no-pin` unpins one.

---

## Label things

A **label** starts with `@`. It isn't a subject; it's a mark you can put on anything, with any
name you like:

```bash
hive todo "Pack the kitchen" --about move --about @this-week
hive todo "Cancel the internet" --about move --about @this-week
```
<!-- out: t-kitchen t-internet -->
```
✓ To do [f66c] in #move @this-week
✓ To do [f04b] in #move @this-week
```

Then see everything with that label, whatever its subject:

```bash
hive about @this-week
```
<!-- out: t-week -->
```
@this-week

To do 2
  ○ Cancel the internet #move @this-week [f04b]
  ○ Pack the kitchen #move @this-week [f66c]

Indented: sits under the item above · [id]: use it in any command
```

A label also stands for everything that has it. Put this week's to-dos under one note, in one
command:

```bash
hive note "The last week before the move" --about move --name last-week
hive move @this-week --under last-week
```
<!-- out: t-last t-move -->
```
✓ Noted [1e82] in #move
✓ Moved [f04b] under The last week before the move [1e82]
✓ Moved [f66c] under The last week before the move [1e82]
› 2 items with @this-week moved, in one commit
```

The same works with `tag`, `link`, `done`, `edit`, `drop` and `use`: `hive done @this-week
--result "…"` closes them all at once. `hive tag <item> --add @urgent` labels one thing later;
`--remove` takes it off.

---

## Fold notes into one

The three quotes have done their job. Fold them into one note with `--replaces`, naming each
with a few of its words (or its id):

```bash
hive note "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." --about move --replaces "swift movers £850" --replaces "box & co" --replaces vango
```
<!-- out: t-fold -->
```
✓ Noted [b503] in #move
  replaces Box & Co: £990, packing £150 extra. [5c97], Swift Movers: £850 for a two-bedroom
           flat, packing included. [0c08], VanGo: £1,100, insurance included. [0142]
```

The old notes leave every list, but they're not deleted: `hive read vango` still shows them.

---

## Write where things stand

A **summary** is a few lines on where things stand. It comes first wherever the subject shows up:

```bash
hive summary move "Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet."
```
<!-- out: t-summary -->
```
✓ Summary of #move written; it comes first wherever #move is shown
```

```bash
hive about move
```
<!-- out: t-about -->
```
move
Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet.
— 2026-03-09 by you

To do 2
  ○ Cancel the internet @this-week [f04b]
  ○ Pack the kitchen @this-week [f66c]

Links 1
  ↗ example.com/moving-checklist unread [bfd7]
    https://www.example.com/moving-checklist
    A checklist to go through

Notes 5
  · Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift. [b503]
  · The last week before the move [1e82]
    ○ Cancel the internet @this-week [f04b]
    ○ Pack the kitchen @this-week [f66c]
  · Parking permit for the van on Saturday 21 March. · agent [4660]
  · Moving day: Saturday 21 March. pinned [8703]
  · Swift Movers booked for Saturday 21 March, 8am. [d292]

Done 3
  ✓ Book Swift Movers for moving day [bbf7]
    → Booked for the 14th, 8am
  ✓ Get quotes from removal companies [3ebc]
    → Three quotes, under it. Swift Movers is cheapest and includes packing.
  ✓ Tell the bank the new address [3912]
    → Done online; new cards arrive in a week

Indented: sits under the item above · [id]: use it in any command
```

---

## That's it

You know Hive. Five commands do most of it:

| Command | What it does |
|---|---|
| `hive note "…" --about S` | Write something down |
| `hive todo "…" --about S` | Add something to do |
| `hive about S` | See a subject, or (`@label`) everything with a label |
| `hive done "…" --result "…"` | Close a to-do, saying what came of it |
| `hive status` | What needs a second look because a fact changed |

The rest your assistant does: ask it to look first, write down what it finds, and close what it
finishes.

For the whole picture in one longer story, read [the full guide](../GUIDE.md). If you work with
coding agents, read [the developer guide](../DEVELOPERS.md).
