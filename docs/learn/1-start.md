# 1. Write, look, close

Hive is a notebook that you and your AI assistant share. You both write in it and read it, and it
remembers everything between sessions: your assistant never starts from zero, and neither do you.

These four short pages follow one story: **moving house**, over a few weeks. Each page adds one
idea, in the same notebook.

---

## Set it up

```bash
uv tool install --editable ".[mcp]"          # from the hive repository; installs `hive`
hive init                                     # creates your notebook in ~/.hive
claude mcp add --scope user hive -- hive mcp  # lets Claude Code use it (any MCP client works)
```

Your notebook is a folder of text files at `~/.hive`. Your assistant uses the same one.

---

## Write things down

Everything you write is an **item**. Give it a **tag**, a word starting with `@` for what it's
about: here, `@move`. You don't create tags; you just use them.

A **note** is something worth remembering. Say how you know it with `--evidence`:

```bash
hive add "Moving day: Saturday 14 March." @move --name moving-day --evidence "the sale contract"
```
<!-- out: m-date -->
```
✓ Added [8703] @move
```

`--name` gives it a short name to use later: `moving-day`.

A few tags mean something to Hive. With `@todo`, the item is a **to-do**, something left to do.
With a web address, it's a **link**; `@unread` keeps it to read later, and the text says why:

```bash
hive add "Get quotes from removal companies" @todo @move
hive add "Tell the bank the new address" @todo @move
hive add "Borrow a van from a friend" @todo @move
hive add https://www.example.com/moving-checklist "A checklist to go through" @move @unread
```
<!-- out: m-quotes m-bank m-van m-save -->
```
✓ Added [3ebc] to do @move
✓ Added [3912] to do @move
✓ Added [877f] to do @move
✓ Added [bfd7] @move · unread
```

A link is named by its address, `example.com/moving-checklist`. Its text says why to read it;
without `@unread`, it says what you found there.

Each item gets a short id in brackets, like `[3ebc]`. You can use it, a name, or a few words of
the item wherever Hive asks for one.

---

## Look

```bash
hive list @move
```
<!-- out: m-about -->
```
@move
Open: 3 to do · 1 unread

  ○ Borrow a van from a friend [877f]
  ○ Get quotes from removal companies [3ebc]
  ○ Tell the bank the new address [3912]
  ↗ example.com/moving-checklist — A checklist to go through unread [bfd7]
  · Moving day: Saturday 14 March. [8703]

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

To-dos first, then links, then notes. `hive list` on its own lists all your tags, `hive list
@todo` every open to-do, and `hive serve` opens it all as a map in your browser.

Listing `@move` also makes it **the topic you are on**: from now on, `hive add` with no tag files
under `@move`, and a new tag such as `@packing` becomes a section of it. A tag that is a topic of
its own files there instead.

---

## Close what's done

Say what came of it, so whoever reads it next knows. A to-do that went nowhere is worth closing
too: `--dead-end` keeps why, so nobody tries it again:

```bash
hive done "tell the bank" "Done online; new cards arrive in a week"
hive done "borrow a van" "Nobody has one big enough for a sofa" --dead-end
```
<!-- out: m-done m-dead -->
```
✓ Done: Tell the bank the new address [3912]
✓ Dead end: Borrow a van from a friend [877f]
```

## Next

[2. Your assistant uses it too](2-assistant.md): let it do the legwork, and pick up where it left off.
