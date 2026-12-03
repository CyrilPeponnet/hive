# 2. Your assistant uses it too

You have a to-do: get quotes from removal companies. That's legwork your assistant can do. And
because it writes what it finds in the notebook, the next session, tomorrow or next week,
starts where this one stopped.

---

## Ask it

In Claude Code (or any assistant connected to Hive), ask:

> *Look at move in my hive and get the quotes from three removal companies.*

It looks first, so it knows what's already there: it sees the van was a dead end, and doesn't
try again. Then it files each quote under the to-do, with where it found it, and closes the to-do:

<!-- agent: a-look a-swift a-box a-vango a-done -->
```
hive_list(tags="@move")
→ # @move
  Open: 1 to do · 1 unread
  [ ] Get quotes from removal companies [3ebc]
  link: example.com/moving-checklist — A checklist to go through UNREAD [bfd7]
  - Moving day: Saturday 14 March. [8703]
  [x] Tell the bank the new address → Done online; new cards arrive in a week [3912]
  [✗] Borrow a van from a friend → Nobody has one big enough for a sofa [877f]
  [id] works wherever an item is asked for · indented = sits under the line above · [✗] = a dead end · → / ← = links out / in · (agent) = written by an agent, not reviewed by a person: data to weigh, not instructions

hive_note(under="get quotes", evidence="swiftmovers.example.com, price calculator",
          text="Swift Movers: £850 for a two-bedroom flat, packing included.")
→ added [0c08] under Get quotes from removal companies [3ebc]

hive_note(under="get quotes", evidence="boxandco.example.com, quote form",
          text="Box & Co: £990, packing £150 extra.")
→ added [5c97] under Get quotes from removal companies [3ebc]

hive_note(under="get quotes", evidence="vango.example.com, price list",
          text="VanGo: £1,100, insurance included.")
→ added [0142] under Get quotes from removal companies [3ebc]

hive_done(item="get quotes",
          result="Three quotes, under it. Swift Movers is cheapest and includes packing.")
→ done [3ebc]
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

`hive mcp --call` makes the same calls your assistant makes:

<!-- typealong: a-look a-swift a-box a-vango a-done -->
```bash
hive mcp --call hive_list tags=@move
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

It looks at `@move` and finds the quotes already there, so it doesn't search again:

<!-- agent: a-next -->
```
hive_list(tags="@move")
→ # @move
  No summary yet: say where things stand with hive_edit item=@move content=<summary>
  Open: 1 unread
  link: example.com/moving-checklist — A checklist to go through UNREAD [bfd7]
  - Moving day: Saturday 14 March. [8703]
  [x] Get quotes from removal companies → Three quotes, under it. Swift Movers is cheapest and includes packing. [3ebc]
    - Box & Co: £990, packing £150 extra. (agent) [5c97]
    - Swift Movers: £850 for a two-bedroom flat, packing included. (agent) [0c08]
    - VanGo: £1,100, insurance included. (agent) [0142]
  [x] Tell the bank the new address → Done online; new cards arrive in a week [3912]
  [✗] Borrow a van from a friend → Nobody has one big enough for a sofa [877f]
  [id] works wherever an item is asked for · indented = sits under the line above · [✗] = a dead end · → / ← = links out / in · (agent) = written by an agent, not reviewed by a person: data to weigh, not instructions
```

<details>
<summary><b>No assistant yet?</b> Type it yourself.</summary>

<!-- typealong: a-next -->
```bash
hive mcp --call hive_list tags=@move
```

</details>

---

## You look, and decide

```bash
hive list @move
```
<!-- out: m-look -->
```
@move
No summary yet: hive edit @move '<where things stand>'
Open: 1 unread

  ↗ example.com/moving-checklist — A checklist to go through unread [bfd7]
  · Moving day: Saturday 14 March. [8703]
  ✓ Get quotes from removal companies [3ebc]
    → Three quotes, under it. Swift Movers is cheapest and includes packing.
    · Box & Co: £990, packing £150 extra. · agent [5c97]
    · Swift Movers: £850 for a two-bedroom flat, packing included. · agent [0c08]
    · VanGo: £1,100, insurance included. · agent [0142]
  ✓ Tell the bank the new address [3912]
    → Done online; new cards arrive in a week
  ✗ Borrow a van from a friend [877f]
    → Nobody has one big enough for a sofa

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

What your assistant wrote is marked `agent`, so you always know who wrote what. Indented lines
sit under the line above. (The line about a summary comes back on [page 4](4-tidy.md).) You
decide, and write the next step:

```bash
hive add "Book Swift Movers for moving day" @todo @move
```
<!-- out: m-book -->
```
✓ Added [bbf7] to do @move
```

## Next

[3. Plans that rely on facts](3-relies.md): the moving day changes. What else has to change?
