# 3. Plans that rest on facts

Bookings are built on facts. When a fact changes, something built on it may now be wrong, and
it's easy to forget one. Hive can tell you which.

---

## Say what it rests on

You book the movers and the van's parking permit, both for moving day. Say so with `--reason`:
the booking rests on moving day. An item with a reason is a **decision**.

```bash
hive add "Swift Movers booked for Saturday 14 March, 8am." move/ --name booking --reason moving-day
hive add "Parking permit for the van on Saturday 14 March." move/ --name permit --reason moving-day
hive done "book swift movers" "Booked for the 14th, 8am"
```
<!-- out: r-booking r-permit r-booked -->
```
✓ Decision "Swift Movers booked for Saturday 14 March, 8am." [d292] in move/ · reason: Moving day: Saturday 14 March. [8703]
✓ Decision "Parking permit for the van on Saturday 14 March." [4660] in move/ · reason: Moving day: Saturday 14 March. [8703]
✓ Done "Book Swift Movers for moving day" [9e76] → Booked for the 14th, 8am
```

Two words for two kinds of link: `--source` is where you got something (a page, a person, a
document), `--reason` is what a decision rests on.

---

## A fact changes

The buyers ask for one more week. Update moving day, and say where the new date came from:

```bash
hive edit moving-day "Moving day: Saturday 21 March." --source "the buyers asked for one more week"
hive review
```
<!-- out: r-change r-status -->
```
✓ Edited "Moving day: Saturday 21 March." [8703] · source: the buyers asked for one more week

Needs you
  ! Swift Movers booked for Saturday 14 March, 8am. [d292] may be affected: Moving day: Saturday 21 March. changed
  ! Parking permit for the van on Saturday 14 March. [4660] may be affected: Moving day: Saturday 21 March. changed
```

`hive review` lists what needs you: the booking and the permit were made for the old date, so they
**may be affected**. `hive review --diff` also shows what changed, line by line.

---

## Fix it

Call the movers, update the booking, and say what you checked:

```bash
hive edit booking "Swift Movers booked for Saturday 21 March, 8am."
hive review booking "Swift moved the booking to the 21st"
```
<!-- out: r-fix r-confirm -->
```
✓ Edited "Swift Movers booked for Saturday 21 March, 8am." [d292]
✓ Reviewed "Swift Movers booked for Saturday 21 March, 8am.": Swift moved the booking to the 21st
```

`hive review ITEM "why"` records that you looked, and why it holds: a note of who checked, not a
proof.

Leave the permit to your assistant. Ask it:

> *The move is now on the 21st. Check what needs changing in my hive.*

It asks Hive what needs review, fixes the permit, and says what it checked:

<!-- agent: r-a-status r-a-edit r-a-confirm -->
```
hive_review()
→ Needs you
    ! Parking permit for the van on Saturday 14 March. [4660] may be affected: Moving day: Saturday 21 March. changed

hive_edit(item="permit", text="Parking permit for the van on Saturday 21 March.",
          source="the council's website: permit moved online")
→ Edited "Parking permit for the van on Saturday 21 March." [4660] · source: the council's website: permit moved online

hive_review(item="permit", why="moved the permit to the 21st")
→ Reviewed "Parking permit for the van on Saturday 21 March.": moved the permit to the 21st
```

<details>
<summary><b>No assistant yet?</b> Type the same calls yourself.</summary>

<!-- typealong: r-a-status r-a-edit r-a-confirm -->
```bash
hive mcp --call hive_review
hive mcp --call hive_edit item=permit text="Parking permit for the van on Saturday 21 March." \
  source="the council's website: permit moved online"
hive mcp --call hive_review item=permit why="moved the permit to the 21st"
```

</details>

```bash
hive review
```
<!-- out: r-status-2 -->
```
Nothing needs you.
```

Nothing needs you. Hive only checks what was recorded: something that never said it rests on
moving day can't be flagged, so say it when you write it.

## Next

[4. Keep it tidy](4-tidy.md): pins, tags of your own, and where things stand on top.
