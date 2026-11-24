# Hive, explained by Hive

This page is a hive. Every line below is an item in it, and an example of what it says: the note
about notes is a note, the to-do about to-dos is a to-do, and the line about your assistant was
written by one.

<details>
<summary><b>How this page was made</b>: the commands, to build the same notebook yourself.</summary>

```bash
export HIVE_HOME=~/hive-by-hive   # a notebook of its own, next to yours
hive init
hive note "Hive, explained by Hive: every line below is an example of what it says." --about hive --name explained --pin
hive note "What it is: a notebook you and your AI assistant share." --under explained --name basics
hive note "It's plain text files in a git folder, ~/.hive: yours to read, edit and keep." --under basics
hive note "It remembers between sessions, so your assistant never starts from zero." --under basics
hive note "What goes in it" --under explained --name kinds
hive note "A note: something worth remembering. Like this one." --under kinds
hive todo "A to-do: something left to do. Like this one: try Hive." --under kinds
hive save https://github.com/CyrilPeponnet/hive --under kinds --title "A link: a page to read later. This one is Hive's home."
hive note "A subject: what it's about. Everything here is under #hive." --under kinds
hive note "Who wrote what" --under explained --name authors
hive mcp --call hive_note under=authors evidence="it wrote this through Hive's tools" text="Your assistant writes here too. This note was written by one, and says so."   # what your assistant does
hive note "Each note can say how it knows. This one cites Hive's README." --under authors --evidence "Hive's README"
hive note "Facts and plans" --under explained --name facts
hive note "Fact: this page has five parts." --under facts --name parts-count
hive note "Plan: read all five parts. It relies on the fact above." --under facts --name reading-plan --depends-on parts-count
hive note "Keeping it tidy" --under explained --name tidy
hive note "Pinned: your assistant sees it in every session. The top line is pinned." --under tidy
hive todo "A label starts with @, like the one on this to-do." --under tidy --about @try-it
hive note "A label also stands for every item with it: one command can move, tag or close them all." --under tidy
hive note "A summary says where things stand. It shows first, like the one at the top." --under tidy
hive todo "Close what's done, saying what came of it." --under tidy
hive done "close what's done" --result "Like this: closed, with what came of it underneath."
hive summary hive "Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change."
```

</details>

```bash
hive about hive
```
<!-- out: b-about -->
```
hive
Hive is a notebook you and your AI assistant share. It remembers between sessions, says how each thing is known, and tells you when a plan's facts change.
— 2026-11-23 by you

To do 2
  ○ A to-do: something left to do. Like this one: try Hive. [983a]
  ○ A label starts with @, like the one on this to-do. @try-it [5898]

Links 1
  ↗ A link: a page to read later. This one is Hive's home. unread [8065]
    https://github.com/CyrilPeponnet/hive

Notes 1
  · Hive, explained by Hive: every line below is an example of what it says. pinned [abfb]
    · What it is: a notebook you and your AI assistant share. [2464]
      · It's plain text files in a git folder, ~/.hive: yours to read, edit and keep. [2c38]
      · It remembers between sessions, so your assistant never starts from zero. [6e35]
    · What goes in it [cca5]
      · A note: something worth remembering. Like this one. [3aba]
      ○ A to-do: something left to do. Like this one: try Hive. [983a]
      ↗ A link: a page to read later. This one is Hive's home. unread [8065]
        https://github.com/CyrilPeponnet/hive
      · A subject: what it's about. Everything here is under #hive. [4466]
    · Who wrote what [fef9]
      · Your assistant writes here too. This note was written by one, and says so. · agent [2e3d]
      · Each note can say how it knows. This one cites Hive's README. [09a2]
    · Facts and plans [ad8f]
      · Fact: this page has five parts. [6b83]
      · Plan: read all five parts. It relies on the fact above. [e3af]
    · Keeping it tidy [2d9d]
      · Pinned: your assistant sees it in every session. The top line is pinned. [d434]
      ○ A label starts with @, like the one on this to-do. @try-it [5898]
      · A label also stands for every item with it: one command can move, tag or close them all. [78d5]
      · A summary says where things stand. It shows first, like the one at the top. [f466]
      ✓ Close what's done, saying what came of it. [c73c]
        → Like this: closed, with what came of it underneath.

Indented: sits under the item above · [id]: use it in any command
```

---

## Then the page grows

A sixth part is added, so the fact about the page changes. The plan that relied on it is flagged
at once:

```bash
hive note "Try it: start with docs/learn, four short pages." --under explained
hive edit parts-count --content "Fact: this page has six parts."
```
<!-- out: b-try b-change -->
```
✓ Noted [f181] under Hive, explained by Hive: every line below is an example of what it sa…
  [abfb]
✓ Updated Fact: this page has six parts. [6b83]
1 item relied on the previous version and now needs review
  ✗ Plan: read all five parts. It relies on the fact above. [e3af]
Review, bring in line, then: hive confirm --for <item> --evidence '<what you checked>'
```

```bash
hive status
```
<!-- out: b-status -->
```
Plan: read all five parts. It relies on the fact above. [e3af]
  ✗ changed        Fact: this page has six parts. [6b83] — changed since reviewed 2026-11-23 by
                   you

1 item needs review — something it relies on changed since it was reviewed
  Review, bring in line, then: hive confirm --for <item> --evidence '<what you checked>' ·
  `--diff` shows what changed
```

That is Hive in one move: when something you relied on changes, you hear about it.

---

## The same notebook, as a picture

`hive graph` opens it in the browser. Here it is as a mind map:

![The hive about Hive, as a mind map](img/hive-by-hive.png)

---

Try it: [Learn Hive](learn/1-start.md) in four short pages.
