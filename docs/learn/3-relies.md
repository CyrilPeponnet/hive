# 3. Plans that rely on facts

Bookings are built on facts. When a fact changes, something built on it may now be wrong, and
it's easy to forget one. Hive can tell you which.

---

## Say what relies on what

You book the movers and the van's parking permit, both for moving day. Say so with `--link`:
the booking *depends on* moving day.

```bash
hive add "Swift Movers booked for Saturday 14 March, 8am." @move --name booking --link moving-day:depends-on
hive add "Parking permit for the van on Saturday 14 March." @move --name permit --link moving-day:depends-on
hive done "book swift movers" "Booked for the 14th, 8am"
```
<!-- out: r-booking r-permit r-booked -->
```
✓ Added [d292] @move
  relies on Moving day: Saturday 14 March. [8703]
✓ Added [4660] @move
  relies on Moving day: Saturday 14 March. [8703]
✓ Done: Book Swift Movers for moving day [bbf7]
```

---

## A fact changes

The buyers ask for one more week. Update moving day:

```bash
hive edit moving-day --content "Moving day: Saturday 21 March." --evidence "the buyers asked for one more week"
```
<!-- out: r-change -->
```
✓ Updated Moving day: Saturday 21 March. [8703]
2 items relied on the previous version and now need review
  ✗ Swift Movers booked for Saturday 14 March, 8am. [d292]
  ✗ Parking permit for the van on Saturday 14 March. [4660]
Review, bring in line, then: hive review <item> '<what you checked>'
```

Hive tells you right away: the booking and the permit were made for the old date.
`hive review` lists what needs a second look, any time:

```bash
hive review
```
<!-- out: r-status -->
```
Swift Movers booked for Saturday 14 March, 8am. [d292]
  ✗ changed        Moving day: Saturday 21 March. [8703] — changed since reviewed 2026-02-05 by
                   you

Parking permit for the van on Saturday 14 March. [4660]
  ✗ changed        Moving day: Saturday 21 March. [8703] — changed since reviewed 2026-02-05 by
                   you

2 items need review — something they rely on changed since they were reviewed
  Review, bring in line, then: hive review <item> '<what you checked>' · `--diff` shows what
  changed
```

---

## Fix it

Call the movers, update the booking, and say what you checked:

```bash
hive edit booking --content "Swift Movers booked for Saturday 21 March, 8am."
hive review booking "Swift moved the booking to the 21st"
```
<!-- out: r-fix r-confirm -->
```
✓ Updated Swift Movers booked for Saturday 21 March, 8am. [d292]
✓ Recorded: Swift Movers booked for Saturday 21 March, 8am. [d292] reviewed against the current
  version of
  ✓ Moving day: Saturday 21 March. [8703]
```

Leave the permit to your assistant. Ask it:

> *The move is now on the 21st. Check what needs changing in my hive.*

It asks Hive what needs review, fixes the permit, and says what it checked:

<!-- agent: r-a-status r-a-edit r-a-confirm -->
```
hive_review()
→ Parking permit for the van on Saturday 14 March. [4660] relies on Moving day: Saturday 21 March. [8703]: changed since reviewed 2026-02-05 by you
    -Moving day: Saturday 14 March.
    +Moving day: Saturday 21 March.
  1 needs review: something it relies on changed since it was reviewed. Review it, bring it in line, then hive_review(item, why=what you checked).

hive_edit(item="permit", content="Parking permit for the van on Saturday 21 March.",
          evidence="the council's website: permit moved online")
→ updated [4660]

hive_review(item="permit", why="moved the permit to the 21st")
→ recorded: Parking permit for the van on Saturday 21 March. [4660] reviewed against the current version of Moving day: Saturday 21 March. [8703]
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

<!-- typealong: r-a-status r-a-edit r-a-confirm -->
```bash
hive mcp --call hive_review
hive mcp --call hive_edit item=permit content="Parking permit for the van on Saturday 21 March." \
  evidence="the council's website: permit moved online"
hive mcp --call hive_review item=permit why="moved the permit to the 21st"
```

</details>

```bash
hive review
```
<!-- out: r-status-2 -->
```
✓ None of the 2 dependencies changed since they were reviewed
  Only recorded dependencies are checked: a basis nobody recorded, or a change nobody wrote
  down, is not seen.
```

All clear. Hive only checks what was recorded: something that never said it relies on moving
day can't be flagged, so say it when you write it.

## Next

[4. Keep it tidy](4-tidy.md): pins, tags of your own, and where things stand on top.
