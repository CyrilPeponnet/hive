# 1. Save what matters

**Goal:** keep the facts, links and things to do for one project in one place, with where each
fact came from.

**Situation:** you're moving house. The sale contract gives you a date, and the list of things to
do is growing.

Hive is a shared memory for you and your AI assistants. These four short lessons follow the same
move over a few weeks, in the same hive. You can do all of it in the browser.

---

## 1. Open your hive

Hive is installed once, then runs in your browser. An empty hive shows one box: *What would
you like to save?* Below it, *Try it yourself* shows what Hive is for in three steps: a fact, a decision based on
it, then the fact changed, and the decision comes back to review. *Skip* leaves it.

![An empty hive in the browser: one box, What would you like to save?](../img/learn-welcome.png)

<details><summary>In the terminal</summary>

```bash
uv tool install "hive[mcp] @ git+https://github.com/CyrilPeponnet/hive"   # installs `hive`
hive init                                      # creates your hive in ~/.hive
claude mcp add --scope user hive -- hive mcp   # lets Claude Code use it (any MCP client works)
```

`hive serve` opens the hive in the browser. `hive serve --install` keeps it running, at login
and whenever it stops; `hive open` then opens it. The hive is a folder of plain text files in
`~/.hive`.

</details>

---

## 2. Save a fact, and where it came from

Type the moving day and put it in a topic called `move/`. A topic is a folder for one project; the
first note you put in it creates it. Say where the fact came from: the sale contract.

You see a new topic, `move/`, with one note in it. The note shows its source.

<details><summary>In the terminal</summary>

```bash
hive add "Moving day: Saturday 14 March." move/ --name moving-day --source "the sale contract"
```
<!-- out: m-date -->
```
✓ New topic move/
✓ Finding "Moving day: Saturday 14 March." [8703] in move/ · source: the sale contract
```

`--name` gives the note a short name to use later: `moving-day`.

</details>

A note you save without a topic goes to the Inbox. Sort it into a topic later.

---

## 3. Add things to do, and a link

Add `@todo` to what you type and it becomes something to do. Paste a web address on its own and it
becomes something to read later.

You see three things to do and one link in `move/`.

<details><summary>In the terminal</summary>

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

Each note gets a short id in brackets, like `[3ebc]`. Wherever Hive asks for a note, give the id,
its name, or a few words of it. `hive move NOTE move/` moves a note out of the Inbox.

</details>

---

## 4. Look at the topic

Open `move/`. What is still to do comes first, then what is left to read, then the facts with
where they came from. Pick a note to see it in the panel beside the list.

![The move/ topic in the browser](../img/learn-topic.png)

<details><summary>In the terminal</summary>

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

`hive` on its own shows what is to review and where you left off; `hive list @todo` shows every
open to-do, in every topic.

</details>

---

## 5. Close what's done, and what went nowhere

The bank is done: close it and say how it went. Nobody has a van big enough: rule that idea out
and say why, so nobody tries it again.

Both stay in the topic, with what came of them. Home now shows what is to do and to read, and
where each topic stands.

<details><summary>In the terminal</summary>

```bash
hive done "tell the bank" "Done online; new cards arrive in a week"
hive done "borrow a van" "Nobody has one big enough for a sofa" --ruled-out
```
<!-- out: m-done m-dead -->
```
✓ Done "Tell the bank the new address" [19aa] → Done online; new cards arrive in a week
✓ Ruled out "Borrow a van from a friend" [97bd] → Nobody has one big enough for a sofa
```

</details>

![Home, after the first day](../img/learn-home.png)

---

**Why it matters:** the date, the open tasks and the dead ends are in one place, each with where it
came from or how it ended. Next week you, or your assistant, can pick up from here without asking
again.

## Next

[2. Pick up with your assistant](2-assistant.md): let your assistant do the legwork, and continue
in a new conversation.
