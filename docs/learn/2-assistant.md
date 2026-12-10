# 2. Your assistant uses it too

You have a to-do: get quotes from removal companies. That's legwork your assistant can do. And
because it writes what it finds in the notebook, the next session, tomorrow or next week,
starts where this one stopped.

---

## Ask it

In Claude Code (or any assistant connected to Hive), ask:

> *Look at move/ in my hive and get quotes from three removal companies.*

It looks first, so it knows what's already there: it sees the van was ruled out, and doesn't try
again. Then it writes each quote as a finding, with where it found it, and closes the to-do with
what came of it:

<!-- agent: a-look a-swift a-box a-vango a-done -->
```
hive_list(topic="move/")
→ move/
  To do        ○ Get quotes from removal companies [3ebc]
  To read      ↗ Read: A checklist to go through [8ecb]
  Findings     Moving day: Saturday 14 March. [8703] ← the sale contract
  Done         ✓ Tell the bank the new address [19aa] → Done online; new cards arrive in a week
  Ruled out    ✗ Borrow a van from a friend [97bd] → Nobody has one big enough for a sofa

hive_add(topic="move/", source="swiftmovers.example.com, price calculator",
         text="Swift Movers: £850 for a two-bedroom flat, packing included.")
→ Finding "Swift Movers: £850 for a two-bedroom flat, packing included." [eede] in move/ · source: swiftmovers.example.com, price calculator

hive_add(topic="move/", source="boxandco.example.com, quote form",
         text="Box & Co: £990, packing £150 extra.")
→ Finding "Box & Co: £990, packing £150 extra." [e473] in move/ · source: boxandco.example.com, quote form

hive_add(topic="move/", source="vango.example.com, price list",
         text="VanGo: £1,100, insurance included.")
→ Finding "VanGo: £1,100, insurance included." [0142] in move/ · source: vango.example.com, price list

hive_done(item="get quotes", result="Three quotes. Swift Movers is cheapest and includes packing.")
→ Done "Get quotes from removal companies" [3ebc] → Three quotes. Swift Movers is cheapest and includes packing.
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

`hive mcp --call` makes the same calls your assistant makes:

<!-- typealong: a-look a-swift a-box a-vango a-done -->
```bash
hive mcp --call hive_list topic=move/
hive mcp --call hive_add topic=move/ source="swiftmovers.example.com, price calculator" \
  text="Swift Movers: £850 for a two-bedroom flat, packing included."
hive mcp --call hive_add topic=move/ source="boxandco.example.com, quote form" \
  text="Box & Co: £990, packing £150 extra."
hive mcp --call hive_add topic=move/ source="vango.example.com, price list" \
  text="VanGo: £1,100, insurance included."
hive mcp --call hive_done item="get quotes" \
  result="Three quotes. Swift Movers is cheapest and includes packing."
```

</details>

---

## The next day, a new session

A new session remembers nothing of yesterday's chat, but the notebook does. Ask:

> *What's left for the move?*

It looks at `move/` and finds the quotes already there, so it doesn't search again:

<!-- agent: a-next -->
```
hive_list(topic="move/")
→ move/
  To read      ↗ Read: A checklist to go through [8ecb]
  Findings     Box & Co: £990, packing £150 extra. [e473] ← boxandco.example.com, quote form
               Swift Movers: £850 for a two-bedroom flat, packing included. [eede] ← swiftmovers.example.com, price calculat…
               VanGo: £1,100, insurance included. [0142] ← vango.example.com, price list
               Moving day: Saturday 14 March. [8703] ← the sale contract
  Done         ✓ Get quotes from removal companies [3ebc] → Three quotes. Swift Movers is cheapest and includes packing.
               ✓ Tell the bank the new address [19aa] → Done online; new cards arrive in a week
  Ruled out    ✗ Borrow a van from a friend [97bd] → Nobody has one big enough for a sofa
```

<details>
<summary><b>No assistant yet?</b> Type it yourself.</summary>

<!-- typealong: a-next -->
```bash
hive mcp --call hive_list topic=move/
```

</details>

---

## You look, and decide

```bash
hive list move/
```
<!-- out: m-look -->
```
move/
To read      ↗ Read: A checklist to go through [8ecb]
Findings     Box & Co: £990, packing £150 extra. [e473] ← boxandco.example.com, quote form
             Swift Movers: £850 for a two-bedroom flat, packing included. [eede] ← swiftmovers.example.com, price calculat…
             VanGo: £1,100, insurance included. [0142] ← vango.example.com, price list
             Moving day: Saturday 14 March. [8703] ← the sale contract
Done         ✓ Get quotes from removal companies [3ebc] → Three quotes. Swift Movers is cheapest and includes packing.
             ✓ Tell the bank the new address [19aa] → Done online; new cards arrive in a week
Ruled out    ✗ Borrow a van from a friend [97bd] → Nobody has one big enough for a sofa
```

`hive read ITEM` shows one item in full, with who wrote it: what your assistant wrote says "New
from claude-code" until you keep it (`hive keep ITEM`), so you always know who wrote what. You decide,
and write the next step:

![Where we are: what your assistant did this week](../img/learn-agent.png)


```bash
hive add "Book Swift Movers for moving day" @todo move/
```
<!-- out: m-book -->
```
✓ To do "Book Swift Movers for moving day" [9e76] in move/
```

## Next

[3. Plans based on facts](3-based-on.md): the moving day changes. What else has to change?
