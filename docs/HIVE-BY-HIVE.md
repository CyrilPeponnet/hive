# Hive, explained by Hive

This page is a hive. Every line below is an item in it, and an example of what it says: the note
about notes is a note, the to-do about to-dos is a to-do, and the finding about your assistant was
written by one.

<details>
<summary><b>How this page was made</b>: the commands, to build the same hive yourself.</summary>

```bash
export HIVE_HOME=~/hive-by-hive   # a hive of its own, next to yours
hive init
hive edit hive/ "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when what a plan is based on changes."
hive add "Pinned: your assistant sees it in every session. Like this one." hive/ @pinned
hive edit hive/basics/ "A topic is a folder: its summary, and what is in it. This is one."
hive add "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." basics/ --source "Hive's README"
hive add "It remembers between sessions, so your assistant never starts from zero." basics/
hive add "A note: something worth remembering. Like this one." hive/kinds/
hive add "A to-do: something left to do. Like this one: try Hive." @todo kinds/
hive add https://github.com/CyrilPeponnet/hive kinds/ --title "A link: a page to read later. This one is Hive's home."
hive add "A finding says where it came from. This one cites Hive's README." kinds/ --source "Hive's README"
hive mcp --call hive_add topic=hive/kinds/ source="it wrote this through Hive's tools" text="Your assistant writes here too. This finding was written by one, and says so."   # what your assistant does
hive add "Fact: this page has four topics." hive/ --name parts-count --source "counted them"
hive add "Plan: read all four topics. It is based on the fact above." hive/ --name reading-plan --based-on parts-count
hive add "A choice is a to-do too: read it all, or start with the basics?" @todo hive/
hive done "a choice is a to-do" "Read it all: closed with --based-on, a to-do is decided." --based-on parts-count
hive add "A tag groups items across topics: this to-do is also tagged @try-it." @todo @try-it hive/tidy/
hive add "Close what's done, saying what came of it." @todo tidy/
hive done "close what's done" "Like this: closed, with what came of it."
hive add "A lead that went nowhere is ruled out, so nobody follows it again?" @todo tidy/
hive done "lead that went nowhere" "Ruled out, with why: it stays in sight." --ruled-out
```

</details>

```bash
hive list hive/
```
<!-- out: b-about -->
```
hive/                                  updated 19 minutes ago · 14 changes since
Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when what a plan is based on changes.
✓ Decided    A choice is a to-do too: read it all, or start with the basics? → Read it all: closed wit…   +1 more
○ Open       A tag groups items across topics: this to-do is also tagged @try-it.   +2 more
+ New        Your assistant writes here too. This finding was written by one, and…, this week
Pinned       Pinned: your assistant sees it in every session. Like this one. [db73]
Decisions    A choice is a to-do too: read it all, or start with the basics? [d41f] ← Fact: this page has four topics. [6b83] → Read it all: closed with --based-on, a to-do is decided.
             Plan: read all four topics. It is based on the fact above. [e3af] ← Fact: this page has four topics. [6b83]
Findings     Fact: this page has four topics. [6b83] ← counted them
Topics       basics/      A topic is a folder: its summary, and what is in…  (2)
             kinds/       (5)
             tidy/        (3)
```

A topic reads in the order you act on it: what is to review, what is pinned, what is to do and to
read, the decisions and findings, then its sub-topics. `hive list kinds/` opens a sub-topic; `[id]` names an item in any
command.

---

## Then the page grows

A fifth topic is counted, so the fact about the page changes. What is based on it is to review at
once:

```bash
hive add "Try it: start with docs/learn, four short pages." @todo hive/
hive edit parts-count "Fact: this page has five topics." --source "counted again"
```
<!-- out: b-try b-change -->
```
✓ To do "Try it: start with docs/learn, four short pages." [17f5] in hive/
✓ Edited "Fact: this page has five topics." [6b83] · source: counted again
```

```bash
hive review
```
<!-- out: b-status -->
```
To review · 1
  ! Fact: this page has five topics. changed · 2 notes based on it
      A choice is a to-do too: read it all, or start with the basics? [d41f]
      Plan: read all four topics. It is based on the fact above. [e3af]

Clean up
  · hive/ summary written 22 minutes ago, 15 changes since: hive edit hive/ "…"
```

That is Hive in one move: when something your notes are based on changes, you hear about it. Read
the change with `hive review --diff`, update what needs it, or keep what still holds:
`hive keep reading-plan "five topics now; still worth reading"`. The change is one entry with what
is based on it, so when nothing needs updating, one `hive keep` on the fact keeps both.

---

## The same hive, as a picture

`hive serve hive` opens it in the browser, the same pages with links. The *Map* draws a topic:
each item a dot, decisions as diamonds, to-dos in blue, what is to review in amber; what it is based
on is a line, a source a dashed one.

![The hive about Hive, on the map](img/hive-by-hive.png)

---

Try it: [Learn Hive](learn/1-start.md) in four short pages.
