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

Everything goes under a **subject**, a word for what it's about: here, `move`. You don't
create subjects; you just use them.

A **note** is something worth remembering. Say how you know it with `--evidence`:

```bash
hive note "Moving day: Saturday 14 March." --about move --name moving-day --evidence "the sale contract"
```
<!-- out: m-date -->
```
✓ Noted [8703] in #move
```

`--name` gives it a short name to use later: `moving-day`.

A **to-do** is something left to do, and a **link** is a page to read later:

```bash
hive todo "Get quotes from removal companies" --about move
hive todo "Tell the bank the new address" --about move
hive save https://www.example.com/moving-checklist --about move --note "A checklist to go through"
```
<!-- out: m-quotes m-bank m-save -->
```
✓ To do [3ebc] in #move
✓ To do [3912] in #move
✓ Saved [bfd7] in #move
```

Each item gets a short id in brackets, like `[3ebc]`. You can use it, a name, or a few words of
the item wherever Hive asks for one.

---

## Look

```bash
hive about move
```
<!-- out: m-about -->
```
move

To do 2
  ○ Get quotes from removal companies [3ebc]
  ○ Tell the bank the new address [3912]

Links 1
  ↗ example.com/moving-checklist unread [bfd7]
    https://www.example.com/moving-checklist
    A checklist to go through

Notes 1
  · Moving day: Saturday 14 March. [8703]

Indented: sits under the item above · [id]: use it in any command
```

To-dos first, then links, then notes. `hive about` on its own lists all your subjects, and
`hive graph` opens it all as a map in your browser.

---

## Close what's done

Say what came of it, so whoever reads it next knows:

```bash
hive done "tell the bank" --result "Done online; new cards arrive in a week"
```
<!-- out: m-done -->
```
✓ Done: Tell the bank the new address [3912]
```

## Next

[2. Your assistant uses it too](2-assistant.md): let it do the legwork, and pick up where it left off.
