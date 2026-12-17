# How Hive works

Hive is one memory for you and your AI assistants. You, your team, and Claude Code, ChatGPT or
Codex read and write the same notes. Each note keeps where it came from and what it is based on,
so when something changes, Hive shows you what to review.

![The moving day came from the sale contract; the movers and the parking permit are based on it. The day moves from 14 to 21 March, and both plans come up for review.](../img/learn-how.svg)

---

## The four things you do

1. **Save.** A fact, a link, something to do. Each note goes in a topic, like `move/`, and says
   who wrote it: you, a teammate or an assistant.
2. **Say why.** Give each note its source: the page, file or person it came from. When you decide
   something, record what it's based on: Hive shows it as a decision, and tells you when what it's
   based on changes.
3. **Find it again.** On the page, by topic or by search. And from any assistant you connect:
   Hive asks it to read the hive first, so you don't explain twice. Claude Code can get a short
   brief each time a session starts.
4. **Review.** When something a decision is based on changes, Hive shows what it was, what it is
   now, and every note that rests on it. You check each one: it still applies, or you update it.

Your assistants can do the first three for you, and bring the fourth to you.

---

## What Hive does, and what stays with you

Hive keeps what you and your assistants choose to save, not your conversations.

**Hive**

- Keeps who wrote each note, when, and where it came from.
- Remembers what each decision is based on, as it was when it was read.
- Notices when one of those changes: a note in the hive, or a file named as a source.
- Shows what changed, before and after, to you and to the next assistant.
- Gives each new session a brief: what changed, what is open, what was ruled out.
- Keeps every change in git, so any of them can be undone.

**You**

- Decide whether something is still true. Hive flags a decision; it never rewrites it.
- Choose what is worth keeping, or ask your assistant to.
- Check the web pages you rely on: Hive doesn't watch them.
- Own the files: plain Markdown, in a git repository, on your machine.

---

## Next

- [1. Save what matters](1-start.md): the same move, step by step, in the browser.
- [For coding agents](../DEVELOPERS.md): a security fix across two repositories, and the next
  session told what changed.
- [Connect your assistants](../AGENTS.md): one command or one address.
