# 4. Clean up

Two weeks before the move, `move/` is full. Four small habits keep it easy to read, for you and
your assistant.

---

## Pin what always matters

Your assistant should never have to look up the moving day. **Pin** it with `@pinned`, and every
session sees it from the start:

```bash
hive tag moving-day @pinned
```
<!-- out: t-pin -->
```
✓ Tagged 1 note: +@pinned
```

Keep pins few: `hive review` says under Clean up when they no longer fit. `hive tag moving-day --remove @pinned`
unpins it.

![Pinned, in the browser](../img/learn-pinned.png)

---

## Tags of your own

A topic is where an item lives; a **tag** is a group of your own, across topics. Any word with an
`@` will do:

```bash
hive add "Pack the kitchen" @todo @this-week move/
hive add "Cancel the internet" @todo @this-week move/
hive list @this-week
```
<!-- out: t-kitchen t-internet t-week -->
```
✓ To do "Pack the kitchen" [f66c] in move/

✓ To do "Cancel the internet" [f04b] in move/

To do        ○ Cancel the internet [f04b] · move/
             ○ Pack the kitchen [f66c] · move/
```

`hive tag` gives a tag to something already written. The booking is this week too:

```bash
hive tag booking @this-week
```
<!-- out: t-tag -->
```
✓ Tagged 1 note: +@this-week
```

`--remove` takes a tag off again.

---

## Fold findings into one

The three quotes have done their job. Fold them into one finding with `--replaces`, naming each
with a few of its words (or its id). A finding keeps its sources, so give them again:

```bash
hive add "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." move/ \
  --replaces "swift movers £850" --replaces "box & co" --replaces vango --source "swiftmovers.example.com, price calculator" \
  --source "boxandco.example.com, quote form" --source "vango.example.com, price list"
```
<!-- out: t-fold -->
```
✓ Finding "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked…" [b8e5] in move/ · sources: swiftmovers.example.com, price calculator, boxandco.example.com, quote form, vango.example.com, price list · replaces Swift Movers: £850 for a two-bedroom flat, packing included. [eede], Box & Co: £990, packing £150 extra. [e473], VanGo: £1,100, insurance included. [0142]
```

The old findings leave every list, but they're not deleted: `hive read vango` still shows them,
and what replaced them.

---

## Write a summary

A topic has a few lines of its own: its **summary**. It comes first wherever the topic
shows up, for you and your assistant:

```bash
hive edit move/ "Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet."
hive list move/
```
<!-- out: t-summary t-about -->
```
✓ Summary of move/

move/                                                           updated just now
Moving on Saturday 21 March with Swift Movers, 8am. Bank and permit done. This week: pack the kitchen, cancel the internet.
✓ Decided    Swift Movers booked for Saturday 21 March, 8am.   +1 more
○ To do      Cancel the internet   +2 more
Pinned       Moving day: Saturday 21 March. [8703] ← the sale contract, the buyers asked for one more week
To do        ○ Cancel the internet [f04b]
             ○ Pack the kitchen [f66c]
To read      ↗ Read: A checklist to go through [8ecb]
Decisions    Swift Movers booked for Saturday 21 March, 8am. [d292] ← Moving day: Saturday 21 March. [8703]
             Parking permit for the van on moving day. [4660] ← Moving day: Saturday 21 March. [8703]
Findings     Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked… [b8e5] ← swiftmovers.example.com, price calculat…, boxandco.example.com, quote form +1
Done         ✓ Book Swift Movers for moving day [9e76] → Booked for the 14th, 8am
             ✓ Get quotes from removal companies [3ebc] → Three quotes. Swift Movers is cheapest and includes packing.
             ✓ Tell the bank the new address [19aa] → Done online; new cards arrive in a week
Ruled out    ✗ Borrow a van from a friend [97bd] → Nobody has one big enough for a sofa
```

What is pinned comes first, then what is open, what is done (✓) or ruled out (✗) with what came of
it, the decisions with what they are based on, and the findings with where they came from.

In the browser, the topic's panel opens on its summary:

![The move/ topic, with its summary](../img/learn-summary.png)

---

## That's it

You know Hive. Five commands do most of it:

| Command | What it does |
|---|---|
| `hive add "…" topic/` | Write something down: `--source` where it came from, `--based-on` what it follows from, `@todo` to do |
| `hive list topic/` | See a topic; `hive list @tag` a tag across topics; `hive` where we are |
| `hive done "…" "what came of it"` | Close a to-do; `--ruled-out` if it went nowhere, `--based-on` to decide |
| `hive tag "…" @tag` | Tag something later: your own tags, or `@pinned` |
| `hive review` | What is to review because its source changed; `hive keep "…"` if it is still true |

The rest your assistant does: ask it to look first, write down what it finds, and close what it
finishes.

For the whole picture in one longer story, read [the full guide](../GUIDE.md). If you work with
coding agents, read [the developer guide](../DEVELOPERS.md).
