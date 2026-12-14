# 4. Keep a topic useful

**Goal:** keep a busy topic quick to read, for you and your assistant, without losing anything.

**Situation:** two weeks before the move, `move/` is full of quotes, tasks and decisions.

---

## 1. Pin what always matters

Pin the moving day. Pinned notes come first, and your assistant sees them at the start of every
conversation.

You see the moving day under *Pinned*. Keep pins few; you can unpin a note at any time.

![Pinned, in the browser](../img/learn-pinned.png)

<details><summary>In the terminal</summary>

```bash
hive tag moving-day @pinned
```
<!-- out: t-pin -->
```
✓ Tagged 1 note: +@pinned
```

`hive tag moving-day --remove @pinned` unpins it.

</details>

---

## 2. Group notes with your own tags

A topic is where a note lives. A tag is a group of your own, across topics: any word that starts
with `@`. Add two tasks tagged `@this-week`, and tag the booking too.

Open the tag and you see everything for this week, whatever its topic.

<details><summary>In the terminal</summary>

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

```bash
hive tag booking @this-week
```
<!-- out: t-tag -->
```
✓ Tagged 1 note: +@this-week
```

`--remove` takes a tag off again.

</details>

---

## 3. Fold old notes into one

The three quotes have done their job. Write one note that replaces all three, and keep their
sources.

The old quotes leave the topic, but they are not deleted. Open one and you still see it, and what
replaced it.

<details><summary>In the terminal</summary>

```bash
hive add "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked Swift." move/ \
  --replaces "swift movers £850" --replaces "box & co" --replaces vango --source "swiftmovers.example.com, price calculator" \
  --source "boxandco.example.com, quote form" --source "vango.example.com, price list"
```
<!-- out: t-fold -->
```
✓ Finding "Quotes: Swift Movers £850 with packing, Box & Co £990, VanGo £1,100. Booked…" [b8e5] in move/ · sources: swiftmovers.example.com, price calculator, boxandco.example.com, quote form, vango.example.com, price list · replaces Swift Movers: £850 for a two-bedroom flat, packing included. [eede], Box & Co: £990, packing £150 extra. [e473], VanGo: £1,100, insurance included. [0142]
```

`hive read vango` still shows an old quote, and what replaced it.

</details>

---

## 4. Write a summary

Give `move/` a few lines of its own: where things stand. The summary comes first wherever the topic
shows up, for you and your assistant.

Open the topic and its panel starts with the summary, then what is pinned, open, done or ruled out,
the decisions and the facts.

![The move/ topic, with its summary](../img/learn-summary.png)

<details><summary>In the terminal</summary>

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

✓ is done, ✗ is ruled out. Decisions show what they are based on, facts where they came from.

</details>

---

## 5. Look back, or undo

Every note keeps its history: open it and the *History* section shows each change and who made
it. Changed something by mistake? Choose **Undo** in the message that appears after the change, or
ask your assistant to undo it. Undo adds a new change that takes the old one back, so nothing is
lost.

<details><summary>In the terminal</summary>

`hive undo` takes back your last change. The commands from these lessons:

| Command | What it does |
|---|---|
| `hive add "…" topic/` | Save something: `--source` where it came from, `--based-on` what it depends on, `@todo` to do |
| `hive list topic/` | See a topic; `hive list @tag` a tag across topics; `hive` where you left off |
| `hive done "…" "what came of it"` | Close a to-do; `--ruled-out` if it went nowhere |
| `hive tag "…" @tag` | Tag something later: your own tags, or `@pinned` |
| `hive review` | What to review because something it is based on changed; `hive keep "…"` if it still applies |

</details>

---

**Why it matters:** a topic that stays short and current is one you and your assistant read
correctly the first time. Nothing you fold or undo is lost: it stays in the history.

## Next

That's the basics. For the whole picture in one longer story, read [the full guide](../GUIDE.md).
If you work with coding assistants, read [the developer guide](../DEVELOPERS.md).
