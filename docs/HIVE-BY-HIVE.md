# Hive, explained by Hive

This page is a hive. Every line below is an item in it, and an example of what it says: the note
about notes is a note, the to-do about to-dos is a to-do, and the line about your assistant was
written by one.

<details>
<summary><b>How this page was made</b>: the commands, to build the same notebook yourself.</summary>

```bash
export HIVE_HOME=~/hive-by-hive   # a notebook of its own, next to yours
hive init
hive add "Hive, explained by Hive: every line below is an example of what it says." @hive @pinned --name explained
hive add "What it is: a notebook you and your AI assistant share." --under explained --name basics
hive add "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." --under basics
hive add "It remembers between sessions, so your assistant never starts from zero." --under basics
hive add "What goes in it" --under explained --name kinds
hive add "A note: something worth remembering. Like this one." --under kinds
hive add "A to-do: something left to do. Like this one: try Hive." @todo --under kinds
hive add https://github.com/CyrilPeponnet/hive --under kinds --title "A link: a page to read later. This one is Hive's home."
hive add "A tag: what it's about. Everything here is tagged @hive." --under kinds
hive add "Who wrote what" --under explained --name authors
hive mcp --call hive_note under=authors evidence="it wrote this through Hive's tools" text="Your assistant writes here too. This note was written by one, and says so."   # what your assistant does
hive add "Each note can say how it knows. This one cites Hive's README." --under authors --evidence "Hive's README"
hive add "Facts and plans" --under explained --name facts
hive add "Fact: this page has five parts." --under facts --name parts-count
hive add "Plan: read all five parts. It relies on the fact above." --under facts --name reading-plan --link parts-count:depends-on
hive add "Keeping it tidy" --under explained --name tidy
hive add "Pinned: your assistant sees it in every session. The top line is pinned." --under tidy
hive add "Any other @word is a tag of your own: this to-do is also tagged @try-it." @todo @try-it --under tidy
hive add "A tag also stands for every item with it: one command can tag or link them all." --under tidy
hive add "A tag's description says where things stand. It shows first, like the one at the top." --under tidy
hive add "Close what's done, saying what came of it." @todo --under tidy
hive done "close what's done" "Like this: closed, with what came of it underneath."
hive edit @hive "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change."
```

</details>

```bash
hive list @hive
```
<!-- out: b-about -->
```
@hive
Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change.
— 2026-11-23 by you
Open: 2 to do · 1 unread

  · Hive, explained by Hive: every line below is an example of what it says. pinned [abfb]
    · What it is: a notebook you and your AI assistant share. [2464]
      · It's plain text files in a git folder, ~/.hive: yours to read, edit and keep. [2c38]
      · It remembers between sessions, so your assistant never starts from zero. [6e35]
    · What goes in it [cca5] · 1 open
      ○ A to-do: something left to do. Like this one: try Hive. [983a]
      · A note: something worth remembering. Like this one. [3aba]
      ↗ A link: a page to read later. This one is Hive's home. unread [8065]
      · A tag: what it's about. Everything here is tagged @hive. [8ba8]
    · Who wrote what [fef9]
      · Your assistant writes here too. This note was written by one, and says so. · agent [2e3d]
      · Each note can say how it knows. This one cites Hive's README. [09a2]
    · Facts and plans [ad8f]
      · Fact: this page has five parts. [6b83]
      · Plan: read all five parts. It relies on the fact above. [e3af]
        relies on Fact: this page has five parts. [6b83]
    · Keeping it tidy [2d9d] · 1 open · 1 done
      ○ Any other @word is a tag of your own: this to-do is also tagged @try-it. @try-it [1498]
      · Pinned: your assistant sees it in every session. The top line is pinned. [d434]
      · A tag also stands for every item with it: one command can tag or link them all. [08c4]
      · A tag's description says where things stand. It shows first, like the one at the top. [5e0b]
      ✓ Close what's done, saying what came of it. [c73c]
        → Like this: closed, with what came of it underneath.

Indented: sits under the item above · ✗ a dead end · [id]: use it in any command
```

---

## Then the page grows

A sixth part is added, so the fact about the page changes. The plan that relied on it is flagged
at once:

```bash
hive add "Try it: start with docs/learn, four short pages." --under explained
hive edit parts-count --content "Fact: this page has six parts."
```
<!-- out: b-try b-change -->
```
✓ Added [f181] @hive under Hive, explained by Hive: every line below is an example of what it
  sa… [abfb]
  @hive from its parent
✓ Updated Fact: this page has six parts. [6b83]
1 item relied on the previous version and now needs review
  ✗ Plan: read all five parts. It relies on the fact above. [e3af]
Review, bring in line, then: hive review <item> '<what you checked>'
```

```bash
hive review
```
<!-- out: b-status -->
```
Plan: read all five parts. It relies on the fact above. [e3af]
  ✗ changed        Fact: this page has six parts. [6b83] — changed since reviewed 2026-11-23 by
                   you

1 item needs review — something it relies on changed since it was reviewed
  Review, bring in line, then: hive review <item> '<what you checked>' · `--diff` shows what
  changed
Worth tidying
  ! 1 item with no links in or out
```

That is Hive in one move: when something you relied on changes, you hear about it.

---

## The same notebook, as a picture

`hive serve` opens it in the browser. Here it is as a mind map: its one topic, `@hive`, as a tree
from left to right. Each item has the shape of what it is (a note a square, a to-do a circle, a
link a disc), and the plan is ringed: the fact it relies on changed.

![The hive about Hive, as a mind map](img/hive-by-hive.png)

---

Try it: [Learn Hive](learn/1-start.md) in four short pages.
