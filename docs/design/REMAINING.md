# What remains

In order. Where the build differs from the design is recorded in docs/design/VERBS.md, "As built".

1. [x] **Needs you you can trust, one card per change.** Pins follow a file git renamed or moved
   (the same lines: silently; changed: to check, with the diff there; deleted: the commit that
   deleted it). One entry per cause, with what it affects and one diff; `hive check FILE "why"`
   checks every item resting on it, "Still holds…" on its card in the browser. "It's a record":
   an item keeps where it came from, and its pins stop flagging (suggested for dated results a
   file change flags, never applied alone). Measured before and after on copies of real hives.
2. [x] **No older names.** The research notebook's last 122 `Link` files become read pages (what
   rests on them pinned again in the same commit, so nothing flags); then the older names go:
   `place=`, `dead_end=`, `hive_review`, `hive review`, `--dead-end`, and the readers of `Link`,
   `Place` and `.hive.yaml`'s `place:`.
3. [x] **A first visit to an empty hive**, in the browser and in `hive`: "What are you working
   on?" makes the first topic, "Write anything" the first item; how to give agents the tools,
   with a copy button; nothing else until there is something to show.
4. [x] **Hive always on.** A stable address (the token kept in `~/.config/hive/token`, a fixed
   port); `hive serve --install` / `--uninstall` (launchd on macOS, a systemd user unit on Linux:
   at login, restarted if it stops, 127.0.0.1 only); `hive open [topic]` opens the running one; a
   Restart on the page when the server runs older code.
Next, in this order:

5. [x] **Narrower pins.** A whole large file cited: the answer suggests the lines or the heading
   read. A change touching nothing the note names folds under "Changed elsewhere in the file",
   counted, not in Needs you. Most of what the research notebook still flags is whole files
   changed in place; measured before and after.
6. [x] **Go to searches what items say** (text, results, sources), grouped by topic.
7. [x] **The browser does the rest of what matters:** rename or move a topic; create a hive, and
   add or remove one in your list; adding asks in plain words ("Where did you learn this?",
   "What does this depend on?").
8. [x] **The agent's instructions say what is worth recording** (decisions, surprises,
   constraints, dead ends, outside research) and what is not (what the code already shows).

9. [x] **Where we are**: the home built from the items, in the terminal and as the page's dashboard.
10. [x] **`hive context` ranked** on the same builder: what needs checking, open work, what rests
    on a topic, recency, the agent's own line of work first.
11. [x] **The UI pass**: the audit's findings, Tidy up in the browser, *Replace this* and *Holds
    until…* (`hive edit --for`).
12. [x] **Plain words in the browser** (To review, Still true?, Keep / Update).
13. [x] **One vocabulary in the page, the commands, the agents and the code**: one word per concept
    (docs/design/VERBS.md, "Words"), the stored keys with it, and scripts/migrate_vocabulary.py to move a
    hive over in one commit.
14. [x] **Undo**: `hive undo [CHANGE]`, `hive_undo` and the page's Undo take a change back as a new
    commit, or say which later change is in the way.

Later, if real use asks for them: everything a person said (`Sam`), findings that disagree shown
side by side, a forge URL in `hive hives`, reads recorded, "used by" a folder, the quoted-values
check.

Not to build: watching web pages for changes (brittle; `--remind` makes a page to review again), custom
kinds or link types, an item in two topics, person records, silent reorganising.
