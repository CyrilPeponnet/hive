# 4. Keep it tidy

Two weeks before the move, `@move` is full. Four small habits keep it easy to read, for you and
your assistant.

---

## Pin what always matters

Your assistant should never have to look up the moving day. **Pin** it with the tag `@pinned`,
and every session sees it from the start:

```bash
hive tag moving-day @pinned
```
<!-- out: t-pin -->
```
✓ Moving day: Saturday 21 March. [8703] @move pinned
```

Up to five things can be pinned; `hive tag moving-day --remove @pinned` unpins it.

---

## Tags of your own

A tag is any word you like. Put a second one on this week's to-dos (`@move` first: the first tag
is where an item lives, the others say what it's about):

```bash
hive add "Pack the kitchen" @todo @move @this-week
hive add "Cancel the internet" @todo @move @this-week
```
<!-- out: t-kitchen t-internet -->
```
✓ Added [f66c] to do @move @this-week
✓ Added [f04b] to do @move @this-week
```

Then see everything with that tag, whatever else it's about:

```bash
hive list @this-week
```
<!-- out: t-week -->
```
@this-week
Open: 2 to do

@move 2
  ○ Cancel the internet [f04b]
  ○ Pack the kitchen [f66c]

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

`hive tag` gives a tag to something already written. The booking is this week too:

```bash
hive tag booking @this-week
```
<!-- out: t-tag -->
```
✓ Swift Movers booked for Saturday 21 March, 8am. [d292] @move @this-week
```

`--remove` takes a tag off again.

---

## Fold notes into one

The three quotes have done their job. Fold them into one note with `--replaces`, naming each
with a few of its words (or its id):

```bash
hive add "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." @move --replaces "swift movers £850" --replaces "box & co" --replaces vango
```
<!-- out: t-fold -->
```
✓ Added [b503] @move
  replaces Box & Co: £990, packing £150 extra. [5c97], Swift Movers: £850 for a two-bedroom
           flat, packing included. [0c08], VanGo: £1,100, insurance included. [0142]
```

The old notes leave every list, but they're not deleted: `hive read vango` still shows them.

---

## Write where things stand

A tag can have a few lines of its own, on where things stand. They come first wherever the tag
shows up:

```bash
hive edit @move "Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet."
```
<!-- out: t-summary -->
```
✓ @move described; it comes first wherever @move is listed
  @move is now the topic you are on: hive add files under it
```

```bash
hive list @move
```
<!-- out: t-about -->
```
@move
Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet.
— 2026-03-09 by you
Open: 2 to do · 1 unread

@this-week 3
  ○ Cancel the internet [f04b]
  ○ Pack the kitchen [f66c]
  · Swift Movers booked for Saturday 21 March, 8am. [d292]
    relies on Moving day: Saturday 21 March. [8703]

Other 8
  ↗ example.com/moving-checklist — A checklist to go through unread [bfd7]
  · Moving day: Saturday 21 March. pinned [8703]
  · Parking permit for the van on Saturday 21 March. · agent [4660]
    relies on Moving day: Saturday 21 March. [8703]
  · Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift. [b503]
  ✓ Get quotes from removal companies [3ebc]
    → Three quotes, under it. Swift Movers is cheapest and includes packing.
  ✓ Tell the bank the new address [3912]
    → Done online; new cards arrive in a week
  ✓ Book Swift Movers for moving day [bbf7]
    → Booked for the 14th, 8am
  ✗ Borrow a van from a friend [877f]
    → Nobody has one big enough for a sofa

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

Your own tags become the sections: everything with `@this-week` is gathered at the top, and the
rest of `@move` follows, open to-dos first, then what's done (✓) and the dead end (✗), each with
what came of it.

---

## That's it

You know Hive. Five commands do most of it:

| Command | What it does |
|---|---|
| `hive add "…" @tag` | Write something down; with `@todo`, something to do |
| `hive list @tag` | See everything with a tag; `hive list @todo` every open to-do |
| `hive done "…" "what came of it"` | Close a to-do; `--dead-end` if it went nowhere |
| `hive tag "…" @tag` | Tag something later: your own tags, or `@pinned` |
| `hive review` | What needs a second look because a fact changed |

The rest your assistant does: ask it to look first, write down what it finds, and close what it
finishes.

For the whole picture in one longer story, read [the full guide](../GUIDE.md). If you work with
coding agents, read [the developer guide](../DEVELOPERS.md).
