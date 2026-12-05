# What remains on `next`

The working list for the new model (docs/VERBS.md, "Next: what people see"). Tick an item when it
lands; delete this file when the list is empty.

## Examples (now)

- [x] examples/trip.sh: the paper test, in the new syntax
- [x] examples/learn/move.sh
- [x] examples/dev.sh: two repositories, `hive use`, an agent in each
- [x] examples/house.sh
- [x] examples/demo.sh
- [x] examples/hive-by-hive.sh
- [x] examples/_capture.py: still sets HIVE_PLAIN and HIVE_WIDTH, which the new CLI ignores
- [x] Every case the examples find awkward or broken: fixed, or recorded below

## Built differently from the design

- [ ] Reads are not recorded: no "read 6 times" in `hive read`, no "nobody read in 90 days" in
      review's Tidy up, and `--about` ranks by matches only
- [ ] Lists do not mark a place "used by ~/code/billing" (`hive use`)
- [ ] The browser only reads: the page's own editing (note, done, edit…) went with the old web view
- [ ] Review's Tidy up does not show the quoted-values check (`evidence.gone`)
- [ ] A note with both a source and a reason is a decision (the reason wins), as VERBS.md says;
      a finding about code that also rests on a decision reads oddly under *Decided*
- [ ] MCP takes `holds_for=`, not `for=` (a Python keyword): say so in VERBS.md

## Docs (after the examples)

- [ ] docs/build_guide.py and its `--check`, against the new examples
- [ ] docs/GUIDE.md, docs/DEVELOPERS.md, docs/learn/*, docs/HIVE-BY-HIVE.md: rewritten from them
- [ ] docs/CHEATSHEET.md, docs/REFERENCE.md: the new verbs and the twelve tools
- [ ] README: how it works and the features; fix the link to hive/web/static/LICENSES.md
- [ ] docs/VERBS.md: mark the "Next" section as built, with the differences above
