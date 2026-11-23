# 3. Plans that rely on facts

Bookings are built on facts. When a fact changes, something built on it may now be wrong, and
it's easy to forget one. Hive can tell you which.

---

## Say what relies on what

You book the movers and the van's parking permit, both for moving day. Say so with
`--depends-on`:

```bash
hive note "Swift Movers booked for Saturday 14 March, 8am." --about move --name booking --depends-on moving-day
hive note "Parking permit for the van on Saturday 14 March." --about move --name permit --depends-on moving-day
hive done "book swift movers" --result "Booked for the 14th, 8am"
```
<!-- out: r-booking r-permit r-booked -->
```
✓ Noted [d292] in #move
  relies on Moving day: Saturday 14 March. [8703]
✓ Noted [4660] in #move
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
Review, bring in line, then: hive confirm --for <item> --evidence '<what you checked>'
```

Hive tells you right away: the booking and the permit were made for the old date.
`hive status` lists what needs a second look, any time:

```bash
hive status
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
  Review, bring in line, then: hive confirm --for <item> --evidence '<what you checked>' ·
  `--diff` shows what changed
```

---

## Fix it

Call the movers, update the booking, and say you checked:

```bash
hive edit booking --content "Swift Movers booked for Saturday 21 March, 8am."
hive confirm --for booking --evidence "Swift moved the booking to the 21st"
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
hive_status()
→ Parking permit for the van on Saturday 14 March. [4660] relies on Moving day: Saturday 21 March. [8703]: changed since reviewed 2026-02-05 by you
    -Moving day: Saturday 14 March.
    +Moving day: Saturday 21 March.
  1 needs review: something it relies on changed since it was reviewed. Review it, bring it in line, then hive_confirm with evidence of what you checked.

hive_edit(item="permit", content="Parking permit for the van on Saturday 21 March.",
          evidence="the council's website: permit moved online")
→ updated [4660]

hive_confirm(for_item="permit", evidence="moved the permit to the 21st")
→ recorded: Parking permit for the van on Saturday 21 March. [4660] reviewed against the current version of Moving day: Saturday 21 March. [8703]
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

<!-- typealong: r-a-status r-a-edit r-a-confirm -->
```bash
hive mcp --call hive_status
hive mcp --call hive_edit item=permit content="Parking permit for the van on Saturday 21 March." \
  evidence="the council's website: permit moved online"
hive mcp --call hive_confirm for_item=permit evidence="moved the permit to the 21st"
```

</details>

```bash
hive status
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

[4. Keep it tidy](4-tidy.md): labels, pins, and a summary on top.
