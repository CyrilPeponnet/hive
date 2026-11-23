# 2. Your assistant uses it too

You have a to-do: get quotes from removal companies. That's legwork your assistant can do. And
because it writes what it finds in the notebook, the next session, tomorrow or next week,
starts where this one stopped.

---

## Ask it

In Claude Code (or any assistant connected to Hive), ask:

> *Look at move in my hive and get the quotes from three removal companies.*

It looks first, so it knows what's already there. Then it files each quote under the to-do, with
where it found it, and closes the to-do:

<!-- agent: a-look a-swift a-box a-vango a-done -->
```
hive_about(subject="move")
→ # move
  To do (1)
  [ ] Get quotes from removal companies [3ebc]
  Links (1)
  link: example.com/moving-checklist <https://www.example.com/moving-checklist> UNREAD [bfd7]
  Notes (1)
  - Moving day: Saturday 14 March. [8703]
  Done (1)
  [x] Tell the bank the new address → Done online; new cards arrive in a week [3912]
  [id] works wherever an item is asked for · indented = sits under the line above · (agent) = written by an agent

hive_note(under="get quotes", evidence="swiftmovers.example.com, price calculator",
          text="Swift Movers: £850 for a two-bedroom flat, packing included.")
→ noted [0c08] under Get quotes from removal companies [3ebc]

hive_note(under="get quotes", evidence="boxandco.example.com, quote form",
          text="Box & Co: £990, packing £150 extra.")
→ noted [5c97] under Get quotes from removal companies [3ebc]

hive_note(under="get quotes", evidence="vango.example.com, price list",
          text="VanGo: £1,100, insurance included.")
→ noted [0142] under Get quotes from removal companies [3ebc]

hive_done(item="get quotes",
          result="Three quotes, under it. Swift Movers is cheapest and includes packing.")
→ done [3ebc]
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

`hive mcp --call` makes the same calls your assistant makes:

<!-- typealong: a-look a-swift a-box a-vango a-done -->
```bash
hive mcp --call hive_about subject=move
hive mcp --call hive_note under="get quotes" evidence="swiftmovers.example.com, price calculator" \
  text="Swift Movers: £850 for a two-bedroom flat, packing included."
hive mcp --call hive_note under="get quotes" evidence="boxandco.example.com, quote form" \
  text="Box & Co: £990, packing £150 extra."
hive mcp --call hive_note under="get quotes" evidence="vango.example.com, price list" \
  text="VanGo: £1,100, insurance included."
hive mcp --call hive_done item="get quotes" \
  result="Three quotes, under it. Swift Movers is cheapest and includes packing."
```

</details>

---

## The next day, a new session

A new session remembers nothing of yesterday's chat, but the notebook does. Ask:

> *What's left for the move?*

It looks at the subject and finds the quotes already there, so it doesn't search again:

<!-- agent: a-next -->
```
hive_about(subject="move")
→ # move
  Links (1)
  link: example.com/moving-checklist <https://www.example.com/moving-checklist> UNREAD [bfd7]
  Notes (1)
  - Moving day: Saturday 14 March. [8703]
  Done (2)
  [x] Get quotes from removal companies → Three quotes, under it. Swift Movers is cheapest and includes packing. [3ebc]
    - Box & Co: £990, packing £150 extra. (agent) [5c97]
    - Swift Movers: £850 for a two-bedroom flat, packing included. (agent) [0c08]
    - VanGo: £1,100, insurance included. (agent) [0142]
  [x] Tell the bank the new address → Done online; new cards arrive in a week [3912]
  [id] works wherever an item is asked for · indented = sits under the line above · (agent) = written by an agent
```

<details>
<summary><b>No assistant yet?</b> Type it yourself.</summary>

<!-- typealong: a-next -->
```bash
hive mcp --call hive_about subject=move
```

</details>

---

## You look, and decide

```bash
hive about move
```
<!-- out: m-look -->
```
move

Links 1
  ↗ example.com/moving-checklist unread [bfd7]
    https://www.example.com/moving-checklist
    A checklist to go through

Notes 1
  · Moving day: Saturday 14 March. [8703]

Done 2
  ✓ Get quotes from removal companies [3ebc]
    → Three quotes, under it. Swift Movers is cheapest and includes packing.
    · Box & Co: £990, packing £150 extra. · agent [5c97]
    · Swift Movers: £850 for a two-bedroom flat, packing included. · agent [0c08]
    · VanGo: £1,100, insurance included. · agent [0142]
  ✓ Tell the bank the new address [3912]
    → Done online; new cards arrive in a week

Indented: sits under the item above · [id]: use it in any command
```

What your assistant wrote is marked `agent`, so you always know who wrote what. Indented lines
sit under the line above. You decide, and write the next step:

```bash
hive todo "Book Swift Movers for moving day" --about move
```
<!-- out: m-book -->
```
✓ To do [bbf7] in #move
```

## Next

[3. Plans that rely on facts](3-relies.md): the moving day changes. What else has to change?
