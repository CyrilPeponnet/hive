# 2. Pick up with your assistant

**Goal:** hand a task to your AI assistant, and have its findings waiting for you, and for the next
conversation.

**Situation:** you still need quotes from removal companies. That's legwork your assistant can do.

---

## 1. Connect your assistant

Connect your assistant to Hive once. Claude Code was connected in the setup of lesson 1; any
assistant that supports MCP can be connected the same way.

Connecting it does not record your conversations. Your assistant reads and writes Hive only when it
uses it, so ask it to: "look at move/ in my hive" is enough.

---

## 2. Ask it to read the topic and do the work

Ask your assistant:

> *Look at move/ in my hive and get quotes from three removal companies.*

It reads `move/` first. It sees the van idea was ruled out, so it doesn't try it again. Then it
looks up three companies.

<details><summary>What the assistant does</summary>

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
  change 20da4e1

hive_add(topic="move/", source="boxandco.example.com, quote form",
         text="Box & Co: £990, packing £150 extra.")
→ Finding "Box & Co: £990, packing £150 extra." [e473] in move/ · source: boxandco.example.com, quote form
  change e594b24

hive_add(topic="move/", source="vango.example.com, price list",
         text="VanGo: £1,100, insurance included.")
→ Finding "VanGo: £1,100, insurance included." [0142] in move/ · source: vango.example.com, price list
  change 822fc7d

hive_done(item="get quotes", result="Three quotes. Swift Movers is cheapest and includes packing.")
→ Done "Get quotes from removal companies" [3ebc] → Three quotes. Swift Movers is cheapest and includes packing.
  change 4eb3670
```

</details>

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

## 3. It saves what it found, with sources and an outcome

Each quote is a note with the page it came from. The to-do is closed with what came of it: Swift
Movers is cheapest and includes packing.

---

## 4. A new conversation continues

The next day, start a fresh conversation. It remembers nothing of yesterday's chat, but the
notebook does. Ask:

> *What's left for the move?*

It reads `move/`, finds the quotes already there, and doesn't search again.

<details><summary>What the assistant does</summary>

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

</details>

<details>
<summary><b>No assistant yet?</b> Type it yourself.</summary>

<!-- typealong: a-next -->
```bash
hive mcp --call hive_list topic=move/
```

</details>

---

## 5. Check what it wrote

Open Home. What your assistant wrote is marked "New from claude-code" until you keep it, so you
always know who wrote what.

![Home: what your assistant did this week](../img/learn-agent.png)

<details><summary>In the terminal</summary>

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

`hive read NOTE` shows one note in full, with who wrote it; `hive keep NOTE` keeps it.

</details>

---

## 6. Decide the next step

You pick Swift Movers. Add the next thing to do: book them for moving day.

<details><summary>In the terminal</summary>

```bash
hive add "Book Swift Movers for moving day" @todo move/
```
<!-- out: m-book -->
```
✓ To do "Book Swift Movers for moving day" [9e76] in move/
```

</details>

---

**Why it matters:** the work your assistant did is saved where you and the next conversation can
read it, with where each quote came from. You don't explain the move again, and nobody redoes the
search.

## Next

[3. Review what changed](3-based-on.md): the moving day changes. Which plans need another look?
