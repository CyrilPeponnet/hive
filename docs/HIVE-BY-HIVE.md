# Hive, explained by Hive

This page is a hive. Every line below is an item in it, and an example of what it says: the note
about notes is a note, the to-do about to-dos is a to-do, and the finding about your assistant was
written by one.

<details>
<summary><b>How this page was made</b>: the commands, to build the same hive yourself.</summary>

```bash
export HIVE_HOME=~/hive-by-hive   # a hive of its own, next to yours
hive init
hive edit hive/ "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when what a plan rests on changes."
hive add "Pinned: your assistant sees it in every session. Like this one." hive/ @pinned
hive edit hive/basics/ "A place is a folder: where things stand, and what is in it. This is one."
hive add "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." basics/ --source "Hive's README"
hive add "It remembers between sessions, so your assistant never starts from zero." basics/
hive add "A note: something worth remembering. Like this one." hive/kinds/
hive add "A to-do: something left to do. Like this one: try Hive." @todo kinds/
hive add https://github.com/CyrilPeponnet/hive kinds/ --title "A link: a page to read later. This one is Hive's home."
hive add "A finding says where it came from. This one cites Hive's README." kinds/ --source "Hive's README"
hive mcp --call hive_add place=hive/kinds/ source="it wrote this through Hive's tools" text="Your assistant writes here too. This finding was written by one, and says so."   # what your assistant does
hive add "Fact: this page has four places." hive/ --name parts-count --source "counted them"
hive add "Plan: read all four places. It rests on the fact above." hive/ --name reading-plan --reason parts-count
hive add "A choice is a to-do too: read it all, or start with the basics?" @todo hive/
hive done "a choice is a to-do" "Read it all: closed with --reason, a to-do is decided." --reason parts-count
hive add "A tag groups items across places: this to-do is also tagged @try-it." @todo @try-it hive/tidy/
hive add "Close what's done, saying what came of it." @todo tidy/
hive done "close what's done" "Like this: closed, with what came of it."
hive add "A lead that went nowhere is ruled out, so nobody follows it again?" @todo tidy/
hive done "lead that went nowhere" "Ruled out, with why: it stays in sight." --dead-end
```

</details>

```bash
hive list hive/
```
<!-- out: b-about -->
```
hive/ — Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each th…   (19 minutes ago, 14 changes since)
Pinned       Pinned: your assistant sees it in every session. Like this one. [db73]
Decided      A choice is a to-do too: read it all, or start with the basics? [d41f] ← Fact: this page has four places. [6b83] → Read it all: closed with --reason, a to-do is decided.
             Plan: read all four places. It rests on the fact above. [e3af] ← Fact: this page has four places. [6b83]
Found        Fact: this page has four places. [6b83] ← counted them
Parts        basics/      A place is a folder: where things stand, and what… (2)
             kinds/       (5)
             tidy/        (3)
```

A place reads in the order you act on it: what needs you, what is pinned, what is open, what was
decided and found, then its parts. `hive list kinds/` opens a part; `[id]` names an item in any
command.

---

## Then the page grows

A fifth place is counted, so the fact about the page changes. What rested on it is flagged at
once:

```bash
hive add "Try it: start with docs/learn, four short pages." @todo hive/
hive edit parts-count "Fact: this page has five places." --source "counted again"
```
<!-- out: b-try b-change -->
```
✓ To do "Try it: start with docs/learn, four short pages." [17f5] in hive/
✓ Edited "Fact: this page has five places." [6b83] · source: counted again
```

```bash
hive review
```
<!-- out: b-status -->
```
Needs you
  ! A choice is a to-do too: read it all, or start with the basics? [d41f] may be affected: Fact: this page has five places. changed
  ! Plan: read all four places. It rests on the fact above. [e3af] may be affected: Fact: this page has five places. changed

Tidy up
  · hive/ where things stand is 22 minutes ago, 15 changes since: hive edit hive/ "…"
```

That is Hive in one move: when something you rested on changes, you hear about it. Read the
change with `hive review --diff`, fix what needs fixing, then say why it still holds:
`hive review reading-plan "five places now; still worth reading"`.

---

## The same hive, as a picture

`hive serve hive` opens it in the browser, the same pages with links. The Map tab draws a place:
each item a dot, decisions as diamonds, to-dos in blue, what may be affected in red; a reason is a
line, a source a dashed one.

![The hive about Hive, on the map](img/hive-by-hive.png)

---

Try it: [Learn Hive](learn/1-start.md) in four short pages.
