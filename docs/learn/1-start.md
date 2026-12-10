# 1. Write, look, close

Hive is a notebook that you and your AI assistant share. You both write in it and read it, and it
remembers everything between sessions: your assistant never starts from zero, and neither do you.

These four short pages follow one story: **moving house**, over a few weeks. Each page adds one
idea, in the same notebook.

---

## Set it up

```bash
uv tool install "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"   # installs `hive`
hive init                                      # creates your notebook in ~/.hive
claude mcp add --scope user hive -- hive mcp   # lets Claude Code use it (any MCP client works)
```

Your notebook is a folder of plain text files at `~/.hive`, kept in git. Your assistant uses the
same one.

You can also start in the browser: `hive serve` opens it, and an empty notebook asks what you
are working on, then takes your first line. `hive serve --install` keeps it running, at login and
whenever it stops; `hive open` then opens it.

![An empty notebook in the browser asks what you are working on](../img/learn-welcome.png)

---

## Write things down

Everything you write is an **item**, and it lives in a **topic**: a folder, written with a slash at
the end. Here, `move/`. You don't create topics; the first item in one makes it.

What you know, and where it came from, is a **finding**: `--source` says how you know it.

```bash
hive add "Moving day: Saturday 14 March." move/ --name moving-day --source "the sale contract"
```
<!-- out: m-date -->
```
✓ New topic move/
✓ Finding "Moving day: Saturday 14 March." [8703] in move/ · source: the sale contract
```

`--name` gives it a short name to use later: `moving-day`.

With `@todo`, an item is a **to-do**, something left to do. A web address alone is a **page to
read** later:

```bash
hive add "Get quotes from removal companies" @todo move/
hive add "Tell the bank the new address" @todo move/
hive add "Borrow a van from a friend" @todo move/
hive add https://www.example.com/moving-checklist move/ --title "A checklist to go through"
```
<!-- out: m-quotes m-bank m-van m-save -->
```
✓ To do "Get quotes from removal companies" [3ebc] in move/
✓ To do "Tell the bank the new address" [19aa] in move/
✓ To do "Borrow a van from a friend" [97bd] in move/
✓ To read "Read: A checklist to go through" [8ecb] in move/
```

Each item gets a short id in brackets, like `[3ebc]`. Wherever Hive asks for an item, give the id,
its name, or a few words of it.

Text with no topic goes to `inbox/`, to sort out later with `hive move ITEM move/`. Text with no
`--source` is a plain **note**.

---

## Look

```bash
hive list move/
```
<!-- out: m-about -->
```
move/
To do        ○ Borrow a van from a friend [97bd]
             ○ Get quotes from removal companies [3ebc]
             ○ Tell the bank the new address [19aa]
To read      ↗ Read: A checklist to go through [8ecb]
Findings     Moving day: Saturday 14 March. [8703] ← the sale contract
```

What is still open comes first, then what was found, then what is left to read. `hive` on its own
shows what is to review and where you left off; `hive list @todo` shows every open to-do, in every
topic.

In the browser, the topic is the same list, with the note you pick in the panel beside it:

![The move/ topic in the browser](../img/learn-topic.png)

---

## Close what's done

Say what came of it, so whoever reads it next knows. A to-do that went nowhere is worth closing
too: `--ruled-out` keeps why, so nobody tries it again:

```bash
hive done "tell the bank" "Done online; new cards arrive in a week"
hive done "borrow a van" "Nobody has one big enough for a sofa" --ruled-out
```
<!-- out: m-done m-dead -->
```
✓ Done "Tell the bank the new address" [19aa] → Done online; new cards arrive in a week
✓ Ruled out "Borrow a van from a friend" [97bd] → Nobody has one big enough for a sofa
```

The browser opens on *Where we are*: what is to review, to do and to read, and where each topic stands.

![Where we are, after the first day](../img/learn-home.png)

## Next

[2. Your assistant uses it too](2-assistant.md): let it do the legwork, and pick up where it left off.
